"""
rates_universe.py — the RATES universe for the Regime Protocol's proposed "rates" theme (Brad, 2026-09-18):
"implement the Bond idea, but add all futures 2, 5, 10, 30 as well as spreads 2/30, 2/10, 5/30, 10/30 —
as well as those for the BUND."

OUTRIGHTS (8):  US  ZT 2y · ZF 5y · ZN 10y · ZB 30y   (Yahoo =F continuous, history to 2000)
                DE  GBS Schatz 2y · GBM Bobl 5y · GBL Bund 10y · GBX Buxl 30y  (IBKR Eurex ContFuture, EUR —
                    NOT on Yahoo; the data account only serves ~18 months, so the German side is THIN)
  → each gets an rc_hist record (web/data/rc_hist/<ROOT>=F.json) so the candle setups (completed reversal,
    hammer, fade-the-high) and the Regime Protocol can test it exactly like any other instrument.

CURVE SPREADS (8):  2s30s · 2s10s · 5s30s · 10s30s  for US and DE, built as DURATION-NEUTRAL CURVE INDICES —
  NOT price ratios. A ZT/ZB price ratio is ~90% a bet on the 30-year (ZB moves ~6x ZT per bp), i.e. a direction
  trade wearing a curve label. Instead, with D = the approximate modified duration of each future's CTD:
      Δyield_x ≈ −return_x / D_x          Δslope(a→b) = Δyield_b − Δyield_a
      index_t = index_{t-1} · (1 + 10 · Δslope_t)        (10 bp of steepening = +1.0%; rising index = STEEPENING)
  "Long the index" = a DV01-neutral steepener (long the short-maturity future / short the long-maturity one).
  Close-only series (no intraday OHLC for a spread — house rule), so curves are tested on close-based setups.
Writes web/data/rates_curves.json. Run before regime_protocol.py (nightly). IBKR down → DE is skipped, US still builds.
"""
import json, sys, warnings
from pathlib import Path
from datetime import datetime
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).parent))
WEB = Path(__file__).parent / "web"; RCH = WEB / "data" / "rc_hist"; RCH.mkdir(parents=True, exist_ok=True)
START_YEAR = 2011
US = {"ZT=F": ("US 2y (ZT)", 1.9), "ZF=F": ("US 5y (ZF)", 4.2), "ZN=F": ("US 10y (ZN)", 6.3), "ZB=F": ("US 30y (ZB)", 11.5)}
DE = {"GBS=F": ("Schatz 2y (GBS)", 1.9), "GBM=F": ("Bobl 5y (GBM)", 4.6), "GBL=F": ("Bund 10y (GBL)", 8.2), "GBX=F": ("Buxl 30y (GBX)", 17.0)}
# German PROXY family — iShares eb.rexx Government Germany ETFs (Xetra, Yahoo, adjusted, history to 2008). The Eurex futures are the
# TRADE instrument but IBKR serves only ~18 months of them; the ETFs carry the same curve points with 15 years of history, so the
# Bund-side TESTS run on the proxy and every run reports the proxy-vs-future correlation over the overlap (validation, not faith).
DEP = {"EXHB.DE": ("DE 1.5-2.5y ETF (Schatz proxy)", 1.9, "GBS=F"), "EXHC.DE": ("DE 2.5-5.5y ETF (Bobl proxy)", 3.8, "GBM=F"),
       "EXHD.DE": ("DE 5.5-10.5y ETF (Bund proxy)", 7.3, "GBL=F"), "EXX6.DE": ("DE 10.5y+ ETF (Buxl proxy)", 15.5, "GBX=F")}
PAIRS = [("2s30s", 0, 3), ("2s10s", 0, 2), ("5s30s", 1, 3), ("10s30s", 2, 3)]

def r(x, dp): return None if not np.isfinite(x) else round(float(x), dp)
def build_rec(t, df):
    df = df.dropna(); df = df[df.index.year >= START_YEAR]; df = df[df["h"] > df["l"]]
    if len(df) < 60: return None
    cprev = df["c"].shift(1); rng = df["h"] - df["l"]
    m = pd.DataFrame({"clr": (df["c"] - df["l"]) / rng * 100, "rng": rng / cprev * 100, "net": (df["c"] - cprev) / cprev * 100,
                      "hexc": (df["h"] - cprev) / cprev * 100, "lexc": (df["l"] - cprev) / cprev * 100,
                      "ocl": (df["o"] - df["l"]) / rng * 100, "c": df["c"]}).dropna()
    if len(m) < 60: return None
    return {"t": t, "dates": [d.strftime("%Y-%m-%d") for d in m.index], "clr": [r(v, 1) for v in m["clr"]], "rng": [r(v, 3) for v in m["rng"]],
            "net": [r(v, 3) for v in m["net"]], "hexc": [r(v, 3) for v in m["hexc"]], "lexc": [r(v, 3) for v in m["lexc"]],
            "ocl": [r(v, 1) for v in m["ocl"]], "c": [r(v, 4) for v in m["c"]]}

frames = {}
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
for t in US:
    d = yf.download(t, period="max", interval="1d", progress=False, auto_adjust=False)
    d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
    if len(d): frames[t] = pd.DataFrame({"o": d["Open"], "h": d["High"], "l": d["Low"], "c": d["Close"]})
for t in DEP:
    d = yf.download(t, period="max", interval="1d", progress=False, auto_adjust=True)
    d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
    if len(d): frames[t] = pd.DataFrame({"o": d["Open"], "h": d["High"], "l": d["Low"], "c": d["Close"]})
print(f"German govt ETF proxies (Yahoo): {sum(1 for t in DEP if t in frames)}/4")
print(f"US Treasury futures (Yahoo): {sum(1 for t in US if t in frames)}/4")
try:
    import ib_fetch
    from ib_async import ContFuture, util
    if ib_fetch.port_open():
        ib, p = ib_fetch.connect(None)
        try:
            for t in DE:
                c = ContFuture(t[:-2], "EUREX", currency="EUR")
                if not ib.qualifyContracts(c): continue
                bars = ib.reqHistoricalData(c, endDateTime="", durationStr="15 Y", barSizeSetting="1 day", whatToShow="TRADES", useRTH=False, formatDate=1)
                if bars:
                    df = util.df(bars); df.index = pd.DatetimeIndex(pd.to_datetime(df["date"]).dt.tz_localize(None))
                    frames[t] = pd.DataFrame({"o": df["open"], "h": df["high"], "l": df["low"], "c": df["close"]})
                ib.sleep(0.3)
        finally:
            ib.disconnect()
    print(f"Bund family (IBKR Eurex): {sum(1 for t in DE if t in frames)}/4" + ("" if any(t in frames for t in DE) else "  — gateway down or no Eurex data"))
except Exception as e:
    print("IBKR Eurex skipped:", str(e)[:80])

# drop a FORMING session (build_rc_history rule): CBOT Globex and Eurex open the next day's session in the US evening, so a run before ~17:15 ET
# (or over a weekend) reads a bar still trading as a day - the 00:22 run on 2026-11-04 stored Nov 4 bars for ZB/ZN/ZF/ZT/GBL/GBM/GBS/GBX
_now = pd.Timestamp.now(); _settle = _now.normalize()                      # machine clock = ET
if (_now.hour, _now.minute) < (17, 15): _settle -= pd.Timedelta(days=1)
while _settle.weekday() >= 5: _settle -= pd.Timedelta(days=1)
for t in list(frames):
    _df = frames[t]; _keep = _df.index.normalize() <= _settle
    if not _keep.all(): print(f"  {t}: dropped unsettled bar(s) {[str(d.date()) for d, k in zip(_df.index, _keep) if not k]}"); frames[t] = _df[_keep]
built = []
for t, df in frames.items():
    rec = build_rec(t, df)
    if rec:
        (RCH / f"{t}.json").write_text(json.dumps(rec, separators=(",", ":")), encoding="utf-8"); built.append((t, len(rec["dates"]), rec["dates"][0]))
for t, n, d0 in built: print(f"  rc_hist {t:6} {n:5d} sessions from {d0}")

proxy_corr = {}
for e, (_n, _d, f) in DEP.items():
    if e in frames and f in frames:
        j = pd.concat([frames[e]["c"].pct_change(), frames[f]["c"].pct_change()], axis=1, keys=["e", "f"]).dropna()
        if len(j) > 60:
            proxy_corr[e] = {"future": f, "n": len(j), "corr": round(float(j["e"].corr(j["f"])), 3), "beta": round(float(np.polyfit(j["f"], j["e"], 1)[0]), 2)}
            print(f"  proxy check {e:8} vs {f:6} n{len(j)} daily-return corr {proxy_corr[e]['corr']:.3f} · beta {proxy_corr[e]['beta']:.2f}")
# calibrate each proxy's duration to its future (D_proxy = beta x D_future) where the proxy is GOOD (corr >= 0.85); a weak proxy keeps its
# nominal duration and every curve that uses it is flagged weak — shown, never trusted.
WEAK = {e for e in DEP if proxy_corr.get(e, {}).get("corr", 0) < 0.85}
DEPC = {e: (n, (round(proxy_corr[e]["beta"] * DE[f][1], 2) if e in proxy_corr and e not in WEAK else dn)) for e, (n, dn, f) in DEP.items()}
for e in DEP: print(f"  proxy duration {e:8} {DEPC[e][1]:5.2f}" + ("  WEAK proxy (corr < 0.85) - nominal duration kept" if e in WEAK else "  (calibrated to the future)"))
curves = {}
FAMS = (("US", {k: v[:2] for k, v in US.items()}, "futures"), ("DE", DEPC, "etf-proxy"), ("DEF", {k: v[:2] for k, v in DE.items()}, "futures (short history)"))
for region, fam, src in FAMS:
    tks = list(fam)
    for name, ia, ib_ in PAIRS:
        a, b = tks[ia], tks[ib_]
        if a not in frames or b not in frames: continue
        ca, cb = frames[a]["c"].dropna(), frames[b]["c"].dropna()
        df = pd.concat([ca, cb], axis=1, keys=["a", "b"]).dropna(); df = df[df.index.year >= START_YEAR]
        if len(df) < 60: continue
        ra, rb = df["a"].pct_change(), df["b"].pct_change()
        dslope = (-rb / fam[b][1]) - (-ra / fam[a][1])                       # Δ(y_b − y_a), decimal
        idx = 100.0 * (1.0 + 10.0 * dslope.fillna(0)).cumprod()
        key = f"{region}_{name}"
        curves[key] = {"name": f"{region} {name} steepener (DV01-neutral: long {fam[a][0]} / short {fam[b][0]})", "region": region, "pair": name, "source": src, "weak": bool(region == "DE" and (a in WEAK or b in WEAK)),
                       "legs": [a, b], "dur": [fam[a][1], fam[b][1]], "d": [x.strftime("%Y-%m-%d") for x in idx.index], "c": [round(float(v), 3) for v in idx.values],
                       "bp21": round(float(dslope.tail(21).sum()) * 1e4, 1), "bp5": round(float(dslope.tail(5).sum()) * 1e4, 1)}
        print(f"  curve {key:10} {len(idx):5d} sessions from {idx.index[0].date()}  · slope change 5d {curves[key]['bp5']:+.1f} bp · 21d {curves[key]['bp21']:+.1f} bp")
(WEB / "data" / "rates_curves.json").write_text(json.dumps({"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "note": "rising index = steepening; long = DV01-neutral steepener. DE = eb.rexx ETF proxy (long history); DEF = the Eurex futures themselves (short history, cross-check)", "proxy_corr": proxy_corr, "curves": curves}, separators=(",", ":")), encoding="utf-8")
print(f"Saved: rates_curves.json ({len(curves)} curves) + {len(built)} outright rc_hist records")
