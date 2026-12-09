"""
Simulate the room: N attendees all doing the workshop steps at once.

  python loadtest.py --api-url https://PODID-4000.proxy.runpod.net/v1 --users 25

Uses the seat keys in keys-PRIVATE.csv. Each simulated attendee runs the
same calls as the notebook (chat, system prompt, document question,
structured output) with the same sample documents. Passing means:
no errors, and first words appearing in under ~3 seconds at p95.
"""
import argparse
import asyncio
import csv
import json
import pathlib
import random
import statistics
import time

from openai import AsyncOpenAI

SAMPLES = sorted((pathlib.Path(__file__).parent.parent / "samples").glob("*.txt"))
SYSTEM = ("You are a meeting-notes assistant. Answer only from the meeting document. "
          "If something is not in the document, say so. Be brief.")
SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "decisions": {"type": "array", "items": {"type": "string"}},
        "action_items": {"type": "array", "items": {
            "type": "object",
            "properties": {"owner": {"type": "string"}, "task": {"type": "string"}, "due": {"type": "string"}},
            "required": ["owner", "task", "due"]}},
        "open_questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "decisions", "action_items", "open_questions"],
}


async def timed_stream(client, model, messages, stats):
    t0 = time.perf_counter()
    first, chunks = None, 0
    stream = await client.chat.completions.create(model=model, messages=messages, stream=True, max_tokens=400)
    async for ch in stream:
        if ch.choices and ch.choices[0].delta.content:
            if first is None:
                first = time.perf_counter() - t0
            chunks += 1
    total = time.perf_counter() - t0
    stats["ttft"].append(first if first is not None else total)
    if first is not None and total > first:
        stats["tps"].append(chunks / (total - first))


async def attendee(i, key, api_url, stats, think):
    client = AsyncOpenAI(base_url=api_url, api_key=key, max_retries=0, timeout=120)
    doc = SAMPLES[i % len(SAMPLES)].read_text(encoding="utf-8")
    await asyncio.sleep(random.uniform(0, think))
    try:
        model = (await client.models.list()).data[0].id
        await timed_stream(client, model, [{"role": "user", "content": "In two sentences, what is a large language model?"}], stats)
        await asyncio.sleep(random.uniform(0, think))
        await timed_stream(client, model, [{"role": "system", "content": SYSTEM},
                                           {"role": "user", "content": "What can you help me with?"}], stats)
        await asyncio.sleep(random.uniform(0, think))
        await timed_stream(client, model, [{"role": "system", "content": SYSTEM},
                                           {"role": "user", "content": f"<document>\n{doc}\n</document>\n\nWhat was decided?"}], stats)
        await asyncio.sleep(random.uniform(0, think))
        t0 = time.perf_counter()
        r = await client.chat.completions.create(
            model=model, temperature=0, max_tokens=1200,
            messages=[{"role": "system", "content": SYSTEM},
                      {"role": "user", "content": f"<document>\n{doc}\n</document>\n\nExtract the meeting notes."}],
            response_format={"type": "json_schema", "json_schema": {"name": "meeting_notes", "schema": SCHEMA}})
        data = json.loads(r.choices[0].message.content)
        assert isinstance(data.get("action_items"), list)
        stats["json"].append(time.perf_counter() - t0)
        stats["ok"] += 1
    except Exception as e:
        stats["errors"].append(f"user {i}: {type(e).__name__}: {str(e)[:160]}")


def pct(values, p):
    if not values:
        return float("nan")
    values = sorted(values)
    return values[min(len(values) - 1, int(round(p / 100 * (len(values) - 1))))]


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api-url", required=True)
    p.add_argument("--users", type=int, default=25)
    p.add_argument("--think", type=float, default=8.0, help="max random pause between steps, seconds")
    p.add_argument("--keys", default="keys-PRIVATE.csv")
    a = p.parse_args()
    with open(a.keys, encoding="utf-8") as f:
        keys = [r["key"] for r in csv.DictReader(f) if r["name"].startswith(("seat-", "spare-"))]
    if len(keys) < a.users:
        raise SystemExit(f"Only {len(keys)} seat/spare keys in {a.keys}")
    stats = {"ttft": [], "tps": [], "json": [], "ok": 0, "errors": []}
    t0 = time.perf_counter()
    await asyncio.gather(*(attendee(i, keys[i], a.api_url, stats, a.think) for i in range(a.users)))
    wall = time.perf_counter() - t0

    print(f"\n{a.users} simulated attendees, {wall:.0f}s wall time")
    print(f"  completed all steps:      {stats['ok']}/{a.users}")
    print(f"  first words (TTFT):       p50 {pct(stats['ttft'], 50):.2f}s   p95 {pct(stats['ttft'], 95):.2f}s")
    if stats["tps"]:
        print(f"  streaming speed per user: median {statistics.median(stats['tps']):.0f} chunks/s (about tokens/s)")
    print(f"  structured output call:   p50 {pct(stats['json'], 50):.1f}s   p95 {pct(stats['json'], 95):.1f}s")
    for e in stats["errors"][:10]:
        print("  ERROR", e)
    good = stats["ok"] == a.users and pct(stats["ttft"], 95) < 3
    print("\nRESULT:", "PASS, ready for the room" if good else "CHECK the numbers above before 5 PM")


if __name__ == "__main__":
    asyncio.run(main())
