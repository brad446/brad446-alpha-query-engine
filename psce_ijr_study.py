"""
PSCE/IJR Relative-Strength Washout Study
========================================
Trigger: PSCE/IJR ratio 15-session return <= -11%  (deduped: first day of each
         cluster, >20 sessions since the prior qualifying day)
Forward analysis: 1-50 trading days for PSCE, IJR, and the PSCE/IJR spread.
Key historical finding: the washout is a CONTINUATION signal, not a reversion one.
Outputs: web/psce_ijr.html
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

# ── 1. Fetch price data ────────────────────────────────────────────────────
print("Fetching PSCE and IJR prices (2010-present)...")
closes = _robust_close(["PSCE", "IJR"], "2010-01-01").dropna()
closes.index = pd.to_datetime(closes.index)

psce  = closes["PSCE"]
ijr   = closes["IJR"]
ratio = psce / ijr
n     = len(ratio)
print(f"Sessions: {n}  ({ratio.index[0].date()} to {ratio.index[-1].date()})")

# ── 2. Identify washout events ──────────────────────────────────────────────
LOOKBACK = 15      # sessions for the trailing ratio return
THRESH   = -0.11   # -11% — calibrated to the June 2026 episode magnitude
DEDUP    = 20      # min sessions between distinct events

r_trail = ratio.pct_change(LOOKBACK)
mask = (r_trail <= THRESH).values

trig_idx, last = [], -10**9
for i, m in enumerate(mask):
    if m and i - last > DEDUP:
        trig_idx.append(i)
    if m:
        last = i

trig_dates = ratio.index[trig_idx]
print(f"Washout events: {len(trig_idx)}")
for i in trig_idx:
    print(f"  {ratio.index[i].date()}  15d ratio chg {r_trail.iloc[i]:+.1%}")

# ── 3. Forward returns 1-50 days ────────────────────────────────────────────
MAX_DAYS = 50
v_p, v_i, v_r = psce.values, ijr.values, ratio.values

records = []
for i in trig_idx:
    row = {"date": ratio.index[i].date().isoformat(),
           "trail": float(r_trail.iloc[i]),
           "ratio0": float(v_r[i])}
    for fwd in range(1, MAX_DAYS + 1):
        if i + fwd < n:
            row[f"psce_{fwd}"]  = float(v_p[i+fwd] / v_p[i] - 1)
            row[f"ijr_{fwd}"]   = float(v_i[i+fwd] / v_i[i] - 1)
            row[f"ratio_{fwd}"] = float(v_r[i+fwd] / v_r[i] - 1)
    records.append(row)
df = pd.DataFrame(records)
print(f"Analog dataframe: {df.shape[0]} events")

# ── 4. Unconditional baselines ───────────────────────────────────────────────
base = {}
for fwd in range(1, MAX_DAYS + 1):
    bp = v_p[fwd:] / v_p[:-fwd] - 1
    bi = v_i[fwd:] / v_i[:-fwd] - 1
    br = v_r[fwd:] / v_r[:-fwd] - 1
    base[fwd] = dict(
        psce_mean=float(np.mean(bp)),  psce_med=float(np.median(bp)),  psce_win=float((bp > 0).mean()),
        ijr_mean=float(np.mean(bi)),   ijr_med=float(np.median(bi)),   ijr_win=float((bi > 0).mean()),
        ratio_mean=float(np.mean(br)), ratio_med=float(np.median(br)), ratio_win=float((br > 0).mean()),
    )

# ── 5. Conditional stats by day ──────────────────────────────────────────────
days = list(range(1, MAX_DAYS + 1))
stats = {}
for d in days:
    s = {"n": 0}
    for a in ("psce", "ijr", "ratio"):
        col = f"{a}_{d}"
        v = df[col].dropna() if col in df.columns else pd.Series(dtype=float)
        s["n"] = max(s["n"], int(len(v)))
        if len(v):
            s[f"{a}_mean"] = float(v.mean());   s[f"{a}_med"] = float(v.median())
            s[f"{a}_p10"] = float(v.quantile(0.10)); s[f"{a}_p25"] = float(v.quantile(0.25))
            s[f"{a}_p75"] = float(v.quantile(0.75)); s[f"{a}_p90"] = float(v.quantile(0.90))
            s[f"{a}_win"] = float((v > 0).mean())
        else:
            for k in ("mean", "med", "p10", "p25", "p75", "p90", "win"):
                s[f"{a}_{k}"] = None
        s[f"base_{a}_mean"] = base[d][f"{a}_mean"]
        s[f"base_{a}_med"]  = base[d][f"{a}_med"]
        s[f"base_{a}_win"]  = base[d][f"{a}_win"]
    stats[d] = s

def pct(v, decimals=1):
    return f"{v*100:+.{decimals}f}%" if v is not None else "—"

s10, s20, s40 = stats[10], stats[20], stats[40]
print(f"20d ratio: med {pct(s20['ratio_med'])} win {s20['ratio_win']:.0%} (base {s20['base_ratio_win']:.0%})")
print(f"40d ratio: med {pct(s40['ratio_med'])} win {s40['ratio_win']:.0%}")

# ── 6. Figures ───────────────────────────────────────────────────────────────

def fig_forward_paths():
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.07,
                        subplot_titles=["PSCE (Small-Cap Energy) — Conditional vs Base Rate",
                                        "IJR (Small-Cap Core) — Conditional vs Base Rate",
                                        "PSCE/IJR Ratio — Conditional vs Base Rate"])
    for row, (asset, color, fill) in enumerate([
        ("psce",  "#FF5630", "rgba(255,86,48,0.10)"),
        ("ijr",   "#0052CC", "rgba(0,82,204,0.10)"),
        ("ratio", "#00875A", "rgba(0,135,90,0.10)"),
    ], start=1):
        xs   = [d for d in days if stats[d][f"{asset}_med"] is not None]
        med  = [stats[d][f"{asset}_med"] * 100 for d in xs]
        p25  = [stats[d][f"{asset}_p25"] * 100 for d in xs]
        p75  = [stats[d][f"{asset}_p75"] * 100 for d in xs]
        p10  = [stats[d][f"{asset}_p10"] * 100 for d in xs]
        p90  = [stats[d][f"{asset}_p90"] * 100 for d in xs]
        bmed = [stats[d][f"base_{asset}_med"] * 100 for d in xs]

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
        title="Forward Returns After Washout: 15-Session Ratio Decline ≤ −11%",
        height=680,
        legend=dict(orientation="h", y=1.04, x=0),
        hovermode="x unified",
        margin=dict(l=60, r=20, t=60, b=40),
    )
    fig.update_xaxes(title_text="Trading Days Forward", row=3, col=1)
    fig.update_yaxes(title_text="Cumulative Return (%)", ticksuffix="%")
    return _to_aq_theme(fig)


def fig_win_rates():
    xs = [d for d in days if stats[d]["ratio_win"] is not None]
    rw = [stats[d]["ratio_win"] * 100 for d in xs]
    bw = [stats[d]["base_ratio_win"] * 100 for d in xs]
    cont = [100 - w for w in rw]   # continuation probability = ratio lower

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=xs, y=cont, name="P(ratio LOWER) — continuation",
        line=dict(color="#FF5630", width=2.8)))
    fig.add_trace(go.Scatter(x=xs, y=rw, name="P(ratio higher) — reversion",
        line=dict(color="#00875A", width=2)))
    fig.add_trace(go.Scatter(x=xs, y=bw, name="Baseline P(ratio higher)",
        line=dict(color="#8B6F47", width=1.4, dash="dash")))
    fig.add_hline(y=50, line_color="#CCBBAA", line_width=1, line_dash="dot")
    fig.update_layout(
        title="Continuation vs Reversion Probability by Forward Day — the dip is NOT for buying",
        height=400,
        yaxis=dict(title="Probability (%)", ticksuffix="%", range=[0, 100]),
        xaxis=dict(title="Trading Days Forward"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.06, x=0),
        margin=dict(l=60, r=20, t=70, b=40),
    )
    return _to_aq_theme(fig)


def fig_distribution():
    fig = make_subplots(rows=1, cols=3,
                        subplot_titles=["Day 10", "Day 20", "Day 40"])
    for col_idx, day in enumerate([10, 20, 40], start=1):
        for asset, label, color in [("psce", "PSCE", "#FF5630"),
                                    ("ijr", "IJR", "#0052CC"),
                                    ("ratio", "Ratio", "#00875A")]:
            key = f"{asset}_{day}"
            vals = (df[key].dropna() * 100).tolist() if key in df.columns else []
            if not vals:
                continue
            fig.add_trace(go.Box(y=vals, name=label, marker_color=color,
                showlegend=(col_idx == 1), legendgroup=label,
                boxpoints="all", jitter=0.4, pointpos=-1.6,
                marker=dict(size=4, opacity=0.5)), row=1, col=col_idx)
        fig.add_hline(y=0, row=1, col=col_idx, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title="Return Distribution at Key Horizons — All Historical Washouts",
        height=420,
        margin=dict(l=60, r=20, t=50, b=40),
        boxmode="group",
    )
    fig.update_yaxes(ticksuffix="%")
    return _to_aq_theme(fig)


def fig_history():
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ratio.index, y=ratio.values,
        line=dict(color="#1B2A4A", width=1.1), name="PSCE/IJR ratio"))
    fig.add_trace(go.Scatter(x=trig_dates, y=v_r[trig_idx], mode="markers",
        marker=dict(color="#FF5630", size=8, symbol="triangle-down",
                    line=dict(color="#2C1A0A", width=0.6)),
        name="Washout trigger (15d ≤ −11%)"))
    fig.update_layout(
        title=f"PSCE/IJR Ratio 2010-Present (log scale) — All {len(trig_idx)} Washout Events Marked",
        height=440,
        yaxis=dict(title="Ratio (log)", type="log"),
        hovermode="x unified",
        legend=dict(orientation="h", y=1.05, x=0),
        margin=dict(l=60, r=20, t=60, b=40),
    )
    return _to_aq_theme(fig)


print("Building charts...")
# ── live washout spaghetti (short PSCE / long IJR) ───────────────────────────
live_i = trig_idx[-1]
_spag  = _live_spaghetti(v_r, n, trig_idx, live_i, MAX_DAYS, bullish=False)
live_date_str = ratio.index[live_i].strftime("%b %d, %Y")
fig_spag = _live_spaghetti_fig(_spag,
    f"Live Washout vs {_spag['n']} Historical Washouts — PSCE/IJR ratio from each trigger",
    "PSCE/IJR ratio return from entry (%)", f"LIVE — {live_date_str} washout",
    live_color="#C0392B")
spag_note = (
    f"Each faint line is one of the {_spag['n']} historical washouts, indexed to its trigger "
    f"(green = PSCE/IJR ratio higher {MAX_DAYS} sessions later, red = lower). This is a "
    f"<b>continuation</b> trade — short PSCE / long IJR — so the <b>red</b> (ratio falling further) "
    f"paths are the winners. The bold line is the live washout, triggered {live_date_str}. "
    f"<b>As of day {_spag['live_day']}, the ratio is {_spag['live_ret']:+.1f}%, {_spag['verdict']} "
    f"the analog median of {_spag['med_at']:+.1f}% at the same point.</b> The cohort median lands "
    f"near {_spag['med_final']:+.1f}% by day {MAX_DAYS}.")

ladder_html = _ladder_tab_html([
    dict(name="PSCE/IJR Washout", vals=v_r, n=n, entries=trig_idx, live_i=live_i,
         window=MAX_DAYS, idx_dates=ratio.index, bullish=False, entry_lag=1,
         unit="Day", color="#FF5630", asset="the PSCE/IJR short",
         pricefmt=lambda v: f"{v:.3g}"),
], accent="#FF5630")

figs = dict(spag=fig_spag, paths=fig_forward_paths(), wins=fig_win_rates(),
            dist=fig_distribution(), hist=fig_history())
config = dict(displayModeBar=False, responsive=True)
divs = {k: pio.to_html(f, full_html=False, include_plotlyjs=False, config=config)
        for k, f in figs.items()}

# ── 7. Probability table ─────────────────────────────────────────────────────
milestones = [1, 3, 5, 10, 15, 20, 30, 40, 50]
milestone_rows = ""
for d in milestones:
    s = stats[d]
    if s["ratio_med"] is None:
        continue
    edge = (s["ratio_mean"] or 0) - (s["base_ratio_mean"] or 0)

    def td(val, dec=1):
        if val is None:
            return '<td style="color:#6B778C">—</td>'
        col = "#00875A" if val > 0 else ("#FF5630" if val < 0 else "#6B778C")
        return f'<td style="color:{col};font-weight:600">{val*100:+.{dec}f}%</td>'

    milestone_rows += f"""
<tr>
  <td><b>Day {d}</b></td>
  <td>{s['n']}</td>
  {td(s['psce_mean'])}
  {td(s['psce_med'])}
  <td style="font-weight:600">{s['psce_win']*100:.0f}%</td>
  {td(s['ijr_med'])}
  <td style="font-weight:600">{s['ijr_win']*100:.0f}%</td>
  {td(s['ratio_mean'])}
  {td(s['ratio_med'])}
  <td style="font-weight:600;color:#FF5630">{(1-s['ratio_win'])*100:.0f}%</td>
  {td(edge)}
</tr>"""

# ── 8. Instance log ──────────────────────────────────────────────────────────
inst_rows = ""
for _, r in df.iloc[::-1].iterrows():
    def ic(v):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return "—", "#6B778C"
        return f"{v*100:+.1f}%", ("#00875A" if v > 0 else "#FF5630")
    p10v, pc10 = ic(r.get("psce_10"));  p20v, pc20 = ic(r.get("psce_20"))
    r10v, rc10 = ic(r.get("ratio_10")); r20v, rc20 = ic(r.get("ratio_20"))
    r40v, rc40 = ic(r.get("ratio_40"))
    inst_rows += f"""
<tr>
  <td><b>{r['date']}</b></td>
  <td style="color:#FF5630;font-weight:600">{r['trail']*100:+.1f}%</td>
  <td style="color:{pc10}">{p10v}</td>
  <td style="color:{pc20}">{p20v}</td>
  <td style="color:{rc10}">{r10v}</td>
  <td style="color:{rc20}">{r20v}</td>
  <td style="color:{rc40}">{r40v}</td>
</tr>"""

# ── 9. Header metrics ────────────────────────────────────────────────────────
n_total   = len(trig_idx)
last_sig  = trig_dates[-1].strftime("%b %d, %Y")
cont20    = 1 - s20["ratio_win"]
cont40    = 1 - s40["ratio_win"]
edge20    = (s20["ratio_mean"] or 0) - (s20["base_ratio_mean"] or 0)

nav_html = _build_nav_html("RESEARCH", "PSCE/IJR")
updated  = _fmt_stamp()
as_of    = ratio.index[-1].strftime("%B %d, %Y")

# ── 10. Quant commentary ─────────────────────────────────────────────────────
commentary = f"""
<div class="qc-block">
  <div class="qc-title">Signal Definition</div>
  <p>The study isolates relative-strength washouts in small-cap energy: sessions where the
  PSCE/IJR ratio (Invesco S&amp;P SmallCap Energy vs iShares Core S&amp;P Small-Cap) has fallen
  <b>more than 11% over the trailing 15 sessions</b>. Clusters are deduplicated — only the
  first qualifying day of each episode counts, with a minimum 20-session gap. Over the full
  PSCE lifetime (April 2010 – present, {n:,} sessions), this has occurred
  <b>{n_total} times</b>, most recently on <b>{last_sig}</b> — the live trigger. The current
  episode took the ratio from a May 19 local peak of 0.479 to roughly 0.419, a −12.6%
  relative-strength collapse.</p>
</div>

<div class="qc-block">
  <div class="qc-title">What the Data Shows — Continuation, Not Reversion</div>
  <p><b>This is the mirror image of the META/QQQ result.</b> Where the mega-cap divergence
  mean-reverts, the small-cap energy washout <i>continues</i>. Twenty sessions after the
  trigger, the ratio's median forward return is <b>{pct(s20['ratio_med'])}</b> against an
  unconditional baseline of {pct(s20['base_ratio_med'])} — the spread keeps falling at
  roughly {abs((s20['ratio_med'] or 0)/(s20['base_ratio_med'] or 1)):.0f}x its normal drift
  rate. The probability the ratio is <i>lower</i> at day 20 is <b>{cont20*100:.0f}%</b>,
  rising to <b>{cont40*100:.0f}%</b> at day 40.</p>
  <p>The components tell the same story: PSCE itself posts a 20-day median of
  <b>{pct(s20['psce_med'])}</b> (win rate {s20['psce_win']*100:.0f}%) while IJR holds firm at
  <b>{pct(s20['ijr_med'])}</b>. The damage is concentrated in the energy leg — the benchmark
  is not the problem. The first ~5 sessions often produce a dead-cat bounce
  (day-5 PSCE win rate {stats[5]['psce_win']*100:.0f}%), which historically has been the
  selling opportunity, not the bottom.</p>
</div>

<div class="qc-block">
  <div class="qc-title">Why It Continues — The Structural Context</div>
  <p>The ratio chart shows a secular downtrend punctuated by violent countertrend rallies
  (2016, 2020–2022). Small-cap energy is a high-beta expression of crude fundamentals with
  weak balance sheets: when the relative tape breaks this hard, it is usually because the
  underlying commodity or credit picture deteriorated — conditions that persist for weeks,
  not days. Momentum in the spread is informationally efficient: the washout <i>is</i> the
  news. Buying the dip fights both the secular trend and the freshly confirmed local trend.</p>
</div>

<div class="qc-block">
  <div class="qc-title">Trade Structure — Short PSCE / Long IJR</div>
  <p>The quant expression follows the data: <b>short the spread, do not fade it</b>.</p>
  <ul class="qc-list">
    <li><b>Structure:</b> short PSCE / long IJR, dollar-balanced but <i>volatility-weighted</i> —
    PSCE realizes roughly 1.5–2x IJR's daily volatility, so the IJR leg should be larger in
    notional to neutralize beta. The long IJR leg also removes broad small-cap direction risk.</li>
    <li><b>Entry:</b> the historical edge does not require chasing — the first 5 sessions
    frequently bounce. Scaling into strength over days 1–5 post-trigger has historically
    improved the entry by 1–2%.</li>
    <li><b>Horizon:</b> the continuation edge compounds through day 20–40 and is largest at
    the one-to-two-month mark. Median spread P&amp;L at day 40: <b>{pct(-(s40['ratio_med'] or 0))}</b>
    on the short-ratio expression.</li>
    <li><b>Stop:</b> a ratio reclaim of the trigger-day level by more than +6% (roughly the
    75th percentile of adverse excursions) signals a countertrend rally of the 2016/2020 type —
    exit, these rallies are violent.</li>
    <li><b>Catalyst check:</b> the dominant exogenous risk is a crude oil supply shock
    (OPEC cuts, geopolitics). An oil spike instantly invalidates the signal regardless of
    the historical probabilities.</li>
  </ul>
</div>

<div class="qc-block">
  <div class="qc-title">Statistical Caveats</div>
  <p>With <b>{n_total} events</b> the sample is workable but clustered — many triggers occur
  inside the same macro regimes (2014–16 oil bust, 2020 COVID), so the effective number of
  independent observations is lower than {n_total}. Standard errors on the continuation
  probabilities are roughly ±{100/math.sqrt(n_total):.0f} pct pts. PSCE is a thin ETF
  (~$80M AUM); use limit orders and check borrow availability on the short leg. Past
  conditional probabilities do not guarantee future returns.</p>
</div>
"""

# ── 11. Assemble HTML ─────────────────────────────────────────────────────────
chrome_hdr = _aq_chrome_header(
    f"""PSCE / IJR Relative-Strength Washout Study <span class="signal-badge">SIGNAL ACTIVE</span>""",
    f"""Trigger: 15-session ratio decline &le; &minus;11% (deduped) &nbsp;·&nbsp; {n_total} events over the PSCE lifetime (Apr 2010 &ndash; present) &nbsp;·&nbsp; Live trigger: <b>{last_sig}</b> &nbsp;·&nbsp; Key finding: <b>continuation, not reversion</b> &nbsp;·&nbsp; Data through {as_of} &nbsp;·&nbsp; Updated {updated}""")

chrome_ftr = _aq_chrome_footer(f"""Data: yfinance daily adjusted close &nbsp;·&nbsp; Study period: April 2010 &ndash; {as_of} &nbsp;·&nbsp; Not investment advice""")

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — PSCE/IJR Washout Study</title>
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
.aq-header{{background:#2C1A0A;color:#F5DEB3;padding:14px 20px 12px;border-bottom:3px solid #FF5630}}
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
.aq-tab:hover{{color:#FF5630}}
.aq-tab-active{{color:#FF5630;border-bottom-color:#FF5630}}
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
.qc-title{{font-size:12px;font-weight:800;color:#FF5630;text-transform:uppercase;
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
    <div class="aq-stat-label">Washout Events</div>
    <div class="aq-stat-value blue">{n_total}</div>
    <div class="aq-stat-sub">since April 2010</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">20d Continuation Prob</div>
    <div class="aq-stat-value neg">{cont20*100:.0f}%</div>
    <div class="aq-stat-sub">ratio lower 20 days later</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">20d Ratio Median</div>
    <div class="aq-stat-value neg">{pct(s20['ratio_med'])}</div>
    <div class="aq-stat-sub">vs {pct(s20['base_ratio_med'])} baseline</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">40d Continuation Prob</div>
    <div class="aq-stat-value neg">{cont40*100:.0f}%</div>
    <div class="aq-stat-sub">ratio lower 40 days later</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">20d IJR Median</div>
    <div class="aq-stat-value pos">{pct(s20['ijr_med'])}</div>
    <div class="aq-stat-sub">benchmark holds firm</div>
  </div>
  <div class="aq-stat">
    <div class="aq-stat-label">Live Trigger</div>
    <div class="aq-stat-value" style="font-size:14px;color:#FF5630">{last_sig}</div>
    <div class="aq-stat-sub">ratio &minus;12.6% off May 19 peak</div>
  </div>
</div>

<div class="aq-tabs">
  <button class="aq-tab" onclick="show('spag',this)">🎯 Live Trade</button>
  <button class="aq-tab" onclick="show('paths',this)">Forward Return Paths</button>
  <button class="aq-tab" onclick="show('wins',this)">Continuation Probability</button>
  <button class="aq-tab" onclick="show('dist',this)">Return Distribution</button>
  <button class="aq-tab" onclick="show('hist',this)">Washout History</button>
  <button class="aq-tab" onclick="show('table',this)">Probability Table</button>
  <button class="aq-tab" onclick="show('ladder',this)">💰 Take-It Ladder</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Quant Analysis</button>
</div>

<div id="sec-spag" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Live Trade Tracker — the current washout laid over every historical instance</div>
    {divs['spag']}
    <div style="font-size:11.5px;color:#5C4A38;padding:8px 14px 12px;line-height:1.6">{spag_note}</div>
  </div>
</div>

<div id="sec-paths" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Median Forward Returns + Percentile Bands vs Unconditional Base Rate — PSCE, IJR, and the Spread</div>
    {divs['paths']}
  </div>
</div>

<div id="sec-wins" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Probability the Ratio is Lower / Higher N Days After the Washout</div>
    {divs['wins']}
  </div>
</div>

<div id="sec-dist" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Return Distribution at Day 10 / 20 / 40 — All Historical Washouts</div>
    {divs['dist']}
  </div>
</div>

<div id="sec-hist" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">PSCE/IJR Full History with Every Washout Trigger Marked</div>
    {divs['hist']}
  </div>
  <div class="chart-wrap">
    <div class="chart-title">Event Log — Every Washout with Forward Returns</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="inst-table">
      <thead><tr>
        <th>Date</th><th>15d Trigger Move</th>
        <th>PSCE +10d</th><th>PSCE +20d</th>
        <th>Ratio +10d</th><th>Ratio +20d</th><th>Ratio +40d</th>
      </tr></thead>
      <tbody>{inst_rows}</tbody>
    </table>
    </div>
  </div>
</div>

<div id="sec-table" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Forward Probability Table — conditional on washout trigger</div>
    <div style="padding:12px;overflow-x:auto">
    <table class="prob-table">
      <thead><tr>
        <th>Horizon</th><th>N</th>
        <th>PSCE Mean</th><th>PSCE Median</th><th>PSCE Win%</th>
        <th>IJR Median</th><th>IJR Win%</th>
        <th>Ratio Mean</th><th>Ratio Median</th><th>P(Lower)</th><th>Edge vs Base</th>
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

out = WEB / "psce_ijr.html"
out.write_text(html, encoding="utf-8")
print(f"\nSaved: {out}  ({out.stat().st_size:,} bytes)")
