"""
Create workshop keys and printable access cards.

  python make_keys.py --workspace-url https://maitug.ai/chat --notebook-url https://maitug.ai/build

The two URLs are printed on the cards (and as QR codes). Short links that
redirect to the real addresses are much easier to type; see the run sheet.
Long URLs work too.

Writes (in the current folder):
  keys.json          hashes only, read by gateway.py
  keys-PRIVATE.csv   the plain keys (for the load test). Never share or publish.
  webui.key          the key Open WebUI uses to reach the gateway
  cards.html         open in a browser and print (6 cards per Letter page)

Running it again makes NEW keys: reprint the cards if you do.
"""
import argparse
import csv
import hashlib
import html
import json
import os
import secrets

import qrcode
import qrcode.image.svg

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # no 0/O, 1/I/L


def new_key():
    groups = ["".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(4)]
    return "mait-" + "-".join(groups)


def qr_svg(data):
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=1)
    svg = img.to_string(encoding="unicode")
    return svg[svg.find("<svg"):]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workspace-url", required=True)
    p.add_argument("--notebook-url", required=True)
    p.add_argument("--attendees", type=int, default=25)
    p.add_argument("--spares", type=int, default=5)
    p.add_argument("--ends", default="9:00 PM tonight", help="shown on the cards")
    a = p.parse_args()

    people = [(f"seat-{i:02d}", "attendee") for i in range(1, a.attendees + 1)]
    people += [(f"spare-{i}", "attendee") for i in range(1, a.spares + 1)]
    people += [("presenter", "presenter")]
    limits = {"attendee": (2, 20), "presenter": (4, 60), "webui": (32, 400)}

    rows, entries = [], []
    for name, role in people + [("webui", "webui")]:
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
        with open("webui.key", "w", encoding="utf-8") as f:
            f.write(next(k for n, _, k in rows if n == "webui"))
    finally:
        os.umask(old)

    ws_qr, nb_qr = qr_svg(a.workspace_url), qr_svg(a.notebook_url)
    short = lambda u: html.escape(u.replace("https://", "").replace("http://", "").rstrip("/"))
    ws_cls = "url" if len(short(a.workspace_url)) <= 28 else "url long"
    nb_cls = "url" if len(short(a.notebook_url)) <= 28 else "url long"
    cards = []
    for name, role, key in rows:
        if role == "webui":
            continue
        label = "Presenter" if role == "presenter" else ("Spare" if name.startswith("spare") else f"Seat {name[-2:]}")
        cards.append(f"""
<div class="card">
  <div class="top"><b>MAIT UG</b> · Build Live with AI <span class="seat">{html.escape(label)}</span></div>
  <div class="tracks">
    <div class="track">
      <div class="t">No-code track</div>
      <div class="{ws_cls}">{short(a.workspace_url)}</div>
      <div class="qr">{ws_qr}</div>
      <div class="small">Open it, then <b>Sign up</b> with your email and a new password.</div>
    </div>
    <div class="track">
      <div class="t">Code track</div>
      <div class="{nb_cls}">{short(a.notebook_url)}</div>
      <div class="qr">{nb_qr}</div>
      <div class="small">Opens in Google Colab. Paste your key when asked:</div>
      <div class="key">{html.escape(key)}</div>
    </div>
  </div>
  <div class="foot">Use the sample meeting documents only, nothing confidential. Keys stop working at {html.escape(a.ends)}.</div>
</div>""")

    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Access cards</title>
<style>
@page {{ size: letter; margin: 0.4in; }}
body {{ font-family: Arial, Helvetica, sans-serif; margin: 0; color: #111; }}
.sheet {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.15in; width: 100%; }}
.card {{ border: 1px dashed #999; border-radius: 6px; padding: 0.12in 0.15in; height: 3.15in; box-sizing: border-box;
         break-inside: avoid; display: flex; flex-direction: column; }}
.top {{ font-size: 11pt; border-bottom: 2px solid #c8102e; padding-bottom: 4px; }}
.seat {{ float: right; font-weight: bold; }}
.tracks {{ display: flex; gap: 0.12in; flex: 1; margin-top: 6px; }}
.track {{ flex: 1; text-align: center; }}
.t {{ font-weight: bold; font-size: 10pt; }}
.qr svg {{ width: 1.0in; height: 1.0in; margin: 3px 0; }}
.small {{ font-size: 7.5pt; line-height: 1.25; }}
.url {{ font-size: 11pt; font-weight: bold; color: #c8102e; margin-top: 3px; }}
.url.long {{ font-size: 6.5pt; word-break: break-all; }}
.key {{ font-family: "Courier New", monospace; font-size: 10.5pt; font-weight: bold; margin-top: 3px; letter-spacing: 0.5px; }}
.foot {{ font-size: 7pt; color: #444; border-top: 1px solid #ddd; padding-top: 3px; }}
</style></head><body><div class="sheet">{''.join(cards)}</div></body></html>"""
    with open("cards.html", "w", encoding="utf-8") as f:
        f.write(page)

    print(f"Made {len(rows) - 1} cards ({a.attendees} seats, {a.spares} spares, 1 presenter) + 1 Open WebUI key.")
    print("Wrote keys.json, keys-PRIVATE.csv, webui.key, cards.html")


if __name__ == "__main__":
    main()
