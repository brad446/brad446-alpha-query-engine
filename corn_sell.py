# Corn (ZCZ26) TWAP exit — sell ONE tranche at the current mark.
# Called once per scheduled window (9:35/9:45/9:55/10:05/10:15). Sells `qty`
# contracts but never below the FLOOR (keep 3 of 8 -> 5 of 8 = ~62.5% off... no:
# floor 3 => sell down to 3 => 5 sold = the 5-of-8 exit). Idempotent: if a window
# double-fires it can't oversell past the floor.
import json, sys
from datetime import datetime
from order_log import append_order

qty   = int(sys.argv[1]) if len(sys.argv) > 1 else 1
FLOOR = 3                                   # keep 3 of 8 => sell 5 total (user: 5 of 8)
TS    = datetime.now().strftime("%Y-%m-%d %H:%M")
POS   = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF   = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"

pos = json.load(open(POS, encoding="utf-8"))
mk  = json.load(open(MKF, encoding="utf-8"))
p   = [x for x in pos if x.get("id") == "zcz26_corn"][0]

have = int(p.get("shares") or 0)
sell = max(0, min(qty, have - FLOOR))
if sell <= 0:
    print(f"corn: nothing to sell (have {have}, floor {FLOOR}).")
    raise SystemExit(0)

m    = mk.get("zcz26_corn", {})
px   = float(m.get("mark") or m.get("spot") or p["entry_prem"])
mult = float(p.get("mult") or 1)
e    = float(p["entry_prem"])
rl   = round((px - e) * mult * sell)

p["shares"]   = have - sell
p["realized"] = round(float(p.get("realized") or 0)) + rl
p["note"]     = ((p.get("note") or "") +
                 f" | TWAP exit {TS}: sold {sell} @ {px} = {rl:+}; {have-sell} of 8 left.").strip()
if p["shares"] <= FLOOR:
    p["note"] += " 5-of-8 exit complete."

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk,  open(MKF, "w", encoding="utf-8"), indent=1)
append_order(ts=TS, id="zcz26_corn", sym=p["sym"], action="trim", side="Long", qty=sell,
             unit="ct", px=px, kind="futures", detail="TWAP 5-of-8 exit tranche",
             usd=round(px * mult * sell), realized=rl, status="filled")
print(f"corn: sold {sell} @ {px} = {rl:+}. Now {have-sell} of 8 (floor {FLOOR}).")
