"""
testing15.py - the 15 BEST IDEAS ACROSS ALL TESTING, for the terminal Radar (Brad, 2026-09-21: "move the 15 best ideas from all
testing into radar").

Pools every Testing bucket exactly as the Testing Hub does (Daily Testing equities + commodities, Weekly Ideas, Weekly Spreads, Ensemble 25,
STORM 50, Gap-Open standouts, Reversal Band, Range-Close) into one (name, direction) grid, then ranks - "we do NOT manufacture an edge":

  ELIGIBLE   at least one bucket MEASURED a base rate (edge = win - base is otherwise unknowable), edge >= +5 pts, n >= 15, favourable median > 0
  EDGE       the EVIDENCE-WEIGHTED average across every bucket that measured one (sum edge_i*n_i / sum n_i) - no cherry-picking the
             flattering bucket, no arbitrary discard of a near-equal one; the sample shrink uses the largest single n (buckets overlap)
  SCORE      edge x n/(n+20) [sample shrink] x (1 + 0.15 x (k-1)) [k = buckets agreeing, capped at 4]
  EXCLUDED   names whose buckets disagree on direction (conflicts), and names already HELD in the same direction.
             Reversal Band / Gap standouts are standing lists of each name's history - they count only when they fired TODAY / are LIVE
  CLUSTERS   near-duplicates collapse to ONE slot: 60-session direction-adjusted daily returns correlated > 0.85 with a higher-ranked pick
             (five bond ETFs are one trade, not five); the siblings are listed on the card
Writes web/data/testing15.json -> build_radar_slate.py -> the Radar's top section. Runs after testing_hub.py (nightly Step 6).
"""
import json, re, sys, warnings
from datetime import datetime
from pathlib import Path
from collections import defaultdict
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="ascii", errors="replace")
D = Path(__file__).parent / "web" / "data"
N_PICK, MIN_EDGE, MIN_N, SHRINK_K, CONF_W, CORR_MAX = 15, 5.0, 15, 20, 0.15, 0.85

def load(name, dflt):
    try: return json.loads((D / name).read_text(encoding="utf-8"))
    except Exception: return dflt
def d_(t):
    t = str(t or "long").lower(); return "short" if t.startswith(("short", "sell", "fade")) else "long"
def cl(s): return re.sub(r"\s+", " ", "".join(c for c in str(s or "") if ord(c) < 128).replace("?", " ")).strip(" -")

B = {}   # key -> (title, href, ideas)
def rows_dt(rows): return [{"sym": r.get("t"), "dir": d_(r.get("dir")), "win": r.get("favw"), "base": r.get("base_favw"), "med": r.get("favm"), "n": r.get("n"),
                            "lead": cl(r.get("lead")), "dur": r.get("dur") or (f"~{r.get('h')}d" if r.get("h") else ""), "blend": r.get("blend")} for r in rows if r.get("t")]
j = load("dt_ideas.json", {}); B["dt"] = ("Daily Testing", "daily_testing.html", rows_dt(j.get("ideas", [])))
j = load("dt_ideas_commodities.json", {}); B["dtc"] = ("Daily Testing - commodities", "daily_testing_commodities.html", rows_dt(j.get("ideas", [])))
j = load("dt_ideas_weekly.json", {}); B["wk"] = ("Weekly Ideas", "weekly_testing.html", rows_dt(j.get("ideas", [])))
j = load("dt_ideas_weekly_spreads.json", {}); B["wks"] = ("Weekly Spreads", "weekly_spreads.html", rows_dt((j.get("commodities") or []) + (j.get("ratios") or [])))
j = load("dt_ideas_top5.json", {}); B["t5"] = ("Top-5 Days", "semi_top5.html", rows_dt(j.get("ideas", [])))
j = load("ensemble25.json", []) or []
B["ens"] = ("Ensemble 25", "ensemble25.html", [{"sym": r.get("inst"), "dir": d_(r.get("trade")), "win": r.get("fav_w"), "base": r.get("base"), "med": r.get("fav_m"),
            "n": r.get("n"), "lead": cl(r.get("signal")), "dur": "~21d", "blend": r.get("blend")} for r in j])
j = load("storm50.json", []) or []
B["s50"] = ("STORM 50", "storm50.html", [{"sym": r.get("inst"), "dir": d_(r.get("trade")), "win": r.get("fav_w"), "base": None, "med": r.get("fav_m"), "n": r.get("n"),
            "lead": cl(r.get("verdict")) + " " + cl(r.get("signal")), "dur": "~21d"} for r in j])
j = load("gap_regime.json", {}) or {}
B["gap"] = ("Gap-Open standouts", "gap_regime.html", [{"sym": r.get("tk"), "dir": "long", "win": r.get("win"), "base": None, "med": r.get("med"), "n": r.get("n"),
            "lead": f"gap {r.get('glabel', '')}", "dur": "10 sessions"} for r in j.get("standouts", []) if r.get("live")])
j = load("reversal_band.json", {}) or {}; rb = []
for gk, g in (j.get("groups") or {}).items():
    for r in (g.get("names") or []):
        if r.get("n") and r.get("win_abs") is not None and (r.get("last") or r.get("today")):     # only today's detections are signals
            rb.append({"sym": r.get("tk") or r.get("name"), "dir": "short", "win": r.get("win_abs"), "base": None, "med": r.get("med_abs"), "n": r.get("n"),
                       "lead": f"reversal band - {g.get('label', gk)}", "dur": f"{j.get('fwd', 10)} sessions"})
B["rev"] = ("Reversal Band", "reversal_band.html", rb)
j = load("cand_rangeclose.json", []) or []
B["rc"] = ("Range-Close Reversals", "range_close.html", [{"sym": r.get("inst"), "dir": d_(r.get("trade")), "win": r.get("w21"), "base": None, "med": r.get("m21"),
            "n": r.get("n"), "lead": cl(r.get("signal")), "dur": "~21d"} for r in j])

grid = defaultdict(dict)
for k, (_t, _h, ideas) in B.items():
    for i in ideas:
        s = str(i.get("sym") or "").upper().strip()
        if s and s != "NONE" and k not in grid[(s, i["dir"])]: grid[(s, i["dir"])][k] = i

held = {}
for p in load("option_positions.json", []) or []:
    if p.get("closed") or p.get("status") != "filled": continue
    held[str(p.get("ticker") or "").upper()] = "long" if p.get("side", "Long") == "Long" else "short"

def measured(d): return [x for x in d.values() if isinstance(x.get("win"), (int, float)) and isinstance(x.get("base"), (int, float)) and x.get("n")]
cands, conflicts, held_out, thin_out = [], [], [], []
for (s, dr), d in grid.items():
    ms = measured(d)
    if not ms: continue
    a = max(ms, key=lambda x: int(x.get("n") or 0))                   # the link target / lead text
    W = sum(int(x["n"]) for x in ms)
    wavg = lambda f: sum(float(f(x)) * int(x["n"]) for x in ms) / W
    edge = wavg(lambda x: x["win"] - x["base"]); win_w = wavg(lambda x: x["win"]); base_w = wavg(lambda x: x["base"])
    n = max(int(x["n"]) for x in ms); meds = [x for x in ms if isinstance(x.get("med"), (int, float))]
    med = (sum(float(x["med"]) * int(x["n"]) for x in meds) / sum(int(x["n"]) for x in meds)) if meds else None
    if edge < MIN_EDGE or n < MIN_N or not isinstance(med, (int, float)) or med <= 0:
        continue
    opp = grid.get((s, "short" if dr == "long" else "long"), {})
    if any((float(x["win"]) - float(x["base"])) > 0 for x in measured(opp)) or (opp and not measured(opp)):
        conflicts.append(s); continue
    if held.get(s) == dr:
        held_out.append(s); continue
    k = len(d); score = edge * n / (n + SHRINK_K) * (1 + CONF_W * (min(k, 4) - 1))
    akey = next(kk for kk, v in d.items() if v is a)
    bl = a.get("blend") or next((x.get("blend") for x in d.values() if x.get("blend")), None)
    cands.append({"sym": s, "dir": dr, "win": round(win_w), "base": round(base_w), "edge": round(edge, 1), "measured": [f"{B[kk][0]} {v['win']:.0f}/{v['base']:.0f} n{v['n']}" for kk, v in d.items() if v in ms], "med": round(float(med), 2), "n": n,
                  "k": k, "buckets": [B[kk][0] for kk in d], "anchor": B[akey][0], "href": "https://alphaquery-research.pages.dev/" + B[akey][1],
                  "lead": a.get("lead", ""), "dur": a.get("dur", ""), "score": round(score, 2),
                  "regime": ({"theme": bl.get("theme"), "short": bl.get("short"), "thin": bool(bl.get("thin")), "reg_n": (bl.get("reg") or {}).get("n")} if bl else None)})
cands.sort(key=lambda c: -c["score"])

# ---- cluster collapse: direction-adjusted 60-session daily returns ----
pool = cands[:45]
SPL = lambda sym: [x.strip() for x in re.split(r"/|\s+VS\s+", sym) if x.strip()]
legs = sorted({l for c in pool for l in SPL(c["sym"])})
rets = {}
try:
    import yfinance as yf
    px = yf.download(legs, period="5mo", progress=False, auto_adjust=True, threads=True)["Close"]
    if isinstance(px, pd.Series): px = px.to_frame(legs[0])
    for c in pool:
        parts = SPL(c["sym"])
        if all(p_ in px.columns for p_ in parts):
            ser = px[parts[0]] / px[parts[1]] if len(parts) == 2 else px[parts[0]]
            r = ser.dropna().pct_change().dropna().tail(60)
            if len(r) >= 40: rets[c["sym"] + "|" + c["dir"]] = r * (1 if c["dir"] == "long" else -1)
except Exception as e:
    print("cluster check skipped:", str(e)[:80])
picks = []
for c in pool:
    key = c["sym"] + "|" + c["dir"]; dup = None
    if key in rets:
        for p_ in picks:
            pk = p_["sym"] + "|" + p_["dir"]
            if pk in rets:
                j_ = pd.concat([rets[key], rets[pk]], axis=1).dropna()
                if len(j_) >= 30 and float(j_.iloc[:, 0].corr(j_.iloc[:, 1])) > CORR_MAX: dup = p_; break
    if dup is not None: dup.setdefault("also", []).append(c["sym"]); continue
    if len(picks) < N_PICK: picks.append(c)
for i, p_ in enumerate(picks, 1): p_["rank"] = i

out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "rule": {"min_edge": MIN_EDGE, "min_n": MIN_N, "shrink_k": SHRINK_K, "conf_w": CONF_W, "corr_max": CORR_MAX},
       "picks": picks, "eligible": len(cands), "cands": [{k: c[k] for k in ("sym", "dir", "win", "base", "edge", "med", "n", "k", "buckets", "anchor", "dur", "lead", "score", "regime")} for c in cands], "pooled": len(grid), "conflicts": sorted(set(conflicts)), "held": sorted(set(held_out)),
       "asof": {k: (load(f, {}) or {}).get("asof", "") if isinstance(load(f, {}), dict) else "" for k, f in
                (("dt", "dt_ideas.json"), ("dtc", "dt_ideas_commodities.json"), ("wk", "dt_ideas_weekly.json"), ("wks", "dt_ideas_weekly_spreads.json"))}}
(D / "testing15.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(f"testing15: {len(grid)} pooled -> {len(cands)} eligible -> {len(picks)} picks | conflicts {len(set(conflicts))} | held {len(set(held_out))}")
for p_ in picks:
    rg = p_.get("regime") or {}
    print(f"  {p_['rank']:>2} {p_['sym']:14} {p_['dir']:5} edge {p_['edge']:+5.1f}  {p_['win']}% vs {p_['base']}%  med {p_['med']:+.2f}%  n{p_['n']:<4} k{p_['k']}  score {p_['score']:5.1f}  [{p_['anchor']}]"
          + (f"  {rg.get('theme')}{' thin' if rg.get('thin') else ''}" if rg else "") + (f"  also: {', '.join(p_['also'])}" if p_.get("also") else ""))
