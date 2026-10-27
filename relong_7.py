# Remove the 7 option-spread fills (Yahoo mids unreliable) and replace each with outright LONG STOCK
# at the 10:28 print, 6% NAV each. Stock marks are reliable → the 20-30-30-20 ladder runs normally.
import sys, json
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from order_log import append_order
NAV = 500000; TGT = 0.06 * NAV; TS = "2026-08-12 10:28"; DT = "2026-08-12"
POS, MK, LOG = "web/data/option_positions.json", "web/data/option_marks.json", "web/data/order_log.json"
OLD = {"anet_bcs", "vrtx_bcs", "wmt_bcs", "cop_bcs", "cme_bcs", "nee_bps", "pg_bps"}
CONID = {"ANET": 740948854, "CME": 45127739}
LONGS = [
 ("anet_long", "ANET", "Tech · bullish outside-reversal (78% / +5.3%)"),
 ("vrtx_long", "VRTX", "Healthcare · fresh bullish reversal (STORM 3.7)"),
 ("wmt_long",  "WMT",  "Consumer · 21d momentum alignment (+3.75%)"),
 ("cop_long",  "COP",  "Energy · 21d-high breakout"),
 ("cme_long",  "CME",  "Financials · bullish weekly reversal"),
 ("nee_long",  "NEE",  "Utility · decile oversold bounce (70% / n128)"),
 ("pg_long",   "PG",   "Staples · 21d alignment cross"),
]
P = [p for p in json.load(open(POS, encoding="utf-8")) if p["id"] not in OLD]
m = json.load(open(MK, encoding="utf-8")); [m.pop(i, None) for i in OLD]
o = [r for r in json.load(open(LOG, encoding="utf-8")) if r.get("id") not in OLD]
json.dump(o, open(LOG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)   # blotter minus the spread fills

new = []
print(f"{'NAME':6}{'FILL':>9}{'SH':>6}{'$@6%':>9}")
for pid, tk, note in LONGS:
    px = round(float(yf.Ticker(tk).history(period="1d")["Close"].iloc[-1]), 2)
    sh = round(TGT / px); usd = round(sh * px)
    p = {"id": pid, "sym": f"{tk} · long stock (6% basket)", "side": "Long", "ticker": tk,
         "structure": "long_equity", "shares": sh, "mult": 1, "premium_kind": "debit", "entry_prem": px,
         "open_dt": DT, "status": "filled", "orig_qty": sh, "tp_fired": [], "cl_fired": [],
         "note": f"{note} — FILLED {TS}: long {sh} sh @ {px} = ${usd:,} ≈ {usd/NAV*100:.1f}% NAV. 6% diversified basket (1 of 7). Switched from the option spread to OUTRIGHT STOCK — Yahoo option mids unreliable. 20-30-30-20 directional-long ladder (TP +4/8/12/16%, CL -3/6/9/12%)."}
    if tk in CONID: p["ibkr_conid"] = CONID[tk]
    new.append(p); print(f"{tk:6}{px:>9}{sh:>6}{usd:>9,}")

P += new
json.dump(P, open(POS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for p in new:
    append_order(ts=TS, id=p["id"], sym=p["sym"], action="open", side="Long", qty=p["shares"], unit="sh",
                 px=p["entry_prem"], kind="equity", detail=f"FILLED @ 10:28 · long {p['shares']} sh @ {p['entry_prem']} · 6% NAV (basket 1 of 7, stock not spread)",
                 usd=round(p["shares"] * p["entry_prem"]), realized=None, status="filled")
print(f"\nRemoved {len(OLD)} spreads · created {len(new)} long-stock positions at {TS}.")
