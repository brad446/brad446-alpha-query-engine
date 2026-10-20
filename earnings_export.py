"""earnings_export.py -> web/data/earnings_calendar.json - each name's NEXT earnings report (date + before-open / after-close) and its PAST
reactions, for the Query Machine's earnings-hedge mode (Brad 2026-10-20: hedging 3,000 client shares of SPCX into its report).

Names = the Range-Close universe (top 250 stocks) + the held book's single names + earnings_watch.txt (one ticker per line - client holdings).
Reaction = the session that first trades on the news: after the close (report at/after 16:00) -> the NEXT session vs the report day's close;
before the open (before 09:30) -> the same session vs the prior close. gap = that session's open, day = its close. Times Yahoo leaves at 00:00
are 'unknown' (treated as after-close for the reaction, flagged). yfinance earnings_dates; nightly (run_daily) + on demand.
   python earnings_export.py [TICKER ...]
"""
import json, sys
from datetime import datetime
from pathlib import Path
import pandas as pd, yfinance as yf
BASE = Path(__file__).resolve().parent; D = BASE / "web" / "data"; OUT = D / "earnings_calendar.json"; sys.path.insert(0, str(BASE))

def names():
    if len(sys.argv) > 1: return [t.upper() for t in sys.argv[1:]]
    U = json.loads((D / "rangeclose_universe.json").read_text(encoding="utf-8")); s = {t for t, _ in U["stocks"]}
    try:
        import flash; s |= {h["sym"] for h in flash.held_book() if "=" not in h["sym"] and "^" not in h["sym"] and "/" not in h["sym"]}
    except Exception: pass
    w = BASE / "earnings_watch.txt"
    if w.exists(): s |= {l.strip().upper() for l in w.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
    return sorted(s)

def one(t):
    tk = yf.Ticker(t)
    ed = tk.get_earnings_dates(limit=12)
    if ed is None or not len(ed): return None
    h = tk.history(period="5y", auto_adjust=False)
    if not len(h): return None
    h.index = h.index.tz_localize(None).normalize(); days = list(h.index)
    now = pd.Timestamp.now(tz="America/New_York"); nxt, past = None, []
    for ts, row in ed.sort_index().iterrows():
        ts = ts.tz_convert("America/New_York") if ts.tzinfo else ts.tz_localize("America/New_York")
        hm = ts.hour * 60 + ts.minute; when = "amc" if hm >= 16 * 60 else "bmo" if 0 < hm < 9 * 60 + 30 else "during" if hm > 0 else "unknown"
        d = pd.Timestamp(ts.date())
        if ts > now and pd.isna(row.get("Reported EPS")):
            if nxt is None: nxt = {"date": str(d.date()), "when": when, "eps_est": None if pd.isna(row.get("EPS Estimate")) else float(row["EPS Estimate"])}
            continue
        if d not in days: continue
        i = days.index(d)
        if when in ("amc", "unknown"):
            if i + 1 >= len(days): continue
            base, s_ = h["Close"].iloc[i], i + 1
        else:
            if i < 1: continue
            base, s_ = h["Close"].iloc[i - 1], i
        past.append({"date": str(d.date()), "when": when, "session": str(days[s_].date()), "gap": round((h["Open"].iloc[s_] / base - 1) * 100, 2),
                     "day": round((h["Close"].iloc[s_] / base - 1) * 100, 2), "eps": None if pd.isna(row.get("Reported EPS")) else float(row["Reported EPS"]),
                     "est": None if pd.isna(row.get("EPS Estimate")) else float(row["EPS Estimate"])})
    return {"next": nxt, "past": sorted(past, key=lambda x: x["date"], reverse=True)[:8]}

if __name__ == "__main__":
    cal = json.loads(OUT.read_text(encoding="utf-8")).get("names", {}) if OUT.exists() else {}
    ok = 0
    for t in names():
        try:
            r = one(t)
            if r: cal[t] = r; ok += 1
        except Exception as e:
            print(f"  {t}: {str(e)[:80]}")
    OUT.write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "names": cal}, separators=(",", ":")), encoding="utf-8")
    print(f"earnings_export: {ok} names refreshed, {len(cal)} in the calendar -> {OUT}")
