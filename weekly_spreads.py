"""weekly_spreads.py — Weekly Spreads & Commodities (the ratio-pair + commodity twist on Weekly Ideas).

Runs the SAME weekly-bar reversal/trend family + forward-return study as weekly_testing.py, but on two
non-equity universes and writes ONE research page with two sections:
  • COMMODITIES  — the 20 =F futures (energy/metals/grains/softs/meats), real weekly OHLC (yfinance).
  • RATIO SPREADS — every A/B pair from pairs_study.load_pairs(); the daily A/B close ratio is resampled
    to weekly OHLC (close-based candle) and scanned like any instrument.

Writes web/data/dt_ideas_weekly_spreads.json + web/weekly_spreads.html. Run weekly (Saturday) after the
week settles. Mirrors weekly_testing.py's page (clickable briefs + Plotly forward-return chart).
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd
from datetime import datetime as _dt, time as _tm
def _week_done(fri):   # 2026-11-29 (Brad: fix both weekly pages): a W-FRI week counts only after its Friday 17:00 ET (machine clock = ET; futures settle by then).
    return _dt.now() >= _dt.combine(fri.date(), _tm(17, 0))   # A Thursday-night build used to judge the week in progress (RB=F "weekly hammer" Nov 27 was not one at the close)
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

sys.path.insert(0, str(Path(__file__).parent))
import math
import tw_model as TWM                   # HOUSE TEST (Brad 2026-11-29: 'yes put weekly spreads on the house test'): time-weighted 10/8/6/1, weighted base, +5 pts & p < 0.10 on eff. n
import payoff_route as PR               # size-of-move second route, LEDGER ONLY (Brad 2026-11-29)
PR_C = {"future": PR.Collector("wks_c", "Weekly Spreads - commodities"), "ratio": PR.Collector("wks_r", "Weekly Spreads - ratios")}
EDGE_MIN, P_MAX = TWM.EDGE_MIN, TWM.P_MAX
from export_dashboard import (_build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp)
from pairs_study import load_pairs

WEB = Path(__file__).parent / "web"
HZ = [1, 2, 3, 4]
DUR = {1: "~1 week", 2: "~2 weeks", 3: "~3 weeks", 4: "~1 month"}
WK_PATHS = [1, 2, 3, 4, 6, 8]
GRN, RED = "#1B7A43", "#B22222"

_CMDTY = {"CL": "WTI Crude", "NG": "Nat Gas", "RB": "RBOB Gasoline", "HO": "Heating Oil", "GC": "Gold",
          "SI": "Silver", "HG": "Copper", "PL": "Platinum", "PA": "Palladium", "ZC": "Corn", "ZW": "Wheat",
          "ZS": "Soybeans", "ZL": "Soybean Oil", "ZM": "Soybean Meal", "KC": "Coffee", "SB": "Sugar",
          "CT": "Cotton", "CC": "Cocoa", "LE": "Live Cattle", "HE": "Lean Hogs"}
_CSEC = {**{k: "Energy" for k in ("CL", "NG", "RB", "HO")}, **{k: "Metals" for k in ("GC", "SI", "HG", "PL", "PA")},
         **{k: "Grains" for k in ("ZC", "ZW", "ZS", "ZL", "ZM")}, **{k: "Softs" for k in ("KC", "SB", "CT", "CC")},
         **{k: "Meats" for k in ("LE", "HE")}}

CATS = {
    "hammer":  ("Weekly Hammer",   "long",  lambda m: m["lexc"] < 0 and m["clr"] >= 0.60),
    "star":    ("Weekly Star",      "short", lambda m: m["hexc"] > 0 and m["clr"] <= 0.40),
    "rev_bull":("Weekly Reversal",  "long",  lambda m: m["lexc"] <= -5 and m["clr"] >= 0.85 and m["net"] > 0),
    "rev_bear":("Weekly Reversal",  "short", lambda m: m["hexc"] >= 5 and m["clr"] <= 0.15 and m["net"] < 0),
    "tf_bull": ("4%/10% Reversal",   "long",  lambda m: m["net"] >= 4 and (m["net"] - m["lexc"]) >= 10),
    "tf_bear": ("4%/10% Reversal",   "short", lambda m: m["net"] <= -4 and (m["hexc"] - m["net"]) >= 10),
}


def _metrics(o, h, l, c, pc):
    rng = h - l
    if rng <= 0 or pc <= 0 or not np.isfinite([o, h, l, c, pc]).all():
        return None
    return {"clr": (c - l) / rng, "lexc": (l - pc) / pc * 100, "hexc": (h - pc) / pc * 100,
            "net": (c - pc) / pc * 100}


def study(cw, hw, lw, cat, inst=None, unit="future"):
    """Weekly forward-return study on the HOUSE MODEL (Brad 2026-11-29; was unweighted with no test - favw >= 50 and favm >= 0.4 only):
    every analog week time-weighted 10/8/6/1 (tw_model), win / median vs the line's own WEIGHTED weekly base, and the house truth test
    (edge >= +5 pts and one-sided p < 0.10 on the effective n) - the same rules as weekly_testing.study. The theme regime blend is dropped
    here as it was on Weekly Ideas: the time weights ARE the recency model, blending too would count it twice."""
    pc = cw.shift(1); rng = (hw - lw); clr = (cw - lw) / rng
    lexc = (lw - pc) / pc * 100; hexc = (hw - pc) / pc * 100; net = (cw - pc) / pc * 100
    masks = {"hammer": (lexc < 0) & (clr >= 0.60), "star": (hexc > 0) & (clr <= 0.40),
             "rev_bull": (lexc <= -5) & (clr >= 0.85) & (net > 0), "rev_bear": (hexc >= 5) & (clr <= 0.15) & (net < 0),
             "tf_bull": (net >= 4) & ((net - lexc) >= 10), "tf_bear": (net <= -4) & ((hexc - net) >= 10)}
    mask = masks.get(cat)
    if mask is None:
        return None
    long = CATS[cat][1] == "long"; sgn = 1 if long else -1
    vals = cw.values
    idx = [i for i in np.where(mask.values)[0] if i < len(vals) - 1]
    dts = [str(x.date()) for x in cw.index]
    best = None
    for k in HZ:
        ii = [i for i in idx if i + k < len(vals) and vals[i] > 0 and np.isfinite(vals[i + k])]
        raw_ = [(vals[i + k] / vals[i] - 1) * 100 for i in ii]
        if len(raw_) < 8:
            continue
        wts = [TWM.tw(dts[i]) for i in ii]
        favm, favw, p25, p75, neff = TWM.wstats(raw_, wts, sgn)
        uw = sum(1 for x in raw_ if x * sgn > 0) / len(raw_) * 100; um = float(np.median([x * sgn for x in raw_]))   # unweighted, reference
        jj = [i for i in range(len(vals) - k) if vals[i] > 0 and np.isfinite(vals[i + k])]
        if not jj:
            continue
        _bv = [(vals[i + k] / vals[i] - 1) * 100 for i in jj]
        bfm, bfw, _, _, _ = TWM.wstats(_bv, [TWM.tw(dts[i]) for i in jj], sgn)
        ok, edge, _p = TWM.truth(favw, bfw, neff)
        if favm < 0.4 or favw < 50 or not ok:
            if inst is not None and favm > 0 and round(favw) >= round(bfw):   # failed the odds test: the size question (ledger only); horizons in sessions
                PR_C[unit].add(inst, CATS[cat][1], 5 * k, CATS[cat][0], PR.route(list(zip([dts[i] for i in ii], raw_)), list(zip([dts[i] for i in jj], _bv)), sgn,
                                                                         gap=0, seed=f"wks|{inst}|{cat}|{k}|{len(raw_)}"), px=round(float(vals[-1]), 4))
            continue
        esc = abs(favm) * (favw - bfw) / 10         # ranked by the edge over base (10 pts = 1) x median, as Weekly Ideas
        if best is None or esc > best["esc"]:
            best = {"h": k, "favw": round(favw), "favw_x": round(favw, 2), "favm": round(favm, 2), "n": len(raw_),
                    "neff": round(neff, 1), "pval": round(_p, 3), "edge": edge, "dur": DUR[k], "esc": round(esc, 2),
                    "p25": round(float(p25), 1), "p75": round(float(p75), 1),
                    "base_favw": round(bfw), "base_favm": round(bfm, 2), "uw_favw": round(uw), "uw_favm": round(um, 2), "blend": None,
                    "focus": TWM.focus(list(zip([dts[i] for i in ii], raw_)), list(zip([dts[i] for i in jj], _bv)), sgn)}
    if best is None:
        return None
    paths = []
    for i in idx:
        row = [str(cw.index[i].date())]
        for kk in WK_PATHS:
            row.append(round((vals[i + kk] / vals[i] - 1) * 100 * sgn, 1) if i + kk < len(vals) and vals[i] > 0 and np.isfinite(vals[i + kk]) else None)
        paths.append(row)
    best["paths"] = paths
    return best

def build_brief(name, direction, cls, lead, b, struct, week_lbl, unit="return"):
    L = direction == "long"; winw = "moved in favour" if L else "moved in favour"
    favw, favm, n, h = b["favw"], b["favm"], b["n"], b["h"]
    edge = favw - b["base_favw"]; adverse = b["p25"] if L else b["p75"]
    small = ' <b>Small sample</b> (n&lt;15) — directional, not precise.' if n < 15 else ""
    return (
      f'<div class="brfh"><b>{name}</b> <span class="bcl">{cls}</span> &middot; '
      f'<span style="color:{GRN if L else RED};font-weight:800">{"LONG" if L else "SHORT"}</span> &middot; {struct}</div>'
      f'<div class="brfk">Why it registers</div>'
      f'<p>{name} printed a <b>{lead}</b> on the <b>{week_lbl}</b> weekly candle. In {n} prior weekly instances of this '
      f'setup, the {unit} ran in the trade&rsquo;s favour <b>{favw}%</b> of the time over ~{h} week(s) with a '
      f'<b>{"+" if favm>=0 else ""}{favm}%</b> median — a <b>{"+" if edge>=0 else ""}{edge:.0f} pt</b> lift over its {b["base_favw"]}% weekly base rate.</p>'
      f'<p style="font-size:12.5px;color:#6b665a"><b>House test passed</b>: time-weighted ({TWM.TW_LABEL}), edge &ge; +{EDGE_MIN} pts over the weighted base with '
      f'one-sided p {b.get("pval", 0):.3f} &lt; {P_MAX:.2f} on the effective n {b.get("neff", n):g}. Unweighted, all history: {b.get("uw_favw")}% / {b.get("uw_favm", 0):+.2f}%.</p>'
      f'<div class="brfk">The evidence</div>'
      f'<p>Forward ~{h} week(s): median <b>{"+" if favm>=0 else ""}{favm}%</b>, win <b>{favw}%</b> vs a {b["base_favw"]}% '
      f'base. Middle-half of outcomes: <b>{b["p25"]:+.1f}%</b> to <b>{b["p75"]:+.1f}%</b>.</p>'
      f'<div class="brfk">The trade</div>'
      f'<p><b>{struct}</b> — expected hold <b>{b["dur"]}</b>. Target ~{"+" if favm>=0 else ""}{favm}%; a <b>{adverse:+.1f}%</b> '
      f'move against the setup (its typical adverse tail) is the fail line.</p>'
      f'<div class="brfcav">Weekly base rates are odds, not promises; measured on this line&rsquo;s own weekly analogs.{small} Regimes change.</div>'
    )


def scan(Ow, Hw, Lw, Cw, week_end, cls_map, name_map, struct_fn, unit):
    """Run the weekly pattern family + forward study over the columns of the weekly OHLC frames."""
    out = []
    for t in Cw.columns:
        cw = Cw[t].dropna()
        if len(cw) < 60 or week_end not in cw.index:
            continue
        hw, lw, ow = Hw[t].reindex(cw.index), Lw[t].reindex(cw.index), Ow[t].reindex(cw.index)
        i = cw.index.get_loc(week_end)
        if i < 1:
            continue
        m = _metrics(float(ow.iloc[i]), float(hw.iloc[i]), float(lw.iloc[i]), float(cw.iloc[i]), float(cw.iloc[i - 1]))
        if m is None:
            continue
        hits = [c for c, (lbl, d, pred) in CATS.items() if pred(m)]
        if not hits:
            continue
        best = None
        for cat in hits:
            st = study(cw, hw, lw, cat, inst=t, unit=unit)
            if st and (best is None or st["esc"] > best["esc"]):
                best = {**st, "cat": cat}
        if not best:
            continue
        lbl, direction, _ = CATS[best["cat"]]
        name = name_map.get(t, t)
        struct = struct_fn(t, direction, best)
        struct_l = struct_fn(t, "long", best); struct_s = struct_fn(t, "short", best)   # both regime expressions
        wk_lbl = week_end.strftime("%b %d, %Y")
        key = f"{t}|{direction}"
        out.append({"t": t, "name": name, "dir": direction, "cls": cls_map.get(t, ""), "lead": lbl,
                    "favm": best["favm"], "favw": best["favw"], "n": best["n"], "dur": best["dur"], "h": best["h"],
                    "rank": best["esc"], "esc": best["esc"], "struct": struct, "struct_l": struct_l, "struct_s": struct_s,
                    "p25": best["p25"], "p75": best["p75"], "base_favw": best["base_favw"], "key": key, "blend": best.get("blend"),
                    "brief": build_brief(name, direction, cls_map.get(t, ""), lbl, best, struct, wk_lbl, unit),
                    "paths": best["paths"]})
    out.sort(key=lambda x: -x["rank"])
    return out


def weekly_ohlc(H, L, C, O, last):
    Hw = H.resample("W-FRI").max(); Lw = L.resample("W-FRI").min()
    Cw = C.resample("W-FRI").last(); Ow = O.resample("W-FRI").first()
    while len(Cw) and (Cw.index[-1].date() > last.date() or not _week_done(Cw.index[-1])):
        Hw, Lw, Cw, Ow = Hw.iloc[:-1], Lw.iloc[:-1], Cw.iloc[:-1], Ow.iloc[:-1]
    return Ow, Hw, Lw, Cw


def dl(tickers):
    frames = {}
    for i in range(0, len(tickers), 10):
        ch = tickers[i:i + 10]
        df = yf.download(ch, period="6y", auto_adjust=True, progress=False, threads=True)
        for fld in ("Open", "High", "Low", "Close"):
            sub = df[fld]
            if isinstance(sub, pd.Series):
                sub = sub.to_frame(ch[0])
            frames.setdefault(fld, []).append(sub)
    return {f: pd.concat(frames[f], axis=1) for f in frames}


# ── COMMODITIES ──────────────────────────────────────────────────────────────
print("Weekly Spreads · fetching commodities…")
_ctk = [f"{r}=F" for r in _CMDTY]
cd = dl(_ctk)
cH, cL, cC, cO = cd["High"], cd["Low"], cd["Close"], cd["Open"]
_last = cC.dropna(how="all").index[-1]
cOw, cHw, cLw, cCw = weekly_ohlc(cH, cL, cC, cO, _last)
week_end = cCw.index[-1]
_cname = {f"{r}=F": n for r, n in _CMDTY.items()}
_ccls = {f"{r}=F": _CSEC[r] for r in _CMDTY}
def _cstruct(t, d, b):
    hv = True  # commodities are convex; prefer defined-risk option spreads on the future
    return ("Long call spread / long future" if d == "long" else "Long put spread / short future")
commod = scan(cOw, cHw, cLw, cCw, week_end, _ccls, _cname, _cstruct, "future")
print(f"  commodities: {len(commod)} weekly ideas (week ending {week_end.date()})")

# ── RATIO SPREADS ────────────────────────────────────────────────────────────
print("Weekly Spreads · fetching ratio legs…")
PAIRS = load_pairs()
legs = sorted({s for a, b, *_ in PAIRS for s in (a, b) if not s.startswith("^")})   # drop untradeable index legs
rd = dl(legs)
rC = rd["Close"]
rOh = {}; rHh = {}; rLh = {}; rCh = {}
rcls = {}; rname = {}; rdir_pair = {}
for a, b, label, group in PAIRS:
    if a.startswith("^") or b.startswith("^"):
        continue                          # skip untradeable index legs (^VIX, ^MOVE, ^OVX, ^VXN, …); futures (=F) stay
    if a not in rC.columns or b not in rC.columns:
        continue
    ratio = (rC[a] / rC[b]).dropna()
    if len(ratio) < 400:
        continue
    tk = f"{a}/{b}"
    # close-based weekly candle: O=first daily, H=max daily, L=min daily, C=last daily ratio in the week
    g = ratio.resample("W-FRI")
    rOh[tk] = g.first(); rHh[tk] = g.max(); rLh[tk] = g.min(); rCh[tk] = g.last()
    rcls[tk] = group; rname[tk] = f"{a}/{b}"; rdir_pair[tk] = (a, b)
rOw = pd.DataFrame(rOh); rHw = pd.DataFrame(rHh); rLw = pd.DataFrame(rLh); rCw = pd.DataFrame(rCh)
# align to the same completed week
while len(rCw) and (rCw.index[-1].date() > _last.date() or not _week_done(rCw.index[-1])):
    rOw, rHw, rLw, rCw = rOw.iloc[:-1], rHw.iloc[:-1], rLw.iloc[:-1], rCw.iloc[:-1]
r_week_end = rCw.index[-1] if len(rCw) else week_end
def _rstruct(tk, d, b):
    a, bb = rdir_pair[tk]
    return (f"Long {a} / short {bb} (buy the ratio)" if d == "long" else f"Short {a} / long {bb} (fade the ratio)")
ratios = scan(rOw, rHw, rLw, rCw, r_week_end, rcls, rname, _rstruct, "ratio")
print(f"  ratio spreads: {len(ratios)} weekly ideas (week ending {r_week_end.date()})")

commod_top, ratio_top = commod[:14], ratios[:14]

# ── data JSON (slim, for the Radar / reference) ──────────────────────────────
def _slim(rows):
    return [{k: v for k, v in r.items() if k not in ("brief", "paths")} for r in rows]
(WEB / "data" / "dt_ideas_weekly_spreads.json").write_text(
    json.dumps({"asof": str(week_end.date()), "week_end": week_end.strftime("%b %d, %Y"),
                "commodities": _slim(commod_top), "ratios": _slim(ratio_top)}, ensure_ascii=False, indent=1),
    encoding="utf-8")
print(f"dt_ideas_weekly_spreads.json: {len(commod_top)} commodities + {len(ratio_top)} ratios")
PR_C["future"].write(week_end.date(), listed=[x["key"] for x in commod])     # second route, ledger only
PR_C["ratio"].write(r_week_end.date(), listed=[x["key"] for x in ratios])

# ── research page (two sections, shared detail pane + forward chart) ──────────
BYID = {r["key"]: {"brief": r["brief"], "paths": r["paths"], "wkp": WK_PATHS, "n": r["n"],
                   "t": r["name"], "lead": r["lead"], "h": r["h"], "dir": r["dir"],
                   "struct_l": r["struct_l"], "struct_s": r["struct_s"]}
        for r in commod_top + ratio_top}
def _card(i, r):
    L = r["dir"] == "long"
    return (f'<div class="wkc" onclick="openIdea(\'{r["key"]}\')" data-k="{r["key"]}">'
            f'<div class="wkr">#{i}</div>'
            f'<div class="wkm"><span class="wkt">{r["name"]}</span> <span class="wkcl">{r["cls"]}</span>'
            f'<span class="wkd {"lg" if L else "sh"}">{"LONG" if L else "SHORT"}</span></div>'
            f'<div class="wkp">{r["lead"]}</div>'
            f'<div class="wks"><b>{r["favw"]}%</b> win · <b>{"+" if r["favm"]>=0 else ""}{r["favm"]}%</b> med · {r["dur"]}'
            f' <span class="wkn">n={r["n"]}</span></div>'
            f'<div class="wkst">{r["struct"]}</div></div>')
def _section(title, sub, rows):
    if not rows:
        return f'<div class="sech">{title}</div><div class="sece">No qualifying weekly signals this week.</div>'
    return (f'<div class="sech">{title} <span class="secn">{len(rows)}</span></div>'
            f'<div class="secsub">{sub}</div>' + "".join(_card(i + 1, r) for i, r in enumerate(rows)))
lists = _section("Commodities", "The 20 futures — weekly candles off the continuous contract.", commod_top) + \
        _section("Ratio Spreads", "Every A/B pair — the weekly candle of the price ratio.", ratio_top)

CSS = """
body{margin:0;background:#f4f1ea;color:#26241f;font:15px/1.55 Georgia,'Times New Roman',serif}
.wrap{max-width:1080px;margin:0 auto;padding:20px 18px 60px}
.intro{font-size:15.5px;color:#403c34;margin:12px 0 18px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}
@media(max-width:820px){.grid{grid-template-columns:1fr}}
.sech{font:700 13px Oswald,sans-serif;text-transform:uppercase;letter-spacing:.8px;color:#7A2E7A;margin:16px 0 2px;border-bottom:2px solid #e6d8ec;padding-bottom:4px}
.secn{color:#b7ae9d;font-size:11px}.secsub{font-size:12px;color:#8a8577;margin:2px 0 8px}.sece{font-size:12.5px;color:#9a9486;font-style:italic;margin:4px 0 10px}
.wkc{background:#fff;border:1px solid #e6e0d4;border-left:3px solid #7A2E7A;border-radius:9px;padding:10px 13px;margin-bottom:9px;cursor:pointer;transition:.12s}
.wkc:hover{border-left-color:#a371f7;box-shadow:0 2px 10px rgba(0,0,0,.06);transform:translateX(2px)}
.wkc.on{border-left-color:#a371f7;background:#faf7ff}
.wkr{float:right;font:700 12px Oswald,sans-serif;color:#b7ae9d}
.wkt{font:700 15px Oswald,sans-serif;letter-spacing:.5px}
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
        f'<p class="intro"><b>Weekly Spreads &amp; Commodities — the same reversal/trend family, read on the weekly candle of futures and price ratios.</b> '
        f'For the week ending <b>{week_end.strftime("%b %d, %Y")}</b>, each future and each A/B ratio that printed a weekly '
        f'hammer, star, reversal or 4%/10% intra-week reversal is run through its own <b>weekly</b> forward-return history. '
        f'Only ideas that pass the <b>house test</b> are listed: time-weighted analogs (2026 x10, Tariffs x8, Apr 2023 x6, earlier x1), '
        f'<b>+{EDGE_MIN} pts or more</b> over the line&rsquo;s weighted weekly base with one-sided <b>p &lt; {P_MAX:.2f}</b> on the effective n. '
        f'Ranked by edge; click any idea for its brief and the forward-return study.</p>'
        f'<div class="grid"><div class="list">{lists}</div>'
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
        "<title>Weekly Spreads &amp; Commodities · Alpha Query</title>"
        "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap'>"
        "</head><body>"
        + _aq_chrome_header("Weekly Spreads & Commodities", "Weekly-bar signals on futures & price ratios, with forward-return studies · " + _fmt_stamp())
        + _build_research_nav_html("TRADING IDEAS", "🧩 Weekly Spreads")
        + body + _aq_chrome_footer("Weekly Spreads & Commodities · week ending " + week_end.strftime("%b %d, %Y")) + "</body></html>")
(WEB / "weekly_spreads.html").write_text(page, encoding="utf-8")
print(f"weekly_spreads.html: {len(commod_top)} commodities + {len(ratio_top)} ratios, week ending {week_end.date()}")
