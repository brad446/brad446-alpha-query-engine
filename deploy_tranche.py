"""AQI Trading - TWAP tranche deploy. Fills the N-th of 10 equal tranches of the
cash sleeve (web/data/deploy_plan.json) into the model book at the live price.

Cumulative rounding: after tranche N each leg holds round(target*N/10) shares, so
the 10 tranches sum EXACTLY to target with no drift. Equity/ETF prices via yfinance
(within ~0.5% of IBKR for stocks; true up marks in-session if needed). Fills blend
the average entry, log to the blotter, and patch option_positions/marks in place.
Run:  python deploy_tranche.py --tranche N     (N = 1..10)
Then live_protocol.py -> aqi_trading.py -> deploy (the .ps1 wrapper does this).
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, time, argparse
from datetime import datetime
from pathlib import Path
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.path.insert(0, str(Path(__file__).parent))
from order_log import append_order

D = Path(__file__).parent
POS = D / "web/data/option_positions.json"
MK  = D / "web/data/option_marks.json"
PL  = D / "production_list.json"
PLAN = D / "web/data/deploy_plan.json"
NAV = 1_250_000

def fetch(tickers):
    """Batch last price for all tickers; retry the flaky ones individually."""
    out = {}
    try:
        df = yf.download(tickers, period="1d", interval="1m", progress=False, auto_adjust=False)
        c = df["Close"]
        for t in tickers:
            s = c[t].dropna() if t in c.columns else None
            if s is not None and len(s): out[t] = round(float(s.iloc[-1]), 2)
    except Exception:
        pass
    for t in tickers:
        if out.get(t): continue
        for _ in range(3):
            try:
                v = float(yf.Ticker(t).fast_info["lastPrice"])
                if v > 0: out[t] = round(v, 2); break
            except Exception: pass
            time.sleep(2)
    return out

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--tranche", type=int, required=True)
    N = ap.parse_args().tranche
    plan = json.loads(PLAN.read_text(encoding="utf-8")); TR = plan["tranches"]; legs = plan["legs"]
    pos = json.loads(POS.read_text(encoding="utf-8")); byid = {p["id"]: p for p in pos}
    mk = json.loads(MK.read_text(encoding="utf-8"))
    pl = json.loads(PL.read_text(encoding="utf-8")); pl.setdefault("positions", {})
    TS = datetime.now().strftime("%Y-%m-%d %H:%M")
    px = fetch([l["ticker"] for l in legs])
    filled = 0
    for l in legs:
        want = round(l["target"] * N / TR)                 # cumulative target after tranche N
        cur = byid.get(l["id"])
        if cur and cur.get("closed"):
            print(f"  {l['ticker']}: position closed (stopped out) - no further tranches"); continue
        have = int(cur.get("shares", 0)) if cur else 0
        add = want - have
        if add <= 0: continue
        spot = px.get(l["ticker"])
        if not spot or spot <= 0:
            print(f"  {l['ticker']}: no price - tranche skipped (will catch up next run)"); continue
        bs = (cur or {}).get("buy_stop")                    # short with a protective buy-stop already breached -> don't add
        if bs and l["side"] == "short" and spot >= float(bs):
            print(f"  {l['ticker']}: at/above buy-stop {bs} (spot {spot}) - tranche skipped (stop zone)"); continue
        pk = "debit" if l["structure"] == "long_equity" else "credit"
        if cur is None:
            cur = dict(id=l["id"], sym=l["sym"], side=("Long" if l["side"] == "long" else "Short"),
                       ticker=l["ticker"], structure=l["structure"], shares=0, mult=1,
                       premium_kind=pk, entry_prem=spot, open_dt=TS.split(" ")[0],
                       status="filled", ladder_exempt=bool(l.get("pair")), asset_class="equity",
                       note=f"TWAP deploy {TS.split(' ')[0]}: {l['side']} {l['target']} {l['ticker']} in 10 tranches."
                            + (f" Ratio leg of {l['pair']}." if l.get('pair') else ""))
            pos.append(cur); byid[l["id"]] = cur
        oe = float(cur.get("entry_prem", spot))
        ne = round((have * oe + add * spot) / want, 2) if have > 0 else spot
        cur["shares"] = want; cur["entry_prem"] = ne; cur["status"] = "filled"; cur.pop("pending", None)
        lbl = "long" if l["structure"] == "long_equity" else "short"
        szp = round(want * ne / NAV * 100, 1)
        mk[l["id"]] = {"entry": ne, "entry_dt": cur.get("open_dt"), "mark": spot, "asof": TS + " · Yahoo",
                       "spot": spot, "structure": l["structure"], "premium_kind": pk,
                       "detail": f"{lbl} {want} sh @ {spot:.2f}" + (f" (avg {ne})" if have > 0 else ""),
                       "contracts": want, "mult": 1}
        pl["positions"][l["id"]] = {"size": f"{szp}%", "since": cur.get("open_dt"), "note": cur.get("note", "")[:150]}
        append_order(ts=TS, id=l["id"], sym=cur["sym"], action=("buy" if l["side"] == "long" else "sell"),
                     side=cur["side"], qty=add, unit="sh", px=spot,
                     kind=("equity" if l["structure"] == "long_equity" else "index"),
                     detail=f"TWAP tranche {N}/{TR} · {'+' if l['side']=='long' else 'short +'}{add} @ {spot} -> {want}/{l['target']} sh",
                     usd=round(add * spot), status="filled")
        filled += 1
        print(f"  {l['ticker']:<6} {l['side']:<5} +{add} @ {spot} -> {want}/{l['target']} ({szp}% NAV)")
    POS.write_text(json.dumps(pos, ensure_ascii=False, indent=1), encoding="utf-8")
    MK.write_text(json.dumps(mk, ensure_ascii=False, indent=1), encoding="utf-8")
    pl["updated"] = TS; PL.write_text(json.dumps(pl, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"tranche {N}/{TR}: filled {filled} legs @ {TS}")

if __name__ == "__main__":
    main()
