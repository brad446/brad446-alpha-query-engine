"""
analog_regime.py - REGIME 2: the ANALOG regime (Brad, 2026-09-18: "create regime 2 which is specific to the 1990-1992
period in which the correlation of CL to 10s and steepeners...").

A theme regime (Regime 1) says "since this date, THIS group trades on different odds" and blends the evidence.
An ANALOG regime says "a past window looked like now - what was the cross-asset SIGNATURE then, does today match it,
and what happened next?"  It is a MAP, never an estimator: nothing here touches ranking or sizing, and it has to pass
its own test - the SIGNATURE MATCH - leg by leg. Where today does NOT match the analog, the page says so.

Analog #1 - the Gulf War oil shock, Aug 1990 - Dec 1992, in three phases:
   a. SHOCK      Aug-Oct 1990   crude 21 -> 41
   b. UNWIND     Nov 1990-Feb 1991   crude 35 -> 19 (Desert Storm)
   c. AFTERMATH  Mar 1991-Dec 1992   crude flat ~20; Fed eases 8% -> 3%; 2s10s +94 -> +214bp
Signature = correlation of crude's return with the change in: 10y, 2y, 2s10s, 2s30s, 5s30s, 10s30s (daily and weekly).
Data: FRED daily (DCOILWTICO spot WTI, DGS2/5/10/30 constant-maturity yields) - yields, not futures, because the futures
history on hand starts in 2000. Cached to web/data/fred_cache/; a failed download falls back to the cache.
Writes web/data/analog_regime.json (rendered by regime_protocol.py). Run before regime_protocol.py.
"""
import json, io, sys, urllib.request
from pathlib import Path
from datetime import datetime
import numpy as np, pandas as pd
sys.stdout.reconfigure(encoding="ascii", errors="replace")
WEB = Path(__file__).parent / "web"; CACHE = WEB / "data" / "fred_cache"; CACHE.mkdir(parents=True, exist_ok=True)
NOW_START = "2026-03-01"                      # the energy war-regime start (regime_blend.ENERGY_REGIME)
SERIES = ["DCOILWTICO", "DGS2", "DGS5", "DGS10", "DGS30"]
PHASES = [("a", "Shock", "1990-08-01", "1990-10-31", "Iraq invades Kuwait (Aug 2). Crude doubles; the long end sells off on inflation while the front end holds - the curve BEAR-STEEPENS with oil."),
          ("b", "Unwind", "1990-11-01", "1991-02-28", "Crude collapses into and through Desert Storm (Jan 17). Yields fall with oil; curve moves still track crude."),
          ("c", "Aftermath", "1991-03-01", "1992-12-31", "Oil is flat and irrelevant. Recession + credit crunch: the Fed cuts 8% -> 3% and the curve steepens 120bp on POLICY, not on crude.")]
SIG = [("d10", "10y yield"), ("d2", "2y yield"), ("s2_10", "2s10s"), ("s2_30", "2s30s"), ("s5_30", "5s30s"), ("s10_30", "10s30s")]
MATCH_TOL = 0.30                               # weekly corr within 0.30 AND same sign = the leg matches

def fred(s):
    fp = CACHE / f"{s}.csv"
    try:
        import subprocess                                   # curl, not urllib: FRED stalls Python's default TLS client from this machine
        raw = subprocess.run(["curl", "-s", "-m", "90", f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}"], capture_output=True, text=True, timeout=120).stdout
        if raw.count("\n") > 1000: fp.write_text(raw, encoding="utf-8")
    except Exception as e:
        print(f"  FRED {s}: download failed ({str(e)[:50]}) - using cache")
    d = pd.read_csv(io.StringIO(fp.read_text(encoding="utf-8"))); d.columns = ["d", s]
    return pd.to_numeric(d.assign(d=pd.to_datetime(d["d"])).set_index("d")[s], errors="coerce")

df = pd.concat([fred(s) for s in SERIES], axis=1, sort=True).dropna(); df.columns = ["cl", "y2", "y5", "y10", "y30"]; df = df[df.cl > 0]
x = pd.DataFrame({"cl": np.log(df.cl).diff() * 100, "d10": df.y10.diff() * 100, "d2": df.y2.diff() * 100, "s2_10": (df.y10 - df.y2).diff() * 100,
                  "s2_30": (df.y30 - df.y2).diff() * 100, "s5_30": (df.y30 - df.y5).diff() * 100, "s10_30": (df.y30 - df.y10).diff() * 100}).dropna()

def sig(a, b):
    w = x[a:b]; w5 = w.rolling(5).sum().dropna().iloc[::5]
    if len(w) < 20: return None
    lv = df[a:b]
    return {"n": len(w), "nw": len(w5), "daily": {k: round(float(w.cl.corr(w[k])), 2) for k, _ in SIG}, "weekly": {k: round(float(w5.cl.corr(w5[k])), 2) for k, _ in SIG},
            "path": {"cl": [round(float(lv.cl.iloc[0]), 1), round(float(lv.cl.iloc[-1]), 1), round(float(lv.cl.max()), 1)], "y10": [round(float(lv.y10.iloc[0]), 2), round(float(lv.y10.iloc[-1]), 2)],
                     "y2": [round(float(lv.y2.iloc[0]), 2), round(float(lv.y2.iloc[-1]), 2)],
                     "s2_10": [round(float((lv.y10 - lv.y2).iloc[0]) * 100), round(float((lv.y10 - lv.y2).iloc[-1]) * 100)], "s2_30": [round(float((lv.y30 - lv.y2).iloc[0]) * 100), round(float((lv.y30 - lv.y2).iloc[-1]) * 100)]}}

now = sig(NOW_START, "2100-01-01"); last = x.index[-1]
recent = sig((last - pd.Timedelta(days=92)).strftime("%Y-%m-%d"), "2100-01-01")        # the latest ~63 sessions: is the signature drifting toward another phase?
base = sig("1986-01-01", "2100-01-01"); pre = sig("1988-01-01", "1990-07-31")
phases = []
for key, name, a, b, story in PHASES:
    s = sig(a, b); legs = {}
    for k, _ in SIG:
        n_, p_ = now["weekly"][k], s["weekly"][k]
        legs[k] = {"now": n_, "then": p_, "match": bool(np.sign(n_) == np.sign(p_) and abs(n_ - p_) <= MATCH_TOL) if abs(p_) >= 0.15 or abs(n_) >= 0.15 else None}   # both ~0 = no signal either way
    scored = [v["match"] for v in legs.values() if v["match"] is not None]
    dist = float(np.sqrt(sum((now["weekly"][k] - s["weekly"][k]) ** 2 for k, _ in SIG)))
    dist_r = float(np.sqrt(sum((recent["weekly"][k] - s["weekly"][k]) ** 2 for k, _ in SIG))) if recent else None
    phases.append({"key": key, "name": name, "from": a, "to": b, "story": story, **s, "legs": legs, "matched": sum(scored), "scored": len(scored), "dist": round(dist, 2), "dist_recent": (round(dist_r, 2) if dist_r is not None else None)})
closest = min(phases, key=lambda p: p["dist"]); closest_r = min(phases, key=lambda p: p["dist_recent"] if p["dist_recent"] is not None else 9)

# what happened NEXT in the analog, measured from the crude peak (1990-10-11 area): 10y, 2y, 2s10s, crude
pk = df["1990-08-01":"1990-12-31"].cl.idxmax(); after = []
for lbl, days in (("+1 month", 30), ("+3 months", 91), ("+6 months", 182), ("+12 months", 365), ("+24 months", 730)):
    j = df.index[df.index.get_indexer([pk + pd.Timedelta(days=days)], method="nearest")[0]]
    after.append({"h": lbl, "cl": round(float(df.cl[j] / df.cl[pk] - 1) * 100), "y10": round(float(df.y10[j] - df.y10[pk]) * 100), "y2": round(float(df.y2[j] - df.y2[pk]) * 100),
                  "s2_10": round(float((df.y10[j] - df.y2[j]) - (df.y10[pk] - df.y2[pk])) * 100), "s2_30": round(float((df.y30[j] - df.y2[j]) - (df.y30[pk] - df.y2[pk])) * 100)})

# the verdict, in words, from the numbers
ten_ok = phases[0]["legs"]["d10"]["match"]; steep = [phases[0]["legs"][k]["match"] for k in ("s2_10", "s2_30", "s5_30", "s10_30")]
verdict = {"ten_year": bool(ten_ok), "steepeners": sum(1 for v in steep if v), "steepeners_of": len(steep),
           "front_end_now": now["weekly"]["d2"], "front_end_then": phases[0]["weekly"]["d2"]}
# ---- chart series for the pop-outs: both windows aligned at DAY 0 (the invasion / the regime start), x = sessions since day 0 ----
def aligned(d0, n):
    lv = df[d0:].iloc[:n]; xx = x[d0:].iloc[:n]
    r63 = lambda k: [None if not np.isfinite(v) else round(float(v), 2) for v in xx.cl.rolling(63).corr(xx[k])]
    return {"d0": lv.index[0].strftime("%Y-%m-%d"), "dates": [t.strftime("%Y-%m-%d") for t in lv.index], "cl": [round(float(v / lv.cl.iloc[0] * 100), 1) for v in lv.cl],
            "y10": [round(float(v - lv.y10.iloc[0]) * 100) for v in lv.y10], "y2": [round(float(v - lv.y2.iloc[0]) * 100) for v in lv.y2],
            "s2_10": [round(float(v) * 100) for v in ((lv.y10 - lv.y2) - (lv.y10 - lv.y2).iloc[0])], "s2_30": [round(float(v) * 100) for v in ((lv.y30 - lv.y2) - (lv.y30 - lv.y2).iloc[0])],
            "s5_30": [round(float(v) * 100) for v in ((lv.y30 - lv.y5) - (lv.y30 - lv.y5).iloc[0])], "s10_30": [round(float(v) * 100) for v in ((lv.y30 - lv.y10) - (lv.y30 - lv.y10).iloc[0])],
            "c10": r63("d10"), "c2_10": r63("s2_10"), "c2": r63("d2"), "roll": {k: r63(k) for k, _ in SIG}, "xdates": [t.strftime("%Y-%m-%d") for t in xx.index]}
def weekly(a, b):
    w5 = x[a:b].rolling(5).sum().dropna().iloc[::5]
    return {"d": [t.strftime("%Y-%m-%d") for t in w5.index], "cl": [round(float(v), 2) for v in w5.cl], **{k: [round(float(v), 1) for v in w5[k]] for k, _ in SIG}}
chart = {"then": aligned("1990-08-02", 610), "now": aligned(NOW_START, 610), "peak_day": int(df["1990-08-02":pk].shape[0] - 1), "legs": [[k, l] for k, l in SIG],
         "wk": {"shock": weekly("1990-08-01", "1990-10-31"), "unwind": weekly("1990-11-01", "1991-02-28"), "after": weekly("1991-03-01", "1992-12-31"), "now": weekly(NOW_START, "2100-01-01")},
         "phase_days": [[ph[1], int(df["1990-08-02":ph[2]].shape[0]), int(df["1990-08-02":ph[3]].shape[0])] for ph in PHASES]}
(WEB / "data" / "regime_charts_analog.js").write_text("window.RGC_analog=" + json.dumps(chart, separators=(",", ":")) + ";", encoding="utf-8")
out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "data_through": last.strftime("%Y-%m-%d"), "now_start": NOW_START, "tol": MATCH_TOL, "sig": SIG,
       "now": now, "recent": recent, "base": base, "pre": pre, "phases": phases, "closest": closest["key"], "closest_recent": closest_r["key"],
       "peak": pk.strftime("%Y-%m-%d"), "after": after, "verdict": verdict}
(WEB / "data" / "analog_regime.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print(f"analog regime: data through {out['data_through']} | NOW (n{now['n']}) weekly corr CL~10y {now['weekly']['d10']:+.2f}, CL~2s10s {now['weekly']['s2_10']:+.2f}, CL~2y {now['weekly']['d2']:+.2f}")
for p in phases: print(f"  phase {p['key']} {p['name']:9} weekly CL~10y {p['weekly']['d10']:+.2f} CL~2s10s {p['weekly']['s2_10']:+.2f} | legs matched {p['matched']}/{p['scored']} | distance {p['dist']} (last 63s: {p['dist_recent']})")
print(f"  closest phase: {closest['key']} (regime-to-date) / {closest_r['key']} (last 63 sessions) | 10y leg match: {ten_ok} | steepener legs matched: {verdict['steepeners']}/{verdict['steepeners_of']}")
