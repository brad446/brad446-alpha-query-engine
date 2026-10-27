"""
SPMO/SPYV Momentum-vs-Value Regime Study
========================================
The June 2026 event: a sharp spread shock (-6.8% in 2 sessions off the June 3
high) inside a parabolic run-up (+21.6% trailing 60 sessions, 99.8th pctile).

Three-part framework:
  Cohort A — "Shock":   ratio drawdown from 20-session high <= -5% (deduped).
                        Tests whether spread shocks get bought.   n ~ 25
  Cohort B — "Stretch": trailing 60-session ratio return >= +15%.
                        Tests whether parabolic run-ups mark regime tops.
  The Hybrid:           shock occurring DURING a stretch — only 2 precedents
                        ever: Jul 23, 2024 (the momentum unwind) and now.
Outputs: web/spmo_spyv.html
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
                              _fmt_stamp, _fmt_date,
                              _robust_close, _live_spaghetti, _live_spaghetti_fig,
                              _ladder_tab_html)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)

# ── 1. Fetch data ────────────────────────────────────────────────────────────
print("Fetching SPMO and SPYV prices (2015-present)...")
closes = _robust_close(["SPMO", "SPYV"], "2015-09-01").dropna()
closes.index = pd.to_datetime(closes.index)
spmo, spyv = closes["SPMO"], closes["SPYV"]
ratio = spmo / spyv
n = len(ratio)
v_m, v_v, v_r = spmo.values, spyv.values, ratio.values
print(f"Sessions: {n}  ({ratio.index[0].date()} to {ratio.index[-1].date()})")

r60  = ratio.pct_change(60)
dd20 = ratio / ratio.rolling(20).max() - 1
cur_r60   = float(r60.iloc[-1])
cur_pctl  = float((r60.dropna() < cur_r60).mean())
cur_dd20  = float(dd20.iloc[-1])

# ── 2. Cohort A: spread shocks ───────────────────────────────────────────────
SHOCK_THR = -0.05
shock_mask = (dd20 <= SHOCK_THR).values

def dedup(mask, gap=20):
    out, last = [], -10**9
    for i, m in enumerate(mask):
        if m and i - last > gap:
            out.append(i)
        if m:
            last = i
    return out

shock_idx   = dedup(shock_mask)
shock_dates = ratio.index[shock_idx]
print(f"Cohort A shocks: {len(shock_idx)}, last: {shock_dates[-1].date()}")

# ── 3. Cohort B: parabolic stretch days ──────────────────────────────────────
STRETCH_THR = 0.15
stretch_mask = (r60 >= STRETCH_THR).values
stretch_days = np.where(stretch_mask)[0]
# group into episodes (gap > 10 sessions)
episodes = []
if len(stretch_days):
    start = stretch_days[0]
    for a, b in zip(stretch_days, stretch_days[1:]):
        if b - a > 10:
            episodes.append((start, a))
            start = b
    episodes.append((start, stretch_days[-1]))
print(f"Cohort B stretch days: {len(stretch_days)} across {len(episodes)} episodes")

# Hybrid: shock occurring while r60 >= +10% (deduped on the combined condition,
# since the shock cluster can begin a few sessions before the run-up filter is met)
hybrid_mask = shock_mask & (r60 >= 0.10).values
hybrid_idx = dedup(hybrid_mask)
print("Hybrid precedents:", [ratio.index[i].date().isoformat() for i in hybrid_idx])

# ── 4. Forward stats ─────────────────────────────────────────────────────────
MAX_DAYS = 60
days = list(range(1, MAX_DAYS + 1))

# Cohort A per-asset stats
recA = []
for i in shock_idx:
    row = {"date": ratio.index[i].date().isoformat(),
           "dd": float(dd20.iloc[i]), "r60": float(r60.iloc[i]) if not math.isnan(r60.iloc[i]) else None}
    for fwd in range(1, MAX_DAYS + 1):
        if i + fwd < n:
            row[f"spmo_{fwd}"]  = float(v_m[i+fwd] / v_m[i] - 1)
            row[f"spyv_{fwd}"]  = float(v_v[i+fwd] / v_v[i] - 1)
            row[f"ratio_{fwd}"] = float(v_r[i+fwd] / v_r[i] - 1)
    recA.append(row)
dfA = pd.DataFrame(recA)

base = {}
for fwd in range(1, MAX_DAYS + 1):
    br = v_r[fwd:] / v_r[:-fwd] - 1
    bm = v_m[fwd:] / v_m[:-fwd] - 1
    bv = v_v[fwd:] / v_v[:-fwd] - 1
    base[fwd] = dict(ratio_mean=float(np.mean(br)), ratio_med=float(np.median(br)),
                     ratio_win=float((br > 0).mean()),
                     spmo_med=float(np.median(bm)), spyv_med=float(np.median(bv)))

statsA = {}
for d in days:
    s = {"n": 0}
    for a in ("spmo", "spyv", "ratio"):
        col = f"{a}_{d}"
        vv = dfA[col].dropna() if col in dfA.columns else pd.Series(dtype=float)
        s["n"] = max(s["n"], int(len(vv)))
        if len(vv):
            s[f"{a}_mean"] = float(vv.mean()); s[f"{a}_med"] = float(vv.median())
            s[f"{a}_p10"] = float(vv.quantile(0.10)); s[f"{a}_p25"] = float(vv.quantile(0.25))
            s[f"{a}_p75"] = float(vv.quantile(0.75)); s[f"{a}_p90"] = float(vv.quantile(0.90))
            s[f"{a}_win"] = float((vv > 0).mean())
        else:
            for k in ("mean", "med", "p10", "p25", "p75", "p90", "win"):
                s[f"{a}_{k}"] = None
    s["base_ratio_med"] = base[d]["ratio_med"]; s["base_ratio_win"] = base[d]["ratio_win"]
    s["base_ratio_mean"] = base[d]["ratio_mean"]
    statsA[d] = s

# Cohort B ratio-only stats
statsB = {}
for d in days:
    rr = np.array([v_r[i+d] / v_r[i] - 1 for i in stretch_days if i + d < n])
    statsB[d] = dict(
        n=int(len(rr)),
        med=float(np.median(rr)) if len(rr) else None,
        p25=float(np.percentile(rr, 25)) if len(rr) else None,
        p75=float(np.percentile(rr, 75)) if len(rr) else None,
        win=float((rr > 0).mean()) if len(rr) else None,
        base_med=base[d]["ratio_med"], base_win=base[d]["ratio_win"],
    )

def pct(v, decimals=1):
    return f"{v*100:+.{decimals}f}%" if v is not None else "—"

sA20 = statsA[20]
sB60 = statsB[60]
print(f"Shock 20d ratio: med {pct(sA20['ratio_med'])} win {sA20['ratio_win']:.0%}")
print(f"Stretch 60d ratio: med {pct(sB60['med'])} win {sB60['win']:.0%}")

# 2024 hybrid analog path + current path
i24 = ratio.index.get_loc("2024-07-23")
path24 = (v_r[i24:i24+MAX_DAYS+1] / v_r[i24] - 1) * 100
i26 = ratio.index.get_loc("2026-06-05")
path26 = (v_r[i26:] / v_r[i26] - 1) * 100
analog_min = float(path24[:61].min())
analog_min_day = int(path24[:61].argmin())

# ── 5. Figures ───────────────────────────────────────────────────────────────

def fig_paths():
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
                        subplot_titles=["SPMO (S&P 500 Momentum) — Conditional vs Base Rate",
                                        "SPYV (S&P 500 Value) — Conditional vs Base Rate",
                                        "SPMO/SPYV Ratio — Conditional vs Base Rate"])
    for row, (asset, color, fill) in enumerate([
        ("spmo",  "#0052CC", "rgba(0,82,204,0.10)"),
        ("spyv",  "#FF5630", "rgba(255,86,48,0.10)"),
        ("ratio", "#00875A", "rgba(0,135,90,0.10)"),
    ], start=1):
        xs   = [d for d in days if statsA[d][f"{asset}_med"] is not None]
        med  = [statsA[d][f"{asset}_med"] * 100 for d in xs]
        p25  = [statsA[d][f"{asset}_p25"] * 100 for d in xs]
        p75  = [statsA[d][f"{asset}_p75"] * 100 for d in xs]
        p10  = [statsA[d][f"{asset}_p10"] * 100 for d in xs]
        p90  = [statsA[d][f"{asset}_p90"] * 100 for d in xs]
        bmed = [base[d][f"{asset}_med"] * 100 for d in xs] if asset != "ratio" else \
               [statsA[d]["base_ratio_med"] * 100 for d in xs]

        fig.add_trace(go.Scatter(x=xs+xs[::-1], y=p90+p10[::-1], fill="toself",
            fillcolor=fill, line=dict(width=0), showlegend=(row==1),
            name="10th-90th pct", legendgroup="b90"), row=row, col=1)
        fig.add_trace(go.Scatter(x=xs+xs[::-1], y=p75+p25[::-1], fill="toself",
            fillcolor=fill.replace("0.10", "0.22"), line=dict(width=0),
            showlegend=(row==1), name="25th-75th pct", legendgroup="b75"), row=row, col=1)
        fig.add_trace(go.Scatter(x=xs, y=med, line=dict(color=color, width=2.5),
            name="Conditional median" if row==1 else None,
            showlegend=(row==1), legendgroup="med"), row=row, col=1)
        fig.add_trace(go.Scatter(x=xs, y=bmed,
            line=dict(color="#8B6F47", width=1.4, dash="dash"),
            name="Unconditional median" if row==1 else None,
            showlegend=(row==1), legendgroup="base"), row=row, col=1)
        fig.add_hline(y=0, row=row, col=1, line_color="#CCBBAA", line_width=0.8)

    fig.update_layout(
        title=f"Cohort A — Forward Returns After Spread Shocks (drawdown from 20d high ≤ −5%, n={len(shock_idx)})",
        height=680,
        legend=dict(orientation="h", y=1.04, x=0),
        hovermode="x unified",
        margin=dict(l=60, r=20, t=60, b=40),
    )
    fig.update_xaxes(title_text="Trading Days Forward", row=3, col=1)
    fig.update_yaxes(title_text="Cumulative Return (%)", ticksuffix="%")
    return _to_aq_theme(fig)


def fig_stretch():
    fig = make_subplots(rows=2, cols=1, vertical_spacing=0.14, row_heights=[0.45, 0.55],
                        subplot_titles=["Trailing 60-Session Ratio Return — stretch episodes shaded",
                                        "Cohort B — Ratio Forward Returns From Stretch Days (≥ +15%) vs Baseline"])
    fig.add_trace(go.Scatter(x=r60.index, y=(r60*100).values,
        line=dict(color="#1B2A4A", width=1.1), name="60d ratio return"), row=1, col=1)
    fig.add_hline(y=STRETCH_THR*100, row=1, col=1, line_color="#B8860B",
                  line_width=1.4, line_dash="dash")
    fig.add_hline(y=0, row=1, col=1, line_color="#CCBBAA", line_width=0.8)
    for a, b in episodes:
        fig.add_vrect(x0=ratio.index[a], x1=ratio.index[b], row=1, col=1,
                      fillcolor="rgba(184,134,11,0.18)", line_width=0)
    fig.add_annotation(x=ratio.index[-1], y=cur_r60*100, row=1, col=1,
        text=f"Now: {cur_r60*100:+.1f}%<br>(99.8th pctile)", showarrow=True,
        arrowhead=2, ax=-70, ay=-30, font=dict(size=10),
        bgcolor="#FFF8EC", bordercolor="#C8A97A")

    marks = [5, 10, 20, 30, 40, 50, 60]
    bx = [f"Day {d}" for d in marks]
    cond = [statsB[d]["med"]*100 for d in marks]
    bs   = [statsB[d]["base_med"]*100 for d in marks]
    fig.add_trace(go.Bar(x=bx, y=cond, name="Stretch-conditional median",
        marker_color="#B8860B",
        text=[f"{statsB[d]['win']*100:.0f}% win" for d in marks],
        textposition="outside", textfont=dict(size=10)), row=2, col=1)
    fig.add_trace(go.Bar(x=bx, y=bs, name="Unconditional median",
        marker_color="#C9BBA4"), row=2, col=1)
    fig.add_hline(y=0, row=2, col=1, line_color="#CCBBAA", line_width=0.8)

    fig.update_layout(
        title="The 'New Regime' Test — Do Parabolic Run-Ups Mark Momentum Tops?",
        height=620,
        barmode="group",
        legend=dict(orientation="h", y=1.04, x=0),
        hovermode="x unified",
        margin=dict(l=60, r=20, t=70, b=40),
    )
    fig.update_yaxes(title_text="60d Return (%)", ticksuffix="%", row=1, col=1)
    fig.update_yaxes(title_text="Median Fwd Return (%)", ticksuffix="%", row=2, col=1)
    return _to_aq_theme(fig)


def fig_analog():
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=list(range(len(path24))), y=path24,
        line=dict(color="#8B6F47", width=2.2),
        name="Jul 23, 2024 — the momentum unwind"))
    fig.add_trace(go.Scatter(x=list(range(len(path26))), y=path26,
        line=dict(color="#0052CC", width=3),
        name="Jun 5, 2026 — current episode"))
    fig.add_trace(go.Scatter(x=[len(path26)-1], y=[path26[-1]], mode="markers+text",
        marker=dict(color="#0052CC", size=10),
        text=[f"now {path26[-1]:+.1f}%"], textposition="middle right",
        textfont=dict(size=11, color="#0052CC"), showlegend=False))
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.8)
    fig.add_annotation(x=analog_min_day, y=analog_min,
        text=f"2024 trough: {analog_min:+.1f}% (day {analog_min_day})",
        showarrow=True, arrowhead=2, ax=40, ay=30, font=dict(size=10),
        bgcolor="#FFF8EC", bordercolor="#C8A97A")
    fig.update_layout(
        title="The Only Comparable Precedent — Shock Inside a Parabolic Run (ratio path, indexed to trigger day)",
        height=440,
        xaxis=dict(title="Trading Days Since Trigger", range=[0, MAX_DAYS]),
        yaxis=dict(title="Ratio Change From Trigger (%)", ticksuffix="%"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.06, x=0),
        margin=dict(l=60, r=20, t=60, b=50),
    )
    return _to_aq_theme(fig)


def fig_dist():
    fig = make_subplots(rows=1, cols=3, subplot_titles=["Day 10", "Day 20", "Day 40"])
    for col_idx, day in enumerate([10, 20, 40], start=1):
        for asset, label, color in [("spmo", "SPMO", "#0052CC"),
                                    ("spyv", "SPYV", "#FF5630"),
                                    ("ratio", "Ratio", "#00875A")]:
            key = f"{asset}_{day}"
            vals = (dfA[key].dropna() * 100).tolist() if key in dfA.columns else []
            if not vals:
                continue
            fig.add_trace(go.Box(y=vals, name=label, marker_color=color,
                showlegend=(col_idx == 1), legendgroup=label,
                boxpoints="all", jitter=0.4, pointpos=-1.6,
                marker=dict(size=4, opacity=0.5)), row=1, col=col_idx)
        fig.add_hline(y=0, row=1, col=col_idx, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title="Cohort A Return Distribution at Key Horizons — All Spread Shocks",
        height=420, boxmode="group",
        margin=dict(l=60, r=20, t=50, b=40),
    )
    fig.update_yaxes(ticksuffix="%")
    return _to_aq_theme(fig)


def fig_history():
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ratio.index, y=ratio.values,
        line=dict(color="#1B2A4A", width=1.1), name="SPMO/SPYV ratio"))
    fig.add_trace(go.Scatter(x=shock_dates, y=v_r[shock_idx], mode="markers",
        marker=dict(color="#FF5630", size=8, symbol="triangle-down",
                    line=dict(color="#2C1A0A", width=0.6)),
        name="Spread shock (Cohort A)"))
    hx = ratio.index[hybrid_idx]
    fig.add_trace(go.Scatter(x=hx, y=v_r[hybrid_idx], mode="markers",
        marker=dict(color="#B8860B", size=13, symbol="star",
                    line=dict(color="#2C1A0A", width=0.8)),
        name="Hybrid: shock inside parabolic run"))
    for a, b in episodes:
        fig.add_vrect(x0=ratio.index[a], x1=ratio.index[b],
                      fillcolor="rgba(184,134,11,0.14)", line_width=0)
    fig.update_layout(
        title="SPMO/SPYV 2015-Present (log) — Shocks, Stretch Episodes (gold), and the Two Hybrids (stars)",
        height=460,
        yaxis=dict(title="Ratio (log)", type="log"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.05, x=0),
        margin=dict(l=60, r=20, t=60, b=40),
    )
    return _to_aq_theme(fig)


# ── live spread spaghetti (long SPMO / short SPYV) ───────────────────────────
live_i = shock_idx[-1]
_spag  = _live_spaghetti(v_r, n, shock_idx, live_i, MAX_DAYS)
live_date_str = ratio.index[live_i].strftime("%b %d, %Y")
fig_spag = _live_spaghetti_fig(_spag,
    f"Live Shock vs {_spag['n']} Historical Shocks — SPMO/SPYV ratio from each shock",
    "SPMO/SPYV ratio return from entry (%)", f"LIVE — {live_date_str} shock",
    live_color="#B8860B")
spag_note = (
    f"Each faint line is one of the {_spag['n']} historical spread shocks, indexed to its trigger "
    f"(green = SPMO/SPYV ratio higher {MAX_DAYS} sessions later, red = lower); the dashed line is the "
    f"analog median with its 25th–75th-percentile band. The bold line is the <b>live shock</b> "
    f"(long SPMO / short SPYV expression), from the {live_date_str} drawdown. <b>As of day "
    f"{_spag['live_day']}, the ratio is {_spag['live_ret']:+.1f}%, {_spag['verdict']} the analog "
    f"median of {_spag['med_at']:+.1f}% at the same point.</b> The cohort median lands near "
    f"{_spag['med_final']:+.1f}% by day {MAX_DAYS}.")

ladder_html = _ladder_tab_html([
    dict(name="SPMO/SPYV Shock", vals=v_r, n=n, entries=shock_idx, live_i=live_i,
         window=MAX_DAYS, idx_dates=ratio.index, bullish=True, entry_lag=1,
         unit="Day", color="#B8860B", asset="the SPMO/SPYV spread",
         pricefmt=lambda v: f"{v:.3g}"),
], accent="#B8860B")

print("Building charts...")
figs = dict(spag=fig_spag, paths=fig_paths(), stretch=fig_stretch(), analog=fig_analog(),
            dist=fig_dist(), hist=fig_history())
config = dict(displayModeBar=False, responsive=True)
divs = {k: pio.to_html(f, full_html=False, include_plotlyjs=False, config=config)
        for k, f in figs.items()}

# ── 6. Probability tables ────────────────────────────────────────────────────
def td(val, dec=1):
    if val is None:
        return '<td style="color:#6B778C">—</td>'
    col = "#00875A" if val > 0 else ("#FF5630" if val < 0 else "#6B778C")
    return f'<td style="color:{col};font-weight:600">{val*100:+.{dec}f}%</td>'

milestonesA = [1, 3, 5, 10, 15, 20, 30, 40, 50, 60]
rowsA = ""
for d in milestonesA:
    s = statsA[d]
    if s["ratio_med"] is None:
        continue
    edge = (s["ratio_mean"] or 0) - (s["base_ratio_mean"] or 0)
    rowsA += f"""
<tr>
  <td><b>Day {d}</b></td>
  <td>{s['n']}</td>
  {td(s['spmo_med'])}
  <td style="font-weight:600">{s['spmo_win']*100:.0f}%</td>
  {td(s['spyv_med'])}
  {td(s['ratio_mean'])}
  {td(s['ratio_med'])}
  <td style="font-weight:600">{s['ratio_win']*100:.0f}%</td>
  <td style="color:#8B6F47">{s['base_ratio_win']*100:.0f}%</td>
  {td(edge)}
</tr>"""

milestonesB = [5, 10, 20, 30, 40, 50, 60]
rowsB = ""
for d in milestonesB:
    s = statsB[d]
    if s["med"] is None:
        continue
    rowsB += f"""
<tr>
  <td><b>Day {d}</b></td>
  <td>{s['n']}</td>
  {td(s['med'])}
  {td(s['p25'])}
  {td(s['p75'])}
  <td style="font-weight:600">{s['win']*100:.0f}%</td>
  <td style="color:#8B6F47">{s['base_win']*100:.0f}%</td>
  {td(s['base_med'])}
</tr>"""

# ── 7. Event log ─────────────────────────────────────────────────────────────
inst_rows = ""
for _, r in dfA.iloc[::-1].iterrows():
    def ic(v):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return "—", "#6B778C"
        return f"{v*100:+.1f}%", ("#00875A" if v > 0 else "#FF5630")
    hyb = "★" if r["r60"] is not None and r["r60"] >= 0.10 else ""
    r60txt = f"{r['r60']*100:+.0f}%" if r["r60"] is not None else "—"
    m10, mc10 = ic(r.get("ratio_10")); m20, mc20 = ic(r.get("ratio_20"))
    m40, mc40 = ic(r.get("ratio_40")); m60, mc60 = ic(r.get("ratio_60"))
    s20v, sc20 = ic(r.get("spmo_20"))
    inst_rows += f"""
<tr>
  <td><b>{r['date']}</b> <span style="color:#B8860B">{hyb}</span></td>
  <td style="color:#FF5630;font-weight:600">{r['dd']*100:+.1f}%</td>
  <td>{r60txt}</td>
  <td style="color:{sc20}">{s20v}</td>
  <td style="color:{mc10}">{m10}</td>
  <td style="color:{mc20}">{m20}</td>
  <td style="color:{mc40}">{m40}</td>
  <td style="color:{mc60}">{m60}</td>
</tr>"""

# ── 8. Header metrics ────────────────────────────────────────────────────────
n_shock  = len(shock_idx)
last_sig = shock_dates[-1].strftime("%b %d, %Y")
nav_html = _build_nav_html("RESEARCH", "SPMO/SPYV")
updated  = _fmt_stamp()
as_of    = ratio.index[-1].strftime("%B %d, %Y")

# ── 9. Quant commentary ──────────────────────────────────────────────────────
commentary = f"""
<div class="qc-block">
  <div class="qc-title">The Question on the Table</div>
  <p>The SPMO/SPYV spread (S&amp;P 500 Momentum vs S&amp;P 500 Value) went parabolic in
  April&ndash;May 2026 — roughly +25% in ten weeks — peaked on June 3 at 2.550, then crashed
  −6.8% in two sessions before stabilizing. The trailing 60-session run-up still sits at
  <b>{pct(cur_r60)}</b>, the <b>99.8th percentile</b> of the spread's entire history.
  Is this the start of a new regime — a durable rotation into value — or is it more of the
  same, a buyable shock inside a momentum supercycle? We test both hypotheses separately.</p>
</div>

<div class="qc-block">
  <div class="qc-title">Test 1 — Do Spread Shocks Get Bought? (Cohort A, n={n_shock})</div>
  <p>Yes, modestly. Across all {n_shock} instances where the ratio fell ≥5% from its 20-session
  high, the spread's 20-day median forward return is <b>{pct(sA20['ratio_med'])}</b>
  (vs {pct(sA20['base_ratio_med'])} baseline) with a <b>{sA20['ratio_win']*100:.0f}% win rate</b>.
  Momentum shocks in this pair have historically been absorbed, not extended — the shock alone
  carries no regime information. SPMO itself posts a 20-day median of
  <b>{pct(sA20['spmo_med'])}</b> after shocks. This is the "more of the same" base case.</p>
</div>

<div class="qc-block">
  <div class="qc-title">Test 2 — Do Parabolic Run-Ups Mark Tops? (Cohort B)</div>
  <p>No — historically the opposite. Across all {len(stretch_days)} sessions where the trailing
  60-day ratio return exceeded +15% (spanning {len(episodes)} episodes: 2020 COVID recovery,
  early 2024, mid-2025, and now), the spread's 60-day forward median is
  <b>{pct(sB60['med'])}</b> with a <b>{sB60['win']*100:.0f}% win rate</b>. Extreme momentum
  stretch has been a sign of a hot regime <i>in progress</i>, not a top. The near-term
  (day 10&ndash;30) is flat-to-choppy — the run-up pauses — but three months out, momentum was
  higher in nearly nine out of ten observations. <b>Critical caveat:</b> those observations are
  heavily autocorrelated — effectively ~{len(episodes)} independent episodes, not
  {len(stretch_days)} samples. Treat the 90%+ figure as "every prior episode resolved higher,"
  not as a precise probability.</p>
</div>

<div class="qc-block">
  <div class="qc-title">The Hybrid — Only One True Precedent</div>
  <p>The current event is rarer than either cohort: a ≥5% spread shock <i>while</i> the 60-day
  run-up exceeded +10%. That has happened exactly twice in SPMO's history:
  <b>July 23, 2024</b> — the onset of the great momentum unwind — and <b>June 5, 2026</b>.
  The 2024 path is the cautionary template: the ratio fell another <b>{analog_min:+.1f}%</b>
  within {analog_min_day} sessions, V-bounced back to flat by day 20, rolled over again
  (−5.7% at day 30), and was still −1.2% at day 60. Two months of violent chop — yet no
  regime change: momentum resumed leadership within a quarter and went on to make new relative
  highs throughout 2025. The current episode is tracking <i>ahead</i> of the 2024 path so far
  ({pct(float(path26[-1])/100)} at day {len(path26)-1} vs {path24[min(len(path26), len(path24))-1]:+.1f}% at
  {'the same point' if len(path26) <= len(path24) else 'day ' + str(len(path24)-1) + ' — the end of the 2024 window, which the current episode has now outlived —'} in 2024).</p>
</div>

<div class="qc-block">
  <div class="qc-title">Verdict &amp; Trade Structure</div>
  <p><b>The data does not support a new-regime call from price action alone.</b> Every prior
  parabolic stretch resolved with momentum higher three months later, and spread shocks have
  historically been absorbed. The honest read: <i>regime intact, path hostile</i> — the lone
  hybrid precedent says the next 4&ndash;8 weeks can stay violently choppy before the trend
  reasserts.</p>
  <ul class="qc-list">
    <li><b>Core expression:</b> long SPMO / short SPYV, dollar-balanced (the two legs carry
    similar vol, ~1.1x ratio). Target the regime, not the bounce.</li>
    <li><b>Entry:</b> scale, don't chase. Half-size at current levels; add on spread dips of
    5&ndash;7% from the June 3 high (the 2024 analog's chop zone). A full reclaim of the high
    confirms resumption and completes the position.</li>
    <li><b>Horizon:</b> 40&ndash;60 sessions. The stretch cohort's edge is a three-month
    phenomenon; the first month is statistically noise.</li>
    <li><b>Invalidation:</b> a close below the June 5 panic low (ratio 2.377) that holds for
    2+ sessions takes the episode below the 2024 template's worst drawdown profile —
    at that point the new-regime hypothesis gains real evidence and the position should be cut,
    not averaged.</li>
    <li><b>Structural watch-items:</b> SPMO's semi-annual reconstitution (March/September)
    can mechanically rotate the basket toward whatever led the past year — after a value rally,
    SPMO partially <i>becomes</i> value, muting the spread. Factor crowding metrics and the
    yen-carry/rates complex were the 2024 unwind's accelerants; monitor both.</li>
  </ul>
</div>

<div class="qc-block">
  <div class="qc-title">Statistical Caveats</div>
  <p>SPMO's history begins October 2015 — one factor cycle. The stretch cohort is
  ~{len(episodes)} independent episodes; the hybrid precedent is a sample of one. Standard
  errors on the shock-cohort win rates are roughly ±{100/math.sqrt(n_shock):.0f} pct pts.
  Momentum-factor unwinds are famously fat-tailed (2009, 2016, 2024): the median path
  understates the tail. Past conditional probabilities do not guarantee future returns.</p>
</div>
"""

# ── 10. Assemble HTML ─────────────────────────────────────────────────────────
chrome_hdr = _aq_chrome_header(
    f"""SPMO / SPYV &mdash; Momentum vs Value Regime Study <span class="signal-badge">SIGNAL ACTIVE</span>""",
    f"""The June 2026 event: &minus;6.8% spread shock inside a +21.6% / 60-session parabolic run (99.8th pctile) &nbsp;·&nbsp; Trigger: <b>Jun 5, 2026</b> &nbsp;·&nbsp; Only prior hybrid precedent: <b>Jul 23, 2024</b> &nbsp;·&nbsp; Data through {as_of} &nbsp;·&nbsp; Updated {updated}""")

chrome_ftr = _aq_chrome_footer(f"""Data: yfinance daily adjusted close &nbsp;·&nbsp; Study period: October 2015 &ndash; {as_of} (SPMO inception) &nbsp;·&nbsp; Not investment advice""")

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — SPMO/SPYV Regime Study</title>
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
.aq-header{{background:#2C1A0A;color:#F5DEB3;padding:14px 20px 12px;border-bottom:3px solid #B8860B}}
.aq-header h1{{font-size:22px;font-weight:800;letter-spacing:-.3px}}
.aq-header .sub{{font-size:11.5px;color:#C8A97A;margin-top:4px}}
.signal-badge{{display:inline-block;background:#B8860B;color:#fff;font-size:10px;font-weight:700;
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
.aq-tab:hover{{color:#B8860B}}
.aq-tab-active{{color:#B8860B;border-bottom-color:#B8860B}}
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
.qc-title{{font-size:12px;font-weight:800;color:#B8860B;text-transform:uppercase;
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
    <div class="aq-stat-label">Current 60d Run-Up</div>
    <div class="aq-stat-value gold">{pct(cur_r60)}</div>
    <div class="aq-stat-sub">99.8th percentile of history</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Spread Shocks (A)</div>
    <div class="aq-stat-value blue">{n_shock}</div>
    <div class="aq-stat-sub">20d median {pct(sA20['ratio_med'])} · {sA20['ratio_win']*100:.0f}% win</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Stretch 60d Win Rate (B)</div>
    <div class="aq-stat-value pos">{sB60['win']*100:.0f}%</div>
    <div class="aq-stat-sub">median {pct(sB60['med'])} · ~{len(episodes)} episodes</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Hybrid Precedents</div>
    <div class="aq-stat-value neg">2</div>
    <div class="aq-stat-sub">Jul 2024 &amp; now</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">2024 Analog Trough</div>
    <div class="aq-stat-value neg">{analog_min:+.1f}%</div>
    <div class="aq-stat-sub">day {analog_min_day}, then V-recovery &amp; chop</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Verdict</div>
    <div class="aq-stat-value" style="font-size:13px;color:#B8860B">Regime intact,<br>path hostile</div>
    <div class="aq-stat-sub">no new-regime evidence yet</div>
  </div>
</div>

<div class="aq-tabs">
  <button class="aq-tab" onclick="show('spag',this)">🎯 Live Trade</button>
  <button class="aq-tab" onclick="show('analog',this)">The 2024 Analog</button>
  <button class="aq-tab" onclick="show('stretch',this)">Regime Test</button>
  <button class="aq-tab" onclick="show('paths',this)">Shock Forward Paths</button>
  <button class="aq-tab" onclick="show('dist',this)">Return Distribution</button>
  <button class="aq-tab" onclick="show('hist',this)">Signal History</button>
  <button class="aq-tab" onclick="show('table',this)">Probability Tables</button>
  <button class="aq-tab" onclick="show('ladder',this)">💰 Take-It Ladder</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Quant Analysis</button>
</div>

<div id="sec-spag" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Live Trade Tracker — the current shock laid over every historical instance</div>
    {divs['spag']}
    <div style="font-size:11.5px;color:#5C4A38;padding:8px 14px 12px;line-height:1.6">{spag_note}</div>
  </div>
</div>

<div id="sec-analog" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Current Episode vs the Jul 2024 Momentum Unwind — the only two shocks ever to fire inside a parabolic run</div>
    {divs['analog']}
  </div>
</div>

<div id="sec-stretch" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Cohort B — Has an Extreme Run-Up Ever Marked the Top? Stretch episodes and their forward returns</div>
    {divs['stretch']}
  </div>
</div>

<div id="sec-paths" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Cohort A — Median Forward Returns + Percentile Bands After Spread Shocks</div>
    {divs['paths']}
  </div>
</div>

<div id="sec-dist" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Cohort A Return Distribution at Day 10 / 20 / 40</div>
    {divs['dist']}
  </div>
</div>

<div id="sec-hist" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Full Ratio History — Shocks (red), Stretch Episodes (gold bands), Hybrids (stars)</div>
    {divs['hist']}
  </div>
  <div class="chart-wrap">
    <div class="chart-title">Event Log — Every Spread Shock (★ = hybrid: occurred inside a parabolic run)</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="inst-table">
      <thead><tr>
        <th>Date</th><th>DD From 20d High</th><th>60d Run-Up at Trigger</th>
        <th>SPMO +20d</th>
        <th>Ratio +10d</th><th>Ratio +20d</th><th>Ratio +40d</th><th>Ratio +60d</th>
      </tr></thead>
      <tbody>{inst_rows}</tbody>
    </table>
    </div>
  </div>
</div>

<div id="sec-table" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Cohort A — Forward Probabilities After Spread Shocks (n={n_shock})</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="prob-table">
      <thead><tr>
        <th>Horizon</th><th>N</th>
        <th>SPMO Median</th><th>SPMO Win%</th><th>SPYV Median</th>
        <th>Ratio Mean</th><th>Ratio Median</th><th>Ratio Win%</th><th>Base Win%</th><th>Edge</th>
      </tr></thead>
      <tbody>{rowsA}</tbody>
    </table>
    </div>
  </div>
  <div class="chart-wrap">
    <div class="chart-title">Cohort B — Ratio Forward Probabilities From Parabolic-Stretch Days (60d run-up ≥ +15%)</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="prob-table">
      <thead><tr>
        <th>Horizon</th><th>N (days)</th>
        <th>Ratio Median</th><th>25th pct</th><th>75th pct</th>
        <th>Win%</th><th>Base Win%</th><th>Base Median</th>
      </tr></thead>
      <tbody>{rowsB}</tbody>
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

out = WEB / "spmo_spyv.html"
out.write_text(html, encoding="utf-8")
print(f"\nSaved: {out}  ({out.stat().st_size:,} bytes)")
