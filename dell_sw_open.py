"""dell_sw_open.py - one-off: DELL short stock + covered short put at the Oct 15 2026 open (Brad 2026-10-15 07:40).

    python dell_sw_open.py          books at the live IBKR mids (date-guarded to 2026-10-15, idempotent)

Brad: 'we are selling 200 shares short and selling the $470 strike put at todays open with a November 6 expiry'.
Unit = short 200 DELL + short 2 Nov 6 470 puts (one per 100 shares -> the puts are COVERED by the short stock; house rule: no NAKED short options).
KNOWING OVERRIDE of his own 2026-10-15 rule 'fails the test = no trade' (Query Machine DELL: 57% vs 34% down at 42d, n7, p 0.24) - flagged before booking.
Exits: stock leg stop on a close above 560 (exit_levels, back above the pre-drop level) and time exit at the put's Nov 6 expiry (horizon 16 sessions);
put leg hold_to_expiry (no ratchet / TP ladder) with the same 560 close stop (brief_exits). Booked at real prints (live mids), never back-dated.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).parent; sys.path.insert(0, str(ROOT))
from order_log import append_order
from deploy_kelly_tranche import ib_spot, ib_price

if datetime.now().strftime("%Y-%m-%d") != "2026-10-15":
    print("dell_sw_open: not 2026-10-15 - nothing done"); sys.exit(0)
D = ROOT / "web" / "data"
P = json.loads((D / "option_positions.json").read_text(encoding="utf-8"))
if any(p["id"] in ("d15_dell_short", "d15_dell_p470") for p in P):
    print("dell_sw_open: already booked"); sys.exit(0)
spx = ib_spot("DELL")
pr = ib_price({"ticker": "DELL", "structure": "long_put", "strike": 470.0, "expiry": "2026-11-06"})
if not spx or not pr or pr.get("mark") is None:
    print(f"dell_sw_open: no live two-sided quote (stock {spx}, put {pr}) - NOT booked; rerun when quotes are live"); sys.exit(1)
ppx = round(float(pr["mark"]), 2); spx = round(float(spx), 2)
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
note = (f"DELL short-write (Brad 2026-10-15): short 200 @ {spx} + short 2 Nov 6 470 puts @ {ppx} at the open (IBKR mids; {pr.get('detail', '')}). "
        "Query Machine: DELL -11.27% on Oct 14 (507.93); 42d lean down 57% vs 34% normal, n7, p 0.24 = FAILS the house test. KNOWING OVERRIDE of Brad's own "
        "same-day rule 'if it doesnt pass the test, then no trade' (flagged before booking). Size 200 sh ~ $97k = ~7.8% NAV (just above the 7.5% stock cap). "
        "Puts covered by the short stock (no naked short options). Payoff: assignment at 470 closes the short; max gain ~ (entry - 470 + put premium) x 200. "
        "Exits: close above 560 -> buy back both legs; time exit Nov 6 (put expiry). Earnings Nov 27 are outside the window.")
P.append(dict(id="d15_dell_short", ticker="DELL", sym="DELL short 200 - short-write with Nov6 470 puts", side="Short", structure="short_index",
              shares=200, orig_qty=200, mult=1, premium_kind="credit", entry_prem=spx, open_dt="2026-10-15", status="filled", realized=0,
              tp_fired=[], cl_fired=[], ladder_exempt=True, exit_levels={"stop": 560.0, "targets": [], "src": "Brad: close above 560 = pre-drop level"},
              horizon_d=16, horizon_src="manual", feed="Query Machine", note=note))
P.append(dict(id="d15_dell_p470", ticker="DELL", sym="DELL Nov6 470 put (short, covered by the DELL short)", side="Short", structure="short_put",
              strike=470.0, expiry="2026-11-06", contracts=2, orig_qty=2, mult=100, premium_kind="credit", entry_prem=ppx, open_dt="2026-10-15",
              status="filled", realized=0, tp_fired=[], cl_fired=[], ladder_exempt=True, hold_to_expiry=True, feed="Query Machine",
              brief_exits={"tp_mark": None, "stop_mark": None, "und_close_above": 560.0, "und_close_below": None, "time_stop": None,
                           "src": "DELL short-write: buy back with the stock on a close above 560"}, note=note))
(D / "option_positions.json").write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8")
append_order(ts=TS, id="d15_dell_short", sym="DELL short - short-write", action="sell", side="Short", qty=200, unit="sh", px=spx, kind="equity",
             detail=f"SHORT 200 DELL @ {spx} (IBKR mid at the open) - short-write with 2 Nov6 470 puts; override of the fails-test rule", usd=round(200 * spx), realized=None, status="filled")
append_order(ts=TS, id="d15_dell_p470", sym="DELL Nov6 470 put", action="sell", side="Short", qty=2, unit="ct", px=ppx, kind="options",
             detail=f"SOLD 2 DELL Nov6 470 puts @ {ppx} (IBKR mid) - covered by the 200-share short", usd=round(2 * 100 * ppx), realized=None, status="filled")
print(f"BOOKED DELL short 200 @ {spx} + 2 Nov6 470P @ {ppx} at {TS}")
