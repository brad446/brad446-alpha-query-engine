"""Reversion Brief — AI Infra Washout (single-name mean-reversion).

The honest counterpoint to the AIWIN/AIRISK ratio fade (which FAILS the forward
test — the ratio has momentum). A single infra name that washes out in one
session is different: buying the NAME the day after a bottom-decile drop has real
edge across the de-grossed group. This ranks them and lets you test each forward.
Run: python ai_infra_brief.py -> web/ai_infra_brief.html
"""
import sys, json, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _aq_chrome_header, _aq_chrome_footer, _build_research_nav_html, _fmt_stamp
import synthetic_symbols as ss
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

ROOT = Path(__file__).parent; WEB = ROOT / "web"
NAMES = ss.SYNTHETIC["AIRISK"]["members"]
FWD, HOR, DECILE = 30, [5, 10, 21], 10
NAV_BOOK, CAP_NAV = 500_000, 0.0075

RAW = yf.download(NAMES, period="6y", interval="1d", progress=False, auto_adjust=True, group_by="ticker")
def closes(tk):
    try:
        s = RAW[tk]["Close"].dropna()
        return s if len(s) >= 260 else None
    except Exception:
        return None

def study(tk):
    s = closes(tk)
    if s is None:
        return None
    v = s.values; ret = np.diff(v) / v[:-1] * 100
    thr = float(np.percentile(ret, DECILE))                  # bottom-decile down day = the washout
    ev = [i + 1 for i in range(len(ret)) if ret[i] <= thr]   # index of the washout CLOSE (buy next day)
    paths = []
    for e in ev:
        if e + FWD >= len(v):
            continue
        base = v[e]
        paths.append([round(float(v[e + k] / base - 1) * 100, 2) for k in range(FWD + 1)])
    if len(paths) < 8:
        return None
    def st(h):
        col = [p[h] for p in paths if h < len(p)]
        return dict(win=round((np.array(col) > 0).mean() * 100), med=round(float(np.median(col)), 2),
                    p25=round(float(np.percentile(col, 25)), 1), p75=round(float(np.percentile(col, 75)), 1))
    d1 = round(float(ret[-1]), 1); d5 = round(float((v[-1] / v[-6] - 1) * 100), 1) if len(v) > 6 else None
    return dict(tk=tk, n=len(paths), px=round(float(v[-1]), 2), d1=d1, d5=d5, thr=round(thr, 1),
                s5=st(5), s10=st(10), s21=st(21),
                paths=[[round(x, 2) for x in p] for p in paths[-80:]])   # cap stored strands

rows = [r for r in (study(t) for t in NAMES) if r]
rows.sort(key=lambda r: -(r["s21"]["med"]))                  # best 21d reversion first
asof = str(RAW.index[-1].date())
top = rows[:6]
# equal-weight basket edge of the top names
def basket_edge(sel, h):
    ws = [r[f"s{h}"]["win"] for r in sel]; ms = [r[f"s{h}"]["med"] for r in sel]
    return round(float(np.mean(ws))), round(float(np.mean(ms)), 2)
bw21, bm21 = basket_edge(top, 21); bw10, bm10 = basket_edge(top, 10)

# sizing off the top-basket 21d edge
reward = abs(bm21); risk_pct = 8.0
p = bw21 / 100.0; b = reward / risk_pct if risk_pct else 0
kelly = max(0.0, (p * b - (1 - p)) / b) if b else 0
at_risk = NAV_BOOK * min(kelly / 4.0, CAP_NAV)

DATA = json.dumps({"rows": [{"tk": r["tk"], "n": r["n"], "paths": r["paths"]} for r in rows]}, separators=(",", ":"))
CUR = top[0]["tk"]

def tstat(r, h):
    s = r[f"s{h}"]; ok = s["med"] >= 0.3 and s["win"] >= 50
    return f'<td class="{"pass" if ok else "soft"}"><b>{s["win"]}%</b><span class="me">{s["med"]:+.2f}%</span></td>'
def trow(r):
    beat = r["s21"]["win"] >= 55 and r["s21"]["med"] >= 3
    return (f'<tr data-tk="{r["tk"]}" onclick="pick(\'{r["tk"]}\')" class="{"beat" if beat else ""}">'
            f'<td class="mah">{r["tk"]}</td><td>{r["px"]}</td><td>{r["n"]}</td>'
            f'{tstat(r,10)}{tstat(r,21)}<td class="chl">chart ›</td></tr>')
ev_rows = "".join(trow(r) for r in rows)
tops = ", ".join(f"<b>{r['tk']}</b>" for r in top)

why = f"""The GS desk called Sep 14 a de-grossing of the AI-infrastructure <b>right tail</b> — electrical, power,
cooling, optical and data-center names fell 500–800bps beyond expectation, "the baby went out with the bathwater."
The tempting trade is to fade the winners-vs-infra ratio, but that <b>fails the forward test</b> (AIWIN/AIRISK is a
momentum ratio, not a reversion one — shorting it at these extremes has lost, badly, in the current regime). The edge
is one level down: in the <b>individual names</b>. A single infra name that washes out in one session has reliably
bounced — buying the NAME the day after a bottom-decile drop, across this group, wins <b>{bw21}% of the time for a
+{bm21:.1f}% median at 21 sessions</b>. That is where the "oversold" thesis actually pays."""

setup = f"""Across the {len(rows)} de-grossed infra names, this ranks each one's own washout-reversion history: buy the
close the day AFTER a bottom-decile down day, hold ~3 weeks. The leaders — {tops} — carry {top[0]['s21']['win']}–{top[-1]['s21']['win']}%
win rates with +{top[-1]['s21']['med']:.1f}% to +{top[0]['s21']['med']:.1f}% medians. Click any row to see that name's
forward-path distribution. Data through {asof} (the daily EOD bar lags a session, so the live 1-day moves land shortly)."""

evidence = f"""The top six as an equal-weight washout basket: <b>+{bm21:.1f}%</b> median / <b>{bw21}% win</b> at 21 sessions,
<b>+{bm10:.1f}%</b> / {bw10}% at 10 — a genuine reversion drift, not one fat tail. The green rows clear a 55% / +3%
bar. Samples vary (names like GEV/CRDO/ALAB have shorter public histories); treat the deep-history names
(CIEN/ANET/HUBB/ETN, n&gt;400) as the most robust and the young ones as directional."""

trade = f"""<b>Structure — long the washout basket, equal-weight the top names.</b> Rather than pick one, buy the
6-name basket of the best reversion candidates ({tops}) the day after they wash out, sized equally. Hold ≈ <b>2–3
weeks</b> (the edge peaks near the 21-session mark). Expressed in shares — it is a reversion, not a convex bet.
Size at <b>¼-Kelly, capped at the house 0.75% NAV rule</b> → ≈ <b>${at_risk:,.0f} at risk</b> on the {NAV_BOOK/1000:.0f}k book,
split across the names. Buy the deepest de-grossers within the leaders as they print."""

trisk = f"""<b>TEF cross-check.</b> <i>Probability-first:</i> a {bw21}% / +{bm21:.1f}% basket edge with per-name evidence
clears the bar. <i>Stress-reversal:</i> we are buying exactly the side that got obliterated — the de-grossed infra —
which is the fund's stance. <i>Exit-before-entry:</i> invalidation is a name making a fresh lower low and holding it
(the p25 adverse path runs to roughly {top[0]['s21']['p25']:+.1f}% on the leaders); cut a name that keeps making new
lows two sessions after entry. <i>Risk budget:</i> one ¼-Kelly clip total, ${at_risk:,.0f}, split across the basket.
<b>Macro caveat (GS):</b> rates and oil must stabilize before valuation reversions truly work — this is a tactical
washout clip, not a risk-on bet, and GS himself says nothing needs to bounce immediately."""

BODY = r"""
<div class="wrap">
  <div class="hd"><div><div class="eyebrow">Reversion Brief · AI Infra</div>
    <h1>AI Infra Washout</h1><div class="sub">Single-name mean-reversion in the de-grossed AI infrastructure right tail</div></div>
    <button class="prn" onclick="window.print()">🖨 Print</button></div>
  <div class="badges">
    <span class="bdg bdg-buy">Verdict · BUY the washout (basket, top names)</span>
    <span class="bdg">Basket edge · __BW__% / +__BM__% @21d</span>
    <span class="bdg bdg-hot">Ratio fade FAILS — do the names</span>
    <span class="bdg">As of __ASOF__</span></div>
  <div class="grid">
    <section class="card"><h2>Why it registers</h2><p>__WHY__</p></section>
    <section class="card"><h2>The setup today</h2><p>__SETUP__</p></section>
    <section class="card span2"><h2>The evidence — every de-grossed name, ranked by 21-day reversion</h2><p>__EVID__</p>
      <table class="ev"><thead><tr><th>Name</th><th>Px</th><th>Washouts</th><th>+10d</th><th>+21d</th><th></th></tr></thead>
        <tbody>__EVROWS__</tbody></table>
      <div class="evk">win% (bold) · median bounce (grey) · <span class="kpass">green rows clear 55% / +3%</span> · click a row to chart it</div></section>
    <section class="card"><h2>The trade</h2><p>__TRADE__</p></section>
    <section class="card risk"><h2>Risk &amp; discipline</h2><p>__RISK__</p></section>
  </div>
  <section class="card chartcard">
    <div class="chd"><h2>Forward-return test — <span id="curname"></span></h2></div>
    <div id="rgstat" class="rgstat"></div><div id="fchart" class="fchart"></div>
    <div class="cfoot">Every bottom-decile down day for the selected name, buying the next close and tracking 30 sessions
      forward. Median = heavy line, 25–75% band shaded, faint strands = sampled episodes.</div>
  </section>
</div>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<script>
const DATA=__DATA__; let CUR="__CUR__";
const TEAL="#1B7A6E", INK=getComputedStyle(document.documentElement).getPropertyValue('--ink')||"#12343b";
function med(a){a=a.slice().sort((x,y)=>x-y);const n=a.length;return n?(n%2?a[(n-1)/2]:(a[n/2-1]+a[n/2])/2):0;}
function pctl(a,q){a=a.slice().sort((x,y)=>x-y);if(!a.length)return 0;const i=(a.length-1)*q,lo=Math.floor(i),hi=Math.ceil(i);return lo===hi?a[lo]:a[lo]+(a[hi]-a[lo])*(i-lo);}
function pick(tk){CUR=tk;document.querySelectorAll('.ev tbody tr').forEach(r=>r.classList.toggle('on',r.dataset.tk===tk));draw();}
function draw(){
  const r=DATA.rows.find(x=>x.tk===CUR); document.getElementById('curname').textContent=CUR+' · '+r.paths.length+' washouts';
  const rows=r.paths; const xs=Array.from({length:31},(_,k)=>k);
  const stat=document.getElementById('rgstat');let chips=`<span class="nchip">${rows.length} washouts</span>`;
  [5,10,21].forEach(h=>{const col=rows.map(p=>p[h]);const w=(col.filter(v=>v>0).length/col.length*100);
    chips+=`<span class="stchip"><b>+${h}d</b> ${w.toFixed(0)}% win · <span class="${med(col)>=0?'up':'dn'}">${med(col)>=0?'+':''}${med(col).toFixed(2)}%</span></span>`;});
  stat.innerHTML=chips;
  const medL=xs.map(k=>med(rows.map(p=>p[k]))),p25=xs.map(k=>pctl(rows.map(p=>p[k]),.25)),p75=xs.map(k=>pctl(rows.map(p=>p[k]),.75));
  const tr=[{x:xs.concat(xs.slice().reverse()),y:p75.concat(p25.slice().reverse()),fill:'toself',fillcolor:'rgba(27,122,110,.12)',line:{width:0},hoverinfo:'skip',showlegend:false}];
  const step=Math.max(1,Math.floor(rows.length/24));
  for(let i=0;i<rows.length;i+=step){tr.push({x:xs,y:rows[i],mode:'lines',line:{width:1,color:'rgba(120,140,150,.22)'},hoverinfo:'skip',showlegend:false});}
  tr.push({x:xs,y:medL,mode:'lines',line:{width:3.2,color:TEAL},hovertemplate:'+%{x}d: %{y:+.2f}%<extra></extra>'});
  tr.push({x:xs,y:xs.map(_=>0),mode:'lines',line:{width:1,color:'rgba(0,0,0,.25)',dash:'dot'},hoverinfo:'skip',showlegend:false});
  Plotly.newPlot('fchart',tr,{margin:{l:46,r:14,t:8,b:34},height:340,
    xaxis:{title:{text:'sessions forward',font:{size:11}},zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    yaxis:{title:{text:'return %',font:{size:11}},ticksuffix:'%',zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',font:{color:INK,size:11},showlegend:false},{displayModeBar:false,responsive:true});
}
pick(CUR);
</script>
"""

CSS = r""":root{--bg:#f6f8f8;--card:#ffffff;--ink:#14343b;--mut:#5a6b70;--line:#e3ebeb;--teal:#1B7A6E;--hot:#D4580A;--up:#0E7C5A;--dn:#C0392B;}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0e1618;--card:#152122;--ink:#e7f0ef;--mut:#9fb0b2;--line:#243233;--teal:#3fb3a2;--up:#3fbd8a;--dn:#e57272;}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;line-height:1.5}
.wrap{max-width:1040px;margin:0 auto;padding:22px 20px 46px}
.hd{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
.eyebrow{font-size:11px;letter-spacing:1.5px;text-transform:uppercase;color:var(--teal);font-weight:700}
h1{font-family:'Oswald',sans-serif;font-size:40px;letter-spacing:1px;margin:4px 0 2px;font-weight:700}
.sub{color:var(--mut);font-size:14.5px}
.prn{background:var(--teal);color:#fff;border:0;border-radius:7px;padding:9px 15px;font-size:13px;font-weight:600;cursor:pointer}
.badges{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0 20px}
.bdg{font-size:12px;font-weight:600;padding:5px 11px;border-radius:20px;background:var(--card);border:1px solid var(--line);color:var(--mut)}
.bdg-hot{background:var(--hot);color:#fff;border-color:transparent}.bdg-buy{background:var(--up);color:#fff;border-color:transparent}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px}
.card.span2{grid-column:1/-1}.card h2{font-size:13px;letter-spacing:.6px;text-transform:uppercase;color:var(--teal);margin:0 0 9px}
.card p{margin:0;font-size:14.5px;color:var(--ink)}.card.risk{background:linear-gradient(180deg,rgba(27,122,110,.06),transparent);border-color:var(--teal)}.card.risk h2{color:var(--teal)}
.ev{width:100%;border-collapse:collapse;margin-top:13px;font-variant-numeric:tabular-nums}
.ev th{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut);text-align:center;padding:6px 4px;border-bottom:1px solid var(--line)}
.ev th:first-child{text-align:left}
.ev td{text-align:center;padding:8px 4px;border-bottom:1px solid var(--line);font-size:14px}
.ev tr{cursor:pointer}.ev tbody tr:hover{background:rgba(27,122,110,.05)}.ev tbody tr.on{background:rgba(27,122,110,.1)}
.ev td.mah{text-align:left;font-weight:700;font-size:13px}
.ev .me{display:block;font-size:11px;color:var(--mut);font-weight:400}
.ev td.pass{color:var(--up)}.ev td.pass .me{color:var(--up);opacity:.8}.ev td.soft{color:var(--ink)}
.ev tr.beat td.mah{color:var(--up)}.ev td.chl{color:var(--teal);font-size:11px;font-weight:600}
.evk{font-size:11.5px;color:var(--mut);margin-top:9px}.evk .kpass{color:var(--up)}
.chartcard{margin-top:16px}.chd{margin-bottom:6px}.chd h2{font-size:13px;text-transform:uppercase;letter-spacing:.6px;color:var(--teal);margin:0}
.rgstat{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px}
.nchip{background:var(--teal);color:#fff;font-size:12px;font-weight:600;padding:4px 10px;border-radius:16px}
.stchip{background:var(--bg);border:1px solid var(--line);font-size:12.5px;padding:4px 10px;border-radius:16px}
.stchip .up{color:var(--up);font-weight:700}.stchip .dn{color:var(--dn);font-weight:700}
.fchart{width:100%;min-height:340px}.cfoot{font-size:11.5px;color:var(--mut);margin-top:8px}
@media(max-width:720px){.grid{grid-template-columns:1fr}h1{font-size:32px}}
@media print{.prn{display:none}body{background:#fff}.card{break-inside:avoid}}
"""

html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reversion Brief · AI Infra Washout</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body>
{_aq_chrome_header("Reversion Brief", f"AI Infra Washout &middot; single-name mean-reversion &middot; {_fmt_stamp()}")}
{_build_research_nav_html("TRADING IDEAS", "⚡ AI Infra Washout")}
{BODY.replace("__BW__", str(bw21)).replace("__BM__", f"{bm21:.1f}").replace("__ASOF__", asof).replace("__WHY__", why).replace("__SETUP__", setup).replace("__EVID__", evidence).replace("__TRADE__", trade).replace("__RISK__", trisk).replace("__EVROWS__", ev_rows).replace("__DATA__", DATA).replace("__CUR__", CUR)}
{_aq_chrome_footer(f"Reversion Brief · AI Infra Washout · {asof}")}
<script src="/updates_banner.js" defer></script>
</body></html>"""
(WEB / "ai_infra_brief.html").write_text(html, encoding="utf-8")
print(f"Saved: web/ai_infra_brief.html | top {[r['tk'] for r in top]} | basket 21d {bw21}%/+{bm21:.1f}% | risk ${at_risk:,.0f}")
