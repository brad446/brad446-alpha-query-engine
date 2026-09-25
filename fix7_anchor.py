# The 7 new longs were dated 2026-08-12 but today is 2026-08-11 — set open_dt = today so the
# "opened today, anchor at entry" guard in remark applies, and reset their marks to the fill so the
# pre-entry day range (which false-fired ANET's cut-loss at 191.91) is wiped.
import json
TODAY = "2026-08-11"
POS, MK = "web/data/option_positions.json", "web/data/option_marks.json"
IDS = {"anet_long", "vrtx_long", "wmt_long", "cop_long", "cme_long", "nee_long", "pg_long"}
P = json.load(open(POS, encoding="utf-8"))
m = json.load(open(MK, encoding="utf-8"))
for p in P:
    if p["id"] in IDS:
        p["open_dt"] = TODAY
        e = round(float(p["entry_prem"]), 2)
        mk = m.get(p["id"])
        if mk:
            mk["mark"] = e
            for k in ("sess_hi", "sess_lo", "sess_open", "run_hi", "run_lo"):
                mk[k] = e
            mk["sess_date"] = TODAY
        print(f"{p['id']:11} anchored @ {e}")
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(m, open(MK, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("open_dt -> today, marks reset to entry.")
