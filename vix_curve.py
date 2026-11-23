"""vix_curve.py - the VIX FUTURES CURVE dataset (Brad 2026-11-22: "can we create trades in Volatility products ... VXX, VXN, and VIX futures,
particularly tied to the futures curve?" -> "yes" to step 1 data + step 2 curve studies; desk plumbing NOT in scope yet).

Source: CBOE CFE daily settlement files, one CSV per monthly VX contract (free, public):
  expiries <= Dec 2012  https://cdn.cboe.com/resources/futures/archive/volume-and-price/CFE_<M><YY>_VX.csv
  expiries >= Jan 2013  https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_<YYYY-MM-DD>.csv  (date = final settlement)
Before 2007-03-26 VX was quoted on the 10x VIX scale - divided by 10 here. Raw CSVs cached in data/vix_futures/ (re-pulled only for
contracts that have not expired). Output: data/vix_futures/vx_panel.parquet (date, contract, expiry, settle, volume, oi) and
data/vix_futures/vx_curve.parquet (per trade date: VX1/VX2/VX3, days to expiry, 30-day constant maturity, slope VX2/VX1-1).
    python vix_curve.py [--refresh]
"""
import argparse, io, sys, time
from datetime import date, timedelta
from pathlib import Path
import numpy as np, pandas as pd, requests
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent
D = BASE / "data" / "vix_futures"; D.mkdir(parents=True, exist_ok=True)
MC = "FGHJKMNQUVXZ"
OLD = "https://cdn.cboe.com/resources/futures/archive/volume-and-price/CFE_{m}{yy}_VX.csv"
NEW = "https://cdn.cboe.com/data/us/futures/market_statistics/historical_data/VX/VX_{d}.csv"
HDR = {"User-Agent": "Mozilla/5.0 (research data pull)"}

def third_friday(y, m):
    d = date(y, m, 15)
    return d + timedelta(days=(4 - d.weekday()) % 7)

def rule_expiry(y, m):
    """VX month m: the Wednesday 30 days before the third Friday of the following month (holiday shifts tried as candidates)."""
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return third_friday(ny, nm) - timedelta(days=30)

def fetch(url):
    for k in range(3):
        try:
            r = requests.get(url, headers=HDR, timeout=30)
            if r.status_code == 200 and r.text.startswith("Trade Date"): return r.text
            if r.status_code in (403, 404): return None
        except Exception: time.sleep(1.5)
    return None

def load(y, m, refresh):
    tag = f"{y}{m:02d}"; cache = D / f"VX_{tag}.csv"
    today = date.today()
    if cache.exists() and not refresh and rule_expiry(y, m) < today - timedelta(days=3):
        return cache.read_text(encoding="utf-8")
    txt = None
    if y <= 2014:                                               # the old archive runs to early 2014; the new files start 2013-05-20
        txt = fetch(OLD.format(m=MC[m - 1], yy=f"{y % 100:02d}"))
    if y >= 2013:
        old = txt; txt = None
        e = rule_expiry(y, m)
        for dd in (0, -1, 1, -2, 2, -7, 7):
            txt = fetch(NEW.format(d=(e + timedelta(days=dd)).isoformat()))
            if txt: break
        if old and txt: txt = old.rstrip(chr(10)) + chr(10) + chr(10).join(txt.splitlines()[1:])   # old rows first; parse keeps the LAST row per date (new file)
        elif old: txt = old
    if txt: cache.write_text(txt, encoding="utf-8")
    return txt

def parse(txt, y, m):
    lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
    hdr = [c.strip() for c in lines[0].split(",")][:11]
    body = [ln.split(",")[:11] for ln in lines[1:] if len(ln.split(",")) >= 11]   # old archive rows can carry a trailing comma
    df = pd.DataFrame(body, columns=hdr)
    for c in hdr[2:]: df[c] = pd.to_numeric(df[c], errors="coerce")
    df["date"] = pd.to_datetime(df["Trade Date"], format="mixed")
    df = df[df["Settle"] > 0].drop_duplicates("date", keep="last").copy()
    df.loc[df.date < "2007-03-26", "Settle"] = df.loc[df.date < "2007-03-26", "Settle"] / 10.0   # 10x VIX scale before Mar 26 2007
    df = df[df["Settle"] >= 5].copy()                           # placeholder prints (VXG09 1.00 on 2008-04-21); VIX has never closed below 9
    df["contract"] = f"VX{MC[m - 1]}{y % 100:02d}"; df["ym"] = y * 100 + m
    df["expiry"] = df.date.max()                                    # last settlement row = final settlement (SOQ) date
    return df[["date", "contract", "ym", "expiry", "Settle", "Total Volume", "Open Interest"]].rename(columns={"Settle": "settle", "Total Volume": "volume", "Open Interest": "oi"})

def build(refresh=False):
    rows, miss = [], []
    t = date.today()
    for y in range(2004, t.year + 2):
        for m in range(1, 13):
            if y == 2004 and m < 5: continue
            if date(y, m, 1) > t + timedelta(days=300): break
            txt = load(y, m, refresh)
            if not txt: miss.append(f"{y}-{m:02d}"); continue
            rows.append(parse(txt, y, m))
    P = pd.concat(rows, ignore_index=True).sort_values(["date", "ym"])
    # a live contract's 'expiry' is only its last row so far - replace with the rule date for contracts not yet expired
    live = P.groupby("ym").date.max() >= pd.Timestamp(P.date.max())
    for ym in live[live].index:
        P.loc[P.ym == ym, "expiry"] = pd.Timestamp(rule_expiry(ym // 100, ym % 100))
    P.to_parquet(D / "vx_panel.parquet")
    print(f"panel: {P.contract.nunique()} contracts, {P.date.min().date()} .. {P.date.max().date()}, {len(P)} rows; missing months: {miss[:6]}{'...' if len(miss) > 6 else ''} ({len(miss)})")
    # curve per trade date
    bdays = pd.DatetimeIndex(sorted(P.date.unique()))
    out = []
    for dt, g in P.groupby("date"):
        g = g[g.expiry > dt].sort_values("expiry")                 # exclude the contract settling today
        if len(g) < 2: continue
        cd = (g.expiry - dt).dt.days.values; s = g.settle.values
        rec = {"date": dt, "vx1": s[0], "vx2": s[1], "vx3": s[2] if len(s) > 2 else np.nan, "dte1": int(cd[0]), "dte2": int(cd[1]),
               "c1": g.contract.iloc[0], "c2": g.contract.iloc[1]}
        if cd[0] <= 30 <= cd[1]: w = (cd[1] - 30) / (cd[1] - cd[0]); rec["cm30"] = w * s[0] + (1 - w) * s[1]
        elif cd[0] > 30: rec["cm30"] = s[0]
        else:
            k = np.searchsorted(cd, 30); rec["cm30"] = (s[k - 1] * (cd[k] - 30) + s[k] * (30 - cd[k - 1])) / (cd[k] - cd[k - 1]) if 0 < k < len(cd) else np.nan
        rec["slope"] = s[1] / s[0] - 1
        out.append(rec)
    Cv = pd.DataFrame(out).set_index("date")
    Cv.to_parquet(D / "vx_curve.parquet")
    print(f"curve: {len(Cv)} days; latest {Cv.index[-1].date()}: VX1 {Cv.vx1.iloc[-1]:.2f} ({Cv.c1.iloc[-1]}, {Cv.dte1.iloc[-1]}d) VX2 {Cv.vx2.iloc[-1]:.2f} ({Cv.c2.iloc[-1]}) "
          f"VX3 {Cv.vx3.iloc[-1]:.2f}  slope {Cv.slope.iloc[-1]*100:+.1f}%  CM30 {Cv.cm30.iloc[-1]:.2f}")
    return P, Cv

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--refresh", action="store_true"); A = ap.parse_args()
    build(A.refresh)
