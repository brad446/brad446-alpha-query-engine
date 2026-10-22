"""Patch the nav bar in every web/*.html.

Every page carries the standalone Research nav (_build_research_nav_html) —
Overview / Portfolio / Trading Ideas / MA Stretch / Thematic / Analytics.
(The old ETF-breadth dropdown nav was retired with the weighted-breadth app.)
"""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _build_research_nav_html
import pandas as pd

year = pd.Timestamp.now().year
web  = Path(__file__).parent / "web"

# ── research pages → standalone Research nav (group, label) ───────────────────
research_nav = {
    "index.html":         ("OVERVIEW",      ""),
    "research.html":      ("OVERVIEW",      ""),
    "ma_stretch.html":    ("MA STRETCH",    ""),
    "studies.html":       ("STUDIES",       ""),
    "updates.html":       ("UPDATES",       ""),
    "production.html":    ("PORTFOLIO", "🟢 Production"),
    "prod_pnl.html":      ("PORTFOLIO", "💵 Production P&L"),
    "the_board.html":     ("PORTFOLIO", "◎ The Board"),
    "testing.html":       ("TESTING", "🧪 Testing Hub"),
    "name_report.html":   ("TESTING", "📑 Name Report"),
    "flash.html":         ("FLASH REPORT", ""),
    "query_machine.html": ("QUERY MACHINE", ""),
    "cockpit.html":       ("TESTING", "🧭 Research Cockpit"),
    "regime_protocol.html": ("TESTING", "🧭 Regime Protocol"),
    "semi_top5.html":     ("TESTING", "🚀 Top-5 Days · Semis & Memory"),
    "best_trades.html":   ("TESTING", "🎛 Best Trades"),
    "copper_event.html":  ("PORTFOLIO", "🟠 Copper Event"),
    "thesis.html":        ("PORTFOLIO", "◆ First Principles"),
    "live_protocol.html": ("PORTFOLIO", "📋 Model Book"),
    "risk_report.html":   ("PORTFOLIO", "🛡 Trading Risk Model"),
    "portfolio.html":     ("PORTFOLIO", "📈 Live Portfolio"),
    "storm_book.html":    ("PORTFOLIO", "🎯 STORM Book"),
    "storm_blotter.html": ("PORTFOLIO", "🎯 STORM Live Book"),
    "ladders.html":       ("PORTFOLIO", "🪜 Take-It Ladders"),
    "blotter.html":       ("PORTFOLIO", "📒 Blotter"),
    "sector_compass.html":("TRADING IDEAS", "🧭 Sector Compass"),
    "trigger_portal.html":("TRADING IDEAS", "⚡ Trigger Portal"),
    "large_movers.html":  ("TRADING IDEAS", "📊 Large Movers"),
    "range_close.html":   ("DAILY IDEAS", "🕯 Range-Close Reversals"),
    "daily_testing.html": ("DAILY IDEAS", "🧪 Daily Testing"),
    "weekly_testing.html": ("TESTING", "🗓 Weekly Ideas"),
    "weekly_spreads.html": ("TESTING", "🧩 Weekly Spreads"),
    "ratio_regime.html":  ("TESTING", "🔀 Fade vs Momentum"),
    "stretch_lab.html":    ("TESTING",   "📏 MA Stretch Lab"),
    "methodology_long_bias.html": ("RESEARCH NOTES", "Why the Book Leans Long"),
    "methodology_edge_filter.html": ("RESEARCH NOTES", "Before & After the Edge Filter"),
    "daily_testing_commodities.html": ("DAILY IDEAS", "🛢 Daily Testing · Commodities"),
    "commodities.html":   ("COMMODITIES", "🛢 Commodity Board"),
    "smh_ew.html":        ("TRADING IDEAS", "🔬 SMH Equal-Weight"),
    "high_low_breaks.html":("TRADING IDEAS", "🚀 High/Low Breaks"),
    "touch_go.html":      ("TRADING IDEAS", "🎯 65d Touch & Go"),
    "outside_reversal.html":("TRADING IDEAS", "🔀 Outside Reversals"),
    "outside_reversal_day.html":("TRADING IDEAS", "🔄 Outside-Day 65d"),
    "reversal_trend.html":("TRADING IDEAS", "🔃 Reversal + Trend"),
    "soybean_storm.html": ("TRADING IDEAS", "🌾 Soybean STORM"),
    "iwd_island.html":    ("TRADING IDEAS", "🏝 IWD Island-Top"),
    "pltr_washout.html":  ("TRADING IDEAS", "🟣 PLTR Washout"),
    "rvx_duration.html":  ("TRADING IDEAS", "🌊 RVX Duration"),
    "pairs.html":         ("TRADING IDEAS", "Pairs / Spread Lab"),
    "ai_infra_brief.html":("TRADING IDEAS", "⚡ AI Infra Washout"),
    "rl_setups.html":     ("TRADING IDEAS", "RL — Twin Setups"),
    "meta_qqq.html":      ("TRADING IDEAS", "META / QQQ"),
    "lly_echo.html":      ("TRADING IDEAS", "LLY — Echo"),
    "mdy_spy.html":       ("TRADING IDEAS", "MDY / SPY"),
    "psce_ijr.html":      ("TRADING IDEAS", "PSCE / IJR"),
    "spmo_spyv.html":     ("TRADING IDEAS", "SPMO / SPYV"),
    "spy_rsp.html":       ("TRADING IDEAS", "SPY / RSP"),
    "ai_degross.html":    ("THEMATIC",      "⚡ AI De-Grossing"),
    "dollar_regime.html": ("THEMATIC",      "Dollar Regime"),
    "macro_divergence.html":("THEMATIC",     "💹 2Y × Russell Divergence"),
    "rareearth.html":     ("THEMATIC",      "Rare Earths & G7"),
    "space.html":         ("THEMATIC",      "SpaceX Ecosystem"),
    "dispersion.html":    ("THEMATIC",      "DSPX Dispersion"),
    "gap_regime.html":    ("TESTING",       "🕳 Gap-Open Regime"),
    "reversal_band.html": ("TESTING",       "🔻 Reversal Band"),
    "macro.html":         ("ANALYTICS",     "Macro Correlation"),
    "squeeze.html":       ("ANALYTICS",     "Squeeze Screener"),
    "squeeze_shorts.html":("ANALYTICS",     "🔻 Short Screen"),
    "hedge.html":         ("ANALYTICS",     "Hedge Designer"),
    "news.html":          ("ANALYTICS",     "News & Feeds"),
}

pattern = re.compile(r'<nav class="aq-nav">.*?</nav>', re.DOTALL)

ok, skipped = [], []
def patch(fname, new_nav):
    fpath = web / fname
    if not fpath.exists():
        skipped.append(f"{fname} (missing)"); return
    html = fpath.read_text(encoding="utf-8")
    new_html, n = pattern.subn(new_nav, html)
    if n > 0:
        fpath.write_text(new_html, encoding="utf-8")
        ok.append(fname); print(f"  patched  {fname}")
    else:
        skipped.append(f"{fname} (no nav match)"); print(f"  SKIPPED  {fname}")

for fname, (group, label) in research_nav.items():
    patch(fname, _build_research_nav_html(group, label))

print(f"\nPatched {len(ok)} / {len(research_nav)} research pages")
if skipped:
    print("Skipped:", skipped)

# ── inject the Desk-updates ticker site-wide (research/trader pages only) ─────
#    advisor_* pages are the client-facing RIA product — no personal desk banner.
BANNER_TAG = '<script src="/updates_banner.js" defer></script>'
inj = 0
for f in sorted(web.glob("*.html")):
    if f.name.startswith("advisor"):
        continue
    h = f.read_text(encoding="utf-8")
    if 'class="aq-nav"' in h and "updates_banner.js" not in h and "</body>" in h:
        i = h.rfind("</body>")                 # the LAST </body> - an earlier one can sit inside a script string (query_machine.html, 2026-10-22)
        f.write_text(h[:i] + BANNER_TAG + h[i:], encoding="utf-8")
        inj += 1
print(f"Injected desk-updates ticker into {inj} pages")
