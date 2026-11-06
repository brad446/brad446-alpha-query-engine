"""Tests for order_stage.py. No TWS needed; a fake IB records everything. Run: python tests_order_stage.py"""
import asyncio, json, re, sys, tempfile, types
from datetime import date
from pathlib import Path

asyncio.set_event_loop(asyncio.new_event_loop())
import order_stage as OS

TODAY = date(2026, 11, 6)
IDEA = dict(sym="MUB", dir="long", tier="trade", blend=0.02, struct="Long stock", asof="2026-11-05", px=100.0, target=103.0, fail=97.0, h=21,
            t_exit="2026-12-04", srcs=["Range-Close reversal"], held=[])
Q = dict(bid=100.0, ask=100.1)
NLV = 750_000
passed = 0


def ok(name, cond=True):
    global passed
    if not cond:
        sys.exit(f"FAIL {name}")
    passed += 1


def refused(name, fn, needle=""):
    try:
        fn()
    except OS.Refused as e:
        ok(name, needle in str(e)); return
    sys.exit(f"FAIL {name}: not refused")


def plan(**kw):
    q = kw.pop("q", Q); as_stock = kw.pop("as_stock", False); allow_add = kw.pop("allow_add", False)
    return OS.plan_ticket({**IDEA, **kw}, q, NLV, TODAY, as_stock, allow_add)


# --- planning ---
t = plan()
ok("mid limit", t["limit"] == 100.05)
ok("qty from brier size", t["qty"] == int(NLV * .02 / 100.05))
ok("levels", t["target"] == 103.0 and t["stop"] == 97.0 and t["stop_src"] == "study")
ok("house stop when no fail level", plan(fail=None)["stop"] == round(100.05 * .94, 2))
tight = plan(fail=99.9, target=103.0)
ok("too-close stop falls back to house", tight["stop"] == round(100.05 * .94, 2) and tight["stop_src"] == "house")
ok("study stop kept when far enough", plan(fail=96.0)["stop"] == 96.0 and plan(fail=96.0)["stop_src"] == "study")
s = plan(dir="short", struct="Short stock", target=97.0, fail=103.0)
ok("short sides", s["action"] == "SELL" and s["exit_action"] == "BUY" and s["target"] < s["limit"] < s["stop"])
refused("watch tier", lambda: plan(tier="watch", why=["earnings"]), "earnings")
refused("brier zero", lambda: plan(blend=0), "size is 0")
refused("futures", lambda: plan(sym="CL=F"), "futures")
refused("option structure", lambda: plan(struct="Long calls"), "options")
ok("as-stock flagged", plan(struct="Long calls", as_stock=True)["as_stock"] is True)
refused("held", lambda: plan(held=[{"sym": "MUB"}]), "held")
ok("allow add", plan(held=[{"sym": "MUB"}], allow_add=True)["qty"] > 0)
refused("stale", lambda: plan(asof="2026-10-20"), "stale")
refused("no quote", lambda: plan(q={}), "bid/ask")
refused("nan quote", lambda: plan(q=dict(bid=float("nan"), ask=100.0)), "bid/ask")
refused("wide spread", lambda: plan(q=dict(bid=99.0, ask=101.0)), "wider")
refused("moved away", lambda: plan(q=dict(bid=107.0, ask=107.1)), "from the idea")
refused("levels crossed", lambda: plan(target=99.0), "line up")
refused("penny", lambda: plan(px=.5, target=.6, fail=.4, q=dict(bid=.5, ask=.5)), "under")
ok("order cap", plan(blend=.5)["frac"] <= OS.MAX_ORDER_FRAC)

mk = lambda sym, f: dict(sym=sym, frac=f)
k, c = OS.apply_caps([mk("A", .06)] * 7 + [mk("B", .06)])
ok("total cap", abs(sum(x["frac"] for x in k) - .36) < 1e-9 and len(c) == 2)
k, c = OS.apply_caps([mk("A", .01)] * 12)
ok("ticket cap", len(k) == 10 and len(c) == 2)

# --- paper-only gates ---
refused("live port", lambda: OS.check_port(7496), "paper")
refused("live gateway port", lambda: OS.check_port(4001), "paper")
ok("paper ports", OS.check_port(7497) is None and OS.check_port(4002) is None)
refused("live account", lambda: OS.check_accounts(["U1234567"]), "non-paper")
refused("live master", lambda: OS.check_accounts(["DU1", "F123"]), "non-paper")
refused("no accounts", lambda: OS.check_accounts([]), "no accounts")
ok("picks DU over DF", OS.check_accounts(["DF1", "DU2"]) == "DU2")


# --- fake IB ---
class Fake:
    def __init__(self, accounts=("DU111",), status="Inactive"):
        self.accounts, self.status = list(accounts), status
        self.placed, self.cancelled, self.connected, self.disconnected = [], [], [], False
        n = iter(range(1000, 2000))
        self.client = types.SimpleNamespace(getReqId=lambda: next(n))
    def connect(self, host, port, **kw): self.connected.append((host, port, kw))
    def disconnect(self): self.disconnected = True
    def managedAccounts(self): return self.accounts
    def accountSummary(self, a): return [types.SimpleNamespace(tag="NetLiquidation", value=str(NLV))]
    def reqPnL(self, a): return types.SimpleNamespace(dailyPnL=getattr(self, "pnl", 0.0))
    def cancelPnL(self, a): pass
    def sleep(self, s): pass
    def qualifyContracts(self, c): return [c]
    def reqMarketDataType(self, n): pass
    def reqMktData(self, *a): return types.SimpleNamespace(bid=100.0, ask=100.1, marketDataType=1)
    def cancelMktData(self, c): pass
    def openTrades(self): return []
    def cancelOrder(self, o): self.cancelled.append(o)
    def placeOrder(self, c, o):
        self.placed.append(o)
        return types.SimpleNamespace(order=o, orderStatus=types.SimpleNamespace(status=self.status))


tmp = Path(tempfile.mkdtemp())
OS.JOURNAL = tmp / "j"
OS.KILL = tmp / "STOP_ORDERS"
OS.IDEAS = tmp / "ideas.json"
OS.date = type("D", (date,), {"today": classmethod(lambda c: TODAY)})
OS.IDEAS.write_text(json.dumps({"ideas": [IDEA, {**IDEA, "sym": "FCX", "struct": "Long calls"}, {**IDEA, "sym": "NVDA", "tier": "watch"}]}))
A = lambda **kw: types.SimpleNamespace(**{**dict(port=7497, syms=None, as_stock=False, allow_add=False, dry_run=False), **kw})

ib = Fake()
out = OS.run(A(), lambda: ib)
ok("staged only the stock trade", [x["sym"] for x in out] == ["MUB"])
ok("three legs", len(ib.placed) == 3)
ok("NOTHING transmits", all(o.transmit is False for o in ib.placed))
ok("children point at the parent", ib.placed[1].parentId == ib.placed[0].orderId == ib.placed[2].parentId)
ok("account on every leg", all(o.account == "DU111" for o in ib.placed))
ok("disconnected", ib.disconnected)
ok("journal written", (OS.JOURNAL / "2026-11-06.json").exists())

ib2 = Fake()
OS.run(A(), lambda: ib2)
ok("second run places nothing", ib2.placed == [])
(OS.JOURNAL / "2026-11-06.json").unlink()

ib = Fake(accounts=["U9999999"])
refused("live account stops before any order", lambda: OS.run(A(), lambda: ib), "non-paper")
ok("no order on live account", ib.placed == [] and ib.disconnected)

ib = Fake()
refused("live port never connects", lambda: OS.run(A(port=7496), lambda: ib), "paper")
ok("no connection to live port", ib.connected == [])

ib = Fake()
OS.KILL.write_text("")
refused("kill switch", lambda: OS.run(A(), lambda: ib), "STOP_ORDERS")
ok("kill switch: no connection", ib.connected == [])
OS.KILL.unlink()

ib = Fake(); ib.pnl = -NLV * .03
refused("daily loss halt", lambda: OS.run(A(), lambda: ib), "down more")
ok("daily loss: no order", ib.placed == [])

ib = Fake(status="Submitted")
refused("leak is caught", lambda: OS.run(A(), lambda: ib), "CHECK TWS")
ok("leak cancels all legs", len(ib.cancelled) == 3)

ib = Fake()
from ib_async import LimitOrder
refused("_place refuses transmit", lambda: OS._place(ib, None, LimitOrder("BUY", 1, 1.0)), "transmit")
ok("nothing placed", ib.placed == [])

# --- the source itself ---
src = Path(OS.__file__).read_text(encoding="utf-8")
ok("one placeOrder", len(re.findall(r"\.placeOrder\(", src)) == 1)
ok("never sets transmit True", "transmit=True" not in src)
print(f"all {passed} checks passed")
