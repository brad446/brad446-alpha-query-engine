"""commodity_momo.py - two-way COMMODITY MOMENTUM test (Brad 2026-11-29: 'Momo goes both ways' - USO up, SLV down). Runs the PRE-REGISTERED spec
research_ride/prereg_commodity_momo_2026-11-29.json (SHA in the .sha256; committed before results). Research only. Output research_ride/commodity_momo.json.
    python commodity_momo.py          (universe B = Yahoo =F, the registered source)
    python commodity_momo.py --ibkr   (universe B = IBKR continuous futures; 2026-12-01 amendment, writes commodity_momo_ibkr.json)
"""
import hashlib, json, sys, tempfile, warnings
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
yf.set_tz_cache_location(tempfile.mkdtemp())
BASE = Path(__file__).resolve().parent; R = BASE / "research_ride"
PRE = R / "prereg_commodity_momo_2026-11-29.json"; sha = hashlib.sha256(PRE.read_bytes()).hexdigest()
assert sha == (R / "prereg_commodity_momo_2026-11-29.sha256").read_text().split()[0], "pre-registration changed after it was registered"
UA = ["USO", "UNG", "UGA", "GLD", "SLV", "PPLT", "PALL", "CPER", "DBB", "DBA", "CORN", "WEAT", "SOYB", "DBC", "URA"]
UB = [r + "=F" for r in ("CL", "HO", "RB", "NG", "GC", "SI", "HG", "PL", "PA", "ZC", "ZW", "ZS", "ZL", "ZM", "KC", "SB", "CT", "CC", "LE", "HE")]
HZ = (21, 63); WINS = (("since 2020", pd.Timestamp("2020-01-01")), ("full history", pd.Timestamp("2007-01-01"))); NDRAW = 300
rng = np.random.default_rng(20261129)

IBKR = "--ibkr" in sys.argv     # 2026-12-01 amendment (research_ride/amendment_commodity_momo_ibkr_2026-12-01.json): universe B from IBKR, not Yahoo
C = yf.download(UA if IBKR else UA + UB, start="2005-01-01", auto_adjust=True, progress=False, threads=True)["Close"]
C.index = pd.to_datetime(C.index).tz_localize(None); C = C.sort_index()
if IBKR:   # IBKR continuous front month (ib_fetch.hist_cont, 15 Y asked), each root kept from its first REAL-volume session; on the ETFs' NYSE calendar
    sys.path.insert(0, str(BASE)); import ib_fetch as IBF
    ib, _p = IBF.connect(client_id=31); ib.RequestTimeout = 120; IBINFO = {}
    for t in UB:
        r = t[:-2]; df = IBF.hist_cont(ib, r, IBF._CONT_EXCH[r], duration="15 Y")
        if df is None or df.empty: IBINFO[t] = "no data"; continue
        v = df["Volume"]; st = v[v > 0].index.min(); c = df.loc[st:, "Close"]; c = c[~c.index.duplicated(keep="last")]
        C[t] = c.reindex(C.index); IBINFO[t] = f"{st.date()}..{df.index[-1].date()} served {df.attrs.get('served')}"
        print(f"  IBKR {t}: {IBINFO[t]}")
    ib.disconnect()
C = C.where(C > 0)                                                   # WTI went negative in Apr 2020: a non-positive close is not a usable price
UA = [t for t in UA if t in C and C[t].notna().sum() > 300]; UB = [t for t in UB if t in C and C[t].notna().sum() > 300]
print(f"universe A {len(UA)} ETFs, B {len(UB)} futures; {C.index[0].date()}..{C.index[-1].date()}")
wk = C.index.to_period("W")
SAMPLE = pd.DatetimeIndex(pd.Series(C.index, index=C.index).groupby(wk).max().values); SAMPLE = SAMPLE[SAMPLE >= pd.Timestamp("2007-01-01")]
F = {h: (C.shift(-h) / C - 1) for h in HZ}

def sel_test(state, X, sign, start):
    st = state.loc[state.index >= start]; Xs = X.reindex(st.index); obs, avail, ks = [], [], []
    for d in st.index:
        x = Xs.loc[d].values; s = st.loc[d].fillna(False).values.astype(bool); ok = ~np.isnan(x); sel = s & ok
        if sel.sum() == 0: continue
        obs.append(x[sel].mean()); avail.append(x[ok]); ks.append(int(sel.sum()))
    if len(obs) < 10: return None
    obs = np.array(obs); hit = float((sign * obs > 0).mean() * 100); ph = np.empty(NDRAW)
    for j in range(NDRAW):
        hh = 0
        for a, k in zip(avail, ks): hh += sign * a[rng.choice(len(a), size=min(k, len(a)), replace=False)].mean() > 0
        ph[j] = hh / len(obs) * 100
    return {"weeks": len(obs), "hit": round(hit, 1), "base": round(float(ph.mean()), 1), "edge": round(hit - float(ph.mean()), 1),
            "p": float(((ph >= hit).sum() + 1) / (NDRAW + 1)), "mean_ret": round(float(np.mean(sign * obs)) * 100, 2), "avg_n": round(float(np.mean(ks)), 1)}

MOM = (C.shift(21) / C.shift(252) - 1)
hi126 = (C >= C.shift(1).rolling(126, min_periods=120).max()).astype(float).groupby(wk).transform("max") > 0
lo126 = (C <= C.shift(1).rolling(126, min_periods=120).min()).astype(float).groupby(wk).transform("max") > 0
hi63 = (C >= C.shift(1).rolling(63, min_periods=60).max()).astype(float).groupby(wk).transform("max") > 0
lo63 = (C <= C.shift(1).rolling(63, min_periods=60).min()).astype(float).groupby(wk).transform("max") > 0
r63 = C / C.shift(63) - 1; r21 = C / C.shift(21) - 1; acc = (C / C.shift(31) - 1) - (C.shift(31) / C.shift(63) - 1)
STATES = {("C0", "long"): MOM > 0, ("C0", "short"): MOM < 0,
          ("T2", "long"): hi126 & (r63 > 0) & (acc > 0), ("T2", "short"): lo126 & (r63 < 0) & (acc < 0),
          ("FAST", "long"): hi63 & (r21 > 0), ("FAST", "short"): lo63 & (r21 < 0)}
cells = []
for (trig, side), M in STATES.items():
    sign = 1 if side == "long" else -1; Ms = M.reindex(SAMPLE)
    for uni, names in (("A_etfs", UA), ("B_futures", UB)):
        for h in HZ:
            X = F[h][names].reindex(SAMPLE)
            for wn, start in WINS:
                r = sel_test(Ms[names], X, sign, start)
                if r: cells.append({"trig": trig, "side": side, "uni": uni, "h": h, "win": wn, **r})
order = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); Mn = len(cells); qmin = 1.0
for rk, i in enumerate(order, 1): cells[i]["q_raw"] = cells[i]["p"] * Mn / rk
for i in reversed(order): qmin = min(qmin, cells[i]["q_raw"]); cells[i]["q"] = round(min(1.0, qmin), 3)
for c in cells: c["bar"] = c["edge"] >= 5 and c["p"] < 0.10; c["bh"] = c["bar"] and c["q"] <= 0.20
get = lambda trig, side, uni, h, win: next((c for c in cells if (c["trig"], c["side"], c["uni"], c["h"], c["win"]) == (trig, side, uni, h, win)), None)
verd = {}
for (trig, side) in STATES:
    v = "FAIL"
    for h in HZ:
        a, b, fb = get(trig, side, "A_etfs", h, "since 2020"), get(trig, side, "A_etfs", h, "full history"), get(trig, side, "B_futures", h, "since 2020")
        if not a or not a["bar"]: continue
        agree = b is not None and (b["edge"] > 0) == (a["edge"] > 0); bok = fb is None or (fb["edge"] > 0) == (a["edge"] > 0)
        if a["bh"] and agree and bok: v = "PASS"; break
        v = "LEAD"
    verd[f"{trig}|{side}"] = v
last = SAMPLE[-1]
now = {f"{trig}|{side}": sorted([t for t in UA + UB if bool(STATES[(trig, side)].reindex(SAMPLE).loc[last].get(t, False))]) for (trig, side) in STATES}
out = {"sha": sha, "built": str(pd.Timestamp.today().date()), "asof": str(C.index[-1].date()), "n_cells": Mn, "n_bar": sum(c["bar"] for c in cells),
       "n_bh": sum(c["bh"] for c in cells), "cells": cells, "verdicts": verd, "now": now, "universe": {"A": UA, "B": UB}}
if IBKR: out["source_B"] = {"src": "IBKR continuous futures (CONTFUT), from first real-volume session", "roots": IBINFO, "amendment": "research_ride/amendment_commodity_momo_ibkr_2026-12-01.json"}
(R / ("commodity_momo_ibkr.json" if IBKR else "commodity_momo.json")).write_text(json.dumps(out, default=str), encoding="utf-8")
print(f"cells {Mn}: {out['n_bar']} pass the bar, {out['n_bh']} survive BH (chance ~{round(Mn * .1)})")
for c in sorted(cells, key=lambda c: (c["uni"], c["trig"], c["side"], c["h"], c["win"])):
    print(f"  {c['uni']:<9} {c['trig']:<4} {c['side']:<5} +{c['h']:<2} {c['win']:<12} wk {c['weeks']:>4} n {c['avg_n']:>4} hit {c['hit']:>5} base {c['base']:>5} edge {c['edge']:>+5} p {c['p']:.3f} q {c['q']:.2f} ret {c['mean_ret']:+.2f}")
for k, v in verd.items(): print("verdict", k, v)
print("now", now)
