"""candidates.py - the candidate funnel behind the Daily / Weekly Candidates briefs (Brad 2026-10-10).

    python candidates.py              daily: every idea in tonight's feeds -> candidates/<asof>.json + candidates/latest.json
    python candidates.py --weekly     weekly: the weekly-bar feeds only (Weekly Ideas, Weekly Spreads) -> candidates/weekly_<asof>.json

The production version of the 2026-10-10 "top trade ideas" analysis. Every candidate (one name + direction) must pass on its own:
  1 POOL       idea_feeds.read_all(): every feed's standard ideas for the latest feed date (stale feeds are listed, not used).
  2 EVIDENCE   each feed's claimed win, house-shrunk  p* = (w*n + 12.5)/(n + 25), versus the NAME's own base rate at that horizon,
               weighted by the feed's LIVE record (protocols.json status: Desk-eligible 1.0 ... Paused 0.2, Retired 0); feeds that re-rank
               other feeds (Testing 15, Best Trades, STORM Book) count as one family, Daily equities+commodities one, Weekly ideas+spreads one.
  3 RE-TEST    independent of every feed: today's stretch on the more extreme of the name's 21/50-day MA, every past day at least that
               stretched, the truth test (signal days spaced > h, up-rate vs base, binomial p) at 10 and 21 sessions, and the same sign
               BEFORE and SINCE 2023. Pass = n >= 10, edge >= 5 pts, p < 0.10, and both halves positive.
  4 TEF        exhaustion (long at a low stretch / short at a high one, ratios: L1) vs momentum (off-mandate) vs not at an extreme.
  5 EVENTS     earnings (each leg) and FOMC / CPI / payrolls inside the holding window (event_calendar.py).
  6 SIZE       house Kelly, adapted Brier and the Blend from the re-test (trade only when both see an edge); option risk cap applies later.
  7 EXITS      from the re-test's own episodes: 75th-pct adverse move (hard stop) and median / 75th-pct best move (ladder rungs).
  8 CLUSTERS   60-session return correlation >= 0.7 (or the same regime theme) -> one bet per cluster; the rest are listed as duplicates.
  9 GATE       integrity.json: feed contracts / nightly build / model files -> "clean" or "degraded" (a degraded brief says so first).
TIERS: TRADE = passes the re-test, on-mandate, no earnings in the window, Blend > 0, tradeable, not called both ways, leads its cluster.
       WATCH = everything that passed the re-test but missed one rule (the reason is written).  Everything else is counted, not listed.
Research only - nothing here places or books a trade.
"""
import json, math, re, sys, warnings
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import binomtest

warnings.filterwarnings("ignore")
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
import idea_feeds as F
import event_calendar as EC

OUT = ROOT / "candidates"
PRIOR_BY_STATUS = {"Desk-eligible": 1.0, "Earning, unproven": 0.7, "Too few trades": 0.5, "Shadow only": 0.5, "Research only": 0.5,
                   "Lens": 0.5, "Archive candidate": 0.3, "Move to shadow": 0.2, "Paused (desk)": 0.2, "Redundant?": 0.2, "Retired": 0.0}
PROTOCOL_ALIAS = {"Gap-Open Regime": "Gap Study"}                      # idea feed name -> protocols.REGISTRY name
FAMILY = {"dt": "Daily Testing", "dtc": "Daily Testing", "wk": "Weekly", "wks": "Weekly",
          "t15": "Re-rankers", "bt": "Re-rankers", "sbook": "Re-rankers"}  # re-rankers re-score other feeds' ideas: one family
WEEKLY_FEEDS = {"wk", "wks"}
HS = (10, 21)


def priors():
    try:
        rows = json.loads((ROOT / "web" / "data" / "protocols.json").read_text(encoding="utf-8"))["rows"]
        st = {r["name"]: r["status"] for r in rows}
    except Exception:
        st = {}
    return lambda proto: PRIOR_BY_STATUS.get(st.get(PROTOCOL_ALIAS.get(proto, proto), ""), 0.5), st


def gate():
    try:
        d = json.loads((ROOT / "web" / "data" / "integrity.json").read_text(encoding="utf-8"))
        bad = [f"{c['name']}: {c['detail'][:120]}" for c in d["checks"]
               if c["name"] in ("Feed contracts", "Nightly build", "Model files", "Testing Hub consistency", "Data quality") and c["status"] != "OK"]
        return ("degraded" if bad else "clean"), bad, d.get("generated")
    except Exception as e:
        return "degraded", [f"integrity.json unreadable ({e})"], None


def prices(syms):
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    legs = sorted({l for s in syms for l in s.split("/")}); px = {}
    for k in range(0, len(legs), 40):
        chunk = legs[k:k + 40]
        try:
            df = yf.download(chunk, period="max", auto_adjust=True, progress=False, group_by="ticker", threads=True)
        except Exception:
            continue
        for t in chunk:
            try:
                c = (df[t]["Close"] if len(chunk) > 1 else df["Close"]).squeeze().dropna()
                if len(c) > 300: px[t] = c[~c.index.duplicated()]
            except Exception:
                pass
    def series(sym):
        ls = sym.split("/")
        if any(l not in px for l in ls): return None
        return px[ls[0]] if len(ls) == 1 else (px[ls[0]] / px[ls[1]]).dropna()
    return series


def dwin(f, d): return (f > 0) if d == "long" else (f < 0)


def retest(c, d):
    """independent exhaustion re-test on the name's own history (see module doc, step 3)."""
    best = None
    for n_ma in (21, 50):
        st = (c / c.rolling(n_ma).mean() - 1) * 100
        now = float(st.iloc[-1]); pct = float((st.dropna() <= now).mean() * 100)
        if best is None or abs(pct - 50) > abs(best[2] - 50): best = (n_ma, st, pct, now)
    n_ma, st, pct, now = best
    thr = math.floor(abs(now)) if abs(now) >= 1 else 0.5
    sig = (st <= -thr) if now < 0 else (st >= thr)
    pre = pd.Series(sig.index < "2023-01-01", index=sig.index)
    out = {"ma": n_ma, "stretch": round(now, 2), "pctile": round(pct, 1), "side": "below" if now < 0 else "above", "thr": thr, "h": {}}
    for h in HS:
        f = (c.shift(-h) / c - 1) * 100
        path_lo = (c.rolling(h).min().shift(-h) / c - 1) * 100; path_hi = (c.rolling(h).max().shift(-h) / c - 1) * 100
        def tt(mask, period):
            idx = np.where(mask.values)[0]; ev = []; last = -10**9
            for i in idx:
                if i - last > h and not np.isnan(f.iloc[i]): ev.append(i); last = i
            if not ev: return None
            o = f.iloc[ev]; k = int(dwin(o, d).sum()); n = len(o); b = float(dwin(f[period].dropna(), d).mean())
            fav = o if d == "long" else -o
            adv = (path_lo.iloc[ev] if d == "long" else -path_hi.iloc[ev]).dropna()
            best_ = (path_hi.iloc[ev] if d == "long" else -path_lo.iloc[ev]).dropna()
            return {"n": n, "win": round(k / n * 100, 1), "base": round(b * 100, 1), "diff": round(k / n * 100 - b * 100, 1),
                    "p": round(binomtest(k, n, b).pvalue, 4), "med": round(float(fav.median()), 2),
                    "mae75": round(float(np.percentile(adv, 25)), 2) if len(adv) else None,
                    "mfe50": round(float(np.percentile(best_, 50)), 2) if len(best_) else None,
                    "mfe75": round(float(np.percentile(best_, 75)), 2) if len(best_) else None}
        allp = pd.Series(True, index=sig.index)
        full, a, b = tt(sig, allp), tt(sig & pre, pre), tt(sig & ~pre, ~pre)
        ok = bool(full and full["n"] >= 10 and full["diff"] >= 5 and full["p"] < 0.10 and a and b and a["n"] >= 5 and b["n"] >= 3 and a["diff"] > 0 and b["diff"] > 0)
        out["h"][h] = {"full": full, "pre2023": a, "since2023": b, "pass": ok}
    return out


def tef(sym, d, pct):
    lo, hi = pct <= 20, pct >= 80
    if "/" in sym:
        return "L1 ratio reversion" if (d == "long" and lo) or (d == "short" and hi) else ("ratio momentum (off-mandate)" if (d == "long" and hi) or (d == "short" and lo) else "ratio, not stretched")
    if (d == "long" and lo) or (d == "short" and hi): return "L2 exhaustion"
    if (d == "long" and hi) or (d == "short" and lo): return "momentum (off-mandate)"
    return "not at an extreme"


from tw_model import house_size as TWM_house_size
def sizes(full, base):
    if not full or full["med"] <= 0: return 0.0, 0.0, 0.0
    p = (full["win"] / 100 * full["n"] + 12.5) / (full["n"] + 25); b = min(full["med"], 8) / 3
    fk = p - (1 - p) / b; kq = min(fk / 4, .075) if fk > 0 else 0.0
    e = (full["win"] - base) / 100 * full["n"] / (full["n"] + 25)
    bq = min(1.32 * e * b, .075) if e > 0 else 0.0
    raw = bq if bq > 0 else 0.0                                       # BRIER ONLY (Brad 2026-11-02, 'switch to Brier'): the desk size = the house band on Brier alone; Kelly is shown for reference only
    return round(kq * 100, 2), round(bq * 100, 2), round(TWM_house_size(raw) * 100, 2)      # blend = the HOUSE BAND tier (tw_model, 2026-10-17)


import vehicle as _veh
NAV, LIN_CAP, OPT_RISK = _veh.nav(1_250_000), 0.07, 0.0075          # LIVE NLV while the demo is frozen
PROXY = {"GC=F": "GLD or MGC (micro gold)", "SI=F": "SLV or SIL (micro silver)", "CL=F": "USO or MCL (micro crude)", "HG=F": "CPER or MHG (micro copper)",
         "NG=F": "UNG or MNG (micro gas)", "ZN=F": "IEF or ZN", "ZB=F": "TLT or ZB", "ES=F": "SPY or MES", "NQ=F": "QQQ or MNQ"}


def card(sym, d, c, rt, H, blend, window_end):
    """the trade card: expression, size, an option alternative per the house rules, exits from the study's own episodes.
    Option strikes are INDICATIVE (spot +/- width) - the structure is priced on the live chain at entry, never from here."""
    full = rt["h"][H]["full"] or {}
    px = float(c.iloc[-1]); vol = float(c.pct_change().dropna().iloc[-252:].std() * math.sqrt(252) * 100)
    hv = vol >= 30                                                     # STORM launch prefs: call/put spreads on higher-vol, credit spreads on low-vol
    width = int(min(16, max(8, round(vol * math.sqrt(H / 252) * 1.5))))
    if "/" in sym:
        a, b_ = sym.split("/")
        expr = f"{'long' if d == 'long' else 'short'} {a} / {'short' if d == 'long' else 'long'} {b_}, equal dollars per leg"
        opt = "ratio trade: express with the legs (no single option)"
    else:
        expr = f"{d} {sym}" + (f" (or {PROXY[sym]})" if sym in PROXY else "")
        k = lambda x: round(x, 2 if px < 50 else 0 if px > 500 else 1)
        if d == "long":
            opt = (f"{'call spread' if hv else 'bull put spread'} ~{width}% wide: "
                   + (f"buy ~{k(px)} call / sell ~{k(px * (1 + width / 100))} call" if hv else f"sell ~{k(px * (1 - width / 200))} put / buy ~{k(px * (1 - width / 200 - width / 100))} put"))
        else:
            opt = (f"{'put spread' if hv else 'bear call spread'} ~{width}% wide: "
                   + (f"buy ~{k(px)} put / sell ~{k(px * (1 - width / 100))} put" if hv else f"sell ~{k(px * (1 + width / 200))} call / buy ~{k(px * (1 + width / 200 + width / 100))} call"))
        if "=F" in sym: opt = "futures option spread on the live chain (same rule: debit spread if high vol, credit spread if low vol)"
    m50, m75, mae = full.get("mfe50"), full.get("mfe75"), full.get("mae75")
    rungs = [round(x, 2) for x in ((m50 or 0) / 2, m50 or 0, ((m50 or 0) + (m75 or 0)) / 2, m75 or 0)] if m50 and m75 else None
    lin = min(blend / 100, LIN_CAP) * NAV if blend > 0 else 0
    return {"px": round(px, 4), "vol_1y": round(vol, 1), "high_vol": hv, "expression": expr, "linear_usd": round(lin), "linear_pct": round(min(blend, LIN_CAP * 100), 2),
            "option": opt, "option_max_risk_usd": round(OPT_RISK * NAV) if blend > 0 else 0,
            "ladder_pct": rungs, "ladder_note": "20/30/30/20 of the position at these % moves in the idea's favour (median and 75th-pct best move of past episodes)",
            "hard_stop_pct": mae, "hard_stop_note": "75% of past episodes never went further against the idea",
            "time_exit": window_end, "horizon_sessions": H}


def main(weekly=False):
    prior_of, statuses = priors()
    status, gate_why, gate_at = gate()
    feeds = F.read_all()
    # the session = the newest date among feeds that CARRY ideas (2026-10-13: an empty intraday Gap-Open feed stamped with today's
    # date made every real feed 'stale' and emptied the pool); the funnel's own dc_* output never sets it
    latest = max((a for f, a, ideas in feeds if a and ideas and not f['key'].startswith('dc_')), default=None)
    pool, stale = defaultdict(list), []
    for f, a, ideas in feeds:
        if weekly and f["key"] not in WEEKLY_FEEDS: continue
        if not ideas: continue
        if a != latest: stale.append(f"{f['key']} ({a})"); continue
        for i in ideas: pool[(F.price_sym(i["sym"]), i["dir"])].append(i)
    series = prices({s for s, _ in pool})
    ev_cal = EC.load()
    names = {s for s, _ in pool}; both_ways = {s for s in names if (s, "long") in pool and (s, "short") in pool}
    rows = []
    for (sym, d), ideas in pool.items():
        c = series(sym)
        base_row = {"sym": sym, "dir": d, "feeds": sorted({i["feed"] for i in ideas}), "protocols": sorted({i["protocol"] for i in ideas}),
                    "families": sorted({FAMILY.get(i["feed"], i["protocol"]) for i in ideas}), "signals": [i.get("signal", "")[:90] for i in ideas][:4]}
        if c is None or len(c) < 600:
            rows.append(dict(base_row, tier="cut", why="no usable price history (synthetic basket or too short)")); continue
        base = {h: float(dwin(((c.shift(-h) / c - 1) * 100).dropna(), d).mean() * 100) for h in (5, 10, 21)}
        fam = {}
        for i in ideas:
            if i.get("win") is None or i.get("n") is None: continue
            h = min((5, 10, 21), key=lambda x: abs(x - int(i.get("horizon") or 21)))
            p = (i["win"] / 100 * i["n"] + 12.5) / (i["n"] + 25) * 100
            w = prior_of(i["protocol"]); k = FAMILY.get(i["feed"], i["protocol"])
            if k not in fam or w > fam[k][0]: fam[k] = (w, p - base[h], i["protocol"])
        wsum = sum(w for w, _, _ in fam.values())
        ev_edge = round(sum(w * e for w, e, _ in fam.values()) / wsum, 1) if wsum > 0 else None
        proven = [p for w, _, p in fam.values() if w >= 1.0]
        rt = retest(c, d)
        passing = [h for h in HS if rt["h"][h]["pass"]]
        H = passing[0] if passing else 10
        full = rt["h"][H]["full"]
        k_, b_, bl = sizes(full, base[H])
        t = tef(sym, d, rt["pctile"])
        d0 = str(c.index[-1].date()); d1 = str(np.busday_offset(np.datetime64(d0), H, roll="forward"))
        events = EC.events_between(sym, d0, d1, ev_cal)
        earn = [e for e in events if e[1] == "earnings"]
        tradeable = "^" not in sym
        r = dict(base_row, last=d0, horizon=H, window_end=d1, n_families=len(fam), ev_edge=ev_edge, proven_feeds=proven,
                 base=round(base[H], 1), retest=rt, passes=passing, tef=t, kelly=k_, brier=b_, blend=bl,
                 events=[{"date": e[0], "kind": e[1], "what": e[2]} for e in events], tradeable=tradeable, both_ways=sym in both_ways,
                 theme=next((i.get("extra", {}).get("theme") for i in ideas if (i.get("extra") or {}).get("theme")), None),
                 card=card(sym, d, c, rt, H, bl, d1) if passing else None)
        why = []
        if not passing: why.append("fails the independent re-test")
        if t.endswith("(off-mandate)") or "momentum" in t: why.append(f"TEF: {t}")
        elif t in ("not at an extreme", "ratio, not stretched"): why.append(f"TEF: {t}")
        if earn: why.append("earnings inside the window: " + ", ".join(e[2] + " " + e[0] for e in earn))
        if passing and bl <= 0: why.append("Blend 0 (Kelly or Brier sees no edge)")
        if not tradeable: why.append("index ratio - not directly tradeable")
        if sym in both_ways: why.append("called both ways by the feeds")
        if ev_edge is not None and ev_edge < 0 and not proven: why.append(f"feeds' shrunk edge {ev_edge:+.1f} pts vs the name's base")
        r["why"] = why
        r["tier"] = "trade" if (passing and not why) else ("watch" if passing else "cut")
        r["score"] = round((3 + max(rt["h"][h]["full"]["diff"] for h in passing) / 10 if passing else 0)
                           + (max(-2, min(2, ev_edge / 5)) if ev_edge is not None else 0) + 0.75 * (len(fam) - 1) + (1 if proven else 0)
                           + (1.5 if t.startswith(("L1", "L2")) else (-1.5 if "momentum" in t else 0)), 2)
        rows.append(r)
    # one bet per cluster: 60-session return correlation >= 0.7, or the same regime theme (trade + watch tiers only)
    live = sorted([r for r in rows if r["tier"] in ("trade", "watch")], key=lambda r: -r["score"])
    rets = {}
    for r in live:
        c = series(r["sym"]); rr = c.pct_change().dropna().iloc[-60:]
        rets[r["sym"] + "|" + r["dir"]] = rr * (1 if r["dir"] == "long" else -1)
    leaders = []
    for r in live:
        key = r["sym"] + "|" + r["dir"]; dup = None
        for L in leaders:
            lk = L["sym"] + "|" + L["dir"]
            a, b = rets[key].align(rets[lk], join="inner")
            corr = float(a.corr(b)) if len(a) > 20 else 0.0
            if corr >= 0.7 or (r.get("theme") and r.get("theme") == L.get("theme")):
                dup = (L["sym"], round(corr, 2)); break
        if dup:
            r["cluster_of"] = {"leader": dup[0], "corr": dup[1]}
            if r["tier"] == "trade": r["tier"] = "watch"; r["why"].append(f"same bet as {dup[0]} (60-session corr {dup[1]})")
        else:
            leaders.append(r)
    rows.sort(key=lambda r: ({"trade": 0, "watch": 1, "cut": 2}[r["tier"]], -(r.get("score") or -99)))
    out = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "mode": "weekly" if weekly else "daily", "asof": latest,
           "data_gate": {"status": status, "issues": gate_why, "integrity_at": gate_at}, "stale_feeds": stale,
           "counts": {"pool": len(pool), "trade": sum(r["tier"] == "trade" for r in rows), "watch": sum(r["tier"] == "watch" for r in rows),
                      "cut": sum(r["tier"] == "cut" for r in rows), "retest_tests": 2 * sum(1 for r in rows if "retest" in r),
                      "retest_passes": sum(1 for r in rows if r.get("passes"))},
           "candidates": [r for r in rows if r["tier"] != "cut"], "cut_reasons": {}}
    for r in rows:
        if r["tier"] == "cut": out["cut_reasons"][r.get("why") if isinstance(r.get("why"), str) else (r["why"][0] if r.get("why") else "cut")] = \
            out["cut_reasons"].get(r.get("why") if isinstance(r.get("why"), str) else (r["why"][0] if r.get("why") else "cut"), 0) + 1
    OUT.mkdir(exist_ok=True)
    stem = ("weekly_" if weekly else "") + str(latest)
    txt = json.dumps(out, indent=1, default=lambda o: None if isinstance(o, float) and o != o else str(o))
    (OUT / f"{stem}.json").write_text(txt, encoding="utf-8")
    (OUT / ("latest_weekly.json" if weekly else "latest.json")).write_text(txt, encoding="utf-8")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    o = main(weekly="--weekly" in sys.argv)
    C = o["counts"]
    print(f"candidates {o['mode']} {o['asof']} | data {o['data_gate']['status']} | pool {C['pool']} -> trade {C['trade']}, watch {C['watch']}, cut {C['cut']}"
          f" | re-test passes {C['retest_passes']} of {C['retest_tests']} tests" + (f" | stale feeds: {', '.join(o['stale_feeds'])}" if o["stale_feeds"] else ""))
    for r in o["candidates"][:14]:
        f = r["retest"]["h"][r["horizon"]]["full"] or {}
        print(f"  {r['tier'].upper():<5} {r['sym']:<10} {r['dir']:<5} fam{r['n_families']} ev{r['ev_edge']} {r['tef']:<26} re-test {r['horizon']}d "
              f"{f.get('win')}% vs {f.get('base')}% n{f.get('n')} p={f.get('p')} | Brier size {r['blend']}% | " + ("; ".join(r["why"]) or "clean"))
