"""
build_bt_plan.py - freeze the Best Trades board into a 5-tranche deploy plan (Brad 2026-09-22: "execute your best ideas in 5
tranches thru the session ... instead of selling options outright, create a short put spread for RMBS").
The pick / convert / skip rules live in bt_rules.py - the SAME rules the Radar cards use, so the two can never disagree:
  PICK      Kelly growth g >= 3 and the structure's bias agrees with the idea's direction
  DEFINED   naked SHORT options -> the short spread; naked LONG calls/puts and debit spreads kept as-is
  SKIP      covered calls/puts, neutral vol, and names ALREADY HELD (Brad 2026-09-23: MRVL held 255/235 vs a 260/235 board -
            topping up would have added contracts at new strikes to a position recorded at the old ones)
  SIZE      quarter-Kelly of the chosen structure: options risk <= 0.75% NAV, stock notional <= 7.5% NAV
Writes web/data/bt_deploy_plan.json in deploy_kelly_tranche.py's format (tranches = 5) + stock legs; every leg carries
feed = "Best Trades" so the position is attributed to its research feed from the first fill.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json
from pathlib import Path
from bt_rules import deployable, structure_spec
from bt_rules import paused
if paused("Best Trades"):
    print("build_bt_plan: Best Trades is PAUSED on the desk (bt_rules.PAUSED_FEEDS) - no plan written, NOTHING DONE"); raise SystemExit(2)
D = Path(__file__).parent / "web" / "data"
NAV, OPT_CAP, STK_CAP = 1_250_000, 0.0075, 0.075
bt = json.loads((D / "best_trades.json").read_text(encoding="utf-8"))
HELD = {p["ticker"] for p in json.loads((D / "option_positions.json").read_text(encoding="utf-8"))
        if not p.get("closed") and ((p.get("contracts") if p.get("contracts") is not None else p.get("shares")) or 0)}
legs, log = [], []
for r in deployable(bt["board"], HELD):
    tk, it, s = r["tk"], r["idea"], r["s"]
    if r["status"] != "deploy":
        log.append(f"{tk}: {r['status'].upper()} - {r['reason']}"); continue
    conv = f" (engine's best was {r['raw']['name']} g {r['raw']['g']:.1f}; defined-risk swap)" if r["conv"] else ""
    q4 = s["kelly"] / 4
    basis = f"Best Trades {bt.get('generated','')}: {it['anchor']} edge {it['edge']:+.0f}, POP {s['pop']}%, EV {s['ev_pct']:+.1f}% of risk, g {s['g']:.2f}{conv}"
    if s["kind"] == "stock":
        usd = min(q4 * NAV, STK_CAP * NAV); st = "long_equity" if s["legs"][0][2] == "buy" else "short_index"
        legs.append({"id": f"bt_{tk.lower()}_stk", "ticker": tk, "structure": st, "target_usd": round(usd), "dir": it["dir"], "feed": "Best Trades",
                     "sym": f"{tk} {'long' if st == 'long_equity' else 'short'} stock - Best Trades", "note": basis})
    else:
        st, pk, sk, lk = structure_spec(s, r["exp"]); exp = r["exp"]
        risk = min(q4 * NAV, OPT_CAP * NAV)
        legs.append({"id": f"bt_{tk.lower()}_{st}", "ticker": tk, "structure": st, "premium_kind": pk, "short_strike": sk, "long_strike": lk,
                     "expiry": exp, "mult": 100, "side": "Short" if pk == "credit" else "Long", **({"strike": lk} if sk is None else {}),
                     "target_risk": round(risk), "ladder_exempt": False, "feed": "Best Trades",
                     "sym": f"{tk} {exp} " + (f"{lk:g}/{sk:g}" if sk is not None else f"{lk:g}") + f" {s['name'].split(' (')[0].lower()} - Best Trades", "note": basis})
    log.append(f"{tk}: DEPLOY {legs[-1]['structure']} " + (f"risk ${legs[-1].get('target_risk'):,}" if 'target_risk' in legs[-1] else f"notional ${legs[-1]['target_usd']:,}") + conv)
plan = {"tranches": 5, "times": ["10:08", "10:58", "11:58", "12:58", "15:58"], "built": bt.get("generated"), "legs": legs}
(D / "bt_deploy_plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
print("\n".join(log)); print(f"{len(legs)} legs -> web/data/bt_deploy_plan.json")
