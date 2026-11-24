"""condition_ladder_book.py - condition ladders for the LIVE positions opened from a saved Unusual Moves run (Brad 2026-11-24).

Usage: python condition_ladder_book.py [trade_date]   (default 2026-11-23; reads backtest/live/unusual_episodes.json + backtest/strategy_dash_live/trades.json
written by that run, and live/positions.json). Writes reports/baskets/AQI_condition_ladder_<today>.csv and AQI_condition_exit_basket_<today>.csv
(GTC OCA pairs: each take with its stop slice; the PACE and TIME exits are by hand and listed in the ladder sheet).
"""
import json, math, sys
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import condition_ladder as CL

TRADE_DATE = sys.argv[1] if len(sys.argv) > 1 else "2026-11-23"
E = json.loads((ROOT / "backtest/live/unusual_episodes.json").read_text(encoding="utf-8"))["eps"]
T = [r for r in json.loads((ROOT / "backtest/strategy_dash_live/trades.json").read_text(encoding="utf-8"))["rows"] if r["tef"] == "PASS"]
P = json.loads((ROOT / "live/positions.json").read_text(encoding="utf-8"))
by_vehicle = {}
for r in T:
    if "/" not in r["symbol"] or r["symbol"].startswith("^"): by_vehicle[r["vehicle"]] = r
    else: by_vehicle.setdefault("pairs", []).append(r)
FR = CL.FR
sessions_since = int(np.busday_count(TRADE_DATE, date.today().isoformat()))
rows, basket = [], []
for p in P["positions"]:
    if p["sec_type"] != "STK" or str(p.get("first_fill"))[:10] != TRADE_DATE: continue
    sym = p["symbol"].replace(" ", "-"); side = 1 if p["qty"] > 0 else -1; q = int(abs(p["qty"])); avg = p["avg_cost"]; mk = p.get("mark")
    r = by_vehicle.get(sym)
    base = dict(symbol=sym, side="long" if side > 0 else "short", qty=q, avg_cost=round(avg, 2), mark=None if mk is None else round(mk, 2))
    if not r or (r["direction"] == "long") != (side > 0):
        pair = next((x for x in by_vehicle.get("pairs", []) if sym in x["vehicle"].split("/")), None)
        why = (f"one leg of the {pair['symbol']} pair ticket: the study is on the ratio, so it says nothing about this leg alone - keep the fixed ladder or close"
               if pair else "no matching ticket in the saved run")
        rows.append({**base, "method": "none", "note": why}); continue
    LENS = {"Daily move": "day", "Opening gap": "gap", "Consecutive days": "streak", "4-day return": "r4", "5-day return": "r5"}
    h = int(r["hold_sessions"]); key = f"{r['symbol']}|{LENS.get(r['lens'], r['lens'])}"
    Pth = CL.paths(E.get(key) or [], side, h)
    lv = CL.levels(Pth)
    if not lv:
        rows.append({**base, "method": "none", "note": f"study {key}: only {len(Pth)} full {h}-session episodes (< 8)"}); continue
    chk = CL.check(Pth)
    px = lambda pct: round(avg * (1 + side * pct / 100), 2)
    qs = [int(math.floor(q * f)) for f in FR]; qs[0] += q - sum(qs)
    pl = lambda pct, n: round(avg * pct / 100 * n)
    cur = None if mk is None else round((mk - avg) / avg * 100 * side, 2)
    row = {**base, "method": "condition", "study": key + (" (index study, traded via " + sym + ")" if r["symbol"] != sym else ""), "episodes": lv["n"], "hold_sessions": h,
           "exit_date": r["exit_date"], "session_now": sessions_since, "open_pl_pct": cur}
    for i in range(4):
        row.update({f"t{i + 1}_pct": lv["tk"][i], f"t{i + 1}": px(lv["tk"][i]), f"t{i + 1}_qty": qs[i], f"t{i + 1}_pl": pl(lv["tk"][i], qs[i])})
    row.update(l1_pct=lv["l1"], l1=px(lv["l1"]), l1_qty=qs[0], l1_pl=pl(lv["l1"], qs[0]), l2_pct=lv["l2"], l2=px(lv["l2"]), l2_qty=q - qs[0], l2_pl=pl(lv["l2"], q - qs[0]),
               pace_session=lv["mid"], pace_pct=lv["pace"], pace_level=px(lv["pace"]), median_path_end_pct=lv["median_path"][-1],
               replay_condition=f"{chk['condition']['avg']:+.2f}% avg, {chk['condition']['win']}% win" if chk else "",
               replay_fixed_4_8_12_16=f"{chk['fixed_4_8_12_16']['avg']:+.2f}% avg, {chk['fixed_4_8_12_16']['win']}% win" if chk else "",
               replay_hold=f"{chk['hold']['avg']:+.2f}% avg, {chk['hold']['win']}% win" if chk else "",
               note=f"PACE: at session {lv['mid']} exit the balance if worse than {px(lv['pace'])} ({lv['pace']:+.2f}%); TIME: exit the balance on {r['exit_date']}")
    rows.append(row)
    act = "SELL" if side > 0 else "BUY"
    for i in range(4):
        if qs[i] <= 0: continue
        g = f"AQIC-{sym}-T{i + 1}"
        b = dict(Action=act, Quantity=qs[i], Symbol=p["symbol"], SecType="STK", Exchange="SMART", Currency="USD", TimeInForce="GTC", OcaGroup=g, OcaType=1,
                 OrderRef=f"AQI cond ladder {sym} T{i + 1}/{'L1' if i == 0 else 'L2'}")
        basket.append({**b, "OrderType": "LMT", "LmtPrice": px(lv["tk"][i]), "AuxPrice": ""})
        basket.append({**b, "OrderType": "STP", "LmtPrice": "", "AuxPrice": px(lv["l1"] if i == 0 else lv["l2"])})
today = date.today().isoformat()
D = pd.DataFrame(rows); D.to_csv(ROOT / f"reports/baskets/AQI_condition_ladder_{today}.csv", index=False)
pd.DataFrame(basket).to_csv(ROOT / f"reports/baskets/AQI_condition_exit_basket_{today}.csv", index=False)
show = [c for c in ["symbol", "side", "qty", "avg_cost", "study", "episodes", "hold_sessions", "t1_pct", "t2_pct", "t3_pct", "t4_pct", "l1_pct", "l2_pct", "pace_session", "pace_pct",
                    "replay_condition", "replay_fixed_4_8_12_16", "replay_hold", "note"] if c in D]
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
print(D[show].to_string()); print(len(basket), "exit orders")
