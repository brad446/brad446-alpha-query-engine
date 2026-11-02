"""intraday_live.py - TODAY's intraday read for the Query Machine from IBKR (Brad 2026-11-02: "we need to use IBKR for this - YHOO is too late for
intraday usage").

The Query Machine runs on Cloudflare and cannot reach TWS, so this script (trading machine) pulls each panel ticker's 1-minute RTH bars from
IBKR every 2 minutes during the session and writes one row per ticker into the research site's D1 table `qi_live`; the worker's qiToday()
reads it first and falls back to Yahoo (labelled) only when the row is missing or not today's.

Per ticker: prior close, open, the price at every half-hour checkpoint (close of the 1-min bar ending then), the running session high / low
through each checkpoint, the latest bar, and the measured LAG (now - end of the latest bar). Until the account has a real-time US equity data
subscription IBKR serves these bars ~15 min late (2026-11-02 14:54: newest 1-min SMH bar = 14:39); the lag is stamped on every row, so the page
says how old the read is - and it becomes real time with no code change once the subscription is on.

    python intraday_live.py            loop every 2 min until 16:10 ET (task AQ_QI_Live, weekdays 09:31)
    python intraday_live.py --once     one pass
"""
import json, os, shutil, subprocess, sys, time
from datetime import datetime, timedelta
from pathlib import Path

D = Path(__file__).parent; sys.path.insert(0, str(D))
import intraday_panel as IP

CID, PORT = 72, 7496
CPS = IP.CPS
STOP = (16, 10)
WRANGLER = Path(os.environ.get("APPDATA", r"C:\Users\bsul\AppData\Roaming")) / "npm" / "node_modules" / "wrangler" / "bin" / "wrangler.js"
NODE = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
ENV = {**os.environ, "CI": "true", "WRANGLER_SEND_METRICS": "false", "NO_UPDATE_NOTIFIER": "1"}
SQL = D / "logs" / "qi_live.sql"
CONF = D / "logs" / "qi_live.wrangler.toml"
DDL = "CREATE TABLE IF NOT EXISTS qi_live (t TEXT PRIMARY KEY, d TEXT, asof TEXT, js TEXT);"


def d1_file(sql_text):
    """run a SQL file against the research site's D1 (same route as qm_ingest: node + wrangler.js, advisor toml, no rename)."""
    SQL.write_text(sql_text, encoding="utf-8")
    # its OWN copy of the D1 config: a research deploy renames wrangler.advisor.toml -> wrangler.toml for a minute (the toml dance), and the
    # 15:00 / 15:03 passes on 2026-11-02 failed on the missing file. Refresh the copy whenever the original is there.
    src = D / "wrangler.advisor.toml"
    if src.exists(): CONF.write_bytes(src.read_bytes())
    args = [NODE, str(WRANGLER), "d1", "execute", "aqr-clients", "--remote", "--config", str(CONF), "--file", str(SQL), "-y"]
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=ENV, cwd=str(D), timeout=120)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout)[-300:])


def read(ib, sym, now):
    from ib_async import Stock, util
    c = Stock(sym, "SMART", "USD")
    if not ib.qualifyContracts(c):
        return None
    b = ib.reqHistoricalData(c, endDateTime="", durationStr="2 D", barSizeSetting="1 min", whatToShow="TRADES", useRTH=True, formatDate=1)
    if not b:
        return None
    df = util.df(b)
    df["ts"] = [x.astimezone(IP.pd.Timestamp.now(tz="America/New_York").tz).replace(tzinfo=None) if getattr(x, "tzinfo", None) else x for x in df["date"]]
    df["day"] = [x.date() for x in df["ts"]]
    days = sorted(set(df["day"]))
    today = now.date()
    if days[-1] != today or len(days) < 2:
        return None
    prev, cur = df[df["day"] == days[-2]], df[df["day"] == today].sort_values("ts")
    pts, hi, lo = {}, {}, {}
    h, l = -1e18, 1e18
    for _, r in cur.iterrows():
        h, l = max(h, r["high"]), min(l, r["low"])
        end = (r["ts"] + timedelta(minutes=1)).strftime("%H:%M")
        if end in CPS:
            pts[end], hi[end], lo[end] = round(float(r["close"]), 4), round(float(h), 4), round(float(l), 4)
    last = cur.iloc[-1]; last_end = last["ts"] + timedelta(minutes=1)
    lag = round((now - last_end).total_seconds() / 60, 1)
    return {"t": sym, "d": str(today), "pc": round(float(prev["close"].iloc[-1]), 4), "open": round(float(cur["open"].iloc[0]), 4),
            "pts": pts, "hi": hi, "lo": lo, "high_now": round(float(h), 4), "low_now": round(float(l), 4),
            "last": {"end": last_end.strftime("%H:%M"), "px": round(float(last["close"]), 4)}, "lag_min": lag,
            "src": f"IBKR 1-min bars, newest {last_end:%H:%M} ET ({'real time' if lag <= 3 else f'{lag:.0f} min behind - no real-time subscription'})",
            "asof": now.strftime("%Y-%m-%d %H:%M:%S")}


def one_pass(ib):
    now = datetime.now()
    rows, miss = [], []
    for s in IP.INTRADAY:
        try:
            x = read(ib, s, now)
        except Exception as e:
            x = None; miss.append(f"{s} ({type(e).__name__})")
        if x: rows.append(x)
        elif s not in " ".join(miss): miss.append(s)
    if rows:
        lit = lambda v: "'" + str(v).replace("'", "''") + "'"
        sql = DDL + "\n" + "\n".join(f"INSERT OR REPLACE INTO qi_live (t, d, asof, js) VALUES ({lit(r['t'])}, {lit(r['d'])}, {lit(r['asof'])}, {lit(json.dumps(r, separators=(',', ':')))});" for r in rows)
        d1_file(sql)
    lagtxt = f"lag {min(r['lag_min'] for r in rows):.0f}-{max(r['lag_min'] for r in rows):.0f} min" if rows else ""
    print(f"{now:%H:%M:%S} intraday_live: {len(rows)} tickers -> D1 qi_live {lagtxt}" + (f" | missed {', '.join(miss)}" if miss else ""), flush=True)
    if miss:
        try:
            import data_events
            for m in miss: data_events.record("fetch_miss", "intraday_live", m.split()[0], "no IBKR 1-min bars for today")
        except Exception:
            pass


def main(once=False):
    import ib_fetch                                                     # sets up the event loop
    from ib_async import IB
    ib = IB(); ib.connect("127.0.0.1", PORT, clientId=CID, timeout=20, readonly=True); ib.RequestTimeout = 60
    try:
        while True:
            try:
                one_pass(ib)
            except Exception as e:
                print(f"{datetime.now():%H:%M:%S} intraday_live pass failed: {str(e)[:160]}", flush=True)
            n = datetime.now()
            if once or (n.hour, n.minute) >= STOP or n.weekday() >= 5:
                break
            ib.sleep(120)
            n = datetime.now()                                          # re-check after the sleep: the 16:11 pass on 2026-11-02 ran after
            if (n.hour, n.minute) >= STOP:                              # TWS lost its IBKR link post-close and logged 10 false fetch misses
                break
    finally:
        ib.disconnect()


if __name__ == "__main__":
    main(once="--once" in sys.argv)
