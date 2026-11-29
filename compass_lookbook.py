"""compass_lookbook.py -> reports/Compass_Lookbook_<date>.pdf + backtest/compass_lookbook.json - the Sector Compass members at a PEER-RSI
EXTREME today, with the evidence (Brad 2026-10-17: "extract the compass members at extremes and create a lookbook for potential trades").

PRE-REGISTERED thesis (TEF = exhaustion): a fund stretched against its peers (peer RSI >= 95th pct) UNDERPERFORMS its proxy afterwards; a
washed-out one (<= 5th) OUTPERFORMS. Proxy = SPY for the 11 sector SPDRs, RSP for sub-sectors / thematics (the peer basket is not tradeable).
1. GROUP TEST first (the unit, as in the MA Stretch Lab): every Compass member's past extremes pooled, per length (10/21/65) x side x horizon,
   two windows (since 2021 = the Compass window, full history 2008+), causal percentiles. Honest n = events DE-DUPLICATED BY CALENDAR WEEK
   across members (same-week extremes are one observation). House bar per cell: weekly edge >= +5 pts and p < 0.10; then Benjamini-Hochberg
   across all cells (q <= 0.20 = survives multiple testing).
2. NAME LEVEL: each member at an extreme today, tested in the thesis direction only (no direction or horizon shopping), relative + price.
Verdict: TRADE = its side/length has a group cell surviving BH and the name's own history does not lean against it; SHADOW = a group cell
passes the house bar (not BH) and the name does not contradict - paper-track it; WATCH = no group support (reason given).
   python compass_lookbook.py
"""
import json, math
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import matplotlib.pyplot as plt
from scipy.stats import binomtest
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Spacer
import tw_model as TWM
from pdf_kit import INK, MUTE, TEAL, GOLD, RED, SLATE, GREEN, PLUM, PCT, Pp, bullets, table, fig_img, side_by_side, footer, cover, m, pc

BASE = Path(__file__).resolve().parent; W = BASE / "web/data"; OUTD = BASE / "reports"; NAV = 1_250_000
HZ = (5, 10, 21, 42, 63); GAP = 10; HI, LO = 95, 5; LENS = (10, 21, 65); WINS = (("since 2021", "2021-01-01", 252), ("full history", None, 504))
SC = json.loads((W / "sector_compass.json").read_text(encoding="utf-8")); ASOF = SC.get("asof", str(date.today()))
rows = {r["t"]: r for k, v in SC.items() if isinstance(v, list) for r in v if isinstance(r, dict) and r.get("rsi")}
idx = json.loads((W / "peer_rsi" / "_index.json").read_text(encoding="utf-8"))
px = yf.download(sorted(set(idx) | {"SPY", "RSP"}), start="2007-06-01", auto_adjust=True, progress=False)["Close"]; px.index = pd.to_datetime(px.index).tz_localize(None)
held = {}
for p in json.loads((W / "option_positions.json").read_text(encoding="utf-8")):
    if not p.get("closed") and not p.get("pending") and int(p.get("contracts") or p.get("shares") or 0) > 0: held.setdefault((p.get("ticker") or "").upper(), []).append(p.get("sym", "")[:60])

def causal(vals, dates, start, minn):
    hist, out = [], []
    for v, d in zip(vals, dates):
        if start and d < start: out.append(np.nan); continue
        k = int(np.searchsorted(hist, v, side="right")); hist.insert(k, v); out.append(k / len(hist) * 100 if len(hist) >= minn else np.nan)
    return np.array(out)
fav = lambda side, x: (x < 0) if side == "high" else (x > 0)

# ── load every member once: peer RSI, causal percentiles, relative + price series ──
MEM = {}
for t, meta in idx.items():
    if t not in px: continue
    P = json.loads((W / "peer_rsi" / f"{t}.json").read_text(encoding="utf-8")); d = pd.to_datetime(P["d"]); proxy = "SPY" if meta["basket"].startswith("cap") else "RSP"
    MEM[t] = {"d": d, "proxy": proxy, "rel": (px[t] / px[proxy]).reindex(d).ffill().values, "abs": px[t].reindex(d).ffill().values,
              "pc": {(n, wn): causal(P[f"r{n}"], P["d"], s, mn) for n in LENS for wn, s, mn in WINS}, "rsi": {n: P[f"r{n}"] for n in LENS}}

def events(M, n, wn, side, h, series="rel"):
    pc = M["pc"][(n, wn)]; ok = ~np.isnan(pc)
    if not ok.any(): return [], [], None
    first = int(np.argmax(ok)); s = M[series]; N = len(s); on = (pc >= HI - .5) if side == "high" else (pc <= LO + .5); ev, lst = [], -10 ** 9
    for i in range(first, N - h):
        if on[i] and i - lst > h and s[i] > 0: ev.append(i); lst = i
    base = [s[i + h] / s[i] - 1 for i in range(first, N - h) if s[i] > 0]
    return ev, base, first

# ── 1. the group test ──
cells = []
for n in LENS:
    for wn, _, _ in WINS:
        for side in ("high", "low"):
            for h in HZ:
                wk, nb, bf, allx = {}, 0, 0, []
                for t, M in MEM.items():
                    ev, base, _ = events(M, n, wn, side, h)
                    nb += len(base); bf += sum(fav(side, x) for x in base)
                    for i in ev:
                        x = M["rel"][i + h] / M["rel"][i] - 1; allx.append(x); wk.setdefault(str(M["d"][i].to_period("W")), []).append(x)
                if not wk or not nb: continue
                wv = [np.mean(v) for v in wk.values()]; k = sum(fav(side, x) for x in wv); b = bf / nb
                pw = binomtest(k, len(wv), b, alternative="greater").pvalue
                medf = float(np.median([(-x if side == "high" else x) for x in wv])) * 100
                cells.append({"n": n, "wn": wn, "side": side, "h": h, "events": len(allx), "weeks": len(wv), "hit": round(k / len(wv) * 100, 1), "base": round(b * 100, 1),
                              "edge": round(k / len(wv) * 100 - b * 100, 1), "p": pw, "med": round(medf, 2)})
ps = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); M_ = len(cells)
for r, i in enumerate(ps, 1): cells[i]["q_raw"] = cells[i]["p"] * M_ / r
qmin = 1.0
for i in reversed(ps): qmin = min(qmin, cells[i]["q_raw"]); cells[i]["q"] = round(min(1.0, qmin), 3)
for c in cells: c["bar"] = c["edge"] >= TWM.EDGE_MIN and c["p"] < TWM.P_MAX; c["bh"] = c["bar"] and c["q"] <= 0.20
# a FAMILY (length x window x side) counts only when its edge holds ACROSS horizons - no picking one lucky horizon (mean weekly edge over the
# five horizons >= +3 pts and at least one horizon passing the house bar)
FAM = {}
for c in cells: FAM.setdefault((c["n"], c["wn"], c["side"]), []).append(c)
for k, cc in FAM.items():
    mean = sum(x["edge"] for x in cc) / len(cc); ok = mean >= 3 and any(x["bar"] for x in cc)
    for x in cc: x["fam_mean"] = round(mean, 1); x["fam_ok"] = ok
nbar, nbh = sum(c["bar"] for c in cells), sum(c["bh"] for c in cells)
print(f"group test: {M_} cells, {nbar} pass the house bar, {nbh} survive BH q<=0.20 (chance alone ~{round(M_ * .10)} at p<0.10)")

# ── 2. members at an extreme today ──
ext = []
for t, r in rows.items():
    if t not in MEM: continue
    lens = [(int(p), r["rsi"][p]["pct"]) for p in ("10", "21", "65") if r["rsi"][p]["pct"] >= HI or r["rsi"][p]["pct"] <= LO]
    if lens: ext.append((t, lens))
ext.sort(key=lambda e: -max(abs(x[1] - 50) for x in e[1]))
cards = []
for t, lens in ext:
    M = MEM[t]; r = rows[t]; side = "high" if lens[0][1] >= HI else "low"
    lens = [x for x in lens if (x[1] >= HI) == (side == "high")]
    tests = {}
    for n, _ in lens:
        for wn, _, _ in WINS:
            for kind in ("rel", "abs"):
                for h in HZ:
                    ev, base, _ = events(M, n, wn, side, h, kind)
                    if not ev or not base: continue
                    xs = [M[kind][i + h] / M[kind][i] - 1 for i in ev]
                    hit = sum(fav(side, x) for x in xs) / len(xs) * 100; b = sum(fav(side, x) for x in base) / len(base) * 100
                    tests[(n, wn, kind, h)] = {"n": len(xs), "hit": round(hit, 1), "base": round(b, 1), "edge": round(hit - b, 1),
                                               "p": binomtest(sum(fav(side, x) for x in xs), len(xs), b / 100, alternative="greater").pvalue,
                                               "med": round(float(np.median([(-x if side == "high" else x) for x in xs])) * 100, 2)}
    fams = [cc for k, cc in FAM.items() if k[2] == side and k[0] in [x[0] for x in lens] and cc[0]["fam_ok"]]
    fam = max(fams, key=lambda cc: cc[0]["fam_mean"]) if fams else None
    best = max([x for x in fam if x["bar"]], key=lambda x: (x["bh"], x["edge"])) if fam else None
    verdict, why = "WATCH", (f"no group support: across all {len(MEM)} Compass funds, {'stretched' if side == 'high' else 'washed-out'} peer RSI at "
                             f"{'/'.join(str(x[0]) for x in lens)}-day has not {'faded' if side == 'high' else 'bounced'} relative to the proxy consistently across horizons")
    own = None
    if best:
        own = [tests.get((best["n"], best["wn"], "rel", h)) for h in HZ]; own = [o for o in own if o and o["n"] >= 5]
        own_mean = sum(o["edge"] for o in own) / len(own) if own else None
        fm = best["fam_mean"]
        if own_mean is not None and own_mean < 0:
            why = (f"the group bounce is consistent ({best['n']}-day, {best['wn']}: {fm:+.1f} pts on average across horizons) but {t}'s own history leans against it "
                   f"({own_mean:+.1f} pts on average, {own[0]['n']} episodes)")
        else:
            verdict = "TRADE" if best["bh"] else "SHADOW"
            why = (f"group family {best['n']}-day / {best['wn']}: {fm:+.1f} pts on average across horizons; best +{best['h']}d {best['hit']:.0f}% of event-weeks vs {best['base']:.0f}% normal "
                   f"(p {best['p']:.3f}, BH q {best['q']:.2f}{' - survives' if best['bh'] else ' - does not survive multiple testing'}); {t}'s own history "
                   + ("agrees" if own_mean is not None else "is too short to judge") + (f" ({own_mean:+.1f} pts avg)" if own_mean is not None else ""))
    card = None
    if best and verdict in ("TRADE", "SHADOW"):
        h = best["h"]; ev, _, _ = events(M, best["n"], best["wn"], side, h)
        paths = [[(M["rel"][i + k] / M["rel"][i] - 1) * 100 * (-1 if side == "high" else 1) for k in range(h + 1)] for i in ev]
        adv = [min(pp[1:]) for pp in paths]; fin = [pp[-1] for pp in paths]
        sz = TWM.blend_size(best["hit"], best["base"], best["weeks"], best["med"])
        card = {"h": h, "stop": round(float(np.percentile(adv, 10)), 2) if adv else None, "target": round(float(np.percentile(fin, 75)), 2) if fin else None,
                "size": sz, "usd": round(sz["blend"] * NAV), "long": side == "low"}
    cards.append({"t": t, "name": r["name"], "side": side, "lens": lens, "proxy": M["proxy"], "compass": r["rsi"], "verdict": verdict, "why": why,
                  "best": best, "card": card, "tests": {f"{k[0]}|{k[1]}|{k[2]}|{k[3]}": v for k, v in tests.items()}, "held": held.get(t, []), "proxy_held": held.get(M["proxy"], []),
                  "short": (("SHADOW" if verdict == "SHADOW" else "WATCH") if False else
                            ("no consistent group fade - stretched funds have not underperformed" if side == "high" else
                             ("group bounce consistent; own history leans against" if verdict == "WATCH" and best else
                              ("group bounce consistent (" + str(best["n"]) + "-day, since 2021); own history agrees" if best else "no consistent group bounce"))))})
    print(f"  {t:5} {side:4} {lens} -> {verdict}: {why[:120]}")

# ───────────────────────── PDF ─────────────────────────
def ch_group():
    f, axs = plt.subplots(1, 2, figsize=(7.2, 2.3), sharey=True)
    for ax, side, ttl in ((axs[0], "high", "Stretched (≥ 95th) → fade?"), (axs[1], "low", "Washed out (≤ 5th) → bounce?")):
        for n, col in ((10, SLATE), (21, TEAL), (65, PLUM)):
            for wn, ls in (("since 2021", "-"), ("full history", ":")):
                cc = [c for c in cells if c["side"] == side and c["n"] == n and c["wn"] == wn]
                ax.plot([c["h"] for c in cc], [c["edge"] for c in cc], color=col, ls=ls, marker="o", ms=3, lw=1.3, label=f"{n}d · {wn}")
        ax.axhline(0, color=INK, lw=.6); ax.axhline(5, color=RED, lw=.7, ls="--"); ax.set_xticks(HZ); ax.set_xlabel("sessions after", fontsize=7); ax.set_title(ttl)
    axs[0].set_ylabel("edge vs normal (pts, weekly)", fontsize=7); h_, l_ = axs[1].get_legend_handles_labels()
    f.legend(h_, l_, fontsize=6.5, ncol=6, loc="lower center", bbox_to_anchor=(.5, -.08)); return fig_img(f)
def ch_card(c):
    M = MEM[c["t"]]; n = c["best"]["n"] if c["best"] else c["lens"][0][0]; d = M["d"]; k0 = int(np.searchsorted(d.values, np.datetime64("2021-01-01")))
    f, ax = plt.subplots(figsize=(3.4, 1.8)); y = M["rsi"][n][k0:]; ax.plot(d[k0:], y, color=TEAL, lw=.9)
    ax.axhline(np.percentile(y, 95), color=RED, lw=.7, ls=":"); ax.axhline(np.percentile(y, 5), color=GREEN, lw=.7, ls=":"); ax.scatter([d[-1]], [y[-1]], color=GOLD, s=20, zorder=5)
    ax.set_title(f"{c['t']} {n}-day peer RSI since 2021", fontsize=8); ax.tick_params(labelsize=6.5); a = fig_img(f, 3.35)
    side = c["side"]; h = c["best"]["h"] if c["best"] else 21; wn = c["best"]["wn"] if c["best"] else "since 2021"
    ev, _, _ = events(M, n, wn, side, min(h, 63)); f, ax = plt.subplots(figsize=(3.4, 1.8)); xs = list(range(h + 1))
    for i in ev:
        yy = [(M["rel"][i + k] / M["rel"][i] - 1) * 100 for k in xs]; ax.plot(xs, yy, color=(GREEN if fav(side, yy[-1]) else RED), lw=.6, alpha=.5)
    if ev: ax.plot(xs, [np.median([(M["rel"][i + k] / M["rel"][i] - 1) * 100 for i in ev]) for k in xs], color=INK, lw=1.8)
    ax.axhline(0, color=MUTE, lw=.5); ax.yaxis.set_major_formatter(PCT); ax.set_title(f"vs {c['proxy']} after each past episode · {wn} · n{len(ev)}", fontsize=8); ax.tick_params(labelsize=6.5)
    return side_by_side(a, fig_img(f, 3.35))

_DATA_DATE = max(str(M["d"][-1].date()) for M in MEM.values())   # 2026-11-29: name the PDF by the session it covers, not the run date (a catch-up run on a weekend named Friday's book by Sunday)
doc = BaseDocTemplate(str(OUTD / f"Compass_Lookbook_{_DATA_DATE}.pdf"), pagesize=letter, leftMargin=.75 * inch, rightMargin=.75 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch,
                      title="Sector Compass Peer-RSI Lookbook", author="AlphaQuery Intelligence")
nT, nS, nW = (sum(c["verdict"] == v for c in cards) for v in ("TRADE", "SHADOW", "WATCH"))
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Peer-RSI Lookbook", "Compass members at extremes", "Every Sector Compass fund stretched or washed out against its peers, and what the evidence says",
    [f"Compass readings as of {ASOF}", f"{len(cards)} funds at or beyond the 95th / 5th percentile of their peer-relative RSI",
     f"{nT} trade · {nS} shadow · {nW} watch - group-tested first, multiple testing counted"],
    ["CONFIDENTIAL - internal research. Hypothetical tests on historical prices; not an offer or a recommendation to any outside party.",
     "Every idea is subject to the house truth test, sizing band and exit rules before it reaches the desk."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=footer(f"Peer-RSI Lookbook · Compass as of {ASOF} · internal research"))])
gl = [c for c in cells if c["bar"]]
E = [NextPageTemplate("body"), PageBreak(), Pp("1 · THE GROUP TEST", "kick"), Pp("Do peer-RSI extremes pay at all?", "h1"),
     Pp(f"Before any single fund: every past extreme of all {len(MEM)} Compass funds, pooled. The thesis is set in advance (exhaustion): a stretched fund should "
        f"<b>underperform</b> its proxy afterwards, a washed-out one should <b>outperform</b>. Same-week extremes across funds count once, so the sample is honest. "
        f"{M_} cells were tested (3 lengths × 2 sides × 2 windows × 5 horizons); <b>{nbar}</b> pass the house bar, about {round(M_ * .10)} would by chance alone, and "
        f"<b>{nbh}</b> survive a multiple-testing correction (Benjamini-Hochberg, q ≤ 0.20)."), ch_group(),
     Pp("A family (length × window × side) counts only if its edge holds across horizons: an average of at least +3 points over the five horizons, with at least one "
        "horizon passing the house bar. That stops one lucky horizon from carrying a verdict.", "s"),
     *bullets([f"<b>Stretched funds have not faded.</b> Averaged across horizons, every stretched family sits between "
               f"{min(c['fam_mean'] for c in cells if c['side'] == 'high'):+.1f} and {max(c['fam_mean'] for c in cells if c['side'] == 'high'):+.1f} points of normal; the one "
               f"stretched cell that clears the bar (+63 days on the 10-day, since 2021) stands alone. Shorting strength against peers has had no edge, and there is no momentum either.",
               "<b>Washed-out funds have bounced - modestly, and mostly since 2021.</b> At the 21- and 65-day lengths the fund beat its proxy on 55-57% of event-weeks against "
               "about 49-50% normally over 5-21 sessions. Over the full history since 2008 the effect is smaller and mostly below the bar.",
               "<b>None of it survives the correction.</b> The washed-out pattern is consistent across lengths and horizons, which chance rarely produces, but it is not proven. "
               "It earns a shadow book, not desk risk."]),
     table([["Length · window · side", "+h", "Event-weeks", "Hit", "Normal", "Edge", "p", "BH q"]] +
           [[f'{c["n"]}-day · {c["wn"]} · {"stretched" if c["side"] == "high" else "washed out"}', f'+{c["h"]}d', c["weeks"], f'{c["hit"]:.0f}%', f'{c["base"]:.0f}%',
             f'{c["edge"]:+.1f}', f'{c["p"]:.3f}', f'{c["q"]:.2f}'] for c in sorted(gl, key=lambda c: c["p"])], [2.35, .55, .8, .5, .6, .55, .55, .5]),
     Pp("Cells passing the house bar (weekly edge ≥ +5 pts and p &lt; 0.10), best first. Relative return = the fund against SPY (sectors) or RSP (sub-sectors).", "s")]
brows = [["Fund", "Extreme today", "Verdict", "Why", "Book"]]
for c in cards:
    brows.append([f'{c["t"]} · {c["name"]}', ", ".join(f'{n}d {p}th' for n, p in c["lens"]) + (" (stretched)" if c["side"] == "high" else " (washed out)"),
                  f'<font color="{GREEN if c["verdict"] == "TRADE" else GOLD if c["verdict"] == "SHADOW" else MUTE}"><b>{c["verdict"]}</b></font>', c["short"], "HELD" if c["held"] else ""])
E += [PageBreak(), Pp("2 · THE BOARD", "kick"), Pp(f"{len(cards)} funds at an extreme today", "h1"), table(brows, [1.5, 1.5, .75, 2.75, .5]),
      Pp("TRADE = the fund's side and length have a group cell that survives the multiple-testing correction, and its own history does not lean against it. "
         "SHADOW = a group cell passes the house bar but not the correction - paper-track it (Auto Zone) to build the evidence. WATCH = no group support.", "s")]
E += [PageBreak(), Pp("3 · THE FUNDS", "kick"), Pp("Each fund, in the thesis direction", "h1")]
for c in cards:
    cp = c["compass"]; trs = [["Length · window", *[f"+{h}d" for h in HZ]]]
    for n, _ in c["lens"]:
        for wn, _, _ in WINS:
            cells_ = []
            for h in HZ:
                x = c["tests"].get(f"{n}|{wn}|rel|{h}")
                cells_.append("—" if not x else (("<b>" if x["edge"] >= 5 and x["p"] < .1 else "") + f'{x["hit"]:.0f}%/{x["base"]:.0f}% n{x["n"]}' + ("</b>" if x["edge"] >= 5 and x["p"] < .1 else "")))
            trs.append([f"{n}-day · {wn}", *cells_])
    blk = [Pp(f'{c["t"]} · {c["name"]} · <font color="{GREEN if c["verdict"] == "TRADE" else GOLD if c["verdict"] == "SHADOW" else MUTE}">{c["verdict"]}</font>', "h2"),
           Pp(f'Peer RSI today: 10-day {cp["10"]["v"]} ({cp["10"]["pct"]}th) · 21-day {cp["21"]["v"]} ({cp["21"]["pct"]}th) · 65-day {cp["65"]["v"]} ({cp["65"]["pct"]}th). '
              f'{c["why"]}.' + (f' <font color="{RED}"><b>Book:</b> {"; ".join(c["held"])}</font>' if c["held"] else "")
              + (f' <font color="{MUTE}">(the proxy {c["proxy"]} is in the book: {"; ".join(c["proxy_held"])})</font>' if c["proxy_held"] and c["verdict"] != "WATCH" else ""), "s"), ch_card(c),
           table(trs, [1.6, 1.08, 1.08, 1.08, 1.08, 1.08]),
           Pp(f'Cells: share of past events that went the thesis way ({"underperformed" if c["side"] == "high" else "outperformed"} {c["proxy"]}) vs normal, events spaced more than the horizon apart; bold = passes on its own (one fund, so treat with care).', "s")]
    if c["card"]:
        k = c["card"]; sz = k["size"]
        blk.append(Pp(f'<b>{"Trade" if c["verdict"] == "TRADE" else "Shadow"} card</b>: {"long" if k["long"] else "short"} {c["t"]} / {"short" if k["long"] else "long"} {c["proxy"]}, dollar-neutral, '
                      f'{k["h"]}-session horizon. Sized from the group cell: Kelly {sz["kelly"] * 100:.1f}% / Brier {sz["brier"] * 100:.1f}% → Blend {sz["blend_raw"] * 100:.1f}% → '
                      f'{sz["tier"]} {sz["blend"] * 100:.0f}% (${k["usd"]:,} per leg){"" if c["verdict"] == "TRADE" else " - paper only until the evidence passes"}. '
                      f'Pair stop {pc(k["stop"])} (10th-pct adverse path), target {pc(k["target"])} (75th-pct outcome), time stop {k["h"]} sessions.', "call"))
    E += [KeepTogether(blk + [Spacer(1, 8)])]
# ── 4. volatility page (lookbook_vol.py -> backtest/lookbook_vol.json; Brad 2026-10-17: "buying volatility in these? Straddles?") ──
VJ = BASE / "backtest" / "lookbook_vol.json"
if VJ.exists():
    V = json.loads(VJ.read_text(encoding="utf-8"))
    def ch_vol():
        f, axs = plt.subplots(1, 2, figsize=(7.2, 2.2), sharey=True)
        for ax, side, ttl in ((axs[0], "high", "Stretched → bigger moves?"), (axs[1], "low", "Washed out → bigger moves?")):
            for n, col in ((10, SLATE), (21, TEAL), (65, PLUM)):
                for wn, ls in (("since 2021", "-"), ("full history", ":")):
                    g = sorted([x for x in V["group"] if x["side"] == side and x["n"] == n and x["wn"] == wn], key=lambda x: x["h"])
                    ax.plot([x["h"] for x in g], [x["bigger"] for x in g], color=col, ls=ls, marker="o", ms=3, lw=1.3, label=f"{n}d · {wn}")
            ax.axhline(50, color=INK, lw=.7); ax.set_xticks((5, 10, 21)); ax.set_xlabel("sessions after", fontsize=7); ax.set_title(ttl)
        axs[0].set_ylabel("% of event-weeks with a bigger move", fontsize=7); h_, l_ = axs[1].get_legend_handles_labels()
        f.legend(h_, l_, fontsize=6.3, ncol=6, loc="lower center", bbox_to_anchor=(.5, -.2)); return fig_img(f)
    gh = [x for x in V["group"] if x["side"] == "high"]; gl = [x for x in V["group"] if x["side"] == "low"]
    glow_short = [x for x in gl if x["h"] <= 10 and x["wn"] == "full history"]
    srows = [["Fund", "Expiry", "Cost", "IV / RV", "Beat break-even: after vs normal", "Avg P&L at expiry: after vs normal", "Read"]]
    for r in V["straddles"]:
        if r.get("skip"): srows.append([r["t"], r.get("expiry", "")[5:], "—", "—", r["skip"], "", ""]); continue
        fw = r["w"].get("full history"); sw = r["w"].get("since 2021")
        good = bool(fw and fw["pnl"] > 0 and fw["pnl"] > fw["bpnl"] and fw["win"] - fw["bwin"] >= 5 and fw["p"] < 0.10 and r["side"] == "low" and r["sessions"] <= 24
                    and (not sw or sw["eps"] < 5 or sw["pnl"] > 0))                       # the recent window must not be losing
        read = ("<b>candidate</b>" if good else "no edge at this price") + (" · quote suspect" if r["suspect"] else "")
        cell = lambda x, a, b: "—" if not x else f'{x[a]:+.1f}% vs {x[b]:+.1f}%' if a == "pnl" else f'{x[a]:.0f}% vs {x[b]:.0f}% (n{x["eps"]}, p {x["p"]:.2f})'
        srows.append([f'{r["t"]} ({"washed" if r["side"] == "low" else "stretched"})', f'{r["expiry"][5:]} · {r["sessions"]}s', f'{r["be"]:.1f}%', f'{r["iv"]:.0f} / {r["rv1y"]:.0f}',
                      cell(fw, "win", "bwin"), cell(fw, "pnl", "bpnl") + (f'<br/><font color="{MUTE}">since 2021 {cell(sw, "pnl", "bpnl")}</font>' if sw else ""), read])
    E += [PageBreak(), Pp("4 · VOLATILITY", "kick"), Pp("Is buying a straddle the better way to play an extreme?", "h1"),
          Pp("A straddle needs size, not direction. Two questions: do extremes come before <b>bigger moves</b> (group test, all funds, one observation per calendar week - the "
             "week's median move against the fund's normal median, so 50% means no effect), and does the move beat <b>what the straddle costs today</b>?"), ch_vol(),
          *bullets([f"<b>Stretched funds do not move more.</b> {min(x['bigger'] for x in gh):.0f}-{max(x['bigger'] for x in gh):.0f}% of event-weeks beat normal - centred on 50% - and the typical move is "
                    f"{min(x['med_mult'] for x in gh):.2f}-{max(x['med_mult'] for x in gh):.2f}× normal.",
                    f"<b>Washed-out funds do, for about two weeks.</b> Over 5-10 sessions {min(x['bigger'] for x in glow_short):.0f}-{max(x['bigger'] for x in glow_short):.0f}% of event-weeks beat normal over "
                    f"the full history (the typical move {min(x['med_mult'] for x in glow_short):.2f}-{max(x['med_mult'] for x in glow_short):.2f}× normal, the average ~1.3-1.4× - a fat tail of further selling). "
                    "By 21 sessions it has mostly faded. This is volatility clustering after a sharp relative sell-off.",
                    "<b>The options already price it.</b> Implied vol sits well above realized for most of these funds, so straddles lost money on ordinary days at today's prices. "
                    "After a washed-out extreme the loss shrinks by about a point, but stays a loss for every fund except one."]),
          table(srows, [1.05, .72, .6, .62, 1.55, 1.6, .86]),
          Pp("Straddle = the at-the-money call + put at the nearest strike with two-sided quotes on both legs (latest chain quotes); break-even = its cost / spot. "
             "'After' = every past extreme of the same side and length, events spaced more than the expiry apart; 'normal' = every day. P&amp;L is at expiry (|move| − cost), "
             "ignoring an early exit into a spike, and applies today's price to past episodes. Candidate = a washed-out fund whose straddle made money after past extremes, "
             "beat break-even at least 5 points more often than normal (p &lt; 0.10) over the full history, and is not losing since 2021.", "s"),
          Pp("<b>The flip side.</b> Because straddles lost on ordinary days, the evidence favours <i>selling</i> volatility far more than buying it - but that is the general "
             "volatility risk premium, not a peer-RSI edge, and under house rules it would be a defined-risk iron condor, never a naked strangle. The book is already short "
             "volatility in XLU through the buy-write.", "s")]

E += [Pp("Method", "h2"),
      *bullets(["<b>Peer RSI</b> = Wilder RSI on the fund's relative-strength line against a leave-one-out basket of its peers, from the nightly Compass export (2008+).",
                "<b>Percentiles</b> are causal (each day ranks only against the days before it): since 2021 (the Compass window, min 252 sessions) and the full history (min 504).",
                "<b>Group test</b>: all funds pooled; events per fund spaced more than the horizon apart; one observation per calendar week across funds; one-sided binomial against the "
                "pooled normal; Benjamini-Hochberg across every cell tested.",
                "<b>Direction and horizon are not shopped</b>: the thesis direction is fixed in advance and verdicts come from the group cell, not from the best of many single-fund tests.",
                "<b>Not modelled</b>: transaction costs and the pair's borrow; the proxies are stand-ins for the (untradeable) peer basket."])]
doc.build(E)
json.dump({"asof": ASOF, "cells": cells, "cards": cards}, open(BASE / "backtest" / "compass_lookbook.json", "w", encoding="utf-8"), indent=1, default=str)
print("saved", doc.filename)
