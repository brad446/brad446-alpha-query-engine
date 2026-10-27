# Kelly-weighted book for the platform's TOP 10 board trades.
# Method (same Kelly as the spread work + the house board convention):
#   p* = (w21*n + 0.5*K)/(n+K)          Bayesian shrink toward 0.5 (K=25)
#   b  = min(m21, MCAP)/LOSS_REF        payoff (avg move capped 8% over a 3% loss ref)
#   f  = max(p* - (1-p*)/b, 0)          full Kelly ; half-Kelly = 0.5*f
#   wt%= half-Kelly PROPORTIONAL, allocating a $1,000,000 long book (sums to ~100%)
# Attaches the 20-30-30-20 long ladder (TP +4/8/12/16%, CL -3/6/9/12%) = exit-before-entry.
# Reads board_ranked.json. Writes _kelly_top10.json. No orders placed.
import json
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

NAV=1_000_000; K=25; LOSS_REF=3.0; MCAP=8.0; TOPN=10
b=json.load(open("web/data/board_ranked.json",encoding="utf-8"))
act=sorted(b["act"], key=lambda x:-(x.get("score") or x.get("escore") or 0))[:TOPN]

def px_of(x):
    p=x.get("px") or 0
    if p: return round(float(p),2)
    try: return round(float(yf.Ticker(x["inst"]).history(period="5d")["Close"].iloc[-1]),2)
    except Exception: return 0.0

for x in act:
    w=(x.get("w21") or 50)/100.0; m=abs(x.get("m21") or 1.0); n=x.get("n") or 20
    p=(w*n + 0.5*K)/(n+K); bb=min(m,MCAP)/LOSS_REF
    f=max(p-(1-p)/bb,0.0)
    x["p"],x["b"],x["f"],x["hk"]=p,bb,f,0.5*f
fsum=sum(x["hk"] for x in act) or 1.0
for x in act:
    x["wpct"]=round(x["hk"]/fsum*100,2); x["usd"]=round(x["wpct"]/100*NAV); x["pxL"]=px_of(x)
    x["sh"]=round(x["usd"]/x["pxL"]) if x["pxL"] else 0

def cl(s): return str(s).encode("ascii","replace").decode()
print(f"{'#':>2} {'INST':6}{'trade':6}{'w%':>4}{'m%':>6}{'n':>5}{'p*':>6}{'b':>6}{'Kelly':>6}{'wt%':>6}{'$size':>10}{'px':>9}{'sh':>7}  {'TP1/CL1':>14}")
out=[]
for i,x in enumerate(act,1):
    px=x["pxL"]; tp=[round(px*mm,2) for mm in (1.04,1.08,1.12,1.16)]; cl_=[round(px*mm,2) for mm in (.97,.94,.91,.88)]
    t1,t2,t3,t4=round(x["sh"]*.2),round(x["sh"]*.3),round(x["sh"]*.3),0
    t4=x["sh"]-t1-t2-t3
    print(f"{i:>2} {cl(x['inst']):6}{cl(x.get('trade')):6}{(x.get('w21') or 0):>4.0f}{(x.get('m21') or 0):>6.2f}{(x.get('n') or 0):>5}"
          f"{x['p']:>6.2f}{x['b']:>6.2f}{x['f']:>6.2f}{x['wpct']:>6.2f}{x['usd']:>10,}{px:>9.2f}{x['sh']:>7}  {tp[0]:>6.2f}/{cl_[0]:<6.2f}")
    out.append(dict(rank=i,inst=x["inst"],cls=x.get("cls"),trade=x.get("trade"),signal=cl(x.get("signal")),
                    srcs=x.get("srcs"),w21=x.get("w21"),m21=x.get("m21"),n=x.get("n"),
                    p_star=round(x["p"],3),payoff_b=round(x["b"],2),kelly_f=round(x["f"],3),half_kelly=round(x["hk"],3),
                    wt_pct=x["wpct"],usd=x["usd"],px=px,shares=x["sh"],
                    ladder_tp=tp,ladder_cl=cl_,tranches=[t1,t2,t3,t4]))
gross=sum(o["usd"] for o in out)
print(f"\nGross long book: ${gross:,}  ({gross/NAV*100:.0f}% of $1mm)  ·  10 names, half-Kelly proportional.")
print("Exit ladder on each: TP +4/8/12/16% (sell 20-30-30-20) ; CL -3/6/9/12%.")
json.dump({"nav":NAV,"method":"board top10; half-Kelly proportional; 20-30-30-20 long ladder","book":out},
          open("_kelly_top10.json","w",encoding="utf-8"),indent=1)
print("Saved: _kelly_top10.json")
