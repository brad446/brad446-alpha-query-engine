"""stretch_book.py — MA-Stretch mean-reversion screen over the CURRENT BOOK.

Thesis (Brad, 2026-09-12): an "event" that pushes a held name to a 95th-percentile extreme on
MULTIPLE moving averages is a clean mean-reversion setup. For every underlying we hold, compute the
distance from the 21/65/200-day SMAs, rank each distance's ABSOLUTE size against its own history, and
flag names where >=2 of the 3 are at the >=95th percentile (a genuine stretch event). Direction = the
sign of the stretch: stretched HIGH -> fade/short (revert down); stretched LOW -> long/bounce.

Writes web/data/stretch_book.json. Run in the mark chain (reads the live book).
  python stretch_book.py
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

D = Path(__file__).resolve().parent / "web" / "data"
MAS = [21, 65, 200]
EXTREME = 95.0               # "extreme" tier
BUILD = 90.0                 # "building" tier (developing setup)
NEED = 2                     # >= NEED of the 3 MAs on the SAME side
ZLOOK = 756                  # ~3y rolling window for the stretch percentile (house convention)

op = json.loads((D / "option_positions.json").read_text(encoding="utf-8"))
# underlying tickers we actually hold (dedupe); skip closed/pending and non-ticker composites
held = {}
for p in op:
    if p.get("closed") or p.get("pending"):
        continue
    tk = (p.get("ticker") or "").strip()
    if not tk or "/" in tk:
        continue
    held.setdefault(tk.upper(), []).append(p.get("side", "Long"))
tickers = sorted(held)
print(f"stretch_book: {len(tickers)} held underlyings -> {', '.join(tickers)}")

raw = yf.download(tickers, start="2015-01-01", auto_adjust=True, progress=False, threads=True)["Close"]
if isinstance(raw, pd.Series):
    raw = raw.to_frame(tickers[0])

rows = []; diag = []
for tk in tickers:
    if tk not in raw.columns:
        print(f"  {tk}: no data"); continue
    c = raw[tk].dropna()
    if len(c) < 220:
        continue
    last = float(c.iloc[-1]); legs = []
    for m in MAS:
        sma = c.rolling(m).mean()
        dist = (c / sma - 1.0).dropna().tail(ZLOOK)            # ~3y window (house stretch basis)
        cur = float(dist.iloc[-1])
        pct = float((dist.abs() <= abs(cur)).mean() * 100)     # percentile of the ABSOLUTE stretch in-window
        legs.append({"ma": m, "dist": round(cur * 100, 1), "pct": round(pct, 1),
                     "dir": "high" if cur > 0 else "low", "warm": pct >= BUILD, "hot": pct >= EXTREME})
    diag.append((tk, max(l["pct"] for l in legs), sum(1 for l in legs if l["hot"]), legs))
    def cnt(thr, d): return sum(1 for l in legs if l["pct"] >= thr and l["dir"] == d)
    hi95, lo95, hi90, lo90 = cnt(EXTREME, "high"), cnt(EXTREME, "low"), cnt(BUILD, "high"), cnt(BUILD, "low")
    if hi95 >= NEED or lo95 >= NEED:
        tier = "extreme"; rev = "short" if hi95 >= NEED else "long"; ne = max(hi95, lo95)
    elif hi90 >= NEED or lo90 >= NEED:
        tier = "building"; rev = "short" if hi90 >= NEED else "long"; ne = max(hi90, lo90)
    else:
        continue
    note = (f"stretched HIGH on {ne}/3 MAs ({tier}) -> mean-revert FADE (short / take profit)" if rev == "short"
            else f"washed-out LOW on {ne}/3 MAs ({tier}) -> mean-revert BOUNCE (long / add)")
    sides = held[tk]; pos_side = "Long" if sides.count("Long") >= sides.count("Short") else "Short"
    rows.append({"sym": tk, "held": pos_side, "revert": rev, "tier": tier, "n_extreme": ne,
                 "last": round(last, 2), "legs": legs, "note": note,
                 "align": "confirms the position" if (rev == pos_side.lower()) else "against the position (manage / take profit)"})

rows.sort(key=lambda r: (0 if r["tier"] == "extreme" else 1, -r["n_extreme"], -max(l["pct"] for l in r["legs"])))
# watch list: held names not flagged but with a single MA already at the extreme (approaching 2/3)
_flagged = {r["sym"] for r in rows}
watch = [{"sym": tk, "top": round(mx, 1),
          "legs": [{"ma": l["ma"], "dist": l["dist"], "pct": l["pct"], "dir": l["dir"]} for l in legs]}
         for tk, mx, ne, legs in diag if tk not in _flagged and mx >= EXTREME][:6]
(D / "stretch_book.json").write_text(json.dumps({"asof": str(raw.index[-1].date()), "mas": MAS,
    "extreme": EXTREME, "build": BUILD, "need": NEED, "ideas": rows, "watch": watch}, ensure_ascii=False, indent=1), encoding="utf-8")

n_ext = sum(1 for r in rows if r["tier"] == "extreme")
print(f"\n{len(rows)} book stretch ideas ({n_ext} extreme / {len(rows)-n_ext} building), >={NEED}/3 MAs:")
for r in rows:
    ml = "  ".join(f"{l['ma']}d {l['dist']:+.1f}%({l['pct']:.0f}p{'*' if l['hot'] else '~' if l['warm'] else ''})" for l in r["legs"])
    print(f"  [{r['tier'][:4]}] {r['sym']:6} held {r['held']:5} -> {r['revert'].upper():5} | {ml} | {r['align']}")

print("\nDiagnostic — every held name by its most-stretched MA (top 15):")
diag.sort(key=lambda x: (-x[2], -x[1]))
for tk, mx, ne, legs in diag[:15]:
    ml = "  ".join(f"{l['ma']}d {l['pct']:.0f}p" for l in legs)
    print(f"  {tk:6} max {mx:.0f}p · {ne} extreme · {ml}")
