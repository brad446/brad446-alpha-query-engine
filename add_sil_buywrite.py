# Add the SIL buy-write at ~9:50 — AQI-ES-2026-SIL-01 "The Bleed Comes Later".
# Buy 900 SIL + sell 9 Sep-18 '26 110 calls @ ~2.80. Tracked as covered stock at the
# NET BASIS (S - call premium); the short-call cap/stop live in the note.
import json
from datetime import datetime
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from order_log import append_order

TS=datetime.now().strftime("%Y-%m-%d %H:%M"); TODAY=datetime.now().strftime("%Y-%m-%d")
POS=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
SH=900; CALLS=9; CALL_PREM=2.80; STRIKE=110; STOP=88.50

pos=json.load(open(POS,encoding="utf-8")); mk=json.load(open(MKF,encoding="utf-8"))
if any(x.get("id")=="sil_buywrite" for x in pos):
    print("sil_buywrite already exists - skip."); raise SystemExit(0)

S=round(float(yf.Ticker("SIL").history(period="1d")["Close"].iloc[-1]),2)   # ~9:50 print
basis=round(S-CALL_PREM,2)
credit=round(CALL_PREM*100*CALLS)                                           # premium collected
cap_px=STRIKE+CALL_PREM
note=(f"AQI-ES-2026-SIL-01 buy-write. BOUGHT {SH} SIL @ {S} + SOLD {CALLS} Sep-18'26 {STRIKE:.0f} calls @ {CALL_PREM} "
      f"= ${credit:,} credit. NET BASIS {basis} (cushion ~2.8%). CAP {STRIKE:.0f}+{CALL_PREM} = +12.2%. "
      f"STOP: weekly close < {STOP} (the 3 Aug thrust close, ~-9.5% from basis) -> exit stock, cover call for pennies. "
      "RUN-OVER: if SIL trades > 110 pre-expiry (launch path) do NOT roll up mid-month; accept assignment or buy back the "
      "call in the final week only to re-establish uncapped for the second leg. EXPIRY 9/18 tree: >108 don't rewrite; "
      "88.50-108 rewrite Oct same ~0.30 delta; <88.50 stopped. TRIPWIRES: SLV non-confirm -> tighten stop to 92; IV<45% "
      "with spot flat -> let Sep expire, skip Oct; 2 wkly closes in 92-100 through 9/11 -> stop to basis 97.75. "
      "Size 900sh/9calls ~9% of $1mm, long-equity off the 9.5% stop (not Kelly). Manual-mark near expiry for call value. "
      "Ladder-exempt.")
pos.append(dict(id="sil_buywrite", sym=f"SIL buy-write \u00b7 long {SH} + short {CALLS} Sep {STRIKE:.0f}C (9%)", side="Long",
                ticker="SIL", structure="long_equity", shares=SH, mult=1, premium_kind="debit", entry_prem=basis,
                open_dt=TODAY, status="filled", ladder_exempt=True, tp_fired=[], cl_fired=[], realized=0, note=note))
mk["sil_buywrite"]={"mark":S,"spot":S}      # stock-leg mark; opening P&L = the +credit vs net basis

json.dump(pos,open(POS,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump(mk,open(MKF,"w",encoding="utf-8"),indent=1)
append_order(ts=TS,id="sil_buywrite",sym="SIL buy-write",action="add",side="Long",qty=SH,unit="sh",px=S,kind="equity",
             detail=f"buy-write: long {SH} SIL @ {S} + short {CALLS} Sep {STRIKE:.0f}C @ {CALL_PREM} (net basis {basis})",
             usd=round(S*SH),realized=0,status="filled")
print(f"SIL buy-write added: long {SH} SIL @ {S} + short {CALLS} Sep {STRIKE:.0f}C @ {CALL_PREM} = ${credit:,} credit; net basis {basis}.")
