"""forward_scoreboard.py - the SATURDAY SCOREBOARD of the pre-registered forward tests (Brad 2026-11-29: 'yes' - status only, no early verdicts).
Reads the idea ledger (ledger/ideas.db) for each forward feed, counts signal-weeks logged since registration and those whose registered horizon has
matured, and shows the interim hit rate against the registered base and pass line. STATUS ONLY: a verdict is given only at the registered decision
point (30 completed signal-weeks or the registration's date). The interim read uses the ledger's own pricing of each idea, which for accel_fade is
'X vs RSP' rather than the registered measure (excess vs the class mean) - said on the page.
    python forward_scoreboard.py        (Saturdays in morning_refresh.ps1, before the Flash build)
Output web/data/forward_scoreboard.json; flash.py and morning_desk.py read it through to_html() / summary().
"""
import json, sqlite3, sys
from datetime import date, datetime
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = Path(__file__).resolve().parent; OUT = BASE / "web/data/forward_scoreboard.json"
TESTS = [
    {"feed": "rs_turn", "name": "Compass stretch roll-over", "prereg": "research_rs/prereg_rs_turn_forward_2026-11-28.json", "registered": "2026-11-28",
     "sides": [{"dir": "short", "label": "short fund vs proxy", "h": 63, "base": 53.1, "pass": 58.1, "deadline": "2027-12-31"}]},
    {"feed": "accel_fade", "name": "Fade accelerating breakouts", "prereg": "research_ride/prereg_accel_fade_forward_2026-11-29.json", "registered": "2026-11-29",
     "sides": [{"dir": "short", "label": "short vs RSP", "h": 63, "base": 51.3, "pass": 56.3, "deadline": "2027-06-30", "proxy_note": True}]},
    {"feed": "commodity_accel", "name": "Commodity acceleration", "prereg": "research_ride/prereg_commodity_accel_forward_2026-11-29.json", "registered": "2026-11-29",
     "sides": [{"dir": "long", "label": "long breakouts", "h": 21, "base": 56.7, "pass": 61.7, "deadline": "2027-12-31"},
               {"dir": "short", "label": "breakdowns vs DBC", "h": 63, "base": 51.1, "pass": 56.1, "deadline": "2027-12-31"}]},
]
NEED = 30

def build():
    con = sqlite3.connect(BASE / "ledger/ideas.db"); rows = []
    for T in TESTS:
        for S in T["sides"]:
            q = con.execute("""select i.idea_id, i.asof, i.sym, o.ret from ideas i left join outcomes o on o.idea_id = i.idea_id and o.h = ?
                               where i.feed = ? and i.dir = ? and i.asof > ? order by i.asof""", (S["h"], T["feed"], S["dir"], T["registered"])).fetchall()
            weeks, done = {}, {}
            for _, asof, sym, ret in q:
                wk = datetime.strptime(asof, "%Y-%m-%d").strftime("%G-W%V"); weeks.setdefault(wk, []).append(sym)
                if ret is not None: done.setdefault(wk, []).append(ret)
            dm = [sum(v) / len(v) for v in done.values()]
            hit = round(100 * sum(1 for x in dm if x > 0) / len(dm), 1) if dm else None
            due = len(done) >= NEED or str(date.today()) >= S["deadline"]
            rows.append({"test": T["name"], "feed": T["feed"], "side": S["label"], "h": S["h"], "signals": len(q), "weeks": len(weeks), "weeks_done": len(done),
                         "need": NEED, "hit": hit, "base": S["base"], "pass": S["pass"], "deadline": S["deadline"], "decision_due": due,
                         "proxy_note": S.get("proxy_note", False), "latest": q[-1][1] if q else None, "prereg": T["prereg"]})
    out = {"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "rows": rows}
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
    for r in rows: print(f"{r['test']} / {r['side']}: {r['signals']} signals in {r['weeks']} weeks, {r['weeks_done']}/{NEED} matured, interim hit {r['hit']} vs base {r['base']} (pass {r['pass']})")
    return out

def _load():
    try: return json.loads(OUT.read_text(encoding="utf-8"))
    except Exception: return None

def to_html():
    j = _load()
    if not j: return '<p class="muted">The forward-test scoreboard has not been built yet (Saturdays).</p>'
    tr = []
    for r in j["rows"]:
        hit = "-" if r["hit"] is None else f"{r['hit']:.0f}%"
        state = ("<b>Decision due</b>" if r["decision_due"] else f"{r['weeks_done']} of {r['need']} weeks matured")
        tr.append(f"<tr><td>{r['test']}</td><td>{r['side']}, {r['h']} sessions</td><td style='text-align:right'>{r['signals']}</td><td style='text-align:right'>{r['weeks']}</td>"
                  f"<td>{state}</td><td style='text-align:right'>{hit}</td><td style='text-align:right'>{r['base']:.1f}% / {r['pass']:.1f}%</td><td>{r['deadline']}</td></tr>")
    return ("<p class='muted'>Registered ideas building a forward record in the idea ledger (no size, no desk route). Status only: the verdict waits for "
            "30 matured signal-weeks or the deadline, whichever comes first, so an early run of good or bad weeks decides nothing. "
            f"Updated {j['built']} (Saturdays).</p>"
            "<table class='tbl'><tr><th>Test</th><th>Side</th><th>Signals</th><th>Signal-weeks</th><th>Progress</th><th>Interim hit</th><th>Base / pass line</th><th>Deadline</th></tr>"
            + "".join(tr) + "</table>"
            + ("<p class='muted'>Fade accelerating breakouts: the interim read prices each idea against RSP; the registered decision uses the excess over the "
               "stock or ETF class average.</p>" if any(r["proxy_note"] for r in j["rows"]) else ""))

def summary():
    j = _load()
    if not j: return None
    parts = [f"{r['test']} ({r['side']}) {r['weeks_done']}/{r['need']}" + (" DECISION DUE" if r["decision_due"] else "") for r in j["rows"]]
    return "Forward tests, matured signal-weeks: " + "; ".join(parts) + ". Status only, no verdicts yet."

if __name__ == "__main__":
    build()
