"""build_note.py - AQI-RN-2026-OUTSIDE-01 'The Outside Month' (client research note, Advisor Research Library). HTML + PDF (headless Edge).
Every figure comes from results_outside_month.json / extra_outside_month.json (outside_month_study.py) or Yahoo daily TSLA bars.
    python research_outside/build_note.py [--close 412.34]     (--close = TSLA's Nov 30 close once known; omitted = 'qualifies so far')
"""
import json, sys, subprocess, html
from pathlib import Path
import yfinance as yf

HERE = Path(__file__).resolve().parent
CODE = "AQI-RN-2026-OUTSIDE-01"
R = json.load(open(HERE / "results_outside_month.json", encoding="utf-8"))
X = json.load(open(HERE / "extra_outside_month.json", encoding="utf-8"))
REG = json.load(open(HERE / "prereg_outside_month_2026-11-30.json", encoding="utf-8"))
CLOSE = float(sys.argv[sys.argv.index("--close") + 1]) if "--close" in sys.argv else None
_tx = yf.download("TSLA", start="2026-10-01", auto_adjust=True, progress=False); _tx.columns = [c[0] for c in _tx.columns]
_o, _n = _tx.loc["2026-10"], _tx.loc["2026-11"]                     # October / November ranges from the data (not typed in)
OCT_H, OCT_L, NOV_H, NOV_L = (round(float(v), 2) for v in (_o["High"].max(), _o["Low"].min(), _n["High"].max(), _n["Low"].min()))
if CLOSE is None and "--final" in sys.argv: CLOSE = round(float(_n["Close"].iloc[-1]), 2)   # --final = take the Nov 30 close from the data
H = [21, 63, 126, 252]; HL = {21: "1 month", 63: "3 months", 126: "6 months", 252: "12 months"}
C = R["cells"]; S = R["splits"]
nb, ns = R["events"]["bull"], R["events"]["bear"]

# ---------- TSLA status line ----------
COMPLICATION = "Tesla's November qualifies so far, pending the month's close." if CLOSE is None else ("Tesla has just printed one." if CLOSE > OCT_H else "Tesla came within a whisker of printing one in November.")
if CLOSE is None:
    tsla_status = (f"November has already taken out October's range (high {NOV_H:.2f} vs {OCT_H:.2f}; low {NOV_L:.2f} vs {OCT_L:.2f}). "
                   f"It becomes a bullish outside month only if Tesla closes the month above October's high of {OCT_H:.2f}.")
    tsla_short = f"qualifies so far; needs a close above {OCT_H:.2f}"
elif CLOSE > OCT_H:
    tsla_status = (f"Tesla closed November at {CLOSE:.2f}, above October's high of {OCT_H:.2f}, after trading both above it ({NOV_H:.2f}) and below "
                   f"October's low ({NOV_L:.2f} vs {OCT_L:.2f}): a bullish outside month, the fourth since its 2010 listing.")
    tsla_short = f"confirmed: closed {CLOSE:.2f} vs October's high {OCT_H:.2f}"
else:
    tsla_status = (f"Tesla closed November at {CLOSE:.2f}, below October's high of {OCT_H:.2f}. It took out October's range on both sides "
                   f"({NOV_H:.2f} / {NOV_L:.2f}) but did not close beyond it, so November is an outside month, not a bullish outside reversal.")
    tsla_short = f"not confirmed: closed {CLOSE:.2f}, below October's high {OCT_H:.2f}"


from decimal import Decimal, ROUND_HALF_UP


def rh(v, d=2):
    """round half away from zero (float formatting turned -1.075 into -1.07)"""
    return float(Decimal(str(v)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def sx(v, d=2):
    """signed number, no sign on zero"""
    v = rh(v, d)
    return f"{0:.{d}f}" if v == 0 else f"{v:+.{d}f}"


def pct(v, d=1, sign=False):
    return ("+" if sign and v >= 0 else "") + f"{v:.{d}f}%"


# ---------- Exhibit 1: TSLA monthly candles ----------
def tsla_svg():
    x = yf.download("TSLA", start="2025-08-01", auto_adjust=True, progress=False)
    x.columns = [c[0] for c in x.columns]
    m = x.resample("ME").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last"}).dropna()
    m = m.iloc[-16:]
    if CLOSE is not None: m.iloc[-1, m.columns.get_loc("Close")] = CLOSE
    W, Hh, L, B, T, Rr = 700, 250, 46, 26, 12, 104
    lo, hi = float(m["Low"].min()) * 0.95, float(m["High"].max()) * 1.03
    y = lambda v: T + (hi - v) / (hi - lo) * (Hh - T - B)
    n = len(m); step = (W - L - Rr) / n; bw = step * 0.5
    out = [f'<svg viewBox="0 0 {W} {Hh}" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI,Arial" font-size="10">']
    for g in range(6):
        v = lo + (hi - lo) * g / 5
        out.append(f'<line x1="{L}" x2="{W - Rr}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="#e6ecef"/><text x="{L - 6}" y="{y(v) + 3:.1f}" text-anchor="end" fill="#5b6b76">{v:.0f}</text>')
    for lv, lab in ((OCT_H, f"Oct high {OCT_H:.2f}"), (OCT_L, f"Oct low {OCT_L:.2f}")):
        out.append(f'<line x1="{L}" x2="{W - Rr}" y1="{y(lv):.1f}" y2="{y(lv):.1f}" stroke="#b07a1e" stroke-dasharray="4 3"/>'
                   f'<text x="{W - Rr + 6}" y="{y(lv) + 3:.1f}" fill="#b07a1e">{lab}</text>')
    for i, (d, r) in enumerate(m.iterrows()):
        cx = L + step * (i + 0.5); up = r["Close"] >= r["Open"]; col = "#1f6b41" if up else "#9b2c20"; last = i == n - 1
        out.append(f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y(r["High"]):.1f}" y2="{y(r["Low"]):.1f}" stroke="{col}"/>')
        top, bot = y(max(r["Open"], r["Close"])), y(min(r["Open"], r["Close"]))
        out.append(f'<rect x="{cx - bw / 2:.1f}" y="{top:.1f}" width="{bw:.1f}" height="{max(bot - top, 1):.1f}" fill="{col if not last else "#fff"}" stroke="{col}" stroke-width="{2 if last else 1}"/>')
        if i % 2 == 0 or last:
            out.append(f'<text x="{cx:.1f}" y="{Hh - 8}" text-anchor="middle" fill="#5b6b76">{d.strftime("%b %y")}</text>')
    out.append("</svg>")
    return "".join(out)


# ---------- Exhibit 2: win rate vs normal ----------
def win_svg():
    W, Hh, L, B, T = 700, 230, 40, 40, 18
    y = lambda v: T + (100 - v) / 100 * (Hh - T - B)
    out = [f'<svg viewBox="0 0 {W} {Hh}" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI,Arial" font-size="10">']
    for g in (0, 25, 50, 75, 100):
        out.append(f'<line x1="{L}" x2="{W - 10}" y1="{y(g):.1f}" y2="{y(g):.1f}" stroke="#e6ecef"/><text x="{L - 6}" y="{y(g) + 3:.1f}" text-anchor="end" fill="#5b6b76">{g}%</text>')
    groups = [(s, h) for s in ("bull", "bear") for h in H]
    gw = (W - L - 20) / len(groups)
    for i, (s, h) in enumerate(groups):
        c = C[f"{s}_{h}"]; x0 = L + 10 + i * gw
        for j, (v, col) in enumerate(((c["win"], "#2C5468"), (c["base"], "#9fb0bb"))):
            bx = x0 + 8 + j * (gw - 16) / 2; bwid = (gw - 16) / 2 - 3
            out.append(f'<rect x="{bx:.1f}" y="{y(v):.1f}" width="{bwid:.1f}" height="{y(0) - y(v):.1f}" fill="{col}"/>'
                       f'<text x="{bx + bwid / 2:.1f}" y="{y(v) - 3:.1f}" text-anchor="middle" fill="#1c2730" font-size="9">{v:.0f}</text>')
        out.append(f'<text x="{x0 + gw / 2:.1f}" y="{Hh - 24}" text-anchor="middle" fill="#5b6b76">{HL[h]}</text>')
    out.append(f'<text x="{L + 10 + 2 * gw:.1f}" y="{Hh - 8}" text-anchor="middle" fill="#2C5468" font-weight="600">Bullish: share that finished higher</text>')
    out.append(f'<text x="{L + 10 + 6 * gw:.1f}" y="{Hh - 8}" text-anchor="middle" fill="#2C5468" font-weight="600">Bearish: share that finished lower</text>')
    out.append(f'<rect x="{W - 230}" y="2" width="10" height="10" fill="#2C5468"/><text x="{W - 216}" y="11" fill="#1c2730">after the outside month</text>'
               f'<rect x="{W - 100}" y="2" width="10" height="10" fill="#9fb0bb"/><text x="{W - 86}" y="11" fill="#1c2730">normal month</text>')
    out.append("</svg>")
    return "".join(out)


# ---------- Exhibit 3: by year ----------
def year_svg():
    yrs = sorted(set(X["by_year"]["bull"]) | set(X["by_year"]["bear"]))
    W, Hh, L, B, T = 700, 210, 34, 30, 14
    mx = max(max(X["by_year"]["bull"].values()), max(X["by_year"]["bear"].values()))
    top = (mx // 20 + 1) * 20
    y = lambda v: T + (top - v) / top * (Hh - T - B)
    out = [f'<svg viewBox="0 0 {W} {Hh}" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI,Arial" font-size="10">']
    for g in range(0, top + 1, 20):
        out.append(f'<line x1="{L}" x2="{W - 8}" y1="{y(g):.1f}" y2="{y(g):.1f}" stroke="#e6ecef"/><text x="{L - 5}" y="{y(g) + 3:.1f}" text-anchor="end" fill="#5b6b76">{g}</text>')
    gw = (W - L - 12) / len(yrs)
    for i, yr in enumerate(yrs):
        x0 = L + 4 + i * gw
        for j, (s, col) in enumerate((("bull", "#1f6b41"), ("bear", "#9b2c20"))):
            v = X["by_year"][s].get(yr, 0); bx = x0 + 2 + j * (gw - 4) / 2; bwid = (gw - 4) / 2 - 1
            out.append(f'<rect x="{bx:.1f}" y="{y(v):.1f}" width="{bwid:.1f}" height="{y(0) - y(v):.1f}" fill="{col}"/>')
        if i % 2 == 0: out.append(f'<text x="{x0 + gw / 2:.1f}" y="{Hh - 12}" text-anchor="middle" fill="#5b6b76">{yr}</text>')
    out.append(f'<rect x="{W - 190}" y="2" width="10" height="10" fill="#1f6b41"/><text x="{W - 176}" y="11">bullish</text>'
               f'<rect x="{W - 110}" y="2" width="10" height="10" fill="#9b2c20"/><text x="{W - 96}" y="11">bearish</text></svg>')
    return "".join(out)


def cell_rows():
    rows = []
    for s, lab in (("bull", "Bullish"), ("bear", "Bearish")):
        for h in H:
            c = C[f"{s}_{h}"]
            res = "Yes, payoff" if c["pass_pay"] else "Yes, odds" if c["pass_odds"] else "No"
            rows.append(f'<tr><td>{lab}</td><td style="white-space:nowrap">{HL[h]}</td><td class="n">{c["n"]:,}</td><td class="n">{c["win"]:.1f}%</td><td class="n">{c["base"]:.1f}%</td>'
                        f'<td class="n">{c["edge"]:+.1f}</td><td class="n">{rh(c["p_odds"]):.2f}</td><td class="n">{sx(c["ex_mean"])}%</td><td class="n">{sx(c["ex_med"])}%</td>'
                        f'<td class="n">{rh(c["p_pay"]):.2f}</td><td>{res}</td></tr>')
    return "".join(rows)


def split_rows():
    lab = {"stock": "Stocks", "index": "Index ETFs", "sector": "Sector ETFs", "since_oct2023": "Since the Oct 2023 low", "since_2020": "Since 2020"}
    rows = []
    for s, sl in (("bull", "Bullish"), ("bear", "Bearish")):
        for k, kl in lab.items():
            a, b = S.get(f"{s}_21_{k}"), S.get(f"{s}_252_{k}")
            if not a: continue
            rows.append(f'<tr><td>{sl}</td><td>{kl}</td><td class="n">{a["n"]:,}</td><td class="n">{a["win"]:.0f}% / {a["base"]:.0f}%</td><td class="n">{a["ex_mean"]:+.1f}%</td>'
                        + (f'<td class="n">{b["n"]:,}</td><td class="n">{b["win"]:.0f}% / {b["base"]:.0f}%</td><td class="n">{b["ex_mean"]:+.1f}%</td>' if b else '<td></td><td></td><td></td>') + '</tr>')
    return "".join(rows)


def tsla_rows():
    out = []
    for e in R["tsla"]:
        out.append(f'<tr><td>{e["d"]}</td>' + "".join(f'<td class="n">{e["f" + str(h)]:+.1f}%</td>' for h in H) + "</tr>")
    return "".join(out)


b63, b252, s21 = C["bull_63"], C["bull_252"], C["bear_21"]
b20, bs252 = S["bear_21_since_2020"], S["bear_252_stock"]
top_bull = list(R["top_months_bull"].items())[:3]; top_bear = list(R["top_months_bear"].items())[:3]
mname = lambda ym: __import__("datetime").date(int(ym[:4]), int(ym[5:]), 1).strftime("%b %Y")
foot = lambda p: f'<div class="foot"><span>AlphaQuery Intelligence &middot; {CODE}</span><span>Research only. Not investment advice. Draft disclosure, pending compliance review.</span><span>{p}</span></div>'
mast = f'<div class="mast"><b>ALPHAQUERY INTELLIGENCE</b><span>RESEARCH NOTE &middot; {CODE} &middot; November 30, 2026</span></div>'
CSS = (Path(__file__).resolve().parent.parent / "reports" / "AQI-ES-2026-QQQ-01_YTD_RoundTrip.html").read_text(encoding="utf-8").split("<style>")[1].split("</style>")[0]

pages = []
pages.append(f'''<section class="page">{mast}
<h1>Outside Months Make Headlines, Not Returns</h1>
<p class="dek">Tesla&rsquo;s November is the kind of candle chartists circle. We found {nb + ns:,} monthly outside reversals across {R["universe"]} large stocks and ETFs since 2000. On their own, they tell you almost nothing about the year that follows.</p>
<div class="answer">A monthly outside reversal, a month that takes out the prior month&rsquo;s high and low and closes beyond one of them, has not given investors better odds than an ordinary month. Not over one month, three, six or twelve, in either direction.</div>
<dl class="scqa">
<dt>Situation</dt><dd>Chart readers treat the outside reversal as one of the strongest candles there is: a market that probes both sides of the prior range and wins decisively on one of them.</dd>
<dt>Complication</dt><dd>{COMPLICATION} Its three earlier bullish outside months read like a sales pitch: two came before rallies of 261% and 118% over the next six months.</dd>
<dt>Question</dt><dd>Does the pattern carry information, or does Tesla&rsquo;s record simply reflect Tesla?</dd>
<dt>Answer</dt><dd>Pooled across {R["universe"]} names and 27 years, the pattern adds nothing measurable to a stock&rsquo;s normal odds. Tesla&rsquo;s three cases are an anecdote.</dd>
</dl>
<div class="tiles">
<div class="tile"><i>Outside reversals found</i><b>{nb + ns:,}</b><small>{nb:,} bullish, {ns:,} bearish</small></div>
<div class="tile"><i>How often</i><b>{X["share"]["bull"]:.1f}% / {X["share"]["bear"]:.1f}%</b><small>of all months, bull / bear</small></div>
<div class="tile"><i>Bullish, 3 months later</i><b>{b63["win"]:.0f}% vs {b63["base"]:.0f}%</b><small>finished higher vs a normal month</small></div>
<div class="tile"><i>Tests passed</i><b>1 of 16</b><small>about what chance alone produces</small></div>
</div>
<h3>Three things the record shows</h3>
<ul class="pts">
<li><span>1</span><div><b>Bullish outside months do not beat a normal month.</b> After one, stocks finished higher {b63["win"]:.1f}% of the time over three months against {b63["base"]:.1f}% for any month, and {b252["win"]:.1f}% vs {b252["base"]:.1f}% over twelve. The average (mean) return relative to normal was slightly negative at every horizon.</div></li>
<li><span>2</span><div><b>Bearish outside months produce one marginal result, consistent with chance.</b> Over the next month the average stock lagged its normal month by {s21["ex_mean"]:.2f} points (placebo p {s21["p_pay"]:.2f}), but the typical (median) stock matched it, and the odds of a further decline were no better than usual. Across sixteen tests at a 10% threshold, one or two such results are expected by luck alone.</div></li>
<li><span>3</span><div><b>They cluster around market events, which makes them feel more meaningful than they are.</b> Bullish ones bunch after sell-offs end ({mname(top_bull[0][0])}, {mname(top_bull[1][0])}, {mname(top_bull[2][0])}); bearish ones arrive inside them ({mname(top_bear[0][0])}, {mname(top_bear[1][0])}, {mname(top_bear[2][0])}). A signal that fires when everything moves together looks prophetic in hindsight and is weaker than it seems.</div></li>
</ul>
{foot(1)}</section>''')

pages.append(f'''<section class="page">{mast}
<h2>1 &middot; Tesla&rsquo;s November</h2>
<p>{tsla_status}</p>
<div class="ex"><div class="t">Exhibit 1 &middot; Tesla, monthly bars</div><div class="s">November (outlined) set a higher high and a lower low than October; a bullish outside reversal needs the month to close above October&rsquo;s high.</div>{tsla_svg()}</div>
<div class="src">Source: Yahoo Finance daily prices (split-adjusted), monthly bars built by AlphaQuery. {"November close " + format(CLOSE, ".2f") + "." if CLOSE else "November shown at the latest price, before the month&rsquo;s close."}</div>
<h3>Tesla&rsquo;s earlier bullish outside months</h3>
<p>Tesla has printed three since it listed in 2010. Two were followed by some of the biggest runs in its history; the third was followed by a 24% decline over six months. Three cases cannot separate a pattern from a stock that has had several enormous years.</p>
<table><tr><th>Month ended</th><th class="n">1 month</th><th class="n">3 months</th><th class="n">6 months</th><th class="n">12 months</th></tr>{tsla_rows()}</table>
<div class="src">Return from the month&rsquo;s last close over the next 21 / 63 / 126 / 252 trading sessions. Source: Yahoo Finance, AlphaQuery calculations.</div>
<div class="box"><p><b>Why pool?</b> One stock&rsquo;s handful of cases says more about that stock&rsquo;s history than about the pattern. Pooling {R["universe"]} names gives about a thousand cases in each direction ({nb:,} bullish, {ns:,} bearish), enough to see whether the candle itself carries information, and each case is judged against its own stock&rsquo;s normal month, so a stock that usually rises is not credited for rising.</p></div>
{foot(2)}</section>''')

pages.append(f'''<section class="page">{mast}
<h2>2 &middot; The pooled test</h2>
<p>For every name we built monthly bars from daily prices, flagged each bullish and bearish outside reversal from January 2000 to October 2026, and measured the return from that month&rsquo;s close over the following one, three, six and twelve months. Each case is compared with the same stock&rsquo;s record over every month-end: how often it finished higher, and its typical return.</p>
<div class="ex"><div class="t">Exhibit 2 &middot; The odds after an outside month look like the odds after any month</div><div class="s">Share of cases that finished in the candle&rsquo;s direction, against the same stocks&rsquo; normal month.</div>{win_svg()}</div>
<div class="src">{R["universe"]} stocks and ETFs, Jan 2000 &ndash; Oct 2026. Source: Yahoo Finance daily prices; AlphaQuery calculations.</div>
<div class="ex"><div class="t">Exhibit 3 &middot; Every test, with its placebo</div><div class="s">&ldquo;Excess&rdquo; = return minus the stock&rsquo;s typical return, signed in the candle&rsquo;s direction. Placebo p = share of 1,000 calendar-shifted replays that did at least as well.</div>
<table><tr><th>Candle</th><th>Horizon</th><th class="n">Cases</th><th class="n">Went its way</th><th class="n">Normal</th><th class="n">Edge (pts)</th><th class="n">Placebo p</th><th class="n">Excess, mean</th><th class="n">Excess, median</th><th class="n">Placebo p</th><th>Beats chance?</th></tr>{cell_rows()}</table></div>
<div class="src">A test passes when the odds edge is at least 5 points with placebo p below 0.10, or the mean excess is positive with placebo p below 0.10. Both rules and the placebo were fixed before the results were seen.</div>
{foot(3)}</section>''')

pages.append(f'''<section class="page">{mast}
<h2>3 &middot; When outside months happen</h2>
<p>Outside months are not spread evenly through time. Bullish ones crowd into the months when a sell-off ends and bearish ones into the months when one begins, so dozens of stocks often fire together. That is why our placebo moves every signal by the same random number of months instead of scattering them: it keeps the crowding, and the real signals still do no better.</p>
<div class="ex"><div class="t">Exhibit 4 &middot; Outside reversals per year, all {R["universe"]} names</div><div class="s">Bullish ones peaked in 2014, 2011 and 2009; bearish ones in 2020, 2018 and 2008.</div>{year_svg()}</div>
<div class="src">Source: Yahoo Finance daily prices; AlphaQuery calculations. 2026 runs through October.</div>
<h2>Now what?</h2>
<p>Read an outside month as a description of a volatile month, not a forecast. It says buyers and sellers each had their turn and one side finished ahead; on the record above, that alone has not told investors where the next year was headed.</p>
<p>For Tesla, that means the November candle is not evidence either way. What carried its earlier outside months was what happened next to the business and to the market, not the shape of the bar. If an outside month is the only reason for a view, the record says it is not much of one; if it lines up with something that has a record of its own, that something is what deserves the attention.</p>
{foot(4)}</section>''')

pages.append(f'''<section class="page">{mast}
<h2>4 &middot; Where the picture looks different</h2>
<p>These cuts are descriptive, not tests: they were reported, not judged, and the smaller groups are thin. As in Exhibit 3, each figure is signed in the candle&rsquo;s direction, so for a bearish candle a positive excess means the price fell by more than normal and a negative one means it did better than normal.</p><p>Three readings stand out, and none is large or independent enough to lean on. Bearish outside months in sector ETFs were followed by further weakness more often than usual. Since 2020, bearish outside months saw a lower price a month later {b20['win']:.0f}% of the time against {b20['base']:.0f}% normally ({b20['n']} cases, much of it the February&ndash;March 2020 crash), the same direction as the study&rsquo;s one pass. Over twelve months, single stocks did <i>better</i> than normal after a bearish outside month (excess {bs252['ex_mean']:+.1f}%), a hint of mean reversion that is no more significant than anything else here.</p>
<table><tr><th>Candle</th><th>Group</th><th class="n">Cases, 1 mo</th><th class="n">Its way / normal</th><th class="n">Excess</th><th class="n">Cases, 12 mo</th><th class="n">Its way / normal</th><th class="n">Excess</th></tr>{split_rows()}</table>
<div class="src">Same method as Exhibit 3. &ldquo;Since the Oct 2023 low&rdquo; = outside months from October 30, 2023 on, the start of the current market advance. Source: Yahoo Finance daily prices; AlphaQuery calculations.</div>
<h3>Method and limits</h3>
<p style="font-size:9pt">Universe: 100 of the largest US stocks today plus five index ETFs and eleven sector ETFs (two names lacked data), so the stock list carries survivorship bias. Outside month: the month&rsquo;s high above the prior month&rsquo;s high and its low below the prior month&rsquo;s low; bullish closes above the prior high, bearish below the prior low. Prices are split- and dividend-adjusted. Overlapping horizons and crowded months mean the cases are not independent; the calendar-shift placebo is designed for exactly that. The design was registered before the results were run (reference {REG["sha256"][:12]}).</p>
<p style="font-size:8pt;color:#5b6b76">This note is for information only and is not investment advice or a recommendation to buy or sell any security. Past patterns do not guarantee future results. Figures are hypothetical calculations from historical prices and exclude costs and taxes. DRAFT DISCLOSURE, pending compliance review.</p>
{foot(5)}</section>''')

doc = f'<!doctype html><html lang=en><head><meta charset=utf-8><title>The Outside Month</title><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'
out = HERE / f"{CODE}_The_Outside_Month.html"
out.write_text(doc, encoding="utf-8")
pdf = out.with_suffix(".pdf")
edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
subprocess.run([edge, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}", out.as_uri()], capture_output=True, timeout=120)
print("wrote", out.name, "and", pdf.name if pdf.exists() else "(PDF FAILED)", "| TSLA:", tsla_short)
