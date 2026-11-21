"""
regime_protocol.py — THE REGIME PROTOCOL: the written rule + the nightly evidence for theme regime testing
==========================================================================================================
Brad, 2026-09-18: "recreate the testing board to acknowledge these changes, particularly a new idea named
Regime Protocol which outlines our testing model / algorithm per regimes … per our system of rules we do NOT
ever manufacture an edge. We live and breathe with probability advantage."

This page is the rulebook AND the audit: it states the algorithm once, then re-runs the evidence every night so
the regime assumption stays explicit, testable and reversible.
  · the 6-rule algorithm (theme → dated catalyst → adaptive blend → like-for-like base → rank/size on the blend
    → always show history · regime · blended)
  · the live REGISTRY (one card per adopted regime: catalyst, membership, sample health)
  · the EVIDENCE tables — per name, all-history vs regime vs blended on the canonical setups, with the blended
    base and the edge over it. Shows where a regime is real and where it is not (theme ≠ sector).
  · the ADMISSION TEST — a theme only qualifies when the pooled regime read diverges from history by a real
    margin on enough events and enough names. Run on adopted AND proposed regimes.
  · the HEALTH MONITOR — last 60 sessions of the regime vs the regime-to-date vs history → intact / fading.
Writes web/regime_protocol.html + web/data/regime_protocol.json (the Testing Hub reads the JSON).
Runs nightly after build_rc_history / range_close, before testing_hub.py.
"""
import json, sys, os
from pathlib import Path
from datetime import datetime, date, timedelta
import numpy as np
sys.path.insert(0, str(Path(__file__).parent))
from regime_blend import THEMES, ENERGY, MEMORY, SEMIS, RATES, K_BLEND, THIN, blend
WEB = Path(__file__).parent / "web"; RCH = WEB / "data" / "rc_hist"
try:
    from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
except Exception:
    _build_research_nav_html = lambda *a, **k: ""; _aq_chrome_header = lambda *a, **k: ""; _aq_chrome_footer = lambda *a, **k: ""; _fmt_stamp = lambda: datetime.now().strftime("%b %d, %Y")

HZ = 21
MEMBERS = {"energy": ENERGY, "memory": MEMORY, "semis": SEMIS, "rates": RATES}
# admission thresholds — a regime must EARN its place (no manufactured edge)
ADM_MIN_EVENTS = 60        # pooled regime events across the theme
ADM_MIN_LIFT = 8.0         # pooled regime win% − pooled all-history win%, in points
ADM_MIN_BREADTH = 40.0     # % of names (with >= THIN regime events) whose own regime win beats history by >= 10 pts
ADM_MIN_EOD = 5.0          # DRIFT CHECK — pooled regime setup win% minus the pooled regime BASE rate (any day, same names, same direction).
                           # A theme that simply trended since its start date lifts EVERY same-direction trade; that is drift, not a setup edge.
HEALTH_WIN = 60            # sessions in the "recent" health window
RATES_FUT = ["ZT=F", "ZF=F", "ZN=F", "ZB=F"]                         # US 2 / 5 / 10 / 30 (rates_universe.py)
RATES_DE = ["EXHB.DE", "EXHC.DE", "EXHD.DE", "EXX6.DE"]               # Schatz / Bobl / Bund / Buxl ETF proxies (long history)
RATES_EUREX = ["GBS=F", "GBM=F", "GBL=F", "GBX=F"]                    # the Eurex futures themselves (~18 months from IBKR — mostly below the history floor)
ADOPTED_CURVES = [{"theme": "rates_curve", "name": "Rates · curve spreads 2s30s / 2s10s / 5s30s / 10s30s, US + Bund (adopted 2026-09-18)", "start": "2026-03-01", "color": "#0E6B7A",
             "members": [f"{r}_{c}" for r in ("US", "DE") for c in ("2s30s", "2s10s", "5s30s", "10s30s")], "curve": True,
             "label": "Rates curve regime (since Mar 1 2026)", "short": "Mar-26 curves", "catalyst": "Adopted by Brad 2026-09-18 with the rates regime. Each spread is a DURATION-NEUTRAL curve index (rising = steepening; +1.0% = 10 bp of steepening), not a price ratio — a 2y/30y price ratio is just a 30-year direction trade. Long = a DV01-neutral steepener. Close-only series, so the setups are close-based exhaustion reads. Bund curves run on the ETF proxies; any curve using the 2-year German proxy is flagged WEAK (its proxy tracks the Schatz future at only ~0.6) and is shown but kept OUT of the pooled admission test. The four spreads share legs, so pooled events are far from independent."}]      # close-only curve indices: adopted, tested on the close-based setups
PROPOSED = []                          # the bench is empty - rates + rates curves were adopted 2026-09-18

def hist(t):
    fp = RCH / f"{t}.json"
    if not fp.exists(): return None
    try: return json.loads(fp.read_text(encoding="utf-8"))
    except Exception: return None

def events(d, kind):
    """dated favorable-direction 21d forward returns for a canonical setup on one name."""
    c = d["c"]; N = len(c); mr = float(np.median(d["rng"])); out = []
    for i in range(1, N - HZ):
        if kind == "completed":   hit = d["lexc"][i] < 0 and d["clr"][i] >= 90 and d["net"][i] > 0; sg = 1
        elif kind == "hammer":    hit = d["rng"][i] >= mr and d["clr"][i] >= 60 and d["lexc"][i] <= -1.0; sg = 1
        elif kind == "fade_high": hit = d["hexc"][i] > 0 and d["clr"][i] <= 10 and d["net"][i] < 0; sg = -1      # short the completed reversal from the high
        else: hit = False; sg = 1
        if hit and c[i] > 0: out.append((d["dates"][i], (c[i + HZ] / c[i] - 1) * 100 * sg))
    return out
def base_events(d, sg=1):
    c = d["c"]; return [(d["dates"][i], (c[i + HZ] / c[i] - 1) * 100 * sg) for i in range(len(c) - HZ) if c[i] > 0]

def curve_hist(key):
    try: cv = json.loads((WEB / "data" / "rates_curves.json").read_text(encoding="utf-8"))["curves"].get(key)
    except Exception: return None
    return {"dates": cv["d"], "c": cv["c"], "weak": cv.get("weak", False)} if cv else None
def curve_events(d, kind):
    """close-based exhaustion on a curve index: a 21-session extreme close whose 5-session move is in the tail (10th / 90th pct) of its own
    prior 252 sessions — de-clustered (no repeat inside 5 sessions). washout -> long the steepener; blowoff -> short it (flattener)."""
    c = np.array(d["c"], dtype=float); N = len(c); out = []; last = -99
    ch5 = np.full(N, np.nan); ch5[5:] = c[5:] / c[:-5] - 1
    for i in range(258, N - HZ):
        w = ch5[i - 252:i]
        if kind == "washout":  hit = c[i] <= c[i - 20:i + 1].min() and ch5[i] <= np.nanpercentile(w, 10); sg = 1
        elif kind == "blowoff": hit = c[i] >= c[i - 20:i + 1].max() and ch5[i] >= np.nanpercentile(w, 90); sg = -1
        else: hit = False; sg = 1
        if hit and i - last > 5: out.append((d["dates"][i], (c[i + HZ] / c[i] - 1) * 100 * sg)); last = i
    return out
CURVE_SETUPS = [("washout", "Flattening washout — 21-session low close, 5-session move in its worst decile (long the steepener)"),
                ("blowoff", "Steepening blow-off — 21-session high close, 5-session move in its best decile (short — flattener)")]
SETUPS = [("completed", "Completed reversal from the low (long)"), ("hammer", "Hammer (long)"), ("fade_high", "Fade the reversal from the high (short)")]

def run_theme(key, start, members, SETUPS=SETUPS, curve=False):
    rows = []; pooled = {k: [] for k, _ in SETUPS}; pbase = {k: [] for k, _ in SETUPS}
    CH = {"start": start, "curve": bool(curve), "setups": {k: l for k, l in SETUPS}, "names": {}, "pooled": {}, "index": {}}   # pop-out chart data (lazy-loaded by the page)
    for t in sorted(members):
        d = curve_hist(t) if curve else hist(t)
        if not d or len(d.get("c", [])) < 300: continue
        weak = bool(d.get("weak"))
        if curve: _k = [i for i in range(len(d["c"])) if d["dates"][i] >= "2025-01-01" or i % 3 == 0]; CH["index"][t] = [[d["dates"][i] for i in _k], [d["c"][i] for i in _k]]
        for kind, _lbl in SETUPS:
            ev = curve_events(d, kind) if curve else events(d, kind)
            if len(ev) < 15: continue
            CH["names"].setdefault(t, {})[kind] = [[d_ for d_, _ in ev], [round(r_, 1) for _, r_ in ev]]
            b = blend(ev, regime=start); bb = blend(base_events(d, -1 if kind in ("fade_high", "blowoff") else 1), regime=start, lam=b["lam"])   # base on the signal's lambda
            rows.append({"t": t, "setup": kind, "weak": weak, "all": b["all"], "reg": b["reg"], "win": b["win"], "med": b["med"], "lam": b["lam"], "thin": b["thin"],
                         "base": bb["win"], "edge": (round(b["win"] - bb["win"], 1) if b["win"] is not None and bb["win"] is not None else None),
                         "lift": (round(b["reg"]["win"] - b["all"]["win"], 1) if b["reg"]["n"] else None)})
            if not weak:
                pooled[kind] += ev; pbase[kind] += [r_ for d_, r_ in base_events(d, -1 if kind in ("fade_high", "blowoff") else 1) if d_ >= start]
    # theme summary on the long canonical setup (completed) + the pooled reads for every setup
    summ = {}
    for kind, _ in SETUPS:
        ev = pooled[kind]
        if not ev: continue
        b = blend(ev, regime=start)
        rr = [r for r in rows if r["setup"] == kind and r["reg"]["n"] >= THIN and not r.get("weak")]
        breadth = (100.0 * sum(1 for r in rr if (r["lift"] or 0) >= 10) / len(rr)) if rr else 0.0
        worse = sum(1 for r in rr if (r["lift"] or 0) <= -5)
        lift = (b["reg"]["win"] - b["all"]["win"]) if b["reg"]["n"] else 0.0
        # health: last HEALTH_WIN sessions of the regime vs regime-to-date
        cut = (date.today() - timedelta(days=int(HEALTH_WIN * 7 / 5) + 4)).isoformat()
        rec = [r for d_, r in ev if d_ >= cut and d_ >= start]; rtd = [r for d_, r in ev if start <= d_ < cut]
        def wm(v): return (round(100.0 * sum(1 for x in v if x > 0) / len(v), 1), round(float(np.median(v)), 2)) if v else (None, None)
        rw, rm = wm(rec); tw, tm = wm(rtd)
        if len(rec) < 10: status = "thin"
        elif rw is not None and b["all"]["win"] is not None and rw <= b["all"]["win"] + 5: status = "fading"
        elif tw is not None and rw is not None and rw < tw - 12: status = "cooling"
        else: status = "intact"
        drift = (round(100.0 * sum(1 for x in pbase[kind] if x > 0) / len(pbase[kind]), 1) if pbase[kind] else None)
        eod = (round(b["reg"]["win"] - drift, 1) if (drift is not None and b["reg"]["n"]) else None)
        summ[kind] = {"drift": drift, "eod": eod, "pooled_all": b["all"], "pooled_reg": b["reg"], "lift": round(lift, 1), "breadth": round(breadth), "names": len(rr), "worse": worse,
                      "pass": bool(b["reg"]["n"] >= ADM_MIN_EVENTS and lift >= ADM_MIN_LIFT and breadth >= ADM_MIN_BREADTH and (eod or 0) >= ADM_MIN_EOD),
                      "fails": [x for x, bad in (("events", b["reg"]["n"] < ADM_MIN_EVENTS), ("lift", lift < ADM_MIN_LIFT), ("breadth", breadth < ADM_MIN_BREADTH), ("drift", (eod or 0) < ADM_MIN_EOD)) if bad],
                      "health": {"recent_n": len(rec), "recent_win": rw, "recent_med": rm, "rtd_n": len(rtd), "rtd_win": tw, "rtd_med": tm, "status": status}}
    for kind, _ in SETUPS:                                   # pooled -> monthly [month, events, wins] (thousands of events -> ~190 points)
        mo = {}
        for d_, r_ in pooled[kind]:
            z = mo.setdefault(d_[:7], [0, 0]); z[0] += 1; z[1] += (1 if r_ > 0 else 0)
        ks = sorted(mo)
        if ks and kind in summ: CH["pooled"][kind] = {"m": ks, "n": [mo[k][0] for k in ks], "w": [mo[k][1] for k in ks], "all": summ[kind]["pooled_all"]["win"], "reg": summ[kind]["pooled_reg"]["win"], "drift": summ[kind].get("drift")}
    (WEB / "data" / f"regime_charts_{key}.js").write_text(f"window.RGC_{key}=" + json.dumps(CH, separators=(",", ":")) + ";", encoding="utf-8")
    return rows, summ

out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "k": K_BLEND, "thin": THIN, "hz": HZ,
       "adm": {"events": ADM_MIN_EVENTS, "lift": ADM_MIN_LIFT, "breadth": ADM_MIN_BREADTH, "eod": ADM_MIN_EOD}, "themes": [], "proposed": []}
for th in THEMES:
    rows, summ = run_theme(th["theme"], th["start"], MEMBERS[th["theme"]])
    lam = [r["lam"] for r in rows if r["setup"] == "completed"]
    out["themes"].append({**{k: th[k] for k in ("theme", "start", "name", "color", "catalyst", "label", "short")}, "members": len(MEMBERS[th["theme"]]),
                          "tested": len({r["t"] for r in rows}), "lam_lo": (min(lam) if lam else None), "lam_hi": (max(lam) if lam else None), "rows": rows, "summary": summ})
    s = summ.get("completed", {})
    print(f"  {th['theme']:7} tested {len({r['t'] for r in rows}):2d} names · completed-reversal pooled: all {s.get('pooled_all',{}).get('win')}% -> regime {s.get('pooled_reg',{}).get('win')}% (n{s.get('pooled_reg',{}).get('n')}) lift {s.get('lift')} breadth {s.get('breadth')}% · {'PASS' if s.get('pass') else 'FAIL'} · health {s.get('health',{}).get('status')}")
for th in ADOPTED_CURVES:
    rows, summ = run_theme(th["theme"], th["start"], th["members"], SETUPS=CURVE_SETUPS, curve=True)
    out["themes"].append({**{k: th[k] for k in ("theme", "start", "name", "color", "catalyst", "label", "short")}, "curve": True, "members": len(th["members"]),
                          "tested": len({r["t"] for r in rows}), "lam_lo": None, "lam_hi": None, "rows": rows, "summary": summ})
    for kind, s_ in summ.items():
        print(f"  ADOPTED {th['theme']} · {kind:10} all {s_['pooled_all']['win']}% -> regime {s_['pooled_reg']['win']}% (n{s_['pooled_reg']['n']}) lift {s_['lift']} · {'PASS' if s_['pass'] else 'FAIL ' + ','.join(s_['fails'])}")
for pr in PROPOSED:
    rows, summ = run_theme(pr["theme"], pr["start"], pr["members"], SETUPS=(CURVE_SETUPS if pr.get("curve") else SETUPS), curve=bool(pr.get("curve")))
    out["proposed"].append({**{k: pr[k] for k in ("theme", "start", "name", "color", "catalyst")}, "curve": bool(pr.get("curve")), "members": len(pr["members"]), "tested": len({r["t"] for r in rows}), "rows": rows, "summary": summ})
    for kind, s in summ.items():
        print(f"  PROPOSED {pr['theme']} · {kind:10} all {s['pooled_all']['win']}% -> regime {s['pooled_reg']['win']}% (n{s['pooled_reg']['n']}) lift {s['lift']} breadth {s['breadth']}% · {'PASS' if s['pass'] else 'FAIL'}")
(WEB / "data" / "regime_meta.js").write_text("window.RG_META_DATA=" + json.dumps({**{t["theme"]: {"name": t["name"], "color": t["color"]} for t in out["themes"] + out["proposed"]}, "_hz": HZ}) + ";", encoding="utf-8")
(WEB / "data" / "regime_protocol.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")

# ══════════════ the page ══════════════
RG_JS = r"""// regime_popout.js - SHARED regime chart pop-outs (written by regime_protocol.py; included by the Protocol page, the Testing Hub and the idea pages)
var RG_META=null; const UP='#1B7A43', DN='#C0392B', INK='#14212B', MUT='#63727E';
const RG_CSS='#rgM{display:none;position:fixed;inset:0;background:rgba(15,25,32,.55);z-index:99999;align-items:center;justify-content:center;padding:18px;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Arial,sans-serif;color:#14212B;text-align:left}#rgM .card{background:#fff;border-radius:14px;width:min(1180px,100%);max-height:94vh;overflow:auto;padding:16px 20px 14px;box-shadow:0 20px 60px rgba(0,0,0,.35)}#rgM h3{margin:0;font-size:16px;color:#14212B}#rgM .sub{font-size:12px;color:#63727E;margin:3px 0 8px;line-height:1.5}#rgM button{width:auto;display:inline-block;margin-top:0;box-shadow:none}#rgM .x{float:right;font:inherit;font-size:12px;font-weight:700;border:1px solid #DCE4E8;background:#fff;color:#14212B;border-radius:8px;padding:4px 10px;cursor:pointer}#rgM .tabs{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 6px}#rgM .tabs button{font:inherit;font-size:11.5px;font-weight:700;padding:4px 10px;border:1px solid #DCE4E8;background:#fff;color:#63727E;border-radius:8px;cursor:pointer}#rgM .tabs button.on{background:#2C5468;color:#fff;border-color:#2C5468}#rgM .lnk{font-size:11.5px;font-weight:700;color:#2C5468;text-decoration:none;margin-left:8px}.rgbtn{font:inherit;font-size:10.5px;font-weight:800;padding:2px 8px;border:1px solid #2C5468;background:#fff;color:#2C5468;border-radius:8px;cursor:pointer;margin-left:6px;white-space:nowrap}.rgbtn:hover{background:#2C5468;color:#fff}#rgM .x.pdf{background:#1B7A6E;color:#fff;border-color:#1B7A6E;margin-right:6px}#rgM .x.pdf:disabled{opacity:.6;cursor:wait}#rgM .x:focus-visible{outline:2px solid #E8A838;outline-offset:2px}';
(function(){const st=document.createElement('style');st.textContent=RG_CSS;document.head.appendChild(st);})();
function rgScript(src){return new Promise((ok,no)=>{const e=document.createElement('script');e.src=src;e.onload=ok;e.onerror=()=>no(new Error('missing '+src));document.head.appendChild(e);});}
async function rgInit(){
  if(!document.getElementById('rgM')){
    const m=document.createElement('div');m.id='rgM';m.onclick=e=>{if(e.target===m)rgClose()};
    m.innerHTML='<div class="card"><button class="x" onclick="rgClose()">Close &#10005;</button><button class="x pdf" id="rgPdfB" onclick="rgPdf()">&#11015; Download PDF</button><h3 id="rgT"></h3><div class="sub" id="rgS"></div><div class="tabs" id="rgTabs"></div><div id="rgP" style="height:520px"></div></div>';document.body.appendChild(m);}
  if(typeof Plotly==='undefined') await rgScript('https://cdn.plot.ly/plotly-2.27.0.min.js');
  if(!RG_META){await rgScript('data/regime_meta.js?v='+Date.now());RG_META=window.RG_META_DATA;}
}
// an IDEA chip: open that name's own chart on the setup that matches the idea's direction; a ratio / unknown name falls back to the theme's pooled chart
async function rgOpenIdea(theme,sym,dir){
  await rgInit(); let D; try{D=await rgLoad(theme)}catch(e){return rgOpen(theme,null,null)}
  const S=String(sym||'').toUpperCase().trim(), legs=S.split(/\s+VS\s+|\/|\s-\s/).map(x=>x.trim()).filter(Boolean);
  const cand=[S,S+'=F'].concat(legs).concat(legs.map(x=>x+'=F')), name=cand.find(c=>D.names[c]);
  const kinds=Object.keys(D.setups), want=(String(dir||'').toLowerCase().indexOf('short')>=0)?kinds[kinds.length-1]:kinds[0];
  if(!name) return rgOpen(theme,want,null);
  return rgOpen(theme,D.names[name][want]?want:Object.keys(D.names[name])[0],name);
}

function rgLoad(key){return new Promise((ok,no)=>{if(window['RGC_'+key])return ok(window['RGC_'+key]);const s=document.createElement('script');s.src='data/regime_charts_'+key+'.js?v='+Date.now();s.onload=()=>ok(window['RGC_'+key]);s.onerror=()=>no(new Error('chart data missing'));document.head.appendChild(s);});}
function rgShow(t,sub){document.getElementById('rgT').textContent=t;document.getElementById('rgS').innerHTML=sub;document.getElementById('rgM').style.display='flex';}
function rgClose(){document.getElementById('rgM').style.display='none';try{Plotly.purge('rgP')}catch(e){}}
document.addEventListener('keydown',e=>{if(e.key==='Escape')rgClose()});
function rgTabs(items,cur,fn){const el=document.getElementById('rgTabs');el.innerHTML='';items.forEach(([k,l])=>{const b=document.createElement('button');b.textContent=l;if(k===cur)b.className='on';b.onclick=()=>fn(k);el.appendChild(b);});}
const LAY=(o)=>Object.assign({margin:{l:56,r:56,t:12,b:40},paper_bgcolor:'#fff',plot_bgcolor:'#fff',font:{family:'-apple-system,Segoe UI,Roboto,Arial',size:12,color:INK},hovermode:'closest',legend:{orientation:'h',y:1.08,x:0},xaxis:{gridcolor:'#EEF2F4'},yaxis:{gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#C9D3D9'}},o);
function band(start,col){return [{type:'rect',xref:'x',yref:'paper',x0:start,x1:new Date().toISOString().slice(0,10),y0:0,y1:1,fillcolor:col,opacity:.09,line:{width:0}},{type:'line',xref:'x',yref:'paper',x0:start,x1:start,y0:0,y1:1,line:{color:col,width:1.5,dash:'dot'}}];}
async function rgOpen(theme,kind,name){
  await rgInit(); const M=RG_META[theme]||{name:theme,color:'#2C5468'}; let D; try{D=await rgLoad(theme)}catch(e){rgShow(M.name,'Chart data is not built yet — it is written by the nightly run.');return}
  const kinds=Object.entries(D.setups);
  if(!kind||!D.setups[kind])kind=kinds[0][0];
  if(name&&D.curve){return rgCurve(theme,name,D,M)}
  rgTabs(kinds,kind,k=>rgOpen(theme,k,name));
  if(!name){const P=D.pooled[kind]; if(!P){rgShow(M.name,'No pooled events for this setup.');Plotly.purge('rgP');return}
    const win=P.m.map((_,i)=>100*P.w[i]/P.n[i]), t12=P.m.map((_,i)=>{let n=0,w=0;for(let j=Math.max(0,i-11);j<=i;j++){n+=P.n[j];w+=P.w[j]}return n>=8?100*w/n:null});
    const x=P.m.map(m=>m+'-15');
    rgShow(M.name+' — '+D.setups[kind],'Every event across the theme, by month. <b>Bubble</b> = that month\'s win rate (size = number of events) · <b>line</b> = trailing-12-month win rate · dashed = all-history '+P.all+'% · shaded = the regime (since '+D.start+'): <b>'+P.reg+'%</b>'+(P.drift!=null?' vs a regime base rate of '+P.drift+'%':'')+'. A win = the '+RG_META._hz+'-session forward return in the trade\'s direction.');
    Plotly.newPlot('rgP',[{x:x,y:win,mode:'markers',name:'monthly win %',marker:{size:P.n.map(n=>Math.min(26,5+2.2*Math.sqrt(n))),color:win.map(v=>v>=50?UP:DN),opacity:.45,line:{width:0}},customdata:P.n,hovertemplate:'%{x|%b %Y}<br>%{y:.0f}% of %{customdata} events<extra></extra>'},
      {x:x,y:t12,mode:'lines',name:'trailing 12-month win %',line:{color:INK,width:2.4},connectgaps:false,hovertemplate:'%{x|%b %Y}<br>T12M %{y:.0f}%<extra></extra>'}],
      LAY({yaxis:{title:'win %',range:[0,100],gridcolor:'#EEF2F4'},shapes:band(D.start,M.color).concat([{type:'line',xref:'paper',x0:0,x1:1,y0:P.all,y1:P.all,line:{color:MUT,width:1.2,dash:'dash'}},{type:'line',xref:'paper',x0:0,x1:1,y0:50,y1:50,line:{color:'#C9D3D9',width:1}}])}),{displaylogo:false,responsive:true});return}
  const E=(D.names[name]||{})[kind]; if(!E){rgShow(name,'Not enough analogs of this setup on '+name+'.');Plotly.purge('rgP');return}
  const d=E[0],r=E[1],N=20, roll=d.map((_,i)=>{if(i<N-1)return null;let w=0;for(let j=i-N+1;j<=i;j++)w+=r[j]>0?1:0;return 100*w/N});
  const inR=d.map((x,i)=>x>=D.start?i:-1).filter(i=>i>=0), wr=a=>a.length?Math.round(100*a.filter(i=>r[i]>0).length/a.length):null, all=d.map((_,i)=>i);
  rgShow(name+' — '+D.setups[kind],'Each dot is one signal: its '+RG_META._hz+'-session forward return in the trade\'s direction (green = worked). <b>Line</b> = win rate over the last '+N+' signals (right axis). All history <b>'+wr(all)+'%</b> (n'+d.length+') · in the regime since '+D.start+' <b>'+(inR.length?wr(inR)+'% (n'+inR.length+')':'no events yet')+'</b>.');
  Plotly.newPlot('rgP',[{x:d,y:r,mode:'markers',name:'forward return %',marker:{size:7,color:r.map(v=>v>0?UP:DN),opacity:.7},hovertemplate:'%{x}<br>%{y:+.1f}%<extra></extra>'},
    {x:d,y:roll,mode:'lines',name:'win % — last '+N+' signals',yaxis:'y2',line:{color:INK,width:2.2},hovertemplate:'%{x}<br>%{y:.0f}%<extra></extra>'}],
    LAY({yaxis:{title:'forward return %',gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'},yaxis2:{title:'rolling win %',overlaying:'y',side:'right',range:[0,100],showgrid:false},shapes:band(D.start,M.color)}),{displaylogo:false,responsive:true});
}
function rgCurve(theme,name,D,M){
  document.getElementById('rgTabs').innerHTML=''; const I=D.index[name], ev=D.names[name]||{};
  rgShow(name.replace('_',' ')+' — duration-neutral curve index','Rising = <b>steepening</b> (+1.0 = 10 bp). &#9650; = flattening washout (long the steepener) · &#9660; = steepening blow-off (short it) — green if the next '+RG_META._hz+' sessions went the trade\'s way. Shaded = the regime since '+D.start+'. DE curves run on the ETF proxies.');
  const lvl=(dd)=>{const j=I[0].findIndex(x=>x>=dd);return j<0?null:I[1][j]};
  const tr=[{x:I[0],y:I[1],mode:'lines',name:'curve index',line:{color:INK,width:1.6},hovertemplate:'%{x}<br>%{y:.1f}<extra></extra>'}];
  [['washout','triangle-up'],['blowoff','triangle-down']].forEach(([k,sym])=>{const e=ev[k];if(!e)return;tr.push({x:e[0],y:e[0].map(lvl),mode:'markers',name:D.setups[k].split(' — ')[0],marker:{symbol:sym,size:10,color:e[1].map(v=>v>0?UP:DN),line:{color:'#fff',width:1}},customdata:e[1],hovertemplate:'%{x}<br>forward %{customdata:+.1f}<extra></extra>'});});
  Plotly.newPlot('rgP',tr,LAY({yaxis:{title:'index (100 = 2011)',gridcolor:'#EEF2F4'},shapes:band(D.start,M.color)}),{displaylogo:false,responsive:true});
}
// ---- ANALOG charts. which: 'path' | 'corr' | 'leg:<key>' ; el = target div (default the modal) ----
const AN_BR='#8A5A00', AN_BL='#1F5F8B', AN_PH=['#C0392B','#B4711E','#1B7A43'];
function anPhaseShapes(A){return A.phase_days.map((p,i)=>({type:'rect',xref:'x',yref:'paper',x0:p[1],x1:Math.min(p[2],609),y0:0,y1:1,fillcolor:AN_PH[i],opacity:.05,line:{width:0}})).concat([{type:'line',xref:'x',yref:'paper',x0:A.peak_day,x1:A.peak_day,y0:0,y1:1,line:{color:AN_BR,width:1.2,dash:'dot'}}]);}
function anPhaseNotes(A){return A.phase_days.map((p,i)=>({xref:'x',yref:'paper',x:(p[1]+Math.min(p[2],609))/2,y:1.0,yanchor:'bottom',text:'1990 '+p[0].toLowerCase(),showarrow:false,font:{size:10,color:AN_PH[i]}}));}
function anPath(A,el,keys){
  const T=A.then,Nw=A.now,xs=a=>a.map((_,i)=>i), NM={cl:'crude (day 0 = 100)',y10:'10y, bp chg',y2:'2y, bp chg',s2_10:'2s10s, bp chg',s2_30:'2s30s, bp chg',s5_30:'5s30s, bp chg',s10_30:'10s30s, bp chg'};
  const n=keys.length, tr=[], lay={xaxis:{title:'sessions since day 0',gridcolor:'#EEF2F4',anchor:(n>1?'y'+n:'y')},shapes:anPhaseShapes(A),annotations:anPhaseNotes(A),hovermode:'x',margin:{l:60,r:30,t:52,b:44},legend:{orientation:'h',y:1.13,x:0}};
  keys.forEach((k,r)=>{const ax=r?'y'+(r+1):'y', gap=.05, h=(1-gap*(n-1))/n, top=1-r*(h+gap);
    lay['yaxis'+(r?r+1:'')]={title:NM[k],domain:[Math.max(0,top-h),top],gridcolor:'#EEF2F4',zeroline:k!=='cl',zerolinecolor:'#9AA8B1'};
    tr.push({x:xs(T[k]),y:T[k],mode:'lines',name:'1990–92',legendgroup:'t',showlegend:!r,line:{color:AN_BR,width:1.6},yaxis:ax,customdata:T.dates,hovertemplate:'day %{x} · %{customdata}<br>%{y}<extra>1990</extra>'});
    tr.push({x:xs(Nw[k]),y:Nw[k],mode:'lines',name:'now',legendgroup:'n',showlegend:!r,line:{color:AN_BL,width:2.8},yaxis:ax,customdata:Nw.dates,hovertemplate:'day %{x} · %{customdata}<br>%{y}<extra>now</extra>'});});
  Plotly.newPlot(el,tr,LAY(lay),{displaylogo:false,responsive:true});
}
function anFit(x,y){const n=x.length;if(n<3)return null;const mx=x.reduce((a,b)=>a+b,0)/n,my=y.reduce((a,b)=>a+b,0)/n;let sxy=0,sxx=0,syy=0;for(let i=0;i<n;i++){sxy+=(x[i]-mx)*(y[i]-my);sxx+=(x[i]-mx)**2;syy+=(y[i]-my)**2}const b=sxy/sxx;return {b:b,a:my-b*mx,r:sxy/Math.sqrt(sxx*syy),lo:Math.min(...x),hi:Math.max(...x)};}
function anLeg(A,el,k){
  const lbl=(A.legs.find(z=>z[0]===k)||[k,k])[1], T=A.then,Nw=A.now,xs=a=>a.map((_,i)=>i), tr=[];
  tr.push({x:xs(T.roll[k]),y:T.roll[k],mode:'lines',name:'1990–92',line:{color:AN_BR,width:1.6},xaxis:'x',yaxis:'y',hovertemplate:'day %{x}<br>%{y:+.2f}<extra>1990</extra>'});
  tr.push({x:xs(Nw.roll[k]),y:Nw.roll[k],mode:'lines',name:'now',line:{color:AN_BL,width:2.8},xaxis:'x',yaxis:'y',hovertemplate:'day %{x}<br>%{y:+.2f}<extra>now</extra>'});
  const sets=[['shock','1990 shock',AN_PH[0],'circle-open'],['unwind','1990 unwind',AN_PH[1],'circle-open'],['now','now',AN_BL,'circle']], notes=[];
  sets.forEach(([key,nm,col,sym])=>{const W=A.wk[key];if(!W)return;const f=anFit(W.cl,W[k]);
    tr.push({x:W.cl,y:W[k],mode:'markers',name:nm+(f?' (r '+(f.r>=0?'+':'')+f.r.toFixed(2)+')':''),marker:{color:col,size:key==='now'?9:8,symbol:sym,line:{width:1.6,color:col}},xaxis:'x2',yaxis:'y2',customdata:W.d,hovertemplate:'week to %{customdata}<br>crude %{x:+.1f}% · '+lbl+' %{y:+.0f} bp<extra>'+nm+'</extra>'});
    if(f)tr.push({x:[f.lo,f.hi],y:[f.a+f.b*f.lo,f.a+f.b*f.hi],mode:'lines',showlegend:false,line:{color:col,width:key==='now'?2.4:1.4,dash:key==='now'?'solid':'dash'},xaxis:'x2',yaxis:'y2',hoverinfo:'skip'});});
  Plotly.newPlot(el,tr,LAY({grid:{rows:1,columns:2,pattern:'independent'},margin:{l:60,r:30,t:26,b:44},
    xaxis:{title:'sessions since day 0',domain:[0,.47],gridcolor:'#EEF2F4'},yaxis:{title:'63-session corr · crude ~ '+lbl,range:[-1,1],gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'},
    xaxis2:{title:'weekly crude return, %',domain:[.56,1],gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'},yaxis2:{title:'weekly change in '+lbl+', bp',anchor:'x2',gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'},
    shapes:anPhaseShapes(A).map(z=>Object.assign(z,{xref:'x'})),legend:{orientation:'h',y:1.1,x:0}}),{displaylogo:false,responsive:true});
}
function anCorr(A,el){
  const T=A.then,Nw=A.now,xs=a=>a.map((_,i)=>i);
  const L=(S,k,nm,col,dash,w)=>({x:xs(S[k]),y:S[k],mode:'lines',name:nm,line:{color:col,width:w,dash:dash},connectgaps:false,hovertemplate:'day %{x}<br>%{y:+.2f}<extra>'+nm+'</extra>'});
  Plotly.newPlot(el,[L(T,'c10','1990 · CL~10y',AN_BR,'solid',1.6),L(T,'c2_10','1990 · CL~2s10s',AN_BR,'dash',1.6),L(Nw,'c10','now · CL~10y',AN_BL,'solid',2.8),L(Nw,'c2_10','now · CL~2s10s',AN_BL,'dash',2.8)],
    LAY({xaxis:{title:'sessions since day 0',gridcolor:'#EEF2F4'},yaxis:{title:'63-session correlation',range:[-1,1],gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'},hovermode:'x',shapes:anPhaseShapes(A),annotations:anPhaseNotes(A),margin:{l:60,r:30,t:52,b:44},legend:{orientation:'h',y:1.13,x:0}}),{displaylogo:false,responsive:true});
}
async function rgAnalog(which){
  await rgInit(); let A; try{A=await rgLoad('analog')}catch(e){rgShow('Gulf War analog','Chart data is not built yet.');return}
  which=which||'path';
  rgTabs([['path','Path: crude · 10y · 2s10s'],['path2','Path: 2y · 2s30s · 10s30s'],['corr','Rolling correlation']].concat(A.legs.map(z=>['leg:'+z[0],'CL ~ '+z[1]])),which,rgAnalog);
  const day0='Both windows aligned at <b>day 0</b> — the invasion ('+A.then.d0+') and the regime start ('+A.now.d0+'). Brown = 1990–92 · blue = now. Shaded bands = the three 1990 phases; dotted = the 1990 crude peak (day '+A.peak_day+').';
  if(which==='path'){rgShow('Today overlaid on the 1990–92 path',day0+' The great steepener only began <i>after</i> the peak.');anPath(A,'rgP',['cl','y10','s2_10']);}
  else if(which==='path2'){rgShow('Today overlaid on 1990–92 — the front end and the long-end curves',day0+' In 1990 the 2-year led everything lower once the Fed moved.');anPath(A,'rgP',['y2','s2_30','s10_30']);}
  else if(which==='corr'){rgShow('Rolling 63-session correlation of crude with the 10-year and with 2s10s',day0+' Solid = crude ~ 10-year · dashed = crude ~ 2s10s. Watch whether the dashed blue line keeps climbing toward the 1990 pattern.');anCorr(A,'rgP');}
  else{const k=which.slice(4), lbl=(A.legs.find(z=>z[0]===k)||[k,k])[1];
    rgShow('Crude vs '+lbl+' — now against 1990','<b>Left:</b> rolling 63-session correlation of crude with '+lbl+', aligned at day 0. <b>Right:</b> every week as a dot — crude\'s weekly return against the weekly change in '+lbl+' — with the fitted line and r for the 1990 shock, the 1990 unwind, and now. Same slope and same sign = the leg matches.');anLeg(A,'rgP',k);}
}

// ---- PDF of the open pop-out: EVERY tab on its own page (jsPDF lazy-loaded from cdnjs) - Brad 2026-10-05 ----
async function rgPdfLib(){if(!(window.jspdf&&window.jspdf.jsPDF))await rgScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js');return window.jspdf.jsPDF;}
function rgWaitPlot(prev){return new Promise(ok=>{const t0=Date.now();(function chk(){const g=document.getElementById('rgP');if(g&&g.data&&g.data!==prev&&g.querySelector('.main-svg'))return setTimeout(ok,250);if(Date.now()-t0>4000)return ok();setTimeout(chk,120);})();});}
async function rgSnap(){const g=document.getElementById('rgP');return {t:document.getElementById('rgT').innerText,s:document.getElementById('rgS').innerText,
  img:(g&&g.data)?await Plotly.toImage(g,{format:'jpeg',width:1400,height:640,scale:2}):null};}
async function rgPdf(){
  const btn=document.getElementById('rgPdfB'),lbl=btn.innerHTML;btn.disabled=true;btn.textContent='Building PDF...';
  try{
    const JsPDF=await rgPdfLib(),tabs=[...document.querySelectorAll('#rgTabs button')],cur=tabs.findIndex(b=>b.classList.contains('on'));
    const pages=[];
    if(tabs.length>1){for(const b of tabs){const prev=(document.getElementById('rgP')||{}).data;b.click();await rgWaitPlot(prev);const sn=await rgSnap();sn.tab=b.textContent;pages.push(sn);}
      if(cur>=0){const prev=(document.getElementById('rgP')||{}).data;tabs[cur].click();await rgWaitPlot(prev);}}
    else pages.push(await rgSnap());
    const doc=new JsPDF({orientation:'landscape',unit:'pt',format:'letter'}),W=doc.internal.pageSize.getWidth(),H=doc.internal.pageSize.getHeight(),M=34;
    const ink=[20,33,43],mut=[99,114,126];
    pages.forEach((p,i)=>{if(i)doc.addPage();
      doc.setFillColor(27,122,110);doc.rect(0,0,W,42,'F');doc.setFillColor(212,88,10);doc.rect(0,42,W,3,'F');
      doc.setTextColor(255,255,255);doc.setFont('helvetica','bold');doc.setFontSize(15);doc.text('ALPHA QUERY',M,27);
      doc.setFont('helvetica','normal');doc.setFontSize(9.5);doc.text('Regime Protocol'+(p.tab?'  |  '+p.tab:''),W-M,27,{align:'right'});
      let y=66;doc.setTextColor(...ink);doc.setFont('helvetica','bold');doc.setFontSize(14);const tl=doc.splitTextToSize(p.t||'',W-2*M);doc.text(tl,M,y);y+=tl.length*16;
      doc.setFont('helvetica','normal');doc.setFontSize(9);doc.setTextColor(...mut);const sl=doc.splitTextToSize((p.s||'').replace(/\u00b7/g,'|'),W-2*M);doc.text(sl.slice(0,6),M,y);y+=Math.min(sl.length,6)*11+6;
      if(p.img){let iw=W-2*M,ih=iw*640/1400;const room=H-36-y;if(ih>room){ih=room;iw=ih*1400/640;}doc.addImage(p.img,'JPEG',M+(W-2*M-iw)/2,y,iw,ih);}
      else{doc.setTextColor(...mut);doc.text('(no chart on this tab)',M,y+20);}});
    const n=doc.getNumberOfPages();for(let i=1;i<=n;i++){doc.setPage(i);doc.setFontSize(7.5);doc.setTextColor(...mut);
      doc.text('Alpha Query  |  Educational research, not investment advice. Historical, hypothetical results; past outcomes do not predict future results.  |  generated '+new Date().toLocaleString(),M,H-14);
      doc.text('page '+i+' of '+n,W-M,H-14,{align:'right'});}
    const nm=(pages[0].t||'regime').replace(/[^A-Za-z0-9]+/g,'-').replace(/^-|-$/g,'').slice(0,60);
    window.__rgLastPdf={pages:n,kb:Math.round(doc.output('arraybuffer').byteLength/1024),name:'Regime_'+nm+'.pdf'};
    doc.save('Regime_'+nm+'.pdf');
  }catch(e){alert('PDF could not be built: '+e.message);}finally{btn.disabled=false;btn.innerHTML=lbl;}
}
// inline (always-visible) analog chart on the Protocol page
async function rgAnalogInline(id,which){const el=document.getElementById(id);if(!el)return;try{if(typeof Plotly==='undefined')await rgScript('https://cdn.plot.ly/plotly-2.27.0.min.js');const A=await rgLoad('analog');
  document.querySelectorAll('[data-an]').forEach(b=>b.classList.toggle('on',b.getAttribute('data-an')===which));
  if(which==='corr')anCorr(A,id);else if(which.indexOf('leg:')===0)anLeg(A,id,which.slice(4));else anPath(A,id,which==='path2'?['y2','s2_30','s10_30']:['cl','y10','s2_10']);}catch(e){el.innerHTML='<div style="padding:20px;color:#63727E;font-size:12px">Chart data is written by the nightly run.</div>';}}
"""
(WEB / "regime_popout.js").write_text(RG_JS, encoding="utf-8")
POPOUT = '<script src="regime_popout.js?v=' + datetime.now().strftime("%Y%m%d%H%M") + '"></script>' + "<script>window.addEventListener('load',()=>rgAnalogInline('anChart','path'));</script>"

def pct(v, plus=False): return "—" if v is None else (f"{v:+.0f}%" if plus else f"{v:.0f}%")
def med(v): return "—" if v is None else f"{v:+.1f}%"
STAT = {"intact": ("#1B7A43", "regime intact"), "cooling": ("#B4711E", "cooling"), "fading": ("#C0392B", "FADING"), "thin": ("#63727E", "thin recent sample")}
def health_chip(h):
    c, l = STAT.get(h["status"], ("#63727E", h["status"])); return f'<span class="chip" style="background:{c}1A;color:{c}">{l}</span>'
def evid_table(rows, kind, theme=""):
    rr = sorted([r for r in rows if r["setup"] == kind], key=lambda r: -(r["lift"] if r["lift"] is not None else -99))
    if not rr: return '<div class="dim" style="padding:8px">No name has enough analogs of this setup.</div>'
    body = ""
    for r in rr:
        lf = r["lift"]; lc = "up" if (lf or 0) >= 10 else ("dn" if (lf or 0) <= -5 else "")
        body += (f'<tr class="clk" onclick="rgOpen(\'{theme}\',\'{kind}\',\'{r["t"]}\')" title="Open the chart"><td class="l"><b>{r["t"]}</b> <span class="ico">&#8599;</span></td><td>{pct(r["all"]["win"])} · {med(r["all"]["med"])} <span class=dim>n{r["all"]["n"]}</span></td>'
                 f'<td class="{lc}">{pct(r["reg"]["win"])} · {med(r["reg"]["med"])} <span class=dim>n{r["reg"]["n"]}</span>{" <span class=thin>thin</span>" if r["thin"] else ""}{" <span class=thin>weak proxy</span>" if r.get("weak") else ""}</td>'
                 f'<td class="{lc}">{("+" if (lf or 0)>=0 else "")+str(lf)+" pts" if lf is not None else "—"}</td>'
                 f'<td><b>{pct(r["win"])} · {med(r["med"])}</b> <span class=dim>λ {r["lam"]:.2f}</span></td><td>{pct(r["base"])}</td>'
                 f'<td class="{"up" if (r["edge"] or 0)>=5 else ("dn" if (r["edge"] or 0)<0 else "")}"><b>{("+" if (r["edge"] or 0)>=0 else "")+str(r["edge"]) if r["edge"] is not None else "—"}</b></td></tr>')
    return (f'<div class="tw"><table class="ev"><thead><tr><th class="l">Name</th><th>All history</th><th>In the regime</th><th>Regime lift</th><th>BLENDED (default)</th><th>Blended base</th><th>Edge over base</th></tr></thead><tbody>{body}</tbody></table></div>')

# ══════════════ REGIME 2 — the analog regime (analog_regime.py → analog_regime.json) ══════════════
# ══════════════ REGIME SHIFT WATCH — semis & memory: buy the spike vs buy the dip (semi_top5.py → regime_shift.json) ══════════════
def shift_block():
    try: S = json.loads((WEB / "data" / "regime_shift.json").read_text(encoding="utf-8"))
    except Exception: return ""
    c = S.get("current") or {}; fl = S.get("last_flip"); st = S.get("last_style")
    NM = {"spike": "BUY THE SPIKE (momentum)", "dip": "BUY THE DIP (mean reversion)", "mixed": "MIXED — neither style leads", "thin": "THIN — too few recent events"}
    COL = {"spike": "#1B7A43", "dip": "#2D6A9F", "mixed": "#B4711E", "thin": "#63727E"}
    v = c.get("v", "thin")
    step = ("" if S.get("bucket_in_step") is None else
            ('<span class="chip" style="background:#1B7A431A;color:#1B7A43">Testing bucket entry in step (enters at the signal)</span>' if S["bucket_in_step"]
             else '<span class="chip" style="background:#C0392B1A;color:#C0392B">OUT OF STEP — the Testing bucket enters at the signal but the dip entry is winning</span>'))
    flip_txt = (f'Last flip <b>{fl["t"]}</b>: {NM[fl["from"]].split(" (")[0].lower()} &rarr; <b>{NM[fl["to"]].split(" (")[0].lower()}</b>.' if fl else "No flip between the two styles in the monitored history.")
    de = c.get("de"); dm = c.get("dm")
    return f"""<div class="sec" id="shiftwatch"><h2>Regime shift watch · semis &amp; memory — buy the spike or buy the dip?</h2><div class="d">After a stock prints one of its <b>5 biggest up-days of the past year</b> (see <a href="semi_top5.html">Top-5 Days</a>), two entries compete. <b>Spike</b>: buy the signal close, hold 10 sessions. <b>Dip</b>: wait 5 sessions and buy only if it has pulled back below the signal close, hold to day 21. Each is scored against the same stocks' any-day base over the same holding length, on a rolling {S["window_days"]}-day window, counting only trades whose outcome was <b>known</b> by that date. A style "leads" when it beats the other by &ge; {S["gap"]:.0f} points. Display-only: it flags, it does not change sizing or the bucket.</div></div>
<div class="theme" style="border-top:3px solid {COL[v]}">
  <div class="thd"><h3 style="color:{COL[v]}">Now: {NM[v]}</h3><span class="chip grey">as of {c.get("t", "")}</span>{step}</div>
  <div class="ctot2"><div><b>{c.get("se", 0):+.1f} pts</b><span>spike edge · {c.get("ns", 0)} trades · median {c.get("sm", 0):+.2f}% vs a {c.get("b10", 0):.0f}% base</span></div>
    <div><b>{(f"{de:+.1f} pts") if de is not None else "&mdash;"}</b><span>dip edge · {c.get("nd", 0)} trades · median {(f"{dm:+.2f}%") if dm is not None else "&mdash;"} vs a {c.get("b16", 0):.0f}% base</span></div>
    <div><b>{NM.get(st, "&mdash;").split(" (")[0].title() if st else "&mdash;"}</b><span>last decisive style · {flip_txt}</span></div></div>
  <div id="shiftChart" style="height:340px"></div>
  <p class="cat">Green line above blue = momentum is paying (enter on the spike). Blue above green = pullbacks are being bought (wait for the dip). The flip is the signal to change the entry style of top-5-day trades; either line near zero means the setup is only matching drift.</p>
</div>
<script>(function(){{var S={json.dumps({"x": [p["t"] for p in S["series"]], "se": [p["se"] for p in S["series"]], "de": [p["de"] for p in S["series"]]})};
function draw(){{if(typeof Plotly==='undefined'){{return setTimeout(draw,300)}}
Plotly.newPlot('shiftChart',[{{x:S.x,y:S.se,mode:'lines',name:'buy the spike (day 0, hold 10)',line:{{color:'#1B7A43',width:2.6}}}},{{x:S.x,y:S.de,mode:'lines',name:'buy the dip (day-5 pullback, hold to day 21)',line:{{color:'#2D6A9F',width:2.6}}}}],
{{margin:{{l:52,r:20,t:10,b:36}},paper_bgcolor:'#fff',plot_bgcolor:'#fff',font:{{size:12,color:'#14212B'}},legend:{{orientation:'h',y:1.14}},hovermode:'x',
 yaxis:{{title:'edge over base (pts)',gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'}},xaxis:{{gridcolor:'#EEF2F4'}},
 shapes:[{{type:'rect',xref:'paper',yref:'y',x0:0,x1:1,y0:-{S["gap"]},y1:{S["gap"]},fillcolor:'#B4711E',opacity:.05,line:{{width:0}}}}]}},{{displaylogo:false,responsive:true}});}}
window.addEventListener('load',function(){{if(typeof Plotly==='undefined'){{var e=document.createElement('script');e.src='https://cdn.plot.ly/plotly-2.27.0.min.js';e.onload=draw;document.head.appendChild(e);}}else draw();}});}})();</script>"""

def analog_block():
    try: A = json.loads((WEB / "data" / "analog_regime.json").read_text(encoding="utf-8"))
    except Exception: return ""
    SIGL = A["sig"]; now = A["now"]; rec = A.get("recent") or now; v = A["verdict"]
    def cc(x): return "—" if x is None else f"{x:+.2f}"
    def cls(x): return "up" if (x or 0) >= 0.3 else ("dn" if (x or 0) <= -0.3 else "")
    head = "".join(f'<th class="clk" onclick="rgAnalog(&#39;leg:{k}&#39;)" title="Open the chart">CL ~ {l} <span class="ico">&#8599;</span></th>' for k, l in SIGL)
    def row(lbl, d, sub="", bold=False):
        return (f'<tr><td class="l">{"<b>" if bold else ""}{lbl}{"</b>" if bold else ""}{f" <span class=dim>{sub}</span>" if sub else ""}</td>'
                + "".join(f'<td class="{cls(d["weekly"][k])}">{cc(d["weekly"][k])} <span class=dim>{cc(d["daily"][k])}</span></td>' for k, _ in SIGL) + "</tr>")
    rows = "".join(row(f'{ph["key"]}. {ph["name"]}', ph, f'{ph["from"][:7]} → {ph["to"][:7]} · n{ph["n"]}') for ph in A["phases"])
    rows += row("NOW — war regime to date", now, f'since {A["now_start"]} · n{now["n"]}', True) + row("NOW — last 63 sessions", rec, f'n{rec["n"]}', True)
    rows += row("All history 1986–2026", A["base"], f'n{A["base"]["n"]}') + row("Pre-Gulf 1988 – Jul 1990", A["pre"], f'n{A["pre"]["n"]}')
    a = A["phases"][0]
    legs = "".join(f'<tr class="clk" onclick="rgAnalog(&#39;leg:{k}&#39;)" title="Open the chart"><td class="l">CL ~ {l} <span class="ico">&#8599;</span></td><td>{cc(a["legs"][k]["then"])}</td><td>{cc(a["legs"][k]["now"])}</td><td>{cc(rec["weekly"][k])}</td>'
                   f'<td><span class="chip" style="background:{"#1B7A431A" if a["legs"][k]["match"] else "#C0392B1A"};color:{"#1B7A43" if a["legs"][k]["match"] else "#C0392B"}">{"MATCH" if a["legs"][k]["match"] else ("no signal" if a["legs"][k]["match"] is None else "DOES NOT MATCH")}</span></td></tr>' for k, l in SIGL)
    path = "".join(f'<tr><td class="l">{ph["key"]}. {ph["name"]}</td><td>{ph["path"]["cl"][0]} → {ph["path"]["cl"][1]} <span class=dim>max {ph["path"]["cl"][2]}</span></td><td>{ph["path"]["y10"][0]:.2f} → {ph["path"]["y10"][1]:.2f}</td>'
                   f'<td>{ph["path"]["y2"][0]:.2f} → {ph["path"]["y2"][1]:.2f}</td><td>{ph["path"]["s2_10"][0]:+d} → {ph["path"]["s2_10"][1]:+d} bp</td><td>{ph["path"]["s2_30"][0]:+d} → {ph["path"]["s2_30"][1]:+d} bp</td></tr>' for ph in A["phases"])
    path += (f'<tr><td class="l"><b>NOW since {A["now_start"]}</b></td><td><b>{now["path"]["cl"][0]} → {now["path"]["cl"][1]}</b> <span class=dim>max {now["path"]["cl"][2]}</span></td><td><b>{now["path"]["y10"][0]:.2f} → {now["path"]["y10"][1]:.2f}</b></td>'
             f'<td><b>{now["path"]["y2"][0]:.2f} → {now["path"]["y2"][1]:.2f}</b></td><td><b>{now["path"]["s2_10"][0]:+d} → {now["path"]["s2_10"][1]:+d} bp</b></td><td><b>{now["path"]["s2_30"][0]:+d} → {now["path"]["s2_30"][1]:+d} bp</b></td></tr>')
    aft = "".join(f'<tr><td class="l">{r["h"]}</td><td class="dn">{r["cl"]:+d}%</td><td>{r["y10"]:+d} bp</td><td>{r["y2"]:+d} bp</td><td class="{"up" if r["s2_10"]>0 else ""}">{r["s2_10"]:+d} bp</td><td class="{"up" if r["s2_30"]>0 else ""}">{r["s2_30"]:+d} bp</td></tr>' for r in A["after"])
    drift = rec["weekly"]["s2_10"] - now["weekly"]["s2_10"]
    return f"""<div class="sec" id="regime2"><h2>Regime 2 · the analog regime — Gulf War oil shock, 1990–1992</h2><div class="d">A theme regime (Regime 1, above) re-weights evidence for a group. An <b>analog regime</b> is a different object: a past window that looked like now, reduced to a cross-asset <b>signature</b> — how crude's moves lined up with the 10-year, the 2-year and the four steepeners — then tested leg by leg against today. It is a <b>map, never an estimator</b>: nothing here touches ranking or sizing. A leg <i>matches</i> when today's weekly correlation has the same sign and sits within {A["tol"]:.2f} of the analog's. FRED daily data through {A["data_through"]} (spot WTI, constant-maturity yields).</div></div>
<div class="theme" style="border-top:3px solid #8A5A00">
  <div class="thd"><h3 style="color:#8A5A00">The chart — today against 1990–92, aligned at day 0</h3><span class="chip grey">brown = 1990–92 · blue = now · bands = the three 1990 phases</span></div>
  <div class="anv"><button class="on" data-an="path" onclick="rgAnalogInline('anChart','path')">Crude · 10y · 2s10s</button><button data-an="path2" onclick="rgAnalogInline('anChart','path2')">2y · 2s30s · 10s30s</button><button data-an="corr" onclick="rgAnalogInline('anChart','corr')">Rolling correlation</button>{"".join(f'<button data-an="leg:{k}" onclick="rgAnalogInline(&#39;anChart&#39;,&#39;leg:{k}&#39;)">CL ~ {l}</button>' for k, l in SIGL)}<button class="pop" onclick="rgAnalog(document.querySelector('.anv button.on').getAttribute('data-an'))">&#8599; pop out</button></div>
  <div id="anChart" style="height:500px"></div>
</div>
<div class="theme" style="border-top:3px solid #8A5A00">
  <div class="thd"><h3 style="color:#8A5A00">Signature — correlation of crude's return with each rates leg</h3><span class="chip grey">weekly (5-session sums) · daily in grey</span></div>
  <div class="tw"><table class="ev"><thead><tr><th class="l">Window</th>{head}</tr></thead><tbody>{rows}</tbody></table></div>
  <p class="cat"><b>What the table says.</b> The 1990 shock had a signature that exists nowhere else in 40 years: crude ~ 10-year at {cc(a["weekly"]["d10"])} and crude ~ 2s10s at {cc(a["weekly"]["s2_10"])} — oil up meant the long end sold off while the front end held, so the curve <b>bear-steepened with crude</b>. Before the invasion the same correlations were zero. Today the <b>10-year leg matches</b> ({cc(now["weekly"]["d10"])} vs {cc(a["weekly"]["d10"])}): crude is driving the long end just as it did in 1990. The <b>steepener legs do not</b> ({v["steepeners"]} of {v["steepeners_of"]}): this time crude is also driving the <i>2-year</i> ({cc(v["front_end_now"])} vs {cc(v["front_end_then"])} then), so oil up has meant bear-<i>flattening</i>. The difference is the Fed: in 1990 the market priced easing into a recession; today it prices a hawkish response. {"<b>The signature is drifting toward the analog:</b> over the last 63 sessions crude ~ 2s10s has moved from " + cc(now["weekly"]["s2_10"]) + " to " + cc(rec["weekly"]["s2_10"]) + " and the crude ~ 2-year link has faded from " + cc(now["weekly"]["d2"]) + " to " + cc(rec["weekly"]["d2"]) + " — the front end is starting to let go." if drift >= 0.15 else ""}</p>
  <details open><summary>Signature match vs the 1990 SHOCK phase — leg by leg</summary><div class="tw"><table class="ev"><thead><tr><th class="l">Leg</th><th>1990 shock</th><th>Now (regime to date)</th><th>Now (last 63 sessions)</th><th>Verdict</th></tr></thead><tbody>{legs}</tbody></table></div></details>
  <details open><summary>The path — what the three phases did, and where we are</summary><div class="tw"><table class="ev"><thead><tr><th class="l">Phase</th><th>Crude</th><th>10-year</th><th>2-year</th><th>2s10s</th><th>2s30s</th></tr></thead><tbody>{path}</tbody></table></div>
  <p class="cat">{" ".join(f"<b>{ph['key']}. {ph['name']}:</b> {ph['story']}" for ph in A["phases"])}</p></details>
  <details open><summary>What happened next — measured from the 1990 crude peak ({A["peak"]})</summary><div class="tw"><table class="ev"><thead><tr><th class="l">After the peak</th><th>Crude</th><th>10-year</th><th>2-year</th><th>2s10s</th><th>2s30s</th></tr></thead><tbody>{aft}</tbody></table></div>
  <p class="cat"><b>The lesson of the analog is sequence, not correlation.</b> The great steepener of 1990–92 (2s10s +160 bp in two years) did <u>not</u> come while crude was rising, and in the aftermath it had <u>no</u> correlation to crude at all — it came after the crude peak, led by the 2-year collapsing as the Fed eased. While crude was the driver, the trade was the 10-year, not the curve. One analog is one path: n = 1. This section exists to keep the map in front of us and to say, nightly and unedited, which legs today actually match it.</p></details>
</div>"""

def market_analog_block():
    """'When has the market looked like this before?' (market_analog.py, Brad 2026-11-21). A history project: the matcher finds the closest past
    stretches, the episode library (analog_episodes.json) says why they ended. Display only. All of it renders in the browser (market_analog_ui.js)."""
    try: M = json.loads((WEB / "data" / "market_analog.json").read_text(encoding="utf-8"))
    except Exception: return ""
    v = datetime.now().strftime("%Y%m%d%H%M")
    return f"""<div class="sec" id="analogmap"><h2>The analog map · when has the market looked like this before?</h2><div class="d">A <b>history project, not a signal</b>. The latest stretch of the market is reduced to a cross-asset fingerprint — equities, rates, credit, the dollar, commodities and volatility — and compared with every stretch since 1995. The matches matter less than the <b>story beside each one</b>: what the market was pricing, what ended it, and how the exit unfolded, so we can think about the ways out of this one. Turn the window dial to look at the last week, month, two months, quarter or 90 sessions. Nothing here touches ranking or sizing, and every story is a draft until reviewed ({M.get("n_draft", 0)} of {M.get("n_episodes", 0)} still draft). Data through {M.get("asof", "")}.</div></div>
<div id="mktAnalog"></div><script src="market_analog_ui.js?v={v}"></script><script>window.addEventListener('load',()=>mktAnalogInit());</script>"""

def theme_block(th, proposed=False):
    SETUPS = CURVE_SETUPS if th.get("curve") else globals()["SETUPS"]
    s = th["summary"]; c = s.get(SETUPS[0][0], {}); h = c.get("health", {"status": "thin", "recent_n": 0})
    adm = "".join(f'<tr class="clk" onclick="rgOpen(\'{th["theme"]}\',\'{k}\',null)" title="Open the pooled chart"><td class="l">{lbl} <span class="ico">&#8599;</span></td><td>{pct(s[k]["pooled_all"]["win"])} · {med(s[k]["pooled_all"]["med"])} <span class=dim>n{s[k]["pooled_all"]["n"]}</span></td>'
                  f'<td>{pct(s[k]["pooled_reg"]["win"])} · {med(s[k]["pooled_reg"]["med"])} <span class=dim>n{s[k]["pooled_reg"]["n"]}</span></td>'
                  f'<td class="{"up" if s[k]["lift"]>=ADM_MIN_LIFT else ("dn" if s[k]["lift"]<=-ADM_MIN_LIFT else "")}">{s[k]["lift"]:+.1f} pts</td><td class="{"up" if (s[k]["eod"] or 0)>=ADM_MIN_EOD else "dn"}">{("%+.1f pts" % s[k]["eod"]) if s[k]["eod"] is not None else "—"} <span class=dim>drift {pct(s[k]["drift"])}</span></td><td>{s[k]["breadth"]}% <span class=dim>of {s[k]["names"]}</span></td><td>{s[k]["worse"]}</td>'
                  f'<td><span class="chip" style="background:{"#1B7A431A" if s[k]["pass"] else "#C0392B1A"};color:{"#1B7A43" if s[k]["pass"] else "#C0392B"}">{"PASS" if s[k]["pass"] else "does not qualify"}</span>{"" if s[k]["pass"] else " <span class=dim>fails: " + ", ".join(s[k].get("fails", [])) + "</span>"}</td>'
                  f'<td>{health_chip(s[k]["health"])} <span class=dim>last {HEALTH_WIN}s: {pct(s[k]["health"]["recent_win"])} n{s[k]["health"]["recent_n"]} · prior {pct(s[k]["health"]["rtd_win"])}</span></td></tr>'
                  for k, lbl in SETUPS if k in s)
    tabs = "".join(f'<details{" open" if k==SETUPS[0][0] else ""}><summary>{lbl} — evidence by name</summary>{evid_table(th["rows"], k, th["theme"])}</details>' for k, lbl in SETUPS)
    return f"""<div class="theme" style="border-top:3px solid {th['color']}" id="th_{th['theme']}">
  <div class="thd"><h3 style="color:{th['color']}">{th['name']}</h3><span class="chip grey">since {th['start']}</span>{'' if proposed else health_chip(h)}<span class="chip grey">{th['tested']} of {th['members']} members have test history</span></div>
  <p class="cat">{th['catalyst']}</p>
  <div class="tw"><table class="ev"><thead><tr><th class="l">Canonical setup · pooled across the theme</th><th>All history</th><th>In the regime</th><th>Lift</th><th>Edge over regime drift</th><th>Breadth ≥+10</th><th>Names worse</th><th>Admission</th><th>Health</th></tr></thead><tbody>{adm}</tbody></table></div>
  {tabs}</div>"""

CSS = """<style>
:root{--acc:#2C5468;--ink:#14212B;--mut:#63727E;--line:#DCE4E8;--bg:#EEF2F4;--up:#1B7A43;--dn:#C0392B}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1240px;margin:0 auto;padding:18px 20px 60px}
.intro{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 22px;margin:14px 0;border-top:3px solid var(--acc)}
.intro h1{font-size:20px;margin:0 0 6px}.intro p{font-size:13px;line-height:1.65;color:#33424E;margin:6px 0 0;max-width:980px}
.creed{background:#14212B;color:#EAF0F3;border-radius:12px;padding:16px 22px;margin:0 0 16px;font-size:14px;line-height:1.6}.creed b{color:#fff}.creed .q{font-size:16px;font-weight:700;color:#fff;margin-bottom:4px}
.rules{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:0 0 18px}@media(max-width:900px){.rules{grid-template-columns:1fr}}
.rule{background:#fff;border:1px solid var(--line);border-radius:12px;padding:13px 16px}.rule .n{font-size:11px;font-weight:800;color:var(--acc);letter-spacing:.06em;text-transform:uppercase}.rule h4{margin:3px 0 5px;font-size:14.5px}.rule p{margin:0;font-size:12.5px;line-height:1.55;color:#4A5763}
.formula{font-family:ui-monospace,Consolas,monospace;font-size:13px;background:#F3F7F8;border:1px solid var(--line);border-radius:8px;padding:9px 12px;margin:7px 0 0;color:var(--ink)}
.sec{margin:24px 0 10px}.sec h2{font-size:17px;margin:0 0 4px}.sec .d{font-size:12.5px;color:var(--mut);line-height:1.6;max-width:980px}
.theme{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 18px;margin:0 0 16px}
.thd{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.thd h3{margin:0;font-size:16px}.cat{font-size:12.5px;color:#4A5763;line-height:1.55;margin:6px 0 10px;max-width:940px}
.chip{font-size:10px;font-weight:800;border-radius:10px;padding:2px 9px;letter-spacing:.03em;white-space:nowrap}.chip.grey{background:#EAF0F3;color:var(--mut)}
.tw{overflow-x:auto;border:1px solid var(--line);border-radius:10px;margin:6px 0}table.ev{width:100%;border-collapse:collapse;font-size:12px}
table.ev th{font-size:9.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;padding:7px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}table.ev th.l,table.ev td.l{text-align:left}
table.ev td{padding:6px 8px;border-bottom:1px solid #F0F3F5;text-align:right;white-space:nowrap}.up{color:var(--up);font-weight:700}.dn{color:var(--dn);font-weight:700}.dim{color:var(--mut);font-weight:400}
.thin{font-size:9px;font-weight:800;color:#B4711E;background:#FBF1DD;border-radius:8px;padding:1px 5px}
details{margin:8px 0 0}details summary{cursor:pointer;font-size:12.5px;font-weight:700;color:var(--acc);padding:4px 0}
.gov{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 18px;font-size:12.5px;line-height:1.65;color:#33424E}.gov li{margin:3px 0}
.note{font-size:11px;color:var(--mut);margin:14px 2px 0;line-height:1.55}
.clk{cursor:pointer}.clk:hover td{background:#F1F6F8}.ico{color:var(--acc);font-size:11px;opacity:.55}.clk:hover .ico{opacity:1}
.cbtn{font:inherit;font-size:11.5px;font-weight:700;padding:5px 11px;border:1px solid var(--acc);background:#fff;color:var(--acc);border-radius:8px;cursor:pointer;margin-left:6px}.cbtn:hover{background:var(--acc);color:#fff}
.ctot2{display:flex;flex-wrap:wrap;gap:22px;margin:4px 2px 10px}.ctot2 div{min-width:220px}.ctot2 b{display:block;font-size:22px;color:var(--ink)}.ctot2 span{font-size:11.5px;color:var(--mut);line-height:1.45}
.anv{display:flex;flex-wrap:wrap;gap:6px;margin:4px 0 6px}.anv button{font:inherit;font-size:11.5px;font-weight:700;padding:5px 11px;border:1px solid var(--line);background:#fff;color:var(--mut);border-radius:8px;cursor:pointer}.anv button.on{background:#8A5A00;color:#fff;border-color:#8A5A00}.anv button.pop{margin-left:auto;color:var(--acc);border-color:var(--acc)}th.clk{cursor:pointer}th.clk:hover{background:#F1F6F8}
#rgM{display:none;position:fixed;inset:0;background:rgba(15,25,32,.55);z-index:9999;align-items:center;justify-content:center;padding:18px}
#rgM .card{background:#fff;border-radius:14px;width:min(1180px,100%);max-height:94vh;overflow:auto;padding:16px 20px 14px;box-shadow:0 20px 60px rgba(0,0,0,.35)}
#rgM h3{margin:0;font-size:16px}#rgM .sub{font-size:12px;color:var(--mut);margin:3px 0 8px;line-height:1.5}#rgM .x{float:right;font:inherit;font-size:12px;font-weight:700;border:1px solid var(--line);background:#fff;border-radius:8px;padding:4px 10px;cursor:pointer}
#rgM .tabs{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 6px}#rgM .tabs button{font:inherit;font-size:11.5px;font-weight:700;padding:4px 10px;border:1px solid var(--line);background:#fff;color:var(--mut);border-radius:8px;cursor:pointer}#rgM .tabs button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
</style>"""
RULES = [
 ("Rule 1 · Theme", "Defined by exposure, not by sector label", "A theme is a named group that shares an economic driver. Any leg of a ratio or calendar spread counts. Membership is a list in one shared module — every study reads the same definition."),
 ("Rule 2 · Regime start", "A dated catalyst, written down", "Each regime begins on a specific date tied to a specific event. The date is stated on this page and can be challenged. A regime without a catalyst is a story, not a regime."),
 ("Rule 3 · The estimator", "An adaptive blend, not a cut and not a weight", f"blended = λ · (in the regime) + (1 − λ) · (all history), with λ = n ÷ (n + {K_BLEND}). Few regime analogs → history carries it. As the regime adds events it takes over on its own. A fixed 2:1 event weight was tested and rejected: it moved a 93% regime read from 61% to 62%."),
 ("Rule 4 · Like-for-like base", "The base rate gets the same blend", "An idea is judged against the regime's own drift, not the old one. If a name has gone up 79% of the time in the regime, a 94% setup has +15 points of edge — not +37. This is the guard against a bull run flattering every long."),
 ("Rule 5 · Rank and size on the blend", "With the thin flag and the cap intact", f"Themed ideas rank and Kelly-size on the blended numbers. Under {THIN} regime events the read is flagged thin. The single-name cap and the risk budget do not move: a bigger blended Kelly is a reason to reach the cap, never to exceed it."),
 ("Rule 6 · Show all three, always", "History · regime · blended — no black box", "Every themed idea displays the all-history read, the regime read with its sample size, and the blend. If the three disagree, that disagreement is the information."),
]
rules_html = "".join(f'<div class="rule"><div class="n">{n}</div><h4>{h}</h4><p>{p}</p></div>' for n, h, p in RULES)
body = f"""
{_aq_chrome_header("Regime Protocol", f"How themed ideas are tested — the rule and the nightly evidence · {_fmt_stamp()}")}
{_build_research_nav_html("TESTING", "🧭 Regime Protocol")}
{CSS}
<div class="wrap">
  <div class="creed"><div class="q">We do not manufacture an edge. We live and breathe with probability advantage.</div>
    A regime is an <b>assumption</b> about which history is relevant. This protocol exists to keep that assumption <b>explicit</b> (it is written here), <b>testable</b> (it has to pass an admission test, re-run nightly) and <b>reversible</b> (a health monitor says when it is fading). It changes which evidence we weight — it never changes the cap, the risk budget, or the requirement that the forward odds confirm the trade.</div>
  <div class="intro"><h1>The Regime Protocol</h1>
    <p>Some groups have traded under a genuinely different set of odds since a specific event — energy since the war, memory and the semiconductor capex chain since the summer of 2025. Testing those names on ten years of pooled history understates what the current regime is doing; testing them on the regime alone trusts a few dozen events. The protocol blends the two, adaptively, and shows its work.</p></div>
  <div class="rules">{rules_html}</div>
  <div class="formula">blended = λ · regime + (1 − λ) · history &nbsp;·&nbsp; λ = n_regime ÷ (n_regime + {K_BLEND}) &nbsp;·&nbsp; applied to win %, median and the base rate &nbsp;·&nbsp; thin under {THIN} regime events &nbsp;·&nbsp; horizon {HZ} sessions</div>
  <div class="sec"><h2>Adopted regimes — registry, admission test and health</h2><div class="d">Pooled across each theme on three canonical setups. <b>Admission</b> requires ≥ {ADM_MIN_EVENTS} pooled regime events, a pooled lift of ≥ {ADM_MIN_LIFT:.0f} points over history, and ≥ {ADM_MIN_BREADTH:.0f}% of names (with ≥ {THIN} regime events) beating their own history by ≥ 10 points. And — the <b>drift check</b> — the pooled regime win has to beat the theme's own regime <i>base rate</i> (any day, same names, same direction) by ≥ {ADM_MIN_EOD:.0f} points: a group that has simply trended since its start date lifts every same-direction trade, and that is drift, not a setup edge. <b>Health</b> compares the last {HEALTH_WIN} sessions of the regime with the regime-to-date: <i>fading</i> = the recent window has fallen back to within 5 points of history. The evidence tables are sorted by regime lift — the names at the top are where the regime is real; the ones at the bottom are where it is not.</div></div>
  {"".join(theme_block(t) for t in out["themes"])}
  {shift_block()}
  {market_analog_block()}
  {analog_block()}
  <div class="sec"><h2>Proposed regimes — tested, not adopted</h2><div class="d">A candidate has to clear the same admission test before it governs anything. Nothing here affects ranking or sizing.</div></div>
  {"".join(theme_block(t, proposed=True) for t in out["proposed"]) or '<div class="dim" style="padding:6px 2px 14px">The bench is empty — rates and the rates curves were adopted on 2026-09-18. A new candidate lands here first and has to face the same admission test.</div>'}
  <div class="sec"><h2>Governance</h2></div>
  <div class="gov"><ul>
    <li><b>Where it applies.</b> Daily Testing (equities and commodities), Weekly Ideas, Weekly Spreads, Completed Reversals and its feed, and the Ensemble (signal and base rate). Gap-Open and Reversal Band use a hard regime cut by design.</li>
    <li><b>Theme ≠ sector.</b> The evidence is per name. Energy's regime is refiners and products, not the integrateds; semis' is the equipment chain and the ETFs, not the mature analog and handset names. The blend applies per name, so a theme member with no regime effect simply shows none.</li>
    <li><b>Precedence.</b> When a ratio spans two themes the most recent regime governs.</li>
    <li><b>Both directions.</b> A regime that lifts longs usually punishes the opposite trade — the short-side table is part of the evidence, not an afterthought.</li>
    <li><b>Retirement.</b> A regime flagged <i>fading</i> for ten consecutive sessions is reviewed; retiring it means deleting one line — every study falls back to all-history automatically.</li>
    <li><b>What it never does.</b> It never raises the single-name cap, never overrides the requirement that forward odds confirm the direction, and never turns a thin sample into conviction.</li>
  </ul></div>
  <div class="note">Evidence recomputed nightly from each name's own daily history (rc_hist). Setups: completed reversal from the low = low below the prior close, close in the top 10% of the range, net positive; hammer = above-median range, low ≥1% below the prior close, close in the top 40%; fade-the-high = the mirror, read as a short. Forward window {HZ} sessions. Educational research, not advice.</div>
</div>
{POPOUT}
{_aq_chrome_footer(f"Regime Protocol · {_fmt_stamp()} · {len(out['themes'])} adopted · {len(out['proposed'])} proposed")}
"""
html = ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Regime Protocol — Alpha Query</title></head><body>" + body + "</body></html>")
(WEB / "regime_protocol.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'regime_protocol.html'}  ({len(html):,} bytes) + data/regime_protocol.json")
