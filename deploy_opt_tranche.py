"""Option-structure TWAP tranche runner (bull put spreads: DELL/MELI/KEYS).

Fills the cumulative target contract count at tranche N off the LIVE spread mid
(reuses remark_options.price), blends the entry credit, logs the fill, and marks.
The .ps1 wrapper then runs remark_options -> live_protocol -> aqi_trading -> deploy.

  python deploy_opt_tranche.py --tranche N
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import argparse, json, math
from datetime import datetime
from pathlib import Path
from remark_options import price   # live per-leg option pricer (yfinance chain)

WEB = Path(__file__).resolve().parent / "web"
D = WEB / "data"
POS = D / "option_positions.json"
MK = D / "option_marks.json"
OL = D / "order_log.json"
PLAN = D / "opt_deploy_plan.json"


def rhu(x):
    return int(math.floor(x + 0.5))


def load(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tranche", type=int, required=True)
    ap.add_argument("--plan", default="opt_deploy_plan.json", help="plan filename under web/data")
    args = ap.parse_args()
    N = args.tranche

    plan = load(D / args.plan, {})
    TR = plan.get("tranches", 4)
    positions = load(POS, [])
    marks = load(MK, {})
    olog = load(OL, [])
    by_id = {p["id"]: p for p in positions}
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    today = now[:10]

    for leg in plan.get("legs", []):
        pid = leg["id"]
        p = by_id.get(pid)
        cur = int(p.get("contracts", 0)) if p else 0

        spec = p if p is not None else {                # price even before the position exists
            "id": pid, "ticker": leg["ticker"], "structure": leg["structure"],
            "short_strike": leg["short_strike"], "long_strike": leg["long_strike"],
            "expiry": leg["expiry"], "mult": leg.get("mult", 100),
        }
        pr = price(spec)                                # live spread mid = credit/debit to open now
        if pr is None or pr.get("mark") is None:
            print(f"  {pid}: could not price (chain missing) — skipping this tranche, will catch up")
            continue
        px = float(pr["mark"])                          # credit (credit spread) or debit (debit spread) to open now

        # target contracts: a fixed count, or sized to a dollar max-loss (target_risk)
        if p is not None and p.get("dyn_target"):
            target = int(p["dyn_target"])
        elif leg.get("target_risk"):
            mult0 = leg.get("mult", 100)
            if leg["structure"] == "bull_put_spread":
                ml = (abs(leg["short_strike"] - leg["long_strike"]) - px) * mult0    # width - credit
            else:                                                                    # call_spread / debit
                ml = px * mult0                                                      # net debit
            target = max(1, int(leg["target_risk"] // max(ml, 1.0)))
        else:
            target = int(leg["target"])

        want = rhu(target * N / TR)
        add = want - cur
        if add <= 0:
            print(f"  {pid}: tranche {N}/{TR} -> want {want}, have {cur} (no add)")
            continue

        if p is None:                                   # create the position only on the first real fill
            p = {
                "id": pid, "ticker": leg["ticker"], "structure": leg["structure"],
                "premium_kind": leg.get("premium_kind", "credit"), "sym": leg["sym"],
                "short_strike": leg["short_strike"], "long_strike": leg["long_strike"],
                "expiry": leg["expiry"], "mult": leg.get("mult", 100),
                "side": leg.get("side", "Short"), "contracts": 0, "entry_prem": 0.0,
                "status": "filled", "realized": 0, "open_dt": today,
                "ladder_exempt": leg.get("ladder_exempt", True),
                "cl_fired": [], "tp_fired": [], "note": leg.get("note", ""),
            }
            if leg.get("target_risk"):
                p["dyn_target"] = target
            positions.append(p); by_id[pid] = p
        elif leg.get("target_risk") and not p.get("dyn_target"):
            p["dyn_target"] = target
        pk = leg.get("premium_kind", p.get("premium_kind", "credit"))
        is_debit = pk == "debit"
        old = float(p.get("entry_prem", 0.0))
        blended = round((cur * old + add * px) / want, 2)
        p["contracts"] = want
        p["entry_prem"] = blended

        mult = leg.get("mult", 100)
        marks[pid] = {"entry": blended, "entry_dt": p.get("open_dt", today), "mark": px,
                      "asof": now, "spot": pr.get("spot"), "structure": leg["structure"],
                      "premium_kind": pk, "detail": pr.get("detail", ""),
                      "contracts": want, "mult": mult}
        _act, _side, _lbl = ("buy", "Long", "dr") if is_debit else ("sell", "Short", "cr")
        olog.append({"ts": now, "date": today, "id": pid, "sym": leg["sym"], "action": _act,
                     "side": _side, "qty": add, "unit": "spread", "px": px, "kind": "spread",
                     "detail": f"TWAP tranche {N}/{TR} - {'bought' if is_debit else 'sold'} {add} @ {px:.2f} {_lbl} -> {want}/{target}",
                     "usd": round(add * px * mult), "realized": None, "status": "filled"})
        print(f"  {pid}: tranche {N}/{TR} -> +{add} @ {px:.2f} {_lbl} = {want}/{target} spreads (blended entry {blended})")

    POS.write_text(json.dumps(positions, ensure_ascii=False, indent=1), encoding="utf-8")
    MK.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding="utf-8")
    OL.write_text(json.dumps(olog, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"deploy_opt_tranche {N}/{TR} done at {now}")


if __name__ == "__main__":
    main()
