# AQI Trading — dip-buy stock tranches: buy ~1/3 of a target position in ANET/APH/PANW
# at the live price, averaging in. Creates the long_equity position on tranche 1, blends
# the average cost on tranches 2-3. These become BUY-WRITES once calls are sold at the close.
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import sys, json, argparse
from datetime import datetime
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from order_log import append_order

REPO = r"C:/Users/bsul/Documents/weighted_ad/"
NAMES = ["ANET", "APH", "PANW"]
NAV = 500000
TARGET_PCT = {"ANET": 5.0, "APH": 3.5, "PANW": 7.0}   # NAV % per name, conviction-tilted (all within the 3.5–8 band)

ap = argparse.ArgumentParser()
ap.add_argument("--tranche", type=int, required=True)
ap.add_argument("--dry", action="store_true")
a = ap.parse_args(); N = a.tranche

pos = json.load(open(REPO + "web/data/option_positions.json", encoding="utf-8"))
mk  = json.load(open(REPO + "web/data/option_marks.json", encoding="utf-8"))
pl  = json.load(open(REPO + "production_list.json", encoding="utf-8"))
byid = {p["id"]: p for p in pos}

for nm in NAMES:
    pid = nm.lower() + "_dipbuy"
    tk = yf.Ticker(nm)
    try: spot = float(tk.fast_info["lastPrice"])
    except Exception: spot = float(tk.history(period="1d")["Close"].iloc[-1])
    spot = round(spot, 2)
    tgt_pct = TARGET_PCT[nm]; tr_usd = tgt_pct / 100 * NAV / 3     # this name's per-tranche $ (1/3 of its target)
    tr_sh = max(1, round(tr_usd / spot))
    cur = byid.get(pid)
    if cur and int(cur.get("shares", 0)) > 0:
        old_sh = int(cur["shares"]); old_e = float(cur["entry_prem"])
        new_sh = old_sh + tr_sh; new_e = round((old_sh*old_e + tr_sh*spot) / new_sh, 2)
    else:
        new_sh = tr_sh; new_e = spot
    sz = round(new_sh * spot / NAV * 100, 1)
    print(f"{nm}: tranche {N} +{tr_sh}@{spot} -> {new_sh}sh avg {new_e} ({sz}% NAV)")
    if a.dry:
        continue
    spec = dict(id=pid, sym=f"{nm} · dip-buy long (buy-write core)", side="Long", ticker=nm,
                structure="long_equity", shares=new_sh, mult=1, premium_kind="debit",
                entry_prem=new_e, open_dt="2026-08-04", status="filled",
                note=(f"{nm} DIP-BUY long stock (buy-write core) — averaging in over 3 tranches today "
                      f"(9:58/10:28/13:58 ET), target {tgt_pct}% NAV (conviction-tilted, within the 3.5-8% band). Tranche {N}/3: +{tr_sh} sh @ {spot} -> "
                      f"{new_sh} sh, avg cost {new_e}. Basis: Dip Buy scan — fresh 21d reclaim in a confirmed "
                      f"200d uptrend. CALLS TO BE SOLD at the close -> covered call. 20-30-30-20 directional-long "
                      f"ladder (take-profit +4/8/12/16%, cut-loss -3/6/9/12%) until overwritten."))
    if cur: byid[pid].update(spec)
    else: pos.append(spec); byid[pid] = spec
    mk[pid] = {"entry": new_e, "entry_dt": "2026-08-04", "mark": spot, "asof": f"2026-08-04 tranche {N}",
               "spot": spot, "structure": "long_equity", "premium_kind": "debit",
               "detail": f"long {new_sh} sh @ {spot:.2f} (avg {new_e})", "contracts": new_sh, "mult": 1}
    pl["positions"][pid] = {"size": f"{sz}%", "since": "2026-08-04",
        "note": f"{nm} dip-buy long (buy-write core) — {new_sh} sh avg {new_e} after tranche {N}/3; 21d reclaim in a 200d uptrend; calls to be overwritten at the close."}
    append_order(ts=datetime.now().strftime("%Y-%m-%d %H:%M"), id=pid, sym=f"{nm} · dip-buy long",
                 action="buy", side="Long", qty=tr_sh, unit="sh", px=spot, kind="equity",
                 detail=f"tranche {N}/3 · +{tr_sh} sh @ {spot} → {new_sh} sh (avg {new_e}, {sz}% NAV)",
                 usd=round(tr_sh * spot), status="filled")

if not a.dry:
    json.dump(pos, open(REPO + "web/data/option_positions.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(mk,  open(REPO + "web/data/option_marks.json", "w", encoding="utf-8"), indent=1)
    pl["updated"] = f"2026-08-04 tranche {N}"
    json.dump(pl, open(REPO + "production_list.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"wrote tranche {N}")
