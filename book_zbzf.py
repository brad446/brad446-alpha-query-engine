# ZB/ZF 5s30s trade: take 50% off given the +44/32 ZB rally, and switch the ladder
# to a 1/32-TICK basis (20-30-30-20 on the ZB driver). Sell 3 of 6 ZB @ 109.9375,
# cover 9 of 19 ZF @ 106.4609. Remaining 3 ZB / 10 ZF, tick-laddered.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))
TL = {"tp": [20, 40, 60, 80], "cl": [12, 24, 36, 48], "size": 1/32.0}   # rungs in 32nds

zb = [x for x in pos if x.get("id") == "zbu26_long"][0]
zf = [x for x in pos if x.get("id") == "zfu26_short"][0]
zb_px, zf_px = 109.9375, 106.4609375

# --- ZB: sell 3 of 6 (the R1+R2 = 50% take-profit in ticks) ---
zb_rl = round((zb_px - zb["entry_prem"]) * 1000 * 3)          # +4125
zb["shares"] = 3
zb["realized"] = round(float(zb.get("realized", 0))) + zb_rl
zb["tick_ladder"] = TL
zb["tp_fired"] = [0, 1]                                       # R1(+20/32) + R2(+40/32) banked
zb["note"] = ((zb.get("note") or "") + f" | TICK-LADDER (1/32 basis): +20/+40/+60/+80 ticks from 108-18. "
              f"+44/32 rally -> R1+R2 = 50% taken {TS}: sold 3 @ {zb_px} = {zb_rl:+}; 3 ct ride R3(+60)/R4(+80).").strip()
mk.setdefault("zbu26_long", {})["mark"] = zb_px; mk["zbu26_long"]["spot"] = zb_px

# --- ZF: cover 9 of 19 (proportional hedge reduction alongside the 50%) ---
zf_rl = round((zf["entry_prem"] - zf_px) * 1000 * 9)          # short: entry-mark, ~ -422
zf["shares"] = 10
zf["realized"] = round(float(zf.get("realized", 0))) + zf_rl
zf["tick_ladder"] = TL
zf["note"] = ((zf.get("note") or "") + f" | Hedge trimmed to match the 50%: covered 9 of 19 @ {zf_px} = {zf_rl:+}; 10 ct left (DV01 vs the 3 ZB). Tick-ladder basis.").strip()
mk.setdefault("zfu26_short", {})["mark"] = zf_px; mk["zfu26_short"]["spot"] = zf_px

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
append_order(ts=TS, id="zbu26_long", sym=zb["sym"], action="trim", side="Long", qty=3, unit="ct", px=zb_px,
             kind="futures", detail="50% take-profit (+44/32 rally, R1+R2 tick rungs) — sold 3 ZB @ 109-30", usd=round(zb_px*1000/100*3), realized=zb_rl, status="filled")
append_order(ts=TS, id="zfu26_short", sym=zf["sym"], action="trim", side="Short", qty=9, unit="ct", px=zf_px,
             kind="futures", detail="hedge trim to match 50% — covered 9 ZF @ 106-15", usd=round(zf_px*1000/100*9), realized=zf_rl, status="filled")
print(f"ZB/ZF 50% off: sold 3 ZB @ {zb_px} = {zb_rl:+}; covered 9 ZF @ {zf_px} = {zf_rl:+}. Net {zb_rl+zf_rl:+}. Remaining 3 ZB / 10 ZF, tick-laddered.")
