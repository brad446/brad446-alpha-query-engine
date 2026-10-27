"""Mark proxy-driven index spreads off a liquid ETF proxy (e.g. the SA ALSI spread off EZA).
The JSE/ALSI is not in the yfinance feed, so the SA-40 bull put spread is marked by moving the
implied index level by the proxy ETF's return since entry, then Black-Scholes pricing the spread.

Position carries: proxy_ticker, proxy_entry_px (ETF price at entry), proxy_s_entry (implied index
at entry), proxy_iv. Run in the mark chain (after remark_options, which can't touch these).
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, math
from datetime import date, datetime
from pathlib import Path
from statistics import NormalDist
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

N = NormalDist().cdf
D = Path(__file__).resolve().parent / "web" / "data"


def bs_put(S, K, T, r, sig):
    if T <= 0 or sig <= 0:
        return max(K - S, 0.0)
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / (sig * math.sqrt(T)); d2 = d1 - sig * math.sqrt(T)
    return K * math.exp(-r * T) * N(-d2) - S * N(-d1)


def main():
    op = json.loads((D / "option_positions.json").read_text(encoding="utf-8"))
    mk = json.loads((D / "option_marks.json").read_text(encoding="utf-8"))
    now = datetime.now().strftime("%Y-%m-%d %H:%M"); r = 0.04
    for p in op:
        if not p.get("proxy_ticker") or p.get("closed") or p.get("structure") != "bull_put_spread":
            continue
        try:
            cur = float(yf.Ticker(p["proxy_ticker"]).fast_info["lastPrice"])
        except Exception:
            print(f"{p['id']}: proxy {p['proxy_ticker']} unavailable — keep last mark"); continue
        S = float(p["proxy_s_entry"]) * (cur / float(p["proxy_entry_px"]))     # index moved by the proxy's return
        iv = float(p.get("proxy_iv", 0.15))
        T = max(0, (date.fromisoformat(p["expiry"]) - date.today()).days) / 365
        mark = round(bs_put(S, p["short_strike"], T, r, iv) - bs_put(S, p["long_strike"], T, r, iv))
        mk[p["id"]] = {**mk.get(p["id"], {}), "entry": float(p["entry_prem"]), "entry_dt": p.get("open_dt", ""),
                       "mark": mark, "spot": round(S), "asof": now + f"  {p['proxy_ticker']}-proxy {cur:.2f}",
                       "structure": p.get("structure", "bull_put_spread"), "premium_kind": p.get("premium_kind", "credit"),
                       "contracts": int(p.get("contracts", 0)), "mult": float(p.get("mult", 1))}
        pnl = round((float(p["entry_prem"]) - mark) * float(p.get("mult", 1)) * int(p.get("contracts", 0)))
        print(f"{p['id']}: {p['proxy_ticker']} {cur:.2f} -> index {S:,.0f} -> mark {mark} (P&L ${pnl:,})")
    (D / "option_marks.json").write_text(json.dumps(mk, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
