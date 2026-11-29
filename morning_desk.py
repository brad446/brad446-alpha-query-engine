"""morning_desk.py - the trader's morning page, built from what already exists (Brad 2026-11-10: "deliver this each morning to the Artifacts dashboard ...
easy understanding, access and delivery for a trader each morning").

    python morning_desk.py        writes morning_desk/desk.json (+ a dated copy) and prints one summary line of JSON for the publish task

No new study and no new signal. It reads the Flash primary ideas, the 09:35 Gap Read, the macro studies, the open book and the event calendar, and puts the
20/30/30/20 exits on each trade with ladder.py, the same geometry the desk uses. L1 sells 20%, L2 sells the balance (Brad 2026-11-10). Nothing is transmitted.
Claude scheduled tasks morning-desk-preopen / -open / -final upload the file to the private dashboard (URL below) and send the push.
"""
import json, re, sys
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import binomtest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import ladder
import event_calendar as EC

URL = "https://claude.ai/artifact/66Mzy9Qno4PC1UCteHsNwn"
OUT = ROOT / "morning_desk"
OPT_CAP = 0.0075       # option structures: 0.75% of NAV at full width (STORM launch preference)
STRUCT = {"Short put spread (bull put)": "bull_put_spread", "Long call spread": "call_spread",
          "Short call spread (bear call)": "bear_call_spread", "Long put spread": "put_spread"}


def load(p, default=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return default


def tranches(n):
    a = [int(round(n * f)) for f in (.2, .3, .3)]
    a.append(n - sum(a))
    return a


def strike_step(px):
    return 2.5 if px < 100 else 5 if px < 500 else 10


def listed(v, px):
    s = strike_step(px)
    return round(round(v / s) * s, 2)


def house(k_win, n, base):
    """the house odds test: at least 10 episodes, 5+ points from base, two-sided binomial p < 0.10."""
    p = float(binomtest(int(round(k_win / 100 * n)), int(n), base / 100).pvalue)
    return p, (n >= 10 and abs(k_win - base) >= 5 and p < .10)


def source_row(sym):
    """the study row behind a primary idea, for its sample size and p-value."""
    for r in load(ROOT / "web/data/cand_rangeclose.json", []) or []:
        if r.get("inst") == sym: return {"n": r.get("n"), "neff": r.get("neff"), "p": r.get("pval")}
    for f in ("dt_ideas.json", "dt_ideas_commodities.json"):
        for r in (load(ROOT / "web/data" / f, {}) or {}).get("ideas", []):
            if r.get("t") == sym: return {"n": r.get("n"), "neff": r.get("neff"), "p": r.get("pval"), "sdet": r.get("sdet"), "cls": r.get("cls")}
    return {}


def build_trade(r, nav):
    px, st = float(r["px"]), r.get("struct") or ""
    src = source_row(r["sym"])
    out = {"sym": r["sym"], "side": r["dir"], "structure": st, "source": ", ".join(r.get("srcs") or []), "signal": re.sub(r"[^\x20-\x7e]+", "", r.get("signal") or "").strip(),
           "win": round(float(r["win"]), 1), "base": round(float(r["base"]), 1), "edge": round(float(r["win"]) - float(r["base"]), 1), "n": src.get("n"), "p": src.get("p"), "horizon": r.get("h"), "exit_date": r.get("t_exit"),
           "ref_px": round(px, 2), "ref_date": r.get("asof"), "size_pct": round(float(r.get("blend") or 0) * 100, 2), "strikes": "", "unit": "", "qty": None, "action": "", "basis": "",
           "t1": None, "t2": None, "t3": None, "t4": None, "q1": None, "q2": None, "q3": None, "q4": None, "l1": None, "l1_qty": None, "l2": None, "l2_qty": None, "loss_usd": None,
           "note": "", "tef": "L2 directional exhaustion" if r["dir"] == "long" else "Check mandate"}
    if st == "Long stock" and r["dir"] == "long":
        n = int(nav * float(r["blend"]) / px)
        g = ladder.rungs({"structure": "long_equity"}, px)
        out.update(unit="shares", qty=n, basis="Stock price", action=f"Buy {n} {r['sym']}")
    elif st in STRUCT:
        m = re.findall(r"(sell|buy) the ([\d.]+) (put|call)", src.get("sdet") or "", re.I)
        sell = next((float(x[1]) for x in m if x[0].lower() == "sell"), None); buy = next((float(x[1]) for x in m if x[0].lower() == "buy"), None)
        if sell is None or buy is None:
            out.update(basis="None", note="The study gave no strikes for this spread. Set the structure on the live chain before using it.")
            return out, 0.0, 0.0
        sell, buy = listed(sell, px), listed(buy, px)
        w = abs(sell - buy)
        if w <= 0:
            out.update(basis="None", note="The strikes round to the same level. Set the structure on the live chain.")
            return out, 0.0, 0.0
        n = int(OPT_CAP * nav / (w * 100))
        wide_one = False
        if n < 1:                                # one contract is allowed up to 1% of NAV at full width (the credit brings the true loss back under the cap); flagged on the card
            if w * 100 > 0.01 * nav:
                out.update(basis="None", note=f"One spread at this width is more than 1% of NAV. Not sized.")
                return out, 0.0, 0.0
            n, wide_one = 1, True
        g = ladder.spread_rungs({"structure": STRUCT[st], "short_strike": sell, "long_strike": buy}, px)
        out.update(unit="contracts", qty=n, basis="Stock price, option executes", strikes=f"Sell {sell:g} / Buy {buy:g} {'puts' if 'put' in st.lower() else 'calls'}",
                   action=f"{'Sell' if STRUCT[st] in ('bull_put_spread', 'bear_call_spread') else 'Buy'} {n} {r['sym']} {sell:g}/{buy:g} {'put' if 'put' in st.lower() else 'call'} spread{'s' if n != 1 else ''}",
                   note="Strikes are rounded to likely listed levels. Confirm them on the live chain and use the first expiry after the exit date." + (f" One contract is {w * 100 / nav * 100:.2f}% of the account at full width, above the {OPT_CAP * 100:.2f}% cap before the credit." if wide_one else ""))
    else:
        out.update(basis="None", note=f"{st}: exits are set on the premium or margin once filled, so no price levels are shown here.")
        return out, 0.0, 0.0
    q = tranches(n)
    l1q = q[0]
    l2q = n - l1q
    out.update(t1=g["tp"][0], t2=g["tp"][1], t3=g["tp"][2], t4=g["tp"][3], q1=q[0], q2=q[1], q3=q[2], q4=q[3], l1=g["cl"][0] if l1q else None, l1_qty=l1q, l2=g["cl"][1], l2_qty=l2q)
    stock = out["unit"] == "shares"
    loss = (l1q * (px - g["cl"][0]) + l2q * (px - g["cl"][1])) if stock else w * 100 * n
    out["loss_usd"] = round(loss)
    return out, (loss if stock else 0.0), (0.0 if stock else loss)


def uncovered_shorts():
    """short options with no matching long option or stock behind them (house rule: no naked short options)."""
    pos = (load(ROOT / "live/positions.json", {}) or {}).get("positions", [])
    stk = {p["symbol"]: p["qty"] for p in pos if p.get("sec_type") == "STK"}
    book = {}
    for p in pos:
        if p.get("sec_type") == "OPT":
            b = book.setdefault((p["symbol"], p.get("right")), [0, 0])
            b[0 if p["qty"] < 0 else 1] += abs(p["qty"])
    out = []
    for (s, rt), (sh, lg) in sorted(book.items()):
        un = sh - lg
        if rt == "C": un -= max(0, stk.get(s, 0)) / 100
        if un > 0: out.append(f"{un:g} {s} short {'calls' if rt == 'C' else 'puts'}")
    return out


def gap_rows(trades):
    G = load(ROOT / "web/data/gap_regime.json", {}) or {}
    ev = (EC.load().get("earnings") or {})
    today = date.today(); prev_bd = str(np.busday_offset(np.datetime64(today), -1, roll="backward"))
    fresh = str(G.get("generated", ""))[:10] == today.isoformat() and str(G.get("generated", ""))[11:16] >= "09:30"
    live = {(s["tk"], s["group"]) for s in G.get("standouts", []) if s.get("live")}
    rows, flags = [], []
    if not fresh: return rows, flags, False, G
    for key, g in (G.get("groups") or {}).items():
        for t in g.get("today") or []:
            r = next((x for x in g["names"] if x["tk"] == t["tk"]), {})
            n, win, standout = r.get("n") or 0, r.get("win_abs"), (t["tk"], key) in live
            base = None
            try:
                c = pd.read_pickle(ROOT / f"cache/ibkr_bars/{t['tk']}.pkl")["Close"].dropna()
                c = c[c.index >= pd.Timestamp(g["regime"])]
                f = (c.shift(-10) / c - 1).dropna()
                base = round(float((f > 0).mean() * 100), 1) if len(f) >= 20 else None
            except Exception:
                pass
            p, passed = house(win, n, base) if (win is not None and base is not None and n) else (None, False)
            if not standout: verdict, why = "No trade", f"Did not beat its group ({win}% against {g.get('win_abs')}%)."
            elif n < 10: verdict, why = "No trade", f"Only {n} past cases. The odds test needs 10."
            elif base is None: verdict, why = "No trade", "No measured base rate for this name."
            elif not passed: verdict, why = "No trade", f"Fails the odds test ({win}% against {base}% normal, p {p:.2f})."
            else: verdict, why = "Candidate", "Clears the odds test. Size it in the Query Machine before trading."
            note = []
            if abs(t["gap"]) >= 15: note.append("Very large gap. Check the print before trusting it.")
            e = ev.get(t["tk"])
            if e and prev_bd <= e <= today.isoformat(): note.append(f"Earnings {e}. The study does not separate earnings gaps.")
            lens = "Mirror test" if key.endswith("_m") else "Tested direction"
            rows.append({"tk": t["tk"], "name": t.get("name") or t["tk"], "group": g.get("label"), "lens": lens, "gap": t["gap"], "threshold": g.get("thr"), "n": n, "win": win, "group_win": g.get("win_abs"), "base": base,
                         "p": round(p, 3) if p is not None else None, "median": r.get("med_abs"), "win_vs_qqq": r.get("win_rel"), "median_vs_qqq": r.get("med_rel"), "regime": g.get("regime_lbl"), "verdict": verdict, "why": why, "note": " ".join(note)})
            same = [x["sym"] for x in trades if x["sym"] in [q["tk"] for q in g["names"]] and x["sym"] != t["tk"]]
            if same: flags.append({"level": "watch", "text": f"{t['tk']} gapped {t['gap']:+.2f}%. {', '.join(same)} on today's sheet is in the same group. Check why before entering."})
    rows.sort(key=lambda x: (x["verdict"] != "Candidate", -abs(x["gap"])))
    return rows, flags, True, G


MACRO_DROPPED = []


def macro_rows():
    rows = []
    R = load(ROOT / "research_macro/global_rates_ideas.json", {}) or {}
    for i in R.get("ideas", []):
        if i.get("setup_key") not in (i.get("setups_firing_today") or []): continue
        if i.get("setup_key") == "state": continue
        p, ok = house(i["win"], i["n"], i["base"])
        rec = ((i.get("regime") or {}).get("since_2025") or {})
        if ok and i["win"] > i["base"] and (rec.get("n") or 0) >= 5 and (rec.get("edge") or 0) <= -5:   # Brad 2026-11-23: drop setups the since-2025 record contradicts
            MACRO_DROPPED.append(f"{i['id']} (since 2025 {rec.get('win')}% vs {rec.get('base')}%, n{rec.get('n')})"); continue
        if ok and i["win"] > i["base"]:
            lad = ladder.macro_spread_rungs(i["sigma_h"]) if i.get("kind") in ("spread", "curve") and i.get("sigma_h") else None
            lv = {f"t{j + 1}": (lad["tp"][j] if lad else None) for j in range(4)}
            lv.update(l1=lad["l1"] if lad else None, l2=lad["l2"] if lad else None, sigma=i.get("sigma_h"), exit_date=str(np.busday_offset(np.datetime64(R.get("asof")), int(i.get("primary_horizon") or 21), roll="forward")))
            rows.append({**lv, "id": i["id"], "market": i.get("instrument"), "read": f"{i.get('direction', '')}, {i.get('primary_horizon')} sessions".strip(), "setup": (i.get("setup_rule") or "").split(" - ")[0], "win": i["win"], "base": i["base"], "n": i["n"], "p": round(p, 3),
                         "vehicle": i.get("vehicle") or "No vehicle on file", "mandate": "On mandate" if i.get("setup_key") in ("washout", "lo65") else "Check mandate", "exits": "" if lad else "Outrights use the futures margin ladder, not the spread ladder.", "asof": R.get("asof")})
    F = load(ROOT / "research_macro/fx_exhaustion.json", {}) or {}                  # Brad 2026-11-23: sized FX exhaustion fades join the macro section
    for r in F.get("rows", []):
        z = r.get("sizing_10d") or {}
        if not r.get("firing_today") or not z.get("blend"): continue
        f = r["full"]["10d"]; s25 = (r.get("since_2025") or {}).get("10d") or {}
        pair = r["instrument"]; usd_base = pair.startswith("USD")
        rows.append({"t1": None, "t2": None, "t3": None, "t4": None, "l1": None, "l2": None, "sigma": None,
                     "exit_date": str(np.busday_offset(np.datetime64(str(F.get("generated", ""))[:10]), 10, roll="forward")),
                     "id": r["id"], "market": pair, "read": f"fade the dollar's stretch ({'sell' if usd_base else 'buy'} {pair}), 10 sessions",
                     "setup": r.get("rule"), "win": f["win"], "base": f["base_win"], "n": f["n"], "p": None,
                     "vehicle": f"{'sell' if usd_base else 'buy'} {pair} spot / CME future; Brier size {z['blend']:.0f}% NAV (probe)",
                     "mandate": "On mandate (exhaustion fade)", "exits": f"No rung ladder for FX yet: 10-session time exit; worst 10th pct {f['p10']}%. Since 2025 n{s25.get('n')} {s25.get('win')}% vs {s25.get('base_win')}%.",
                     "asof": str(F.get("generated", ""))[:10]})
    rows.sort(key=lambda x: (x["p"] is None, x["p"] or 0))
    return rows[:8]


def frozen_sheet(today):
    """the day's sheet is fixed at its first edition. A later rebuild would pick up a moved account value or a research file rewritten intraday (Nov 10: dt_ideas.json
    was rebuilt at 11:27 on intraday prices, which dropped MELI and changed TEAM's strikes on the 11:52 edition)."""
    ideas_t = (ROOT / "candidates" / "primary_ideas.json").stat().st_mtime if (ROOT / "candidates" / "primary_ideas.json").exists() else 0
    for ed in ("preopen", "open", "final"):
        f = OUT / f"{today.isoformat()}_{ed}.json"
        d = load(f)
        # a sheet built BEFORE the latest idea list (a late morning refresh, Nov 11) is not the day's sheet: rebuild from the new ideas
        if d and d.get("trades") and f.stat().st_mtime >= ideas_t: return d["trades"]
    return None


def intraday(syms):
    """{sym: {open, last, high, low, at}} from today's regular-session 1-minute bars. Empty for a name with no bars, or none newer than 20 minutes."""
    import yfinance as yf
    out = {}
    if not syms: return out
    df = yf.download(list(syms), period="1d", interval="1m", prepost=False, group_by="ticker", auto_adjust=False, progress=False)
    now = pd.Timestamp.now(tz="America/New_York")
    for s in syms:
        try:
            x = (df[s] if isinstance(df.columns, pd.MultiIndex) else df).dropna(subset=["Close"])
            x.index = x.index.tz_convert("America/New_York")
            x = x[[t.date() == now.date() for t in x.index]].between_time("09:30", "16:00")
            if len(x) and (now - x.index[-1]).total_seconds() <= 1200:
                out[s] = dict(open=float(x["Open"].iloc[0]), last=float(x["Close"].iloc[-1]), high=float(x["High"].max()), low=float(x["Low"].min()), at=x.index[-1].strftime("%H:%M"))
        except Exception:
            pass
    return out


def midday_check(trades, gaps, ideas):
    """is each trade on this morning's sheet still worth entering? Valid, Weak (touched L1, or below the study's thesis level), Late (ran too far to chase), Out (traded through L2), In book."""
    fails = {r["sym"]: r.get("fail") for r in ideas}
    pos = (load(ROOT / "live/positions.json", {}) or {}).get("positions", [])
    px = intraday(sorted({t["sym"] for t in trades} | {g["tk"] for g in gaps} | {"SPY", "QQQ"}))
    for t in trades:
        q = px.get(t["sym"])
        t.update(midday_status=None, last=None, vs_ref=None, session_low=None, session_high=None, midday_note=None)
        if not q:
            t.update(midday_status="No price", midday_note="No recent price. Check it on your screen before entering.")
            continue
        if abs(q["last"] / t["ref_px"] - 1) > .25:
            t.update(midday_status="No price", midday_note="The price looks wrong against the reference. Check it on your screen before entering.")
            continue
        ref, l1, l2 = t["ref_px"], t.get("l1"), t.get("l2")
        t.update(last=round(q["last"], 2), vs_ref=round((q["last"] / ref - 1) * 100, 2), session_low=round(q["low"], 2), session_high=round(q["high"], 2))
        held = [p for p in pos if p["symbol"] == t["sym"] and p.get("sec_type") == ("STK" if t["unit"] == "shares" else "OPT")]
        fail = fails.get(t["sym"])
        if held and t["unit"] == "shares" and held[0]["qty"] > 0:
            g = ladder.rungs({"structure": "long_equity"}, float(held[0]["avg_cost"]))
            status, note = "In book", f"Filled {held[0]['qty']:g} at {float(held[0]['avg_cost']):.2f}. From that fill, Take 1 is {g['tp'][0]:.2f} and L1 is {g['cl'][0]:.2f}."
        elif held and t["unit"] != "shares":
            status, note = "In book", "Option legs are in the account. Manage it on the stock-price levels above."
        elif l2 is None:
            status, note = "No levels", "This row has no exit levels. Review it by hand."
        elif q["low"] <= l2:
            status, note = "Out", f"Traded down to {q['low']:.2f}, through its final stop at {l2:.2f}. Drop it for today."
        elif l1 is not None and q["low"] <= l1:
            status, note = "Weak", f"Touched its L1 level of {l1:.2f} today, with a low of {q['low']:.2f}. If you still enter, reset the levels to your fill."
        elif fail is not None and q["last"] <= fail:
            status, note = "Weak", f"Below its thesis level of {fail:.2f}. Wait for it to get back above before entering."
        elif t.get("t1") is not None and q["high"] >= t["t1"]:
            status, note = "Late", f"Already reached Take 1 at {t['t1']:.2f} today. Do not chase."
        elif t.get("t1") is not None and q["last"] >= ref + .5 * (t["t1"] - ref):
            status, note = "Late", f"Has run more than halfway to Take 1. Do not chase."
        else:
            status, note = "Valid", "Inside its levels. Still enterable near here."
        t.update(midday_status=status, midday_note=note)
    for g in gaps:
        q = px.get(g["tk"])
        if q: g["note"] = (str(g.get("note") or "") + f" Since the open: {(q['last'] / q['open'] - 1) * 100:+.1f}%.").strip()
    tape = []
    for s in ("SPY", "QQQ"):
        try:
            c = pd.read_pickle(ROOT / f"cache/ibkr_bars/{s}.pkl")["Close"].dropna(); c = c[c.index < pd.Timestamp(date.today())]
            tape.append(f"{s} {(px[s]['last'] / float(c.iloc[-1]) - 1) * 100:+.1f}%")
        except Exception:
            pass
    return max((v["at"] for v in px.values()), default=None), ", ".join(tape)


def strategy_cards(folder, label, hold_key):
    """Brad 2026-11-16 ('yes'): the TEF-gated tickets of the Unusual Moves Strategy (daily) and the Weekly sheet, as trade-sheet cards.
    Read from the files their own dashboards use (backtest/strategy_dash*/); nothing is re-tested here."""
    T = (load(ROOT / "backtest" / folder / "trades.json", {}) or {}).get("rows", [])
    L = (load(ROOT / "backtest" / folder / "ladder.json", {}) or {}).get("rows", [])
    S = ((load(ROOT / "backtest" / folder / "summary.json", {}) or {}).get("rows") or [{}])[0]
    out = []
    for r in T:
        if r.get("tef") != "PASS": continue
        lv = {x["rung"]: x for x in L if x.get("symbol") == r["symbol"]}
        px = lambda k: (lv.get(k) or {}).get("price")
        sh = r.get("shares"); stock = r.get("kind", "stock") == "stock" or (not r.get("kind") and not r.get("contracts") and "/" not in r["symbol"] and "=F" not in r["symbol"])
        q = (lambda f: int(round(sh * f)) if (sh and stock) else None)
        hold = r.get(hold_key); unit_h = "weeks" if hold_key == "hold_weeks" else "sessions"
        held = f" In the book: {r['held']}." if r.get("held") else ""
        out.append({"sym": r["symbol"], "side": r["direction"], "structure": r.get("structure") or r.get("trade"), "action": r.get("trade"),
                    "source": label, "signal": f"{r.get('lens')}: {r.get('signal')} ({r.get('tail')} tail)", "win": r.get("win_pct"), "base": r.get("normal_pct"),
                    "edge": r.get("edge_pts"), "n": r.get("episodes"), "p": r.get("p"), "horizon": f"{hold} {unit_h}", "exit_date": r.get("exit_date"),
                    "ref_px": r.get("entry_px"), "size_pct": r.get("size_pct_nav"), "strikes": None, "unit": "shares" if (sh and stock) else "contracts",
                    "qty": sh if (sh and stock) else r.get("contracts"), "basis": "the last close" if stock else (r.get("ladder_basis") or "the hold's volatility"),
                    "t1": px("T1"), "t2": px("T2"), "t3": px("T3"), "t4": px("T4"), "q1": q(.2), "q2": q(.3), "q3": q(.3), "q4": q(.2),
                    "l1": px("L1"), "l1_qty": q(.2), "l2": px("L2"), "l2_qty": (sh - q(.2)) if (sh and stock) else None,
                    "loss_usd": abs(r["both_stops_usd"]) if r.get("both_stops_usd") is not None else None,
                    "tef": f"TEF pass, {r.get('horizons_agreeing')} of 3 horizons pass, ladder replay {r.get('ladder_avg_pct')}% avg",
                    "note": ((r.get("structure") or "") + ". " if r.get("structure") and r.get("structure") != r.get("trade") else "") + (r.get("sizing_note") + ". " if r.get("sizing_note") else "")
                            + f"Built {S.get('built', '?')} on {S.get('asof') or S.get('week')}." + held})
    return out, S


def book_note(sym):
    """Brad 2026-11-16: what the live book already holds in each leg of an intraday ticket (stocks by symbol, futures by root)."""
    pos = (load(ROOT / "live/positions.json", {}) or {}).get("positions", [])
    out = []
    for leg in str(sym).split("/"):
        root = leg.replace("=F", "").lstrip("^")
        for p in pos:
            if p.get("symbol") == root and p.get("qty"):
                kind = {"STK": "shares", "FUT": "futures", "OPT": ("calls" if p.get("right") == "C" else "puts"), "FOP": "futures options"}.get(p.get("sec_type"), p.get("sec_type"))
                out.append(f"{root} {'long' if p['qty'] > 0 else 'short'} {abs(p['qty']):g} {kind}")
    return "; ".join(out)


def main():
    now = datetime.now(); today = date.today()
    hm = now.strftime("%H:%M")
    edition = "Pre-open" if hm < "09:36" else "Open" if hm < "10:03" else "Final" if hm < "12:00" else "Midday"
    acct = load(ROOT / "live/account.json", {}) or {}
    nav = float(acct.get("nlv") or 0)
    P = load(ROOT / "candidates/primary_ideas.json", {}) or {}
    L = load(ROOT / "candidates/latest.json", {}) or {}
    ideas = P.get("ideas", [])
    flags, trades = [], []
    stock_risk = spread_risk = 0.0
    if nav <= 0: flags.append({"level": "act", "text": "The account value is missing, so trades are not sized."})
    for r in [x for x in ideas if x.get("tier") == "trade"] if nav > 0 else []:
        row, a, b = build_trade(r, nav)
        trades.append(row); stock_risk += a; spread_risk += b
    frozen = frozen_sheet(today)
    if frozen:
        trades = frozen
        stock_risk = sum(t.get("loss_usd") or 0 for t in trades if t.get("unit") == "shares"); spread_risk = sum(t.get("loss_usd") or 0 for t in trades if t.get("unit") == "contracts")
    watch = [{"sym": r["sym"], "side": r["dir"], "structure": r.get("struct"), "win": r.get("win"), "base": r.get("base"), "why": "; ".join(r.get("why") or [])} for r in ideas if r.get("tier") != "trade"]

    gate = L.get("data_gate") or {"status": "degraded", "issues": ["No morning report"]}
    for t in (gate.get("issues") or [])[:3]:
        flags.append({"level": "watch", "text": "Data: " + re.sub(r"\s+", " ", re.split(r";|(?<=symbol\(s\)):", t)[0]).strip().rstrip(",")[:150] + "."})
    prev_bd = str(np.busday_offset(np.datetime64(today), -1, roll="backward"))
    if str(P.get("asof") or "") < prev_bd: flags.append({"level": "act", "text": f"The trade ideas are dated {P.get('asof')}. The morning build may not have finished, so treat the sheet as stale."})
    macro_ev = [m for m in EC.MACRO if m[0] == today.isoformat()]
    next_ev = next((m for m in EC.MACRO if m[0] > today.isoformat()), None)
    ev_names = lambda m: str(m[2])[:40]
    for m in macro_ev: flags.append({"level": "act", "text": f"{ev_names(m)} is today. Expect wider moves around the release."})
    for u in uncovered_shorts(): flags.append({"level": "act", "text": f"{u} have no long option or stock behind them. House rule is no naked short options."})
    if date.today().weekday() == 0:                      # Mondays: the Saturday forward-test scoreboard, one status line (Brad 2026-11-29)
        try:
            import forward_scoreboard; _fs = forward_scoreboard.summary()
            if _fs: flags.append({"level": "watch", "text": _fs})
        except Exception:
            pass
    try:
        import flash
        held = flash.held_book()
        chk = flash.book_check([{"sym": t["sym"], "dir": t["side"]} for t in trades], held) if trades else {}
        for k, notes in chk.items():
            for kind, text in notes:
                if kind in ("conflict", "adds", "agree"): flags.append({"level": "act" if kind == "conflict" else "watch", "text": f"{k.split('|')[0]}: {text}."})
        rep, _ = flash.held_events(held, [])
        for e, h, th, peers in rep[:6]:
            if e <= str(np.busday_offset(np.datetime64(today), 5, roll="forward")):
                flags.append({"level": "watch", "text": f"Held {h} reports {e}." + (f" Same theme in the book: {', '.join(peers)}." if peers else "")})
    except Exception as e:
        flags.append({"level": "watch", "text": f"The check against the open book did not run ({str(e)[:80]})."})

    gaps, gflags, gap_fresh, G = gap_rows(trades)
    flags += gflags
    midday_at, tape = midday_check(trades, gaps, ideas) if edition == "Midday" else (None, "")
    fr = G.get("futures_read") or {}
    if not gap_fresh: gap_status, fut_status = "Waiting for the 9:35 read", "Waiting for the 9:35 read"
    else:
        hhmm = str(G.get("generated"))[11:16]
        gap_status = f"Read at {hhmm}" + (". Early prints, can still change." if hhmm < "09:58" else "")   # Nov 10: Yahoo revised the 9:30 bar after 9:35 (PBF -3.67 -> -4.10, DK missed)
        fut_status = (f"{len(fr['pending'])} of {fr.get('universe')} not printed yet. Next read 10:00." if fr.get("pending") else "All read" if fr.get("printed") else "Not available in this read")
    cand = [g for g in gaps if g["verdict"] == "Candidate"]
    order = {"act": 0, "watch": 1, "info": 2}
    flags.sort(key=lambda f: order[f["level"]])
    macro = macro_rows()
    if MACRO_DROPPED: flags.append({"level": "info", "text": "Macro setups left off because their since-2025 record disagrees: " + "; ".join(MACRO_DROPPED) + "."})

    tn = len(trades)
    gtxt = ("Gaps are read at 9:35." if not gap_fresh else "No name triggered in the gap read." if not gaps else
            f"{len(gaps)} name{'s' if len(gaps) != 1 else ''} triggered in the gap read and {('none qualify' if not cand else str(len(cand)) + ' qualif' + ('ies' if len(cand) == 1 else 'y'))}.")
    headline = f"{tn} trade{'s' if tn != 1 else ''} on the sheet. {gtxt} " + ("Data is clean." if gate["status"] == "clean" else "Data is degraded, so read the warnings first.")
    counts = {k: sum(1 for t in trades if t.get("midday_status") == k) for k in ("Valid", "In book", "Weak", "Late", "Out", "No levels", "No price")}
    if midday_at:
        headline = f"Midday check of this morning's {tn} trades: " + ", ".join(f"{v} {k.lower()}" for k, v in counts.items() if v) + "."
    status = {"midday_at": midday_at, "tape": tape, "date": today.isoformat(), "edition": edition, "built_at": now.strftime("%Y-%m-%d %H:%M"), "built_iso": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "headline": headline, "data_status": gate["status"].capitalize(), "ideas_asof": P.get("asof"),
              "gap_status": gap_status, "fut_status": fut_status, "gap_triggers": len(gaps), "gap_candidates": len(cand), "trades_n": tn, "watch_n": len(watch), "act_n": sum(1 for f in flags if f["level"] == "act"),
              "stock_risk_usd": round(stock_risk), "stock_risk_pct": round(stock_risk / nav * 100, 2) if nav else None, "spread_risk_usd": round(spread_risk), "event_today": ", ".join(ev_names(m) for m in macro_ev) or "None", "next_event": f"{ev_names(next_ev)} on {next_ev[0]}" if next_ev else "None listed"}
    # UNUSUAL MOVES screen (Brad 2026-11-13): the private copy carries held markers; a screen, never a trade
    U = load(ROOT / "backtest/unusual_moves.json", {}) or {}
    un_rows = [{"t": r["t"], "label": r.get("label"), "cluster": r.get("cluster"), "lens": r.get("lens_label") or "Daily move", "what": r.get("what"), "side": r["side"], "tier": r["tier"], "move": r["move"], "unit": r.get("unit"),
                "pct": r["pct"], "volx": r.get("volx"), "own5": ((r.get("own") or {}).get("5") or {}).get("up"), "own5_base": ((r.get("own") or {}).get("5") or {}).get("bup"),
                "earnings": r.get("earnings") or "", "held": r.get("held") or ""} for r in U.get("rows", [])
               if r.get("held") or (r.get("lens") in ("day", "gap", "streak", None) and r.get("tier") != "10%") or (r.get("lens") == "r5" and r.get("tier") == "1%")
               or (r.get("lens") == "r4" and r.get("tier") == "1%" and not any(q["t"] == r["t"] and q.get("lens") == "r5" and q.get("tier") == "1%" for q in U.get("rows", [])))]
    un_rows = un_rows[:60]      # the desk shows the headline; the PDF has every flag (multi-day lenses only at the 1% tail here, 5-day over 4-day)
    un_cl = [{"cluster": k["cluster"], "lens": k.get("lens_label") or "Daily move", "up": k["up"], "down": k["down"], "scanned": k["scanned"], "share": k["share"], "top": k["top_up"] + k["top_down"],
              "read": k.get("read"), "names": ", ".join(k["names"][:6])} for k in (U.get("clusters") or [])[:12]]
    tn_ = U.get("tiers") or {}
    status["unusual_asof"] = U.get("asof")
    _pdf = load(OUT / "unusual_pdf.json", {}) or {}            # the daily PDF, uploaded to the dashboard by the pre-open job (morning-desk-preopen step 0)
    status["unusual_pdf"] = _pdf.get("url") if _pdf.get("asof") and _pdf.get("asof") == U.get("asof") else None
    _lab = U.get("lenses") or {}
    status["unusual_summary"] = (f"{len(U.get('rows', []))} readings in their own 10% tails on {U.get('asof')}. In the 2.5% and 1% tails: "
                                 + ", ".join(f"{_lab.get(k, k).lower()} {sum(x['up'] for t_, x in v.items() if t_ != '10%')} up / {sum(x['down'] for t_, x in v.items() if t_ != '10%')} down" for k, v in tn_.items())
                                 + f". {len(U.get('suspects') or [])} data suspects set aside.") if U else "The screen did not run this morning."
    if U and U.get("asof") and str(U["asof"]) < prev_bd: flags.append({"level": "watch", "text": f"The Unusual Moves screen is dated {U['asof']}, not the last session."})
    strat, s_sum = strategy_cards("strategy_dash", "Unusual Moves Strategy", "hold_sessions")
    weekly, w_sum = strategy_cards("strategy_dash_weekly", "Weekly Unusual Moves (ledger-only model, since Nov 15)", "hold_weeks")
    live, l_sum = strategy_cards("strategy_dash_live", "Unusual Moves Strategy, intraday (not a close)", "hold_sessions")
    if not str(l_sum.get("asof") or "").startswith(today.isoformat()): live, l_sum = [], {}
    _lt = (str(l_sum.get("asof") or "").split("prices at ") + [""])[1].split(" ET")[0]
    for x in live:
        if x.get("basis") == "the last close": x["basis"] = f"the {_lt} ET price (intraday)"
        b = book_note(x["sym"])
        if b:
            x["note"] = x["note"].split(" In the book:")[0] + f" In the book now: {b}."
            flags.append({"level": "watch", "text": f"{x['sym']} intraday {x['side']}: the book already holds {b}."})
    status["intraday_asof"] = l_sum.get("asof"); status["intraday_n"] = len(live)
    status["strategy_asof"] = s_sum.get("asof"); status["weekly_asof"] = w_sum.get("week"); status["strategy_n"] = len(strat); status["weekly_n"] = len(weekly)
    _sheet = {(t["sym"], t["side"]) for t in trades}
    for x in strat + weekly + live:
        if any(t[0] == x["sym"] and t[1] != x["side"] for t in _sheet): flags.append({"level": "watch", "text": f"{x['sym']}: {x['source']} says {x['side']}, the trade sheet says the other way."})
    data = {"status": [status], "flags": flags, "gaps": gaps, "trades": trades, "macro": macro, "watch": watch, "unusual": un_rows, "unusual_clusters": un_cl,
            "strategy": strat, "weekly": weekly, "intraday": live}
    OUT.mkdir(exist_ok=True)
    txt = json.dumps(data, separators=(",", ":"), default=str)
    (OUT / "desk.json").write_text(txt, encoding="utf-8")
    (OUT / f"{today.isoformat()}_{edition.lower().replace('-', '')}.json").write_text(txt, encoding="utf-8")
    deg = "DEGRADED DATA. " if gate["status"] != "clean" else ""
    ev_txt = f"{status['event_today']} today. " if macro_ev else ""
    gp = "" if not gap_fresh else f"{len(gaps)} gap{'s' if len(gaps) != 1 else ''}, {len(cand)} qualify. "
    push = f"Morning Desk {edition}: {deg}{tn} trades. {gp}{ev_txt}{URL}"
    open_file = load(OUT / f"{today.isoformat()}_open.json", {}) or {}
    changed = {g["tk"] for g in gaps} != {g["tk"] for g in open_file.get("gaps", [])}
    send = edition != "Final" or bool(cand) or changed          # the Final edition pushes only when something the trader saw at the open has changed
    if edition == "Final" and changed and gaps: push = f"Morning Desk Final: gap list changed to {', '.join(g['tk'] for g in gaps[:5])}. {len(cand)} qualify. {URL}"
    if midday_at: push = f"Morning Desk Midday: " + ", ".join(f"{v} {k.lower()}" for k, v in counts.items() if v) + f". {URL}"
    pdf = None
    try:
        import morning_desk_pdf
        pdf = str(morning_desk_pdf.build(data))
    except Exception as e:
        print(f"PDF not built: {e}", file=sys.stderr)
    print(json.dumps({"pdf": pdf, "edition": edition, "file": str(OUT / "desk.json"), "push": push, "send_push": send, "trades": tn, "gaps": len(gaps), "flags": len(flags), "macro": len(macro), "watch": len(watch)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
