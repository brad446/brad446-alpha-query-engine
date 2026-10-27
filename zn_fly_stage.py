"""zn_fly_stage.py - price and STAGE (never book) the bond-vol short: a ZN iron butterfly after the MOVE/VIX stretch signal.

Study (Brad 2026-10-10): MOVE/VIX >= +23% above its 50-day MA -> 60 episodes since 2003. A defined-risk 1.5-sigma iron fly on the
10y, priced at MOVE and closed at 10 sessions, won 75% vs 64% on any day (p=0.08; pre-2023 75% vs 63%; 2023+ only 5 episodes),
mean +8.8% of max risk, worst 5% -36%. MOVE falls a median 6.5% in 10 sessions after the signal; VIX does nothing unusual.
TEF: L1 ratio-spread exhaustion (on-mandate). The study PRICED the fly from MOVE - this script checks the edge survives REAL quotes.

    python zn_fly_stage.py            -> web/data/zn_fly_plan.json  (status: staged | signal_off | no_quotes | edge_failed | error)

Steps: signal still on (Yahoo MOVE/VIX) -> ZNZ26 + its option chains (IBKR reqSecDefOptParams) -> the expiry nearest 21 sessions out
(14-30) -> ATM straddle mid gives the market's own 1-period sigma -> wings at +/-1.5 sigma (nearest listed strikes) -> four two-sided
quotes -> credit at mid and at natural -> edge checks -> size at the 0.75% NAV option-risk cap -> exits. IBKR client id 56, read-only.
Booking needs 4-leg support in mark_fop_ibkr / exit_guard first (not built yet) and Brad's go.
"""
import json, math, sys
from datetime import datetime, date
from pathlib import Path
import numpy as np
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent
OUT = ROOT / "web" / "data" / "zn_fly_plan.json"
NAV, OPT_RISK = 1_250_000, 0.0075
DV01_PTS = 0.0658          # ZN: $65.8 per bp per contract (house CTD duration 6.3) = 0.0658 points per bp at $1,000/pt
WING_SD, HOLD, FUT_MONTH, CLIENT_ID = 1.5, 10, "202612", 56
STUDY = {"win": 75, "base": 64, "n": 60, "mean": 8.8, "median": 14.7, "worst5": -35.8, "p": 0.081}


def signal():
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    raw = yf.download(["^MOVE", "^VIX"], period="2y", auto_adjust=True, progress=False)["Close"].dropna()
    r = raw["^MOVE"] / raw["^VIX"]; st = (r / r.rolling(50).mean() - 1) * 100
    return {"date": str(raw.index[-1].date()), "move": round(float(raw["^MOVE"].iloc[-1]), 2), "vix": round(float(raw["^VIX"].iloc[-1]), 2),
            "stretch": round(float(st.iloc[-1]), 2), "on": bool(st.iloc[-1] >= 23)}


def ok(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0


def main():
    plan = {"asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "study": STUDY, "status": "error"}
    try:
        plan["signal"] = sig = signal()
        if not sig["on"]:
            plan["status"] = "signal_off"; plan["why"] = f"MOVE/VIX stretch {sig['stretch']:+.1f}% is below +23%"; return plan
        import ib_fetch as I                                   # first: it creates the asyncio loop ib_async needs on Py 3.14
        from ib_async import Future, FuturesOption
        ib = I.connect(client_id=CLIENT_ID)[0]
        try:
            ib.reqMarketDataType(3)                                # live if subscribed, else delayed (house rule, mark_fop_ibkr)
            fut = ib.qualifyContracts(Future("ZN", FUT_MONTH, "CBOT"))[0]
            ft = ib.reqMktData(fut, "", False, False); ib.sleep(3)
            F = (ft.bid + ft.ask) / 2 if ok(ft.bid) and ok(ft.ask) else (ft.last if ok(ft.last) else None)
            if not F:
                plan["status"] = "no_quotes"; plan["why"] = f"no live ZN{FUT_MONTH} quote (bid {ft.bid} ask {ft.ask} last {ft.last})"; return plan
            chains = ib.reqSecDefOptParams("ZN", "CBOT", "FUT", fut.conId)
            today = np.datetime64(date.today())
            cands = []
            for ch in chains:
                for e in ch.expirations:
                    s = int(np.busday_count(today, np.datetime64(f"{e[:4]}-{e[4:6]}-{e[6:]}")))
                    if 14 <= s <= 30: cands.append((abs(s - 21), s, e, ch.tradingClass, sorted(ch.strikes), ch.multiplier))
            if not cands:
                plan["status"] = "error"; plan["why"] = "no ZN option expiry 14-30 sessions out"; return plan
            _, sess, exp, tclass, strikes, mult = sorted(cands)[0]
            def q(k, r):
                c = ib.qualifyContracts(FuturesOption("ZN", exp, float(k), r, "CBOT", tradingClass=tclass, multiplier=str(mult)))
                return ib.reqMktData(c[0], "", False, False) if c else None
            atm = min(strikes, key=lambda k: abs(k - F))
            tc, tp = q(atm, "C"), q(atm, "P"); ib.sleep(4)
            if not all(t is not None and ok(t.bid) and ok(t.ask) for t in (tc, tp)):
                plan["status"] = "no_quotes"; plan["why"] = f"ATM {atm} straddle has no two-sided quote"; return plan
            strad = (tc.bid + tc.ask) / 2 + (tp.bid + tp.ask) / 2
            sd = strad / math.sqrt(2 / math.pi)                    # Bachelier: ATM straddle = sigma*sqrt(T)*sqrt(2/pi)
            up = min(strikes, key=lambda k: abs(k - (atm + WING_SD * sd))); dn = min(strikes, key=lambda k: abs(k - (atm - WING_SD * sd)))
            tw_c, tw_p = q(up, "C"), q(dn, "P"); ib.sleep(4)
            legs = [("SELL", atm, "C", tc), ("SELL", atm, "P", tp), ("BUY", up, "C", tw_c), ("BUY", dn, "P", tw_p)]
            if not all(t is not None and ok(t.bid) and ok(t.ask) for *_, t in legs):
                plan["status"] = "no_quotes"; plan["why"] = "a wing has no two-sided quote"; return plan
            mid = sum((1 if s == "SELL" else -1) * (t.bid + t.ask) / 2 for s, _, _, t in legs)
            nat = sum((t.bid if s == "SELL" else -t.ask) for s, _, _, t in legs)
            width = max(up - atm, atm - dn)
            risk_pts = width - nat
            T = sess / 252
            impl_bp = sd / DV01_PTS / math.sqrt(T)                # market's own normal vol, bp/yr
            # the study's credit ratio at the market's own sigma (Bachelier, symmetric 1.5-sigma wings) - the bar real prices must reach
            from scipy.stats import norm
            def b(Fv, K, s, kind):
                d = (Fv - K) / s
                return (Fv - K) * norm.cdf(d) + s * norm.pdf(d) if kind == "c" else (K - Fv) * norm.cdf(-d) + s * norm.pdf(-d)
            model_credit = b(F, atm, sd, "c") + b(F, atm, sd, "p") - b(F, atm + WING_SD * sd, sd, "c") - b(F, atm - WING_SD * sd, sd, "p")
            checks = {
                "options_price_vol_near_MOVE": impl_bp >= 0.85 * sig["move"],
                "natural_credit_at_least_85pct_of_mid": nat >= 0.85 * mid,
                "credit_to_width_at_least_90pct_of_model": (nat / width) >= 0.9 * (model_credit / (WING_SD * sd)),
            }
            per_fly = risk_pts * float(mult)
            contracts = int(NAV * OPT_RISK // per_fly) if per_fly > 0 else 0
            exit_day = str(np.busday_offset(today, HOLD, roll="forward"))
            plan.update({
                "underlying": f"ZN{FUT_MONTH}", "F": round(F, 5), "expiry": exp, "sessions_to_expiry": sess, "trading_class": tclass, "mult": float(mult),
                "atm": atm, "wing_call": up, "wing_put": dn, "one_sigma_pts": round(sd, 4), "implied_normal_vol_bp": round(impl_bp, 1),
                "quote_type": "delayed" if any(getattr(t, "marketDataType", 1) in (3, 4) for *_, t in legs) else "live",
                "legs": [{"side": s, "strike": k, "right": r, "bid": t.bid, "ask": t.ask, "mid": round((t.bid + t.ask) / 2, 5)} for s, k, r, t in legs],
                "credit_mid": round(mid, 5), "credit_natural": round(nat, 5), "width": width, "max_risk_pts": round(risk_pts, 5),
                "max_risk_per_fly_usd": round(per_fly, 2), "model_credit": round(model_credit, 5), "checks": checks,
                "contracts": contracts, "total_max_risk_usd": round(contracts * per_fly, 2), "total_credit_usd": round(contracts * nat * float(mult), 2),
                "sizing": "Kelly and Brier both positive on the study (win 75 vs base 64, n60) -> Blend above the cap -> sized at the 0.75% NAV option-risk cap",
                "exits": {"time_exit": exit_day + " (10 sessions, the study's best exit)",
                          "ladder": "20/30/30/20 of contracts bought back when the fly costs <= 75/50/25/10% of the credit (25/50/75/90% of max profit)",
                          "hard_stop": f"close all if the fly costs >= credit + 35% of max risk ({nat + 0.35 * risk_pts:.4f} pts)"},
                "tef": "L1 ratio-spread exhaustion (MOVE/VIX at the 93rd percentile of its 50-day stretch) - on-mandate",
                "book_note": "Book holds the US 10s30s steepener (long 7 ZN / short 4 ZB): a big 10y move hurts the fly; the steepener is DV01-hedged.",
            })
            plan["status"] = "staged" if all(checks.values()) and contracts > 0 else "edge_failed"
            if plan["status"] == "edge_failed":
                plan["why"] = "failed: " + ", ".join(k for k, v in checks.items() if not v) + ("" if contracts > 0 else ", zero contracts at the cap")
        finally:
            ib.disconnect()
    except Exception as e:
        plan["status"] = "error"; plan["why"] = f"{type(e).__name__}: {e}"
    return plan


if __name__ == "__main__":
    p = main()
    OUT.write_text(json.dumps(p, indent=1, default=str), encoding="utf-8")
    print(f"zn_fly_stage: {p['status']}" + (f" - {p.get('why')}" if p.get("why") else "") +
          (f" | {p['contracts']} flies {p['wing_put']}/{p['atm']}/{p['wing_call']} {p['expiry']} credit {p['credit_natural']} nat"
           f" (mid {p['credit_mid']}), max risk ${p['total_max_risk_usd']:,.0f}, impl vol {p['implied_normal_vol_bp']}bp vs MOVE {p['signal']['move']}" if p.get("contracts") is not None else ""))
