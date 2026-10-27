"""fourday_charts.py -> reports/FourDay_Chartbook_<date>.pdf - the rolling 4-day return of a fixed list of index / factor / sector funds over the
last 25 years, one chart each, with the extreme readings marked (Brad 2026-10-19: "show the QQQ, SPY, IWM, MDY, RSP, QQQE, IWD, IWF, RUI, SMH, DRAM,
MTUM, VLUE, EWY, SPHB, XLP, XLE over the last 25 years on a rolling 4 day return chart (individually) for a lookbook that shows the extreme readings
on a % look"). Companion to fourday_lookbook.py (same signal: close / close 4 sessions earlier - 1; extremes = the fund's own top / bottom 3%).
Bands are the FULL-HISTORY 3rd / 97th percentiles (descriptive); today's rank is also shown CAUSALLY (vs history up to today only).
DRAM (Roundhill Memory ETF) only trades since 2026-04 -> its own chart is unranked; a 25-year proxy (equal-weight MU / WDC / STX, daily rebalanced) carries the history.
The forward line under each chart = the fund's OWN record after past extreme episodes (>= 10 sessions apart) - one fund, small samples, context not a signal.
   python fourday_charts.py
"""
import sys
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import matplotlib.pyplot as plt, matplotlib.dates as mdates
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Spacer
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
from pdf_kit import INK, MUTE, TEAL, GOLD, RED, SLATE, GREEN, PLUM, Pp, table, fig_img, footer, cover, pc

FUNDS = [("QQQ", "Nasdaq 100"), ("SPY", "S&P 500"), ("IWM", "Russell 2000"), ("MDY", "S&P MidCap 400"), ("RSP", "S&P 500 Equal Weight"),
         ("QQQE", "Nasdaq 100 Equal Weight"), ("IWD", "Russell 1000 Value"), ("IWF", "Russell 1000 Growth"), ("^RUI", "Russell 1000 (index)"),
         ("SMH", "Semiconductors"), ("DRAM", "Roundhill Memory ETF"), ("MEM3", "Memory proxy (MU/WDC/STX eq-wt)"), ("MTUM", "USA Momentum factor"),
         ("VLUE", "USA Value factor"), ("EWY", "South Korea"), ("SPHB", "S&P 500 High Beta"), ("XLP", "Consumer Staples"), ("XLE", "Energy")]
START, HI, LO, GAP, L4, MINN = "2001-01-01", 97, 3, 10, 4, 504
now = pd.Timestamp.now(); LAST = pd.Timestamp(np.busday_offset(np.datetime64(now.date()), 0 if (now.weekday() >= 5 or now.hour >= 16) else -1, roll="backward"))
tick = [t for t, _ in FUNDS if t != "MEM3"] + ["MU", "WDC", "STX"]
px = yf.download(tick, start="2000-06-01", auto_adjust=True, progress=False)["Close"]; px.index = pd.to_datetime(px.index).tz_localize(None); px = px[px.index <= LAST]
mem = px[["MU", "WDC", "STX"]].dropna(how="all"); mr = mem.pct_change().mean(axis=1, skipna=True).fillna(0); px["MEM3"] = (1 + mr).cumprod() * 100
def causal_rank(v):
    import bisect
    h, out = [], np.full(len(v), np.nan)
    for i, x in enumerate(v):
        if np.isnan(x): continue
        k = bisect.bisect_right(h, x); h.insert(k, x)
        if len(h) >= MINN: out[i] = k / len(h) * 100
    return out
def episodes(mask):
    out, last = [], -10 ** 9
    for i, m in enumerate(mask):
        if m:
            if i - last > GAP: out.append(i)
            last = i
    return out
R = []
for t, name in FUNDS:
    c = px[t].dropna(); c = c[c.index >= pd.Timestamp(START) - pd.Timedelta(days=10)]
    r4 = (c / c.shift(L4) - 1).dropna() * 100; r4 = r4[r4.index >= START]
    v = r4.values; cr = causal_rank(v); short = len(v) < MINN
    lo_t, hi_t = (np.nan, np.nan) if short else (np.percentile(v, LO), np.percentile(v, HI))
    rank_full = float((v < v[-1]).mean() * 100) if not short else np.nan
    rec = {"t": t, "name": name, "start": str(r4.index[0].date()), "n": len(v), "now": float(v[-1]), "asof": str(r4.index[-1].date()), "short": short,
           "lo": lo_t, "hi": hi_t, "rank": rank_full, "crank": float(cr[-1]) if not np.isnan(cr[-1]) else np.nan,
           "min": (float(v.min()), str(r4.index[int(v.argmin())].date())), "max": (float(v.max()), str(r4.index[int(v.argmax())].date())), "s": r4, "c": c}
    if not short:
        cc = c.reindex(r4.index).values; base = {}
        for side, mask in (("low", v <= lo_t), ("high", v >= hi_t)):
            ev = episodes(mask); rec[f"n_{side}"] = len(ev); st = {}
            for h in (5, 10):
                xs = [cc[i + h] / cc[i] - 1 for i in ev if i + h < len(cc)]
                b = np.mean((cc[h:] / cc[:-h] - 1) > 0)
                if xs: st[h] = (np.mean(np.array(xs) > 0) * 100, b * 100, len(xs), float(np.median(xs)) * 100)
            rec[f"fw_{side}"] = st
        last_lo = [i for i in episodes(v <= lo_t)]; last_hi = [i for i in episodes(v >= hi_t)]
        rec["last_lo"] = str(r4.index[last_lo[-1]].date()) if last_lo else "-"; rec["last_hi"] = str(r4.index[last_hi[-1]].date()) if last_hi else "-"
    R.append(rec)
    print(f"{t:6} {rec['start']} n{len(v):5} now {v[-1]:+6.2f}% " + ("(too short to rank)" if short else f"rank {rank_full:5.1f} (causal {rec['crank']:.1f}) bands {lo_t:+.2f}/{hi_t:+.2f}"))

def chart(r):
    s = r["s"]; f, ax = plt.subplots(figsize=(7.2, 2.35))
    ax.plot(s.index, s.values, color=SLATE, lw=.45)
    if not r["short"]:
        ax.axhline(r["hi"], color=RED, lw=.7, ls="--"); ax.axhline(r["lo"], color=GREEN, lw=.7, ls="--")
        hi_m, lo_m = s >= r["hi"], s <= r["lo"]
        ax.scatter(s.index[hi_m], s[hi_m], color=RED, s=3, zorder=3); ax.scatter(s.index[lo_m], s[lo_m], color=GREEN, s=3, zorder=3)
        def extreme_points(mask, low):                            # each EPISODE's own trough / peak (the run lasts until the next episode starts)
            ev = episodes(mask.values); out = []
            for a_, b_ in zip(ev, ev[1:] + [len(s)]):
                seg = s.values[a_:b_]; out.append(a_ + int(np.argmin(seg) if low else np.argmax(seg)))
            out.sort(key=lambda j: s.values[j] if low else -s.values[j]); keep = []
            for j in out:                                         # the 3 most extreme, ~9 months apart so labels don't pile up
                if all(abs((s.index[j] - s.index[k]).days) > 270 for k in keep): keep.append(j)
                if len(keep) == 3: break
            return keep
        for low, pts in ((True, extreme_points(lo_m, True)), (False, extreme_points(hi_m, False))):
            for j in pts:
                ax.annotate(f"{s.values[j]:+.1f}%  {s.index[j]:%b %Y}", (s.index[j], s.values[j]), fontsize=5.6, color=INK, ha="left",
                            va="top" if low else "bottom", xytext=(3, -2 if low else 2), textcoords="offset points")
    ax.scatter([s.index[-1]], [s.values[-1]], color=GOLD, s=26, zorder=5, edgecolor=INK, lw=.5)
    ax.axhline(0, color=MUTE, lw=.4)
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda y, _: f"{y:+.0f}%")); ax.tick_params(labelsize=6.5)
    ax.xaxis.set_major_locator(mdates.YearLocator(2 if len(s) > 3000 else 1) if len(s) > 400 else mdates.MonthLocator()); ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y" if len(s) > 400 else "%b"))
    ax.set_xlim(s.index[0], s.index[-1] + pd.Timedelta(days=60 if len(s) > 400 else 5))
    ax.set_title(f"rolling 4-day return since {r['start'][:4]}" + ("" if r["short"] else " · dashed = its own 3rd / 97th percentile · red/green = beyond them"), fontsize=7.5, color=MUTE)
    return fig_img(f)
def ordn(x):
    n = int(round(x)); return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
def line(r):
    if r["short"]:
        return (f"Today {r['now']:+.2f}% ({r['asof']}). Only {r['n']} sessions of history - too short to rank (house minimum {MINN}); read the memory proxy below for context. "
                f"Range so far {r['min'][0]:+.1f}% ({r['min'][1]}) to {r['max'][0]:+.1f}% ({r['max'][1]}).")
    def fw(side):
        st = r[f"fw_{side}"]
        return " · ".join(f"+{h}d up {st[h][0]:.0f}% vs {st[h][1]:.0f}% normal (n{st[h][2]}, med {st[h][3]:+.1f}%)" for h in (5, 10) if h in st) or "—"
    zone = "BOTTOM 3%" if r["rank"] <= LO else ("TOP 3%" if r["rank"] >= HI else "")
    return (f"<b>Today {r['now']:+.2f}%</b> ({r['asof']}) = {ordn(r['rank'])} percentile of its history"
            + (f" <font color=\"{GREEN if r['rank'] <= LO else RED}\"><b>· {zone}</b></font>" if zone else "")
            + f". Bands: bottom 3% ≤ {r['lo']:+.2f}%, top 3% ≥ {r['hi']:+.2f}%. Extremes: worst {r['min'][0]:+.1f}% ({r['min'][1]}), best {r['max'][0]:+.1f}% ({r['max'][1]}); "
            f"{r['n_low']} washout / {r['n_high']} stretch episodes (last {r['last_lo']} / {r['last_hi']}).<br/>"
            f"<font color=\"{MUTE}\">After its washouts: {fw('low')}. After its stretches: {fw('high')}.</font>")

OUT = BASE / "reports" / f"FourDay_Chartbook_{date.today()}.pdf"
doc = BaseDocTemplate(str(OUT), pagesize=letter, leftMargin=.65 * inch, rightMargin=.65 * inch, topMargin=.65 * inch, bottomMargin=.8 * inch, title="Four-Day Return Chartbook", author="AlphaQuery Intelligence")
asof = max(r["asof"] for r in R); inz = [r for r in R if not r["short"] and (r["rank"] <= LO or r["rank"] >= HI)]
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Four-Day Return Chartbook", f"As of the {pd.Timestamp(asof):%B %d, %Y} close", "Index, factor and sector funds - 25 years of rolling 4-day returns, extremes marked",
    [f"{len(FUNDS)} charts: QQQ SPY IWM MDY RSP QQQE IWD IWF RUI SMH DRAM (+ memory proxy) MTUM VLUE EWY SPHB XLP XLE",
     f"{len(inz)} in their own top or bottom 3% today: " + (", ".join(r["t"].replace("^", "") for r in inz) or "none"),
     "Extreme = the fund's own top / bottom 3% of 4-day returns since 2001 (or its inception)"],
    ["CONFIDENTIAL - internal research. Historical prices; not an offer or a recommendation to any outside party.",
     "Companion to the Four-Day Extremes Lookbook (group-tested signal); single-fund records here are context, not a trade signal."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=footer(f"Four-Day Return Chartbook · {asof} close · internal research"))])
rows = [["Fund", "Since", "Today (4-day)", "Rank (pct)", "Bottom 3% ≤", "Top 3% ≥", "Worst ever", "Best ever"]]
for r in sorted(R, key=lambda r: (r["short"], r["rank"] if not r["short"] else 0)):
    col = GREEN if (not r["short"] and r["rank"] <= LO) else RED if (not r["short"] and r["rank"] >= HI) else INK
    rows.append([f'<b>{r["t"].replace("^", "")}</b> <font size="6" color="{MUTE}">{r["name"][:30].replace("&", "&amp;")}</font>', r["start"][:4], f'<font color="{col}"><b>{r["now"]:+.2f}%</b></font>',
                 "—" if r["short"] else f'{r["rank"]:.0f}', "—" if r["short"] else f'{r["lo"]:+.2f}%', "—" if r["short"] else f'{r["hi"]:+.2f}%',
                 f'{r["min"][0]:+.1f}% <font size="6" color="{MUTE}">{r["min"][1][:7]}</font>', f'{r["max"][0]:+.1f}% <font size="6" color="{MUTE}">{r["max"][1][:7]}</font>'])
E = [NextPageTemplate("body"), PageBreak(), Pp("TODAY", "kick"), Pp("Where every fund's 4-day return sits", "h1"),
     Pp("Rolling 4-day return = close against the close four sessions earlier. Rank = the share of the fund's own history below today's reading. Green = bottom 3% (washed out), red = top 3% (stretched). Sorted from most washed out to most stretched."),
     table(rows, [2.15, .5, .85, .65, .8, .75, .95, .95]),
     Pp("Group evidence from the Four-Day Extremes Lookbook (all products, placebo-checked): washed-out equity ETFs have beaten their normal drift 58-63% of the time over 5-21 "
        "sessions; washed-out indexes 56-69%; stretched indexes faded 57% at +5 days. Shorting a bounce works for single stocks only, not for funds like these.", "s"),
     PageBreak()]
for i, r in enumerate(R):
    E += [KeepTogether([Pp(f'{r["t"].replace("^", "")} · {r["name"]}'.replace("&", "&amp;"), "h2"), chart(r), Pp(line(r), "s"), Spacer(1, 6)])]
doc.build(E)
print("saved", OUT)
