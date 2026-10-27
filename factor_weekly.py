"""
factor_weekly.py — Cross-Asset & Factor Weekly grid, computed from LIVE ETF total returns.
==========================================================================================
Replaces the hand-authored `const D={...}` in the XAW note with a live computation, so the
Advisor "Factors" tab auto-refreshes every week. Writes web/advisor_factors_note.html from
factor_weekly_template.html (which has a __DATA__ placeholder). advisor.py then wraps it
(iframe) into advisor_factors.html — no change needed there.

Weekly USD total returns, Friday close to Friday close, US-listed ETFs, auto-adjusted for
distributions and splits. Grid layout after the SG Cross-Asset framework. Run weekly.

    python factor_weekly.py
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).parent
WEB = HERE / "web"
TEMPLATE = HERE / "factor_weekly_template.html"
OUT = WEB / "advisor_factors_note.html"

# (ticker, display name, family) — order matches the note's footer universe
XA = [("SPY", "US Equities", "eq"), ("VGK", "European Equities", "eq"), ("EWJ", "Japan Equities", "eq"),
      ("IEMG", "EM Equities", "eq"), ("IWM", "US Small Caps", "eq"), ("VTV", "US Value", "eq"),
      ("IWF", "US Growth", "eq"), ("SGOV", "Short Term Rates", "rates"), ("IGOV", "Govies", "rates"),
      ("TIP", "Inflation Bonds", "rates"), ("AGG", "IG Credit", "credit"), ("HYG", "HY Credit", "credit"),
      ("EMB", "EM Bonds", "credit"), ("PDBC", "Broad Commodities", "cmdty"), ("GLD", "Gold", "gold"),
      ("IBIT", "Bitcoin", "btc")]
FAC = [("MTUM", "Momentum", "fac"), ("SPMO", "SP Momentum", "fac"), ("QUAL", "Quality", "fac"),
       ("COWZ", "FCF Yield", "fac"), ("PKW", "Buyback", "fac"), ("VLUE", "Value Factor", "fac"),
       ("SPYV", "SP Value", "fac"), ("VYM", "High Dividend", "fac"), ("RSP", "Equal Weight", "fac"),
       ("SIZE", "Size", "fac"), ("USMV", "Min Vol", "fac"), ("SPLV", "Low Beta", "fac")]
ALL = XA + FAC
TICKERS = [t for t, _, _ in ALL]
NAME = {t: n for t, n, _ in ALL}
FAM = {t: f for t, _, f in ALL}
XA_T = [t for t, _, _ in XA]
FAC_T = [t for t, _, _ in FAC]
CASH, BTC = "SGOV", "IBIT"                        # excluded from cross-asset dispersion
XA_START, FAC_START = "2013", "2016"              # dispersion baselines (match the note copy)


def fetch():
    """Daily total-return-adjusted close for all tickers, chunked (robust vs yfinance batch drops)."""
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    frames = {}
    for i in range(0, len(TICKERS), 8):
        chunk = TICKERS[i:i + 8]
        df = yf.download(chunk, start="2012-11-01", auto_adjust=True, progress=False, threads=True)["Close"]
        if isinstance(df, pd.Series):
            df = df.to_frame(chunk[0])
        for t in chunk:
            if t in df.columns and df[t].notna().any():
                frames[t] = df[t]
    miss = [t for t in TICKERS if t not in frames]
    if miss:
        print("  (no data:", ", ".join(miss), ")")
    return pd.DataFrame(frames)


px = fetch()
last_data = px.dropna(how="all").index[-1]
wk = px.resample("W-FRI").last().dropna(how="all")
wk = wk[wk.index <= last_data]                    # drop an incomplete trailing week (Friday not printed yet)
ret = wk.pct_change() * 100
fris = list(ret.dropna(how="all").index)[-6:]
latest = fris[-1]
print(f"Fetched {len(px.columns)}/{len(TICKERS)} ETFs · last data {last_data.date()} · latest week {latest.date()}")


def label(fri):
    return f"WK {fri.isocalendar().week}|{fri.day:02d} {fri.strftime('%b')}"


def column(tickers, fri):
    row = ret.loc[fri]
    cells = []
    for t in tickers:
        v = row.get(t)
        if v is None or not np.isfinite(v):
            continue
        z = None
        if fri == latest:
            hist = ret[t].loc[:fri].dropna()
            if len(hist) >= 30:
                sd = hist.iloc[-52:].std()
                if sd and np.isfinite(sd) and sd > 0:
                    z = round(float(v) / float(sd), 2)
        cells.append({"n": NAME[t], "v": round(float(v), 1), "f": FAM[t], "z": z})
    cells.sort(key=lambda c: -c["v"])
    return {"label": label(fri), "cells": cells}


D_xa = [column(XA_T, f) for f in fris]
D_fac = [column(FAC_T, f) for f in fris]

# regime — cross-asset dispersion (cross-sectional stdev of weekly returns, ex-cash ex-BTC)
disp_t = [t for t in XA_T if t not in (CASH, BTC)]
disp_ser = ret[disp_t].std(axis=1, ddof=1).loc[XA_START:].dropna()
latest_disp = float(disp_ser.loc[latest])
regime = {"disp": round(latest_disp, 2),
          "pct": round(float((disp_ser <= latest_disp).mean() * 100)),
          "med": round(float(disp_ser.median()), 2),
          "hist": [round(float(x), 2) for x in disp_ser.iloc[-52:]]}

# driver — the factor rotation under the index
idx = float(ret.loc[latest, "SPY"])
fac_row = ret.loc[latest, FAC_T].dropna()
best_t, worst_t = fac_row.idxmax(), fac_row.idxmin()
spread = float(fac_row.max() - fac_row.min())
spread_ser = (ret[FAC_T].max(axis=1) - ret[FAC_T].min(axis=1)).loc[FAC_START:].dropna()
driver = {"index": round(idx, 1), "spread": round(spread, 1),
          "pct": round(float((spread_ser <= spread).mean() * 100)),
          "med": round(float(spread_ser.median()), 1),
          "best": NAME[best_t], "bestv": round(float(fac_row[best_t]), 1),
          "worst": NAME[worst_t], "worstv": round(float(fac_row[worst_t]), 1),
          "ratio": round(spread / max(abs(idx), 0.3), 1)}

# ── 8 de-duplicated factor AXES: average paired funds, excess vs SPY, own-baseline percentile ──
AXES = [("Momentum", ["MTUM", "SPMO"]), ("Value", ["VLUE", "SPYV"]), ("Buyback", ["PKW"]),
        ("High dividend", ["VYM"]), ("Quality", ["QUAL"]), ("Size", ["SIZE"]),
        ("Low vol", ["USMV", "SPLV"]), ("Cash flow", ["COWZ"])]
spy_ret = ret["SPY"]
def _axis_ytd(funds):
    vals = []
    for f in funds:
        s = wk[f].loc[:pd.Timestamp(f"{latest.year-1}-12-31")]
        if len(s) and np.isfinite(s.iloc[-1]) and s.iloc[-1] > 0 and np.isfinite(wk.loc[latest, f]):
            vals.append((wk.loc[latest, f] / s.iloc[-1] - 1) * 100)
    return round(float(np.mean(vals)), 1) if vals else None
axes = []
for nm, funds in AXES:
    funds = [f for f in funds if f in ret.columns]
    if not funds:
        continue
    axr = ret[funds].mean(axis=1)                          # average the paired funds so no style is double-weighted
    exc = (axr - spy_ret).loc[FAC_START:].dropna()         # weekly excess-over-SPY history
    this_exc = float(exc.loc[latest])
    axes.append({"n": nm, "wk": round(float(axr.loc[latest]), 2), "exc": round(this_exc, 2),
                 "pct": round(float((exc <= this_exc).mean() * 100)), "ytd": _axis_ytd(funds),
                 "funds": "/".join(funds)})
axes.sort(key=lambda a: -a["exc"])
_drv = max(axes, key=lambda a: abs(a["pct"] - 50))         # the axis furthest from its OWN baseline (the lede)
driver_axis = {"n": _drv["n"], "exc": _drv["exc"], "pct": _drv["pct"], "wk": _drv["wk"], "ytd": _drv["ytd"]}

# ── the same 60/40, six ways: 60% named equity + 40% AGG, rebalanced weekly ──
BOND = "AGG"
SLEEVES = [("Value", "VLUE"), ("Momentum", "MTUM"), ("S&P 500", "SPY"),
           ("Quality", "QUAL"), ("Equal weight", "RSP"), ("Min vol", "USMV")]
sleeve = None
if BOND in ret.columns:
    vdf = pd.DataFrame({nm: 0.6 * ret[eq] + 0.4 * ret[BOND] for nm, eq in SLEEVES if eq in ret.columns})
    this_v = vdf.loc[latest]
    gap = float(this_v.max() - this_v.min())
    gap_ser = (vdf.max(axis=1) - vdf.min(axis=1)).loc[FAC_START:].dropna()
    yr0 = pd.Timestamp(f"{latest.year}-01-01")
    def _v_ytd(nm):
        wr = (vdf[nm].loc[yr0:latest].dropna()) / 100
        return round((float(np.prod(1 + wr)) - 1) * 100, 1) if len(wr) else None
    variants = [{"n": nm, "eq": eq, "wk": round(float(this_v[nm]), 2), "ytd": _v_ytd(nm)}
                for nm, eq in SLEEVES if nm in vdf.columns]
    variants.sort(key=lambda v: -v["wk"])
    sleeve = {"gap": round(gap, 2), "pct": round(float((gap_ser <= gap).mean() * 100)),
              "med": round(float(gap_ser.median()), 2), "variants": variants,
              "best": variants[0]["n"], "bestv": variants[0]["wk"],
              "worst": variants[-1]["n"], "worstv": variants[-1]["wk"]}

# scale check — cross-asset lines that cleared 1.5 sigma this week
big = sorted([c for c in D_xa[-1]["cells"] if c["z"] is not None and abs(c["z"]) >= 1.5],
             key=lambda c: -abs(c["z"]))[:3]
big = [{"n": c["n"], "z": c["z"], "v": c["v"]} for c in big]

# ytd — every line, current level vs prior year-end
year = latest.year
pye = wk.loc[:pd.Timestamp(f"{year-1}-12-31")]
ytd = []
if len(pye):
    base, cur = pye.iloc[-1], wk.loc[latest]
    for t, n, f in ALL:
        b, c = base.get(t), cur.get(t)
        if b and c and np.isfinite(b) and np.isfinite(c) and b > 0:
            ytd.append({"n": n, "v": round((c / b - 1) * 100, 1), "f": f})
    ytd.sort(key=lambda x: -x["v"])

D = {"issue": int(latest.isocalendar().week),
     "asof": f"{latest.day} {latest.strftime('%B %Y')}",
     "xa": D_xa, "fac": D_fac, "regime": regime, "driver": driver, "big": big, "ytd": ytd,
     "axes": axes, "driver_axis": driver_axis, "sleeve": sleeve,
     "quiet": bool(len(big) == 0 and driver["pct"] < 50)}

if not TEMPLATE.exists():
    sys.exit(f"template missing: {TEMPLATE} (create it from the XAW note with a __DATA__ placeholder)")
html = TEMPLATE.read_text(encoding="utf-8").replace("__DATA__", json.dumps(D, separators=(",", ":")))
OUT.write_text(html, encoding="utf-8")


# ── Factor Leadership dashboard data — RS lines, RRG (JdK), rel-momentum, base rates ──
# Relative strength = ratio (factor / benchmark), NOT an oscillator. RRG math mirrors
# sector_compass.py exactly (daily; RS-Ratio = 100·rel/SMA(rel,130); RS-Mom = 100·rsr/SMA(rsr,20)).
def _quad_arr(x, y):
    import numpy as _np
    return _np.where((x >= 100) & (y >= 100), "Leading",
           _np.where((x < 100) & (y >= 100), "Improving",
           _np.where((x >= 100) & (y < 100), "Weakening", "Lagging")))

def build_leadership():
    BENCHES = ["SPY", "RSP"]
    RW, MW, LAGS, FWD = 130, 20, [130, 65, 20, 5, 0], 63     # tactical horizon; 63d ≈ one quarter forward
    # weekly RS ratio series (5Y) for the interactive lines, both benchmarks
    rs_out = {}
    for b in BENCHES:
        if b not in px.columns:
            continue
        sub = px[[t for t, _, _ in FAC if t != b] + [b]].resample("W-FRI").last().dropna(how="all")
        sub = sub[sub.index <= last_data].tail(261)
        ser = {t: [None if not np.isfinite(v) else round(float(v), 5) for v in (sub[t] / sub[b])]
               for t, _, _ in FAC if t != b and t in sub.columns}
        rs_out[b] = {"dates": [d.strftime("%Y-%m-%d") for d in sub.index], "series": ser}
    # daily-recent RS ratio (last ~60 trading days) — for the 1W/4W/8W "speedier" zooms
    rsd_out = {}
    for b in BENCHES:
        if b not in px.columns:
            continue
        sub = px[[t for t, _, _ in FAC if t != b] + [b]].dropna(how="all")
        sub = sub[sub.index <= last_data].tail(60)
        ser = {t: [None if not np.isfinite(v) else round(float(v), 5) for v in (sub[t] / sub[b])]
               for t, _, _ in FAC if t != b and t in sub.columns}
        rsd_out[b] = {"dates": [d.strftime("%Y-%m-%d") for d in sub.index], "series": ser}
    # weekly total-return levels (5Y) for the one-click per-symbol return chart (factors + SPY)
    _lv = px[[t for t, _, _ in FAC] + ["SPY"]].resample("W-FRI").last().dropna(how="all")
    _lv = _lv[_lv.index <= last_data].tail(261)
    lvl = {"dates": [d.strftime("%Y-%m-%d") for d in _lv.index],
           "series": {c: [None if not np.isfinite(v) else round(float(v), 3) for v in _lv[c]]
                      for c in [t for t, _, _ in FAC] + ["SPY"] if c in _lv.columns}}
    # absolute total-return performance scan — short (1-12w) + long (26-104w) horizons
    PERF_WK = [1, 4, 6, 8, 12, 26, 39, 52, 65, 78, 104]
    def _perf(t, k):
        s = px[t].dropna()
        return round((s.iloc[-1] / s.iloc[-1 - k] - 1) * 100, 1) if len(s) > k else None
    perf = [{"t": t, "n": n, **{f"w{wk}": _perf(t, wk * 5) for wk in PERF_WK}} for t, n, _ in FAC]
    # RRG + leaderboard + base rates (vs SPY, daily)
    spy = px["SPY"]
    rrg, lead, base = [], [], {}
    for t, n, _ in FAC:
        rel = (px[t] / spy).dropna()
        if len(rel) < RW + MW + max(LAGS) + FWD + 5:
            continue
        rsr = 100.0 * rel / rel.rolling(RW).mean()
        rsm = 100.0 * rsr / rsr.rolling(MW).mean()
        both = pd.concat([rsr, rsm], axis=1).dropna()
        both.columns = ["x", "y"]
        tx = [round(float(both.iloc[-1 - lg]["x"]), 2) for lg in LAGS if len(both) > lg]
        ty = [round(float(both.iloc[-1 - lg]["y"]), 2) for lg in LAGS if len(both) > lg]
        if len(tx) < 3:
            continue
        cx, cy = tx[-1], ty[-1]
        q = str(_quad_arr(np.array([cx]), np.array([cy]))[0])
        rrg.append({"t": t, "n": n, "x": tx, "y": ty, "quad": q})
        rmom = lambda k: (round(float(rel.iloc[-1] / rel.iloc[-1 - k] - 1) * 100, 1) if len(rel) > k else None)
        lead.append({"t": t, "n": n, "m3": rmom(63), "m6": rmom(126), "m12": rmom(252), "quad": q, "rsr": round(cx, 1)})
        # base rate: when THIS factor sat in its current quadrant historically, forward-quarter relative return
        rel_al = rel.reindex(both.index).values
        qa = _quad_arr(both["x"].values, both["y"].values)
        fwd = [(rel_al[i + FWD] / rel_al[i] - 1) * 100 for i in range(len(both) - FWD)
               if qa[i] == q and np.isfinite(rel_al[i]) and np.isfinite(rel_al[i + FWD]) and rel_al[i] > 0]
        base[t] = ({"quad": q, "med": round(float(np.median(fwd)), 1),
                    "pos": round(sum(1 for v in fwd if v > 0) / len(fwd) * 100), "n": len(fwd)}
                   if len(fwd) >= 10 else {"quad": q, "med": None, "pos": None, "n": len(fwd)})
    lead.sort(key=lambda r: -(r["m6"] if r["m6"] is not None else -999))
    return {"asof": D["asof"], "bench": "SPY", "factors": [{"t": t, "n": n} for t, n, _ in FAC],
            "rs": rs_out, "rsd": rsd_out, "lvl": lvl, "perf": perf, "rrg": rrg, "lead": lead, "base": base}

try:
    FL = build_leadership()
    (WEB / "data").mkdir(parents=True, exist_ok=True)
    (WEB / "data" / "factor_leadership.json").write_text(json.dumps(FL, separators=(",", ":")), encoding="utf-8")
    _ld = FL["lead"][0] if FL["lead"] else None
    print(f"Saved factor_leadership.json - {len(FL['rrg'])} factors, RS lines vs {list(FL['rs'])}, "
          + (f"top rel-mom: {_ld['n']} {_ld['m6']}% 6m ({_ld['quad']})" if _ld else "no leaders"))
except Exception as _e:
    print("factor_leadership build skipped:", _e)
print(f"Saved {OUT.name} - issue {D['issue']}, asof {D['asof']} - dispersion {regime['disp']}% "
      f"({regime['pct']}th pct) - driver best {driver['best']} +{driver['bestv']} / worst {driver['worst']} "
      f"{driver['worstv']} - {len(big)} cleared 1.5 sigma - quiet={D['quiet']}")
