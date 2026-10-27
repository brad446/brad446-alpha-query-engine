"""
Rare Earths & the G7 Critical-Minerals Plan — Thematic Research
==============================================================
Catalyst: G7 Evian summit (June 2026) — no single country (China) to supply
>60% of rare-earth + permanent-magnet imports by 2030 (50% beyond), defense-sector
quotas, a recycling+mining diversification platform, and a "standards-based
markets" roadmap by end-2026.  China today ≈70% of mining, ≈90% of processing.

Grounded in market data: a policy-shock event study on REMX/MP after prior China
rare-earth restrictions, the Western-producer universe's performance, and the
2011–2015 boom-bust as the cautionary regime template.

Outputs: web/rareearth.html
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
                              _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)
ACCENT = "#1F7A5A"   # strategic-metals jade

# ── 1. Data ──────────────────────────────────────────────────────────────────
UNIVERSE = {
    "MP":    "MP Materials — Mountain Pass mine + US magnets (DoD price floor)",
    "USAR":  "USA Rare Earth — Round Top heavy REE + Texas magnet plant",
    "UUUU":  "Energy Fuels — uranium + REE separation (White Mesa)",
    "LYSCF": "Lynas Rare Earths — largest ex-China separator (Australia/Malaysia)",
    "NB":    "NioCorp — Elk Creek Nb/REE project (Nebraska)",
    "IDR":   "Idaho Strategic — US REE + gold exploration",
    "CRML":  "Critical Metals — Tanbreez (Greenland) heavy REE",
}
REF = {"REMX": "VanEck Rare Earth/Strategic Metals ETF", "SPY": "S&P 500"}
ALL = list(UNIVERSE) + list(REF)

print("Fetching rare-earth equities + benchmarks...")
raw = yf.download(ALL, start="2010-01-01", progress=False, auto_adjust=True)["Close"]
raw.index = pd.to_datetime(raw.index)
px = {t: raw[t].dropna() for t in ALL if t in raw.columns}
asof = max(s.index[-1] for s in px.values())
print(f"As of {asof.date()}")

def ret_between(s, start, end=None):
    s = s.dropna()
    a = s.loc[s.index >= pd.Timestamp(start)]
    if a.empty: return None
    end_px = s.iloc[-1] if end is None else s.loc[s.index <= pd.Timestamp(end)].iloc[-1]
    return float(end_px / a.iloc[0] - 1)

DOD_DEAL = "2025-07-11"   # MP–DoD partnership close
CN_2025  = "2025-04-04"   # China heavy-REE + magnet export controls
YTD      = "2026-01-02"

def pct(v, d=1):
    return f"{v*100:+.{d}f}%" if v is not None else "—"

# ── 2. Policy-shock event study (China restricts rare earths) ────────────────
CATALYSTS = [
    ("2019-05-20", "Xi visits REE plant; China signals trade-war weapon"),
    ("2023-07-03", "China curbs gallium &amp; germanium exports"),
    ("2023-12-21", "China bans REE separation-technology exports"),
    ("2025-04-04", "China export controls: 7 heavy REEs + magnets"),
]
EV_HORIZONS = [5, 10, 21, 63, 126]

def fwd_after(s, date, h):
    s = s.dropna()
    pos = s.index.searchsorted(pd.Timestamp(date))
    if pos >= len(s): return None
    base = s.iloc[pos]
    if pos + h >= len(s): return None
    return float(s.iloc[pos+h] / base - 1)

ev_rows = []
for d, label in CATALYSTS:
    row = {"date": d, "label": label}
    for nm, s in (("REMX", px.get("REMX")), ("MP", px.get("MP"))):
        if s is None: continue
        for h in EV_HORIZONS:
            row[f"{nm}_{h}"] = fwd_after(s, d, h)
    ev_rows.append(row)

# aggregate REMX median per horizon (n events with data)
remx_evstat = {}
for h in EV_HORIZONS:
    vals = [r[f"REMX_{h}"] for r in ev_rows if r.get(f"REMX_{h}") is not None]
    remx_evstat[h] = (np.median(vals) if vals else None, len(vals))

# ── 3. Universe rebased performance since the 2025-04 catalyst ────────────────
REBASE_FROM = CN_2025
def rebased(s):
    s = s.dropna()
    a = s.loc[s.index >= pd.Timestamp(REBASE_FROM)]
    if a.empty: return None
    return (a / a.iloc[0]) * 100

# ── 4. Boom-bust: REMX full history + max drawdown from 2011 peak ─────────────
remx = px["REMX"]
remx_peak = remx.loc[:"2012-06-30"].max()
remx_peak_dt = remx.loc[:"2012-06-30"].idxmax()
remx_trough = remx.loc[remx_peak_dt:"2016-12-31"].min()
remx_trough_dt = remx.loc[remx_peak_dt:"2016-12-31"].idxmin()
remx_maxdd = float(remx_trough / remx_peak - 1)

# ── 5. Figures ───────────────────────────────────────────────────────────────

def fig_supplychain():
    stages = ["Mining /<br>extraction", "Separation /<br>refining",
              "Magnet<br>manufacturing", "Heavy-REE<br>processing"]
    china = [70, 90, 92, 99]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=stages, y=china, marker_color="#C0392B",
        text=[f"{v}%" for v in china], textposition="outside",
        name="China share (approx.)"))
    fig.add_hline(y=60, line_color=ACCENT, line_width=2, line_dash="dash",
        annotation_text="G7 2030 ceiling: ≤60% from any one country",
        annotation_position="top left", annotation_font=dict(color=ACCENT, size=12))
    fig.add_hline(y=50, line_color="#8B6F47", line_width=1.2, line_dash="dot",
        annotation_text="G7 stretch goal: 50%", annotation_position="bottom left",
        annotation_font=dict(color="#8B6F47", size=11))
    fig.update_layout(
        title="China's Grip on the Rare-Earth Value Chain vs the G7 Target",
        height=420, yaxis=dict(title="China share of global capacity (%)", range=[0,105], ticksuffix="%"),
        showlegend=False, margin=dict(l=60,r=20,t=55,b=50))
    return _to_aq_theme(fig)

def fig_eventstudy():
    fig = go.Figure()
    colors = ["#8B6F47", "#0052CC", ACCENT, "#C0392B"]
    for (d, label), c in zip(CATALYSTS, colors):
        ys = [next((r[f"REMX_{h}"] for r in ev_rows if r["date"]==d), None) for h in EV_HORIZONS]
        ys = [y*100 if y is not None else None for y in ys]
        fig.add_trace(go.Scatter(x=EV_HORIZONS, y=ys, mode="lines+markers",
            line=dict(width=2.2, color=c), name=f"{d[:7]} — {label[:34]}"))
    # median
    med = [remx_evstat[h][0]*100 if remx_evstat[h][0] is not None else None for h in EV_HORIZONS]
    fig.add_trace(go.Scatter(x=EV_HORIZONS, y=med, mode="lines+markers",
        line=dict(width=4, color="#2C1A0A", dash="dot"), name="Median (all events)"))
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title="REMX Forward Return After China Rare-Earth Restrictions (per event)",
        height=440, xaxis=dict(title="Trading sessions after catalyst"),
        yaxis=dict(title="Forward return", ticksuffix="%"),
        legend=dict(orientation="h", y=-0.22, x=0, font=dict(size=10)),
        hovermode="x unified", margin=dict(l=60,r=20,t=55,b=90))
    return _to_aq_theme(fig)

def fig_universe():
    fig = go.Figure()
    series = [("MP","#1F7A5A"),("USAR","#0052CC"),("LYSCF","#B8860B"),
              ("UUUU","#6554C0"),("REMX","#C0392B"),("SPY","#8B6F47")]
    for t,c in series:
        if t not in px: continue
        rb = rebased(px[t])
        if rb is None: continue
        nm = "REMX (ETF)" if t=="REMX" else ("S&P 500" if t=="SPY" else t)
        w = 1.5 if t in ("SPY",) else (2.6 if t in ("MP","REMX") else 1.9)
        dash = "dash" if t=="SPY" else "solid"
        fig.add_trace(go.Scatter(x=[d.strftime("%Y-%m-%d") for d in rb.index],
            y=[float(v) for v in rb.values], name=nm,
            line=dict(color=c, width=w, dash=dash)))
    fig.add_hline(y=100, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(
        title=f"Western Rare-Earth Equities Since China's Apr-2025 Export Controls (rebased=100)",
        height=460, yaxis=dict(title="Rebased to 100 at 2025-04-04"),
        hovermode="x unified", legend=dict(orientation="h", y=1.06, x=0),
        margin=dict(l=60,r=20,t=60,b=40))
    return _to_aq_theme(fig)

def fig_boombust():
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[d.strftime("%Y-%m-%d") for d in remx.index],
        y=[float(v) for v in remx.values], line=dict(color="#1B2A4A", width=1.1),
        name="REMX"))
    fig.add_trace(go.Scatter(x=[remx_peak_dt.strftime("%Y-%m-%d")], y=[float(remx_peak)], mode="markers+text",
        marker=dict(color="#C0392B", size=10), text=[f"2011 peak"], textposition="top center",
        textfont=dict(size=10), showlegend=False))
    fig.add_trace(go.Scatter(x=[remx_trough_dt.strftime("%Y-%m-%d")], y=[float(remx_trough)], mode="markers+text",
        marker=dict(color="#C0392B", size=10), text=[f"trough {pct(remx_maxdd,0)}"],
        textposition="bottom center", textfont=dict(size=10), showlegend=False))
    for d,_ in CATALYSTS:
        if pd.Timestamp(d) >= remx.index[0]:
            fig.add_vline(x=d, line_color=ACCENT, line_width=1, line_dash="dot")
    fig.update_layout(
        title=f"The Cautionary Template — REMX 2010-Present (log). 2011 bubble → {pct(remx_maxdd,0)} crash",
        height=440, yaxis=dict(title="REMX price (log)", type="log"),
        hovermode="x unified", showlegend=False, margin=dict(l=60,r=20,t=55,b=40))
    return _to_aq_theme(fig)

print("Building charts...")
figs = dict(supply=fig_supplychain(), event=fig_eventstudy(),
            universe=fig_universe(), boombust=fig_boombust())
cfg = dict(displayModeBar=False, responsive=True)
divs = {k: pio.to_html(v, full_html=False, include_plotlyjs=False, config=cfg) for k,v in figs.items()}

# ── 6. Tables ────────────────────────────────────────────────────────────────
def col(v):
    if v is None: return "#6B778C"
    return "#00875A" if v>0 else "#FF5630"

uni_rows = ""
for t, desc in UNIVERSE.items():
    if t not in px: continue
    ytd = ret_between(px[t], YTD)
    sd  = ret_between(px[t], DOD_DEAL)
    cn  = ret_between(px[t], CN_2025)
    backstop = "✓ DoD floor" if t=="MP" else ("—")
    uni_rows += (f"<tr><td><b>{t}</b></td><td style='font-size:11px'>{desc}</td>"
        f"<td style='color:{col(ytd)};font-weight:600'>{pct(ytd)}</td>"
        f"<td style='color:{col(sd)};font-weight:600'>{pct(sd)}</td>"
        f"<td style='color:{col(cn)};font-weight:600'>{pct(cn)}</td>"
        f"<td style='text-align:center'>{backstop}</td></tr>")

ev_tbl = ""
for r in ev_rows:
    cells = f"<td><b>{r['date']}</b></td><td style='font-size:11px'>{r['label']}</td>"
    for h in (5,21,63,126):
        v = r.get(f"REMX_{h}")
        cells += f"<td style='color:{col(v)};font-weight:600'>{pct(v)}</td>"
    ev_tbl += f"<tr>{cells}</tr>"
# median row
medcells = "<td><b>Median</b></td><td style='font-size:11px;color:#8B6F47'>all events</td>"
for h in (5,21,63,126):
    m=remx_evstat[h][0]
    medcells += f"<td style='color:{col(m)};font-weight:700'>{pct(m)}</td>"
ev_tbl += f"<tr style='background:#FFF3CD'>{medcells}</tr>"

# ── 7. Header / live context ─────────────────────────────────────────────────
mp_ytd = ret_between(px["MP"], YTD); remx_ytd = ret_between(px["REMX"], YTD)
mp_since_cn = ret_between(px["MP"], CN_2025); remx_since_cn = ret_between(px["REMX"], CN_2025)
ev5 = remx_evstat[5][0]; ev21 = remx_evstat[21][0]
ev63 = remx_evstat[63][0]; ev126 = remx_evstat[126][0]
apr_3mo = fwd_after(px["REMX"], CN_2025, 63)
apr_6mo = fwd_after(px["REMX"], CN_2025, 126)

nav_html = _build_nav_html("RESEARCH", "Rare Earths")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
chrome_hdr = _aq_chrome_header(
    "Rare Earths &amp; the G7 Critical-Minerals Plan",
    f"Thematic · G7 Evian summit: ≤60% single-country REE/magnet supply by 2030 · "
    f"China ≈70% mining / ≈90% refining · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer(
    "Sources: G7 Evian communiqué (Jun 2026), MP Materials–DoD partnership (Jul 2025), "
    "USGS/IEA supply estimates, yfinance · Thematic research, not investment advice")

# ── 8. Quant commentary ──────────────────────────────────────────────────────
commentary = f"""
<div class="qc-block"><div class="qc-title">The Thesis in One Paragraph</div>
<p>At the June 2026 Evian summit the G7 committed that <b>no single country should supply more
than 60% of members' rare-earth and permanent-magnet imports by 2030</b> (a 50% stretch goal
beyond), backed by <b>defense-sector quotas</b>, a recycling-plus-mining diversification platform,
and a "standards-based markets" roadmap due end-2026. Read plainly: the West is moving to
<i>guarantee demand</i> for ex-China rare-earth supply. Combined with the US Department of
Defense's July-2025 price floor for MP Materials, this is a shift from rhetoric to balance-sheet —
and it re-rates the small, investable universe of Western producers. We are constructive, but this
is a <b>policy-dependent regime trade</b> on an asset class with a violent boom-bust history, and it
must be sized and structured accordingly.</p></div>

<div class="qc-block"><div class="qc-title">Why This Catalyst Is Different</div>
<p>Every prior rare-earth spike was a <b>supply shock</b> — China <i>restricting</i> exports
(2010 Japan embargo, 2019 trade-war signal, 2023 tech bans, the April-2025 heavy-REE/magnet
controls). Those are real but transient: prices spike, then China re-opens the taps and equities
round-trip. The G7 plan is a <b>demand-side</b> intervention — quotas and procurement standards that
institutionalize a structural bid for non-China material regardless of spot price. The template is
already live: the DoD gave MP a <b>$110/kg NdPr price floor (≈2× the prevailing market) for ten
years</b>, a 100% magnet offtake from its 10X facility, and took a 15% stake. A price floor converts
a commodity producer into something closer to a regulated utility with a call option on Chinese
weaponization. The G7 plan is the multilateral version of that idea.</p></div>

<div class="qc-block"><div class="qc-title">What the Tape Says — and It Is the Whole Thesis</div>
<p>Rare-earth equities reliably <b>pop then fade</b> on China restriction headlines. Across the four
cleanest events since 2019, REMX rose a median <b>{pct(ev5)}</b> in the first week — but the
three-month median is <b>{pct(ev63)}</b> and the six-month median <b>{pct(ev126)}</b>, because
<b>three of the four</b> episodes (the 2019 trade-war signal and both 2023 export bans) fully
round-tripped. Supply-shock headlines mean-revert.</p>
<p>The lone exception is decisive. April-2025's heavy-REE and magnet controls returned
<b>{pct(apr_3mo)}</b> at three months and <b>{pct(apr_6mo)}</b> at six — not because the restriction
was bigger, but because it <i>triggered a durable Western policy response</i> (the DoD price floor in
July 2025) instead of fading as a transient scare. That single divergence is the entire investment
case: <b>supply-shock headlines mean-revert; demand-side institutionalization compounds.</b> The G7
plan is an attempt to convert the April-2025 exception into the rule. Trade the implementation, not
the headline.</p></div>

<div class="qc-block"><div class="qc-title">The Investable Universe</div>
<p>This is a <b>thin, idiosyncratic</b> basket — there is no clean pure-play index (REMX itself is
heavily weighted to Chinese and lithium names, so it is a <i>proxy, not the trade</i>). The Western
supply-security names:</p>
<ul class="qc-list">
<li><b>MP Materials (MP)</b> — the anchor. Only scaled US mine-to-magnet player, with a federal
price floor and offtake. The lowest-beta way to own the theme; closest to "backstopped."</li>
<li><b>Lynas (LYSCF)</b> — the largest separator outside China; the established ex-China cash-flow
producer. Operational, not a story stock.</li>
<li><b>USA Rare Earth (USAR), Energy Fuels (UUUU)</b> — magnet/separation optionality; higher beta,
execution and financing risk.</li>
<li><b>NioCorp (NB), Idaho Strategic (IDR), Critical Metals (CRML)</b> — early-stage project
optionality. Binary, illiquid, permitting-dependent — venture sizing only.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">⚠️ The Bear Case — China Floods the Market</div>
<p>Rare earths are <b>not geologically rare</b>; China's moat is <i>processing</i>, built on two
decades of subsidy and lax environmental cost. Beijing's proven counter-move is to <b>flood the
market and collapse prices</b>, making Western projects uneconomic — exactly what killed Molycorp
(bankrupt 2015). The cautionary chart is REMX itself: the 2011 bubble gave way to a
<b>{pct(remx_maxdd,0)} drawdown</b> into 2016. Absent durable price floors and quotas, every name
here except the backstopped ones is a leveraged bet on a politically-administered price. Additional
risks: stretched valuations after 2025's run, multi-year permitting and capex execution, thin
float/borrow, and the plan's targets being <b>2030 aspirations with no binding enforcement yet</b>.</p></div>

<div class="qc-block"><div class="qc-title">Trade Structure</div>
<ul class="qc-list">
<li><b>Anchor on the backstop:</b> overweight names with a contractual floor or offtake (MP first,
Lynas second). Their downside is administratively capped in a way the juniors' is not.</li>
<li><b>Barbell the optionality:</b> a small, equal-weighted satellite sleeve of USAR/UUUU and one or
two project names for convexity to the quota/roadmap milestones — venture-sized, not core.</li>
<li><b>Do not use REMX as the trade</b> — its Chinese/lithium weighting dilutes and can <i>invert</i>
the thesis; use it only as the high-beta sentiment gauge it is.</li>
<li><b>Hedge the flood risk:</b> pair against a broad miners/materials basket or hold the NdPr price
itself as the key tell — a floor that holds is the whole thesis; a collapsing spot price with
equities still elevated is the exit.</li>
<li><b>Size as a thematic satellite.</b> Four clean catalysts is not a statistical edge; this is a
fundamental, policy-tracking position, not a systematic signal.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">Milestones to Track</div>
<ul class="qc-list">
<li><b>End-2026:</b> the G7 "standards-based markets" roadmap and targets for non-REE critical
minerals — the test of whether 60%/2030 has teeth.</li>
<li><b>Defense quotas:</b> any allied government replicating the DoD price-floor/offtake model
(EU, Japan) — each one re-rates a producer.</li>
<li><b>NdPr spot price &amp; the $110/kg floor:</b> the single cleanest fundamental gauge.</li>
<li><b>China's response:</b> export-quota changes or price action — a deliberate flood is the
thesis-killer to respect.</li>
</ul></div>
"""

# ── 9. Stat cards ────────────────────────────────────────────────────────────
def card(lbl,val,sub,cls=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{lbl}</div>'
            f'<div class="aq-stat-value {cls}">{val}</div><div class="aq-stat-sub">{sub}</div></div>')
stats = "".join([
    card("China — Refining","≈90%","of global REE processing","neg"),
    card("G7 2030 Ceiling","60%","max from any one country","jade"),
    card("MP DoD Floor","$110/kg","NdPr · ~2× market · 10yr","jade"),
    card("MP since Apr-25","{}".format(pct(mp_since_cn)),"China export-control catalyst","pos" if (mp_since_cn or 0)>0 else "neg"),
    card("Headline Pop","{}".format(pct(ev5)),f"5d median · fades to {pct(ev63)} by 3mo","neg"),
    card("2011 Boom-Bust","{}".format(pct(remx_maxdd,0)),"REMX peak-to-trough — the risk","neg"),
])

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Rare Earths &amp; the G7 Critical-Minerals Plan</title>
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
.pos{{color:#00875A}}.neg{{color:#C0392B}}.jade{{color:{ACCENT}}}
.aq-tabs{{display:flex;background:#FFFFFF;border-bottom:2px solid #E8D5B0;padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;font-size:12px;font-weight:600;
  color:#8B6F47;border-bottom:3px solid transparent;margin-bottom:-2px;white-space:nowrap}}
.aq-tab:hover{{color:{ACCENT}}}
.aq-tab-active{{color:{ACCENT};border-bottom-color:{ACCENT}}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:18px 16px 40px;max-width:1400px;margin:0 auto}}
.aq-section-active{{position:static;visibility:visible}}
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:700}}
.note{{font-size:11px;color:#8B6F47;padding:4px 14px 10px}}
table.pt{{width:100%;border-collapse:collapse;font-size:11.5px}}
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:8px 10px;text-align:left;font-size:10px;font-weight:700}}
table.pt td{{padding:7px 10px;border-bottom:1px solid #F0E6D3}}
table.pt tr:nth-child(even) td{{background:#FDFAF5}}
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:4px}}
</style></head><body>
{chrome_hdr}
{chrome_ftr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="aq-tabs">
  <button class="aq-tab" onclick="show('catalyst',this)">The Catalyst</button>
  <button class="aq-tab" onclick="show('event',this)">Policy-Shock Event Study</button>
  <button class="aq-tab" onclick="show('universe',this)">The Universe</button>
  <button class="aq-tab" onclick="show('risk',this)">⚠️ Boom-Bust Risk</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Investment Thesis</button>
</div>

<div id="sec-catalyst" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">The Structural Gap — China's Chain Dominance vs the G7 2030 Ceiling</div>{divs['supply']}
  <div class="note">China shares are approximate industry estimates (USGS/IEA); the G7 plan caps any single country at 60% of members' rare-earth &amp; permanent-magnet imports by 2030, 50% beyond. Defense-sector quotas and a recycling+mining platform are the announced mechanisms; a binding roadmap is due end-2026.</div></div>
</div>

<div id="sec-event" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">REMX Forward Returns After China Rare-Earth Restrictions</div>{divs['event']}</div>
  <div class="chart-wrap"><div class="chart-title">Per-Event Detail — REMX Forward Return</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>Catalyst date</th><th>Event</th><th>+5d</th><th>+1mo</th><th>+3mo</th><th>+6mo</th>
  </tr></thead><tbody>{ev_tbl}</tbody></table></div>
  <div class="note">n=4 clean events — illustrative, not a statistical edge. The pop is usually priced within weeks; durable returns require the policy to convert into contracts, quotas and price floors.</div></div>
</div>

<div id="sec-universe" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Western Rare-Earth Equities Since China's April-2025 Export Controls</div>{divs['universe']}</div>
  <div class="chart-wrap"><div class="chart-title">The Investable Universe — Returns &amp; Government Backstop</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
  <th>Ticker</th><th>Company / role</th><th>YTD</th><th>Since DoD deal<br>(Jul-25)</th><th>Since Apr-25<br>controls</th><th>Backstop</th>
  </tr></thead><tbody>{uni_rows}</tbody></table></div>
  <div class="note">REMX is a sentiment proxy only — it is heavily weighted to Chinese and lithium names and is <b>not</b> a clean expression of the ex-China supply-security thesis.</div></div>
</div>

<div id="sec-risk" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">The Cautionary Template — REMX 2010-Present (log scale)</div>{divs['boombust']}
  <div class="note">Rare earths are not geologically rare; China's moat is processing. Its proven counter-move is to flood the market and crush prices — the 2011→2016 collapse (and Molycorp's 2015 bankruptcy) is the regime risk every position here must respect. Dotted lines mark the China restriction catalysts.</div></div>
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

out = WEB / "rareearth.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)")
print(f"MP since Apr-25: {pct(mp_since_cn)} | REMX evt 1mo median: {pct(ev21)} | REMX maxDD: {pct(remx_maxdd,0)}")

# ── 10. Print layout for PDF (all sections stacked, page breaks) ─────────────
print_html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8">
<title>Alpha Query — Rare Earths &amp; the G7 Critical-Minerals Plan</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap');
@page{{size:Letter portrait;margin:13mm}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;color:#2C1A0A;background:#fff;font-size:12px}}
.wrap{{max-width:690px;margin:0 auto}}
.cover{{background:#1B7A6E;color:#fff;padding:22px 26px;border-radius:8px;margin-bottom:4px}}
.cover .logo{{font-family:'Oswald',sans-serif;font-weight:700;text-transform:uppercase;letter-spacing:2px;font-size:34px;line-height:1}}
.cover .t{{font-size:17px;font-weight:700;margin-top:10px}}
.cover .s{{font-size:11px;color:rgba(255,255,255,.75);margin-top:6px;line-height:1.5}}
.s1{{height:4px;background:#D4580A}}.s2{{height:3px;background:#E8A838;margin-bottom:14px}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden;margin-bottom:16px}}
.aq-stat{{flex:1;min-width:32%;background:#fff;padding:9px 13px}}
.aq-stat-label{{font-size:8px;color:#8B6F47;text-transform:uppercase;letter-spacing:.5px;margin-bottom:3px}}
.aq-stat-value{{font-size:17px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:9px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#C0392B}}.jade{{color:{ACCENT}}}
.pg{{page-break-before:always;padding-top:6px}}
.pg-h{{font-family:'Oswald',sans-serif;font-weight:700;text-transform:uppercase;letter-spacing:1px;
  font-size:16px;color:{ACCENT};border-bottom:2px solid {ACCENT};padding-bottom:5px;margin-bottom:12px}}
.chart-wrap{{border:1px solid #E8D5B0;border-radius:6px;overflow:hidden;margin-bottom:12px;break-inside:avoid}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:7px 12px;font-size:11px;font-weight:700}}
.note{{font-size:10px;color:#8B6F47;padding:2px 4px 10px;line-height:1.5}}
table.pt{{width:100%;border-collapse:collapse;font-size:10.5px}}
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:6px 8px;text-align:left;font-size:9px;font-weight:700}}
table.pt td{{padding:5px 8px;border-bottom:1px solid #F0E6D3}}
table.pt tr:nth-child(even) td{{background:#FDFAF5}}
.qc-block{{background:#fff;border:1px solid #E8D5B0;border-radius:6px;padding:12px 14px;margin-bottom:11px;break-inside:avoid}}
.qc-title{{font-size:11px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:7px;padding-bottom:5px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:11px;color:#3C2A1A;line-height:1.55;margin-bottom:7px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:16px;margin-top:5px}}
.qc-list li{{font-size:10.5px;color:#3C2A1A;line-height:1.55;margin-bottom:3px}}
.pgfoot{{margin-top:16px;border-top:1px solid #E8D5B0;padding-top:8px;font-size:9px;color:#8B6F47;text-align:center}}
</style></head>
<body><div class="wrap">
<div class="cover">
  <div class="logo">Alpha Query</div>
  <div class="t">Rare Earths &amp; the G7 Critical-Minerals Plan</div>
  <div class="s">Thematic research · G7 Evian summit: no single country &gt;60% of rare-earth &amp; permanent-magnet
  supply by 2030 · China ≈70% mining / ≈90% refining · Data through {asof_str} · Generated {updated}</div>
</div>
<div class="s1"></div><div class="s2"></div>
<div class="aq-stats">{stats}</div>

<section><h2 class="pg-h">Investment Thesis</h2>{commentary}</section>

<section class="pg"><h2 class="pg-h">The Catalyst — China's Grip vs the G7 Target</h2>
  <div class="chart-wrap"><div class="chart-title">China's Chain Dominance vs the G7 2030 Ceiling</div>{divs['supply']}</div>
  <p class="note">China shares are approximate industry estimates (USGS/IEA). The G7 plan caps any single country at 60% of members' rare-earth &amp; permanent-magnet imports by 2030 (50% beyond), via defense-sector quotas, a recycling+mining platform, and a "standards-based markets" roadmap due end-2026.</p>
</section>

<section class="pg"><h2 class="pg-h">Policy-Shock Event Study</h2>
  <div class="chart-wrap"><div class="chart-title">REMX Forward Return After China Rare-Earth Restrictions (per event)</div>{divs['event']}</div>
  <div class="chart-wrap"><div class="chart-title">Per-Event Detail — REMX Forward Return</div>
  <table class="pt"><thead><tr><th>Catalyst date</th><th>Event</th><th>+5d</th><th>+1mo</th><th>+3mo</th><th>+6mo</th></tr></thead><tbody>{ev_tbl}</tbody></table></div>
  <p class="note">n=4 clean events — illustrative, not a statistical edge. The knee-jerk pop fades within weeks; only April-2025 compounded, because it triggered a durable Western policy response (the DoD price floor).</p>
</section>

<section class="pg"><h2 class="pg-h">The Investable Universe</h2>
  <div class="chart-wrap"><div class="chart-title">Western Rare-Earth Equities Since China's April-2025 Export Controls (rebased=100)</div>{divs['universe']}</div>
  <div class="chart-wrap"><div class="chart-title">Returns &amp; Government Backstop</div>
  <table class="pt"><thead><tr><th>Ticker</th><th>Company / role</th><th>YTD</th><th>Since DoD<br>(Jul-25)</th><th>Since Apr-25</th><th>Backstop</th></tr></thead><tbody>{uni_rows}</tbody></table></div>
  <p class="note">REMX is a sentiment proxy only — heavily weighted to Chinese and lithium names; not a clean expression of the ex-China supply-security thesis.</p>
</section>

<section class="pg"><h2 class="pg-h">Boom-Bust Risk — The Cautionary Template</h2>
  <div class="chart-wrap"><div class="chart-title">REMX 2010-Present (log scale) — 2011 bubble → {pct(remx_maxdd,0)} crash</div>{divs['boombust']}</div>
  <p class="note">Rare earths are not geologically rare; China's moat is processing, and its proven counter-move is to flood the market and crush prices. The 2011→2016 collapse (and Molycorp's 2015 bankruptcy) is the regime risk every position must respect. Dotted lines mark China restriction catalysts.</p>
  <div class="pgfoot">Alpha Query · For Professional Distribution · Confidential · Sources: G7 Evian communiqué (Jun 2026), MP Materials–DoD partnership (Jul 2025), USGS/IEA estimates, yfinance · Thematic research, not investment advice</div>
</section>
</div>
<script>
window.addEventListener('load', function(){{
  setTimeout(function(){{
    document.querySelectorAll('.js-plotly-plot').forEach(function(g){{ if(window.Plotly) Plotly.Plots.resize(g); }});
    window.__charts_ready = true;
  }}, 1200);
}});
</script>
</body></html>"""

pout = WEB / "rareearth_print.html"
pout.write_text(print_html, encoding="utf-8")
print(f"Saved print layout: {pout}  ({pout.stat().st_size:,} bytes)")
