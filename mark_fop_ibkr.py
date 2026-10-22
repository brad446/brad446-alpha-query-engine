"""mark_fop_ibkr.py - mark FUTURES-OPTION positions off IBKR (Brad 2026-10-01: ZB Nov20 103/105 call spread).

yfinance has no futures options, so remark_options skips asset_class "future_option". This marks every OPEN future_option
position that carries `fop_class` (IBKR trading class, e.g. "OZB") and is not `no_auto_mark`:
  mark = sum of leg MIDS (bid/ask both live and > 0); a leg with no two-sided quote -> no new mark this pass (keep the old one,
  same rule as remark_options: never a stale last trade). Writes the same option_marks.json fields remark_options writes
  (entry / mark / spot / sess_* / run_*), so live_protocol, the ladder and exit_guard read it unchanged.

Position fields used: ticker (futures root, e.g. ZB), fop_class, fop_exch (default CBOT), fut_month (YYYYMM, the underlying),
structure (call_spread / put_spread / bull_put_spread / bear_call_spread / long_call / long_put / short_call / short_put),
long_strike / short_strike or strike, expiry (YYYY-MM-DD), mult = USD per quoted point (1000 for ZB; 50 for corn, quoted in cents),
fop_mult = IBKR's contract multiplier when it differs from mult (corn: 5000 bu), contracts, entry_prem, premium_kind.
IBKR client id 43.   python mark_fop_ibkr.py
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import json, math, sys
from datetime import datetime
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
D = Path(__file__).resolve().parent / "web" / "data"
POS, MK = D / "option_positions.json", D / "option_marks.json"
CLIENT_ID = 43


def legs_of(p):
    """[(strike, right, +1 long / -1 short)] in the house sign convention: mark = debit to hold (debit) or cost to close (credit)."""
    s = p["structure"]
    if s == "call_spread":      return [(p["long_strike"], "C", +1), (p["short_strike"], "C", -1)]
    if s == "put_spread":       return [(p["long_strike"], "P", +1), (p["short_strike"], "P", -1)]
    if s == "bull_put_spread":  return [(p["short_strike"], "P", +1), (p["long_strike"], "P", -1)]   # credit: short - long
    if s == "bear_call_spread": return [(p["short_strike"], "C", +1), (p["long_strike"], "C", -1)]   # credit: short - long
    if s in ("long_call", "short_call"): return [(p["strike"], "C", +1)]
    if s in ("long_put", "short_put"):   return [(p["strike"], "P", +1)]
    raise ValueError(f"{p['id']}: structure {s} not supported for futures options")


def _ok(x):
    return x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0


def quote(ib, p):
    """dict(mark, natural, spot, detail) from live two-sided quotes, or None if any leg has none."""
    from ib_async import Future, FuturesOption
    exch = p.get("fop_exch", "CBOT"); exp = p["expiry"].replace("-", "")
    ib.reqMarketDataType(3)                              # live if subscribed, else delayed
    fut = ib.qualifyContracts(Future(p["ticker"], p["fut_month"], exch))
    spot = None
    if fut:
        ft = ib.reqMktData(fut[0], "", False, False)
    mids, nat, parts = 0.0, 0.0, []
    tick = []
    for k, r, sgn in legs_of(p):
        c = ib.qualifyContracts(FuturesOption(p["ticker"], exp, float(k), r, exch, tradingClass=p["fop_class"], multiplier=str(p.get("fop_mult", p.get("mult", 1000)))))
        if not c:
            print(f"  {p['id']}: {k}{r} {exp} not found on IBKR"); return None
        tick.append((k, r, sgn, ib.reqMktData(c[0], "", False, False)))
    ib.sleep(4)
    if fut:
        spot = ft.last if _ok(ft.last) else ((ft.bid + ft.ask) / 2 if _ok(ft.bid) and _ok(ft.ask) else (ft.close if _ok(ft.close) else None))
    for k, r, sgn, t in tick:
        if not (_ok(t.bid) and _ok(t.ask)):
            print(f"  {p['id']}: {k}{r} has no two-sided quote (bid {t.bid} ask {t.ask}) - keep the existing mark"); return None
        m = (t.bid + t.ask) / 2
        mids += sgn * m; nat += sgn * (t.ask if sgn > 0 else t.bid)
        held_long = (sgn > 0) != (p["structure"] in ("bull_put_spread", "bear_call_spread", "short_call", "short_put"))   # credit: the +1 leg is the SHORT one
        parts.append(f"{'L' if held_long else 'S'} {k:g}{r.lower()} {m:.4f}")
    return dict(mark=round(mids, 4), natural=round(nat, 4), spot=round(spot, 5) if spot else None, detail=" / ".join(parts))


def tape_extremes(ib, p, since: str | None):
    """(hi, lo) of the spread's 1-min MIDPOINT tape since `since` (ET 'YYYY-MM-DD HH:MM'), smoothed by a 5-bar rolling median so a
    lone wide overnight quote can't fake a peak (2026-10-04: the ZB peak at 06:45 fell between passes and was never seen)."""
    import pandas as pd
    from ib_async import FuturesOption
    exch = p.get("fop_exch", "CBOT"); exp = p["expiry"].replace("-", ""); series = []
    for k, r, sgn in legs_of(p):
        c = ib.qualifyContracts(FuturesOption(p["ticker"], exp, float(k), r, exch, tradingClass=p["fop_class"], multiplier=str(p.get("fop_mult", p.get("mult", 1000)))))
        if not c:
            return None, None
        bars = ib.reqHistoricalData(c[0], endDateTime="", durationStr="2 D", barSizeSetting="1 min", whatToShow="MIDPOINT", useRTH=False, formatDate=2)
        if not bars:
            return None, None
        s = pd.Series({pd.Timestamp(b.date).tz_convert("America/New_York").tz_localize(None): b.close for b in bars})
        series.append(sgn * s)
    sp = pd.concat(series, axis=1, join="inner").sum(axis=1).sort_index()
    if since:
        sp = sp[sp.index > pd.Timestamp(since)]
    sp = sp.rolling(5, min_periods=5).median().dropna()
    return (round(float(sp.max()), 4), round(float(sp.min()), 4)) if len(sp) else (None, None)


def entry_ts(pid: str) -> str | None:
    try:
        ol = json.loads((D / "order_log.json").read_text(encoding="utf-8"))
        ts = [o["ts"] for o in ol if o.get("id") == pid]
        return min(ts) if ts else None
    except Exception:
        return None


def main():
    P = json.loads(POS.read_text(encoding="utf-8"))
    todo = [p for p in P if p.get("asset_class") == "future_option" and p.get("fop_class") and not p.get("closed")
            and not p.get("no_auto_mark") and int(p.get("contracts") or 0) > 0]
    if not todo:
        print("mark_fop_ibkr: no open IBKR-marked futures options"); return
    import ib_fetch as I
    ib = I.connect(client_id=CLIENT_ID)[0]
    marks = json.loads(MK.read_text(encoding="utf-8")) if MK.exists() else {}
    asof = datetime.now().strftime("%Y-%m-%d %H:%M"); today = asof[:10]
    try:
        for p in todo:
            q = quote(ib, p)
            if not q: continue
            pid, prev = p["id"], marks.get(p["id"], {})
            v = q["mark"]; entry = float(p.get("entry_prem", v)); pk = p.get("premium_kind", "debit")
            if prev.get("sess_date") == today and prev.get("sess_hi") is not None:
                shi, slo, sopen = max(prev["sess_hi"], v), min(prev["sess_lo"], v), prev.get("sess_open", v)
            else:
                shi = slo = sopen = v
            try:                                             # tape replay since the last mark (or the fill): catch peaks between passes
                since = str(prev.get("asof") or "")[:16] or entry_ts(pid)
                th, tl = tape_extremes(ib, p, since)
                if th is not None:
                    shi, slo = max(shi, th), min(slo, tl)
            except Exception as _e:
                print(f"  {pid}: tape replay skipped ({str(_e)[:60]})")
            rhi = shi if prev.get("run_hi") is None else max(prev["run_hi"], shi)
            rlo = slo if prev.get("run_lo") is None else min(prev["run_lo"], slo)
            units, mult = int(p["contracts"]), float(p.get("mult", 1000))
            marks[pid] = {"entry": round(entry, 4), "entry_dt": prev.get("entry_dt", p.get("open_dt", today)), "mark": v, "asof": asof,
                          "spot": q["spot"], "structure": p["structure"], "premium_kind": pk, "detail": q["detail"],
                          "contracts": units, "mult": mult, "sess_hi": shi, "sess_lo": slo, "sess_open": sopen, "sess_date": today,
                          "run_hi": rhi, "run_lo": rlo, "guard_held": False, "src": "IBKR FOP mid"}
            pnl = round(((entry - v) if pk == "credit" else (v - entry)) * mult * units)
            print(f"{pid}: fut {q['spot']} · mark {v:.4f} ({q['detail']}) · entry {entry:.4f} -> P&L ${pnl:+,}")
    finally:
        ib.disconnect()
    MK.write_text(json.dumps(marks, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
