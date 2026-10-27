"""
AI Capex De-Grossing — the GS-desk basket study (Sep 15 2026)
=============================================================
Turns the GS desk note into two tradeable equal-weight baskets and the ratio
trade between them:
  AIRISK = AI Infra "right tail" (electrical/power/cooling/optical/DC picks-and-
           shovels that de-grossed hard on the AI-capex repricing)
  AIWIN  = the flipside (hyperscalers rewarded for spending less + software)
Shows the divergence, the AIWIN/AIRISK ratio, and each basket's components with
their moves. Baskets are synthetic symbols (synthetic_symbols.py) so they also
live in the Spread Lab and ma_query.  Output: web/ai_degross.html
"""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

import synthetic_symbols as ss
from export_dashboard import (_build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp)

WEB = Path(__file__).parent / "web"
RISK, WIN, RED, GRN, INK, MUT = "#B22222", "#1B7A43", "#B22222", "#1B7A43", "#1A2230", "#6B7580"

def bk(sym):
    return ss.build_ohlc(sym)["Close"].dropna()

def rr(s, n):
    return round((s.iloc[-1] / s.iloc[-1 - n] - 1) * 100, 2) if len(s) > n else None
def ytd(s):
    y = s[s.index >= pd.Timestamp(s.index[-1].year, 1, 1)]
    return round((s.iloc[-1] / y.iloc[0] - 1) * 100, 2) if len(y) else None

def _bench(tk):
    d = yf.download(tk, period="1y", interval="1d", progress=False, auto_adjust=True)["Close"]
    return (d.iloc[:, 0] if hasattr(d, "columns") else d).dropna().astype(float)
AR, AW = bk("AIRISK"), bk("AIWIN")
SMH, QQQ = _bench("SMH"), _bench("QQQ")
asof = AR.index[-1].date()

# member moves
def member_table(sym):
    mc = ss.member_closes(sym)
    rows = []
    for tk in ss.SYNTHETIC[sym]["members"]:
        try:
            s = mc[tk].dropna()
            rows.append({"tk": tk, "d1": rr(s, 1), "d5": rr(s, 5), "d21": rr(s, 21), "ytd": ytd(s),
                         "px": round(float(s.iloc[-1]), 2)})
        except Exception:
            rows.append({"tk": tk, "d1": None, "d5": None, "d21": None, "ytd": None, "px": None})
    return rows
MR, MW = member_table("AIRISK"), member_table("AIWIN")
MR.sort(key=lambda r: (r["d1"] if r["d1"] is not None else 0))     # worst first (at-risk)
MW.sort(key=lambda r: -(r["d1"] if r["d1"] is not None else 0))    # best first (winners)

# ── CUSTOMIZED per-name event study, recency-weighted ────────────────────────
#   The event is defined by how much THIS name just moved: take its latest completed
#   session, and find prior sessions that moved at least (that magnitude − 2pts) in
#   the SAME direction (down -7% -> "down >= 5%" days). Forward returns 21 sessions,
#   tested from May 1 2025, with Dec 2025->today events weighted 2:1 vs May-Nov 2025.
FWD_E, BUF, FLOOR = 21, 2.0, 4.0
TEST_START, W_SPLIT = pd.Timestamp("2025-05-01"), pd.Timestamp("2025-12-01")
TODAY_ET = pd.Timestamp.now(tz="America/New_York").date()
def ref_move(s):
    s = s.dropna()
    for i in range(len(s) - 1, 0, -1):                            # latest COMPLETED session (date < today)
        if s.index[i].date() < TODAY_ET and s.iloc[i - 1] > 0:
            return round((float(s.iloc[i]) / float(s.iloc[i - 1]) - 1) * 100, 1), str(s.index[i].date())
    return None, None
def custom_events(s, thr, direction):
    s = s.dropna(); ret = s.pct_change() * 100; evs = []
    for i in range(1, len(s)):
        if s.index[i] < TEST_START or i + FWD_E >= len(s):
            continue
        hit = (ret.iloc[i] <= -thr) if direction == "down" else (ret.iloc[i] >= thr)
        if hit:
            base = float(s.iloc[i]); w = 1.0 if s.index[i] >= W_SPLIT else 0.5
            evs.append({"date": str(s.index[i].date()), "w": w,
                        "p": [round((float(s.iloc[i + k]) / base - 1) * 100, 2) for k in range(FWD_E + 1)]})
    return evs
def wstat(evs, h):
    W = sum(e["w"] for e in evs)
    if not W:
        return None, None
    ww = sum(e["w"] for e in evs if e["p"][h] > 0) / W * 100
    wm = sum(e["w"] * e["p"][h] for e in evs) / W
    return round(ww), round(wm, 2)
EVENTS, EVMETA = {}, {}
for sym in ("AIRISK", "AIWIN"):
    mc = ss.member_closes(sym)
    for tk in ss.SYNTHETIC[sym]["members"]:
        try:
            s = mc[tk].dropna()
            rm, rd = ref_move(s)
            if rm is None or abs(rm) < FLOOR:                     # only names with a meaningful last move
                continue
            direction = "down" if rm < 0 else "up"
            thr = round(abs(rm) - BUF, 1)                          # e.g. -7% -> match down >= 5%
            evs = custom_events(s, thr, direction)
            if len(evs) < 3:
                continue
            EVENTS[tk] = evs
            ww, wf = wstat(evs, 21)
            tdir = "LONG" if (wf or 0) >= 0 else "SHORT"           # long if it tends higher 21d after such a move
            EVMETA[tk] = {"n": len(evs), "recent": sum(1 for e in evs if e["w"] == 1.0), "ww": ww, "wf": wf,
                          "ref": rm, "refdate": rd, "dir": direction, "thr": thr, "basket": sym, "tdir": tdir}
        except Exception:
            pass
# rank the best potential trades: strongest edge in a direction, win-conviction gated
def _score(m):
    if m["wf"] is None or m["ww"] is None:
        return -1
    conv = abs(m["ww"] - 50) / 50.0                               # how far the win rate is from a coin flip
    return abs(m["wf"]) * (0.5 + conv) * min(m["n"], 6) / 6.0     # magnitude x conviction x sample
BEST = sorted(EVMETA.items(), key=lambda kv: -_score(kv[1]))
EV_JSON = json.dumps(EVENTS, separators=(",", ":"))
EVD_JSON = json.dumps({tk: {"ref": m["ref"], "dir": m["dir"], "thr": m["thr"], "tdir": m["tdir"]} for tk, m in EVMETA.items()}, separators=(",", ":"))

# indexed series (last ~65 sessions) + AIWIN/AIRISK ratio
def idx(s, n=65):
    s = s.tail(n); return [round(float(v / s.iloc[0] * 100), 2) for v in s], [str(d.date()) for d in s.index]
aw_i, dates = idx(AW); ar_i, _ = idx(AR); smh_i, _ = idx(SMH)
j = pd.concat([AW, AR], axis=1).dropna(); j.columns = ["w", "r"]
ratio = (j["w"] / j["r"]); ratio = ratio.tail(65)
ratio_i = [round(float(v / ratio.iloc[0] * 100), 2) for v in ratio]; rdates = [str(d.date()) for d in ratio.index]

CH = {"aw": aw_i, "ar": ar_i, "smh": smh_i, "dates": dates, "ratio": ratio_i, "rdates": rdates}
D = json.dumps(CH, separators=(",", ":"))

def stat(sym, s, bench):
    m = ss.SYNTHETIC[sym]
    return dict(name=m["name"], d1=rr(s, 1), d5=rr(s, 5), d21=rr(s, 21), ytd=ytd(s),
                b1=rr(bench, 1), n=len(m["members"]), accent=m["accent"], desc=m["desc"])
SR, SW = stat("AIRISK", AR, SMH), stat("AIWIN", AW, QQQ)

def mrows(rows, accent):
    out = ""
    for r in rows:
        def c(v): return f'<span class="{"pos" if (v or 0)>=0 else "neg"}">{"+" if (v or 0)>=0 else ""}{v}%</span>' if v is not None else "-"
        em = EVMETA.get(r["tk"])
        clk = f'onclick="openStock(\'{r["tk"]}\')" style="cursor:pointer"' if em else ''
        evc = (f'<td>{em["n"]}<span class="ev-r"> · {em["recent"]}▲</span></td>'
               f'<td class="{"pos" if (em["ww"] or 0)>=50 else "neg"}"><b>{em["ww"]}%</b></td>'
               f'<td class="{"pos" if (em["wf"] or 0)>=0 else "neg"}">{"+" if (em["wf"] or 0)>=0 else ""}{em["wf"]}%</td>'
               f'<td class="chl">chart ›</td>') if em else '<td colspan="4" class="noev">no +10% days since May \'25</td>'
        out += (f'<tr {clk}><td class="l"><b>{r["tk"]}</b></td><td>{r["px"] if r["px"] else "-"}</td>'
                f'<td>{c(r["d1"])}</td><td>{c(r["d21"])}</td>{evc}</tr>')
    return out

def best_html():
    out = ""
    for tk, m in BEST:
        if _score(m) <= 0:
            continue
        evdef = f'{"down" if m["dir"]=="down" else "up"} &ge; {m["thr"]}%'
        out += (f'<tr onclick="openStock(\'{tk}\')" style="cursor:pointer">'
                f'<td class="l"><b>{tk}</b> <span class="bk">{"Winner" if m["basket"]=="AIWIN" else "At-Risk"}</span></td>'
                f'<td class="{"pos" if m["ref"]>=0 else "neg"}">{"+" if m["ref"]>=0 else ""}{m["ref"]}%</td>'
                f'<td class="evdef">{evdef}</td>'
                f'<td>{m["n"]}<span class="ev-r"> · {m["recent"]}▲</span></td>'
                f'<td class="{"pos" if (m["ww"] or 0)>=50 else "neg"}"><b>{m["ww"]}%</b></td>'
                f'<td class="{"pos" if (m["wf"] or 0)>=0 else "neg"}">{"+" if (m["wf"] or 0)>=0 else ""}{m["wf"]}%</td>'
                f'<td class="tdir {"pos" if m["tdir"]=="LONG" else "neg"}"><b>{m["tdir"]}</b></td>'
                f'<td class="chl">chart ›</td></tr>')
    return out
n_best = sum(1 for _, m in BEST if _score(m) > 0)

def scard(s):
    return f"""<div class="bcard" style="border-top:3px solid {s['accent']}">
      <div class="bh"><h3 style="color:{s['accent']}">{s['name']}</h3><span class="bn">{s['n']} names · equal-weight</span></div>
      <div class="bstats">
        <div><div class="k">1-day</div><div class="v {'pos' if (s['d1'] or 0)>=0 else 'neg'}">{'+' if (s['d1'] or 0)>=0 else ''}{s['d1']}%</div></div>
        <div><div class="k">5-day</div><div class="v {'pos' if (s['d5'] or 0)>=0 else 'neg'}">{'+' if (s['d5'] or 0)>=0 else ''}{s['d5']}%</div></div>
        <div><div class="k">1-month</div><div class="v {'pos' if (s['d21'] or 0)>=0 else 'neg'}">{'+' if (s['d21'] or 0)>=0 else ''}{s['d21']}%</div></div>
        <div><div class="k">YTD</div><div class="v {'pos' if (s['ytd'] or 0)>=0 else 'neg'}">{'+' if (s['ytd'] or 0)>=0 else ''}{s['ytd']}%</div></div>
      </div>
      <p class="bd">{s['desc']}</p></div>"""

CSS = """<style>
:root{--ink:#1A2230;--mut:#6B7580;--line:#E4E7EC;--card:#fff;--bg:#F2F4F6;--risk:#B22222;--win:#1B7A43}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1180px;margin:0 auto;padding:18px 20px 60px}
.intro{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:14px 0 16px;border-top:3px solid #6E635C}
.intro h1{font-size:19px;margin:0 0 5px}.intro p{font-size:12.5px;line-height:1.6;color:#3A4655;margin:6px 0 0;max-width:1010px}
.gs{background:#F7F5F2;border-left:3px solid #A9834B;border-radius:0 8px 8px 0;padding:10px 14px;margin:10px 0 0;font-size:12px;font-style:italic;color:#4A433B}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:0 0 16px}@media(max-width:900px){.cols{grid-template-columns:1fr}}
.bcard{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.bh{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap}.bh h3{font-size:16px;margin:0}.bn{font-size:11px;color:var(--mut)}
.bstats{display:flex;gap:18px;margin:9px 0}.bstats .k{font-size:9.5px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
.bstats .v{font-size:18px;font-weight:800;margin-top:1px}.bd{font-size:11.5px;color:#55606C;line-height:1.5;margin:4px 0 0}
.chart{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:0 0 16px}
.chart h3{font-size:14px;margin:0 0 2px}.chart .s{font-size:11.5px;color:var(--mut);margin:0 0 6px}
.cdiv{width:100%;height:300px}
.mcols{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:900px){.mcols{grid-template-columns:1fr}}
.mtbl{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.mtbl h4{font-size:12px;margin:0 0 8px}
table{width:100%;border-collapse:collapse;font-size:11.5px}th{color:var(--mut);font-size:9px;font-weight:700;text-transform:uppercase;text-align:right;padding:3px 6px;border-bottom:1px solid var(--line)}th.l{text-align:left}
td{text-align:right;padding:3px 6px;border-bottom:1px solid #F0F2F4}td.l{text-align:left}
.pos{color:var(--win);font-weight:700}.neg{color:var(--risk);font-weight:700}
.note{font-size:11px;color:var(--mut);margin:14px 2px 0;line-height:1.5}
.pill{display:inline-block;font-size:11px;font-weight:700;background:#EEF0F3;border-radius:16px;padding:3px 10px;margin:2px 4px 2px 0}
.evhd{margin:6px 2px 8px}.evhd h3{font-size:14px;margin:0 0 2px}.evhd .s{font-size:11.5px;color:var(--mut);line-height:1.5}
table.best{width:100%;border-collapse:collapse;font-size:12px;margin-top:10px}
table.best th{color:var(--mut);font-size:9px;font-weight:700;text-transform:uppercase;text-align:right;padding:4px 6px;border-bottom:1px solid var(--line);white-space:nowrap}
table.best th.l{text-align:left}
table.best td{text-align:right;padding:6px 6px;border-bottom:1px solid #F2ECE7;white-space:nowrap}
table.best td.l{text-align:left;font-weight:600}table.best tbody tr:hover{background:rgba(184,134,11,.06)}
.bk{font-size:9px;font-weight:700;background:#EEF0F3;color:var(--mut);border-radius:10px;padding:1px 6px;margin-left:3px}
.evdef{color:var(--mut);font-size:11px}.tdir.pos{color:var(--win)}.tdir.neg{color:var(--risk)}
.mtbl tr{cursor:default}.mtbl tbody tr:hover{background:rgba(27,122,110,.05)}
.ev-r{color:var(--mut);font-weight:400;font-size:10px}.chl{color:var(--teal);font-size:11px;font-weight:600}.noev{color:var(--mut);font-style:italic;font-size:11px;text-align:center}
.sov{display:none;position:fixed;inset:0;background:rgba(20,33,43,.55);z-index:200;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.sbox{background:var(--card);border-radius:14px;max-width:660px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.3);overflow:hidden;border-top:3px solid #B8860B}
.shd{padding:14px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:12px}
.seyebrow{font-size:10px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#B8860B}.shd h3{margin:1px 0 0;font-size:20px}
.sx{margin-left:auto;cursor:pointer;font-size:22px;color:var(--mut);border:none;background:none}
.sbody{padding:14px 20px 18px}.sstat{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 10px}
.nchip{background:#B8860B;color:#fff;font-size:12px;font-weight:600;padding:4px 10px;border-radius:16px}
.stchip{background:var(--bg);border:1px solid var(--line);font-size:12.5px;padding:4px 10px;border-radius:16px}
.stchip .up{color:var(--win);font-weight:700}.stchip .dn{color:var(--risk);font-weight:700}
.sfoot{font-size:11px;color:var(--mut);margin-top:8px;line-height:1.5}
</style>"""

JS = r"""<script>
const D=__D__, EVENTS=__EV__, EVDEF=__EVD__;
function line(x,y,name,color,w,dash){return {x:x,y:y,mode:'lines',name:name,line:{width:w||2,color:color,dash:dash||'solid'},hovertemplate:name+' %{y:.1f}<extra></extra>'};}
Plotly.newPlot('cdiv1',[line(D.dates,D.aw,'AI Winners','#1B7A43',2.6),line(D.dates,D.ar,'AI At-Risk','#B22222',2.6),line(D.dates,D.smh,'SMH (semis)','#8A93A0',1.4,'dot')],
 {margin:{l:40,r:10,t:8,b:34},font:{size:11},legend:{orientation:'h',x:0,y:1.12,font:{size:10}},xaxis:{gridcolor:'#EEF0F3',nticks:8},yaxis:{title:'indexed 100',gridcolor:'#EEF0F3'},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
Plotly.newPlot('cdiv2',[line(D.rdates,D.ratio,'AIWIN / AIRISK','#A9834B',2.8)],
 {margin:{l:40,r:10,t:8,b:34},font:{size:11},showlegend:false,xaxis:{gridcolor:'#EEF0F3',nticks:8},yaxis:{title:'ratio, indexed 100',gridcolor:'#EEF0F3'},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
// ---- per-name +10% event pop-up (recency-weighted) ----
function wmean(evs,h){let W=0,s=0;evs.forEach(e=>{if(e.p[h]!=null){W+=e.w;s+=e.w*e.p[h];}});return W?s/W:0;}
function wwin(evs,h){let W=0,s=0;evs.forEach(e=>{if(e.p[h]!=null){W+=e.w;if(e.p[h]>0)s+=e.w;}});return W?s/W*100:0;}
function drawEvent(tk){
  const evs=EVENTS[tk]; const K=evs[0].p.length, xs=Array.from({length:K},(_,i)=>i), tr=[];
  evs.forEach(e=>{tr.push({x:xs,y:e.p,mode:'lines',line:{width:e.w===1?1.6:0.9,color:e.w===1?'rgba(20,52,59,.42)':'rgba(150,160,165,.30)'},hoverinfo:'skip',showlegend:false});});
  tr.push({x:xs,y:xs.map(k=>wmean(evs,k)),mode:'lines',line:{width:3.4,color:'#B8860B'},name:'weighted mean',hovertemplate:'+%{x}d: %{y:+.2f}%<extra></extra>'});
  tr.push({x:xs,y:xs.map(_=>0),mode:'lines',line:{width:1,color:'rgba(0,0,0,.25)',dash:'dot'},hoverinfo:'skip',showlegend:false});
  Plotly.newPlot('schart',tr,{margin:{l:44,r:12,t:8,b:32},height:320,
    xaxis:{title:{text:'sessions forward',font:{size:11}},zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    yaxis:{title:{text:'return %',font:{size:11}},ticksuffix:'%',zeroline:false,gridcolor:'rgba(0,0,0,.05)'},
    paper_bgcolor:'rgba(0,0,0,0)',plot_bgcolor:'rgba(0,0,0,0)',font:{size:11},showlegend:false},{displayModeBar:false,responsive:true});
}
function openStock(tk){
  const evs=EVENTS[tk], m=EVDEF[tk]; if(!evs)return;
  const def=(m.dir==='down'?'down ≥ '+m.thr+'%':'up ≥ '+m.thr+'%');
  document.getElementById('sT').textContent=tk+' · after a '+def+' day';
  document.getElementById('sdef').textContent='matched to its last move of '+(m.ref>=0?'+':'')+m.ref+'% · trade bias '+m.tdir;
  const rec=evs.filter(e=>e.w===1).length;
  let chips=`<span class="nchip">${evs.length} events · ${rec} recent (×2 wt)</span>`;
  [5,10,21].forEach(h=>{const w=wwin(evs,h),m=wmean(evs,h);chips+=`<span class="stchip"><b>+${h}d</b> ${w.toFixed(0)}% win · <span class="${m>=0?'up':'dn'}">${m>=0?'+':''}${m.toFixed(2)}%</span></span>`;});
  document.getElementById('sstat').innerHTML=chips;
  document.getElementById('sov').style.display='flex'; drawEvent(tk);
}
function closeStock(e){if(e&&e.target!==document.getElementById('sov')&&e.type==='click')return;document.getElementById('sov').style.display='none';}
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeStock();});
</script>"""

body = f"""
{_aq_chrome_header("AI Capex De-Grossing", f"The GS desk note as two tradeable baskets + the ratio · {_fmt_stamp()}")}
{_build_research_nav_html("THEMATIC", "⚡ AI De-Grossing")}
{CSS}
<div class="wrap">
  <div class="intro">
    <h1>The AI-capex de-grossing, as two baskets and the trade between them</h1>
    <p>The GS desk framed Sep 14 as a de-grossing of the AI-infrastructure <b>right tail</b> — electrical, power, cooling, optical and data-center picks-and-shovels got obliterated, while hyperscalers (rewarded for maybe spending <i>less</i>) and software went vertical. This turns that read into two equal-weight synthetic baskets — <b style="color:var(--risk)">AI At-Risk (AIRISK)</b> and <b style="color:var(--win)">AI Winners (AIWIN)</b> — and the ratio between them. Both behave like real ETFs: chart them, run them through ma_query, or trade the ratio in the Spread Lab.</p>
    <div class="gs">"I think the baby went out with the bathwater across large parts of hardware… SOX from ~23x to ~13.85x, back toward April/peak-oil-shock levels. Treating all physical AI infrastructure as one trade feels too simplistic." — GS desk, Sep 15</div>
  </div>
  <div class="chart" style="border-top:3px solid #B8860B">
    <h3>⚡ Best potential AI trades — customized event edge</h3>
    <div class="s">Each name is matched to <b>its own</b> latest move: I find prior sessions that moved at least <b>(that magnitude − 2pts) in the same direction</b> (a −7% day → "down ≥5%" analogs), since <b>May 1 2025</b>, with Dec 2025→today weighted <b>2:1</b>. Ranked by edge × win-conviction × sample. <b>Trade</b> = LONG if it tends higher 21 sessions after such a move, SHORT if lower. Click any row for the chart.</div>
    <div style="overflow-x:auto"><table class="best"><tr><th class="l">Name</th><th>Last move</th><th>Event</th><th>n</th><th>wWin</th><th>wFwd21</th><th>Trade</th><th></th></tr>{best_html()}</table></div>
  </div>
  <div class="cols">{scard(SW)}{scard(SR)}</div>
  <div class="chart"><h3>The divergence — AI Winners vs AI At-Risk vs Semis</h3><div class="s">Equal-weight baskets, indexed to 100 over the last ~65 sessions. As of {asof}.</div><div class="cdiv" id="cdiv1"></div></div>
  <div class="chart"><h3>The trade — AIWIN / AIRISK ratio</h3><div class="s">GS's "AI winners vs AI at risk." Rising = winners outperforming the at-risk infra. Yesterday's one-day move was <b>{rr((AW/AR.reindex(AW.index)).dropna(),1)}%</b>. Available in the Spread Lab as AIWIN/AIRISK.</div><div class="cdiv" id="cdiv2"></div></div>
  <div class="evhd"><h3>Per-name customized event edge — all {len(EVENTS)} names</h3><div class="s">Same engine as the ranked table, name by name: <b>Ev</b> = analog count (▲ = Dec 2025→today, double-weighted) · <b>wWin</b> / <b>wFwd21</b> = recency-weighted win rate &amp; mean 21-day forward return after moves like this name's own latest session. Click any name for its forward-path chart. Names whose last move was under ±{FLOOR:.0f}% are omitted (no meaningful event).</div></div>
  <div class="mcols">
    <div class="mtbl"><h4 style="color:var(--win)">AI Winners</h4>
      <table><tr><th class="l">Name</th><th>Px</th><th>1d</th><th>1m</th><th>Ev</th><th>wWin</th><th>wFwd21</th><th></th></tr>{mrows(MW, WIN)}</table></div>
    <div class="mtbl"><h4 style="color:var(--risk)">AI At-Risk</h4>
      <table><tr><th class="l">Name</th><th>Px</th><th>1d</th><th>1m</th><th>Ev</th><th>wWin</th><th>wFwd21</th><th></th></tr>{mrows(MR, RISK)}</table></div>
  </div>
  <div class="note"><b>Baskets:</b> equal-weight, daily-rebalanced (synthetic_symbols.py). AIRISK = electrical/power/cooling/optical/DC infra; AIWIN = hyperscalers + software. Both are usable anywhere a ticker is — Spread Lab pairs (AIWIN/AIRISK, AIWIN/SMH, AIRISK/SMH), ma_query event studies, charts. <b>+10% event edge:</b> per name, forward returns after a ≥10% up-session, tested from May 1 2025, with Dec 2025→today events weighted 2:1 vs May–Nov 2025 (the weighted-mean line and win rates emphasize the most recent regime). Thematic; educational, not advice.</div>
</div>
<div class="sov" id="sov" onclick="closeStock(event)"><div class="sbox" onclick="event.stopPropagation()">
  <div class="shd"><div><div class="seyebrow">AI De-Grossing · customized event study (recency-weighted)</div><h3 id="sT">—</h3><div id="sdef" style="font-size:11.5px;color:var(--mut)"></div></div><button class="sx" onclick="closeStock()">×</button></div>
  <div class="sbody"><div id="sstat" class="sstat"></div><div id="schart" style="width:100%;min-height:320px"></div>
    <div class="sfoot">Prior sessions that moved like this name's own latest session (same direction, at least its magnitude −2pts), from May 1 2025, tracked 21 sessions forward. Darker strands = Dec 2025→today events (weighted ×2); lighter = May–Nov 2025 (×1). Gold line = the recency-weighted mean path.</div></div>
</div></div>
{_aq_chrome_footer(f"AI Capex De-Grossing · {_fmt_stamp()} · AIRISK {SR['n']} / AIWIN {SW['n']} names · {len(EVENTS)} names with +10% events")}
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
{JS.replace("__D__", D).replace("__EV__", EV_JSON).replace("__EVD__", EVD_JSON)}
"""
html = ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>AI Capex De-Grossing — Alpha Query</title></head><body>" + body + "</body></html>")
(WEB / "ai_degross.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'ai_degross.html'}  AIRISK 1d {SR['d1']}% / AIWIN 1d {SW['d1']}%  ({len(html):,} bytes)")
