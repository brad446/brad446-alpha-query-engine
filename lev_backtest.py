"""lev_backtest.py -> backtest/lev_backtest.json + reports/TEF_Leverage_Backtest_<asof>.pdf - a PURE leveraged backtest of the booked desk
trades (Brad 2026-10-17: "I am not trying to solve ... I would like to see what our performance looked like using more leverage (hence size)
given the portfolio margin capability ... a separate pure backtest at various margin usage levels for the booked trades").

No policy, no sizing band, no drawdown brake: every booked trade, exactly as booked (same entries, exits, ladders, stops), made bigger by
ONE multiplier per run. A run's margin-usage level = the share of equity that IBKR Portfolio Margin maintenance reaches on the book's
heaviest day (25 / 50 / 75 / 100%). Each level is run COMPOUNDING (size grows with equity, Brad's choice) and on a FIXED $1.25M base.
Engine = pm_backtest.py (pm_margin rules each day, IBKR overnight futures margin where probed, IBKR Pro interest).
   python lev_backtest.py
"""
import json, statistics as stt
from collections import defaultdict
from datetime import date
from pathlib import Path
import pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import matplotlib.pyplot as plt
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Spacer
import pm_backtest as PB
from pdf_kit import (INK, MUTE, TEAL, GOLD, RED, SLATE, PLUM, GREEN, MONEY, PCT, Pp, bullets, table, kpis, fig_img, side_by_side, footer, cover,
                     m, mk, pc)

BASE = Path(__file__).resolve().parent; OUTD = BASE / "reports"; OUTD.mkdir(exist_ok=True)
NAV = PB.NAV; LEVELS = (0.25, 0.50, 0.75, 1.00)
COLS = {0.25: GREEN, 0.50: TEAL, 0.75: GOLD, 1.00: RED}
ASOF, START = str(PB.DAYS[-1]), str(PB.DAYS[0])

def nm(i, w=44):
    """display name: repair double-encoded labels (UTF-8 read as cp1252, e.g. 'Ã—' for a multiply sign), cut at a natural break."""
    t = PB.P[i].get("sym", i)
    try:
        if "Ã" in t or "â" in t: t = t.encode("cp1252").decode("utf-8")
    except Exception:
        pass
    if len(t) > w:
        for sep in (" - ", " · ", " (", ", "):
            j = t.find(sep)
            if 10 < j <= w: return t[:j]
        t = t[:w - 1].rsplit(" ", 1)[0] + "…"
    return t

def ac(p):
    if p.get("asset_class") == "future": return "Futures"
    if p.get("asset_class") == "future_option" or p.get("fop_class"): return "Futures options"
    if p.get("structure") in PB.OPT_LEGS: return "Equity options"
    return "Stocks & ETFs"

def stats(r, label):
    ds = r["days"]; E = pd.Series([o["E"] for o in ds], index=pd.to_datetime([o["d"] for o in ds]))
    ret = E / pd.concat([pd.Series([NAV], index=[E.index[0] - pd.Timedelta(days=1)]), E.iloc[:-1]]).values - 1
    pk = E.cummax(); dd = E - pk; ddp = E / pk - 1
    tr = ddp.idxmin(); pk_d = E[:tr].idxmax(); rec = E[tr:][E[tr:] >= pk[tr]]
    # longest stretch below a prior high (sessions)
    lng = cur = 0
    for x in (ddp < -1e-9): cur = cur + 1 if x else 0; lng = max(lng, cur)
    mon = E.groupby(E.index.to_period("M")).last(); prev = [NAV] + list(mon.values[:-1])
    pnl_t = {i: r["R"][i] * PB.CUM[i][PB.DAYS[-1]] for i in r["R"]}
    by_cls = defaultdict(float); by_feed = defaultdict(float)
    for i, v in pnl_t.items(): by_cls[ac(PB.P[i])] += v; by_feed[PB.P[i].get("feed") or "Desk Call"] += v
    by_mon_size = defaultdict(list)
    for i, e in PB.ENTRY.items():
        if i in r["R"]: by_mon_size[str(e)[:7]].append(r["R"][i])
    return {"label": label, "k": round(r["k"], 3), "end": round(E.iloc[-1]), "pnl": round(E.iloc[-1] - NAV), "ret": round((E.iloc[-1] / NAV - 1) * 100, 2),
            "sharpe": round(ret.mean() / ret.std() * 252 ** .5, 2) if ret.std() > 0 else None, "vol": round(ret.std() * 252 ** .5 * 100, 1),
            "best": [str(ret.idxmax().date()), round(E.diff().fillna(E.iloc[0] - NAV).max())], "worst": [str(ret.idxmin().date()), round(E.diff().fillna(E.iloc[0] - NAV).min())],
            "best_pct": round(ret.max() * 100, 2), "worst_pct": round(ret.min() * 100, 2), "up_days": round((ret > 0).mean() * 100),
            "mdd": round(dd.min()), "mdd_pct": round(ddp.min() * 100, 2), "dd_peak": str(pk_d.date()), "dd_trough": str(tr.date()),
            "dd_recovered": str(rec.index[0].date()) if len(rec) else None, "dd_longest": lng,
            "util_avg": round(stt.mean(o["util"] for o in ds) * 100, 1), "util_peak": round(max(o["util"] for o in ds) * 100, 1),
            "util_peak_day": max(ds, key=lambda o: o["util"])["d"], "excess_min": round(min(o["E"] - o["maint"] for o in ds)),
            "lev_avg": round(stt.mean(o["lev"] for o in ds if o["lev"] is not None), 2), "lev_max": round(max(o["lev"] for o in ds if o["lev"] is not None), 2),
            "fin": round(r["fin"]), "cash_min": round(min(o["cash"] for o in ds)), "borrow_days": sum(o["cash"] < 0 for o in ds),
            "monthly": [{"m": str(p), "pnl": round(v - pv), "ret": round((v / pv - 1) * 100, 2)} for (p, v), pv in zip(mon.items(), prev)],
            "by_cls": {k: round(v) for k, v in by_cls.items()}, "by_feed": {k: round(v) for k, v in sorted(by_feed.items(), key=lambda kv: -kv[1])},
            "size_by_month": {k: round(stt.mean(v), 2) for k, v in sorted(by_mon_size.items())},
            "top": sorted([(i, round(v)) for i, v in pnl_t.items()], key=lambda x: -x[1])[:10], "bottom": sorted([(i, round(v)) for i, v in pnl_t.items()], key=lambda x: x[1])[:6],
            "E": [(str(d.date()), round(v)) for d, v in E.items()], "ddp": [round(x * 100, 2) for x in ddp], "util": [round(o["util"] * 100, 1) for o in ds],
            "daily_pnl": [round(x) for x in E.diff().fillna(E.iloc[0] - NAV)], "R": r["R"]}

print("lev_backtest: running the replay ...")
desk = stats(PB.simulate(1.0, compound=False, exact=True, financing=False), "Desk as booked (1x)")
comp = {L: stats(PB.solve(L), f"{int(L*100)}% margin usage") for L in LEVELS}
fixed = {L: stats(PB.solve(L, compound=False), f"{int(L*100)}% margin usage, fixed base") for L in LEVELS}
# intraday drawdown: the desk's own intraday (sustained-mark) drawdown vs its close-to-close one, applied to each run's close drawdown
rm = json.loads((BASE / "web/data/risk_model.json").read_text(encoding="utf-8")); INTRA = rm["dd"]["max_pct"]; IR = INTRA / abs(desk["mdd_pct"])
for s in [desk, *comp.values(), *fixed.values()]: s["mdd_intraday_est"] = round(abs(s["mdd_pct"]) * IR, 1)
spy = yf.download("SPY", start=START, end=str(pd.Timestamp(ASOF) + pd.Timedelta(days=1))[:10], auto_adjust=True, progress=False)["Close"]
spy = (spy.iloc[:, 0] if hasattr(spy, "columns") else spy); spy.index = pd.to_datetime(spy.index)
spy_m = spy.groupby(spy.index.to_period("M")).last(); spy_mret = (spy_m / ([float(spy.iloc[0])] + list(spy_m.values[:-1])) - 1) * 100
spy_ret = round((spy.iloc[-1] / spy.iloc[0] - 1) * 100, 2)
out = {"asof": ASOF, "start": START, "levels": LEVELS, "intraday_ratio": round(IR, 2), "desk": {k: v for k, v in desk.items() if k != "R"},
       "compounding": {str(L): {k: v for k, v in s.items() if k != "R"} for L, s in comp.items()},
       "fixed": {str(L): {k: v for k, v in s.items() if k != "R"} for L, s in fixed.items()}, "spy_ret": spy_ret,
       "fut_margin": {"ibkr": sum(v.startswith("IBKR") for v in PB.FUT_SRC.values()), "est": sum(v == "desk estimate" for v in PB.FUT_SRC.values()), "asof": PB.FMI.get("asof")}}
(BASE / "backtest" / "lev_backtest.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")

# ───────────────────────── charts ─────────────────────────
X = pd.to_datetime([d for d, _ in desk["E"]])
def ch_equity(runs, title):
    f, ax = plt.subplots(figsize=(7.2, 3.0))
    ax.plot(X, [e - NAV for _, e in desk["E"]], color=SLATE, lw=1.4, ls="--", label="Desk as booked (1x)")
    for L, s in runs.items(): ax.plot(X, [e - NAV for _, e in s["E"]], color=COLS[L], lw=1.9, label=f'{int(L*100)}% margin · {s["k"]:.2f}x')
    ax.yaxis.set_major_formatter(MONEY); ax.set_title(title); ax.legend(loc="upper left", fontsize=7.5)
    for L, s in runs.items(): ax.annotate(mk(s["pnl"]), (X[-1], s["E"][-1][1] - NAV), xytext=(4, 0), textcoords="offset points", fontsize=7, color=COLS[L], va="center")
    return fig_img(f)
def ch_dd():
    f, ax = plt.subplots(figsize=(7.2, 2.0)); ax.plot(X, desk["ddp"], color=SLATE, lw=1.1, ls="--", label="1x")
    for L, s in comp.items(): ax.plot(X, s["ddp"], color=COLS[L], lw=1.3, label=f"{int(L*100)}%")
    ax.yaxis.set_major_formatter(PCT); ax.set_title("Drawdown from the equity peak, closes (compounding)"); ax.legend(ncol=5, fontsize=7, loc="lower left"); return fig_img(f)
def ch_util():
    f, ax = plt.subplots(figsize=(7.2, 2.1)); ax.plot(X, desk["util"], color=SLATE, lw=1.1, ls="--", label="1x")
    for L, s in comp.items(): ax.plot(X, s["util"], color=COLS[L], lw=1.4, label=f"{int(L*100)}%")
    ax.axhline(100, color=INK, lw=.7, ls=":"); ax.text(X[-1], 103, "margin = equity (liquidation)", fontsize=7, color=INK, ha="right")
    ax.yaxis.set_major_formatter(PCT); ax.set_title("Portfolio Margin maintenance as % of equity"); ax.legend(ncol=5, fontsize=7, loc="upper left"); return fig_img(f)
def ch_hist():
    f, axs = plt.subplots(1, 4, figsize=(7.2, 1.7), sharey=True)
    for ax, (L, s) in zip(axs, comp.items()):
        v = [x / 1000 for x in s["daily_pnl"]]; ax.hist(v, bins=18, color=COLS[L], alpha=.85); ax.axvline(0, color=INK, lw=.6)
        ax.set_title(f"{int(L*100)}% · daily P&L ($k)", fontsize=8); ax.tick_params(labelsize=6.5)
    return fig_img(f)
def ch_size():
    f, ax = plt.subplots(figsize=(3.4, 2.0)); months = list(comp[1.0]["size_by_month"]); xs = range(len(months)); w = .2
    for j, (L, s) in enumerate(comp.items()):
        ax.bar([x + (j - 1.5) * w for x in xs], [s["size_by_month"].get(mm, 0) for mm in months], w, color=COLS[L], label=f"{int(L*100)}%")
    ax.set_xticks(list(xs)); ax.set_xticklabels([pd.Period(mm).strftime("%b") for mm in months]); ax.set_title("Average size vs desk, by entry month"); ax.legend(fontsize=6.5, ncol=2)
    return fig_img(f, 3.35)
def ch_cls():
    cl = ["Stocks & ETFs", "Equity options", "Futures", "Futures options"]; f, ax = plt.subplots(figsize=(3.4, 2.0)); xs = range(len(cl)); w = .16
    ax.bar([x - 2 * w for x in xs], [desk["by_cls"].get(c, 0) for c in cl], w, color=SLATE, label="1x")
    for j, (L, s) in enumerate(comp.items()): ax.bar([x + (j - 1) * w for x in xs], [s["by_cls"].get(c, 0) for c in cl], w, color=COLS[L], label=f"{int(L*100)}%")
    ax.set_xticks(list(xs)); ax.set_xticklabels(["Stocks/ETFs", "Eq. options", "Futures", "Fut. opts"], fontsize=7); ax.yaxis.set_major_formatter(MONEY)
    ax.axhline(0, color=INK, lw=.6); ax.set_title("P&L by asset class"); ax.legend(fontsize=6.3, ncol=5, loc="upper center", bbox_to_anchor=(.5, -.16)); return fig_img(f, 3.35)

# ───────────────────────── document ─────────────────────────
pdf = OUTD / f"TEF_Leverage_Backtest_{ASOF}.pdf"
doc = BaseDocTemplate(str(pdf), pagesize=letter, leftMargin=.75 * inch, rightMargin=.75 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch,
                      title="Traveler's Exhaustion Fund - Leveraged Backtest of Booked Trades", author="AlphaQuery Intelligence")
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Traveler's Exhaustion Fund", "Leveraged Backtest", "Our booked trades, re-run larger under IBKR Portfolio Margin",
    [f"Every desk trade booked {START} to {ASOF}, exactly as traded", "Scaled to 25 / 50 / 75 / 100% Portfolio Margin usage on the heaviest day",
     "Compounding and fixed-base results, drawdowns, margin, interest and attribution"],
    [f"Prepared {date.today():%B %d, %Y}. CONFIDENTIAL - for discussion only; not an offer to sell or a solicitation of an offer to buy any interest.",
     "Hypothetical results: a simulation of model-ledger trades at larger size. Not audited, not actual trading. Read Important Information (last page)."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)],
                 onPage=footer(f"TEF · Leveraged Backtest of Booked Trades · {START} to {ASOF} · Confidential · hypothetical simulation, see Important Information"))])
E = [NextPageTemplate("body"), PageBreak()]
c50, c100 = comp[0.50], comp[1.00]
E += [Pp("SUMMARY", "kick"), Pp("The same trades, larger", "h1"),
      Pp(f"This is a straight replay. Every trade the desk booked from {START} to {ASOF} - same entries, same exits, same ladders and stops - is made larger by one "
         f"multiplier, and the account is margined each day under IBKR Portfolio Margin. A run's <b>margin-usage level</b> is how much of equity the Portfolio Margin "
         f"maintenance requirement reaches on the book's heaviest day: 25%, 50%, 75% or 100% (at 100% the account has no excess liquidity left on that day). "
         f"Sizes compound with equity; a fixed-base version is shown on page 3. Nothing is optimised: no trade is added, removed or re-timed. "
         f"The 25% level is close to the desk itself because the desk book already reached {desk['util_peak']:.0f}% of equity on its heaviest day."),
      kpis([("Desk as booked", pc(desk["ret"]), f'1x · DD {abs(desk["mdd_pct"]):.1f}% closes', SLATE),
            ("50% margin usage", pc(c50["ret"], 0), f'{c50["k"]:.2f}x · DD {abs(c50["mdd_pct"]):.1f}%', TEAL),
            ("75% margin usage", pc(comp[0.75]["ret"], 0), f'{comp[0.75]["k"]:.2f}x · DD {abs(comp[0.75]["mdd_pct"]):.1f}%', GOLD),
            ("100% margin usage", pc(c100["ret"], 0), f'{c100["k"]:.2f}x · DD {abs(c100["mdd_pct"]):.1f}%', RED)]),
      Spacer(1, 8), ch_equity(comp, "Cumulative P&L · $1.25M start · sizes compounding"),
      table([["", "Size vs desk", "Ending equity", "P&L", "Return", "Sharpe", "Max DD (closes)", "Max DD (intraday est.)", "Peak margin"]] +
            [[s["label"].replace(" margin usage", " margin"), f'{s["k"]:.2f}x', f'${s["end"]:,}', mk(s["pnl"]), pc(s["ret"]), f'{s["sharpe"]:.1f}', pc(s["mdd_pct"]),
              f'−{s["mdd_intraday_est"]:.1f}%', f'{s["util_peak"]:.0f}%'] for s in [desk, *comp.values()]],
            [1.3, .62, .92, .68, .72, .55, .75, .83, .63]),
      Pp(f"S&amp;P 500 (SPY) over the same window: {pc(spy_ret)}. Sharpe is annualised from {len(PB.DAYS)} daily returns - a short sample, read as indicative. "
         f"Sharpe here uses daily closes (the Risk Report's 5.2 uses intraday marks, which are noisier). Intraday drawdowns are estimated: on the desk book the worst intraday drawdown ({INTRA:.1f}%) was {IR:.1f}x the worst close-to-close one, and the same ratio is applied to each run.", "s")]

def perf_rows(runs):
    return [["", *[s["label"].split(" margin")[0] if "margin" in s["label"] else "1x" for s in runs]],
            ["Size vs desk", *[f'{s["k"]:.2f}x' for s in runs]], ["Ending equity", *[f'${s["end"]:,}' for s in runs]],
            ["P&L", *[m(s["pnl"]) for s in runs]], ["Return", *[pc(s["ret"]) for s in runs]], ["Annualised volatility", *[f'{s["vol"]:.1f}%' for s in runs]],
            ["Sharpe (annualised)", *[f'{s["sharpe"]:.2f}' for s in runs]], ["Up days", *[f'{s["up_days"]}%' for s in runs]],
            ["Best day", *[f'{m(s["best"][1])} ({pc(s["best_pct"])})' for s in runs]], ["Worst day", *[f'{m(s["worst"][1])} ({pc(s["worst_pct"])})' for s in runs]],
            ["Max drawdown, closes", *[f'{m(s["mdd"])} ({s["mdd_pct"]:.1f}%)' for s in runs]], ["Max drawdown, intraday est.", *[f'−{s["mdd_intraday_est"]:.1f}%' for s in runs]],
            ["Drawdown peak → trough", *[f'{s["dd_peak"][5:]} → {s["dd_trough"][5:]}' for s in runs]],
            ["Recovered", *[(s["dd_recovered"] or "not yet")[5:] if s["dd_recovered"] else "not yet" for s in runs]],
            ["Longest time below a high", *[f'{s["dd_longest"]} sessions' for s in runs]]]
W5 = [1.6, 1.08, 1.08, 1.08, 1.08, 1.08]
E += [PageBreak(), Pp("1 · PERFORMANCE", "kick"), Pp("Statistics by margin-usage level", "h1"), Pp("Compounding (size grows with equity)", "h2"),
      table(perf_rows([desk, *comp.values()]), W5), Spacer(1, 6), ch_dd(),
      Pp("Monthly returns", "h2"),
      table([["Month", "1x", *[f"{int(L*100)}%" for L in LEVELS], "SPY"]] +
            [[pd.Period(mm["m"]).strftime("%B %Y") + ("*" if j == len(desk["monthly"]) - 1 else ""), pc(mm["ret"]), *[pc(comp[L]["monthly"][j]["ret"]) for L in LEVELS], pc(float(spy_mret.iloc[j]))]
             for j, mm in enumerate(desk["monthly"])] +
            [["Total", pc(desk["ret"]), *[pc(comp[L]["ret"]) for L in LEVELS], pc(spy_ret)]], [1.6, .9, .9, .9, .9, .9, .9], bold_last=True),
      Pp("* October through the 16th.", "s")]
E += [PageBreak(), Pp("Fixed $1.25M sizing base (no compounding)", "h2"),
      Pp("The same levels with every trade sized off $1.25M throughout, so the result is a clean multiple of the desk's own P&amp;L. The multiplier is solved separately: "
         "without compounding, later trades are smaller, so each level allows a larger starting size."),
      ch_equity(fixed, "Cumulative P&L · sizes fixed on $1.25M"), table(perf_rows([desk, *fixed.values()])[:12], W5),
      Pp(f"<b>Read the fixed-base results with care.</b> Without compounding, margin needs stay tied to $1.25M while equity grows, so profits earned early become the "
         f"cushion for later heavy days. At 100% usage the fixed-base run ({fixed[1.0]['k']:.1f}x desk size, {fixed[1.0]['lev_avg']:.1f}x average gross exposure) has margin equal to equity on "
         f"{fixed[1.0]['util_peak_day']} (lowest excess liquidity ${fixed[1.0]['excess_min']:,}), loses {abs(fixed[1.0]['worst_pct']):.1f}% on {fixed[1.0]['worst'][0]}, and clears the "
         f"late-September / October peak only because of the gains made before it. The same trades in a different order would have been liquidated. "
         f"The compounding results (pages 1-2) do not lean on that ordering, which is why they are the headline.", "call")]
E += [PageBreak(), Pp("2 · MARGIN AND CAPITAL", "kick"), Pp("How much of the account each level used", "h1"), ch_util(),
      table([["", "1x", *[f"{int(L*100)}%" for L in LEVELS]],
             ["Margin used, average", *[f'{s["util_avg"]:.0f}%' for s in [desk, *comp.values()]]],
             ["Margin used, peak (day)", *[f'{s["util_peak"]:.0f}% ({s["util_peak_day"][5:]})' for s in [desk, *comp.values()]]],
             ["Lowest excess liquidity", *[f'${s["excess_min"]:,}' for s in [desk, *comp.values()]]],
             ["Gross exposure, average", *[f'{s["lev_avg"]:.1f}x' for s in [desk, *comp.values()]]],
             ["Gross exposure, peak", *[f'{s["lev_max"]:.1f}x' for s in [desk, *comp.values()]]],
             ["Days borrowing cash", *[f'{s["borrow_days"]} of {len(PB.DAYS)}' for s in [desk, *comp.values()]]],
             ["Largest cash borrowed", *[m(min(s["cash_min"], 0)) for s in [desk, *comp.values()]]],
             ["Net interest (+ earned, − paid)", *[("—" if s is desk else m(-s["fin"])) for s in [desk, *comp.values()]]]], W5),
      Pp(f"Gross exposure = delta-adjusted stock and option exposure plus outright futures face value (futures spreads excluded), as a multiple of equity. "
         f"Its peaks come from two-year Treasury futures, which carry large face value on little margin. Interest: IBKR Pro tiers on debit cash (Fed funds + 1.5% / +1.0% / +0.75%), "
         f"credit at Fed funds − 0.5%; the desk itself (1x) is shown without interest, as booked. Futures margin: {out['fut_margin']['ibkr']} futures positions on IBKR's own overnight "
         f"what-if ({out['fut_margin']['asof']}), {out['fut_margin']['est']} on desk estimates; inter-commodity spreads (ZN/ZB, GC/SI) carry no spread credit because IBKR's API cannot price them.", "s"),
      Pp("Daily P&amp;L distribution", "h2"), ch_hist()]
cls_rows = [["Asset class", "1x", *[f"{int(L*100)}%" for L in LEVELS]]] + [[c, m(desk["by_cls"].get(c, 0)), *[m(comp[L]["by_cls"].get(c, 0)) for L in LEVELS]]
                                                                          for c in ("Stocks & ETFs", "Equity options", "Futures", "Futures options")]
feeds = list(desk["by_feed"])[:8]
feed_rows = [["Research feed", "1x", *[f"{int(L*100)}%" for L in LEVELS]]] + [[f, m(desk["by_feed"].get(f, 0)), *[m(comp[L]["by_feed"].get(f, 0)) for L in LEVELS]] for f in feeds]
top = comp[0.50]["top"]
top_rows = [["Trade", "Entry", "Desk P&L", "Size at 50%", "P&L at 50%", "P&L at 100%"]] + [
    [nm(i), str(PB.ENTRY[i])[5:], m(PB.CUM[i][PB.DAYS[-1]]), f'{comp[0.50]["R"][i]:.2f}x', m(v), m(comp[1.0]["R"][i] * PB.CUM[i][PB.DAYS[-1]])] for i, v in top]
bot_rows = [["Trade", "Entry", "Desk P&L", "Size at 50%", "P&L at 50%", "P&L at 100%"]] + [
    [nm(i), str(PB.ENTRY[i])[5:], m(PB.CUM[i][PB.DAYS[-1]]), f'{comp[0.50]["R"][i]:.2f}x', m(v), m(comp[1.0]["R"][i] * PB.CUM[i][PB.DAYS[-1]])] for i, v in comp[0.50]["bottom"]]
E += [PageBreak(), Pp("3 · ATTRIBUTION", "kick"), Pp("Where the leveraged returns came from", "h1"), side_by_side(ch_cls(), ch_size()),
      Pp("Because sizes compound, trades entered later are larger relative to the desk's own size (right chart): the September and October entries carry more of the result than they did at 1x.", "s"),
      table(cls_rows, [1.8, 1.04, 1.04, 1.04, 1.04, 1.04]), Spacer(1, 6), table(feed_rows, [1.8, 1.04, 1.04, 1.04, 1.04, 1.04]),
      KeepTogether([Pp("Largest contributors", "h2"), table(top_rows, [2.75, .55, .85, .75, .95, .95])]),
      KeepTogether([Pp("Largest detractors", "h2"), table(bot_rows, [2.75, .55, .85, .75, .95, .95])])]
liq = []
for i, R in comp[1.0]["R"].items():
    p = PB.P[i]
    if p.get("structure") in PB.OPT_LEGS or PB.is_fut(p) or PB.is_fop(p):
        liq.append((nm(i, 52), ac(p), PB.Q0[i], round(PB.Q0[i] * comp[0.50]["R"][i]), round(PB.Q0[i] * R)))
liq = sorted(liq, key=lambda x: -x[4])[:12]
E += [PageBreak(), Pp("4 · EXECUTION", "kick"), Pp("Could the larger orders have been filled?", "h1"),
      Pp("The backtest fills every larger order at the same prices the desk booked. The largest orders it implies are listed so their size can be judged against each market's depth."),
      table([["Trade", "Kind", "Desk", "At 50%", "At 100%"]] + [[a, b, f"{c:,}", f"{d:,}", f"{e:,}"] for a, b, c, d, e in liq], [3.3, 1.1, .8, .9, .9]),
      Pp("Contracts for options and futures (option spreads count one per spread). Single-stock option spreads of several hundred contracts would usually need to be worked "
         "over time and would pay more of the bid-ask spread than the model ledger assumes; liquid ETF and index futures orders at these sizes are routine.", "s"),
      Spacer(1, 8), Pp("5 · METHOD", "kick"), Pp("How the backtest was built", "h1"),
      *bullets([f"<b>Trades.</b> {len(PB.rows)} desk positions booked {START} to {ASOF}, each with its daily marks and cumulative P&amp;L from the model ledger (pnl_history). Nothing added, removed or re-timed.",
                "<b>Size.</b> One multiplier per run. Compounding: a trade is scaled at entry by the multiplier × equity at the prior close / $1.25M; fixed base: by the multiplier alone. "
                "Rounded to whole shares and contracts (futures pairs in whole units); every later fill of that trade scales by the same factor, so its P&amp;L is the desk P&amp;L × its size ratio.",
                "<b>Margin.</b> Each close, the scaled book is margined under IBKR Portfolio Margin (OCC TIMS): stocks and sector ETFs ±15%, broad-index ETFs −8/+6%, options repriced with "
                "volatility implied from that day's mark and shocked, offsets only within one underlying or index group, the house concentration test (two riskiest names ±30%), "
                "and futures at exchange / IBKR overnight margin. The multiplier for each level is the largest whose heaviest day stays at that share of equity.",
                "<b>Interest.</b> IBKR Pro: debit cash charged at Fed funds (FRED, daily) + 1.5% / 1.0% / 0.75% by tier; credit cash paid at Fed funds − 0.5%; 0.25% borrow on short stock.",
                "<b>Not modelled.</b> Intraday margin (closes only), slippage and market impact, hard-to-borrow fees, IBKR discretionary add-ons, changes in exchange margins over time "
                "(today's futures margins are used throughout), and the timing of margin calls.",
                "<b>Hindsight.</b> Each level's multiplier is set knowing which day was heaviest. A live account would size from trailing information and keep room to spare."]),
      Spacer(1, 8), KeepTogether([Pp("Important information", "h2"),
      Pp("This document is provided by AlphaQuery Intelligence for discussion purposes only. It is not an offer to sell, or a solicitation of an offer to buy, any interest in any fund "
         "or account, which may be made only by definitive offering documents. All results are <b>hypothetical</b>: a simulation that re-runs trades from an internal model ledger "
         "(mechanical fills on a $1.25M notional base) at larger size under assumed IBKR Portfolio Margin rules. They are not the result of actual trading, have not been audited, "
         "and do not reflect fees, expenses or taxes other than modelled margin interest. Hypothetical results have inherent limitations, including the benefit of hindsight in the "
         "choice of size, and no representation is made that any account will achieve similar results. Leverage magnifies losses as well as gains; a leveraged account can lose "
         "more than its initial capital, and an account at or near 100% margin usage can be liquidated by the broker without notice. Past performance is not indicative of future results.", "s")])]
doc.build(E)
print("saved", pdf)
for s in [desk, *comp.values()]: print(f'{s["label"]:28} k {s["k"]:.2f} ret {s["ret"]:+.1f}% sharpe {s["sharpe"]} dd {s["mdd_pct"]}% intr~{s["mdd_intraday_est"]}% peak {s["util_peak"]}%')
for s in fixed.values(): print(f'{s["label"]:40} k {s["k"]:.2f} ret {s["ret"]:+.1f}% dd {s["mdd_pct"]}%')
