# Market-on-open profit-take: FULL close of both ratio pairs at today's OPEN print.
#   SPYV/SPMO 10% (spyv_spmo_long / _short)  ·  XLE/TAN 5% (xle_tan_long_k1mm / _short_k1mm)
# Books each leg at its session OPEN (mk['sess_open'] when sess_date == today), else the
# fresh mark as a fallback. Run AFTER remark_options.py has captured today's open.
import json
from datetime import datetime
from order_log import append_order

TS    = datetime.now().strftime("%Y-%m-%d %H:%M")
TODAY = datetime.now().strftime("%Y-%m-%d")
POS   = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF   = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
LEGS  = ["spyv_spmo_long", "spyv_spmo_short", "xle_tan_long_k1mm", "xle_tan_short_k1mm"]

pos = json.load(open(POS, encoding="utf-8"))
mk  = json.load(open(MKF, encoding="utf-8"))
by  = {x.get("id"): x for x in pos}

total = 0
for pid in LEGS:
    p = by.get(pid)
    if p is None or p.get("closed"):
        print(f"{pid}: not open — skipped"); continue
    sh = int(p.get("shares") or 0)
    if sh <= 0:
        print(f"{pid}: 0 shares — skipped"); continue
    m  = mk.get(pid) or {}
    so, sd, mkp = m.get("sess_open"), m.get("sess_date"), m.get("mark")
    # book at today's OPEN if the mark is fresh; else fall back to the current mark
    px = float(so) if (so is not None and sd == TODAY) else float(mkp if mkp is not None else (so if so is not None else p["entry_prem"]))
    basis = "8/21 OPEN" if (so is not None and sd == TODAY) else "mark (open not yet stamped)"
    e    = float(p["entry_prem"]); mult = float(p.get("mult") or 1)
    short = p.get("structure") == "short_index"
    rl   = round((e - px) * mult * sh) if short else round((px - e) * mult * sh)
    act  = "cover" if short else "sell"
    p["shares"]   = 0
    p["closed"]   = True
    p["realized"] = round(float(p.get("realized") or 0)) + rl
    p["note"]     = ((p.get("note") or "") +
                     f" | CLOSED at {basis} {px} {TS}: {act} {sh} sh = {rl:+}. Full profit-take on the open.").strip()
    mk.setdefault(pid, {})["mark"] = px; mk[pid]["spot"] = px
    append_order(ts=TS, id=pid, sym=p["sym"], action="cut", side=("Short" if short else "Long"),
                 qty=sh, unit="sh", px=px, kind="equity", detail="full profit-take at the open (MOO)",
                 usd=round(px * mult * sh), realized=rl, status="filled")
    total += rl
    print(f"{pid}: {act} {sh} @ {px} ({basis}) = {rl:+}")

json.dump(pos, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(mk,  open(MKF, "w", encoding="utf-8"), indent=1)
print(f"PAIRS MOO closed. Net realized this run: {total:+}")
