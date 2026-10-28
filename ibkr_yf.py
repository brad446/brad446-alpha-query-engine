"""ibkr_yf.py - IBKR-FIRST daily bars behind every `yf.download(...)` in the research pipelines (Brad 2026-10-27: "convert to IBKR tonight").

    import yfinance as yf
    import ibkr_yf          # noqa - one line under the yfinance import; nothing else in the script changes

While the flag file IBKR_PRIMARY exists, yfinance.download() is answered from IBKR wherever IBKR has the series, in the exact shape yfinance
1.2 returns (MultiIndex (Price, Ticker), or (Ticker, Price) with group_by="ticker"; index "Date"; auto_adjust fields):
  - stocks / ETFs / indexes / FX: cache/ibkr_bars/<SYM>.pkl (ibkr_bars.py, IBKR ADJUSTED_LAST after the close);
  - futures (=F): web/data/ibkr_hist/<ROOT>=F.json (ibkr_hist_export.py, IBKR continuous, ROLL-ADJUSTED - so Yahoo's silent roll jumps vanish).
Yahoo is used ONLY where IBKR cannot answer, per symbol, and every fallback is logged (cache/ibkr_bars/_usage.json + _wanted.json, which the
next ibkr_bars.py run adds to the store):
  - intraday intervals, actions=True requests;
  - a symbol IBKR does not have, or whose store is stale (older than the last completed session);
  - history OLDER than IBKR's first bar: Yahoo closes are spliced before it, scaled to IBKR's level at the join (as the Query Machine does);
  - during US market hours, any request that needs TODAY's still-forming bar (the store holds completed sessions only) - the intraday passes
    keep reading Yahoo's live bar until the intraday feed moves to IBKR too.
auto_adjust=False on a store symbol returns IBKR's adjusted close as both Close and Adj Close (logged as 'unadjusted_asked'); FX and indexes
have no adjustments, so they are exact. Remove the IBKR_PRIMARY flag file to revert every script to Yahoo instantly.
"""
import atexit, json, os, re, sys
from datetime import datetime, date, timedelta
from pathlib import Path
import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
STORE = BASE / "cache" / "ibkr_bars"
FUT = BASE / "web" / "data" / "ibkr_hist"
FLAG = BASE / "IBKR_PRIMARY"
_orig = getattr(yf.download, "_ibkr_orig", yf.download)
_use = {"ibkr": {}, "yahoo": {}, "spliced": {}, "unadjusted_asked": {}}
_IDX = None
# FX dating (2026-10-28): IBKR dates an FX day by its NY 17:00 close, Yahoo stamps a midnight-London snapshot one day later (IBKR Oct 26
# = Yahoo Oct 27; daily-return corr ~0.9 at a one-day shift, ~0 unshifted). Brad chose IBKR's dating: FX signals land one session earlier
# than on Yahoo. False = FX back on Yahoo.
SERVE_FX = True                  # Brad 2026-10-28: "IBKR" - FX on IBKR's NY-close dating


def active():
    """IBKR bars on? AQ_IBKR_PRIMARY=1 / 0 in the environment decides for THIS process only (ibkr_bars.ps1 comparison builds, 2026-10-28 -
    the old way flipped the shared flag file and the 18:30 nightly ran on IBKR when the pass died mid-way); otherwise the IBKR_PRIMARY file."""
    e = os.environ.get("AQ_IBKR_PRIMARY")
    return e == "1" if e in ("0", "1") else FLAG.exists()


def _idx():
    global _IDX
    if _IDX is None:
        try: _IDX = json.loads((STORE / "_index.json").read_text(encoding="utf-8"))
        except Exception: _IDX = {}
    return _IDX


def _last_session(d=None):
    """the last COMPLETED session the store must hold: today once the 16:00 close has passed on a weekday, else the previous weekday"""
    n = datetime.now()
    if d is None and n.weekday() < 5 and (n.hour, n.minute) >= (16, 0): return n.date()
    d = d or date.today(); d -= timedelta(days=1)
    while d.weekday() >= 5: d -= timedelta(days=1)
    return d


def _in_rth():
    n = datetime.now(); return n.weekday() < 5 and (9, 30) <= (n.hour, n.minute) < (16, 0)


def _frame_store(sym):
    p = STORE / f"{sym}.pkl"
    if not p.exists(): return None
    df = pd.read_pickle(p)
    return df if len(df) else None


def _frame_fut(sym):
    p = FUT / f"{sym}.json"
    if not p.exists(): return None
    try: j = json.loads(p.read_text(encoding="utf-8"))
    except Exception: return None
    df = pd.DataFrame({"Open": j["o"], "High": j["h"], "Low": j["l"], "Close": j["c"], "Volume": j.get("v") or [0] * len(j["d"])},
                      index=pd.DatetimeIndex(pd.to_datetime(j["d"]), name="Date"))
    # an evening export carries a stub bar for the NEXT trade date (Globex reopened at 18:00 ET) - not a finished session
    return df[df.index <= pd.Timestamp(date.today())]


def _window(start, end, period):
    """(start, end, last_n) like yfinance: end is exclusive; 'Nd' periods are the last N sessions."""
    s = pd.Timestamp(start) if start is not None else None
    e = pd.Timestamp(end) if end is not None else None
    n = None
    if s is None and period not in (None, "max"):
        m = re.fullmatch(r"(\d+)(d|wk|mo|y)", str(period)); today = pd.Timestamp(date.today())
        if str(period) == "ytd": s = pd.Timestamp(date.today().year, 1, 1)
        elif m:
            k, u = int(m.group(1)), m.group(2)
            if u == "d": n = k
            elif u == "wk": s = today - pd.Timedelta(weeks=k)
            elif u == "mo": s = today - pd.DateOffset(months=k)
            else: s = today - pd.DateOffset(years=k)
    elif s is None and start is None and period is None:
        s = pd.Timestamp(date.today()) - pd.DateOffset(months=1)        # yfinance default period = 1mo
    return s, e, n


def _splice(ibk, yah):
    """Yahoo history BEFORE IBKR's first bar, scaled to IBKR's level at the join."""
    if yah is None or not len(yah): return ibk
    yah = yah.dropna(subset=["Close"]); first = ibk.index[0]
    j = yah.index[yah.index <= first]
    if not len(j): return ibk
    k = float(ibk["Close"].iloc[0]) / float(yah.loc[j[-1], "Close"]) if float(yah.loc[j[-1], "Close"]) else 1.0
    old = yah[yah.index < first][["Open", "High", "Low", "Close", "Volume"]].copy()
    for c in ("Open", "High", "Low", "Close"): old[c] = old[c] * k
    return pd.concat([old, ibk])


def _yahoo(tickers, **kw):
    kw = dict(kw, group_by="ticker", multi_level_index=True, progress=False)
    res = _orig(list(tickers), **kw)
    out = {}
    if res is None or not len(res): return out
    for t in tickers:
        try:
            if isinstance(res.columns, pd.MultiIndex) and t in res.columns.get_level_values(0):
                f = res[t].dropna(how="all")
                if len(f): out[t] = f
        except Exception: pass
    return out


def download(tickers=None, start=None, end=None, period=None, interval="1d", auto_adjust=True, group_by="column", actions=False,
             multi_level_index=True, **kw):
    if not active() or str(interval) not in ("1d",) or actions:
        return _orig(tickers, start=start, end=end, period=period, interval=interval, auto_adjust=auto_adjust, group_by=group_by,
                     actions=actions, multi_level_index=multi_level_index, **kw)
    syms = tickers.replace(",", " ").split() if isinstance(tickers, str) else list(tickers)
    syms = list(dict.fromkeys(syms))
    s, e, n = _window(start, end, period)
    needs_today = (e is None or e > pd.Timestamp(date.today())) and _in_rth()
    last_ok = pd.Timestamp(_last_session()); idx = _idx(); who = Path(sys.argv[0]).name
    frames, missing, older = {}, [], {}
    for t in syms:
        f = None if (t.endswith("=X") and not SERVE_FX) else (_frame_fut(t) if t.endswith("=F") else _frame_store(t))
        fresh = f is not None and (f.index[-1] >= last_ok)
        if f is None or not fresh or needs_today:
            missing.append(t); continue
        if s is not None and f.index[0] > s + pd.Timedelta(days=10):      # history older than IBKR's -> splice Yahoo before it
            older[t] = f
        frames[t] = f
    yk = dict(start=start, end=end, period=period, interval=interval, auto_adjust=auto_adjust, **{k: v for k, v in kw.items() if k in ("prepost", "threads", "timeout", "repair", "keepna", "rounding")})
    if missing:
        for t, f in _yahoo(missing, **yk).items(): frames[t] = f; _use["yahoo"][t] = _use["yahoo"].get(t, 0) + 1
    if older:
        yo = _yahoo(list(older), **dict(yk, auto_adjust=True))
        for t, f in older.items():
            if t in yo: frames[t] = _splice(f, yo[t]); _use["spliced"][t] = _use["spliced"].get(t, 0) + 1
    for t in syms:
        if t in frames and t not in missing:
            _use["ibkr"][t] = _use["ibkr"].get(t, 0) + 1
            if not auto_adjust and not t.endswith("=F") and not t.startswith("^") and not t.endswith("=X"):
                _use["unadjusted_asked"][t] = _use["unadjusted_asked"].get(t, 0) + 1
    out = {}
    for t in syms:
        f = frames.get(t)
        if f is None: continue
        f = f.copy(); f.index = pd.DatetimeIndex(f.index).tz_localize(None); f.index.name = "Date"
        if s is not None: f = f[f.index >= s]
        if e is not None: f = f[f.index < e]
        if n is not None: f = f.iloc[-n:]
        if t not in missing:                                               # IBKR frame (Open/High/Low/Close/Volume) -> yfinance's fields
            base = f[["Open", "High", "Low", "Close", "Volume"]]
            if auto_adjust: f = base[["Close", "High", "Low", "Open", "Volume"]]
            else: f = pd.concat([base["Close"].rename("Adj Close"), base[["Close", "High", "Low", "Open", "Volume"]]], axis=1)
        out[t] = f
    if not out:
        return pd.DataFrame()
    order = sorted(out)                                                  # yfinance returns tickers sorted
    if group_by == "ticker":                                             # ... and per-ticker fields Open, High, Low, Close, (Adj Close), Volume
        fo = ["Open", "High", "Low", "Close"] + (["Adj Close"] if not auto_adjust else []) + ["Volume"]
        out = {t: out[t][[c for c in fo if c in out[t].columns]] for t in order}
    else:
        out = {t: out[t] for t in order}
    syms = order
    wide = pd.concat(out, axis=1, names=["Ticker", "Price"]).sort_index()
    if group_by != "ticker":
        wide = wide.swaplevel(0, 1, axis=1); wide.columns.names = ["Price", "Ticker"]
        fields = [c for c in (["Adj Close"] if not auto_adjust else []) + ["Close", "High", "Low", "Open", "Volume"] if c in wide.columns.get_level_values(0)]
        wide = wide.reindex(columns=pd.MultiIndex.from_product([fields, [t for t in syms if t in out]], names=["Price", "Ticker"]))
    if not multi_level_index and len(out) == 1:
        wide.columns = wide.columns.droplevel("Ticker")
    return wide


def _save():
    if not any(_use.values()): return
    try:
        p = STORE / "_usage.json"; u = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        who = Path(sys.argv[0]).name or "?"; day = date.today().isoformat()
        u.setdefault(day, {})[who] = {k: (sorted(v) if k != "ibkr" else len(v)) for k, v in _use.items()}
        for d in sorted(u)[:-14]: u.pop(d)
        p.write_text(json.dumps(u, indent=0), encoding="utf-8")
        w = STORE / "_wanted.json"; wd = json.loads(w.read_text(encoding="utf-8")) if w.exists() else {}
        for t in _use["yahoo"]:
            if not t.endswith("=F") and len(t) <= 12: wd[t] = day
        w.write_text(json.dumps(wd, indent=0), encoding="utf-8")
    except Exception: pass


download._ibkr_orig = _orig
yf.download = download
atexit.register(_save)
