# Fill the SPYV/SPMO 75% tranche at the ~1:28pm ET prints (17:15 UTC bar):
#   SPYV +1180 @ 63.53, SPMO short +498 @ 150.75. Scale both legs to the full 10%.
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))

# 1:28pm prints + current marks
spyv_25e, spmo_25e = 63.37, 155.16     # the 25% (yest close)
spyv_75px, spmo_75px = 63.53, 150.75   # the 75% (~1:28pm)
spyv_now, spmo_now = 63.40, 150.91
add_spyv, add_spmo = 1180, 498         # 75% = $75k/leg at the 1:28 prints

def wavg(q1, p1, q2, p2): return round((q1*p1 + q2*p2) / (q1 + q2), 2)
spyv_tot, spmo_tot = 394 + add_spyv, 161 + add_spmo
spyv_we, spmo_we = wavg(394, spyv_25e, add_spyv, spyv_75px), wavg(161, spmo_25e, add_spmo, spmo_75px)

for p in pos:
    if p["id"] == "spyv_spmo_long":
        p.update(shares=spyv_tot, orig_qty=spyv_tot, entry_prem=spyv_we, status="filled",
                 note=f"LONG leg (100%) — SPYV/SPMO 10% ratio fully deployed: 25% @ yest close 63.37 + 75% @ 1:28pm 63.53 = {spyv_tot} sh, avg {spyv_we}. Value>momentum, dollar-neutral, ladder-exempt.")
        p.pop("target_shares", None)
        mk["spyv_spmo_long"] = {"entry": spyv_we, "entry_dt": "2026-08-17", "mark": spyv_now, "asof": TS, "spot": spyv_now,
                                "structure": "long_equity", "premium_kind": "debit", "mult": 1,
                                "sess_hi": spyv_now, "sess_lo": spyv_now, "sess_open": spyv_now, "sess_date": "2026-08-18", "run_hi": spyv_now, "run_lo": spyv_now}
    if p["id"] == "spyv_spmo_short":
        p.update(shares=spmo_tot, orig_qty=spmo_tot, entry_prem=spmo_we, status="filled",
                 note=f"SHORT leg (100%) — SPYV/SPMO 10% ratio fully deployed: 25% @ yest close 155.16 + 75% @ 1:28pm 150.75 = {spmo_tot} sh, avg {spmo_we}. Value>momentum, dollar-neutral, ladder-exempt.")
        p.pop("target_shares", None)
        mk["spyv_spmo_short"] = {"entry": spmo_we, "entry_dt": "2026-08-17", "mark": spmo_now, "asof": TS, "spot": spmo_now,
                                 "structure": "short_index", "premium_kind": "credit", "mult": 1,
                                 "sess_hi": spmo_now, "sess_lo": spmo_now, "sess_open": spmo_now, "sess_date": "2026-08-18", "run_hi": spmo_now, "run_lo": spmo_now}

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
append_order(ts=TS, id="spyv_spmo_long", sym="SPYV long · SPYV/SPMO ratio (10%)", action="buy", side="Long",
             qty=add_spyv, unit="sh", px=spyv_75px, kind="equity", detail="filled 75% @ 1:28pm print 63.53 · long SPYV", usd=round(add_spyv*spyv_75px), status="filled")
append_order(ts=TS, id="spyv_spmo_short", sym="SPMO short · SPYV/SPMO ratio (10%)", action="sell", side="Short",
             qty=add_spmo, unit="sh", px=spmo_75px, kind="index", detail="filled 75% @ 1:28pm print 150.75 · short SPMO", usd=round(add_spmo*spmo_75px), status="filled")
print(f"SPYV/SPMO 75% filled: +{add_spyv} SPYV @ {spyv_75px} (total {spyv_tot}, avg {spyv_we}); +{add_spmo} SPMO @ {spmo_75px} (total {spmo_tot}, avg {spmo_we}).")
