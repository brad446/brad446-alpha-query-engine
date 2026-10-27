# One-shot: price + size the 4 new board trades off the live Sep18 chain (Yahoo stopgap).
# Prints strikes, leg mids, net premium, contracts/shares for the target NAV%, and the id block.
import sys, json
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
NAV = 500000; EXP = "2026-09-18"

def leg(df, k):
    r = df.iloc[(df["strike"] - k).abs().argmin()]
    b, a = float(r["bid"]), float(r["ask"])
    mid = round((b + a) / 2, 2) if a > 0 else round(float(r["lastPrice"]), 2)
    return float(r["strike"]), mid

def spot(t):
    h = yf.Ticker(t).history(period="1d"); return round(float(h["Close"].iloc[-1]), 2)

def call_spread(t, lo_pct, hi_pct, tgt):
    s = spot(t); ch = yf.Ticker(t).option_chain(EXP).calls
    lk, lm = leg(ch, s * (1 + lo_pct)); hk, hm = leg(ch, s * (1 + hi_pct))
    deb = round(lm - hm, 2); ct = round(tgt * NAV / (deb * 100))
    print(f"{t} CALL SPREAD  spot {s} | L {lk:.0f}c {lm} / S {hk:.0f}c {hm} = ${deb} debit · width {hk-lk:.0f}")
    print(f"   {ct} ct → ${deb*100*ct:,.0f} debit = {deb*100*ct/NAV*100:.1f}% NAV · max val ${(hk-lk)*100*ct:,.0f} · BE {lk+deb:.0f} (+{(lk+deb)/s-1:+.1%})\n")
    return dict(structure="call_spread", long_strike=lk, short_strike=hk, contracts=ct, entry=deb, premium_kind="debit", spot=s)

def put_spread(t, sh_pct, lo_pct, tgt):
    s = spot(t); ch = yf.Ticker(t).option_chain(EXP).puts
    sk, sm = leg(ch, s * (1 + sh_pct)); lk, lm = leg(ch, s * (1 + lo_pct))
    cr = round(sm - lm, 2); width = sk - lk; risk = width - cr; ct = round(tgt * NAV / (risk * 100))
    print(f"{t} BULL PUT SPREAD  spot {s} | S {sk:.0f}p {sm} / L {lk:.0f}p {lm} = ${cr} credit · width {width:.0f}")
    print(f"   {ct} ct → risk ${risk*100*ct:,.0f} = {risk*100*ct/NAV*100:.1f}% NAV · keep ${cr*100*ct:,.0f} if >{sk:.0f} ({sk/s-1:+.1%}) · BE {sk-cr:.0f}\n")
    return dict(structure="bull_put_spread", short_strike=sk, long_strike=lk, contracts=ct, entry=cr, premium_kind="credit", spot=s)

def buywrite(t, call_pct, tgt):
    s = spot(t); ch = yf.Ticker(t).option_chain(EXP).calls
    ck, cm = leg(ch, s * (1 + call_pct)); sh = round(tgt * NAV / s)
    print(f"{t} BUY-WRITE  spot {s} | long {sh} sh + short {ck:.0f}c {cm} ({call_pct:+.0%})")
    print(f"   stock ${s*sh:,.0f} = {s*sh/NAV*100:.1f}% NAV · call premium ${cm*100*round(sh/100):,.0f} on {round(sh/100)} contract(s) · capped at {ck:.0f} (+{ck/s-1:.1%})\n")
    return dict(structure="long_equity", shares=sh, call_strike=ck, call_mid=cm, spot=s)

r = {}
r["nvda"] = call_spread("NVDA", 0.005, 0.11, 0.055)
r["spgi"] = put_spread("SPGI", -0.025, -0.075, 0.045)
r["lin"]  = put_spread("LIN", -0.04, -0.09, 0.04)
r["cme"]  = buywrite("CME", 0.05, 0.04)
json.dump(r, open("_newtrades.json", "w"), indent=1)
