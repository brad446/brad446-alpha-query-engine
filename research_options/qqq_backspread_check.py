"""qqq_backspread_check.py - re-price the QQQ Jan 15 2027 call backspread (sell 1 ATM call, buy 2 ~+5% calls) on the LIVE chain and
re-score it on the Query Machine episodes (QQQ up >= 5.5% over 4 sessions, episodes = signal days > 15 sessions apart, Yahoo adjusted).
Brad 2026-11-29: deliberate SIZING OVERRIDE (house Brier size 0) at probe size, recheck on Monday's live chain. Research, nothing transmitted.
Usage: python research_options/qqq_backspread_check.py [expiry]   (default 2027-01-15). Prints the levels plus Friday's Nov 27 reference.
"""
import sys, warnings, numpy as np, yfinance as yf
warnings.filterwarnings("ignore")
EXP = sys.argv[1] if len(sys.argv) > 1 else "2027-01-15"
REF = dict(spot=650.99, short=650, long=685, credit_mid=4.66, credit_nat=4.25, maxloss=30.19, asof="2026-11-27 close (half day)")
t = yf.Ticker("QQQ")
spot = float(t.fast_info["last_price"])
ch = t.option_chain(EXP).calls
ks = ch.strike.values
K1 = float(ks[np.abs(ks - spot).argmin()]); K2 = float(ks[np.abs(ks - spot * 1.0525).argmin()])
r1, r2 = ch[ch.strike == K1].iloc[0], ch[ch.strike == K2].iloc[0]
mid = lambda r: (r.bid + r.ask) / 2
credit_mid = mid(r1) - 2 * mid(r2); credit_nat = r1.bid - 2 * r2.ask
width = K2 - K1; maxloss = width - credit_mid; upper_be = K2 + maxloss
hol = ["2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15"]
from datetime import date
h = int(np.busday_count(date.today().isoformat(), np.datetime64(EXP) + 1, holidays=hol))
H = yf.download("QQQ", start="1999-03-01", progress=False, auto_adjust=True); C = H["Close"].squeeze()
sig = (C / C.shift(4) - 1 >= 0.055).values; eps, last = [], -999
for i in np.where(sig)[0]:
    if i - last > 15: eps.append(i)
    last = i
pay = lambda S_: -max(S_ - K1, 0) + 2 * max(S_ - K2, 0) + credit_mid
rows = [(str(C.index[i].date()), C.iloc[i + h] / C.iloc[i] - 1) for i in eps if i + h < len(C)]
def stat(R):
    p = [pay(spot * (1 + r)) for _, r in R]
    return f"n{len(p)} win {100*np.mean([x > 0 for x in p]):.0f}% avg {100*np.mean(p)/maxloss:+.1f}% of max loss, median {100*np.median(p)/maxloss:+.1f}%"
print(f"QQQ {spot:.2f} at {t.history(period='1d', interval='1m').index[-1]}  (Friday ref {REF['spot']})")
print(f"{EXP}: SELL 1 {K1:g}C bid/ask {r1.bid}/{r1.ask} (OI {int(r1.openInterest or 0)}), BUY 2 {K2:g}C bid/ask {r2.bid}/{r2.ask} (OI {int(r2.openInterest or 0)})")
print(f"credit mid {credit_mid:.2f} / natural {credit_nat:.2f}  (Friday {REF['credit_mid']} / {REF['credit_nat']})")
print(f"max loss {maxloss:.2f}/spread at {K2:g} (= ${100*maxloss:,.0f}); keeps the credit below {K1:g}; profit above {upper_be:.2f} ({100*(upper_be/spot-1):+.1f}%); {h} sessions to expiry")
print("score full  :", stat(rows)); print("score 2011+ :", stat([r for r in rows if r[0] >= "2011"])); print("score Oct23+:", stat([r for r in rows if r[0] >= "2023-10-30"]))
print("CHECKS: quotes two-sided and live (not pre-market 0/0)?", bool(r1.bid > 0 and r2.bid > 0), "| still a credit at natural?", credit_nat > 0)
