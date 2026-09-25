"""
Alpha Query Research — landing / home page (the front door)
==========================================================
A categorized card grid of every study and live tool, generated from a registry.
Static (no market data) — reuses the shared chrome/nav helpers.
Outputs: web/research.html
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)
import pandas as pd

WEB = Path(__file__).parent / "web"
WEB.mkdir(exist_ok=True)

# ── registry: (title, blurb, color, [cards]) per pillar ──────────────────────
SECTIONS = [
 ("Portfolio", "Production is where committed capital lives; the Model Book is the funnel of signals and modeling into it", "#1E7B3F", [
    dict(f="production.html", t="🟢 Production — the live book",
         h="Where we make our living. Only trades committed to with real capital appear here — the exact live-mark + Take-It take/cut card flow, with a bold money-book header (positions, avg P&amp;L, committed exposure). Everything else on the platform is modeling, signals, or waiting to go live. Promote a trade with <code>python promote.py &lt;id&gt;</code>.",
         badges=[("LIVE","#0d3b1e"),("REAL CAPITAL","#B22222")]),
    dict(f="prod_pnl.html", t="💵 Production P&amp;L — the equity curve",
         h="The live money book's cumulative dollar P&amp;L, marked every build off a $500k capital base and running from each position's entry. Per-position contribution, best/worst day, max drawdown. Options are proxied off the underlying (flagged); closed positions fold into realized as they exit.",
         badges=[("$ P&L","#0d3b1e"),("DAILY","#B26A00")]),
    dict(f="thesis.html", t="◆ First Principles — the TEF thesis",
         h="Naming is not understanding. The intellectual-honesty core beneath the whole model, through Feynman's lens — you can name why a stock moved ('momentum', 'mean reversion') and still know nothing about whether it repeats. Real edge means saying why from the mechanism up and naming what would break it. Includes the free BBC Feynman film.",
         badges=[("THESIS","#B26A00"),("TEF","#5A7302")]),
    dict(f="the_board.html", t="◎ The Board — Extremes Command",
         h="One landing page that unions every extreme reading the scanners emit — Trigger Portal, Large Movers, High/Low Breaks and 65d Touch — de-duped to one line per instrument (rewarding multi-scanner confluence), scored by STORM, gated by the TEF thesis, and sorted into buckets. Bucket 1 = high-conviction, thesis-cleared; momentum earns a seat only when its own study clears win ≥60% &amp; n ≥8 (the Soybean rule).",
         badges=[("COMMAND","#1E7B3F"),("STORM · TEF","#6554C0")]),
    dict(f="storm50.html", t="🎯 STORM 50 — Daily Rigor-Ranked Ideas",
         h="The 50 best ideas across every research feed each close, each graded on the full STORM rigor — <b>S</b>etup (multi-scanner confluence), <b>T</b>iming (momentum aligned &amp; not over-extended vs the 50-day), <b>O</b>dds (forward win-rate &amp; sample), <b>R</b>isk (reward-to-risk from typical 21-day adverse excursion), <b>M</b>agnitude (expected move vs the name's own vol) — ranked by a composite STORM score and tagged PASS / CONDITIONAL / CUT so you see exactly where the edge thins.",
         badges=[("COMMAND","#1E7B3F"),("STORM RIGOR","#6D28D9")]),
    dict(f="copper_event.html", t="🟠 Copper — Record Close Under Intact Resistance",
         h="An event study re-derived on our own data (HG=F weekly, 2000–present) behind the copper WATCH: every record weekly close whose week-high stayed below the prior record intraday high, and the forward 1–26 week path. Confirms the deck's direction — a 2–8 week drawdown (as deep as −24%) before a 26-week resolution — but shows the modern tariff-era cohort resolving barely above flat, arguing for small size and a tail hedge.",
         badges=[("EVENT STUDY","#B26A00"),("BACKS WATCH","#6554C0")]),
    dict(f="live_protocol.html", t="📋 Model Book",
         h="The modeling &amp; on-deck layer — every published trade dossier converted into a tracked position and re-marked against price each build: entry, direction-adjusted P&amp;L, sessions-in-trade, targets, stops, time-stops, invalidation, and each trade's Take-It scaled-exit ladder. These are signals running, waiting, or being evaluated; commit capital to one and promote it to Production.",
         badges=[("MODEL","#6554C0"),("AUTO-MARKED","#1E7B3F")]),
    dict(f="portfolio.html", t="📈 Live Portfolio",
         h="Every open position marked to the latest price, with the size remaining after any scaled exits, the next armed Take-It rung to take profit into, and each trade's own hard stop — plus a signal-based execution log that timestamps every 20/30/30/20 take-profit or loss rung as a daily close crosses its level. The realized record of the mechanical exit plan.",
         badges=[("LIVE","#1E7B3F"),("EXEC LOG","#B26A00")]),
    dict(f="risk_report.html", t="🛡 Trading Risk Model",
         h="Risk &amp; results carved from Grant's <i>Trading Risk</i> — Sharpe/Sortino with a standard-error band, drawdown discipline, the closed-trade distribution &amp; per-strategy attribution, and forward risk (margin-blended exposure, parametric + historical VaR, a scenario grid, and the alpha-vs-beta test). Answers the one question: are we paid for the risk we take?",
         badges=[("RISK","#C0392B"),("GRANT","#0E5A8A")]),
    dict(f="storm_book.html", t="🎯 STORM Book",
         h="The weighted top-10 model portfolio — every Trading-Ideas signal scored by outcome potential (its own 21-day edge × sample × win-conviction, boosted on multi-scanner confluence), the best 10 conviction-weighted into a book with entries, Take-It ladders and stops. Re-ranks each build.",
         badges=[("MODEL BOOK","#1E7B3F"),("RE-RANKS","#6554C0")]),
    dict(f="storm_blotter.html", t="🎯 STORM Live Book",
         h="A dedicated execution book for the STORM top-10 — $125,000 account, 2× margin ($250,000 buying power), each name pre-sized to its STORM weight. Full fills ledger, execution timeline and Live/Library archive, independent of the main blotter.",
         badges=[("EXECUTION","#1E7B3F"),("125K · 2×","#6554C0")]),
    dict(f="ladders.html", t="🪜 Take-It Ladders",
         h="The same scaled-exit strategy applied to every live position: enter 100%, scale out 20/30/30/20 into strength at rising profit deviations, with a mirror loss-taker at the same distances on the downside — capped by each dossier's hard stop. Levels recompute from the locked entry each build.",
         badges=[("STRATEGY","#5A7302")]),
    dict(f="blotter.html", t="📒 Blotter",
         h="Your working positions spreadsheet — log the fills you actually got (price paid, sold, size) and it computes cost, proceeds and P&amp;L $/% (sign-adjusted for shorts), Open vs Closed. Editable, saves in your browser, seeded with the live-book trades, with CSV import/export.",
         badges=[("EDITABLE","#2D6A9F"),("SAVES LOCALLY","#6554C0")]),
 ]),
 ("Trading Ideas", "Actionable spread &amp; event trades — each with a live trade tracker and a scaled-exit (Take-It) bracket", "#6554C0", [
    dict(f="sector_compass.html", t="🧭 Sector Compass",
         h="The MA-stretch lens on the advisor's toolkit — the 11 GICS sectors, key sub-sectors, factor/style tilts and fixed income. Each ETF's distance from its 21/65/200-day trend, its 2023-window stretch percentile, and the forward-return read from that location, distilled into a tilt verdict (add / trim / trending). The diversification companion to the concentration picture.",
         badges=[("LIVE","#1E7B3F"),("SECTORS","#2D6A9F")]),
    dict(f="trigger_portal.html", t="⚡ Trigger Portal",
         h="A standardized signal scanner across every product &amp; ratio spread — 2σ shocks, MA-distance Z-extremes, decile extremes, and 21-day crosses — each with its own historical forward-return edge, an edge-ranked score, and a New-today filter, one click from the deep research.",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="large_movers.html", t="📊 Large Movers",
         h="A multi-horizon, volatility-adjusted move scanner — any product or spread ≥2σ over 1/2/3/5/10/15 sessions (21-day vol × √h), shown as a z-score matrix so you read the shape (acute spike vs sustained thrust), each with the forward-return edge after the same move.",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="range_close.html", t="🕯 Range-Close Reversals",
         h="Where every top-250 stock &amp; top-75 ETF closed inside its daily range — off-high / up-from-low as a fraction of range, plus % from the low/high in return space — surfacing intraday exhaustion reversals (🔨 hammers &amp; ⭐ shooting stars). Click any name for a forward-return analog study from its own history.",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="smh_ew.html", t="🔬 SMH Equal-Weight",
         h="A synthetic <b>equal-weight</b> index of SMH's 25 semiconductor holdings vs cap-weighted SMH — the concentration premium (mega-cap vs the average semi), a full constituent scorecard with relative strength, and basket breadth. SMHEW is a first-class symbol: usable in the Spread Lab &amp; MA-Query like an ETF.",
         badges=[("LIVE","#1E7B3F"),("THEMATIC","#B5179E")]),
    dict(f="high_low_breaks.html", t="🚀 High/Low Breaks",
         h="Every product &amp; ratio spread that broke to a new <b>21-day</b> or <b>500-day</b> high/low today on a session move of at least ±3% — momentum breakouts (🚀 500-day = ~2-year highs) and breakdowns (💥 500-day lows) — each with that instrument's own forward-return edge after prior same-type breaks. Click for the forward-return paths; the trade takes its direction from the edge (some breakouts historically fade).",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="touch_go.html", t="🎯 65-Day Touch &amp; Go",
         h="Strong names (65d rising &amp; above the 200d) that just pulled back to their 65-day MA — a defended touch, or a 1-2 day break &amp; reclaim — each with the forward-return edge after prior touch-and-go setups. Click for the forward-return paths.",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="outside_reversal.html", t="🔀 Weekly Outside-Reversal Scanner",
         h="Every research name whose latest weekly bar engulfs the prior week's range (higher high + lower low) and closes decisively — bullish above / bearish below the prior close. Each carries its own forward-return edge over the next 1–20 sessions after prior occurrences, with the trade taken from the edge (these are often bought even when they look bearish). Click for the paths + the live occurrence.",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="reversal_trend.html", t="🔃 Reversal &amp; Trend — Short-Covering vs Exhaustion",
         h="A ≥4% intraday reversal (traded down ≥2%, closed up ≥2% — or the mirror) on day or week bars, read through the 200-day trend: a bullish reversal in a <b>downtrend</b> is short-covering, a bearish reversal in an <b>uptrend</b> is exhaustion. The forward-return edge is conditioned on the same direction AND trend, so the read is tested, not assumed — a name whose exhaustion weeks historically bounced reads ▲ Long. Click for the trend-conditioned forward-return paths.",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="outside_reversal_day.html", t="🔄 Daily Outside-Reversal → 65-Day Extreme",
         h="Every research name whose latest <b>daily</b> bar is an outside reversal (engulfs the prior day's range) that also closes at a fresh <b>65-day high</b> (bullish) or <b>65-day low</b> (bearish) — a violent reversal bar plus a ~3-month breakout. Each carries its own forward-return edge over the next 1–20 sessions after prior identical signals, with the trade taken from the edge (some breakouts exhaust). Click for the forward-return paths + the live occurrence.",
         badges=[("LIVE","#1E7B3F"),("SCANNER","#6554C0")]),
    dict(f="rvx_duration.html", t="🌊 RVX Duration Edge",
         h="A live low-volatility regime tracker: how many consecutive days the Russell 2000 vol index (RVX) has held below 20, counting down to the day-11 'crystallized signal' for small-cap (IWM) longs. Includes the regime matrix and an honest validation of the >92% headline (it's a survivorship-conditioned over-the-streak number; the tradeable forward edge is more muted).",
         badges=[("LIVE","#1E7B3F"),("COUNTDOWN","#B8860B")]),
    dict(f="soybean_storm.html", t="🌾 Soybean Summer-Thrust STORM",
         h="A STORM decision note on the July 2026 soybean rally: a ≥4% 3-day thrust reclaiming the 65-day MA out of a prolonged summer range, below the 200-day high. Every prior analog, the front-loaded forward-return distribution with its MFE/MAE profile, and a defined-risk execute verdict — now tracked in the live book.",
         badges=[("SIGNAL ACTIVE","#C0392B"),("STORM","#5A7302")]),
    dict(f="pltr_washout.html", t="🟣 PLTR Washout-Reversal",
         h="When PLTR is &gt;30% below its 200-day high and prints a −2/+2 reversal day (down ≥2% intraday, closed up ≥2%) — a short-covering setup. Every occurrence since the 2020 IPO, the forward-return distribution, and the honest regime split: dead-cat bounces in the 2021–22 bear vs the +80–99% launches at the 2023/2025 washout bottoms. The near-term pop is real and tradeable; past ~3 weeks it fades. Live signal auto-updates.",
         badges=[("LIVE","#1E7B3F"),("SIGNAL STUDY","#2D1B54")]),
    dict(f="iwd_island.html", t="🏝 IWD Island-Top Analog",
         h="A quantitative signal study: IWD prints a new 200-day high, closes weak (bottom of range), and confirms with a ≥1% down day — the island-top analog. Every one of the 10 events since 2000, the forward-return distribution, and the honest read (a weak, fat-left-tailed signal — tail insurance, not a clean reversal). The live 2026-07-07 event auto-updates.",
         badges=[("SIGNAL STUDY","#1F4E79"),("LIVE","#1E7B3F")]),
    dict(f="pairs.html", t="Pairs / Spread Lab",
         h="MA readings on relative-value ratios across ETFs, single stocks &amp; commodities — spread-Z screener, ratio-vs-MA charter with ±2σ bands, forward-return spaghetti after stretch extremes, and a fresh ratio-cross screener.",
         badges=[("LIVE","#1E7B3F"),("INTERACTIVE","#2D6A9F")]),
    dict(f="rl_setups.html", t="Ralph Lauren — Twin Bullish Setups",
         h="Two rare technical signals fired on RL's May-2026 earnings gap — an Outside Reversal Week and a 'Double Cross' of the 65/200d MAs. Live trade vs every historical precedent.",
         badges=[("SIGNAL ACTIVE","#C0392B")]),
    dict(f="spy_rsp.html", t="SPY / RSP Breadth Anomaly",
         h="Cap-weight vs equal-weight S&amp;P 500. A ≥2% weekly drop is a short-term snapback signal and a long-term allocation warning — the 0%-win-rate Time-Horizon Pivot.",
         badges=[("SIGNAL ACTIVE","#C0392B")]),
    dict(f="meta_qqq.html", t="META / QQQ Divergence",
         h="Forward returns after QQQ rips +2% while META closes lower — a mean-reversion spread study.", badges=[]),
    dict(f="mdy_spy.html", t="MDY / SPY Mid-Cap Leadership",
         h="Two ideas — the breadth-poke beta signal and the relative-thrust momentum signal. Point vs path.", badges=[]),
    dict(f="psce_ijr.html", t="PSCE / IJR Washout",
         h="Small-cap-energy relative-strength washouts: a continuation signal, not a reversion one.", badges=[]),
    dict(f="spmo_spyv.html", t="SPMO / SPYV Regime",
         h="Momentum vs value — is the parabolic run a top or more of the same? The 2024 analog and regime dependence.", badges=[]),
    dict(f="lly_echo.html", t="LLY — Buying the Echo",
         h="Eli Lilly's reclaim-breakout pattern: 72 analogs, the chop-then-drift structure, and a defined-risk options expression.", badges=[]),
 ]),
 ("Research Notes", "Long-form STORM research notes &amp; deep dives on external frameworks", "#C9A24B", [
    dict(f="note_momentum_fusion.html", t="📝 Momentum Fusion, Through the STORM",
         h="A STORM-lens distillation of J.P. Morgan's European Momentum Fusion framework (Hanif, Summer &amp; Chaudhry, Jun 2026) — refactored through our protocol, stress-tested against the AQI stack, and mined for what to adopt (the drawdown-first scorecard, net-cashflow-revisions confirm, transcript-over-news NLP, the volatility-paradox fragility flag) vs. where the two houses genuinely diverge (unconditional harvesting vs. event studies, fixed vol targets vs. Kelly-Thorp, the stoploss verdict vs. counterfactual symmetry).",
         badges=[("RESEARCH NOTE","#0d1f3c"),("STORM","#5A7302")]),
 ]),
 ("Studies", "Your own trading studies — a searchable PDF shelf, one card per document", "#2D6A9F", [
    dict(f="studies.html", t="📚 Studies Library",
         h="A searchable library of the trading studies you've built in PDF form. Drop any PDF into web/studies/ and it appears here on the next build — title, date and page-count read from the file, searchable by text, filterable by category. Enrich titles / categories / blurbs via web/studies/_manifest.json.",
         badges=[("LIBRARY","#2D6A9F"),("PDF","#7A5F45")]),
 ]),
 ("MA Stretch Lab", "The flagship interactive tool — click any name for its stretch history &amp; forward-return study", "#2D6A9F", [
    dict(f="ma_stretch.html", t="MA Stretch Monitor",
         h="Distance from the 21/65/130/200-day moving averages across 7 indexes, the top 100 stocks and top 50 ETFs — Z-scored vs 3-year history. Click any ticker for its stretch-history chart and a forward-return spaghetti; plus a snapback lab and forward-return engine.",
         badges=[("LIVE","#1E7B3F"),("INTERACTIVE","#2D6A9F")]),
 ]),
 ("Thematic Research", "Catalyst-driven, hedge-fund-style theses", "#1F7A5A", [
    dict(f="macro_divergence.html", t="💹 2Y Yield × Russell 3000 — Divergence, Back-Tested",
         h="The empirical backbone for the live Macro Divergence trade: is the rate–equity decoupling a tradeable rubber band or a trend artifact? We reproduce the study's −0.76 correlation, show it's a levels artifact (the honest daily-change correlation is ~+0.10), build a divergence-Z oscillator from a 3-year rolling regression, and event-study what actually happened after prior decouplings. The honest finding: the gap does revert (~78% of the time by 63d) — but through equity underperformance, not the yield-normalization the source leans on.",
         badges=[("BACK-TEST","#5B4B8A"),("HONEST READ","#B8860B")]),
    dict(f="dollar_regime.html", t="Dollar Regime Tactical Rotation",
         h="A composite strong-dollar signal (DXY&gt;100 + momentum + trend) drives sector rotation — Energy &amp; Financials in, rate-sensitive defensives out. Live regime dashboard.",
         badges=[("SIGNAL ACTIVE","#C0392B")]),
    dict(f="rareearth.html", t="Rare Earths &amp; the G7 Plan",
         h="The G7 moves to cut China dependence in critical minerals — the investable Western-producer universe, a policy-shock event study, and the boom-bust risk.",
         badges=[("SIGNAL ACTIVE","#C0392B")]),
    dict(f="space.html", t="SpaceX Ecosystem",
         h="A complexity graph of the SpaceX supply chain and the publicly-traded opportunities around its IPO.",
         badges=[]),
    dict(f="dispersion.html", t="Dispersion at the Highs &mdash; DSPX &times; SPX",
         h="The Cboe S&amp;P 500 Dispersion Index sits near record highs at the same time as the index &mdash; a pairing that essentially never occurred before 2024. Rolling return correlations, the post-2024 regime break (0 joint-high days in 2014&ndash;19 &rarr; 66% of 2026), and the structural drivers: single-stock leverage, the AI complex, and a now-crowded dispersion trade.",
         badges=[("MARKET STRUCTURE","#5A4B8C"),("INTERACTIVE","#2D6A9F")]),
 ]),
 ("Analytics", "Correlation, positioning &amp; hedging utilities", "#B26A00", [
    dict(f="macro.html", t="Macro Correlation",
         h="Rolling cross-asset correlation heatmaps and anomaly scores (20-day &amp; 60-day).", badges=[]),
    dict(f="squeeze.html", t="Squeeze Screener",
         h="Short-squeeze candidates by short interest, borrow rate and options flow.", badges=[]),
    dict(f="squeeze_shorts.html", t="🔻 JPM Shorts — Squeeze vs Valid Short",
         h="J.P. Morgan's 3Q26 high-conviction short ideas run through our MA-stretch (composite 21/65/200-day Z), RSI, trend and STORM forward-return read — bucketed into valid shorts (extended fades / downtrends with a negative edge) vs bounce/squeeze risks (washed-out or uptrending). A technical timing overlay on the fundamental calls.",
         badges=[("LIVE","#1E7B3F"),("SCREEN","#7A2E2E")]),
    dict(f="hedge.html", t="Hedge Designer",
         h="Portfolio hedge construction across volatility, rates and credit.", badges=[]),
 ]),
 ("Resources", "Curated reading", "#7A5F45", [
    dict(f="news.html", t="News &amp; Feeds",
         h="Curated public X feeds for macro, technology and options research.", badges=[]),
 ]),
]

n_items = sum(len(cards) for *_ , cards in SECTIONS)
updated = _fmt_stamp()
asof    = _fmt_date(pd.Timestamp.now())

nav_html   = _build_research_nav_html("OVERVIEW", "")
chrome_hdr = _aq_chrome_header("Research",
    f"Trading ideas, the MA Stretch Lab &amp; thematic research · {n_items} pieces · Updated {updated}")
chrome_ftr = _aq_chrome_footer("For Professional Distribution · Data: yfinance &amp; public sources · Not investment advice")

# ── build section + card HTML ────────────────────────────────────────────────
sections_html = ""
for title, blurb, color, cards in SECTIONS:
    cards_html = ""
    for c in cards:
        badges = "".join(
            f'<span class="rc-badge" style="background:{bc}1A;color:{bc};border:1px solid {bc}55">{bt}</span>'
            for bt, bc in c["badges"])
        cards_html += f"""
    <a class="rc-card" href="{c['f']}" style="--accent:{color}">
      <div class="rc-card-top">
        <div class="rc-title">{c['t']}</div>
        <div class="rc-badges">{badges}</div>
      </div>
      <div class="rc-hook">{c['h']}</div>
      <div class="rc-go">Open &rsaquo;</div>
    </a>"""
    sections_html += f"""
  <section class="rc-section">
    <div class="rc-sec-head" style="border-color:{color}">
      <span class="rc-sec-bar" style="background:{color}"></span>
      <div><div class="rc-sec-title">{title}</div><div class="rc-sec-blurb">{blurb}</div></div>
      <div class="rc-sec-count">{len(cards)}</div>
    </div>
    <div class="rc-grid">{cards_html}
    </div>
  </section>"""

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query Research — Overview</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@600;700&display=swap');
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{text-decoration:none;color:inherit}}
.rc-wrap{{max-width:1280px;margin:0 auto;padding:22px 18px 50px}}
.rc-intro{{font-size:13.5px;color:#3C2A1A;line-height:1.6;max-width:820px;margin-bottom:24px}}
.rc-intro b{{color:#1B7A6E}}
.rc-section{{margin-bottom:30px}}
.rc-sec-head{{display:flex;align-items:center;gap:12px;border-bottom:2px solid;padding-bottom:8px;margin-bottom:16px}}
.rc-sec-bar{{width:5px;height:30px;border-radius:3px}}
.rc-sec-title{{font-family:'Oswald',sans-serif;font-weight:700;text-transform:uppercase;letter-spacing:1px;font-size:17px}}
.rc-sec-blurb{{font-size:11.5px;color:#8B6F47;margin-top:1px}}
.rc-sec-count{{margin-left:auto;font-size:12px;font-weight:700;color:#8B6F47;background:#EFE7D6;
  border-radius:20px;padding:2px 11px}}
.rc-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:14px}}
.rc-card{{display:flex;flex-direction:column;background:#FFFFFF;border:1px solid #E8D5B0;
  border-left:4px solid var(--accent);border-radius:7px;padding:14px 16px 12px;
  box-shadow:0 1px 4px rgba(44,26,10,.05);transition:transform .1s,box-shadow .1s;min-height:148px}}
.rc-card:hover{{transform:translateY(-3px);box-shadow:0 6px 18px rgba(44,26,10,.13);border-left-color:var(--accent)}}
.rc-card-top{{display:flex;align-items:flex-start;gap:8px;margin-bottom:7px}}
.rc-title{{font-size:15px;font-weight:800;color:#2C1A0A;letter-spacing:-.2px;flex:1}}
.rc-badges{{display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end}}
.rc-badge{{font-size:8.5px;font-weight:800;letter-spacing:.5px;padding:2px 6px;border-radius:10px;white-space:nowrap}}
.rc-hook{{font-size:11.5px;color:#5C4A38;line-height:1.5;flex:1}}
.rc-go{{font-size:11px;font-weight:700;color:var(--accent);margin-top:9px;align-self:flex-start}}
footer.aqf{{margin-top:10px}}
@media(max-width:560px){{.rc-grid{{grid-template-columns:1fr}}}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="rc-wrap">
  <div class="rc-intro">
    The standalone home for Alpha Query's <b>quantitative research</b>, in three pillars —
    <b>Trading Ideas</b> (spread &amp; event trades, each with a live tracker and a scaled-exit bracket),
    the <b>MA Stretch Lab</b> (the flagship interactive tool), and <b>Thematic Research</b>
    (catalyst-driven theses). Every piece states its edge, its sample, and its caveats plainly.
  </div>
  {sections_html}
</div>
{chrome_ftr}
</body></html>"""

# research.html = canonical; index.html = the site root (Cloudflare serves it at /).
# Both carry the same research-home content — this is the site's front door since the
# weighted-breadth "Breadth App" that used to own index.html was retired.
for _name in ("research.html", "index.html"):
    (WEB / _name).write_text(html, encoding="utf-8")
print(f"Saved: research.html + index.html  ({len(html):,} bytes) · {n_items} pieces across {len(SECTIONS)} sections")
