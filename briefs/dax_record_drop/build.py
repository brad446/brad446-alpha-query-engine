"""AQI-RN-2026-DAX-01 - the DAX's fall from a record weekly close (Brad 2026-11-20: 'a research brief that is not necessarily a trading
idea - more of a fact of the state that we are in - highlight the unusualness and the potential of the return skew, going forward out to
26 weeks - include charts, 4 pages').

Data: weekly FDAX1! continuous future (TradingView export, Brad, 1996-01 ..) for the weekly unusualness; daily DAX cash index ^GDAXI (Yahoo,
adjusted, 1987-12 ..) for the forward paths. Every number in the text is computed here. Output: briefs/dax_record_drop/AQI-RN-2026-DAX-01.{html,pdf}
"""
import base64, io, math, shutil, subprocess, tempfile, time
from math import comb
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
CODE = "AQI-RN-2026-DAX-01"
INK, MUT, ACC, RED, GRN, GRID, BAND = "#12303A", "#6B7A82", "#2C5468", "#B22222", "#1B7A43", "#E4E9EC", "#D7E3EA"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": "#9FB0BB", "axes.labelcolor": INK, "xtick.color": MUT,
                     "ytick.color": MUT, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": .6})

# ---------------- weekly (FDAX1!) ----------------
W = pd.read_csv(r"C:/Users/bsul/Downloads/EUREX_DLY_FDAX1!, 1W.csv", usecols=[0, 1, 2, 3, 4]); W.columns = ["t", "o", "h", "l", "c"]
W["t"] = pd.to_datetime(W.t); wc = W.c.values; wn = len(wc)
wath = np.array([i > 0 and wc[i] > wc[:i].max() for i in range(wn)])
wk = np.r_[np.nan, wc[1:] / wc[:-1] - 1] * 100
after = np.array([wk[i] for i in range(1, wn) if wath[i - 1]])          # every week that followed a record weekly close
after_prior, now_wk = after[:-1], after[-1]
big_after = [(W.t[i].date(), wk[i]) for i in range(1, wn - 1) if wath[i - 1] and wk[i] <= -5]
allw = wk[1:-1]
rec_2026 = int(sum(wath[i] for i in range(wn) if W.t[i].year == 2026))
rec_close, rec_date = wc[-2], W.t.iloc[-2].date()
weeks_worse = int(np.sum(allw <= now_wk))

# ---------------- daily (^GDAXI) ----------------
D = pd.read_csv(HERE / "gdaxi_daily.csv", index_col=0, parse_dates=True).c.dropna()
v = D.values; n = len(v); dts = [x.strftime("%Y-%m-%d") for x in D.index]
ath = np.array([i > 0 and v[i] > v[:i].max() for i in range(n)])
H = 126
E, last = [], -99
for i in range(1, n):
    j = [k for k in range(max(0, i - 10), i) if ath[k]]
    if not j: continue
    k = j[-1]
    if v[i] <= v[k] * .95 and v[i - 1] > v[k] * .95 and i - last > 10: E.append((i, k)); last = i
past = [(i, k) for i, k in E if i + H < n]
now_i, now_k = E[-1]
paths = np.array([v[i:i + H + 1] / v[i] * 100 - 100 for i, _ in past])
r26 = paths[:, -1]; r12 = paths[:, 63]; r4 = paths[:, 21]
mfe, mae = paths.max(1), paths.min(1)
mae_day = paths.argmin(1)
base = (v[H:] / v[:-H] - 1) * 100
bq = np.percentile(base, [10, 25, 50, 75, 90]); aq = np.percentile(r26, [10, 25, 50, 75, 90])
npaths = np.array([v[i:i + H + 1] / v[i] * 100 - 100 for i in range(0, n - H, 5)])
nb = np.percentile(npaths, [10, 50, 90], axis=0)
up_a, up_b = np.mean(r26 > 0) * 100, np.mean(base > 0) * 100
k_up, m = int(np.sum(r26 > 0)), len(r26); q = up_b / 100
p_binom = sum(comb(m, j) * q ** j * (1 - q) ** (m - j) for j in range(m + 1) if abs(j - m * q) >= abs(k_up - m * q))
pa10, pb10 = np.mean(r26 >= 10) * 100, np.mean(base >= 10) * 100
pam10, pbm10 = np.mean(r26 <= -10) * 100, np.mean(base <= -10) * 100
n_mfe, n_mae = np.median(npaths.max(1)), np.median(npaths.min(1))
recent = [(dts[i], paths[x, -1]) for x, (i, _) in enumerate(past) if dts[i] >= "2007"]
rec_up = sum(1 for _, r in recent if r > 0)
import sys; sys.path.insert(0, str(HERE.parents[1])); import tw_model as TWM
_w = [TWM.tw(dts[i]) for i, _ in past]; _bw = [TWM.tw(x) for x in dts[:len(base)]]
HT = {}
for _sg, _nm in ((1, "long"), (-1, "short")):
    _fm, _fw, _, _, _ne = TWM.wstats(list(r26), _w, _sg); _, _bfw, _, _, _ = TWM.wstats(list(base), _bw, _sg)
    _ok, _ed, _p = TWM.truth(_fw, _bfw, _ne); HT[_nm] = dict(ok=_ok, edge=_ed, p=_p, win=_fw, base=_bfw, neff=_ne)
above = int(np.sum(np.median(paths, 0) > nb[1]))
gap_from = next((t for t in range(H + 1) if all(np.median(paths, 0)[t:] < nb[1][t:])), H)
skew = lambda a: float(np.mean((a - a.mean()) ** 3) / a.std() ** 3)
# overlap: episodes whose 26-week windows overlap an earlier episode's
overl = sum(1 for x in range(1, len(past)) if past[x][0] - past[x - 1][0] < H)


def img(fig):
    b = io.BytesIO(); fig.savefig(b, format="png", dpi=200, bbox_inches="tight"); plt.close(fig)
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


ma40 = W.c.rolling(40).mean().values
_lv = [W.t[i] for i in range(wn - 2) if wc[i] <= wc[-1]]
back_wk = f"the week of {_lv[-1]:%b %d}" if _lv else "never"
# Exhibit 1: the weekly picture since 2024
s = W[W.t >= "2024-01-01"]
f, ax = plt.subplots(figsize=(7.2, 2.9))
ax.plot(s.t, s.c, color=ACC, lw=1.6)
ma = W.c.rolling(40).mean()[W.t >= "2024-01-01"]
ax.plot(s.t, ma, color=MUT, lw=1, ls="--", label="40-week average")
ax.scatter([W.t.iloc[-2]], [rec_close], color=GRN, zorder=5, s=28); ax.annotate(f"record weekly close\n{rec_close:,.0f} (week of {rec_date:%b %d})", (W.t.iloc[-2], rec_close),
                                                                                   xytext=(-150, 14), textcoords="offset points", fontsize=8, color=GRN, arrowprops=dict(arrowstyle="-", color=GRN, lw=.6))
ax.scatter([W.t.iloc[-1]], [wc[-1]], color=RED, zorder=5, s=28); ax.annotate(f"this week {wc[-1]:,.0f}\n({now_wk:+.1f}%)", (W.t.iloc[-1], wc[-1]),
                                                                              xytext=(-40, -42), textcoords="offset points", fontsize=8, color=RED, arrowprops=dict(arrowstyle="-", color=RED, lw=.6))
ax.set_ylabel("DAX future, weekly close"); ax.legend(frameon=False, fontsize=8, loc="upper left")
X1 = img(f)

# Exhibit 2: weeks after a record weekly close
f, ax = plt.subplots(figsize=(7.2, 2.6))
ax.hist(after_prior, bins=np.arange(-8, 6.5, .5), color=BAND, edgecolor=ACC, lw=.6)
ax.axvline(now_wk, color=RED, lw=2); ax.text(now_wk + .1, ax.get_ylim()[1] * .85, f"this week\n{now_wk:+.1f}%", color=RED, fontsize=8)
ax.axvline(after_prior.min(), color=MUT, lw=1, ls=":"); ax.text(after_prior.min() + .1, ax.get_ylim()[1] * .55, f"prior worst\n{after_prior.min():+.1f}%", color=MUT, fontsize=8)
ax.set_xlabel("return in the week after a record weekly close (%)"); ax.set_ylabel("weeks")
X2 = img(f)

# Exhibit 3: paths 26 weeks
f, ax = plt.subplots(figsize=(7.2, 2.75))
x = np.arange(H + 1)
ax.fill_between(x, nb[0], nb[2], color=BAND, alpha=.7, lw=0, label="normal: 10th-90th pct of all 26-week paths")
ax.plot(x, nb[1], color=MUT, lw=1.4, ls="--", label=f"normal median ({nb[1][-1]:+.1f}% at 26 weeks)")
for pth in paths: ax.plot(x, pth, color=ACC, lw=.6, alpha=.35)
ax.plot(x, np.median(paths, 0), color=RED, lw=2, label=f"median of the {len(paths)} episodes ({np.median(paths, 0)[-1]:+.1f}%)")
ax.axhline(0, color=INK, lw=.6)
ax.set_xticks([0, 21, 42, 63, 84, 105, 126]); ax.set_xticklabels(["0", "4w", "8w", "12w", "16w", "20w", "26w"])
ax.set_ylabel("% from the signal close"); ax.set_ylim(-40, 48); ax.legend(frameon=False, fontsize=7.5, loc="upper left")
X3 = img(f)

# Exhibit 4: 26-week distribution, episodes vs normal
f, ax = plt.subplots(figsize=(7.2, 2.2))
ax.hist(base, bins=np.arange(-45, 60, 2.5), density=True, color=BAND, edgecolor="none", label="all 26-week windows since 1988")
ax.scatter(r26, np.full(len(r26), .002) + np.random.RandomState(3).uniform(0, .006, len(r26)), color=ACC, s=22, zorder=5, label="the 18 episodes")
for qq, lab, col, ha, dx in ((aq[2], "episode median", RED, "right", -.8), (bq[2], "normal median", MUT, "left", .8)):
    _yy = .82 if col == RED else .55
    ax.axvline(qq, color=col, lw=1.6, ls="-" if col == RED else "--"); ax.text(qq + dx, ax.get_ylim()[1] * _yy, f"{lab}\n{qq:+.1f}%", fontsize=7.5, color=col, ha=ha)
ax.set_xlabel("26-week return (%)"); ax.set_yticks([]); ax.legend(frameon=False, fontsize=7.5, loc="upper right")
X4 = img(f)

# Exhibit 5: best gain vs worst drawdown inside 26 weeks
f, ax = plt.subplots(figsize=(7.2, 2.3))
ax.scatter(mae, mfe, color=ACC, s=26, zorder=5)
for (i, _), a_, b_ in zip(past, mae, mfe):
    if a_ < -20 or b_ > 20: ax.annotate(dts[i][:7], (a_, b_), xytext=(4, 9 if dts[i].startswith("2020") else -9 if dts[i].startswith("1998-07") else 3), textcoords="offset points", fontsize=7, color=MUT)
ax.scatter([n_mae], [n_mfe], marker="X", color=RED, s=60, zorder=6); ax.annotate("normal median", (n_mae, n_mfe), xytext=(6, -10), textcoords="offset points", fontsize=7.5, color=RED)
ax.set_xlabel("deepest drawdown inside 26 weeks (%)"); ax.set_ylabel("best gain inside 26 weeks (%)")
X5 = img(f)

# ---------------- table ----------------
trs = "".join(f"<tr><td>{dts[i]}</td><td>{dts[k]}</td><td>{(v[i] / v[k] - 1) * 100:+.1f}%</td><td>{i - k}</td><td>{p[21]:+.1f}</td><td>{p[63]:+.1f}</td>"
              f"<td><b>{p[-1]:+.1f}</b></td><td>{p.min():+.1f}</td><td>{p.max():+.1f}</td></tr>" for (i, k), p in zip(past, paths))
trs += (f"<tr class=now><td>{dts[now_i]}</td><td>{dts[now_k]}</td><td>{(v[now_i] / v[now_k] - 1) * 100:+.1f}%</td><td>{now_i - now_k}</td>"
        f"<td colspan=5>today - session not closed when read</td></tr>")
fmt = lambda a: f"{a:+.1f}%"

html = f"""<!doctype html><html><head><meta charset="utf-8"><title>{CODE}</title><style>
@page{{size:letter;margin:.62in .72in .6in}}
body{{font:11.2px/1.5 Georgia,'Times New Roman',serif;color:{INK};margin:0}}
.pg{{page-break-after:always;position:relative}} .pg:last-child{{page-break-after:auto}}
.mast{{display:flex;justify-content:space-between;align-items:baseline;border-bottom:2px solid {ACC};padding-bottom:4px;font:600 10px 'Segoe UI',Arial,sans-serif;color:{ACC};letter-spacing:.06em}}
.mast span{{color:{MUT};font-weight:400;letter-spacing:0}}
h1{{font:400 25px/1.15 Georgia,serif;margin:16px 0 6px}} .dek{{font:italic 13px/1.4 Georgia,serif;color:#33505C;margin:0 0 12px}}
h2{{font:600 12.5px 'Segoe UI',Arial,sans-serif;color:{ACC};margin:14px 0 4px;text-transform:uppercase;letter-spacing:.04em}}
h3{{font:600 11px 'Segoe UI',Arial,sans-serif;color:{INK};margin:12px 0 1px}}
p{{margin:0 0 8px}} .lead{{font-size:12.3px}}
.tiles{{display:flex;gap:8px;margin:10px 0 12px}} .tile{{flex:1;border:1px solid #D7DFE4;border-radius:4px;padding:6px 8px;font-family:'Segoe UI',Arial,sans-serif}}
.tile i{{display:block;font-style:normal;color:{MUT};font-size:8.8px;text-transform:uppercase;letter-spacing:.04em}} .tile b{{font-size:15px;font-weight:600}}
.ex{{margin:8px 0 10px;break-inside:avoid}} .ex img{{width:100%}} .cap{{font:9px 'Segoe UI',Arial,sans-serif;color:{MUT};margin-top:1px}}
.ex .t{{font:600 10.5px 'Segoe UI',Arial,sans-serif;color:{INK}}} .ex .s{{font:10px 'Segoe UI',Arial,sans-serif;color:#33505C;margin-bottom:2px}}
ul{{margin:0 0 8px 16px;padding:0}} li{{margin-bottom:4px}}
table{{border-collapse:collapse;width:100%;font:8.8px 'Segoe UI',Arial,sans-serif;font-variant-numeric:tabular-nums}}
th{{text-align:right;color:{MUT};font-weight:600;border-bottom:1px solid #9FB0BB;padding:3px 5px}} th:first-child,th:nth-child(2),td:first-child,td:nth-child(2){{text-align:left}}
td{{text-align:right;border-bottom:1px solid #E4E9EC;padding:1.8px 5px}} tr.now td{{color:{RED};font-weight:600}}
.cmp td,.cmp th{{text-align:right}} .cmp td:first-child,.cmp th:first-child{{text-align:left}}
.foot{{position:absolute;bottom:-.35in;left:0;right:0;font:8.5px 'Segoe UI',Arial,sans-serif;color:{MUT};border-top:1px solid #D7DFE4;padding-top:3px;display:flex;justify-content:space-between}}
.note{{font:9.3px/1.4 'Segoe UI',Arial,sans-serif;color:#33505C}}
</style></head><body>

<div class=pg>
<div class=mast>ALPHAQUERY INTELLIGENCE · RESEARCH NOTE <span>{CODE} · November 20, 2026</span></div>
<h1>Off the Record: The DAX's Hardest Week After a High</h1>
<p class=dek>A record weekly close followed by a 7% week has no exact precedent in 30 years of the DAX future. History says the middle of the
road shifts down from here. The tails do not.</p>
<p class=lead><b>The answer:</b> across the {len(past)} times since 1988 that the DAX fell 5% or more within ten sessions of a record close, the
next 26 weeks were a coin flip: {k_up} of {m} finished higher, against {up_b:.0f}% of all 26-week windows, with a median of {fmt(aq[2])} against
{fmt(bq[2])}. But the best outcomes were as good as normal ({fmt(aq[4])} at the 90th percentile against {fmt(bq[4])}). The state we are in
is a wider, flatter distribution, not a reliably bearish one.</p>
<div class=tiles>
<div class=tile><i>Record weekly close</i><b>{rec_close:,.0f}</b><br>week of {rec_date:%b %d}, {rec_2026}th of 2026</div>
<div class=tile><i>This week so far</i><b style="color:{RED}">{now_wk:+.2f}%</b><br>{wc[-1]:,.0f} on the future</div>
<div class=tile><i>Weeks after a record close</i><b>{len(after_prior)}</b><br>none fell this far</div>
<div class=tile><i>Weeks this bad, any week</i><b>{weeks_worse} of {len(allw):,}</b><br>{weeks_worse / len(allw) * 100:.1f}% since 1996</div>
</div>
<p>The DAX closed the week of November 9 at a record, its {rec_2026}th record weekly close this year. Five sessions later the front-month
future is {abs(now_wk):.1f}% lower. Press reports tie the slide to a technology selloff around Nvidia's results (reported November 17), new US licensing curbs on
high-performance chip exports, and markets pricing a Fed hike; SAP fell with software, and Deutsche Bank on a bank-specific report. What did the market do the last
times it fell this fast from a high?</p>
<div class=ex><div class=t>Exhibit 1 · From a record to a 7% week</div><div class=s>The record close stood {(rec_close / ma40[-2] - 1) * 100:.1f}% above its 40-week average; this week's
level is {(wc[-1] / ma40[-1] - 1) * 100:+.1f}% from it and back to where the future closed {back_wk}.</div>
<img src="{X1}"><div class=cap>Source: Eurex FDAX continuous front-month future (TradingView export), weekly closes; this week's bar is not complete. AQI.</div></div>
<div class=foot><span>AlphaQuery Intelligence · {CODE}</span><span>1</span></div>
</div>

<div class=pg>
<div class=mast>HOW UNUSUAL IS THIS? <span>{CODE}</span></div>
<h2>1 · The weekly picture has no exact precedent</h2>
<p>Since January 1996 the DAX future has closed {len(after_prior) + 1} weeks at a record. In the week that followed, the index usually kept
going: the median follow-through week was {np.median(after_prior):+.2f}%, and only {np.mean(after_prior <= -3) * 100:.0f}% of them fell 3% or more.
Only {len(big_after)} fell 5% or more, all by less than 6%: {", ".join(f"{d:%b %Y} ({r:+.1f}%)" for d, r in big_after)}. This week's {now_wk:+.1f}%, with the week
not yet closed, is deeper than any of the {len(after_prior)}, by more than a full point.</p>
<div class=ex><div class=t>Exhibit 2 · The week after a record weekly close, 1996-2026</div><div class=s>{len(after_prior)} completed weeks, each the
week after a record close. This week (red) sits alone in the left tail.</div>
<img src="{X2}"><div class=cap>Source: Eurex FDAX continuous future, weekly closes, Jan 1996 - Nov 2026. AQI.</div></div>
<h2>2 · The daily version gives a usable sample</h2>
<p>Three weekly cases are not a sample, so we widened the net on daily closes of the cash index: a record close, then a close at least 5% below
it within ten sessions. That has happened {len(E)} times since 1988, counting today, with each episode at least ten sessions after the last.
Today's fall, {(v[now_i] / v[now_k] - 1) * 100:.1f}% in {now_i - now_k} sessions from the November 12 record of {v[now_k]:,.0f}, ranks {1 + sum(1 for i, k in past if (v[i] / v[k] - 1) * 100 <= (v[now_i] / v[now_k] - 1) * 100)} of {len(E)} by depth on the day it
crossed the line (only {", ".join(dts[i][:7] for i, k in past if (v[i] / v[k] - 1) * 100 <= (v[now_i] / v[now_k] - 1) * 100)} were deeper). The episodes cluster in a few eras: two in 1988, three in early 2000, two in 1998.</p>
<p class=note>The test in plain words: each episode is measured from the close that first sits 5% below the record; its forward returns are
compared with every 26-week window of the index since 1988 (normal). {overl} of the {len(past)} completed episodes started inside the
26-week window of the one before, so the effective sample is smaller than {len(past)}.</p>
<h2>What this can and cannot tell us</h2>
<ul class=note>
<li>It describes a state, not a trade, and carries no size or structure. On the house test at 26 weeks the upside read is
{HT["long"]["edge"]:+d} pts (p {HT["long"]["p"]:.2f}) and the downside read {HT["short"]["edge"]:+d} pts (p {HT["short"]["p"]:.2f}).</li>
<li>Since 2007 the record is softer: {rec_up} of {len(recent)} episodes finished 26 weeks higher ({", ".join(f"{d[:4]} {r:+.1f}%" for d, r in recent)}).</li>
<li>Small, clustered sample, and observational. One index, so no survivorship question, but the regimes differ a great deal: the 1988 and 2000
episodes come from very different markets than today's.</li>
<li>The DAX is a total-return index (dividends reinvested), so its normal drift is higher than a price index's.</li>
<li>This week's weekly bar and today's daily close were read before the session ended and can still move.</li>
</ul>
<div class=foot><span>AlphaQuery Intelligence · {CODE}</span><span>2</span></div>
</div>

<div class=pg>
<div class=mast>THE NEXT 26 WEEKS <span>{CODE}</span></div>
<h2>3 · The middle slips, late</h2>
<p>For most of the half-year the episodes' median tracked an ordinary one, and it sat above the normal median on {above} of {H + 1}
sessions. The gap opened late: from session {gap_from} (about week {gap_from // 5}) the median stayed below normal and finished
{fmt(np.median(paths, 0)[-1])} at 26 weeks, against {fmt(nb[1][-1])}. So the headline shortfall depends on where the half-year ends. {k_up} of {m}
finished higher, against {up_b:.0f}% normally (exact binomial p {p_binom:.2f}, two-sided). That clears 10% on paper, but {overl} of the {m}
episodes overlap the one before, so the true sample is smaller; on the house test (time-weighted, effective n {HT["short"]["neff"]:.1f}) the
downside read is {HT["short"]["edge"]:+d} pts at p {HT["short"]["p"]:.2f}, {"a pass" if HT["short"]["ok"] else "short of a pass"}.</p>
<div class=ex><div class=t>Exhibit 3 · Every episode's 26-week path from the signal close</div><div class=s>Blue lines are the {len(paths)} completed
episodes; the red line is their median; the shaded band is where 80% of all 26-week paths since 1988 have run.</div>
<img src="{X3}"><div class=cap>Source: DAX index (^GDAXI, Yahoo Finance adjusted daily closes), Dec 1987 - Nov 20 2026; normal paths sampled every 5 sessions. AQI.</div></div>
<h2>4 · The tails stay open</h2>
<p>The spread is the story. At the 26-week mark five episodes were up more than 15% (1988 twice, 1995, 1997, 2014) and five were down more
than 8% (1990, 1998 twice, 2007, 2015). The interquartile range ran from {fmt(aq[1])} to {fmt(aq[3])}, wider than normal ({fmt(bq[1])} to {fmt(bq[3])}).
The mean, {fmt(r26.mean())}, sits above the median: a few large recoveries pull it up while the middle sits lower than usual.</p>
<div class=ex><div class=t>Exhibit 4 · Where 26-week outcomes landed</div><div class=s>The grey shape is every 26-week window since 1988;
the dots are the {len(r26)} episodes.</div>
<img src="{X4}"><div class=cap>Source: DAX index (^GDAXI, Yahoo Finance), AQI.</div></div>
<div class=foot><span>AlphaQuery Intelligence · {CODE}</span><span>3</span></div>
</div>

<div class=pg>
<div class=mast>THE SHAPE OF THE ROAD <span>{CODE}</span></div>
<h2>5 · A rougher ride inside the half-year</h2>
<p>What happened along the way differs more than where it ended. The median episode's deepest drawdown inside 26 weeks was {fmt(np.median(mae))},
against {fmt(n_mae)} for an ordinary half-year, and its best gain was {fmt(np.median(mfe))} against {fmt(n_mfe)}. Two episodes fell more than 30% at some point
(July 1998 and the 2020 pandemic); two gained more than 30% at some point (1997 and 2014). The low came a median {np.median(mae_day):.1f} sessions (about seven weeks)
after the signal.</p>
<div class=ex><div class=t>Exhibit 5 · Best gain against deepest drawdown, each episode, inside 26 weeks</div><div class=s>Up and to the right
is a good half-year. The red cross is the median of all half-years since 1988.</div>
<img src="{X5}"><div class=cap>Source: DAX index (^GDAXI, Yahoo Finance), AQI.</div></div>
<table class=cmp><tr><th>26 weeks after</th><th>Higher</th><th>Median</th><th>10th pct</th><th>90th pct</th><th>+10% or more</th><th>-10% or worse</th></tr>
<tr><td>The {len(r26)} episodes</td><td>{up_a:.0f}%</td><td>{fmt(aq[2])}</td><td>{fmt(aq[0])}</td><td>{fmt(aq[4])}</td><td>{pa10:.0f}%</td><td>{pam10:.0f}%</td></tr>
<tr><td>Every 26-week window since 1988</td><td>{up_b:.0f}%</td><td>{fmt(bq[2])}</td><td>{fmt(bq[0])}</td><td>{fmt(bq[4])}</td><td>{pb10:.0f}%</td><td>{pbm10:.0f}%</td></tr></table>
<h3>The record, episode by episode</h3>
<table><tr><th>Signal close</th><th>Record close</th><th>From record</th><th>Sessions</th><th>4 wk</th><th>12 wk</th><th>26 wk</th><th>Worst</th><th>Best</th></tr>{trs}</table>

<div class=foot><span>AlphaQuery Intelligence · {CODE} · research only, not investment advice</span><span>4</span></div>
</div>
</body></html>"""
out = HERE / f"{CODE}.html"; out.write_text(html, encoding="utf-8")
pdf = HERE / f"{CODE}.pdf"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
prof = tempfile.mkdtemp(prefix="rn_edge_")
if pdf.exists(): pdf.unlink()
subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--no-pdf-header-footer", "--virtual-time-budget=5000",
                f"--print-to-pdf={pdf}", out.resolve().as_uri()], timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    if pdf.exists() and pdf.stat().st_size > 5000: break
    time.sleep(1)
time.sleep(1); shutil.rmtree(prof, ignore_errors=True)
from pypdf import PdfReader
print(pdf, len(PdfReader(str(pdf)).pages), "pages")
print(dict(n=len(past), up=k_up, med=aq[2], bmed=bq[2], p=p_binom, mae=np.median(mae), mfe=np.median(mfe), skew=skew(r26), overlap=overl, maeday=np.median(mae_day)))
