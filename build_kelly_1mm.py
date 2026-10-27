# DRY RUN — compute the new Kelly-weighted orders (board ACT names we don't hold),
# band [3.5%, 7.5%] on a $1,000,000 notional base (2x). Same Kelly method as
# build_kelly.py. Splits each into the exec schedule: 50% MOC today, 25% @ 9:58,
# 25% @ 10:58 tomorrow. Prints the tickets and writes _kelly_orders.json.
import json, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
NAV = 1_000_000; K = 25; LOSS_REF = 3.0; MCAP = 8.0; LO, HI = 3.5, 7.5

board = json.load(open("web/data/board_ranked.json", encoding="utf-8"))
pos = json.load(open("web/data/option_positions.json", encoding="utf-8"))
held = {p.get("ticker") for p in pos if not p.get("closed")}

# top board candidates (ACT bucket = best), single-name & ETF longs we don't hold
cands = []
for c in board.get("act", []):
    inst = str(c.get("inst"))
    if c.get("cls") in ("Stock", "ETF") and c.get("trade") == "long" and inst not in held:
        cands.append(dict(t=inst, w=(c.get("w21") or 50)/100.0, m=abs(c.get("m21") or 1.0),
                          n=c.get("n") or 20, cls=c.get("cls"), sig=str(c.get("signal"))))

for r in cands:
    p = (r["w"]*r["n"] + 0.5*K) / (r["n"] + K)
    b = min(r["m"], MCAP) / LOSS_REF
    r["p"], r["b"], r["f"] = p, b, max(p - (1-p)/b, 0.0)
fmin = min(r["f"] for r in cands); fmax = max(r["f"] for r in cands)
for r in cands:
    r["wpct"] = round(LO + (r["f"]-fmin)/(fmax-fmin)*(HI-LO), 1) if fmax > fmin else 5.0

print(f"Held (excluded): {sorted(held & {'MU','UNH','ANET','CB','APH','AVGO','HON','VGT','CAT','TJX','CSCO','REGN','LIN','XLK','AMGN','VRTX','LRCX'})}")
print(f"\n{'NAME':7}{'cls':5}{'w21':>5}{'n':>5}{'p*':>6}{'b':>6}{'Kelly':>7}{'wt%':>6}{'$size':>10}{'px':>9}{'sh':>7}  {'50%close':>9}{'25%9:58':>9}{'25%10:58':>9}")
orders, tot = [], 0
for r in sorted(cands, key=lambda x: -x["wpct"]):
    px = round(float(yf.Ticker(r["t"]).history(period="1d")["Close"].iloc[-1]), 2)
    usd = r["wpct"]/100*NAV; sh = round(usd/px); tot += sh*px
    t1 = round(sh*0.5); t2 = round(sh*0.25); t3 = sh - t1 - t2
    orders.append(dict(t=r["t"], cls=r["cls"], sig=r["sig"], w=r["w"], n=r["n"], p=r["p"], b=r["b"],
                       f=r["f"], wpct=r["wpct"], px=px, sh=sh, usd=round(sh*px), t1=t1, t2=t2, t3=t3))
    print(f"{r['t']:7}{r['cls']:5}{r['w']*100:>5.0f}{r['n']:>5}{r['p']:>6.2f}{r['b']:>6.2f}{r['f']:>7.2f}{r['wpct']:>6}{usd:>10,.0f}{px:>9.2f}{sh:>7}  {t1:>9}{t2:>9}{t3:>9}")
print(f"\nTotal new gross: ${tot:,.0f}  ({tot/NAV*100:.0f}% of $1mm)  ·  {len(orders)} names")
json.dump(orders, open("_kelly_orders.json", "w", encoding="utf-8"), indent=1)
