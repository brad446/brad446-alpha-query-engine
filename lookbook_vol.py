"""lookbook_vol.py -> backtest/lookbook_vol.json - the volatility page of the Peer-RSI Lookbook (Brad 2026-10-17: "one edge that I see, is
potentially buying volatility in these? Straddles?" ... "add the volatility page to the lookbook").

1. GROUP: do peer-RSI extremes precede BIGGER moves (either way)? All Compass funds pooled, causal percentiles, one observation per calendar
   week: share of event-weeks whose |move| over h beat the fund's own normal median |move| (50% = no effect), the average |move| as a multiple
   of normal, and forward realized vol / trailing 21-day realized vol as a multiple of the all-days ratio.
2. TODAY'S STRADDLES for every lookbook fund: the ATM Nov-20 straddle (nearest strike with two-sided quotes on both legs), its break-even move,
   and the at-expiry P&L it would have made after each of the fund's past extremes (same side and length) vs on every day (the volatility
   risk premium is what the 'every day' column shows).
Run before compass_lookbook.py (which renders it). Quotes are the latest the chain returns (Friday's close on a weekend).
"""
import json, math
from datetime import date, datetime
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from scipy.stats import binomtest

BASE = Path(__file__).resolve().parent; W = BASE / "web/data"; B = BASE / "backtest"
idx = json.loads((W / "peer_rsi" / "_index.json").read_text(encoding="utf-8"))
LB = json.loads((B / "compass_lookbook.json").read_text(encoding="utf-8"))
px = yf.download(sorted(idx), start="2007-06-01", auto_adjust=True, progress=False)["Close"]; px.index = pd.to_datetime(px.index).tz_localize(None)
WINS = (("since 2021", "2021-01-01", 252), ("full history", None, 504)); HZ = (5, 10, 21)
def causal(vals, dates, start, minn):
    hist, out = [], []
    for v, d in zip(vals, dates):
        if start and d < start: out.append(np.nan); continue
        k = int(np.searchsorted(hist, v, side="right")); hist.insert(k, v); out.append(k / len(hist) * 100 if len(hist) >= minn else np.nan)
    return np.array(out)

# ── 1. group test ──
G = {}; PCS = {}
for t, meta in idx.items():
    if t not in px: continue
    P = json.loads((W / "peer_rsi" / f"{t}.json").read_text(encoding="utf-8")); d = pd.to_datetime(P["d"])
    cl = px[t].reindex(d).ffill(); c = cl.values; N = len(c); lr = np.log(cl).diff()
    rv_tr = lr.rolling(21).std().values
    for n in (10, 21, 65):
        for wn, st, mn in WINS:
            pc = causal(P[f"r{n}"], P["d"], st, mn); PCS[(t, n, wn)] = pc; ok = ~np.isnan(pc)
            if not ok.any(): continue
            first = int(np.argmax(ok))
            for h in HZ:
                mv = np.abs(np.r_[c[h:] / c[:-h] - 1, [np.nan] * h])
                rv_f = lr.rolling(h).std().shift(-h).values; ex = rv_f / rv_tr
                bm, bex = np.nanmedian(mv[first:]), np.nanmedian(ex[first:])
                for side in ("high", "low"):
                    on = (pc >= 94.5) if side == "high" else (pc <= 5.5); K = G.setdefault((n, wn, side, h), {}); lst = -10 ** 9
                    for i in range(first, N - h):
                        if on[i] and i - lst > h and not np.isnan(mv[i]):
                            K.setdefault(str(d[i].to_period("W")), []).append((mv[i] / bm, ex[i] / bex if bex else np.nan)); lst = i
group = []
for (n, wn, side, h), K in sorted(G.items()):
    if not K: continue
    # one observation per calendar week = the week's MEDIAN ratio (50% is the no-effect line; a mean would let one big move tip a week)
    wk = [(float(np.median([a for a, _ in v])), float(np.nanmedian([b for _, b in v]))) for v in K.values()]
    k = sum(a > 1 for a, _ in wk)
    group.append({"n": n, "wn": wn, "side": side, "h": h, "weeks": len(wk), "bigger": round(k / len(wk) * 100, 1),
                  "p": binomtest(k, len(wk), .5, alternative="greater").pvalue, "mean_mult": round(float(np.mean([a for a, _ in wk])), 2), "med_mult": round(float(np.median([a for a, _ in wk])), 2),
                  "vol_exp": round(float(np.nanmedian([b for _, b in wk])), 2)})
print(f"group: {len(group)} cells; bigger-move share {min(g['bigger'] for g in group):.0f}-{max(g['bigger'] for g in group):.0f}%, "
      f"{sum(g['p'] < .1 for g in group)} cells p<0.10")

# ── 2. today's straddles ──
today = date.today(); EXPS = ("2026-10-30", "2026-11-20"); straddles = []     # ~10 sessions (where the washed-out move effect lives) and the monthly
for c_ in LB["cards"]:
    t = c_["t"]; tk = yf.Ticker(t)
    try: spot = float(tk.history(period="5d")["Close"].iloc[-1]); exps = tk.options
    except Exception: continue
    if not exps: continue
    for e in EXPS:
        if e not in exps: continue
        try: ch = tk.option_chain(e)
        except Exception: continue
        cs, ps = ch.calls.set_index("strike"), ch.puts.set_index("strike")
        live = [k for k in cs.index.intersection(ps.index) if cs.at[k, "bid"] > 0 and cs.at[k, "ask"] > 0 and ps.at[k, "bid"] > 0 and ps.at[k, "ask"] > 0]
        if not live: straddles.append({"t": t, "expiry": e, "skip": "no strike with two-sided quotes on both legs"}); continue
        k = min(live, key=lambda x: abs(x - spot)); cm = (cs.at[k, "bid"] + cs.at[k, "ask"]) / 2; pm = (ps.at[k, "bid"] + ps.at[k, "ask"]) / 2
        dte = (datetime.strptime(e, "%Y-%m-%d").date() - date(2026, 10, 16)).days; h = max(5, round(dte * 252 / 365)); be = (cm + pm) / spot
        oi = int((cs.at[k, "openInterest"] if not pd.isna(cs.at[k, "openInterest"]) else 0) + (ps.at[k, "openInterest"] if not pd.isna(ps.at[k, "openInterest"]) else 0))
        P = json.loads((W / "peer_rsi" / f"{t}.json").read_text(encoding="utf-8")); d = pd.to_datetime(P["d"]); cl = px[t].reindex(d).ffill().values; N = len(cl)
        rv1y = float(np.nanstd(np.diff(np.log(cl))[-252:]) * math.sqrt(252) * 100)
        row = {"t": t, "side": c_["side"], "expiry": e, "sessions": h, "strike": float(k), "spot": round(spot, 2), "straddle": round(cm + pm, 2), "be": round(be * 100, 2),
               "iv": round(float((cs.at[k, "impliedVolatility"] + ps.at[k, "impliedVolatility"]) / 2) * 100, 1), "rv1y": round(rv1y, 1), "oi": oi,
               "suspect": oi < 50 or abs(k / spot - 1) > .03, "w": {}}
        for wn, st, mn in WINS:
            best = None
            for n, _ in c_["lens"]:
                pc = PCS.get((t, n, wn))
                if pc is None or not (~np.isnan(pc)).any(): continue
                first = int(np.argmax(~np.isnan(pc))); on = (pc >= 94.5) if c_["side"] == "high" else (pc <= 5.5)
                mv = np.array([abs(cl[i + h] / cl[i] - 1) for i in range(first, N - h)]); ev, lst = [], -10 ** 9
                for i in range(first, N - h):
                    if on[i] and i - lst > h: ev.append(abs(cl[i + h] / cl[i] - 1)); lst = i
                if len(ev) < 3: continue
                ev = np.array(ev); bwin = (mv > be).mean()
                r = {"len": n, "eps": len(ev), "win": round((ev > be).mean() * 100, 1), "bwin": round(bwin * 100, 1), "pnl": round((ev - be).mean() * 100, 2),
                     "bpnl": round((mv - be).mean() * 100, 2), "p": round(binomtest(int((ev > be).sum()), len(ev), bwin, alternative="greater").pvalue, 4)}
                if not best or r["eps"] > best["eps"]: best = r
            row["w"][wn] = best
        straddles.append(row)
        f_ = row["w"].get("full history") or {}
        print(f"  {t:5} {e} {h:>2}s straddle {row['be']:5.2f}% IV {row['iv']:4.0f} RV {rv1y:4.0f} | full: {f_.get('win')}% vs {f_.get('bwin')}% n{f_.get('eps')} P&L {f_.get('pnl')} vs {f_.get('bpnl')}"
              + (" [QUOTE SUSPECT]" if row["suspect"] else ""))
json.dump({"asof": str(today), "expiries": EXPS, "group": group, "straddles": straddles}, open(B / "lookbook_vol.json", "w", encoding="utf-8"), indent=1, default=str)
print("saved", B / "lookbook_vol.json")
