"""
65-Day "Touch & Go" — pullback-to-the-rising-65d buy setup
==========================================================
Strong assets (65-day MA rising and above the 200-day) that just pulled back to
their 65-day MA and are turning back up. Two variants:

  • Touch & hold   — the session LOW reached (or pierced) the rising 65d but the
                     CLOSE finished at/above it (a defended touch).
  • Break & reclaim — CLOSE was below the 65d for 1-2 sessions, then reclaimed it.

Fires when either happened in the last few sessions. Each row carries the
instrument's own forward-return edge after prior touch-and-go events, and clicking
opens the forward-return spaghetti + an instance-by-date table.
Data: yfinance daily adjusted OHLC.  Outputs: web/touch_go.html
"""
import sys, json, os
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date,
                              _fwd_detail, _dedup_idx, _scan_fetch, _write_candidates)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"
TOUCH_BAND = 0.005       # low within 0.5% of (or below) the 65d = a "touch"
APPROACH_BAND = 0.035    # close within 3.5% above the rising 65d & pulling in = "watch"
LIVE_WIN = 3             # event within last N sessions = live
FWD_H = (3, 5, 10, 21)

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
CL = _field(raw, "Close")
LO = _field(raw, "Low")
asof = CL["SPY"].dropna().index[-1] if "SPY" in CL.columns else CL.dropna(how="all").index[-1]
print(f"Fetched {len(syms)} symbols, asof {asof.date()}")

def fwd_edge(cv, N, idxs):
    idxs = [i for i in idxs if i < N - 1 - max(FWD_H)]
    out = {"n": len(idxs)}
    for h in FWD_H:
        fr = np.array([cv[i+h]/cv[i]-1 for i in idxs if i+h < N])
        out[f"m{h}"] = round(float(np.median(fr))*100, 2) if len(fr) else None
        out[f"w{h}"] = int(round(float((fr > 0).mean())*100)) if len(fr) else None
    return out

def eval_touch(close, low, disp, cls, href):
    df = pd.concat([close, low], axis=1).dropna()
    if len(df) < 300: return None
    c = df.iloc[:, 0]; lo = df.iloc[:, 1]
    cv = c.values; lov = lo.values; N = len(cv)
    sma65 = c.rolling(65).mean(); sma200 = c.rolling(200).mean()
    s65 = sma65.values; s200 = sma200.values
    rising = sma65 > sma65.shift(10)
    ctx = (rising.values) & (s65 > s200) & ~np.isnan(s200)     # rising 65d above the 200d
    d = cv / s65 - 1                                            # close distance from 65d
    ld = lov / s65 - 1                                          # low distance from 65d
    touch, reclaim = [], []
    for i in range(3, N):
        if not ctx[i] or np.isnan(d[i]): continue
        # touch & hold: low reached/pierced the 65d, close held at/above, came from above
        if ld[i] <= TOUCH_BAND and d[i] >= 0 and d[i-1] > 0:
            touch.append(i)
        # break & reclaim: close back above after 1-2 sessions below the 65d
        if d[i] > 0 and d[i-1] < 0:
            run = 0; j = i - 1
            while j >= 0 and d[j] < 0:
                run += 1; j -= 1
            if 1 <= run <= 2 and (j < 0 or d[j] > 0):
                reclaim.append(i)
    events = _dedup_idx(sorted(set(touch + reclaim)), 5)
    if not events: return None                     # need touch-and-go history for the edge
    dates = [dd.strftime("%Y-%m-%d") for dd in c.index]
    last_ev = events[-1]
    live = (N - 1 - last_ev) <= LIVE_WIN
    dist_now = float(d[-1])
    # live setup, else "watch" if strong & approaching the rising 65d from above
    if live:
        since = int(N - 1 - last_ev)
        setup = "Touch" if last_ev in touch else "Reclaim"
        watch = False
    elif bool(ctx[-1]) and 0 < dist_now <= APPROACH_BAND and dist_now < d[-6]:
        since = None; setup = "Watch"; watch = True
    else:
        return None
    e = fwd_edge(cv, N, events)
    detail = _fwd_detail(cv, N, events, dates)
    m21, w21, n = e.get("m21"), e.get("w21"), e["n"]
    samp = min(n, 50) / 50.0; conv = abs((w21 if w21 is not None else 50) - 50) / 50.0
    escore = round(abs(m21 or 0) * samp * (0.5 + 0.5 * conv), 2)
    trade = "long" if (m21 or 0) > 0 else ("short" if (m21 or 0) < 0 else "")
    _ret = np.diff(cv) / cv[:-1]
    _vol = float(np.nanstd(_ret[-21:])) if len(_ret) >= 21 else 0.0
    return dict(inst=disp, cls=cls, setup=setup, watch=watch, since=since,
                fresh=(since == 0), dist65=round(dist_now*100, 1), n=n,
                m3=e.get("m3"), w3=e.get("w3"), m5=e.get("m5"), w5=e.get("w5"),
                m10=e.get("m10"), w10=e.get("w10"), m21=m21, w21=w21,
                trade=trade, escore=escore, href=href, spag=detail,
                px=round(float(cv[-1]), 4), vol=round(_vol, 5))

print("Scanning for touch-and-go setups...")
ROWS = []
def push(code, sym, cls, href):
    if sym not in CL.columns or sym not in LO.columns: return
    r = eval_touch(CL[sym].dropna(), LO[sym].dropna(), code, cls, href)
    if r: ROWS.append(r)
for code, sym in INDEXES: push(code, sym, "Index", f"ma_stretch.html?t={code}")
for t in STOCKS: push(t, t, "Stock", f"ma_stretch.html?t={t}")
for t in ETFS: push(t, t, "ETF", f"ma_stretch.html?t={t}")

ROWS.sort(key=lambda r: -((r["escore"] or 0) + (1.0 if not r["watch"] else 0)))   # live above watch
for _i, _r in enumerate(ROWS): _r["_i"] = _i
n_watch = sum(1 for r in ROWS if r["watch"]); n_live = len(ROWS) - n_watch
n_touch = sum(1 for r in ROWS if r["setup"] == "Touch"); n_recl = sum(1 for r in ROWS if r["setup"] == "Reclaim")
n_new = sum(1 for r in ROWS if r["fresh"])
print(f"Touch & Go: {len(ROWS)}  |  {n_live} live ({n_touch} touch / {n_recl} reclaim) · {n_watch} approaching  |  {n_new} new today")

_write_candidates("touch", [dict(
    inst=r["inst"], cls=r["cls"], trade=r["trade"], signal=f'65d {r["setup"]} · {r["dist65"]:+.1f}% vs 65d',
    n=r["n"], m5=r.get("m5"), w5=r.get("w5"), m21=r["m21"], w21=r["w21"], escore=r["escore"],
    px=r["px"], vol=r["vol"], href=r["href"], fresh=r["fresh"], spag=r["spag"])
    for r in ROWS if not r["watch"] and r["trade"] and (r["n"] or 0) >= 4 and (r["escore"] or 0) > 0])

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "65d Touch & Go")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; as of {updated} &middot; computed off the live (delayed) price; signals confirm at the close</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("65-Day Touch &amp; Go — Pullback-to-the-Rising-65d Buy Setup",
    f"Strong names (65d rising &amp; above the 200d) that just touched &amp; held, or briefly broke &amp; reclaimed, "
    f"their 65-day MA · with the forward-return edge after prior setups · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Touch = session low reached the rising 65d but close held at/above it · "
    "Reclaim = close back above after 1-2 sessions below · uptrend = 65d rising &amp; above the 200d · "
    "Edge = median/win forward return after prior touch-and-go events · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Live setups", f"{n_live}", f"touched/reclaimed ≤{LIVE_WIN}d ago", "navy"),
    card("👀 Approaching", f"{n_watch}", "nearing the 65d (watch)", "navy"),
    card("Touch / Reclaim", f"{n_touch} / {n_recl}", "held the 65d / reclaimed it", "navy"),
    card("🆕 New today", f"{n_new}", "fired on the latest session", "navy"),
])
rows_json = json.dumps(ROWS, separators=(",", ":"))

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — 65-Day Touch &amp; Go</title>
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
.bar{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;padding:10px 12px}}
.fb{{font-size:11px;font-weight:600;padding:4px 11px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:16px;cursor:pointer}}
.fb:hover{{background:#F0E6D3}} .fbon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.sep{{width:1px;height:20px;background:#E8D5B0;margin:0 4px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}}
table.tp{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.tp th{{background:#2C1A0A;color:#F5DEB3;padding:8px 8px;font-size:10px;font-weight:700;cursor:pointer;white-space:nowrap;text-align:right;position:sticky;top:0}}
table.tp th.lft{{text-align:left}} table.tp th:hover{{background:#3C2A1A}}
table.tp td{{padding:6px 8px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.tp td.lft{{text-align:left}} table.tp tr:hover td{{background:#FBF6EC}}
.pill{{font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:10px;white-space:nowrap}}
.go{{font-weight:700;color:{ACCENT}}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">Strong names in a genuine uptrend (<b>65-day rising and above the 200-day</b>) that just pulled back to their 65-day MA. <b>Touch</b> = the session low reached the rising 65d but the close <i>held</i> at/above it (a defended touch); <b>Reclaim</b> = the close was below the 65d for 1-2 sessions and just closed back above. Each row carries the instrument's own <b>forward-return edge after prior touch-and-go events</b> (median &amp; win at 3/5/10/21 sessions — the "sharp rally" horizons), and the <b>Trade</b> direction comes from that edge. <b>👀 Approaching</b> names — strong, pulling toward a rising 65d (within {int(APPROACH_BAND*100)}% above and closing in) but not yet touched — are included as a <b>watch list</b>: their edge and paths show what history says <i>if</i> the touch completes. Default-sorted by Edge (live setups first); <b>click a row</b> for the forward-return paths from every prior setup + a date-by-date table.</div>
  <div class="bar">
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Setup:</span>
    <button class="fb fbon" data-s="all" onclick="setF('setup','all',this)">All</button>
    <button class="fb" data-s="live" onclick="setF('setup','live',this)">● Live setups</button>
    <button class="fb" data-s="Touch" onclick="setF('setup','Touch',this)">✋ Touch &amp; hold</button>
    <button class="fb" data-s="Reclaim" onclick="setF('setup','Reclaim',this)">↗ Break &amp; reclaim</button>
    <button class="fb" data-s="Watch" onclick="setF('setup','Watch',this)">👀 Approaching</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Class:</span>
    <button class="fb fbon" data-c="all" onclick="setF('cls','all',this)">All</button>
    <button class="fb" data-c="single" onclick="setF('cls','single',this)">Stocks/Index</button>
    <button class="fb" data-c="ETF" onclick="setF('cls','ETF',this)">ETFs</button>
    <span class="sep"></span>
    <button class="fb" id="newbtn" onclick="toggleNew(this)">🆕 New today</button>
    <span id="cnt" style="margin-left:auto;font-size:11px;color:#8B6F47"></span>
  </div>
  <div style="overflow-x:auto"><table class="tp" id="tbl"><thead><tr>
    <th class="lft" onclick="sortT(this)" data-c="0">Instrument</th>
    <th class="lft" onclick="sortT(this)" data-c="1">Class</th>
    <th class="lft" onclick="sortT(this)" data-c="2">Setup</th>
    <th onclick="sortT(this)" data-c="3">Days ago</th>
    <th onclick="sortT(this)" data-c="4">Dist 65d</th>
    <th class="lft" onclick="sortT(this)" data-c="5">Trade</th>
    <th onclick="sortT(this)" data-c="6">n</th>
    <th onclick="sortT(this)" data-c="7">5d med</th>
    <th onclick="sortT(this)" data-c="8">5d win</th>
    <th onclick="sortT(this)" data-c="9">10d med</th>
    <th onclick="sortT(this)" data-c="10">21d med</th>
    <th onclick="sortT(this)" data-c="11">Edge ★</th>
    <th class="lft">→</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
  <div class="note">Only names with the 65d <b>rising and above the 200d</b> qualify (a real uptrend). A setup is "live" when the touch/reclaim fired within the last {LIVE_WIN} sessions. <b>Dist 65d</b> = today's close vs the 65-day MA. The edge is that instrument's own history after prior touch-and-go events (deduped to non-overlapping); n = prior setups, small n = anecdote. Click a row for the forward-return spaghetti + the by-date instance table.</div>
</div>
<div id="modal" style="display:none;position:fixed;inset:0;background:rgba(44,26,10,.45);z-index:2000;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)closeDetail()">
  <div style="background:#fff;border-radius:8px;max-width:940px;width:100%;max-height:92vh;overflow:auto;box-shadow:0 14px 44px rgba(0,0,0,.32)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid #E8D5B0;position:sticky;top:0;background:#F0E6D3;z-index:1">
      <div id="mtitle" style="font-size:13px;font-weight:700;color:#2C1A0A"></div>
      <button onclick="closeDetail()" style="border:none;background:none;font-size:22px;line-height:1;cursor:pointer;color:#7A5F45">&times;</button>
    </div>
    <div id="mstats" style="padding:11px 16px 2px;font-size:12.5px;color:#3C2A1A"></div>
    <div id="mchart" style="height:360px;padding:2px 8px"></div>
    <div style="padding:8px 16px 3px;font-size:11px;font-weight:700;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px">Prior touch-and-go events by date (most recent first)</div>
    <div id="mtable" style="padding:0 16px 10px;overflow-x:auto"></div>
    <div style="padding:8px 16px 16px;border-top:1px solid #F0E6D3"><a id="mlink" class="go" href="#">Open in the full research tool &rsaquo;</a></div>
  </div>
</div>
<script>
const R={rows_json}, ACC="{ACCENT}";
const BYID={{}}; R.forEach(r=>BYID[r._i]=r);
let F={{setup:'all',cls:'all',nw:false}}, SORT={{c:11,asc:false}};
const clsColor={{Index:'#2D6A9F',Stock:'#6554C0',ETF:'#B26A00'}};
function setF(k,v,btn){{F[k]=v;btn.parentNode.querySelectorAll('.fb[data-'+(k==='setup'?'s':'c')+']').forEach(b=>b.classList.remove('fbon'));btn.classList.add('fbon');render();}}
function toggleNew(btn){{F.nw=!F.nw;btn.classList.toggle('fbon',F.nw);render();}}
function _cc(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function render(){{
  let rows=R.filter(r=>(F.setup==='all'||(F.setup==='live'?!r.watch:r.setup===F.setup))&&(F.cls==='all'||(F.cls==='ETF'?r.cls==='ETF':r.cls!=='ETF'))&&(!F.nw||r.fresh));
  const val=(r,c)=>[r.inst,r.cls,r.setup,(r.since==null?999:r.since),r.dist65,r.trade,r.n,r.m5,r.w5,r.m10,r.m21,r.escore][c];
  rows.sort((a,b)=>{{let x=val(a,SORT.c),y=val(b,SORT.c);if(typeof x==='string'){{x=x||'';y=y||'';return SORT.asc?x.localeCompare(y):y.localeCompare(x);}}x=(x==null?-1e9:x);y=(y==null?-1e9:y);return SORT.asc?x-y:y-x;}});
  document.getElementById('cnt').textContent=rows.length+' names';
  let h='';
  rows.forEach(r=>{{
    const cc=clsColor[r.cls]||'#7A5F45';
    const nw=r.watch?'<span style="color:#8B6F47">watch</span>':(r.fresh?'<span style="color:#C0392B;font-weight:800">🆕</span>':('<span style="color:#B39B78">'+r.since+'d</span>'));
    const su=r.setup==='Touch'?'<span style="color:#1F7A5A;font-weight:700">✋ Touch</span>':(r.setup==='Reclaim'?'<span style="color:#B8860B;font-weight:700">↗ Reclaim</span>':'<span style="color:#6554C0;font-weight:700">👀 Approaching</span>');
    const td=r.trade==='long'?'<span style="color:#00875A;font-weight:700">▲ Long</span>':(r.trade==='short'?'<span style="color:#C0392B;font-weight:700">▼ Short</span>':'—');
    h+='<tr onclick="openDetail('+r._i+')" style="cursor:pointer">'+
      '<td class="lft"><b>'+r.inst+'</b></td>'+
      '<td class="lft"><span class="pill" style="background:'+cc+'1A;color:'+cc+'">'+r.cls+'</span></td>'+
      '<td class="lft">'+su+'</td>'+
      '<td>'+nw+'</td>'+
      '<td style="color:'+_cc(r.dist65)+'">'+(r.dist65>0?'+':'')+r.dist65+'%</td>'+
      '<td class="lft">'+td+' <span style="color:#8B6F47;font-size:10px">'+(r.w21==null?'':r.w21+'% wr')+'</span></td>'+
      '<td>'+r.n+'</td>'+
      '<td style="font-weight:700;color:'+_cc(r.m5)+'">'+pf(r.m5)+'</td>'+
      '<td>'+(r.w5==null?'—':r.w5+'%')+'</td>'+
      '<td style="color:'+_cc(r.m10)+'">'+pf(r.m10)+'</td>'+
      '<td style="color:'+_cc(r.m21)+'">'+pf(r.m21)+'</td>'+
      '<td style="font-weight:800;color:'+ACC+'">'+(r.escore||0).toFixed(1)+'</td>'+
      '<td class="lft"><span class="go">open ›</span></td></tr>';
  }});
  document.getElementById('tb').innerHTML=h||'<tr><td colspan="13" style="text-align:center;color:#8B6F47;padding:24px">No live touch-and-go setups match this filter.</td></tr>';
}}
function sortT(th){{const c=+th.dataset.c;SORT.asc=(SORT.c===c)?!SORT.asc:false;SORT.c=c;render();}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BYID[id], sp=r&&r.spag;
  if(!sp){{location.href=r.href;return;}}
  document.getElementById('mtitle').innerHTML=r.inst+' &mdash; 65-day Touch &amp; Go &middot; forward returns from '+sp.n+' prior setups';
  const md=sp.med[sp.med.length-1];
  document.getElementById('mstats').innerHTML='Median forward return &mdash; <b>3d</b> '+pf(r.m3)+' &middot; <b>5d</b> '+pf(r.m5)+' &middot; <b>10d</b> '+pf(r.m10)+' &middot; <b>21d</b> <b style="color:'+_cc(md)+'">'+pf(md)+'</b>. Trade from edge: '+(r.trade==='long'?'<b style="color:#00875A">▲ Long</b>':(r.trade==='short'?'<b style="color:#C0392B">▼ Short</b>':'&mdash;'))+(r.w21==null?'':' ('+r.w21+'% positive at 21d)')+'.';
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.8}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Forward return paths from each prior 65-day touch-and-go (median dashed)',font:{{size:12}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,21],zeroline:false}},
    yaxis:{{title:'Return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]}},{{displayModeBar:false,responsive:true}});
  let th='<table style="width:100%;border-collapse:collapse;font-size:11.5px"><thead><tr style="background:#2C1A0A;color:#F5DEB3"><th style="text-align:left;padding:5px 8px">Date</th><th style="text-align:right;padding:5px 8px">+5d</th><th style="text-align:right;padding:5px 8px">+10d</th><th style="text-align:right;padding:5px 8px">+21d</th></tr></thead><tbody>';
  sp.inst.forEach(row=>{{th+='<tr><td style="padding:4px 8px;border-bottom:1px solid #F0E6D3">'+row.d+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+_cc(row.f5)+'">'+pf(row.f5)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+_cc(row.f10)+'">'+pf(row.f10)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;font-weight:700;color:'+_cc(row.f21)+'">'+pf(row.f21)+'</td></tr>';}});
  document.getElementById('mtable').innerHTML=th+'</tbody></table>';
  document.getElementById('mlink').href=r.href;
  document.getElementById('modal').style.display='flex';
}}
document.addEventListener('keydown',e=>{{if(e.key==='Escape')closeDetail();}});
render();
</script>
</body></html>"""

out = WEB / "touch_go.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)  ·  {len(ROWS)} live setups")
