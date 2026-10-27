"""bounce_watch.py - SELL THE BOUNCE on single-stock 4-day washouts (Brad 2026-10-19: "what if we look for a bounce in these names to then short?" ->
"Desk now"). Evidence (bounce test, 2026-10-19, pre-registered): a single stock whose 4-day return is in its own bottom 3% (fourday_lookbook.py),
then CLOSES at or above the 50% retrace of that 4-day drop within 10 sessions, shorted at that close, beat its normal drift on 57.7% (+5d) / 58.7%
(+10d) of class-weeks (p <= 0.0001; since 2021 58.6 / 57.5%), vs 52-54% for the same rule from random dates. Only ~45% of washouts bounce that far.
ETFs / indexes / futures: NO (index washouts keep recovering). Typical edge is small (+0.4-0.7% drift-adjusted) -> the house band sizes it 0.

  --arm     (nightly, after fourday_lookbook.py) add every washed-out single stock to web/data/bounce_watch.json: trigger = washout close + 50% of the
            4-day drop, stop = the pre-drop close (full retrace = no dead cat), target = the washout low, expires 10 sessions after the washout.
  --check   (15:50 Mon-Fri, task AQI_BounceWatch_1550) IBKR live mid >= trigger -> TRIGGERED. Then: skip if held / earnings inside 10 sessions / an earlier
            trigger or a held SHORT in the same cluster (60-session corr >= 0.7). Survivors go into web/data/stb_plan_<date>.json and are booked at once by
            deploy_kelly_tranche (short stock, live IBKR mid, exits = stop / target / 10-session time rung) - ONLY if `size_usd` > 0 in the watch file.
            size_usd = 0 (the default: Blend 0) -> triggers are recorded as STAGED, nothing booked, until Brad knowingly sets a size.
IBKR client 64.
"""
import argparse, json, math, subprocess, sys
from datetime import datetime, date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
BASE = Path(__file__).resolve().parent; D = BASE / "web" / "data"; WF = D / "bounce_watch.json"; sys.path.insert(0, str(BASE))
HOLD, EXPIRE, CORR = 10, 10, 0.7
ap = argparse.ArgumentParser(); ap.add_argument("--arm", action="store_true"); ap.add_argument("--check", action="store_true"); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
W = json.loads(WF.read_text(encoding="utf-8")) if WF.exists() else {"size_usd": 0, "watch": [], "log": []}
today = date.today(); now = datetime.now().strftime("%Y-%m-%d %H:%M")
def save():
    if not a.dry: WF.write_text(json.dumps(W, indent=1), encoding="utf-8")

if a.arm:
    L = json.loads((BASE / "backtest" / "fourday_lookbook.json").read_text(encoding="utf-8"))
    low = [c for c in L["cards"] if c["class"] == "stocks" and c["side"] == "low"]
    have = {(w["t"], w["touched"]) for w in W["watch"]}
    new = [c for c in low if (c["t"], c["touched"]) not in have]
    if new:
        px = yf.download(sorted({c["t"] for c in new}), period="2mo", auto_adjust=True, progress=False)["Close"]
        px = px.to_frame(new[0]["t"]) if isinstance(px, pd.Series) else px; px.index = pd.to_datetime(px.index).tz_localize(None)
        for c in new:
            s = px[c["t"]].dropna(); s = s[s.index <= pd.Timestamp(L["asof"])]
            if pd.Timestamp(c["touched"]) not in s.index: continue
            i = list(s.index).index(pd.Timestamp(c["touched"])); c0, c4 = float(s.iloc[i]), float(s.iloc[i - 4])
            if c4 <= c0: continue
            W["watch"].append({"t": c["t"], "touched": c["touched"], "c4": round(c4, 2), "c0": round(c0, 2), "trigger": round(c0 + 0.5 * (c4 - c0), 2),
                               "expires": str(np.busday_offset(np.datetime64(c["touched"]), EXPIRE, roll="forward")), "r4": c["r4"], "status": "armed", "armed": now})
    for w in W["watch"]:
        if w["status"] == "armed" and w["expires"] < str(today): w["status"] = "expired"
    save(); arm = [w for w in W["watch"] if w["status"] == "armed"]
    print(f"bounce_watch --arm: +{len(new)} new, {len(arm)} armed: " + ", ".join(f"{w['t']} >= {w['trigger']}" for w in arm))

if a.check:
    arm = [w for w in W["watch"] if w["status"] == "armed" and w["expires"] >= str(today) and w["touched"] < str(today)]
    if not arm: print("bounce_watch --check: nothing armed"); sys.exit(0)
    import ib_fetch as I
    from ib_async import Stock
    ok = lambda x: x is not None and not (isinstance(x, float) and math.isnan(x)) and x > 0
    ib = I.connect(client_id=64)[0]; live = {}
    try:
        ib.reqMarketDataType(3); tk = {}
        for w in arm:
            q = ib.qualifyContracts(Stock(w["t"], "SMART", "USD"))
            if q: tk[w["t"]] = ib.reqMktData(q[0], "", False, False)
        ib.sleep(5)
        for t, x in tk.items():
            if ok(x.bid) and ok(x.ask) and x.bid >= 0.5 * x.ask: live[t] = round((x.bid + x.ask) / 2, 4)
    finally:
        ib.disconnect()
    import flash
    held = {h["sym"]: h["dir"] for h in flash.held_book()}
    EV = (json.loads((BASE / "ledger" / "events.json").read_text(encoding="utf-8")).get("earnings") or {})
    hit = [w for w in arm if w["t"] in live and live[w["t"]] >= w["trigger"]]
    print(f"bounce_watch --check {now}: {len(arm)} armed, {len(live)} priced, {len(hit)} at/above trigger: " + ", ".join(f"{w['t']} {live[w['t']]} >= {w['trigger']}" for w in hit))
    if not hit: save(); sys.exit(0)
    names = sorted({w["t"] for w in hit} | {s for s, d_ in held.items() if d_ == "short" and "=" not in s and "^" not in s})
    cl = yf.download(names, period="6mo", auto_adjust=True, progress=False)["Close"]; cl = cl.to_frame(names[0]) if isinstance(cl, pd.Series) else cl
    r = cl.pct_change().tail(60)
    legs, taken = [], [s for s, d_ in held.items() if d_ == "short" and s in r]
    for w in sorted(hit, key=lambda w: w["r4"]):                       # deepest washout first
        t, px = w["t"], live[w["t"]]; why = None
        e = EV.get(t)
        if t in held: why = f"already in the book ({held[t]})"
        elif e and str(today) <= e <= str(np.busday_offset(np.datetime64(str(today)), HOLD, roll="forward")): why = f"earnings {e} inside the {HOLD}-session hold"
        else:
            same = next((s for s in taken if t in r and r[t].corr(r[s]) >= CORR), None)
            if same: why = f"same bet as {same} (60-session corr >= {CORR})"
        w.update({"status": "triggered", "trig_px": px, "trig_at": now})
        if why: w["skip"] = why; print(f"  {t}: triggered @ {px} - SKIP: {why}"); continue
        taken.append(t)
        stop_pct = -round((w["c4"] / px - 1) * 100, 2); tgt_pct = round((1 - w["c0"] / px) * 100, 2)
        if W.get("size_usd", 0) <= 0:
            w["staged"] = True; print(f"  {t}: triggered @ {px} - STAGED (size_usd 0: Blend 0, no override) stop {w['c4']} / target {w['c0']}"); continue
        legs.append({"id": f"stb_{t.lower()}_{today:%m%d}_stb", "ticker": t, "structure": "short_index", "target_usd": int(W["size_usd"]), "px_src": "ibkr",
                     "feed": "Sell the Bounce", "horizon_d": HOLD, "ladder_exempt": True,
                     "exit_levels_pct": {"stop": stop_pct, "targets": [[tgt_pct, 100]], "src": f"sell-the-bounce: stop = pre-drop close {w['c4']}, target = washout low {w['c0']}"},
                     "sym": f"{t} short - sell-the-bounce ({today:%b %d})",
                     "note": (f"Sell-the-bounce (Brad 2026-10-19 'Desk now'): {t} washed out {w['touched']} (4-day {w['r4']:+.1f}%, bottom 3% of its history), closed back "
                              f"above the 50% retrace {w['trigger']} -> short at the live IBKR mid {px}. Group evidence: single stocks shorted at the bounce beat drift on "
                              f"57.7% (+5d) / 58.7% (+10d) of class-weeks vs 52-54% placebo. House Blend = 0 (median 0.4-0.7%); size ${int(W['size_usd']):,} = Brad's override. "
                              f"Exits: stop {w['c4']} (full retrace), target {w['c0']} (washout low), time {HOLD} sessions.")})
    W["log"].append({"at": now, "armed": len(arm), "triggered": [w["t"] for w in hit], "booked": [l["ticker"] for l in legs]}); save()
    if legs and not a.dry:
        plan = f"stb_plan_{today}.json"
        (D / plan).write_text(json.dumps({"tranches": 1, "date": str(today), "times": [now[11:]], "built": now, "legs": legs}, indent=1), encoding="utf-8")
        print(subprocess.run([sys.executable, "deploy_kelly_tranche.py", "--tranche", "1", "--plan", plan], cwd=BASE, capture_output=True, text=True).stdout[-1500:])
