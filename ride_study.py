"""ride_study.py - MOMENTUM / RIDE trigger study (Brad 2026-11-29: scaling ideas of G. West / SFI and Bill Miller -> momentum triggers for the TEF).
Runs the PRE-REGISTERED spec research_ride/prereg_2026-11-29.json (SHA in the .sha256; committed before results): control C0 (12-1 momentum),
T1 Hurst fade/ride switch, T2 acceleration breakout, T3 sector participation. Research only: no size, no desk route.
Output research_ride/ride_study.json.
    python ride_study.py
"""
import bisect, hashlib, json, sys, tempfile, warnings
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
from scipy.stats import norm
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
yf.set_tz_cache_location(tempfile.mkdtemp())
BASE = Path(__file__).resolve().parent; W = BASE / "web/data"; R = BASE / "research_ride"
PRE = R / "prereg_2026-11-29.json"; sha = hashlib.sha256(PRE.read_bytes()).hexdigest()
assert sha == (R / "prereg_2026-11-29.sha256").read_text().split()[0], "pre-registration changed after it was registered"
HZ = (21, 63, 126); WINS = (("since 2020", pd.Timestamp("2020-01-01")), ("full history", pd.Timestamp("2007-01-01"))); NDRAW = 300
rng = np.random.default_rng(20261129)

# ---------- data ----------
ru = json.loads((W / "rangeclose_universe.json").read_text(encoding="utf-8"))
tk = lambda x: (x["t"] if isinstance(x, dict) else x[0] if isinstance(x, list) else x).replace(".", "-")
STK = sorted({tk(x) for x in ru["stocks"]}); ETF = sorted({tk(x) for x in ru["etfs"]})
EU = json.loads((W / "earnings_universe.json").read_text(encoding="utf-8"))["stocks"]
SEC = {}
for s in EU:
    if s.get("sector"): SEC.setdefault(s["sector"], []).append(s["t"].replace(".", "-"))
ALL400 = sorted({s["t"].replace(".", "-") for s in EU})
tick = sorted(set(STK) | set(ETF) | set(ALL400))
C = yf.download(tick, start="2005-01-01", auto_adjust=True, progress=False, threads=True)["Close"]
C.index = pd.to_datetime(C.index).tz_localize(None); C = C.dropna(how="all", axis=1).sort_index()
C = C.loc[:, C.notna().sum() > 300]
STK = [t for t in STK if t in C]; ETF = [t for t in ETF if t in C]; ALL400 = [t for t in ALL400 if t in C]
print(f"prices {C.shape[1]} tickers {C.index[0].date()}..{C.index[-1].date()} | stocks {len(STK)} etfs {len(ETF)} top400 {len(ALL400)}")
CLS = {"stocks": STK, "etfs": ETF}

wk = C.index.to_period("W")
SAMPLE = pd.Series(C.index, index=C.index).groupby(wk).max().values      # last session of each calendar week
SAMPLE = pd.DatetimeIndex(SAMPLE)
SAMPLE = SAMPLE[SAMPLE >= pd.Timestamp("2007-01-01")]
F = {h: C.shift(-h) / C - 1 for h in HZ}

def excess(h, names):
    f = F[h][names]; return f.sub(f.mean(axis=1), axis=0)
XS = {(c, h): excess(h, n) for c, n in CLS.items() for h in HZ}

def sel_test(state, X, sign, start):
    """state, X: DataFrames on SAMPLE dates x names. Weekly obs = mean excess of in-state names; placebo = same count drawn at random."""
    st = state.loc[state.index >= start]; Xs = X.reindex(st.index)
    obs, avail, ks = [], [], []
    for d in st.index:
        x = Xs.loc[d].values; s = st.loc[d].values.astype(bool); ok = ~np.isnan(x)
        sel = s & ok
        if sel.sum() == 0: continue
        obs.append(x[sel].mean()); avail.append(x[ok]); ks.append(int(sel.sum()))
    if len(obs) < 10: return None
    obs = np.array(obs); hit = float((sign * obs > 0).mean() * 100)
    ph = np.empty(NDRAW)
    for j in range(NDRAW):
        hh = 0
        for a, k in zip(avail, ks):
            hh += sign * a[rng.choice(len(a), size=min(k, len(a)), replace=False)].mean() > 0
        ph[j] = hh / len(obs) * 100
    return {"weeks": len(obs), "hit": round(hit, 1), "base": round(float(ph.mean()), 1), "edge": round(hit - float(ph.mean()), 1),
            "p": float(((ph >= hit).sum() + 1) / (NDRAW + 1)), "mean_ex": round(float(np.mean(sign * obs)) * 100, 2), "avg_names": round(float(np.mean(ks)), 1)}

cells = []
def add(trig, side, cls, h, win, res, **kw):
    if res: cells.append({"trig": trig, "side": side, "cls": cls, "h": h, "win": win, **res, **kw})

# ---------- C0: 12-1 time-series momentum ----------
MOM = (C.shift(21) / C.shift(252) - 1).reindex(SAMPLE)
for cls, names in CLS.items():
    for h in HZ:
        X = XS[(cls, h)].reindex(SAMPLE)
        for side, sign, mask in (("long", 1, MOM[names] > 0), ("short", -1, MOM[names] < 0)):
            for wn, start in WINS: add("C0", side, cls, h, wn, sel_test(mask, X, sign, start))
print("C0 done")

# ---------- T2: acceleration breakout ----------
prior_hi = C.shift(1).rolling(126, min_periods=120).max(); prior_lo = C.shift(1).rolling(126, min_periods=120).min()
newhi = (C >= prior_hi).astype(float).groupby(wk).transform("max") > 0
newlo = (C <= prior_lo).astype(float).groupby(wk).transform("max") > 0
r63 = C / C.shift(63) - 1; acc = (C / C.shift(31) - 1) - (C.shift(31) / C.shift(63) - 1)
T2L = (newhi & (r63 > 0) & (acc > 0)).reindex(SAMPLE); T2S = (newlo & (r63 < 0) & (acc < 0)).reindex(SAMPLE)
for cls, names in CLS.items():
    for h in HZ:
        X = XS[(cls, h)].reindex(SAMPLE)
        for side, sign, mask in (("long", 1, T2L[names]), ("short", -1, T2S[names])):
            for wn, start in WINS: add("T2", side, cls, h, wn, sel_test(mask, X, sign, start))
print("T2 done")

# ---------- T3: sector participation ----------
rets = C[ALL400].pct_change()
bench = (1 + rets.mean(axis=1).fillna(0)).cumprod()
SECB, BRD = {}, {}
for s, mem in SEC.items():
    mem = [t for t in mem if t in C]
    if len(mem) < 8: continue
    SECB[s] = (1 + rets[mem].mean(axis=1).fillna(0)).cumprod()
    BRD[s] = (C[mem] > C[mem].rolling(50, min_periods=45).mean()).where(C[mem].notna()).mean(axis=1) * 100
SB = pd.DataFrame(SECB); BR = pd.DataFrame(BRD)
sb_hi = (SB >= SB.shift(1).rolling(63, min_periods=60).max()).astype(float).groupby(SB.index.to_period("W")).transform("max") > 0
dbr = BR - BR.shift(21)
for h in HZ:
    fx = (SB.shift(-h) / SB - 1).sub(bench.shift(-h) / bench - 1, axis=0).reindex(SAMPLE)
    for side, sign, mask in (("ride", 1, (sb_hi & (dbr >= 15)).reindex(SAMPLE)), ("narrowing", -1, (sb_hi & (dbr <= -15)).reindex(SAMPLE))):
        for wn, start in WINS: add("T3", side, "sectors", h, wn, sel_test(mask, fx, sign, start))
print(f"T3 done ({SB.shape[1]} sectors)")

# ---------- T1: Hurst switch on the stretch fade ----------
def causal_pct(v, minn=504):
    hist, out = [], np.full(len(v), np.nan)
    for i, x in enumerate(v):
        if np.isnan(x): continue
        k = bisect.bisect_right(hist, x); hist.insert(k, x)
        if len(hist) >= minn: out[i] = k / len(hist) * 100
    return out
def hurst(lr):
    ks, sds = (1, 2, 4, 8, 16), []
    for k in ks:
        n = len(lr) // k
        if n < 8: return np.nan
        sds.append(np.std(lr[:n * k].reshape(n, k).sum(axis=1), ddof=1))
    return float(np.polyfit(np.log(ks), np.log(sds), 1)[0])
EVT = []
LR = np.log(C / C.shift(1))
for cls, names in CLS.items():
    for t in names:
        c = C[t].values; s21 = (C[t] / C[t].rolling(21).mean() - 1).values; pc = causal_pct(s21); lr = LR[t].values
        last = {"hi": -10 ** 9, "lo": -10 ** 9}
        for i in range(len(c)):
            if np.isnan(pc[i]) or i < 253: continue
            for side, on in (("hi", pc[i] >= 95), ("lo", pc[i] <= 5)):
                if on:
                    if i - last[side] > 10:
                        seg = lr[i - 251:i + 1]; seg = seg[~np.isnan(seg)]
                        EVT.append((cls, t, i, side, hurst(seg) if len(seg) > 200 else np.nan))
                    last[side] = i
print(f"T1 events {len(EVT)}")
def two_prop(k1, n1, k2, n2):
    p = (k1 + k2) / (n1 + n2); se = np.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    return float(1 - norm.cdf((k1 / n1 - k2 / n2) / se)) if se > 0 else 1.0
T1 = []
for cls in CLS:
    for h in HZ:
        X = XS[(cls, h)]
        for wn, start in WINS:
            grp = {"rev": {}, "pers": {}}
            for (c2, t, i, side, H) in EVT:
                if c2 != cls or np.isnan(H): continue
                d = C.index[i]
                if d < start: continue
                x = X[t].iat[i]
                if np.isnan(x): continue
                fade = -x if side == "hi" else x
                g = "rev" if H <= 0.45 else "pers" if H >= 0.55 else None
                if g: grp[g].setdefault(str(d.to_period("W")), []).append(fade)
            wr = np.array([np.mean(v) for v in grp["rev"].values()]); wp = np.array([np.mean(v) for v in grp["pers"].values()])
            if len(wr) < 10 or len(wp) < 10: continue
            hr, hp = float((wr > 0).mean() * 100), float((wp > 0).mean() * 100)
            p = two_prop(int((wr > 0).sum()), len(wr), int((wp > 0).sum()), len(wp))
            c = {"trig": "T1", "side": "fade rev vs pers", "cls": cls, "h": h, "win": wn, "weeks": len(wr), "weeks_pers": len(wp), "hit": round(hr, 1), "base": round(hp, 1),
                 "edge": round(hr - hp, 1), "p": p, "mean_ex": round(float(wr.mean()) * 100, 2), "mean_ex_pers": round(float(wp.mean()) * 100, 2),
                 "cont_hit_pers": round(100 - hp, 1)}
            cells.append(c)
print("T1 done")

# ---------- BH, verdicts ----------
order = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); M = len(cells); qmin = 1.0
for r, i in enumerate(order, 1): cells[i]["q_raw"] = cells[i]["p"] * M / r
for i in reversed(order): qmin = min(qmin, cells[i]["q_raw"]); cells[i]["q"] = round(min(1.0, qmin), 3)
for c in cells: c["bar"] = c["edge"] >= 5 and c["p"] < 0.10; c["bh"] = c["bar"] and c["q"] <= 0.20
def get(trig, side, cls, h, win):
    return next((c for c in cells if (c["trig"], c["side"], c["cls"], c["h"], c["win"]) == (trig, side, cls, h, win)), None)
verd = {}
for trig, side, cls in [(c["trig"], c["side"], c["cls"]) for c in cells]:
    key = f"{trig}|{side}|{cls}"
    if key in verd: continue
    best = "FAIL"
    for h in HZ:
        a, b = get(trig, side, cls, h, "since 2020"), get(trig, side, cls, h, "full history")
        if not a or not b or not a["bar"]: continue
        agree = (a["edge"] > 0) == (b["edge"] > 0)
        beats = True
        if trig in ("T2",) or (trig == "T3" and side == "ride"):
            c0 = get("C0", "long" if side in ("long", "ride") else "short", cls if cls != "sectors" else "stocks", h, "since 2020")
            beats = c0 is None or a["mean_ex"] > c0["mean_ex"]
        v = "PASS" if (a["bh"] and agree and beats) else "LEAD"
        if v == "PASS": best = "PASS"; break
        best = "LEAD"
    verd[key] = best

# ---------- now ----------
last = SAMPLE[-1]
now = {"date": str(last.date()),
       "T2_long": sorted([t for t in STK + ETF if bool(T2L.loc[last].get(t, False))]),
       "T2_short": sorted([t for t in STK + ETF if bool(T2S.loc[last].get(t, False))]),
       "T3_ride": sorted([s for s in SB.columns if bool((sb_hi & (dbr >= 15)).loc[last].get(s, False))]),
       "T3_narrowing": sorted([s for s in SB.columns if bool((sb_hi & (dbr <= -15)).loc[last].get(s, False))]),
       "T1_recent": [{"t": t, "cls": c2, "date": str(C.index[i].date()), "side": side, "H": None if np.isnan(H) else round(H, 3)} for (c2, t, i, side, H) in EVT if i >= len(C) - 5]}
out = {"sha": sha, "built": str(pd.Timestamp.today().date()), "asof": str(C.index[-1].date()), "n_cells": M, "n_bar": sum(c["bar"] for c in cells), "n_bh": sum(c["bh"] for c in cells),
       "cells": cells, "verdicts": verd, "now": now, "universe": {"stocks": len(STK), "etfs": len(ETF), "sectors": list(SB.columns), "top400": len(ALL400)}}
(R / "ride_study.json").write_text(json.dumps(out, default=str), encoding="utf-8")
print(f"cells {M}: {out['n_bar']} pass the bar, {out['n_bh']} survive BH (chance ~{round(M * .1)})")
for c in sorted(cells, key=lambda c: c["p"])[:20]:
    print(f"  {c['trig']} {c['side']:<17} {c['cls']:<7} +{c['h']:<3} {c['win']:<12} wk {c['weeks']:>4} hit {c['hit']:>5} base {c['base']:>5} edge {c['edge']:>+5} p {c['p']:.4f} q {c['q']:.2f} ex {c['mean_ex']:+.2f}")
for k, v in verd.items(): print("verdict", k, v)
print("now", {k: (v if not isinstance(v, list) or len(v) < 25 else f"{len(v)} names") for k, v in now.items() if k != "T1_recent"}, "| T1 recent", len(now["T1_recent"]))
