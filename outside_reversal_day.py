"""
Daily Outside-Reversal → New 65-Day High/Low
============================================
Across every research single-name (indexes, mega-caps, ETFs), flag the assets
whose most recent DAILY bar is an outside reversal that ALSO closes at a fresh
65-day extreme — a reversal bar and a momentum breakout in one:
    outside day = day high > prior day high AND day low < prior day low
    BULLISH     = closes ABOVE the prior day's HIGH  AND at a new 65-day HIGH
    BEARISH     = closes BELOW the prior day's LOW    AND at a new 65-day LOW
— and, for each, the instrument's own forward-return edge over the next 1–20
sessions after prior occurrences of the same signal. Click any row for the
forward-return paths + the live occurrence through today.
Data: yfinance daily OHLC (shared touch_universe cache). Output: web/outside_reversal_day.html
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
ACCENT = "#2D6A9F"
HB = 65               # the range window for the new high/low close
FWD_H = 20            # forward daily sessions
LIVE_WIN = 8          # a signal is "live" if its bar is within this many sessions of today
DEDUP = 5             # collapse a run of adjacent signals into one event

INDEXES = [("SPX","^GSPC"),("NDX","^NDX"),("RTY","^RUT"),("DJIA","^DJI"),
           ("MID","^MID"),("RUA","^RUA"),("OEX","^OEX")]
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
syms = sorted(set(s for _, s in INDEXES) | set(STOCKS) | set(ETFS))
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


def eval_ord(o, h, l, c, disp, cls, href):
    df = pd.concat([o, h, l, c], axis=1).dropna()
    df.columns = ["O", "H", "L", "C"]
    if len(df) < 200:
        return None
    di = df.index; N = len(df); cv = df["C"].values
    H, L, C = df["H"], df["L"], df["C"]
    outside = (H > H.shift(1)) & (L < L.shift(1))
    hi65 = C >= C.rolling(HB).max()                          # close = new 65-day high
    lo65 = C <= C.rolling(HB).min()                          # close = new 65-day low
    bull = (outside & (C > H.shift(1)) & hi65).fillna(False).values
    bear = (outside & (C < L.shift(1)) & lo65).fillna(False).values
    bull_idx = [i for i in range(N) if bull[i]]
    bear_idx = [i for i in range(N) if bear[i]]
    if not bull_idx and not bear_idx:
        return None
    last_bull = bull_idx[-1] if bull_idx else -1
    last_bear = bear_idx[-1] if bear_idx else -1
    li = max(last_bull, last_bear)
    if (N - 1) - li > LIVE_WIN:                              # no recent signal → skip
        return None
    typ = "Bullish" if last_bull > last_bear else "Bearish"
    idxs = bull_idx if typ == "Bullish" else bear_idx
    ded, last = [], -10**9                                   # dedup adjacent same-type signals
    for i in idxs:
        if i - last >= DEDUP: ded.append(i); last = i
    if li not in ded:
        ded = sorted(set(ded + [li]))
    since = int((N - 1) - li)
    dates = [d.strftime("%Y-%m-%d") for d in di]
    e = fwd_edge(cv, N, [i for i in ded if i != li])         # edge from PRIOR occurrences
    detail = _fwd_detail(cv, N, ded, dates, H=FWD_H)         # spaghetti + live occurrence (li)
    m20, w20, n = e.get("m20"), e.get("w20"), e["n"]
    samp = min(n, 40) / 40.0
    conv = abs((w20 if w20 is not None else 50) - 50) / 50.0
    escore = round(abs(m20 or 0) * samp * (0.5 + 0.5 * conv), 2)
    trade = "long" if (m20 or 0) > 0 else ("short" if (m20 or 0) < 0 else "")
    return dict(inst=disp, cls=cls, type=typ, since=since, fresh=(since == 0),
                n=n, m5=e.get("m5"), w5=e.get("w5"), m10=e.get("m10"), w10=e.get("w10"),
                m20=m20, w20=w20, trade=trade, escore=escore, href=href, spag=detail)


print("Scanning daily outside reversals to a 65-day extreme...")
ROWS = []
def push(disp, sym, cls, href):
    for X in (OP, HI, LO, CL):
        if sym not in X.columns:
            return
    r = eval_ord(OP[sym].dropna(), HI[sym].dropna(), LO[sym].dropna(), CL[sym].dropna(), disp, cls, href)
    if r: ROWS.append(r)
for code, sym in INDEXES: push(code, sym, "Index", f"ma_stretch.html?t={code}")
for t in STOCKS: push(t, t, "Stock", f"ma_stretch.html?t={t}")
for t in ETFS: push(t, t, "ETF", f"ma_stretch.html?t={t}")

ROWS.sort(key=lambda r: (r["since"], -(r["escore"] or 0)))   # most recent first, then edge
for _i, _r in enumerate(ROWS): _r["_i"] = _i
n_bull = sum(1 for r in ROWS if r["type"] == "Bullish"); n_bear = len(ROWS) - n_bull
n_new = sum(1 for r in ROWS if r["fresh"])
print(f"Outside-day 65d extremes live: {len(ROWS)}  |  {n_bull} bullish / {n_bear} bearish  |  {n_new} today")
for r in ROWS:
    print(f"  {r['inst']:6s} {r['type']:8s} {r['since']}d ago  n{r['n']:>3}  20d {str(r['m20']):>6} / {str(r['w20']):>4}  trade {r['trade']}")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "Outside-Day 65d")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; as of {updated} &middot; off the live (delayed) price; the bar confirms at the close</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("Daily Outside-Reversal → New 65-Day High/Low",
    f"Every research name whose latest <b>daily</b> bar is an outside reversal that also closes at a fresh <b>65-day extreme</b> — "
    f"a reversal bar and a ~3-month breakout in one · with the forward-return edge over the next 1–20 sessions · "
    f"Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Outside day = day high &gt; prior high AND day low &lt; prior low · <b>bullish</b> CLOSES ABOVE the prior day's HIGH "
    "and at a new 65-day high · <b>bearish</b> CLOSES BELOW the prior day's LOW and at a new 65-day low · forward returns over the next 1–20 daily "
    "sessions from the signal close · Trade direction comes from the edge, not the label · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Live signals", f"{len(ROWS)}", f"latest bar, ≤{LIVE_WIN} sessions ago", "navy"),
    card("▲ Bullish / ▼ Bearish", f"{n_bull} / {n_bear}", "outside-day → 65d high / low", "navy"),
    card("🆕 Today", f"{n_new}", "fired on the latest session", "navy"),
    card("Forward window", "1–20 sessions", "daily, from the signal close", "navy"),
])
rows_json = json.dumps(ROWS, separators=(",", ":"))

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Daily Outside-Reversal → 65-Day Extreme</title>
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
.wrap{{max-width:1300px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}}
.bar{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;padding:10px 12px}}
.fb{{font-size:11px;font-weight:600;padding:4px 11px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:16px;cursor:pointer}}
.fb:hover{{background:#F0E6D3}} .fbon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.sep{{width:1px;height:20px;background:#E8D5B0;margin:0 4px}}
table.tp{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.tp th{{background:#2C1A0A;color:#F5DEB3;padding:8px 8px;font-size:10px;font-weight:700;cursor:pointer;white-space:nowrap;text-align:right}}
table.tp th.lft{{text-align:left}} table.tp th:hover{{background:#3C2A1A}}
table.tp td{{padding:6px 8px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.tp td.lft{{text-align:left}} table.tp tr[onclick]{{cursor:pointer}} table.tp tr:hover td{{background:#FBF6EC}}
.pill{{font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:10px;white-space:nowrap}}
.bullp{{background:#E4F2E9;color:#1B7A43}} .bearp{{background:#FBE9E7;color:#B22222}}
.go{{font-weight:700;color:{ACCENT}}} .up{{color:#1B7A43}} .dn{{color:#B22222}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55}}
.chico{{font-size:10px;opacity:.7}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">A <b>daily outside reversal</b> engulfs the prior day's range — a <b>higher high and a lower low</b> — and closes <b>beyond it</b>
  (<b>▲ bullish</b> above the prior day's high, <b>▼ bearish</b> below the prior day's low). This scanner adds a momentum filter: the close must also be a
  <b>new 65-day extreme</b> — a fresh ~3-month high (bullish) or low (bearish). That pairs a violent reversal bar with a genuine breakout of the trailing
  range. Each row shows the instrument's own <b>forward-return edge over the next 1–20 sessions</b> after prior identical signals, and <b>Trade</b> takes its
  direction from the edge — a breakout the data says exhausts reads ▼ Short. <b>Click any row 📈</b> for the forward-return paths + this occurrence live.</div>
  <div class="bar">
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Pattern:</span>
    <button class="fb fbon" data-t="all" onclick="setF('type','all',this)">All</button>
    <button class="fb" data-t="Bullish" onclick="setF('type','Bullish',this)">▲ Bullish → 65d high</button>
    <button class="fb" data-t="Bearish" onclick="setF('type','Bearish',this)">▼ Bearish → 65d low</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Class:</span>
    <button class="fb fbon" data-c="all" onclick="setF('cls','all',this)">All</button>
    <button class="fb" data-c="single" onclick="setF('cls','single',this)">Stocks/Index</button>
    <button class="fb" data-c="ETF" onclick="setF('cls','ETF',this)">ETFs</button>
    <span class="sep"></span>
    <button class="fb" id="newbtn" onclick="toggleNew(this)">🆕 Today</button>
    <span id="cnt" style="margin-left:auto;font-size:11px;color:#8B6F47"></span>
  </div>
  <div style="overflow-x:auto"><table class="tp" id="tbl"><thead><tr>
    <th class="lft" onclick="sortT(this)" data-c="0">Instrument</th>
    <th class="lft" onclick="sortT(this)" data-c="1">Class</th>
    <th class="lft" onclick="sortT(this)" data-c="2">Pattern</th>
    <th onclick="sortT(this)" data-c="3">Days ago</th>
    <th class="lft" onclick="sortT(this)" data-c="4">Trade</th>
    <th onclick="sortT(this)" data-c="5">n</th>
    <th onclick="sortT(this)" data-c="6">5d med</th>
    <th onclick="sortT(this)" data-c="7">10d med</th>
    <th onclick="sortT(this)" data-c="8">20d med</th>
    <th onclick="sortT(this)" data-c="9">20d win</th>
    <th onclick="sortT(this)" data-c="10">Edge ★</th>
    <th class="lft">→</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
  <div class="note"><b>Days ago</b> = trading sessions since the signal close (0 = today). <b>n</b> = prior occurrences of the same signal on that name (deduped);
  small n = anecdote. The edge is that instrument's own history after the identical daily signal, over 1–20 sessions. Click a row for the forward-return
  spaghetti + the by-date instance table + the live occurrence line.</div>
</div>
<div id="modal" style="display:none;position:fixed;inset:0;background:rgba(44,26,10,.45);z-index:2000;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)closeDetail()">
  <div style="background:#fff;border-radius:8px;max-width:940px;width:100%;max-height:92vh;overflow:auto;box-shadow:0 14px 44px rgba(0,0,0,.32)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid #E8D5B0;position:sticky;top:0;background:#F0E6D3;z-index:1">
      <div id="mtitle" style="font-size:13px;font-weight:700;color:#2C1A0A"></div>
      <button onclick="closeDetail()" style="border:none;background:none;font-size:22px;line-height:1;cursor:pointer;color:#7A5F45">&times;</button>
    </div>
    <div id="mstats" style="padding:11px 16px 2px;font-size:12.5px;color:#3C2A1A"></div>
    <div id="mchart" style="height:360px;padding:2px 8px"></div>
    <div style="padding:8px 16px 3px;font-size:11px;font-weight:700;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px">Prior occurrences by date (most recent first)</div>
    <div id="mtable" style="padding:0 16px 10px;overflow-x:auto"></div>
    <div style="padding:8px 16px 16px;border-top:1px solid #F0E6D3"><a id="mlink" class="go" href="#">Open in the full research tool &rsaquo;</a></div>
  </div>
</div>
<script>
const R={rows_json}, ACC="{ACCENT}";
const BYID={{}}; R.forEach(r=>BYID[r._i]=r);
let F={{type:'all',cls:'all',nw:false}}, SORT={{c:3,asc:true}};
function c(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function setF(k,v,btn){{F[k]=v;btn.parentNode.querySelectorAll('.fb[data-'+(k==='type'?'t':'c')+']').forEach(b=>b.classList.remove('fbon'));btn.classList.add('fbon');render();}}
function toggleNew(btn){{F.nw=!F.nw;btn.classList.toggle('fbon',F.nw);render();}}
function render(){{
  let rows=R.filter(r=>(F.type==='all'||r.type===F.type)&&(F.cls==='all'||(F.cls==='ETF'?r.cls==='ETF':r.cls!=='ETF'))&&(!F.nw||r.fresh));
  const val=(r,cc)=>[r.inst,r.cls,r.type,r.since,r.trade,r.n,r.m5,r.m10,r.m20,r.w20,r.escore][cc];
  rows.sort((a,b)=>{{let x=val(a,SORT.c),y=val(b,SORT.c);if(typeof x==='string'){{x=x||'';y=y||'';return SORT.asc?x.localeCompare(y):y.localeCompare(x);}}x=(x==null?-1e9:x);y=(y==null?-1e9:y);return SORT.asc?x-y:y-x;}});
  document.getElementById('cnt').textContent=rows.length+' signals'+(F.nw?' · today':'');
  let h='';
  rows.forEach(r=>{{
    const pat=r.type==='Bullish'?'<span class="pill bullp">▲ Bull → 65d hi</span>':'<span class="pill bearp">▼ Bear → 65d lo</span>';
    const td=r.trade==='long'?'<span style="color:#00875A;font-weight:700">▲ Long</span>':(r.trade==='short'?'<span style="color:#C0392B;font-weight:700">▼ Short</span>':'—');
    const nw=r.fresh?'<span style="color:#C0392B;font-weight:800">🆕</span>':(r.since+'d');
    h+='<tr onclick="openDetail('+r._i+')">'+
      '<td class="lft"><b>'+r.inst+'</b> <span class="chico">📈</span></td>'+
      '<td class="lft">'+r.cls+'</td>'+
      '<td class="lft">'+pat+'</td>'+
      '<td>'+nw+'</td>'+
      '<td class="lft">'+td+' <span style="color:#8B6F47;font-size:10px">'+(r.w20==null?'':r.w20+'% wr')+'</span></td>'+
      '<td>'+r.n+'</td>'+
      '<td style="color:'+c(r.m5)+'">'+pf(r.m5)+'</td>'+
      '<td style="color:'+c(r.m10)+'">'+pf(r.m10)+'</td>'+
      '<td style="font-weight:700;color:'+c(r.m20)+'">'+pf(r.m20)+'</td>'+
      '<td>'+(r.w20==null?'—':r.w20+'%')+'</td>'+
      '<td style="font-weight:800;color:'+ACC+'">'+(r.escore||0).toFixed(1)+'</td>'+
      '<td class="lft"><span class="go">open ›</span></td></tr>';
  }});
  document.getElementById('tb').innerHTML=h||'<tr><td colspan="12" style="text-align:center;color:#8B6F47;padding:24px">No signals match this filter.</td></tr>';
}}
function sortT(th){{const cc=+th.dataset.c;SORT.asc=(SORT.c===cc)?!SORT.asc:(cc===3);SORT.c=cc;render();}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BYID[id], sp=r&&r.spag;
  if(!sp){{location.href=r.href;return;}}
  const dirtxt=r.trade==='long'?'▲ Long':(r.trade==='short'?'▼ Short':'—');
  const patn=r.type==='Bullish'?'bullish outside → 65-day high':'bearish outside → 65-day low';
  document.getElementById('mtitle').innerHTML='<b>'+r.inst+'</b> &mdash; '+patn+' &middot; forward returns from '+sp.n+' prior occurrences';
  const md=sp.med[sp.med.length-1], md10=sp.med[10], md5=sp.med[5];
  const lv=sp.live||[], lday=lv.length-1, lret=lv.length?lv[lv.length-1]:null;
  let livetxt='';
  if(lv.length>1){{const mAt=sp.med[lday];livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">'+pf(lret)+' at session '+lday+'</b>'+(mAt!=null?' (median '+pf(mAt)+' by now)':'');}}
  else if(lv.length===1){{livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">signalled '+(sp.live_date||'today')+'</b> — path builds from here.';}}
  document.getElementById('mstats').innerHTML='Median forward return &mdash; <b>5d</b> '+pf(md5)+' &middot; <b>10d</b> '+pf(md10)+' &middot; <b>20d</b> <b style="color:'+c(md)+'">'+pf(md)+'</b>. Trade from edge: <b style="color:'+c(r.trade==='short'?-1:1)+'">'+dirtxt+'</b>'+(r.w20==null?'':' ('+r.w20+'% of occurrences positive at 20 sessions)')+'.'+livetxt;
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.9}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(45,106,159,0.08)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',line:{{color:'{ACCENT}',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  if(lv.length){{tr.push({{x:lv.map((_,i)=>i),y:lv,type:'scatter',mode:'lines+markers',line:{{color:'#B8860B',width:3.5}},marker:{{size:6,color:'#B8860B'}},hovertemplate:'live · session %{{x}} · %{{y}}%<extra></extra>',showlegend:false}});}}
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Gold = this occurrence through today · dashed = median of prior occurrences · 1–20 sessions',font:{{size:11.5}}}},
    xaxis:{{title:'Sessions after the signal',gridcolor:'#E8D5B0',range:[0,{FWD_H}],zeroline:false}},
    yaxis:{{title:'Return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]}},{{displayModeBar:false,responsive:true}});
  let th='<table style="width:100%;border-collapse:collapse;font-size:11.5px"><thead><tr style="background:#2C1A0A;color:#F5DEB3"><th style="text-align:left;padding:5px 8px">Signal day</th><th style="text-align:right;padding:5px 8px">+5d</th><th style="text-align:right;padding:5px 8px">+10d</th><th style="text-align:right;padding:5px 8px">+21d</th></tr></thead><tbody>';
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
</body></html>"""

out = WEB / "outside_reversal_day.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)  ·  {len(ROWS)} live signals")
