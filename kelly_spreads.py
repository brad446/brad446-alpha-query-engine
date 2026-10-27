# Kelly-weighted spread book from the Spread Screener.
# 1) Build the same A/B ratios the screener uses (pairs.csv), score each by the
#    composite spread-Z (distance from 21/65/200d MAs, Z vs 3yr) -> rank by |Z|.
# 2) Top 20 = the "best opportunities". Trade = FADE the stretch (rich -> short A/long B;
#    cheap -> long A/short B).
# 3) Edge per pair from an EVENT STUDY on the 65d-distance decile that matches the current
#    stretch: forward H-session ratio move in the fade direction -> win rate p, payoff b.
#    Bayesian-shrink p (house method, K=25 on an overlap-adjusted n), Kelly f = p-(1-p)/b.
# 4) HALF-Kelly, allocate a $1,000,000 dollar-neutral book PROPORTIONAL to f (per side).
# Writes _kelly_spreads.json and prints the ranked ticket. No orders are placed.
import json, sys
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

MAS=[21,65,200]; ZLOOK=756; H=21; K=25; DEC=0.10; NAV=1_000_000; TOPN=20
WEB=Path(__file__).parent/"web"
PAIRS_FILE=Path(__file__).parent/"pairs.csv"
_HDR={"a","b","symbol1","symbol2","long","short","numerator","denominator","leg1","leg2"}

# --- pair universe (same loader as pairs_study) ---
DEFAULT=[("IWM","SPY","Small vs Large"),("SMH","QQQ","Semis vs Nasdaq"),("XLK","XLF","Tech vs Fins")]
def load_pairs():
    if not PAIRS_FILE.exists(): return [(a,b,l,"") for a,b,l in DEFAULT]
    out,seen=[],set()
    for ln in PAIRS_FILE.read_text(encoding="utf-8-sig").splitlines():
        ln=ln.strip()
        if not ln or ln.startswith("#"): continue
        p=[x.strip() for x in ln.split(",")]
        if len(p)<2 or not p[0] or not p[1] or p[0].lower() in _HDR: continue
        a,b=p[0].upper(),p[1].upper()
        if (a,b) in seen: continue
        seen.add((a,b))
        out.append((a,b, p[2] if len(p)>2 and p[2] else f"{a} vs {b}", p[3] if len(p)>3 else ""))
    return out
PAIRS=load_pairs()

legt=lambda x:[t.strip() for t in x.split("+") if t.strip()]
syms=sorted({t for a,b,*_ in PAIRS for leg in (a,b) for t in legt(leg)})
print(f"Fetching {len(syms)} legs for {len(PAIRS)} pairs...")
raw=yf.download(syms,start="2012-01-01",progress=False,auto_adjust=True)["Close"]
if isinstance(raw,pd.Series): raw=raw.to_frame()
rec=yf.download(syms,period="3mo",progress=False,auto_adjust=True)["Close"]
if isinstance(rec,pd.Series): rec=rec.to_frame()
px=raw.combine_first(rec)

def legser(leg):
    ts=legt(leg); cols=[px[t] for t in ts if t in px.columns]
    if len(cols)!=len(ts): return None
    if len(cols)==1: return cols[0].dropna()
    df=pd.concat(cols,axis=1).dropna(); return df.sum(axis=1) if len(df) else None
def ratio(a,b):
    sa,sb=legser(a),legser(b)
    if sa is None or sb is None: return None
    df=pd.concat([sa,sb],axis=1).dropna()
    return None if len(df)<=400 else df.iloc[:,0]/df.iloc[:,1]

def composite_z(r):
    zs=[]
    for m in MAS:
        if len(r)<m+2: continue
        d=(r/r.rolling(m).mean()-1)
        cur=float(d.iloc[-1]); win=d.dropna().tail(ZLOOK)
        if len(win)>=252 and win.std()>0: zs.append((cur-win.mean())/win.std())
    return float(np.mean(zs)) if zs else None

def edge(r,rich):
    """Event study on the 65d-distance decile matching the current stretch.
    Returns (p_raw, b, n_eff, mean_fade%)."""
    d=(r/r.rolling(65).mean()-1)
    dv=d.values; cv=r.values; N=len(cv)
    valid=~np.isnan(dv)
    thr = np.percentile(dv[valid], 90 if rich else 10)
    sig=[i for i in range(N-H) if valid[i] and (dv[i]>=thr if rich else dv[i]<=thr)]
    if len(sig)<H: return None
    fades=[]
    for i in sig:
        fwd=cv[i+H]/cv[i]-1.0
        fades.append(-fwd if rich else fwd)   # fade profits when the ratio reverts
    fades=np.array(fades)
    p=float((fades>0).mean())
    wins=fades[fades>0]; loss=fades[fades<0]
    if len(wins)==0 or len(loss)==0: return None
    b=float(wins.mean()/abs(loss.mean()))
    n_eff=max(1.0, len(sig)/H)             # overlap-adjust the sample count
    return p, b, n_eff, float(fades.mean()*100)

rows=[]
for a,b,label,grp in PAIRS:
    r=ratio(a,b)
    if r is None: continue
    zc=composite_z(r)
    if zc is None: continue
    rows.append(dict(a=a,b=b,label=label,zc=zc,r=r))
rows.sort(key=lambda x:-abs(x["zc"]))
top=rows[:TOPN]
print(f"Scored {len(rows)} pairs; taking top {len(top)} by |composite Z|.\n")

for x in top:
    rich = x["zc"]>0
    e=edge(x["r"], rich)
    if e is None:
        x.update(p=None,pb=None,neff=0,mfade=None,pstar=0.5,f=0.0,hk=0.0); continue
    p,b,neff,mfade=e
    pstar=(p*neff+0.5*K)/(neff+K)          # Bayesian shrink toward 0.5
    f=max(pstar-(1-pstar)/b,0.0)           # full Kelly
    x.update(p=p,pb=b,neff=neff,mfade=mfade,pstar=pstar,f=f,hk=0.5*f)

# allocate a $1mm dollar-neutral book PROPORTIONAL to half-Kelly (only edge>0 names)
fsum=sum(x["hk"] for x in top) or 1.0
for x in top:
    x["wpct"]=round(x["hk"]/fsum*100,2)
    x["usd"]=round(x["wpct"]/100*NAV)

def px_last(leg):
    s=legser(leg); return None if s is None or not len(s) else round(float(s.iloc[-1]),2)

print(f"{'#':>2} {'PAIR':13} {'Zc':>6} {'DIR':>5} {'p':>5} {'b':>5} {'Kelly':>6} {'wt%':>6} {'$/leg':>9}  {'LONG':>16} {'SHORT':>16}")
out=[]
for i,x in enumerate(top,1):
    rich=x["zc"]>0
    longleg  = x["a"] if not rich else x["b"]
    shortleg = x["b"] if not rich else x["a"]
    pL,pS=px_last(longleg),px_last(shortleg)
    shL = round(x["usd"]/pL) if (pL and x["usd"]) else 0
    shS = round(x["usd"]/pS) if (pS and x["usd"]) else 0
    dirtxt = "FADE" if x["f"]>0 else "skip"
    ps = f"{x['p']:.2f}" if x['p'] is not None else "  - "
    bs = f"{x['pb']:.2f}" if x['pb'] is not None else "  - "
    print(f"{i:>2} {x['a']+'/'+x['b']:13} {x['zc']:>6.2f} {('rich' if rich else 'cheap'):>5} {ps:>5} {bs:>5} {x['f']:>6.2f} {x['wpct']:>6.2f} {x['usd']:>9,} "
          f" L {longleg:>4} {shL:>6}sh  S {shortleg:>4} {shS:>6}sh")
    out.append(dict(rank=i,a=x['a'],b=x['b'],label=x['label'],zc=round(x['zc'],2),
                    stretch=('rich' if rich else 'cheap'),fade_dir=dirtxt,
                    p=(round(x['p'],3) if x['p'] is not None else None),payoff_b=(round(x['pb'],2) if x['pb'] is not None else None),
                    n_eff=round(x['neff'],1),kelly_f=round(x['f'],3),half_kelly=round(x['hk'],3),
                    wt_pct=x['wpct'],usd_per_leg=x['usd'],
                    long_leg=longleg,long_px=pL,long_sh=shL,short_leg=shortleg,short_px=pS,short_sh=shS))
gross=sum(o['usd_per_leg'] for o in out); nedge=sum(1 for o in out if o['kelly_f']>0)
print(f"\nGross per side: ${gross:,}  ({gross/NAV*100:.0f}% of $1mm)  ·  {nedge}/{len(out)} names carry a positive Kelly edge.")
json.dump({"nav":NAV,"horizon":H,"method":"screener |Z| top20; fade; 65d-decile event study; half-Kelly proportional",
           "trades":out}, open("_kelly_spreads.json","w",encoding="utf-8"), indent=1)
print("Saved: _kelly_spreads.json")
