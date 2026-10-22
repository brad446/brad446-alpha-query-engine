"""Mark every FUTURES position (asset_class 'future' or a '=F' ticker) to the
live IBKR tape, and patch web/data/{option_marks,trading_book}.json in place.

Runs AFTER remark_options.py in the mark chain (remark skips =F so it can't
overwrite these with the yfinance continuous, which rolls to a different month).
Fails soft: if the IBKR gateway is down, it leaves the existing marks untouched
so the mark chain never breaks. yfinance is NOT a fallback here — Brad wants the
futures book on IBKR marks, period.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, sys
from pathlib import Path
from datetime import datetime

WEB = Path(__file__).parent / "web"
POS = WEB / "data" / "option_positions.json"
MK  = WEB / "data" / "option_marks.json"
BOOK = WEB / "data" / "trading_book.json"

def _is_fut(p):
    return p.get("asset_class") == "future" or str(p.get("ticker", "")).endswith("=F")

def main():
    pos = json.loads(POS.read_text(encoding="utf-8"))
    futs = [p for p in pos if not p.get("closed") and _is_fut(p)]
    if not futs:
        print("mark_futures_ibkr: no open futures positions"); return
    try:
        import ib_fetch
        codes = sorted({p["contract"] for p in futs if p.get("contract")} | {p["contract2"] for p in futs if p.get("contract2")})   # exact months, e.g. HOX26 (+ the far leg of a calendar spread)
        roots = sorted({p["ticker"][:-2] for p in futs if not p.get("contract")})   # fallback = continuous
        specs = ib_fetch.specifics_many(codes) if codes else {}   # _SPEC_EXCH: commodities + rates + FX + Eurex + gilts
        df = ib_fetch.futures_many(roots, duration="1 D") if roots else None
    except Exception as e:
        print(f"mark_futures_ibkr: IBKR fetch failed ({e}) - marks left unchanged"); return
    C = df["Close"].dropna(how="all") if df is not None else None
    if not specs and (C is None or getattr(C, "empty", True)):
        print("mark_futures_ibkr: IBKR down / no data - marks left unchanged"); return
    # two-leg positions: value at the last bar where BOTH legs traded (legs can keep different hours - BTP vs Bund)
    sync = {}
    spreads = [p for p in futs if p.get("contract") and p.get("contract2")]
    if spreads:
        try:
            ib, _ = ib_fetch.connect(client_id=78)
            try:
                for p in spreads:
                    sync[p["id"]] = ib_fetch.spread_sync(ib, p)
            finally:
                ib.disconnect()
        except Exception as e:
            print(f"mark_futures_ibkr: synchronous spread marks unavailable ({e})")
    def _spot(p):
        c = p.get("contract")
        if c and p.get("contract2"):                             # SPREAD (near − ratio x far), both legs at the SAME bar
            v, t = sync.get(p["id"], (None, None))
            if v is not None:
                print(f"  {c}/{p['contract2']}: both legs traded at {t:%m-%d %H:%M} ET -> {v}")
                return v
            print(f"  {c}/{p['contract2']}: no common bar for both legs - mark left unchanged")   # never mix sessions
            return None
        if c:                                                    # exact contract month -> IBKR spec ONLY.
            return specs.get(c)                                  # no continuous fallback (it rolls to a different month; Brad: IBKR-only for these)
        tk = p["ticker"]                                         # only continuous-quoted legs (no `contract`) use the =F tape
        if C is not None and tk in C.columns and not C[tk].dropna().empty:
            return float(C[tk].dropna().iloc[-1])
        return None
    asof = f"{datetime.now():%Y-%m-%d %H:%M} · IBKR"          # wall-clock refresh time so freshness is visible
    today = datetime.now().strftime("%Y-%m-%d")
    marks = json.loads(MK.read_text(encoding="utf-8")) if MK.exists() else {}

    ids, n = set(), 0
    for p in futs:
        if p.get("no_auto_mark") and not p.get("contract"):         # pinned only when there's no specific contract to price
            continue
        tk = p.get("contract") or p["ticker"]
        px = _spot(p)
        if not px:
            print(f"  {tk}: no IBKR quote - skipped"); continue
        prev = marks.get(p["id"], {})
        entry = float(prev.get("entry", p.get("entry_prem", px)))
        entry_dt = prev.get("entry_dt", p.get("open_dt", today))
        pk = p.get("premium_kind", "debit")
        units = max(int(p.get("shares") or 0), int(p.get("contracts") or 0))
        if units <= 0:                                               # 2026-09-28: never mark an empty futures record as 1 lot (cotton phantom +$41,450)
            print(f"  {tk}: {p['id']} holds 0 contracts - not marked"); continue
        mult = float(p.get("mult", 1))
        v = px                                                       # session hi/lo/open maintenance
        if prev.get("sess_date") == today and prev.get("sess_hi") is not None:
            shi = max(prev["sess_hi"], v); slo = min(prev["sess_lo"], v); sopen = prev.get("sess_open", v)
        else:
            shi = slo = sopen = v
        prhi, prlo = prev.get("run_hi"), prev.get("run_lo")
        rhi = shi if prhi is None else max(prhi, shi)
        rlo = slo if prlo is None else min(prlo, slo)
        side = "long" if p.get("side") == "Long" else "short"
        marks[p["id"]] = {**prev, "entry": entry, "entry_dt": entry_dt,
                          "mark": round(px, 4), "spot": round(px, 4), "asof": asof,
                          "structure": p.get("structure"), "premium_kind": pk,
                          "detail": f"{side} {units} @ {entry} · mark {px:,.2f} (IBKR)",
                          "contracts": units, "mult": mult,
                          "sess_hi": shi, "sess_lo": slo, "sess_open": sopen,
                          "sess_date": today, "run_hi": rhi, "run_lo": rlo}
        ids.add(p["id"]); n += 1
        pnl = round(((entry - px) if pk == "credit" else (px - entry)) * mult * units)
        print(f"  {tk:<6} {side:<5} mark {px:>10.3f}  pnl {pnl:+,}")
    MK.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding="utf-8")

    # patch trading_book.json live entries in place (so the quick remark->aqi path also updates)
    if BOOK.exists():
        book = json.loads(BOOK.read_text(encoding="utf-8"))
        for e in book.get("live", []):
            if e.get("id") not in ids:
                continue
            mk = marks[e["id"]]
            entry = float(mk["entry"]); px = float(mk["mark"]); pk = mk["premium_kind"]
            units = int(mk["contracts"]); mult = float(mk["mult"])
            pnl = round(((entry - px) if pk == "credit" else (px - entry)) * mult * units)
            rlz = round(e.get("realized") or 0)
            e["mark"] = f"${px:.2f}"; e["open_pnl"] = pnl; e["pnl"] = pnl + rlz
        BOOK.write_text(json.dumps(book), encoding="utf-8")
    print(f"mark_futures_ibkr: marked {n} futures off IBKR at {asof}")

if __name__ == "__main__":
    main()
