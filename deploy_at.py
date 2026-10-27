"""
deploy_at.py - one-shot GATED deployment of Testing-15 ideas at a given minute's 1-min print (Brad, 2026-09-21: "deploy the XLK/XLP,
VYM, SPY/XLE and MSTR/IBIT trades at 3:58 in one fell swoop - IF we determine that today's moves do not impact the study's potential
P&L too much").
  python deploy_at.py --time 15:58 [--dry] [--no-rebuild]

THE GATE (re-run on the execution print itself, not on a morning read):
  every signal was measured from its reference close (Friday 2026-09-18). An idea is BOOKED only if
     used  = (move since the reference close, in the trade's favour) / (the study's median expected move)  <= 50%
     and the move against it has not breached the study's own adverse yardstick (p25 of outcomes, or -2 daily sd when no p25)
  -> most of the expected edge must still be ahead of the entry, and the setup must not be broken.
  Ideas the house Kelly sizes at ZERO are not booked whatever the gate says (XLK/XLP: +0.68% median is too small for its volatility).
Sizing: house quarter-Kelly on the Testing-15 numbers, floor 3.5%, cap 7.5% of the $1.25M NAV. Pairs = dollar-neutral legs, each leg
= the allocation; they ride the RATIO ladder (tripwires.py _PAIRS) and the pair time rung (21 sessions). IDEMPOTENT per id. Logs deploy_at.log.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, time, argparse, subprocess, warnings
from datetime import datetime
from pathlib import Path
warnings.filterwarnings("ignore")
D = Path(r"C:/Users/bsul/Documents/weighted_ad"); sys.path.insert(0, str(D))
import pandas as pd, numpy as np, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
ap = argparse.ArgumentParser(); ap.add_argument("--time", required=True); ap.add_argument("--dry", action="store_true"); ap.add_argument("--no-rebuild", action="store_true")
a = ap.parse_args()
NAV, FLOOR, CAP = 1250000, 0.035, 0.075
REF_DATE = "2026-09-18"                                   # the signals' reference close
# name, legs [(ticker, side)], win%, n, median %, adverse limit % (None -> -2 daily sd), id stem, horizon label
IDEAS = [("VYM", [("VYM", "Long")], 77, 128, 2.63, None, "vym_t15", "Ensemble #8 decile extreme, ~21d"),
         ("SPY/XLE", [("SPY", "Long"), ("XLE", "Short")], 60, 80, 3.07, -4.2, "sxe_t15", "Weekly Spreads weekly hammer, ~4 wk"),
         ("MSTR/IBIT", [("MSTR", "Long"), ("IBIT", "Short")], 62, 43, 3.42, -2.2, "mi_t15", "Weekly Spreads weekly hammer (+Ensemble, STORM), ~2 wk"),
         ("XLK/XLP", [("XLK", "Long"), ("XLP", "Short")], 69, 32, 0.68, None, "kp_t15", "Ensemble bullish outside-reversal week, ~21d")]
LOG = D / "deploy_at.log"
def log(s):
    print(s)
    if not a.dry: LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
def kelly(w, n, med):
    p = (w / 100 * n + 12.5) / (n + 25); b = min(med, 8) / 3
    return max(p - (1 - p) / b, 0) / 4
TODAY = pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d"); TS = f"{TODAY} {a.time}"
tks = sorted({t for _, legs, *_ in IDEAS for t, _ in legs})
d1 = yf.download(tks, period="3mo", interval="1d", progress=False, auto_adjust=False)["Close"]
ref = d1[d1.index.strftime("%Y-%m-%d") == REF_DATE].iloc[0]
hist = d1[d1.index.strftime("%Y-%m-%d") <= REF_DATE]
def prints_at(hhmm):
    last = None
    for _ in range(8):
        try:
            x = yf.download(tks, period="1d", interval="1m", prepost=False, progress=False, auto_adjust=False)["Close"]
            x.index = x.index.tz_convert("America/New_York"); sub = x[x.index.strftime("%H:%M") <= hhmm].ffill()
            last = sub.iloc[-1]
            if sub.index[-1].strftime("%H:%M") == hhmm and last.notna().all(): return last, "print"
        except Exception: pass
        if a.dry: break
        time.sleep(8)
    return last, "latest"
px, how = prints_at(a.time)
if px is None: log("no prices - NOTHING deployed"); sys.exit(1)

pp = D / "web/data/option_positions.json"; plp = D / "production_list.json"
pos = json.loads(pp.read_text(encoding="utf-8")); pl = json.loads(plp.read_text(encoding="utf-8")); ids = {p["id"] for p in pos}
booked = []
log(f"== deploy gate @ {a.time} ({how}) vs {REF_DATE} close")
for name, legs, w, n, med, adv, stem, basis in IDEAS:
    lvl = lambda row: float(row[legs[0][0]]) / float(row[legs[1][0]]) if len(legs) == 2 else float(row[legs[0][0]])
    ser = (hist[legs[0][0]] / hist[legs[1][0]]) if len(legs) == 2 else hist[legs[0][0]]
    sd = float(ser.pct_change().tail(20).std() * 100)
    mv = (lvl(px) / lvl(ref) - 1) * 100; used = mv / med * 100; lim = adv if adv is not None else -2 * sd
    q = kelly(w, n, med); alloc = 0 if q <= 0 else min(max(q, FLOOR), CAP)
    ok = used <= 50 and mv >= lim and alloc > 0
    why = ("PASS" if ok else "SKIP") + f": move {mv:+.2f}% = {used:+.0f}% of the {med:+.2f}% expected; adverse limit {lim:+.2f}%; Kelly {q*100:.1f}% -> alloc {alloc*100:.1f}%"
    if alloc == 0: why += " (Kelly zero - not deployable)"
    elif used > 50: why += " (edge spent)"
    elif mv < lim: why += " (setup broken)"
    log(f"  {name:10} {why}")
    if not ok or any(i.startswith(stem) for i in ids): continue
    usd = alloc * NAV; tag = f"{name} ratio ({alloc*100:.1f}% pair)" if len(legs) == 2 else f"({alloc*100:.1f}%)"
    for t, side in legs:
        pid = f"{stem}_{t.lower()}" if len(legs) == 2 else stem
        price = float(px[t]); qty = int(usd // price)
        spec = {"id": pid, "ticker": t, "sym": (f"{t} {side.lower()} - {tag}" if len(legs) == 2 else f"{t} long {tag} - Testing 15"),
                "side": side, "structure": "long_equity" if side == "Long" else "short_index", "shares": qty, "contracts": None, "mult": 1,
                "premium_kind": "debit" if side == "Long" else "credit", "entry_prem": price, "open_dt": TODAY, "status": "filled", "realized": 0,
                "orig_qty": qty, "tp_fired": [], "cl_fired": [], "ladder_exempt": len(legs) == 2,
                "note": f"Testing 15 deploy {TS} (Brad): {basis}. Study {w}% win, median {med:+.2f}%, n{n}. Gate at the {a.time} print: {why}. "
                        + ("Pair: dollar-neutral legs, each ~${:,.0f}; ratio ladder TP +4/8/12/16% / cut -3/6/9/12% (tripwires), 21-session pair horizon.".format(usd) if len(legs) == 2
                           else "Per-leg 20-30-30-20 auto-ladder; 10-session horizon.")}
        booked.append(spec)
        if not a.dry:
            from order_log import append_order
            append_order(ts=TS, id=pid, sym=spec["sym"], action="open", side=side, qty=qty, unit="sh", px=round(price, 2),
                         kind="equity" if side == "Long" else "index", detail=f"DEPLOY Testing 15 - {'bought' if side == 'Long' else 'shorted'} {qty} {t} @ {price:.2f} ({a.time} {how}); {name} gate PASS",
                         usd=round(price * qty), realized=None, status="filled")
            pl["positions"][pid] = {"size": f"{alloc*100:.1f}%", "since": TODAY, "note": spec["note"][:150]}
        log(f"     {'DRY ' if a.dry else ''}{'BUY ' if side == 'Long' else 'SHORT'} {qty} {t} @ {price:.2f}  (~${price*qty:,.0f})")
if booked and not a.dry:
    pos = json.loads(pp.read_text(encoding="utf-8")); pos += booked            # re-read: a pass may have written meanwhile
    pp.write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8"); plp.write_text(json.dumps(pl, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"booked {len(booked)} leg(s)")
    if not a.no_rebuild:
        for s in ("live_protocol.py", "risk_model.py", "pnl_history.py", "build_radar_slate.py", "aqi_trading.py"):
            subprocess.run([r"C:\Python314\python.exe", s], cwd=str(D), capture_output=True)
elif not booked:
    log("nothing passed the gate - NOTHING deployed")
