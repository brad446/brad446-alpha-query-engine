# Stage the 7-idea diversified basket (6% NAV each) as PENDING working orders for the next open.
# Bull call spreads (debit) for the directional-magnitude names; bull put spreads (credit) for the
# low-vol high-prob names. Strikes off today's Sep18 chain (Yahoo stopgap) — re-struck at the open.
import sys, json
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from order_log import append_order
NAV = 500000; TGT = 0.06 * NAV; EXP = "2026-09-18"; DT = "2026-08-12"; TS = "2026-08-12 09:32"
POS = "web/data/option_positions.json"

def leg(df, k):
    r = df.iloc[(df["strike"] - k).abs().argmin()]
    b, a = float(r["bid"]), float(r["ask"])
    mid = round((b + a) / 2, 2) if a > 0 else round(float(r["lastPrice"]), 2)
    return float(r["strike"]), mid

def spot(t):
    h = yf.Ticker(t).history(period="1d"); return round(float(h["Close"].iloc[-1]), 2)

TRADES = [
 ("anet_bcs", "ANET", "call_spread",     0.00, 0.12, "Tech · bullish outside-reversal (78% odds / +5.3%)"),
 ("vrtx_bcs", "VRTX", "call_spread",     0.00, 0.09, "Healthcare · fresh bullish reversal (STORM 3.7)"),
 ("wmt_bcs",  "WMT",  "call_spread",     0.00, 0.09, "Consumer · 21d momentum alignment (+3.75%)"),
 ("cop_bcs",  "COP",  "call_spread",     0.00, 0.10, "Energy · 21d-high breakout"),
 ("cme_bcs",  "CME",  "call_spread",     0.00, 0.10, "Financials · bullish weekly reversal"),
 ("nee_bps",  "NEE",  "bull_put_spread", -0.03, -0.10, "Utility · decile oversold bounce (70% / n128)"),
 ("pg_bps",   "PG",   "bull_put_spread", -0.03, -0.09, "Staples · 21d alignment cross"),
]
new = []
print(f"{'NAME':16}{'STRUCT':16}{'STRIKES':14}{'NET':>7}{'CT':>4}{'6%$':>9}  BE")
for pid, tk, struct, aa, bb, note in TRADES:
    s = spot(tk); ch = yf.Ticker(tk).option_chain(EXP)
    if struct == "call_spread":
        lk, lm = leg(ch.calls, s * (1 + aa)); hk, hm = leg(ch.calls, s * (1 + bb))
        deb = round(lm - hm, 2); ct = max(1, round(TGT / (deb * 100))); usd = round(deb * 100 * ct); be = lk + deb
        p = {"id": pid, "sym": f"{tk} Sep18 {lk:.0f}/{hk:.0f} call spread · {note.split(' · ')[0]}", "side": "Long",
             "ticker": tk, "expiry": EXP, "structure": "call_spread", "long_strike": lk, "short_strike": hk,
             "contracts": ct, "mult": 100, "premium_kind": "debit", "entry_prem": deb, "open_dt": DT, "status": "pending",
             "orig_qty": ct, "tp_fired": [], "cl_fired": [],
             "note": f"{note} — {ct}x Sep18 {lk:.0f}/{hk:.0f} bull call spread @ ${deb} debit = ${usd:,} ≈ {usd/NAV*100:.1f}% NAV; breakeven {be:.0f} (+{be/s-1:.1%}), max val ${(hk-lk)*100*ct:,} at ≥{hk:.0f}. STAGED for the {DT} open (strikes/debit re-struck at the open). 20-30-30-20 laddered on spread value."}
        print(f"{tk:16}{'call spread':16}{f'{lk:.0f}/{hk:.0f}':14}{'$'+str(deb):>7}{ct:>4}{usd:>9,}  {be:.0f}")
    else:
        sk, sm = leg(ch.puts, s * (1 + aa)); lk, lm = leg(ch.puts, s * (1 + bb))
        cr = round(sm - lm, 2); width = sk - lk; risk = width - cr; ct = max(1, round(TGT / (risk * 100))); be = sk - cr
        p = {"id": pid, "sym": f"{tk} Sep18 {sk:.0f}/{lk:.0f} bull put spread · {note.split(' · ')[0]}", "side": "Short",
             "ticker": tk, "expiry": EXP, "structure": "bull_put_spread", "short_strike": sk, "long_strike": lk,
             "contracts": ct, "mult": 100, "premium_kind": "credit", "entry_prem": cr, "open_dt": DT, "status": "pending",
             "orig_qty": ct, "tp_fired": [], "cl_fired": [],
             "note": f"{note} — {ct}x Sep18 {sk:.0f}/{lk:.0f} bull put spread CREDIT @ ${cr} = ${cr*100*ct:,} collected; max risk ${risk*100*ct:,} ≈ {risk*100*ct/NAV*100:.1f}% NAV; wins if {tk} > {sk:.0f} ({sk/s-1:+.1%}), breakeven {be:.0f}. STAGED for the {DT} open. 20-30-30-20 laddered on spread value."}
        print(f"{tk:16}{'bull put spr':16}{f'{sk:.0f}/{lk:.0f}':14}{'$'+str(cr):>7}{ct:>4}{round(risk*100*ct):>9,}  {be:.0f}")
    new.append(p)

allp = json.load(open(POS, encoding="utf-8")); have = {x["id"] for x in allp}
add = [p for p in new if p["id"] not in have]; allp.extend(add)
json.dump(allp, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for p in add:
    ct = p["contracts"]; unit = "ct"
    append_order(ts=TS, id=p["id"], sym=p["sym"], action="open", side=p["side"], qty=ct, unit=unit, px=p["entry_prem"],
                 kind="options", detail=f"WORKING · staged for {DT} open · {p['structure']} · 6% NAV",
                 usd=round(p["entry_prem"] * 100 * ct), realized=None, status="pending")
print(f"\nStaged {len(add)} pending positions for the {DT} open.")
