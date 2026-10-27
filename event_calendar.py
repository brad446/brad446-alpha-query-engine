"""event_calendar.py - earnings + macro dates for the candidate funnel and the briefs (Brad 2026-10-10).

    python event_calendar.py            refresh earnings for every single-stock name in tonight's feeds + the open book -> ledger/events.json
    import event_calendar as EC;  EC.events_between(sym, d0, d1)   -> [(date, kind, label)] inside a holding window

Earnings: yfinance Ticker.calendar per name, cached; a name is re-fetched when its cache is older than 3 days or its date has passed.
ETFs, futures, ratios and indexes have no earnings (a ratio's legs are checked one by one).
Macro: FOMC decisions (federalreserve.gov, fetched 2026-10-10; 2027 tentative until confirmed), CPI and Employment Situation releases
(bls.gov schedules, fetched 2026-10-10). Only published dates are listed - nothing is estimated. Update the tables when the agencies publish.
Why: earnings inside the holding window disqualified most of the 2026-10-09 candidates, and checking by hand does not scale.
"""
import json, re, sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent
OUT = ROOT / "ledger" / "events.json"

FOMC = ["2026-10-28", "2026-12-09", "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28", "2027-09-15", "2027-10-27", "2027-12-08"]
CPI = ["2026-11-10", "2026-12-10", "2027-01-13", "2027-02-11", "2027-03-10", "2027-04-13", "2027-05-12", "2027-06-10", "2027-07-14",
       "2027-08-11", "2027-09-14", "2027-10-14", "2027-11-10", "2027-12-10"]          # BLS lists no further October 2026 CPI release
NFP = ["2026-11-06", "2026-12-04", "2027-01-08", "2027-02-05", "2027-03-05", "2027-04-02", "2027-05-07", "2027-06-04", "2027-07-02",
       "2027-08-06", "2027-09-03", "2027-10-08", "2027-11-05", "2027-12-03"]
MACRO = [(d, "macro", "FOMC decision") for d in FOMC] + [(d, "macro", "CPI") for d in CPI] + [(d, "macro", "Payrolls") for d in NFP]
NO_EARNINGS = re.compile(r"(=F$|^\^|/|-USD$)")


def load():
    try: return json.loads(OUT.read_text(encoding="utf-8"))
    except Exception: return {"earnings": {}, "fetched": {}}


def refresh(symbols):
    import yfinance as yf, warnings
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    warnings.filterwarnings("ignore")
    ev = load(); today = date.today().isoformat(); n = 0
    for s in sorted(set(symbols)):
        if NO_EARNINGS.search(s): continue
        got, when = ev["earnings"].get(s), ev["fetched"].get(s)
        stale = not when or (date.fromisoformat(when) < date.today() - timedelta(days=3)) or (got and got < today)
        if not stale: continue
        try:
            cal = yf.Ticker(s).calendar
            ed = cal.get("Earnings Date") if isinstance(cal, dict) else None
            nxt = sorted(str(d) for d in (ed or []) if str(d) >= today)
            ev["earnings"][s] = nxt[0] if nxt else None
        except Exception:
            ev["earnings"][s] = None
        ev["fetched"][s] = today; n += 1
    ev["generated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(ev, indent=1, sort_keys=True), encoding="utf-8")
    return n


_CAL = None
def _top400():
    """web/data/earnings_calendar.json names -> {next: {date, when}} (top 400 by market cap + Range-Close + held + watch list)."""
    global _CAL
    if _CAL is None:
        try: _CAL = json.loads((ROOT / "web" / "data" / "earnings_calendar.json").read_text(encoding="utf-8")).get("names", {})
        except Exception: _CAL = {}
    return _CAL

def events_between(sym, d0, d1, ev=None):
    """earnings of the name (each leg of a ratio) and macro releases falling in [d0, d1] (ISO dates, inclusive)."""
    ev = ev or load(); out = []
    cal = _top400()
    for leg in str(sym).split("/"):
        # 2026-10-22: also the TOP-400 earnings calendar (earnings_export.py, nightly) - WAT (Nov 3) was missing from ledger/events.json and the
        # Flash called it a TRADE with its report inside the window
        es = {ev.get("earnings", {}).get(leg), ((cal.get(leg) or {}).get("next") or {}).get("date")}
        for e in sorted(x for x in es if x):
            if d0 <= e <= d1: out.append((e, "earnings", f"{leg} earnings"))
    out += [m for m in MACRO if d0 <= m[0] <= d1]
    return sorted(out)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.path.insert(0, str(ROOT))
    import idea_feeds as F
    syms = {l for _, _, ideas in F.read_all() for i in ideas for l in F.price_sym(i["sym"]).split("/")}
    try:
        pos = json.loads((ROOT / "web" / "data" / "option_positions.json").read_text(encoding="utf-8"))
        syms |= {str(p.get("ticker") or "").split(".")[0] for p in pos if not p.get("closed") and p.get("status") == "filled"}
    except Exception:
        pass
    n = refresh({s for s in syms if s})
    ev = load()
    soon = sorted((d, s) for s, d in ev["earnings"].items() if d and d <= (date.today() + timedelta(days=31)).isoformat())
    print(f"event_calendar: refreshed {n} names; {sum(1 for v in ev['earnings'].values() if v)} with a known next earnings date; "
          f"{len(soon)} report in the next 31 days")
