"""
STORM 50 — the daily rigor-ranked idea board across all research
================================================================
Pools every scanner feed (cand_*.json), then runs each idea through the STORM
rigor — Setup · Timing · Odds · Risk · Magnitude — grading each dimension from
the data (the scanner's own forward-edge for Odds/Magnitude; live momentum &
distance-from-50d for Timing; generic 21d adverse/favorable excursion for Risk;
multi-scanner confluence for Setup). Ranks the top 50 by a STORM score that
bakes in the penalties, tags each PASS / CONDITIONAL / CUT, and flags where the
edge thins. Output: web/storm50.html (+ web/data/storm50.json).
"""
import os, sys, glob, json, re
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _scan_fetch)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))
WEB = Path(__file__).parent / "web"; (WEB / "data").mkdir(parents=True, exist_ok=True)
ACCENT = "#6D28D9"
GRN, AMB, RED, INK, MUT = "#1B7A43", "#B7791F", "#B22222", "#12233A", "#6B7A8A"
HZ = 21

SRC_LBL = {"portal": "Trigger Portal", "movers": "Large Movers", "hilo": "High/Low Breaks",
           "touch": "65d Touch", "outrev": "Outside Reversal", "rangeclose": "Range-Close",
           "outrevday": "Outside-Day", "revtrend": "Reversal+Trend"}
SRC_HREF = {"portal": "trigger_portal.html", "movers": "large_movers.html", "hilo": "high_low_breaks.html",
            "touch": "touch_go.html", "outrev": "outside_reversal.html", "rangeclose": "range_close.html"}

# ── 1. pool candidates across all feeds (merge srcs = confluence) ─────────────
pool = {}
for f in glob.glob(str(WEB / "data" / "cand_*.json")):
    try:
        rows = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    for c in rows:
        key = (c.get("inst"), c.get("trade"))
        c["srcs"] = sorted(set(c.get("srcs") or [c.get("source")]))
        if key in pool:
            p = pool[key]
            p["srcs"] = sorted(set(p["srcs"]) | set(c["srcs"]))
            if (c.get("escore") or 0) > (p.get("escore") or 0):
                s = p["srcs"]; pool[key] = c; pool[key]["srcs"] = s
        else:
            pool[key] = c
cands = list(pool.values())
print(f"Pooled {len(cands)} unique ideas across {len({c.get('source') for c in cands})} feeds")

# ── 2. price series (single or ratio) for Timing + Risk ──────────────────────
def legs(inst):
    return [x.strip() for x in str(inst).replace("+", "/").split("/") if x.strip()]
alllegs = sorted({t for c in cands for t in legs(c.get("inst", ""))})
print(f"Fetching {len(alllegs)} leg tickers...")
raw = _scan_fetch(alllegs, "storm50_px", INTRADAY)
C = raw["Close"] if "Close" in raw.columns.get_level_values(0) else raw
ASOF = C["SPY"].dropna().index[-1] if "SPY" in C.columns else C.dropna(how="all").index[-1]
def series(inst):
    ls = legs(inst)
    cols = [C[t] for t in ls if t in C.columns]
    if len(cols) != len(ls) or not cols:
        return None
    if len(cols) == 1:
        return cols[0].dropna()
    df = pd.concat(cols, axis=1).dropna()
    return (df.iloc[:, 0] / df.iloc[:, 1]) if len(df) else None

# ── 3. STORM rigor per idea ──────────────────────────────────────────────────
def _fwd_excursion(s, dirsign, win=21, look=500):
    """Generic favorable-MFE and adverse-MAE over `win` days, median across the
    last `look` events — a signal-agnostic risk read (how much heat this name
    makes you take in the trade direction)."""
    v = s.values[-(look + win):]
    if len(v) < win + 30:
        return None, None
    mfe, mae = [], []
    for i in range(len(v) - win):
        path = dirsign * (v[i + 1:i + 1 + win] / v[i] - 1) * 100
        mfe.append(float(np.max(path))); mae.append(float(np.min(path)))
    return float(np.median(mfe)), float(np.median(mae))

def grade_row(c):
    inst = c.get("inst"); trade = c.get("trade", "long"); dirsign = 1 if trade == "long" else -1
    m21 = c.get("m21"); w21 = c.get("w21"); n = c.get("n") or 0; e = c.get("escore") or 0.0
    fav_m = (m21 if m21 is not None else 0) * dirsign            # favorable median 21d move %
    fav_w = (w21 if w21 is not None else 50) if trade == "long" else (100 - (w21 if w21 is not None else 50))
    k = len(c.get("srcs") or [c.get("source")])
    s = series(inst)
    mom21 = d50 = vol21 = rr = mfe = mae = None
    if s is not None and len(s) > 60:
        mom21 = (s.iloc[-1] / s.iloc[-22] - 1) * 100
        d50 = (s.iloc[-1] / s.tail(50).mean() - 1) * 100
        vol21 = float(np.std(np.diff(np.log(s.tail(63).values)))) * 100 * np.sqrt(HZ)
        mfe, mae = _fwd_excursion(s, dirsign)
        if mae and mae < 0:
            rr = abs(mfe / mae)
    fav_d50 = (d50 or 0) * dirsign         # how extended in the trade's direction (+ = chasing)
    fav_mom = (mom21 or 0) * dirsign
    fresh = bool(c.get("fresh"))

    # dimension grades: 2=pass 1=warn 0=fail
    O = 2 if (fav_w >= 60 and n >= 12 and e >= 0.5) else 1 if (fav_w >= 55 and e > 0) else 0
    magr = (fav_m / vol21) if vol21 else 0
    M = 2 if (fav_m >= 2.0 and magr >= 0.30) else 1 if fav_m >= 1.0 else 0
    S = 2 if k >= 2 else 1
    if rr is None:
        R = 1
    else:
        R = 2 if rr >= 1.8 else 1 if rr >= 1.3 else 0
    if fav_d50 > 15:
        T = 0
    elif fav_d50 > 8 or not fresh:
        T = 1
    else:
        T = 2

    conf = 1.0 + 0.25 * (k - 1)
    front = 1.10 if fav_mom > 0 else 0.95
    tmult = {2: 1.0, 1: 0.85, 0: 0.62}[T]
    rmult = {2: 1.12, 1: 1.0, 0: 0.70}[R]
    fmult = 1.05 if fresh else 1.0
    score = round((e or 0.01) * conf * front * tmult * rmult * fmult, 3)

    tot = S + T + O + R + M                       # 0..10
    if O == 0 or M == 0 or R == 0:               # no edge / noise / bleed>reward → out
        verdict = "CUT"
    elif tot >= 8 and O == 2 and T >= 1:         # high-conviction, clean across the board
        verdict = "PASS"
    elif tot >= 5:                                # real edge, one soft spot
        verdict = "COND"
    else:
        verdict = "CUT"
    return dict(inst=inst, cls=c.get("cls", ""), trade=trade, signal=c.get("signal", ""),
                srcs=c.get("srcs") or [c.get("source")], href=c.get("href", ""),
                px=c.get("px"), n=int(n), fav_w=round(fav_w), fav_m=round(fav_m, 2),
                e=round(e, 2), rr=(round(rr, 2) if rr else None), d50=round(fav_d50, 1),
                mom=round(fav_mom, 1), vol=(round(vol21, 1) if vol21 else None),
                mae=(round(mae, 1) if mae is not None else None),
                fresh=fresh, S=S, T=T, O=O, R=R, M=M, score=score, verdict=verdict)

graded = [grade_row(c) for c in cands]
graded.sort(key=lambda r: -r["score"])
TOP = graded[:50]
for i, r in enumerate(TOP, 1):
    r["rank"] = i
(WEB / "data" / "storm50.json").write_text(json.dumps(TOP, separators=(",", ":")), encoding="utf-8")
nP = sum(r["verdict"] == "PASS" for r in TOP); nC = sum(r["verdict"] == "COND" for r in TOP); nX = sum(r["verdict"] == "CUT" for r in TOP)
print(f"Top 50: {nP} PASS · {nC} CONDITIONAL · {nX} CUT")

# ── 4. render ─────────────────────────────────────────────────────────────────
asof_txt = _fmt_stamp()
def _srcline(srcs):
    return " · ".join(SRC_LBL.get(s, s) for s in srcs)
ROWS = json.dumps([{k: r[k] for k in ("rank","inst","cls","trade","signal","srcs","px","n","fav_w",
                    "fav_m","e","rr","d50","mom","vol","mae","fresh","S","T","O","R","M","score","verdict")}
                   for r in TOP], separators=(",", ":"))
SRCJSON = json.dumps(SRC_LBL, separators=(",", ":"))

CSS = """
<style>
:root{--acc:#6D28D9;--ink:#12233A;--mut:#6B7A8A;--line:#E6E3EF;--grn:#1B7A43;--amb:#B7791F;--red:#B22222;}
*{box-sizing:border-box}
body{margin:0;background:#F5F4F9;color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1280px;margin:0 auto;padding:18px 20px 60px}
.intro{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:14px 0 16px}
.intro h1{font-size:19px;margin:0 0 5px}
.intro p{font-size:12.5px;line-height:1.6;color:#3A4655;margin:6px 0 0;max-width:1000px}
.strip{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 16px}
.stat{flex:1 1 130px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 13px}
.stat .k{font-size:10px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--mut)}
.stat .v{font-size:21px;font-weight:800;margin-top:2px}
.stat .s{font-size:10.5px;color:var(--mut)}
.bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 10px}
.filt{display:flex;gap:5px;flex-wrap:wrap}
.filt button{font:inherit;font-size:11.5px;font-weight:600;padding:5px 11px;border:1px solid var(--line);background:#fff;color:var(--mut);border-radius:18px;cursor:pointer}
.filt button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
#q{font:inherit;font-size:12px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;width:150px}
.tblscroll{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}
table.st{width:100%;border-collapse:collapse;font-size:12px;min-width:1080px}
table.st th{position:sticky;top:0;background:#F7F6FB;color:var(--mut);font-size:9.5px;font-weight:700;letter-spacing:.03em;text-transform:uppercase;padding:8px 8px;text-align:right;border-bottom:2px solid var(--line);cursor:pointer;white-space:nowrap;user-select:none}
table.st th.lft{text-align:left}
table.st th:hover{color:var(--acc)}
table.st td{padding:6px 8px;border-bottom:1px solid #F1EFF7;text-align:right;white-space:nowrap}
table.st td.lft{text-align:left}
table.st tbody tr:hover{background:#FAF8FE}
td.inst b{font-size:12.5px} td.inst .sg{font-size:10px;color:var(--mut);display:block;max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.g{display:inline-block;width:17px;height:17px;line-height:17px;text-align:center;border-radius:5px;font-size:11px;font-weight:800}
.gP{background:#E4F3EA;color:var(--grn)} .gW{background:#FBF1DD;color:var(--amb)} .gF{background:#F7E3E3;color:var(--red)}
.vd{font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:20px;letter-spacing:.03em}
.vPASS{background:#E4F3EA;color:var(--grn)} .vCOND{background:#FBF1DD;color:var(--amb)} .vCUT{background:#F1ECF0;color:#9A8FA6}
.dir{font-size:9.5px;font-weight:700;padding:1px 6px;border-radius:4px}
.dL{background:#E4F3EA;color:var(--grn)} .dS{background:#F7E3E3;color:var(--red)}
.src{font-size:9.5px;color:var(--acc);font-weight:600}
.conf{font-size:9px;background:var(--acc);color:#fff;border-radius:10px;padding:1px 6px;font-weight:700;margin-left:4px}
.note{font-size:11px;color:var(--mut);margin:10px 2px 0;line-height:1.5}
/* idea card modal */
.iov{display:none;position:fixed;inset:0;background:rgba(18,35,58,.5);z-index:100;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.ibox{background:#fff;border-radius:14px;max-width:600px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.3);overflow:hidden}
.ihd{padding:15px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.ihd h3{margin:0;font-size:20px;letter-spacing:-.01em}
.ihd .x{margin-left:auto;cursor:pointer;font-size:22px;color:var(--mut);border:none;background:none}
.ibody{padding:16px 20px 20px}
.iblk{margin-bottom:15px}
.iblk h4{margin:0 0 6px;font-size:10.5px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.iblk ul{margin:0;padding-left:17px}
.iblk li{font-size:13px;line-height:1.55;margin-bottom:3px;color:#28313E}
.iexp{background:#F0FAF3;border:1px solid #CDE9D6;border-radius:9px;padding:10px 13px;font-size:13px;color:#155030}
.iexp b{font-size:16px}
.istruct{background:#F6F4FB;border:1px solid #E2DBF2;border-left:4px solid var(--acc);border-radius:0 9px 9px 0;padding:11px 14px}
.istruct .nm{font-size:14.5px;font-weight:800;color:var(--acc);margin-bottom:3px}
.istruct .dt{font-size:12.5px;line-height:1.5;color:#28313E}
.istruct .wy{font-size:11.5px;color:var(--mut);margin-top:5px;font-style:italic}
.irisk{font-size:12px;color:#7A3A1A;background:#FCF3EC;border-radius:8px;padding:8px 12px;margin-top:4px}
</style>
"""

JS = """
<script>
const ROWS=__ROWS__, SRC=__SRC__;
const GC={2:'gP',1:'gW',0:'gF'}, GT={2:'✓',1:'~',0:'✗'};
let FILT='all', SORT='rank', ASC=true, Q='';
const COLS=[
 {k:'rank',l:'#'},{k:'inst',l:'Idea',lft:true},{k:'score',l:'STORM',f:v=>v.toFixed(2)},
 {k:'S',l:'S',g:1},{k:'T',l:'T',g:1},{k:'O',l:'O',g:1},{k:'R',l:'R',g:1},{k:'M',l:'M',g:1},
 {k:'fav_w',l:'Win%',f:v=>v+'%'},{k:'fav_m',l:'Edge',f:v=>(v>=0?'+':'')+v+'%'},
 {k:'rr',l:'R:R',f:v=>v==null?'—':v.toFixed(1)},{k:'d50',l:'vs50d',f:v=>(v>=0?'+':'')+v+'%'},
 {k:'n',l:'n'},{k:'verdict',l:'Verdict'}];
function pill(r){return `<span class="vd v${r.verdict}">${r.verdict}</span>`;}
function render(){
  const q=Q.toUpperCase();
  let rs=ROWS.filter(r=>(FILT==='all'||r.verdict===FILT)&&(!q||r.inst.toUpperCase().includes(q)));
  rs.sort((a,b)=>{let x=a[SORT],y=b[SORT];x=x==null?-1e9:x;y=y==null?-1e9:y;
    if(typeof x==='string')return ASC?(x<y?-1:1):(x>y?-1:1);return ASC?x-y:y-x;});
  document.getElementById('tb').innerHTML=rs.map(r=>{
    const tds=COLS.map(c=>{
      if(c.k==='inst'){const cf=r.srcs.length>1?`<span class="conf">${r.srcs.length}×</span>`:'';
        const sr=r.srcs.map(s=>SRC[s]||s).join(' · ');
        return `<td class="lft inst"><b>${r.inst}</b> <span class="dir d${r.trade==='long'?'L':'S'}">${r.trade==='long'?'LONG':'SHORT'}</span>${cf}<span class="sg">${r.signal} — <span class="src">${sr}</span></span></td>`;}
      if(c.g)return `<td><span class="g ${GC[r[c.k]]}">${GT[r[c.k]]}</span></td>`;
      if(c.k==='verdict')return `<td>${pill(r)}</td>`;
      const v=r[c.k]; return `<td>${c.f?c.f(v):(v==null?'—':v)}</td>`;
    }).join('');
    return `<tr onclick="openIdea(${r.rank})" style="cursor:pointer">${tds}</tr>`;
  }).join('');
  document.getElementById('cnt').textContent=rs.length;
}
function fpx(v){return v>=100?v.toFixed(0):v.toFixed(2);}
function recStructure(r){
  const px=r.px||0, em=Math.abs(r.fav_m||0), L=r.trade==='long';
  const overext=r.T===0, strong=r.M===2, hi=r.fav_w>=64, conv=r.verdict==='PASS';
  const up=v=>fpx(px*(1+v/100)), dn=v=>fpx(px*(1-v/100));
  if(L){
    if(overext) return {nm:'Long stock + short call (buy-write)',
      dt:`Own the stock; sell a call near ${up(Math.max(5,em))} (~1 expected-move OTM).`,
      wy:`It's already ${r.d50>0?'+':''}${r.d50}% over its 50-day — take the exposure but cap the chase and let premium cut your basis.`};
    if(strong&&conv&&em>=5&&r.fresh) return {nm:'Long calls',
      dt:`Buy slightly-ITM/ATM calls (~${fpx(px)}), 4–8 weeks out.`,
      wy:`High conviction + a big expected move (${em}%) — pay for convex upside, risk defined to the premium.`};
    if(strong) return {nm:'Long call spread',
      dt:`Buy ~ATM (${fpx(px)}), sell ~${up(em)} — about the expected move wide.`,
      wy:`Strong edge with defined risk; the short strike funds most of the premium and sits at the median target.`};
    if(hi) return {nm:'Short put spread (bull put)',
      dt:`Sell the ${dn(3)} put, buy the ${dn(7)} put (~3–7% below spot).`,
      wy:`High-probability, modest move — collect premium and win if it holds, rises, or only dips slightly. Defined risk.`};
    return {nm:'Long stock', dt:`Straight long; add on a pullback toward the 50-day.`,
      wy:`A moderate edge — simplest expression, no premium decay working against you.`};
  } else {
    if(overext) return {nm:'Short call spread (bear call)',
      dt:`Sell the ${up(3)} call, buy the ${up(7)} call (~3–7% above spot).`,
      wy:`Already ${r.d50}% under its 50-day — don't press a naked short; sell upside premium with defined risk.`};
    if(strong) return {nm:'Long put spread (bear put)',
      dt:`Buy ~ATM (${fpx(px)}), sell ~${dn(em)} — about the expected down-move wide.`,
      wy:`Big expected drop (${em}%) with risk defined to the debit; the short strike sits at the median target.`};
    if(hi) return {nm:'Short call spread (bear call)',
      dt:`Sell the ${up(3)} call, buy the ${up(7)} call.`,
      wy:`High-probability fade — collect premium, win if it drops, holds, or only ticks up. Defined risk.`};
    return {nm:'Long puts', dt:`Buy ~ATM puts 4–8 weeks out (or short the stock with a stop above the signal high).`,
      wy:`A moderate down-edge — puts cap the risk to the premium.`};
  }
}
function openIdea(rank){
  const r=ROWS.find(x=>x.rank===rank); if(!r)return;
  const L=r.trade==='long', em=Math.abs(r.fav_m||0), isRatio=r.inst.includes('/');
  const srcs=r.srcs.map(s=>SRC[s]||s).join(', ');
  const why=[];
  why.push(r.srcs.length>1?`<b>Confluence</b> — ${r.srcs.length} independent scanners flag it (${srcs}).`:`<b>Source</b> — ${srcs}.`);
  why.push(`<b>Odds</b> — ${r.fav_w}% of ${r.n} analogs closed favorable over ~21 sessions${r.e?` · edge ${r.e}`:''}.`);
  why.push(`<b>Magnitude</b> — ~${em}% median move${r.vol?` vs a ~${r.vol}% typical 21-day swing`:''}.`);
  if(r.rr)why.push(`<b>Risk</b> — reward:risk ≈ ${r.rr}${r.mae!=null?` (typical adverse heat ~${r.mae}%)`:''}.`);
  why.push(r.T===0?`<b>Timing ⚠</b> — already ${r.d50>0?'+':''}${r.d50}% vs its 50-day; the entry is stretched.`
                  :`<b>Timing</b> — ${r.mom>=0?'momentum aligned':'pulled back into support'}, ${r.d50>0?'+':''}${r.d50}% vs 50-day.`);
  const st=recStructure(r);
  const structHtml=isRatio
    ? `<div class="nm">Ratio spread</div><div class="dt">Express directly: ${L?'long':'short'} ${r.inst.split('/')[0]} / ${L?'short':'long'} ${r.inst.split('/')[1]}, sized dollar-neutral.</div><div class="wy">${st.wy}</div>`
    : `<div class="nm">${st.nm}</div><div class="dt">${st.dt}</div><div class="wy">${st.wy}</div>`;
  document.getElementById('iT').textContent=r.inst;
  document.getElementById('ibody').innerHTML=`<div class="ibody">
    <div class="iblk"><h4>The idea</h4><ul><li>${r.inst} — <b>${L?'LONG':'SHORT'}</b>. ${r.signal}.</li></ul></div>
    <div class="iblk"><h4>Why</h4><ul>${why.map(w=>`<li>${w}</li>`).join('')}</ul></div>
    <div class="iblk"><h4>Expected return</h4><div class="iexp"><b>${L?'+':'−'}${em}%</b> median over ~21 sessions · ${r.fav_w}% hit rate (n=${r.n}).</div></div>
    <div class="iblk"><h4>Recommended structure</h4><div class="istruct">${structHtml}</div>
      <div class="irisk">Invalidation: a daily close back against the signal (through the setup ${L?'low':'high'}). Verdict: <b>${r.verdict}</b>${r.verdict==='COND'?' — real edge, size down or wait for a better entry.':(r.verdict==='CUT'?' — fails a rigor gate; shown for context.':'.')}</div></div>
  </div>`;
  document.getElementById('iov').style.display='flex';
}
function closeIdea(e){if(e&&e.target!==document.getElementById('iov')&&e.type==='click')return;document.getElementById('iov').style.display='none';}
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeIdea();});
function setSort(k){if(SORT===k)ASC=!ASC;else{SORT=k;ASC=(k==='rank');}render();}
function setF(f,b){FILT=f;document.querySelectorAll('.filt button').forEach(x=>x.classList.remove('on'));b.classList.add('on');render();}
document.addEventListener('DOMContentLoaded',()=>{
  document.getElementById('th').innerHTML='<tr>'+COLS.map(c=>`<th class="${c.lft?'lft':''}" onclick="setSort('${c.k}')">${c.l}</th>`).join('')+'</tr>';
  document.getElementById('q').addEventListener('input',e=>{Q=e.target.value;render();});
  render();
});
</script>
"""

strip = "".join([
    f'<div class="stat"><div class="k">Ideas ranked</div><div class="v">{len(TOP)}</div><div class="s">of {len(cands)} pooled</div></div>',
    f'<div class="stat"><div class="k">Pass rigor</div><div class="v" style="color:{GRN}">{nP}</div><div class="s">clean STORM</div></div>',
    f'<div class="stat"><div class="k">Conditional</div><div class="v" style="color:{AMB}">{nC}</div><div class="s">edge, one flaw</div></div>',
    f'<div class="stat"><div class="k">Cut</div><div class="v" style="color:#9A8FA6">{nX}</div><div class="s">fails a gate</div></div>',
    f'<div class="stat"><div class="k">Confluence</div><div class="v">{sum(1 for r in TOP if len(r["srcs"])>1)}</div><div class="s">≥2 scanners agree</div></div>',
])

body = f"""
{_aq_chrome_header("STORM 50 — Daily Rigor-Ranked Ideas", f"Every research feed, filtered through Setup · Timing · Odds · Risk · Magnitude · {_fmt_date(ASOF)}")}
{_build_research_nav_html("PORTFOLIO", "🎯 STORM 50")}
{CSS}
<div class="wrap">
  <div class="intro">
    <h1>The 50 best ideas across the platform, ranked by rigor</h1>
    <p>Every scanner feed pooled, then each idea graded on the five STORM dimensions — <b>S</b>etup (multi-scanner confluence), <b>T</b>iming (momentum aligned &amp; not over-extended vs the 50-day), <b>O</b>dds (the forward win-rate &amp; sample), <b>R</b>isk (reward-to-risk from typical 21-day adverse excursion), <b>M</b>agnitude (expected move vs the name's own volatility). The <b>STORM</b> score bakes in the penalties; each idea is tagged <span class="vd vPASS">PASS</span> / <span class="vd vCOND">COND</span> / <span class="vd vCUT">CUT</span>. Click a column to sort. The edge usually thins well before #50 — the verdict tells you where.</p>
  </div>
  <div class="strip">{strip}</div>
  <div class="bar">
    <div class="filt"><button class="on" onclick="setF('all',this)">All</button>
      <button onclick="setF('PASS',this)">Pass</button>
      <button onclick="setF('COND',this)">Conditional</button>
      <button onclick="setF('CUT',this)">Cut</button></div>
    <span style="flex:1"></span><span style="font-size:11.5px;color:var(--mut)"><span id="cnt"></span> shown</span>
    <input id="q" placeholder="Filter…" autocomplete="off">
  </div>
  <div class="tblscroll"><table class="st"><thead id="th"></thead><tbody id="tb"></tbody></table></div>
  <div class="note" style="margin-top:6px"><b>Click any row</b> for the trade idea — the thesis, the expected return, and a recommended options structure.</div>
  <div class="note">STORM = Setup · Timing · Odds · Risk · Magnitude, graded ✓ pass / ~ warn / ✗ fail. Odds &amp; Magnitude use each scanner's own forward-return study (win% and median 21d move, direction-adjusted for shorts). Timing &amp; Risk are computed live: momentum vs the 50-day, and the median favorable/adverse 21-day excursion (R:R). Setup = how many independent scanners flag the idea. CUT = fails Odds, Risk, or Magnitude outright. Ranked by the composite STORM score. Educational research, not advice.</div>
</div>
<div class="iov" id="iov" onclick="closeIdea(event)">
  <div class="ibox" onclick="event.stopPropagation()">
    <div class="ihd"><h3 id="iT">—</h3><span style="font-size:11px;color:var(--mut)">trade idea · educational, not advice</span><button class="x" onclick="closeIdea()">×</button></div>
    <div id="ibody"></div>
  </div>
</div>
{_aq_chrome_footer(f"STORM 50 · {asof_txt} · {len(cands)} ideas pooled across all research feeds")}
{JS.replace("__ROWS__", ROWS).replace("__SRC__", SRCJSON)}
"""
html = ("<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>STORM 50 — Alpha Query</title></head><body>" + body + "</body></html>")
(WEB / "storm50.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'storm50.html'}  ({len(html):,} bytes)")
