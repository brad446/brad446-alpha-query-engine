# AQI Trading - option-spread TWAP opener. Fills staged spreads (call_spread / bull_put_spread) up to a
# cumulative pct of target_contracts at the LIVE spread mid (Yahoo chain), VWAP-averaging entry_prem.
# At 100pct the spread finalizes: anchors underlying_entry at the fill-time spot, clears pending, goes
# live on the underlying-driven 20-30-30-20 ladder. Run by tranche_spread.ps1 at each ET clip time.
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import sys, json, argparse
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from datetime import datetime
from order_log import append_order
POS = "web/data/option_positions.json"
TODAY = datetime.now().strftime("%Y-%m-%d"); TS = datetime.now().strftime("%Y-%m-%d %H:%M")
ap = argparse.ArgumentParser(); ap.add_argument("--pct", type=int, required=True); PCT = max(1, min(100, ap.parse_args().pct))

def _leg(df, k):
    r = df.iloc[(df["strike"] - float(k)).abs().argmin()]; b, a = float(r["bid"]), float(r["ask"])
    return round((b + a) / 2, 2) if a > 0 else round(float(r["lastPrice"]), 2)

def spread_mid(p):
    ch = yf.Ticker(p["ticker"]).option_chain(p["expiry"])
    if p["structure"] == "call_spread":                        # debit: long lower call - short higher call
        return round(_leg(ch.calls, p["long_strike"]) - _leg(ch.calls, p["short_strike"]), 2)
    if p["structure"] == "bull_put_spread":                    # credit: short higher put - long lower put
        return round(_leg(ch.puts, p["short_strike"]) - _leg(ch.puts, p["long_strike"]), 2)
    raise SystemExit(f"{p['id']}: unsupported structure {p['structure']}")

def spot(t): return round(float(yf.Ticker(t).history(period="1d")["Close"].iloc[-1]), 2)

P = json.load(open(POS, encoding="utf-8")); filled = 0
for p in P:
    if not p.get("pending") or not p.get("target_contracts") or int(p.get("tranche_pct_done", 0)) >= PCT:
        continue
    tgt = int(p["target_contracts"]); mid = spread_mid(p)
    cum = round(tgt * PCT / 100); delta = cum - int(p.get("contracts", 0))
    if delta <= 0:
        p["tranche_pct_done"] = PCT; continue
    cost = float(p.get("fill_cost", 0.0)) + delta * mid
    first = int(p.get("contracts", 0)) == 0
    p["contracts"] = cum; p["fill_cost"] = round(cost, 2); p["entry_prem"] = round(cost / cum, 2)
    p["tranche_pct_done"] = PCT
    if first:
        p["open_dt"] = TODAY; p["underlying_entry"] = spot(p["ticker"])   # anchor the stock ladder at first fill
    if PCT >= 100:
        p["orig_qty"] = tgt; p.pop("pending", None); p["status"] = "filled"
    pk = p.get("premium_kind", "debit")
    append_order(ts=TS, id=p["id"], sym=p["sym"], action=("open" if first else "add"), side=p.get("side", "Long"),
                 qty=delta, unit="ct", px=mid, kind="options",
                 detail=f"TRANCHE to {PCT}pct - {p['structure']} +{delta}ct @ {mid} {pk} (VWAP {p['entry_prem']}, {cum}/{tgt}, underlying {p.get('underlying_entry')})",
                 usd=round(mid * 100 * delta), realized=None, status=("filled" if PCT >= 100 else "partial"))
    print(f"{p['id']:16} ->{PCT}pct  +{delta}ct @ {mid} {pk}  VWAP {p['entry_prem']}  ({cum}/{tgt})" + ("  LIVE" if PCT >= 100 else ""))
    filled += 1
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"\nFilled to {PCT}pct on {filled} staged spread(s) - {TS}.")
