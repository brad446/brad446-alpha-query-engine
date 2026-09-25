"""
Ensemble 25 — the daily edge-ranked consensus board
====================================================
Every research trade idea the platform assembles (all cand_*.json feeds) run
through one analysis model, ranked to the daily best 25 by EDGE OVER BASE and
CONFLUENCE — the honest metric the raw scanners lack.

Where STORM 50 grades each idea on five rigor dimensions, the Ensemble asks a
different question: of everything we surfaced today, which ideas have a real
statistical edge *over the name's own base rate*, and which ones does more than
one independent scanner agree on? A high headline win-rate that only matches the
name's drift is nothing; two independent feeds flagging a genuine +edge is the
signal the ensemble is built to find.

Model (per idea, direction-adjusted for shorts):
  base   = the name's UNCONDITIONAL forward win-rate at the 21d horizon on its
           own history (candidates carry win% but not this — it's the gap we fill)
  edge   = fav_w - base                                   (points over the drift)
  score  = edge · shrink · confluence · magnitude
             shrink     = n/(n+25)          thin samples pulled toward zero
             confluence = 1 + 0.30·(k-1)    independent feeds agreeing (the ensemble)
             magnitude  = clip(0.85 + 0.6·(fav_m/vol21), 0.7, 1.6)

Output: web/ensemble25.html (+ web/data/ensemble25.json).  Feeds the AQI Radar
"🎼 Ensemble 25" section via build_radar_slate.py.
"""
import os, sys, glob, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _scan_fetch)

INTRADAY = bool(os.environ.get("AQ_INTRADAY"))
WEB = Path(__file__).parent / "web"; (WEB / "data").mkdir(parents=True, exist_ok=True)
HZ = 21
TOP_N = 25
KSHRINK = 25            # sample-size prior (matches the house Kelly prior)
PATHS_D = [1, 3, 5, 10, 15, 21]   # forward day-steps stored for the regime pop-out chart
MAXROWS = 320                     # cap on sampled analog rows per idea (keeps the JSON light)
EQ_BASE, NEU_BASE = 61, 50   # fallbacks when a name's history is too short (see methodology_long_bias)

ACCENT = "#0E7C86"     # ensemble teal — deliberately apart from STORM's purple
GRN, AMB, RED = "#1B7A43", "#B7791F", "#B22222"

SRC_LBL = {"portal": "Trigger Portal", "movers": "Large Movers", "hilo": "High/Low Breaks",
           "touch": "65d Touch", "outrev": "Outside Reversal", "rangeclose": "Range-Close",
           "outrevday": "Outside-Day", "revtrend": "Reversal+Trend", "soybean": "Soybean STORM"}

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
print(f"Pooled {len(cands)} unique ideas across {len(glob.glob(str(WEB/'data'/'cand_*.json')))} feeds")

# ── 2. price series (single or ratio) for base-rate + magnitude ──────────────
def legs(inst):
    return [x.strip() for x in str(inst).replace("+", "/").split("/") if x.strip()]
alllegs = sorted({t for c in cands for t in legs(c.get("inst", ""))} | {"SPY", "QQQ"})   # SPY/QQQ always: the benchmark read for untradeable ratios
print(f"Fetching {len(alllegs)} leg tickers...")
raw = _scan_fetch(alllegs, "ensemble_px", INTRADAY)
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

def base_rate(s, dirsign, win=HZ):
    """The name's UNCONDITIONAL forward win-rate at the horizon, in the trade's
    direction — the honest bar an idea has to beat (the gap candidates lack)."""
    if s is None or len(s) < win + 80:
        return None
    v = s.values
    fwd = v[win:] / v[:-win] - 1.0
    fav = (fwd * dirsign) > 0
    return float(np.mean(fav)) * 100.0

def vol21(s):
    if s is None or len(s) < 64:
        return None
    return float(np.std(np.diff(np.log(s.tail(63).values)))) * 100 * np.sqrt(HZ)

def build_study(s, dirsign):
    """Dated, direction-adjusted forward-return matrix — one row per sampled bar,
    [date, r@1d, r@3d, r@5d, r@10d, r@15d, r@21d]. The pop-out re-slices these by
    regime start date to recompute the median forward path (and flip the call when
    the regime read inverts). Sampled to <=MAXROWS to keep the payload light."""
    if s is None or len(s) < 260:
        return None
    v = s.values; idx = s.index
    usable = len(v) - HZ
    if usable < 80:
        return None
    step = max(1, usable // MAXROWS)
    rows = []
    for i in range(0, usable, step):
        if not (v[i] > 0 and np.isfinite(v[i])):
            continue
        row = [str(idx[i].date())]; ok = False
        for k in PATHS_D:
            j = i + k
            if j < len(v) and np.isfinite(v[j]) and v[i] > 0:
                row.append(round((v[j] / v[i] - 1) * 100 * dirsign, 1))
                if k == HZ:
                    ok = True
            else:
                row.append(None)
        if ok:
            rows.append(row)
    return {"wkp": PATHS_D, "h": HZ, "paths": rows} if len(rows) >= 40 else None

# ── 3. ensemble model per idea ───────────────────────────────────────────────
def is_neutral(cls, inst):
    # drift-free = ratio spreads (dollar-neutral) and outright commodities.
    # equity indices (SPX/RUA/OEX) carry the same ~61% secular drift as stocks/ETFs.
    return ("/" in str(inst)) or (cls in ("Ratio", "Commodity"))

from regime_blend import regime_for, blend, pack   # THEME regime defaults (energy Mar-2026 · memory/semis Aug-2025), Brad 2026-09-18
def base_rate_blend(s, dirsign, start, win=HZ, lam=None):
    """energy names: the unconditional base rate gets the SAME regime blend as the signal, so edge-over-base stays like-for-like."""
    if s is None or len(s) < win + 80:
        return None
    v = s.values; idx = s.index
    ev = [(str(idx[i].date()), (v[i + win] / v[i] - 1.0) * 100.0 * dirsign) for i in range(len(v) - win) if v[i] > 0 and np.isfinite(v[i + win])]
    b = blend(ev, regime=start, lam=lam)      # lam = the SIGNAL's regime weight (like-for-like); None -> no dated signal, base stays all-history
    return b["win"]

def score_row(c):
    inst = c.get("inst"); cls = c.get("cls", ""); trade = c.get("trade", "long")
    dirsign = 1 if trade == "long" else -1
    n = int(c.get("n") or 0); e = c.get("escore") or 0.0
    w21 = c.get("w21"); m21 = c.get("m21")
    fav_w = (w21 if w21 is not None else 50) if trade == "long" else (100 - (w21 if w21 is not None else 50))
    fav_m = (m21 if m21 is not None else 0) * dirsign            # favorable median 21d move %
    k = len(c.get("srcs") or [c.get("source")])

    _bl = None
    _rg = regime_for(inst, cls)
    if _rg:                                                      # themed idea: re-read the signal's own dated analogs through the regime blend
        _ev = [(x.get("d"), x.get("f21") * dirsign) for x in ((c.get("spag") or {}).get("inst") or []) if x.get("f21") is not None]
        if len(_ev) >= 5:
            _b = blend(_ev, regime=_rg["start"]); fav_w, fav_m = _b["win"], _b["med"]
            _bl = pack(_b, _rg)
    s = series(inst)
    base = (base_rate_blend(s, dirsign, _rg["start"], lam=(_bl or {}).get("lam", 0.0)) if _rg else None) or base_rate(s, dirsign)
    base_src = "name"
    if base is None:
        base = NEU_BASE if is_neutral(cls, inst) else EQ_BASE
        base_src = "class"
    v21 = vol21(s)
    magr = (fav_m / v21) if (v21 and v21 > 0) else 0.0

    edge = fav_w - base                                          # points over the base rate
    shrink = n / (n + KSHRINK) if n else 0.0
    conf = 1.0 + 0.30 * (k - 1)
    mag = float(np.clip(0.85 + 0.6 * magr, 0.70, 1.60))
    score = round(edge * shrink * conf * mag, 2)

    return dict(inst=inst, cls=cls, trade=trade, signal=c.get("signal", ""),
                srcs=c.get("srcs") or [c.get("source")], href=c.get("href", ""),
                px=c.get("px"), n=n, k=k,
                fav_w=round(fav_w), base=round(base), base_src=base_src,
                edge=round(edge), fav_m=round(fav_m, 2), e=round(e, 2),
                vol=(round(v21, 1) if v21 else None), magr=round(magr, 2),
                shrink=round(shrink, 2), conf=round(conf, 2), score=score,
                fresh=bool(c.get("fresh")), blend=_bl,
                evd=[x.get("d") for x in ((c.get("spag") or {}).get("inst") or []) if x.get("d")])   # the signal's own trigger dates

scored = [score_row(c) for c in cands]
scored.sort(key=lambda r: -r["score"])
TOP = scored[:TOP_N]
for i, r in enumerate(TOP, 1):
    r["rank"] = i
    dirsign = 1 if r["trade"] == "long" else -1
    r["study"] = build_study(series(r["inst"]), dirsign)   # dated forward paths for the regime pop-out

# ── 3b. benchmark read for ratio ideas (Brad, 2026-09-17): "when the signal triggers, what does SPY / QQQ do?"
#        The Spread Lab's Regime-Lab idea applied here — vol-index ratios (^MOVE/^VIX, ^VIX/^VXN…) can't be
#        traded directly, so we read the INDEX's forward return at the signal's own trigger dates vs its
#        unconditional baseline. Raw (not direction-adjusted): a positive read = the index rose after the signal.
def bench_read(dates, tk):
    if tk not in C.columns or not dates:
        return None
    s = C[tk].dropna(); idx = s.index; v = s.values
    pos = {str(d.date()): i for i, d in enumerate(idx)}
    out = {}
    for h in (5, 10, 21):
        f = []
        for d in dates:
            i = pos.get(str(d)[:10])
            if i is None:
                j = idx.searchsorted(pd.Timestamp(d)); i = j if j < len(idx) else None
            if i is not None and i + h < len(v) and v[i] > 0:
                f.append(v[i + h] / v[i] - 1.0)
        if len(f) >= 5:
            allf = v[h:] / v[:-h] - 1.0
            out[f"w{h}"] = round(100 * float(np.mean(np.array(f) > 0))); out[f"m{h}"] = round(100 * float(np.median(f)), 2)
            out[f"bw{h}"] = round(100 * float(np.mean(allf > 0))); out[f"bm{h}"] = round(100 * float(np.median(allf)), 2)
            out["n"] = len(f)
    return out or None
for r in TOP:
    if "/" in str(r["inst"]) and r.get("evd"):
        r["bench"] = {t: bench_read(r["evd"], t) for t in ("SPY", "QQQ")}
    r.pop("evd", None)
n_bench = sum(1 for r in TOP if r.get("bench"))

(WEB / "data" / "ensemble25.json").write_text(json.dumps(TOP, separators=(",", ":")), encoding="utf-8")
n_pos = sum(1 for r in TOP if r["edge"] > 0)
n_conf = sum(1 for r in TOP if r["k"] > 1)
n_long = sum(1 for r in TOP if r["trade"] == "long")
med_edge = int(np.median([r["edge"] for r in TOP])) if TOP else 0
print(f"Ensemble Top {len(TOP)}: {n_pos} +edge · {n_conf} multi-feed · {n_long}L/{len(TOP)-n_long}S · median edge +{med_edge}pts")

# ── 4. render ────────────────────────────────────────────────────────────────
asof_txt = _fmt_stamp()
ROWS = json.dumps(TOP, separators=(",", ":"))
SRCJSON = json.dumps(SRC_LBL, separators=(",", ":"))

CSS = """
<style>
:root{--acc:#0E7C86;--acc2:#A9834B;--ink:#12233A;--mut:#6B7A8A;--line:#E1E8EA;--grn:#1B7A43;--amb:#B7791F;--red:#B22222;}
*{box-sizing:border-box}
body{margin:0;background:#F3F6F6;color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1280px;margin:0 auto;padding:18px 20px 60px}
.intro{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:14px 0 16px;border-top:3px solid var(--acc)}
.intro h1{font-size:19px;margin:0 0 5px}
.intro p{font-size:12.5px;line-height:1.6;color:#3A4655;margin:6px 0 0;max-width:1010px}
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
table.st{width:100%;border-collapse:collapse;font-size:12px;min-width:1040px}
table.st th{position:sticky;top:0;background:#EEF4F4;color:var(--mut);font-size:9.5px;font-weight:700;letter-spacing:.03em;text-transform:uppercase;padding:8px 8px;text-align:right;border-bottom:2px solid var(--line);cursor:pointer;white-space:nowrap;user-select:none}
table.st th.lft{text-align:left}
table.st th:hover{color:var(--acc)}
table.st td{padding:6px 8px;border-bottom:1px solid #F0F3F3;text-align:right;white-space:nowrap}
table.st td.lft{text-align:left}
table.st tbody tr:hover{background:#F5FAFA}
td.inst b{font-size:12.5px} td.inst .sg{font-size:10px;color:var(--mut);display:block;max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.edge{font-weight:800}.eP{color:var(--grn)}.eN{color:var(--red)}.eZ{color:var(--mut)}
.rankcol{font-weight:800;color:var(--acc)}
.scorecol{font-weight:800}
.dir{font-size:9.5px;font-weight:700;padding:1px 6px;border-radius:4px}
.dL{background:#E4F3EA;color:var(--grn)} .dS{background:#F7E3E3;color:var(--red)}
.src{font-size:9.5px;color:var(--acc);font-weight:600}
.conf{font-size:9px;background:var(--acc);color:#fff;border-radius:10px;padding:1px 6px;font-weight:700;margin-left:4px}
.bchip{font-size:9px;color:var(--mut)}
.note{font-size:11px;color:var(--mut);margin:10px 2px 0;line-height:1.5}
.iov{display:none;position:fixed;inset:0;background:rgba(18,35,58,.5);z-index:100;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.ibox{background:#fff;border-radius:14px;max-width:600px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.3);overflow:hidden}
.ihd{padding:15px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;flex-wrap:wrap;border-top:3px solid var(--acc)}
.ihd h3{margin:0;font-size:20px;letter-spacing:-.01em}
.ihd .x{margin-left:auto;cursor:pointer;font-size:22px;color:var(--mut);border:none;background:none}
.ibody{padding:16px 20px 20px}
.iblk{margin-bottom:15px}
.iblk h4{margin:0 0 6px;font-size:10.5px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.iblk ul{margin:0;padding-left:17px}
.iblk li{font-size:13px;line-height:1.55;margin-bottom:3px;color:#28313E}
.iexp{background:#E9F5F6;border:1px solid #C4E4E7;border-radius:9px;padding:10px 13px;font-size:13px;color:#0C4E54}
.iexp b{font-size:16px}
.istruct{background:#F3F7F7;border:1px solid #D5E5E6;border-left:4px solid var(--acc);border-radius:0 9px 9px 0;padding:11px 14px}
.istruct .nm{font-size:14.5px;font-weight:800;color:var(--acc);margin-bottom:3px}
.istruct .dt{font-size:12.5px;line-height:1.5;color:#28313E}
.istruct .wy{font-size:11.5px;color:var(--mut);margin-top:5px;font-style:italic}
.irisk{font-size:12px;color:#7A3A1A;background:#FCF3EC;border-radius:8px;padding:8px 12px;margin-top:4px}
/* regime lens */
.rgctl{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 8px}
.rglab{font-size:11px;color:var(--mut);font-weight:600}
.esel2{font:inherit;font-size:12px;padding:5px 9px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);cursor:pointer}
.ebtn{font:inherit;font-size:11.5px;font-weight:700;padding:5px 11px;border:1px solid var(--acc);background:var(--acc);color:#fff;border-radius:8px;cursor:pointer;margin-left:auto}
.rgnote{font-size:11.5px;color:var(--mut);line-height:1.5;margin:0 0 8px}
.echart{width:100%;height:300px}
.rgv{font-size:12.5px;line-height:1.55;background:#F1F6F6;border:1px solid var(--line);border-radius:9px;padding:9px 12px;margin:0 0 8px;color:#28313E}
.rgv.flip{background:#FCF3EC;border-color:#E7C9A8}
.rgflip{color:#B8651A;font-weight:800}
.rgsm{color:var(--mut)}
/* pop-out sub-modal */
.eov{display:none;position:fixed;inset:0;background:rgba(18,35,58,.55);z-index:200;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.embox{background:#fff;border-radius:14px;max-width:820px;width:100%;box-shadow:0 20px 60px rgba(0,0,0,.3);overflow:hidden;border-top:3px solid var(--acc)}
.emhead{padding:14px 20px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.emeyebrow{font-size:10.5px;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--acc)}
.emttl{font-size:19px;font-weight:800;color:var(--ink)}
.emsub{font-size:12px;color:var(--mut)}
.emact{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-left:auto}
.emx{cursor:pointer;font-size:22px;color:var(--mut);border:none;background:none}
.embody{padding:14px 20px 20px}
.emchart{width:100%;height:420px}
.emfoot{font-size:11px;color:var(--mut);margin-top:10px;border-top:1px solid var(--line);padding-top:8px}
@media print{
  body.eprint>*:not(.eov){display:none!important}
  body.eprint .eov{position:static!important;display:block!important;background:#fff;padding:0;overflow:visible}
  body.eprint .embox{box-shadow:none;max-width:100%;border:none}
  body.eprint .emact{display:none!important}
  body.eprint{background:#fff}
}
</style>
"""

JS = """
<script>
const ROWS=__ROWS__, SRC=__SRC__;
let FILT='all', SORT='rank', ASC=true, Q='';
const COLS=[
 {k:'rank',l:'#',cls:'rankcol'},{k:'inst',l:'Idea',lft:true},
 {k:'score',l:'Ensemble',cls:'scorecol',f:v=>v.toFixed(1)},
 {k:'edge',l:'Edge',f:(v,r)=>edgeCell(v)},
 {k:'fav_w',l:'Win%',f:v=>v+'%'},{k:'base',l:'Base',f:(v,r)=>v+'%'+(r.base_src==='class'?'*':'')},
 {k:'k',l:'Feeds'},{k:'fav_m',l:'Move',f:v=>(v>=0?'+':'')+v+'%'},
 {k:'e',l:'Scanner e',f:v=>v==null?'—':v.toFixed(2)},{k:'n',l:'n'}];
function edgeCell(v){const c=v>0?'eP':(v<0?'eN':'eZ');return `<span class="edge ${c}">${v>0?'+':''}${v} pts</span>`;}
function render(){
  const q=Q.toUpperCase();
  let rs=ROWS.filter(r=>(FILT==='all'||(FILT==='conf'&&r.k>1)||(FILT==='pos'&&r.edge>0)||(FILT==='long'&&r.trade==='long')||(FILT==='short'&&r.trade==='short'))&&(!q||r.inst.toUpperCase().includes(q)));
  rs.sort((a,b)=>{let x=a[SORT],y=b[SORT];x=x==null?-1e9:x;y=y==null?-1e9:y;
    if(typeof x==='string')return ASC?(x<y?-1:1):(x>y?-1:1);return ASC?x-y:y-x;});
  document.getElementById('tb').innerHTML=rs.map(r=>{
    const tds=COLS.map(c=>{
      if(c.k==='inst'){const cf=r.k>1?`<span class="conf">${r.k}×</span>`:'';
        const sr=r.srcs.map(s=>SRC[s]||s).join(' · ');
        return `<td class="lft inst"><b>${r.inst}</b> <span class="dir d${r.trade==='long'?'L':'S'}">${r.trade==='long'?'LONG':'SHORT'}</span>${cf}<span class="sg">${r.signal} — <span class="src">${sr}</span></span></td>`;}
      const v=r[c.k]; const inner=c.f?c.f(v,r):(v==null?'—':v);
      return `<td class="${c.cls||''}">${inner}</td>`;
    }).join('');
    return `<tr onclick="openIdea(${r.rank})" style="cursor:pointer">${tds}</tr>`;
  }).join('');
  document.getElementById('cnt').textContent=rs.length;
}
function fpx(v){return v>=100?v.toFixed(0):v.toFixed(2);}
function recStructure(r,dir){
  const px=r.px||0, em=Math.abs(r.fav_m||0), L=(dir||r.trade)==='long';
  const strong=r.magr>=0.5, hi=r.fav_w>=64, conv=r.edge>=8;
  const up=v=>fpx(px*(1+v/100)), dn=v=>fpx(px*(1-v/100));
  if(L){
    if(strong&&conv&&em>=5&&r.fresh) return {nm:'Long calls',
      dt:`Buy slightly-ITM/ATM calls (~${fpx(px)}), 4–8 weeks out.`,
      wy:`Strong +edge and a big expected move (${em}%) — pay for convex upside, risk defined to the premium.`};
    if(strong) return {nm:'Long call spread',
      dt:`Buy ~ATM (${fpx(px)}), sell ~${up(em)} — about the expected move wide.`,
      wy:`Real edge with defined risk; the short strike funds most of the premium and sits at the median target.`};
    if(hi) return {nm:'Short put spread (bull put)',
      dt:`Sell the ${dn(3)} put, buy the ${dn(7)} put (~3–7% below spot).`,
      wy:`High-probability, modest move — collect premium and win if it holds, rises, or only dips slightly. Defined risk.`};
    return {nm:'Long stock', dt:`Straight long; add on a pullback toward the 50-day.`,
      wy:`A moderate edge over the name's own base — simplest expression, no premium decay working against you.`};
  } else {
    if(strong) return {nm:'Long put spread (bear put)',
      dt:`Buy ~ATM (${fpx(px)}), sell ~${dn(em)} — about the expected down-move wide.`,
      wy:`Big expected drop (${em}%) with risk defined to the debit; the short strike sits at the median target.`};
    if(hi) return {nm:'Short call spread (bear call)',
      dt:`Sell the ${up(3)} call, buy the ${up(7)} call.`,
      wy:`High-probability fade — collect premium, win if it drops, holds, or only ticks up. Defined risk.`};
    return {nm:'Long puts', dt:`Buy ~ATM puts 4–8 weeks out (or short the stock with a stop above the signal high).`,
      wy:`A moderate down-edge over base — puts cap the risk to the premium.`};
  }
}
function openIdea(rank){
  const r=ROWS.find(x=>x.rank===rank); if(!r)return;
  const L=r.trade==='long', em=Math.abs(r.fav_m||0), isRatio=r.inst.includes('/');
  const srcs=r.srcs.map(s=>SRC[s]||s).join(', ');
  const why=[];
  why.push(`<b>Edge over base</b> — ${r.fav_w}% forward win vs a ${r.base}% base rate on ${isRatio?'the ratio':r.inst}'s own history → <b>${r.edge>0?'+':''}${r.edge} pts</b> of real edge${r.base_src==='class'?' (class base — short history)':''}.`);
  why.push(r.k>1?`<b>Confluence</b> — ${r.k} independent scanners flag it (${srcs}); the ensemble weights agreement.`:`<b>Source</b> — ${srcs} (single feed).`);
  why.push(`<b>Magnitude</b> — ~${em}% median move${r.vol?` vs a ~${r.vol}% typical 21-day swing (${(r.magr).toFixed(2)}× vol)`:''}.`);
  if(r.blend){const g=r.blend.reg,al=r.blend.all;why.push(`<b>${r.blend.label}</b> — win/median are <b>regime-blended</b>: in the regime ${g.n?`${g.win.toFixed(0)}% / ${g.med>0?'+':''}${g.med}% (n${g.n}${r.blend.thin?', thin':''})`:'no analogs yet'} vs ${al.win.toFixed(0)}% / ${al.med>0?'+':''}${al.med}% all-history (n${al.n}); regime weight ${Math.round(r.blend.lam*100)}% and rising as the regime adds analogs. The base rate is blended the same way. <button class="rgbtn" onclick="rgOpenIdea(&#39;${r.blend.theme||''}&#39;,&#39;${String(r.inst).replace(/'/g,'')}&#39;,&#39;${r.trade}&#39;)">&#8599; regime chart</button>`);}
  why.push(`<b>Sample</b> — ${r.n} analogs; the score shrinks thin samples toward zero (${(r.shrink*100).toFixed(0)}% weight).`);
  const st=recStructure(r,r.trade);
  const structHtml=isRatio
    ? `<div class="nm">Ratio spread</div><div class="dt">Express directly: ${L?'long':'short'} ${r.inst.split('/')[0]} / ${L?'short':'long'} ${r.inst.split('/')[1]}, sized dollar-neutral.</div><div class="wy">${st.wy}</div>`
    : `<div class="nm">${st.nm}</div><div class="dt">${st.dt}</div><div class="wy">${st.wy}</div>`;
  const hasStudy=!!(r.study&&r.study.paths&&r.study.paths.length);
  const regBlock=hasStudy?`<div class="iblk"><h4>Regime lens · shift the start date</h4>
      <div class="rgctl"><span class="rglab">Regime since</span>${selHtml('esel','onReg(this.value)')}
        <button class="ebtn" onclick="popOut()">Pop out / print ↗</button></div>
      <div class="rgnote">The name's own <b>${r.study.h}-day</b> forward path, direction-adjusted. Change the start date to re-read the regime — <b>if the median inverts, the call flips</b> (the drift no longer backs the trade).</div>
      <div id="ergv"></div><div id="echart" class="echart"></div></div>`
    :`<div class="iblk"><h4>Regime lens</h4><div class="rgnote">Not enough clean history on ${isRatio?'this ratio':r.inst} to build a regime-shiftable forward path.</div></div>`;
  document.getElementById('iT').textContent=r.inst;
  document.getElementById('ibody').innerHTML=`<div class="ibody">
    <div class="iblk"><h4>The idea</h4><ul><li>${r.inst} — <b>${L?'LONG':'SHORT'}</b>. ${r.signal}.</li></ul></div>
    <div class="iblk"><h4>Why it ranks</h4><ul>${why.map(w=>`<li>${w}</li>`).join('')}</ul></div>
    <div class="iblk"><h4>Expected return</h4><div class="iexp"><b>${L?'+':'−'}${em}%</b> median over ~21 sessions · ${r.fav_w}% hit rate (n=${r.n}) · <b>+${r.edge} pts</b> over base.</div></div>
    ${benchBlock(r)}
    <div class="iblk"><h4>Recommended structure</h4><div class="istruct">${structHtml}</div>
      <div class="irisk">Invalidation: a daily close back against the signal (through the setup ${L?'low':'high'}). Ensemble score <b>${r.score.toFixed(1)}</b> = edge × sample × confluence × magnitude.</div></div>
    ${regBlock}
  </div>`;
  document.getElementById('iov').style.display='flex';
  if(hasStudy){CURSTUDY=studyOf(r);CURCUT='';var s=document.getElementById('esel');if(s)s.value='';drawStudy('echart',CURSTUDY,'');document.getElementById('ergv').innerHTML=verdictHtml(regimeRead(CURSTUDY,''));}
  else{CURSTUDY=null;}
}
/* benchmark read (ratio ideas): SPY / QQQ forward return at the signal's own trigger dates vs the unconditional baseline */
function benchBlock(r){
  if(!r.bench||!(r.inst||'').includes('/'))return '';
  const ks=Object.keys(r.bench).filter(k=>r.bench[k]);
  if(!ks.length)return '';
  const cell=(b,h)=>{const w=b['w'+h],m=b['m'+h],bw=b['bw'+h],bm=b['bm'+h];if(w==null)return '<td>—</td>';
    const up=(w-bw)>=3, dn=(w-bw)<=-3, col=up?'#1B7A43':(dn?'#B22222':'#4A4030');
    return `<td style="color:${col};font-weight:${(up||dn)?800:500}">${w}% · ${m>=0?'+':''}${m}%<div style="font-size:10px;color:#8b98a8;font-weight:500">base ${bw}% · ${bm>=0?'+':''}${bm}%</div></td>`;};
  const rows=ks.map(k=>`<tr><td style="text-align:left;font-weight:800">${k}<div style="font-size:10px;color:#8b98a8;font-weight:500">n=${r.bench[k].n}</div></td>${cell(r.bench[k],5)}${cell(r.bench[k],10)}${cell(r.bench[k],21)}</tr>`).join('');
  return `<div class="iblk"><h4>If you can't trade the ratio — what the index did when this signal fired</h4>
    <div class="rgnote">${r.inst} isn't a tradeable instrument on its own; this reads <b>SPY / QQQ's raw forward return</b> from the signal's own trigger dates (win % · median) against each index's unconditional baseline. Green = the index beat its base rate by ≥3 pts after this signal; red = lagged it. Regime-Lab logic from the Spread Lab, applied to the Ensemble.</div>
    <table style="width:100%;border-collapse:collapse;font-size:12.5px;text-align:center;margin-top:8px;background:#fff;border:1px solid #e6edee;border-radius:8px"><tr style="color:#8b98a8;font-size:10.5px;text-transform:uppercase;letter-spacing:.04em"><th style="text-align:left;padding:6px 8px">Index</th><th style="padding:6px 8px">5 sessions</th><th style="padding:6px 8px">10 sessions</th><th style="padding:6px 8px">21 sessions</th></tr>${rows.replace(/<td/g,'<td style="padding:7px 8px;border-top:1px solid #eef2f3;"').replace(/<td style="padding:7px 8px;border-top:1px solid #eef2f3;" style="/g,'<td style="padding:7px 8px;border-top:1px solid #eef2f3;')}</table></div>`;
}
function closeIdea(e){if(e&&e.target!==document.getElementById('iov')&&e.type==='click')return;document.getElementById('iov').style.display='none';}
document.addEventListener('keydown',e=>{if(e.key==='Escape'){if(document.getElementById('eov').style.display==='flex')eClose();else closeIdea();}});

/* ── regime pop-out machinery (ported from the weekly forward-return studies) ── */
const REGIMES=[['All-time',''],['Nov 2021','2021-11-01'],['Apr 2023','2023-04-01'],['Oct 30 2023','2023-10-30'],['Nov Election 2024','2024-11-05'],['Tariff Apr 2025','2025-04-01'],['Iran Mar 2026','2026-03-01']];
const REGLABEL={'':'all-time','2021-11-01':'Nov 2021','2023-04-01':'Apr 2023','2023-10-30':'Oct 30 2023','2024-11-05':'Nov Election 2024','2025-04-01':'Tariff Apr 2025','2026-03-01':'Iran Mar 2026'};
let CURSTUDY=null, CURCUT='';
function selHtml(id,cb){return '<select class="esel2" id="'+id+'" onchange="'+cb+'">'+REGIMES.map(function(x){return '<option value="'+x[1]+'">'+x[0]+'</option>';}).join('')+'</select>';}
function pctile(a,p){a=a.filter(v=>v!=null).sort((x,y)=>x-y);if(!a.length)return null;const idx=(a.length-1)*p,lo=Math.floor(idx),hi=Math.ceil(idx);return lo===hi?a[lo]:a[lo]+(a[hi]-a[lo])*(idx-lo);}
function studyOf(r){const st=r.study;return {paths:st.paths,wkp:st.wkp,h:st.h,dir:r.trade,inst:r.inst,lead:r.signal,
  struct_l:(r.inst.includes('/')?'Long ratio':recStructure(r,'long').nm),struct_s:(r.inst.includes('/')?'Short ratio':recStructure(r,'short').nm)};}
function regimeRead(d,cut){
 if(!d)return {n:0};
 const rows=d.paths.filter(function(r){return !cut||r[0]>=cut;});
 const hi=d.wkp.indexOf(d.h); if(hi<0)return {n:0};
 const col=rows.map(function(r){return r[hi+1];}).filter(function(v){return v!=null;});
 if(!col.length)return {n:0};
 const s=col.slice().sort(function(a,b){return a-b;}), med=s[Math.floor((s.length-1)*0.5)];
 const winFav=col.filter(function(v){return v>0;}).length/col.length*100, flips=med<0;
 const effDir=flips?(d.dir==='long'?'short':'long'):d.dir;
 return {n:col.length,flips:flips,effDir:effDir,effMed:Math.round((flips?-med:med)*10)/10,effWin:Math.round(flips?100-winFav:winFav),struct:(effDir==='long'?d.struct_l:d.struct_s),nominal:d.dir,reg:REGLABEL[cut]||cut,h:d.h};
}
function verdictHtml(r){
 if(!r||!r.n)return '<div class="rgv">No analog days in this window — pick an earlier start date to read the regime.</div>';
 const dc=r.effDir==='long'?'#1B7A43':'#B22222', sm=r.n<10?' <span class="rgsm">· thin (n&lt;10)</span>':'';
 return '<div class="rgv'+(r.flips?' flip':'')+'"><b>Since '+r.reg+'</b> (n='+r.n+', ~'+r.h+'d): median <b>'+(r.effMed>=0?'+':'')+r.effMed+'%</b> · '+r.effWin+'% win → '
  +'<span style="color:'+dc+';font-weight:800">'+r.effDir.toUpperCase()+'</span> · '+r.struct
  +(r.flips?' <span class="rgflip">⚠ inverts vs all-time '+r.nominal.toUpperCase()+'</span>':'')+sm+'</div>';
}
function drawStudy(divId,d,cut){
 const el=document.getElementById(divId); if(!el||!d)return 0;
 const rows=d.paths.filter(function(r){return !cut||r[0]>=cut;});
 if(!rows.length){el.innerHTML='<div style="color:#8b98a8;font-style:italic;text-align:center;padding:48px 10px">No analog days in this window — pick an earlier start.</div>';return 0;}
 const cols=rows.map(function(r){return r.slice(1);}),wkp=[0].concat(d.wkp),med=[0],p25=[0],p75=[0];
 for(let j=0;j<d.wkp.length;j++){const col=cols.map(function(r){return r[j];}).filter(v=>v!=null);med.push(pctile(col,0.5));p25.push(pctile(col,0.25));p75.push(pctile(col,0.75));}
 const band={x:wkp.concat(wkp.slice().reverse()),y:p75.concat(p25.slice().reverse()),fill:'toself',fillcolor:'rgba(14,124,134,0.12)',line:{width:0},hoverinfo:'skip',showlegend:false};
 const strands=cols.slice(0,40).map(function(r){return {x:wkp,y:[0].concat(r.map(v=>v==null?null:v)),mode:'lines',line:{width:1,color:'rgba(14,124,134,0.14)'},hoverinfo:'skip',showlegend:false};});
 const medln={x:wkp,y:med,mode:'lines+markers',line:{width:3,color:'#0E7C86'},marker:{size:5},name:'median',hovertemplate:'day %{x}: %{y:+.1f}%<extra></extra>'};
 Plotly.newPlot(divId,[band].concat(strands,[medln]),{margin:{l:44,r:12,t:10,b:34},font:{family:'-apple-system,Segoe UI,sans-serif',size:12},xaxis:{title:'days forward',tickvals:wkp,gridcolor:'#e6edee',zeroline:false},yaxis:{title:'return %',gridcolor:'#e6edee',zeroline:true,zerolinecolor:'#c4d3d5',ticksuffix:'%'},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
 return rows.length;
}
function onReg(v){CURCUT=v;if(!CURSTUDY)return;drawStudy('echart',CURSTUDY,v);document.getElementById('ergv').innerHTML=verdictHtml(regimeRead(CURSTUDY,v));}
function popOut(){
 if(!CURSTUDY)return;const d=CURSTUDY;
 document.getElementById('emT').textContent=(d.inst||'')+(d.lead?' · '+d.lead:'');
 document.getElementById('eov').style.display='flex';
 const ms=document.getElementById('emsel');if(ms)ms.value=CURCUT;
 const n=drawStudy('emchart',d,CURCUT);document.getElementById('emsub').textContent=n+' sampled analog days · direction-adjusted '+d.h+'-day forward returns';
 document.getElementById('emrgv').innerHTML=verdictHtml(regimeRead(d,CURCUT));
}
function emReg(v){CURCUT=v;const d=CURSTUDY;const s=document.getElementById('esel');if(s)s.value=v;
 const n=drawStudy('emchart',d,v);document.getElementById('emsub').textContent=n+' sampled analog days · direction-adjusted '+d.h+'-day forward returns';
 drawStudy('echart',d,v);var vh=verdictHtml(regimeRead(d,v));
 var b1=document.getElementById('ergv');if(b1)b1.innerHTML=vh;var b2=document.getElementById('emrgv');if(b2)b2.innerHTML=vh;}
function eClose(){document.getElementById('eov').style.display='none';}
function ePrint(){document.body.classList.add('eprint');window.print();setTimeout(function(){document.body.classList.remove('eprint');},400);}
function setSort(k){if(SORT===k)ASC=!ASC;else{SORT=k;ASC=(k==='rank');}render();}
function setF(f,b){FILT=f;document.querySelectorAll('.filt button').forEach(x=>x.classList.remove('on'));b.classList.add('on');render();}
document.addEventListener('DOMContentLoaded',()=>{
  document.getElementById('th').innerHTML='<tr>'+COLS.map(c=>`<th class="${c.lft?'lft':''}" onclick="setSort('${c.k}')">${c.l}</th>`).join('')+'</tr>';
  document.getElementById('q').addEventListener('input',e=>{Q=e.target.value;render();});
  const h=document.getElementById('emselhost');if(h)h.innerHTML=selHtml('emsel','emReg(this.value)');
  render();
  const m=(location.hash||'').match(/^#e([0-9]+)$/);if(m){const rk=parseInt(m[1],10);if(ROWS.find(x=>x.rank===rk))openIdea(rk);}
});
</script>
"""

strip = "".join([
    f'<div class="stat"><div class="k">Ideas ranked</div><div class="v">{len(TOP)}</div><div class="s">of {len(cands)} pooled</div></div>',
    f'<div class="stat"><div class="k">Positive edge</div><div class="v" style="color:{GRN}">{n_pos}</div><div class="s">beat their base</div></div>',
    f'<div class="stat"><div class="k">Confluence</div><div class="v" style="color:{ACCENT}">{n_conf}</div><div class="s">≥2 feeds agree</div></div>',
    f'<div class="stat"><div class="k">Median edge</div><div class="v">+{med_edge}<span style="font-size:12px"> pts</span></div><div class="s">over base rate</div></div>',
    f'<div class="stat"><div class="k">Long / Short</div><div class="v">{n_long}/{len(TOP)-n_long}</div><div class="s">book tilt</div></div>',
])

body = f"""
{_aq_chrome_header("Ensemble 25 — Daily Edge-Ranked Consensus", f"Every research idea, one model, ranked by edge over base &amp; confluence · {_fmt_date(ASOF)}")}
{_build_research_nav_html("PORTFOLIO", "🎼 Ensemble 25")}
{CSS}
<div class="wrap">
  <div class="intro">
    <h1>The 25 best ideas across the platform, ranked by real edge</h1>
    <p>Every scanner feed the platform assembles is pooled, then each idea is run through one analysis model that asks the honest question the raw scanners don't: does the setup beat the <b>name's own base rate</b>? <b>Edge</b> = forward win-rate minus the name's unconditional 21-day win-rate on its own history (a 60% win on a name that drifts up 61% of the time is <i>negative</i> edge). The <b>Ensemble score</b> multiplies that edge by three honest adjustments — sample-size shrink (thin analogs pulled toward zero), <b>confluence</b> (independent feeds agreeing is the whole point of an ensemble), and magnitude (expected move vs the name's own volatility). Click a column to sort, or any row for the full thesis and a recommended structure. Complements <a href="storm50.html" style="color:var(--acc)">STORM 50</a> (rigor-ranked); this is the edge-ranked view.</p>
  </div>
  <div class="strip">{strip}</div>
  <div class="bar">
    <div class="filt"><button class="on" onclick="setF('all',this)">All 25</button>
      <button onclick="setF('pos',this)">+Edge</button>
      <button onclick="setF('conf',this)">Confluence</button>
      <button onclick="setF('long',this)">Long</button>
      <button onclick="setF('short',this)">Short</button></div>
    <span style="flex:1"></span><span style="font-size:11.5px;color:var(--mut)"><span id="cnt"></span> shown</span>
    <input id="q" placeholder="Filter…" autocomplete="off">
  </div>
  <div class="tblscroll"><table class="st"><thead id="th"></thead><tbody id="tb"></tbody></table></div>
  <div class="note" style="margin-top:6px"><b>Click any row</b> for the trade idea — the edge decomposition, the expected return, and a recommended options structure.</div>
  <div class="note">Ensemble score = <b>edge</b> (win% − the name's own 21d base rate, direction-adjusted) × <b>sample shrink</b> (n/(n+25)) × <b>confluence</b> (1 + 0.30·(feeds−1)) × <b>magnitude</b> (clipped expected-move/vol). <b>*Base</b> marked with an asterisk falls back to a class prior (equity 61% / neutral 50%) when a name's history is too short to measure. Complements STORM 50, which ranks the same pool by five-dimension rigor. Educational research, not advice.</div>
</div>
<div class="iov" id="iov" onclick="closeIdea(event)">
  <div class="ibox" onclick="event.stopPropagation()">
    <div class="ihd"><h3 id="iT">—</h3><span style="font-size:11px;color:var(--mut)">trade idea · educational, not advice</span><button class="x" onclick="closeIdea()">×</button></div>
    <div id="ibody"></div>
  </div>
</div>
<div class="eov" id="eov" onclick="if(event.target===this)eClose()">
  <div class="embox">
    <div class="emhead">
      <div><div class="emeyebrow">Alpha Query · Ensemble forward-return study</div>
        <div class="emttl" id="emT">—</div><div class="emsub" id="emsub"></div></div>
      <div class="emact"><span class="rglab">Regime since</span><span id="emselhost"></span>
        <button class="ebtn" onclick="ePrint()">Print</button><button class="emx" onclick="eClose()">×</button></div>
    </div>
    <div class="embody"><div id="emrgv"></div><div id="emchart" class="emchart"></div>
      <div class="emfoot">Median (bold) with the p25–p75 band and up to 40 direction-adjusted analog paths, sampled from the name's own daily history. Change the start date to re-read the regime — if the median inverts, the call flips. Educational — not investment advice.</div>
    </div>
  </div>
</div>
<script src="regime_popout.js"></script>
{_aq_chrome_footer(f"Ensemble 25 · {asof_txt} · {len(cands)} ideas pooled across all research feeds")}
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
{JS.replace("__ROWS__", ROWS).replace("__SRC__", SRCJSON)}
"""
html = ("<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Ensemble 25 — Alpha Query</title></head><body>" + body + "</body></html>")
(WEB / "ensemble25.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'ensemble25.html'}  ({len(html):,} bytes)")
