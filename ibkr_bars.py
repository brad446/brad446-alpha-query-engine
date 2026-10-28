"""ibkr_bars.py - the IBKR DAILY-BAR STORE: every stock / ETF / index / FX series the research pipelines read, from IBKR instead of Yahoo
(Brad 2026-10-27: "cant we just utilize IBKR instead of YHOO as our primary source?" ... "yes, convert to IBKR tonight after the close").

Why: Yahoo's continuous futures roll silently (2026-10-27 pre-market: NG=F "+16%" was the Nov->Dec roll; IBKR's dated NGX6 was +1.35%),
its daily bars settle late (the 06:30 morning refresh exists only for that) and its downloads hang (the 10-27 refresh lost Range-Close and
Daily Testing to 12-minute watchdog kills).

    python ibkr_bars.py              build / refresh the store (scheduled after the close; ~20-40 min; skips cleanly if TWS is down)
    python ibkr_bars.py SPY AAPL     just these
    python ibkr_bars.py --check      compare the store with Yahoo (returns correlation + mismatch per symbol) -> cache/ibkr_bars/_check.json

Store: cache/ibkr_bars/<SYM>.pkl (DataFrame Open/High/Low/Close/Volume, IBKR ADJUSTED_LAST = split- and dividend-adjusted like Yahoo's
auto_adjust) + _index.json. Universe = rc_hist + the top-400 earnings universe + Range-Close universe + pair legs + index / FX map + every
symbol the Yahoo shim (ibkr_yf.py) had to fall back on (_wanted.json). Futures (=F) are NOT here: they come from web/data/ibkr_hist
(ibkr_hist_export.py, roll-adjusted continuous). Client id 64, read-only.
"""
import json, socket, sys, time
from datetime import datetime, date, timedelta
from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parent
STORE = BASE / "cache" / "ibkr_bars"; STORE.mkdir(parents=True, exist_ok=True)
CID, PORT = 64, 7496
FULL = "25 Y"
# Yahoo symbol -> IBKR (secType, symbol, exchange, currency, whatToShow)
INDEX = {"^GSPC": ("IND", "SPX", "CBOE"), "^SPX": ("IND", "SPX", "CBOE"), "^VIX": ("IND", "VIX", "CBOE"), "^NDX": ("IND", "NDX", "NASDAQ"),
         "^RUT": ("IND", "RUT", "RUSSELL"), "^OEX": ("IND", "OEX", "CBOE"), "^TNX": ("IND", "TNX", "CBOE"), "^IRX": ("IND", "IRX", "CBOE"),
         "^FVX": ("IND", "FVX", "CBOE"), "^TYX": ("IND", "TYX", "CBOE"), "^SOX": ("IND", "SOX", "NASDAQ"), "^VIX3M": ("IND", "VIX3M", "CBOE"),
         "^VVIX": ("IND", "VVIX", "CBOE"), "^RVX": ("IND", "RVX", "CBOE"), "^DJI": ("IND", "INDU", "CME"),
         "^VXN": ("IND", "VXN", "CBOE"), "^GVZ": ("IND", "GVZ", "CBOE"), "^OVX": ("IND", "OVX", "CBOE"), "^SKEW": ("IND", "SKEW", "CBOE"),
         "^RUI": ("IND", "RUI", "RUSSELL"), "^RUA": ("IND", "RUA", "RUSSELL"), "^MID": ("IND", "MID", "CBOE")}     # ^MOVE (ICE BofA) has no IBKR index - stays on Yahoo
FX = {"EURUSD=X", "USDJPY=X", "GBPUSD=X", "AUDUSD=X", "USDCAD=X", "USDCHF=X", "NZDUSD=X", "USDCNH=X", "USDMXN=X", "EURJPY=X", "EURGBP=X",
      "JPY=X", "CAD=X", "CHF=X", "CNH=X", "MXN=X"}
YIELD10 = {"^IRX", "^FVX", "^TNX", "^TYX"}     # IBKR quotes these CBOE yield indexes x10 (TNX 49.95 = 4.995%) - stored /10 like Yahoo
SYM = {"BRK-B": "BRK B", "BRK.B": "BRK B", "BRK-A": "BRK A", "BRK.A": "BRK A", "BF-B": "BF B", "BF.B": "BF B"}


def jl(p, d=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return d


def universe():
    u = set()
    u |= {p.stem for p in (BASE / "web" / "data" / "rc_hist").glob("*.json")}
    eu = jl(BASE / "web" / "data" / "earnings_universe.json", {}) or {}
    for r in eu.get("stocks") or []:
        u.add(r.get("t")); u.update(r.get("siblings") or [])
    rc = jl(BASE / "web" / "data" / "rangeclose_universe.json", {}) or {}
    for k in ("stocks", "etfs"):
        for t in rc.get(k) or []: u.add(t[0] if isinstance(t, list) else t)
    pu = jl(BASE / "web" / "data" / "pair_universe.json", {}) or {}
    u |= set((pu.get("px") or {}).keys())
    u |= set((jl(STORE / "_wanted.json", {}) or {}).keys())
    u |= set(INDEX) | FX
    return sorted(x for x in u if x and isinstance(x, str) and not x.endswith("=F") and "/" not in x and " vs " not in x and len(x) <= 12)


def contract(sym):
    from ib_async import Stock, Index, Forex
    if sym in INDEX:
        st, s, ex = INDEX[sym]; return Index(s, ex, "USD"), "TRADES"
    if sym in FX:
        p = sym[:-2]
        p = {"JPY": "USDJPY", "CAD": "USDCAD", "CHF": "USDCHF", "CNH": "USDCNH", "MXN": "USDMXN"}.get(p, p)
        return Forex(p), "MIDPOINT"
    return Stock(SYM.get(sym, sym), "SMART", "USD"), "ADJUSTED_LAST"


def fetch(ib, sym, duration):
    from ib_async import util
    c, what = contract(sym)
    q = ib.qualifyContracts(c)
    if not q or not q[0]: return None
    bars = ib.reqHistoricalData(q[0], endDateTime="", durationStr=duration, barSizeSetting="1 day", whatToShow=what, useRTH=True, formatDate=1)
    if not bars: return None
    df = util.df(bars)
    df.index = pd.DatetimeIndex(pd.to_datetime(df["date"]).dt.tz_localize(None)); df.index.name = "Date"
    df = df[["open", "high", "low", "close", "volume"]].rename(columns=str.title)
    df = df[df["Close"] > 0]
    df = df[~df.index.duplicated(keep="last")]                       # IBKR FX history repeats a few holiday dates (2005-12-27 ...)
    if sym in YIELD10: df[["Open", "High", "Low", "Close"]] = df[["Open", "High", "Low", "Close"]] / 10.0
    return df[df.index <= pd.Timestamp(_last_done(sym))]


def _last_done(sym):
    """the last FINISHED session: today only after the close (stocks / indexes 16:15 ET, FX 17:05 ET - the IBKR FX day ends 17:00),
    so a daytime run never stores a forming bar as a day (2026-10-28: a 09:30 fill stored ^VIX's opening print as Oct 28)"""
    n = datetime.now(); cut = (17, 5) if sym in FX else (16, 15)
    d = n.date() if (n.hour, n.minute) >= cut else n.date() - timedelta(days=1)
    while d.weekday() >= 5: d -= timedelta(days=1)
    return d


def build(only=None):
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=3): pass
    except OSError:
        print(f"ibkr_bars: TWS port {PORT} closed - store kept as is"); return
    import ib_fetch                                                    # sets up the event loop
    from ib_async import IB
    ib = IB(); ib.RaiseRequestErrors = False
    ib.connect("127.0.0.1", PORT, clientId=CID, timeout=20, readonly=True); ib.RequestTimeout = 60
    idx = jl(STORE / "_index.json", {}) or {}
    syms = only or universe(); ok = upd = 0; miss = []; t0 = time.time()
    try:
        for i, s in enumerate(syms, 1):
            f = STORE / f"{s}.pkl"
            try:
                old = pd.read_pickle(f) if f.exists() else None
                # incremental when the stored series is recent; a full rebuild weekly (adjustments for new dividends / splits rewrite history)
                full = old is None or (datetime.now() - datetime.fromisoformat(idx.get(s, {}).get("full_built", "2000-01-01"))).days >= 7
                d = fetch(ib, s, FULL if full else "1 M")
                if d is None or not len(d):
                    miss.append(s); continue
                if not full:
                    d = pd.concat([old[old.index < d.index[0]], d])
                    # an adjustment since the last full build shows as a jump at the splice: rebuild fully then
                    j = old.index.intersection(d.index[-15:])
                    if len(j) and abs(float(old.loc[j[0], "Close"]) / float(d.loc[j[0], "Close"]) - 1) > 0.002:
                        d = fetch(ib, s, FULL); full = True
                d.to_pickle(f)
                e = idx.setdefault(s, {}); e.update(first=str(d.index[0].date()), last=str(d.index[-1].date()), n=len(d),
                                                   built=datetime.now().strftime("%Y-%m-%d %H:%M"))
                if full: e["full_built"] = datetime.now().isoformat(timespec="minutes")
                ok += 1; upd += 0 if full else 1
            except Exception as ex:
                miss.append(f"{s} ({str(ex)[:40]})")
            if i % 50 == 0:
                print(f"  {i}/{len(syms)} - {ok} ok, {len(miss)} missed, {time.time() - t0:.0f}s")
                (STORE / "_index.json").write_text(json.dumps(idx, indent=0), encoding="utf-8")
    finally:
        ib.disconnect()
        (STORE / "_index.json").write_text(json.dumps(idx, indent=0), encoding="utf-8")
    print(f"ibkr_bars: {ok}/{len(syms)} stored ({upd} incremental) in {time.time() - t0:.0f}s" + (f" | missed {len(miss)}: {', '.join(miss[:15])}" if miss else ""))


def check(n=None):
    """IBKR store vs Yahoo on the same dates: daily-return correlation, share of days > 0.5% apart, level ratio at the end."""
    import yfinance as yf
    idx = jl(STORE / "_index.json", {}) or {}; syms = sorted(idx)[:n] if n else sorted(idx); res = {}
    for k in range(0, len(syms), 60):
        grp = syms[k:k + 60]
        y = yf.download(grp, period="2y", auto_adjust=True, progress=False)["Close"]
        for s in grp:
            try:
                a = pd.read_pickle(STORE / f"{s}.pkl")["Close"]; b = y[s].dropna() if s in y else None
                if b is None or not len(b): res[s] = {"note": "no Yahoo"}; continue
                if s in FX: b = b.shift(-1).dropna()                # Yahoo stamps the NY close one day LATER (midnight-London snapshot)
                j = a.index.intersection(b.index)
                ra, rb = a[j].pct_change().dropna(), b[j].pct_change().dropna()
                res[s] = {"n": len(j), "corr": round(float(ra.corr(rb)), 4), "days_off_0.5pct": round(float(((ra - rb).abs() > 0.005).mean() * 100), 2),
                          "days_off_1pct": round(float(((ra - rb).abs() > 0.01).mean() * 100), 2),
                          "last_ratio": round(float(a[j].iloc[-1] / b[j].iloc[-1]), 4)}
                if s in FX: res[s]["aligned"] = "Yahoo shifted one day (IBKR NY-close dating)"
            except Exception as ex: res[s] = {"note": str(ex)[:60]}
    # LEVEL too (2026-10-28): IBKR's CBOE yield indexes are yield x10 - returns matched perfectly while every level was 10x Yahoo's
    # FX: the two snapshots are ~2h apart even after the one-day alignment (day one: corr 0.83-0.96, <= 2.5% of days > 1% apart, levels
    # within 1.2%) - its own bar: corr >= 0.80, <= 3% of days > 1% apart, level within 2%
    def _bad(s, r):
        if s in FX: return r["corr"] < 0.80 or r["days_off_1pct"] > 3 or abs(r["last_ratio"] - 1) > 0.02
        return r["corr"] < 0.98 or r["days_off_0.5pct"] > 2 or abs(r["last_ratio"] - 1) > 0.01
    bad = {s: r for s, r in res.items() if r.get("corr") is not None and r["corr"] == r["corr"] and _bad(s, r)}
    (STORE / "_check.json").write_text(json.dumps({"asof": datetime.now().isoformat(timespec="minutes"), "n": len(res), "flagged": bad, "all": res}, indent=0), encoding="utf-8")
    print(f"ibkr_bars --check: {len(res)} symbols, {len(bad)} flagged (corr < 0.98 or > 2% of days > 0.5% apart): {', '.join(list(bad)[:20])}")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if "--check" in sys.argv: check()
    elif "--fx" in sys.argv: build(sorted(FX))                         # after 17:05 ET - the IBKR FX day closes at 17:00 (ibkr_bars.ps1)
    else: build([x.upper() if not x.startswith("^") else x for x in a] or None)
