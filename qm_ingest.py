"""qm_ingest.py - pull Query Machine trading briefs from the research site onto the trading machine (Brad 2026-10-14).

The research page (query_machine.html) sends a brief with POST /api/brief -> D1 table qm_briefs (status 'new'); the worker accepts
desk sessions ONLY (master / DESK_USERS), so advisor-submitted ideas can never arrive here (firewall). This script:
  1. reads every 'new' brief,
  2. appends it to web/data/qm_briefs.json (newest 60 kept) -> the AQI terminal Radar shows them under "Query Machine briefs",
  3. marks the D1 rows 'staged'.
Nothing is placed: a brief is research staged for review; Brad books it (or not) in chat, with the house sizing rules.
    python qm_ingest.py            (hourly pass, after zone_engine)
    python qm_ingest.py --dry      (show what would be pulled)
"""
import json, os, sys, shutil, subprocess
from datetime import datetime
from pathlib import Path

D = Path(__file__).parent
OUT = D / "web" / "data" / "qm_briefs.json"
WRANGLER = Path(os.environ.get("APPDATA", r"C:\Users\bsul\AppData\Roaming")) / "npm" / "node_modules" / "wrangler" / "bin" / "wrangler.js"
NODE = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
ENV = {**os.environ, "CI": "true", "WRANGLER_SEND_METRICS": "false", "NO_UPDATE_NOTIFIER": "1"}
DDL = ("CREATE TABLE IF NOT EXISTS qm_briefs (id TEXT PRIMARY KEY, created TEXT, username TEXT, ticker TEXT, direction TEXT, "
       "horizon INTEGER, verdict TEXT, payload TEXT, status TEXT)")


def d1(sql):
    """SQL against the research site's D1 (wrangler via node, no shell). Returns result rows."""
    args = [NODE, str(WRANGLER), "d1", "execute", "aqr-clients", "--remote", "--config", str(D / "wrangler.advisor.toml"), "--json", "--command", sql]
    r = subprocess.run(args, capture_output=True, text=True, env=ENV, cwd=str(D), timeout=180)
    if r.returncode != 0:
        raise RuntimeError(f"d1 failed: {(r.stderr or r.stdout)[-300:]}")
    i = r.stdout.find("[")
    return json.loads(r.stdout[i:])[0].get("results", []) if i >= 0 else []


def lit(v):
    return "NULL" if v is None else "'" + str(v).replace("'", "''") + "'"


def main(dry=False):
    d1(DDL)
    rows = d1("SELECT id, created, username, ticker, direction, horizon, verdict, payload FROM qm_briefs WHERE status = 'new' ORDER BY created LIMIT 25")
    have = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else []
    ids = {b.get("id") for b in have}
    got = []
    for r in rows:
        if r["id"] in ids:
            continue
        try:
            b = json.loads(r["payload"] or "{}")
        except Exception:
            b = {"error": "unreadable payload"}
        b.update({"id": r["id"], "sent": r["created"], "by": r["username"], "status": "staged", "pulled": datetime.now().strftime("%Y-%m-%d %H:%M")})
        got.append(b)
    print(f"qm_ingest: {len(rows)} new brief(s) in D1, {len(got)} to stage" + (" (dry run)" if dry else ""))
    for b in got:
        print(f"  {b['id']}  {b.get('ticker')}  {b.get('direction')}  +{b.get('horizon')}d  {b.get('verdict')}  Blend {b.get('sizing', {}).get('blend')}%")
    if dry or not rows:
        return
    have = (got[::-1] + have)[:60]
    OUT.write_text(json.dumps(have, ensure_ascii=False, indent=1), encoding="utf-8")
    d1("UPDATE qm_briefs SET status = 'staged' WHERE id IN (" + ",".join(lit(r["id"]) for r in rows) + ")")


if __name__ == "__main__":
    main(dry="--dry" in sys.argv)
