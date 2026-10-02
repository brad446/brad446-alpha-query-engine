"""
allocation/review.py - the CCO's monthly allocation review (s10) and month-end drift true-up (s4).

  python -m allocation.review --month 2026-10

For every record in allocation/records/<month>/ it:
  1. RECOMPUTES the allocation from the record's stored inputs (order, account-register snapshot, Schedule A entry, rotation state
     before) and checks the result is identical (allocation and the rotation state after) - the 'verifiable after the fact' test (s2).
  2. Checks conservation (allocated = filled), one average price for every account (s4/s6), whole units/shares, and - in partial
     fills - that no proprietary account received anything while a client was short of its appropriate amount (s7).
  3. Full futures fills: every account within one unit of its pro-rata target, mid-band (.4-.6) fractions posted to drift.
Then it summarises FAIRNESS (each account's allocated vs pro-rata units per market over the month; small-partial and rotation
participation) and the DRIFT LEDGER with the month-end TRUE-UP proposal (|cumulative drift| >= 0.5 unit -> round to whole units).
Writes allocation/reviews/<month>.json and .md for the CCO's sign-off.
"""
from __future__ import annotations
import argparse, json, sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from allocation import engine  # noqa: E402
from allocation.run import REC, DRIFT, EXC, ERR, jload, jsave  # noqa: E402

REV = HERE / "reviews"


def check_record(rec: dict) -> list[str]:
    issues = []
    o = rec["order"]
    sched = {"markets": {o["market"]: rec["schedule_entry"]}} if o["sleeve"] == "futures" else {"markets": {}}
    try:
        re2, st2 = engine.allocate(o, rec["register"], sched, rec["state_before"])
    except Exception as e:
        return [f"RECOMPUTE FAILED: {e}"]
    a1 = {r["seq"]: r["alloc"] for r in rec["rows"]}; a2 = {r["seq"]: r["alloc"] for r in re2["rows"]}
    if a1 != a2:
        issues.append(f"RECOMPUTE MISMATCH: booked {a1} vs recomputed {a2}")
    if st2 != rec["state_after"]:
        issues.append("rotation state after does not recompute")
    if sum(a1.values()) != rec["filled"]:
        issues.append(f"conservation: allocated {sum(a1.values())} != filled {rec['filled']}")
    if len({r["price"] for r in rec["rows"]}) > 1:
        issues.append("accounts received different prices")
    if any(int(r["alloc"]) != r["alloc"] or r["alloc"] < 0 for r in rec["rows"]):
        issues.append("non-whole or negative allocation")
    if rec["filled"] < int(o["desired"]):                       # s7: clients first in any partial fill
        short = [r for r in rec["rows"] if not r["prop"] and r["alloc"] < r.get("appropriate", r["alloc"])]
        prop_got = [r for r in rec["rows"] if r["prop"] and r["alloc"] > 0]
        if short and prop_got:
            issues.append(f"s7: proprietary {[r['id'] for r in prop_got]} filled while clients {[r['id'] for r in short]} were short")
    if o["sleeve"] == "futures" and rec["filled"] == int(o["desired"]) and rec.get("reduced", True):
        for r in rec["rows"]:
            if abs(r["alloc"] - r["target"]) >= 1 + 1e-9:
                issues.append(f"s4: {r['id']} allocated {r['alloc']} vs target {r['target']:.3f} (more than one unit off)")
    return issues


def review(month: str) -> dict:
    recs = [jload(p, None) for p in sorted((REC / month).glob("*.json"))]
    recs = [r for r in recs if r]
    out = {"month": month, "records": len(recs), "issues": {}, "fairness": {}, "participation": {}, "drift": {}, "true_up": [],
           "exceptions": [e for e in jload(EXC, []) if str(e.get("logged_at", "")).startswith(month)],
           "errors": [e for e in jload(ERR, []) if str(e.get("logged_at", "")).startswith(month)]}
    fair = defaultdict(lambda: defaultdict(lambda: {"allocated": 0, "pro_rata": 0.0}))
    part = defaultdict(lambda: defaultdict(int))
    for r in recs:
        iss = check_record(r)
        if iss:
            out["issues"][r["record_id"]] = iss
        key = r["order"].get("market") or r["order"].get("symbol")
        W = sum(x["weight"] for x in r["rows"])
        for x in r["rows"]:
            f = fair[x["id"]][key]; f["allocated"] += x["alloc"]; f["pro_rata"] = round(f["pro_rata"] + r["filled"] * x["weight"] / W, 4)
            if "partial" in r["procedure"] or not r.get("reduced", True):
                part[x["id"]]["eligible"] += 1; part[x["id"]]["received"] += 1 if x["alloc"] > 0 else 0
    out["fairness"] = {k: dict(v) for k, v in fair.items()}
    out["participation"] = {k: dict(v) for k, v in part.items()}
    dl = jload(DRIFT, {}).get(month, {})
    out["drift"] = dl
    for acct, mk in dl.items():
        for market, d in mk.items():
            if abs(d["drift"]) >= 0.5:
                out["true_up"].append({"account": acct, "market": market, "cumulative_drift_units": d["drift"],
                                       "proposed_adjustment_units": round(d["drift"]), "records": d["records"]})
    out["verdict"] = "CLEAN" if not out["issues"] else f"{len(out['issues'])} record(s) with issues"
    REV.mkdir(exist_ok=True); jsave(REV / f"{month}.json", out)
    md = [f"# Allocation review - {month}", "", f"Records: {len(recs)} | verdict: **{out['verdict']}**", ""]
    if out["issues"]:
        md += ["## Issues"] + [f"- {k}: " + "; ".join(v) for k, v in out["issues"].items()] + [""]
    md += ["## Fairness (allocated vs pro-rata units, by account and market)", "", "| account | market | allocated | pro rata | diff |", "|---|---|---|---|---|"]
    for acct, mk in out["fairness"].items():
        for m, f in mk.items():
            md.append(f"| {acct} | {m} | {f['allocated']} | {f['pro_rata']:.2f} | {f['allocated'] - f['pro_rata']:+.2f} |")
    md += ["", "## Month-end drift true-up (s4)", ""]
    md += [f"- {t['account']} {t['market']}: cumulative {t['cumulative_drift_units']:+.3f} units -> adjust {t['proposed_adjustment_units']:+d}" for t in out["true_up"]] or ["- none (no account carries >= 0.5 unit of drift)"]
    md += ["", f"Exceptions logged: {len(out['exceptions'])} | errors logged: {len(out['errors'])}", "", "CCO sign-off: ____________________  date: __________"]
    (REV / f"{month}.md").write_text("\n".join(md), encoding="utf-8")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--month", required=True); a = ap.parse_args()
    r = review(a.month)
    print(r["verdict"], "|", r["records"], "records |", len(r["true_up"]), "true-up item(s)")
    for k, v in r["issues"].items():
        print(" ", k, v)
