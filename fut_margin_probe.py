"""fut_margin_probe.py -> backtest/fut_margin_ibkr.json - IBKR's OWN overnight futures margin for every futures structure the desk has
traded (Brad 2026-10-17: "futures should be overnight margin and dont forget the spreads reduce that sharply").

For each futures position in the ledger (open or closed) we send IBKR a what-if order (whatIf=True, never transmitted) for the SAME
structure: outrights 1 lot; calendars / inter-commodity spreads / two-position pairs as ONE combo (BAG) when both legs trade on the same
exchange, so IBKR's spread credit is counted; cross-exchange pairs (ES/FDAX, Gilt/Bund, ES/ZB) leg by leg (IBKR gives no offset across
exchanges - say so). Expired months roll forward to the nearest listed months with the same spacing. Run it in the OVERNIGHT session
(nightly, after 18:00 ET) so IBKR returns overnight, not intraday, margin. pm_backtest.py prefers these numbers over the desk estimates.
Client id 63. Skips cleanly (keeps the last file) when TWS port 7496 is closed.
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import asyncio, json, math, socket, sys
from datetime import datetime
from math import gcd
from pathlib import Path
import ib_fetch
from ib_fetch import parse_contract, _SPEC_EXCH, _CCY, _TCLASS, _SYM
from ib_async import IB, Contract, ComboLeg, Future, MarketOrder

BASE = Path(__file__).resolve().parent; OUT = BASE / "backtest" / "fut_margin_ibkr.json"; OUT.parent.mkdir(exist_ok=True)
PORT, CID, UNSET = 7496, 63, 1e300
PAIRS = {"sigc": ("sigc_si_long", "sigc_gc_short"), "kczw": ("kczw_ke_long", "kczw_zw_short")}   # two-position pairs without pair_ladder
def f(x):
    try: v = float(x); return None if (math.isnan(v) or abs(v) >= UNSET) else v
    except (TypeError, ValueError): return None
try:
    with socket.create_connection(("127.0.0.1", PORT), timeout=3): pass
except OSError:
    print(f"fut_margin_probe: TWS port {PORT} closed - kept the last {OUT.name}"); sys.exit(0)

P = [p for p in json.loads((BASE / "web/data/option_positions.json").read_text(encoding="utf-8")) if p.get("asset_class") == "future"]
by = {p["id"]: p for p in P}
ib = IB(); ib.RaiseRequestErrors = False
ib.connect("127.0.0.1", PORT, clientId=CID, timeout=20, readonly=False); ib.RequestTimeout = 30

def code_of(p, which="contract"):
    c = (p.get(which) or "").split(".")[0]
    if which == "contract" and (not c or c.endswith("=F")): c = (p.get("ticker") or "").split(".")[0]
    return c
def fut(root, ym):
    exch = _SPEC_EXCH.get(root)
    if not exch: return None
    ccy = _CCY.get(exch, "USD")
    r = ib.qualifyContracts(Future(_SYM.get(root, root), ym, exch, currency=ccy, tradingClass=_TCLASS.get(root, root))) or \
        ib.qualifyContracts(Future(_SYM.get(root, root), ym, exch, currency=ccy))
    if not r: return None
    c = r[0]
    if exch == "ICEEU": c = Contract(secType="FUT", conId=c.conId, exchange=exch, currency=ccy, multiplier=c.multiplier, symbol=c.symbol)
    return c
def add_m(ym, k):
    y, m = int(ym[:4]), int(ym[4:6]) + k; y += (m - 1) // 12; m = (m - 1) % 12 + 1; return f"{y:04d}{m:02d}"
def front(root, ym=None):
    """nearest listed contract on or after ym (or the next 15 months)."""
    start = ym or datetime.now().strftime("%Y%m")
    for k in range(0, 16):
        c = fut(root, add_m(start, k))
        if c is not None: return c, k
    return None, None
def legs_of(codes):
    """codes = [code...] -> contracts rolled forward by the SAME number of months (keeps calendar spacing)."""
    parsed = []
    for cd in codes:
        if cd.endswith("=F"): parsed.append((cd[:-2], None)); continue
        root, ym = parse_contract(cd); parsed.append((root, ym))
    now = datetime.now().strftime("%Y%m")
    shift = max([0] + [(int(now[:4]) - int(ym[:4])) * 12 + int(now[4:6]) - int(ym[4:6]) + 1 for _, ym in parsed if ym and ym <= now])
    out = []
    for root, ym in parsed:
        if ym is None: c, _ = front(root); out.append(c); continue
        c = None
        for k in range(shift, shift + 13):
            c = fut(root, add_m(ym, k))
            if c is not None: break
        out.append(c)
    return out
def whatif(c, action, n):
    msgs = []
    def onerr(reqId, code, msg, contract): msgs.append((code, msg))
    ib.errorEvent += onerr
    try: st = ib.run(asyncio.wait_for(ib.whatIfOrderAsync(c, MarketOrder(action, n, tif="DAY")), 25))
    except Exception as e: st = None; msgs.append((0, str(e)))
    finally: ib.errorEvent -= onerr
    ib.sleep(0.3)
    i = f(getattr(st, "initMarginChange", None)) if st else None; m = f(getattr(st, "maintMarginChange", None)) if st else None
    bad = [x for code, x in msgs if code not in (201, 10349, 2104, 2106, 2107, 2108, 2158)]
    return i, m, "; ".join(bad)[:160]
def bag(c1, n1, a1, c2, n2, a2):
    return Contract(secType="BAG", symbol=c1.symbol if c1.symbol == c2.symbol else ",".join(sorted([c1.symbol, c2.symbol])), exchange=c1.exchange,
                    currency=c1.currency, comboLegs=[ComboLeg(conId=c1.conId, ratio=n1, action=a1, exchange=c1.exchange),
                                                     ComboLeg(conId=c2.conId, ratio=n2, action=a2, exchange=c2.exchange)])
def two_leg(c1, n1, a1, c2, n2, a2):
    if c1 is None or c2 is None: return None, None, "contract not found", "-"
    if c1.exchange == c2.exchange:
        g = gcd(n1, n2)
        for sym_try in (0, 1):
            b = bag(c1, n1 // g, "BUY", c2, n2 // g, "SELL" if a2 != a1 else "BUY")
            if sym_try: b.symbol = c1.symbol
            i, m, note = whatif(b, a1, g)
            if m is not None: return i, m, note, f"combo {n1}:{n2} ({c1.exchange}) - spread credit counted"
    i1, m1, n_1 = whatif(c1, a1, n1); i2, m2, n_2 = whatif(c2, a2, n2)
    if m1 is None or m2 is None: return None, None, n_1 or n_2 or "no margin returned", "legs"
    return i1 + i2, m1 + m2, "", f"legs {n1}:{n2}" + (" (cross-exchange: no offset)" if c1.exchange != c2.exchange else " (combo refused: credit NOT counted)")

res, done = {}, set()
q0 = lambda p: int(p.get("orig_qty") or p.get("contracts") or 1) or 1
for p in P:
    if p["id"] in done: continue
    side = "SELL" if p.get("side") == "Short" else "BUY"
    grp = [x for x in P if p.get("pair_ladder") and x.get("pair_ladder") == p.get("pair_ladder")] or \
          next(([by[i] for i in ids if i in by] for ids in PAIRS.values() if p["id"] in ids), None)
    try:
        if grp and len(grp) == 2:
            A, B = grp; cA, cB = legs_of([code_of(A), code_of(B)])
            i, m, note, how = two_leg(cA, q0(A), "SELL" if A.get("side") == "Short" else "BUY", cB, q0(B), "SELL" if B.get("side") == "Short" else "BUY")
            for L in grp:   # apportion the pair's margin by leg lots, so both legs scale with the same factor
                sh = q0(L) / (q0(A) + q0(B))
                res[L["id"]] = {"maint_unit": m * sh / q0(L) if m is not None else None, "init_unit": i * sh / q0(L) if i is not None else None,
                                "how": how, "pair": [A["id"], B["id"]], "contracts": [getattr(cA, "localSymbol", None), getattr(cB, "localSymbol", None)], "note": note}
                done.add(L["id"])
            continue
        if p.get("contract2"):
            c1, c2 = legs_of([code_of(p), code_of(p, "contract2")])
            n1 = q0(p); mA = float(getattr(c1, "multiplier", 0) or p.get("mult") or 1) if c1 else 1; mB = float(getattr(c2, "multiplier", 0) or 1) if c2 else 1
            n2 = max(1, round(n1 * float(p.get("ratio2", 1)) * mA / mB))
            i, m, note, how = two_leg(c1, n1, side, c2, n2, "BUY" if side == "SELL" else "SELL")
            res[p["id"]] = {"maint_unit": m / n1 if m is not None else None, "init_unit": i / n1 if i is not None else None, "how": how,
                            "contracts": [getattr(c1, "localSymbol", None), getattr(c2, "localSymbol", None)], "note": note}
        else:
            (c,) = legs_of([code_of(p)])
            i, m, note = whatif(c, side, 1) if c is not None else (None, None, "contract not found")
            res[p["id"]] = {"maint_unit": m, "init_unit": i, "how": "outright 1 lot", "contracts": [getattr(c, "localSymbol", None)], "note": note}
    except Exception as e:
        res[p["id"]] = {"maint_unit": None, "init_unit": None, "how": "-", "note": f"error: {e}"[:160]}
    done.add(p["id"])
    r = res[p["id"]]; print(f"  {p['id'][:28]:28} {r['how'][:44]:44} maint/unit {r['maint_unit'] and round(r['maint_unit'])}  {r['note']}")
ib.disconnect()
OUT.write_text(json.dumps({"asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "session": "overnight" if (datetime.now().weekday() >= 5 or not (8 <= datetime.now().hour < 17)) else "INTRADAY (re-run after 18:00 ET)",
                           "limits": "IBKR's API has no combo definition for inter-commodity futures spreads (ZN/ZB, GC/SI, BTP/Bund, Bund/Buxl): those are legs summed, NO credit (upper bound); CME blocks automated SPAN-file access",
                           "source": "IBKR what-if, never transmitted", "rows": res}, indent=1), encoding="utf-8")
print(f"fut_margin_probe: {sum(1 for r in res.values() if r['maint_unit'] is not None)}/{len(res)} priced -> {OUT}")
