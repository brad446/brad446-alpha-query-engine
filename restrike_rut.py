# Re-strike the RUT option trade THIS MORNING (2026-08-19) at the live credit,
# remove the 3,068-anchor "halve" tripwire, and set a SINGLE stop: full exit on an
# IWM CLOSE < 295.4 (RUT ~2,982). Managed by tripwires.py (spot_trip), ladder-exempt.
import json
from datetime import datetime
TS = datetime.now().strftime("%Y-%m-%d %H:%M"); DT = "2026-08-19"
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))

CR = 4.44          # this morning's credit: S 300p 10.03 / L 285p 5.60 (mid)
IWM = 302.8
p = [x for x in pos if x.get("id") == "iwm_rut_floor"][0]
p["entry_prem"] = CR
p["open_dt"] = DT
p["contracts"] = 23
p["orig_qty"] = 23
p["status"] = "filled"
p["ladder_exempt"] = True
p["spot_trip"] = {"lo": 295.4, "hi": 99999}     # downside-only: exit on IWM < 295.4
p.pop("pending", None)
p["sym"] = "IWM Nov20 300/285 bull put spread \u00b7 RUT floor (re-struck 8/19)"
p["note"] = (f"IWM Nov20 300/285 bull put spread (RUT floor). RE-STRUCK this morning ({DT}): 23ct @ {CR} credit "
             f"(S 300p 10.03 / L 285p 5.60), breakeven 295.56, max risk {round(15-CR,2)}/ct. "
             f"SINGLE STOP: full exit on an IWM CLOSE < 295.4 (RUT ~2,982, cohort floor). "
             f"The 3,068-anchor 'halve' tripwire is REMOVED per desk. Ladder-exempt; guarded by tripwires.py spot_trip.")

mk["iwm_rut_floor"] = {"entry": CR, "entry_dt": DT, "mark": CR, "asof": TS, "spot": IWM,
                       "structure": "bull_put_spread", "premium_kind": "credit", "detail": "S 300p 10.03 / L 285p 5.60 · width 15",
                       "contracts": 23, "mult": 100, "sess_hi": CR, "sess_lo": CR, "sess_open": CR,
                       "sess_date": DT, "run_hi": CR, "run_lo": CR}

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
print(f"RUT re-struck {DT}: 23ct @ {CR} credit, breakeven 295.56. Single stop: IWM close < 295.4. Halve tripwire removed.")
