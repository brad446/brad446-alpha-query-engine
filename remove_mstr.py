# Remove MSTR/IBIT from the portfolio (undo the launch): delete both legs, their
# marks, and the two launch orders from the blotter.
import json
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
LOG = r"C:/Users/bsul/Documents/weighted_ad/web/data/order_log.json"
drop = {"mstr_ibit_long_k1mm", "mstr_ibit_short_k1mm"}

pos = json.load(open(POS, encoding="utf-8"))
pos = [p for p in pos if p.get("id") not in drop]
json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

mk = json.load(open(MKF, encoding="utf-8"))
for pid in drop:
    mk.pop(pid, None)
json.dump(mk, open(MKF, "w", encoding="utf-8"), indent=1)

ol = json.load(open(LOG, encoding="utf-8"))
n = len(ol)
ol = [o for o in ol if o.get("id") not in drop]
json.dump(ol, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

print(f"Removed MSTR/IBIT legs; dropped {n - len(ol)} blotter orders.")
