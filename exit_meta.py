# Book META's buy-write STOCK leg as the ladder should have run it (per desk):
#   R1 take-profit 20% @ L1 (605.03), balance 80% out at Cut-1 (564.31 — breakeven
#   stop at entry slipped to -3%). Stock closed; short 580 call kept open.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
P = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"

pos = json.load(open(P, encoding="utf-8"))
meta = [p for p in pos if p["id"] == "meta_stock"][0]
entry = 581.76
r1_sh, r1_px = 16, 605.03                      # 20% take-profit at the level-1 exit
c1_sh, c1_px = 64, 564.31                      # 80% balance out at Cut-1 (-3%)
r1_rl = round((r1_px - entry) * r1_sh)         # +372
c1_rl = round((c1_px - entry) * c1_sh)         # -1117
net = r1_rl + c1_rl

meta["shares"] = 0
meta["closed"] = True
meta["realized"] = net
meta["orig_qty"] = 80
meta["tp_fired"] = [0]
meta["cl_fired"] = [0]
meta["note"] = ((meta.get("note") or "") +
    f" | EXITED {TS} (as-should-have-run): R1 20% (16sh) @ {r1_px} = {r1_rl:+}; "
    f"balance 80% (64sh) out at Cut-1 {c1_px} = {c1_rl:+} (breakeven stop at entry slipped to -3%); "
    f"net {net:+}. Short 580 call KEPT open.").strip()

json.dump(pos, open(P, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
append_order(ts=TS, id="meta_stock", sym=meta["sym"], action="trim", side="Long", qty=r1_sh, unit="sh",
             px=r1_px, kind="equity", detail="take-profit 20% R1 @ 605.03 (L1 high print · as-should-have-run)",
             usd=round(r1_px * r1_sh), realized=r1_rl, status="filled")
append_order(ts=TS, id="meta_stock", sym=meta["sym"], action="cut", side="Long", qty=c1_sh, unit="sh",
             px=c1_px, kind="equity", detail="cut balance 80% @ Cut-1 564.31 (breakeven stop at entry slipped to -3%)",
             usd=round(c1_px * c1_sh), realized=c1_rl, status="filled")
print(f"META stock EXITED: R1 {r1_rl:+} @ {r1_px} (16sh), Cut-1 {c1_rl:+} @ {c1_px} (64sh) -> net {net:+}. Short call kept.")
