"""
pbf_trim.py — one timed 10% tranche sale of PBF (Brad, 2026-09-16: sell 10% of the original at 2:59, 3:29
and 3:59 → 70% of the original left at the close). Generic enough for any long stock position.
  python pbf_trim.py --time 14:59 [--id pbf_kelly] [--pct 10]
Fills off the completed 1-min close AT the given time (yfinance), books a `trim` in the blotter with realized
vs the position's entry, reduces `shares`, and is IDEMPOTENT: if a trim for this id at this timestamp already
exists in order_log.json it exits without selling — so a scheduled task and a manual run can never double-fill.
Logs to pbf_trim.log. The next hourly mark pass rebuilds the book and deploys.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, time, argparse, warnings
from datetime import datetime
from pathlib import Path
warnings.filterwarnings("ignore")
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
from order_log import append_order
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

ap = argparse.ArgumentParser(); ap.add_argument("--time", required=True); ap.add_argument("--id", default="pbf_kelly"); ap.add_argument("--pct", type=float, default=10.0)
a = ap.parse_args()
LOG = D / "pbf_trim.log"
def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
DT = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d"); TS = f"{DT} {a.time}"
pp = D / "web/data/option_positions.json"; mp = D / "web/data/option_marks.json"; op = D / "web/data/order_log.json"
ol = json.loads(op.read_text(encoding="utf-8")) if op.exists() else []
if any(o.get("id") == a.id and o.get("action") == "trim" and o.get("ts") == TS for o in ol):
    log(f"{a.id} {TS}: tranche already booked — skipping (idempotent)"); sys.exit(0)
d = json.loads(pp.read_text(encoding="utf-8")); p = next((x for x in d if x["id"] == a.id), None)
if not p or p.get("closed") or int(p.get("shares") or 0) <= 0:
    log(f"{a.id}: no open shares — nothing to sell"); sys.exit(0)
tk = p["ticker"]; orig = int(p.get("orig_qty") or p["shares"]); sell = min(int(round(orig * a.pct / 100)), int(p["shares"]))

def print_at(hhmm):
    """the completed 1-min close at hh:mm; retries while the bar lands, then falls back to the latest print."""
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
px, how = print_at(a.time)
if px is None: log(f"{a.id} {TS}: no price — NOT sold"); sys.exit(1)
e = float(p["entry_prem"]); rl = round((px - e) * sell); newq = int(p["shares"]) - sell
p["shares"] = newq; p["realized"] = round(float(p.get("realized", 0))) + rl
p["note"] = (p.get("note", "") or "") + f" | TRIM {TS}: sold {sell} sh @ {px} ({rl:+,}) -> {newq} left ({round(100*newq/orig)}% of original; Brad: 10%/tranche to 70% by the close)."
append_order(ts=TS, id=a.id, sym=p["sym"], action="trim", side="Long", qty=sell, unit="sh", px=px, kind="equity",
             detail=f"DESK trim {a.pct:.0f}% of original @ {a.time} {how} — sold {sell} sh @ {px}; {newq} sh ({round(100*newq/orig)}% of original) remain",
             usd=round(px * sell), realized=rl, status="filled")
pp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
m = json.loads(mp.read_text(encoding="utf-8")); m.setdefault(a.id, {})["contracts"] = newq; mp.write_text(json.dumps(m, indent=1), encoding="utf-8")
log(f"{a.id} {TS}: sold {sell} {tk} @ {px} ({how}) = {rl:+,} -> {newq} sh left")
