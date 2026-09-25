"""weekly_testing.py — Weekly Ideas (the "weekly twist" on Daily Testing).
Resamples the scan universe to W-FRI weekly candles and runs the same reversal/trend pattern
family on the LATEST COMPLETE WEEK (e.g. 8/31–9/4), then a forward-return study on each name's
own WEEKLY history (prior weekly occurrences → forward 1–4 week returns). Writes
web/data/dt_ideas_weekly.json for the AQI Radar's "Weekly Ideas" section.

Thresholds are scaled ~2× the daily ones (a week ranges wider than a day). Reads the shared
scan_rangeclose OHLC cache. Run after build_rc_history / daily_testing in the nightly.
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from regime_blend import regime_for, blend, pack   # THEME regime defaults (energy Mar-2026 · memory/semis Aug-2025), Brad 2026-09-18
from export_dashboard import (_scan_fetch, _build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp)

WEB = Path(__file__).parent / "web"
HZ = [1, 2, 3, 4]
DUR = {1: "~1 week", 2: "~2 weeks", 3: "~3 weeks", 4: "~1 month"}

_uni = json.loads((WEB / "data" / "rangeclose_universe.json").read_text(encoding="utf-8"))
STOCKS = [s for s, _ in _uni["stocks"]]
ETFS = [s for s, _ in _uni["etfs"]]
CLS = {**{s: "Stock" for s in STOCKS}, **{s: "ETF" for s in ETFS}}
tickers = STOCKS + ETFS
print(f"Weekly Testing · universe {len(tickers)}")
raw = _scan_fetch(sorted(set(tickers)), "scan_rangeclose", False)
H, L, C, O = raw["High"], raw["Low"], raw["Close"], raw["Open"]

last = C.dropna(how="all").index[-1]
Hw = H.resample("W-FRI").max(); Lw = L.resample("W-FRI").min()
Cw = C.resample("W-FRI").last(); Ow = O.resample("W-FRI").first()
# drop an incomplete current week (Friday later than the last printed session)
while len(Cw) and Cw.index[-1].date() > last.date():
    Hw, Lw, Cw, Ow = Hw.iloc[:-1], Lw.iloc[:-1], Cw.iloc[:-1], Ow.iloc[:-1]
week_end = Cw.index[-1]
print(f"latest complete week ending {week_end.date()}  ({len(Cw)} weekly bars)")

# category → (label, direction, weekly predicate on the metric row)
def _og(o, h, l, c):
    rng = h - l
    if rng <= 0 or o <= 0:
        return None
    olr = (o - l) / rng * 100; cfo = (c - o) / o * 100; clr = (c - l) / rng
    if olr <= 8 and clr >= 0.88 and cfo >= 5:   return "bull"
    if olr >= 92 and clr <= 0.12 and cfo <= -5: return "bear"
    return None
CATS = {
    "hammer":  ("🔨 Weekly Hammer",   "long",  lambda m: m["lexc"] < 0 and m["clr"] >= 0.60),
    "star":    ("⭐ Weekly Star",      "short", lambda m: m["hexc"] > 0 and m["clr"] <= 0.40),
    "rev_bull":("🔁 Weekly Reversal",  "long",  lambda m: m["lexc"] <= -5 and m["clr"] >= 0.85 and m["net"] > 0),
    "rev_bear":("🔁 Weekly Reversal",  "short", lambda m: m["hexc"] >= 5 and m["clr"] <= 0.15 and m["net"] < 0),
    "og_bull": ("🚀 Weekly Open & Go", "long",  lambda m: m["og"] == "bull"),
    "og_bear": ("🚀 Weekly Open & Go", "short", lambda m: m["og"] == "bear"),
    "tf_bull": ("↩ 4%/10% Reversal",   "long",  lambda m: m["net"] >= 4 and (m["net"] - m["lexc"]) >= 10),
    "tf_bear": ("↩ 4%/10% Reversal",   "short", lambda m: m["net"] <= -4 and (m["hexc"] - m["net"]) >= 10),
}


def _metrics(o, h, l, c, pc):
    rng = h - l
    if rng <= 0 or pc <= 0 or not np.isfinite([o, h, l, c, pc]).all():
        return None
    return {"o": o, "h": h, "l": l, "c": c, "clr": (c - l) / rng,
            "lexc": (l - pc) / pc * 100, "hexc": (h - pc) / pc * 100, "net": (c - pc) / pc * 100,
            "og": _og(o, h, l, c), "rng": rng / pc * 100}


WK_PATHS = [1, 2, 3, 4, 6, 8]                                 # forward WEEKS for the interactive chart
def study(cw, hw, lw, ow, cat, inst=None):
    """Forward weekly-return study: prior weeks matching this pattern → best horizon win/median,
    plus the full forward-path matrix (per occurrence) for the chart, percentiles, and base rate."""
    pc = cw.shift(1); rng = (hw - lw); clr = (cw - lw) / rng
    lexc = (lw - pc) / pc * 100; hexc = (hw - pc) / pc * 100; net = (cw - pc) / pc * 100
    olr = (ow - lw) / rng * 100; cfo = (cw - ow) / ow * 100
    masks = {"hammer": (lexc < 0) & (clr >= 0.60), "star": (hexc > 0) & (clr <= 0.40),
             "rev_bull": (lexc <= -5) & (clr >= 0.85) & (net > 0), "rev_bear": (hexc >= 5) & (clr <= 0.15) & (net < 0),
             "og_bull": (olr <= 8) & (clr >= 0.88) & (cfo >= 5), "og_bear": (olr >= 92) & (clr <= 0.12) & (cfo <= -5),
             "tf_bull": (net >= 4) & ((net - lexc) >= 10), "tf_bear": (net <= -4) & ((hexc - net) >= 10)}
    mask = masks.get(cat)
    if mask is None:
        return None
    long = CATS[cat][1] == "long"; sgn = 1 if long else -1
    vals = cw.values
    idx = [i for i in np.where(mask.values)[0] if i < len(vals) - 1]     # exclude the live bar
    best = None
    for k in HZ:
        fr = [(vals[i + k] / vals[i] - 1) * 100 * sgn for i in idx
              if i + k < len(vals) and vals[i] > 0 and np.isfinite(vals[i + k])]
        if len(fr) < 8:
            continue
        favw = sum(1 for x in fr if x > 0) / len(fr) * 100
        favm = float(np.median(fr))
        _b = None
        _rg = regime_for(inst) if inst is not None else None
        if _rg:          # energy: the regime-blended read is the default metric
            _b = blend([(str(cw.index[i].date()), (vals[i + k] / vals[i] - 1) * 100 * sgn) for i in idx
                        if i + k < len(vals) and vals[i] > 0 and np.isfinite(vals[i + k])], regime=_rg["start"])
            favw, favm = _b["win"], _b["med"]
        if favm < 0.5 or favw < 50:
            continue
        esc = favm * min(len(fr), 40) / 40 * (0.5 + favw / 200)
        if best is None or esc > best["esc"]:
            best = {"h": k, "favw": round(favw), "favm": round(favm, 2), "n": len(fr), "dur": DUR[k],
                    "esc": round(esc, 2), "p25": round(float(np.percentile(fr, 25)), 1),
                    "p75": round(float(np.percentile(fr, 75)), 1),
                    "blend": (pack(_b, _rg) if _b else None)}
    if best is None:
        return None
    k = best["h"]                                                         # base rate = unconditional forward at that horizon
    allfr = [(vals[i + k] / vals[i] - 1) * 100 * sgn for i in range(len(vals) - k) if vals[i] > 0 and np.isfinite(vals[i + k])]
    best["base_favw"] = round(sum(1 for x in allfr if x > 0) / len(allfr) * 100) if allfr else 50
    best["base_favm"] = round(float(np.median(allfr)), 2) if allfr else 0.0
    _bl = best.get("blend")                      # like-for-like (Rule 4): a blended signal needs a base blended at the SAME lambda,
    if _bl:                                      # else edge = (mostly-history signal) - (mostly-regime base) and the theme's drift becomes fake edge
        _bb = blend([(str(cw.index[i].date()), (vals[i + k] / vals[i] - 1) * 100 * sgn) for i in range(len(vals) - k)
                     if vals[i] > 0 and np.isfinite(vals[i + k])], regime=_bl["regime"], lam=_bl["lam"])
        if _bb["win"] is not None:
            best["base_favw"] = round(_bb["win"]); best["base_favm"] = round(_bb["med"], 2)
    paths = []                                                            # forward-path matrix for the chart (direction-adjusted)
    for i in idx:
        row = [str(cw.index[i].date())]
        for kk in WK_PATHS:
            row.append(round((vals[i + kk] / vals[i] - 1) * 100 * sgn, 1)
                       if i + kk < len(vals) and vals[i] > 0 and np.isfinite(vals[i + kk]) else None)
        paths.append(row)
    best["paths"] = paths
    return best


GRN, RED = "#1B7A43", "#B22222"
def build_brief_weekly(t, direction, cls, lead, b, struct, week_lbl):
    L = direction == "long"; winw = "rose" if L else "fell"
    favw, favm, n, h = b["favw"], b["favm"], b["n"], b["h"]
    edge = favw - b["base_favw"]; adverse = b["p25"] if L else b["p75"]
    a = lambda s: "".join(ch for ch in s if ord(ch) < 128)
    small = ' <b>Small sample</b> (n&lt;15) — directional, not precise.' if n < 15 else ""
    return (
      f'<div class="brfh"><b>{t}</b> <span class="bcl">{cls}</span> &middot; '
      f'<span style="color:{GRN if L else RED};font-weight:800">{"LONG" if L else "SHORT"}</span> &middot; {struct}</div>'
      f'<div class="brfk">Why it registers</div>'
      f'<p>{t} printed a <b>{a(lead)}</b> on the <b>{week_lbl}</b> weekly candle. It leans {"long" if L else "short"} because its own '
      f'weekly history at this exact setup does: in {n} prior weekly instances it {winw} <b>{favw}%</b> of the time over ~{h} week(s) '
      f'with a <b>{"+" if favm>=0 else ""}{favm}%</b> median — a <b>{"+" if edge>=0 else ""}{edge:.0f} pt</b> lift over its {b["base_favw"]}% weekly base rate.</p>'
      f'<div class="brfk">The evidence</div>'
      f'<p>Forward move over ~{h} week(s): median <b>{"+" if favm>=0 else ""}{favm}%</b> in the trade&rsquo;s favour, win <b>{favw}%</b> '
      f'vs a {b["base_favw"]}% unconditional base. The middle-half of outcomes ran <b>{b["p25"]:+.1f}%</b> to <b>{b["p75"]:+.1f}%</b> — the spread, not just the point estimate.</p>'
      f'<div class="brfk">The trade</div>'
      f'<p><b>{struct}</b> — expected hold <b>{b["dur"]}</b>. Target ~{"+" if favm>=0 else ""}{favm}%; if it moves <b>{adverse:+.1f}%</b> '
      f'against the setup (its typical adverse tail) the thesis is failing — re-evaluate / stop.</p>'
      f'<div class="brfcav">Weekly base rates are odds, not promises; measured on this name&rsquo;s own weekly analogs.{small} Regimes change.</div>'
    )

ideas = []
for t in tickers:
    if t not in Cw.columns:
        continue
    cw = Cw[t].dropna()
    if len(cw) < 60:
        continue
    hw, lw, ow = Hw[t].reindex(cw.index), Lw[t].reindex(cw.index), Ow[t].reindex(cw.index)
    if week_end not in cw.index:
        continue
    i = cw.index.get_loc(week_end)
    if i < 1:
        continue
    m = _metrics(float(ow.iloc[i]), float(hw.iloc[i]), float(lw.iloc[i]), float(cw.iloc[i]), float(cw.iloc[i - 1]))
    if m is None:
        continue
    hits = [c for c, (lbl, d, pred) in CATS.items() if pred(m)]
    if not hits:
        continue
    best_idea = None
    for cat in hits:
        st = study(cw, hw, lw, ow, cat, inst=t)
        if st and (best_idea is None or st["esc"] > best_idea["esc"]):
            best_idea = {**st, "cat": cat}
    if not best_idea:
        continue
    lbl, direction, _ = CATS[best_idea["cat"]]
    close = float(cw.iloc[i])
    ma10 = float(cw.tail(10).mean())
    d50 = (close / ma10 - 1) * 100 if ma10 else 0.0
    lr = np.diff(np.log(cw.tail(52).values))
    vol = float(np.std(lr)) * 100 * np.sqrt(52) if len(lr) > 8 else None
    # structure hint (STORM playbook): higher-vol/convex → call/put spread; steadier → bull put / long
    hv = (vol or 20) >= 35
    struct_l = "Long call spread" if hv else "Short put spread (bull put)"   # bullish expression
    struct_s = "Long put spread" if hv else "Bear call spread"               # bearish expression
    struct = struct_l if direction == "long" else struct_s
    wk_lbl = week_end.strftime("%b %d, %Y")
    ideas.append({"t": t, "dir": direction, "cls": CLS.get(t, ""), "cats": [lbl], "lead": lbl,
                  "px": round(close, 2), "favm": best_idea["favm"], "favw": best_idea["favw"],
                  "n": best_idea["n"], "h": best_idea["h"], "dur": best_idea["dur"],
                  "esc": best_idea["esc"], "rank": best_idea["esc"], "struct": struct,
                  "struct_l": struct_l, "struct_s": struct_s,
                  "p25": best_idea["p25"], "p75": best_idea["p75"],
                  "base_favw": best_idea["base_favw"], "base_favm": best_idea["base_favm"], "blend": best_idea.get("blend"),
                  "sdet": f"Weekly {''.join(ch for ch in lbl if ord(ch)<128).strip().lower()} on the {week_end.strftime('%b %d')} week; "
                          f"{best_idea['favw']}% win / {best_idea['favm']:+.1f}% median over {best_idea['dur']} on {best_idea['n']} prior weekly analogs.",
                  "size": 0.25, "d50": round(d50, 1), "vol": round(vol, 1) if vol else None,
                  "key": f"{t}|{direction}",
                  "brief": build_brief_weekly(t, direction, CLS.get(t, ""), lbl, best_idea, struct, wk_lbl),
                  "paths": best_idea["paths"]})

ideas.sort(key=lambda x: -x["rank"])
top = ideas[:30]

# slim JSON for the Radar (drop the heavy brief + paths)
slim = [{k: v for k, v in r.items() if k not in ("brief", "paths")} for r in top]
(WEB / "data" / "dt_ideas_weekly.json").write_text(
    json.dumps({"asof": str(week_end.date()), "week_end": week_end.strftime("%b %d, %Y"), "mode": "weekly", "ideas": slim},
               ensure_ascii=False, indent=1), encoding="utf-8")
print(f"dt_ideas_weekly.json: {len(ideas)} weekly ideas (top {len(top)} kept), week ending {week_end.date()}")

# ── build the Weekly Ideas research page (clickable brief + forward-return chart) ──
BYID = {r["key"]: {"brief": r["brief"], "paths": r["paths"], "wkp": WK_PATHS,
                   "favm": r["favm"], "favw": r["favw"], "n": r["n"], "dur": r["dur"], "h": r["h"],
                   "base_favw": r["base_favw"], "lead": "".join(c for c in r["lead"] if ord(c) < 128).strip(),
                   "dir": r["dir"], "t": r["t"], "struct_l": r["struct_l"], "struct_s": r["struct_s"]} for r in top}
def _card(i, r):
    L = r["dir"] == "long"
    lead = "".join(c for c in r["lead"] if ord(c) < 128).strip()
    return (f'<div class="wkc" onclick="openIdea(\'{r["key"]}\')" data-k="{r["key"]}">'
            f'<div class="wkr">#{i}</div>'
            f'<div class="wkm"><span class="wkt">{r["t"]}</span> <span class="wkcl">{r["cls"]}</span>'
            f'<span class="wkd {"lg" if L else "sh"}">{"LONG" if L else "SHORT"}</span></div>'
            f'<div class="wkp">{lead}</div>'
            f'<div class="wks"><b>{r["favw"]}%</b> win · <b>{"+" if r["favm"]>=0 else ""}{r["favm"]}%</b> med · {r["dur"]}'
            f' <span class="wkn">n={r["n"]}</span></div>'
            f'<div class="wkst">{r["struct"]}</div></div>')
cards = "".join(_card(i + 1, r) for i, r in enumerate(top))

CSS = """
body{margin:0;background:#f4f1ea;color:#26241f;font:15px/1.55 Georgia,'Times New Roman',serif}
.wrap{max-width:1080px;margin:0 auto;padding:20px 18px 60px}
.intro{font-size:15.5px;color:#403c34;margin:12px 0 18px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}
@media(max-width:820px){.grid{grid-template-columns:1fr}}
.wkc{background:#fff;border:1px solid #e6e0d4;border-left:3px solid #7A2E7A;border-radius:9px;padding:10px 13px;margin-bottom:9px;cursor:pointer;transition:.12s}
.wkc:hover{border-left-color:#a371f7;box-shadow:0 2px 10px rgba(0,0,0,.06);transform:translateX(2px)}
.wkc.on{border-left-color:#a371f7;background:#faf7ff}
.wkr{float:right;font:700 12px Oswald,sans-serif;color:#b7ae9d}
.wkt{font:700 16px Oswald,sans-serif;letter-spacing:.5px}
.wkcl{font-size:11px;color:#8a8577;text-transform:uppercase;margin-left:4px}
.wkd{font-size:11px;font-weight:800;margin-left:6px}.wkd.lg{color:#1B7A43}.wkd.sh{color:#B22222}
.wkp{font-size:12.5px;color:#7A2E7A;font-weight:700;margin-top:2px}
.wks{font-size:12.5px;color:#403c34;margin-top:2px;font-variant-numeric:tabular-nums}
.wkn{color:#a8a294;font-size:11px}
.wkst{font-size:11.5px;color:#6b665a;font-style:italic;margin-top:2px}
.detail{position:sticky;top:12px;align-self:start;background:#fff;border:1px solid #e6e0d4;border-radius:11px;padding:16px 18px;min-height:340px}
.dempty{color:#9a9486;text-align:center;padding:80px 20px;font-style:italic}
.brfh{font-size:15px;margin-bottom:8px;padding-bottom:8px;border-bottom:1px solid #eee6d8}
.bcl{font-size:11px;color:#8a8577;text-transform:uppercase}
.brfk{font:700 11.5px Oswald,sans-serif;text-transform:uppercase;letter-spacing:.5px;color:#7A2E7A;margin:12px 0 2px}
.brfcav{font-size:11.5px;color:#9a9486;font-style:italic;margin-top:10px;border-top:1px solid #eee6d8;padding-top:8px}
#wkchart{width:100%;height:320px;margin-top:6px}
.wkctl{display:flex;gap:9px;align-items:center;margin:9px 0 2px;flex-wrap:wrap}
.wklab2{font-size:11.5px;color:#8a8577}
.wksel{font:inherit;font-size:12.5px;padding:4px 8px;border:1px solid #d8cbaf;border-radius:6px;background:#fff;color:#26241f;cursor:pointer}
.wkbtn{font:inherit;font-size:12px;font-weight:700;padding:5px 11px;border:1px solid #7A2E7A;background:#fff;color:#7A2E7A;border-radius:7px;cursor:pointer}
.wkbtn:hover{background:#faf7ff}
.wkmov{display:none;position:fixed;inset:0;background:rgba(20,22,26,.5);z-index:200;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.wkmbox{background:#fff;border-radius:14px;max-width:860px;width:100%;padding:18px 22px;box-shadow:0 20px 60px rgba(0,0,0,.32)}
.wkmhead{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;border-bottom:2px solid #7A2E7A;padding-bottom:10px;flex-wrap:wrap}
.wkmx{background:none;border:none;font-size:24px;color:#8a8577;cursor:pointer;line-height:1;padding:0 2px}
#wkmchart{width:100%;height:440px;margin-top:10px}
.rgv{font-size:12.5px;color:#403c34;background:#f7f4ec;border:1px solid #e6e0d4;border-left:3px solid #7A2E7A;border-radius:8px;padding:8px 11px;margin:8px 0 4px}
.rgv.flip{border-left-color:#B22222;background:#fbf3f2}
.rgflip{color:#B22222;font-weight:800;font-size:11.5px}
.rgsm{color:#a8a294;font-size:11px}
@media print{
  body.wkprint>*:not(.wkmov){display:none!important}
  body.wkprint .wkmov{position:static!important;display:block!important;background:#fff;padding:0;overflow:visible}
  body.wkprint .wkmbox{box-shadow:none;max-width:100%;border:none;padding:0}
  body.wkprint .wkmact{display:none!important}
  body.wkprint{background:#fff}
}
"""
JS = r"""
const BY=__BYID__; let CUR=null, CURCUT='';
const REGIMES=[['All-time',''],['Nov 2021','2021-11-01'],['Apr 2023','2023-04-01'],['Oct 30 2023','2023-10-30'],['Nov Election 2024','2024-11-05'],['Tariff Apr 2025','2025-04-01'],['Iran Mar 2026','2026-03-01']];
function selHtml(id,cb){return '<select class="wksel" id="'+id+'" onchange="'+cb+'">'+REGIMES.map(function(r){return '<option value="'+r[1]+'">'+r[0]+'</option>';}).join('')+'</select>';}
function pctile(a,p){a=a.filter(v=>v!=null).sort((x,y)=>x-y);if(!a.length)return null;const idx=(a.length-1)*p,lo=Math.floor(idx),hi=Math.ceil(idx);return lo===hi?a[lo]:a[lo]+(a[hi]-a[lo])*(idx-lo);}
const REGLABEL={'':'all-time','2021-11-01':'Nov 2021','2023-04-01':'Apr 2023','2023-10-30':'Oct 30 2023','2024-11-05':'Nov Election 2024','2025-04-01':'Tariff Apr 2025','2026-03-01':'Iran Mar 2026'};
function regimeRead(d,cut){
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
 if(!r||!r.n)return '<div class="rgv">No analog weeks in this window - widen the lookback to read the regime.</div>';
 const dc=r.effDir==='long'?'#1B7A43':'#B22222', sm=r.n<6?' <span class="rgsm">&middot; thin (n&lt;6)</span>':'';
 return '<div class="rgv'+(r.flips?' flip':'')+'"><b>Since '+r.reg+'</b> (n='+r.n+', ~'+r.h+'w): median <b>'+(r.effMed>=0?'+':'')+r.effMed+'%</b> &middot; '+r.effWin+'% win &rarr; '
  +'<span style="color:'+dc+';font-weight:800">'+r.effDir.toUpperCase()+'</span> &middot; '+r.struct
  +(r.flips?' <span class="rgflip">&#9888; inverts vs all-time '+r.nominal.toUpperCase()+'</span>':'')+sm+'</div>';
}
function draw(divId,d,cut){
 const rows=d.paths.filter(function(r){return !cut||r[0]>=cut;});
 const el=document.getElementById(divId); if(!el)return 0;
 if(!rows.length){el.innerHTML='<div style="color:#9a9486;font-style:italic;text-align:center;padding:56px 10px">No analog weeks in this window — widen the lookback.</div>';return 0;}
 const cols=rows.map(function(r){return r.slice(1);}),wkp=[0].concat(d.wkp),med=[0],p25=[0],p75=[0];
 for(let j=0;j<d.wkp.length;j++){const col=cols.map(function(r){return r[j];}).filter(v=>v!=null);med.push(pctile(col,0.5));p25.push(pctile(col,0.25));p75.push(pctile(col,0.75));}
 const band={x:wkp.concat(wkp.slice().reverse()),y:p75.concat(p25.slice().reverse()),fill:'toself',fillcolor:'rgba(122,46,122,0.12)',line:{width:0},hoverinfo:'skip',showlegend:false};
 const strands=cols.slice(0,40).map(function(r){return {x:wkp,y:[0].concat(r.map(v=>v==null?null:v)),mode:'lines',line:{width:1,color:'rgba(122,46,122,0.16)'},hoverinfo:'skip',showlegend:false};});
 const medln={x:wkp,y:med,mode:'lines+markers',line:{width:3,color:'#7A2E7A'},marker:{size:5},name:'median',hovertemplate:'wk %{x}: %{y:+.1f}%<extra></extra>'};
 Plotly.newPlot(divId,[band].concat(strands,[medln]),{margin:{l:44,r:12,t:10,b:34},font:{family:'Georgia',size:12},xaxis:{title:'weeks forward',tickvals:wkp,gridcolor:'#eee6d8',zeroline:false},yaxis:{title:'return %',gridcolor:'#eee6d8',zeroline:true,zerolinecolor:'#c9c2b2',ticksuffix:'%'},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
 return rows.length;
}
function openIdea(k){
 const d=BY[k];if(!d)return;CUR=k;
 document.querySelectorAll('.wkc').forEach(function(e){e.classList.toggle('on',e.dataset.k===k);});
 document.getElementById('detail').innerHTML='<div class="brf">'+d.brief+'</div>'
  +'<div class="brfk">Forward-return study · <span id="wknlab"></span></div>'
  +'<div class="wkctl"><span class="wklab2">Regime since</span>'+selHtml('wksel','onReg(this.value)')+'<button class="wkbtn" onclick="popOut()">Pop out / print &#8599;</button></div>'
  +'<div id="rgvbox"></div>'
  +'<div id="wkchart"></div>';
 document.getElementById('wksel').value=CURCUT;
 const n=draw('wkchart',d,CURCUT);document.getElementById('wknlab').textContent=n+' prior weekly analogs';
 document.getElementById('rgvbox').innerHTML=verdictHtml(regimeRead(d,CURCUT));
}
function onReg(v){CURCUT=v;if(!CUR)return;const n=draw('wkchart',BY[CUR],v);const lb=document.getElementById('wknlab');if(lb)lb.textContent=n+' prior weekly analogs';var b=document.getElementById('rgvbox');if(b)b.innerHTML=verdictHtml(regimeRead(BY[CUR],v));}
function popOut(){
 if(!CUR)return;const d=BY[CUR];
 document.getElementById('wkmttl').textContent=(d.t||CUR)+(d.lead?' · '+d.lead:'');
 document.getElementById('wkmov').style.display='flex';
 const ms=document.getElementById('wkmsel');if(ms)ms.value=CURCUT;
 const n=draw('wkmchart',d,CURCUT);document.getElementById('wkmsub').textContent=n+' prior weekly analogs · direction-adjusted forward returns';
 document.getElementById('rgvboxm').innerHTML=verdictHtml(regimeRead(d,CURCUT));
}
function wkmReg(v){CURCUT=v;const d=BY[CUR];const s=document.getElementById('wksel');if(s)s.value=v;
 const n=draw('wkmchart',d,v);document.getElementById('wkmsub').textContent=n+' prior weekly analogs · direction-adjusted forward returns';
 const nn=draw('wkchart',d,v);const lb=document.getElementById('wknlab');if(lb)lb.textContent=nn+' prior weekly analogs';
 var vh=verdictHtml(regimeRead(d,v));var b1=document.getElementById('rgvbox');if(b1)b1.innerHTML=vh;var b2=document.getElementById('rgvboxm');if(b2)b2.innerHTML=vh;}
function wkClose(){document.getElementById('wkmov').style.display='none';}
function wkPrint(){document.body.classList.add('wkprint');window.print();setTimeout(function(){document.body.classList.remove('wkprint');},400);}
window.addEventListener('load',function(){var h=document.getElementById('wkmselhost');if(h)h.innerHTML=selHtml('wkmsel','wkmReg(this.value)');const f=document.querySelector('.wkc');if(f)openIdea(f.dataset.k);});
""".replace("__BYID__", json.dumps(BYID, separators=(",", ":")))

body = (f'<div class="wrap"><style>{CSS}</style>'
        f'<p class="intro"><b>Weekly Ideas — the same reversal/trend family, read on the full weekly candle.</b> '
        f'For the week ending <b>{week_end.strftime("%b %d, %Y")}</b>, each name that printed a weekly hammer, star, reversal, '
        f'open-&amp;-go or 4%/10% intra-week reversal is run through its own <b>weekly</b> forward-return history. '
        f'Ranked by edge; click any idea for its brief and the forward-return study.</p>'
        f'<div class="grid"><div class="list">{cards}</div>'
        f'<div class="detail" id="detail"><div class="dempty">Select an idea for its brief and forward-return study.</div></div></div>'
        f'</div>'
        '<div class="wkmov" id="wkmov" onclick="if(event.target===this)wkClose()"><div class="wkmbox">'
        '<div class="wkmhead"><div>'
        '<div style="font-size:11px;font-weight:800;letter-spacing:.5px;color:#7A2E7A;text-transform:uppercase">AlphaQuery &middot; Weekly forward-return study</div>'
        '<div style="font-size:19px;font-weight:800;color:#26241f" id="wkmttl">&mdash;</div>'
        '<div style="font-size:12px;color:#8a8577" id="wkmsub"></div></div>'
        '<div class="wkmact" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">'
        '<span style="font-size:11px;color:#8a8577">Regime since</span><span id="wkmselhost"></span>'
        '<button class="wkbtn" onclick="wkPrint()">Print</button><button class="wkmx" onclick="wkClose()">&times;</button></div></div>'
        '<div id="rgvboxm"></div>'
        '<div id="wkmchart"></div>'
        '<div style="font-size:11px;color:#9a9486;margin-top:10px;border-top:1px solid #eee6d8;padding-top:8px">Median (bold) with the p25&ndash;p75 band and up to 40 direction-adjusted analog paths. Educational &mdash; not investment advice.</div>'
        '</div></div>'
        f'<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script><script>{JS}</script>')

page = ("<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Weekly Ideas · Alpha Query</title>"
        "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap'>"
        "</head><body>"
        + _aq_chrome_header("Weekly Ideas", "Weekly-bar reversal/trend signals with forward-return studies · " + _fmt_stamp())
        + _build_research_nav_html("TRADING IDEAS", "🗓 Weekly Ideas")
        + body + _aq_chrome_footer("Weekly Ideas · week ending " + week_end.strftime("%b %d, %Y")) + "</body></html>")
(WEB / "weekly_testing.html").write_text(page, encoding="utf-8")
print(f"weekly_testing.html: {len(top)} ideas, week ending {week_end.date()}")
