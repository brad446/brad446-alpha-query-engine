"""cockpit_export.py - the idea ledger as one compact file for the Research Cockpit page (Brad 2026-10-11).

    python cockpit_export.py      ledger/ideas.db -> web/data/cockpit.json   (run_daily, right after idea_ledger.py)

Columnar JSON ({cols, rows}) of the last 180 feed dates, one row per idea with its outcomes at 5 / 10 / 21 sessions and at its own horizon,
plus the regime theme. web/data is publicly readable by Brad's decision (2026-10-11); the cockpit PAGE is master-only.
"""
import json, sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
DB, OUT = ROOT / "ledger" / "ideas.db", ROOT / "web" / "data" / "cockpit.json"
COLS = ["id", "asof", "protocol", "feed", "sym", "dir", "horizon", "win", "base", "n", "med", "signal", "theme",
        "r5", "r10", "r21", "rh", "hit_h", "exit_h"]


def main():
    c = sqlite3.connect(DB)
    dates = [r[0] for r in c.execute("SELECT DISTINCT asof FROM ideas ORDER BY asof DESC LIMIT 180")]
    if not dates:
        OUT.write_text(json.dumps({"generated": None, "cols": COLS, "rows": []}), encoding="utf-8"); return
    q = f"""SELECT i.idea_id, i.asof, i.protocol, i.feed, i.sym, i.dir, i.horizon, i.win, i.base, i.n, i.med, i.signal, i.extra,
                   MAX(CASE WHEN o.h = 5 THEN o.ret END), MAX(CASE WHEN o.h = 10 THEN o.ret END), MAX(CASE WHEN o.h = 21 THEN o.ret END),
                   MAX(CASE WHEN o.h = i.horizon THEN o.ret END), MAX(CASE WHEN o.h = i.horizon THEN o.hit END), MAX(CASE WHEN o.h = i.horizon THEN o.exit_date END)
            FROM ideas i LEFT JOIN outcomes o ON o.idea_id = i.idea_id
            WHERE i.asof IN ({','.join('?' * len(dates))}) GROUP BY i.idea_id ORDER BY i.asof DESC, i.protocol, i.sym"""
    rows = []
    try:
        from regime_blend import regime_for
        theme = lambda s: (regime_for(s) or {}).get("theme", "") if "/" not in s else ""
    except Exception:
        theme = lambda s: ""
    for r in c.execute(q, dates):
        (iid, asof, proto, feed, sym, d, h, win, base, n, med, sig, extra, r5, r10, r21, rh, hit, exd) = r
        rd = lambda v: None if v is None else round(v, 2)
        rows.append([iid, asof, proto, feed, sym, d, h, rd(win), rd(base), None if n is None else int(n), rd(med), (sig or "")[:140], theme(sym),
                     rd(r5), rd(r10), rd(r21), rd(rh), hit, exd])
    out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "dates": len(dates), "cols": COLS, "rows": rows}
    OUT.write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(f"cockpit_export: {len(rows)} ideas over {len(dates)} feed dates -> {OUT.name} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
