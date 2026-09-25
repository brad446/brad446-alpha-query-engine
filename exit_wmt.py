# WMT 100% liquidation booked at YESTERDAY'S CLOSE (2026-08-19 = 114.30),
# i.e. exiting ahead of this morning's EPS gap. Sell all 267 sh, close.
import json
from datetime import datetime
from order_log import append_order
TS  = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
PX  = 114.30                                    # 8/19 official close (pre-EPS)

pos = json.load(open(POS, encoding="utf-8"))
mk  = json.load(open(MKF, encoding="utf-8"))
p   = [x for x in pos if x.get("id") == "wmt_long"][0]

sh = int(p.get("shares") or 0)
e  = float(p["entry_prem"])
rl = round((PX - e) * sh)
p["shares"]   = 0
p["closed"]   = True
p["realized"] = round(float(p.get("realized") or 0)) + rl
p["note"]     = ((p.get("note") or "") +
                 f" | EXITED 100% pre-EPS at 8/19 close {PX} {TS}: sold {sh} sh = {rl:+}. Closed.").strip()

# reflect the closing basis in the mark so the ledger P&L matches the fill
if "wmt_long" in mk:
    mk["wmt_long"]["mark"] = PX
    mk["wmt_long"]["spot"] = PX
    mk["wmt_long"]["detail"] = f"closed 267 sh @ {PX} (8/19 close, pre-EPS)"

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk,  open(MKF, "w", encoding="utf-8"), indent=1)
append_order(ts=TS, id="wmt_long", sym=p["sym"], action="cut", side="Long", qty=sh, unit="sh",
             px=PX, kind="equity", detail="100% liquidation at 8/19 close (pre-EPS)",
             usd=round(PX * sh), realized=rl, status="filled")
print(f"WMT closed: sold {sh} sh @ {PX} = {rl:+}.")
