# Re-stage the 15 Kelly ideas: undo tonight's single fill and set each to a 10-tranche TWAP entry
# (10% per clip at 9:58/10:58/11:58/12:58/1:58/2:58/3:13/3:28/3:43/3:58 ET tomorrow). Positions become
# pending (0 filled) with target_qty; tranche_open.py fills them at market at each scheduled time.
import json
POS, LOG = "web/data/option_positions.json", "web/data/order_log.json"
IDS = {"nvda_long","panw_long","vgt_long","orcl_long","tjx_long","aapl_long","klac_long","regn_long",
       "lin_long","xlk_long","lrcx_long","amzn_long","c_long","kkr_long","xle_long_pair","tan_short_pair"}
TIMES = ["09:58","10:58","11:58","12:58","13:58","14:58","15:13","15:28","15:43","15:58"]
P = json.load(open(POS, encoding="utf-8"))
o = [r for r in json.load(open(LOG, encoding="utf-8")) if not (r.get("id") in IDS and "Kelly-sized board idea" in (r.get("detail") or ""))]
json.dump(o, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
n = 0
for p in P:
    if p["id"] in IDS:
        tgt = int(p.get("orig_qty") or p.get("shares") or 0)
        p["target_qty"] = tgt; p["orig_qty"] = tgt      # ladder tranches still % of the full target
        p["shares"] = 0; p["fill_cost"] = 0.0
        p["status"] = "staged"; p["pending"] = True
        p["tranches_done"] = 0; p["tranche_plan"] = 10; p["tranche_times"] = TIMES
        p["ref_px"] = p.get("entry_prem")
        p["note"] = (p.get("note", "").split(" — FILLED")[0].split(" — LONG leg")[0].split(" — SHORT leg")[0]
                     + f" — STAGED {p['ref_px']} ref: 10-tranche TWAP entry tomorrow, 10% ({tgt}sh target) at "
                       f"9:58/10:58/11:58/12:58/1:58/2:58/3:13/3:28/3:43/3:58 ET, filled at market each clip.")
        n += 1
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"Re-staged {n} Kelly positions as pending 10-tranche entries; removed tonight's fills from the blotter.")
