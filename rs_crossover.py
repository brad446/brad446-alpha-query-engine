"""rs_crossover.py - RELATIVE-STRENGTH CROSSOVER study (Brad 2026-11-27: momentum crossovers through a key RS area on the Compass ETFs, plus the
top-50 US names against XLG). Runs the PRE-REGISTERED spec research_rs/prereg_2026-11-28.json (SHA in the .sha256; committed before results).
Research only: no size, no desk route. Output research_rs/rs_crossover.json (+ today's live signals).
    python rs_crossover.py
"""
import bisect, hashlib, json, sys, tempfile, warnings
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
from scipy.stats import binomtest
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
yf.set_tz_cache_location(tempfile.mkdtemp())          # the shared yfinance sqlite cache has been seen malformed when jobs overlap
BASE = Path(__file__).resolve().parent; W = BASE / "web/data"; R = BASE / "research_rs"
PRE = R / "prereg_2026-11-28.json"
sha = hashlib.sha256(PRE.read_bytes()).hexdigest()
assert sha == (R / "prereg_2026-11-28.sha256").read_text().split()[0], "pre-registration changed after it was registered"
HZ = (5, 10, 21, 63); SIGS = ("A_up", "A_down", "B_up", "B_down"); WINS = (("since 2021", pd.Timestamp("2021-01-01")), ("full history", None))
rng = np.random.default_rng(20261128)

def wilder(x, n=21):
    s = pd.Series(x); d = s.diff(); up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + up / dn)).values

def causal_pct(v, minn=504):
    hist, out = [], np.full(len(v), np.nan)
    for i, x in enumerate(v):
        if np.isnan(x): continue
        k = bisect.bisect_right(hist, x); hist.insert(k, x)
        if len(hist) >= minn: out[i] = k / len(hist) * 100
    return out

# ---------- universes ----------
idx = json.loads((W / "peer_rsi" / "_index.json").read_text(encoding="utf-8"))
uni = json.loads((W / "earnings_universe.json").read_text(encoding="utf-8"))["stocks"]
top50 = [s["t"] for s in sorted([s for s in uni if s.get("country") == "United States"], key=lambda s: -s["cap"])[:50]]
tick = sorted(set(idx) | {"SPY", "RSP", "XLG"} | set(t.replace(".", "-") for t in top50))
px = yf.download(tick, start="2005-01-01", auto_adjust=True, progress=False, threads=True)["Close"]; px.index = pd.to_datetime(px.index).tz_localize(None)
print(f"prices: {px.shape[1]} tickers, {px.index[0].date()} .. {px.index[-1].date()}")

INST = []   # dicts: u, t, proxy, d, rsi, pct, rel
for t, meta in idx.items():
    if t not in px or px[t].dropna().empty: continue
    P = json.loads((W / "peer_rsi" / f"{t}.json").read_text(encoding="utf-8")); d = pd.to_datetime(P["d"])
    proxy = "SPY" if meta["basket"].startswith("cap") else "RSP"
    rel = (px[t] / px[proxy]).reindex(d).ffill().values; rsi = np.array(P["r21"], dtype=float)
    INST.append({"u": "U1_compass", "t": t, "proxy": proxy, "d": d, "rsi": rsi, "pct": causal_pct(rsi), "rel": rel})
for t0 in top50:
    t = t0.replace(".", "-")
    if t not in px: continue
    s = (px[t] / px["XLG"]).dropna()
    if len(s) < 600: continue
    rsi = wilder(s.values); INST.append({"u": "U2_top50", "t": t, "proxy": "XLG", "d": s.index, "rsi": rsi, "pct": causal_pct(rsi), "rel": s.values})
print(f"instruments: U1 {sum(i['u']=='U1_compass' for i in INST)}, U2 {sum(i['u']=='U2_top50' for i in INST)}")

def sig_mask(I, sig):
    r, p = I["rsi"], I["pct"]; N = len(r); m = np.zeros(N, bool)
    for i in range(11, N):
        if np.isnan(r[i]) or np.isnan(r[i - 1]): continue
        win = r[i - 10:i]; pw = p[i - 10:i]
        if sig == "A_up": m[i] = r[i] > 50 and r[i - 1] <= 50 and np.nanmin(win) < 40
        elif sig == "A_down": m[i] = r[i] < 50 and r[i - 1] >= 50 and np.nanmax(win) > 60
        elif sig == "B_up": m[i] = (not np.all(np.isnan(pw))) and np.nanmin(pw) <= 5 and r[i] > 40 and r[i - 1] <= 40
        elif sig == "B_down": m[i] = (not np.all(np.isnan(pw))) and np.nanmax(pw) >= 95 and r[i] < 60 and r[i - 1] >= 60
    return m
for I in INST:
    I["m"] = {s: sig_mask(I, s) for s in SIGS}
    I["wk"] = I["d"].to_period("W").astype(str).values

def fwd(I, h):
    rel = I["rel"]; out = np.full(len(rel), np.nan); ok = (rel[:-h] > 0) & (rel[h:] > 0); out[:-h][ok] = rel[h:][ok] / rel[:-h][ok] - 1; return out

cells, EV = [], {}
for u in ("U1_compass", "U2_top50"):
    G = [I for I in INST if I["u"] == u]
    for sig in SIGS:
        sgn = 1 if sig.endswith("up") else -1
        for wn, start in WINS:
            for h in HZ:
                wk, nb, bf, evs, placebo_pool = {}, 0, 0, [], []
                for I in G:
                    f = fwd(I, h); valid = ~np.isnan(f)
                    if start is not None: valid &= (I["d"] >= start)
                    if sig.startswith("B"): valid &= ~np.isnan(I["pct"])
                    nb += int(valid.sum()); bf += int((sgn * f[valid] > 0).sum())
                    last, k = -10 ** 9, 0
                    for i in np.where(I["m"][sig] & valid)[0]:
                        if i - last > h: wk.setdefault(I["wk"][i], []).append(f[i]); evs.append((I["t"], str(I["d"][i].date()), float(f[i]))); last = i; k += 1
                    placebo_pool.append((np.where(valid)[0], f, I["wk"], k))
                if not wk or not nb: continue
                wv = np.array([np.mean(v) for v in wk.values()]); hits = int((sgn * wv > 0).sum()); b = bf / nb
                p = binomtest(hits, len(wv), b, alternative="greater").pvalue
                # placebo: same count of random dates per instrument
                ph = []
                for _ in range(200):
                    vals, wks = [], []
                    for vi, f, wkarr, k in placebo_pool:
                        if k == 0 or len(vi) == 0: continue
                        j = rng.choice(vi, size=min(k, len(vi)), replace=False); vals.append(f[j]); wks.append(wkarr[j])
                    if not vals: continue
                    vals = np.concatenate(vals); wks = np.concatenate(wks); uw, inv = np.unique(wks, return_inverse=True)
                    wm = np.bincount(inv, weights=vals) / np.bincount(inv); ph.append((sgn * wm > 0).mean() * 100)
                c = {"u": u, "sig": sig, "win": wn, "h": h, "events": len(evs), "weeks": len(wv), "hit": round(hits / len(wv) * 100, 1), "base": round(b * 100, 1),
                     "edge": round(hits / len(wv) * 100 - b * 100, 1), "p": float(p), "med": round(float(np.median(sgn * wv)) * 100, 2),
                     "placebo_mean": round(float(np.mean(ph)), 1) if ph else None, "placebo_95": round(float(np.percentile(ph, 95)), 1) if ph else None}
                cells.append(c); EV[(u, sig, wn, h)] = evs
# BH across all cells
order = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); M = len(cells); qmin = 1.0
for r, i in enumerate(order, 1): cells[i]["q_raw"] = cells[i]["p"] * M / r
for i in reversed(order): qmin = min(qmin, cells[i]["q_raw"]); cells[i]["q"] = round(min(1.0, qmin), 3)
for c in cells: c["bar"] = c["edge"] >= 5 and c["p"] < 0.10; c["bh"] = c["bar"] and c["q"] <= 0.20; c["beats_placebo"] = c["placebo_95"] is not None and c["hit"] > c["placebo_95"]
FAM = {}
for c in cells: FAM.setdefault((c["u"], c["sig"], c["win"]), []).append(c)
fams = []
for (u, sig, wn), cc in FAM.items():
    mean = float(np.mean([x["edge"] for x in cc])); ok = mean >= 3 and any(x["bar"] for x in cc)
    fams.append({"u": u, "sig": sig, "win": wn, "mean_edge": round(mean, 1), "counts": ok, "bh": any(x["bh"] for x in cc), "bars": sum(x["bar"] for x in cc)})
verd = {}
for u in ("U1_compass", "U2_top50"):
    for sig in SIGS:
        f = {x["win"]: x for x in fams if x["u"] == u and x["sig"] == sig}
        s21, full = f.get("since 2021"), f.get("full history")
        if s21 and full and (s21["counts"] or full["counts"]) and (s21["bh"] or full["bh"]) and s21["mean_edge"] > 0 and full["mean_edge"] > 0: v = "PASS"
        elif s21 and full and (s21["counts"] or full["counts"]): v = "LEAD"
        else: v = "FAIL"
        verd[f"{u}|{sig}"] = v
# today's live signals (last 3 sessions)
live = []
for I in INST:
    n = len(I["d"])
    for sig in SIGS:
        hit = np.where(I["m"][sig][max(0, n - 3):])[0]
        if len(hit): live.append({"u": I["u"], "t": I["t"], "proxy": I["proxy"], "sig": sig, "date": str(I["d"][n - 3 + hit[-1]].date()), "rsi": round(float(I["rsi"][-1]), 1),
                                  "pct": None if np.isnan(I["pct"][-1]) else round(float(I["pct"][-1]))})
out = {"sha": sha, "built": str(pd.Timestamp.today().date()), "asof": str(max(I["d"][-1] for I in INST).date()), "n_cells": M,
       "n_bar": sum(c["bar"] for c in cells), "n_bh": sum(c["bh"] for c in cells), "cells": cells, "families": fams, "verdicts": verd, "live": live,
       "top50": top50, "u1": [I["t"] for I in INST if I["u"] == "U1_compass"]}
(R / "rs_crossover.json").write_text(json.dumps(out, default=str), encoding="utf-8")
print(f"cells {M}: {out['n_bar']} pass the house bar, {out['n_bh']} survive BH q<=0.20 (chance alone ~{round(M * .10)} at p<0.10)")
for c in sorted(cells, key=lambda c: c["p"])[:14]:
    print(f"  {c['u']:<11} {c['sig']:<6} {c['win']:<12} +{c['h']:<2} weeks {c['weeks']:>4} hit {c['hit']:>5} base {c['base']:>5} edge {c['edge']:>+5} p {c['p']:.4f} q {c['q']:.2f} placebo {c['placebo_mean']}/{c['placebo_95']} med {c['med']:+.2f}")
for k, v in verd.items(): print("verdict", k, v)
print("families:", [(f["u"][:2], f["sig"], f["win"][:5], f["mean_edge"], f["counts"]) for f in fams])
print("live:", len(live), [(x["t"], x["sig"], x["date"]) for x in live][:30])
