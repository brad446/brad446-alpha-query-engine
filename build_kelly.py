# Add fresh positions in the top-20 board names we DON'T already hold, sized by KELLY scaled into a
# 3%-7.5% band. Kelly uses each signal's edge stats with two best-practice guardrails:
#   1. win rate shrunk toward 0.50 by sample size  (p* = (p·n + 0.5·K)/(n+K), K=25) — tempers thin n
#   2. reward/risk b = min(median move, 8%) / 3%   — 3% = our first cut-loss rung; cap tames noisy medians
# Then f = p* - (1-p*)/b (full Kelly, floored at 0), min-max mapped across the names to [3%, 7.5%].
# Singles → long stock. XLE/TAN → dollar-neutral ratio pair (long XLE / short TAN, per-leg = the weight).
import sys, json
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from datetime import datetime
from order_log import append_order
NAV = 500000; K = 25; LOSS_REF = 3.0; MCAP = 8.0; LO, HI = 3.0, 7.5
TODAY = datetime.now().strftime("%Y-%m-%d"); TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS, MK, LOG = "web/data/option_positions.json", "web/data/option_marks.json", "web/data/order_log.json"
CONID = {"NVDA": 4815747, "PANW": 110619459, "LIN": 617155599}
TARGETS = ["NVDA","PANW","VGT","ORCL","TJX","AAPL","KLAC","REGN","LIN","XLK","LRCX","AMZN","C","KKR","XLE/TAN"]

def spot(t): return round(float(yf.Ticker(t).history(period="1d")["Close"].iloc[-1]), 2)

board = json.load(open("web/data/board_ranked.json", encoding="utf-8"))
stat = {}
for c in board.get("act", []) + board.get("watch", []):
    inst = str(c.get("inst"))
    if inst in TARGETS and inst not in stat:
        stat[inst] = dict(w=(c.get("w21") or 50)/100.0, m=abs(c.get("m21") or 1.0), n=c.get("n") or 20, sig=str(c.get("signal")))
rows = []
for t in TARGETS:
    s = stat.get(t)
    if not s: print(f"!! {t} not on board — skipping"); continue
    p = (s["w"]*s["n"] + 0.5*K) / (s["n"] + K)          # sample-shrunk win prob
    b = min(s["m"], MCAP) / LOSS_REF                     # reward/risk vs the -3% rung
    f = max(p - (1-p)/b, 0.0)                            # full Kelly, floored
    rows.append(dict(t=t, p=p, b=b, f=f, **s))
fmin = min(r["f"] for r in rows); fmax = max(r["f"] for r in rows)
for r in rows:
    r["wpct"] = round(LO + (r["f"]-fmin)/(fmax-fmin)*(HI-LO), 1) if fmax > fmin else 5.0

P = json.load(open(POS, encoding="utf-8")); new = []
print(f"{'NAME':8}{'w21':>5}{'n':>5}{'p*':>6}{'b':>6}{'Kelly':>7}{'wt%':>6}{'detail':>26}")
tot = 0
for r in sorted(rows, key=lambda x: -x["wpct"]):
    t = r["t"]; usd = r["wpct"]/100*NAV
    if t == "XLE/TAN":                                   # dollar-neutral ratio pair: long XLE / short TAN
        xp, tp = spot("XLE"), spot("TAN"); xsh = round(usd/xp); tsh = round(usd/tp)
        ratio = round(xp/tp, 4); stop = round(ratio*0.98, 4); tgt = round(ratio*1.04, 4)
        base = (f"XLE/TAN ratio-reversion pair (board 21d alignment cross) — FILLED {TS}, {r['wpct']}% NAV/leg dollar-neutral "
                f"(${usd:,.0f}/leg). Ratio {ratio} · stop {stop} (-2%) · target {tgt} (+4%). KELLY-sized: win {r['w']*100:.0f}% "
                f"(n{r['n']}) p*={r['p']:.2f}, b={r['b']:.2f}, f={r['f']:.2f}. Rides the ratio stop, NOT the 20-30-30-20 ladder.")
        new += [
          {"id":"xle_long_pair","sym":f"XLE long · XLE/TAN ratio ({r['wpct']}% pair)","side":"Long","ticker":"XLE",
           "structure":"long_equity","shares":xsh,"mult":1,"premium_kind":"debit","entry_prem":xp,"open_dt":TODAY,
           "status":"filled","orig_qty":xsh,"tp_fired":[],"cl_fired":[],"ladder_exempt":True,"note":"LONG leg — "+base},
          {"id":"tan_short_pair","sym":f"TAN short · XLE/TAN ratio ({r['wpct']}% pair)","side":"Short","ticker":"TAN",
           "structure":"short_index","shares":tsh,"mult":1,"premium_kind":"credit","entry_prem":tp,"open_dt":TODAY,
           "status":"filled","orig_qty":tsh,"tp_fired":[],"cl_fired":[],"ladder_exempt":True,"note":"SHORT leg — "+base}]
        tot += usd  # one leg's worth of capital at risk (dollar-neutral)
        print(f"{t:8}{r['w']*100:>5.0f}{r['n']:>5}{r['p']:>6.2f}{r['b']:>6.2f}{r['f']:>7.2f}{r['wpct']:>6}   L XLE {xsh}@{xp} / S TAN {tsh}@{tp}")
        continue
    px = spot(t); sh = round(usd/px); dollars = round(sh*px); tot += dollars; pid = f"{t.lower()}_long"
    pos = {"id": pid, "sym": f"{t} · long stock (Kelly {r['wpct']}%)", "side": "Long", "ticker": t,
           "structure": "long_equity", "shares": sh, "mult": 1, "premium_kind": "debit", "entry_prem": px,
           "open_dt": TODAY, "status": "filled", "orig_qty": sh, "tp_fired": [], "cl_fired": [],
           "note": f"Board top-20 idea ({r['sig']}) — FILLED {TS}: long {sh} sh @ {px} = ${dollars:,} = {r['wpct']}% NAV. "
                   f"KELLY-sized (3-7.5% band): win {r['w']*100:.0f}% (n{r['n']}) shrunk p*={r['p']:.2f}, b={r['b']:.2f}, f={r['f']:.2f}. "
                   f"20-30-30-20 long ladder (TP +4/8/12/16%, CL -3/6/9/12%)."}
    if t in CONID: pos["ibkr_conid"] = CONID[t]
    new.append(pos)
    print(f"{t:8}{r['w']*100:>5.0f}{r['n']:>5}{r['p']:>6.2f}{r['b']:>6.2f}{r['f']:>7.2f}{r['wpct']:>6}   long {sh}@{px} = ${dollars:,}")

P += new
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for p in new:
    append_order(ts=TS, id=p["id"], sym=p["sym"], action="open", side=p["side"], qty=p["shares"], unit="sh",
                 px=p["entry_prem"], kind="equity", detail=f"FILLED @ {TS} · {p['side'].lower()} {p['shares']} sh @ {p['entry_prem']} · Kelly-sized board idea",
                 usd=round(p["shares"]*p["entry_prem"]), realized=None, status="filled")
print(f"\nAdded {len(new)} positions ({len(rows)} ideas incl. the XLE/TAN pair) · ${tot:,.0f} gross deployed ({tot/NAV*100:.1f}% NAV).")
