"""
close_opt_now.py - close option position(s) IN FULL at the current live mark (remark_options.price, chain mid).
  python close_opt_now.py --ids dell_bw_cc [--why "..."] [--tag 11:28]
Debit positions are SOLD at the mark, credit (short) positions BOUGHT BACK at the mark. Books realized, contracts 0, closed,
logs the blotter row. IDEMPOTENT (closed positions are skipped). Used with close_at.py for buy-write exits (stock + call).
Logs to close_at.log.
  --at-mark : fill at the STORED mark and its timestamp (option_marks.json, e.g. the 16:00 closing mark) instead of a live quote.
              Only on Brad's explicit instruction ("exit at the closing prints") - it books at an earlier time than now.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, argparse
from datetime import datetime
from pathlib import Path
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
from remark_options import price
from order_log import append_order
ap = argparse.ArgumentParser(); ap.add_argument("--ids", required=True); ap.add_argument("--why", default="desk exit (Brad)"); ap.add_argument("--tag", default=""); ap.add_argument("--at-mark", action="store_true"); ap.add_argument("--ibkr", action="store_true")   # --ibkr: IBKR two-sided mids (deploy_kelly_tranche.ib_price)
a = ap.parse_args()
LOG = D / "close_at.log"
def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
pp = D / "web/data/option_positions.json"; P = json.loads(pp.read_text(encoding="utf-8")); by = {p["id"]: p for p in P}
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
for pid in a.ids.split(","):
    p = by.get(pid)
    if not p or p.get("closed") or not int(p.get("contracts") or 0): log(f"{pid}: not open - skip"); continue
    if a.at_mark:
        mk = json.loads((D / "web/data/option_marks.json").read_text(encoding="utf-8")).get(pid) or {}
        pr = {"mark": mk.get("mark"), "spot": mk.get("spot")}; TS = (mk.get("asof") or TS)[:16]
        if pr["mark"] is None: log(f"{pid}: no stored mark - NOT closed"); continue
    elif a.ibkr:
        from deploy_kelly_tranche import ib_price
        pr = ib_price(p)
        if pr: log(f"{pid}: {pr['detail']}")
    else:
        pr = price(p)
    if not pr or pr.get("mark") is None: log(f"{pid}: no live mark - NOT closed"); continue
    px = float(pr["mark"]); q = int(p["contracts"]); mult = float(p.get("mult", 100)); e = float(p["entry_prem"])
    credit = p.get("premium_kind") == "credit"
    rl = round(((e - px) if credit else (px - e)) * mult * q)
    p["realized"] = round(float(p.get("realized", 0))) + rl; p["contracts"] = 0; p["closed"] = True
    p["exit_px"] = px; p["exit_dt"] = TS; p["note"] = p.get("note", "") + f" | DESK close 100% {TS}: {'bought back' if credit else 'sold'} {q} @ {px:.2f} = {rl:+,}; {a.why}"
    append_order(ts=TS, id=pid, sym=p["sym"], action="cut", side=p.get("side", "Long"), qty=q, unit="ct", px=px, kind="options",
                 detail=f"DESK close 100% {a.tag or TS[-5:]} - {'bought back' if credit else 'sold'} {q} @ {px:.2f} ({'closing mark ' + TS[-5:] if a.at_mark else ('IBKR mid' if a.ibkr else 'live mark')}; spot {pr.get('spot')}); {a.why}",
                 usd=round(px * mult * q), realized=rl, status="filled")
    log(f"{pid}: {'bought back' if credit else 'sold'} {q} @ {px:.2f} = {rl:+,} (spot {pr.get('spot')})")
pp.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8")
