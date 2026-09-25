# Re-fill the 7 longs at the ACTUAL 10:28 ET print (pulled from today's 1-min bars) instead of the
# last close. Re-size shares to 6% NAV at the new fill, re-anchor marks, and rewrite the blotter rows.
import json
from order_log import append_order
NAV = 500000; TGT = 0.06 * NAV; TS = "2026-08-11 10:28"; TODAY = "2026-08-11"
POS, MK, LOG = "web/data/option_positions.json", "web/data/option_marks.json", "web/data/order_log.json"
# ticker -> confirmed 10:28 ET print
PX1028 = {"ANET": 198.24, "VRTX": 528.26, "WMT": 112.45, "COP": 124.03, "CME": 260.46, "NEE": 85.15, "PG": 144.08}
IDMAP = {"anet_long": "ANET", "vrtx_long": "VRTX", "wmt_long": "WMT", "cop_long": "COP",
         "cme_long": "CME", "nee_long": "NEE", "pg_long": "PG"}
IDS = set(IDMAP)

P = json.load(open(POS, encoding="utf-8"))
m = json.load(open(MK, encoding="utf-8"))
o = [r for r in json.load(open(LOG, encoding="utf-8")) if r.get("id") not in IDS]  # drop old fills
json.dump(o, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)      # write BEFORE append_order

print(f"{'TK':6}{'OLD':>9}{'10:28':>9}{'SH':>6}{'$@6%':>9}")
for p in P:
    if p["id"] not in IDS:
        continue
    tk = IDMAP[p["id"]]; px = PX1028[tk]; old = p["entry_prem"]
    sh = round(TGT / px); usd = round(sh * px)
    p["entry_prem"] = px; p["shares"] = sh; p["orig_qty"] = sh; p["open_dt"] = TODAY
    p["note"] = (f"{p['note'].split(' — FILLED')[0]} — FILLED {TS} at the actual 10:28 ET print: "
                 f"long {sh} sh @ {px} = ${usd:,} ≈ {usd/NAV*100:.1f}% NAV. 6% diversified basket (1 of 7). "
                 f"Outright stock (Yahoo option mids unreliable). 20-30-30-20 long ladder (TP +4/8/12/16%, CL -3/6/9/12%).")
    mk = m.get(p["id"])
    if mk:
        mk["mark"] = px
        for k in ("sess_hi", "sess_lo", "sess_open", "run_hi", "run_lo"):
            mk[k] = px
        mk["sess_date"] = TODAY
    append_order(ts=TS, id=p["id"], sym=p["sym"], action="open", side="Long", qty=sh, unit="sh",
                 px=px, kind="equity", detail=f"FILLED @ 10:28 ET print · long {sh} sh @ {px} · 6% NAV (basket 1 of 7, stock)",
                 usd=usd, realized=None, status="filled")
    print(f"{tk:6}{old:>9.2f}{px:>9.2f}{sh:>6}{usd:>9,}")

json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
json.dump(m, open(MK, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"\nRe-filled 7 longs at the 10:28 ET print, blotter rewritten ({TS}).")
