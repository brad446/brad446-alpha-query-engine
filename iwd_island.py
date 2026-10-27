"""
IWD Island-Top Analog — signal study (AQ-QNT-2026-0708-IWD)
==========================================================
New 200-day high into a weak close, confirmed by a >=1% down day. 10 events in
26 years of Russell 1000 Value history. Historical events are embedded from the
authoritative research note; the two 2026 events auto-update their forward
returns from live IWD as sessions elapse.  Output: web/iwd_island.html
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#1F4E79"      # value-blue
GOLD = "#B8860B"
HZ = [1, 5, 10, 20, 30, 60]

# Historical events (from AQ-QNT-2026-0708-IWD): date, close_t0, cir%, then t+1/5/10/20/30/60
HIST = [
    ("2003-06-06", 30.66, 12.4, [-1.45, -0.03, +0.33, +1.07, -1.35, +2.76]),
    ("2006-05-11", 47.49, 15.3, [-1.32, -3.75, -2.74, -3.94, -4.59, +0.68]),
    ("2007-05-23", 57.72,  8.1, [-1.09, +0.28, -2.59, -0.54, -0.44, -6.70]),
    ("2009-09-23", 38.81,  6.7, [-1.45, -0.82, -0.63, +1.41, -2.98, +2.02]),
    ("2010-04-26", 44.81,  8.5, [-2.64, -0.58, -4.52, -12.14, -12.93, -12.40]),
    ("2014-04-04", 73.95,  4.4, [-1.17, -2.62, +0.17, +0.74, +0.75, +5.60]),
    ("2021-05-10", 146.26, 2.7, [-1.28, -0.63, -0.66, +0.19, -2.18, -1.05]),
    ("2021-10-26", 151.09, 2.9, [-1.37, +0.22, +0.91, +0.13, -0.59, -1.84]),
]
RECENT = [("2026-06-16", 242.96, 4.1), ("2026-07-07", 247.74, 10.6)]   # auto-updated below

# ── live forward returns for the 2026 events ─────────────────────────────────
print("Fetching IWD for the live events...")
recent = {}
asof = None
try:
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    d = yf.download("IWD", start="2026-04-01", progress=False, auto_adjust=False)
    d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
    C = d["Close"]; asof = C.index[-1]
    for dt, base, cir in RECENT:
        i = C.index.get_loc(pd.Timestamp(dt))
        fr = [round((float(C.iloc[i + h]) / base - 1) * 100, 2) if i + h < len(C) else None for h in HZ]
        recent[dt] = fr
    print(f"  IWD asof {asof.date()} · 07-07 realized: {recent['2026-07-07']}")
except Exception as e:
    print(f"  live fetch failed ({e}); showing t+1 only")
    recent = {"2026-06-16": [-1.06, -0.81, +0.38, None, None, None],
              "2026-07-07": [-1.03, None, None, None, None, None]}

EVENTS = [dict(dt=dt, close=cl, cir=cir, fr=fr, live=False) for dt, cl, cir, fr in HIST]
for dt, cl, cir in RECENT:
    EVENTS.append(dict(dt=dt, close=cl, cir=cir, fr=recent[dt], live=(dt == "2026-07-07")))

complete = [e for e in EVENTS if all(v is not None for v in e["fr"])]   # full t+60 windows (chart spaghetti)
# distribution & median PER HORIZON, over every event whose window has elapsed
def col(h_idx):
    return [e["fr"][h_idx] for e in EVENTS if e["fr"][h_idx] is not None]
dist = []
for hi, h in enumerate(HZ):
    v = np.array(col(hi), float)
    dist.append(dict(h=f"t+{h}", n=len(v), mean=v.mean(), med=np.median(v), mn=v.min(), mx=v.max(),
                     pos=int(round((v > 0).mean() * 100))))
med_path = [0.0] + [round(float(np.median(col(hi))), 2) for hi in range(len(HZ))]
live_ev = next(e for e in EVENTS if e["live"])
live_path = [0.0] + [v for v in live_ev["fr"]]        # None where not yet elapsed
n_complete = len(complete)
t20 = dist[3]  # HZ index 3 = t+20
print(f"Events: {len(EVENTS)} ({n_complete} complete) · t+20 median {t20['med']:+.2f}% · {t20['pos']}% green")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "IWD — Island Top")
updated = _fmt_stamp()
asof_str = _fmt_date(asof) if asof is not None else "2026-07-08"
chrome_hdr = _aq_chrome_header("IWD Island-Top Analog — New 200-Day Highs into a Weak Close",
    f"A new 200-day high that closes in the bottom of its range, confirmed by a &ge;1% down day · "
    f"every analog in 26 years of Russell 1000 Value · AQ-QNT-2026-0708-IWD · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Trigger: intraday high &gt; prior 200-session high AND close in the bottom 20% of the day's range · "
    "confirmation (t+1): next session closes &le; -1% · historical events from the AQ research note, 2026 events auto-updated from live IWD · "
    "n=10 (8 complete), partially overlapping · Not investment advice")

def sc(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    sc("Events", f"{len(EVENTS)}", f"{n_complete} with full t+60 windows", "navy"),
    sc("Read", "Weak / fat left tail", "tail insurance, not a clean reversal", "navy"),
    sc("t+20 median", f"{t20['med']:+.2f}%", f"{t20['pos']}% of events green by t+20", "navy"),
    sc("The tail", "-12% (2010)", "one flash-crash event carries the mean", "navy"),
])

def rcell(v, bold=False):
    if v is None: return '<td class="mut">—</td>'
    cls = "up" if v >= 0 else "dn"
    b = "font-weight:800" if bold else ""
    return f'<td class="{cls}" style="{b}">{v:+.2f}</td>'
erows = ""
for e in EVENTS:
    tag = (' <span class="live-tag">LIVE</span>' if e["live"] else
           (' <span class="par-tag">partial</span>' if any(v is None for v in e["fr"]) and not e["live"] else ''))
    rowcls = ' class="liverow"' if e["live"] else ''
    erows += (f'<tr{rowcls}><td class="lft"><b>{e["dt"]}</b>{tag}</td><td>{e["close"]:.2f}</td>'
              f'<td>{e["cir"]:.1f}%</td>' + "".join(rcell(v, e["live"]) for v in e["fr"]) + '</tr>')

drows = ""
for r in dist:
    drows += (f'<tr><td class="lft">{r["h"]}</td>'
              f'<td class="{ "up" if r["mean"]>=0 else "dn" }">{r["mean"]:+.2f}</td>'
              f'<td class="{ "up" if r["med"]>=0 else "dn" }">{r["med"]:+.2f}</td>'
              f'<td class="dn">{r["mn"]:+.2f}</td><td class="up">{r["mx"]:+.2f}</td>'
              f'<td>{r["pos"]}%</td></tr>')

# chart data
paths_json = json.dumps([{"d": e["dt"], "y": [0.0] + e["fr"]} for e in complete], separators=(",", ":"))
xhz = json.dumps([0] + HZ)
med_json = json.dumps(med_path)
live_json = json.dumps(live_path)

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — IWD Island-Top Analog</title>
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
.navy{{color:{ACCENT}}}
.wrap{{max-width:1120px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1000px}}
.dlbtn{{display:inline-flex;align-items:center;gap:7px;background:{ACCENT};color:#fff;font-weight:700;font-size:12px;padding:8px 15px;border-radius:6px;text-decoration:none;margin:2px 2px 12px}}
.sect-h{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.7px;margin:16px 2px 9px}}
.trig{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:12px 16px;margin-bottom:14px;font-size:12.5px;line-height:1.6;color:#3C2A1A}}
.trig b{{color:{ACCENT}}}
table.t{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.t th{{background:#2C1A0A;color:#F5DEB3;padding:7px 7px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}}
table.t th.lft,table.t td.lft{{text-align:left}}
table.t td{{padding:6px 7px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.t tr:hover td{{background:#FBF6EC}}
.liverow td{{background:#EAF0FB!important;font-weight:600}}
.up{{color:#1B7A43}} .dn{{color:#B22222}} .mut{{color:#B7A98F}}
.live-tag{{font-size:8.5px;font-weight:800;background:{ACCENT};color:#fff;padding:1px 6px;border-radius:8px;vertical-align:middle}}
.par-tag{{font-size:8.5px;font-weight:700;background:#E7DCC4;color:#8B6F47;padding:1px 6px;border-radius:8px;vertical-align:middle}}
.chart-wrap{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:8px;margin-bottom:14px}}
.grid2{{display:flex;gap:16px;flex-wrap:wrap}} .g-l{{flex:1.5;min-width:340px}} .g-r{{flex:1;min-width:280px}}
.read{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:6px 18px 14px;margin-bottom:14px}}
.rp{{padding:11px 0;border-bottom:1px solid #F5EFE4}}
.rp:last-child{{border-bottom:none}}
.rp-h{{font-size:12.5px;font-weight:800;color:{ACCENT};margin-bottom:3px}}
.rp-b{{font-size:12px;color:#3C2A1A;line-height:1.6}}
.note{{font-size:11px;color:#8B6F47;margin-top:8px;line-height:1.55}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <a class="dlbtn" href="reports/AQ-QNT-2026-0708-IWD_Island-Top-Analog.pdf" download>&#11015; Download PDF</a>
  <div class="intro">On <b>2026-07-07</b> IWD printed a fresh all-time high, then closed in the <b>bottom 10.6%</b> of its daily range;
  the next session gave back <b>&minus;1.03%</b>. That three-part sequence — <b>new high &rarr; weak close &rarr; downside confirmation</b>
  — is the operational analog to a classic <b>island-top reversal</b>. Ten events satisfy all three conditions since 2000. This note lays
  out every analog and what the tape actually did next. The live event's forward returns fill in from live IWD as sessions elapse (through {asof_str}).</div>

  <div class="trig">
    <b>Trigger (t0):</b> intraday high exceeds the prior 200-session high (a new 200-day high) <b>and</b> the close lands in the bottom
    20% of the day's range. &nbsp;&#9670;&nbsp; <b>Confirmation (t+1):</b> the next session closes &le; &minus;1%. &nbsp;&#9670;&nbsp;
    Forward returns are measured from the t0 close.
  </div>

  <div class="sect-h">Event triggers &amp; forward returns</div>
  <div style="overflow-x:auto"><table class="t"><thead><tr>
    <th class="lft">Trigger date (t0)</th><th>Close</th><th>Close-in-range</th>
    <th>t+1</th><th>t+5</th><th>t+10</th><th>t+20</th><th>t+30</th><th>t+60</th>
  </tr></thead><tbody>{erows}</tbody></table></div>
  <div class="note">The live 2026-07-07 row (shaded) updates from live IWD. Blank cells are windows not yet elapsed. The 2026-06-16 event
  is a near re-fire only ~15 sessions earlier, so the two are not independent.</div>

  <div class="sect-h">Forward-return paths &amp; distribution</div>
  <div class="grid2">
    <div class="g-l"><div class="chart-wrap"><div id="chart" style="height:340px"></div></div></div>
    <div class="g-r">
      <table class="t"><thead><tr><th class="lft">Horizon</th><th>Mean</th><th>Median</th><th>Min</th><th>Max</th><th>% pos</th></tr></thead>
      <tbody>{drows}</tbody></table>
      <div class="note">Across the {n_complete} events with complete windows. The <b>gold line</b> is the live 2026-07-07 event through today's close.</div>
    </div>
  </div>

  <div class="sect-h">The honest read</div>
  <div class="read">
    <div class="rp"><div class="rp-h">1 · The t+1 column is definitional, not predictive</div><div class="rp-b">The &minus;1% drop is baked into the trigger, so every event shows a negative t+1 by construction. The actual forecasting content starts at <b>t+5</b>.</div></div>
    <div class="rp"><div class="rp-h">2 · A weak, fat-left-tailed signal — not a clean reversal</div><div class="rp-b">Beyond the mechanical t+1 drop, the median path is a shallow drift: median t+20 is slightly positive (<b>+0.16%</b>) and <b>62%</b> of events are green by t+20. What poisons the mean is the tail — the 2010-04-26 event sits atop the May-2010 sovereign-debt selloff / flash crash and runs to <b>&minus;12%</b> by t+30–60. Strip that one and the pattern is close to noise.</div></div>
    <div class="rp"><div class="rp-h">3 · What the pattern really warns about</div><div class="rp-b">The trade this signals isn't a reliable grind lower — it's <b>tail insurance</b> against the roughly <b>1-in-8</b> event where the weak close was the first crack.</div></div>
    <div class="rp"><div class="rp-h">4 · Sample caveats</div><div class="rp-b">n = 10 (only 8 with a complete t+60), and two pairs are non-independent — the 2021 pair, and more importantly <b>2026-06-16 vs 2026-07-07</b>, which overlap by ~15 sessions. The current signal is partly a re-fire of one already received three weeks ago; that prior instance went &minus;0.81% at t+5, then recovered to +0.38% by t+10.</div></div>
  </div>
  <div class="note">Prepared by Brad Sullivan, Founder &amp; CIO, AlphaQuery Intelligence. For informational and research purposes only; not investment advice. Small, partially overlapping sample — verify all figures against source data before acting.</div>
</div>
{chrome_ftr}
<script>
const PATHS={paths_json}, XH={xhz}, MED={med_json}, LIVE={live_json};
const tr=[];
PATHS.forEach(p=>{{const u=p.y[p.y.length-1]>=0;tr.push({{x:XH,y:p.y,mode:'lines',type:'scatter',name:p.d,
  line:{{width:1.1,color:u?'rgba(31,122,67,0.30)':'rgba(178,34,34,0.30)'}},hovertemplate:p.d+' · t+%{{x}} · %{{y:.2f}}%<extra></extra>'}});}});
tr.push({{x:XH,y:MED,mode:'lines+markers',type:'scatter',name:'Median',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},marker:{{size:5}},hovertemplate:'median · t+%{{x}} · %{{y:.2f}}%<extra></extra>'}});
const lx=[],ly=[];LIVE.forEach((v,i)=>{{if(v!=null){{lx.push(XH[i]);ly.push(v);}}}});
tr.push({{x:lx,y:ly,mode:'lines+markers',type:'scatter',name:'Live 2026-07-07',line:{{color:'{GOLD}',width:3.5}},marker:{{size:7,color:'{GOLD}'}},hovertemplate:'live · t+%{{x}} · %{{y:.2f}}%<extra></extra>'}});
Plotly.newPlot('chart',tr,{{height:340,margin:{{l:46,r:14,t:28,b:38}},paper_bgcolor:'#fff',plot_bgcolor:'#FAFAF5',font:{{size:11,color:'#5C4A38'}},
  title:{{text:'Gold = live event through today · dashed = median of the {n_complete} complete analogs',font:{{size:11.5}}}},
  xaxis:{{title:'Sessions after the signal (t0)',gridcolor:'#F0E6D3',zeroline:false,tickvals:XH}},
  yaxis:{{title:'Return from t0 close (%)',ticksuffix:'%',gridcolor:'#F0E6D3',zerolinecolor:'#D4B896'}},
  showlegend:false,shapes:[{{type:'line',xref:'paper',x0:0,x1:1,y0:0,y1:0,line:{{color:'#C8A97A',width:1,dash:'dot'}}}}]}},{{displayModeBar:false,responsive:true}});
</script>
</body></html>"""

out = WEB / "iwd_island.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)")
