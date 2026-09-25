# Put three AQI Event-Study notes into production ($1mm risk budget).
#  1) SPYEWC-01  short SPY / long EWC dollar-neutral (5%/leg) — FILLED now
#  2) CL-02      short CLZ26 / long CLZ27 calendar (5%, ~$50k risk) — PENDING trigger (first weekly close < 10.79)
#  3) SA40-01    short 105000 / long 100000 Sep-26 ALSI put spread (7% max-loss, ~28 spreads) — FILLED now
import json
from datetime import datetime
from order_log import append_order

TODAY=datetime.now().strftime("%Y-%m-%d"); TS=datetime.now().strftime("%Y-%m-%d %H:%M")
POS=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
MKF=r"C:/Users/bsul/Documents/weighted_ad/web/data/option_marks.json"
pos=json.load(open(POS,encoding="utf-8")); mk=json.load(open(MKF,encoding="utf-8"))
have={p.get("id") for p in pos}

SPY,EWC=765.72,62.36                 # 21 Aug basis, ratio 12.279
USDZAR=16.10; PT=10/USDZAR           # SA40 R10/pt in USD = 0.621
added=[]

def add(p):
    if p["id"] in have: print(f"  {p['id']} exists - skip"); return
    pos.append(p); added.append(p["id"])

# ── 1) SPY/EWC ratio short — two equity legs, dollar-neutral $50k each ─────────
ewc_sh=round(50000/EWC); spy_sh=round(50000/SPY)
_pair_note=("SPY/EWC ratio SHORT (short the ratio) — AQI-ES-2026-SPYEWC-01. Entry ref 12.279 (21 Aug wkly close). "
            "STOP: weekly close of the ratio above the 65w MA (12.81 now, re-mark each Fri). TARGET 11.82 (23 Mar low). "
            "TIME EXIT Fri 2026-11-20 (unconditional). ADD to 5%/leg on a weekly close < 12.20. Cut to half if 65w MA slope "
            "flattens above -1%/13w. Dollar-neutral, ladder-exempt (weekly-close managed, not 20-30-30-20).")
add(dict(id="spyewc_ewc_long", sym="EWC long \u00b7 SPY/EWC ratio short (5%)", side="Long", ticker="EWC",
         structure="long_equity", shares=ewc_sh, mult=1, premium_kind="debit", entry_prem=EWC,
         open_dt=TODAY, status="filled", ladder_exempt=True, tp_fired=[], cl_fired=[], realized=0,
         note="LONG leg. "+_pair_note))
add(dict(id="spyewc_spy_short", sym="SPY short \u00b7 SPY/EWC ratio short (5%)", side="Short", ticker="SPY",
         structure="short_index", shares=spy_sh, mult=1, premium_kind="debit", entry_prem=SPY,
         open_dt=TODAY, status="filled", ladder_exempt=True, tp_fired=[], cl_fired=[], realized=0,
         note="SHORT leg. "+_pair_note))
mk["spyewc_ewc_long"]={"mark":EWC,"spot":EWC}; mk["spyewc_spy_short"]={"mark":SPY,"spot":SPY}

# ── 2) CL Dec26/Dec27 calendar — PENDING the trigger (first weekly close < 10.79) ─
cl_target=round(50000/((11.75-10.79)*1000))   # 5% risk-to-stop -> ~52 spreads, firmed at trigger
add(dict(id="clz26_z27_cal", sym="CLZ26/CLZ27 calendar SHORT (5%) \u00b7 PENDING trigger", side="Short",
         ticker="CLZ26-CLZ27", structure="short_index", shares=0, target_shares=cl_target, orig_qty=cl_target,
         mult=1000, premium_kind="debit", entry_prem=10.79, open_dt=TODAY, status="pending", pending=True,
         ladder_exempt=True, tp_fired=[], cl_fired=[], realized=0,
         note=(f"WORKING ORDER — AQI-ES-2026-CL-02 'Fourth Thrust, Three Reversals'. TRIGGER: short {cl_target} "
               "CLZ26/CLZ27 calendars on the FIRST WEEKLY CLOSE < 10.79 (Fri 8/21 closed AT 10.79 = event bar; the 10.58 "
               "Globex tick does NOT count). Entry ~10.50-10.70. STOP weekly close > 11.75. TARGET 8.00 (full give-back of "
               "the +2.82 thrust). TIME STOP 4 weeks from entry (exit if still > 9.50). TAIL HEDGE: buy a Z26 upside call. "
               "Size 5% of $1mm risk budget (~$50k to the stop). If THIS week closes ABOVE 10.79 the analog breaks - cancel, "
               "wait for the next new-high thrust. Ladder-exempt.")))

# ── 3) SA40 Sep-26 ALSI 105000/100000 put credit spread — FILLED (JSE access) ─────
sa_ct=round(70000/((5000-1000)*PT))   # 7% of $1mm at max loss -> ~28 spreads
credit=1000                            # index points per spread (floor 800)
add(dict(id="sa40_alsi_putspread", sym=f"SA40 Sep26 105000/100000 put spread \u00d7{sa_ct} (7%)", side="Short",
         ticker="ALSI-SA40", structure="bull_put_spread", contracts=sa_ct, short_strike=105000.0, long_strike=100000.0,
         mult=round(PT,3), premium_kind="credit", entry_prem=credit, open_dt=TODAY, expiry="2026-09-17",
         status="filled", ladder_exempt=True, tp_fired=[], cl_fired=[], realized=0,
         note=(f"AQI-ES-2026-SA40-01 'Quieter, Not Higher'. SOLD {sa_ct} Sep-26 ALSI (FTSE/JSE Top 40) 105,000/100,000 put "
               f"spreads @ {credit} pts credit (floor 800; width 5000). R10/pt = ${PT:.3f}. Credit ~${credit*PT*sa_ct:,.0f}; "
               f"max loss ~${(5000-1000)*PT*sa_ct:,.0f} (=7% of $1mm). Expiry Thu 2026-09-17 (25d). THESIS: sell the tail "
               "compression (fwd 4wk realized ~10% vs implied mid-15s), not the breakout. TRIPWIRES: (1) wkly close < 105,000 "
               "-> close; (2) wkly close < 101,222 base floor -> thesis dead, full exit; (3) SAVI > 20 -> halve; (4) FOMC 16 Sep "
               "-> cover 15 Sep if spread <=200 pts; (5) SARB 23 Sep -> don't roll across; (7) gold < $4,300 -> check metals-only "
               "breadth. Manual-mark (JSE not in the yfinance feed). Ladder-exempt.")))
mk["sa40_alsi_putspread"]={"mark":credit,"spot":credit}   # credit-basis mark; P&L 0 at entry

json.dump(pos,open(POS,"w",encoding="utf-8"),ensure_ascii=False,indent=1)
json.dump(mk,open(MKF,"w",encoding="utf-8"),indent=1)

append_order(ts=TS,id="spyewc_ewc_long",sym="EWC long",action="add",side="Long",qty=ewc_sh,unit="sh",px=EWC,kind="equity",detail="SPY/EWC ratio short - long EWC leg (5%)",usd=round(EWC*ewc_sh),realized=0,status="filled")
append_order(ts=TS,id="spyewc_spy_short",sym="SPY short",action="add",side="Short",qty=spy_sh,unit="sh",px=SPY,kind="equity",detail="SPY/EWC ratio short - short SPY leg (5%)",usd=round(SPY*spy_sh),realized=0,status="filled")
append_order(ts=TS,id="clz26_z27_cal",sym="CLZ26/CLZ27",action="stage",side="Short",qty=cl_target,unit="ct",px=10.79,kind="futures",detail="CL calendar short - PENDING first weekly close < 10.79",usd=0,realized=0,status="pending")
append_order(ts=TS,id="sa40_alsi_putspread",sym="SA40 105000/100000 PS",action="add",side="Short",qty=sa_ct,unit="ct",px=credit,kind="option",detail="SA40 Sep-26 put credit spread (7%)",usd=round(credit*PT*sa_ct),realized=0,status="filled")

print(f"Booked: SPY/EWC (short {spy_sh} SPY / long {ewc_sh} EWC) FILLED; "
      f"CL calendar PENDING (target {cl_target} on wkly close < 10.79); "
      f"SA40 {sa_ct} put spreads FILLED (~${credit*PT*sa_ct:,.0f} credit).")
print("Added ids:", added)
