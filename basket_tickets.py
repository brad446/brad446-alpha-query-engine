"""basket_tickets.py - TWS Basket Trader CSV for the TEF-PASS tickets of a saved Unusual Moves run (Brad 2026-11-24: 'yes all of it').

Usage: python basket_tickets.py [trades.json] [tag]
  default backtest/strategy_dash_live/trades.json (the latest --live run). Writes reports/baskets/AQI_basket_<session>_<tag>.csv (stocks/ETFs + pair
  legs, DAY limit orders), _futures_by_hand.csv (futures + pairs with a leg TWS can't take as a stock) and _tickets.csv (one row per ticket).
NOTHING IS TRANSMITTED: the file is for Brad to import into Basket Trader and review.
Limits: buy at last close x (1 + COLLAR), sell at last close x (1 - COLLAR). Pair legs = equal dollars of the ticket's notional each side.
Share counts are re-derived from the vehicle's OWN last close (the strategy file sizes index-proxy tickets, e.g. FEZ for ^STOXX50E, off the index level).
"""
import json, math, sys
from pathlib import Path
import pandas as pd, yfinance as yf

ROOT = Path(__file__).resolve().parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "backtest/strategy_dash_live/trades.json"
TAG = sys.argv[2] if len(sys.argv) > 2 else "close"
COLLAR = 0.005
NOT_STOCK = {"BTC-USD", "ETH-USD"}

T = json.loads(SRC.read_text(encoding="utf-8"))
session = next((m["value"] for m in T.get("meta", []) if m["label"] == "Session"), "unknown")
R = [r for r in T["rows"] if r["tef"] == "PASS"]
pos = {p["symbol"].replace(" ", "-"): p["qty"] for p in json.loads((ROOT / "live/positions.json").read_text(encoding="utf-8"))["positions"] if p["sec_type"] == "STK"}

def legs(r):
    """[(symbol, side +1/-1)] for a stock/ETF ticket or a pair; None for futures."""
    v, d = r["vehicle"], 1 if r["direction"] == "long" else -1
    if r["symbol"].endswith("=F"): return None
    if "/" in v:
        a, b = v.split("/")
        return [(a, d), (b, -d)]
    return [(v, d)]

need = sorted({s for r in R for s, _ in (legs(r) or []) if s not in NOT_STOCK})
px = yf.download(need, period="5d", progress=False, auto_adjust=False)["Close"].ffill().iloc[-1]
asof = str(yf.download(need[0], period="5d", progress=False)["Close"].index[-1].date())

basket, hand, sheet = [], [], []
for r in R:
    L = legs(r)
    base = dict(symbol=r["symbol"], trade=r["trade"], hold=r["hold_sessions"], exit=r["exit_date"], size_pct_nav=r["size_pct_nav"],
                win=r["win_pct"], normal=r["normal_pct"], n=r["episodes"], lens=r["lens"], signal=r["signal"])
    flag = []
    if L is None or any(s in NOT_STOCK for s, _ in L):
        why = ("futures: enter by hand on the front month; " + (r.get("sizing_note") or f"{r.get('contracts')} contract(s)")) if L is None else \
              f"leg {[s for s, _ in L if s in NOT_STOCK][0]} is not a stock: pair by hand (both legs or none)"
        hand.append({**base, "contracts": r.get("contracts"), "why": why}); sheet.append({**base, "in_basket": "no", "note": why}); continue
    per_leg = r["notional_usd"]
    rows = []
    for s, sd in L:
        p = float(px[s]); q = int(math.floor(per_leg / p))
        if sd > 0 and pos.get(s, 0) < 0: flag.append(f"BUY {s} covers part of your {int(pos[s])} short")
        if sd < 0 and pos.get(s, 0) > 0: flag.append(f"SELL {s} cuts your {int(pos[s])} long")
        if sd < 0 and pos.get(s, 0) < 0: flag.append(f"SELL {s} ADDS to your {int(pos[s])} short")
        if sd < 0 and pos.get(s, 0) == 0: flag.append(f"SELL {s} = short sale (locate)")
        lim = round(p * (1 + COLLAR * sd), 2)
        rows.append(dict(Action="BUY" if sd > 0 else "SELL", Quantity=q, Symbol=s.replace("-", " "), SecType="STK", Exchange="SMART", Currency="USD",
                         TimeInForce="DAY", OrderType="LMT", LmtPrice=lim, BasketTag="pairs" if len(L) > 1 else ("longs" if sd > 0 else "shorts"),
                         OrderRef=f"AQI-UMS {r['symbol']} {r['direction']} h{r['hold_sessions']}" + (f" leg {'buy' if sd > 0 else 'sell'}" if len(L) > 1 else "")))
    if any(x["Quantity"] <= 0 for x in rows):
        why = "a leg rounds to 0 shares"; hand.append({**base, "why": why}); sheet.append({**base, "in_basket": "no", "note": why}); continue
    basket += rows
    if r.get("shares") and len(L) == 1 and abs(rows[0]["Quantity"] - r["shares"]) > max(2, 0.05 * r["shares"]):
        flag.append(f"strategy file said {r['shares']} shares (sized off {r['symbol']}'s level); re-sized on {L[0][0]}'s close")
    sheet.append({**base, "in_basket": "yes", "orders": "; ".join(f"{x['Action']} {x['Quantity']} {x['Symbol']} @ {x['LmtPrice']}" for x in rows),
                  "dollars_per_leg": round(sum(x["Quantity"] * float(px[x["Symbol"].replace(' ', '-')]) for x in rows) / len(rows)), "note": "; ".join(flag)})

# one order per symbol: TWS refuses / may self-cross a buy and a sell of the same name in one basket (SPY sits in three pairs)
net = {}
for x in basket:
    k = x["Symbol"]; q = x["Quantity"] * (1 if x["Action"] == "BUY" else -1)
    if k in net: net[k]["q"] += q; net[k]["refs"].append(x["OrderRef"]); net[k]["tag"] = "pairs"
    else: net[k] = dict(x=x, q=q, refs=[x["OrderRef"]], tag=x["BasketTag"])
basket = []
for k, v in net.items():
    if v["q"] == 0: print(f"{k}: legs net to zero - no order"); continue
    p = float(px[k.replace(' ', '-')]); sd = 1 if v["q"] > 0 else -1
    basket.append({**v["x"], "Action": "BUY" if sd > 0 else "SELL", "Quantity": abs(v["q"]), "LmtPrice": round(p * (1 + COLLAR * sd), 2),
                   "BasketTag": v["tag"], "OrderRef": (" + ".join(v["refs"]) if len(v["refs"]) > 1 else v["refs"][0])[:120]})
    if len(v["refs"]) > 1: print(f"{k}: {len(v['refs'])} tickets netted to {basket[-1]['Action']} {abs(v['q'])}")
out = ROOT / "reports/baskets"; stem = f"AQI_basket_{session}_{TAG}"
pd.DataFrame(basket).to_csv(out / f"{stem}.csv", index=False)
pd.DataFrame(hand).to_csv(out / f"{stem}_futures_by_hand.csv", index=False)
S = pd.DataFrame(sheet); S.to_csv(out / f"{stem}_tickets.csv", index=False)
gross = sum(x["Quantity"] * float(px[x["Symbol"].replace(' ', '-')]) for x in basket)
print(f"prices as of {asof}; {len(basket)} orders in the basket, {len(hand)} by hand; gross ${gross:,.0f}")
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 90)
print(S[["symbol", "trade", "size_pct_nav", "in_basket", "orders", "note"]].to_string())
