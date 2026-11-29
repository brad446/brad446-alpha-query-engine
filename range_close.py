"""
Range-Close Reversals — daily close-location-in-range scanner
=============================================================
For the top 250 stocks + top 75 ETFs by market cap (rangeclose_universe.json),
measure, for the latest session, where price CLOSED inside its own daily range
and how far the close sits from the day's extremes — in two frames:

  Family 1 · close location IN THE RANGE (unitless, fraction of H-L)
     off-high   = (C - H)/(H - L)     ~0 = closed on its high,  -1 = on its low
     up-from-low= (C - L)/(H - L)      1 = closed on its high,   0 = on its low   (= "close-in-range", 0..100%)

  Family 2 · close vs the extremes in RETURN space (the reversal magnitude)
     % from low  = (C - L)/L           how far it rallied off the low
     % from high = (C - H)/H           how far it faded from the high  (<=0)

The signal gets interesting when a name trades DOWN (or UP) sharply versus the
prior close, then reverses to settle far from that extreme:

     low excursion  = (L - Cprev)/Cprev   (how deep it went intraday)
     high excursion = (H - Cprev)/Cprev

  Bullish reversal (hammer)  = deep low excursion, close high in range
        score = (-low_exc) * clr        [only when the low broke below prior close]
  Bearish reversal (star)    = high excursion spike, close low in range
        score = ( high_exc) * (1-clr)   [only when the high ran above prior close]

Universe: web/data/rangeclose_universe.json (build_rangeclose_universe.py, weekly).
Data: yfinance OHLC via the shared scan cache.  Output: web/range_close.html
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _scan_fetch, _write_candidates)

INTRADAY = bool(os.environ.get("AQ_INTRADAY"))
# two outputs from one script: equities/ETFs → range_close.html · commodities+spreads → commodities.html
MODE = "commodities" if "--commodities" in sys.argv else "equities"
COMMO = (MODE == "commodities")
WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#0E7C86"
GRN, RED, INK, MUT = "#1B7A43", "#B22222", "#12303A", "#6B7A82"

# ── universe ──────────────────────────────────────────────────────────────────
UNI_FP = WEB / "data" / "rangeclose_universe.json"
if not UNI_FP.exists():
    sys.exit("rangeclose_universe.json missing — run build_rangeclose_universe.py first.")
_uni = json.loads(UNI_FP.read_text(encoding="utf-8"))
STOCKS = [s for s, _ in _uni["stocks"]]
ETFS   = [s for s, _ in _uni["etfs"]]
CLS    = {**{s: "Stock" for s in STOCKS}, **{s: "ETF" for s in ETFS}}
tickers = STOCKS + ETFS
print(f"Universe: {len(STOCKS)} stocks + {len(ETFS)} ETFs (cap-ranked {_uni['asof']})")

# ── commodities (IBKR continuous futures — only present when the gateway is up) ──
# roots collide with equity tickers (CL=Colgate, HE=Hawaiian El.) so the fetch namespaces
# them with the Yahoo-style "=F" suffix; COMMODITIES holds the roots the IBKR fetch pulls.
_CMDTY_ROOTS = {"CL": "WTI Crude", "NG": "Nat Gas", "RB": "RBOB Gasoline", "HO": "Heating Oil",
                "GC": "Gold", "SI": "Silver", "HG": "Copper", "PL": "Platinum", "PA": "Palladium",
                "ZC": "Corn", "ZW": "Wheat", "ZS": "Soybeans", "ZL": "Soybean Oil", "ZM": "Soybean Meal",
                "KC": "Coffee", "SB": "Sugar", "CT": "Cotton", "CC": "Cocoa",
                "LE": "Live Cattle", "HE": "Lean Hogs"}
COMMODITIES = list(_CMDTY_ROOTS)
CMDTY_NAME = {k + "=F": v for k, v in _CMDTY_ROOTS.items()}      # keyed by the display ticker (CL=F …)
_SECTOR = {"CL": "Energy", "NG": "Energy", "RB": "Energy", "HO": "Energy",
           "GC": "Metals", "SI": "Metals", "HG": "Metals", "PL": "Metals", "PA": "Metals",
           "ZC": "Grains", "ZW": "Grains", "ZS": "Grains", "ZL": "Grains", "ZM": "Grains",
           "KC": "Softs", "SB": "Softs", "CT": "Softs", "CC": "Softs", "LE": "Meats", "HE": "Meats"}
CMDTY_SECTOR = {k + "=F": v for k, v in _SECTOR.items()}         # keyed by display ticker

# calendar spreads: Energy + Ags only (front-vs-deferred, IBKR combo OHLC in POINTS).
# Spreads are mostly negative / cross zero, so the %-based reversal signals DON'T apply —
# these get their own browsable section (close-in-range + 2Y-range percentile + price chart).
CAL_SPREAD_EXCH = {"CL": "NYMEX", "NG": "NYMEX", "RB": "NYMEX", "HO": "NYMEX",
                   "ZC": "CBOT", "ZW": "CBOT", "ZS": "CBOT", "ZL": "CBOT", "ZM": "CBOT"}
CAL_GROUP = {"CL": "Energy", "NG": "Energy", "RB": "Energy", "HO": "Energy",
             "ZC": "Grains", "ZW": "Grains", "ZS": "Grains", "ZL": "Grains", "ZM": "Grains"}

# ── fetch OHLC ────────────────────────────────────────────────────────────────
# NOTE: the yfinance feed settles the newest daily bar in the bulk/historical endpoint
# a session late (a freshly-closed bar shows only on a single live single-ticker query,
# not for bulk access), so `asof` here is the most recent SETTLED close. The scanner
# picks up a new session automatically once the feed settles it (usually by the nightly).
print(f"Fetching OHLC ({MODE})...")
import ib_fetch
if COMMO:
    # commodities page: outright continuous futures only (IBKR), no equities
    _cf = ib_fetch.futures_many(COMMODITIES, duration="2 Y")
    if _cf is None:
        sys.exit("commodities mode needs IBKR up (no futures returned).")
    H, L, C, O = _cf["High"].copy(), _cf["Low"].copy(), _cf["Close"].copy(), _cf["Open"].copy()
    if not INTRADAY:
        # drop a FORMING Globex bar (same rule as daily_testing --commodities, 2026-10-28): a run before the ~17:15 ET settle - the
        # 06:30 morning refresh, a manual morning rebuild - otherwise reads tonight's half-formed session as a finished range-close day
        _now = pd.Timestamp.now(); _settle = _now.normalize()                 # machine clock = ET
        if (_now.hour, _now.minute) < (17, 15): _settle -= pd.Timedelta(days=1)
        while _settle.weekday() >= 5: _settle -= pd.Timedelta(days=1)
        _mask = C.index.normalize() <= _settle
        if _mask.any() and not _mask.all():
            print(f"dropped unsettled globex bar(s): {[str(d.date()) for d, m in zip(C.index, _mask) if not m]} -> settled close {C.index[_mask][-1].date()}")
            H, L, C, O = H.loc[_mask], L.loc[_mask], C.loc[_mask], O.loc[_mask]
    tickers = list(C.columns)
    CLS = {t: CMDTY_SECTOR.get(t, "Commodity") for t in tickers}     # grp = sector
    asof = C.dropna(how="all").index[-1]
else:
    raw = _scan_fetch(sorted(set(tickers)), "scan_rangeclose", INTRADAY)
    H, L, C, O = raw["High"].copy(), raw["Low"].copy(), raw["Close"].copy(), raw["Open"].copy()
    # overlay IBKR's reliable recent bars (settles the newest close immediately; Yahoo lags a session)
    try:
        (H, L, C, O), _ibok = ib_fetch.merge_tail((H, L, C, O), list(tickers), days=12)
        if _ibok: print("IBKR fresh-tail merged (settled bars)")
    except Exception as _e:
        print("IBKR merge skipped:", _e)
    asof = C["SPY"].dropna().index[-1] if "SPY" in C.columns else C.dropna(how="all").index[-1]
print(f"Fetched, asof {asof.date()}")

# ── commodity calendar spreads (browsable; own section, own units) ──────────────
SPREADS = []
SPD_DIR = WEB / "data" / "cal_spd"
try:
    import ib_fetch as _ibf
    if COMMO and _ibf.port_open():
        SPD_DIR.mkdir(parents=True, exist_ok=True)
        _sy = pd.Timestamp.today().strftime("%Y%m%d")
        _sf, _smeta = _ibf.spreads_many(CAL_SPREAD_EXCH, _sy, duration="2 Y", per_anchor=3)
        if _sf is not None:
            sH, sL, sC, sO = _sf["High"], _sf["Low"], _sf["Close"], _sf["Open"]
            if not INTRADAY:                                              # same forming-Globex-bar rule as the outrights (2026-10-28)
                _now = pd.Timestamp.now(); _settle = _now.normalize()
                if (_now.hour, _now.minute) < (17, 15): _settle -= pd.Timedelta(days=1)
                while _settle.weekday() >= 5: _settle -= pd.Timedelta(days=1)
                _m = sC.index.normalize() <= _settle
                sH, sL, sC, sO = sH.loc[_m], sL.loc[_m], sC.loc[_m], sO.loc[_m]
            for k in sC.columns:
                cser = sC[k].dropna()
                if len(cser) < 2:
                    continue
                d = cser.index[-1]
                try:
                    o, h, l, c = float(sO[k].loc[d]), float(sH[k].loc[d]), float(sL[k].loc[d]), float(cser.iloc[-1])
                    cprev = float(cser.iloc[-2])
                except (KeyError, ValueError, TypeError):
                    continue
                if not np.isfinite([o, h, l, c, cprev]).all() or h <= l:
                    continue
                clr = (c - l) / (h - l)
                pctile = float((cser <= c).mean()) * 100          # where today sits in its own history
                lo2y, hi2y = float(cser.min()), float(cser.max())
                m = _smeta.get(k, {})
                SPREADS.append(dict(t=k, label=m.get("label", k), root=m.get("root", ""),
                                    grp=CAL_GROUP.get(m.get("root", ""), "—"),
                                    close=c, chg=c - cprev, rng=h - l, clr=clr,
                                    pctile=pctile, lo2y=lo2y, hi2y=hi2y, n=len(cser),
                                    stale=(d.normalize() != asof.normalize())))
                # per-spread 2Y series for the click-through price chart
                sub = pd.DataFrame({"o": sO[k], "h": sH[k], "l": sL[k], "c": sC[k]}).dropna()
                rec = {"t": k, "label": m.get("label", k), "root": m.get("root", ""),
                       "dates": [x.strftime("%Y-%m-%d") for x in sub.index],
                       "o": [round(v, 4) for v in sub["o"]], "h": [round(v, 4) for v in sub["h"]],
                       "l": [round(v, 4) for v in sub["l"]], "c": [round(v, 4) for v in sub["c"]]}
                (SPD_DIR / f"{k}.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8")
            print(f"Calendar spreads: {len(SPREADS)} built (2Y history each)")
    else:
        print("IBKR gateway not up — calendar spreads skipped.")
except Exception as _e:
    print("Calendar spreads skipped:", _e)

# ── per-name metrics for the latest bar ───────────────────────────────────────
rows, skipped = [], []
for t in tickers:
    if t not in C.columns: skipped.append(t); continue
    c = C[t].dropna()
    if len(c) < 2: skipped.append(t); continue
    d = c.index[-1]
    try:
        h, l, o = float(H[t].loc[d]), float(L[t].loc[d]), float(O[t].loc[d])
        close, cprev = float(c.iloc[-1]), float(c.iloc[-2])
    except (KeyError, ValueError, TypeError):
        skipped.append(t); continue
    if not np.isfinite([h, l, o, close, cprev]).all() or h <= l or cprev <= 0:
        skipped.append(t); continue
    rng = h - l
    clr = (close - l) / rng                       # 0..1 close-in-range
    off_high = (close - h) / rng * 100            # <=0, % of range below the high
    up_low   = (close - l) / rng * 100            # 0..100, % of range above the low
    pct_low  = (close - l) / l * 100              # return off the low
    pct_high = (close - h) / h * 100              # return from the high (<=0)
    low_exc  = (l - cprev) / cprev * 100          # intraday drawdown vs prior close
    high_exc = (h - cprev) / cprev * 100          # intraday run vs prior close
    net      = (close - cprev) / cprev * 100
    rngpct   = rng / cprev * 100
    # reversal = tested an extreme vs the prior close AND closed FAR from it (top/bottom 40% of range)
    bull = (-low_exc) * clr if (low_exc < 0 and clr >= 0.60) else 0.0     # hammer: deep low, closed high in range
    bear = (high_exc) * (1 - clr) if (high_exc > 0 and clr <= 0.40) else 0.0  # star: high spike, closed low in range
    rows.append(dict(t=t, cls=CMDTY_NAME.get(t, CLS[t]), grp=CLS[t], stale=(d != asof),
                     close=close, o=o, h=h, l=l, cprev=cprev,
                     rng=rng, rngpct=rngpct, clr=clr, off_high=off_high, up_low=up_low,
                     pct_low=pct_low, pct_high=pct_high, low_exc=low_exc, high_exc=high_exc,
                     net=net, bull=bull, bear=bear))
print(f"Computed {len(rows)} names ({len(skipped)} skipped: {', '.join(skipped[:12])}{'...' if len(skipped)>12 else ''})")

fresh = [r for r in rows if not r["stale"]]
bull_top = sorted([r for r in fresh if r["bull"] > 0], key=lambda r: -r["bull"])[:15]
bear_top = sorted([r for r in fresh if r["bear"] > 0], key=lambda r: -r["bear"])[:15]
med_clr  = float(np.median([r["clr"] for r in fresh])) * 100 if fresh else 0.0

# ── COMPLETED reversal scan (Brad, 2026-09-17) — detection off the LIVE last bar, not stale rc_hist ──
#   The reversal must be COMPLETED: a reversal from the LOW must close the day net positive, a reversal
#   from the HIGH must close net negative — and it must close within 10% of the opposite extreme
#   (close-in-range ≥ 90 / ≤ 10) to register as a potential trade. The extreme must have been tested
#   vs the prior close (low below it / high above it). Ranked each day by the setup's own forward edge.
#   bull: low < prior close · close in top 10% of range · net > 0
#   bear: high > prior close · close in bottom 10% of range · net < 0
def _strict_dir(r):
    if r["low_exc"] < 0 and r["clr"] >= 0.90 and r["net"] > 0: return "bull"
    if r["high_exc"] > 0 and r["clr"] <= 0.10 and r["net"] < 0: return "bear"
    return None
def _rd_occ(t, dr):                                   # prior identical setups + fwd 5/10/21d (from rc_hist)
    fp = WEB / "data" / "rc_hist" / f"{t}.json"
    if not fp.exists(): return []
    try: d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception: return []
    c = d["c"]; N = len(c)
    def hit(i): return (d["lexc"][i] < 0 and d["clr"][i] >= 90 and d["net"][i] > 0) if dr == "bull" \
        else (d["hexc"][i] > 0 and d["clr"][i] <= 10 and d["net"][i] < 0)      # identical COMPLETED reversals
    occ = []
    for i in range(1, N - 1):
        if hit(i):
            row = [d["dates"][i]]
            for h in (5, 10, 21): row.append(round((c[i + h] / c[i] - 1) * 100, 2) if i + h < N else None)
            occ.append(row)
    return occ
from regime_blend import regime_for, blend, pack   # THEME regime defaults (energy Mar-2026 · memory/semis Aug-2025), Brad 2026-09-18
REVDAY = []
import payoff_route as PR                              # size-of-move second route, LEDGER ONLY (Brad 2026-11-29)
PR_C = PR.Collector("rc", "Range-Close completed reversals")
import tw_model as TWM                                 # house time-weighted model + truth test (Brad 2026-10-13: Range-Close = a PRIMARY feed)
_RD_BASE = {}
def _rd_base(t, h, ds):
    """the name's own unconditional weighted base for the same direction and horizon (rc_hist closes, same weights)."""
    k = (t, h, ds)
    if k not in _RD_BASE:
        fp = WEB / "data" / "rc_hist" / f"{t}.json"; v = None
        try:
            d = json.loads(fp.read_text(encoding="utf-8")); c, dts = d["c"], d["dates"]; N = len(c)
            allv = [(c[i + h] / c[i] - 1) * 100 for i in range(N - h)]
            if len(allv) >= 250:
                fm, fw, _, _, _ = TWM.wstats(allv, [TWM.tw(dts[i]) for i in range(N - h)], ds); v = (fw, fm)
        except Exception:
            v = None
        _RD_BASE[k] = v
    return _RD_BASE[k]
_RD_ROWS = {}
def _rd_rows(t, h):
    """[(date, % move over h sessions)] for every session of the name (rc_hist closes) - the per-period normals of the recency focus."""
    if (t, h) not in _RD_ROWS:
        try:
            d = json.loads((WEB / "data" / "rc_hist" / f"{t}.json").read_text(encoding="utf-8")); c, dts = d["c"], d["dates"]
            _RD_ROWS[(t, h)] = [(dts[i], (c[i + h] / c[i] - 1) * 100) for i in range(len(c) - h)]
        except Exception:
            _RD_ROWS[(t, h)] = []
    return _RD_ROWS[(t, h)]
def _rd_score(occ, dr, t=None):
    """the daily RANK (Brad 2026-10-13): the TIME-WEIGHTED forward edge of identical completed reversals in the name's own history,
    best of 5/10/21 sessions, vs the name's weighted base; PASSES the house truth test (edge >= +5 pts, p < 0.10 on effective n).
    Passing ideas rank by |median| x edge/10; non-passing rows stay on the board below them (score < 0)."""
    ds = 1 if dr == "bull" else -1
    best = None; first = None
    for col, h in ((1, 5), (2, 10), (3, 21)):
        rows = [o for o in occ if o[col] is not None]
        if len(rows) < 8: continue
        vals = [o[col] for o in rows]; wts = [TWM.tw(o[0]) for o in rows]
        favm, favw, p25, p75, neff = TWM.wstats(vals, wts, ds)
        bs = _rd_base(t, h, ds) if t else None
        bfw = bs[0] if bs else 50.0
        ok, edge, pv = TWM.truth(favw, bfw, neff)
        rec = dict(h=h, n21=len(vals), favw=round(favw), favm=round(favm, 2), base=round(bfw), edge=edge, neff=round(neff, 1),
                   pval=round(pv, 3), p25=round(p25, 1), p75=round(p75, 1), passed=bool(ok and favm >= 0.3),
                   focus=TWM.focus([(o[0], o[col]) for o in rows], _rd_rows(t, h), ds) if t else None)   # recency focus (Brad 2026-11-05)
        if first is None or h == 21: first = rec
        if t and not rec["passed"] and favm > 0 and round(favw) >= round(bfw):   # failed the odds test: the size question (ledger only)
            PR_C.add(t, "long" if dr == "bull" else "short", h, f"Completed reversal from the {'low' if dr == 'bull' else 'high'}",
                     PR.route([(o[0], o[col]) for o in rows], _rd_rows(t, h), ds, gap=0, seed=f"rc|{t}|{dr}|{h}|{len(vals)}"))
        if rec["passed"]:
            rec["score"] = round(abs(favm) * edge / 10, 2)
            if best is None or rec["score"] > best["score"]: best = rec
    if best:
        return dict(best, blend=None)
    if first:
        return dict(first, score=round(-1 + min(first["edge"], 0) / 100, 2), blend=None)
    return dict(n21=0, favw=None, favm=None, score=-99.0, passed=False, blend=None)
for r in fresh:
    dr = _strict_dir(r)
    if not dr: continue
    exc = r["high_exc"] if dr == "bear" else r["low_exc"]
    occ = _rd_occ(r["t"], dr)
    REVDAY.append(dict(t=r["t"], cls=r["cls"], dir=dr, exc=round(exc, 1), clr=round(r["clr"] * 100),
                       net=round(r["net"], 1), rng=round(r["rngpct"], 1), occ=occ, **_rd_score(occ, dr, r["t"])))
REVDAY.sort(key=lambda x: (-x["score"], -abs(x["exc"])))               # the day's ranking: edge first, size of the reversal second
for i, x in enumerate(REVDAY, 1): x["rank"] = i
PR_C.write(asof, listed=[f"{x['t']}|{'long' if x['dir'] == 'bull' else 'short'}" for x in REVDAY if x.get("passed")])   # second route, ledger only
revday_near = sum(1 for r in fresh if (r["low_exc"] < 0 and r["clr"] >= 0.90) or (r["high_exc"] > 0 and r["clr"] <= 0.10))
REVDAY_JSON = json.dumps(REVDAY, separators=(",", ":"))
print(f"Completed reversals: {len(REVDAY)} on {asof.date()} · {revday_near} closed in an extreme decile (incl. those that didn't flip the sign) · "
      f"top: {', '.join(f'{x['t']} {x['dir']} {x['favw']}%/{x['favm']}' for x in REVDAY[:5])}")

# ── OPEN-AND-GO scan (trend day: opens pinned to one extreme, marches the full range) ──
#   bull: open in bottom 5% of range · close ≥2.5% ABOVE the open · close in top 10% of range
#   bear: open in top 10%…  i.e. open in top 5% of range · close ≥2.5% BELOW open · close bottom 10%
def _og_dir(r):
    rng = r["h"] - r["l"]
    if rng <= 0 or r["o"] <= 0:
        return None
    olr = (r["o"] - r["l"]) / rng * 100                 # open location in range 0..100
    cfo = (r["close"] - r["o"]) / r["o"] * 100          # close move off the open, %
    if olr <= 5 and r["clr"] >= 0.90 and cfo >= 2.5:  return "bull"
    if olr >= 95 and r["clr"] <= 0.10 and cfo <= -2.5: return "bear"
    return None
def _og_occ(t, dr):                                     # prior identical setups + fwd 5/10/21d (from rc_hist)
    fp = WEB / "data" / "rc_hist" / f"{t}.json"
    if not fp.exists(): return []
    try: d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception: return []
    c, clr, ocl, net, rng = d["c"], d["clr"], d["ocl"], d["net"], d["rng"]
    N = len(c)
    def hit(i):
        cp = c[i] / (1 + net[i] / 100.0)                # reconstruct prior close
        rabs = rng[i] / 100.0 * cp                       # rng[i] is % of prior close
        if rabs <= 0: return False
        lo = c[i] - clr[i] / 100.0 * rabs                # low = close - clr*range
        o  = lo + ocl[i] / 100.0 * rabs                  # open = low + ocl*range
        if o <= 0: return False
        cfo = (c[i] - o) / o * 100.0
        return (ocl[i] <= 5 and clr[i] >= 90 and cfo >= 2.5) if dr == "bull" \
            else (ocl[i] >= 95 and clr[i] <= 10 and cfo <= -2.5)
    occ = []
    for i in range(1, N - 1):
        if hit(i):
            row = [d["dates"][i]]
            for h in (5, 10, 21): row.append(round((c[i + h] / c[i] - 1) * 100, 2) if i + h < N else None)
            occ.append(row)
    return occ
OPENGO = []
for r in fresh:
    dr = _og_dir(r)
    if not dr: continue
    olr = (r["o"] - r["l"]) / (r["h"] - r["l"]) * 100
    cfo = (r["close"] - r["o"]) / r["o"] * 100
    OPENGO.append(dict(t=r["t"], cls=r["cls"], dir=dr, olr=round(olr), cfo=round(cfo, 1),
                       clr=round(r["clr"] * 100), net=round(r["net"], 1), rng=round(r["rngpct"], 1),
                       occ=_og_occ(r["t"], dr)))
def _og_near(r):                                        # opened pinned to an extreme AND ran the right way
    rng = r["h"] - r["l"]
    if rng <= 0 or r["o"] <= 0: return False
    olr = (r["o"] - r["l"]) / rng * 100; cfo = (r["close"] - r["o"]) / r["o"] * 100
    return (olr <= 5 and cfo >= 2.5) or (olr >= 95 and cfo <= -2.5)
opengo_near = sum(1 for r in fresh if _og_near(r))
OPENGO_JSON = json.dumps(OPENGO, separators=(",", ":"))
print(f"Open-and-Go: {len(OPENGO)} hit(s) on {asof.date()} · {opengo_near} opened at an extreme and ran >=2.5% off the open")

# ── feed the STORM 50 / Board: emit today's reversals as candidates with the
#    21-day analog forward stats (from the per-name rc_hist series) ─────────────
def _rc_candidate(r, direction):
    fp = WEB / "data" / "rc_hist" / f'{r["t"]}.json'
    if not fp.exists(): return None
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return None
    c = d["c"]; N = len(c)
    if N < 300: return None
    clr, rng, lexc, hexc = d["clr"], d["rng"], d["lexc"], d["hexc"]
    medrng = float(np.median(rng))
    ev = [i for i in range(N - 22)
          if rng[i] >= medrng and ((direction == "long"  and clr[i] >= 60 and lexc[i] <= -1.0)
                                or (direction == "short" and clr[i] <= 40 and hexc[i] >=  1.0))]
    fwd = [(c[i + 21] / c[i] - 1) * 100 for i in ev if i + 21 < N]
    if len(fwd) < 15: return None
    m21 = float(np.median(fwd)); w21 = sum(1 for x in fwd if x > 0) / len(fwd) * 100
    favm = m21 if direction == "long" else -m21
    favw = w21 if direction == "long" else 100 - w21
    if favm < 0.3 or favw < 50:                 # forward edge must CONFIRM the hypothesized direction
        return None                              # (a "star" that historically leads up isn't a short)
    esc = round(abs(favm) * max(0.2, abs(favw - 50) / 25), 2)
    return dict(inst=r["t"], cls=r["cls"], trade=direction,
                signal=f'Range-close {"hammer" if direction=="long" else "star"} · clr {r["clr"]*100:.0f} · rng {r["rngpct"]:.1f}%',
                n=len(fwd), m21=round(m21, 2), w21=round(w21), m5=None, w5=None,
                escore=esc, px=round(r["close"], 2), vol=None,
                href="range_close.html", fresh=True, source="rangeclose")
def _rc_candidate_strict(x):
    """candidate from a COMPLETED reversal (the ranked daily list) — analogs = identical completed
    reversals on the name's own history; the forward edge must confirm the direction to feed STORM / Ensemble."""
    direction = "long" if x["dir"] == "bull" else "short"
    if not x.get("passed"): return None                                 # Brad 2026-10-13: only truth-test PASSES feed the funnel / Flash Report
    w21 = x["favw"] if direction == "long" else 100 - x["favw"]; m21 = x["favm"] if direction == "long" else -x["favm"]   # back to price-direction stats
    _bl = x.get("blend"); _btxt = ""
    if _bl:                                                             # regime-blended (favorable-direction) -> back to raw long-direction w21/m21
        w21 = x["favw"] if direction == "long" else 100 - x["favw"]; m21 = x["favm"] if direction == "long" else -x["favm"]
        _g = _bl["reg"]; _btxt = (f' · {_bl["short"]} (regime {_g["win"]:.0f}%/{_g["med"]:+.1f}% n{_g["n"]}{" thin" if _bl["thin"] else ""}, all {_bl["all"]["win"]:.0f}%)' if _g["n"] else ' · no regime analogs yet (all-history)')
    return dict(inst=x["t"], cls=x["cls"], trade=direction,
                signal=f'Completed reversal {"from the low" if direction=="long" else "from the high"} · clr {x["clr"]} · net {x["net"]:+.1f}% · rng {x["rng"]:.1f}% · rank #{x["rank"]}' + _btxt,
                n=x["n21"], m21=round(m21, 2), w21=round(w21), m5=None, w5=None, h=x["h"], base=x["base"], edge=x["edge"],
                neff=x["neff"], pval=x["pval"], p25=x.get("p25"), p75=x.get("p75"), model="time-weighted 1/6/8/10 + truth test",
                escore=x["score"], px=None, vol=None, href="range_close.html", fresh=True, source="rangeclose", focus=x.get("focus"))
if not COMMO:      # only the equities page feeds the Board / STORM candidate pool — now the RANKED completed reversals
    _rc_cands = [c for c in (_rc_candidate_strict(x) for x in REVDAY) if c]
    _px = {r["t"]: round(r["close"], 2) for r in fresh}
    for c in _rc_cands: c["px"] = _px.get(c["inst"])
    try:
        _write_candidates("rangeclose", _rc_cands)
        print(f"Wrote {len(_rc_cands)} range-close candidates (cand_rangeclose.json)")
    except Exception as _e:
        print("range-close candidate write failed:", _e)
n_high   = sum(1 for r in fresh if r["clr"] >= 0.9)     # closed in top decile of range
n_low    = sum(1 for r in fresh if r["clr"] <= 0.1)     # closed in bottom decile of range

# ── render ────────────────────────────────────────────────────────────────────
def _c(v, pos=GRN, neg=RED, z="#8A97A0"):
    return pos if v > 0.05 else (neg if v < -0.05 else z)
def _f(v, dp=2, sign=False):
    s = f"{v:+.{dp}f}" if sign else f"{v:.{dp}f}"
    return s

def cir_bar(clr):
    """0..1 close-in-range as a small red→green fill bar with a marker."""
    pct = max(0.0, min(1.0, clr)) * 100
    col = GRN if clr >= 0.5 else RED
    return (f'<span class="cir"><span class="cirf" style="width:{pct:.0f}%;background:{col}"></span>'
            f'<span class="cirm" style="left:{pct:.0f}%"></span></span>')

def board_row(r, i, kind):
    exc = r["low_exc"] if kind == "bull" else r["high_exc"]
    excc = RED if exc < 0 else GRN
    return (f'<tr class="clk" onclick="openRC(\'{r["t"]}\')"><td class="rk">{i}</td>'
            f'<td class="tk"><b>{r["t"]}</b><span class="cl">{r["cls"]}</span></td>'
            f'<td class="num">{cir_bar(r["clr"])}<i class="cirn">{r["up_low"]:.0f}</i></td>'
            f'<td class="num" style="color:{excc};font-weight:700">{exc:+.1f}%</td>'
            f'<td class="num" style="color:{_c(r["pct_low"] if kind=="bull" else r["pct_high"])}">'
            f'{(r["pct_low"] if kind=="bull" else r["pct_high"]):+.1f}%</td>'
            f'<td class="num">{r["rngpct"]:.1f}%</td>'
            f'<td class="num" style="color:{_c(r["net"])}">{r["net"]:+.1f}%</td></tr>')

def board(title, sub, rows_, kind, accent):
    head = ("Off low" if kind == "bull" else "Off high")
    body = "".join(board_row(r, i, kind) for i, r in enumerate(rows_, 1)) or \
        '<tr><td colspan="7" class="empty">Nothing qualifying today.</td></tr>'
    return (f'<div class="bd"><div class="bdh" style="border-color:{accent}">'
            f'<span class="bdt" style="color:{accent}">{title}</span>'
            f'<span class="bds">{sub}</span></div>'
            f'<table class="bt"><thead><tr><th>#</th><th class="lft">Name</th>'
            f'<th>Close-in-range</th><th>{"Low exc" if kind=="bull" else "High exc"}</th>'
            f'<th>{head}</th><th>Range%</th><th>Net</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')

# full-table row payload for client-side sort/filter
def jrow(r):
    return {k: (round(r[k], 3) if isinstance(r[k], float) else r[k])
            for k in ("t","cls","grp","close","rngpct","clr","up_low","off_high","pct_low",
                      "pct_high","low_exc","high_exc","net","bull","bear","stale")}
ROWS_JSON = json.dumps([jrow(r) for r in rows], separators=(",", ":"))

# which names have a precomputed history file (built weekly by build_rc_history.py) → clickable
_IDX = WEB / "data" / "rc_hist" / "_index.json"
HIST_AVAIL = json.loads(_IDX.read_text(encoding="utf-8")) if _IDX.exists() else [r["t"] for r in rows]
AVAIL_JSON = json.dumps(sorted(HIST_AVAIL), separators=(",", ":"))
print(f"History available for {len(HIST_AVAIL)} names (click-to-analog)")

STAMP = _fmt_stamp(asof)
ASOF_D = _fmt_date(asof)
sub = f"Close-in-range &amp; intraday reversal scan · {len(fresh)} names · {ASOF_D}"

# page identity (one script → range_close.html or commodities.html)
if COMMO:
    PAGE_TITLE = "Commodities"
    NAV_GROUP, NAV_LABEL = "COMMODITIES", "🛢 Commodity Board"
    HTML_FILE = "commodities.html"
    HREF_SELF = "commodities.html"
    INTRO_H1 = "Commodity reversals, trend days &amp; calendar spreads"
    INTRO_P = ("The same close-in-range engine, run across the liquid <b>futures complex</b> — energy, metals, "
               "grains, softs and meats (IBKR continuous front-month). Where did each contract settle inside its "
               "day's range, did it <b>reverse</b> off an extreme or <b>trend</b> the whole range, and how have "
               "those setups paid forward? Calendar spreads (front-vs-deferred) get their own browsable board below.")
    FOOTER_NOTE = f"Commodities · {STAMP} · IBKR continuous futures + calendar spreads"
    TITLE_TAG = "Commodities — Alpha Query"
else:
    PAGE_TITLE = "Range-Close Reversals"
    NAV_GROUP, NAV_LABEL = "TRADING IDEAS", "🕯 Range-Close Reversals"
    HTML_FILE = "range_close.html"
    HREF_SELF = "range_close.html"
    INTRO_H1 = "Where did it close inside its own range?"
    INTRO_P = ("For every name we measure the settle relative to the day's high and low — first as a <b>fraction of "
               "the range</b> (did it close on its high or its low?), then in <b>return space</b> (how far it rallied "
               "off the low, or faded from the high). The edge shows up when a name is slammed — or spiked — versus "
               "the prior close and then <b>reverses to settle far from that extreme</b>: a wide-range day that closes "
               "near the top is a bullish exhaustion tell; near the bottom, a distribution tell.")
    FOOTER_NOTE = f"Range-Close Reversals · {STAMP} · universe cap-ranked {_uni['asof']}"
    TITLE_TAG = "Range-Close Reversals — Alpha Query"

CSS = """
<style>
:root{--ink:#12303A;--mut:#6B7A82;--acc:#0E7C86;--line:#E4EBEE;--grn:#1B7A43;--red:#B22222;}
*{box-sizing:border-box}
body{margin:0;background:#F4F7F8;color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1240px;margin:0 auto;padding:20px 22px 60px}
.intro{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 22px;margin:16px 0 18px;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.intro h1{font-size:19px;margin:0 0 4px;letter-spacing:-.01em}
.intro p{font-size:13px;line-height:1.62;color:#3B4A52;margin:8px 0 0;max-width:960px}
.intro .eg{font-size:12.5px;background:#F0F6F7;border-left:3px solid var(--acc);padding:9px 13px;border-radius:0 8px 8px 0;margin-top:11px;color:#274550}
.intro code{background:#E7F0F1;padding:1px 6px;border-radius:5px;font-size:12px;color:#0E5661}
.strip{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 20px}
.stat{flex:1 1 140px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:11px 14px}
.stat .k{font-size:10.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--mut)}
.stat .v{font-size:22px;font-weight:800;margin-top:3px;letter-spacing:-.02em}
.stat .s{font-size:11px;color:var(--mut);margin-top:1px}
.boards{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:22px}
@media(max-width:900px){.boards{grid-template-columns:1fr}}
.bd{background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.bdh{padding:12px 16px;border-top:3px solid;display:flex;flex-direction:column;gap:2px}
.bdt{font-size:14px;font-weight:800}
.bds{font-size:11.5px;color:var(--mut)}
table.bt{width:100%;border-collapse:collapse;font-size:12.5px}
table.bt th{background:#FAFCFC;color:var(--mut);font-size:10px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;padding:7px 8px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
table.bt th.lft{text-align:left}
table.bt td{padding:7px 8px;border-bottom:1px solid #F0F4F5;text-align:right;white-space:nowrap}
table.bt td.tk,table.bt td.lft{text-align:left}
table.bt td.rk{color:#AFBAC0;font-weight:700;width:22px}
td.tk b{font-size:13px} td.tk .cl{font-size:9.5px;color:var(--mut);margin-left:6px;font-weight:600}
.empty{text-align:center;color:var(--mut);padding:16px}
.cir{position:relative;display:inline-block;width:76px;height:8px;background:#EDF1F2;border-radius:5px;vertical-align:middle}
.cirf{position:absolute;left:0;top:0;height:100%;border-radius:5px;opacity:.85}
.cirm{position:absolute;top:-2px;width:2px;height:12px;background:#12303A;transform:translateX(-1px);border-radius:2px}
.cirn{font-style:normal;font-size:11px;color:var(--mut);margin-left:7px;font-weight:700}
.full{background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden;box-shadow:0 1px 2px rgba(0,0,0,.03)}
.fullh{padding:13px 16px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;border-bottom:1px solid var(--line)}
.fullh h2{font-size:15px;margin:0;flex:0 0 auto}
.fullh .sp{flex:1 1 auto}
.filt{display:flex;gap:5px}
.filt button{font:inherit;font-size:12px;font-weight:600;padding:5px 12px;border:1px solid var(--line);background:#fff;color:var(--mut);border-radius:20px;cursor:pointer}
.filt button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
#q{font:inherit;font-size:12.5px;padding:6px 11px;border:1px solid var(--line);border-radius:8px;width:150px}
.tblscroll{overflow-x:auto}
table.ft{width:100%;border-collapse:collapse;font-size:12px;min-width:940px}
table.ft th{position:sticky;top:0;background:#F7FAFA;color:var(--mut);font-size:10px;font-weight:700;letter-spacing:.03em;text-transform:uppercase;padding:8px 9px;text-align:right;border-bottom:2px solid var(--line);cursor:pointer;white-space:nowrap;user-select:none}
table.ft th.lft{text-align:left}
table.ft th:hover{color:var(--acc)}
table.ft th.sorted::after{content:" \\25BE";font-size:9px} table.ft th.asc.sorted::after{content:" \\25B4"}
table.ft td{padding:6px 9px;border-bottom:1px solid #F2F6F7;text-align:right;white-space:nowrap}
table.ft td.lft{text-align:left}
table.ft tbody tr:hover{background:#F6FBFB}
td.sym b{font-size:12.5px} td.sym .cl{font-size:9px;color:var(--mut);margin-left:5px;font-weight:600;text-transform:uppercase}
.stale{opacity:.5}
tr.clk{cursor:pointer} table.bt tr.clk:hover{background:#F2F9F9}
.note{font-size:11.5px;color:var(--mut);margin:9px 2px 0;line-height:1.5}
.clkhint{font-size:11px;color:var(--acc);font-weight:600}
/* analog modal */
.rcov{display:none;position:fixed;inset:0;background:rgba(18,48,58,.55);z-index:100000;align-items:center;justify-content:center;padding:2vh 2vw;overflow:hidden}  /* above the sticky aq-nav (z 999) - Brad 2026-10-13 */
.rcbox{background:#fff;border-radius:14px;width:min(1500px,96vw);height:96vh;max-height:96vh;display:flex;flex-direction:column;box-shadow:0 20px 60px rgba(0,0,0,.3);overflow:hidden}
.rchd{display:flex;align-items:center;gap:10px;padding:14px 18px;border-bottom:1px solid var(--line);background:#F7FAFA}
.rchd h3{margin:0;font-size:18px;letter-spacing:-.01em}
.rchd .sub{font-size:12px;color:var(--mut)}
.rchd .x{margin-left:auto;cursor:pointer;font-size:22px;color:var(--mut);line-height:1;border:none;background:none;padding:0 4px}
.rchd .x:hover{color:var(--ink)}
#rcBody{padding:16px 18px 20px;flex:1 1 auto;overflow:auto}
.rcload{padding:40px;text-align:center;color:var(--mut)}
.rcq{background:#F6FAFA;border:1px solid var(--line);border-radius:10px;padding:11px 13px;margin-bottom:12px}
.rcqrow{display:flex;flex-wrap:wrap;gap:9px 14px;align-items:center}
.rcqrow+.rcqrow{margin-top:10px}
.rcq label{font-size:12px;color:#33454D;display:flex;align-items:center;gap:5px}
.rcq input,.rcq select{font:inherit;font-size:12px;padding:4px 7px;border:1px solid var(--line);border-radius:6px;width:62px}
.rcq select{width:auto}
.rcdir{font:inherit;font-size:12px;font-weight:700;padding:5px 12px;border:1px solid var(--line);background:#fff;color:var(--mut);border-radius:20px;cursor:pointer}
.rcdir.on{background:var(--acc);color:#fff;border-color:var(--acc)}
.rccur{font-size:11px;color:var(--mut);flex:1 1 100%}
.rcrun{font:inherit;font-size:12px;font-weight:700;padding:5px 16px;background:var(--ink);color:#fff;border:none;border-radius:7px;cursor:pointer}
.rcchart{width:100%;min-height:330px}
.rchd{flex:0 0 auto}
.rctable{margin-top:10px}
table.rcht{border-collapse:collapse;font-size:12.5px;width:100%;max-width:460px}
.rclbl{font-size:11px;font-weight:700;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;margin-right:2px}
.rcreg{margin:12px 0 4px}.rcrh{font-size:11.5px;color:var(--mut);margin:0 0 6px;line-height:1.5}
table.rcrt{max-width:none}table.rcrt td{vertical-align:top}table.rcrt .dim{font-weight:500;color:var(--mut);font-size:11px}
tr.rcwr{cursor:pointer}tr.rcwr:hover{background:#F2F9F9}tr.rcwr.on{background:#E6F3F2}
table.rcht th{background:#FAFCFC;color:var(--mut);font-size:10px;text-transform:uppercase;letter-spacing:.03em;padding:6px 10px;text-align:right;border-bottom:1px solid var(--line)}
table.rcht th:first-child{text-align:left}
table.rcht td{padding:5px 10px;text-align:right;border-bottom:1px solid #F2F6F7;font-weight:600}
table.rcht td:first-child{text-align:left;font-weight:700}
.rcwarn{font-size:11.5px;color:#9A6A00;background:#FFF6E6;border-radius:7px;padding:7px 10px;margin-top:8px}
.rcdates{font-size:11px;color:var(--mut);margin-top:10px;line-height:1.6}
</style>
"""

JS = """
<script>
const ROWS = __ROWS__;
const GRN="#1B7A43", RED="#B22222";
function col(v,z=0.05){return v>z?GRN:(v<-z?RED:"#8A97A0");}
function cir(clr){const p=Math.max(0,Math.min(1,clr))*100;const c=clr>=.5?GRN:RED;
  return `<span class="cir"><span class="cirf" style="width:${p.toFixed(0)}%;background:${c}"></span><span class="cirm" style="left:${p.toFixed(0)}%"></span></span><i class="cirn">${(clr*100).toFixed(0)}</i>`;}
let FILTER="all", SORTK="rngpct", ASC=false, Q="";
const COLS=[
 {k:"t",   lbl:"Ticker", lft:true},
 {k:"close",lbl:"Close", fmt:v=>v.toFixed(2)},
 {k:"rngpct",lbl:"Range%",fmt:v=>v.toFixed(1)+"%"},
 {k:"clr", lbl:"Close-in-range", cell:r=>cir(r.clr)},
 {k:"off_high",lbl:"Off high", fmt:v=>v.toFixed(1)+"%", clr:true},
 {k:"up_low",lbl:"Up from low", fmt:v=>v.toFixed(1)+"%"},
 {k:"pct_low",lbl:"% from low", fmt:v=>"+"+v.toFixed(1)+"%", clr:true},
 {k:"pct_high",lbl:"% from high", fmt:v=>v.toFixed(1)+"%", clr:true},
 {k:"low_exc",lbl:"Low exc", fmt:v=>v.toFixed(1)+"%", clr:true},
 {k:"high_exc",lbl:"High exc", fmt:v=>"+"+v.toFixed(1)+"%", clr:true},
 {k:"net", lbl:"Net", fmt:v=>v.toFixed(1)+"%", clr:true},
];
function render(){
  const tb=document.getElementById("ftb"); const q=Q.toUpperCase();
  let rs=ROWS.filter(r=>(FILTER==="all"||r.grp===FILTER)&&(!q||r.t.includes(q)));
  rs.sort((a,b)=>{const x=a[SORTK],y=b[SORTK];
    if(typeof x==="string")return ASC?(x<y?-1:1):(x>y?-1:1);
    return ASC?x-y:y-x;});
  tb.innerHTML=rs.map(r=>{
    const tds=COLS.map(c=>{
      if(c.k==="t")return `<td class="lft sym"><b>${r.t}</b><span class="cl">${r.cls}</span></td>`;
      if(c.cell)return `<td>${c.cell(r)}</td>`;
      const style=c.clr?` style="color:${col(r[c.k])};font-weight:600"`:"";
      return `<td${style}>${c.fmt?c.fmt(r[c.k]):r[c.k]}</td>`;
    }).join("");
    return `<tr class="clk ${r.stale?'stale':''}" onclick="openRC('${r.t}')">${tds}</tr>`;
  }).join("");
  document.getElementById("cnt").textContent=rs.length;
}
function setSort(k){ if(SORTK===k)ASC=!ASC; else {SORTK=k;ASC=false;} mark(); render(); }
function mark(){document.querySelectorAll("table.ft th").forEach(th=>{
  th.classList.toggle("sorted",th.dataset.k===SORTK);
  th.classList.toggle("asc",th.dataset.k===SORTK&&ASC);});}
function setFilter(f,btn){FILTER=f;document.querySelectorAll(".filt button").forEach(b=>b.classList.remove("on"));btn.classList.add("on");render();}
document.addEventListener("DOMContentLoaded",()=>{
  const thead=document.getElementById("fth");
  thead.innerHTML="<tr>"+COLS.map(c=>`<th data-k="${c.k}" class="${c.lft?'lft':''}" onclick="setSort('${c.k}')">${c.lbl}</th>`).join("")+"</tr>";
  document.getElementById("q").addEventListener("input",e=>{Q=e.target.value;render();});
  mark(); render();
});
</script>
"""

MODAL_JS = """
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<script>
const RC_AVAIL = new Set(__AVAIL__);
const RCH = {};            // ticker -> loaded history json
let RCQ = null;            // active query state
const HZ=[1,3,5,10,21], MAXH=21;

// mode: 'rc' editable analog query (default) · 'og' Open-and-Go · 'rd' Reversal-day
function openRC(t, mode, dir){
  mode=mode||'rc';
  const ov=document.getElementById('rcov'); ov.style.display='flex'; document.body.style.overflow='hidden';
  document.getElementById('rcT').textContent=t;
  document.getElementById('rcSub').textContent = mode==='og' ? 'Open-and-Go · forward-return study'
      : mode==='rd' ? 'Reversal-day · forward-return study' : 'forward-return analog study';
  const body=document.getElementById('rcBody');
  if(!RC_AVAIL.has(t)){ body.innerHTML='<div class="rcload">No price history available for '+t+'.</div>'; return; }
  const go=()=> mode==='rc' ? setupQuery(t) : setupSig(t, mode, dir);
  if(RCH[t]){ go(); return; }
  body.innerHTML='<div class="rcload">Loading '+t+' history…</div>';
  fetch('data/rc_hist/'+t+'.json').then(r=>r.json()).then(d=>{RCH[t]=d; go();})
    .catch(()=>{body.innerHTML='<div class="rcload">Could not load '+t+' history.</div>';});
}
function closeRC(e){ if(e&&e.target!==document.getElementById('rcov')&&e.type==='click')return; document.getElementById('rcov').style.display='none'; document.body.style.overflow=''; }
function rcH(){ return Math.round(Math.max(340, Math.min(720, window.innerHeight*0.52))); }   // chart grows with the (now full-screen) pop-out
document.addEventListener('keydown', e=>{ if(e.key==='Escape' && document.getElementById('rcov').style.display==='flex') closeRC(); });
function curBar(t){ return ROWS.find(r=>r.t===t)||null; }

// ── analog query BUILT FROM THE EVENT BAR (Brad 2026-10-13): the clicked bar's own range / close-in-range / excursion set the filters;
//    one tightness control scales them; any edit re-runs; every regime window is shown side by side ──
const REGW=[['all','Since 2011',''],['2021-11','Nov 2021','2021-11-01'],['2023-04','Apr 2023','2023-04-01'],['2023-10','Oct 30 2023','2023-10-30'],
            ['2024-11','Election 2024','2024-11-05'],['2025-04','Tariffs Apr 2025','2025-04-02'],['2025Q4','Q4 2025','2025-10-01'],['2026-03','Iran War 2026','2026-03-01']];
const TIGHT={tight:{r:.85,c:8,x:.7,l:'Tight'},normal:{r:.75,c:15,x:.5,l:'Normal'},loose:{r:.6,c:25,x:.3,l:'Loose'}};
function winSince(w){ const r=REGW.find(z=>z[0]===w); return r?r[2]:''; }
function buildFromBar(cur,bear,tk){
  const k=TIGHT[tk]||TIGHT.normal;
  if(!cur) return {rng:2,clr:bear?30:70,net:0,exc:bear?1:-1};
  return {rng:Math.max(1,+(cur.rngpct*k.r).toFixed(1)),
          clr:bear?Math.min(50,Math.round(cur.clr*100+k.c)):Math.max(50,Math.round(cur.clr*100-k.c)),
          net:0,
          exc:bear?Math.max(0.5,+(cur.high_exc*k.x).toFixed(1)):Math.min(-0.5,+(cur.low_exc*k.x).toFixed(1))};
}
function setupQuery(t){
  const cur=curBar(t); const bear=!cur||cur.clr<=0.5;
  RCQ=Object.assign({t,bear,tight:'normal',win:'all'},buildFromBar(cur,bear,'normal'));
  renderQueryUI(t); runQuery();
}
function setDir(bear){ RCQ.bear=bear; Object.assign(RCQ,buildFromBar(curBar(RCQ.t),bear,RCQ.tight==='custom'?'normal':RCQ.tight)); renderQueryUI(RCQ.t); runQuery(); }
function setTight(tk){ RCQ.tight=tk; Object.assign(RCQ,buildFromBar(curBar(RCQ.t),RCQ.bear,tk)); renderQueryUI(RCQ.t); runQuery(); }
function setWin(w){ RCQ.win=w; document.querySelectorAll('.rcwin').forEach(b=>b.classList.toggle('on',b.dataset.w===w)); runQuery(); }
let _qT=null;
function applyQuery(){
  ['rng','clr','net','exc'].forEach(k=>{const v=parseFloat(document.getElementById('q'+k).value); if(!isNaN(v)) RCQ[k]=v;});
  RCQ.tight='custom'; document.querySelectorAll('.rctk').forEach(b=>b.classList.remove('on'));
  clearTimeout(_qT); _qT=setTimeout(runQuery,250);
}
function renderQueryUI(t){
  const q=RCQ, cur=curBar(t), cmp=q.bear?'&le;':'&ge;';
  const excLbl=q.bear?'High exc &ge;':'Low exc &le;';
  const curline=cur?('Built from this bar: range <b>'+cur.rngpct.toFixed(1)+'%</b> &middot; close-in-range <b>'+(cur.clr*100).toFixed(0)+'</b> &middot; net <b>'+cur.net.toFixed(1)+'%</b> &middot; high-exc <b>'+cur.high_exc.toFixed(1)+'%</b> &middot; low-exc <b>'+cur.low_exc.toFixed(1)+'%</b>'):'No bar for this name today - generic filters.';
  const tk=Object.keys(TIGHT).map(k=>`<button class="rcdir rctk ${q.tight===k?'on':''}" onclick="setTight('${k}')">${TIGHT[k].l}</button>`).join('');
  const wins=REGW.map(w=>`<button class="rcdir rcwin ${q.win===w[0]?'on':''}" data-w="${w[0]}" onclick="setWin('${w[0]}')">${w[1]}</button>`).join('');
  document.getElementById('rcBody').innerHTML=`
    <div class="rcq">
      <div class="rcqrow">
        <button class="rcdir ${q.bear?'on':''}" onclick="setDir(true)">&#9660; Spike &amp; fade</button>
        <button class="rcdir ${q.bear?'':'on'}" onclick="setDir(false)">&#9650; Flush &amp; recover</button>
        <span class="rccur">${curline}</span>
      </div>
      <div class="rcqrow"><span class="rclbl">Match</span>${tk}<span class="rccur" style="flex:1 1 auto">How closely past days must resemble this bar (Normal = range &ge; 75% of today's, close-in-range within 15, excursion &ge; half of today's).</span></div>
      <div class="rcqrow">
        <label>Range % &ge; <input id="qrng" type="number" step="0.5" value="${q.rng}" oninput="applyQuery()"></label>
        <label>Close-in-range ${cmp} <input id="qclr" type="number" step="1" value="${q.clr}" oninput="applyQuery()"></label>
        <label>Net % ${cmp} <input id="qnet" type="number" step="0.5" value="${q.net}" oninput="applyQuery()"></label>
        <label>${excLbl} <input id="qexc" type="number" step="0.5" value="${q.exc}" oninput="applyQuery()"></label>
        <span class="rccur" style="flex:1 1 auto">Fine-tune only if you want - edits re-run instantly.</span>
      </div>
      <div class="rcqrow"><span class="rclbl">Window</span>${wins}</div>
    </div>
    <div id="rcchart" class="rcchart"></div>
    <div id="rcreg" class="rcreg"></div>
    <div id="rctable" class="rctable"></div>
    <div id="rcdates" class="rcdates"></div>`;
}
function matchEv(d,q,since){
  const N=d.dates.length, ev=[];
  for(let i=0;i<N-1;i++){
    if(since && d.dates[i]<since) continue;
    if(d.rng[i]<q.rng) continue;
    if(q.bear){ if(d.clr[i]>q.clr) continue; if(d.net[i]>q.net) continue; if(d.hexc[i]<q.exc) continue; }
    else      { if(d.clr[i]<q.clr) continue; if(d.net[i]<q.net) continue; if(d.lexc[i]>q.exc) continue; }
    ev.push(i);
  }
  return ev;
}
function runQuery(){
  const d=RCH[RCQ.t]; drawStudy(matchEv(d,RCQ,winSince(RCQ.win))); regTable();
}
function regTable(){
  const d=RCH[RCQ.t], N=d.c.length, H=[5,10,21];
  const st=(ev,h)=>{const v=ev.filter(i=>i+h<N).map(i=>(d.c[i+h]/d.c[i]-1)*100).sort((a,b)=>a-b);
    return v.length?{n:v.length,up:v.filter(z=>z>0).length/v.length*100,md:pctl(v,.5)}:null;};
  const base=(since,h)=>{let c=0,t=0;for(let i=0;i+h<N;i++){if(since&&d.dates[i]<since)continue;t++;if(d.c[i+h]>d.c[i])c++;}return t?c/t*100:null;};
  const col=z=>z>0?'#1B7A43':(z<0?'#B22222':'#8A97A0');
  const rows=REGW.map(w=>{
    const ev=matchEv(d,RCQ,w[2]); let ep=0,last=-99; ev.forEach(i=>{if(i-last>5)ep++; last=i;});   // independent episodes (>5 sessions apart)
    const cells=H.map(h=>{const s=st(ev,h), b=base(w[2],h);
      if(!s) return '<td class="na">&mdash;</td>';
      const e=b==null?null:s.up-b;
      return `<td><b>${s.up.toFixed(0)}%</b> <span class="dim">vs ${b==null?'?':b.toFixed(0)}%</span>${e==null?'':` <span style="color:${col(e)}">${e>0?'+':''}${e.toFixed(0)}</span>`}<div class="dim" style="color:${col(s.md)}">med ${s.md>0?'+':''}${s.md.toFixed(2)}%</div></td>`;}).join('');
    return `<tr class="rcwr ${RCQ.win===w[0]?'on':''}" onclick="setWin('${w[0]}');regTable()"><td><b>${w[1]}</b><div class="dim">${w[2]||'full history'}</div></td><td><b>${ep}</b><div class="dim">${ev.length} days</div></td>${cells}</tr>`;}).join('');
  document.getElementById('rcreg').innerHTML=`<div class="rcrh">Same match in every regime window &mdash; % of analog days higher after N sessions vs any day in that window (raw return; for a spike &amp; fade, a lower % up means the fade worked). Click a row to chart it.</div>
    <div class="tw"><table class="rcht rcrt"><thead><tr><th>Window</th><th>Episodes</th><th>+5d</th><th>+10d</th><th>+21d</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
function pctl(v,f){ return v[Math.min(v.length-1,Math.max(0,Math.round(f*(v.length-1))))]; }
function drawStudy(ev){
  const d=RCH[RCQ.t], acc='#0E7C86';
  const paths=ev.map(i=>{const b=d.c[i];const p=[0];for(let h=1;h<=MAXH&&i+h<d.c.length;h++)p.push((d.c[i+h]/b-1)*100);return p;});
  const med=[],q25=[],q75=[];
  for(let h=0;h<=MAXH;h++){const v=paths.map(p=>p[h]).filter(x=>x!==undefined).sort((a,b)=>a-b);
    if(!v.length){med.push(null);q25.push(null);q75.push(null);continue;} med.push(pctl(v,.5));q25.push(pctl(v,.25));q75.push(pctl(v,.75));}
  const x=[...Array(MAXH+1).keys()], tr=[];
  tr.push({x,y:q75,line:{width:0},mode:'lines',hoverinfo:'skip',showlegend:false});
  tr.push({x,y:q25,fill:'tonexty',fillcolor:'rgba(14,124,134,.12)',line:{width:0},mode:'lines',name:'25\\u201375%',hoverinfo:'skip'});
  let show=paths, note=''; const CAP=24;
  if(paths.length>CAP){show=[];const st=paths.length/CAP;for(let k=0;k<CAP;k++)show.push(paths[Math.floor(k*st)]);note=' (showing '+CAP+' of '+paths.length+')';}
  show.forEach(p=>tr.push({x:x.slice(0,p.length),y:p,mode:'lines',line:{width:.8,color:'rgba(120,140,150,.45)'},hoverinfo:'skip',showlegend:false}));
  tr.push({x,y:med,mode:'lines',line:{width:3,color:acc},name:'Median'});
  Plotly.newPlot('rcchart',tr,{margin:{l:46,r:14,t:58,b:36},height:rcH(),
    title:{x:0.01,xanchor:'left',text:RCQ.t+' \\u00b7 forward path from '+ev.length+' analog day'+(ev.length===1?'':'s')+note,font:{size:13}},
    xaxis:{title:'sessions forward',zeroline:false,dtick:3},
    yaxis:{title:'return %',zeroline:true,zerolinecolor:'#ccc',ticksuffix:'%'},
    showlegend:true,legend:{orientation:'h',y:1.02,yanchor:'bottom',x:1,xanchor:'right'},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},
    {displayModeBar:false,responsive:true});
  const rowsH=HZ.map(h=>{const v=paths.map(p=>p[h]).filter(x=>x!==undefined).sort((a,b)=>a-b);
    if(!v.length)return `<tr><td>${h}d</td><td>\\u2014</td><td>\\u2014</td><td>\\u2014</td><td>0</td></tr>`;
    const md=pctl(v,.5), mn=v.reduce((a,b)=>a+b,0)/v.length, pos=v.filter(z=>z>0).length/v.length*100;
    const c=z=>z>0?'#1B7A43':(z<0?'#B22222':'#8A97A0');
    return `<tr><td>${h}d</td><td style="color:${c(md)}">${md.toFixed(2)}%</td><td style="color:${c(mn)}">${mn.toFixed(2)}%</td><td>${pos.toFixed(0)}%</td><td>${v.length}</td></tr>`;}).join('');
  document.getElementById('rctable').innerHTML=`<table class="rcht"><thead><tr><th>Horizon</th><th>Median</th><th>Mean</th><th>% up</th><th>n</th></tr></thead><tbody>${rowsH}</tbody></table>`+
    (ev.length<8?`<div class="rcwarn">\\u26a0 Small sample (n=${ev.length}). Loosen the query \\u2014 widen the range gate, relax close-in-range, or push the Since date earlier \\u2014 for a steadier read.</div>`:'');
  const recent=ev.slice(-14).reverse().map(i=>d.dates[i]);
  document.getElementById('rcdates').innerHTML=ev.length?('<b>Most recent analog dates:</b> '+recent.join(' \\u00b7 ')):'<i>No matching days \\u2014 loosen the query.</i>';
}
// ── fixed-definition forward study for the Open-and-Go / Reversal-day boards ──
const SIGSINCE={'all':'','2021-11':'2021-11-01','2023-04':'2023-04-01','2023-10':'2023-10-30','2024-11':'2024-11-05','2025-04':'2025-04-02','2025Q4':'2025-10-01','2026-03':'2026-03-01'};
function sigMatch(d, mode, dir, sinceStr){
  const N=d.dates.length, ev=[];
  for(let i=1;i<N-1;i++){
    if(sinceStr && d.dates[i]<sinceStr) continue;
    let ok=false;
    if(mode==='og'){
      const cp=d.c[i]/(1+d.net[i]/100), rabs=d.rng[i]/100*cp;
      if(rabs<=0) continue;
      const lo=d.c[i]-d.clr[i]/100*rabs, o=lo+d.ocl[i]/100*rabs;
      if(o<=0) continue;
      const cfo=(d.c[i]-o)/o*100;
      ok = dir==='bull' ? (d.ocl[i]<=5 && d.clr[i]>=90 && cfo>=2.5)
                        : (d.ocl[i]>=95 && d.clr[i]<=10 && cfo<=-2.5);
    } else {
      ok = dir==='bull' ? (d.lexc[i]<=-2.5 && d.clr[i]>=90 && d.net[i]>0)
                        : (d.hexc[i]>=2.5 && d.clr[i]<=10 && d.net[i]<0);
    }
    if(ok) ev.push(i);
  }
  return ev;
}
function setupSig(t, mode, dir){ RCQ={t, mode, dir, win:'all'}; renderSigUI(t, mode, dir); runSig(); }
function runSig(){ const d=RCH[RCQ.t]; drawStudy(sigMatch(d, RCQ.mode, RCQ.dir, SIGSINCE[RCQ.win]||'')); }
function renderSigUI(t, mode, dir){
  const dc=dir==='bull'?'#1B7A43':'#B22222';
  const lbl = mode==='og'
    ? (dir==='bull'?'Opened in the bottom 5% of range, then closed \\u2265+2.5% off the open in the top decile \\u2014 a bull trend day.'
                   :'Opened in the top 5% of range, then closed \\u2265\\u22122.5% off the open in the bottom decile \\u2014 a bear trend day.')
    : (dir==='bull'?'Fell \\u22652.5% intraday then flipped up, settling in the top decile \\u2014 a bullish same-session reversal.'
                   :'Spiked \\u22652.5% intraday then flipped down, settling in the bottom decile \\u2014 a bearish same-session reversal.');
  document.getElementById('rcBody').innerHTML=`
    <div class="rcq">
      <div class="rcqrow">
        <span class="rcdir on" style="cursor:default;color:${dc};border-color:${dc}">${dir==='bull'?'\\u25b2 Bull':'\\u25bc Bear'}</span>
        <span class="rccur">${lbl}</span>
      </div>
      <div class="rcqrow">
        <label>Regime since <select id="qwin" onchange="RCQ.win=this.value;runSig()">__SIGOPTS__</select></label>
        <span class="rccur">Same definition as the board. Path = the stock\\u2019s <b>raw</b> forward return \\u2014 for a ${dir==='bear'?'bear':'bull'} setup, a ${dir==='bear'?'<b>rising</b>':'<b>falling</b>'} path means the pattern historically <b>faded</b> (the board\\u2019s Fwd column flips this into trade P&amp;L).</span>
      </div>
    </div>
    <div id="rcchart" class="rcchart"></div>
    <div id="rctable" class="rctable"></div>
    <div id="rcdates" class="rcdates"></div>`;
}
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeRC();});
</script>
"""

SPREADS_JSON = json.dumps(SPREADS, separators=(",", ":"))
CAL_SPREAD_SECTION = f"""
<div class="sc" id="spdsec" style="margin-bottom:18px">
  <div style="padding:13px 16px;border-bottom:1px solid var(--line);display:flex;gap:12px;flex-wrap:wrap;align-items:center">
    <div style="flex:1 1 320px">
      <h2 style="font-size:15px;margin:0">🗓️ Commodity Calendar Spreads <span style="font-size:9.5px;font-weight:800;color:#7A5B12;background:#FBF3DE;padding:2px 7px;border-radius:20px;text-transform:uppercase;letter-spacing:.04em">energy + ags</span></h2>
      <div style="font-size:11.5px;color:var(--mut);margin-top:3px;line-height:1.5">Front-vs-deferred spreads (near − far), priced in <b>points</b>. Since spreads cross zero the %-reversal signals don't apply — this is a browsable view: today's <b>close-in-range</b>, the <b>day's range</b>, and where the spread sits in its own <b>2-year range</b>. Click a row for its 2-year price chart.</div>
    </div>
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
      <div class="filt"><button class="on spb" data-g="all" onclick="spF('all',this)">All</button><button class="spb" data-g="Energy" onclick="spF('Energy',this)">Energy</button><button class="spb" data-g="Grains" onclick="spF('Grains',this)">Grains</button></div>
      <input id="spq" placeholder="Filter…" autocomplete="off" style="font:inherit;font-size:12px;padding:4px 8px;border:1px solid var(--line);border-radius:6px;width:96px">
    </div>
  </div>
  <div id="spdbody" style="padding:2px 0"></div>
</div>
"""
CAL_SPREAD_JS = """
<script>
const SPREADS=__SPREADS__;
let SPG='all', SPQ='', SPK='chg', SPASC=false;
function spBar(p,acc){p=Math.max(0,Math.min(100,p));return '<span class="cir" style="width:66px"><span class="cirf" style="width:'+p.toFixed(0)+'%;background:'+acc+'"></span><span class="cirm" style="left:'+p.toFixed(0)+'%"></span></span>';}
function spF(g,b){SPG=g;b.parentNode.querySelectorAll('.spb').forEach(x=>x.classList.remove('on'));b.classList.add('on');spRender();}
function spSort(k){if(SPK===k)SPASC=!SPASC;else{SPK=k;SPASC=(k==='t'||k==='label'||k==='root');}spRender();}
function spRender(){
  const body=document.getElementById('spdbody'); const q=SPQ.toUpperCase();
  let rs=SPREADS.filter(r=>(SPG==='all'||r.grp===SPG)&&(!q||r.t.toUpperCase().includes(q)||r.label.toUpperCase().includes(q)||r.root.toUpperCase().includes(q)));
  if(!rs.length){body.innerHTML='<div style="padding:18px;font-size:12.5px;color:#6B7A8A">'+(SPREADS.length?'No spreads match.':'No calendar-spread data (IBKR gateway was not up at scan time).')+'</div>';return;}
  const num=new Set(['close','chg','rng','clr','pctile']);
  rs.sort((a,b)=>{let x=a[SPK],y=b[SPK];if(SPK==='chg'){x=Math.abs(x);y=Math.abs(y);}
    if(typeof x==='string')return SPASC?(x<y?-1:1):(x>y?-1:1);return SPASC?x-y:y-x;});
  const cw=v=>v>0?'#1B7A43':(v<0?'#B22222':'#8A97A0');
  const clk=(typeof RC_AVAIL!=='undefined');
  const H=[['t','Spread','left'],['label','Months','left'],['grp','Grp','left'],['close','Close'],['chg','Chg'],['rng','Range'],['clr','Close-in-range'],['pctile','2Y range']];
  let h='<div style="overflow-x:auto"><table class="sct" style="min-width:720px"><thead><tr>';
  H.forEach(c=>h+='<th style="cursor:pointer;'+(c[2]==='left'?'text-align:left':'')+'" onclick="spSort(\\''+c[0]+'\\')">'+c[1]+(SPK===c[0]?(SPASC?' \\u25b2':' \\u25bc'):'')+'</th>');
  h+='</tr></thead><tbody>';
  rs.forEach(r=>{
    h+='<tr class="sigrow" title="click \\u2192 2-year price chart" onclick="openSPD(\\''+r.t+'\\')">'+
      '<td class="tk" style="text-align:left"><b>'+r.t+'</b></td>'+
      '<td style="text-align:left;color:#4A5A66">'+r.label+'</td>'+
      '<td style="text-align:left;font-size:10px;color:#6B7A8A">'+r.grp+'</td>'+
      '<td style="font-variant-numeric:tabular-nums">'+r.close.toFixed(3)+'</td>'+
      '<td style="color:'+cw(r.chg)+';font-weight:600;font-variant-numeric:tabular-nums">'+(r.chg>0?'+':'')+r.chg.toFixed(3)+'</td>'+
      '<td style="font-variant-numeric:tabular-nums">'+r.rng.toFixed(3)+'</td>'+
      '<td>'+spBar(r.clr*100,r.clr>=0.5?'#1B7A43':'#B22222')+' <i class="cirn">'+(r.clr*100).toFixed(0)+'</i></td>'+
      '<td>'+spBar(r.pctile,'#0E7C86')+' <i class="cirn">'+r.pctile.toFixed(0)+'</i></td></tr>';
  });
  body.innerHTML=h+'</tbody></table></div>';
}
function openSPD(k){
  const r=SPREADS.find(x=>x.t===k); if(!r) return;
  const ov=document.getElementById('rcov'); ov.style.display='flex'; document.body.style.overflow='hidden';
  document.getElementById('rcT').textContent=k;
  document.getElementById('rcSub').textContent=(r.root||'')+' calendar spread · '+r.label+' · 2-year history';
  const body=document.getElementById('rcBody');
  body.innerHTML='<div class="rcload">Loading '+k+'\\u2026</div>';
  fetch('data/cal_spd/'+encodeURIComponent(k)+'.json').then(x=>x.json()).then(d=>{drawSPD(d,r);})
    .catch(()=>{body.innerHTML='<div class="rcload">Could not load '+k+' history.</div>';});
}
function drawSPD(d,r){
  const acc='#0E7C86';
  document.getElementById('rcBody').innerHTML='<div class="rcq"><div class="rcqrow"><span class="rccur">Spread = <b>'+(d.label||'')+'</b> (near \\u2212 far), priced in points. Latest <b>'+r.close.toFixed(3)+'</b> \\u00b7 in the <b>'+r.pctile.toFixed(0)+'th percentile</b> of its 2-year range ('+r.lo2y.toFixed(2)+' to '+r.hi2y.toFixed(2)+').</span></div></div><div id="rcchart" class="rcchart"></div>';
  const x=d.dates, c=d.c;
  const tr=[{x,y:c,mode:'lines',line:{width:1.6,color:acc},name:'Spread',hovertemplate:'%{x}<br>%{y:.3f}<extra></extra>'}];
  const last=c[c.length-1];
  Plotly.newPlot('rcchart',tr,{margin:{l:52,r:14,t:34,b:40},height:rcH(),
    title:{text:d.t+' \\u00b7 '+(d.label||'')+' \\u00b7 2-year spread (points)',font:{size:13}},
    xaxis:{zeroline:false},
    yaxis:{title:'spread (points)',zeroline:true,zerolinecolor:'#ccc'},
    shapes:[{type:'line',xref:'paper',x0:0,x1:1,y0:last,y1:last,line:{color:'#B22222',width:1,dash:'dot'}}],
    showlegend:false,paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
}
document.addEventListener('DOMContentLoaded',()=>{const q=document.getElementById('spq');if(q)q.addEventListener('input',e=>{SPQ=e.target.value;spRender();});spRender();});
</script>
"""
if not COMMO:                                  # calendar spreads live only on the commodities page
    CAL_SPREAD_SECTION, CAL_SPREAD_JS = "", ""

_uni_sub = (f'{len({r["t"] for r in fresh})} futures · {len(SPREADS)} cal spreads' if COMMO
            else f'{len(STOCKS)} stocks · {len(ETFS)} ETFs')
strip = "".join([
    f'<div class="stat"><div class="k">Universe</div><div class="v">{len(fresh)}</div><div class="s">{_uni_sub}</div></div>',
    f'<div class="stat"><div class="k">Median close-in-range</div><div class="v">{med_clr:.0f}</div><div class="s">50 = mid · &gt;50 firm close</div></div>',
    f'<div class="stat"><div class="k">Closed top-decile</div><div class="v" style="color:{GRN}">{n_high}</div><div class="s">clr &ge; 0.90 (near high)</div></div>',
    f'<div class="stat"><div class="k">Closed bottom-decile</div><div class="v" style="color:{RED}">{n_low}</div><div class="s">clr &le; 0.10 (near low)</div></div>',
    f'<div class="stat"><div class="k">Top hammer</div><div class="v" style="color:{GRN}">{(bull_top[0]["t"] if bull_top else "—")}</div><div class="s">{(f"{bull_top[0]["low_exc"]:+.1f}% low → {bull_top[0]["up_low"]:.0f} in range" if bull_top else "none")}</div></div>',
    f'<div class="stat"><div class="k">Top star</div><div class="v" style="color:{RED}">{(bear_top[0]["t"] if bear_top else "—")}</div><div class="s">{(f"{bear_top[0]["high_exc"]:+.1f}% high → {bear_top[0]["up_low"]:.0f} in range" if bear_top else "none")}</div></div>',
])

_RDOPTS = "".join(f'<option value="{v}">{lbl}</option>' for v, lbl in [
    ("all", "Since 2011"), ("2021-11", "Nov 2021"), ("2023-04", "Apr 2023"), ("2023-10", "Oct 30 2023"),
    ("2024-11", "Election 2024"), ("2025-04", "Tariffs Apr 2025"), ("2025Q4", "Q4 2025"), ("2026-03", "Iran War 2026")])
REVDAY_SECTION = f"""
<style>tr.sigrow{{cursor:pointer}}tr.sigrow:hover{{background:#F2F7F8}}tr.sigrow:hover .tk b{{text-decoration:underline}}</style>
<div class="sc" style="margin-bottom:18px">
  <div style="padding:13px 16px;border-bottom:1px solid var(--line);display:flex;gap:12px;flex-wrap:wrap;align-items:center">
    <div style="flex:1 1 340px">
      <h2 style="font-size:15px;margin:0">🔁 Completed Reversals <span style="font-size:9.5px;font-weight:800;color:#B45309;background:#FDF0E1;padding:2px 7px;border-radius:20px;text-transform:uppercase;letter-spacing:.04em">ranked daily</span></h2>
      <div style="font-size:11.5px;color:var(--mut);margin-top:3px;line-height:1.5">A reversal only <b>registers</b> when it is <b>completed</b>: a reversal from the <b>low</b> must close the day <b>net positive</b>, a reversal from the <b>high</b> must close <b>net negative</b> — and it must close within <b>10% of the opposite extreme</b> (close-in-range ≥ 90 / ≤ 10). Qualifiers are <b>ranked</b> by the setup's own forward edge on identical completed reversals in that name's history (21-day favorable win × median; thin samples shrunk). This ranked list is what feeds STORM 50, the Ensemble and the Testing Hub. Detected on the live {ASOF_D} bar.</div>
    </div>
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
      <div class="filt"><button class="on rdb" data-d="all" onclick="rdF('all',this)">All</button><button class="rdb" data-d="bull" onclick="rdF('bull',this)">▲ Bull</button><button class="rdb" data-d="bear" onclick="rdF('bear',this)">▼ Bear</button></div>
      <label style="font-size:11.5px;color:var(--mut)">Edge since <select id="rdsince" onchange="RDSINCE=this.value;rdRender()" style="font:inherit;font-size:12px;padding:4px 7px;border:1px solid var(--line);border-radius:6px">{_RDOPTS}</select></label>
    </div>
  </div>
  <div id="rdbody" style="padding:2px 0"></div>
</div>
"""
THEME_SECTION = ""                                     # Energy regime + SMH names, built by theme_reversals.py just before this script (Brad 2026-11-08)
if not COMMO:
    try:
        import theme_reversals as _TR
        THEME_SECTION = _TR.section_html()
    except Exception as _e:
        print("Theme reversals section skipped:", _e)
REVDAY_JS = """
<script>
const REVDAY=__REVDAY__, RDNEAR=__RDNEAR__, RDASOF="__RDASOF__";
const RDSM={'all':'','2021-11':'2021-11-01','2023-04':'2023-04-01','2023-10':'2023-10-30','2024-11':'2024-11-05','2025-04':'2025-04-02','2025Q4':'2025-10-01','2026-03':'2026-03-01'};
let RDSINCE='all', RDDIR='all';
function rdEdge(o,dir){
  const s=RDSM[RDSINCE]||''; const f=s?o.filter(x=>x[0]>=s):o; const ds=dir==='bull'?1:-1;
  const med=a=>{const v=a.map(x=>x==null?null:x*ds).filter(x=>x!=null).sort((p,q)=>p-q);if(!v.length)return null;const m=Math.floor(v.length/2);return v.length%2?v[m]:(v[m-1]+v[m])/2;};
  const w=f.map(x=>x[2]).filter(x=>x!=null).map(x=>x*ds);
  const favw=w.length?Math.round(w.filter(x=>x>0).length/w.length*100):null;
  const fm=med(f.map(x=>x[3]));
  return {n:f.length,favw,favm:(fm==null?null:Math.round(fm*100)/100)};
}
function rdF(d,b){RDDIR=d;b.parentNode.querySelectorAll('.rdb').forEach(x=>x.classList.remove('on'));b.classList.add('on');rdRender();}
function rdRender(){
  const rows=REVDAY.filter(r=>RDDIR==='all'||r.dir===RDDIR);
  const body=document.getElementById('rdbody');
  if(!rows.length){body.innerHTML='<div style="padding:20px 18px;font-size:12.5px;color:#6B7A8A">No completed reversals on <b>'+RDASOF+'</b>. '+RDNEAR+' names closed in an extreme decile of their range but did not flip the session\\'s sign (or never tested the extreme vs the prior close).</div>';return;}
  // the day's RANK: the setup's own 21d forward edge on identical completed reversals, re-read for the chosen "since" window
  const sc=e=>{if(e.favm==null)return -99;const n=e.n||0,ws=((e.favw||50)*n+500)/(n+10);return e.favm*Math.max(0.2,Math.abs(ws-50)/25);};
  rows.forEach(r=>{r._e=(r.blend&&RDSINCE==='all')?{n:r.n21,favw:r.favw,favm:r.favm}:rdEdge(r.occ||[],r.dir);r._sc=sc(r._e);});
  rows.sort((a,b)=>(b._sc-a._sc)||(Math.abs(b.exc)-Math.abs(a.exc)));
  const cw=v=>v==null?'#8A97A0':(v>0?'#1B7A43':'#B22222');
  let h='<div style="overflow-x:auto"><table class="sct" style="min-width:700px"><thead><tr><th>Rank</th><th style="text-align:left">Name</th><th style="text-align:left">Dir</th><th>Tested</th><th>Close-in-range</th><th>Net</th><th>Range%</th><th>Fwd win 10d</th><th>Fwd med 21d</th><th>n</th><th>Edge score</th><th title="since Oct 30 2023 on its own, against that period's normal (display only)">Since Oct 2023</th></tr></thead><tbody>';
  rows.forEach((r,i)=>{const e=r._e;const dc=r.dir==='bull'?'#1B7A43':'#B22222';const thin=(e.n||0)<8;
    const clk=(typeof RC_AVAIL!=='undefined'&&RC_AVAIL.has(r.t));
    h+='<tr'+(clk?' class="sigrow" title="click \\u2192 forward-return study" onclick="openRC(\\''+r.t+'\\',\\'rd\\',\\''+r.dir+'\\')"':'')+'><td class="rk">'+(i+1)+'</td><td class="tk"><b>'+r.t+'</b> <span style="font-size:9px;color:#6B7A8A">'+r.cls+'</span>'+(r.blend?' <span title="'+r.blend.label+': in the regime '+(r.blend.reg.n?(r.blend.reg.win.toFixed(0)+'% / '+(r.blend.reg.med>0?'+':'')+r.blend.reg.med+'% (n'+r.blend.reg.n+')'):'no analogs yet')+' blended with all-history '+r.blend.all.win.toFixed(0)+'% (n'+r.blend.all.n+'), regime weight '+Math.round(r.blend.lam*100)+'% - click for the regime chart" onclick="event.stopPropagation();rgOpenIdea(&#39;'+(r.blend.theme||'')+'&#39;,&#39;'+r.t+'&#39;,&#39;'+r.dir+'&#39;)" style="cursor:pointer;font-size:8.5px;font-weight:800;color:#fff;background:#B45309;border-radius:8px;padding:1px 6px;margin-left:3px">'+r.blend.short+(r.blend.thin?' · thin':'')+'</span>':'')+'</td>'+
      '<td style="text-align:left;color:'+dc+';font-weight:700">'+(r.dir==='bull'?'\\u25b2 Bull':'\\u25bc Bear')+'</td>'+
      '<td style="color:'+dc+';font-weight:600">'+(r.exc>0?'+':'')+r.exc+'%</td>'+
      '<td>'+r.clr+'</td><td style="color:'+cw(r.net)+'">'+(r.net>0?'+':'')+r.net+'%</td><td>'+r.rng+'%</td>'+
      '<td>'+(e.favw==null?'\\u2014':e.favw+'%')+'</td>'+
      '<td style="color:'+cw(e.favm)+';font-weight:600">'+(e.favm==null?'\\u2014':(e.favm>0?'+':'')+e.favm+'%')+'</td>'+
      '<td>'+e.n+(thin?' <span style="font-size:9px;color:#B45309;font-weight:800">thin</span>':'')+'</td>'+
      '<td style="font-weight:800;color:'+(r._sc>0?'#1B7A43':'#8A97A0')+'">'+(r._sc<=-99?'\\u2014':r._sc.toFixed(2))+'</td>'+
      '<td title="'+((r.focus&&r.focus.read)||'')+'" style="font-size:11px;color:'+(!r.focus||!r.focus.recent?'#8A97A0':(r.focus.recent.edge>=5?'#1B7A43':(r.focus.recent.edge<=-5?'#B22222':'#6B7A8A')))+'">'+(r.focus&&r.focus.recent?(r.focus.recent.win+'% vs '+r.focus.recent.base+'% \\u00b7 n'+r.focus.recent.n+(r.focus.recent.tested?' \\u2713':'')):'\\u2014')+'</td></tr>';});
  body.innerHTML=h+'</tbody></table></div>';
}
document.addEventListener('DOMContentLoaded',rdRender);
</script>
"""

OPENGO_SECTION = f"""
<div class="sc" style="margin-bottom:18px">
  <div style="padding:13px 16px;border-bottom:1px solid var(--line);display:flex;gap:12px;flex-wrap:wrap;align-items:center">
    <div style="flex:1 1 340px">
      <h2 style="font-size:15px;margin:0">🚀 Open &amp; Go <span style="font-size:9.5px;font-weight:800;color:#1B5E86;background:#E6F0F7;padding:2px 7px;border-radius:20px;text-transform:uppercase;letter-spacing:.04em">trend day</span></h2>
      <div style="font-size:11.5px;color:var(--mut);margin-top:3px;line-height:1.5">Opened pinned to one extreme (within <b>5% of the range low/high</b>), then <b>marched the full range</b> — closed <b>≥2.5% off the open</b> AND within <b>10% of the opposite extreme</b>. A one-way trend day (opposite of a reversal). Detected on the live {ASOF_D} bar.</div>
    </div>
    <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
      <div class="filt"><button class="on ogb" data-d="all" onclick="ogF('all',this)">All</button><button class="ogb" data-d="bull" onclick="ogF('bull',this)">▲ Bull</button><button class="ogb" data-d="bear" onclick="ogF('bear',this)">▼ Bear</button></div>
      <label style="font-size:11.5px;color:var(--mut)">Edge since <select id="ogsince" onchange="OGSINCE=this.value;ogRender()" style="font:inherit;font-size:12px;padding:4px 7px;border:1px solid var(--line);border-radius:6px">{_RDOPTS}</select></label>
    </div>
  </div>
  <div id="ogbody" style="padding:2px 0"></div>
</div>
"""
OPENGO_JS = """
<script>
const OPENGO=__OPENGO__, OGNEAR=__OGNEAR__, OGASOF="__OGASOF__";
const OGSM={'all':'','2021-11':'2021-11-01','2023-04':'2023-04-01','2023-10':'2023-10-30','2024-11':'2024-11-05','2025-04':'2025-04-02','2025Q4':'2025-10-01','2026-03':'2026-03-01'};
let OGSINCE='all', OGDIR='all';
function ogEdge(o,dir){
  const s=OGSM[OGSINCE]||''; const f=s?o.filter(x=>x[0]>=s):o; const ds=dir==='bull'?1:-1;
  const med=a=>{const v=a.map(x=>x==null?null:x*ds).filter(x=>x!=null).sort((p,q)=>p-q);if(!v.length)return null;const m=Math.floor(v.length/2);return v.length%2?v[m]:(v[m-1]+v[m])/2;};
  const w=f.map(x=>x[2]).filter(x=>x!=null).map(x=>x*ds);
  const favw=w.length?Math.round(w.filter(x=>x>0).length/w.length*100):null;
  const fm=med(f.map(x=>x[3]));
  return {n:f.length,favw,favm:(fm==null?null:Math.round(fm*100)/100)};
}
function ogF(d,b){OGDIR=d;b.parentNode.querySelectorAll('.ogb').forEach(x=>x.classList.remove('on'));b.classList.add('on');ogRender();}
function ogRender(){
  const rows=OPENGO.filter(r=>OGDIR==='all'||r.dir===OGDIR);
  const body=document.getElementById('ogbody');
  if(!rows.length){body.innerHTML='<div style="padding:20px 18px;font-size:12.5px;color:#6B7A8A">No Open-and-Go trend days on <b>'+OGASOF+'</b>. '+OGNEAR+' names opened at an extreme and ran \\u22652.5% off the open, but didn\\u2019t settle within 10% of the opposite extreme.</div>';return;}
  rows.sort((a,b)=>Math.abs(b.cfo)-Math.abs(a.cfo));
  const cw=v=>v==null?'#8A97A0':(v>0?'#1B7A43':'#B22222');
  let h='<div style="overflow-x:auto"><table class="sct" style="min-width:680px"><thead><tr><th>#</th><th style="text-align:left">Name</th><th style="text-align:left">Dir</th><th>Open-in-range</th><th>Close off open</th><th>Close-in-range</th><th>Net</th><th>Range%</th><th>Fwd win 10d</th><th>Fwd med 21d</th><th>n</th></tr></thead><tbody>';
  rows.forEach((r,i)=>{const e=ogEdge(r.occ||[],r.dir);const dc=r.dir==='bull'?'#1B7A43':'#B22222';
    const clk=(typeof RC_AVAIL!=='undefined'&&RC_AVAIL.has(r.t));
    h+='<tr'+(clk?' class="sigrow" title="click \\u2192 forward-return study" onclick="openRC(\\''+r.t+'\\',\\'og\\',\\''+r.dir+'\\')"':'')+'><td class="rk">'+(i+1)+'</td><td class="tk"><b>'+r.t+'</b> <span style="font-size:9px;color:#6B7A8A">'+r.cls+'</span></td>'+
      '<td style="text-align:left;color:'+dc+';font-weight:700">'+(r.dir==='bull'?'\\u25b2 Bull':'\\u25bc Bear')+'</td>'+
      '<td>'+r.olr+'</td>'+
      '<td style="color:'+dc+';font-weight:600">'+(r.cfo>0?'+':'')+r.cfo+'%</td>'+
      '<td>'+r.clr+'</td><td style="color:'+cw(r.net)+'">'+(r.net>0?'+':'')+r.net+'%</td><td>'+r.rng+'%</td>'+
      '<td>'+(e.favw==null?'\\u2014':e.favw+'%')+'</td>'+
      '<td style="color:'+cw(e.favm)+';font-weight:600">'+(e.favm==null?'\\u2014':(e.favm>0?'+':'')+e.favm+'%')+'</td>'+
      '<td>'+e.n+'</td></tr>';});
  body.innerHTML=h+'</tbody></table></div>';
}
document.addEventListener('DOMContentLoaded',ogRender);
</script>
"""

body = f"""
{_aq_chrome_header(PAGE_TITLE, sub)}
{_build_research_nav_html(NAV_GROUP, NAV_LABEL)}
{CSS}
<div class="wrap">
  <div class="intro">
    <h1>{INTRO_H1}</h1>
    <p>{INTRO_P}</p>
    {"" if COMMO else '<div class="eg">Worked example · $5 range, close <code>$0.25</code> under the high → off-high <code>-5%</code> of range, up-from-low <code>95</code>. If that low was also <code>-7%</code> below the prior close, the close rallied <code>+6%</code> off the low — a <b>hammer</b>.</div>'}
  </div>
  <div class="strip">{strip}</div>
  <div class="boards">
    {board("🔨 Bullish reversals", "Broke below the prior close, then closed high in a wide range — hammers.", bull_top, "bull", GRN)}
    {board("⭐ Bearish reversals", "Spiked above the prior close, then closed low in a wide range — shooting stars.", bear_top, "bear", RED)}
  </div>
  {REVDAY_SECTION}
  {THEME_SECTION}
  {OPENGO_SECTION}
  {CAL_SPREAD_SECTION}
  <div class="full">
    <div class="fullh">
      <h2>All names · <span id="cnt"></span> shown</h2>
      <span class="clkhint">click any row → forward-return analog study</span>
      <span class="sp"></span>
      <div class="filt">
        {"".join(f'<button class="{"on" if i==0 else ""}" onclick="setFilter({chr(39)}{v}{chr(39)},this)">{lbl}</button>' for i,(v,lbl) in enumerate([("all","All"),("Energy","Energy"),("Metals","Metals"),("Grains","Grains"),("Softs","Softs"),("Meats","Meats")] if COMMO else [("all","All"),("Stock","Stocks"),("ETF","ETFs")]))}
      </div>
      <input id="q" placeholder="Filter ticker…" autocomplete="off">
    </div>
    <div class="tblscroll">
      <table class="ft"><thead id="fth"></thead><tbody id="ftb"></tbody></table>
    </div>
  </div>
  <div class="note">Close-in-range (clr) = (Close − Low) / (High − Low), shown 0–100. Off-high = (Close − High)/range; Up-from-low = (Close − Low)/range. % from low/high are in return space vs the day's extremes. Low/High exc are the intraday extremes vs the prior close. Click a column head to sort; click any <b>row</b> for that name's forward-return analog study. Faded rows didn't print a bar on the as-of date.</div>
</div>

<div class="rcov" id="rcov" onclick="closeRC(event)">
  <div class="rcbox" onclick="event.stopPropagation()">
    <div class="rchd"><h3 id="rcT">—</h3><span class="sub" id="rcSub"></span><button class="x" onclick="closeRC()">×</button></div>
    <div id="rcBody"><div class="rcload">…</div></div>
  </div>
</div>
<script src="regime_popout.js"></script>
{_aq_chrome_footer(FOOTER_NOTE)}
{JS.replace("__ROWS__", ROWS_JSON)}
{MODAL_JS.replace("__AVAIL__", AVAIL_JSON).replace("__SIGOPTS__", _RDOPTS)}
{REVDAY_JS.replace("__REVDAY__", REVDAY_JSON).replace("__RDNEAR__", str(revday_near)).replace("__RDASOF__", ASOF_D)}
{OPENGO_JS.replace("__OPENGO__", OPENGO_JSON).replace("__OGNEAR__", str(opengo_near)).replace("__OGASOF__", ASOF_D)}
{CAL_SPREAD_JS.replace("__SPREADS__", SPREADS_JSON)}
"""

html = f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{TITLE_TAG}</title></head><body>{body}</body></html>"
(WEB / HTML_FILE).write_text(html, encoding="utf-8")
print(f"Saved: {WEB / HTML_FILE}  ({len(html):,} bytes)  ·  {len(bull_top)} hammers / {len(bear_top)} stars")
