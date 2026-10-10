"""Kelly-ranked deployment builder for the Radar slate.

Takes every idea that tested onto the Radar (all buckets except the pure relative-value spread
screener, which carries no win-prob), scores each with the house Kelly model, ranks by the Kelly
fraction, dedupes by symbol, and keeps the TOP N. Sizes each at QUARTER-Kelly capped at 0.75% NAV,
then applies a 20%-NAV aggregate cap (pro-rata scale-down if the sum exceeds it). Assigns each a
defined-risk structure per the STORM launch prefs. Writes a 10-tranche TWAP plan.

Kelly (same method as build_kelly.py):
  p* = (w*n + 0.5*K)/(n+K)     win prob shrunk toward 0.50 by sample (K=25)
  b  = min(median move, 8%)/3% reward/risk vs the -3% first cut-loss rung
  f  = max(p* - (1-p*)/b, 0)   full Kelly, floored ; quarter = f/4
Rank by f (desc). target_risk$ = min(f/4 * NAV, 0.75% NAV). Aggregate cap 20% NAV pro-rata.

  python build_kelly_radar.py [--top N] [--nav N] [--agg-pct 20] [--plan kelly_deploy_plan.json]
"""
import argparse, json, sys
from pathlib import Path
from datetime import datetime
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

D = Path(__file__).resolve().parent / "web" / "data"
K = 25; LOSS_REF = 3.0; MCAP = 8.0                       # Kelly guardrails (house convention)
TIMES = ["09:58", "10:28", "10:58", "11:28", "11:58", "12:28", "12:58", "13:28", "13:58", "14:28"]
EXPIRY = "2026-10-16"                                     # ~5-6wk monthly for option legs
# best-effort index-name -> tradeable-ticker aliases for outside-reversal ratio names
RATIO_ALIAS = {"SPY": "SPY", "TLT": "TLT", "QQQ": "QQQ", "IWM": "IWM", "GLD": "GLD", "GDX": "GDX",
               "HYG": "HYG", "LQD": "LQD", "XLK": "XLK", "XLF": "XLF"}


def resolve_pair(sym, href):
    """Return (leg_a, leg_b) tradeable tickers, or (None, None) if not machine-resolvable."""
    if "/" in sym:
        a, b = sym.split("/", 1); return a.strip(), b.strip()
    if href and "?p=" in href:
        pair = href.split("?p=", 1)[1].split("&")[0]
        if "_" in pair:
            a, b = pair.split("_", 1); return a.strip(), b.strip()
    if " vs " in sym:                                     # e.g. "SPY vs TLT" — map each side if tradeable
        a, b = (x.strip() for x in sym.split(" vs ", 1))
        ra, rb = RATIO_ALIAS.get(a), RATIO_ALIAS.get(b)
        if ra and rb: return ra, rb
    return None, None


def opt_sym(ticker, structure, strikes):
    tag = datetime.strptime(EXPIRY, "%Y-%m-%d").strftime("%b%d")
    if structure in ("call_spread",):
        return f"{ticker} {tag} {strikes['long_strike']}/{strikes['short_strike']} call spread"
    if structure in ("put_spread",):
        return f"{ticker} {tag} {strikes['long_strike']}/{strikes['short_strike']} put spread"
    if structure == "bull_put_spread":
        return f"{ticker} {tag} {strikes['short_strike']}/{strikes['long_strike']} put spread"
    return f"{ticker} {tag} {strikes['short_strike']}/{strikes['long_strike']} call spread"


def load(name, d):
    p = D / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d


def grid(px):
    """round a strike to a sensible listed increment for the price."""
    if px < 25: step = 0.5
    elif px < 60: step = 1.0
    elif px < 120: step = 2.5
    elif px < 250: step = 5.0
    else: step = 10.0
    return round(round(px / step) * step, 2)


def structure_for(dirn, px, favm, vol, bucket):
    """Defined-risk expression per STORM launch prefs. Returns (structure, premium_kind, legs-dict, label)."""
    w = max(0.08, min(0.16, (favm or 5) / 100 * 1.8))    # spread width 8-16%, scaled by expected move
    hi_vol = (vol or 20) >= 25
    if bucket == "ratios":
        return ("ratio_pair", "n/a", {}, "dollar-neutral ratio pair (long A / short B)")
    if bucket == "commodities":
        s = "futures_long" if dirn == "long" else "futures_short"
        return (s, "n/a", {}, f"{'long' if dirn=='long' else 'short'} future, defined-risk via -3% stop sized to target_risk")
    # equities / ETFs / weekly singles -> option verticals
    if dirn == "long":
        if hi_vol:
            lk, sk = grid(px), grid(px * (1 + w))
            return ("call_spread", "debit", {"long_strike": lk, "short_strike": sk},
                    f"long {lk} / short {sk} call spread (debit, convex)")
        sk, lk = grid(px * (1 - max(0.08, w * 0.8))), grid(px * (1 - max(0.08, w * 0.8)) - px * 0.05)
        return ("bull_put_spread", "credit", {"short_strike": sk, "long_strike": lk},
                f"short {sk} / long {lk} put spread (credit, bullish)")
    else:
        if hi_vol:
            lk, sk = grid(px), grid(px * (1 - w))
            return ("put_spread", "debit", {"long_strike": lk, "short_strike": sk},
                    f"long {lk} / short {sk} put spread (debit)")
        sk, lk = grid(px * (1 + 0.08)), grid(px * (1 + 0.08) + px * 0.05)
        return ("bear_call_spread", "credit", {"short_strike": sk, "long_strike": lk},
                f"short {sk} / long {lk} call spread (credit, bearish)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=20)
    ap.add_argument("--nav", type=int, default=1_250_000)
    ap.add_argument("--agg-pct", type=float, default=20.0)
    ap.add_argument("--per-cap-pct", type=float, default=0.75)
    ap.add_argument("--plan", default="kelly_deploy_plan.json")
    ap.add_argument("--drop", default="", help="comma-separated syms to drop AFTER top-N selection (no backfill)")
    args = ap.parse_args()
    drop_set = {d.strip() for d in args.drop.split(",") if d.strip()}
    NAV = args.nav; PER_CAP = round(NAV * args.per_cap_pct / 100); AGG_CAP = round(NAV * args.agg_pct / 100)

    radar = load("radar_slate.json", {})

    # source files carry n + vol (radar dropped them); join by (sym, dir)
    def index(fname, symk, dirk, key="ideas"):
        raw = load(fname, {})
        items = raw.get(key, raw) if isinstance(raw, dict) else raw
        out = {}
        for it in items:
            out[(str(it[symk]), str(it.get(dirk, "")).lower())] = it
        return out
    src_single = index("dt_ideas.json", "t", "dir")
    src_commod = index("dt_ideas_commodities.json", "t", "dir")
    src_weekly = index("dt_ideas_weekly.json", "t", "dir")
    storm = []   # STORM 50 RETIRED 2026-10-10 (Brad): the Radar no longer has an ETF bucket from it
    src_storm = {(str(i["inst"]), str(i.get("trade", "")).lower()): i for i in storm}

    # flatten Radar membership into scoreable candidates (skip screener RV pairs — no win prob)
    cand = []
    for r in radar.get("singles", []):
        s = src_single.get((r["sym"], r["side"].lower()), {})
        cand.append(dict(sym=r["sym"], dir=r["side"].lower(), w=r["odds"], m=r["med"], bucket="singles",
                         n=s.get("n", 30), vol=s.get("vol", 20), px=s.get("px", 0), basis=r.get("basis", "")))
    for r in radar.get("etfs", []):
        s = src_storm.get((r["sym"], r["side"].lower()), {})
        cand.append(dict(sym=r["sym"], dir=r["side"].lower(), w=r["odds"], m=r["med"], bucket="etfs",
                         n=s.get("n", 40), vol=s.get("vol", 15), px=s.get("px", 0), basis=r.get("basis", "")))
    for r in radar.get("commodities", []):
        s = src_commod.get((r["tk"], r["side"].lower()), {})
        cand.append(dict(sym=r["sym"], tk=r["tk"], dir=r["side"].lower(), w=r["odds"], m=r["med"], bucket="commodities",
                         n=s.get("n", 30), vol=s.get("vol", 20), px=s.get("px", 0), basis=r.get("basis", "")))
    for r in radar.get("ratios", []):
        s = src_storm.get((r["sym"], r["trade"].lower()), {})
        cand.append(dict(sym=r["sym"], dir=r["trade"].lower(), w=r["odds"], m=r["med"], bucket="ratios",
                         n=s.get("n", 40), vol=s.get("vol", 12), px=s.get("px", 0), basis=r.get("basis", ""),
                         href=s.get("href", "")))
    for r in radar.get("weekly", []):
        s = src_weekly.get((r["sym"], r["side"].lower()), {})
        cand.append(dict(sym=r["sym"], dir=r["side"].lower(), w=r["odds"], m=r["med"], bucket="weekly",
                         n=s.get("n", 30), vol=s.get("vol", 20), px=s.get("px", 0), basis=r.get("basis", "")))

    # Kelly score
    for c in cand:
        w = (c["w"] or 50) / 100.0; n = c["n"] or 20; m = abs(c["m"] or 1.0)
        c["p"] = (w * n + 0.5 * K) / (n + K)
        c["b"] = min(m, MCAP) / LOSS_REF
        c["f"] = max(c["p"] - (1 - c["p"]) / c["b"], 0.0)
        c["q"] = c["f"] / 4.0                                      # quarter-Kelly fraction

    # rank by Kelly fraction, dedupe by symbol (keep the strongest), take top N
    cand.sort(key=lambda x: -x["f"])
    seen = {}; ranked = []
    for c in cand:
        if c["sym"] in seen: continue
        seen[c["sym"]] = 1; ranked.append(c)
    top = [c for c in ranked if c["f"] > 0][:args.top]
    if drop_set:                                          # remove named ideas AFTER selection (no backfill)
        top = [c for c in top if c["sym"] not in drop_set]
        for i, c in enumerate(top, 1): c["_rank"] = i

    # size: KELLY-PROPORTIONAL within the aggregate budget — each name's share of the total
    # quarter-Kelly, scaled so the field sums to the 20% NAV budget. Score drives size; no per-trade cap.
    qsum = sum(c["q"] for c in top) or 1.0
    for c in top:
        c["risk"] = round(c["q"] / qsum * AGG_CAP)
    agg = sum(c["risk"] for c in top); scale = round(AGG_CAP / (qsum * NAV), 4)

    # build plan legs
    legs = []
    for i, c in enumerate(top, 1):
        struct, pk, strikes, lbl = structure_for(c["dir"], c["px"] or 100, c["m"], c["vol"], c["bucket"])
        leg = {"rank": i, "id": f"kd_{c['sym'].replace('/', '_').replace(' ', '_').lower()}", "sym_disp": c["sym"],
               "ticker": c.get("tk", c["sym"]), "dir": c["dir"], "bucket": c["bucket"],
               "structure": struct, "premium_kind": pk, "expiry": EXPIRY, "mult": 100,
               "target_risk": c["risk"], "ladder_exempt": (c["bucket"] in ("ratios", "commodities")),
               "score": {"win": c["w"], "med": c["m"], "n": c["n"], "p_star": round(c["p"], 3),
                         "b": round(c["b"], 2), "kelly_f": round(c["f"], 3), "quarter": round(c["q"], 4)},
               "structure_label": lbl, "basis": c["basis"], **strikes}
        if struct in ("call_spread", "put_spread", "bull_put_spread", "bear_call_spread"):
            leg["sym"] = opt_sym(c["sym"], struct, strikes)
        if struct == "ratio_pair":
            la, lb = resolve_pair(c["sym"], c.get("href", ""))
            leg["leg_a"], leg["leg_b"] = la, lb
            if not la:
                leg["needs_ticker"] = True
        legs.append(leg)

    plan = {"generated": f"{datetime.now():%Y-%m-%d %H:%M} · Radar Kelly top-{args.top} · 10-tranche TWAP",
            "tranches": len(TIMES), "times": TIMES, "nav": NAV,
            "per_trade_cap": PER_CAP, "aggregate_cap": AGG_CAP, "aggregate_scale": round(scale, 3),
            "note": "Kelly-PROPORTIONAL: each name sized to its share of total quarter-Kelly, scaled to the 20% NAV budget (no per-trade cap). Screener RV pairs excluded (no win-prob). "
                    "MODEL LEDGER — tranches book model fills at the live print each slot; broker execution is Brad's.",
            "legs": legs}
    (D / args.plan).write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")

    # preview table
    print(f"\nRadar Kelly top-{args.top}  ·  NAV ${NAV:,}  ·  Kelly-PROPORTIONAL to ${AGG_CAP:,} (20% NAV) budget")
    print(f"{'#':>2} {'SYM':11}{'dir':5}{'bkt':7}{'win':>4}{'med':>6}{'n':>4}{'p*':>6}{'b':>6}{'Kelly':>7}{'qK%':>6}{'risk$':>8}{'NAV%':>6}  structure")
    for lg in legs:
        s = lg["score"]
        print(f"{lg['rank']:>2} {lg['sym_disp']:11}{lg['dir']:5}{lg['bucket'][:6]:7}{s['win']:>4}{s['med']:>6.1f}{s['n']:>4}"
              f"{s['p_star']:>6.2f}{s['b']:>6.2f}{s['kelly_f']:>7.2f}{s['quarter']*100:>6.2f}{lg['target_risk']:>8,}{lg['target_risk']/NAV*100:>6.2f}  {lg['structure']}")
    tot = sum(lg["target_risk"] for lg in legs)
    print(f"\nAggregate new risk: ${tot:,} = {tot/NAV*100:.1f}% NAV  (raw ${round(agg):,}, scale {scale:.3f})")
    print(f"Plan: web/data/{args.plan} · {len(legs)} legs × {len(TIMES)} tranches @ {', '.join(TIMES)} ET")
    mix = {}
    for lg in legs: mix[lg["structure"]] = mix.get(lg["structure"], 0) + 1
    print("Structure mix:", ", ".join(f"{k} {v}" for k, v in sorted(mix.items(), key=lambda x: -x[1])))
    rr = [lg for lg in legs if lg["structure"] == "ratio_pair"]
    if rr:
        print("Ratio legs:", ", ".join(f"{lg['sym_disp']}={lg.get('leg_a')}/{lg.get('leg_b')}" for lg in rr))
    unres = [lg["sym_disp"] for lg in legs if lg.get("needs_ticker")]
    if unres:
        print(f"** {len(unres)} ratio leg(s) need manual tickers before arming: {', '.join(unres)}")


if __name__ == "__main__":
    main()
