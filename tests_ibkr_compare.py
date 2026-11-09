"""tests_ibkr_compare.py - the IBKR-or-Yahoo go/no-go on fixtures. No TWS, no network, never touches the real IBKR_PRIMARY flag: python tests_ibkr_compare.py

Why these exist (2026-11-08): Nov 2, 4 and 5 all removed the IBKR flag because the nightly pass ran out of time (TWS hang, laptop asleep), with only 0.7% of
symbols flagged. Research then ran on Yahoo for days with nothing saying so. Running out of time must not read as a verdict against IBKR, and a real failure must
still switch.
"""
import json, sys, tempfile
from datetime import date
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import ibkr_compare as C

FAILS = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok: FAILS.append(name)


def rep(root, d, **k):
    r = {"date": d, "coverage_pct": 95.0, "flagged_pct": 0.7, "checked": 683, "flagged_symbols": {"BIL": {}}, "decision": "KEEP IBKR", "why": []}
    r.update(k); (root / d).mkdir(parents=True, exist_ok=True); (root / d / "report.json").write_text(json.dumps(r), encoding="utf-8")


d, on, why, ver = C.decide(95, 0.7, True, None)
check("checked and clean -> KEEP, verified", d == "KEEP IBKR" and on and ver, d)
d, on, why, ver = C.decide(95, 7.0, True, "KEEP")
check("checked and too many disagree -> REVERT even after a good run", d == "REVERT to Yahoo" and not on and ver, d)
d, on, why, ver = C.decide(80, 0.7, False, "KEEP")
check("coverage below 85 -> REVERT even when the check did not run", d == "REVERT to Yahoo" and not on, d)
d, on, why, ver = C.decide(95, 100, False, "KEEP")
check("check did not run, last verified KEEP -> HOLD IBKR, flagged unverified", d == "HOLD IBKR" and on and ver is False, d)
d, on, why, ver = C.decide(95, 100, False, "REVERT")
check("check did not run, last verified REVERT -> stays on Yahoo", d == "HOLD Yahoo" and not on, d)
d, on, why, ver = C.decide(95, 100, False, None)
check("check did not run, nothing verified -> stays on Yahoo", d == "HOLD Yahoo" and not on, d)

with tempfile.TemporaryDirectory() as t:
    root = Path(t) / "compare"; flag = Path(t) / "IBKR_PRIMARY"
    # the real history: Nov 3 clean; Nov 4 and 5 reverted because nothing ran (written before the 'verified' field existed)
    rep(root, "2026-11-03")
    rep(root, "2026-11-04", decision="REVERT to Yahoo", why=["incomplete comparison - missing x", "Yahoo check not run today"])
    rep(root, "2026-11-05", decision="REVERT to Yahoo", why=["incomplete comparison - missing x", "Yahoo check not run today"])
    check("last_verified skips the runs that never checked", C.last_verified(root, "2026-11-09") == ("2026-11-03", "KEEP"), str(C.last_verified(root, "2026-11-09")))
    check("last_verified ignores today's own report", C.last_verified(root, "2026-11-03") == (None, None), str(C.last_verified(root, "2026-11-03")))
    s = C.source_status(root, flag, date(2026, 11, 8))
    check("flag off -> says YAHOO, WARN", s["source"] == "Yahoo" and s["level"] == "WARN" and "YAHOO" in s["text"], str(s))
    flag.write_text("x")
    s = C.source_status(root, flag, date(2026, 11, 5))
    check("flag on, checked 2 sessions ago -> OK", s["source"] == "IBKR" and s["level"] == "OK", str(s))
    s = C.source_status(root, flag, date(2026, 11, 9))
    check("flag on, checked 4 sessions ago -> WARN, says the check is not completing", s["level"] == "WARN" and "not completing" in s["text"], str(s))

with tempfile.TemporaryDirectory() as t:
    root = Path(t) / "compare"
    rep(root, "2026-11-02", coverage_pct=95, flagged_pct=9.0, decision="REVERT to Yahoo", why=["Yahoo check flagged 9.0% > 5%"])
    check("a real REVERT is remembered as REVERT", C.last_verified(root, "2026-11-09") == ("2026-11-02", "REVERT"), str(C.last_verified(root, "2026-11-09")))
    rep(root, "2026-11-03", verified=False, flagged_pct=100, decision="HOLD Yahoo", why=["symbol check did not run today"])
    check("a new-format unverified report is skipped", C.last_verified(root, "2026-11-09") == ("2026-11-02", "REVERT"), str(C.last_verified(root, "2026-11-09")))

print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
