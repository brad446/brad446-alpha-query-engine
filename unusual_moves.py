"""unusual_moves.py - the UNUSUAL MOVES screen (Brad 2026-11-13: "a new totally different testing mechanism ... we only test unusual behavior as
defined by price and performance ... across single name, index, etf, debt, ratio spreads everything. We index off normal movement in the asset and
begin to read on unusual days ... a screen model that shows movement and is silo'd into a daily briefing ... start with any up or down daily move
that is in the top/bottom 10% of all daily moves for that asset from 2023-current"; then "lets use your ideas and deliver in both").

A SCREEN, NOT A SIGNAL: no size, no trade, no pass/fail. It says "this move is abnormal for this asset" and lets the house tests (Query Machine,
truth test, structures) decide what is worth more work.

LENSES (2026-11-13, same day: "yes add the gap and consecutive day lenses and then retire what you think we should"): day = close-to-close move;
gap = open vs prior close (stocks / ETFs from the nightly OHLC cache, indexes from Yahoo; futures trade overnight and ratios have no open, so neither);
streak = the current run of up (or down) closes, its rarity = the share of COMPLETED runs on the same side since 2023 that reached at least that length
(40+ runs, side from the run's sign); r4 / r5 = 4- and 5-session returns ranked like the daily move. r4 replaces the Four-Day Lookbook and r5 the Weekly
Extremes PDF (both retired from run_daily.bat). Mirror ratios (B/A when A/B exists) are dropped so a cluster counts one spread once. The base rates and
drift are the window's own (since 2023). For each instrument (the MA Stretch Lab universe: rc_hist stocks / equity ETFs / bond ETFs / futures,
every pairs.csv ratio, plus the main indexes; yields move in basis points, everything else in %):
  * RANK = the day's move against the instrument's OWN daily moves since 2023-01-01, CAUSAL (each day only against the days before it, needs 252
    prior moves, so ranks start in early 2024). Tiers: top/bottom 10% (screen net), 2.5% and 1% (the headline).
  * VOL MULTIPLE = the move / the standard deviation of the previous 63 daily moves (a second ruler that sees volatility regimes).
  * CLUSTERS = flags grouped by theme / sector / class, with the share of each group that flagged (one event, not N names).
  * OWN RECORD = after the instrument's past 10%-tail days on the same side (causal, episodes >= 5 sessions apart), share up 5 and 21 sessions on
    vs its normal share. Context only.
  * SCREEN CONTEXT = per class and side: after past 10%-tail days, the class-median 5-session move minus each name's own drift, one observation per
    date, binomial vs 50%, Benjamini-Hochberg. Says whether the screen has been predictive, not whether today's flag is a trade.
Data suspects (a > 50% one-day move in the last 63 sessions, a futures roll-sized day) are listed apart, never ranked.

Outputs: web/data/unusual_moves.json (PUBLIC research: no held / live data), backtest/unusual_moves.json (private: + held markers, for the Morning
Desk), reports/Unusual_Moves_<asof>.pdf (daily briefing). Every 10%-tail flag goes to the idea ledger only (idea_feeds.LEDGER_ONLY, feed 'unusual',
dir = the move's own direction, horizon 5) so the screen itself gets a forward record. Run: morning_refresh.ps1 after the 06:45 deploy (about 4 min; settled closes), before the Morning Desk (08:54).
   python unusual_moves.py [--no-pdf]
"""
import argparse, bisect, json, math, sys
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download
from scipy.stats import binomtest
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import ma_stretch_lab as MSL
from regime_blend import SEMIS, MEMORY, ENERGY
from synthetic_symbols import SYNTHETIC

ap = argparse.ArgumentParser(); ap.add_argument("--no-pdf", action="store_true")
ap.add_argument("--live", action="store_true", help="append today's FORMING bar (Yahoo, ~delayed) and write to backtest/live/ - never the morning files or the ledger")
A = ap.parse_args()
if A.live: A.no_pdf = True
START, WARM, VOLN = pd.Timestamp("2023-01-01"), 252, 63
TIERS = ((0.99, "1%"), (0.975, "2.5%"), (0.90, "10%"))
CLASS = {"stocks": "Single stocks", "equity_etfs": "Equity ETFs", "bond_etfs": "Bond ETFs", "futures": "Futures", "ratios": "Ratio spreads", "index": "Indexes"}
INDEXES = {"^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones", "^RUT": "Russell 2000", "^VIX": "VIX", "^MOVE": "MOVE (bond vol)",
           "^IRX": "US 3m yield", "^FVX": "US 5y yield", "^TNX": "US 10y yield", "^TYX": "US 30y yield", "^N225": "Nikkei 225", "^STOXX50E": "Euro Stoxx 50",
           "^FTSE": "FTSE 100", "^HSI": "Hang Seng", "DX-Y.NYB": "US dollar index"}
YIELDS = {"^IRX", "^FVX", "^TNX", "^TYX"}
VOLX = ("^VIX", "^MOVE", "^VVIX", "VXX", "UVXY", "VIXY")
NEO = {"CRWV", "NBIS", "IREN", "APLD", "CIFR", "WULF", "CORZ", "GLXY"}; AI = {"ORCL", "VRT", "ANET", "DELL", "PLTR", "SMCI", "HPE"}
SEMI = set(SEMIS) | set(MEMORY) | set(SYNTHETIC["SMHEW"]["members"]); ENER = {t for t in ENERGY if "=" not in t}
FUTFAM = {**{r: "Energy futures" for r in ("CL", "HO", "RB", "NG", "BZ")}, **{r: "Metals futures" for r in ("GC", "SI", "HG", "PL", "PA")},
          **{r: "Grain futures" for r in ("ZC", "ZW", "KE", "ZS", "ZL", "ZM", "ZO", "ZR")}, **{r: "Livestock futures" for r in ("LE", "HE", "GF")},
          **{r: "Softs futures" for r in ("KC", "SB", "CC", "CT", "OJ")}, **{r: "Rates futures" for r in ("ZT", "ZF", "ZN", "ZB", "UB", "TN", "GBL", "GBM", "GBS", "GBX")},
          **{r: "FX futures" for r in ("6E", "6J", "6B", "6A", "6C", "6S", "DX")}, **{r: "Index futures" for r in ("ES", "NQ", "YM", "RTY")}}

# ── universe ──
S = MSL.load_universe()
try:
    _ix = yf.download(list(INDEXES), start="2021-01-01", auto_adjust=True, progress=False); ix, io_ = _ix["Close"], _ix["Open"]
    ix.index = pd.to_datetime(ix.index).tz_localize(None); io_.index = ix.index
    for t, nm in INDEXES.items():
        if t in ix and ix[t].notna().sum() > 400: S[t] = {"c": ix[t].dropna(), "o": io_[t].dropna(), "g": "index", "label": nm}
except Exception as e:
    print(f"  indexes not loaded: {e}")
_mir = [k for k in list(S) if "/" in k and k.split("/")[1] + "/" + k.split("/")[0] in S and k > k.split("/")[1] + "/" + k.split("/")[0]]
for k in _mir: S.pop(k, None)
try:
    SECTOR = {x["t"]: x.get("sector") or "" for x in json.loads((BASE / "web/data/earnings_universe.json").read_text(encoding="utf-8"))["stocks"]}
except Exception:
    SECTOR = {}
try:
    EC = json.loads((BASE / "web/data/earnings_calendar.json").read_text(encoding="utf-8")).get("names", {})
except Exception:
    EC = {}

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

# INTRADAY (Brad 2026-11-13: "run the same testing but with the current trading day involved ... place trades before the day is over"):
# today's forming bar from Yahoo (straight, not the IBKR store, which holds settled sessions only), appended to every series that stops at the
# previous session; ratios rebuilt from their legs' live prices; today's open appended for the gap lens. A reading, not a close.
LIVE_AT = None
FUT_SRC = {}                                     # live mode: futures symbol -> 'IBKR' or 'none' (saved as fut_src for tef_sheet.py)
if A.live:
    import datetime as _dt
    _today = pd.Timestamp(_dt.date.today())
    legs = set()
    for k in S:
        if "/" in k: legs |= set(k.split("/"))
        else: legs.add(k)
    _orig = getattr(yf.download, "_ibkr_orig", yf.download)
    syms = sorted(z for z in legs if z not in ("SMHEW", "AIRISK"))
    LC, LO = {}, {}
    for i0 in range(0, len(syms), 150):
        try:
            df = _orig(syms[i0:i0 + 150], period="5d", interval="1d", auto_adjust=True, progress=False, threads=True)
            cl, op = df["Close"], df["Open"]
            cl.index = pd.to_datetime(cl.index).tz_localize(None).normalize(); op.index = cl.index
            if _today in cl.index:
                for z in cl.columns:
                    v, o = cl.loc[_today, z], op.loc[_today, z]
                    if pd.notna(v) and v > 0: LC[z] = float(v)
                    if pd.notna(o) and o > 0: LO[z] = float(o)
        except Exception as e:
            print(f"  live batch failed: {e}")
    # IBKR FIRST (Brad 2026-11-13: "use IBKR when possible"): stocks / ETFs (SMART, adjusted, RTH) and continuous futures incl. Eurex override Yahoo;
    # Yahoo stays only for what IBKR does not carry here (^indexes, foreign listings) or when TWS is down. Stock bars run ~15 min late on this account.
    SRC_OF = {z: "Yahoo" for z in LC}
    try:
        import ib_fetch as _IBF
        _port = _IBF.port_open()
        if _port:
            from ib_async import Stock as _Stock, ContFuture as _CF, util as _util
            _ib, _ = _IBF.connect(_port, client_id=33); _ib.RequestTimeout = 20
            _stall = 0
            try:
                for z in syms:
                    if _stall >= 5: print("  IBKR stopped answering - Yahoo for the rest"); break
                    try:
                        if z.endswith("=F"):
                            root = z[:-2]; ex = _IBF._SPEC_EXCH.get(root)
                            if not ex: continue
                            con = _CF(root, ex, currency=_IBF._CCY.get(ex, "USD"))
                            bars = _ib.reqHistoricalData(con, endDateTime="", durationStr="5 D", barSizeSetting="1 day", whatToShow="TRADES", useRTH=False, formatDate=1) if _ib.qualifyContracts(con) else None
                        elif z.startswith("^") or "." in z or "-" in z: continue
                        else:
                            con = _Stock(_IBF._SYM_MAP.get(z, z), "SMART", "USD")
                            bars = _ib.reqHistoricalData(con, endDateTime="", durationStr="5 D", barSizeSetting="1 day", whatToShow="ADJUSTED_LAST", useRTH=True, formatDate=1) if _ib.qualifyContracts(con) else None
                        _stall = 0
                        if not bars: continue
                        b_ = bars[-1]
                        if pd.Timestamp(str(b_.date)[:10]) == _today and b_.close > 0:
                            LC[z] = float(b_.close); SRC_OF[z] = "IBKR"
                            if b_.open and b_.open > 0: LO[z] = float(b_.open)
                    except TimeoutError:
                        _stall += 1
                    except Exception:
                        pass
                    _ib.sleep(0.03)
            finally:
                _ib.disconnect()
            print(f"  LIVE prices: IBKR {sum(1 for v in SRC_OF.values() if v == 'IBKR')}, Yahoo {sum(1 for v in SRC_OF.values() if v == 'Yahoo')}")
        else:
            print("  TWS not listening - Yahoo only")
    except Exception as e:
        print(f"  IBKR live read failed ({e}) - Yahoo only")
    # FUTURES ARE IBKR ONLY (Brad 2026-12-15: "we need to implement IBKR for all futures"): a future with no IBKR bar for today gets no
    # today bar at all, never Yahoo's delayed read; tef_sheet.py keeps such a trade off the close sheet.
    for z in syms:
        if z.endswith("=F"):
            if SRC_OF.get(z) != "IBKR":
                LC.pop(z, None); LO.pop(z, None)
            FUT_SRC[z] = "IBKR" if SRC_OF.get(z) == "IBKR" else "none"
    if FUT_SRC: print(f"  LIVE futures: IBKR {sum(v == 'IBKR' for v in FUT_SRC.values())} of {len(FUT_SRC)} (no Yahoo fallback)")
    try:
        from synthetic_symbols import SYNTHETIC as _SY
        for nm, spec in _SY.items():                      # synthetic baskets (SMHEW, AIRISK): today's move = the members' move, equal weight
            mem = spec.get("members") or []
            if nm in S and mem:
                _p = _orig(mem, period="5d", interval="1d", auto_adjust=True, progress=False)["Close"]; _p.index = pd.to_datetime(_p.index).tz_localize(None).normalize()
                if _today in _p.index and len(_p) > 1:
                    r_ = (_p.loc[_today] / _p.iloc[-2] - 1).dropna()
                    if len(r_) >= 0.8 * len(mem): LC["__syn_" + nm] = float(r_.mean())
    except Exception as e:
        print(f"  synthetic live read failed: {e}")
    n_add = 0; _prev = _today - pd.tseries.offsets.BDay(1)
    for k, x in S.items():
        c = x["c"].dropna()
        c = c[c.index < _today]; x["c"] = c          # a bar already stamped today came from an earlier intraday pass: replaced by the latest read
        if x.get("o") is not None: x["o"] = x["o"][x["o"].index < _today]
        if not len(c): continue
        if c.index[-1] < _prev - pd.Timedelta(days=1): continue   # a series already behind (crypto micros, stale stores) would turn a multi-day move into 'today'; it stays stale and is skipped
        if "/" in k:
            a, b = k.split("/")
            pa = LC.get(a) if a not in ("SMHEW", "AIRISK") else (S[a]["c"].dropna().iloc[-1] * (1 + LC["__syn_" + a]) if "__syn_" + a in LC and a in S else None)
            pb = LC.get(b) if b not in ("SMHEW", "AIRISK") else (S[b]["c"].dropna().iloc[-1] * (1 + LC["__syn_" + b]) if "__syn_" + b in LC and b in S else None)
            if not pa or not pb: continue
            # ratio of live leg prices, spliced onto the stored ratio at its last level via the legs' own last closes
            la, lb = LC.get(a + "__prev"), None
            v = pa / pb
            if a in S and b in S and len(S[a]["c"].dropna()) and len(S[b]["c"].dropna()):
                v = c.iloc[-1] * (pa / S[a]["c"].dropna().iloc[-1]) / (pb / S[b]["c"].dropna().iloc[-1]) if S[a]["c"].dropna().index[-1] == c.index[-1] == S[b]["c"].dropna().index[-1] else v
            x["c"] = pd.concat([c, pd.Series([v], index=[_today])]); n_add += 1
        elif k in ("SMHEW", "AIRISK"):
            if "__syn_" + k in LC: x["c"] = pd.concat([c, pd.Series([c.iloc[-1] * (1 + LC["__syn_" + k])], index=[_today])]); n_add += 1
        elif k in LC:
            x["c"] = pd.concat([c, pd.Series([LC[k]], index=[_today])]); n_add += 1
            if k in LO:
                if x.get("o") is not None: x["o"] = pd.concat([x["o"].dropna(), pd.Series([LO[k]], index=[_today])])
                x["live_open"] = LO[k]
    LIVE_AT = pd.Timestamp.now().strftime("%H:%M")
    print(f"  LIVE: today's bar on {n_add} of {len(S)} series (IBKR first, Yahoo fallback; read at {LIVE_AT} ET)")

# the session being screened = the most common last date among stocks (rc_hist + the nightly cache)
lasts = pd.Series([x["c"].dropna().index[-1] for x in S.values() if x["g"] == "stocks" and len(x["c"].dropna())])
ASOF = lasts.value_counts().idxmax() if len(lasts) else pd.Timestamp(date.today())
print(f"unusual_moves: {len(S)} instruments, screening {ASOF.date()}")

LENSES = {"day": "Daily move", "gap": "Opening gap", "streak": "Consecutive days", "r4": "4-day return", "r5": "5-day return"}

def tier_of(p):
    for th, lab in TIERS:
        if p >= th: return "up", lab
        if p <= 1 - th: return "down", lab
    return None, None

def tier_lens(lens, p, v):
    """side + tier; the run lens reads its side from the run's sign and its tier from the share of completed runs that got this far."""
    if lens != "streak": return tier_of(p)
    if not np.isfinite(p) or v == 0: return None, None
    share = (1 - p) if v > 0 else p
    for th, lab in TIERS:
        if share <= 1 - th: return ("up" if v > 0 else "down"), lab
    return None, None

def causal_pct(vals, warm=WARM):
    """each value's rank among the values before it (strictly below, ties half); NaN until `warm` earlier values exist."""
    srt, pct = [], np.full(len(vals), np.nan)
    for i, v in enumerate(vals):
        if not np.isfinite(v): continue
        if len(srt) >= warm:
            lo, hi = bisect.bisect_left(srt, v), bisect.bisect_right(srt, v)
            pct[i] = (lo + 0.5 * (hi - lo)) / len(srt)
        bisect.insort(srt, v)
    return pct

def streak_pct(cc, idx, warm_runs=40):
    """consecutive-close lens: signed run length each day (+k = k up closes in a row) and its rarity = share of COMPLETED runs on the same side
    (since START, ended before that day) that reached at least that length. Returned as a rank-like number: up runs 1 - share, down runs share."""
    d = np.sign(np.diff(cc)); run = np.zeros(len(cc)); out = np.full(len(cc), np.nan)
    done = {1: [], -1: []}; cur = 0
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
                share = (len(pool) - bisect.bisect_left(pool, abs(cur))) / len(pool)
                out[i] = 1 - share if cur > 0 else share
    return run, out

O_PKL = None
try: O_PKL = pd.read_pickle(BASE / "cache" / "scan_rangeclose.pkl")
except Exception as e: print(f"  OHLC cache not loaded ({e}) - no gap lens for stocks / ETFs")

rows, suspects, stale, past, n_eval, SCN, EPS = [], [], [], [], {k: 0 for k in LENSES}, {}, {}   # past: (lens, class, side, date, fwd5 - drift)
for t, x in S.items():
    c = x["c"].dropna(); c = c[~c.index.duplicated()].sort_index()
    if len(c) < WARM + 80: continue
    if c.index[-1] < ASOF: stale.append(t); continue
    c = c[(c.index <= ASOF) & (c.index >= START - pd.Timedelta(days=30))]      # the window is the normal: ranks, base rates and drift all since 2023
    bp = t in YIELDS
    r = (c.diff() * 100 if bp else c.pct_change() * 100).replace([np.inf, -np.inf], np.nan).dropna()
    if x["g"] not in ("ratios", "index") and r.tail(252).std() * math.sqrt(252) < 3: continue   # cash-like
    if (r.index >= START).sum() < WARM + 1: continue
    cc_s = c.reindex(r.index); cc = cc_s.values; idx = r.index; N = len(cc)
    def fwd(k, h): return None if k + h >= N else ((cc[k + h] - cc[k]) if bp else (cc[k + h] / cc[k] - 1) * 100)
    mean5 = np.nanmean([fwd(k, 5) for k in range(N - 5)])
    base = {h: np.mean([f > 0 for f in (fwd(k, h) for k in range(N - h)) if f is not None]) * 100 for h in (5, 21)}
    # for the strategy builder (unusual_strategy.py): house time-weighted base per horizon and side, the h-session sd, 1y vol
    import tw_model as _TW
    _wb, _sdh = {}, {}
    for h in (5, 10, 21):
        fs = [(fwd(k, h), _TW.tw(idx[k])) for k in range(N - h)]; fs = [(f, w) for f, w in fs if f is not None]
        tw_ = sum(w for _, w in fs) or 1
        _wb[h] = {"long": round(sum(w for f, w in fs if f > 0) / tw_ * 100, 2), "short": round(sum(w for f, w in fs if f < 0) / tw_ * 100, 2)}
        _sdh[h] = round(float(np.std([f for f, _ in fs])), 4) if fs else None
    vol1y = round(float(r.tail(252).std() * math.sqrt(252)), 1) if not bp else None
    jump = (t not in VOLX) and not bp and (r.tail(63).abs() > 50).any()
    sdv = float(np.std(r.values[-VOLN - 1:-1], ddof=1)) if N > VOLN + 2 else np.nan
    # ---- the lens series: value per day + causal rank (window START..), all aligned to idx ----
    L = {}
    inwin = idx >= START
    def ranked(series):
        v = np.where(inwin, series, np.nan); p = np.full(N, np.nan); w = np.flatnonzero(inwin)
        p[w] = causal_pct(series[w]); return p
    L["day"] = (r.values, ranked(r.values))
    for n, key in ((4, "r4"), (5, "r5")):
        rn = np.full(N, np.nan); rn[n:] = (cc[n:] - cc[:-n]) if bp else (cc[n:] / cc[:-n] - 1) * 100
        L[key] = (rn, ranked(rn))
    run, sp = streak_pct(cc, idx); L["streak"] = (run, sp)
    op = None
    if x.get("o") is not None: op = x["o"]
    elif O_PKL is not None and t in O_PKL["Open"].columns and x["g"] in ("stocks", "equity_etfs", "bond_etfs"):
        op = O_PKL["Open"][t]
        if x.get("live_open"):
            op = op.copy(); op.index = pd.to_datetime(op.index).tz_localize(None).normalize(); op = pd.concat([op[op.index < c.index[-1]], pd.Series([x["live_open"]], index=[c.index[-1]])])
    if op is not None and not bp:
        op = op.copy(); op.index = pd.to_datetime(op.index).tz_localize(None).normalize(); op = op[~op.index.duplicated()].reindex(idx)
        pc = O_PKL["Close"][t].copy() if (O_PKL is not None and x.get("o") is None and t in O_PKL["Close"].columns) else c
        pc.index = pd.to_datetime(pc.index).tz_localize(None).normalize(); pc = pc[~pc.index.duplicated()].reindex(idx)
        gp = (op.values / pc.shift(1).values - 1) * 100        # open vs prior close, on the SAME source's bars (adjustment-consistent)
        if np.isfinite(gp[-1]) and np.isfinite(gp).sum() > WARM + 50: L["gap"] = (gp, ranked(gp))
    e = EC.get(t) or {}
    ern_react = any(str(p.get("session")) == str(ASOF.date()) for p in (e.get("past") or [])[:2])
    nxt = (e.get("next") or {}).get("date")
    ern_soon = bool(nxt) and str(ASOF.date()) < nxt <= str((ASOF + pd.tseries.offsets.BDay(10)).date())
    for lens, (val, pct) in L.items():
        if not np.isfinite(pct).any(): continue
        n_eval[lens] += 1; SCN.setdefault(lens, {}).setdefault(cluster_of(t, x), set()).add(t)
        own = {"up": {5: [], 21: []}, "down": {5: [], 21: []}}; lastk = {"up": -99, "down": -99}; eps = {"up": [], "down": []}
        for k in range(N - 1):                       # earlier tail days on this lens -> own record + screen context
            if not np.isfinite(pct[k]): continue
            sd, _ = tier_lens(lens, pct[k], val[k])
            if not sd: continue
            f5 = fwd(k, 5)
            if f5 is not None: past.append((lens, x["g"], sd, str(idx[k].date()), f5 - mean5))
            if k - lastk[sd] >= 5:
                lastk[sd] = k
                eps[sd].append([str(idx[k].date())] + [None if fwd(k, h) is None else round(fwd(k, h), 3) for h in range(1, 22)])
                for h in (5, 21):
                    f = fwd(k, h)
                    if f is not None: own[sd][h].append(f)
        p_now = pct[-1]
        if not np.isfinite(p_now): continue
        v = float(val[-1])
        side, tier = tier_lens(lens, p_now, v)
        if not side: continue
        if lens == "streak":
            k0 = N - 1 - int(abs(v)); move = fwd(k0, int(abs(v))) if k0 >= 0 else None
            desc = f"{int(abs(v))} {'up' if v > 0 else 'down'} closes in a row"
        else:
            move = v; desc = {"day": "close to close", "gap": "open vs prior close", "r4": "4 sessions", "r5": "5 sessions"}[lens]
        vm = (move / (sdv * math.sqrt({"day": 1, "gap": 1, "r4": 4, "r5": 5}.get(lens, max(1, abs(v)))))) if (move is not None and sdv and sdv > 0) else None
        roll = x["g"] == "futures" and lens == "day" and vm is not None and abs(vm) > 6 and abs(move) > 6
        rec = {h: ({"n": len(own[side][h]), "up": round(float(np.mean([f > 0 for f in own[side][h]]) * 100), 1), "bup": round(float(base[h]), 1),
                    "med": round(float(np.median(own[side][h])), 2)} if own[side][h] else None) for h in (5, 21)}
        row = {"t": t, "label": x.get("label", t), "class": x["g"], "cluster": cluster_of(t, x), "lens": lens, "lens_label": LENSES[lens], "what": desc,
               "side": side, "tier": tier, "move": None if move is None else round(move, 2), "run": int(v) if lens == "streak" else None,
               "unit": "bp" if bp else "%", "pct": round(float(p_now) * 100, 1), "volx": round(vm, 1) if vm is not None else None,
               "px": round(float(c.iloc[-1]), 4), "own": rec, "earnings": "reaction" if ern_react else (f"reports {nxt}" if ern_soon else ""),
               "next_report": nxt, "vol1y": vol1y, "wbase": _wb, "sdh": _sdh}
        EPS[f"{t}|{lens}"] = eps[side]
        (suspects if (jump or roll) else rows).append(dict(row, why=("a >50% one-day move in the last 63 sessions" if jump else "futures roll-sized day") if (jump or roll) else None))

if n_eval["day"] < 200:
    print(f"unusual_moves: only {n_eval['day']} instruments have a close for {ASOF.date()} - data not in yet, not building"); sys.exit(0)
order = {"1%": 0, "2.5%": 1, "10%": 2}; lorder = list(LENSES)
rows.sort(key=lambda r: (order[r["tier"]], lorder.index(r["lens"]), -abs(r["pct"] - 50)))

# ── clusters per lens: share of each group that flagged today ──
clusters = []
for lens in LENSES:
    CL = {}
    for r_ in (r for r in rows if r["lens"] == lens):
        k = CL.setdefault(r_["cluster"], {"lens": lens, "lens_label": LENSES[lens], "cluster": r_["cluster"], "up": 0, "down": 0, "top_up": 0, "top_down": 0, "names": []})
        k[r_["side"]] += 1
        if r_["tier"] != "10%": k["top_" + r_["side"]] += 1
        k["names"].append(r_["t"])
    for k in CL.values():
        n = len(SCN.get(lens, {}).get(k["cluster"], ())) or 1
        k["scanned"] = n; k["share"] = round((k["up"] + k["down"]) / n * 100); k["names"] = k["names"][:8]
        k["wide"] = k["share"] >= 40 and k["up"] + k["down"] >= 4
        k["read"] = ("one move: " if k["wide"] else "") + (f"{k['up']} up" if k["up"] else "") + (" / " if k["up"] and k["down"] else "") + (f"{k['down']} down" if k["down"] else "")
        clusters.append(k)
clusters.sort(key=lambda k: (-k["wide"], -(k["top_up"] + k["top_down"]), -(k["up"] + k["down"])))   # group-wide moves first, any lens

# ── screen context: per lens x class x side, has a tail day been followed by a fade or a continuation? ──
P = pd.DataFrame(past, columns=["lens", "g", "side", "d", "f5"]); cells = []
for lens in LENSES:
    for g in CLASS:
        for sd in ("up", "down"):
            day = P[(P.lens == lens) & (P.g == g) & (P.side == sd)].groupby("d")["f5"].median()
            if len(day) < 20: continue
            fade = (day < 0) if sd == "up" else (day > 0); k = int(fade.sum())
            cells.append({"lens": lens, "g": g, "side": sd, "days": len(day), "fade": round(k / len(day) * 100, 1), "med": round(float(day.median()), 2),
                          "p": float(binomtest(k, len(day), .5).pvalue)})
ps = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); qm = 1.0
for rk, i in enumerate(ps, 1): cells[i]["qr"] = cells[i]["p"] * len(cells) / rk
for i in reversed(ps): qm = min(qm, cells[i]["qr"]); cells[i]["q"] = round(min(1, qm), 3)
for c_ in cells:
    c_.pop("qr", None)
    c_["read"] = ("fades" if c_["fade"] >= 55 else "keeps going" if c_["fade"] <= 45 else "no lean") if c_["q"] <= 0.20 else "no edge"

ntier = {lens: {lab: {"up": sum(1 for r in rows if r["lens"] == lens and r["tier"] == lab and r["side"] == "up"),
                      "down": sum(1 for r in rows if r["lens"] == lens and r["tier"] == lab and r["side"] == "down")} for _, lab in TIERS} for lens in LENSES}
out = {"asof": str(ASOF.date()), "built": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "window_start": str(START.date()), "warm": WARM, "lenses": LENSES,
       "n_universe": len(S), "n_eval": n_eval, "n_stale": len(stale), "tiers": ntier, "rows": rows, "clusters": clusters, "suspects": suspects, "context": cells,
       "method": "Each lens ranked against the instrument's own values since 2023-01-01, causal (each day vs the days before it, 252+ prior): daily close-to-close move, "
                 "opening gap (open vs prior close; stocks, ETFs, indexes), 4- and 5-session returns, and consecutive closes (the current run's length vs every completed "
                 "run on the same side since 2023, 40+ runs). Tiers 10% / 2.5% / 1% each tail. Vol multiple = move / (sd of the previous 63 daily moves x sqrt of the span). A screen: no size, no trade."}
LIVE_DIR = BASE / "backtest" / "live"; LIVE_DIR.mkdir(exist_ok=True)
if A.live: out["live_at"] = LIVE_AT; out["fut_src"] = FUT_SRC
if not A.live: (BASE / "web/data/unusual_moves.json").write_text(json.dumps(out, separators=(",", ":"), default=str), encoding="utf-8")
(LIVE_DIR if A.live else BASE / "backtest") .joinpath("unusual_episodes.json").write_text(json.dumps({"asof": str(ASOF.date()), "eps": EPS}, separators=(",", ":")), encoding="utf-8")   # each flag's past tail days: [date, fwd 1..21 sessions]
print(f"unusual_moves {ASOF.date()}: {len(stale)} stale, {len(rows)} flags, {len(suspects)} data suspects")
for lens in LENSES:
    v = ntier[lens]; print(f"  {LENSES[lens]:<17} ranked {n_eval[lens]:>3}: " + ", ".join(f"{lab} {x['up']}/{x['down']}" for lab, x in v.items()))
for k in clusters[:10]: print(f"   [{k['lens']:<6}] {k['cluster']:<28} {k['up']:>3} up {k['down']:>3} down of {k['scanned']:>3} ({k['share']}%)  {', '.join(k['names'][:6])}")

# ── private copy with the live book (Morning Desk + the PDF; never in web/) ──
try:
    import flash; HELD = {}
    for h in flash.held_book(): HELD.setdefault(h["sym"], h["dir"])
except Exception as e:
    print(f"  held book unavailable: {e}"); HELD = {}
def held_of(t):
    if t in HELD: return f"held {HELD[t]}"
    legs = t.split("/") if "/" in t else []
    if len(legs) == 2 and all(l in HELD for l in legs) and HELD[legs[0]] != HELD[legs[1]]: return f"pair held {'long' if HELD[legs[0]] == 'long' else 'short'}"
    return ""
for r_ in rows: r_["held"] = held_of(r_["t"])
(LIVE_DIR if A.live else BASE / "backtest").joinpath("unusual_moves.json").write_text(json.dumps(out, separators=(",", ":"), default=str), encoding="utf-8")

if A.no_pdf: sys.exit(0)
# ───────────────────────── PDF briefing ─────────────────────────
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import BaseDocTemplate, Frame, NextPageTemplate, PageBreak, PageTemplate, Spacer, TableStyle
from pdf_kit import MUTE, RED, Pp, table, footer, cover
OUT = BASE / "reports" / f"Unusual_Moves_{ASOF.date()}.pdf"
def mv(r):
    if r["move"] is None: return "—"
    return f'{r["move"]:+.1f} bp' if r["unit"] == "bp" else f'{r["move"]:+.2f}%'
def ownt(r, h):
    o = r["own"].get(h)
    return "—" if not o else f'{o["up"]:.0f}% <font color="{MUTE}">vs {o["bup"]:.0f} · n{o["n"]}</font>'
def style(tb, hdr=()):
    tb.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)] +
                           [("BACKGROUND", (0, i), (-1, i), colors.HexColor("#e8eef1")) for i in hdr] + [("SPAN", (0, i), (-1, i)) for i in hdr])); return tb
def flag_tbl(rr, show_lens=False):
    t = [["Instrument", "Lens" if show_lens else "Move", "Move" if show_lens else "Rank", "Rank" if show_lens else "Vol x", "Past tails: 5d up", "21d up", "Note"]]; hdr = []; cur = None
    for r in sorted(rr, key=lambda r: (r["cluster"], r["t"], lorder.index(r["lens"]))):
        if r["cluster"] != cur: cur = r["cluster"]; hdr.append(len(t)); t.append([f"<b>{cur}</b>", "", "", "", "", "", ""])
        nm = r["t"] + (f' <font size="6" color="{MUTE}">{r["label"][:20]}</font>' if r["label"] != r["t"] else "") + (f' <font size="6" color="{RED}"><b>{r["held"]}</b></font>' if r.get("held") else "")
        mvs = mv(r) + (f' <font size="6" color="{MUTE}">{r["what"]}</font>' if r["lens"] == "streak" else "")
        rk = f'{r["pct"]:.1f} · {r["tier"]}'
        t.append([nm, r["lens_label"], mvs, rk, ownt(r, 5), ownt(r, 21), r["earnings"]] if show_lens else
                 [nm, mvs, rk, "" if r["volx"] is None else f'{r["volx"]:+.1f}', ownt(r, 5), ownt(r, 21), r["earnings"]])
    w = [1.55, .9, 1.0, .75, 1.15, 1.0, .65] if show_lens else [1.85, .95, .8, .45, 1.2, 1.05, .7]
    return style(table(t, w), hdr)
doc = BaseDocTemplate(str(OUT), pagesize=letter, leftMargin=.7 * inch, rightMargin=.7 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch,
                      title=f"Unusual Moves - {ASOF.date()}", author="AlphaQuery Intelligence")
top = [r for r in rows if r["tier"] != "10%"]; n1 = sum(1 for r in rows if r["tier"] == "1%")
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Unusual Moves", f"Session of {ASOF:%A, %B %d, %Y}", "Daily moves, gaps, runs of closes and 4- / 5-day returns in each instrument's own tails since 2023",
    [f"{n_eval['day']} instruments ranked: single stocks, ETFs, bond ETFs, futures, ratio spreads, indexes and yields",
     f"{len(rows)} flags across 5 lenses · {len(top)} in the 2.5% tails · {n1} in the 1% tails · {len(suspects)} data suspects set aside",
     "Clusters first: one event across many names is one event"],
    ["CONFIDENTIAL - internal research. A screen of unusual price behaviour, not a signal, a size or a recommendation.",
     "Anything here still goes through the house tests (Query Machine, truth test, structures) before the desk."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=footer(f"Unusual Moves · {ASOF.date()} · internal research"))])
summ = [["Lens", "Ranked", "1% up", "1% down", "2.5% up", "2.5% down", "10% up", "10% down"]] + [[LENSES[l], n_eval[l]] + sum(([ntier[l][lab]["up"], ntier[l][lab]["down"]] for _, lab in TIERS), [])
        for l in LENSES]
clt = [["Lens", "Cluster", "Up", "Down", "Of", "Share", "2.5% tails", "Names"]] + [[k["lens_label"], k["cluster"], k["up"], k["down"], k["scanned"], f'{k["share"]}%',
       k["top_up"] + k["top_down"], ", ".join(k["names"][:5])] for k in clusters[:28]]
E = [NextPageTemplate("body"), PageBreak(), Pp("TODAY", "kick"), Pp(f"{len(rows)} unusual readings on {ASOF:%b %d}", "h1"),
     Pp(f"Five lenses, each ranked against the instrument's own values since {START:%b %Y}, each day only against the days before it: the close-to-close move, "
        "the opening gap (open vs prior close; stocks, ETFs and indexes - futures trade overnight and ratios have no open), the 4- and 5-session returns, and runs of "
        "consecutive closes (the current run's length against every completed run on the same side). The 10% tails are the net; the 2.5% and 1% tails are the headline. "
        "Vol x = the move in multiples of the instrument's typical daily move over the previous 63 sessions, scaled to the span. Yields are in basis points; ratio spreads are A/B."),
     style(table(summ, [1.45, .6, .55, .65, .6, .7, .6, .7])), Spacer(1, 6), Pp("Clusters", "h2"), style(table(clt, [1.0, 1.75, .4, .45, .4, .5, .6, 1.95])),
     Pp("A cluster with a large share flagged is one event across many names, not many separate ideas. The same name can flag on several lenses.", "s")]
hl = [r for r in rows if r.get("held")]
if hl: E += [Pp("In the book", "h2"), flag_tbl(hl, show_lens=True)]
E += [PageBreak(), Pp("1 · THE HEADLINE", "kick"), Pp("2.5% and 1% tails, every lens", "h1"), flag_tbl(top, show_lens=True) if top else Pp("Nothing reached the 2.5% tails today.")]
for lens in LENSES:
    rr = [r for r in rows if r["lens"] == lens and r["tier"] == "10%"]
    if rr: E += [PageBreak(), Pp(f"2 · THE NET · {LENSES[lens].upper()}", "kick"), Pp(f"{LENSES[lens]}: 10% tails ({len(rr)})", "h1"), flag_tbl(rr)]
E += [Pp("Rank = the share of the instrument's earlier since-2023 values below today's (for runs: 100 minus the share of completed runs that reached this length, or that share "
         "for down runs). Past tails = after every earlier 10%-tail day on the same lens and side (episodes at least 5 sessions apart), the share of 5- and 21-session moves "
         "that finished higher, vs the instrument's normal share since 2023. Context, not a test.", "s")]
if suspects: E += [Pp("Set aside - data suspects", "h2"), table([["Instrument", "Lens", "Class", "Move", "Why"]] + [[s["t"], s["lens_label"], CLASS[s["class"]], mv(s), s["why"]] for s in suspects], [1.3, 1.1, 1.0, .8, 2.8])]
gc = [["Lens · class · side", "Days", "Faded", "Median 5d (drift-adj.)", "p", "BH q", "Read"]] + [[f'{LENSES[c["lens"]]} · {CLASS[c["g"]]} · {c["side"]}', c["days"], f'{c["fade"]:.0f}%',
      f'{c["med"]:+.2f}', f'{c["p"]:.3f}', f'{c["q"]:.2f}', f'<b>{c["read"]}</b>' if c["read"] != "no edge" else "no edge"] for c in cells]
E += [PageBreak(), Pp("3 · HAS THE SCREEN BEEN PREDICTIVE?", "kick"), Pp("Screen context", "h1"),
      Pp("Every earlier 10%-tail day of every instrument since early 2024, per lens, ranked the same causal way. For each date, the class median of the next 5 sessions' "
         "move minus each name's own average 5-session move (so drift cannot fake a fade). Faded = share of dates where that median went against the move. "
         "Benjamini-Hochberg across every cell of every lens; a read needs q ≤ 0.20."), table(gc, [2.6, .5, .5, 1.2, .5, .5, .8]),
      Pp("A lens and class with no edge means today's flags there are unusual, not predictive. The screen's own forward record is in the idea ledger.", "s")]
doc.build(E)
print("saved", OUT)
