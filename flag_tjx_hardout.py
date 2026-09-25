# Schedule a HARD-OUT on TJX: sell the remaining 48 sh in 5 equal tranches today
# @ 9:58 / 10:13 / 10:28 / 10:43 / 10:58 ET (10/10/10/9/9). Ladder-exempt so only the
# TWAP exits it. Tranches booked at their 15-min prints as they fill.
import json
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
pos = json.load(open(POS, encoding="utf-8"))
p = [x for x in pos if x.get("id") == "tjx_long"][0]
p["ladder_exempt"] = True
p["hard_out"] = True
p["exit_schedule"] = [
    {"t": "09:58", "sh": 10}, {"t": "10:13", "sh": 10}, {"t": "10:28", "sh": 10},
    {"t": "10:43", "sh": 9}, {"t": "10:58", "sh": 9},
]
p["note"] = ((p.get("note") or "") +
    " | HARD-OUT scheduled 2026-08-19: sell remaining 48 sh in 5 equal tranches @ "
    "9:58/10:13/10:28/10:43/10:58 ET (10/10/10/9/9). Ladder-exempt; TWAP exit, book each at its print.").strip()
json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("TJX hard-out scheduled: 48 sh over 5 tranches (10/10/10/9/9) @ 9:58/10:13/10:28/10:43/10:58.")
