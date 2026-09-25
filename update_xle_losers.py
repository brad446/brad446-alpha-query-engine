# (1) XLE/TAN ratio: FULLY DEPLOY at 5% scale, filled @ yesterday's (Aug17) close.
#     Was staged pending (4.7% Kelly, 50/25/25) -> now filled 100% at 5% ($50k/leg).
# (2) Flag every SINGLE-STOCK/OPTION position currently down >= $600 for a 3:58pm ET
#     exit today (loss-cut). Futures (wheat) excluded per "single stocks/options".
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M"); DT = "2026-08-18"
YC = "2026-08-17"
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))

# ---- (1) XLE/TAN 5% fully deployed @ yesterday's close --------------------------
xle_e, tan_e = 62.58, 50.92        # yesterday's (Aug 17) closes = the fill
xle_now, tan_now = 63.61, 49.93
xle_sh, tan_sh = 799, 982          # 5% of $1mm / yest close, per leg dollar-neutral
def seed(pid, e, m, struct, pk):
    mk[pid] = {"entry": e, "entry_dt": YC, "mark": m, "asof": TS, "spot": m, "structure": struct,
               "premium_kind": pk, "mult": 1, "sess_hi": m, "sess_lo": m, "sess_open": m,
               "sess_date": DT, "run_hi": m, "run_lo": m}
note = (f"XLE/TAN 5% ratio, FULLY DEPLOYED @ yesterday's close ({YC}): long {xle_sh} XLE @ {xle_e} / "
        f"short {tan_sh} TAN @ {tan_e} = $50k/leg dollar-neutral ($1mm base). Energy over solar. "
        f"Ladder-exempt, rides the ratio stop. (Corrected from the 4.7% pending build.)")
for p in pos:
    if p["id"] == "xle_tan_long_k1mm":
        p.update(shares=xle_sh, orig_qty=xle_sh, target_shares=xle_sh, entry_prem=xle_e,
                 open_dt=YC, status="filled", sym="XLE long \u00b7 XLE/TAN ratio (5%)",
                 note="LONG leg \u2014 " + note); p.pop("pending", None)
        seed(p["id"], xle_e, xle_now, "long_equity", "debit")
    if p["id"] == "xle_tan_short_k1mm":
        p.update(shares=tan_sh, orig_qty=tan_sh, target_shares=tan_sh, entry_prem=tan_e,
                 open_dt=YC, status="filled", sym="TAN short \u00b7 XLE/TAN ratio (5%)",
                 note="SHORT leg \u2014 " + note); p.pop("pending", None)
        seed(p["id"], tan_e, tan_now, "short_index", "credit")

# ---- (2) flag single-stock/option losers >= $600 for a 3:58pm ET exit -----------
LOSERS = {"klac_long": -1353, "orcl_long": -929, "panw_long": -924, "nvda_long": -852,
          "vrtx_long": -706, "xlk_long": -675, "vgt_long": -668}
for p in pos:
    if p["id"] in LOSERS:
        p["exit_at"] = f"{DT} 15:58"
        p["exit_reason"] = f"loss-cut (down ${LOSERS[p['id']]} at midday)"
        p["note"] = ((p.get("note") or "") +
            f" | LOSS-CUT SCHEDULED: exit @ 3:58pm ET today ({DT}) \u2014 down ${LOSERS[p['id']]} (>= $600).").strip()

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)

# blotter: log the XLE/TAN fills as opened @ yest close
append_order(ts=TS, id="xle_tan_long_k1mm", sym="XLE long \u00b7 XLE/TAN ratio (5%)", action="open", side="Long",
             qty=xle_sh, unit="sh", px=xle_e, kind="equity", detail="opened 100% @ yest close 62.58 \u00b7 long XLE (5% ratio)", usd=round(xle_sh*xle_e), status="filled")
append_order(ts=TS, id="xle_tan_short_k1mm", sym="TAN short \u00b7 XLE/TAN ratio (5%)", action="open", side="Short",
             qty=tan_sh, unit="sh", px=tan_e, kind="index", detail="opened 100% @ yest close 50.92 \u00b7 short TAN (5% ratio)", usd=round(tan_sh*tan_e), status="filled")
print("XLE/TAN deployed 5% @ yest close; flagged", len(LOSERS), "losers for 3:58pm exit.")
