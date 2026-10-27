"""
Synthetic symbols engine
=========================
Custom baskets that behave like a real ETF everywhere on the platform: they
compute a full-history OHLCV series from their constituents, cache it, and can
be dropped into any tool that takes a ticker.

SMHEW = the daily-rebalanced EQUAL-WEIGHT index of SMH's 25 semiconductor
holdings — validated to match the source workbook's "EW SMH" to 1e-13. Each day
the basket earns the mean return of the constituents that traded that day (names
join as they list), so history runs back as far as the older members allow.

    from synthetic_symbols import is_synth, build_ohlc, close_series, SYNTHETIC

Add a basket by appending to SYNTHETIC. Nothing else here is basket-specific.
"""
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from pathlib import Path

CACHE = Path(__file__).parent / "cache"; CACHE.mkdir(exist_ok=True)

SYNTHETIC = {
    "SMHEW": {
        "name":   "SMH Equal-Weight",
        "bench":  "SMH",
        "accent": "#B5179E",
        "desc":   "Daily-rebalanced equal-weight index of SMH's 25 semiconductor holdings — "
                  "every name counts the same, so it reads the AVERAGE semi rather than the mega-cap tape.",
        "members": ["NVDA","TSM","AVGO","AMD","MU","ASML","LRCX","MRVL","AMAT","ADI","TXN","KLAC",
                    "QCOM","INTC","CDNS","SNPS","MPWR","TER","NXPI","STM","ARM","ALAB","MCHP","ON","SWKS"],
    },
    "AIRISK": {
        "name":   "AI Infra At-Risk",
        "bench":  "SMH",
        "accent": "#B22222",
        "desc":   "Equal-weight basket of the AI-infrastructure 'right tail' — electrical, power, "
                  "cooling, optical and data-center picks-and-shovels that de-grossed hard on the "
                  "AI-capex repricing (GS desk, Sep 15). Most exposed to HOW FAST capacity can "
                  "actually get built (permitting/power), not to AI demand itself.",
        "members": ["ETN","PWR","HUBB","NVT","POWL","GEV","CEG","VST","TLN","NRG","VRT","MOD",
                    "CIEN","COHR","LITE","CRDO","ALAB","APH","SMCI","DELL","ANET"],
    },
    "AIWIN": {
        "name":   "AI Winners",
        "bench":  "QQQ",
        "accent": "#1B7A43",
        "desc":   "Equal-weight basket of the AI 'winners' — hyperscalers rewarded for spending "
                  "LESS (Meta, Alphabet) plus the software names that went vertical as the capex "
                  "trade unwound (GS desk, Sep 15). The other side of the de-grossing.",
        "members": ["META","GOOGL","MSFT","AMZN","CRM","NOW","PLTR","SNOW","DDOG","MDB","ORCL","PANW","CRWD"],
    },
}

def is_synth(sym):  return sym in SYNTHETIC
def members(sym):   return list(SYNTHETIC[sym]["members"])
def meta(sym):      return SYNTHETIC[sym]

def _fetch_members(mem, key, intraday, start):
    """Constituent OHLCV with the same cache pattern as the scanners: full history
    to cache, then only a fresh tail on intraday refreshes."""
    cfile = CACHE / f"synthmem_{key}.pkl"
    base = None
    if intraday and cfile.exists():
        try: base = pd.read_pickle(cfile)
        except Exception: base = None
    if base is None:
        base = yf.download(mem, start=start, progress=False, auto_adjust=True)
        try: base.to_pickle(cfile)
        except Exception: pass
    tail = yf.download(mem, period=("5d" if intraday else "3mo"), progress=False, auto_adjust=True)
    if isinstance(tail, pd.DataFrame) and len(tail):
        base = tail.combine_first(base)
    return base

def build_ohlc(sym, intraday=False, start="2010-01-01"):
    """Full-history OHLCV for a synthetic basket. Close = daily-rebalanced EW index
    (mean of constituents' daily returns, compounded). Open/High/Low are the same
    EW rebalance applied to each name's O/H/L vs its own prior close, so the whole
    bar is internally consistent. Volume carries the live constituent COUNT (names
    trading that day) — handy for honesty about early-history breadth."""
    cfg = SYNTHETIC[sym]; mem = cfg["members"]
    raw = _fetch_members(mem, sym, intraday, start)
    def fld(f):
        x = raw[f] if f in raw.columns.get_level_values(0) else raw
        return x[[c for c in mem if c in x.columns]] if isinstance(x, pd.DataFrame) else x.to_frame()
    O, H, L, C = fld("Open"), fld("High"), fld("Low"), fld("Close")
    prevC = C.shift(1)
    # per-day EW rebalance factors, averaged over the names that traded that day
    mc = (C / prevC).mean(axis=1, skipna=True)          # close/close  -> the EW daily return
    mo = (O / prevC).mean(axis=1, skipna=True)
    mh = (H / prevC).mean(axis=1, skipna=True)
    ml = (L / prevC).mean(axis=1, skipna=True)
    ncount = C.notna().sum(axis=1)
    dates = C.index
    close = pd.Series(index=dates, dtype=float)
    lvl = 100.0
    started = False
    for t in range(len(dates)):
        f = mc.iloc[t]
        if not started:
            if ncount.iloc[t] >= 2: started = True; close.iloc[t] = lvl   # base once >=2 names trade
            continue
        if np.isfinite(f): lvl *= f
        close.iloc[t] = lvl
    prevlvl = close.shift(1)
    out = pd.DataFrame({
        "Open":  prevlvl * mo,
        "High":  prevlvl * mh,
        "Low":   prevlvl * ml,
        "Close": close,
        "Volume": ncount.astype(float),
    }).dropna(subset=["Close"])
    # first bar has no prior level -> flatten its OHL to the close so the bar is valid
    if len(out):
        f0 = out.index[0]
        for k in ("Open", "High", "Low"):
            if not np.isfinite(out.at[f0, k]): out.at[f0, k] = out.at[f0, "Close"]
    return out

def close_series(sym, intraday=False, start="2010-01-01"):
    return build_ohlc(sym, intraday, start)["Close"]

def member_closes(sym, intraday=False, start="2010-01-01"):
    """Adjusted-close DataFrame of a basket's constituents (for scorecards/relative strength)."""
    raw = _fetch_members(members(sym), sym, intraday, start)
    C = raw["Close"] if ("Close" in raw.columns.get_level_values(0)) else raw
    return C[[c for c in members(sym) if c in C.columns]]
