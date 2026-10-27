"""
Ralph Lauren (RL) — Twin Rare Bullish Setups (Outside Reversal + Double Cross)
=============================================================================
Replicates a NotebookLM/Sourcetable historical-pattern report. Two rare technical
setups fired in May 2026 after a big earnings gap:

  Part 1 — Outside Bullish Reversal Week (+10%) in a 2-year uptrend:
    a weekly bar that takes out the prior week's LOW, closes above the prior
    week's HIGH, gains >=10%, while the 2-year trend is up. (4 occurrences.)

  Part 2 — The "Double Cross": a single daily session that gains >=10% AND
    crosses from BELOW both the 65-day and 200-day MAs to ABOVE both. (3.)

Both reproduce the source report to the decimal (e.g. the 2020 Double Cross
+54.8% by week 16). Tiny samples — anecdotal precedent, not statistics.
Outputs: web/rl_setups.html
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
                              _live_spaghetti, _live_spaghetti_fig,
                              _ladder_tab_html)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)
ACCENT = "#1A3A5C"   # Ralph Lauren navy

# ── 1. Data ──────────────────────────────────────────────────────────────────
print("Fetching RL...")
def _rl():
    a = yf.download("RL", start="1997-01-01", progress=False, auto_adjust=True)
    b = yf.download("RL", period="3mo", progress=False, auto_adjust=True)
    a.columns = [c[0] if isinstance(c, tuple) else c for c in a.columns]
    b.columns = [c[0] if isinstance(c, tuple) else c for c in b.columns]
    return a.combine_first(b).dropna()
d = _rl()
cl = d["Close"]; clv = cl.values; nd = len(clv)
s65 = cl.rolling(65).mean(); s200 = cl.rolling(200).mean()
last_close = float(clv[-1]); asof_dt = d.index[-1]
print(f"RL {d.index[0].date()} -> {asof_dt.date()}  last {last_close:.2f}")

# weekly OHLC
wk = d.resample("W-FRI").agg({"Open":"first","High":"max","Low":"min","Close":"last"}).dropna()
wc = wk["Close"]; wcv = wc.values; nw = len(wcv)

# ── 2. Pattern detection ─────────────────────────────────────────────────────
obrw = ((wk["Low"] < wk["Low"].shift(1)) & (wc > wk["High"].shift(1)) &
        (wc.pct_change() >= 0.10) & (wc/wc.shift(104)-1 > 0))
obrw_idx = [wc.index.get_loc(t) for t in wc.index[obrw.fillna(False)]]

below_both_prev = (cl.shift(1) <= s65.shift(1)) & (cl.shift(1) <= s200.shift(1))
above_both = (cl > s65) & (cl > s200)
dc = (cl.pct_change() >= 0.10) & above_both & below_both_prev
dc_idx = [list(d.index).index(t) for t in d.index[dc.fillna(False)]]

live_w = obrw_idx[-1]; live_d = dc_idx[-1]
print(f"OBRW events: {len(obrw_idx)} | Double Cross events: {len(dc_idx)}")

def pct(v, dec=1): return f"{v*100:+.{dec}f}%" if v is not None else "—"

# ── 3. Forward tables (weeks 1-16) ───────────────────────────────────────────
WK_COLS = [1, 2, 4, 6, 8, 12, 16]
def fwd_wk(series_vals, n, i, w):           # weekly series, w weeks
    return float(series_vals[i+w]/series_vals[i]-1) if i+w < n else None
def fwd_d(i, w):                            # daily series, w "weeks" = 5 sessions
    return float(clv[i+5*w]/clv[i]-1) if i+5*w < nd else None

# OBRW table rows
obrw_rows = ""
for i in obrw_idx:
    dt = wc.index[i]; live = (i == live_w)
    cells = "".join(
        (lambda v: f"<td style='text-align:right;color:{'#00875A' if (v or 0)>0 else '#C0392B'};font-weight:600'>{pct(v,1)}</td>" if v is not None else "<td style='text-align:right;color:#6B778C'>—</td>")(fwd_wk(wcv, nw, i, w))
        for w in WK_COLS)
    tag = " <b style='color:#1A3A5C'>● live</b>" if live else ""
    obrw_rows += (f"<tr style='{'background:#EAF1F7;' if live else ''}'>"
        f"<td><b>{dt.date()}</b>{tag}</td><td style='text-align:right'>{wcv[i]:.2f}</td>"
        f"<td style='text-align:right;color:#00875A;font-weight:700'>{(wc.pct_change()[dt])*100:+.1f}%</td>"
        f"<td style='text-align:right'>{(wcv[i]/wcv[i-104]-1)*100:+.0f}%</td>{cells}</tr>")

# Double Cross table rows
dc_rows = ""
for i in dc_idx:
    dt = d.index[i]; live = (i == live_d)
    cells = "".join(
        (lambda v: f"<td style='text-align:right;color:{'#00875A' if (v or 0)>0 else '#C0392B'};font-weight:600'>{pct(v,1)}</td>" if v is not None else "<td style='text-align:right;color:#6B778C'>—</td>")(fwd_d(i, w))
        for w in WK_COLS)
    tag = " <b style='color:#1A3A5C'>● live</b>" if live else ""
    dc_rows += (f"<tr style='{'background:#EAF1F7;' if live else ''}'>"
        f"<td><b>{dt.date()}</b>{tag}</td><td style='text-align:right'>{clv[i]:.2f}</td>"
        f"<td style='text-align:right;color:#00875A;font-weight:700'>{(cl.pct_change()[dt])*100:+.1f}%</td>{cells}</tr>")

# ── 4. Spaghetti figures (via shared helper) ─────────────────────────────────
sp_obrw = _live_spaghetti(wcv, nw, obrw_idx, live_w, 16)
fig_obrw = _live_spaghetti_fig(sp_obrw,
    f"Outside Reversal Week — RL forward path vs {sp_obrw['n']} prior occurrences",
    "Return from signal week (%)", "LIVE — May 2026 OBRW",
    live_color=ACCENT, xlabel="Weeks since signal", unit="Wk")
sp_dc = _live_spaghetti(clv, nd, dc_idx, live_d, 80)
fig_dc = _live_spaghetti_fig(sp_dc,
    f"The Double Cross — RL forward path vs {sp_dc['n']} prior occurrences (≈16 weeks)",
    "Return from signal day (%)", "LIVE — May 2026 Double Cross",
    live_color=ACCENT, xlabel="Trading sessions since signal (≈16 weeks)", unit="Day")

# ── 4b. 'Take-it' bracket ladder tab (profit-taker + loss-taker) ─────────────
DC_WINDOW, OB_WINDOW = 80, 16
ladder_html = _ladder_tab_html([
    dict(name="Double Cross", vals=clv, n=nd, entries=dc_idx, live_i=live_d,
         window=DC_WINDOW, idx_dates=d.index, bullish=True, entry_lag=1,
         unit="Day", color=ACCENT, asset="RL"),
    dict(name="Outside Reversal", vals=wcv, n=nw, entries=obrw_idx, live_i=live_w,
         window=OB_WINDOW, idx_dates=wc.index, bullish=True, entry_lag=0,
         unit="Wk", color="#6B8FB0", asset="RL"),
], accent=ACCENT)

print("Building charts...")
config = dict(displayModeBar=False, responsive=True)
divs = {k: pio.to_html(f, full_html=False, include_plotlyjs=False, config=config)
        for k, f in dict(obrw=fig_obrw, dc=fig_dc).items()}

# ── 5. Live state ────────────────────────────────────────────────────────────
dc_entry = float(clv[live_d]); dc_ret = last_close/dc_entry - 1
dc_week  = sp_dc["live_day"] // 5
ob_entry = float(wcv[live_w]); ob_ret = last_close/ob_entry - 1
# cohort medians at the live horizon (Double Cross, the marquee)
dc_med_now = sp_dc["med_at"]; dc_med_16w = next((sp_dc["med"][min(80,len(sp_dc["med"])-1)] for _ in [0]), None)
dc_w16 = [fwd_d(i,16) for i in dc_idx if fwd_d(i,16) is not None]

# ── 6. Header / stats ────────────────────────────────────────────────────────
nav_html = _build_nav_html("RESEARCH", "RL Setups")
updated = _fmt_stamp(); asof = _fmt_date(asof_dt)
chrome_hdr = _aq_chrome_header("Ralph Lauren (RL) — Twin Rare Bullish Setups",
    f"Outside Reversal Week (+10%, 2-yr uptrend) &amp; the 'Double Cross' (+10% day through both 65/200d MAs) "
    f"· both fired May 2026 · live now (RL {last_close:.0f}, {dc_ret:+.0%} since signal) · "
    f"Data through {asof} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Replicated from a NotebookLM/Sourcetable RL pattern report (reproduced to the decimal) "
    "· yfinance daily/weekly · n=3-4 events — anecdotal precedent, NOT a statistical edge · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Double Cross", f"{len(dc_idx)} ever", "incl. live — exceptionally rare", "navy"),
    card("2000 → wk16", pct([fwd_d(i,16) for i in dc_idx][0]), "prior Double Cross outcome", "pos"),
    card("2020 → wk16", pct([fwd_d(i,16) for i in dc_idx][1]), "prior Double Cross outcome", "pos"),
    card("OBRW (uptrend)", f"{len(obrw_idx)} ever", "all prior +by wk16", "pos"),
    card("Live RL", f"${last_close:.0f}", f"{dc_ret:+.1%} · ~wk {dc_week}", "navy"),
    card("Playbook", "chop → run", "1-3 wk consolidation, then leg up", "navy"),
])

# ── 7. Strategy commentary ───────────────────────────────────────────────────
w16a, w16b = [fwd_d(i,16) for i in dc_idx][0], [fwd_d(i,16) for i in dc_idx][1]
commentary = f"""
<div class="qc-block"><div class="qc-title">The Setup — Two Rare Signals at Once</div>
<p>Ralph Lauren gapped sharply higher on a strong May-2026 earnings report and, in doing so, triggered
<b>two</b> rare bullish technical patterns within days of each other — the kind of confluence that
historically marks the start of a multi-month advance. RL is <b>${last_close:.0f}</b> today, already
<b>{dc_ret:+.1%}</b> above the Double-Cross signal close, about <b>{dc_week} weeks</b> into the move.</p></div>

<div class="qc-block"><div class="qc-title">Part 1 — Outside Bullish Reversal Week (in a 2-Year Uptrend)</div>
<p>A weekly bar that takes out the prior week's low, then closes <i>above</i> the prior week's high — a
violent bullish engulfing — gaining &ge;10%, while the 2-year trend is up. It has happened just
<b>{len(obrw_idx)} times</b> (2002, 2008, 2011, and now). <b>Every prior in-uptrend occurrence was
positive by week 16.</b> The closest analog is <b>2011</b> — the only one with a comparable 2-year
run-up (+112%, vs +124% now). It chopped/dropped hard early, then exploded between weeks 8 and 11.</p></div>

<div class="qc-block"><div class="qc-title">Part 2 — The "Double Cross" (the marquee signal)</div>
<p>A single session that gains &ge;10% and crosses from <i>below</i> both the 65-day and 200-day moving
averages to <i>above</i> both at once — a one-day regime flip from downtrend to uptrend on an
earnings shock. It has occurred only <b>twice before</b> in RL's history: <b>2000</b> and <b>2020</b>.
Both followed the same script — a brief 1-to-3-week consolidation (each dipped ~3-5% by week 1), then
a massive multi-month run: <b>{pct(w16a)} (2000)</b> and <b>{pct(w16b)} (2020)</b> by week 16.</p></div>

<div class="qc-block"><div class="qc-title">The Playbook</div>
<ul class="qc-list">
<li><b>Bias: long, multi-month.</b> The confluence of OBRW (macro uptrend) + a Double Cross on a 10%+
earnings gap is, historically, about as bullish a technical picture as RL produces — a 3-to-4-month
constructive window.</li>
<li><b>Expect chop first.</b> Both Double-Cross precedents dipped in the first 1-3 weeks before the
real leg higher. A pullback toward the reclaimed 65-day MA is the textbook entry/add, not a failure.</li>
<li><b>Where the live trade stands:</b> RL is {dc_ret:+.1%} at ~week {dc_week} — it has <i>not</i>
given back the early dip the analogs did, so it is tracking ahead of both precedents so far (see the
Live Trade tab).</li>
<li><b>Invalidation:</b> a close back below <i>both</i> the 65-day and 200-day MAs would void the
Double-Cross thesis — that has never been how these resolved, so treat it as a hard stop.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">⚠️ Honesty on the Sample</div>
<p>This is <b>pattern precedent, not statistics</b>. The Double Cross has n=2 prior cases; OBRW n=3.
You cannot build a confidence interval from that — treat it as "every prior instance resolved bullishly,
here's the shape," not a probability. The signals also coincide with a fundamental catalyst (a strong
earnings beat), which is doing real work alongside the technicals. The replication reproduces the source
report to the decimal (2020 Double Cross +{w16b*100:.1f}% by week 16), so the history is solid — the
caveat is purely the small N. Size as a conviction trade with a defined invalidation, not a system.</p></div>
"""

# ── 8. Live banner ───────────────────────────────────────────────────────────
banner = (f'<div style="background:#EAF1F7;border:1px solid {ACCENT};border-radius:6px;padding:12px 16px;margin-bottom:14px;font-size:13px">'
    f'<b style="color:{ACCENT}">● BOTH SETUPS LIVE</b> — RL <b>${last_close:.0f}</b>, '
    f'<b style="color:#00875A">{dc_ret:+.1%}</b> since the May-21 Double Cross (~week {dc_week}). '
    f'The two prior Double Crosses ran to {pct(w16a)} (2000) and {pct(w16b)} (2020) by week 16 after an early dip; '
    f'RL has skipped the dip so far.</div>')

# ── 9. HTML ──────────────────────────────────────────────────────────────────
def thead(extra):
    return ("<th>Signal date</th><th>Close</th><th>Signal ret</th>" + extra +
            "".join(f"<th>+{w}W</th>" for w in WK_COLS))
html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Ralph Lauren (RL) Twin Setups</title>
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
.pos{{color:#00875A}}.neg{{color:#C0392B}}.navy{{color:{ACCENT}}}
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
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:7px 9px;text-align:right;font-size:10px;font-weight:700}}
table.pt th:first-child{{text-align:left}}
table.pt td{{padding:6px 9px;border-bottom:1px solid #F0E6D3}}
table.pt td:first-child{{text-align:left}}
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:5px}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="aq-tabs">
  <button class="aq-tab" onclick="show('live',this)">🎯 Live Trade</button>
  <button class="aq-tab" onclick="show('obrw',this)">Outside Reversal</button>
  <button class="aq-tab" onclick="show('dc',this)">The Double Cross</button>
  <button class="aq-tab" onclick="show('ladder',this)">💰 Take-It Ladder</button>
  <button class="aq-tab aq-tab-active" onclick="show('quant',this)">📋 Strategy</button>
</div>

<div id="sec-live" class="aq-section">
  {banner}
  <div class="chart-wrap"><div class="chart-title">Double Cross — current RL trade vs the 2000 &amp; 2020 precedents</div>{divs['dc']}
  <div class="note">The navy line is RL's actual path since the May-21 Double Cross, laid over the only two prior occurrences (2000, 2020). Both dipped early then ran to +34% / +55% by week 16; RL has front-run the dip so far.</div></div>
  <div class="chart-wrap"><div class="chart-title">Outside Reversal Week — current RL trade vs the 2002 / 2008 / 2011 precedents</div>{divs['obrw']}
  <div class="note">The second signal, on weekly bars. Every prior in-uptrend OBRW was green by week 16; the 2011 analog (similar +112% prior run) chopped then exploded weeks 8-11.</div></div>
</div>

<div id="sec-obrw" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Part 1 — Outside Bullish Reversal Week (+10%, 2-year uptrend): every occurrence</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>{thead("<th>2yr prior</th>")}</tr></thead><tbody>{obrw_rows}</tbody></table></div>
  <div class="note">Cumulative return from the signal week's close. All prior in-uptrend events finished positive by week 16. n=3 historical — anecdotal precedent.</div></div>
</div>

<div id="sec-dc" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Part 2 — The Double Cross (+10% day through both 65d &amp; 200d MAs): every occurrence</div>
  <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>{thead("")}</tr></thead><tbody>{dc_rows}</tbody></table></div>
  <div class="note">Cumulative return from the signal day's close (weeks = 5-session steps). Exceptionally rare — n=2 historical, both ran hard after a brief consolidation.</div></div>
</div>

<div id="sec-ladder" class="aq-section">{ladder_html}</div>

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

out = WEB / "rl_setups.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)")
print(f"OBRW n={len(obrw_idx)} | DC n={len(dc_idx)} | DC wk16: {[pct(fwd_d(i,16)) for i in dc_idx]} | live RL {dc_ret:+.1%} wk{dc_week}")
