"""
MA Stretch Monitor — distance from the 21 / 65 / 130 / 200-day moving averages
=============================================================================
For each instrument: % distance of price from each SMA, plus a Z-score of that
distance vs its own 3-year history (so "stretched for THIS name" is normalized),
and a composite stretch = mean of the four Z-scores.

Universe:
  • Indexes (7): SPX, NDX, RTY(Russell 2000), DJIA, MID(S&P 400), Russell 3000, OEX(S&P 100)
  • Top ~100 US stocks by market cap (curated snapshot, ordered by mkt cap)
  • Top ~50 ETFs by AUM (product ETFs, leveraged/inverse excluded)

Use: extreme |Z| = mean-reversion candidate; % above each MA = trend health/breadth.
Outputs: web/ma_stretch.html
"""
import math, sys, json
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import plotly.graph_objects as go
import plotly.io as pio

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_nav_html, _to_aq_theme,
                              _aq_chrome_header, _aq_chrome_footer,
                              _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)
ACCENT = "#2D6A9F"   # steel blue
MAS = [21, 65, 130, 200]
EMBED_MAS = [21, 65, 200]   # heavy embedded interactive data drops the 130d to cut page weight
ZLOOK = 756          # ~3y lookback for the Z-score of the distance

INDEXES = [("SPX","^GSPC","S&P 500"), ("NDX","^NDX","Nasdaq 100"),
           ("RTY","^RUT","Russell 2000"), ("DJIA","^DJI","Dow Jones"),
           ("MID","^MID","S&P MidCap 400"), ("RUA","^RUA","Russell 3000"),
           ("OEX","^OEX","S&P 100")]

STOCKS = ["NVDA","MSFT","AAPL","GOOGL","AMZN","META","AVGO","TSLA","BRK-B","LLY",
"JPM","WMT","V","ORCL","MA","NFLX","XOM","COST","JNJ","HD","PG","ABBV","BAC","KO",
"UNH","PLTR","CRM","CVX","TMUS","WFC","CSCO","PM","IBM","ABT","GE","MRK","LIN","AMD",
"NOW","MS","AXP","ISRG","GS","INTU","ACN","DIS","TXN","RTX","QCOM","BKNG","ADBE","CAT",
"T","VZ","PFE","AMGN","SPGI","BSX","UBER","BLK","C","NEE","HON","SYK","TJX","LOW","DHR",
"PGR","GILD","BA","UNP","ETN","ADP","MMC","COP","MU","ADI","LRCX","KLAC","PANW","CRWD",
"ANET","MDT","VRTX","REGN","CB","SCHW","FI","SO","DE","MO","BMY","PLD","DUK","APH","CME",
"ICE","ELV","MCD","KKR"]

ETFS = ["SPY","IVV","VOO","VTI","QQQ","VUG","VEA","IEFA","VTV","BND","AGG","VGT","IWF",
"IJH","VXUS","IEMG","IJR","GLD","VIG","VO","IWM","VWO","XLK","BNDX","SCHD","VB","IWD",
"RSP","VYM","ITOT","IVW","VEU","TLT","VT","MUB","LQD","IWB","QUAL","DIA","XLF","VCSH",
"IXUS","MBB","JEPI","DGRO","USMV","VV","EFA","GOVT","SCHF",
"MTUM","VLUE","SIZE","EEM","EWJ","FXI","INDA","SLV","DBC","USO","UNG","DBA","HYG","EMB","IEF"]

# ── product-type tags for the MA-Stretch category dropdown ────────────────────
_ETF_GROUPS = {
 "Broad Market":  ["SPY","IVV","VOO","VTI","QQQ","ITOT","VV","IWB","DIA"],
 "Factor / Style":["VUG","VTV","IWF","IWD","IJH","IJR","VO","VB","IWM","RSP","IVW","VYM","VIG","SCHD","DGRO","QUAL","USMV","MTUM","VLUE","SIZE","JEPI"],
 "International":  ["VEA","IEFA","VXUS","IEMG","VWO","VEU","VT","IXUS","EFA","SCHF","EEM","EWJ","FXI","INDA"],
 "Sector":        ["VGT","XLK","XLF"],
 "Commodity":     ["GLD","SLV","DBC","USO","UNG","DBA"],
 "Fixed Income":  ["BND","AGG","BNDX","TLT","MUB","LQD","VCSH","MBB","GOVT","HYG","EMB","IEF"],
}
ETF_CAT = {t: g for g, ts in _ETF_GROUPS.items() for t in ts}   # ticker → sub-category (default Broad Market)

# ── ratio spreads brought into the Stretch universe (synthetic A/B series) ─────
RATIOS = [("IWF","IWD"),("XLY","XLP"),("SPHB","SPLV"),("IWM","SPY"),("HYG","LQD"),
          ("COPX","GLD"),("SMH","SPY"),("SPY","RSP"),("QQQ","QQQE"),("SPYV","SPMO"),
          ("MTUM","RSP"),("SPMO","SPY"),("SPYV","SPY"),("IJR","IWM"),("SMH","QQQE"),("DRAM","QQQE")]
RATIO_NAMES = {"IWF/IWD":"Growth vs Value","XLY/XLP":"Cyclicals vs Defensives","SPHB/SPLV":"High-beta vs Low-vol",
               "IWM/SPY":"Small vs Large","HYG/LQD":"Credit HY vs IG","COPX/GLD":"Copper vs Gold",
               "SMH/SPY":"Semis leadership","SPY/RSP":"Cap-wt vs Equal-wt","QQQ/QQQE":"Nasdaq cap vs eq-wt",
               "SPYV/SPMO":"Value vs Momentum","MTUM/RSP":"Momentum vs Equal-wt","SPMO/SPY":"Momentum vs SPY",
               "SPYV/SPY":"Value vs SPY","IJR/IWM":"SmallCap 600 vs R2000","SMH/QQQE":"Semis vs Nasdaq EW",
               "DRAM/QQQE":"DRAM vs Nasdaq EW"}

def fetch(symbols):
    # Deep history (2008+) powers the forward-return engine; the snapshot uses
    # only the recent tail and the embedded weekly history is capped below.
    raw = yf.download(symbols, start="2008-01-01", progress=False, auto_adjust=True)["Close"]
    if isinstance(raw, pd.Series):
        raw = raw.to_frame()
    return raw

def metrics(close):
    """Return dict per-MA: distance%, zscore; + composite, % position info."""
    close = close.dropna()
    if len(close) < 25:
        return None
    out = {"last": float(close.iloc[-1]), "n": len(close)}
    zs = []
    for m in MAS:
        if len(close) < m + 2:
            out[f"d{m}"] = None; out[f"z{m}"] = None; continue
        sma = close.rolling(m).mean()
        dist = (close / sma - 1.0)              # distance series
        cur = float(dist.iloc[-1])
        out[f"d{m}"] = cur
        win = dist.dropna().tail(ZLOOK)
        if len(win) >= 252 and win.std() > 0:
            out[f"z{m}"] = float((cur - win.mean()) / win.std())
            zs.append(out[f"z{m}"])
        else:
            out[f"z{m}"] = None
    out["zc"] = float(np.mean(zs)) if zs else None     # composite Z
    return out

print("Fetching indexes...")
idx_px = fetch([s for _,s,_ in INDEXES])
idx_rows = []
for code, sym, name in INDEXES:
    if sym in idx_px.columns:
        mm = metrics(idx_px[sym])
        if mm: idx_rows.append((code, name, mm))

print("Fetching top stocks...")
stk_px = fetch(STOCKS)
stk_rows = []
for t in STOCKS:
    if t in stk_px.columns:
        mm = metrics(stk_px[t])
        if mm: stk_rows.append((t, mm))

print("Fetching top ETFs...")
etf_px = fetch(ETFS)
etf_rows = []
for t in ETFS:
    if t in etf_px.columns:
        mm = metrics(etf_px[t])
        if mm: etf_rows.append((t, mm))

print("Fetching ratio-spread legs...")
_ratio_legs = sorted({x for pr in RATIOS for x in pr})
rat_leg_px = fetch(_ratio_legs)
rat_px = pd.DataFrame(index=rat_leg_px.index)
for _a, _b in RATIOS:
    if _a in rat_leg_px.columns and _b in rat_leg_px.columns:
        rat_px[f"{_a}/{_b}"] = (rat_leg_px[_a] / rat_leg_px[_b])
rat_rows = []
for _a, _b in RATIOS:
    _t = f"{_a}/{_b}"
    if _t in rat_px.columns:
        mm = metrics(rat_px[_t].dropna())
        if mm: rat_rows.append((_t, mm))
print(f"  ratio spreads: {len(rat_rows)} computed")

asof = max(idx_px.index[-1], stk_px.index[-1], etf_px.index[-1])
print(f"As of {asof.date()}  |  idx={len(idx_rows)} stk={len(stk_rows)} etf={len(etf_rows)}")

# ── weekly stretch history for the interactive time-series tab ───────────────
# Shared weekly (Fri) axis from the longest series (S&P 500).
_base = idx_px["^GSPC"].dropna()
SHARED_W = (_base / _base.rolling(21).mean() - 1).resample("W-FRI").last().index[-286:]  # cap ~5.5y
WEEKS = [d.strftime("%Y-%m-%d") for d in SHARED_W]

def wk_hist(close):
    close = close.dropna()
    out = {}
    for m in EMBED_MAS:
        if len(close) < m + 2:
            out[f"d{m}"] = [None]*len(SHARED_W); continue
        dist = (close / close.rolling(m).mean() - 1) * 100
        w = dist.resample("W-FRI").last().reindex(SHARED_W)
        out[f"d{m}"] = [None if pd.isna(v) else round(float(v), 1) for v in w.values]
    return out

HIST, HGROUPS = {}, {"Indexes": [], "Top Stocks": [], "Top ETFs": []}
for code, sym, name in INDEXES:
    if sym in idx_px.columns:
        HIST[code] = wk_hist(idx_px[sym]); HGROUPS["Indexes"].append(code)
for t in STOCKS:
    if t in stk_px.columns and t in {r[0] for r in stk_rows}:
        HIST[t] = wk_hist(stk_px[t]); HGROUPS["Top Stocks"].append(t)
for t in ETFS:
    if t in etf_px.columns and t in {r[0] for r in etf_rows}:
        HIST[t] = wk_hist(etf_px[t]); HGROUPS["Top ETFs"].append(t)
HGROUPS["Ratio Spreads"] = []
_rat_ok = {r[0] for r in rat_rows}
for _a, _b in RATIOS:
    _t = f"{_a}/{_b}"
    if _t in rat_px.columns and _t in _rat_ok:
        HIST[_t] = wk_hist(rat_px[_t]); HGROUPS["Ratio Spreads"].append(_t)
print(f"History: {len(HIST)} assets x {len(WEEKS)} weeks")

# ── forward-return engine: outcomes conditioned on the CURRENT MA setup ───────
# Setup signature = (price above/below each of the 4 MAs)  +  (21d MA sloping up
# or down over the last 10 sessions, i.e. the short-term trend).  We find every
# prior day in the SAME signature and measure forward 5/10/21-day returns.
FWD_K = [5, 10, 21]
SLOPE_LB = 10

def forward_setup(close):
    close = close.dropna()
    if len(close) < 260:
        return None
    cv = close.values; N = len(cv)
    sma = {m: close.rolling(m).mean() for m in MAS}
    pos = {m: (close > sma[m]).values for m in MAS}
    slope21 = (sma[21] > sma[21].shift(SLOPE_LB)).values     # short-term trend up?
    valid = sma[200].notna().values & pd.notna(sma[21].shift(SLOPE_LB)).values
    cur = N - 1
    cur_pos = {m: bool(pos[m][cur]) for m in MAS}
    cur_slope = bool(slope21[cur])
    match = valid.copy()
    for m in MAS:
        match &= (pos[m] == cur_pos[m])
    match &= (slope21 == cur_slope)
    idxs = np.where(match)[0]
    idxs = idxs[idxs < N - 22]                               # leave room + drop current cluster
    res = {"pos": {str(m): cur_pos[m] for m in MAS}, "slope": cur_slope, "n": int(len(idxs))}
    for k in FWD_K:
        fr = np.array([cv[i+k]/cv[i]-1 for i in idxs if i+k < N])
        base = cv[k:]/cv[:-k]-1
        res[f"f{k}"] = dict(
            n=int(len(fr)),
            med=float(np.median(fr)) if len(fr) else None,
            mean=float(np.mean(fr)) if len(fr) else None,
            win=float((fr>0).mean()) if len(fr) else None,
            p25=float(np.percentile(fr,25)) if len(fr) else None,
            p75=float(np.percentile(fr,75)) if len(fr) else None,
            base_med=float(np.median(base)), base_win=float((base>0).mean()))
    return res

FWD = {}
for code, sym, name in INDEXES:
    if code in HIST and sym in idx_px.columns:
        r = forward_setup(idx_px[sym]);  r and FWD.__setitem__(code, r)
for t in STOCKS:
    if t in HIST and t in stk_px.columns:
        r = forward_setup(stk_px[t]);  r and FWD.__setitem__(t, r)
for t in ETFS:
    if t in HIST and t in etf_px.columns:
        r = forward_setup(etf_px[t]);  r and FWD.__setitem__(t, r)
print(f"Forward setups: {len(FWD)} assets")

# ── snapback lab: forward returns when distance from a MA hits a HISTORICAL
# extreme (percentile of the asset's own history) — the mean-reversion engine ─
BUCKETS = [("lo1",1,"lo"), ("lo5",5,"lo"), ("lo10",10,"lo"),
           ("hi90",90,"hi"), ("hi95",95,"hi"), ("hi99",99,"hi")]

def snapback(close):
    close = close.dropna(); cv = close.values; N = len(cv)
    if N < 320:
        return None
    out = {}
    for m in EMBED_MAS:
        dist = (close / close.rolling(m).mean() - 1).values   # NaN in first m-1
        start = m - 1
        dv = dist[start:]; positions = np.arange(start, N)
        if len(dv) < 260:
            continue
        cur = float(dv[-1]); cur_pct = float((dv <= cur).mean() * 100)
        mrec = {"cur_dist": round(cur*100, 2), "cur_pct": round(cur_pct, 1), "buckets": {}}
        for name, p, side in BUCKETS:
            thr = np.percentile(dv, p)
            mask = (dv <= thr) if side == "lo" else (dv >= thr)
            sel = positions[mask]; sel = sel[sel < N - 22]
            b = {}
            for k in FWD_K:
                fr = np.array([cv[i+k]/cv[i]-1 for i in sel if i+k < N])
                b[f"f{k}"] = dict(
                    n=int(len(fr)),
                    med=round(float(np.median(fr))*100, 2) if len(fr) else None,
                    win=round(float((fr>0).mean())*100, 1) if len(fr) else None,
                    p25=round(float(np.percentile(fr,25))*100, 2) if len(fr) else None,
                    p75=round(float(np.percentile(fr,75))*100, 2) if len(fr) else None)
            mrec["buckets"][name] = b
        base = {}
        for k in FWD_K:
            br = cv[k:]/cv[:-k]-1
            base[f"f{k}"] = dict(med=round(float(np.median(br))*100,2), win=round(float((br>0).mean())*100,1))
        mrec["base"] = base
        out[str(m)] = mrec
    return out

SNAP = {}
for code, sym, name in INDEXES:
    if code in FWD and sym in idx_px.columns:
        r = snapback(idx_px[sym]);  r and SNAP.__setitem__(code, r)
for t in STOCKS:
    if t in FWD and t in stk_px.columns:
        r = snapback(stk_px[t]);  r and SNAP.__setitem__(t, r)
for t in ETFS:
    if t in FWD and t in etf_px.columns:
        r = snapback(etf_px[t]);  r and SNAP.__setitem__(t, r)
for _a, _b in RATIOS:
    _t = f"{_a}/{_b}"
    if _t in rat_px.columns and _t in _rat_ok:
        r = snapback(rat_px[_t]);  r and SNAP.__setitem__(_t, r)
print(f"Snapback grids: {len(SNAP)} assets")

# ── export the whole stretch dataset for the Advisor Stretch History (client port) ──
_NAMES = {code: name for code, sym, name in INDEXES}
_NAMES.update(RATIO_NAMES)
def _cat_of(grp, t):
    if grp == "Indexes":       return "Index"
    if grp == "Top Stocks":    return "Stock"
    if grp == "Ratio Spreads": return "Ratio"
    return ETF_CAT.get(t, "Broad Market")   # Top ETFs → finer sub-category
_board = []
for _grp, _codes in HGROUPS.items():
    for _c in _codes:
        _h = HIST.get(_c, {}); _zs = []; _cur = {}
        for _m in ("21", "65", "130", "200"):
            _s = [v for v in _h.get(f"d{_m}", []) if v is not None]
            if len(_s) < 30:
                continue
            _a = np.array(_s, dtype=float); _sd = _a.std()
            _cur[_m] = round(float(_a[-1]), 1)
            _zs.append(float((_a[-1] - _a.mean()) / _sd) if _sd else 0.0)
        if not _zs:
            continue
        _board.append({"t": _c, "grp": _grp, "name": _NAMES.get(_c, _c), "cat": _cat_of(_grp, _c),
                       "z": round(float(np.mean(_zs)), 2), "cur": _cur})
_board.sort(key=lambda r: r["z"])                                    # most washed-out first, most extended last
(WEB / "data" / "stretch_history.json").write_text(
    json.dumps({"weeks": WEEKS, "hist": HIST, "groups": HGROUPS, "fwd": FWD, "snap": SNAP, "board": _board,
                "asof": (WEEKS[-1] if WEEKS else "")}, separators=(",", ":")), encoding="utf-8")
print(f"Saved stretch_history.json · {len(_board)} names, {len(WEEKS)} weeks, snapback for {len(SNAP)}")

# ── Stretch Screen: rank the CURRENT 95th/5th-percentile candidates by their
#    forward returns FROM this MA location — restricted to the 2023→current regime.
#    Location (how stretched now) is the filter; forward-return edge is the rank.
SCREEN_START = pd.Timestamp("2023-01-01")
SCREEN_MAS = [21, 200]
SCR_K = [5, 10, 21]

def _screen_asset(close, code, cls, ma):
    close = close.dropna()
    if len(close) < ma + 300:
        return None
    dist = (close / close.rolling(ma).mean() - 1.0).dropna()
    w = dist[dist.index >= SCREEN_START]
    if len(w) < 150:                                       # need a real 2023→now sample
        return None
    wv = w.values
    cur = float(wv[-1]); cur_pct = float((wv <= cur).mean() * 100)
    if cur_pct >= 95:   side = "hi"                        # stretched HIGH above the MA
    elif cur_pct <= 5:  side = "lo"                        # stretched LOW below the MA
    else:               return None
    cv = close.values; N = len(cv)
    widx = np.array([close.index.get_loc(t) for t in w.index])
    thr = np.percentile(wv, 95 if side == "hi" else 5)
    mask = (wv >= thr) if side == "hi" else (wv <= thr)
    sel = widx[mask]; sel = sel[sel < N - 22]              # same-side extreme days since 2023
    rec = dict(code=code, cls=cls, ma=ma, cur_dist=round(cur * 100, 2),
               cur_pct=round(cur_pct, 1), side=side, px=round(float(cv[-1]), 2))
    for k in SCR_K:
        fr = np.array([cv[i + k] / cv[i] - 1 for i in sel if i + k < N])
        rec[f"f{k}"] = dict(n=int(len(fr)),
                            med=round(float(np.median(fr)) * 100, 2) if len(fr) else None,
                            win=round(float((fr > 0).mean()) * 100, 1) if len(fr) else None)
    m21, w21, n21 = rec["f21"]["med"], rec["f21"]["win"], rec["f21"]["n"]
    if m21 is None or n21 < 5:
        return None
    samp = min(n21, 40) / 40.0; conv = abs((w21 or 50) - 50) / 50.0
    rec["escore"] = round(abs(m21) * samp * (0.5 + 0.5 * conv), 2)   # forward-edge × sample × conviction
    rec["m21"], rec["w21"], rec["n21"] = m21, w21, n21
    if side == "hi":
        rec["play"], rec["revert"] = ("Fade ▼" if m21 < 0 else "Ride ▲"), (m21 < 0)
    else:
        rec["play"], rec["revert"] = ("Bounce ▲" if m21 > 0 else "Break ▼"), (m21 > 0)
    return rec

def build_screen(ma):
    rows = []
    for code, sym, name in INDEXES:
        if sym in idx_px.columns:
            r = _screen_asset(idx_px[sym], code, "Index", ma); r and rows.append(r)
    for t in STOCKS:
        if t in stk_px.columns:
            r = _screen_asset(stk_px[t], t, "Stock", ma); r and rows.append(r)
    for t in ETFS:
        if t in etf_px.columns:
            r = _screen_asset(etf_px[t], t, "ETF", ma); r and rows.append(r)
    rows.sort(key=lambda r: -r["escore"])
    return rows

SCREEN = {ma: build_screen(ma) for ma in SCREEN_MAS}
for ma in SCREEN_MAS:
    print(f"Stretch Screen {ma}d: {len(SCREEN[ma])} candidates at 95th/5th pctile (since 2023)")

# export for the Live Protocol's beta execution template (reads the current top pick)
import json as _json
_all = [r for ma in SCREEN_MAS for r in SCREEN[ma]]
_top = max(_all, key=lambda r: r["escore"]) if _all else None
(WEB / "data").mkdir(exist_ok=True)
(WEB / "data" / "stretch_screen.json").write_text(_json.dumps(
    {"asof": _fmt_stamp(),
     "top": _top, "by_ma": {str(ma): SCREEN[ma][:10] for ma in SCREEN_MAS}}, separators=(",", ":")),
    encoding="utf-8")
print(f"Saved: stretch_screen.json (top {_top['code'] if _top else '—'})")

FSP_DAYS = 30      # forward horizon in sessions (still used by the 21d-Cross tab)

# ── Alignment Cross: the 21d re-aligns with an already-unanimous longer trend ─
# Bullish reclaim: price BELOW its 21d but ABOVE all of 65/130/200 (pullback in
#   an intact uptrend), then crosses back above the 21d → all four align up.
# Bearish loss:    price ABOVE its 21d but BELOW all of 65/130/200 (bounce in an
#   intact downtrend), then crosses below the 21d → all four align down.
# We measure the forward 1-30 session paths after each cross (spaghetti) + stats,
# and flag the live state (primed = odd-man-out now; crossed = fired recently).
XC_DAYS, XC_STRAND, XC_GAP, XC_RECENT = 30, 12, 10, 6

def ma_cross(close):
    close = close.dropna(); cv = close.values; N = len(cv)
    if N < 320:
        return None
    dd = {m: (close / close.rolling(m).mean() - 1).values for m in MAS}
    d21, d65, d130, d200 = dd[21], dd[65], dd[130], dd[200]
    up_align = (d65 > 0) & (d130 > 0) & (d200 > 0)     # longer trend intact-up
    dn_align = (d65 < 0) & (d130 < 0) & (d200 < 0)     # longer trend intact-down
    valid = ~np.isnan(d200) & ~np.isnan(d21)
    raw = {"up": [], "dn": []}
    for i in range(1, N):
        if not valid[i]:
            continue
        if d21[i-1] < 0 and d21[i] >= 0 and up_align[i]:
            raw["up"].append(i)
        if d21[i-1] > 0 and d21[i] <= 0 and dn_align[i]:
            raw["dn"].append(i)
    def dedup(idxs):
        out, last = [], -10**9
        for i in idxs:
            if i - last >= XC_GAP:
                out.append(i); last = i
        return out
    ev = {s: dedup(raw[s]) for s in raw}

    out = {}
    for side in ("up", "dn"):
        done = [i for i in ev[side] if i < N - 1 - XC_DAYS]
        rec = {"n_total": len(ev[side]), "n": len(done)}
        if done:
            paths = np.array([[cv[i+k]/cv[i]-1 for k in range(XC_DAYS+1)] for i in done]) * 100
            rec["med"] = np.round(np.median(paths, axis=0), 1).tolist()
            rec["p25"] = np.round(np.percentile(paths, 25, axis=0), 1).tolist()
            rec["p75"] = np.round(np.percentile(paths, 75, axis=0), 1).tolist()
            take = paths if len(done) <= XC_STRAND else paths[np.linspace(0, len(done)-1, XC_STRAND).astype(int)]
            rec["strands"] = [np.round(p, 1).tolist() for p in take]
            st = {}
            for k in (5, 10, 21):
                fr = np.array([cv[i+k]/cv[i]-1 for i in done if i+k < N])
                st[f"f{k}"] = dict(n=int(len(fr)),
                    med=round(float(np.median(fr))*100, 2) if len(fr) else None,
                    win=round(float((fr > 0).mean())*100, 1) if len(fr) else None,
                    p25=round(float(np.percentile(fr, 25))*100, 2) if len(fr) else None,
                    p75=round(float(np.percentile(fr, 75))*100, 2) if len(fr) else None)
            rec["stats"] = st
        else:
            rec.update(med=[], p25=[], p75=[], strands=[], stats={})
        out[side] = rec
    base = {}
    for k in (5, 10, 21):
        br = cv[k:]/cv[:-k]-1
        base[f"f{k}"] = dict(med=round(float(np.median(br))*100, 2), win=round(float((br > 0).mean())*100, 1))
    out["base"] = base

    # live state (primed / just-crossed) + the live forward path if just-crossed
    live = {"side": None, "state": None, "since": None, "path": None}
    j = N - 1
    rec_up = [i for i in ev["up"] if i >= N - XC_RECENT]
    rec_dn = [i for i in ev["dn"] if i >= N - XC_RECENT]
    ci = None; side = None
    if rec_up:
        ci, side = rec_up[-1], "up"
    elif rec_dn:
        ci, side = rec_dn[-1], "dn"
    if ci is not None:
        path = [round((cv[ci+k]/cv[ci]-1)*100, 1) for k in range(0, min(XC_DAYS, N-1-ci)+1)]
        live = {"side": side, "state": "crossed", "since": int(N-1-ci), "path": path}
    elif valid[j] and d21[j] < 0 and up_align[j]:
        live = {"side": "up", "state": "primed", "since": None, "path": None}
    elif valid[j] and d21[j] > 0 and dn_align[j]:
        live = {"side": "dn", "state": "primed", "since": None, "path": None}
    out["live"] = live
    return out

XCROSS = {}
for code, sym, name in INDEXES:
    if code in SNAP and sym in idx_px.columns:
        r = ma_cross(idx_px[sym]);  r and XCROSS.__setitem__(code, r)
for t in STOCKS:
    if t in SNAP and t in stk_px.columns:
        r = ma_cross(stk_px[t]);  r and XCROSS.__setitem__(t, r)
for t in ETFS:
    if t in SNAP and t in etf_px.columns:
        r = ma_cross(etf_px[t]);  r and XCROSS.__setitem__(t, r)
_xc_live = sum(1 for v in XCROSS.values() if v["live"]["state"])
print(f"Alignment cross: {len(XCROSS)} assets | {_xc_live} with a live/primed setup")

# ── Fresh Crosses screener: names whose price crossed its 21d MA in the last
# two sessions (yesterday = since 1, day-before = since 2). Flags whether the
# 65/130/200 were aligned on the new side (a true Alignment Cross). ────────────
def fresh_cross(close):
    close = close.dropna(); N = len(close)
    if N < 30:
        return None
    d21  = (close / close.rolling(21).mean()  - 1).values
    d65  = (close / close.rolling(65).mean()  - 1).values
    d130 = (close / close.rolling(130).mean() - 1).values
    d200 = (close / close.rolling(200).mean() - 1).values
    for since, i in ((1, N-1), (2, N-2)):
        if i < 1:
            continue
        a, b = d21[i], d21[i-1]
        if np.isnan(a) or np.isnan(b):
            continue
        up = b < 0 and a >= 0
        dn = b > 0 and a <= 0
        if up or dn:
            dr = "up" if up else "dn"
            longs = [d65[i], d130[i], d200[i]]
            if any(np.isnan(x) for x in longs):
                aligned = False
            else:
                aligned = all(x > 0 for x in longs) if dr == "up" else all(x < 0 for x in longs)
            return dict(since=since, dir=dr, aligned=bool(aligned),
                        d21=round(float(a)*100, 1),
                        d200=(round(float(d200[i])*100, 1) if not np.isnan(d200[i]) else None))
    return None

FRESH = []
def _add_fresh(code, group, close):
    fc = fresh_cross(close)
    if not fc:
        return
    med = None
    xr = XCROSS.get(code)
    if fc["aligned"] and xr and xr.get(fc["dir"], {}).get("stats", {}).get("f21"):
        med = xr[fc["dir"]]["stats"]["f21"]["med"]
    FRESH.append(dict(t=code, g=group, med21=med, **fc))
for code, sym, name in INDEXES:
    if sym in idx_px.columns: _add_fresh(code, "Index", idx_px[sym])
for t in STOCKS:
    if t in stk_px.columns: _add_fresh(t, "Stock", stk_px[t])
for t in ETFS:
    if t in etf_px.columns: _add_fresh(t, "ETF", etf_px[t])
# order: trend-aligned first, up before down, most-recent first
FRESH.sort(key=lambda r: (not r["aligned"], r["dir"] != "up", r["since"]))
print(f"Fresh 21d crosses (last 2 sessions): {len(FRESH)} "
      f"({sum(r['dir']=='up' for r in FRESH)} up / {sum(r['dir']=='dn' for r in FRESH)} down, "
      f"{sum(r['aligned'] for r in FRESH)} aligned)")

# ── daily closes for the client-side Threshold Lab (single names) ────────────
DIDX_X = idx_px["^GSPC"].dropna().index
DIDX_X = DIDX_X[DIDX_X >= pd.Timestamp("2020-03-01")]   # covers 'since 2021' studies with full 200d lookback
DATESX = [d.strftime("%Y-%m-%d") for d in DIDX_X]
def _rcx(close):
    return [None if pd.isna(v) else float(f"{v:.5g}") for v in close.reindex(DIDX_X).values]
RCX = {}
for code, sym, name in INDEXES:
    if code in HIST and sym in idx_px.columns: RCX[code] = _rcx(idx_px[sym])
for t in STOCKS:
    if t in HIST and t in stk_px.columns: RCX[t] = _rcx(stk_px[t])
for t in ETFS:
    if t in HIST and t in etf_px.columns: RCX[t] = _rcx(etf_px[t])
print(f"Threshold-lab daily closes: {len(RCX)} assets x {len(DATESX)} days")

# ── breadth: % above each MA ─────────────────────────────────────────────────
def breadth(rows):
    out = {}
    for m in MAS:
        vals = [mm[f"d{m}"] for _,*r in [(x[0],x[-1]) for x in rows] for mm in [r[0]] if mm[f"d{m}"] is not None]
        out[m] = float(np.mean([1 if v>0 else 0 for v in vals]))*100 if vals else None
    return out
stk_breadth = breadth(stk_rows)
etf_breadth = breadth(etf_rows)

# ── market-health export for the advisor pages (The Board breadth stat, Market Pulse) ──
_spx = next((mm for c, n, mm in idx_rows if c == "SPX"), None)
_ndx = next((mm for c, n, mm in idx_rows if c == "NDX"), None)
def _above200(mm): return bool(mm and mm.get("d200") is not None and mm["d200"] > 0)
_mh = {
    "asof": _fmt_stamp(),
    "participation": {str(m): (round(stk_breadth[m]) if stk_breadth[m] is not None else None) for m in MAS},
    "spx_d200": (round(_spx["d200"] * 100, 1) if _spx and _spx.get("d200") is not None else None),
    "spx_above200": _above200(_spx), "ndx_above200": _above200(_ndx),
    "n_extremes": sum(len(SCREEN.get(ma, [])) for ma in SCREEN_MAS),
    "n_ext_lo": sum(1 for ma in SCREEN_MAS for r in SCREEN[ma] if r["side"] == "lo"),
    "n_ext_hi": sum(1 for ma in SCREEN_MAS for r in SCREEN[ma] if r["side"] == "hi"),
    "universe": len(stk_rows),
}
# concentration — top-N S&P 500 weight from SSGA SPY holdings (live)
try:
    from spy_weights import fetch_spy_weights
    _w, _ = fetch_spy_weights()
    _w = _w.sort_values(ascending=False)
    _mh["conc_top1"] = round(float(_w.iloc[0]), 1)
    _mh["conc_top5"] = round(float(_w.head(5).sum()), 1)
    _mh["conc_top10"] = round(float(_w.head(10).sum()), 1)
    _mh["conc_n"] = int(len(_w))
    _mh["conc_names"] = [str(t) for t in _w.head(10).index]
    print(f"Concentration: top-10 = {_mh['conc_top10']}% of the S&P 500 (top-1 {_mh['conc_top1']}%)")
except Exception as _e:
    print("SPY weights unavailable for concentration:", str(_e)[:100])
import json as _json_mh
(WEB / "data").mkdir(exist_ok=True)
(WEB / "data" / "market_health.json").write_text(_json_mh.dumps(_mh), encoding="utf-8")
print(f"Saved market_health.json · participation-200d {_mh['participation'].get('200')}% · SPX>200d {_mh['spx_above200']} · {_mh['n_extremes']} extremes")

# ── helpers ──────────────────────────────────────────────────────────────────
def dpct(v):
    return f"{v*100:+.1f}%" if v is not None else "—"
def zf(v):
    return f"{v:+.1f}" if v is not None else "—"
def cell_bg(v):
    """diverging green(+)/red(-) by distance magnitude."""
    if v is None: return "#F4F1EA"
    a = min(abs(v)/0.15, 1.0)
    if v >= 0:
        return f"rgba(0,135,90,{0.10+0.45*a:.2f})"
    return f"rgba(192,57,43,{0.10+0.45*a:.2f})"

# ── Index heatmap ────────────────────────────────────────────────────────────
def fig_heatmap():
    ynames = [f"{c} · {n}" for c,n,_ in idx_rows][::-1]
    z = [[r[2][f"d{m}"]*100 if r[2][f"d{m}"] is not None else None for m in MAS] for r in idx_rows][::-1]
    txt = [[dpct(r[2][f"d{m}"]) for m in MAS] for r in idx_rows][::-1]
    fig = go.Figure(go.Heatmap(
        z=z, x=[f"{m}d MA" for m in MAS], y=ynames,
        text=txt, texttemplate="%{text}", textfont=dict(size=13),
        colorscale=[[0,"#C0392B"],[0.5,"#FBF7EE"],[1,"#00875A"]], zmid=0,
        zmin=-12, zmax=12, colorbar=dict(title="% from MA", ticksuffix="%")))
    fig.update_layout(title="Index Distance From Moving Averages (% above / below)",
        height=360, margin=dict(l=140,r=20,t=50,b=40),
        xaxis=dict(side="top"))
    return _to_aq_theme(fig)

# ── breadth bar ──────────────────────────────────────────────────────────────
def fig_breadth():
    fig = go.Figure()
    fig.add_trace(go.Bar(name="Top 100 stocks", x=[f"{m}d" for m in MAS],
        y=[stk_breadth[m] for m in MAS], marker_color=ACCENT,
        text=[f"{stk_breadth[m]:.0f}%" for m in MAS], textposition="outside"))
    fig.add_trace(go.Bar(name="Top 50 ETFs", x=[f"{m}d" for m in MAS],
        y=[etf_breadth[m] for m in MAS], marker_color="#C9A24B",
        text=[f"{etf_breadth[m]:.0f}%" for m in MAS], textposition="outside"))
    fig.add_hline(y=50, line_color="#CCBBAA", line_width=1, line_dash="dot")
    fig.update_layout(title="Breadth — % of Names Trading Above Each Moving Average",
        height=340, barmode="group", yaxis=dict(title="% above MA", ticksuffix="%", range=[0,108]),
        legend=dict(orientation="h", y=1.12, x=0), margin=dict(l=55,r=20,t=60,b=40))
    return _to_aq_theme(fig)

print("Building charts...")
divs = {k: pio.to_html(v, full_html=False, include_plotlyjs=False, config=dict(displayModeBar=False, responsive=True))
        for k,v in dict(heat=fig_heatmap(), breadth=fig_breadth()).items()}

# ── sortable tables ──────────────────────────────────────────────────────────
def data_table(rows, with_name=False):
    body = ""
    for item in rows:
        if with_name:
            code, name, mm = item; label=f"<b>{code}</b> <span style='color:#8B6F47;font-size:10px'>{name}</span>"
        else:
            code, mm = item; label=f"<b>{code}</b>"; name=""
        tds = (f"<td class='clk' onclick=\"openHist('{code}')\" title=\"Chart {code}'s stretch history\">{label}</td>"
               f"<td data-v='{mm['last']:.2f}' style='text-align:right'>{mm['last']:,.2f}</td>")
        for m in MAS:
            v = mm[f"d{m}"]; sv = -999 if v is None else v
            tds += (f"<td class='clk' data-v='{sv}' onclick=\"openHist('{code}',{m})\" "
                    f"title=\"Chart {code} vs {m}d MA\" style='text-align:right;background:{cell_bg(v)}'>{dpct(v)}</td>")
        zc = mm["zc"]; szc = -999 if zc is None else zc
        zcol = "#C0392B" if (zc is not None and abs(zc)>=2) else "#2C1A0A"
        tds += f"<td data-v='{szc}' style='text-align:right;font-weight:700;color:{zcol}'>{zf(zc)}</td>"
        body += f"<tr>{tds}</tr>"
    return body

stk_tbl = data_table(stk_rows)
etf_tbl = data_table(etf_rows)

# ── Stretch-Screen ranked table (2023→current, one per MA) ───────────────────
def screen_table(rows):
    if not rows:
        return ('<div class="note" style="padding:14px">No names sit at a 95th / 5th-percentile stretch right now '
                '(measured over the 2023→current window).</div>')
    def fc(d):
        if d["med"] is None: return "<td style='text-align:right'>—</td>"
        col = "#00875A" if d["med"] >= 0 else "#C0392B"
        return (f"<td style='text-align:right;color:{col};font-weight:600'>{d['med']:+.1f}%"
                f"<span style='color:#8B6F47;font-size:10px;font-weight:400'> · {d['win']:.0f}%</span></td>")
    body = ""
    for i, r in enumerate(rows, 1):
        loccol = "#C0392B" if r["side"] == "hi" else "#00875A"
        playcol = "#00875A" if r["revert"] else "#B26A00"
        body += (f"<tr>"
                 f"<td style='color:#8B6F47;font-weight:700'>{i}</td>"
                 f"<td class='clk' onclick=\"openHist('{r['code']}',{r['ma']},'{r['side']}')\" "
                 f"title=\"Chart {r['code']} vs {r['ma']}d + snapback\"><b>{r['code']}</b></td>"
                 f"<td style='font-size:10px;color:#8B6F47'>{r['cls']}</td>"
                 f"<td style='text-align:right;color:{loccol};font-weight:700'>{r['cur_dist']:+.1f}%</td>"
                 f"<td style='text-align:right'>{r['cur_pct']:.0f}<span style='font-size:9px;color:#8B6F47'>th</span></td>"
                 f"{fc(r['f5'])}{fc(r['f10'])}{fc(r['f21'])}"
                 f"<td style='text-align:right;color:#8B6F47'>{r['n21']}</td>"
                 f"<td style='color:{playcol};font-weight:700'>{r['play']}</td>"
                 f"<td style='text-align:right;font-weight:800;color:{ACCENT}'>{r['escore']:.2f}</td>"
                 f"</tr>")
    return (f"<div class='tbl-scroll'><table class='mt'><thead><tr>"
            f"<th>#</th><th style='text-align:left'>Ticker</th><th style='text-align:left'>Class</th>"
            f"<th style='text-align:right'>Dist vs MA</th><th style='text-align:right'>Pctile</th>"
            f"<th style='text-align:right'>Fwd 5d</th><th style='text-align:right'>Fwd 10d</th><th style='text-align:right'>Fwd 21d</th>"
            f"<th style='text-align:right'>n</th><th style='text-align:left'>Play</th><th style='text-align:right'>Edge★</th>"
            f"</tr></thead><tbody>{body}</tbody></table></div>")

scr21 = screen_table(SCREEN[21])
scr200 = screen_table(SCREEN[200])
n_scr21, n_scr200 = len(SCREEN[21]), len(SCREEN[200])

# ── most stretched leaderboards (by composite Z) ─────────────────────────────
ranked = [(t, mm) for t, mm in stk_rows if mm["zc"] is not None]
top_up   = sorted(ranked, key=lambda x: -x[1]["zc"])[:10]   # 10 most overbought stocks
top_down = sorted(ranked, key=lambda x:  x[1]["zc"])[:10]   # 10 most oversold stocks
eranked  = [(t, mm) for t, mm in etf_rows if mm["zc"] is not None]
etf_up   = sorted(eranked, key=lambda x: -x[1]["zc"])[:5]   # 5 most overbought ETFs
etf_down = sorted(eranked, key=lambda x:  x[1]["zc"])[:5]   # 5 most oversold ETFs
def lb(rows, zone="lo"):
    s=""
    for t,mm in rows:
        s+=(f"<tr><td class='clk' onclick=\"openHist('{t}',null,'{zone}')\" title=\"Chart {t}'s stretch history + forward returns\"><b>{t}</b></td>"
            f"<td class='clk' onclick=\"openHist('{t}',200,'{zone}')\" style='text-align:right;background:{cell_bg(mm['d200'])}'>{dpct(mm['d200'])}</td>"
            f"<td style='text-align:right;font-weight:700'>{zf(mm['zc'])}</td></tr>")
    return s
lb_up,  lb_down  = lb(top_up, "hi"), lb(top_down, "lo")     # overbought → hi zone, oversold → lo
elb_up, elb_down = lb(etf_up, "hi"), lb(etf_down, "lo")

# ── header ───────────────────────────────────────────────────────────────────
nav_html = _build_nav_html("RESEARCH", "MA Stretch")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
spx = next((mm for c,n,mm in idx_rows if c=="SPX"), None)
ndx = next((mm for c,n,mm in idx_rows if c=="NDX"), None)
chrome_hdr = _aq_chrome_header("MA Stretch Monitor — Distance From Moving Averages",
    f"21 / 65 / 130 / 200-day · {len(idx_rows)} indexes · {len(stk_rows)} top stocks · {len(etf_rows)} top ETFs · "
    f"Z-scored vs 3-yr history · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Data: yfinance daily adjusted close · Distance = price/SMA − 1 · "
    "Z = (distance − 3yr mean)/3yr std · Stock &amp; ETF rankings are a curated market-cap/AUM snapshot · Not investment advice")

def card(lbl,val,sub,cls=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{lbl}</div>'
            f'<div class="aq-stat-value {cls}">{val}</div><div class="aq-stat-sub">{sub}</div></div>')
def scls(v): return "pos" if (v or 0)>0 else "neg"
stats = "".join([
    card("SPX vs 200d", dpct(spx["d200"]) if spx else "—", f"Z {zf(spx['zc']) if spx else '—'}", scls(spx['d200'] if spx else 0)),
    card("NDX vs 200d", dpct(ndx["d200"]) if ndx else "—", f"Z {zf(ndx['zc']) if ndx else '—'}", scls(ndx['d200'] if ndx else 0)),
    card("Stocks > 200d", f"{stk_breadth[200]:.0f}%", "top-100 breadth", scls(stk_breadth[200]-50)),
    card("Stocks > 21d", f"{stk_breadth[21]:.0f}%", "short-term breadth", scls(stk_breadth[21]-50)),
    card("Most stretched ↑", f"{top_up[0][0]}", f"Z {zf(top_up[0][1]['zc'])}", "neg"),
    card("Most stretched ↓", f"{top_down[0][0]}", f"Z {zf(top_down[0][1]['zc'])}", "neg"),
])

method = f"""
<div class="qc-block"><div class="qc-title">What This Measures</div>
<p>For every instrument we compute the percentage <b>distance of price from each moving average</b>
(21, 65, 130 and 200 sessions): <code>distance = price / SMA − 1</code>. Positive means price is
<i>above</i> the average (uptrend / extended up); negative means <i>below</i> (downtrend / extended
down). The four windows span the spectrum from one-month tactical (21d) to one-year primary-trend
(200d).</p></div>

<div class="qc-block"><div class="qc-title">Why the Z-Score Matters</div>
<p>A raw +8% above the 200-day means something very different for low-volatility Berkshire than for
high-beta Nvidia. So each distance is <b>normalized into a Z-score against that name's own 3-year
history</b> of the same distance: <code>Z = (distance − 3yr mean) / 3yr std</code>. The
<b>composite Z</b> averages the four windows into a single stretch reading. <b>|Z| ≥ 2</b> (flagged
red) means the instrument is more extended than it has been ~97.5% of the time over three years — a
statistical mean-reversion candidate, in either direction.</p></div>

<div class="qc-block"><div class="qc-title">How to Use It</div>
<ul class="qc-list">
<li><b>Trend health / breadth:</b> the "% above each MA" bars. Broad readings &gt;50% across all four
windows = healthy participation; a market where the index is above its 200d but &lt;50% of names are
is narrow and fragile.</li>
<li><b>Mean-reversion watchlist:</b> the Most-Stretched leaderboards rank names by composite Z.
High positive = overbought / extended up (fade or trail stops); high negative = washed out / extended
down (bounce candidates). Extension is not a timing signal on its own — pair with a catalyst or a
turn in the short-window (21d) distance.</li>
<li><b>Cross-asset rotation:</b> the index heatmap shows which size/style cohorts (large vs mid vs
small) are extended versus lagging — the raw material for the kind of ratio-spread trades in the
other research tabs.</li>
</ul></div>

<div class="qc-block"><div class="qc-title">Caveats</div>
<p>Distance from a moving average is a <b>positioning/▒extension gauge, not a directional forecast</b> —
strong trends stay extended for long stretches. The stock and ETF lists are a curated snapshot ordered
by approximate market cap / AUM (the distance figures are live; the membership is refreshed manually).
Newly-listed names with under one year of history show a distance but no Z-score. Index levels use
yfinance spot symbols (^GSPC, ^NDX, …).</p></div>
"""

# ── history selector optgroups + embedded data ──────────────────────────────
hopts = ""
for grp, members in HGROUPS.items():
    if not members: continue
    hopts += f'<optgroup label="{grp}">'
    for k in members:
        nm = next((n for c,_,n in INDEXES if c==k), "")
        lbl = f"{k} · {nm}" if nm else k
        hopts += f'<option value="{k}">{lbl}</option>'
    hopts += "</optgroup>"
hist_json   = json.dumps(HIST, separators=(",", ":"))
weeks_json  = json.dumps(WEEKS, separators=(",", ":"))
fwd_json    = json.dumps(FWD, separators=(",", ":"))
snap_json   = json.dumps(SNAP, separators=(",", ":"))
xcross_json = json.dumps(XCROSS, separators=(",", ":"))
fresh_json  = json.dumps(FRESH, separators=(",", ":"))
datesx_json = json.dumps(DATESX, separators=(",", ":"))
rcx_json    = json.dumps(RCX, separators=(",", ":"))

# ── HTML ─────────────────────────────────────────────────────────────────────
def tbl_head():
    th = "<th onclick=\"sortT(this)\" data-c='0' class='lft'>Ticker</th><th onclick=\"sortT(this)\" data-c='1'>Last</th>"
    for i,m in enumerate(MAS):
        th += f"<th onclick=\"sortT(this)\" data-c='{2+i}'>{m}d %</th>"
    th += "<th onclick=\"sortT(this)\" data-c='6'>Comp&nbsp;Z</th>"
    return th

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — MA Stretch Monitor</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:130px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#C0392B}}
.aq-tabs{{display:flex;background:#FFFFFF;border-bottom:2px solid #E8D5B0;padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;font-size:12px;font-weight:600;
  color:#8B6F47;border-bottom:3px solid transparent;margin-bottom:-2px;white-space:nowrap}}
.aq-tab:hover{{color:{ACCENT}}}
.aq-tab-active{{color:{ACCENT};border-bottom-color:{ACCENT}}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:18px 16px 40px;max-width:1400px;margin:0 auto}}
.aq-section-active{{position:static;visibility:visible}}
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:700}}
.note{{font-size:11px;color:#8B6F47;padding:4px 14px 10px;line-height:1.5}}
table.mt{{width:100%;border-collapse:collapse;font-size:11.5px}}
table.mt th{{background:#2C1A0A;color:#F5DEB3;padding:7px 9px;font-size:10px;font-weight:700;cursor:pointer;
  white-space:nowrap;text-align:right;position:sticky;top:0}}
table.mt th.lft{{text-align:left}}
table.mt th:hover{{background:#3C2A1A}}
table.mt td{{padding:5px 9px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums}}
table.mt td:first-child{{text-align:left}}
table.mt tr:hover td{{filter:brightness(0.97)}}
td.clk{{cursor:pointer}}
table.mt td.clk:hover{{outline:2px solid {ACCENT};outline-offset:-2px;filter:none}}
table.lb td.clk:hover{{background:#F0E6D3}}
.tbl-scroll{{max-height:640px;overflow:auto;border:1px solid #E8D5B0;border-radius:6px}}
.lb-grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.lb-card{{background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
.lb-head{{padding:8px 12px;font-size:12px;font-weight:700;color:#fff}}
table.lb{{width:100%;border-collapse:collapse;font-size:11.5px}}
table.lb td{{padding:5px 10px;border-bottom:1px solid #F0E6D3}}
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:4px}}
code{{background:#F0E6D3;padding:1px 5px;border-radius:3px;font-size:11px}}
.hmabtn{{font-size:11px;font-weight:600;padding:4px 10px;border:1px solid #C8A97A;background:#fff;
  color:#7A5F45;border-radius:4px;cursor:pointer}}
.hmabtn:hover{{background:#F0E6D3}}
.hmaon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.smabtn,.sbktbtn{{font-size:11px;font-weight:600;padding:4px 10px;border:1px solid #C8A97A;background:#fff;
  color:#7A5F45;border-radius:4px;cursor:pointer}}
.smabtn:hover,.sbktbtn:hover{{background:#F0E6D3}}
.smaon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.sbkton{{background:#2C1A0A;color:#F5DEB3;border-color:#2C1A0A}}
.fzbtn,.xcbtn,.frbtn{{font-size:11px;font-weight:600;padding:4px 10px;border:1px solid #C8A97A;background:#fff;
  color:#7A5F45;border-radius:4px;cursor:pointer}}
.fzbtn:hover,.xcbtn:hover,.frbtn:hover{{background:#F0E6D3}}
.fzon,.xcon,.fron{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
@media(max-width:680px){{.lb-grid{{grid-template-columns:1fr}}}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="aq-tabs">
  <button class="aq-tab aq-tab-active" onclick="show('overview',this)">Indexes &amp; Breadth</button>
  <button class="aq-tab" onclick="show('stocks',this)">Top 100 Stocks</button>
  <button class="aq-tab" onclick="show('etfs',this)">Top 50 ETFs</button>
  <button class="aq-tab" onclick="show('stretched',this)">Most Stretched</button>
  <button class="aq-tab" onclick="show('screen',this)">🔎 Stretch Screen</button>
  <button class="aq-tab" onclick="show('history',this)">Stretch History</button>
  <button class="aq-tab" onclick="show('forward',this)">Forward Returns</button>
  <button class="aq-tab" onclick="show('snapback',this)">🎯 Snapback Lab</button>
  <button class="aq-tab" onclick="show('fresh',this)">🔔 Fresh Crosses</button>
  <button class="aq-tab" onclick="show('xcross',this)">⚡ 21d Cross</button>
  <button class="aq-tab" onclick="show('ask',this)">🎯 Threshold Lab</button>
  <button class="aq-tab" onclick="show('method',this)">📋 Method &amp; Read-Me</button>
</div>

<div id="sec-overview" class="aq-section aq-section-active">
  <div class="chart-wrap"><div class="chart-title">Index Distance From 21 / 65 / 130 / 200-Day Moving Averages</div>{divs['heat']}
  <div class="note">Green = above the average (extended up), red = below (extended down). Read across a row to see how an index sits across tactical-to-primary trend windows; read down a column to compare size/style cohorts at one horizon. <b>Click any cell</b> to open that index's stretch-history chart.</div></div>
  <div class="chart-wrap"><div class="chart-title">Participation — % of Top Names Above Each MA</div>{divs['breadth']}
  <div class="note">Healthy regimes show &gt;50% across all four windows. An index above its 200d while fewer than half its members are = a narrow, fragile tape.</div></div>
</div>

<div id="sec-stocks" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Top 100 Stocks by Market Cap — Distance From MAs (click any header to sort)</div>
  <div class="tbl-scroll"><table class="mt" id="tbl-stk"><thead><tr>{tbl_head()}</tr></thead><tbody>{stk_tbl}</tbody></table></div>
  <div class="note"><b>Click a ticker</b> to chart its full stretch history, or <b>click a specific MA cell</b> (e.g. CME's 21d %) to open that exact window. Cells shaded green (above) / red (below) by magnitude. Composite Z ≥ |2| (red) flags a 3-year statistical extreme. Default order = market cap.</div></div>
</div>

<div id="sec-etfs" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Top 50 ETFs by AUM — Distance From MAs (click any header to sort)</div>
  <div class="tbl-scroll"><table class="mt" id="tbl-etf"><thead><tr>{tbl_head()}</tr></thead><tbody>{etf_tbl}</tbody></table></div>
  <div class="note"><b>Click a ticker or MA cell</b> to open its stretch-history chart. Product ETFs (broad, sector, bond, international, commodity); leveraged/inverse excluded. Default order = AUM.</div></div>
</div>

<div id="sec-stretched" class="aq-section">
  <div style="font-size:12px;font-weight:800;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin:2px 2px 8px">Top 100 Stocks — 10 most overbought &amp; oversold</div>
  <div class="lb-grid">
    <div class="lb-card"><div class="lb-head" style="background:#C0392B">⬇ 10 Most OVERSOLD stocks (washed out) — by composite Z</div>
      <table class="lb"><thead><tr><th style="text-align:left;padding:6px 10px;font-size:10px;color:#8B6F47">Ticker</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">vs 200d</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">Comp Z</th></tr></thead><tbody>{lb_down}</tbody></table></div>
    <div class="lb-card"><div class="lb-head" style="background:#00875A">⬆ 10 Most OVERBOUGHT stocks (extended) — by composite Z</div>
      <table class="lb"><thead><tr><th style="text-align:left;padding:6px 10px;font-size:10px;color:#8B6F47">Ticker</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">vs 200d</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">Comp Z</th></tr></thead><tbody>{lb_up}</tbody></table></div>
  </div>
  <div style="font-size:12px;font-weight:800;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin:18px 2px 8px">Top 50 ETFs — 5 most overbought &amp; oversold</div>
  <div class="lb-grid">
    <div class="lb-card"><div class="lb-head" style="background:#C0392B">⬇ 5 Most OVERSOLD ETFs — by composite Z</div>
      <table class="lb"><thead><tr><th style="text-align:left;padding:6px 10px;font-size:10px;color:#8B6F47">Ticker</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">vs 200d</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">Comp Z</th></tr></thead><tbody>{elb_down}</tbody></table></div>
    <div class="lb-card"><div class="lb-head" style="background:#00875A">⬆ 5 Most OVERBOUGHT ETFs — by composite Z</div>
      <table class="lb"><thead><tr><th style="text-align:left;padding:6px 10px;font-size:10px;color:#8B6F47">Ticker</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">vs 200d</th><th style="text-align:right;padding:6px 10px;font-size:10px;color:#8B6F47">Comp Z</th></tr></thead><tbody>{elb_up}</tbody></table></div>
  </div>
  <div class="note" style="padding:14px 4px 4px"><b>Click any ticker</b> to chart its stretch history <b>and its forward-return spaghetti</b> from prior times it hit this same extreme. Ranked by composite Z (mean of the four MA-distance Z-scores vs 3-yr history). Negative = oversold / washed out (bounce candidates); positive = overbought / extended (fade or trail-stop candidates). |Z| ≥ 2 ≈ more stretched than ~97.5% of the past three years. Refreshes with every rebuild. Extension is a positioning gauge, not a timing trigger — pair with the Snapback Lab for forward odds.</div>
</div>

<div id="sec-screen" class="aq-section">
  <div style="font-size:12px;font-weight:800;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin:2px 2px 6px">
    🔎 Stretch Screen — candidates at a 95th / 5th-percentile MA stretch, ranked by their forward returns from this location <span style="color:{ACCENT}">(2023 → current only)</span></div>
  <div class="note" style="margin-bottom:12px">Only names <b>currently sitting at a location extreme</b> — top 5% (stretched high) or bottom 5% (stretched low) of their distance-from-MA distribution <b>since 2023</b>. For each, the table shows the forward <b>5 / 10 / 21-day</b> return (median · win-rate) from prior visits to that same extreme <b>in the 2023→current regime</b>, and the <b>Play</b>: <b style="color:#00875A">Fade / Bounce</b> = mean-reversion (forward runs against the stretch), <b style="color:#B26A00">Ride / Break</b> = the study says go with it. <b>Edge★</b> = |21-day forward median| × sample × win-conviction — the sort key. Click a ticker for its history + snapback.</div>

  <div style="font-size:12.5px;font-weight:800;color:#2C1A0A;margin:12px 2px 6px">21-Day MA &nbsp;<span style="font-weight:600;color:#8B6F47">· {n_scr21} names at the extreme</span></div>
  {scr21}
  <div style="font-size:12.5px;font-weight:800;color:#2C1A0A;margin:20px 2px 6px">200-Day MA &nbsp;<span style="font-weight:600;color:#8B6F47">· {n_scr200} names at the extreme</span></div>
  {scr200}
  <div class="note" style="padding:14px 4px 4px">Forward-return windows overlap (not de-clustered), so treat n as occurrences, not independent trials — a context/odds gauge, not a timing trigger. Percentiles and forward samples are both computed <b>only over 2023→current</b>, so this reflects the current regime, not the 2008–2022 history the Snapback Lab uses. Refreshes every build.</div>
</div>

<div id="sec-history" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Stretch History — distance from a moving average over time, with the asset's own ±2σ bands</div>
    <div style="padding:11px 14px;display:flex;gap:18px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:12px;font-weight:600;color:#2C1A0A">Asset&nbsp;
        <select id="hsel" onchange="drawHist()" style="font-size:12px;padding:5px 8px;border:1px solid #C8A97A;border-radius:4px;background:#fff;min-width:230px">{hopts}</select></label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47;margin-right:2px">MA window:</span>
        <button class="hmabtn" data-m="21"  onclick="setHMA(21,this)">21d</button>
        <button class="hmabtn" data-m="65"  onclick="setHMA(65,this)">65d</button>
        <button class="hmabtn hmaon" data-m="200" onclick="setHMA(200,this)">200d</button>
      </div>
    </div>
    <div id="histchart" style="height:470px;padding:6px"></div>
    <div class="note">Distance of price from the selected moving average over time. The dashed lines are this asset's historical mean and ±2σ of that distance — when the blue line pokes outside the band, the name was statistically stretched (the same condition the composite Z flags). Switch the MA window to see tactical (21d) vs primary-trend (200d) extension. <b>For forward returns after any stretch level, use the 🎯 Threshold Lab tab.</b></div>
  </div>
</div>

<div id="sec-forward" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">Forward Returns Under the Current MA Setup — what historically followed this exact configuration</div>
    <div style="padding:11px 14px;display:flex;gap:14px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:12px;font-weight:600">Asset&nbsp;
        <select id="fsel" onchange="drawFwd()" style="font-size:12px;padding:5px 8px;border:1px solid #C8A97A;border-radius:4px;background:#fff;min-width:230px">{hopts}</select></label>
    </div>
    <div id="fwd-desc" style="padding:14px 16px 4px"></div>
    <div id="fwd-table" style="padding:0 16px 8px;overflow-x:auto"></div>
    <div id="fwdchart" style="height:330px;padding:0 6px 6px"></div>
    <div class="note">Signature = price above/below each of the 21/65/130/200-day MAs <b>plus</b> the short-term trend (whether the 21d MA is rising or falling over 10 sessions). We match every prior day in the identical signature and measure forward 5/10/21-day returns. "Edge" = conditional median minus the unconditional baseline. Few matches (n&lt;20, flagged) = treat as anecdote, not signal. Deep history back to 2008 where available.</div>
  </div>
</div>

<div id="sec-snapback" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">🎯 Snapback Lab — forward returns when an asset hits a historical stretch extreme</div>
    <div style="padding:11px 14px;display:flex;gap:16px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:12px;font-weight:600">Asset&nbsp;
        <select id="ssel" onchange="drawSnap()" style="font-size:12px;padding:5px 8px;border:1px solid #C8A97A;border-radius:4px;background:#fff;min-width:230px">{hopts}</select></label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47">MA:</span>
        <button class="smabtn smaon" data-m="21" onclick="setSMA(21,this)">21d</button>
        <button class="smabtn" data-m="65" onclick="setSMA(65,this)">65d</button>
        <button class="smabtn" data-m="200" onclick="setSMA(200,this)">200d</button>
      </div>
    </div>
    <div style="padding:9px 14px;display:flex;gap:5px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <span style="font-size:11px;color:#8B6F47;margin-right:3px">Extreme:</span>
      <button class="sbktbtn" data-b="lo1"  onclick="setBkt('lo1',this)">Bottom 1%</button>
      <button class="sbktbtn sbkton" data-b="lo5"  onclick="setBkt('lo5',this)">Bottom 5%</button>
      <button class="sbktbtn" data-b="lo10" onclick="setBkt('lo10',this)">Bottom 10%</button>
      <span style="width:12px"></span>
      <button class="sbktbtn" data-b="hi90" onclick="setBkt('hi90',this)">Top 10%</button>
      <button class="sbktbtn" data-b="hi95" onclick="setBkt('hi95',this)">Top 5%</button>
      <button class="sbktbtn" data-b="hi99" onclick="setBkt('hi99',this)">Top 1%</button>
    </div>
    <div id="snap-banner" style="padding:14px 16px 6px"></div>
    <div id="snap-table" style="padding:0 16px 8px;overflow-x:auto"></div>
    <div id="snapchart" style="height:330px;padding:0 6px 6px"></div>
    <div class="note">"Bottom 5%" = days when price was more <b>below</b> the chosen MA than 95% of the asset's history since 2008 (the most oversold / stretched-down extreme → snapback-<b>up</b> candidate). "Top" = the overbought extreme → snapback-<b>down</b> candidate. The table shows forward 5/10/21-day returns from those days vs the unconditional baseline; "Edge" = conditional median − baseline. The current-percentile banner shows how close the asset is to an extreme <i>right now</i>. Percentiles are in-sample (vs full history) — a ranking/context measure; n&lt;20 (flagged) = anecdote, not signal.</div>
  </div>
</div>

<div id="sec-fresh" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">🔔 Fresh 21-Day Crosses — every name that crossed its 21-day MA in the last two sessions</div>
    <div style="padding:11px 14px;display:flex;gap:6px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <span style="font-size:11px;color:#8B6F47;margin-right:2px">Show:</span>
      <button class="frbtn fron" data-f="all" onclick="setFR('all',this)">All</button>
      <button class="frbtn" data-f="up" onclick="setFR('up',this)">⬆ Crossed above</button>
      <button class="frbtn" data-f="dn" onclick="setFR('dn',this)">⬇ Crossed below</button>
      <button class="frbtn" data-f="aligned" onclick="setFR('aligned',this)">★ Trend-aligned only</button>
    </div>
    <div id="fresh-summary" style="padding:12px 16px 4px;font-size:12px;color:#3C2A1A"></div>
    <div id="fresh-table" style="padding:0 12px 14px;overflow-x:auto"></div>
    <div class="note">A cross = price closed on the opposite side of its 21-day MA vs the prior session. <b>Yesterday</b> = the most recent session; <b>2 days ago</b> = the one before. <b>Trend-aligned</b> (★) = the 65/130/200-day MAs were all already on the new side — i.e. a true <b>Alignment Cross</b> (the high-quality subset). <b>Click any row</b> to open that name's cross study. "Hist 21d med" = the historical median 21-session return after that name's aligned cross in the same direction.</div>
  </div>
</div>

<div id="sec-xcross" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">⚡ Alignment Cross — the 21-day snaps back into an already-unanimous longer-term trend</div>
    <div style="padding:11px 14px;display:flex;gap:16px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:12px;font-weight:600">Asset&nbsp;
        <select id="xsel" onchange="drawXC()" style="font-size:12px;padding:5px 8px;border:1px solid #C8A97A;border-radius:4px;background:#fff;min-width:230px">{hopts}</select></label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47">Direction:</span>
        <button class="xcbtn xcon" data-x="up" onclick="setXC('up',this)">⬆ Bullish reclaim</button>
        <button class="xcbtn" data-x="dn" onclick="setXC('dn',this)">⬇ Bearish loss</button>
      </div>
    </div>
    <div id="xc-banner" style="padding:14px 16px 6px"></div>
    <div id="xc-table" style="padding:0 16px 8px;overflow-x:auto"></div>
    <div id="xcchart" style="height:430px;padding:6px"></div>
    <div id="xcmsg" style="display:none;padding:30px 14px;text-align:center;color:#8B6F47;font-size:12px"></div>
    <div class="note"><b>The signal.</b> <i>Bullish reclaim</i> = price was <b>below</b> its 21-day MA but <b>above</b> all of the 65/130/200-day MAs (a pullback inside an intact uptrend), then closed back <b>above</b> the 21-day — all four now aligned up. <i>Bearish loss</i> = the mirror (a bounce inside an intact downtrend that rolls back over). Each faint strand is the forward 1–30 session path after one such cross (green ended higher, red lower); the bold dashed line is the median with its 25–75 band. If the asset is <b>primed</b> (odd-man-out right now) or has <b>just crossed</b>, the banner flags the live opportunity and overlays the live path. Events are de-duplicated to ≥{XC_GAP} sessions apart; n&lt;20 (flagged) = anecdote, not signal. History since 2008.</div>
  </div>
</div>

<div id="sec-ask" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">🎯 Threshold Lab — "the name just hit X% from its MA — what happened next?"</div>
    <div style="padding:11px 14px;display:flex;gap:12px 18px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:12px;font-weight:600">Asset&nbsp;<select id="asksel" onchange="drawAsk()" style="font-size:12px;padding:5px 8px;border:1px solid #C8A97A;border-radius:4px;background:#fff;min-width:230px">{hopts}</select></label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47">MA:</span>
        <button class="smabtn askmabtn smaon" data-m="21" onclick="setAM(21,this)">21d</button>
        <button class="smabtn askmabtn" data-m="65" onclick="setAM(65,this)">65d</button>
        <button class="smabtn askmabtn" data-m="200" onclick="setAM(200,this)">200d</button></div>
      <label style="font-size:12px;font-weight:600">Level&nbsp;<input id="asklvl" type="number" value="10" step="1" style="width:62px;font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px" oninput="drawAsk()">%</label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47">breached:</span>
        <button class="smabtn askdirbtn smaon" data-d="above" onclick="setAD('above',this)">≥ above</button>
        <button class="smabtn askdirbtn" data-d="below" onclick="setAD('below',this)">≤ below</button></div>
      <label style="font-size:12px;font-weight:600">Since&nbsp;<select id="asksince" onchange="drawAsk()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px">
        <option>2021</option><option>2022</option><option selected>2023</option><option>2024</option></select></label>
      <label style="font-size:12px;font-weight:600">Regime&nbsp;<select id="askreg" onchange="drawAsk()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px">
        <option value="any">Any</option><option value="up">▲ Uptrend (above rising 200d)</option><option value="down">▼ Downtrend (below falling 200d)</option></select></label>
      <button class="smabtn" onclick="exportAsk()" style="margin-left:auto;font-weight:700">⬇ Export CSV</button>
    </div>
    <div id="ask-banner" style="padding:14px 16px 6px"></div>
    <div id="ask-table" style="padding:0 16px 8px;overflow-x:auto"></div>
    <div id="askchart" style="height:430px;padding:6px"></div>
    <div id="askmsg" style="display:none;padding:30px 14px;text-align:center;color:#8B6F47;font-size:12px"></div>
    <div class="note">Type any level and pick a direction: a <b>breach</b> is the session price's distance from the chosen MA <i>first crosses</i> that level. <b>Regime</b> adds an "AND" filter — e.g. only breaches while the name is above a rising 200-day (buy-the-dip-in-an-uptrend). Each faint strand is the forward 1–30 session path from a breach; bold dashed = median with 25–75 band; indigo = the most recent (still-open) instance. Everything is computed live in your browser; <b>Export CSV</b> downloads every breach date + its 1–30 session forward returns. Daily data since 2020.</div>
  </div>
</div>

<div id="sec-method" class="aq-section">{method}</div>

<script>
const HIST={hist_json};
const FWD={fwd_json};
const SNAP={snap_json};
const XCROSS={xcross_json};
const FRESH={fresh_json};
const DATES={datesx_json}, RC={rcx_json};
const HWEEKS={weeks_json};
const HACC="{ACCENT}";
const FSPDAYS={FSP_DAYS};
let HMA=200;
let XCSIDE=null;   // alignment-cross direction: 'up' | 'dn' | null (=auto by live)
let FRF='all';     // fresh-cross screener filter: all | up | dn | aligned
let ASKMA=21, ASKDIR='above', LASTASK=null;   // Threshold Lab state
function setHMA(m,btn){{HMA=m;document.querySelectorAll('.hmabtn').forEach(b=>b.classList.remove('hmaon'));btn.classList.add('hmaon');drawHist();}}
function drawHist(){{
  const key=document.getElementById('hsel').value;
  const rec=HIST[key]; if(!rec){{return;}}
  const y=rec['d'+HMA]||[];
  const v=y.filter(z=>z!=null);
  if(!v.length){{Plotly.purge('histchart');return;}}
  const mean=v.reduce((a,b)=>a+b,0)/v.length;
  const sd=Math.sqrt(v.reduce((a,b)=>a+(b-mean)*(b-mean),0)/v.length);
  let last=null,lastX=null;
  for(let i=y.length-1;i>=0;i--){{if(y[i]!=null){{last=y[i];lastX=HWEEKS[i];break;}}}}
  const up=mean+2*sd, dn=mean-2*sd;
  const traces=[
    {{x:HWEEKS,y:y,type:'scatter',mode:'lines',line:{{color:HACC,width:1.6}},
      fill:'tozeroy',fillcolor:'rgba(45,106,159,0.10)',name:'distance',connectgaps:false}},
    {{x:[lastX],y:[last],type:'scatter',mode:'markers',marker:{{color:HACC,size:9}},
      name:'now',showlegend:false}}
  ];
  const hl=(yv,col,dash,txt)=>({{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:yv,y1:yv,
    line:{{color:col,width:1,dash:dash}}}});
  const layout={{
    height:470,margin:{{l:60,r:20,t:54,b:36}},
    paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:key+' — distance from '+HMA+'d MA &nbsp; · &nbsp; now <b>'+last.toFixed(1)+'%</b>'+
      '  (mean '+mean.toFixed(1)+'%, ±2σ '+up.toFixed(1)+'% / '+dn.toFixed(1)+'%)',font:{{size:14}}}},
    xaxis:{{gridcolor:'#E8D5B0'}},
    yaxis:{{title:'Distance from '+HMA+'d MA (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[hl(0,'#999','solid'),hl(mean,'#8B6F47','dash'),hl(up,'#C0392B','dot'),hl(dn,'#00875A','dot')],
    annotations:[
      {{xref:'paper',x:1,y:up,text:'+2σ',showarrow:false,font:{{size:10,color:'#C0392B'}},xanchor:'left'}},
      {{xref:'paper',x:1,y:dn,text:'−2σ',showarrow:false,font:{{size:10,color:'#00875A'}},xanchor:'left'}},
      {{xref:'paper',x:1,y:mean,text:'mean',showarrow:false,font:{{size:10,color:'#8B6F47'}},xanchor:'left'}}
    ]
  }};
  Plotly.react('histchart',traces,layout,{{displayModeBar:false,responsive:true}});
}}
function pf(v,d){{return v==null?'—':(v>=0?'+':'')+(v*100).toFixed(d==null?1:d)+'%';}}
function drawFwd(){{
  const sel=document.getElementById('fsel');
  if(!sel.dataset.init){{ if(FWD['QQQ']) sel.value='QQQ'; sel.dataset.init='1'; }}
  const key=sel.value, r=FWD[key];
  const desc=document.getElementById('fwd-desc'), tbl=document.getElementById('fwd-table');
  if(!r){{desc.innerHTML='No data.';tbl.innerHTML='';Plotly.purge('fwdchart');return;}}
  const above=[],below=[];
  [21,65,130,200].forEach(m=>{{ (r.pos[''+m]?above:below).push(m+'d'); }});
  const trend=r.slope?'<span style="color:#00875A;font-weight:700">RISING</span>':'<span style="color:#C0392B;font-weight:700">FALLING</span>';
  desc.innerHTML='<div style="font-size:13px;line-height:1.6"><b>'+key+'</b> current MA setup: price is '+
    (below.length?'<b style="color:#C0392B">below</b> the '+below.join(', '):'')+
    (above.length?(below.length?'; ':'')+'<b style="color:#00875A">above</b> the '+above.join(', '):'')+
    '. Short-term trend (21d MA, 10-session slope) is '+trend+'.</div>'+
    '<div style="font-size:12px;color:#8B6F47;margin-top:4px"><b>'+r.n+'</b> prior days matched this exact configuration since 2008.</div>';
  let rows='';
  [['f5','5 days'],['f10','10 days'],['f21','21 days']].forEach(([k,lbl])=>{{
    const s=r[k]; if(!s) return;
    const edge=(s.med!=null&&s.base_med!=null)?s.med-s.base_med:null;
    const lowN=s.n<20;
    const c=v=>v==null?'#6B778C':(v>0?'#00875A':'#C0392B');
    rows+='<tr>'+
      '<td><b>'+lbl+'</b></td>'+
      '<td style="text-align:right'+(lowN?';color:#C0392B':'')+'">'+s.n+(lowN?' ⚠':'')+'</td>'+
      '<td style="text-align:right;font-weight:700;color:'+c(s.med)+'">'+pf(s.med)+'</td>'+
      '<td style="text-align:right;color:'+c(s.mean)+'">'+pf(s.mean)+'</td>'+
      '<td style="text-align:right">'+(s.win==null?'—':(s.win*100).toFixed(0)+'%')+'</td>'+
      '<td style="text-align:right;color:#8B6F47">'+pf(s.p25)+' / '+pf(s.p75)+'</td>'+
      '<td style="text-align:right;color:#8B6F47">'+pf(s.base_med)+' · '+(s.base_win*100).toFixed(0)+'%</td>'+
      '<td style="text-align:right;font-weight:700;color:'+c(edge)+'">'+pf(edge)+'</td></tr>';
  }});
  tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr>'+
    '<th class="lft">Horizon</th><th>Matches</th><th>Median</th><th>Mean</th><th>Win%</th>'+
    '<th>25th / 75th</th><th>Baseline</th><th>Edge</th></tr></thead><tbody>'+rows+'</tbody></table>';
  const ks=['f5','f10','f21'], xl=['5d','10d','21d'];
  const cond=ks.map(k=>r[k]?r[k].med*100:null), bas=ks.map(k=>r[k]?r[k].base_med*100:null);
  Plotly.react('fwdchart',[
    {{x:xl,y:cond,type:'bar',name:'This setup (median)',marker:{{color:HACC}},
      text:cond.map(v=>v==null?'':v.toFixed(1)+'%'),textposition:'outside'}},
    {{x:xl,y:bas,type:'bar',name:'Baseline (median)',marker:{{color:'#C9BBA4'}}}}
  ],{{height:330,margin:{{l:50,r:16,t:30,b:30}},barmode:'group',
     paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
     legend:{{orientation:'h',y:1.16,x:0}},
     yaxis:{{title:'Median fwd return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
     xaxis:{{gridcolor:'#E8D5B0'}}}},{{displayModeBar:false,responsive:true}});
}}
let SMA=21, SBKT='lo5';
function setSMA(m,btn){{SMA=m;document.querySelectorAll('.smabtn').forEach(b=>b.classList.remove('smaon'));btn.classList.add('smaon');drawSnap();}}
function setBkt(b,btn){{SBKT=b;document.querySelectorAll('.sbktbtn').forEach(x=>x.classList.remove('sbkton'));btn.classList.add('sbkton');drawSnap();}}
const BKTLBL={{lo1:'bottom 1% (most oversold)',lo5:'bottom 5% (oversold)',lo10:'bottom 10%',hi90:'top 10%',hi95:'top 5% (overbought)',hi99:'top 1% (most overbought)'}};
function drawSnap(){{
  const sel=document.getElementById('ssel');
  if(!sel.dataset.init){{ if(SNAP['QQQ']) sel.value='QQQ'; sel.dataset.init='1'; }}
  const key=sel.value, rec=SNAP[key]&&SNAP[key][''+SMA];
  const ban=document.getElementById('snap-banner'), tbl=document.getElementById('snap-table');
  if(!rec){{ban.innerHTML='No data for this asset/MA.';tbl.innerHTML='';Plotly.purge('snapchart');return;}}
  const pct=rec.cur_pct, dist=rec.cur_dist;
  const inLo=pct<=10, inHi=pct>=90;
  const zoneTxt = inLo? '<span style="color:#00875A;font-weight:700">in the oversold extreme zone — snapback-up setup</span>'
                 : inHi? '<span style="color:#C0392B;font-weight:700">in the overbought extreme zone — snapback-down setup</span>'
                 : '<span style="color:#8B6F47">mid-range — not currently at an extreme</span>';
  ban.innerHTML='<div style="font-size:13px;line-height:1.6"><b>'+key+'</b>: price is currently <b style="color:'+(dist>=0?'#00875A':'#C0392B')+'">'+(dist>=0?'+':'')+dist+'%</b> from its '+SMA+'d MA — the <b>'+pct.toFixed(0)+'th percentile</b> of its history since 2008. '+zoneTxt+'.</div>'+
    '<div style="font-size:12px;color:#8B6F47;margin-top:4px">Showing forward returns from days in the <b>'+BKTLBL[SBKT]+'</b> of '+SMA+'d-MA distance.</div>';
  const bk=rec.buckets[SBKT], base=rec.base;
  let rows='';
  [['f5','5 days'],['f10','10 days'],['f21','21 days']].forEach(([k,lbl])=>{{
    const s=bk[k], b=base[k]; if(!s) return;
    const edge=(s.med!=null&&b.med!=null)?(s.med-b.med):null;
    const lowN=s.n<20; const c=v=>v==null?'#6B778C':(v>0?'#00875A':'#C0392B');
    rows+='<tr><td><b>'+lbl+'</b></td>'+
      '<td style="text-align:right'+(lowN?';color:#C0392B':'')+'">'+s.n+(lowN?' ⚠':'')+'</td>'+
      '<td style="text-align:right;font-weight:700;color:'+c(s.med)+'">'+(s.med==null?'—':(s.med>0?'+':'')+s.med+'%')+'</td>'+
      '<td style="text-align:right">'+(s.win==null?'—':s.win+'%')+'</td>'+
      '<td style="text-align:right;color:#8B6F47">'+(s.p25==null?'—':s.p25+'%')+' / '+(s.p75==null?'—':s.p75+'%')+'</td>'+
      '<td style="text-align:right;color:#8B6F47">'+(b.med>0?'+':'')+b.med+'% · '+b.win+'%</td>'+
      '<td style="text-align:right;font-weight:700;color:'+c(edge)+'">'+(edge==null?'—':(edge>0?'+':'')+edge.toFixed(2)+'%')+'</td></tr>';
  }});
  tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Horizon</th><th>Matches</th><th>Median</th><th>Win%</th><th>25th / 75th</th><th>Baseline</th><th>Edge</th></tr></thead><tbody>'+rows+'</tbody></table>';
  const ks=['f5','f10','f21'], xl=['5d','10d','21d'];
  const cond=ks.map(k=>bk[k]?bk[k].med:null), bas=ks.map(k=>base[k]?base[k].med:null);
  const dir = SBKT.startsWith('lo')?'#00875A':'#C0392B';
  Plotly.react('snapchart',[
    {{x:xl,y:cond,type:'bar',name:'At this extreme (median)',marker:{{color:dir}},
      text:cond.map(v=>v==null?'':(v>0?'+':'')+v+'%'),textposition:'outside'}},
    {{x:xl,y:bas,type:'bar',name:'Baseline (median)',marker:{{color:'#C9BBA4'}}}}
  ],{{height:330,margin:{{l:50,r:16,t:30,b:30}},barmode:'group',
     paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
     legend:{{orientation:'h',y:1.16,x:0}},
     yaxis:{{title:'Median fwd return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
     xaxis:{{gridcolor:'#E8D5B0'}}}},{{displayModeBar:false,responsive:true}});
}}
// ── Alignment Cross (21d re-cross into an aligned longer trend) ───────────────
function setXC(s,btn){{XCSIDE=s;document.querySelectorAll('.xcbtn').forEach(b=>b.classList.remove('xcon'));if(btn)btn.classList.add('xcon');drawXC();}}
function drawXC(){{
  const sel=document.getElementById('xsel');
  if(!sel.dataset.init){{ if(XCROSS['QQQ']) sel.value='QQQ'; sel.dataset.init='1'; }}
  const key=sel.value, rec=XCROSS[key];
  const ban=document.getElementById('xc-banner'), tbl=document.getElementById('xc-table');
  const box=document.getElementById('xcchart'), msg=document.getElementById('xcmsg');
  if(!rec){{ban.innerHTML='No data.';tbl.innerHTML='';Plotly.purge('xcchart');box.style.display='none';msg.style.display='block';msg.textContent='No alignment-cross data for this asset.';return;}}
  let side=XCSIDE; if(side==null) side=(rec.live&&rec.live.side)?rec.live.side:'up';
  document.querySelectorAll('.xcbtn').forEach(b=>b.classList.toggle('xcon',b.dataset.x===side));
  const r=rec[side], base=rec.base, live=rec.live;
  const dirLabel=side==='up'?'bullish reclaim':'bearish loss', col=side==='up'?'#00875A':'#C0392B';
  let bhtml='<div style="font-size:13px;line-height:1.6"><b>'+key+'</b> — '+dirLabel+' setup: ';
  if(live&&live.side===side&&live.state==='crossed'){{
    bhtml+='<b style="color:'+col+'">● LIVE — just crossed '+live.since+' session'+(live.since===1?'':'s')+' ago</b>. The bold steel-blue line below is this live trade’s path so far, laid over the historical analogs.';
  }} else if(live&&live.side===side&&live.state==='primed'){{
    bhtml+='<b style="color:'+col+'">● PRIMED</b> — '+(side==='up'?'price is below the 21d but above the 65/130/200d':'price is above the 21d but below the 65/130/200d')+' right now. A close back '+(side==='up'?'above':'below')+' the 21-day would trigger the cross.';
  }} else {{ bhtml+='not currently set up in this direction.'; }}
  bhtml+='</div><div style="font-size:12px;color:#8B6F47;margin-top:4px"><b>'+r.n+'</b> completed historical crosses (of '+r.n_total+' ever) measured over the next '+FSPDAYS+' sessions.</div>';
  ban.innerHTML=bhtml;
  if(!r.stats||!r.stats.f5){{ tbl.innerHTML=''; }} else {{
    let rows='';
    [['f5','5 days'],['f10','10 days'],['f21','21 days']].forEach(([k,lbl])=>{{
      const s=r.stats[k], b=base[k]; if(!s) return;
      const edge=(s.med!=null&&b.med!=null)?(s.med-b.med):null, lowN=s.n<20, c=v=>v==null?'#6B778C':(v>0?'#00875A':'#C0392B');
      rows+='<tr><td><b>'+lbl+'</b></td>'+
        '<td style="text-align:right'+(lowN?';color:#C0392B':'')+'">'+s.n+(lowN?' ⚠':'')+'</td>'+
        '<td style="text-align:right;font-weight:700;color:'+c(s.med)+'">'+(s.med==null?'—':(s.med>0?'+':'')+s.med+'%')+'</td>'+
        '<td style="text-align:right">'+(s.win==null?'—':s.win+'%')+'</td>'+
        '<td style="text-align:right;color:#8B6F47">'+(s.p25==null?'—':s.p25+'%')+' / '+(s.p75==null?'—':s.p75+'%')+'</td>'+
        '<td style="text-align:right;color:#8B6F47">'+(b.med>0?'+':'')+b.med+'% · '+b.win+'%</td>'+
        '<td style="text-align:right;font-weight:700;color:'+c(edge)+'">'+(edge==null?'—':(edge>0?'+':'')+edge.toFixed(2)+'%')+'</td></tr>';
    }});
    tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Horizon</th><th>Crosses</th><th>Median</th><th>Win%</th><th>25th / 75th</th><th>Baseline</th><th>Edge</th></tr></thead><tbody>'+rows+'</tbody></table>';
  }}
  if(!r.n||!r.med.length){{ Plotly.purge('xcchart');box.style.display='none';msg.style.display='block';msg.textContent='No completed '+dirLabel+' crosses for this asset (need '+FSPDAYS+' sessions of follow-through).';return;}}
  msg.style.display='none';box.style.display='';
  const xs=r.med.map((_,i)=>i), traces=[];
  r.strands.forEach(s=>{{const up=s[s.length-1]>=0;traces.push({{x:xs,y:s,type:'scatter',mode:'lines',line:{{color:up?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.8}},hoverinfo:'skip',showlegend:false}});}});
  traces.push({{x:xs.concat(xs.slice().reverse()),y:r.p75.concat(r.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  traces.push({{x:xs,y:r.med,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'day %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  const me=r.med[r.med.length-1];
  traces.push({{x:[xs[xs.length-1]],y:[me],type:'scatter',mode:'markers+text',marker:{{color:'#2C1A0A',size:8}},text:['  median '+(me>=0?'+':'')+me+'%'],textposition:'middle right',textfont:{{size:11,color:'#2C1A0A'}},hoverinfo:'skip',showlegend:false}});
  if(live&&live.side===side&&live.state==='crossed'&&live.path&&live.path.length){{
    const lx=live.path.map((_,i)=>i);
    traces.push({{x:lx,y:live.path,type:'scatter',mode:'lines',line:{{color:HACC,width:3.4}},hovertemplate:'live day %{{x}}: %{{y}}%<extra></extra>',showlegend:false}});
    traces.push({{x:[lx[lx.length-1]],y:[live.path[live.path.length-1]],type:'scatter',mode:'markers+text',marker:{{color:HACC,size:13,symbol:'star',line:{{color:'#fff',width:1}}}},text:['  live'],textposition:'middle right',textfont:{{size:11,color:HACC}},hoverinfo:'skip',showlegend:false}});
  }}
  const zlab=side==='up'?'bullish 21d reclaim (trend intact above)':'bearish 21d loss (trend intact below)';
  Plotly.react('xcchart',traces,{{
    height:430,margin:{{l:54,r:74,t:52,b:44}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:key+' — forward returns after a '+zlab+' · n='+r.n,font:{{size:13.5}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,FSPDAYS],zeroline:false}},
    yaxis:{{title:'Return from cross day (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    showlegend:false,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]
  }},{{displayModeBar:false,responsive:true}});
}}
// ── Fresh Crosses screener (universe-wide, last two sessions) ─────────────────
function setFR(f,btn){{FRF=f;document.querySelectorAll('.frbtn').forEach(b=>b.classList.remove('fron'));if(btn)btn.classList.add('fron');drawFresh();}}
function openXC(t,side){{
  const sel=document.getElementById('xsel'); if(!sel) return;
  if(![...sel.options].some(o=>o.value===t)) return;
  sel.value=t; sel.dataset.init='1'; XCSIDE=side||null;
  document.querySelectorAll('.aq-section').forEach(s=>s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b=>b.classList.remove('aq-tab-active'));
  document.getElementById('sec-xcross').classList.add('aq-section-active');
  const xb=[...document.querySelectorAll('.aq-tab')].find(b=>(b.getAttribute('onclick')||'').indexOf("'xcross'")>=0);
  if(xb) xb.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
  drawXC();
  window.scrollTo({{top:0,behavior:'smooth'}});
}}
function drawFresh(){{
  let rows=FRESH.slice();
  if(FRF==='up') rows=rows.filter(r=>r.dir==='up');
  else if(FRF==='dn') rows=rows.filter(r=>r.dir==='dn');
  else if(FRF==='aligned') rows=rows.filter(r=>r.aligned);
  const nUp=FRESH.filter(r=>r.dir==='up').length, nDn=FRESH.filter(r=>r.dir==='dn').length, nAl=FRESH.filter(r=>r.aligned).length;
  document.getElementById('fresh-summary').innerHTML='<b>'+FRESH.length+'</b> names crossed their 21-day MA in the last two sessions — <b style="color:#00875A">'+nUp+' up</b>, <b style="color:#C0392B">'+nDn+' down</b>; <b style="color:#B8860B">'+nAl+' trend-aligned ★</b>. Showing <b>'+rows.length+'</b>.';
  let body='';
  rows.forEach(r=>{{
    const dir=r.dir==='up'?'<span style="color:#00875A;font-weight:700">⬆ Above</span>':'<span style="color:#C0392B;font-weight:700">⬇ Below</span>';
    const when=r.since===1?'Yesterday':'2 days ago';
    const al=r.aligned?'<span style="color:#B8860B">★</span>':'<span style="color:#C8B79A">–</span>';
    const med=(r.med21==null)?'—':((r.med21>0?'+':'')+r.med21+'%');
    const medc=(r.med21==null)?'#8B6F47':(r.med21>0?'#00875A':'#C0392B');
    body+='<tr style="cursor:pointer" onclick="openXC(\\''+r.t+'\\',\\''+r.dir+'\\')" title="Open '+r.t+' cross study">'+
      '<td><b>'+r.t+'</b></td><td style="color:#8B6F47">'+r.g+'</td><td>'+dir+'</td><td>'+when+'</td>'+
      '<td style="text-align:center">'+al+'</td>'+
      '<td style="text-align:right">'+(r.d21>=0?'+':'')+r.d21+'%</td>'+
      '<td style="text-align:right">'+(r.d200==null?'—':(r.d200>=0?'+':'')+r.d200+'%')+'</td>'+
      '<td style="text-align:right;font-weight:700;color:'+medc+'">'+med+'</td></tr>';
  }});
  if(!body) body='<tr><td colspan="8" style="text-align:center;color:#8B6F47;padding:20px">No crosses match this filter.</td></tr>';
  document.getElementById('fresh-table').innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr>'+
    '<th class="lft">Ticker</th><th class="lft">Type</th><th class="lft">Direction</th><th class="lft">When</th>'+
    '<th>Aligned</th><th>21d dist</th><th>200d dist</th><th>Hist 21d med</th></tr></thead><tbody>'+body+'</tbody></table>';
}}
// ── Threshold Lab (client-side breach study, single names) ───────────────────
function setAM(m,b){{ASKMA=m;document.querySelectorAll('.askmabtn').forEach(x=>x.classList.remove('smaon'));b.classList.add('smaon');drawAsk();}}
function setAD(d,b){{ASKDIR=d;document.querySelectorAll('.askdirbtn').forEach(x=>x.classList.remove('smaon'));b.classList.add('smaon');drawAsk();}}
function _maDist(cs,m){{const d=new Array(cs.length).fill(null);let s=0;for(let i=0;i<cs.length;i++){{s+=cs[i];if(i>=m)s-=cs[i-m];if(i>=m-1)d[i]=cs[i]/(s/m)-1;}}return d;}}
function _sma(cs,m){{const a=new Array(cs.length).fill(null);let s=0;for(let i=0;i<cs.length;i++){{s+=cs[i];if(i>=m)s-=cs[i-m];if(i>=m-1)a[i]=s/m;}}return a;}}
function _med(a){{if(!a.length)return null;const b=a.slice().sort((x,y)=>x-y),n=b.length;return n%2?b[(n-1)/2]:(b[n/2-1]+b[n/2])/2;}}
function _pctl(a,p){{if(!a.length)return null;const b=a.slice().sort((x,y)=>x-y),i=(b.length-1)*p/100,lo=Math.floor(i),hi=Math.ceil(i);return lo===hi?b[lo]:b[lo]+(b[hi]-b[lo])*(i-lo);}}
function _dl(name,txt){{const b=new Blob([txt],{{type:'text/csv'}}),u=URL.createObjectURL(b),a=document.createElement('a');a.href=u;a.download=name;a.click();URL.revokeObjectURL(u);}}
function exportAsk(){{
  if(!LASTASK||!LASTASK.rows.length){{alert('Run a query with at least one breach first.');return;}}
  let csv='breach_date,dist_at_breach_pct,'+Array.from({{length:30}},(_,k)=>'fwd_'+(k+1)).join(',')+'\\n';
  LASTASK.rows.forEach(r=>{{csv+=r.date+','+r.dist+','+r.path.slice(1).map(x=>x.toFixed(3)).join(',')+'\\n';}});
  _dl(LASTASK.name+'.csv',csv);
}}
function drawAsk(){{
  const key=document.getElementById('asksel').value, rc=RC[key];
  const box=document.getElementById('askchart'), msg=document.getElementById('askmsg');
  const ban=document.getElementById('ask-banner'), tbl=document.getElementById('ask-table');
  if(!rc){{ban.innerHTML='No daily data for this asset.';tbl.innerHTML='';Plotly.purge('askchart');return;}}
  const cs=[],di=[]; for(let i=0;i<rc.length;i++){{if(rc[i]!=null){{cs.push(rc[i]);di.push(i);}}}}
  const dist=_maDist(cs,ASKMA);
  const mag=Math.abs(parseFloat(document.getElementById('asklvl').value)||0);
  const L=ASKDIR==='above'? mag/100 : -mag/100;
  const since=document.getElementById('asksince').value+'-01-01', H=30;
  const lvlTxt=(ASKDIR==='above'?'+':'−')+mag+'%';
  const reg=document.getElementById('askreg').value;
  const sma200=reg==='any'?null:_sma(cs,200), d200=reg==='any'?null:_maDist(cs,200);
  const br=[];
  for(let i=1;i<cs.length;i++){{
    if(dist[i]==null||dist[i-1]==null) continue;
    if(DATES[di[i]]<since) continue;
    if(!(ASKDIR==='above'? (dist[i-1]<L&&dist[i]>=L) : (dist[i-1]>L&&dist[i]<=L))) continue;
    if(reg!=='any'){{
      if(i<220||d200[i]==null||sma200[i-20]==null) continue;
      const upT=d200[i]>0&&sma200[i]>sma200[i-20], dnT=d200[i]<0&&sma200[i]<sma200[i-20];
      if((reg==='up'&&!upT)||(reg==='down'&&!dnT)) continue;
    }}
    br.push(i);
  }}
  const curD=dist[dist.length-1], curTxt=(curD==null?'—':(curD>=0?'+':'')+(curD*100).toFixed(1)+'%');
  if(!br.length){{
    Plotly.purge('askchart');box.style.display='none';msg.style.display='block';
    msg.innerHTML='No sessions where <b>'+key+'</b> distance from the '+ASKMA+'d MA breached <b>'+lvlTxt+'</b> since '+since.slice(0,4)+(reg!=='any'?' in this regime':'')+'.<br>Current reading: <b>'+curTxt+'</b> — try a smaller level, the other direction, or "Any" regime.';
    ban.innerHTML='';tbl.innerHTML='';LASTASK=null;return;
  }}
  msg.style.display='none';box.style.display='';
  const byDay=Array.from({{length:H+1}},()=>[]), strands=[], rows=[]; let live=null;
  br.forEach(i=>{{
    const path=[0]; byDay[0].push(0);
    for(let k=1;k<=H;k++){{ if(i+k<cs.length){{const rr=(cs[i+k]/cs[i]-1)*100;path.push(rr);byDay[k].push(rr);}} else break; }}
    strands.push(path);
    rows.push({{date:DATES[di[i]], dist:(dist[i]*100).toFixed(2), path:path}});
    if(i+H>cs.length-1) live={{path:path}};
  }});
  LASTASK={{name:(key+'_'+ASKMA+'dMA_'+lvlTxt+'_since'+since.slice(0,4)).replace(/[^A-Za-z0-9_.+-]/g,'_'), rows:rows}};
  const xs=[...Array(H+1).keys()];
  const medA=xs.map(k=>{{const v=_med(byDay[k]);return v==null?null:+v.toFixed(2);}});
  const p25=xs.map(k=>{{const v=_pctl(byDay[k],25);return v==null?null:+v.toFixed(2);}});
  const p75=xs.map(k=>{{const v=_pctl(byDay[k],75);return v==null?null:+v.toFixed(2);}});
  let sd=strands; if(sd.length>40){{sd=[];for(let j=0;j<40;j++)sd.push(strands[Math.round(j*(strands.length-1)/39)]);}}
  const tr=[];
  sd.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.15)':'rgba(192,57,43,0.15)',width:0.8}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:p75.concat(p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:medA,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  const me=medA[medA.length-1];
  tr.push({{x:[H],y:[me],type:'scatter',mode:'markers+text',marker:{{color:'#2C1A0A',size:8}},text:['  median '+(me>=0?'+':'')+me+'%'],textposition:'middle right',textfont:{{size:11,color:'#2C1A0A'}},hoverinfo:'skip',showlegend:false}});
  if(live) tr.push({{x:xs.slice(0,live.path.length),y:live.path,type:'scatter',mode:'lines',line:{{color:HACC,width:3}},hovertemplate:'live %{{x}}: %{{y}}%<extra></extra>',showlegend:false}});
  Plotly.react('askchart',tr,{{height:430,margin:{{l:56,r:72,t:50,b:44}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:key+' — forward returns after distance from '+ASKMA+'d MA breaches '+lvlTxt+' · n='+br.length+' since '+since.slice(0,4),font:{{size:13}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,H],zeroline:false}},
    yaxis:{{title:'Return from breach (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},showlegend:false,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]
  }},{{displayModeBar:false,responsive:true}});
  const HS=[5,10,21,30]; let rows2='';
  HS.forEach(h=>{{
    const arr=byDay[h]; if(!arr.length) return;
    const m2=_med(arr),w=arr.filter(x=>x>0).length/arr.length*100,lo=_pctl(arr,25),hi=_pctl(arr,75);
    const c=v=>v==null?'#6B778C':(v>0?'#00875A':'#C0392B');
    rows2+='<tr><td><b>'+h+' sessions</b></td><td style="text-align:right">'+arr.length+'</td>'+
      '<td style="text-align:right;font-weight:700;color:'+c(m2)+'">'+(m2>0?'+':'')+m2.toFixed(2)+'%</td>'+
      '<td style="text-align:right">'+w.toFixed(0)+'%</td>'+
      '<td style="text-align:right;color:#8B6F47">'+lo.toFixed(2)+'% / '+hi.toFixed(2)+'%</td></tr>';
  }});
  tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Horizon</th><th>Breaches w/ data</th><th>Median</th><th>Win%</th><th>25th / 75th</th></tr></thead><tbody>'+rows2+'</tbody></table>';
  const m30=_med(byDay[30]), w30=byDay[30].length?byDay[30].filter(x=>x>0).length/byDay[30].length*100:null;
  ban.innerHTML='<div style="font-size:13px;line-height:1.6"><b>'+key+'</b> — distance from the '+ASKMA+'d MA breached <b>'+lvlTxt+'</b> <b>'+br.length+'</b> time'+(br.length===1?'':'s')+' since '+since.slice(0,4)+(reg!=='any'?(' ('+(reg==='up'?'uptrend only':'downtrend only')+')'):'')+
    (m30!=null?('. Median return by session 30: <b style="color:'+(m30>0?'#00875A':'#C0392B')+'">'+(m30>0?'+':'')+m30.toFixed(2)+'%</b> (win '+w30.toFixed(0)+'%).'):'.')+'</div>'+
    '<div style="font-size:12px;color:#8B6F47;margin-top:4px">Current distance from the '+ASKMA+'d MA: <b>'+curTxt+'</b>'+(live?' · indigo line = most recent breach, still developing.':'')+'</div>';
}}
function show(id,btn){{
  document.querySelectorAll('.aq-section').forEach(s=>s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b=>b.classList.remove('aq-tab-active'));
  document.getElementById('sec-'+id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
  if(id==='history') drawHist();
  if(id==='forward') drawFwd();
  if(id==='snapback') drawSnap();
  if(id==='xcross') drawXC();
  if(id==='fresh') drawFresh();
  if(id==='ask') drawAsk();
}}
// jump straight to the Stretch-History chart for a clicked ticker (and MA, if given)
function openHist(ticker,ma,zone){{
  const sel=document.getElementById('hsel'); if(!sel) return;
  if(![...sel.options].some(o=>o.value===ticker)){{ return; }}   // no embedded history for this name
  sel.value=ticker;
  if(ma){{HMA=ma;document.querySelectorAll('.hmabtn').forEach(b=>b.classList.toggle('hmaon',+b.dataset.m===ma));}}
  document.querySelectorAll('.aq-section').forEach(s=>s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b=>b.classList.remove('aq-tab-active'));
  document.getElementById('sec-history').classList.add('aq-section-active');
  const hb=[...document.querySelectorAll('.aq-tab')].find(b=>(b.getAttribute('onclick')||'').indexOf("'history'")>=0);
  if(hb) hb.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
  drawHist();
  window.scrollTo({{top:0,behavior:'smooth'}});
}}
// let clicking a cell in the index heat-map open that index's stretch history too
window.addEventListener('load',function(){{
  setTimeout(function(){{
    const gd=document.querySelector('#sec-overview .js-plotly-plot');
    if(gd&&gd.on){{ gd.on('plotly_click',function(d){{
      const p=d.points&&d.points[0]; if(!p) return;
      const code=(''+p.y).split(' · ')[0].trim(); const ma=parseInt(''+p.x);
      if(code&&ma) openHist(code,ma);
    }}); }}
  }},500);
}});
function sortT(th){{
  const tbl=th.closest('table'), tb=tbl.tBodies[0], c=+th.dataset.c;
  const asc = th.dataset.asc==='1' ? false : true; th.dataset.asc=asc?'1':'0';
  const rows=[...tb.rows];
  rows.sort((a,b)=>{{
    const av=c===0?a.cells[0].innerText.trim():parseFloat(a.cells[c].dataset.v);
    const bv=c===0?b.cells[0].innerText.trim():parseFloat(b.cells[c].dataset.v);
    if(c===0) return asc? av.localeCompare(bv): bv.localeCompare(av);
    return asc? av-bv : bv-av;
  }});
  rows.forEach(r=>tb.appendChild(r));
}}
// deep-link from the Trigger Portal: ?t=TICKER opens the Threshold Lab on that name
(function(){{
  const t=new URLSearchParams(location.search).get('t'); if(!t) return;
  const sel=document.getElementById('asksel'); if(!sel||![...sel.options].some(o=>o.value===t)) return;
  sel.value=t;
  const b=[...document.querySelectorAll('.aq-tab')].find(x=>(x.getAttribute('onclick')||'').indexOf("'ask'")>=0);
  if(b) show('ask',b);
}})();
</script>
</body></html>"""

out = WEB / "ma_stretch.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)")
print(f"SPX vs200d {dpct(spx['d200'])} Zc {zf(spx['zc'])} | stocks>200d {stk_breadth[200]:.0f}% | "
      f"most up {top_up[0][0]} Z{zf(top_up[0][1]['zc'])} | most down {top_down[0][0]} Z{zf(top_down[0][1]['zc'])}")
