"""weekly_extremes.py -> reports/Weekly_Extremes_<week>.pdf + backtest/weekly_extremes.json - every instrument whose return for the CALENDAR
WEEK just ended ranks in the top 5% or bottom 5% of its own previous 100 weekly returns (Brad 2026-10-18: "a weekly return in which we only show
the ETFs, ratio spreads and single stocks, index etc that close, for the week in best or worst 95% of all previous 100 weeks in their returns").

Universe = the MA Stretch Lab's (rc_hist stocks / equity ETFs / bond ETFs / futures, extended with the nightly cache; every pairs.csv ratio) plus
the main indexes. Week = calendar week, last close vs the prior week's last close (the Query Machine's `period` definition). Extreme = this
week's return beats at least 95 of the previous 100 weeks (top) or at most 5 (bottom). Context, all CAUSAL (each past week ranked only against
its own previous 100): (1) each name's own record after its past extremes, 1 and 4 weeks on; (2) a GROUP test per asset class, pre-registered
TEF thesis = exhaustion FADES (a top week is followed by below-normal returns, a bottom week by above-normal), one observation per calendar week
(the week's median across that class), drift-adjusted (each name's forward return minus its own average week), Benjamini-Hochberg across cells.
Data suspects (a > 50% one-day jump inside the window, or a futures roll-sized week) are listed apart, never ranked.
Runs nightly; it builds once per completed week (skips if that week's report exists; --force rebuilds).
   python weekly_extremes.py [--force]
"""
import sys as _sys
if "--run-anyway" not in _sys.argv:
    print("weekly_extremes.py: RETIRED 2026-11-13 (Brad) - covered by unusual_moves.py (the 5-day return lens). Pass --run-anyway to build it once."); _sys.exit(0)
_sys.argv.remove("--run-anyway")
import argparse, json, math, sys
from datetime import date, timedelta
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import matplotlib.pyplot as plt
from scipy.stats import binomtest
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Spacer
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import ma_stretch_lab as MSL
from pdf_kit import INK, MUTE, TEAL, GOLD, RED, SLATE, GREEN, PLUM, PCT, Pp, bullets, table, fig_img, side_by_side, footer, cover, pc

ap = argparse.ArgumentParser(); ap.add_argument("--force", action="store_true"); a = ap.parse_args()
LOOK, HI, LO = 100, 95, 5; FWD = (1, 4)
INDEXES = {"^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones", "^RUT": "Russell 2000", "^VIX": "VIX", "^MOVE": "MOVE (bond vol)",
           "^TNX": "US 10y yield", "^N225": "Nikkei 225", "^STOXX50E": "Euro Stoxx 50", "^FTSE": "FTSE 100", "^HSI": "Hang Seng", "DX-Y.NYB": "US dollar index"}
CLASS = {"stocks": "Single stocks", "equity_etfs": "Equity ETFs", "bond_etfs": "Bond ETFs", "futures": "Futures", "ratios": "Ratio spreads", "index": "Indexes"}

# ── universe ──
S = MSL.load_universe()
ix = yf.download(list(INDEXES), start="2005-01-01", auto_adjust=True, progress=False)["Close"]; ix.index = pd.to_datetime(ix.index).tz_localize(None)
for t, nm in INDEXES.items():
    if t in ix and ix[t].notna().sum() > 600: S[t] = {"c": ix[t].dropna(), "g": "index", "label": nm}
last_fri = pd.Timestamp(date.today() - timedelta(days=(date.today().weekday() - 4) % 7))
WEEK = str(last_fri.date()); OUT = BASE / "reports" / f"Weekly_Extremes_{WEEK}.pdf"
if OUT.exists() and not a.force: print(f"weekly_extremes: {OUT.name} exists - skip (use --force)"); sys.exit(0)

def weekly(c):
    c = c[~c.index.duplicated()].sort_index(); w = c.groupby(c.index.to_period("W-FRI")).last(); w.index = w.index.end_time.normalize()
    return w
rows, suspects, events, n_eval = [], [], [], 0          # events: (class, side, week, fwd1 adj, fwd4 adj) for the group test
for t, x in S.items():
    c = x["c"].dropna()
    if len(c) < 600 or c.index[-1] < last_fri - pd.Timedelta(days=3): continue           # needs this week's close
    if x["g"] != "ratios" and x["g"] != "index":
        v1y = c.pct_change().tail(252).std() * math.sqrt(252)
        if v1y < .03: continue                                                            # cash-like
    w = weekly(c); r = w.pct_change().dropna()
    if len(r) < LOOK + 10 or r.index[-1] != last_fri: continue
    vals = r.values; n = len(vals); n_eval += 1
    # causal rank of every week against its own previous 100
    pct = np.full(n, np.nan)
    for i in range(LOOK, n):
        prev = vals[i - LOOK:i]; pct[i] = (prev < vals[i]).sum()                          # how many of the previous 100 it beat
    mean_w = np.nanmean(vals)
    for i in range(LOOK, n - 1):
        side = "top" if pct[i] >= HI else ("bottom" if pct[i] <= LO else None)
        if side:
            f1 = vals[i + 1] - mean_w if i + 1 < n else np.nan
            f4 = (np.prod(1 + vals[i + 1:i + 5]) - 1) - ((1 + mean_w) ** 4 - 1) if i + 4 < n else np.nan
            events.append((x["g"], side, str(r.index[i].date()), t, f1, f4))
    cur = vals[-1]; beat = int(pct[-1])
    if not (beat >= HI or beat <= LO): continue
    side = "top" if beat >= HI else "bottom"
    VOLX = ("^VIX", "^GVZ", "^OVX", "^MOVE", "^VXN", "^VVIX", "VXX", "UVXY", "VIXY", "VXZ")
    jump = (not any(v in t for v in VOLX)) and (c.tail(LOOK * 5).pct_change().abs() > .5).any()   # vol indexes really do jump 50% in a day
    roll = x["g"] == "futures" and abs(cur) > 4 * np.nanstd(vals[-LOOK - 1:-1]) and abs(cur) > .08
    prior = vals[-LOOK - 1:-1]
    z = (cur - prior.mean()) / prior.std() if prior.std() > 0 else np.nan
    # the name's own record after past extremes on the same side (causal), 1 and 4 weeks on, vs its own average week
    own = {}
    for h in FWD:
        evs, lst = [], -10 ** 9
        for i in range(LOOK, n - h):
            if ((pct[i] >= HI) if side == "top" else (pct[i] <= LO)) and i - lst >= h:
                evs.append(np.prod(1 + vals[i + 1:i + 1 + h]) - 1); lst = i
        base = [np.prod(1 + vals[i + 1:i + 1 + h]) - 1 for i in range(LOOK, n - h)]
        if evs:
            up = np.mean([e > 0 for e in evs]) * 100; bup = np.mean([b > 0 for b in base]) * 100
            own[h] = {"n": len(evs), "up": round(up, 1), "bup": round(bup, 1), "med": round(float(np.median(evs)) * 100, 2), "bmed": round(float(np.median(base)) * 100, 2)}
    rec = {"t": t, "label": x.get("label", t), "class": x["g"], "side": side, "ret": round(cur * 100, 2), "beat": beat, "z": round(float(z), 2) if not np.isnan(z) else None,
           "rank_note": ("best week in " + str(LOOK + 1) if beat == LOOK else "worst week in " + str(LOOK + 1) if beat == 0 else f"beat {beat} of the last {LOOK}"),
           "max_prior": round(float(prior.max()) * 100, 2), "min_prior": round(float(prior.min()) * 100, 2), "own": own, "fam": x.get("fam", "")}
    (suspects if (jump or roll) else rows).append(dict(rec, why=("a >50% one-day move in the window" if jump else "futures roll-sized week") if (jump or roll) else None))
if n_eval < 200:
    print(f"weekly_extremes: only {n_eval} instruments have a close for the week ending {WEEK} - data not in yet, not building"); sys.exit(0)
print(f"weekly_extremes: week ending {WEEK}: {len(rows)} extremes ({sum(r['side'] == 'top' for r in rows)} top, {sum(r['side'] == 'bottom' for r in rows)} bottom), {len(suspects)} data suspects")

# ── group test: does a top / bottom week fade? (drift-adjusted, one observation per calendar week per class) ──
E = pd.DataFrame(events, columns=["g", "side", "week", "t", "f1", "f4"]); cells = []
for g in CLASS:
    for side in ("top", "bottom"):
        sub = E[(E.g == g) & (E.side == side)]
        for h, col in ((1, "f1"), (4, "f4")):
            wk = sub.dropna(subset=[col]).groupby("week")[col].median()
            if len(wk) < 10: continue
            fade = (wk < 0) if side == "top" else (wk > 0); k = int(fade.sum())
            p = binomtest(k, len(wk), .5, alternative="greater").pvalue
            cells.append({"g": g, "side": side, "h": h, "weeks": len(wk), "fade": round(k / len(wk) * 100, 1), "p": p, "med": round(float(wk.median()) * 100, 2)})
ps = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); qm = 1.0
for r_, i in enumerate(ps, 1): cells[i]["qr"] = cells[i]["p"] * len(cells) / r_
for i in reversed(ps): qm = min(qm, cells[i]["qr"]); cells[i]["q"] = round(min(1, qm), 3)
for c in cells: c["verdict"] = ("FADE" if c["fade"] >= 55 and c["q"] <= .2 else "MOMENTUM" if c["fade"] <= 45 and binomtest(int(round((100 - c["fade"]) / 100 * c["weeks"])), c["weeks"], .5, alternative="greater").pvalue < .1 else "none")
json.dump({"week": WEEK, "look": LOOK, "rows": rows, "suspects": suspects, "group": cells, "n_universe": len(S)}, open(BASE / "backtest" / "weekly_extremes.json", "w", encoding="utf-8"), indent=1, default=str)

# ───────────────────────── PDF ─────────────────────────
def ch_board(side):
    rr = sorted([r for r in rows if r["side"] == side], key=lambda r: -r["ret"] if side == "top" else r["ret"])[:30]
    if not rr: return None
    f, ax = plt.subplots(figsize=(7.2, max(2.0, .18 * len(rr) + .6)))
    y = list(range(len(rr)))[::-1]; colmap = {"stocks": TEAL, "equity_etfs": GOLD, "bond_etfs": PLUM, "futures": RED, "ratios": SLATE, "index": INK}
    ax.barh(y, [r["ret"] for r in rr], color=[colmap.get(r["class"], MUTE) for r in rr])
    ax.set_yticks(y); ax.set_yticklabels([f'{r["t"]}' for r in rr], fontsize=7); ax.xaxis.set_major_formatter(PCT); ax.axvline(0, color=INK, lw=.6)
    for yy, r in zip(y, rr): ax.text(r["ret"], yy, f'  {r["beat"]}/100' if side == "top" else f'{r["beat"]}/100  ', va="center", ha="left" if r["ret"] >= 0 else "right", fontsize=6, color=MUTE)
    ax.set_title(("Top-5% weeks" if side == "top" else "Bottom-5% weeks") + " - this week's return (label = weeks of the last 100 it beat)", fontsize=8.5)
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=v, label=CLASS[k]) for k, v in colmap.items()], fontsize=6, ncol=6, loc="lower center", bbox_to_anchor=(.5, -.18 if len(rr) > 10 else -.35))
    return fig_img(f)
try:
    import flash; HELD = {}
    for h in flash.held_book(): HELD.setdefault(h["sym"], h["dir"])
except Exception as e:
    print(f"  held book unavailable: {e}"); HELD = {}
def held_of(t):
    if t in HELD: return f"held {HELD[t]}"
    legs = t.split("/") if "/" in t else []
    if len(legs) == 2 and all(l in HELD for l in legs) and HELD[legs[0]] != HELD[legs[1]]:   # the pair itself is on (one leg a lone hedge is not)
        return f"pair held {'long' if HELD[legs[0]] == 'long' else 'short'}"
    return ""
for r in rows: r["held"] = held_of(r["t"])
json.dump({"week": WEEK, "look": LOOK, "rows": rows, "suspects": suspects, "group": cells, "n_universe": len(S)}, open(BASE / "backtest" / "weekly_extremes.json", "w", encoding="utf-8"), indent=1, default=str)
def tbl(side):
    rr = sorted([r for r in rows if r["side"] == side], key=lambda r: (list(CLASS).index(r["class"]), -r["ret"] if side == "top" else r["ret"]))
    word = "tops" if side == "top" else "bottoms"
    t = [["Instrument", "Week", "Rank", "z", "Prior 100 weeks", f"After past {word}: 1w up", "4w up", "n"]]; hdr = []
    cur = None
    for r in rr:
        if r["class"] != cur:
            cur = r["class"]; hdr.append(len(t)); t.append([f'<b>{CLASS[cur]}</b>', "", "", "", "", "", "", ""])
        o = r["own"]; f = lambda h: (f'{o[h]["up"]:.0f}% <font color="{MUTE}">vs {o[h]["bup"]:.0f}</font>' if h in o else "—")
        nm = r["t"] + (f' <font size="6" color="{MUTE}">{r["label"][:22]}</font>' if r["label"] != r["t"] else "") + (f' <font size="6" color="{RED}"><b>{r["held"]}</b></font>' if r["held"] else "")
        rk = "best of 101" if r["beat"] == LOOK else "worst of 101" if r["beat"] == 0 else f'{r["beat"]}/100'
        t.append([nm, pc(r["ret"]), rk, "" if r["z"] is None else f'{r["z"]:+.1f}', f'{r["min_prior"]:+.1f} to {r["max_prior"]:+.1f}%', f(1), f(4), o.get(1, {}).get("n", "")])
    tb = table(t, [1.75, .62, .8, .45, 1.13, .95, .9, .4])
    from reportlab.platypus import TableStyle
    from reportlab.lib import colors
    tb.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)] +
                           [("BACKGROUND", (0, i), (-1, i), colors.HexColor("#e8eef1")) for i in hdr] + [("SPAN", (0, i), (-1, i)) for i in hdr]))
    return tb
doc = BaseDocTemplate(str(OUT), pagesize=letter, leftMargin=.75 * inch, rightMargin=.75 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch, title=f"Weekly Extremes - week ending {WEEK}", author="AlphaQuery Intelligence")
nt, nb = sum(r["side"] == "top" for r in rows), sum(r["side"] == "bottom" for r in rows)
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Weekly Extremes", f"Week ending {last_fri:%B %d, %Y}", "Every instrument whose week ranks in the top or bottom 5% of its last 100 weeks",
    [f"{len(S)} instruments scanned: single stocks, ETFs, bond ETFs, futures, ratio spreads, indexes", f"{nt} top-5% weeks · {nb} bottom-5% weeks · {len(suspects)} data suspects set aside",
     "With each name's own record after past extremes and a group test per asset class"],
    ["CONFIDENTIAL - internal research. Hypothetical tests on historical prices; not an offer or a recommendation to any outside party.",
     "An extreme week is a screen, not a trade: ideas still pass the house truth test, sizing band and exit rules before the desk."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=footer(f"Weekly Extremes · week ending {WEEK} · internal research"))])
cnt = pd.DataFrame(rows)
by = (cnt.groupby(["class", "side"]).size().unstack(fill_value=0) if len(cnt) else pd.DataFrame())
summ = [["Class", "Scanned", "Top-5% weeks", "Bottom-5% weeks"]] + [[CLASS[g], sum(1 for x in S.values() if x["g"] == g),
        int(by.loc[g, "top"]) if g in by.index and "top" in by.columns else 0, int(by.loc[g, "bottom"]) if g in by.index and "bottom" in by.columns else 0] for g in CLASS]
gc = [["Class · side", "+h", "Weeks", "Faded", "Median (drift-adj.)", "p", "BH q", "Read"]] + [[f'{CLASS[c["g"]]} · {"top week" if c["side"] == "top" else "bottom week"}', f'{c["h"]}w', c["weeks"],
       f'{c["fade"]:.0f}%', pc(c["med"], 2), f'{c["p"]:.3f}', f'{c["q"]:.2f}', f'<b>{c["verdict"]}</b>' if c["verdict"] != "none" else "no edge"] for c in cells]
E_ = [NextPageTemplate("body"), PageBreak(), Pp("THIS WEEK", "kick"), Pp(f"{nt + nb} extremes in the week ending {last_fri:%b %d}", "h1"),
      Pp(f"Each instrument's return for the week (last close vs the prior week's last close) ranked against its own previous {LOOK} weeks. "
         f"Shown: weeks that beat at least {HI} of them (top 5%) or no more than {LO} (bottom 5%). Ratio spreads are A/B (A relative to B); indexes are price levels (VIX and yields included as levels)."),
      table(summ, [2.4, 1.4, 1.6, 1.6])]
hl = [r for r in rows if r["held"]]
if hl:
    E_ += [Pp("In the book", "h2"), table([["Instrument", "Position", "Week", "Rank", "Own record after past extremes (1w · 4w up, vs normal)"]] +
           [[r["t"], r["held"], pc(r["ret"]), f'{r["beat"]}/100 · {"top" if r["side"] == "top" else "bottom"}',
             " · ".join(f'{h}w {r["own"][h]["up"]:.0f}% vs {r["own"][h]["bup"]:.0f}%' for h in FWD if h in r["own"]) or "—"] for r in hl], [1.5, 1.5, .7, 1.1, 2.2])]
for side in ("top", "bottom"):
    im = ch_board(side)
    if im: E_ += [Spacer(1, 6), im]
E_ += [PageBreak(), Pp("1 · THE LIST", "kick"), Pp("Top-5% weeks", "h1"), tbl("top"), PageBreak(), Pp("Bottom-5% weeks", "h1"), tbl("bottom"),
       Pp("Rank = how many of the previous 100 weeks this one beat. z = standard deviations from the prior 100 weeks' mean. Own record = after every past top (or bottom) "
          "week of this instrument, ranked the same causal way, the share of 1-week and 4-week returns that were positive vs its normal share, events spaced at least the horizon apart.", "s")]
if suspects:
    E_ += [Pp("Set aside - data suspects", "h2"), table([["Instrument", "Class", "Week", "Why"]] + [[s["t"], CLASS[s["class"]], pc(s["ret"]), s["why"]] for s in suspects], [1.6, 1.2, .9, 3.3])]
E_ += [PageBreak(), Pp("2 · DO EXTREME WEEKS FADE?", "kick"), Pp("The group test", "h1"),
       Pp("Pre-registered thesis (exhaustion): a top-5% week is followed by a below-normal week or month, a bottom-5% week by an above-normal one. Every past extreme of every "
          "instrument, ranked causally; each name's forward return minus its own average week (so trend and drift cannot fake a fade); one observation per calendar week "
          "(the median across the class that week); Benjamini-Hochberg across all cells. FADE needs 55%+ and q ≤ 0.20; MOMENTUM = 45% or less with p &lt; 0.10."),
       table(gc, [2.0, .4, .6, .55, 1.1, .55, .5, 1.1]),
       Pp("Read the list with this table: a class with no edge means the week is unusual, not predictive.", "s")]
doc.build(E_)
print("saved", OUT)
for c in cells: print(f'  {CLASS[c["g"]]:14} {c["side"]:6} {c["h"]}w weeks {c["weeks"]:4} fade {c["fade"]:5.1f}% med {c["med"]:+.2f}% p {c["p"]:.3f} q {c["q"]:.2f} {c["verdict"]}')
