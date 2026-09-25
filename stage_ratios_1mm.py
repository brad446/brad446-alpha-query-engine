# Stage the 5 Kelly-weighted ratio spreads as dollar-neutral PENDING pairs (2 legs
# each, shares=0, pending=true, ladder_exempt) on the 50%-MOC-today / 25%@9:58 /
# 25%@10:58-tomorrow schedule. Rides the ratio stop, not the 20-30-30-20 ladder.
import json
from datetime import datetime
TODAY = datetime.now().strftime("%Y-%m-%d"); TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"

ratios = json.load(open("_ratio_orders.json", encoding="utf-8"))
pos = json.load(open(POS, encoding="utf-8"))
have = {p.get("id") for p in pos}

added = []
for o in ratios:
    pair = f"{o['a']}/{o['b']}"; tag = f"{o['a'].lower()}_{o['b'].lower()}"
    ls, ss = o["long_split"], o["short_split"]
    base = (f"STAGED {TS} · Kelly ratio pair ({o['sig']}), {o['wpct']}% NAV/leg dollar-neutral (${o['usd']:,}/leg) on $1mm notional (2x). "
            f"Dollar-neutral {pair} {o['tr'].upper()}: win {o['win']}% (n{o['n']}), Kelly f={o['f']}. "
            f"SCHEDULE: 50% on TODAY'S CLOSE (MOC), then 25% @ 9:58 + 25% @ 10:58 tomorrow. "
            f"Rides the RATIO stop (~-2% / +4%), NOT the 20-30-30-20 ladder. Flip live + log fills per tranche.")
    legs = [
        (f"{tag}_long_k1mm", f"{o['long_leg']} long \u00b7 {pair} ratio (Kelly {o['wpct']}%)", "Long", o["long_leg"],
         "long_equity", "debit", o["long_px"], o["long_sh"], "LONG leg \u2014 " + base),
        (f"{tag}_short_k1mm", f"{o['short_leg']} short \u00b7 {pair} ratio (Kelly {o['wpct']}%)", "Short", o["short_leg"],
         "short_index", "credit", o["short_px"], o["short_sh"], "SHORT leg \u2014 " + base),
    ]
    for pid, sym, side, tkr, struct, pk, px, sh, note in legs:
        if pid in have:
            continue
        pos.append({
            "id": pid, "sym": sym, "side": side, "ticker": tkr, "structure": struct,
            "shares": 0, "target_shares": sh, "mult": 1, "premium_kind": pk, "entry_prem": px,
            "open_dt": TODAY, "status": "pending", "pending": True, "ladder_exempt": True,
            "orig_qty": sh, "tp_fired": [], "cl_fired": [], "realized": 0, "note": note,
        })
        added.append(pid)

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"Staged {len(added)} ratio legs: {added}")
