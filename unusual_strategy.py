"""unusual_strategy.py - the UNUSUAL MOVES STRATEGY (Brad 2026-11-13: "build out a recommended trading strategy utilizing these studies - include
duration expected, structure and if it passes the gating for the TEF model. Then create a dashboard list with the 20/30/30/20 model of profit/loss
for download").

Reads the screen's private output (backtest/unusual_moves.json + backtest/unusual_episodes.json, from unusual_moves.py) and, for every flag:
  1. TESTS it both ways (long and short) at 5 / 10 / 21 sessions on the instrument's own earlier tail days of the same lens and side
     (episodes >= 5 sessions apart, since 2023), with the HOUSE model: time-weighted analogs (tw_model: 2026+ x10, Tariffs x8, Apr 2023 x6,
     earlier x1), the weighted base of every session in the window for that side, truth test = edge >= +5 pts and one-sided p < 0.10 on the
     effective n, favourable median > 0. The best passing direction + horizon is the idea; DURATION = that horizon (exit date = asof + h sessions).
  2. TEF GATE (all must hold): house test passes; it is a BEHAVIOURAL STRESS REVERSAL (fade the unusual move: up -> short, down -> long);
     Brier size > 0 (tw_model.blend_size, house band); no earnings inside the hold; a tradeable vehicle; clean data; one bet per cluster
     (the strongest idea in each group + direction leads, the rest read 'same bet as X'). A continuation pass is OFF-MANDATE and fails the gate.
  3. STRUCTURE (STORM launch prefs): single stocks / ETFs (indexes via their ETF proxy) -> debit spread when 1y vol >= 30% (call spread long /
     put spread short), credit spread when lower (bull put long / bear call short), 8-16% wide, indicative strikes rounded to likely listed
     levels; futures -> the front-month outright; ratio spreads -> the pair, equal dollars; yields -> the Treasury future the other way.
     Never a naked short option.
  4. 20/30/30/20 P/L MODEL on the stock / futures / pair expression: stocks + ETFs = house rungs (takes +4/+8/+12/+16% selling 20/30/30/20 of
     the position, L1 -3% sells 20%, L2 -6% sells the rest; mirrored for shorts); futures, ratios and yields = the macro rungs on the
     instrument's own h-session sigma (takes every 0.5 sigma, L1 at -0.6 sigma, L2 at -1.2 sigma). Dollar P/L at each rung from the house size
     on live NLV; plus the SAME ladder replayed on every past episode (daily CLOSES only - the live ladder fires on intraday highs/lows, so this
     is conservative on takes and on stops), against simply holding to the time exit.
A screen-derived idea still obeys the house rule: fails the test = no size, no structure, no levels.
Outputs (PRIVATE - live NLV and dollar sizes): backtest/unusual_strategy.json, reports/Unusual_Strategy_<asof>.csv.
   python unusual_strategy.py
"""
import csv, json, math, sys
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import tw_model as TW

LIVE = "--live" in sys.argv          # Brad 2026-11-13: the same test with today's forming bar (unusual_moves.py --live -> backtest/live/)
SRC = BASE / "backtest" / ("live" if LIVE else "")
SUF = "_h21" if "--h21" in sys.argv else ""
U = json.loads((SRC / "unusual_moves.json").read_text(encoding="utf-8"))
E = json.loads((SRC / "unusual_episodes.json").read_text(encoding="utf-8"))["eps"]
ASOF = pd.Timestamp(U["asof"])
try: NAV = float(json.loads((BASE / "live/account.json").read_text(encoding="utf-8")).get("nlv") or 0)
except Exception: NAV = 0.0
H21 = "--h21" in sys.argv           # Brad 2026-11-13: "stretching our TEF modeling out 21 days with testing" - every idea judged at 21 sessions only
HZ = (21,) if H21 else (5, 10, 21)
# $ per 1.0 of the quoted price per contract (deploy_kelly_tranche.FUT_MULT; softs per CENT as Yahoo / IBKR quote them; Eurex in EUR)
FMULT = {"CL": 1000, "BZ": 1000, "HO": 42000, "RB": 42000, "NG": 10000, "HG": 25000, "GC": 100, "SI": 5000, "PL": 50, "PA": 100, "HE": 400, "LE": 400,
         "GF": 500, "ZC": 50, "ZS": 50, "ZW": 50, "KE": 50, "ZL": 600, "ZM": 100, "KC": 375, "SB": 1120, "CT": 500, "CC": 10, "OJ": 150,
         "ZT": 2000, "ZF": 1000, "ZN": 1000, "ZB": 1000, "UB": 1000, "GBL": 1000, "GBM": 1000, "GBS": 1000, "GBX": 1000}
try: FX = json.loads((BASE / "live/account.json").read_text(encoding="utf-8")).get("fx") or {}
except Exception: FX = {}
PROXY = {"^GSPC": "SPY", "^NDX": "QQQ", "^RUT": "IWM", "^DJI": "DIA", "^N225": "EWJ", "^STOXX50E": "FEZ", "^FTSE": "EWU", "^HSI": "EWH", "DX-Y.NYB": "UUP"}
YFUT = {"^FVX": "ZF=F", "^TNX": "ZN=F", "^TYX": "ZB=F"}
try:
    PK = pd.read_pickle(BASE / "cache/scan_rangeclose.pkl")["Close"]
except Exception:
    PK = None

def bdays(d, n): return (d + pd.tseries.offsets.BDay(n)).date()
def step(px): return .5 if px < 25 else 1 if px < 100 else 2.5 if px < 200 else 5 if px < 500 else 10
def strike(px, x): s = step(px); return round(round(x / s) * s, 2)
def monthly_after(d):
    """third Friday of the first month whose third Friday is after d."""
    y, m = d.year, d.month
    for _ in range(3):
        first = date(y, m, 1); fri = first + pd.Timedelta(days=(4 - first.weekday()) % 7 + 14)
        if fri > d: return fri
        m = m + 1 if m < 12 else 1; y = y + (1 if m == 1 else 0)
    return None

def test(eps, wbase, side):
    """both directions x 3 horizons on the house model -> list of reads; best = passing, favourable median, highest edge."""
    out = []
    for dirn, sg in (("long", 1), ("short", -1)):
        for h in HZ:
            ev = [(e[0], e[h]) for e in eps if e[h] is not None]
            if len(ev) < 5: continue
            vals = [v for _, v in ev]; wts = [TW.tw(d) for d, _ in ev]
            favm, favw, p25, p75, neff = TW.wstats(vals, wts, sg)
            bfw = (wbase.get(str(h)) or wbase.get(h) or {}).get(dirn)
            if bfw is None: continue
            ok, edge, p = TW.truth(favw, bfw, neff)
            out.append(dict(dir=dirn, sg=sg, h=h, n=len(ev), neff=round(neff, 1), win=round(favw, 1), base=round(bfw, 1), edge=edge, p=round(p, 4),
                            med=round(favm, 2), p25=round(p25, 2), p75=round(p75, 2), passed=bool(ok and favm > 0),
                            fade=(side == "up" and dirn == "short") or (side == "down" and dirn == "long")))
    passed = [o for o in out if o["passed"]]
    best = max(passed, key=lambda o: (o["edge"], -o["p"])) if passed else None
    if best: best["consistent"] = sum(1 for o in passed if o["dir"] == best["dir"])
    return best, out

def vehicle(r, dirn):
    t, g = r["t"], r["class"]
    if g in ("stocks", "equity_etfs", "bond_etfs"): return dict(kind="stock", sym=t, dirn=dirn, note="")
    if g == "futures": return dict(kind="future", sym=t.replace("=F", ""), dirn=dirn, note="front-month outright")
    if g == "ratios":
        a, b = t.split("/")
        from synthetic_symbols import SYNTHETIC
        leg = lambda z: None if z in SYNTHETIC else (PROXY.get(z) if z.startswith("^") or z in PROXY else z)   # a synthetic basket is not one ticket
        a2, b2 = leg(a), leg(b)
        if not a2 or not b2: return None                       # a volatility / yield index leg has no clean vehicle
        note = "equal dollars" + (f"; {a}->{a2}" if a2 != a else "") + (f"; {b}->{b2}" if b2 != b else "")
        return dict(kind="pair", sym=f"{a2}/{b2}", dirn=dirn, legs=(a2, b2) if dirn == "long" else (b2, a2), note=note)
    if t in YFUT: return dict(kind="future", sym=YFUT[t].replace("=F", ""), dirn="short" if dirn == "long" else "long", note=f"yields {'up' if dirn == 'long' else 'down'} = {YFUT[t][:2]} {'down' if dirn == 'long' else 'up'}")
    if t in PROXY: return dict(kind="stock", sym=PROXY[t], dirn=dirn, note=f"ETF proxy for {r['label']} (the evidence is the index's)")
    return None

def proxy_px(sym, fallback):
    if PK is not None and sym in PK.columns:
        s = PK[sym].dropna()
        if len(s) and s.index[-1] >= ASOF: return float(s.iloc[-1])
    return fallback

import option_picker as OP
def structure(v, r, px, best):
    """liquid, properly spaced spreads from the live chain (option_picker); the indicative version below only if the chain gives nothing."""
    if v["kind"] == "stock":
        vol = r.get("vol1y") or 0
        s_, why = OP.pick(v["sym"], v["dirn"], "debit" if vol >= 30 else "credit", bdays(ASOF, best["h"]), NAV, best.get("size_frac", 0))
        best["option"] = s_; best["option_why"] = why
        alt = f"{'buy' if v['dirn'] == 'long' else 'short'} {v['sym']} stock"
        if s_:
            return (f"{s_['name']}, {pd.Timestamp(s_['expiry']):%b %d} expiry ({s_['kind']} {s_['mid']:.2f} mid / {s_['natural']:.2f} natural on a {s_['width']:g} width = {s_['pct_width']}%; "
                    f"{s_['contracts']} spread{'s' if s_['contracts'] != 1 else ''}, max loss ${s_['max_loss_usd']:,} / max gain ${s_['max_gain_usd']:,}) - or {alt}"), pd.Timestamp(s_["expiry"]).date()
        return f"No liquid spread ({why}) - {alt}", None
    return _structure_old(v, r, px, best)

def _structure_old(v, r, px, best):
    if v["kind"] == "future": return f"{v['dirn'].capitalize()} {v['sym']} front-month future" + (f" ({v['note']})" if v["note"] else ""), None
    if v["kind"] == "pair":
        a, b = v["legs"]; return f"Pair: buy {a} / sell {b}, equal dollars", None
    vol = r.get("vol1y") or 0; w = min(16, max(8, round(2 * abs(best["med"]))))
    exp = monthly_after(bdays(ASOF, best["h"]))
    if vol >= 30:
        if v["dirn"] == "long":
            k1, k2 = strike(px, px), strike(px, px * (1 + w / 100)); s = f"Buy the {k1:g}/{k2:g} call spread"
        else:
            k1, k2 = strike(px, px), strike(px, px * (1 - w / 100)); s = f"Buy the {k1:g}/{k2:g} put spread"
        kind = "debit"
    else:
        if v["dirn"] == "long":
            k1 = strike(px, px * 0.97); k2 = strike(px, k1 * (1 - w / 100)); s = f"Sell the {k1:g}/{k2:g} bull put spread"
        else:
            k1 = strike(px, px * 1.03); k2 = strike(px, k1 * (1 + w / 100)); s = f"Sell the {k1:g}/{k2:g} bear call spread"
        kind = "credit"
    return (f"{s}, {exp:%b %d} expiry ({kind}; 1y vol {vol:.0f}%, {w}% wide) - or {'buy' if v['dirn'] == 'long' else 'short'} {v['sym']} stock"), exp

def rungs(v, r, best):
    """(takes %, L1 %, L2 %) in the trade's favour, as % of the entry price (sigma ladders in % too; yields in bp of yield)."""
    if v["kind"] == "stock": return [4, 8, 12, 16], 3, 6, "house stock rungs"
    sd = (r.get("sdh") or {}).get(str(best["h"])) or (r.get("sdh") or {}).get(best["h"])
    if not sd: return None
    u = "bp of yield" if r["t"] in YFUT else "%"
    return [round(sd * k, 2) for k in (.5, 1, 1.5, 2)], round(sd * .6, 2), round(sd * 1.2, 2), f"macro rungs on the {best['h']}-session sigma ({sd:.2f}{'bp' if u != '%' else '%'})"

FR = [.2, .3, .3, .2]
def replay(eps, sg, h, tk, l1, l2):
    """the 20/30/30/20 ladder on each past episode's daily closes -> % of position; and simply holding to h."""
    lad, hold = [], []
    for e in eps:
        path = [e[d] for d in range(1, h + 1)]
        if any(x is None for x in path): continue
        sold, pnl, ti, l1d = 0.0, 0.0, 0, False
        for d, x in enumerate(path, 1):
            m = x * sg
            while ti < 4 and m >= tk[ti]: pnl += FR[ti] * tk[ti]; sold += FR[ti]; ti += 1
            if sold >= 0.999: break
            if not l1d and m <= -l1 and sold < 0.999:
                q = min(0.2, 1 - sold); pnl -= q * l1; sold += q; l1d = True
            if m <= -l2 and sold < 0.999: pnl -= (1 - sold) * l2; sold = 1.0; break
        if sold < 0.999: pnl += (1 - sold) * path[-1] * sg
        lad.append((e[0], pnl)); hold.append((e[0], path[-1] * sg))
    def st(xs):
        if not xs: return None
        v = [p for _, p in xs]; w = [TW.tw(d) for d, _ in xs]
        return dict(n=len(v), avg=round(float(np.mean(v)), 2), med=round(float(np.median(v)), 2), win=round(100 * sum(p > 0 for p in v) / len(v)),
                    tw_avg=round(float(np.average(v, weights=w)), 2), worst=round(float(min(v)), 2), best=round(float(max(v)), 2))
    return st(lad), st(hold)

ideas = []
for r in U["rows"]:
    eps = E.get(f"{r['t']}|{r['lens']}") or []
    best, reads = test(eps, r.get("wbase") or {}, r["side"])
    base = dict(t=r["t"], label=r.get("label"), cls=r["class"], cluster=r["cluster"], lens=r["lens"], lens_label=r["lens_label"], what=r.get("what"),
                side=r["side"], tier=r["tier"], move=r.get("move"), unit=r.get("unit"), pct=r["pct"], px=r["px"], held=r.get("held") or "", earnings=r.get("earnings") or "",
                reads=reads)
    if not best:
        ideas.append(dict(base, status="fails", why="No direction passes the house test at 5, 10 or 21 sessions (edge >= 5 pts, p < 0.10, favourable median)."))
        continue
    exit_d = bdays(ASOF, best["h"])
    sz = TW.blend_size(best["win"], best["base"], best["n"], best["med"])
    v = vehicle(r, best["dir"])
    nxt = r.get("next_report")
    ern_in = bool(nxt) and str(ASOF.date()) < nxt <= str(exit_d)
    checks = [("House test (time-weighted, edge >= 5 pts, p < 0.10)", True, f"{best['win']:.0f}% vs {best['base']:.0f}% normal, p {best['p']:.3f}, {best['n']} episodes"),
              ("Behavioural stress reversal (fades the unusual move)", best["fade"], "fade" if best["fade"] else "continuation - off-mandate for TEF"),
              ("Brier size > 0 (house band)", sz["blend"] > 0, f"{sz['blend'] * 100:.0f}% of NAV ({sz['tier']})"),
              ("No earnings inside the hold", not ern_in, f"reports {nxt}" if ern_in else "clear"),
              ("Tradeable vehicle", v is not None, (v["sym"] + (f" ({v['note']})" if v and v.get("note") else "")) if v else "no vehicle (volatility / bill index)"),
              ("Clean data", True, "no >50% day, no roll-sized day"),
              ("Does not fight the book", not (r.get("held") or "").endswith("long" if best["dir"] == "short" else "short"), r.get("held") or "not held")]
    idea = dict(base, status="passes", dir=best["dir"], h=best["h"], exit_date=str(exit_d), win=best["win"], base_rate=best["base"], edge=best["edge"], p=best["p"],
                n=best["n"], neff=best["neff"], med=best["med"], p25=best["p25"], p75=best["p75"], fade=best["fade"], size=sz["blend"], tier=sz["tier"], brier=sz["brier"],
                checks=checks, vehicle=v, consistent=best.get("consistent", 1))
    ideas.append(idea)

# one trade per name + direction (the strongest lens leads; the others are noted), then one bet per cluster + direction among gate-eligible ideas
passes = [i for i in ideas if i["status"] == "passes"]
best_by = {}
for i in sorted(passes, key=lambda i: (-i["edge"], i["p"])):
    vv = i.get("vehicle") or {}
    k = (vv.get("sym") or i["t"], vv.get("dirn") or i["dir"])
    if k in best_by: best_by[k]["also"] = best_by[k].get("also", []) + [f"{i['t']} {i['lens_label']}"]; i["status"] = "merged"
    else: best_by[k] = i
# the same vehicle passing BOTH ways (e.g. short on a 5-day run, long on an opening gap) = conflicting reads: neither trades
_dirs = {}
for (sym_, d_), i in best_by.items(): _dirs.setdefault(sym_, set()).add(d_)
for (sym_, d_), i in best_by.items():
    if len(_dirs[sym_]) > 1: i["checks"].append(("No conflicting read on the same name", False, f"{sym_} also passes the other way"))
lead = {}
for i in sorted(best_by.values(), key=lambda i: (-i["edge"], i["p"])):
    gate_pre = all(ok for _, ok, _ in i["checks"])
    k = (i["cluster"], i["dir"])
    if gate_pre and k in lead:
        i["checks"].append(("One bet per cluster", False, f"same bet as {lead[k]}"))
    else:
        i["checks"].append(("One bet per cluster", True, "leads its group" if gate_pre else "-"))
        if gate_pre: lead[k] = i["t"]
    i["tef"] = all(ok for _, ok, _ in i["checks"])

# structure + ladder + P/L for every distinct passing idea (gate-failing ones are shown with the reason, and still carry their record)
for i in best_by.values():
    v = i["vehicle"]
    if not v: continue
    px = proxy_px(v["sym"], i["px"]) if (v["kind"] == "stock" and v["sym"] != i["t"]) else i["px"]
    i["entry_px"] = round(px, 4)
    i["size_frac"] = i["size"]
    U_ROW = next(r for r in U["rows"] if r["t"] == i["t"] and r["lens"] == i["lens"])
    st, exp = (structure if i["tef"] else _structure_old)(v, U_ROW, px, i)        # live chain only for trades that pass the gate
    i["structure"] = st if i["tef"] else "No trade - " + next(n for n, ok, d in i["checks"] if not ok).split(" (")[0].lower()
    i["structure_if_gated"] = st
    i["expiry"] = str(exp) if exp else None
    rg = rungs(v, U_ROW, i)
    if not rg: continue
    tk, l1, l2, how = rg; i["ladder_basis"] = how
    sg = 1 if v["dirn"] == "long" else -1
    eps = E.get(f"{i['t']}|{i['lens']}") or []
    i["replay"], i["hold"] = replay(eps, 1 if i["dir"] == "long" else -1, i["h"], tk, l1, l2)
    notional = NAV * i["size"] if (NAV and i["tef"]) else 0.0
    i["contracts"] = None
    if v["kind"] == "future":                          # whole contracts; under one contract at house size -> the P/L of ONE contract, labelled
        root = v["sym"]; m = FMULT.get(root); fx = FX.get("EUR", 1.1) if root.startswith("GB") else 1.0
        if m and px > 0:
            cval = px * m * fx; n_ct = int(notional / cval) if notional else 0
            i["contracts"] = n_ct; i["contract_value_usd"] = round(cval)
            notional = cval * max(n_ct, 1)
            i["sizing_note"] = (f"{n_ct} contract{'s' if n_ct != 1 else ''} at the house size" if n_ct else
                                f"the house size ({i['size'] * 100:.0f}% of NAV) is below one contract (${cval:,.0f}); P/L shown for ONE contract")
    yld = i["t"] in YFUT
    levels = []
    for j, (lab, pct_, fr) in enumerate([("T1", tk[0], .2), ("T2", tk[1], .3), ("T3", tk[2], .3), ("T4", tk[3], .2), ("L1", -l1, .2), ("L2", -l2, .8)]):
        price = None if yld else round(px * (1 + sg * pct_ / 100), 4 if abs(px) < 20 else 2)   # ratios / copper need 4 decimals (Nov 16: GDXJ/GLD L1 = L2 = 0.26)
        pl = notional * fr * (pct_ / 100) if not yld else None
        levels.append(dict(rung=lab, move_pct=pct_ if not yld else None, move_bp=pct_ if yld else None, price=price, sell_frac=int(fr * 100),
                           pl_usd=None if pl is None else round(pl), action=("Take " if lab[0] == "T" else "Stop ") + f"{int(fr * 100)}%" + (" (the rest)" if lab == "L2" else "")))
    i["levels"] = levels; i["notional_usd"] = round(notional)
    if not yld:
        i["best_case_usd"] = round(notional * sum(f * t / 100 for f, t in zip(FR, tk)))
        i["worst_case_usd"] = round(-notional * (0.2 * l1 + 0.8 * l2) / 100)
        i["best_case_pct"] = round(sum(f * t for f, t in zip(FR, tk)), 2); i["worst_case_pct"] = round(-(0.2 * l1 + 0.8 * l2), 2)
    if v["kind"] == "stock" and i["tef"] and px > 0: i["shares"] = int(notional / px)

trades = sorted([i for i in best_by.values()], key=lambda i: (not i["tef"], -i["edge"], i["p"]))
out = {"asof": U["asof"], "built": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "nav_used": bool(NAV), "n_flags": len(U["rows"]),
       "n_pass_test": len(best_by), "n_tef": sum(i["tef"] for i in trades), "n_fail": sum(1 for i in ideas if i["status"] == "fails"),
       "trades": [{k: v for k, v in i.items() if k not in ("reads",)} for i in trades]}
(SRC / f"unusual_strategy{SUF}.json").write_text(json.dumps(out, default=str, separators=(",", ":")), encoding="utf-8")
# CSV: one row per idea with the ladder spread across columns
cp = BASE / "reports" / f"Unusual_Strategy_{U['asof']}{'_live_' + str(U.get('live_at', '')).replace(':', '') if LIVE else ''}{SUF}.csv"
cols = ["asof", "symbol", "vehicle", "direction", "lens", "signal", "tier", "rank", "tef_gate", "failed_check", "hold_sessions", "exit_date", "structure", "expiry",
        "win_pct", "normal_pct", "edge_pts", "p", "episodes", "median_pct", "size_pct_nav", "notional_usd", "entry_px", "shares"]
for lab in ("T1", "T2", "T3", "T4", "L1", "L2"): cols += [f"{lab}_price", f"{lab}_move", f"{lab}_sell_pct", f"{lab}_pl_usd"]
cols += ["all_takes_usd", "both_stops_usd", "ladder_replay_avg_pct", "ladder_replay_win_pct", "hold_avg_pct", "hold_win_pct", "ladder_basis", "held", "earnings"]
with open(cp, "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(cols)
    for i in trades:
        fail = next((n for n, ok, _ in i["checks"] if not ok), "")
        row = [U["asof"], i["t"], (i.get("vehicle") or {}).get("sym", ""), i["dir"], i["lens_label"], f"{i['side']} {i['what']} {i['move']}{i['unit']}", i["tier"], i["pct"],
               "PASS" if i["tef"] else "FAIL", fail, i["h"], i["exit_date"], i.get("structure_if_gated", ""), i.get("expiry") or "", i["win"], i["base_rate"], i["edge"], i["p"],
               i["n"], i["med"], round(i["size"] * 100, 1), i.get("notional_usd", 0), i.get("entry_px", ""), i.get("shares", "")]
        lv = {x["rung"]: x for x in i.get("levels", [])}
        for lab in ("T1", "T2", "T3", "T4", "L1", "L2"):
            x = lv.get(lab) or {}
            row += [x.get("price", ""), x.get("move_pct") if x.get("move_pct") is not None else x.get("move_bp", ""), x.get("sell_frac", ""), x.get("pl_usd", "")]
        rp, hd = i.get("replay") or {}, i.get("hold") or {}
        row += [i.get("best_case_usd", ""), i.get("worst_case_usd", ""), rp.get("avg", ""), rp.get("win", ""), hd.get("avg", ""), hd.get("win", ""), i.get("ladder_basis", ""), i["held"], i["earnings"]]
        w.writerow(row)
print(f"unusual_strategy {U['asof']}: {len(U['rows'])} flags -> {len(best_by)} distinct ideas pass the house test ({out['n_fail']} flag reads fail) -> {out['n_tef']} pass the TEF gate; NAV {'live' if NAV else 'missing'}")
for i in trades[:25]:
    rp = i.get("replay") or {}
    print(f"  {'TEF ' if i['tef'] else '    '}{i['t']:<12} {i['dir']:<5} {i['lens_label']:<16} h{i['h']:<2} {i['win']:.0f}/{i['base_rate']:.0f} e{i['edge']:+d} p{i['p']:.3f} n{i['n']:<3} "
          f"size {i['size'] * 100:.0f}% | ladder {rp.get('avg', '-')}% ({rp.get('win', '-')}% win) | {'' if i['tef'] else next(d for n, ok, d in i['checks'] if not ok)}")
print("saved", cp)

# ── dashboard files (the private 'Unusual Moves Strategy' dashboard): {rows, meta}; Sources on the dashboard downloads each as CSV ──
D = BASE / "backtest" / (("strategy_dash_live" if LIVE else "strategy_dash") + SUF); D.mkdir(exist_ok=True)
meta = [{"label": "Built by", "value": "unusual_strategy.py (weighted_ad) from the Unusual Moves screen"}, {"label": "Session", "value": U["asof"]},
        {"label": "Model", "value": "house time-weighted truth test (edge >= 5 pts, p < 0.10) at 5/10/21 sessions, both directions; TEF gate; Brier house band on live NLV"}]
def fx(v, d=2): return None if v is None else round(float(v), d)
trows, lrows = [], []
for i in trades:
    fail = next(((n, d) for n, ok, d in i["checks"] if not ok), ("", ""))
    rp, hd = i.get("replay") or {}, i.get("hold") or {}
    v = i.get("vehicle") or {}
    trows.append({"symbol": i["t"], "label": i.get("label") or i["t"], "vehicle": v.get("sym", ""), "direction": i["dir"], "trade": f"{i['dir'].capitalize()} {v.get('sym') or i['t']}",
                  "lens": i["lens_label"], "signal": f"{i['side'].capitalize()} {i['what']}" + ("" if i["move"] is None else f" {i['move']:+.2f}{'bp' if i['unit'] == 'bp' else '%'}"),
                  "tail": i["tier"], "rank": fx(i["pct"], 1), "cluster": i["cluster"], "tef": "PASS" if i["tef"] else "FAIL",
                  "failed_check": fail[0].split(" (")[0], "failed_detail": fail[1], "fade": "fade" if i["fade"] else "continuation",
                  "hold_sessions": i["h"], "exit_date": i["exit_date"], "structure": i.get("structure_if_gated", ""), "expiry": i.get("expiry") or "",
                  "win_pct": fx(i["win"], 1), "normal_pct": fx(i["base_rate"], 1), "edge_pts": i["edge"], "p": fx(i["p"], 3), "episodes": i["n"],
                  "horizons_agreeing": i.get("consistent", 1), "median_pct": fx(i["med"]), "size_pct_nav": fx(i["size"] * 100, 1), "tier_name": i["tier"] if False else i.get("tier"),
                  "notional_usd": i.get("notional_usd", 0), "contracts": i.get("contracts"), "sizing_note": i.get("sizing_note", ""), "entry_px": i.get("entry_px"),
                  "shares": i.get("shares"), "all_takes_usd": i.get("best_case_usd"), "both_stops_usd": i.get("worst_case_usd"),
                  "all_takes_pct": i.get("best_case_pct"), "both_stops_pct": i.get("worst_case_pct"),
                  "ladder_avg_pct": rp.get("avg"), "ladder_win_pct": rp.get("win"), "ladder_worst_pct": rp.get("worst"), "hold_avg_pct": hd.get("avg"), "hold_win_pct": hd.get("win"),
                  "ladder_basis": i.get("ladder_basis", ""), "held": i["held"], "earnings": i["earnings"], "also": ", ".join(i.get("also") or []),
                  "option_legs": " / ".join(f"{l['side']} {l['k']:g}{l['type'][0].upper()} {l['bid']:.2f}x{l['ask']:.2f} OI {l['oi']:,}" for l in ((i.get("option") or {}).get("legs") or [])),
                  "option_contracts": (i.get("option") or {}).get("contracts"), "option_max_loss_usd": (i.get("option") or {}).get("max_loss_usd"),
                  "option_max_gain_usd": (i.get("option") or {}).get("max_gain_usd"), "option_note": (i.get("option") or {}).get("note") or i.get("option_why") or ""})
    if i["tef"]:
        cum = 0
        for x in i.get("levels", []):
            if x["rung"][0] == "T": cum += x["pl_usd"] or 0
            lrows.append({"key": f"{i['t']}|{x['rung']}", "symbol": i["t"], "trade": f"{i['dir'].capitalize()} {v.get('sym') or i['t']}", "rung": x["rung"], "action": x["action"],
                          "price": x["price"], "move": x["move_pct"] if x["move_pct"] is not None else x["move_bp"], "move_unit": "%" if x["move_pct"] is not None else "bp",
                          "sell_pct": x["sell_frac"], "pl_usd": x["pl_usd"], "takes_cum_usd": cum if x["rung"][0] == "T" else None})
summ = [{"asof": U["asof"] + ((f" close (Yahoo closing prices, read {U.get('live_at')} ET)" if str(U.get("live_at") or "") >= "16:15" else f" (intraday, prices at {U.get('live_at')} ET - not a close)") if LIVE else " close"), "flags": len(U["rows"]), "pass_test": len(trades), "pass_tef": sum(i["tef"] for i in trades),
         "built": out["built"], "nav_live": bool(NAV)}]
for fn, rows_ in (("summary.json", summ), ("trades.json", trows), ("ladder.json", lrows)):
    (D / fn).write_text(json.dumps({"rows": rows_, "meta": meta}, default=str), encoding="utf-8")
print("dashboard files:", D, len(trows), "trades,", len(lrows), "ladder rows")
