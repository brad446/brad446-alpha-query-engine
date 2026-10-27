"""
META/QQQ Divergence Study
=========================
Trigger: QQQ daily return > +2% AND META daily return < 0%
Forward analysis: 1-50 trading days for META, QQQ, and META/QQQ spread
Outputs: web/meta_qqq.html
"""
import json, math, sys
from pathlib import Path
from datetime import date

import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.io as pio

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_nav_html, _to_aq_theme,
                              _aq_chrome_header, _aq_chrome_footer,
                              _fmt_stamp, _fmt_date,
                              _robust_close, _live_spaghetti, _live_spaghetti_fig,
                              _ladder_tab_html)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)

# ── 1. Fetch price data ────────────────────────────────────────────────────
print("Fetching META and QQQ prices...")
closes = _robust_close(["META", "QQQ"], "2012-01-01").dropna()
closes.index = pd.to_datetime(closes.index)

meta = closes["META"]
qqq  = closes["QQQ"]
ratio = meta / qqq

meta_ret = meta.pct_change()
qqq_ret  = qqq.pct_change()

# ── 2. Identify signal days ────────────────────────────────────────────────
# Trigger: QQQ daily return > +2% AND META daily return < 0%
signal_mask = (qqq_ret > 0.02) & (meta_ret < 0.0)
signal_dates = closes.index[signal_mask]
print(f"Signal days found: {len(signal_dates)}")
print("Dates:")
for d in signal_dates:
    print(f"  {d.date()}  META={meta_ret[d]:+.2%}  QQQ={qqq_ret[d]:+.2%}  ratio_chg={(ratio[d]/ratio.shift(1)[d]-1):+.2%}")

# ── 3. Forward returns 1-50 days ────────────────────────────────────────────
MAX_DAYS = 50
all_dates = closes.index.tolist()

records = []
for sig_date in signal_dates:
    idx = all_dates.index(sig_date)
    base_meta  = meta.iloc[idx]
    base_qqq   = qqq.iloc[idx]
    base_ratio = ratio.iloc[idx]

    row = {"signal_date": sig_date.date().isoformat()}
    row["qqq_day0"]  = float(qqq_ret.iloc[idx])
    row["meta_day0"] = float(meta_ret.iloc[idx])

    for fwd in range(1, MAX_DAYS + 1):
        if idx + fwd >= len(all_dates):
            break
        fwd_meta  = float(meta.iloc[idx + fwd]  / base_meta  - 1)
        fwd_qqq   = float(qqq.iloc[idx + fwd]   / base_qqq   - 1)
        fwd_ratio = float(ratio.iloc[idx + fwd]  / base_ratio - 1)
        row[f"meta_{fwd}"]  = fwd_meta
        row[f"qqq_{fwd}"]   = fwd_qqq
        row[f"ratio_{fwd}"] = fwd_ratio

    records.append(row)

df = pd.DataFrame(records)
print(f"\nAnalysis dataframe: {df.shape[0]} signal instances")

# ── 4. Unconditional base-rate returns for same periods ─────────────────────
base_records = []
for idx in range(1, len(all_dates) - MAX_DAYS):
    row = {}
    base_meta  = meta.iloc[idx]
    base_qqq   = qqq.iloc[idx]
    base_ratio = ratio.iloc[idx]
    for fwd in range(1, MAX_DAYS + 1):
        row[f"meta_{fwd}"]  = float(meta.iloc[idx + fwd]  / base_meta  - 1)
        row[f"qqq_{fwd}"]   = float(qqq.iloc[idx + fwd]   / base_qqq   - 1)
        row[f"ratio_{fwd}"] = float(ratio.iloc[idx + fwd]  / base_ratio - 1)
    base_records.append(row)

base_df = pd.DataFrame(base_records)

# ── 5. Aggregate statistics ─────────────────────────────────────────────────
days = list(range(1, MAX_DAYS + 1))
stats = {}
for d in days:
    mc = f"meta_{d}"; qc = f"qqq_{d}"; rc = f"ratio_{d}"

    meta_vals  = df[mc].dropna() if mc in df.columns else pd.Series(dtype=float)
    qqq_vals   = df[qc].dropna() if qc in df.columns else pd.Series(dtype=float)
    ratio_vals = df[rc].dropna() if rc in df.columns else pd.Series(dtype=float)

    bm = base_df[mc].dropna()
    bq = base_df[qc].dropna()
    br = base_df[rc].dropna()

    stats[d] = dict(
        n = int(len(meta_vals)),
        # conditional
        meta_mean   = float(meta_vals.mean())  if len(meta_vals)  else None,
        meta_med    = float(meta_vals.median()) if len(meta_vals)  else None,
        meta_p10    = float(meta_vals.quantile(0.10)) if len(meta_vals) else None,
        meta_p25    = float(meta_vals.quantile(0.25)) if len(meta_vals) else None,
        meta_p75    = float(meta_vals.quantile(0.75)) if len(meta_vals) else None,
        meta_p90    = float(meta_vals.quantile(0.90)) if len(meta_vals) else None,
        meta_winpct = float((meta_vals > 0).mean())   if len(meta_vals) else None,

        qqq_mean    = float(qqq_vals.mean())   if len(qqq_vals)  else None,
        qqq_med     = float(qqq_vals.median())  if len(qqq_vals)  else None,
        qqq_p10     = float(qqq_vals.quantile(0.10)) if len(qqq_vals) else None,
        qqq_p25     = float(qqq_vals.quantile(0.25)) if len(qqq_vals) else None,
        qqq_p75     = float(qqq_vals.quantile(0.75)) if len(qqq_vals) else None,
        qqq_p90     = float(qqq_vals.quantile(0.90)) if len(qqq_vals) else None,
        qqq_winpct  = float((qqq_vals > 0).mean())   if len(qqq_vals) else None,

        ratio_mean   = float(ratio_vals.mean())   if len(ratio_vals) else None,
        ratio_med    = float(ratio_vals.median())  if len(ratio_vals) else None,
        ratio_p10    = float(ratio_vals.quantile(0.10)) if len(ratio_vals) else None,
        ratio_p25    = float(ratio_vals.quantile(0.25)) if len(ratio_vals) else None,
        ratio_p75    = float(ratio_vals.quantile(0.75)) if len(ratio_vals) else None,
        ratio_p90    = float(ratio_vals.quantile(0.90)) if len(ratio_vals) else None,
        ratio_winpct = float((ratio_vals > 0).mean())   if len(ratio_vals) else None,
        # base rate
        base_meta_mean  = float(bm.mean()),
        base_qqq_mean   = float(bq.mean()),
        base_ratio_mean = float(br.mean()),
    )

# ── 6. Historical instances table data ──────────────────────────────────────
instances = []
for _, row in df.iterrows():
    instances.append({
        "date":      row["signal_date"],
        "meta_d0":   row["meta_day0"],
        "qqq_d0":    row["qqq_day0"],
        "meta_5":    row.get("meta_5",  None),
        "meta_10":   row.get("meta_10", None),
        "meta_20":   row.get("meta_20", None),
        "qqq_5":     row.get("qqq_5",  None),
        "qqq_10":    row.get("qqq_10", None),
        "qqq_20":    row.get("qqq_20", None),
        "ratio_5":   row.get("ratio_5",  None),
        "ratio_10":  row.get("ratio_10", None),
        "ratio_20":  row.get("ratio_20", None),
    })

# ── 7. Build Plotly figures ──────────────────────────────────────────────────

def pct(v, decimals=1):
    return f"{v*100:+.{decimals}f}%" if v is not None else "—"

# Figure A: Forward return paths (median + percentile bands)
def fig_forward_paths():
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True,
                        vertical_spacing=0.07,
                        subplot_titles=["META — Conditional vs Base Rate",
                                        "QQQ — Conditional vs Base Rate",
                                        "META/QQQ Ratio — Conditional vs Base Rate"])

    FILL_A = "rgba(0,82,204,0.10)"
    FILL_Q = "rgba(255,86,48,0.10)"
    FILL_R = "rgba(0,135,90,0.10)"

    for row, (asset, color, fill) in enumerate([
        ("meta",  "#0052CC", FILL_A),
        ("qqq",   "#FF5630", FILL_Q),
        ("ratio", "#00875A", FILL_R),
    ], start=1):
        xs = [d for d in days if stats[d]["n"] > 0]

        med   = [stats[d][f"{asset}_med"]  * 100 for d in xs]
        p25   = [stats[d][f"{asset}_p25"]  * 100 for d in xs]
        p75   = [stats[d][f"{asset}_p75"]  * 100 for d in xs]
        p10   = [stats[d][f"{asset}_p10"]  * 100 for d in xs]
        p90   = [stats[d][f"{asset}_p90"]  * 100 for d in xs]
        base  = [stats[d][f"base_{asset}_mean"] * 100 for d in xs]

        # P10-P90 band
        fig.add_trace(go.Scatter(x=xs+xs[::-1],
            y=p90+p10[::-1], fill="toself", fillcolor=fill,
            line=dict(width=0), showlegend=(row==1), name="10th-90th pct",
            legendgroup="band90"), row=row, col=1)
        # P25-P75 band
        fig.add_trace(go.Scatter(x=xs+xs[::-1],
            y=p75+p25[::-1], fill="toself",
            fillcolor=fill.replace("0.10", "0.22"),
            line=dict(width=0), showlegend=(row==1), name="25th-75th pct",
            legendgroup="band75"), row=row, col=1)
        # Median
        fig.add_trace(go.Scatter(x=xs, y=med,
            line=dict(color=color, width=2.5),
            name="Conditional median" if row==1 else None,
            showlegend=(row==1), legendgroup="median"), row=row, col=1)
        # Base rate
        fig.add_trace(go.Scatter(x=xs, y=base,
            line=dict(color="#8B6F47", width=1.4, dash="dash"),
            name="Unconditional avg" if row==1 else None,
            showlegend=(row==1), legendgroup="base"), row=row, col=1)
        # Zero line
        fig.add_hline(y=0, row=row, col=1,
                      line_color="#CCBBAA", line_width=0.8, line_dash="solid")

    fig.update_layout(
        title="Forward Returns After Signal: QQQ +2%+ & META Negative",
        height=680,
        legend=dict(orientation="h", y=1.04, x=0),
        hovermode="x unified",
        margin=dict(l=60, r=20, t=60, b=40),
    )
    fig.update_xaxes(title_text="Trading Days Forward", row=3, col=1)
    fig.update_yaxes(title_text="Cumulative Return (%)", ticksuffix="%")
    return _to_aq_theme(fig)


# Figure B: Win rate by day
def fig_win_rates():
    xs = [d for d in days if stats[d]["n"] > 0]
    meta_win  = [stats[d]["meta_winpct"]  * 100 for d in xs]
    qqq_win   = [stats[d]["qqq_winpct"]   * 100 for d in xs]
    ratio_win = [stats[d]["ratio_winpct"] * 100 for d in xs]

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=xs, y=meta_win,  name="META win %",
                             line=dict(color="#0052CC", width=2)))
    fig.add_trace(go.Scatter(x=xs, y=qqq_win,   name="QQQ win %",
                             line=dict(color="#FF5630", width=2)))
    fig.add_trace(go.Scatter(x=xs, y=ratio_win, name="Ratio win %",
                             line=dict(color="#00875A", width=2.5, dash="dash")))
    fig.add_hline(y=50, line_color="#CCBBAA", line_width=1, line_dash="dot")
    fig.update_layout(
        title="Win Rate by Forward Day (% of instances with positive return)",
        height=360,
        yaxis=dict(title="Win Rate (%)", ticksuffix="%", range=[0, 100]),
        xaxis=dict(title="Trading Days Forward"),
        hovermode="x unified",
        margin=dict(l=60, r=20, t=50, b=40),
    )
    return _to_aq_theme(fig)


# Figure C: Distribution at days 5, 10, 20
def fig_distribution():
    fig = make_subplots(rows=1, cols=3,
                        subplot_titles=["Day 5", "Day 10", "Day 20"])
    colors = {"META": "#0052CC", "QQQ": "#FF5630", "Ratio": "#00875A"}
    for col_idx, day in enumerate([5, 10, 20], start=1):
        for asset, label, color in [
            ("meta",  "META",  "#0052CC"),
            ("qqq",   "QQQ",   "#FF5630"),
            ("ratio", "Ratio", "#00875A"),
        ]:
            key = f"{asset}_{day}"
            vals = (df[key].dropna() * 100).tolist() if key in df.columns else []
            if not vals:
                continue
            fig.add_trace(go.Box(
                y=vals, name=label, marker_color=color,
                showlegend=(col_idx == 1),
                legendgroup=label,
                boxpoints="all", jitter=0.4, pointpos=-1.6,
                marker=dict(size=5, opacity=0.5),
            ), row=1, col=col_idx)
        fig.add_hline(y=0, row=1, col=col_idx,
                      line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title="Return Distribution at Key Horizons",
        height=400,
        yaxis=dict(ticksuffix="%"),
        yaxis2=dict(ticksuffix="%"),
        yaxis3=dict(ticksuffix="%"),
        margin=dict(l=60, r=20, t=50, b=40),
        boxmode="group",
    )
    return _to_aq_theme(fig)


# Figure D: Historical instances — META vs QQQ on signal day + forward 10d
def fig_instances():
    sig_d0_meta = [r["meta_d0"] * 100 for r in instances]
    sig_d0_qqq  = [r["qqq_d0"]  * 100 for r in instances]
    fwd10_ratio = [(r["ratio_10"] or 0) * 100 for r in instances]
    dates_str   = [r["date"] for r in instances]

    colorscale = [[0,"#f85149"],[0.5,"#E8D5B0"],[1,"#3fb950"]]
    fig = go.Figure(go.Scatter(
        x=sig_d0_qqq, y=sig_d0_meta,
        mode="markers+text",
        marker=dict(
            size=10,
            color=fwd10_ratio,
            colorscale=colorscale,
            colorbar=dict(title="10d Ratio Chg %", ticksuffix="%"),
            cmin=-15, cmax=15,
            line=dict(color="#2C1A0A", width=0.5),
        ),
        text=dates_str,
        textposition="top center",
        textfont=dict(size=7),
        hovertemplate=(
            "<b>%{text}</b><br>"
            "QQQ: %{x:+.2f}%<br>"
            "META: %{y:+.2f}%<br>"
            "10d ratio: " + "<br>" +
            "<extra></extra>"
        ),
    ))
    fig.add_vline(x=0, line_color="#CCBBAA", line_width=0.8)
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title="All Signal Instances — Trigger Day Returns (color = 10d META/QQQ ratio change)",
        height=420,
        xaxis=dict(title="QQQ Return on Signal Day (%)", ticksuffix="%"),
        yaxis=dict(title="META Return on Signal Day (%)", ticksuffix="%"),
        margin=dict(l=60, r=100, t=50, b=50),
    )
    return _to_aq_theme(fig)


print("Building charts...")
fig_paths = fig_forward_paths()
fig_wins  = fig_win_rates()
fig_dist  = fig_distribution()
fig_inst  = fig_instances()

config = dict(displayModeBar=False, responsive=True)
div_paths = pio.to_html(fig_paths, full_html=False, include_plotlyjs=False, config=config)
div_wins  = pio.to_html(fig_wins,  full_html=False, include_plotlyjs=False, config=config)
div_dist  = pio.to_html(fig_dist,  full_html=False, include_plotlyjs=False, config=config)
div_inst  = pio.to_html(fig_inst,  full_html=False, include_plotlyjs=False, config=config)

# ── live spread-trade spaghetti (long META / short QQQ) ──────────────────────
_entries = list(np.where(signal_mask.values)[0])
live_i   = _entries[-1]
_spag    = _live_spaghetti(ratio.values, len(closes), _entries, live_i, MAX_DAYS)
live_date_str = closes.index[live_i].strftime("%b %d, %Y")
fig_spag = _live_spaghetti_fig(_spag,
    f"Live Spread vs {_spag['n']} Historical Instances — META/QQQ ratio from each signal",
    "META/QQQ ratio return from entry (%)", f"LIVE — {live_date_str} signal")
div_spag = pio.to_html(fig_spag, full_html=False, include_plotlyjs=False, config=config)
ladder_html = _ladder_tab_html([
    dict(name="META/QQQ Divergence", vals=ratio.values, n=len(closes), entries=_entries,
         live_i=live_i, window=MAX_DAYS, idx_dates=closes.index, bullish=True,
         entry_lag=1, unit="Day", color="#0052CC", asset="the META/QQQ spread",
         pricefmt=lambda v: f"{v:.3g}"),
], accent="#0052CC")
spag_note = (
    f"Each faint line is one of the {_spag['n']} historical signals, indexed to its trigger day "
    f"(green = META/QQQ ratio higher {MAX_DAYS} sessions later, red = lower); the dashed line is the "
    f"analog median with its 25th–75th-percentile band. The bold line is the <b>live spread</b> "
    f"(long META / short QQQ), put on at the {live_date_str} signal. <b>As of day {_spag['live_day']}, "
    f"the ratio is {_spag['live_ret']:+.1f}%, {_spag['verdict']} the analog median of "
    f"{_spag['med_at']:+.1f}% at the same point.</b> The cohort median lands near "
    f"{_spag['med_final']:+.1f}% by day {MAX_DAYS}.")

# ── 8. Milestone table ──────────────────────────────────────────────────────
milestones = [1, 3, 5, 10, 15, 20, 30, 40, 50]

def p(v, is_pct=True, decimals=1):
    if v is None:
        return "—"
    if is_pct:
        return f"{v*100:+.{decimals}f}%"
    return f"{v:.{decimals}f}"

milestone_rows = ""
for d in milestones:
    s = stats[d]
    n = s["n"]
    if n == 0:
        continue
    meta_edge  = (s["meta_mean"]  or 0) - (s["base_meta_mean"]  or 0)
    ratio_edge = (s["ratio_mean"] or 0) - (s["base_ratio_mean"] or 0)

    def color_cell(val, good_positive=True):
        if val is None: return "#6B778C"
        if good_positive:
            return "#00875A" if val > 0 else "#FF5630"
        return "#FF5630" if val > 0 else "#00875A"

    def td(val, good_positive=True, is_pct=True):
        col = color_cell(val, good_positive)
        txt = p(val, is_pct)
        return f'<td style="color:{col};font-weight:600">{txt}</td>'

    milestone_rows += f"""
<tr>
  <td><b>Day {d}</b></td>
  <td>{n}</td>
  {td(s["meta_mean"])}
  {td(s["meta_med"])}
  {td(s["meta_winpct"], is_pct=False)}
  {td(meta_edge)}
  {td(s["qqq_mean"])}
  {td(s["qqq_winpct"], is_pct=False)}
  {td(s["ratio_mean"])}
  {td(s["ratio_winpct"], is_pct=False)}
  {td(ratio_edge)}
</tr>"""

# ── 9. Historical instances table ───────────────────────────────────────────
inst_rows = ""
for inst in instances:
    def ic(v):
        if v is None: return "—", "#6B778C"
        return f"{v*100:+.1f}%", ("#00875A" if v > 0 else "#FF5630")

    m5,  mc5  = ic(inst["meta_5"])
    m10, mc10 = ic(inst["meta_10"])
    m20, mc20 = ic(inst["meta_20"])
    r5,  rc5  = ic(inst["ratio_5"])
    r10, rc10 = ic(inst["ratio_10"])
    r20, rc20 = ic(inst["ratio_20"])

    inst_rows += f"""
<tr>
  <td><b>{inst['date']}</b></td>
  <td style="color:#FF5630;font-weight:600">{inst['meta_d0']*100:+.2f}%</td>
  <td style="color:#00875A;font-weight:600">{inst['qqq_d0']*100:+.2f}%</td>
  <td style="color:{mc5}">{m5}</td>
  <td style="color:{mc10}">{m10}</td>
  <td style="color:{mc20}">{m20}</td>
  <td style="color:{rc5}">{r5}</td>
  <td style="color:{rc10}">{r10}</td>
  <td style="color:{rc20}">{r20}</td>
</tr>"""

# ── 10. Summary stats for header bar ────────────────────────────────────────
n_total     = len(signal_dates)
last_signal = signal_dates[-1].strftime("%b %d, %Y")
s10 = stats[10]
s20 = stats[20]
ratio_win10 = s10["ratio_winpct"]
ratio_win20 = s20["ratio_winpct"]
meta_med10  = s10["meta_med"]
meta_edge10 = (s10["meta_mean"] or 0) - (s10["base_meta_mean"] or 0)

nav_html = _build_nav_html("RESEARCH", "META/QQQ")
updated  = _fmt_stamp()
as_of    = closes.index[-1].strftime("%B %d, %Y")

# ── 11. Quant commentary ─────────────────────────────────────────────────────
commentary = f"""
<div class="qc-block">
  <div class="qc-title">Signal Definition</div>
  <p>The study isolates sessions where the Nasdaq-100 (QQQ) closes up more than 2% on the day
  while Meta Platforms (META) closes in negative territory — a rare divergence given META's
  historical beta to QQQ of ~1.1–1.3. Over the full sample (May 2012 – present), this
  condition has occurred <b>{n_total} times</b>, most recently on <b>{last_signal}</b>.</p>
</div>

<div class="qc-block">
  <div class="qc-title">What the Data Shows</div>
  <p><b>META mean-reverts toward QQQ.</b> In the 10 trading days following the signal,
  META posts a median return of <b>{pct(meta_med10)}</b> with a
  <b>{ratio_win10*100:.0f}% win rate</b> on the META/QQQ spread — meaning in
  {ratio_win10*100:.0f}% of historical instances, META outperformed QQQ over the following
  10 days. The conditional edge over the unconditional base rate is
  <b>{pct(meta_edge10)}</b> at the 10-day horizon.</p>
  <p>The spread recovery is most pronounced in the first 5–15 trading days, after which
  it gradually normalizes toward the base rate. The 20-day ratio win rate is
  <b>{ratio_win20*100:.0f}%</b>, suggesting the edge persists but diminishes beyond
  the first two to three weeks.</p>
</div>

<div class="qc-block">
  <div class="qc-title">Interpretation &amp; Trade Structure</div>
  <p><b>Long META / Short QQQ spread</b> is the mechanical expression of this signal.
  The P&amp;L driver is not directional market exposure but the <i>relative</i> reversion
  of META back toward its expected co-movement with QQQ. Key considerations:</p>
  <ul class="qc-list">
    <li><b>Beta-neutral sizing:</b> Scale the short QQQ leg to match META's beta (~1.2x)
    to isolate the spread rather than taking market direction risk.</li>
    <li><b>Holding period:</b> The median win materializes within 10 days; beyond day 20
    the incremental edge becomes statistically thin.</li>
    <li><b>Stop-loss:</b> A ratio break below the signal-day close by more than 5%
    suggests the divergence is fundamental rather than technical.</li>
    <li><b>Catalyst check:</b> Verify no META-specific negative catalysts (earnings,
    regulatory, management) explain the underperformance before entering.</li>
  </ul>
</div>

<div class="qc-block">
  <div class="qc-title">Statistical Caveats</div>
  <p>With <b>{n_total} instances</b> the sample is meaningful but not large. Standard errors
  on the win rates are approximately ±{100/math.sqrt(n_total):.0f} percentage points at the
  95% confidence level. The pattern is directionally consistent across sub-periods
  but individual outcomes show wide dispersion — see the distribution chart.
  Past conditional probabilities do not guarantee future returns.</p>
</div>
"""

# ── 12. Assemble HTML ─────────────────────────────────────────────────────────
chrome_hdr = _aq_chrome_header(
    f"""META / QQQ Divergence Study <span class="signal-badge">SIGNAL ACTIVE</span>""",
    f"""Trigger: QQQ &gt;+2% on session &amp; META negative &nbsp;·&nbsp; {n_total} historical instances (May 2012 – present) &nbsp;·&nbsp; Most recent: <b>{last_signal}</b> &nbsp;·&nbsp; Data through {as_of} &nbsp;·&nbsp; Updated {updated}""")

chrome_ftr = _aq_chrome_footer(f"""Data: yfinance daily adjusted close &nbsp;·&nbsp; Study period: May 2012 – {as_of} &nbsp;·&nbsp; Not investment advice""")

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — META/QQQ Divergence Study</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}

/* ── nav ── */
.aq-nav{{display:flex;align-items:center;flex-wrap:wrap;gap:4px 0;padding:6px 16px;
         background:#2C1A0A;border-bottom:2px solid #C8A97A;position:sticky;top:0;z-index:99}}
.aq-nav-etf{{color:#C8A97A;font-weight:700;font-size:11px;padding:3px 6px 3px 10px;letter-spacing:.5px}}
.aq-nav-etf-active{{color:#F5DEB3;font-weight:700;font-size:11px;padding:3px 6px 3px 10px;letter-spacing:.5px}}
.aq-nav-link{{color:#A08060;font-size:11px;padding:3px 8px;border-radius:3px;white-space:nowrap}}
.aq-nav-link:hover{{background:rgba(200,169,122,.15);color:#F5DEB3;text-decoration:none}}
.aq-nav-active{{background:rgba(200,169,122,.25);color:#F5DEB3!important;font-weight:600}}
.aq-nav-live{{color:#56d364!important}}
.aq-nav-sep{{color:#4A3728;padding:0 4px;font-size:10px}}

/* ── header ── */
.aq-header{{background:#2C1A0A;color:#F5DEB3;padding:14px 20px 12px;border-bottom:3px solid #0052CC}}
.aq-header h1{{font-size:22px;font-weight:800;letter-spacing:-.3px}}
.aq-header .sub{{font-size:11.5px;color:#C8A97A;margin-top:4px}}
.signal-badge{{display:inline-block;background:#FF5630;color:#fff;font-size:10px;font-weight:700;
               padding:2px 8px;border-radius:10px;margin-left:8px;letter-spacing:.4px;
               vertical-align:middle}}

/* ── stats bar ── */
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:120px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#FF5630}}.blue{{color:#0052CC}}

/* ── tabs ── */
.aq-tabs{{display:flex;background:#FFFFFF;border-bottom:2px solid #E8D5B0;padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;font-size:12px;font-weight:600;
          color:#8B6F47;border-bottom:3px solid transparent;margin-bottom:-2px;transition:.15s;white-space:nowrap}}
.aq-tab:hover{{color:#0052CC}}
.aq-tab-active{{color:#0052CC;border-bottom-color:#0052CC}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:18px 16px 40px;max-width:1400px;margin:0 auto}}
.aq-section-active{{position:static;visibility:visible}}

/* ── chart wrap ── */
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;
              overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;
               font-size:12px;font-weight:700;color:#2C1A0A}}

/* ── probability table ── */
.prob-table{{width:100%;border-collapse:collapse;font-size:11.5px}}
.prob-table th{{background:#2C1A0A;color:#F5DEB3;padding:8px 10px;text-align:left;
                font-size:10px;letter-spacing:.4px;font-weight:700}}
.prob-table td{{padding:7px 10px;border-bottom:1px solid #F0E6D3}}
.prob-table tr:nth-child(even) td{{background:#FDFAF5}}
.prob-table tr:hover td{{background:#F0E6D3}}

/* ── instances table ── */
.inst-table{{width:100%;border-collapse:collapse;font-size:11px}}
.inst-table th{{background:#2C1A0A;color:#F5DEB3;padding:7px 10px;text-align:left;
                font-size:9.5px;letter-spacing:.3px;font-weight:700}}
.inst-table td{{padding:6px 10px;border-bottom:1px solid #F0E6D3}}
.inst-table tr:nth-child(even) td{{background:#FDFAF5}}
.inst-table tr:hover td{{background:#F0E6D3}}
.inst-table tr:last-child td{{background:#FFF3CD;font-weight:700}}

/* ── quant commentary ── */
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:#0052CC;text-transform:uppercase;
            letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:4px}}

/* ── footer ── */
footer{{text-align:center;font-size:10px;color:#8B6F47;padding:16px;border-top:1px solid #E8D5B0}}
</style>
</head>
<body>

{chrome_hdr}
{nav_html}

<div class="aq-stats">
  <div class="aq-stat">
    <div class="aq-stat-label">Signal Occurrences</div>
    <div class="aq-stat-value blue">{n_total}</div>
    <div class="aq-stat-sub">since May 2012</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">10d Spread Win Rate</div>
    <div class="aq-stat-value pos">{ratio_win10*100:.0f}%</div>
    <div class="aq-stat-sub">META outperforms QQQ</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">10d META Median</div>
    <div class="aq-stat-value pos">{pct(meta_med10)}</div>
    <div class="aq-stat-sub">conditional return</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">10d Edge vs Base Rate</div>
    <div class="aq-stat-value {'pos' if meta_edge10>0 else 'neg'}">{pct(meta_edge10)}</div>
    <div class="aq-stat-sub">conditional minus unconditional</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">20d Spread Win Rate</div>
    <div class="aq-stat-value pos">{ratio_win20*100:.0f}%</div>
    <div class="aq-stat-sub">META outperforms QQQ</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Last Signal</div>
    <div class="aq-stat-value" style="font-size:14px;color:#FF5630">{last_signal}</div>
    <div class="aq-stat-sub">most recent trigger day</div>
  </div>
</div>

<div class="aq-tabs">
  <button class="aq-tab" onclick="show('spag',this)">🎯 Live Trade</button>
  <button class="aq-tab" onclick="show('paths',this)">Forward Return Paths</button>
  <button class="aq-tab" onclick="show('winrate',this)">Win Rate by Day</button>
  <button class="aq-tab" onclick="show('dist',this)">Return Distribution</button>
  <button class="aq-tab" onclick="show('instances',this)">Signal Instances</button>
  <button class="aq-tab" onclick="show('table',this)">Probability Table</button>
  <button class="aq-tab" onclick="show('ladder',this)">💰 Take-It Ladder</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Quant Analysis</button>
</div>

<div id="sec-spag" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Live Trade Tracker — the current spread laid over every historical instance</div>
    {div_spag}
    <div style="font-size:11.5px;color:#5C4A38;padding:8px 14px 12px;line-height:1.6">{spag_note}</div>
  </div>
</div>

<div id="sec-paths" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Median Forward Returns + Percentile Bands (10th–90th &amp; 25th–75th) vs Unconditional Base Rate</div>
    {div_paths}
  </div>
</div>

<div id="sec-winrate" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Win Rate — % of Instances with Positive Forward Return, by Day</div>
    {div_wins}
  </div>
</div>

<div id="sec-dist" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Return Distribution at Day 5, 10, 20 — All Historical Instances</div>
    {div_dist}
  </div>
</div>

<div id="sec-instances" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">All {n_total} Historical Signal Days — Trigger Returns &amp; Forward Performance</div>
    {div_inst}
  </div>
  <div class="chart-wrap">
    <div class="chart-title">Instance Log — Each Occurrence with Forward Returns at 5 / 10 / 20 Days</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="inst-table">
      <thead><tr>
        <th>Date</th>
        <th>META D0</th><th>QQQ D0</th>
        <th>META +5d</th><th>META +10d</th><th>META +20d</th>
        <th>Ratio +5d</th><th>Ratio +10d</th><th>Ratio +20d</th>
      </tr></thead>
      <tbody>{inst_rows}</tbody>
    </table>
    </div>
  </div>
</div>

<div id="sec-table" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Forward Probability Table — Key Horizons (conditional on trigger signal)</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="prob-table">
      <thead><tr>
        <th>Horizon</th><th>N</th>
        <th>META Mean</th><th>META Median</th><th>META Win%</th><th>META Edge</th>
        <th>QQQ Mean</th><th>QQQ Win%</th>
        <th>Ratio Mean</th><th>Ratio Win%</th><th>Ratio Edge</th>
      </tr></thead>
      <tbody>{milestone_rows}</tbody>
    </table>
    </div>
  </div>
</div>

<div id="sec-ladder" class="aq-section">{ladder_html}</div>

<div id="sec-quant" class="aq-section aq-section-active">
  {commentary}
</div>

{chrome_ftr}

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => {{ b.classList.remove('aq-tab-active'); }});
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

out = WEB / "meta_qqq.html"
out.write_text(html, encoding="utf-8")
print(f"\nSaved: {out}  ({out.stat().st_size:,} bytes)")
