"""pm_margin.py -> <desk>/pm_margin.json (LIVE: live/desk, DEMO: web/data) — the AQI book margined under IBKR PORTFOLIO MARGIN rules (Brad 2026-10-05:
"we are establishing an AQI account that will meet the criteria of dollars in the portfolio margin account").

SECURITIES (stocks, ETFs, listed equity/ETF options) - IBKR's published PM method (TIMS, the OCC model), run here on our marks:
  1. Group by CLASS = one underlying (stock + its options together; SPY from two different trades nets into one SPY class).
  2. Stress each class over 10 equidistant points of its range (FINRA 4210(g) / IBKR):
       high-cap broad-based index (and growth) ETFs  +6% / -8%      non-high-cap broad-based (small cap)  +10% / -10%
       everything else (single stocks, sector / narrow ETFs, commodity & bond ETFs)  +15% / -15%   (x leverage for leveraged ETFs)
     Options are repriced (Black-Scholes, IV implied from our mark) at each point and under IBKR's vol shocks
     (broad index IV +75% / -75%; all other classes IV +150% / -150%, floored at 1% vol - the literal reading of IBKR's text).
     Option minimum: $0.375 x multiplier per contract.  Class requirement = worst loss.
  3. PRODUCT GROUP offsets: classes in the same group net at each point - losses in full + 90% of gains (broad-based index group).
     Single stocks and other ETFs: no offsets outside their own class (IBKR: "offsets are only allowed within a class").
  4. IBKR house GLOBAL CONCENTRATION test: the 2 riskiest underlyings moved 30%, everything else 5%, both directions; if that
     loss is larger than the TIMS total it becomes the requirement.     5. Initial = 110% of maintenance.
FUTURES and futures options are NOT portfolio-margin products: they stay on exchange SPAN / IBKR house margin. LIVE: IBKR's own commodities-segment
requirement (account.json, whole segment - IBKR gives no per-contract split). DEMO: IBKR's what-if numbers (margin_whatif.json); a futures trade IBKR
couldn't price falls back to the desk's margin estimate, labelled.
NEVER A FALSE TOTAL (2026-11-07): a position the model cannot price goes in not_stressed with the reason, status = "incomplete", and every tot figure that
depends on it is None - not $0. `partial` keeps what was priced, as a floor. This read $0 for two weeks while IBKR's real maintenance was $81k.
LIVE also carries IBKR's own figures (`ibkr`, `vs_ibkr`): this model answers 'what would Portfolio Margin charge', IBKR's number is the requirement today.

ASSUMPTIONS TO CONFIRM once the PM account is open (IBKR's what-if will then return the real PM figure for every trade):
  - which ETFs OCC classes as high-cap broad-based (SPY, IWF, IWD, RSP here) and the 90% within-group offset;
  - the concentration test's direction (joint +/- here; 'each adverse' is shown as a sensitivity).
"""
import json, math
from collections import defaultdict
from datetime import datetime, date
from pathlib import Path

BASE = Path(__file__).resolve().parent
import vehicle as _veh                                    # LIVE desk or frozen DEMO (vehicle.py)
D = _veh.desk_dir()
NAV, R = _veh.nav(1_250_000), 0.04
LIVE_VEHICLE = _veh.demo_frozen()                 # the account's figures are read ONLY for the live desk, which never writes under web/ (the demo's desk is public web/data)
IB_ACC = {}
if LIVE_VEHICLE:
    try: IB_ACC = json.loads((_veh.LIVE / "account.json").read_text(encoding="utf-8"))
    except Exception: IB_ACC = {}
INIT_X = 1.10                                     # IBKR: initial margin = 110% of maintenance
OPT_MIN = 0.375                                   # $ x multiplier per option contract
GROUP_OFFSET = 0.90                               # within a product group (IBKR: SPX vs OEX 90%)
CONC_TOP, CONC_TOP_MOVE, CONC_REST_MOVE = 2, 0.30, 0.05

# portfolio type per underlying: (down, up, iv_shock, product_group or None)
BROAD = (-0.08, 0.06, 0.75, "Broad-based index")
SMALL = (-0.10, 0.10, 1.50, "Small-cap index")
EQUITY = (-0.15, 0.15, 1.50, None)
TYPE = {"SPY": BROAD, "IVV": BROAD, "VOO": BROAD, "QQQ": BROAD, "DIA": BROAD, "IWF": BROAD, "IWD": BROAD, "IWB": BROAD,
        "RSP": BROAD, "IWM": SMALL, "IJR": SMALL}
LEVERAGE = {}                                     # e.g. {"TQQQ": 3} - stress range x leverage (FINRA 09-53)
TYPE_NOTE = {"RSP": "equal-weight S&P 500 - treated as high-cap broad-based (confirm)", "IWF": "Russell 1000 Growth - growth index range",
             "IWD": "Russell 1000 Value - treated as high-cap broad-based (confirm)"}


def ptype(u):
    d, up, iv, g = TYPE.get(u, EQUITY); k = LEVERAGE.get(u, 1)
    return d * k, up * k, iv, g


# ───────────────────────── Black-Scholes ─────────────────────────
def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def bs(S, K, T, v, right):
    if T <= 0 or v <= 0: return max(0.0, (S - K) if right == "C" else (K - S))
    d1 = (math.log(S / K) + (R + v * v / 2) * T) / (v * math.sqrt(T)); d2 = d1 - v * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2) if right == "C" else K * math.exp(-R * T) * ncdf(-d2) - S * ncdf(-d1)


def implied(legs, S, T, target):
    """one IV for all legs of a structure such that sum(sign * bs) = target (per-share premium)."""
    f = lambda v: sum(sg * bs(S, K, T, v, rt) for K, rt, sg in legs) - target
    lo, hi = 0.01, 3.0
    flo, fhi = f(lo), f(hi)
    if flo * fhi > 0: return 0.30                 # mark outside the model's reach (stale / arb) - fall back to 30%
    for _ in range(80):
        mid = (lo + hi) / 2; fm = f(mid)
        if flo * fm <= 0: hi, fhi = mid, fm
        else: lo, flo = mid, fm
    return (lo + hi) / 2


# ───────────────────────── the book: securities by class, futures from IBKR what-if ─────────────────────────
pos = [p for p in json.loads((D / "option_positions.json").read_text(encoding="utf-8"))
       if not p.get("closed") and not p.get("pending") and float(p.get("contracts") or p.get("shares") or 0) > 0]
marks = json.loads((D / "option_marks.json").read_text(encoding="utf-8"))
try: WI = json.loads((D / "margin_whatif.json").read_text(encoding="utf-8"))
except Exception: WI = {"rows": [], "asof": None}
wi_by_id = {i: r for r in WI["rows"] for i in r["ids"]}

def qty(p): return float(p.get("contracts") or p.get("shares") or 0)
def is_short(p): return p.get("side") == "Short" or p.get("structure") in ("short_index", "short_call", "short_put")

OPT_LEGS = {"long_call": [("strike", "C", 1)], "long_put": [("strike", "P", 1)], "short_call": [("strike", "C", -1)], "short_put": [("strike", "P", -1)],
            "call_spread": [("long_strike", "C", 1), ("short_strike", "C", -1)], "put_spread": [("long_strike", "P", 1), ("short_strike", "P", -1)],
            "bull_put_spread": [("short_strike", "P", -1), ("long_strike", "P", 1)], "bear_call_spread": [("short_strike", "C", -1), ("long_strike", "C", 1)]}

sec, fut, notes, not_stressed = [], [], [], []     # sec items: dict(id, und, spot, pnl(shock, ivmult) -> $)


def skip(p, why, leg="sec"):
    """a position the model cannot price: said on the record, and the totals it would be part of are withheld"""
    not_stressed.append({"id": p["id"], "sym": p.get("sym") or p.get("ticker"), "leg": leg, "why": why})
    print(f"  {p['id']}: {why} - not in the PM stress this pass")


for p in pos:
    m = marks.get(p["id"]) or {}
    if p.get("asset_class") in ("future", "future_option") or p.get("fop_class") or p.get("sec_type") in ("FUT", "FOP"):
        fut.append(p); continue
    s = p.get("structure"); fx = float(p.get("fx_usd") or 1)
    if p.get("fx_missing"): skip(p, f'no USD rate for {p.get("currency")}'); continue
    if s in ("long_equity", "short_index"):
        if m.get("mark") is None and p.get("entry_prem") is None: skip(p, "no mark or entry price"); continue
        px = float(m.get("mark") or p.get("entry_prem")); n = qty(p) * (-1 if is_short(p) else 1)
        sec.append({"id": p["id"], "und": p["ticker"], "spot": px, "n_opt": 0, "mult": 1,
                    "pnl": (lambda n, px, fx: lambda sh, ivm: n * px * sh * fx)(n, px, fx)})
    elif s in OPT_LEGS:
        if m.get("spot") is None or m.get("mark") is None:                        # no underlying/mark this pass: skip, say so (never crash the pass)
            skip(p, ("no underlying price" if m.get("mark") is not None else "no option mark") + (f' ({m["spot_src"]})' if m.get("spot_src") else "")); continue
        if not p.get("expiry"): skip(p, "no expiry on the row"); continue
        S = float(m.get("spot")); mk = float(m.get("mark")); mult = float(p.get("mult") or 100) * fx
        T = max((datetime.strptime(p["expiry"], "%Y-%m-%d").date() - date.today()).days, 0) / 365.0
        legs = [(float(p.get(k) or p.get("strike")), rt, sg) for k, rt, sg in OPT_LEGS[s]]
        # our mark is the debit to hold (debit) or the cost to close (credit): the structure's value per share is +mark / -mark
        hold = -1 if p.get("premium_kind") == "credit" or s.startswith("short") else 1
        lsign = [(K, rt, sg * hold) for K, rt, sg in legs]               # signs such that sum(sg*bs) = mark (positive)
        iv = implied(lsign, S, T, mk)
        if abs(sum(sg * bs(S, K, T, iv, rt) for K, rt, sg in lsign) - mk) > max(0.01, 0.05 * mk):      # stale mark / spot mismatch: 30% IV stands in, so this name's vol shocks are soft
            notes.append(f'{p["id"]}: mark {mk:g} not reachable at spot {S:g} - fallback 30% IV')
        n = qty(p) * hold                                                  # +contracts held long, -contracts held short
        v0 = sum(sg * bs(S, K, T, iv, rt) for K, rt, sg in lsign)
        def pnl(sh, ivm, S=S, T=T, iv=iv, lsign=lsign, v0=v0, n=n, mult=mult):
            v = sum(sg * bs(S * (1 + sh), K, T, max(0.01, iv * ivm), rt) for K, rt, sg in lsign)
            return n * mult * (v - v0)
        sec.append({"id": p["id"], "und": p["ticker"], "spot": S, "n_opt": qty(p) * len(legs), "mult": mult, "pnl": pnl, "iv": round(iv, 3)})
    else:
        skip(p, f"structure {s} not modelled")


def points(d, u):                                 # 10 equidistant points across the range, both ends included, plus 0
    return sorted({round(d + (u - d) * i / 9, 5) for i in range(10)} | {0.0})


def class_vectors(items):
    """per underlying: P&L at each point (worst over the vol shocks at that point) + the option minimum."""
    by = defaultdict(list)
    for it in items: by[it["und"]].append(it)
    out = {}
    for u, its in by.items():
        d, up, ivs, g = ptype(u)
        pts = points(d, up)
        ivm = [1.0] + ([1 + ivs, max(0.0, 1 - ivs)] if any(i["n_opt"] for i in its) else [])
        vec = [min(sum(i["pnl"](sh, k) for i in its) for k in ivm) for sh in pts]
        omin = sum(OPT_MIN * i["mult"] * i["n_opt"] for i in its)
        out[u] = {"group": g, "range": (d, up), "pts": pts, "vec": vec, "worst": min(vec), "opt_min": omin,
                  "req": max(-min(vec), omin), "ids": [i["id"] for i in its]}
    return out


def tims(items):
    """TIMS maintenance for a set of securities: classes, then product-group offsets."""
    cv = class_vectors(items); total = 0.0; groups = defaultdict(list)
    for u, c in cv.items():
        if c["group"]: groups[c["group"]].append(u)
        else: total += c["req"]
    gdet = {}
    for g, us in groups.items():
        pts = cv[us[0]]["pts"]                                 # same range inside a group
        net = [sum(min(0, cv[u]["vec"][i]) for u in us) + GROUP_OFFSET * sum(max(0, cv[u]["vec"][i]) for u in us) for i in range(len(pts))]
        req = max(-min(net), sum(cv[u]["opt_min"] for u in us), 0)
        gdet[g] = {"classes": us, "req": round(req), "no_offset": round(sum(cv[u]["req"] for u in us))}
        total += req
    return total, cv, gdet


def concentration(items):
    """IBKR house test: 2 riskiest underlyings +/-30%, rest +/-5%, both directions jointly; also the 'each adverse' sensitivity."""
    cv = defaultdict(list)
    for it in items: cv[it["und"]].append(it)
    risk30 = {u: max(-sum(i["pnl"](-CONC_TOP_MOVE, 1) for i in its), -sum(i["pnl"](CONC_TOP_MOVE, 1) for i in its)) for u, its in cv.items()}
    top = sorted(risk30, key=lambda u: -risk30[u])[:CONC_TOP]
    def leg(u, sgn): return sum(i["pnl"](sgn * (CONC_TOP_MOVE if u in top else CONC_REST_MOVE), 1) for i in cv[u])
    joint = max(-sum(leg(u, +1) for u in cv), -sum(leg(u, -1) for u in cv), 0)
    adverse = sum(max(0, -leg(u, +1), -leg(u, -1)) for u in cv)
    return joint, adverse, top


sec_tims, CV, GD = tims(sec)
conc, conc_adv, conc_top = concentration(sec)
sec_maint = max(sec_tims, conc)

# ───────────────────────── per-trade view (same trade units as margin_whatif) ─────────────────────────
rows = []
for r in WI["rows"]:
    its = [i for i in sec if i["id"] in r["ids"]]
    if its:
        t, _, _ = tims(its)                       # the concentration test is book-level (it is applied to the total, not per trade)
        pm_m = round(t); pm_i = round(pm_m * INIT_X); basis = "Portfolio Margin (TIMS stress)"
    else:
        if r["maint"] is not None:
            pm_m, pm_i, basis = r["maint"], r["init"], "SPAN / IBKR what-if (futures are not PM)"
        else:
            p = next(q for q in pos if q["id"] == r["ids"][0])
            per = (p.get("fm_ladder") or {}).get("margin") or p.get("margin_per")
            pm_m = round(per * qty(p)) if per else None; pm_i = round(pm_m * INIT_X) if pm_m else None
            basis = "desk margin estimate (IBKR could not price: no ICE Europe permission)"
    rows.append({"name": r["name"], "ids": r["ids"], "pm_maint": pm_m, "pm_init": pm_i, "regt_maint": r["maint"], "basis": basis,
                 "saving": (r["maint"] - pm_m) if (r["maint"] is not None and pm_m is not None and its) else None})

fut_m = sum(r["pm_maint"] for r in rows if r["pm_maint"] is not None and not any(i["id"] in r["ids"] for i in sec))
fut_i = sum(r["pm_init"] for r in rows if r["pm_init"] is not None and not any(i["id"] in r["ids"] for i in sec))
# no what-if file (LIVE): one row per underlying for the by-trade views
if not WI["rows"]:
    for u, c in CV.items():
        rows.append({"name": u, "ids": c["ids"], "pm_maint": round(c["req"]), "pm_init": round(c["req"] * INIT_X), "regt_maint": None, "basis": "Portfolio Margin (TIMS stress)", "saving": None})
# futures + futures options: IBKR's own commodities-segment requirement (LIVE), else whatever the what-if rows priced; a contract nothing priced is said, not $0
priced_fut = {i for r in rows if r["pm_maint"] is not None for i in r["ids"]}
open_fut = [p for p in fut if p["id"] not in priced_fut]
seg = (IB_ACC.get("segments") or {}); seg_c, seg_s = seg.get("C") or {}, seg.get("S") or {}
if open_fut:
    if seg_c.get("MaintMarginReq") is not None:
        fut_m += seg_c["MaintMarginReq"]; fut_i += seg_c.get("InitMarginReq") or 0
        rows.append({"name": "Futures + futures options (IBKR commodities segment)", "ids": [p["id"] for p in open_fut], "pm_maint": round(seg_c["MaintMarginReq"]),
                     "pm_init": round(seg_c.get("InitMarginReq") or 0), "regt_maint": None, "basis": "SPAN: IBKR's own requirement for the whole segment (no per-contract split)", "saving": None})
    else:
        for p in open_fut: skip(p, "no IBKR commodities-segment margin on file and no what-if row", leg="fut")
standalone = sum(r["pm_maint"] for r in rows if r["pm_maint"] is not None)
_regt = [r["regt_maint"] for r in rows if r["regt_maint"] is not None]

complete = not not_stressed
sec_ok = not any(x["leg"] == "sec" for x in not_stressed); fut_ok = not any(x["leg"] == "fut" for x in not_stressed)
maint = sec_maint + fut_m; init = sec_maint * INIT_X + fut_i
whole = lambda v: round(v) if complete else None
pct = lambda v: round(v / NAV * 100, 1) if complete else None
lv = lambda d, k: round(d[k], 2) if d.get(k) is not None else None
ibkr = {"asof": IB_ACC.get("checked"), "maint": lv(IB_ACC, "maint_margin"), "init": lv(IB_ACC, "init_margin"), "maint_sec": lv(seg_s, "MaintMarginReq"),
        "init_sec": lv(seg_s, "InitMarginReq"), "maint_fut": lv(seg_c, "MaintMarginReq"), "init_fut": lv(seg_c, "InitMarginReq")} if LIVE_VEHICLE else None
gap = lambda model, real, ok: round(model - real, 2) if ok and real is not None else None
vs_ibkr = {"sec_model": round(sec_maint) if sec_ok else None, "sec_ibkr": ibkr["maint_sec"], "sec_gap": gap(round(sec_maint), ibkr["maint_sec"], sec_ok),
           "sec_gap_pct": round((sec_maint - ibkr["maint_sec"]) / ibkr["maint_sec"] * 100, 1) if sec_ok and ibkr["maint_sec"] else None,
           "total_model": whole(maint), "total_ibkr": ibkr["maint"], "total_gap": gap(round(maint), ibkr["maint"], complete),
           "reads": "model = what Portfolio Margin would charge; IBKR = the account's real requirement on its current margin type (buying_power.py tests which)"} if LIVE_VEHICLE else None

out = {"asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "nav": NAV, "whatif_asof": WI.get("asof"),
       "method": ("IBKR Portfolio Margin (TIMS) for securities on IBKR marks + IBKR's commodities-segment requirement for futures" if LIVE_VEHICLE else
                  "IBKR Portfolio Margin (TIMS) for securities on desk marks + IBKR what-if SPAN for futures"),
       "status": "complete" if complete else "incomplete", "n_positions": len(pos), "not_stressed": not_stressed,
       "partial": None if complete else {"sec_maint": round(sec_maint), "fut_maint": round(fut_m), "floor_not_a_total": True},
       "ibkr": ibkr, "vs_ibkr": vs_ibkr,
       "tot": {"maint": whole(maint), "init": whole(init), "maint_pct": pct(maint), "init_pct": pct(init),
               "excess_liq": whole(NAV - maint), "avail_funds": whole(NAV - init), "cushion_pct": pct(NAV - maint),
               "sec_tims": round(sec_tims) if sec_ok else None, "conc": round(conc) if sec_ok else None, "conc_adverse": round(conc_adv) if sec_ok else None, "conc_top": conc_top if sec_ok else [],
               "conc_binds": conc > sec_tims if sec_ok else None, "sec_maint": round(sec_maint) if sec_ok else None, "sec_init": round(sec_maint * INIT_X) if sec_ok else None,
               "fut_maint": round(fut_m) if fut_ok else None, "fut_init": round(fut_i) if fut_ok else None,
               "standalone_sum": whole(standalone), "regt_sum": round(sum(_regt)) if _regt else None},
       "classes": sorted([{"und": u, "group": c["group"] or "-", "range": f'{c["range"][0]*100:+.0f}% / {c["range"][1]*100:+.0f}%',
                           "worst": round(c["worst"]), "req": round(c["req"]), "ids": c["ids"], "note": TYPE_NOTE.get(u, "")}
                          for u, c in CV.items()], key=lambda x: -x["req"]),
       "groups": GD, "rows": sorted(rows, key=lambda r: -(r["pm_maint"] or 0)), "notes": notes,
       "ivs": {i["id"]: i["iv"] for i in sec if "iv" in i}}
(D / "pm_margin.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
T = out["tot"]
if not complete:
    print(f"pm_margin: INCOMPLETE - {len(not_stressed)} of {len(pos)} positions not priced, NO total reported (priced so far, a floor: securities ${round(sec_maint):,} + futures ${round(fut_m):,})")
else:
    print(f"pm_margin: PM maint ${T['maint']:,} ({T['maint_pct']}% NAV) = securities ${T['sec_maint']:,} (TIMS ${T['sec_tims']:,}, "
          f"concentration ${T['conc']:,}{' BINDS' if T['conc_binds'] else ''}) + futures ${T['fut_maint']:,}; init ${T['init']:,}")
if ibkr and ibkr["maint"] is not None:
    print(f"pm_margin: IBKR actual maint ${ibkr['maint']:,.0f} (securities {ibkr['maint_sec']}, commodities {ibkr['maint_fut']}, sync {ibkr['asof']})"
          + (f" | model securities vs IBKR securities {vs_ibkr['sec_gap']:+,.0f} ({vs_ibkr['sec_gap_pct']:+.1f}%)" if vs_ibkr["sec_gap"] is not None else ""))
for n in notes: print(f"  note: {n}")
