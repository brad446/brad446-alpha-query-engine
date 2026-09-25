# Align the RUT re-strike to the MARK basis (Yahoo $4.68) so the fresh-this-morning
# entry starts flat (the IBKR live 4.44 vs Yahoo-marked 4.68 gap was showing a phantom
# -$552). Breakeven 300-4.68 = 295.32 = the 295.4 stop. All else unchanged.
import json
CR = 4.68
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))
p = [x for x in pos if x.get("id") == "iwm_rut_floor"][0]
p["entry_prem"] = CR
p["note"] = (f"IWM Nov20 300/285 bull put spread (RUT floor). RE-STRUCK this morning (2026-08-19): 23ct @ {CR} credit "
             f"(marked basis), breakeven 295.32, max risk {round(15-CR,2)}/ct. "
             f"SINGLE STOP: full exit on an IWM CLOSE < 295.4 (RUT ~2,982, cohort floor). "
             f"The 3,068-anchor 'halve' tripwire is REMOVED per desk. Ladder-exempt; guarded by tripwires.py spot_trip.")
if "iwm_rut_floor" in mk:
    mk["iwm_rut_floor"]["entry"] = CR
json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
print(f"RUT entry aligned to {CR} (mark basis) -> flat this morning.")
