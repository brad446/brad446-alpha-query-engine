# Put into production two trades:
#  1) 10% ratio: LONG SPYV / SHORT SPMO (value>momentum), $100k/leg dollar-neutral
#     ($1mm base). 25% FILLED @ yesterday's close; 75% scheduled @ 1:28pm ET today.
#  2) Treasury curve: SHORT 19 ZFU6 (5yr) / LONG 6 ZBU6 (30yr), DV01-weighted, filled now.
# Both dollar/DV01-neutral pairs -> ladder_exempt (ride the pair stop, not 20-30-30-20).
# Seeds marks so they render without waiting on remark.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M"); DT = datetime.now().strftime("%Y-%m-%d")
YCLOSE = "2026-08-17"
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"

pos = json.load(open(POS, encoding="utf-8"))
mk = json.load(open(MKF, encoding="utf-8"))
have = {p.get("id") for p in pos}

def seed_mark(pid, entry, mark, mult, struct, pk, spot=None):
    spot = spot if spot is not None else mark
    mk[pid] = {"entry": entry, "entry_dt": DT, "mark": mark, "asof": TS, "spot": spot,
               "structure": struct, "premium_kind": pk, "mult": mult,
               "sess_hi": mark, "sess_lo": mark, "sess_open": mark, "sess_date": DT,
               "run_hi": mark, "run_lo": mark}

new = []

# ---- Trade 1: SPYV/SPMO 10% ratio, 25% tranche filled @ yesterday's close --------
spyv_e, spmo_e = 63.37, 155.16          # yesterday's (Aug 17) closes = the 25% fill
spyv_now, spmo_now = 63.55, 150.77      # current
spyv_25, spmo_25 = 394, 161             # 25% of the $100k/leg target
spyv_75, spmo_75 = 1180, 497            # remaining 75% @ 1:28pm ET today
r1_note = (f"10% RATIO PLAY \u00b7 LONG SPYV / SHORT SPMO (value>momentum), target $100k/leg dollar-neutral ($1mm base). "
           f"PHASED: 25% FILLED @ yesterday's close ({YCLOSE}) \u2014 long {spyv_25} SPYV @ {spyv_e} / short {spmo_25} SPMO @ {spmo_e}; "
           f"remaining 75% (~{spyv_75} SPYV / ~{spmo_75} SPMO) scheduled @ 1:28pm ET today. Ladder-exempt, rides the pair stop. "
           f"SPMO -2.8% today \u2014 the ratio is already working.")
new += [
 {"id": "spyv_spmo_long", "sym": "SPYV long \u00b7 SPYV/SPMO ratio (10% play)", "side": "Long", "ticker": "SPYV",
  "structure": "long_equity", "shares": spyv_25, "target_shares": spyv_25 + spyv_75, "mult": 1, "premium_kind": "debit",
  "entry_prem": spyv_e, "open_dt": YCLOSE, "status": "filled", "ladder_exempt": True, "orig_qty": spyv_25,
  "tp_fired": [], "cl_fired": [], "realized": 0, "note": "LONG leg (25%) \u2014 " + r1_note},
 {"id": "spyv_spmo_short", "sym": "SPMO short \u00b7 SPYV/SPMO ratio (10% play)", "side": "Short", "ticker": "SPMO",
  "structure": "short_index", "shares": spmo_25, "target_shares": spmo_25 + spmo_75, "mult": 1, "premium_kind": "credit",
  "entry_prem": spmo_e, "open_dt": YCLOSE, "status": "filled", "ladder_exempt": True, "orig_qty": spmo_25,
  "tp_fired": [], "cl_fired": [], "realized": 0, "note": "SHORT leg (25%) \u2014 " + r1_note},
]

# ---- Trade 2: Treasury 5s30s curve, filled now -----------------------------------
zf_e, zb_e = 106.414, 108.5625
zf_note = (f"TREASURY CURVE (5s30s, DV01-weighted): SHORT 19 ZFU6 (5yr) @ {zf_e} / LONG 6 ZBU6 (30yr) @ {zb_e}, "
           f"filled {TS}. Front-short vs long-end-long; $1,000/pt per contract. Ladder-exempt, rides the pair/DV01 stop.")
new += [
 {"id": "zfu26_short", "sym": "ZFU6 short \u00b7 5s30s curve (short 5yr)", "side": "Short", "ticker": "ZFU26.CBT",
  "structure": "short_index", "shares": 19, "mult": 1000, "premium_kind": "credit", "entry_prem": zf_e,
  "open_dt": DT, "status": "filled", "ladder_exempt": True, "orig_qty": 19, "tp_fired": [], "cl_fired": [],
  "realized": 0, "ibkr_conid": 842590380, "note": "SHORT 5yr leg \u2014 " + zf_note},
 {"id": "zbu26_long", "sym": "ZBU6 long \u00b7 5s30s curve (long 30yr)", "side": "Long", "ticker": "ZBU26.CBT",
  "structure": "long_equity", "shares": 6, "mult": 1000, "premium_kind": "debit", "entry_prem": zb_e,
  "open_dt": DT, "status": "filled", "ladder_exempt": True, "orig_qty": 6, "tp_fired": [], "cl_fired": [],
  "realized": 0, "ibkr_conid": 840227357, "note": "LONG 30yr leg \u2014 " + zf_note},
]

added = [p for p in new if p["id"] not in have]
pos.extend(added)
json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

seed_mark("spyv_spmo_long", spyv_e, spyv_now, 1, "long_equity", "debit")
seed_mark("spyv_spmo_short", spmo_e, spmo_now, 1, "short_index", "credit")
seed_mark("zfu26_short", zf_e, zf_e, 1000, "short_index", "credit")
seed_mark("zbu26_long", zb_e, zb_e, 1000, "long_equity", "debit")
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)

for pid, sym, side, qty, unit, px, kind, det, usd in [
  ("spyv_spmo_long", "SPYV long \u00b7 SPYV/SPMO ratio", "Long", spyv_25, "sh", spyv_e, "equity", "opened 25% @ yest close 63.37 \u00b7 long SPYV", round(spyv_25*spyv_e)),
  ("spyv_spmo_short", "SPMO short \u00b7 SPYV/SPMO ratio", "Short", spmo_25, "sh", spmo_e, "index", "opened 25% @ yest close 155.16 \u00b7 short SPMO", round(spmo_25*spmo_e)),
  ("zfu26_short", "ZFU6 short \u00b7 5s30s curve", "Short", 19, "ct", zf_e, "futures", "short 19 ZFU6 (5yr) @ 106.414", round(19*zf_e*1000/100)),
  ("zbu26_long", "ZBU6 long \u00b7 5s30s curve", "Long", 6, "ct", zb_e, "futures", "long 6 ZBU6 (30yr) @ 108.5625", round(6*zb_e*1000/100)),
]:
    append_order(ts=TS, id=pid, sym=sym, action="open", side=side, qty=qty, unit=unit, px=px, kind=kind, detail=det, usd=usd, status="filled")

print(f"Staged {len(added)}: {[p['id'] for p in added]}")
