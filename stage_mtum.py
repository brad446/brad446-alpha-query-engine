# Add a straight SHORT on MTUM (momentum factor ETF) on the 65-day MA breach.
# 7% position ($70k of $1mm base) = 226 sh short, filled @ 9:44am today (310.19).
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M"); DT = "2026-08-19"
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))

e, now, sh = 310.19, 306.38, 226
if not any(p.get("id") == "mtum_short" for p in pos):
    pos.append({
        "id": "mtum_short", "sym": "MTUM short \u00b7 65d MA breach", "side": "Short", "ticker": "MTUM",
        "structure": "short_index", "shares": sh, "mult": 1, "premium_kind": "credit", "entry_prem": e,
        "open_dt": DT, "status": "filled", "orig_qty": sh, "tp_fired": [], "cl_fired": [], "realized": 0,
        "ibkr_conid": 125903832,
        "note": (f"Straight SHORT MTUM (momentum factor ETF) on the 65-day MA BREACH \u2014 thesis-driven bearish. "
                 f"7% position ($70k on $1mm base) = {sh} sh @ {e}, FILLED 9:44am {DT}. "
                 f"20-30-30-20 short ladder (take-profit as MTUM falls -1/-2/-3/-4%, cut-loss as it rallies +1/+2/+3/+4%)."),
    })
    mk["mtum_short"] = {"entry": e, "entry_dt": DT, "mark": now, "asof": TS, "spot": now, "structure": "short_index",
                        "premium_kind": "credit", "mult": 1, "sess_hi": now, "sess_lo": now, "sess_open": e,
                        "sess_date": DT, "run_hi": e, "run_lo": now}
    append_order(ts=TS, id="mtum_short", sym="MTUM short \u00b7 65d MA breach", action="open", side="Short",
                 qty=sh, unit="sh", px=e, kind="index", detail="short 226 MTUM @ 310.19 (9:44am) \u00b7 65d MA breach, 7%", usd=round(e*sh), status="filled")
    json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)
    print(f"MTUM short added: {sh} sh @ {e} (9:44am), mark {now} -> +${round((e-now)*sh)}.")
else:
    print("mtum_short already exists")
