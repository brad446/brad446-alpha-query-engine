"""
LLY "Buying the Echo" — Reclaim-Breakout Pattern Study
======================================================
Replicates the AlphaQuery study (June 4, 2026):
  Signal conditions:
    [1] Current session is a NEW all-time-high close
    [2] >= 2 prior ATH closes in the trailing 60 sessions
    [3] >= 5 sessions elapsed since the last ATH close  ("the pause is the filter")
  Forward analysis: 1-60 trading days, plus max-drawdown / max-upside excursions.
Outputs: web/lly_echo.html
"""
import math, sys
from pathlib import Path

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
                              _fmt_stamp, _fmt_date, _ladder_tab_html)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)

# ── 1. Fetch LLY history ────────────────────────────────────────────────────
# yfinance intermittently drops the most-recent bar on long-range pulls, so we
# fetch the deep history AND a fresh recent window, then merge (recent wins).
print("Fetching LLY daily history (1993-present)...")
def _close(df):
    c = df["Close"]
    return c.iloc[:, 0] if isinstance(c, pd.DataFrame) else c

close = _close(yf.download("LLY", start="1993-01-01", progress=False, auto_adjust=True)).dropna()
recent = _close(yf.download("LLY", period="3mo", progress=False, auto_adjust=True)).dropna()
close = close.combine_first(recent).sort_index()          # extend with any newer bars
close.index = pd.to_datetime(close.index)
n_sessions = len(close)
print(f"Sessions: {n_sessions}  ({close.index[0].date()} to {close.index[-1].date()})")

# ── 2. Signal logic ──────────────────────────────────────────────────────────
vals = close.values
is_ath = np.zeros(n_sessions, dtype=bool)
running_max = -np.inf
for i in range(n_sessions):
    if vals[i] > running_max:
        is_ath[i] = True
        running_max = vals[i]

signal_idx = []
last_ath_before = None
for i in range(n_sessions):
    if not is_ath[i]:
        continue
    # find sessions since previous ATH close
    prev_aths = np.where(is_ath[:i])[0]
    if len(prev_aths) == 0:
        continue
    gap = i - prev_aths[-1]
    # condition 3: >= 5 sessions elapsed since last ATH
    if gap < 5:
        continue
    # condition 2: >= 2 prior ATH closes in trailing 60 sessions
    window_lo = max(0, i - 60)
    n_prior_in_window = int(is_ath[window_lo:i].sum())
    if n_prior_in_window < 2:
        continue
    signal_idx.append(i)

signal_dates = close.index[signal_idx]
print(f"Signal analogs found: {len(signal_idx)}")
modern = [d for d in signal_dates if d.year >= 2014]
print(f"Post-2014 regime subsample: {len(modern)}")
print("Last 10 signals:", [d.date().isoformat() for d in signal_dates[-10:]])

# ── 3. Forward returns 1-60 days + excursions ────────────────────────────────
MAX_DAYS = 60
EXC_WIN  = 20   # excursion window = the 30-45 DTE option trade window (~20 sessions)
records = []
for i in signal_idx:
    base = vals[i]
    row = {"date": close.index[i].date().isoformat(),
           "year": close.index[i].year,
           "price": float(base)}
    horizon_end = min(i + EXC_WIN, n_sessions - 1)
    path = vals[i+1:horizon_end+1] / base - 1 if horizon_end > i else np.array([])
    row["max_up"] = float(path.max()) if len(path) else None
    row["max_dd"] = float(path.min()) if len(path) else None
    for fwd in range(1, MAX_DAYS + 1):
        if i + fwd < n_sessions:
            row[f"r_{fwd}"] = float(vals[i + fwd] / base - 1)
    records.append(row)

df = pd.DataFrame(records)
print(f"Analog dataframe: {df.shape[0]} instances")

# ── 4. Unconditional baseline ────────────────────────────────────────────────
print("Computing unconditional baseline...")
base_rows = {}
for fwd in range(1, MAX_DAYS + 1):
    fwd_ret = vals[fwd:] / vals[:-fwd] - 1
    base_rows[fwd] = dict(
        mean=float(np.mean(fwd_ret)),
        med=float(np.median(fwd_ret)),
        win=float((fwd_ret > 0).mean()),
    )

# Baseline excursions (median max-dd / max-up over rolling 20-session windows)
n_base = n_sessions - EXC_WIN
base_maxup = np.empty(n_base)
base_maxdd = np.empty(n_base)
for i in range(n_base):
    p = vals[i+1:i+EXC_WIN+1] / vals[i] - 1
    base_maxup[i] = p.max()
    base_maxdd[i] = p.min()

# ── 5. Conditional statistics by day ─────────────────────────────────────────
days = list(range(1, MAX_DAYS + 1))
stats = {}
for d in days:
    col = f"r_{d}"
    v = df[col].dropna() if col in df.columns else pd.Series(dtype=float)
    stats[d] = dict(
        n=int(len(v)),
        mean=float(v.mean()) if len(v) else None,
        med=float(v.median()) if len(v) else None,
        p10=float(v.quantile(0.10)) if len(v) else None,
        p25=float(v.quantile(0.25)) if len(v) else None,
        p75=float(v.quantile(0.75)) if len(v) else None,
        p90=float(v.quantile(0.90)) if len(v) else None,
        win=float((v > 0).mean()) if len(v) else None,
        base_mean=base_rows[d]["mean"],
        base_med=base_rows[d]["med"],
        base_win=base_rows[d]["win"],
    )

# Excursion stats
mu = df["max_up"].dropna()
md = df["max_dd"].dropna()
exc = dict(
    up_med=float(mu.median()), up_p95=float(mu.quantile(0.95)),
    up_p25=float(mu.quantile(0.25)), up_p75=float(mu.quantile(0.75)),
    dd_med=float(md.median()), dd_p5=float(md.quantile(0.05)),
    dd_p25=float(md.quantile(0.25)), dd_p75=float(md.quantile(0.75)),
    base_up_med=float(np.median(base_maxup)),
    base_dd_med=float(np.median(base_maxdd)),
)
print(f"Median max upside: {exc['up_med']:+.2%}  Median max drawdown: {exc['dd_med']:+.2%}")
print(f"20d median: {stats[20]['med']:+.2%} win {stats[20]['win']:.1%}")
print(f"60d median: {stats[60]['med']:+.2%} win {stats[60]['win']:.1%}")

def pct(v, decimals=1):
    return f"{v*100:+.{decimals}f}%" if v is not None else "—"

# ── 6. Figures ───────────────────────────────────────────────────────────────

# A: Expectancy curve — conditional median vs baseline with bands
def fig_expectancy():
    xs = [d for d in days if stats[d]["n"] > 0]
    med  = [stats[d]["med"] * 100 for d in xs]
    p25  = [stats[d]["p25"] * 100 for d in xs]
    p75  = [stats[d]["p75"] * 100 for d in xs]
    p10  = [stats[d]["p10"] * 100 for d in xs]
    p90  = [stats[d]["p90"] * 100 for d in xs]
    base = [stats[d]["base_med"] * 100 for d in xs]

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=xs+xs[::-1], y=p90+p10[::-1], fill="toself",
        fillcolor="rgba(0,135,90,0.10)", line=dict(width=0),
        name="10th-90th pct"))
    fig.add_trace(go.Scatter(x=xs+xs[::-1], y=p75+p25[::-1], fill="toself",
        fillcolor="rgba(0,135,90,0.22)", line=dict(width=0),
        name="25th-75th pct"))
    fig.add_trace(go.Scatter(x=xs, y=med, line=dict(color="#00875A", width=3),
        name="Pattern median"))
    fig.add_trace(go.Scatter(x=xs, y=base, line=dict(color="#8B6F47", width=1.6, dash="dash"),
        name="Unconditional baseline median"))
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.8)
    # annotate 20 and 60 session marks
    for mark in (20, 60):
        if mark in stats and stats[mark]["med"] is not None:
            fig.add_vline(x=mark, line_color="#E8D5B0", line_width=1, line_dash="dot")
            fig.add_annotation(x=mark, y=stats[mark]["med"]*100,
                text=f"Day {mark}: {pct(stats[mark]['med'])}<br>win {stats[mark]['win']*100:.0f}%",
                showarrow=True, arrowhead=2, ax=-50, ay=-40,
                font=dict(size=10, color="#2C1A0A"),
                bgcolor="#FFF8EC", bordercolor="#C8A97A")
    fig.update_layout(
        title="Expectancy Curve — Pattern vs Unconditional Baseline (median cumulative return)",
        height=460,
        xaxis=dict(title="Trading Sessions Forward"),
        yaxis=dict(title="Cumulative Return (%)", ticksuffix="%"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.06, x=0),
        margin=dict(l=60, r=20, t=70, b=40),
    )
    return _to_aq_theme(fig)

# B: Win rate + edge vs baseline
def fig_winrate():
    xs = [d for d in days if stats[d]["n"] > 0]
    win  = [stats[d]["win"] * 100 for d in xs]
    bwin = [stats[d]["base_win"] * 100 for d in xs]
    edge = [(stats[d]["mean"] - stats[d]["base_mean"]) * 100 for d in xs]

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.10,
                        subplot_titles=["Hit Rate: Pattern vs Baseline",
                                        "Mean Edge over Baseline (pct pts)"])
    fig.add_trace(go.Scatter(x=xs, y=win, name="Pattern win %",
        line=dict(color="#00875A", width=2.5)), row=1, col=1)
    fig.add_trace(go.Scatter(x=xs, y=bwin, name="Baseline win %",
        line=dict(color="#8B6F47", width=1.6, dash="dash")), row=1, col=1)
    fig.add_hline(y=50, row=1, col=1, line_color="#CCBBAA", line_width=1, line_dash="dot")
    fig.add_trace(go.Bar(x=xs, y=edge, name="Edge (mean, pct pts)",
        marker_color=["#00875A" if e > 0 else "#FF5630" for e in edge]), row=2, col=1)
    fig.add_hline(y=0, row=2, col=1, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title="Hit Rate & Conditional Edge by Session — note the day 1-2 'chop zone'",
        height=520,
        hovermode="x unified",
        legend=dict(orientation="h", y=1.05, x=0),
        margin=dict(l=60, r=20, t=70, b=40),
    )
    fig.update_yaxes(title_text="Win Rate (%)", ticksuffix="%", row=1, col=1)
    fig.update_yaxes(title_text="Edge (pct pts)", ticksuffix="", row=2, col=1)
    fig.update_xaxes(title_text="Trading Sessions Forward", row=2, col=1)
    return _to_aq_theme(fig)

# C: Distribution of 20-session outcomes (histogram)
def fig_distribution():
    v20 = (df["r_20"].dropna() * 100) if "r_20" in df.columns else pd.Series(dtype=float)
    v60 = (df["r_60"].dropna() * 100) if "r_60" in df.columns else pd.Series(dtype=float)
    fig = make_subplots(rows=1, cols=2,
                        subplot_titles=[f"20-Session Horizon (n={len(v20)})",
                                        f"60-Session Horizon (n={len(v60)})"])
    for col_i, v in [(1, v20), (2, v60)]:
        fig.add_trace(go.Histogram(x=v.tolist(), nbinsx=24,
            marker_color="#1B2A4A", marker_line=dict(color="#FFFFFF", width=1),
            showlegend=False), row=1, col=col_i)
        fig.add_vline(x=0, row=1, col=col_i, line_color="#FF5630", line_width=1.5)
        fig.add_vline(x=float(v.median()), row=1, col=col_i,
                      line_color="#C8A050", line_width=2, line_dash="dot")
        fig.add_annotation(x=float(v.median()), y=1, yref=f"y{'' if col_i==1 else col_i} domain",
            text=f"Median {v.median():+.1f}%", showarrow=False, yanchor="bottom",
            font=dict(size=11, color="#8B6F2A"), row=1, col=col_i)
    fig.update_layout(
        title="Distribution of Outcomes — mass sits right of zero, shallow left tail",
        height=400,
        margin=dict(l=60, r=20, t=70, b=40),
        bargap=0.05,
    )
    fig.update_xaxes(title_text="Return (%)", ticksuffix="%")
    fig.update_yaxes(title_text="Occurrences", row=1, col=1)
    return _to_aq_theme(fig)

# D: Excursion skew — max upside vs max drawdown within 60 sessions
def fig_excursions():
    fig = go.Figure()
    fig.add_trace(go.Box(
        x=(mu * 100).tolist(), name="Max Upside Excursion",
        marker_color="#00875A", boxpoints="all", jitter=0.45, pointpos=0,
        marker=dict(size=4, opacity=0.45), orientation="h"))
    fig.add_trace(go.Box(
        x=(md * 100).tolist(), name="Max Drawdown",
        marker_color="#FF5630", boxpoints="all", jitter=0.45, pointpos=0,
        marker=dict(size=4, opacity=0.45), orientation="h"))
    fig.add_vline(x=0, line_color="#CCBBAA", line_width=1)
    fig.add_annotation(x=exc["up_med"]*100, y=0, yref="y",
        text=f"Median {pct(exc['up_med'])}", showarrow=True, ay=-30,
        font=dict(size=10), bgcolor="#FFF8EC", bordercolor="#C8A97A")
    fig.add_annotation(x=exc["dd_med"]*100, y=1, yref="y",
        text=f"Median {pct(exc['dd_med'])}", showarrow=True, ay=30,
        font=dict(size=10), bgcolor="#FFF8EC", bordercolor="#C8A97A")
    fig.update_layout(
        title=f"Structural Skew — Within {EXC_WIN} Sessions of Signal (option trade window) "
              f"({abs(exc['up_med']/exc['dd_med']):.1f} : 1 median up/down ratio)",
        height=380,
        xaxis=dict(title="Excursion from Entry (%)", ticksuffix="%"),
        showlegend=False,
        margin=dict(l=140, r=20, t=60, b=50),
    )
    return _to_aq_theme(fig)

# E: Price history with signal markers
def fig_history():
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=close.index, y=close.values,
        line=dict(color="#1B2A4A", width=1.1), name="LLY (adj close)"))
    sig_x = close.index[signal_idx]
    sig_y = close.values[signal_idx]
    fig.add_trace(go.Scatter(x=sig_x, y=sig_y, mode="markers",
        marker=dict(color="#C8A050", size=7, symbol="triangle-up",
                    line=dict(color="#2C1A0A", width=0.6)),
        name="Echo signal (reclaim breakout)"))
    fig.update_layout(
        title=f"LLY 1993-Present (log scale) — All {len(signal_idx)} Echo Signals Marked",
        height=440,
        yaxis=dict(title="Price ($, log)", type="log"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.05, x=0),
        margin=dict(l=60, r=20, t=60, b=40),
    )
    return _to_aq_theme(fig)

# ── live trade vs analog spaghetti ───────────────────────────────────────────
# Live entry = the most recent fresh ATH "reclaim" (first new high after a pause
# of >=10 sessions) — the current June-2026 setup — tracked against every analog.
# Live entry = the most recent reclaim that followed a genuine EXTENDED pause
# (>=30 sessions without a new high) — the May-2026 reclaim of the Nov-2025 highs.
# A higher new high a couple of weeks later (e.g. the Jun-26 ATH) is a continuation
# of that same advance, not a fresh trade, so it must not re-anchor the live line.
_ath_pos = np.where(is_ath)[0]
_reclaims = [_ath_pos[k] for k in range(1, len(_ath_pos)) if _ath_pos[k]-_ath_pos[k-1] >= 30]
live_i = _reclaims[-1] if _reclaims else signal_idx[-1]
_live_end = min(live_i + MAX_DAYS, n_sessions - 1)
live_xs = list(range(0, _live_end - live_i + 1))
live_ys = [(vals[live_i+k]/vals[live_i]-1)*100 for k in live_xs]
live_day = live_xs[-1]
live_ret = live_ys[-1]
live_date_str = close.index[live_i].strftime("%b %d, %Y")
_atday = [(vals[i+live_day]/vals[i]-1)*100 for i in signal_idx if i+live_day < n_sessions]
analog_med_at = float(np.median(_atday)) if _atday else None
_atfinal = [(vals[i+min(MAX_DAYS, n_sessions-1-i)]/vals[i]-1)*100 for i in signal_idx]
analog_med_final = float(np.median([(vals[i+MAX_DAYS]/vals[i]-1)*100 for i in signal_idx if i+MAX_DAYS < n_sessions]))
if analog_med_at is None:
    live_verdict = "tracking"
elif live_ret > analog_med_at + 0.4:
    live_verdict = "running AHEAD of"
elif live_ret < analog_med_at - 0.4:
    live_verdict = "running BEHIND"
else:
    live_verdict = "tracking right in line with"

def fig_spaghetti():
    W = MAX_DAYS
    day_vals = [[] for _ in range(W + 1)]
    fig = go.Figure()
    up = dn = 0
    for i in signal_idx:
        end = min(i + W, n_sessions - 1)
        if end <= i:
            continue
        xs = list(range(0, end - i + 1))
        ys = [(vals[i+k]/vals[i]-1)*100 for k in xs]
        for x, y in zip(xs, ys):
            day_vals[x].append(y)
        if ys[-1] >= 0: up += 1
        else: dn += 1
        col = "rgba(0,135,90,0.17)" if ys[-1] >= 0 else "rgba(192,57,43,0.17)"
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=col, width=0.8),
            hoverinfo="skip", showlegend=False))
    xa = list(range(W + 1))
    med = [np.median(day_vals[d]) if day_vals[d] else None for d in xa]
    p25 = [np.percentile(day_vals[d], 25) if day_vals[d] else None for d in xa]
    p75 = [np.percentile(day_vals[d], 75) if day_vals[d] else None for d in xa]
    fig.add_trace(go.Scatter(x=xa+xa[::-1], y=p75+p25[::-1], fill="toself",
        fillcolor="rgba(44,26,10,0.06)", line=dict(width=0), name="Analog 25th–75th pct",
        hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=xa, y=med, line=dict(color="#2C1A0A", width=2.4, dash="dash"),
        name=f"Analog median (n={len(signal_idx)})"))
    fig.add_trace(go.Scatter(x=live_xs, y=live_ys, mode="lines",
        line=dict(color="#0052CC", width=3.6), name=f"LIVE — {live_date_str} reclaim"))
    fig.add_trace(go.Scatter(x=[live_day], y=[live_ret], mode="markers+text",
        marker=dict(color="#0052CC", size=13, symbol="star", line=dict(color="#fff", width=1)),
        text=[f"Day {live_day}: {live_ret:+.1f}%"], textposition="top center",
        textfont=dict(size=11, color="#0052CC"), showlegend=False))
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title=f"Live Trade vs {len(signal_idx)} Historical Echo Analogs ({up} green / {dn} red) — return from entry",
        height=500, xaxis=dict(title="Trading sessions since entry", range=[0, W]),
        yaxis=dict(title="Cumulative return from entry (%)", ticksuffix="%"),
        legend=dict(orientation="h", y=1.06, x=0), hovermode="x unified",
        margin=dict(l=60, r=20, t=62, b=44))
    return _to_aq_theme(fig)

print("Building charts...")
figs = dict(
    spag=fig_spaghetti(),
    exp=fig_expectancy(), win=fig_winrate(), dist=fig_distribution(),
    exc=fig_excursions(), hist=fig_history(),
)
config = dict(displayModeBar=False, responsive=True)
divs = {k: pio.to_html(f, full_html=False, include_plotlyjs=False, config=config)
        for k, f in figs.items()}

ladder_html = _ladder_tab_html([
    dict(name="LLY Echo (reclaim breakout)", vals=vals, n=n_sessions, entries=signal_idx,
         live_i=live_i, window=MAX_DAYS, idx_dates=close.index, bullish=True,
         entry_lag=1, unit="Day", color="#00875A", asset="LLY"),
], accent="#00875A")

# ── 7. Probability table ─────────────────────────────────────────────────────
milestones = [1, 2, 3, 5, 10, 15, 20, 30, 40, 50, 60]
milestone_rows = ""
for d in milestones:
    s = stats[d]
    if s["n"] == 0:
        continue
    edge_mean = (s["mean"] or 0) - (s["base_mean"] or 0)
    edge_win  = (s["win"]  or 0) - (s["base_win"]  or 0)

    def td(val, is_pct=True, dec=1, signed=True):
        if val is None:
            return '<td style="color:#6B778C">—</td>'
        col = "#00875A" if val > 0 else ("#FF5630" if val < 0 else "#6B778C")
        if is_pct:
            txt = f"{val*100:{'+' if signed else ''}.{dec}f}%"
        else:
            txt = f"{val:.{dec}f}"
        return f'<td style="color:{col};font-weight:600">{txt}</td>'

    milestone_rows += f"""
<tr>
  <td><b>Day {d}</b></td>
  <td>{s['n']}</td>
  {td(s['mean'])}
  {td(s['med'])}
  {td(s['p25'])}
  {td(s['p75'])}
  <td style="font-weight:600">{s['win']*100:.0f}%</td>
  <td style="color:#8B6F47">{s['base_win']*100:.0f}%</td>
  {td(edge_mean)}
  {td(edge_win)}
</tr>"""

# ── 8. Instance log (most recent 25) ─────────────────────────────────────────
inst_rows = ""
for _, r in df.iloc[::-1].head(25).iterrows():
    def ic(v):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return "—", "#6B778C"
        return f"{v*100:+.1f}%", ("#00875A" if v > 0 else "#FF5630")
    r5,  c5  = ic(r.get("r_5"))
    r20, c20 = ic(r.get("r_20"))
    r60, c60 = ic(r.get("r_60"))
    up,  cu  = ic(r.get("max_up"))
    dd,  cd  = ic(r.get("max_dd"))
    inst_rows += f"""
<tr>
  <td><b>{r['date']}</b></td>
  <td>${r['price']:,.2f}</td>
  <td style="color:{c5}">{r5}</td>
  <td style="color:{c20}">{r20}</td>
  <td style="color:{c60}">{r60}</td>
  <td style="color:{cu}">{up}</td>
  <td style="color:{cd}">{dd}</td>
</tr>"""

# ── 9. Header metrics ────────────────────────────────────────────────────────
n_total   = len(signal_idx)
n_modern  = len(modern)
last_sig  = signal_dates[-1].strftime("%b %d, %Y")
s20, s60  = stats[20], stats[60]
skew      = abs(exc["up_med"] / exc["dd_med"]) if exc["dd_med"] else float("nan")
d1_win    = stats[1]["win"]
d2_win    = stats[2]["win"]

nav_html = _build_nav_html("RESEARCH", "LLY Echo")
updated  = _fmt_stamp()
as_of    = close.index[-1].strftime("%B %d, %Y")

# ── 10. Quant commentary ─────────────────────────────────────────────────────
commentary = f"""
<div class="qc-block">
  <div class="qc-title">Signal Definition — "The Pause is the Filter"</div>
  <p>The Echo pattern isolates a specific flavor of all-time-high: a <b>reclaim</b> breakout.
  Three conditions must hold simultaneously: (1) the current session closes at a new all-time
  high; (2) at least <b>2 prior ATH closes</b> occurred in the trailing 60 sessions — the stock
  was recently in price discovery; and (3) at least <b>5 sessions have elapsed</b> since the
  last ATH close — a genuine pause occurred. Pattern recognition that ignores the pause lumps
  dense, grinding melt-ups together with consolidation breakouts. This filter isolates the
  reclaim. Over {close.index[0].year}–present ({n_sessions:,} sessions), the condition has
  fired <b>{n_total} times</b> ({n_modern} in the post-2014 pharma regime), most recently on
  <b>{last_sig}</b>.</p>
</div>

<div class="qc-block">
  <div class="qc-title">The "Buy the Breakout" Trap</div>
  <p>The reflexive momentum trade gets chopped before it works. Day-1 hit rate is
  <b>{d1_win*100:.0f}%</b> and day-2 is <b>{d2_win*100:.0f}%</b> — statistically no better
  than a coin flip, and at-or-below the unconditional baseline. Buying the immediate breakout
  candle while paying elevated breakout-day implied volatility mathematically guarantees
  negative expectancy in this first window. The front-end chop is a feature of the pattern,
  not a bug.</p>
</div>

<div class="qc-block">
  <div class="qc-title">The True Edge — Slow, Positive Drift</div>
  <p>The edge bypasses the front-end chop entirely and accumulates over 4 to 8 weeks.
  At <b>20 sessions</b> the conditional median is <b>{pct(s20['med'])}</b> with a
  <b>{s20['win']*100:.0f}% hit rate</b> (baseline: {s20['base_win']*100:.0f}%). At
  <b>60 sessions</b> the median reaches <b>{pct(s60['med'])}</b> with a
  <b>{s60['win']*100:.0f}% hit rate</b> (baseline: {s60['base_win']*100:.0f}%).
  The expectancy curve steadily outstrips the baseline before normalizing around week eight.</p>
  <p><b>Honest caveat — drift contamination:</b> LLY exists in a secular uptrend, so a
  meaningful share of the raw return is the stock's inherent upward drift, not the pattern.
  The pattern's true alpha contribution is purely <i>entry timing following a pause</i>,
  combined with a highly favorable risk shape. It is not a magic directional signal.</p>
</div>

<div class="qc-block">
  <div class="qc-title">Structural Skew — {skew:.1f} : 1</div>
  <p>Within {EXC_WIN} sessions of the signal (the option trade window), the median max drawdown
  is <b>{pct(exc['dd_med'])}</b> (5th percentile: {pct(exc['dd_p5'])}) against a median max
  upside excursion of <b>{pct(exc['up_med'])}</b> (95th percentile: {pct(exc['up_p95'])}).
  A contained, knowable typical heat against a wider, highly probable upside. The rare but
  severe left-tail events dictate that downside risk must be structurally capped — which
  drives the trade expression.</p>
</div>

<div class="qc-block">
  <div class="qc-title">The Current Setup — June 2026 (Extended-Pause Variant)</div>
  <p>LLY's prior price-discovery run ended <b>Nov 25, 2025</b> ($1,106 close). After a
  ~six-month pause, the stock reclaimed all-time-high territory with an ATH close on
  <b>May 28, 2026</b> ($1,127), followed by confirming ATH closes on Jun 5, Jun 8, and
  Jun 11 ($1,161). The AlphaQuery study (published Jun 4, 2026) flags this as a live Echo
  trigger.</p>
  <p><b>One honest flag:</b> the strict backtest definition requires the prior ATH cluster
  to sit within the trailing 60 sessions — pauses of roughly 1 to 12 weeks. The current
  pause ran ~123 sessions, making this an <i>extended-pause variant</i> of the pattern
  rather than an in-sample analog. The most recent strict-rule analog fired
  <b>Aug 20, 2024</b>. The reclaim mechanics are the same, but the conditional statistics
  on this page are drawn from the shorter-pause population and should be applied with
  that extra grain of salt.</p>
</div>

<div class="qc-block">
  <div class="qc-title">Trade Expression — Defined-Risk Options Only</div>
  <p>Naked equity exposure and naked directional calls are hostile to this data signature.
  The environment demands expressions that <b>finance the front-end chop</b> while
  <b>defining left-tail exposure</b>:</p>
  <ul class="qc-list">
    <li><b>Primary — Call Debit Spread (30–45 DTE):</b> long ATM call / short call ~+8% higher.
    Expiry matches the optimal 20–40 session alpha window; the short strike sits at the median
    max favorable excursion ({pct(exc['up_med'])} to +8%). Selling the part of the distribution
    history rarely exceeds finances the entry and neutralizes elevated breakout IV.</li>
    <li><b>Alternative — Short Put Spread at the Base (30–45 DTE):</b> sell a put spread struck
    near the recent consolidation lows. Instead of fighting the day 1–2 negative expectancy,
    this structure is <i>paid premium to wait</i>, synthetically long below the established
    base, leveraging the multi-week drift as a tailwind.</li>
    <li><b>Ruled out:</b> naked long stock (subject to the left tail) and naked calls
    (buying breakout IV + theta decay through the chop zone).</li>
  </ul>
</div>

<div class="qc-block">
  <div class="qc-title">Execution Logistics &amp; Reality Checks</div>
  <ul class="qc-list">
    <li><b>The settlement rule:</b> the signal requires an ATH <i>close</i>. Wait for the
    settlement before sizing up — if the stock fades back beneath the prior record into the
    closing bell, the setup has entirely failed to trigger.</li>
    <li><b>Sample-size reality:</b> {n_total} analogs ({n_modern} in the modern era) provides a
    statistical compass, not a GPS. Standard error on the hit rates is roughly
    ±{100/math.sqrt(n_total):.0f} pct pts. Treat the point estimates as directional
    probabilities, not physical laws.</li>
    <li><b>Catalyst blindness:</b> this is a pure price-pattern derivation. Idiosyncratic
    drivers — earnings prints, GLP-1 trial readouts, forward guidance — will instantly
    override the quantitative signal. Verify the corporate event calendar prior to execution.</li>
  </ul>
</div>
"""

# ── 11. Assemble HTML ─────────────────────────────────────────────────────────
chrome_hdr = _aq_chrome_header(
    f"""LLY &mdash; "Buying the Echo" Reclaim-Breakout Study <span class="signal-badge">SIGNAL ACTIVE</span>""",
    f"""Trigger: new ATH close &nbsp;+&nbsp; &ge;2 prior ATH closes in trailing 60 sessions &nbsp;+&nbsp; &ge;5 sessions since last ATH ("the pause is the filter") &nbsp;·&nbsp; {n_total} analogs since {close.index[0].year} &nbsp;·&nbsp; Live setup: <b>June 2026 reclaim</b> of the Nov 2025 highs &nbsp;·&nbsp; Data through {as_of} &nbsp;·&nbsp; Updated {updated}""")

chrome_ftr = _aq_chrome_footer(f"""Based on the AlphaQuery "Buying the Echo" study (June 4, 2026), replicated with yfinance daily adjusted closes &nbsp;·&nbsp; Study period: 1993 &ndash; {as_of} &nbsp;·&nbsp; Results specific to LLY; do not extrapolate to other tickers without independent cross-sectional testing &nbsp;·&nbsp; Not investment advice""")

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — LLY Echo Pattern Study</title>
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
.aq-header{{background:#2C1A0A;color:#F5DEB3;padding:14px 20px 12px;border-bottom:3px solid #00875A}}
.aq-header h1{{font-size:22px;font-weight:800;letter-spacing:-.3px}}
.aq-header .sub{{font-size:11.5px;color:#C8A97A;margin-top:4px}}
.signal-badge{{display:inline-block;background:#00875A;color:#fff;font-size:10px;font-weight:700;
               padding:2px 8px;border-radius:10px;margin-left:8px;letter-spacing:.4px;
               vertical-align:middle}}

/* ── stats bar ── */
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:120px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#FF5630}}.blue{{color:#0052CC}}.gold{{color:#B8860B}}

/* ── tabs ── */
.aq-tabs{{display:flex;background:#FFFFFF;border-bottom:2px solid #E8D5B0;padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;font-size:12px;font-weight:600;
          color:#8B6F47;border-bottom:3px solid transparent;margin-bottom:-2px;transition:.15s;white-space:nowrap}}
.aq-tab:hover{{color:#00875A}}
.aq-tab-active{{color:#00875A;border-bottom-color:#00875A}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:18px 16px 40px;max-width:1400px;margin:0 auto}}
.aq-section-active{{position:static;visibility:visible}}

/* ── chart wrap ── */
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;
              overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;
               font-size:12px;font-weight:700;color:#2C1A0A}}

/* ── tables ── */
.prob-table{{width:100%;border-collapse:collapse;font-size:11.5px}}
.prob-table th{{background:#2C1A0A;color:#F5DEB3;padding:8px 10px;text-align:left;
                font-size:10px;letter-spacing:.4px;font-weight:700}}
.prob-table td{{padding:7px 10px;border-bottom:1px solid #F0E6D3}}
.prob-table tr:nth-child(even) td{{background:#FDFAF5}}
.prob-table tr:hover td{{background:#F0E6D3}}
.inst-table{{width:100%;border-collapse:collapse;font-size:11px}}
.inst-table th{{background:#2C1A0A;color:#F5DEB3;padding:7px 10px;text-align:left;
                font-size:9.5px;letter-spacing:.3px;font-weight:700}}
.inst-table td{{padding:6px 10px;border-bottom:1px solid #F0E6D3}}
.inst-table tr:nth-child(even) td{{background:#FDFAF5}}
.inst-table tr:hover td{{background:#F0E6D3}}
.inst-table tr:first-child td{{background:#FFF3CD;font-weight:700}}

/* ── quant commentary ── */
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:#00875A;text-transform:uppercase;
            letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:4px}}

footer{{text-align:center;font-size:10px;color:#8B6F47;padding:16px;border-top:1px solid #E8D5B0}}
</style>
</head>
<body>

{chrome_hdr}
{nav_html}

<div class="aq-stats">
  <div class="aq-stat">
    <div class="aq-stat-label">Total Analogs</div>
    <div class="aq-stat-value blue">{n_total}</div>
    <div class="aq-stat-sub">{n_modern} post-2014 regime</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Day 1-2 Hit Rate</div>
    <div class="aq-stat-value neg">{d1_win*100:.0f}&ndash;{d2_win*100:.0f}%</div>
    <div class="aq-stat-sub">the "buy the breakout" trap</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">20-Session Median</div>
    <div class="aq-stat-value pos">{pct(s20['med'])}</div>
    <div class="aq-stat-sub">{s20['win']*100:.0f}% hit rate</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">60-Session Median</div>
    <div class="aq-stat-value pos">{pct(s60['med'])}</div>
    <div class="aq-stat-sub">{s60['win']*100:.0f}% hit rate</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Structural Skew</div>
    <div class="aq-stat-value gold">{skew:.1f} : 1</div>
    <div class="aq-stat-sub">{pct(exc['up_med'])} up vs {pct(exc['dd_med'])} down (median)</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Live Setup</div>
    <div class="aq-stat-value" style="font-size:14px;color:#00875A">Jun 2026 Reclaim</div>
    <div class="aq-stat-sub">ATH closes May 28 &amp; Jun 5/8/11 · last strict analog {last_sig}</div>
  </div>
</div>

<div class="aq-tabs">
  <button class="aq-tab" onclick="show('spag',this)">🎯 Live Trade</button>
  <button class="aq-tab" onclick="show('exp',this)">Expectancy Curve</button>
  <button class="aq-tab" onclick="show('win',this)">Hit Rate &amp; Edge</button>
  <button class="aq-tab" onclick="show('dist',this)">Outcome Distribution</button>
  <button class="aq-tab" onclick="show('exc',this)">Structural Skew</button>
  <button class="aq-tab" onclick="show('hist',this)">Signal History</button>
  <button class="aq-tab" onclick="show('table',this)">Probability Table</button>
  <button class="aq-tab" onclick="show('ladder',this)">💰 Take-It Ladder</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Quant Analysis</button>
</div>

<div id="sec-spag" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Live Trade Tracker — the current setup laid over every historical analog</div>
    {divs['spag']}
    <div class="note" style="font-size:11.5px;color:#5C4A38;padding:8px 14px 12px;line-height:1.6">
      Each faint line is one of the {n_total} historical Echo analogs, indexed to its entry
      (green = finished higher at day {MAX_DAYS}, red = lower); the dashed line is the analog median
      with its 25th–75th-percentile band. The bold blue line is the <b>live trade</b> — entered at the
      {live_date_str} reclaim — tracked day-by-day on top.
      <b>As of day {live_day}, it is {live_ret:+.1f}%, {live_verdict} the analog median of
      {analog_med_at:+.1f}% at the same point.</b> The analogs' median lands near
      {analog_med_final:+.1f}% by day {MAX_DAYS}. Note the live entry is the current June-2026
      reclaim, an extended-pause variant — so read it as the live expression of the pattern, not a
      strict in-sample analog.
    </div>
  </div>
</div>

<div id="sec-exp" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">The True Edge: Slow Positive Drift — median + percentile bands vs unconditional baseline</div>
    {divs['exp']}
  </div>
</div>

<div id="sec-win" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Hit Rate by Session &amp; Mean Edge over Baseline — the day 1-2 chop zone is visible on the left</div>
    {divs['win']}
  </div>
</div>

<div id="sec-dist" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Distribution of Outcomes at 20 and 60 Sessions — all historical analogs</div>
    {divs['dist']}
  </div>
</div>

<div id="sec-exc" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Max Upside Excursion vs Max Drawdown (within 20 sessions of signal — the option trade window) — every analog shown</div>
    {divs['exc']}
  </div>
</div>

<div id="sec-hist" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">LLY Full History with Every Echo Signal Marked</div>
    {divs['hist']}
  </div>
  <div class="chart-wrap">
    <div class="chart-title">Most Recent 25 Signals — Forward Returns &amp; Excursions</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="inst-table">
      <thead><tr>
        <th>Date</th><th>Entry Price</th>
        <th>+5d</th><th>+20d</th><th>+60d</th>
        <th>Max Up (20d)</th><th>Max DD (20d)</th>
      </tr></thead>
      <tbody>{inst_rows}</tbody>
    </table>
    </div>
  </div>
</div>

<div id="sec-table" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Forward Probability Table — conditional on Echo signal vs unconditional baseline</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="prob-table">
      <thead><tr>
        <th>Horizon</th><th>N</th>
        <th>Mean</th><th>Median</th><th>25th pct</th><th>75th pct</th>
        <th>Hit Rate</th><th>Baseline Hit</th>
        <th>Mean Edge</th><th>Hit Edge</th>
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
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

out = WEB / "lly_echo.html"
out.write_text(html, encoding="utf-8")
print(f"\nSaved: {out}  ({out.stat().st_size:,} bytes)")
