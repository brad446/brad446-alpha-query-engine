# Exit C long at market (sell 128 @ 132.76, close). Cancel GS (pending/on-hold,
# contracts=0 -- never filled, so removing the working order = the "exit").
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))

# --- C: sell at market, close ---
c = [x for x in pos if x.get("id") == "c_long"][0]
sh = int(c.get("shares") or 0); e = float(c.get("entry_prem")); px = 132.76
rl = round((px - e) * sh)
c["shares"] = 0
c["closed"] = True
c["realized"] = round(float(c.get("realized", 0))) + rl
c["note"] = ((c.get("note") or "") + f" | EXITED at market {TS}: sold {sh} sh @ {px} = {rl:+}. Closed.").strip()
append_order(ts=TS, id="c_long", sym=c["sym"], action="cut", side="Long", qty=sh, unit="sh", px=px,
             kind="equity", detail=f"exit at market -- sold {sh} sh @ {px}", usd=round(px * sh), realized=rl, status="filled")

# --- GS: cancel the pending/on-hold working order (never filled) ---
gs_present = any(x.get("id") == "gs_bullput" for x in pos)
pos = [x for x in pos if x.get("id") != "gs_bullput"]
mk.pop("gs_bullput", None)

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
print(f"C exited: {sh} sh @ {px} = {rl:+}, closed. GS working order {'cancelled' if gs_present else 'not found'}.")
