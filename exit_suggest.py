"""
exit_suggest.py - SUGGESTED exit levels for positions that have NO price exit (Brad, 2026-09-21: "our exit logic for the positions
do not seem to be working well in the tab").

Every open position is governed by exactly one mechanism (per-leg ladder / buy-write unit ladder / desk exit_levels). A position that is
`ladder_exempt` with no exit_levels and no unit ladder has NOTHING but the time rung - the exit_guard audit prints it as UNGUARDED.
For those, this script sizes levels to the instrument's own volatility (the house % ladder does not fit a CL calendar that moves ~10%/day
or BTC that moves ~3.7%): ATR20 on daily bars (outrights) or the 20-day average absolute daily move (calendar spreads, close-only).

   stop    = mark - 2.0 x ATR against the position        (plus a tighter 1 x ATR alternative that locks more of a winner)
   target1 = mark + 2.0 x ATR in its favour -> 50% out
   target2 = mark + 3.5 x ATR in its favour -> the rest

SUGGESTIONS ONLY - nothing here fires. They show on the terminal's Exits tab; a level becomes live only when it is written to the
position's `exit_levels` (on Brad's word), which exit_guard.py then enforces. Writes web/data/exit_suggest.json. Nightly, and on demand.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, warnings
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
D = Path(__file__).parent; sys.path.insert(0, str(D))
sys.stdout.reconfigure(encoding="ascii", errors="replace")
STOP_K, T1_K, T2_K = 2.0, 2.0, 3.5
pos = json.loads((D / "web/data/option_positions.json").read_text(encoding="utf-8"))
mk = json.loads((D / "web/data/option_marks.json").read_text(encoding="utf-8"))

def qty(p): return int((p.get("contracts") if p.get("contracts") is not None else p.get("shares")) or 0)
def unguarded(p):
    return (not p.get("closed") and p.get("status") == "filled" and qty(p) > 0 and p.get("ladder_exempt")
            and not p.get("exit_levels") and "_bw_" not in p["id"] and not p.get("pair_ladder") and not p.get("pair_lead") and not p.get("expiry"))

todo = [p for p in pos if unguarded(p)]
out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "k": {"stop": STOP_K, "t1": T1_K, "t2": T2_K}, "pos": {}}
if todo:
    ib = None
    try:
        import ib_fetch
        if ib_fetch.port_open(): ib, _ = ib_fetch.connect(None)
    except Exception as e:
        print("IBKR unavailable:", str(e)[:60])
    def bars(code):
        if ib is None: return None
        pc = ib_fetch.parse_contract(code); e = ib_fetch._SPEC_EXCH.get(pc[0]) if pc else None
        return ib_fetch.hist_spec(ib, pc[0], e, pc[1], duration="3 M", bar="1 day") if e else None
    try:
        for p in todo:
            m = mk.get(p["id"], {}); mark = m.get("mark"); e = float(m.get("entry", p["entry_prem"]))
            if mark is None: continue
            atr, how = None, ""
            if p.get("contract") and p.get("contract2"):          # calendar spread: close-only -> average absolute daily move
                a, b = bars(p["contract"]), bars(p["contract2"])
                if a is not None and b is not None:
                    s = (a["Close"] - b["Close"]).dropna()
                    if len(s) > 21: atr, how = float(s.diff().abs().tail(20).mean()), "20-day avg daily move of the spread"
            else:
                df = bars(p["contract"]) if p.get("contract") else None
                if df is None:
                    import yfinance as yf
                    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
                    df = yf.download(p["ticker"], period="3mo", progress=False, auto_adjust=False)
                    df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
                if df is not None and len(df) > 21:
                    pc = df["Close"].shift(1)
                    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
                    atr, how = float(tr.tail(20).mean()), "ATR20 (daily)"
            if not atr: print(f"  {p['id']}: no history - skipped"); continue
            sgn = 1 if p.get("side") == "Long" else -1; mult = float(p.get("mult") or 1); n = qty(p); dp = 4 if atr < 1 else 2
            stop = round(mark - sgn * STOP_K * atr, dp); t1 = round(mark + sgn * T1_K * atr, dp); t2 = round(mark + sgn * T2_K * atr, dp)
            pnl = lambda px: round((px - e) * sgn * mult * n)
            stop1 = round(mark - sgn * 1.0 * atr, dp)       # the tighter alternative: 1 x ATR (locks more of a winner, stops out on less noise)
            out["pos"][p["id"]] = {"atr": round(atr, dp), "how": how, "atr_pct": round(atr / abs(mark) * 100, 2) if mark else None, "mark": mark,
                                   "stop": stop, "stop1": stop1, "pnl_stop1": pnl(stop1), "fav_atr": round((mark - e) * sgn / atr, 2),
                                   "targets": [[t1, 50], [t2, 100]], "pnl_stop": pnl(stop), "pnl_t1": pnl(t1), "pnl_t2": pnl(t2),
                                   "risk_here": round(STOP_K * atr * mult * n)}
            r = out["pos"][p["id"]]
            print(f"  {p['id']:22} {how:34} ATR {r['atr']} ({r['atr_pct']}%)  stop {stop} (P&L there {r['pnl_stop']:+,})  t1 {t1}  t2 {t2}")
    finally:
        if ib is not None: ib.disconnect()
(D / "web/data/exit_suggest.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(f"exit_suggest: {len(out['pos'])} suggestion(s) for {len(todo)} unguarded position(s)")
