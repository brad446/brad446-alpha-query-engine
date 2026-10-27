"""risk_report_pdf.py -> reports/TEF_Risk_Report_<asof>.pdf - the Risk Briefing as a delivery document (Brad 2026-10-17: "build the full
detailed Risk Report that entails all of this, our fund idea etc into a downloadable format along with charts and performances for the user").

Same numbers as the terminal Risk Briefing: web/data/risk_model.json (risk_model.py), web/data/risk_brief.json (risk_brief.py),
backtest/pm_backtest.json (pm_backtest.py), backtest/fut_margin_ibkr.json (fut_margin_probe.py), web/data/pm_margin.json (pm_margin.py).
Written in Kenneth Grant's Trading Risk framework (our adaptation, never presented as his words). The sizing / leverage policy is
labelled PROPOSED until Brad signs it off (POLICY_STATUS below). Charts: matplotlib; layout: reportlab platypus; fonts: DejaVu (full glyphs).
   python risk_report_pdf.py
"""
import io, json
from datetime import date
from pathlib import Path
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mt
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (BaseDocTemplate, Frame, Image, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
                                Spacer, Table, TableStyle)

BASE = Path(__file__).resolve().parent; W = BASE / "web/data"; OUTD = BASE / "reports"; OUTD.mkdir(exist_ok=True)
NAV = 1_250_000
POLICY_STATUS = "adopted October 17, 2026"             # Brad 2026-10-17: TEF proposals + the house band adopted
LEV_STATUS = "activates when the Portfolio Margin account is live and verified"
FD = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
for nm, fn in (("DV", "DejaVuSans.ttf"), ("DVB", "DejaVuSans-Bold.ttf"), ("DVI", "DejaVuSans-Oblique.ttf"), ("DVS", "DejaVuSerif.ttf"), ("DVSB", "DejaVuSerif-Bold.ttf")):
    pdfmetrics.registerFont(TTFont(nm, str(FD / fn)))
from reportlab.lib.fonts import addMapping
addMapping("DV", 0, 0, "DV"); addMapping("DV", 1, 0, "DVB"); addMapping("DV", 0, 1, "DVI"); addMapping("DV", 1, 1, "DVB")

INK, MUTE, RULE, PAPER = "#18222f", "#5b6675", "#d5dbe2", "#f4f6f8"
TEAL, GOLD, RED, GREEN, SLATE, PLUM = "#1f6f86", "#b07d2b", "#b0473c", "#2e7d4f", "#8a95a3", "#6b4f8f"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8.5, "axes.edgecolor": RULE, "axes.labelcolor": MUTE, "xtick.color": MUTE,
                     "ytick.color": MUTE, "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.color": "#e9edf1",
                     "grid.linewidth": .7, "axes.titleweight": "bold", "axes.titlesize": 9.5, "axes.titlecolor": INK, "legend.frameon": False})

# ───────────────────────── data ─────────────────────────
rm = json.loads((W / "risk_model.json").read_text(encoding="utf-8"))
rb = json.loads((W / "risk_brief.json").read_text(encoding="utf-8"))
bt = json.loads((BASE / "backtest/pm_backtest.json").read_text(encoding="utf-8"))
pmm = json.loads((W / "pm_margin.json").read_text(encoding="utf-8"))
try: fmi = json.loads((BASE / "backtest/fut_margin_ibkr.json").read_text(encoding="utf-8"))
except Exception: fmi = {}
S = {s["name"]: s for s in bt["summary"]}
dd_days = bt["desk_days"]; DX = pd.to_datetime([o["d"] for o in dd_days]); DE = pd.Series([o["E"] for o in dd_days], index=DX)
ASOF = bt["window"][1]; START = bt["window"][0]
spy = yf.download("SPY", start=START, end=str(pd.Timestamp(ASOF) + pd.Timedelta(days=1))[:10], auto_adjust=True, progress=False)["Close"]
spy = (spy.iloc[:, 0] if hasattr(spy, "columns") else spy).reindex(DX, method="ffill")
spy_eq = NAV * spy / spy.iloc[0] * (DE.iloc[0] / NAV)
mon = DE.groupby(DE.index.to_period("M")).last(); mon_start = pd.concat([pd.Series([NAV]), mon.iloc[:-1]]).values
monthly = pd.DataFrame({"end": mon.values, "start": mon_start}, index=[str(p) for p in mon.index]); monthly["pnl"] = monthly["end"] - monthly["start"]; monthly["ret"] = monthly["pnl"] / monthly["start"] * 100
spy_m = spy.groupby(spy.index.to_period("M")).last(); spy_m_ret = (spy_m / pd.concat([pd.Series([spy.iloc[0]]), spy_m.iloc[:-1]]).values - 1) * 100
uw = (DE / DE.cummax() - 1) * 100
rm_pos = json.loads((W / "pnl_history.json").read_text(encoding="utf-8"))["trades"]
P, D, T, C, X = rm["perf"], rm["dd"], rm["trades"], rm["completed"], rm["exp_"]
st, do, ho, co, ca, km = rb["sizes"]["stock"], rb["sizes"]["debit_option"], rb["holding"], rb["concentration"], rb["capital"], rb["kelly_map"]
desk, desk_f, b50, b75, b100 = S["Desk as booked (no financing)"], S["Desk as booked + IBKR financing"], S["PM 50% of equity"], S["PM 75% of equity"], S["PM 100% of equity"]
b75l, b100l = S.get("PM 75% + drawdown brake"), S.get("PM 100% + drawdown brake")
LEV = b50["k"]
def m(v, d=0): return ("+" if v > 0 else "−" if v < 0 else "") + "$" + f"{abs(v):,.{d}f}"
def mk(v): return ("+" if v > 0 else "−" if v < 0 else "") + (f"${abs(v)/1e6:.2f}M" if abs(v) >= 1e6 else f"${abs(v)/1e3:,.0f}k")
def pc(v, d=1): return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v):.{d}f}%"

# ───────────────────────── charts ─────────────────────────
def fig_img(fig, w=7.0):
    buf = io.BytesIO(); fig.savefig(buf, format="png", dpi=200, bbox_inches="tight"); plt.close(fig); buf.seek(0)
    im = Image(buf); r = im.imageHeight / im.imageWidth; im.drawWidth = w * inch; im.drawHeight = w * inch * r; return im
money_fmt = mt.FuncFormatter(lambda v, _: (f"${v/1e6:.2f}M" if abs(v) >= 1e6 else f"${v/1e3:.0f}k"))
def ch_equity():
    f, ax = plt.subplots(figsize=(7.2, 2.7))
    ax.fill_between(DX, NAV, DE, color=TEAL, alpha=.10); ax.plot(DX, DE, color=TEAL, lw=1.9, label="TEF desk book (model ledger)")
    ax.plot(DX, spy_eq, color=SLATE, lw=1.2, ls="--", label="SPY, same $1.25M start")
    ax.axhline(NAV, color=RULE, lw=1); ax.yaxis.set_major_formatter(money_fmt); ax.set_title("Equity at each session's close · $1.25M start")
    ax.legend(loc="upper left"); ax.annotate(mk(DE.iloc[-1] - NAV), (DX[-1], DE.iloc[-1]), xytext=(-4, 6), textcoords="offset points", ha="right", color=TEAL, fontweight="bold")
    return fig_img(f)
def ch_underwater():
    f, ax = plt.subplots(figsize=(7.2, 1.5)); ax.fill_between(DX, uw, 0, color=RED, alpha=.25); ax.plot(DX, uw, color=RED, lw=1)
    ax.set_title("Drawdown from the equity peak, daily closes (%)"); ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:.1f}%")); return fig_img(f)
def ch_monthly():
    f, ax = plt.subplots(figsize=(3.4, 2.2)); x = range(len(monthly)); w = .38
    ax.bar([i - w / 2 for i in x], monthly["ret"], w, color=TEAL, label="TEF"); ax.bar([i + w / 2 for i in x], spy_m_ret.values, w, color=SLATE, label="SPY")
    ax.set_xticks(list(x)); ax.set_xticklabels([pd.Period(i).strftime("%b") + ("*" if i == monthly.index[-1] else "") for i in monthly.index]); ax.axhline(0, color=INK, lw=.6)
    ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:.0f}%")); ax.set_title("Monthly return"); ax.legend(); return fig_img(f, 3.35)
def ch_strat():
    rows = sorted(T["strat"], key=lambda r: r["total"]); f, ax = plt.subplots(figsize=(3.4, 2.2))
    ax.barh([r["s"] for r in rows], [r["total"] for r in rows], color=[TEAL if r["total"] >= 0 else RED for r in rows]); ax.xaxis.set_major_formatter(money_fmt)
    ax.set_title("Realized P&L by strategy (all fills)"); ax.tick_params(axis="y", labelsize=7.5); return fig_img(f, 3.35)
def ch_sizes():
    rows = [r for r in st["rows"] if r["n"]]; f, ax = plt.subplots(figsize=(3.4, 2.3)); x = range(len(rows)); w = .38
    ax.bar([i - w / 2 for i in x], [r["pnl"] for r in rows], w, color=TEAL, label="as sized"); ax.bar([i + w / 2 for i in x], [r["pnl_equal"] for r in rows], w, color=GOLD, label="at one equal size")
    ax.set_xticks(list(x)); ax.set_xticklabels([f'{r["band"]}\n(n={r["n"]})' for r in rows], fontsize=7.2); ax.axhline(0, color=INK, lw=.6); ax.yaxis.set_major_formatter(money_fmt)
    ax.set_title("Stocks: P&L by opening size (% NAV)"); ax.legend(fontsize=7); return fig_img(f, 3.35)
def ch_kelly():
    rows = [r for r in km["rows"] if r["scored"]]; f, ax = plt.subplots(figsize=(3.4, 2.3))
    ax.bar(range(len(rows)), [r["ret5"] for r in rows], color=[TEAL if r["ret5"] >= 0 else RED for r in rows])
    ax.set_xticks(range(len(rows))); ax.set_xticklabels([f'{r["band"].replace(" (no edge)", "")}\n(n={r["scored"]})' for r in rows], fontsize=7)
    ax.axhline(0, color=INK, lw=.6); ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:.1f}%")); ax.set_title("Logged ideas: 5-day return by claimed Kelly"); return fig_img(f, 3.35)
CV = bt["curves"]
def ch_pm():
    f, ax = plt.subplots(figsize=(7.2, 2.9))
    ax.plot(DX, [e - NAV for _, e in CV["desk"]], color=SLATE, lw=1.4, ls="--", label="Desk as booked (1x)")
    for k, c, lbl in (("pm50", TEAL, f"50% margin ceiling ({b50['k']:.2f}x)"), ("pm75", GOLD, f"75% ({b75['k']:.2f}x)"), ("pm100", RED, f"100% ({b100['k']:.2f}x)")):
        ax.plot(DX, [r[1] - NAV for r in CV[k]], color=c, lw=1.8, label=lbl)
    if "pm100_lad" in CV: ax.plot(DX, [r[1] - NAV for r in CV["pm100_lad"]], color=PLUM, lw=1.3, ls=":", label="100% + drawdown brake")
    ax.yaxis.set_major_formatter(money_fmt); ax.set_title("Portfolio Margin replay · cumulative P&L, sizes compounding"); ax.legend(loc="upper left", fontsize=7.5); return fig_img(f)
def ch_util():
    f, ax = plt.subplots(figsize=(7.2, 2.1))
    ax.plot(DX, [o["util"] * 100 for o in dd_days], color=SLATE, lw=1.2, ls="--", label="Desk (1x)")
    for k, c in (("pm50", TEAL), ("pm75", GOLD), ("pm100", RED)): ax.plot(DX, [r[2] for r in CV[k]], color=c, lw=1.5, label=k.replace("pm", "") + "%")
    ax.axhline(50, color=TEAL, lw=.8, ls=":"); ax.axhline(65, color=RED, lw=.8, ls=":"); ax.text(DX[1], 52, "amber 50%", color=TEAL, fontsize=7); ax.text(DX[1], 67, "red 65%", color=RED, fontsize=7)
    ax.yaxis.set_major_formatter(mt.FuncFormatter(lambda v, _: f"{v:.0f}%")); ax.set_title("Margin used · PM maintenance as % of equity"); ax.legend(ncol=4, fontsize=7, loc="upper left"); return fig_img(f)
def ch_brake():
    rows = [("75%", b75, b75l), ("100%", b100, b100l)]; f, axs = plt.subplots(1, 2, figsize=(7.2, 1.9))
    for ax, key, ttl in ((axs[0], "peak_util_pct", "Peak margin used (% equity)"), (axs[1], "max_dd_pct", "Max drawdown, closes (%)")):
        xs = range(len(rows)); ax.bar([i - .2 for i in xs], [abs(r[1][key]) for r in rows], .38, color=RED, label="no brake")
        ax.bar([i + .2 for i in xs], [abs(r[2][key]) for r in rows], .38, color=PLUM, label="with brake"); ax.set_xticks(list(xs)); ax.set_xticklabels([r[0] + " ceiling" for r in rows]); ax.set_title(ttl); ax.legend(fontsize=7)
    return fig_img(f)
def ch_fsens():
    fs = {(r["scale"], r["target"]): r for r in bt.get("fut_sens", [])}
    lab = ["as modelled", "half", "zero"]; v50 = [b50["k"], fs.get((0.5, 0.5), {}).get("k"), fs.get((0.0, 0.5), {}).get("k")]; v100 = [b100["k"], fs.get((0.5, 1.0), {}).get("k"), fs.get((0.0, 1.0), {}).get("k")]
    f, ax = plt.subplots(figsize=(3.4, 2.1)); xs = range(3)
    ax.bar([i - .2 for i in xs], v50, .38, color=TEAL, label="50% ceiling"); ax.bar([i + .2 for i in xs], v100, .38, color=RED, label="100% ceiling")
    ax.set_xticks(list(xs)); ax.set_xticklabels(lab); ax.set_title("Size multiplier vs futures margin"); ax.legend(fontsize=7)
    for i, (a, b) in enumerate(zip(v50, v100)): ax.text(i - .2, a + .05, f"{a:.2f}", ha="center", fontsize=7); ax.text(i + .2, b + .05, f"{b:.2f}", ha="center", fontsize=7)
    return fig_img(f, 3.35)

# ───────────────────────── document ─────────────────────────
ss = {"h1": ParagraphStyle("h1", fontName="DVSB", fontSize=17, leading=21, textColor=colors.HexColor(INK), spaceBefore=2, spaceAfter=8),
      "h2": ParagraphStyle("h2", fontName="DVSB", fontSize=11.5, leading=15, textColor=colors.HexColor(INK), spaceBefore=10, spaceAfter=4),
      "kick": ParagraphStyle("kick", fontName="DVB", fontSize=7.5, leading=10, textColor=colors.HexColor(TEAL), spaceAfter=2),
      "b": ParagraphStyle("b", fontName="DV", fontSize=9.2, leading=13.4, textColor=colors.HexColor(INK), spaceAfter=5),
      "s": ParagraphStyle("s", fontName="DV", fontSize=7.6, leading=10.4, textColor=colors.HexColor(MUTE), spaceAfter=4),
      "li": ParagraphStyle("li", fontName="DV", fontSize=9.2, leading=13.2, textColor=colors.HexColor(INK), leftIndent=12, bulletIndent=2, spaceAfter=3),
      "cell": ParagraphStyle("cell", fontName="DV", fontSize=7.8, leading=10, textColor=colors.HexColor(INK)),
      "cellb": ParagraphStyle("cellb", fontName="DVB", fontSize=7.8, leading=10, textColor=colors.HexColor(INK)),
      "call": ParagraphStyle("call", fontName="DVS", fontSize=10.5, leading=15, textColor=colors.HexColor(INK), leftIndent=10, borderPadding=(6, 8, 6, 8),
                             backColor=colors.HexColor(PAPER), spaceBefore=4, spaceAfter=8)}
Pp = lambda t, s="b": Paragraph(t, ss[s])
def bullets(items): return [Paragraph(t, ss["li"], bulletText="•") for t in items]
def table(rows, widths, head=True, align_right_from=1, zebra=True):
    esc_ = lambda x: str(x).replace("&", "&amp;") if "<" not in str(x) else str(x)
    data = [[(Paragraph(esc_(c), ss["cellb" if (head and i == 0) else "cell"]) if not isinstance(c, Paragraph) else c) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=[w * inch for w in widths], repeatRows=1 if head else 0)
    sty = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
           ("LINEBELOW", (0, 0), (-1, 0), .8, colors.HexColor(INK)) if head else ("LINEBELOW", (0, 0), (-1, 0), 0, colors.white),
           ("LINEBELOW", (0, -1), (-1, -1), .5, colors.HexColor(RULE))]
    if zebra: sty += [("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f7f9fa")) for i in range(2 if head else 1, len(rows), 2)]
    t.setStyle(TableStyle(sty)); return t
def kpis(items):
    lab = ParagraphStyle("kl", fontName="DVB", fontSize=6.8, leading=9, textColor=colors.HexColor(MUTE))
    sub = ParagraphStyle("ks", fontName="DV", fontSize=6.8, leading=9, textColor=colors.HexColor(MUTE))
    cells = [[[Paragraph(a.upper(), lab), Paragraph(f'<font color="{c}">{b}</font>', ParagraphStyle("kv", fontName="DVSB", fontSize=16, leading=20)), Paragraph(d, sub)]
              for a, b, d, c in items]]
    t = Table(cells, colWidths=[7.0 / len(items) * inch] * len(items))
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PAPER)), ("LINEAFTER", (0, 0), (-2, 0), .6, colors.white),
                           ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    return t

def on_page(c, doc):
    c.saveState(); c.setFont("DV", 7); c.setFillColor(colors.HexColor(MUTE))
    c.drawString(.75 * inch, .5 * inch, f"Traveler's Exhaustion Fund · Risk Report · data through {ASOF} · Confidential · model ledger and simulation, see Important Information")
    c.setFont("DVB", 7.5); c.drawRightString(7.75 * inch, .5 * inch, f"{doc.page}"); c.setStrokeColor(colors.HexColor(RULE)); c.setLineWidth(.5); c.line(.75 * inch, .65 * inch, 7.75 * inch, .65 * inch)
    c.restoreState()
def on_cover(c, doc):
    c.saveState(); c.setFillColor(colors.HexColor(INK)); c.rect(0, 0, 8.5 * inch, 11 * inch, fill=1, stroke=0)
    c.setFillColor(colors.HexColor(TEAL)); c.rect(0, 7.1 * inch, 8.5 * inch, .06 * inch, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#9fb3c4")); c.setFont("DVB", 9); c.drawString(.9 * inch, 9.6 * inch, "ALPHAQUERY INTELLIGENCE")
    c.setFillColor(colors.white); c.setFont("DVSB", 30); c.drawString(.9 * inch, 8.55 * inch, "Traveler's Exhaustion Fund")
    c.setFont("DVS", 21); c.drawString(.9 * inch, 8.05 * inch, "Risk Report")
    c.setFont("DV", 11); c.setFillColor(colors.HexColor("#c9d6e2"))
    c.drawString(.9 * inch, 7.45 * inch, "Sizing, leverage and drawdown control under IBKR Portfolio Margin")
    c.setFont("DV", 9.5); y = 6.5 * inch
    for ln in (f"Track record: {START} to {ASOF} (model ledger, $1.25M base)", f"Portfolio Margin replay of every trade at 50 / 75 / 100% of capacity",
               f"Risk framework built on Kenneth Grant's Trading Risk; sizing policy {POLICY_STATUS}"):
        c.drawString(.9 * inch, y, ln); y -= .26 * inch
    c.setFillColor(colors.HexColor("#9fb3c4")); c.setFont("DV", 7.5)
    c.drawString(.9 * inch, 1.15 * inch, f"Prepared {date.today():%B %d, %Y}. CONFIDENTIAL - for discussion only; not an offer to sell or a solicitation of an offer to buy any interest.")
    c.drawString(.9 * inch, .95 * inch, "Performance shown is from a model ledger and a hypothetical simulation, not audited broker results. Read Important Information (last page).")
    c.restoreState()

doc = BaseDocTemplate(str(OUTD / f"TEF_Risk_Report_{ASOF}.pdf"), pagesize=letter, leftMargin=.75 * inch, rightMargin=.75 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch,
                      title="Traveler's Exhaustion Fund - Risk Report", author="AlphaQuery Intelligence", subject=f"Risk report, data through {ASOF}")
fr = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=on_cover), PageTemplate("body", [fr], onPage=on_page)])
E = [NextPageTemplate("body"), PageBreak()]

# 1. executive summary
E += [Pp("EXECUTIVE SUMMARY", "kick"), Pp("A small edge, many times, survived", "h1"),
      kpis([("Return", pc(desk["ret_pct"]), f"{START[5:]} → {ASOF[5:]} at 1x", TEAL), ("Max drawdown", f"{D['max_pct']:.1f}%", f"intraday · {abs(desk['max_dd_pct']):.1f}% on closes", RED),
            ("Sharpe (ann.)", f"{P['sharpe']:.1f}", f"band {P['sharpe_lo']:.1f}–{P['sharpe_hi']:.1f} (short sample)", INK), ("Margin used", f"{ca['avg_util']}%", f"of equity on average · peak {ca['peak_util']}%", GOLD)]),
      Spacer(1, 10),
      Pp(f"The Traveler's Exhaustion Fund (TEF) trades behavioural exhaustion: the moment a crowd has over-extended a price, a spread or a cross-asset "
         f"relationship and has run out of buyers or sellers. Every trade is tested against its own history before entry, sized by measured edge rather than conviction, "
         f"and carries its exit before it is opened. From {START} to {ASOF} the model book made <b>{m(desk['pnl'])} ({pc(desk['ret_pct'])})</b> on a $1.25M base, "
         f"with a {D['max_pct']:.1f}% intraday drawdown and a correlation of {X['corr']:.2f} to the S&amp;P 500. Modelled IBKR interest on cash balances would have added a further {m(-desk_f['financing'])} "
         f"(the book held net cash most days)."),
      Pp("This report asks the question Kenneth Grant puts at the centre of trading risk: <i>are we being paid for the risk we take, and are we taking enough of it?</i> Three findings follow:"),
      *bullets([f"<b>The book uses little of its capacity.</b> Under IBKR Portfolio Margin it posted {ca['avg_util']}% of equity on average and {ca['peak_util']}% at its peak; "
                f"{ca['ret_on_margin']}% return on the margin actually used.",
                f"<b>Leverage would have scaled the result, within limits.</b> Replaying every trade at {LEV:.2f}x - the size at which the worst day's margin equals half of equity - "
                f"returns <b>{pc(b50['ret_pct'], 0)}</b> with a {abs(b50['max_dd_pct']):.1f}% close-to-close drawdown. Full capacity ({b100['k']:.2f}x) would have returned {pc(b100['ret_pct'], 0)} but left zero cushion on one day.",
                f"<b>Position size has not yet carried information.</b> Larger stock positions did not earn more; one equal size would have made {m(st['equal'])} against {m(st['actual'])} as sized. "
                f"The policy therefore narrows the size band and lets leverage, not concentration, do the work."]),
      Pp(f"<b>Operating policy.</b> Kelly-gated sizes of 2 / 4 / 6% (cap 7%) at 1x, {POLICY_STATUS}. On top of it, a Portfolio Margin dial of about {LEV:.1f}, "
         f"a 50% margin ceiling and a drawdown brake that shrinks new risk from −3% and only restores it at a new equity high: {LEV_STATUS}.", "call"),
      Pp("Results at a glance", "h2"),
      table([["", "Size", "Return", "Max DD (closes)", "Peak margin"]] + [[a, f'{v["k"]:.2f}x', pc(v["ret_pct"]), pc(v["max_dd_pct"]), f'{v["peak_util_pct"]:.0f}%'] for a, v in
             (("Model ledger as booked", desk), ("Replay · 50% margin ceiling", b50), ("Replay · 75%", b75), ("Replay · 100% (full capacity)", b100))], [2.6, 1.0, 1.1, 1.3, 1.0]),
      Pp("Replay rows are hypothetical: the same trades at larger size under assumed Portfolio Margin rules, including modelled IBKR interest. Close-to-close drawdowns; see section 4 for intraday.", "s")]

# 2. the fund idea
E += [PageBreak(), Pp("1 · THE FUND", "kick"), Pp("What the Traveler's Exhaustion Fund does", "h1"),
      Pp("TEF does not forecast destinations. It harvests the exhaustion of a move: the point at which participants have stretched a price beyond what its own history says "
         "usually holds, and the unwind becomes a probability rather than an opinion. <i>We do not take directional risk; we take behavioural risk - and behavioural risk has a known distribution.</i>"),
      Pp("Four behavioural anchors", "h2"),
      table([["Anchor", "What we look for", "Typical horizon"],
             ["Ratio-spread dislocation", "Relative value more than 2σ between correlated assets, where the history resolves", "5–40 sessions"],
             ["Directional exhaustion", "Over-bought / over-sold at an inflection: stretched far from a key moving average", "1 day – 1 week+"],
             ["Cross-asset stress transmission", "A shock in one market over-extends a secondary one (commodity → sector → FX)", "1–3 sessions"],
             ["Behavioural anchoring", "A narrative breaks and positioning unwinds sharply and measurably", "days"]], [1.8, 3.9, 1.3]),
      Pp("Three layers, one discipline", "h2"),
      table([["Layer", "Trade", "Entry condition", "Original NAV band"],
             ["L1 Ratio-spread exhaustion", "Pairs and spreads, defined-risk options or futures", "> 2σ from the rolling mean and historical resolution > 65%", "1–3%"],
             ["L2 Directional exhaustion", "Single asset at an exhaustion point", "Probability confirmed, minimum documented edge", "2–4%"],
             ["L3 Cross-asset stress", "Event-driven, secondary asset", "Highest edge, lowest frequency", "1–2%"]], [1.75, 1.95, 2.45, .85]),
      Spacer(1, 6), Pp("The probability-first protocol (every trade, no exceptions)", "h2"),
      *bullets(["<b>Observe</b> a stress signal in any asset class.", "<b>Query the history:</b> resolution rate, horizon and false-signal rate over every comparable episode, weighted toward recent regimes.",
                "<b>Pass the truth test:</b> the setup must beat the instrument's own base rate by at least 5 points with p &lt; 0.10. An idea that fails gets no size.",
                "<b>Size by the edge,</b> not by conviction or narrative (house Kelly and Brier rules, averaged).",
                "<b>Set the exit before the entry:</b> a 20/30/30/20 take-profit ladder, a hard stop at the trade's own invalidation level, and a time stop - an exhaustion trade has a known expiry."]),
      Pp("TEF is explicitly not a macro fund, a momentum fund, a fundamental long/short or a high-frequency strategy.", "s")]

# 3. track record
best = ", ".join(f"{a} {m(b)}" for a, b in co["best"][:3])
E += [PageBreak(), Pp("2 · TRACK RECORD", "kick"), Pp(f"Model ledger, {START} to {ASOF}", "h1"), ch_equity(), ch_underwater(),
      Pp(f"Every fill is booked at a real print or the IBKR mid at decision time on a $1.25M base; the curve marks open positions at each close. "
         f"Close-to-close drawdown was {abs(desk['max_dd_pct']):.1f}%; on sustained intraday marks it reached <b>{D['max_pct']:.1f}% ({m(-D['max'])}, {D['peak_t'][:10]} → {D['trough_t'][:10]})</b>, "
         "which is the figure to plan around.", "s"),
      Table([[ch_monthly(), ch_strat()]], colWidths=[3.5 * inch, 3.5 * inch], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]),
      Pp("* October through the 16th.", "s"),
      KeepTogether(table([["Month", "P&L", "Return", "SPY"]] + [[pd.Period(i).strftime("%B %Y"), m(r["pnl"]), pc(r["ret"]), pc(s)] for (i, r), s in zip(monthly.iterrows(), spy_m_ret.values)]
            + [["Total", m(desk["pnl"]), pc(desk["ret_pct"]), pc((spy.iloc[-1] / spy.iloc[0] - 1) * 100)]], [2.2, 1.6, 1.6, 1.6]))]
E += [Pp("Risk-adjusted performance", "h2"),
      table([["Measure", "Reading", "How to read it"],
             ["Sharpe ratio (annualised)", f"{P['sharpe']:.2f}  (±1 s.e. {P['sharpe_lo']:.1f}–{P['sharpe_hi']:.1f})", f"{P['days']} sessions: a short sample inflates it; read the band, not the point"],
             ["Sortino ratio", f"{P['sortino']:.1f}", "downside-only volatility"],
             ["Calmar ratio", f"{D['calmar']:.1f}", "annualised return / max intraday drawdown"],
             ["Up days", f"{P['up_days']}%", f"average up day {m(P['avg_up'])}, down day {m(P['avg_dn'])}"],
             ["Daily slugging ratio", f"{P['slug_d']:.2f}", "average up-day $ / average down-day $ (Grant)"],
             ["Completed trades", f"{C['n']}  ·  win {C['win']}%  ·  slugging {C['slug']:.2f}", f"expectancy {m(C['exp'])} per trade; best {m(C['big_win'])}, worst {m(C['big_loss'])}"],
             ["1-day VaR 95 / 99%", f"{X['hvar95_pct']:.2f}% / {X['hvar99_pct']:.2f}% of NAV", "historical, on the current book"],
             ["Correlation to SPY", f"{X['corr']:.2f}", "daily P&L vs S&P 500 moves: the return is not market beta"]], [1.9, 2.3, 2.8]),
      Spacer(1, 6), Pp("Where the money came from", "h2"),
      table([["Strategy", "Fills", "Win", "Slugging", "P&L"]] + [[r["s"], r["n"], f'{r["win"]}%', "∞" if r["slug"] is None else f'{r["slug"]:.2f}', m(r["total"])] for r in T["strat"]],
            [2.6, 1.0, 1.0, 1.1, 1.3]),
      Pp(f"Concentration (Grant: <i>how many trades does the year depend on?</i>): the top 10 of {co['n']} closed decisions made <b>{co['top10_share']}%</b> of realized P&amp;L ({best}); "
         f"the other {co['n'] - 10} netted {m(co['ex_top10'])}. The engine is breadth plus survival: many tested shots, held long enough for the rare large winner to pay for the rest. "
         f"Losers are cut faster than winners are held (median {ho['loss_med']:g} vs {ho['win_med']:g} sessions)."),
      Pp(f"Return on capital actually used: {m(ca['pnl'])} on an average ${ca['avg_maint']:,} of Portfolio Margin = <b>{ca['ret_on_margin']}%</b> in {ca['days']} sessions, "
         f"with {100 - ca['avg_util']:.0f}% of the account's margin capacity idle on an average day. That idle capacity is the subject of the rest of this report.")]

# 4. sizing
srows = [["Opening size", "Trades", "Win", "Mean return", "Median", "P&L as sized", "At equal size"]] + [
    [r["band"], r["n"], f'{r["win"]}%', pc(r["ret"], 2), pc(r["med_ret"], 2), m(r["pnl"]), m(r["pnl_equal"])] for r in st["rows"] if r["n"]]
E += [PageBreak(), Pp("3 · SIZING", "kick"), Pp("From Kelly to a position size", "h1"),
      Pp("Grant's first question about sizing is whether the size a trader chooses carries information. If larger positions earn more per dollar, the sizing rule is adding value; "
         "if they do not, every dollar of size dispersion is risk without reward. We tested it on the ledger."),
      Table([[ch_sizes(), ch_kelly()]], colWidths=[3.5 * inch, 3.5 * inch], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]),
      table(srows, [1.0, .7, .6, 1.0, .9, 1.4, 1.4]),
      Pp(f"Stocks, {st['n']} trades. The 40 positions opened above 7% of NAV (average {st['rows'][3]['avg_pct']}%) returned {pc(st['rows'][3]['ret'], 2)} on capital. "
         f"Debit options show no size skill either way ({m(do['actual'])} as sized vs {m(do['equal'])} equal). Logged ideas with the highest claimed Kelly (7%+) returned "
         f"{pc(km['rows'][5]['ret5'], 2)} over five days - the winner's curse: the most impressive statistics are the most over-fitted. "
         f"The idea sample is one week ({sum(r['scored'] for r in km['rows'])} scored outcomes) and will be re-read monthly.", "s"),
      Pp(f"The sizing ladder ({POLICY_STATUS})", "h2"),
      table([["Step", "Rule"],
             ["0 · Gate", "Passes the truth test (edge ≥ +5 pts over the base rate, p < 0.10) and the house Kelly/Brier Blend is above zero. Otherwise no trade."],
             ["1 · Minimum edge", "Blend below 1% → skip. Rounding a sub-1% Kelly up to a floor would bet two to four times the measured edge."],
             ["2 · Band", "Blend = average of quarter-Kelly and the Brier rule, each capped at 7.5%. Blend 1–3% → 2% probe · 3–5% → 4% standard · 5% and above → 6%; hard cap 7% (all at 1x, % of equity)."],
             ["3 · Leverage", f"× the Portfolio Margin dial (about {LEV:.1f} at a 50% margin ceiling; {LEV_STATUS}). Single stocks capped at 10% of equity levered; pairs, spreads and futures capped by margin."],
             ["4 · Brake", "New risk × 0.75 at −3% from the equity peak, × 0.5 at −5%, × 0.25 at −8%; full size only at a new high. TEF hard limits stay: −3% day = halt, −6% month = review."],
             ["5 · Exit", "Unchanged: 20/30/30/20 ladder, hard stop at the trade's own level, time stop; the two legs of a pair always exit together."]], [1.2, 5.8]),
      Spacer(1, 4),
      table([["Kelly Blend", "Size at 1x", f"Levered (× {LEV:.2f})", "Note"],
             ["0.8%", "skip", "—", "inside the estimate's noise"], ["2.4%", "2% probe", f"{2 * LEV:.1f}%", "floor applies"],
             ["4.6%", "4% standard", f"{4 * LEV:.1f}%", ""], ["9.0%", "7% cap", f"{min(7 * LEV, 10):.1f}%", "single stock held to the 10% concentration limit"]], [1.2, 1.3, 1.5, 3.0]),
      Pp("Why a 2% floor rather than 3%: a floor exists so a trade is large enough to matter, and at about 1.9x leverage a 2% probe is close to 4% of equity. "
         "Raising it to 3% would mostly round weak ideas up - exactly where the ledger shows size has not paid. The band widens only once logged Kelly-at-entry shows that size predicts return.", "s")]

# 5. portfolio margin & leverage
cls = sorted(pmm.get("classes", []), key=lambda r: -r["req"])[:6]
E += [PageBreak(), Pp("4 · LEVERAGE", "kick"), Pp("Portfolio Margin and the leverage dial", "h1"),
      Pp("A Reg T account charges a fixed share of each position's value. IBKR Portfolio Margin instead charges the <b>worst loss of the whole book under a set of stress moves</b>, "
         "so hedged and defined-risk positions - most of what TEF holds - need far less capital. The rules applied throughout this report:"),
      table([["Element", "Rule (IBKR / OCC TIMS)"],
             ["Single stocks, sector and other ETFs", "stressed ±15% at 10 points; options repriced with implied volatility shocked ±150%"],
             ["High-cap broad-index ETFs (SPY, QQQ, IWF, IWD, RSP, DIA)", "stressed −8% / +6%; IV ±75%; 90% offset between classes in the same index group"],
             ["Small-cap index (IWM, IJR)", "±10%"], ["Offsets", "only within one underlying or one index group - not between different names"],
             ["House concentration test", "the two riskiest underlyings moved 30%, everything else 5%; if worse than the stress total it becomes the requirement"],
             ["Futures", "not Portfolio Margin products: exchange SPAN / IBKR house margin at the overnight rate; calendar credit only within one exchange"],
             ["Initial margin", "110% of maintenance"]], [2.7, 4.3]),
      Spacer(1, 6), Pp("The replay", "h2"),
      Pp(f"Every desk trade from {START} to {ASOF} was replayed in a $1.25M cash account under these rules. One size multiplier applies to the whole book, solved so that the "
         "<b>worst day's</b> maintenance margin equals 50%, 75% or 100% of equity; sizes compound with equity; IBKR margin interest is charged on borrowed cash (Fed funds + 0.75–1.5%) and paid on credit balances."),
      ch_pm(), ch_util()]
lrows = [["Run", "Size", "Return", "P&L", "Max DD (closes)", "Worst day", "Peak margin", "Avg margin", "Interest"]] + [
    [nm.replace(" of equity", "").replace("Desk as booked + IBKR financing", "Desk as booked (with interest)"), f'{s["k"]:.2f}x', pc(s["ret_pct"], 0), mk(s["pnl"]), pc(s["max_dd_pct"]), mk(s["worst_day"][1]),
     f'{s["peak_util_pct"]:.0f}%', f'{s["avg_util_pct"]:.0f}%', ("+" if -s["financing"] >= 0 else "−") + f'${abs(s["financing"]):,.0f}']
    for nm in ("Desk as booked + IBKR financing", "PM 50% of equity", "PM 75% of equity", "PM 75% + drawdown brake", "PM 100% of equity", "PM 100% + drawdown brake") if nm in S for s in [S[nm]]]
fm = bt.get("fut_margin") or {}
E += [Spacer(1, 6), table(lrows, [1.5, .5, .6, .72, .85, .68, .65, .65, .85]),
      Pp(f"Close-to-close drawdowns understate intraday risk: at 1x the intraday drawdown ({D['max_pct']:.1f}%) was about three times the close figure "
         f"({abs(desk['max_dd_pct']):.1f}%). Plan for intraday drawdowns of roughly the size multiple × {D['max_pct']:.1f}% - about {LEV * D['max_pct']:.0f}% at the 50% ceiling before compounding.", "s"),
      Pp("What sets the ceiling", "h2"),
      Pp(f"On the current numbers, 1 October binds every run: the book alone used {ca['peak_util']}% of equity that day. Two structural facts drove it. "
         "Pairs in <b>different names</b> (GLD against SLV) get no Portfolio Margin offset, so each leg is margined as an outright bet. "
         "And the two largest futures users were <b>cross-exchange</b> pairs (S&amp;P against DAX, Gilt against Bund), which receive no spread credit."),
      Table([[ch_fsens(), Paragraph(
          f"<b>Futures margin source.</b> {fm.get('n_ibkr', 0)} of the replay's futures positions are priced from IBKR's own overnight what-if ({fmi.get('asof', 'n/a')}), "
          f"{fm.get('n_est', 0)} from desk estimates (no exchange permission on the probing account). IBKR priced CL calendars as combos with their spread credit "
          "(about half to a third of an outright). It cannot price inter-commodity spreads (ZN/ZB, GC/SI, BTP/Bund) through its API, so those are shown as the sum of their legs - an upper bound. "
          "The chart shows how far the answer leans on the futures figures: halving them lifts the 50% multiplier from "
          f"{b50['k']:.2f}x to {next((r['k'] for r in bt.get('fut_sens', []) if r['scale'] == .5 and r['target'] == .5), 0):.2f}x.", ss["s"])]],
            colWidths=[3.5 * inch, 3.5 * inch], style=[("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]),
      KeepTogether([Pp("Making margin go further", "h2"),
      *bullets(["Express metals pairs as gold/silver futures, which can earn an exchange inter-commodity credit, rather than GLD against SLV.",
                "Keep index pairs inside the broad-index group (SPY / QQQ / IWF / IWD / RSP / DIA), where 90% of offsetting gains count.",
                "Prefer same-exchange spreads to cross-exchange pairs where the economic exposure is equivalent."])])]

# 6. drawdown control & limits
E += [Spacer(1, 14), Pp("5 · CONTROL", "kick"), Pp("Drawdown control and limits", "h1"),
      Pp("Grant's rule for risk capital is asymmetric: cut it quickly when losing, rebuild it slowly when winning. Applied here as a brake on <b>new</b> risk - "
         "open trades keep their own exits, but each new trade is sized down as the account falls from its peak."),
      ch_brake(),
      Pp((f"At the 100% ceiling the brake cuts peak margin from {b100['peak_util_pct']:.0f}% to {b100l['peak_util_pct']:.0f}% of equity and the close-to-close drawdown from "
          f"{abs(b100['max_dd_pct']):.1f}% to {abs(b100l['max_dd_pct']):.1f}%, for {b100['ret_pct'] - b100l['ret_pct']:.0f} points of return. At 75%: peak margin "
          f"{b75['peak_util_pct']:.0f}% → {b75l['peak_util_pct']:.0f}%.") if b100l and b75l else ""),
      table([["Control", "Level", "Action"],
             ["Margin ceiling (operating)", "50% of equity", "amber: no new trades except hedges"], ["Margin ceiling (hard)", "65% of equity", "red: cut the largest margin users back to 50%"],
             ["Drawdown brake", "−3% / −5% / −8% from peak", "new risk × 0.75 / 0.5 / 0.25; full size only at a new high"],
             ["Daily loss (TEF)", "−3% of NAV", "halt new trading for the day"], ["Monthly drawdown (TEF)", "−6%", "formal review"],
             ["Losing months (TEF)", "3 in a row", "full strategy review"], ["Single asset (TEF)", "10% of equity", "single stocks, levered size"],
             ["Per trade", "own hard stop + time stop", "set before entry; pairs exit both legs together"]], [1.9, 1.8, 3.3]),
      Pp("Decisions of October 17, 2026", "h2"),
      *bullets(["<b>Gross exposure:</b> TEF's 3.0x gross limit assumed a cash account; Treasury futures carry large face value on little margin (two-year notes briefly pushed replay gross past 9x). "
                "Gross is now measured margin-blended and the book is governed by margin.",
                "<b>Single asset:</b> the 10% limit applies to single stocks at levered size; pairs, spreads and futures are limited by the margin they consume.",
                "<b>Per-layer bands:</b> TEF's L1–L3 NAV bands become risk sub-caps per layer inside the 2 / 4 / 6% ladder.",
                "<b>House band:</b> the 3.5–7.5% Kelly clamp is replaced by skip / 2 / 4 / 6%, cap 7%."]),
      Pp("Still to do", "h2"),
      *bullets(["<b>Verification:</b> the margin model is checked against IBKR's own figures once the Portfolio Margin account is live; the dial then steps 1.0 → 1.5 → 1.9 over the first month.",
                "<b>Evidence:</b> Kelly, Brier, Blend and tier are recorded on every new position so the sizing test can be repeated on real entries."])]

# 7. method & disclosures
E += [PageBreak(), Pp("6 · METHOD", "kick"), Pp("Method and limitations", "h1"),
      *bullets([f"<b>Ledger.</b> {T['n']} fills across {len(rm_pos)} positions ({C['n']} completed, {len(rm_pos) - C['n']} open) from {START}. Fills at real prints or the IBKR mid at decision time; no back-dating except where explicitly instructed and labelled.",
                "<b>Replay.</b> Each trade is scaled at its entry by the multiplier × equity at the prior close / $1.25M, rounded to whole shares and contracts (futures pairs in whole units), and every later fill scales the same way.",
                "<b>Margin.</b> Recomputed each day at the close from that day's marks: Black-Scholes repricing with volatility implied from the mark, IBKR stress ranges and shocks, the concentration test, futures at IBKR overnight what-if where available.",
                "<b>Hindsight.</b> The multiplier is solved knowing the worst day. A live account must set it from trailing data with room to spare; a worse day at a full-capacity setting forces liquidation.",
                "<b>Not modelled.</b> Intraday margin calls, slippage and market impact of larger orders (the largest scaled order at full capacity is about 1,200 option spreads), hard-to-borrow fees, IBKR discretionary add-ons, and changes in exchange margins over time (today's futures margins are applied to the whole period).",
                f"<b>Sample.</b> {P['days']} sessions in one market regime. Ratios such as Sharpe are shown with their uncertainty band and should not be extrapolated."]),
      Spacer(1, 10), Pp("Important information", "h2"),
      Pp("This document is provided by AlphaQuery Intelligence for discussion purposes only. It is not an offer to sell, or a solicitation of an offer to buy, any interest in any fund or account, "
         "which may be made only by definitive offering documents. Performance shown is from an internal <b>model ledger</b> (mechanical fills on a $1.25M notional base) and from a "
         "<b>hypothetical simulation</b> of the same trades at larger size under assumed Portfolio Margin rules; it is not the result of actual trading in a client account, has not been audited, "
         "and does not reflect fees, expenses or taxes other than modelled margin interest. Hypothetical results have inherent limitations, including the benefit of hindsight, and "
         "no representation is made that any account will achieve similar results. Leverage magnifies losses as well as gains; a leveraged account can lose more than its initial capital. "
         "Past performance is not indicative of future results. The risk framework draws on concepts from Kenneth L. Grant, <i>Trading Risk: Enhanced Profitability through Risk Control</i> (Wiley); "
         "its application here is AlphaQuery's own and is not endorsed by the author. Margin rules are AlphaQuery's reading of published IBKR and OCC methodology and should be confirmed with the broker.", "s")]
doc.build(E)
print("saved", OUTD / f"TEF_Risk_Report_{ASOF}.pdf")
