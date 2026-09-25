# 3:58pm loss-cut: close the single-stock/ETF positions down >= $600 at their
# current marks. KKR added (crossed -$600 after the midday snapshot).
import json
from datetime import datetime
from order_log import append_order
TS = datetime.now().strftime("%Y-%m-%d %H:%M")
POS = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos = json.load(open(POS, encoding="utf-8")); mk = json.load(open(MKF, encoding="utf-8"))

CUTS = ["klac_long", "panw_long", "orcl_long", "nvda_long", "vrtx_long", "vgt_long", "xlk_long", "kkr_long"]
tot = 0
for p in pos:
    if p["id"] in CUTS and not p.get("closed"):
        sh = int(p.get("shares") or 0)
        e = float(p.get("entry_prem"))
        mult = int(p.get("mult", 1) or 1)
        mark = float(mk.get(p["id"], {}).get("mark", e))
        rl = round((mark - e) * mult * sh)          # long stock/ETF
        p["closed"] = True
        p["shares"] = 0
        p["realized"] = round(float(p.get("realized", 0))) + rl
        p["note"] = ((p.get("note") or "") + f" | EXITED 3:58pm loss-cut @ {mark} {TS} = {rl:+}.").strip()
        p.pop("exit_at", None); p.pop("exit_reason", None)
        append_order(ts=TS, id=p["id"], sym=p["sym"], action="cut", side="Long", qty=sh, unit="sh",
                     px=mark, kind="equity", detail=f"3:58pm loss-cut exit @ {mark} (down >= $600)",
                     usd=round(mark * sh), realized=rl, status="filled")
        tot += rl
        print(f"{p['id']}: closed {sh} sh @ {mark} = {rl:+}")

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"TOTAL loss-cut realized: {tot:+}  ({len([1 for p in pos if p.get('id') in CUTS])} names)")
