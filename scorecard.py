"""scorecard.py - the per-node SCORECARD of the decision function (Brad 2026-10-14; spec docs/decision_records_spec.md section 3).

    python scorecard.py      ledger/decisions.db + ledger/summary.json -> ledger/scorecard.json (read by flash.py section 5)

Each node is scored against a counterfactual that does NOT use it. Every number carries its n; below MIN_N decisions a node says
"too few" and gives no verdict; overlapping trades are not independent. The scorecard never changes a rule - a node that trails its
counterfactual over FLAG_N+ decisions is FLAGGED for Brad.
"""
import json, sqlite3, statistics as st
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent
DB = ROOT / "ledger" / "decisions.db"
OUT = ROOT / "ledger" / "scorecard.json"
MIN_N, FLAG_N = 10, 30


def rows(c, sql, args=()):
    c.row_factory = sqlite3.Row
    return [dict(r) for r in c.execute(sql, args).fetchall()]


POS = {p["id"]: p for p in json.loads((ROOT / "web" / "data" / "option_positions.json").read_text(encoding="utf-8"))}
def kind_of(pid):
    """sizing classes with a COMPARABLE capital basis: stock/ETF (notional), debit option (premium = the risk), future (notional).
    Credit spreads are left out of the sizing test (their logged capital is the credit, not the risk)."""
    p = POS.get(pid) or {}
    if p.get("asset_class") == "future": return "future"
    if p.get("structure") in ("long_equity", "short_index"): return "stock"
    if p.get("premium_kind") == "debit": return "debit option"
    return "credit option"


def closed_entries(c):
    out = []
    for r in rows(c, "SELECT * FROM decisions WHERE kind IN ('enter','override') AND outcome IS NOT NULL"):
        o = json.loads(r["outcome"])
        if o.get("ret_pct") is None: continue
        r["o"] = o; r["k"] = kind_of(r["position_id"]); out.append(r)
    return out


def stats(xs):
    rets = [x["o"]["ret_pct"] for x in xs]
    if not rets: return {"n": 0}
    return {"n": len(rets), "win": round(sum(1 for x in xs if x["o"]["realized"] > 0) / len(xs) * 100, 1),
            "mean_ret": round(st.mean(rets), 2), "median_ret": round(st.median(rets), 2),
            "realized": round(sum(x["o"]["realized"] for x in xs))}


def verdict(n, better, label):
    if n < MIN_N: return f"too few ({n} < {MIN_N})"
    if better is None: return "measured - no counterfactual yet"
    if n >= FLAG_N and not better: return f"FLAG: {label}"
    return "ahead of its counterfactual" if better else "behind its counterfactual (watch)"


def main():
    c = sqlite3.connect(DB)
    # LIVE build (Brad 2026-10-26: "Oct 22"): score only decisions and primary lists from go-live on. TEMP views shadow the tables for every
    # query below (SQLite resolves temp objects first); the demo-era rows stay in decisions.db untouched.
    import vehicle as _veh
    if _veh.demo_frozen():
        c.execute("CREATE TEMP VIEW decisions AS SELECT * FROM main.decisions WHERE substr(ts,1,10) >= '2026-10-22'")
        c.execute("CREATE TEMP VIEW primary_log AS SELECT * FROM main.primary_log WHERE asof >= '2026-10-22'")
    E = closed_entries(c)
    nodes = []

    # N3 ideas - claimed vs realized (idea ledger)
    sm = json.loads((ROOT / "ledger" / "summary.json").read_text(encoding="utf-8")) if (ROOT / "ledger" / "summary.json").exists() else {}
    prot = sm.get("protocols") or sm.get("rows") or []
    scored = sum(int(p.get("scored") or 0) for p in prot) if isinstance(prot, list) else 0
    nodes.append({"node": "N3 Ideas", "score": "claimed win vs realized hit, per protocol", "n": scored,
                  "detail": "idea ledger outcomes (first ones mature ~Oct 16) - full table in the Research Cockpit",
                  "verdict": verdict(scored, None, "")})

    # N4 filter - Flash TRADE tier vs WATCH vs all primary (logging since 2026-10-13)
    pl = rows(c, "SELECT tier, COUNT(*) n FROM primary_log GROUP BY tier")
    npl = sum(r["n"] for r in pl)
    nodes.append({"node": "N4 Filter", "score": "TRADE tier vs WATCH tier vs every primary idea (forward return at horizon)", "n": npl,
                  "detail": f"primary ideas logged since go-live 2026-10-22: {', '.join(f'{r['tier']} {r['n']}' for r in pl) or 'none'}; scored once their horizons pass",
                  "verdict": "logging - scored once horizons pass"})

    # N5 sizing - within each class with a comparable capital basis: actual sizes vs the same trades at that class's average capital
    det, n5, ahead = [], 0, []
    for k in ("stock", "debit option", "future"):
        xs = [x for x in E if x["k"] == k and x["o"].get("capital")]
        if len(xs) < 3: continue
        cbar = st.mean(x["o"]["capital"] for x in xs)
        actual = sum(x["o"]["realized"] for x in xs); equal = sum(x["o"]["ret_pct"] / 100 * cbar for x in xs)
        det.append(f"{k} n={len(xs)}: actual {actual:+,.0f} vs equal-size {equal:+,.0f}"); n5 += len(xs); ahead.append(actual >= equal)
    nodes.append({"node": "N5 Sizing", "score": "P&L of the sizes used vs the same trades at equal capital, within each instrument class (credit spreads excluded)",
                  "n": n5, "detail": " | ".join(det) or "too few closed trades per class",
                  "verdict": verdict(n5, (sum(ahead) >= len(ahead) / 2) if ahead else None, "sizing trails equal size")})

    # N7 overrides - Brad's entries vs rule entries; Brad's exits vs rule exits
    ov, ru = [x for x in E if x["override"]], [x for x in E if not x["override"]]
    so, sr = stats(ov), stats(ru)
    better = (so.get("win", 0) >= sr.get("win", 0)) if so["n"] and sr["n"] else None      # win rate: comparable across instrument classes; mean % is not
    nodes.append({"node": "N7 Overrides (entries)", "score": "override entries vs rule entries - win rate and mean return on capital", "n": so["n"],
                  "detail": f"overrides n={so['n']} win {so.get('win')}% · {so.get('realized', 0):+,} total ({so.get('realized', 0) / max(so['n'], 1):+,.0f}/decision) | "
                            f"rule n={sr['n']} win {sr.get('win')}% · {sr.get('realized', 0):+,} total ({sr.get('realized', 0) / max(sr['n'], 1):+,.0f}/decision)",
                  "verdict": verdict(so["n"], better, "override entries trail rule entries")})
    ex = rows(c, "SELECT who, COUNT(*) n, SUM(json_extract(outcome,'$.realized')) r FROM decisions WHERE kind='exit' GROUP BY who")
    nodes.append({"node": "N7 Overrides (exits)", "score": "discretionary exits vs rule exits (realized at the exit; what-happened-next comparison pending)",
                  "n": sum(r["n"] for r in ex if r["who"] == "brad"),
                  "detail": " | ".join(f"{r['who']}: {r['n']} exits, {r['r'] or 0:+,.0f}" for r in ex),
                  "verdict": "measured - counterfactual (price after the exit) pending"})

    # N8 execution - model ledger fills ARE mids
    nodes.append({"node": "N8 Execution", "score": "fill vs IBKR mid at decision time", "n": 0,
                  "detail": "the model ledger fills at the mid by construction - measurable once broker fills exist",
                  "verdict": "not measurable on a model ledger"})

    # N9 exits - capture of the best open P&L; gave-it-back rate
    cap_ = [x["o"]["capture_pct"] for x in E if x["o"].get("capture_pct") is not None]
    gave = [x for x in E if (x["o"].get("best") or 0) > 0 and x["o"]["realized"] <= 0]
    ever = sum(1 for x in E if (x["o"].get("best") or 0) > 0)
    nodes.append({"node": "N9 Exits", "score": "trades ever green (on daily marks) that finished flat or red; capture = realized / best daily-mark P&L", "n": ever,
                  "detail": (f"median capture {st.median(cap_):.0f}% · {len(gave)} of {sum(1 for x in E if (x['o'].get('best') or 0) > 0)} trades that were ever "
                             f"green finished flat or red") if cap_ else "no closed trades with a P&L history",
                  "verdict": verdict(ever, (len(gave) / ever <= 0.25) if ever else None, "over a quarter of green trades finish flat or red")})

    # by source - every feed's closed decisions
    src = {}
    for x in E: src.setdefault(x["source"] or "(none)", []).append(x)
    by_src = sorted(({"source": k, **{kk: vv for kk, vv in stats(v).items() if kk != "mean_ret"}} for k, v in src.items()), key=lambda r: -r["n"])

    # this week's decision log (most recent 25)
    recent = rows(c, "SELECT ts, kind, who, sym, dir, rule_says, decided, override, why FROM decisions ORDER BY ts DESC LIMIT 25")
    tot = c.execute("SELECT COUNT(*), SUM(override) FROM decisions").fetchone()
    out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "min_n": MIN_N, "flag_n": FLAG_N, "decisions": tot[0], "overrides": tot[1],
           "closed_entries": len(E), "nodes": nodes, "by_source": by_src, "recent": recent}
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"scorecard: {tot[0]} decisions, {len(E)} closed entries")
    for nd in nodes: print(f"  {nd['node']:<24} n={nd['n']:<4} {nd['verdict']:<40} {nd['detail'][:150]}")
    for s in by_src[:12]: print(f"  src {s['source']:<20} n={s['n']:<3} win {s.get('win')}% median {s.get('median_ret')}% {s.get('realized', 0):+,}")


if __name__ == "__main__":
    import sys; sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
