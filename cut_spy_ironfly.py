# AQI Trading — one-shot: trim the SPY iron fly by CUT contracts at the open.
# Run AFTER remark_options.py (so option_marks holds the fresh open mark), BEFORE live_protocol.py.
# Books realized on the closed contracts at the open mark (credit spread: sold − buyback),
# reduces the spec contract count, and resizes/annotates. live_protocol folds realized into P&L.
import json
from datetime import datetime
from order_log import append_order
REPO = r"C:/Users/bsul/Documents/weighted_ad"
D = REPO + "/web/data/"
CUT = 5  # contracts to close

mk = json.load(open(D + "option_marks.json", encoding="utf-8"))["spy_ironfly"]
entry = float(mk["entry"]); mark = float(mk["mark"])
sp = json.load(open(D + "option_positions.json", encoding="utf-8"))
pl = json.load(open(REPO + "/production_list.json", encoding="utf-8"))
nav = float(pl.get("nav", 500000))

for x in sp:
    if x["id"] != "spy_ironfly":
        continue
    old = int(x["contracts"]); new = old - CUT
    if new < 1:
        print(f"ABORT: cut {CUT} would leave {new} contracts"); break
    rlz_add = round((entry - mark) * 100 * CUT)           # credit close: (sold − buyback) × mult × closed
    wing = float(x["call_wing"]) - float(x["short_strike"])
    maxrisk = (wing - entry) * 100 * new
    tail_pct = maxrisk / nav * 100
    x["contracts"] = new
    x["realized"] = round(float(x.get("realized", 0))) + rlz_add
    x["note"] = (f"{new}× Aug21 iron fly (sell 747 straddle + buy 710p/784c). RISK-TRIM 2026-08-04: "
                 f"closed {CUT} of {old} contracts at the open (fly mark {mark:.2f} vs {entry:.2f} credit → "
                 f"realized {rlz_add:+,}) as SPY broke UP out of the 747 fade zone; defined-risk tail cut "
                 f"~5.1% → ~{tail_pct:.1f}% NAV. Remaining {new}× net credit {entry:.2f}, max risk "
                 f"{wing-entry:.2f}/side = ${maxrisk:,.0f}. Wins if SPY pins ~747 by Aug21; breakevens "
                 f"~{747-entry:.0f}/{747+entry:.0f}. DEFINED risk, short premium.")
    m = pl["positions"].get("spy_ironfly", {})
    m["size"] = f"{tail_pct:.1f}%"
    m["note"] = (f"SPY SHORT-VOL month-end fade — TRIMMED {CUT}→{new} contracts at the Aug-4 open "
                 f"(realized {rlz_add:+,}) as SPY broke up out of the fade zone; defined-risk tail ~{tail_pct:.1f}% NAV. "
                 f"Wins if SPY pins ~747 by Aug21; breakevens ~{747-entry:.0f}/{747+entry:.0f}.")
    pl["positions"]["spy_ironfly"] = m
    append_order(ts=datetime.now().strftime("%Y-%m-%d %H:%M"), id="spy_ironfly", sym="SPY Aug21 iron fly",
                 action="trim", side="Short", qty=CUT, unit="ct", px=mark, kind="options",
                 detail=f"risk trim · closed {CUT} of {old} ct @ {mark:.2f} → {new}× (tail {tail_pct:.1f}% NAV)",
                 usd=round(mark * 100 * CUT), realized=rlz_add, status="trimmed")
    print(f"spy_ironfly {old}→{new} contracts · realized {rlz_add:+,} at mark {mark} (entry {entry}) · tail ${maxrisk:,.0f} ({tail_pct:.1f}% NAV)")
    break

json.dump(sp, open(D + "option_positions.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
pl["updated"] = "2026-08-04T09:35"
json.dump(pl, open(REPO + "/production_list.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
