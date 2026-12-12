"""
MAIT UG "Build Live with AI" workshop gateway.

Sits in front of vLLM (which listens only on 127.0.0.1) and gives every
attendee their own key with fair-use limits, so one runaway request cannot
slow down the room. No database, no prompt logging.

  - Keys live in keys.json (SHA-256 hashes only, written by make_keys.py).
    Edit or replace the file to revoke a key; it is re-read automatically.
  - Per-key limits: concurrent requests and requests per minute.
  - Every key stops working at EXPIRES_AT (e.g. 2026-12-09T21:00:00-06:00).
  - Responses are capped at MAX_TOKENS; request bodies at MAX_BODY_KB.
  - Only GET /v1/models and POST /v1/chat/completions are forwarded.

Run:  uvicorn gateway:app --host 0.0.0.0 --port 4000
Env:  UPSTREAM (default http://127.0.0.1:8000), KEYS_FILE (default keys.json),
      EXPIRES_AT, MAX_TOKENS (default 1500), MAX_BODY_KB (default 256)
"""
import asyncio
import hashlib
import json
import os
import time
from collections import deque
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

UPSTREAM = os.environ.get("UPSTREAM", "http://127.0.0.1:8000").rstrip("/")
UPSTREAM_KEY = os.environ.get("UPSTREAM_KEY", "")
KEYS_FILE = os.environ.get("KEYS_FILE", "keys.json")
MAX_TOKENS = int(os.environ.get("MAX_TOKENS", "1500"))
MAX_BODY = int(os.environ.get("MAX_BODY_KB", "256")) * 1024
_exp = os.environ.get("EXPIRES_AT", "").strip()
EXPIRES_AT = datetime.fromisoformat(_exp).timestamp() if _exp else None

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
client = httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=10.0))

_keys: dict = {}
_keys_mtime = None
_active: dict = {}
_recent: dict = {}


def _load_keys():
    global _keys, _keys_mtime
    try:
        mtime = os.path.getmtime(KEYS_FILE)
    except OSError:
        _keys, _keys_mtime = {}, None
        return
    if mtime != _keys_mtime:
        with open(KEYS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        _keys = {k["sha256"]: k for k in data["keys"] if not k.get("revoked")}
        _keys_mtime = mtime


def _err(status, message, code):
    return JSONResponse(
        {"error": {"message": message, "type": code, "code": code}}, status_code=status
    )


def _authenticate(request: Request):
    if EXPIRES_AT is not None and time.time() > EXPIRES_AT:
        return None, _err(401, "The workshop has ended, so this key has expired. Thanks for building with MAIT UG!", "expired")
    auth = request.headers.get("authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    _load_keys()
    entry = _keys.get(hashlib.sha256(token.encode()).hexdigest()) if token else None
    if entry is None:
        return None, _err(401, "That key wasn't recognised. Check it against your access card.", "invalid_key")
    return entry, None


def _log(entry, status, started, note=""):
    # Only who/when/how long. Never prompt or response text.
    print(f"{time.strftime('%H:%M:%S')} {entry['name']:<12} {status} {time.time() - started:6.2f}s {note}", flush=True)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/v1/models")
async def models(request: Request):
    entry, error = _authenticate(request)
    if error:
        return error
    try:
        r = await client.get(f"{UPSTREAM}/v1/models", headers=_up_headers())
    except Exception:
        return _err(502, "The model server isn't reachable right now. Tell a helper.", "upstream_unavailable")
    return JSONResponse(_safe_json(r.content), status_code=r.status_code)


def _up_headers():
    h = {"content-type": "application/json"}
    if UPSTREAM_KEY:
        h["authorization"] = f"Bearer {UPSTREAM_KEY}"
    return h


@app.post("/v1/chat/completions")
async def chat(request: Request):
    started = time.time()
    entry, error = _authenticate(request)
    if error:
        return error
    name = entry["name"]

    # Refuse oversized requests before reading them into memory.
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if declared > MAX_BODY:
        return _err(413, f"That request is too large (limit {MAX_BODY // 1024} KB). Try a shorter document.", "too_large")
    raw = b""
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            break
    if len(raw) > MAX_BODY:
        return _err(413, f"That request is too large (limit {MAX_BODY // 1024} KB). Try a shorter document.", "too_large")
    try:
        body = json.loads(raw)
        assert isinstance(body, dict)
    except Exception:
        return _err(400, "The request body must be JSON.", "bad_request")

    # Requests-per-minute window
    window = _recent.setdefault(name, deque())
    now = time.time()
    while window and now - window[0] > 60:
        window.popleft()
    if len(window) >= entry.get("rpm", 30):
        _log(entry, 429, started, "rpm")
        return _err(429, "You're sending requests very quickly. Wait a few seconds and try again.", "rate_limited")
    # Concurrent requests (entries older than 10 min are ignored, so a
    # dropped connection can never lock a key out for the evening)
    running = _active.setdefault(name, {})
    for rid in [rid for rid, t in running.items() if now - t > 600]:
        del running[rid]
    if len(running) >= entry.get("max_parallel", 2):
        _log(entry, 429, started, "parallel")
        return _err(429, "You already have a request running. Wait for it to finish, then try again.", "too_many_parallel")
    window.append(now)

    # Cap response length
    for field in ("max_tokens", "max_completion_tokens"):
        v = body.get(field)
        if v is not None and (not isinstance(v, int) or v > MAX_TOKENS or v < 1):
            body[field] = MAX_TOKENS
    if body.get("max_tokens") is None and body.get("max_completion_tokens") is None:
        body["max_tokens"] = MAX_TOKENS
    body["n"] = 1

    rid = object()
    running[rid] = now

    def release():
        running.pop(rid, None)

    try:
        if body.get("stream"):
            req = client.build_request("POST", f"{UPSTREAM}/v1/chat/completions", json=body, headers=_up_headers())
            upstream = await client.send(req, stream=True)
            if upstream.status_code != 200:
                content = await upstream.aread()
                await upstream.aclose()
                release()
                _log(entry, upstream.status_code, started)
                return JSONResponse(_safe_json(content), status_code=upstream.status_code)

            async def relay():
                try:
                    async for chunk in upstream.aiter_raw():
                        yield chunk
                finally:
                    await upstream.aclose()
                    release()
                    _log(entry, 200, started, "stream")

            return StreamingResponse(relay(), media_type="text/event-stream",
                                     headers={"cache-control": "no-cache", "x-accel-buffering": "no"})
        r = await client.post(f"{UPSTREAM}/v1/chat/completions", json=body, headers=_up_headers())
        release()
        _log(entry, r.status_code, started)
        return JSONResponse(_safe_json(r.content), status_code=r.status_code)
    except asyncio.CancelledError:
        release()
        raise
    except Exception as e:  # upstream down or misbehaving
        release()
        _log(entry, 502, started, f"upstream error: {type(e).__name__}")
        return _err(502, "The model server isn't reachable right now. Tell a helper.", "upstream_unavailable")


def _safe_json(content: bytes):
    try:
        return json.loads(content)
    except Exception:
        return {"error": {"message": "The model server returned an unexpected response.", "type": "upstream_error"}}
