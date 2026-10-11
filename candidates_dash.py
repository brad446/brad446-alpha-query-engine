"""candidates_dash.py - flatten candidates/latest*.json into the two tables the "Daily Candidates" dashboard artifact reads (Brad 2026-10-10).

    python candidates_dash.py   -> candidates/dash_rows.json (one row per trade/watch candidate, daily + weekly)
                                   candidates/dash_meta.json (one row per mode: feed date, data gate, counts, headline)
Run in run_daily after candidates_page.py; the 07:00 scheduled Claude task uploads both files to the artifact and sends the push.
"""
import json
from pathlib import Path

ROOT = Path(__file__).parent / "candidates"


def flat(o, mode):
    rows = []
    for r in o.get("candidates", []):
        h = r.get("horizon"); t = (r.get("retest") or {}).get("h", {}); x = t.get(str(h)) or t.get(h) or {}
        full, pre, post = x.get("full") or {}, x.get("pre2023") or {}, x.get("since2023") or {}
        cd = r.get("card") or {}
        rows.append({"mode": mode, "tier": r["tier"], "sym": r["sym"], "dir": r["dir"], "horizon": h,
                     "win": full.get("win"), "base": full.get("base"), "n": full.get("n"), "p": full.get("p"), "median": full.get("med"),
                     "win_pre2023": pre.get("win"), "win_since2023": post.get("win"),
                     "kelly": r.get("kelly"), "brier": r.get("brier"), "blend": r.get("blend"), "tef": r.get("tef"),
                     "families": ", ".join(r.get("families") or []), "feed_edge_pts": r.get("ev_edge"),
                     "why": "; ".join(r.get("why") or []), "expression": cd.get("expression"), "option": cd.get("option"),
                     "linear_usd": cd.get("linear_usd"), "ladder": " / ".join(f"{v:+.1f}%" for v in (cd.get("ladder_pct") or [])),
                     "hard_stop_pct": cd.get("hard_stop_pct"), "time_exit": cd.get("time_exit"),
                     "events": ", ".join(f"{e['what']} {e['date']}" for e in r.get("events") or [])})
    return rows


def main():
    rows, meta = [], []
    for mode, fn in (("daily", "latest.json"), ("weekly", "latest_weekly.json")):
        try: o = json.loads((ROOT / fn).read_text(encoding="utf-8"))
        except Exception: continue
        rows += flat(o, mode)
        C = o["counts"]; trades = [r for r in o["candidates"] if r["tier"] == "trade"]
        head = (f"{C['trade']} trade" + ("s" if C["trade"] != 1 else "") + (": " + ", ".join(f"{r['sym']} {r['dir']} (Blend {r['blend']}%)" for r in trades[:3]) if trades else " - no trade today")
                + f" · {C['watch']} watch · data {o['data_gate']['status']}")
        meta.append({"mode": mode, "asof": o.get("asof"), "generated": o.get("generated"), "gate": o["data_gate"]["status"],
                     "gate_issues": "; ".join(o["data_gate"]["issues"])[:400], "pool": C["pool"], "trade": C["trade"], "watch": C["watch"], "cut": C["cut"],
                     "retest_passes": C["retest_passes"], "retest_tests": C["retest_tests"], "headline": head})
    (ROOT / "dash_rows.json").write_text(json.dumps(rows, indent=0), encoding="utf-8")
    (ROOT / "dash_meta.json").write_text(json.dumps(meta, indent=0), encoding="utf-8")
    print(f"candidates_dash: {len(rows)} rows; " + " | ".join(f"{m['mode']} {m['asof']}: {m['headline']}" for m in meta))


if __name__ == "__main__":
    main()
