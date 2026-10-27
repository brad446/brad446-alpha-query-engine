"""Cover/close one position at the current market price (timed take-profit / exit).
Books realized, closes it, logs the fill. IBKR price for =F futures, yfinance else.
Run:  python cover_at_market.py --id pl_deploy --tag "take-profit 9:48"
Then live_protocol.py -> aqi_trading.py -> deploy (the .ps1 wrapper does this).
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys, argparse
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from order_log import append_order

D = Path(__file__).parent
POS = D / "web/data/option_positions.json"
MK  = D / "web/data/option_marks.json"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--id", required=True); ap.add_argument("--tag", default="take-profit")
    a = ap.parse_args()
    op = json.loads(POS.read_text(encoding="utf-8")); byid = {p["id"]: p for p in op}
    mk = json.loads(MK.read_text(encoding="utf-8"))
    p = byid.get(a.id)
    if not p or p.get("closed"):
        print(f"{a.id}: no open position"); return
    tk = p["ticker"]; isfut = p.get("asset_class") == "future" or str(tk).endswith("=F")
    px = None
    if isfut:
        try:
            import ib_fetch
            df = ib_fetch.futures_many([tk[:-2]], duration="1 D")
            if df is not None: px = float(df["Close"][tk].dropna().iloc[-1])
        except Exception as e:
            print(f"IBKR fetch failed: {e}")
    if px is None:
        try:
            import yfinance as yf
            import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
            px = float(yf.Ticker(tk).fast_info["lastPrice"])
        except Exception:
            pass
    if not px or px <= 0:
        print(f"{a.id}: no market price — NOT covered"); sys.exit(2)
    q = int(p.get("shares") or p.get("contracts") or 0); mult = int(p.get("mult", 1)); ent = float(p.get("entry_prem", 0))
    struct = p["structure"]
    rl = round(((ent - px) if struct == "short_index" else (px - ent)) * mult * q)
    TS = datetime.now().strftime("%Y-%m-%d %H:%M")
    p["realized"] = round(p.get("realized", 0)) + rl; p["shares"] = 0; p["closed"] = True
    p["note"] = p.get("note", "") + f" | {a.tag} at market {px:,.4f} = {rl:+,}. Closed."
    if a.id in mk: mk[a.id].update(mark=ent, spot=ent, contracts=0)   # mark=entry -> open_pnl 0, pnl = realized
    append_order(ts=TS, id=a.id, sym=p["sym"], action="cut", side=p.get("side", "Short"),
                 qty=q, unit=("ct" if isfut else "sh"), px=round(px, 4),
                 kind=("future" if isfut else "index"), detail=f"{a.tag} at market {px:,.4f} = {rl:+,}",
                 usd=round(q * px * mult), realized=rl, status="filled")
    POS.write_text(json.dumps(op, ensure_ascii=False, indent=1), encoding="utf-8")
    MK.write_text(json.dumps(mk, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{a.id}: covered {q} @ {px:,.4f} = {rl:+,}. Closed.")

if __name__ == "__main__":
    main()
