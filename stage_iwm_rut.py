# Stage the RUT-study trade (AQI-ES-2026-RUT-01) into the book as a PENDING /
# queued 3-day phased entry — no fabricated fills (contracts=0, pending=true),
# shows in the terminal's working-orders section. Flip live + log fills per
# tranche as executed. Struck off IBKR live mids 2026-08-17 (spot IWM 304.18).
import json
D = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"

pos = json.load(open(D, encoding="utf-8"))
have = {p.get("id") for p in pos}

trade = {
 "id": "iwm_rut_floor",
 "sym": "IWM Nov20 300/285 bull put spread \u00b7 RUT floor (best mid-Aug in 31y)",
 "side": "Short",
 "ticker": "IWM",
 "expiry": "2026-11-20",
 "structure": "bull_put_spread",
 "short_strike": 300.0,
 "long_strike": 285.0,
 "mult": 100,
 "premium_kind": "credit",
 "target_contracts": 23,
 "contracts": 0,
 "entry_prem": 4.20,
 "open_dt": "2026-08-17",
 "status": "pending",
 "underlying_entry": 304.18,
 "iv_hint": 20.0,
 "equity_ladder": False,
 "tp_fired": [],
 "cl_fired": [],
 "orig_qty": 23,
 "realized": 0,
 "pending": True,
 "note": (
  "STAGED 2026-08-17 for a 3-DAY PHASED ENTRY (AQI-ES-2026-RUT-01 'The Tape That Wouldn't Give It Back'). "
  "IWM Nov20 300/285 bull put spread, target 23ct (~5% NAV / ~$25k max risk). Sell the FLOOR under the mid-Aug anchor: "
  "RUT +23.6% YTD = best mid-Aug in 31y; the hot-tape cohort (n=5) NEVER gave the level back (99th-pctile drawdown result, "
  "mean worst dip -1.3% vs -10.0%). Credit ~4.20/ct (S 300p 9.53 / L 285p 5.33 mid, IV~20%), max risk 10.80/ct, "
  "breakeven IWM 295.80 = RUT ~2,988, right on the -2.8% cohort floor. "
  "ENTRY: Day1 40% (9ct) now; Day2 +30% (7ct) and Day3 +30% (7ct) ONLY while RUT >= 3,068 (IWM >= ~303.8) - pause adds on an anchor break. "
  "EXITS (study tripwires): TP buy-to-close at ~50% of credit (spread ~2.10) or ride toward Nov while IWM > 300; "
  "STOP-1 halve on a RUT close < 3,068 (IWM < ~303.8); STOP-2 full exit on a RUT close < 2,982 (IWM < ~295.4) - out before the 285 floor. "
  "Struck off IBKR live mids, spot 304.18. Flip live and log fills per tranche as executed."
 ),
}

if trade["id"] in have:
    print("already staged:", trade["id"])
else:
    pos.append(trade)
    json.dump(pos, open(D, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("Staged pending position:", trade["id"], "| target", trade["target_contracts"], "ct")
