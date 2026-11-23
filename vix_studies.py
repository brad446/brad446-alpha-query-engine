"""vix_studies.py - runs the PRE-REGISTERED VIX futures curve hypotheses (research_vix/prereg_2026-11-23.json, SHA in the .sha256 file;
registered and committed before any result) on the CBOE VX panel built by vix_curve.py. Research only: no size, no desk route.
Output: research_vix/vix_studies.json (+ the event lists) for vix_brief.py.
    python vix_studies.py
"""
import hashlib, json, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
from scipy.stats import binomtest
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent; R = BASE / "research_vix"
PRE = R / "prereg_2026-11-23.json"
sha = hashlib.sha256(PRE.read_bytes()).hexdigest()
assert sha == (R / "prereg_2026-11-23.sha256").read_text().split()[0], "pre-registration changed after it was registered"
SPEC = json.loads(PRE.read_text(encoding="utf-8"))
P = pd.read_parquet(BASE / "data/vix_futures/vx_panel.parquet")
C = pd.read_parquet(BASE / "data/vix_futures/vx_curve.parquet")
DAYS = pd.DatetimeIndex(sorted(P.date.unique())); DPOS = {d: i for i, d in enumerate(DAYS)}
SET = P.pivot_table(index="date", columns="contract", values="settle")
EXP = P.groupby("contract").expiry.max()
EXP_POS = {k: (np.searchsorted(DAYS, v) if v <= DAYS[-1] else len(DAYS) - 1 + int(np.busday_count(DAYS[-1].date(), v.date())))
           for k, v in EXP.items()}                                    # index of the final settlement session (future expiries: business days past the data)
ORDER = EXP.sort_values().index.tolist()

def spot(t, start="2000-01-01"):
    s = yf.download(t, start=start, progress=False, auto_adjust=True)["Close"].squeeze().dropna()
    return s[~s.index.duplicated()]
VIX, VIX3M, VVIX, VXN, QQQ, SPY = (spot(t).loc[:DAYS[-1]] for t in ("^VIX", "^VIX3M", "^VVIX", "^VXN", "QQQ", "SPY"))   # cut to the last CBOE settlement (Yahoo carries pre-market VIX prints)

def contract_for(i, h, k=0):
    """the nearest contract with >= h+3 sessions left at session i (k=1: the next one after it)."""
    live = [c for c in ORDER if EXP_POS[c] - i >= h + 3 and c in SET.columns and not np.isnan(SET.iat[i, SET.columns.get_loc(c)])]
    return live[k] if len(live) > k else None

def ret(i, h, k=0):
    c = contract_for(i, h, k)
    if c is None or i + h >= len(DAYS): return None, None, None
    a, b = SET[c].iat[i], SET[c].iat[i + h]
    if np.isnan(a) or np.isnan(b): return None, None, None
    return b / a - 1, b - a, c

def series(h, k=0, start=None):
    """the contract-rule return on EVERY session (the base)."""
    out = {}
    for i, d in enumerate(DAYS):
        if start and d < pd.Timestamp(start): continue
        r, p, c = ret(i, h, k)
        if r is not None: out[d] = (r, p)
    return pd.DataFrame(out, index=["r", "pts"]).T

def episodes(mask, gap):
    idx, last = [], -10**9
    m = mask.reindex(DAYS).fillna(False)
    for i, v in enumerate(m.values):
        if v and i - last > gap: idx.append(i)
        if v: last = i
    return idx

rng = np.random.default_rng(20261123)
def payoff_p(ev, base, sign):
    """event median (favourable sign) vs medians of 2000 random same-size samples of the base."""
    if len(ev) < 3: return None
    e = np.median(sign * ev); b = sign * base.values
    sims = np.array([np.median(rng.choice(b, len(ev), replace=False)) for _ in range(2000)])
    c = np.median(sims); return float(min(1.0, 2 * min((sims >= e).mean(), (sims <= e).mean()))), float(e), float(c)

def grade(name, idx, h, sign, base, extra=None, win_fn=None):
    """sign -1 = short vol (win when the contract falls)."""
    rows = []
    for i in idx:
        r, p, c = ret(i, h)
        if r is None: continue
        rows.append({"date": str(DAYS[i].date()), "contract": c, "r": r, "pts": p})
    E = pd.DataFrame(rows)
    out = {"h": h, "n": len(E)}
    if not len(E): return out, E
    win = (sign * E.r > 0) if win_fn is None else win_fn(E)
    bwin = (sign * base.r > 0).mean()
    out.update({"win": float(win.mean() * 100), "base": float(bwin * 100), "edge": float((win.mean() - bwin) * 100),
                "p": float(binomtest(int(win.sum()), len(E), bwin).pvalue), "med": float(np.median(sign * E.r) * 100), "base_med": float(np.median(sign * base.r) * 100),
                "worst": float((sign * E.r).min() * 100), "best": float((sign * E.r).max() * 100), "med_pts": float(np.median(sign * E.pts))})
    pp = payoff_p(E.r.values, base.r, sign); out["pay_p"] = pp[0] if pp else None
    out["odds_pass"] = bool(out["n"] >= 10 and out["edge"] >= 5 and out["p"] < 0.10)
    out["pay_pass"] = bool(pp is not None and pp[0] < 0.10 and out["med"] > out["base_med"])
    out["pass"] = out["odds_pass"] or out["pay_pass"]
    post = E[pd.to_datetime(E.date) >= "2020-01-01"]
    if len(post):
        pw = (sign * post.r > 0)
        bpost = base[base.index >= "2020-01-01"]; bw = (sign * bpost.r > 0).mean()
        out["post2020"] = {"n": len(post), "win": float(pw.mean() * 100), "base": float(bw * 100), "med": float(np.median(sign * post.r) * 100)}
    return out, E

res = {"sha": sha, "built": str(pd.Timestamp.today().date()), "asof": str(DAYS[-1].date()), "h": {}}
ratio = (VIX / VIX3M).dropna()
# ---- H1a / H1b ----
for hid in ("H1a", "H1b"):
    if hid == "H1a":
        m = (ratio >= 1.10) & (ratio.rolling(21).max().shift(1) < 1.10)
    else:
        m = (ratio < 1.00) & (ratio.shift(1) >= 1.00) & (ratio.rolling(30).max().shift(1) >= 1.10)
    idx = [i for i in episodes(m, 21) if DAYS[i] >= pd.Timestamp("2006-07-17")]
    res["h"][hid] = {"events": [str(DAYS[i].date()) for i in idx], "by_h": {}}
    for h in (5, 10, 21):
        base = series(h, start="2006-07-17")
        g, E = grade(hid, idx, h, -1, base); res["h"][hid]["by_h"][h] = g; res["h"][hid].setdefault("ev", {})[h] = E.to_dict("records")
    print(hid, len(idx), {h: (round(v.get("win", 0), 1), round(v.get("base", 0), 1), round(v.get("p", 1), 3), v.get("pass")) for h, v in res["h"][hid]["by_h"].items()})

# ---- H2 / H3 ----
vv_med = VVIX.rolling(252).median()
st = (C.slope >= 0.08) & (VVIX.reindex(C.index) < vv_med.reindex(C.index))
st = st & (C.index >= "2008-01-01")
prev_out = (~st).rolling(10).sum().shift(1) >= 10
m2 = st & prev_out
idx2 = episodes(m2, 0)
res["h"]["H2"] = {"events": [str(DAYS[i].date()) for i in idx2], "by_h": {}}
res["h"]["H3"] = {"events": res["h"]["H2"]["events"], "by_h": {}}
for h in (10, 21):
    base = series(h, start="2008-01-01")
    g, E = grade("H2", idx2, h, -1, base); res["h"]["H2"]["by_h"][h] = g; res["h"]["H2"].setdefault("ev", {})[h] = E.to_dict("records")
    # calendar: short h-eligible contract, long the next; P&L points = -(d1) + d2
    def cal(i):
        r1, p1, c1 = ret(i, h, 0); r2, p2, c2 = ret(i, h, 1)
        return None if p1 is None or p2 is None else (-p1 + p2)
    allc = pd.Series({d: cal(i) for i, d in enumerate(DAYS) if d >= pd.Timestamp("2008-01-01")}).dropna()
    evc = pd.Series([cal(i) for i in idx2]).dropna()
    bw = (allc > 0).mean(); w = (evc > 0)
    g3 = {"h": h, "n": len(evc), "win": float(w.mean() * 100), "base": float(bw * 100), "edge": float((w.mean() - bw) * 100),
          "p": float(binomtest(int(w.sum()), len(evc), bw).pvalue) if len(evc) else None, "med_pts": float(evc.median()), "base_med_pts": float(allc.median()),
          "worst_pts": float(evc.min()), "unit": "VX points per 1:1 spread ($1,000 per point)"}
    pp = payoff_p(evc.values, allc, 1); g3["pay_p"] = pp[0] if pp else None
    g3["odds_pass"] = bool(g3["n"] >= 10 and g3["edge"] >= 5 and g3["p"] < 0.10); g3["pay_pass"] = bool(pp and pp[0] < 0.10 and g3["med_pts"] > g3["base_med_pts"])
    g3["pass"] = g3["odds_pass"] or g3["pay_pass"]
    evd = [DAYS[i] for i in idx2]; ev_s = pd.Series([cal(i) for i in idx2], index=evd).dropna()
    pe = ev_s[ev_s.index >= "2020-01-01"]; pb = allc[allc.index >= "2020-01-01"]
    g3["post2020"] = {"n": len(pe), "win": float((pe > 0).mean() * 100), "base": float((pb > 0).mean() * 100), "med_pts": float(pe.median())} if len(pe) else None
    g3["pre2020"] = {"n": int((ev_s.index < "2020-01-01").sum()), "win": float((ev_s[ev_s.index < "2020-01-01"] > 0).mean() * 100), "base": float((allc[allc.index < "2020-01-01"] > 0).mean() * 100)}
    yrs = ev_s.groupby(ev_s.index.year).apply(lambda x: (x > 0).mean()); g3["years_win_share"] = {int(k): round(float(v) * 100) for k, v in yrs.items()}
    res["h"]["H3"]["by_h"][h] = g3
print("H2", len(idx2), {h: (round(v.get("win", 0), 1), round(v.get("base", 0), 1), round(v.get("p", 1), 3), v.get("pass")) for h, v in res["h"]["H2"]["by_h"].items()})
print("H3", {h: (round(v["win"], 1), round(v["base"], 1), round(v["p"] or 1, 3), v["pass"], round(v["med_pts"], 2)) for h, v in res["h"]["H3"]["by_h"].items()})

# ---- H4: VXN - VIX ----
spr = (VXN - VIX).dropna(); z = (spr - spr.rolling(252).mean()) / spr.rolling(252).std()
m4 = (z >= 2) & (z.rolling(21).max().shift(1) < 2)
d4 = [d for d in m4[m4].index if d >= pd.Timestamp("2002-01-01")]
ep4, last = [], None
for d in d4:
    if last is None or (spr.index.get_loc(d) - spr.index.get_loc(last)) > 21: ep4.append(d)
    last = d
rel = (QQQ / SPY).dropna()
res["h"]["H4"] = {"events": [str(d.date()) for d in ep4], "by_h": {}}
for h in (10, 21):
    ds = (spr.shift(-h) - spr).dropna(); dr = (rel.shift(-h) / rel - 1).dropna()
    a = ds.reindex(ep4).dropna(); b = dr.reindex(ep4).dropna()
    bA = (ds[ds.index >= "2002-01-01"] < 0).mean(); bB = (dr[dr.index >= "2002-01-01"] > 0).mean()
    gA = {"n": len(a), "win": float((a < 0).mean() * 100), "base": float(bA * 100), "p": float(binomtest(int((a < 0).sum()), len(a), bA).pvalue), "med": float(a.median())}
    gB = {"n": len(b), "win": float((b > 0).mean() * 100), "base": float(bB * 100), "p": float(binomtest(int((b > 0).sum()), len(b), bB).pvalue), "med": float(b.median() * 100)}
    for g in (gA, gB): g["edge"] = g["win"] - g["base"]; g["pass"] = bool(g["n"] >= 10 and g["edge"] >= 5 and g["p"] < 0.10)
    res["h"]["H4"]["by_h"][h] = {"spread_narrows": gA, "qqq_beats_spy": gB}
print("H4", len(ep4), {h: (round(v['spread_narrows']['win'], 1), round(v['spread_narrows']['base'], 1), round(v['qqq_beats_spy']['win'], 1), round(v['qqq_beats_spy']['base'], 1)) for h, v in res["h"]["H4"]["by_h"].items()})

# ---- H5: cheap hedge ----
pct = VIX.rolling(252).apply(lambda x: (x <= x[-1]).mean(), raw=True)
st5 = pct <= 0.20; m5 = st5 & ((~st5).rolling(10).sum().shift(1) >= 10)
idx5 = [i for i in episodes(m5, 0) if DAYS[i] >= pd.Timestamp("2005-01-01")]
res["h"]["H5"] = {"events": [str(DAYS[i].date()) for i in idx5], "by_h": {}}
base = series(21, start="2005-01-01")
g, E = grade("H5", idx5, 21, 1, base)
if len(E):
    g["rise20"] = float((E.r >= 0.20).mean() * 100); g["base_rise20"] = float((base.r >= 0.20).mean() * 100)
res["h"]["H5"]["by_h"][21] = g; res["h"]["H5"]["ev"] = {21: E.to_dict("records")}
print("H5", len(idx5), (round(g.get("win", 0), 1), round(g.get("base", 0), 1), round(g.get("p", 1), 3), g.get("pass"), g.get("rise20"), g.get("base_rise20")))

# ---- live episodes: signals whose 21-session window has not finished, marked to the last settlement ----
live = []
for hid in ("H1a", "H1b"):
    for d in res["h"][hid]["events"]:
        i = DPOS[pd.Timestamp(d)]
        if i + 21 < len(DAYS): continue
        c = contract_for(i, 21)
        if c is None: continue
        a0, a1 = SET[c].iat[i], SET[c].iat[len(DAYS) - 1]
        live.append({"id": hid, "date": d, "contract": c, "entry": float(a0), "last": float(a1), "sessions": len(DAYS) - 1 - i, "short_vol_pct": float(-(a1 / a0 - 1) * 100), "pts": float(a1 - a0)})
res["live"] = live; print("live episodes", live)
# ---- today's state ----
last = DAYS[-1]
res["now"] = {"date": str(last.date()), "vix": float(VIX.iloc[-1]), "vix3m": float(VIX3M.iloc[-1]), "ratio": float(ratio.iloc[-1]),
              "ratio_pctile": float((ratio <= ratio.iloc[-1]).mean() * 100), "vvix": float(VVIX.iloc[-1]), "vxn": float(VXN.iloc[-1]),
              "vxn_vix_z": float(z.iloc[-1]), "vx1": float(C.vx1.iloc[-1]), "vx2": float(C.vx2.iloc[-1]), "vx3": float(C.vx3.iloc[-1]),
              "c1": C.c1.iloc[-1], "c2": C.c2.iloc[-1], "dte1": int(C.dte1.iloc[-1]), "slope": float(C.slope.iloc[-1]), "slope_pctile": float((C.slope <= C.slope.iloc[-1]).mean() * 100),
              "vix_pct252": float(pct.iloc[-1]), "active": {"H1a": bool(m.iloc[-1]) if False else None}}
res["now"]["active"] = {"H1a": bool(((ratio >= 1.10) & (ratio.rolling(21).max().shift(1) < 1.10)).iloc[-1]),
                        "H1b": bool(((ratio < 1.00) & (ratio.shift(1) >= 1.00) & (ratio.rolling(30).max().shift(1) >= 1.10)).iloc[-1]),
                        "H2": bool(st.reindex([last]).fillna(False).iloc[-1]), "H4": bool((z >= 2).iloc[-1]), "H5": bool(st5.iloc[-1])}
# the whole curve on the last day + a month ago + the 2004+ median shape (by contract rank)
cur = P[P.date == last].query("expiry > @last").sort_values("expiry")
res["curve_now"] = [{"contract": r.contract, "expiry": str(r.expiry.date()), "settle": float(r.settle)} for r in cur.itertuples()]
d21 = DAYS[-22]; c21 = P[P.date == d21].query("expiry > @d21").sort_values("expiry")
res["curve_21"] = {"date": str(d21.date()), "pts": [float(x) for x in c21.settle.values]}
res["ratio_series"] = {"d": [str(d.date()) for d in ratio.index], "v": [round(float(x), 4) for x in ratio.values]}
res["slope_series"] = {"d": [str(d.date()) for d in C.index], "v": [round(float(x), 4) for x in C.slope.values]}
(R / "vix_studies.json").write_text(json.dumps(res, default=str), encoding="utf-8")
print("now", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in res["now"].items()})
print("saved research_vix/vix_studies.json")
