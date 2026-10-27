import sys, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
EXP = "2026-09-04"; NAV = 500000
def leg(df, k):
    r = df.iloc[(df["strike"] - k).abs().argmin()]; b, a = float(r["bid"]), float(r["ask"])
    mid = round((b + a) / 2, 2) if a > 0 else round(float(r["lastPrice"]), 2)
    return float(r["strike"]), mid, round(float(r["impliedVolatility"]) * 100, 1)
cat = yf.Ticker("CAT"); cs = round(float(cat.history(period="1d")["Close"].iloc[-1]), 2); cc = cat.option_chain(EXP).calls
l = leg(cc, 855); s = leg(cc, 920); deb = round(l[1] - s[1], 2); w = s[0] - l[0]
print(f"CAT spot {cs} | L {l[0]:.0f}c {l[1]} iv{l[2]} / S {s[0]:.0f}c {s[1]} iv{s[2]} | DEBIT {deb} width {w:.0f} maxprofit {w-deb:.2f} BE {l[0]+deb:.2f} ({(l[0]+deb)/cs-1:+.1%}) RR {(w-deb)/deb:.2f}:1")
for ct in (8, 10, 12):
    print(f"   {ct}ct: risk {deb*100*ct:,.0f} ({deb*100*ct/NAV*100:.1f}pct NAV) maxprofit {(w-deb)*100*ct:,.0f}")
gs = yf.Ticker("GS"); gsp = round(float(gs.history(period="1d")["Close"].iloc[-1]), 2); pp = gs.option_chain(EXP).puts
sp = leg(pp, 1010); lp = leg(pp, 960); cr = round(sp[1] - lp[1], 2); w2 = sp[0] - lp[0]; risk = w2 - cr
print(f"GS  spot {gsp} | S {sp[0]:.0f}p {sp[1]} iv{sp[2]} / L {lp[0]:.0f}p {lp[1]} iv{lp[2]} | CREDIT {cr} width {w2:.0f} maxrisk {risk:.2f} BE {sp[0]-cr:.2f} ({(sp[0]-cr)/gsp-1:+.1%}) win>{sp[0]:.0f}")
print(f"   6ct: risk {risk*100*6:,.0f} ({risk*100*6/NAV*100:.1f}pct NAV) credit {cr*100*6:,.0f}")
