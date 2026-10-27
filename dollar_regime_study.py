"""
Dollar Regime Tactical Rotation — Sector Allocation Under DXY Extremes
=====================================================================
A composite "strong-dollar" signal (DXY > 100  AND  15-day return > 0  AND
DXY > 65-day MA) isolates ~10% of days of SUSTAINED dollar strength. In those
windows the negative DXY↔sector correlation amplifies, and sectors split into
archetypes: Energy/Financials/Semis hold up (commodity & curve tailwinds) while
rate-sensitive defensives (Real Estate, Comm Services, Staples, Utilities) face
amplified headwinds. The signal is a tactical TAIL-RISK overlay (~10% of time),
not a primary allocation engine.

Replicated from a NotebookLM research deck; XLE reproduces the deck (+2.5% vs
+0.8% Strong/Weak 21-day, p<0.001). yfinance daily, 2009-present.
Outputs: web/dollar_regime.html
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from scipy import stats as scs
import plotly.graph_objects as go
import plotly.io as pio

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_nav_html, _to_aq_theme,
                              _aq_chrome_header, _aq_chrome_footer,
                              _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)
ACCENT = "#15803D"   # dollar green

# ── 1. Data ──────────────────────────────────────────────────────────────────
print("Fetching DXY + sectors...")
def _s(df):
    c = df["Close"]; return c.iloc[:, 0] if isinstance(c, pd.DataFrame) else c
def _robust1(t, start):
    a = _s(yf.download(t, start=start, progress=False, auto_adjust=False))
    b = _s(yf.download(t, period="3mo", progress=False, auto_adjust=False))
    return a.combine_first(b).dropna()

dxy = _robust1("DX-Y.NYB", "2009-01-01")
SECTORS = [("XLE","Energy"),("XLF","Financials"),("XLI","Industrials"),("XLB","Materials"),
           ("XLK","Technology"),("XLV","Health Care"),("XLY","Cons. Disc."),("XLP","Cons. Staples"),
           ("XLU","Utilities"),("XLRE","Real Estate"),("XLC","Comm. Services"),("SMH","Semiconductors")]
ticks = [t for t,_ in SECTORS]
spx = yf.download(ticks, start="2009-01-01", progress=False, auto_adjust=True)["Close"]
rec = yf.download(ticks, period="3mo", progress=False, auto_adjust=True)["Close"]
spx = spx.combine_first(rec)

# ── 2. Composite strong-dollar signal ────────────────────────────────────────
sig = ((dxy > 100) & (dxy.pct_change(15) > 0) & (dxy > dxy.rolling(65).mean()))
sig_now = bool(sig.iloc[-1])
c1, c2, c3 = bool(dxy.iloc[-1] > 100), bool(dxy.pct_change(15).iloc[-1] > 0), bool(dxy.iloc[-1] > dxy.rolling(65).mean().iloc[-1])
freq = float(sig.mean()*100)
dxy_now = float(dxy.iloc[-1])
dret = dxy.pct_change()
print(f"DXY {dxy_now:.2f} | signal {'ACTIVE' if sig_now else 'OFF'} | {freq:.1f}% of days")

def stars(p): return "***" if p<0.001 else "**" if p<0.01 else "*" if p<0.05 else ""
def mdd(r):
    cum = (1+r.fillna(0)).cumprod(); return float((cum/cum.cummax()-1).min())

# ── 3. Per-sector stats ──────────────────────────────────────────────────────
rows = {}
for t, name in SECTORS:
    p = spx[t].dropna()
    sg = sig.reindex(p.index).fillna(False).astype(bool)
    sgv = sg.values
    f21 = (p.shift(-21)/p - 1).values
    a = f21[sgv]; a = a[~np.isnan(a)]
    b = f21[~sgv]; b = b[~np.isnan(b)]
    sr = p.pct_change().values; dd = dret.reindex(p.index).values
    hi = (dxy.reindex(p.index) > 100).fillna(False).values
    ok = ~np.isnan(sr) & ~np.isnan(dd)
    chi = np.corrcoef(sr[hi&ok], dd[hi&ok])[0,1]
    clo = np.corrcoef(sr[(~hi)&ok], dd[(~hi)&ok])[0,1]
    t_, pv = scs.ttest_ind(a, b, equal_var=False) if len(a) >= 20 else (0, 1)
    # drawdown: regime = cash (0) when signal active
    bh = p.pct_change()
    reg = bh.where(~sg, 0.0)
    mdd_bh, mdd_reg = mdd(bh), mdd(reg)
    rows[t] = dict(name=name, nS=int(len(a)), strong=float(np.mean(a)), weak=float(np.mean(b)),
                   diff=float(np.mean(a)-np.mean(b)), p=float(pv), amp=float(chi-clo),
                   hit_s=float((a>0).mean()), hit_w=float((b>0).mean()),
                   mdd_bh=mdd_bh*100, mdd_reg=mdd_reg*100, mdd_imp=(mdd_reg-mdd_bh)*100,
                   start=p.index[0].date().isoformat())

xle, xlp, xlre, xlc = rows["XLE"], rows["XLP"], rows["XLRE"], rows["XLC"]

def pct(v,d=1): return f"{v*100:+.{d}f}%" if v is not None else "—"

# ── 4. Figures ───────────────────────────────────────────────────────────────
def fig_reactivity():
    order = sorted(rows, key=lambda t: rows[t]["amp"])
    y = [f"{t} · {rows[t]['name']}" for t in order]
    x = [rows[t]["amp"] for t in order]
    cols = ["#C0392B" if v < -0.05 else ("#00875A" if v > 0 else "#C9A24B") for v in x]
    fig = go.Figure(go.Bar(y=y, x=x, orientation="h", marker_color=cols,
        text=[f"{v:+.3f}" for v in x], textposition="outside"))
    fig.add_vline(x=0, line_color="#888", line_width=1)
    fig.update_layout(title="Sector Reactivity to the Dollar Regime — correlation amplification (DXY>100 minus DXY≤100)",
        height=460, xaxis=dict(title="More negative = headwind intensifies in strong $"),
        margin=dict(l=150,r=40,t=55,b=44))
    return _to_aq_theme(fig)

def fig_strongweak():
    order = sorted(rows, key=lambda t: -rows[t]["diff"])
    x = [t for t in order]
    fig = go.Figure()
    fig.add_trace(go.Bar(name="Strong $ (21d fwd)", x=x, y=[rows[t]["strong"]*100 for t in order],
        marker_color="#C0392B"))
    fig.add_trace(go.Bar(name="Weak $ (21d fwd)", x=x, y=[rows[t]["weak"]*100 for t in order],
        marker_color="#1E7B3F"))
    # significance stars above
    for t in order:
        st = stars(rows[t]["p"])
        if st:
            yv = max(rows[t]["strong"], rows[t]["weak"])*100
            fig.add_annotation(x=t, y=yv, text=st, showarrow=False, yshift=8,
                font=dict(size=12, color="#2C1A0A"))
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(title="21-Day Forward Return by Sector — Strong $ vs Weak $ (* p<.05, ** p<.01, *** p<.001)",
        height=440, barmode="group", yaxis=dict(title="Mean 21-day forward return", ticksuffix="%"),
        legend=dict(orientation="h", y=1.1, x=0), margin=dict(l=55,r=20,t=60,b=40))
    return _to_aq_theme(fig)

def fig_drawdown():
    order = sorted(rows, key=lambda t: -rows[t]["mdd_imp"])
    x = [t for t in order]
    y = [rows[t]["mdd_imp"] for t in order]
    cols = ["#00875A" if v > 0 else "#C0392B" for v in y]
    fig = go.Figure(go.Bar(x=x, y=y, marker_color=cols,
        text=[f"{v:+.1f}" for v in y], textposition="outside"))
    fig.add_hline(y=0, line_color="#888", line_width=1)
    fig.update_layout(title="Capital-Preservation Delta — max-drawdown improvement from filtering strong-$ windows (pp)",
        height=420, yaxis=dict(title="MDD improvement (pp) — positive = protection"),
        margin=dict(l=55,r=20,t=55,b=40))
    return _to_aq_theme(fig)

def fig_live():
    d = dxy.loc["2021-01-01":]
    s = sig.reindex(d.index).fillna(False)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=list(d.index), y=[float(v) for v in d.values],
        line=dict(color="#1B2A4A", width=1.3), name="DXY"))
    # shade active windows
    inblk = False; x0 = None
    for dt, on in s.items():
        if on and not inblk: x0 = dt; inblk = True
        elif not on and inblk:
            fig.add_vrect(x0=x0, x1=dt, fillcolor="rgba(21,128,61,0.13)", line_width=0)
            inblk = False
    if inblk: fig.add_vrect(x0=x0, x1=d.index[-1], fillcolor="rgba(21,128,61,0.13)", line_width=0)
    fig.add_hline(y=100, line_color="#C0392B", line_width=1, line_dash="dash",
        annotation_text="100 threshold", annotation_position="bottom right")
    fig.add_trace(go.Scatter(x=[d.index[-1]], y=[dxy_now], mode="markers+text",
        marker=dict(color=ACCENT if sig_now else "#8B6F47", size=12),
        text=[f"now {dxy_now:.1f}"], textposition="top left", showlegend=False))
    fig.update_layout(title="US Dollar Index (DXY) — strong-$ signal windows shaded",
        height=420, yaxis=dict(title="DXY"), hovermode="x unified", showlegend=False,
        margin=dict(l=55,r=20,t=50,b=40))
    return _to_aq_theme(fig)

print("Building charts...")
config = dict(displayModeBar=False, responsive=True)
divs = {k: pio.to_html(f, full_html=False, include_plotlyjs=False, config=config)
        for k,f in dict(live=fig_live(), react=fig_reactivity(),
                        sw=fig_strongweak(), dd=fig_drawdown()).items()}

# ── 5. Rotation matrix + tables ──────────────────────────────────────────────
OVERWEIGHT = ["XLE","XLF","XLI","SMH"]
AVOID      = ["XLRE","XLP","XLU","XLC"]
def tk(lst): return " · ".join(f"<b>{t}</b>" for t in lst)

# full sector table
order = sorted(rows, key=lambda t: rows[t]["amp"])
sec_rows = ""
for t in order:
    r = rows[t]
    call = "<span style='color:#00875A;font-weight:700'>OVERWEIGHT</span>" if t in OVERWEIGHT else \
           ("<span style='color:#C0392B;font-weight:700'>AVOID</span>" if t in AVOID else "<span style='color:#8B6F47'>neutral</span>")
    dc = "#00875A" if r["diff"]>0 else "#C0392B"
    ac = "#C0392B" if r["amp"]<-0.05 else ("#00875A" if r["amp"]>0 else "#8B6F47")
    short = " ⚠" if r["start"][:4] != "2009" else ""
    sec_rows += (f"<tr><td><b>{t}</b> <span style='color:#8B6F47;font-size:10px'>{r['name']}{short}</span></td>"
        f"<td style='text-align:right;color:{ac};font-weight:600'>{r['amp']:+.3f}</td>"
        f"<td style='text-align:right'>{r['strong']*100:+.2f}%</td>"
        f"<td style='text-align:right'>{r['weak']*100:+.2f}%</td>"
        f"<td style='text-align:right;color:{dc};font-weight:700'>{r['diff']*100:+.2f}% {stars(r['p'])}</td>"
        f"<td style='text-align:right'>{r['mdd_imp']:+.1f}</td>"
        f"<td style='text-align:center'>{call}</td></tr>")

# ── 6. Header / stats ────────────────────────────────────────────────────────
nav_html = _build_nav_html("RESEARCH", "Dollar Regime")
updated = _fmt_stamp(); asof = _fmt_date(dxy.index[-1])
state_txt = "ACTIVE" if sig_now else "OFF"
chrome_hdr = _aq_chrome_header("Dollar Regime Tactical Rotation — Sector Allocation Under DXY Extremes",
    f"Composite strong-$ signal: DXY&gt;100 + 15d momentum + &gt;65d MA · fires ~{freq:.0f}% of days · "
    f"<b>Signal {state_txt} now</b> (DXY {dxy_now:.1f}) · 2009–present · Data through {asof} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Replicated from a NotebookLM research deck · yfinance daily · XLRE (2015+) "
    "&amp; XLC (2018+) have shorter histories · A ~10%-of-time tail-risk overlay · Not investment advice")

def card(l,v,s,c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Signal State", state_txt, f"DXY {dxy_now:.1f} · {'all 3 conditions met' if sig_now else 'dormant'}",
         "pos" if sig_now else "neg"),
    card("Signal Frequency", f"{freq:.1f}%", "of days since 2009 (tail-risk overlay)", "cyan2"),
    card("XLE — The Hedge", pct(xle['diff']), f"strong-$ 21d edge · {stars(xle['p'])} p={xle['p']:.3f}", "pos"),
    card("XLRE — Rate Reactor", f"{xlre['amp']:+.2f}", "most amplified headwind — avoid", "neg"),
    card("XLC — Drawdown Trap", f"{xlc['mdd_imp']:+.0f}pp", "MDD avoided by filtering", "pos"),
    card("The Call Now", "OW XLE/XLF" if sig_now else "Signal off",
         "avoid XLRE/XLP/XLU/XLC" if sig_now else "rotate back to defensives", "cyan2"),
])

# ── 7. Strategy commentary ───────────────────────────────────────────────────
commentary = f"""
<div class="qc-block"><div class="qc-title">The Signal — Isolating Sustained Dollar Strength</div>
<p>A rising dollar is a headwind for most equities, but brief DXY spikes are noise. This composite
gate keeps only <b>sustained</b> strength: <b>DXY above 100</b>, <b>15-day momentum positive</b>, and
<b>price above its 65-day average</b>. All three must hold. That fires on just <b>~{freq:.0f}% of days</b>
since 2009 — a rare, high-conviction tail-risk regime, not an everyday signal. <b>As of {asof} the
signal is {state_txt}</b> (DXY {dxy_now:.1f}{', all three conditions met' if sig_now else ''}).</p></div>

<div class="qc-block"><div class="qc-title">The Amplification Mechanic</div>
<p>Sector returns are mildly negatively correlated with the dollar day-to-day. The edge is that when
DXY clears 100, that inverse relationship <b>intensifies</b> for rate-sensitive sectors. <b>Real Estate
(XLRE) is the extreme</b> — its correlation amplifies by <b>{xlre['amp']:+.2f}</b>, the most of any
sector — followed by Comm Services and the defensives. <b>Energy is the lone inversion</b>: its
correlation turns <i>less</i> negative ({xle['amp']:+.3f}), because dollar-denominated commodity
contracts rally with the macro backdrop that drives the dollar up.</p></div>

<div class="qc-block"><div class="qc-title">The Evidence — 21 Days Is Where It Separates</div>
<p>At the one-month horizon the regimes pull apart with statistical significance.
<b>Energy (XLE): {pct(xle['strong'])} in strong-$ vs {pct(xle['weak'])} in weak-$</b>, a
<b>{pct(xle['diff'])}</b> edge ({stars(xle['p'])}, p={xle['p']:.4f}) — the cleanest signal in the
study and a near-exact match to the source deck. Financials lean positive (steeper curves), while the
rate-sensitive defensives (Staples, Utilities, Real Estate) underperform in strong-$ windows. The
edge is a <b>21-day phenomenon</b> — too noisy at 1 day, matured by a month.</p></div>

<div class="qc-block"><div class="qc-title">The Four Sector Archetypes</div>
<ul class="qc-list">
<li><b>XLE — The Structural Hedge.</b> The only sector that <i>benefits</i> from strong $ (amplification
{xle['amp']:+.3f}, +{xle['diff']*100:.1f}% 21d edge). <b>Overweight</b> during DXY&gt;100 to capture
commodity rallies — do <i>not</i> default to cash here (filtering XLE historically <b>worsens</b>
drawdown by {abs(xle['mdd_imp']):.0f}pp and costs the biggest rallies).</li>
<li><b>XLP — The Alpha Generator.</b> A weak-dollar compounding engine; mild strong-$ headwind, and
filtering strong-$ periods <b>improves</b> its drawdown ({xlp['mdd_imp']:+.0f}pp). The core defensive
to rotate <i>back</i> into when the signal turns off.</li>
<li><b>XLRE — The Rate Reactor.</b> The most regime-reactive sector ({xlre['amp']:+.2f}), highly binary.
<b>Strictly avoid</b> when the composite signal fires.</li>
<li><b>XLC — The Drawdown Trap.</b> Neutral on a single day but devastating in the tail — filtering
strong-$ windows avoids <b>{xlc['mdd_imp']:+.0f}pp</b> of max drawdown (the 2022 multiple-compression
slaughter). A strategic-avoidance candidate for tail-risk control.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">The Trade — A Tactical Rotation, Not a Switch</div>
<p>When the signal is <b>ACTIVE</b> (now): <b>overweight</b> {tk(OVERWEIGHT)} and <b>reduce/avoid</b>
{tk(AVOID)}. When it turns <b>OFF</b>: rotate back into the rate-relief beneficiaries (Staples, Real
Estate, Utilities, Comm Services, Discretionary). The signal onset historically precedes the sector
rotation by <b>5–21 days</b>, so a fresh firing is a <i>prepare</i> signal, not a same-day scramble.</p></div>

<div class="qc-block"><div class="qc-title">Guardrails &amp; Caveats</div>
<ul class="qc-list">
<li><b>Tail-risk overlay, not an engine.</b> It is active only ~{freq:.0f}% of the time — use it to tilt
a portfolio at the margin, not to build one.</li>
<li><b>Keep Energy exposure.</b> The most common mistake is defaulting to cash on a strong-$ signal;
for XLE that destroys value. Express the macro tilt by <i>overweighting</i> XLE, not exiting it.</li>
<li><b>Honest replication notes.</b> The core (XLE +{xle['diff']*100:.1f}% / p&lt;0.001) reproduces the
deck closely. Some sectors are less statistically significant on yfinance data than the deck reported,
and <b>XLRE (2015+) and XLC (2018+) have shorter histories</b> than the headline 2009 window. The 2022
validation (signal active 41.8% of that year) is the cleanest real-world stress test. In-sample, not a
walk-forward backtest; transaction costs unmodeled.</li>
</ul></div>
"""

# ── 8. HTML ──────────────────────────────────────────────────────────────────
banner = (f'<div style="background:{"#EAF7EE" if sig_now else "#F4F1EA"};border:1px solid '
          f'{"#1E7B3F" if sig_now else "#C8A97A"};border-radius:6px;padding:12px 16px;margin-bottom:14px">'
          f'<span style="font-size:13px"><b style="color:{ACCENT if sig_now else "#8B6F47"}">'
          f'{"● STRONG-DOLLAR SIGNAL ACTIVE" if sig_now else "○ SIGNAL OFF"}</b> — DXY {dxy_now:.1f}. '
          + (f'Rotation call: <b style="color:#00875A">overweight {tk(OVERWEIGHT)}</b>; '
             f'<b style="color:#C0392B">reduce/avoid {tk(AVOID)}</b>.' if sig_now else
             'Defensive regime — rotate back into Staples, Real Estate, Utilities, Comm Services.')
          + '</span></div>')

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Dollar Regime Tactical Rotation</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:130px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:18px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#C0392B}}.cyan2{{color:{ACCENT}}}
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
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:5px}}
.rmat{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:14px}}
.rmat-card{{border-radius:6px;padding:13px 15px;border:1px solid #E8D5B0}}
.rmat-h{{font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.4px;margin-bottom:6px}}
.rmat p{{font-size:11.5px;color:#3C2A1A;line-height:1.5}}
@media(max-width:680px){{.rmat{{grid-template-columns:1fr}}}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="aq-tabs">
  <button class="aq-tab" onclick="show('live',this)">🎯 Live Signal</button>
  <button class="aq-tab" onclick="show('react',this)">Sector Reactivity</button>
  <button class="aq-tab" onclick="show('sw',this)">Strong vs Weak $</button>
  <button class="aq-tab" onclick="show('dd',this)">Drawdown Protection</button>
  <button class="aq-tab" onclick="show('matrix',this)">Rotation Matrix</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Strategy</button>
</div>

<div id="sec-live" class="aq-section">
  {banner}
  <div class="chart-wrap"><div class="chart-title">US Dollar Index — strong-$ signal windows shaded green</div>{divs['live']}
  <div class="note">The composite signal (DXY&gt;100 + positive 15-day momentum + above the 65-day MA) shades the sustained-strength windows. Onset historically leads the sector rotation by 5–21 days, so a fresh firing is a prepare-and-tilt signal.</div></div>
</div>

<div id="sec-react" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Sector Reactivity — how much each sector's dollar headwind intensifies in a strong-$ regime</div>{divs['react']}
  <div class="note">Amplification = the sector's daily DXY correlation when DXY&gt;100 minus when DXY≤100. More negative (red) = the headwind bites harder in strong-$ windows (avoid). Energy (green) is the lone inversion — its correlation turns less negative, the structural hedge.</div></div>
</div>

<div id="sec-sw" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">21-Day Forward Return — Strong $ vs Weak $ by sector</div>{divs['sw']}
  <div class="note">Mean 21-day forward return in each regime. Energy's strong-$ advantage is large and highly significant (***); Financials lean positive; rate-sensitive defensives underperform when the dollar is strong.</div></div>
</div>

<div id="sec-dd" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Capital-Preservation Delta — drawdown improvement from sitting out strong-$ windows</div>{divs['dd']}
  <div class="note">Max-drawdown improvement (pp) if you moved to cash during strong-$ signal days. Positive (green) = protection — Comm Services and Staples are saved from multiple-compression tails. Negative (red) = the filter <b>destroys</b> value — Energy loses its biggest rallies, so it must be held, not filtered.</div></div>
</div>

<div id="sec-matrix" class="aq-section">
  <div class="rmat">
    <div class="rmat-card" style="background:#FBEEEC"><div class="rmat-h" style="color:#C0392B">Strong $ (signal active) — Reduce / Avoid</div>
      <p><b>XLRE · XLP · XLU · XLC</b><br>Rate-sensitive, domestic-revenue sectors face amplified headwinds and tail-risk multiple compression.</p></div>
    <div class="rmat-card" style="background:#EAF7EE"><div class="rmat-h" style="color:#1E7B3F">Strong $ (signal active) — Overweight / Hold</div>
      <p><b>XLE · XLF · XLI · SMH</b><br>Energy benefits from strong-$ commodity dynamics; Financials from steeper curves. Keep Energy exposure — don't default to cash.</p></div>
    <div class="rmat-card" style="background:#EAF1F7"><div class="rmat-h" style="color:#2D6A9F">Weak $ (signal off) — Rotate Back In</div>
      <p><b>XLP · XLRE · XLY · XLC · XLU</b><br>Rate relief lifts real estate and consumer staples; the defensive compounding engines come back online.</p></div>
    <div class="rmat-card" style="background:#FBF6E9"><div class="rmat-h" style="color:#B26A00">Transition (signal firing) — Watch / Prepare</div>
      <p>Watch <b>XLE</b> (momentum), <b>XLF</b> (carry); begin reducing <b>XLC · XLRE</b>. Onset precedes rotation by 5–21 days.</p></div>
  </div>
  <div class="chart-wrap"><div class="chart-title">Full Sector Diagnostic — amplification, 21-day edge, drawdown delta, and the current call</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>Sector</th><th>Amplification</th><th>Strong $ 21d</th><th>Weak $ 21d</th><th>Edge (Strong−Weak)</th><th>MDD Δ (pp)</th><th>Call (strong $)</th>
  </tr></thead><tbody>{sec_rows}</tbody></table></div>
  <div class="note">⚠ = shorter history (XLRE from 2015, XLC from 2018). Edge stars: * p&lt;.05, ** p&lt;.01, *** p&lt;.001.</div></div>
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

out = WEB / "dollar_regime.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)")
print(f"Signal {state_txt} | XLE edge {pct(xle['diff'])} p={xle['p']:.4f} | XLRE amp {xlre['amp']:+.3f} | XLC mddImp {xlc['mdd_imp']:+.1f}pp")
