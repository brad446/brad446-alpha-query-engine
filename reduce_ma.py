# Reduce the MA short straddle by 50% of the remaining balance: cover 3 of 6 ct
# @ 27.65 (short vol decay from the 41.5 credit). 3 left.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))
p = [x for x in pos if x.get("id") == "ma_straddle"][0]
cur = int(p.get("contracts") or 0)          # 6
cover = cur // 2                             # 3 (50% of remaining)
e = float(p.get("entry_prem"))              # 41.5 credit
mark = float(mk.get("ma_straddle", {}).get("mark", e))   # 27.65
mult = int(p.get("mult") or 100)
rl = round((e - mark) * mult * cover)        # short: profit as value decays
left = cur - cover
p["contracts"] = left
p["realized"] = round(float(p.get("realized", 0))) + rl
p["note"] = ((p.get("note") or "") + f" | REDUCED 50% of balance {TS}: covered {cover} of {cur}ct @ {mark} = {rl:+}; {left}ct left.").strip()
if "ma_straddle" in mk:
    mk["ma_straddle"]["contracts"] = left
json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
append_order(ts=TS, id="ma_straddle", sym=p["sym"], action="trim", side="Short", qty=cover, unit="ct", px=mark,
             kind="options", detail=f"reduced 50% of balance \u2014 covered {cover}ct @ {mark} (short-vol decay)", usd=round(mark * mult * cover), realized=rl, status="filled")
print(f"MA straddle reduced: covered {cover}ct @ {mark} = {rl:+}; {left}ct left.")
