"""
build_day_plan.py - one day's multi-source deploy plan in deploy_kelly_tranche.py's format (Brad 2026-09-24):
"lets not overlap any existing positions; or anything that was closed yesterday. So, lets execute Best Trades, Testing 15 longs,
shorts and short ratios and front end short, gilts/bunds and Btp-bunds all at Kelly Criteria weightings...10 tranches thru the day".

SOURCES (each sized by its own Kelly read)
  Best Trades   bt_rules.deployable() on the live-priced board; the engine's quarter-Kelly of the chosen structure, options risk
                <= 0.75% NAV, stock notional <= 7.5% NAV (same as build_bt_plan.py)
  Testing 15    house Kelly  p* = (w*n + 12.5)/(n + 25), b = min(median%, 8)/3, f = p* - (1-p*)/b, q = f/4 -> allocation = q clamped
                to [3.5%, 7.5%] of NAV; Kelly-zero ideas are NOT deployed. Single longs / shorts as stock; SHORT ratios as a
                dollar-neutral pair (each leg = the allocation). Long ratios and untradeable indices (^MOVE/^VIX) are out of scope.
  Rates         the global_rates_study ideas. The study reports medians, not a loss distribution, so the payoff is taken as
                symmetric (b = 1): f = 2p* - 1, q = f/4 of NAV as RISK, capped at the 0.75% options/trade risk budget; risk = DV01 x a
                10 bp adverse move (about 2x the ideas' own 10-session median). Each leg is a dated contract priced off IBKR.
EXCLUSIONS  any ticker held now; anything closed yesterday; a name already taken by an earlier source (no overlap).
Writes web/data/day_plan_<date>.json (tranches = 10).
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, re, sys
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from bt_rules import deployable, structure_spec
D = Path(__file__).parent / "web" / "data"
NAV, OPT_CAP, STK_CAP, STK_FLOOR = 1_250_000, 0.0075, 0.07, 0.02   # house band 2026-10-17: cap 7%, floor 2%
TODAY = datetime.now().strftime("%Y-%m-%d")
LOG = []

P = json.loads((D / "option_positions.json").read_text(encoding="utf-8"))
qty = lambda p: (p.get("contracts") if p.get("contracts") is not None else p.get("shares")) or 0
def root(p):
    c = (p.get("contract") or "").upper()
    if c: return re.sub(r"[FGHJKMNQUVXZ]\d{2}$", "", c)
    return (p.get("ticker") or "").upper().replace("=F", "").split(".")[0]
HELD = {root(p) for p in P if not p.get("closed") and qty(p)}
# closed YESTERDAY = the last trading day before today with a closing fill
OL = json.loads((D / "order_log.json").read_text(encoding="utf-8"))
_days = sorted({str(o.get("ts", ""))[:10] for o in OL if str(o.get("ts", ""))[:10] < TODAY})
YDAY = _days[-1] if _days else ""
_byid = {p["id"]: p for p in P}
CLOSED_Y = {root(_byid[p["id"]]) for p in P if p.get("closed") and str(p.get("exit_dt") or "")[:10] == YDAY}
for o in OL:
    if str(o.get("ts", ""))[:10] == YDAY and o.get("action") in ("sell", "cut", "cover", "trim") and _byid.get(o.get("id"), {}).get("closed"):
        CLOSED_Y.add(root(_byid[o["id"]]))
CLOSED_Y |= {"CL", "BTC"}                          # the CL calendar and BTC futures both closed yesterday (tickers differ from their roots)
TAKEN = set(HELD) | set(CLOSED_Y)
LOG.append(f"held: {sorted(HELD)}"); LOG.append(f"closed {YDAY}: {sorted(CLOSED_Y)}")
legs = []

# ── 1. Best Trades ──
from bt_rules import paused
bt = json.loads((D / "best_trades.json").read_text(encoding="utf-8"))
if paused("Best Trades"): LOG.append("BT  section PAUSED on the desk (bt_rules.PAUSED_FEEDS)")
for r in ([] if paused("Best Trades") else deployable(bt["board"], held=TAKEN)):
    tk, it, s = r["tk"], r["idea"], r["s"]
    if r["status"] != "deploy":
        LOG.append(f"BT  {tk}: {r['status']} - {r['reason']}"); continue
    q4 = s["kelly"] / 4
    note = f"Day plan {TODAY} - Best Trades {bt.get('generated','')}: {it['anchor']} edge {it['edge']:+.0f}, POP {s['pop']}%, EV {s['ev_pct']:+.1f}% of risk, g {s['g']:.2f}"
    if s["kind"] == "stock":
        st = "long_equity" if s["legs"][0][2] == "buy" else "short_index"
        legs.append({"id": f"d24_{tk.lower()}_stk", "ticker": tk, "structure": st, "target_usd": round(min(q4 * NAV, STK_CAP * NAV)),
                     "sym": f"{tk} {'long' if st == 'long_equity' else 'short'} stock - Best Trades", "feed": "Best Trades", "note": note})
    else:
        st, pk, sk, lk = structure_spec(s, r["exp"])
        legs.append({"id": f"d24_{tk.lower()}_{st}", "ticker": tk, "structure": st, "premium_kind": pk, "short_strike": sk, "long_strike": lk,
                     "expiry": r["exp"], "mult": 100, "side": "Short" if pk == "credit" else "Long", **({"strike": lk} if sk is None else {}),
                     "target_risk": round(min(q4 * NAV, OPT_CAP * NAV)), "ladder_exempt": False, "feed": "Best Trades",
                     "sym": f"{tk} {r['exp']} " + (f"{lk:g}/{sk:g}" if sk is not None else f"{lk:g}") + f" {s['name'].split(' (')[0].lower()} - Best Trades", "note": note})
    TAKEN.add(tk.upper()); LOG.append(f"BT  {tk}: DEPLOY {legs[-1]['structure']}")

# ── 2. Testing 15: single longs, single shorts, SHORT ratios ──
def kelly(w, n, med):
    p = (w / 100 * n + 12.5) / (n + 25); b = min(max(med, 0), 8) / 3
    f = max(p - (1 - p) / b, 0) if b > 0 else 0.0
    return p, b, f, f / 4
t15 = json.loads((D / "testing15.json").read_text(encoding="utf-8"))
if paused("Testing 15"): LOG.append("T15 section PAUSED on the desk (bt_rules.PAUSED_FEEDS)")
for x in ([] if paused("Testing 15") else t15.get("picks", [])):
    sym, d = x["sym"].upper(), x["dir"]
    ratio = "/" in sym or " VS " in sym
    if "^" in sym: LOG.append(f"T15 {sym}: index, not tradeable - skip"); continue
    if ratio and d == "long": LOG.append(f"T15 {sym}: long ratio - out of scope (longs, shorts, SHORT ratios)"); continue
    names = [t.strip() for t in re.split(r"/| VS ", sym)]
    if any(n in TAKEN for n in names): LOG.append(f"T15 {sym}: overlaps held / closed-yesterday / earlier source - skip"); continue
    p, b, f, q = kelly(x["win"], x["n"], abs(x["med"]))
    if f <= 0: LOG.append(f"T15 {sym} {d}: Kelly zero (p* {p:.3f}, b {b:.2f} from a {x['med']}% median) - skip"); continue
    import tw_model as _TWM                                   # house band (2026-10-17): tier on the unclamped Blend
    _hb = _TWM.blend_size(x["win"], x.get("base", 50), x["n"], abs(x["med"]))
    if _hb["blend"] <= 0: LOG.append(f"T15 {sym} {d}: house band skip (Blend {_hb['blend_raw']*100:.2f}% < 1%)"); continue
    alloc = _hb["blend"]
    note = (f"Day plan {TODAY} - Testing 15 #{x.get('rank')}: {x['anchor']} {d} edge {x['edge']:+.0f} ({x['win']}% vs {x['base']}% base, n{x['n']}, "
            f"med {x['med']}%); house Kelly p* {p:.3f} b {b:.2f} f {f:.3f} -> q {q*100:.1f}% -> Blend {_hb['blend_raw']*100:.2f}% -> {_hb['tier']} {alloc*100:.0f}% NAV (house band)")
    if ratio:
        legs.append({"id": f"d24_{names[0].lower()}_{names[1].lower()}", "structure": "ratio_pair", "leg_a": names[0], "leg_b": names[1], "dir": "short",
                     "sym_disp": f"{names[0]}/{names[1]}", "target_risk": round(alloc * NAV * 0.12), "ladder_exempt": True, "basis": note, "feed": "Testing 15"})
    else:
        st = "long_equity" if d == "long" else "short_index"
        legs.append({"id": f"d24_{sym.lower()}_t15", "ticker": sym, "structure": st, "target_usd": round(alloc * NAV), "feed": "Testing 15",
                     "sym": f"{sym} {'long' if d == 'long' else 'short'} ({alloc*100:.1f}%) - Testing 15", "note": note})
    TAKEN |= set(names); LOG.append(f"T15 {sym} {d}: DEPLOY {alloc*100:.1f}% NAV")

# ── 3. Rates: US front-end short (the Eurex / gilt spreads join once their contracts can be marked) ──
try:
    RI = {i["id"]: i for i in json.loads((Path(__file__).parent / "research_macro" / "global_rates_ideas.json").read_text(encoding="utf-8"))["ideas"]}
except Exception:
    RI = {}
def rates_ct(idea_id, dv01_usd, bp=10):
    i = RI.get(idea_id)
    if not i or not i.get("pass"): return None, None
    p = (i["win"] / 100 * i["n"] + 12.5) / (i["n"] + 25); f = max(2 * p - 1, 0); q = f / 4
    risk = min(q * NAV, OPT_CAP * NAV)
    return (int(risk // (dv01_usd * bp)) if f > 0 else 0), (p, f, q, risk)
if "ZT" not in TAKEN:
    n_ct, k = rates_ct("US2y_up__hi21", 38.6)
    if n_ct:
        p, f, q, risk = k; i = RI["US2y_up__hi21"]
        legs.append({"id": "d24_zt_short", "ticker": "ZT=F", "contract": "ZTZ26", "structure": "futures_short", "dir": "short", "target_ct": n_ct,
                     "sym_disp": "US 2y T-note Dec26 (ZTZ26)", "margin_per": 1100, "feed": "Macro Studies", "ladder_exempt": True, "horizon_d": 10, "horizon_src": "manual",
                     "note": (f"Day plan {TODAY} - front-end short (global_rates_study US2y_up__hi21): 2y at a 21-session high, {i['win']}% vs {i['base']}% base "
                              f"(+{i['edge']} pts, n{i['n']}, med +{i['median_fwd']}bp/10d); since Mar-26 the base is already 67% (drift). Kelly p* {p:.3f} (b=1) "
                              f"q {q*100:.1f}% -> risk capped ${risk:,.0f} = {n_ct} ct x DV01 $38.6 x 10bp. Futures margin ladder on $1,100/ct.")})
        TAKEN.add("ZT"); LOG.append(f"RATES ZT: DEPLOY short {n_ct} ZTZ26 (risk ${risk:,.0f})")
# country spreads - ONE position each, valued fx_a*A - ratio2*fx_b*B in USD (FX fixed at plan build; the FX on the notional is not modelled)
try:
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    EURUSD = round(float(yf.Ticker("EURUSD=X").fast_info["lastPrice"]), 4); GBPUSD = round(float(yf.Ticker("GBPUSD=X").fast_info["lastPrice"]), 4)
except Exception:
    EURUSD, GBPUSD = 1.14, 1.33
SPREADS = [
    ("IT-DE_10y_wider__washout", "d24_btp_bund", "BTPZ26", "GBLZ26", EURUSD, EURUSD, 81.0 * EURUSD, 0.8, 4500,
     "BTP-Bund WIDER: short Euro-BTP Dec26 / long 0.8 Euro-Bund Dec26 (DV01-neutral ~0.82)", "BTP"),
    ("UK-DE_10y_wider__state", "d24_gilt_bund", "RZ26", "GBLZ26", GBPUSD, EURUSD, 66.0 * GBPUSD, 0.8, 3700,
     "Gilts cheapen vs Bunds: short ICE Long Gilt Dec26 / long 0.8 Euro-Bund Dec26 (DV01-neutral ~0.79; Gilt DV01 estimated)", "R"),
]
for iid, lid, ca, cb, fa, fb, dv01_usd, r2, mg, desc, rt in SPREADS:
    if rt in TAKEN: LOG.append(f"RATES {lid}: overlaps - skip"); continue
    n_ct, k = rates_ct(iid, dv01_usd)
    if not n_ct: LOG.append(f"RATES {lid}: Kelly zero / study idea did not pass - skip"); continue
    p, f, q, risk = k; i = RI[iid]
    legs.append({"id": lid, "ticker": ca, "contract": ca, "contract2": cb, "fx_a": fa, "fx_b": fb, "ratio2": r2, "structure": "futures_spread", "dir": "short",
                 "target_ct": n_ct, "mult": 1000, "margin_per": mg, "fm_margin": mg, "feed": "Macro Studies", "horizon_d": 21, "horizon_src": "manual",
                 "sym": f"{desc} - {n_ct} units",
                 "note": (f"Day plan {TODAY} - global_rates_study {iid}: {i['win']}% vs {i['base']}% base (+{i['edge']} pts, n{i['n']}, med +{i['median_fwd']}bp); "
                          f"Kelly p* {p:.3f} (b=1) q {q*100:.1f}% -> risk capped ${risk:,.0f} = {n_ct} units x ${dv01_usd:.0f}/bp x 10bp. "
                          f"Value = {fa} x {ca} - {r2} x {fb} x {cb} (USD, FX fixed at build). Futures margin ladder on ${mg:,}/unit.")})
    TAKEN.add(rt); LOG.append(f"RATES {lid}: DEPLOY {n_ct} units (short {ca} / long {r2}x {cb}, risk ${risk:,.0f})")

plan = {"tranches": 10, "date": TODAY, "times": ["09:58", "10:28", "10:58", "11:28", "11:58", "12:58", "13:28", "14:28", "15:28", "15:58"],
        "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "bt_board": bt.get("generated"), "legs": legs, "log": LOG}
(D / f"day_plan_{TODAY}.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
print("\n".join(LOG)); print(f"{len(legs)} legs -> web/data/day_plan_{TODAY}.json")
