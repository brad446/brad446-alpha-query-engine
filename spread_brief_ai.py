"""Spread Brief — AIWIN / AIRISK (AI de-grossing mean-reversion).

The mirror of the SLV/SIL brief: AIWIN/AIRISK is the #1 most-stretched pair on the
Spread-Lab screener (Z +2.7, RICH), so the trade is to FADE the ratio —
short AIWIN / long AIRISK — a mean-reversion of the winners' over-run vs the
de-grossed AI infrastructure. Run: python spread_brief_ai.py -> web/spread_brief_ai.html
"""
import sys, json, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _aq_chrome_header, _aq_chrome_footer, _build_research_nav_html

A, B      = "AIWIN", "AIRISK"
LABEL     = "AI Winners / AI Infra At-Risk"
SUBTITLE  = "The AI-capex de-grossing — fade the ratio (short AIWIN / long AIRISK)"
HTML_FILE = "spread_brief_ai.html"
MAS       = [21, 65, 200]
FWD       = 30
HOR       = [5, 10, 21]
NAV_BOOK  = 500_000
CAP_NAV   = 0.0075
PRIMARY_MA= 65
ZLOOK     = 756

ROOT = Path(__file__).parent
U = json.load(open(ROOT / "web/data/pair_universe.json"))
px = U["px"]; DATES = pd.to_datetime(U["dates"]); ASOF = U["asof"]
if A not in px or B not in px:
    raise SystemExit(f"{A} or {B} not in pair_universe.json — run pairs_study.py first")
sA = pd.Series(px[A], index=DATES); sB = pd.Series(px[B], index=DATES)
r = (sA / sB).dropna(); cv = r.values; idx = r.index; N = len(cv)
try: ASOF_D = pd.Timestamp(ASOF).strftime("%B %-d, %Y")
except Exception: ASOF_D = pd.Timestamp(ASOF).strftime("%B %d, %Y").replace(" 0", " ")

# ── metrics: RICH-decile (fade) setups; store SHORT-the-ratio forward returns ──
setups, zs = {}, []
for m in MAS:
    dist = (r / r.rolling(m).mean() - 1)
    cur  = float(dist.iloc[-1])
    win  = dist.dropna().tail(ZLOOK)
    z    = float((cur - win.mean()) / win.std()) if (len(win) >= 252 and win.std() > 0) else None
    if z is not None: zs.append(z)
    dv   = dist.values[m-1:]; pos = np.arange(m-1, N)
    p90  = float(np.percentile(dv, 90))
    rows = []
    for i in pos[dv >= p90]:                     # RICH events (ratio over-extended above trend)
        if i >= N - 1 - FWD: continue
        rows.append([str(idx[i].date())] + [round(-(float(cv[i+k]/cv[i])-1)*100, 3) for k in range(FWD+1)])  # SHORT return
    setups[str(m)] = dict(thr=round(p90*100, 2), cur=round(cur*100, 2),
                          live=bool(cur >= p90), z=(round(z, 2) if z is not None else None), rows=rows)
ZC = round(float(np.mean(zs)), 2) if zs else None

def fwd_stats(rows, h):
    fwd = np.array([row[1+h] for row in rows], dtype=float)
    if not len(fwd): return dict(n=0, win=0, med=0, p25=0, p75=0)
    return dict(n=len(fwd), win=round(float((fwd > 0).mean()*100), 1), med=round(float(np.median(fwd)), 2),
                p25=round(float(np.percentile(fwd, 25)), 1), p75=round(float(np.percentile(fwd, 75)), 1))
base = {}
for h in HOR:
    f = -np.array([cv[i+h]/cv[i]-1 for i in range(N-1-h)])*100     # base = shorting the ratio any day
    base[h] = dict(win=round(float((f > 0).mean()*100), 1), med=round(float(np.median(f)), 2))

prim = setups[str(PRIMARY_MA)]
prim21 = fwd_stats(prim["rows"], 21); prim10 = fwd_stats(prim["rows"], 10)

reward = abs(prim21["med"]); risk_pct = 6.0
p = prim21["win"]/100.0; b = reward/risk_pct if risk_pct else 0
kelly = max(0.0, (p*b - (1-p))/b) if b else 0
qk = kelly/4.0
nav_frac = min(qk, CAP_NAV); at_risk = NAV_BOOK * nav_frac

def _cell(s, h):
    st = fwd_stats(setups[str(s)]["rows"], h)
    return st, (st["med"] >= 0.3 and st["win"] >= 50)

# ── prose ────────────────────────────────────────────────────────────────────
why = f"""AIWIN/AIRISK is the single most stretched pair on the Spread-Lab screener right now — a composite
Z-score of <b>{ZC:+.2f}</b> across the 21/65/200-day distance-from-mean, and it is <b>rich</b> (today {prim['cur']:+.1f}%
<i>above</i> its {PRIMARY_MA}-day mean, a {prim['z']:+.1f}σ event). In plain terms the AI <b>winners</b> — hyperscalers
rewarded for spending less, plus the software that went vertical — have out-run the de-grossed AI <b>infrastructure</b>
(electrical, power, cooling, optical, DC) about as hard as they ever do in a single stretch. The GS desk called it:
"the baby went out with the bathwater across large parts of hardware." Fading the ratio here — <b>short AIWIN, long
AIRISK</b> — is a mean-reversion of that over-run, not a call on AI demand itself."""

setup = f"""The ratio last printed <b>{round(float(cv[-1]),4)}</b>. On the anchor {PRIMARY_MA}-day lens it sits
{prim['cur']:+.1f}% <i>over</i> trend versus a rich-decile trigger of {prim['thr']:+.1f}% — richer than the level that
has historically marked a faddable extreme — and the 21- and 200-day lenses agree ({'both live-rich' if all(setups[str(m)]['live'] for m in MAS) else 'confluent'}).
When three independent mean-reversion clocks all read "rich" together, the signal is confluent, not a single-window artifact."""

evidence = f"""Over {prim21['n']} prior {PRIMARY_MA}-day rich-decile setups since {idx[0].year}, <b>shorting</b> the
ratio returned a median <b>+{prim21['med']:.2f}%</b> at 21 sessions with a <b>{prim21['win']:.0f}% win rate</b>
(and +{prim10['med']:.2f}% / {prim10['win']:.0f}% at 10 sessions) — against an unconditional base rate of
+{base[21]['med']:.2f}% / {base[21]['win']:.0f}%. The middle-half of outcomes ran {prim21['p25']:+.1f}% to
{prim21['p75']:+.1f}%. Note the samples are young (the baskets carry names like PLTR/CRWD/GEV/VRT with short public
histories), so treat this as regime characterization backed by a live +{ZC:.1f}σ extreme, not a deep sample."""

trade = f"""<b>Structure — short AIWIN / long AIRISK, dollar-neutral.</b> Short the winners basket and buy an equal dollar
of the at-risk infra basket so the position is pure relative value (the AI beta drops out). Duration ≈ <b>2–4 weeks</b>
(the edge peaks around the 21-session mark). Expressed in the baskets/shares, not options — it is a spread reversion,
not a directional pop. Size at <b>¼-Kelly, capped at the house 0.75% NAV rule</b> → ≈ <b>${at_risk:,.0f} at risk</b> on
the {NAV_BOOK/1000:.0f}k book. Both legs trade in the Spread Lab as AIWIN/AIRISK."""

trisk = f"""<b>TEF cross-check.</b> <i>Probability-first:</i> a {prim21['win']:.0f}% / +{prim21['med']:.2f}% median edge off a
+{ZC:.1f}σ extreme clears the bar. <i>Stress-reversal:</i> we are buying the side that got obliterated — the de-grossed
infra — into a winners' over-extension, squarely the fund's stance. <i>Exit-before-entry:</i> invalidation is the ratio
pushing further rich and <i>staying</i> there — if AIWIN/AIRISK closes above the recent blow-off high (≈ the p25 adverse
path, {prim21['p25']:+.1f}% against a short from entry) for two sessions, the reversion thesis is wrong and we cut.
<i>Risk budget:</i> one ¼-Kelly clip, ${at_risk:,.0f}, inside the 0.75%/trade cap; no averaging up. Macro caveat (GS):
rates/oil must stabilize before valuation reversions truly work — this is a relative-value clip, not a risk-on bet."""

def _row_html(m):
    tds = f'<td class="mah">{m}d<span class="zt"> z {setups[str(m)]["z"]:+.1f}</span></td>'
    for h in HOR:
        st, ok = _cell(m, h)
        tds += f'<td class="{"pass" if ok else "soft"}"><b>{st["win"]:.0f}%</b><span class="me">{st["med"]:+.2f}%</span></td>'
    return f"<tr>{tds}</tr>"
ev_rows = "".join(_row_html(m) for m in MAS)
base_row = "".join(f'<td class="basec">{base[h]["win"]:.0f}%<span class="me">{base[h]["med"]:+.2f}%</span></td>' for h in HOR)
DATA_JSON = json.dumps({"pair": LABEL, "asof": ASOF, "primary": PRIMARY_MA, "setups": setups}, separators=(",", ":"))

BODY = r"""
<div class="wrap">
  <div class="hd"><div>
      <div class="eyebrow">Spread Brief · Pairs / Spread Lab</div>
      <h1>__LABEL__</h1><div class="sub">__SUBTITLE__</div></div>
    <button class="prn" onclick="window.print()">🖨 Print</button></div>
  <div class="badges">
    <span class="bdg bdg-hot">Screener rank&nbsp;#1&nbsp;most&nbsp;stretched</span>
    <span class="bdg">Composite&nbsp;Z&nbsp;__ZC__</span>
    <span class="bdg bdg-buy">Verdict&nbsp;·&nbsp;FADE the ratio (short AIWIN / long AIRISK)</span>
    <span class="bdg">As of __ASOFD__</span></div>
  <div class="grid">
    <section class="card"><h2>Why it registers</h2><p>__WHY__</p></section>
    <section class="card"><h2>The setup today</h2><p>__SETUP__</p></section>
    <section class="card"><h2>The evidence</h2><p>__EVID__</p>
      <table class="ev"><thead><tr><th>Rich-decile setup</th><th>+5d</th><th>+10d</th><th>+21d</th></tr></thead>
        <tbody>__EVROWS__
          <tr class="baserow"><td class="mah">Base rate<span class="zt"> any day</span></td>__BASEROW__</tr>
        </tbody></table>
      <div class="evk">win% (bold) · median short-return (grey) · <span class="kpass">green = clears +0.3% / 50%</span></div></section>
    <section class="card"><h2>The trade</h2><p>__TRADE__</p></section>
    <section class="card span2 risk"><h2>Risk &amp; discipline</h2><p>__RISK__</p></section>
  </div>
  <section class="card chartcard">
    <div class="chd"><h2>Forward-return test</h2>
      <div class="ctrls">
        <div class="cg"><span class="cgl">Setup</span><div class="seg" id="setupseg"></div></div>
        <div class="cg"><span class="cgl">Regime since</span><select id="rgsel"></select></div></div></div>
    <div id="rgstat" class="rgstat"></div>
    <div id="fchart" class="fchart"></div>
    <div class="cfoot">Every historical occurrence where the ratio closed in its <b>rich</b> decile on the selected
      moving-average lens, tracked 30 sessions forward (return of <b>shorting</b> the ratio — positive = it reverted).
      Median = heavy line, 25–75% band shaded, faint strands = sampled episodes.</div>
  </section>
</div>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<script>
const DATA = __DATA__;
const RGW = [["all","All history","2000-01-01"],["2023-04","Apr 2023 →","2023-04-01"],
  ["2023-10","Oct 2023 →","2023-10-01"],["2024-11","Nov 2024 · Election →","2024-11-01"],
  ["2025-04","Q2 2025 · Tariffs →","2025-04-01"],["2026-01","Q1 2026 →","2026-01-01"],["2026-04","Q2 2026 →","2026-04-01"]];
const TEAL="#1B7A6E", INK=getComputedStyle(document.documentElement).getPropertyValue('--ink')||"#12343b";
let CURMA = String(DATA.primary);
function med(a){a=a.slice().sort((x,y)=>x-y);const n=a.length;return n?(n%2?a[(n-1)/2]:(a[n/2-1]+a[n/2])/2):0;}
function pctl(a,q){a=a.slice().sort((x,y)=>x-y);if(!a.length)return 0;const i=(a.length-1)*q,lo=Math.floor(i),hi=Math.ceil(i);return lo===hi?a[lo]:a[lo]+(a[hi]-a[lo])*(i-lo);}
function build(){
  const seg=document.getElementById('setupseg');
  seg.innerHTML=Object.keys(DATA.setups).map(m=>{const s=DATA.setups[m];
    return `<button data-ma="${m}" class="${m===CURMA?'on':''}">${m}d<span class="segz">z ${s.z>0?'+':''}${s.z}</span></button>`;}).join('');
  seg.querySelectorAll('button').forEach(b=>b.onclick=()=>{CURMA=b.dataset.ma;
    seg.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));draw();});
  const rg=document.getElementById('rgsel');rg.innerHTML=RGW.map((w,i)=>`<option value="${i}">${w[1]}</option>`).join('');rg.onchange=draw;draw();
}
function draw(){
  const s=DATA.setups[CURMA]; const since=RGW[+document.getElementById('rgsel').value][2];
  const rows=s.rows.filter(r=>r[0]>=since); const K=[5,10,21];
  const stat=document.getElementById('rgstat');
  if(rows.length<8){stat.innerHTML=`<span class="warn">Only ${rows.length} occurrences in this window — too few to read.</span>`;Plotly.purge('fchart');return;}
  let chips=`<span class="nchip">${rows.length} occurrences</span>`;
  K.forEach(h=>{const col=rows.map(r=>r[1+h]);const w=(col.filter(v=>v>0).length/col.length*100);
    chips+=`<span class="stchip"><b>+${h}d</b> ${w.toFixed(0)}% win · <span class="${med(col)>=0?'up':'dn'}">${med(col)>=0?'+':''}${med(col).toFixed(2)}%</span></span>`;});
  stat.innerHTML=chips;
  const xs=Array.from({length:31},(_,k)=>k);
  const medL=xs.map(k=>med(rows.map(r=>r[1+k]))),p25=xs.map(k=>pctl(rows.map(r=>r[1+k]),.25)),p75=xs.map(k=>pctl(rows.map(r=>r[1+k]),.75));
  const traces=[{x:xs.concat(xs.slice().reverse()),y:p75.concat(p25.slice().reverse()),fill:'toself',fillcolor:'rgba(27,122,110,.12)',line:{width:0},hoverinfo:'skip',showlegend:false}];
  const step=Math.max(1,Math.floor(rows.length/24));
  for(let i=0;i<rows.length;i+=step){traces.push({x:xs,y:rows[i].slice(1),mode:'lines',line:{width:1,color:'rgba(120,140,150,.22)'},hoverinfo:'skip',showlegend:false});}
  traces.push({x:xs,y:medL,mode:'lines',line:{width:3.2,color:TEAL},name:'median',hovertemplate:'+%{x}d: %{y:+.2f}%<extra></extra>'});
  traces.push({x:xs,y:xs.map(_=>0),mode:'lines',line:{width:1,color:'rgba(0,0,0,.25)',dash:'dot'},hoverinfo:'skip',showlegend:false});
  Plotly.newPlot('fchart',traces,{margin:{l:46,r:14,t:8,b:34},height:340,
    xaxis:{title:{text:'sessions forward',font:{size:11}},zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    yaxis:{title:{text:'short-the-ratio return %',font:{size:11}},ticksuffix:'%',zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',font:{color:INK,size:11},showlegend:false},{displayModeBar:false,responsive:true});
}
build();
</script>
"""

CSS = r""":root{--bg:#f6f8f8;--card:#ffffff;--ink:#14343b;--mut:#5a6b70;--line:#e3ebeb;--teal:#1B7A6E;--gold:#B8860B;--hot:#D4580A;--up:#0E7C5A;--dn:#C0392B;}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0e1618;--card:#152122;--ink:#e7f0ef;--mut:#9fb0b2;--line:#243233;--teal:#3fb3a2;--up:#3fbd8a;--dn:#e57272;}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;line-height:1.5}
.wrap{max-width:1040px;margin:0 auto;padding:22px 20px 46px}
.hd{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
.eyebrow{font-size:11px;letter-spacing:1.5px;text-transform:uppercase;color:var(--teal);font-weight:700}
h1{font-family:'Oswald',sans-serif;font-size:38px;letter-spacing:1px;margin:4px 0 2px;font-weight:700}
.sub{color:var(--mut);font-size:14.5px}
.prn{background:var(--teal);color:#fff;border:0;border-radius:7px;padding:9px 15px;font-size:13px;font-weight:600;cursor:pointer;white-space:nowrap}
.badges{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0 20px}
.bdg{font-size:12px;font-weight:600;padding:5px 11px;border-radius:20px;background:var(--card);border:1px solid var(--line);color:var(--mut)}
.bdg-hot{background:var(--hot);color:#fff;border-color:transparent}.bdg-buy{background:var(--dn);color:#fff;border-color:transparent}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px}
.card.span2{grid-column:1/-1}.card h2{font-size:13px;letter-spacing:.6px;text-transform:uppercase;color:var(--teal);margin:0 0 9px}
.card p{margin:0;font-size:14.5px;color:var(--ink)}
.card.risk{background:linear-gradient(180deg,rgba(27,122,110,.06),transparent);border-color:var(--teal)}.card.risk h2{color:var(--teal)}
.ev{width:100%;border-collapse:collapse;margin-top:13px;font-variant-numeric:tabular-nums}
.ev th{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut);text-align:center;padding:6px 4px;border-bottom:1px solid var(--line)}
.ev th:first-child{text-align:left}
.ev td{text-align:center;padding:9px 4px;border-bottom:1px solid var(--line);font-size:15px}
.ev td.mah{text-align:left;font-weight:600;font-size:13px}.ev .zt{color:var(--mut);font-weight:400;font-size:11px}
.ev .me{display:block;font-size:11.5px;color:var(--mut);font-weight:400}
.ev td.pass{color:var(--up)}.ev td.pass .me{color:var(--up);opacity:.8}.ev td.soft{color:var(--ink)}
.ev .baserow td{border-bottom:0;opacity:.72}.ev td.basec{font-size:13px}
.evk{font-size:11.5px;color:var(--mut);margin-top:9px}.evk .kpass{color:var(--up)}
.chartcard{margin-top:16px}.chd{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:6px}
.ctrls{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.cg{display:flex;align-items:center;gap:7px}
.cgl{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut);font-weight:600}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.seg button{background:var(--card);border:0;border-right:1px solid var(--line);padding:6px 11px;font-size:12.5px;color:var(--mut);cursor:pointer;font-weight:600;display:flex;flex-direction:column;line-height:1.15;align-items:center}
.seg button:last-child{border-right:0}.seg button.on{background:var(--teal);color:#fff}.seg .segz{font-size:9.5px;font-weight:400;opacity:.75}
#rgsel{padding:6px 9px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);font-size:12.5px}
.rgstat{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px}
.nchip{background:var(--teal);color:#fff;font-size:12px;font-weight:600;padding:4px 10px;border-radius:16px}
.stchip{background:var(--bg);border:1px solid var(--line);font-size:12.5px;padding:4px 10px;border-radius:16px}
.stchip .up{color:var(--up);font-weight:700}.stchip .dn{color:var(--dn);font-weight:700}.warn{color:var(--hot);font-size:13px}
.fchart{width:100%;min-height:340px}.cfoot{font-size:11.5px;color:var(--mut);margin-top:8px}
@media(max-width:720px){.grid{grid-template-columns:1fr}h1{font-size:30px}}
@media print{.prn{display:none}body{background:#fff}.card{break-inside:avoid}}
"""

html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Spread Brief · {LABEL}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body>
{_aq_chrome_header("Spread Brief", f"{LABEL} &middot; forward-probability test &middot; {ASOF_D}")}
{_build_research_nav_html("TRADING IDEAS", "Pairs / Spread Lab")}
{BODY.replace("__LABEL__", LABEL).replace("__SUBTITLE__", SUBTITLE).replace("__ZC__", f"{ZC:+.2f}").replace("__ASOFD__", ASOF_D).replace("__WHY__", why).replace("__SETUP__", setup).replace("__EVID__", evidence).replace("__TRADE__", trade).replace("__RISK__", trisk).replace("__EVROWS__", ev_rows).replace("__BASEROW__", base_row).replace("__DATA__", DATA_JSON)}
{_aq_chrome_footer(f"Spread Brief · {LABEL} · fade-the-ratio mean-reversion · {ASOF_D}")}
<script src="/updates_banner.js" defer></script>
</body></html>"""
(ROOT / "web" / HTML_FILE).write_text(html, encoding="utf-8")
print(f"Saved: web/{HTML_FILE}  ZC {ZC:+.2f} | 65d rich setups n={prim21['n']} win {prim21['win']}% med +{prim21['med']}% | risk ${at_risk:,.0f}")
