"""
AQI Trading — standalone dark trading terminal (separate Cloudflare Pages site).
Reads web/data/trading_book.json (exported by live_protocol.py) and builds a
self-contained dark terminal into web_trading/. Deploy that folder to its own
Pages project (aqi-trading). Internal desk — model/mechanical ledger.

TWO tabs:
  • index.html (Desk)  = dashboard dials + Deployments (today's orders, done/pending) + current book — NO P&L
  • pnl.html   (P&L)   = total/realized/open P&L hero + equity curve + open-P&L breakdown + transaction library
"""
import json, sys, math
from datetime import datetime
from html import escape as _hesc
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).parent
OUT = BASE / "web_trading"; OUT.mkdir(exist_ok=True)
d = json.loads((BASE / "web" / "data" / "trading_book.json").read_text(encoding="utf-8"))
st, nav, asof = d["stats"], d["nav"], d["asof"]
live, lib = d["live"], d["library"]
closed_live = [p for p in live if p.get("closed")]   # exited-in-full — moved to the Completed tab
open_live = [p for p in live if not p.get("closed")]  # the working book (Desk landing)
n_open = len(open_live)
try:
    _spec = {p["id"]: p for p in json.loads((BASE / "web" / "data" / "option_positions.json").read_text(encoding="utf-8"))}
except Exception:
    _spec = {}
try:
    live_curve = json.loads((BASE / "web" / "data" / "live_curve.json").read_text(encoding="utf-8"))   # today-forward open-P&L snapshots
except Exception:
    live_curve = []
open_total = sum((p.get("pnl") or 0) for p in live)   # current book's total P&L (open + booked realized) — the "today-forward" number
realized_total = sum((p.get("realized") or 0) for p in live)   # booked realized from ladder cuts (QQQ L1, etc.)
try:
    order_log = json.loads((BASE / "web" / "data" / "order_log.json").read_text(encoding="utf-8"))   # append-only order blotter
except Exception:
    order_log = []
try:
    marks = json.loads((BASE / "web" / "data" / "option_marks.json").read_text(encoding="utf-8"))   # per-position entry/mark/spot (cockpit rail)
except Exception:
    marks = {}
try:
    board = json.loads((BASE / "web" / "data" / "board_ranked.json").read_text(encoding="utf-8"))    # research board — radar candidates
except Exception:
    board = {"act": [], "watch": []}
try:
    slate = json.loads((BASE / "web" / "data" / "deployment_slate.json").read_text(encoding="utf-8"))  # staged tranche — pending deployment
except Exception:
    slate = None
try:
    rslate = json.loads((BASE / "web" / "data" / "radar_slate.json").read_text(encoding="utf-8"))  # Radar candidates from Daily Testing
except Exception:
    rslate = None
try:
    gapstand = json.loads((BASE / "web" / "data" / "gap_regime.json").read_text(encoding="utf-8")).get("standouts", [])[:14]  # Gap-Open Regime standouts
except Exception:
    gapstand = []
try:
    riskm = json.loads((BASE / "web" / "data" / "risk_model.json").read_text(encoding="utf-8"))    # Trading Risk model (Grant)
except Exception:
    riskm = None
try:
    marginw = json.loads((BASE / "web" / "data" / "margin_whatif.json").read_text(encoding="utf-8"))   # IBKR what-if margin per trade (margin_whatif.py)
except Exception:
    marginw = None
try:
    pmm = json.loads((BASE / "web" / "data" / "pm_margin.json").read_text(encoding="utf-8"))   # Portfolio Margin model (pm_margin.py)
except Exception:
    pmm = None
try:
    PH = json.loads((BASE / "web" / "data" / "pnl_history.json").read_text(encoding="utf-8")).get("trades", {})   # per-trade DAILY P&L ledger (pnl_history.py)
except Exception:
    PH = {}
TODAY = datetime.now().strftime("%Y-%m-%d")
import aqi_cockpit as CK
from feeds import feed_of
# ONE NAV (Brad 2026-09-23 review): the Desk / P&L used production_list.json's $500k while Risk and every sizing rule used $1.25M,
# so every Desk % read 2.5x too high (gross 185%, dry powder -85%). The terminal now reads the risk model's NAV everywhere;
# `nav` ($500k) survives only as the July archive's own base.
NAVF = float((riskm or {}).get("nav") or 1_250_000)

UP, DN = "#3fb950", "#f85149"
def money(v, plus=False):
    if v is None: return "—"
    return ("-" if v < 0 else ("+" if plus else "")) + f"${abs(v):,.0f}"
def cls(v): return "up" if (v or 0) >= 0 else "dn"

# ── per-trade DAILY P&L (pnl_history.json): day 1 = entry day's close … until the trade completes.
#    Sparkline cell in the P&L / Completed tables + under each Desk dial; click → full chart modal
#    (cumulative line + daily-delta bars, day-indexed axis, best/worst day, max give-back). ──────
def _tp_series(pid):
    r = PH.get(pid)
    if not r or not r.get("days"): return None
    ds = sorted(r["days"]); y = [r["days"][d]["pnl"] for d in ds]; q = [r["days"][d].get("qty") for d in ds]
    sp = _spec.get(pid, {}); hz = int(sp.get("horizon_d") or 0) + int(sp.get("horizon_ext") or 0)
    return {"d": ds, "y": y, "q": q, "hf": r.get("hist_from", ds[0]), "s": r.get("summary", {}), "sym": r.get("sym", ""),
            "side": r.get("side", ""), "eq": r.get("structure") in ("long_equity", "short_index"), "final": bool(r.get("final")),
            "hz": hz, "hsrc": sp.get("horizon_src", ""), "don": int(sp.get("days_on") or len(ds))}
def _tp_daycell(pid):
    """P&L-table cell: sessions on vs the horizon — 'D26/21 ⏱' red when the time rung is due, amber within 2."""
    sp = _spec.get(pid, {}); hz = int(sp.get("horizon_d") or 0) + int(sp.get("horizon_ext") or 0); don = int(sp.get("days_on") or _tp_days(pid))
    if not hz or sp.get("horizon_src") == "expiry": return f'{don}d' + (f'<span class="dim"> · to expiry</span>' if sp.get("horizon_src") == "expiry" else "")
    col = DN if don >= hz else ("#e3b341" if don >= hz - 2 else "#8b98a8")
    return f'<span style="color:{col};font-weight:700">D{don}/{hz}{" &#9201;" if don >= hz - 2 else ""}</span>'
def _spark_svg(pid, w=96, h=24):
    s = _tp_series(pid)
    if not s or not s["y"]: return '<span class="dim">—</span>'
    y = s["y"]; n = len(y)
    mn, mx = min(0, min(y)), max(0, max(y)); rng = (mx - mn) or 1
    sx = lambda i: 2 + (i / (n - 1) * (w - 4) if n > 1 else (w - 4) / 2)
    sy = lambda v: 2 + (mx - v) / rng * (h - 4)
    col = UP if y[-1] >= 0 else DN; z = sy(0)
    pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, v in enumerate(y))
    return (f'<svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" style="vertical-align:middle"><line x1="2" y1="{z:.1f}" x2="{w-2}" y2="{z:.1f}" stroke="#2b3644"/>'
            + (f'<polyline points="{pts}" fill="none" stroke="{col}" stroke-width="1.6"/>' if n > 1 else "")
            + f'<circle cx="{sx(n-1):.1f}" cy="{sy(y[-1]):.1f}" r="2.2" fill="{col}"/></svg>')
def _tp_days(pid):
    s = _tp_series(pid); return len(s["y"]) if s else 0
TP_DATA = {p["id"]: _tp_series(p["id"]) for p in live if p.get("id") and _tp_series(p["id"])}
TP_START = min((d for r in PH.values() for d, v in (r.get("days") or {}).items() if v.get("src") == "mark"), default=TODAY)   # first LIVE-marked day = ledger start
_JS_TP = r"""
function tpMoney(v){v=Math.round(v);return (v>=0?'+$':'-$')+Math.abs(v).toLocaleString();}
function tpSpark(id){var s=TP[id];if(!s||!s.y.length)return '';var w=100,h=22,y=s.y,n=y.length,mn=Math.min(0,Math.min.apply(null,y)),mx=Math.max(0,Math.max.apply(null,y)),r=(mx-mn)||1;
 var sx=function(i){return 2+(n>1?i/(n-1)*(w-4):(w-4)/2);},sy=function(v){return 2+(mx-v)/r*(h-4);},col=y[n-1]>=0?'#22e06a':'#ff3b47';
 var pts=y.map(function(v,i){return sx(i).toFixed(1)+','+sy(v).toFixed(1);}).join(' ');
 return '<svg viewBox="0 0 '+w+' '+h+'" width="'+w+'" height="'+h+'"><line x1="2" y1="'+sy(0).toFixed(1)+'" x2="'+(w-2)+'" y2="'+sy(0).toFixed(1)+'" stroke="#2b3644"/>'+(n>1?'<polyline points="'+pts+'" fill="none" stroke="'+col+'" stroke-width="1.6"/>':'')+'<circle cx="'+sx(n-1).toFixed(1)+'" cy="'+sy(y[n-1]).toFixed(1)+'" r="2.2" fill="'+col+'"/></svg>';}
function tpOpen(id){var s=TP[id];if(!s)return;var W=1000,H=320,PL=66,PR=14,PT=24,PB=34,PW=W-PL-PR,PH=H-PT-PB,y=s.y,n=y.length,d=s.d;
 var del=y.map(function(v,i){return i?v-y[i-1]:v;});
 var all=y.concat(del),mn=Math.min(0,Math.min.apply(null,all)),mx=Math.max(0,Math.max.apply(null,all)),r=(mx-mn)||1;
 var sx=function(i){return PL+(n>1?i/(n-1)*PW:PW/2);},sy=function(v){return PT+(mx-v)/r*PH;},col=y[n-1]>=0?'#22e06a':'#ff3b47';
 var g='';for(var k=0;k<5;k++){var gv=mn+r*k/4,gy=sy(gv);g+='<line x1="'+PL+'" y1="'+gy.toFixed(1)+'" x2="'+(W-PR)+'" y2="'+gy.toFixed(1)+'" stroke="#1c2430"/><text x="'+(PL-8)+'" y="'+(gy+4).toFixed(1)+'" text-anchor="end" class="axl">'+tpMoney(gv)+'</text>';}
 var bw=Math.max(2,Math.min(26,PW/Math.max(n,1)*0.6)),bars='';
 for(var i=0;i<n;i++){var v=del[i],x=sx(i)-bw/2,yy=sy(Math.max(v,0)),hh=Math.abs(v)/r*PH;bars+='<rect x="'+x.toFixed(1)+'" y="'+yy.toFixed(1)+'" width="'+bw.toFixed(1)+'" height="'+Math.max(hh,0.8).toFixed(1)+'" fill="'+(v>=0?'#22e06a':'#ff3b47')+'" opacity=".32"><title>D'+(i+1)+' · '+d[i]+' · day '+tpMoney(v)+' · cum '+tpMoney(y[i])+(s.q&&s.q[i]!=null?' · qty '+s.q[i]:'')+'</title></rect>';}
 var line=n>1?'<polyline points="'+y.map(function(v,i){return sx(i).toFixed(1)+','+sy(v).toFixed(1);}).join(' ')+'" fill="none" stroke="'+col+'" stroke-width="2.4"/>':'';
 var dots='';for(var i=0;i<n;i++){dots+='<circle cx="'+sx(i).toFixed(1)+'" cy="'+sy(y[i]).toFixed(1)+'" r="'+(n>40?2:3)+'" fill="'+col+'"><title>D'+(i+1)+' · '+d[i]+' · cum '+tpMoney(y[i])+'</title></circle>';}
 var lab='',step=Math.max(1,Math.ceil(n/8));for(var i=0;i<n;i+=step){lab+='<text x="'+sx(i).toFixed(1)+'" y="'+(H-10)+'" text-anchor="'+(i==0?'start':'middle')+'" class="axl">D'+(i+1)+' · '+d[i].slice(5)+'</text>';}
 var lastLab=Math.floor((n-1)/step)*step;if(n>1&&(n-1)-lastLab>=Math.max(1,step/2)){lab+='<text x="'+sx(n-1).toFixed(1)+'" y="'+(H-10)+'" text-anchor="end" class="axl">D'+n+' · '+d[n-1].slice(5)+'</text>';}
 var z=sy(0),zero='<line x1="'+PL+'" y1="'+z.toFixed(1)+'" x2="'+(W-PR)+'" y2="'+z.toFixed(1)+'" stroke="#3a4453" stroke-width="1.2"/>';
 var end='<text x="'+(sx(n-1)-8).toFixed(1)+'" y="'+(sy(y[n-1])-9).toFixed(1)+'" text-anchor="end" class="eqlab" fill="'+col+'">'+tpMoney(y[n-1])+'</text>';
 var leg='<rect x="'+PL+'" y="6" width="10" height="10" rx="2" fill="'+col+'"/><text x="'+(PL+15)+'" y="15" class="axl">cumulative trade P&amp;L (close)</text><rect x="'+(PL+190)+'" y="6" width="10" height="10" rx="2" fill="#8b98a8" opacity=".5"/><text x="'+(PL+205)+'" y="15" class="axl">daily change</text>';
 var hzl='';if(s.hz&&s.hsrc!=='expiry'&&!s.final){var hx=(s.hz-1<n)?sx(s.hz-1):null;
  if(hx!==null){hzl='<line x1="'+hx.toFixed(1)+'" y1="'+PT+'" x2="'+hx.toFixed(1)+'" y2="'+(PT+PH)+'" stroke="#ff3b47" stroke-width="1.4" stroke-dasharray="5 4" opacity=".8"/><text x="'+(hx+5).toFixed(1)+'" y="'+(PT+12)+'" class="axl" fill="#ff3b47">horizon D'+s.hz+' &#9201;</text>';}}
 var svg='<svg viewBox="0 0 '+W+' '+H+'" class="eq">'+g+bars+zero+hzl+line+dots+end+lab+leg+'</svg>';
 var S=s.s||{};function card(v,l,c){return '<div class="tpc"><div class="v" style="color:'+(c||'#e8eef5')+'">'+v+'</div><div class="l">'+l+'</div></div>';}
 var past=s.hz&&s.hsrc!=='expiry'&&!s.final&&s.don>=s.hz, near=s.hz&&s.hsrc!=='expiry'&&!s.final&&s.don>=s.hz-2&&!past;
 var hzc=s.final?'':(s.hz?card((s.hsrc==='expiry'?'D'+s.don+' · exp':'D'+s.don+' / '+s.hz),(s.hsrc==='expiry'?'runs to expiry':'session horizon · '+s.hsrc+(past?' · TIME RUNG DUE':(near?' · due soon':''))),past?'#ff3b47':(near?'#e3b341':'#8b98a8')):'');
 var st=card(tpMoney(y[n-1]),s.final?'final realized':'P&L now',col)+card(n+'d',s.final?'days held':'days on')+hzc+card(tpMoney(S.best||0),'best day · '+(S.best_d||'').slice(5),'#22e06a')+card(tpMoney(S.worst||0),'worst day · '+(S.worst_d||'').slice(5),'#ff3b47')+card('-$'+Math.round(S.giveback||0).toLocaleString(),'max give-back','#e3b341');
 var note=s.eq?('Days before the ledger started ('+TP_START+') are reconstructed exactly from settled closes + the blotter\'s trims; from then on each point is the last mark of the day.'):('Option structure — no price history exists before the ledger; this series starts '+s.hf+' and builds forward from the daily marks.');
 document.getElementById('tpT').textContent=s.sym;document.getElementById('tpS').textContent=s.side+' · '+(s.final?'completed':'open')+' · day 1 = '+d[0];
 document.getElementById('tpStats').innerHTML=st;document.getElementById('tpChart').innerHTML=svg;document.getElementById('tpNote').textContent=note;
 document.getElementById('tpov').style.display='flex';}
function tpClose(e){if(e&&e.target!==document.getElementById('tpov'))return;document.getElementById('tpov').style.display='none';}
document.addEventListener('keydown',function(e){if(e.key==='Escape'){var o=document.getElementById('tpov');if(o)o.style.display='none';}});
"""
TP_BLOCK = ("""<style>
.tpov{display:none;position:fixed;inset:0;background:rgba(3,6,10,.72);z-index:300;align-items:flex-start;justify-content:center;padding:36px 14px;overflow:auto}
.tpbox{background:#0d1219;border:1px solid #24303d;border-top:3px solid #39c5cf;border-radius:14px;max-width:1040px;width:100%;box-shadow:0 24px 70px rgba(0,0,0,.6)}
.tphd{display:flex;align-items:center;gap:10px;padding:13px 18px;border-bottom:1px solid #1c2430}
.tphd .ey{font-size:10px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#39c5cf}
.tphd h3{margin:2px 0 0;font-size:18px;color:#e8eef5}.tphd .sub{font-size:11.5px;color:#8b98a8}
.tphd .x{margin-left:auto;background:none;border:none;color:#8b98a8;font-size:24px;cursor:pointer}
.tpbody{padding:12px 18px 18px}.tpstats{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 10px}
.tpc{background:#101822;border:1px solid #1c2430;border-radius:9px;padding:9px 13px;min-width:120px}
.tpc .v{font-size:19px;font-weight:800;font-variant-numeric:tabular-nums}.tpc .l{font-size:10.5px;color:#8b98a8;margin-top:2px}
.tpnote{font-size:11px;color:#6b7686;margin-top:8px;line-height:1.5}
.kspark{text-align:center;margin-top:4px;line-height:0}
table tr[onclick]:hover td{background:#111a25}
</style>
<div class="tpov" id="tpov" onclick="tpClose(event)"><div class="tpbox" onclick="event.stopPropagation()">
  <div class="tphd"><div><div class="ey">Trade P&amp;L · day by day</div><h3 id="tpT">—</h3><div class="sub" id="tpS"></div></div><button class="x" onclick="tpClose()">×</button></div>
  <div class="tpbody"><div class="tpstats" id="tpStats"></div><div class="panel" id="tpChart"></div><div class="tpnote" id="tpNote"></div></div>
</div></div>
<script>const TP=""" + json.dumps(TP_DATA, separators=(",", ":")) + ";const TP_START=" + json.dumps(TP_START) + ";" + _JS_TP + "</script>")

# ── semicircular gauge (inline SVG, dark) ────────────────────────────────────
def gauge(value, vmin, vmax, color, zero_center=False):
    W, H, cx, cy, r, sw = 170, 100, 85, 90, 66, 12
    def aof(v):
        t = (v - vmin) / (vmax - vmin) if vmax > vmin else 0.5
        return 180 - 180 * max(0.0, min(1.0, t))
    def poly(a0, a1, n=44):
        return " ".join(f"{cx + r * math.cos(math.radians(a)):.1f},{cy - r * math.sin(math.radians(a)):.1f}"
                        for a in (a0 + (a1 - a0) * i / n for i in range(n + 1)))
    av = aof(value); a_from = aof(0) if zero_center else 180
    nx, ny = cx + (r - 2) * math.cos(math.radians(av)), cy - (r - 2) * math.sin(math.radians(av))
    return (f'<svg viewBox="0 0 {W} {H}" class="gsvg" xmlns="http://www.w3.org/2000/svg">'
            f'<polyline points="{poly(180, 0)}" fill="none" stroke="#1c2430" stroke-width="{sw}" stroke-linecap="round"/>'
            f'<polyline points="{poly(a_from, av)}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linecap="round"/>'
            f'<line x1="{cx}" y1="{cy}" x2="{nx:.1f}" y2="{ny:.1f}" stroke="#e8eef5" stroke-width="2.4"/>'
            f'<circle cx="{cx}" cy="{cy}" r="4.5" fill="#e8eef5"/></svg>')
def dial(label, value_html, g, sub):
    return f'<div class="dial"><div class="dl">{label}</div>{g}<div class="dv">{value_html}</div><div class="ds">{sub}</div></div>'

dep, net = st["committed_pct"], st["net_pct"]
lp, sp = st["long_pct"], st["short_pct"]
long_share = round(lp / (lp + sp) * 100) if (lp + sp) > 0 else 50
d1 = dial("Capital deployed", f'{dep:.0f}<span class="u">%</span>', gauge(dep, 0, 100, "#39c5cf"), "gross committed · % of NAV")
d2 = dial("Net exposure", f'{"+" if net > 0 else ""}{net:.0f}<span class="u">%</span>',
          gauge(net, -100, 100, (UP if net >= 0 else DN), zero_center=True), "long ↔ short tilt · margin risk")
d3 = dial("Long / short", (f'{long_share:.0f}<span class="u">% L</span>' if (lp + sp) > 0 else '<span class="dim">—</span>'),
          gauge(long_share, 0, 100, "#d4a24e"), "50 = market-neutral")

# ── trade-type composition ───────────────────────────────────────────────────
bk = st["by_kind"]
def chip(lbl, n, c): return f'<span class="chip"><i style="background:{c}"></i>{lbl}<b>{n}</b></span>'
if st["n_live"]:
    comp = (chip("▲ Long", st["n_long"], UP) + chip("▼ Short", st["n_short"], DN)
            + chip("Equity", bk.get("equity", 0), "#39c5cf") + chip("Options", bk.get("options", 0), "#d4a24e")
            + chip("Index", bk.get("index", 0), "#e06c9f")
            + chip("Futures", bk.get("futures", 0), "#b07cff") + chip("Ratio", bk.get("ratio", 0), "#7a8699"))
else:
    comp = '<span class="dim">Flat — the composition populates when the model goes live <b>Mon Aug 3</b>.</span>'

# ── equity curve ─────────────────────────────────────────────────────────────
def curve_svg(x, y):
    n = len(y)
    if n < 2: return '<div class="empty">No P&amp;L history yet.</div>'
    VW, VH, PX, PR, PY, PH = 1000, 300, 66, 986, 16, 248
    PW, B = PR - PX, PY + PH
    mn, mx = min(0, min(y)), max(0, max(y)); pad = (mx - mn) * 0.10 or 200; mn -= pad; mx += pad
    sx = lambda i: PX + (0 if n <= 1 else i / (n - 1) * PW)
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    last = y[-1]; col = UP if last >= 0 else DN
    s = [f'<svg viewBox="0 0 {VW} {VH}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#1c2430"/>')
        s.append(f'<text x="{PX-8}" y="{gy+4:.1f}" text-anchor="end" class="axl">${gv:,.0f}</text>')
    if mn < 0 < mx: s.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#3a4453" stroke-width="1.2"/>')
    z0 = sy(0)
    area = f"M{sx(0):.1f} {z0:.1f} " + "".join(f"L{sx(i):.1f} {sy(v):.1f} " for i, v in enumerate(y)) + f"L{sx(n-1):.1f} {z0:.1f} Z"
    s.append(f'<path d="{area}" fill="{col}" opacity=".10"/>')
    s.append(f'<path d="{"M" + "".join((("L" if i else "") + f"{sx(i):.1f} {sy(v):.1f} ") for i, v in enumerate(y))}" fill="none" stroke="{col}" stroke-width="2"/>')
    s.append(f'<circle cx="{sx(n-1):.1f}" cy="{sy(last):.1f}" r="4" fill="{col}"/>')
    s.append(f'<text x="{sx(n-1)-8:.1f}" y="{sy(last)-9:.1f}" text-anchor="end" class="eqlab" fill="{col}">{money(last, True)}</text>')
    for i in (0, n // 2, n - 1):
        s.append(f'<text x="{sx(i):.1f}" y="{B+18}" text-anchor="middle" class="axl">{x[i][5:]}</text>')
    return "".join(s) + "</svg>"

# ── fills + tables ───────────────────────────────────────────────────────────
_KIND = {"take": "take", "giveback": "give-back", "breakeven": "breakeven", "stop": "stop", "exhaust": "exhaustion-out", "retire": "retired", "open": "open"}
def fills_html(fills):
    if not fills: return '<span class="dim">—</span>'
    parts = []
    for f in fills:
        c = UP if f["kind"] in ("take", "giveback") else "#e3b341"
        px = f'{f["px"]:,.2f}' if f["px"] else ""
        dt = f'<span class="dim">{f["dt"][5:]}</span>' if f["dt"] else ""
        parts.append(f'<span style="color:{c}"><b>{f["pct"]}%</b> {_KIND.get(f["kind"], f["kind"])}{" @ " + px if px else ""} {dt}</span>')
    return ' <span class="dim">·</span> '.join(parts)

# ── 20-30-30-20 EXIT LADDER — scale out of winners AND losers the same way ───
FRAC = [20, 30, 30, 20]; CUM = [20, 50, 80, 100]     # tranche %, cumulative
def _num(x): return float(str(x).replace("$", "").replace(" db", "").replace(" cr", "").replace(",", "").strip())
def _width(sp):
    s = sp.get("structure")
    if s == "call_spread": return abs(sp["short_strike"] - sp["long_strike"])
    if s == "bear_call_spread": return abs(sp["long_strike"] - sp["short_strike"])
    if s == "bull_put_spread": return abs(sp["short_strike"] - sp["long_strike"])
    if s == "put_spread": return abs(sp["long_strike"] - sp["short_strike"])
    if s == "iron_fly": return abs(sp["call_wing"] - sp["short_strike"])
    return None
def exit_plan(p):
    sp = _spec.get(p.get("id"))
    if not sp: return None
    if sp.get("pending"): return None                 # staged/unfilled tranche entry - no exit ladder yet
    if sp.get("tick_ladder"):                          # TREASURY FUTURES — rungs in 1/32nds, NOT % of price
        tl = sp["tick_ladder"]; sz = tl.get("size", 1/32.0)
        e = float(sp.get("entry_prem")); v = _num(p["mark"])
        if p["side"] == "Long":                        # long bond: take-profit as price RISES (in ticks)
            up = [round(e + t*sz, 4) for t in tl["tp"]]; dn = [round(e - t*sz, 4) for t in tl["cl"]]
            nu = sum(1 for r in up if v >= r); nd = sum(1 for r in dn if v <= r)
        else:                                          # short bond: take-profit as price FALLS
            up = [round(e - t*sz, 4) for t in tl["tp"]]; dn = [round(e + t*sz, 4) for t in tl["cl"]]
            nu = sum(1 for r in up if v <= r); nd = sum(1 for r in dn if v >= r)
        return {"hedge": False, "up": up, "dn": dn, "nu": nu, "nd": nd, "ticks": True, "long": p["side"] == "Long"}
    s = sp["structure"]; e = _num(p["entry"]); v = _num(p["mark"]); w = _width(sp)
    if s == "short_index":                            # directional index short — "value" = the underlying price
        up = [round(e * m, 2) for m in (.99, .98, .97, .96)]      # take-profit as QQQ FALLS (short profits): -1/-2/-3/-4%
        dn = [round(e * m, 2) for m in (1.01, 1.02, 1.03, 1.04)]  # cut-loss as QQQ RALLIES against the short: +1/+2/+3/+4%
        nu = sum(1 for r in up if v <= r); nd = sum(1 for r in dn if v >= r)
        return {"hedge": False, "up": up, "dn": dn, "nu": nu, "nd": nd, "index": True}
    if s == "long_equity":                            # directional long stock (buy-write core) — "value" = the stock price
        up = [round(e * m, 2) for m in (1.04, 1.08, 1.12, 1.16)]  # take-profit as it RISES: +4/+8/+12/+16%
        dn = [round(e * m, 2) for m in (.97, .94, .91, .88)]      # cut-loss as it FALLS: -3/-6/-9/-12%
        nu = sum(1 for r in up if v >= r); nd = sum(1 for r in dn if v <= r)
        return {"hedge": False, "up": up, "dn": dn, "nu": nu, "nd": nd, "index": True, "long": True}
    if sp.get("equity_ladder") and sp.get("underlying_entry") is not None:   # spread laddered off the UNDERLYING stock — show STOCK rungs
        from ladder import spread_rungs
        g = spread_rungs(sp, sp.get("underlying_entry")); us = marks.get(p.get("id"), {}).get("u_spot")
        up, dn = g["tp"], g["cl"]
        if g["fav"] == "hi":
            nu = sum(1 for r in up if us is not None and us >= r); nd = sum(1 for r in dn if us is not None and us <= r)
        else:
            nu = sum(1 for r in up if us is not None and us <= r); nd = sum(1 for r in dn if us is not None and us >= r)
        return {"hedge": False, "up": up, "dn": dn, "nu": nu, "nd": nd, "equity_ladder": True, "uspot": us, "bullish": g["fav"] == "hi"}
    if p["side"] == "Long":                            # debit: value ↑ = profit, ↓ = loss
        up = [round(e + f * (w - e), 2) for f in (.25, .5, .75, .9)] if s == "call_spread" else [round(e * m, 2) for m in (1.4, 1.8, 2.2, 2.6)]
        dn = [round(e * m, 2) for m in (.75, .5, .25, .10)]
        nu = sum(1 for r in up if v >= r); nd = sum(1 for r in dn if v <= r)
    else:                                              # credit: value ↓ = profit (decay), ↑ = loss
        up = [round(e * m, 2) for m in (.75, .5, .25, .10)]
        dn = [round(e * m, 2) for m in (1.5, 2, 2.5, 3)] if s in ("straddle", "short_call", "short_put") else [round(e + f * (w - e), 2) for f in (.25, .5, .75, .9)]
        nu = sum(1 for r in up if v <= r); nd = sum(1 for r in dn if v >= r)
    return {"hedge": False, "up": up, "dn": dn, "nu": nu, "nd": nd, "naked": (s == "straddle" and p["side"] == "Short")}
def _fired(p):   # executed take-profit / cut-loss rung counts (auto-ladder)
    return len(p.get("tp_fired", [])), len(p.get("cl_fired", []))
def exit_status(p):
    if p.get("closed"): return ("✓ closed", "#9aa7b8")
    pl = exit_plan(p)
    if not pl: return ("—", "#9aa7b8")
    if pl.get("hedge"): return ("hedge", "#9aa7b8")
    nu, nd = _fired(p)
    if nd: return (f"⚠ cut {CUM[nd-1]}% · L{nd}", DN)
    if nu: return (f"✂ took {CUM[nu-1]}% · R{nu}", UP)
    return ("● building", "#9aa7b8")
def _rungs_html(levels, hit, fracs=None):
    fr = fracs or FRAC
    out = ""
    for i, lv in enumerate(levels):
        if i < len(fr) and fr[i] == 0:                 # 0% rung = not used (e.g. full-stop ladder collapses to 2 rungs)
            continue
        cl = "rdone" if i < hit else ("rnext" if i == hit else "")
        lab = f"{fr[i]}%" if i < len(fr) else ""
        out += f'<div class="rung {cl}"><span class="rf">{lab}</span><span class="rl">{lv:,.2f}</span></div>'
    return out
def _r1_stage(p, pl, sp):
    """The R1 stage (ladder.r1_actions) for display: (R1, R2, push, mid, pushed, split) or None when not in it."""
    if pl.get("equity_ladder") or pl.get("ticks") or len(sp.get("tp_fired") or []) != 1: return None
    from ladder import r1_levels
    e = float(sp.get("entry_prem") or 0); fav = "hi" if pl["up"][0] > e else "lo"
    R1, R2, push, mid = r1_levels({"tp": pl["up"]}, e)
    m = marks.get(p.get("id"), {}); fpk = m.get("run_hi") if fav == "hi" else m.get("run_lo")
    pushed = fpk is not None and (fpk >= push if fav == "hi" else fpk <= push)
    return R1, R2, push, mid, pushed, bool(sp.get("r1_split"))
def _ladder_levels(pl, nu, nd, sp, be, r1=None):
    """20-30-30-20 rungs for the vertical board: four takes; below the entry the two cuts that can still fire (L2 takes the
    balance), or - once a profit is banked - the single stop that now guards the balance (breakeven / ratchet)."""
    tf = sp.get("tp_fracs") or FRAC; cf = sp.get("cl_fracs") or FRAC
    lv = [{"px": pl["up"][i], "lab": f"R{i+1} · {tf[i]}%", "kind": "take", "state": CK.rung_state(i, nu)} for i in range(len(pl["up"])) if tf[i]]
    if r1:                                          # the R1 stage: 50% re-test at R1 after a 50% push, the rest on the midpoint stop
        R1, R2, push, mid, pushed, split = r1
        if not split:
            lv.append({"px": push, "lab": "50% push" + ("" if pushed else " · arms re-test"), "kind": "info", "state": "done" if pushed else "pend"})
            if pushed: lv.append({"px": R1, "lab": "R1 re-test · 50% out", "kind": "ratchet", "state": "next"})
        lv.append({"px": mid, "lab": "mid stop · " + ("final 30%" if split else "balance"), "kind": "stop", "state": "next"})
    elif nu and be is not None and not pl.get("equity_ladder"):
        lv.append({"px": be, "lab": "breakeven stop" if nu == 1 else f"ratchet · R{nu-1}", "kind": "ratchet", "state": "next"})
    elif not nu:
        lv += [{"px": pl["dn"][i], "lab": f"L{i+1} · " + ("all out" if i == 1 else f"{cf[i]}%"), "kind": "stop", "state": CK.rung_state(i, nd)} for i in range(min(2, len(pl["dn"])))]
    return lv
def exits_table():
    """The Exits tab shows the mechanism that ACTUALLY exits each position (Brad 2026-09-21: the tab drew one generic 20-30-30-20
    ladder for everything, but only the non-exempt legs ride it). One card per governing mechanism:
      ladder  - per-leg auto-ladder (ladder_exec.py)          bwunit - buy-write UNIT ladder, stock + call together (exit_guard.py)
      levels  - desk stop / targets in exit_levels (exit_guard) none   - NO price exit: only the time rung (+ suggested vol-scaled levels)
    Every card carries the time exit. The banner flags what needs a decision, not rungs the engine will fire by itself."""
    if not open_live: return '<div class="empty">No open positions  nothing to exit.</div>'
    try: SUG = json.loads((BASE / "web" / "data" / "exit_suggest.json").read_text(encoding="utf-8")).get("pos", {})
    except Exception: SUG = {}
    byid = {p.get("id"): p for p in open_live}
    def f2(v): return f"{v:,.4f}".rstrip("0").rstrip(".") if abs(v) < 20 else f"{v:,.2f}"
    def pct(a, b): return (a / b - 1) * 100 if b else 0.0
    def hz_line(sp):
        hz = int(sp.get("horizon_d") or 0) + int(sp.get("horizon_ext") or 0); don = int(sp.get("days_on") or _tp_days(sp.get("id")) or 0)
        if sp.get("horizon_src") == "expiry": return f'<span class="xtime">Time: runs to option expiry, <b>{sp.get("expiry", "")}</b> (day {don})</span>', False
        if not hz: return '<span class="xtime">Time: no horizon set</span>', False
        due = don >= hz; soon = hz - 2 <= don < hz
        c = "#f85149" if due else ("#e3b341" if soon else "#8b98a8")
        return (f'<span class="xtime" style="color:{c}">Time exit: day {don} of {hz}'
                + (" &mdash; <b>DUE</b>" if due else (" &mdash; due soon" if soon else "")) + ("  (extended once, rung fired)" if sp.get("horizon_ext") else "") + '</span>'), (due or soon)
    def mech(txt, col): return f'<span class="xmech" style="color:{col};border-color:{col}55;background:{col}14">{txt}</span>'
    def head(p, extra_pnl=None):
        pnl = extra_pnl if extra_pnl is not None else (p.get("pnl") or 0)
        return (f'<div class="xh"><span class="pos">{p["sym"]}</span><span class="xmark">{p["entry"]} &rarr; {p["mark"]}</span>'
                f'<span class="xpnl {cls(pnl)}">{money(pnl, True)}</span></div>')
    def nxt(parts): return '<div class="xnext">' + " &nbsp;&middot;&nbsp; ".join(x for x in parts if x) + '</div>' if any(parts) else ""

    groups = {"none": [], "levels": [], "bwunit": [], "ladder": [], "hedge": [], "pairs": CK.pair_cards(BOOK, _ctx)}
    n_due = 0
    for p in open_live:
        sp = _spec.get(p.get("id"), {}); pid = p.get("id") or ""
        if sp.get("pending"): continue
        if pid in BOOK.pair_ids: continue                  # ratio-pair legs: shown once, as the pair (below), with the ratio's ladder
        tline, tflag = hz_line(sp); n_due += 1 if tflag else 0
        pl = exit_plan(p)
        if pl and pl.get("hedge"):
            groups["hedge"].append(f'<div class="xcard">{head(p)}<div class="xsub">{mech("HEDGE", "#9aa7b8")} Index hedge, not laddered. Protective stop if QQQ &gt; <b>{pl["stop"]:,.2f}</b>.</div>{tline}</div>')
            continue
        # ---- buy-write: ONE card per unit, keyed on the stock leg; the call leg is folded in ----
        if pid.endswith("_bw_cc"): continue
        if pid.endswith("_bw_stk"):
            cc_id = pid[:-4] + "_cc"; cc = byid.get(cc_id); ccs = _spec.get(cc_id, {})
            lots0 = int(sp.get("bw_lots") or ccs.get("orig_qty") or ccs.get("contracts") or 1); lots = int((ccs.get("contracts") if ccs.get("contracts") is not None else ccs.get("shares")) or 0)
            nu, nd = len(sp.get("tp_fired") or []), len(sp.get("cl_fired") or [])
            e = float(sp.get("entry_prem")); v = _num(p["mark"]); up = pl["up"] if pl else []; dn = pl["dn"] if pl else []
            trail = (e if nu == 1 else up[nu - 2]) if nu else None
            unit_pnl = (p.get("pnl") or 0) + ((cc or {}).get("pnl") or 0)
            k = sp.get("strike") or ccs.get("strike") or ccs.get("short_strike")
            parts = [(f'next take: <b>R{nu+1} {f2(up[nu])}</b> ({pct(up[nu], v):+.1f}%)' if nu < 4 and up else "all take-profit rungs done"),
                     (f'trailing stop: <b>{f2(trail)}</b> ({pct(trail, v):+.1f}%)' if trail else (f'cut: <b>L{nd+1} {f2(dn[nd])}</b> ({pct(dn[nd], v):+.1f}%)' if nd < 4 and dn else ""))]
            groups["bwunit"].append(
                f'<div class="xcard">{head(p, unit_pnl)}'
                f'<div class="xsub">{mech("BUY-WRITE UNIT", "#a371f7")} Stock + short {k} call exit <b>together</b>: each tranche sells the shares and buys back the matching calls. '
                f'<b>{lots0 - lots} of {lots0}</b> lot(s) out. Rungs are the stock\'s.</div>'
                f'<div class="vbw">{CK.vboard([{"px": up[i], "lab": f"R{i+1} · {FRAC[i]}%", "kind": "take", "state": CK.rung_state(i, nu)} for i in range(len(up))] + ([{"px": trail, "lab": "trailing stop", "kind": "ratchet", "state": "next"}] if trail else [{"px": dn[i], "lab": f"L{i+1} · " + ("all out" if i == 1 else f"{FRAC[i]}%"), "kind": "stop", "state": CK.rung_state(i, nd)} for i in range(min(2, len(dn)))]), v, e, "stock price")}</div>'
                f'{nxt(parts)}{hz_line({**sp, "expiry": sp.get("expiry") or ccs.get("expiry", "")})[0]}</div>')      # the expiry lives on the call leg
            continue
        # ---- futures margin ladder (exit_guard 1b, Brad 2026-09-22) ----
        fl = sp.get("fm_ladder")
        if sp.get("asset_class") == "future" and fl and fl.get("margin"):
            _e = float(sp.get("entry_prem")); _m = float(sp.get("mult") or 1); _sg = -1 if p.get("side") == "Short" else 1; mg = float(fl["margin"])
            at = lambda r: _e + _sg * r / 100 * mg / _m                       # price where the reading = r
            R = fl.get("last", 0); TP = [(20, 25), (30, 35), (40, 45), (50, 55), (70, 80), (90, 100)]; SL = [(-20, 50), (-40, 100)]
            dtp, dsl = set(fl.get("tp") or []), set(fl.get("sl") or [])
            nxt_i = min([i for i in range(len(TP)) if i not in dtp] or [99])
            tr = "".join(f'<div class="rung {"rdone" if i in dtp else ("rnext" if i == nxt_i else "")}"><span class="rf">+{r} &middot; {c}%</span><span class="rl">{f2(at(r))}</span></div>' for i, (r, c) in enumerate(TP))
            sr = "".join(f'<div class="rung {"rdone" if i in dsl else ("rnext" if i == min([x for x in range(2) if x not in dsl] or [99]) else "")}"><span class="rf">{r} &middot; {c}%</span><span class="rl">{f2(at(r))}</span></div>' for i, (r, c) in enumerate(SL))
            base = int(fl.get("base_qty") or 0); left = int((sp.get("contracts") if sp.get("contracts") is not None else sp.get("shares")) or 0)
            _sr = fl.get("stop_R")
            parts = [f'reading <b>{R:+.0f}</b>', (f'next take <b>+{TP[nxt_i][0]}</b> at {f2(at(TP[nxt_i][0]))}' if nxt_i < 99 else "all takes done"),
                     (f'<b style="color:#f0b429">ratchet stop +{_sr:g}</b> at {f2(at(_sr))} (zone banked)' if _sr is not None else f'stop <b>-20</b> at {f2(at(-20))}')]
            groups["levels"].append(
                f'<div class="xcard">{head(p)}<div class="xsub">{mech("FUTURES MARGIN LADDER", "#f0b429")} Reading = P&amp;L per contract / margin per contract x 100 '
                f'(margin ${mg:,.0f}/ct). Take-profits are cumulative % of the {base} contracts held when the ladder armed; <b>{base - left} of {base}</b> out. '
                f'Once a zone is banked the balance carries a <b>ratchet stop at the zone below</b> (zone 1 &rarr; +10). Levels are replayed over the 1-min tape since the last check, so an overnight crossing fills at its own rung.</div>'
                f'<div class="vbw">{CK.vboard([{"px": at(r), "lab": f"+{r} · {c}%", "kind": "take", "state": ("done" if i in dtp else ("next" if i == nxt_i else "pend"))} for i, (r, c) in enumerate(TP)] + ([{"px": at(_sr), "lab": f"ratchet +{_sr:g}", "kind": "ratchet", "state": "next"}] if _sr is not None else [{"px": at(r), "lab": f"{r} · " + ("all" if c == 100 else f"{c}%"), "kind": "stop", "state": ("done" if i in dsl else ("next" if i == min([x for x in range(2) if x not in dsl] or [99]) else "pend"))} for i, (r, c) in enumerate(SL)]), _num(p["mark"]), _e, "futures price")}</div>'
                f'{nxt(parts)}{tline}</div>')
            continue
        # ---- desk levels ----
        xl = sp.get("exit_levels")
        if xl:
            done = set(sp.get("xl_fired") or []); v = _num(p["mark"]); st = xl.get("stop"); tg = xl.get("targets") or []
            tr = "".join(f'<div class="rung {"rdone" if i in done else ("rnext" if i == min([x for x in range(len(tg)) if x not in done] or [99]) else "")}"><span class="rf">to {c}%</span><span class="rl">{f2(lv)}</span></div>' for i, (lv, c) in enumerate(tg))
            parts = [f'stop <b>{f2(st)}</b> ({pct(st, v):+.1f}%)' if st is not None else "no stop set"]
            nx = [lv for i, (lv, c) in enumerate(tg) if i not in done]
            if nx: parts.append(f'next target <b>{f2(nx[0])}</b> ({pct(nx[0], v):+.1f}%)')
            _src = f' <span style="color:#8b98a8">Set: {xl["src"]}.</span>' if xl.get("src") else ""
            groups["levels"].append(
                f'<div class="xcard">{head(p)}<div class="xsub">{mech("DESK LEVELS", "#39c5cf")} Resting stop and targets, checked every half-hour pass (fills at the level, or the open on a gap).{_src}</div>'
                f'<div class="vbw">{CK.vboard([{"px": lv, "lab": f"target · to {c}%", "kind": "take", "state": ("done" if i in done else ("next" if i == min([x for x in range(len(tg)) if x not in done] or [99]) else "pend"))} for i, (lv, c) in enumerate(tg)] + ([{"px": st, "lab": "stop · all out", "kind": "stop", "state": "next"}] if st is not None else []), v, float(sp.get("entry_prem") or 0) or None, "price")}</div>'
                f'{nxt(parts)}{tline}</div>')
            continue
        # ---- nothing but time ----
        if sp.get("ladder_exempt") and not sp.get("pair_ladder") and not sp.get("pair_lead") and sp.get("horizon_src") != "expiry":
            g = SUG.get(pid)
            if g:                                      # volatility refreshes nightly; the LEVELS re-anchor to the live mark every pass
                g = dict(g); _v = _num(p["mark"]); _e = float(sp.get("entry_prem")); _sg = 1 if p.get("side") == "Long" else -1
                _n = int((sp.get("contracts") if sp.get("contracts") is not None else sp.get("shares")) or 0); _m = float(sp.get("mult") or 1); _a = g["atr"]
                _pl = lambda px: round((px - _e) * _sg * _m * _n)
                g.update(stop=_v - _sg * 2 * _a, stop1=_v - _sg * _a, targets=[[_v + _sg * 2 * _a, 50], [_v + _sg * 3.5 * _a, 100]], fav_atr=round((_v - _e) * _sg / _a, 1))
                g.update(pnl_stop=_pl(g["stop"]), pnl_stop1=_pl(g["stop1"]))
                t1, t2 = g["targets"][0][0], g["targets"][1][0]
                sug = (f'<div class="xsug"><div class="xsugh">Suggested &mdash; sized to its own volatility ({g["how"]}: <b>{f2(g["atr"])}</b>, {g["atr_pct"]}% a day; '
                       f'it is {g["fav_atr"]:+.1f} ATR in its favour)</div>'
                       f'<div class="xrow"><div class="xlab up">Targets</div><div class="rungs tp"><div class="rung"><span class="rf">50% &middot; +2 ATR</span><span class="rl">{f2(t1)}</span></div>'
                       f'<div class="rung"><span class="rf">rest &middot; +3.5 ATR</span><span class="rl">{f2(t2)}</span></div></div></div>'
                       f'<div class="xrow"><div class="xlab dn">Stop</div><div class="rungs cl"><div class="rung"><span class="rf">2 ATR &middot; P&amp;L there</span><span class="rl">{f2(g["stop"])} <span class="xs">{money(g["pnl_stop"], True)}</span></span></div>'
                       f'<div class="rung"><span class="rf">tighter 1 ATR &middot; P&amp;L there</span><span class="rl">{f2(g["stop1"])} <span class="xs">{money(g["pnl_stop1"], True)}</span></span></div></div></div>'
                       f'<div class="xsugf">Not live. Nothing fires until you set levels &mdash; then the half-hour pass enforces them.</div></div>')
            else:
                sug = '<div class="xsugf">No volatility read yet (runs nightly with IBKR up).</div>'
            groups["none"].append(f'<div class="xcard xnone">{head(p)}<div class="xsub">{mech("NO PRICE EXIT", "#f85149")} Not on the auto-ladder and no desk levels &mdash; <b>only the time rung will close it</b>.</div>{sug}{tline}</div>')
            continue
        # ---- per-leg auto-ladder ----
        if not pl: continue
        nu, nd = _fired(p); v = _num(p["mark"])
        stat, col = exit_status(p)
        sp_ = _spec.get(p.get("id"), {}); mex = sp_.get("manual_exits"); mex_html = ""
        if mex:
            parts_ = "  ".join(f'{x["pct"]}% @ {x["px"]:,.2f}' for x in mex); liq = sum(x["pct"] for x in mex)
            mex_html = f'<div class="xliq"> LIQUIDATED {parts_} &nbsp;&nbsp; <b>{sp_.get("pct_left", 100 - liq)}% position remaining</b></div>'
        _r1 = _r1_stage(p, pl, sp)
        be = (_r1[3] if _r1 else float(sp.get("entry_prem"))) if nu == 1 else (pl["up"][nu - 2] if nu >= 2 else None)
        parts = [(f'next take: <b>R{nu+1} {f2(pl["up"][nu])}</b> ({pct(pl["up"][nu], v):+.1f}%)' if nu < 4 else "all take-profit rungs done"),
                 (((f'R1 re-test: <b>{f2(_r1[0])}</b> takes 50% ({pct(_r1[0], v):+.1f}%) &nbsp;&middot;&nbsp; ' if (_r1 and _r1[4] and not _r1[5]) else "")
                   + f'stop now: <b>{f2(be)}</b> ({pct(be, v):+.1f}%, {("R1/entry midpoint" + (" - final 30%" if _r1 and _r1[5] else "")) if nu == 1 else "locks R" + str(nu - 1)})') if be is not None
                  else (f'first cut: <b>L{nd+1} {f2(pl["dn"][nd])}</b> ({pct(pl["dn"][nd], v):+.1f}%)' if nd < 4 else ""))]
        groups["ladder"].append(
            f'<div class="xcard">{head(p)}<div class="xsub">{mech("AUTO-LADDER", "#3fb950")} 20-30-30-20 off the session high/low prints; fires by itself on the half-hour pass. '
            f'<span style="color:{col};font-weight:800">{stat}</span></div>{mex_html}'
            f'<div class="vbw">{CK.vboard(_ladder_levels(pl, nu, nd, sp, be, _r1), (pl.get("uspot") if pl.get("equity_ladder") else v), (sp.get("underlying_entry") if pl.get("equity_ladder") else float(sp.get("entry_prem") or 0)), ("stock price" if (pl.get("index") or pl.get("equity_ladder")) else "option value"))}</div>'
            f'{nxt(parts)}{tline}</div>')

    nn = len(groups["none"])
    if nn:
        banner = f'<div class="xbanner hit">{nn} position{"s" if nn > 1 else ""} with <b>no price exit</b> &mdash; only the time rung closes {"them" if nn > 1 else "it"}. Suggested levels below; set yours and they go live on the next pass.</div>'
    else:
        banner = '<div class="xbanner ok">Every position has a price exit.</div>'
    if n_due: banner += f'<div class="xbanner warn">{n_due} position{"s" if n_due > 1 else ""} at or near the time exit.</div>'
    summ = (f'<div class="xsum"><span><b>{len(groups["ladder"])}</b> auto-ladder</span><span><b>{len(groups["pairs"])}</b> ratio pairs</span><span><b>{len(groups["bwunit"])}</b> buy-write units</span>'
            f'<span><b>{len(groups["levels"])}</b> on desk levels</span><span class="{"dn" if nn else ""}"><b>{nn}</b> no price exit</span></div>')
    sec = lambda k, t, d: (f'<div class="xgh">{t}<span>{d}</span></div><div class="xgrid">{"".join(groups[k])}</div>' if groups[k] else "")
    return (banner + summ
            + sec("none", "No price exit", "decide levels")
            + sec("levels", "Desk levels", "your stop and targets, enforced")
            + sec("pairs", "Ratio pairs", "one ladder on the ratio, both legs together")
            + sec("bwunit", "Buy-write units", "stock and call exit together")
            + sec("ladder", "Auto-ladder", "fires by itself")
            + sec("hedge", "Hedges", ""))

# ── DESK: deployments — today's ORDER BLOTTER (every fill/add/trim/cut) ───────
_ACT_COL = {"open": "#2ea043", "buy": "#2ea043", "add": "#2ea043", "sell": "#f85149",
            "trim": "#d29922", "cut": "#f85149", "strike": "#388bfd", "roll": "#a371f7"}
def _act_badge(a):
    c = _ACT_COL.get(a, "#8b949e")
    return f'<span class="badge" style="background:{c}22;color:{c};border:1px solid {c}66">{a.upper()}</span>'
def _order_row(o):
    sign = "+" if o["action"] in ("open", "buy", "add") else "−"
    px = f'@ {o["px"]:,.2f}' if isinstance(o.get("px"), (int, float)) else ""
    usd = f'${o["usd"]:,.0f}' if o.get("usd") is not None else "—"
    rlz = o.get("realized")
    rtd = (f'<td class="num {cls(rlz)}">{money(rlz, True)}</td>' if rlz is not None else '<td class="num dim">—</td>')
    tm = o["ts"][5:] if len(o.get("ts", "")) > 10 else o.get("ts", "")   # MM-DD HH:MM (session can cross midnight)
    det = f'<div class="fl" style="font-size:10px;color:#9aa7b8;margin-top:2px;min-width:0">{o["detail"]}</div>' if o.get("detail") else ""
    return (f'<tr><td class="fl">{tm}</td><td>{_act_badge(o["action"])}</td>'
            f'<td class="pos">{o["sym"]}{det}</td><td class="tag">{o.get("kind","")}</td>'
            f'<td class="num">{sign}{o["qty"]} {o["unit"]} <span class="dim">{px}</span></td>'
            f'<td class="num">{usd}</td>{rtd}</tr>')
def _blotter_table(rows_html):
    return ('<div class="tw"><table><thead><tr><th>Time</th><th>Action</th><th>Order</th><th>Type</th>'
            f'<th>Qty</th><th>Notional</th><th>Realized</th></tr></thead><tbody>{rows_html}</tbody></table></div>')
def deployments():
    from datetime import timedelta
    _now = datetime.now()                                        # settlement session = most recent 5pm ET → now
    _cut = _now.replace(hour=17, minute=0, second=0, microsecond=0)
    if _now < _cut: _cut -= timedelta(days=1)
    CUTOFF = _cut.strftime("%Y-%m-%d %H:%M")
    _sd = _cut + timedelta(days=1); _settle = _sd.strftime("%b ") + str(_sd.day)
    session = sorted([o for o in order_log if o.get("ts", "") >= CUTOFF], key=lambda o: o["ts"], reverse=True)
    _eq = lambda o: str(o.get("kind", "")).lower() not in ("future", "futures")      # futures notional (RBOB = $134k/ct) is not cash moved
    bought = sum((o.get("usd") or 0) for o in session if o["action"] in ("open", "buy", "add") and _eq(o))
    sold = sum((o.get("usd") or 0) for o in session if o["action"] in ("sell", "trim", "cut", "cover") and _eq(o))
    nfut = sum(int(o.get("qty") or 0) for o in session if not _eq(o))
    rlz = sum((o.get("realized") or 0) for o in session if o.get("realized") is not None)
    anyrlz = any(o.get("realized") is not None for o in session)
    summary = (f'<div class="dsum">'
               f'<div class="dc"><span class="dl">Orders · {_settle} session</span><span class="dv">{len(session)}</span></div>'
               f'<div class="dc"><span class="dl">Bought</span><span class="dv up">${bought:,.0f}</span></div>'
               f'<div class="dc"><span class="dl">Sold / trimmed</span><span class="dv dn">${sold:,.0f}</span></div>'
               f'<div class="dc"><span class="dl">Futures traded</span><span class="dv">{nfut} ct</span></div>'
               f'<div class="dc"><span class="dl">Realized</span><span class="dv {cls(rlz) if anyrlz else "dim"}">{money(rlz, True) if anyrlz else "—"}</span></div>'
               f'</div>')
    working = [p for p in live if p.get("pending")]
    working_html = ""
    if working:
        wrows = "".join(
            f'<tr><td class="pos">{p["sym"]}</td><td class="{"lng" if p["side"]=="Long" else "sht"}">{p["side"]}</td>'
            f'<td class="tag">{p["kind"]}</td><td class="num">{p["size"]}</td><td class="num">{p["entry"]}</td>'
            f'<td><span class="badge pend">● WORKING</span></td></tr>' for p in working)
        working_html = ('<div class="dsec">⏳ Working orders</div><div class="tw"><table><thead><tr><th>Order</th>'
                        '<th>Side</th><th>Type</th><th>Size</th><th>Order price</th><th>Status</th></tr></thead>'
                        f'<tbody>{wrows}</tbody></table></div>')
    queued_html = (CK.working_html(_ctx) +
                   '<div class="dnote">⚙ <b>Standing automation</b>, every half hour 08:00-16:00: marks &rarr; the 20-30-30-20 auto-ladder &rarr; exit guard '
                   '(desk levels, buy-write units, the futures margin ladder replayed over the 1-min tape) &rarr; time exits &rarr; the ratio-pair ladder. '
                   'Every fill posts to the blotter below the moment it happens.</div>')
    if session:
        blotter = (f'<div class="dsec">Fills · {_settle} settlement session <span class="dim" style="font-weight:400">(since {CUTOFF} ET · prior-day trades excluded)</span></div>'
                   + _blotter_table("".join(_order_row(o) for o in session)))
    else:
        blotter = (f'<div class="dsec">Fills · {_settle} session</div><div class="empty">No orders this settlement session yet — '
                   'they post here as they execute.</div>')
    return summary + working_html + queued_html + blotter

# ── DESK: staged tranche — PENDING DEPLOYMENT (queued, not yet filled) ────────
def _sidecol(s):
    return "#3fb950" if s == "LONG" else ("#f85149" if s == "SHORT" else "#39c5cf")
def pending_deployment():
    if not slate or not slate.get("cash"):
        return ""
    t = slate["totals"]
    hd = (f'<div class="dsum">'
          f'<div class="dc"><span class="dl">Staged positions</span><span class="dv">{t["n"]}</span></div>'
          f'<div class="dc"><span class="dl">Capital</span><span class="dv">${t["capital"]:,.0f}</span></div>'
          f'<div class="dc"><span class="dl">Gross exposure</span><span class="dv">${t["gross"]:,.0f} <span class="dim" style="font-size:11px">({t["gross_lev"]}:1)</span></span></div>'
          f'<div class="dc"><span class="dl">Risk at stops</span><span class="dv dn">${t["risk"]:,.0f}</span></div>'
          f'</div>')
    def _row(sym, side, typ, size, entry, win, med, dur, ticket, filled=False):
        sc = _sidecol(side)
        badge = ('<span class="badge" style="background:#2ea04322;color:#3fb950;border:1px solid #2ea04366">✓ FILLED</span>'
                 if filled else '<span class="badge pend">● PENDING</span>')
        return (f'<tr><td class="pos">{sym}<div class="fl" style="font-size:10px;color:#9aa7b8;margin-top:2px">{ticket}</div></td>'
                f'<td style="color:{sc};font-weight:700">{side}</td><td class="tag">{typ}</td>'
                f'<td class="num">${size:,.0f}</td><td class="num">{win}% · {med:+.1f}%</td>'
                f'<td class="num dim">{dur}</td><td>{badge}</td></tr>')
    head = ('<div class="tw"><table><thead><tr><th>Order</th><th>Side</th><th>Type</th>'
            '<th>Size</th><th>Edge (win·med)</th><th>Hold</th><th>Status</th></tr></thead><tbody>')
    cash_rows = "".join(_row(c["sym"], c["side"], ("PAIR" if c["kind"]=="pair" else "EQUITY"),
                             c["alloc"], c.get("entry",""), c["win"], c["med"], c["dur"], c["ticket"])
                        for c in slate["cash"])
    filled = [f for f in slate["futures"] if f.get("status") == "filled"]
    pend_fut = [f for f in slate["futures"] if f.get("status") != "filled"]
    def _futrow(f):
        fp = f.get("fill_px")
        tk = (f'{f["side"]} {f["contracts"]} {f["sym"]} @ {fp:,.2f} — filled {f.get("fill_time","")}'
              if f.get("status") == "filled" and fp else f["ticket"])
        return _row(f"{f['sym']} · {f['name']}", f["side"], "FUTURE", f["margin"], f.get("entry",""),
                    f["win"], f["med"], f["dur"], tk, filled=(f.get("status") == "filled"))
    filled_tbl = (f'<div class="dsec">✓ Filled at the globex open · <span style="color:#3fb950">now live</span> '
                  f'<span class="dim" style="font-weight:400">— provisional prices, pending broker prints</span></div>'
                  f'{head}{"".join(_futrow(f) for f in filled)}</tbody></table></div>' if filled else "")
    fut_pend_tbl = (f'<div class="dsec">Futures sleeve · commodities still pending (sessions not yet open)</div>'
                    f'{head}{"".join(_futrow(f) for f in pend_fut)}</tbody></table></div>' if pend_fut else "")
    cash_tbl = f'<div class="dsec">Cash sleeve · equities &amp; ratio spreads (pending — next session)</div>{head}{cash_rows}</tbody></table></div>'
    nf = len(filled)
    note = (f'<div class="dnote">🚀 <b>Staged tranche.</b> {t["n"]} positions sized to '
            f'<b>${slate["target"]:,.0f}</b> (85% of the ${slate["book"]:,.0f} book @ {slate["leverage"]} margin-based leverage). '
            f'<b style="color:#3fb950">{nf} commodity futures filled</b> at the 9pm globex open (CL/HO/PA long · SI/PL short — '
            f'<b>provisional at Fri 8/28 settle, awaiting broker fills to true up</b>); the remaining futures + cash names are '
            f'queued for their next session and drop into the blotter as they execute. '
            f'Futures "Size" shows margin; gross exposure incl. the levered overlay is ${t["gross"]:,.0f}.</div>')
    return (f'<div class="sec" style="margin-top:8px"><h2>🚀 Pending deployment · staged tranche</h2>'
            f'<div class="d">A new tranche from the Daily-Testing + Spread-Lab scans — best-probability ideas that cleared a confirming forward edge.</div></div>'
            + hd + filled_tbl + fut_pend_tbl + cash_tbl + note)

# ── DESK: current book (positions & exposure — NO P&L) ───────────────────────
def book_table():
    if not open_live:
        return '<div class="empty">Flat — <b>no open positions</b>. The tighter model begins <b>Mon Aug 3, 2026</b>; new trades appear here the moment they\'re registered.</div>'
    def xs(p):
        s, c = exit_status(p); return f'<td class="fl" style="color:{c};font-weight:700">{s}</td>'
    rows = "".join(
        f'<tr><td class="pos">{p["sym"]}</td><td class="{"lng" if p["side"]=="Long" else "sht"}">{p["side"]}</td>'
        f'<td class="tag">{p["kind"]}</td><td class="num">{p["size"]}</td><td class="num">{p["entry"]}</td>'
        f'<td class="num">{p["mark"]}</td><td class="num">{p["open_pct"]}%</td>'
        f'{xs(p)}</tr>' for p in open_live)
    return ('<div class="tw"><table><thead><tr><th>Position</th><th>Side</th><th>Type</th><th>Size</th><th>Entry</th>'
            f'<th>Mark</th><th>Left</th><th>Next exit</th></tr></thead><tbody>{rows}</tbody></table></div>')

# ── P&L: open positions with mark-to-market P&L ──────────────────────────────
def open_pnl_table():
    if not live:
        return '<div class="empty">No open positions — nothing marked to market.</div>'
    def _open(p): return p.get("open_pnl", (p["pnl"] or 0) - (p.get("realized") or 0))   # true mark-to-market leg
    rows = "".join(
        f'<tr onclick="tpOpen(\'{p["id"]}\')" style="cursor:pointer" title="click for the day-by-day P&amp;L chart"><td class="pos">{p["sym"]}{("<span style=\"color:#f0883e;font-size:11px\"> · incl. "+money(p.get("realized") or 0, True)+" realized (partial close)</span>") if (p.get("realized") or 0) else ""}</td>'
        f'<td class="{"lng" if p["side"]=="Long" else "sht"}">{p["side"]}</td>'
        f'<td class="num">{p["size"]}</td><td class="num">{p["entry"]}</td><td class="num">{p["mark"]}</td>'
        f'<td class="num">{p["open_pct"]}%</td><td class="num {cls(p["pnl"])}">{money(p["pnl"], True)}</td>'
        f'<td class="num">{_tp_daycell(p["id"])}</td><td>{_spark_svg(p["id"])}</td></tr>' for p in open_live)
    open_sum = sum(_open(p) for p in open_live)
    rlz_sum  = sum((p.get("realized") or 0) for p in live)   # includes fully-closed trades (now on the Completed tab)
    tot_sum  = sum((p["pnl"] or 0) for p in live)
    if rlz_sum:
        rows += (f'<tr class="sumr"><td class="pos">Open P&amp;L · mark-to-market</td><td></td><td></td><td></td><td></td><td></td>'
                 f'<td class="num {cls(open_sum)}">{money(open_sum, True)}</td><td></td><td></td></tr>'
                 f'<tr class="sumr"><td class="pos">Realized · since Aug 3 (open + closed trades)</td><td></td><td></td><td></td><td></td><td></td>'
                 f'<td class="num {cls(rlz_sum)}">{money(rlz_sum, True)}</td><td></td><td></td></tr>'
                 f'<tr class="sumr"><td class="pos"><b>Total P&amp;L</b></td><td></td><td></td><td></td><td></td><td></td>'
                 f'<td class="num {cls(tot_sum)}"><b>{money(tot_sum, True)}</b></td><td></td><td></td></tr>')
    else:
        rows += (f'<tr class="sumr"><td class="pos">Open P&amp;L</td><td></td><td></td><td></td><td></td><td></td>'
                 f'<td class="num {cls(tot_sum)}"><b>{money(tot_sum, True)}</b></td><td></td><td></td></tr>')
    return ('<div class="tw"><table><thead><tr><th>Position</th><th>Side</th><th>Size</th><th>Entry</th>'
            f'<th>Mark</th><th>Open</th><th>$ P&amp;L</th><th>Days</th><th>Trade P&amp;L · daily</th></tr></thead><tbody>{rows}</tbody></table></div>')

def lib_table():
    order = sorted(lib, key=lambda p: (p["realized"] if p["realized"] is not None else -1e9), reverse=True)
    rows = "".join(
        f'<tr><td class="pos">{p["sym"]}</td><td class="{"lng" if p["side"]=="Long" else "sht"}">{p["side"]}</td>'
        f'<td class="tag">{p.get("kind","")}</td><td class="num">{p["entry"]}</td><td class="fl">{fills_html(p["fills"])}</td>'
        f'<td class="num {cls(p["realized"])}">{money(p["realized"], True) if p["realized"] is not None else "—"}</td>'
        f'<td class="cl">✕ closed</td></tr>' for p in order)
    return ('<div class="tw"><table><thead><tr><th>Position</th><th>Side</th><th>Type</th><th>Entry</th>'
            f'<th>Full fill path</th><th>Realized</th><th></th></tr></thead><tbody>{rows}</tbody></table></div>')

# ── COMPLETED (own tab): August trades exited in full — realized P&L ──────────
_MON = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
def _fmtd(ts):
    d = (ts or "").split(" ")[0]
    try:
        y, m, day = d.split("-"); return f"{_MON[int(m)]} {int(day)}"
    except Exception:
        return d or "—"
def completed_table():
    if not closed_live:
        return '<div class="empty">No trades exited in full yet this month — completed trades land here with their realized P&amp;L.</div>'
    def exitnote(p):
        n = (_spec.get(p["id"], {}) or {}).get("note", "")
        return (n[:160] + "…") if len(n) > 160 else n
    # exit date per closed position = last closing fill (sell/trim/cut) in the blotter
    _exit_ts = {}
    for o in order_log:
        if o.get("action") in ("sell", "trim", "cut") and o.get("id"):
            if o.get("ts", "") > _exit_ts.get(o["id"], ""): _exit_ts[o["id"]] = o["ts"]
    def _exitts(p): return _exit_ts.get(p["id"], "") or ((p.get("fills") or [{}])[0].get("dt", "") if p.get("fills") else "")
    ordered = sorted(closed_live, key=_exitts, reverse=True)   # most recently closed first
    rows = "".join(
        f'<tr onclick="tpOpen(\'{p["id"]}\')" style="cursor:pointer" title="click for the day-by-day P&amp;L chart"><td class="fl" style="white-space:nowrap">{_fmtd(_exitts(p))}</td>'
        f'<td class="pos">{p["sym"]}</td><td class="{"lng" if p["side"]=="Long" else "sht"}">{p["side"]}</td>'
        f'<td class="tag">{p["kind"]}</td><td class="num">{p["entry"]}</td>'
        f'<td class="num">{_tp_days(p["id"])}d</td><td>{_spark_svg(p["id"])}</td>'
        f'<td class="num {cls(p.get("realized") or 0)}"><b>{money(p.get("realized") or 0, True)}</b></td>'
        f'<td class="fl">{exitnote(p)}</td></tr>' for p in ordered)
    tot = sum((p.get("realized") or 0) for p in closed_live)
    rows += (f'<tr class="sumr"><td></td><td class="pos"><b>August realized · closed</b></td><td></td><td></td><td></td><td></td><td></td>'
             f'<td class="num {cls(tot)}"><b>{money(tot, True)}</b></td><td></td></tr>')
    return ('<div class="tw"><table><thead><tr><th>Closed</th><th>Trade</th><th>Side</th><th>Type</th><th>Entry</th><th>Days</th><th>Trade P&amp;L · daily</th>'
            f'<th>Realized P&amp;L</th><th>Exit</th></tr></thead><tbody>{rows}</tbody></table></div>')

n_pend = sum(1 for p in live if p.get("pending"))
n_fill = len(live) - n_pend
wr = st.get("win_rate")

CSS = """<style>
:root{--bg:#090c11;--panel:#0d1219;--panel2:#11161e;--line:#1c2430;--line2:#26313f;--text:#e6edf3;--body:#c9d3df;--muted:#9aa7b8;--faint:#6b7686;
 --gold:#d4a24e;--pos:#3fb950;--neg:#f85149;--warn:#e3b341;--info:#7aa2c8;--eq:#58a6ff;--opt:#bc8cff;--fut:#56d4c0;--pair:#ff8fb1}
*{box-sizing:border-box}
body{margin:0;background:#090c11;color:#c9d3df;font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14px;-webkit-font-smoothing:antialiased}
.num,.dv,.axl,.eqlab,.hv{font-variant-numeric:tabular-nums}
.top{position:sticky;top:0;z-index:9;display:flex;flex-wrap:wrap;align-items:center;gap:6px 16px;padding:10px 22px;background:#0b0f15;border-bottom:1px solid #1c2430}
.brand{font-weight:800;font-size:16px;color:#e8eef5;text-decoration:none} .brand .aq{color:#d4a24e} .brand .t{color:#39c5cf}
.nav{display:flex;flex-wrap:wrap;gap:2px;margin-left:4px} .nav a{color:var(--muted);text-decoration:none;font-size:13px;font-weight:700;padding:6px 12px;border-radius:7px} .nav a:hover{background:#161c25;color:var(--text)} .nav a.on{color:var(--text);background:#161c25;box-shadow:inset 0 -2px 0 var(--gold)}
.asof{margin-left:auto;color:var(--muted);font-size:12px}
.wrap{max-width:1180px;margin:0 auto;padding:20px 22px 40px}
.up{color:#3fb950} .dn{color:#f85149} .dim{color:var(--muted)}
.dstrip{display:flex;flex-wrap:wrap;gap:22px;align-items:center;background:linear-gradient(135deg,#101720,#0c1116);border:1px solid #26313f;border-radius:14px;padding:14px 22px;margin-bottom:14px}
.dstrip .hl{font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-weight:700}
.dstrip .v{font-size:19px;font-weight:800;color:#e8eef5}
.hero{display:flex;flex-wrap:wrap;align-items:center;gap:26px;background:linear-gradient(135deg,#101720,#0c1116);border:1px solid #26313f;border-radius:14px;padding:16px 22px;margin-bottom:14px}
.hero .hl{font-size:10.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);font-weight:700}
.hero .hv{font-size:36px;font-weight:800;color:#e8eef5;line-height:1.05}
.hstat{display:flex;flex-direction:column;gap:1px} .hstat .s{font-size:11px;color:var(--muted)} .hstat .v{font-size:17px;font-weight:800}
.dashrow{display:grid;grid-template-columns:repeat(3,1fr) 1.5fr;gap:12px;margin-bottom:8px}
.dial{background:#11161e;border:1px solid #1e2732;border-radius:12px;padding:12px 10px 10px;text-align:center}
.dl{font-size:10px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:700}
.gsvg{width:100%;max-width:170px;height:auto;display:block;margin:4px auto 0}
.dv{font-size:24px;font-weight:800;color:#e8eef5;margin-top:-6px} .dv .u{font-size:12px;color:var(--muted);font-weight:700}
.ds{font-size:10px;color:var(--muted);margin-top:2px}
.compbox{background:#11161e;border:1px solid #1e2732;border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;justify-content:center}
.compbox .dl{margin-bottom:9px}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chip{display:inline-flex;align-items:center;gap:6px;background:#0d1219;border:1px solid #1e2732;border-radius:20px;padding:5px 11px;font-size:12px;color:#aeb9c8}
.chip i{width:9px;height:9px;border-radius:3px;display:inline-block} .chip b{color:#e8eef5;font-weight:800}
.sec{margin:26px 0 10px} .sec h2{font-size:15px;font-weight:800;color:#e8eef5;margin:0} .sec .d{font-size:12px;color:var(--muted);margin-top:2px}
.panel{background:#0d1219;border:1px solid #1c2430;border-radius:14px;padding:14px 16px}
.eq{width:100%;height:auto;display:block} .axl{fill:var(--muted);font-size:10px} .eqlab{font-size:13px;font-weight:800}
.tw{overflow-x:auto;border:1px solid #16202b;border-radius:12px}
table{width:100%;border-collapse:collapse;font-size:12.5px}
thead th{text-align:right;padding:9px 11px;font-size:10px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);font-weight:700;background:#0c1219;border-bottom:1px solid #1c2430;white-space:nowrap}
thead th:first-child,thead th:nth-child(2),thead th:nth-child(3){text-align:left}
tbody td{padding:9px 11px;border-bottom:1px solid #141a22;text-align:right;white-space:nowrap}
tbody tr:last-child td{border-bottom:none} tbody tr:hover{background:#0f151c}
tr.sumr td{background:#0c1219;border-top:1px solid #26313f}
.pos{text-align:left;font-weight:700;color:#e2e8f0;max-width:260px;overflow:hidden;text-overflow:ellipsis}
.lng{text-align:left;color:var(--text);font-weight:700} .sht{text-align:left;color:var(--text);font-weight:700} .lng::before{content:"\\25B2  ";color:var(--muted)} .sht::before{content:"\\25BC  ";color:var(--muted)}
.tag{text-align:left;font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
.fl{text-align:left;font-size:11px;color:var(--muted);white-space:normal;min-width:200px}
.cl{color:var(--muted);font-weight:700;text-align:center;font-size:11px}
.badge{font-size:10px;font-weight:800;padding:3px 9px;border-radius:20px;letter-spacing:.03em;white-space:nowrap}
.badge.pend{background:#2a2410;color:#e3b341;border:1px solid #4a3f18}
.badge.fill{background:#0f2417;color:#3fb950;border:1px solid #1c4429}
.xbanner{border-radius:10px;padding:10px 15px;font-size:13px;font-weight:700;margin-bottom:12px}
.xbanner.warn{background:#2a2410;color:#e3b341;border:1px solid #4a3f18}
.xsum{display:flex;flex-wrap:wrap;gap:18px;font-size:12px;color:#8b98a8;margin:2px 2px 14px}.xsum b{color:#e2e8f0;font-size:14px}.xsum .dn b{color:#f85149}
.xgh{font-size:12px;font-weight:800;color:#e2e8f0;text-transform:uppercase;letter-spacing:.06em;margin:18px 2px 8px}.xgh span{font-weight:600;text-transform:none;letter-spacing:0;color:#8b98a8;margin-left:10px}
.xmech{display:inline-block;font-size:9px;font-weight:800;letter-spacing:.05em;border:1px solid;border-radius:8px;padding:1px 7px;margin-right:6px}
.xpnl{font-size:12px;font-weight:800;font-variant-numeric:tabular-nums;margin-left:auto}.xpnl.up{color:#3fb950}.xpnl.dn{color:#f85149}
.xnext{font-size:11px;color:#c9d3df;margin-top:8px;font-variant-numeric:tabular-nums}.xnext b{color:#e2e8f0}
.xtime{display:block;font-size:10.5px;margin-top:6px;font-variant-numeric:tabular-nums}
.xcard.xnone{border-color:#4a1f1f}
.xsug{border:1px dashed #3a4656;border-radius:9px;padding:8px 10px;margin-top:4px}.xsugh{font-size:10.5px;color:#8b98a8;margin-bottom:2px}.xsugh b{color:#e2e8f0}
.xsug .rung{opacity:.85}.xs{font-size:9.5px;font-weight:700;opacity:.8}.xsugf{font-size:10px;color:#8b98a8;margin-top:6px;font-style:italic}
.xbanner.ok{background:#0f2417;color:#3fb950;border:1px solid #1c4429} .xbanner.hit{background:#2a1414;color:#f85149;border:1px solid #4a1f1f}
.xgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:12px}
.vbw{background:#0a0f15;border:1px solid #16202b;border-radius:10px;padding:6px 4px 2px;margin:4px 0 2px}
.vb{display:block;width:100%;max-width:500px;height:auto;margin:0 auto}
.vbl{font-size:10.5px;font-family:Inter,Segoe UI,sans-serif}.vbp{font-size:10.5px;font-variant-numeric:tabular-nums;font-family:ui-monospace,Consolas,monospace}
.vbc{font-size:10.5px;font-weight:800;fill:#15110a;font-variant-numeric:tabular-nums;font-family:ui-monospace,Consolas,monospace}
.vbx{font-size:9px;fill:#6b7686;text-transform:uppercase;letter-spacing:.06em}
@media(max-width:520px){.xgrid{grid-template-columns:1fr}}
.xcard{background:#0d1219;border:1px solid #1c2430;border-radius:12px;padding:13px 15px}
.xh{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin-bottom:2px}
.xh .pos{font-weight:800;color:#e2e8f0;font-size:13px;flex:1;min-width:150px}
.xmark{font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums} .xstat{font-size:11.5px;font-weight:800;margin-left:auto}
.xsub{font-size:10.5px;color:var(--muted);margin-bottom:9px} .xwarn{color:#e3b341}
.xliq{font-size:11px;font-weight:800;color:#ff3b47;background:#ff3b4718;border:1px solid #ff3b4740;border-radius:7px;padding:6px 9px;margin-bottom:9px;font-variant-numeric:tabular-nums} .xliq b{color:var(--muted)}
.xrow{display:flex;align-items:center;gap:8px;margin-top:6px}
.xlab{flex:0 0 82px;font-size:9.5px;font-weight:800;text-transform:uppercase;letter-spacing:.03em} .xlab.up{color:#3fb950} .xlab.dn{color:#f85149}
.rungs{display:flex;gap:5px;flex:1}
.rung{flex:1;background:#11161e;border:1px solid #1e2732;border-radius:7px;padding:4px 4px;text-align:center}
.rung .rf{display:block;font-size:8.5px;color:var(--muted);font-weight:700} .rung .rl{display:block;font-size:11px;font-weight:800;color:#c9d3df;font-variant-numeric:tabular-nums}
.rung.rdone{opacity:.4;text-decoration:line-through} .rung.rnext{border-color:#39c5cf;background:#0e1a22} .rung.rnext .rl{color:#39c5cf}
.rungs.tp .rung{background:#0e1c12;border-color:#1c4429} .rungs.tp .rung .rl{color:#3fb950} .rungs.tp .rung.rnext{border-color:#3fb950;background:#12281c}
.rungs.cl .rung{background:#201113;border-color:#4a1f1f} .rungs.cl .rung .rl{color:#f85149} .rungs.cl .rung.rnext{border-color:#f85149;background:#2c1416}
.empty{padding:26px;text-align:center;color:var(--muted);font-size:13.5px;background:#0d1219;border:1px dashed #26313f;border-radius:12px}
.dsum{display:flex;gap:1px;background:#1c2430;border:1px solid #26313f;border-radius:12px;overflow:hidden;margin-bottom:6px;flex-wrap:wrap}
.dc{flex:1;min-width:130px;background:#0d1219;padding:11px 15px}
.dl{display:block;font-size:9.5px;color:var(--muted);text-transform:uppercase;letter-spacing:.05em;margin-bottom:4px}
.dv{font-size:19px;font-weight:800;font-variant-numeric:tabular-nums}
.dsec{font-size:11px;font-weight:800;color:#c9d4e2;text-transform:uppercase;letter-spacing:.06em;margin:16px 2px 8px}
.dnote{font-size:11.5px;color:var(--muted);background:#0d1219;border:1px solid #26313f;border-radius:10px;padding:9px 13px;margin:8px 0;line-height:1.5}
.foot{max-width:1180px;margin:26px auto 0;padding:16px 22px;border-top:1px solid #161c25;color:var(--muted);font-size:11px;line-height:1.6}
@media(max-width:820px){.dashrow{grid-template-columns:1fr 1fr}}
/* ── cockpit (reimagined Desk / Attention / Radar) ── */
.mono{font-family:ui-monospace,Menlo,Consolas,monospace}
.kz{font-size:11px;font-weight:800;letter-spacing:.12em;text-transform:uppercase;color:var(--muted);margin:0 0 10px}
.k-instr{display:grid;grid-template-columns:repeat(5,1fr);gap:9px;margin-bottom:22px}
.kpos{grid-template-columns:repeat(auto-fill,minmax(146px,1fr));margin-bottom:8px}
.kdial{background:linear-gradient(180deg,#101822,#0d1219);border:1px solid #212b38;border-radius:13px;padding:9px 6px 11px}
.kdial svg{display:block;width:100%;height:auto}
.kdl{font-size:9.5px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);font-weight:700;text-align:center}
.kdsub{font-size:8.5px;color:var(--muted);text-align:center;margin-top:2px;font-weight:600}
.kptype{font-size:10.5px;font-weight:800;color:#ffffff;text-align:center;margin-top:2px;letter-spacing:.01em}
.kpstate{font-size:9.5px;font-weight:800;color:var(--muted);text-align:center;margin-top:2px;letter-spacing:.06em;text-transform:uppercase}
.kbkhead{display:flex;align-items:center;justify-content:space-between;margin:0 2px 11px}
.ktg{display:flex;gap:2px;background:#0f1720;border:1px solid #212b38;border-radius:9px;padding:3px}
.ktg button{font:inherit;font-size:11px;font-weight:700;color:var(--muted);background:none;border:0;padding:5px 12px;border-radius:6px;cursor:pointer}
.ktg button.on{background:#1b2734;color:#e8eef5}
#kheat{position:relative;width:100%;height:330px}
.ktile{position:absolute;border-radius:7px;padding:7px 9px;border:1px solid transparent;overflow:hidden;display:flex;flex-direction:column;justify-content:space-between;transition:transform .12s}
.ktile:hover{transform:scale(1.02);z-index:3}
.ktile .tt{font-size:13px;font-weight:800;line-height:1}.ktile .tp{font-size:12px;font-weight:700;margin-top:auto}.ktile .tz{font-size:9px;opacity:.72;margin-top:1px}
.kscale{display:flex;align-items:center;gap:8px;margin-top:10px;font-size:9.5px;color:var(--muted);letter-spacing:.05em;text-transform:uppercase;font-weight:700;justify-content:flex-end}
.kscale .g{width:140px;height:7px;border-radius:4px;background:linear-gradient(90deg,#ff4a42,#5a3238 42%,#20303a 50%,#2f5236 58%,#3fb950)}
.kgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:11px}
.kcard{position:relative;background:linear-gradient(165deg,#101822,#0d1219);border:1px solid #212b38;border-radius:13px;padding:12px 13px;overflow:hidden}
.kcard::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--edge,#2a3746)}
.kcard.win{--edge:#3fb950}.kcard.lose{--edge:#f85149}.kcard.flat{--edge:#3a4655}
.kcrow{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.ktk{font-size:14px;font-weight:800}.kdesc{font-size:10px;color:var(--muted);margin-top:1px;text-transform:uppercase;letter-spacing:.03em}
.kpnl{font-size:17px;font-weight:800;text-align:right;line-height:1}
.kmeta{display:flex;justify-content:space-between;align-items:center;margin-top:10px;padding-top:9px;border-top:1px solid #19212c}
.kpx{font-size:10.5px;color:var(--muted)}.kpx b{color:#e8eef5}
.krail{background:linear-gradient(180deg,#101822,#0d1219);border:1px solid #212b38;border-radius:14px;padding:6px}
.krrow{display:grid;grid-template-columns:14px 82px 1fr auto;align-items:center;gap:12px;padding:10px 13px;border-radius:9px}
.krrow+.krrow{border-top:1px solid #19212c}
.krdot{width:9px;height:9px;border-radius:50%}
.krcat{font-size:9px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
.krtxt{font-size:12.5px;font-weight:600;color:#c9d3df}.krtxt em{color:var(--muted);font-style:normal}
.krval{font-size:11.5px;font-weight:700;text-align:right;white-space:nowrap}
.hot .krdot{background:#f85149;box-shadow:0 0 0 4px rgba(248,81,73,.16)}.hot .krval{color:#f85149}
.warn .krdot{background:#f0883e;box-shadow:0 0 0 4px rgba(240,136,62,.14)}.warn .krval{color:#f0883e}
.note .krdot{background:#39c5cf}.note .krval{color:var(--muted)}
.ok .krdot{background:#3fb950}.ok .krval{color:#3fb950}
.kradar{display:grid;grid-template-columns:repeat(auto-fill,minmax(185px,1fr));gap:10px}
.krc{background:#0d1219;border:1px solid #212b38;border-radius:12px;padding:11px 13px}
.krc .rt{display:flex;justify-content:space-between;align-items:baseline}
.krc .sym{font-size:14px;font-weight:800;color:#e8eef5}.krc .odds{font-size:15px;font-weight:800;color:#3fb950}
.krc .rd{font-size:10px;color:var(--muted);margin-top:2px}
.krc .rb{font-size:10.5px;color:var(--muted);margin-top:8px;padding-top:7px;border-top:1px solid #19212c}
.krc.rat{border-left:2px solid #39c5cf}
.krc.rat .sym{font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:118px}
.rdir{font-weight:800;text-transform:uppercase;letter-spacing:.3px}
.rdir.long{color:#22e06a}.rdir.fade{color:var(--muted)}
@media(max-width:1000px){.k-instr{grid-template-columns:repeat(3,1fr)}}
@media(max-width:640px){.k-instr{grid-template-columns:repeat(2,1fr)}#kheat{height:430px}.krrow{grid-template-columns:12px 1fr auto}.krcat{display:none}}

/* ── cockpit 2026-09-23: KPI strip, attention rail, book table, radar table, calendar ── */
.ksec{margin:22px 0 8px}.ksec h3{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--text);margin:0 2px 9px}
.ksec h3 span{font-weight:500;text-transform:none;letter-spacing:0;color:var(--muted);margin-left:8px;font-size:12px}
.kstrip{display:grid;grid-template-columns:repeat(auto-fit,minmax(128px,1fr));gap:8px}
.kt{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:10px 13px}
.ktl{font-size:9.5px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:var(--muted)}
.ktv{font-size:19px;font-weight:800;color:var(--text);margin-top:3px;font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.ktv.up{color:var(--pos)}.ktv.dn{color:var(--neg)}
.kts{font-size:10.5px;color:var(--faint);margin-top:1px}
.arail{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:4px}
.arow{display:grid;grid-template-columns:12px 96px 1fr auto;align-items:center;gap:10px;padding:8px 12px;border-radius:8px;font-size:12.5px}
.arow+.arow{border-top:1px solid #151c25}.adot{width:8px;height:8px;border-radius:50%;background:var(--info)}
.arow.hot .adot{background:var(--neg);box-shadow:0 0 0 4px rgba(248,81,73,.16)}.arow.warn .adot{background:var(--warn)}.arow.ok .adot{background:var(--pos)}
.arow.hot{background:rgba(248,81,73,.05)}
.acat{font-size:9.5px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}.atxt{color:var(--body)}.atxt b{color:var(--text)}
.aval{font-size:11.5px;color:var(--muted);text-align:right;font-variant-numeric:tabular-nums}.arow a{color:var(--info)}
.fchip{display:inline-block;font-size:10px;font-weight:700;color:var(--fc);border:1px solid color-mix(in srgb,var(--fc) 45%,transparent);background:color-mix(in srgb,var(--fc) 10%,transparent);border-radius:9px;padding:1px 7px;margin:1px 3px 1px 0;white-space:nowrap}
.fchip b{color:var(--text)}.fchips{white-space:normal!important;max-width:380px}
.schip{display:inline-block;font-size:9.5px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;color:var(--sc);border-left:3px solid var(--sc);padding:0 6px}
.sd{color:var(--text);font-weight:700;white-space:nowrap}.sd.sh{color:var(--text)}
.pos a,td a,.krc a,.sym a{color:var(--text);text-decoration:none;border-bottom:1px dotted #3a4656}
.pos a:hover,td a:hover{color:var(--gold);border-bottom-color:var(--gold)}
a{color:var(--info)}
td.l,th.l{text-align:left}.sub{font-size:10px;color:var(--faint);font-weight:500;margin-top:1px;white-space:normal}
table.bk tbody tr,table.rt tbody tr{cursor:pointer}
.nx{font-size:11.5px;white-space:nowrap}.nx.hot{background:rgba(227,179,65,.12);border-radius:6px;padding:2px 6px}
.bfilt,.cmon{display:flex;flex-wrap:wrap;gap:5px;margin:0 0 9px}.bsep{width:10px}
.bfilt button,.cmon button{font:inherit;font-size:11px;font-weight:700;color:var(--muted);background:var(--panel);border:1px solid var(--line);border-radius:8px;padding:5px 10px;cursor:pointer}
.bfilt button.on,.cmon button.on{color:var(--text);border-color:var(--gold);background:#161c25}
.rctl{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 9px}
.rctl input,.rctl select{font:inherit;font-size:12px;color:var(--text);background:var(--panel);border:1px solid var(--line2);border-radius:8px;padding:6px 9px}
.rctl input{min-width:180px}.rctl input:focus,.rctl select:focus{outline:2px solid var(--info);outline-offset:1px}
.hbadge{font-size:9.5px;font-weight:800;color:#0b0f15;background:var(--gold);border-radius:8px;padding:1px 6px;margin-left:5px}
.cbadge{font-size:9.5px;font-weight:800;color:var(--warn);border:1px solid var(--warn);border-radius:8px;padding:0 5px;margin-left:5px}
td.why{white-space:normal;min-width:260px;font-size:11px;color:var(--muted)}
.hm{display:flex;flex-direction:column;gap:3px;overflow-x:auto}.hmw{display:flex;gap:3px;align-items:center}
.hml{width:58px;font-size:10px;color:var(--faint);flex:0 0 58px}.hmc{flex:1;min-width:52px;height:26px;border-radius:5px;display:flex;align-items:center;justify-content:center;font-size:10px;font-weight:700;color:var(--text);font-variant-numeric:tabular-nums}
.hme{background:#0f151c}.hmh .hmc{height:16px;background:none;color:var(--faint);font-weight:800;font-size:9.5px;text-transform:uppercase}
details.how{margin:4px 0 0}details.how summary{cursor:pointer;color:var(--info);font-size:11.5px;font-weight:700;list-style:none}details.how summary::-webkit-details-marker{display:none}
details.how summary::before{content:"\\25B8  "}details.how[open] summary::before{content:"\\25BE  "}details.how>div{font-size:12px;color:var(--muted);line-height:1.55;margin-top:6px;max-width:980px}
details.more{margin-top:26px;border-top:1px solid var(--line);padding-top:12px}details.more>summary{cursor:pointer;font-size:12px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--text)}
details.more>summary span{font-weight:500;text-transform:none;letter-spacing:0;color:var(--muted)}
a:focus-visible,button:focus-visible{outline:2px solid var(--info);outline-offset:2px}
@media(max-width:760px){.arow{grid-template-columns:10px 1fr auto}.acat{display:none}.wrap{padding:14px 12px 30px}.top{padding:9px 12px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style>"""

def _integrity():
    try: return json.loads((Path(__file__).parent / "web/data/integrity.json").read_text(encoding="utf-8"))
    except Exception: return None

def _integrity_badge():
    """System health from integrity_check.py (every half-hour pass): green / amber / red, links to the Desk panel."""
    I = _integrity()
    if not I: return ""
    col = {"OK": "#3fb950", "WARN": "#e3b341", "FAIL": "#f85149"}[I["status"]]
    n = sum(1 for c in I["checks"] if c["status"] != "OK")
    lbl = "system OK" if I["status"] == "OK" else f"{n} system issue{'s' if n != 1 else ''}"
    tip = " | ".join(f"{c['status']} {c['name']}" for c in I["checks"] if c["status"] != "OK") or "all checks pass"
    return (f'<a href="index.html#integrity" title="{tip}" style="margin-right:14px;font-size:12px;font-weight:700;'
            f'text-decoration:none;color:{col};border:1px solid {col};border-radius:12px;padding:3px 10px">&#9679; {lbl}</a>')

def _integrity_panel():
    I = _integrity()
    if not I: return ""
    colr = {"OK": "#3fb950", "WARN": "#e3b341", "FAIL": "#f85149"}
    rows = "".join(f'<tr><td style="color:{colr[c["status"]]};font-weight:800">{c["status"]}</td><td class="pos">{c["name"]}</td>'
                   f'<td class="l dim" style="white-space:normal">{c["detail"]}</td></tr>' for c in I["checks"])
    return (f'<div class="sec" id="integrity"><h2>System integrity <span class="dim" style="font-size:12px;font-weight:600">· checked {I["generated"]}</span></h2>'
            f'<div class="d">Automatic checks every half-hour: passes ran, marks fresh, the book adds up, the nightly finished, model files rebuilt, data coverage, IBKR live.</div></div>'
            f'<details{" open" if I["status"] != "OK" else ""}><summary class="dim" style="cursor:pointer;font-size:12px">{len(I["checks"])} checks - {I["status"]}</summary>'
            f'<div class="tw"><table><tbody>{rows}</tbody></table></div></details>')

def chrome(active, body):
    navlinks = "".join(f'<a href="{h}"{" class=on" if a == active else ""}>{t}</a>'
                       for a, t, h in [("desk", "Desk", "index.html"), ("deploy", "Deployments", "deployments.html"), ("exits", "Exits", "exits.html"), ("radar", "Radar", "radar.html"), ("pnl", "P&amp;L", "pnl.html"), ("risk", "Risk", "risk.html"), ("completed", "Completed", "completed.html"), ("zone", "Auto Zone", "zone.html"), ("macro", "Macro", "macro.html")])
    _sfx = {"pnl": " — P&L", "deploy": " — Deployments", "exits": " — Exits", "completed": " — Completed", "historic": " — Historic", "radar": " — Radar", "risk": " — Risk", "zone": " — Auto Zone", "macro": " — Macro"}.get(active, "")
    return f"""<!doctype html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AQI · Trading{_sfx}</title>
<meta http-equiv="refresh" content="60"><meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
{CSS}</head><body>
<div class="top">
  <a href="index.html" class="brand">Alpha<span class="aq">Query</span> Intelligence <span class="t">· Trading</span></a>
  <div class="nav">{navlinks}</div>
  <div class="asof">{_integrity_badge()}as of {asof}</div>
</div>
<div class="wrap">{body}</div>
<div class="foot"><b>AlphaQuery Intelligence · Trading</b> — internal desk terminal. Figures are a <b>mechanical / model ledger</b> on a ${NAVF:,.0f} NAV (the base every sizing rule uses), not audited broker fills. For internal use.</div>
</body></html>"""

# ══════════════ COCKPIT — reimagined Desk landing + Attention & Radar tabs ══════════════
NAVf = NAVF
_open_pnl = sum(p.get("open_pnl", (p.get("pnl") or 0) - (p.get("realized") or 0)) for p in open_live)
_prior = [pt for pt in live_curve if str(pt.get("t", ""))[:10] < TODAY]
_day = (live_curve[-1]["pnl"] - (_prior[-1]["pnl"] if _prior else live_curve[0]["pnl"])) if live_curve else 0
_net = st["net_pct"]; _gross = st.get("gross_pct", st["committed_pct"]); _dep = st["committed_pct"]; _dry = round(100 - _dep)
_lp2, _sp2 = st["long_pct"], st["short_pct"]
_lshare = round(_lp2 / (_lp2 + _sp2) * 100) if (_lp2 + _sp2) > 0 else 50
_OPT = {"straddle", "call_spread", "put_spread", "bull_put_spread", "bear_call_spread", "iron_fly", "short_call", "short_put", "long_call", "long_put"}
_nopt = _neq = _nsv = _nlv = 0
for p in open_live:
    _sp = _spec.get(p.get("id"), {}); _stru = _sp.get("structure")
    if _stru in _OPT:
        _nopt += 1
        if _sp.get("premium_kind") == "credit": _nsv += 1
        else: _nlv += 1
    elif _stru in ("long_equity", "short_index"):
        _neq += 1
_optpct = round(_nopt / (_nopt + _neq) * 100) if (_nopt + _neq) > 0 else 0
_svpct = round(_nsv / (_nsv + _nlv) * 100) if (_nsv + _nlv) > 0 else 0

def _kk(v):
    s = "+" if v >= 0 else "-"; a = abs(v)
    return f"{s}${a/1000:.1f}k" if a >= 1000 else f"{s}${a:.0f}"
_G, _Rd, _C, _V = "#3fb950", "#f85149", "#39c5cf", "#a371f7"
dials = [
 {"label": "Open P&L", "value": round(_open_pnl/NAVf*100, 2), "min": -10, "max": 10, "disp": _kk(_open_pnl), "color": _G if _open_pnl >= 0 else _Rd, "zero": True, "sub": f"{_open_pnl/NAVf*100:+.1f}% NAV"},
 {"label": "Day", "value": round(_day/NAVf*100, 2), "min": -2, "max": 2, "disp": _kk(_day), "color": _G if _day >= 0 else _Rd, "zero": True, "sub": f"{_day/NAVf*100:+.1f}%"},
 {"label": "Realized · Aug", "value": round(realized_total/NAVf*100, 2), "min": -3, "max": 3, "disp": _kk(realized_total), "color": _G if realized_total >= 0 else _Rd, "zero": True, "sub": "booked"},
 {"label": "Net bias", "value": _net, "min": -50, "max": 50, "disp": f"{_net:+.0f}%", "color": _G if _net >= 0 else _Rd, "zero": True, "sub": "long-tilted" if _net >= 0 else "short-tilted"},
 {"label": "Gross exp.", "value": _gross, "min": 0, "max": 100, "disp": f"{_gross:.0f}%", "color": _C, "sub": f"~${_gross/100*NAVf/1000:.0f}k"},
 {"label": "Options usage", "value": _optpct, "min": 0, "max": 100, "disp": f"{_optpct}%", "color": _C, "sub": f"{_nopt} of {_nopt+_neq}"},
 {"label": "Premium · short-vol", "value": _svpct, "min": 0, "max": 100, "disp": f"{_svpct}%", "color": _V, "sub": f"{_nsv} short / {_nlv} long"},
 {"label": "Long / Short", "value": _lshare, "min": 0, "max": 100, "disp": f"{_lshare}/{100-_lshare}", "color": _G, "sub": f"{_lp2:.0f}% / {_sp2:.0f}% NAV"},
 {"label": "Dry powder", "value": _dry, "min": 0, "max": 100, "disp": f"{_dry}%", "color": _C, "sub": f"~${_dry/100*NAVf/1000:.0f}k free"},
]

# one dial per position: arc = the mark's place on its ladder (entry=center, R4=full right / L4=full left),
# tranche ticks light up as rungs fire, vibrant green/red by P&L
_CUM = [20, 50, 80, 100]
def _ptype(stru, pk, fut=False):
    if fut: return "Short futures" if stru == "short_index" else "Long futures"
    if stru == "straddle": return "Short straddle" if pk == "credit" else "Long straddle"
    return {"long_equity": "Long stock", "short_index": "Short", "call_spread": "Bull call spread", "long_call": "Long call", "long_put": "Long put",
            "put_spread": "Bear put spread", "bull_put_spread": "Bull put spread", "bear_call_spread": "Bear call spread",
            "iron_fly": "Iron fly", "short_call": "Short call", "short_put": "Short put"}.get(stru, "—")
pos_dials = []
for p in open_live:
    sp = _spec.get(p.get("id"), {}); _stru2 = sp.get("structure", ""); _pk2 = sp.get("premium_kind", "debit")
    m = marks.get(p.get("id"), {}); e, mk = m.get("entry"), m.get("mark")
    tk = (p.get("sym", "") or "").split(" ")[0] or "?"
    tpf = len(sp.get("tp_fired", [])); clf = len(sp.get("cl_fired", []))
    if _stru2 == "long_equity": _favup, _R4, _L4 = True, 16.0, 12.0
    elif _stru2 == "short_index": _favup, _R4, _L4 = False, 4.0, 4.0
    elif _pk2 == "credit": _favup, _R4, _L4 = False, 90.0, 150.0
    else: _favup, _R4, _L4 = True, 160.0, 90.0
    v = 0.0
    if e not in (None, "") and mk not in (None, ""):
        e, mk = float(e), float(mk)
        _fp = (mk - e) / e * 100 if _favup else (e - mk) / e * 100
        v = max(-1.0, min(1.0, _fp / (_R4 if _fp >= 0 else _L4)))
    _tot = tpf + clf
    _sh = int(sp.get("shares") or sp.get("contracts") or 0); _oq = int(sp.get("orig_qty") or _sh or 1)
    left = max(0, min(100, round(100 * _sh / _oq)))        # % of the ORIGINAL still on — ACTUAL shares vs orig_qty (captures manual cuts too)
    _hz = int(sp.get("horizon_d") or 0) + int(sp.get("horizon_ext") or 0); _don = int(sp.get("days_on") or _tp_days(p.get("id")))
    pos_dials.append({"id": p.get("id"), "tk": tk, "side": (p.get("side", "Long") or "L")[0], "pnl": round(p.get("pnl") or 0),
                      "don": _don, "hz": _hz, "hsrc": sp.get("horizon_src", ""), "past": bool(_hz and sp.get("horizon_src") != "expiry" and _don >= _hz),
                      "near": bool(_hz and sp.get("horizon_src") != "expiry" and _hz - 2 <= _don < _hz),
                      "v": round(v, 3), "tpf": tpf, "clf": clf, "left": left, "type": _ptype(_stru2, _pk2, sp.get("asset_class") == "future")})

def _dpc(a, b): return abs(a - b) / b * 100 if b else 0.0
rail = []
for p in open_live:
    _sp = _spec.get(p.get("id"), {})
    if _sp.get("ladder_exempt") or _sp.get("structure") not in ("long_equity", "short_index"): continue
    m = marks.get(p.get("id"), {}); e, mkv = m.get("entry"), m.get("mark")
    if e is None or mkv is None: continue
    e, mkv = float(e), float(mkv); tk = (p.get("sym", "") or "").split(" ")[0]
    tpf = _sp.get("tp_fired", []); j = len(tpf)
    rgs = [round(e * x, 2) for x in ((1.04, 1.08, 1.12, 1.16) if _sp["structure"] == "long_equity" else (.99, .98, .97, .96))]
    if j < 4:
        lv = rgs[j]; dd = _dpc(mkv, lv)
        rail.append({"u": "hot" if dd < 0.7 else "warn" if dd < 2.5 else "note", "cat": "Ladder", "txt": f"{tk} &rarr; R{j+1} take-profit", "val": f"{dd:.1f}% &middot; {lv:.2f}", "k": dd})
    if j >= 1 and _dpc(mkv, e) < 2.0:
        rail.append({"u": "note", "cat": "Ladder", "txt": f"{tk} near breakeven stop", "val": f"{_dpc(mkv, e):.1f}% &middot; {e:.2f}", "k": _dpc(mkv, e) + 0.4})
_spy = marks.get("spy_short_pair", {}).get("spot"); _xlu = marks.get("xlu_long_pair", {}).get("spot"); _spr = _spec.get("spy_short_pair", {})
if _spy and _xlu and _spr.get("ratio_stop"):
    _ratio = _spy / _xlu; _rs = _spr["ratio_stop"]; dd = _dpc(_ratio, _rs)
    rail.append({"u": "warn" if dd < 1.5 else "note", "cat": "Guardrail", "txt": "SPY/XLU nearing <em>ratio stop</em>", "val": f"{dd:.1f}% &middot; {_ratio:.2f}&rarr;{_rs:.2f}", "k": dd})
_maspot = marks.get("ma_straddle", {}).get("spot")
if _maspot and _spec.get("ma_straddle", {}).get("spot_trip"):
    rail.append({"u": "ok", "cat": "Guardrail", "txt": "MA straddle mid-band", "val": f"safe &middot; {_maspot:.2f}", "k": 9})
_expc = {}
for p in open_live:
    ex = _spec.get(p.get("id"), {}).get("expiry")
    if ex: _expc[ex] = _expc.get(ex, 0) + 1
for ex, c in sorted(_expc.items()):
    try: dd = (datetime.strptime(ex, "%Y-%m-%d") - datetime.strptime(TODAY, "%Y-%m-%d")).days
    except Exception: dd = None
    rail.append({"u": "note", "cat": "Clock", "txt": f"{c} position{'s' if c > 1 else ''} expire", "val": (f"{dd} days &middot; {ex[5:]}" if dd is not None else ex), "k": 40 + (dd or 99) / 100})
if _spec.get("meta_shortcall") and not _spec["meta_shortcall"].get("closed"):
    rail.append({"u": "note", "cat": "Structure", "txt": "META call — 20 sh uncovered", "val": "buy-write", "k": 60})
# ⏱ time rung — positions at / near their session horizon (time_rung.py stamps horizon_d / days_on)
for p in open_live:
    _sp = _spec.get(p.get("id"), {}); _hz = int(_sp.get("horizon_d") or 0) + int(_sp.get("horizon_ext") or 0); _don = int(_sp.get("days_on") or 0)
    if not _hz or _sp.get("horizon_src") == "expiry" or _sp.get("structure") not in ("long_equity", "short_index"): continue
    _tk = (p.get("sym", "") or "").split(" ")[0]
    if _don >= _hz:
        rail.append({"u": "hot", "cat": "Clock", "txt": f"{_tk} &#9201; past its {_hz}-session horizon", "val": f"D{_don}/{_hz} &middot; time rung due", "k": 0.05})
    elif _don >= _hz - 2:
        rail.append({"u": "warn", "cat": "Clock", "txt": f"{_tk} &#9201; horizon in {_hz - _don} session(s)", "val": f"D{_don}/{_hz}", "k": 1.0 + (_hz - _don)})
_uord = {"hot": 0, "warn": 1, "note": 2, "ok": 3}
rail.sort(key=lambda r: (_uord[r["u"]], r["k"]))

_held = {(p.get("sym", "") or "").split(" ")[0] for p in open_live}
_ctx = {"spec": _spec, "marks": marks, "nav": NAVF, "today": TODAY, "open_live": open_live, "closed_live": closed_live, "order_log": order_log,
        "riskm": riskm, "exit_plan": exit_plan, "fired": _fired, "spark": _spark_svg, "ptype": _ptype, "days": _tp_days, "lib": lib,
        "fills_html": fills_html, "open_pnl": _open_pnl, "day": _day, "realized": realized_total}
BOOK = CK.Book(_ctx)
_held_pnl = {}
for _p in open_live:
    _t = (_p.get("sym", "") or "").split(" ")[0].upper(); _held_pnl[_t] = _held_pnl.get(_t, 0) + (_p.get("pnl") or 0)
for _q in BOOK.pairs: _held_pnl[_q["name"].upper()] = _q["pnl"]
_open_by_feed = {}
for _p in open_live:
    _f = feed_of(_spec.get(_p.get("id"), {}) or _p); _open_by_feed[_f] = _open_by_feed.get(_f, 0) + (_p.get("open_pnl", (_p.get("pnl") or 0) - (_p.get("realized") or 0)))
# ── RADAR = the Daily-Testing candidate slate (web/data/radar_slate.json).
#    Replaces the old board-driven radar entirely when the slate is present. ────
if rslate:
    radar_ensemble = rslate.get("ensemble", [])
    radar_t15 = rslate.get("testing15", []); radar_t15m = rslate.get("testing15_meta", {}) or {}
    radar_bt = rslate.get("best_trades", []); radar_bt_gen = rslate.get("best_trades_gen", "")
    radar_singles  = rslate.get("singles", [])
    radar_etfs     = rslate.get("etfs", [])
    radar_commo    = rslate.get("commodities", [])
    radar_ratios   = rslate.get("ratios", [])
    radar_screener = rslate.get("screener", [])
    radar_weekly   = rslate.get("weekly", [])
    radar_wspreads = rslate.get("weekly_spreads", [])
    radar_stretch  = rslate.get("stretch", [])
    radar_stretch_watch = rslate.get("stretch_watch", [])
    radar_stretch_asof  = rslate.get("stretch_asof", "")
    radar_weekend  = rslate.get("week_end", "")
    radar_gen      = rslate.get("generated", "Daily Testing")
else:                                                          # fallback: research board (the_board.py)
    radar_singles = []
    for c in board.get("act", []):
        inst = c.get("inst")
        if not inst or inst in _held or c.get("cls") == "Ratio" or c.get("trade") != "long": continue
        radar_singles.append({"sym": inst, "side": "LONG", "odds": c.get("w21", ""), "med": c.get("m21", ""), "dur": "", "basis": str(c.get("signal") or "")[:46]})
    radar_singles = sorted(radar_singles, key=lambda r: -float(str(r["odds"] or 0)))[:8]
    radar_bt = []; radar_bt_gen = ""; radar_t15 = []; radar_t15m = {}; radar_ensemble = []; radar_etfs = []; radar_commo = []; radar_ratios = []; radar_screener = []; radar_weekly = []; radar_wspreads = []; radar_stretch = []; radar_stretch_watch = []; radar_stretch_asof = ""; radar_weekend = ""; radar_gen = "research board"
    for c in sorted([x for x in (board.get("act", []) + board.get("watch", [])) if x.get("cls") == "Ratio" and x.get("inst")], key=lambda c: -(c.get("score") or 0)):
        inst = c.get("inst")
        if inst in _held or inst in {"NQ=F/CL=F", "GC=F/^GSPC", "GC=F/^DJI"} or any(r["sym"] == inst for r in radar_ratios): continue
        short = (c.get("trade") == "short")
        try:
            w = float(c.get("w21")); m = float(c.get("m21")); odds = round((100 - w) if short else w); med = round((-m) if short else m, 1)
        except Exception: odds = c.get("w21", ""); med = c.get("m21", "")
        radar_ratios.append({"sym": inst, "trade": ("Fade" if short else "Long"), "odds": odds, "med": med, "dur": "", "basis": str(c.get("signal") or "")[:46]})
    radar_ratios = radar_ratios[:6]

_JS_DIAL = r"""
function kmoney(v){v=Math.round(v);return (v>=0?'+$':'-$')+Math.abs(v).toLocaleString();}
function kpol(cx,cy,r,d){var a=(d-90)*Math.PI/180;return[cx+r*Math.cos(a),cy+r*Math.sin(a)];}
function karc(cx,cy,r,a0,a1){var p=kpol(cx,cy,r,a0),q=kpol(cx,cy,r,a1),l=(a1-a0)>180?1:0;return 'M'+p[0].toFixed(1)+' '+p[1].toFixed(1)+' A'+r+' '+r+' 0 '+l+' 1 '+q[0].toFixed(1)+' '+q[1].toFixed(1);}
function kdialSVG(o){var cx=60,cy=56,r=40,W=270,S=225,f=Math.max(0,Math.min(1,(o.value-o.min)/(o.max-o.min))),aV=S+f*W;
 var fill=o.zero?(f>=0.5?karc(cx,cy,r,S+0.5*W,aV):karc(cx,cy,r,aV,S+0.5*W)):karc(cx,cy,r,S,aV);
 var red='';if(o.redFrom!=null){var fr=(o.redFrom-o.min)/(o.max-o.min);red='<path d="'+karc(cx,cy,r,S+fr*W,S+W)+'" stroke="rgba(248,81,73,.5)" stroke-width="7" fill="none" stroke-linecap="round"/>';}
 var t='';for(var i=0;i<=4;i++){var a=S+i/4*W,p=kpol(cx,cy,r+7,a),q=kpol(cx,cy,r+3,a);t+='<line x1="'+p[0].toFixed(1)+'" y1="'+p[1].toFixed(1)+'" x2="'+q[0].toFixed(1)+'" y2="'+q[1].toFixed(1)+'" stroke="#2b3644" stroke-width="1.4"/>';}
 var d=kpol(cx,cy,r,aV);
 return '<svg viewBox="0 0 120 90">'+t+'<path d="'+karc(cx,cy,r,S,S+W)+'" stroke="#1a222d" stroke-width="7" fill="none" stroke-linecap="round"/>'+red+'<path d="'+fill+'" stroke="'+o.color+'" stroke-width="7" fill="none" stroke-linecap="round"/><circle cx="'+d[0].toFixed(1)+'" cy="'+d[1].toFixed(1)+'" r="4" fill="'+o.color+'" stroke="#0d1219" stroke-width="1.6"/><text x="60" y="54" text-anchor="middle" font-size="19" font-weight="800" fill="#e8eef5" font-family="ui-monospace,monospace">'+o.disp+'</text></svg>';}
"""
_JS_DESK = r"""
var _ki=document.getElementById('kinstr');if(_ki)_ki.innerHTML=DIALS.map(function(d){return '<div class="kdial">'+kdialSVG(d)+'<div class="kdl">'+d.label+'</div>'+(d.sub?'<div class="kdsub">'+d.sub+'</div>':'')+'</div>';}).join('');
var SN={L:'Long',S:'Short'};
function kposDial(p){var cx=60,cy=54,r=38,S=225,W=270,C=S+0.5*W,aV=C+p.v*(W/2);
 var col=p.v>=0?'#22e06a':'#ff3b47';
 var fill=p.v>=0?karc(cx,cy,r,C,aV):karc(cx,cy,r,aV,C);
 var tks='';
 for(var i=1;i<=4;i++){var a=C+(i/4)*(W/2),lit=i<=p.tpf,q0=kpol(cx,cy,r+2,a),q1=kpol(cx,cy,r+8,a);tks+='<line x1="'+q0[0].toFixed(1)+'" y1="'+q0[1].toFixed(1)+'" x2="'+q1[0].toFixed(1)+'" y2="'+q1[1].toFixed(1)+'" stroke="'+(lit?'#22e06a':'#2b3644')+'" stroke-width="'+(lit?2.6:1.4)+'"/>';}
 for(var j=1;j<=4;j++){var b=C-(j/4)*(W/2),ld=j<=p.clf,r0=kpol(cx,cy,r+2,b),r1=kpol(cx,cy,r+8,b);tks+='<line x1="'+r0[0].toFixed(1)+'" y1="'+r0[1].toFixed(1)+'" x2="'+r1[0].toFixed(1)+'" y2="'+r1[1].toFixed(1)+'" stroke="'+(ld?'#ff3b47':'#2b3644')+'" stroke-width="'+(ld?2.6:1.4)+'"/>';}
 var d=kpol(cx,cy,r,aV);
 return '<svg viewBox="0 0 120 90">'+tks
  +'<path d="'+karc(cx,cy,r,S,S+W)+'" stroke="#1a222d" stroke-width="7" fill="none" stroke-linecap="round"/>'
  +'<path d="'+fill+'" stroke="'+col+'" stroke-width="7" fill="none" stroke-linecap="round"/>'
  +'<circle cx="'+d[0].toFixed(1)+'" cy="'+d[1].toFixed(1)+'" r="4" fill="'+col+'" stroke="#0d1219" stroke-width="1.6"/>'
  +'<text x="60" y="45" text-anchor="middle" font-size="12.5" font-weight="800" fill="#e8eef5">'+p.tk+'</text>'
  +'<text x="60" y="63" text-anchor="middle" font-size="14" font-weight="800" fill="'+col+'" font-family="ui-monospace,monospace">'+kmoney(p.pnl)+'</text></svg>';}
document.getElementById('kpos').innerHTML=POS.map(function(p){var sp=(typeof tpSpark==='function'&&p.id)?tpSpark(p.id):'';return '<div class="kdial"'+(p.id&&typeof TP!=='undefined'&&TP[p.id]?' style="cursor:pointer" title="click for the day-by-day P&L chart" onclick="tpOpen(\''+p.id+'\')"':'')+'>'+kposDial(p)+'<div class="kptype">'+p.type+'</div><div class="kpstate">'+SN[p.side]+' · '+p.left+'% left'+(p.hz?(' · <span style="color:'+(p.past?'#ff3b47':(p.near?'#e3b341':'#8b98a8'))+'">'+(p.hsrc==='expiry'?'D'+p.don+' · exp':'D'+p.don+'/'+p.hz)+((p.past||p.near)?' &#9201;':'')+'</span>'):'')+'</div>'+(sp?'<div class="kspark">'+sp+'</div>':'')+'</div>';}).join('');
"""
_JS_ATTN = r"""
document.getElementById('krail').innerHTML=RAIL.map(function(r){return '<div class="krrow '+r.u+'"><span class="krdot"></span><span class="krcat">'+r.cat+'</span><span class="krtxt">'+r.txt+'</span><span class="krval mono">'+r.val+'</span></div>';}).join('')||'<div class="krrow ok"><span class="krdot"></span><span class="krcat">Clear</span><span class="krtxt">Nothing approaching a decision right now.</span><span class="krval"></span></div>';
"""
_JS_RADAR = r"""
function edgeChip(r){if(r.edge==null||r.base==null)return '';var ec=r.edge>=8?'#22e06a':r.edge>=3?'#e3b341':'#8b98a8';
 return '<div class="rd" style="font-size:11px"><b style="color:'+ec+'">edge '+(r.edge>=0?'+':'')+r.edge+' pts</b> over '+r.base+'% base</div>';}
function kdcard(r){var sc=r.side==='LONG'?'#22e06a':'#ff3b47';
 return '<div class="krc"><div class="rt"><span class="sym">'+r.sym+'</span><span class="odds">'+r.odds+'%</span></div>'
  +'<div class="rd"><span style="color:'+sc+';font-weight:800">'+r.side+'</span> · '+(r.med>=0?'+':'')+r.med+'% median · '+r.dur+'</div>'
  +edgeChip(r)+'<div class="rb"><b style="color:#39c5cf">&#9656;</b> '+r.basis+'</div></div>';}
function krcard(r){return '<div class="krc rat"><div class="rt"><span class="sym">'+r.sym+'</span><span class="odds">'+r.odds+'%</span></div>'
  +'<div class="rd"><span class="rdir long">'+r.trade+'</span> · '+(r.med>=0?'+':'')+r.med+'% median · '+r.dur+'</div>'
  +edgeChip(r)+'<div class="rb"><b style="color:#39c5cf">&#9656;</b> '+r.basis+'</div></div>';}
function kscard(r){var sc=r.dir==='buy'?'#22e06a':'#ff3b47';
 return '<div class="krc rat"><div class="rt"><span class="sym">'+r.sym+'</span><span class="odds" style="color:'+sc+'">Z '+(r.zc>0?'+':'')+r.zc+'</span></div>'
  +'<div class="rd">65d '+(r.d65>0?'+':'')+r.d65+'% off trend</div>'
  +'<div class="rb"><b style="color:#39c5cf">&#9656;</b> '+r.verdict+'</div></div>';}
function kfill(id,arr,fn,empty){var el=document.getElementById(id);if(el)el.innerHTML=(arr&&arr.length?arr.map(fn).join(''):'<div class="empty">'+empty+'</div>');}
function kbtleg(l,e){return l[0]==='stock'?((l[2]==='buy'?'buy':'short')+' stock @ '+Number(l[1]).toFixed(2)):((l[3]==='buy'?'buy':'sell')+' '+e.slice(5)+' '+l[1]+l[0]+' @ '+Number(l[2]).toFixed(2));}
function kbtcard(r){var sc=r.dir==='long'?'#22e06a':'#ff3b47',gc=r.g>=10?'#22e06a':r.g>=4?'#e3b341':'#8b98a8';
 var stc=r.status==='deploy'?'#3fb950':(r.status==='held'?'#d4a24e':'#6b7686');
 var stb='<span style="font-size:9px;font-weight:800;letter-spacing:.05em;color:'+stc+';border:1px solid '+stc+';border-radius:8px;padding:0 6px;margin-left:5px">'+(r.status||'').toUpperCase()+'</span>';
 var why=r.reason?'<div class="rd" style="font-size:10.5px;color:'+(r.status==='deploy'?'#9aa7b8':'#e3b341')+'">'+r.reason+(r.conv?' (engine: '+r.raw_name+')':'')+'</div>':'';
 var sz=r.size?(r.size.shares!=null?(r.size.shares+' sh ~$'+Number(r.size.usd_notional).toLocaleString()):(r.size.contracts+' ct ~$'+Number(r.size.risk_usd).toLocaleString()+' at risk')):'';
 var und=r.defined?'':'<span style="background:#ff3b47;color:#fff;border-radius:8px;padding:0 6px;font-size:9.5px;font-weight:800;margin-left:5px">undefined risk</span>';
 return '<a href="https://alphaquery-research.pages.dev/best_trades.html" target="_blank" style="text-decoration:none;color:inherit;display:block"><div class="krc" style="border-left:2px solid #c792ea'+(r.status==='skip'?';opacity:.55':'')+'" title="'+r.legs.map(function(l){return kbtleg(l,r.exp)}).join(' | ')+'">'
  +'<div class="rt"><span class="sym"><span style="color:#c792ea;font-weight:800">#'+r.rank+'</span> '+r.tk+' <span style="color:'+sc+';font-size:10px;font-weight:800">'+r.dir.toUpperCase()+'</span></span><span class="odds" style="color:#c792ea">'+r.g.toFixed(1)+'</span></div>'
  +'<div class="rd" style="color:#e2e8f0;font-weight:700">'+r.name+stb+'</div>'+why
  +'<div class="rd" style="font-size:10.5px;color:#8b98a8">'+r.legs.map(function(l){return kbtleg(l,r.exp)}).join(' &middot; ')+'</div>'
  +'<div class="rd" style="font-size:11px"><b style="color:'+gc+'">POP '+Math.round(r.pop)+'%</b>  EV '+(r.ev_pct>=0?'+':'')+r.ev_pct+'% of risk  &middot; 5th pct '+Math.round(r.p5)+'%</div>'
  +'<div class="rb"><b style="color:#c792ea">&#9656;</b> '+r.anchor+' &middot; edge '+(r.edge>=0?'+':'')+Math.round(r.edge)+'</div></div></a>';}
function kt15card(r){var L=r.dir==='long',sc=L?'#22e06a':'#ff3b47',ec=r.edge>=12?'#22e06a':r.edge>=8?'#e3b341':'#8b98a8';
 var kk=r.k>1?'<span style="background:#f0b429;color:#241a00;border-radius:9px;padding:1px 6px;font-size:10px;font-weight:800;margin-left:5px" title="'+r.buckets.join(' + ')+'">'+r.k+' buckets</span>':'';
 var rg=r.regime?'<span style="font-size:9.5px;font-weight:800;color:#a371f7;margin-left:5px">'+r.regime.theme+(r.regime.thin?' (thin)':'')+'</span>':'';
 var al=(r.also&&r.also.length)?'<div class="rd" style="font-size:10.5px;color:#8b98a8">one trade with: '+r.also.join(', ')+'</div>':'';
 return '<a href="'+r.href+'" target="_blank" style="text-decoration:none;color:inherit;display:block"><div class="krc" style="border-left:2px solid #f0b429" title="'+(r.measured||[]).join(' | ')+'"><div class="rt"><span class="sym"><span style="color:#f0b429;font-weight:800">#'+r.rank+'</span> '+r.sym+kk+'</span><span class="odds" style="color:#f0b429">'+r.score.toFixed(1)+'</span></div>'
  +'<div class="rd"><span style="color:'+sc+';font-weight:800">'+r.dir.toUpperCase()+'</span>  '+(r.med>=0?'+':'')+r.med+'% median  '+(r.dur||'')+rg+'</div>'
  +'<div class="rd" style="font-size:11px"><b style="color:'+ec+'">edge '+(r.edge>=0?'+':'')+r.edge+' pts</b>  '+r.win+'% win vs '+r.base+'% base  n'+r.n+'</div>'+al
  +'<div class="rb"><b style="color:#f0b429">&#9656;</b> '+r.anchor+'</div></div></a>';}
function kecard(r){var sc=r.side==='LONG'?'#22e06a':'#ff3b47';
 var ec=r.edge>=8?'#22e06a':r.edge>=3?'#e3b341':'#8b98a8';
 var cf=r.k>1?'<span style="background:#2fd4c4;color:#04211f;border-radius:9px;padding:1px 6px;font-size:10px;font-weight:800;margin-left:5px">'+r.k+'×</span>':'';
 var srcs=(r.srcs&&r.srcs.length)?r.srcs.join(' · '):'';
 var op=r.href?'<a href="'+r.href+'" target="_blank" style="text-decoration:none;color:inherit;display:block">':'<div>';var cl=r.href?'</a>':'</div>';
 return op+'<div class="krc" style="border-left:2px solid #2fd4c4;cursor:pointer"><div class="rt"><span class="sym"><span style="color:#5fe0d4;font-weight:800">#'+r.rank+'</span> '+r.sym+cf+'</span><span class="odds" style="color:#5fe0d4">'+r.score.toFixed(1)+'</span></div>'
  +'<div class="rd"><span style="color:'+sc+';font-weight:800">'+r.side+'</span> · '+(r.med>=0?'+':'')+r.med+'% median · '+r.dur+'</div>'
  +'<div class="rd" style="font-size:11px"><b style="color:'+ec+'">edge '+(r.edge>=0?'+':'')+r.edge+' pts</b> · '+r.odds+'% win vs '+r.base+'% base</div>'
  +'<div class="rb"><b style="color:#2fd4c4">&#9656;</b> '+srcs+' <span style="color:#5fe0d4">· regime study ↗</span></div></div>'+cl;}
kfill('kr_bt',RS_BT,kbtcard,'No live board yet - the engine prices off live option quotes (runs 15:40 on trading days).');
kfill('kr_t15',RS_T15,kt15card,'No idea cleared the Testing 15 bar this session.');
kfill('kr_ensemble',RS_ENSEMBLE,kecard,'No ensemble ideas this session.');
function kgapcard(r){var up=r.dir==='up';var dc=up?'#22e06a':'#ff3b47';
 var live=r.live?'<span style="background:#f0b429;color:#1a1200;border-radius:9px;padding:1px 6px;font-size:9px;font-weight:800;margin-left:5px">LIVE '+(r.last_gap>=0?'+':'')+r.last_gap+'%</span>':'';
 live+=(r.lens==='mirror')?'<span style="background:#2b3340;color:#9fb3c8;border-radius:9px;padding:1px 6px;font-size:9px;font-weight:800;margin-left:5px;letter-spacing:.03em">MIRROR</span>':'';
 var op=r.href?'<a href="'+r.href+'" target="_blank" style="text-decoration:none;color:inherit;display:block">':'<div>';var cl=r.href?'</a>':'</div>';
 return op+'<div class="krc" style="border-left:2px solid '+(r.live?'#f0b429':'#39c5cf')+';cursor:pointer'+(r.live?';background:#1c1a0f':'')+'"><div class="rt"><span class="sym">'+r.name+live+'</span><span class="odds" style="color:'+dc+'">'+r.win+'%</span></div>'
  +'<div class="rd">gap '+(up?'+':'')+r.thr+'% · '+(up?'continues':'bounces')+' '+r.win+'% · <span style="color:'+(r.med>=0?"#22e06a":"#ff3b47")+'">'+(r.med>=0?'+':'')+r.med+'% med</span> · n'+r.n+'</div>'
  +'<div class="rb"><b style="color:#39c5cf">&#9656;</b> '+r.glabel+' · since '+r.regime_lbl+' · <span style="color:#39c5cf">chart + brief ↗</span></div></div>'+cl;}
kfill('kr_gapstand',RS_GAPSTAND,kgapcard,'No gap standouts cleared the pool this session.');
kfill('kr_singles',RS_SINGLES,kdcard,'No single-name ideas this session.');
kfill('kr_etfs',RS_ETFS,kdcard,'No ETF ideas cleared the edge this session.');
kfill('kr_commo',RS_COMMO,kdcard,'No commodity ideas this session.');
kfill('kr_ratios',RS_RATIOS,krcard,'No ratio spreads this session.');
function kwcard(r){var sc=r.side==='LONG'?'#22e06a':'#ff3b47';
 return '<div class="krc" style="border-left:2px solid #a371f7"><div class="rt"><span class="sym">'+r.sym+'</span><span class="odds">'+r.odds+'%</span></div>'
  +'<div class="rd"><span style="color:'+sc+';font-weight:800">'+r.side+'</span> · '+(r.med>=0?'+':'')+r.med+'% median · '+r.dur+'</div>'
  +edgeChip(r)+'<div class="rb"><b style="color:#a371f7">&#9656;</b> '+r.basis+(r.struct?' · '+r.struct:'')+'</div></div>';}
kfill('kr_screener',RS_SCREENER,kscard,'No screener extremes.');
kfill('kr_weekly',RS_WEEKLY,kwcard,'No weekly ideas this week.');
function kwscard(r){var sc=r.side==='LONG'?'#22e06a':'#ff3b47';
 return '<div class="krc" style="border-left:2px solid #f0883e"><div class="rt"><span class="sym">'+r.sym+'</span><span class="odds">'+r.odds+'%</span></div>'
  +'<div class="rd"><span style="color:'+sc+';font-weight:800">'+r.side+'</span> · '+(r.med>=0?'+':'')+r.med+'% median · '+r.dur+' <span style="color:#8b98a8;font-size:10px;text-transform:uppercase">'+r.grp+'</span></div>'
  +edgeChip(r)+'<div class="rb"><b style="color:#f0883e">&#9656;</b> '+r.basis+(r.struct?' · '+r.struct:'')+'</div></div>';}
kfill('kr_wspreads',RS_WSPREADS,kwscard,'No weekly spread/commodity ideas this week.');
function kxcard(r){var sc=r.revert==='LONG'?'#22e06a':'#ff3b47';var tc=r.tier==='extreme'?'#ff3b47':'#e3b341';
 return '<div class="krc" style="border-left:2px solid #e3b341"><div class="rt"><span class="sym">'+r.sym+'</span><span class="odds" style="color:'+tc+'">'+r.tier.toUpperCase()+'</span></div>'
  +'<div class="rd"><span style="color:'+sc+';font-weight:800">'+r.revert+'</span> revert · held '+r.held+' · '+r.n+'/3 MAs</div>'
  +'<div class="rb"><b style="color:#e3b341">&#9656;</b> '+r.ml+'</div>'
  +'<div class="rb" style="color:#8b98a8;font-size:11px">'+r.align+'</div></div>';}
kfill('kr_stretch',RS_STRETCH,kxcard,'No multi-MA stretch events in the book right now.');
function kxwatch(r){return '<div class="krc" style="border-left:2px solid #3a4453;opacity:.9"><div class="rt"><span class="sym">'+r.sym+'</span><span class="odds" style="color:#8b98a8">'+r.top+'p</span></div>'
  +'<div class="rb" style="color:#8b98a8"><b style="color:#8b98a8">&#9656;</b> watch · '+r.ml+'</div></div>';}
kfill('kr_stretch_watch',RS_STRETCH_WATCH,kxwatch,'');
"""
desk_js = "<script>const DIALS=" + json.dumps(dials) + ";const POS=" + json.dumps(pos_dials) + ";" + _JS_DIAL + _JS_DESK + "</script>"
attn_js = "<script>const RAIL=" + json.dumps(rail) + ";" + _JS_ATTN + "</script>"
radar_js = ("<script>const RS_BT=" + json.dumps(radar_bt) + ";const RS_T15=" + json.dumps(radar_t15) + ";const RS_ENSEMBLE=" + json.dumps(radar_ensemble)
            + ";const RS_GAPSTAND=" + json.dumps(gapstand)
            + ";const RS_SINGLES=" + json.dumps(radar_singles)
            + ";const RS_ETFS=" + json.dumps(radar_etfs)
            + ";const RS_COMMO=" + json.dumps(radar_commo)
            + ";const RS_RATIOS=" + json.dumps(radar_ratios)
            + ";const RS_SCREENER=" + json.dumps(radar_screener)
            + ";const RS_WEEKLY=" + json.dumps(radar_weekly)
            + ";const RS_WSPREADS=" + json.dumps(radar_wspreads)
            + ";const RS_STRETCH=" + json.dumps(radar_stretch)
            + ";const RS_STRETCH_WATCH=" + json.dumps(radar_stretch_watch) + ";" + _JS_RADAR + "</script>")

_deploy_banner = ("" if not slate else
  f'<a href="deployments.html" style="display:block;text-decoration:none;margin-top:6px;background:linear-gradient(90deg,#12321f,#0d1117);'
  f'border:1px solid #2ea04366;border-left:3px solid #2ea043;border-radius:9px;padding:11px 15px">'
  f'<span style="color:#3fb950;font-weight:800;font-size:13px">🚀 {slate["totals"]["n"]} positions staged · pending deployment</span>'
  f'<span style="color:#8b949e;font-size:12px"> — ${slate["totals"]["capital"]:,.0f} capital · ${slate["totals"]["gross"]:,.0f} gross ({slate["totals"]["gross_lev"]}:1) · '
  f'queued from the Daily-Testing + Spread-Lab scans → <span style="color:#39c5cf">open Deployments →</span></span></a>')
desk_body = f"""
  {_deploy_banner}
  {CK.desk_html(BOOK, _ctx)}
  <details class="more"><summary>Position dials <span>&middot; one dial per position, arc = its place on the exit ladder</span></summary>
  <div class="k-instr kpos" id="kpos" style="margin-top:12px"></div></details>
  {TP_BLOCK}
  {desk_js}
"""
radar_body = f"""
  {CK.radar_table(rslate, gapstand, _held_pnl)}
  <details class="more"><summary>Card view by feed <span>&middot; every feed's own section, as before</span></summary>
  <div class="sec" style="margin-top:8px"><h2>📡 Radar · Daily Testing candidates</h2><div class="d">Fresh best-probability ideas from <b>{radar_gen}</b> — each cleared a confirming forward edge (win-rate &times; median over 5/10/21 sessions). Staged here for review; <b style="color:#9aa7b8">not deployed</b> until you give the go-ahead.</div></div>
  <div class="sec" style="margin-top:14px;border-top:2px solid #c792ea;padding-top:13px"><h2 style="color:#c792ea">Best Trades &middot; {len(radar_bt)}</h2><div class="d"><b style="color:#c792ea">The trade-type engine.</b> Every idea that clears the Testing bar funnels in; for each single stock or ETF the engine prices every structure (stock, calls, puts, verticals, credit spreads, straddles, iron condors, covered calls and puts) off the <b>live option chain</b> against a scenario distribution (the stock&#39;s own return spread over the option&#39;s life, shifted by the signal&#39;s measured edge) and keeps the one with the best <b>Kelly growth</b> &mdash; risk-adjusted expectancy, not probability of profit alone. Score = growth; POP, EV on risk and the 5th-percentile outcome on the card. Hover for the legs; click for every structure tried. {("Board built " + radar_bt_gen + ". ") if radar_bt_gen else ""}<b style="color:#9aa7b8">Staged, not deployed.</b></div></div>
  <div class="kradar" id="kr_bt"></div>
  <div class="sec" style="margin-top:14px;border-top:2px solid #f0b429;padding-top:13px"><h2 style="color:#f0b429">Testing 15 &middot; {len(radar_t15)}</h2><div class="d"><b style="color:#f0b429">The 15 best ideas across every Testing bucket</b> ({radar_t15m.get("pooled", 0)} name/direction pairs pooled, {radar_t15m.get("eligible", 0)} cleared the bar). Ranked by <b>edge over base</b> &mdash; the evidence-weighted average across every bucket that measured one &mdash; shrunk for sample size, with a bonus when independent buckets agree. Only ideas with a <b>measured</b> base rate qualify (edge &ge; +5, n &ge; 15, positive median). Near-duplicates are <b>one trade</b> (60-day returns correlated &gt; 0.85: the siblings are listed on the card). Left off: direction conflicts ({", ".join(radar_t15m.get("conflicts") or []) or "none"}) and names already held the same way ({", ".join(radar_t15m.get("held") or []) or "none"}). Hover a card for each bucket&#39;s own read; click for its study. <b style="color:#9aa7b8">Staged, not deployed.</b></div></div>
  <div class="kradar" id="kr_t15"></div>
  <div class="sec" style="margin-top:14px;border-top:2px solid #2fd4c4;padding-top:13px"><h2 style="color:#5fe0d4">🎼 Ensemble 25 · {len(radar_ensemble)}</h2><div class="d"><b style="color:#5fe0d4">The daily consensus board.</b> Every research feed pooled and run through one model, ranked by <b>edge over the name's own base rate</b> &times; <b>confluence</b> (independent feeds agreeing). A high win-rate that only matches the drift is culled; the top 25 are what genuinely beat their base. Complements <a href="storm50.html" style="color:#5fe0d4">STORM 50</a> (rigor-ranked). <a href="ensemble25.html" style="color:#5fe0d4">Full board →</a></div></div>
  <div class="kradar" id="kr_ensemble"></div>
  <div class="sec" style="margin-top:14px;border-top:2px solid #39c5cf;padding-top:13px"><h2 style="color:#7fe0e8">🕳 Gap Standouts · {len(gapstand)}</h2><div class="d"><b style="color:#7fe0e8">Single-name gap setups that beat their pool.</b> From the <a href="https://alphaquery-research.pages.dev/gap_regime.html" target="_blank" style="color:#7fe0e8">Gap-Open Regime study</a> — names whose own forward path after a significant gap has a higher win rate than the pooled group (semi/AI/index since Oct 1 2025 · energy since Mar 1 2026). A <b style="color:#f0b429">LIVE</b> tag lights up when the name is actually gapping into its trigger today. Click any card for the clean chart + trade brief.</div></div>
  <div class="kradar" id="kr_gapstand"></div>
  <div class="sec" style="margin-top:14px;border-top:2px solid #a371f7;padding-top:13px"><h2 style="color:#c9a9ff">🗓 Weekly Ideas · week ending {radar_weekend} · {len(radar_weekly)}</h2><div class="d"><b style="color:#c9a9ff">New — weekly-bar signals.</b> The same reversal/trend family read on the <b>full weekly candle</b> (Mon open → Fri close, the week's high/low), not just Friday's session, with the edge measured on prior <b>weekly</b> analogs. A steadier, lower-noise read than the daily scan below.</div></div>
  <div class="kradar" id="kr_weekly"></div>
  <div class="sec" style="margin-top:14px;border-top:2px solid #f0883e;padding-top:13px"><h2 style="color:#f0b878">🧩 Weekly Spreads &amp; Commodities · {len(radar_wspreads)}</h2><div class="d"><b style="color:#f0b878">New — weekly-bar signals on futures &amp; ratio spreads.</b> The same weekly-candle reversal/trend family read on the 20 commodity futures and every <b>tradeable</b> A/B price ratio, edge measured on each line's own weekly analogs.</div></div>
  <div class="kradar" id="kr_wspreads"></div>
  <div class="sec" style="margin-top:14px;border-top:2px solid #e3b341;padding-top:13px"><h2 style="color:#f0c869">🧲 Stretch Extremes · held book · {len(radar_stretch)}</h2><div class="d"><b style="color:#f0c869">Mean-reversion on names we hold.</b> Positions where <b>&ge;2 of the 3 MAs</b> (21/65/200) sit at a stretch extreme over ~3y — an "event" has pushed price to the edge. <b style="color:#ff3b47">Extreme</b> = &ge;95th pct · <b style="color:#e3b341">building</b> = &ge;90th. The call fades the stretch (revert toward the MA). As of {radar_stretch_asof or "n/a"}.</div></div>
  <div class="kradar" id="kr_stretch"></div>
  <div class="sec" style="margin-top:4px"><div class="d" style="color:#8b98a8">Watch — held names with a single MA already at the ≥95th extreme, approaching the 2-of-3 gate:</div></div>
  <div class="kradar" id="kr_stretch_watch"></div>
  <div class="sec" style="margin-top:18px;border-top:1px solid #1c2430;padding-top:12px"><h2>📅 Daily candidates · {radar_weekend and "vs the weekly view above" or ""}</h2></div>
  <div class="sec" style="margin-top:8px"><h2>Single-name stocks · {len(radar_singles)}</h2></div>
  <div class="kradar" id="kr_singles"></div>
  <div class="sec" style="margin-top:16px"><h2>ETFs · {len(radar_etfs)}</h2></div>
  <div class="kradar" id="kr_etfs"></div>
  <div class="sec" style="margin-top:16px"><h2>Commodities · {len(radar_commo)}</h2></div>
  <div class="kradar" id="kr_commo"></div>
  <div class="sec" style="margin-top:16px"><h2>Ratio spreads · {len(radar_ratios)}</h2><div class="d">Cleared a confirming forward edge on the pair.</div></div>
  <div class="kradar" id="kr_ratios"></div>
  <div class="sec" style="margin-top:16px"><h2>Spread screener · {len(radar_screener)}</h2><div class="d">Most stretched pairs by composite Z-score (distance from the 21/65/200-day means) — <b style="color:#22e06a">cheap → buy the ratio</b> / <b style="color:#ff3b47">rich → fade</b>.</div></div>
  <div class="kradar" id="kr_screener"></div>
  </details>
  {radar_js}
"""

# ── DEPLOYMENTS (own tab): today's orders — done or pending ──────────────────
deploy_body = f"""
  {pending_deployment()}
  <div class="sec" style="margin-top:8px"><h2>Deployments · order blotter</h2><div class="d">Every order — <b>fill · add · trim · cut</b> — timestamped as it executes, newest first. Working &amp; queued orders sit up top; each drops into the blotter the moment it fills. · {n_pend} working · <a href="index.html" style="color:#39c5cf;text-decoration:none">← Desk</a></div></div>
  {deployments()}
"""

# ── EXITS (own tab): the 20-30-30-20 ladder per position ─────────────────────
exits_body = f"""
  {CK.exits_next_html(BOOK)}
  <div class="sec" style="margin-top:8px"><h2>Exits &mdash; what actually closes each position</h2><details class="how"><summary>How this works</summary><div>Each position is shown under the one mechanism that will exit it: the <b style="color:#3fb950">auto-ladder</b> (20-30-30-20, fires by itself), a <b style="color:#a371f7">buy-write unit</b> (stock and call leave together), <b style="color:#39c5cf">desk levels</b> (your stop and targets, enforced every half hour), or <b style="color:#f85149">no price exit</b> (only the time rung) &mdash; for those, volatility-sized suggestions are shown but nothing fires until you set levels. Ratio pairs run one ladder on the ratio. Every card shows its time exit.</div></details></div>
  {exits_table()}
"""

# ── P&L (own tab): TODAY-FORWARD only (clean slate from Aug 3) ────────────────
_lcx = [pt["t"] for pt in live_curve]; _lcy = [pt["pnl"] for pt in live_curve]
pnl_body = f"""
  <div class="hero">
    <div><div class="hl">P&amp;L · live book{" (open + realized)" if realized_total else ""}</div><div class="hv {cls(open_total)}">{money(open_total, True)}</div></div>
    <div class="hstat"><span class="v">{n_open}</span><span class="s">open positions</span></div>
    <div class="hstat"><span class="v">{(riskm or {}).get("exp_", {}).get("gross_pct", 0)}%</span><span class="s">gross exposure (margin for futures)</span></div>
    <div class="hstat"><span class="v">${NAVF:,.0f}</span><span class="s">NAV</span></div>
    <div class="hstat"><span class="v" style="font-size:14px">since Aug 3, 2026</span><span class="s">clean slate · <a href="completed.html#m=2026-07" style="color:#7aa2c8;text-decoration:none">July archive →</a></span></div>
  </div>
  <div class="sec" style="margin-top:8px"><h2>The book vs SPY · since Aug 3</h2><div class="d">Realized + open P&amp;L at each day's last mark, against SPY bought with the same ${NAVF:,.0f} on the first day. The gap is what the book earned beyond the market.</div></div>
  <div class="panel">{CK.bench_svg(riskm, live_curve) or curve_svg(_lcx, _lcy)}</div>
  {CK.heatmap(riskm)}
  <div class="ksec"><h3>P&amp;L by research feed <span>which feeds pay &middot; banked = trades exited in full, open = still marked</span></h3>{CK.feed_table(riskm, _open_by_feed)}</div>
  <div class="sec"><h2>Open P&amp;L · mark-to-market</h2><div class="d">Unrealized P&amp;L on the {n_open} open position(s), marked to the tape. <b>Click any row</b> for the trade's <b>day-by-day P&amp;L</b> — day 1 = its entry day's close, one point per session until it completes. Fully-exited trades &amp; their realized P&amp;L are on the <a href="completed.html" style="color:#39c5cf;text-decoration:none">Completed</a> tab.</div></div>
  {open_pnl_table()}
  {TP_BLOCK}
"""

# ── COMPLETED (own tab): August trades exited in full ────────────────────────
_aug_real = sum((p.get("realized") or 0) for p in closed_live)
_mtd = sum((p.get("realized") or 0) for p in closed_live if str(_spec.get(p["id"], {}).get("exit_dt") or "")[:7] == TODAY[:7])
completed_body = f"""
  <div class="hero">
    <div><div class="hl">Realized · closed since Aug 3</div><div class="hv {cls(_aug_real)}">{money(_aug_real, True)}</div></div>
    <div class="hstat"><span class="v">{len(closed_live)}</span><span class="s">trades exited in full since Aug 3</span></div>
    <div class="hstat"><span class="v {cls(st['total'])}">{money(st['total'], True)}</span><span class="s">July archive &middot; {st['n_lib']} trades on its own ${nav:,.0f} base</span></div>
  </div>
  <div class="sec" style="margin-top:8px"><h2>Completed trades</h2><div class="d">Every trade exited in full, July archive included. Pick a month or a feed; click a row for its day-by-day P&amp;L. <b>Why it closed</b> is the exit order itself.</div></div>
  {CK.completed_html(_ctx)}
  {TP_BLOCK}
"""

# ── HISTORIC (own tab): the pre-reset July book — realized P&L + closed trades ─
historic_body_old = f"""
  <div class="hero">
    <div><div class="hl">July realized P&amp;L</div><div class="hv {cls(st['total'])}">{money(st['total'], True)}</div></div>
    <div class="hstat"><span class="v">{wr}%</span><span class="s">{st['n_win']}W · {st['n_loss']}L win rate</span></div>
    <div class="hstat"><span class="v dn">{money(st['mdd'])}</span><span class="s">max drawdown</span></div>
    <div class="hstat"><span class="v"><span class="up">{money(st['best'], True)}</span> / <span class="dn">{money(st['worst'])}</span></span><span class="s">best / worst day</span></div>
    <div class="hstat"><span class="v">{st['n_lib']}</span><span class="s">closed trades</span></div>
  </div>
  <div class="sec" style="margin-top:8px"><h2>July equity curve</h2><div class="d">Cumulative realized P&amp;L through Jul 31, ${nav:,.0f} base — the prior book, closed and archived before the Aug 3 reset.</div></div>
  <div class="panel">{curve_svg(d["curve"]["x"], d["curve"]["y"])}</div>
  <div class="sec"><h2>Closed trades · July</h2><div class="d">Every completed trade with its full fill path · {st['n_lib']} closed · the historic record.</div></div>
  {lib_table()}
"""

historic_body = ('<div class="empty">The July archive now lives on the <a href="completed.html#m=2026-07" style="color:#7aa2c8">Completed</a> tab with every other closed trade.'
                 '<script>location.replace("completed.html#m=2026-07")</script></div>')
# ── RISK tab — Trading Risk model (Grant) ────────────────────────────────────
def _card(v, s, color="#e8eef5", sub=""):
    return (f'<div style="background:#0d1117;border:1px solid #1c2430;border-radius:9px;padding:11px 14px;min-width:120px">'
            f'<div style="font-size:22px;font-weight:800;color:{color};font-variant-numeric:tabular-nums">{v}</div>'
            f'<div style="font-size:11px;color:#8b98a8;margin-top:2px">{s}</div>'
            + (f'<div style="font-size:10.5px;color:#5f6b7a;margin-top:1px">{sub}</div>' if sub else "") + '</div>')

def _cards(items):
    return '<div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:8px">' + "".join(items) + '</div>'

def _hist_svg(bins):
    if not bins: return '<div class="empty">No trade history.</div>'
    W, H, PADL, PH = 1000, 210, 20, 150; n = len(bins); bw = (W - PADL - 20) / n
    mx = max(b["c"] for b in bins) or 1
    s = [f'<svg viewBox="0 0 {W} {H}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    for i, b in enumerate(bins):
        h = b["c"] / mx * PH; x = PADL + i * bw; y = 16 + PH - h
        col = UP if b["lo"] >= 0 else (DN if b["hi"] <= 0 else "#e3b341")
        s.append(f'<rect x="{x+3:.1f}" y="{y:.1f}" width="{bw-6:.1f}" height="{h:.1f}" rx="2" fill="{col}" opacity=".82"/>')
        if b["c"]:
            s.append(f'<text x="{x+bw/2:.1f}" y="{y-4:.1f}" text-anchor="middle" class="axl">{b["c"]}</text>')
    for i in range(0, n, 2):
        s.append(f'<text x="{PADL+i*bw+bw/2:.1f}" y="{H-6}" text-anchor="middle" class="axl">${bins[i]["lo"]:,}</text>')
    return "".join(s) + "</svg>"

def _roll_svg(x, y):
    y = [v for v in y]; n = len(y)
    if n < 3: return '<div class="empty">Not enough history for a rolling window.</div>'
    W, H, PX, PR, PY, PH = 1000, 200, 50, 986, 14, 150; PW = PR - PX; B = PY + PH
    mn, mx = min(y), max(y); pad = (mx - mn) * 0.12 or 1; mn -= pad; mx += pad
    sx = lambda i: PX + i / (n - 1) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    s = [f'<svg viewBox="0 0 {W} {H}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    for k in range(4):
        gv = mn + (mx - mn) * k / 3; gy = sy(gv)
        s.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#1c2430"/>')
        s.append(f'<text x="{PX-8}" y="{gy+4:.1f}" text-anchor="end" class="axl">{gv:.1f}</text>')
    s.append(f'<path d="{"M"+"".join((("L" if i else "")+f"{sx(i):.1f} {sy(v):.1f} ") for i,v in enumerate(y))}" fill="none" stroke="#39c5cf" stroke-width="2"/>')
    s.append(f'<circle cx="{sx(n-1):.1f}" cy="{sy(y[-1]):.1f}" r="4" fill="#39c5cf"/>')
    s.append(f'<text x="{sx(n-1)-8:.1f}" y="{sy(y[-1])-9:.1f}" text-anchor="end" class="eqlab" fill="#39c5cf">{y[-1]:.1f}</text>')
    for i in (0, n // 2, n - 1):
        s.append(f'<text x="{sx(i):.1f}" y="{B+18}" text-anchor="middle" class="axl">{x[i][5:]}</text>')
    return "".join(s) + "</svg>"

def _slug_disp(v):
    return "&#8734;" if v is None else f'{v}'   # infinite slugging = wins, no losses yet

def _quad_svg(rows, labelkey):
    """Grant's win-rate x slugging diagnostic grid. x = win %, y = slugging ratio.
    Split at win=50% and slug=1: top-left = few big wins (directional), bottom-right = many small
    wins (premium/credit). Dot colored by realized P&L sign, sized by trade count."""
    pts = [r for r in rows if r.get("n")]
    if not pts: return '<div class="empty">No closed trades yet.</div>'
    W, H, PADL, PADR, PADT, PADB = 1000, 360, 60, 220, 22, 40
    PW = W - PADL - PADR; PH = H - PADT - PADB; B = PADT + PH
    finite = [r["slug"] for r in pts if isinstance(r.get("slug"), (int, float))]
    ymax = max(2.0, float(math.ceil(max(finite) if finite else 2.0)))
    sx = lambda w: PADL + max(0, min(100, w)) / 100 * PW
    sy = lambda v: PADT + (ymax - max(0, min(ymax, v))) / ymax * PH
    xm = sx(50); ym = sy(1)
    s = [f'<svg viewBox="0 0 {W} {H}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    s.append(f'<rect x="{PADL}" y="{PADT}" width="{xm-PADL:.1f}" height="{ym-PADT:.1f}" fill="#39c5cf" opacity=".06"/>')
    s.append(f'<rect x="{xm:.1f}" y="{ym:.1f}" width="{sx(100)-xm:.1f}" height="{B-ym:.1f}" fill="#a371f7" opacity=".06"/>')
    for k in range(5):
        gv = ymax * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PADL}" y1="{gy:.1f}" x2="{sx(100):.1f}" y2="{gy:.1f}" stroke="#1c2430"/>')
        s.append(f'<text x="{PADL-8}" y="{gy+4:.1f}" text-anchor="end" class="axl">{gv:.1f}</text>')
    for wv in (0, 25, 50, 75, 100):
        s.append(f'<text x="{sx(wv):.1f}" y="{B+18}" text-anchor="middle" class="axl">{wv}%</text>')
    s.append(f'<line x1="{xm:.1f}" y1="{PADT}" x2="{xm:.1f}" y2="{B}" stroke="#3a4453" stroke-dasharray="4 3"/>')
    s.append(f'<line x1="{PADL}" y1="{ym:.1f}" x2="{sx(100):.1f}" y2="{ym:.1f}" stroke="#3a4453" stroke-dasharray="4 3"/>')
    s.append(f'<text x="{sx(100)-4:.1f}" y="{ym-6:.1f}" text-anchor="end" class="axl" fill="#6b7686">slug = 1 (breakeven payoff)</text>')
    s.append(f'<text x="{PADL+6}" y="{PADT+14}" class="axl" fill="#39c5cf">few big wins - directional</text>')
    s.append(f'<text x="{sx(100)-4:.1f}" y="{B-6}" text-anchor="end" class="axl" fill="#a371f7">many small wins - premium/credit</text>')
    for r in pts:
        sv = r.get("slug"); inf = sv is None
        cx = sx(r["win"]); cy = sy(ymax if inf else sv)
        col = UP if r["total"] >= 0 else DN
        rad = 5 + min(9, (r["n"] or 0) ** 0.5 * 1.6)
        s.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{rad:.1f}" fill="{col}" opacity=".85" stroke="#0b0e13" stroke-width="1"/>')
        s.append(f'<text x="{cx+rad+5:.1f}" y="{cy+4:.1f}" class="axl" fill="#c9d4e0">{r.get(labelkey, "")} ({_slug_disp(sv)})</text>')
    s.append(f'<text x="{PADL}" y="{H-4}" class="axl">Win rate -&gt;</text>')
    return "".join(s) + "</svg>"

def _tbl(headers, rows):
    h = "".join(f"<th>{c}</th>" for c in headers)
    return f'<div class="tw"><table><thead><tr>{h}</tr></thead><tbody>{rows}</tbody></table></div>'

_MCOLORS = ["#39c5cf", "#3fb950", "#e3b341", "#a371f7", "#f0883e", "#f85149", "#1B7A6E", "#db61a2"]
def _stack_svg(days, months, stacks):
    if not days: return '<div class="empty">No day-of-month data yet.</div>'
    import datetime as _dt
    mlab = [_dt.date(int(m[:4]), int(m[5:7]), 1).strftime("%b %Y") for m in months]
    n = len(days); nm = len(months)
    W, H, PADL, PADB, PADT = 1000, 300, 58, 34, 34; PW = W - PADL - 16; PH = H - PADB - PADT
    pos = [sum(v for v in stacks[i] if v > 0) for i in range(n)]
    neg = [sum(v for v in stacks[i] if v < 0) for i in range(n)]
    ymax = max(pos + [0]); ymin = min(neg + [0]); rng = (ymax - ymin) or 1
    sy = lambda v: PADT + (ymax - v) / rng * PH
    bw = PW / n
    s = [f'<svg viewBox="0 0 {W} {H}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = ymin + rng * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PADL}" y1="{gy:.1f}" x2="{W-16}" y2="{gy:.1f}" stroke="#1c2430"/>')
        s.append(f'<text x="{PADL-6}" y="{gy+4:.1f}" text-anchor="end" class="axl">${gv:,.0f}</text>')
    for i in range(n):
        x = PADL + i * bw + 3; w = bw - 6; up = 0.0; dn = 0.0
        for j in range(nm):
            v = stacks[i][j]
            if v > 0:
                s.append(f'<rect x="{x:.1f}" y="{sy(up+v):.1f}" width="{w:.1f}" height="{v/rng*PH:.1f}" fill="{_MCOLORS[j%len(_MCOLORS)]}" opacity=".92"/>'); up += v
            elif v < 0:
                s.append(f'<rect x="{x:.1f}" y="{sy(dn):.1f}" width="{w:.1f}" height="{-v/rng*PH:.1f}" fill="{_MCOLORS[j%len(_MCOLORS)]}" opacity=".5"/>'); dn += v
        s.append(f'<text x="{x+w/2:.1f}" y="{H-PADB+15}" text-anchor="middle" class="axl">{days[i]}</text>')
    s.append(f'<line x1="{PADL}" y1="{sy(0):.1f}" x2="{W-16}" y2="{sy(0):.1f}" stroke="#3a4453" stroke-width="1.2"/>')
    lx = PADL
    for j, ml in enumerate(mlab):
        s.append(f'<rect x="{lx}" y="8" width="11" height="11" rx="2" fill="{_MCOLORS[j%len(_MCOLORS)]}"/><text x="{lx+16}" y="18" class="axl">{ml}</text>')
        lx += 92
    return "".join(s) + "</svg>"

def _seq_svg(seq):
    """Per-trade realized outcomes in exit order (Completed tab only) — one bar per closed trade,
    green/red by sign, biggest win/loss labelled. Reads left→right as the book's banked history."""
    if not seq: return '<div class="empty">No completed trades yet.</div>'
    W, H, PADL, PADR, PADT, PADB = 1000, 240, 62, 14, 22, 30
    PW = W - PADL - PADR; PH = H - PADT - PADB; n = len(seq)
    vals = [r["r"] for r in seq]; ymax = max(vals + [0]); ymin = min(vals + [0]); rng = (ymax - ymin) or 1
    sy = lambda v: PADT + (ymax - v) / rng * PH
    bw = PW / n; z0 = sy(0)
    s = [f'<svg viewBox="0 0 {W} {H}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = ymin + rng * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PADL}" y1="{gy:.1f}" x2="{W-PADR}" y2="{gy:.1f}" stroke="#1c2430"/>')
        s.append(f'<text x="{PADL-6}" y="{gy+4:.1f}" text-anchor="end" class="axl">${gv:,.0f}</text>')
    ibig = vals.index(max(vals)); ismall = vals.index(min(vals))
    for i, r in enumerate(seq):
        v = r["r"]; x = PADL + i * bw
        y = sy(max(v, 0)); h = abs(v) / rng * PH
        s.append(f'<rect x="{x+0.5:.1f}" y="{y:.1f}" width="{max(1.0, bw-1):.1f}" height="{max(h, 0.8):.1f}" fill="{UP if v >= 0 else DN}" opacity=".85">'
                 f'<title>{r["sym"]} · {r["ts"]} · {money(v, True)}</title></rect>')
    s.append(f'<line x1="{PADL}" y1="{z0:.1f}" x2="{W-PADR}" y2="{z0:.1f}" stroke="#3a4453" stroke-width="1.2"/>')
    for i, col, dy in ((ibig, UP, -6), (ismall, DN, 14)):
        cx = PADL + i * bw + bw / 2; cy = sy(vals[i]) + dy
        anc = "end" if cx > W * 0.8 else ("start" if cx < W * 0.2 else "middle")
        s.append(f'<text x="{cx:.1f}" y="{cy:.1f}" text-anchor="{anc}" class="axl" fill="{col}">{seq[i]["sym"][:22]} {money(vals[i], True)}</text>')
    for i, anc in ((0, "start"), (n // 2, "middle"), (n - 1, "end")):
        s.append(f'<text x="{PADL+i*bw+bw/2:.1f}" y="{H-8}" text-anchor="{anc}" class="axl">#{i+1} · {seq[i]["ts"][5:10]}</text>')
    return "".join(s) + "</svg>"

def _overlay_svg(x, marked, banked):
    """Banked (completed-only) vs marked (mark-to-market) cumulative P&L on one day grid.
    The shaded band between them is open P&L still at risk — what the book is carrying, not what it has kept."""
    n = len(x)
    if n < 2 or len(marked) != n or len(banked) != n: return '<div class="empty">Not enough history for the overlay.</div>'
    W, H, PX, PR, PY, PH = 1000, 320, 66, 986, 26, 240; PW = PR - PX; B = PY + PH
    allv = marked + banked; mn, mx = min(0, min(allv)), max(0, max(allv)); pad = (mx - mn) * 0.10 or 200; mn -= pad; mx += pad
    sx = lambda i: PX + i / (n - 1) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    TEAL, MK = "#39c5cf", (UP if marked[-1] >= 0 else DN)
    s = [f'<svg viewBox="0 0 {W} {H}" class="eq" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#1c2430"/>')
        s.append(f'<text x="{PX-8}" y="{gy+4:.1f}" text-anchor="end" class="axl">${gv:,.0f}</text>')
    if mn < 0 < mx: s.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#3a4453" stroke-width="1.2"/>')
    # at-risk band: marked path forward, banked path back — amber where marked > banked, red where the book is under water vs banked
    band = "M" + " L".join(f"{sx(i):.1f} {sy(v):.1f}" for i, v in enumerate(marked)) + " L" + " L".join(f"{sx(i):.1f} {sy(v):.1f}" for i, v in reversed(list(enumerate(banked)))) + " Z"
    s.append(f'<path d="{band}" fill="#e3b341" opacity=".14"/>')
    line = lambda ys: "M" + " L".join(f"{sx(i):.1f} {sy(v):.1f}" for i, v in enumerate(ys))
    s.append(f'<path d="{line(marked)}" fill="none" stroke="{MK}" stroke-width="1.6" opacity=".9"/>')
    s.append(f'<path d="{line(banked)}" fill="none" stroke="{TEAL}" stroke-width="2.4"/>')
    s.append(f'<circle cx="{sx(n-1):.1f}" cy="{sy(marked[-1]):.1f}" r="3.5" fill="{MK}"/>')
    s.append(f'<circle cx="{sx(n-1):.1f}" cy="{sy(banked[-1]):.1f}" r="4" fill="{TEAL}"/>')
    # end labels, pushed apart if the two lines finish close together
    ym, yb = sy(marked[-1]), sy(banked[-1])
    if abs(ym - yb) < 16: ym, yb = (min(ym, yb) - 8, max(ym, yb) + 8) if marked[-1] >= banked[-1] else (max(ym, yb) + 8, min(ym, yb) - 8)
    s.append(f'<text x="{sx(n-1)-8:.1f}" y="{ym-6:.1f}" text-anchor="end" class="eqlab" fill="{MK}">marked {money(marked[-1], True)}</text>')
    s.append(f'<text x="{sx(n-1)-8:.1f}" y="{yb+14:.1f}" text-anchor="end" class="eqlab" fill="{TEAL}">banked {money(banked[-1], True)}</text>')
    gap = marked[-1] - banked[-1]
    s.append(f'<rect x="{PX}" y="8" width="11" height="11" rx="2" fill="{TEAL}"/><text x="{PX+16}" y="18" class="axl">banked · completed only</text>')
    s.append(f'<rect x="{PX+190}" y="8" width="11" height="11" rx="2" fill="{MK}"/><text x="{PX+206}" y="18" class="axl">marked · realized + open</text>')
    s.append(f'<rect x="{PX+380}" y="8" width="11" height="11" rx="2" fill="#e3b341" opacity=".5"/><text x="{PX+396}" y="18" class="axl">at risk now {money(gap, True)}</text>')
    for i in (0, n // 2, n - 1):
        s.append(f'<text x="{sx(i):.1f}" y="{B+18}" text-anchor="middle" class="axl">{x[i][5:]}</text>')
    return "".join(s) + "</svg>"

if riskm:
    P, DDp, T, X = riskm["perf"], riskm["dd"], riskm["trades"], riskm["exp_"]
    C = riskm.get("completed") or {}
    _pc = _cards([
        _card(f'{money(C.get("total", 0), True)}', "Banked P&L (completed only)", UP if C.get("total", 0) >= 0 else DN, f'{C.get("n", 0)} trades exited in full · last {C.get("last_exit", "")[:16]}'),
        _card(f'{money(C.get("open_at_risk", 0), True)}', "Still marked, not banked", "#e3b341", "marked book − banked = open P&L at risk"),
        _card(f'{C.get("win", 0)}%', "Win rate (completed)", UP),
        _card(f'{_slug_disp(C.get("slug"))}', "Slugging (completed)", "#39c5cf", f'+${C.get("avg_win", 0):,} / -${abs(C.get("avg_loss", 0)):,}'),
        _card(f'{money(C.get("exp", 0), True)}', "Expectancy / completed trade", UP if C.get("exp", 0) >= 0 else DN),
        _card(f'{money(-C.get("maxdd", 0))}', "Max give-back of banked P&L", DN if C.get("maxdd") else "#8b98a8", f'{C.get("worst_streak", 0)} losers in a row (worst run)'),
        _card(f'{money(C.get("big_win", 0), True)} / {money(C.get("big_loss", 0), True)}', "Largest completed win / loss"),
    ]) if C else ""
    _cmo = "".join(f'<tr><td class="pos">{r["m"]}</td><td class="num">{r["n"]}</td><td class="num">{r["win"]}%</td>'
                   f'<td class="num {cls(r["total"])}"><b>{money(r["total"], True)}</b></td></tr>' for r in C.get("by_month", []))
    completed_block = f"""
  <div class="sec" style="margin-top:8px"><h2>2b · Completed P&amp;L only — the banked curve</h2><div class="d">Only trades that have <b>exited in full</b> (the Completed tab) — no marks, no open positions, nothing that can still move. Each step is one closed trade in exit order; the gap between this line and the equity curve above is P&amp;L the book is still carrying at risk. This is the number that can't be taken away.</div></div>
  {_pc}
  <div class="sec"><div class="panel">{curve_svg(C.get('x', []), C.get('y', []))}</div></div>
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Banked vs. marked</h2><div class="d">Both curves on the same day grid. Teal = what's been kept (completed exits only); thin line = the mark-to-market book. The <b>amber band is open P&amp;L still at risk</b> — widest gap so far {money(C.get('ov_gap_max', 0), True)}. A book whose marked line runs far above its banked line is sitting on paper, not money.</div></div>
  <div class="sec"><div class="panel">{_overlay_svg(C.get('ov_x', []), C.get('ov_marked', []), C.get('ov_banked', []))}</div></div>
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Give-back of banked P&amp;L</h2><div class="d">Underwater curve of the banked line — how far realized P&amp;L has fallen from its own high-water mark after strings of losing exits. Banked money only goes backwards when a loss is realized.</div></div>
  <div class="sec"><div class="panel">{curve_svg(C.get('x', []), C.get('uw', []))}</div></div>
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Completed trades in sequence</h2><div class="d">One bar per closed trade, left to right in exit order — hover a bar for the name, exit time and realized. The eye test for Grant's pair: are the green bars taller than the red ones, and how long do red runs last?</div></div>
  <div class="sec"><div class="panel">{_seq_svg(C.get('seq', []))}</div></div>
  {_tbl(["Month (by exit)", "Completed", "Win", "Banked P&amp;L"], _cmo)}
""" if C else ""
    _p1 = _cards([
        _card(f'{money(P["cum_pnl"], True)}', "Cumulative P&L", UP if P["cum_pnl"] >= 0 else DN, f'{P["cum_ret"]}% of ${riskm["nav"]/1e6:.2f}M · {P["days"]}d'),
        _card(f'{P["sharpe"]}', "Sharpe (ann.)", "#39c5cf", f'±{P["sharpe_se"]} SE · {P["sharpe_d"]}/day'),
        _card(f'{P["sortino"]}', "Sortino", "#39c5cf"),
        _card(f'{money(P["avg_day"], True)}', "Avg day", sub=f'vol ${P["daily_vol"]:,}'),
        _card(f'{P["up_days"]}%', "Up-days (daily win)"),
        _card(f'{P["slug_d"]}', "Slugging (daily)", "#39c5cf", f'+${P["avg_up"]:,} / -${abs(P["avg_dn"]):,}'),
        _card(f'{money(P["best"], True)} / {money(P["worst"], True)}', "Best / worst day"),
    ])
    _p2 = _cards([
        _card(f'-{DDp["max_pct"]}%', "Max drawdown", DN, f'{money(-DDp["max"])} &middot; {DDp.get("peak_t", "")[5:]} &rarr; {DDp.get("trough_t", "")[5:]}' + (f'<br><span style="color:#8b98a8">peaks must hold {DDp.get("sustain_min", 30)} min, so mismark spikes are excluded &middot; raw marks {money(-DDp["raw_max"])} &middot; daily closes {money(-DDp["close_max"])}</span>' if DDp.get("raw_max") is not None else "")),
        _card(f'-{DDp["cur_pct"]}%', "Current drawdown", DN if DDp["cur"] else "#8b98a8", money(-DDp["cur"])),
        _card(f'{DDp["calmar"]}', "Calmar (ret / maxDD)", "#39c5cf"),
    ])
    _sl = "".join(f'<tr><td class="pos">{r["cls"]}</td><td class="num">{r["n"]}</td><td class="num">{r["win"]}%</td>'
                  f'<td class="num">{_slug_disp(r.get("slug", 0))}</td>'
                  f'<td class="num {cls(r["avg"])}">{money(r["avg"], True)}</td><td class="num {cls(r["total"])}">{money(r["total"], True)}</td></tr>'
                  for r in T["by_sleeve"])
    _p3 = _cards([
        _card(f'{T["n"]}', "Exit fills", sub="every closing order, partial trims included"),
        _card(f'{T["win"]}%', "Win rate per fill", UP, "the completed-trade rate is in 2b"),
        _card(f'{T["slug"]}', "Slugging (per-trade)", "#39c5cf", f'+${T["avg_win"]:,} / -${abs(T["avg_loss"]):,}'),
        _card(f'{money(T["exp"], True)}', "Expectancy / trade", UP if T["exp"] >= 0 else DN),
        _card(f'{T["skew"]} / {T["kurt"]}', "Skew / excess kurt"),
        _card(f'{money(T["big_win"], True)} / {money(T["big_loss"], True)}', "Largest win / loss"),
    ])
    _cl_rows = "".join(f'<div style="display:flex;justify-content:space-between;font-size:12px;padding:2px 0"><span style="color:#c9d4e0">{k}</span>'
                       f'<span class="num" style="font-variant-numeric:tabular-nums">${v:,}</span></div>' for k, v in X["by_class"].items())
    _alpha_col = UP if X["corr"] < 0.4 else "#e3b341"
    _strat = "".join(f'<tr><td class="pos">{r["s"]}</td><td class="num">{r["n"]}</td><td class="num">{r["win"]}%</td>'
                     f'<td class="num">{_slug_disp(r.get("slug", 0))}</td>'
                     f'<td class="num {cls(r["exp"])}">{money(r["exp"], True)}</td><td class="num {cls(r["total"])}">{money(r["total"], True)}</td></tr>'
                     for r in T["strat"])
    _scen = "".join(f'<tr><td class="pos">{s["name"]}</td><td class="num {cls(s["pnl"])}">{money(s["pnl"], True)}</td>'
                    f'<td class="num {cls(s["pnl"])}">{s["pnl"]/riskm["nav"]*100:+.2f}%</td></tr>' for s in X["scenarios"])
    _p4 = _cards([
        _card(f'{X["gross_pct"]}%', "Gross exposure", sub=f'${X["gross"]:,} · margin-blended'),
        _card(f'{X["net_pct"]}%', "Net exposure", "#39c5cf", f'${X["net"]:,}'),
        _card(f'-{X["var95_pct"]}%', "95% VaR (param)", "#e3b341", f'hist -{X["hvar95_pct"]}%'),
        _card(f'-{X["var99_pct"]}%', "99% VaR (param)", "#e3b341", f'hist -{X["hvar99_pct"]}%'),
        _card(f'{X["conc_pct"]}%', "Largest position", sub=X["conc_name"][:24]),
        _card(f'{X["corr"]}', "P&L corr to SPY", _alpha_col, "alpha, not beta" if X["corr"] < 0.4 else "market-linked"),
    ])
    # ---- 4b · margin under IBKR PORTFOLIO MARGIN (Brad 2026-10-05: the AQI account will meet the PM criteria) ----
    margin_block = ""
    if pmm:
        PT = pmm["tot"]; _today = datetime.now().strftime("%Y-%m-%d")
        _stale = pmm["asof"][:10] != _today or (pmm.get("whatif_asof") or "")[:10] != _today
        _adv_m = PT["fut_maint"] + max(PT["sec_tims"], PT["conc_adverse"])
        def _m(v): return f"${v:,}" if v is not None else '<span class="dim">&mdash;</span>'
        _rows = "".join(
            f'<tr><td class="pos">{_hesc(r["name"][:46])}</td><td class="l dim" style="white-space:normal">{_hesc(r["basis"])}</td>'
            f'<td class="num"><b>{_m(r["pm_maint"])}</b></td><td class="num">{_m(r["pm_init"])}</td>'
            f'<td class="num">{((r["pm_maint"] or 0) / pmm["nav"] * 100):.1f}%</td><td class="num dim">{_m(r["regt_maint"])}</td></tr>'
            for r in pmm["rows"])
        _cls = "".join(f'<tr><td class="pos">{c["und"]}</td><td class="l dim">{c["group"]}</td><td class="num">{c["range"]}</td>'
                       f'<td class="num dn">{_m(-c["worst"]) if c["worst"] < 0 else "$0"}</td><td class="l dim" style="white-space:normal">{_hesc(c["note"])}</td></tr>'
                       for c in pmm["classes"])
        _grp = "".join(f'<tr><td class="pos">{g}</td><td class="l dim">{", ".join(v["classes"])}</td><td class="num">${v["no_offset"]:,}</td><td class="num"><b>${v["req"]:,}</b></td></tr>'
                       for g, v in pmm["groups"].items())
        _mc = _cards([
            _card(f'{PT["maint_pct"]}%', "Capital used (PM maintenance)", "#e3b341", f'${PT["maint"]:,} of ${pmm["nav"]/1e6:.2f}M'),
            _card(f'{PT["init_pct"]}%', "Initial margin", sub=f'${PT["init"]:,} &middot; 110% of maint. on securities'),
            _card(f'{PT["cushion_pct"]}%', "Excess liquidity", UP if PT["cushion_pct"] >= 30 else DN, f'${PT["excess_liq"]:,} = NAV &minus; maintenance'),
            _card(f'${PT["avail_funds"]:,}', "Available funds", "#39c5cf", "NAV &minus; initial: room for new trades"),
            _card(f'${PT["sec_maint"]:,} / ${PT["fut_maint"]:,}', "Securities (TIMS) / futures (SPAN)", sub=f'concentration test ${PT["conc"]:,} &middot; {"BINDS" if PT["conc_binds"] else "does not bind"}'),
            _card(f'{round(_adv_m / pmm["nav"] * 100, 1)}%', "If concentration = each adverse", "#e3b341", f'${_adv_m:,} &middot; {" + ".join(PT["conc_top"])} each moved 30% against us'),
            _card(f'{round(PT["regt_sum"] / pmm["nav"] * 100, 1)}%', "Same book under Reg T", sub=f'${PT["regt_sum"]:,} &middot; IBKR what-if, standalone'),
        ])
        margin_block = f"""
  <div class="sec" style="margin-top:8px"><h2>4b &middot; Margin &mdash; Portfolio Margin (the AQI account)</h2><div class="d">The AQI account is being opened as an
  IBKR <b>Portfolio Margin</b> account, so capital used is measured on PM rules. <b>Securities</b> (stocks, ETFs, equity options) are margined the way IBKR
  publishes it: every underlying is stressed over 10 points of its range (<b>&plusmn;15%</b> single stocks, sector and other ETFs; <b>+6% / &minus;8%</b> high-cap
  broad-index ETFs; options repriced with IBKR's vol shocks), the worst loss is the requirement, classes in the broad-index group offset at <b>90%</b>, and IBKR's
  house test (2 riskiest underlyings &plusmn;30%, the rest &plusmn;5%) applies if larger. Initial = 110% of maintenance. <b>Futures are not PM products</b>: they carry
  exchange SPAN / IBKR house margin, taken from IBKR's own what-if numbers. Computed on desk marks as of <b>{pmm["asof"]}</b> (futures what-if {pmm.get("whatif_asof") or "n/a"}){' <b style="color:#f85149">&middot; STALE</b>' if _stale else ''}.
  <b>To confirm when the PM account is live</b> (IBKR's what-if will then give the exact PM figure per trade): which ETFs OCC treats as high-cap broad-based
  (RSP, IWD here) and the concentration test's direction.</div></div>
  {_mc}
  {_tbl(["Trade", "Margin basis", "PM maintenance", "PM initial", "% NAV", "Reg T today"], _rows)}
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Stress by underlying (TIMS class)</h2><div class="d">Worst loss for each underlying across its stress range &mdash; positions from different trades in the same name net here (both SPY legs are one class).</div></div>
  {_tbl(["Underlying", "Product group", "Stress range", "Worst loss", "Note"], _cls)}
  {_tbl(["Product group", "Classes", "Without offsets", "With 90% offset"], _grp)}
"""
    risk_body = f"""
  <div class="hero"><div>
    <div class="hl">Trading Risk Model</div>
    <div class="hv">Are we paid for the risk we take?</div>
  </div>
    {f'<div class="hstat"><span class="v">{pmm["tot"]["maint_pct"]}%</span><span class="s">capital used (PM)</span></div>' if pmm else ''}
    <div class="hstat"><span class="v">{P['sharpe']}</span><span class="s">Sharpe</span></div>
    <div class="hstat"><span class="v" style="font-size:14px">as of {riskm['asof']}</span><span class="s">carved from Grant, <i>Trading Risk</i></span></div>
  </div>
  {margin_block}
  <div class="sec" style="margin-top:8px"><h2>4 · Exposure &amp; risk budget</h2><div class="d">Forward risk on a <b>margin-blended</b> basis (cash for equities/options, <b>margin for futures</b> — a copper lot is ~$5.5k of margin, not $167k of cash). Risk budget = 0.75%/trade (${X['cap']:,}) per the TEF mandate; {X['n_open']} positions open.</div></div>
  {_p4}
  <div class="sec"><div class="panel"><div style="font-size:12px;color:#8b98a8;margin-bottom:6px;font-weight:700">Exposure by sleeve (margin-blended) &middot; long {X.get("long_pct", 0)}% / short {X.get("short_pct", 0)}% of NAV</div>{_cl_rows}</div></div>
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Theme concentration</h2><div class="d">One bet wearing several tickers. Any theme over 20% of NAV is flagged on the Desk.</div></div>
  {_tbl(["Theme", "Gross % NAV", "Net % NAV", "Names"], "".join(f'<tr><td class="pos">{t["theme"]}</td><td class="num" style="color:{"#e3b341" if t["gross_pct"] >= 20 and t["theme"] != "Other" else "#c9d3df"}"><b>{t["gross_pct"]}%</b></td><td class="num">{t["net_pct"]:+}%</td><td class="l dim" style="white-space:normal">{", ".join(t["names"])}</td></tr>' for t in X.get("themes", [])))}
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Scenario &amp; stress grid</h2><div class="d">Estimated 1-day book impact under shocks — equity via SPY beta, commodities on futures notional, rates on bond duration, plus the historical worst-case.</div></div>
  {_tbl(["Scenario", "P&amp;L impact", "% of NAV"], _scen)}
  <div class="sec" style="margin-top:8px"><h2>1 · Performance &amp; risk-adjusted returns</h2><div class="d">Return earned per unit of risk — the core Grant question. Sharpe/Sortino annualized off {P['days']} trading days; both are elevated by the smooth model curve &amp; short sample.</div></div>
  {_p1}
  <div class="sec"><div class="panel">{curve_svg(riskm['eq_x'], riskm['eq_y'])}</div></div>
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Rolling 10-day Sharpe (annualized)</h2><div class="d">Consistency of the edge over time, not one flattering number — the headline Sharpe {P['sharpe']} carries a <b>±{P['sharpe_se']} standard-error band</b> ({P['sharpe_d']}/day) on this {P['days']}-day sample.</div></div>
  <div class="sec"><div class="panel">{_roll_svg(P['roll_x'], P['roll_y'])}</div></div>
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">P&amp;L by trading day of the month</h2><div class="d">Calendar-position edge — each bar is the Nth trading day of the month (1–21), stacked by month so the pattern compounds as more data lands. Grant's time-based P&amp;L view: do particular days of the cycle consistently pay?</div></div>
  <div class="sec"><div class="panel">{_stack_svg(riskm['dom']['days'], riskm['dom']['months'], riskm['dom']['stacks'])}</div></div>
  <div class="sec" style="margin-top:8px"><h2>2 · Drawdown discipline</h2><div class="d">Peak-to-trough pain — the risk that actually ends books. Underwater curve = distance below the running high-water mark.</div></div>
  {_p2}
  <div class="sec"><div class="panel">{curve_svg(riskm['uw_x'], riskm['uw_y'])}</div></div>
  {completed_block}
  <div class="sec" style="margin-top:8px"><h2>3 · P&amp;L distribution &amp; trade stats</h2><div class="d">The shape of the edge, counted <b>per exit fill</b> (a trade trimmed four times is four fills) &mdash; win rate, slugging, expectancy and the histogram of {T['n']} fills. Per completed trade, see 2b. Grant reads win rate and slugging as a <b>pair</b>: neither alone tells the story.</div></div>
  {_p3}
  <div class="sec"><div class="panel">{_hist_svg(T['hist'])}</div></div>
  <div class="tw"><table><thead><tr><th>Sleeve</th><th>Trades</th><th>Win</th><th>Slug</th><th>Avg</th><th>Total</th></tr></thead><tbody>{_sl}</tbody></table></div>
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">P&amp;L attribution by strategy</h2><div class="d">Which sleeves actually earn the edge — realized P&amp;L, hit rate and expectancy per strategy.</div></div>
  {_tbl(["Strategy", "Fills", "Win", "Slug", "Expectancy", "Total P&amp;L"], _strat)}
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Research feed attribution &mdash; which feeds actually pay</h2><div class="d">Every trade carries the feed that produced it. Banked = completed trades only; open = still marked. This is the loop from Radar to results: weight the Radar toward the feeds that bank.</div></div>
  {CK.feed_table(riskm, _open_by_feed)}
  <div class="sec" style="margin-top:6px"><h2 style="font-size:14px">Win rate &times; slugging &mdash; Grant's diagnostic grid</h2><div class="d">Each strategy plotted by daily hit rate (x) against slugging ratio (y = avg win / avg loss). We <b>engineer opposite corners on purpose</b>: credit spreads live bottom-right (many small wins, slug&lt;1), directional/ratio sleeves top-left (few big wins, slug&gt;1). A sleeve drifting out of its box &mdash; especially slugging falling &mdash; is Grant's early warning that winners are being cut short or losers run. Dot size = trade count, color = realized P&amp;L.</div></div>
  <div class="sec"><div class="panel">{_quad_svg(T["strat"], "s")}</div></div>
"""
else:
    risk_body = '<div class="empty">Risk model not built yet — run <b>risk_model.py</b>.</div>'

(OUT / "risk.html").write_text(chrome("risk", risk_body), encoding="utf-8")
(OUT / "index.html").write_text(chrome("desk", desk_body + _integrity_panel()), encoding="utf-8")
(OUT / "radar.html").write_text(chrome("radar", radar_body), encoding="utf-8")
(OUT / "deployments.html").write_text(chrome("deploy", deploy_body), encoding="utf-8")
(OUT / "exits.html").write_text(chrome("exits", exits_body), encoding="utf-8")
(OUT / "pnl.html").write_text(chrome("pnl", pnl_body), encoding="utf-8")
(OUT / "completed.html").write_text(chrome("completed", completed_body), encoding="utf-8")
(OUT / "historic.html").write_text(chrome("historic", historic_body), encoding="utf-8")
try:                                                                   # AUTO ZONE (Brad 2026-09-25): model books, own ledger
    import zone_view
    (OUT / "zone.html").write_text(chrome("zone", zone_view.body()), encoding="utf-8")
except Exception as _ze:
    print(f"zone tab skipped: {_ze}")
try:                                                                   # MACRO dials (Brad 2026-09-29): FX vs the dollar, US rates, global curves
    import macro_view
    (OUT / "macro.html").write_text(chrome("macro", macro_view.body()), encoding="utf-8")
except Exception as _me:
    print(f"macro tab skipped: {_me}")
print(f"Saved: Desk + Deployments + Exits + P&L(today ${open_total:,}) + Completed(Aug ${_aug_real:,} · {len(closed_live)}) + Historic(Jul ${st['total']:,})  ·  {n_open} open + {len(closed_live)} closed · {len(live_curve)} curve pts")
