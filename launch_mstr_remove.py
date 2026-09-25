# Remove the SPHB/SPLV and SMH/QQQE pending ratios; LAUNCH MSTR/IBIT fully at a
# 4% weight ($40k/leg on $1mm) filled at yesterday's (Aug18) close.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M"); YC = "2026-08-18"
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))

drop = {"sphb_splv_long_k1mm", "sphb_splv_short_k1mm", "smh_qqqe_long_k1mm", "smh_qqqe_short_k1mm"}
pos = [p for p in pos if p.get("id") not in drop]
for pid in drop:
    mk.pop(pid, None)

mstr_e, ibit_e = 92.52, 36.60        # yesterday's close (the fill)
mstr_now, ibit_now = 92.82, 36.52
mstr_sh, ibit_sh = 432, 1093         # 4% of $1mm / yest close, per leg dollar-neutral
def seed(pid, e, m, struct, pk):
    mk[pid] = {"entry": e, "entry_dt": YC, "mark": m, "asof": TS, "spot": m, "structure": struct,
               "premium_kind": pk, "mult": 1, "sess_hi": m, "sess_lo": m, "sess_open": m,
               "sess_date": "2026-08-19", "run_hi": m, "run_lo": m}
note = (f"MSTR/IBIT 4% ratio, LAUNCHED @ yesterday's close ({YC}): long {mstr_sh} MSTR @ {mstr_e} / "
        f"short {ibit_sh} IBIT @ {ibit_e} = $40k/leg dollar-neutral ($1mm base). Ladder-exempt, rides the ratio stop.")
for p in pos:
    if p["id"] == "mstr_ibit_long_k1mm":
        p.update(shares=mstr_sh, orig_qty=mstr_sh, entry_prem=mstr_e, open_dt=YC, status="filled",
                 sym="MSTR long \u00b7 MSTR/IBIT ratio (4%)", note="LONG leg \u2014 " + note)
        p.pop("pending", None); p.pop("target_shares", None)
        seed(p["id"], mstr_e, mstr_now, "long_equity", "debit")
    if p["id"] == "mstr_ibit_short_k1mm":
        p.update(shares=ibit_sh, orig_qty=ibit_sh, entry_prem=ibit_e, open_dt=YC, status="filled",
                 sym="IBIT short \u00b7 MSTR/IBIT ratio (4%)", note="SHORT leg \u2014 " + note)
        p.pop("pending", None); p.pop("target_shares", None)
        seed(p["id"], ibit_e, ibit_now, "short_index", "credit")

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
append_order(ts=TS, id="mstr_ibit_long_k1mm", sym="MSTR long \u00b7 MSTR/IBIT ratio (4%)", action="open", side="Long",
             qty=mstr_sh, unit="sh", px=mstr_e, kind="equity", detail="launched 100% @ yest close 92.52 \u00b7 long MSTR (4% ratio)", usd=round(mstr_sh*mstr_e), status="filled")
append_order(ts=TS, id="mstr_ibit_short_k1mm", sym="IBIT short \u00b7 MSTR/IBIT ratio (4%)", action="open", side="Short",
             qty=ibit_sh, unit="sh", px=ibit_e, kind="index", detail="launched 100% @ yest close 36.60 \u00b7 short IBIT (4% ratio)", usd=round(ibit_sh*ibit_e), status="filled")
print(f"Removed SPHB/SPLV + SMH/QQQE. MSTR/IBIT launched 4%: long {mstr_sh} MSTR @ {mstr_e} / short {ibit_sh} IBIT @ {ibit_e}.")
