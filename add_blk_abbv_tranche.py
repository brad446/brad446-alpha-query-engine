# Add one equal tranche of the BLK + ABBV option spreads (AQI-ES-2026-BLK-01 / ABBV-01).
# Called at 9:58 / 10:28 / 10:58 with tranche number 1/2/3. Accumulates into one position
# each; indicative marks (reconcile fills to the desk). Guards against double-adds.
import json, sys
from datetime import datetime
from order_log import append_order
n=int(sys.argv[1]) if len(sys.argv)>1 else 1
TS=datetime.now().strftime("%Y-%m-%d %H:%M"); TODAY=datetime.now().strftime("%Y-%m-%d")
POS=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos=json.load(open(POS,encoding="utf-8")); mk=json.load(open(MKF,encoding="utf-8"))

TRADES=[
 dict(id="blk_callspread", per=4, entry=42.50, pk="debit", struct="call_spread",
      long_strike=1180.0, short_strike=1320.0, side="Long", ticker="BLK",
      sym="BLK 20Nov 1180/1320 call spread (5%)",
      base=("AQI-ES-2026-BLK-01 'The Fourth Approach'. LONG 20-Nov-26 1180/1320 call spread @ ~42.50 debit "
            "(5% of $1mm = 12 spreads over 3 tranches). Breakeven ~1222.50 (+4.4%); target 1309 (median +11.8%); "
            "max value 140. Bullish ATH re-approach (pass cohort: 65d MA rising + ROC65 +11.2%). INVALIDATION: "
            "65d MA slope turns negative (21-sess) [primary kill]; ROC(65) < +8%; close < 1089 (-7%); time stop "
            "2026-11-20. Manual-mark; RE-PRICE the debit at the desk (last-trade marks, thin OI).")),
 dict(id="abbv_callspread", per=11, entry=5.65, pk="credit", struct="bear_call_spread",
      short_strike=275.0, long_strike=295.0, side="Short", ticker="ABBV",
      sym="ABBV 20Nov 275/295 call spread short (5%)",
      base=("AQI-ES-2026-ABBV-01 'Ten Taps at the Top'. SHORT 20-Nov-26 275/295 call spread @ ~5.65 credit "
            "(5% of $1mm = 33 spreads over 3 tranches). Max loss 14.35/spread; win 81%; EV +2.23. Sell the upside "
            "the 10th-tap cohort is unlikely to pay (finishes >275 only 23%, >295 12%). MGMT: cover at 70% of max "
            "credit; close on 2 consecutive closes > 267.47 on expanding range; check early-assignment into the "
            "10/15 ex-div ($1.73); expiry 2026-11-20. Manual-mark; RE-DERIVE the credit vs live markets.")),
]
for t in TRADES:
    p=next((x for x in pos if x.get("id")==t["id"]),None)
    if p is None:
        p=dict(id=t["id"], sym=t["sym"], side=t["side"], ticker=t["ticker"], structure=t["struct"],
               contracts=0, mult=100, premium_kind=t["pk"], entry_prem=t["entry"],
               short_strike=t["short_strike"], long_strike=t["long_strike"], open_dt=TODAY, expiry="2026-11-20",
               status="filled", ladder_exempt=True, tp_fired=[], cl_fired=[], realized=0, tranches_done=[], note=t["base"])
        pos.append(p)
    done=p.get("tranches_done") or []
    if n in done:
        print(f"{t['id']}: tranche {n} already filled - skip"); continue
    p["contracts"]=int(p.get("contracts") or 0)+t["per"]; done.append(n); p["tranches_done"]=done
    p["note"]=t["base"]+f" | Tranches filled: {sorted(done)} of 3 = {p['contracts']} spreads @ ~{t['entry']} (last +{t['per']} {TS})."
    mk[t["id"]]={"mark":t["entry"],"spot":t["entry"]}
    append_order(ts=TS,id=t["id"],sym=t["sym"],action="add",side=t["side"],qty=t["per"],unit="ct",px=t["entry"],
                 kind="option",detail=f"tranche {n}/3 entry",usd=round(t["entry"]*100*t["per"]),realized=0,status="filled")
    print(f"{t['id']}: tranche {n}/3 +{t['per']} @ {t['entry']} -> {p['contracts']} spreads total")
json.dump(pos,open(POS,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump(mk,open(MKF,"w",encoding="utf-8"),indent=1)
