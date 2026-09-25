# Re-book CAT and GS as a single clean 100% fill at the 12:00 EST print, priced by Black-Scholes at
# the 12:00 underlying (Yahoo has no historical option mid). Wipes the tranche/stale-mark history.
import json
POS, MK, LOG, PLI = "web/data/option_positions.json", "web/data/option_marks.json", "web/data/order_log.json", "production_list.json"
TS = "2026-08-14 12:00"; DT = "2026-08-14"; NAV = 500000
BOOK = {
  "cat_callspread": dict(ct=10, entry=20.67, uentry=855.18, ivl=40.0, ivs=42.7, pk="debit",
      note="CAT Sep4 855/920 call spread - REBOOKED as one clean 100% fill @ 12:00 EST: 10ct @ 20.67 debit (BS at 12:00 underlying 855.18), risk $20,670, max value $65,000, breakeven 875.67. Underlying-driven 20-30-30-20 ladder."),
  "gs_bullput":    dict(ct=6,  entry=14.68, uentry=1034.09, ivl=31.8, ivs=33.3, pk="credit",
      note="GS Sep4 1010/960 bull put spread - REBOOKED as one clean 100% fill @ 12:00 EST: 6ct @ 14.68 credit (BS at 12:00 underlying 1034.09; GS dipped so richer credit), max risk $21,192, wins if GS>1010, breakeven 995.32. Underlying-driven ladder."),
}
P = json.load(open(POS, encoding="utf-8")); m = json.load(open(MK, encoding="utf-8")); pl = json.load(open(PLI, encoding="utf-8"))
for p in P:
    b = BOOK.get(p["id"])
    if not b: continue
    p["contracts"] = b["ct"]; p["orig_qty"] = b["ct"]; p["entry_prem"] = b["entry"]; p["underlying_entry"] = b["uentry"]
    p["open_dt"] = DT; p["status"] = "filled"; p["tp_fired"] = []; p["cl_fired"] = []; p["realized"] = 0
    for k in ("pending", "fill_cost", "tranche_pct_done", "tranche_plan", "tranche_times", "ref_prem"):
        p.pop(k, None)
    p["note"] = b["note"]
    # marks: clean anchor at the 12:00 entry
    mk = m.get(p["id"], {})
    mk.update({"entry": b["entry"], "mark": b["entry"], "spot": b["uentry"], "u_spot": b["uentry"],
               "u_entry": b["uentry"], "u_sess_hi": b["uentry"], "u_sess_lo": b["uentry"], "u_sess_open": b["uentry"],
               "u_run_hi": b["uentry"], "u_run_lo": b["uentry"], "u_sess_date": DT,
               "iv_long": b["ivl"], "iv_short": b["ivs"], "expiry": p.get("expiry"), "contracts": b["ct"],
               "premium_kind": b["pk"], "structure": p["structure"], "mult": 100})
    m[p["id"]] = mk
    risk = (b["entry"] if b["pk"] == "debit" else (abs(p["short_strike"] - p["long_strike"]) - b["entry"])) * 100 * b["ct"]
    pl["positions"][p["id"]] = {"size": f"{round(risk/NAV*100,1)}%", "since": pl["positions"].get(p["id"], {}).get("since", ""), "note": b["note"][:150]}
# rewrite blotter: drop all CAT/GS rows, add one clean 12:00 fill each
o = [r for r in json.load(open(LOG, encoding="utf-8")) if r.get("id") not in BOOK]
for pid, b in BOOK.items():
    p = [x for x in P if x["id"] == pid][0]
    o.append({"ts": TS, "id": pid, "sym": p["sym"], "action": "open", "side": p.get("side", "Long"),
              "qty": b["ct"], "unit": "ct", "px": b["entry"], "kind": "options",
              "detail": f"FILLED 12:00 EST 100% - {p['structure']} {b['ct']}ct @ {b['entry']} {b['pk']} (BS at 12:00 underlying {b['uentry']})",
              "usd": round(b["entry"] * 100 * b["ct"]), "realized": None, "status": "filled"})
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(m, open(MK, "w", encoding="utf-8"), indent=1)
json.dump(o, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(pl, open(PLI, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("Re-booked CAT (10ct @ 20.67 / 855.18) and GS (6ct @ 14.68 / 1034.09) as single 12:00 fills; blotter + marks reset.")
