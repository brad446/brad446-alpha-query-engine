# AQI Trading — strike the Aug-3 working orders (IBM/LLY/SMH) to the Aug-4 OPEN mid and flip to filled.
# Run AFTER remark_options.py (so option_marks holds the fresh open mid), BEFORE live_protocol.py.
import json
from datetime import datetime
from order_log import append_order
D = r"C:/Users/bsul/Documents/weighted_ad/"
NEW = ["ibm_callspread", "lly_bullput", "smh_bullput"]
mk = json.load(open(D + "web/data/option_marks.json", encoding="utf-8"))
pos = json.load(open(D + "web/data/option_positions.json", encoding="utf-8"))
for p in pos:
    if p["id"] in NEW:
        m = mk.get(p["id"], {})
        if m.get("mark") is not None:
            p["entry_prem"] = m["mark"]; p["status"] = "filled"   # strike at the open, flip working -> live
            m["entry"] = m["mark"]; m["entry_dt"] = "2026-08-04"
            ct = int(p.get("contracts", 0)); pk = p.get("premium_kind", "debit")
            append_order(ts=datetime.now().strftime("%Y-%m-%d %H:%M"), id=p["id"], sym=p["sym"],
                         action="open", side=p.get("side", "Long"), qty=ct, unit="ct", px=m["mark"],
                         kind="options",
                         detail=f"struck at the open · {ct}× @ {m['mark']:.2f} {'credit' if pk=='credit' else 'debit'} → filled",
                         usd=round(m["mark"] * 100 * ct), status="filled")
            print(f"open-struck {p['id']} entry -> {m['mark']}")
json.dump(pos, open(D + "web/data/option_positions.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(D + "web/data/option_marks.json", "w", encoding="utf-8"), indent=1)
