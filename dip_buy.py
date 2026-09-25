"""
Dip Buy — buy-the-dip reclaims in a confirmed uptrend
=====================================================
A mechanical long-candidate scan: names in a primary uptrend that pulled back to
the rising short MA and RECLAIMED it — the textbook "dip bought" continuation.

    Uptrend   = close > 200-day MA AND the 200-day MA is rising (20d slope > 0)
    Dip+reclaim (the signal) = close crosses back ABOVE the 21-day MA
                (close_t > MA21_t AND close_{t-1} <= MA21_{t-1}) while in that uptrend
    Live      = the reclaim happened within the last LIVE_F sessions

The forward edge is that instrument's own history of the SAME event (21-day reclaim
in a rising-200d uptrend) — so "does buying this dip work here" is tested, not assumed.
Data: yfinance daily OHLC (shared touch_universe cache). Output: web/dip_buy.html
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _fwd_detail, _scan_fetch)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#1B7A43"          # long/green theme
FWD_H = 20                  # forward daily sessions charted
LIVE_F = 7                  # reclaim must be within this many sessions to be "live"
DEDUP = 5                   # min gap (sessions) between counted historical events

STOCKS = ["NVDA","MSFT","AAPL","GOOGL","AMZN","META","AVGO","TSLA","BRK-B","LLY",
"JPM","WMT","V","ORCL","MA","NFLX","XOM","COST","JNJ","HD","PG","ABBV","BAC","KO",
"UNH","PLTR","CRM","CVX","TMUS","WFC","CSCO","PM","IBM","ABT","GE","MRK","LIN","AMD",
"NOW","MS","AXP","ISRG","GS","INTU","ACN","DIS","TXN","RTX","QCOM","BKNG","ADBE","CAT",
"T","VZ","PFE","AMGN","SPGI","BSX","UBER","BLK","C","NEE","HON","SYK","TJX","LOW","DHR",
"PGR","GILD","BA","UNP","ETN","ADP","MMC","COP","MU","ADI","LRCX","KLAC","PANW","CRWD",
"ANET","MDT","VRTX","REGN","CB","SCHW","FI","SO","DE","MO","BMY","PLD","DUK","APH","CME",
"ICE","ELV","MCD","KKR"]
ETFS = ["SPY","IVV","VOO","VTI","QQQ","VUG","VEA","IEFA","VTV","VGT","IWF",
"IJH","VXUS","IEMG","IJR","GLD","VIG","VO","IWM","VWO","XLK","SCHD","VB","IWD",
"RSP","VYM","ITOT","IVW","VEU","VT","IWB","QUAL","DIA","XLF",
"IXUS","VV","EFA","SCHF","SMH","XLE","XLY","XLV","XLI","XLC","GDX"]

print("Fetching OHLC..." + (" [intraday]" if INTRADAY else ""))
syms = sorted(set(STOCKS) | set(ETFS))
raw = _scan_fetch(syms, "touch_universe", INTRADAY)
def _field(df, fld):
    d = df[fld]
    if isinstance(d, pd.Series): d = d.to_frame()
    return d
OP, HI, LO, CL = _field(raw, "Open"), _field(raw, "High"), _field(raw, "Low"), _field(raw, "Close")
asof = CL["SPY"].dropna().index[-1] if "SPY" in CL.columns else CL.dropna(how="all").index[-1]
print(f"Fetched {len(syms)} symbols, asof {asof.date()}")

def fwd_edge(cv, N, idxs):
    idxs = [i for i in idxs if i < N - 1]
    out = {"n": len(idxs)}
    for h in (5, 10, 20):
        fr = np.array([cv[i+h]/cv[i]-1 for i in idxs if i+h < N])
        out[f"m{h}"] = round(float(np.median(fr))*100, 2) if len(fr) else None
        out[f"w{h}"] = int(round(float((fr > 0).mean())*100)) if len(fr) else None
    return out

def _dedup(idxs, li):
    ded, last = [], -10**9
    for i in idxs:
        if i - last >= DEDUP: ded.append(i); last = i
    if li not in ded: ded = sorted(set(ded + [li]))
    return ded

def eval_inst(o, h, l, c, disp, cls, href):
    df = pd.concat([o, h, l, c], axis=1).dropna(); df.columns = ["O", "H", "L", "C"]
    if len(df) < 260: return None
    di = df.index; N = len(df); cv = df["C"].values; lo = df["L"].values
    ma21  = df["C"].rolling(21).mean().values
    ma65  = df["C"].rolling(65).mean().values
    ma200 = df["C"].rolling(200).mean().values
    dates = [d.strftime("%Y-%m-%d") for d in di]
    # all 21d reclaims in a rising-200d uptrend
    events = []
    for i in range(21, N):
        if np.isnan(ma200[i]) or np.isnan(ma21[i]) or np.isnan(ma21[i-1]) or i < 20: continue
        uptrend = (cv[i] > ma200[i]) and (ma200[i] > ma200[i-20])           # above a RISING 200d
        reclaim = (cv[i] > ma21[i]) and (cv[i-1] <= ma21[i-1])              # fresh cross back above the 21d
        if uptrend and reclaim: events.append(i)
    if not events: return None
    li = events[-1]; since = int((N - 1) - li)
    if since > LIVE_F: return None                                          # only live reclaims
    w0 = max(0, li - 15)
    depth = min(((lo[j]/ma21[j]-1)*100) for j in range(w0, li+1) if not np.isnan(ma21[j]))  # deepest low below the 21d in the pullback
    reclaim_str = (cv[li]/ma21[li]-1)*100                                   # how far above the 21d it closed
    ext200 = (cv[li]/ma200[li]-1)*100
    above65 = bool(cv[li] > ma65[li]) if not np.isnan(ma65[li]) else False
    ded = _dedup(events, li)
    e = fwd_edge(cv, N, [i for i in ded if i != li])
    detail = _fwd_detail(cv, N, ded, dates, H=FWD_H)
    m20, w20, n = e.get("m20"), e.get("w20"), e["n"]
    samp = min(n, 40) / 40.0; conv = abs((w20 if w20 is not None else 50) - 50) / 50.0
    escore = round(abs(m20 or 0) * samp * (0.5 + 0.5 * conv), 2)
    read = f"uptrend dip reclaimed the 21-day MA — buyable continuation ({'holds the 65d' if above65 else 'below the 65d'}, +{ext200:.0f}% vs 200d)"
    return dict(inst=disp, cls=cls, depth=round(depth, 1), reclaim=round(reclaim_str, 1), ext=round(ext200, 1),
                above65=above65, since=since, fresh=(since <= 1), read=read, trade="long",
                n=n, m5=e.get("m5"), w5=e.get("w5"), m10=e.get("m10"), w10=e.get("w10"),
                m20=m20, w20=w20, escore=escore, href=href, spag=detail)

print("Scanning dip-buy reclaims...")
ROWS = []
def push(disp, sym, cls, href):
    for X in (OP, HI, LO, CL):
        if sym not in X.columns: return
    r = eval_inst(OP[sym].dropna(), HI[sym].dropna(), LO[sym].dropna(), CL[sym].dropna(), disp, cls, href)
    if r: ROWS.append(r)
for t in STOCKS: push(t, t, "Stock", f"ma_stretch.html?t={t}")
for t in ETFS:   push(t, t, "ETF",   f"ma_stretch.html?t={t}")

ROWS.sort(key=lambda r: (r["since"], -(r["escore"] or 0)))
for _i, _r in enumerate(ROWS): _r["_i"] = _i
n_fresh = sum(1 for r in ROWS if r["fresh"])
n_pos = sum(1 for r in ROWS if (r["m20"] or 0) > 0)
med_edge = round(float(np.median([r["m20"] for r in ROWS if r["m20"] is not None])), 2) if ROWS else 0.0
print(f"Dip-buy reclaims: {len(ROWS)}  |  {n_fresh} fresh · {n_pos} positive-edge · median 20d edge {med_edge}%")
for r in ROWS:
    print(f"  {r['inst']:6s} {r['cls']:5s} depth {r['depth']:+5.1f}% reclaim {r['reclaim']:+4.1f}%  {r['since']}d  n{r['n']:>3}  20d {str(r['m20']):>6}/{str(r['w20']):>4}  E{r['escore']}")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "Dip Buy")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; as of {updated} &middot; off the live (delayed) price; the bar confirms at the close</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("Dip Buy — Uptrend Reclaims of the 21-day",
    f"Long candidates that pulled back to the <b>rising 21-day MA</b> and <b>reclaimed</b> it, inside a confirmed <b>200-day uptrend</b> — the textbook "
    f"buy-the-dip continuation, with each name's own forward edge after prior same-context reclaims · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Signal = close crosses back above the 21-day MA (from at/below the prior session) while close > a RISING 200-day MA · "
    "'Depth' = the deepest low below the 21-day during the pullback; 'Reclaim' = close vs the 21-day now · the forward edge is that instrument's history of the "
    "SAME reclaim-in-uptrend (small n = anecdote) · long-only continuation scan · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Live dip-buys", f"{len(ROWS)}", "21d reclaims in an uptrend", "navy"),
    card("🆕 Fresh", f"{n_fresh}", "reclaimed in the last session", "navy"),
    card("Positive edge", f"{n_pos}", "green 20d base rate", "navy"),
    card("Median edge", f"{med_edge:+}%", "20d forward, prior reclaims", "navy"),
])
rows_json = json.dumps(ROWS, separators=(",", ":"))

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Dip Buy</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}}
.wrap{{max-width:1320px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1030px}}
.bar{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;padding:10px 12px}}
.fb{{font-size:11px;font-weight:600;padding:4px 11px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:16px;cursor:pointer}}
.fb:hover{{background:#F0E6D3}} .fbon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.sep{{width:1px;height:20px;background:#E8D5B0;margin:0 4px}}
table.tp{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.tp th{{background:#2C1A0A;color:#F5DEB3;padding:8px 8px;font-size:10px;font-weight:700;cursor:pointer;white-space:nowrap;text-align:right}}
table.tp th.lft{{text-align:left}} table.tp th:hover{{background:#3C2A1A}}
table.tp td{{padding:6px 8px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.tp td.lft{{text-align:left}} table.tp tr[onclick]{{cursor:pointer}} table.tp tr:hover td{{background:#FBF6EC}}
.chico{{font-size:10px;opacity:.7}} .go{{font-weight:700;color:{ACCENT}}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55;max-width:1030px}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">Names in a <b>confirmed 200-day uptrend</b> (price above a <b>rising</b> 200-day MA) that dipped to the <b>21-day MA</b> and just
  <b>reclaimed</b> it — a bought dip / buyable continuation. <b>Depth</b> shows how far the pullback poked below the 21-day; <b>Edge ★</b> is the instrument's own
  forward return after prior same-context reclaims, so "does buying this dip work here" is <b>tested, not assumed</b>. <b>Click any row 📈</b> for the forward-return
  paths + this occurrence live.</div>
  <div class="bar">
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Class:</span>
    <button class="fb fbon" data-cl="all" onclick="setF('cls','all',this)">All</button>
    <button class="fb" data-cl="Stock" onclick="setF('cls','Stock',this)">Stocks</button>
    <button class="fb" data-cl="ETF" onclick="setF('cls','ETF',this)">ETFs</button>
    <span class="sep"></span>
    <button class="fb" id="newbtn" onclick="toggleNew(this)">🆕 Fresh</button>
    <button class="fb" id="edgebtn" onclick="togglePos(this)">✓ Positive edge</button>
    <span id="cnt" style="margin-left:auto;font-size:11px;color:#8B6F47"></span>
  </div>
  <div style="overflow-x:auto"><table class="tp" id="tbl"><thead><tr>
    <th class="lft" onclick="sortT(this)" data-c="0">Instrument</th>
    <th class="lft" onclick="sortT(this)" data-c="1">Class</th>
    <th onclick="sortT(this)" data-c="2">Depth &lt;21d</th>
    <th onclick="sortT(this)" data-c="3">Reclaim</th>
    <th onclick="sortT(this)" data-c="4">+200d</th>
    <th onclick="sortT(this)" data-c="5">Ago</th>
    <th onclick="sortT(this)" data-c="6">n</th>
    <th onclick="sortT(this)" data-c="7">20d med</th>
    <th onclick="sortT(this)" data-c="8">20d win</th>
    <th onclick="sortT(this)" data-c="9">Edge ★</th>
    <th class="lft">→</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
  <div class="note"><b>Dip Buy</b> is a long-only continuation scan: an uptrend name that pulled back to its rising 21-day MA and reclaimed it. <b>Depth</b> is the
  deepest low below the 21-day during the pullback (a shallow dip = a firmer trend); <b>Reclaim</b> is where it closed relative to the 21-day. The <b>Edge ★</b> and
  <b>20d med/win</b> come from that instrument's prior reclaims-in-uptrend — a <b>positive</b> edge means buying this name's dips has historically paid. Small n = anecdote.</div>
</div>
<div id="modal" style="display:none;position:fixed;inset:0;background:rgba(44,26,10,.45);z-index:2000;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)closeDetail()">
  <div style="background:#fff;border-radius:8px;max-width:940px;width:100%;max-height:92vh;overflow:auto;box-shadow:0 14px 44px rgba(0,0,0,.32)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid #E8D5B0;position:sticky;top:0;background:#F0E6D3;z-index:1">
      <div id="mtitle" style="font-size:13px;font-weight:700;color:#2C1A0A"></div>
      <button onclick="closeDetail()" style="border:none;background:none;font-size:22px;line-height:1;cursor:pointer;color:#7A5F45">&times;</button>
    </div>
    <div id="mstats" style="padding:11px 16px 2px;font-size:12.5px;color:#3C2A1A"></div>
    <div id="mchart" style="height:360px;padding:2px 8px"></div>
    <div style="padding:8px 16px 3px;font-size:11px;font-weight:700;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px">Prior reclaims by date (most recent first)</div>
    <div id="mtable" style="padding:0 16px 10px;overflow-x:auto"></div>
    <div style="padding:8px 16px 16px;border-top:1px solid #F0E6D3"><a id="mlink" class="go" href="#">Open in the full research tool &rsaquo;</a></div>
  </div>
</div>
<script>
const R={rows_json}, ACC="{ACCENT}";
const BYID={{}}; R.forEach(r=>BYID[r._i]=r);
let F={{cls:'all',nw:false,pos:false}}, SORT={{c:5,asc:true}};
function c(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function setF(k,v,btn){{F[k]=v;btn.parentNode.querySelectorAll('.fb[data-cl]').forEach(b=>b.classList.remove('fbon'));btn.classList.add('fbon');render();}}
function toggleNew(btn){{F.nw=!F.nw;btn.classList.toggle('fbon',F.nw);render();}}
function togglePos(btn){{F.pos=!F.pos;btn.classList.toggle('fbon',F.pos);render();}}
function render(){{
  let rows=R.filter(r=>(F.cls==='all'||r.cls===F.cls)&&(!F.nw||r.fresh)&&(!F.pos||(r.m20||0)>0));
  const val=(r,cc)=>[r.inst,r.cls,r.depth,r.reclaim,r.ext,r.since,r.n,r.m20,r.w20,r.escore][cc];
  rows.sort((a,b)=>{{let x=val(a,SORT.c),y=val(b,SORT.c);if(typeof x==='string'){{x=x||'';y=y||'';return SORT.asc?x.localeCompare(y):y.localeCompare(x);}}x=(x==null?-1e9:x);y=(y==null?-1e9:y);return SORT.asc?x-y:y-x;}});
  document.getElementById('cnt').textContent=rows.length+' dip-buys'+(F.nw?' · fresh':'')+(F.pos?' · +edge':'');
  let h='';
  rows.forEach(r=>{{
    const nw=r.fresh?'<span style="color:#C0392B;font-weight:800">🆕</span>':(r.since+'d');
    h+='<tr onclick="openDetail('+r._i+')" title="'+r.read+'">'+
      '<td class="lft"><b>'+r.inst+'</b> <span class="chico">📈</span></td>'+
      '<td class="lft">'+r.cls+'</td>'+
      '<td style="color:#B22222;font-weight:600">'+r.depth+'%</td>'+
      '<td style="color:#1B7A43;font-weight:600">+'+r.reclaim+'%</td>'+
      '<td>'+(r.ext>0?'+':'')+r.ext+'%</td>'+
      '<td>'+nw+'</td>'+
      '<td>'+r.n+'</td>'+
      '<td style="font-weight:700;color:'+c(r.m20)+'">'+pf(r.m20)+'</td>'+
      '<td>'+(r.w20==null?'—':r.w20+'%')+'</td>'+
      '<td style="font-weight:800;color:'+ACC+'">'+(r.escore||0).toFixed(1)+'</td>'+
      '<td class="lft"><span class="go">open ›</span></td></tr>';
  }});
  document.getElementById('tb').innerHTML=h||'<tr><td colspan="11" style="text-align:center;color:#8B6F47;padding:24px">No dip-buys match this filter.</td></tr>';
}}
function sortT(th){{const cc=+th.dataset.c;SORT.asc=(SORT.c===cc)?!SORT.asc:(cc===5);SORT.c=cc;render();}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BYID[id], sp=r&&r.spag;
  if(!sp){{location.href=r.href;return;}}
  document.getElementById('mtitle').innerHTML='<b>'+r.inst+'</b> &mdash; 🪤 Dip bought (21d reclaim in uptrend) &middot; '+sp.n+' prior';
  const md=sp.med[sp.med.length-1], md10=sp.med[10], md5=sp.med[5];
  const lv=sp.live||[], lday=lv.length-1, lret=lv.length?lv[lv.length-1]:null;
  let livetxt='';
  if(lv.length>1){{const mAt=sp.med[lday];livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">'+pf(lret)+' at session '+lday+'</b>'+(mAt!=null?' (median '+pf(mAt)+' by now)':'');}}
  else if(lv.length===1){{livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">reclaimed '+(sp.live_date||'now')+'</b> — path builds from here.';}}
  document.getElementById('mstats').innerHTML='<i>'+r.read+'.</i><br>Median forward &mdash; <b>5d</b> '+pf(md5)+' &middot; <b>10d</b> '+pf(md10)+' &middot; <b>20d</b> <b style="color:'+c(md)+'">'+pf(md)+'</b>. '+(r.w20==null?'':'<b>'+r.w20+'%</b> of prior reclaims positive at 20d.')+livetxt;
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.9}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(27,122,67,0.08)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',line:{{color:'{ACCENT}',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  if(lv.length){{tr.push({{x:lv.map((_,i)=>i),y:lv,type:'scatter',mode:'lines+markers',line:{{color:'#B8860B',width:3.5}},marker:{{size:6,color:'#B8860B'}},hovertemplate:'live · session %{{x}} · %{{y}}%<extra></extra>',showlegend:false}});}}
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Gold = this occurrence · dashed = median of prior reclaims · 1–20 sessions',font:{{size:11.5}}}},
    xaxis:{{title:'Sessions after the reclaim',gridcolor:'#E8D5B0',range:[0,{FWD_H}],zeroline:false}},
    yaxis:{{title:'Return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]}},{{displayModeBar:false,responsive:true}});
  let th='<table style="width:100%;border-collapse:collapse;font-size:11.5px"><thead><tr style="background:#2C1A0A;color:#F5DEB3"><th style="text-align:left;padding:5px 8px">Reclaim</th><th style="text-align:right;padding:5px 8px">+5d</th><th style="text-align:right;padding:5px 8px">+10d</th><th style="text-align:right;padding:5px 8px">+21d</th></tr></thead><tbody>';
  sp.inst.forEach(row=>{{th+='<tr><td style="padding:4px 8px;border-bottom:1px solid #F0E6D3">'+row.d+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+c(row.f5)+'">'+pf(row.f5)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+c(row.f10)+'">'+pf(row.f10)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;font-weight:700;color:'+c(row.f21)+'">'+pf(row.f21)+'</td></tr>';}});
  document.getElementById('mtable').innerHTML=th+'</tbody></table>';
  document.getElementById('mlink').href=r.href;
  document.getElementById('modal').style.display='flex';
}}
document.addEventListener('keydown',e=>{{if(e.key==='Escape')closeDetail();}});
render();
</script>
{chrome_ftr}
</body></html>"""

out = WEB / "dip_buy.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}")
