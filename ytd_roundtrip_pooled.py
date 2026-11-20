"""ytd_roundtrip_pooled.py - the YTD ROUND TRIP pooled across names (Brad 2026-11-20: QQQ 'was up over 20% YTD and now is negative and it is Q4.
What happens forward out 126 days'; 'yes do both' = a Query Machine condition + this pooled read).

One name has a round trip once a decade, so a single-name answer is 2-4 episodes. Pooled across the Range-Close universe (250 large stocks + 75 ETFs,
web/data/rangeclose_universe.json) it is a testable sample. EVENT = per name per year, the FIRST session in the window months (default Oct-Dec) whose
close is at or below LEVEL% YTD (0 = strictly negative) after a close at least PEAK% YTD earlier in the same year (YTD = vs the previous year's last
close; adjusted closes). Forward returns +21 / +63 / +126 sessions, raw and minus SPY over the same sessions. Each event is judged against ITS OWN
name's normal (share of all same-month sessions that finished higher at that horizon). Events bunch in a few years (2000, 2008, 2018, 2022), so the
read is also given ONE OBSERVATION PER YEAR (the year's average excess) - that is the honest sample size.

Survivorship: today's largest names (they survived), flagged. Research only: no size, no desk route, no page (Oct 11 freeze) - CSV + JSON in reports/.
    python ytd_roundtrip_pooled.py [--peak 20] [--level 0] [--months 10,11,12] [--start 1999]
"""
import argparse, json, sys, warnings
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import binomtest, wilcoxon
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent
ap = argparse.ArgumentParser(); ap.add_argument("--peak", type=float, default=20); ap.add_argument("--level", type=float, default=0)
ap.add_argument("--months", default="10,11,12"); ap.add_argument("--start", type=int, default=1999); A = ap.parse_args()
MON = [int(x) for x in A.months.split(",")]; H = [21, 63, 126]

uni = json.loads((BASE / "web/data/rangeclose_universe.json").read_text(encoding="utf-8"))
tks = sorted({(x["t"] if isinstance(x, dict) else x[0] if isinstance(x, list) else x) for k in ("stocks", "etfs") for x in (uni.get(k) or [])} | {"SPY", "QQQ"})
import yfinance as yf
px = yf.download(tks, start=f"{A.start - 1}-01-01", progress=False, auto_adjust=True, group_by="ticker", threads=True)
C = {t: px[t]["Close"].dropna() for t in tks if t in px.columns.get_level_values(0) and len(px[t]["Close"].dropna()) > 300}
spy = C["SPY"]
if A.start - 1 < spy.index[0].year:   # 2026-11-20: SPY starts Jan 1993 - splice the S&P 500 price index in before it (the dividend gap cancels in excess-over-normal)
    g = yf.download("^GSPC", start=f"{A.start - 1}-01-01", progress=False, auto_adjust=True)["Close"].squeeze().dropna()
    g = g[g.index < spy.index[0]]; spy = pd.concat([g * float(spy.iloc[0] / yf.download("^GSPC", start=str(spy.index[0].date()), progress=False, auto_adjust=True)["Close"].squeeze().dropna().iloc[0]), spy])
    print(f"benchmark: ^GSPC spliced before {C['SPY'].index[0].date()} (price index; dividends cancel in the excess-over-normal read)")
print(f"universe {len(tks)} names, {len(C)} with data, {A.start}+ ; event: peak >= +{A.peak:g}% YTD, then <= {A.level:+g}% YTD, months {MON}")

ev = []
for t, s in C.items():
    s = s[~s.index.duplicated()]
    yrs = sorted(set(s.index.year))
    fwd = {h: (s.shift(-h) / s - 1) * 100 for h in H}
    inmon = s.index.month.isin(MON)
    base = {h: float((fwd[h][inmon].dropna() > 0).mean()) for h in H}          # the name's own normal, same months
    sfw = {h: (spy.shift(-h) / spy - 1) * 100 for h in H}
    xbase = {h: (fwd[h] - sfw[h].reindex(s.index))[inmon].dropna() for h in H}   # survivorship check: the name vs SPY on EVERY same-month session
    for y in yrs:
        if y < A.start: continue
        prev = s[s.index.year == y - 1]
        if not len(prev): continue
        y0 = prev.iloc[-1]; cur = s[s.index.year == y]; ytd = (cur / y0 - 1) * 100
        pk = ytd.cummax().shift(1)
        ok = (pk >= A.peak) & ((ytd < 0) if A.level == 0 else (ytd <= A.level)) & cur.index.month.isin(MON)
        if not ok.any(): continue
        d = ok[ok].index[0]
        row = {"sym": t, "date": str(d.date()), "year": y, "ytd_peak": round(float(ytd[:d].iloc[:-1].max()), 1), "ytd_now": round(float(ytd[d]), 1)}
        pre = ytd[ytd.index.month < MON[0]]                                    # QC 2026-11-20: FRESH = still >= the level at the end of the month before the window
        row["fresh"] = bool(pre.iloc[-1] >= (0 if A.level == 0 else A.level) + (1e-9 if A.level == 0 else 1e-9)) if len(pre) else None
        jpos = s.index.get_loc(d); pos = np.arange(len(s)); yr_ = s.index.year
        for h in H:
            f = fwd[h].get(d)
            if f is None or np.isnan(f): row[f"r{h}"] = None; row[f"x{h}"] = None; continue
            i = spy.index.get_indexer([d])[0]
            sr = (spy.iloc[i + h] / spy.iloc[i] - 1) * 100 if i >= 0 and i + h < len(spy) else None
            row[f"r{h}"] = round(float(f), 2); row[f"x{h}"] = round(float(f - sr), 2) if sr is not None else None; row[f"b{h}"] = round(base[h], 3)
            xb = xbase[h]; xb = xb[(xb.index.year >= A.start) & (xb.index.year <= y + 1)]
            row[f"xb{h}"] = round(float((xb > 0).mean()), 3) if len(xb) else None; row[f"xbm{h}"] = round(float(xb.median()), 2) if len(xb) else None
            # QC 2026-11-20: three more normals on ONE window each for both reads - full history / full minus the event year and the next / causal (windows done before the event)
            fa = fwd[h]; xa = fwd[h] - sfw[h].reindex(s.index)
            for k, m in (("F", inmon & (yr_ >= A.start)), ("E", inmon & (yr_ >= A.start) & (yr_ != y) & (yr_ != y + 1)), ("C", inmon & (pos <= jpos - h))):
                fu = fa[m].dropna(); xu = xa[m].dropna()
                row[f"b{k}{h}"] = round(float((fu > 0).mean()), 3) if len(fu) >= 20 else None
                row[f"xb{k}{h}"] = round(float((xu > 0).mean()), 3) if len(xu) >= 20 else None
                row[f"xbm{k}{h}"] = round(float(xu.median()), 2) if len(xu) >= 20 else None
        ev.append(row)

E = pd.DataFrame(ev)
out = {"built": date.today().isoformat(), "peak": A.peak, "level": A.level, "months": MON, "start": A.start, "n_names": len(C), "n_events": len(E), "h": {}}
print(f"events {len(E)} from {E.sym.nunique() if len(E) else 0} names in {E.year.nunique() if len(E) else 0} years")
if len(E):
    print("events per year:", ", ".join(f"{y}: {n}" for y, n in E.year.value_counts().sort_index().items()))
    for h in H:
        e = E.dropna(subset=[f"r{h}"])
        if not len(e): continue
        up = int((e[f"r{h}"] > 0).sum()); n = len(e); bavg = float(e[f"b{h}"].mean())
        p_up = binomtest(up, n, bavg).pvalue
        xs = e[f"x{h}"].dropna()
        # one observation per year (events in one year are one market)
        yr = e.groupby("year").agg(x=(f"x{h}", "mean"), up=(f"r{h}", lambda v: (v > 0).mean()), n=(f"r{h}", "size"))
        p_yr = wilcoxon(yr.x).pvalue if len(yr) >= 6 else None
        post = e[e.year >= 2020]; pre = e[e.year < 2020]
        rec = {"n": n, "up": round(up / n * 100, 1), "normal_up": round(bavg * 100, 1), "p_up_events": round(p_up, 4), "med_raw": round(float(e[f"r{h}"].median()), 2),
               "med_vs_spy": round(float(xs.median()), 2) if len(xs) else None, "share_beat_spy": round(float((xs > 0).mean() * 100), 1) if len(xs) else None,
               "years": int(len(yr)), "years_beat_spy": int((yr.x > 0).sum()), "p_years": round(float(p_yr), 4) if p_yr is not None else None,
               "post2020": {"n": len(post), "up": round(float((post[f"r{h}"] > 0).mean() * 100), 1) if len(post) else None, "med_vs_spy": round(float(post[f"x{h}"].median()), 2) if len(post) else None, "years": int(post.year.nunique())},
               "pre2020": {"n": len(pre), "up": round(float((pre[f"r{h}"] > 0).mean() * 100), 1) if len(pre) else None, "med_vs_spy": round(float(pre[f"x{h}"].median()), 2) if len(pre) else None},
               "by_year": {int(k): {"n": int(v.n), "up": round(float(v.up) * 100), "avg_vs_spy": round(float(v.x), 2)} for k, v in yr.iterrows()}}
        xb = e.dropna(subset=[f"x{h}", f"xb{h}"])
        rec["normal_beat_spy"] = round(float(xb[f"xb{h}"].mean() * 100), 1); rec["normal_med_vs_spy"] = round(float(xb[f"xbm{h}"].median()), 2)
        rec["p_beat_vs_normal"] = round(binomtest(int((xb[f"x{h}"] > 0).sum()), len(xb), float(xb[f"xb{h}"].mean())).pvalue, 4)
        yb = xb.assign(ex=xb[f"x{h}"] - xb[f"xbm{h}"]).groupby("year").ex.mean()
        rec["years_above_normal"] = int((yb > 0).sum()); rec["p_years_vs_normal"] = round(float(wilcoxon(yb).pvalue), 4) if len(yb) >= 6 else None
        rec["post2020_vs_normal"] = round(float((xb[xb.year >= 2020][f"x{h}"] - xb[xb.year >= 2020][f"xbm{h}"]).median()), 2) if (xb.year >= 2020).any() else None
        print(f"        SURVIVORSHIP CHECK: these names beat SPY on {rec['normal_beat_spy']}% of ALL same-month sessions (median {rec['normal_med_vs_spy']:+.1f}%) vs {rec['share_beat_spy']}% after a round trip (p {rec['p_beat_vs_normal']}, events not independent) | "
              f"one per year vs normal: {rec['years_above_normal']}/{len(yb)} years above, p {rec['p_years_vs_normal']} | 2020+ median excess over normal {rec['post2020_vs_normal']}")
        alt = {}
        for k, lbl in (("", "window (start .. year+1)"), ("F", "full history"), ("E", "full history minus event year and year+1"), ("C", "causal (prior completed windows only)")):
            bb = f"b{k}{h}" if k else f"b{h}"; xx = f"xb{k}{h}"; xm = f"xbm{k}{h}"
            u = e.dropna(subset=[bb]); w = e.dropna(subset=[f"x{h}", xx, xm])
            if not len(w): continue
            ex = w[f"x{h}"] - w[xm]; yb2 = w.assign(ex=ex).groupby("year").ex.mean()
            fr = w[w.fresh == True]; frx = fr[f"x{h}"] - fr[xm]; fry = fr.assign(ex=frx).groupby("year").ex.mean()
            alt[k or "W"] = {"label": lbl, "n_up": len(u), "up": round(float((u[f"r{h}"] > 0).mean() * 100), 1), "normal_up": round(float(u[bb].mean() * 100), 1),
                "p_up": round(binomtest(int((u[f"r{h}"] > 0).sum()), len(u), float(u[bb].mean())).pvalue, 4),
                "n": len(w), "beat": round(float((w[f"x{h}"] > 0).mean() * 100), 1), "normal_beat": round(float(w[xx].mean() * 100), 1),
                "p_beat": round(binomtest(int((w[f"x{h}"] > 0).sum()), len(w), float(w[xx].mean())).pvalue, 4), "med_ex": round(float(ex.median()), 2),
                "years_above": int((yb2 > 0).sum()), "years": int(len(yb2)), "p_years": round(float(wilcoxon(yb2).pvalue), 4) if len(yb2) >= 6 else None,
                "post2020_ex": round(float(ex[w.year >= 2020].median()), 2) if (w.year >= 2020).any() else None, "n_post2020": int((w.year >= 2020).sum()),
                "pre1993_n": int((w.year < 1993).sum()),
                "fresh": {"n": len(fr), "beat": round(float((fr[f"x{h}"] > 0).mean() * 100), 1) if len(fr) else None, "normal_beat": round(float(fr[xx].mean() * 100), 1) if len(fr) else None,
                          "med_ex": round(float(frx.median()), 2) if len(fr) else None, "years_above": int((fry > 0).sum()), "years": int(len(fry)),
                          "p_years": round(float(wilcoxon(fry).pvalue), 4) if len(fry) >= 6 else None, "up": round(float((fr[f"r{h}"] > 0).mean() * 100), 1) if len(fr) else None}}
            a_ = alt[k or "W"]; print(f"        NORMAL {lbl}: up {a_['up']} vs {a_['normal_up']} | beat {a_['beat']} vs {a_['normal_beat']} (p {a_['p_beat']}) | med ex {a_['med_ex']:+.2f} | yrs {a_['years_above']}/{a_['years']} p {a_['p_years']} | 2020+ {a_['post2020_ex']} | FRESH n {a_['fresh']['n']} beat {a_['fresh']['beat']} vs {a_['fresh']['normal_beat']} ex {a_['fresh']['med_ex']} yrs {a_['fresh']['years_above']}/{a_['fresh']['years']} p {a_['fresh']['p_years']}")
        rec["normals"] = alt
        out["h"][h] = rec
        print(f"+{h}d: {n} events, {rec['up']}% up vs {rec['normal_up']}% normal (p {p_up:.3f} if events were independent - they are not) | median {rec['med_raw']:+.1f}% raw, "
              f"{rec['med_vs_spy']:+.1f}% vs SPY ({rec['share_beat_spy']}% beat SPY) | ONE PER YEAR: {rec['years_beat_spy']}/{rec['years']} years beat SPY, p {rec['p_years']}")
        print(f"        2020+: n {rec['post2020']['n']} in {rec['post2020']['years']} years, {rec['post2020']['up']}% up, median vs SPY {rec['post2020']['med_vs_spy']} | before 2020: n {rec['pre2020']['n']}, {rec['pre2020']['up']}% up, vs SPY {rec['pre2020']['med_vs_spy']}")
        print("        by year (n / % up / avg vs SPY): " + "; ".join(f"{k} {v['n']}/{v['up']}%/{v['avg_vs_spy']:+.1f}" for k, v in rec["by_year"].items()))
tag = f"peak{A.peak:g}_lvl{A.level:g}_m{''.join(str(m) for m in MON)}" + ("" if A.start == 1999 else f"_s{A.start}")
(BASE / "reports").mkdir(exist_ok=True)
E.to_csv(BASE / f"reports/YTD_RoundTrip_Pooled_{date.today().isoformat()}_{tag}.csv", index=False)
(BASE / f"reports/YTD_RoundTrip_Pooled_{date.today().isoformat()}_{tag}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print("saved reports/YTD_RoundTrip_Pooled_*_" + tag + ".csv/.json  | survivorship: today's largest names")
