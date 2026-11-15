"""weekly_strategy.py - the WEEKLY UNUSUAL MOVES STRATEGY (Brad 2026-11-15: "now lets only build out a model based on weekly triggers and
probability trade ideas from our list").

Same list (the Unusual Moves universe: rc_hist stocks / ETFs / bond ETFs / futures, pairs ratios, main indexes; yields in bp), on WEEKLY bars
(last close of each calendar week, Friday; the week in progress is never used).
  TRIGGERS (each ranked against the instrument's own weekly values, causal - each week only against the weeks before it):
    wk     = the week's return                       w4 = the 4-week return
    wrun   = the current run of up (or down) weeks vs every completed run on the same side (20+ runs)
    Window from 2021-01-01 (post-COVID; weekly samples are thin, so the daily screen's 2023 start would leave ~8 tail weeks a side) with a
    52-week warm-up, so ranks start in 2022. Tails 10% / 2.5% / 1% each side.
  PROBABILITY IDEAS: each trigger tested long AND short at 1, 2 and 4 weeks on the instrument's own earlier tail weeks of the same lens and side
    (episodes >= 2 weeks apart), house model: time-weighted analogs (tw_model), weighted base of every week in the window, truth test edge >= +5 pts
    and one-sided p < 0.10 on the effective n, favourable median > 0. Best pass = the idea; DURATION = its horizon in weeks.
  TEF GATE, STRUCTURE (option_picker: liquid, 8-16% wide, OI >= 100), 20/30/30/20 P/L and the ladder replayed on past episodes (weekly closes -
    coarser than the live ladder) exactly as unusual_strategy.py.
Outputs PRIVATE: backtest/weekly_strategy.json, backtest/strategy_dash_weekly/{summary,trades,ladder}.json, reports/Weekly_Strategy_<week>.csv.
   python weekly_strategy.py
"""
import bisect, csv, json, math, sys, warnings
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
warnings.filterwarnings("ignore")
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import ma_stretch_lab as MSL, tw_model as TW, option_picker as OP
from regime_blend import SEMIS, MEMORY, ENERGY
from synthetic_symbols import SYNTHETIC

START, WARM, HZ, GAPW = pd.Timestamp("2021-01-01"), 52, (1, 2, 4), 2
TIERS = ((0.99, "1%"), (0.975, "2.5%"), (0.90, "10%"))
LENSES = {"wk": "Weekly return", "wrun": "Consecutive weeks", "w4": "4-week return"}
INDEXES = {"^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones", "^RUT": "Russell 2000", "^VIX": "VIX", "^MOVE": "MOVE (bond vol)",
           "^IRX": "US 3m yield", "^FVX": "US 5y yield", "^TNX": "US 10y yield", "^TYX": "US 30y yield", "^N225": "Nikkei 225", "^STOXX50E": "Euro Stoxx 50",
           "^FTSE": "FTSE 100", "^HSI": "Hang Seng", "DX-Y.NYB": "US dollar index"}
YIELDS = {"^IRX", "^FVX", "^TNX", "^TYX"}; VOLX = ("^VIX", "^MOVE", "^VVIX", "VXX", "UVXY", "VIXY")
PROXY = {"^GSPC": "SPY", "^NDX": "QQQ", "^RUT": "IWM", "^DJI": "DIA", "^N225": "EWJ", "^STOXX50E": "FEZ", "^FTSE": "EWU", "^HSI": "EWH", "DX-Y.NYB": "UUP"}
YFUT = {"^FVX": "ZF=F", "^TNX": "ZN=F", "^TYX": "ZB=F"}
NEO = {"CRWV", "NBIS", "IREN", "APLD", "CIFR", "WULF", "CORZ", "GLXY"}; AI = {"ORCL", "VRT", "ANET", "DELL", "PLTR", "SMCI", "HPE"}
SEMI = set(SEMIS) | set(MEMORY) | set(SYNTHETIC["SMHEW"]["members"]); ENER = {t for t in ENERGY if "=" not in t}
FUTFAM = {**{r: "Energy futures" for r in ("CL", "HO", "RB", "NG", "BZ")}, **{r: "Metals futures" for r in ("GC", "SI", "HG", "PL", "PA")},
          **{r: "Grain futures" for r in ("ZC", "ZW", "KE", "ZS", "ZL", "ZM")}, **{r: "Livestock futures" for r in ("LE", "HE", "GF")},
          **{r: "Softs futures" for r in ("KC", "SB", "CC", "CT", "OJ")}, **{r: "Rates futures" for r in ("ZT", "ZF", "ZN", "ZB", "UB", "GBL", "GBM", "GBS", "GBX")}}
FMULT = {"CL": 1000, "BZ": 1000, "HO": 42000, "RB": 42000, "NG": 10000, "HG": 25000, "GC": 100, "SI": 5000, "PL": 50, "PA": 100, "HE": 400, "LE": 400,
         "GF": 500, "ZC": 50, "ZS": 50, "ZW": 50, "KE": 50, "ZL": 600, "ZM": 100, "KC": 375, "SB": 1120, "CT": 500, "CC": 10, "OJ": 150,
         "ZT": 2000, "ZF": 1000, "ZN": 1000, "ZB": 1000, "UB": 1000, "GBL": 1000, "GBM": 1000, "GBS": 1000, "GBX": 1000}
FR = [.2, .3, .3, .2]

# ── universe (the daily screen's) ──
S = MSL.load_universe()
try:
    ix = yf.download(list(INDEXES), start="2019-06-01", auto_adjust=True, progress=False)["Close"]; ix.index = pd.to_datetime(ix.index).tz_localize(None)
    for t, nm in INDEXES.items():
        if t in ix and ix[t].notna().sum() > 400: S[t] = {"c": ix[t].dropna(), "g": "index", "label": nm}
except Exception as e:
    print(f"  indexes not loaded: {e}")
for k in [k for k in list(S) if "/" in k and k.split("/")[1] + "/" + k.split("/")[0] in S and k > k.split("/")[1] + "/" + k.split("/")[0]]: S.pop(k, None)
try: SECTOR = {x["t"]: x.get("sector") or "" for x in json.loads((BASE / "web/data/earnings_universe.json").read_text(encoding="utf-8"))["stocks"]}
except Exception: SECTOR = {}
try: EC = json.loads((BASE / "web/data/earnings_calendar.json").read_text(encoding="utf-8")).get("names", {})
except Exception: EC = {}
try: ACC = json.loads((BASE / "live/account.json").read_text(encoding="utf-8")); NAV = float(ACC.get("nlv") or 0); FX = ACC.get("fx") or {}
except Exception: NAV, FX = 0.0, {}
try:
    import flash; HELD = {}
    for h in flash.held_book(): HELD.setdefault(h["sym"], h["dir"])
except Exception: HELD = {}

def cluster_of(t, x):
    g = x["g"]
    if g == "ratios": return "Ratio spreads" + (f" · {x['fam']}" if x.get("fam") else "")
    if g == "futures": return FUTFAM.get(t.replace("=F", ""), "Futures")
    if g == "index": return "Rates" if t in YIELDS else "Volatility" if t in VOLX else "Indexes"
    if g == "bond_etfs": return "Bond ETFs"
    if t in NEO: return "Neoclouds"
    if t in SEMI: return "Semis & memory"
    if t in AI: return "AI infrastructure"
    if t in ENER: return "Energy"
    if g == "equity_etfs": return "Equity ETFs"
    return SECTOR.get(t) or "Other stocks"

# the last COMPLETED week = the most recent Friday on or before the last stock close (a Monday-Thursday run uses the week before)
lasts = pd.Series([x["c"].dropna().index[-1] for x in S.values() if x["g"] == "stocks" and len(x["c"].dropna())])
last_close = lasts.value_counts().idxmax()
WEEK = last_close - pd.Timedelta(days=(last_close.weekday() - 4) % 7)
print(f"weekly_strategy: {len(S)} instruments, week ending {WEEK.date()} (last close {last_close.date()})")

def weekly(c):
    c = c[~c.index.duplicated()].sort_index()
    w = c.groupby(c.index.to_period("W-FRI")).last(); w.index = w.index.end_time.normalize()
    return w[w.index <= WEEK]

def causal_pct(vals, warm=WARM):
    srt, pct = [], np.full(len(vals), np.nan)
    for i, v in enumerate(vals):
        if not np.isfinite(v): continue
        if len(srt) >= warm:
            lo, hi = bisect.bisect_left(srt, v), bisect.bisect_right(srt, v); pct[i] = (lo + 0.5 * (hi - lo)) / len(srt)
        bisect.insort(srt, v)
    return pct

def run_pct(cc, idx, warm_runs=20):
    d = np.sign(np.diff(cc)); run = np.zeros(len(cc)); out = np.full(len(cc), np.nan); done = {1: [], -1: []}; cur = 0
    for i in range(1, len(cc)):
        s = d[i - 1]
        if s == 0: nxt = 0
        elif cur != 0 and np.sign(cur) == s: nxt = cur + s
        else:
            if cur != 0 and idx[i - 1] >= START: bisect.insort(done[int(np.sign(cur))], abs(cur))
            nxt = s
        cur = nxt; run[i] = cur
        if cur != 0 and idx[i] >= START:
            pool = done[int(np.sign(cur))]
            if len(pool) >= warm_runs:
                share = (len(pool) - bisect.bisect_left(pool, abs(cur))) / len(pool); out[i] = 1 - share if cur > 0 else share
    return run, out

def tier(lens, p, v):
    if not np.isfinite(p): return None, None
    if lens == "wrun":
        if v == 0: return None, None
        share = (1 - p) if v > 0 else p
        for th, lab in TIERS:
            if share <= 1 - th: return ("up" if v > 0 else "down"), lab
        return None, None
    for th, lab in TIERS:
        if p >= th: return "up", lab
        if p <= 1 - th: return "down", lab
    return None, None

# ── triggers ──
flags, n_eval, stale = [], 0, 0
for t, x in S.items():
    c = x["c"].dropna()
    if len(c) < 300: continue
    w = weekly(c)
    if not len(w) or w.index[-1] != WEEK: stale += 1; continue
    w = w[w.index >= START - pd.Timedelta(days=35)]
    bp = t in YIELDS
    if len(w) < WARM + 30: continue
    cc = w.values.astype(float); idx = w.index; N = len(cc)
    if x["g"] not in ("ratios", "index") and np.nanstd(np.diff(np.log(cc))) * math.sqrt(52) * 100 < 3: continue
    n_eval += 1
    def fwd(k, h): return None if k + h >= N else ((cc[k + h] - cc[k]) if bp else (cc[k + h] / cc[k] - 1) * 100)
    r1 = np.full(N, np.nan); r1[1:] = (cc[1:] - cc[:-1]) if bp else (cc[1:] / cc[:-1] - 1) * 100
    r4 = np.full(N, np.nan); r4[4:] = (cc[4:] - cc[:-4]) if bp else (cc[4:] / cc[:-4] - 1) * 100
    inwin = idx >= START
    def ranked(v):
        p = np.full(N, np.nan); wi = np.flatnonzero(inwin); p[wi] = causal_pct(v[wi]); return p
    run, rp = run_pct(cc, idx)
    L = {"wk": (r1, ranked(r1)), "w4": (r4, ranked(r4)), "wrun": (run, rp)}
    wb = {}
    for h in HZ:
        fs = [(fwd(k, h), TW.tw(idx[k])) for k in range(N - h) if inwin[k]]; fs = [(f, ww) for f, ww in fs if f is not None]
        tot = sum(ww for _, ww in fs) or 1
        wb[h] = {"long": sum(ww for f, ww in fs if f > 0) / tot * 100, "short": sum(ww for f, ww in fs if f < 0) / tot * 100,
                 "sd": float(np.std([f for f, _ in fs])) if fs else None}
    jump = (t not in VOLX) and not bp and (c.tail(63).pct_change().abs() > .5).any()
    e = EC.get(t) or {}; nxt = (e.get("next") or {}).get("date")
    for lens, (val, pct) in L.items():
        side, tr = tier(lens, pct[-1], val[-1])
        if not side: continue
        eps, last = [], -99
        for k in range(N - 1):
            sd, _ = tier(lens, pct[k], val[k])
            if sd == side and k - last >= GAPW:
                eps.append([str(idx[k].date())] + [fwd(k, h) for h in range(1, 5)]); last = k
        v = float(val[-1])
        flags.append(dict(t=t, label=x.get("label", t), cls=x["g"], cluster=cluster_of(t, x), lens=lens, lens_label=LENSES[lens], side=side, tier=tr,
                          move=None if lens == "wrun" else round(v, 2), run=int(v) if lens == "wrun" else None, unit="bp" if bp else "%", pct=round(float(pct[-1]) * 100, 1),
                          px=round(float(cc[-1]), 4), vol1y=None if bp else round(float(np.std(np.diff(np.log(cc[-53:]))) * math.sqrt(52) * 100), 1),
                          eps=eps, wbase=wb, next_report=nxt, held=HELD.get(t, ""), suspect=bool(jump)))
print(f"  {n_eval} ranked, {stale} without a close for the week, {len(flags)} weekly triggers")

# ── probability test + TEF gate ──
def test(f):
    best, reads = None, []
    for dirn, sg in (("long", 1), ("short", -1)):
        for h in HZ:
            ev = [(e[0], e[h]) for e in f["eps"] if e[h] is not None]
            if len(ev) < 5: continue
            vals = [v for _, v in ev]; wts = [TW.tw(d) for d, _ in ev]
            favm, favw, p25, p75, neff = TW.wstats(vals, wts, sg); bfw = f["wbase"][h][dirn]
            ok, edge, p = TW.truth(favw, bfw, neff)
            reads.append(dict(dir=dirn, h=h, n=len(ev), win=round(favw, 1), base=round(bfw, 1), edge=edge, p=round(p, 4), med=round(favm, 2), passed=bool(ok and favm > 0),
                              fade=(f["side"] == "up" and dirn == "short") or (f["side"] == "down" and dirn == "long")))
    ps = [r for r in reads if r["passed"]]
    if ps:
        best = max(ps, key=lambda r: (r["edge"], -r["p"])); best["consistent"] = sum(1 for r in ps if r["dir"] == best["dir"])
    return best

def vehicle(f, dirn):
    t, g = f["t"], f["cls"]
    if g in ("stocks", "equity_etfs", "bond_etfs"): return dict(kind="stock", sym=t, dirn=dirn, note="")
    if g == "futures": return dict(kind="future", sym=t.replace("=F", ""), dirn=dirn, note="front-month outright")
    if g == "ratios":
        a, b = t.split("/"); leg = lambda z: None if z in SYNTHETIC else (PROXY.get(z) if z.startswith("^") or z in PROXY else z)
        a2, b2 = leg(a), leg(b)
        if not a2 or not b2: return None
        return dict(kind="pair", sym=f"{a2}/{b2}", dirn=dirn, legs=(a2, b2) if dirn == "long" else (b2, a2), note="equal dollars")
    if t in YFUT: return dict(kind="future", sym=YFUT[t][:-2], dirn="short" if dirn == "long" else "long", note=f"yields {'up' if dirn == 'long' else 'down'}")
    if t in PROXY: return dict(kind="stock", sym=PROXY[t], dirn=dirn, note=f"ETF proxy for {f['label']}")
    return None

def wk_exit(h): return (WEEK + pd.Timedelta(weeks=h)).date()

ideas = []
for f in flags:
    if f["suspect"]: continue
    b = test(f)
    if not b: continue
    v = vehicle(f, b["dir"]); ex = wk_exit(b["h"])
    sz = TW.blend_size(b["win"], b["base"], b["n"], b["med"])
    ern = bool(f["next_report"]) and str(WEEK.date()) < f["next_report"] <= str(ex)
    checks = [("House test (time-weighted, edge >= 5 pts, p < 0.10)", True, f"{b['win']:.0f}% vs {b['base']:.0f}% normal, p {b['p']:.3f}, {b['n']} episodes"),
              ("Behavioural stress reversal (fades the unusual week)", b["fade"], "fade" if b["fade"] else "continuation - off-mandate for TEF"),
              ("Brier size > 0 (house band)", sz["blend"] > 0, f"{sz['blend'] * 100:.0f}% of NAV"),
              ("No earnings inside the hold", not ern, f"reports {f['next_report']}" if ern else "clear"),
              ("Tradeable vehicle", v is not None, v["sym"] if v else "no vehicle"),
              ("Does not fight the book", not (f["held"] or "").endswith("long" if b["dir"] == "short" else "short"), f["held"] or "not held")]
    ideas.append(dict(f, **{k: b[k] for k in ("dir", "h", "win", "base", "edge", "p", "n", "med", "fade", "consistent")}, size=sz["blend"], exit_date=str(ex), vehicle=v, checks=checks))

best_by = {}
for i in sorted(ideas, key=lambda i: (-i["edge"], i["p"])):
    k = ((i["vehicle"] or {}).get("sym") or i["t"], (i["vehicle"] or {}).get("dirn") or i["dir"])
    if k in best_by: best_by[k].setdefault("also", []).append(f"{i['t']} {i['lens_label']}")
    else: best_by[k] = i
dirs = {}
for (s_, d_) in best_by: dirs.setdefault(s_, set()).add(d_)
for (s_, d_), i in best_by.items():
    if len(dirs[s_]) > 1: i["checks"].append(("No conflicting read on the same name", False, "also passes the other way"))
lead = {}
for i in sorted(best_by.values(), key=lambda i: (-i["edge"], i["p"])):
    pre = all(ok for _, ok, _ in i["checks"]); k = (i["cluster"], i["dir"])
    if pre and k in lead: i["checks"].append(("One bet per cluster", False, f"same bet as {lead[k]}"))
    else:
        i["checks"].append(("One bet per cluster", True, "leads its group" if pre else "-"))
        if pre: lead[k] = i["t"]
    i["tef"] = all(ok for _, ok, _ in i["checks"])

def replay(eps, sg, h, tk, l1, l2):
    lad, hold = [], []
    for e in eps:
        path = [e[d] for d in range(1, h + 1)]
        if any(x is None for x in path): continue
        sold = pnl = 0.0; ti = 0; l1d = False
        for x in path:
            m = x * sg
            while ti < 4 and m >= tk[ti]: pnl += FR[ti] * tk[ti]; sold += FR[ti]; ti += 1
            if sold >= .999: break
            if not l1d and m <= -l1: q = min(.2, 1 - sold); pnl -= q * l1; sold += q; l1d = True
            if m <= -l2 and sold < .999: pnl -= (1 - sold) * l2; sold = 1.0; break
        if sold < .999: pnl += (1 - sold) * path[-1] * sg
        lad.append(pnl); hold.append(path[-1] * sg)
    st = lambda v: None if not v else dict(n=len(v), avg=round(float(np.mean(v)), 2), win=round(100 * sum(p > 0 for p in v) / len(v)))
    return st(lad), st(hold)

for i in best_by.values():
    v = i["vehicle"]
    if not v: continue
    sg = 1 if i["dir"] == "long" else -1; bp = i["unit"] == "bp"
    if v["kind"] == "stock":
        tk, l1, l2, how = [4, 8, 12, 16], 3, 6, "house stock rungs"
    else:
        sd = i["wbase"][i["h"]]["sd"] or 0
        tk, l1, l2, how = [round(sd * k, 2) for k in (.5, 1, 1.5, 2)], round(sd * .6, 2), round(sd * 1.2, 2), f"rungs on the {i['h']}-week sigma ({sd:.2f}{'bp' if bp else '%'})"
    i["ladder_basis"] = how
    i["replay"], i["hold"] = replay(i["eps"], sg, i["h"], tk, l1, l2)
    px = i["px"]
    if v["kind"] == "stock" and v["sym"] != i["t"]:
        try:
            pk = pd.read_pickle(BASE / "cache/scan_rangeclose.pkl")["Close"]; px = float(pk[v["sym"]].dropna().iloc[-1])
        except Exception: pass
    i["entry_px"] = round(px, 4)
    notional = NAV * i["size"] if (NAV and i["tef"]) else 0.0
    if v["kind"] == "future":
        m = FMULT.get(v["sym"]); fxm = FX.get("EUR", 1.1) if v["sym"].startswith("GB") else 1.0
        if m and px > 0:
            cval = px * m * fxm; n_ct = int(notional / cval) if notional else 0
            i["contracts"] = n_ct; notional = cval * max(n_ct, 1)
            i["sizing_note"] = f"{n_ct} contracts" if n_ct else f"house size below one contract (${cval:,.0f}); P/L for ONE contract"
    i["structure"] = "No trade - " + next(n for n, ok, d in i["checks"] if not ok).split(" (")[0].lower() if not i["tef"] else ""
    if i["tef"]:
        if v["kind"] == "stock":
            o, why = OP.pick(v["sym"], v["dirn"], "debit" if (i.get("vol1y") or 0) >= 30 else "credit", wk_exit(i["h"]), NAV, i["size"])
            i["option"] = o
            alt = f"{'buy' if v['dirn'] == 'long' else 'short'} {v['sym']} stock"
            i["structure"] = (f"{o['name']}, {pd.Timestamp(o['expiry']):%b %d} ({o['kind']} {o['mid']:.2f} mid on {o['width']:g} wide = {o['pct_width']}%; {o['contracts']} spreads, "
                              f"max loss ${o['max_loss_usd']:,} / gain ${o['max_gain_usd']:,}) - or {alt}") if o else f"No liquid spread ({why}) - {alt}"
            if not o: i["option_why"] = why
            if px > 0: i["shares"] = int(notional / px)
        elif v["kind"] == "future": i["structure"] = f"{v['dirn'].capitalize()} {v['sym']} front-month future ({v['note']})"
        else: i["structure"] = f"Pair: buy {v['legs'][0]} / sell {v['legs'][1]}, equal dollars"
    levels, cum = [], 0
    for lab, mv, fr in (("T1", tk[0], .2), ("T2", tk[1], .3), ("T3", tk[2], .3), ("T4", tk[3], .2), ("L1", -l1, .2), ("L2", -l2, .8)):
        price = None if bp else round(px * (1 + sg * mv / 100), 4 if abs(px) < 20 else 2)   # ratios / small futures need 4 decimals; pl = None if bp else notional * fr * mv / 100
        levels.append(dict(rung=lab, move=mv, price=price, sell_frac=int(fr * 100), pl_usd=None if pl is None else round(pl)))
    i["levels"] = levels; i["notional_usd"] = round(notional)
    if not bp:
        i["best_case_usd"] = round(notional * sum(f * t for f, t in zip(FR, tk)) / 100); i["worst_case_usd"] = round(-notional * (.2 * l1 + .8 * l2) / 100)

trades = sorted(best_by.values(), key=lambda i: (not i["tef"], -i["edge"], i["p"]))
out = {"week": str(WEEK.date()), "built": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "n_eval": n_eval, "n_flags": len(flags), "n_pass": len(trades),
       "n_tef": sum(i["tef"] for i in trades), "trades": [{k: v for k, v in i.items() if k != "eps"} for i in trades]}
(BASE / "backtest/weekly_strategy.json").write_text(json.dumps(out, default=str), encoding="utf-8")
D = BASE / "backtest" / "strategy_dash_weekly"; D.mkdir(exist_ok=True)
meta = [{"label": "Built by", "value": "weekly_strategy.py (weighted_ad)"}, {"label": "Week ending", "value": str(WEEK.date())}]
meta_code = meta + [{"label": "weekly_strategy.py", "value": Path(__file__).read_text(encoding="utf-8"), "type": "code", "lang": "python"}]
trows, lrows = [], []
for i in trades:
    v = i.get("vehicle") or {}; fail = next(((n, d) for n, ok, d in i["checks"] if not ok), ("", "")); rp, hd = i.get("replay") or {}, i.get("hold") or {}
    trows.append({"symbol": i["t"], "trade": f"{i['dir'].capitalize()} {v.get('sym') or i['t']}", "direction": i["dir"], "lens": i["lens_label"],
                  "signal": (f"{abs(i['run'])} {'up' if i['run'] > 0 else 'down'} weeks in a row" if i["lens"] == "wrun" else f"{i['side']} {i['move']:+.2f}{'bp' if i['unit'] == 'bp' else '%'}"),
                  "tail": i["tier"], "tef": "PASS" if i["tef"] else "FAIL", "failed_check": fail[0].split(" (")[0], "failed_detail": fail[1], "fade": "fade" if i["fade"] else "continuation",
                  "hold_weeks": i["h"], "exit_date": i["exit_date"], "structure": i.get("structure", ""), "win_pct": round(i["win"], 1), "normal_pct": round(i["base"], 1),
                  "edge_pts": i["edge"], "p": round(i["p"], 3), "episodes": i["n"], "horizons_agreeing": i["consistent"], "median_pct": i["med"], "size_pct_nav": round(i["size"] * 100, 1),
                  "notional_usd": i.get("notional_usd", 0), "sizing_note": i.get("sizing_note", ""), "shares": i.get("shares"), "entry_px": i.get("entry_px"),
                  "all_takes_usd": i.get("best_case_usd"), "both_stops_usd": i.get("worst_case_usd"), "ladder_avg_pct": rp.get("avg"), "ladder_win_pct": rp.get("win"),
                  "hold_avg_pct": hd.get("avg"), "hold_win_pct": hd.get("win"), "held": i["held"], "cluster": i["cluster"], "also": ", ".join(i.get("also") or []),
                  # execution fields (Brad 2026-11-15: a dashboard to execute the ideas 'in a very readable fashion')
                  "vehicle": v.get("sym") or i["t"], "kind": v.get("kind") or "", "unit": i["unit"], "contracts": i.get("contracts"),
                  "opt_name": (i.get("option") or {}).get("name"), "opt_kind": (i.get("option") or {}).get("kind"), "opt_expiry": (i.get("option") or {}).get("expiry"),
                  "opt_mid": (i.get("option") or {}).get("mid"), "opt_natural": (i.get("option") or {}).get("natural"), "opt_width": (i.get("option") or {}).get("width"),
                  "opt_spreads": (i.get("option") or {}).get("contracts"), "opt_max_loss_usd": (i.get("option") or {}).get("max_loss_usd"), "opt_max_gain_usd": (i.get("option") or {}).get("max_gain_usd"),
                  "opt_legs": " | ".join(f"{l['side'].upper()} {l['k']:g} {l['type']} (bid {l['bid']:.2f} / ask {l['ask']:.2f}, OI {l['oi']:,}, delta {l['delta']})" for l in (i.get("option") or {}).get("legs", [])),
                  "opt_why": i.get("option_why", ""), "pair_buy": (v.get("legs") or ["", ""])[0], "pair_sell": (v.get("legs") or ["", ""])[1]})
    if i["tef"]:
        cum = 0
        for x in i.get("levels", []):
            if x["rung"][0] == "T": cum += x["pl_usd"] or 0
            lrows.append({"key": f"{i['t']}|{x['rung']}", "symbol": i["t"], "trade": f"{i['dir'].capitalize()} {v.get('sym') or i['t']}", "rung": x["rung"], "price": x["price"],
                          "move": x["move"], "sell_pct": x["sell_frac"], "pl_usd": x["pl_usd"], "takes_cum_usd": cum if x["rung"][0] == "T" else None})
for fn, rows_ in (("summary.json", [{"week": str(WEEK.date()), "flags": len(flags), "pass_test": len(trades), "pass_tef": out["n_tef"], "built": out["built"]}]),
                  ("trades.json", trows), ("ladder.json", lrows)):
    (D / fn).write_text(json.dumps({"rows": rows_, "meta": meta_code if fn == "trades.json" else meta}, default=str), encoding="utf-8")
# IDEA LEDGER ONLY (Brad 2026-11-15: 'yes run it, ledger only'): every house-test pass, public file with NO book data - 'tef' here is the gate
# without the book check (held positions never go to web/). horizon in sessions (weeks x 5). Never the funnel, Flash, Testing Hub or Auto Zone.
pub = []
for i in trades:
    tef_x = all(ok for n, ok, _ in i["checks"] if not n.startswith("Does not fight the book"))
    pub.append(dict(t=i["t"], dir=i["dir"], h=i["h"] * 5, weeks=i["h"], win=round(i["win"], 1), base=round(i["base"], 1), n=i["n"], med=i["med"], px=i["px"],
                    edge=i["edge"], p=round(i["p"], 4), lens=i["lens"], side=i["side"], tier=i["tier"], cluster=i["cluster"], tef=tef_x, fade=i["fade"],
                    signal=f"Weekly unusual {i['side']} {i['lens_label'].lower()} ({i['tier']} tail), {i['dir']} {i['h']}w" + (" - TEF pass" if tef_x else "")))
(BASE / "web/data/weekly_unusual.json").write_text(json.dumps({"asof": str(WEEK.date()), "ideas": pub}, default=str), encoding="utf-8")
cp = BASE / "reports" / f"Weekly_Strategy_{WEEK.date()}.csv"
try: open(cp, "a").close()
except PermissionError: cp = cp.with_name(cp.stem + f"_{pd.Timestamp.now():%H%M}.csv"); print(f"  CSV open elsewhere - writing {cp.name}")
with open(cp, "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=list(trows[0].keys()) if trows else ["symbol"]); w.writeheader(); [w.writerow(r) for r in trows]
print(f"weekly_strategy {WEEK.date()}: {len(flags)} triggers -> {len(trades)} ideas pass the house test -> {out['n_tef']} pass the TEF gate; saved {cp.name}")
for i in trades[:30]:
    rp = i.get("replay") or {}
    print(f"  {'TEF ' if i['tef'] else '    '}{i['t']:<11} {i['dir']:<5} {i['lens_label']:<17} {i['h']}w {i['win']:.0f}/{i['base']:.0f} e{i['edge']:+d} p{i['p']:.3f} n{i['n']:<3} hz{i['consistent']} "
          f"size {i['size'] * 100:.0f}% | ladder {rp.get('avg', '-')}% ({rp.get('win', '-')}%) | {i.get('structure', '')[:70] if i['tef'] else next(d for n, ok, d in i['checks'] if not ok)}")
