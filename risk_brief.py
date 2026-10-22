"""risk_brief.py -> web/data/risk_brief.json - the analytics behind the terminal Risk Briefing (Brad 2026-10-17: "build this as a separate
risk briefing model; add more concepts from Kenneth Grant's Trading Risk ... a trading strategy that builds from Kelly bet size with
position size minimums ... to maximums ... a strong thesis around our trading, the IBKR portfolio margin rules and our ability to lever
our cash for this Traveler Fund").

Reads only ledgers of record + derived files: ledger/decisions.db (entries with realized / capital / ret / days), ledger/ideas.db
(every feed idea + scored outcomes), backtest/pm_backtest.json (pm_backtest.py). Writes numbers only; the page (risk_brief_view.py)
carries the policy text.
  1. SIZE BUCKETS  - desk entries by opening capital as % of NAV (stocks; debit options): n, win, mean return on capital, total P&L,
                     and the equal-size counterfactual (the scorecard's N5 method).
  2. HOLDING TIME  - median days held, winners vs losers (Grant: are we sitting in losers longer than winners?).
  3. CONCENTRATION - share of total realized P&L from the top 10% / top 10 trades; the worst 10% (the tail you must survive).
  4. KELLY MAP     - the house quarter-Kelly of every logged idea (claimed stats) by bucket, with realized 5-day hit where scored.
  5. CAPITAL       - return on PM margin used, average utilization (the idle-capital cost).
"""
import json, sqlite3, statistics as stt
from pathlib import Path

BASE = Path(__file__).resolve().parent
import sys; sys.path.insert(0, str(BASE)); import vehicle as _veh
NAV = _veh.nav(1_250_000)   # dollars on the LIVE net liquidation (2026-10-22); the evidence (decisions ledger, PM backtest) is still the demo record
dec = sqlite3.connect(BASE / "ledger" / "decisions.db")
E = []
for pid, sym, src, plan, out in dec.execute("select position_id, sym, source, plan, outcome from decisions where kind in ('enter','override') and outcome like '%realized%'"):
    o = json.loads(out); pl = json.loads(plan or "{}")
    if o.get("capital") in (None, 0): continue
    E.append({"id": pid, "sym": sym, "src": src, "st": pl.get("structure"), **o})
P = {p["id"]: p for p in json.loads((BASE / "web/data/option_positions.json").read_text(encoding="utf-8"))}
def cls(e):
    p = P.get(e["id"], {})
    if p.get("asset_class") in ("future", "future_option"): return "future"
    if e["st"] in ("long_equity", "short_index"): return "stock"
    if p.get("premium_kind") == "credit": return "credit"
    return "debit_option"
for e in E: e["cls"] = cls(e); e["pct"] = e["capital"] / NAV * 100

def bucket_table(rows, edges):
    out = []
    cbar = stt.mean(r["capital"] for r in rows) if rows else 0
    for lo, hi in edges:
        xs = [r for r in rows if lo <= r["pct"] < hi]
        if not xs: out.append({"band": f"{lo:g}-{hi:g}%", "n": 0}); continue
        out.append({"band": f"{lo:g}-{hi:g}%" if hi < 99 else f"{lo:g}%+", "n": len(xs), "win": round(sum(x["win"] for x in xs) / len(xs) * 100),
                    "ret": round(stt.mean(x["ret_pct"] for x in xs), 2), "med_ret": round(stt.median(x["ret_pct"] for x in xs), 2),
                    "pnl": round(sum(x["realized"] for x in xs)), "pnl_equal": round(sum(x["ret_pct"] / 100 * cbar for x in xs)),
                    "avg_pct": round(stt.mean(x["pct"] for x in xs), 2)})
    return {"rows": out, "n": len(rows), "actual": round(sum(r["realized"] for r in rows)),
            "equal": round(sum(r["ret_pct"] / 100 * cbar for r in rows)), "cbar_pct": round(cbar / NAV * 100, 2)}

stock = [e for e in E if e["cls"] == "stock"]; dopt = [e for e in E if e["cls"] == "debit_option"]
res = {"sizes": {"stock": bucket_table(stock, [(0, 3), (3, 5), (5, 7), (7, 999)]),
                 "debit_option": bucket_table(dopt, [(0, 0.5), (0.5, 1), (1, 2), (2, 999)])}}

# 2. holding time
W = [e["days"] for e in E if e.get("days") is not None and e["realized"] > 0]; L = [e["days"] for e in E if e.get("days") is not None and e["realized"] < 0]
res["holding"] = {"win_med": stt.median(W), "loss_med": stt.median(L), "win_mean": round(stt.mean(W), 1), "loss_mean": round(stt.mean(L), 1), "n_win": len(W), "n_loss": len(L),
                  "loss_over_10d": sum(d > 10 for d in L), "win_over_10d": sum(d > 10 for d in W)}
# 3. concentration
R = sorted((e["realized"] for e in E), reverse=True); tot = sum(R); k = max(1, len(R) // 10)
res["concentration"] = {"n": len(R), "total": round(tot), "top10pct": round(sum(R[:k])), "top10pct_share": round(sum(R[:k]) / tot * 100), "top10": round(sum(R[:10])),
                        "top10_share": round(sum(R[:10]) / tot * 100), "bottom10pct": round(sum(R[-k:])), "ex_top10": round(tot - sum(R[:10])),
                        "best": [(e["sym"], round(e["realized"])) for e in sorted(E, key=lambda e: -e["realized"])[:5]],
                        "worst": [(e["sym"], round(e["realized"])) for e in sorted(E, key=lambda e: e["realized"])[:5]]}
# 4. Kelly map on logged ideas
ide = sqlite3.connect(BASE / "ledger" / "ideas.db")
def qk(w, n, med):
    w = w / 100 if w > 1 else w; p = (w * n + 12.5) / (n + 25); b = min(abs(med), 8) / 3
    if b <= 0: return 0.0
    return max(0.0, (p - (1 - p) / b) / 4) * 100
rows = ide.execute("select i.idea_id, i.win, i.base, i.n, i.med, o.hit, o.ret from ideas i left join outcomes o on o.idea_id = i.idea_id and o.h = 5 where i.win is not null and i.n is not null and i.med is not null").fetchall()
km = []
for lo, hi in [(0, 0.01), (0.01, 1), (1, 3), (3, 5), (5, 7), (7, 999)]:
    xs = [r for r in rows if lo <= qk(r[1], r[3], r[4]) < hi]; sc = [r for r in xs if r[5] is not None]
    km.append({"band": "0 (no edge)" if hi == 0.01 else (f"{lo:g}-{hi:g}%" if hi < 99 else f"{lo:g}%+"), "n": len(xs),
               "claimed": round(stt.mean(r[1] for r in xs), 1) if xs else None, "scored": len(sc),
               "hit5": round(sum(r[5] for r in sc) / len(sc) * 100) if sc else None, "ret5": round(stt.mean(r[6] for r in sc), 2) if sc else None})
res["kelly_map"] = {"rows": km, "n": len(rows), "window": ide.execute("select min(asof), max(asof) from ideas").fetchone()}
# 5. capital efficiency (desk as booked, from the backtest replay)
bt = json.loads((BASE / "backtest" / "pm_backtest.json").read_text(encoding="utf-8"))
dd = bt["desk_days"]; avg_m = stt.mean(o["maint"] for o in dd)
res["capital"] = {"avg_maint": round(avg_m), "avg_util": round(stt.mean(o["util"] for o in dd) * 100, 1), "peak_util": round(max(o["util"] for o in dd) * 100, 1),
                  "pnl": dd[-1]["E"] - NAV, "ret_on_margin": round((dd[-1]["E"] - NAV) / avg_m * 100), "days": len(dd)}
res["backtest"] = {"summary": bt["summary"], "window": bt["window"], "asof": bt["asof"]}
(BASE / "web/data/risk_brief.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: v for k, v in res.items() if k != "backtest"}, indent=1, default=str))
