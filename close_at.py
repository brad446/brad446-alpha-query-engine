"""
close_at.py — close a list of equity legs IN FULL at a given time's completed 1-min print (desk exit).
  python close_at.py --ids spy_short_sx,xli_long_sx --time 13:28 [--why "SPY/XLI spread flattened (Brad)"]
Fills each leg at the 1-min close AT hh:mm (yfinance; falls back to the latest print), books the exit
(realized vs entry, shares 0, closed true), logs a `sell` in the blotter with the leg's side, marks the
exit, then rebuilds the book and deploys the terminal. IDEMPOTENT per id/timestamp. Logs to close_at.log.
Used from one-shot scheduled tasks (AQI_Close_HHMM) — more reliable than a long in-session wait.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, time, argparse, subprocess, warnings
from datetime import datetime
from pathlib import Path
warnings.filterwarnings("ignore")
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
from order_log import append_order
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
ap = argparse.ArgumentParser(); ap.add_argument("--ids", required=True); ap.add_argument("--time", required=True); ap.add_argument("--why", default="desk exit (Brad)"); ap.add_argument("--no-rebuild", action="store_true"); ap.add_argument("--ibkr", action="store_true")   # --ibkr: fill at the IBKR live two-sided MID at run time (Brad 2026-10-12: use IBKR)   # slot sits just before a :00/:30 hourly pass -> let that pass rebuild/deploy
a = ap.parse_args()
LOG = D / "close_at.log"
def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
DT = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d"); TS = f"{DT} {a.time}"
pp = D / "web/data/option_positions.json"; mp = D / "web/data/option_marks.json"; op = D / "web/data/order_log.json"
ol = json.loads(op.read_text(encoding="utf-8")) if op.exists() else []
d = json.loads(pp.read_text(encoding="utf-8")); m = json.loads(mp.read_text(encoding="utf-8"))
byid = {x["id"]: x for x in d}
def print_at(tk, hhmm):
    last = None
    for _ in range(8):
        try:
            x = yf.download(tk, period="1d", interval="1m", prepost=False, progress=False, auto_adjust=False)
            c = x["Close"]; c = c.iloc[:, 0] if hasattr(c, "columns") else c; c = c.dropna(); c.index = c.index.tz_convert("America/New_York")
            sub = c[c.index.strftime("%H:%M") <= hhmm]; last = round(float(c.iloc[-1]), 2)
            if len(sub) and sub.index[-1].strftime("%H:%M") == hhmm: return round(float(sub.iloc[-1]), 2), "print"
        except Exception: pass
        time.sleep(8)
    return last, "latest"
done = 0
for pid in [s.strip() for s in a.ids.split(",") if s.strip()]:
    p = byid.get(pid)
    if not p or p.get("closed") or int(p.get("shares") or 0) <= 0: log(f"{pid}: not open — skip"); continue
    if any(o.get("id") == pid and o.get("ts") == TS and o.get("action") in ("sell", "cover") for o in ol): log(f"{pid}: already closed at {TS} — skip"); continue
    if a.ibkr:
        from deploy_kelly_tranche import ib_spot
        px, how = ib_spot(p["ticker"]), "IBKR mid"
        px = round(px, 2) if px else None
    else:
        px, how = print_at(p["ticker"], a.time)
    if px is None: log(f"{pid}: no price — NOT closed"); continue
    q = int(p["shares"]); e = float(p["entry_prem"]); mult = float(p.get("mult") or 1); short = p.get("side") == "Short"
    rl = round(((e - px) if short else (px - e)) * q * mult)
    p["realized"] = round(float(p.get("realized", 0))) + rl; p["shares"] = 0; p["closed"] = True
    p["note"] = (p.get("note", "") or "") + f" | EXIT {TS}: {'covered' if short else 'sold'} {q} @ {px} ({how}) -> {rl:+,}. {a.why}"
    append_order(ts=TS, id=pid, sym=p["sym"], action=("cover" if short else "sell"), side=p.get("side", "Long"), qty=q, unit="sh", px=px,
                 kind=("equity" if p["structure"] == "long_equity" else "index"), detail=f"DESK close 100% @ {a.time} {how} — {'covered' if short else 'sold'} {q} sh @ {px}; {a.why}",
                 usd=round(px * q * mult), realized=rl, status="filled")
    m.setdefault(pid, {}).update({"mark": px, "spot": px, "asof": f"{TS} EXIT", "contracts": 0})
    log(f"{pid}: {'covered' if short else 'sold'} {q} @ {px} ({how}) = {rl:+,}"); done += 1
pp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8"); mp.write_text(json.dumps(m, indent=1), encoding="utf-8")
if done and a.no_rebuild:
    log(f"closed {done} leg(s) at {TS}; rebuild left to the next hourly pass")
elif done:
    PY = r"C:\Python314\python.exe"
    for s in ("live_protocol.py", "risk_model.py", "pnl_history.py", "build_radar_slate.py", "aqi_trading.py"):
        subprocess.run([PY, s], cwd=str(D), capture_output=True)
    subprocess.run([r"C:\Program Files\nodejs\npx.cmd", "wrangler", "pages", "deploy", "web_trading/", "--project-name=aqi-trading", "--branch=main", "--commit-dirty=true"], cwd=str(D), capture_output=True)
    log(f"closed {done} leg(s) at {TS}; book rebuilt + deployed")
