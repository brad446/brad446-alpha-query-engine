"""
book_d25_trades.py - Brad 2026-09-25 (~12:25): two instructions, booked once.

 A) "put the 7 in play including MU and AMD from 10:28 this morning as a full allocation trade"
    BACK-DATED at Brad's explicit instruction: full size, filled at the 10:28 ET market -
      stocks  at the IBKR 10:28 1-min TRADES bar close
      options at the IBKR 10:28 1-min BID_ASK bar (time-averaged bid/ask): bought at the ask, sold at the bid
    Every order row says BACK-DATED. The 10:28-12:30 curve points were recorded before these existed; they are not rewritten.
 B) "in the structures we missed, we can go long stock short calls in MPC and the rest"
    The Best Trades ideas skipped because their best structure was a naked short put -> the covered equivalent, a BUY-WRITE
    (long 100 shares + short 1 call per lot), AT MARKET NOW: stock at the latest IBKR print, call sold at the IBKR bid.
    Size = house Kelly on the idea, 3.5-7.5% NAV of stock, rounded DOWN to whole lots. Call = the board's covered-call strike.
    XOM stays plain stock in (A) - no second XOM position. Short-straddle skips (VLO, PWR, BKR) have no directional equivalent.

  python book_d25_trades.py --dry   |   python book_d25_trades.py
"""
import sys, json, math, argparse
from datetime import datetime
from pathlib import Path
import pandas as pd
D = Path(__file__).parent; sys.path.insert(0, str(D))
import ib_fetch
from ib_async import Stock, Option
from order_log import append_order

ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
NAV = 1_250_000; OPT_RISK = 9375; TODAY = "2026-09-25"; BD = "10:28"
NOW = datetime.now().strftime("%Y-%m-%d %H:%M")
pp, mp = D / "web/data/option_positions.json", D / "web/data/option_marks.json"
P = json.loads(pp.read_text(encoding="utf-8")); M = json.loads(mp.read_text(encoding="utf-8")); ids = {p["id"] for p in P}
ib, _ = ib_fetch.connect(client_id=61)

def et(d):
    t = pd.Timestamp(d); return (t.tz_convert("America/New_York") if t.tzinfo else t).tz_localize(None)

def stk(tk, hhmm=None):
    c = Stock(tk, "SMART", "USD"); ib.qualifyContracts(c)
    b = ib.reqHistoricalData(c, "", "1 D", "1 min", "TRADES", useRTH=False, formatDate=1, timeout=30)
    rs = [(et(x.date), x.close) for x in b if "09:30" <= f"{et(x.date):%H:%M}" < "16:00"]
    if hhmm: rs = [r for r in rs if f"{r[0]:%H:%M}" == hhmm]
    if not rs: raise SystemExit(f"no {tk} print {hhmm or 'latest'}")
    t, v = rs[-1]
    if not hhmm and (pd.Timestamp.now() - t).total_seconds() > 1500: raise SystemExit(f"{tk} last print {t} is stale")
    return float(v), t

def opt(tk, exp, strike, right, hhmm=None):
    c = Option(tk, exp.replace("-", ""), float(strike), right, "SMART", currency="USD")
    if not ib.qualifyContracts(c): raise SystemExit(f"cannot qualify {tk} {exp} {strike}{right}")
    b = ib.reqHistoricalData(c, "", "1 D", "1 min", "BID_ASK", useRTH=True, formatDate=1, timeout=30)
    rs = [x for x in b if (not hhmm or f"{et(x.date):%H:%M}" == hhmm)]
    if not rs: raise SystemExit(f"no {tk} {strike}{right} quote {hhmm or 'latest'}")
    x = rs[-1]; t = et(x.date)
    if not hhmm and (pd.Timestamp.now() - t).total_seconds() > 1500: raise SystemExit(f"{tk} {strike}{right} quote {t} is stale")
    return float(x.open), float(x.close), t          # BID_ASK bar: open = time-avg bid, close = time-avg ask

def kelly_q(win, n, med):
    p = (win / 100 * n + 12.5) / (n + 25); b = min(med, 8) / 3
    f = p - (1 - p) / b if b > 0 else -1
    return min(max(f / 4, 0.035), 0.075) if f > 0 else 0.0

newpos, orders, marks = [], [], {}
def add(p, mark, spot, order_rows):
    assert p["id"] not in ids, p["id"]
    newpos.append(p); orders.extend(order_rows)
    marks[p["id"]] = {"entry": p["entry_prem"], "entry_dt": TODAY, "mark": mark, "spot": spot, "asof": order_rows[0]["ts"], "structure": p["structure"],
                      "premium_kind": p["premium_kind"], "mult": p["mult"], "contracts": p.get("contracts") or p.get("shares")}
BDN = "BACK-DATED to 10:28 ET at Brad's instruction (booked " + NOW[11:] + ")"
base = {"status": "filled", "realized": 0, "open_dt": TODAY, "cl_fired": [], "tp_fired": [], "ladder_exempt": False}

# ── A) the 7, back-dated to 10:28 ──
for tk, usd, feed, why in (("VYM", 93750, "Testing 15", "Testing 15 #12: Ensemble 25 76% vs 67% base, n127, med +2.59%; house Kelly -> 7.5% NAV"),
                           ("AXP", 93750, "Testing 15", "Testing 15 #15: Ensemble 25 70% vs 60% base, n127, med +4.68%; house Kelly -> 7.5% NAV"),
                           ("XOM", 63927, "Testing 15", "Testing 15 #14: Daily Testing 63% vs 55% base, n310, med +2.74%; house Kelly -> 5.1% NAV")):
    px, t = stk(tk, BD); sh = int(round(usd / px))
    p = {"id": f"d25_{tk.lower()}_t15", "ticker": tk, "sym": f"{tk} long ({usd/NAV*100:.1f}%) - Testing 15", "side": "Long", "structure": "long_equity",
         "shares": sh, "mult": 1, "premium_kind": "debit", "entry_prem": round(px, 4), "orig_qty": sh, "feed": feed, "horizon_d": 10, "horizon_src": "single", **base,
         "note": f"Day candidates 2026-09-25 - {why}. {BDN}: filled {sh} sh @ the IBKR {BD} print {px:.2f}."}
    add(p, px, px, [dict(ts=f"{TODAY} {BD}", id=p["id"], sym=p["sym"], action="open", side="Long", qty=sh, unit="sh", px=round(px, 4), kind="equity",
                         detail=f"{BDN} - bought {sh} sh @ {px:.2f} (IBKR {BD} 1-min close), full allocation", usd=round(sh * px), realized=None, status="filled")])

for tk, st, exp, legs, why in (
        ("MU", "call_spread", "2026-10-23", [("C", 1090, "buy"), ("C", 1260, "sell")], "Best Trades 10:03: Ensemble 25 edge +18, POP 66%, EV +91% of risk"),
        ("AMD", "long_call", "2026-10-23", [("C", 635, "buy")], "Best Trades 10:03: Weekly Ideas edge +11, POP 51%, EV +102% of risk"),
        ("MRVL", "bull_put_spread", "2026-10-23", [("P", 255, "sell"), ("P", 235, "buy")], "Best Trades 10:03: Weekly Ideas edge +15, POP 79%, EV +26% of risk"),
        ("COP", "long_call", "2026-10-09", [("C", 128, "buy")], "Best Trades 10:03: Daily Testing edge +10, POP 47%, EV +37% of risk")):
    q = []
    for r, k, side in legs:
        bid, ask, t = opt(tk, exp, k, r, BD); q.append((r, k, side, bid, ask))
    net = sum((ask if side == "buy" else -bid) for r, k, side, bid, ask in q)            # >0 debit, <0 credit
    mid = sum(((bid + ask) / 2) * (1 if side == "buy" else -1) for r, k, side, bid, ask in q)
    credit = net < 0; px = round(abs(net), 2)
    if credit:
        width = abs(legs[0][1] - legs[1][1]); ml = (width - px) * 100
    else:
        ml = px * 100
    n = max(1, int(OPT_RISK // ml))
    ks = [k for _, k, _ in legs]
    short_k = next((k for _, k, s in legs if s == "sell"), None); long_k = next((k for _, k, s in legs if s == "buy"), None)
    name = {"call_spread": f"{min(ks)}/{max(ks)} bull call spread", "long_call": f"{ks[0]} long call", "bull_put_spread": f"{max(ks)}/{min(ks)} bull put spread"}[st]
    p = {"id": f"d25_{tk.lower()}_{st}", "ticker": tk, "structure": st, "premium_kind": "credit" if credit else "debit",
         "sym": f"{tk} {exp} {name} - Best Trades", "short_strike": float(short_k) if short_k else None, "long_strike": float(long_k),
         **({"strike": float(long_k)} if st == "long_call" else {}), "expiry": exp, "mult": 100, "side": "Short" if credit else "Long",
         "contracts": n, "orig_qty": n, "dyn_target": n, "entry_prem": px, "feed": "Best Trades", **base,
         "note": f"Day candidates 2026-09-25 - {why}. {BDN}: {n} @ {px:.2f} {'cr' if credit else 'db'} off the IBKR {BD} bid/ask "
                 + ", ".join(f"{'bought' if s == 'buy' else 'sold'} {r}{k} @ {(ask if s == 'buy' else bid):.2f}" for r, k, s, bid, ask in q)
                 + f"; risk ${n*ml:,.0f} (0.75% NAV cap)."}
    add(p, round(abs(mid), 2), None, [dict(ts=f"{TODAY} {BD}", id=p["id"], sym=p["sym"], action="sell" if credit else "buy", side=p["side"], qty=n, unit="spread",
                                           px=px, kind="spread", detail=f"{BDN} - {'sold' if credit else 'bought'} {n} @ {px:.2f} {'cr' if credit else 'db'} (IBKR {BD} bid/ask), full allocation",
                                           usd=round(n * px * 100), realized=None, status="filled")])

# ── B) buy-writes in place of the naked short puts, AT MARKET NOW ──
board = {x["tk"]: x for x in json.loads((D / "web/data/best_trades.json").read_text(encoding="utf-8"))["board"]}
for tk in ("MPC", "PSX", "FANG", "XLE"):
    x = board[tk]; it = x["idea"]; exp = x["exp"]
    cc = next((s for s in x["structures"] if s["name"].startswith("Covered call")), None)
    if cc:
        K = float(next(l[1] for l in cc["legs"] if l[0] == "C"))
    else:                                                   # no covered call on the board (XLE): the engine's own rule - first listed strike >= max(q75, 1.01 x spot)
        import yfinance as yf
        import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
        ks = sorted(yf.Ticker(tk).option_chain(exp).calls["strike"].astype(float))
        K = next(k for k in ks if k >= max(float(x["q"]["75"]), 1.01 * float(x["S0"])))
    q = kelly_q(it["win"], it["n"], it["med"])
    spx, st_ = stk(tk); lots = int(q * NAV // (spx * 100))
    if lots < 1: print(f"{tk}: Kelly {q:.3f} buys less than one lot - skipped"); continue
    bid, ask, qt = opt(tk, exp, K, "C")
    sh = lots * 100; base_id = f"bt25_{tk.lower()}"
    why = f"Best Trades 10:03 - {it.get('anchor')} long edge {it.get('edge', 0):+.0f} ({it['win']}% vs {it.get('base')}% base, n{it['n']}, med {it['med']:+.2f}%)"
    stkp = {"id": f"{base_id}_bw_stk", "ticker": tk, "structure": "long_equity", "premium_kind": "debit", "sym": f"{tk} long ({sh} sh) - buy-write (Best Trades)",
            "shares": sh, "contracts": None, "entry_prem": round(spx, 4), "mult": 1, "side": "Long", "orig_qty": sh, "bw_lots": lots, "feed": "Best Trades",
            **{**base, "ladder_exempt": True},
            "note": f"{why}. The engine's best structure was a NAKED short put (not allowed); Brad 2026-09-25: take the covered equivalent - long stock + "
                    f"short call. House Kelly q {q*100:.1f}% NAV -> {lots} lot(s). Stock @ IBKR print {st_:%H:%M} {spx:.2f}; call sold @ the IBKR bid {bid:.2f} ({qt:%H:%M}). "
                    f"Exits: the buy-write UNIT ladder (exit_guard 1), both legs together; time horizon = the call's expiry."}
    ccp = {"id": f"{base_id}_bw_cc", "ticker": tk, "structure": "short_call", "premium_kind": "credit", "sym": f"{tk} {exp[5:]} {K:g} call (-{lots}, covered)",
           "strike": K, "short_strike": K, "expiry": exp, "contracts": lots, "shares": None, "entry_prem": round(bid, 2), "mult": 100, "side": "Short",
           "orig_qty": lots, "feed": "Best Trades", **{**base, "ladder_exempt": True}, "note": f"Covered call of {base_id}_bw_stk - {why}."}
    add(stkp, spx, spx, [dict(ts=NOW, id=stkp["id"], sym=stkp["sym"], action="open", side="Long", qty=sh, unit="sh", px=round(spx, 4), kind="equity",
                              detail=f"BUY-WRITE (Brad: long stock + short call in place of the naked short put) - bought {sh} sh @ {spx:.2f} (IBKR {st_:%H:%M} print)",
                              usd=round(sh * spx), realized=None, status="filled")])
    add(ccp, round((bid + ask) / 2, 2), spx, [dict(ts=NOW, id=ccp["id"], sym=ccp["sym"], action="sell", side="Short", qty=lots, unit="ct", px=round(bid, 2), kind="option",
                                                   detail=f"BUY-WRITE - sold {lots} {tk} {exp} {K:g} call @ {bid:.2f} (IBKR bid {qt:%H:%M}) against {sh} sh",
                                                   usd=round(lots * bid * 100), realized=None, status="filled")])
ib.disconnect()

for p in newpos:
    q_ = p.get("contracts") or p.get("shares")
    print(f"{p['id']:28} {p['structure']:16} {q_:>6} @ {p['entry_prem']:>9}  {p['sym'][:60]}")
tot_stock = sum(p["shares"] * p["entry_prem"] for p in newpos if p["structure"] == "long_equity")
print(f"stock notional ${tot_stock:,.0f} ({tot_stock/NAV*100:.1f}% NAV) | option risk ${sum(OPT_RISK for p in newpos if p['structure'] in ('call_spread','long_call','bull_put_spread')):,} cap")
if a.dry: print("DRY - nothing written"); sys.exit()
P.extend(newpos); M.update(marks)
pp.write_text(json.dumps(P, ensure_ascii=False, indent=1), encoding="utf-8"); mp.write_text(json.dumps(M, indent=1), encoding="utf-8")
for o in orders: append_order(**o)
print(f"booked {len(newpos)} positions, {len(orders)} order rows")
