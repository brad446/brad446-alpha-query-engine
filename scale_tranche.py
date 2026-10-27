# AQI Trading — generic scale-in tranche: add `shares` to a long_equity/short_index position
# at the live price, blend the average, log the order. Used by the GDX tranche-2 and KRE bucket tasks.
# NOTE: detached scheduled tasks can't reach the IBKR MCP connector, so the fill price is yfinance
# (accurate for stocks — within ~0.5% of IBKR); marks can be trued-up to IBKR in-session.
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, argparse
from datetime import datetime
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.path.insert(0, ".")
from order_log import append_order

ap = argparse.ArgumentParser()
ap.add_argument("--id", required=True); ap.add_argument("--ticker", required=True)
ap.add_argument("--shares", type=int, required=True); ap.add_argument("--side", required=True)  # long | short
ap.add_argument("--tag", default="")
a = ap.parse_args()

D = r"C:/Users/bsul/Documents/weighted_ad/"; NAV = 500000
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
import time
spot = None
for _ in range(4):                                   # yfinance is flaky in detached tasks — retry before giving up
    try:
        v = float(yf.Ticker(a.ticker).fast_info["lastPrice"])
        if v > 0: spot = round(v, 2); break
    except Exception: pass
    try:
        v = float(yf.Ticker(a.ticker).history(period="1d")["Close"].iloc[-1])
        if v > 0: spot = round(v, 2); break
    except Exception: pass
    time.sleep(3)
if not spot or spot <= 0:
    print(f"ABORT: could not fetch {a.ticker} price after retries — tranche NOT filled"); sys.exit(2)

pos = json.load(open(D + "web/data/option_positions.json", encoding="utf-8"))
mk  = json.load(open(D + "web/data/option_marks.json", encoding="utf-8"))
pl  = json.load(open(D + "production_list.json", encoding="utf-8"))
cur = {p["id"]: p for p in pos}[a.id]

old = int(cur.get("shares", 0))
if old > 0:
    oe = float(cur["entry_prem"]); new = old + a.shares; ne = round((old*oe + a.shares*spot) / new, 2)
else:
    new = a.shares; ne = spot
cur["shares"] = new; cur["entry_prem"] = ne; cur["status"] = "filled"; cur.pop("pending", None)
struct = cur["structure"]; lbl = "long" if struct == "long_equity" else "short"
szp = round(new * ne / NAV * 100, 1)
mk[a.id] = {"entry": ne, "entry_dt": cur.get("open_dt"), "mark": spot, "asof": TS + " · Yahoo",
            "spot": spot, "structure": struct, "premium_kind": cur["premium_kind"],
            "detail": f"{lbl} {new} sh @ {spot:.2f}" + (f" (avg {ne})" if lbl == "long" else ""),
            "contracts": new, "mult": 1}
pl["positions"][a.id] = {"size": f"{szp}%", "since": cur.get("open_dt"), "note": cur.get("note", "")[:150]}
append_order(ts=TS, id=a.id, sym=cur["sym"], action=("buy" if a.side == "long" else "sell"), side=("Long" if a.side == "long" else "Short"),
             qty=a.shares, unit="sh", px=spot, kind=("equity" if struct == "long_equity" else "index"),
             detail=f"{a.tag} · {'+' if a.side=='long' else 'short +'}{a.shares} sh @ {spot} → {new} sh ({szp}% NAV)",
             usd=round(a.shares * spot), status="filled")
json.dump(pos, open(D + "web/data/option_positions.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk,  open(D + "web/data/option_marks.json", "w", encoding="utf-8"), indent=1)
pl["updated"] = TS; json.dump(pl, open(D + "production_list.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"{a.id}: {a.tag} +{a.shares}@{spot} -> {new} sh ({szp}% NAV)")   # ASCII only: detached tasks print through cp1252
