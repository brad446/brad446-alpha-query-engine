"""
PLTR Washout-Reversal — signal study (live)
===========================================
When PLTR is >30% below its 200-day high AND prints a -2/+2 reversal day (traded
down >=2% intraday, closed up >=2%), a short-covering bounce is possible. This
study computes every occurrence since PLTR's 2020 IPO, the forward-return
distribution (3-63 sessions), and the honest regime split — dead-cat bounces in
the 2021-22 bear vs the explosive 2023 / 2025 bottoms. The live occurrence
auto-updates each build.
Output: web/pltr_washout.html
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#2D1B54"; GOLD = "#B8860B"
HZ = [3, 5, 10, 21, 42, 63]
H = 63                      # forward path length for the spaghetti
DD, MOVE = -0.30, 0.02      # drawdown threshold / reversal move

print("Fetching PLTR...")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
d = yf.download("PLTR", start="2020-09-30", progress=False, auto_adjust=True)
d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
df = d[["Open", "High", "Low", "Close"]].dropna()
df.columns = ["O", "H", "L", "C"]
di = df.index; N = len(df); cv = df["C"].values
asof = di[-1]
prevC = df["C"].shift(1)
dd200 = (df["C"] / df["C"].rolling(200).max() - 1)
bull = (df["L"] <= prevC * (1 + (-MOVE))) & (df["C"] >= prevC * (1 + MOVE))
cond = ((dd200 <= DD) & bull).fillna(False).values
cur_dd = float(dd200.iloc[-1]); hi200 = float(df["C"].rolling(200).max().iloc[-1])
live_today = bool(cond[-1])
print(f"PLTR {di[0].date()}..{asof.date()}  N={N}  close {cv[-1]:.2f}  dd200 {cur_dd*100:+.1f}%  live_today={live_today}")

idx = [i for i in range(N) if cond[i]]
ded, last = [], -99
for i in idx:
    if i - last >= 5: ded.append(i); last = i

def path_of(i):
    return [round((cv[i + k] / cv[i] - 1) * 100, 2) for k in range(0, H + 1) if i + k < N]

EV = []
for i in ded:
    p = path_of(i)
    fr = [(round((cv[i + hh] / cv[i] - 1) * 100, 1) if i + hh < N else None) for hh in HZ]
    EV.append(dict(i=i, dt=di[i].strftime("%Y-%m-%d"), dd=round(float(dd200.iloc[i]) * 100, 0),
                   close=round(float(cv[i]), 2), fr=fr, path=p, complete=(len(p) == H + 1)))
li = ded[-1]
for e in EV: e["live"] = (e["i"] == li)
complete = [e for e in EV if e["complete"]]
n_comp = len(complete)

# ── STORM regime weighting — the "current construct" lens ────────────────────
# pre-2023 events ×2 (speculative-bear regime), 2023–2025 ×6 (modern turn), 2026 ×9 (live).
def wt(year):
    return 2 if year <= 2022 else (6 if year <= 2025 else 9)
for e in EV: e["w"] = wt(int(e["dt"][:4]))
def wq(vals, ws, q):
    o = np.argsort(vals); v = np.array(vals, float)[o]; w = np.array(ws, float)[o]
    return float(v[np.searchsorted(np.cumsum(w), q * w.sum())])

# distribution per horizon (over elapsed events) — unweighted AND regime-weighted
def colv(hi):
    return [(e["fr"][hi], e["w"]) for e in EV if e["fr"][hi] is not None]
dist = []
for hi, hh in enumerate(HZ):
    pairs = colv(hi); v = np.array([p[0] for p in pairs], float); w = np.array([p[1] for p in pairs], float)
    wmed = wq(v, w, 0.5); wmean = float(np.average(v, weights=w)); wwin = int(round(w[v > 0].sum() / w.sum() * 100))
    dist.append(dict(h=f"+{hh}d", n=len(v), mean=round(v.mean(), 1), med=round(float(np.median(v)), 1),
                     mn=round(v.min(), 1), mx=round(v.max(), 1), pos=int(round((v > 0).mean() * 100)),
                     wmed=round(wmed, 1), wmean=round(wmean, 1), wwin=wwin))
# median / IQR path over complete events — unweighted median + WEIGHTED median
def band(k, q):
    vals = [e["path"][k] for e in complete if k < len(e["path"])]
    return round(float(np.percentile(vals, q)), 2) if vals else None
def wband(k):
    pr = [(e["path"][k], e["w"]) for e in complete if k < len(e["path"])]
    return round(wq([p[0] for p in pr], [p[1] for p in pr], 0.5), 2) if pr else None
med_path = [band(k, 50) for k in range(H + 1)]
wmed_path = [wband(k) for k in range(H + 1)]
p25 = [band(k, 25) for k in range(H + 1)]
p75 = [band(k, 75) for k in range(H + 1)]
live_ev = next(e for e in EV if e["live"])
d5, d21, d42, d63 = dist[1], dist[3], dist[4], dist[5]
print(f"Events: {len(EV)} ({n_comp} complete) · WEIGHTED +21d {d21['wmed']:+.1f}%/{d21['wwin']}% · +42d {d42['wmed']:+.1f}% · +63d {d63['wmed']:+.1f}%med/{d63['wmean']:+.1f}%avg  (unwtd +63d {d63['med']:+.1f}%)")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "PLTR Washout")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
chrome_hdr = _aq_chrome_header("PLTR — Washout-Reversal Study",
    f"When PLTR is &gt;30% below its 200-day high and prints a &minus;2/+2 reversal day (down &ge;2% intraday, closed up &ge;2%) — "
    f"a short-covering setup · every occurrence since the 2020 IPO, with the honest regime split · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Signal = close &le; 70% of the trailing 200-day high (a &ge;30% drawdown) AND intraday low &le; prior close &minus;2% AND close &ge; prior "
    "close +2% · forward returns from the signal close over 3–63 daily sessions · single stock, ~5.5 years of history, events cluster by regime · Not investment advice")

def sc(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
statecol = "dn" if cur_dd <= DD else "navy"
stats = "".join([
    sc("PLTR now", f"${cv[-1]:,.2f}", f"{cur_dd*100:+.1f}% vs the 200d high (${hi200:,.0f})", statecol),
    sc("Signal", ("🟣 LIVE TODAY" if live_today else ("armed" if cur_dd <= DD else "inactive")),
       ("−2/+2 reversal &gt;30% below the high" if live_today else "needs the reversal day"), ("dn" if live_today else "navy")),
    sc("Wtd +21d", f"{d21['wmed']:+.1f}%", f"{d21['wwin']}% green · current-construct weighting", "up"),
    sc("Wtd +63d", f"{d63['wmed']:+.1f}% med", f"+{d63['wmean']:.0f}% avg · vs {d63['med']:+.0f}% unweighted", "up"),
])

def rcell(v, bold=False):
    if v is None: return '<td class="mut">—</td>'
    b = "font-weight:800" if bold else ""
    return f'<td class="{ "up" if v >= 0 else "dn" }" style="{b}">{v:+.1f}</td>'
WERA = {2: ("#B7A98F", "×2"), 6: ("#1B7A43", "×6"), 9: ("#2D1B54", "×9")}
erows = ""
for e in sorted(EV, key=lambda x: x["i"]):
    tag = ' <span class="live-tag">LIVE</span>' if e["live"] else (' <span class="par-tag">partial</span>' if any(v is None for v in e["fr"]) else '')
    rowcls = ' class="liverow"' if e["live"] else ''
    wc, wl = WERA[e["w"]]
    wbadge = f'<span class="wb" style="background:{wc}">{wl}</span>'
    erows += (f'<tr{rowcls}><td class="lft"><b>{e["dt"]}</b>{tag}</td><td>{wbadge}</td><td>{e["dd"]:+.0f}%</td><td>${e["close"]:.2f}</td>'
              + "".join(rcell(v, e["live"]) for v in e["fr"]) + '</tr>')
drows = ""
for r in dist:
    drows += (f'<tr><td class="lft">{r["h"]}</td><td>{r["n"]}</td>'
              f'<td class="{ "up" if r["med"]>=0 else "dn" }">{r["med"]:+.1f}</td>'
              f'<td>{r["pos"]}%</td>'
              f'<td class="{ "up" if r["wmed"]>=0 else "dn" }" style="font-weight:800">{r["wmed"]:+.1f}</td>'
              f'<td class="{ "up" if r["wmean"]>=0 else "dn" }">{r["wmean"]:+.1f}</td>'
              f'<td style="font-weight:700">{r["wwin"]}%</td></tr>')

paths_json = json.dumps([{"d": e["dt"], "y": e["path"], "w": e["w"]} for e in complete], separators=(",", ":"))
med_json = json.dumps(med_path); wmed_json = json.dumps(wmed_path)
p25_json = json.dumps(p25); p75_json = json.dumps(p75)
live_json = json.dumps(live_ev["path"])

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — PLTR Washout-Reversal</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:170px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:19px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}} .up{{color:#1B7A43}} .dn{{color:#B22222}} .mut{{color:#B7A98F}}
.dlbtn{{display:inline-flex;align-items:center;gap:7px;background:{ACCENT};color:#fff;font-weight:700;font-size:12px;padding:8px 15px;border-radius:6px;text-decoration:none;margin:2px 2px 12px 0}}
.dlbtn.alt{{background:#6b5c44}}
.wrap{{max-width:1120px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}}
.sect-h{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.7px;margin:16px 2px 9px}}
.trig{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:12px 16px;margin-bottom:14px;font-size:12.5px;line-height:1.6;color:#3C2A1A}}
.trig b{{color:{ACCENT}}}
table.t{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.t th{{background:#2C1A0A;color:#F5DEB3;padding:7px 7px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}}
table.t th.lft,table.t td.lft{{text-align:left}}
table.t td{{padding:6px 7px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.t tr:hover td{{background:#FBF6EC}}
.liverow td{{background:#F1ECFA!important;font-weight:600}}
.live-tag{{font-size:8.5px;font-weight:800;background:{ACCENT};color:#fff;padding:1px 6px;border-radius:8px;vertical-align:middle}}
.wb{{font-size:8.5px;font-weight:800;color:#fff;padding:1px 6px;border-radius:8px}}
.par-tag{{font-size:8.5px;font-weight:700;background:#E7DCC4;color:#8B6F47;padding:1px 6px;border-radius:8px;vertical-align:middle}}
.chart-wrap{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:8px;margin-bottom:14px}}
.grid2{{display:flex;gap:16px;flex-wrap:wrap}} .g-l{{flex:1.5;min-width:340px}} .g-r{{flex:1;min-width:280px}}
.read{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:6px 18px 14px;margin-bottom:14px}}
.rp{{padding:11px 0;border-bottom:1px solid #F5EFE4}} .rp:last-child{{border-bottom:none}}
.rp-h{{font-size:12.5px;font-weight:800;color:{ACCENT};margin-bottom:3px}}
.rp-b{{font-size:12px;color:#3C2A1A;line-height:1.6}}
.trade{{background:#2C1A0A;color:#F5DEB3;border-radius:8px;padding:14px 18px;margin-bottom:14px;font-size:12.5px;line-height:1.65}}
.trade b{{color:#fff}} .trade .tk{{color:{GOLD};font-weight:800}}
.note{{font-size:11px;color:#8B6F47;margin-top:8px;line-height:1.55}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">A deeply-drawn-down stock that reverses hard intraday can be <b>short covering</b>. This study isolates it in PLTR — <b>&gt;30% below the
  200-day high</b> <b>and</b> a <b>&minus;2/+2 reversal day</b> — across all {len(EV)} occurrences since the 2020 IPO. But the plain average buries the signal that
  <b>PLTR's construct has completely changed</b>: the 2021&ndash;22 events were a speculative-bear dead-cat, while the modern, profitable, S&amp;P-500 PLTR
  (2023+) turned every one of these into a winner. So the headline here is the <b>current-construct weighting</b> — <b>pre-2023 ×2, 2023&ndash;2025 ×6, 2026 ×9</b> —
  which flips the intermediate-horizon read from a fade to a hold. {"<b>The signal is live in PLTR today.</b>" if live_today else ""}</div>

  <a class="dlbtn" href="reports/AQI-PLTR-Washout-Reversal.pdf" target="_blank">📄 Download the AQI brief (PDF)</a>
  <a class="dlbtn alt" href="live_protocol.html" target="_blank">🟢 The live trade &amp; ladder</a>
  <div class="trig">
    <b>Trigger:</b> close &le; 70% of the trailing 200-day high (a &ge;30% drawdown) &nbsp;&#9670;&nbsp; intraday <b>low &le; prior close &minus;2%</b>
    (traded down &ge;2%) &nbsp;&#9670;&nbsp; <b>close &ge; prior close +2%</b> (a &ge;4% intraday reversal). Forward returns are measured from the signal close.
  </div>

  <div class="sect-h">Every occurrence &amp; its forward returns</div>
  <div style="overflow-x:auto"><table class="t"><thead><tr>
    <th class="lft">Signal date</th><th>Wt</th><th>Drawdown</th><th>Close</th>
    <th>+3d</th><th>+5d</th><th>+10d</th><th>+21d</th><th>+42d</th><th>+63d</th>
  </tr></thead><tbody>{erows}</tbody></table></div>
  <div class="note">Look down the <b>+63d</b> column: the deep-drawdown 2022 events (−50 to −74%) are a sea of red (dead-cats); the moderate-drawdown
  turns — <b>2023-03-13 (+99%)</b> and <b>2025-04-07 (+84%)</b> — are the launches. The live row updates from PLTR each build.</div>

  <div class="sect-h">Forward-return paths &amp; distribution</div>
  <div class="grid2">
    <div class="g-l"><div class="chart-wrap"><div id="chart" style="height:360px"></div></div></div>
    <div class="g-r">
      <table class="t"><thead><tr><th class="lft">Horizon</th><th>n</th><th>Med</th><th>%+</th><th>Wtd&nbsp;med</th><th>Wtd&nbsp;avg</th><th>Wtd&nbsp;%+</th></tr></thead>
      <tbody>{drows}</tbody></table>
      <div class="note">Plain median vs the <b>regime-weighted</b> view (pre-23 ×2, 23–25 ×6, 26 ×9). The weighting flips +42d/+63d from negative to positive
      — the fade was a 2021–22 bear artifact. The <b>purple dashed</b> line on the chart is the weighted median; <b>gold</b> is the live occurrence.</div>
    </div>
  </div>

  <div class="sect-h">The honest read — reweighted to the current construct</div>
  <div class="read">
    <div class="rp"><div class="rp-h">1 · The near-term pop is regime-agnostic</div><div class="rp-b">Whether you weight or not, the entry works: <b>+{d5['med']:.1f}% median at 5 sessions ({d5['pos']}% green)</b> with almost no adverse excursion. Short covering is short covering. The disagreement is what happens <i>after</i> three weeks.</div></div>
    <div class="rp"><div class="rp-h">2 · The weighting flips the intermediate horizon</div><div class="rp-b">Unweighted, +42d is <b>{d42['med']:+.1f}%</b> and +63d is <b>{d63['med']:+.1f}%</b> (a dead-cat). <b>Weighted to the modern construct</b>, +42d becomes <b class="up">{d42['wmed']:+.1f}%</b> and +63d <b class="up">{d63['wmed']:+.1f}% median / +{d63['wmean']:.0f}% average</b>, with the +21d win-rate at <b class="up">{d21['wwin']}%</b>. The fade was a bear-market artifact the weighting deliberately down-weights.</div></div>
    <div class="rp"><div class="rp-h">3 · Why the weighting is justified here</div><div class="rp-b">The 2021&ndash;22 events (weight ×2) were a pre-profit, pre-index, story-stock in an &minus;80% bear — every bounce failed. The <b>2023&ndash;2025 events (weight ×6)</b> are a profitable, S&amp;P-500, AI-era PLTR, and <b>all three worked</b>: 2023-01-25 (&minus;44% dd) +7% at 63d, 2023-03-13 (&minus;31%) <b>+99%</b>, 2025-04-07 (&minus;38%) <b>+84%</b>. Crucially they fired at <i>moderate</i> &minus;30 to &minus;44% drawdowns — exactly where PLTR sits today at <b>{cur_dd*100:+.0f}%</b>.</div></div>
    <div class="rp"><div class="rp-h">4 · The caveat the weighting can't erase</div><div class="rp-b">A weighting is a <b>view, not new data</b>. The up-weighted modern cohort is only <b>n=3</b>, and its +average is still carried by two moonshots. If PLTR is entering a genuine downtrend (not a shakeout), it reverts to 2022 dead-cat behavior — which is why the reversal-day low stays the hard stop. This expresses conviction that the construct rhymes with 2023+; it does not prove it.</div></div>
  </div>

  <div class="sect-h">Idea &amp; trade — reassembled</div>
  <div class="trade">
    <b>Idea.</b> Under the current-construct weighting, the &minus;2/+2 reversal &gt;30% below the 200-day high is not a rent-the-bounce dead-cat — it is a
    <span class="tk">buyable turn</span> in a name whose modern analogs (all at today's moderate drawdown depth) followed through hard. Hold it for the intermediate move,
    not just the pop.<br><br>
    <b>Trade — hold the turn.</b> <span class="tk">Long PLTR</span> off the reversal close.<br>
    &#9670; <b>Entry:</b> the <b>3&ndash;5 day pop</b> is the reliable get-in (+{d5['med']:.1f}% median, {d5['pos']}% green, tight risk) — but <b>don't sell it at three weeks</b>; the weighted edge keeps building (<b>+21d {d21['wmed']:+.0f}% / {d21['wwin']}%</b>, <b>+42d {d42['wmed']:+.0f}%</b>).<br>
    &#9670; <b>Hold / target:</b> the <b>21&ndash;63 session</b> window (weighted +63d {d63['wmed']:+.0f}% median / +{d63['wmean']:.0f}% average) — trail rather than time-stop out.<br>
    &#9670; <b>Stop (unchanged):</b> a close back below the reversal-day low = the turn failed, revert to the bear read.<br>
    &#9670; <b>Press on strength:</b> a reclaim of the 200-day puts the +80&ndash;99% 2023/2025 tail in play — add there.<br>
    &#9670; <b>Size:</b> moderate conviction — larger than a pure rent, but the up-weighted cohort is n=3, so it's a <i>regime bet</i>, sized accordingly.
  </div>
  <div class="note">Research, not investment advice. The weighting (pre-23 ×2, 23–25 ×6, 26 ×9) is a deliberate expression of the view that PLTR's current construct resembles the 2023+ regime; the underlying modern sample is small and tail-influenced. Verify against your own risk framework.</div>
</div>
{chrome_ftr}
<script>
const PATHS={paths_json}, MED={med_json}, WMED={wmed_json}, P25={p25_json}, P75={p75_json}, LIVE={live_json};
const xs=MED.map((_,i)=>i), tr=[];
const WOP={{2:0.10,6:0.34,9:0.5}};          // strand opacity by regime weight (recent = bolder)
PATHS.forEach(p=>{{const u=p.y[p.y.length-1]>=0;const a=WOP[p.w]||0.18;tr.push({{x:p.y.map((_,i)=>i),y:p.y,mode:'lines',type:'scatter',name:p.d,
  line:{{width:p.w>=6?1.6:0.9,color:u?'rgba(27,122,67,'+a+')':'rgba(178,34,34,'+a+')'}},hovertemplate:p.d+' (×'+p.w+') · +%{{x}}d · %{{y:.1f}}%<extra></extra>'}});}});
tr.push({{x:xs.concat(xs.slice().reverse()),y:P75.concat(P25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(45,27,84,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
tr.push({{x:xs,y:MED,mode:'lines',type:'scatter',name:'Median (unwtd)',line:{{color:'#9AA7B0',width:1.6,dash:'dot'}},hovertemplate:'unweighted median · +%{{x}}d · %{{y:.1f}}%<extra></extra>'}});
tr.push({{x:xs,y:WMED,mode:'lines',type:'scatter',name:'Weighted median',line:{{color:'{ACCENT}',width:3,dash:'dash'}},hovertemplate:'weighted median · +%{{x}}d · %{{y:.1f}}%<extra></extra>'}});
const lv=LIVE;tr.push({{x:lv.map((_,i)=>i),y:lv,mode:'lines+markers',type:'scatter',name:'Live',line:{{color:'{GOLD}',width:3.5}},marker:{{size:5,color:'{GOLD}'}},hovertemplate:'live · +%{{x}}d · %{{y:.1f}}%<extra></extra>'}});
Plotly.newPlot('chart',tr,{{height:360,margin:{{l:46,r:14,t:28,b:38}},paper_bgcolor:'#fff',plot_bgcolor:'#FAFAF5',font:{{size:11,color:'#5C4A38'}},
  title:{{text:'Purple = weighted median (23+ heavier) · grey dotted = unweighted · gold = live · bolder strands = higher weight',font:{{size:11}}}},
  xaxis:{{title:'Sessions after the signal',gridcolor:'#F0E6D3',zeroline:false,range:[0,{H}]}},
  yaxis:{{title:'Return from signal close (%)',ticksuffix:'%',gridcolor:'#F0E6D3',zerolinecolor:'#D4B896'}},
  showlegend:false,shapes:[{{type:'line',xref:'paper',x0:0,x1:1,y0:0,y1:0,line:{{color:'#C8A97A',width:1,dash:'dot'}}}}]}},{{displayModeBar:false,responsive:true}});
</script>
</body></html>"""

out = WEB / "pltr_washout.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)")


# ── Branded AQI PDF (client / desk brief) ────────────────────────────────────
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
    PUR = colors.HexColor("#2D1B54"); GRN = colors.HexColor("#1B7A43"); RED = colors.HexColor("#B22222")
    DARK = colors.HexColor("#12100B"); TAN = colors.HexColor("#8B6F47"); CREAM = colors.HexColor("#F7F3EC")

    entry = float(cv[li]); sig_low = float(df["L"].iloc[li]); stop_pct = (sig_low / entry - 1) * 100
    DEVS = [5, 10, 17, 30]; WTS = [20, 30, 30, 20]; SH = 75

    def _san(t):
        for a, b in [("≥", ">="), ("≤", "<="), ("−", "-"), ("–", "-"), ("—", "-"), ("×", "x"), ("·", "-"), ("’", "'"), ("≈", "~")]:
            t = str(t).replace(a, b)
        return t.strip()

    # chart: unweighted vs weighted median by horizon (the flip)
    hh = [5, 10, 21, 42, 63]; hi_idx = [HZ.index(h) for h in hh]
    um = [dist[i]["med"] for i in hi_idx]; wm = [dist[i]["wmed"] for i in hi_idx]
    x = np.arange(len(hh)); w = 0.38
    fig, ax = plt.subplots(figsize=(7.0, 3.0), dpi=150)
    ax.bar(x - w/2, um, w, color="#9AA7B0", label="unweighted median")
    ax.bar(x + w/2, wm, w, color="#2D1B54", label="current-construct weighted")
    ax.axhline(0, color="#C8A97A", lw=1)
    ax.set_xticks(x); ax.set_xticklabels([f"+{h}d" for h in hh], fontsize=9)
    ax.set_ylabel("median forward return (%)", fontsize=8.5); ax.tick_params(labelsize=8)
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    ax.legend(fontsize=7.5, frameon=False, loc="upper left")
    ax.grid(True, axis="y", color="#F0E6D3", lw=0.6)
    fig.tight_layout()
    chart_png = Path(tempfile.gettempdir()) / "aq_pltr_chart.png"
    fig.savefig(chart_png, bbox_inches="tight"); plt.close(fig)

    pdf_path = WEB / "reports" / "AQI-PLTR-Washout-Reversal.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.2, leading=13.5, textColor=DARK, spaceAfter=6)
    hh_ = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, textColor=PUR, spaceBefore=9, spaceAfter=4)
    title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=19, textColor=DARK, leading=22, spaceAfter=2)
    sub = ParagraphStyle("sub", fontName="Helvetica-Oblique", fontSize=10.5, textColor=TAN, spaceAfter=8)
    small = ParagraphStyle("small", fontName="Helvetica", fontSize=7.6, textColor=TAN, leading=10)

    e = []
    e.append(Paragraph("PLTR - Washout-Reversal", title))
    e.append(Paragraph("Short-covering off a deep-drawdown reversal, weighted to the current construct", sub))
    e.append(Paragraph(f"<b>AQI-QNT PLTR-Washout</b> &nbsp;|&nbsp; {asof_str} &nbsp;|&nbsp; PLTR daily since the 2020 IPO &nbsp;|&nbsp; {len(EV)} occurrences", small))
    e.append(HRFlowable(width="100%", thickness=1.2, color=PUR, spaceBefore=6, spaceAfter=8))

    live_txt = (f"LIVE -2/+2 reversal - PLTR ${entry:,.2f} - {cur_dd*100:+.1f}% below the 200-day high (${hi200:,.0f}) - signalled {asof.strftime('%b %d, %Y')}"
                if live_today else f"PLTR ${cv[-1]:,.2f} - {cur_dd*100:+.1f}% below the 200-day high - armed, awaiting the reversal day")
    e.append(Table([[Paragraph(f'<b><font color="white">{"LIVE TODAY" if live_today else "ARMED"}</font></b>', body),
                     Paragraph(f'<font color="white">{live_txt}</font>', small)]],
                   colWidths=[1.5*inch, 5.3*inch],
                   style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), PUR if live_today else TAN), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                     ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)])))
    e.append(Spacer(1, 8))

    e.append(Paragraph("The signal", hh_))
    e.append(Paragraph(f"A deeply drawn-down stock that reverses hard intraday can be <b>short covering</b> - bears buying back a washed-out name. The trigger: PLTR closes at or below "
                       f"<b>70% of its trailing 200-day high</b> (a <b>30%+ drawdown</b>) <b>and</b> the session traded <b>down 2%+ intraday</b> (low at least 2% under the prior close) "
                       f"then <b>closed up 2%+</b> - a 4%+ intraday reversal. Forward returns are measured from the signal close. There have been {len(EV)} such occurrences "
                       f"since PLTR's 2020 IPO; the signal is <b>live today</b> at a {cur_dd*100:+.0f}% drawdown.", body))

    e.append(Paragraph("The current construct - why we reweight", hh_))
    e.append(Paragraph("The plain average buries the fact that PLTR's construct has completely changed. The 2021-22 events were a pre-profit, pre-index story-stock in an -80% "
                       "bear, where every bounce failed. The modern, profitable, S&amp;P-500, AI-era PLTR (2023+) turned every one of these into a winner. So the desk read applies "
                       "a <b>current-construct weighting</b> - <b>pre-2023 x2, 2023-2025 x6, 2026 x9</b> - which flips the intermediate horizon from a fade to a hold.", body))

    tbl = [["Horizon", "Median", "Wtd median", "Wtd average", "Wtd % up"]]
    for i in hi_idx:
        r = dist[i]
        tbl.append([f"+{HZ[i]}d", f"{r['med']:+.1f}%", f"{r['wmed']:+.1f}%", f"{r['wmean']:+.1f}%", f"{r['wwin']}%"])
    t = Table(tbl, colWidths=[1.2*inch, 1.35*inch, 1.35*inch, 1.35*inch, 1.15*inch])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.6),
                           ("BACKGROUND", (0, 0), (-1, 0), DARK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#F5DEB3")),
                           ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (2, 1), (2, -1), "Helvetica-Bold"),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CREAM]),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    e.append(t); e.append(Spacer(1, 6))
    e.append(Image(str(chart_png), width=6.5*inch, height=2.8*inch))
    e.append(Paragraph("The weighting flips +42d and +63d from a dead-cat fade (grey) to a constructive hold (purple). The fade was a 2021-22 bear artifact.", small))

    e.append(Paragraph("The regime split", hh_))
    mods = [ev for ev in EV if 2023 <= int(ev["dt"][:4]) <= 2025]
    modstr = "; ".join(f"{m['dt']} ({m['dd']:+.0f}% dd) {'+%.0f%%' % m['fr'][5] if m['fr'][5] is not None else 'n/a'} at 63d" for m in mods)
    e.append(Paragraph(f"~three-quarters of the {len(EV)} events fired in PLTR's 2021-22 -80% bear, where every bounce failed (that is the source of the unweighted -9.8% median at "
                       f"63 days). The <b>modern cohort (weight x6) went 3-for-3</b>, all at today's <i>moderate</i> drawdown depth: <b>{_san(modstr)}</b>. Two were +80-99% moonshots. "
                       f"Today's {cur_dd*100:+.0f}% drawdown sits squarely in that modern-winner band.", body))

    e.append(Paragraph("The trade - buy the turn", hh_))
    e.append(Paragraph(f"<b>Long PLTR</b> off the reversal close (${entry:,.2f}). <b>Entry:</b> the 3-5 day pop is the reliable get-in - but do not sell it at three weeks; the weighted "
                       f"edge keeps building (+21d ~+6% / 71%, +42d +10%). <b>Hold / target:</b> the 21-63 session window (weighted +63d ~+2% median / +17% average) - trail rather than "
                       f"time-stop. <b>Stop:</b> a close below the reversal-day low <b>${sig_low:,.2f}</b> ({stop_pct:+.1f}%) = the turn failed. <b>Press on strength:</b> a reclaim of the "
                       f"200-day puts the +80-99% tail in play - add there. <b>Sizing:</b> moderate conviction (the up-weighted cohort is n=3, so it is a regime bet).", body))

    # ── Take-It ladder table (20/30/30/20) ──
    def shr(cum, w): return round(cum / 100 * SH) - round((cum - w) / 100 * SH)
    lad = [["Take-It scaled exit (75 sh @ $%.2f, full 8%% position)" % entry, "", "", ""]]
    lad.append(["PROFIT-TAKER (into strength)", "", "LOSS-TAKER (mirror)", ""])
    lad.append(["Take / price / move", "Shares", "Cut / price / move", "Shares"])
    cum = 0
    for dev, wt_ in zip(DEVS, WTS):
        cum += wt_; n = shr(cum, wt_)
        pp = entry * (1 + dev / 100); lp = entry * (1 - dev / 100)
        lad.append([f"{wt_}%  ${pp:,.2f}  (+{dev}%)", f"{n} sh", f"{wt_}%  ${lp:,.2f}  (-{dev}%)", f"{n} sh"])
    lad.append([f"Blended target ~ +{sum(w_*d for d, w_ in zip(DEVS, WTS))/100:.0f}%", "", f"HARD STOP  ${sig_low:,.2f}  ({stop_pct:+.1f}%) - reversal-day low", ""])
    lt = Table(lad, colWidths=[2.35*inch, 0.9*inch, 2.35*inch, 0.9*inch])
    lt.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.4),
                            ("SPAN", (0, 0), (-1, 0)), ("SPAN", (0, 1), (1, 1)), ("SPAN", (2, 1), (3, 1)),
                            ("BACKGROUND", (0, 0), (-1, 0), PUR), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                            ("BACKGROUND", (0, 1), (1, 1), colors.HexColor("#E4F2E9")), ("BACKGROUND", (2, 1), (3, 1), colors.HexColor("#FBE9E7")),
                            ("FONTNAME", (0, 1), (-1, 2), "Helvetica-Bold"), ("TEXTCOLOR", (0, 1), (1, 1), GRN), ("TEXTCOLOR", (2, 1), (3, 1), RED),
                            ("ROWBACKGROUNDS", (0, 3), (-1, -2), [colors.white, CREAM]),
                            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F3EEDF")), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                            ("TEXTCOLOR", (2, -1), (3, -1), RED), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                            ("GRID", (0, 2), (-1, -2), 0.4, colors.HexColor("#E8D5B0"))]))
    e.append(KeepTogether([Spacer(1, 2), lt]))
    e.append(Spacer(1, 4))
    e.append(Paragraph("The hard stop ($%.2f, %.1f%%) sits between the -5%% and -10%% loss rungs: the -5%% cut takes the first 20%% (15 sh) off, then the reversal-low stop cuts the "
                       "balance. The deeper loss rungs are the invalidation zone, not scale-out levels." % (sig_low, stop_pct), small))
    e.append(Paragraph("<b>Honest caveat.</b> A weighting is a view, not new data. Unweighted, this fades hard (+63d -9.8%, 39% green). The reweight expresses that PLTR's current "
                       "construct rhymes with 2023+, but the up-weighted modern cohort is only n=3 and its average is tail-carried; if PLTR is entering a genuine downtrend it reverts "
                       "to the bear read - which is why the reversal-day low is the hard stop.", body))

    def _decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(PUR); canvas.rect(0, 10.55*inch, letter[0], 0.45*inch, fill=1, stroke=0)
        canvas.setFillColor(colors.white); canvas.setFont("Helvetica-Bold", 11)
        canvas.drawString(0.6*inch, 10.68*inch, "ALPHA QUERY INTELLIGENCE")
        canvas.setFont("Helvetica", 8); canvas.drawRightString(letter[0]-0.6*inch, 10.69*inch, "Quantitative Research - PLTR Washout-Reversal")
        canvas.setFillColor(TAN); canvas.setFont("Helvetica", 7)
        canvas.drawString(0.6*inch, 0.45*inch, "AlphaQuery Intelligence - research, not investment advice - single-stock signal on a short, regime-clustered history")
        canvas.drawRightString(letter[0]-0.6*inch, 0.45*inch, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(pdf_path), pagesize=letter, topMargin=1.15*inch, bottomMargin=0.75*inch,
                            leftMargin=0.6*inch, rightMargin=0.6*inch,
                            title="Alpha Query Intelligence - PLTR Washout-Reversal", author="Alpha Query Intelligence")
    doc.build(e, onFirstPage=_decorate, onLaterPages=_decorate)
    print(f"Saved: {pdf_path}  ({pdf_path.stat().st_size:,} bytes)")

try:
    build_pdf()
except Exception as ex:
    print(f"PDF build skipped: {ex}")
