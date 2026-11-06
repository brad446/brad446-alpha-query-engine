"""
order_stage.py - Level 1 order staging, PAPER ONLY (Brad 2026-11-06: 'yes build level 1, paper first').

Builds a complete bracket (limit entry + target + stop) for today's Flash Report trade-tier ideas and puts it in TWS UNTRANSMITTED. Nothing goes to
market unless a person clicks Transmit in TWS. This script cannot transmit: every order passes through _place(), the only placeOrder call in the
file, which refuses any order not marked untransmitted; after placing, any order that reached the exchange is cancelled and reported.

PAPER ONLY: the port must be a paper port and every managed account a paper account (DU/DF), or it stops before placing anything. There is no
live switch. Pointing this at the live account needs a code change and Brad's separate sign-off. Levels 2 and 3 are not built.

v1 covers US stocks and ETFs. Futures and option structures are refused and listed; --as-stock stages an option idea as stock at the same
notional, which is a DIFFERENT RISK from the recommended structure.

    python order_stage.py --dry-run                     plan only, no connection, prices from the idea (not tradeable)
    python order_stage.py --syms FCX,AME --as-stock     stage on the paper TWS (port 7497)

Kill switch: a file named STOP_ORDERS in this folder refuses everything. Journal: live/paper_stage/<date>.json (never web/).
Run tests: python tests_order_stage.py
"""
import argparse, asyncio, json, math, sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).parent
IDEAS = ROOT / "candidates" / "primary_ideas.json"
JOURNAL = ROOT / "live" / "paper_stage"
KILL = ROOT / "STOP_ORDERS"

PAPER_PORTS = (7497, 4002)      # TWS paper, Gateway paper
PAPER_PREFIX = ("DU", "DF")     # IBKR paper accounts (DF = paper advisor master)
CLIENT_ID = 81
MAX_ORDER_FRAC = 0.075          # no single entry above the Brier cap, 7.5% of NLV
MAX_TOTAL_FRAC = 0.40           # all tickets in one run
MAX_TICKETS = 10
MAX_MOVE_PCT = 5.0              # the quote has moved this far from the idea's close: the study no longer describes this entry
MAX_SPREAD_PCT = 1.0            # bid/ask wider than this: no sensible limit price
MIN_PRICE = 1.0
HOUSE_STOP_PCT = 6.0            # used when the study has no measured fail level, or one too close to work as a stop
MIN_STOP_PCT = 2.0              # a high-win study's fail level can sit 0.2% from entry (MUB, CVS on Nov 5): normal noise would hit it
MAX_DAILY_LOSS_FRAC = 0.02      # account down this much today: stage nothing
MAX_IDEA_AGE_DAYS = 4           # calendar days, so a Friday idea is still good on Monday; older = stale
TRANSMITTED = {"Submitted", "PreSubmitted", "Filled", "PartiallyFilled", "ApiPending"}


class Refused(Exception):
    pass


def kill_switch_on():
    return KILL.exists()


def check_port(port):
    if port not in PAPER_PORTS:
        raise Refused(f"port {port} is not a paper port {PAPER_PORTS}: paper only")


def check_accounts(accounts):
    accounts = [a for a in accounts if a]
    if not accounts:
        raise Refused("TWS reported no accounts")
    bad = [a for a in accounts if not a.startswith(PAPER_PREFIX)]
    if bad:
        raise Refused(f"{len(bad)} non-paper account(s) on this connection: paper only")
    return sorted(accounts, key=lambda a: a.startswith("DF"))[0]     # trade in a DU account, never the DF master


def load_ideas():
    if not IDEAS.exists():
        raise Refused(f"{IDEAS.name} is missing: run flash.py first")
    return json.loads(IDEAS.read_text(encoding="utf-8"))["ideas"]


def plan_ticket(idea, quote, nlv, today, as_stock=False, allow_add=False):
    """pure: an idea + a quote {bid, ask, delayed} + NLV -> a ticket dict, or raises Refused with the reason."""
    sym, direction = idea["sym"], idea["dir"]
    L = direction == "long"
    if idea.get("tier") != "trade":
        raise Refused("watch tier: " + ("; ".join(idea.get("why") or []) or "did not clear the desk rules"))
    size = float(idea.get("blend") or 0)
    if size <= 0:
        raise Refused("desk Brier size is 0: no trade")
    if "=" in sym or "^" in sym or "/" in sym:
        raise Refused("futures and index symbols are not in v1")
    struct = str(idea.get("struct") or "")
    is_stock = struct.lower().startswith(("long stock", "short stock"))
    if not is_stock and not as_stock:
        raise Refused(f"structure is '{struct}': options are not in v1 (--as-stock stages stock instead, a different risk)")
    if idea.get("held") and not allow_add:
        raise Refused("already held: --allow-add to stage an add")
    asof = str(idea.get("asof") or "")[:10]
    try:
        age = (today - date.fromisoformat(asof)).days
    except ValueError:
        raise Refused("idea has no session date")
    if age > MAX_IDEA_AGE_DAYS or age < 0:
        raise Refused(f"idea is from {asof}: stale")
    bid, ask = quote.get("bid"), quote.get("ask")
    if not (bid and ask and bid > 0 and ask >= bid and math.isfinite(bid) and math.isfinite(ask)):
        raise Refused("no live bid/ask (market closed?)")
    mid = (bid + ask) / 2
    if mid < MIN_PRICE:
        raise Refused(f"price {mid:.2f} is under {MIN_PRICE:.2f}")
    if (ask - bid) / mid * 100 > MAX_SPREAD_PCT:
        raise Refused(f"bid/ask {bid:.2f}/{ask:.2f} is wider than {MAX_SPREAD_PCT:.1f}%")
    px = float(idea["px"])
    if abs(mid / px - 1) * 100 > MAX_MOVE_PCT:
        raise Refused(f"quote {mid:.2f} is more than {MAX_MOVE_PCT:.0f}% from the idea's {px:.2f}")
    frac = min(size, MAX_ORDER_FRAC)
    limit = round(mid, 2)
    qty = math.floor(nlv * frac / limit)
    if qty < 1:
        raise Refused("size rounds to 0 shares")
    target = round(float(idea["target"]), 2)
    fail = idea.get("fail")
    house = limit * (1 - HOUSE_STOP_PCT / 100 if L else 1 + HOUSE_STOP_PCT / 100)
    measured = bool(fail) and (limit - float(fail) if L else float(fail) - limit) / limit * 100 >= MIN_STOP_PCT
    stop = round(float(fail) if measured else house, 2)
    if L and not stop < limit < target or not L and not target < limit < stop:
        raise Refused(f"levels no longer line up: stop {stop}, entry {limit}, target {target}")
    return dict(sym=sym, dir=direction, action="BUY" if L else "SELL", exit_action="SELL" if L else "BUY", qty=qty, limit=limit, target=target,
                stop=stop, stop_src="study" if measured else "house", notional=round(qty * limit), frac=round(qty * limit / nlv, 4), risk=round(qty * abs(limit - stop)),
                time_exit=idea.get("t_exit"), hold=idea.get("h"), struct=struct, as_stock=not is_stock, src=" + ".join(idea.get("srcs") or []),
                signal=idea.get("signal"), win=idea.get("win"), base=idea.get("base"), delayed=bool(quote.get("delayed")),
                ref=f"AQI-STG-{today:%Y%m%d}-{sym}-{direction[0].upper()}")


def apply_caps(tickets):
    """largest-risk ideas are already ranked first by the Flash Report: keep them until a cap is hit."""
    kept, cut, total = [], [], 0.0
    for t in tickets:
        if len(kept) >= MAX_TICKETS:
            cut.append((t["sym"], f"over the {MAX_TICKETS}-ticket cap"))
        elif total + t["frac"] > MAX_TOTAL_FRAC:
            cut.append((t["sym"], f"over the {MAX_TOTAL_FRAC:.0%} total cap"))
        else:
            kept.append(t); total += t["frac"]
    return kept, cut


def _place(ib, contract, order):
    """THE ONLY placeOrder IN THIS FILE."""
    if order.transmit is not False:
        raise Refused("refusing an order with transmit set")
    return ib.placeOrder(contract, order)


def build_bracket(ib, t, account):
    from ib_async import LimitOrder, StopOrder
    common = dict(account=account, orderRef=t["ref"], transmit=False)
    parent = LimitOrder(t["action"], t["qty"], t["limit"], tif="DAY", orderId=ib.client.getReqId(), **common)
    take = LimitOrder(t["exit_action"], t["qty"], t["target"], tif="GTC", orderId=ib.client.getReqId(), parentId=parent.orderId, **common)
    stop = StopOrder(t["exit_action"], t["qty"], t["stop"], tif="GTC", orderId=ib.client.getReqId(), parentId=parent.orderId, **common)
    return [parent, take, stop]


def stage_ticket(ib, contract, t, account):
    """place the three legs untransmitted, then confirm none reached the market; if one did, cancel all three and say so."""
    trades = [_place(ib, contract, o) for o in build_bracket(ib, t, account)]
    ib.sleep(2)
    leaked = [x for x in trades if x.orderStatus.status in TRANSMITTED]
    if leaked:
        for x in trades:
            ib.cancelOrder(x.order)
        raise Refused(f"{t['sym']}: {[x.orderStatus.status for x in leaked]} - an order went out without a click; all legs cancelled. CHECK TWS NOW.")
    return [x.orderStatus.status for x in trades]


def journal(day, entry):
    JOURNAL.mkdir(parents=True, exist_ok=True)
    fp = JOURNAL / f"{day}.json"
    rows = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else []
    rows.append(entry)
    fp.write_text(json.dumps(rows, indent=1), encoding="utf-8")


def already_staged(day):
    fp = JOURNAL / f"{day}.json"
    if not fp.exists():
        return set()
    return {r["ref"] for r in json.loads(fp.read_text(encoding="utf-8")) if r.get("placed")}


def get_quote(ib, contract, allow_delayed=True):
    ib.reqMarketDataType(3 if allow_delayed else 1)     # 3 = live where entitled, delayed otherwise
    tk = ib.reqMktData(contract, "", False, False)
    ib.sleep(3)
    q = dict(bid=tk.bid, ask=tk.ask, delayed=tk.marketDataType in (3, 4))
    ib.cancelMktData(contract)
    return q


def daily_loss_breached(ib, account, nlv):
    p = ib.reqPnL(account)
    ib.sleep(2)
    v = p.dailyPnL
    ib.cancelPnL(account)
    return v is not None and math.isfinite(v) and v < -MAX_DAILY_LOSS_FRAC * nlv


def show(t):
    tag = " [priced on DELAYED data]" if t.get("delayed") else ""
    alt = " [stock in place of the recommended option structure]" if t["as_stock"] else ""
    print(f"  {t['sym']:6} {t['action']:4} {t['qty']:>6} @ {t['limit']:<9} target {t['target']:<9} stop {t['stop']:<9}({t['stop_src']}) ${t['notional']:>8,} "
          f"({t['frac']:.1%} NLV) risk ${t['risk']:,} | time exit {t['time_exit']} by hand{tag}{alt}")


def run(args, ib_factory=None):
    today = date.today()
    if kill_switch_on():
        raise Refused("STOP_ORDERS file present: nothing staged")
    ideas = load_ideas()
    if args.syms:
        want = {s.strip().upper() for s in args.syms.split(",")}
        ideas = [i for i in ideas if i["sym"] in want]
        missing = want - {i["sym"] for i in ideas}
        if missing:
            print("not on today's list:", ", ".join(sorted(missing)))

    if args.dry_run:
        acc = json.loads((ROOT / "live" / "account.json").read_text(encoding="utf-8"))
        tickets, refused = _plan_all(ideas, lambda i: dict(bid=i["px"], ask=i["px"]), float(acc["nlv"]), today, args)
        _report(tickets, refused, "DRY RUN: priced at the idea's close, no connection, nothing staged")
        return tickets

    check_port(args.port)                               # before any connection opens
    if ib_factory is None:
        asyncio.set_event_loop(asyncio.new_event_loop())   # eventkit needs a loop at import on Python 3.14
        from ib_async import IB
        ib = IB()
    else:
        ib = ib_factory()
    ib.connect("127.0.0.1", args.port, clientId=CLIENT_ID, timeout=20, readonly=False)
    try:
        account = check_accounts(ib.managedAccounts())
        vals = {v.tag: v.value for v in ib.accountSummary(account)}
        nlv = float(vals["NetLiquidation"])
        if daily_loss_breached(ib, account, nlv):
            raise Refused(f"account is down more than {MAX_DAILY_LOSS_FRAC:.0%} today: nothing staged")
        from ib_async import Stock
        contracts = {}
        def q(i):
            c = Stock(i["sym"], "SMART", "USD")
            if not ib.qualifyContracts(c):
                return {}
            contracts[i["sym"]] = c
            return get_quote(ib, c)
        tickets, refused = _plan_all(ideas, q, nlv, today, args)
        done = already_staged(today.isoformat()) | {x.order.orderRef for x in ib.openTrades()}
        staged = []
        for t in tickets:
            if t["ref"] in done:
                refused.append((t["sym"], "already staged today")); continue
            status = stage_ticket(ib, contracts[t["sym"]], t, account)
            journal(today.isoformat(), dict(t, placed=True, status=status, account=account, at=datetime.now().isoformat(timespec="seconds")))
            staged.append(t)
        _report(staged, refused, f"STAGED, UNTRANSMITTED, on paper account {account[:2]}****")
        return staged
    finally:
        ib.disconnect()


def _plan_all(ideas, quote_for, nlv, today, args):
    tickets, refused = [], []
    for i in ideas:
        if i["tier"] != "trade" or "=" in i["sym"]:      # no quote needed to refuse these
            q = {}
        else:
            q = quote_for(i)
        try:
            tickets.append(plan_ticket(i, q, nlv, today, args.as_stock, args.allow_add))
        except Refused as e:
            refused.append((i["sym"], str(e)))
    kept, cut = apply_caps(tickets)
    return kept, refused + cut


def _report(tickets, refused, title):
    print(title)
    for t in tickets:
        show(t)
    if tickets:
        print(f"  total ${sum(t['notional'] for t in tickets):,} ({sum(t['frac'] for t in tickets):.1%} NLV), risk to stops ${sum(t['risk'] for t in tickets):,}")
    if refused:
        print("not staged:")
        for s, why in refused:
            print(f"  {s:6} {why}")


def main():
    ap = argparse.ArgumentParser(description="Stage today's Flash Report trades in the PAPER TWS, untransmitted.")
    ap.add_argument("--port", type=int, default=7497)
    ap.add_argument("--syms", help="comma list; default = every trade-tier idea")
    ap.add_argument("--as-stock", action="store_true", help="stage an option idea as stock at the same notional (a different risk)")
    ap.add_argument("--allow-add", action="store_true", help="allow an add to a name already held")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    try:
        run(a)
    except Refused as e:
        sys.exit(f"REFUSED: {e}")


if __name__ == "__main__":
    main()
