# Reverse the GS bull-put spread's FALSE close: R1/R2/breakeven fired on a bad print (u_run_hi 1059.07
# vs real high 1043.74). Reopen it live (6ct, no rungs fired), delete the 3 bogus AUTO orders, unbook
# the fictitious +654, reset the underlying water marks to a clean entry anchor, and sync the entry
# basis to the true fill VWAP.
import json
POS, MK, LOG, PLI = "web/data/option_positions.json", "web/data/option_marks.json", "web/data/order_log.json", "production_list.json"
P = json.load(open(POS, encoding="utf-8")); m = json.load(open(MK, encoding="utf-8")); pl = json.load(open(PLI, encoding="utf-8"))
gs = [p for p in P if p["id"] == "gs_bullput"][0]
ue = float(gs["underlying_entry"]); vwap = float(gs["entry_prem"])      # 1039.78 / 12.85
gs["contracts"] = int(gs["target_contracts"]); gs["orig_qty"] = int(gs["target_contracts"])
gs["tp_fired"] = []; gs["cl_fired"] = []; gs.pop("closed", None); gs["realized"] = 0; gs["status"] = "filled"
gs["note"] = gs.get("note", "").split(" | AUTO-LADDER")[0].split(" | TRIPWIRE")[0] + \
    " | REOPENED 2026-08-14: R1/R2/breakeven were false fires off a bad 1059.07 print (real high 1043.74); restored to live 6ct."
# reset the underlying water marks to a clean entry anchor (remark re-accumulates from clean 1-min data)
gm = m.get("gs_bullput", {})
for k in ("u_run_hi", "u_run_lo", "u_sess_hi", "u_sess_lo", "u_sess_open", "u_spot"):
    gm[k] = ue
gm["entry"] = vwap; gm["mark"] = vwap; gm["contracts"] = int(gs["target_contracts"])
m["gs_bullput"] = gm
# also sync CAT's stale entry basis (20.69 ref -> 25.96 VWAP) so it books correctly when it fires
cat = [p for p in P if p["id"] == "cat_callspread"][0]
if "cat_callspread" in m:
    m["cat_callspread"]["entry"] = float(cat["entry_prem"])
# strip the 3 bogus GS AUTO order rows
o = [r for r in json.load(open(LOG, encoding="utf-8")) if not (r.get("id") == "gs_bullput" and "AUTO" in (r.get("detail") or ""))]
# reopen in production_list
pl["positions"]["gs_bullput"] = {"size": f"{round(int(gs['target_contracts'])*vwap*100/500000*100,1)}%",
                                 "since": pl["positions"].get("gs_bullput", {}).get("since", ""), "note": gs["note"][:150]}
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(m, open(MK, "w", encoding="utf-8"), indent=1)
json.dump(o, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(pl, open(PLI, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"GS reopened: 6ct @ VWAP {vwap}, tp/cl cleared, +654 unbooked, water marks reset to {ue}. CAT entry synced to {cat['entry_prem']}.")
