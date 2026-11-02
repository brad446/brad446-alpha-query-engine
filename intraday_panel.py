"""intraday_panel.py - half-hour INTRADAY panel per ticker from IBKR (Brad 2026-10-29: "QQQ is lower by at least -1.3% after 3 hours of trading,
show the rest of the session ... build this idea into the query machine ... and a days forward as well").

    python intraday_panel.py QQQ SPY IWM ...      (default: the INTRADAY list below)

-> web/data/intraday/<T>.json, columnar, one row per RTH session since 2020 (post-COVID - Brad 2026-10-21):
     d      session date
     pc     prior session's RTH close (the 16:00 print)        - the base every intraday move is measured from
     o      first print (09:30 bar open)
     cp     price at each checkpoint 10:00 .. 16:00 (the CLOSE of the 30-min bar ending then; 16:00 = the day's close)
     hi/lo  running high / low through each checkpoint
     plus fwd closes from the IBKR daily store (ADJUSTED, cache/ibkr_bars) for the days-forward read: f1 f2 f5 f10 f21 = close +N sessions
Bars are IBKR TRADES, useRTH, unadjusted (so a dividend's ex-date drop counts as part of that day's move - ~0.15% on QQQ, a rounding error
for -1% conditions). Half-days (13:00 close) keep checkpoints up to 13:00 and null after. The Query Machine's `intraday` condition reads this.
Incremental: a rebuild fetches only what the file lacks (1-year chunks for the first build).
"""
import json, socket, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd

BASE = Path(__file__).resolve().parent
OUT = BASE / "web" / "data" / "intraday"
STORE = BASE / "cache" / "ibkr_bars"
START = "2020-01-01"
CPS = ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00", "15:30", "16:00"]
INTRADAY = ["QQQ", "SPY", "IWM", "DIA", "SMH", "XLK", "XLF", "XLE", "TLT", "GLD"]
CID, PORT = 71, 7496


def bars(ib, sym, start):
    """30-min RTH TRADES bars from `start` to now, fetched in 1-year chunks walking back from today."""
    from ib_async import Stock, util
    c = ib.qualifyContracts(Stock(sym, "SMART", "USD"))
    if not c or not c[0]: return None
    out, end = [], ""
    while True:
        b = ib.reqHistoricalData(c[0], endDateTime=end, durationStr="1 Y", barSizeSetting="30 mins", whatToShow="TRADES", useRTH=True, formatDate=1)
        if not b: break
        df = util.df(b); out.append(df)
        first = pd.Timestamp(df["date"].iloc[0])
        if first.tz_localize(None) <= pd.Timestamp(start): break
        end = (first - timedelta(minutes=1)).strftime("%Y%m%d %H:%M:%S US/Eastern"); time.sleep(1.0)
    if not out: return None
    df = pd.concat(out).drop_duplicates("date").sort_values("date")
    df["ts"] = pd.to_datetime(df["date"]).dt.tz_convert("America/New_York").dt.tz_localize(None)
    return df[df["ts"] >= pd.Timestamp(start)]


def panel(df, sym):
    df = df.copy(); df["day"] = df["ts"].dt.normalize(); df["end"] = (df["ts"] + pd.Timedelta(minutes=30)).dt.strftime("%H:%M")
    rows = []
    for d, g in df.groupby("day"):
        g = g.sort_values("ts"); cp, hi, lo, bh, bl = {}, {}, {}, {}, {}; h, l = -1e18, 1e18
        for _, r in g.iterrows():
            h, l = max(h, r["high"]), min(l, r["low"])
            # hi/lo = RUNNING session high/low through the checkpoint; bh/bl = that half-hour BAR's own high/low (2026-11-02: the 'further low /
            # best bounce after the checkpoint' must come from bars AFTER it - the running values carried the morning's extremes in)
            if r["end"] in CPS: cp[r["end"]], hi[r["end"]], lo[r["end"]], bh[r["end"]], bl[r["end"]] = float(r["close"]), float(h), float(l), float(r["high"]), float(r["low"])
        last = g["end"].iloc[-1]
        rows.append({"d": str(d.date()), "o": float(g["open"].iloc[0]), "cp": [cp.get(t) for t in CPS], "hi": [hi.get(t) for t in CPS],
                     "lo": [lo.get(t) for t in CPS], "bh": [bh.get(t) for t in CPS], "bl": [bl.get(t) for t in CPS], "close": float(g["close"].iloc[-1]), "last": last})
    for i, r in enumerate(rows): r["pc"] = rows[i - 1]["close"] if i else None
    rows = rows[1:]
    # days-forward from the adjusted daily store (IBKR ADJUSTED_LAST): close +N sessions over the session's own close, same basis
    dly = None
    p = STORE / f"{sym}.pkl"
    if p.exists():
        s = pd.read_pickle(p)["Close"]; s.index = pd.DatetimeIndex(s.index).normalize(); dly = s
    if dly is not None:
        pos = {str(k.date()): i for i, k in enumerate(dly.index)}; v = dly.values
        for r in rows:
            i = pos.get(r["d"])
            for n in (1, 2, 5, 10, 21):
                r[f"f{n}"] = round(float(v[i + n] / v[i] - 1) * 100, 3) if i is not None and i + n < len(v) else None
    return rows


def build(syms):
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=3): pass
    except OSError:
        print("intraday_panel: TWS port closed - files kept as they are"); return
    import ib_fetch                                                     # sets up the event loop
    from ib_async import IB
    ib = IB(); ib.connect("127.0.0.1", PORT, clientId=CID, timeout=20, readonly=True); ib.RequestTimeout = 120
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        for s in syms:
            t0 = time.time(); f = OUT / f"{s}.json"; old = json.loads(f.read_text(encoding="utf-8")) if f.exists() and not FULL else None
            start = (pd.Timestamp(old["d"][-1]) - pd.Timedelta(days=40)).strftime("%Y-%m-%d") if old else START
            try:
                df = bars(ib, s, start)
            except Exception as e:                                      # one hung / refused request must not drop the rest (2026-10-29 run died on one)
                print(f"  {s}: fetch failed ({type(e).__name__}) - file kept as it is")
                try:
                    import data_events; data_events.record("fetch_failed", "intraday_panel", s, f"{type(e).__name__} - the panel keeps its old sessions")
                except Exception:
                    pass
                continue
            if df is None or not len(df): print(f"  {s}: no bars"); continue
            new = {r["d"]: r for r in panel(df, s)}
            if old:                                                     # keep the old rows the new fetch does not cover
                keys = [k for k in old if isinstance(old[k], list) and len(old[k]) == len(old["d"])]
                for i, d in enumerate(old["d"]):
                    if d not in new: new[d] = {k: old[k][i] for k in keys}
            rows = [new[d] for d in sorted(new)]
            now = datetime.now()
            if now.weekday() < 5 and (now.hour, now.minute) < (16, 5):  # today's session is still forming - not a finished day
                rows = [r for r in rows if r["d"] != now.strftime("%Y-%m-%d")]
            keys = ["d", "pc", "o", "cp", "hi", "lo", "bh", "bl", "close", "last", "f1", "f2", "f5", "f10", "f21"]
            col = {k: [r.get(k) for r in rows] for k in keys}
            col.update({"t": s, "cps": CPS, "asof": now.strftime("%Y-%m-%d %H:%M"), "source": "IBKR 30-min TRADES RTH (unadjusted); f* from the adjusted daily store"})
            f.write_text(json.dumps(col, separators=(",", ":")), encoding="utf-8")
            print(f"  {s}: {len(rows)} sessions {rows[0]['d']} .. {rows[-1]['d']}  ({time.time() - t0:.0f}s)")
    finally:
        ib.disconnect()


FULL = "--full" in sys.argv                                              # rebuild every session from 2020 (needed once when a field is added)

if __name__ == "__main__":
    build([a.upper() for a in sys.argv[1:] if not a.startswith("--")] or INTRADAY)
