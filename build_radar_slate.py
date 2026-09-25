"""Build web/data/radar_slate.json (the AQI Radar) from the nightly scanner outputs.

Sources (all refreshed by run_daily.bat):
  singles      <- dt_ideas.json             (Daily Testing, equities)
  commodities  <- dt_ideas_commodities.json (Daily Testing, commodities)
  etfs, ratios <- storm50.json              (STORM rigor board, deduped/verdicted)
  screener     <- spread_screen.json        (pairs_study most-stretched pairs)

Radar renderer (aqi_trading.py rslate loader) expects:
  singles/etfs/commodities: {sym, side, odds, med, dur, basis}  (+ tk for commodities)
  ratios:                   {sym, trade, odds, med, dur, basis}
  screener:                 {sym, zc, verdict, dir, d65}
"""
import json
from pathlib import Path
from datetime import datetime

WEB = Path(__file__).resolve().parent / "web"
D = WEB / "data"

def load(name, default=None):
    p = D / name
    if not p.exists():
        return default
    return json.loads(p.read_text(encoding="utf-8"))

COMMOD_NAME = {
    "CL=F": "Crude Oil", "HO=F": "Heating Oil", "RB=F": "RBOB Gas", "NG=F": "Natural Gas",
    "BZ=F": "Brent", "GC=F": "Gold", "SI=F": "Silver", "PL=F": "Platinum", "PA=F": "Palladium",
    "HG=F": "Copper", "CC=F": "Cocoa", "CT=F": "Cotton", "KC=F": "Coffee", "SB=F": "Sugar",
    "ZC=F": "Corn", "ZS=F": "Soybeans", "ZL=F": "Soybean Oil", "ZW=F": "Wheat", "ZM=F": "Soybean Meal",
    "HE=F": "Lean Hogs", "LE=F": "Live Cattle", "GF=F": "Feeder Cattle", "OJ=F": "Orange Juice",
}

EQ_BASE, NEU_BASE = 61, 50      # equity secular-drift base vs neutral (commodities/ratios don't drift) — see methodology_long_bias
def edge_of(odds, base):
    return (odds - base) if (odds is not None and base is not None) else None
def by_edge(rows):
    rows.sort(key=lambda x: -(x.get("edge") if x.get("edge") is not None else -999)); return rows

def clean(s):
    """strip html entities/emoji the scanners embed in text fields."""
    if not s:
        return ""
    for a, b in (("&ndash;", "-"), ("&mdash;", " - "), ("&amp;", "&")):
        s = s.replace(a, b)
    return "".join(c for c in s if ord(c) < 0x2500).strip()

def dur_for(fav_w, fav_m):
    """STORM rows have no explicit horizon; lean on whichever window is stronger."""
    fw, fm = fav_w or 0, fav_m or 0
    return "~2 weeks" if fw >= fm else "~1 month"

# ── singles: Daily Testing equities ──────────────────────────────────────────
dt = load("dt_ideas.json", {"ideas": []})
singles = []
for i in dt.get("ideas", []):
    b = i.get("base_favw", EQ_BASE)
    singles.append({
        "sym": i["t"], "side": i["dir"].upper(),
        "odds": i.get("favw"), "med": i.get("favm"), "base": b,
        "edge": i.get("edge", edge_of(i.get("favw"), b)),
        "dur": i.get("dur", ""), "basis": clean(i.get("struct") or i.get("lead")),
    })
singles = by_edge(singles)[:16]

# ── commodities: Daily Testing commodities ───────────────────────────────────
dtc = load("dt_ideas_commodities.json", {"ideas": []})
commodities = []
for i in dtc.get("ideas", []):
    tk = i["t"]; b = i.get("base_favw", NEU_BASE)
    commodities.append({
        "sym": COMMOD_NAME.get(tk, tk.replace("=F", "")), "tk": tk, "side": i["dir"].upper(),
        "odds": i.get("favw"), "med": i.get("favm"), "base": b, "edge": i.get("edge", edge_of(i.get("favw"), b)),
        "dur": i.get("dur", ""), "basis": clean(i.get("struct") or i.get("lead")),
    })
commodities = by_edge(commodities)

# ── etfs + ratios: STORM50 rigor board (drop CUT verdicts) ───────────────────
storm = load("storm50.json", [])
etfs, ratios = [], []
for i in storm:
    if i.get("verdict") == "CUT":
        continue
    cls = i.get("cls")
    if cls == "ETF":
        etfs.append({
            "sym": i["inst"], "side": i["trade"].upper(),
            "odds": i.get("fav_w"), "med": i.get("fav_m"), "base": EQ_BASE, "edge": edge_of(i.get("fav_w"), EQ_BASE),
            "dur": dur_for(i.get("fav_w"), i.get("fav_m")),
            "basis": f"STORM {i['verdict']} #{i['rank']} - {clean(i.get('signal'))}",
        })
    elif cls == "Ratio":
        ratios.append({
            "sym": i["inst"], "trade": i["trade"],
            "odds": i.get("fav_w"), "med": i.get("fav_m"), "base": NEU_BASE, "edge": edge_of(i.get("fav_w"), NEU_BASE),
            "dur": dur_for(i.get("fav_w"), i.get("fav_m")),
            "basis": f"STORM {i['verdict']} #{i['rank']} - {clean(i.get('signal'))}",
        })
etfs = by_edge(etfs); ratios = by_edge(ratios)

# ── weekly ideas: weekly-bar signals (weekly_testing.py) ─────────────────────
wki = load("dt_ideas_weekly.json", {"ideas": []})
weekly = []
for i in wki.get("ideas", []):
    b = i.get("base_favw", EQ_BASE)
    weekly.append({"sym": i["t"], "side": i["dir"].upper(), "odds": i.get("favw"), "med": i.get("favm"),
                   "base": b, "edge": edge_of(i.get("favw"), b),
                   "dur": i.get("dur", ""), "basis": clean(i.get("lead")), "struct": clean(i.get("struct"))})
weekly = by_edge(weekly)[:16]
week_end = wki.get("week_end", "")

# ── weekly spreads: commodities + ratio pairs on the weekly candle (weekly_spreads.py) ──
wks = load("dt_ideas_weekly_spreads.json", {"commodities": [], "ratios": []})
weekly_spreads = []
for grp, key in (("Commodity", "commodities"), ("Ratio", "ratios")):
    for i in wks.get(key, []):
        b = i.get("base_favw", NEU_BASE)
        weekly_spreads.append({"sym": i.get("name", i.get("t")), "side": i["dir"].upper(),
                               "odds": i.get("favw"), "med": i.get("favm"), "base": b, "edge": edge_of(i.get("favw"), b),
                               "dur": i.get("dur", ""),
                               "basis": clean(i.get("lead")), "struct": clean(i.get("struct")), "grp": grp})
weekly_spreads = by_edge(weekly_spreads)

# ── ensemble: the daily top-25 edge-ranked consensus board (ensemble.py) ─────
SRC_LBL = {"portal": "Trigger Portal", "movers": "Large Movers", "hilo": "High/Low Breaks",
           "touch": "65d Touch", "outrev": "Outside Reversal", "rangeclose": "Range-Close",
           "outrevday": "Outside-Day", "revtrend": "Reversal+Trend", "soybean": "Soybean STORM"}
ens = load("ensemble25.json", [])
ensemble = []
for i in ens:
    ensemble.append({
        "sym": i["inst"], "side": i["trade"].upper(), "rank": i.get("rank"),
        "odds": i.get("fav_w"), "med": i.get("fav_m"), "base": i.get("base"),
        "edge": i.get("edge"), "k": i.get("k", 1), "score": i.get("score"),
        "srcs": [SRC_LBL.get(s, s) for s in (i.get("srcs") or [])],
        "dur": "~1 month",
        "basis": f"Ensemble #{i.get('rank')} - {clean(i.get('signal'))}",
        "href": f"https://alphaquery-research.pages.dev/ensemble25.html#e{i.get('rank')}",
    })
# already ranked by score in ensemble.py; keep that order

# ── screener: pairs_study stretched pairs — ALL of them (Brad: include all ratio spreads) ──
scr = load("spread_screen.json", {"rows": []})
screener = scr.get("rows", [])

# ── stretch extremes: held positions at multi-MA stretch (stretch_book.py) ──
stb = load("stretch_book.json", {"ideas": [], "watch": []})
stretch = []
for i in stb.get("ideas", []):
    ml = " · ".join(f"{l['ma']}d {l['dist']:+.1f}% ({l['pct']:.0f}p)" for l in i.get("legs", []))
    stretch.append({"sym": i["sym"], "revert": i["revert"].upper(), "tier": i.get("tier", ""),
                    "held": i.get("held", ""), "n": i.get("n_extreme", 0), "ml": ml,
                    "basis": clean(i.get("note", "")), "align": clean(i.get("align", ""))})
stretch_watch = []
for w in stb.get("watch", []):
    ml = " · ".join(f"{l['ma']}d {l['dist']:+.1f}% ({l['pct']:.0f}p)" for l in w.get("legs", []))
    stretch_watch.append({"sym": w["sym"], "top": w.get("top"), "ml": ml})
stretch_asof = stb.get("asof", "")

asof = dt.get("asof", "") or scr.get("asof", "")
try:
    asof_lbl = datetime.fromisoformat(str(asof).split(" ")[0]).strftime("%b %-d, %Y")
except Exception:
    asof_lbl = str(asof)[:10]

t15 = load("testing15.json", {}) or {}                      # the 15 best across ALL testing buckets (testing15.py)
bt = load("best_trades.json", {}) or {}                      # the trade-type engine: best STRUCTURE per funnel idea (trade_types.py)
# DEPLOYABLE view (Brad 2026-09-23): the cards show what the desk would actually place under bt_rules - naked shorts swapped for
# their spreads, neutral / naked-vol and wrong-way structures marked skipped, held names marked held - not the engine's raw pick.
from bt_rules import deployable
_held = {p["ticker"] for p in (load("option_positions.json", []) or [])
         if not p.get("closed") and ((p.get("contracts") if p.get("contracts") is not None else p.get("shares")) or 0)}
best_trades = []
for i, r in enumerate(deployable(bt.get("board", []), _held)[:15], 1):
    x = r["s"] or r["raw"] or {}
    best_trades.append({"rank": i, "tk": r["tk"], "dir": r["dir"], "edge": r["idea"]["edge"], "anchor": r["idea"]["anchor"], "dur": r["idea"]["dur"],
                        "status": r["status"], "reason": r["reason"], "conv": r["conv"], "raw_name": (r["raw"] or {}).get("name", ""),
                        "name": x.get("name", ""), "kind": x.get("kind", ""), "defined": x.get("defined", True), "legs": x.get("legs", []), "exp": r["exp"],
                        "pop": x.get("pop", 0), "ev_pct": x.get("ev_pct", 0), "p5": x.get("p5", 0), "g": x.get("g", 0), "kelly": x.get("kelly", 0)})
slate = {
    "generated": f"Daily Testing + STORM Rigor + Spread Lab - {asof_lbl} close",
    "best_trades": best_trades, "best_trades_gen": bt.get("generated", ""),
    "testing15": t15.get("picks", []), "testing15_meta": {k: t15.get(k) for k in ("generated", "pooled", "eligible", "conflicts", "held", "rule")},
    "ensemble": ensemble,
    "singles": singles, "etfs": etfs, "commodities": commodities,
    "ratios": ratios, "screener": screener,
    "weekly": weekly, "weekly_spreads": weekly_spreads, "week_end": week_end,
    "stretch": stretch, "stretch_watch": stretch_watch, "stretch_asof": stretch_asof,
}
(D / "radar_slate.json").write_text(json.dumps(slate, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"radar_slate.json: {len(ensemble)} ensemble | {len(singles)} singles | {len(etfs)} etfs | "
      f"{len(commodities)} commodities | {len(ratios)} ratios | {len(screener)} screener | "
      f"{len(weekly)} weekly | {len(weekly_spreads)} weekly-spreads (wk {week_end})  ({asof_lbl})")
