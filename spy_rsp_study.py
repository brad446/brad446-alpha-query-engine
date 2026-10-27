"""
SPY/RSP Breadth Anomaly — The Time-Horizon Pivot
================================================
The SPY/RSP ratio = cap-weighted S&P 500 (SPY) vs equal-weighted S&P 500 (RSP):
a real-time gauge of market concentration. A rising ratio = mega-cap dominance;
a falling ratio = broadening (equal-weight winning).

Signal: a weekly drop in the ratio of >= 2% — a top-~0.4% breadth shock.
Finding (the "Elastic Snap"): a SHORT-TERM snapback (cap-weight resilience, peak
near week 12) gives way to a STRUCTURAL INVERSION over 52 weeks — a 0% one-year
win rate for cap-weight, i.e. a mechanical rotation into equal-weight.

Replicated from a NotebookLM research deck (SPY_RSP_Ratio_Anomaly); the 2020
"Twin" event reproduces the deck to the decimal. Raw (unadjusted) price ratio,
weekly (Fri), 2003-present.
Outputs: web/spy_rsp.html
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import plotly.graph_objects as go
import plotly.io as pio

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_nav_html, _to_aq_theme,
                              _aq_chrome_header, _aq_chrome_footer,
                              _fmt_stamp, _fmt_date,
                              _live_spaghetti, _live_spaghetti_fig)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)
ACCENT = "#0E7490"   # deep cyan

# ── 1. Data — weekly raw-price ratio ─────────────────────────────────────────
print("Fetching SPY and RSP (2003-present)...")
# raw close (not adjusted): traders watch the actual price ratio, and it matches
# the source deck. We still top-up with a recent window for the latest bar.
def _close(df):
    c = df["Close"]; return c
long_ = _close(yf.download(["SPY", "RSP"], start="2003-01-01", progress=False, auto_adjust=False))
rec   = _close(yf.download(["SPY", "RSP"], period="3mo", progress=False, auto_adjust=False))
px = long_.combine_first(rec).dropna()
wk = px.resample("W-FRI").last().dropna()
ratio = wk["SPY"] / wk["RSP"]
wret  = ratio.pct_change()
vals  = ratio.values
n     = len(vals)
print(f"Weeks: {n}  ({wk.index[0].date()} -> {wk.index[-1].date()})")

# ── 2. Trigger cohort ────────────────────────────────────────────────────────
THR = -0.02
entries = [ratio.index.get_loc(d) for d in wret[wret <= THR].index]
twin_i  = ratio.index.get_loc(wret[wret <= -0.03].index[-1])   # the 2020 Twin
live_i  = entries[-1]
cur_ret = float(wret.iloc[-1])
cur_pctl = float((wret.dropna() <= cur_ret).mean()*100)
print(f"Cohort (<= {THR:.0%}): {len(entries)} events | live: {ratio.index[live_i].date()} {cur_ret:+.2%}")

def fwd(i, h): return vals[i+h]/vals[i]-1 if i+h < n else None

# ── 3. Velocity curve + win-rate by horizon ──────────────────────────────────
GRID = [1,2,3,4,6,8,10,12,14,16,20,24,26,32,39,46,52]
def cohort_stat(h):
    fr = np.array([fwd(i,h) for i in entries if fwd(i,h) is not None])
    return dict(n=len(fr), med=float(np.median(fr)), mean=float(fr.mean()),
                win=float((fr>0).mean()), p25=float(np.percentile(fr,25)),
                p75=float(np.percentile(fr,75)))
cstat = {h: cohort_stat(h) for h in GRID}
twin_path = {h: fwd(twin_i,h) for h in GRID}
base = {h: float(np.median(vals[h:]/vals[:-h]-1)) for h in GRID}

def pct(v,d=1): return f"{v*100:+.{d}f}%" if v is not None else "—"

w12, w26, w52 = cstat[12], cstat[26], cstat[52]
# pivot week = first horizon where win rate drops below 50%
pivot = next((h for h in GRID if h>=12 and cstat[h]["win"] < 0.5), 26)
print(f"12W med {pct(w12['med'])}/{w12['win']:.0%} | 52W med {pct(w52['med'])}/{w52['win']:.0%} | pivot ~{pivot}W")

# ── 4. Figures ───────────────────────────────────────────────────────────────
def fig_velocity():
    xs = GRID
    med  = [cstat[h]["med"]*100 for h in xs]
    p25  = [cstat[h]["p25"]*100 for h in xs]
    p75  = [cstat[h]["p75"]*100 for h in xs]
    twin = [twin_path[h]*100 if twin_path[h] is not None else None for h in xs]
    fig = go.Figure()
    fig.add_vrect(x0=0, x1=16, fillcolor="rgba(0,135,90,0.07)", line_width=0,
        annotation_text="Snapback phase", annotation_position="bottom left",
        annotation_font=dict(size=11, color="#1E7B3F"))
    fig.add_vrect(x0=pivot, x1=52, fillcolor="rgba(192,57,43,0.07)", line_width=0,
        annotation_text="Mean-reversion / inversion", annotation_position="top right",
        annotation_font=dict(size=11, color="#B82020"))
    fig.add_trace(go.Scatter(x=xs+xs[::-1], y=p75+p25[::-1], fill="toself",
        fillcolor="rgba(14,116,144,0.10)", line=dict(width=0), name="Cohort 25th–75th pct",
        hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=xs, y=med, line=dict(color=ACCENT, width=3),
        name=f"Cohort median (n≈{len(entries)})", mode="lines+markers"))
    fig.add_trace(go.Scatter(x=xs, y=twin, line=dict(color="#B8860B", width=2, dash="dash"),
        name="2020 'Twin' (precise precedent)"))
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.9)
    fig.update_layout(title="The Return Velocity Curve — SPY/RSP forward return by horizon",
        height=460, xaxis=dict(title="Weeks forward", range=[0,53]),
        yaxis=dict(title="Median forward ratio return (%)", ticksuffix="%"),
        legend=dict(orientation="h", y=1.07, x=0), hovermode="x unified",
        margin=dict(l=60,r=20,t=60,b=44))
    return _to_aq_theme(fig)

def fig_pivot():
    xs = [1,2,4,8,12,16,20,26,39,52]
    win = [cstat[h]["win"]*100 for h in xs]
    cols = ["#00875A" if w>=50 else ("#C0392B" if w<35 else "#C9A24B") for w in win]
    fig = go.Figure(go.Bar(x=[f"{h}W" for h in xs], y=win, marker_color=cols,
        text=[f"{w:.0f}%" for w in win], textposition="outside"))
    fig.add_hline(y=50, line_color="#888", line_width=1, line_dash="dot",
        annotation_text="coin toss", annotation_position="right")
    fig.update_layout(title="The Horizon Pivot — cap-weight win rate decays to 0% at one year",
        height=400, yaxis=dict(title="% of events SPY/RSP higher", ticksuffix="%", range=[0,108]),
        margin=dict(l=55,r=20,t=55,b=40))
    return _to_aq_theme(fig)

# live spaghetti (52-week arc; long SPY / short RSP during the snapback)
_spag = _live_spaghetti(vals, n, entries, live_i, 52, bullish=True)
live_date_str = ratio.index[live_i].strftime("%b %d, %Y")
fig_spag = _live_spaghetti_fig(_spag,
    f"Live Signal vs {_spag['n']} Historical Breadth Shocks — SPY/RSP ratio from each trigger",
    "SPY/RSP ratio return from trigger (%)", f"LIVE — {live_date_str} shock",
    live_color=ACCENT, xlabel="Weeks since trigger", unit="Wk")

print("Building charts...")
config = dict(displayModeBar=False, responsive=True)
divs = {k: pio.to_html(f, full_html=False, include_plotlyjs=False, config=config)
        for k,f in dict(vel=fig_velocity(), pivot=fig_pivot(), spag=fig_spag).items()}

# ── 5. Per-event cohort table ────────────────────────────────────────────────
def cell(v):
    if v is None: return "<td style='text-align:right;color:#6B778C'>—</td>"
    c = "#00875A" if v>0 else "#C0392B"
    return f"<td style='text-align:right;color:{c};font-weight:600'>{v*100:+.2f}%</td>"
ev_rows = ""
for i in entries[::-1]:
    d = ratio.index[i].date().isoformat()
    is_twin = (i == twin_i)
    is_live = (i == live_i)
    tag = " ⭐ Twin" if is_twin else (" ● live" if is_live else "")
    style = "background:#FFF3CD;" if (is_twin or is_live) else ""
    ev_rows += (f"<tr style='{style}'><td><b>{d}</b>{tag}</td>"
        f"<td style='text-align:right;color:#C0392B;font-weight:700'>{wret.iloc[i]*100:+.2f}%</td>"
        f"{cell(fwd(i,1))}{cell(fwd(i,4))}{cell(fwd(i,12))}{cell(fwd(i,26))}{cell(fwd(i,52))}</tr>")

# ── 6. Header / stats ────────────────────────────────────────────────────────
nav_html = _build_nav_html("RESEARCH", "SPY/RSP")
updated = _fmt_stamp(); asof = _fmt_date(wk.index[-1])
chrome_hdr = _aq_chrome_header("SPY / RSP Breadth Anomaly — The Time-Horizon Pivot",
    f"Cap-weight vs equal-weight S&amp;P 500 · weekly drop ≥2% = a top-{100-cur_pctl:.1f}-pct breadth shock · "
    f"{len(entries)} events since 2003 · Live: {live_date_str} ({cur_ret:+.1%}) · Data through {asof} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Replicated from a NotebookLM research deck · raw SPY/RSP price ratio, "
    "weekly · yfinance · Small clustered sample — directional, not a backtest · Not investment advice")

def card(l,v,s,c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Trigger Percentile", f"{100-cur_pctl:.1f}%", "of all weekly ratio moves", "cyan"),
    card("Breadth Shocks", str(len(entries)), "weekly drops ≥2% since 2003", "cyan"),
    card("12-Week Snapback", pct(w12['med']), f"{w12['win']:.0%} win · Twin {pct(twin_path[12])}", "pos"),
    card("52-Week Win Rate", f"{w52['win']:.0%}", "cap-weight one year out", "neg"),
    card("52-Week Median", pct(w52['med']), "structural inversion to equal-weight", "neg"),
    card("Live Signal", live_date_str.replace(", 2026",""), f"{cur_ret:+.1%} · Week {_spag['live_day']}", "cyan"),
])

# ── 7. Strategy commentary ───────────────────────────────────────────────────
commentary = f"""
<div class="qc-block"><div class="qc-title">The Signal — A Breadth Shock in the Concentration Gauge</div>
<p>The SPY/RSP ratio prices the cap-weighted S&amp;P 500 against its equal-weighted twin — the cleanest
real-time read on <b>market concentration</b>. A rising ratio means a handful of mega-caps are
carrying the index; a falling ratio means breadth is broadening and the average stock is winning.
A <b>weekly drop of 2% or more is rare and violent</b> — it has happened just <b>{len(entries)} times
since 2003</b>, and the live {live_date_str} print sits in the top <b>{100-cur_pctl:.1f}%</b> of all
weekly moves. Only the June-2020 "Twin" (−4.31%) was more extreme.</p></div>

<div class="qc-block"><div class="qc-title">The "Elastic Snap" — Two Horizons, Opposite Trades</div>
<p>The forward path splits cleanly in two. <b>Short term, the ratio snaps back</b>: cap-weight tends to
reassert as dip-buyers defend the mega-caps, with the cohort median peaking near <b>week 12 at
{pct(w12['med'])}</b> ({w12['win']:.0%} win rate) — and the 2020 Twin printed a dramatic
<b>{pct(twin_path[12])}</b>. <b>Long term, the snap inverts</b>: by one year the ratio has rolled over
to a median of <b>{pct(w52['med'])}</b> with a <b>{w52['win']:.0%} win rate</b> — i.e. in
<i>every</i> completed case, cap-weight was <b>lower</b> 52 weeks later. The shock is not a clearing
event; it is the leading edge of a multi-quarter un-winding of concentration into equal-weight.</p></div>

<div class="qc-block"><div class="qc-title">The Horizon Pivot</div>
<p>The win rate decays monotonically — a coin toss (~50%) through the first few months, then falling
off a cliff: by week {pivot} it is below 50%, and by week 52 it is <b>zero</b>. That crossover, around
<b>weeks {pivot}–39</b>, is the pivot from "tactical long cap-weight" to "strategic rotate to
equal-weight." The tail risk on the wrong side is severe: the worst 52-week outcomes ran to
<b>−9% to −12%</b> (the 2008 and 2020 concentration peaks).</p></div>

<div class="qc-block"><div class="qc-title">Strategy 1 — Tactical (1–12 weeks): Stay Long Cap-Weight</div>
<ul class="qc-list">
<li><b>Expression:</b> long SPY / short RSP (or simply hold SPY over RSP) into the snapback window.</li>
<li><b>Edge:</b> cohort median {pct(w12['med'])} by week 12 ({w12['win']:.0%} win); the Twin delivered
{pct(twin_path[12])}. Asymmetric — the dip-buy of mega-cap resilience.</li>
<li><b>Discipline:</b> this is a <b>defined-window</b> trade. Exit by weeks 12–16. The edge is gone —
and then reverses — past the pivot. Do not let a tactical long become a structural one.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">Strategy 2 — Strategic (52 weeks): Rotate Into Equal-Weight</div>
<ul class="qc-list">
<li><b>Expression:</b> for allocators, use the 12-week snapback as a <b>liquidity window to rebalance</b>
out of cap-weight (SPY/QQQ concentration) and into equal-weight (RSP) and the broadening cohort.</li>
<li><b>Why:</b> a <b>{w52['win']:.0%} one-year win rate</b> for cap-weight is as close to a mechanical
signal as markets offer — every prior breadth shock of this size preceded a year of equal-weight
outperformance. Median {pct(w52['med'])}, tails to −12%.</li>
<li><b>Pairs trade:</b> long RSP / short SPY held through the inversion expresses the structural view
at low net-market risk.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">Mechanism &amp; Caveats</div>
<p><b>Why it works:</b> extreme concentration is mean-reverting — when a few names dominate, valuation
dispersion and crowding eventually unwind toward the average stock; the violent weekly drop is the
market beginning to price that. <b>But respect the sample.</b> Only {len(entries)} events, heavily
<b>clustered in 2020</b> (six of ten), so the effective independent count is far smaller — treat the
0%/52-week figure as "every prior instance resolved this way," not a law. The numbers are in-sample
(no walk-forward), the short-term snapback is noisy event-to-event (the Twin is the dramatic outlier;
the median is milder), and a genuine new mega-cap leadership regime could break the pattern. Size the
tactical leg as a trade and the strategic rotation as a tilt, not an all-in switch.</p></div>
"""

# ── 8. HTML ──────────────────────────────────────────────────────────────────
html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — SPY/RSP Breadth Anomaly</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:130px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#C0392B}}.cyan{{color:{ACCENT}}}
.aq-tabs{{display:flex;background:#FFFFFF;border-bottom:2px solid #E8D5B0;padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;font-size:12px;font-weight:600;
  color:#8B6F47;border-bottom:3px solid transparent;margin-bottom:-2px;white-space:nowrap}}
.aq-tab:hover{{color:{ACCENT}}}
.aq-tab-active{{color:{ACCENT};border-bottom-color:{ACCENT}}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:18px 16px 40px;max-width:1400px;margin:0 auto}}
.aq-section-active{{position:static;visibility:visible}}
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:700}}
.note{{font-size:11.5px;color:#5C4A38;padding:8px 14px 12px;line-height:1.6}}
table.pt{{width:100%;border-collapse:collapse;font-size:11.5px}}
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:8px 10px;text-align:left;font-size:10px;font-weight:700}}
table.pt td{{padding:6px 10px;border-bottom:1px solid #F0E6D3}}
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:4px}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="aq-tabs">
  <button class="aq-tab" onclick="show('spag',this)">🎯 Live Trade</button>
  <button class="aq-tab" onclick="show('vel',this)">Velocity Curve</button>
  <button class="aq-tab" onclick="show('pivot',this)">The Horizon Pivot</button>
  <button class="aq-tab" onclick="show('cohort',this)">Cohort &amp; Tail Risk</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Strategy</button>
</div>

<div id="sec-spag" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Live Trade Tracker — the current breadth shock laid over every historical instance (52-week arc)</div>{divs['spag']}
  <div class="note">Each faint line is one of the {_spag['n']} historical ≥2% weekly drops, indexed to its trigger (green = SPY/RSP higher 52 weeks later, red = lower); the dashed line is the cohort median band. The bold line is the <b>live shock</b> from {live_date_str}. <b>As of week {_spag['live_day']}, the ratio is {_spag['live_ret']:+.1f}%.</b> Watch the cloud: it rises into the snapback then rolls over — the whole thesis in one chart. The tactical long lives in the early weeks; the structural short is the back half.</div></div>
</div>

<div id="sec-vel" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">The Return Velocity Curve — snapback then inversion</div>{divs['vel']}
  <div class="note">Cohort median forward return by horizon, with the 25th–75th band and the 2020 "Twin" overlaid (dashed gold). The ratio climbs through ~week 12 (cap-weight resilience), then inverts toward −5% by week 52 (rotation to equal-weight).</div></div>
</div>

<div id="sec-pivot" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">The Horizon Pivot — win rate by forward horizon</div>{divs['pivot']}
  <div class="note">% of breadth-shock events where SPY/RSP was higher N weeks later. A coin toss near-term, collapsing to <b>0% at 52 weeks</b> — the cleanest expression of the time-horizon pivot. The crossover below 50% (~week {pivot}) marks the hand-off from tactical long to strategic rotation.</div></div>
</div>

<div id="sec-cohort" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">The Cohort Matrix — every ≥2% weekly breadth shock and its forward path</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>Week (Fri close)</th><th>Trigger drop</th><th>+1W</th><th>+4W</th><th>+12W</th><th>+26W</th><th>+52W</th>
  </tr></thead><tbody>{ev_rows}</tbody></table></div>
  <div class="note">Highlighted: the 2020 ⭐ "Twin" (the only ≥3% precedent, which reproduces the source deck to the decimal) and the ● live signal. Note the 52-week column — uniformly negative, the −9% to −12% tails coming from the 2008 and 2020 concentration peaks.</div></div>
</div>

<div id="sec-quant" class="aq-section aq-section-active">{commentary}</div>

<script>
function show(id,btn){{
  document.querySelectorAll('.aq-section').forEach(s=>s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b=>b.classList.remove('aq-tab-active'));
  document.getElementById('sec-'+id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body></html>"""

out = WEB / "spy_rsp.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)")
print(f"12W {pct(w12['med'])}/{w12['win']:.0%} | 52W {pct(w52['med'])}/{w52['win']:.0%} | Twin12W {pct(twin_path[12])} | live wk{_spag['live_day']} {_spag['live_ret']:+.1f}%")
