# CL Dec26/Dec27 calendar watcher — runs inside the hourly update.
# Marks clz26_z27_cal to the LIVE spread (CLZ26.NYM - CLZ27.NYM) and auto-fires the
# custom take-profit ladder (cover as the spread falls). No-op safe if the position is
# gone/closed or the fetch fails (keeps the existing mark).
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json
from datetime import datetime
try:
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
except Exception:
    raise SystemExit(0)
from order_log import append_order

POS=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
TS=datetime.now().strftime("%Y-%m-%d %H:%M")
STOP=12.05

pos=json.load(open(POS,encoding="utf-8")); mk=json.load(open(MKF,encoding="utf-8"))
p=next((x for x in pos if x.get("id")=="clz26_z27_cal"),None)
if p is None or p.get("closed"):
    print("cl_watch: no open CL calendar - skip."); raise SystemExit(0)

def leg(t):
    try:
        h=yf.Ticker(t).history(period="2d")["Close"].dropna()
        return round(float(h.iloc[-1]),3) if len(h) else None
    except Exception:
        return None
a,b=leg("CLZ26.NYM"),leg("CLZ27.NYM")
if a is None or b is None:
    print("cl_watch: CLZ26/CLZ27 fetch failed - keeping existing mark."); raise SystemExit(0)
spread=round(a-b,3)
mk.setdefault("clz26_z27_cal",{})["mark"]=spread; mk["clz26_z27_cal"]["spot"]=spread

entry=float(p["entry_prem"]); lad=p.get("tp_ladder") or []
have=int(p.get("shares") or 0); fired_now=0; realized_add=0
for i,r in enumerate(lad):
    if r.get("status")!="fired" and spread<=r["px"] and have>0:     # spread traded through this rung -> take profit
        ct=min(int(r["ct"]),have); rl=round((entry-r["px"])*1000*ct)
        realized_add+=rl; have-=ct; r["status"]="fired"; fired_now+=1
        append_order(ts=TS,id="clz26_z27_cal",sym="CLZ26/CLZ27",action="trim",side="Short",qty=ct,unit="ct",px=r["px"],
                     kind="futures",detail=f"AUTO take-profit rung {r.get('pct')}% @ {r['px']} (cl_watch)",usd=round(r["px"]*1000*ct),realized=rl,status="filled")
p["shares"]=have
if realized_add:
    p["realized"]=round(float(p.get("realized") or 0))+realized_add
    p["note"]=(p.get("note") or "")+f" | {TS} cl_watch fired {fired_now} rung(s) at spread {spread} = +${realized_add:,}; {have} ct left."
if have<=0:
    p["closed"]=True; p["note"]=(p.get("note") or "")+f" | {TS} CL ladder complete - fully covered."
warn = " *** STOP WATCH: spread >= 12.05 (check the WEEKLY close rule) ***" if spread>=STOP else ""
json.dump(pos,open(POS,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump(mk,open(MKF,"w",encoding="utf-8"),indent=1)
print(f"cl_watch: CLZ26 {a} - CLZ27 {b} = spread {spread}; fired {fired_now} rung(s) (+${realized_add:,}); {have} ct open.{warn}")
