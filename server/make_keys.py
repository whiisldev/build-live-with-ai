"""
Create workshop keys and printable access cards.

  python make_keys.py --notebook-url https://maitug.ai/build

The notebook URL is printed on every card. A short link that redirects to
the Colab notebook is much easier to type; see the run sheet.

Writes (in the current folder):
  keys.json          hashes only, read by gateway.py
  keys-PRIVATE.csv   the plain keys (for the load test). Never share or publish.
  cards.html         open in a browser and print (8 cards per Letter page)

Running it again makes NEW keys and replaces the old ones: reprint the cards.
"""
import argparse
import csv
import hashlib
import html
import json
import os
import secrets

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0/O, 1/I/L


def new_key():
    groups = ["".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(4)]
    return "mait-" + "-".join(groups)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--notebook-url", required=True)
    p.add_argument("--attendees", type=int, default=25)
    p.add_argument("--spares", type=int, default=5)
    p.add_argument("--ends", default="9:00 PM tonight", help="shown on the cards")
    a = p.parse_args()

    people = [(f"seat-{i:02d}", "attendee") for i in range(1, a.attendees + 1)]
    people += [(f"spare-{i}", "attendee") for i in range(1, a.spares + 1)]
    people += [("presenter", "presenter")]
    limits = {"attendee": (2, 20), "presenter": (4, 60)}

    rows, entries = [], []
    for name, role in people:
        key = new_key()
        par, rpm = limits[role]
        rows.append((name, role, key))
        entries.append({"name": name, "sha256": hashlib.sha256(key.encode()).hexdigest(),
                        "max_parallel": par, "rpm": rpm})

    with open("keys.json", "w", encoding="utf-8") as f:
        json.dump({"keys": entries}, f, indent=1)
    old = os.umask(0o077)
    try:
        with open("keys-PRIVATE.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["name", "role", "key"])
            w.writerows(rows)
    finally:
        os.umask(old)

    url = html.escape(a.notebook_url.replace("https://", "").replace("http://", "").rstrip("/"))
    url_cls = "url" if len(url) <= 30 else "url long"
    cards = []
    for name, role, key in rows:
        label = "Presenter" if role == "presenter" else ("Spare" if name.startswith("spare") else f"Seat {name[-2:]}")
        cards.append(f"""
<div class="card">
  <div class="top"><b>MAIT UG</b> · Build Live with AI <span class="seat">{html.escape(label)}</span></div>
  <div class="body">
    <div class="row"><span class="n">1</span> Open <span class="{url_cls}">{url}</span> and sign in with Google</div>
    <div class="row"><span class="n">2</span> Run the cells in order (Shift + Enter). When asked, type your key:</div>
    <div class="key">{html.escape(key)}</div>
  </div>
  <div class="foot">Use the sample meetings only, nothing confidential. Your key stops working at {html.escape(a.ends)}.</div>
</div>""")

    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Access cards</title>
<style>
@page {{ size: letter; margin: 0.4in; }}
body {{ font-family: Arial, Helvetica, sans-serif; margin: 0; color: #111; }}
.sheet {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.12in; width: 100%; }}
.card {{ border: 1px dashed #999; border-radius: 6px; padding: 0.1in 0.15in; height: 1.95in; box-sizing: border-box;
         break-inside: avoid; display: flex; flex-direction: column; }}
.top {{ font-size: 11pt; border-bottom: 2px solid #c8102e; padding-bottom: 4px; }}
.seat {{ float: right; font-weight: bold; }}
.body {{ flex: 1; display: flex; flex-direction: column; justify-content: center; gap: 5px; }}
.row {{ font-size: 9.5pt; line-height: 1.3; }}
.n {{ display: inline-block; width: 15px; height: 15px; line-height: 15px; border-radius: 50%; background: #c8102e; color: #fff;
      text-align: center; font-size: 8pt; font-weight: bold; margin-right: 4px; }}
.url {{ font-weight: bold; color: #c8102e; font-size: 11pt; }}
.url.long {{ font-size: 8pt; word-break: break-all; }}
.key {{ font-family: "Courier New", monospace; font-size: 15pt; font-weight: bold; text-align: center; letter-spacing: 1px;
        background: #f2f2f2; border-radius: 4px; padding: 4px 0; }}
.foot {{ font-size: 7pt; color: #444; border-top: 1px solid #ddd; padding-top: 3px; }}
</style></head><body><div class="sheet">{''.join(cards)}</div></body></html>"""
    with open("cards.html", "w", encoding="utf-8") as f:
        f.write(page)

    print(f"Made {len(rows)} cards ({a.attendees} seats, {a.spares} spares, 1 presenter).")
    print("Wrote keys.json, keys-PRIVATE.csv, cards.html")


if __name__ == "__main__":
    main()
