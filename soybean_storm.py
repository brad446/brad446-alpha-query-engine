"""
Soybean Summer-Thrust — STORM study
===================================
A STORM-format decision note on the July 2026 soybean (ZS) rally. Trigger:
a >=4% 3-day thrust that freshly crosses back above the 65-day MA, out of a
prolonged summer range, still below the trailing 200-day price high. Finds every
prior analog in the CBOT continuous history, models the forward-return
distribution + MFE/MAE, and renders an execute / stand-down verdict.

Data: user-provided CBOT continuous CSV (data/soybean_zs.csv), spliced with a
live ZS=F tail via _soybean_series().  Output: web/soybean_storm.html
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _soybean_series,
                              _write_candidates)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#5A7302"           # soybean green
GOLD = "#B8860B"

# ── Data & signal ────────────────────────────────────────────────────────────
print("Loading soybean series..." + (" [intraday]" if INTRADAY else ""))
df = _soybean_series(INTRADAY)
c = df["close"].reset_index(drop=True)
d = pd.Series(df.index)
N = len(c)
ma65 = c.rolling(65).mean(); ma200 = c.rolling(200).mean()
r3 = c / c.shift(3) - 1
mon = d.dt.month
band = (c.shift(3).rolling(40).max() - c.shift(3).rolling(40).min()) / c.shift(3)
hi200 = c.shift(1).rolling(200).max()          # trailing 200d high, excl. today
hi90 = c.shift(3).rolling(90).max()
fresh = (c > ma65) & (c.shift(3) < ma65.shift(3))
BAND_MAX = 0.12
sig = ((r3 >= 0.04) & fresh & (band <= BAND_MAX) & (c.shift(3) < hi90 * 0.999)
       & mon.isin([6, 7, 8]) & (c < hi200))
idx = [i for i in range(N) if bool(sig.iloc[i]) and pd.notna(band.iloc[i])]
ded, last = [], -99
for i in idx:
    if i - last >= 21:
        ded.append(i); last = i
cur_i = N - 1
hist = [i for i in ded if i < N - 5]           # prior analogs (exclude the live bar)
asof = d.iloc[-1]
print(f"Analogs: {len(hist)}  ·  {', '.join(str(d.iloc[i].date()) for i in hist)}")

H = [3, 5, 10, 15, 21, 30, 42, 63]
SPAG_H = 63

def fwd(i, h):
    return (c.iloc[i + h] / c.iloc[i] - 1) if i + h < N else np.nan

# forward-return stats table
stat = {}
for h in H:
    fr = np.array([fwd(i, h) for i in hist if not np.isnan(fwd(i, h))])
    stat[h] = dict(med=np.median(fr) * 100, mean=np.mean(fr) * 100,
                   win=(fr > 0).mean() * 100, n=len(fr),
                   mn=fr.min() * 100, mx=fr.max() * 100)

# per-event detail + MFE/MAE + spaghetti paths
events = []
paths = []
for i in hist:
    seg21 = [c.iloc[i + k] / c.iloc[i] - 1 for k in range(1, 22) if i + k < N]
    seg42 = [c.iloc[i + k] / c.iloc[i] - 1 for k in range(1, 43) if i + k < N]
    path = [round((c.iloc[i + k] / c.iloc[i]) * 100, 2) for k in range(0, SPAG_H + 1) if i + k < N]
    paths.append(dict(date=str(d.iloc[i].date()), y=path))
    events.append(dict(
        date=str(d.iloc[i].date()),
        f5=round(fwd(i, 5) * 100, 1), f10=round(fwd(i, 10) * 100, 1),
        f21=round(fwd(i, 21) * 100, 1), f42=round(fwd(i, 42) * 100, 1),
        f63=round(fwd(i, 63) * 100, 1) if not np.isnan(fwd(i, 63)) else None,
        mfe21=round(max(seg21) * 100, 1), mae21=round(min(seg21) * 100, 1),
        mae42=round(min(seg42) * 100, 1)))

# median / IQR band across analog paths (session by session)
band_med, band_lo, band_hi = [], [], []
for k in range(0, SPAG_H + 1):
    col = [p["y"][k] for p in paths if len(p["y"]) > k]
    band_med.append(round(float(np.median(col)), 2))
    band_lo.append(round(float(np.percentile(col, 25)), 2))
    band_hi.append(round(float(np.percentile(col, 75)), 2))

# ── Current setup snapshot ───────────────────────────────────────────────────
px = float(c.iloc[cur_i]); m65 = float(ma65.iloc[cur_i]); m200 = float(ma200.iloc[cur_i])
h200 = float(hi200.iloc[cur_i]); r3_now = float(r3.iloc[cur_i]) * 100
band_now = float(band.iloc[cur_i]) * 100
to200 = (h200 / px - 1) * 100
dist65 = (px / m65 - 1) * 100
# trade levels
T1 = h200                       # first objective: the 200d high
T2 = px * 1.08                  # median winner MFE ~ +8%
T3 = px * 1.15                  # drought-extension tail (2012/2010)
STOP = px * 0.95                # hard -5% (caps the 2015-style tail)
checks = [
    ("3-day thrust &ge; 4%", f"{r3_now:+.1f}%", r3_now >= 4.0),
    ("Fresh cross back above the 65-day MA", f"{dist65:+.1f}% vs 65d", px > m65 and bool(fresh.iloc[cur_i])),
    (f"Prolonged range (prior-40d band &le; {int(BAND_MAX*100)}%)", f"{band_now:.1f}%", band_now <= BAND_MAX * 100),
    ("Summer weather window (Jun&ndash;Aug)", d.iloc[cur_i].strftime("%B"), mon.iloc[cur_i] in (6, 7, 8)),
    ("Still below the trailing 200-day high", f"{to200:+.1f}% to {h200:,.0f}", px < h200),
]
all_go = all(ok for *_, ok in checks)
n_up10 = stat[10]["win"]; med10 = stat[10]["med"]; med42 = stat[42]["med"]; win42 = stat[42]["win"]
n_win_mfe = sum(1 for e in events if e["mfe21"] >= 4.0)
n_deep_mae = sum(1 for e in events if e["mae21"] <= -5.0)
print(f"Setup {'ALL 5 GO' if all_go else 'partial'} · px {px:.1f} · 10d edge {med10:+.1f}%/{n_up10:.0f}% · "
      f"{n_win_mfe}/{len(events)} reached +4% MFE · stop {STOP:.0f}")

# ── Emit a ZS candidate for The Board (momentum with a front-loaded study edge) ──
_m21, _w21, _nev = round(stat[21]["med"], 2), round(stat[21]["win"], 0), stat[21]["n"]
_m5, _w5 = round(stat[5]["med"], 2), round(stat[5]["win"], 0)
_samp = min(_nev, 40) / 40.0; _conv = abs((_w21 or 50) - 50) / 50.0
_escore = round(abs(_m21 or 0) * _samp * (0.5 + 0.5 * _conv), 2)
_write_candidates("soybean", [dict(
    inst="ZS (Soybeans)", cls="Commodity", trade="long",
    signal="Summer thrust ≥ 4% (front-loaded momentum)",
    n=_nev, m5=_m5, w5=_w5, m21=_m21, w21=_w21, escore=_escore,
    px=round(px, 2), vol=None, href="soybean_storm.html", fresh=bool(all_go))])
print(f"Candidate: ZS long · 21d {_m21:+.1f}%/{_w21:.0f}% · 5d {_m5:+.1f}%/{_w5:.0f}% · n{_nev} · escore {_escore}")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "Soybean STORM")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:{GOLD};color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; live mark as of {updated} &middot; off the delayed ZS=F price; the close is authoritative</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("Soybeans — Summer-Thrust STORM",
    f"A &ge;4% 3-day thrust that reclaims the 65-day MA out of a prolonged summer range, below the 200-day high · "
    f"every prior analog, the forward-return distribution &amp; the execute verdict · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Built on the user-provided CBOT continuous series spliced with live ZS=F · "
    "analogs deduped to events &ge;21 sessions apart · forward returns close-to-close from the signal session · "
    f"n={len(events)}, one seasonal regime — descriptive, not inferential · Not investment advice")

def stat_card(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
verdict = "EXECUTE — TACTICAL LONG" if all_go else "STAND DOWN"
vcol = "grn" if all_go else "red"
stats = "".join([
    stat_card("Verdict", verdict, "defined-risk, front-loaded", vcol),
    stat_card("Trigger", "5 / 5 met" if all_go else "partial", f"3d {r3_now:+.1f}% · {band_now:.0f}% range · {to200:+.1f}% to 200d-hi"),
    stat_card("Front edge (10d)", f"{med10:+.1f}% · {n_up10:.0f}%", "median · win, after prior thrusts"),
    stat_card("The fade (42d)", f"{med42:+.1f}% · {win42:.0f}%", "why the clock is short"),
    stat_card("Sample", f"n = {len(events)}", "summer analogs since 2010"),
])

# scorecard
chk_html = ""
for lbl, val, ok in checks:
    mk = "✓" if ok else "✕"; cc = "ok" if ok else "no"
    chk_html += (f'<div class="chk {cc}"><span class="cmk">{mk}</span>'
                 f'<span class="clbl">{lbl}</span><span class="cval">{val}</span></div>')

# STORM sections
def storm(letter, name, body):
    return (f'<div class="st"><div class="st-h"><span class="st-l">{letter}</span>{name}</div>'
            f'<div class="st-b">{body}</div></div>')
S = storm("S", "Situation", f"""On <b>{asof_str}</b>, front-month soybeans closed at <b>{px:,.0f}</b>, capping a
<b>{r3_now:+.1f}% three-day thrust</b> that carried price back above its 65-day MA ({m65:,.0f}) for the first time in weeks.
The move broke out of a <b>prolonged, tight summer range</b> — the prior-40-day band was only ~{band_now:.0f}% wide — and sits
<b>{to200:.1f}% below the trailing 200-day high ({h200:,.0f})</b>, so there is room overhead. Seasonally this is the heart of the
US growing-season <b>weather market</b> (June–August pollination and pod-set), when supply scares drive sharp, news-sensitive thrusts.
All five trigger conditions are satisfied at once.""")
T = storm("T", "Tension", f"""The setup has two faces. <b>Bull:</b> a fresh 65-day reclaim out of compression, below overhead
resistance with room to run, in the window when weather can light a sustained drought bid (2012 ran <b>+20%</b>). <b>Bear:</b> the
distribution is bimodal and the edge is <b>front-loaded</b> — median <b>{med10:+.1f}% / {n_up10:.0f}% win by 10 sessions</b>, then it
decays into a mid-cycle <b>fade (median {med42:+.1f}% / {win42:.0f}% win at 42 sessions)</b>, and one analog (Aug 2015) ran
<b>&minus;13%</b> as the scare faded into a record crop. Summer thrusts are <b>rentals, not investments</b> — unless weather converts
one into a trend.""")
O = storm("O", "Options", f"""<ol class="opts">
<li><b>Stand down.</b> Respects the &minus;13% tail and the 42-day fade — but forgoes a {n_up10:.0f}% front-loaded edge and the drought-year convexity.</li>
<li><b>Wait for a close above the 200-day high ({h200:,.0f}).</b> Cleanest confirmation; sacrifices the first {to200:.1f}%.</li>
<li><b>Starter long here, defined risk (recommended).</b> Enter at the close, rent the front-loaded thrust, scale into strength, hard-stop the tail.</li>
<li><b>Call spread.</b> Convex, caps the premium at risk for accounts that prefer defined downside.</li></ol>""")
R = storm("R", "Recommendation", f"""<b>Execute a tactical long at the {d.iloc[cur_i].strftime('%b %-d' if os.name!='nt' else '%b %#d')} close (~{px:,.0f})</b>,
sized modestly (weather-market rental, n={len(events)}). First objective the <b>200-day high {T1:,.0f} (+{to200:.1f}%)</b>; scale out through the
<b>+8% winner-MFE zone (~{T2:,.0f})</b>, leave a runner for the drought path (~{T3:,.0f}). <b>Hard stop &minus;5% (~{STOP:,.0f})</b> —
the {len(events)-n_deep_mae} winners never drew down beyond about &minus;2% in 21 sessions, so a &minus;5% stop cleanly cuts the 2015/2013 failures
while barely grazing a winner. <b>Time stop ~session 21:</b> the edge is front-loaded and the median turns negative by day 42 — only hold past three
weeks if price is making new highs on a rising 65-day (the 2010/2012 trend path). <b>Soft invalidation:</b> a 2-day close back below the 65-day MA
({m65:,.0f}) voids the reclaim.""")
M = storm("M", "Mechanics &amp; caveats", f"""Instrument: ZS front-month (roll July→November per your calendar). The study is built on the
<b>CBOT continuous series you supplied</b>, spliced with live ZS=F for dates after the file. Analogs are deduped to non-overlapping events
&ge;21 sessions apart; forward returns are close-to-close from the signal session. <b>Honest caveats:</b> n={len(events)} is thin and one regime
(all summer weather markets); the &minus;13% 2015 tail is the entire reason for the stop and small size; the "prolonged range" filter
(40-day band &le;{int(BAND_MAX*100)}%) involves judgment — loosening it to 15% adds three more events without changing the front-loaded shape. Not investment advice.""")
storm_html = S + T + O + R + M

# trade parameters
trows = [
    ("Position", "LONG ZS (soybean front-month)", ""),
    ("Entry", f"~{px:,.0f}", f"at the {asof_str} close (signal session)"),
    ("Sizing", "Modest / tactical", f"weather-market rental · n={len(events)} with a &minus;13% tail"),
    ("Target 1", f"{T1:,.0f}  (+{to200:.1f}%)", "the trailing 200-day high — first overhead"),
    ("Target 2", f"{T2:,.0f}  (+8.0%)", "median favorable excursion of the winners"),
    ("Target 3 (runner)", f"{T3:,.0f}  (+15%)", "drought-extension path (2010 / 2012)"),
    ("Hard stop", f"{STOP:,.0f}  (&minus;5.0%)", "caps the 2015-style tail; winners never breached &minus;2% in 21d"),
    ("Soft invalidation", f"2-day close &lt; {m65:,.0f}", "back below the 65-day MA voids the reclaim"),
    ("Time stop", "~Session 21", "edge is front-loaded; median negative by day 42"),
]
trade_html = ""
for k, v, n in trows:
    trade_html += (f'<div class="trow"><div class="tk">{k}</div><div class="tv">{v}</div>'
                   f'<div class="tn">{n}</div></div>')

# forward-return stats table
head = "".join(f"<th>{h}d</th>" for h in H)
def statrow(key, fmt, cls=""):
    cells = "".join(f'<td class="{cls}">{fmt(stat[h])}</td>' for h in H)
    return cells
srows = (
    f'<tr><td class="lft">Median</td>{statrow("med", lambda s: f"{s["med"]:+.1f}%")}</tr>'
    f'<tr><td class="lft">Win rate</td>{statrow("win", lambda s: f"{s["win"]:.0f}%")}</tr>'
    f'<tr><td class="lft">Mean</td>{statrow("mean", lambda s: f"{s["mean"]:+.1f}%")}</tr>'
    f'<tr><td class="lft">Worst</td>{statrow("mn", lambda s: f"{s["mn"]:+.1f}%")}</tr>'
    f'<tr><td class="lft">Best</td>{statrow("mx", lambda s: f"{s["mx"]:+.1f}%")}</tr>'
)

# analog detail table
def cell(v, pct=True):
    if v is None: return '<td>–</td>'
    cls = "up" if v >= 0 else "dn"
    return f'<td class="{cls}">{v:+.1f}%</td>'
arows = ""
for e in events:
    arows += (f'<tr><td class="lft">{e["date"]}</td>{cell(e["f5"])}{cell(e["f10"])}{cell(e["f21"])}'
              f'{cell(e["f42"])}{cell(e["f63"])}<td class="up">{e["mfe21"]:+.1f}%</td>'
              f'<td class="dn">{e["mae21"]:+.1f}%</td><td class="dn">{e["mae42"]:+.1f}%</td></tr>')

spag_json = json.dumps(paths, separators=(",", ":"))
med_json = json.dumps(band_med); lo_json = json.dumps(band_lo); hi_json = json.dumps(band_hi)

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Soybean Summer-Thrust STORM</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:19px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}} .grn{{color:#1B7A43}} .red{{color:#B22222}}
.wrap{{max-width:1150px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 14px;max-width:1000px}}
.scard{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:14px 18px;margin-bottom:16px}}
.sect-h{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.7px;margin-bottom:11px}}
.chk{{display:flex;align-items:center;gap:10px;padding:7px 0;border-bottom:1px solid #F5EFE4;font-size:12.5px}}
.cmk{{font-weight:900;width:18px;text-align:center;font-size:14px}}
.chk.ok .cmk{{color:#1B7A43}} .chk.no .cmk{{color:#B22222}}
.clbl{{flex:1;color:#2C1A0A}} .cval{{font-weight:700;font-variant-numeric:tabular-nums;color:#5C4A38}}
.st{{margin-bottom:14px}}
.st-h{{font-size:13px;font-weight:800;color:#2C1A0A;display:flex;align-items:center;gap:9px;margin-bottom:5px}}
.st-l{{background:{ACCENT};color:#fff;width:22px;height:22px;border-radius:5px;display:inline-flex;align-items:center;justify-content:center;font-size:13px;font-weight:900}}
.st-b{{font-size:12.5px;color:#3C2A1A;line-height:1.6;padding-left:31px}}
.opts{{margin:0;padding-left:18px}} .opts li{{margin:3px 0}}
.grid2{{display:flex;gap:16px;flex-wrap:wrap}}
.g-l{{flex:1.3;min-width:340px}} .g-r{{flex:1;min-width:300px}}
table.t{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.t th{{background:#2C1A0A;color:#F5DEB3;padding:7px 6px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}}
table.t th.lft,table.t td.lft{{text-align:left}}
table.t td{{padding:6px 6px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.t tr:hover td{{background:#FBF6EC}}
.up{{color:#1B7A43}} .dn{{color:#B22222}}
.trbox{{background:#12100B;border-radius:8px;padding:6px 0;overflow:hidden}}
.trow{{display:grid;grid-template-columns:150px 200px 1fr;gap:10px;padding:8px 18px;border-bottom:1px solid #262019;align-items:baseline}}
.trow:last-child{{border-bottom:none}}
.tk{{font-size:10px;font-weight:700;color:#B8A98A;text-transform:uppercase;letter-spacing:.4px}}
.tv{{font-size:13px;font-weight:800;color:#F5DEB3;font-variant-numeric:tabular-nums}}
.tn{{font-size:11px;color:#94886F;line-height:1.4}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55}}
.chart-wrap{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:8px;margin-bottom:16px}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div style="margin:2px 2px 12px"><a href="reports/AQI-Soybean-Summer-Thrust-STORM.pdf" download
     style="display:inline-flex;align-items:center;gap:7px;background:{ACCENT};color:#fff;font-weight:700;font-size:12px;padding:8px 15px;border-radius:6px;text-decoration:none">&#11015; Download PDF</a></div>
  <div class="intro">You flagged the July 2026 soybean rally and asked for the analogs and a STORM verdict. The trigger, precisely: a
  <b>&ge;4% three-day thrust</b> that <b>freshly crosses back above the 65-day MA</b>, emerging from a <b>prolonged summer range</b>
  (June–August), while <b>still below the trailing 200-day price high</b>. Below is the current-setup scorecard, every prior analog in the
  CBOT continuous history, the forward-return distribution with its MFE/MAE profile, and the execution decision.</div>

  <div class="scard">
    <div class="sect-h">Current setup — {asof_str}</div>
    {chk_html}
  </div>

  {storm_html}

  <div class="chart-wrap">
    <div class="sect-h" style="padding:6px 8px 0">Forward paths from every prior thrust · indexed to signal close = 100 · 0–{SPAG_H} sessions</div>
    <div id="spag" style="height:420px"></div>
  </div>

  <div class="grid2">
    <div class="g-l">
      <div class="sect-h">Analog detail — forward returns &amp; excursions</div>
      <table class="t"><thead><tr><th class="lft">Signal date</th><th>+5d</th><th>+10d</th><th>+21d</th><th>+42d</th><th>+63d</th><th>MFE 21d</th><th>MAE 21d</th><th>MAE 42d</th></tr></thead>
      <tbody>{arows}</tbody></table>
      <div class="note"><b>MFE/MAE</b> = the best / worst close-to-close excursion within the first 21 (or 42) sessions. Note how the four
      winners barely drew down (MAE 21d near zero) while the failures went red early — that separation is what the &minus;5% stop exploits.</div>
    </div>
    <div class="g-r">
      <div class="sect-h">Forward-return distribution</div>
      <table class="t"><thead><tr><th class="lft">Horizon</th>{head}</tr></thead><tbody>{srows}</tbody></table>
      <div class="note">The shape is a <b>hump</b>: a front-loaded edge through ~2–3 weeks, a fade into day 42, a partial recovery by day 63.
      That is why this is sized and clocked as a rental.</div>
    </div>
  </div>

  <div style="margin-top:16px">
    <div class="sect-h">Execution parameters</div>
    <div class="trbox">{trade_html}</div>
    <div class="note">Tracked live in the <a href="live_protocol.html">🟢 Live Trading Protocol</a>. Levels update with price; the entry locks at the signal-session close.</div>
  </div>
</div>
{chrome_ftr}
<script>
const PATHS={spag_json}, MED={med_json}, LO={lo_json}, HI={hi_json};
const xs=MED.map((_,k)=>k);
const traces=[];
traces.push({{x:xs.concat(xs.slice().reverse()),y:HI.concat(LO.slice().reverse()),fill:'toself',
  fillcolor:'rgba(90,115,2,0.10)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
PATHS.forEach(p=>{{traces.push({{x:p.y.map((_,k)=>k),y:p.y,mode:'lines',name:p.date,
  line:{{width:1.2,color:'rgba(120,110,90,0.55)'}},hovertemplate:p.date+' · s%{{x}} · %{{y:.1f}}<extra></extra>'}});}});
traces.push({{x:xs,y:MED,mode:'lines',name:'Median',line:{{width:3.5,color:'{ACCENT}'}},
  hovertemplate:'median · s%{{x}} · %{{y:.1f}}<extra></extra>'}});
traces.push({{x:[0],y:[100],mode:'markers',name:'Signal',marker:{{size:9,color:'{GOLD}'}},hoverinfo:'skip'}});
Plotly.newPlot('spag',traces,{{
  margin:{{l:44,r:12,t:8,b:38}},paper_bgcolor:'#fff',plot_bgcolor:'#fff',
  xaxis:{{title:'Sessions from signal',gridcolor:'#F0E6D3',zeroline:false}},
  yaxis:{{title:'Indexed (signal=100)',gridcolor:'#F0E6D3'}},
  font:{{family:'Inter',size:11,color:'#5C4A38'}},
  legend:{{orientation:'h',y:-0.16,font:{{size:9}}}},
  shapes:[{{type:'line',x0:0,x1:{SPAG_H},y0:100,y1:100,line:{{color:'#C8A97A',width:1,dash:'dot'}}}}]
}},{{displayModeBar:false,responsive:true}});
</script>
</body></html>"""

out = WEB / "soybean_storm.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)")


# ── Branded PDF (reportlab + matplotlib chart) ───────────────────────────────
def build_pdf():
    import tempfile
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                    TableStyle, Image, HRFlowable, KeepTogether)

    TEAL = colors.HexColor("#1B7A6E"); GREEN = colors.HexColor("#5A7302")
    DARK = colors.HexColor("#2C1A0A"); TAN = colors.HexColor("#8B6F47")
    UP = colors.HexColor("#1B7A43"); DN = colors.HexColor("#B22222")
    CREAM = colors.HexColor("#F7F3EC")

    # -- forward-paths chart -> PNG --
    fig, ax = plt.subplots(figsize=(7.2, 3.5), dpi=150)
    xs = list(range(SPAG_H + 1))
    ax.fill_between(xs, band_lo, band_hi, color="#5A7302", alpha=0.10, lw=0)
    for p in paths:
        ax.plot(range(len(p["y"])), p["y"], color="#7A6E5A", alpha=0.5, lw=0.9)
    ax.plot(xs, band_med, color="#5A7302", lw=2.6, label="Median")
    ax.axhline(100, color="#C8A97A", ls=":", lw=1)
    ax.scatter([0], [100], color="#B8860B", s=42, zorder=5)
    ax.set_xlabel("Sessions from signal", fontsize=9)
    ax.set_ylabel("Indexed (signal = 100)", fontsize=9)
    ax.set_xlim(0, SPAG_H); ax.tick_params(labelsize=8)
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    ax.grid(True, color="#F0E6D3", lw=0.6)
    fig.tight_layout()
    chart_png = Path(tempfile.gettempdir()) / "aq_soybean_chart.png"
    fig.savefig(chart_png, bbox_inches="tight"); plt.close(fig)

    pdf_path = WEB / "reports" / "AQI-Soybean-Summer-Thrust-STORM.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)

    def _clean(s):   # HTML-ish -> reportlab-safe (keep <b>/<i>)
        for a, b in [("&minus;", "-"), ("&ge;", ">="), ("&le;", "<="), ("&amp;", "&"),
                     ("&ndash;", "-"), ("&asymp;", "~"), ("–", "-"), ("—", "-"),
                     ("×", "x"), ("·", "-"), ("≥", ">="), ("≤", "<=")]:
            s = s.replace(a, b)
        return s

    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica",
                          fontSize=9.2, leading=13.5, textColor=DARK, spaceAfter=6)
    h = ParagraphStyle("h", parent=ss["Heading2"], fontName="Helvetica-Bold",
                       fontSize=11, textColor=GREEN, spaceBefore=8, spaceAfter=4)
    title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=19,
                           textColor=DARK, leading=22, spaceAfter=2)
    sub = ParagraphStyle("sub", fontName="Helvetica-Oblique", fontSize=10.5,
                         textColor=TAN, spaceAfter=8)
    small = ParagraphStyle("small", fontName="Helvetica", fontSize=7.6,
                           textColor=TAN, leading=10)

    def storm_p(letter, name, txt):
        return Paragraph(f'<b><font color="#5A7302">{letter}</font> &nbsp; {name}.</b> {_clean(txt)}', body)

    elems = []
    elems.append(Paragraph("Soybeans - Summer-Thrust STORM", title))
    elems.append(Paragraph("A &ge;4% 3-day thrust that reclaims the 65-day MA out of a prolonged summer range, "
                           "below the 200-day high - every analog, the forward-return distribution &amp; the verdict".replace("&ge;", ">=").replace("&amp;", "&"), sub))
    elems.append(Paragraph(f'<b>AQI-RN Soybean-STORM</b> &nbsp;|&nbsp; {asof_str} &nbsp;|&nbsp; '
                           f'Data: CBOT continuous (user CSV) + live ZS=F &nbsp;|&nbsp; n={len(events)} analogs since 2010', small))
    elems.append(HRFlowable(width="100%", thickness=1.2, color=TEAL, spaceBefore=6, spaceAfter=8))

    vcol = UP if all_go else DN
    elems.append(Table([[Paragraph(f'<b><font color="white">VERDICT: {verdict}</font></b>', body),
                         Paragraph(f'<font color="white">Wtd read: 10d {med10:+.1f}% / {stat[10]["win"]:.0f}% win '
                                   f'- 42d fade {med42:+.1f}% / {win42:.0f}% - stop {STOP:,.0f}</font>', small)]],
                        colWidths=[2.5*inch, 4.3*inch],
                        style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), vcol),
                                          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                          ("LEFTPADDING", (0, 0), (-1, -1), 10),
                                          ("TOPPADDING", (0, 0), (-1, -1), 7),
                                          ("BOTTOMPADDING", (0, 0), (-1, -1), 7)])))
    elems.append(Spacer(1, 8))

    # scorecard
    elems.append(Paragraph("Current setup - " + asof_str, h))
    sc_rows = [["", "Condition", "Reading"]]
    for lbl, val, ok in checks:
        sc_rows.append(["PASS" if ok else "MISS", _clean(lbl), _clean(str(val))])
    sct = Table(sc_rows, colWidths=[0.6*inch, 4.0*inch, 2.2*inch])
    sct.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.6),
        ("TEXTCOLOR", (0, 0), (-1, 0), TAN), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#C8A97A")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CREAM]),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    for i, (_, _, ok) in enumerate(checks, 1):
        sct.setStyle(TableStyle([("TEXTCOLOR", (0, i), (0, i), UP if ok else DN),
                                 ("FONTNAME", (0, i), (0, i), "Helvetica-Bold")]))
    elems.append(sct); elems.append(Spacer(1, 6))

    elems.append(storm_p("S", "Situation",
        f"On {asof_str}, front-month soybeans closed at <b>{px:,.0f}</b>, capping a <b>{r3_now:+.1f}% three-day thrust</b> "
        f"that carried price back above its 65-day MA ({m65:,.0f}) for the first time in weeks. The move broke out of a "
        f"prolonged, tight summer range (prior-40-day band ~{band_now:.0f}% wide) and sits <b>{to200:.1f}% below the trailing "
        f"200-day high ({h200:,.0f})</b>, so there is room overhead. Seasonally this is the heart of the US growing-season "
        f"weather market (Jun-Aug pollination and pod-set). All five trigger conditions are satisfied at once."))
    elems.append(storm_p("T", "Tension",
        f"The edge is <b>front-loaded</b>: median {med10:+.1f}% / {stat[10]['win']:.0f}% win by 10 sessions, then it decays into "
        f"a mid-cycle fade (median {med42:+.1f}% / {win42:.0f}% win at 42 sessions), with a partial recovery by day 63. One "
        f"analog (Aug 2015) ran -13% as the scare faded into a record crop. Summer thrusts are rentals, not investments - "
        f"unless weather converts one into a trend (2012 ran +20%)."))
    elems.append(storm_p("O", "Options",
        f"(1) Stand down - respects the tail but forgoes the {stat[10]['win']:.0f}% front-loaded edge. "
        f"(2) Wait for a close above the 200-day high ({h200:,.0f}) - cleanest, sacrifices the first {to200:.1f}%. "
        f"(3) <b>Starter long here, defined risk (recommended)</b> - enter at the close, rent the thrust, scale into strength, "
        f"hard-stop the tail. (4) Call spread - convex, caps the premium at risk."))
    elems.append(storm_p("R", "Recommendation",
        f"Execute a <b>tactical long at the {asof_str} close (~{px:,.0f})</b>, sized modestly (n={len(events)} with a -13% tail). "
        f"First objective the 200-day high <b>{T1:,.0f} (+{to200:.1f}%)</b>; scale out through the +8% winner-MFE zone (~{T2:,.0f}), "
        f"leave a runner for the drought path (~{T3:,.0f}). <b>Hard stop -5% (~{STOP:,.0f})</b> - the winners never drew down "
        f"beyond ~-2% in 21 sessions, so a -5% stop cleanly cuts the 2015/2013 failures. <b>Time stop ~session 21</b>: hold past "
        f"three weeks only on new highs / a rising 65-day. Soft invalidation: a 2-day close back below the 65-day MA ({m65:,.0f})."))
    elems.append(storm_p("M", "Mechanics",
        f"Instrument ZS front-month (roll Jul->Nov). Built on the CBOT continuous series you supplied, spliced with live ZS=F. "
        f"Analogs deduped to non-overlapping events >=21 sessions apart; forward returns close-to-close from the signal session. "
        f"Honest caveats: n={len(events)} is thin and one seasonal regime; the -13% 2015 tail is the reason for the stop and small "
        f"size; the prolonged-range filter (40-day band <={int(BAND_MAX*100)}%) involves judgment. Not investment advice."))

    elems.append(Paragraph("Forward paths from every prior thrust (indexed to signal = 100)", h))
    elems.append(Image(str(chart_png), width=6.9*inch, height=3.35*inch))
    elems.append(Spacer(1, 6))

    # distribution table
    elems.append(Paragraph("Forward-return distribution", h))
    dhead = ["Horizon"] + [f"{hh}d" for hh in H]
    def _row(lbl, key, fmt):
        return [lbl] + [fmt(stat[hh][key]) for hh in H]
    dist = [dhead,
            _row("Median", "med", lambda v: f"{v:+.1f}%"),
            _row("Win rate", "win", lambda v: f"{v:.0f}%"),
            _row("Mean", "mean", lambda v: f"{v:+.1f}%"),
            _row("Worst", "mn", lambda v: f"{v:+.1f}%"),
            _row("Best", "mx", lambda v: f"{v:+.1f}%")]
    dt = Table(dist, colWidths=[0.95*inch] + [0.72*inch]*len(H))
    dt.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, 0), DARK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#F5DEB3")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CREAM]),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    elems.append(dt); elems.append(Spacer(1, 8))

    # analog table
    elems.append(Paragraph("Analog detail - forward returns &amp; excursions", h))
    an = [["Signal date", "+5d", "+10d", "+21d", "+42d", "+63d", "MFE 21d", "MAE 21d", "MAE 42d"]]
    for e in events:
        an.append([e["date"], f'{e["f5"]:+.1f}%', f'{e["f10"]:+.1f}%', f'{e["f21"]:+.1f}%',
                   f'{e["f42"]:+.1f}%', (f'{e["f63"]:+.1f}%' if e["f63"] is not None else "-"),
                   f'{e["mfe21"]:+.1f}%', f'{e["mae21"]:+.1f}%', f'{e["mae42"]:+.1f}%'])
    at = Table(an, colWidths=[1.0*inch] + [0.72*inch]*8)
    at.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("BACKGROUND", (0, 0), (-1, 0), DARK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#F5DEB3")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CREAM]),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)]))
    elems.append(at); elems.append(Spacer(1, 8))

    # execution box
    ex = [["Parameter", "Level", "Rationale"],
          ["Position", "LONG ZS (soybean front-month)", ""],
          ["Entry", f"~{px:,.0f}", f"at the {asof_str} close (signal session)"],
          ["Sizing", "Modest / tactical", f"weather-market rental; n={len(events)} with a -13% tail"],
          ["Target 1", f"{T1:,.0f}  (+{to200:.1f}%)", "the trailing 200-day high"],
          ["Target 2", f"{T2:,.0f}  (+8.0%)", "median favorable excursion of the winners"],
          ["Target 3 (runner)", f"{T3:,.0f}  (+15%)", "drought-extension path (2010 / 2012)"],
          ["Hard stop", f"{STOP:,.0f}  (-5.0%)", "caps the 2015-style tail"],
          ["Soft invalidation", f"2-day close < {m65:,.0f}", "back below the 65-day MA"],
          ["Time stop", "~Session 21", "edge front-loaded; median negative by day 42"]]
    ext = Table(ex, colWidths=[1.5*inch, 2.1*inch, 3.2*inch])
    ext.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.4),
        ("BACKGROUND", (0, 0), (-1, 0), GREEN), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (1, 1), (1, -1), "Helvetica-Bold"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CREAM]),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    elems.append(KeepTogether([Paragraph("Execution parameters", h), Spacer(1, 4), ext]))

    def _decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(TEAL); canvas.rect(0, 10.55*inch, letter[0], 0.45*inch, fill=1, stroke=0)
        canvas.setFillColor(colors.white); canvas.setFont("Helvetica-Bold", 11)
        canvas.drawString(0.6*inch, 10.68*inch, "ALPHA QUERY INTELLIGENCE")
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(letter[0]-0.6*inch, 10.69*inch, "Technical Research - Soybean STORM")
        canvas.setFillColor(TAN); canvas.setFont("Helvetica", 7)
        canvas.drawString(0.6*inch, 0.45*inch, "AlphaQuery Intelligence - research, not investment advice - "
                          "built on the user CSV spliced with live ZS=F")
        canvas.drawRightString(letter[0]-0.6*inch, 0.45*inch, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(pdf_path), pagesize=letter,
                            topMargin=1.15*inch, bottomMargin=0.75*inch,
                            leftMargin=0.6*inch, rightMargin=0.6*inch,
                            title="Alpha Query - Soybean Summer-Thrust STORM", author="Alpha Query Intelligence")
    doc.build(elems, onFirstPage=_decorate, onLaterPages=_decorate)
    print(f"Saved: {pdf_path}  ({pdf_path.stat().st_size:,} bytes)")

try:
    build_pdf()
except Exception as e:
    print(f"PDF build skipped: {e}")
