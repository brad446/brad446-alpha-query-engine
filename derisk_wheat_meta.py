# (A) Sell -50% of the wheat future: trim 3 of 6 KEZ26 @ 757.25 (booked loss on the 3).
# (B) Cover the META Sep18 580 short call @ 10.5 and book the profit (short vol decay).
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
pos = json.load(open(POS, encoding="utf-8"))

# --- (A) wheat -50% ---
w = [p for p in pos if p["id"] == "kez26_wheat"][0]
w_entry, w_px, w_mult = 761.5, 757.25, 50
sell = 3                                    # 50% of 6
w_rl = round((w_px - w_entry) * w_mult * sell)     # long sold below entry = loss
w["shares"] = 6 - sell                       # 3 left
w["orig_qty"] = w.get("orig_qty", 6)
w["realized"] = round(float(w.get("realized", 0))) + w_rl
w["note"] = ((w.get("note") or "") + f" | SOLD 50% (3 of 6) @ {w_px} {TS} = {w_rl:+}; 3 left.").strip()

# --- (B) cover META short 580 call ---
c = [p for p in pos if p["id"] == "meta_shortcall"][0]
c_entry, c_px, c_mult = 34.17, 10.5, 100
qty = int(c.get("contracts") or c.get("shares") or 1)
c_rl = round((c_entry - c_px) * c_mult * qty)      # short bought back cheaper = profit
c["closed"] = True
c["contracts"] = 0
c["realized"] = round(float(c.get("realized", 0))) + c_rl
c["note"] = ((c.get("note") or "") + f" | COVERED @ {c_px} {TS} = {c_rl:+} profit (short vol decay). META fully closed.").strip()

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

append_order(ts=TS, id="kez26_wheat", sym=w["sym"], action="trim", side="Long", qty=sell, unit="ct",
             px=w_px, kind="futures", detail="sold 50% (3 of 6) KEZ26 wheat @ 757.25", usd=round(w_px * w_mult / 100 * sell), realized=w_rl, status="filled")
append_order(ts=TS, id="meta_shortcall", sym=c["sym"], action="cut", side="Short", qty=qty, unit="ct",
             px=c_px, kind="options", detail="covered META Sep18 580 short call @ 10.5 — booked profit, META fully closed", usd=round(c_px * c_mult * qty), realized=c_rl, status="filled")
print(f"Wheat -50%: sold 3 @ {w_px} = {w_rl:+} (3 left). META short call covered @ {c_px} = {c_rl:+}.")
