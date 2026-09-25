# Move the RUT option trade (IWM Nov20 300/285 bull put spread) from pending into
# the live book: fill the full 23ct at the $4.20 design credit.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
pos = json.load(open(POS, encoding="utf-8"))

p = [x for x in pos if x.get("id") == "iwm_rut_floor"][0]
p["contracts"] = 23
p["orig_qty"] = 23
p["status"] = "filled"
p.pop("pending", None)
p["note"] = ((p.get("note") or "") + f" | FILLED into the book {TS}: 23ct @ 4.20 credit (3-day phased entry complete).").strip()

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
append_order(ts=TS, id="iwm_rut_floor", sym=p["sym"], action="open", side="Short", qty=23, unit="ct",
             px=4.20, kind="options", detail="opened 23ct @ 4.20 credit \u00b7 IWM Nov20 300/285 bull put spread (RUT floor)",
             usd=round(4.20 * 100 * 23), status="filled")
print("RUT trade filled into the book: 23ct @ 4.20 credit.")
