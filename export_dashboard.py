"""
Dashboard export: PDF report and interactive Plotly HTML for Netlify.

Usage (from weighted_ad.py CLI):
  python weighted_ad.py --pdf          # generates PDF report
  python weighted_ad.py --web          # generates web/index.html (full history)
  python weighted_ad.py --web --zoom-start 2025-11-01  # web anchored to Nov 2025
"""

import json
import math
import os
import textwrap
from datetime import date
from io import BytesIO
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.image as mpimg
import matplotlib.patches as mpatches
from matplotlib.patches import Circle, FancyBboxPatch
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import plotly.io as pio

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
WEB_DIR  = BASE_DIR / "web"

# ── shared Plotly theme ────────────────────────────────────────────────────────
BG   = "#0d1117"
PLOT = "#161b22"
GRID = "#21262d"
TEXT = "#e6edf3"
MUTED= "#8b949e"

LAYOUT_BASE = dict(
    paper_bgcolor=BG,
    plot_bgcolor=PLOT,
    font=dict(color=TEXT, family="Inter, -apple-system, sans-serif", size=11),
    xaxis=dict(showgrid=True, gridcolor=GRID, zeroline=False,
               rangeslider=dict(visible=False)),
    yaxis=dict(showgrid=True, gridcolor=GRID, zeroline=True,
               zerolinecolor="#444"),
    hovermode="x unified",
    legend=dict(bgcolor="rgba(0,0,0,0)", bordercolor=GRID),
    margin=dict(l=55, r=20, t=45, b=40),
)

COL_BLUE   = "#58a6ff"
COL_ORANGE = "#f0883e"
COL_GREEN  = "#3fb950"
COL_RED    = "#f85149"
COL_PURPLE = "#bc8cff"
COL_TEAL   = "#56d364"
DECILE_COLORS = [
    "#ff6b6b","#ff922b","#fcc419","#94d82d",
    "#20c997","#15aabf","#339af0","#7950f2",
    "#f06595","#adb5bd",
]

N_DEC = 10

# ── helpers ────────────────────────────────────────────────────────────────────

def _safe_list(series: pd.Series) -> list:
    """Convert pandas Series to JSON-safe list (NaN -> None)."""
    return [None if (isinstance(v, float) and math.isnan(v)) else v
            for v in series.tolist()]


def _dates(df: pd.DataFrame) -> list:
    return df.index.strftime("%Y-%m-%d").tolist()


def _layout(**overrides):
    d = dict(LAYOUT_BASE)
    d.update(overrides)
    return d


def _ax(title="", **kw):
    return dict(title=dict(text=title, font=dict(size=10)), showgrid=True,
                gridcolor=GRID, zeroline=False, **kw)


# ── chart builders ─────────────────────────────────────────────────────────────

def _fig_ad_lines(df: pd.DataFrame) -> go.Figure:
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.45, 0.25, 0.30],
        vertical_spacing=0.04,
        subplot_titles=["Cumulative Weighted A/D vs Regular A/D",
                        "Daily Weighted Reading", "Daily Regular Reading"],
    )
    dates = _dates(df)

    # Weighted cumulative
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["CumW"]),
                             name="Weighted Cumul.", line=dict(color=COL_BLUE, width=1.5)), row=1, col=1)
    # Regular cumulative
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["CumR"]),
                             name="Regular Cumul.", line=dict(color=COL_ORANGE, width=1.5, dash="dash")), row=1, col=1)
    # Daily weighted bars
    daily_w = _safe_list(df["DailyW"])
    fig.add_trace(go.Bar(x=dates, y=daily_w, name="Daily Weighted",
                         marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in daily_w],
                         showlegend=False), row=2, col=1)
    # Daily regular bars
    daily_r = _safe_list(df["DailyR"])
    fig.add_trace(go.Bar(x=dates, y=daily_r, name="Daily Regular",
                         marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in daily_r],
                         showlegend=False), row=3, col=1)

    fig.update_layout(**_layout(title="S&P 500 Advance-Decline Lines", height=700))
    return fig


def _fig_nh_nl(df: pd.DataFrame) -> go.Figure:
    valid = df.dropna(subset=["NH_W", "NL_W"])
    dates = _dates(valid)
    net_w = valid["NH_W"] - valid["NL_W"]
    net_u = valid["NH_U"] - valid["NL_U"]

    fig = make_subplots(
        rows=4, cols=1, shared_xaxes=True,
        row_heights=[0.28, 0.22, 0.28, 0.22],
        vertical_spacing=0.04,
        subplot_titles=["500-Day New Highs vs New Lows (Weighted %)",
                        "Net NH-NL Weighted",
                        "500-Day New Highs vs New Lows (Count)",
                        "Net NH-NL Count"],
    )
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(valid["NH_W"]),
                             name="NH Weighted", line=dict(color=COL_GREEN, width=1.5)), row=1, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(valid["NL_W"]),
                             name="NL Weighted", line=dict(color=COL_RED, width=1.5)), row=1, col=1)
    net_w_l = _safe_list(net_w)
    fig.add_trace(go.Bar(x=dates, y=net_w_l, name="Net W",
                         marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in net_w_l],
                         showlegend=False), row=2, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(net_w.rolling(20).mean()),
                             name="20d MA (W)", line=dict(color=COL_BLUE, width=1.2)), row=2, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(valid["NH_U"]),
                             name="NH Count", line=dict(color=COL_TEAL, width=1.5)), row=3, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(valid["NL_U"]),
                             name="NL Count", line=dict(color=COL_ORANGE, width=1.5)), row=3, col=1)
    net_u_l = _safe_list(net_u)
    fig.add_trace(go.Bar(x=dates, y=net_u_l, name="Net Count",
                         marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in net_u_l],
                         showlegend=False), row=4, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(net_u.rolling(20).mean()),
                             name="20d MA (Count)", line=dict(color=COL_ORANGE, width=1.2)), row=4, col=1)

    fig.update_layout(**_layout(title="500-Day New Highs / New Lows", height=800))
    return fig


def _fig_decile_ad(df: pd.DataFrame, meta: list) -> go.Figure:
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.55, 0.45],
        vertical_spacing=0.06,
        subplot_titles=["Cumulative Weighted A/D per Decile",
                        "Latest Daily Reading by Decile"],
    )
    dates = _dates(df)

    for d in range(N_DEC):
        col   = f"D{d+1:02d}_Cum"
        _top  = meta[d]['top3'].split()
        name  = f"D{d+1:02d}" + (f" {_top[0]}" if _top else "")
        fig.add_trace(go.Scatter(x=dates, y=_safe_list(df[col]),
                                 name=name, line=dict(color=DECILE_COLORS[d], width=1.2)),
                      row=1, col=1)

    # Bar of latest daily readings
    latest = [df[f"D{d+1:02d}"].dropna().iloc[-1] if not df[f"D{d+1:02d}"].dropna().empty else 0
              for d in range(N_DEC)]
    labels = [f"D{d+1:02d}" for d in range(N_DEC)]
    fig.add_trace(go.Bar(
        x=labels, y=latest,
        text=[f"{v:+.1f}" for v in latest],
        textposition="outside",
        marker_color=[COL_GREEN if v >= 0 else COL_RED for v in latest],
        showlegend=False,
    ), row=2, col=1)

    fig.update_layout(**_layout(title="Weighted A/D by Decile", height=700,
                                 xaxis2=dict(showgrid=False, type="category")))
    return fig


def _fig_decile_returns(ret_df: pd.DataFrame, meta: list) -> go.Figure:
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.55, 0.45],
        vertical_spacing=0.06,
        subplot_titles=["Cumulative Cap-Weighted Return (%) per Decile",
                        "Latest Cumulative Return % by Decile"],
    )
    dates = _dates(ret_df)

    for d in range(N_DEC):
        col   = f"D{d+1:02d}_cum"
        _top  = meta[d]['top3'].split()
        name  = f"D{d+1:02d}" + (f" {_top[0]}" if _top else "")
        fig.add_trace(go.Scatter(x=dates, y=_safe_list(ret_df[col]),
                                 name=name, line=dict(color=DECILE_COLORS[d], width=1.2)),
                      row=1, col=1)

    latest = [ret_df[f"D{d+1:02d}_cum"].dropna().iloc[-1]
              if not ret_df[f"D{d+1:02d}_cum"].dropna().empty else 0
              for d in range(N_DEC)]
    labels = [f"D{d+1:02d}" for d in range(N_DEC)]
    fig.add_trace(go.Bar(
        x=labels, y=latest,
        text=[f"{v:+.1f}%" for v in latest],
        textposition="outside",
        marker_color=[COL_GREEN if v >= 0 else COL_RED for v in latest],
        showlegend=False,
    ), row=2, col=1)

    fig.update_layout(**_layout(title="Cumulative Returns by Decile", height=700,
                                 yaxis=dict(title="Return (%)", showgrid=True, gridcolor=GRID),
                                 xaxis2=dict(showgrid=False, type="category")))
    return fig


def _fig_top50_vs_450(ret_df: pd.DataFrame,
                      top_label: str = "Top 50",
                      bot_label: str = "Bottom 450") -> go.Figure:
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.38, 0.32, 0.30],
        vertical_spacing=0.05,
        subplot_titles=[
            f"Cumulative Return: {top_label} vs {bot_label}",
            f"Ratio  ({top_label} ÷ {bot_label})  — above 1.0 = mega-cap leading",
            f"Spread  ({top_label} minus {bot_label}, pct-pts)",
        ],
    )
    dates = _dates(ret_df)

    fig.add_trace(go.Scatter(x=dates, y=_safe_list(ret_df["Top50_cum"]),
                             name=f"{top_label} (D01)", line=dict(color=COL_BLUE, width=1.8)), row=1, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(ret_df["Bot450_cum"]),
                             name=f"{bot_label} (D02-D10)", line=dict(color=COL_ORANGE, width=1.8, dash="dash")), row=1, col=1)

    ratio = _safe_list(ret_df["Ratio"])
    fig.add_trace(go.Scatter(x=dates, y=ratio, name="Ratio",
                             line=dict(color=COL_GREEN, width=1.5),
                             fill="tonexty", fillcolor="rgba(0,0,0,0)"), row=2, col=1)
    fig.add_hline(y=1.0, line_dash="dash", line_color=MUTED, row=2, col=1)

    spread = _safe_list(ret_df["Spread"])
    fig.add_trace(go.Bar(x=dates, y=spread, name="Spread",
                         marker_color=[COL_BLUE if (v or 0) >= 0 else COL_ORANGE for v in spread],
                         showlegend=False), row=3, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(ret_df["Spread"].rolling(20).mean()),
                             name="20d MA", line=dict(color=TEXT, width=1.1, dash="dot")), row=3, col=1)

    fig.update_layout(**_layout(title=f"{top_label} vs {bot_label} Ratio Spread", height=750))
    return fig


def _fig_sector_breadth(history: pd.DataFrame) -> go.Figure:
    from weighted_ad import SECTOR_SHORT, SECTOR_COLORS
    present = [s for s in SECTOR_SHORT.values() if f"S_{s}_Cum" in history.columns]
    if not present:
        return go.Figure()

    colors = SECTOR_COLORS[:len(present)]
    dates  = _dates(history)

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.55, 0.45],
        vertical_spacing=0.06,
        subplot_titles=["Cumulative Weighted A/D per Sector",
                        "Latest Daily Reading by Sector"],
    )
    for s, col in zip(present, colors):
        fig.add_trace(go.Scatter(x=dates, y=_safe_list(history[f"S_{s}_Cum"]),
                                 name=s, line=dict(color=col, width=1.3)), row=1, col=1)

    latest = [history[f"S_{s}"].dropna().iloc[-1] for s in present]
    fig.add_trace(go.Bar(
        x=present, y=latest,
        text=[f"{v:+.1f}" for v in latest],
        textposition="outside",
        marker_color=[COL_GREEN if v >= 0 else COL_RED for v in latest],
        showlegend=False,
    ), row=2, col=1)

    fig.update_layout(**_layout(title="Sector Breadth — Weighted A/D by GICS Sector",
                                 height=700,
                                 xaxis2=dict(showgrid=False, type="category")))
    return fig


_ETF_MKT_NAME = {
    "SPY":  "S&P 500",
    "QQQ":  "Nasdaq-100",
    "SMH":  "Semiconductor",
    "DRAM": "DRAM / Memory",
    "MTUM": "Momentum Factor",
}
_ETF_IDX_NAME = {
    "SPY":  "SPX",
    "QQQ":  "NDX",
    "SMH":  "SMH",
    "DRAM": "DRAM",
    "MTUM": "MTUM",
}

# ── centralised nav builder ────────────────────────────────────────────────────

def _fmt_date(ts) -> str:
    """Standard header date: 'June 12, 2026'."""
    return f"{ts.strftime('%B')} {ts.day}, {ts.year}"


def _fmt_stamp(ts=None) -> str:
    """Standard header timestamp: 'June 12, 2026 · 7:05 PM ET'."""
    ts = pd.Timestamp.now() if ts is None else ts
    h12 = ts.strftime("%I").lstrip("0") or "12"
    return f"{_fmt_date(ts)} · {h12}:{ts.strftime('%M')} {ts.strftime('%p')} ET"


# Self-contained nav CSS — embedded inside the <nav> element itself so the bar
# renders identically on every page regardless of per-page styles. Inner
# elements use scoped aqn-* class names; nav.aq-nav out-specifies any legacy
# .aq-nav rules still present in page styles.
_NAV_CSS = (
"nav.aq-nav{position:sticky;top:0;z-index:999;display:flex;align-items:stretch;"
"flex-wrap:wrap;background:#F0E8D0;border-bottom:1px solid #D4B896;padding:0 14px;"
"gap:0;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;"
"box-shadow:0 1px 4px rgba(44,26,10,.08)}"
"nav.aq-nav .aqn-group{position:relative;outline:none}"
"nav.aq-nav .aqn-top{display:flex;align-items:center;gap:5px;padding:10px 13px;"
"font-size:12px;font-weight:800;color:#7A5F45;letter-spacing:.5px;cursor:pointer;"
"user-select:none;white-space:nowrap}"
"nav.aq-nav .aqn-caret{font-size:8px;opacity:.5}"
"nav.aq-nav .aqn-group:hover>.aqn-top,nav.aq-nav .aqn-group:focus-within>.aqn-top"
"{background:#1B7A6E;color:#fff}"
"nav.aq-nav .aqn-here>.aqn-top{color:#1B7A6E;box-shadow:inset 0 -3px 0 #1B7A6E}"
"nav.aq-nav .aqn-menu{display:none;position:absolute;left:0;top:100%;min-width:178px;"
"background:#FFFDF8;border:1px solid #D4B896;border-top:3px solid #1B7A6E;"
"border-radius:0 0 7px 7px;box-shadow:0 8px 22px rgba(44,26,10,.20);padding:5px 0;"
"z-index:1000}"
"nav.aq-nav .aqn-group:hover>.aqn-menu,nav.aq-nav .aqn-group:focus-within>.aqn-menu"
"{display:block}"
"nav.aq-nav .aqn-item{display:block;padding:7px 15px;font-size:12px;font-weight:600;"
"color:#2C1A0A;text-decoration:none;white-space:nowrap}"
"nav.aq-nav .aqn-item:hover{background:#F0E8D0;color:#1B7A6E}"
"nav.aq-nav .aqn-item.aqn-on{color:#1B7A6E;background:#EAF4F1;"
"box-shadow:inset 3px 0 0 #1B7A6E}"
"nav.aq-nav .aqn-item.aqn-live{color:#1E7B3F}"
"nav.aq-nav .aqn-crumb{margin-left:auto;align-self:center;font-size:11px;"
"font-weight:600;color:#9C7B52;white-space:nowrap;padding-right:4px}"
"@media(max-width:680px){nav.aq-nav .aqn-crumb{display:none}"
"nav.aq-nav .aqn-top{padding:9px 10px;font-size:11px}}"
)


def _build_nav_html(etf_up: str, active_label: str) -> str:
    """
    Build the Alpha Query site nav bar HTML for any page.
    One dropdown per index plus RESEARCH; the current group and page are
    highlighted, and a breadcrumb on the right shows where you are.
    etf_up:       active group  (e.g. "SPY", "RESEARCH")
    active_label: label of the current page link (e.g. "Full History", "● Live")
    """
    _y = pd.Timestamp.now().year
    _pages = {
        "SPY":      [("index.html",         "Full History"),
                     ("ytd.html",           f"YTD {_y}"),
                     ("rally.html",         "Rally View"),
                     ("intraday.html",      "● Live"),
                     ("spy_holdings.html",  "Holdings")],
        "QQQ":      [("qqq.html",          "Full History"),
                     ("qqq_ytd.html",       f"YTD {_y}"),
                     ("qqq_rally.html",     "Rally View"),
                     ("qqq_intraday.html",  "● Live"),
                     ("qqq_holdings.html",  "Holdings")],
        "SMH":      [("smh.html",          "Full History"),
                     ("smh_ytd.html",       f"YTD {_y}"),
                     ("smh_rally.html",     "Rally View"),
                     ("smh_intraday.html",  "● Live"),
                     ("smh_holdings.html",  "Holdings")],
        "DRAM":     [("dram.html",         "Full History"),
                     ("dram_ytd.html",      f"YTD {_y}"),
                     ("dram_rally.html",    "Rally View"),
                     ("dram_holdings.html", "Holdings")],
        "MTUM":     [("mtum.html",         "Full History"),
                     ("mtum_ytd.html",      f"YTD {_y}"),
                     ("mtum_rally.html",    "Rally View"),
                     ("mtum_intraday.html", "● Live"),
                     ("mtum_holdings.html", "Holdings")],
        "RESEARCH": [("research.html",     "Overview"),
                     ("ma_stretch.html",   "MA Stretch"),
                     ("cross_etf.html",    "Cross-ETF"),
                     ("scorecard.html",    "Scorecard"),
                     ("macro.html",        "Macro Corr"),
                     ("squeeze.html",      "Squeeze"),
                     ("hedge.html",        "Hedge"),
                     ("space.html",        "Space"),
                     ("news.html",         "News"),
                     ("meta_qqq.html",     "META/QQQ"),
                     ("lly_echo.html",     "LLY Echo"),
                     ("psce_ijr.html",     "PSCE/IJR"),
                     ("spmo_spyv.html",    "SPMO/SPYV"),
                     ("mdy_spy.html",      "MDY/SPY"),
                     ("rareearth.html",    "Rare Earths"),
                     ("spy_rsp.html",      "SPY/RSP"),
                     ("dollar_regime.html","Dollar Regime"),
                     ("rl_setups.html",    "RL Setups")],
    }

    groups = []
    for name in ("SPY", "QQQ", "SMH", "DRAM", "MTUM", "RESEARCH"):
        here  = (name == etf_up)
        items = []
        for href, label in _pages[name]:
            cls = "aqn-item"
            if here and label == active_label:
                cls += " aqn-on"
            if "● Live" in label:
                cls += " aqn-live"
            items.append(f'<a class="{cls}" href="{href}">{label}</a>')
        # RESEARCH's label is itself a link to the Research home; others are hover-only.
        if name == "RESEARCH":
            top = (f'<a href="research.html" class="aqn-top" style="text-decoration:none">'
                   f'{name} <span class="aqn-caret">▼</span></a>')
        else:
            top = f'<span class="aqn-top">{name} <span class="aqn-caret">▼</span></span>'
        groups.append(
            f'<div class="aqn-group{" aqn-here" if here else ""}" tabindex="0">'
            f'{top}'
            f'<div class="aqn-menu">{"".join(items)}</div>'
            f'</div>'
        )

    crumb = f'<span class="aqn-crumb">{etf_up} · {active_label}</span>'
    return (f'<nav class="aq-nav"><style>{_NAV_CSS}</style>'
            f'{"".join(groups)}{crumb}</nav>')


# ── research site nav: standalone front-door nav for the Research destination ──
_RESEARCH_NAV = [
    ("FLASH REPORT",  "flash.html",      []),   # the front door for trade ideas (flash.py, 2026-10-11)
    ("OVERVIEW",      "research.html",   []),
    ("PORTFOLIO", None, [
        ("production.html",    "🟢 Production"),
        ("prod_pnl.html",      "💵 Production P&L"),
        ("the_board.html",     "◎ The Board"),
        ("copper_event.html",  "🟠 Copper Event"),
        ("thesis.html",        "◆ First Principles"),
        ("live_protocol.html", "📋 Model Book"),
        ("risk_report.html",   "🛡 Trading Risk Model"),
        ("portfolio.html",     "📈 Live Portfolio"),
        ("storm_book.html",    "🎯 STORM Book"),
        ("storm_blotter.html", "🎯 STORM Live Book"),
        ("ladders.html",       "🪜 Take-It Ladders"),
        ("blotter.html",       "📒 Blotter")]),
    ("TESTING", None, [
        ("testing.html",       "🧪 Testing Hub"),
        ("query_lab.html",     "🔎 Query Lab"),
        ("name_report.html",   "📑 Name Report"),
        ("cockpit.html",       "🧭 Research Cockpit"),
        ("regime_protocol.html","🧭 Regime Protocol"),
        ("daily_testing.html", "🧪 Daily Testing"),
        ("daily_testing_commodities.html","🛢 Daily Testing · Commodities"),
        ("weekly_testing.html", "🗓 Weekly Ideas"),
        ("weekly_spreads.html", "🧩 Weekly Spreads"),
        ("ratio_regime.html",  "🔀 Fade vs Momentum"),
        ("stretch_lab.html",   "📏 MA Stretch Lab"),
        ("gap_regime.html",    "🕳 Gap-Open Regime"),
        ("reversal_band.html", "🔻 Reversal Band"),
        ("range_close.html",   "🕯 Range-Close Reversals"),
        ("semi_top5.html",     "🚀 Top-5 Days · Semis & Memory"),
        ("best_trades.html",   "🎛 Best Trades")]),
    ("TRADING IDEAS", None, [
        ("sector_compass.html","🧭 Sector Compass"),
        ("trigger_portal.html","⚡ Trigger Portal"),
        ("large_movers.html",  "📊 Large Movers"),
        ("smh_ew.html",        "🔬 SMH Equal-Weight"),
        ("high_low_breaks.html","🚀 High/Low Breaks"),
        ("touch_go.html",      "🎯 65d Touch & Go"),
        ("outside_reversal.html","🔀 Outside Reversals"),
        ("outside_reversal_day.html","🔄 Outside-Day 65d"),
        ("reversal_trend.html","🔃 Reversal + Trend"),
        ("dip_buy.html",       "🪤 Dip Buy"),
        ("soybean_storm.html", "🌾 Soybean STORM"),
        ("iwd_island.html",    "🏝 IWD Island-Top"),
        ("pltr_washout.html",  "🟣 PLTR Washout"),
        ("rvx_duration.html",  "🌊 RVX Duration"),
        ("pairs.html",         "Pairs / Spread Lab"),
        ("ai_infra_brief.html","⚡ AI Infra Washout"),
        ("rl_setups.html",     "RL — Twin Setups"),
        ("meta_qqq.html",      "META / QQQ"),
        ("lly_echo.html",      "LLY — Echo"),
        ("mdy_spy.html",       "MDY / SPY"),
        ("psce_ijr.html",      "PSCE / IJR"),
        ("spmo_spyv.html",     "SPMO / SPYV"),
        ("spy_rsp.html",       "SPY / RSP")]),
    ("COMMODITIES", None, [
        ("commodities.html",              "🛢 Commodity Board"),
        ("commodities.html#spdsec",       "🗓 Calendar Spreads")]),
    ("RESEARCH NOTES", None, [
        ("methodology_long_bias.html", "Why the Book Leans Long"),
        ("methodology_edge_filter.html", "Before & After the Edge Filter"),
        ("note_momentum_fusion.html", "📝 Momentum Fusion · STORM")]),
    ("MA STRETCH",    "ma_stretch.html", []),
    ("STUDIES",       "studies.html",    []),
    ("UPDATES",       "updates.html",    []),
    ("THEMATIC",      None, [
        ("ai_degross.html",    "⚡ AI De-Grossing"),
        ("dollar_regime.html", "Dollar Regime"),
        ("macro_divergence.html", "💹 2Y × Russell Divergence"),
        ("rareearth.html",     "Rare Earths & G7"),
        ("space.html",         "SpaceX Ecosystem"),
        ("dispersion.html",    "DSPX Dispersion")]),
    ("ANALYTICS",     None, [
        ("macro.html",         "Macro Correlation"),
        ("squeeze.html",       "Squeeze Screener"),
        ("squeeze_shorts.html","🔻 Short Screen"),
        ("hedge.html",         "Hedge Designer"),
        ("news.html",          "News & Feeds")]),
]

def _build_research_nav_html(active_group: str, active_label: str = "") -> str:
    """Standalone Research-site nav (Trading Ideas / MA Stretch / Thematic /
    Analytics) — the front-door nav that replaces the ETF-breadth dropdowns on
    every research page. Reuses the shared _NAV_CSS / aqn-* system. active_group
    is one of OVERVIEW / TRADING IDEAS / MA STRETCH / THEMATIC / ANALYTICS."""
    groups = []
    _DISP = {"TESTING": "WORKSHOP"}       # display label only (2026-10-11): the testing pages are the Flash Report's workshop
    for name, toplink, items in _RESEARCH_NAV:
        here = (name == active_group)
        item_html = ""
        for href, label in items:
            cls = "aqn-item" + (" aqn-on" if (here and label == active_label) else "")
            item_html += f'<a class="{cls}" href="{href}">{label}</a>'
        if toplink:   # OVERVIEW / MA STRETCH — a plain link, no dropdown
            top = f'<a href="{toplink}" class="aqn-top" style="text-decoration:none">{_DISP.get(name, name)}</a>'
        else:
            top = f'<span class="aqn-top">{_DISP.get(name, name)} <span class="aqn-caret">▼</span></span>'
        menu = f'<div class="aqn-menu">{item_html}</div>' if items else ""
        groups.append(f'<div class="aqn-group{" aqn-here" if here else ""}" tabindex="0">{top}{menu}</div>')
    crumb = f'<span class="aqn-crumb">{_DISP.get(active_group, active_group).title()}{" · " + active_label if active_label else ""}</span>'
    return (f'<nav class="aq-nav"><style>{_NAV_CSS}</style>'
            f'{"".join(groups)}{crumb}</nav>')


def _aq_chrome_header(title: str, sub: str) -> str:
    """Standard teal Alpha Query page header + brand stripes, self-contained
    (embedded CSS, scoped aqh-* classes) for use on research/study pages."""
    css = (
    "@import url('https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap');"
    "header.aq-chrome{background:#1B7A6E;position:relative;overflow:hidden}"
    "header.aq-chrome::before,header.aq-chrome::after{content:'';position:absolute;"
    "top:50%;transform:translateY(-50%);width:160px;height:160px;border-radius:50%;"
    "pointer-events:none;box-shadow:0 0 0 12px rgba(255,255,255,.06),"
    "0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}"
    "header.aq-chrome::before{left:-50px}header.aq-chrome::after{right:-50px}"
    ".aqh-inner{padding:16px 28px 13px;position:relative;z-index:1;display:flex;"
    "align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}"
    ".aqh-logo{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;line-height:1;font-weight:700;text-transform:uppercase;letter-spacing:2px}"
    ".aqh-right{text-align:right}"
    ".aqh-title{font-size:15px;font-weight:600;color:rgba(255,255,255,.92)}"
    ".aqh-sub{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}"
    ".aqh-s1{height:4px;background:#D4580A}.aqh-s2{height:3px;background:#E8A838}"
    "@media(max-width:640px){.aqh-logo{font-size:24px}.aqh-right{text-align:left}}"
    )
    return (f'<header class="aq-chrome"><style>{css}</style>'
            f'<div class="aqh-inner"><span class="aqh-logo">Alpha Query</span>'
            f'<div class="aqh-right"><div class="aqh-title">{title}</div>'
            f'<div class="aqh-sub">{sub}</div></div></div></header>'
            f'<div class="aqh-s1"></div><div class="aqh-s2"></div>')


def _aq_chrome_footer(meta: str) -> str:
    """Standard orange AQ footer, self-contained, for research/study pages."""
    return ('<footer class="aqf"><style>footer.aqf{background:#D4580A;color:#fff;'
            'text-align:center;padding:11px 20px;font-size:11px;line-height:1.6}'
            '</style>Alpha Query &nbsp;·&nbsp; For Professional Distribution '
            f'&nbsp;·&nbsp; Confidential &nbsp;·&nbsp; {meta}</footer>')


def _fig_ad_lines_with_spx(history: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    """A/D lines with index overlay on each cumulative panel."""
    has_spx  = "SPX" in history.columns
    idx_name = _ETF_IDX_NAME.get(etf_label.upper(), etf_label)
    mkt_name = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.40, 0.35, 0.25],
        vertical_spacing=0.04,
        specs=[[{"secondary_y": has_spx}],
               [{"secondary_y": has_spx}],
               [{"secondary_y": False}]],
        subplot_titles=["Weighted Cumulative A/D" + (f" + {idx_name}" if has_spx else ""),
                        "Regular Cumulative A/D"  + (f" + {idx_name}" if has_spx else ""),
                        "Daily Readings"],
    )
    dates = _dates(history)

    for row, col, color, name in [
        (1, "CumW", COL_BLUE,   "Weighted Cumul."),
        (2, "CumR", COL_ORANGE, "Regular Cumul."),
    ]:
        fig.add_trace(go.Scatter(x=dates, y=_safe_list(history[col]),
                                 name=name, line=dict(color=color, width=1.5)),
                      row=row, col=1, secondary_y=False)
        if has_spx:
            fig.add_trace(go.Scatter(x=dates, y=_safe_list(history["SPX"]),
                                     name=f"{idx_name} (indexed)",
                                     line=dict(color="#888888", width=1.0, dash="dot"),
                                     opacity=0.7, showlegend=(row == 1)),
                          row=row, col=1, secondary_y=True)

    daily_w = _safe_list(history["DailyW"])
    daily_r = _safe_list(history["DailyR"])
    fig.add_trace(go.Bar(x=dates, y=daily_w, name="Daily Weighted",
                         marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in daily_w],
                         showlegend=False), row=3, col=1)
    fig.add_trace(go.Bar(x=dates, y=daily_r, name="Daily Regular",
                         marker_color=[COL_TEAL if (v or 0) >= 0 else COL_ORANGE for v in daily_r],
                         showlegend=False, opacity=0.6), row=3, col=1)

    layout = _layout(title=f"{mkt_name} Advance-Decline Lines", height=750)
    if has_spx:
        layout["yaxis2"] = dict(title=f"{idx_name} Index", showgrid=False, color="#888888",
                                overlaying="y", side="right")
        layout["yaxis4"] = dict(title=f"{idx_name} Index", showgrid=False, color="#888888",
                                overlaying="y3", side="right")
    fig.update_layout(**layout)
    return fig


def _fig_attribution(prices: pd.DataFrame, weights: pd.Series,
                     history: pd.DataFrame, top_n: int = 25) -> go.Figure:
    """
    Two-panel attribution waterfall:
      Top    — Breadth Attribution  (direction × weight)
      Bottom — Return Attribution   (weight × % change)
    """
    common = prices.columns.intersection(weights.index)
    p = prices[common].dropna(how="all").tail(2)
    w = weights[common]
    if len(p) < 2:
        return go.Figure()

    latest  = p.index[-1].strftime("%Y-%m-%d")
    daily_w = history["DailyW"].iloc[-1]

    # ── Breadth attribution ───────────────────────────────────────────────────
    chg     = p.iloc[1] - p.iloc[0]
    sign    = chg.apply(lambda x: 1 if x > 0 else (-1 if x < 0 else 0))
    b_contrib = (sign * w).dropna()
    top_b   = b_contrib.abs().nlargest(top_n).index
    bc      = b_contrib[top_b].sort_values()

    # ── Return attribution ────────────────────────────────────────────────────
    pct_chg   = ((p.iloc[1] / p.iloc[0]) - 1) * 100
    r_contrib = (w * pct_chg).dropna()
    top_r     = r_contrib.abs().nlargest(top_n).index
    rc        = r_contrib[top_r].sort_values()

    # ── Build figure ──────────────────────────────────────────────────────────
    fig = make_subplots(
        rows=2, cols=1,
        subplot_titles=[
            f"Breadth Attribution — Direction × Weight  "
            f"(who moved the A/D needle?)",
            f"Return Attribution — Weight × % Change  "
            f"(who drove the index P&L?)",
        ],
        vertical_spacing=0.14,
    )

    # Panel 1 — Breadth
    fig.add_trace(go.Bar(
        y=bc.index.tolist(),
        x=bc.values.tolist(),
        orientation="h",
        name="Breadth",
        marker_color=[COL_GREEN if v >= 0 else COL_RED for v in bc.values],
        text=[f"{v:+.4f}" for v in bc.values],
        textposition="outside",
        hovertemplate="%{y}: %{x:+.4f} wt<extra></extra>",
    ), row=1, col=1)

    # Panel 2 — Return
    fig.add_trace(go.Bar(
        y=rc.index.tolist(),
        x=rc.values.tolist(),
        orientation="h",
        name="Return",
        marker_color=[COL_GREEN if v >= 0 else COL_RED for v in rc.values],
        text=[f"{v:+.3f}%" for v in rc.values],
        textposition="outside",
        hovertemplate="%{y}: %{x:+.3f}%<extra></extra>",
    ), row=2, col=1)

    fig.update_xaxes(title_text="Weight contribution (±index weight)", showgrid=True,
                     gridcolor=GRID, zeroline=True, zerolinecolor=MUTED,
                     row=1, col=1)
    fig.update_xaxes(title_text="Return contribution (index wt × % chg)",
                     showgrid=True, gridcolor=GRID, zeroline=True, zerolinecolor=MUTED,
                     row=2, col=1)
    fig.update_yaxes(showgrid=False, autorange=True, tickfont=dict(size=10))

    fig.update_layout(**_layout(
        title=f"Daily Attribution — Top {top_n} Contributors  ({latest})  "
              f"│  Weighted A/D: {daily_w:+.2f}",
        height=max(900, top_n * 30 * 2 + 200),
        showlegend=False,
    ))
    return fig


def _fig_ma_breadth(history: pd.DataFrame) -> go.Figure:
    needed = ["MA50W", "MA200W", "MA50U", "MA200U"]
    if any(c not in history.columns for c in needed):
        return go.Figure()
    df    = history.dropna(subset=needed)
    dates = _dates(df)
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.35, 0.35, 0.30],
        vertical_spacing=0.05,
        subplot_titles=[
            "Cap-Weighted: % of Index Weight Above MA",
            "Equal-Weight: % of Stocks Above MA",
            "Divergence: Cap-Weight minus Equal-Weight (50d MA)",
        ],
    )
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["MA50W"]),
                             name="Above 50d MA (wt)", line=dict(color=COL_BLUE, width=1.5)), row=1, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["MA200W"]),
                             name="Above 200d MA (wt)", line=dict(color=COL_ORANGE, width=1.5, dash="dash")), row=1, col=1)
    fig.add_hline(y=50, line_dash="dot", line_color=MUTED, row=1, col=1)

    fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["MA50U"]),
                             name="Above 50d MA (EW)", line=dict(color=COL_BLUE, width=1.5)), row=2, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["MA200U"]),
                             name="Above 200d MA (EW)", line=dict(color=COL_ORANGE, width=1.5, dash="dash")), row=2, col=1)
    fig.add_hline(y=50, line_dash="dot", line_color=MUTED, row=2, col=1)

    div  = (df["MA50W"] - df["MA50U"]).rolling(10).mean()
    divl = _safe_list(div)
    fig.add_trace(go.Bar(x=dates, y=divl, name="Divergence (10d MA)",
                         marker_color=[COL_BLUE if (v or 0) >= 0 else COL_ORANGE for v in divl],
                         showlegend=False), row=3, col=1)

    fig.update_layout(**_layout(title="% Above Key Moving Averages", height=750,
                                 yaxis=dict(range=[0, 100]),
                                 yaxis2=dict(range=[0, 100])))
    return fig


def _fig_divergence(history: pd.DataFrame) -> go.Figure:
    df = history.copy()
    if "DivOsc" not in df.columns:
        n = 500
        df["DivOsc"] = df["DailyW"] - (df["DailyR"] / n * 100)
    df["DivOscCum"] = df["DivOsc"].cumsum()

    cum_w     = df["CumW"] - df["CumW"].iloc[0]
    cum_r_pct = (df["CumR"] - df["CumR"].iloc[0]) / 500 * 100
    dates     = _dates(df)

    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.38, 0.32, 0.30],
        vertical_spacing=0.05,
        subplot_titles=[
            "Weighted vs Equal-Weight Cumulative A/D",
            "Daily Divergence (W minus EW, scaled)",
            "Cumulative Divergence",
        ],
    )
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(cum_w),
                             name="Weighted Cumul.", line=dict(color=COL_BLUE, width=1.5)), row=1, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(cum_r_pct),
                             name="Equal-Weight Cumul. (scaled)", line=dict(color=COL_ORANGE, width=1.5, dash="dash")), row=1, col=1)

    div_l = _safe_list(df["DivOsc"])
    ma20  = _safe_list(df["DivOsc"].rolling(20).mean())
    fig.add_trace(go.Bar(x=dates, y=div_l, name="Daily Divergence",
                         marker_color=[COL_BLUE if (v or 0) >= 0 else COL_ORANGE for v in div_l],
                         showlegend=False), row=2, col=1)
    fig.add_trace(go.Scatter(x=dates, y=ma20, name="20d MA",
                             line=dict(color=TEXT, width=1.1, dash="dot")), row=2, col=1)

    cum_div = _safe_list(df["DivOscCum"])
    fig.add_trace(go.Scatter(x=dates, y=cum_div, name="Cumulative Divergence",
                             line=dict(color=COL_PURPLE, width=1.5),
                             fill="tozeroy", fillcolor="rgba(188,140,255,0.08)"), row=3, col=1)

    fig.update_layout(**_layout(title="Breadth Divergence Oscillator", height=750))
    return fig


def _fig_thrust(history: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    df        = history.copy()
    roll_mean = df["DailyW"].rolling(20).mean()
    roll_std  = df["DailyW"].rolling(20).std()
    upper2    = roll_mean + 2 * roll_std
    lower2    = roll_mean - 2 * roll_std
    roll10    = df["DailyW"].rolling(10).sum()
    dates     = _dates(df)
    idx_name  = _ETF_IDX_NAME.get(etf_label.upper(), etf_label)

    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.40, 0.35, 0.25],
        vertical_spacing=0.05,
        subplot_titles=[
            "Cumulative Weighted A/D",
            "Daily Reading with ±2σ Bands",
            "10-Day Rolling Sum",
        ],
    )
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["CumW"]),
                             name="Weighted Cumul.", line=dict(color=COL_BLUE, width=1.5)), row=1, col=1)
    if "SPX" in df.columns:
        fig.add_trace(go.Scatter(x=dates, y=_safe_list(df["SPX"]),
                                 name=f"{idx_name} (indexed)",
                                 line=dict(color=MUTED, width=1.0, dash="dot"),
                                 opacity=0.6), row=1, col=1)

    daily_w = _safe_list(df["DailyW"])
    fig.add_trace(go.Bar(x=dates, y=daily_w, name="Daily W",
                         marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in daily_w],
                         showlegend=False), row=2, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(upper2),
                             name="+2σ", line=dict(color=COL_GREEN, width=0.8, dash="dash")), row=2, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(lower2),
                             name="-2σ", line=dict(color=COL_RED,   width=0.8, dash="dash")), row=2, col=1)
    fig.add_trace(go.Scatter(x=dates, y=_safe_list(roll_mean),
                             name="20d MA", line=dict(color=TEXT,    width=0.9, dash="dot")), row=2, col=1)

    roll10_l = _safe_list(roll10)
    fig.add_trace(go.Bar(x=dates, y=roll10_l, name="10d Sum",
                         marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in roll10_l],
                         showlegend=False), row=3, col=1)

    fig.update_layout(**_layout(title="Thrust-Annotated Weighted A/D", height=750))
    return fig


def _fig_rrg(history: pd.DataFrame, trail: int = 8) -> go.Figure:
    from weighted_ad import SECTOR_SHORT, SECTOR_COLORS
    sect_labels = [s for s in SECTOR_SHORT.values() if f"S_{s}_Cum" in history.columns]
    if len(sect_labels) < 2:
        return go.Figure()

    weekly = history[[f"S_{s}_Cum" for s in sect_labels] + (["CumW"] if "CumW" in history.columns else [])].resample("W-FRI").last().dropna(how="all")
    if len(weekly) < trail + 5:
        return go.Figure()

    colors = SECTOR_COLORS[:len(sect_labels)]
    ref    = weekly["CumW"] if "CumW" in weekly.columns else weekly[[f"S_{s}_Cum" for s in sect_labels]].mean(axis=1)
    ref_s  = ref.rolling(10, min_periods=1).mean()

    rs_data = {}
    for s in sect_labels:
        col  = f"S_{s}_Cum"
        ss   = weekly[col].rolling(10, min_periods=1).mean()
        rs   = 100 * (ss / ref_s.replace(0, float("nan")))
        rs_n = (rs - rs.mean()) / (rs.std() or 1) * 10 + 100
        roc  = rs_n.diff(1)
        roc_n= (roc - roc.mean()) / (roc.std() or 1) * 10 + 100
        rs_data[s] = {"rs": rs_n, "roc": roc_n}

    fig = go.Figure()
    tail_weeks = min(trail, len(weekly) - 1)

    for s, col in zip(sect_labels, colors):
        rs  = rs_data[s]["rs"].dropna()
        roc = rs_data[s]["roc"].dropna()
        idx = rs.index.intersection(roc.index)
        if len(idx) < 2:
            continue
        xs = rs[idx].values
        ys = roc[idx].values
        # Trail
        t_xs = xs[-tail_weeks:]
        t_ys = ys[-tail_weeks:]
        for i in range(len(t_xs) - 1):
            a = 0.2 + 0.7 * (i / max(len(t_xs) - 1, 1))
            fig.add_trace(go.Scatter(
                x=t_xs[i:i+2], y=t_ys[i:i+2],
                mode="lines", line=dict(color=col, width=2),
                opacity=a, showlegend=False, hoverinfo="skip",
            ))
        # Arrow marker + dot
        fig.add_trace(go.Scatter(
            x=[xs[-1]], y=[ys[-1]], mode="markers+text",
            marker=dict(color=col, size=10, symbol="circle",
                        line=dict(color="white", width=1)),
            text=[s], textposition="top right",
            textfont=dict(color=col, size=10),
            name=s, legendgroup=s,
        ))

    fig.add_vline(x=100, line_dash="solid", line_color=MUTED, line_width=1, opacity=0.5)
    fig.add_hline(y=100, line_dash="solid", line_color=MUTED, line_width=1, opacity=0.5)
    fig.update_layout(**_layout(
        title="Relative Rotation Graph — GICS Sectors (Weekly Breadth)",
        height=650,
        xaxis=dict(title="RS-Ratio  (>100 = outpacing index)"),
        yaxis=dict(title="RS-Momentum  (>100 = strengthening)"),
        annotations=[
            dict(x=103, y=103, text="LEADING",   showarrow=False, font=dict(size=11, color=COL_GREEN),  xref="x", yref="y"),
            dict(x=97,  y=103, text="IMPROVING",  showarrow=False, font=dict(size=11, color=COL_BLUE),   xref="x", yref="y"),
            dict(x=97,  y=97,  text="LAGGING",    showarrow=False, font=dict(size=11, color=COL_RED),    xref="x", yref="y"),
            dict(x=103, y=97,  text="WEAKENING",  showarrow=False, font=dict(size=11, color=COL_ORANGE), xref="x", yref="y"),
        ],
    ))
    return fig


def _fig_scorecard(history: pd.DataFrame) -> go.Figure:
    from weighted_ad import SECTOR_SHORT
    sect_labels = [s for s in SECTOR_SHORT.values() if f"S_{s}" in history.columns]
    if not sect_labels:
        return go.Figure()

    import math as _math
    rows_today, rows_5d, rows_20d, rows_cum, rows_trend = [], [], [], [], []
    for s in sect_labels:
        col     = f"S_{s}"
        cum_col = f"S_{s}_Cum"
        series  = history[col].dropna()
        if series.empty:
            rows_today.append(None); rows_5d.append(None)
            rows_20d.append(None);   rows_cum.append(None)
            rows_trend.append("—")
            continue
        today  = series.iloc[-1]
        avg5   = series.tail(5).mean()
        avg20  = series.tail(20).mean()
        cum    = history[cum_col].dropna().iloc[-1] if cum_col in history.columns else None
        if len(series) >= 10:
            prior5 = series.iloc[-10:-5].mean()
            trend  = "▲" if avg5 > prior5 + 0.5 else ("▼" if avg5 < prior5 - 0.5 else "►")
        else:
            trend = "—"
        rows_today.append(round(today, 1))
        rows_5d.append(round(avg5, 1))
        rows_20d.append(round(avg20, 1))
        rows_cum.append(round(cum, 1) if cum is not None else None)
        rows_trend.append(trend)

    def _color_col(vals, vmax=15):
        out = []
        for v in vals:
            if v is None or (isinstance(v, float) and _math.isnan(v)):
                out.append(PLOT)
            elif v > 0:
                intensity = min(v / vmax, 1.0)
                r = int(0x16 + (0x3f - 0x16) * intensity)
                g = int(0x1b + (0xb9 - 0x1b) * intensity)
                b = int(0x22 + (0x50 - 0x22) * intensity)
                out.append(f"rgb({r},{g},{b})")
            else:
                intensity = min(-v / vmax, 1.0)
                r = int(0x16 + (0xf8 - 0x16) * intensity)
                g = int(0x1b + (0x51 - 0x1b) * intensity)
                b = int(0x22 + (0x49 - 0x22) * intensity)
                out.append(f"rgb({r},{g},{b})")
        return out

    def _fmt(vals, suffix=""):
        return [("—" if v is None else f"{v:+.1f}{suffix}") for v in vals]

    sector_col_color = [PLOT] * len(sect_labels)
    trend_col_color  = [PLOT] * len(sect_labels)

    fig = go.Figure(go.Table(
        header=dict(
            values=["<b>Sector</b>", "<b>Today</b>", "<b>5d Avg</b>",
                    "<b>20d Avg</b>", "<b>Cum A/D</b>", "<b>Trend</b>"],
            fill_color="#2d333b",
            align="center",
            font=dict(color=TEXT, size=12),
            line_color=GRID,
        ),
        cells=dict(
            values=[
                sect_labels,
                _fmt(rows_today),
                _fmt(rows_5d),
                _fmt(rows_20d),
                _fmt(rows_cum),
                rows_trend,
            ],
            fill_color=[
                sector_col_color,
                _color_col(rows_today),
                _color_col(rows_5d),
                _color_col(rows_20d),
                _color_col(rows_cum, vmax=50),
                trend_col_color,
            ],
            align="center",
            font=dict(color=TEXT, size=11),
            line_color=GRID,
            height=28,
        ),
    ))
    fig.update_layout(**_layout(
        title=f"Sector Breadth Scorecard  ({history.index[-1].date()})",
        height=max(400, len(sect_labels) * 35 + 120),
        margin=dict(l=20, r=20, t=55, b=20),
    ))
    return fig


# ── analysis chart builders ───────────────────────────────────────────────────

_REGIME_COLORS = {
    "Expansion":    "#3fb950",   # green  — trend rising + daily positive
    "Distribution": "#f0883e",   # orange — trend falling + daily positive (fading rally)
    "Contraction":  "#f85149",   # red    — trend falling + daily negative
    "Recovery":     "#58a6ff",   # blue   — trend rising  + daily negative (dip absorbed)
}


def _classify_regime(history: pd.DataFrame, window: int = 10) -> pd.Series:
    """
    4-state breadth regime based on:
      - cumulative breadth trend  (10-day change in CumW)
      - sign of the daily reading (DailyW)
    """
    cum_trend = history["CumW"].diff(window)
    daily     = history["DailyW"]
    reg = pd.Series("Contraction", index=history.index, dtype=object)
    reg[(cum_trend >= 0) & (daily >= 0)] = "Expansion"
    reg[(cum_trend <  0) & (daily >= 0)] = "Distribution"
    reg[(cum_trend <  0) & (daily <  0)] = "Contraction"
    reg[(cum_trend >= 0) & (daily <  0)] = "Recovery"
    return reg


def _fig_breadth_regime(history: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    """
    2-panel regime-classified breadth view.
      Top:    Cumulative breadth + ETF price; background shaded by regime
      Bottom: Daily breadth bars colored by regime; regime legend chips
    """
    mkt_name = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    idx_name = _ETF_IDX_NAME.get(etf_label.upper(), etf_label)
    has_spx  = "SPX" in history.columns
    regimes  = _classify_regime(history)
    dates    = _dates(history)

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.58, 0.42],
        vertical_spacing=0.06,
        specs=[[{"secondary_y": has_spx}],
               [{"secondary_y": False}]],
        subplot_titles=[
            "Cumulative Breadth  (background = regime)" + (f"  +  {idx_name}" if has_spx else ""),
            "Daily Weighted Breadth  (bar color = regime)",
        ],
    )

    # ── Panel 1 ───────────────────────────────────────────────────────────────
    fig.add_trace(go.Scatter(
        x=dates, y=_safe_list(history["CumW"]),
        name="Cumul. Breadth", line=dict(color=COL_BLUE, width=1.8),
    ), row=1, col=1, secondary_y=False)
    fig.add_hline(y=0, row=1, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)

    if has_spx:
        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(history["SPX"]),
            name=f"{idx_name} (indexed)", opacity=0.55,
            line=dict(color=MUTED, width=1.0, dash="dot"),
        ), row=1, col=1, secondary_y=True)
        fig.update_yaxes(title_text=idx_name, secondary_y=True, row=1, col=1,
                         showgrid=False, color=MUTED)

    # Regime background shading — group consecutive same-regime spans
    cur_reg, start_i = regimes.iloc[0], 0
    for i in range(1, len(regimes)):
        if regimes.iloc[i] != cur_reg:
            fig.add_vrect(x0=dates[start_i], x1=dates[i - 1], row=1, col=1,
                          fillcolor=_REGIME_COLORS[cur_reg],
                          opacity=0.11, layer="below", line_width=0)
            cur_reg, start_i = regimes.iloc[i], i
    fig.add_vrect(x0=dates[start_i], x1=dates[-1], row=1, col=1,
                  fillcolor=_REGIME_COLORS[cur_reg],
                  opacity=0.11, layer="below", line_width=0)

    # ── Panel 2 ───────────────────────────────────────────────────────────────
    daily_w = _safe_list(history["DailyW"])
    fig.add_trace(go.Bar(
        x=dates, y=daily_w, name="Daily Breadth",
        marker_color=[_REGIME_COLORS[r] for r in regimes],
        showlegend=False,
    ), row=2, col=1)
    fig.add_hline(y=0, row=2, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)

    # Regime legend chips
    for reg, col in _REGIME_COLORS.items():
        fig.add_trace(go.Scatter(
            x=[None], y=[None], mode="markers",
            marker=dict(color=col, size=11, symbol="square"),
            name=reg,
        ), row=1, col=1, secondary_y=False)

    fig.update_layout(**_layout(title=f"{mkt_name} — Breadth Regime Map", height=750))
    return fig


def _fig_breadth_zscore(history: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    """
    3-panel z-score + Bollinger band view of daily breadth.
      Top:    Cumulative breadth with rolling ±2σ Bollinger bands
      Middle: Z-score time series with ±1 / ±2σ reference bands
      Bottom: Daily breadth bars heat-mapped by z-score intensity
    """
    mkt_name = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    df       = history.copy()
    roll     = 20

    df["z_mean"] = df["DailyW"].rolling(roll).mean()
    df["z_std"]  = df["DailyW"].rolling(roll).std()
    df["zscore"] = (df["DailyW"] - df["z_mean"]) / df["z_std"].replace(0, np.nan)

    cum_roll      = df["CumW"].rolling(roll)
    df["bb_up2"]  = cum_roll.mean() + 2 * cum_roll.std()
    df["bb_lo2"]  = cum_roll.mean() - 2 * cum_roll.std()
    df["bb_mid"]  = cum_roll.mean()
    dates         = _dates(df)

    def _zcol(z):
        if z is None or (isinstance(z, float) and math.isnan(z)): return MUTED
        if z >  2: return COL_GREEN
        if z >  1: return COL_TEAL
        if z < -2: return COL_RED
        if z < -1: return COL_ORANGE
        return MUTED

    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.38, 0.38, 0.24],
        vertical_spacing=0.05,
        subplot_titles=[
            f"Cumulative Breadth  +  ±2σ Bollinger Bands  (rolling {roll}d)",
            f"Daily Breadth Z-Score  (rolling {roll}d  ·  bands at ±1σ and ±2σ)",
            "Daily Breadth  —  bar intensity = z-score magnitude",
        ],
    )

    # Panel 1 — Bollinger bands on cumulative
    fig.add_trace(go.Scatter(
        x=dates, y=_safe_list(df["bb_up2"]), name="+2σ",
        line=dict(color=COL_ORANGE, width=0.9, dash="dash"),
    ), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=dates, y=_safe_list(df["bb_lo2"]), name="−2σ",
        line=dict(color=COL_ORANGE, width=0.9, dash="dash"),
        fill="tonexty", fillcolor="rgba(240,136,62,0.07)",
    ), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=dates, y=_safe_list(df["bb_mid"]), name=f"{roll}d MA",
        line=dict(color=MUTED, width=0.9, dash="dot"),
    ), row=1, col=1)
    fig.add_trace(go.Scatter(
        x=dates, y=_safe_list(df["CumW"]), name="Cumul. Breadth",
        line=dict(color=COL_BLUE, width=1.8),
    ), row=1, col=1)

    # Panel 2 — Z-score
    for y0, y1, col in [(1, 2, COL_GREEN), (2, 5, COL_GREEN),
                         (-2, -1, COL_RED), (-5, -2, COL_RED)]:
        alpha = 0.06 if abs(y0) == 1 else 0.11
        fig.add_hrect(y0=y0, y1=y1, row=2, col=1,
                      fillcolor=col, opacity=alpha, line_width=0)
    for y_val, style in [(2, "dash"), (1, "dot"), (-1, "dot"), (-2, "dash")]:
        fig.add_hline(y=y_val, row=2, col=1,
                      line_dash=style,
                      line_color=COL_ORANGE if abs(y_val) == 2 else MUTED,
                      line_width=0.8)
    fig.add_trace(go.Scatter(
        x=dates, y=_safe_list(df["zscore"]), name="Z-Score",
        line=dict(color=COL_PURPLE, width=1.6),
    ), row=2, col=1)
    fig.add_hline(y=0, row=2, col=1, line_dash="solid", line_color=MUTED, line_width=0.5)

    # Panel 3 — heat-mapped daily bars
    z_vals  = df["zscore"].tolist()
    daily_w = _safe_list(df["DailyW"])
    fig.add_trace(go.Bar(
        x=dates, y=daily_w, name="Daily",
        marker_color=[_zcol(z) for z in z_vals],
        showlegend=False,
    ), row=3, col=1)
    fig.add_hline(y=0, row=3, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)

    fig.update_layout(**_layout(
        title=f"{mkt_name} — Breadth Z-Score & Bollinger Bands", height=820,
    ))
    return fig


def _fig_cross_etf_breadth(histories: dict) -> go.Figure:
    """
    Cross-ETF breadth divergence chart.
    histories: {etf_label: pd.DataFrame}  — SPY should be present for spread panels.
      Panel 1: Normalised cumulative breadth (all anchored to a common start)
      Panel 2: Daily breadth line per ETF
      Panel 3: Breadth spread vs SPY (each ETF minus SPY cumulative)
    """
    if not histories:
        return go.Figure()

    _etf_colors = {"SPY": COL_BLUE, "QQQ": COL_ORANGE, "SMH": COL_PURPLE,
                   "MTUM": COL_TEAL, "DRAM": COL_GREEN}

    # Align all histories to a shared DatetimeIndex
    cum_df   = pd.DataFrame({k: v["CumW"]   for k, v in histories.items()}).sort_index()
    daily_df = pd.DataFrame({k: v["DailyW"] for k, v in histories.items()}).sort_index()

    first_valid = cum_df.dropna(how="all").index[0]
    cum_norm    = (cum_df - cum_df.loc[first_valid]).ffill()
    dates       = cum_df.index.strftime("%Y-%m-%d").tolist()
    spy_cum     = cum_norm.get("SPY")

    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True,
        row_heights=[0.42, 0.30, 0.28],
        vertical_spacing=0.05,
        subplot_titles=[
            "Normalised Cumulative Breadth  (all anchored to common start date)",
            "Daily Weighted Breadth per ETF",
            "Breadth Spread vs SPY  (ETF cumulative breadth − SPY cumulative breadth)",
        ],
    )

    # Panel 1
    for etf in cum_norm.columns:
        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(cum_norm[etf]),
            name=etf, line=dict(color=_etf_colors.get(etf, MUTED), width=1.7),
        ), row=1, col=1)
    fig.add_hline(y=0, row=1, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)

    # Panel 2
    for etf in daily_df.columns:
        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(daily_df[etf]),
            name=etf, line=dict(color=_etf_colors.get(etf, MUTED), width=1.2),
            showlegend=False,
        ), row=2, col=1)
    fig.add_hline(y=0, row=2, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)

    # Panel 3 — spreads vs SPY
    if spy_cum is not None:
        for etf in cum_norm.columns:
            if etf == "SPY":
                continue
            spread = _safe_list(cum_norm[etf] - spy_cum)
            fig.add_trace(go.Scatter(
                x=dates, y=spread, name=f"{etf} − SPY",
                line=dict(color=_etf_colors.get(etf, MUTED), width=1.5),
            ), row=3, col=1)
        fig.add_hline(y=0, row=3, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)

    fig.update_layout(**_layout(
        title="Cross-ETF Breadth Divergence  ·  SPY · QQQ · SMH · MTUM",
        height=820,
    ))
    return fig


def _fig_weekly_scorecard_tbl(histories: dict) -> go.Figure:
    """
    Multi-ETF weekly breadth scorecard as a colour-coded Plotly table.
    histories: {etf_label: pd.DataFrame}
    """
    import math as _math

    rows_data = []
    for etf, hist in histories.items():
        if hist.empty:
            continue
        dw = hist["DailyW"].dropna()
        if len(dw) < 5:
            continue
        this_w    = dw.tail(5)
        prior_w   = dw.iloc[-10:-5] if len(dw) >= 10 else dw.head(5)
        this_avg  = float(this_w.mean())
        prior_avg = float(prior_w.mean())
        this_sum  = float(this_w.sum())
        mean252   = float(dw.tail(252).mean())
        std252    = float(dw.tail(252).std()) or 1.0
        zscore    = (this_avg - mean252) / std252
        trend     = "▲" if this_avg > prior_avg + 0.5 else ("▼" if this_avg < prior_avg - 0.5 else "►")
        cum_now   = float(hist["CumW"].dropna().iloc[-1])
        as_of     = hist.index[-1].strftime("%b %d")
        rows_data.append((etf, this_avg, prior_avg, this_avg - prior_avg,
                          this_sum, zscore, trend, cum_now, as_of))

    if not rows_data:
        return go.Figure()

    def _cc(v, vmax=5):
        if v is None or (isinstance(v, float) and _math.isnan(v)): return PLOT
        intensity = min(abs(v) / vmax, 1.0)
        if v > 0:
            r = int(0x16 + (0x3f - 0x16) * intensity)
            g = int(0x1b + (0xb9 - 0x1b) * intensity)
            b = int(0x22 + (0x50 - 0x22) * intensity)
        else:
            r = int(0x16 + (0xf8 - 0x16) * intensity)
            g = int(0x1b + (0x51 - 0x1b) * intensity)
            b = int(0x22 + (0x49 - 0x22) * intensity)
        return f"rgb({r},{g},{b})"

    def _f(v, d=2, s=""):
        return "—" if (v is None or (isinstance(v, float) and _math.isnan(v))) \
               else f"{v:+.{d}f}{s}"

    cols = list(zip(*rows_data))
    fig = go.Figure(go.Table(
        columnwidth=[60, 90, 90, 80, 80, 75, 50, 90, 65],
        header=dict(
            values=["<b>ETF</b>", "<b>Wk Avg</b>", "<b>Prev Wk</b>",
                    "<b>Change</b>", "<b>Wk Sum</b>", "<b>Z-Score</b>",
                    "<b>Trend</b>", "<b>Cum Breadth</b>", "<b>As Of</b>"],
            fill_color="#2d333b", align="center",
            font=dict(color=TEXT, size=12), line_color=GRID, height=34,
        ),
        cells=dict(
            values=[
                list(cols[0]),
                [_f(v) for v in cols[1]],
                [_f(v) for v in cols[2]],
                [_f(v) for v in cols[3]],
                [_f(v, 1) for v in cols[4]],
                [_f(v) for v in cols[5]],
                list(cols[6]),
                [_f(v, 0) for v in cols[7]],
                list(cols[8]),
            ],
            fill_color=[
                [PLOT] * len(rows_data),
                [_cc(v)      for v in cols[1]],
                [_cc(v)      for v in cols[2]],
                [_cc(v)      for v in cols[3]],
                [_cc(v, 10)  for v in cols[4]],
                [_cc(v, 2)   for v in cols[5]],
                [PLOT] * len(rows_data),
                [_cc(v, 100) for v in cols[7]],
                [PLOT] * len(rows_data),
            ],
            align="center", font=dict(color=TEXT, size=12),
            line_color=GRID, height=36,
        ),
    ))
    fig.update_layout(**_layout(
        title="Weekly Breadth Scorecard — All ETFs  (last 5 trading days)",
        height=max(300, len(rows_data) * 48 + 160),
        margin=dict(l=20, r=20, t=50, b=20),
    ))
    return fig


# ── macro correlation builders ───────────────────────────────────────────────

_MACRO_LABEL = {
    "SPY": "S&P 500", "GLD": "Gold",    "TLT": "Long Bonds",
    "HYG": "High Yield", "IWM": "Small Caps", "UUP": "US Dollar",
    "USO": "Oil",       "XLF": "Financials",  "XLE": "Energy",
}

_MACRO_PAIRS_WATCH = [        # shown in the rolling-correlation timeseries chart
    ("SPY", "GLD"),
    ("SPY", "TLT"),
    ("SPY", "HYG"),
    ("GLD", "UUP"),
    ("IWM", "SPY"),
    ("GLD", "TLT"),
]

_MACRO_ANOMALY_NOTES = {
    # ── Gold & Equities ──────────────────────────────────────────────────────
    ("SPY","GLD","high"): dict(
        heading="Gold &amp; Equities Rising Together",
        context=(
            "Historically, gold and US equities carry near-zero long-run correlation (≈+0.05). "
            "Sustained simultaneous rallies occur in three regimes: "
            "<b>1) Dollar debasement</b> — a weakening USD lifts all dollar-priced assets; "
            "<b>2) Peak liquidity expansion</b> — central-bank accommodation inflates financial and real assets alike; "
            "<b>3) Pre-stagflation positioning</b> — inflation expectations rising while nominal growth is still positive. "
            "This anomaly has historically resolved within 3–6 months, most often via an equity correction "
            "with gold maintaining gains (1987 pre-crash, late-2007, late-2019, the 2024–25 AI-peak cycle)."
        ),
        trades=[
            ("Long GLD / Short SPY ratio",
             "Buy GLD, short SPY equal-dollar. Profits if divergence resolves via equity weakness. "
             "Natural hedge for portfolios long equity at elevated multiples.",
             "GLD, SPY"),
            ("Long TIPS (TIP) / Short Nominal Bonds (IEF)",
             "If the joint rally reflects inflation fear, TIPS outperform nominal bonds on breakeven expansion. "
             "Classic stagflation hedge inside fixed income.",
             "TIP, IEF"),
            ("Buy Volatility — VIX calls / Long UVXY",
             "Equity vol is suppressed when stocks and gold rally together. "
             "Buying cheap vol is asymmetric insurance; historically the resolution is sharp.",
             "UVXY, VXX"),
        ],
        sources=[
            ("Erb &amp; Harvey (2013)", "The Golden Dilemma", "Financial Analysts Journal 69(4)"),
            ("World Gold Council", "Gold as a Strategic Asset", "world-gold-council.org/research"),
            ("BIS Quarterly Review", "Gold, the Dollar and the Global Economy", "bis.org/research"),
        ],
    ),
    ("SPY","GLD","low"): dict(
        heading="Gold Surging as Equities Correct — Classic Safe Haven",
        context=(
            "A strong negative correlation between gold and equities — gold surging as stocks fall — "
            "is the textbook flight-to-safety regime. This pattern appeared prominently in 2008–09, "
            "the 2011 EU debt crisis, and the 2020 COVID shock. "
            "Gold outperformance during equity drawdowns signals peak stress; "
            "historically markets recover within 6–12 months once a policy response materialises. "
            "The gold safe-haven premium tends to mean-revert once systemic risk subsides."
        ),
        trades=[
            ("Buy SPY on gold-equity correlation extreme",
             "The 60-day SPY/GLD correlation reaching –0.50 or below has historically "
             "marked contrarian equity entry points. Fade gold overextension.",
             "SPY, GLD"),
            ("Long IWM / Short GLD",
             "Small caps recover fastest from risk-off extremes when credit stabilises. "
             "Short gold to fund the recovery trade.",
             "IWM, GLD"),
            ("Sell Volatility / Buy SPY on VIX spike",
             "Peak fear in the gold safe-haven regime coincides with VIX extremes; "
             "shorting realised vol historically profitable after regime peak.",
             "SPY, SVXY"),
        ],
        sources=[
            ("Baur &amp; McDermott (2010)", "Is Gold a Safe Haven?", "Journal of Banking &amp; Finance 32(8)"),
            ("Hillier, Draper &amp; Faff (2006)", "Do Precious Metals Shine?", "Financial Analysts Journal"),
            ("IMF Working Paper WP/10/30", "Gold as Inflation Hedge and Safe Haven", "imf.org/publications"),
        ],
    ),
    # ── Stocks & Bonds ───────────────────────────────────────────────────────
    ("SPY","TLT","low"): dict(
        heading="Stocks &amp; Bonds Falling Together — Stagflation / Liquidation",
        context=(
            "The stock-bond negative correlation (≈–0.35 long-run) is the bedrock of balanced-portfolio theory. "
            "When both fall simultaneously, the correlation flips positive — one of the most destructive regime "
            "changes in markets. Root causes: "
            "<b>1) Stagflation</b> — rising inflation destroys bond duration while threatening equity multiples; "
            "<b>2) Forced deleveraging</b> — risk-parity and 60/40 portfolios must sell both; "
            "<b>3) Central-bank credibility loss</b> — markets doubt the Fed can contain inflation without recession. "
            "This was the dominant 2022 regime. Commodities are the only traditional asset class "
            "that outperforms in both inflation and growth-slowdown environments simultaneously."
        ),
        trades=[
            ("Long Broad Commodity Basket (DBC)",
             "Hard assets — energy, metals, agricultural — outperform when both financial assets reprice. "
             "DBC or PDBC provide broad commodity exposure without excessive futures roll costs.",
             "DBC, GSG"),
            ("Long Energy (XLE) / Short Long Bonds (TLT)",
             "Energy equities are a natural inflation hedge while bond duration loses value. "
             "Directly captures the stagflation spread.",
             "XLE, TLT"),
            ("Long TIPS (TIP) / Short Nominal Duration (IEF)",
             "Real yields fall less than nominal in stagflation; "
             "TIPS outperform as inflation breakevens expand.",
             "TIP, IEF"),
        ],
        sources=[
            ("Ilmanen (2022)", "Investing Amid Low Expected Returns — Ch. 8", "Wiley Finance"),
            ("AQR Capital Management", "The Stock-Bond Correlation (2023)", "aqr.com/insights"),
            ("Federal Reserve Bank of NY", "Why the Stock-Bond Correlation Varies", "newyorkfed.org/research"),
        ],
    ),
    ("SPY","TLT","high"): dict(
        heading="Stocks &amp; Bonds Rising Together — Peak Goldilocks",
        context=(
            "Joint stock-bond rallies are historically rare and unstable. They cluster around: "
            "<b>1) Falling-inflation soft landings</b> where rate cuts support both asset classes; "
            "<b>2) Post-crisis recoveries</b> backed by QE (2009–10, 2020–21). "
            "The regime resolves when inflation re-accelerates (breaking the bond rally) or "
            "growth falters (breaking the equity rally). "
            "Rate volatility (MOVE index) is typically suppressed during Goldilocks — "
            "making it a cheap entry point for rate-vol strategies."
        ),
        trades=[
            ("Buy Rate Volatility — Swaptions / MOVE-linked",
             "SRVIX or MOVE-linked products are priced cheaply in Goldilocks. "
             "Buying rate vol is asymmetric insurance when both bonds and stocks rally.",
             "Rate swaptions (OTC), TPVG"),
            ("Steepen the Yield Curve (Long TLT / Underweight IEF)",
             "Bull flatteners characterise Goldilocks; positioning for re-steepening "
             "profits when growth or inflation diverges from consensus.",
             "TLT, IEF"),
            ("Rotate to Quality Factor (QUAL / SPLV)",
             "Reduce cyclical beta by rotating SPY exposure to quality/low-vol; "
             "outperforms as the Goldilocks cycle matures and eventually breaks.",
             "QUAL, SPLV"),
        ],
        sources=[
            ("Research Affiliates", "Stock-Bond Correlation Regimes (Arnott et al.)", "researchaffiliates.com"),
            ("BlackRock Investment Institute", "The New Investment Regime (2022)", "blackrock.com/research"),
            ("Federal Reserve H.15 Releases", "Selected Interest Rate Data", "federalreserve.gov"),
        ],
    ),
    # ── Credit vs Equities ───────────────────────────────────────────────────
    ("SPY","HYG","low"): dict(
        heading="Credit Warning — High Yield Diverging from Equities",
        context=(
            "High-yield bonds (HYG) and equities (SPY) are normally tightly correlated (≈+0.75) "
            "as both reflect corporate earnings power and risk appetite. "
            "When HYG lags or falls while SPY holds, it signals credit stress that equity "
            "markets have not yet priced. "
            "This credit-equity divergence has preceded equity corrections in every post-2000 instance, "
            "with a median lead time of 6–8 weeks. "
            "Notable precursors: 2007 mortgage-credit divergence, 2015 energy-credit blowout, 2018 Q4 sell-off."
        ),
        trades=[
            ("Buy SPY Put Spreads",
             "HYG-equity divergence makes equity puts relatively cheap (vol suppressed). "
             "Put spreads offer defined-cost protection ahead of the inevitable equity repricing.",
             "SPY (put options)"),
            ("Long LQD Puts / CDS Protection",
             "Direct credit protection that profits as IG spreads widen. "
             "More capital-efficient than equity puts for expressing credit stress.",
             "LQD (puts), CDX IG"),
            ("Rotate Equity to Defensives (XLP / XLV)",
             "Reduce cyclical equity risk: Consumer Staples and Health Care are least "
             "affected by credit-market tightening and hold value in drawdowns.",
             "XLP, XLV"),
        ],
        sources=[
            ("Gilchrist &amp; Zakrajsek (2012)", "Credit Spreads and Business Cycle Fluctuations",
             "American Economic Review 102(4)"),
            ("BIS Paper No. 87", "Credit, Financial Conditions and Macroeconomic Stability", "bis.org/research"),
            ("FRED — St. Louis Fed", "ICE BofA HY Option-Adjusted Spread",
             "fred.stlouisfed.org/series/BAMLH0A0HYM2"),
        ],
    ),
    # ── Gold & Dollar ────────────────────────────────────────────────────────
    ("GLD","UUP","high"): dict(
        heading="Gold &amp; US Dollar Rising Together — Global Flight to Safety",
        context=(
            "Gold is priced in US dollars, so the two assets normally carry a strong negative "
            "correlation (≈–0.40). When both rally simultaneously, it signals demand for safety "
            "in multiple currencies at once — a sign of: "
            "<b>1) Global geopolitical shock</b> hitting non-USD currencies most; "
            "<b>2) US fiscal-sustainability concerns</b> — markets hedging both the dollar AND real assets; "
            "<b>3) Dollar liquidity stress</b> — a global dollar shortage driving USD higher while gold rises "
            "as an alternative reserve asset. "
            "Notable occurrences: Lehman aftermath (2008), March 2020 COVID shock, Q3 2022."
        ),
        trades=[
            ("Long EM Local Currency Bonds (EMLC)",
             "EM currencies are the primary losers when both USD and gold spike. "
             "Buying EMLC on the anomaly peak profits from normalization of the USD/EM spread.",
             "EMLC, EBND"),
            ("Long Gold Miners (GDX) vs. Spot Gold (GLD)",
             "GDX typically underperforms GLD during USD spikes; "
             "when the anomaly resolves, miners recover faster as the dollar normalises.",
             "GDX, GLD"),
            ("Short Dollar via UDN (Inverse Dollar ETF)",
             "The positive gold/dollar correlation is self-limiting — "
             "the dollar eventually weakens once the stress event passes.",
             "UDN, FXE"),
        ],
        sources=[
            ("World Gold Council", "Gold Hub Research — Correlations", "world-gold-council.org"),
            ("IMF Article IV", "International Reserve Composition Data", "imf.org/external/datamapper"),
            ("BIS Quarterly Review", "Dollar Liquidity in Global Markets", "bis.org/research"),
        ],
    ),
    # ── Small Cap vs Large Cap ───────────────────────────────────────────────
    ("IWM","SPY","low"): dict(
        heading="Narrow Market — Mega-Cap Concentration Extreme",
        context=(
            "IWM (Russell 2000) and SPY (S&P 500) normally carry very high correlation (≈+0.87). "
            "Persistent divergence — large caps leading while small caps lag — signals a narrow, "
            "concentrated market driven by a handful of mega-cap names. "
            "Historical parallels: 1998–2000 tech bubble (Nasdaq soared; small caps lagged by 60%+), "
            "2023–24 AI-driven mega-cap dominance. "
            "The divergence resolves via either a correction in the concentrated mega-caps "
            "or a broadening rotation into the neglected smaller-cap universe."
        ),
        trades=[
            ("Long IWM / Short SPY Pair Trade",
             "Equal-dollar long small-cap / short large-cap captures size-premium mean reversion "
             "without market-direction exposure.",
             "IWM, SPY"),
            ("Long Equal-Weight S&amp;P (RSP) / Short Cap-Weight SPY",
             "Directly captures the concentration premium that historically normalises "
             "when breadth broadens; less volatile than the IWM/SPY pair.",
             "RSP, SPY"),
            ("Long Value (IWD) / Short Growth (IWF)",
             "Small-cap underperformance typically co-occurs with growth/value divergence; "
             "value trades cheap when small caps lag mega-cap growth.",
             "IWD, IWF"),
        ],
        sources=[
            ("Fama &amp; French (1992)", "The Cross-Section of Expected Stock Returns",
             "Journal of Finance 47(2)"),
            ("Israel, Laursen &amp; Richardson (2021)", "Is (Systematic) Value Investing Dead?",
             "AQR Insights — aqr.com/insights"),
            ("S&amp;P Dow Jones Indices", "S&amp;P 500 vs. S&amp;P Equal Weight historical spreads",
             "spglobal.com/spdji"),
        ],
    ),
}


def _compute_macro_rolling_corr(prices: pd.DataFrame,
                                 window: int = 60) -> pd.DataFrame:
    """Rolling pairwise correlations for all column pairs."""
    rets  = prices.pct_change().dropna()
    cols  = list(rets.columns)
    pairs = {}
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            pairs[f"{a}/{b}"] = rets[a].rolling(window).corr(rets[b])
    return pd.DataFrame(pairs)


def _detect_macro_anomalies(prices: pd.DataFrame,
                              window: int = 60,
                              lookback: int = 252,
                              z_thresh: float = 1.5) -> list:
    """
    Returns list of dicts for anomalous pairs sorted by |z_score| descending.
    Each dict: {pair, t1, t2, current_corr, z_score, direction, note}
    """
    rets   = prices.pct_change().dropna()
    cols   = list(rets.columns)
    result = []
    for i, t1 in enumerate(cols):
        for t2 in cols[i + 1:]:
            rc = rets[t1].rolling(window).corr(rets[t2]).dropna()
            if len(rc) < max(window, lookback // 4):
                continue
            current = float(rc.iloc[-1])
            hist    = rc.tail(lookback)
            mu      = float(hist.mean())
            sigma   = float(hist.std()) or 0.001
            z       = (current - mu) / sigma
            if abs(z) < z_thresh:
                continue
            direction = "high" if z > 0 else "low"
            note      = (_MACRO_ANOMALY_NOTES.get((t1, t2, direction))
                         or _MACRO_ANOMALY_NOTES.get((t2, t1, direction)))
            result.append(dict(pair=f"{t1}/{t2}", t1=t1, t2=t2,
                               current_corr=current, z_score=z,
                               direction=direction, note=note))
    return sorted(result, key=lambda x: abs(x["z_score"]), reverse=True)


def _fig_macro_heatmap(prices: pd.DataFrame, window: int = 60) -> go.Figure:
    """Rolling correlation heatmap across all macro assets (N×N matrix)."""
    rets  = prices.pct_change().dropna().tail(window)
    corr  = rets.corr()
    ticks = [_MACRO_LABEL.get(c, c) for c in corr.columns]

    fig = go.Figure(go.Heatmap(
        z=corr.values.tolist(),
        x=ticks, y=ticks,
        colorscale=[[0,"#f85149"],[0.5,"#FAFAF5"],[1,"#3fb950"]],
        zmid=0, zmin=-1, zmax=1,
        text=[[f"{v:.2f}" for v in row] for row in corr.values],
        texttemplate="%{text}",
        textfont=dict(size=11),
        hovertemplate="%{x} / %{y}: %{z:.3f}<extra></extra>",
        showscale=True,
        colorbar=dict(title="Correlation", tickvals=[-1,-0.5,0,0.5,1]),
    ))
    fig.update_layout(**_layout(
        title=f"Macro Asset Correlation Heatmap  (rolling {window}-day)",
        height=520,
        xaxis=dict(showgrid=False, tickfont=dict(size=11)),
        yaxis=dict(showgrid=False, tickfont=dict(size=11), autorange="reversed"),
        margin=dict(l=100, r=20, t=50, b=90),
    ))
    return fig


def _fig_macro_corr_timeseries(prices: pd.DataFrame, window: int = 60) -> go.Figure:
    """6-panel rolling correlation timeseries for key macro pairs with ±1σ/±2σ bands."""
    rets  = prices.pct_change().dropna()
    pairs = [p for p in _MACRO_PAIRS_WATCH
             if p[0] in rets.columns and p[1] in rets.columns][:6]
    n     = len(pairs)
    if n == 0:
        return go.Figure()

    rows = (n + 1) // 2
    fig  = make_subplots(rows=rows, cols=2, shared_xaxes=False,
                          vertical_spacing=0.09, horizontal_spacing=0.06,
                          subplot_titles=[
                              f"{_MACRO_LABEL.get(a,a)} / {_MACRO_LABEL.get(b,b)}"
                              for a, b in pairs
                          ])

    for idx, (t1, t2) in enumerate(pairs):
        r   = idx // 2 + 1
        c   = idx %  2 + 1
        rc  = rets[t1].rolling(window).corr(rets[t2]).dropna()
        mu  = rc.rolling(252, min_periods=60).mean()
        std = rc.rolling(252, min_periods=60).std()
        dates = rc.index.strftime("%Y-%m-%d").tolist()

        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(mu + 2*std), name="+2σ",
            line=dict(color=COL_RED, width=0.7, dash="dot"),
            showlegend=(idx == 0),
        ), row=r, col=c)
        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(mu - 2*std), name="-2σ",
            line=dict(color=COL_GREEN, width=0.7, dash="dot"),
            fill="tonexty", fillcolor="rgba(88,166,255,0.05)",
            showlegend=(idx == 0),
        ), row=r, col=c)
        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(mu), name="Hist. Avg",
            line=dict(color=MUTED, width=0.9, dash="dash"),
            showlegend=(idx == 0),
        ), row=r, col=c)
        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(rc),
            name=f"{t1}/{t2}",
            line=dict(color=COL_BLUE, width=1.7),
            showlegend=False,
        ), row=r, col=c)
        fig.add_hline(y=0, row=r, col=c,
                      line_dash="solid", line_color=MUTED, line_width=0.5, opacity=0.4)

    fig.update_layout(**_layout(
        title=f"Rolling {window}-Day Correlation  ·  Key Macro Pairs  (bands = historical ±2σ)",
        height=max(360, rows * 220),
    ))
    return fig


def _fig_macro_anomaly_bars(anomalies: list) -> go.Figure:
    """Horizontal bar chart of anomaly z-scores for detected macro correlation anomalies."""
    if not anomalies:
        return go.Figure()

    labels = [a["pair"] for a in anomalies]
    zscores= [a["z_score"] for a in anomalies]
    corrs  = [a["current_corr"] for a in anomalies]

    fig = go.Figure(go.Bar(
        y=labels,
        x=zscores,
        orientation="h",
        marker_color=[COL_RED if z > 0 else COL_GREEN for z in zscores],
        text=[f"corr={c:+.2f}  z={z:+.1f}σ" for c, z in zip(corrs, zscores)],
        textposition="outside",
        hovertemplate="%{y}<br>z-score: %{x:+.2f}σ<extra></extra>",
    ))
    fig.add_vline(x=1.5,  line_dash="dot", line_color=COL_ORANGE, line_width=1.0)
    fig.add_vline(x=-1.5, line_dash="dot", line_color=COL_ORANGE, line_width=1.0)
    fig.update_layout(**_layout(
        title="Correlation Anomaly Z-Scores  (|z| > 1.5σ = anomalous vs. trailing year)",
        height=max(320, len(anomalies) * 42 + 140),
        xaxis=dict(title="Z-Score  (standard deviations from 1-year rolling mean)",
                   showgrid=True, gridcolor=GRID, zeroline=True, zerolinecolor=MUTED),
        yaxis=dict(showgrid=False, tickfont=dict(size=11)),
        showlegend=False,
        margin=dict(l=80, r=80, t=50, b=50),
    ))
    return fig


def _macro_research_html(anomalies: list, as_of_date: str) -> str:
    """Generate the research-notes HTML section from detected anomalies."""
    _REG_CARD = "#FFFFFF"
    _HEAD_BG  = "#1B7A6E"
    sections  = []

    matched = [a for a in anomalies if a.get("note")][:6]  # show up to 6

    if not matched:
        return (
            '<div style="padding:24px 28px;background:#FFFDF0;font-size:13.5px;color:#7A5F45;">'
            'No statistically significant correlation anomalies detected in the current period. '
            'All monitored asset-pair correlations are within their historical norms. '
            'This itself can be a signal of a stable macro regime — '
            'watch for divergence from these baseline readings going forward.'
            '</div>'
        )

    for a in matched:
        n     = a["note"]
        t1, t2 = a["t1"], a["t2"]
        z     = a["z_score"]
        curr  = a["current_corr"]
        badge = ("⚠️ Unusually HIGH" if z > 0 else "⚠️ Unusually LOW") + f" correlation"
        badge_bg = "#FFF3CD" if z > 0 else "#D1ECF1"
        badge_col= "#856404" if z > 0 else "#0C5460"

        # Trade table rows
        trade_rows = ""
        for i, (name, desc, tickers) in enumerate(n["trades"]):
            row_bg = "#FFFFFF" if i % 2 == 0 else "#F7F0E0"
            trade_rows += f"""
              <tr style="background:{row_bg}">
                <td style="padding:8px 12px;font-weight:700;color:#1B7A6E;width:28%;
                           border-bottom:1px solid #E8D5B0">{name}</td>
                <td style="padding:8px 12px;color:#2C1A0A;border-bottom:1px solid #E8D5B0">{desc}</td>
                <td style="padding:8px 12px;font-family:monospace;font-size:12px;color:#D4580A;
                           white-space:nowrap;border-bottom:1px solid #E8D5B0">{tickers}</td>
              </tr>"""

        # Source list
        src_items = ""
        for auth, title, venue in n["sources"]:
            src_items += (f'<li style="margin-bottom:4px">'
                          f'<b>{auth}</b>. <i>{title}</i>. {venue}.</li>')

        sections.append(f"""
<div style="background:{_REG_CARD};border-radius:10px;border:1px solid #E8D5B0;
            margin-bottom:22px;overflow:hidden;box-shadow:0 2px 8px rgba(44,26,10,.06)">

  <div style="background:{_HEAD_BG};padding:14px 22px;display:flex;
              align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px">
    <div style="font-size:15px;font-weight:700;color:#fff">{n['heading']}</div>
    <div style="font-size:11.5px;font-weight:600;color:rgba(255,255,255,.75)">
      {_MACRO_LABEL.get(t1,t1)} / {_MACRO_LABEL.get(t2,t2)} &nbsp;·&nbsp;
      current r = {curr:+.2f} &nbsp;·&nbsp; z = {z:+.1f}σ
    </div>
  </div>

  <div style="padding:16px 22px 8px">
    <span style="display:inline-block;padding:4px 14px;border-radius:20px;font-size:12px;
                 font-weight:600;background:{badge_bg};color:{badge_col};
                 margin-bottom:12px">{badge}</span>
    <p style="font-size:13.5px;line-height:1.65;color:#2C1A0A;margin-bottom:16px">{n['context']}</p>

    <div style="font-size:11px;font-weight:800;color:#D4580A;text-transform:uppercase;
                letter-spacing:.6px;margin-bottom:8px">Trade Ideas for Normalization</div>
    <table style="width:100%;border-collapse:collapse;margin-bottom:16px;font-size:13px">
      <thead>
        <tr style="background:#2C1A0A">
          <th style="padding:9px 12px;text-align:left;color:#FFFDF0;font-size:11px;
                     text-transform:uppercase;letter-spacing:.4px">Strategy</th>
          <th style="padding:9px 12px;text-align:left;color:#FFFDF0;font-size:11px;
                     text-transform:uppercase;letter-spacing:.4px">Rationale</th>
          <th style="padding:9px 12px;text-align:left;color:#FFFDF0;font-size:11px;
                     text-transform:uppercase;letter-spacing:.4px">Instruments</th>
        </tr>
      </thead>
      <tbody>{trade_rows}</tbody>
    </table>

    <div style="font-size:11px;font-weight:800;color:#7A5F45;text-transform:uppercase;
                letter-spacing:.6px;margin-bottom:6px">Sources</div>
    <ul style="padding-left:18px;font-size:12px;color:#7A5F45;line-height:1.6;
               margin-bottom:14px">{src_items}</ul>
  </div>
</div>""")

    header = f"""
<div style="background:#F0E8D0;border-radius:8px;padding:14px 22px;margin-bottom:20px;
            border:1px solid #D4B896">
  <div style="font-size:14px;font-weight:700;color:#2C1A0A;margin-bottom:4px">
    {len(matched)} Anomalous Correlation{'s' if len(matched)!=1 else ''} Detected
    &nbsp;·&nbsp; <span style="color:#7A5F45;font-weight:400;font-size:12.5px">
    As of {as_of_date}</span>
  </div>
  <div style="font-size:12.5px;color:#7A5F45">
    Anomaly threshold: |z| ≥ 1.5σ vs. trailing 252-day rolling distribution of
    60-day pairwise correlations. Each anomaly is compared against its own historical
    baseline — the direction (high/low) determines the interpretation.
  </div>
</div>"""

    disclaimer = """
<div style="background:#fff;border-radius:8px;border:1px solid #E8D5B0;
            padding:14px 22px;margin-top:12px;font-size:11.5px;color:#7A5F45;line-height:1.6">
  <b style="color:#D4580A">Risk Disclosure</b> &nbsp;·&nbsp;
  The trade ideas above are analytical illustrations of how historically similar anomalies have
  resolved — they are <b>not investment recommendations</b>. Past correlation regimes do not
  guarantee future behaviour. All investing involves risk including possible loss of principal.
  Alpha Query is for informational purposes only.
</div>"""

    return header + "".join(sections) + disclaimer


# ── intraday chart builders ───────────────────────────────────────────────────

def _fig_intraday_breadth(breadth: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    """
    Two-panel intraday breadth chart:
      Top:    % index weight advancing (green) and declining (red) + ETF price overlay
      Bottom: Net weighted breadth bar per 15-min interval
    """
    idx_name = _ETF_IDX_NAME.get(etf_label.upper(), etf_label)
    mkt_name = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    has_etf  = "etf_price" in breadth.columns and breadth["etf_price"].notna().any()
    dates    = [t.strftime("%H:%M") for t in breadth.index]

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True,
        row_heights=[0.60, 0.40],
        vertical_spacing=0.06,
        specs=[[{"secondary_y": has_etf}],
               [{"secondary_y": False}]],
        subplot_titles=[
            f"% Index Weight Advancing vs Declining"
            + (f"  +  {idx_name} Price" if has_etf else ""),
            "Net Weighted Breadth (Advancing − Declining Weight %)",
        ],
    )

    adv = _safe_list(breadth["adv_w"])
    dec = _safe_list(breadth["dec_w"])

    fig.add_trace(go.Scatter(
        x=dates, y=adv, name="Advancing Wt %",
        line=dict(color=COL_GREEN, width=2),
        fill="tozeroy", fillcolor="rgba(63,185,80,0.18)",
    ), row=1, col=1, secondary_y=False)

    fig.add_trace(go.Scatter(
        x=dates, y=dec, name="Declining Wt %",
        line=dict(color=COL_RED, width=2),
        fill="tozeroy", fillcolor="rgba(248,81,73,0.18)",
    ), row=1, col=1, secondary_y=False)

    if has_etf:
        etf_s = breadth["etf_price"].dropna()
        etf_norm = (etf_s / etf_s.iloc[0] * 100) if not etf_s.empty else etf_s
        etf_dates = [t.strftime("%H:%M") for t in etf_s.index]
        fig.add_trace(go.Scatter(
            x=etf_dates, y=_safe_list(etf_norm),
            name=f"{idx_name} (indexed to open)",
            line=dict(color=MUTED, width=1.2, dash="dot"),
            opacity=0.75, showlegend=True,
        ), row=1, col=1, secondary_y=True)

    net = _safe_list(breadth["net_w"])
    fig.add_trace(go.Bar(
        x=dates, y=net, name="Net Weighted",
        marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in net],
        showlegend=False,
    ), row=2, col=1)
    fig.add_hline(y=0, row=2, col=1, line_dash="dash", line_color=MUTED, line_width=1)

    layout = _layout(
        title=f"{mkt_name} Intraday Weighted Breadth",
        height=620,
    )
    if has_etf:
        layout["yaxis2"] = dict(
            title=f"{idx_name} (indexed to open)", showgrid=False,
            color=MUTED, overlaying="y", side="right",
        )
    fig.update_layout(**layout)
    fig.update_xaxes(title_text="Time (ET)", row=2, col=1)
    return fig


def _fig_intraday_attribution(intraday_today: pd.DataFrame,
                               weights: pd.Series,
                               prev_close: pd.Series,
                               etf_label: str = "SPY",
                               top_n: int = 25) -> go.Figure:
    """
    Horizontal bar chart: top-N contributors to intraday index move.
    contribution = weight[ticker] × pct_chg_from_prev_close[ticker]
    Uses the most recent available 15-min bar.
    """
    from weighted_ad import SPX_COL as _SPX
    common = (intraday_today.columns
              .intersection(weights.index)
              .intersection(prev_close.index))
    if common.empty or intraday_today.empty:
        return go.Figure()

    latest_bar = intraday_today[common].dropna(how="all").iloc[-1]
    pc         = prev_close[common]
    pct_chg    = (latest_bar / pc - 1) * 100
    contrib    = (weights[common] * pct_chg).dropna()

    top_idx = contrib.abs().nlargest(top_n).index
    c       = contrib[top_idx].sort_values()

    latest_time = intraday_today.index[-1].strftime("%H:%M")

    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=c.index.tolist(),
        x=c.values.tolist(),
        orientation="h",
        marker_color=[COL_GREEN if v >= 0 else COL_RED for v in c.values],
        text=[f"{v:+.3f}%" for v in c.values],
        textposition="outside",
        hovertemplate="%{y}: %{x:+.3f}%<extra></extra>",
        showlegend=False,
    ))

    fig.update_layout(**_layout(
        title=(f"Intraday Attribution — Top {top_n} Contributors  "
               f"(as of {latest_time} ET)"),
        height=max(700, top_n * 26 + 200),
        xaxis=dict(
            title="Return contribution  (index weight × % change from prev close)",
            showgrid=True, gridcolor=GRID, zeroline=True, zerolinecolor=MUTED,
        ),
        yaxis=dict(showgrid=False, tickfont=dict(size=10)),
        showlegend=False,
    ))
    return fig


def _fig_intraday_scatter(breadth: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    """
    3-panel intraday breadth × price analysis:
      Top:    Scatter — cumulative breadth (x) vs ETF % from open (y), time-colored
      Middle: Dual-axis time series — breadth vs ETF price (divergence view)
      Bottom: Breadth Lead/Lag score — normalized breadth minus normalized price
                positive = breadth ahead of price (bullish setup)
                negative = price ahead of breadth (potential pullback)
    """
    mkt_name = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    idx_name = _ETF_IDX_NAME.get(etf_label.upper(), etf_label)
    has_etf  = "etf_price" in breadth.columns and breadth["etf_price"].notna().any()

    cum_w = breadth["cum_w"]
    dates = [t.strftime("%H:%M") for t in breadth.index]

    if has_etf:
        ep      = breadth["etf_price"].dropna()
        etf_pct = (ep / ep.iloc[0] - 1) * 100
        etf_pct = etf_pct.reindex(breadth.index)
    else:
        etf_pct = pd.Series(np.nan, index=breadth.index)

    # Time-of-day fraction [0=open … 1=close] for color
    t_arr  = breadth.index
    span   = max((t_arr[-1] - t_arr[0]).total_seconds(), 1)
    t_frac = [(t - t_arr[0]).total_seconds() / span for t in t_arr]

    # Normalized divergence: breadth_n - price_n  (both rescaled to ±100)
    w_max     = cum_w.abs().max() or 1
    p_max     = (etf_pct.abs().max() if has_etf else 1) or 1
    cum_w_n   = cum_w  / w_max * 100
    etf_pct_n = etf_pct / p_max * 100
    div_score = cum_w_n - etf_pct_n

    fig = make_subplots(
        rows=3, cols=1,
        row_heights=[0.42, 0.32, 0.26],
        vertical_spacing=0.08,
        specs=[[{}],
               [{"secondary_y": True}],
               [{}]],
        subplot_titles=[
            "Breadth vs Price Scatter  "
            "(each dot = one 15-min bar  ·  color = time of session)",
            f"Cumulative Breadth  vs  {idx_name} % from Open  "
            "(divergence view — gaps signal potential reversals)",
            "Breadth Lead / Lag Score  "
            "(+ = breadth running ahead of price → bullish  |  − = price ahead → caution)",
        ],
    )

    # ── Panel 1: Scatter ──────────────────────────────────────────────────────
    valid  = cum_w.notna() & etf_pct.notna()
    xs     = [v for v, ok in zip(cum_w.tolist(),   valid) if ok]
    ys     = [v for v, ok in zip(etf_pct.tolist(), valid) if ok]
    ts     = [v for v, ok in zip(t_frac,           valid) if ok]
    lbls   = [d for d, ok in zip(dates,            valid) if ok]

    fig.add_trace(go.Scatter(
        x=xs, y=ys,
        mode="markers+lines",
        marker=dict(
            color=ts,
            colorscale=[[0, "#4493f8"], [0.45, "#fcc419"], [1.0, "#f85149"]],
            size=9,
            line=dict(color="rgba(255,255,255,0.5)", width=0.5),
            colorbar=dict(
                title=dict(text="Time", side="right"),
                tickvals=[0, 0.5, 1],
                ticktext=["Open", "Mid", "Close"],
                len=0.33, y=0.79, thickness=11,
            ),
        ),
        line=dict(color="rgba(150,150,150,0.25)", width=0.8),
        text=lbls,
        hovertemplate=(
            "<b>%{text}</b><br>"
            f"Cum Breadth: %{{x:+.1f}}<br>"
            f"{idx_name}: %{{y:+.2f}}%"
            "<extra></extra>"
        ),
        showlegend=False,
    ), row=1, col=1)

    # Zero-line crosshairs
    fig.add_hline(y=0, row=1, col=1, line_dash="dash", line_color=MUTED, line_width=0.9)
    fig.add_vline(x=0, row=1, col=1, line_dash="dash", line_color=MUTED, line_width=0.9)

    # Regression line + correlation
    x_arr = np.array(xs, dtype=float)
    y_arr = np.array(ys, dtype=float)
    mask  = np.isfinite(x_arr) & np.isfinite(y_arr)
    if mask.sum() >= 4 and (x_arr[mask].max() - x_arr[mask].min()) > 0.01:
        coeffs = np.polyfit(x_arr[mask], y_arr[mask], 1)
        corr   = float(np.corrcoef(x_arr[mask], y_arr[mask])[0, 1])
        x_rng  = np.linspace(x_arr[mask].min(), x_arr[mask].max(), 80)
        y_rng  = np.polyval(coeffs, x_rng)
        fig.add_trace(go.Scatter(
            x=x_rng.tolist(), y=y_rng.tolist(), mode="lines",
            name=f"Regression  (r = {corr:+.2f})",
            line=dict(color=COL_ORANGE, width=1.8, dash="dot"),
        ), row=1, col=1)

    # ── Panel 2: Dual-axis time series ────────────────────────────────────────
    fig.add_trace(go.Scatter(
        x=dates, y=_safe_list(cum_w),
        name="Cumul. Breadth", line=dict(color=COL_BLUE, width=2),
    ), row=2, col=1, secondary_y=False)

    if has_etf:
        fig.add_trace(go.Scatter(
            x=dates, y=_safe_list(etf_pct),
            name=f"{idx_name} % from Open",
            line=dict(color=COL_ORANGE, width=2, dash="dash"),
        ), row=2, col=1, secondary_y=True)
        fig.update_yaxes(
            title_text=f"{idx_name} % from Open",
            secondary_y=True, row=2, col=1,
            showgrid=False, color=COL_ORANGE,
        )

    fig.add_hline(y=0, row=2, col=1, line_dash="dot", line_color=MUTED, line_width=0.8)

    # ── Panel 3: Lead/Lag score ───────────────────────────────────────────────
    div_l  = _safe_list(div_score)
    div_ma = _safe_list(div_score.rolling(3, min_periods=1).mean())

    fig.add_trace(go.Bar(
        x=dates, y=div_l, name="Lead/Lag",
        marker_color=[COL_BLUE if (v or 0) >= 0 else COL_RED for v in div_l],
        showlegend=False,
    ), row=3, col=1)
    fig.add_trace(go.Scatter(
        x=dates, y=div_ma, name="3-bar MA",
        line=dict(color=TEXT, width=1.4, dash="dot"),
    ), row=3, col=1)
    fig.add_hline(y=0, row=3, col=1, line_dash="dash", line_color=MUTED, line_width=0.9)

    fig.update_xaxes(title_text=f"Cumulative Net Breadth", row=1, col=1)
    fig.update_yaxes(title_text=f"{idx_name} % from Open", row=1, col=1)
    fig.update_xaxes(title_text="Time (ET)", row=3, col=1)
    fig.update_yaxes(title_text="Normalized Score (±100)", row=3, col=1)

    fig.update_layout(**_layout(
        title=f"{mkt_name} — Intraday Breadth × Price Analysis",
        height=900,
    ))
    return fig


def _fig_weekly_breadth(weekly: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    """
    3-panel Mon–Fri weekly breadth view:
      Top:    Cumulative breadth (left axis) + ETF % from week open (right axis)
      Middle: Net weighted breadth bars per 15-min interval; day boundaries marked
      Bottom: 4-bar (1-hour) rolling ETF return % bars + cumulative sum line
    """
    mkt_name  = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    idx_name  = _ETF_IDX_NAME.get(etf_label.upper(), etf_label)
    has_pct   = "etf_pct_week" in weekly.columns and weekly["etf_pct_week"].notna().any()
    has_roll4 = "roll4_ret"    in weekly.columns and weekly["roll4_ret"].notna().any()
    has_r4cum = "roll4_cum"    in weekly.columns and weekly["roll4_cum"].notna().any()

    dates = [t.strftime("%a %H:%M") for t in weekly.index]

    # Index positions where calendar date changes (= day boundaries)
    day_boundaries = [
        i for i in range(1, len(weekly))
        if weekly.index[i].date() != weekly.index[i - 1].date()
    ]

    fig = make_subplots(
        rows=3, cols=1,
        row_heights=[0.38, 0.32, 0.30],
        vertical_spacing=0.14,
        specs=[[{"secondary_y": has_pct}],
               [{"secondary_y": False}],
               [{"secondary_y": has_r4cum}]],
        subplot_titles=[
            f"Cumulative Breadth  |  {idx_name} % from Week Open",
            "Net Weighted Breadth  |  Each 15-min Bar",
            f"4-Bar (1-hr) Rolling Return  |  {idx_name}",
        ],
    )
    # Tighten subplot-title font so they sit neatly above each panel
    for ann in fig.layout.annotations:
        ann.font.size = 11

    # ── Panel 1: Cumulative breadth + ETF % from week open ───────────────────
    cum_l = _safe_list(weekly["cum_w"])
    fig.add_trace(go.Scatter(
        x=dates, y=cum_l, name="Cumul. Breadth (week)",
        line=dict(color=COL_BLUE, width=2),
        fill="tozeroy", fillcolor="rgba(88,166,255,0.08)",
    ), row=1, col=1, secondary_y=False)
    fig.add_hline(y=0, row=1, col=1, line_dash="dash", line_color=MUTED, line_width=0.9)

    if has_pct:
        pct_l = _safe_list(weekly["etf_pct_week"])
        fig.add_trace(go.Scatter(
            x=dates, y=pct_l, name=f"{idx_name} % from Mon Open",
            line=dict(color=COL_ORANGE, width=1.8, dash="dash"),
        ), row=1, col=1, secondary_y=True)
        fig.update_yaxes(title_text=f"{idx_name} %", secondary_y=True,
                         row=1, col=1, showgrid=False, color=COL_ORANGE)
    fig.update_yaxes(title_text="Cumul. Net Breadth", secondary_y=False, row=1, col=1)

    # ── Panel 2: Net breadth bars + day separators ───────────────────────────
    net_l = _safe_list(weekly["net_w"])
    fig.add_trace(go.Bar(
        x=dates, y=net_l, name="Net Breadth",
        marker_color=[COL_GREEN if (v or 0) >= 0 else COL_RED for v in net_l],
        showlegend=False,
    ), row=2, col=1)
    fig.add_hline(y=0, row=2, col=1, line_dash="dot", line_color=MUTED, line_width=0.8)

    # Day-boundary vertical lines on panel 2 (drawn at the first bar of each new day)
    for bi in day_boundaries:
        if 0 < bi < len(dates):
            fig.add_vline(
                x=dates[bi], row=2, col=1,
                line_dash="solid", line_color=GRID,
                line_width=2, opacity=0.85,
            )
    fig.update_yaxes(title_text="Net Breadth", row=2, col=1)

    # ── Panel 3: 4-bar rolling ETF return + cumulative ───────────────────────
    if has_roll4:
        r4_l = _safe_list(weekly["roll4_ret"])
        fig.add_trace(go.Bar(
            x=dates, y=r4_l, name="4-bar (1-hr) Return %",
            marker_color=[COL_TEAL if (v or 0) >= 0 else COL_ORANGE for v in r4_l],
            showlegend=False,
        ), row=3, col=1, secondary_y=False)
        fig.add_hline(y=0, row=3, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)
        fig.update_yaxes(title_text="1-hr Return %", secondary_y=False, row=3, col=1)

        if has_r4cum:
            r4cum_l = _safe_list(weekly["roll4_cum"])
            fig.add_trace(go.Scatter(
                x=dates, y=r4cum_l, name="Cumul. 4-bar Return",
                line=dict(color=COL_PURPLE, width=1.8),
            ), row=3, col=1, secondary_y=True)
            fig.update_yaxes(title_text="Cumul. Return %", secondary_y=True,
                             row=3, col=1, showgrid=False, color=COL_PURPLE)
    else:
        # Placeholder when no ETF price data available
        fig.add_trace(go.Scatter(
            x=dates, y=[None] * len(dates), name="no data",
            showlegend=False,
        ), row=3, col=1)

    fig.update_xaxes(title_text="Time (ET)", row=3, col=1)
    fig.update_layout(**_layout(
        title=f"{mkt_name} — Mon–Fri Weekly Breadth View",
        height=900,
    ))
    return fig


def _fig_intraday_open_close(breadth: pd.DataFrame, etf_label: str = "SPY") -> go.Figure:
    """
    Compare opening-bar breadth vs latest-bar breadth intraday.
      Panel 1: Grouped bars — Open vs Latest for Adv %, Dec %, Net % (snapshot)
      Panel 2: Adv % and Dec % area evolution with opening-bar reference lines
      Panel 3: Cumulative net breadth with Open / Latest markers
    """
    mkt_name  = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    if breadth.empty or len(breadth) < 2:
        return go.Figure()

    first     = breadth.iloc[0]
    last      = breadth.iloc[-1]
    times     = [t.strftime("%H:%M") for t in breadth.index]
    open_time = breadth.index[0].strftime("%H:%M")
    last_time = breadth.index[-1].strftime("%H:%M")

    adv_open, adv_late = float(first["adv_w"]), float(last["adv_w"])
    dec_open, dec_late = float(first["dec_w"]), float(last["dec_w"])
    net_open, net_late = float(first["net_w"]), float(last["net_w"])

    fig = make_subplots(
        rows=3, cols=1,
        row_heights=[0.30, 0.38, 0.32],
        vertical_spacing=0.10,
        subplot_titles=[
            f"Snapshot — Open ({open_time}) vs Latest ({last_time})  ·  Adv / Dec / Net Weight %",
            "Intraday Evolution  —  Advancing & Declining Weight %",
            "Cumulative Net Breadth  —  full session",
        ],
    )

    # ── Panel 1: Grouped bar snapshot ────────────────────────────────────────
    cats   = ["Advancing Wt %", "Declining Wt %", "Net Breadth"]
    open_v = [adv_open, dec_open, net_open]
    late_v = [adv_late, dec_late, net_late]

    fig.add_trace(go.Bar(
        x=cats, y=open_v, name=f"Open ({open_time})",
        marker_color=COL_TEAL, opacity=0.80,
        text=[f"{v:+.1f}" for v in open_v], textposition="outside",
    ), row=1, col=1)
    fig.add_trace(go.Bar(
        x=cats, y=late_v, name=f"Latest ({last_time})",
        marker_color=COL_ORANGE, opacity=0.90,
        text=[f"{v:+.1f}" for v in late_v], textposition="outside",
    ), row=1, col=1)
    fig.update_xaxes(showgrid=False, type="category", row=1, col=1)

    # ── Panel 2: Adv/Dec area evolution with opening reference lines ─────────
    adv_l = _safe_list(breadth["adv_w"])
    dec_l = _safe_list(breadth["dec_w"])

    fig.add_trace(go.Scatter(
        x=times, y=adv_l, name="Adv Wt %",
        line=dict(color=COL_GREEN, width=2),
        fill="tozeroy", fillcolor="rgba(63,185,80,0.15)",
    ), row=2, col=1)
    fig.add_trace(go.Scatter(
        x=times, y=dec_l, name="Dec Wt %",
        line=dict(color=COL_RED, width=2),
        fill="tozeroy", fillcolor="rgba(248,81,73,0.15)",
    ), row=2, col=1)
    # Opening-bar dotted reference lines
    fig.add_hline(y=adv_open, row=2, col=1,
                  line_dash="dot", line_color=COL_GREEN, line_width=1.2, opacity=0.50)
    fig.add_hline(y=dec_open, row=2, col=1,
                  line_dash="dot", line_color=COL_RED,   line_width=1.2, opacity=0.50)

    # ── Panel 3: Cumulative breadth with Open / Latest markers ───────────────
    cum_l = _safe_list(breadth["cum_w"])
    fig.add_trace(go.Scatter(
        x=times, y=cum_l, name="Cumul. Breadth",
        line=dict(color=COL_BLUE, width=2),
        fill="tozeroy", fillcolor="rgba(88,166,255,0.08)",
    ), row=3, col=1)
    fig.add_hline(y=0, row=3, col=1, line_dash="dash", line_color=MUTED, line_width=0.8)

    # Mark opening and latest points
    if cum_l and cum_l[0] is not None:
        fig.add_trace(go.Scatter(
            x=[times[0]], y=[cum_l[0]],
            name=f"Open ({open_time})  {cum_l[0]:+.2f}",
            mode="markers", marker=dict(color=COL_TEAL, size=13, symbol="circle"),
        ), row=3, col=1)
    if cum_l and cum_l[-1] is not None:
        fig.add_trace(go.Scatter(
            x=[times[-1]], y=[cum_l[-1]],
            name=f"Latest ({last_time})  {cum_l[-1]:+.2f}",
            mode="markers", marker=dict(color=COL_ORANGE, size=13, symbol="diamond"),
        ), row=3, col=1)

    fig.update_xaxes(title_text="Time (ET)", row=3, col=1)
    fig.update_layout(**_layout(
        title=f"{mkt_name} — Intraday Open vs Close Breadth Comparison",
        height=850,
        barmode="group",
    ))
    return fig


def export_html_intraday_aq(breadth: pd.DataFrame,
                              weights: pd.Series,
                              intraday_today: pd.DataFrame,
                              prev_close: pd.Series,
                              etf_label: str = "SPY",
                              out: Path = None,
                              refresh_minutes: int = 15,
                              weekly_breadth: "pd.DataFrame | None" = None) -> Path:
    """
    Alpha Query branded intraday breadth page.
    Auto-refreshes every refresh_minutes via <meta http-equiv='refresh'>.
    Tabs: Intraday Breadth | Attribution
    """
    WEB_DIR.mkdir(exist_ok=True)
    etf_up   = etf_label.upper()
    mkt_name = _ETF_MKT_NAME.get(etf_up, etf_label)
    idx_name = _ETF_IDX_NAME.get(etf_up, etf_label)

    if out is None:
        out = {
            "SPY": WEB_DIR / "intraday.html",
            "QQQ": WEB_DIR / "qqq_intraday.html",
            "SMH": WEB_DIR / "smh_intraday.html",
        }.get(etf_up, WEB_DIR / f"{etf_up.lower()}_intraday.html")

    def aq(fig):
        return _to_aq_theme(fig)

    fig_breadth  = aq(_fig_intraday_breadth(breadth, etf_label=etf_up))
    fig_attr     = aq(_fig_intraday_attribution(intraday_today, weights, prev_close,
                                                etf_label=etf_up))
    fig_scatter  = aq(_fig_intraday_scatter(breadth, etf_label=etf_up))
    fig_weekly   = (aq(_fig_weekly_breadth(weekly_breadth, etf_label=etf_up))
                    if weekly_breadth is not None and not weekly_breadth.empty
                    else None)
    fig_oc       = aq(_fig_intraday_open_close(breadth, etf_label=etf_up))

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    div_breadth  = to_div(fig_breadth,  "chart-intraday")
    div_attr     = to_div(fig_attr,     "chart-attr")
    div_scatter  = to_div(fig_scatter,  "chart-scatter")
    div_weekly   = (to_div(fig_weekly,  "chart-weekly")
                    if fig_weekly is not None
                    else "<p style='padding:30px;color:#7A5F45;font-size:14px'>"
                         "Weekly data not yet available — check back once the full week has data.</p>")
    div_oc       = to_div(fig_oc, "chart-oc")

    # ── stats bar ────────────────────────────────────────────────────────────
    last   = breadth.iloc[-1]  if not breadth.empty else None
    as_of  = breadth.index[-1].strftime("%H:%M ET") if not breadth.empty else "—"

    def _pct(v, d=1):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return "—"
        return f"{v:.{d}f}%"

    def _sgn(v, d=1):
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return "—"
        sign = "+" if v >= 0 else ""
        return f"{sign}{v:.{d}f}"

    adv_w  = float(last["adv_w"]) if last is not None else float("nan")
    dec_w  = float(last["dec_w"]) if last is not None else float("nan")
    net_w  = float(last["net_w"]) if last is not None else float("nan")

    etf_pct = float("nan")
    if last is not None and "etf_price" in breadth.columns:
        ep = breadth["etf_price"].dropna()
        if len(ep) >= 2:
            etf_pct = (float(ep.iloc[-1]) / float(ep.iloc[0]) - 1) * 100

    stats_cards = [
        ("As of",               as_of,           "",                                    "Eastern Time"),
        ("Adv. Weight",         _pct(adv_w),     "aq-pos",                              "vs prev close"),
        ("Dec. Weight",         _pct(dec_w),     "aq-neg",                              "vs prev close"),
        ("Net Weighted",        _sgn(net_w),     "aq-pos" if net_w >= 0 else "aq-neg", "adv minus dec"),
        (f"{idx_name} Session", _pct(etf_pct, 2),"aq-pos" if etf_pct >= 0 else "aq-neg","vs session open"),
    ]
    stats_html = '<div class="aq-stats">'
    for label, value, cls, sub in stats_cards:
        stats_html += (
            f'\n      <div class="aq-stat-card">'
            f'<div class="aq-stat-label">{label}</div>'
            f'<div class="aq-stat-value {cls}">{value}</div>'
            f'<div class="aq-stat-sub">{sub}</div>'
            f'</div>'
        )
    stats_html += "\n    </div>"

    # ── nav bar ───────────────────────────────────────────────────────────────
    nav_html = _build_nav_html(etf_up, "● Live")

    # ── tabs / sections ───────────────────────────────────────────────────────
    _div_map = {
        "intraday": div_breadth,
        "attr":     div_attr,
        "scatter":  div_scatter,
        "weekly":   div_weekly,
        "oc":       div_oc,
    }
    tabs = [
        ("intraday", "Intraday Breadth"),
        ("attr",     "Attribution"),
        ("scatter",  "Breadth × Price"),
        ("weekly",   "Weekly View"),
        ("oc",       "Open vs Close"),
    ]
    tabs_html = "\n".join(
        f'  <button class="aq-tab{"  aq-tab-active" if i == 0 else ""}" '
        f'onclick="show(\'{tid}\',this)">{label}</button>'
        for i, (tid, label) in enumerate(tabs)
    )
    sections_html = "\n".join(
        f'<div id="sec-{tid}" class="aq-section{"  aq-section-active" if i == 0 else ""}">'
        f'<div class="aq-chart-wrap">{_div_map[tid]}</div></div>'
        for i, (tid, _) in enumerate(tabs)
    )

    updated      = _fmt_stamp()
    refresh_secs = refresh_minutes * 60

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta http-equiv="refresh" content="{refresh_secs}">
<title>Alpha Query — {etf_up} Live Intraday Breadth</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}}
.aq-header::before{{left:-50px}}.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-pulse{{display:inline-block;width:8px;height:8px;background:#3fb950;border-radius:50%;
  margin-right:5px;vertical-align:middle;
  animation:pulse 2s infinite}}
@keyframes pulse{{0%,100%{{opacity:1;transform:scale(1)}}50%{{opacity:.4;transform:scale(1.4)}}}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
.aq-tabs{{display:flex;flex-wrap:wrap;background:#fff;
  border-bottom:2px solid #E8D5B0;padding:0 16px;gap:0}}
.aq-tab{{padding:10px 15px;cursor:pointer;border:none;background:none;
  color:#7A5F45;font-size:12.5px;border-bottom:3px solid transparent;
  transition:.15s;white-space:nowrap}}
.aq-tab:hover{{color:#1B7A6E}}
.aq-tab-active{{color:#1B7A6E!important;border-bottom-color:#1B7A6E!important;font-weight:600}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:16px 20px;background:#FFFDF0}}
.aq-section-active{{position:static;visibility:visible}}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;margin-bottom:16px;box-shadow:0 1px 5px rgba(44,26,10,.07)}}
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
@media(max-width:640px){{
  .aq-logo{{font-size:26px}}.aq-stat-card{{min-width:45%}}.aq-tab{{padding:8px 10px;font-size:11.5px}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">{etf_up} {mkt_name} — Live Intraday Breadth</div>
      <div class="aq-sub">
        <span class="aq-pulse"></span>Auto-refreshes every {refresh_minutes} min
        &nbsp;·&nbsp; Last updated {updated}
      </div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;·&nbsp; For Professional Distribution &nbsp;·&nbsp; Confidential
  &nbsp;·&nbsp; Data: {etf_up} Holdings + yfinance intraday
  &nbsp;·&nbsp; Refreshes every {refresh_minutes} minutes
</footer>

{stats_html}

<nav class="aq-tabs">
{tabs_html}
</nav>

{sections_html}

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}")
    return out


# ── holdings chart builders ───────────────────────────────────────────────────

# Stable sector → color mapping (consistent across treemap + sector bar)
_SECTOR_PALETTE = [
    "#1B7A6E","#D4580A","#E8A838","#6B3FA0","#58a6ff",
    "#f85149","#3fb950","#bc8cff","#f0883e","#56d364","#4493f8",
]


def _sector_color_map(sector_series: pd.Series) -> dict:
    sects = sorted(sector_series.dropna().unique())
    return {s: _SECTOR_PALETTE[i % len(_SECTOR_PALETTE)] for i, s in enumerate(sects)}


def _fig_holdings_treemap(weights: pd.Series, sectors: pd.Series,
                           etf_label: str = "SPY") -> go.Figure:
    """Hierarchical treemap: ETF → Sector → Stock. Box size = index weight %."""
    mkt_name = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)
    etf_up   = etf_label.upper()

    common  = weights.index.intersection(sectors.index) if not sectors.empty else weights.index
    w       = weights[common].copy()
    s       = sectors.reindex(w.index).fillna("Other")
    w_pct   = w / w.sum() * 100           # normalise to 100%
    cmap    = _sector_color_map(s)
    sects   = sorted(s.unique())

    # Build flat treemap arrays
    ids, labels, parents, values, colors = [etf_up], [etf_up], [""], [float(w_pct.sum())], [COL_TEAL]

    for sec in sects:
        sec_id  = f"__S__{sec}"
        sec_w   = float(w_pct[s == sec].sum())
        ids.append(sec_id); labels.append(sec); parents.append(etf_up)
        values.append(sec_w); colors.append(cmap[sec])

    for ticker in w_pct.sort_values(ascending=False).index:
        sec    = s[ticker]
        sec_id = f"__S__{sec}"
        ids.append(ticker)
        labels.append(f"{ticker}  {float(w_pct[ticker]):.2f}%")
        parents.append(sec_id)
        values.append(float(w_pct[ticker]))
        colors.append(cmap.get(sec, MUTED))

    fig = go.Figure(go.Treemap(
        ids=ids, labels=labels, parents=parents, values=values,
        branchvalues="total",
        marker=dict(colors=colors, line=dict(width=0.8, color="white")),
        textinfo="label+percent parent",
        hovertemplate="<b>%{label}</b><br>%{value:.3f}% of ETF<extra></extra>",
        maxdepth=2,
        pathbar=dict(visible=True),
    ))
    fig.update_layout(**_layout(
        title=f"{mkt_name} ({etf_up}) — Constituents Treemap  ·  box size = index weight %",
        height=640,
        margin=dict(l=10, r=10, t=50, b=10),
    ))
    return fig


def _fig_holdings_sector(weights: pd.Series, sectors: pd.Series,
                          etf_label: str = "SPY") -> go.Figure:
    """Horizontal bar: % of ETF weight allocated to each sector."""
    mkt_name = _ETF_MKT_NAME.get(etf_label.upper(), etf_label)

    common  = weights.index.intersection(sectors.index) if not sectors.empty else weights.index
    w       = weights[common]
    s       = sectors.reindex(w.index).fillna("Other")
    cmap    = _sector_color_map(s)

    sect_pct = (w.groupby(s).sum() / w.sum() * 100).sort_values(ascending=True)

    fig = go.Figure(go.Bar(
        x=sect_pct.values.tolist(),
        y=sect_pct.index.tolist(),
        orientation="h",
        marker_color=[cmap.get(sec, MUTED) for sec in sect_pct.index],
        text=[f"{v:.1f}%" for v in sect_pct.values],
        textposition="outside",
        hovertemplate="%{y}: %{x:.2f}%<extra></extra>",
    ))
    fig.update_layout(**_layout(
        title=f"{mkt_name} — Sector Weight Distribution",
        height=max(340, len(sect_pct) * 46 + 110),
        xaxis=dict(title="% of ETF Total Weight", showgrid=True, gridcolor=GRID, zeroline=False),
        yaxis=dict(showgrid=False, tickfont=dict(size=11)),
        showlegend=False,
        margin=dict(l=130, r=70, t=50, b=40),
    ))
    return fig


def export_html_holdings_aq(weights: pd.Series,
                             sectors: pd.Series,
                             etf_label: str = "SPY",
                             out: Path = None,
                             note: str = "") -> Path:
    """
    Alpha Query branded ETF holdings page.
    Three tabs: Treemap | By Sector | All Holdings (sortable HTML table).
    """
    WEB_DIR.mkdir(exist_ok=True)
    etf_up   = etf_label.upper()
    mkt_name = _ETF_MKT_NAME.get(etf_up, etf_label)

    if out is None:
        out = WEB_DIR / f"{etf_up.lower()}_holdings.html"
        if etf_up == "SPY":
            out = WEB_DIR / "spy_holdings.html"

    def aq(fig):
        return _to_aq_theme(fig)

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    fig_tree = aq(_fig_holdings_treemap(weights, sectors, etf_label=etf_up))
    fig_sect = aq(_fig_holdings_sector(weights, sectors,  etf_label=etf_up))
    div_tree = to_div(fig_tree, "chart-tree")
    div_sect = to_div(fig_sect, "chart-sect")

    # ── HTML holdings table ───────────────────────────────────────────────────
    w       = weights.sort_values(ascending=False)
    s       = sectors.reindex(w.index).fillna("—")
    cmap    = _sector_color_map(s)
    cum_w   = w.cumsum() / w.sum() * 100
    n_stks  = len(w)
    top1_t  = w.index[0]
    top1_w  = float(w.iloc[0]) / w.sum() * 100
    top5_w  = float(cum_w.iloc[4])  if n_stks >= 5  else float(cum_w.iloc[-1])
    top10_w = float(cum_w.iloc[9])  if n_stks >= 10 else float(cum_w.iloc[-1])
    n_sects = s.nunique()

    rows_html = ""
    for rank, (ticker, wt) in enumerate(w.items(), 1):
        sec   = s[ticker]
        sec_c = cmap.get(sec, "#888")
        pct   = wt / w.sum() * 100
        cum   = float(cum_w[ticker])
        row_bg = "#FFFFFF" if rank % 2 == 1 else "#F7F0E0"
        rows_html += (
            f'<tr style="background:{row_bg}" '
            f'data-ticker="{ticker.lower()}" data-sector="{sec.lower()}">'
            f'<td class="td-num">{rank}</td>'
            f'<td class="td-tkr"><b>{ticker}</b></td>'
            f'<td class="td-num">{pct:.3f}%</td>'
            f'<td class="td-num">{cum:.1f}%</td>'
            f'<td><span class="sect-chip" style="background:{sec_c}22;'
            f'color:{sec_c};border-color:{sec_c}88">{sec}</span></td>'
            f'</tr>\n'
        )

    # ── stats bar ─────────────────────────────────────────────────────────────
    note_html = (f'<div class="hld-note">{note}</div>' if note else "")
    stats_html = f"""<div class="aq-stats">
      <div class="aq-stat-card"><div class="aq-stat-label">Holdings Shown</div>
        <div class="aq-stat-value">{n_stks}</div><div class="aq-stat-sub">constituents</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Top Holding</div>
        <div class="aq-stat-value aq-pos">{top1_t}</div>
        <div class="aq-stat-sub">{top1_w:.2f}% of ETF</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Top-5 Cum. Weight</div>
        <div class="aq-stat-value">{top5_w:.1f}%</div>
        <div class="aq-stat-sub">of total ETF weight</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Top-10 Cum. Weight</div>
        <div class="aq-stat-value">{top10_w:.1f}%</div>
        <div class="aq-stat-sub">of total ETF weight</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Sectors</div>
        <div class="aq-stat-value">{n_sects}</div>
        <div class="aq-stat-sub">represented</div></div>
    </div>"""

    nav_html     = _build_nav_html(etf_up, "Holdings")
    updated      = _fmt_stamp()

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Alpha Query — {etf_up} {mkt_name} Holdings</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}}
.aq-header::before{{left:-50px}}.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
.aq-tabs{{display:flex;flex-wrap:wrap;background:#fff;border-bottom:2px solid #E8D5B0;padding:0 16px}}
.aq-tab{{padding:10px 15px;cursor:pointer;border:none;background:none;color:#7A5F45;
  font-size:12.5px;border-bottom:3px solid transparent;transition:.15s;white-space:nowrap}}
.aq-tab:hover{{color:#1B7A6E}}
.aq-tab-active{{color:#1B7A6E!important;border-bottom-color:#1B7A6E!important;font-weight:600}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:16px 20px;background:#FFFDF0}}
.aq-section-active{{position:static;visibility:visible}}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;margin-bottom:16px;box-shadow:0 1px 5px rgba(44,26,10,.07)}}
/* holdings table */
.hld-note{{background:#FFF3CD;border:1px solid #E8A838;border-radius:6px;
  padding:10px 16px;margin-bottom:14px;font-size:12.5px;color:#7A5F45}}
.hld-filter-wrap{{display:flex;align-items:center;gap:10px;margin-bottom:12px}}
.hld-filter{{padding:7px 14px;border:1px solid #C8A878;border-radius:20px;
  font-size:12.5px;width:260px;background:#FFFDF0;color:#2C1A0A;outline:none}}
.hld-filter:focus{{border-color:#1B7A6E}}
.hld-count{{font-size:11.5px;color:#7A5F45}}
.hld-table-wrap{{overflow-x:auto;border-radius:8px;border:1px solid #E8D5B0;
  box-shadow:0 1px 5px rgba(44,26,10,.07)}}
.hld-table{{width:100%;border-collapse:collapse;font-size:13px}}
.hld-table thead th{{background:#2C1A0A;color:#FFFDF0;padding:11px 14px;
  text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.5px;
  position:sticky;top:0;z-index:2}}
.hld-table thead th.td-num{{text-align:right}}
.hld-table tbody tr:hover td{{background:#E8F4F0 !important}}
.hld-table td{{padding:8px 14px;border-bottom:1px solid #E8D5B0;color:#2C1A0A}}
.td-num{{text-align:right;font-variant-numeric:tabular-nums;font-family:monospace}}
.td-tkr{{font-weight:700;color:#1B7A6E}}
.sect-chip{{display:inline-block;padding:2px 9px;border-radius:12px;
  font-size:11px;font-weight:600;border:1px solid;white-space:nowrap}}
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
@media(max-width:640px){{
  .aq-logo{{font-size:26px}}.aq-stat-card{{min-width:45%}}.aq-tab{{padding:8px 10px;font-size:11.5px}}
  .hld-filter{{width:100%}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">{etf_up} {mkt_name} — Constituent Holdings</div>
      <div class="aq-sub">Updated {updated}</div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;·&nbsp; For Professional Distribution &nbsp;·&nbsp; Confidential
  &nbsp;·&nbsp; Data: {etf_up} Holdings + yfinance
  &nbsp;·&nbsp; Updated daily
</footer>

{stats_html}

<nav class="aq-tabs">
  <button class="aq-tab aq-tab-active" onclick="show('tree',this)">Treemap</button>
  <button class="aq-tab" onclick="show('sect',this)">By Sector</button>
  <button class="aq-tab" onclick="show('tbl',this)">All Holdings</button>
</nav>

<div id="sec-tree" class="aq-section aq-section-active">
  <div class="aq-chart-wrap">{div_tree}</div>
</div>

<div id="sec-sect" class="aq-section">
  <div class="aq-chart-wrap">{div_sect}</div>
</div>

<div id="sec-tbl" class="aq-section">
  {note_html}
  <div class="hld-filter-wrap">
    <input class="hld-filter" type="text" id="hld-search"
           placeholder="Filter by ticker or sector…" oninput="filterTable()">
    <span class="hld-count" id="hld-count">{n_stks} holdings</span>
  </div>
  <div class="hld-table-wrap">
    <table class="hld-table" id="hld-tbl">
      <thead><tr>
        <th class="td-num">#</th>
        <th>Ticker</th>
        <th class="td-num">Weight %</th>
        <th class="td-num">Cum. Wt %</th>
        <th>Sector</th>
      </tr></thead>
      <tbody id="hld-tbody">
{rows_html}
      </tbody>
    </table>
  </div>
</div>

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
function filterTable() {{
  var q = document.getElementById('hld-search').value.toLowerCase();
  var rows = document.querySelectorAll('#hld-tbody tr');
  var shown = 0;
  rows.forEach(function(r) {{
    var match = r.dataset.ticker.includes(q) || r.dataset.sector.includes(q);
    r.style.display = match ? '' : 'none';
    if (match) shown++;
  }});
  document.getElementById('hld-count').textContent = shown + ' holdings';
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}")
    return out


def export_html_macro_correlation_aq(prices: pd.DataFrame,
                                      out: "Path | None" = None) -> Path:
    """
    Alpha Query standalone Macro Correlation Research page.
    prices: DataFrame of daily adjusted close prices indexed by date,
            columns = ticker symbols (SPY, GLD, TLT, HYG, IWM, UUP, USO, …)
    Writes to web/macro.html by default.
    """
    WEB_DIR.mkdir(exist_ok=True)
    if out is None:
        out = WEB_DIR / "macro.html"

    if prices.empty or len(prices.columns) < 2:
        out.write_text("<html><body><p>No macro price data available.</p></body></html>",
                       encoding="utf-8")
        return out

    def aq(fig):
        return _to_aq_theme(fig)

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    anomalies     = _detect_macro_anomalies(prices, window=60)
    anomalies_20  = _detect_macro_anomalies(prices, window=20)
    as_of         = prices.index[-1].strftime("%B %d, %Y")

    fig_heat      = aq(_fig_macro_heatmap(prices, window=60))
    fig_heat_20   = aq(_fig_macro_heatmap(prices, window=20))
    fig_ts        = aq(_fig_macro_corr_timeseries(prices))
    fig_bars      = aq(_fig_macro_anomaly_bars(anomalies))
    fig_bars_20   = aq(_fig_macro_anomaly_bars(anomalies_20))

    div_heat      = to_div(fig_heat,     "chart-heat")
    div_heat_20   = to_div(fig_heat_20,  "chart-heat-20")
    div_ts        = to_div(fig_ts,       "chart-ts")
    div_bars      = to_div(fig_bars,     "chart-bars")
    div_bars_20   = to_div(fig_bars_20,  "chart-bars-20")
    research_html = _macro_research_html(anomalies, as_of)

    # ── stats bar ─────────────────────────────────────────────────────────────
    n_anom    = len([a for a in anomalies    if a.get("note")])
    n_anom_20 = len([a for a in anomalies_20 if a.get("note")])
    top_z     = anomalies[0]    if anomalies    else None
    top_z_20  = anomalies_20[0] if anomalies_20 else None
    top_lbl   = f"{top_z['pair']} z={top_z['z_score']:+.1f}σ"       if top_z    else "—"
    top_lbl20 = f"{top_z_20['pair']} z={top_z_20['z_score']:+.1f}σ" if top_z_20 else "—"

    stats_html = f"""<div class="aq-stats">
      <div class="aq-stat-card"><div class="aq-stat-label">Assets Monitored</div>
        <div class="aq-stat-value">{len(prices.columns)}</div>
        <div class="aq-stat-sub">macro ETFs</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">60d Anomalies</div>
        <div class="aq-stat-value {'aq-neg' if n_anom else ''}">{n_anom}</div>
        <div class="aq-stat-sub">|z| ≥ 1.5σ vs 252d hist</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">60d Top Signal</div>
        <div class="aq-stat-value aq-neg" style="font-size:14px">{top_lbl}</div>
        <div class="aq-stat-sub">most extreme 60d pair</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">20d Anomalies</div>
        <div class="aq-stat-value {'aq-neg' if n_anom_20 else ''}">{n_anom_20}</div>
        <div class="aq-stat-sub">|z| ≥ 1.5σ vs 252d hist</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">20d Top Signal</div>
        <div class="aq-stat-value aq-neg" style="font-size:14px">{top_lbl20}</div>
        <div class="aq-stat-sub">most extreme 20d pair</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Data Through</div>
        <div class="aq-stat-value" style="font-size:15px">{as_of}</div>
        <div class="aq-stat-sub">via yfinance</div></div>
    </div>"""

    nav_html = _build_nav_html("RESEARCH", "Macro Corr")
    updated  = _fmt_stamp()

    _tab_style = """
.aq-tabs{display:flex;flex-wrap:wrap;background:#fff;border-bottom:2px solid #E8D5B0;padding:0 16px;gap:0}
.aq-tab{padding:10px 15px;cursor:pointer;border:none;background:none;color:#7A5F45;
  font-size:12.5px;border-bottom:3px solid transparent;transition:.15s;white-space:nowrap}
.aq-tab:hover{color:#1B7A6E}
.aq-tab-active{color:#1B7A6E!important;border-bottom-color:#1B7A6E!important;font-weight:600}
.aq-section{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:16px 20px;background:#FFFDF0}
.aq-section-active{position:static;visibility:visible}"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Alpha Query — Macro Correlation Analysis</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}}
.aq-header::before{{left:-50px}}.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
{_tab_style}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;margin-bottom:16px;box-shadow:0 1px 5px rgba(44,26,10,.07)}}
.research-section{{padding:20px;background:#FFFDF0}}
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
@media(max-width:640px){{
  .aq-logo{{font-size:26px}}.aq-stat-card{{min-width:45%}}
  .aq-tab{{padding:8px 10px;font-size:11.5px}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">Macro Correlation Analysis  ·  Anomaly Detection &amp; Research</div>
      <div class="aq-sub">Updated {updated} &nbsp;·&nbsp; 60-day &amp; 20-day rolling correlations</div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;·&nbsp; For Professional Distribution &nbsp;·&nbsp; Confidential
  &nbsp;·&nbsp; Data: yfinance daily adjusted close &nbsp;·&nbsp; Not investment advice
</footer>

{stats_html}

<nav class="aq-tabs">
  <button class="aq-tab aq-tab-active" onclick="show('heat',this)">Heatmap (60d)</button>
  <button class="aq-tab" onclick="show('heat20',this)">Heatmap (20d)</button>
  <button class="aq-tab" onclick="show('ts',this)">Rolling Timeseries</button>
  <button class="aq-tab" onclick="show('bars',this)">Anomaly Scores (60d)</button>
  <button class="aq-tab" onclick="show('bars20',this)">Anomaly Scores (20d)</button>
  <button class="aq-tab" onclick="show('research',this)">&#128203; Research Notes</button>
</nav>

<div id="sec-heat" class="aq-section aq-section-active">
  <div class="aq-chart-wrap">{div_heat}</div>
</div>
<div id="sec-heat20" class="aq-section">
  <div class="aq-chart-wrap">{div_heat_20}</div>
</div>
<div id="sec-ts" class="aq-section">
  <div class="aq-chart-wrap">{div_ts}</div>
</div>
<div id="sec-bars" class="aq-section">
  <div class="aq-chart-wrap">{div_bars}</div>
</div>
<div id="sec-bars20" class="aq-section">
  <div class="aq-chart-wrap">{div_bars_20}</div>
</div>
<div id="sec-research" class="aq-section">
  <div class="research-section">{research_html}</div>
</div>

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}")
    return out


def export_html_cross_etf_aq(histories: dict,
                              out: "Path | None" = None) -> Path:
    """
    Alpha Query standalone Cross-ETF Breadth Divergence page.
    histories: {etf_label: pd.DataFrame}  — must contain SPY plus at least one other ETF.
    Writes to web/cross_etf.html by default.
    """
    WEB_DIR.mkdir(exist_ok=True)
    if out is None:
        out = WEB_DIR / "cross_etf.html"

    def aq(fig):
        return _to_aq_theme(fig)

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    fig_cross = aq(_fig_cross_etf_breadth(histories))
    div_cross = to_div(fig_cross, "chart-cross")

    # Stats bar — last DailyW per ETF
    stats_cards = []
    for etf in ("SPY", "QQQ", "SMH", "MTUM", "DRAM"):
        hist = histories.get(etf)
        if hist is None or hist.empty:
            continue
        dw    = float(hist["DailyW"].dropna().iloc[-1]) if "DailyW" in hist.columns and not hist["DailyW"].dropna().empty else float("nan")
        as_of = hist.index[-1].strftime("%b %d")
        cls   = "aq-pos" if dw >= 0 else "aq-neg"
        stats_cards.append((f"{etf} Daily W", f"{dw:+.2f}" if not math.isnan(dw) else "—", cls, as_of))

    stats_html = '<div class="aq-stats">'
    for label, value, cls, sub in stats_cards:
        stats_html += (
            f'\n      <div class="aq-stat-card">'
            f'<div class="aq-stat-label">{label}</div>'
            f'<div class="aq-stat-value {cls}">{value}</div>'
            f'<div class="aq-stat-sub">{sub}</div>'
            f'</div>'
        )
    stats_html += "\n    </div>"

    nav_html = _build_nav_html("RESEARCH", "Cross-ETF")
    updated  = _fmt_stamp()

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Alpha Query — Cross-ETF Breadth Divergence</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}}
.aq-header::before{{left:-50px}}.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
.aq-body{{padding:20px;background:#FFFDF0}}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;box-shadow:0 1px 5px rgba(44,26,10,.07)}}
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
@media(max-width:640px){{
  .aq-logo{{font-size:26px}}.aq-stat-card{{min-width:45%}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">Cross-ETF Breadth Divergence  ·  SPY · QQQ · SMH · MTUM</div>
      <div class="aq-sub">Updated {updated}</div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;·&nbsp; For Professional Distribution &nbsp;·&nbsp; Confidential
  &nbsp;·&nbsp; Data: ETF Holdings + yfinance
</footer>

{stats_html}

<div class="aq-body">
  <div class="aq-chart-wrap">{div_cross}</div>
</div>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}")
    return out


def export_html_weekly_scorecard_aq(histories: dict,
                                     out: "Path | None" = None) -> Path:
    """
    Alpha Query standalone Weekly Breadth Scorecard page.
    histories: {etf_label: pd.DataFrame}
    Writes to web/scorecard.html by default.
    """
    WEB_DIR.mkdir(exist_ok=True)
    if out is None:
        out = WEB_DIR / "scorecard.html"

    def aq(fig):
        return _to_aq_theme(fig)

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    fig_sc  = aq(_fig_weekly_scorecard_tbl(histories))
    div_sc  = to_div(fig_sc, "chart-sc")

    # Stats bar — last week avg DailyW per ETF
    stats_cards = []
    for etf in ("SPY", "QQQ", "SMH", "MTUM", "DRAM"):
        hist = histories.get(etf)
        if hist is None or hist.empty:
            continue
        dw_series = hist["DailyW"].dropna()
        if dw_series.empty:
            continue
        wk_avg = float(dw_series.tail(5).mean())
        as_of  = hist.index[-1].strftime("%b %d")
        cls    = "aq-pos" if wk_avg >= 0 else "aq-neg"
        stats_cards.append((f"{etf} 5d Avg", f"{wk_avg:+.2f}", cls, as_of))

    stats_html = '<div class="aq-stats">'
    for label, value, cls, sub in stats_cards:
        stats_html += (
            f'\n      <div class="aq-stat-card">'
            f'<div class="aq-stat-label">{label}</div>'
            f'<div class="aq-stat-value {cls}">{value}</div>'
            f'<div class="aq-stat-sub">{sub}</div>'
            f'</div>'
        )
    stats_html += "\n    </div>"

    nav_html = _build_nav_html("RESEARCH", "Scorecard")
    updated  = _fmt_stamp()

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Alpha Query — Weekly Breadth Scorecard</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}}
.aq-header::before{{left:-50px}}.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
.aq-body{{padding:20px;background:#FFFDF0}}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;box-shadow:0 1px 5px rgba(44,26,10,.07)}}
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
@media(max-width:640px){{
  .aq-logo{{font-size:26px}}.aq-stat-card{{min-width:45%}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">Weekly Breadth Scorecard  ·  All ETFs</div>
      <div class="aq-sub">Last 5 trading days &nbsp;·&nbsp; Updated {updated}</div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;·&nbsp; For Professional Distribution &nbsp;·&nbsp; Confidential
  &nbsp;·&nbsp; Data: ETF Holdings + yfinance
</footer>

{stats_html}

<div class="aq-body">
  <div class="aq-chart-wrap">{div_sc}</div>
</div>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}")
    return out


# ── short squeeze research ────────────────────────────────────────────────────
# Last full research: June 11, 2026
# Sources: Finviz screener (sh_short_o20), MarketBeat (FINRA settle May 29 2026),
#          CompaniesMarketCap / IB live borrow rates, Tapeboard, ChartExchange, news

_SQUEEZE_RESEARCH = [
    dict(
        ticker="WOLF", company="Wolfspeed, Inc.", exchange="NYSE",
        short_float_pct=54.55, days_to_cover=2.8, borrow_rate_pct=6.6,
        borrow_rate_label="~6.6% (peak 932%)", risk_tier="HIGH",
        catalyst="Q4 FY2026 earnings", catalyst_date="Aug 19, 2026",
        catalyst_detail=(
            "Post-Ch.11 bankruptcy emergence (Sept 2025); 70% debt cut; "
            "pivoting to SiC silicon for AI/HPC data centers. "
            "Renesas equity investment finalized post-CFIUS. "
            "Ultra-thin post-bankruptcy float (~48M shares)."
        ),
        entry_strategy=(
            "Long shares or slightly OTM Aug/Sep calls ahead of Aug 19 earnings. "
            "Watch for pre-announcement of SiC data-center supply agreements as secondary trigger. "
            "54% float short on a thin post-bankruptcy float = limited cover capacity."
        ),
        squeeze_risk=(
            "Negative gross margins persist; ongoing cash burn. Stock already up 273% YTD "
            "— conviction shorts may hold firm. Post-bankruptcy equity dilution ongoing. "
            "Q4 guidance miss collapses the SiC/AI narrative entirely."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NYSE/WOLF/short-interest/"),
            ("ChartExchange Borrow Fee", "https://chartexchange.com/symbol/nyse-wolf/borrow-fee/"),
            ("Yahoo Finance Squeeze Preview", "https://finance.yahoo.com/markets/stocks/articles/giant-short-squeeze-could-brewing-131502798.html"),
        ],
    ),
    dict(
        ticker="GRPN", company="Groupon, Inc.", exchange="NASDAQ",
        short_float_pct=52.23, days_to_cover=6.3, borrow_rate_pct=1.15,
        borrow_rate_label="1.15%", risk_tier="MEDIUM",
        catalyst="Q2 2026 earnings + AI restructuring", catalyst_date="~Aug 5–12, 2026",
        catalyst_detail=(
            "AI-native rebrand announced May 21, 2026; ~400 job cuts; "
            "$20–25M annual savings target; Investor Day planned H2 2026. "
            "Only ~24M share float with 52% short."
        ),
        entry_strategy=(
            "Long shares or calls ahead of earnings. Any concrete AI-agent "
            "revenue announcement is a secondary trigger. "
            "Tapeboard squeeze composite score: 51."
        ),
        squeeze_risk=(
            "Core local-deals business in secular decline; AI pivot is "
            "marketing-stage not revenue-stage. Q2 miss leaves the bear "
            "thesis fully intact. Borrow only 1.15% — no carry urgency."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/GRPN/short-interest/"),
            ("CompaniesMarketCap Borrow", "https://companiesmarketcap.com/groupon/cost-to-borrow/"),
            ("Seeking Alpha Setup", "https://seekingalpha.com/article/4909985-groupon-could-be-coiled-for-a-squeeze"),
        ],
    ),
    dict(
        ticker="SOUN", company="SoundHound AI, Inc.", exchange="NASDAQ",
        short_float_pct=38.10, days_to_cover=6.1, borrow_rate_pct=9.55,
        borrow_rate_label="9.55%", risk_tier="MEDIUM",
        catalyst="Q2 2026 earnings", catalyst_date="Aug 6, 2026",
        catalyst_detail=(
            "FY2026 guidance: $225–260M revenue (+33–54% YoY). "
            "Over 75% of customers migrating to Agentic 7.3 by mid-2026. "
            "Automotive OEM infotainment design wins ongoing. "
            "Shorts collectively paying ~$128M/year in carry at 9.55%."
        ),
        entry_strategy=(
            "Long shares or Sep calls. High carry cost (~$128M/yr collective) "
            "creates mechanical pressure. Any Q2 beat or major partnership "
            "announcement triggers cascade. Watch auto show / AI conference news."
        ),
        squeeze_risk=(
            "Persistent net losses and high SBC. Premium valuation vs. actual revenue. "
            "If Q2 misses or Agentic 7.3 migration delays, "
            "the 'overvalued AI hype' bear case prevails. "
            "Prior 38% short levels did not produce a full squeeze."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/SOUN/short-interest/"),
            ("CompaniesMarketCap Borrow", "https://companiesmarketcap.com/soundhound-ai/cost-to-borrow/"),
            ("GuruFocus Short Highlight", "https://www.gurufocus.com/news/8837129/tech-sector-short-interest-highlights-soundhound-ai-soun-leads-with-3724"),
        ],
    ),
    dict(
        ticker="NTLA", company="Intellia Therapeutics", exchange="NASDAQ",
        short_float_pct=35.83, days_to_cover=9.2, borrow_rate_pct=0.40,
        borrow_rate_label="0.40%", risk_tier="MEDIUM",
        catalyst="EAACI Congress data + rolling BLA", catalyst_date="Jun 12–15, 2026 / H2 2026",
        catalyst_detail=(
            "Phase 3 HAELO data (87% reduction in HAE attack rates; 62% attack-free) "
            "presented at EAACI Congress, Jun 12–15, 2026 (Istanbul). "
            "Rolling BLA completion targeted H2 2026; U.S. launch H1 2027. "
            "$180M equity raise (April) provides runway to PDUFA."
        ),
        entry_strategy=(
            "9.2-day DTC forces extended covering once triggered. "
            "EAACI data is a near-term binary event. "
            "Long shares or Jul/Aug calls. "
            "AdCom scheduling announcement = mid-road secondary catalyst."
        ),
        squeeze_risk=(
            "$180M offering caused ~15% stock drop on dilution. "
            "FDA cautious extrapolating Chinese-trial CRISPR data to U.S. populations. "
            "Competition from Alnylam ALHEMO and other HAE therapies. "
            "Rolling BLA timelines can slip; CRL risk is real."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/NTLA/short-interest/"),
            ("GlobeNewswire EAACI", "https://www.globenewswire.com/news-release/2026/06/01/3304241/0/en/Intellia-Therapeutics-to-Report-Additional-Phase-3-HAELO-Data-for-Lonvoguran-Ziclumeran-lonvo-z-in-Late-Breaking-Oral-Presentation-at-EAACI-2026.html"),
            ("CRISPR Medicine News BLA", "https://crisprmedicinenews.com/news/intellia-files-bla-after-lonvo-z-meets-phase-3-endpoints/"),
        ],
    ),
    dict(
        ticker="UPST", company="Upstart Holdings", exchange="NASDAQ",
        short_float_pct=34.92, days_to_cover=5.8, borrow_rate_pct=0.37,
        borrow_rate_label="0.37%", risk_tier="MEDIUM",
        catalyst="Q2 2026 earnings", catalyst_date="Aug 11, 2026",
        catalyst_detail=(
            "Q1 2026: revenue $308M (+44% YoY), originations +61% YoY. "
            "FY2026 guidance: ~$1.4B revenue, ~$294M adj. EBITDA. "
            "Short interest rising (+3.63% last period) as bears remain skeptical."
        ),
        entry_strategy=(
            "Q2 beat with raised guidance forces rapid covering given 5.8 DTC. "
            "Long shares or Aug calls. "
            "Improving macro (rate cuts) amplifies bull case as origination "
            "volumes surge and default risk eases."
        ),
        squeeze_risk=(
            "Borrow only 0.37% — shorts have no carry urgency; new entries freely available. "
            "Model unproven through full credit downturn. "
            "If Congress passes rate caps on personal loans, TAM collapses overnight. "
            "Fundamentals-driven, not mechanically forced."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/UPST/short-interest/"),
            ("CompaniesMarketCap Borrow", "https://companiesmarketcap.com/upstart/cost-to-borrow/"),
            ("Yahoo Finance AI Lending", "https://finance.yahoo.com/markets/stocks/articles/why-upstart-upst-still-ai-071800019.html"),
        ],
    ),
    dict(
        ticker="LCID", company="Lucid Group, Inc.", exchange="NASDAQ",
        short_float_pct=37.11, days_to_cover=4.3, borrow_rate_pct=22.82,
        borrow_rate_label="22.82%", risk_tier="HIGH",
        catalyst="Q2 2026 earnings + Nuro robotaxi", catalyst_date="Aug 10, 2026 / Late 2026",
        catalyst_detail=(
            "Gravity SUV named 2026 World Luxury Car of the Year. "
            "Nuro robotaxi partnership: production validation Q3, commercial launch late 2026. "
            "2026 production guidance: 25,000–27,000 vehicles. Saudi PIF backstop. "
            "Only ~20K IB shares available to borrow at 22.82%."
        ),
        entry_strategy=(
            "22.8% borrow rate + only ~20K IB shares = hardest-to-borrow EV name on list. "
            "Monthly delivery/production reports are discrete catalysts. "
            "Long shares or Jul/Aug calls. Monitor delivery reports as interim triggers."
        ),
        squeeze_risk=(
            "Missed Q1 2026 with $1B net loss; WITHDREW 2026 production guidance. "
            "Cash burn ~$1.95B/year, entirely PIF-dependent. "
            "Nuro robotaxi delays are common. Saudi geopolitical risk is real."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/LCID/short-interest/"),
            ("CompaniesMarketCap Borrow", "https://companiesmarketcap.com/lucid-motors/cost-to-borrow/"),
            ("Yahoo Finance Squeeze Preview", "https://finance.yahoo.com/news/why-lucid-lcid-speculators-sounding-131502533.html"),
        ],
    ),
    dict(
        ticker="SMMT", company="Summit Therapeutics", exchange="NASDAQ",
        short_float_pct=28.21, days_to_cover=8.2, borrow_rate_pct=0.43,
        borrow_rate_label="0.43%", risk_tier="MEDIUM",
        catalyst="FDA PDUFA — ivonescimab BLA", catalyst_date="Nov 14, 2026",
        catalyst_detail=(
            "First-in-class PD-1 + VEGF bispecific for EGFRm NSCLC post-TKI. "
            "Phase III HARMONi trial. Short interest surged +21.16% in one period. "
            "~14,000 eligible U.S. patients/year. AdCom scheduling = mid-road catalyst."
        ),
        entry_strategy=(
            "8.2 DTC + binary PDUFA event. "
            "Jan 2027 calls to bridge the approval date. "
            "AdCom scheduling announcement is a pre-PDUFA secondary catalyst. "
            "Short interest surged 21% in one period — crowded short heading into binary."
        ),
        squeeze_risk=(
            "Pivotal data from Chinese population (HARMONi) — FDA cautious extrapolating "
            "to U.S. populations; CRL risk is substantial. "
            "A rejection could wipe 50–70% of value. "
            "Borrow 0.43% — shorts enter freely with no urgency."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/SMMT/short-interest/"),
            ("SMMT FDA BLA Acceptance", "https://smmttx.com/news/press-releases/news-release-details/2026/Summit-Therapeutics-Announces-U-S--FDA-Acceptance-of-Biologics-License-Application-BLA-Seeking-Approval-for-Ivonescimab..."),
            ("SimplyWallSt Post-BLA", "https://simplywall.st/stocks/us/pharmaceuticals-biotech/nasdaq-smmt/summit-therapeutics/news/summit-therapeutics-smmt-is-up-65-after-fda-accepts-ivonesci"),
        ],
    ),
    dict(
        ticker="XRX", company="Xerox Holdings Corp.", exchange="NASDAQ",
        short_float_pct=27.39, days_to_cover=5.2, borrow_rate_pct=4.55,
        borrow_rate_label="4.55%", risk_tier="HIGH",
        catalyst="Q2 2026 earnings + activist stake", catalyst_date="Jul 28, 2026 ⚠️",
        catalyst_detail=(
            "Q1 2026 blowout: revenue $1.85B (+26.7% YoY), adj. EPS $0.43 vs $0.27 est.; "
            "stock +73%. Short interest jumped +20.36% as bears bet on mean reversion. "
            "Activist investor Starteepo Invest discloses 5.05% stake. "
            "⚠️ Warning: Q2 may have already shown EPS miss — verify before entry."
        ),
        entry_strategy=(
            "Bears shorted the Q1 rally hard — crowded short into Q2. "
            "Activist stake creates potential for buyback / asset sale announcement. "
            "Limited borrow supply (100K IB shares at 4.5%) adds mechanical pressure. "
            "Long ahead of Jul 28 — VERIFY Q2 results are not already out first."
        ),
        squeeze_risk=(
            "⚠️ Q2 may have already reported an EPS miss (-$0.64 vs +$0.07 est.). "
            "Squeeze window may have opened and closed. "
            "Core printing business in terminal secular decline. "
            "Q1 revenue boost possibly one-time from HPA acquisition."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NYSE/XRX/short-interest/"),
            ("SimplyWallSt Q1 Surge", "https://simplywall.st/stocks/us/tech/nasdaq-xrx/xerox-holdings/news/xerox-xrx-is-up-731-after-q1-revenue-jump-and-ai-it-platform"),
            ("Timothy Sykes Analysis", "https://www.timothysykes.com/news/xerox-holdings-corporation-xrx-news-2026_05_04/"),
        ],
    ),
    dict(
        ticker="INDI", company="indie Semiconductor", exchange="NASDAQ",
        short_float_pct=28.41, days_to_cover=9.2, borrow_rate_pct=1.64,
        borrow_rate_label="1.64%", risk_tier="MEDIUM",
        catalyst="Q2 2026 earnings + radar order ramp", catalyst_date="~Aug 6, 2026",
        catalyst_detail=(
            "Q2 guidance: revenue $59–65M (midpoint +12% sequential). "
            "$25M radar production order from Tier-1 auto partner for two OEMs. "
            "Strategic backlog: $7.4B. ADAS radar/vision processor ramp underway."
        ),
        entry_strategy=(
            "9.2 DTC is among the longest on this list — once triggered, covering is extended. "
            "$25M radar order validates the ADAS thesis. "
            "Long shares or Sep calls. Watch for additional OEM design-win announcements."
        ),
        squeeze_risk=(
            "Unprofitable (operating loss $11.1M Q1). Competing against Mobileye, NXP, TI "
            "— subscale in ADAS. Auto semiconductor demand faces global tariff disruption. "
            "Wuxi acquisition integration risk. Q2 miss could push short interest higher."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/INDI/short-interest/"),
            ("MSN Q2 Radar Ramp", "https://www.msn.com/en-us/money/companies/indie-outlines-q2-2026-revenue-of-59m-65m-while-preparing-radar-and-vision-ramps/"),
            ("CompaniesMarketCap Borrow", "https://companiesmarketcap.com/indie-semiconductor/cost-to-borrow/"),
        ],
    ),
    dict(
        ticker="WULF", company="TeraWulf, Inc.", exchange="NASDAQ",
        short_float_pct=26.10, days_to_cover=4.0, borrow_rate_pct=0.50,
        borrow_rate_label="0.50%", risk_tier="MEDIUM",
        catalyst="CB4/CB5 lease commencement + Q2 earnings", catalyst_date="Q3 2026 / ~Aug 14, 2026",
        catalyst_detail=(
            "CB4/CB5 data center lease commencements targeted Q3/Q4 2026. "
            "$21M HPC leasing revenue in Q1 (first major contribution). "
            "60MW energized at Lake Mariner. Pivot: Bitcoin mining → HPC/AI hosting."
        ),
        entry_strategy=(
            "Each CB4/CB5 commencement is a discrete press-release catalyst ahead of earnings. "
            "108M shares short in absolute terms = large covering demand if thesis validates. "
            "Enter ahead of expected Q3 commencement news."
        ),
        squeeze_risk=(
            "Borrow only 0.5% — no mechanical urgency for shorts. "
            "BTC price dependency in legacy mining segment. "
            "CB4/CB5 tenants could delay or cancel. "
            "Squeeze requires fundamental validation, not technical forced-covering."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/WULF/short-interest/"),
            ("Motley Fool Q1 Transcript", "https://www.fool.com/earnings/call-transcripts/2026/06/01/terawulf-wulf-q1-2026-earnings-transcript/"),
            ("CompaniesMarketCap Borrow", "https://companiesmarketcap.com/terawulf/cost-to-borrow/"),
        ],
    ),
    dict(
        ticker="HTZ", company="Hertz Global Holdings", exchange="NASDAQ",
        short_float_pct=18.37, days_to_cover=8.1, borrow_rate_pct=0.70,
        borrow_rate_label="0.70%", risk_tier="MEDIUM",
        catalyst="Q2 earnings + Uber robotaxi partnership", catalyst_date="Aug 6, 2026 / Late 2026",
        catalyst_detail=(
            "Uber robotaxi partnership: Lucid vehicles + Nuro self-driving in SF Bay Area; "
            "commercial launch targeted late 2026. Oro Mobility autonomous fleet launched. "
            "Q1 2026: revenue +11% YoY, RPD +5.5% YoY. "
            "⚠️ Note: 18.37% float is slightly below the 20% threshold."
        ),
        entry_strategy=(
            "8.1 DTC is high; Uber/Nuro robotaxi catalyst is concrete and near-term. "
            "Stock demonstrated 85%+ squeeze earlier in 2026. "
            "Long shares or Nov calls to capture the robotaxi launch narrative."
        ),
        squeeze_risk=(
            "Second post-bankruptcy cycle — history of capital destruction. "
            "Robotaxi tech delays are common; Nuro partnership unproven at scale. "
            "Fleet value risk from EV depreciation. Borrow easy (0.7%) — no short urgency."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/HTZ/short-interest/"),
            ("Fox Business Uber/Hertz", "https://www.foxbusiness.com/fox-news-tech/hertz-uber-team-up-build-robotaxi-fleets-major-mobility-push"),
            ("247WallSt Robotaxi Catalyst", "https://247wallst.com/investing/2026/04/30/hertz-gains-13-on-uber-robotaxi-deal-while-avis-rises-2-a-tale-of-two-rental-car-stocks/"),
        ],
    ),
    dict(
        ticker="VSTM", company="Verastem Oncology", exchange="NASDAQ",
        short_float_pct=24.62, days_to_cover=10.1, borrow_rate_pct=0.31,
        borrow_rate_label="0.31%", risk_tier="MEDIUM",
        catalyst="VS-7375 data readout + RAMP 205 follow-up", catalyst_date="H1 2026 (imminent)",
        catalyst_detail=(
            "VS-7375-101 early clinical data readout due H1 2026. "
            "First patients in TARGET-D 201/202/203 trials mid-2026. "
            "FDA-approved AVMAPKI FAKZYNJA commercially launched. "
            "Short interest grew from 0.7% to 24.6% in just 12 months."
        ),
        entry_strategy=(
            "10.1 DTC is the longest on this list — covering once triggered is the most extended process. "
            "Short position grew from near-zero to 24.6% on a newly commercial biotech. "
            "Long shares before H1 2026 VS-7375 data. Small float amplifies any move."
        ),
        squeeze_risk=(
            "AVMAPKI approved under accelerated approval — full approval requires "
            "RAMP 301 confirmatory data not until mid-2027. RAMP 301 failure revokes approval. "
            "Commercial revenues modest ($17.5M/quarter). Borrow 0.31% — no carry urgency."
        ),
        sources=[
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NASDAQ/VSTM/short-interest/"),
            ("Verastem FDA Approval", "https://investor.verastem.com/news-releases/news-release-details/fda-approves-avmapkitm-fakzynjatm-combination-therapy-first-ever/"),
            ("CompaniesMarketCap Borrow", "https://companiesmarketcap.com/verastem-oncology/cost-to-borrow/"),
        ],
    ),
    dict(
        ticker="RH", company="RH (Restoration Hardware)", exchange="NYSE",
        short_float_pct=39.10, days_to_cover=6.8, borrow_rate_pct=0.40,
        borrow_rate_label="0.40%", risk_tier="MEDIUM",
        catalyst="Q2 FY2026 earnings + Fed rate cuts", catalyst_date="Late summer 2026",
        catalyst_detail=(
            "~18.8M share float with ~39% short per Tapeboard. "
            "Fed rate cuts directly stimulate high-end housing purchases. "
            "International expansion (RH England, RH France) is a revenue diversification story."
        ),
        entry_strategy=(
            "Thin float + 39% short = very limited cover capacity. "
            "Any positive housing sentiment or above-expectations comp triggers cascade. "
            "Long shares or calls ahead of rate decisions or quarterly earnings."
        ),
        squeeze_risk=(
            "RH down ~50% over trailing year — shorts have been right. "
            "Revenue declining as housing turnover froze. If rates stay elevated longer, "
            "recovery timeline slips further. CEO execution inconsistent. Borrow 0.4%."
        ),
        sources=[
            ("Tapeboard", "https://tapeboard.com/short-squeeze-stocks"),
            ("MarketBeat Short Interest", "https://www.marketbeat.com/stocks/NYSE/RH/short-interest/"),
            ("Fintel Short Squeeze", "https://fintel.io/ss/us/rh"),
        ],
    ),
    dict(
        ticker="WBTN", company="WEBTOON Entertainment", exchange="NASDAQ",
        short_float_pct=22.5, days_to_cover=None, borrow_rate_pct=None,
        borrow_rate_label="N/A", risk_tier="SPECULATIVE",
        catalyst="Q2 2026 earnings + M&A potential", catalyst_date="~Aug 2026",
        catalyst_detail=(
            "Dominant global webcomic platform (160M+ monthly users). "
            "Q1 2026: revenue ~$321M, EBITDA above guidance. "
            "Potential M&A interest from media/entertainment conglomerates. "
            "⚠️ Note: DTC and borrow rate not separately confirmed; Finviz screener data only."
        ),
        entry_strategy=(
            "Platform scale (160M users) + improving EBITDA + M&A premium could catch bears off guard. "
            "Enter lightly given data gaps. "
            "Watch for M&A speculation headlines or strong earnings beat."
        ),
        squeeze_risk=(
            "Weakest data confirmation on this list — DTC and borrow unconfirmed. "
            "Persistent net losses. Competition from manga streaming and TikTok short-form. "
            "Treat as speculative addition only."
        ),
        sources=[
            ("Finviz Screener", "https://finviz.com/screener.ashx?v=111&f=sh_short_o20&o=-short"),
            ("StockTitan Q1 Results", "https://www.stocktitan.net/news/WBTN/webtoon-entertainment-inc-reports-first-quarter-2026-financial-euzap8nmh5h7.html"),
            ("MarketBeat Earnings", "https://www.marketbeat.com/stocks/NASDAQ/WBTN/earnings/"),
        ],
    ),
    dict(
        ticker="OPAD", company="Offerpad Solutions", exchange="NYSE",
        short_float_pct=114.0, days_to_cover=6.6, borrow_rate_pct=None,
        borrow_rate_label="N/A", risk_tier="SPECULATIVE",
        catalyst="Q3 2026 earnings (post reverse-split)", catalyst_date="Aug 3, 2026",
        catalyst_detail=(
            "114% short of float per Tapeboard — more shares short than exist in public float. "
            "1-for-10 reverse stock split enacted Jun 8, 2026. ~$35M market cap post-split. "
            "EPS est. -$0.17 for Q3. iBuying re-rating if housing rates ease."
        ),
        entry_strategy=(
            "Pure mechanics: 114% short float means every covering transaction competes for "
            "shares that don't fully exist. Even small buying volume creates outsized price moves. "
            "MUST use tiny position sizes — lottery ticket, not a core holding. "
            "Aug 3 earnings + housing-positive macro print could ignite."
        ),
        squeeze_risk=(
            "Near-distressed microcap on reverse-split watch. iBuying carries massive inventory risk. "
            "Consensus expects another loss quarter. The 114% figure may reflect stale post-split "
            "float data. Stock could delist or dilute before a squeeze materializes. "
            "HIGHEST risk/reward name on this list."
        ),
        sources=[
            ("Tapeboard", "https://tapeboard.com/short-squeeze-stocks"),
            ("BusinessWire Reverse Split", "https://www.businesswire.com/news/home/20260604900009/en/Offerpad-Announces-Reverse-Stock-Split"),
            ("Fintel OPAD", "https://fintel.io/ss/us/opad"),
        ],
    ),
]


def _fig_squeeze_scatter(research: list) -> go.Figure:
    """
    Squeeze Map: X = Days to Cover, Y = Short Float %,
    bubble size ∝ borrow rate, colour = risk tier.
    """
    _RISK_COLOR = {"HIGH": "#B82020", "MEDIUM": "#D4580A", "SPECULATIVE": "#7A5F45"}
    traces: dict = {}
    for r in research:
        tier = r["risk_tier"]
        if tier not in traces:
            traces[tier] = dict(x=[], y=[], sizes=[], text=[], ticker=[])
        dtc    = r["days_to_cover"] if r["days_to_cover"] else 5.0
        borrow = r["borrow_rate_pct"] if r["borrow_rate_pct"] else 0.5
        size   = max(14, min(58, borrow * 2.8 + 14))
        traces[tier]["x"].append(dtc)
        traces[tier]["y"].append(r["short_float_pct"])
        traces[tier]["sizes"].append(size)
        traces[tier]["ticker"].append(r["ticker"])
        traces[tier]["text"].append(
            f"<b>{r['ticker']}</b> — {r['company']}<br>"
            f"Short Float: {r['short_float_pct']:.1f}%<br>"
            f"Days to Cover: {dtc:.1f}<br>"
            f"Borrow Rate: {r['borrow_rate_label']}<br>"
            f"Catalyst: {r['catalyst']}<br>"
            f"<b>Date: {r['catalyst_date']}</b>"
        )

    fig = go.Figure()
    for tier, data in traces.items():
        fig.add_trace(go.Scatter(
            x=data["x"], y=data["y"],
            mode="markers+text",
            name=tier,
            text=data["ticker"],
            textposition="top center",
            textfont=dict(size=10, color=_RISK_COLOR[tier]),
            customdata=data["text"],
            hovertemplate="%{customdata}<extra></extra>",
            marker=dict(
                size=data["sizes"],
                color=_RISK_COLOR[tier],
                opacity=0.72,
                line=dict(width=1.5, color="white"),
            ),
        ))
    fig.update_layout(**_layout(
        title="Squeeze Map — Short Float % vs Days to Cover  "
              "(bubble size = borrow rate; colour = risk tier)",
        height=580,
        xaxis=dict(title="Days to Cover", showgrid=True, gridcolor=GRID, zeroline=False),
        yaxis=dict(title="Short % of Float", showgrid=True, gridcolor=GRID),
        legend=dict(title="Risk Tier", x=0.01, y=0.99),
    ))
    return fig


def _fig_squeeze_table(research: list) -> go.Figure:
    """Plotly table of all squeeze candidates."""
    _TIER_FILL = {"HIGH": "#F9D0D0", "MEDIUM": "#FDE8CC", "SPECULATIVE": "#EDE8DE"}
    tickers  = [r["ticker"]                                                    for r in research]
    company  = [r["company"]                                                   for r in research]
    sf       = [f"{r['short_float_pct']:.1f}%"                                for r in research]
    dtc      = [f"{r['days_to_cover']:.1f}" if r["days_to_cover"] else "N/A"  for r in research]
    borrow   = [r["borrow_rate_label"]                                         for r in research]
    catalyst = [r["catalyst"]                                                  for r in research]
    cat_date = [r["catalyst_date"]                                             for r in research]
    tier     = [r["risk_tier"]                                                 for r in research]

    row_fills = [_TIER_FILL.get(t, "#FFFFFF") for t in tier]

    fig = go.Figure(go.Table(
        columnwidth=[60, 190, 95, 90, 100, 210, 145],
        header=dict(
            values=["<b>Ticker</b>", "<b>Company</b>", "<b>Short Float</b>",
                    "<b>Days to Cover</b>", "<b>Borrow Rate</b>",
                    "<b>Catalyst</b>", "<b>Catalyst Date</b>"],
            fill_color="#1B7A6E",
            font=dict(color="white", size=12),
            align="center",
            height=36,
        ),
        cells=dict(
            values=[tickers, company, sf, dtc, borrow, catalyst, cat_date],
            fill_color=[row_fills] * 7,
            font=dict(color="#2C1A0A", size=11.5),
            align=["center", "left", "center", "center", "center", "left", "center"],
            height=30,
        ),
    ))
    fig.update_layout(
        paper_bgcolor="#FAFAF5",
        margin=dict(l=0, r=0, t=0, b=0),
        height=max(480, 36 + 30 * len(research) + 20),
    )
    return fig


def _squeeze_research_cards_html(research: list, as_of: str) -> str:
    """HTML research cards for each squeeze candidate."""
    _TIER_HDR = {"HIGH": "#B82020", "MEDIUM": "#1B7A6E", "SPECULATIVE": "#7A5F45"}
    _TIER_BADGE = {
        "HIGH":        ('<span style="background:#F9D0D0;color:#B82020;padding:2px 8px;'
                        'border-radius:10px;font-size:11px;font-weight:700;">HIGH RISK</span>'),
        "MEDIUM":      ('<span style="background:#D4EFE8;color:#1B7A6E;padding:2px 8px;'
                        'border-radius:10px;font-size:11px;font-weight:700;">MEDIUM RISK</span>'),
        "SPECULATIVE": ('<span style="background:#EDE8DE;color:#7A5F45;padding:2px 8px;'
                        'border-radius:10px;font-size:11px;font-weight:700;">SPECULATIVE</span>'),
    }
    html = (
        f'<p style="color:#7A5F45;font-size:12px;margin-bottom:18px;">'
        f'Research as of <b>{as_of}</b>. Short interest: FINRA settlement May 29, 2026. '
        f'Borrow rates: Interactive Brokers live. '
        f'Re-run research periodically for fresh short interest levels.</p>'
        f'<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(520px,1fr));gap:20px;">'
    )
    for r in research:
        hdr  = _TIER_HDR.get(r["risk_tier"], "#1B7A6E")
        bdg  = _TIER_BADGE.get(r["risk_tier"], "")
        dtc_s = f"{r['days_to_cover']:.1f}" if r["days_to_cover"] else "N/A"
        src_html = "".join(
            f'<a href="{url}" target="_blank" '
            f'style="color:#1B7A6E;text-decoration:none;font-size:11px;margin-right:10px;">'
            f'↗ {lbl}</a>'
            for lbl, url in r["sources"]
        )
        html += (
            f'<div style="background:#FFFFFF;border-radius:8px;border:1px solid #E8D5B0;'
            f'overflow:hidden;box-shadow:0 2px 8px rgba(44,26,10,.08);">'
            # header
            f'<div style="background:{hdr};padding:14px 18px;display:flex;'
            f'justify-content:space-between;align-items:center;">'
            f'<div><span style="font-size:22px;font-weight:800;color:#fff;">{r["ticker"]}</span>'
            f'<span style="font-size:13px;color:rgba(255,255,255,.75);margin-left:10px;">'
            f'{r["company"]}</span></div>'
            f'<div>{bdg}</div></div>'
            # metrics strip
            f'<div style="padding:12px 18px;background:#F8F5EF;display:flex;gap:22px;'
            f'flex-wrap:wrap;border-bottom:1px solid #E8D5B0;">'
            f'<div><div style="font-size:10px;color:#7A5F45;text-transform:uppercase;'
            f'letter-spacing:.5px;">Short % Float</div>'
            f'<div style="font-size:18px;font-weight:700;color:#B82020;">'
            f'{r["short_float_pct"]:.1f}%</div></div>'
            f'<div><div style="font-size:10px;color:#7A5F45;text-transform:uppercase;'
            f'letter-spacing:.5px;">Days to Cover</div>'
            f'<div style="font-size:18px;font-weight:700;color:#2C1A0A;">{dtc_s}</div></div>'
            f'<div><div style="font-size:10px;color:#7A5F45;text-transform:uppercase;'
            f'letter-spacing:.5px;">Borrow Rate</div>'
            f'<div style="font-size:18px;font-weight:700;color:#D4580A;">'
            f'{r["borrow_rate_label"]}</div></div>'
            f'<div style="flex:1;min-width:150px;">'
            f'<div style="font-size:10px;color:#7A5F45;text-transform:uppercase;'
            f'letter-spacing:.5px;">Catalyst</div>'
            f'<div style="font-size:13px;font-weight:600;color:#2C1A0A;">{r["catalyst"]}</div>'
            f'<div style="font-size:12px;color:#1B7A6E;font-weight:600;">'
            f'{r["catalyst_date"]}</div></div></div>'
            # detail body
            f'<div style="padding:14px 18px;">'
            f'<div style="margin-bottom:10px;">'
            f'<div style="font-size:11px;font-weight:700;color:#7A5F45;'
            f'text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">'
            f'\U0001f4cb Catalyst Detail</div>'
            f'<div style="font-size:12.5px;color:#2C1A0A;line-height:1.5;">'
            f'{r["catalyst_detail"]}</div></div>'
            f'<div style="margin-bottom:10px;">'
            f'<div style="font-size:11px;font-weight:700;color:#1B7A6E;'
            f'text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">'
            f'\U0001f4c8 Entry Strategy</div>'
            f'<div style="font-size:12.5px;color:#2C1A0A;line-height:1.5;">'
            f'{r["entry_strategy"]}</div></div>'
            f'<div style="margin-bottom:10px;">'
            f'<div style="font-size:11px;font-weight:700;color:#B82020;'
            f'text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px;">'
            f'⚠️ Failed Squeeze Risk</div>'
            f'<div style="font-size:12.5px;color:#2C1A0A;line-height:1.5;">'
            f'{r["squeeze_risk"]}</div></div>'
            f'<div style="margin-top:10px;padding-top:10px;border-top:1px solid #E8D5B0;">'
            f'<div style="font-size:10px;font-weight:600;color:#7A5F45;margin-bottom:5px;">'
            f'SOURCES</div>{src_html}</div>'
            f'</div></div>'
        )
    html += "</div>"
    return html


def export_html_squeeze_aq(out: "Path | None" = None) -> Path:
    """
    Alpha Query Short Squeeze Candidates page.
    Writes to web/squeeze.html by default.
    Research data is embedded in _SQUEEZE_RESEARCH (last refreshed June 11, 2026).
    """
    WEB_DIR.mkdir(exist_ok=True)
    if out is None:
        out = WEB_DIR / "squeeze.html"

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(_to_aq_theme(fig), full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    research   = _SQUEEZE_RESEARCH
    as_of_date = "June 11, 2026"

    div_table  = to_div(_fig_squeeze_table(research),   "chart-sq-table")
    div_map    = to_div(_fig_squeeze_scatter(research),  "chart-sq-map")
    cards_html = _squeeze_research_cards_html(research, as_of_date)

    # ── stats bar ─────────────────────────────────────────────────────────────
    n_total    = len(research)
    avg_sf     = sum(r["short_float_pct"] for r in research) / n_total
    max_sf_r   = max(research, key=lambda r: r["short_float_pct"])
    borrow_lst = [r for r in research if r["borrow_rate_pct"]]
    max_b_r    = max(borrow_lst, key=lambda r: r["borrow_rate_pct"]) if borrow_lst else research[0]
    high_risk  = sum(1 for r in research if r["risk_tier"] == "HIGH")

    stats_html = f"""<div class="aq-stats">
      <div class="aq-stat-card"><div class="aq-stat-label">Candidates</div>
        <div class="aq-stat-value">{n_total}</div>
        <div class="aq-stat-sub">short float &gt;20%</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Avg Short Float</div>
        <div class="aq-stat-value aq-neg">{avg_sf:.1f}%</div>
        <div class="aq-stat-sub">across all candidates</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Most Shorted</div>
        <div class="aq-stat-value aq-neg">{max_sf_r["ticker"]}</div>
        <div class="aq-stat-sub">{max_sf_r["short_float_pct"]:.1f}% of float</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Highest Borrow</div>
        <div class="aq-stat-value aq-neg">{max_b_r["ticker"]}</div>
        <div class="aq-stat-sub">{max_b_r["borrow_rate_label"]} annualized</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">High Risk Tier</div>
        <div class="aq-stat-value {'aq-neg' if high_risk else ''}">{high_risk}</div>
        <div class="aq-stat-sub">of {n_total} candidates</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Research Date</div>
        <div class="aq-stat-value" style="font-size:15px;">{as_of_date}</div>
        <div class="aq-stat-sub">FINRA settle May 29, 2026</div></div>
    </div>"""

    _tab_style = (
        ".aq-tabs{display:flex;flex-wrap:wrap;background:#fff;border-bottom:2px solid #E8D5B0;"
        "padding:0 16px;gap:0}"
        ".aq-tab{padding:10px 15px;cursor:pointer;border:none;background:none;color:#7A5F45;"
        "font-size:12.5px;border-bottom:3px solid transparent;transition:.15s;white-space:nowrap}"
        ".aq-tab:hover{color:#1B7A6E}"
        ".aq-tab-active{color:#1B7A6E!important;border-bottom-color:#1B7A6E!important;font-weight:600}"
        ".aq-section{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:16px 20px;background:#FFFDF0}"
        ".aq-section-active{position:static;visibility:visible}"
    )

    nav_html = _build_nav_html("RESEARCH", "Squeeze")
    updated  = _fmt_stamp()

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Alpha Query — Short Squeeze Candidates</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}}
.aq-header::before{{left:-50px}}.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
{_tab_style}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;margin-bottom:16px;box-shadow:0 1px 5px rgba(44,26,10,.07)}}
.research-section{{padding:20px;background:#FFFDF0}}
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
@media(max-width:640px){{
  .aq-logo{{font-size:26px}}.aq-stat-card{{min-width:45%}}
  .aq-tab{{padding:8px 10px;font-size:11.5px}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">Short Squeeze Candidates &nbsp;&middot;&nbsp; High Short Interest + Catalyst</div>
      <div class="aq-sub">Research: {as_of_date} &nbsp;&middot;&nbsp; Short float &gt;20% screened &nbsp;&middot;&nbsp; IB live borrow rates &nbsp;&middot;&nbsp; Updated {updated}</div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;&middot;&nbsp; For Professional Distribution &nbsp;&middot;&nbsp; Confidential
  &nbsp;&middot;&nbsp; Data: Finviz, MarketBeat, IB borrow rates, public news &nbsp;&middot;&nbsp; Not investment advice
</footer>

<div style="max-width:1180px;margin:12px auto 0;padding:0 16px">
  <a href="squeeze_shorts.html" style="display:block;background:#7A2E2E;color:#fff;border-radius:8px;padding:11px 16px;text-decoration:none;font-size:12.5px">
    <b>&#128315; New &mdash; JPM 3Q26 Top Shorts, screened:</b> J.P. Morgan's high-conviction short ideas run through our MA-stretch + STORM read,
    bucketed into <b>valid shorts</b> vs <b>bounce / squeeze risks</b> &nbsp;&rsaquo;
  </a>
</div>

{stats_html}

<nav class="aq-tabs">
  <button class="aq-tab aq-tab-active" onclick="show('table',this)">&#128203; Screener Table</button>
  <button class="aq-tab" onclick="show('map',this)">&#127919; Squeeze Map</button>
  <button class="aq-tab" onclick="show('research',this)">&#128270; Research Cards</button>
</nav>

<div id="sec-table" class="aq-section aq-section-active">
  <div class="aq-chart-wrap">{div_table}</div>
</div>
<div id="sec-map" class="aq-section">
  <div class="aq-chart-wrap">{div_map}</div>
</div>
<div id="sec-research" class="aq-section">
  <div class="research-section">{cards_html}</div>
</div>

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}  ({out.stat().st_size:,} bytes)")
    return out


# ── portfolio hedge designer ──────────────────────────────────────────────────
# Research date: June 11, 2026
# Portfolio: SPY + QQQ + XLK + XLY + SMH + DRAM (tech/semi concentrated)
# Data sources: CBOE, Barchart, Direxion, ProShares, MarketChameleon, VolatilityBox

_HEDGE_MARKET_DATA = dict(
    vix_spot          = 15.25,   # VIX spot (June 11, 2026)
    spy_iv_30d        = 18.02,   # SPY 30-day implied vol %
    spy_hv_30d        = 12.85,   # SPY 30-day realized vol %
    spy_iv_rank       = 44.61,   # SPY IV rank (1-yr range)
    spy_iv_pct        = 86.0,    # SPY IV percentile (vs past year)
    put_skew_pct      = 14,      # SPX 3M put skew: 14th-pct LOW — puts CHEAP
    call_skew_pct     = 60,      # SPX 3M call skew: 60th-pct HIGH — calls bid
    iv_premium        = 5.17,    # IV – HV gap (options rich vs realized)
    as_of             = "June 11, 2026",
)

_HEDGE_PORTFOLIO = [
    # (ticker, label, weight, beta_to_spy)
    ("SPY",  "S&P 500 Broad Market",       0.30, 1.00),
    ("QQQ",  "Nasdaq-100",                 0.25, 1.12),
    ("XLK",  "Technology Select Sector",   0.15, 1.18),
    ("XLY",  "Consumer Discretionary",     0.10, 1.08),
    ("SMH",  "VanEck Semiconductors",      0.10, 1.55),
    ("DRAM", "Roundhill Memory/AI Chips",  0.10, 1.75),
]
_PORT_BETA = sum(w * b for _, _, w, b in _HEDGE_PORTFOLIO)   # ≈ 1.20

_HEDGE_INSTRUMENTS = [
    dict(
        name        = "SPY Put Spread\n5%/12% OTM · 3-Month",
        short_name  = "SPY Put Spread",
        instrument  = "SPY puts",
        type        = "Options",
        hedge_size  = 40,        # % of portfolio notional
        cost_low    = 1.5,       # annualised cost % of notional hedged
        cost_high   = 2.0,
        max_payout  = 2.8,       # % of total portfolio at spread max
        activation  = "BASELINE",
        trigger     = "Always on — roll quarterly",
        best_for    = "Broad market correction −5% to −20%",
        pros        = ("Most liquid index option globally. "
                       "Low bid/ask slippage. Spread reduces net debit by ~40%. "
                       "Put skew at 14th-percentile LOW = cheapest in a year."),
        cons        = ("Capped at 12% OTM level — no additional payout below. "
                       "Expires worthless in flat/up markets."),
        risk_tier   = "CORE",
        sources     = [("Barchart SPY Volatility", "https://www.barchart.com/etfs-funds/quotes/SPY/volatility-charts"),
                       ("CBOE SKEW Dashboard", "https://www.cboe.com/us/indices/dashboard/skew/"),
                       ("Schwab Hedging Guide", "https://www.schwab.com/learn/story/how-to-hedge-your-portfolio")],
    ),
    dict(
        name        = "QQQ Put Spread\n5%/12% OTM · 3-Month",
        short_name  = "QQQ Put Spread",
        instrument  = "QQQ puts",
        type        = "Options",
        hedge_size  = 30,
        cost_low    = 2.0,
        cost_high   = 2.5,
        max_payout  = 2.1,
        activation  = "BASELINE",
        trigger     = "Always on — roll quarterly",
        best_for    = "Tech/growth rotation; QQQ underperforming SPY",
        pros        = ("Captures tech-specific vol premium. "
                       "QQQ IV typically 15–20% above SPY = bigger delta per dollar. "
                       "Portfolio is 50%+ tech by weight."),
        cons        = ("QQQ puts are more expensive per dollar protected than SPY. "
                       "Redundant overlap with SPY puts in broad selloffs."),
        risk_tier   = "CORE",
        sources     = [("OptionCharts QQQ IV Skew", "https://optioncharts.io/options/QQQ/volatility-skew"),
                       ("MarketChameleon QQQ Skew", "https://marketchameleon.com/Overview/QQQ/VolatilitySkew/"),
                       ("Barchart QQQ Expected Move", "https://www.barchart.com/etfs-funds/quotes/QQQ/expected-move")],
    ),
    dict(
        name        = "VIX Calls\n25-Strike · 2-Month",
        short_name  = "VIX 25-Strike Calls",
        instrument  = "VIX calls",
        type        = "Options",
        hedge_size  = 3,
        cost_low    = 0.4,
        cost_high   = 0.6,
        max_payout  = 12.0,
        activation  = "BASELINE",
        trigger     = "Always on — non-linear tail insurance",
        best_for    = "Flash crash · credit event · VIX spike 15→30+",
        pros        = ("Non-linear payoff: VIX spikes faster than equities fall. "
                       "Cheapest tail-risk insurance at VIX 15 (below long-run avg of 19). "
                       "5–15× return in a crash from a 3% portfolio allocation."),
        cons        = ("Cash-settled to VIX futures (not spot) — subtle tracking. "
                       "Rapid theta decay. VIX reverts quickly after spikes — need timely exit."),
        risk_tier   = "CORE",
        sources     = [("CBOE VIX Term Structure", "https://www.cboe.com/tradable-products/vix/term-structure/"),
                       ("VolatilityBox VIX Hedging", "https://volatilitybox.com/research/hedging-with-volatility/"),
                       ("OptionAlpha VIX Strategy", "https://optionalpha.com/blog/vix-portfolio-hedging-strategy")],
    ),
    dict(
        name        = "SOXS\n3× Inverse Semiconductors",
        short_name  = "SOXS (3× Semi Bear)",
        instrument  = "SOXS",
        type        = "Inverse ETF",
        hedge_size  = 7,
        cost_low    = 1.0,
        cost_high   = 3.5,
        max_payout  = 8.0,
        activation  = "CONDITIONAL",
        trigger     = "SMH closes below 20-day MA on above-avg volume",
        best_for    = "Semiconductor-specific correction; earnings miss; AI capex pullback",
        pros        = ("Direct 3× inverse exposure to the NYSE Semiconductor Index. "
                       "No expiration; easy entry/exit. "
                       "AUM $2B+ means acceptable liquidity."),
        cons        = ("1.0% expense ratio + daily rebalance decay can erode 5–15%/month "
                       "in choppy sideways markets. Hold period must be SHORT (1–3 weeks max). "
                       "3× leverage amplifies adverse days severely."),
        risk_tier   = "TACTICAL",
        sources     = [("Direxion SOXS", "https://www.direxion.com/product/daily-semiconductor-bull-bear-3x-etfs"),
                       ("ETFdb SOXS", "https://etfdb.com/etf/SOXS/"),
                       ("Yahoo Finance SOXS", "https://finance.yahoo.com/quote/SOXS/")],
    ),
    dict(
        name        = "PSQ\n1× Inverse QQQ",
        short_name  = "PSQ (1× QQQ Bear)",
        instrument  = "PSQ",
        type        = "Inverse ETF",
        hedge_size  = 12,
        cost_low    = 0.95,
        cost_high   = 1.5,
        max_payout  = 3.5,
        activation  = "CONDITIONAL",
        trigger     = "QQQ breaks 50-day MA and holds below for 2+ days",
        best_for    = "Sustained multi-week tech downtrend; avoids 3× decay",
        pros        = ("Simple 1× inverse — no leverage decay. "
                       "0.95% expense ratio (ProShares). "
                       "Suitable for multi-week holds unlike 3× products."),
        cons        = ("Only 1× — needs larger position to match protection. "
                       "Underperforms SQQQ in sharp, fast selloffs."),
        risk_tier   = "TACTICAL",
        sources     = [("ProShares PSQ", "https://www.proshares.com/our-etfs/leveraged-and-inverse/sqqq"),
                       ("ETFdb PSQ", "https://etfdb.com/etf/PSQ/"),
                       ("US News PSQ", "https://money.usnews.com/funds/etfs/trading-inverse-equity/proshares-short-qqq/psq")],
    ),
    dict(
        name        = "SMH Puts\nATM · 30-Day",
        short_name  = "SMH ATM Puts",
        instrument  = "SMH puts",
        type        = "Options",
        hedge_size  = 15,
        cost_low    = 4.0,
        cost_high   = 6.0,
        max_payout  = 5.0,
        activation  = "CONDITIONAL",
        trigger     = "Pre-earnings for TSMC/NVDA/AMD; revenue warning; memory price downturn",
        best_for    = "Earnings-driven semi crash; AI capex shock; memory cycle turn",
        pros        = ("Direct hedge for highest-beta portfolio component (SMH + DRAM = 20%). "
                       "ATM puts offer full delta from day 1. "
                       "Captures idiosyncratic semi risk that SPY puts miss."),
        cons        = ("SMH IV significantly above SPY IV — expensive. "
                       "Thin options market vs. SPY/QQQ; wider bid/ask. "
                       "30-day tenor means frequent rolling."),
        risk_tier   = "TACTICAL",
        sources     = [("Barchart SMH Options", "https://www.barchart.com/etfs-funds/quotes/SMH/options"),
                       ("StockAnalysis SMH", "https://stockanalysis.com/etf/smh/"),
                       ("ETFdb SMH vs SOXX", "https://etfdb.com/tool/etf-comparison/SMH-SOXX/")],
    ),
]

# Scenario analysis: SPY return → unhedged portfolio → hedged portfolio
# Baseline hedge: SPY put spread (40% notional) + QQQ put spread (30% notional) + VIX calls (3%)
# Combined hedge annual cost: ~1.4% of total portfolio
_HEDGE_SCENARIOS = [
    dict(label="Bull Run\n+15% SPY",    spy=15,  unhedged=18.0,  hedged=16.6, note="Soft landing; Fed cuts delivered"),
    dict(label="Soft Landing\n+8% SPY", spy=8,   unhedged=9.6,   hedged=8.2,  note="Rate cuts; earnings hold"),
    dict(label="Flat / Chop\n0%",       spy=0,   unhedged=0.0,   hedged=-1.4, note="Sideways market; cost drag only"),
    dict(label="−10% Correction",       spy=-10, unhedged=-12.0, hedged=-8.0, note="Fed hawkish; credit tightening"),
    dict(label="−20% Bear Market",      spy=-20, unhedged=-24.0, hedged=-15.0, note="Recession fears; earnings cuts"),
    dict(label="−35% Crash",            spy=-35, unhedged=-42.0, hedged=-25.0, note="Credit event; VIX 40+; systemic"),
]


def _fig_hedge_scenarios() -> go.Figure:
    """Grouped bar: unhedged vs. hedged portfolio across 6 market scenarios."""
    labels    = [s["label"]    for s in _HEDGE_SCENARIOS]
    unhedged  = [s["unhedged"] for s in _HEDGE_SCENARIOS]
    hedged    = [s["hedged"]   for s in _HEDGE_SCENARIOS]
    notes     = [s["note"]     for s in _HEDGE_SCENARIOS]

    hover_u = [f"<b>{l}</b><br>Unhedged: {u:+.1f}%<br><i>{n}</i>"
               for l, u, n in zip(labels, unhedged, notes)]
    hover_h = [f"<b>{l}</b><br>Hedged: {h:+.1f}%<br><i>{n}</i>"
               for l, h, n in zip(labels, hedged, notes)]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        name="Unhedged Portfolio",
        x=labels, y=unhedged,
        marker_color=[COL_RED if v < 0 else COL_GREEN for v in unhedged],
        opacity=0.65,
        hovertemplate="%{customdata}<extra></extra>",
        customdata=hover_u,
    ))
    fig.add_trace(go.Bar(
        name="Hedged Portfolio",
        x=labels, y=hedged,
        marker_color=[COL_TEAL if v >= 0 else COL_ORANGE for v in hedged],
        opacity=0.90,
        hovertemplate="%{customdata}<extra></extra>",
        customdata=hover_h,
    ))
    fig.add_hline(y=0, line_width=1, line_color=GRID)
    # Savings annotations on loss scenarios
    for i, s in enumerate(_HEDGE_SCENARIOS):
        if s["unhedged"] < 0:
            saved = s["hedged"] - s["unhedged"]
            fig.add_annotation(
                x=s["label"], y=s["hedged"] + 0.8,
                text=f"+{saved:.1f}%", showarrow=False,
                font=dict(size=10, color=COL_TEAL, family="Inter"),
            )
    fig.update_layout(**_layout(
        title=f"Scenario Analysis — Hedged vs Unhedged  "
              f"(Portfolio beta {_PORT_BETA:.2f}×  ·  Baseline hedge cost ~1.4%/yr)",
        height=480,
        barmode="group",
        xaxis=dict(tickfont=dict(size=11)),
        yaxis=dict(title="Portfolio Return (%)", ticksuffix="%",
                   showgrid=True, gridcolor=GRID),
        legend=dict(x=0.01, y=0.99),
    ))
    return fig


def _fig_hedge_scatter() -> go.Figure:
    """Bubble chart: X = annualised cost, Y = max portfolio payout, size = hedge size %."""
    _TIER_COLOR = {"CORE": COL_TEAL, "TACTICAL": COL_ORANGE}
    fig = go.Figure()
    for tier in ("CORE", "TACTICAL"):
        rows = [h for h in _HEDGE_INSTRUMENTS if h["risk_tier"] == tier]
        fig.add_trace(go.Scatter(
            x=[(r["cost_low"] + r["cost_high"]) / 2 for r in rows],
            y=[r["max_payout"]                       for r in rows],
            mode="markers+text",
            name=tier,
            text=[r["short_name"] for r in rows],
            textposition="top center",
            textfont=dict(size=10, color=_TIER_COLOR[tier]),
            marker=dict(
                size=[max(16, r["hedge_size"] * 1.6) for r in rows],
                color=_TIER_COLOR[tier],
                opacity=0.78,
                line=dict(width=1.5, color="white"),
            ),
            customdata=[
                (f"<b>{r['short_name']}</b><br>"
                 f"Type: {r['type']}<br>"
                 f"Hedge Size: {r['hedge_size']}% of portfolio<br>"
                 f"Ann. Cost: {r['cost_low']:.1f}–{r['cost_high']:.1f}%<br>"
                 f"Max Portfolio Payout: {r['max_payout']:.1f}%<br>"
                 f"Activation: {r['activation']}<br>"
                 f"<i>{r['best_for']}</i>")
                for r in rows
            ],
            hovertemplate="%{customdata}<extra></extra>",
        ))
    fig.update_layout(**_layout(
        title="Cost vs. Protection Map  (bubble size = hedge position size % of portfolio)",
        height=520,
        xaxis=dict(title="Annualised Cost (% of notional hedged)", ticksuffix="%",
                   showgrid=True, gridcolor=GRID),
        yaxis=dict(title="Max Portfolio Payout (%)", ticksuffix="%",
                   showgrid=True, gridcolor=GRID),
        legend=dict(title="Tier", x=0.01, y=0.99),
    ))
    return fig


def _fig_hedge_table() -> go.Figure:
    """Plotly table: full hedge instrument matrix."""
    _TIER_FILL = {"CORE": "#D4EFE8", "TACTICAL": "#FDE8CC"}
    instr = _HEDGE_INSTRUMENTS
    fills = [[_TIER_FILL.get(h["risk_tier"], "#fff") for h in instr]] * 9

    fig = go.Figure(go.Table(
        columnwidth=[160, 70, 80, 100, 90, 130, 180, 80],
        header=dict(
            values=["<b>Instrument</b>", "<b>Type</b>", "<b>Hedge Size</b>",
                    "<b>Ann. Cost</b>", "<b>Max Payout</b>",
                    "<b>Activation</b>", "<b>Best For</b>", "<b>Tier</b>"],
            fill_color="#1B7A6E",
            font=dict(color="white", size=12),
            align="center", height=36,
        ),
        cells=dict(
            values=[
                [h["short_name"]                                        for h in instr],
                [h["type"]                                              for h in instr],
                [f"{h['hedge_size']}% notional"                        for h in instr],
                [f"{h['cost_low']:.1f}–{h['cost_high']:.1f}%/yr"      for h in instr],
                [f"{h['max_payout']:.1f}% portfolio"                   for h in instr],
                [h["activation"]                                        for h in instr],
                [h["best_for"]                                          for h in instr],
                [h["risk_tier"]                                         for h in instr],
            ],
            fill_color=fills,
            font=dict(color="#2C1A0A", size=11),
            align=["left","center","center","center","center","center","left","center"],
            height=30,
        ),
    ))
    fig.update_layout(
        paper_bgcolor="#FAFAF5",
        margin=dict(l=0, r=0, t=0, b=0),
        height=max(480, 36 + 30 * len(instr) + 20),
    )
    return fig


def _hedge_research_html() -> str:
    """Detailed hedge strategy research notes HTML."""
    md = _HEDGE_MARKET_DATA
    _TIER_HDR  = {"CORE": "#1B7A6E", "TACTICAL": "#D4580A"}
    _TIER_BADGE = {
        "CORE":     ('<span style="background:#D4EFE8;color:#1B7A6E;padding:2px 8px;'
                     'border-radius:10px;font-size:11px;font-weight:700;">CORE — Baseline</span>'),
        "TACTICAL": ('<span style="background:#FDE8CC;color:#D4580A;padding:2px 8px;'
                     'border-radius:10px;font-size:11px;font-weight:700;">TACTICAL — Conditional</span>'),
    }

    # Portfolio beta breakdown table
    port_rows = "".join(
        f'<tr><td style="padding:5px 10px;font-weight:600;">{t}</td>'
        f'<td style="padding:5px 10px;color:#7A5F45;">{lbl}</td>'
        f'<td style="padding:5px 10px;text-align:right;">{w*100:.0f}%</td>'
        f'<td style="padding:5px 10px;text-align:right;font-weight:600;">{b:.2f}×</td>'
        f'<td style="padding:5px 10px;text-align:right;color:#B82020;font-weight:700;">'
        f'{w*b:.3f}</td></tr>'
        for t, lbl, w, b in _HEDGE_PORTFOLIO
    )

    html = f"""
<div style="margin-bottom:24px;padding:18px 22px;background:#fff;border-radius:8px;
  border:1px solid #E8D5B0;box-shadow:0 2px 6px rgba(44,26,10,.07);">
  <div style="font-size:14px;font-weight:700;color:#1B7A6E;margin-bottom:12px;">
    📊 Market Volatility Context — {md['as_of']}
  </div>
  <div style="display:flex;flex-wrap:wrap;gap:16px;margin-bottom:14px;">
    <div style="background:#F8F5EF;padding:10px 16px;border-radius:6px;min-width:130px;">
      <div style="font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;">VIX Spot</div>
      <div style="font-size:22px;font-weight:800;color:#2C1A0A;">{md['vix_spot']}</div>
      <div style="font-size:11px;color:#1B7A6E;">Below 5-yr avg of 19</div>
    </div>
    <div style="background:#F8F5EF;padding:10px 16px;border-radius:6px;min-width:130px;">
      <div style="font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;">SPY 30-Day IV</div>
      <div style="font-size:22px;font-weight:800;color:#2C1A0A;">{md['spy_iv_30d']}%</div>
      <div style="font-size:11px;color:#7A5F45;">HV: {md['spy_hv_30d']}% (IV premium: {md['iv_premium']:.1f}pp)</div>
    </div>
    <div style="background:#F8F5EF;padding:10px 16px;border-radius:6px;min-width:130px;">
      <div style="font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;">SPY IV Rank</div>
      <div style="font-size:22px;font-weight:800;color:#D4580A;">{md['spy_iv_rank']:.0f}%</div>
      <div style="font-size:11px;color:#7A5F45;">IV Percentile: {md['spy_iv_pct']:.0f}%</div>
    </div>
    <div style="background:#D4EFE8;padding:10px 16px;border-radius:6px;min-width:160px;border:1px solid #1B7A6E;">
      <div style="font-size:10px;color:#1B7A6E;text-transform:uppercase;letter-spacing:.5px;font-weight:700;">⚡ Key Signal</div>
      <div style="font-size:15px;font-weight:800;color:#1B7A6E;">Put Skew: {md['put_skew_pct']}th pct LOW</div>
      <div style="font-size:11.5px;color:#2C1A0A;">Protective puts are the cheapest they've been in over a year relative to calls. NOW is the efficient time to buy.</div>
    </div>
  </div>
  <div style="font-size:12.5px;color:#2C1A0A;line-height:1.6;">
    <b>Why buy now:</b> SPX 3-month put skew has fallen to the 14th-percentile LOW while call skew sits at the
    60th-percentile HIGH — investors have been buying upside calls aggressively, suppressing put demand.
    This creates an asymmetric opportunity: protective puts are priced near their cheapest relative level
    in 12+ months, even though VIX IV percentile (86%) shows the market still prices in more vol than realized.
    The IV/HV premium of {md['iv_premium']:.1f}pp means options remain slightly rich in absolute terms,
    making put <i>spreads</i> (buying one strike, selling a lower one) the most capital-efficient structure.
  </div>
</div>

<div style="margin-bottom:24px;padding:18px 22px;background:#fff;border-radius:8px;
  border:1px solid #E8D5B0;box-shadow:0 2px 6px rgba(44,26,10,.07);">
  <div style="font-size:14px;font-weight:700;color:#1B7A6E;margin-bottom:10px;">
    🏗️ Portfolio Beta Decomposition
  </div>
  <table style="width:100%;border-collapse:collapse;font-size:12.5px;">
    <thead>
      <tr style="background:#F0E8D0;">
        <th style="padding:6px 10px;text-align:left;color:#7A5F45;">Ticker</th>
        <th style="padding:6px 10px;text-align:left;color:#7A5F45;">Description</th>
        <th style="padding:6px 10px;text-align:right;color:#7A5F45;">Weight</th>
        <th style="padding:6px 10px;text-align:right;color:#7A5F45;">Beta to SPY</th>
        <th style="padding:6px 10px;text-align:right;color:#7A5F45;">Beta Contribution</th>
      </tr>
    </thead>
    <tbody>{port_rows}</tbody>
    <tfoot>
      <tr style="background:#1B7A6E;">
        <td colspan="4" style="padding:7px 10px;color:#fff;font-weight:700;">Portfolio Weighted Beta</td>
        <td style="padding:7px 10px;text-align:right;color:#fff;font-weight:800;font-size:14px;">{_PORT_BETA:.3f}×</td>
      </tr>
    </tfoot>
  </table>
  <div style="font-size:12px;color:#7A5F45;margin-top:10px;">
    Beta sources: PortfoliosLab (XLK/SMH), ETFdb, Yahoo Finance rolling 60-day calculation as of {md['as_of']}.
    DRAM beta estimated from constituent overlap with SMH + AI/memory sector exposure.
    In a −20% SPY drawdown, this portfolio loses approximately −24% unhedged.
  </div>
</div>

<div style="font-size:14px;font-weight:700;color:#2C1A0A;margin-bottom:14px;">
  🛡️ Instrument-by-Instrument Analysis
</div>
<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(500px,1fr));gap:18px;">"""

    for h in _HEDGE_INSTRUMENTS:
        hdr   = _TIER_HDR.get(h["risk_tier"], "#1B7A6E")
        badge = _TIER_BADGE.get(h["risk_tier"], "")
        src_html = "".join(
            f'<a href="{url}" target="_blank" style="color:#1B7A6E;text-decoration:none;'
            f'font-size:11px;margin-right:10px;">↗ {lbl}</a>'
            for lbl, url in h["sources"]
        )
        html += (
            f'<div style="background:#fff;border-radius:8px;border:1px solid #E8D5B0;'
            f'overflow:hidden;box-shadow:0 2px 6px rgba(44,26,10,.07);">'
            f'<div style="background:{hdr};padding:12px 18px;display:flex;'
            f'justify-content:space-between;align-items:center;">'
            f'<span style="font-size:15px;font-weight:800;color:#fff;white-space:pre-line;">'
            f'{h["short_name"]}</span>{badge}</div>'
            f'<div style="padding:10px 18px;background:#F8F5EF;display:flex;gap:18px;'
            f'flex-wrap:wrap;border-bottom:1px solid #E8D5B0;font-size:12px;">'
            f'<div><div style="font-size:10px;color:#7A5F45;text-transform:uppercase;'
            f'letter-spacing:.4px;">Position Size</div>'
            f'<div style="font-size:16px;font-weight:700;">{h["hedge_size"]}% notional</div></div>'
            f'<div><div style="font-size:10px;color:#7A5F45;text-transform:uppercase;'
            f'letter-spacing:.4px;">Ann. Cost</div>'
            f'<div style="font-size:16px;font-weight:700;color:#D4580A;">'
            f'{h["cost_low"]:.1f}–{h["cost_high"]:.1f}%</div></div>'
            f'<div><div style="font-size:10px;color:#7A5F45;text-transform:uppercase;'
            f'letter-spacing:.4px;">Max Payout</div>'
            f'<div style="font-size:16px;font-weight:700;color:#1B7A6E;">'
            f'{h["max_payout"]:.1f}% portfolio</div></div>'
            f'<div style="flex:1;min-width:120px;"><div style="font-size:10px;color:#7A5F45;'
            f'text-transform:uppercase;letter-spacing:.4px;">Activation</div>'
            f'<div style="font-size:12px;font-weight:700;color:#2C1A0A;">{h["activation"]}</div>'
            f'<div style="font-size:11px;color:#7A5F45;">{h["trigger"]}</div></div></div>'
            f'<div style="padding:12px 18px;font-size:12.5px;">'
            f'<div style="margin-bottom:8px;"><b style="color:#1B7A6E;">Best for:</b> '
            f'{h["best_for"]}</div>'
            f'<div style="margin-bottom:4px;"><b style="color:#1B7A6E;">✅ Pros:</b> '
            f'{h["pros"]}</div>'
            f'<div style="margin-bottom:8px;"><b style="color:#B82020;">⚠ Cons:</b> '
            f'{h["cons"]}</div>'
            f'<div style="padding-top:8px;border-top:1px solid #E8D5B0;">'
            f'<span style="font-size:10px;font-weight:600;color:#7A5F45;">SOURCES: </span>'
            f'{src_html}</div></div></div>'
        )

    html += """</div>

<div style="margin-top:24px;padding:14px 18px;background:#FFF8E8;border-radius:8px;
  border:1px solid #E8A838;font-size:12px;color:#7A5F45;">
  <b>Disclaimer:</b> This hedge analysis is for research and informational purposes only.
  Options and leveraged ETFs carry significant risk of loss. Hedge ratios assume equal-weighted
  portfolio composition; actual sizing should reflect real position weights and tax considerations.
  Annualised costs are estimates based on June 2026 market conditions and will change with volatility.
  Consult your broker or advisor before implementing. All data sourced from CBOE, Barchart,
  ProShares, Direxion, and public market data as of June 11, 2026.
</div>"""
    return html


def export_html_hedge_aq(out: "Path | None" = None) -> Path:
    """
    Alpha Query Portfolio Hedge Designer page.
    Writes to web/hedge.html by default.
    Research: June 11, 2026. Portfolio: SPY + QQQ + XLK + XLY + SMH + DRAM.
    """
    WEB_DIR.mkdir(exist_ok=True)
    if out is None:
        out = WEB_DIR / "hedge.html"

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(_to_aq_theme(fig), full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    div_table    = to_div(_fig_hedge_table(),     "chart-hg-table")
    div_scenario = to_div(_fig_hedge_scenarios(), "chart-hg-scen")
    div_scatter  = to_div(_fig_hedge_scatter(),   "chart-hg-scat")
    research_html = _hedge_research_html()

    md = _HEDGE_MARKET_DATA
    n_core     = sum(1 for h in _HEDGE_INSTRUMENTS if h["risk_tier"] == "CORE")
    n_tactical = sum(1 for h in _HEDGE_INSTRUMENTS if h["risk_tier"] == "TACTICAL")
    baseline_cost_low  = sum(h["cost_low"]  * h["hedge_size"] / 100
                             for h in _HEDGE_INSTRUMENTS if h["activation"] == "BASELINE")
    baseline_cost_high = sum(h["cost_high"] * h["hedge_size"] / 100
                             for h in _HEDGE_INSTRUMENTS if h["activation"] == "BASELINE")

    stats_html = f"""<div class="aq-stats">
      <div class="aq-stat-card"><div class="aq-stat-label">VIX Spot</div>
        <div class="aq-stat-value">{md['vix_spot']}</div>
        <div class="aq-stat-sub">below 5-yr avg of 19</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Portfolio Beta</div>
        <div class="aq-stat-value aq-neg">{_PORT_BETA:.2f}×</div>
        <div class="aq-stat-sub">vs SPY (tech/semi tilt)</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Put Skew Pct</div>
        <div class="aq-stat-value aq-pos">{md['put_skew_pct']}th</div>
        <div class="aq-stat-sub">historically cheap puts ✓</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">SPY IV / HV</div>
        <div class="aq-stat-value">{md['spy_iv_30d']} / {md['spy_hv_30d']}</div>
        <div class="aq-stat-sub">IV rank {md['spy_iv_rank']:.0f}% · pct {md['spy_iv_pct']:.0f}%</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Baseline Hedge Cost</div>
        <div class="aq-stat-value">{baseline_cost_low:.1f}–{baseline_cost_high:.1f}%</div>
        <div class="aq-stat-sub">annualised % of portfolio</div></div>
      <div class="aq-stat-card"><div class="aq-stat-label">Instruments</div>
        <div class="aq-stat-value">{len(_HEDGE_INSTRUMENTS)}</div>
        <div class="aq-stat-sub">{n_core} core · {n_tactical} tactical</div></div>
    </div>"""

    _tab_style = (
        ".aq-tabs{display:flex;flex-wrap:wrap;background:#fff;border-bottom:2px solid #E8D5B0;"
        "padding:0 16px;gap:0}"
        ".aq-tab{padding:10px 15px;cursor:pointer;border:none;background:none;color:#7A5F45;"
        "font-size:12.5px;border-bottom:3px solid transparent;transition:.15s;white-space:nowrap}"
        ".aq-tab:hover{color:#1B7A6E}"
        ".aq-tab-active{color:#1B7A6E!important;border-bottom-color:#1B7A6E!important;font-weight:600}"
        ".aq-section{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:16px 20px;background:#FFFDF0}"
        ".aq-section-active{position:static;visibility:visible}"
    )

    nav_html = _build_nav_html("RESEARCH", "Hedge")
    updated  = _fmt_stamp()

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Alpha Query — Portfolio Hedge Designer</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),0 0 0 36px rgba(255,255,255,.03)}}
.aq-header::before{{left:-50px}}.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
{_tab_style}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;margin-bottom:16px;box-shadow:0 1px 5px rgba(44,26,10,.07)}}
.research-section{{padding:20px;background:#FFFDF0}}
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
@media(max-width:640px){{
  .aq-logo{{font-size:26px}}.aq-stat-card{{min-width:45%}}
  .aq-tab{{padding:8px 10px;font-size:11.5px}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">Portfolio Hedge Designer &nbsp;&middot;&nbsp; SPY · QQQ · XLK · XLY · SMH · DRAM</div>
      <div class="aq-sub">Research: {md['as_of']} &nbsp;&middot;&nbsp; VIX {md['vix_spot']} &nbsp;&middot;&nbsp; Put skew at {md['put_skew_pct']}th pct LOW &nbsp;&middot;&nbsp; Updated {updated}</div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;&middot;&nbsp; For Professional Distribution &nbsp;&middot;&nbsp; Confidential
  &nbsp;&middot;&nbsp; Data: CBOE, Barchart, ProShares, Direxion, MarketChameleon &nbsp;&middot;&nbsp; Not investment advice
</footer>

{stats_html}

<nav class="aq-tabs">
  <button class="aq-tab aq-tab-active" onclick="show('table',this)">&#128203; Hedge Matrix</button>
  <button class="aq-tab" onclick="show('scenario',this)">&#128200; Scenario Analysis</button>
  <button class="aq-tab" onclick="show('scatter',this)">&#127919; Cost vs Protection</button>
  <button class="aq-tab" onclick="show('research',this)">&#128270; Research Notes</button>
</nav>

<div id="sec-table" class="aq-section aq-section-active">
  <div class="aq-chart-wrap">{div_table}</div>
</div>
<div id="sec-scenario" class="aq-section">
  <div class="aq-chart-wrap">{div_scenario}</div>
</div>
<div id="sec-scatter" class="aq-section">
  <div class="aq-chart-wrap">{div_scatter}</div>
</div>
<div id="sec-research" class="aq-section">
  <div class="research-section">{research_html}</div>
</div>

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}  ({out.stat().st_size:,} bytes)")
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  SpaceX Ecosystem — complexity graph + investment opportunities
# ══════════════════════════════════════════════════════════════════════════════

_SX_COLOR = {
    "center":      "#0052CC",   # deep blue  — SpaceX IPO
    "product":     "#00A3BF",   # cyan       — key products / divisions
    "electronics": "#6554C0",   # violet     — electronics suppliers
    "materials":   "#FF5630",   # red-orange — materials / structures
    "precision":   "#00B8D9",   # sky blue   — additive / precision manufacturing
    "partner":     "#00875A",   # green      — strategic partners
    "ecosystem":   "#FF8B00",   # amber      — pure-play ecosystem / competitors
    "fund":        "#8B5CF6",   # purple     — funds / vehicles
}

_SX_CAT_LABEL = {
    "center":      "SpaceX IPO",
    "product":     "Products / Divisions",
    "electronics": "Electronics Suppliers",
    "materials":   "Materials & Structures",
    "precision":   "Additive / Precision Mfg",
    "partner":     "Strategic Partners",
    "ecosystem":   "Ecosystem / Competitors",
    "fund":        "Funds & Vehicles",
}

# Node: (ticker, display_label, category, angle_deg, radius, hover_detail)
_SX_NODES = [
    # Center
    ("SPCX",  "SpaceX\n(SPCX)", "center",      0,    0.0,
     "IPO: Jun 12 2026 · $135/sh · $1.75T valuation<br>Starlink: $3.26B Q1 rev · 10.3M subs"),

    # Products / divisions (inner ring)
    ("SL",   "Starlink",        "product",     90,   2.0,
     "Starlink: $3.26B Q1 2026 · 69% of SpaceX revenue<br>10.3M subscribers · LEO broadband"),
    ("SS",   "Starship",        "product",    125,   2.0,
     "Fully reusable super-heavy lift vehicle<br>IFT-7 success 2026 · NASA Artemis lander contract"),
    ("XAI",  "xAI / Grok",     "product",     55,   2.0,
     "Merged into SpaceX Feb 2026<br>Grok AI assistant · Colossus supercluster"),

    # Electronics suppliers (middle ring, upper-right to upper-left)
    ("FLTCF","Filtronic",       "electronics",  8,   3.2,
     "5-yr GaN RF amplifier deal · $115M+ confirmed<br>SpaceX = 65-75% of revenue · LON:FTC"),
    ("STM",  "STMicro",         "electronics", -18,  3.1,
     "Billions of chips for Starlink v2/v3<br>SoCs, power mgmt, sensors · EUR listed"),
    ("DXYZ", "Destiny Tech",    "fund",        22,   7.8,
     "Closed-end fund with ~15% SpaceX allocation<br>NASDAQ: DXYZ · trades at premium/discount to NAV"),
    ("APH",  "Amphenol",        "electronics", 52,   3.0,
     "Connectors & cable assemblies for Starlink terminals<br>Reliable large-cap compounder"),
    ("FROG", "Frog Design\n/TE","electronics",-42,  3.3,
     "TE Connectivity (TEL) harness & connector supplier<br>Satellite & launch vehicle sub-assemblies"),
    ("HON",  "Honeywell",       "electronics",-20,  3.1,
     "Avionics, sensors, environmental controls<br>Dragon capsule life support systems"),
    ("CPSH", "CPI Aerostructures","electronics", 72, 3.4,
     "Structural components for launch vehicles<br>Micro-cap · SpaceX revenue unconfirmed"),

    # Additive / Precision Manufacturing (gap between electronics 72° and materials 135°)
    ("VELO", "Velo3D",          "precision",   98,  3.8,
     "Metal AM (Sapphire) for Raptor engine: combustion chambers, fuel manifolds<br>"
     "SpaceX was #1 customer · Ch.11 Feb 2024 → relisted as VELO post-restructure · NASDAQ: VELO"),
    ("DDD",  "3D Systems",      "precision",  108,  3.9,
     "Direct Metal Printing (DMP) for aerospace/defense<br>"
     "DMP Flex 350 used in space hardware · broader AM portfolio · NYSE: DDD"),
    ("SSYS", "Stratasys",       "precision",  118,  3.9,
     "FDM & photopolymer AM for aerospace defense supply chain<br>"
     "F900 platform qualified for space hardware · NASDAQ: SSYS"),
    ("NNDM", "Nano Dimension",  "precision",  128,  3.8,
     "Acquired Desktop Metal 2024 → largest public metal AM company<br>"
     "Industrial metal AM: binder jetting, DLP · NASDAQ: NNDM"),

    # Materials / structures (middle ring, upper-left to lower-left)
    ("HXL",  "Hexcel",          "materials",  135,  3.3,
     "Carbon fibre prepregs for Falcon 9 fairing & Starship<br>Aerospace-grade composites leader"),
    ("CRS",  "Carpenter Tech",  "materials",  155,  3.4,
     "High-performance alloys for engine turbopumps<br>Merlin & Raptor engine supply chain"),
    ("ATI",  "ATI Inc.",        "materials",  170,  3.3,
     "Titanium & nickel alloys · jet engine + space apps<br>Raptor engine bill of materials"),
    ("MTRN", "Materion",        "materials",  188,  3.5,
     "Beryllium & precision alloys for space structures<br>Specialty materials niche"),
    ("DCO",  "Ducommun",        "materials",  208,  3.4,
     "Aerostructure sub-assemblies & composites<br>Defense + commercial launch supplier"),

    # Strategic partners (outer ring, lower)
    ("TMUS", "T-Mobile",        "partner",    245,  5.2,
     "D2D partnership: Starlink cellular direct-to-device<br>Consumer beta launched 2026"),
    ("GOOGL","Alphabet",        "partner",    270,  5.2,
     "~7% SpaceX stake ≈ $122B at IPO valuation<br>Also Google Cloud + GCP Starlink data routes"),
    ("SATS", "EchoStar",        "partner",    295,  5.2,
     "SES/EchoStar ground infrastructure partnerships<br>Starlink backhaul & enterprise reseller"),

    # Ecosystem / competitors (outer ring)
    ("RKLB", "Rocket Lab",      "ecosystem",  152,  6.5,
     "Pure-play launch + spacecraft manufacturer<br>Neutron mid-lift in dev · Electron operational"),
    ("LUNR", "Intuitive Machines","ecosystem",170,  6.3,
     "NASA CLPS moon lander missions<br>Starship lunar lander competitor-partner"),
    ("ASTS", "AST SpaceMobile", "ecosystem",  190,  6.5,
     "D2C satellite broadband — competes with Starlink D2D<br>Blue Walker 3 & Block 1 sats deployed"),
    ("IRDM", "Iridium",         "ecosystem",  210,  6.2,
     "LEO constellation · L-band IoT & safety services<br>Profitable & defensive vs Starlink"),
    ("PL",   "Planet Labs",     "ecosystem",  228,  6.5,
     "Earth observation constellation · analytics SaaS<br>Uses Starship manifests for future launches"),

    # Funds
    ("ARKX", "ARK Space ETF",   "fund",        -4,  8.1,
     "ARK Space Exploration ETF · RKLB, ASTS top holdings<br>Active thematic — SpaceX when public"),
    ("UFO",  "Procure Space",   "fund",        42,  8.0,
     "UFO ETF: pure-play space basket<br>Includes IRDM, MAXR, ASTS, RKLB"),
]

# Positions: angle → (x, y)
def _sx_pos(angle_deg, radius):
    a = math.radians(angle_deg)
    return (radius * math.cos(a), radius * math.sin(a))

_SX_POS = {t: _sx_pos(ang, r) for t, _, _, ang, r, _ in _SX_NODES}

# Edges: (source_ticker, target_ticker, edge_type)
# edge_type: "supply" | "invest" | "partner" | "compete" | "fund"
_SX_EDGES = [
    # Products from center
    ("SPCX", "SL",    "supply"),
    ("SPCX", "SS",    "supply"),
    ("SPCX", "XAI",   "supply"),

    # Electronics → center/products
    ("FLTCF","SL",    "supply"),
    ("STM",  "SL",    "supply"),
    ("APH",  "SL",    "supply"),
    ("FROG", "SS",    "supply"),
    ("HON",  "SS",    "supply"),
    ("CPSH", "SPCX",  "supply"),

    # Additive / Precision Mfg → SpaceX products
    ("VELO", "SPCX",  "supply"),   # Raptor engine components (confirmed)
    ("DDD",  "SPCX",  "supply"),   # aerospace metal AM parts
    ("SSYS", "SS",    "supply"),   # composite/polymer space hardware
    ("NNDM", "SPCX",  "supply"),   # industrial metal AM supply chain

    # Materials → center/products
    ("HXL",  "SS",    "supply"),
    ("CRS",  "SPCX",  "supply"),
    ("ATI",  "SPCX",  "supply"),
    ("MTRN", "SPCX",  "supply"),
    ("DCO",  "SS",    "supply"),

    # Partners
    ("TMUS", "SL",    "partner"),
    ("GOOGL","SPCX",  "invest"),
    ("SATS", "SL",    "partner"),

    # Ecosystem
    ("RKLB", "SPCX",  "compete"),
    ("LUNR", "SS",    "compete"),
    ("ASTS", "SL",    "compete"),
    ("IRDM", "SL",    "compete"),
    ("PL",   "SS",    "partner"),

    # Funds
    ("DXYZ", "SPCX",  "fund"),
    ("ARKX", "SPCX",  "fund"),
    ("UFO",  "SPCX",  "fund"),
    ("ARKX", "RKLB",  "fund"),
    ("ARKX", "ASTS",  "fund"),
    ("UFO",  "IRDM",  "fund"),
    ("UFO",  "RKLB",  "fund"),
]

_SX_EDGE_STYLE = {
    "supply":  dict(color="#6554C0", dash="solid",  width=1.5),
    "invest":  dict(color="#00875A", dash="dash",   width=1.8),
    "partner": dict(color="#00875A", dash="dot",    width=1.5),
    "compete": dict(color="#FF5630", dash="dashdot",width=1.2),
    "fund":    dict(color="#8B5CF6", dash="dot",    width=1.2),
}

# Investment opportunities
_SX_OPPORTUNITIES = [
    dict(
        ticker="FLTCF", company="Filtronic plc", exchange="LON / OTC",
        conviction="HIGH", rationale="SpaceX = 65-75% of revenue. 5-yr GaN RF amplifier supply deal, $115M+ value confirmed. Pure-play SpaceX beneficiary with growth locked in.",
        catalyst="Starlink v3 ramp (2026-27) · SpaceX IPO re-rating · potential secondary listing",
        risk="Concentration risk: one customer dominates. Small-cap liquidity on OTC.",
        market_cap="~$200M", entry="Pullbacks to 50-day MA",
        sources=[("Filtronic FY2025 Annual Report", "https://www.filtronic.com"),
                 ("RNS announcements", "https://www.londonstockexchange.com")],
    ),
    dict(
        ticker="STM", company="STMicroelectronics", exchange="NYSE: STM",
        conviction="HIGH", rationale="Confirmed multi-billion chip supplier for Starlink v2/v3 user terminals. SoCs, power management, MEMS sensors. Benefits from volume ramp regardless of competitive moat.",
        catalyst="Starlink v3 terminal production · SpaceX IPO secondary demand · automotive recovery",
        risk="STM revenue diversified — SpaceX ~5-8% of total. Cyclical semis exposure.",
        market_cap="~$20B", entry="Buy on semis weakness; core position",
        sources=[("STM Investor Relations", "https://investors.st.com"),
                 ("Starlink v3 terminal teardown reports", "")],
    ),
    dict(
        ticker="VELO", company="Velo3D", exchange="NASDAQ: VELO",
        conviction="SPECULATIVE",
        rationale="Confirmed SpaceX Raptor engine supplier — Sapphire metal AM system prints combustion chambers and fuel manifolds with zero support structures. SpaceX was the dominant customer. Filed Ch.11 Feb 2024; relisted post-restructuring as VELO. Represents the highest-conviction SpaceX manufacturing link in public markets, but capital structure and liquidity warrant scrutiny.",
        catalyst="Post-restructuring re-rating · Starship production ramp drives Raptor 3 orders · SpaceX IPO supplier halo effect",
        risk="Ch.11 history; dilution risk from new equity; small float post-restructure; single-customer concentration.",
        market_cap="~$100-200M (post-reorg)", entry="Only on deep research into new capital structure; small position",
        sources=[("Velo3D SEC filings", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=VELO"),
                 ("SpaceX Raptor AM supplier disclosures", "")],
    ),
    dict(
        ticker="DDD", company="3D Systems", exchange="NYSE: DDD",
        conviction="MEDIUM",
        rationale="Direct Metal Printing (DMP) platform qualified for aerospace and space hardware. DMP Flex 350 produces titanium and Inconel parts for propulsion and structural space applications. Broader AM portfolio (plastics, medical) provides revenue diversification while space/defense is a growth vector.",
        catalyst="Space & defense AM adoption ramp · SpaceX IPO draws attention to AM supply chain · DDD restructuring / asset monetization",
        risk="DDD has been a serial under-deliverer on growth. Balance sheet concerns. AM space highly competitive.",
        market_cap="~$400-600M", entry="Buy on weakness with stop below 52-week low",
        sources=[("3D Systems IR", "https://ir.3dsystems.com"),
                 ("DMP aerospace case studies", "https://www.3dsystems.com/solutions/aerospace")],
    ),
    dict(
        ticker="CRS", company="Carpenter Technology", exchange="NYSE: CRS",
        conviction="MEDIUM", rationale="High-performance alloys for Raptor and Merlin engine turbopumps. Raptor 3 production ramp + Starship cadence increase is direct revenue driver.",
        catalyst="Starship IFT cadence increase · Raptor 3 full-rate production · defense orders",
        risk="Alloy market is competitive. SpaceX share of CRS revenue ~10-15%.",
        market_cap="~$5B", entry="Accumulate on dips; pair with ATI",
        sources=[("CRS Earnings Calls", "https://investors.carpentertechnology.com"),
                 ("SpaceX Raptor engine documentation", "")],
    ),
    dict(
        ticker="RKLB", company="Rocket Lab USA", exchange="NASDAQ: RKLB",
        conviction="MEDIUM", rationale="Best pure-play publicly traded launch company. Electron operational, Neutron mid-lift in development. Spacecraft manufacturing adds revenue diversity. SpaceX IPO validates the sector.",
        catalyst="Neutron first launch (2026) · US DoD contracts · SpaceX IPO sector re-rating",
        risk="Neutron delays. SpaceX Falcon competition. Dilution risk.",
        market_cap="~$8B", entry="Core position; size for volatility",
        sources=[("RKLB Q1 2026 Earnings", "https://www.rocketlabusa.com/investors"),
                 ("USAF NSSL contract awards", "")],
    ),
    dict(
        ticker="ASTS", company="AST SpaceMobile", exchange="NASDAQ: ASTS",
        conviction="MEDIUM", rationale="Direct-to-cell broadband from space. Partners with AT&T, Verizon, Vodafone. Block 1 constellation operational. Competes with Starlink D2D but serves carrier ecosystem differently.",
        catalyst="Block 2 constellation · commercial service launch · carrier contract expansion",
        risk="Capital intensive. Execution risk on Block 2. Spectrum disputes.",
        market_cap="~$5B", entry="Speculative allocation; use defined risk (options)",
        sources=[("ASTS Q1 2026 Earnings", "https://ast-science.com/investors"),
                 ("FCC D2D licensing orders", "")],
    ),
    dict(
        ticker="IRDM", company="Iridium Communications", exchange="NASDAQ: IRDM",
        conviction="MEDIUM", rationale="Profitable, cash-generative LEO network. L-band IoT and safety services not replicable by Starlink in short term. Defensive allocation in space portfolio with 3%+ dividend.",
        catalyst="NEXT generation satellite refresh · defense IoT contracts · safety-of-life mandates",
        risk="Long-term Starlink L-band competition. Slow growth.",
        market_cap="~$4B", entry="Core defensive; income + optionality",
        sources=[("IRDM Q1 2026 Results", "https://www.iridium.com/about/investor-relations"),
                 ("ITU L-band spectrum filings", "")],
    ),
    dict(
        ticker="HXL", company="Hexcel Corporation", exchange="NYSE: HXL",
        conviction="MEDIUM", rationale="Carbon fibre prepregs and composites for Falcon 9 fairings and Starship body. Also supplies Boeing & Airbus — dual tailwind from commercial aero recovery and space ramp.",
        catalyst="Starship production ramp · Boeing 737 MAX rate increase · military composites",
        risk="Aero cycle exposure. Raw carbon fibre input costs.",
        market_cap="~$5B", entry="Buy on aero pullbacks",
        sources=[("HXL Q1 2026 Earnings", "https://investors.hexcel.com"),
                 ("Starship fairing composite supplier disclosures", "")],
    ),
    dict(
        ticker="DXYZ", company="Destiny Tech100", exchange="NASDAQ: DXYZ",
        conviction="SPECULATIVE", rationale="Closed-end fund holding ~15% SpaceX (pre-IPO). Traded at extreme premiums historically. Post-IPO, premium should compress but provides retail access to SpaceX and other unicorns.",
        catalyst="SpaceX IPO lock-up expiry · NAV re-rating · new unicorn positions",
        risk="Historically trades at 500-1000%+ premium to NAV. NAV compression risk post-IPO is severe.",
        market_cap="~$500M fund", entry="Only on deep discounts to estimated NAV",
        sources=[("DXYZ SEC filings", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=DXYZ"),
                 ("Destiny Tech100 investor site", "https://www.destinytech.com")],
    ),
    dict(
        ticker="TMUS", company="T-Mobile US", exchange="NASDAQ: TMUS",
        conviction="LOW", rationale="D2D partnership with Starlink adds network differentiation. ~5% upside optionality from Starlink D2D success layered onto strong core business.",
        catalyst="Starlink D2D commercial launch · subscriber adds from rural coverage",
        risk="Telecom is mature. SpaceX is tiny % of TMUS thesis.",
        market_cap="~$230B", entry="Only as core telecom position; SpaceX = bonus",
        sources=[("TMUS Q1 2026 Earnings", "https://investor.t-mobile.com"),
                 ("T-Mobile x Starlink D2D launch announcement", "")],
    ),
    dict(
        ticker="GOOGL", company="Alphabet Inc.", exchange="NASDAQ: GOOGL",
        conviction="LOW", rationale="~7% SpaceX stake ≈ $122B paper gain at IPO. Provides indirect SpaceX exposure within a diversified mega-cap. SpaceX IPO could unlock significant unrealized gain.",
        catalyst="SpaceX IPO lock-up · Waymo monetization · Google Cloud AI growth",
        risk="SpaceX is a rounding error in Alphabet's $2T+ market cap.",
        market_cap="~$2.1T", entry="Core mega-cap position; SpaceX = hidden asset",
        sources=[("GOOGL Q1 2026 10-Q", "https://abc.xyz/investor"),
                 ("SpaceX cap table filings", "")],
    ),
]


def _fig_spacex_network() -> go.Figure:
    """Interactive SpaceX ecosystem complexity graph."""
    fig = go.Figure()

    # ── draw edges by type ──────────────────────────────────────────────────
    for etype, style in _SX_EDGE_STYLE.items():
        xs, ys = [], []
        for src, dst, et in _SX_EDGES:
            if et != etype:
                continue
            x0, y0 = _SX_POS[src]
            x1, y1 = _SX_POS[dst]
            xs += [x0, x1, None]
            ys += [y0, y1, None]
        if xs:
            fig.add_trace(go.Scatter(
                x=xs, y=ys,
                mode="lines",
                line=dict(color=style["color"], dash=style["dash"], width=style["width"]),
                hoverinfo="skip",
                showlegend=True,
                name=etype.title(),
                legendgroup=etype,
            ))

    # ── draw nodes by category ──────────────────────────────────────────────
    for cat in ["center", "product", "electronics", "materials", "precision", "partner", "ecosystem", "fund"]:
        nodes = [(t, lbl, hov) for t, lbl, c, _, _, hov in _SX_NODES if c == cat]
        if not nodes:
            continue
        xs = [_SX_POS[t][0] for t, _, _ in nodes]
        ys = [_SX_POS[t][1] for t, _, _ in nodes]
        lbls = [lbl.replace("\n", "<br>") for _, lbl, _ in nodes]
        hovs = [f"<b>{t}</b><br>{hov}" for t, _, hov in nodes]
        sizes = [28 if cat == "center" else (18 if cat == "product" else 13)]
        sizes = [28 if cat == "center" else (18 if cat in ("product", "partner") else 13)] * len(nodes)
        fig.add_trace(go.Scatter(
            x=xs, y=ys,
            mode="markers+text",
            marker=dict(
                color=_SX_COLOR[cat],
                size=sizes,
                line=dict(color="#FFFFFF", width=1.5),
                opacity=0.92,
            ),
            text=lbls,
            textposition="top center",
            textfont=dict(size=9, color="#2C1A0A"),
            hovertext=hovs,
            hoverinfo="text",
            name=_SX_CAT_LABEL[cat],
            legendgroup=cat,
            showlegend=True,
        ))

    fig.update_layout(
        title=dict(text="SpaceX Ecosystem — Complexity Graph", font=dict(size=16)),
        hovermode="closest",
        xaxis=dict(showgrid=False, zeroline=False, showticklabels=False, range=[-10.5, 10.5]),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False,
                   scaleanchor="x", scaleratio=1, range=[-10.5, 10.5]),
        legend=dict(orientation="v", x=1.01, y=1, bgcolor="rgba(255,255,255,0.8)",
                    bordercolor="#E8D5B0", borderwidth=1, font=dict(size=10)),
        margin=dict(l=10, r=200, t=50, b=10),
        height=700,
    )
    return _to_aq_theme(fig)


def _fig_spacex_opp_table() -> go.Figure:
    """Opportunity screener table — 10 tickers."""
    _CONV_COLOR = {
        "HIGH":        "#00875A",
        "MEDIUM":      "#0052CC",
        "LOW":         "#6B778C",
        "SPECULATIVE": "#FF5630",
    }
    tickers     = [o["ticker"]     for o in _SX_OPPORTUNITIES]
    companies   = [o["company"]    for o in _SX_OPPORTUNITIES]
    convictions = [o["conviction"] for o in _SX_OPPORTUNITIES]
    mcaps       = [o["market_cap"] for o in _SX_OPPORTUNITIES]
    entries     = [o["entry"]      for o in _SX_OPPORTUNITIES]
    rationales  = [o["rationale"][:80] + "…" for o in _SX_OPPORTUNITIES]

    row_colors  = [_CONV_COLOR.get(c, "#6B778C") for c in convictions]
    fill_colors = [
        ["#f0f9f4" if c == "HIGH" else
         "#eff4ff" if c == "MEDIUM" else
         "#fff8f0" if c == "SPECULATIVE" else
         "#f7f8f9"
         for c in convictions]
    ] * 6

    fig = go.Figure(go.Table(
        columnwidth=[70, 180, 110, 90, 160, 280],
        header=dict(
            values=["<b>Ticker</b>","<b>Company</b>","<b>Conviction</b>",
                    "<b>Mkt Cap</b>","<b>Entry</b>","<b>Rationale (summary)</b>"],
            fill_color="#2C1A0A",
            font=dict(color="#FFFFFF", size=11),
            align="left",
            height=32,
        ),
        cells=dict(
            values=[tickers, companies, convictions, mcaps, entries, rationales],
            fill_color=fill_colors,
            font=dict(
                color=[row_colors, ["#2C1A0A"]*len(tickers), row_colors,
                       ["#2C1A0A"]*len(tickers), ["#2C1A0A"]*len(tickers),
                       ["#2C1A0A"]*len(tickers)],
                size=10,
            ),
            align="left",
            height=26,
        ),
    ))
    fig.update_layout(
        title=dict(text="Investment Opportunity Screener", font=dict(size=14)),
        margin=dict(l=0, r=0, t=45, b=10),
        height=330,
    )
    return _to_aq_theme(fig)


def _spacex_research_cards_html() -> str:
    """HTML research card grid for all 10 SpaceX ecosystem opportunities."""
    _CONV_CSS = {
        "HIGH":        ("card-high",        "#00875A"),
        "MEDIUM":      ("card-medium",      "#0052CC"),
        "LOW":         ("card-low",         "#6B778C"),
        "SPECULATIVE": ("card-speculative", "#FF5630"),
    }

    cards_html = ""
    for opp in _SX_OPPORTUNITIES:
        cls, col = _CONV_CSS.get(opp["conviction"], ("card-low", "#6B778C"))
        src_links = " &nbsp;·&nbsp; ".join(
            f'<a href="{url}" target="_blank" style="color:{col}">{name}</a>'
            if url else f'<span style="color:#6B778C">{name}</span>'
            for name, url in opp["sources"]
        )
        cards_html += f"""
<div class="sx-card {cls}">
  <div class="sx-card-header" style="background:{col}">
    <span class="sx-ticker">{opp['ticker']}</span>
    <span class="sx-conv">{opp['conviction']}</span>
    <span class="sx-company">{opp['company']}</span>
    <span class="sx-exch">{opp['exchange']}</span>
  </div>
  <div class="sx-card-body">
    <div class="sx-section-label">RATIONALE</div>
    <p class="sx-text">{opp['rationale']}</p>
    <div class="sx-metrics">
      <span class="sx-metric"><b>Mkt Cap:</b> {opp['market_cap']}</span>
      <span class="sx-metric"><b>Entry:</b> {opp['entry']}</span>
    </div>
    <div class="sx-section-label" style="margin-top:8px">CATALYST</div>
    <p class="sx-text">{opp['catalyst']}</p>
    <div class="sx-section-label" style="margin-top:8px">RISK</div>
    <p class="sx-text sx-risk">{opp['risk']}</p>
    <div class="sx-sources">Sources: {src_links}</div>
  </div>
</div>"""
    return cards_html


def export_html_space_aq(out: "Path | None" = None) -> Path:
    """
    Alpha Query SpaceX Ecosystem page.
    Sections: (1) complexity graph, (2) opportunity screener table, (3) research cards.
    """
    if out is None:
        out = WEB_DIR / "space.html"
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    import plotly.io as pio

    nav_html = _build_nav_html("RESEARCH", "Space")
    updated  = _fmt_stamp()

    fig_net   = _fig_spacex_network()
    fig_table = _fig_spacex_opp_table()

    div_net   = pio.to_html(fig_net,   full_html=False, include_plotlyjs=False,
                             config={"displayModeBar": False})
    div_table = pio.to_html(fig_table, full_html=False, include_plotlyjs=False,
                             config={"displayModeBar": False})

    cards_html = _spacex_research_cards_html()

    # Key facts bar
    facts_html = """
<div class="sx-facts-bar">
  <div class="sx-fact"><span class="sx-fact-val">$135/sh</span><span class="sx-fact-lbl">IPO Price (Jun 12 2026)</span></div>
  <div class="sx-fact"><span class="sx-fact-val">$1.75T</span><span class="sx-fact-lbl">SpaceX Valuation</span></div>
  <div class="sx-fact"><span class="sx-fact-val">$3.26B</span><span class="sx-fact-lbl">Starlink Q1 2026 Revenue</span></div>
  <div class="sx-fact"><span class="sx-fact-val">10.3M</span><span class="sx-fact-lbl">Starlink Subscribers</span></div>
  <div class="sx-fact"><span class="sx-fact-val">69%</span><span class="sx-fact-lbl">Starlink Share of SpaceX Rev</span></div>
  <div class="sx-fact"><span class="sx-fact-val">27</span><span class="sx-fact-lbl">Ecosystem Nodes Mapped</span></div>
  <div class="sx-fact"><span class="sx-fact-val">10</span><span class="sx-fact-lbl">Investment Opportunities</span></div>
</div>"""

    chrome_hdr = _aq_chrome_header(
        "SpaceX Ecosystem — Complexity Graph &amp; Public Opportunities",
        f"IPO: Jun 12 2026 · $1.75T valuation · Updated {updated}")
    chrome_ftr = _aq_chrome_footer(
        "Data: SpaceX IPO prospectus, Filtronic RNS, STM IR, RKLB Q1 2026, "
        "SEC filings · Not investment advice")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — SpaceX Ecosystem</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
/* ── base ── */
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
a:hover{{text-decoration:underline}}

/* ── nav (shared AQ style) ── */
.aq-nav{{display:flex;align-items:center;flex-wrap:wrap;gap:4px 0;padding:6px 16px;
         background:#2C1A0A;border-bottom:2px solid #C8A97A;position:sticky;top:0;z-index:99}}
.aq-nav-etf{{color:#C8A97A;font-weight:700;font-size:11px;padding:3px 6px 3px 10px;letter-spacing:.5px}}
.aq-nav-etf-active{{color:#F5DEB3;font-weight:700;font-size:11px;padding:3px 6px 3px 10px;letter-spacing:.5px}}
.aq-nav-link{{color:#A08060;font-size:11px;padding:3px 8px;border-radius:3px;white-space:nowrap}}
.aq-nav-link:hover{{background:rgba(200,169,122,.15);color:#F5DEB3;text-decoration:none}}
.aq-nav-active{{background:rgba(200,169,122,.25);color:#F5DEB3!important;font-weight:600}}
.aq-nav-live{{color:#56d364!important}}
.aq-nav-sep{{color:#4A3728;padding:0 4px;font-size:10px}}

/* ── page layout ── */
.aq-header{{background:#2C1A0A;color:#F5DEB3;padding:14px 20px 10px;border-bottom:1px solid #C8A97A}}
.aq-header h1{{font-size:20px;font-weight:700;letter-spacing:.3px}}
.aq-header .aq-sub{{font-size:12px;color:#C8A97A;margin-top:3px}}
.aq-main{{max-width:1400px;margin:0 auto;padding:18px 16px 40px}}

/* ── facts bar ── */
.sx-facts-bar{{display:flex;gap:12px;flex-wrap:wrap;background:#2C1A0A;border-radius:6px;
               padding:12px 16px;margin-bottom:20px}}
.sx-fact{{display:flex;flex-direction:column;align-items:center;min-width:90px}}
.sx-fact-val{{font-size:16px;font-weight:700;color:#F5DEB3}}
.sx-fact-lbl{{font-size:9px;color:#C8A97A;text-align:center;margin-top:2px;text-transform:uppercase;letter-spacing:.4px}}

/* ── section blocks ── */
.sx-section{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;
             margin-bottom:20px;overflow:hidden}}
.sx-section-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:10px 16px;
                   font-size:13px;font-weight:700;color:#2C1A0A;letter-spacing:.2px}}
.sx-section-body{{padding:8px}}

/* ── legend note ── */
.sx-legend-note{{font-size:10px;color:#6B778C;padding:6px 16px 10px;
                 border-top:1px solid #F0E6D3;line-height:1.5}}

/* ── tab bar ── */
.aq-tabs{{display:flex;gap:6px;margin-bottom:14px;border-bottom:2px solid #E8D5B0;padding-bottom:6px}}
.aq-tab{{padding:5px 14px;border-radius:4px 4px 0 0;background:#F0E6D3;
          border:1px solid #E8D5B0;border-bottom:none;cursor:pointer;
          font-size:12px;font-weight:600;color:#6B778C}}
.aq-tab:hover{{color:#2C1A0A;background:#E8D5B0}}
.aq-tab-active{{background:#FFFFFF;color:#2C1A0A;border-bottom:2px solid #FFFFFF;margin-bottom:-2px}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0}}
.aq-section-active{{position:static;visibility:visible}}

/* ── research cards ── */
.sx-cards-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:14px}}
.sx-card{{border-radius:6px;overflow:hidden;border:1px solid #E8D5B0;background:#FFFFFF;
           box-shadow:0 1px 4px rgba(0,0,0,.06)}}
.sx-card-header{{display:flex;align-items:baseline;gap:8px;padding:8px 12px;color:#FFFFFF;flex-wrap:wrap}}
.sx-ticker{{font-size:15px;font-weight:800;letter-spacing:.4px}}
.sx-conv{{font-size:9px;font-weight:700;padding:2px 6px;border-radius:10px;
           background:rgba(255,255,255,.25);letter-spacing:.6px}}
.sx-company{{font-size:11px;font-weight:600;flex:1}}
.sx-exch{{font-size:9px;color:rgba(255,255,255,.7)}}
.sx-card-body{{padding:10px 12px}}
.sx-section-label{{font-size:9px;font-weight:700;letter-spacing:.8px;color:#8B6F47;
                    text-transform:uppercase;margin-top:4px}}
.sx-text{{font-size:11px;color:#3C2A1A;line-height:1.5;margin:3px 0 4px}}
.sx-risk{{color:#C0392B}}
.sx-metrics{{display:flex;gap:12px;flex-wrap:wrap;margin:4px 0}}
.sx-metric{{font-size:10px;color:#2C1A0A;background:#F7F3EC;padding:2px 7px;border-radius:3px}}
.sx-sources{{font-size:9px;color:#8B6F47;margin-top:6px;border-top:1px solid #F0E6D3;padding-top:5px}}

/* ── footer ── */
footer{{text-align:center;font-size:10px;color:#8B6F47;padding:16px;
        border-top:1px solid #E8D5B0;margin-top:20px}}
</style>
</head>
<body>

{chrome_hdr}
{nav_html}

<div class="aq-main">

  {facts_html}

  <div class="aq-tabs">
    <button class="aq-tab aq-tab-active" onclick="show('graph',this)">Ecosystem Graph</button>
    <button class="aq-tab" onclick="show('table',this)">Opportunity Screener</button>
    <button class="aq-tab" onclick="show('cards',this)">Research Cards</button>
  </div>

  <div id="sec-graph" class="aq-section aq-section-active">
    <div class="sx-section">
      <div class="sx-section-title">SpaceX Ecosystem — Complexity Graph (27 nodes, {len(_SX_EDGES)} edges)</div>
      <div class="sx-section-body">{div_net}</div>
      <div class="sx-legend-note">
        <b>Edge types:</b>
        <span style="color:#6554C0">■ Supply chain</span> &nbsp;
        <span style="color:#00875A">■ Investment / Partnership</span> &nbsp;
        <span style="color:#FF5630">■ Compete / Ecosystem</span> &nbsp;
        <span style="color:#8B5CF6">■ Fund / Vehicle</span>
        &nbsp;·&nbsp; Hover nodes for detail &nbsp;·&nbsp;
        <b>Node size</b> reflects tier importance
      </div>
    </div>
  </div>

  <div id="sec-table" class="aq-section">
    <div class="sx-section">
      <div class="sx-section-title">Investment Opportunity Screener — 10 Publicly Traded Stocks</div>
      <div class="sx-section-body">{div_table}</div>
    </div>
  </div>

  <div id="sec-cards" class="aq-section">
    <div class="sx-section">
      <div class="sx-section-title">Research Cards — Deep Dives</div>
      <div class="sx-section-body" style="padding:14px">
        <div class="sx-cards-grid">
          {cards_html}
        </div>
      </div>
    </div>
  </div>

</div>

{chrome_ftr}

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}  ({out.stat().st_size:,} bytes)")
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  News — curated X / social feed directory
# ══════════════════════════════════════════════════════════════════════════════

_NEWS_FEEDS = {
    "pinned": dict(
        label="⭐ Your Picks",
        color="#C8A97A",
        bg="#2C1A0A",
        feeds=[
            dict(handle="darioperkins", name="Dario Perkins", affil="TS Lombard",
                 desc="Global macro economist at TS Lombard. Sharp, contrarian takes on inflation, central bank policy, and economic cycles. Consistently ahead of consensus on regime shifts.",
                 tags=["Macro", "Central Banks", "Inflation", "Rates"]),
            dict(handle="neilksethi", name="Neil Sethi", affil="Independent",
                 desc="Deep-dive market microstructure — options positioning, institutional flows, and breadth signals. High signal-to-noise for understanding what's actually driving price action.",
                 tags=["Options", "Flows", "Breadth", "Micro-structure"]),
            dict(handle="WarrenPies", name="Warren Pies", affil="3Fourteen Research",
                 desc="Macro + energy + technical analysis via 3Fourteen Research. Known for a regime-based framework that blends fundamentals with market signals. Consistent and actionable.",
                 tags=["Macro", "Energy", "Technical", "Regimes"]),
        ],
    ),
    "macro": dict(
        label="🌐 Macro & Global",
        color="#0052CC",
        bg="#EFF4FF",
        feeds=[
            dict(handle="RaoulGMI", name="Raoul Pal", affil="Real Vision / Global Macro Investor",
                 desc="Macro cycles, global liquidity, DXY, and risk assets. Long-form thesis-driven content on where capital flows next. High conviction, long-duration calls.",
                 tags=["Macro", "Liquidity", "DXY", "Cycles"]),
            dict(handle="LynAldenContact", name="Lyn Alden", affil="Lyn Alden Investment Strategy",
                 desc="Monetary policy, fiscal deficits, and long-cycle macro. Rigorous data-driven research. Essential for rates, dollar strength, and deficit-cycle thesis.",
                 tags=["Fiscal", "USD", "Rates", "Monetary Policy"]),
            dict(handle="elerianm", name="Mohamed El-Erian", affil="Allianz / Queens' College",
                 desc="Former PIMCO CEO, now chief economic adviser at Allianz. Daily takes on Fed policy, credit market divergence, and global macro. High credibility institutional voice.",
                 tags=["Fed", "Credit", "Global", "Rates"]),
            dict(handle="TaviCosta", name="Tavi Costa", affil="Crescat Capital",
                 desc="Commodity supercycle and inflation thesis. Overlays macro imbalances with long-term valuation signals. Strong contrarian track record on precious metals and hard assets.",
                 tags=["Commodities", "Inflation", "Gold", "Valuation"]),
            dict(handle="dlacalle_IA", name="Daniel Lacalle", affil="Tressis Gestión",
                 desc="Chief economist at Tressis. Monetary policy, ECB, and the cost of central bank excess. Sharp critique of fiscal stimulus and its market consequences.",
                 tags=["ECB", "Monetary Policy", "Europe", "Fiscal"]),
            dict(handle="biancoresearch", name="Jim Bianco", affil="Bianco Research",
                 desc="Independent macro and rates research. Excellent on Fed mechanics, bond market structure, and where consensus is wrong. Long-tenured institutional credibility.",
                 tags=["Rates", "Fed", "Bonds", "Macro"]),
        ],
    ),
    "tech": dict(
        label="💻 Tech & Semiconductors",
        color="#6554C0",
        bg="#F3F0FF",
        feeds=[
            dict(handle="SemiAnalysis", name="SemiAnalysis", affil="SemiAnalysis Research",
                 desc="The most detailed public semiconductor analysis available. TSMC, NVIDIA, HBM memory, AI infrastructure supply chains. Essential reading for SMH and DRAM investors — no substitute.",
                 tags=["Semis", "AI Infra", "TSMC", "HBM", "NVIDIA"]),
            dict(handle="BenedictEvans", name="Benedict Evans", affil="Independent",
                 desc="Big-picture technology strategy. How AI, mobile, and platforms reshape markets over 5–10 year horizons. Best long-form thinking on tech disruption and competitive dynamics.",
                 tags=["Tech Strategy", "AI", "Platforms", "Disruption"]),
            dict(handle="EricNewcomer", name="Eric Newcomer", affil="Newcomer Newsletter",
                 desc="Breaking Silicon Valley news — funding rounds, AI lab developments, startup drama, and Big Tech moves. Fast, accurate, and well-sourced on private tech.",
                 tags=["VC", "AI Labs", "Startups", "Silicon Valley"]),
            dict(handle="PatrickMoorhead", name="Patrick Moorhead", affil="Moor Insights & Strategy",
                 desc="Semiconductor and enterprise tech analyst covering Intel, AMD, NVIDIA, Qualcomm. Detailed earnings and product cycle analysis with a practitioner's edge.",
                 tags=["Semis", "AMD", "NVIDIA", "Intel", "Earnings"]),
            dict(handle="chinahandprimer", name="Jordan Schneider", affil="ChinaTalk",
                 desc="China tech, AI policy, and US-China chip war. Essential context for understanding export controls, SMIC, and how geopolitics shapes semiconductor supply chains.",
                 tags=["China", "Chip War", "Export Controls", "Geopolitics"]),
            dict(handle="_clarktang", name="Clark Tang", affil="Altimeter Capital",
                 desc="Tech analyst at Altimeter Capital (Brad Gerstner's firm). On-the-ground perspective on high-growth software, AI, and cloud investments from one of the most influential tech-focused funds.",
                 tags=["Tech", "AI", "Cloud", "Growth Investing", "Altimeter"]),
            dict(handle="michael_truell", name="Michael Truell", affil="Cursor (Anysphere)",
                 desc="Co-founder and CEO of Cursor, the leading AI-native code editor. First-hand perspective on AI coding tools, developer productivity, and how foundation models are reshaping software engineering workflows.",
                 tags=["AI Coding", "Developer Tools", "LLMs", "Startups"]),
        ],
    ),
    "vol": dict(
        label="📈 Options & Volatility",
        color="#00875A",
        bg="#E3FCEF",
        feeds=[
            dict(handle="spotgamma", name="SpotGamma", affil="SpotGamma Research",
                 desc="GEX (Gamma Exposure) and options market structure. Understand dealer hedging flows, vol pin levels, and why markets move the way they do around expiry. The best free gamma source.",
                 tags=["GEX", "Gamma", "Market Structure", "Options"]),
            dict(handle="unusual_whales", name="Unusual Whales", affil="Unusual Whales",
                 desc="Real-time unusual options flow, dark pool prints, and Congressional trading disclosures. Best free options flow monitor on X. Cross-reference with Squeeze page for borrow/flow alignment.",
                 tags=["Options Flow", "Dark Pool", "Congress Trades", "Squeeze"]),
            dict(handle="ihor_dusaniwsky", name="Ihor Dusaniwsky", affil="S3 Partners",
                 desc="Leading short-selling data on X. Daily short interest updates, borrow cost changes, and squeeze risk scores. Directly feeds the thesis behind the Squeeze research page.",
                 tags=["Short Interest", "Borrow Rate", "Squeeze Risk", "S3 Partners"]),
            dict(handle="TastyLiveShow", name="tastylive", affil="tastylive / tastyworks",
                 desc="Live options trading education. Volatility selling, defined-risk structures, and IV rank signals. Good for options mechanics, position sizing, and understanding vol premium.",
                 tags=["Options", "IV Rank", "Vol Selling", "Education"]),
            dict(handle="OptionsAction", name="Options Action", affil="CNBC",
                 desc="CNBC's weekly structured-trade show. Risk/reward setups across sectors, hedge designs, and earnings-play construction. Useful for actionable trade ideas to overlay on research.",
                 tags=["Options Trades", "Earnings", "Sectors", "Hedges"]),
            dict(handle="VolatilityViews", name="Volatility Views", affil="Options Insider Radio",
                 desc="Weekly deep-dive on vol markets, VIX structure, and term-structure signals. Connects implied vol dynamics to the macro backdrop — complements the Hedge page analysis.",
                 tags=["VIX", "Vol Structure", "Term Structure", "Macro Vol"]),
        ],
    ),
}


def export_html_news_aq(out: "Path | None" = None) -> Path:
    """
    Alpha Query curated X / social feeds directory page.
    Fully static — no market data required.
    """
    if out is None:
        out = WEB_DIR / "news.html"
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    nav_html = _build_nav_html("RESEARCH", "News")
    updated  = _fmt_stamp()
    chrome_hdr = _aq_chrome_header(
        "News &amp; Feed Directory",
        f"Curated public X feeds for macro, technology, and options research "
        f"· Updated {updated}")
    chrome_ftr = _aq_chrome_footer(
        "Links open x.com in a new tab · Not investment advice")

    total_feeds = sum(len(v["feeds"]) for v in _NEWS_FEEDS.values())

    # ── build tab buttons ──────────────────────────────────────────────────
    tab_buttons = ""
    sections_html = ""
    first = True
    for key, cat in _NEWS_FEEDS.items():
        active_tab = " aq-tab-active" if first else ""
        active_sec = " aq-section-active" if first else ""
        tab_buttons += (
            f'<button class="aq-tab{active_tab}" onclick="show(\'{key}\',this)" '
            f'style="{"border-bottom-color:"+cat["color"]+"!important;color:"+cat["color"]+"!important;" if first else ""}">'
            f'{cat["label"]} <span class="tab-count">{len(cat["feeds"])}</span></button>\n  '
        )

        # ── build cards for this category ──────────────────────────────────
        cards = ""
        for f in cat["feeds"]:
            tags_html = "".join(
                f'<span class="news-tag" style="background:{cat["color"]}22;color:{cat["color"]}">{t}</span>'
                for t in f["tags"]
            )
            cards += f"""
<div class="news-card">
  <div class="news-card-top" style="border-left:3px solid {cat['color']}">
    <div class="news-card-meta">
      <span class="news-x">𝕏</span>
      <div>
        <div class="news-handle">@{f['handle']}</div>
        <div class="news-name">{f['name']} &nbsp;<span class="news-affil">{f['affil']}</span></div>
      </div>
    </div>
    <a href="https://x.com/{f['handle']}" target="_blank" rel="noopener"
       class="news-btn" style="background:{cat['color']}">View on 𝕏</a>
  </div>
  <p class="news-desc">{f['desc']}</p>
  <div class="news-tags">{tags_html}</div>
</div>"""

        sections_html += f"""
<div id="sec-{key}" class="aq-section{active_sec}">
  <div class="news-grid">{cards}
  </div>
</div>"""
        first = False

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — News &amp; Feed Directory</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
a:hover{{text-decoration:underline}}

/* ── nav (shared AQ style) ── */
.aq-nav{{display:flex;align-items:center;flex-wrap:wrap;gap:4px 0;padding:6px 16px;
         background:#2C1A0A;border-bottom:2px solid #C8A97A;position:sticky;top:0;z-index:99}}
.aq-nav-etf{{color:#C8A97A;font-weight:700;font-size:11px;padding:3px 6px 3px 10px;letter-spacing:.5px}}
.aq-nav-etf-active{{color:#F5DEB3;font-weight:700;font-size:11px;padding:3px 6px 3px 10px;letter-spacing:.5px}}
.aq-nav-link{{color:#A08060;font-size:11px;padding:3px 8px;border-radius:3px;white-space:nowrap}}
.aq-nav-link:hover{{background:rgba(200,169,122,.15);color:#F5DEB3;text-decoration:none}}
.aq-nav-active{{background:rgba(200,169,122,.25);color:#F5DEB3!important;font-weight:600}}
.aq-nav-live{{color:#56d364!important}}
.aq-nav-sep{{color:#4A3728;padding:0 4px;font-size:10px}}

/* ── header ── */
.aq-header{{background:#2C1A0A;color:#F5DEB3;padding:14px 20px 10px;border-bottom:1px solid #C8A97A}}
.aq-header h1{{font-size:20px;font-weight:700}}
.aq-header .aq-sub{{font-size:12px;color:#C8A97A;margin-top:3px}}

/* ── stats bar ── */
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A}}
.aq-stat{{flex:1;background:#FFFFFF;padding:10px 16px;text-align:center}}
.aq-stat-val{{font-size:20px;font-weight:700;color:#2C1A0A}}
.aq-stat-lbl{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.5px;margin-top:2px}}

/* ── tabs ── */
.aq-tabs{{display:flex;gap:0;background:#FFFFFF;border-bottom:2px solid #E8D5B0;
          padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;
          font-size:12px;font-weight:600;color:#8B6F47;
          border-bottom:3px solid transparent;margin-bottom:-2px;transition:.15s;white-space:nowrap}}
.aq-tab:hover{{color:#2C1A0A}}
.aq-tab-active{{color:#2C1A0A;border-bottom-color:#C8A97A}}
.tab-count{{display:inline-block;background:#F0E6D3;color:#8B6F47;border-radius:10px;
             font-size:9px;padding:1px 5px;margin-left:4px;font-weight:700}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:20px 16px 40px}}
.aq-section-active{{position:static;visibility:visible}}

/* ── card grid ── */
.news-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:14px}}
.news-card{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:8px;
             overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05);
             display:flex;flex-direction:column;gap:0}}
.news-card-top{{padding:12px 14px 10px;display:flex;align-items:flex-start;
                justify-content:space-between;gap:10px;background:#FDFAF5}}
.news-card-meta{{display:flex;align-items:center;gap:10px;flex:1;min-width:0}}
.news-x{{font-size:20px;font-weight:900;color:#2C1A0A;flex-shrink:0;line-height:1}}
.news-handle{{font-size:13px;font-weight:800;color:#2C1A0A;letter-spacing:-.2px}}
.news-name{{font-size:11px;font-weight:600;color:#3C2A1A;margin-top:1px}}
.news-affil{{font-size:10px;color:#8B6F47;font-weight:400}}
.news-btn{{display:inline-block;padding:5px 12px;border-radius:20px;color:#FFFFFF;
            font-size:10px;font-weight:700;white-space:nowrap;flex-shrink:0;
            transition:opacity .15s;letter-spacing:.3px}}
.news-btn:hover{{opacity:.85;text-decoration:none;color:#FFFFFF}}
.news-desc{{padding:10px 14px 8px;font-size:11.5px;color:#3C2A1A;line-height:1.55;flex:1}}
.news-tags{{padding:0 14px 12px;display:flex;flex-wrap:wrap;gap:4px}}
.news-tag{{font-size:9px;padding:2px 7px;border-radius:10px;font-weight:600;letter-spacing:.3px}}

/* ── disclaimer ── */
.news-disclaimer{{background:#FFF8F0;border:1px solid #E8D5B0;border-radius:6px;
                   padding:10px 14px;margin-bottom:16px;font-size:10.5px;color:#8B6F47;
                   display:flex;align-items:center;gap:8px}}
.news-disclaimer b{{color:#2C1A0A}}

/* ── footer ── */
footer{{text-align:center;font-size:10px;color:#8B6F47;padding:16px;
        border-top:1px solid #E8D5B0;margin-top:10px}}

@media(max-width:600px){{
  .news-grid{{grid-template-columns:1fr}}
  .aq-tab{{padding:8px 10px;font-size:11px}}
}}
</style>
</head>
<body>

{chrome_hdr}
{nav_html}

<div class="aq-stats">
  <div class="aq-stat"><div class="aq-stat-val">{total_feeds}</div><div class="aq-stat-lbl">Curated Feeds</div></div>
  <div class="aq-stat"><div class="aq-stat-val">4</div><div class="aq-stat-lbl">Categories</div></div>
  <div class="aq-stat"><div class="aq-stat-val">3</div><div class="aq-stat-lbl">Pinned Picks</div></div>
  <div class="aq-stat"><div class="aq-stat-val">𝕏</div><div class="aq-stat-lbl">Platform</div></div>
</div>

<div class="aq-tabs">
  {tab_buttons}
</div>

<div style="max-width:1400px;margin:0 auto">
  <div class="news-disclaimer">
    ⚠️ &nbsp;<span><b>Handle Verification:</b> X handles are correct as of the last update but may change.
    Always verify before following. These are public accounts — no affiliation with Alpha Query.
    Not investment advice.</span>
  </div>
  {sections_html}
</div>

{chrome_ftr}

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => {{
    b.classList.remove('aq-tab-active');
    b.style.borderBottomColor = '';
    b.style.color = '';
  }});
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}  ({out.stat().st_size:,} bytes)")
    return out


def _to_aq_theme(fig: go.Figure) -> go.Figure:
    """Convert any dark-themed Plotly figure to the Alpha Query light palette."""
    fig.update_layout(
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FAFAF5",
        font=dict(color="#2C1A0A"),
        legend=dict(bgcolor="rgba(255,255,255,0.95)", bordercolor="#E8D5B0",
                    font=dict(color="#2C1A0A")),
    )
    fig.update_xaxes(gridcolor="#E8D5B0", zerolinecolor="#D4B896",
                     tickfont=dict(color="#2C1A0A"),
                     title=dict(font=dict(color="#2C1A0A")))
    fig.update_yaxes(gridcolor="#E8D5B0", zerolinecolor="#D4B896",
                     tickfont=dict(color="#2C1A0A"),
                     title=dict(font=dict(color="#2C1A0A")))
    # Subplot titles (annotations)
    for ann in fig.layout.annotations:
        ann.font.color = "#2C1A0A"
    return fig


def _robust_close(symbols, start, recent="3mo"):
    """Fetch deep history AND a recent window, merging so the latest bar is never
    dropped (yfinance intermittently omits the most-recent bar on long pulls).
    Returns the Close DataFrame (multi-ticker) or Series (single)."""
    import yfinance as yf
    def _c(df):
        c = df["Close"]
        return c
    long = _c(yf.download(symbols, start=start, progress=False, auto_adjust=True))
    rec  = _c(yf.download(symbols, period=recent, progress=False, auto_adjust=True))
    return long.combine_first(rec).sort_index()


def _live_spaghetti(vals, n, entries, live_i, window, bullish=True):
    """Compute analog-overlay paths for a tracked series (e.g. a ratio).
    vals: np array; entries: historical signal indices; live_i: live entry index.
    bullish: True if the trade profits when the series rises (long the ratio);
    False if it profits when the series falls (short the ratio) — flips the verdict."""
    import numpy as np
    day_vals = [[] for _ in range(window + 1)]
    paths, up, dn = [], 0, 0
    for i in entries:
        end = min(i + window, n - 1)
        if end <= i:
            continue
        xs = list(range(0, end - i + 1))
        ys = [(vals[i+k]/vals[i]-1)*100 for k in xs]
        for x, y in zip(xs, ys):
            day_vals[x].append(y)
        paths.append((xs, ys, ys[-1] >= 0))
        up += ys[-1] >= 0; dn += ys[-1] < 0
    xa = list(range(window + 1))
    med = [float(np.median(day_vals[d])) if day_vals[d] else None for d in xa]
    p25 = [float(np.percentile(day_vals[d], 25)) if day_vals[d] else None for d in xa]
    p75 = [float(np.percentile(day_vals[d], 75)) if day_vals[d] else None for d in xa]
    le = min(live_i + window, n - 1)
    lx = list(range(0, le - live_i + 1))
    ly = [(vals[live_i+k]/vals[live_i]-1)*100 for k in lx]
    lday, lret = lx[-1], ly[-1]
    med_at = med[lday] if lday < len(med) else None
    med_final = next((med[d] for d in range(len(med)-1, -1, -1) if med[d] is not None), None)
    if med_at is None:
        verdict = "tracking"
    else:
        better = (lret - med_at) if bullish else (med_at - lret)
        if better > 0.4:
            verdict = "running AHEAD of"
        elif better < -0.4:
            verdict = "running BEHIND"
        else:
            verdict = "tracking right in line with"
    return dict(paths=paths, xa=xa, med=med, p25=p25, p75=p75, live_xs=lx, live_ys=ly,
                live_day=lday, live_ret=lret, med_at=med_at, med_final=med_final,
                verdict=verdict, up=int(up), dn=int(dn), n=len(paths), window=window)


def _live_spaghetti_fig(d, title, ylabel, live_label, live_color="#0052CC",
                        xlabel="Trading sessions since entry", unit="Day"):
    """Build the themed spaghetti/analog-overlay figure from _live_spaghetti() output."""
    fig = go.Figure()
    for xs, ys, isup in d["paths"]:
        col = "rgba(0,135,90,0.17)" if isup else "rgba(192,57,43,0.17)"
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=col, width=0.8),
            hoverinfo="skip", showlegend=False))
    xa = d["xa"]
    fig.add_trace(go.Scatter(x=xa+xa[::-1], y=d["p75"]+d["p25"][::-1], fill="toself",
        fillcolor="rgba(44,26,10,0.06)", line=dict(width=0), name="Analog 25th–75th pct",
        hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=xa, y=d["med"], line=dict(color="#2C1A0A", width=2.4, dash="dash"),
        name=f"Analog median (n={d['n']})"))
    fig.add_trace(go.Scatter(x=d["live_xs"], y=d["live_ys"], mode="lines",
        line=dict(color=live_color, width=3.6), name=live_label))
    fig.add_trace(go.Scatter(x=[d["live_day"]], y=[d["live_ret"]], mode="markers+text",
        marker=dict(color=live_color, size=13, symbol="star", line=dict(color="#fff", width=1)),
        text=[f"{unit} {d['live_day']}: {d['live_ret']:+.1f}%"], textposition="top center",
        textfont=dict(size=11, color=live_color), showlegend=False))
    fig.add_hline(y=0, line_color="#CCBBAA", line_width=0.8)
    fig.update_layout(title=title, height=500,
        xaxis=dict(title=xlabel, range=[0, d["window"]]),
        yaxis=dict(title=ylabel, ticksuffix="%"),
        legend=dict(orientation="h", y=1.06, x=0), hovermode="x unified",
        margin=dict(l=60, r=20, t=62, b=44))
    return _to_aq_theme(fig)


def _scaled_exit_backtest(vals, n, entries, live_i, window,
                          weights=(0.20, 0.30, 0.30, 0.20),
                          bullish=True, entry_lag=1, pctiles=None):
    """Scaled-exit ('take-it') backtest — both a PROFIT-taker and a LOSS-taker
    ladder, each sized off the historical outcomes of the same trigger.

    PROFIT ladder — the three 'profit deviations' are the min / median / max of the
    Maximum Favorable Excursion (MFE — peak gain for longs, trough/cover for shorts)
    of the completed precedents. So the 1st deviation is a level EVERY precedent
    reached, the 2nd the typical outcome, the 3rd the historical best. Scale OUT
    into strength: sell weights[0..2] the first time price TOUCHES each deviation,
    exit the rest (weights[3] + any unreached tranche) at the window close.

    LOSS ladder — the three 'loss deviations' MIRROR the profit deviations: the same
    magnitudes flipped below the entry (a symmetric bracket, so a +4% first target
    pairs with a -4% first stop). Scale OUT of weakness: cut weights[0..2] the first
    time price hits each level (a stop fill locking that loss), exit the rest at the
    window close. Each precedent's actual trough (MAE) is still reported for context.

    Trade rules for both: enter 100% `entry_lag` bars after the trigger ('within
    2 days'). Mirrored for shorts (bullish=False) — for a short, the profit-taker
    is BUYING the name back lower and the loss-taker is covering higher.

    All P&L is in 'favorable' terms: positive = profit for the trade, long or short.
    Returns per-precedent results, aggregates and a live-trade status block for each
    ladder (which deviations have filled, the next level, % already scaled out)."""
    import numpy as np

    def fav_path(i):
        e = i + entry_lag
        if e >= n:
            return e, None
        end = min(e + window, n - 1)
        if end <= e:
            return e, None
        sgn = 1.0 if bullish else -1.0
        return e, [sgn * (vals[e + k] / vals[e] - 1) for k in range(0, end - e + 1)]

    # completed precedents = a full forward window is available, live excluded
    comp = []
    for i in entries:
        if i == live_i:
            continue
        if i + entry_lag + window >= n:
            continue
        e, fp = fav_path(i)
        if fp:
            comp.append((i, e, fp))

    mfes = [max(fp) for _, _, fp in comp]
    # Deviation percentiles: tiny samples use the literal outcomes (min/median/max
    # so the 1st rung is a level EVERY precedent reached); larger samples use robust
    # quartiles (25/50/75) so single outliers don't define the rungs.
    pc = pctiles if pctiles is not None else ((0, 50, 100) if len(comp) <= 6 else (25, 50, 75))
    if comp:
        t = [float(np.percentile(mfes, p)) for p in pc]   # profit devs (favorable)
        L = list(t)                                        # loss devs MIRROR the profit devs
    else:
        t = [None, None, None]; L = [None, None, None]

    def sim_profit(fp):
        runmax, hit = -1e9, [False, False, False]
        for v in fp:
            runmax = max(runmax, v)
            for j in range(3):
                if t[j] is not None and runmax >= t[j]:
                    hit[j] = True
        end = fp[-1]
        legs = [t[j] if (t[j] is not None and hit[j]) else end for j in range(3)]
        blended = sum(weights[j]*legs[j] for j in range(3)) + weights[3]*end
        return blended, hit

    def sim_loss(fp):
        runmin, hit = 1e9, [False, False, False]
        for v in fp:
            runmin = min(runmin, v)
            for j in range(3):
                if L[j] is not None and runmin <= -L[j]:
                    hit[j] = True
        end = fp[-1]
        legs = [(-L[j]) if (L[j] is not None and hit[j]) else end for j in range(3)]
        blended = sum(weights[j]*legs[j] for j in range(3)) + weights[3]*end
        return blended, hit

    rows = []
    for i, e, fp in comp:
        pl, phit = sim_profit(fp)
        ll, lhit = sim_loss(fp)
        rows.append(dict(entry_i=e, mfe=float(max(fp)), mae=float(min(fp)),
                         end=float(fp[-1]), ladder=float(pl), lcut=float(ll),
                         hold=float(fp[-1]), hit=phit, lhit=lhit))

    def _avg(k): return float(np.mean([r[k] for r in rows])) if rows else None
    avg_ladder = _avg("ladder"); avg_lcut = _avg("lcut"); avg_hold = _avg("hold")
    win_ladder = (sum(r["ladder"] > 0 for r in rows) / len(rows)) if rows else None
    beat_hold  = (sum(r["ladder"] >= r["hold"] for r in rows) / len(rows)) if rows else None

    live = None
    le = live_i + entry_lag
    if le < n:
        _, lfp = fav_path(live_i)
        if lfp:
            runmax, runmin = float(max(lfp)), float(min(lfp))
            cur, bars = float(lfp[-1]), len(lfp) - 1
            phit = [t[j] is not None and runmax >= t[j] for j in range(3)]
            lhit = [L[j] is not None and runmin <= -L[j] for j in range(3)]
            pfilled = sum(weights[j] for j in range(3) if phit[j])
            lfilled = sum(weights[j] for j in range(3) if lhit[j])
            pnext = next((j for j in range(3) if not phit[j] and t[j] is not None), None)
            lnext = next((j for j in range(3) if not lhit[j] and L[j] is not None), None)
            live = dict(entry=float(vals[le]), cur_fav=cur, runmax=runmax, runmin=runmin,
                        bars=bars, hit=phit, filled=float(pfilled), next_j=pnext,
                        lhit=lhit, lfilled=float(lfilled), lnext_j=lnext)

    return dict(targets=t, loss_targets=L, weights=weights, bullish=bullish,
                entry_lag=entry_lag, rows=rows, n=len(rows),
                avg_ladder=avg_ladder, avg_lcut=avg_lcut, avg_hold=avg_hold,
                win_ladder=win_ladder, beat_hold=beat_hold, live=live)


def _ladder_tab_html(setups, accent="#1A3A5C", weights=(0.20, 0.30, 0.30, 0.20)):
    """Build the inner HTML for a 'Take-It / Loss-Taker' ladder tab (one or more
    setups). Each setup dict: name, vals, n, entries, live_i, window, idx_dates,
    bullish, entry_lag, unit, color, asset. Returns an HTML string and embeds its
    own Plotly chart divs. See _scaled_exit_backtest for the methodology."""
    import plotly.io as pio
    cfg = dict(displayModeBar=False, responsive=True)

    def pct(v, dec=1):
        return f"{v*100:+.{dec}f}%" if v is not None else "—"

    PD = ["1st", "2nd", "3rd"]
    blocks = ""
    for s in setups:
        bull = s.get("bullish", True); el = s.get("entry_lag", 1); w = s["window"]
        unit = s.get("unit", "Day"); color = s.get("color", accent)
        asset = s.get("asset", "the position"); name = s["name"]
        pf = s.get("pricefmt") or (lambda v: f"${v:,.0f}")   # ratios pass e.g. lambda v:f"{v:.3g}"
        bt = _scaled_exit_backtest(s["vals"], s["n"], s["entries"], s["live_i"], w,
                                   weights=weights, bullish=bull, entry_lag=el)
        t, L, live = bt["targets"], bt["loss_targets"], bt["live"]
        ep = live["entry"] if live else None
        done = [i for i in s["entries"] if i != s["live_i"] and i + el + w < s["n"]]
        done_dates = [s["idx_dates"][i].date() for i in done]

        def p_price(j):
            if t[j] is None or ep is None: return "—"
            return pf(ep*(1+t[j])) if bull else pf(ep*(1-t[j]))
        def l_price(j):
            if L[j] is None or ep is None: return "—"
            return pf(ep*(1-L[j])) if bull else pf(ep*(1+L[j]))

        # ── bracket ladder table: profit rungs (top) → entry → loss rungs ──
        rung = ""
        for j in (2, 1, 0):   # show highest profit target first
            f = bool(live and live["hit"][j])
            st = "<b style='color:#00875A'>● filled</b>" if f else "<span style='color:#8B6F47'>pending</span>"
            rung += (f"<tr><td><b>Profit · {PD[j]} dev</b></td>"
                f"<td style='text-align:right;color:#00875A;font-weight:700'>{pct(t[j])}</td>"
                f"<td style='text-align:right;font-weight:600'>{p_price(j)}</td>"
                f"<td style='text-align:right'>{'sell' if bull else 'cover'} <b>{weights[j]*100:.0f}%</b></td>"
                f"<td style='text-align:center'>{st}</td></tr>")
        rung += (f"<tr style='background:#FBF6EC'><td><b>● Entry</b></td>"
            f"<td style='text-align:right;color:#8B6F47'>0.0%</td>"
            f"<td style='text-align:right;font-weight:700'>{pf(ep) if ep is not None else '—'}</td>"
            f"<td style='text-align:right'>{'buy' if bull else 'short'} 100%</td>"
            f"<td style='text-align:center;color:#8B6F47'>{unit} {live['bars'] if live else 0}</td></tr>")
        for j in (0, 1, 2):   # loss rungs, shallow → deep
            f = bool(live and live["lhit"][j])
            st = "<b style='color:#C0392B'>● cut</b>" if f else "<span style='color:#8B6F47'>pending</span>"
            rung += (f"<tr><td><b>Loss · {PD[j]} dev</b></td>"
                f"<td style='text-align:right;color:#C0392B;font-weight:700'>{pct(-L[j] if L[j] is not None else None)}</td>"
                f"<td style='text-align:right;font-weight:600'>{l_price(j)}</td>"
                f"<td style='text-align:right'>cut <b>{weights[j]*100:.0f}%</b></td>"
                f"<td style='text-align:center'>{st}</td></tr>")

        live_html = ""
        if live:
            pn, ln = live["next_j"], live["lnext_j"]
            pnt = (f"next take-profit → <b>{PD[pn]} dev {p_price(pn)}</b> ({pct(t[pn])})"
                   if pn is not None else "<b>all profit targets filled</b>")
            lnt = (f"next stop → <b>{PD[ln]} dev {l_price(ln)}</b> ({pct(-L[ln])})"
                   if ln is not None else "<b>all stops triggered</b>")
            live_html = (f"<div class='note' style='background:#EAF1F7;border-top:1px solid {accent};font-size:12px'>"
                f"<b style='color:{accent}'>● Live {name}:</b> in at <b>{pf(ep)}</b>, now "
                f"<b style='color:{'#00875A' if live['cur_fav']>=0 else '#C0392B'}'>{pct(live['cur_fav'])}</b> "
                f"({unit} {live['bars']}; peak {pct(live['runmax'])}, trough {pct(live['runmin'])}). "
                f"Profit-taker: <b>{live['filled']*100:.0f}%</b> scaled out — {pnt}. "
                f"Loss-taker: <b>{live['lfilled']*100:.0f}%</b> cut — {lnt}.</div>")

        # ── per-precedent results table ──
        pr = ""
        for dt, r in zip(done_dates, bt["rows"]):
            ph = "".join("<span style='color:#00875A'>●</span>" if h else "<span style='color:#C8B79A'>○</span>" for h in r["hit"])
            lh = "".join("<span style='color:#C0392B'>●</span>" if h else "<span style='color:#C8B79A'>○</span>" for h in r["lhit"])
            pr += (f"<tr><td><b>{dt}</b></td>"
                f"<td style='text-align:right'>{pct(r['mfe'])}</td>"
                f"<td style='text-align:right'>{pct(r['mae'])}</td>"
                f"<td style='text-align:right'>{pct(r['hold'])}</td>"
                f"<td style='text-align:right;font-weight:700;color:#00875A'>{pct(r['ladder'])}</td>"
                f"<td style='text-align:center;letter-spacing:2px'>{ph}</td>"
                f"<td style='text-align:right;font-weight:700;color:#C0392B'>{pct(r['lcut'])}</td>"
                f"<td style='text-align:center;letter-spacing:2px'>{lh}</td></tr>")
        agg = (f"n={bt['n']} completed precedents · profit-taker avg <b style='color:#00875A'>{pct(bt['avg_ladder'])}</b>, "
               f"loss-taker avg <b style='color:#C0392B'>{pct(bt['avg_lcut'])}</b>, buy-&amp;-hold-to-window-end <b>{pct(bt['avg_hold'])}</b>"
               if bt["n"] else "No completed precedents available.")

        # ── grouped bar: hold vs profit-taker vs loss-taker ──
        cats = [str(x) for x in done_dates] + ["AVERAGE"]
        hld = [r["hold"]*100   for r in bt["rows"]] + [(bt["avg_hold"]   or 0)*100]
        pla = [r["ladder"]*100 for r in bt["rows"]] + [(bt["avg_ladder"] or 0)*100]
        lcu = [r["lcut"]*100   for r in bt["rows"]] + [(bt["avg_lcut"]   or 0)*100]
        bar = go.Figure()
        bar.add_bar(x=cats, y=hld, name="Buy &amp; hold to window end", marker_color="#C8A97A")
        bar.add_bar(x=cats, y=pla, name="Profit-taker ladder", marker_color="#00875A")
        bar.add_bar(x=cats, y=lcu, name="Loss-taker ladder", marker_color="#C0392B")
        bar.update_layout(barmode="group", height=360,
            title=f"{name} — laddered exits vs buy-&amp;-hold (favorable P&amp;L)",
            yaxis=dict(title="Return (%)", ticksuffix="%"),
            legend=dict(orientation="h", y=1.13, x=0), margin=dict(l=56, r=16, t=74, b=38))
        bar_div = pio.to_html(_to_aq_theme(bar), full_html=False, include_plotlyjs=False, config=cfg)

        blocks += f"""
  <div class="chart-wrap">
    <div class="chart-title">{name} — the bracket ladder &amp; where the live {asset} trade stands</div>
    <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
      <th>Rung</th><th>Return</th><th>Price</th><th>Action</th><th>Live status</th>
    </tr></thead><tbody>{rung}</tbody></table></div>
    {live_html}
  </div>
  <div class="chart-wrap">
    <div class="chart-title">{name} — both ladders across every historical precedent</div>
    <div style="padding:12px;overflow-x:auto"><table class="pt"><thead><tr>
      <th>Signal date</th><th>Peak (MFE)</th><th>Trough (MAE)</th><th>Buy &amp; hold</th>
      <th>Profit-taker</th><th>P-devs</th><th>Loss-taker</th><th>L-devs</th>
    </tr></thead><tbody>{pr}</tbody></table></div>
    <div class="note">{agg}. ● = deviation reached, ○ = never reached (that tranche exited with the balance at the window close).</div>
  </div>
  <div class="chart-wrap"><div class="chart-title">{name} — laddered exits vs buy-&amp;-hold</div>{bar_div}</div>"""

    intro = f"""
<div class="qc-block"><div class="qc-title">💰 The "Take-It" Trade-Management Plan — Profit-Taker &amp; Loss-Taker</div>
<p>Two mechanical scale-out overlays on the same trigger. <b>Enter 100% within two days of the signal</b>, then
manage the position in tranches — <b>20% / 30% / 30%</b>, with the final <b>20%</b> always exiting at the end of the
study window.</p>
<ul class="qc-list">
<li><b>Profit-taker</b> scales OUT into strength — sell (or, on a short, buy back) 20% at the 1st profit deviation,
30% at the 2nd, 30% at the 3rd.</li>
<li><b>Loss-taker</b> scales OUT of weakness — cut 20% at the 1st loss deviation, 30% at the 2nd, 30% at the 3rd.</li>
</ul>
<p><b>Where the deviations come from.</b> For every completed historical precedent we measure how far the trade
travelled in your favor (its <b>Maximum Favorable Excursion</b>). The three profit deviations span that favorable-outcome
distribution — a <b>low, median and high</b> reading of how far these trades historically ran. (For thin samples these
are the literal weakest / typical / strongest outcomes; for larger samples they are robust quartiles, so one outlier
can't set the rungs.) The three <b>loss deviations are the exact mirror</b> of the profit deviations — the same levels
flipped below the entry, so a +4% first take-profit pairs with a −4% first stop. It's a <b>symmetric bracket</b>. A rung
only fills if price actually trades there; unfilled tranches exit with the balance at the window close. Mirrored for
shorts (the profit-taker buys the name back lower; the loss-taker covers higher).</p>
<p style="color:#8B4A2A"><b>⚠️ Small-sample caveat.</b> With only a handful of completed precedents these levels are
<i>illustrative, in-sample anchors</i> — a disciplined way to turn "what this pattern historically did" into entry,
take-profit and stop levels, <b>not</b> a statistically validated system. The live bracket is the payoff, not the
backtest averages.</p></div>
"""
    return intro + blocks


def _scan_fetch(syms, cache_key, intraday=False, start="2010-01-01"):
    """Fetch OHLCV for a scanner universe. Nightly: pull full history from `start`
    plus a 3-month tail, and cache the history to cache/<key>.pkl. Intraday
    (AQ_INTRADAY set): load the cached history and pull only a fresh ~5-day tail so
    the current bar reflects the live (delayed) price — no re-pull of all history.
    Synthetic baskets (synthetic_symbols, e.g. SMHEW) in `syms` are computed from
    their constituents and merged in as (field, sym) columns, so they behave like a
    real ticker everywhere — including as a leg of a ratio spread.
    Returns the combined OHLCV DataFrame."""
    import yfinance as yf, pandas as pd
    from pathlib import Path
    try:
        import synthetic_symbols as _ss
        synth = [s for s in syms if _ss.is_synth(s)]
    except Exception:
        _ss, synth = None, []
    real = [s for s in syms if s not in synth]
    cdir = Path(__file__).parent / "cache"; cdir.mkdir(exist_ok=True)
    cfile = cdir / f"{cache_key}.pkl"
    base = None
    if intraday and cfile.exists():
        try:
            base = pd.read_pickle(cfile)
        except Exception:
            base = None
    if base is None and real:
        base = yf.download(real, start=start, progress=False, auto_adjust=True)
        try:
            base.to_pickle(cfile)
        except Exception:
            pass
    result = base
    if real:
        tail = yf.download(real, period=("5d" if intraday else "3mo"),
                           progress=False, auto_adjust=True)
        if isinstance(tail, pd.DataFrame) and len(tail):
            # tail wins on overlapping dates so the fresh (live) recent bars OVERRIDE any
            # stale bar sitting in the cache — e.g. a partial "today" bar written by a
            # daytime full build. base fills only the deep history the tail doesn't cover.
            result = tail.combine_first(base)
    # merge synthetic baskets as (field, sym) columns
    if synth and _ss is not None:
        for s in synth:
            try:
                o = _ss.build_ohlc(s, intraday)
                if result is None or not len(getattr(result, "index", [])):
                    result = pd.DataFrame(index=o.index)
                for field in ("Open", "High", "Low", "Close", "Volume"):
                    if field in o.columns:
                        result[(field, s)] = o[field].reindex(result.index)
            except Exception as _e:
                print(f"[_scan_fetch] synthetic {s} failed: {_e}")
        try:
            result = result.sort_index(axis=1)
        except Exception:
            pass
    return result


def _write_candidates(source, cands):
    """Persist a scanner's ranked candidate rows to web/data/cand_<source>.json for
    the STORM Book portfolio builder to consume. `cands` is a list of dicts in the
    common schema: inst, cls, trade('long'/'short'), signal, n, m5, w5, m21, w21,
    escore, px, vol, href, fresh."""
    import json
    from pathlib import Path
    dd = Path(__file__).parent / "web" / "data"; dd.mkdir(parents=True, exist_ok=True)
    for c in cands:
        c["source"] = source
    (dd / f"cand_{source}.json").write_text(json.dumps(cands, separators=(",", ":")), encoding="utf-8")


def _soybean_series(intraday=False):
    """Front-month soybean (ZS) daily OHLC. The user-provided CBOT continuous CSV
    (data/soybean_zs.csv) is authoritative for the STORM analog analysis; a
    level-matched yfinance ZS=F tail is spliced on for any dates after the file so
    the study & live mark stay current. Returns an OHLC DataFrame indexed by date."""
    import pandas as pd, yfinance as yf
    from pathlib import Path
    p = Path(__file__).parent / "data" / "soybean_zs.csv"
    df = (pd.read_csv(p, parse_dates=["time"]).rename(columns={"time": "date"})
          [["date", "open", "high", "low", "close"]].dropna()
          .drop_duplicates("date").set_index("date").sort_index())
    last = df.index[-1]
    try:
        zt = yf.download("ZS=F", period=("5d" if intraday else "6mo"),
                         progress=False, auto_adjust=True)
        if isinstance(zt.columns, pd.MultiIndex):
            zt.columns = [a for a, _ in zt.columns]
        zt = zt.dropna()
        seam = zt.index[zt.index <= last]
        add = zt[zt.index > last]
        if len(seam) and len(add):
            k = float(df["close"].iloc[-1]) / float(zt["Close"].loc[seam[-1]])
            a = pd.DataFrame({"open": add["Open"] * k, "high": add["High"] * k,
                              "low": add["Low"] * k, "close": add["Close"] * k},
                             index=add.index)
            df = pd.concat([df, a])
    except Exception:
        pass
    return df


def _rvx_series():
    """CBOE Russell 2000 Volatility Index (RVX) daily close — yfinance has no RVX,
    so pull the free CBOE history CSV (cached to cache/rvx_history.csv). Returns a
    pd.Series indexed by date, or None."""
    import urllib.request, io, pandas as pd
    from pathlib import Path
    cache = Path(__file__).parent / "cache"; cache.mkdir(exist_ok=True)
    cf = cache / "rvx_history.csv"
    try:
        req = urllib.request.Request("https://cdn.cboe.com/api/global/us_indices/daily_prices/RVX_History.csv",
                                     headers={"User-Agent": "Mozilla/5.0"})
        raw = urllib.request.urlopen(req, timeout=25).read()
        cf.write_bytes(raw)
        return pd.read_csv(io.BytesIO(raw), parse_dates=["DATE"]).set_index("DATE")["CLOSE"].sort_index()
    except Exception:
        if cf.exists():
            return pd.read_csv(cf, parse_dates=["DATE"]).set_index("DATE")["CLOSE"].sort_index()
        return None


def _ust2y_series(year=None):
    """2-Year US Treasury par yield (%, daily) — yfinance has no 2-year, so pull
    the free U.S. Treasury daily yield-curve CSV (the '2 Yr' column), cached to
    cache/ust2y.csv. Returns a pd.Series of yields in percent indexed by date, or
    None. FRED's DGS2 CSV is blocked from some hosts; Treasury.gov is reliable."""
    import urllib.request, io, pandas as pd
    from pathlib import Path
    if year is None:
        year = pd.Timestamp.now().year
    cache = Path(__file__).parent / "cache"; cache.mkdir(exist_ok=True)
    cf = cache / "ust2y.csv"
    url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
           f"daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve"
           f"&field_tdr_date_value={year}&page&_format=csv")
    def _parse(raw):
        df = pd.read_csv(io.BytesIO(raw))
        col = [c for c in df.columns if c.strip() == "2 Yr"][0]
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
        s = pd.to_numeric(df.set_index("Date")[col], errors="coerce").dropna().sort_index()
        s.name = "UST2Y"
        return s
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        raw = urllib.request.urlopen(req, timeout=25).read()
        cf.write_bytes(raw)
        return _parse(raw)
    except Exception:
        if cf.exists():
            return _parse(cf.read_bytes())
        return None


def _dedup_idx(idxs, gap):
    """Collapse a sorted index list into distinct events at least `gap` apart."""
    o, last = [], -10**9
    for i in sorted(idxs):
        if i - last >= gap:
            o.append(i); last = i
    return o


def _fwd_detail(cv, N, idxs, dates, H=21, strand_cap=14):
    """Forward-return spaghetti (median/25-75 band + sampled strands), an
    instance-by-date table, AND the current occurrence's realized path so far
    (`live`, anchored at the most recent signal, running through the latest bar /
    today's close) — powers the row-detail modals on the Trigger Portal / Large
    Movers / STORM Book pages. Returns None if there are no prior analogs."""
    import numpy as np
    all_sig = sorted(int(i) for i in idxs)
    if not all_sig:
        return None
    li = all_sig[-1]                                   # current (most recent) occurrence
    hist = [i for i in all_sig if i < N - 1 and i != li]   # completed PRIOR analogs only
    if not hist:
        return None
    byday = [[] for _ in range(H + 1)]
    paths, inst = [], []
    for i in hist:
        path = [0.0]
        for k in range(1, H + 1):
            if i + k < N:
                path.append(round((cv[i+k]/cv[i]-1)*100, 2))
            else:
                break
        for k, v in enumerate(path):
            byday[k].append(v)
        paths.append(path)
        row = {"d": dates[i]}
        for h in (5, 10, 21):
            row[f"f{h}"] = round((cv[i+h]/cv[i]-1)*100, 2) if i + h < N else None
        inst.append(row)
    med = [round(float(np.median(byday[k])), 2) if byday[k] else None for k in range(H + 1)]
    p25 = [round(float(np.percentile(byday[k], 25)), 2) if byday[k] else None for k in range(H + 1)]
    p75 = [round(float(np.percentile(byday[k], 75)), 2) if byday[k] else None for k in range(H + 1)]
    take = ([paths[int(round(j*(len(paths)-1)/(strand_cap-1)))] for j in range(strand_cap)]
            if len(paths) > strand_cap else paths)
    inst = sorted(inst, key=lambda r: r["d"], reverse=True)[:40]
    # current occurrence's realized path (0 = its signal bar, last point = latest close)
    live = [round((cv[li+k]/cv[li]-1)*100, 2) for k in range(0, min(H, N - 1 - li) + 1)]
    return dict(n=len(paths), med=med, p25=p25, p75=p75, strands=take, inst=inst,
                live=live, live_date=dates[li])


def _stats_html_aq(history: pd.DataFrame, ret_df: pd.DataFrame,
                   top_label: str = "Top 50", bot_label: str = "Bottom 450") -> str:
    """AQ-branded stats bar — warm light palette."""
    last    = history.iloc[-1]
    dt      = history.index[-1].date()
    daily_w = last["DailyW"]
    daily_r = last["DailyR"]
    nh_w    = last.get("NH_W", float("nan"))
    nl_w    = last.get("NL_W", float("nan"))
    nh_u    = last.get("NH_U", float("nan"))
    nl_u    = last.get("NL_U", float("nan"))
    ma50    = last.get("MA50W", float("nan"))
    top50   = ret_df["Top50_cum"].iloc[-1]  if not ret_df.empty else float("nan")
    bot450  = ret_df["Bot450_cum"].iloc[-1] if not ret_df.empty else float("nan")
    ratio   = ret_df["Ratio"].iloc[-1]      if not ret_df.empty else float("nan")

    # Short labels for stat cards (strip "Top " / "Bottom " prefix)
    t_short = top_label.replace("Top ", "T-")
    b_short = bot_label.replace("Bottom ", "B-")

    def cc(v): return "aq-pos" if v >= 0 else "aq-neg"
    def fmt(v, decimals=2, suffix=""):
        if math.isnan(v): return "—"
        sign = "+" if v >= 0 else ""
        return f"{sign}{v:.{decimals}f}{suffix}"

    cards = [
        ("Weighted A/D",           fmt(daily_w),             cc(daily_w),   _fmt_date(history.index[-1])),
        ("Regular A/D",            fmt(daily_r, 0) + " stks",cc(daily_r),   "equal-weight"),
        ("NH / NL  Weighted",      f"{fmt(nh_w,1,'%')} / <span class='aq-neg'>{fmt(nl_w,1,'%')}</span>",
                                   "", "500-day basis"),
        ("NH / NL  Count",         f"{fmt(nh_u,0)} / <span class='aq-neg'>{fmt(nl_u,0)}</span>",
                                   "", "500-day basis"),
        ("% Wt Above 50d MA",      fmt(ma50, 1, "%"),        cc(ma50 - 50), "cap-weighted"),
        (f"{top_label} Return",    fmt(top50, 1, "%"),        cc(top50),     "since inception"),
        (f"{t_short} / {b_short} Ratio", fmt(ratio, 3, "x"),
                                   cc(ratio - 1) if not math.isnan(ratio) else "", "1.0 = parity"),
    ]
    html = '<div class="aq-stats">'
    for label, value, cls, sub in cards:
        html += f"""
      <div class="aq-stat-card">
        <div class="aq-stat-label">{label}</div>
        <div class="aq-stat-value {cls}">{value}</div>
        <div class="aq-stat-sub">{sub}</div>
      </div>"""
    html += "\n    </div>"
    return html


def _stats_html(history: pd.DataFrame, ret_df: pd.DataFrame) -> str:
    last   = history.iloc[-1]
    dt     = history.index[-1].date()
    daily_w = last["DailyW"]
    daily_r = last["DailyR"]
    nh_w    = last.get("NH_W", float("nan"))
    nl_w    = last.get("NL_W", float("nan"))
    nh_u    = last.get("NH_U", float("nan"))
    nl_u    = last.get("NL_U", float("nan"))

    top50   = ret_df["Top50_cum"].iloc[-1]  if not ret_df.empty else float("nan")
    bot450  = ret_df["Bot450_cum"].iloc[-1] if not ret_df.empty else float("nan")
    ratio   = ret_df["Ratio"].iloc[-1]      if not ret_df.empty else float("nan")

    def cc(v):  # color class
        return "pos" if v >= 0 else "neg"

    def fmt(v, decimals=2, suffix=""):
        if math.isnan(v): return "—"
        sign = "+" if v >= 0 else ""
        return f"{sign}{v:.{decimals}f}{suffix}"

    return f"""
    <div class="stats-grid">
      <div class="stat-card">
        <div class="stat-label">Weighted A/D</div>
        <div class="stat-value {cc(daily_w)}">{fmt(daily_w)}</div>
        <div class="stat-sub">{dt}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Regular A/D</div>
        <div class="stat-value {cc(daily_r)}">{fmt(daily_r, 0)}</div>
        <div class="stat-sub">stocks</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">NH / NL  Weighted</div>
        <div class="stat-value">{fmt(nh_w, 1, "%")} <span class="sep">/</span> <span class="neg">{fmt(nl_w, 1, "%")}</span></div>
        <div class="stat-sub">500-day basis</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">NH / NL  Count</div>
        <div class="stat-value">{fmt(nh_u, 0)} <span class="sep">/</span> <span class="neg">{fmt(nl_u, 0)}</span></div>
        <div class="stat-sub">500-day basis</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Top-50 Return</div>
        <div class="stat-value {cc(top50)}">{fmt(top50, 1, "%")}</div>
        <div class="stat-sub">since inception</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Bot-450 Return</div>
        <div class="stat-value {cc(bot450)}">{fmt(bot450, 1, "%")}</div>
        <div class="stat-sub">since inception</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Top50 / Bot450 Ratio</div>
        <div class="stat-value {cc(ratio - 1) if not math.isnan(ratio) else ''}">{fmt(ratio, 3, "x")}</div>
        <div class="stat-sub">1.0 = parity</div>
      </div>
    </div>"""


# ── HTML export ────────────────────────────────────────────────────────────────

def export_html(history: pd.DataFrame, weights: pd.Series,
                ret_df: pd.DataFrame, meta: list,
                prices: "pd.DataFrame | None" = None,
                sectors: "pd.Series | None" = None,
                zoom_start: str = None, out: Path = None):
    """
    Build a single self-contained HTML dashboard with Plotly interactive charts.
    If zoom_start is given, all charts are anchored to that date.
    """
    WEB_DIR.mkdir(exist_ok=True)
    if out is None:
        out = WEB_DIR / "index.html"

    # Optionally slice data to zoom range
    if zoom_start:
        ts = pd.Timestamp(zoom_start)
        history = history[history.index >= ts].copy()
        # Re-anchor cumulatives
        for col in ["CumW", "CumR"] + [f"D{d:02d}_Cum" for d in range(1, N_DEC + 1)]:
            if col in history.columns:
                history[col] = history[col] - history[col].iloc[0]
        ret_df = ret_df[ret_df.index >= ts].copy()
        if not ret_df.empty:
            for col in [c for c in ret_df.columns if c.endswith("_idx")]:
                base = ret_df[col].iloc[0]
                ret_df[col] = ret_df[col] / base * 100
            for col in [c for c in ret_df.columns if c.endswith("_cum")]:
                idx_col = col.replace("_cum", "_idx")
                if idx_col in ret_df.columns:
                    ret_df[col] = ret_df[idx_col] - 100
            if "Top50_idx" in ret_df.columns and "Bot450_idx" in ret_df.columns:
                ret_df["Ratio"]  = ret_df["Top50_idx"] / ret_df["Bot450_idx"]
                ret_df["Spread"] = ret_df["Top50_cum"] - ret_df["Bot450_cum"]

    print("  Building interactive charts...")
    fig_ad      = _fig_ad_lines_with_spx(history)
    fig_nh      = _fig_nh_nl(history)
    fig_dec_ad  = _fig_decile_ad(history, meta)
    fig_dec_ret = _fig_decile_returns(ret_df, meta) if not ret_df.empty else go.Figure()
    fig_ratio   = _fig_top50_vs_450(ret_df) if not ret_df.empty else go.Figure()
    fig_sect    = _fig_sector_breadth(history)
    # Advanced charts
    fig_attr    = _fig_attribution(prices, weights, history) if prices is not None and not prices.empty else go.Figure()
    fig_ma      = _fig_ma_breadth(history)
    fig_div     = _fig_divergence(history)
    fig_thrust  = _fig_thrust(history)
    fig_rrg     = _fig_rrg(history)
    fig_score   = _fig_scorecard(history)

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    div_ad      = to_div(fig_ad,      "chart-ad")
    div_nh      = to_div(fig_nh,      "chart-nh")
    div_dec_ad  = to_div(fig_dec_ad,  "chart-dec-ad")
    div_dec_ret = to_div(fig_dec_ret, "chart-dec-ret")
    div_ratio   = to_div(fig_ratio,   "chart-ratio")
    div_sect    = to_div(fig_sect,    "chart-sect")
    div_attr    = to_div(fig_attr,    "chart-attr")
    div_ma      = to_div(fig_ma,      "chart-ma")
    div_div     = to_div(fig_div,     "chart-div")
    div_thrust  = to_div(fig_thrust,  "chart-thrust")
    div_rrg     = to_div(fig_rrg,     "chart-rrg")
    div_score   = to_div(fig_score,   "chart-score")
    stats_html  = _stats_html(history, ret_df)

    title_suffix = f" — from {_fmt_date(pd.Timestamp(zoom_start))}" if zoom_start else ""
    updated      = _fmt_date(pd.Timestamp.now())

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>S&P 500 Weighted Breadth{title_suffix}</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:{BG};color:{TEXT};font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px}}
a{{color:{COL_BLUE}}}
.header{{padding:20px 24px 12px;border-bottom:1px solid {GRID}}}
.header h1{{font-size:22px;font-weight:600;letter-spacing:-0.3px}}
.header .sub{{color:{MUTED};font-size:13px;margin-top:4px}}
.stats-grid{{display:flex;flex-wrap:wrap;gap:1px;background:{GRID};border-bottom:1px solid {GRID}}}
.stat-card{{flex:1;min-width:120px;background:{PLOT};padding:12px 16px}}
.stat-label{{font-size:11px;color:{MUTED};text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px}}
.stat-value{{font-size:20px;font-weight:600;font-variant-numeric:tabular-nums}}
.stat-sub{{font-size:11px;color:{MUTED};margin-top:2px}}
.pos{{color:{COL_GREEN}}}.neg{{color:{COL_RED}}}.sep{{color:{MUTED};margin:0 4px}}
.tabs{{display:flex;gap:0;background:{PLOT};border-bottom:1px solid {GRID};padding:0 16px}}
.tab{{padding:10px 16px;cursor:pointer;border:none;background:none;color:{MUTED};
      font-size:13px;border-bottom:2px solid transparent;transition:.15s}}
.tab:hover{{color:{TEXT}}}
.tab.active{{color:{COL_BLUE};border-bottom-color:{COL_BLUE};font-weight:500}}
.section{{display:none;padding:16px 20px}}
.section.active{{display:block}}
.chart-wrap{{background:{PLOT};border-radius:8px;border:1px solid {GRID};
             overflow:hidden;margin-bottom:16px}}
.chart-title{{padding:12px 16px 0;font-size:12px;font-weight:500;color:{MUTED};
              text-transform:uppercase;letter-spacing:.5px}}
@media(max-width:600px){{.stat-card{{min-width:48%}}.tab{{padding:8px 10px;font-size:12px}}}}
</style>
</head>
<body>

<div class="header">
  <h1>S&amp;P 500 Weighted Breadth Dashboard{title_suffix}</h1>
  <div class="sub">Updated {updated} &nbsp;·&nbsp; Data: SPY holdings (SSGA) + yfinance</div>
</div>

{stats_html}

<div class="tabs">
  <button class="tab active"  onclick="show('ad',this)">A/D Lines</button>
  <button class="tab"         onclick="show('nh',this)">NH / NL</button>
  <button class="tab"         onclick="show('decad',this)">Decile A/D</button>
  <button class="tab"         onclick="show('decret',this)">Decile Returns</button>
  <button class="tab"         onclick="show('ratio',this)">Top-50 vs 450</button>
  <button class="tab"         onclick="show('sect',this)">Sectors</button>
  <button class="tab"         onclick="show('attr',this)">Attribution</button>
  <button class="tab"         onclick="show('ma',this)">MA Breadth</button>
  <button class="tab"         onclick="show('div',this)">Divergence</button>
  <button class="tab"         onclick="show('thrust',this)">Thrust</button>
  <button class="tab"         onclick="show('rrg',this)">RRG</button>
  <button class="tab"         onclick="show('score',this)">Scorecard</button>
</div>

<div id="sec-ad"     class="section active"><div class="chart-wrap">{div_ad}</div></div>
<div id="sec-nh"     class="section"><div class="chart-wrap">{div_nh}</div></div>
<div id="sec-decad"  class="section"><div class="chart-wrap">{div_dec_ad}</div></div>
<div id="sec-decret" class="section"><div class="chart-wrap">{div_dec_ret}</div></div>
<div id="sec-ratio"  class="section"><div class="chart-wrap">{div_ratio}</div></div>
<div id="sec-sect"   class="section"><div class="chart-wrap">{div_sect}</div></div>
<div id="sec-attr"   class="section"><div class="chart-wrap">{div_attr}</div></div>
<div id="sec-ma"     class="section"><div class="chart-wrap">{div_ma}</div></div>
<div id="sec-div"    class="section"><div class="chart-wrap">{div_div}</div></div>
<div id="sec-thrust" class="section"><div class="chart-wrap">{div_thrust}</div></div>
<div id="sec-rrg"    class="section"><div class="chart-wrap">{div_rrg}</div></div>
<div id="sec-score"  class="section"><div class="chart-wrap">{div_score}</div></div>

<script>
function show(id, btn) {{
  document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
  document.getElementById('sec-' + id).classList.add('active');
  btn.classList.add('active');
  // trigger Plotly resize so charts fill correctly after display:none -> block
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}")
    return out


# ── PDF export ─────────────────────────────────────────────────────────────────

def export_pdf(history: pd.DataFrame, weights: pd.Series,
               ret_df: pd.DataFrame, meta: list, out: Path = None):
    """
    Stitch all saved PNG charts into a multi-page PDF with a cover page.
    Landscape letter (11 × 8.5 in).
    """
    from matplotlib.backends.backend_pdf import PdfPages

    if out is None:
        out = DATA_DIR / f"SP500_Breadth_{date.today():%Y%m%d}.pdf"

    # Collect all PNG files in generation order
    charts = [
        DATA_DIR / "ad_lines.png",
        DATA_DIR / "nh_nl.png",
        DATA_DIR / "deciles.png",
        DATA_DIR / "decile_returns.png",
        DATA_DIR / "top50_vs_450.png",
        DATA_DIR / f"zoom_ad_comparison.png",
        DATA_DIR / f"zoom_nh_nl_weighted.png",
        DATA_DIR / f"zoom_nh_nl_count.png",
        DATA_DIR / f"decile_returns_zoom_2025-11-01.png",
        DATA_DIR / f"top50_vs_450_zoom_2025-11-01.png",
    ]
    charts = [c for c in charts if c.exists()]

    last = history.iloc[-1]
    dt   = history.index[-1].date()

    def nh_str():
        nh_w = last.get("NH_W", float("nan"))
        nl_w = last.get("NL_W", float("nan"))
        if math.isnan(nh_w): return "—"
        return f"{nh_w:.1f}% / {nl_w:.1f}%"

    print(f"  Building PDF ({len(charts)} chart pages)...")
    with PdfPages(str(out)) as pdf:
        d = pdf.infodict()
        d["Title"]   = "S&P 500 Weighted Breadth Dashboard"
        d["Subject"] = f"Daily breadth report {date.today()}"

        # Cover page
        fig = plt.figure(figsize=(11, 8.5))
        fig.patch.set_facecolor("#0d1117")
        ax = fig.add_axes([0.05, 0.05, 0.9, 0.9])
        ax.set_facecolor("#0d1117")
        ax.axis("off")
        ax.text(0.5, 0.80, "S&P 500 Weighted Breadth Dashboard",
                transform=ax.transAxes, ha="center", va="center",
                fontsize=28, fontweight="bold", color="white")
        ax.text(0.5, 0.68, f"Daily Report  —  {dt:%B %d, %Y}",
                transform=ax.transAxes, ha="center", va="center",
                fontsize=16, color="#8b949e")
        # Key stats
        stats = [
            ("Weighted A/D",    f"{last['DailyW']:+.2f}"),
            ("Regular A/D",     f"{last['DailyR']:+.0f} stocks"),
            ("NH/NL Weighted",  nh_str()),
            ("Cum. Weighted",   f"{last['CumW']:+,.0f}"),
        ]
        for i, (label, value) in enumerate(stats):
            x = 0.15 + i * 0.22
            ax.text(x, 0.48, label, transform=ax.transAxes, ha="center",
                    fontsize=10, color="#8b949e")
            ax.text(x, 0.40, value, transform=ax.transAxes, ha="center",
                    fontsize=14, fontweight="bold", color="#58a6ff")
        ax.text(0.5, 0.12, "Data: SPY holdings (SSGA)  ·  Prices: yfinance",
                transform=ax.transAxes, ha="center", va="center",
                fontsize=10, color="#444c56")
        pdf.savefig(fig, facecolor="#0d1117")
        plt.close(fig)

        # One chart per page
        for path in charts:
            img = mpimg.imread(str(path))
            fig, ax = plt.subplots(figsize=(11, 8.5))
            fig.patch.set_facecolor("#0d1117")
            ax.imshow(img)
            ax.axis("off")
            ax.set_position([0, 0, 1, 1])
            pdf.savefig(fig, facecolor="#0d1117")
            plt.close(fig)

    print(f"  Saved: {out}")
    return out


# ══════════════════════════════════════════════════════════════════════════════
# AQ RESEARCH BRANDED PDF EXPORT
# ══════════════════════════════════════════════════════════════════════════════

# ── brand palette (warm groovy 60s / 70s) ─────────────────────────────────────
_AQ_CREAM  = "#FFFDF0"   # warm cream  – page background
_AQ_LIGHT  = "#F7EDD8"   # soft tan    – footer background
_AQ_TEAL   = "#1B7A6E"   # deep teal   – header bands
_AQ_ORANGE = "#D4580A"   # burnt orange– primary accent / footer
_AQ_GOLD   = "#E8A838"   # mustard gold– divider accents
_AQ_PURPLE = "#6B3FA0"   # groovy purple
_AQ_BROWN  = "#2C1A0A"   # near-black warm text
_AQ_MUTED  = "#7A5F45"   # warm mid-tone text

# ── per-chart content (filename, display title, 3 reading-guide bullets) ──────
_CHART_PAGES = [
    (
        "ad_lines.png",
        "Advance-Decline Lines",
        [
            "The cumulative weighted A/D line sums each day's contributions — every stock adds or "
            "subtracts its exact SPY weight percentage, making a large-cap move vastly more impactful "
            "than an equal-count system would show.",
            "Divergence between the weighted (blue) and equal-weight (orange dashed) lines exposes "
            "whether index moves are driven by a select group of heavyweights or genuine broad "
            "participation across the full membership.",
            "The S&P 500 index is overlaid for price context. Breadth consistently leading price "
            "higher is one of the most reliable bullish internal signals; breadth lagging a rising "
            "index warns of a narrowing, fragile market.",
        ],
    ),
    (
        "adv_attribution.png",
        "Daily Attribution Waterfall",
        [
            "Each horizontal bar represents one stock's net contribution to today's weighted A/D "
            "score — bar length equals SPY weight multiplied by direction (green = advanced, "
            "red = declined). Top 40 contributors ranked by absolute size.",
            "A single bar dwarfing all others means today's reading — positive or negative — was "
            "manufactured by one outlier, not consensus breadth. The summary callout shows total "
            "advancer weight vs total decliner weight in two numbers.",
            "Use this chart alongside the Treemap to confirm whether today's reading reflects genuine "
            "broad participation or is driven by 2-3 mega-cap names moving on idiosyncratic catalysts.",
        ],
    ),
    (
        "adv_scorecard.png",
        "Sector Breadth Scorecard",
        [
            "A rapid-scan daily reference: each sector's weighted breadth reading for today, "
            "5-day average, 20-day average, and cumulative A/D — all in a single color-coded table "
            "that communicates regime in one glance.",
            "Color intensity scales with magnitude: deep green = strong advancing breadth within "
            "that sector; deep red = sustained selling pressure against its typical weight "
            "contribution to the index.",
            "Trend arrows (up / down / right) compare the most recent 5-day average vs the prior "
            "5-day period, providing an instantaneous regime-change signal without requiring "
            "full chart analysis.",
        ],
    ),
    (
        "sector_breadth.png",
        "Sector Breadth — Full Time Series",
        [
            "Full time-series weighted breadth detail for all 11 GICS sectors: bar chart shows "
            "today's reading per sector, cumulative lines show the full history, and the rolling "
            "heatmap at the bottom shows 20-day momentum.",
            "Sectors running persistent positive breadth while the broader market weakens reveal "
            "where institutional rotation is actively occurring — price tends to follow breadth "
            "with a lag.",
            "When 8 or more sectors simultaneously show red in the heatmap, it signals systemic "
            "pressure rather than normal rotation, historically warranting a more defensive "
            "posture.",
        ],
    ),
    (
        "adv_rrg.png",
        "Relative Rotation Graph (RRG)",
        [
            "All 11 GICS sectors plotted on RS-Ratio (breadth vs index) vs RS-Momentum (rate of "
            "change). The four quadrants define each sector's phase: Leading, Weakening, Lagging, "
            "or Improving — with an 8-week trailing path showing recent trajectory.",
            "Clockwise rotation through the quadrants is the historical norm. Sectors moving from "
            "Improving toward Leading with accelerating momentum offer the highest-conviction "
            "rotation setups.",
            "Sectors clustered in the bottom-left (Lagging, moving lower-left) signal "
            "deteriorating internal conditions regardless of the price level in that sector's "
            "representative ETF.",
        ],
    ),
    (
        "nh_nl.png",
        "500-Day New Highs / New Lows",
        [
            "500-day new highs and lows capture structural market health beyond short-term "
            "volatility — a stock hitting a 500-day high has demonstrated sustained outperformance "
            "through multiple news cycles and sentiment shifts.",
            "The cap-weighted reading (% of index weight) is the diagnostic layer: weighted new "
            "highs concentrated in heavy names confirms structural support; a declining weighted "
            "reading while price holds is a classic late-cycle divergence warning.",
            "A divergence where equal-weight new highs expand while weighted new highs contract "
            "is historically one of the most reliable indicators of an impending shift in market "
            "leadership from mega-cap to broad market.",
        ],
    ),
    (
        "adv_ma_breadth.png",
        "Percentage Above Key Moving Averages",
        [
            "Tracks in real time the percentage of SPY index weight (and individual stock count) "
            "in names trading above their 50-day and 200-day moving averages — the broadest "
            "possible measure of market trend health.",
            "Cap-weighted readings above 70% on the 200-day MA have historically been consistent "
            "with sustained bull market phases; drops below 20% have reliably marked durable lows "
            "with high-conviction entry opportunities.",
            "The bottom divergence panel reveals the hidden story: when cap-weighted exceeds equal-"
            "weight by a wide margin, the index's apparent trend health is being held up by a "
            "shrinking set of dominant names — a structurally fragile condition.",
        ],
    ),
    (
        "adv_divergence.png",
        "Breadth Divergence Oscillator",
        [
            "Quantifies the daily gap between cap-weighted and equal-weight breadth on a common "
            "normalized scale — the most direct and unambiguous measure of market concentration "
            "dynamics in real time.",
            "A sustained positive cumulative divergence means an ever-narrowing group of index "
            "heavyweights is responsible for a growing share of total breadth and, by extension, "
            "index price performance.",
            "Sharp reversals in cumulative divergence from extreme positive readings have "
            "historically preceded meaningful rotations out of mega-cap concentration into "
            "broad equal-weight participation.",
        ],
    ),
    (
        "adv_thrust.png",
        "Thrust-Annotated Advance-Decline Line",
        [
            "Triangle markers flag statistical outlier readings: up-triangles when the daily "
            "weighted A/D exceeded +2 standard deviations above its 20-day rolling average; "
            "down-triangles for -2 sigma days. These are rare and historically significant events.",
            "The 10-day rolling sum captures momentum windows. Highlighted green bands mark "
            "Zweig Breadth Thrust-style windows — when the market surges from deeply oversold "
            "conditions within 10 sessions, historically among the most powerful momentum signals.",
            "Thrust clusters — multiple up-signals within 2-3 consecutive weeks — have the "
            "strongest historical track record for predicting sustained directional moves in "
            "the subsequent 3-6 months.",
        ],
    ),
    (
        "adv_treemap.png",
        "Market Treemap",
        [
            "A complete snapshot of all 505 S&P 500 members in one view: each box's area is "
            "precisely proportional to its SPY weight, and color reflects today's price return "
            "(green = up, red = down, scaled symmetrically to +/- 3%).",
            "Scan the upper-left quadrant first — those are always the highest-weight names. "
            "A field of red boxes in that corner explains a negative weighted A/D reading even "
            "when the majority of individual stock counts are flat or positive.",
            "Use the Treemap alongside the Attribution Waterfall: the Treemap shows the overall "
            "distribution of advances and declines across the cap spectrum; the Waterfall "
            "identifies the specific ranked contributors by name.",
        ],
    ),
    (
        "adv_calendar.png",
        "Breadth Calendar Heatmap",
        [
            "Every trading day of the current year rendered as a color-coded calendar cell — "
            "deep green for strong advancing breadth sessions, deep red for broad declining days — "
            "organized by month for immediate visual pattern recognition.",
            "Monthly patterns emerge quickly: consecutive green weeks following a red cluster "
            "often mark recovery thrust phases; a sudden shift from all-green to a string of "
            "red cells signals rapid regime deterioration.",
            "Use the calendar to identify seasonal breadth tendencies, pre-event setups, and "
            "the typical duration of positive breadth impulses vs mean-reversion periods within "
            "the current market regime.",
        ],
    ),
    (
        "deciles.png",
        "Weighted A/D by Decile",
        [
            "505 S&P 500 members are ranked by SPY weight and divided into 10 equal groups. "
            "D01 holds the ~50 heaviest names (top ~10% of index weight); D10 holds the "
            "50 lightest. Each decile's weights are normalized to a common 100-point scale.",
            "The bottom heatmap is the key diagnostic: sustained green across D01-D06 confirms "
            "both mega-cap and mid-weight participation. Persistent red in D07-D10 while D01 "
            "is green reveals a top-heavy, narrowly-driven market.",
            "When D01 is the only consistently green decile, the entire positive breadth "
            "reading is manufactured by approximately 50 stocks — historically a fragile "
            "and unsustainable condition that tends to precede mean reversion.",
        ],
    ),
    (
        "decile_returns.png",
        "Cumulative Returns by Decile",
        [
            "Compound cumulative price returns for each decile group, normalized to 100 at "
            "the beginning of the history window — enabling direct apples-to-apples performance "
            "comparison across all weight tiers simultaneously.",
            "A persistent, widening gap between D01 (heaviest) and D10 (lightest) quantifies "
            "the performance 'concentration premium' that cap-weighting imposes vs what equal-"
            "weight exposure across the same universe would deliver.",
            "Convergence or reversal of the spread between top and bottom deciles has "
            "historically preceded significant index-level mean reversion as the performance "
            "gap between mega-caps and the rest becomes statistically untenable.",
        ],
    ),
    (
        "top50_vs_450.png",
        "Top-50 vs Bottom-450 Ratio Spread",
        [
            "The most direct expression of market concentration: the 50 largest SPY components "
            "modeled as a self-contained portfolio vs the remaining 450 — each normalized within "
            "its group for a clean, apples-to-apples return comparison.",
            "The ratio (Top-50 / Bottom-450) rising above 1.0 and continuing higher indicates "
            "a market becoming increasingly dependent on a narrow set of mega-caps to sustain "
            "index-level returns — a condition that tends to be both self-reinforcing and fragile.",
            "Historically, extreme ratio readings — particularly when accompanied by diverging "
            "breadth signals across other indicators in this report — have marked important "
            "cyclical turning points in the concentration-vs-participation cycle.",
        ],
    ),
]

_DISCLAIMER = (
    "IMPORTANT DISCLOSURES AND RISK CONSIDERATIONS\n\n"
    "This report has been prepared by Alpha Query solely for informational and educational purposes. "
    "Nothing contained herein constitutes investment advice, a recommendation, an offer, or a "
    "solicitation to buy or sell any security, fund, or financial instrument of any kind.\n\n"
    "DATA SOURCES  |  Market data is sourced from publicly available databases including State Street "
    "Global Advisors (SSGA) SPY ETF daily holdings, Yahoo Finance historical price data, and SPDR "
    "sector ETF holdings. Alpha Query makes reasonable efforts to ensure accuracy but makes no "
    "representation or warranty, express or implied, regarding the accuracy, completeness, or "
    "timeliness of any information presented herein.\n\n"
    "FORWARD-LOOKING STATEMENTS  |  This report may contain references to historical patterns, "
    "signals, and observations. Past behavior of breadth indicators does not guarantee future "
    "results. Breadth analysis is one analytical framework among many and should never be used "
    "in isolation when making investment decisions.\n\n"
    "RISK DISCLOSURE  |  All investing involves risk, including the possible loss of principal. "
    "The breadth metrics in this report do not account for transaction costs, taxes, management "
    "fees, or any other expenses that may be incurred in actual portfolios. Index breadth analysis "
    "measures internal index composition dynamics and does not represent returns achievable by "
    "any specific investable vehicle.\n\n"
    "CONFIDENTIALITY  |  This report is intended solely for the use of the individual or entity "
    "to whom it is addressed and may contain privileged and confidential information. Any "
    "reproduction, distribution, or use of this material without the express written consent "
    "of Alpha Query is strictly prohibited.\n\n"
    "REGULATORY NOTICE  |  Alpha Query does not represent that this material is sufficient or "
    "appropriate for any particular investor. Recipients should conduct their own independent "
    "due diligence and consult qualified investment, legal, and tax professionals before making "
    "any investment decisions based on information contained herein.\n\n"
    "Copyright Alpha Query. All rights reserved."
)


def _ensure_pacifico():
    """Download Pacifico-Regular.ttf if not cached; return FontProperties or None."""
    import requests as _req
    from matplotlib import font_manager as _fm
    font_f = DATA_DIR / "Pacifico-Regular.ttf"
    if not font_f.exists():
        try:
            url = ("https://github.com/google/fonts/raw/main/"
                   "ofl/pacifico/Pacifico-Regular.ttf")
            r = _req.get(url, timeout=20)
            r.raise_for_status()
            font_f.write_bytes(r.content)
            print("  Downloaded Pacifico font.")
        except Exception as e:
            print(f"  Font download skipped ({e}); using fallback bold.")
            return None
    try:
        _fm.fontManager.addfont(str(font_f))
        return _fm.FontProperties(fname=str(font_f))
    except Exception:
        return None


def _draw_rings(ax, cx, cy, radii, color, alpha_base=0.18, lw=1.2):
    """Concentric decorative rings at (cx, cy) in transAxes coordinates."""
    for i, r in enumerate(radii):
        fade = alpha_base * (1 - i / (len(radii) + 1))
        ax.add_patch(Circle(
            (cx, cy), r, transform=ax.transAxes,
            fill=False, edgecolor=color, linewidth=lw,
            alpha=max(fade, 0.04), clip_on=False,
        ))


def _aq_cover(pdf, history: pd.DataFrame, ret_df: pd.DataFrame,
               font_prop, total_pages: int):
    last = history.iloc[-1]
    dt   = history.index[-1].date()

    def _fv(v, fmt="+.2f", fallback="--"):
        try:
            if math.isnan(float(v)): return fallback
            return f"{float(v):{fmt}}"
        except Exception:
            return fallback

    nh_w = last.get("NH_W", float("nan"))
    nl_w = last.get("NL_W", float("nan"))
    ma50 = last.get("MA50W", float("nan"))
    ratio_v = ret_df["Ratio"].iloc[-1] if not ret_df.empty else float("nan")

    stats = [
        ("Weighted A/D",       _fv(last["DailyW"]),                    _AQ_ORANGE),
        ("Regular A/D",        _fv(last["DailyR"], "+.0f") + " stocks", _AQ_TEAL),
        ("NH / NL Weighted",   f"{_fv(nh_w,'.1f')}% / {_fv(nl_w,'.1f')}%", _AQ_PURPLE),
        ("Cumulative Wt A/D",  _fv(last["CumW"], "+,.0f"),             _AQ_ORANGE),
        ("% Wt Above 50d MA",  _fv(ma50, ".1f") + "%",                 _AQ_TEAL),
        ("T-50 / B-450 Ratio", _fv(ratio_v, ".3f") + "x",             _AQ_PURPLE),
    ]

    fig = plt.figure(figsize=(11, 8.5))
    fig.patch.set_facecolor(_AQ_CREAM)

    # Teal header zone (top 42%)
    ax_top = fig.add_axes([0, 0.58, 1.0, 0.42])
    ax_top.set_facecolor(_AQ_TEAL)
    ax_top.axis("off")
    _draw_rings(ax_top, -0.04, 0.50, [0.55, 0.72, 0.89, 1.06, 1.23], "white", 0.11)
    _draw_rings(ax_top,  1.04, 0.50, [0.55, 0.72, 0.89, 1.06, 1.23], "white", 0.11)
    _draw_rings(ax_top,  0.50, -0.40, [0.40, 0.55, 0.70], _AQ_GOLD, 0.09)

    fp_kw = dict(fontproperties=font_prop) if font_prop else dict(fontweight="bold")
    ax_top.text(0.50, 0.60, "Alpha Query",
                transform=ax_top.transAxes, ha="center", va="center",
                fontsize=62, color="white", **fp_kw)
    ax_top.text(0.50, 0.18, "S&P 500 WEIGHTED BREADTH INTELLIGENCE",
                transform=ax_top.transAxes, ha="center", va="center",
                fontsize=10.5, color="white", alpha=0.72, fontweight="bold")

    # Gold stripe
    ax_stripe = fig.add_axes([0, 0.565, 1.0, 0.015])
    ax_stripe.set_facecolor(_AQ_GOLD)
    ax_stripe.axis("off")

    # Body
    ax_b = fig.add_axes([0.04, 0.09, 0.92, 0.47])
    ax_b.axis("off")
    ax_b.set_xlim(0, 1)
    ax_b.set_ylim(0, 1)

    ax_b.text(0.50, 0.96, "Daily Breadth Report",
              transform=ax_b.transAxes, ha="center", va="top",
              fontsize=20, fontweight="bold", color=_AQ_BROWN)
    ax_b.text(0.50, 0.82, f"{dt:%B %d, %Y}",
              transform=ax_b.transAxes, ha="center", va="top",
              fontsize=13, color=_AQ_MUTED)
    ax_b.plot([0.08, 0.92], [0.73, 0.73], color=_AQ_ORANGE,
              lw=2.0, transform=ax_b.transAxes, solid_capstyle="round")

    # Stat cards (2 rows x 3 cols)
    card_w, card_h = 0.27, 0.23
    col_xs = [0.05, 0.365, 0.68]
    row_ys = [0.63, 0.33]
    for idx, (label, value, color) in enumerate(stats):
        cx = col_xs[idx % 3]
        cy = row_ys[idx // 3]
        ax_b.add_patch(FancyBboxPatch(
            (cx, cy - card_h + 0.02), card_w, card_h - 0.02,
            transform=ax_b.transAxes, clip_on=False,
            boxstyle="round,pad=0.015",
            facecolor="white", edgecolor=color, linewidth=1.8,
        ))
        ax_b.add_patch(FancyBboxPatch(
            (cx, cy - 0.035), card_w, 0.048,
            transform=ax_b.transAxes, clip_on=False,
            boxstyle="round,pad=0.01",
            facecolor=color, edgecolor="none",
        ))
        ax_b.text(cx + card_w / 2, cy + 0.065, label,
                  transform=ax_b.transAxes, ha="center", va="center",
                  fontsize=7.5, color=_AQ_MUTED)
        ax_b.text(cx + card_w / 2, cy - 0.085, value,
                  transform=ax_b.transAxes, ha="center", va="center",
                  fontsize=14, fontweight="bold", color=color)

    _draw_rings(ax_b, 1.07, -0.12, [0.24, 0.35, 0.46], _AQ_GOLD, 0.20)

    # Orange footer
    ax_f = fig.add_axes([0, 0, 1.0, 0.085])
    ax_f.set_facecolor(_AQ_ORANGE)
    ax_f.axis("off")
    ax_f.text(0.50, 0.62, "Alpha Query  |  For Professional Distribution  |  Confidential",
              transform=ax_f.transAxes, ha="center", va="center",
              fontsize=9, color="white", fontweight="bold")
    ax_f.text(0.50, 0.20, f"Data: SSGA SPY Holdings  |  Prices: yfinance  |  {total_pages} pages",
              transform=ax_f.transAxes, ha="center", va="center",
              fontsize=7.5, color="white", alpha=0.75)

    pdf.savefig(fig, facecolor=_AQ_CREAM)
    plt.close(fig)


def _aq_chart_page(pdf, chart_path: Path, chart_num: int, title: str,
                   bullets: list, font_prop, dt_str: str,
                   page_num: int, total_pages: int):
    fig = plt.figure(figsize=(11, 8.5))
    fig.patch.set_facecolor(_AQ_CREAM)

    # Teal header strip (7%)
    ax_h = fig.add_axes([0, 0.930, 1.0, 0.070])
    ax_h.set_facecolor(_AQ_TEAL)
    ax_h.axis("off")
    _draw_rings(ax_h, 0.0, 0.5, [0.60, 0.85], "white", 0.10)
    _draw_rings(ax_h, 1.0, 0.5, [0.60, 0.85], "white", 0.10)

    fp_kw = dict(fontproperties=font_prop) if font_prop else dict(fontweight="bold")
    ax_h.text(0.013, 0.50, "Alpha Query",
              transform=ax_h.transAxes, ha="left", va="center",
              fontsize=14, color="white", **fp_kw)
    ax_h.text(0.50, 0.50, title,
              transform=ax_h.transAxes, ha="center", va="center",
              fontsize=11.5, color="white", fontweight="bold")
    ax_h.text(0.988, 0.50, f"{dt_str}  |  {page_num} / {total_pages}",
              transform=ax_h.transAxes, ha="right", va="center",
              fontsize=8, color="white", alpha=0.80)

    # Orange accent line
    ax_o = fig.add_axes([0, 0.913, 1.0, 0.017])
    ax_o.set_facecolor(_AQ_ORANGE)
    ax_o.axis("off")

    # Chart PNG
    if chart_path.exists():
        img = mpimg.imread(str(chart_path))
        ax_c = fig.add_axes([0.004, 0.267, 0.992, 0.646])
        ax_c.imshow(img, aspect="auto")
        ax_c.axis("off")

    # Gold accent above footer
    ax_g = fig.add_axes([0, 0.252, 1.0, 0.015])
    ax_g.set_facecolor(_AQ_GOLD)
    ax_g.axis("off")

    # Cream footer (25.2%)
    ax_f = fig.add_axes([0, 0, 1.0, 0.252])
    ax_f.set_facecolor(_AQ_LIGHT)
    ax_f.axis("off")
    ax_f.set_xlim(0, 1)
    ax_f.set_ylim(0, 1)

    ax_f.text(0.016, 0.94,
              f"CHART {chart_num:02d}  |  READING GUIDE",
              transform=ax_f.transAxes, ha="left", va="top",
              fontsize=7, color=_AQ_ORANGE, fontweight="bold")
    ax_f.plot([0.016, 0.984], [0.878, 0.878], color=_AQ_ORANGE,
              lw=0.6, alpha=0.5, transform=ax_f.transAxes)

    y_starts      = [0.80, 0.52, 0.24]
    bullet_colors = [_AQ_TEAL, _AQ_PURPLE, _AQ_ORANGE]
    for i, (b, y0, bc) in enumerate(zip(bullets[:3], y_starts, bullet_colors)):
        wrapped = textwrap.fill(b, width=113)
        lines   = wrapped.split("\n")
        ax_f.add_patch(Circle(
            (0.016, y0 - 0.016), 0.007,
            transform=ax_f.transAxes,
            facecolor=bc, edgecolor="none",
        ))
        for j, line in enumerate(lines):
            ax_f.text(0.031, y0 - j * 0.126, line,
                      transform=ax_f.transAxes, ha="left", va="top",
                      fontsize=7.8, color=_AQ_BROWN)

    ax_f.text(0.984, 0.04, "Alpha Query  |  Confidential",
              transform=ax_f.transAxes, ha="right", va="bottom",
              fontsize=7, color=_AQ_MUTED, alpha=0.6)

    pdf.savefig(fig, facecolor=_AQ_CREAM)
    plt.close(fig)


def _aq_disclaimer_page(pdf, font_prop, dt_str: str):
    fig = plt.figure(figsize=(11, 8.5))
    fig.patch.set_facecolor(_AQ_CREAM)

    ax_h = fig.add_axes([0, 0.930, 1.0, 0.070])
    ax_h.set_facecolor(_AQ_TEAL)
    ax_h.axis("off")
    _draw_rings(ax_h, 0.0, 0.5, [0.60, 0.85], "white", 0.10)
    _draw_rings(ax_h, 1.0, 0.5, [0.60, 0.85], "white", 0.10)
    fp_kw = dict(fontproperties=font_prop) if font_prop else dict(fontweight="bold")
    ax_h.text(0.013, 0.50, "Alpha Query",
              transform=ax_h.transAxes, ha="left", va="center",
              fontsize=14, color="white", **fp_kw)
    ax_h.text(0.50, 0.50, "Disclosures & Risk Considerations",
              transform=ax_h.transAxes, ha="center", va="center",
              fontsize=11.5, color="white", fontweight="bold")
    ax_h.text(0.988, 0.50, dt_str,
              transform=ax_h.transAxes, ha="right", va="center",
              fontsize=8, color="white", alpha=0.80)

    ax_o = fig.add_axes([0, 0.913, 1.0, 0.017])
    ax_o.set_facecolor(_AQ_ORANGE)
    ax_o.axis("off")

    ax_b = fig.add_axes([0.06, 0.055, 0.88, 0.845])
    ax_b.axis("off")
    ax_b.set_xlim(0, 1)
    ax_b.set_ylim(0, 1)

    y = 0.98
    for para in _DISCLAIMER.strip().split("\n\n"):
        if not para.strip():
            continue
        full_text = " ".join(l.strip() for l in para.split("\n"))
        is_hdr    = "|" in full_text[:50] or full_text.startswith("IMPORTANT")
        fw  = "bold" if is_hdr else "normal"
        fc  = _AQ_TEAL if is_hdr else _AQ_BROWN
        fs  = 8.5 if is_hdr else 8.0
        for line in textwrap.fill(full_text, width=100).split("\n"):
            if y < 0.02: break
            ax_b.text(0.0, y, line, transform=ax_b.transAxes,
                      ha="left", va="top",
                      fontsize=fs, color=fc, fontweight=fw)
            y -= 0.066
        y -= 0.028

    _draw_rings(ax_b, 1.08, -0.08, [0.20, 0.32, 0.44], _AQ_GOLD, 0.18)

    ax_f = fig.add_axes([0, 0, 1.0, 0.048])
    ax_f.set_facecolor(_AQ_ORANGE)
    ax_f.axis("off")
    ax_f.text(0.50, 0.50,
              "Alpha Query  |  For Professional Distribution  |  Confidential",
              transform=ax_f.transAxes, ha="center", va="center",
              fontsize=8.5, color="white", fontweight="bold")

    pdf.savefig(fig, facecolor=_AQ_CREAM)
    plt.close(fig)


def export_pdf_aq(history: pd.DataFrame, weights: pd.Series,
                  ret_df: pd.DataFrame, meta: list,
                  out: Path = None,
                  prices: pd.DataFrame = None,
                  sectors: pd.Series = None) -> Path:
    """
    Alpha Query branded PDF: landscape 11x8.5, warm groovy palette,
    Pacifico font, per-chart reading guides, disclaimer page.
    """
    from matplotlib.backends.backend_pdf import PdfPages

    if out is None:
        out = DATA_DIR / f"AQResearch_Breadth_{date.today():%Y%m%d}.pdf"

    print("  Loading Alpha Query font (Pacifico)...")
    font_prop = _ensure_pacifico()

    chart_list = [(DATA_DIR / fn, num + 1, title, bullets)
                  for num, (fn, title, bullets) in enumerate(_CHART_PAGES)
                  if (DATA_DIR / fn).exists()]

    total_pages = 1 + len(chart_list) + 1   # cover + charts + disclaimer
    dt_str      = _fmt_date(history.index[-1])

    print(f"  Building Alpha Query PDF ({len(chart_list)} charts, {total_pages} pages)...")

    with PdfPages(str(out)) as pdf:
        d = pdf.infodict()
        d["Title"]  = "Alpha Query — S&P 500 Weighted Breadth Report"
        d["Author"] = "Alpha Query"

        _aq_cover(pdf, history, ret_df, font_prop, total_pages)

        for path, chart_num, title, bullets in chart_list:
            _aq_chart_page(pdf, path, chart_num, title, bullets,
                           font_prop, dt_str, chart_num + 1, total_pages)

        _aq_disclaimer_page(pdf, font_prop, dt_str)

    print(f"  Saved: {out}")
    return out


# ── Alpha Query branded HTML dashboard ────────────────────────────────────────

def export_html_aq(history: pd.DataFrame, weights: pd.Series,
                   ret_df: pd.DataFrame, meta: list,
                   prices: pd.DataFrame = None,
                   sectors: pd.Series = None,
                   zoom_start: str = None,
                   out: Path = None,
                   page_label: str = None,
                   etf_label: str = "SPY") -> Path:
    """
    Alpha Query branded single-file HTML dashboard.
    Light palette (cream/teal/orange), Pacifico header, 12 interactive Plotly tabs.
    Self-contained — one file, ready for Netlify drop.
    """
    WEB_DIR.mkdir(exist_ok=True)
    if out is None:
        out = WEB_DIR / "index.html"

    # Zoom anchoring (same logic as export_html)
    if zoom_start:
        ts = pd.Timestamp(zoom_start)
        history = history[history.index >= ts].copy()
        for col in ["CumW", "CumR"] + [f"D{d:02d}_Cum" for d in range(1, N_DEC + 1)]:
            if col in history.columns:
                history[col] = history[col] - history[col].iloc[0]
        ret_df = ret_df[ret_df.index >= ts].copy()
        if not ret_df.empty:
            for col in [c for c in ret_df.columns if c.endswith("_idx")]:
                ret_df[col] = ret_df[col] / ret_df[col].iloc[0] * 100
            for col in [c for c in ret_df.columns if c.endswith("_cum")]:
                idx_col = col.replace("_cum", "_idx")
                if idx_col in ret_df.columns:
                    ret_df[col] = ret_df[idx_col] - 100
            if "Top50_idx" in ret_df.columns and "Bot450_idx" in ret_df.columns:
                ret_df["Ratio"]  = ret_df["Top50_idx"] / ret_df["Bot450_idx"]
                ret_df["Spread"] = ret_df["Top50_cum"] - ret_df["Bot450_cum"]

    print("  Building Alpha Query interactive charts...")

    # Compute top/bottom decile labels dynamically from actual index size
    _n_top  = len(weights) // N_DEC
    _n_bot  = len(weights) - _n_top
    _top_label = f"Top {_n_top}"
    _bot_label = f"Bottom {_n_bot}"

    def aq(fig):
        return _to_aq_theme(fig)

    fig_ad      = aq(_fig_ad_lines_with_spx(history, etf_label=etf_label))
    fig_nh      = aq(_fig_nh_nl(history))
    fig_dec_ad  = aq(_fig_decile_ad(history, meta))
    fig_dec_ret = aq(_fig_decile_returns(ret_df, meta)) if not ret_df.empty else go.Figure()
    fig_ratio   = aq(_fig_top50_vs_450(ret_df, top_label=_top_label, bot_label=_bot_label)) \
                  if not ret_df.empty else go.Figure()
    fig_sect    = aq(_fig_sector_breadth(history))
    fig_attr    = aq(_fig_attribution(prices, weights, history)) \
                  if prices is not None and not prices.empty else go.Figure()
    fig_ma      = aq(_fig_ma_breadth(history))
    fig_div     = aq(_fig_divergence(history))
    fig_thrust  = aq(_fig_thrust(history, etf_label=etf_label))
    fig_rrg     = aq(_fig_rrg(history))
    fig_score   = aq(_fig_scorecard(history))
    fig_regime  = aq(_fig_breadth_regime(history, etf_label=etf_label))
    fig_zscore  = aq(_fig_breadth_zscore(history, etf_label=etf_label))

    config = dict(responsive=True, displaylogo=False,
                  modeBarButtonsToRemove=["lasso2d", "select2d"])

    def to_div(fig, div_id):
        return pio.to_html(fig, full_html=False, include_plotlyjs=False,
                           div_id=div_id, config=config)

    divs = {
        "ad":     to_div(fig_ad,      "chart-ad"),
        "nh":     to_div(fig_nh,      "chart-nh"),
        "decad":  to_div(fig_dec_ad,  "chart-dec-ad"),
        "decret": to_div(fig_dec_ret, "chart-dec-ret"),
        "ratio":  to_div(fig_ratio,   "chart-ratio"),
        "sect":   to_div(fig_sect,    "chart-sect"),
        "attr":   to_div(fig_attr,    "chart-attr"),
        "ma":     to_div(fig_ma,      "chart-ma"),
        "div":    to_div(fig_div,     "chart-div"),
        "thrust": to_div(fig_thrust,  "chart-thrust"),
        "rrg":    to_div(fig_rrg,     "chart-rrg"),
        "score":  to_div(fig_score,   "chart-score"),
        "regime": to_div(fig_regime,  "chart-regime"),
        "zscore": to_div(fig_zscore,  "chart-zscore"),
    }

    stats_html   = _stats_html_aq(history, ret_df, top_label=_top_label, bot_label=_bot_label)
    updated      = _fmt_date(pd.Timestamp.now())
    mkt_date     = _fmt_date(history.index[-1])
    suffix       = f" — from {_fmt_date(pd.Timestamp(zoom_start))}" if zoom_start else ""
    _footer_data = {
        "SPY":  "SSGA SPY Holdings + yfinance",
        "QQQ":  "Invesco QQQ Holdings (Wikipedia/yfinance)",
        "MTUM": "iShares MTUM Holdings (StockAnalysis/yfinance)",
    }.get(etf_label.upper(), etf_label + " Holdings (StockAnalysis/yfinance)")

    # ── Page navigation bar ───────────────────────────────────────────────────
    _active_etf    = etf_label.upper()
    _active_period = page_label or ("Full History" if not zoom_start else "")
    nav_html = _build_nav_html(_active_etf, _active_period)

    # Tab definitions: (id, label)
    tabs = [
        ("ad",     "A/D Lines"),
        ("nh",     "NH / NL"),
        ("decad",  "Decile A/D"),
        ("decret", "Decile Returns"),
        ("ratio",  f"{_top_label} vs {_n_bot}"),
        ("sect",   "Sectors"),
        ("attr",   "Attribution"),
        ("ma",     "MA Breadth"),
        ("div",    "Divergence"),
        ("thrust", "Thrust"),
        ("rrg",    "RRG"),
        ("score",  "Scorecard"),
        ("regime", "Regime Map"),
        ("zscore", "Z-Score"),
    ]

    tabs_html = "\n".join(
        f'  <button class="aq-tab{"  aq-tab-active" if i == 0 else ""}" '
        f'onclick="show(\'{tid}\',this)">{label}</button>'
        for i, (tid, label) in enumerate(tabs)
    )

    sections_html = "\n".join(
        f'<div id="sec-{tid}" class="aq-section{"  aq-section-active" if i == 0 else ""}">'
        f'<div class="aq-chart-wrap">{divs[tid]}</div></div>'
        for i, (tid, _) in enumerate(tabs)
    )

    # AQ_TEAL  = #1B7A6E   AQ_ORANGE = #D4580A   AQ_GOLD = #E8A838
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Alpha Query — {etf_label} {_ETF_MKT_NAME.get(etf_label.upper(), etf_label)} Weighted Breadth{suffix}</title>
<link href="https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap" rel="stylesheet">
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#FFFDF0;color:#2C1A0A;font-family:Inter,-apple-system,BlinkMacSystemFont,sans-serif;font-size:14px;display:flex;flex-direction:column;min-height:100vh}}

/* ── header ── */
.aq-header{{background:#1B7A6E;position:relative;overflow:hidden}}
.aq-header::before,.aq-header::after{{
  content:'';position:absolute;top:50%;transform:translateY(-50%);
  width:160px;height:160px;border-radius:50%;pointer-events:none;
  box-shadow:0 0 0 12px rgba(255,255,255,.06),0 0 0 24px rgba(255,255,255,.04),
             0 0 0 36px rgba(255,255,255,.03),0 0 0 50px rgba(255,255,255,.02)}}
.aq-header::before{{left:-50px}}
.aq-header::after{{right:-50px}}
.aq-header-inner{{padding:18px 28px 14px;position:relative;z-index:1;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}}
.aq-logo{{font-family:'Oswald',sans-serif;font-size:30px;color:#fff;font-weight:700;line-height:1;text-transform:uppercase;letter-spacing:2px}}
.aq-header-right{{text-align:right}}
.aq-title{{font-size:15px;font-weight:600;color:rgba(255,255,255,.92);letter-spacing:-.2px}}
.aq-sub{{font-size:11.5px;color:rgba(255,255,255,.65);margin-top:3px}}
.aq-stripe-orange{{height:4px;background:#D4580A}}
.aq-stripe-gold{{height:3px;background:#E8A838}}

/* ── page nav bar ── */
.aq-nav{{background:#F0E8D0;padding:7px 22px;display:flex;flex-wrap:wrap;align-items:center;
  gap:6px;border-bottom:1px solid #D4B896}}
.aq-nav-label{{font-size:11px;font-weight:600;color:#7A5F45;margin-right:4px;text-transform:uppercase;letter-spacing:.4px}}
.aq-nav-etf{{font-size:12px;font-weight:800;color:#7A5F45;margin-right:5px;letter-spacing:.5px}}
.aq-nav-etf-active{{font-size:12px;font-weight:800;color:#1B7A6E;margin-right:5px;letter-spacing:.5px}}
.aq-nav-sep{{color:#C8A878;margin:0 10px;font-size:14px}}
.aq-nav-link{{font-size:12px;font-weight:600;color:#2C1A0A;text-decoration:none;
  padding:4px 14px;border-radius:20px;background:#FFFDF0;border:1px solid #C8A878;
  margin-right:4px;transition:background .15s,color .15s,border-color .15s}}
.aq-nav-link:hover{{background:#1B7A6E;color:#fff;border-color:#1B7A6E}}
.aq-nav-active{{background:#1B7A6E !important;color:#fff !important;border-color:#1B7A6E !important}}
.aq-nav-live{{border-color:#3fb950 !important;color:#1E7B3F !important}}
.aq-nav-live:hover,.aq-nav-active.aq-nav-live{{background:#1E7B3F !important;color:#fff !important;border-color:#1E7B3F !important}}

/* ── stats bar ── */
.aq-stats{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-bottom:3px solid #E8A838}}
.aq-stat-card{{flex:1;min-width:130px;background:#fff;padding:13px 17px}}
.aq-stat-label{{font-size:10px;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px}}
.aq-stat-value{{font-size:21px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10.5px;color:#7A5F45;margin-top:3px}}
.aq-pos{{color:#1E7B3F}}.aq-neg{{color:#B82020}}
.aq-sep{{color:#7A5F45;margin:0 4px}}

/* ── tabs ── */
.aq-tabs{{display:flex;flex-wrap:wrap;background:#fff;
  border-bottom:2px solid #E8D5B0;padding:0 16px;gap:0}}
.aq-tab{{padding:10px 15px;cursor:pointer;border:none;background:none;
  color:#7A5F45;font-size:12.5px;border-bottom:3px solid transparent;
  transition:.15s;white-space:nowrap}}
.aq-tab:hover{{color:#1B7A6E}}
.aq-tab-active{{color:#1B7A6E!important;border-bottom-color:#1B7A6E!important;font-weight:600}}

/* ── sections & charts ── */
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:16px 20px;background:#FFFDF0}}
.aq-section-active{{position:static;visibility:visible}}
.aq-chart-wrap{{background:#fff;border-radius:8px;border:1px solid #E8D5B0;
  overflow:hidden;margin-bottom:16px;
  box-shadow:0 1px 5px rgba(44,26,10,.07)}}

/* ── footer ── */
.aq-footer{{background:#D4580A;color:#fff;text-align:center;padding:11px 20px;font-size:11px;order:99;margin-top:auto}}
.modebar-btn path{{fill:#A98A5F!important}}.modebar-btn.active path,.modebar-btn:hover path{{fill:#1B7A6E!important}}
.aq-footer a{{color:rgba(255,255,255,.8)}}

@media(max-width:640px){{
  .aq-logo{{font-size:26px}}
  .aq-stat-card{{min-width:45%}}
  .aq-tab{{padding:8px 10px;font-size:11.5px}}
}}
</style>
</head>
<body>

<header class="aq-header">
  <div class="aq-header-inner">
    <span class="aq-logo">Alpha Query</span>
    <div class="aq-header-right">
      <div class="aq-title">{etf_label} {_ETF_MKT_NAME.get(etf_label.upper(), etf_label)} Weighted Breadth Dashboard{suffix}</div>
      <div class="aq-sub">Market data through {mkt_date} &nbsp;·&nbsp; Updated {updated}</div>
    </div>
  </div>
</header>
<div class="aq-stripe-orange"></div>
<div class="aq-stripe-gold"></div>

{nav_html}

<footer class="aq-footer">
  Alpha Query &nbsp;·&nbsp; For Professional Distribution &nbsp;·&nbsp; Confidential &nbsp;·&nbsp;
  Data: {_footer_data}
</footer>

{stats_html}

<nav class="aq-tabs">
{tabs_html}
</nav>

{sections_html}

<script>
function show(id, btn) {{
  document.querySelectorAll('.aq-section').forEach(s => s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b => b.classList.remove('aq-tab-active'));
  document.getElementById('sec-' + id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize'));
}}
</script>
</body>
</html>"""

    out.write_text(html, encoding="utf-8")
    print(f"  Saved: {out}")
    return out
