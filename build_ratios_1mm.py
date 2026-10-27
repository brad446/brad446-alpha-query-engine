# DRY RUN — size the radar ratio spreads (dollar-neutral pairs) by the SAME Kelly
# method + band [3.5,7.5], mapped onto the STOCK build's f-scale so ratios get
# their honest (smaller) weights rather than being over-sized in a ratio-only pool.
# $1mm notional per leg-weight. 50% MOC today / 25% @9:58 / 25% @10:58 tomorrow.
import json, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
NAV = 1_000_000; K = 25; LOSS_REF = 3.0; MCAP = 8.0; LO, HI = 3.5, 7.5

board = json.load(open("web/data/board_ranked.json", encoding="utf-8"))
pos = json.load(open("web/data/option_positions.json", encoding="utf-8"))
held = {p.get("ticker") for p in pos if not p.get("closed") and not p.get("pending")}

def kelly_f(p, m, n):
    ps = (p*n + 0.5*K) / (n + K)
    b = min(m, MCAP) / LOSS_REF
    return max(ps - (1-ps)/b, 0.0), ps, b

# --- rebuild the STOCK f-scale (ACT longs not held) so ratios map on it ---
sf = []
for c in board.get("act", []):
    if c.get("cls") in ("Stock", "ETF") and c.get("trade") == "long" and str(c.get("inst")) not in held:
        f, _, _ = kelly_f((c.get("w21") or 50)/100, abs(c.get("m21") or 1), c.get("n") or 20)
        sf.append(f)
fmin, fmax = min(sf), max(sf)

# --- radar ratio set (clean, tradeable legs). NEM/GC=F dropped: futures leg +
#     it conflicts with the NEM/GLD gold-miner read. ---
RATIOS = [  # (numerator, denominator, trade)  long ratio = long A/short B; fade = short A/long B
 ("XLE", "TAN", "long"),
 ("MSTR", "IBIT", "long"),
 ("SPHB", "SPLV", "long"),
 ("SMH", "QQQE", "long"),
 ("NEM", "GLD", "fade"),
]
bstat = {}
for c in board.get("act", []) + board.get("watch", []):
    bstat[str(c.get("inst"))] = c

def spot(t): return round(float(yf.Ticker(t).history(period="1d")["Close"].iloc[-1]), 2)

print(f"stock f-scale: [{fmin:.2f}, {fmax:.2f}]\n")
print(f"{'PAIR':13}{'dir':6}{'win':>5}{'n':>5}{'f':>6}{'wt%':>6}{'$/leg':>9}   legs (50%close / 25%9:58 / 25%10:58)")
out = []
for a, b, tr in RATIOS:
    c = bstat.get(f"{a}/{b}")
    if not c: print(f"!! {a}/{b} not on board"); continue
    w = (c.get("w21") or 50)/100; m = abs(c.get("m21") or 1); n = c.get("n") or 20
    pw = (1-w) if tr == "fade" else w          # trade-direction win prob
    f, ps, bb = kelly_f(pw, m, n)
    wpct = round(min(max(LO + (f-fmin)/(fmax-fmin)*(HI-LO), LO), HI), 1)
    usd = wpct/100*NAV
    pa, pb = spot(a), spot(b)
    sha, shb = round(usd/pa), round(usd/pb)
    # direction of each leg
    long_leg, long_px, long_sh = (a, pa, sha) if tr == "long" else (b, pb, shb)
    short_leg, short_px, short_sh = (b, pb, shb) if tr == "long" else (a, pa, sha)
    def split(s): t1 = round(s*0.5); t2 = round(s*0.25); return t1, t2, s-t1-t2
    la = split(long_sh); sa = split(short_sh)
    out.append(dict(a=a, b=b, tr=tr, wpct=wpct, usd=round(usd), f=round(f, 2), win=round(pw*100), n=n,
                    long_leg=long_leg, long_px=long_px, long_sh=long_sh, long_split=la,
                    short_leg=short_leg, short_px=short_px, short_sh=short_sh, short_split=sa,
                    sig=str(c.get("signal"))))
    print(f"{a+'/'+b:13}{tr:6}{pw*100:>5.0f}{n:>5}{f:>6.2f}{wpct:>6}{usd:>9,.0f}   "
          f"L {long_leg} {long_sh}sh ({la[0]}/{la[1]}/{la[2]}) · S {short_leg} {short_sh}sh ({sa[0]}/{sa[1]}/{sa[2]})")
tot = sum(o["usd"] for o in out)
print(f"\n{len(out)} ratio pairs · ${tot:,.0f}/leg gross (dollar-neutral)")
json.dump(out, open("_ratio_orders.json", "w", encoding="utf-8"), indent=1)
