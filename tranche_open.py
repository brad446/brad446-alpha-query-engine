# AQI Trading — cumulative-% TWAP opener. Fills the staged Kelly ideas UP TO a cumulative target %
# of the position (VWAP-averaging the entry). --ref fills at each position's ref_px (yesterday's close);
# otherwise at the current market print. Idempotent: --pct P guarantees P% filled regardless of misses.
# At 100% the position finalizes (pending cleared, ladder goes live). New plan: 50% (ref) + 5×10%.
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import sys, json, argparse
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from datetime import datetime
from order_log import append_order
POS = "web/data/option_positions.json"
TODAY = datetime.now().strftime("%Y-%m-%d"); TS = datetime.now().strftime("%Y-%m-%d %H:%M")
ap = argparse.ArgumentParser()
ap.add_argument("--pct", type=int, required=True)          # cumulative % of target filled after this clip
ap.add_argument("--ref", action="store_true")              # fill at ref_px (yesterday's close) instead of live spot
PCT = max(1, min(100, ap.parse_args().pct)); REF = ap.parse_args().ref

def spot(t): return round(float(yf.Ticker(t).history(period="1d")["Close"].iloc[-1]), 2)

P = json.load(open(POS, encoding="utf-8")); px = {}; filled = 0
for p in P:
    if not p.get("pending") or not p.get("target_qty") or int(p.get("tranche_pct_done", 0)) >= PCT:
        continue
    t = p["ticker"]; tgt = int(p["target_qty"])
    fillpx = round(float(p["ref_px"]), 2) if REF else px.setdefault(t, spot(t))
    cum = round(tgt * PCT / 100)                            # shares that SHOULD be held after this clip
    delta = cum - int(p.get("shares", 0))
    if delta <= 0:
        p["tranche_pct_done"] = PCT; continue
    cost = float(p.get("fill_cost", 0.0)) + delta * fillpx
    first = int(p.get("shares", 0)) == 0
    p["shares"] = cum; p["fill_cost"] = round(cost, 2); p["entry_prem"] = round(cost / cum, 2)
    p["tranche_pct_done"] = PCT
    if first: p["open_dt"] = TODAY                          # anchor the ladder at the first-fill day
    if PCT >= 100:                                          # fully deployed → go live
        p["shares"] = tgt; p["orig_qty"] = tgt; p.pop("pending", None); p["status"] = "filled"
    src = "yesterday's close" if REF else "market"
    append_order(ts=TS, id=p["id"], sym=p["sym"], action=("open" if first else "add"), side=p.get("side", "Long"),
                 qty=delta, unit="sh", px=fillpx, kind="equity",
                 detail=f"TRANCHE to {PCT}% · {p.get('side','Long').lower()} +{delta} sh @ {fillpx} ({src}, VWAP {p['entry_prem']}, {cum}/{tgt})",
                 usd=round(delta * fillpx), realized=None, status=("filled" if PCT >= 100 else "partial"))
    print(f"{p['id']:16} →{PCT}%  +{delta}sh @ {fillpx} ({src})  VWAP {p['entry_prem']}  ({cum}/{tgt})" + ("  ✓ LIVE" if PCT >= 100 else ""))
    filled += 1
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"\nFilled to {PCT}% on {filled} staged position(s){' at yesterday close' if REF else ''} · {TS}.")
