# One-time seed of auto-ladder state onto the book's positions.
#   orig_qty  : the ORIGINAL size, so 20-30-30-20 tranches are % of the full position
#   tp_fired  : take-profit rung indices already executed
#   cl_fired  : cut-loss rung indices already executed
# Idempotent: only fills fields that are missing; ANET's already-fired rungs are set explicitly.
import json
D = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
pos = json.load(open(D, encoding="utf-8"))

# positions that already have ladder history (from manual in-session execution)
SEED = {
    # ANET dip-buy: R1 20% + R2 30% + R3 30% already sold (80% out); 26-sh runner is R4.
    "anet_dipbuy": {"orig_qty": 132, "tp_fired": [0, 1, 2], "cl_fired": []},
}

def qty(p): return int(p.get("contracts") or p.get("shares") or 0)

for p in pos:
    if p.get("closed") or p.get("pending"):
        continue
    s = SEED.get(p["id"])
    if s:
        p["orig_qty"] = s["orig_qty"]; p["tp_fired"] = s["tp_fired"]; p["cl_fired"] = s["cl_fired"]
    else:
        p.setdefault("orig_qty", qty(p)); p.setdefault("tp_fired", []); p.setdefault("cl_fired", [])
    print(f"{p['id']:16s} orig={p['orig_qty']:>4} now={qty(p):>4} tp={p['tp_fired']} cl={p['cl_fired']}")

json.dump(pos, open(D, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("Seeded ladder state ->", D)
