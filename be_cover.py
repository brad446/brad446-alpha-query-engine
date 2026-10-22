"""Cover 60% of the BE bull put spread at the live mark (scheduled 10:25 ET).
Buys back round(0.60 * current contracts), books realized (credit kept), logs a trim.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json
from datetime import datetime
from pathlib import Path
from remark_options import price

D = Path(__file__).resolve().parent / "web" / "data"
POS, MK, OL = D / "option_positions.json", D / "option_marks.json", D / "order_log.json"
PID, FRAC = "be_putspread", 0.60


def load(p, d):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d


def main():
    positions, marks, olog = load(POS, []), load(MK, {}), load(OL, [])
    p = next((x for x in positions if x.get("id") == PID), None)
    if p is None or p.get("closed"):
        print(f"{PID}: not found/closed"); return
    cur = int(p.get("contracts", 0))
    qty = round(FRAC * cur)
    if qty <= 0:
        print(f"{PID}: nothing to cover"); return

    pr = price(p)
    if pr is None or pr.get("mark") is None:
        print(f"{PID}: could not price — aborting"); return
    close_px = float(pr["mark"])                       # cost to buy the spread back
    entry = float(p.get("entry_prem", 0))
    mult = int(p.get("mult", 100))
    rl = round((entry - close_px) * mult * qty)         # credit spread: keep (entry - buyback)
    newc = cur - qty
    now = datetime.now().strftime("%Y-%m-%d %H:%M"); today = now[:10]

    if not p.get("orig_qty"):
        p["orig_qty"] = cur                             # capture the established size for the Desk "% left"
    p["contracts"] = newc
    p["realized"] = round(float(p.get("realized", 0))) + rl
    if PID in marks:
        marks[PID]["mark"] = close_px; marks[PID]["contracts"] = newc; marks[PID]["asof"] = now
    p["note"] = p.get("note", "") + f" | 2026-09-04 10:25: COVERED 60% ({qty} of {cur}) @ {close_px:.2f} = {rl:+}; {newc} left."
    olog.append({"ts": now, "date": today, "id": PID, "sym": p.get("sym", "BE put spread"), "action": "trim",
                 "side": "Short", "qty": qty, "unit": "spread", "px": close_px, "kind": "spread",
                 "detail": f"cover 60% - buy back {qty} @ {close_px:.2f} (from {entry:.2f} cr) -> {newc} left",
                 "usd": round(close_px * mult * qty), "realized": rl, "status": "filled"})

    POS.write_text(json.dumps(positions, ensure_ascii=False, indent=1), encoding="utf-8")
    MK.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding="utf-8")
    OL.write_text(json.dumps(olog, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"BE covered 60%: bought back {qty} @ {close_px:.2f} = {rl:+} | {newc} spreads left")


if __name__ == "__main__":
    main()
