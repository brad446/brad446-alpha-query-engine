"""One-shot fill: PWR Oct-16 610/580 bull put spread (SHORT the put spread, credit),
sized to a full 5% NAV allocation (max risk = 5% of $1.25M = $62,500) at the LIVE credit.
Run by pwr_fill.ps1 at 13:28 ET, which then re-marks, rebuilds and deploys.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, math
from datetime import datetime
from pathlib import Path
from remark_options import price

D = Path(__file__).resolve().parent / "web" / "data"
POS, MK, OL = D / "option_positions.json", D / "option_marks.json", D / "order_log.json"
NAV = 1_250_000
ALLOC = 0.05                       # full 5% allocation, measured as capital-at-risk (max loss)
SHORT_K, LONG_K, EXPIRY, MULT = 610, 580, "2026-10-16", 100
PID = "pwr_bps"


def load(p, d):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d


def main():
    positions, marks, olog = load(POS, []), load(MK, {}), load(OL, [])
    if any(p.get("id") == PID for p in positions):
        print(f"{PID} already exists — skip"); return

    spec = dict(id=PID, ticker="PWR", structure="bull_put_spread",
                short_strike=SHORT_K, long_strike=LONG_K, expiry=EXPIRY, mult=MULT)
    pr = price(spec)
    if pr is None or pr.get("mark") is None:
        print("could not price PWR spread — aborting (no fill)"); return
    credit = float(pr["mark"])
    width = SHORT_K - LONG_K
    maxloss = (width - credit) * MULT                     # per spread
    contracts = max(1, int((NAV * ALLOC) // maxloss))
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    today = now[:10]

    p = {
        "id": PID, "ticker": "PWR", "structure": "bull_put_spread", "premium_kind": "credit",
        "sym": f"PWR Oct16 {SHORT_K}/{LONG_K} put spread", "short_strike": SHORT_K, "long_strike": LONG_K,
        "expiry": EXPIRY, "mult": MULT, "side": "Short", "contracts": contracts, "entry_prem": round(credit, 2),
        "status": "filled", "realized": 0, "open_dt": today, "ladder_exempt": True, "cl_fired": [], "tp_fired": [],
        "note": (f"AQI Sep-3: SHORT PWR Oct-16 {SHORT_K}/{LONG_K} put spread (bull put, credit) @ {credit:.2f}. "
                 f"Full 5% allocation: {contracts} spreads, max risk ~${contracts*maxloss:,.0f} (~{contracts*maxloss/NAV*100:.1f}% NAV), "
                 f"credit ~${contracts*credit*MULT:,.0f}. Short strike ~2% OTM (aggressive/near-ATM). Ladder-exempt; hold toward expiry."),
    }
    positions.append(p)
    marks[PID] = {"entry": round(credit, 2), "entry_dt": today, "mark": credit, "asof": now,
                  "spot": pr.get("spot"), "structure": "bull_put_spread", "premium_kind": "credit",
                  "detail": pr.get("detail", ""), "contracts": contracts, "mult": MULT}
    olog.append({"ts": now, "date": today, "id": PID, "sym": p["sym"], "action": "sell", "side": "Short",
                 "qty": contracts, "unit": "spread", "px": credit, "kind": "put_spread",
                 "detail": f"1:28 fill - SHORT {contracts} @ {credit:.2f} cr (full 5% alloc)",
                 "usd": round(contracts * credit * MULT), "realized": None, "status": "filled"})

    POS.write_text(json.dumps(positions, ensure_ascii=False, indent=1), encoding="utf-8")
    MK.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding="utf-8")
    OL.write_text(json.dumps(olog, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"PWR filled: {contracts} x {SHORT_K}/{LONG_K} @ {credit:.2f} cr = "
          f"${contracts*credit*MULT:,.0f} credit / ${contracts*maxloss:,.0f} risk")


if __name__ == "__main__":
    main()
