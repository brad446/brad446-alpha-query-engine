"""
remark_options — refresh live option marks for the AQI Trading book's manual
long-vol / option positions (straddles etc.) that the mechanical ladder can't value.

Reads   web/data/option_positions.json   (economics: ticker/expiry/strike/contracts/debit)
Pulls   the live option chain (yfinance) for each position's exact strike+expiry
Writes  web/data/option_marks.json       (current mark + leg detail + asof)
Patches web/data/trading_book.json       (updates the live entry's mark + $ P&L in place)

  python remark_options.py                     # refresh marks for all positions
  python remark_options.py --restrike googl_straddle   # ALSO reset the entry basis to the
                                                        # current mid (use at Monday's open to
                                                        # make the fill official)
Then rebuild the terminal:  python aqi_trading.py   (+ deploy web_trading/)
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import sys, json, argparse
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

WEB = Path(__file__).parent / "web"
POS_PATH = WEB / "data" / "option_positions.json"
MK_PATH = WEB / "data" / "option_marks.json"
BOOK_PATH = WEB / "data" / "trading_book.json"


class _NoQuote(Exception):
    """A leg has no price from TODAY (no bid/ask and no trade today) - the position keeps its existing mark."""


def _leg(df, strike):
    row = df.iloc[(df["strike"] - float(strike)).abs().argmin()]
    b, a = float(row["bid"]), float(row["ask"])
    if a > 0:
        mid = round((b + a) / 2, 2)
    else:
        # No quote. The last trade counts only if it printed TODAY (2026-10-01: pre-market chains are 0/0 and the last trade was
        # yesterday's - e.g. SPY 755p 8.52 from 16:04 vs a 16:00 mid ~7.5 - which moved marks and the run high/low with no market).
        import pandas as _pd
        lt = _pd.Timestamp(row["lastTradeDate"])
        lt = lt.tz_localize("UTC") if lt.tzinfo is None else lt
        if lt.tz_convert("America/New_York").strftime("%Y-%m-%d") != _pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d"):
            raise _NoQuote(f"{row['strike']} no quote, last trade {lt}")
        mid = round(float(row["lastPrice"]), 2)
    return dict(mid=mid, bid=b, ask=a, iv=round(float(row["impliedVolatility"]) * 100, 1), strike=float(row["strike"]))


def _robust_ohlc(ticker):
    """Today's session OHLC + spot from 1-MINUTE bars, with isolated-spike rejection: a lone bad tick
    (a phantom high/low more than 0.5% beyond the next bar) is dropped so it can't poison the ladder's
    water marks. Returns (ohlc_dict, spot), or None to fall back to the daily download."""
    try:
        df = yf.Ticker(ticker).history(period="1d", interval="1m")
        if df is None or df.empty:
            return None
        # TODAY's bars only (2026-09-23): before the open, period="1d" can hand back yesterday's session; and in the first minutes
        # after the open there are < 3 bars, which used to drop us into the daily-download fallback below - whose in-progress row
        # carries a phantom open/low (AMD "open" 583.88 / "low" 582.27 vs a real 614.75 low) that fired a false L1 cut.
        try:
            _et = df.index.tz_convert("America/New_York")
            _today = __import__("pandas").Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
            if _et[-1].strftime("%Y-%m-%d") == _today:
                df = df[_et.strftime("%Y-%m-%d") == _today]
        except Exception:
            pass
        if len(df) < 3:
            return "EARLY"
        H = sorted(float(x) for x in df["High"].dropna()); L = sorted(float(x) for x in df["Low"].dropna())
        if not H or not L:
            return None
        hi = H[-1] if (len(H) < 4 or H[-1] <= H[-2] * 1.005) else H[-2]     # drop a lone top spike
        lo = L[0] if (len(L) < 4 or L[0] >= L[1] * 0.995) else L[1]         # drop a lone bottom spike
        return (dict(day_hi=round(hi, 2), day_lo=round(lo, 2), day_open=round(float(df["Open"].iloc[0]), 2)),
                round(float(df["Close"].iloc[-1]), 2))
    except Exception:
        return None

def price(p):
    """Live mark for one position, or None when it can't be priced from TODAY's market (callers keep the existing mark / skip the fill)."""
    try:
        return _price(p)
    except _NoQuote:
        return None


def _price(p):
    t = yf.Ticker(p["ticker"])
    _rob = _robust_ohlc(p["ticker"])
    if _rob and _rob != "EARLY":
        ohlc, spot = _rob                                       # clean 1-min session range (spike-filtered)
    else:                                                       # fallback: daily download - COMPLETED sessions only
        raw = yf.download(p["ticker"], period="5d", progress=False, auto_adjust=True)
        try:                                                    # never trust today's in-progress daily row (phantom open/low at the bell)
            import pandas as _pd
            _td = _pd.Timestamp.now(tz="America/New_York").strftime("%Y-%m-%d")
            raw = raw[[str(i)[:10] != _td for i in raw.index]]
        except Exception:
            pass
        def _last(col):
            s = raw[col]; s = (s.iloc[:, 0] if getattr(s, "ndim", 1) > 1 else s).dropna()
            return round(float(s.iloc[-1]), 2) if len(s) else None
        spot = _last("Close")
        # no range from a fallback: the last settled close stands for open/high/low, so nothing can fire off a printed extreme
        ohlc = dict(day_hi=spot, day_lo=spot, day_open=spot)
    if spot is None:                                            # ticker not fetchable (JSE index, futures calendar, etc.) — keep the manual mark
        return None
    if p.get("structure") == "short_index":                     # outright short equity/ETF — marked at spot, no chain
        return dict(spot=spot, mark=spot, detail=f"short {int(p.get('shares', 0))} sh @ {spot:.2f}", **ohlc)
    if p.get("structure") == "long_equity":                     # outright long equity/ETF (buy-write core) — marked at spot
        return dict(spot=spot, mark=spot, detail=f"long {int(p.get('shares', 0))} sh @ {spot:.2f}", **ohlc)
    if p["expiry"] not in (t.options or []):
        raise SystemExit(f"{p['id']}: expiry {p['expiry']} not in the live chain {list(t.options or [])[:8]}…")
    ch = t.option_chain(p["expiry"]); calls, puts = ch.calls, ch.puts
    struct = p.get("structure", "straddle")
    if struct == "straddle":                                    # long straddle value = call + put
        c, put = _leg(calls, p["strike"]), _leg(puts, p["strike"])
        mark = round(c["mid"] + put["mid"], 2)
        detail = f"C {c['mid']:.2f}/P {put['mid']:.2f} @ {c['strike']:.0f}"
        legs = dict(call=c["mid"], put=put["mid"], call_iv=c["iv"], put_iv=put["iv"], strike=c["strike"])
    elif struct == "call_spread":                               # long lower call − short higher call (debit)
        lo, hi = _leg(calls, p["long_strike"]), _leg(calls, p["short_strike"])
        mark = round(lo["mid"] - hi["mid"], 2)
        detail = f"L {lo['strike']:.0f}c {lo['mid']:.2f} / S {hi['strike']:.0f}c {hi['mid']:.2f} · width {hi['strike']-lo['strike']:.0f}"
        legs = dict(long=lo["mid"], short=hi["mid"], long_iv=lo["iv"], short_iv=hi["iv"],
                    long_k=lo["strike"], short_k=hi["strike"], width=hi["strike"] - lo["strike"])
    elif struct == "put_spread":                                # long higher put − short lower put (debit, bearish)
        hi, lo = _leg(puts, p["long_strike"]), _leg(puts, p["short_strike"])
        mark = round(hi["mid"] - lo["mid"], 2)
        detail = f"L {hi['strike']:.0f}p {hi['mid']:.2f} / S {lo['strike']:.0f}p {lo['mid']:.2f} · width {hi['strike']-lo['strike']:.0f}"
        legs = dict(long=hi["mid"], short=lo["mid"], long_iv=hi["iv"], short_iv=lo["iv"],
                    long_k=hi["strike"], short_k=lo["strike"], width=hi["strike"] - lo["strike"])
    elif struct == "bull_put_spread":                           # short higher put, long lower put (CREDIT, bullish)
        sp_, lp_ = _leg(puts, p["short_strike"]), _leg(puts, p["long_strike"])
        mark = round(sp_["mid"] - lp_["mid"], 2)                 # positive = cost to close (buy back); decays to 0 = full credit kept
        detail = f"S {sp_['strike']:.0f}p {sp_['mid']:.2f} / L {lp_['strike']:.0f}p {lp_['mid']:.2f} · width {sp_['strike']-lp_['strike']:.0f}"
        legs = dict(short=sp_["mid"], long=lp_["mid"], short_iv=sp_["iv"], long_iv=lp_["iv"],
                    short_k=sp_["strike"], long_k=lp_["strike"], width=sp_["strike"] - lp_["strike"])
    elif struct == "bear_call_spread":                          # short lower call, long higher call (CREDIT, bearish)
        sc, lc = _leg(calls, p["short_strike"]), _leg(calls, p["long_strike"])
        mark = round(sc["mid"] - lc["mid"], 2)                   # positive = cost to close (buy back); decays to 0 = full credit kept
        detail = f"S {sc['strike']:.0f}c {sc['mid']:.2f} / L {lc['strike']:.0f}c {lc['mid']:.2f} · width {lc['strike']-sc['strike']:.0f}"
        legs = dict(short=sc["mid"], long=lc["mid"], short_iv=sc["iv"], long_iv=lc["iv"],
                    short_k=sc["strike"], long_k=lc["strike"], width=lc["strike"] - sc["strike"])
    elif struct == "iron_fly":                                  # short ATM straddle + long wings (CREDIT, defined)
        sc, sp = _leg(calls, p["short_strike"]), _leg(puts, p["short_strike"])
        cw, pw = _leg(calls, p["call_wing"]), _leg(puts, p["put_wing"])
        mark = round((sc["mid"] + sp["mid"]) - (cw["mid"] + pw["mid"]), 2)   # net cost to close; decays toward 0 = keep credit
        detail = f"S {sc['strike']:.0f}c/{sp['strike']:.0f}p, L {pw['strike']:.0f}p/{cw['strike']:.0f}c"
        legs = dict(short_call=sc["mid"], short_put=sp["mid"], call_wing=cw["mid"], put_wing=pw["mid"],
                    short_k=sc["strike"], call_wing_k=cw["strike"], put_wing_k=pw["strike"])
    elif struct == "short_call":                                # single SHORT call (covered-call overwrite leg), CREDIT
        c = _leg(calls, p["strike"])
        mark = round(c["mid"], 2)
        detail = f"S {c['strike']:.0f}c {c['mid']:.2f}"
        legs = dict(short=c["mid"], short_iv=c["iv"], short_k=c["strike"])
    elif struct == "short_put":                                 # single SHORT put (covered-short overwrite leg), CREDIT
        pt = _leg(puts, p["strike"])
        mark = round(pt["mid"], 2)
        detail = f"S {pt['strike']:.0f}p {pt['mid']:.2f}"
        legs = dict(short=pt["mid"], short_iv=pt["iv"], short_k=pt["strike"])
    elif struct in ("long_call", "long_put"):                   # single LONG option (naked long call / put), DEBIT - Brad 2026-09-22: long naked OK, short naked not
        o = _leg(calls if struct == "long_call" else puts, p["strike"])
        mark = round(o["mid"], 2)
        detail = f"L {o['strike']:.0f}{'c' if struct == 'long_call' else 'p'} {o['mid']:.2f}"
        legs = dict(long=o["mid"], long_iv=o["iv"], long_k=o["strike"])
    else:
        raise SystemExit(f"{p['id']}: structure '{struct}' not supported (straddle / call_spread / put_spread).")
    return dict(spot=spot, mark=mark, detail=detail, **legs, **ohlc)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--restrike", default="", help="position id (or 'all') to reset the entry basis to the current mid")
    a = ap.parse_args()
    positions = json.loads(POS_PATH.read_text(encoding="utf-8"))
    marks = {}
    if MK_PATH.exists():
        try: marks = json.loads(MK_PATH.read_text(encoding="utf-8"))
        except Exception: marks = {}
    asof = datetime.now(timezone.utc).astimezone().strftime("%b %-d, %Y · %-I:%M %p" if False else "%Y-%m-%d %H:%M")
    today = datetime.now().strftime("%Y-%m-%d")

    for p in positions:
        pid = p["id"]
        if p.get("closed"):                 # fully exited — realized booked, don't re-price
            continue
        if p.get("asset_class") in ("future", "future_option", "index_option") or str(p.get("ticker", "")).endswith("=F") or p.get("no_auto_mark"):
            continue                         # futures marked off IBKR (mark_futures_ibkr); future-options / pinned are manual-mark
        q = price(p)
        if q is None or q.get("mark") is None:   # un-fetchable / manual-mark position (JSE, futures calendar) — keep its existing mark
            continue
        prev = marks.get(pid, {})
        # ── misprint guard (options): a stale / wide quote can print a mid far from reality (Sep 16: CIEN Oct2 330c
        #    printed 34.00 with spot 335 — fair high-teens — and stamped run_hi). If the option mark jumps >50% vs the
        #    previous pass while the underlying moved <3%, HOLD the previous mark for this pass and say so; if it is
        #    still there next pass it's real (gamma) and is accepted — a misprint is delayed 30 min, never blocked.
        _held = False
        if (p.get("structure") not in ("long_equity", "short_index") and prev.get("mark") not in (None, 0) and prev.get("spot")
                and q.get("spot") and not prev.get("guard_held")):
            _pm, _ps = float(prev["mark"]), float(prev["spot"])
            _jump = abs(q["mark"] / _pm - 1); _umove = abs(float(q["spot"]) / _ps - 1)
            if _jump > 0.50 and _umove < 0.03 and abs(q["mark"] - _pm) * int(p.get("mult", 100)) >= 100:
                print(f"  {pid}: MISPRINT GUARD — option mark {q['mark']} vs prev {_pm} ({_jump*100:+.0f}%) with underlying {_umove*100:.1f}% → holding {_pm} this pass")
                q = dict(q, mark=_pm, detail=f"{q['detail']} [held {_pm}: misprint guard]"); _held = True
        pk = p.get("premium_kind", "debit")
        entry = float(prev.get("entry", p.get("entry_prem", p.get("entry_debit", q["mark"]))))
        entry_dt = prev.get("entry_dt", p.get("open_dt", today))
        restruck = (a.restrike == pid) or (a.restrike == "all" and p.get("status") != "filled")
        if restruck:                                            # explicit id re-strikes even a filled pos; "all" skips filled ones
            entry, entry_dt = q["mark"], today
        elif p.get("fill_cost") is not None and p.get("entry_prem") is not None:
            entry = float(p["entry_prem"])                      # tranche-filled: the fill VWAP is the truth, not a stale staged-ref mark
        units = int(p.get("contracts") or p.get("shares") or 1)     # contracts (options) or shares (equity)
        mult = int(p.get("mult", 100))                              # 100 per option contract, 1 per share
        pnl = round(((entry - q["mark"]) if pk == "credit" else (q["mark"] - entry)) * mult * units)
        # session high/low/open for the ladder basis: underlying range for stock legs; running value range for options
        if p.get("structure") in ("long_equity", "short_index"):
            if p.get("open_dt") == today:                   # opened TODAY mid-session — the day's OHLC predates
                v = q["mark"]; e = round(entry, 2)          # entry, so anchor the range at entry and track the mark
                if prev.get("sess_date") == today and prev.get("sess_hi") is not None:
                    shi = max(prev["sess_hi"], v); slo = min(prev["sess_lo"], v); sopen = prev.get("sess_open", e)
                else:
                    shi = max(e, v); slo = min(e, v); sopen = e
            else:
                shi, slo, sopen = q.get("day_hi"), q.get("day_lo"), q.get("day_open")
        else:
            v = q["mark"]
            if prev.get("sess_date") == today and prev.get("sess_hi") is not None:
                shi = max(prev["sess_hi"], v); slo = min(prev["sess_lo"], v); sopen = prev.get("sess_open", v)
            else:
                shi = slo = sopen = v
        # running (cross-session) high/low water marks since the position opened — the trailing ladder's peak
        prhi, prlo = prev.get("run_hi"), prev.get("run_lo")
        rhi = shi if prhi is None else (max(prhi, shi) if shi is not None else prhi)
        rlo = slo if prlo is None else (min(prlo, slo) if slo is not None else prlo)
        u_extra = {}
        if p.get("equity_ladder"):          # spread laddered off the UNDERLYING stock (reliable print), not the noisy option mark
            uhi, ulo, uopen = q.get("day_hi"), q.get("day_lo"), q.get("day_open")
            ue = p.get("underlying_entry")
            if p.get("open_dt") == today and ue is not None:         # opened TODAY - anchor the stock range at entry (exclude pre-fill range)
                v = q["spot"]; e = round(float(ue), 2)
                if prev.get("u_sess_date") == today and prev.get("u_run_hi") is not None:
                    uhi = max(prev["u_run_hi"], v); ulo = min(prev["u_run_lo"], v); uopen = prev.get("u_sess_open", e)
                else:
                    uhi = max(e, v); ulo = min(e, v); uopen = e
            puhi, pulo = prev.get("u_run_hi"), prev.get("u_run_lo")   # cross-session underlying water marks (from fill forward)
            urhi = uhi if puhi is None else (max(puhi, uhi) if uhi is not None else puhi)
            urlo = ulo if pulo is None else (min(pulo, ulo) if ulo is not None else pulo)
            u_extra = {"u_spot": q["spot"], "u_sess_hi": uhi, "u_sess_lo": ulo, "u_sess_open": uopen, "u_sess_date": today,
                       "u_run_hi": urhi, "u_run_lo": urlo, "u_entry": ue,
                       "iv_long": q.get("long_iv") or p.get("iv_hint"), "iv_short": q.get("short_iv") or p.get("iv_hint"), "expiry": p.get("expiry")}
        marks[pid] = {"entry": round(entry, 2), "entry_dt": entry_dt, "mark": q["mark"], "asof": asof,
                      "spot": q["spot"], "structure": p.get("structure", "straddle"), "premium_kind": pk,
                      "detail": q["detail"], "contracts": units, "mult": mult,
                      "sess_hi": shi, "sess_lo": slo, "sess_open": sopen, "sess_date": today,
                      "run_hi": rhi, "run_lo": rlo, "guard_held": _held, **u_extra}
        tag = "  ↺ RE-STRUCK" if restruck else ""
        print(f"{pid}: spot {q['spot']} · {p.get('structure','straddle')} mark ${q['mark']:.2f} "
              f"({q['detail']}) · entry ${entry:.2f}{pk[0]} → P&L ${pnl:+,.0f} ({pnl/500000*100:+.2f}% NAV){tag}")

    MK_PATH.write_text(json.dumps(marks, indent=1), encoding="utf-8")
    print(f"Saved: {MK_PATH}")

    try:                                    # proxy-marked index spreads (EZA→SA40): not in yfinance, so remark can't touch them
        import sa_mark; sa_mark.main()      # refreshes their mark off the ETF proxy on EVERY remark run (live_protocol then rebuilds them)
    except Exception as _e:
        print("sa_mark skipped:", _e)

    # patch the live entries in trading_book.json in place (no need to re-run the full build)
    if BOOK_PATH.exists():
        book = json.loads(BOOK_PATH.read_text(encoding="utf-8"))
        n = 0
        for e in book.get("live", []):
            mk = marks.get(e.get("id"))
            if not mk or "entry" not in mk: continue   # manual-mark positions (JSE, futures calendar) — left for the full live_protocol build
            pk = mk.get("premium_kind", "debit"); mult = mk.get("mult", 100)
            suf = "" if mk.get("structure") == "short_index" else (" cr" if pk == "credit" else " db")
            e["entry"] = f"${mk['entry']:.2f}{suf}"; e["mark"] = f"${mk['mark']:.2f}"
            e["pnl"] = round(((mk["entry"] - mk["mark"]) if pk == "credit" else (mk["mark"] - mk["entry"])) * mult * mk["contracts"])
            if e.get("fills"): e["fills"][0]["px"] = mk["entry"]; e["fills"][0]["dt"] = mk["entry_dt"]
            n += 1
        book.setdefault("stats", {})  # totals recompute on the next full live_protocol build
        BOOK_PATH.write_text(json.dumps(book), encoding="utf-8")
        print(f"Patched trading_book.json · {n} live option position(s). Run aqi_trading.py to rebuild the terminal.")


if __name__ == "__main__":
    main()
