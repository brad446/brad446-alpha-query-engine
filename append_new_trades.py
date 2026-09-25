# Stage the 4 new board trades into the book: positions (+ ladder state) + blotter opens.
# Struck off the 2026-08-05 close at the live Sep18 mids (Yahoo stopgap; IBKR option feed down).
import sys, json
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from order_log import append_order
D = r"C:/Users/bsul/Documents/weighted_ad/web/data/option_positions.json"
TS = "2026-08-05 16:20"; DT = "2026-08-05"

new = [
 {"id":"nvda_callspread","sym":"NVDA Sep18 220/245 call spread · momentum breakout (21d high)","side":"Long","ticker":"NVDA",
  "expiry":"2026-09-18","structure":"call_spread","long_strike":220.0,"short_strike":245.0,"contracts":33,"mult":100,
  "premium_kind":"debit","entry_prem":8.40,"open_dt":DT,"status":"filled","ibkr_conid":4815747,
  "note":"NVDA board #1 (score 6.01) — 33× Sep18 220/245 bull call spread (L 220c 12.68 / S 245c 4.28 = $8.40 debit/ct, $27,720 = 5.5% NAV); breakeven 228.40 (+4.2%), max value $25 = $82,500 at >=245 (+11.8%), R:R ~2.0:1, struck off the Aug-5 close (spot 219.22). Basis: 21d-high breakout, n149, +5.6% median / 65% win at 21d — the board's dominant read. MOMENTUM (not fade) + adds tech beta to a tech-heavy book, so DEFINED-RISK only. WARNING: NVDA earnings ~late Aug fall INSIDE the window — max loss capped at the $27,720 debit through the event. 20-30-30-20 laddered on net spread value.",
  "orig_qty":33,"tp_fired":[],"cl_fired":[]},
 {"id":"spgi_bullput","sym":"SPGI Sep18 400/380 bull put spread · oversold bounce (decile)","side":"Short","ticker":"SPGI",
  "expiry":"2026-09-18","structure":"bull_put_spread","short_strike":400.0,"long_strike":380.0,"contracts":16,"mult":100,
  "premium_kind":"credit","entry_prem":6.15,"open_dt":DT,"status":"filled","ibkr_conid":229629397,
  "note":"SPGI board oversold bounce (score 2.38) — 16× Sep18 400/380 bull put spread CREDIT (S 400p 12.30 / L 380p 6.15 = $6.15 credit/ct, $9,840 collected; max risk 13.85/side = $22,160 = 4.4% NAV); wins if SPGI > 400 (-2.4%) at expiry, breakeven 393.85 (-3.9%), struck off the Aug-5 close (spot 410.03). Basis: -4.6% decile-oversold flush in Financials/ratings, n119, +3.3% median / 66% win. DIVERSIFIER (non-tech), sell premium on a high-prob bounce, defined risk. 20-30-30-20 laddered on net spread value.",
  "orig_qty":16,"tp_fired":[],"cl_fired":[]},
 {"id":"lin_bullput","sym":"LIN Sep18 470/445 bull put spread · oversold bounce (decile)","side":"Short","ticker":"LIN",
  "expiry":"2026-09-18","structure":"bull_put_spread","short_strike":470.0,"long_strike":445.0,"contracts":10,"mult":100,
  "premium_kind":"credit","entry_prem":4.20,"open_dt":DT,"status":"filled","ibkr_conid":617155599,
  "note":"LIN board oversold bounce (score 2.12) — 10× Sep18 470/445 bull put spread CREDIT (S 470p 6.75 / L 445p 2.55 = $4.20 credit/ct, $4,200 collected; max risk 20.80/side = $20,800 = 4.2% NAV); wins if LIN > 470 (-4.3%) at expiry, breakeven 465.80 (-5.1%), struck off the Aug-5 close (spot 491.05). Basis: -3.6% decile-oversold in Materials/industrial-gas — the board's LARGEST sample (n128), +2.4% median / 64% win, LOWEST beta. Pure DIVERSIFIER, defined risk. 20-30-30-20 laddered on net spread value.",
  "orig_qty":10,"tp_fired":[],"cl_fired":[]},
 {"id":"cme_stock","sym":"CME · buy-write core (long stock)","side":"Long","ticker":"CME",
  "structure":"long_equity","shares":100,"mult":1,"premium_kind":"debit","entry_prem":264.78,"open_dt":DT,"status":"filled",
  "ibkr_conid":45127739,
  "note":"CME BUY-WRITE — long 100 sh @ 264.78 (5.3% NAV) + short 1x Sep18 280 call. Board score 2.21 · bullish weekly OUTSIDE-REVERSAL, 68% win at 21d. DIVERSIFIER (exchanges/financials, non-correlated to tech & rates). 100 sh fully covers the call. Stock marked at IBKR spot. 20-30-30-20 directional-long ladder.",
  "orig_qty":100,"tp_fired":[],"cl_fired":[]},
 {"id":"cme_shortcall","sym":"CME Sep18 280 call · SHORT (overwrite)","side":"Short","ticker":"CME",
  "expiry":"2026-09-18","structure":"short_call","strike":280.0,"contracts":1,"mult":100,
  "premium_kind":"credit","entry_prem":4.30,"open_dt":DT,"status":"filled",
  "note":"CME covered-call overwrite — short 1x Sep18 280 call @ 4.30 (Yahoo mid). Caps the buy-write at 280 (+5.7%). Income + cap. Marked at the call value.",
  "orig_qty":1,"tp_fired":[],"cl_fired":[]},
]

pos = json.load(open(D, encoding="utf-8"))
have = {p["id"] for p in pos}
added = [p for p in new if p["id"] not in have]
pos.extend(added)
json.dump(pos, open(D, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"Added {len(added)} positions: {[p['id'] for p in added]}")

# blotter opens
orders = [
 ("nvda_callspread","NVDA Sep18 220/245 call spread","open","Long",33,"ct",8.40,"options","opened 33ct @ 8.40 debit · 220/245 call spread",27720),
 ("spgi_bullput","SPGI Sep18 400/380 bull put spread","open","Short",16,"ct",6.15,"options","opened 16ct @ 6.15 credit · 400/380 bull put spread",9840),
 ("lin_bullput","LIN Sep18 470/445 bull put spread","open","Short",10,"ct",4.20,"options","opened 10ct @ 4.20 credit · 470/445 bull put spread",4200),
 ("cme_stock","CME · buy-write core (long stock)","open","Long",100,"sh",264.78,"equity","opened 100 sh @ 264.78 · buy-write core",26478),
 ("cme_shortcall","CME Sep18 280 call · SHORT (overwrite)","strike","Short",1,"ct",4.30,"options","sold 1x Sep18 280 call @ 4.30 · overwrite (caps at 280)",430),
]
for oid,sym,act,side,qty,unit,px,kind,det,usd in orders:
    if oid in have: continue
    append_order(ts=TS,id=oid,sym=sym,action=act,side=side,qty=qty,unit=unit,px=px,kind=kind,detail=det,usd=usd,realized=None,status="filled")
print("Blotter opens logged.")
