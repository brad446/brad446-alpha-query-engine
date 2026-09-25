"""
High/Low Breaks — fresh N-day highs & lows on a ≥3% session
===========================================================
Scans every product & ratio spread for a break TODAY of a new range extreme that
also printed a large session move:
  • new 21-day HIGH on a session move ≥ +3%   (📈 momentum breakout)
  • new 21-day LOW  on a session move ≤ -3%   (📉 breakdown)
  • new 500-day HIGH on a session move ≥ +3%  (🚀 major breakout — ~2-yr high)
  • new 500-day LOW  on a session move ≤ -3%  (💥 major breakdown)
A 500-day break supersedes the 21-day (it is one too). Each row carries that
instrument's OWN forward-return edge after prior same-type breaks, so a breakout
becomes a testable idea — do these extremes keep running or revert?
Data: yfinance daily adjusted close (shared scan_universe cache).
Output: web/high_low_breaks.html
"""
import sys, json, os
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _fwd_detail, _scan_fetch, _write_candidates)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"
MOVE = 0.03               # required session move (±3%)
LEVELS = [21, 500]        # lookback windows for the range extreme
FWD_H = (5, 21)
DEDUP = 5                 # collapse a run of consecutive new-highs into one event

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
ETFS = ["SPY","IVV","VOO","VTI","QQQ","VUG","VEA","IEFA","VTV","BND","AGG","VGT","IWF",
"IJH","VXUS","IEMG","IJR","GLD","VIG","VO","IWM","VWO","XLK","BNDX","SCHD","VB","IWD",
"RSP","VYM","ITOT","IVW","VEU","TLT","VT","MUB","LQD","IWB","QUAL","DIA","XLF","VCSH",
"IXUS","MBB","JEPI","DGRO","USMV","VV","EFA","GOVT","SCHF"]

def load_pairs():
    f = Path(__file__).parent / "pairs.csv"
    if not f.exists(): return []
    out, seen = [], set()
    for ln in f.read_text(encoding="utf-8-sig").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"): continue
        p = [x.strip() for x in ln.split(",")]
        if len(p) < 2 or not p[0] or not p[1]: continue
        a, b = p[0].upper(), p[1].upper()
        if a.lower() in ("a","symbol1","long","numerator","leg1"): continue
        if (a, b) in seen: continue
        seen.add((a, b)); out.append((a, b))
    return out
PAIRS = load_pairs()
def leg_tickers(x): return [t.strip() for t in x.split("+") if t.strip()]
def legdisp(x):
    ts = leg_tickers(x); return x if len(ts) <= 1 else f"Σ{len(ts)}"
def pkey(a, b): return f"{a}_{b}"

print("Fetching universe...")
syms = set(s for _, s in INDEXES) | set(STOCKS) | set(ETFS)
for a, b in PAIRS:
    for leg in (a, b): syms |= set(leg_tickers(leg))
syms = sorted(syms)
px = _scan_fetch(syms, "scan_universe", INTRADAY)["Close"]
if isinstance(px, pd.Series): px = px.to_frame()
asof = px["SPY"].dropna().index[-1] if "SPY" in px.columns else px.dropna(how="all").index[-1]
print(f"Fetched {len(syms)} symbols, asof {asof.date()}")

def leg_series(leg):
    ts = leg_tickers(leg); cols = [px[t] for t in ts if t in px.columns]
    if len(cols) != len(ts): return None
    if len(cols) == 1: return cols[0].dropna()
    df = pd.concat(cols, axis=1).dropna()
    return df.sum(axis=1) if len(df) else None
def ratio_series(a, b):
    sa, sb = leg_series(a), leg_series(b)
    if sa is None or sb is None: return None
    df = pd.concat([sa, sb], axis=1).dropna()
    return (df.iloc[:, 0] / df.iloc[:, 1]) if len(df) > 540 else None

def fwd_edge(cv, N, idxs):
    idxs = [i for i in idxs if i < N - 1 - max(FWD_H)]
    out = {"n": len(idxs)}
    for h in FWD_H:
        fr = np.array([cv[i+h]/cv[i]-1 for i in idxs if i+h < N])
        out[f"m{h}"] = round(float(np.median(fr))*100, 2) if len(fr) else None
        out[f"w{h}"] = int(round(float((fr > 0).mean())*100)) if len(fr) else None
    return out

SIG = {  # (level, dir) -> (label, emoji, color)
    (500, "high"): ("500d High", "🚀", "#00875A"), (21, "high"): ("21d High", "📈", "#1E7B3F"),
    (21, "low"): ("21d Low", "📉", "#C0392B"),      (500, "low"): ("500d Low", "💥", "#8E1B0F"),
}

def eval_break(s, disp, cls, href):
    s = s.dropna()
    if len(s) < 540: return None                      # need 500d + forward history
    cv = s.values; N = len(cv)
    move = cv[-1] / cv[-2] - 1
    # today's break: pick the strongest (500 supersedes 21) matching the move sign
    sig = level = dirn = None
    if cv[-1] >= np.max(cv[-500:]) and move >= MOVE:      sig, level, dirn = 1, 500, "high"
    elif cv[-1] >= np.max(cv[-21:]) and move >= MOVE:     sig, level, dirn = 1, 21, "high"
    elif cv[-1] <= np.min(cv[-500:]) and move <= -MOVE:   sig, level, dirn = 1, 500, "low"
    elif cv[-1] <= np.min(cv[-21:]) and move <= -MOVE:    sig, level, dirn = 1, 21, "low"
    if sig is None: return None
    # prior occurrences of the SAME signal (new level-day extreme + ≥3% move that direction)
    r1 = s.pct_change().values
    rmax = s.rolling(level).max().values; rmin = s.rolling(level).min().values
    idxs = []
    for i in range(level, N):
        if dirn == "high" and cv[i] >= rmax[i] and r1[i] >= MOVE: idxs.append(i)
        elif dirn == "low" and cv[i] <= rmin[i] and r1[i] <= -MOVE: idxs.append(i)
    ded, last = [], -10**9
    for i in idxs:
        if i - last >= DEDUP: ded.append(i); last = i
    e = fwd_edge(cv, N, ded)
    dates = [d.strftime("%Y-%m-%d") for d in s.index]
    detail = _fwd_detail(cv, N, ded, dates)
    m21, w21, n = e.get("m21"), e.get("w21"), e["n"]
    samp = min(n, 40) / 40.0; conv = abs((w21 if w21 is not None else 50) - 50) / 50.0
    escore = round(abs(m21 or 0) * samp * (0.5 + 0.5 * conv), 2)
    trade = "long" if (m21 or 0) > 0 else ("short" if (m21 or 0) < 0 else "")
    lab, emo, col = SIG[(level, dirn)]
    return dict(inst=disp, cls=cls, level=level, dir=dirn, sig=lab, emo=emo, sigcol=col,
                move=round(float(move) * 100, 1), px=round(float(cv[-1]), 4),
                n=n, m5=e.get("m5"), w5=e.get("w5"), m21=m21, w21=w21,
                trade=trade, escore=escore, href=href, spag=detail)

print("Scanning...")
ROWS = []
def push(s, disp, cls, href):
    if s is not None:
        r = eval_break(s, disp, cls, href)
        if r: ROWS.append(r)
for code, sym in INDEXES: push(px[sym].dropna() if sym in px.columns else None, code, "Index", f"ma_stretch.html?t={code}")
for t in STOCKS: push(px[t].dropna() if t in px.columns else None, t, "Stock", f"ma_stretch.html?t={t}")
for t in ETFS: push(px[t].dropna() if t in px.columns else None, t, "ETF", f"ma_stretch.html?t={t}")
for a, b in PAIRS:
    push(ratio_series(a, b), f"{legdisp(a)}/{legdisp(b)}", "Ratio", f"pairs.html?p={pkey(a,b)}")

ROWS.sort(key=lambda r: (-r["level"], -(r["escore"] or 0)))
for _i, _r in enumerate(ROWS): _r["_i"] = _i
n_hi = sum(1 for r in ROWS if r["dir"] == "high"); n_lo = len(ROWS) - n_hi
n_500 = sum(1 for r in ROWS if r["level"] == 500)
print(f"High/Low breaks: {len(ROWS)}  |  {n_hi} highs / {n_lo} lows  |  {n_500} at the 500-day level")
for r in ROWS:
    print(f"  {r['inst']:12s} {r['sig']:10s} move {r['move']:+5.1f}%  n{r['n']:>3}  21d {str(r['m21']):>6} / {str(r['w21']):>4}  trade {r['trade']}")

_write_candidates("hilo", [dict(
    inst=r["inst"], cls=r["cls"], trade=r["trade"], signal=f'{r["sig"]} · {r["move"]:+.1f}%',
    n=r["n"], m5=r.get("m5"), w5=r.get("w5"), m21=r["m21"], w21=r["w21"], escore=r["escore"],
    px=r["px"], vol=0.0, href=r["href"], fresh=True, spag=r["spag"])
    for r in ROWS if r["trade"] and (r["n"] or 0) >= 4 and (r["escore"] or 0) > 0])

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "High/Low Breaks")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; as of {updated} &middot; a break confirms only at the close</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("High/Low Breaks — Fresh Range Extremes on a ≥3% Session",
    f"Every product &amp; ratio spread that broke to a new <b>21-day</b> or <b>500-day</b> high/low <b>today</b> on a session move of at least ±3% · "
    f"each with its forward-return edge after prior same-type breaks · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("A break = today's close is the highest (or lowest) of the trailing N sessions AND the session moved ≥3% that way · "
    "a 500-day break is a ~2-year extreme (it is a 21-day break too, shown at the higher level) · Edge = that instrument's median/win forward return "
    "after prior same-type breaks (deduped) · Trade takes its direction from the edge, not the break · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Breaks today", f"{len(ROWS)}", "new 21d/500d extremes on ≥3%", "navy"),
    card("Highs / Lows", f"{n_hi} / {n_lo}", "up-breakouts vs down-breakdowns", "navy"),
    card("500-day breaks", f"{n_500}", "~2-year extremes (major)", "navy"),
    card("21-day breaks", f"{len(ROWS)-n_500}", "shorter-range extremes", "navy"),
])
rows_json = json.dumps(ROWS, separators=(",", ":"))

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — High/Low Breaks</title>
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
.wrap{{max-width:1240px;margin:0 auto;padding:16px}}
.bar{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;padding:10px 12px}}
.fb{{font-size:11px;font-weight:600;padding:4px 11px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:16px;cursor:pointer}}
.fb:hover{{background:#F0E6D3}} .fbon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.sep{{width:1px;height:20px;background:#E8D5B0;margin:0 4px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}}
table.tp{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.tp th{{background:#2C1A0A;color:#F5DEB3;padding:8px 8px;font-size:10px;font-weight:700;cursor:pointer;white-space:nowrap;text-align:right;position:sticky;top:0}}
table.tp th.lft{{text-align:left}}
table.tp th:hover{{background:#3C2A1A}}
table.tp td{{padding:6px 8px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.tp td.lft{{text-align:left}}
table.tp tr:hover td{{background:#FBF6EC}}
.pill{{font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:10px;white-space:nowrap}}
.sigb{{font-size:10px;font-weight:800;padding:2px 8px;border-radius:5px;white-space:nowrap;color:#fff}}
.go{{font-weight:700;color:{ACCENT}}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">A <b>break</b> is a clean signal: today's close is a <b>new range extreme</b> — the highest (or lowest) of the trailing 21 or 500 sessions — <b>and</b>
  the session moved at least <b>±3%</b> in that direction. A <b>🚀 500-day</b> break is a ~2-year extreme (a major breakout/breakdown); a <b>📈 21-day</b> break is a
  shorter-range one. The interesting question is what happens next — do these extremes keep running or snap back? The <b>Edge ★</b> is each instrument's own forward
  return after prior same-type breaks, and <b>Trade</b> takes its direction from that edge (so a breakout the data says fades reads ▼ Short). Sorted 500-day first, then
  by Edge; <b>click a row</b> for the forward-return paths.</div>
  <div class="bar">
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Level:</span>
    <button class="fb fbon" data-lv="all" onclick="setF('level','all',this)">All</button>
    <button class="fb" data-lv="500" onclick="setF('level','500',this)">🚀 500-day</button>
    <button class="fb" data-lv="21" onclick="setF('level','21',this)">📈 21-day</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Direction:</span>
    <button class="fb fbon" data-dr="all" onclick="setF('dir','all',this)">All</button>
    <button class="fb" data-dr="high" onclick="setF('dir','high',this)">▲ Highs</button>
    <button class="fb" data-dr="low" onclick="setF('dir','low',this)">▼ Lows</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Class:</span>
    <button class="fb fbon" data-c="all" onclick="setF('cls','all',this)">All</button>
    <button class="fb" data-c="single" onclick="setF('cls','single',this)">Products</button>
    <button class="fb" data-c="Ratio" onclick="setF('cls','Ratio',this)">Ratio</button>
    <span id="cnt" style="margin-left:auto;font-size:11px;color:#8B6F47"></span>
  </div>
  <div style="overflow-x:auto"><table class="tp" id="tbl"><thead><tr>
    <th class="lft" onclick="sortT(this)" data-c="0">Instrument</th>
    <th class="lft" onclick="sortT(this)" data-c="1">Class</th>
    <th class="lft" onclick="sortT(this)" data-c="2">Break</th>
    <th onclick="sortT(this)" data-c="3">Session</th>
    <th onclick="sortT(this)" data-c="4">Price</th>
    <th class="lft" onclick="sortT(this)" data-c="5">Trade</th>
    <th onclick="sortT(this)" data-c="6">n</th>
    <th onclick="sortT(this)" data-c="7">5d med</th>
    <th onclick="sortT(this)" data-c="8">21d med</th>
    <th onclick="sortT(this)" data-c="9">21d win</th>
    <th onclick="sortT(this)" data-c="10">Edge ★</th>
    <th class="lft">→</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
  <div class="note"><b>Session</b> = today's move that printed the break. <b>Edge</b> n = prior same-type breaks for that instrument (deduped to non-overlapping); a small n is
  anecdote, not a base rate. A 500-day break is also a 21-day break — it is listed once, at the higher level. Filter <b>Level</b> / <b>Direction</b> to isolate major
  breakouts (🚀 500-day highs) from breakdowns (💥 500-day lows).</div>
</div>
<div id="modal" style="display:none;position:fixed;inset:0;background:rgba(44,26,10,.45);z-index:2000;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)closeDetail()">
  <div style="background:#fff;border-radius:8px;max-width:940px;width:100%;max-height:92vh;overflow:auto;box-shadow:0 14px 44px rgba(0,0,0,.32)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid #E8D5B0;position:sticky;top:0;background:#F0E6D3;z-index:1">
      <div id="mtitle" style="font-size:13px;font-weight:700;color:#2C1A0A"></div>
      <button onclick="closeDetail()" style="border:none;background:none;font-size:22px;line-height:1;cursor:pointer;color:#7A5F45">&times;</button>
    </div>
    <div id="mstats" style="padding:11px 16px 2px;font-size:12.5px;color:#3C2A1A"></div>
    <div id="mchart" style="height:360px;padding:2px 8px"></div>
    <div style="padding:8px 16px 3px;font-size:11px;font-weight:700;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px">Prior breaks by date (most recent first)</div>
    <div id="mtable" style="padding:0 16px 10px;overflow-x:auto"></div>
    <div style="padding:8px 16px 16px;border-top:1px solid #F0E6D3"><a id="mlink" class="go" href="#">Open in the full research tool &rsaquo;</a></div>
  </div>
</div>
<script>
const R={rows_json}, ACC="{ACCENT}";
const BYID={{}}; R.forEach(r=>BYID[r._i]=r);
let F={{level:'all',dir:'all',cls:'all'}}, SORT={{c:10,asc:false}};
const clsColor={{Index:'#2D6A9F',Stock:'#6554C0',ETF:'#B26A00',Ratio:'#1F7A5A'}};
function setF(k,v,btn){{F[k]=v;const attr=k==='level'?'lv':k==='dir'?'dr':'c';btn.parentNode.querySelectorAll('.fb[data-'+attr+']').forEach(b=>b.classList.remove('fbon'));btn.classList.add('fbon');render();}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function _cc(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function render(){{
  let rows=R.filter(r=>(F.level==='all'||String(r.level)===F.level)&&(F.dir==='all'||r.dir===F.dir)&&(F.cls==='all'||(F.cls==='Ratio'?r.cls==='Ratio':r.cls!=='Ratio')));
  const val=(r,c)=>[r.inst,r.cls,r.level,r.move,r.px,r.trade,r.n,r.m5,r.m21,r.w21,r.escore][c];
  rows.sort((a,b)=>{{let x=val(a,SORT.c),y=val(b,SORT.c);if(typeof x==='string'){{x=x||'';y=y||'';return SORT.asc?x.localeCompare(y):y.localeCompare(x);}}x=(x==null?-1e9:x);y=(y==null?-1e9:y);return SORT.asc?x-y:y-x;}});
  document.getElementById('cnt').textContent=rows.length+' breaks';
  let h='';
  rows.forEach(r=>{{
    const cc=clsColor[r.cls]||'#7A5F45';
    const td=r.trade==='long'?'<span style="color:#00875A;font-weight:700">▲ Long</span>':(r.trade==='short'?'<span style="color:#C0392B;font-weight:700">▼ Short</span>':'—');
    h+='<tr onclick="openDetail('+r._i+')" style="cursor:pointer">'+
      '<td class="lft"><b>'+r.inst+'</b></td>'+
      '<td class="lft"><span class="pill" style="background:'+cc+'1A;color:'+cc+'">'+r.cls+'</span></td>'+
      '<td class="lft"><span class="sigb" style="background:'+r.sigcol+'">'+r.emo+' '+r.sig+'</span></td>'+
      '<td style="font-weight:700;color:'+(r.move>=0?'#00875A':'#C0392B')+'">'+(r.move>0?'+':'')+r.move+'%</td>'+
      '<td>'+r.px+'</td>'+
      '<td class="lft">'+td+' <span style="color:#8B6F47;font-size:10px">'+(r.w21==null?'':r.w21+'% wr')+'</span></td>'+
      '<td>'+r.n+'</td>'+
      '<td style="color:'+_cc(r.m5)+'">'+pf(r.m5)+'</td>'+
      '<td style="font-weight:700;color:'+_cc(r.m21)+'">'+pf(r.m21)+'</td>'+
      '<td>'+(r.w21==null?'—':r.w21+'%')+'</td>'+
      '<td style="font-weight:800;color:'+ACC+'">'+(r.escore||0).toFixed(1)+'</td>'+
      '<td class="lft"><span class="go">open ›</span></td></tr>';
  }});
  document.getElementById('tb').innerHTML=h||'<tr><td colspan="12" style="text-align:center;color:#8B6F47;padding:24px">No breaks match this filter.</td></tr>';
}}
function sortT(th){{const cx=+th.dataset.c;SORT.asc=(SORT.c===cx)?!SORT.asc:false;SORT.c=cx;render();}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BYID[id], sp=r&&r.spag;
  if(!sp){{location.href=r.href;return;}}
  document.getElementById('mtitle').innerHTML=r.inst+' &mdash; '+r.emo+' '+r.sig+' on '+(r.move>0?'+':'')+r.move+'% &middot; forward returns from '+sp.n+' prior breaks';
  const md=sp.med[sp.med.length-1];
  document.getElementById('mstats').innerHTML='Median forward return &mdash; <b>5d</b> '+pf(sp.med[5])+' &middot; <b>10d</b> '+pf(sp.med[10])+' &middot; <b>21d</b> <b style="color:'+_cc(md)+'">'+pf(md)+'</b>. Trade from edge: '+(r.trade==='long'?'<b style="color:#00875A">▲ Long</b>':(r.trade==='short'?'<b style="color:#C0392B">▼ Short</b>':'&mdash;'))+(r.w21==null?'':' ('+r.w21+'% of prior breaks positive at 21d)')+'.';
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.8}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  if(sp.live){{tr.push({{x:sp.live.map((_,i)=>i),y:sp.live,type:'scatter',mode:'lines',line:{{color:'#B8860B',width:2.4}},name:'live',hovertemplate:'live +%{{x}}d: %{{y}}%<extra></extra>',showlegend:false}});}}
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Forward return paths from each prior '+r.sig+' break (median dashed, gold = current)',font:{{size:12}}}},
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

out = WEB / "high_low_breaks.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)  ·  {len(ROWS)} breaks")
