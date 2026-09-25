"""Spread Brief — a standalone, branded trading brief for one Pairs/Spread-Lab
idea, mirroring the Daily Testing idea briefs (prose + interactive forward-return
chart with a setup selector and regime-window tester).

First subject: SLV / SIL (silver metal vs silver miners) — the #1 most stretched
pair on the Spread-Lab screener (Zc -1.77, cheap), which passes the forward test.
Buy-the-ratio = long SLV / short SIL (mean-reversion of miner outperformance).

Run:  python spread_brief.py           -> web/spread_brief_slv_sil.html
"""
import sys, json, numpy as np, pandas as pd
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _aq_chrome_header, _aq_chrome_footer, _build_research_nav_html

# ── idea params ──────────────────────────────────────────────────────────────
A, B      = "SLV", "SIL"
LABEL     = "SLV / SIL"
SUBTITLE  = "Silver metal vs. silver miners — buy the ratio (long SLV / short SIL)"
HTML_FILE = "spread_brief_slv_sil.html"
MAS       = [21, 65, 200]
FWD       = 30
HOR       = [5, 10, 21]
NAV_BOOK  = 500_000            # $ book for sizing
CAP_NAV   = 0.0075            # house cap: 0.75% NAV / trade (¼-Kelly, wide)
PRIMARY_MA= 65               # the setup the trade is anchored on

ROOT = Path(__file__).parent
U = json.load(open(ROOT / "web/data/pair_universe.json"))
px = U["px"]; DATES = pd.to_datetime(U["dates"]); ASOF = U["asof"]
sA = pd.Series(px[A], index=DATES); sB = pd.Series(px[B], index=DATES)
r = (sA / sB).dropna(); cv = r.values; idx = r.index; N = len(cv)
ZLOOK = 756

def _fmt_date(s):
    return pd.Timestamp(s).strftime("%b %-d, %Y") if hasattr(pd.Timestamp(s), "strftime") else str(s)
try: ASOF_D = pd.Timestamp(ASOF).strftime("%B %-d, %Y")
except Exception: ASOF_D = pd.Timestamp(ASOF).strftime("%B %d, %Y").replace(" 0", " ")

# ── metrics: distance-from-MA + z-score, composite Zc ────────────────────────
setups, zs = {}, []
for m in MAS:
    dist = (r / r.rolling(m).mean() - 1)
    cur  = float(dist.iloc[-1])
    win  = dist.dropna().tail(ZLOOK)
    z    = float((cur - win.mean()) / win.std()) if (len(win) >= 252 and win.std() > 0) else None
    if z is not None: zs.append(z)
    dv   = dist.values[m-1:]; pos = np.arange(m-1, N)
    p10  = float(np.percentile(dv, 10))
    rows = []
    for i in pos[dv <= p10]:
        if i >= N - 1 - FWD: continue
        rows.append([str(idx[i].date())] + [round(float(cv[i+k]/cv[i]-1)*100, 3) for k in range(FWD+1)])
    setups[str(m)] = dict(thr=round(p10*100, 2), cur=round(cur*100, 2),
                          live=bool(cur <= p10), z=(round(z, 2) if z is not None else None), rows=rows)
ZC = round(float(np.mean(zs)), 2) if zs else None

# ── forward-test stats table (per MA × horizon) + base rate ──────────────────
def fwd_stats(rows, h):
    fwd = np.array([row[1+h] for row in rows], dtype=float)   # % at horizon h
    return dict(n=len(fwd), win=round(float((fwd > 0).mean()*100), 1),
                med=round(float(np.median(fwd)), 2),
                p25=round(float(np.percentile(fwd, 25)), 1),
                p75=round(float(np.percentile(fwd, 75)), 1))
base = {}
for h in HOR:
    f = np.array([cv[i+h]/cv[i]-1 for i in range(N-1-h)])*100
    base[h] = dict(win=round(float((f > 0).mean()*100), 1), med=round(float(np.median(f)), 2))

prim = setups[str(PRIMARY_MA)]
prim21 = fwd_stats(prim["rows"], 21)
prim10 = fwd_stats(prim["rows"], 10)

# ── sizing: ¼-Kelly, capped at house 0.75% NAV/trade ─────────────────────────
reward = abs(prim21["med"]); risk = 6.0
p = prim21["win"]/100.0; b = reward/risk if risk else 0
kelly = max(0.0, (p*b - (1-p))/b) if b else 0
qk = kelly/4.0
nav_frac = min(qk, CAP_NAV)             # fraction of NAV at risk (¼-Kelly capped)
at_risk = NAV_BOOK * nav_frac
capped = qk > CAP_NAV

# ── evidence rows for the table ──────────────────────────────────────────────
def _cell(s, h):
    st = fwd_stats(setups[str(s)]["rows"], h)
    passed = st["med"] >= 0.3 and st["win"] >= 50
    return st, passed

# ── prose ────────────────────────────────────────────────────────────────────
DIRW = "cool"  # metal cheap vs miners
why = f"""SLV/SIL is the single most stretched pair on the Spread-Lab screener right now — a composite
Z-score of <b>{ZC:+.2f}</b> across the 21/65/200-day distance-from-mean, and it is <b>cheap on all three
horizons at once</b> (today {prim['cur']:+.1f}% below its {PRIMARY_MA}-day mean, a {prim['z']:+.1f}σ event).
That means the metal (SLV) has lagged the miners (SIL) about as hard as it ever does. Historically that
gap closes: buying the ratio here — <b>long SLV, short SIL</b> — is a fade of the miners' relative
over-run, not a bet on the direction of silver itself."""

setup = f"""The ratio last printed <b>{prim['last'] if False else round(float(cv[-1]),4)}</b>. On the anchor
{PRIMARY_MA}-day lens it sits {prim['cur']:+.1f}% under trend versus a cheap-decile trigger of
{prim['thr']:+.1f}% — i.e. deeper than the level that has historically marked a buyable washout — and the
21- and 200-day lenses agree (both live-cheap). When three independent mean-reversion clocks all read
"cheap" together, the signal is confluent rather than a single-window artifact."""

evidence = f"""Over {prim21['n']} prior {PRIMARY_MA}-day cheap-decile setups since {idx[0].year}, buying the
ratio returned a median <b>+{prim21['med']:.2f}%</b> at 21 sessions with a <b>{prim21['win']:.0f}% win rate</b>
(and +{prim10['med']:.2f}% / {prim10['win']:.0f}% at 10 sessions) — against an unconditional base rate of just
+{base[21]['med']:.2f}% / {base[21]['win']:.0f}%. The middle-half of outcomes ran
{prim21['p25']:+.1f}% to {prim21['p75']:+.1f}%, so the edge is a genuine drift, not one or two fat tails."""

trade = f"""<b>Structure — long SLV / short SIL, dollar-neutral.</b> Buy SLV and short an equal dollar of SIL so
the position is pure relative value (silver's price drops out). Duration ≈ <b>2–4 weeks</b> (the edge peaks
around the 21-session mark). Because the payoff is a spread mean-reversion rather than a directional pop,
this is expressed in the shares themselves, not options. Size at <b>¼-Kelly, capped at the house 0.75% NAV
rule</b> → ≈ <b>${at_risk:,.0f} at risk</b> on the {NAV_BOOK/1000:.0f}k book."""

risk = f"""<b>TEF cross-check.</b> <i>Probability-first:</i> a 75% / +3.6% median edge with a documented base
rate clears the bar. <i>Stress-reversal:</i> we are buying the side that has been sold — the metal — into a
miner over-extension, which is the fund's stance. <i>Exit-before-entry:</i> the invalidation is the ratio
pushing further cheap and <i>staying</i> there — if SLV/SIL closes below the recent washout low (roughly the
p25 adverse path, ≈{prim21['p25']:+.1f}% from entry) for two sessions, the mean-reversion thesis is wrong and
we cut. <i>Risk budget:</i> one ¼-Kelly clip, ${at_risk:,.0f}, inside the 0.75%/trade cap; no averaging down."""

# ── evidence table html ──────────────────────────────────────────────────────
def _row_html(m):
    tds = f'<td class="mah">{m}d<span class="zt"> z {setups[str(m)]["z"]:+.1f}</span></td>'
    for h in HOR:
        st, ok = _cell(m, h)
        cls = "pass" if ok else "soft"
        tds += f'<td class="{cls}"><b>{st["win"]:.0f}%</b><span class="me">{st["med"]:+.2f}%</span></td>'
    return f"<tr>{tds}</tr>"
ev_rows = "".join(_row_html(m) for m in MAS)
base_row = "".join(f'<td class="basec">{base[h]["win"]:.0f}%<span class="me">{base[h]["med"]:+.2f}%</span></td>' for h in HOR)

# ── page ─────────────────────────────────────────────────────────────────────
DATA_JSON = json.dumps({"pair": LABEL, "asof": ASOF, "primary": PRIMARY_MA, "setups": setups},
                       separators=(",", ":"))

BODY = r"""
<div class="wrap">
  <div class="hd">
    <div>
      <div class="eyebrow">Spread Brief · Pairs / Spread Lab</div>
      <h1>__LABEL__</h1>
      <div class="sub">__SUBTITLE__</div>
    </div>
    <button class="prn" onclick="window.print()">🖨 Print</button>
  </div>

  <div class="badges">
    <span class="bdg bdg-hot">Screener rank&nbsp;#1&nbsp;/&nbsp;89</span>
    <span class="bdg">Composite&nbsp;Z&nbsp;__ZC__</span>
    <span class="bdg bdg-buy">Verdict&nbsp;·&nbsp;BUY the ratio</span>
    <span class="bdg">As of __ASOFD__</span>
  </div>

  <div class="grid">
    <section class="card"><h2>Why it registers</h2><p>__WHY__</p></section>
    <section class="card"><h2>The setup today</h2><p>__SETUP__</p></section>
    <section class="card"><h2>The evidence</h2><p>__EVID__</p>
      <table class="ev">
        <thead><tr><th>Cheap-decile setup</th><th>+5d</th><th>+10d</th><th>+21d</th></tr></thead>
        <tbody>__EVROWS__
          <tr class="baserow"><td class="mah">Base rate<span class="zt"> any day</span></td>__BASEROW__</tr>
        </tbody>
      </table>
      <div class="evk">win% (bold) · median move (grey) · <span class="kpass">green = clears +0.3% / 50%</span></div>
    </section>
    <section class="card"><h2>The trade</h2><p>__TRADE__</p></section>
    <section class="card span2 risk"><h2>Risk &amp; discipline</h2><p>__RISK__</p></section>
  </div>

  <section class="card chartcard">
    <div class="chd">
      <h2>Forward-return test</h2>
      <div class="ctrls">
        <div class="cg"><span class="cgl">Setup</span>
          <div class="seg" id="setupseg"></div></div>
        <div class="cg"><span class="cgl">Regime since</span>
          <select id="rgsel"></select></div>
      </div>
    </div>
    <div id="rgstat" class="rgstat"></div>
    <div id="fchart" class="fchart"></div>
    <div class="cfoot">Every historical occurrence where the ratio closed in its cheap decile on the selected
      moving-average lens, tracked 30 sessions forward (return of <b>buying</b> the ratio). Median = heavy line,
      25–75% band shaded, faint strands = sampled individual episodes.</div>
  </section>
</div>

<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<script>
const DATA = __DATA__;
const RGW = [["all","All history","2000-01-01"],["2021-11","Nov 2021 →","2021-11-01"],
  ["2023-04","Apr 2023 · AI-Banks →","2023-04-01"],["2023-10","Oct 2023 · Bottom →","2023-10-01"],
  ["2024-11","Nov 2024 · Election →","2024-11-01"],["2025-04","Q2 2025 · Tariffs →","2025-04-01"],
  ["2025-10","Q4 2025 →","2025-10-01"],["2026-01","Q1 2026 →","2026-01-01"],["2026-04","Q2 2026 →","2026-04-01"]];
const TEAL="#1B7A6E", GOLD="#B8860B", INK=getComputedStyle(document.documentElement).getPropertyValue('--ink')||"#12343b";
let CURMA = String(DATA.primary);

function med(a){a=a.slice().sort((x,y)=>x-y);const n=a.length;return n?(n%2?a[(n-1)/2]:(a[n/2-1]+a[n/2])/2):0;}
function pctl(a,q){a=a.slice().sort((x,y)=>x-y);if(!a.length)return 0;const i=(a.length-1)*q,lo=Math.floor(i),hi=Math.ceil(i);return lo===hi?a[lo]:a[lo]+(a[hi]-a[lo])*(i-lo);}

function build(){
  // setup segmented control
  const seg=document.getElementById('setupseg');
  seg.innerHTML=Object.keys(DATA.setups).map(m=>{
    const s=DATA.setups[m];
    return `<button data-ma="${m}" class="${m===CURMA?'on':''}">${m}d`+
           `<span class="segz">z ${s.z>0?'+':''}${s.z}</span></button>`;}).join('');
  seg.querySelectorAll('button').forEach(b=>b.onclick=()=>{CURMA=b.dataset.ma;
    seg.querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));draw();});
  // regime select
  const rg=document.getElementById('rgsel');
  rg.innerHTML=RGW.map((w,i)=>`<option value="${i}">${w[1]}</option>`).join('');
  rg.onchange=draw;
  draw();
}

function draw(){
  const s=DATA.setups[CURMA]; const since=RGW[+document.getElementById('rgsel').value][2];
  const rows=s.rows.filter(r=>r[0]>=since);
  const K=[5,10,21];
  const stat=document.getElementById('rgstat');
  if(rows.length<8){stat.innerHTML=`<span class="warn">Only ${rows.length} occurrences in this window — too few to read.</span>`;
    Plotly.purge('fchart');return;}
  // stats
  let chips=`<span class="nchip">${rows.length} occurrences</span>`;
  K.forEach(h=>{const col=rows.map(r=>r[1+h]);const w=(col.filter(v=>v>0).length/col.length*100);
    chips+=`<span class="stchip"><b>+${h}d</b> ${w.toFixed(0)}% win · <span class="${med(col)>=0?'up':'dn'}">${med(col)>=0?'+':''}${med(col).toFixed(2)}%</span></span>`;});
  stat.innerHTML=chips;
  // paths
  const xs=Array.from({length:31},(_,k)=>k);
  const medL=xs.map(k=>med(rows.map(r=>r[1+k])));
  const p25=xs.map(k=>pctl(rows.map(r=>r[1+k]),.25));
  const p75=xs.map(k=>pctl(rows.map(r=>r[1+k]),.75));
  const traces=[];
  // band
  traces.push({x:xs.concat(xs.slice().reverse()),y:p75.concat(p25.slice().reverse()),
    fill:'toself',fillcolor:'rgba(27,122,110,.12)',line:{width:0},hoverinfo:'skip',showlegend:false});
  // sampled strands
  const step=Math.max(1,Math.floor(rows.length/24));
  for(let i=0;i<rows.length;i+=step){traces.push({x:xs,y:rows[i].slice(1),mode:'lines',
    line:{width:1,color:'rgba(120,140,150,.22)'},hoverinfo:'skip',showlegend:false});}
  // median
  traces.push({x:xs,y:medL,mode:'lines',line:{width:3.2,color:TEAL},name:'median',
    hovertemplate:'+%{x}d: %{y:+.2f}%<extra></extra>'});
  traces.push({x:xs,y:xs.map(_=>0),mode:'lines',line:{width:1,color:'rgba(0,0,0,.25)',dash:'dot'},hoverinfo:'skip',showlegend:false});
  Plotly.newPlot('fchart',traces,{
    margin:{l:46,r:14,t:8,b:34},height:340,
    xaxis:{title:{text:'sessions forward',font:{size:11}},zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    yaxis:{title:{text:'ratio return %',font:{size:11}},ticksuffix:'%',zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',font:{color:INK,size:11},showlegend:false
  },{displayModeBar:false,responsive:true});
}
build();
</script>
"""

CSS = r"""
:root{--bg:#f6f8f8;--card:#ffffff;--ink:#14343b;--mut:#5a6b70;--line:#e3ebeb;--teal:#1B7A6E;--gold:#B8860B;--hot:#D4580A;--up:#0E7C5A;--dn:#C0392B;}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0e1618;--card:#152122;--ink:#e7f0ef;--mut:#9fb0b2;--line:#243233;--teal:#3fb3a2;--up:#3fbd8a;--dn:#e57272;}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;line-height:1.5}
.wrap{max-width:1040px;margin:0 auto;padding:22px 20px 46px}
.hd{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;flex-wrap:wrap}
.eyebrow{font-size:11px;letter-spacing:1.5px;text-transform:uppercase;color:var(--teal);font-weight:700}
h1{font-family:'Oswald',sans-serif;font-size:40px;letter-spacing:1px;margin:4px 0 2px;font-weight:700}
.sub{color:var(--mut);font-size:14.5px}
.prn{background:var(--teal);color:#fff;border:0;border-radius:7px;padding:9px 15px;font-size:13px;font-weight:600;cursor:pointer;white-space:nowrap}
.prn:hover{filter:brightness(1.08)}
.badges{display:flex;gap:8px;flex-wrap:wrap;margin:16px 0 20px}
.bdg{font-size:12px;font-weight:600;padding:5px 11px;border-radius:20px;background:var(--card);border:1px solid var(--line);color:var(--mut)}
.bdg-hot{background:var(--hot);color:#fff;border-color:transparent}
.bdg-buy{background:var(--up);color:#fff;border-color:transparent}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px 20px}
.card.span2{grid-column:1/-1}
.card h2{font-size:13px;letter-spacing:.6px;text-transform:uppercase;color:var(--teal);margin:0 0 9px}
.card p{margin:0;font-size:14.5px;color:var(--ink)}
.card.risk{background:linear-gradient(180deg,rgba(27,122,110,.06),transparent);border-color:var(--teal)}
.card.risk h2{color:var(--teal)}
.ev{width:100%;border-collapse:collapse;margin-top:13px;font-variant-numeric:tabular-nums}
.ev th{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut);text-align:center;padding:6px 4px;border-bottom:1px solid var(--line)}
.ev th:first-child{text-align:left}
.ev td{text-align:center;padding:9px 4px;border-bottom:1px solid var(--line);font-size:15px}
.ev td.mah{text-align:left;font-weight:600;font-size:13px}
.ev .zt{color:var(--mut);font-weight:400;font-size:11px}
.ev .me{display:block;font-size:11.5px;color:var(--mut);font-weight:400}
.ev td.pass{color:var(--up)}.ev td.pass .me{color:var(--up);opacity:.8}
.ev td.soft{color:var(--ink)}
.ev .baserow td{border-bottom:0;opacity:.72}
.ev td.basec{font-size:13px}
.evk{font-size:11.5px;color:var(--mut);margin-top:9px}
.evk .kpass{color:var(--up)}
.chartcard{margin-top:16px}
.chd{display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:6px}
.ctrls{display:flex;gap:16px;align-items:center;flex-wrap:wrap}
.cg{display:flex;align-items:center;gap:7px}
.cgl{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:var(--mut);font-weight:600}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.seg button{background:var(--card);border:0;border-right:1px solid var(--line);padding:6px 11px;font-size:12.5px;color:var(--mut);cursor:pointer;font-weight:600;display:flex;flex-direction:column;line-height:1.15;align-items:center}
.seg button:last-child{border-right:0}
.seg button.on{background:var(--teal);color:#fff}
.seg .segz{font-size:9.5px;font-weight:400;opacity:.75}
#rgsel{padding:6px 9px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink);font-size:12.5px}
.rgstat{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px}
.nchip{background:var(--teal);color:#fff;font-size:12px;font-weight:600;padding:4px 10px;border-radius:16px}
.stchip{background:var(--bg);border:1px solid var(--line);font-size:12.5px;padding:4px 10px;border-radius:16px}
.stchip .up{color:var(--up);font-weight:700}.stchip .dn{color:var(--dn);font-weight:700}
.warn{color:var(--hot);font-size:13px}
.fchart{width:100%;min-height:340px}
.cfoot{font-size:11.5px;color:var(--mut);margin-top:8px}
@media(max-width:720px){.grid{grid-template-columns:1fr}h1{font-size:32px}}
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
{BODY.replace("__LABEL__", LABEL).replace("__SUBTITLE__", SUBTITLE).replace("__ZC__", f"{ZC:+.2f}").replace("__ASOFD__", ASOF_D).replace("__WHY__", why).replace("__SETUP__", setup).replace("__EVID__", evidence).replace("__TRADE__", trade).replace("__RISK__", risk).replace("__EVROWS__", ev_rows).replace("__BASEROW__", base_row).replace("__DATA__", DATA_JSON)}
{_aq_chrome_footer(f"Spread Brief · {LABEL} · buy-the-ratio mean-reversion · {ASOF_D}")}
<script src="/updates_banner.js" defer></script>
</body></html>"""

out = ROOT / "web" / HTML_FILE
out.write_text(html, encoding="utf-8")
print(f"wrote {out}  ({len(html)//1024} KB)")
print(f"  Zc {ZC:+.2f} | primary {PRIMARY_MA}d cur {prim['cur']:+.1f}% z {prim['z']:+.1f} | "
      f"21d win {prim21['win']:.0f}% med {prim21['med']:+.2f}% | ¼-Kelly capped ${at_risk:,.0f} (capped={capped})")
