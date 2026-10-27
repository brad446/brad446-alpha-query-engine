"""
Copper — "Record Close Under Intact Resistance" Event Study
===========================================================
Re-derives, on OUR own data (yfinance HG=F front-month continuous, 2000-present),
the event the NotebookLM briefing described qualitatively: a new **record weekly
close** while that week's **high stays below the prior record intraday high** — a
close-basis breakout under live resistance.

We find every such week, de-cluster to one per 8 weeks (the deck's filter), and
measure the forward 1-26 week close-to-close path. Completed events (>=26 wks of
subsequent data) drive the base rate; the current run is overlaid live.

Purpose: give the copper WATCH card a base rate that stands on our data, not the
notebook's unverified stats. Output: web/copper_event.html
"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
import plotly.graph_objects as go
import plotly.io as pio

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)
try:
    from export_dashboard import _to_aq_theme
except Exception:
    def _to_aq_theme(f): return f

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#B26A00"          # copper
EARLY_C = "#C9862E"         # 2003-11 supercycle strands
MOD_C = "#6554C0"           # 2024-26 modern strands
H = 26

# ── Data ──────────────────────────────────────────────────────────────────────
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
df = yf.download("HG=F", period="max", interval="1d", progress=False, auto_adjust=True)
if isinstance(df.columns, pd.MultiIndex):
    df.columns = [a for a, _ in df.columns]
df = df[["High", "Low", "Close"]].dropna()
w = pd.DataFrame({"High": df.High.resample("W-FRI").max(),
                  "Low": df.Low.resample("W-FRI").min(),
                  "Close": df.Close.resample("W-FRI").last()}).dropna()
c = w.Close.values; hi = w.High.values; idx = w.index

# ── Event: record weekly close AND week-high below the prior record intraday high ─
prior_cmax = w.Close.shift(1).cummax().values
prior_hmax = w.High.shift(1).cummax().values
is_ev = np.nan_to_num((c > prior_cmax) & (hi < prior_hmax), nan=0).astype(bool)
raw = [i for i in range(len(w)) if is_ev[i]]
dec, last = [], -99
for i in raw:
    if i - last >= 8:
        dec.append(i); last = i
comp = [i for i in dec if i + H < len(c)]          # completed (full 26w forward)

def fwd(i, k):
    j = i + k
    return (c[j] / c[i] - 1) * 100 if j < len(c) else np.nan

def maxdd(i, k):
    seg = c[i:i + k + 1]
    return (seg.min() / c[i] - 1) * 100 if len(seg) > 1 else 0.0

# ── Base-rate table ───────────────────────────────────────────────────────────
HORIZONS = [1, 2, 4, 8, 13, 26]
def stat_row(grp, k):
    rs = [fwd(i, k) for i in grp]; rs = [x for x in rs if x == x]
    dd = [maxdd(i, k) for i in grp]
    if not rs:
        return None
    return dict(n=len(rs), med=np.median(rs), mean=np.mean(rs),
                win=100 * np.mean([x > 0 for x in rs]),
                p25=np.percentile(rs, 25), p75=np.percentile(rs, 75), wdd=min(dd))
TAB = {k: stat_row(comp, k) for k in HORIZONS}

early = [i for i in comp if idx[i].year <= 2011]
modern = [i for i in comp if idx[i].year >= 2024]
COH = {"early": {k: stat_row(early, k) for k in [4, 13, 26]},
       "modern": {k: stat_row(modern, k) for k in [4, 13, 26]}}

# ── Current state ─────────────────────────────────────────────────────────────
last_close = float(c[-1]); ath = float(df.High.max())
rec_close = float(w.Close.cummax().iloc[-1])
last_ev = dec[-1]; wks_since = len(w) - 1 - last_ev
gap_ath = (ath / last_close - 1) * 100
live_now = bool(is_ev[-1])
asof = _fmt_date(w.index[-1]); updated = _fmt_stamp()
# entry zone from the record close, 7-15% lower (the deck's "structural dip")
ez_hi, ez_lo = rec_close * 0.93, rec_close * 0.85

print(f"events raw {len(raw)} · declustered {len(dec)} · completed {len(comp)} "
      f"(early {len(early)} / modern {len(modern)})")
print(f"current close {last_close:.4f} · record {rec_close:.4f} · ATH {ath:.4f} · "
      f"gap {gap_ath:.1f}% · {wks_since}w since last event ({idx[last_ev].date()})")

# ── Forward-path chart ────────────────────────────────────────────────────────
xs = list(range(0, H + 1))
fig = go.Figure()
# IQR band (p25/p75 across completed strands, per week)
paths = np.array([[c[i + k] / c[i] * 100 for k in xs] for i in comp])
p25 = np.percentile(paths, 25, axis=0); p75 = np.percentile(paths, 75, axis=0)
med = np.median(paths, axis=0)
fig.add_trace(go.Scatter(x=xs + xs[::-1], y=list(p75) + list(p25[::-1]), fill="toself",
    fillcolor="rgba(178,106,0,0.10)", line=dict(width=0), hoverinfo="skip",
    showlegend=True, name="25–75% band"))
for i in comp:
    strand = [c[i + k] / c[i] * 100 for k in xs]
    col = MOD_C if idx[i].year >= 2024 else EARLY_C
    fig.add_trace(go.Scatter(x=xs, y=strand, mode="lines",
        line=dict(color=col, width=1), opacity=0.45, hoverinfo="skip",
        showlegend=False))
fig.add_trace(go.Scatter(x=xs, y=med, mode="lines", name="Median path",
    line=dict(color="#2C1A0A", width=3)))
fig.add_hline(y=100, line_color="#8B6F47", line_width=1, line_dash="dot")
# live overlay: the current run since the last record-close event
live_path = [c[last_ev + k] / c[last_ev] * 100 for k in range(0, min(H, len(c) - 1 - last_ev) + 1)]
fig.add_trace(go.Scatter(x=list(range(len(live_path))), y=live_path, mode="lines+markers",
    name=f"Live run (since {idx[last_ev].date()})",
    line=dict(color="#B22222", width=2.5, dash="dash"), marker=dict(size=5)))
# legend proxies for cohort colors
fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", name="2003–11 supercycle",
    line=dict(color=EARLY_C, width=2)))
fig.add_trace(go.Scatter(x=[None], y=[None], mode="lines", name="2024–26 modern",
    line=dict(color=MOD_C, width=2)))
fig.update_layout(title=f"Forward path after a record-close-under-intact-resistance week (n={len(comp)}, indexed 100)",
    height=460, xaxis=dict(title="Weeks after event"), yaxis=dict(title="Indexed close (event = 100)"),
    hovermode="x unified", margin=dict(l=55, r=20, t=50, b=45),
    legend=dict(orientation="h", y=-0.18))
chart_div = pio.to_html(_to_aq_theme(fig), full_html=False, include_plotlyjs=False,
                        config=dict(displayModeBar=False, responsive=True))

# ── Tables ────────────────────────────────────────────────────────────────────
def cc(v): return "#00875A" if v >= 0 else "#C0392B"
def base_table():
    rows = ""
    for k in HORIZONS:
        r = TAB[k]
        if not r: continue
        rows += (f"<tr><td><b>{k}w</b></td>"
                 f"<td style='text-align:right'>{r['n']}</td>"
                 f"<td style='text-align:right;color:{cc(r['med'])};font-weight:700'>{r['med']:+.1f}%</td>"
                 f"<td style='text-align:right;color:{cc(r['mean'])}'>{r['mean']:+.1f}%</td>"
                 f"<td style='text-align:right'>{r['win']:.0f}%</td>"
                 f"<td style='text-align:right;color:#8B6F47'>{r['p25']:+.1f} / {r['p75']:+.1f}</td>"
                 f"<td style='text-align:right;color:#C0392B'>{r['wdd']:+.1f}%</td></tr>")
    return rows
def coh_table():
    rows = ""
    for lbl, key, sub in [("2003–11 supercycle", "early", f"n={len(early)}"),
                          ("2024–26 modern (tariff)", "modern", f"n={len(modern)}")]:
        r4, r13, r26 = COH[key][4], COH[key][13], COH[key][26]
        def cell(r): return (f"<td style='text-align:right;color:{cc(r['med'])};font-weight:700'>{r['med']:+.1f}%</td>"
                             f"<td style='text-align:right'>{r['win']:.0f}%</td>") if r else "<td>—</td><td>—</td>"
        rows += (f"<tr><td><b>{lbl}</b> <span style='color:#8B6F47;font-size:10px'>{sub}</span></td>"
                 + cell(r4) + cell(r13) + cell(r26) + "</tr>")
    return rows

# ── Stat cards ────────────────────────────────────────────────────────────────
def card(l, v, s, klass=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {klass}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Live event now?", "NO" if not live_now else "YES",
         f"last fired {idx[last_ev].date()} · {wks_since}w ago", "neg" if not live_now else "pos"),
    card("Current close", f"{last_close:.3f}", f"{gap_ath:+.1f}% to ATH {ath:.3f} · rec {rec_close:.3f}"),
    card("Near-term (2w)", f"{TAB[2]['med']:+.1f}%", f"{TAB[2]['win']:.0f}% win · the dip", "neg"),
    card("Worst drawdown", f"{min(maxdd(i,H) for i in comp):+.0f}%", "within 26w · size for it", "neg"),
    card("26-week base", f"{TAB[26]['med']:+.1f}% / {TAB[26]['mean']:+.1f}%",
         f"median / mean · {TAB[26]['win']:.0f}% win · n={len(comp)}", "pos"),
    card("Modern regime 26w", f"{COH['modern'][26]['med']:+.1f}% / {COH['modern'][26]['mean']:+.1f}%",
         f"median / mean · n={len(modern)} (thin)", "cyan2"),
])

# ── Commentary ────────────────────────────────────────────────────────────────
verdict = f"""
<div class="qc-block"><div class="qc-title">The verdict — the deck's direction holds on our data</div>
<p>Across <b>{len(comp)} completed events</b> since 2000 (record weekly close while the week's high stayed
below the prior record intraday high, de-clustered to one per 8 weeks), the modal path is exactly what the
briefing claimed: <b>weakness first, resolution later</b>. The 2-week median is <b>{TAB[2]['med']:+.1f}%</b>
({TAB[2]['win']:.0f}% win — the "sell-the-record" dip), the drawdown runs as deep as
<b>{min(maxdd(i,H) for i in comp):+.0f}%</b> inside the first six months, and only by <b>26 weeks</b> does it
clear to <b>{TAB[26]['med']:+.1f}% median / {TAB[26]['mean']:+.1f}% mean</b> ({TAB[26]['win']:.0f}% win).
<b>Fading the breakout and buying the structural dip is the empirically-supported expression</b> — not chasing
the record close.</p></div>

<div class="qc-block"><div class="qc-title">The honest correction — the modern regime is thinner than the deck implies</div>
<p>Split by regime, the character changes. The <b>2003–11 supercycle</b> cohort (n={len(early)}) resolved
powerfully: <b>+{COH['early'][26]['med']:.0f}% median at 26 weeks</b>. The <b>2024–26 modern</b> cohort (n={len(modern)})
is a different animal — deeper near-term pain (<b>{COH['modern'][4]['med']:+.1f}% at 4 weeks</b>,
{COH['modern'][13]['win']:.0f}% win at 13 weeks) and a <b>flat</b> six-month resolution:
median <b>{COH['modern'][26]['med']:+.1f}%</b> but <b>mean {COH['modern'][26]['mean']:+.1f}%</b>. The upside the deck
leans on is real in the supercycle and <b>close to a coin-flip in the tariff era</b>. That argues for the deck's
own risk discipline — <b>small size, hedge the tail</b> — even harder, because the modern edge barely clears zero.</p></div>

<div class="qc-block"><div class="qc-title">Where we actually are — the dip may already be underway</div>
<p>On our data copper is <b>not printing a live event this week</b>. The last record-close-under-resistance fired
<b>{idx[last_ev].date()}</b> ({wks_since} weeks ago) at ~{c[last_ev]:.2f}; price has since pulled back to
<b>{last_close:.3f}</b>, now <b>{gap_ath:.1f}% below the ATH</b> ({ath:.3f}) — squarely on the modal post-event
drawdown (the red dashed "live run" on the chart). The deck's structural-dip entry zone, 7–15% below the record
close, is roughly <b>{ez_lo:.2f}–{ez_hi:.2f}</b>. The <b>watch stays on WAIT</b>: accumulate into that zone on
LME confirmation, stand down on a weekly close below the ~6.14 shelf.</p></div>

<div class="qc-block"><div class="qc-title">Guardrails &amp; caveats</div>
<ul class="qc-list">
<li><b>Small, clustered sample.</b> {len(comp)} "events" are really ~3 regime episodes (the 2003–06 supercycle build,
2010, and 2025–26). The n overstates independence — treat the medians as directional, not precise.</li>
<li><b>The modern cohort is an anecdote (n={len(modern)}).</b> "0% win at 13 weeks" is 0 of 3. Directionally consistent
with the deck, but not a base rate you can size on alone.</li>
<li><b>Data-source difference.</b> This uses yfinance <b>HG=F</b> front-month continuous; the deck's "HG1 continuous"
gave a 6.716 ATH and a 6.5215 record pace vs our <b>{ath:.3f} / {rec_close:.3f}</b>. Front-month continuous also
carries roll effects. Small, but the levels won't tie out to the tick.</li>
<li><b>In-sample, close-basis, weekly.</b> No transaction costs, no walk-forward. The event is defined at all-time
record closes, so it is intrinsically a top-of-cycle signal with limited history.</li>
</ul></div>
"""

# ── HTML ──────────────────────────────────────────────────────────────────────
nav = _build_research_nav_html("PORTFOLIO", "Copper Event")
hdr = _aq_chrome_header("Copper — Record Close Under Intact Resistance (Event Study)",
    f"Re-derived on our data · yfinance HG=F weekly, 2000–present · {len(comp)} completed events · "
    f"<b>{'no live event' if not live_now else 'LIVE event'} · {gap_ath:.1f}% off the ATH</b> · "
    f"Data through {asof} · Updated {updated}")
ftr = _aq_chrome_footer("Replication of a NotebookLM copper briefing on our own data · HG=F front-month continuous "
    "(≠ the deck's HG1; levels won't tie to the tick) · small, clustered sample · in-sample, not walk-forward · "
    "Not investment advice · Backs the copper WATCH on The Board")
banner = (f'<div style="background:{"#FBF1DC" if not live_now else "#EAF7EE"};border:1px solid #C8A97A;'
          f'border-radius:6px;padding:12px 16px;margin:14px 0">'
          f'<span style="font-size:13px"><b style="color:{ACCENT}">'
          f'{"○ NO LIVE EVENT" if not live_now else "● LIVE EVENT"}</b> — copper closed <b>{last_close:.3f}</b>, '
          f'<b>{gap_ath:.1f}%</b> below the {ath:.3f} ATH; last record-close-under-resistance fired '
          f'<b>{idx[last_ev].date()}</b> ({wks_since}w ago). The modal post-event drawdown looks underway. '
          f'Structural-dip entry zone ≈ <b>{ez_lo:.2f}–{ez_hi:.2f}</b>; invalidation = weekly close &lt; ~6.14.'
          f'</span></div>')

html = f"""<!DOCTYPE html><html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Copper Event Study</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.wrap{{max-width:1180px;margin:0 auto;padding:18px 16px 44px}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:17px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#C0392B}}.cyan2{{color:{ACCENT}}}
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:700}}
.note{{font-size:11.5px;color:#5C4A38;padding:8px 14px 12px;line-height:1.6}}
table.pt{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff}}
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:8px 10px;text-align:left;font-size:10px;font-weight:700}}
table.pt td{{padding:6px 10px;border-bottom:1px solid #F0E6D3}}
.tbl-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden;margin-bottom:16px}}
.tbl-h{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:700}}
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:5px}}
</style></head><body>
{hdr}
{nav}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  {banner}
  <div class="chart-wrap"><div class="chart-title">Forward path after the event — completed strands, median, 25–75% band, and the live run</div>
  {chart_div}
  <div class="note">Each thin line is one completed event's 26-week path indexed to 100 (amber = 2003–11 supercycle, purple = 2024–26 modern). Black = median, shaded = interquartile band. The red dashed line is the current run since the last record-close-under-resistance event — it is tracking the modal early drawdown.</div></div>

  <div class="tbl-wrap"><div class="tbl-h">Base rate — forward returns after {len(comp)} completed events</div>
  <table class="pt"><thead><tr><th>Horizon</th><th style="text-align:right">n</th><th style="text-align:right">Median</th><th style="text-align:right">Mean</th><th style="text-align:right">Win%</th><th style="text-align:right">p25 / p75</th><th style="text-align:right">Worst max DD</th></tr></thead>
  <tbody>{base_table()}</tbody></table>
  <div class="note">"Worst max DD" = the deepest close-to-close drawdown any single event saw within that horizon. The 2-8 week window is where the pain concentrates; the edge is a 26-week phenomenon.</div></div>

  <div class="tbl-wrap"><div class="tbl-h">Regime split — supercycle vs the modern tariff era</div>
  <table class="pt"><thead><tr><th>Cohort</th><th style="text-align:right">4w med</th><th style="text-align:right">win</th><th style="text-align:right">13w med</th><th style="text-align:right">win</th><th style="text-align:right">26w med</th><th style="text-align:right">win</th></tr></thead>
  <tbody>{coh_table()}</tbody></table>
  <div class="note">The supercycle cohort resolved hard-up; the modern cohort takes deeper near-term pain and resolves roughly flat. Same direction, far thinner modern edge — size accordingly.</div></div>

  {verdict}
  <div style="font-size:11.5px;color:#8B6F47;margin-top:10px">← Backs the copper WATCH on <a href="the_board.html">The Board</a> · read the <a href="studies.html">study deck</a> · <a href="thesis.html">first principles</a></div>
</div>
{ftr}
</body></html>"""
(WEB / "copper_event.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB / 'copper_event.html'}  ({len(html):,} bytes)")
