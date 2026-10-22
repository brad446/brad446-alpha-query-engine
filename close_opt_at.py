"""
close_opt_at.py — close OPTION positions IN FULL at a scheduled time, at the live package mid (desk exit).
  python close_opt_at.py --ids mrvl_short_put,arm_short_put --tag 9:58 [--why "..."] [--no-rebuild]
Prices each position through remark_options.price() (the same live-chain mid the mark chain uses: single
legs, credit/debit spreads, flies), books the exit — credit: (entry − mid) × mult × contracts, debit:
(mid − entry) × … — sets contracts 0 / closed, logs a `cover` (credit) or `sell` (debit) in the blotter.
Misprint guard: a mid that jumps >50% vs the last stored mark while the underlying moved <3% is re-quoted
(3 tries, 20s apart) before it is accepted. IDEMPOTENT per id/day/tag. Logs to close_opt_at.log.
--no-rebuild: leave the rebuild + deploy to the next hourly pass (use when the slot sits right before :00/:30).
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, time, argparse, subprocess, warnings
from datetime import datetime
from pathlib import Path
warnings.filterwarnings("ignore")
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
from order_log import append_order
from remark_options import price
import pandas as pd
ap = argparse.ArgumentParser(); ap.add_argument("--ids", required=True); ap.add_argument("--tag", required=True)
ap.add_argument("--why", default="desk exit (Brad)"); ap.add_argument("--no-rebuild", action="store_true")
a = ap.parse_args()
LOG = D / "close_opt_at.log"
def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
NOW = pd.Timestamp.now(tz="America/New_York"); TS = NOW.strftime("%Y-%m-%d %H:%M"); DT = TS[:10]
pp = D / "web/data/option_positions.json"; mp = D / "web/data/option_marks.json"; op = D / "web/data/order_log.json"
ol = json.loads(op.read_text(encoding="utf-8")) if op.exists() else []
done = 0
for pid in [s.strip() for s in a.ids.split(",") if s.strip()]:
    d = json.loads(pp.read_text(encoding="utf-8")); m = json.loads(mp.read_text(encoding="utf-8"))
    p = next((x for x in d if x["id"] == pid), None)
    q = int((p or {}).get("contracts") or 0)
    if not p or p.get("closed") or q <= 0: log(f"{pid}: not open — skip"); continue
    if any(o.get("id") == pid and o.get("date") == DT and f"@ {a.tag}" in str(o.get("detail", "")) for o in ol): log(f"{pid}: already closed for tag {a.tag} — skip"); continue
    prev = m.get(pid, {}); pm = prev.get("mark"); ps = prev.get("spot"); quote = None
    for k in range(3):
        try: quote = price(p)
        except Exception as e: quote = None; log(f"{pid}: quote error {str(e)[:80]}")
        if quote and quote.get("mark") is not None:
            mid = float(quote["mark"])
            jump = abs(mid / float(pm) - 1) if pm else 0; umove = abs(float(quote.get("spot") or 0) / float(ps) - 1) if ps else 0
            if not (jump > 0.50 and umove < 0.03) or k == 2: break
            log(f"{pid}: mid {mid} vs last mark {pm} ({jump*100:+.0f}%) with underlying {umove*100:.1f}% — re-quoting ({k+1}/3)")
        time.sleep(20)
    if not quote or quote.get("mark") is None: log(f"{pid}: no live quote — NOT closed"); continue
    mid = round(float(quote["mark"]), 2); e = float(prev.get("entry", p.get("entry_prem"))); mult = float(p.get("mult") or 100)
    credit = p.get("premium_kind") == "credit"
    rl = round(((e - mid) if credit else (mid - e)) * mult * q)
    p["realized"] = round(float(p.get("realized", 0))) + rl; p["contracts"] = 0; p["closed"] = True
    p["note"] = (p.get("note", "") or "") + f" | EXIT {TS} (@ {a.tag}): {'bought back' if credit else 'sold'} {q} ct @ {mid} ({quote.get('detail','')}) -> {rl:+,}. {a.why}"
    append_order(ts=TS, id=pid, sym=p["sym"], action=("cover" if credit else "sell"), side=p.get("side", "Short" if credit else "Long"), qty=q, unit="ct", px=mid,
                 kind="options", detail=f"DESK close 100% @ {a.tag} — {'bought back' if credit else 'sold'} {q} ct @ {mid} ({quote.get('detail','')}); {a.why}",
                 usd=round(mid * mult * q), realized=rl, status="filled")
    m.setdefault(pid, {}).update({"mark": mid, "spot": quote.get("spot"), "asof": f"{TS} EXIT", "contracts": 0})
    pp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8"); mp.write_text(json.dumps(m, indent=1), encoding="utf-8")
    log(f"{pid}: {'bought back' if credit else 'sold'} {q} ct @ {mid} (entry {e}) = {rl:+,}"); done += 1
if done and not a.no_rebuild:
    PY = r"C:\Python314\python.exe"
    for s in ("live_protocol.py", "risk_model.py", "pnl_history.py", "build_radar_slate.py", "aqi_trading.py"):
        subprocess.run([PY, s], cwd=str(D), capture_output=True)
    subprocess.run([r"C:\Program Files\nodejs\npx.cmd", "wrangler", "pages", "deploy", "web_trading/", "--project-name=aqi-trading", "--branch=main", "--commit-dirty=true"], cwd=str(D), capture_output=True)
    log(f"closed {done} option position(s) @ {a.tag}; book rebuilt + deployed")
elif done:
    log(f"closed {done} option position(s) @ {a.tag}; rebuild left to the next hourly pass")
