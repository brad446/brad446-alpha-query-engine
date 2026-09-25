# Hard-out TJX: book all 48 remaining sh at the 9:58 print (150.09) in one shot. Close it.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
pos = json.load(open(POS, encoding="utf-8"))
p = [x for x in pos if x.get("id") == "tjx_long"][0]
sh = int(p.get("shares") or 0); e = float(p.get("entry_prem")); px = 150.09
rl = round((px - e) * sh)
p["shares"] = 0
p["closed"] = True
p["realized"] = round(float(p.get("realized", 0))) + rl
p.pop("exit_schedule", None); p.pop("hard_out", None)
p["note"] = ((p.get("note") or "") + f" | HARD-OUT BOOKED {TS}: all {sh} sh sold @ {px} (9:58 print) = {rl:+}. TJX closed.").strip()
json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
append_order(ts=TS, id="tjx_long", sym=p["sym"], action="cut", side="Long", qty=sh, unit="sh", px=px,
             kind="equity", detail=f"HARD-OUT — all {sh} sh @ 150.09 (5 tranches booked at 9:58)", usd=round(px * sh), realized=rl, status="filled")
print(f"TJX hard-out booked: {sh} sh @ {px} = {rl:+}. Closed.")
