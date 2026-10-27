"""
pair_tranche.py - build a dollar-neutral RATIO PAIR in tranches at given minutes' 1-min prints.
  python pair_tranche.py --stem sphb_splv --long SPHB --short SPLV --usd 125000 --frac 0.25 --time 09:35 --tag 1/4 --date 2026-09-22 [--horizon 10] [--no-rebuild]
Each tranche buys `frac` x `usd` of the long leg and shorts the same dollars of the short leg at the HH:MM 1-min close (Yahoo; retries,
then falls back to the latest print - logged). Legs: <stem>_<long>, <stem>_<short>; sym carries "LONG/SHORT" so time_rung pairs them; the
pair must be in tripwires.py _PAIRS for the ratio ladder. IDEMPOTENT per tag. --date guards against a missed task firing on another day.
Logs to pair_tranche.log. First use: SPHB/SPLV (Brad 2026-09-22, from the Advisor ratio-spread model), 10% per leg in 4 x 25%.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, time, argparse, subprocess
from datetime import datetime
from pathlib import Path
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
from order_log import append_order
ap = argparse.ArgumentParser()
for k in ("stem", "long", "short", "time", "tag", "date"): ap.add_argument("--" + k, required=True)
ap.add_argument("--usd", type=float, required=True); ap.add_argument("--frac", type=float, required=True)
ap.add_argument("--horizon", type=int, default=10); ap.add_argument("--no-rebuild", action="store_true")
ap.add_argument("--note", default="", help="position note (source + sizing); replaces the SPHB/SPLV default text")
a = ap.parse_args()
LOG = D / "pair_tranche.log"
def log(s):
    print(s); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
TODAY = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
if TODAY != a.date: log(f"{a.stem} {a.tag}: scheduled for {a.date}, today is {TODAY} - NOT filled"); sys.exit(0)
TS = f"{TODAY} {a.time}"; pair = f"{a.long}/{a.short}"
pp = D / "web/data/option_positions.json"
def prints(hhmm):
    last = None
    for _ in range(10):
        try:
            x = yf.download([a.long, a.short], period="1d", interval="1m", prepost=False, progress=False, auto_adjust=False)["Close"]
            x.index = x.index.tz_convert("America/New_York"); x = x[x.index.strftime("%Y-%m-%d") == TODAY]   # TODAY's bars only - Yahoo pre-open serves yesterday's session
            sub = x[x.index.strftime("%H:%M") <= hhmm].ffill()
            if len(sub): last = sub.iloc[-1]
            if len(sub) and sub.index[-1].strftime("%H:%M") == hhmm and last.notna().all(): return float(last[a.long]), float(last[a.short]), "print"
        except Exception: pass
        time.sleep(10)
    return (float(last[a.long]), float(last[a.short]), "latest") if last is not None and last.notna().all() else (None, None, "none")
pl_, ps_, how = prints(a.time)
if pl_ is None: log(f"{a.stem} {a.tag}: no prices - NOT filled"); sys.exit(1)
pos = json.loads(pp.read_text(encoding="utf-8")); by = {p["id"]: p for p in pos}
ids = {a.long: f"{a.stem}_{a.long.lower()}", a.short: f"{a.stem}_{a.short.lower()}"}
if any(a.tag in (by.get(i, {}).get("tranche_log") or []) for i in ids.values()): log(f"{a.stem} {a.tag}: already filled - skip"); sys.exit(0)
# ADD GUARD (2026-09-23, after RMBS): never add to a pair that has exited or whose ratio ladder has fired - it is managed, not built
_lp, _sp = by.get(ids[a.long], {}), by.get(ids[a.short], {})
if _lp.get("closed") or _sp.get("closed") or _lp.get("pair_tp_fired") or _lp.get("pair_cl_fired"):
    log(f"{a.stem} {a.tag}: NO ADD - the pair has exited or its ratio ladder has fired"); sys.exit(0)
usd = a.usd * a.frac
_fills = {}
for tk, side, px in ((a.long, "Long", pl_), (a.short, "Short", ps_)):
    pid = ids[tk]; q = int(usd // px); _fills[pid] = px
    p = by.get(pid)
    if p is None:
        p = {"id": pid, "ticker": tk, "sym": f"{tk} {side.lower()} - {pair} ratio ({a.usd * 2 / 12500:.0f}% gross)", "side": side,
             "structure": "long_equity" if side == "Long" else "short_index", "shares": 0, "contracts": None, "mult": 1,
             "premium_kind": "debit" if side == "Long" else "credit", "entry_prem": px, "open_dt": TODAY, "status": "filled", "realized": 0,
             "orig_qty": 0, "tp_fired": [], "cl_fired": [], "ladder_exempt": True, "pair_ladder": pair, "horizon_d": a.horizon, "horizon_src": "manual", "tranche_log": [],
             "note": a.note or (f"{pair} pair (Brad {TODAY}, Advisor ratio-spread model: long {a.long} / short {a.short}), 10-day edge. 10% gross = ~${a.usd:,.0f} per leg in 4 x 25% tranches; "
                     f"ratio ladder via tripwires; {a.horizon}-session horizon.")}
        pos.append(p); by[pid] = p
    old = int(p.get("shares") or 0); new = old + q
    p["entry_prem"] = round((float(p["entry_prem"]) * old + px * q) / new, 4) if old else px
    p["shares"] = new; p["orig_qty"] = new; p["tranche_log"] = (p.get("tranche_log") or []) + [a.tag]
    p["note"] += f" | T{a.tag} {TS}: {'bought' if side == 'Long' else 'shorted'} {q} @ {px:.2f} ({how}) -> {new} sh, avg {p['entry_prem']:.2f}"
    append_order(ts=TS, id=pid, sym=p["sym"], action="open" if not old else "add", side=side, qty=q, unit="sh", px=round(px, 2),
                 kind="equity" if side == "Long" else "index", detail=f"PAIR TRANCHE {a.tag} {pair} - {'bought' if side == 'Long' else 'shorted'} {q} {tk} @ {px:.2f} ({a.time} {how}); now {new} sh",
                 usd=round(px * q), realized=None, status="filled")
    log(f"{a.stem} {a.tag}: {'BUY' if side == 'Long' else 'SHORT'} {q} {tk} @ {px:.2f} ({how}) -> {new} sh avg {p['entry_prem']:.2f}")
pp.write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8")
# RE-BASE THE WATER MARKS (2026-09-25): an add moves the blended entry, and tripwires judges the pair ladder's trough/peak (each leg's
# run_lo/run_hi) against that entry. Left alone, a PRE-add extreme is measured against a POST-add entry it never traded against - the
# SPHB/SPLV 2x add turned a Sep 22 low (-2.3% vs the old entry) into a false -3.1% L1 cut. Extremes restart at this fill.
_mp = D / "web/data/option_marks.json"; _mk = json.loads(_mp.read_text(encoding="utf-8"))
for _pid, _px in _fills.items():
    _m = _mk.setdefault(_pid, {}); _m["run_hi"] = _m["run_lo"] = round(_px, 4); _m["rebased"] = f"{TS} {a.tag}"
    _m["entry"] = by[_pid]["entry_prem"]          # the BLENDED entry - the book's P&L reads the marks entry (it kept the 1st tranche's before 2026-09-25)
_mp.write_text(json.dumps(_mk, indent=1), encoding="utf-8")
if not a.no_rebuild:
    for s in ("remark_options.py", "live_protocol.py", "risk_model.py", "pnl_history.py", "aqi_trading.py"):
        subprocess.run([r"C:\Python314\python.exe", s], cwd=str(D), capture_output=True)
    subprocess.run([r"C:\Program Files\nodejs\npx.cmd", "wrangler", "pages", "deploy", "web_trading/", "--project-name=aqi-trading", "--branch=main", "--commit-dirty=true"],
                   cwd=str(D), capture_output=True, env={**__import__("os").environ, "CI": "true", "WRANGLER_SEND_METRICS": "false"})
    log(f"{a.stem} {a.tag}: book rebuilt + terminal deployed")
