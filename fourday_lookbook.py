"""fourday_lookbook.py -> reports/FourDay_Lookbook_<date>.pdf + backtest/fourday_lookbook.json - every instrument whose ROLLING 4-DAY RETURN
touches its own top 3% or bottom 3% (Brad 2026-10-18: "a chart lookbook similar to ... the relative strength ... only this time we look at a 4 day
rolling return that touches at least 97" / "97% on the downside and 3% on the upside for all products").

Universe = Weekly Extremes' (the MA Stretch Lab loader: stocks, equity ETFs, bond ETFs, futures, every pairs.csv ratio) + the main indexes.
Signal = close / close 4 sessions earlier - 1, ranked against the instrument's OWN history to that day (causal, expanding, >= 504 sessions).
Stretched = >= 97th percentile; washed out = <= 3rd. An episode starts the first session in the zone after >= 10 sessions out of it.
PRE-REGISTERED thesis (TEF = exhaustion): stretched fades, washed out bounces. Outcome = the instrument's forward return at +1/3/5/10/21 minus its
own median return over that horizon (drift-adjusted, so 50% is the no-edge line for every instrument and every class).
1. GROUP TEST first (the unit): class x side x horizon x window (since 2021 / full history); one observation per calendar week per class (the mean
   drift-adjusted move of that week's episodes); house bar = edge >= +5 pts and p < 0.10; Benjamini-Hochberg across all cells; a FAMILY
   (class x side x window) counts only if its edge averages >= +3 pts over the 5 horizons and at least one horizon passes the bar.
2. TODAY: every instrument in the zone now or within the last 3 sessions; its own record in the thesis direction (truth test: up/down rate vs its
   own base, episodes spaced > h). TRADE = its class family passes and the best cell survives BH and its own record does not lean against;
   SHADOW = family passes, not BH (paper); WATCH = no group support. A desk size only when the own record also passes the house test.
Data suspects (a > 50% one-day move in the last 63 sessions outside vol indexes; a futures 4-day move driven by one > 5-sd day = roll) are set aside.
   python fourday_lookbook.py
"""
import sys as _sys
if "--run-anyway" not in _sys.argv:
    print("fourday_lookbook.py: RETIRED 2026-11-13 (Brad) - covered by unusual_moves.py (the 4-day return lens). Pass --run-anyway to build it once."); _sys.exit(0)
_sys.argv.remove("--run-anyway")
import json, math, sys, bisect
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import matplotlib.pyplot as plt
from scipy.stats import binomtest
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Spacer
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import ma_stretch_lab as MSL, tw_model as TWM
from pdf_kit import INK, MUTE, TEAL, GOLD, RED, SLATE, GREEN, PLUM, PCT, Pp, bullets, table, fig_img, side_by_side, footer, cover, pc

L4, HI, LO, MINN, GAP, FRESH = 4, 97, 3, 504, 10, 3; HZ = (1, 3, 5, 10, 21); NAV = 1_250_000
WINS = (("since 2021", pd.Timestamp("2021-01-01")), ("full history", None))
INDEXES = {"^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones", "^RUT": "Russell 2000", "^VIX": "VIX", "^MOVE": "MOVE (bond vol)",
           "^TNX": "US 10y yield", "^N225": "Nikkei 225", "^STOXX50E": "Euro Stoxx 50", "^FTSE": "FTSE 100", "^HSI": "Hang Seng", "DX-Y.NYB": "US dollar index"}
CLASS = {"stocks": "Single stocks", "equity_etfs": "Equity ETFs", "bond_etfs": "Bond ETFs", "futures": "Futures", "ratios": "Ratio spreads", "index": "Indexes"}
VOLX = ("^VIX", "^GVZ", "^OVX", "^MOVE", "^VXN", "^VVIX", "VXX", "UVXY", "VIXY", "VXZ")
thesis_ok = lambda side, x: (x < 0) if side == "high" else (x > 0)
PLACEBO = "--placebo" in sys.argv                       # same test on RANDOM dates (same episode count per instrument/side) - should read ~50%
_now = pd.Timestamp.now(); _wk = _now.weekday() < 5     # last COMPLETED US session: weekends -> Friday; weekdays before 16:00 -> the prior session
LAST = pd.Timestamp(np.busday_offset(np.datetime64(_now.date()), 0 if (not _wk or _now.hour >= 16) else -1, roll="backward"))

# ── universe ──
S = MSL.load_universe()
ix = yf.download(list(INDEXES), start="2000-01-01", auto_adjust=True, progress=False)["Close"]; ix.index = pd.to_datetime(ix.index).tz_localize(None)
for t, nm in INDEXES.items():
    if t in ix and ix[t].notna().sum() > 800: S[t] = {"c": ix[t].dropna(), "g": "index", "label": nm}
try:
    import flash; HELD = {}
    for h in flash.held_book(): HELD.setdefault(h["sym"], h["dir"])
except Exception as e:
    print(f"  held book unavailable: {e}"); HELD = {}
EV = (json.loads((BASE / "ledger" / "events.json").read_text(encoding="utf-8")).get("earnings") or {}) if (BASE / "ledger" / "events.json").exists() else {}

def causal_pct(v):
    hist, out = [], np.full(len(v), np.nan)
    for i, x in enumerate(v):
        if np.isnan(x): continue
        k = bisect.bisect_right(hist, x); hist.insert(k, x)
        if len(hist) >= MINN: out[i] = k / len(hist) * 100
    return out
M = {}
for t, x in S.items():
    c = x["c"].dropna(); c = c[~c.index.duplicated()].sort_index(); c = c[c.index <= LAST]   # last COMPLETED US session only (no partial Globex / Asia bar)
    if len(c) < MINN + 60 or (c <= 0).any(): continue
    r4 = (c / c.shift(L4) - 1).values; pct = causal_pct(r4)
    if np.isnan(pct).all(): continue
    M[t] = {"c": c.values, "d": c.index, "r4": r4, "pct": pct, "g": x["g"], "label": x.get("label", t)}
ASOF = max(m["d"][-1] for m in M.values())
print(f"fourday_lookbook: {len(M)} instruments with >= {MINN} sessions of 4-day history, as of {ASOF.date()}")

_RNG = np.random.default_rng(7)
def episodes(m, side, start=None):
    on = (m["pct"] >= HI) if side == "high" else (m["pct"] <= LO); out, last_on = [], -10 ** 9
    for i in range(len(on)):
        if on[i]:
            if i - last_on > GAP and (start is None or m["d"][i] >= start): out.append(i)
            last_on = i
    if PLACEBO and out:                                  # same count, random sessions where the percentile exists (and inside the window)
        ok = np.where(~np.isnan(m["pct"]) & ((m["d"] >= start) if start is not None else True))[0]
        out = sorted(_RNG.choice(ok, size=min(len(out), len(ok)), replace=False).tolist())
    return out
def fwd(m, i, h): return m["c"][i + h] / m["c"][i] - 1 if i + h < len(m["c"]) else np.nan
def med_h(m, h, start=None):
    c = m["c"]; k0 = 0 if start is None else int(np.searchsorted(m["d"].values, np.datetime64(start)))
    r = c[k0 + h:] / c[k0:-h] - 1 if len(c) - k0 > h else np.array([0.0])
    return float(np.median(r))

# ── 1. group test ──
cells = []
for g in CLASS:
    mem = {t: m for t, m in M.items() if m["g"] == g}
    for wn, start in WINS:
        meds = {(t, h): med_h(m, h, start) for t, m in mem.items() for h in HZ}
        eps = {(t, side): episodes(m, side, start) for t, m in mem.items() for side in ("high", "low")}
        for side in ("high", "low"):
            for h in HZ:
                wk = {}
                for t, m in mem.items():
                    for i in eps[(t, side)]:
                        x = fwd(m, i, h)
                        if np.isnan(x): continue
                        wk.setdefault(str(m["d"][i].to_period("W")), []).append(x - meds[(t, h)])
                if len(wk) < 10: continue
                wv = [np.mean(v) for v in wk.values()]; k = sum(thesis_ok(side, x) for x in wv); n = len(wv)
                p = binomtest(k, n, .5, alternative="greater").pvalue
                cells.append({"g": g, "wn": wn, "side": side, "h": h, "weeks": n, "episodes": sum(len(v) for v in wk.values()), "hit": round(k / n * 100, 1),
                              "edge": round(k / n * 100 - 50, 1), "p": p, "med": round(float(np.median([(-x if side == "high" else x) for x in wv])) * 100, 2)})
ps = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); NC = len(cells); qmin = 1.0
for r_, i in enumerate(ps, 1): cells[i]["q_raw"] = cells[i]["p"] * NC / r_
for i in reversed(ps): qmin = min(qmin, cells[i]["q_raw"]); cells[i]["q"] = round(min(1.0, qmin), 3)
for c in cells: c["bar"] = c["edge"] >= TWM.EDGE_MIN and c["p"] < TWM.P_MAX; c["bh"] = c["bar"] and c["q"] <= 0.20
FAM = {}
for c in cells: FAM.setdefault((c["g"], c["wn"], c["side"]), []).append(c)
for k, cc in FAM.items():
    mean = sum(x["edge"] for x in cc) / len(cc); ok = mean >= 3 and any(x["bar"] for x in cc)
    for x in cc: x["fam_mean"] = round(mean, 1); x["fam_ok"] = ok
nbar, nbh = sum(c["bar"] for c in cells), sum(c["bh"] for c in cells)
if PLACEBO:
    print(f"PLACEBO (random dates): {NC} cells, {nbar} pass the bar, {nbh} survive BH; mean hit {np.mean([c['hit'] for c in cells]):.1f}% "
          f"(stretched {np.mean([c['hit'] for c in cells if c['side']=='high']):.1f} / washed {np.mean([c['hit'] for c in cells if c['side']=='low']):.1f})"); sys.exit(0)
print(f"group test: {NC} cells, {nbar} pass the house bar, {nbh} survive BH (chance alone ~{round(NC * .10)} at p<0.10); families ok: "
      + ", ".join(f"{CLASS[k[0]]}/{k[1]}/{k[2]}" for k, cc in FAM.items() if cc[0]["fam_ok"]))

# ── 2. today ──
cards, suspects = [], []
for t, m in M.items():
    n = len(m["c"]); last = m["pct"][-FRESH:]
    if m["d"][-1] < ASOF - pd.Timedelta(days=4): continue
    side = "high" if np.nanmax(last) >= HI else ("low" if np.nanmin(last) <= LO else None)
    if side is None: continue
    j = n - FRESH + int(np.nanargmax(last) if side == "high" else np.nanargmin(last))
    rets = np.diff(m["c"]) / m["c"][:-1]
    jump = (not any(v in t for v in VOLX)) and (np.abs(rets[-63:]) > .5).any()
    sd = np.nanstd(rets[-61:-L4 - 1]) if n > 70 else np.nan
    roll = m["g"] == "futures" and sd > 0 and np.nanmax(np.abs(rets[j - L4:j])) > 5 * sd
    rec = {"t": t, "label": m["label"], "class": m["g"], "side": side, "r4": round(float(m["r4"][j]) * 100, 2), "pct": round(float(m["pct"][j]), 1),
           "pct_now": round(float(m["pct"][-1]), 1), "touched": str(m["d"][j].date()), "px": round(float(m["c"][-1]), 4)}
    if jump or roll:
        suspects.append(dict(rec, why="a >50% one-day move in the last 63 sessions" if jump else "futures 4-day move driven by one >5-sd day (roll?)")); continue
    own = {}
    for wn, start in WINS:
        ev = episodes(m, side, start)
        for h in HZ:
            xs, lst = [], -10 ** 9
            for i in ev:
                if i - lst <= h or i + h >= n: continue
                xs.append(fwd(m, i, h)); lst = i
            k0 = 0 if start is None else int(np.searchsorted(m["d"].values, np.datetime64(start)))
            base = m["c"][k0 + h:] / m["c"][k0:-h] - 1
            if len(xs) < 5 or not len(base): continue
            k = sum(thesis_ok(side, x) for x in xs); b = float(np.mean([thesis_ok(side, x) for x in base]))
            own[(wn, h)] = {"n": len(xs), "hit": round(k / len(xs) * 100, 1), "base": round(b * 100, 1), "edge": round(k / len(xs) * 100 - b * 100, 1),
                            "p": binomtest(k, len(xs), b, alternative="greater").pvalue, "med": round(float(np.median([(-x if side == "high" else x) for x in xs])) * 100, 2)}
    fams = [cc for k, cc in FAM.items() if k[0] == m["g"] and k[2] == side and cc[0]["fam_ok"]]
    fam = max(fams, key=lambda cc: cc[0]["fam_mean"]) if fams else None
    best = max([x for x in fam if x["bar"]], key=lambda x: (x["bh"], x["edge"])) if fam else None
    verdict = "WATCH"; why = (f"no group support: {CLASS[m['g']].lower()} {'stretched' if side == 'high' else 'washed out'} on 4 days have not "
                              f"{'faded' if side == 'high' else 'bounced'} consistently across horizons")
    o = own.get((best["wn"], best["h"])) if best else None
    om = [own[(best["wn"], h)]["edge"] for h in HZ if best and (best["wn"], h) in own]
    own_mean = sum(om) / len(om) if om else None
    if best:
        if own_mean is not None and own_mean < 0:
            why = f"the {CLASS[m['g']].lower()} group {'fade' if side == 'high' else 'bounce'} holds ({best['wn']}: {best['fam_mean']:+.1f} pts avg) but {t}'s own record leans against ({own_mean:+.1f} pts avg)"
        else:
            verdict = "TRADE" if best["bh"] else "SHADOW"
            why = (f"{CLASS[m['g']].lower()} family, {best['wn']}: {best['fam_mean']:+.1f} pts avg across horizons; best +{best['h']}d {best['hit']:.0f}% of event-weeks vs 50% "
                   f"(p {best['p']:.3f}, BH q {best['q']:.2f}{' - survives' if best['bh'] else ' - does not survive multiple testing'}); own record "
                   + (f"{own_mean:+.1f} pts avg" if own_mean is not None else "too short to judge"))
    card = None
    if best and verdict in ("TRADE", "SHADOW"):
        h = best["h"]; ev = episodes(m, side, None if best["wn"] == "full history" else WINS[0][1])
        paths = [[(m["c"][i + k] / m["c"][i] - 1) * 100 * (-1 if side == "high" else 1) for k in range(h + 1)] for i in ev if i + h < n]
        adv = [min(pp[1:]) for pp in paths]; fin = [pp[-1] for pp in paths]
        passes = bool(o and o["edge"] >= TWM.EDGE_MIN and o["p"] < TWM.P_MAX)
        sz = TWM.blend_size(o["hit"], o["base"], o["n"], max(o["med"], 0)) if passes else None
        card = {"h": h, "stop": round(float(np.percentile(adv, 10)), 2) if adv else None, "target": round(float(np.percentile(fin, 75)), 2) if fin else None,
                "own_pass": passes, "size": sz, "usd": round(sz["blend"] * NAV) if sz else 0, "dir": "short" if side == "high" else "long"}
    held = HELD.get(t, "") or (" / ".join(f"{l} {HELD[l]}" for l in t.split("/") if l in HELD) if "/" in t else "")
    e = EV.get(t)
    earn = e if e and str(ASOF.date()) <= e <= str((ASOF + pd.Timedelta(days=35)).date()) else None
    cards.append(dict(rec, verdict=verdict, why=why, best=best, card=card, own={f"{k[0]}|{k[1]}": v for k, v in own.items()}, held=held, earn=earn,
                      strength=abs(rec["pct"] - 50)))
# DESK-READY (house rules): group-backed (TRADE) + the name's OWN record passes the truth test at the group's best horizon + Blend > 0 + no earnings
# inside the hold + not a short against a held long / long against a held short. Then ONE BET PER CLUSTER (Brad 2026-10-13): same direction and
# 60-session return correlation >= 0.7 -> the strongest (own edge x median) leads, the rest read 'same bet as X'.
for c in cards:
    k = c["card"]; c["desk"] = False; c["desk_why"] = ""
    if c["verdict"] != "TRADE" or not k: continue
    hd = k["h"]; eh = c["earn"] and c["earn"] <= str((ASOF + pd.offsets.BDay(hd)).date())
    if "^" in c["t"] or "DX-Y" in c["t"]: c["desk_why"] = "an index (or index ratio) - not tradeable as is (spot VIX / MOVE have no tradeable twin)"
    elif not k["own_pass"]: c["desk_why"] = f"own record fails the house test at +{hd}d - paper only"
    elif not (k["size"] and k["size"]["blend"] > 0): c["desk_why"] = "Blend 0 (median move too small to pay for the losers)"
    elif eh: c["desk_why"] = f"earnings {c['earn']} inside the {hd}-session hold"
    elif c["held"] and ((k["dir"] == "short") == ("long" in c["held"])): c["desk_why"] = f"against the book ({c['held']})"
    else: c["desk"] = True
def r60(t):
    cc = M[t]["c"][-61:]; return pd.Series(np.diff(cc) / cc[:-1], index=M[t]["d"][-60:])
dk = sorted([c for c in cards if c["desk"]], key=lambda c: -(c["card"]["size"]["blend_raw"]))
lead = []
for c in dk:
    same = next((L for L in lead if L["card"]["dir"] == c["card"]["dir"] and r60(L["t"]).corr(r60(c["t"])) >= 0.7), None)
    if same: c["desk"] = False; c["desk_why"] = f"same bet as {same['t']} (60-session corr >= 0.7)"; c["same_as"] = same["t"]
    else: lead.append(c)
print(f"desk-ready: {len(lead)} cluster leaders (of {sum(1 for c in cards if c['verdict']=='TRADE')} group-backed); reasons for the rest: "
      + str(pd.Series([c['desk_why'].split(' (')[0].split(' at ')[0] for c in cards if c['verdict']=='TRADE' and not c['desk']]).value_counts().to_dict()))
order = {"TRADE": 0, "SHADOW": 1, "WATCH": 2}
cards.sort(key=lambda c: (not c.get("desk"), order[c["verdict"]], list(CLASS).index(c["class"]), -abs(c["r4"])))
nT, nS, nW = (sum(c["verdict"] == v for c in cards) for v in ("TRADE", "SHADOW", "WATCH")); nD = sum(1 for c in cards if c.get("desk"))
print(f"today: {len(cards)} at a 4-day extreme ({sum(c['side']=='high' for c in cards)} stretched, {sum(c['side']=='low' for c in cards)} washed out) -> "
      f"{nT} trade / {nS} shadow / {nW} watch; {len(suspects)} data suspects")
json.dump({"asof": str(ASOF.date()), "cells": cells, "cards": cards, "suspects": suspects, "n_universe": len(M)},
          open(BASE / "backtest" / "fourday_lookbook.json", "w", encoding="utf-8"), indent=1, default=str)

# ───────────────────────── PDF ─────────────────────────
COL = {"stocks": TEAL, "equity_etfs": GOLD, "bond_etfs": PLUM, "futures": RED, "ratios": SLATE, "index": INK}
def ch_group():
    f, axs = plt.subplots(1, 2, figsize=(7.2, 2.5), sharey=True)
    for ax, side, ttl in ((axs[0], "high", "Stretched (≥ 97th) → fade?"), (axs[1], "low", "Washed out (≤ 3rd) → bounce?")):
        for g in CLASS:
            for wn, ls in (("since 2021", "-"), ("full history", ":")):
                cc = sorted([c for c in cells if c["g"] == g and c["side"] == side and c["wn"] == wn], key=lambda c: c["h"])
                if cc: ax.plot([c["h"] for c in cc], [c["edge"] for c in cc], color=COL[g], ls=ls, marker="o", ms=2.5, lw=1.2, label=f"{CLASS[g]} · {wn}")
        ax.axhline(0, color=INK, lw=.6); ax.axhline(5, color=RED, lw=.7, ls="--"); ax.set_xscale("log"); ax.set_xticks(HZ); ax.set_xticklabels(HZ)
        ax.set_xlabel("sessions after", fontsize=7); ax.set_title(ttl)
    axs[0].set_ylabel("edge vs 50% (pts, weekly, drift-adjusted)", fontsize=6.5); h_, l_ = axs[1].get_legend_handles_labels()
    f.legend(h_, l_, fontsize=5.6, ncol=4, loc="lower center", bbox_to_anchor=(.5, -.2)); return fig_img(f)
def ch_card(c):
    m = M[c["t"]]; n = len(m["c"]); k0 = max(0, n - 252); d = m["d"][k0:]; y = m["c"][k0:]
    f, ax = plt.subplots(figsize=(3.4, 1.8)); ax.plot(d, y, color=TEAL, lw=.9)
    hi = [i for i in range(k0, n) if m["pct"][i] >= HI]; lo = [i for i in range(k0, n) if m["pct"][i] <= LO]
    ax.scatter(m["d"][hi], m["c"][hi], color=RED, s=6, zorder=4); ax.scatter(m["d"][lo], m["c"][lo], color=GREEN, s=6, zorder=4)
    ax.set_title(f"{c['t']} · last year · red ≥97th / green ≤3rd 4-day move", fontsize=7.5); ax.tick_params(labelsize=6); a = fig_img(f, 3.35)
    side = c["side"]; b = c["best"]; h = b["h"] if b else 10; wn = b["wn"] if b else "full history"
    ev = episodes(m, side, None if wn == "full history" else WINS[0][1]); ev = [i for i in ev if i + h < n]
    f, ax = plt.subplots(figsize=(3.4, 1.8)); xs = list(range(h + 1))
    for i in ev:
        yy = [(m["c"][i + k] / m["c"][i] - 1) * 100 for k in xs]; ax.plot(xs, yy, color=(GREEN if thesis_ok(side, yy[-1]) else RED), lw=.6, alpha=.45)
    if ev: ax.plot(xs, [np.median([(m["c"][i + k] / m["c"][i] - 1) * 100 for i in ev]) for k in xs], color=INK, lw=1.8)
    ax.axhline(0, color=MUTE, lw=.5); ax.yaxis.set_major_formatter(PCT); ax.set_title(f"after each past {'stretch' if side == 'high' else 'washout'} · {wn} · n{len(ev)}", fontsize=7.5)
    ax.tick_params(labelsize=6); return side_by_side(a, fig_img(f, 3.35))
OUT = BASE / "reports" / f"FourDay_Lookbook_{date.today()}.pdf"
doc = BaseDocTemplate(str(OUT), pagesize=letter, leftMargin=.75 * inch, rightMargin=.75 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch, title="Four-Day Extremes Lookbook", author="AlphaQuery Intelligence")
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Four-Day Extremes Lookbook", f"As of the {ASOF:%B %d, %Y} close", "Every product whose 4-day return touched its own top or bottom 3%",
    [f"{len(M)} instruments: single stocks, ETFs, bond ETFs, futures, ratio spreads, indexes", f"{len(cards)} at an extreme now or within {FRESH} sessions · {nD} desk-ready · {nT} group-backed · {nW} watch",
     "Group-tested first, drift-adjusted, multiple testing counted"],
    ["CONFIDENTIAL - internal research. Hypothetical tests on historical prices; not an offer or a recommendation to any outside party.",
     "Every idea is subject to the house truth test, sizing band and exit rules before it reaches the desk."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=footer(f"Four-Day Extremes Lookbook · {ASOF.date()} close · internal research"))])
gl = sorted([c for c in cells if c["bar"]], key=lambda c: c["p"])
fam_ok = [(k, cc[0]["fam_mean"]) for k, cc in FAM.items() if cc[0]["fam_ok"]]
famtxt = ("; ".join(f"{CLASS[k[0]]} {'stretched' if k[2] == 'high' else 'washed out'} ({k[1]}, {mn:+.1f} pts avg)" for k, mn in sorted(fam_ok, key=lambda z: -z[1])) or "none")
E = [NextPageTemplate("body"), PageBreak(), Pp("1 · THE GROUP TEST", "kick"), Pp("Do 4-day extremes reverse at all?", "h1"),
     Pp(f"Signal: an instrument's 4-day return ranked against its own history to that day (causal), in its top 3% (stretched) or bottom 3% (washed out); an episode starts "
        f"the first session in the zone after {GAP} sessions out of it. Thesis set in advance (exhaustion): stretched fades, washed out bounces. Every forward return is measured "
        f"against the instrument's own median for that horizon, so 50% is the no-edge line everywhere; same-week episodes in a class count once. {NC} cells "
        f"(6 classes × 2 sides × 2 windows × 5 horizons): <b>{nbar}</b> pass the house bar (about {round(NC * .10)} would by chance), <b>{nbh}</b> survive Benjamini-Hochberg (q ≤ 0.20)."),
     ch_group(), Pp(f"<b>Families that hold across horizons</b> (average edge ≥ +3 pts over the five, at least one passing the bar): {famtxt}.", "b"),
     table([["Class · side · window", "+h", "Event-weeks", "Hit", "Edge", "Median (adj.)", "p", "BH q"]] +
           [[f'{CLASS[c["g"]]} · {"stretched" if c["side"] == "high" else "washed out"} · {c["wn"]}', f'+{c["h"]}d', c["weeks"], f'{c["hit"]:.0f}%', f'{c["edge"]:+.1f}', pc(c["med"], 2),
             f'{c["p"]:.3f}', f'<b>{c["q"]:.2f}</b>' if c["bh"] else f'{c["q"]:.2f}'] for c in gl], [2.55, .45, .75, .5, .5, .8, .55, .5]),
     Pp("Cells passing the house bar (weekly edge ≥ +5 pts and p &lt; 0.10), best first; bold q = survives multiple testing. Median = the typical drift-adjusted move in the thesis direction.", "s")]
brows = [["Instrument", "4-day move", "Pct", "Verdict", "Desk", "Book"]]
for c in cards:
    brows.append([f'{c["t"]}' + (f' <font size="6" color="{MUTE}">{c["label"][:20]}</font>' if c["label"] != c["t"] else "") + f'<br/><font size="6" color="{MUTE}">{CLASS[c["class"]]}</font>',
                  pc(c["r4"]), f'{c["pct"]:.0f}' + ("" if c["pct_now"] == c["pct"] else f' <font size="6" color="{MUTE}">now {c["pct_now"]:.0f}</font>'),
                  f'<font color="{GREEN if c.get("desk") else GOLD if c["verdict"] in ("TRADE", "SHADOW") else MUTE}"><b>{"DESK" if c.get("desk") else ("GROUP" if c["verdict"] == "TRADE" else c["verdict"])}</b></font>',
                  (f'<font color="{GREEN}"><b>DESK-READY</b></font> <font size="6.5">{c["card"]["dir"]} · {c["card"]["h"]}d · {c["card"]["size"]["tier"]} {c["card"]["size"]["blend"]*100:.0f}%</font>' if c.get("desk")
                   else f'<font size="6.5" color="{MUTE}">{(c.get("desk_why") or c["why"])[:120]}</font>') + (f'<font size="6" color="{RED}"> · earnings {c["earn"]}</font>' if c["earn"] else ""),
                  f'<font size="6" color="{RED}"><b>{c["held"]}</b></font>' if c["held"] else ""])
E += [PageBreak(), Pp("2 · THE BOARD", "kick"), Pp(f"{len(cards)} products at a 4-day extreme", "h1"), table(brows, [1.25, .72, .55, .6, 3.1, .78]),
      Pp(f"Pct = where the 4-day move ranked in the instrument's own history on the day it touched (within the last {FRESH} sessions); 'now' = today's rank if different. "
         "GROUP = the class family holds and its best cell survives multiple testing, own record not against; SHADOW = the family holds but not the correction - paper only; "
         "WATCH = no group support. DESK-READY = TRADE + the name's own record passes the house test at that horizon + Blend > 0 + no earnings in the hold + "
         "not against the book, one per cluster (same direction, 60-session corr >= 0.7). Ratio spreads are A/B.", "s")]
if suspects:
    E += [Pp("Set aside - data suspects", "h2"), table([["Instrument", "Class", "4-day", "Why"]] + [[s["t"], CLASS[s["class"]], pc(s["r4"]), s["why"]] for s in suspects], [1.6, 1.2, .8, 3.4])]
sel = [c for c in cards if c.get("desk")] + [c for c in cards if c["verdict"] in ("TRADE", "SHADOW") and not c.get("desk") and not c.get("same_as")][:12]
if sel:
    E += [PageBreak(), Pp("3 · THE CHARTS", "kick"), Pp("Desk-ready names first, then the strongest group-backed names that are not (paper)", "h1")]
    for c in sel:
        b = c["best"]; k = c["card"]; trs = [["Own record", *[f"+{h}d" for h in HZ]]]
        for wn, _ in WINS:
            row = []
            for h in HZ:
                x = c["own"].get(f"{wn}|{h}")
                row.append("—" if not x else (("<b>" if x["edge"] >= 5 and x["p"] < .1 else "") + f'{x["hit"]:.0f}%/{x["base"]:.0f}% n{x["n"]}' + ("</b>" if x["edge"] >= 5 and x["p"] < .1 else "")))
            trs.append([wn, *row])
        sz = k["size"]
        sizing = (f'Own record passes the house test at +{k["h"]}d: Kelly {sz["kelly"] * 100:.1f}% / Brier {sz["brier"] * 100:.1f}% → Blend {sz["blend_raw"] * 100:.1f}% → {sz["tier"]} '
                  f'{sz["blend"] * 100:.0f}% (${k["usd"]:,}).' if sz and sz["blend"] > 0 else
                  f'No desk size: {"the own record at +" + str(k["h"]) + "d does not pass the house test" if not k["own_pass"] else "the Blend is 0 (median too small)"} - paper only.')
        blk = [Pp(f'{c["t"]} · {c["label"]} · <font color="{GREEN if c.get("desk") else GOLD}">{"DESK-READY" if c.get("desk") else c["verdict"] + " · paper"}</font>', "h2"),
               Pp(f'4-day move {pc(c["r4"])} ({c["pct"]:.0f}th pct, {c["touched"]}). {c["why"]}.' + (f' <font color="{RED}"><b>Earnings {c["earn"]}.</b></font>' if c["earn"] else "")
                  + (f' <font color="{RED}"><b>Book: {c["held"]}.</b></font>' if c["held"] else ""), "s"), ch_card(c), table(trs, [1.3, 1.14, 1.14, 1.14, 1.14, 1.14]),
               Pp(f'<b>Card</b>: {k["dir"]} {c["t"]}, {k["h"]}-session horizon (the group\'s best cell). Stop {pc(k["stop"])} (10th-pct adverse path), target {pc(k["target"])} '
                  f'(75th-pct outcome), time stop {k["h"]} sessions. {sizing}', "call")]
        E += [KeepTogether(blk + [Spacer(1, 8)])]
doc.build(E)
print("saved", OUT)
