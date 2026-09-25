# Convert the directional option spreads onto the UNDERLYING-driven 20-30-30-20 ladder.
# The ladder now fires off the STOCK print (reliable) and executes the tranche on the option.
# Rungs are spread-scaled (quarter the distance from entry-underlying to the short strike).
import json
POS = "web/data/option_positions.json"
# id -> underlying price when the spread was struck (from each position's note)
UENTRY = {"ibm_callspread": 226.31, "tsla_callspread": 311.15, "smh_bullput": 545.46,
          "spgi_bullput": 410.03, "lin_bullput": 491.05, "lly_bullput": 1121.60}
P = json.load(open(POS, encoding="utf-8"))
for p in P:
    if p["id"] in UENTRY:
        p["underlying_entry"] = UENTRY[p["id"]]
        p["equity_ladder"] = True
        p.pop("ladder_exempt", None)                 # release from the freeze — it now ladders off the stock
        print(f"{p['id']:16} u_entry={UENTRY[p['id']]:>9}  short_strike={p.get('short_strike')}  {p.get('premium_kind')}  -> underlying ladder ON")
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("\nConverted", len(UENTRY), "spreads. MA straddle / META / UNP stay exempt (naked / paired-core).")
