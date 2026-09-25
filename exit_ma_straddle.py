# Cover the MA short straddle ENTIRELY at the current (9:55) mark — buy to close all 3.
# Short vol: profit = (entry credit - buy-back value) x 100 x contracts. Run after remark.
import json
from datetime import datetime
from order_log import append_order
TS=datetime.now().strftime("%Y-%m-%d %H:%M")
POS=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos=json.load(open(POS,encoding="utf-8")); mk=json.load(open(MKF,encoding="utf-8"))
p=[x for x in pos if x.get("id")=="ma_straddle"][0]
if p.get("closed"):
    print("ma_straddle already closed."); raise SystemExit(0)
ct=int(p.get("contracts") or 0)
if ct<=0:
    print("ma_straddle has 0 contracts."); raise SystemExit(0)
m=mk.get("ma_straddle") or {}
px=float(m.get("mark") if m.get("mark") is not None else p["entry_prem"])
mult=float(p.get("mult") or 100); e=float(p["entry_prem"])
rl=round((e-px)*mult*ct)                      # short straddle: profit as value decays
p["contracts"]=0; p["closed"]=True
p["realized"]=round(float(p.get("realized") or 0))+rl
p["note"]=((p.get("note") or "")+f" | COVERED ENTIRELY at 9:55 {TS}: bought back {ct} @ {px} = {rl:+}. Closed short vol.").strip()
mk.setdefault("ma_straddle",{})["mark"]=px; mk["ma_straddle"]["spot"]=px
json.dump(pos,open(POS,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump(mk,open(MKF,"w",encoding="utf-8"),indent=1)
append_order(ts=TS,id="ma_straddle",sym=p["sym"],action="cut",side="Short",qty=ct,unit="ct",px=px,kind="option",
             detail="cover MA short straddle entirely (9:55 exit)",usd=round(px*mult*ct),realized=rl,status="filled")
print(f"MA straddle covered: bought back {ct} @ {px} = {rl:+}. Total realized now {p['realized']:+}.")
