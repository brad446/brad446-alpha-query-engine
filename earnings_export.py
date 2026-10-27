"""earnings_export.py -> web/data/earnings_calendar.json - each name's NEXT earnings report (date + before-open / after-close) and its PAST
reactions, for the Query Machine's earnings-hedge mode (Brad 2026-10-20: hedging 3,000 client shares of SPCX into its report), plus
web/data/earn_sess/<T>.json = EVERY past reaction session since 2019 for the Query Machine's 'earnings' condition, plus each session's ROW
(gap, close vs prior close, close vs open, close in range, forward returns from the reaction close +1/5/10/21/42/63 sessions, and the same
minus SPY) -> assembled into web/data/earnings_reactions.json = the POOLED earnings panel (Brad 2026-10-21, DHR: "finished up over 3% after
being down at least 3% on the opening ... on its earnings release day" - one name has too few such days, so the Query Machine pools all).

Names = the TOP 400 US-listed stocks by market cap (web/data/earnings_universe.json, build_earnings_universe.py, weekly; other share classes too)
+ the Range-Close 250 + the held book's single names + earnings_watch.txt (one ticker per line - client holdings).
Reaction = the session that first trades on the news: after the close (report at/after 16:00) -> the NEXT session vs the report day's close;
before the open (before 09:30) -> the same session vs the prior close. gap = that session's open, day = its close. Times Yahoo leaves at 00:00
are 'unknown'. A NEXT report whose time is 'unknown' or mid-session (Yahoo's placeholder, e.g. ADSK '15:00') takes the company's own habit from its
past reports. Yahoo errors are retried (they are transient rate limits). yfinance earnings_dates, 6 names at a time; nightly + on demand.
   python earnings_export.py [TICKER ...]
"""
import bisect, json, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
BASE = Path(__file__).resolve().parent; D = BASE / "web" / "data"; OUT = D / "earnings_calendar.json"; SD = D / "earn_sess"; sys.path.insert(0, str(BASE))

def names():
    if len(sys.argv) > 1: return [t.upper() for t in sys.argv[1:]]
    U = json.loads((D / "rangeclose_universe.json").read_text(encoding="utf-8")); s = {t for t, _ in U["stocks"]}
    try:
        E = json.loads((D / "earnings_universe.json").read_text(encoding="utf-8"))
        for x in E["stocks"]: s |= {x["t"], *x.get("siblings", [])}
    except Exception as e: print(f"  earnings_universe.json unavailable ({e}) - run build_earnings_universe.py")
    try:
        import flash; s |= {h["sym"] for h in flash.held_book() if "=" not in h["sym"] and "^" not in h["sym"] and "/" not in h["sym"]}
    except Exception: pass
    w = BASE / "earnings_watch.txt"
    if w.exists(): s |= {l.strip().upper() for l in w.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
    return sorted(s)

HZ = (1, 5, 10, 21, 42, 63); SPY = None                              # SPY adjusted closes (set in main) for the market-relative columns
def _row(h, i, base, when):
    """[session, when, gap %, close vs prior close %, close vs open %, close in the day's range %, fwd +1..+63 %, fwd minus SPY +1..+63 %].
    Forward returns run from the REACTION close on adjusted closes (splits / dividends); None where the window has not finished yet."""
    a = h["Adj Close"]; o, hi, lo, c = h["Open"].iloc[i], h["High"].iloc[i], h["Low"].iloc[i], h["Close"].iloc[i]
    r = lambda x: None if x is None or x != x else round(float(x), 2)
    fw = [r((a.iloc[i + k] / a.iloc[i] - 1) * 100) if i + k < len(a) else None for k in HZ]
    d0 = h.index[i]; xs = []
    for k, f in zip(HZ, fw):
        if f is None or SPY is None or i + k >= len(a): xs.append(None); continue
        s0, s1 = SPY.asof(d0), SPY.asof(h.index[i + k])
        xs.append(r(f - (s1 / s0 - 1) * 100) if s0 == s0 and s1 == s1 and s0 else None)
    pos = r((c - lo) / (hi - lo) * 100) if hi > lo and lo <= min(o, c) + 1e-9 and hi >= max(o, c) - 1e-9 else None
    return [str(d0.date()), when, r((o / base - 1) * 100), r((c / base - 1) * 100), r((c / o - 1) * 100) if o else None, pos] + fw + xs

def one(t):
    tk = yf.Ticker(t); ed = None
    for k in range(3):                                               # Yahoo's KeyError 'Earnings Date' etc. are transient rate limits
        try: ed = tk.get_earnings_dates(limit=100); break           # ~25 years: every reaction session goes to earn_sess/ for the Query Machine
        except Exception:
            if k == 2: raise
            time.sleep(2 + 3 * k)
    if ed is None or not len(ed): return None
    h = tk.history(start="2019-01-01", auto_adjust=False)          # post-COVID focus (Brad 2026-10-21), with 2019 as the pre-COVID reference year
    if not len(h): return None
    h.index = h.index.tz_localize(None).normalize(); days = list(h.index)
    now = pd.Timestamp.now(tz="America/New_York"); nxt, past, rows = None, [], []
    for ts, row in ed.sort_index().iterrows():
        ts = ts.tz_convert("America/New_York") if ts.tzinfo else ts.tz_localize("America/New_York")
        hm = ts.hour * 60 + ts.minute; when = "amc" if hm >= 16 * 60 else "bmo" if 0 < hm < 9 * 60 + 30 else "during" if hm > 0 else "unknown"
        d = pd.Timestamp(ts.date())
        if ts > now and pd.isna(row.get("Reported EPS")):
            if nxt is None: nxt = {"date": str(d.date()), "when": when, "eps_est": None if pd.isna(row.get("EPS Estimate")) else float(row["EPS Estimate"])}
            continue
        if d not in days:                                            # a report on a NON-trading day (Berkshire's Saturdays, some ADRs): reaction = the
            j = bisect.bisect_left(days, d)                            # next session, measured against the last close before the report
            if j < 1 or j >= len(days): continue
            rows.append(_row(h, j, h["Close"].iloc[j - 1], "non-session"))
            past.append({"date": str(d.date()), "when": "non-session", "session": str(days[j].date()), "gap": round((h["Open"].iloc[j] / h["Close"].iloc[j - 1] - 1) * 100, 2),
                         "day": round((h["Close"].iloc[j] / h["Close"].iloc[j - 1] - 1) * 100, 2), "eps": None if pd.isna(row.get("Reported EPS")) else float(row["Reported EPS"]),
                         "est": None if pd.isna(row.get("EPS Estimate")) else float(row["EPS Estimate"])})
            continue
        i = days.index(d)
        if when in ("amc", "unknown"):
            if i + 1 >= len(days): continue
            base, s_ = h["Close"].iloc[i], i + 1
        else:
            if i < 1: continue
            base, s_ = h["Close"].iloc[i - 1], i
        rows.append(_row(h, s_, base, when))
        past.append({"date": str(d.date()), "when": when, "session": str(days[s_].date()), "gap": round((h["Open"].iloc[s_] / base - 1) * 100, 2),
                     "day": round((h["Close"].iloc[s_] / base - 1) * 100, 2), "eps": None if pd.isna(row.get("Reported EPS")) else float(row["Reported EPS"]),
                     "est": None if pd.isna(row.get("EPS Estimate")) else float(row["EPS Estimate"])})
    sess = sorted({x["session"] for x in past})                        # EVERY reaction session on file (Query Machine 'earnings' condition)
    past = sorted(past, key=lambda x: x["date"], reverse=True)[:8]
    if nxt is None:                                                    # Yahoo's dated list can lag a just-scheduled report: fall back to its calendar
        try: cd = [x for x in (tk.calendar or {}).get("Earnings Date") or [] if str(x) > str(now.date())]
        except Exception: cd = []
        if cd: nxt = {"date": str(cd[0]), "when": "unknown", "eps_est": None, "src": "Yahoo calendar (no time)"}
    if nxt and pd.Timestamp(nxt["date"]).weekday() >= 5: nxt["when_yahoo"] = nxt["when"]; nxt["when"] = "non-session"   # Saturday report -> Monday reacts
    if nxt and nxt["when"] in ("unknown", "during"):
        habit = [x["when"] for x in past if x["when"] in ("amc", "bmo", "non-session")]
        if habit:
            h = max(set(habit), key=habit.count); nxt["when_yahoo"] = nxt["when"]; nxt["when"] = h; nxt["when_from"] = f"habit ({habit.count(h)} of last {len(habit)} reports)"
    return {"next": nxt, "past": past, "_sess": sess, "_rows": sorted(rows, key=lambda r: r[0])}

if __name__ == "__main__":
    cal = json.loads(OUT.read_text(encoding="utf-8")).get("names", {}) if OUT.exists() else {}
    ok = 0; NM = names(); fail = []
    try: SPY = yf.Ticker("SPY").history(start="2019-01-01", auto_adjust=False)["Adj Close"]; SPY.index = SPY.index.tz_localize(None).normalize()
    except Exception as e: print(f"  SPY unavailable ({e}) - market-relative columns left empty")
    def run(t):
        try: return t, one(t), None
        except Exception as e: return t, None, str(e)[:80]
    with ThreadPoolExecutor(6) as ex:
        for t, r, err in ex.map(run, NM):
            if r:
                SD.mkdir(exist_ok=True)
                (SD / f"{t}.json").write_text(json.dumps({"t": t, "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "sessions": r.pop("_sess"), "rows": r.pop("_rows")}, separators=(",", ":")), encoding="utf-8")
                cal[t] = r; ok += 1
            elif err: fail.append(t); print(f"  {t}: {err}")
    OUT.write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "names": cal, "failed_last_run": fail}, separators=(",", ":")), encoding="utf-8")
    print(f"earnings_export: {ok} of {len(NM)} names refreshed, {len(cal)} in the calendar, {len(fail)} failed -> {OUT}")
    # the POOLED panel = every TOP-400 name's rows (stocks only - ETFs / futures in the held book have no reports); columnar for the worker
    try: U = json.loads((D / "earnings_universe.json").read_text(encoding="utf-8"))["stocks"]
    except Exception: U = []
    meta = {x["t"]: x for x in U}; cols = {k: [] for k in ["t", "d", "w", "gap", "day", "oc", "pos"] + [f"f{k}" for k in HZ] + [f"x{k}" for k in HZ]}
    for f in sorted(SD.glob("*.json")):
        tk = f.stem
        if tk not in meta: continue
        try: j = json.loads(f.read_text(encoding="utf-8"))
        except Exception: continue
        for row in j.get("rows", []):
            cols["t"].append(tk)
            for k, v in zip(list(cols)[1:], row): cols[k].append(v)
    (D / "earnings_reactions.json").write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "n": len(cols["t"]), "names": len(set(cols["t"])),
        "horizons": list(HZ), "sector": {t: meta[t].get("sector", "") for t in set(cols["t"])}, "cols": cols}, separators=(",", ":")), encoding="utf-8")
    print(f"earnings_reactions: {len(cols['t'])} reaction sessions from {len(set(cols['t']))} of the top {len(U)}")
