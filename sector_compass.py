"""
Sector Compass
==============
The MA-stretch lens applied to the advisor's real toolkit: the 11 GICS sectors,
key sub-sectors/industries, factor/style tilts, and fixed income. For each ETF:
distance from its 21/65/200-day trend, where it sits in its own 2023-window
stretch distribution, and the forward-return read from that location — rolled
into a plain-English tilt verdict (add / trim / trend).

Output: web/sector_compass.html  +  web/data/sector_compass.json (for the advisor Compass)
"""
import sys, json
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
WEB = Path(__file__).parent / "web"; (WEB / "data").mkdir(parents=True, exist_ok=True)
ACCENT = "#2D6A9F"
START = pd.Timestamp("2023-01-01")

# ── the lattice: ETF → (name, category) ──────────────────────────────────────
LAT = [
 ("XLK","Technology","Sector"),("XLF","Financials","Sector"),("XLE","Energy","Sector"),
 ("XLV","Health Care","Sector"),("XLI","Industrials","Sector"),("XLY","Cons. Discretionary","Sector"),
 ("XLP","Cons. Staples","Sector"),("XLU","Utilities","Sector"),("XLB","Materials","Sector"),
 ("XLRE","Real Estate","Sector"),("XLC","Comm. Services","Sector"),
 ("SMH","Semiconductors","Industry"),("IGV","Software","Industry"),("SKYY","Cloud Computing","Industry"),
 ("CIBR","Cybersecurity","Industry"),("FINX","Fintech","Industry"),
 ("KRE","Regional Banks","Industry"),("KBE","Banks","Industry"),("KBWB","Banks (KBW)","Industry"),
 ("KIE","Insurance","Industry"),("IAI","Broker-Dealers","Industry"),
 ("IBB","Biotech","Industry"),("XBI","Biotech (eq-wt)","Industry"),("XPH","Pharmaceuticals","Industry"),
 ("IHI","Medical Devices","Industry"),("IHF","Health Providers","Industry"),
 ("XOP","Oil & Gas E&P","Industry"),("OIH","Oil Services","Industry"),("FCG","Natural Gas","Industry"),
 ("AMLP","Midstream / MLPs","Industry"),
 ("GDX","Gold Miners","Industry"),("XME","Metals & Mining","Industry"),("COPX","Copper Miners","Industry"),
 ("SIL","Silver Miners","Industry"),("WOOD","Timber","Industry"),
 ("XHB","Homebuilders","Industry"),("XRT","Retail","Industry"),("IBUY","Online Retail","Industry"),
 ("ITA","Aerospace & Defense","Industry"),("PAVE","Infrastructure","Industry"),("IYT","Transports","Industry"),
 ("JETS","Airlines","Industry"),("REZ","Residential REITs","Industry"),
 ("TAN","Solar","Thematic"),("URA","Uranium","Thematic"),("ICLN","Clean Energy","Thematic"),
 ("LIT","Lithium / Battery","Thematic"),("MOO","Agribusiness","Thematic"),
 ("BOTZ","Robotics & AI","Thematic"),("ARKK","Disruptive Innovation","Thematic"),
 ("RSP","S&P Equal-Weight","Factor / Style"),("IWF","Large Growth","Factor / Style"),
 ("IWD","Large Value","Factor / Style"),("IWM","Small-Cap","Factor / Style"),("MDY","Mid-Cap","Factor / Style"),
 ("MTUM","Momentum","Factor / Style"),("QUAL","Quality","Factor / Style"),("USMV","Min-Volatility","Factor / Style"),
 ("SCHD","Dividend","Factor / Style"),
 ("TLT","20+yr Treasuries","Fixed Income"),("IEF","7-10yr Treasuries","Fixed Income"),
 ("SHY","1-3yr Treasuries","Fixed Income"),("LQD","Inv-Grade Credit","Fixed Income"),
 ("HYG","High Yield","Fixed Income"),("MUB","Municipals","Fixed Income"),("TIP","TIPS","Fixed Income"),
 ("EMB","EM Bonds","Fixed Income"),
 ("VLUE","Value Factor","Factor / Style"),("SIZE","Size Factor","Factor / Style"),
 ("EFA","Developed ex-US","Thematic"),("EEM","Emerging Markets","Thematic"),("EWJ","Japan","Thematic"),
 ("FXI","China Large-Cap","Thematic"),("INDA","India","Thematic"),
 ("GLD","Gold","Thematic"),("SLV","Silver","Thematic"),("DBC","Broad Commodities","Thematic"),
 ("USO","Crude Oil","Thematic"),("UNG","Natural Gas","Thematic"),("DBA","Agriculture","Thematic"),
]
CATS = ["Sector", "Industry", "Factor / Style", "Thematic", "Fixed Income"]
tickers = [t for t, _, _ in LAT]

RATIO_LEGS = ["SPHB", "SPLV", "SPYV", "SPMO", "IJR", "QQQ", "QQQE", "DRAM"]   # ratio-spread legs not already in LAT (SPY is the benchmark, added below)
print(f"Sector Compass: fetching {len(tickers)} ETFs + SPY benchmark + ratio legs...")
raw = yf.download(tickers + ["SPY"] + RATIO_LEGS, start="2008-01-01", progress=False, auto_adjust=True)["Close"]
if isinstance(raw, pd.Series): raw = raw.to_frame()

def read(close):
    close = close.dropna()
    if len(close) < 300: return None
    sma = {m: close.rolling(m).mean() for m in (21, 65, 200)}
    dist = {m: (close / sma[m] - 1.0) for m in (21, 65, 200)}
    d200 = dist[200].dropna(); w = d200[d200.index >= START]
    if len(w) < 150: return None
    cur = float(w.iloc[-1]); pct = float((w.values <= cur).mean() * 100)
    cv = close.values; N = len(cv)
    widx = np.array([close.index.get_loc(t) for t in w.index]); wv = w.values
    if pct <= 25:   mask = wv <= np.percentile(wv, 25); zone = "lo"
    elif pct >= 75: mask = wv >= np.percentile(wv, 75); zone = "hi"
    else:           mask = (wv > np.percentile(wv, 25)) & (wv < np.percentile(wv, 75)); zone = "mid"
    sel = widx[mask]; sel = sel[sel < N - 22]
    fr = np.array([cv[i + 21] / cv[i] - 1 for i in sel if i + 21 < N])
    fwd_med = round(float(np.median(fr)) * 100, 1) if len(fr) else None
    fwd_win = round(float((fr > 0).mean()) * 100, 0) if len(fr) else None
    # verdict
    if pct <= 25:
        if fwd_med is not None and fwd_med > 0 and (fwd_win or 0) >= 55:
            v, tone = "Oversold · reversion setup", "add"
        else:
            v, tone = "Below trend · soft", "weak"
    elif pct >= 75:
        if fwd_med is not None and fwd_med < 0:
            v, tone = "Extended · vulnerable", "trim"
        else:
            v, tone = "Strong · trending", "strong"
    else:
        v, tone = "On trend", "neutral"
    last = float(cv[-1])
    rr = {str(w): (round((last / float(cv[-1 - w]) - 1) * 100, 1) if N > w else None)
          for w in (5, 15, 21, 65, 200, 500)}      # trailing % return over each window (click-panel)
    cyc = {k: (round((last / float(cv[-1 - d]) - 1) * 100, 1) if N > d else None)
           for k, d in (("w4", 20), ("w13", 65), ("w26", 130))}   # 4 / 13 / 26-week cycle returns (rotation)
    return dict(d200=round(cur * 100, 1), d65=round(float(dist[65].iloc[-1]) * 100, 1),
                d21=round(float(dist[21].iloc[-1]) * 100, 1), pct=round(pct, 0),
                fwd_med=fwd_med, fwd_win=fwd_win, zone=zone, verdict=v, tone=tone, rr=rr, cyc=cyc)

ROWS = []
for t, name, cat in LAT:
    if t not in raw.columns:
        continue
    r = read(raw[t])
    if r:
        r.update(t=t, name=name, cat=cat)
        ROWS.append(r)
print(f"  computed {len(ROWS)} / {len(LAT)}")

# ── Relative Rotation Graph — benchmark-relative RS-Ratio / RS-Momentum with a tail ──
# RS-Ratio (X)   = relative price vs SPY, normalized against its own 26-week mean (100 = on trend)
# RS-Momentum(Y) = the 4-week momentum of that RS-Ratio (100 = steady)
# tail samples the (ratio, momentum) pair at 26 / 13 / 4 / 1 weeks ago and now → the rotation path
def _rrg_tail(close, ratio_win=130, mom_win=20, lags=(130, 65, 20, 5, 0), min_len=320):
    if "SPY" not in raw.columns: return None
    rel = (close.dropna() / raw["SPY"]).dropna()
    if len(rel) < min_len: return None
    rsr = 100.0 * rel / rel.rolling(ratio_win).mean()          # RS-Ratio, centered ~100
    rsm = 100.0 * rsr / rsr.rolling(mom_win).mean()            # RS-Momentum, centered ~100
    both = pd.concat([rsr, rsm], axis=1).dropna()
    if len(both) <= max(lags): return None
    tail = []
    for lag in lags:                                           # oldest → head
        if len(both) > lag:
            row = both.iloc[-1 - lag]
            tail.append([round(float(row.iloc[0]), 2), round(float(row.iloc[1]), 2)])
    return tail if len(tail) >= 3 else None
# three horizons: tactical (4-wk momentum), 2-quarter (13-wk), 5-quarter (26-wk) — scale the ratio window,
# momentum lookback and tail cadence together so each reads its own duration of sector rotation.
_RRG_H = {
    "rrgspr": dict(ratio_win=65,  mom_win=5,   lags=(25, 20, 15, 10, 5, 0),        min_len=160),   # sprint    · 1-wk momentum,  5-wk tail (1-wk steps)
    "rrg":   dict(ratio_win=130, mom_win=20,  lags=(130, 65, 20, 5, 0),          min_len=320),   # tactical  · 4-wk momentum,  26-wk tail
    "rrg2q": dict(ratio_win=252, mom_win=130, lags=(130, 104, 78, 52, 26, 0),    min_len=560),   # 2-quarter · 26-wk momentum, 26-wk tail (~5-wk steps)
    "rrg5q": dict(ratio_win=504, mom_win=325, lags=(325, 260, 195, 130, 65, 0),  min_len=1250),  # 5-quarter · 65-wk momentum, 65-wk tail (~quarterly steps)
}
_rrg_n = _rrg_5q = 0
for r in ROWS:
    if r["cat"] in ("Sector", "Industry", "Thematic"):
        close = raw[r["t"]]
        for _k, _p in _RRG_H.items():
            _t = _rrg_tail(close, **_p)
            if _t: r[_k] = _t
        if r.get("rrg"): _rrg_n += 1
        if r.get("rrg5q"): _rrg_5q += 1
print(f"  RRG tails computed for {_rrg_n} sectors + sub-sectors (tactical); {_rrg_5q} also have the 5-quarter tail")

# ── rolling-return + rolling ±2σ bands per timeframe (S&P sectors) — the click-to-expand history panel ──
# for each lookback N, the trailing N-day return series since 2021 + a rolling 1-yr ±2σ envelope of that series
def _bands(close):
    close = close.dropna()
    out = {}
    for N in (5, 15, 21, 65, 200, 500):
        ret = (close.pct_change(N) * 100.0).dropna()
        ret = ret[ret.index >= pd.Timestamp("2021-01-01")]
        if len(ret) < 260:
            continue
        rmean = ret.rolling(252, min_periods=60).mean()
        rsd = ret.rolling(252, min_periods=60).std()
        upper = rmean + 2 * rsd; lower = rmean - 2 * rsd
        step = max(1, len(ret) // 120)
        sel = list(range(0, len(ret), step))
        if sel[-1] != len(ret) - 1: sel.append(len(ret) - 1)
        def _pk(sr, i):
            v = sr.iloc[i]; return None if pd.isna(v) else round(float(v), 1)
        xt = []; prev = None
        for j, i in enumerate(sel):
            y = ret.index[i].year
            if y != prev: xt.append([j, str(y)]); prev = y
        z = None
        if not pd.isna(rsd.iloc[-1]) and float(rsd.iloc[-1]) > 0:
            z = round(float((ret.iloc[-1] - rmean.iloc[-1]) / rsd.iloc[-1]), 1)
        out[str(N)] = {"r": [round(float(ret.iloc[i]), 1) for i in sel],
                       "u": [_pk(upper, i) for i in sel], "l": [_pk(lower, i) for i in sel],
                       "xt": xt, "cur": round(float(ret.iloc[-1]), 1), "z": z}
    return out
_bn = 0
for r in ROWS:
    if r["cat"] == "Sector":
        b = _bands(raw[r["t"]])
        if b:
            r["bands"] = b; _bn += 1
print(f"  rolling-return ±2σ bands computed for {_bn} sectors")

# ── data feed for the advisor Compass ────────────────────────────────────────
adds = sorted([r for r in ROWS if r["tone"] == "add"], key=lambda r: r["pct"])
trims = sorted([r for r in ROWS if r["tone"] == "trim"], key=lambda r: -r["pct"])
sectors_only = [r for r in ROWS if r["cat"] == "Sector"]

# ── rotation MAP over 4 / 13 / 26-week cycles — rank each cycle, classify into RRG quadrants ──
rotable = [r for r in ROWS if r["cat"] in ("Industry", "Thematic") and r.get("cyc", {}).get("w13") is not None]
def _pctrank(key):
    vals = np.array([(r["cyc"][key] if r["cyc"][key] is not None else -999.0) for r in rotable], float)
    order = np.argsort(np.argsort(vals))                          # 0..n-1 ascending
    return order / max(1, len(vals) - 1) * 100.0                  # percentile rank 0..100
rk4, rk13, rk26 = _pctrank("w4"), _pctrank("w13"), _pctrank("w26")
for i, r in enumerate(rotable):
    r["rk"] = {"w4": round(float(rk4[i])), "w13": round(float(rk13[i])), "w26": round(float(rk26[i]))}
    trend, mom = rk26[i], rk4[i]                                   # trend = 26-week rank · momentum = 4-week rank
    r["quad"] = ("leading"   if trend >= 50 and mom >= 50 else
                 "improving" if trend <  50 and mom >= 50 else     # rotating IN — turning up
                 "weakening" if trend >= 50 and mom <  50 else     # rotating OUT — rolling over
                 "lagging")
QORD = {"leading": 0, "improving": 1, "weakening": 2, "lagging": 3}
rot_map = sorted(rotable, key=lambda r: (QORD[r["quad"]], -(r["cyc"]["w4"] if r["cyc"]["w4"] is not None else -999)))
def _names(q, n=3): return ", ".join(r["name"] for r in rot_map if r["quad"] == q)[:120] or "—"
rot_read = (f"Leading: {_names('leading')}. Turning up: {_names('improving')}. "
            f"Rolling over: {_names('weakening')}. Lagging: {_names('lagging')}.")
_counts = {q: sum(1 for r in rotable if r["quad"] == q) for q in QORD}
print(f"Rotation quadrants: {_counts}")

# ── Peer-Relative RSI — classical RSI on each member's relative-strength line vs a LEAVE-ONE-OUT basket of its peers ──
# the RS line = member's cumulative return / the peers' basket cumulative return; Wilder RSI at 10 / 21 / 65 + its own 2021→ percentile.
# sectors: basket is cap-weighted by S&P GICS sector weight (the others).  sub-sectors: basket is equal-weighted (the others).
def _wilder_rsi(rs, period):
    delta = rs.diff()
    gain = delta.clip(lower=0.0); loss = (-delta).clip(lower=0.0)
    ag = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    al = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rsi = 100.0 - 100.0 / (1.0 + ag / al)
    rsi = rsi.where(al != 0, 100.0)                          # all-gains window → 100
    rsi = rsi.where(~((ag == 0) & (al == 0)), 50.0)          # flat → 50
    return rsi
def _yearticks(idx, sel):
    xt = []; prev = None
    for j, i in enumerate(sel):
        y = idx[i].year
        if y != prev: xt.append([j, str(y)]); prev = y
    return xt
def _rsi_bundle(close, rX, rB):
    """Returns (summary {period: {v, pct}}, chart {px, r10, r21, r65, xt}) — the current reads plus
    downsampled price + peer-RSI time series since 2021 for the combined multi-pane chart."""
    rs = ((1.0 + rX).cumprod() / (1.0 + rB).cumprod()).dropna()
    if len(rs) < 320: return None
    rsi = {p: _wilder_rsi(rs, p) for p in (10, 21, 65)}
    idx = rsi[65].dropna().index
    idx = idx[idx >= pd.Timestamp("2021-01-01")]
    if len(idx) < 120: return None
    summ = {}
    for p in (10, 21, 65):
        h = rsi[p].reindex(idx).dropna()
        cur = float(rsi[p].dropna().iloc[-1])
        summ[str(p)] = {"v": round(cur), "pct": round(float((h.values <= cur).mean() * 100))}
    px = close.reindex(idx)
    step = max(1, len(idx) // 110)
    sel = list(range(0, len(idx), step))
    if sel[-1] != len(idx) - 1: sel.append(len(idx) - 1)
    _dsr = lambda sr: [round(float(sr.iloc[i])) for i in sel]
    chart = {"px": [round(float(px.iloc[i]), 2) for i in sel],
             "r10": _dsr(rsi[10].reindex(idx)), "r21": _dsr(rsi[21].reindex(idx)),
             "r65": _dsr(rsi[65].reindex(idx)), "xt": _yearticks(idx, sel)}
    return summ, chart
# sectors — cap-weighted leave-one-out basket
# approximate S&P GICS sector weights — the SSGA holdings file no longer populates its Sector column,
# so we keep a stored set (weights drift slowly; update periodically). Used to cap-weight the leave-one-out sector basket.
_SEC_W = {"XLK": 32.0, "XLF": 13.5, "XLV": 10.0, "XLY": 10.5, "XLC": 9.5, "XLI": 8.5,
          "XLP": 5.5, "XLE": 3.2, "XLU": 2.5, "XLRE": 2.2, "XLB": 1.8}
try:
    from spy_weights import fetch_sector_weights
    _fw = fetch_sector_weights()
    _sw = _fw if len(_fw) >= 8 else _SEC_W
    if len(_fw) < 8: print(f"  SSGA sector weights unavailable ({len(_fw)} mapped) → using stored approximate weights")
except Exception as e:
    print(f"  sector-weight fetch failed ({e}) → using stored approximate weights"); _sw = _SEC_W
_sec_tk = [r["t"] for r in sectors_only if r["t"] in raw.columns]
if _sec_tk:
    _rets = raw[_sec_tk].pct_change()
    _w = pd.Series({t: float(_sw.get(t, 0.0)) for t in _sec_tk})
    if _w.sum() <= 0: _w = pd.Series({t: 1.0 for t in _sec_tk})
    _w = _w / _w.sum()
    _tot = (_rets * _w).sum(axis=1)                          # cap-weighted return of ALL sectors
    _rn = 0
    for r in sectors_only:
        t = r["t"]
        if t not in _sec_tk or float(_w[t]) >= 0.999: continue
        basket = (_tot - _w[t] * _rets[t]) / (1.0 - float(_w[t]))   # leave-one-out (the others), renormalized
        res = _rsi_bundle(raw[t], _rets[t], basket)
        if res: r["rsi"], r["chart"] = res; r["rsib"] = "cap"; _rn += 1
    print(f"  peer-relative RSI (cap-weighted) for {_rn} sectors")
# sub-sectors — equal-weighted leave-one-out basket
_sub = [r for r in ROWS if r["cat"] in ("Industry", "Thematic") and r["t"] in raw.columns]
if len(_sub) > 2:
    _stk = [r["t"] for r in _sub]; _sret = raw[_stk].pct_change(); _stot = _sret.sum(axis=1); _n = len(_stk)
    _rn2 = 0
    for r in _sub:
        basket = (_stot - _sret[r["t"]]) / (_n - 1)          # equal-weight of the others
        res = _rsi_bundle(raw[r["t"]], _sret[r["t"]], basket)
        if res: r["rsi"], r["chart"] = res; r["rsib"] = "eq"; _rn2 += 1
    print(f"  peer-relative RSI (equal-weighted) for {_rn2} sub-sectors")

# ── Query Machine export (Brad 2026-10-17: "IHI is stretched in its peer RSI ... can we add something like this?") ──
# web/data/peer_rsi/<T>.json = the member's FULL daily peer-RSI history (10 / 21 / 65) for the Query Machine's peer_rsi condition, plus
# today's Compass read (since-2021 percentile) to show beside the Query Machine's causal one. Same Wilder RSI on the same leave-one-out RS
# line; the basket is renormalised over the peers that EXISTED each day (a fund that had not launched yet is left out, not counted as 0).
try:
    _PE = WEB / "data" / "peer_rsi"; _PE.mkdir(exist_ok=True); _pidx = {}
    def _pexport(r, rX, rB, kind, peers):
        rs = ((1.0 + rX.fillna(0)).cumprod() / (1.0 + rB.fillna(0)).cumprod())[rX.first_valid_index():].dropna()
        if len(rs) < 320: return
        df = pd.DataFrame({p: _wilder_rsi(rs, p) for p in (10, 21, 65)}).dropna()
        (_PE / f'{r["t"]}.json').write_text(json.dumps({"t": r["t"], "name": r["name"], "basket": kind, "peers": peers, "built": NOW_ET if "NOW_ET" in globals() else str(pd.Timestamp.now())[:16],
            "compass": r.get("rsi"), "d": [x.strftime("%Y-%m-%d") for x in df.index],
            "r10": [round(float(v), 2) for v in df[10]], "r21": [round(float(v), 2) for v in df[21]], "r65": [round(float(v), 2) for v in df[65]]}, separators=(",", ":")), encoding="utf-8")
        _pidx[r["t"]] = {"name": r["name"], "basket": kind, "from": df.index[0].strftime("%Y-%m-%d"), "n_peers": len(peers)}
    if _sec_tk:
        _wv = pd.DataFrame({t: _rets[t].notna() * float(_w[t]) for t in _sec_tk})
        for r in sectors_only:
            t = r["t"]
            if t not in _sec_tk: continue
            oth = [x for x in _sec_tk if x != t]; den = _wv[oth].sum(axis=1)
            _pexport(r, _rets[t], (_rets[oth].fillna(0) * _w[oth]).sum(axis=1) / den.where(den > 0), "cap-weighted sectors", oth)
    if len(_sub) > 2:
        for r in _sub:
            oth = [x for x in _stk if x != r["t"]]
            _pexport(r, _sret[r["t"]], _sret[oth].mean(axis=1, skipna=True), "equal-weighted sub-sectors", oth)
    (_PE / "_index.json").write_text(json.dumps(_pidx, indent=1), encoding="utf-8")
    print(f"  peer-RSI export for the Query Machine: {len(_pidx)} members -> web/data/peer_rsi/")
except Exception as _pe:
    print(f"  peer-RSI export skipped: {_pe}")

# ── relative-value ratio spreads — the same stretch lens on the A/B synthetic series ──
RATIOS = [("IWF","IWD","Growth vs Value"), ("XLY","XLP","Cyclicals vs Defensives"),
          ("SPHB","SPLV","High-beta vs Low-vol"), ("IWM","SPY","Small-cap vs Large-cap"),
          ("HYG","LQD","Credit — HY vs Inv-Grade"), ("COPX","GLD","Copper vs Gold"),
          ("SMH","SPY","Semis leadership"),
          ("SPY","RSP","Cap-wt vs Equal-wt"), ("QQQ","QQQE","Nasdaq: cap vs equal-wt"),
          ("SPYV","SPMO","Value vs Momentum"), ("MTUM","RSP","Momentum vs Equal-wt"),
          ("SPMO","SPY","Momentum vs SPY"), ("SPYV","SPY","Value vs SPY"),
          ("IJR","IWM","SmallCap 600 vs Russell 2000"), ("SMH","QQQE","Semis vs Nasdaq EW"),
          ("DRAM","QQQE","DRAM vs Nasdaq EW")]
ratio_rows = []
for _a, _b, _lab in RATIOS:
    if _a not in raw.columns or _b not in raw.columns: continue
    _syn = (raw[_a] / raw[_b]).dropna()
    _rr = read(_syn)
    if not _rr: continue
    _rr.update(t=f"{_a}/{_b}", name=_lab, cat="Ratio", legs=[_a, _b])
    ratio_rows.append(_rr)
print(f"  ratio spreads (A/B stretch): {len(ratio_rows)}")

(WEB / "data" / "sector_compass.json").write_text(json.dumps({
    "asof": _fmt_stamp(), "n": len(ROWS),
    "adds": adds[:6], "trims": trims[:6],
    "ratios": sorted(ratio_rows, key=lambda r: r["pct"]),
    "sectors": sorted(sectors_only, key=lambda r: r["pct"]),
    "industries": sorted([r for r in ROWS if r["cat"] == "Industry"], key=lambda r: r["pct"]),
    "themes": sorted([r for r in ROWS if r["cat"] == "Thematic"], key=lambda r: r["pct"]),
    "rotation": {"map": rot_map, "read": rot_read},
}), encoding="utf-8")
print(f"Saved sector_compass.json · {len(adds)} add / {len(trims)} trim signals")

# ── research board ───────────────────────────────────────────────────────────
updated = _fmt_stamp()
nav = _build_research_nav_html("TRADING IDEAS", "Sector Compass")
hdr = _aq_chrome_header("Sector Compass — the stretch lens on sectors, industries &amp; factors",
    f"The 11 GICS sectors, key sub-sectors, factor/style tilts &amp; fixed income · distance from trend, 2023-window stretch percentile, "
    f"and the forward-return read from that location · {len(ROWS)} ETFs · Updated {updated}")
ftr = _aq_chrome_footer("Distance = price/SMA − 1 · Percentile is vs the ETF's own 2023→current distribution · Forward = 21-day median return "
    "from same-zone days since 2023 (overlapping, a context gauge) · Not investment advice")

def heat(v):
    if v is None: return "#F4F1EA"
    a = min(abs(v) / 12.0, 1.0)
    return (f"rgba(27,122,67,{0.10+0.4*a:.2f})" if v >= 0 else f"rgba(178,34,34,{0.10+0.4*a:.2f})")
TONE = {"add": ("#1B7A43", "▲ Add candidate"), "trim": ("#B22222", "▼ Extended / trim"),
        "strong": ("#2D6A9F", "● Trending"), "weak": ("#B5730B", "· Below trend"), "neutral": ("#8B6F47", "· On trend")}
def rowhtml(r):
    tc, tl = TONE[r["tone"]]
    fwd = (f'<span style="color:{"#1B7A43" if (r["fwd_med"] or 0)>=0 else "#B22222"}">{r["fwd_med"]:+.1f}%</span>'
           f'<span style="color:#8B6F47;font-size:10px"> · {r["fwd_win"]:.0f}%</span>') if r["fwd_med"] is not None else "—"
    return (f'<tr><td class="tk"><b>{r["t"]}</b></td><td class="nm">{r["name"]}</td>'
            f'<td style="text-align:right;background:{heat(r["d21"])}">{r["d21"]:+.1f}%</td>'
            f'<td style="text-align:right;background:{heat(r["d65"])}">{r["d65"]:+.1f}%</td>'
            f'<td style="text-align:right;background:{heat(r["d200"])};font-weight:700">{r["d200"]:+.1f}%</td>'
            f'<td style="text-align:right">{r["pct"]:.0f}<span style="font-size:9px;color:#8B6F47">th</span></td>'
            f'<td style="text-align:right">{fwd}</td>'
            f'<td style="color:{tc};font-weight:700;white-space:nowrap">{tl}</td></tr>')
blocks = ""
for cat in CATS:
    rs = sorted([r for r in ROWS if r["cat"] == cat], key=lambda r: r["pct"])
    if not rs: continue
    blocks += (f'<div class="cathead">{cat} <span>· {len(rs)}</span></div>'
               '<div style="overflow-x:auto"><table class="sc"><thead><tr>'
               '<th class="l">ETF</th><th class="l">Name</th><th>vs 21d</th><th>vs 65d</th><th>vs 200d</th>'
               '<th>Stretch %</th><th>Fwd 21d</th><th class="l">Read</th></tr></thead><tbody>'
               + "".join(rowhtml(r) for r in rs) + "</tbody></table></div>")

html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Alpha Query — Sector Compass</title><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
.wrap{{max-width:1120px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 14px;max-width:1000px}}
.cathead{{font-size:13px;font-weight:800;color:#2C1A0A;text-transform:uppercase;letter-spacing:.5px;margin:22px 2px 8px;border-bottom:2px solid #E8D5B0;padding-bottom:5px}}
.cathead span{{color:#8B6F47;font-weight:600;font-size:11px}}
table.sc{{width:100%;border-collapse:collapse;font-size:12px;background:#fff;border:1px solid #E8D5B0;border-radius:8px;overflow:hidden}}
table.sc th{{background:#2C1A0A;color:#F5DEB3;padding:6px 8px;font-size:9.5px;font-weight:700;text-align:right;white-space:nowrap}}
table.sc th.l{{text-align:left}}
table.sc td{{padding:5px 8px;border-bottom:1px solid #F3ECDD;text-align:right;font-variant-numeric:tabular-nums}}
table.sc td.l,td.tk,td.nm{{text-align:left}} .tk{{color:#2C1A0A}} .nm{{color:#5C4A38;font-size:11.5px}}
table.sc tr:hover td{{filter:brightness(.97)}}
.legend{{font-size:11px;color:#8B6F47;margin-top:16px;line-height:1.7}} .legend b{{color:#2C1A0A}}
</style></head><body>
{hdr}
{nav}
<div class="wrap">
  <div class="intro">The stretch lens on the tools advisors actually allocate with. <b>vs 21/65/200d</b> = distance from each trend (green above, red below).
  <b>Stretch %</b> = where today's 200-day distance sits in the ETF's <b>own 2023→current range</b> (low = washed out, high = extended). <b>Fwd 21d</b> = the median
  21-day return (and win-rate) from prior days in the same stretch zone since 2023. <b>Read</b> distills it into a tilt: <b style="color:#1B7A43">▲ Add candidate</b> (oversold with a positive reversion edge),
  <b style="color:#B22222">▼ Extended / trim</b> (stretched high with a negative forward), <b style="color:#2D6A9F">● Trending</b>, or on-trend. Sorted washed-out → extended within each group. A positioning gauge, not a timing trigger.</div>
  {blocks}
  <div class="legend"><b>How to use it.</b> Pair with the concentration picture: when the cap-weighted index is crowded into a few mega-caps, the <b>▲ Add candidates</b> are where the diversification opportunity is
  statistically set up, and the <b>▼ Extended</b> names are where the crowding risk sits. Forward windows overlap (not de-clustered) — treat the sample as context. Refreshes every build.</div>
</div>
{ftr}
</body></html>"""
(WEB / "sector_compass.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB / 'sector_compass.html'}  ({len(html):,} bytes)")
