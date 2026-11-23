"""vix_brief.py - AQI-ES-2026-VIX-01: the VIX futures curve research briefing (HTML + PDF, headless Edge) from research_vix/vix_studies.json
(vix_studies.py on the CBOE VX panel, pre-registered hypotheses research_vix/prereg_2026-11-23.json). Research only: no size, no desk route.
    python vix_brief.py
"""
import ast, io, json, re, subprocess, sys, tempfile, warnings
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent
CODE = "AQI-ES-2026-VIX-01"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
J = json.loads((BASE / "research_vix/vix_studies.json").read_text(encoding="utf-8"))
PRE = json.loads((BASE / "research_vix/prereg_2026-11-23.json").read_text(encoding="utf-8"))
Cv = pd.read_parquet(BASE / "data/vix_futures/vx_curve.parquet")
N = J["now"]; H = J["h"]
# house CSS from the YTD briefing (one look across AQI-ES notes)
src = (BASE / "ytd_roundtrip_brief.py").read_text(encoding="utf-8")
CSS = re.search(r'CSS = """(.*?)"""', src, re.S).group(1)
INK, MUTE, BLUE, RULE, GOLD, RED, GREEN, PALE = "#1c2730", "#5b6b76", "#2C5468", "#d7dfe4", "#b07a1e", "#9b2c20", "#1f6b41", "#9fb0bb"
plt.rcParams.update({"font.family": ["Segoe UI", "Arial", "sans-serif"], "font.size": 9, "axes.edgecolor": PALE, "axes.labelcolor": MUTE, "xtick.color": MUTE,
                     "ytick.color": MUTE, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#edf1f3", "grid.linewidth": 0.8,
                     "svg.fonttype": "none", "legend.frameon": False, "axes.axisbelow": True})
def svg(fig):
    b = io.StringIO(); fig.savefig(b, format="svg", bbox_inches="tight", pad_inches=0.04); plt.close(fig); s = b.getvalue(); return s[s.index("<svg"):]
def dd(x): return pd.Timestamp(x).strftime("%b %d, %Y").replace(" 0", " ")
def f1(v, s=True): return "-" if v is None else (f"{v:+.1f}" if s else f"{v:.1f}")
asof = dd(N["date"])
import yfinance as _yf
_q = _yf.download(["QQQ", "NVDA"], start="2026-09-01", end=str((pd.Timestamp(N["date"]) + pd.Timedelta(days=1)).date()), progress=False, auto_adjust=True)["Close"]
QQQ_DAY = float((_q["QQQ"].iloc[-1] / _q["QQQ"].iloc[-2] - 1) * 100)
NVDA_SINCE = float((_q["NVDA"].iloc[-1] / _q["NVDA"].loc["2026-10-06"] - 1) * 100)
DEC_OVER_JAN = (N["vx1"] / N["vx2"] - 1) * 100
_sl = Cv.slope.loc["2026-10-01":]; DEEPEST_D = _sl.idxmin(); DEEPEST = float(_sl.min() * 100)
g3_10 = H["H3"]["by_h"]["10"]

# ---------- exhibits ----------
# 1. the curve today vs 21 sessions ago
cn = J["curve_now"]; c21 = J["curve_21"]
fig, ax = plt.subplots(figsize=(7.2, 2.3))
xs = np.arange(len(cn)); ax.plot(xs, [c["settle"] for c in cn], "-o", color=BLUE, lw=2, ms=4, label=f"{asof}")
ax.plot(np.arange(len(c21["pts"])), c21["pts"], "-o", color=PALE, lw=1.4, ms=3, label=dd(c21["date"]))
ax.axhline(N["vix"], color=RED, lw=0.8, ls=(0, (4, 3))); ax.text(len(cn) - 1, N["vix"] + 0.4, f"spot VIX {N['vix']:.1f}", color=RED, fontsize=8, ha="right")
ax.set_xticks(xs, [c["contract"].replace("VX", "") for c in cn], fontsize=7.5); ax.set_ylabel("Settlement, VIX points"); ax.legend(loc="upper right", fontsize=8)
for x, c in zip(xs, cn): ax.annotate(f"{c['settle']:.1f}", (x, c["settle"]), xytext=(0, 5), textcoords="offset points", ha="center", fontsize=7, color=INK)
EX1 = svg(fig)
# 2. VIX / VIX3M since 2006 with the H1a/H1b events
rs = pd.Series(J["ratio_series"]["v"], index=pd.to_datetime(J["ratio_series"]["d"]))
fig, ax = plt.subplots(figsize=(7.2, 2.2))
ax.plot(rs.index, rs.values, color=INK, lw=0.7); ax.axhline(1.10, color=RED, lw=0.8, ls=(0, (4, 3))); ax.axhline(1.0, color=MUTE, lw=0.6)
for hid, col, mk in (("H1a", RED, "v"), ("H1b", GREEN, "^")):
    d = pd.to_datetime(H[hid]["events"]); ax.scatter(d, rs.reindex(d).values, color=col, marker=mk, s=18, zorder=3, label={"H1a": "first cross ≥ 1.10", "H1b": "turn back below 1.00"}[hid])
ax.set_ylabel("VIX / VIX3M"); ax.legend(loc="upper left", fontsize=8, ncol=2); ax.text(rs.index[-1], rs.iloc[-1], f" {rs.iloc[-1]:.2f}", fontsize=8, color=RED, va="center")
EX2 = svg(fig)
# 3. H1 win vs base by horizon
fig, axs = plt.subplots(1, 2, figsize=(7.2, 2.3))
for ax, hid, ttl in zip(axs, ("H1a", "H1b"), ("First cross ≥ 1.10: short VX", "Turn back below 1.00: short VX")):
    hz = ["5", "10", "21"]; w = [H[hid]["by_h"][h]["win"] for h in hz]; b = [H[hid]["by_h"][h]["base"] for h in hz]
    x = np.arange(3); r1 = ax.bar(x - 0.18, w, 0.36, color=BLUE, label="After the signal"); r2 = ax.bar(x + 0.18, b, 0.36, color=PALE, label="Every day")
    for rr, v in list(zip(r1, w)) + list(zip(r2, b)): ax.text(rr.get_x() + rr.get_width() / 2, v + 1, f"{v:.0f}", ha="center", fontsize=7.5, color=INK)
    ax.set_xticks(x, [f"+{h}" for h in hz]); ax.set_ylim(0, 90); ax.set_title(ttl, fontsize=8.8, color=INK, loc="left"); ax.set_xlabel("Sessions held")
axs[0].set_ylabel("Short VX won, %"); axs[0].legend(loc="lower left", fontsize=7.5)
fig.tight_layout(); EX3 = svg(fig)
# 4. slope history with H2 events
fig, ax = plt.subplots(figsize=(7.2, 2.4))
ax.plot(Cv.index, Cv.slope * 100, color=INK, lw=0.6); ax.axhline(8, color=GREEN, lw=0.8, ls=(0, (4, 3))); ax.axhline(0, color=MUTE, lw=0.6)
d2 = pd.to_datetime(H["H2"]["events"]); ax.scatter(d2, (Cv.slope.reindex(d2) * 100).values, color=GREEN, s=10, zorder=3, label="H2/H3 state begins (contango ≥ 8%, VVIX below median)")
ax.set_ylabel("VX2 / VX1 − 1, %"); ax.set_ylim(-35, 35); ax.legend(loc="lower left", fontsize=8); ax.text(Cv.index[-1], Cv.slope.iloc[-1] * 100, f" {Cv.slope.iloc[-1]*100:+.1f}%", fontsize=8, color=RED, va="center")
EX4 = svg(fig)

# ---------- tables ----------
def hrow(hid, h, label):
    g = H[hid]["by_h"][str(h)]; p2 = g.get("post2020") or {}
    v = "<span class='verdict ok'>PASS</span>" if g.get("pass") else "<span class=verdict>FAIL</span>"
    return (f"<tr><td>{label}</td><td class=n>+{h}</td><td class=n>{g['n']}</td><td class=n><b>{g['win']:.1f}</b></td><td class='n m'>{g['base']:.1f}</td><td class=n>{g['edge']:+.1f}</td>"
            f"<td class=n>{g['p']:.3f}</td><td class=n>{f1(g.get('med'))}</td><td class=n>{f1(g.get('worst'))}</td><td class=n>{(str(p2.get('n')) + ' · ' + format(p2.get('win', 0), '.0f') + '%') if p2 else '-'}</td><td>{v}</td></tr>")
TH = "<tr><th>Hypothesis</th><th class=n>Hold</th><th class=n>n</th><th class=n>Won %</th><th class=n>Normal %</th><th class=n>Edge</th><th class=n>p</th><th class=n>Median %</th><th class=n>Worst %</th><th class=n>2020+ n · won</th><th>Test</th></tr>"
T_H1 = TH + "".join(hrow(hid, h, lbl if h == 5 else "") for hid, lbl in (("H1a", "H1a first cross"), ("H1b", "H1b turn")) for h in (5, 10, 21))
T_H2 = TH + "".join(hrow("H2", h, "H2 contango carry" if h == 10 else "") for h in (10, 21))
h3 = {h: H["H3"]["by_h"][str(h)] for h in ("10", "21")}
T_H3 = ("<tr><th>Hold</th><th class=n>n</th><th class=n>Won %</th><th class=n>Normal %</th><th class=n>Edge</th><th class=n>p</th><th class=n>Median pts</th><th class=n>Normal median</th><th class=n>Worst pts</th><th class=n>2020+ n · won · normal</th><th>Test</th></tr>"
        + "".join(f"<tr><td>+{h}</td><td class=n>{g['n']}</td><td class=n><b>{g['win']:.1f}</b></td><td class='n m'>{g['base']:.1f}</td><td class=n>{g['edge']:+.1f}</td><td class=n>{g['p']:.3f}</td>"
                  f"<td class=n>{g['med_pts']:+.2f}</td><td class='n m'>{g['base_med_pts']:+.2f}</td><td class=n>{g['worst_pts']:+.2f}</td>"
                  f"<td class=n>{g['post2020']['n']} · {g['post2020']['win']:.0f}% · {g['post2020']['base']:.0f}%</td><td>{'<span class=\"verdict ok\">PASS</span>' if g['pass'] else '<span class=verdict>FAIL</span>'}</td></tr>" for h, g in h3.items()))
h4 = H["H4"]["by_h"]
T_H4 = ("<tr><th>Outcome</th><th class=n>Hold</th><th class=n>n</th><th class=n>Happened %</th><th class=n>Normal %</th><th class=n>Edge</th><th class=n>p</th><th class=n>Median</th><th>Tradeable?</th></tr>"
        + "".join(f"<tr><td>{lbl if h == '10' else ''}</td><td class=n>+{h}</td><td class=n>{g[k]['n']}</td><td class=n><b>{g[k]['win']:.1f}</b></td><td class='n m'>{g[k]['base']:.1f}</td><td class=n>{g[k]['edge']:+.1f}</td><td class=n>{g[k]['p']:.3f}</td>"
                  f"<td class=n>{g[k]['med']:+.2f}{' vol pts' if k == 'spread_narrows' else '%'}</td><td>{'No: no listed VXN futures' if k == 'spread_narrows' else ('<span class=verdict>FAIL</span>' if not g[k]['pass'] else 'PASS')}</td></tr>"
                  for k, lbl in (("spread_narrows", "VXN − VIX spread narrows"), ("qqq_beats_spy", "QQQ beats SPY")) for h, g in h4.items()))
g5 = H["H5"]["by_h"]["21"]
LV = "".join(f"<tr><td>{'First cross' if x['id'] == 'H1a' else 'Turn'} ({x['id']})</td><td>{dd(x['date'])}</td><td>{x['contract'].replace('VX', 'VX ')}</td><td class=n>{x['entry']:.2f}</td><td class=n>{x['last']:.2f}</td><td class=n>{x['sessions']}</td><td class=n><b>{x['short_vol_pct']:+.0f}%</b></td><td class=n>{-x['pts']*1000:+,.0f}</td></tr>" for x in J["live"])
n_tests = 15; n_pass = sum(1 for hid in ("H1a", "H1b", "H2", "H5") for g in H[hid]["by_h"].values() if g.get("pass")) + sum(1 for g in h3.values() if g["pass"]) + sum(1 for g in h4.values() if g["qqq_beats_spy"]["pass"]) + sum(1 for g in h4.values() if g["spread_narrows"]["pass"])
base10 = H["H1a"]["by_h"]["10"]["base"]; base21 = H["H1a"]["by_h"]["21"]["base"]

def page(body, n):
    return (f"<section class=page><div class=mast><b>ALPHAQUERY INTELLIGENCE</b><span>{CODE} &nbsp;·&nbsp; Event study &nbsp;·&nbsp; {dd(J['built'])}</span></div>{body}"
            f"<div class=foot><span>AQI · AlphaQuery Intelligence · internal research, not investment advice</span><span>{n}</span></div></section>")
P1 = page(f"""
<h1>The VIX Curve Shows the Carry, Not the Timing</h1>
<p class=dek>Short VIX futures win about two holds in three on roll-down alone. No pre-registered curve timing reliably beats that; the one tradeable pass is a thin calendar spread.</p>
<div class=answer>The VIX futures curve does not reliably tell us when to sell volatility or when to buy protection. Of {n_tests} pre-registered tests, the only tradeable pass is a contango calendar spread at 10 sessions, and it passes on frequency, not on size. No curve signal is active today, so there is no trade.</div>
<dl class=scqa>
<dt>Situation</dt><dd>The curve normally slopes up, so a short VX position earns the roll-down. On every day since 2006, a short in the contract we'd hold made money over 10 sessions {base10:.0f}% of the time, and over 21 sessions {base21:.0f}%.</dd>
<dt>Complication</dt><dd>On {asof} the curve inverted hard. Spot VIX was {N['vix']:.1f} against {N['vix3m']:.1f} for the 3-month (ratio {N['ratio']:.2f}, {N['ratio_pctile']:.1f}th percentile since 2006). Dec VX settled at {N['vx1']:.2f}, {DEC_OVER_JAN:.1f}% over Jan, and VVIX was {N['vvix']:.0f}.</dd>
<dt>Question</dt><dd>Does the shape of the curve tell us when to sell volatility, when to own it, or how to trade the spread between months?</dd>
<dt>Answer</dt><dd>Mostly no. The one tradeable pass is a 1:1 calendar in calm contango: short the front-eligible month, long the next. It wins {g3_10['win']:.0f}% of 10-session holds against {g3_10['base']:.0f}% normally (p {g3_10['p']:.3f}), but its median gain equals the normal median, and one tradeable pass in {n_tests} tests is about what chance gives. The other two passes (VXN-VIX narrowing) can't be traded. <span class=verdict>NO TRADE TODAY</span></dd>
</dl>
<div class=tiles>
<div class=tile><i>VIX / VIX3M</i><b>{N['ratio']:.2f}</b><small>{N['ratio_pctile']:.1f}th percentile since 2006</small></div>
<div class=tile><i>Dec / Jan VX</i><b>{N['vx1']:.2f} / {N['vx2']:.2f}</b><small>Dec {DEC_OVER_JAN:.1f}% over Jan</small></div>
<div class=tile><i>This month's fade signals</i><b>{J['live'][0]['short_vol_pct']:+.0f}% / {J['live'][1]['short_vol_pct']:+.0f}%</b><small>Nov 5 cross / Nov 9 turn, short VX</small></div>
<div class=tile><i>Tests passed</i><b>{n_pass} of {n_tests}</b><small>1 tradeable (p {g3_10['p']:.3f}); 2 untradeable</small></div>
</div>
<h3>Why: three findings</h3>
<ul class=pts>
<li><span>1</span><div><b>Curve-timed fades do not beat the unconditional short.</b> After the first close at 1.10 or higher, short VX won {H['H1a']['by_h']['10']['win']:.0f}% of 10-session holds against {H['H1a']['by_h']['10']['base']:.0f}% on every day. After the turn back below 1.00, it won {H['H1b']['by_h']['5']['win']:.0f}% over 5 sessions against {H['H1b']['by_h']['5']['base']:.0f}%. None passes, and this month both signals lost.</div></li>
<li><span>2</span><div><b>Contango carry is the base rate, not a signal.</b> Selling VX in steep contango with calm VVIX wins {H['H2']['by_h']['21']['win']:.0f}% of 21-session holds, about the same as every other day ({H['H2']['by_h']['21']['base']:.0f}%). The calendar version (H3) is the lone tradeable pass, and a thin one.</div></li>
<li><span>3</span><div><b>Hedging when VIX is cheap and the VXN premium both fail to trade.</b> Long VX from a bottom-fifth VIX rose 20% in only {g5['rise20']:.0f}% of cases ({g5['base_rise20']:.0f}% normally). A stretched VXN-over-VIX spread narrows, but there are no listed VXN futures and the QQQ-over-SPY proxy fails.</div></li>
</ul>""", 1)

P2 = page(f"""
<h2>1 · Where the curve stands</h2>
<p>The VIX futures curve settled on {asof} in steep backwardation: the front month above the second, the second above the third, and spot above all of them. A month ago it was flat at the front and upward-sloping beyond. The front pair has been flat or inverted on and off since late October; the deepest inversion this quarter was {dd(DEEPEST_D)} ({DEEPEST:+.1f}%, the H1a day), and it inverted again Nov 16-20. The backdrop is the AI-led reversal (NVDA {NVDA_SINCE:+.0f}% since Oct 6). QQQ fell {abs(QQQ_DAY):.1f}% on Nov 20, and the Nasdaq volatility index (VXN) closed at {N['vxn']:.1f}, {N['vxn']-N['vix']:.1f} points over the VIX.</p>
<div class=ex><div class=t>Exhibit 1 · The VIX futures curve, {asof} against {dd(c21['date'])}</div>
<div class=s>Every listed monthly contract, plotted by rank (front, second, ...). The axis names today's contracts; on {dd(c21['date'])} the front was Nov. Spot VIX (dashed) sits above the whole curve: the market prices today's fear to fade.</div>{EX1}</div>
<div class=src>Source: CBOE CFE daily settlements; spot VIX from Cboe via Yahoo Finance. AQI calculations.</div>
<div class=ex><div class=t>Exhibit 2 · VIX against its 3-month counterpart since 2006, with every pre-registered signal</div>
<div class=s>Readings above 1.0 mean backwardation. The marks show every first cross above 1.10 (H1a) and every turn back below 1.00 (H1b), at most one per 21 sessions.</div>{EX2}</div>
<div class=src>Source: Cboe VIX and VIX3M indexes via Yahoo Finance, Jul 2006 to {asof}. AQI calculations.</div>
<table style="margin-top:6px"><tr><th>Reading, {asof}</th><th class=n>Value</th><th>Context</th></tr>
<tr><td>Front-to-second slope (VX2/VX1 − 1)</td><td class=n>{N['slope']*100:+.1f}%</td><td>{N['slope_pctile']:.1f}th percentile since 2004 (lower = steeper backwardation)</td></tr>
<tr><td>VXN − VIX</td><td class=n>{N['vxn']-N['vix']:+.1f}</td><td>z-score {N['vxn_vix_z']:+.1f} against its past year (H4 fires at +2)</td></tr></table>""", 2)

P3 = page(f"""
<h2>2 · Fading backwardation: no timing edge</h2>
<p>The intuitive trade is to sell volatility when the curve inverts, because backwardation is rare and usually brief. Two pre-registered versions test it: sell on the <b>first cross</b> above 1.10 (H1a), or wait for the <b>turn</b> back below 1.00 (H1b). Each holds one VX contract, the nearest with at least h+3 sessions left, so nothing expires mid-trade.</p>
<div class=ex><div class=t>Exhibit 3 · Share of holds where short VX made money, against every day</div><div class=s>No horizon passes. The first cross trails the every-day rate at all three horizons; the turn trails at 5 sessions and runs a few points ahead at 10 and 21.</div>{EX3}</div>
<div class=src>Source: CBOE VX settlements, Jul 2006 to {asof}; 19 episodes each (18 with a full 10- or 21-session hold). AQI calculations.</div>
<div class=ex><div class=t>Exhibit 4 · The scorecard</div><table>{T_H1}</table></div>
<div class=src>Normal = the same contract rule on every trading day since Jul 2006. p = two-sided binomial against normal. Median and worst are the short's return on the contract.</div>
<div class=ex><div class=t>Exhibit 5 · This month's live signals, marked to {asof}</div>
<table><tr><th>Signal</th><th>Date</th><th>Contract</th><th class=n>Entry</th><th class=n>Last</th><th class=n>Sessions</th><th class=n>Short VX</th><th class=n>$ per contract</th></tr>{LV}</table></div>
<p style="margin-top:8px"><b>Read:</b> after the turn, vol tends to bounce again within a week. The short won only {H['H1b']['by_h']['5']['win']:.0f}% of 5-session holds against {H['H1b']['by_h']['5']['base']:.0f}% normally (p {H['H1b']['by_h']['5']['p']:.3f}). That points to <i>long</i> vol for a few days after the turn, but it is the opposite of the registered direction, so it is a lead for a new pre-registration, not a finding. It comes from the pre-2020 episodes: since 2020 the 5-session short won 3 of 5 against 63% normally. November fits the lead (the turn fired Nov 9 and VIX spiked again eleven days later), but one episode is an anecdote.</p>""", 3)

P4 = page(f"""
<h2>3 · Carry and the calendar spread</h2>
<p>In contango, a VX future rolls down toward spot as it ages. That is the source of the high base rate. H2 asks whether steep contango (front-to-second slope of +8% or more) with calm VVIX makes the short better. H3 asks whether a <b>calendar</b> in the same state works: short the front-eligible contract and long the next one, 1:1, which keeps most of the roll-down while the long leg cushions a spike.</p>
<div class=ex><div class=t>Exhibit 6 · Front-to-second slope since 2004, with each H2/H3 state start</div><div class=s>{len(H['H2']['events'])} episodes since 2008. Today the slope is {N['slope']*100:+.1f}%, deep on the other side.</div>{EX4}</div>
<div class=src>Source: CBOE VX settlements; VVIX via Yahoo Finance (2007+). AQI calculations.</div>
<div class=ex><div class=t>Exhibit 7 · H2: short VX in calm contango</div><table>{T_H2}</table></div>
<div class=ex><div class=t>Exhibit 8 · H3: the 1:1 calendar (short front-eligible, long next), in VX points ($1,000 per point)</div><table>{T_H3}</table></div>
<div class=src>Normal = the same spread on every trading day since 2008. Pre-2020: {h3['10']['pre2020']['n']} cases, won {h3['10']['pre2020']['win']:.0f}% against {h3['10']['pre2020']['base']:.0f}% normally (10 sessions).</div>
<p><b>Read:</b> H2 confirms that carry is the base rate. H3 passes the odds route at 10 sessions: {h3['10']['win']:.0f}% against {h3['10']['base']:.0f}%, p {h3['10']['p']:.3f}, on {h3['10']['n']} episodes, and the rate holds before and after 2020. But its median gain ({h3['10']['med_pts']:+.2f} pts, ${h3['10']['med_pts']*1000:,.0f} per spread) equals the normal median, and the worst case was {h3['10']['worst_pts']:+.2f} pts (−${abs(h3['10']['worst_pts'])*1000:,.0f}). It wins more often for the same typical size, with a fat left tail. With {n_tests} pre-registered tests at p &lt; 0.10, about 1.5 false passes are expected. A Bonferroni bar over {n_tests} tests is p &lt; 0.007, and the Research Referee's LORD++ bar is about 0.0007 (the test has not been run through the Referee). <b>Verdict: shadow-track, do not size.</b></p>""", 4)

P5 = page(f"""
<h2>4 · Cheap protection and the Nasdaq fear premium</h2>
<p><b>H5, the cheap hedge.</b> When VIX sits in the bottom fifth of its past year, protection looks inexpensive. Tested on VX futures (options were not tested): over 21 sessions, long VX made money in {g5['win']:.0f}% of {g5['n']} episodes against {g5['base']:.0f}% normally (p {g5['p']:.2f}). A 20% rise came in {g5['rise20']:.1f}% of episodes against {g5['base_rise20']:.1f}% on all days. Low VIX is cheap for a reason: the roll-down still applies, and spikes are no more likely to start from a calm base over a month. <span class=verdict>FAIL</span></p>
<p><b>H4, VXN over VIX.</b> When Nasdaq volatility trades unusually far above S&amp;P volatility (z-score of 2 or more against its past year), the gap closes. That is close to mechanical, since a z-score that extreme tends to revert, and we know of no actively listed VXN futures to trade it (Cboe delisted them; options not confirmed). The tradeable question is whether the Nasdaq then outperforms.</p>
<div class=ex><div class=t>Exhibit 9 · H4: what follows a stretched VXN-over-VIX spread ({len(H['H4']['events'])} episodes since 2002)</div><table>{T_H4}</table></div>
<div class=src>Source: Cboe VXN and VIX indexes, QQQ and SPY adjusted closes via Yahoo Finance. AQI calculations.</div>
<p><b>Read:</b> the spread narrows {h4['10']['spread_narrows']['win']:.0f}% of the time over 10 sessions, but QQQ beats SPY only {h4['10']['qqq_beats_spy']['win']:.0f}% of the time against {h4['10']['qqq_beats_spy']['base']:.0f}% (p {h4['10']['qqq_beats_spy']['p']:.2f}), and at 21 sessions it lags. The fear premium fades in the volatility indexes without paying off in the equities. Today the z-score is {N['vxn_vix_z']:+.1f}, short of the trigger.</p>
<h3>What the tests have in common</h3>
<p>No short-volatility read beats the base rate by a margin that passes, and every one carries a severe left tail. The two largest gaps (the first cross at 10 sessions, the turn at 5) run against the short, but neither is significant. The carry is real and well known, and it is already in the price. The curve shape does not tell us when the tail arrives.</p>""", 5)

P6 = page(f"""
<h2>5 · What we do with it</h2>
<table><tr><th style="width:24%">Item</th><th>Decision</th></tr>
<tr><td>Today's curve</td><td>No curve signal is active (H1a fired Nov 5, H1b fired Nov 9, both inside their 21-session windows; H2/H3 need contango). No trade from this study.</td></tr>
<tr><td>H3 calendar</td><td>Shadow-track only: log each new state start and its 10-session spread P&amp;L in the idea ledger. Revisit after 10 new episodes (roughly two years at the past rate).</td></tr>
<tr><td>Post-turn bounce (H1b, reversed)</td><td>Pre-register as a NEW hypothesis (long VX for 5 sessions after the turn) and test it on data after today. It was found by looking, so it cannot pass on the history that suggested it.</td></tr>
<tr><td>Hedging the book</td><td>Use VX call spreads or SPX/QQQ put spreads for protection when the book needs it; this study gives no timing edge for when to buy them.</td></tr>
<tr><td>Desk plumbing (step 3)</td><td>Not started (your call). Needed only if a curve trade earns desk status: CFE contracts in the IBKR map, the futures margin ladder for VX, a time exit before the Wednesday settlement auction, and calendar combos.</td></tr></table>
<h3>Tripwires</h3>
<table><tr><th style="width:30%">Event</th><th style="width:34%">What it means</th><th>What we do</th></tr>
<tr><td>Curve back in contango with slope ≥ +8% and VVIX below its median</td><td>An H3 state starts.</td><td>Log it to the shadow ledger; no size.</td></tr>
<tr><td>VIX/VIX3M turns below 1.00 again after Dec 10 (21 sessions after the Nov 9 event)</td><td>A new H1b event.</td><td>First live observation for the long-vol bounce pre-registration.</td></tr>
<tr><td>VXN − VIX z-score ≥ 2</td><td>An H4 event.</td><td>Display only. The tradeable leg failed.</td></tr></table>
<h3>Method and data notes</h3>
<p style="font-size:8.6pt;line-height:1.45">Data: CBOE CFE daily settlements for every monthly VX contract (Mar 2004 to {asof}; 275 contracts; the archive to 2014 and the current files from May 2013, merged; quotes before Mar 26 2007 divided by 10 from the old 10x scale; placeholder prints below 5 removed). Spot indexes (VIX, VIX3M, VVIX, VXN) and QQQ/SPY from Yahoo Finance, cut to the last settlement date. Six hypotheses were written and hashed before any result (research_vix/prereg_2026-11-23.json, SHA {J['sha'][:12]}…; H1a overlaps an ETF check seen on Nov 22 and is marked seen). Position = one contract held for h sessions: the nearest with at least h+3 sessions before final settlement. Normal = that rule on every trading day of the hypothesis's window. Episodes = first signal day after the gap stated, measured from the last signal day. Deviations from the registration: H2/H3 start in 2008, not 2007 (VVIX needs a year for its 252-session median); H4 was graded on the odds route only. Months not listed in the data (2004-12, 2005-04, 2005-07, 2005-09) are treated as absent. House test: at least 10 episodes, at least +5 pts over normal, two-sided binomial p &lt; 0.10, or the payoff route (median against 2,000 random same-size samples, p &lt; 0.10). Overlapping holds within the base are not independent, which makes the binomial p optimistic. Futures returns are on settlement prices, before commissions and slippage. Scripts: vix_curve.py, vix_studies.py, vix_brief.py.</p>""", 6)

html = f"<!doctype html><html lang=en><head><meta charset=utf-8><title>The VIX Curve</title><style>{CSS}</style></head><body>{P1}{P2}{P3}{P4}{P5}{P6}</body></html>"
out_h = BASE / f"reports/{CODE}_VIX_Curve.html"; out_p = out_h.with_suffix(".pdf")
out_h.write_text(html, encoding="utf-8")
with tempfile.TemporaryDirectory() as prof:
    subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={prof}", "--no-pdf-header-footer", "--virtual-time-budget=4000",
                    f"--print-to-pdf={out_p}", out_h.resolve().as_uri()], check=True, capture_output=True, timeout=120)
print("saved", out_h, out_p, "tests passed", n_pass)
