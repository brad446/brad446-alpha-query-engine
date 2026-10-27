# Create + FILL the 7-idea basket at this morning's 10:28 prices, using the exact strikes designed last
# night. Bull call spreads (debit) + bull put spreads (credit), each sized to 6% NAV at the fill.
import sys, json
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from order_log import append_order
NAV = 500000; TGT = 0.06 * NAV; EXP = "2026-09-18"; TS = "2026-08-12 10:28"; DT = "2026-08-12"
POS = "web/data/option_positions.json"

def leg(df, k):
    r = df.iloc[(df["strike"] - k).abs().argmin()]
    b, a = float(r["bid"]), float(r["ask"])
    return float(r["strike"]), (round((b + a) / 2, 2) if a > 0 else round(float(r["lastPrice"]), 2))

# id, ticker, structure, k1, k2, note   (call: long=k1/short=k2 · put: short=k1/long=k2)
TRADES = [
 ("anet_bcs", "ANET", "call_spread", 190, 210, "Tech · bullish outside-reversal (78% / +5.3%)"),
 ("vrtx_bcs", "VRTX", "call_spread", 520, 570, "Healthcare · fresh bullish reversal (STORM 3.7)"),
 ("wmt_bcs",  "WMT",  "call_spread", 115, 125, "Consumer · 21d momentum alignment (+3.75%)"),
 ("cop_bcs",  "COP",  "call_spread", 125, 135, "Energy · 21d-high breakout"),
 ("cme_bcs",  "CME",  "call_spread", 260, 290, "Financials · bullish weekly reversal"),
 ("nee_bps",  "NEE",  "bull_put_spread", 82, 75, "Utility · decile oversold bounce (70% / n128)"),
 ("pg_bps",   "PG",   "bull_put_spread", 140, 135, "Staples · 21d alignment cross"),
]
allp = json.load(open(POS, encoding="utf-8")); have = {p["id"] for p in allp}
new = []
print(f"{'NAME':6}{'STRUCT':16}{'STRIKES':12}{'FILL':>7}{'CT':>5}{'$@6%':>9}  BE")
for pid, tk, struct, k1, k2, note in TRADES:
    if pid in have:
        print(f"{tk:6} already in book, skipped"); continue
    ch = yf.Ticker(tk).option_chain(EXP)
    if struct == "call_spread":
        lk, lm = leg(ch.calls, k1); hk, hm = leg(ch.calls, k2)
        deb = round(lm - hm, 2); ct = max(1, round(TGT / (deb * 100))); usd = round(deb * 100 * ct); be = lk + deb
        p = {"id": pid, "sym": f"{tk} Sep18 {lk:.0f}/{hk:.0f} call spread · {note.split(' · ')[0]}", "side": "Long",
             "ticker": tk, "expiry": EXP, "structure": "call_spread", "long_strike": lk, "short_strike": hk,
             "contracts": ct, "mult": 100, "premium_kind": "debit", "entry_prem": deb, "open_dt": DT, "status": "filled",
             "orig_qty": ct, "tp_fired": [], "cl_fired": [],
             "note": f"{note} — FILLED {TS}: {ct}x Sep18 {lk:.0f}/{hk:.0f} bull call spread @ ${deb} debit = ${usd:,} ≈ {usd/NAV*100:.1f}% NAV; breakeven {be:.0f} (+{be/lk-1+ (lk-be)/lk*0:.1%}), max val ${(hk-lk)*100*ct:,} at ≥{hk:.0f}. 6% diversified basket (1 of 7). 20-30-30-20 laddered on spread value."}
        print(f"{tk:6}{'call spread':16}{f'{lk:.0f}/{hk:.0f}':12}{'$'+str(deb):>7}{ct:>5}{usd:>9,}  {be:.0f}")
    else:
        sk, sm = leg(ch.puts, k1); lk, lm = leg(ch.puts, k2)
        cr = round(sm - lm, 2); width = sk - lk; risk = width - cr; ct = max(1, round(TGT / (risk * 100))); be = sk - cr
        p = {"id": pid, "sym": f"{tk} Sep18 {sk:.0f}/{lk:.0f} bull put spread · {note.split(' · ')[0]}", "side": "Short",
             "ticker": tk, "expiry": EXP, "structure": "bull_put_spread", "short_strike": sk, "long_strike": lk,
             "contracts": ct, "mult": 100, "premium_kind": "credit", "entry_prem": cr, "open_dt": DT, "status": "filled",
             "orig_qty": ct, "tp_fired": [], "cl_fired": [],
             "note": f"{note} — FILLED {TS}: {ct}x Sep18 {sk:.0f}/{lk:.0f} bull put spread CREDIT @ ${cr} = ${cr*100*ct:,} collected; max risk ${risk*100*ct:,} ≈ {risk*100*ct/NAV*100:.1f}% NAV; wins if {tk} > {sk:.0f}, breakeven {be:.0f}. 6% diversified basket (1 of 7). 20-30-30-20 laddered on spread value."}
        print(f"{tk:6}{'bull put spr':16}{f'{sk:.0f}/{lk:.0f}':12}{'$'+str(cr):>7}{ct:>5}{round(risk*100*ct):>9,}  {be:.0f}")
    new.append(p)

allp.extend(new)
json.dump(allp, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for p in new:
    append_order(ts=TS, id=p["id"], sym=p["sym"], action="open", side=p["side"], qty=p["contracts"], unit="ct",
                 px=p["entry_prem"], kind="options", detail=f"FILLED @ 10:28 · {p['structure']} · {p['contracts']}ct @ ${p['entry_prem']} · 6% NAV (basket 1 of 7)",
                 usd=round(p["entry_prem"] * 100 * p["contracts"]), realized=None, status="filled")
print(f"\nFilled {len(new)} basket positions at {TS}.")
