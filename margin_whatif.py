"""margin_whatif.py -> web/data/margin_whatif.json — IBKR's OWN margin numbers for every open desk trade (Brad 2026-10-05).

For each trade in the model book we send IBKR a WHAT-IF order (order.whatIf = True: IBKR computes the margin impact and
returns it; nothing is transmitted, nothing can fill) and record the initial / maintenance margin it would require.
Spreads, pairs and buy-writes go in as ONE combo order (BAG) wherever IBKR accepts one, so the hedge credit IBKR really
gives is counted; cross-exchange pairs (ES/FDAX, Gilt/Bund) are asked leg by leg - IBKR gives no offset across exchanges.

READ THIS BEFORE QUOTING THE NUMBERS
- They are computed under the rules of the CONNECTED IBKR account: a Reg T margin account (not Portfolio Margin) with
  ~USD 100 equity and no positions. Each trade is therefore margined STANDALONE, as if it were the whole account - IBKR's
  house concentration charge (30% on single names / shorts) bites harder than it would inside a diversified $1.25M book,
  and no offsets ACROSS trades are counted. The book total is a sum of standalone requirements = an upper-bound reading.
- The "order would be rejected" text IBKR returns (equity below the requirement) is expected and ignored: the margin
  figures still come back with it.

    C:/Python314/python.exe margin_whatif.py            # all open trades
    C:/Python314/python.exe margin_whatif.py --id X     # one position id (debug)
Client id 48. Skips cleanly (keeps the last file) when TWS port 7496 is closed.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import argparse, asyncio, json, math, socket, sys
from datetime import datetime
from math import gcd
from pathlib import Path

import ib_fetch                                   # sets up the event loop for ib_async on Py 3.14
from ib_fetch import parse_contract, _SPEC_EXCH, _CCY, _TCLASS, _SYM
from ib_async import IB, Contract, ComboLeg, Stock, Option, Future, FuturesOption, MarketOrder, TagValue

BASE = Path(__file__).resolve().parent
D = BASE / "web" / "data"
OUT = D / "margin_whatif.json"
CLIENT_ID, PORT, NAV = 48, 7496, 1_250_000
UNSET = 1e300                                     # IBKR's "no value" is DBL_MAX

ap = argparse.ArgumentParser(); ap.add_argument("--id"); a = ap.parse_args()


def port_open():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=2): return True
    except OSError:
        return False


def f(x):
    try:
        v = float(x)
        return None if (math.isnan(v) or abs(v) >= UNSET) else v
    except (TypeError, ValueError):
        return None


# ───────────────────────── group the book into trades (the same units the Desk shows) ─────────────────────────
pos = [p for p in json.loads((D / "option_positions.json").read_text(encoding="utf-8"))
       if not p.get("closed") and not p.get("pending") and int(p.get("contracts") or p.get("shares") or 0) > 0]
marks = json.loads((D / "option_marks.json").read_text(encoding="utf-8"))
if a.id: pos = [p for p in pos if p["id"] == a.id or p.get("pair_ladder") == a.id]

trades, used = [], set()
for p in pos:
    if p["id"] in used: continue
    if p.get("pair_ladder"):                                        # stock/ETF ratio pair: both legs as one trade
        legs = [q for q in pos if q.get("pair_ladder") == p["pair_ladder"]]
        trades.append({"name": p["pair_ladder"], "kind": "pair", "legs": legs}); used |= {q["id"] for q in legs}
    elif p["id"].endswith("_bw_stk") or p["id"].endswith("_bw_cc"):  # buy-write: stock + short call as one trade
        root = p["id"].rsplit("_", 1)[0]
        legs = [q for q in pos if q["id"].startswith(root + "_")]
        trades.append({"name": f'{p["ticker"]} buy-write', "kind": "buywrite", "legs": legs}); used |= {q["id"] for q in legs}
    else:
        trades.append({"name": p.get("sym", p["id"]).split(" - ")[0][:60], "kind": "single", "legs": [p]}); used.add(p["id"])


def qty(p): return int(p.get("contracts") or p.get("shares") or 0)
def mark(p): return f((marks.get(p["id"]) or {}).get("mark"))
def is_short(p): return p.get("side") == "Short" or p.get("structure") in ("short_index", "short_call", "short_put")


def cash_basis(p):
    """what the Risk tab counts today for a security: market value (shares x price, contracts x mult x premium)."""
    m = mark(p)
    if m is None or p.get("asset_class") in ("future", "future_option"): return None
    return abs(qty(p) * m * (float(p.get("mult") or 100) if p.get("expiry") else 1))


# ───────────────────────── IBKR contracts ─────────────────────────
ib = None
def q1(c):
    r = ib.qualifyContracts(c)
    return r[0] if r else None


def stock(sym): return q1(Stock(ib_fetch._SYM_MAP.get(sym, sym), "SMART", "USD"))


def option(p, strike, right):
    return q1(Option(p["ticker"], p["expiry"].replace("-", ""), float(strike), right, "SMART", multiplier="100", currency="USD"))


def fop(p, strike, right):
    return q1(FuturesOption(p["ticker"], p["expiry"].replace("-", ""), float(strike), right, p.get("fop_exch", "CBOT"),
                            tradingClass=p["fop_class"], multiplier=str(p.get("fop_mult", p.get("mult", 1000)))))


def future(code):
    root, ym = parse_contract(code); exch = _SPEC_EXCH[root]; ccy = _CCY.get(exch, "USD")
    c = q1(Future(_SYM.get(root, root), ym, exch, currency=ccy, tradingClass=_TCLASS.get(root, root))) or \
        q1(Future(_SYM.get(root, root), ym, exch, currency=ccy))
    if c is not None and exch == "ICEEU":                           # ICE expiry string is rejected on re-send: go by conId
        c = Contract(secType="FUT", conId=c.conId, exchange=exch, currency=ccy, multiplier=c.multiplier, symbol=c.symbol)
    return c


def bag(symbol, exch, ccy, legs):
    """legs = [(contract, ratio, 'BUY'/'SELL')]"""
    return Contract(secType="BAG", symbol=symbol, exchange=exch, currency=ccy,
                    comboLegs=[ComboLeg(conId=c.conId, ratio=r, action=act, exchange=exch) for c, r, act in legs])


def whatif(c, action, n, nonguar=False):
    """IBKR what-if (never transmits). Returns (init, maint, note). nonguar: SMART stock combos must be flagged non-guaranteed."""
    msgs = []
    def onerr(reqId, code, msg, contract): msgs.append((code, msg))
    ib.errorEvent += onerr
    try:
        o = MarketOrder(action, n, tif="DAY")
        if nonguar: o.smartComboRoutingParams = [TagValue("NonGuaranteed", "1")]
        st = ib.run(asyncio.wait_for(ib.whatIfOrderAsync(c, o), 20))
    except Exception as e:
        st = None; msgs.append((0, f"timeout/err: {e}"))
    finally:
        ib.errorEvent -= onerr
    ib.sleep(0.3)
    init = f(getattr(st, "initMarginChange", None)) if st else None
    maint = f(getattr(st, "maintMarginChange", None)) if st else None
    elv = f(getattr(st, "equityWithLoanChange", None)) if st else None
    paid = max(0.0, -(elv or 0.0))                                  # premium paid (+commission): cash that leaves loan value
    if init is not None and maint is not None: init += paid; maint += paid
    # code 201 "order rejected ... equity must exceed the initial margin" = the tiny connected account; margin still returned
    bad = [m for code, m in msgs if code not in (201, 10349, 2104, 2106, 2107, 2108, 2158)]
    return init, maint, ("; ".join(bad)[:200] if (init is None or maint is None) else "")


def legs_whatif(parts):
    """sum of standalone what-ifs: parts = [(contract, action, n)]"""
    ti = tm = 0.0; notes = []
    for c, act, n in parts:
        if c is None: return None, None, "contract not found on IBKR"
        i, m, note = whatif(c, act, n)
        if i is None or m is None: return None, None, note or "no margin returned"
        ti += i; tm += m
    return ti, tm, ""


def run_trade(t):
    L = t["legs"]
    if t["kind"] == "pair":                                         # stock pair as one SMART combo
        A, B = (L[0], L[1]) if not is_short(L[0]) else (L[1], L[0])
        ca, cb = stock(A["ticker"]), stock(B["ticker"])
        if ca is None or cb is None: return None, None, "stock not found", "-"
        g = gcd(qty(A), qty(B))
        i, m, note = whatif(bag(",".join(sorted([ca.symbol, cb.symbol])), "SMART", "USD", [(ca, qty(A) // g, "BUY"), (cb, qty(B) // g, "SELL")]), "BUY", g, nonguar=True)
        if i is not None: return i, m, note, "combo"
        i, m, note = legs_whatif([(ca, "BUY", qty(A)), (cb, "SELL", qty(B))])
        return i, m, note, "legs (combo refused)"
    if t["kind"] == "buywrite":
        stk = next(q for q in L if q["id"].endswith("_bw_stk")); cc = next((q for q in L if q["id"].endswith("_bw_cc")), None)
        cs = stock(stk["ticker"])
        if cc is None: i, m, note = whatif(cs, "BUY", qty(stk)); return i, m, note, "stock only"
        co = option(cc, cc["strike"], "C")
        if cs is None or co is None: return None, None, "contract not found", "-"
        if qty(stk) == 100 * qty(cc):
            i, m, note = whatif(bag(stk["ticker"], "SMART", "USD", [(cs, 100, "BUY"), (co, 1, "SELL")]), "BUY", qty(cc))
            if i is not None: return i, m, note, "combo"
        i, m, note = legs_whatif([(cs, "BUY", qty(stk)), (co, "SELL", qty(cc))])
        return i, m, note + " (legs: covered-call credit may be missing)" if note else "", "legs"
    p = L[0]; s = p.get("structure"); ac = p.get("asset_class")
    if ac == "future":
        c1 = future(p["contract"]); n1 = qty(p)
        act1 = "SELL" if is_short(p) else "BUY"
        if not p.get("contract2"):
            i, m, note = whatif(c1, act1, n1) if c1 else (None, None, "contract not found")
            return i, m, note, "outright"
        c2 = future(p["contract2"])
        if c1 is None or c2 is None: return None, None, "contract not found", "-"
        mA = float(c1.multiplier or p.get("mult") or 1); mB = float(c2.multiplier or 1)
        n2 = max(1, round(n1 * float(p.get("ratio2", 1)) * mA / mB))   # leg-B lots as the desk booked them (ES 2 / FDAX 1, ZN 14 / ZB 8)
        act2 = "BUY" if act1 == "SELL" else "SELL"
        if c1.exchange == c2.exchange:                               # same exchange: try IBKR's own spread margin first
            g = gcd(n1, n2)
            for sym in dict.fromkeys([c1.symbol, ",".join(sorted([c1.symbol, c2.symbol]))]):
                i, m, note = whatif(bag(sym, c1.exchange, c1.currency, [(c1, n1 // g, "BUY"), (c2, n2 // g, "SELL")]), act1, g)
                if i is not None: return i, m, note, f"combo {n1}:{n2}"
        i, m, note = legs_whatif([(c1, act1, n1), (c2, act2, n2)])
        return i, m, note, f"legs {n1}:{n2}" + (" (cross-exchange: no offset)" if c1.exchange != c2.exchange else " (spread credit NOT counted: IBKR combo not defined)")
    if ac == "future_option" or p.get("fop_class"):
        mk = fop
        und, exch, ccy = p["ticker"], p.get("fop_exch", "CBOT"), "USD"
    else:
        mk = option
        und, exch, ccy = p["ticker"], "SMART", "USD"
    two = {"call_spread": (("long_strike", "C", "BUY"), ("short_strike", "C", "SELL")),
           "put_spread": (("long_strike", "P", "BUY"), ("short_strike", "P", "SELL")),
           "bull_put_spread": (("short_strike", "P", "SELL"), ("long_strike", "P", "BUY")),
           "bear_call_spread": (("short_strike", "C", "SELL"), ("long_strike", "C", "BUY"))}
    if s in two:
        cs = [(mk(p, p[k], r), act) for k, r, act in two[s]]
        if any(c is None for c, _ in cs): return None, None, "option leg not found", "-"
        i, m, note = whatif(bag(und, exch, ccy, [(c, 1, act) for c, act in cs]), "BUY", qty(p))
        if i is not None: return i, m, note, "combo"
        i, m, note = legs_whatif([(c, act, qty(p)) for c, act in cs])
        return i, m, note, "legs"
    if s in ("long_call", "long_put", "short_call", "short_put"):
        c = mk(p, p.get("strike") or p.get("long_strike") or p.get("short_strike"), "C" if "call" in s else "P")
        i, m, note = whatif(c, "SELL" if s.startswith("short") else "BUY", qty(p)) if c else (None, None, "option not found")
        return i, m, note, "single"
    if s in ("long_equity", "short_index"):
        c = stock(p["ticker"])
        i, m, note = whatif(c, "SELL" if is_short(p) else "BUY", qty(p)) if c else (None, None, "stock not found")
        return i, m, note, "single"
    return None, None, f"structure {s} not mapped", "-"


if not port_open():
    print(f"margin_whatif: TWS port {PORT} closed - kept the last {OUT.name}"); sys.exit(0)

import logging
class _Quiet(logging.Filter):      # IBKR answers every what-if with "order rejected: equity must exceed the margin" (code 201) on the tiny
    def filter(self, rec):         # connected account - expected, the margin still comes back; keep it out of hourly_update.log
        m = rec.getMessage()
        return not ("Error 201" in m or "Error 10349" in m or "Error 10090" in m or "orderStatus: No order found" in m)
for _n in ("ib_async.wrapper", "ib_async.client", "ib_async.ib"):
    logging.getLogger(_n).addFilter(_Quiet())
ib = IB(); ib.RaiseRequestErrors = False
ib.connect("127.0.0.1", PORT, clientId=CLIENT_ID, timeout=20, readonly=False)   # what-if needs a non-read-only session; this script never places orders
acct = {v.tag: f(v.value) for v in ib.accountSummary() if v.tag in ("NetLiquidation", "MaintMarginReq", "InitMarginReq", "ExcessLiquidity")}
rows = []
for t in trades:
    try:
        i, m, note, how = run_trade(t)
    except Exception as e:
        i, m, note, how = None, None, f"error: {e}"[:200], "-"
    cb = [cash_basis(q) for q in t["legs"]]
    cash = sum(x for x in cb if x is not None) if all(x is not None for x in cb) else None
    if "trading permissions" in (note or ""): note = "not priced: the connected IBKR account has no permission for this exchange (ICE Europe gilts)"
    rows.append({"name": t["name"], "kind": t["kind"], "ids": [q["id"] for q in t["legs"]], "how": how,
                 "init": round(i) if i is not None else None, "maint": round(m) if m is not None else None,
                 "maint_pct_nav": round(m / NAV * 100, 2) if m is not None else None,
                 "cash_basis": round(cash) if cash is not None else None, "note": note})
    print(f"  {t['name'][:40]:40} {how:28} init {rows[-1]['init']}  maint {rows[-1]['maint']}  {note}")
n_open = len(ib.reqAllOpenOrders())
ib.disconnect()

ok = [r for r in rows if r["maint"] is not None]
tot_i = sum(r["init"] for r in ok); tot_m = sum(r["maint"] for r in ok)
out = {"asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "nav": NAV, "source": "IBKR what-if (whatIf=True orders, never transmitted)",
       "account_rules": "Reg T margin account, ~USD 100 equity, no positions: each trade margined STANDALONE; IBKR house concentration applies per trade; no cross-trade offsets",
       "connected_account": {k: v for k, v in acct.items()}, "open_orders_after": n_open,
       "rows": sorted(rows, key=lambda r: -(r["maint"] or 0)),
       "tot": {"init": tot_i, "maint": tot_m, "init_pct": round(tot_i / NAV * 100, 1), "maint_pct": round(tot_m / NAV * 100, 1),
               "excess_liq": NAV - tot_m, "avail_funds": NAV - tot_i, "cushion_pct": round((NAV - tot_m) / NAV * 100, 1),
               "n": len(rows), "n_ok": len(ok)}}
if a.id:
    print(json.dumps(out["tot"], indent=1)); sys.exit(0)
OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")
print(f"margin_whatif: {len(ok)}/{len(rows)} trades priced by IBKR - maint ${tot_m:,} ({out['tot']['maint_pct']}% NAV), init ${tot_i:,}; open orders after = {n_open}")
