"""Multi-instrument TWAP tranche runner for the Kelly Radar deployment.

Reads kelly_deploy_plan.json and, at tranche N of TR, brings each leg's cumulative size to
round(target * N / TR) at the LIVE price, dispatching by structure:
  • option verticals (bull_put/bear_call/call_spread/put_spread) — priced via remark_options.price,
    sized to target_risk as the spread max-loss (credit: width-credit; debit: net debit).
  • ratio_pair — dollar-neutral A/B, two positions, each leg notional = target_risk / RATIO_MAXADV.
  • futures_long / futures_short — outright, contracts = (target_risk / FUT_MAXADV) / (px*mult).

Positions are created only on the first real add (no phantoms). The .ps1 wrapper then runs the mark
chain -> live_protocol -> aqi_trading -> deploy.  MODEL LEDGER: books model fills at the live print;
broker execution is Brad's.

  python deploy_kelly_tranche.py --tranche N [--plan kelly_deploy_plan.json]
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import argparse, json, math
from datetime import datetime
from pathlib import Path
from remark_options import price                 # live per-leg option pricer (yfinance chain)
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

D = Path(__file__).resolve().parent / "web" / "data"
POS, MK, OL = D / "option_positions.json", D / "option_marks.json", D / "order_log.json"

VERTICALS = {"bull_put_spread", "bear_call_spread", "call_spread", "put_spread"}
CREDIT = {"bull_put_spread", "bear_call_spread"}
RATIO_MAXADV = 0.12     # ratio pair risk basis = the 20-30-30-20 ladder's final cut (-12%)
FUT_MAXADV = 0.10       # outright futures risk basis = -10% adverse before the defined stop
FUT_MULT = {"CL": 1000, "BZ": 1000, "HO": 42000, "RB": 42000, "NG": 10000, "HG": 25000, "GC": 100,
            "SI": 5000, "PL": 50, "PA": 100, "HE": 400, "LE": 400, "GF": 500, "ZC": 50, "ZS": 50,
            "ZW": 50, "KE": 50, "ZL": 600, "ZM": 100, "KC": 37500, "SB": 112000, "CT": 500,
            "CC": 10, "OJ": 150, "ZT": 2000, "ZF": 1000, "ZN": 1000, "ZB": 1000}


def ib_price(spec):
    """IBKR two-sided mids for an equity-option vertical / single (Brad 2026-10-12: 'use IBKR'). Same shape as remark_options.price:
    {'mark', 'spot', 'detail'}; None unless every leg has a live two-sided quote. Client id 58."""
    import ib_fetch as I
    from ib_async import Option, Stock, Future, FuturesOption
    ok = lambda x: x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0
    right = "C" if spec["structure"] in ("call_spread", "bear_call_spread", "long_call") else "P"
    exp = spec["expiry"].replace("-", "")
    keys = [("strike", 1)] if spec["structure"] in ("long_call", "long_put") else [("long_strike", 1), ("short_strike", -1)]
    fop = bool(spec.get("fop_class"))                 # FUTURES OPTIONS (Brad 2026-10-18, RB Nov24 bull put): IBKR class + exchange + the dated underlying
    ib = I.connect(client_id=58)[0]
    try:
        ib.reqMarketDataType(3)
        und = Future(spec["ticker"], spec["fut_month"], spec.get("fop_exch", "CBOT")) if fop else Stock(spec["ticker"], "SMART", "USD")
        st = ib.reqMktData(ib.qualifyContracts(und)[0], "", False, False)
        tk = []
        for k, sg in keys:
            if fop:
                c = ib.qualifyContracts(FuturesOption(spec["ticker"], exp, float(spec[k]), right, spec.get("fop_exch", "CBOT"), tradingClass=spec["fop_class"],
                                                      multiplier=str(spec.get("fop_mult") or spec.get("mult", 100))))
            else:
                c = ib.qualifyContracts(Option(spec["ticker"], exp, float(spec[k]), right, "SMART", currency="USD"))
            if not c: return None
            tk.append((sg, float(spec[k]), ib.reqMktData(c[0], "", False, False)))
        ib.sleep(6)
        if not all(ok(t.bid) and ok(t.ask) for _, _, t in tk): return None
        # ONE-SIDED / GARBAGE QUOTE GUARD (2026-10-19 08:11 dry run: RB OB Nov24 2.70P 0.0001/0.3774 + 3.00P 0.0001/0.662 on Globex = a
        # meaningless 0.1423 'mid' that sat inside the credit guards). A leg whose bid is under a quarter of its ask has no real market.
        if any(t.bid < 0.25 * t.ask for _, _, t in tk):
            print("  ib_price: one-sided quote on a leg (" + " / ".join(f"{k:g} {t.bid:g}/{t.ask:g}" for _, k, t in tk) + ") - no price"); return None
        mark = round(sum(sg * (t.bid + t.ask) / 2 for sg, _, t in tk), 4 if fop else 2)
        spot = st.last if ok(st.last) else ((st.bid + st.ask) / 2 if ok(st.bid) and ok(st.ask) else None)
        det = " / ".join(f"{'L' if sg > 0 else 'S'} {k:g}{right} {t.bid:g}/{t.ask:g}" for sg, k, t in tk) + f" | IBKR mid (mdtype {tk[0][2].marketDataType})"
        return {"mark": abs(mark), "spot": spot, "detail": det}
    finally:
        ib.disconnect()


def ib_spot(t):
    """IBKR live two-sided MID for a US stock (Brad 2026-10-12: 'use IBKR'); None without a live bid and ask. Client id 58."""
    import ib_fetch as I
    from ib_async import Stock
    ok = lambda x: x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0
    ib = I.connect(client_id=58)[0]
    try:
        ib.reqMarketDataType(3); q = ib.reqMktData(ib.qualifyContracts(Stock(t, "SMART", "USD"))[0], "", False, False); ib.sleep(4)
        return round((q.bid + q.ask) / 2, 4) if ok(q.bid) and ok(q.ask) else None
    finally:
        ib.disconnect()


def ib_fut_mid(code):
    """IBKR live two-sided MID for a dated future (e.g. 'RBZ26'), any session incl. Globex nights (Brad 2026-10-13). Client id 58."""
    import ib_fetch as I, re as _re
    from ib_async import Future
    ok = lambda x: x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0
    m = _re.fullmatch(r"([A-Z]{1,3})([FGHJKMNQUVXZ])(\d{2})", code)
    if not m: return None
    mon = "FGHJKMNQUVXZ".index(m.group(2)) + 1
    ib = I.connect(client_id=58)[0]
    try:
        ib.reqMarketDataType(3)
        exch = (getattr(I, "_SPEC_EXCH", {}) or {}).get(m.group(1), "NYMEX")
        exch = exch[0] if isinstance(exch, (tuple, list)) else exch
        c = ib.qualifyContracts(Future(m.group(1), f"20{m.group(3)}{mon:02d}", exch))
        if not c or c[0] is None: return None
        t = ib.reqMktData(c[0], "", False, False); ib.sleep(4)
        return round((t.bid + t.ask) / 2, 4) if ok(t.bid) and ok(t.ask) else None
    finally:
        ib.disconnect()


def rhu(x):
    return int(math.floor(x + 0.5))


def load(p, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def spot(t):
    try:
        return round(float(yf.Ticker(t).fast_info["lastPrice"]), 4)
    except Exception:
        try:
            return round(float(yf.Ticker(t).history(period="1d")["Close"].iloc[-1]), 4)
        except Exception:
            return None


def fut_root(tk):
    import re
    m = re.match(r"([A-Z]+)", (tk or "").replace("=F", ""))
    return m.group(1) if m else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tranche", type=int, required=True)
    ap.add_argument("--plan", default="kelly_deploy_plan.json")
    ap.add_argument("--dry", action="store_true", help="price+size and print, but do NOT write the book")
    ap.add_argument("--only", default="", help="comma list of leg ids to run (catch-up for a leg added mid-plan)")
    args = ap.parse_args()
    N = args.tranche

    plan = load(D / args.plan, {})
    if not plan.get("legs"):                                           # never report "done" on a plan that isn't there
        print(f"deploy_kelly_tranche: plan {D / args.plan} missing or has no legs - NOTHING DONE"); raise SystemExit(2)
    TR = plan.get("tranches", 10)
    positions = load(POS, [])
    marks = load(MK, {})
    olog = load(OL, [])
    by_id = {p["id"]: p for p in positions}
    now = datetime.now().strftime("%Y-%m-%d %H:%M"); today = now[:10]

    def log(pid, sym, action, side, qty, unit, px, kind, detail, usd, ladder=None):
        olog.append({"ts": now, "date": today, "id": pid, "sym": sym, "action": action, "side": side,
                     "qty": qty, "unit": unit, "px": px, "kind": kind, "detail": detail, "usd": usd,
                     "realized": None, "status": "filled"})

    def ensure_equity_leg(pid, ticker, sym, side, struct, mult, note, ladder_exempt, asset_class=None):
        p = by_id.get(pid)
        if p is None:
            p = {"id": pid, "ticker": ticker, "sym": sym, "side": side, "structure": struct,
                 "shares": 0, "mult": mult, "premium_kind": "debit" if side == "Long" else "credit",
                 "entry_prem": 0.0, "open_dt": today, "status": "filled", "realized": 0,
                 "orig_qty": 0, "tp_fired": [], "cl_fired": [], "ladder_exempt": ladder_exempt,
                 "note": note}
            if asset_class:
                p["asset_class"] = asset_class
            positions.append(p); by_id[pid] = p
        return p

    # ---- ADD GUARD (Brad 2026-09-23, RMBS): a tranche never adds to a position that has EXITED or whose exit ladder has FIRED.
    #      RMBS banked R1/R2 on 7 contracts, then tranche 2 sold 5 more at 0.94 and the trailing stop bought all 9 back at 1.22 -
    #      the adds were bought back against a ladder that had already locked. Once any rung fires the position is managed, not built.
    def frozen(p):
        if not p: return ""
        if p.get("closed"): return "exited"
        if p.get("tp_fired") or p.get("cl_fired") or p.get("xl_fired") or p.get("pair_tp_fired") or p.get("pair_cl_fired"): return "exit ladder has fired"
        if (p.get("fm_ladder") or {}).get("tp") or (p.get("fm_ladder") or {}).get("sl"): return "futures margin ladder has fired"
        return ""

    # ---- option verticals ----
    def natural_price(leg):
        """Natural price of a 2-leg vertical off the live chain (yfinance - IBKR's option feed is not wired): None without two-sided quotes."""
        try:
            ch = yf.Ticker(leg["ticker"]).option_chain(leg["expiry"])
            df = ch.calls if leg["structure"] in ("bear_call_spread", "call_spread") else ch.puts
            q = lambda k: df[(df["strike"] - float(k)).abs() < 1e-6].iloc[0]
            sh, lo = q(leg["short_strike"]), q(leg["long_strike"])
            if min(float(sh["bid"]), float(sh["ask"]), float(lo["bid"]), float(lo["ask"])) <= 0: return None
            if leg["structure"] in CREDIT: return round(float(sh["bid"]) - float(lo["ask"]), 2)       # sell short leg at bid, buy long at ask
            return round(float(lo["ask"]) - float(sh["bid"]), 2)                                        # buy long leg at ask, sell short at bid
        except Exception:
            return None

    def handle_option(leg):
        pid = leg["id"]; p = by_id.get(pid); cur = int(p.get("contracts", 0)) if p else 0
        if frozen(p):
            print(f"  {pid}: {N}/{TR} NO ADD - {frozen(p)} (holding {cur})"); return
        single_ = leg["structure"] in ("long_call", "long_put")
        spec = {"id": pid, "ticker": leg["ticker"], "structure": leg["structure"], "strike": leg.get("strike"),
                "short_strike": leg.get("short_strike"), "long_strike": leg.get("long_strike"),
                "expiry": leg["expiry"], "mult": leg.get("mult", 100),
                **{k: leg[k] for k in ("fop_class", "fop_exch", "fut_month", "fop_mult") if leg.get(k)}}
        fop = bool(leg.get("fop_class")); dp = 4 if fop else 2          # futures options quote in fractions of a cent (RB $/gal) - never round to cents
        pr = ib_price(spec) if leg.get("px_src") == "ibkr" else price(spec)
        if pr and leg.get("px_src") == "ibkr": print(f"  {pid}: {pr['detail']}")
        if not pr or pr.get("mark") is None:
            print(f"  {pid}: option chain unavailable — skip tranche {N}, will catch up"); return
        px = float(pr["mark"]); mult = leg.get("mult", 100)
        fill_note = "mid"
        if leg.get("fill") == "natural" and leg["structure"] in VERTICALS:
            # AT MARKET (Brad 2026-09-25, META): a spread SOLD fills at the natural credit (short leg bid - long leg ask), a spread
            # BOUGHT at the natural debit (long leg ask - short leg bid) - what the market pays now, not the mid
            nat = natural_price(leg)
            if nat is None:
                print(f"  {pid}: no two-sided quote on both legs - skip tranche {N}, will catch up"); return
            px, fill_note = nat, "natural (bid/ask)"
        if leg.get("min_credit") is not None and leg["structure"] in CREDIT and px < float(leg["min_credit"]):
            print(f"  {pid}: {N}/{TR} credit {px:.{dp}f} is BELOW the {float(leg['min_credit'])} floor - NOT sold; the next tranche catches up if it prices at or above the floor"); return
        if leg.get("max_credit") is not None and leg["structure"] in CREDIT and px > float(leg["max_credit"]):   # 2026-10-18 (RB bull put): a gap that puts the short
            print(f"  {pid}: {N}/{TR} credit {px:.{dp}f} is ABOVE the {float(leg['max_credit'])} ceiling - the short strike is near/in the money, not the trade planned; NOT sold"); return   # strike in the money is a different trade
        if leg.get("max_debit") is not None and leg["structure"] not in CREDIT and px > float(leg["max_debit"]):   # 2026-09-28 (LQD brief): the debit twin of min_credit
            print(f"  {pid}: {N}/{TR} debit {px:.2f} is ABOVE the {float(leg['max_debit']):.2f} cap - NOT bought; the next tranche catches up if it prices at or below the cap"); return
        if px <= (0.002 if fop else 0.02):                # strikes not listed / unpriceable — never book a $0 spread
            print(f"  {pid}: priced {px:.2f} at {leg.get('short_strike')}/{leg.get('long_strike')} — strikes off-chain, SKIP (fix strikes)"); return
        width = 0 if single_ else abs(leg["short_strike"] - leg["long_strike"])
        ml = ((width - px) if leg["structure"] in CREDIT else px) * mult
        target = int(leg["target_ct"]) if leg.get("target_ct") else max(1, int(leg["target_risk"] // max(ml, 1.0)))   # fixed count when the desk set one
        want = rhu(target * N / TR); add = want - cur
        if add <= 0:
            print(f"  {pid}: {N}/{TR} want {want} have {cur} (no add)"); return
        is_debit = leg["premium_kind"] == "debit"
        if p is None:
            p = {"id": pid, "ticker": leg["ticker"], "structure": leg["structure"],
                 "premium_kind": leg["premium_kind"], "sym": leg.get("sym", leg.get("sym_disp", pid)),
                 "short_strike": leg.get("short_strike"), "long_strike": leg.get("long_strike"), "strike": leg.get("strike"),
                 "expiry": leg["expiry"], "mult": mult, "side": leg.get("side", "Short" if not is_debit else "Long"),
                 "contracts": 0, "entry_prem": 0.0, "status": "filled", "realized": 0, "open_dt": today,
                 "dyn_target": target, "ladder_exempt": leg.get("ladder_exempt", True), **({"feed": leg["feed"]} if leg.get("feed") else {}),
                 "cl_fired": [], "tp_fired": [], "note": leg.get("note", leg.get("structure_label", "")),
                 **({"brief_exits": leg["brief_exits"]} if leg.get("brief_exits") else {}), **({"horizon_d": leg["horizon_d"], "horizon_src": "manual"} if leg.get("horizon_d") else {}),
                 **({"asset_class": "future_option", **{k: leg[k] for k in ("fop_class", "fop_exch", "fut_month", "fop_mult") if leg.get(k)}} if fop else {})}
            positions.append(p); by_id[pid] = p
        old = float(p.get("entry_prem", 0.0))
        p["contracts"] = want; p["entry_prem"] = round((cur * old + add * px) / want, dp)
        marks[pid] = {"entry": p["entry_prem"], "entry_dt": p.get("open_dt", today), "mark": px, "asof": now,
                      "spot": pr.get("spot"), "structure": leg["structure"], "premium_kind": leg["premium_kind"],
                      "detail": pr.get("detail", ""), "contracts": want, "mult": mult}
        _a, _s, _l = ("buy", "Long", "dr") if is_debit else ("sell", "Short", "cr")
        log(pid, p["sym"], _a, _s, add, "spread", px, "spread",
            f"TWAP {N}/{TR} - {'bought' if is_debit else 'sold'} {add} @ {px:.{dp}f} {_l} ({fill_note}) -> {want}/{target}",
            round(add * px * mult))
        print(f"  {pid}: {N}/{TR} +{add} @ {px:.{dp}f} {_l} = {want}/{target} (blended {p['entry_prem']})")

    # ---- dollar-neutral ratio pair ----
    def handle_ratio(leg):
        a, b = leg.get("leg_a"), leg.get("leg_b")
        if not a or not b:
            print(f"  {leg['id']}: ratio pair '{leg.get('sym_disp')}' has no leg_a/leg_b — SKIP (resolve tickers)"); return
        pa, pb = spot(a), spot(b)
        if pa is None or pb is None:
            print(f"  {leg['id']}: price unavailable ({a}={pa}, {b}={pb}) — skip tranche {N}"); return
        notion = leg["target_risk"] / RATIO_MAXADV                    # per-leg $ (dollar-neutral)
        long_tk, long_px, short_tk, short_px = (a, pa, b, pb) if leg["dir"] == "long" else (b, pb, a, pa)
        tgt_long = max(1, rhu(notion / long_px)); tgt_short = max(1, rhu(notion / short_px))
        for role, tk, px, tgt, side, struct in (
                ("a" if leg["dir"] == "long" else "b", long_tk, long_px, tgt_long, "Long", "long_equity"),
                ("b" if leg["dir"] == "long" else "a", short_tk, short_px, tgt_short, "Short", "short_index")):
            pid = f"{leg['id']}_{role}"
            p = ensure_equity_leg(pid, tk, f"{tk} {'long' if side=='Long' else 'short'} - {leg['sym_disp']} ratio",
                                  side, struct, 1, f"Kelly Radar ratio pair {leg['sym_disp']} ({leg['dir']}). "
                                  f"Dollar-neutral ${notion:,.0f}/leg (risk ${leg['target_risk']:,} to -{RATIO_MAXADV*100:.0f}% ratio). "
                                  + leg.get("basis", ""), leg.get("ladder_exempt", False))
            cur = int(p.get("shares", 0)); want = rhu(tgt * N / TR); add = want - cur
            if add <= 0:
                print(f"  {pid}: {N}/{TR} want {want} have {cur} (no add)"); continue
            old = float(p.get("entry_prem", 0.0))
            p["shares"] = want; p["orig_qty"] = want; p["entry_prem"] = round((cur * old + add * px) / want, 4)
            marks[pid] = {"entry": p["entry_prem"], "entry_dt": p.get("open_dt", today), "mark": px, "asof": now,
                          "spot": px, "structure": struct, "premium_kind": p["premium_kind"], "mult": 1,
                          "shares": want}
            log(pid, p["sym"], "buy" if side == "Long" else "sell", side, add, "sh", px, "equity",
                f"TWAP {N}/{TR} - {'bought' if side=='Long' else 'shorted'} {add} @ {px:.2f} -> {want}/{tgt}",
                round(add * px))
            print(f"  {pid}: {N}/{TR} +{add} @ {px:.2f} = {want}/{tgt} sh ({side})")

    # ---- outright future ----
    def handle_future(leg):
        tk = leg["ticker"]; root = fut_root(tk); mult = FUT_MULT.get(root)
        if mult is None:
            print(f"  {leg['id']}: no mult for future root '{root}' — SKIP"); return
        px = None
        if leg.get("contract") and leg.get("px_src") == "ibkr":      # live two-sided mid (works on Globex nights)
            px = ib_fut_mid(leg["contract"])
        elif leg.get("contract"):                            # a dated contract prices off IBKR (the continuous =F may still be the expiring month)
            try:
                import ib_fetch; px = ib_fetch.specifics_many([leg["contract"]], verbose=False).get(leg["contract"])
            except Exception: px = None
        if px is None: px = spot(tk)
        if px is None:
            print(f"  {leg['id']}: {tk} price unavailable — skip tranche {N}"); return
        is_long = leg["structure"] == "futures_long"
        notion = leg.get("target_risk", 0) / FUT_MAXADV
        tgt = int(leg["target_ct"]) if leg.get("target_ct") else max(1, rhu(notion / (px * mult)))   # target_ct: sized off DV01 / risk by the planner
        pid = leg["id"]
        p = by_id.get(pid)
        if p is None and rhu(tgt * N / TR) <= 0:      # 2026-09-28: a 0-lot tranche used to CREATE the position (entry 0, contracts 0) - the mark
            print(f"  {pid}: {N}/{TR} want 0 of {tgt} ct yet - nothing booked"); return   # then read it as a live future and booked +$41,450 of phantom P&L (cotton)
        if p is None:
            p = {"id": pid, "ticker": tk, "sym": f"{leg['sym_disp']} {'long' if is_long else 'short'} future",
                 "side": "Long" if is_long else "Short", "structure": "long_equity" if is_long else "short_index",
                 "asset_class": "future", "contracts": 0, "mult": mult,
                 "premium_kind": "debit" if is_long else "credit", "entry_prem": 0.0, "open_dt": today,
                 "status": "filled", "realized": 0, "orig_qty": 0, "tp_fired": [], "cl_fired": [],
                 "ladder_exempt": leg.get("ladder_exempt", False), **({k: leg[k] for k in ("contract", "margin_per", "feed", "horizon_d", "horizon_src") if leg.get(k) is not None}),
                 "note": leg.get("note") or f"Kelly Radar outright future ({leg['dir']}). Sized ${notion:,.0f} notional "
                         f"(risk ${leg['target_risk']:,} to -{FUT_MAXADV*100:.0f}%). " + leg.get("basis", "")}
            positions.append(p); by_id[pid] = p
        if frozen(p):
            print(f"  {pid}: {N}/{TR} NO ADD - {frozen(p)}"); return
        cur = int(p.get("contracts", 0)); want = rhu(tgt * N / TR); add = want - cur
        if add <= 0:
            print(f"  {pid}: {N}/{TR} want {want} have {cur} (no add)"); return
        old = float(p.get("entry_prem", 0.0))
        if p.get("fm_ladder"): p["fm_ladder"]["base_qty"] = want      # the futures margin ladder measures its tranches off the BUILT size
        p["contracts"] = want; p["orig_qty"] = want; p["entry_prem"] = round((cur * old + add * px) / want, 4)
        marks[pid] = {"entry": p["entry_prem"], "entry_dt": p.get("open_dt", today), "mark": px, "asof": now,
                      "spot": px, "structure": p["structure"], "premium_kind": p["premium_kind"], "mult": mult,
                      "contracts": want}
        log(pid, p["sym"], "buy" if is_long else "sell", p["side"], add, "ct", px, "future",
            f"TWAP {N}/{TR} - {'bought' if is_long else 'shorted'} {add} @ {px:.2f} -> {want}/{tgt}",
            round(add * px * mult))
        print(f"  {pid}: {N}/{TR} +{add} @ {px:.2f} = {want}/{tgt} ct ({p['side']})")

    # ---- outright stock (Best Trades plan: target_usd notional) ----
    def handle_stock(leg):
        px = ib_spot(leg["ticker"]) if leg.get("px_src") == "ibkr" else spot(leg["ticker"])
        if px is None:
            print(f"  {leg['id']}: {leg['ticker']} price unavailable - skip tranche {N}"); return
        long_ = leg["structure"] == "long_equity"; side = "Long" if long_ else "Short"
        if frozen(by_id.get(leg["id"])):
            print(f"  {leg['id']}: {N}/{TR} NO ADD - {frozen(by_id.get(leg['id']))}"); return
        p = ensure_equity_leg(leg["id"], leg["ticker"], leg["sym"], side, leg["structure"], 1, leg.get("note", ""), leg.get("ladder_exempt", False))
        if leg.get("feed") and not p.get("feed"): p["feed"] = leg["feed"]
        if leg.get("horizon_d") and not p.get("horizon_d"): p["horizon_d"], p["horizon_src"] = int(leg["horizon_d"]), "manual"
        xp = leg.get("exit_levels_pct")          # 2026-09-28 (SI-01): the brief's stop / 20-30-30-20 targets as % of the FILL - set once, at the first fill
        if xp and not p.get("exit_levels"):
            sg = 1 if long_ else -1
            p["exit_levels"] = {"stop": round(px * (1 + sg * xp["stop"] / 100), 2),
                                "targets": [[round(px * (1 + sg * t / 100), 2), cum] for t, cum in xp["targets"]], "src": xp.get("src", "")}
        tgt = max(1, int(leg["target_usd"] // px)); cur = int(p.get("shares", 0)); want = rhu(tgt * N / TR); add = want - cur
        if add <= 0:
            print(f"  {leg['id']}: {N}/{TR} want {want} have {cur} (no add)"); return
        old = float(p.get("entry_prem", 0.0))
        p["shares"] = want; p["orig_qty"] = want; p["entry_prem"] = round((cur * old + add * px) / want, 4)
        marks[leg["id"]] = {"entry": p["entry_prem"], "entry_dt": p.get("open_dt", today), "mark": px, "asof": now, "spot": px,
                            "structure": leg["structure"], "premium_kind": p["premium_kind"], "mult": 1, "shares": want}
        log(leg["id"], p["sym"], "buy" if long_ else "sell", side, add, "sh", px, "equity",
            f"TWAP {N}/{TR} - {'bought' if long_ else 'shorted'} {add} @ {px:.2f} -> {want}/{tgt}", round(add * px))
        print(f"  {leg['id']}: {N}/{TR} +{add} @ {px:.2f} = {want}/{tgt} sh ({side})")

    # ---- futures SPREAD (value = fx_a*A - ratio2*fx_b*B; e.g. short BTP / long 0.8 Bund) - one position, both legs priced off IBKR ----
    def handle_fspread(leg):
        pid = leg["id"]; p = by_id.get(pid)
        if frozen(p):
            print(f"  {pid}: {N}/{TR} NO ADD - {frozen(p)}"); return
        # BOTH legs must be trading NOW: price at the last 1-min bar where both printed, and refuse if that bar is stale.
        # (2026-09-24: Euro-BTP stops at 19:00 CET = 13:00 ET; tranches 7-10 were "filled" off a frozen BTP print while the
        # Bund kept moving - fills that could not have happened. Cumulative sizing catches up once both legs trade again.)
        try:
            import ib_fetch, pandas as _pd
            _ib, _ = ib_fetch.connect(client_id=79)
            try:
                px, t_sync, a, b = ib_fetch.spread_sync(_ib, leg, duration="1 D", bar="1 min", with_legs=True)
            finally:
                _ib.disconnect()
        except Exception as e:
            px = t_sync = a = b = None; print(f"  {pid}: IBKR error {e}")
        if px is None:
            print(f"  {pid}: no bar where both legs traded - skip tranche {N}, will catch up"); return
        age = (_pd.Timestamp.now() - _pd.Timestamp(t_sync)).total_seconds() / 60
        if age > 20:
            print(f"  {pid}: legs last traded TOGETHER at {t_sync:%H:%M} ET ({age:.0f} min ago) - one market is closed; "
                  f"skip tranche {N}, will catch up when both trade"); return
        fa, fb, r2 = float(leg.get("fx_a", 1)), float(leg.get("fx_b", 1)), float(leg.get("ratio2", 1))
        short = leg.get("dir", "short") == "short"
        tgt = int(leg["target_ct"]); cur = int(p.get("contracts", 0)) if p else 0; want = rhu(tgt * N / TR); add = want - cur
        if add <= 0:
            print(f"  {pid}: {N}/{TR} want {want} have {cur} (no add)"); return
        if p is None:
            p = {"id": pid, "ticker": leg["ticker"], "contract": leg["contract"], "contract2": leg["contract2"], "fx_a": fa, "fx_b": fb, "ratio2": r2,
                 "sym": leg["sym"], "side": "Short" if short else "Long", "structure": "short_index" if short else "long_equity",
                 "asset_class": "future", "contracts": 0, "shares": 0, "mult": float(leg.get("mult", 1000)), "premium_kind": "credit" if short else "debit",
                 "entry_prem": 0.0, "open_dt": today, "status": "filled", "realized": 0, "orig_qty": 0, "tp_fired": [], "cl_fired": [],
                 "ladder_exempt": True, **{k: leg[k] for k in ("margin_per", "fm_margin", "feed", "horizon_d", "horizon_src", "note") if leg.get(k) is not None}}
            positions.append(p); by_id[pid] = p
        old = float(p.get("entry_prem", 0.0))
        if p.get("fm_ladder"): p["fm_ladder"]["base_qty"] = want
        p["contracts"] = want; p["shares"] = want; p["orig_qty"] = want; p["entry_prem"] = round((cur * old + add * px) / want, 4)
        marks[pid] = {"entry": p["entry_prem"], "entry_dt": p.get("open_dt", today), "mark": px, "asof": now, "spot": px, "structure": p["structure"],
                      "premium_kind": p["premium_kind"], "mult": p["mult"], "contracts": want}
        log(pid, p["sym"], "sell" if short else "buy", p["side"], add, "ct", px, "future",
            f"TWAP {N}/{TR} - {'sold' if short else 'bought'} {add} spread units @ {px} ({leg['contract']} {a} / {leg['contract2']} {b} x {r2}) -> {want}/{tgt}",
            round(add * abs(fa * a) * float(leg.get("mult", 1000))))
        print(f"  {pid}: {N}/{TR} +{add} @ {px} = {want}/{tgt} spread units ({p['side']})")

    _only = set(x for x in args.only.split(",") if x)
    from bt_rules import PAUSED_FEEDS
    import feeds as _feeds
    for leg in plan.get("legs", []):
        if _only and leg["id"] not in _only: continue
        _f = _feeds.feed_of(leg)
        if _f in PAUSED_FEEDS:                       # desk pause (bt_rules.PAUSED_FEEDS) - never fills, whatever planner built the leg
            print(f"  {leg.get('id')}: feed '{_f}' is PAUSED on the desk - skip"); continue
        s = leg["structure"]
        if s in ("long_equity", "short_index"): handle_stock(leg)
        elif s in VERTICALS or s in ("long_call", "long_put"): handle_option(leg)
        elif s == "ratio_pair": handle_ratio(leg)
        elif s in ("futures_long", "futures_short"): handle_future(leg)
        elif s == "futures_spread": handle_fspread(leg)
        else: print(f"  {leg.get('id')}: unknown structure '{s}' — skip")

    if args.dry:
        print(f"deploy_kelly_tranche {N}/{TR} DRY-RUN — no writes ({now})"); return
    POS.write_text(json.dumps(positions, ensure_ascii=False, indent=1), encoding="utf-8")
    MK.write_text(json.dumps(marks, ensure_ascii=False, indent=1), encoding="utf-8")
    OL.write_text(json.dumps(olog, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"deploy_kelly_tranche {N}/{TR} done at {now}")


def _locked(fn):
    """ONE tranche at a time (2026-09-24: the laptop woke at 11:05 and Windows launched the missed 10:28 and 10:58 tranches in the same
    second - two writers on option_positions.json; one lost its output entirely). A lock file serialises them; a lock older than
    10 minutes is a dead run and is broken."""
    import os, time
    lk = D / "deploy_tranche.lock"; t0 = time.time()
    while True:
        try:
            fd = os.open(str(lk), os.O_CREAT | os.O_EXCL | os.O_WRONLY); os.write(fd, str(os.getpid()).encode()); os.close(fd); break
        except FileExistsError:
            try:
                if time.time() - lk.stat().st_mtime > 600: lk.unlink(); continue
            except FileNotFoundError:
                continue
            if time.time() - t0 > 300: print("deploy_kelly_tranche: another tranche still holds the lock after 5 min - giving up"); return
            time.sleep(2)
    try:
        fn()
    finally:
        try: lk.unlink()
        except FileNotFoundError: pass

if __name__ == "__main__":
    _locked(main)
