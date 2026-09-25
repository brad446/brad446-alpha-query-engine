# Undo the 3 current-mark spread fills booked at 14:00, then seed each converted spread's water marks
# with its TRUE post-entry high/low (from daily bars, excluding the entry day's pre-fill range) so the
# BS-priced ladder fires every rung the stock actually touched.
import json
POS, MK, LOG, PLI = "web/data/option_positions.json", "web/data/option_marks.json", "web/data/order_log.json", "production_list.json"
# post-entry underlying high/low since the spread was struck (entry day excluded)
SEED = {"ibm_callspread": (241.80, 221.71), "tsla_callspread": (336.20, 310.43), "smh_bullput": (590.57, 559.56),
        "spgi_bullput": (413.20, 403.45), "lin_bullput": (499.18, 480.30), "lly_bullput": (1238.00, 1109.16)}
# restore the 3 positions that fired at 14:00 to their post-conversion (pre-fire) state
RESTORE = {"lly_bullput": dict(contracts=2, tp_fired=[0, 1], cl_fired=[], realized=2366),
           "smh_bullput": dict(contracts=5, tp_fired=[0], cl_fired=[], realized=309),
           "spgi_bullput": dict(contracts=16, tp_fired=[], cl_fired=[], realized=None)}

P = json.load(open(POS, encoding="utf-8")); m = json.load(open(MK, encoding="utf-8"))
o = [r for r in json.load(open(LOG, encoding="utf-8")) if "executed spread @" not in (r.get("detail") or "")]
pl = json.load(open(PLI, encoding="utf-8"))
json.dump(o, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

for p in P:
    pid = p["id"]
    if pid in RESTORE:
        r = RESTORE[pid]
        p["contracts"] = r["contracts"]; p["tp_fired"] = r["tp_fired"]; p["cl_fired"] = r["cl_fired"]
        if r["realized"] is None: p.pop("realized", None)
        else: p["realized"] = r["realized"]
        p.pop("closed", None)
        p["note"] = p.get("note", "").split(" | AUTO-LADDER")[0]        # strip the exit suffix
        if pid in pl.get("positions", {}): pl["positions"][pid].pop("size", None); pl["positions"][pid]["size"] = "reopen"
    if pid in SEED and pid in m:
        hi, lo = SEED[pid]
        m[pid]["u_run_hi"] = hi; m[pid]["u_run_lo"] = lo
        print(f"{pid:16} restored + seeded  u_run_hi={hi}  u_run_lo={lo}")

json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(m, open(MK, "w", encoding="utf-8"), indent=1)
json.dump(pl, open(PLI, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("\nReversed the 14:00 current-mark fills; seeded true post-entry water marks for the BS re-run.")
