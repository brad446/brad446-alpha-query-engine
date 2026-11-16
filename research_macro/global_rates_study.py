"""
global_rates_study.py - GLOBAL RATES idea study for Brad (2026-09-23):
  "run ideas on ... curve trades as well as outright bond vigilante ideas across the globe that would take 2-10's sharply higher"

Scope (the FX side is covered elsewhere):
  (a) BEAR-STEEPENER curve trades: 2s10s / 5s30s / 10s30s (and the nearest available tenors) in US, DE, UK, JP, CA, AU
  (b) outright "bond vigilante" SHORT-duration trades (yields UP) on 2y/5y/10y/30y in the same countries + IT and FR 10y
  (c) vigilante-driven country spreads (wider): BTP-Bund, OAT-Bund, Gilt-Bund, UST-Bund

House rule - "we do NOT manufacture an edge": every idea is an EVENT STUDY of the instrument's CURRENT setup vs the
BASE RATE (all days, same horizon, same direction), de-overlapped, drift-checked, regime-split and sample-shrunk.

DATA (real yields wherever an official daily series exists; proxies only where it does not):
  US  FRED DGS2/5/10/30 (constant-maturity, daily)                         real
  DE  Bundesbank BBSIS Svensson zero yields 2/5/10/30y (daily, 1997+)       real
  UK  Bank of England IADB nominal zero-coupon 5/10/20y (daily, 1985+)      real  (no 2y/30y code in the IADB -> UK curves are 5s10s / 10s20s / 5s20s)
  JP  Ministry of Finance JGB constant-maturity 2/5/10/30y (daily, 1974+)   real
  CA  Bank of Canada Valet benchmark 2/5/10/long (daily, 2001+)             real
  AU  RBA F2 interpolated 2/5/10y (daily, 2013+)                            real  (no 30y)
  IT, FR  no free official DAILY yield -> iShares country govt-bond ETFs (IITB.MI Italy, IFRB.AS France, IS0L.DE Germany, all-maturity,
          total-return) turned into an implied-yield index with the rates_universe duration-neutral approach (dy ~ -r/D + carry),
          durations CALIBRATED to the Eurex futures (FBTP / FOAT / FGBL via IBKR, ~18 months) and the proxy spread VALIDATED
          against the futures-implied spread.  FRED monthly IRLTLT01xxM156N gives the level + the carry correction.
  Futures (IBKR ContFuture, ~18 months): current levels / moves of the actual trade vehicles + empirical duration checks.
Writes research_macro/global_rates_ideas.json.  Read-only with respect to every existing project file.
"""
import io, json, math, subprocess, sys, warnings
from pathlib import Path
from datetime import datetime
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
try: sys.stdout.reconfigure(encoding="ascii", errors="replace")
except Exception: pass
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = Path(__file__).resolve().parent
CACHE = OUT / "cache"; CACHE.mkdir(parents=True, exist_ok=True)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
HZS = (5, 10, 21)
DEOVERLAP = 5
MIN_N, MIN_EDGE, SHRINK = 15, 3.0, 20
REG1, REG2 = "2025-01-01", "2026-03-01"
TODAY = datetime.now().strftime("%Y-%m-%d")   # was hard-coded "2026-09-23" (first run) - the asof label went stale on every re-run

# ------------------------------------------------------------------ fetch helpers (curl + cache; failed download -> cache)
def curl(url, fn, min_lines=50, ua=True):
    fp = CACHE / fn
    try:
        raw = subprocess.run(["curl", "-s", "-L", "-m", "120"] + (["-A", UA] if ua else []) + [url], capture_output=True, timeout=150).stdout.decode("utf-8", "replace")
        if raw.count("\n") >= min_lines: fp.write_text(raw, encoding="utf-8")
        else: print(f"  {fn}: short download ({raw.count(chr(10))} lines) - using cache")
    except Exception as e:
        print(f"  {fn}: download failed ({str(e)[:60]}) - using cache")
    return fp.read_text(encoding="utf-8") if fp.exists() else ""

def fred(sid, min_lines=200):
    raw = curl(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}", f"fred_{sid}.csv", min_lines, ua=False)   # FRED rejects a browser UA
    d = pd.read_csv(io.StringIO(raw)); d.columns = ["d", "v"]
    s = pd.to_numeric(d["v"], errors="coerce"); s.index = pd.to_datetime(d["d"]); return s.dropna()

def bbk(tenor):
    raw = curl(f"https://api.statistiken.bundesbank.de/rest/data/BBSIS/D.I.ZST.ZI.EUR.S1311.B.A604.R{tenor:02d}XX.R.A.A._Z._Z.A?format=csv&lang=en", f"bbk_{tenor}y.csv")
    rows = [l.split(",") for l in raw.splitlines() if l[:2] in ("19", "20") and len(l) > 10]
    s = pd.Series({pd.Timestamp(r[0]): r[1] for r in rows}); s = pd.to_numeric(s, errors="coerce").dropna(); return s.sort_index()

def boe():
    raw = curl("https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=01/Jan/1985&Dateto=now&SeriesCodes=IUDSNZC,IUDMNZC,IUDLNZC&CSVF=TN&UsingCodes=Y&VPD=Y&VFD=N", "boe_zc.csv")
    d = pd.read_csv(io.StringIO(raw)); d.index = pd.to_datetime(d["DATE"], format="%d %b %Y")
    return {5: pd.to_numeric(d["IUDSNZC"], errors="coerce").dropna(), 10: pd.to_numeric(d["IUDMNZC"], errors="coerce").dropna(), 20: pd.to_numeric(d["IUDLNZC"], errors="coerce").dropna()}

def mof():
    frames = []
    for url, fn in (("https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/historical/jgbcme_all.csv", "mof_all.csv"),
                    ("https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/jgbcme.csv", "mof_cur.csv")):
        raw = curl(url, fn, 5)
        lines = [l for l in raw.splitlines() if l[:2] in ("19", "20") and "/" in l[:10]]
        hdr = ["Date", "1Y", "2Y", "3Y", "4Y", "5Y", "6Y", "7Y", "8Y", "9Y", "10Y", "15Y", "20Y", "25Y", "30Y", "40Y"]
        d = pd.read_csv(io.StringIO("\n".join(lines)), header=None, names=hdr)
        d.index = pd.to_datetime(d["Date"], format="%Y/%m/%d"); frames.append(d.drop(columns="Date"))
    d = pd.concat(frames); d = d[~d.index.duplicated(keep="last")].sort_index().apply(pd.to_numeric, errors="coerce")
    return {2: d["2Y"].dropna(), 5: d["5Y"].dropna(), 10: d["10Y"].dropna(), 20: d["20Y"].dropna(), 30: d["30Y"].dropna()}

def boc():
    raw = curl("https://www.bankofcanada.ca/valet/observations/BD.CDN.2YR.DQ.YLD,BD.CDN.5YR.DQ.YLD,BD.CDN.10YR.DQ.YLD,BD.CDN.LONG.DQ.YLD/csv", "boc.csv")
    lines = raw.splitlines(); i0 = [i for i, l in enumerate(lines) if l.startswith('"date"')][0]
    d = pd.read_csv(io.StringIO("\n".join(lines[i0:]))); d.index = pd.to_datetime(d["date"])
    return {2: pd.to_numeric(d["BD.CDN.2YR.DQ.YLD"], errors="coerce").dropna(), 5: pd.to_numeric(d["BD.CDN.5YR.DQ.YLD"], errors="coerce").dropna(),
            10: pd.to_numeric(d["BD.CDN.10YR.DQ.YLD"], errors="coerce").dropna(), 30: pd.to_numeric(d["BD.CDN.LONG.DQ.YLD"], errors="coerce").dropna()}

def rba():
    raw = curl("https://www.rba.gov.au/statistics/tables/csv/f2-data.csv", "rba_f2.csv")
    lines = raw.splitlines(); sid = [l for l in lines if l.startswith("Series ID")][0].split(",")
    rows = [l.split(",") for l in lines if len(l) > 8 and l[:2].isdigit() and "-" in l[:6]]
    d = pd.DataFrame(rows).iloc[:, :len(sid)]; d.columns = ["d"] + sid[1:len(d.columns)]
    d.index = pd.to_datetime(d["d"], format="%d-%b-%Y"); d = d.drop(columns="d").apply(pd.to_numeric, errors="coerce")
    return {2: d["FCMYGBAG2D"].dropna(), 5: d["FCMYGBAG5D"].dropna(), 10: d["FCMYGBAG10D"].dropna()}

def yahoo(t):
    import yfinance as yf
    fp = CACHE / f"yf_{t}.csv"
    try:
        d = yf.download(t, period="max", interval="1d", progress=False, auto_adjust=True)
        d.columns = [c[0] if isinstance(c, tuple) else c for c in d.columns]
        if len(d) > 200: d[["Close"]].to_csv(fp)
    except Exception as e:
        print(f"  yahoo {t} failed: {str(e)[:60]} - cache")
    d = pd.read_csv(fp, index_col=0, parse_dates=True); return d["Close"].dropna()

# ------------------------------------------------------------------ 1. load real yields
print("== loading yields")
Y = {}   # (country, tenor) -> pd.Series of % yields
SRC = {}
for t, sid in ((2, "DGS2"), (5, "DGS5"), (10, "DGS10"), (30, "DGS30")):
    Y[("US", t)] = fred(sid); SRC[("US", t)] = f"FRED {sid} (real, daily)"
for t in (2, 5, 10, 30):
    try: Y[("DE", t)] = bbk(t); SRC[("DE", t)] = f"Bundesbank BBSIS Svensson {t}y zero yield (real, daily)"
    except Exception as e: print("  DE", t, "failed", e)
try:
    for t, s in boe().items(): Y[("UK", t)] = s; SRC[("UK", t)] = f"Bank of England IADB {t}y nominal zero-coupon (real, daily)"
except Exception as e: print("  UK failed", e)
try:
    for t, s in mof().items(): Y[("JP", t)] = s; SRC[("JP", t)] = f"Japan MOF JGB {t}y constant-maturity (real, daily)"
except Exception as e: print("  JP failed", e)
try:
    for t, s in boc().items(): Y[("CA", t)] = s; SRC[("CA", t)] = f"Bank of Canada Valet {'long' if t == 30 else str(t) + 'y'} benchmark (real, daily)"
except Exception as e: print("  CA failed", e)
try:
    for t, s in rba().items(): Y[("AU", t)] = s; SRC[("AU", t)] = f"RBA F2 {t}y interpolated (real, daily)"
except Exception as e: print("  AU failed", e)
for k, s in sorted(Y.items()): print(f"  {k[0]} {k[1]:>2}y  n{len(s):6d}  {s.index[0].date()} -> {s.index[-1].date()}  last {s.iloc[-1]:.3f}")

# FRED monthly long yields: level context + carry correction for the ETF proxies
MON = {}
for c, sid in (("DE", "IRLTLT01DEM156N"), ("UK", "IRLTLT01GBM156N"), ("JP", "IRLTLT01JPM156N"), ("IT", "IRLTLT01ITM156N"),
               ("FR", "IRLTLT01FRM156N"), ("CA", "IRLTLT01CAM156N"), ("AU", "IRLTLT01AUM156N")):
    try: MON[c] = fred(sid, 50)
    except Exception as e: print("  FRED monthly", c, "failed", e)

# ------------------------------------------------------------------ 2. IBKR futures (the trade vehicles; ~18 months)
print("== IBKR futures")
FUT_SPEC = {  # root: (exchange, ccy, face-per-point multiplier used for contract value, nominal CTD mod. duration, label)
    "ZT": ("CBOT", "USD", 2000, 1.9, "US 2y T-note (ZT)"), "ZF": ("CBOT", "USD", 1000, 4.2, "US 5y T-note (ZF)"),
    "ZN": ("CBOT", "USD", 1000, 6.3, "US 10y T-note (ZN)"), "TN": ("CBOT", "USD", 1000, 7.8, "US Ultra 10y (TN)"),
    "ZB": ("CBOT", "USD", 1000, 11.5, "US T-bond (ZB)"), "UB": ("CBOT", "USD", 1000, 15.0, "US Ultra bond (UB)"),
    "GBS": ("EUREX", "EUR", 1000, 1.9, "Euro-Schatz (FGBS)"), "GBM": ("EUREX", "EUR", 1000, 4.6, "Euro-Bobl (FGBM)"),
    "GBL": ("EUREX", "EUR", 1000, 8.2, "Euro-Bund (FGBL)"), "GBX": ("EUREX", "EUR", 1000, 17.0, "Euro-Buxl (FGBX)"),
    "BTP": ("EUREX", "EUR", 1000, 7.3, "Euro-BTP (FBTP)"), "BTS": ("EUREX", "EUR", 1000, 2.2, "Short-term Euro-BTP (FBTS)"),
    "OAT": ("EUREX", "EUR", 1000, 7.9, "Euro-OAT (FOAT)"),
    "JGB": ("OSE.JPN", "JPY", 1000000, 7.0, "JGB 10y (OSE)"),
    "CGB": ("CDE", "CAD", 1000, 7.7, "Canada 10y (CGB)"), "CGF": ("CDE", "CAD", 1000, 4.3, "Canada 5y (CGF)"),
    "YT": ("SNFE", "AUD", None, None, "ASX 3y T-bond (YT)"), "XT": ("SNFE", "AUD", None, None, "ASX 10y T-bond (XT)"),
    "R": ("ICEEU", "GBP", 1000, 7.8, "ICE Long Gilt (R)"),
}
FUT = {}
try:
    import ib_fetch
    from ib_async import ContFuture, Future, util
    if ib_fetch.port_open():
        ib, p = ib_fetch.connect(None, client_id=93)
        try:
            for root, (ex, ccy, *_r) in FUT_SPEC.items():
                try:
                    c = ContFuture(root, ex, currency=ccy)
                    if not ib.qualifyContracts(c): continue
                    bars = ib.reqHistoricalData(c, endDateTime="", durationStr="2 Y", barSizeSetting="1 day", whatToShow="TRADES", useRTH=False, formatDate=1)
                    if not bars and root == "R":            # the Long Gilt ContFuture has a malformed expiry string; ask for the front contract explicitly
                        f = Future("R", lastTradeDateOrContractMonth="202612", exchange="ICEEU", currency="GBP")
                        if ib.qualifyContracts(f):
                            from ib_async import Contract   # ib_async re-sends ICE's 'YYYYMMDD HH:MM:SS GB' expiry, which IBKR rejects (10372): ask by conId alone (as ib_fetch does)
                            f = Contract(secType="FUT", conId=f.conId, exchange="ICEEU", currency="GBP"); c = f
                            bars = ib.reqHistoricalData(f, endDateTime="", durationStr="1 Y", barSizeSetting="1 day", whatToShow="TRADES", useRTH=False, formatDate=1)
                    if bars:
                        df = util.df(bars); idx = pd.DatetimeIndex(pd.to_datetime(df["date"]).dt.tz_localize(None))
                        FUT[root] = {"c": pd.Series(df["close"].values, index=idx), "local": c.localSymbol, "mult": c.multiplier}
                    ib.sleep(0.3)
                except Exception as e:
                    print(f"  {root}: {str(e)[:80]}")
        finally:
            ib.disconnect()
    else:
        print("  IBKR gateway down - futures skipped")
except Exception as e:
    print("  IBKR skipped:", str(e)[:100])
for r_, v in FUT.items(): print(f"  {r_:4} {v['local']:14} n{len(v['c'])} {v['c'].index[0].date()} -> {v['c'].index[-1].date()} last {v['c'].iloc[-1]}")

def clean_ret(s):
    """daily returns with roll-day jumps removed (|r| > 5 robust sd -> NaN) - IBKR continuous futures are not reliably roll-adjusted."""
    r = s.pct_change(); mad = (r - r.median()).abs().median() * 1.4826
    return r.where((r - r.median()).abs() <= 5 * mad)

def fut_yield(root, dur=None):
    """futures-implied yield-change index (bp, cumulative) from roll-cleaned returns: dy = -r / D."""
    c = FUT[root]["c"]
    if root in ("YT", "XT"):                       # ASX quotes 100 - yield: the yield change is exact
        d = -c.diff() * 100; mad = (d - d.median()).abs().median() * 1.4826
        return d.where((d - d.median()).abs() <= 6 * max(mad, 0.5)).fillna(0).cumsum()
    return (-clean_ret(c) / (dur or FUT_SPEC[root][3]) * 1e4).fillna(0).cumsum()

# ---- bring stale official series up to date with the futures (US: FRED lags 1-2 sessions; AU: RBA lags a week) ----
SPLICED = {}
def splice(key, root):
    if root not in FUT or key not in Y: return
    s = Y[key]; last = s.index[-1]
    # empirical duration of the future vs this yield point (5-session changes, 18 months) - the splice uses it
    if root in ("YT", "XT"): dur = None
    else:
        j = pd.concat([FUT[root]["c"].pct_change(5) * 100, s.diff(5) * 100], axis=1, keys=["r", "y"]).dropna().iloc[::5]
        j = j[(j["r"] - j["r"].median()).abs() < 4 * j["r"].std()]
        dur = -float(np.polyfit(j["y"], j["r"], 1)[0]) * 100 if len(j) > 20 else FUT_SPEC[root][3]
    fy = fut_yield(root, dur)
    new = fy[fy.index > last]
    if len(new) == 0 or last not in fy.index: return
    add_ = (new - fy[last]) / 100.0
    Y[key] = pd.concat([s, s.iloc[-1] + add_]); SPLICED[f"{key[0]}{key[1]}y"] = {"via": root, "dur_used": (round(dur, 2) if dur else "exact (100-yield)"), "official_through": last.strftime("%Y-%m-%d"),
                                                                                 "spliced_dates": [d.strftime("%Y-%m-%d") for d in new.index], "spliced_bp": [round(float(v) * 100, 1) for v in add_.values]}
# Brad 2026-11-12 ("update the Macro and curves into current market pricing"): every tenor with a futures vehicle, not just US + AU -
# DE 2/5/10/30 (Schatz/Bobl/Bund/Buxl), CA 5/10 (CGF/CGB), JP 10 (OSE JGB), UK 10 (Long Gilt). The official series lag 1-3 sessions.
for key, root in ((("US", 2), "ZT"), (("US", 5), "ZF"), (("US", 10), "ZN"), (("US", 30), "ZB"), (("AU", 2), "YT"), (("AU", 10), "XT"),
                  (("DE", 2), "GBS"), (("DE", 5), "GBM"), (("DE", 10), "GBL"), (("DE", 30), "GBX"), (("CA", 5), "CGF"), (("CA", 10), "CGB"),
                  (("JP", 10), "JGB"), (("UK", 10), "R")):
    splice(key, root)
if ("AU", 5) in Y and "AU2y" in SPLICED and "AU10y" in SPLICED:          # AU 5y: average of the 3y and 10y futures moves (no 5y future)
    a2, a10 = Y[("AU", 2)], Y[("AU", 10)]; s5 = Y[("AU", 5)]; last = s5.index[-1]
    nd = [d for d in a2.index if d > last and d in a10.index]
    if nd:
        add5 = pd.Series([((a2[d] - a2[last]) + (a10[d] - a10[last])) / 2 for d in nd], index=nd)
        Y[("AU", 5)] = pd.concat([s5, s5.iloc[-1] + add5]); SPLICED["AU5y"] = {"via": "avg(YT, XT)", "official_through": last.strftime("%Y-%m-%d"), "spliced_dates": [d.strftime("%Y-%m-%d") for d in nd]}
for k, v in SPLICED.items(): print(f"  spliced {k:6} via {v['via']}: official through {v['official_through']} + {v.get('spliced_bp', '')} on {v['spliced_dates']}")
try:                                                                       # sanity check of the US 10y splice against the CBOE ^TNX index
    tnx = yahoo("^TNX"); j = pd.concat([Y[("US", 10)], tnx], axis=1, keys=["y", "t"]).dropna().tail(6)
    print("  US10y spliced vs ^TNX (last 6):", [(d.strftime("%m-%d"), round(r["y"], 3), round(r["t"], 3)) for d, r in j.iterrows()])
    SPLICED["US10y_vs_TNX_last6"] = [(d.strftime("%Y-%m-%d"), round(float(r["y"]), 3), round(float(r["t"]), 3)) for d, r in j.iterrows()]
except Exception as e:
    print("  ^TNX check skipped", e)

# ------------------------------------------------------------------ 3. IT / FR proxies (ETF -> implied yield index), calibrated + validated
print("== IT / FR proxies")
PROXY = {"IT": ("IITB.MI", "BTP"), "FR": ("IFRB.AS", "OAT"), "DEETF": ("IS0L.DE", "GBL")}
PX = {k: yahoo(v[0]) for k, v in PROXY.items()}
PVAL = {}
for k, (etf, froot) in PROXY.items():
    rec = {"etf": etf, "future": froot}
    if froot in FUT:
        j = pd.concat([clean_ret(PX[k]), clean_ret(FUT[froot]["c"])], axis=1, keys=["e", "f"]).dropna()
        j5 = pd.concat([PX[k].pct_change(5), FUT[froot]["c"].pct_change(5)], axis=1, keys=["e", "f"]).dropna().iloc[::5]
        j5 = j5[(j5["f"] - j5["f"].median()).abs() < 5 * j5["f"].std()]
        beta = float(np.polyfit(j5["f"], j5["e"], 1)[0]); rec.update({"n": len(j), "corr_daily": round(float(j["e"].corr(j["f"])), 3),
                     "corr_5d": round(float(j5["e"].corr(j5["f"])), 3), "beta_5d": round(beta, 3), "dur_cal": round(beta * FUT_SPEC[froot][3], 2)})
    else:
        rec.update({"dur_cal": {"IT": 6.7, "FR": 7.8, "DEETF": 7.3}[k], "note": "future unavailable - nominal duration"})
    PVAL[k] = rec; print(f"  {k:5} {etf:8} vs F{froot}: {rec}")
# German ETF also validated against the REAL Bundesbank 10y (does the implied-yield method recover real yield changes?)
def deglitch(r):
    """remove one-day bad prints: a > 6-MAD move fully reversed the next day (e.g. IITB.MI 2014-07-14/15)."""
    r = r.copy(); mad = (r - r.median()).abs().median() * 1.4826; big = (r.abs() > 6 * mad)
    for i in np.flatnonzero(big.values[:-1]):
        a, b = r.iloc[i], r.iloc[i + 1]
        if big.iloc[i + 1] and np.sign(a) != np.sign(b) and abs(a + b) < 0.3 * min(abs(a), abs(b)): r.iloc[i] = r.iloc[i + 1] = 0.0
    return r
def implied_yield_index(px, dur, carry_series):
    r = deglitch(px.pct_change())
    carry = carry_series.reindex(carry_series.index.union(px.index)).ffill().bfill().reindex(px.index) / 100.0 / 252.0   # daily coupon/carry accrual in a total-return price
    dy = (-(r - carry) / dur) * 1e4                                                                    # bp
    return dy.fillna(0).cumsum()                                                                      # bp index (level arbitrary; changes are what matter)
IMP = {"IT": implied_yield_index(PX["IT"], PVAL["IT"]["dur_cal"], MON.get("IT", pd.Series(3.5, index=PX["IT"].index))),
       "FR": implied_yield_index(PX["FR"], PVAL["FR"]["dur_cal"], MON.get("FR", pd.Series(3.0, index=PX["FR"].index))),
       "DE": implied_yield_index(PX["DEETF"], PVAL["DEETF"]["dur_cal"], MON.get("DE", pd.Series(2.5, index=PX["DEETF"].index)))}
jde = pd.concat([IMP["DE"].diff(5), Y[("DE", 10)].diff(5) * 100], axis=1, keys=["p", "r"]).dropna().iloc[::5]
PVAL["DEETF"]["vs_bbk10_corr_5d"] = round(float(jde["p"].corr(jde["r"])), 3)
PVAL["DEETF"]["vs_bbk10_beta_5d"] = round(float(np.polyfit(jde["r"], jde["p"], 1)[0]), 2)
print(f"  DE ETF implied-yield vs Bundesbank 10y (5d changes): corr {PVAL['DEETF']['vs_bbk10_corr_5d']} beta {PVAL['DEETF']['vs_bbk10_beta_5d']}")
# proxy country spreads (duration-neutral, like rates_universe): d(spread) = dy_country - dy_DE, both from the same iShares family
PSPR = {}
for c in ("IT", "FR"):
    PSPR[c] = pd.concat([IMP[c].diff(), IMP["DE"].diff()], axis=1, keys=["a", "b"]).dropna().pipe(lambda d: (d["a"] - d["b"]).cumsum())
    if c == "IT" and "BTP" in FUT and "GBL" in FUT or c == "FR" and "OAT" in FUT and "GBL" in FUT:
        fr = "BTP" if c == "IT" else "OAT"
        ffs = pd.concat([clean_ret(FUT[fr]["c"]), clean_ret(FUT["GBL"]["c"])], axis=1, keys=["a", "b"]).dropna()
        fsp = (-ffs["a"] / FUT_SPEC[fr][3] + ffs["b"] / FUT_SPEC["GBL"][3]) * 1e4          # futures-implied spread change, bp
        jj = pd.concat([PSPR[c].diff(), fsp], axis=1, keys=["p", "f"]).dropna()
        j5 = pd.concat([PSPR[c].diff(5), fsp.rolling(5).sum()], axis=1, keys=["p", "f"]).dropna().iloc[::5]
        PVAL[c]["spread_vs_futures"] = {"n": len(jj), "corr_daily": round(float(jj["p"].corr(jj["f"])), 3), "corr_5d": round(float(j5["p"].corr(j5["f"])), 3),
                                        "beta_5d": round(float(np.polyfit(j5["f"], j5["p"], 1)[0]), 2)}
        print(f"  {c}-DE proxy spread vs futures-implied spread: {PVAL[c]['spread_vs_futures']}")

# ------------------------------------------------------------------ 4. the event-study engine
def pct_rank_causal(x, win):
    """percentile (0-100) of x[t] within x[t-win..t-1] (causal)."""
    a = x.values; out = np.full(len(a), np.nan)
    for i in range(win, len(a)):
        w = a[i - win:i]; w = w[np.isfinite(w)]
        if len(w) > win // 2 and np.isfinite(a[i]): out[i] = 100.0 * (w < a[i]).mean() + 50.0 * (w == a[i]).mean()
    return pd.Series(out, index=x.index)

def features(s, w21=504):
    f = pd.DataFrame({"x": s})
    f["ma21"], f["ma65"], f["ma200"] = s.rolling(21).mean(), s.rolling(65).mean(), s.rolling(200).mean()
    for k in (5, 21, 65): f[f"ch{k}"] = s.diff(k)
    f["p21"] = pct_rank_causal(f["ch21"], w21)                        # causal 2-year percentile of the 21-session change (futures: 1 year)
    f["p5"] = pct_rank_causal(f["ch5"], 252)                          # causal 1-year percentile of the 5-session change
    f["hi21"] = s >= s.rolling(21).max(); f["lo21"] = s <= s.rolling(21).min()
    f["hi65"] = s >= s.rolling(65).max(); f["lo65"] = s <= s.rolling(65).min()
    return f

SETUP_TXT = {
    "state": "STATE MATCH - same side of the 200d MA and of the 65d MA as today, and the 21-session change within +/-15 percentile points of today's (causal 2-year percentile)",
    "hi65": "65-SESSION HIGH close (momentum breakout) - continuation test",
    "hi21": "21-SESSION HIGH close - continuation test",
    "blowoff": "BLOW-OFF - 21-session high close AND 5-session change in the top decile of the prior year (regime_protocol 'blowoff' rule) - continuation test",
    "washout": "WASHOUT - 21-session low close AND 5-session change in the bottom decile of the prior year (regime_protocol 'washout' rule) - reversal-up test",
    "lo65": "65-SESSION LOW close - reversal-up test",
    "dip_up": "DIP IN AN UPTREND - above the 200d MA with the 65d MA above the 200d, 5-session change in the bottom quintile of the prior year - buy-the-dip test",
}
def masks(f, t):
    """t = the CURRENT-state row (from the same series, or from the futures when the history is a proxy)."""
    m = {}
    if np.isfinite(t["ma200"]) and np.isfinite(t["p21"]):
        m["state"] = (np.sign(f["x"] - f["ma200"]) == np.sign(t["x"] - t["ma200"])) & (np.sign(f["x"] - f["ma65"]) == np.sign(t["x"] - t["ma65"])) & ((f["p21"] - t["p21"]).abs() <= 15)
    m["hi65"] = f["hi65"]; m["hi21"] = f["hi21"]
    m["blowoff"] = f["hi21"] & (f["p5"] >= 90); m["washout"] = f["lo21"] & (f["p5"] <= 10); m["lo65"] = f["lo65"]
    m["dip_up"] = (f["x"] > f["ma200"]) & (f["ma65"] > f["ma200"]) & (f["p5"] <= 20)
    return m

def fwd(s, h):
    """forward change over h sessions; NaN if the window spans a data gap (> h*2+10 calendar days)."""
    v = s.shift(-h) - s
    span = pd.Series(s.index, index=s.index).shift(-h) - pd.Series(s.index, index=s.index)
    return v.where(span <= pd.Timedelta(days=2 * h + 10))

def deoverlap(idx_bool):
    pos = np.flatnonzero(idx_bool.values); keep = []; last = -10 ** 9
    for p in pos:
        if p - last >= DEOVERLAP: keep.append(p); last = p
    return keep

def stats(vals):
    vals = np.asarray([v for v in vals if np.isfinite(v)])
    if len(vals) == 0: return {"n": 0, "win": None, "med": None, "mean": None}
    return {"n": int(len(vals)), "win": round(100.0 * (vals > 0).mean(), 1), "med": round(float(np.median(vals)), 2), "mean": round(float(vals.mean()), 2)}

def study(s, mask, sign=1, unit_mult=1.0):
    """s: series (bp-level or %-level). returns per-horizon + regime stats in the TRADE direction (sign)."""
    out = {"h": {}, "reg": {}}
    ev_pos = deoverlap(mask.fillna(False))
    dates = s.index
    for h in HZS:
        fw = fwd(s, h) * sign * unit_mult
        ev = [fw.iloc[p] for p in ev_pos]
        base = fw.dropna()
        e, b = stats(ev), stats(base.values)
        edge = round(e["win"] - b["win"], 1) if e["win"] is not None and b["win"] is not None else None
        out["h"][h] = {**e, "base": b["win"], "base_med": b["med"], "edge": edge}
        regs = {}
        for lbl, d0 in (("full", None), ("since_2025", REG1), ("since_2026_03", REG2)):
            evd = [fw.iloc[p] for p in ev_pos if d0 is None or dates[p] >= pd.Timestamp(d0)]
            bd = base if d0 is None else base[base.index >= pd.Timestamp(d0)]
            ee, bb = stats(evd), stats(bd.values)
            regs[lbl] = {"n": ee["n"], "win": ee["win"], "med": ee["med"], "base": bb["win"],
                         "edge": (round(ee["win"] - bb["win"], 1) if ee["win"] is not None and bb["win"] is not None else None)}
        out["reg"][h] = regs
    out["n_events_total"] = len(ev_pos)
    out["last_events"] = [dates[p].strftime("%Y-%m-%d") for p in ev_pos[-5:]]
    return out

def describe(f, unit):
    t = f.iloc[-1]; x = t["x"]
    d = lambda a: None if not np.isfinite(a) else round(float(a), 1)
    return {"asof": f.index[-1].strftime("%Y-%m-%d"), "level": round(float(x), 3), "unit": unit,
            "vs_ma21": d(x - t["ma21"]), "vs_ma65": d(x - t["ma65"]), "vs_ma200": d(x - t["ma200"]),
            "ch5": d(t["ch5"]), "ch21": d(t["ch21"]), "ch65": d(t["ch65"]),
            "pct_ch21_2y": d(t["p21"]), "pct_ch21_full": d(100.0 * (f["ch21"].dropna() < t["ch21"]).mean()) if np.isfinite(t["ch21"]) else None,
            "pct_ch5_1y": d(t["p5"]),
            "at_21_high": bool(t["hi21"]), "at_21_low": bool(t["lo21"]), "at_65_high": bool(t["hi65"]), "at_65_low": bool(t["lo65"])}

# ------------------------------------------------------------------ 5. the instrument list
# DV01 helpers
EST_DV01 = {"R": 66.0}      # ICE Long Gilt: GBP 100k notional 4% coupon, CTD ~9-10y at ~5.2% -> price ~91, mod-dur ~7.3 -> ~GBP 66/bp (ESTIMATE - IBKR served no price)
def dv01(root):
    if root in ("YT", "XT"):   # ASX: price = 100 - yield; 6% coupon semiannual, A$100k face, 3y / 10y
        if root not in FUT: return None
        y = (100 - float(FUT[root]["c"].iloc[-1])) / 100; n = 6 if root == "YT" else 20
        pv = lambda yy: sum(3000 / (1 + yy / 2) ** k for k in range(1, n + 1)) + 100000 / (1 + yy / 2) ** n
        return round(pv(y - 0.00005) - pv(y + 0.00005), 1)
    ex, ccy, mult, dur, _ = FUT_SPEC[root]
    px = float(FUT[root]["c"].iloc[-1]) if root in FUT else None
    if px is None and root in EST_DV01: return EST_DV01[root]           # no IBKR price: textbook estimate, flagged in the text
    if px is None or dur is None: return None
    return round(px * mult * dur / 1e4, 1)
MARGIN = {}
try:                                   # read risk_model.FUT_MARGIN without importing (no side effects)
    import ast, re as _re
    _src = (ROOT / "risk_model.py").read_text(encoding="utf-8")
    MARGIN = ast.literal_eval(_re.search(r"FUT_MARGIN\s*=\s*(\{.*?\})", _src, _re.S).group(1))
except Exception:
    MARGIN = {"ZB": 4500, "ZN": 2000, "ZF": 1200}
def margin_txt(root): return (f"~${MARGIN[root]:,}/ct (risk_model.FUT_MARGIN)" if root in MARGIN else "not in risk_model.FUT_MARGIN - check IBKR")

# vehicles per (country, tenor): future root(s) that best express that point
VEH = {("US", 2): "ZT", ("US", 5): "ZF", ("US", 10): "ZN", ("US", 30): "ZB", ("DE", 2): "GBS", ("DE", 5): "GBM", ("DE", 10): "GBL", ("DE", 30): "GBX",
       ("UK", 5): None, ("UK", 10): "R", ("UK", 20): "R", ("JP", 10): "JGB", ("JP", 30): None, ("JP", 2): None, ("JP", 5): None, ("JP", 20): None,
       ("CA", 2): None, ("CA", 5): "CGF", ("CA", 10): "CGB", ("CA", 30): None, ("AU", 2): "YT", ("AU", 5): "YT", ("AU", 10): "XT", ("IT", 10): "BTP", ("FR", 10): "OAT"}
VEH_NOTE = {("UK", 5): "ICE Medium/Short Gilt futures (thin; no data served) - or cash gilts / SONIA swaps", ("UK", 20): "no 20y future - Long Gilt (R) is the closest; or cash/swaps",
            ("JP", 30): "OSE super-long JGB futures are illiquid - express via cash 30y JGB or JPY swaps", ("JP", 2): "no liquid 2y JGB future - cash/TONA swaps",
            ("JP", 5): "OSE 5y JGB future is thin - cash/swaps", ("JP", 20): "cash/swaps", ("CA", 2): "Montreal CGZ 2y future is thin - cash/swaps",
            ("CA", 30): "Montreal LGB 30y future is thin - cash/swaps", ("AU", 2): "ASX 3y (YT) is the liquid front contract - a 3y proxy for the 2y point",
            ("AU", 5): "ASX 3y (YT) / 5y cash - no liquid 5y future"}

IDEAS = []
def add(kind, iid, name, country, s, unit, sign, vehicle, dv01_txt, src, caveat, prim_h, trade_word, state_series=None):
    s = s.dropna(); s = s[~s.index.duplicated(keep="last")].sort_index()
    if len(s) < 600: print(f"  skip {iid}: only {len(s)} obs"); return
    f = features(s)
    if state_series is not None:            # proxy history, but the CURRENT setup is read off the real trade instrument (futures)
        fs = features(state_series.dropna(), w21=250); t = fs.iloc[-1]
        cur = {**describe(fs, unit), "state_from": "IBKR futures-implied series (the trade vehicle)", "proxy_view": describe(f, unit)}
        ms = masks(f, t); msf = masks(fs, t)
        firing = [k for k, m in msf.items() if k != "state" and bool(m.iloc[-1])]
    else:
        cur = describe(f, unit); ms = masks(f, f.iloc[-1])
        firing = [k for k, m in ms.items() if k != "state" and bool(m.iloc[-1])]
    tests = ["state"] + firing
    for sk in tests:
        if sk not in ms: continue
        res = study(s, ms[sk], sign)
        IDEAS.append({"id": f"{iid}__{sk}", "kind": kind, "instrument": name, "country": country, "setup_key": sk, "setup_rule": SETUP_TXT[sk],
                      "direction": trade_word, "unit": unit, "vehicle": vehicle, "dv01": dv01_txt, "current": cur, "firing_today": firing,
                      "primary_h": prim_h, "res": res, "source": src, "caveat": caveat, "history_from": s.index[0].strftime("%Y-%m-%d"), "sigma_h": round(float(s.diff(prim_h).rolling(252).std().iloc[-1]), 2), "_series": s * sign})

print("== building instruments + running event studies")
# (b) outrights: yields up
for (c, t), s in sorted(Y.items()):
    root = VEH.get((c, t))
    if root:
        dv = dv01(root); lbl = FUT_SPEC[root][4]; mul = FUT_SPEC[root][2]
        veh = f"SELL {lbl}" + (f" (contract value ~{float(FUT[root]['c'].iloc[-1]) * mul:,.0f} {FUT_SPEC[root][1]})" if root in FUT and mul else "")
        how = ("exact bond math: 6% coupon, A$100k, yield = 100 - price" if root in ("YT", "XT") else
               "ESTIMATE - IBKR served no price" if root not in FUT else f"price x face x CTD mod-dur {FUT_SPEC[root][3]}; approx")
        dvt = (f"DV01 ~{dv:,} {FUT_SPEC[root][1]}/bp per contract ({how})" if dv else "DV01 n/a (no IBKR price)") + f" | margin {margin_txt(root)}"
    else:
        veh = f"short {c} {t}y via {VEH_NOTE.get((c, t), 'cash / swaps')}"; dvt = "n/a (no liquid future)"
    add("outright", f"{c}{t}y_up", f"{c} {t}y yield", c, s * 100, "bp", 1, veh, dvt, SRC[(c, t)], "", 10, "yields UP (short duration)")
# IT / FR outright proxies (implied yield index in bp)
for c in ("IT", "FR"):
    root = "BTP" if c == "IT" else "OAT"; dv = dv01(root)
    add("outright", f"{c}10y_up", f"{c} 10y yield (ETF-implied)", c, IMP[c], "bp", 1, f"SELL {FUT_SPEC[root][4]}",
        (f"DV01 ~{dv:,} EUR/bp per contract (approx)" if dv else "DV01 n/a") + f" | margin {margin_txt(root)}",
        f"PROXY: {PROXY[c][0]} total-return price -> implied yield change (-r/D + carry), D calibrated to F{root} = {PVAL[c]['dur_cal']}",
        f"Proxy: all-maturity {c} govt ETF, not a 10y point; daily corr to F{root} {PVAL[c].get('corr_daily')}, 5d corr {PVAL[c].get('corr_5d')}. Level is an index, not a yield. "
        f"Current setup is read off the F{root} futures-implied yield (IBKR, since {FUT[root]['c'].index[0].date() if root in FUT else 'n/a'}); the history test runs on the proxy.", 10, "yields UP (short duration)",
        state_series=(fut_yield(root) if root in FUT else None))

# (a) curves: steeper
CURVES = [("US", 2, 10), ("US", 5, 30), ("US", 10, 30), ("US", 2, 30), ("DE", 2, 10), ("DE", 5, 30), ("DE", 10, 30), ("DE", 2, 30),
          ("UK", 5, 10), ("UK", 10, 20), ("UK", 5, 20), ("JP", 2, 10), ("JP", 5, 30), ("JP", 10, 30), ("JP", 10, 20),
          ("CA", 2, 10), ("CA", 5, 30), ("CA", 10, 30), ("AU", 2, 10), ("AU", 5, 10)]
for c, a, b in CURVES:
    if (c, a) not in Y or (c, b) not in Y: continue
    sa, sb = Y[(c, a)], Y[(c, b)]
    sl = (pd.concat([sa, sb], axis=1, keys=["a", "b"]).dropna().pipe(lambda d: d["b"] - d["a"])) * 100
    ra, rb = VEH.get((c, a)), VEH.get((c, b))
    if ra and rb and ra != rb and dv01(ra) and dv01(rb):
        da, db = dv01(ra), dv01(rb); n = db / da
        veh = f"STEEPENER: BUY {n:.2f} {FUT_SPEC[ra][4]} per 1 SELL {FUT_SPEC[rb][4]} (DV01-neutral)"
        dvt = f"DV01s used: {ra} ~{da} / {rb} ~{db} {FUT_SPEC[ra][1]}/bp (price x face x CTD dur; approx) | margins: {ra} {margin_txt(ra)}; {rb} {margin_txt(rb)}"
    else:
        veh = f"STEEPENER {c} {a}s{b}s: buy {a}y / sell {b}y DV01-neutral - " + "; ".join(x for x in (VEH_NOTE.get((c, a)), VEH_NOTE.get((c, b))) if x) or "cash/swaps"
        dvt = "futures DV01 ratio n/a for at least one leg (no liquid future / no price)"
    add("curve", f"{c}_{a}s{b}s_steep", f"{c} {a}s{b}s", c, sl, "bp", 1, veh, dvt, f"{SRC[(c, a)]} ; {SRC[(c, b)]}",
        ("UK has no 2y/30y in the BoE IADB zero curve - nearest tenors used. " if c == "UK" else "") + ("Canada 'long' = BoC long benchmark (~30y). " if c == "CA" and b == 30 else "") +
        ("JP history includes QE/YCC years (2013-2023) when the curve was pinned. " if c == "JP" else ""), 21, "curve STEEPER")

# (c) country spreads: wider (vigilantes sell the weaker credit)
def realspread(ca, cb, t):
    return (pd.concat([Y[(ca, t)], Y[(cb, t)]], axis=1, keys=["a", "b"]).dropna().pipe(lambda d: d["a"] - d["b"])) * 100
for ca, t, ra in (("UK", 10, "R"), ("US", 10, "ZN")):
    if (ca, t) in Y and ("DE", t) in Y:
        da, db = dv01(ra), dv01("GBL")
        veh = (f"SELL 1 {FUT_SPEC[ra][4]} / BUY Euro-Bund (FGBL) in the ratio DV01({ra}) / DV01(FGBL) measured in ONE currency "
               f"(~{da} {FUT_SPEC[ra][1]} x {FUT_SPEC[ra][1]}EUR / {db} EUR; unconverted ratio {da / db:.2f}) - FX-hedge the notional") if da and db else f"sell {ca} 10y / buy Bund 10y DV01-neutral"
        add("spread", f"{ca}-DE_10y_wider", f"{ca} 10y - Bund 10y spread", ca, realspread(ca, "DE", t), "bp", 1, veh,
            (f"DV01s ~{da} {FUT_SPEC[ra][1]} / ~{db} EUR per bp (approx; cross-currency)" + (" - Long Gilt DV01 is an ESTIMATE (no IBKR price)" if ra not in FUT else "")) if da and db else "n/a",
            f"{SRC[(ca, t)]} ; {SRC[('DE', t)]}", "Cross-market spread - also carries FX/hedge cost; zero-coupon (UK/DE) vs par (US) points.", 21, "spread WIDER")
for c in ("IT", "FR"):
    root = "BTP" if c == "IT" else "OAT"; da, db = dv01(root), dv01("GBL")
    add("spread", f"{c}-DE_10y_wider", f"{c} 10y - Bund spread (ETF-implied)", c, PSPR[c], "bp", 1,
        f"SELL 1 {FUT_SPEC[root][4]} / BUY {da / db:.2f} Euro-Bund (FGBL) (DV01-neutral)" if da and db else "sell BTP/OAT, buy Bund DV01-neutral",
        f"DV01s ~{da} / ~{db} EUR/bp (approx)" if da and db else "n/a",
        f"PROXY: {PROXY[c][0]} vs IS0L.DE (both iShares all-maturity, total return) -> duration-neutral spread index",
        f"Proxy spread vs futures-implied F{root}-FGBL spread: {PVAL[c].get('spread_vs_futures')}. All-maturity ETFs, not 10y points. "
        "Current setup is read off the futures-implied spread (IBKR); the history test runs on the proxy.", 21, "spread WIDER",
        state_series=((pd.concat([fut_yield(root), fut_yield("GBL")], axis=1).dropna().pipe(lambda d: d.iloc[:, 0] - d.iloc[:, 1])) if root in FUT and "GBL" in FUT else None))

# ------------------------------------------------------------------ 6. score, filter, drift, regime, cluster
for I in IDEAS:
    h = I["primary_h"]; r = I["res"]["h"][h]; reg = I["res"]["reg"][h]
    n, edge, med, base = r["n"], r["edge"], r["med"], r["base"]
    I["score"] = round(edge * n / (n + SHRINK), 2) if edge is not None else None
    fails = []
    if n < MIN_N: fails.append(f"n {n} < {MIN_N}")
    if edge is None or edge < MIN_EDGE: fails.append(f"edge {edge} < +{MIN_EDGE}")
    if med is None or med <= 0: fails.append(f"median {med} <= 0 in trade direction")
    other = [I["res"]["h"][hh]["edge"] for hh in HZS if hh != h]
    I["consistent_all_h"] = all(e is not None and e > 0 for e in other) and edge is not None and edge > 0
    drift = [lbl for lbl in ("full", "since_2025", "since_2026_03") if (reg[lbl]["base"] or 0) > 60]
    I["drift_flag"] = drift
    re25, re26 = reg["since_2025"], reg["since_2026_03"]
    works = {"full": (edge or -99) >= MIN_EDGE, "since_2025": re25["n"] >= 5 and (re25["edge"] or -99) >= MIN_EDGE, "since_2026_03": re26["n"] >= 3 and (re26["edge"] or -99) >= MIN_EDGE}
    I["regime_works"] = works
    I["regime_flag"] = ("works ONLY in " + ", ".join(k for k, v in works.items() if v)) if sum(works.values()) == 1 else ("fails in every window" if not any(works.values()) else "")
    if works["full"] and re25["n"] >= 5 and (re25["edge"] or 0) < 0: I["regime_flag"] = (I["regime_flag"] + "; " if I["regime_flag"] else "") + "NEGATIVE edge since 2025"
    I["fails"] = fails; I["pass"] = not fails
    # robustness tier: A = passes AND agrees at all three horizons AND holds since 2025 (edge >= +3, n >= 8) ; B = passes, fails a robustness check ; C = fails
    rob = I["consistent_all_h"] and re25["n"] >= 8 and (re25["edge"] or -99) >= MIN_EDGE
    I["tier"] = "C" if fails else ("A" if rob else "B")
print(f"  tested {len(IDEAS)} setups on {len(set(i['instrument'] for i in IDEAS))} instruments; {sum(i['pass'] for i in IDEAS)} pass the filter")

# cluster the survivors: 60-session correlation of daily changes (trade direction) > 0.85 -> one trade
surv = sorted([i for i in IDEAS if i["pass"]], key=lambda z: -z["score"])
par = {i["id"]: i["id"] for i in surv}
def find(a):
    while par[a] != a: par[a] = par[par[a]]; a = par[a]
    return a
CORR = {}
for i1 in range(len(surv)):
    for i2 in range(i1 + 1, len(surv)):
        a, b = surv[i1], surv[i2]
        j = pd.concat([a["_series"].diff(), b["_series"].diff()], axis=1).dropna().tail(60)
        cc = float(j.iloc[:, 0].corr(j.iloc[:, 1])) if len(j) >= 40 else 0.0
        if a["instrument"] == b["instrument"] or cc > 0.85:
            par[find(b["id"])] = find(a["id"]); CORR[(a["id"], b["id"])] = round(cc, 2)
cl_id = {};
for i in surv:
    root_ = find(i["id"]); cl_id.setdefault(root_, len(cl_id) + 1); i["cluster"] = cl_id[root_]
for i in IDEAS:
    if not i["pass"]: i["cluster"] = None

# ------------------------------------------------------------------ 7. seasonality: US 10y + 2s10s, late Sep -> Oct
print("== seasonality")
def season(s, name):
    s = s.dropna(); rows = []
    for yr in range(s.index[0].year + 1, 2026):
        def at(md):
            ix = s.index[s.index <= pd.Timestamp(f"{yr}-{md}")]
            return (ix[-1], s[ix[-1]]) if len(ix) else (None, np.nan)
        d22, v22 = at("09-22"); d30, v30 = at("09-30"); d31, v31 = at("10-31")
        rows.append({"year": yr, "sep22_to_sep30": round((v30 - v22) * 100, 1), "oct": round((v31 - v30) * 100, 1), "sep22_to_oct31": round((v31 - v22) * 100, 1)})
    df = pd.DataFrame(rows).dropna()
    # base: every 28-session window in the same years (all months), % up
    ch = (s.shift(-28) - s).dropna() * 100
    def summ(d, col):
        v = d[col].values
        return {"n": int(len(v)), "mean": round(float(v.mean()), 1), "median": round(float(np.median(v)), 1), "pct_up": round(100.0 * (v > 0).mean(), 1)}
    out = {"series": name, "windows": {}}
    for lbl, d in (("all", df), ("last_20y", df[df.year >= 2006]), ("last_10y", df[df.year >= 2016])):
        out["windows"][lbl] = {c: summ(d, c) for c in ("sep22_to_sep30", "oct", "sep22_to_oct31")}
        yrs0 = int(d.year.min()); cb = ch[ch.index.year >= yrs0]
        out["windows"][lbl]["base_any_28_sessions"] = {"pct_up": round(100.0 * (cb > 0).mean(), 1), "median": round(float(cb.median()), 1), "n": int(len(cb))}
    out["by_year_last15"] = df[df.year >= 2011].to_dict("records")
    return out
SEAS = {"US10y": season(Y[("US", 10)], "US 10y (FRED DGS10), bp"),
        "US2s10s": season((pd.concat([Y[("US", 2)], Y[("US", 10)]], axis=1).dropna().pipe(lambda d: d.iloc[:, 1] - d.iloc[:, 0])), "US 2s10s (FRED DGS10-DGS2), bp")}
for k, v in SEAS.items():
    for lbl, w in v["windows"].items():
        print(f"  {k:8} {lbl:9} Oct: mean {w['oct']['mean']:+5.1f} med {w['oct']['median']:+5.1f} up {w['oct']['pct_up']:4.1f}% n{w['oct']['n']} | Sep22->Oct31 mean {w['sep22_to_oct31']['mean']:+5.1f} med {w['sep22_to_oct31']['median']:+5.1f} up {w['sep22_to_oct31']['pct_up']:4.1f}% | base any-28s up {w['base_any_28_sessions']['pct_up']}%")

# ------------------------------------------------------------------ 8. futures context (actual trade vehicles)
FUTCTX = {}
for root, v in FUT.items():
    c = v["c"]; r = clean_ret(c)
    FUTCTX[root] = {"label": FUT_SPEC[root][4], "local": v["local"], "last": float(c.iloc[-1]), "asof": c.index[-1].strftime("%Y-%m-%d"),
                    "ret5_pct": round(float((1 + r.tail(5).fillna(0)).prod() - 1) * 100, 2), "ret21_pct": round(float((1 + r.tail(21).fillna(0)).prod() - 1) * 100, 2),
                    "dv01": dv01(root), "margin": margin_txt(root)}
# empirical duration check: futures 5d returns vs the real yield of the matching point
EMP = {}
for (c, t), root in VEH.items():
    if root and root in FUT and (c, t) in Y and root not in ("YT", "XT"):
        j = pd.concat([FUT[root]["c"].pct_change(5) * 100, Y[(c, t)].diff(5) * 100], axis=1, keys=["r", "y"]).dropna().iloc[::5]
        j = j[(j["r"] - j["r"].median()).abs() < 4 * j["r"].std()]
        if len(j) > 20:
            b = float(np.polyfit(j["y"], j["r"], 1)[0]); EMP[f"{root}~{c}{t}y"] = {"n": len(j), "corr": round(float(j["r"].corr(j["y"])), 3), "emp_dur_vs_point": round(-b * 100, 2), "nominal_dur": FUT_SPEC[root][3]}
for k, v in EMP.items(): print(f"  emp dur {k:12} {v}")

# existing house curve indices (rates_universe) - cross-check of the latest US / DE curve moves
XCHK = {}
try:
    rc = json.loads((ROOT / "web" / "data" / "rates_curves.json").read_text(encoding="utf-8"))
    for k in ("US_2s10s", "US_5s30s", "US_10s30s", "DE_2s10s", "DE_5s30s", "DE_10s30s"):
        cv = rc["curves"].get(k)
        if cv: XCHK[k] = {"asof": cv["d"][-1], "bp5_index": cv["bp5"], "bp21_index": cv["bp21"]}
except Exception as e:
    print("  rates_curves.json cross-check skipped:", e)

# ------------------------------------------------------------------ 9. thesis text + JSON
def fmt(x, nd=1, plus=True):
    return "n/a" if x is None else (f"{x:+.{nd}f}" if plus else f"{x:.{nd}f}")
def thesis(I):
    h = I["primary_h"]; r = I["res"]["h"][h]; g = I["res"]["reg"][h]; cur = I["current"]
    trend = "above" if (cur["vs_ma200"] or 0) > 0 else "below"
    s = (f"{I['instrument']} is {fmt(cur['ch21'])} bp over 21 sessions ({fmt(cur['ch5'])} bp in 5; 21d change at the {fmt(cur['pct_ch21_2y'], 0, False)}th pct of the last two years), "
         f"{trend} its 200d MA by {fmt(abs(cur['vs_ma200'] or 0), 1, False)} bp" + (", at a 65-session high" if cur["at_65_high"] else ", at a 65-session low" if cur["at_65_low"] else "") + ". "
         f"Setup tested: {I['setup_rule'].split(' - ')[0].lower()}. Over {h} sessions the {I['direction']} side won {fmt(r['win'], 0, False)}% of {r['n']} de-overlapped events vs a {fmt(r['base'], 0, False)}% base "
         f"(edge {fmt(r['edge'])} pts, median {fmt(r['med'])} bp). Since 2025: {fmt(g['since_2025']['win'], 0, False)}% (n{g['since_2025']['n']}) vs base {fmt(g['since_2025']['base'], 0, False)}%; "
         f"since Mar-2026: {fmt(g['since_2026_03']['win'], 0, False)}% (n{g['since_2026_03']['n']}) vs base {fmt(g['since_2026_03']['base'], 0, False)}%. ")
    if I["pass"]:
        s += "PASSES the house filter" + (f" but the base rate itself is > 60% ({', '.join(I['drift_flag'])}) - part of this is drift" if I["drift_flag"] else "") + (f"; {I['regime_flag']}" if I["regime_flag"] else "") + ("; horizons disagree" if not I["consistent_all_h"] else "") + "."
    else:
        s += "FAILS: " + "; ".join(I["fails"]) + "."
    return s

ideas_out = []
for I in sorted(IDEAS, key=lambda z: (z["tier"], -(z["score"] if z["score"] is not None else -99))):
    h = I["primary_h"]
    ideas_out.append({"id": I["id"], "kind": I["kind"], "instrument": I["instrument"], "country": I["country"], "direction": I["direction"],
                      "vehicle": I["vehicle"], "dv01": I["dv01"], "current_setup": I["current"], "setups_firing_today": I["firing_today"],
                      "setup_key": I["setup_key"], "setup_rule": I["setup_rule"], "primary_horizon": h,
                      "n": I["res"]["h"][h]["n"], "win": I["res"]["h"][h]["win"], "base": I["res"]["h"][h]["base"], "edge": I["res"]["h"][h]["edge"],
                      "median_fwd": I["res"]["h"][h]["med"], "median_unit": "bp",
                      "by_horizon": I["res"]["h"], "regime": I["res"]["reg"][h], "regime_all_h": I["res"]["reg"], "last_events": I["res"]["last_events"],
                      "drift_flag_base_gt_60": I["drift_flag"], "regime_flag": I["regime_flag"], "consistent_all_horizons": I["consistent_all_h"],
                      "score": I["score"], "pass": I["pass"], "tier": I["tier"], "fails": I["fails"], "cluster": I["cluster"], "thesis": thesis(I),
                      "source": I["source"], "proxy_caveat": I["caveat"], "history_from": I["history_from"], "sigma_h": I.get("sigma_h")})
out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "asof": TODAY,
       "method": {"horizons": HZS, "primary_horizon": "10 sessions for outrights (house single-name time rung), 21 for curves/spreads (pair time rung)",
                  "deoverlap_sessions": DEOVERLAP, "filter": f"n >= {MIN_N}, edge >= +{MIN_EDGE} pts, median > 0 in trade direction (primary horizon, full history)",
                  "score": f"edge x n/(n+{SHRINK})", "base": "all days of the same series, same horizon, same direction", "drift_flag": "base > 60% in the trade direction (full / since 2025 / since Mar-2026)",
                  "cluster": "60-session correlation of daily changes > 0.85 (or same instrument) = one trade", "setups": SETUP_TXT,
                  "curves": "built from REAL yields (bp slope) where official daily yields exist; IT/FR from ETF proxies with the rates_universe duration-neutral method (never a price ratio)"},
       "data": {"yields": {f"{c}{t}y": {"source": SRC[(c, t)], "from": Y[(c, t)].index[0].strftime("%Y-%m-%d"), "to": Y[(c, t)].index[-1].strftime("%Y-%m-%d"), "last": round(float(Y[(c, t)].iloc[-1]), 3)} for (c, t) in sorted(Y)},
                "monthly_context_FRED": {c: {"last": round(float(s.iloc[-1]), 2), "month": s.index[-1].strftime("%Y-%m"), "chg_12m_bp": round(float(s.iloc[-1] - s.iloc[-13]) * 100) if len(s) > 13 else None} for c, s in MON.items()},
                "spliced_recent_days": SPLICED, "proxy_validation": PVAL, "futures": FUTCTX, "futures_empirical_duration": EMP, "house_curve_index_crosscheck": XCHK,
                "unavailable": ["UK 2y and 30y (no BoE IADB code) - UK curves use 5y/10y/20y", "IT and FR daily yields (no free official daily series) - ETF proxies",
                                "AU 30y (RBA F2 stops at 10y)", "ICE gilt futures price history (IBKR serves none on this account)" if "R" not in FUT else "",
                                "ECB data portal (blocked from this machine)"]},
       "seasonality": SEAS, "ideas": ideas_out,
       "top": {"curves": [i["id"] for i in ideas_out if i["pass"] and i["kind"] == "curve"][:8],
               "outrights": [i["id"] for i in ideas_out if i["pass"] and i["kind"] == "outright"][:8],
               "spreads": [i["id"] for i in ideas_out if i["pass"] and i["kind"] == "spread"][:8]}}
(OUT / "global_rates_ideas.json").write_text(json.dumps(out, indent=1, default=lambda o: o if not isinstance(o, (np.floating, np.integer, np.bool_)) else o.item()), encoding="utf-8")

# ------------------------------------------------------------------ 10. console report
print("\n== CURRENT SETUPS (bp)")
seen = set()
for I in IDEAS:
    if I["instrument"] in seen: continue
    seen.add(I["instrument"]); c = I["current"]
    print(f"  {I['instrument']:34} {c['asof']} lvl {c['level']:9.2f} vsMA21 {fmt(c['vs_ma21']):>7} vsMA65 {fmt(c['vs_ma65']):>7} vsMA200 {fmt(c['vs_ma200']):>7} | ch5 {fmt(c['ch5']):>6} ch21 {fmt(c['ch21']):>6} ch65 {fmt(c['ch65']):>7} | p21(2y) {fmt(c['pct_ch21_2y'], 0, False):>3} | "
          f"{'H21 ' if c['at_21_high'] else ''}{'L21 ' if c['at_21_low'] else ''}{'H65 ' if c['at_65_high'] else ''}{'L65 ' if c['at_65_low'] else ''}| firing {I['firing_today']}")
print("\n== ALL TESTS (primary horizon)  id | n win base edge med | 2025: win/base n | Mar26: win/base n | score pass")
for i in ideas_out:
    g = i["regime"]
    print(f"  {i['id']:32} h{i['primary_horizon']:2} n{i['n']:4} {fmt(i['win'], 0, False):>3}/{fmt(i['base'], 0, False):>3} e{fmt(i['edge']):>6} med{fmt(i['median_fwd']):>7} | 25: {fmt(g['since_2025']['win'], 0, False):>3}/{fmt(g['since_2025']['base'], 0, False):>3} n{g['since_2025']['n']:3} | 26: {fmt(g['since_2026_03']['win'], 0, False):>3}/{fmt(g['since_2026_03']['base'], 0, False):>3} n{g['since_2026_03']['n']:3} | "
          f"sc {fmt(i['score'], 2):>6} {'PASS' if i['pass'] else 'fail'} {i['tier']} cl{i['cluster']} {'DRIFT' if i['drift_flag_base_gt_60'] else ''} {i['regime_flag']} {'' if i['consistent_all_horizons'] else 'h-incons'}")
print(f"\nSaved {OUT / 'global_rates_ideas.json'}")
