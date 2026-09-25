# Stage the 10 new Kelly-weighted board longs ($1mm notional / 2x) as PENDING
# working orders — nothing filled (shares=0, pending=true), each note carries the
# Kelly sizing + the 50%-MOC-today / 25%@9:58 / 25%@10:58-tomorrow schedule.
import json
from datetime import datetime
TODAY = datetime.now().strftime("%Y-%m-%d"); TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"

orders = json.load(open("_kelly_orders.json", encoding="utf-8"))
pos = json.load(open(POS, encoding="utf-8"))
have = {p.get("id") for p in pos}

added = []
for o in orders:
    pid = f"{o['t'].lower()}_k1mm"
    if pid in have:
        continue
    usd = o["usd"]
    note = (f"STAGED {TS} · NEW Kelly-weighted board long, $1mm notional (2x leverage). "
            f"Target {o['sh']} sh @ ~{o['px']} = ${usd:,} = {o['wpct']}% of $1mm. "
            f"Board: {o['sig']}; win {o['w']*100:.0f}% (n{o['n']}), Kelly p*={o['p']:.2f} b={o['b']:.2f} f={o['f']:.2f} -> {o['wpct']}% band[3.5-7.5]. "
            f"SCHEDULE: 50% ({o['t1']} sh) on TODAY'S CLOSE (MOC); then 25% ({o['t2']} sh) @ 9:58 + 25% ({o['t3']} sh) @ 10:58 tomorrow. "
            f"20-30-30-20 long ladder (TP +4/8/12/16%, CL -3/6/9/12%) once filled. Flip live + log fills per tranche.")
    pos.append({
        "id": pid, "sym": f"{o['t']} \u00b7 long stock (Kelly {o['wpct']}%)", "side": "Long", "ticker": o["t"],
        "structure": "long_equity", "shares": 0, "target_shares": o["sh"], "mult": 1,
        "premium_kind": "debit", "entry_prem": o["px"], "open_dt": TODAY, "status": "pending",
        "pending": True, "orig_qty": o["sh"], "tp_fired": [], "cl_fired": [], "realized": 0, "note": note,
    })
    added.append(pid)

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"Staged {len(added)} pending Kelly longs: {added}")
