"""live_sync.py -> live/ - the LIVE vehicle's record, read from the IBKR professional account (Brad 2026-10-21: live trading from 2026-10-22,
firm proprietary capital, every order placed by Brad in TWS). READ-ONLY connection (client id 35): nothing here can place, modify or cancel an order.

Writes (repo root, NOT web/ - the research site is public; only the gated terminal shows these):
  live/account.json    latest snapshot: net liquidation, cash, gross position value, margin, excess liquidity, today's P&L (account number masked)
  live/nav.json        every snapshot appended - the live NAV curve (includes any deposits / withdrawals: they are not separated yet)
  live/positions.json  every open position with IBKR's own mark, avg cost, market value, unrealized P&L, % of NLV, first fill date, research tag
  live/fills.json      EVERY execution since go-live, de-duplicated by execId, with commission and IBKR's realized P&L per fill - the ledger of record
  live/tags.json       hand-kept: which research feed / protocol each trade came from ({"<symbol or conId>": {"feed": ..., "note": ...}})
IBKR returns the current day's executions only, so this runs every pass (hourly + every 15 min + nightly); a missed day is re-pulled from TWS's
trade log only if TWS keeps it, so do not skip days.
   python live_sync.py            (exits 0 with a note when TWS is not reachable)
"""
import json, sys
from datetime import datetime, timezone
from pathlib import Path
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import ib_fetch                                                  # sets up the asyncio loop ib_async needs
from ib_async import IB, Forex, Contract

LIVE = BASE / "live"; LIVE.mkdir(exist_ok=True)
GO_LIVE = "2026-10-22"
def jl(n, d):
    try: return json.loads((LIVE / n).read_text(encoding="utf-8"))
    except Exception: return d
def jw(n, o): (LIVE / n).write_text(json.dumps(o, indent=1, default=str), encoding="utf-8")
def num(x):
    try: v = float(x); return None if v != v or abs(v) > 1e300 else v
    except Exception: return None
def mask(a): a = str(a or ""); return (a[:1] + "*" * max(0, len(a) - 5) + a[-4:]) if len(a) > 5 else "****"

def _store_close(sym):
    """last completed session in the IBKR bar store (ibkr_bars.py): (close, date) or None"""
    try:
        import pandas as pd
        d = pd.read_pickle(BASE / "cache" / "ibkr_bars" / f"{sym}.pkl")
        return float(d["Close"].iloc[-1]), str(d.index[-1])[:10]
    except Exception: return None


def und_prices(ib, pos, CT, now, store=_store_close):
    """every option's UNDERLYING price from IBKR, on the row: und_price + und_src (pm_margin's stress, buying_power's Reg T rebuild and option_marks' spot all need it).
    An option on a stock we hold is left to live_desk (the held stock's own mark). FOPs get their underlying FUTURE, per contract (SI Dec and SI Mar differ).
    2026-11-07: this was reqMktData(Stock(sym, "SMART", "USD")) under except: pass. ib_async cannot hash a contract without a conId, so it raised ValueError on the
    first name of every pass since go-live, und_price was never written, and pm_margin's total read $0. Now: underlying conId from the option's contract details
    (cached in contracts.json), latest IBKR daily bar by conId (works closed + weekends; in session the forming bar, which is delayed on this account).
    Fallback = the IBKR bar store's last close, labelled and dated. Nothing found: und_price None with the reason in und_src - pm_margin then lists the row as not stressed."""
    held_stk = {q["symbol"] for q in pos if q["sec_type"] == "STK"}
    rows = [q for q in pos if q["sec_type"] == "FOP" or (q["sec_type"] == "OPT" and q["symbol"] not in held_stk)]
    if not rows: return
    done, stalls, saved = {}, 0, ib.RequestTimeout
    ib.RequestTimeout = 15                                       # TWS can stay connected while lookups hang (ib_fetch STALL_N): bounded, and 2 in a row ends the asking
    for q in rows:
        ce = CT.get(str(q["con_id"])) or {}
        if not ce.get("under_con_id") and stalls < 2:
            try:
                cd = ib.reqContractDetails(Contract(conId=q["con_id"])); stalls = 0
                if cd:
                    d = cd[0]; ce = CT.setdefault(str(q["con_id"]), {})
                    ce.update({"under_con_id": d.underConId, "under_sec_type": d.underSecType, "under_symbol": d.underSymbol, "under_exchange": d.contract.exchange})
            except Exception as e:
                stalls += 1; print(f'live_sync: {q["symbol"]} underlying lookup failed - {type(e).__name__}')
        u = ce.get("under_con_id"); sec = ce.get("under_sec_type") or ("STK" if q["sec_type"] == "OPT" else "FUT")
        if u and u not in done and stalls < 2:
            try:
                b = ib.reqHistoricalData(Contract(conId=u, exchange="SMART" if sec == "STK" else ce.get("under_exchange") or ""), endDateTime="", durationStr="5 D",
                                         barSizeSetting="1 day", whatToShow="TRADES", useRTH=sec == "STK", formatDate=1)
                stalls = 0
                if b and num(b[-1].close): done[u] = (num(b[-1].close), f"IBKR daily bar {str(b[-1].date)[:10]}")
            except Exception as e:
                stalls += 1; print(f'live_sync: {q["symbol"]} underlying bars failed - {type(e).__name__}')
        hit = done.get(u)
        if not hit and sec == "STK":                             # a FOP has no store fallback: the store's futures are continuous, not this contract
            st = store(q["symbol"])
            if st: hit = (st[0], f"IBKR bar store close {st[1]} (IBKR did not answer this pass)")
        q["und_price"], q["und_src"] = hit if hit else (None, f"no IBKR price at {now[:16]}: conId {u or 'unknown'}" + (", lookups stalled" if stalls >= 2 else ""))
        if not hit:
            print(f'live_sync: WARNING no underlying price for {q.get("local_symbol") or q["symbol"]} - {q["und_src"]}')
            try:
                import data_events; data_events.record("miss", "live_sync.und_prices", q["symbol"], q["und_src"])
            except Exception: pass
    ib.RequestTimeout = saved


def sync_orders(ib, now, F):
    """live/orders.json - every WORKING order on the login (Brad 2026-10-28: Pending Orders tab). READ ONLY: reqAllOpenOrders lists the
    orders Brad types into TWS too (client 0); nothing here places, modifies or cancels one. IBKR will not serve completed / cancelled
    orders on this connection (reqCompletedOrders times out), so an order that drops off the list is judged by the fills: its permId
    among the fills = 'filled', otherwise 'gone' (cancelled, expired or rejected - IBKR does not say which here)."""
    O = jl("orders.json", {"orders": {}}); day = now[:10]
    try:
        ib.RequestTimeout = 30; live = ib.reqAllOpenOrders(); ib.sleep(1.0)
    except Exception as e:
        O.update(checked=now, ok=False, note=f"open orders not read: {type(e).__name__} {str(e)[:80]}"); jw("orders.json", O)
        print("live_sync: open orders not read -", type(e).__name__); return
    seen = set()
    for t in live:
        c, od, st = t.contract, t.order, t.orderStatus
        k = str(od.permId or f"{od.clientId}-{od.orderId}"); seen.add(k)
        r = O["orders"].setdefault(k, {"first_seen": now})
        legs = [{"con_id": l.conId, "ratio": l.ratio, "action": l.action} for l in (c.comboLegs or [])]
        r.update({"perm_id": od.permId, "con_id": c.conId, "symbol": c.symbol, "local_symbol": c.localSymbol, "sec_type": c.secType,
                  "expiry": c.lastTradeDateOrContractMonth or None, "strike": num(c.strike) or None, "right": c.right or None, "multiplier": c.multiplier or None,
                  "exchange": c.exchange, "currency": c.currency, "legs": legs, "action": od.action, "qty": num(od.totalQuantity), "type": od.orderType,
                  "lmt": num(od.lmtPrice), "aux": num(od.auxPrice), "trail_pct": num(od.trailingPercent), "tif": od.tif, "gtd": od.goodTillDate or None,
                  "outside_rth": bool(od.outsideRth), "parent_id": od.parentId or None, "oca": od.ocaGroup or None, "order_ref": od.orderRef or "",
                  "acct": mask(od.account), "client_id": od.clientId, "status": st.status, "filled": num(st.filled), "remaining": num(st.remaining),
                  "avg_fill": num(st.avgFillPrice), "last_seen": now, "state": "working"})
    fperm = {g.get("perm_id") for g in F["fills"] + F["duplicates"]}
    for k, r in O["orders"].items():
        if k not in seen and r.get("state") == "working":
            r["state"] = "filled" if r.get("perm_id") in fperm else "gone"; r["gone_at"] = now
    # keep what is working + whatever was seen or ended today; older finished orders drop off (the fills ledger keeps the executions)
    O["orders"] = {k: r for k, r in O["orders"].items() if r["state"] == "working" or (r.get("last_seen") or "")[:10] == day or (r.get("gone_at") or "")[:10] == day}
    O.update(checked=now, ok=True, n_working=sum(1 for r in O["orders"].values() if r["state"] == "working"))
    O.pop("note", None); jw("orders.json", O)
    print(f"live_sync: {O['n_working']} working orders")


def main():
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    port = ib_fetch.port_open()
    if not port:
        acc = jl("account.json", {}); acc.update({"connected": False, "checked": now, "note": "TWS / Gateway not reachable - nothing synced"}); jw("account.json", acc)
        print("live_sync: TWS not reachable - nothing synced"); return
    ib = IB()
    try:
        ib.connect("127.0.0.1", port, clientId=35, timeout=20, readonly=True); ib.RequestTimeout = 60
        # an IBKR ADVISOR login manages a master (F...) plus sub-accounts (U...): orders go through the master and are allocated to a
        # sub-account, so the master shows NLV 0 and the executions carry the master's number. The vehicle = the sub-account that holds the
        # positions (else the largest NLV). 2026-10-22: F****3092 master, U****7361 trading, U****4027 empty.
        accts = ib.managedAccounts(); subs = [a for a in accts if not a.startswith("F")] or accts
        summ_all = {}
        for v in ib.accountSummary():
            if v.currency in ("USD", "BASE", ""): summ_all.setdefault(v.account, {})[v.tag] = num(v.value)
        held = {p.account for p in ib.positions()}
        acct = next((a for a in subs if a in held), None) or max(subs, key=lambda a: (summ_all.get(a, {}).get("NetLiquidation") or 0)) if subs else ""
        summ = summ_all.get(acct, {})
        try: ib.reqAccountUpdates(acct); ib.sleep(2.5)                 # IBKR's own marks for this account's positions
        except Exception: pass
        pnl = None
        try:
            p = ib.reqPnL(acct); ib.sleep(2.5); pnl = {"daily": num(p.dailyPnL), "unrealized": num(p.unrealizedPnL), "realized": num(p.realizedPnL)}; ib.cancelPnL(acct)
        except Exception: pass
        port_items = ib.portfolio(acct)
        # 2026-10-23 08:22: the account-update feed timed out right after TWS loaded and came back EMPTY while the account held 5 positions -
        # live_desk then closed every trade. IBKR's position list is the check: retry the feed, then fall back to it (marks from the last sync).
        held_now = [q for q in ib.positions() if q.account == acct and q.position]
        for _ in range(2):
            if not held_now or {q.contract.conId for q in held_now} <= {i.contract.conId for i in port_items}: break   # complete
            try: ib.reqAccountUpdates(acct); ib.sleep(4)
            except Exception: pass
            port_items = ib.portfolio(acct)
        ex = ib.reqExecutions(); ib.sleep(2.0); fills_now = ib.fills()
    except Exception as e:
        acc = jl("account.json", {}); acc.update({"connected": False, "checked": now, "note": f"IBKR error: {str(e)[:160]}"}); jw("account.json", acc)
        print("live_sync: IBKR error -", str(e)[:160]);
        try: ib.disconnect()
        except Exception: pass
        return
    nlv = summ.get("NetLiquidation")
    segs = {}
    try:
        for v in ib.accountValues(acct):
            if v.currency in ("USD", "BASE", "") and v.tag[-2:] in ("-S", "-C") and num(v.value) is not None and v.currency != "BASE":
                segs.setdefault(v.tag[-1], {})[v.tag[:-2]] = num(v.value)
            elif v.tag in ("SettledCashByDate", "WhatIfPMEnabled", "TradingType-S", "DayTradingStatus-S") and v.currency in ("USD", ""):
                segs.setdefault("flags", {})[v.tag] = v.value
    except Exception: pass
    # ---- fills: append-only ledger of record, de-duplicated by execId (IBKR corrections arrive as a new execId with a higher suffix) ----
    F = jl("fills.json", {"go_live": GO_LIVE, "fills": []}); F.setdefault("duplicates", [])
    have = {f["exec_id"] for f in F["fills"]} | {f["exec_id"] for f in F["duplicates"]}; new = 0
    for f in fills_now:
        e, c, cr = f.execution, f.contract, f.commissionReport
        if e.execId in have:
            for g in F["fills"]:                                     # a commission report can land after the first sync - fill it in
                if g["exec_id"] == e.execId and g.get("commission") is None and cr and num(cr.commission) is not None:
                    g["commission"] = num(cr.commission); g["realized_pnl"] = num(cr.realizedPNL)
            continue
        if e.acctNumber and e.acctNumber != acct and not e.acctNumber.startswith("F"): continue     # another sub-account's allocation
        t = f.time.astimezone(timezone.utc) if f.time else None
        F["fills"].append({"exec_id": e.execId, "perm_id": e.permId, "acct": mask(e.acctNumber), "order_ref": e.orderRef or "", "time_utc": t.strftime("%Y-%m-%d %H:%M:%S") if t else None,
                           "time_et": (t.astimezone(datetime.now().astimezone().tzinfo).strftime("%Y-%m-%d %H:%M:%S") if t else None),
                           "con_id": c.conId, "symbol": c.symbol, "local_symbol": c.localSymbol, "sec_type": c.secType, "exchange": e.exchange, "currency": c.currency,
                           "expiry": c.lastTradeDateOrContractMonth or None, "strike": num(c.strike) or None, "right": c.right or None, "multiplier": c.multiplier or None,
                           "side": e.side, "qty": num(e.shares), "price": num(e.price), "avg_price": num(e.avgPrice), "cum_qty": num(e.cumQty),
                           "commission": num(cr.commission) if cr else None, "realized_pnl": num(cr.realizedPNL) if cr else None, "liquidation": bool(e.liquidation)})
        new += 1
    # ADVISOR LOGIN: one fill is reported twice - the master's order (F...) and its allocation to the trading account (U...), with different
    # permIds and execIds. The master may fill in pieces (IWF 24 + 76) where the allocation is one 100, so orders are compared WHOLE: same
    # contract / side / total qty / average price, last print within 5 s -> one is kept (the allocation when known) and the other moves to
    # `duplicates` (audit). Re-run from scratch every sync (idempotent). (2026-10-22: every fill doubled - SPHB, USO, IWD, IWF, CL calendar.)
    pool = F["fills"] + [{k: v for k, v in g.items() if k != "dup_of"} for g in F["duplicates"]]
    rank = lambda gs: min(0 if str(g.get("acct") or "").startswith("U") else (2 if str(g.get("acct") or "").startswith("F") else 1) for g in gs)
    orders = {}
    for g in pool: orders.setdefault((g.get("perm_id"), g.get("sec_type"), g.get("local_symbol"), g.get("side")), []).append(g)
    def summ_o(gs):
        q = sum(g.get("qty") or 0 for g in gs); px = sum((g.get("qty") or 0) * (g.get("price") or 0) for g in gs) / q if q else 0
        return q, round(px, 6), max(g.get("time_utc") or "" for g in gs)
    secs = lambda t: datetime.strptime(t, "%Y-%m-%d %H:%M:%S").timestamp() if t else 0
    dropped, info = set(), {k: summ_o(v) for k, v in orders.items()}
    ks = sorted(orders, key=lambda k: (rank(orders[k]), info[k][2]))
    for i, k in enumerate(ks):
        if k in dropped: continue
        for k2 in ks[i + 1:]:
            if k2 in dropped or k2[0] == k[0] or k2[1:] != k[1:]: continue
            (q1, p1, t1), (q2, p2, t2) = info[k], info[k2]
            if q1 == q2 and abs(p1 - p2) < 1e-6 and abs(secs(t1) - secs(t2)) <= 5: dropped.add(k2); orders[k2] = [dict(g, dup_of=orders[k][0]["exec_id"]) for g in orders[k2]]
    F["fills"] = [g for k, v in orders.items() if k not in dropped for g in v]
    F["duplicates"] = sorted((g for k in dropped for g in orders[k]), key=lambda g: g.get("time_utc") or "")
    F["fills"].sort(key=lambda g: g.get("time_utc") or ""); F["updated"] = now; jw("fills.json", F)
    first = {}
    for g in F["fills"]: first.setdefault(g["con_id"], (g.get("time_et") or "")[:10])
    # ---- futures / FOP contract facts the P&L needs (cached by conId): IBKR quotes some contracts in a magnified unit - grains and softs
    #      EXECUTE in cents (KEZ6 657.75) while the portfolio's avg cost / mark are in dollars (6.5775 x 5000) - so a fill price must be
    #      divided by priceMagnifier before x multiplier. 2026-10-27: CTZ6 booked +220,475 (real ~+2,200), KEZ6 -71,269, ZWZ6 +32,987.
    CT = jl("contracts.json", {})
    need = {g["con_id"] for g in F["fills"] if g.get("sec_type") in ("FUT", "FOP")} | {i.contract.conId for i in port_items if i.contract.secType in ("FUT", "FOP")}
    # bounded: ESZ6 / NQZ6 return no definition by conId (10 s each, then cached as failed for a day - live_desk's fallback table covers
    # them: index futures quote in points, magnifier 1). An unbounded lookup here would stall every pass behind it.
    ib.RequestTimeout = 10
    for cid in sorted(c for c in need if str(c) not in CT or (CT[str(c)].get("failed") and CT[str(c)]["failed"][:10] < now[:10])):
        try:
            from ib_async import Contract
            cd = ib.reqContractDetails(Contract(conId=cid))
            if not cd: CT[str(cid)] = {"failed": now}
            if cd:
                d = cd[0]; CT[str(cid)] = {"local_symbol": d.contract.localSymbol, "symbol": d.contract.symbol, "exchange": d.contract.exchange,
                                           "currency": d.contract.currency, "multiplier": d.contract.multiplier, "price_magnifier": int(d.priceMagnifier or 1),
                                           "min_tick": num(d.minTick), "checked": now}
        except Exception as e: CT[str(cid)] = {"failed": now}; print(f"live_sync: contract details {cid} failed - {str(e)[:80]}")
    ib.RequestTimeout = 60
    jw("contracts.json", CT)
    # FX to USD for non-USD contracts (HSI / MHI in HKD): IBKR's own ExchangeRate account values (currency -> base USD)
    fx = {}
    try:
        for v in ib.accountValues(acct):
            if v.tag == "ExchangeRate" and v.currency not in ("BASE", "") and num(v.value): fx[v.currency] = num(v.value)
    except Exception: pass
    # 2026-11-05 (Brad: 'the Nikkei and HSI trades into USD'): IBKR served NO ExchangeRate values, so live_desk ran HKD on a fixed 1/7.78 peg and
    # JPY (N225M on OSE) + EUR (GBL on Eurex) at 1.0 - the Nikkei's realized +JPY 102,574 was booked as +$102,574. Every currency in the fills or
    # positions gets IBKR's IDEALPRO midpoint (USD per unit of the currency); the source + bar time are kept in account.json fx_src.
    fx_src = {c: "IBKR ExchangeRate (account values)" for c in fx}
    _need = {f.get("currency") for f in (jl("fills.json", {"fills": []}).get("fills") or [])} | {it.contract.currency for it in port_items}
    for cur in sorted(c for c in _need if c and c not in ("USD", "BASE") and c not in fx):
        for pair, inv in ((cur + "USD", False), ("USD" + cur, True)):
            try:
                fc = Forex(pair)
                if not ib.qualifyContracts(fc): continue
                bars = ib.reqHistoricalData(fc, endDateTime="", durationStr="3 D", barSizeSetting="1 hour", whatToShow="MIDPOINT", useRTH=False, formatDate=1)
                if bars and bars[-1].close:
                    fx[cur] = round(1 / bars[-1].close if inv else bars[-1].close, 8); fx_src[cur] = f"IBKR IDEALPRO {pair} midpoint {bars[-1].date}"; break
            except Exception as e:
                print(f"live_sync: FX {pair} failed - {str(e)[:80]}")
        if cur not in fx: print(f"live_sync: WARNING no USD rate for {cur} - its P&L cannot be converted")
    # ---- positions with IBKR's marks ----
    tags = jl("tags.json", {})
    pos = []
    for it in port_items:
        c = it.contract; mv = num(it.marketValue)
        pos.append({"con_id": c.conId, "symbol": c.symbol, "local_symbol": c.localSymbol, "sec_type": c.secType, "currency": c.currency,
                    "expiry": c.lastTradeDateOrContractMonth or None, "strike": num(c.strike) or None, "right": c.right or None, "multiplier": c.multiplier or None,
                    "qty": num(it.position), "avg_cost": num(it.averageCost), "mark": num(it.marketPrice), "market_value": mv,
                    "unrealized_pnl": num(it.unrealizedPNL), "realized_pnl": num(it.realizedPNL),
                    "pct_nlv": round(mv / nlv * 100, 2) if mv is not None and nlv else None, "first_fill": first.get(c.conId),
                    "tag": tags.get(str(c.conId)) or tags.get(c.localSymbol) or tags.get(c.symbol)})
    # the feed never answered, or answered PART of the book (2026-10-25 Sunday: 10 of 14, then 0): every position IBKR lists that the feed
    # missed comes from IBKR's position list with the last marks - a partial feed must never look like a closed position
    missing = [q for q in held_now if q.contract.conId not in {x['con_id'] for x in pos}]
    if missing:
        prev = {q.get("con_id"): q for q in jl("positions.json", {"positions": []}).get("positions", [])}
        for q in missing:
            c = q.contract; o = prev.get(c.conId) or {}; mult = num(c.multiplier) or 1; mk = o.get("mark")
            if mk is None:                                             # no earlier mark on file: IBKR snapshot (last, else close)
                try:
                    c.exchange = c.exchange or "SMART"; t = ib.reqMktData(c, "", True, False); ib.sleep(2.5)
                    mk = next((v for v in (num(t.last), num(t.close)) if v and v > 0), None)
                except Exception: pass
            msrc = o.get("mark_src") or ("IBKR snapshot" if mk is not None else None)
            if mk is None and c.secType == "STK":                     # snapshot refused (no subscription): IBKR bar store close, labelled with its date
                st = _store_close(c.symbol)
                if st: mk, msrc = st[0], f"IBKR bar store close {st[1]} (account feed did not answer)"
            if mk is None: print(f"live_sync: WARNING no mark for {c.localSymbol or c.symbol} - account feed did not answer, no snapshot, no stored close")
            mv = round(mk * q.position * mult, 2) if mk is not None else None
            pos.append({"con_id": c.conId, "symbol": c.symbol, "local_symbol": c.localSymbol, "sec_type": c.secType, "currency": c.currency,
                        "expiry": c.lastTradeDateOrContractMonth or None, "strike": num(c.strike) or None, "right": c.right or None, "multiplier": c.multiplier or None,
                        "qty": num(q.position), "avg_cost": num(q.avgCost), "mark": mk, "market_value": mv, "unrealized_pnl": None, "realized_pnl": None,
                        "pct_nlv": round(mv / nlv * 100, 2) if mv is not None and nlv else None, "first_fill": first.get(c.conId), "mark_stale": True, "mark_src": msrc,
                        "tag": tags.get(str(c.conId)) or tags.get(c.localSymbol) or tags.get(c.symbol)})
        print(f"live_sync: WARNING account-update feed incomplete - {len(missing)} of {len(held_now)} positions from IBKR's position list, marks from the last sync")
    # options on a name we don't hold as stock: the underlying's price from IBKR for the margin / risk repricing
    und_prices(ib, pos, CT, now); jw("contracts.json", CT)
    pos.sort(key=lambda p: -abs(p.get("market_value") or 0))
    jw("positions.json", {"updated": now, "account": mask(acct), "n": len(pos), "positions": pos})
    acc = {"connected": True, "checked": now, "account": mask(acct), "accounts_managed": len(accts), "go_live": GO_LIVE,
           "accounts": [{"account": mask(a), "role": "master (orders, NLV 0)" if a.startswith("F") else ("TRADING" if a == acct else "sub-account"),
                         "nlv": (summ_all.get(a) or {}).get("NetLiquidation")} for a in accts],
           "nlv": nlv, "cash": summ.get("TotalCashValue"), "gross_position_value": summ.get("GrossPositionValue"), "maint_margin": summ.get("MaintMarginReq"),
           "init_margin": summ.get("InitMarginReq"), "excess_liquidity": summ.get("ExcessLiquidity"), "buying_power": summ.get("BuyingPower"),
           "cushion": summ.get("Cushion"), "pnl": pnl, "n_positions": len(pos), "fills_today_new": new,
           # every IBKR account value (buying_power.py: Reg T vs PM reconstruction): `summary` = account totals, `segments` = the same
           # tags split -S (US Securities) / -C (US Commodities) when the account-update feed answered
           "summary": {k: v for k, v in summ.items() if v is not None}, "segments": segs,
           "fx": fx or (jl("account.json", {}).get("fx") or {}), "fx_src": fx_src if fx else (jl("account.json", {}).get("fx_src") or {})}
    jw("account.json", acc)
    N = jl("nav.json", {"go_live": GO_LIVE, "points": []})
    N["points"].append({"ts": now, "nlv": nlv, "cash": acc["cash"], "gross": acc["gross_position_value"], "maint": acc["maint_margin"], "excess": acc["excess_liquidity"],
                        "daily_pnl": (pnl or {}).get("daily"), "unrealized": (pnl or {}).get("unrealized"), "realized": (pnl or {}).get("realized")})
    jw("nav.json", N)
    sync_orders(ib, now, F)
    ib.disconnect()
    print(f"live_sync: account {mask(acct)} NLV {nlv:,.0f} | {len(pos)} positions | {new} new fills ({len(F['fills'])} on file)" if nlv else
          f"live_sync: account {mask(acct)} | {len(pos)} positions | {new} new fills")
    if len(accts) > 1: print("  accounts: " + "; ".join(f"{x['account']} {x['role']} NLV {x['nlv']}" for x in acc["accounts"]))

if __name__ == "__main__":
    main()
