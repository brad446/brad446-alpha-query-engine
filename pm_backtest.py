"""pm_backtest.py - the desk book replayed in a $1.25M IBKR PORTFOLIO MARGIN account at full scale (Brad 2026-10-17).

  "run a backtest on all of our trades ... as though it had $1.25m in cash and we utilized full Portfolio Margin capability per the ibkr
   rules. Therefore, each trade should have been significantly larger"  -> choices: run 50% / 75% / 100% of equity, ONE multiplier, COMPOUNDING.

Method
  - Every desk trade (option_positions + pnl_history: one row per trade per day, qty + mark + cumulative P&L at that day's last mark) is
    replayed from the ledger's first fill (2026-08-03; nothing earlier exists) to 2026-10-16. Weekend rows map to the session they belong to
    (Sat -> Fri, Sun -> Mon).
  - SIZE: trade i is scaled at its ENTRY by f_i = k x equity(prior close) / $1.25M (compounding), rounded to whole shares / contracts
    (futures pairs in whole UNITS so the hedge ratio holds). Every later fill and exit of that trade scales by the same factor, so its P&L
    is the desk P&L x (rounded size / desk size). k is ONE multiplier for the whole book, solved so the WORST day's PM maintenance / equity
    equals the target (50 / 75 / 100%).
  - MARGIN each day at the close = the pm_margin.py rules on that day's scaled book: securities TIMS by class (+/-15% stocks & sector ETFs,
    +6/-8 broad index, +/-10 small cap; options Black-Scholes-repriced with IV implied from that day's mark, IV shocks +/-150% / +/-75%;
    option minimum $0.375 x mult; 90% broad-index group offset), the IBKR house concentration test (2 riskiest +/-30%, rest +/-5%), plus
    futures at the desk's per-contract margin (margin_per / ladder margin / risk_model.FUT_MARGIN; calendars at the spread margin). Futures
    options: debit = premium paid; credit spreads = width x mult; covered = 0.
  - FINANCING (IBKR Pro, 360-day): debit cash at EFFR + 1.5% (first $100k) / + 1.0% (to $1M) / + 0.75% (above); credit cash at EFFR - 0.5%;
    short stock pays a 0.25% general-collateral borrow fee. Cash = equity - long stock value + short stock value - option value held.
    Futures post margin but borrow no cash. EFFR = FRED daily.
  - NOT modelled: intraday margin (only closes), slippage / market impact of the larger orders (listed as a liquidity check),
    hard-to-borrow fees, IBKR discretionary house add-ons beyond the concentration test.
   python pm_backtest.py  -> backtest/pm_backtest.json + printed summary
"""
import json, math, io, urllib.request
from collections import defaultdict
from datetime import date, timedelta
from math import gcd
from pathlib import Path
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

BASE = Path(__file__).resolve().parent; W = BASE / "web" / "data"; OUT = BASE / "backtest"; OUT.mkdir(exist_ok=True)
NAV, R = 1_250_000.0, 0.04
OPT_MIN, GROUP_OFFSET = 0.375, 0.90
CONC_TOP, C30, C5 = 2, 0.30, 0.05
BROAD = (-0.08, 0.06, 0.75, "Broad-based index"); SMALL = (-0.10, 0.10, 1.50, "Small-cap index"); EQUITY = (-0.15, 0.15, 1.50, None)
TYPE = {u: BROAD for u in ("SPY", "IVV", "VOO", "QQQ", "DIA", "IWF", "IWD", "IWB", "RSP")} | {"IWM": SMALL, "IJR": SMALL}
OPT_LEGS = {"long_call": [("strike", "C", 1)], "long_put": [("strike", "P", 1)], "short_call": [("strike", "C", -1)], "short_put": [("strike", "P", -1)],
            "call_spread": [("long_strike", "C", 1), ("short_strike", "C", -1)], "put_spread": [("long_strike", "P", 1), ("short_strike", "P", -1)],
            "bull_put_spread": [("short_strike", "P", -1), ("long_strike", "P", 1)], "bear_call_spread": [("short_strike", "C", -1), ("long_strike", "C", 1)],
            "straddle": [("strike", "C", 1), ("strike", "P", 1)]}
_src = (BASE / "risk_model.py").read_text(encoding="utf-8")
import re
FUT_MARGIN = eval(re.search(r"FUT_MARGIN = (\{.*?\})", _src, re.S).group(1)) | {"ES": 25000, "NQ": 35000, "YM": 13000, "RTY": 10000}
CAL_MARGIN = eval(re.search(r"CAL_MARGIN = (\{.*?\})", _src, re.S).group(1))

def ncdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def bs(S, K, T, v, rt):
    if T <= 0 or v <= 0: return max(0.0, (S - K) if rt == "C" else (K - S))
    d1 = (math.log(S / K) + (R + v * v / 2) * T) / (v * math.sqrt(T)); d2 = d1 - v * math.sqrt(T)
    return S * ncdf(d1) - K * math.exp(-R * T) * ncdf(d2) if rt == "C" else K * math.exp(-R * T) * ncdf(-d2) - S * ncdf(-d1)
def implied(legs, S, T, target):
    f = lambda v: sum(sg * bs(S, K, T, v, rt) for K, rt, sg in legs) - target
    lo, hi = 0.01, 3.0; flo, fhi = f(lo), f(hi)
    if flo * fhi > 0: return 0.30
    for _ in range(60):
        mid = (lo + hi) / 2; fm = f(mid)
        if flo * fm <= 0: hi, fhi = mid, fm
        else: lo, flo = mid, fm
    return (lo + hi) / 2
def pts_of(d, u): return sorted({round(d + (u - d) * i / 9, 5) for i in range(10)} | {0.0})

# ---------------- ledger ----------------
P = {p["id"]: p for p in json.loads((W / "option_positions.json").read_text(encoding="utf-8"))}
H = json.loads((W / "pnl_history.json").read_text(encoding="utf-8"))["trades"]
def sess(ds):
    d = date.fromisoformat(ds); wd = d.weekday()
    return (d - timedelta(days=wd - 4)) if wd == 5 else (d + timedelta(days=1)) if wd == 6 else d
DAYS = [d.date() for d in pd.bdate_range("2026-08-03", "2026-10-16")]
rows = {}                                              # id -> {session date: row} (later original stamp wins)
for i, t in H.items():
    m = {}
    for ds in sorted(t["days"]): m[sess(ds)] = t["days"][ds]
    rows[i] = m
def is_fut(p): return p.get("asset_class") == "future"
def is_fop(p): return p.get("asset_class") == "future_option" or bool(p.get("fop_class"))
def root(p):
    c = (p.get("contract") or p.get("ticker") or "").split(".")[0].replace("=F", "")
    return re.sub(r"[FGHJKMNQUVXZ]\d{2}$", "", c)
try:                                                     # IBKR overnight what-if per structure, spread credits counted (fut_margin_probe.py, Brad 2026-10-17)
    FMI = json.loads((OUT / "fut_margin_ibkr.json").read_text(encoding="utf-8"))
except Exception:
    FMI = {"rows": {}, "asof": None}
FUT_SRC = {}
def fut_margin_per(p):
    r = FMI["rows"].get(p["id"]) or {}
    if r.get("maint_unit") is not None: FUT_SRC[p["id"]] = "IBKR overnight what-if: " + r.get("how", ""); return float(r["maint_unit"])
    FUT_SRC[p["id"]] = "desk estimate"
    if p.get("margin_per"): return float(p["margin_per"])
    if (p.get("fm_ladder") or {}).get("margin") and not p.get("contract2"): return float(p["fm_ladder"]["margin"])
    r = root(p)
    if p.get("contract2") or "calendar" in (p.get("sym") or "").lower(): return float(CAL_MARGIN.get(r, 1500))
    return float(FUT_MARGIN.get(r, 6000))
Q0 = {i: max([int(r.get("qty") or 0) for r in rows[i].values()] + [int(P[i].get("orig_qty") or 0)]) for i in rows}
ENTRY = {i: min(rows[i]) for i in rows if rows[i]}
# futures pairs -> whole units
GROUP = {}
for nm in {P[i].get("pair_ladder") for i in rows if is_fut(P[i]) and P[i].get("pair_ladder")}:
    legs = [i for i in rows if P[i].get("pair_ladder") == nm and is_fut(P[i])]; g = 0
    for i in legs: g = gcd(g, Q0[i])
    for i in legs: GROUP[i] = (nm, g)

def state(i, d):
    """last row on or before session d (carry forward over gaps)."""
    best = None
    for dd, r in rows[i].items():
        if dd <= d and (best is None or dd > best[0]): best = (dd, r)
    return best[1] if best else None
CUM = {i: {d: (state(i, d) or {}).get("pnl", 0) or 0 for d in DAYS} for i in rows}

# ---------------- prices for option underlyings + EFFR ----------------
opt_unds = sorted({P[i]["ticker"] for i in rows if P[i].get("structure") in OPT_LEGS and not is_fop(P[i]) and not is_fut(P[i])})
px = yf.download(opt_unds, start="2026-07-28", end="2026-10-18", auto_adjust=False, progress=False)["Close"]
px.index = [x.date() for x in px.index]
def spot(u, d):
    s = px[u].dropna() if u in px else pd.Series(dtype=float); s = s[[x <= d for x in s.index]]
    return float(s.iloc[-1]) if len(s) else None
try:
    raw = urllib.request.urlopen("https://fred.stlouisfed.org/graph/fredgraph.csv?id=EFFR&cosd=2026-07-01", timeout=20).read().decode()
    ef = pd.read_csv(io.StringIO(raw)); ef.columns = ["d", "v"]; ef = ef[pd.to_numeric(ef["v"], errors="coerce").notna()]
    EFFR = {date.fromisoformat(a): float(b) / 100 for a, b in zip(ef["d"], ef["v"])}; EFFR_SRC = "FRED EFFR daily"
except Exception as e:
    EFFR = {}; EFFR_SRC = f"FRED unavailable ({e}) - flat 4.00%"
def effr(d):
    ks = [k for k in EFFR if k <= d]; return EFFR[max(ks)] if ks else 0.04

# ---------------- per day x position: stress matrices at DESK size ----------------
IVM_IDX = 3
PRE = {}                                                     # d -> list of items
notes = set()
for d in DAYS:
    items = []
    for i in rows:
        r = state(i, d); p = P[i]
        if not r or int(r.get("qty") or 0) <= 0: continue
        q = int(r["qty"]); s = p.get("structure"); short = p.get("side") == "Short" or s in ("short_index", "short_call", "short_put")
        if is_fut(p):
            mark = r.get("mark"); mult = float(p.get("mult") or 1)
            notional = 0.0 if (p.get("contract2") or mark is None) else float(mark) * mult * q * (-1 if short else 1)
            items.append({"id": i, "kind": "fut", "margin": fut_margin_per(p) * q, "notional": notional, "spread": bool(p.get("contract2"))}); continue
        if is_fop(p):
            if p.get("premium_kind") == "credit" and p.get("long_strike") and p.get("short_strike"):
                mg = abs(float(p["long_strike"]) - float(p["short_strike"])) * float(p.get("mult") or 1) * q
            else: mg = 0.0
            items.append({"id": i, "kind": "fut", "margin": mg, "notional": 0.0, "spread": True}); continue
        und = p["ticker"]; dn, up, ivs, g = TYPE.get(und, EQUITY); pts = pts_of(dn, up)
        if s in ("long_equity", "short_index"):
            mk = float(r.get("mark") or p["entry_prem"]); n = q * (-1 if short else 1)
            f = lambda sh, k, n=n, mk=mk: n * mk * sh
            items.append({"id": i, "kind": "sec", "und": und, "pts": pts, "grp": g, "n_opt": 0, "mult": 1, "opt": False,
                          "M": [[f(sh, 1) for sh in pts]] * IVM_IDX, "c": {x: f(x, 1) for x in (C30, -C30, C5, -C5)},
                          "mv": n * mk, "dd": n * mk, "optval": 0.0}); continue
        if s in OPT_LEGS:
            S = spot(und, d); mk = r.get("mark")
            if S is None or mk is None: notes.add(f"{i}: no spot/mark on {d} - left out of that day's stress"); continue
            mult = float(p.get("mult") or 100); T = max((date.fromisoformat(p["expiry"]) - d).days, 0) / 365.0
            legs = [(float(p.get(k) or p.get("strike")), rt, sg) for k, rt, sg in OPT_LEGS[s]]
            hold = -1 if p.get("premium_kind") == "credit" or s.startswith("short") else 1
            ls = [(K, rt, sg * hold) for K, rt, sg in legs]; iv = implied(ls, S, T, float(mk)); n = q * hold
            v0 = sum(sg * bs(S, K, T, iv, rt) for K, rt, sg in ls)
            def f(sh, k, S=S, T=T, iv=iv, ls=ls, v0=v0, n=n, mult=mult):
                return n * mult * (sum(sg * bs(S * (1 + sh), K, T, max(0.01, iv * k), rt) for K, rt, sg in ls) - v0)
            ivms = [1.0, 1 + ivs, max(0.0, 1 - ivs)]
            items.append({"id": i, "kind": "sec", "und": und, "pts": pts, "grp": g, "n_opt": q * len(legs), "mult": mult, "opt": True,
                          "M": [[f(sh, k) for sh in pts] for k in ivms], "c": {x: f(x, 1) for x in (C30, -C30, C5, -C5)},
                          "mv": 0.0, "dd": (f(0.01, 1) - f(-0.01, 1)) / 0.02, "optval": n * mult * v0}); continue
        notes.add(f"{i}: structure {s} not modelled (held {d})")
    PRE[d] = items

def margin(items, R_):
    """PM maintenance for one day given per-trade scale factors."""
    by = defaultdict(list)
    for it in items:
        if it["kind"] == "sec": by[it["und"]].append(it)
    cls = {}
    for u, its in by.items():
        pts = its[0]["pts"]; anyopt = any(x["opt"] for x in its)
        V = [[sum(R_[x["id"]] * x["M"][k][j] for x in its) for j in range(len(pts))] for k in range(IVM_IDX if anyopt else 1)]
        vec = [min(V[k][j] for k in range(len(V))) for j in range(len(pts))]
        omin = sum(OPT_MIN * x["mult"] * x["n_opt"] * R_[x["id"]] for x in its)
        cls[u] = {"vec": vec, "req": max(-min(vec), omin), "omin": omin, "grp": its[0]["grp"]}
    tims = 0.0; groups = defaultdict(list)
    for u, c in cls.items():
        if c["grp"]: groups[c["grp"]].append(u)
        else: tims += c["req"]
    for g, us in groups.items():
        L = len(cls[us[0]]["vec"])
        net = [sum(min(0, cls[u]["vec"][j]) for u in us) + GROUP_OFFSET * sum(max(0, cls[u]["vec"][j]) for u in us) for j in range(L)]
        tims += max(-min(net), sum(cls[u]["omin"] for u in us), 0)
    cc = {u: {x: sum(R_[it["id"]] * it["c"][x] for it in its) for x in (C30, -C30, C5, -C5)} for u, its in by.items()}
    r30 = {u: max(-v[-C30], -v[C30]) for u, v in cc.items()}; top = sorted(r30, key=lambda u: -r30[u])[:CONC_TOP]
    leg = lambda u, sg: cc[u][sg * (C30 if u in top else C5)]
    conc = max(-sum(leg(u, 1) for u in cc), -sum(leg(u, -1) for u in cc), 0) if cc else 0.0
    sec = max(tims, conc); fut = sum(R_[it["id"]] * it["margin"] for it in items if it["kind"] == "fut")
    return sec + fut, sec, fut, conc > tims

def debit_rate(bal, rb):                                    # bal > 0 = amount borrowed
    t1 = min(bal, 1e5); t2 = min(max(bal - 1e5, 0), 9e5); t3 = max(bal - 1e6, 0)
    return (t1 * (rb + .015) + t2 * (rb + .01) + t3 * (rb + .0075))

LADDER = [(-0.03, 0.75), (-0.05, 0.50), (-0.08, 0.25)]           # Grant-style drawdown brake on NEW risk: drawdown from the equity peak -> size multiplier
def lad(dd):
    m = 1.0
    for lv, x in LADDER:
        if dd <= lv: m = x
    return m
def simulate(k, compound=True, exact=False, financing=True, keep=False, ladder=False):
    E = NAV; Rf = {}; out = []; prev_d = None; cash_prev = NAV; short_prev = 0.0; fin_tot = 0.0; peakE = NAV; mdd = 0.0
    for d in DAYS:
        fin = 0.0
        if prev_d is not None and financing:
            days = (d - prev_d).days; rb = effr(prev_d)
            fin = (debit_rate(-cash_prev, rb) if cash_prev < 0 else -cash_prev * max(rb - .005, 0)) * days / 360 + short_prev * .0025 * days / 360
        for i, e in ENTRY.items():                       # size each trade on its entry day off the prior close equity
            if e == d and i not in Rf:
                f = k * (E / NAV if compound else 1.0) * (lad(E / peakE - 1) if ladder else 1.0)
                if exact: Rf[i] = f
                elif i in GROUP:
                    nm, g = GROUP[i]; Rf[i] = max(1, round(g * f)) / g
                else:
                    q0 = max(Q0[i], 1); Rf[i] = max(1, round(q0 * f)) / q0
        pnl = sum(Rf[i] * (CUM[i][d] - (CUM[i][prev_d] if prev_d else 0)) for i in Rf)
        E = E + pnl - fin; fin_tot += fin
        its = PRE[d]; R_ = defaultdict(float, {i: Rf.get(i, 0) for i in (x["id"] for x in its)})
        mt, sec, fut, cb = margin(its, R_)
        smv = sum(R_[x["id"]] * x["mv"] for x in its if x["kind"] == "sec"); oval = sum(R_[x["id"]] * x["optval"] for x in its if x["kind"] == "sec")
        cash = E - smv - oval
        gross = sum(abs(R_[x["id"]] * (x["dd"] if x["kind"] == "sec" else x["notional"])) for x in its)
        short_stock = -sum(R_[x["id"]] * x["mv"] for x in its if x["kind"] == "sec" and x["mv"] < 0)
        peakE = max(peakE, E); mdd = min(mdd, E - peakE)
        out.append({"d": str(d), "E": round(E), "pnl": round(pnl), "fin": round(fin), "maint": round(mt), "sec": round(sec), "fut": round(fut),
                    "conc_binds": cb, "util": (mt / E if E > 0 else 9.99), "cash": round(cash), "gross": round(gross), "lev": (gross / E if E > 0 else None)})
        prev_d, cash_prev, short_prev = d, cash, short_stock
    res = {"k": k, "E": E, "ret": E / NAV - 1, "fin": fin_tot, "mdd": mdd, "maxutil": max(o["util"] for o in out), "days": out, "R": Rf}
    return res

def solve(target, compound=True):
    lo, hi = 0.2, 40.0
    for _ in range(40):
        mid = (lo + hi) / 2; u = simulate(mid, compound=compound)["maxutil"]
        if u > target: hi = mid
        else: lo = mid
    return simulate(lo, compound=compound)

def main():
    global PRE
    desk = simulate(1.0, compound=False, exact=True, financing=False)
    desk_f = simulate(1.0, compound=False, exact=True, financing=True)
    runs = {t: solve(t) for t in (0.50, 0.75, 1.00)}
    lad_runs = {t: simulate(runs[t]["k"], ladder=True) for t in (0.75, 1.00)}
    # futures-margin sensitivity (Brad 2026-10-17: overnight margin + spread credits) - how much the answer leans on the futures numbers
    _PRE0 = {d: list(v) for d, v in PRE.items()}; fut_sens = []
    for sc in (0.5, 0.0):
        for d, its in _PRE0.items(): PRE[d] = [dict(it, margin=it["margin"] * sc) if it["kind"] == "fut" else it for it in its]
        for t in (0.50, 1.00):
            r = solve(t); pk = max(r["days"], key=lambda o: o["util"])
            fut_sens.append({"scale": sc, "target": t, "k": round(r["k"], 2), "ret_pct": round(r["ret"] * 100, 1), "peak_day": pk["d"]})
    PRE.update(_PRE0)

    def summ(nm, r):
        ds = r["days"]; worst = min(ds, key=lambda o: o["pnl"]); best = max(ds, key=lambda o: o["pnl"])
        peak = max(ds, key=lambda o: o["util"]); levs = [o["lev"] for o in ds if o["lev"] is not None]
        pk = NAV; mddp = 0.0
        for o in ds: pk = max(pk, o["E"]); mddp = min(mddp, o["E"] / pk - 1)
        return {"name": nm, "k": round(r["k"], 2), "end_equity": round(r["E"]), "pnl": round(r["E"] - NAV), "ret_pct": round(r["ret"] * 100, 1),
                "financing": round(r["fin"]), "max_dd": round(r["mdd"]), "max_dd_pct": round(mddp * 100, 1),
                "worst_day": [worst["d"], worst["pnl"]], "best_day": [best["d"], best["pnl"]],
                "peak_util_pct": round(peak["util"] * 100, 1), "peak_util_day": peak["d"], "avg_util_pct": round(sum(o["util"] for o in ds) / len(ds) * 100, 1),
                "days_util_over_90": sum(o["util"] > .9 for o in ds), "conc_binds_days": sum(o["conc_binds"] for o in ds),
                "lev_avg": round(sum(levs) / len(levs), 2), "lev_max": round(max(levs), 2), "min_cash": min(o["cash"] for o in ds)}
    S = [summ("Desk as booked (no financing)", desk), summ("Desk as booked + IBKR financing", desk_f)] + [summ(f"PM {int(t*100)}% of equity", r) for t, r in runs.items()]     + [summ(f"PM {int(t*100)}% + drawdown brake", r) for t, r in lad_runs.items()]
    # liquidity check: biggest scaled option / futures orders at the 100% run
    R100 = runs[1.00]["R"]
    liq = sorted([{"id": i, "sym": P[i].get("sym", "")[:60], "desk_qty": Q0[i], "scaled_qty": round(Q0[i] * R100[i]),
                   "kind": "future" if is_fut(P[i]) else "fop" if is_fop(P[i]) else "option" if P[i].get("structure") in OPT_LEGS else "stock"}
                  for i in R100 if P[i].get("structure") in OPT_LEGS or is_fut(P[i]) or is_fop(P[i])], key=lambda x: -x["scaled_qty"])[:15]
    res = {"asof": str(date.today()), "window": [str(DAYS[0]), str(DAYS[-1])], "trades": len(rows), "effr_src": EFFR_SRC, "summary": S,
           "curves": {"desk": [(o["d"], o["E"]) for o in desk["days"]], **{f"pm{int(t*100)}": [(o["d"], o["E"], round(o["util"] * 100, 1), o["lev"] and round(o["lev"], 2)) for o in r["days"]] for t, r in runs.items()},
                      **{f"pm{int(t*100)}_lad": [(o["d"], o["E"], round(o["util"] * 100, 1), o["lev"] and round(o["lev"], 2)) for o in r["days"]] for t, r in lad_runs.items()}},
           "desk_days": desk["days"], "liquidity": liq, "notes": sorted(notes), "method": __doc__,
           "fut_sens": fut_sens, "fut_margin": {"ibkr_asof": FMI.get("asof"), "ibkr_session": FMI.get("session"), "src": FUT_SRC,
                          "n_ibkr": sum(v.startswith("IBKR") for v in FUT_SRC.values()), "n_est": sum(v == "desk estimate" for v in FUT_SRC.values())}}
    (OUT / "pm_backtest.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for s in S: print(json.dumps(s))
    print("liquidity (100% run):"); [print("  ", x) for x in liq[:10]]
    print("notes:", len(notes)); [print("  ", n) for n in sorted(notes)[:15]]
    last = desk["days"][-1]; print("desk 1x on", last["d"], "maint", last["maint"], "sec", last["sec"], "fut", last["fut"], "gross", last["gross"])


if __name__ == "__main__":
    main()
