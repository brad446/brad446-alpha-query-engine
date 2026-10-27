"""
Reversal Band — regime-tested forward returns after a bearish reversal day
==========================================================================
Brad (Sep 14 2026): energy stocks/ETFs opened on their highs and closed on their
lows — a bearish reversal day at the highs. Test the forward returns of that
pattern across a curated subset, but measure each group inside its OWN regime
(not all-time), because the tape that matters is regime-specific:

  Energy (stocks + ETFs)      since  Mar 1 2026
  Semi / memory (gap ETFs)    since  Q3 2025  (Jul 1 2025)
  Index (QQQ & index ETFs)    since  Oct 30 2023

Trigger (either fires; tagged):
  - open-high / close-low candle: open in the top 25% of the day's range AND
    close in the bottom 25%, a down day (opened near the high, closed near the low)
  - bearish outside reversal: today's high > prior high AND close < prior close

Forward returns: close-to-close, sessions 1..30, pooled within each group's regime.
Per-group medians + p25/p75, per-name breakdown, and today's live triggers.
Output: web/data/reversal_band.json  (rendered as the Reversal Band study).
"""
import os, sys, json
from pathlib import Path
from datetime import datetime
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
WEB = Path(__file__).parent / "web"; (WEB / "data").mkdir(parents=True, exist_ok=True)

FWD = 30                                   # forward sessions
HORIZONS = list(range(1, FWD + 1))         # 1..30 close-to-close
TOPBAND, BOTBAND = 0.75, 0.25              # open in top 25% of range, close in bottom 25%
TODAY_ET = pd.Timestamp.now(tz="America/New_York").date()

REG_ENERGY = "2026-03-01"
REG_SEMI   = "2025-07-01"     # Q3 2025
REG_INDEX  = "2023-10-30"

# group -> (label, regime_start, [tickers])
GROUPS = {
    "energy_stock": ("Energy stocks", REG_ENERGY,
                     ["VLO", "MPC", "PSX", "XOM", "CVX", "COP", "EOG", "DVN", "OXY", "FANG", "DINO", "PBF", "DK"]),
    "energy_etf":   ("Energy ETFs", REG_ENERGY, ["XOP", "XLE", "OIH", "CRAK", "VDE"]),
    "semi_etf":     ("Semi / memory ETFs", REG_SEMI, ["SMH", "SOXX", "XSD", "SOXQ"]),
    "index":        ("Index (QQQ & index ETFs)", REG_INDEX, ["QQQ", "SPY", "IWM", "DIA"]),
}
REG_LBL = {REG_ENERGY: "Mar 1, 2026", REG_SEMI: "Q3 2025", REG_INDEX: "Oct 30, 2023"}

ALL = sorted({t for _, _, ts in GROUPS.values() for t in ts})

import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
print(f"Fetching daily OHLC for {len(ALL)} names...")
RAW = yf.download(ALL, period="4y", interval="1d", progress=False, auto_adjust=False, group_by="ticker")
H60 = yf.download(ALL, period="5d", interval="60m", progress=False, auto_adjust=False, group_by="ticker")

def today_bar(tk):
    """build today's OHLC from intraday 60-min bars (RTH) so today's reversal
    registers even before yfinance publishes the daily EOD bar."""
    try:
        d = H60[tk][["Open", "High", "Low", "Close"]].dropna()
        idx = d.index
        idx = idx.tz_convert("America/New_York") if idx.tz is not None else idx.tz_localize("UTC").tz_convert("America/New_York")
        d.index = idx
        day = d.between_time("09:30", "16:00")
        day = day[day.index.map(lambda t: t.date() == TODAY_ET)]
        if day.empty:
            return None
        return dict(o=float(day["Open"].iloc[0]), h=float(day["High"].max()),
                    l=float(day["Low"].min()), c=float(day["Close"].iloc[-1]))
    except Exception:
        return None

def ohlc(tk):
    try:
        d = RAW[tk][["Open", "High", "Low", "Close"]].dropna()
        d.columns = ["o", "h", "l", "c"]
        return d
    except Exception:
        return None

HI_LOOK = 20                                   # "at the highs" = a new 20-day high intraday
def _is_reversal(o, h, l, c, hh, ph, pc):
    """bearish reversal AT THE HIGHS: made a new 20-day high, then closed weak."""
    rng = h - l
    if rng <= 0 or not np.isfinite(rng):
        return None
    at_high = h >= hh - 1e-9                    # today's high is a 20-day high
    if not at_high:
        return None
    op_top = o >= l + 0.60 * rng                # opened in the top 40% of the range
    cl_bot = c <= l + 0.40 * rng                # closed in the bottom 40% of the range
    candle = op_top and cl_bot and c < pc       # open-high / close-low, down on the day
    outside = (h > ph) and (c < pc)             # bearish outside reversal
    if candle or outside:
        return "both" if (candle and outside) else ("candle" if candle else "outside")
    return None

def detect(d):
    """return list of (iloc_index, kind) bearish reversal-at-the-highs events."""
    o, h, l, c = d["o"].values, d["h"].values, d["l"].values, d["c"].values
    hh = pd.Series(h).rolling(HI_LOOK).max().values
    ev = []
    for i in range(HI_LOOK, len(c)):
        k = _is_reversal(o[i], h[i], l[i], c[i], hh[i], h[i - 1], c[i - 1])
        if k:
            ev.append((i, k))
    return ev

def fwd_path(c, i):
    base = c[i]
    if not (base > 0):
        return None
    row = []
    for k in HORIZONS:
        row.append(round((c[i + k] / base - 1.0) * 100, 2) if (i + k < len(c) and np.isfinite(c[i + k])) else None)
    return row if row[-1] is not None else None

def build_group(key):
    label, regime, tks = GROUPS[key]
    reg_ts = pd.Timestamp(regime)
    paths, names_map, today = [], {}, []
    latest = None
    for tk in tks:
        d = ohlc(tk)
        if d is None or len(d) < 40:
            continue
        c = d["c"].values
        evs = detect(d)
        ld = d.index[-1].date(); latest = max(latest, ld) if latest else ld
        # today's live trigger — use the intraday-built bar so it fires despite the daily EOD lag
        tb = today_bar(tk)
        if tb and ld < TODAY_ET:                                   # daily EOD not in yet; test today's intraday bar
            hh20 = max(float(np.nanmax(d["h"].values[-(HI_LOOK - 1):])), tb["h"])
            k = _is_reversal(tb["o"], tb["h"], tb["l"], tb["c"], hh20, d["h"].values[-1], c[-1])
            if k:
                today.append({"name": tk, "tk": tk, "kind": k, "dayret": round((tb["c"] / c[-1] - 1) * 100, 2)})
        elif ld == TODAY_ET and evs and evs[-1][0] == len(c) - 1:  # daily bar already has today
            today.append({"name": tk, "tk": tk, "kind": evs[-1][1], "dayret": round((c[-1] / c[-2] - 1) * 100, 2)})
        name_paths = []
        for i, kind in evs:
            if d.index[i] < reg_ts:                    # REGIME beacon: only events since the regime start
                continue
            p = fwd_path(c, i)                          # None if the full 30-session forward window isn't in yet
            if p is None:
                continue
            paths.append((str(d.index[i].date()), tk, kind, p))
            name_paths.append(p)
            names_map.setdefault(tk, []).append((str(d.index[i].date()), kind, p))
    # pool group path
    def pool(plist):
        if not plist:
            return {"n": 0, "med": [], "p25": [], "p75": []}
        med, p25, p75 = [], [], []
        for j in range(FWD):
            col = [p[j] for p in plist if j < len(p) and p[j] is not None]
            if not col:
                med.append(None); p25.append(None); p75.append(None); continue
            med.append(round(float(np.median(col)), 2))
            p25.append(round(float(np.percentile(col, 25)), 2))
            p75.append(round(float(np.percentile(col, 75)), 2))
        return {"n": len(plist), "med": med, "p25": p25, "p75": p75}
    allp = [p for _, _, _, p in paths]
    A = pool(allp)
    ends = [p[-1] for p in allp if p and p[-1] is not None]
    win_up = round(sum(1 for x in ends if x > 0) / len(ends) * 100) if ends else None   # bounce/shakeout
    med_end = round(float(np.median(ends)), 2) if ends else None
    # per-name
    names = []
    for tk, evs in names_map.items():
        eps = [p for _, _, p in evs if p and p[-1] is not None]
        ep = [p[-1] for p in eps]
        names.append({
            "name": tk, "tk": tk, "n": len(eps),
            "win_up": (round(sum(1 for x in ep if x > 0) / len(ep) * 100) if ep else None),
            "cont_dn": (round(sum(1 for x in ep if x < 0) / len(ep) * 100) if ep else None),
            "med": (round(float(np.median(ep)), 2) if ep else None),
            "p25": (round(float(np.percentile(ep, 25)), 2) if ep else None),
            "p75": (round(float(np.percentile(ep, 75)), 2) if ep else None),
            "path": pool(eps)["med"], "lo": pool(eps)["p25"], "hi": pool(eps)["p75"],
            "last": next((x["dayret"] for x in today if x["tk"] == tk), None),
            "last_kind": next((x["kind"] for x in today if x["tk"] == tk), None),
        })
    names.sort(key=lambda x: (x["med"] if x["med"] is not None else 999))   # most-bearish forward first
    return {"key": key, "label": label, "regime": regime, "regime_lbl": REG_LBL.get(regime, regime),
            "wkp": HORIZONS, "h": FWD, "n_events": len(allp), "n_names": len(names_map), "n_universe": len(tks),
            "win_up": win_up, "med_end": med_end, "abs": A, "names": names, "today": today,
            "asof": str(latest) if latest else ""}

groups = {k: build_group(k) for k in GROUPS}
for k, g in groups.items():
    print(f"  {k:14s} n={g['n_events']:3d} ({g['n_names']}/{g['n_universe']}) since {g['regime_lbl']:<12} "
          f"win_up={g['win_up']}% med30={g['med_end']}% today={len(g['today'])}")

asof = max((g["asof"] for g in groups.values() if g["asof"]), default="")
n_today = sum(len(g["today"]) for g in groups.values())
out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "asof": asof, "fwd": FWD, "groups": groups}
(WEB / "data" / "reversal_band.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
print(f"Saved: {WEB/'data'/'reversal_band.json'}  ({(WEB/'data'/'reversal_band.json').stat().st_size:,} bytes)  asof {asof}")

# ══════════════ research page ══════════════
try:
    from export_dashboard import (_build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp)
except Exception:
    _build_research_nav_html = _aq_chrome_header = _aq_chrome_footer = lambda *a, **k: ""
    _fmt_stamp = lambda: asof

GDATA = json.dumps(groups, separators=(",", ":"))
today_all = [(k, t) for k in GROUPS for t in groups[k]["today"]]

CSS = """
<style>
:root{--acc:#A6432E;--acc2:#B4711E;--ink:#211A16;--mut:#6E635C;--line:#E7DFD8;--card:#fff;--bg:#F3EEE9;
 --up:#1B7A43;--dn:#B22222}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1240px;margin:0 auto;padding:18px 20px 60px}
.intro{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:14px 0 14px;border-top:3px solid var(--acc)}
.intro h1{font-size:19px;margin:0 0 5px}
.intro p{font-size:12.5px;line-height:1.6;color:#3B322C;margin:6px 0 0;max-width:1010px}
.today{background:#FBF2EC;border:1px solid #E8C9B4;border-radius:10px;padding:10px 14px;margin:0 0 16px;font-size:12.5px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.today b{color:var(--acc)}
.tchip{font-size:11.5px;font-weight:700;background:#fff;border:1px solid #E4C4AE;border-radius:16px;padding:3px 10px;cursor:pointer;transition:border-color .1s,box-shadow .1s}
.tchip:hover{border-color:var(--acc);box-shadow:0 1px 5px rgba(166,67,46,.18)}
.tclk{font-size:9px;color:var(--acc);font-weight:700;opacity:.6}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:1000px){.cols{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:0 0 16px;border-left:3px solid var(--acc)}
.chd{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap;margin:0 0 3px}
.chd h3{font-size:15.5px;margin:0}
.pill{font-size:10px;font-weight:700;border-radius:20px;padding:2px 8px;background:#F2E7E1;color:var(--acc)}
.sub{font-size:11px;color:var(--mut);margin:0 0 9px}
.stats{display:flex;flex-wrap:wrap;gap:16px;margin:0 0 10px}
.st .k{font-size:9.5px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--mut)}
.st .v{font-size:17px;font-weight:800;margin-top:1px}
.chart{width:100%;height:220px}
.nmhd{font-size:10px;font-weight:800;letter-spacing:.05em;text-transform:uppercase;color:var(--mut);margin:12px 0 5px}
table.nmt{width:100%;border-collapse:collapse;font-size:11px}
table.nmt th{color:var(--mut);font-size:9px;font-weight:700;text-transform:uppercase;text-align:right;padding:3px 6px;border-bottom:1px solid var(--line);white-space:nowrap}
table.nmt th.l{text-align:left}
table.nmt td{text-align:right;padding:3px 6px;border-bottom:1px solid #F2ECE7;white-space:nowrap}
table.nmt td.l{text-align:left;font-weight:600}
table.nmt tr.live td{background:#FBF2EC}
.pos{color:var(--up);font-weight:700}.neg{color:var(--dn);font-weight:700}
.livebadge{font-size:8.5px;font-weight:800;color:#fff;background:var(--acc);border-radius:9px;padding:1px 6px;margin-left:4px}
.clk{font-size:9.5px;color:var(--acc);font-weight:600;opacity:0}
table.nmt tr:hover .clk{opacity:1}
.note{font-size:11px;color:var(--mut);margin:14px 2px 0;line-height:1.55}
.empty{font-size:12px;color:var(--mut);font-style:italic;padding:16px 4px}
.rov{display:none;position:fixed;inset:0;background:rgba(33,26,22,.55);z-index:200;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.rbox{background:#fff;border-radius:14px;max-width:660px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.3);overflow:hidden;border-top:3px solid var(--acc)}
.rhd{padding:14px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.rhd .eyebrow{font-size:10px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.rhd h3{margin:1px 0 0;font-size:20px}.rhd .x{margin-left:auto;cursor:pointer;font-size:22px;color:var(--mut);border:none;background:none}
.rbody{padding:14px 20px 20px}.rchart{width:100%;height:250px;margin-bottom:6px}
.brf h4{margin:13px 0 5px;font-size:10.5px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.brf p{font-size:13px;line-height:1.55;margin:0;color:#28221E}
.brf .cav{font-size:11.5px;color:var(--mut);margin-top:11px;border-top:1px solid var(--line);padding-top:8px}
</style>
"""

JS = r"""
<script>
const G=__GDATA__;
const ACC='#A6432E';
function fnum(v,d){return v==null?'-':(v>=0?'+':'')+v.toFixed(d==null?1:d);}
function drawPath(id,g_or_name,band){
  const P=g_or_name.abs?g_or_name.abs:{med:g_or_name.path,p25:g_or_name.lo,p75:g_or_name.hi};
  if(!P||!P.med||!P.med.length){document.getElementById(id).innerHTML='<div class="empty">No path.</div>';return;}
  const K=P.med.length,x=Array.from({length:K},(_,i)=>i+1),data=[];
  if(band&&P.p75&&P.p25){data.push({x:x.concat(x.slice().reverse()),y:P.p75.concat(P.p25.slice().reverse()),fill:'toself',fillcolor:'rgba(166,67,46,0.10)',line:{width:0},hoverinfo:'skip',showlegend:false});}
  data.push({x:x,y:P.med,mode:'lines',line:{width:2.6,color:ACC},hovertemplate:'session %{x}: %{y:+.1f}%<extra></extra>',showlegend:false});
  Plotly.newPlot(id,data,{margin:{l:40,r:10,t:12,b:26},font:{size:11},
    shapes:[{type:'line',x0:1,x1:K,y0:0,y1:0,line:{color:'#D8C9BF',width:1,dash:'dot'}}],
    xaxis:{title:'sessions forward',gridcolor:'#EFE7E1',zeroline:false,dtick:5},
    yaxis:{ticksuffix:'%',gridcolor:'#EFE7E1',zeroline:false,tickfont:{size:9}},
    paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
}
function nameTable(k,g){
  if(!g.names||!g.names.length)return '<div class="empty">No events in this regime window.</div>';
  let h='<table class="nmt"><tr><th class="l">Name</th><th>n</th><th>Today</th><th>Bounce%</th><th>Cont.dn%</th><th>Med 30d</th></tr>';
  g.names.forEach(r=>{
    const live=r.last!=null;
    h+='<tr'+(live?' class="live"':'')+' onclick="openName(\''+k+'\',\''+r.tk+'\')" style="cursor:pointer"><td class="l">'+r.name+
      (live?' <span class="livebadge">TODAY '+fnum(r.last)+'%</span>':'')+' <span class="clk">chart &rsaquo;</span></td>'+
      '<td>'+r.n+'</td>'+
      '<td class="'+(r.last==null?'':(r.last>=0?'pos':'neg'))+'">'+(r.last==null?'-':fnum(r.last)+'%')+'</td>'+
      '<td class="'+((r.win_up||0)>=50?'pos':'neg')+'">'+(r.win_up==null?'-':r.win_up+'%')+'</td>'+
      '<td>'+(r.cont_dn==null?'-':r.cont_dn+'%')+'</td>'+
      '<td class="'+((r.med||0)>=0?'pos':'neg')+'">'+(r.med==null?'-':fnum(r.med)+'%')+'</td></tr>';
  });
  return h+'</table>';
}
function briefHtml(r,g){
  const shake=(r.win_up!=null&&r.win_up>=55), top=(r.win_up!=null&&r.win_up<=45);
  const live=(r.last!=null)?`<div style="background:#FBF2EC;border:1px solid #E8C9B4;border-radius:8px;padding:8px 12px;margin-bottom:10px;font-size:12px"><b style="color:${ACC}">Today</b> - ${r.name} printed a bearish reversal at the highs (${r.last_kind}), closing ${fnum(r.last)}% on the day. The setup is live now.</div>`:'';
  const readw = shake?'a <b>shakeout</b> (the reversal usually fails and it rebounds)':top?'a <b>real top</b> (the reversal tends to follow through lower)':'a <b>coin flip</b> (no reliable resolution)';
  return `${live}<div class="brf">
    <h4>What fired</h4>
    <p><b>${r.name}</b> made a new 20-day high and reversed to close weak - the open-high / close-low pattern at the highs. Measured only within its regime (<b>since ${g.regime_lbl}</b>), this has happened <b>${r.n}</b> times.</p>
    <h4>The regime read</h4>
    <p>Over the next ${g.h} sessions the forward return ran <b>${fnum(r.med)}%</b> at the median, with <b>${r.win_up}%</b> bouncing (positive) and <b>${r.cont_dn}%</b> continuing lower. Middle-half of outcomes: <b>${fnum(r.p25)}%</b> to <b>${fnum(r.p75)}%</b>. In this regime the pattern reads as ${readw}.</p>
    <div class="cav">Reversal = new 20-day high intraday + open in the top 40% and close in the bottom 40% of the day's range (or a bearish outside reversal), down on the day. Forward returns close-to-close, pooled within the ${g.regime_lbl} regime only. Small samples are regime characterization, not a powered result. Educational, not advice.</div>
  </div>`;
}
let CUR=null;
function openName(k,tk){
  const g=G[k],r=(g.names||[]).find(x=>x.tk===tk);if(!r)return;CUR={k,tk};
  document.getElementById('rT').textContent=r.name+(r.last!=null?' - reversal today':'');
  document.getElementById('rtag').textContent=g.label+' - since '+g.regime_lbl;
  document.getElementById('rbrief').innerHTML=briefHtml(r,g);
  document.getElementById('rov').style.display='flex';drawPath('rchart',r,true);
}
function closeName(e){if(e&&e.target!==document.getElementById('rov')&&e.type==='click')return;document.getElementById('rov').style.display='none';}
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeName();});
function renderGroup(k){const g=G[k];if(!g.n_events){document.getElementById('ch_'+k).innerHTML='<div class="empty">No reversal events in this regime window.</div>';return;}
  drawPath('ch_'+k,g,true);document.getElementById('nm_'+k).innerHTML=nameTable(k,g);}
window.addEventListener('load',()=>{Object.keys(G).forEach(renderGroup);});
</script>
"""

def _card(k):
    g = groups[k]
    wv = g["win_up"]; mv = g["med_end"]
    return f"""
    <div class="card">
      <div class="chd"><h3>{g['label']}</h3><span class="pill">since {g['regime_lbl']}</span></div>
      <div class="sub">{g['n_events']} reversal-at-highs events across {g['n_names']}/{g['n_universe']} names - forward returns over {FWD} sessions{' - ' + str(len(g['today'])) + ' live today' if g['today'] else ''}</div>
      <div class="stats">
        <div class="st"><div class="k">Bounced (30d)</div><div class="v {'pos' if (wv or 0)>=50 else 'neg'}">{wv}%</div></div>
        <div class="st"><div class="k">Median 30-sess</div><div class="v {'pos' if (mv or 0)>=0 else 'neg'}">{'+' if (mv or 0)>=0 else ''}{mv}%</div></div>
        <div class="st"><div class="k">Live today</div><div class="v" style="color:var(--acc)">{len(g['today'])}</div></div>
      </div>
      <div class="chart" id="ch_{k}"></div>
      <div class="nmhd">Per-name - most bearish forward first</div>
      <div id="nm_{k}"></div>
    </div>"""

if today_all:
    chips = " ".join(f'<span class="tchip" onclick="openName(\'{k}\',\'{t["tk"]}\')">{t["name"]} <span class="neg">{t["dayret"]:+.1f}%</span> <span class="tclk">brief &rsaquo;</span></span>' for k, t in today_all)
    today_html = f'<div class="today"><b>Reversal at the highs today - {asof} print</b> {chips}</div>'
else:
    today_html = f'<div class="today"><b>No reversal-at-highs triggers today</b> - fires when a name makes a new 20-day high and closes weak.</div>'

ENERGY_KEYS = ["energy_stock", "energy_etf"]; OTHER_KEYS = ["semi_etf", "index"]
body = f"""
{_aq_chrome_header("Reversal Band - Regime-Tested", f"Bearish reversal at the highs, forward returns inside each group's own regime &middot; {_fmt_stamp()}")}
{_build_research_nav_html("ANALYTICS", "\U0001F53B Reversal Band")}
{CSS}
<div class="wrap">
  <div class="intro">
    <h1>When a name opens on its highs and closes on its lows - what happens next, by regime</h1>
    <p>The setup: a <b>new 20-day high intraday</b> that <b>reverses to close weak</b> (opened in the top of the range, closed in the bottom) - the bearish reversal-at-the-highs that hit energy today. Each group is tested <b>only inside its own regime</b>, not all-time, because the tape that matters is regime-specific: <b>energy since Mar 1 2026</b>, <b>semi/memory since Q3 2025</b>, <b>index since Oct 30 2023</b>. Forward returns are close-to-close over {FWD} sessions. The headline question every card answers: is this reversal a <b>shakeout</b> (rebounds) or a <b>top</b> (follows through lower) in this regime? Click any name for its chart and read.</p>
  </div>
  {today_html}
  <div class="cols">
    <div>{''.join(_card(k) for k in ENERGY_KEYS)}</div>
    <div>{''.join(_card(k) for k in OTHER_KEYS)}</div>
  </div>
  <div class="note"><b>Method.</b> Event = a session whose high is a new 20-day high AND (open in the top 40% and close in the bottom 40% of the range, down on the day) OR a bearish outside reversal (high &gt; prior high, close &lt; prior close). Today's triggers use the intraday-built bar so they register before the daily EOD print lands. Forward returns are pooled within each group's regime window only - small samples are regime characterization, not powered results. Complements the Gap-Open Regime study. Educational, not advice.</div>
</div>
<div class="rov" id="rov" onclick="closeName(event)"><div class="rbox" onclick="event.stopPropagation()">
  <div class="rhd"><div><div class="eyebrow">Alpha Query - Reversal-at-highs forward study</div><h3 id="rT">-</h3><div style="font-size:11.5px;color:var(--mut)" id="rtag"></div></div><button class="x" onclick="closeName()">&times;</button></div>
  <div class="rbody"><div class="rchart" id="rchart"></div><div id="rbrief"></div></div>
</div></div>
{_aq_chrome_footer(f"Reversal Band &middot; {_fmt_stamp()} &middot; {sum(g['n_events'] for g in groups.values())} regime events, {n_today} live today")}
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
{JS.replace("__GDATA__", GDATA)}
"""
html = ("<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Reversal Band - Alpha Query</title></head><body>" + body + "</body></html>")
(WEB / "reversal_band.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'reversal_band.html'}  ({len(html):,} bytes)")
