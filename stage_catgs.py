# Stage the CAT and GS Sep-4 spreads as pending 2-tranche entries (50pct @ 9:58, 50pct @ 10:58 tomorrow).
# tranche_spread.py fills them to the cumulative pct at the live spread mid; at 100pct they finalize and
# go live on the underlying-driven 20-30-30-20 ladder (equity_ladder, BS-priced exits).
import json
POS = "web/data/option_positions.json"
TIMES = ["09:58", "10:58"]; DT = "2026-08-14"
NEW = [
 {"id": "cat_callspread", "sym": "CAT Sep4 855/920 call spread - industrials momentum", "side": "Long",
  "ticker": "CAT", "expiry": "2026-09-04", "structure": "call_spread", "long_strike": 855.0, "short_strike": 920.0,
  "mult": 100, "premium_kind": "debit", "target_contracts": 10, "contracts": 0, "fill_cost": 0.0, "entry_prem": 20.69,
  "ref_prem": 20.69, "open_dt": DT, "status": "staged", "pending": True, "tp_fired": [], "cl_fired": [],
  "equity_ladder": True, "iv_hint": 44.0, "tranche_pct_done": 0, "tranche_plan": 2, "tranche_times": TIMES,
  "note": "CAT board fresh-cross momentum (STORM 2.35, +5.3pct recency 21d, n180) - STAGED 2-tranche entry 50pct @ 9:58 + 50pct @ 10:58 (2026-08-14). 10x Sep4 855/920 bull call spread ~20.69 debit = ~$20,690 risk (4.1pct NAV), max value $65,000, max profit ~$44,310 at CAT>=920 (+7.6pct), breakeven 875.69 (+2.5pct). Underlying-driven 20-30-30-20 ladder (fires off CAT stock, BS-priced)."},
 {"id": "gs_bullput", "sym": "GS Sep4 1010/960 bull put spread - financials", "side": "Short",
  "ticker": "GS", "expiry": "2026-09-04", "structure": "bull_put_spread", "short_strike": 1010.0, "long_strike": 960.0,
  "mult": 100, "premium_kind": "credit", "target_contracts": 6, "contracts": 0, "fill_cost": 0.0, "entry_prem": 12.25,
  "ref_prem": 12.25, "open_dt": DT, "status": "staged", "pending": True, "tp_fired": [], "cl_fired": [],
  "equity_ladder": True, "iv_hint": 33.0, "tranche_pct_done": 0, "tranche_plan": 2, "tranche_times": TIMES,
  "note": "GS board 65d-touch slow-burn (STORM 2.07, +8.5pct recency 21d but soft 2-8d) - STAGED 2-tranche entry 50pct @ 9:58 + 50pct @ 10:58 (2026-08-14). 6x Sep4 1010/960 bull put spread ~12.25 credit = ~$7,350 collected, max risk ~$22,650 (4.5pct NAV), wins if GS>1010 (-3.1pct) at expiry, breakeven 997.75 (-4.3pct). Put SPREAD not naked put (defined risk). Underlying-driven ladder off GS stock."},
]
P = json.load(open(POS, encoding="utf-8"))
have = {p["id"] for p in P}
add = [n for n in NEW if n["id"] not in have]
P += add
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"Staged {len(add)} spreads: " + ", ".join(n["id"] for n in add))
