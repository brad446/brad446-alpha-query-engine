"""Full exit of LLY (long) at the live price. Scheduled with the 10:25 BE cover."""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json
from datetime import datetime
from pathlib import Path
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

D = Path(__file__).resolve().parent / "web" / "data"
POS, MK, OL = D / "option_positions.json", D / "option_marks.json", D / "order_log.json"
PID = "lly_dep"


def load(p, d):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d


def spot(t):
    df = yf.download(t, period="2d", interval="5m", progress=False, auto_adjust=False)["Close"].dropna()
    if len(df) == 0:
        return None
    v = df.iloc[-1]
    return round(float(v.item() if hasattr(v, "item") else v), 2)


def main():
    positions, marks, olog = load(POS, []), load(MK, {}), load(OL, [])
    p = next((x for x in positions if x.get("id") == PID), None)
    if p is None or p.get("closed"):
        print(f"{PID}: not found/closed"); return
    sh = int(p.get("shares", 0))
    if sh <= 0:
        print(f"{PID}: no shares"); return
    px = spot(p["ticker"])
    if px is None:
        print(f"{PID}: no price — aborting"); return
    entry = float(p.get("entry_prem", 0))
    rl = round((px - entry) * sh)                        # long_equity
    tot = round(float(p.get("realized", 0))) + rl
    now = datetime.now().strftime("%Y-%m-%d %H:%M"); today = now[:10]

    p["closed"] = True; p["shares"] = 0; p["realized"] = tot; p["status"] = "filled"
    p["note"] = p.get("note", "") + f" | 2026-09-04 10:25: FULL EXIT {sh} @ {px} = {rl:+}. Closed (total {tot:+})."
    if PID in marks:
        marks[PID]["mark"] = px
    olog.append({"ts": now, "date": today, "id": PID, "sym": p.get("sym", "LLY (long)"), "action": "cut",
                 "side": "Long", "qty": sh, "unit": "sh", "px": px, "kind": "equity",
                 "detail": f"full exit {sh} LLY @ {px}", "usd": round(px * sh), "realized": rl, "status": "filled"})

    POS.write_text(json.dumps(positions, ensure_ascii=False, indent=1), encoding="utf-8")
    MK.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding="utf-8")
    OL.write_text(json.dumps(olog, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"LLY full exit: sold {sh} @ {px} (from {entry}) = {rl:+} | total {tot:+}")


if __name__ == "__main__":
    main()
