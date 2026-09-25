# Exit NEE and AMZN long stock in full at the ~10:58 mark. Run after remark.
import json
from datetime import datetime
from order_log import append_order
TS=datetime.now().strftime("%Y-%m-%d %H:%M")
POS=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos=json.load(open(POS,encoding="utf-8")); mk=json.load(open(MKF,encoding="utf-8"))
by={p.get("id"):p for p in pos}
for pid in ("nee_long","amzn_long"):
    p=by.get(pid)
    if p is None or p.get("closed"):
        print(f"{pid}: not open - skip"); continue
    sh=int(p.get("shares") or 0)
    if sh<=0:
        print(f"{pid}: 0 shares - skip"); continue
    m=mk.get(pid) or {}; px=float(m.get("mark") if m.get("mark") is not None else p["entry_prem"])
    e=float(p["entry_prem"]); mult=float(p.get("mult") or 1)
    rl=round((px-e)*mult*sh)
    p["shares"]=0; p["closed"]=True
    p["realized"]=round(float(p.get("realized") or 0))+rl
    p["note"]=(p.get("note") or "")+f" | EXITED IN FULL at 10:58 {TS}: sold {sh} sh @ {px} = {rl:+}. Closed."
    mk.setdefault(pid,{})["mark"]=px; mk[pid]["spot"]=px
    append_order(ts=TS,id=pid,sym=p["sym"],action="cut",side="Long",qty=sh,unit="sh",px=px,kind="equity",
                 detail="full exit at 10:58",usd=round(px*mult*sh),realized=rl,status="filled")
    print(f"{pid}: sold {sh} @ {px} = {rl:+}. Closed.")
json.dump(pos,open(POS,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump(mk,open(MKF,"w",encoding="utf-8"),indent=1)
