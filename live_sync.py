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
from ib_async import IB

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
        ex = ib.reqExecutions(); ib.sleep(2.0); fills_now = ib.fills()
    except Exception as e:
        acc = jl("account.json", {}); acc.update({"connected": False, "checked": now, "note": f"IBKR error: {str(e)[:160]}"}); jw("account.json", acc)
        print("live_sync: IBKR error -", str(e)[:160]);
        try: ib.disconnect()
        except Exception: pass
        return
    nlv = summ.get("NetLiquidation")
    # ---- fills: append-only ledger of record, de-duplicated by execId (IBKR corrections arrive as a new execId with a higher suffix) ----
    F = jl("fills.json", {"go_live": GO_LIVE, "fills": []}); have = {f["exec_id"] for f in F["fills"]}; new = 0
    for f in fills_now:
        e, c, cr = f.execution, f.contract, f.commissionReport
        if e.execId in have:
            for g in F["fills"]:                                     # a commission report can land after the first sync - fill it in
                if g["exec_id"] == e.execId and g.get("commission") is None and cr and num(cr.commission) is not None:
                    g["commission"] = num(cr.commission); g["realized_pnl"] = num(cr.realizedPNL)
            continue
        t = f.time.astimezone(timezone.utc) if f.time else None
        F["fills"].append({"exec_id": e.execId, "perm_id": e.permId, "order_ref": e.orderRef or "", "time_utc": t.strftime("%Y-%m-%d %H:%M:%S") if t else None,
                           "time_et": (t.astimezone(datetime.now().astimezone().tzinfo).strftime("%Y-%m-%d %H:%M:%S") if t else None),
                           "con_id": c.conId, "symbol": c.symbol, "local_symbol": c.localSymbol, "sec_type": c.secType, "exchange": e.exchange, "currency": c.currency,
                           "expiry": c.lastTradeDateOrContractMonth or None, "strike": num(c.strike) or None, "right": c.right or None, "multiplier": c.multiplier or None,
                           "side": e.side, "qty": num(e.shares), "price": num(e.price), "avg_price": num(e.avgPrice), "cum_qty": num(e.cumQty),
                           "commission": num(cr.commission) if cr else None, "realized_pnl": num(cr.realizedPNL) if cr else None, "liquidation": bool(e.liquidation)})
        new += 1
    F["fills"].sort(key=lambda g: g.get("time_utc") or ""); F["updated"] = now; jw("fills.json", F)
    first = {}
    for g in F["fills"]: first.setdefault(g["con_id"], (g.get("time_et") or "")[:10])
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
    pos.sort(key=lambda p: -abs(p.get("market_value") or 0))
    jw("positions.json", {"updated": now, "account": mask(acct), "n": len(pos), "positions": pos})
    acc = {"connected": True, "checked": now, "account": mask(acct), "accounts_managed": len(accts), "go_live": GO_LIVE,
           "accounts": [{"account": mask(a), "role": "master (orders, NLV 0)" if a.startswith("F") else ("TRADING" if a == acct else "sub-account"),
                         "nlv": (summ_all.get(a) or {}).get("NetLiquidation")} for a in accts],
           "nlv": nlv, "cash": summ.get("TotalCashValue"), "gross_position_value": summ.get("GrossPositionValue"), "maint_margin": summ.get("MaintMarginReq"),
           "init_margin": summ.get("InitMarginReq"), "excess_liquidity": summ.get("ExcessLiquidity"), "buying_power": summ.get("BuyingPower"),
           "cushion": summ.get("Cushion"), "pnl": pnl, "n_positions": len(pos), "fills_today_new": new}
    jw("account.json", acc)
    N = jl("nav.json", {"go_live": GO_LIVE, "points": []})
    N["points"].append({"ts": now, "nlv": nlv, "cash": acc["cash"], "gross": acc["gross_position_value"], "maint": acc["maint_margin"], "excess": acc["excess_liquidity"],
                        "daily_pnl": (pnl or {}).get("daily"), "unrealized": (pnl or {}).get("unrealized"), "realized": (pnl or {}).get("realized")})
    jw("nav.json", N)
    ib.disconnect()
    print(f"live_sync: account {mask(acct)} NLV {nlv:,.0f} | {len(pos)} positions | {new} new fills ({len(F['fills'])} on file)" if nlv else
          f"live_sync: account {mask(acct)} | {len(pos)} positions | {new} new fills")
    if len(accts) > 1: print("  accounts: " + "; ".join(f"{x['account']} {x['role']} NLV {x['nlv']}" for x in acc["accounts"]))

if __name__ == "__main__":
    main()
