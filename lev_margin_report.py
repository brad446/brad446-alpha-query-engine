"""lev_margin_report.py -> reports/TEF_Margin_Dollars_<asof>.pdf + backtest/lev_margin.json - IBKR Portfolio Margin DOLLARS used by the
booked trades as the size factor rises "all the way up" (Brad 2026-10-17: "produce a margin dollar report showing $ usage per ibkr
portfolio margin as a factor all the way up").

Same replay as lev_backtest.py (pm_backtest engine: booked trades exactly as booked, one size factor, compounding with equity; a
fixed-$1.25M-base appendix). For each factor: maintenance and initial margin $ (average / peak), securities vs futures split, equity,
excess liquidity, the heaviest day's biggest margin users, and every day the requirement exceeds equity (a margin call - the replay keeps
the positions, so P&L past that point is NOT achievable and is shown greyed).
   python lev_margin_report.py
"""
import json, statistics as stt
from collections import defaultdict
from datetime import date
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Spacer
import pm_backtest as PB
from pdf_kit import INK, MUTE, TEAL, GOLD, RED, SLATE, GREEN, PLUM, MONEY, PCT, Pp, bullets, table, kpis, fig_img, side_by_side, footer, cover, m, mk, pc

def ub(v): return f"${v/1e6:.2f}M" if abs(v) >= 1e6 else f"${v/1e3:,.0f}k"     # unsigned $ for margin amounts
BASE = Path(__file__).resolve().parent; OUTD = BASE / "reports"; NAV = PB.NAV
ASOF, START = str(PB.DAYS[-1]), str(PB.DAYS[0]); INIT_X = 1.10
X = pd.to_datetime([str(d) for d in PB.DAYS])

def class_req(items, R_):
    """TIMS class requirement of ONE underlying (worst stress point, option minimum) - the per-name margin user view."""
    pts = items[0]["pts"]; anyopt = any(x["opt"] for x in items)
    V = [[sum(R_[x["id"]] * x["M"][k][j] for x in items) for j in range(len(pts))] for k in range(PB.IVM_IDX if anyopt else 1)]
    vec = [min(V[k][j] for k in range(len(V))) for j in range(len(pts))]
    return max(-min(vec), sum(PB.OPT_MIN * x["mult"] * x["n_opt"] * R_[x["id"]] for x in items))

def fname(i, w=44):
    t = PB.P[i].get("sym", i)
    try:
        if "Ã" in t or "â" in t: t = t.encode("cp1252").decode("utf-8")
    except Exception:
        pass
    for sep in (" - ", " · ", " ("):
        j = t.find(sep)
        if 8 < j <= w: return t[:j]
    return t if len(t) <= w else t[:w - 1].rsplit(" ", 1)[0] + "…"

def run(f, compound=True, exact=False, financing=True):
    r = PB.simulate(f, compound=compound, exact=exact, financing=financing); ds = r["days"]
    E = [o["E"] for o in ds]; M = [o["maint"] for o in ds]
    pk = max(range(len(ds)), key=lambda i: M[i]); pku = max(range(len(ds)), key=lambda i: ds[i]["util"])
    calls = [ds[i]["d"] for i in range(len(ds)) if M[i] > E[i]]
    first_call = calls[0] if calls else None
    # heaviest day's margin users (by underlying / futures position)
    d = PB.DAYS[pku]; its = PB.PRE[d]; R_ = defaultdict(float, {x["id"]: r["R"].get(x["id"], 0) for x in its})
    by = defaultdict(list)
    for x in its:
        if x["kind"] == "sec": by[x["und"]].append(x)
    users = [(u, class_req(v, R_)) for u, v in by.items()] + [(fname(x["id"]), R_[x["id"]] * x["margin"]) for x in its if x["kind"] == "fut" and x["margin"] > 0]
    users = sorted(users, key=lambda z: -z[1])[:8]
    eq = pd.Series(E); ddp = (eq / eq.cummax() - 1).min() * 100
    return {"f": f, "compound": compound, "E": E, "M": M, "util": [o["util"] * 100 for o in ds], "sec": [o["sec"] for o in ds], "fut": [o["fut"] for o in ds],
            "avg_m": stt.mean(M), "peak_m": M[pk], "peak_m_day": ds[pk]["d"], "peak_init": ds[pk]["sec"] * INIT_X + ds[pk]["fut"] * INIT_X,
            "peak_sec": ds[pk]["sec"], "peak_fut": ds[pk]["fut"], "peak_util": ds[pku]["util"] * 100, "peak_util_day": ds[pku]["d"], "avg_util": stt.mean(o["util"] for o in ds) * 100,
            "min_excess": min(E[i] - M[i] for i in range(len(ds))), "min_excess_day": ds[min(range(len(ds)), key=lambda i: E[i] - M[i])]["d"],
            "thin_days": sum(E[i] - M[i] < .1 * E[i] for i in range(len(ds))), "calls": calls, "first_call": first_call,
            "end": E[-1], "pnl": E[-1] - NAV, "ret": (E[-1] / NAV - 1) * 100, "mdd": ddp, "fin": r["fin"], "lev_avg": stt.mean(o["lev"] for o in ds if o["lev"] is not None),
            "users": users, "users_day": str(d), "conc_days": sum(o["conc_binds"] for o in ds)}

print("lev_margin_report: running the ladder ...")
import math
k100 = math.floor(PB.solve(1.0)["k"] * 100) / 100              # round DOWN so the capacity row never tips over
FACT = sorted({1.0, 1.5, 2.0, 2.5, 3.0, 3.5, round(k100, 2), 4.0, 4.5, 5.0, 6.0})
DESK = run(1.0, compound=False, exact=True, financing=False)          # the desk exactly as booked
R = {f: run(f) for f in FACT}
k100_fx = math.floor(PB.solve(1.0, compound=False)["k"] * 100) / 100
FX = sorted({1.0, 2.0, 4.0, 6.0, 8.0, 10.0, 12.0, round(k100_fx, 2), 16.0})
RX = {f: run(f, compound=False) for f in FX}
json.dump({"asof": ASOF, "k100": k100, "k100_fixed": k100_fx, "desk": {k: v for k, v in DESK.items() if k not in ("E", "M", "util", "sec", "fut")},
           "compounding": {str(f): {k: v for k, v in r.items() if k not in ("E", "M", "util", "sec", "fut")} for f, r in R.items()},
           "fixed": {str(f): {k: v for k, v in r.items() if k not in ("E", "M", "util", "sec", "fut")} for f, r in RX.items()}},
          open(BASE / "backtest" / "lev_margin.json", "w", encoding="utf-8"), indent=1, default=str)

# ───────────────────────── charts ─────────────────────────
ok = [f for f in FACT if not R[f]["calls"]]; over = [f for f in FACT if R[f]["calls"]]
cmap = plt.get_cmap("viridis")
def col(f): return cmap(0.15 + 0.75 * (FACT.index(f) / max(1, len(FACT) - 1)))
def ch_maint():
    fig, ax = plt.subplots(figsize=(7.2, 3.0)); ax.plot(X, DESK["M"], color=INK, lw=1.4, ls="--", label="desk as booked")
    for f in FACT:
        r = R[f]; ax.plot(X, r["M"], color=col(f), lw=1.9 if f in (1.0, round(k100, 2)) else 1.1, ls="-" if f in ok else ":", label=f"{f:g}x" + ("" if f in ok else " (margin call)"))
    ax.yaxis.set_major_formatter(MONEY); ax.set_title("IBKR Portfolio Margin maintenance, $ at each close"); ax.legend(ncol=4, fontsize=6.6, loc="upper left"); return fig_img(fig)
def ch_heat():
    fig, ax = plt.subplots(figsize=(7.2, 2.9)); Z = [R[f]["util"] for f in FACT]
    cm = LinearSegmentedColormap.from_list("m", ["#eef3f6", TEAL, GOLD, RED, "#5c1a14"])
    im = ax.imshow(Z, aspect="auto", cmap=cm, vmin=0, vmax=140, extent=[0, len(X), len(FACT) - .5, -.5], interpolation="nearest")
    ax.set_yticks(range(len(FACT))); ax.set_yticklabels([f"{f:g}x" for f in FACT]); ax.grid(False)
    tk = [i for i, d in enumerate(X) if d.day in (1, 15)]; ax.set_xticks([i + .5 for i in tk]); ax.set_xticklabels([X[i].strftime("%b %d") for i in tk])
    for fi, f in enumerate(FACT):
        for i, u in enumerate(R[f]["util"]):
            if u > 100: ax.plot(i + .5, fi, marker="x", color="white", ms=3.2, mew=.9)
    cb = fig.colorbar(im, ax=ax, fraction=.025, pad=.01); cb.ax.tick_params(labelsize=6.5); cb.set_label("% of equity", fontsize=7)
    ax.set_title("Margin as % of equity, every session × every factor (× = requirement above equity: margin call)"); return fig_img(fig)
def ch_peak():
    fig, ax = plt.subplots(figsize=(3.4, 2.4)); xs = range(len(FACT))
    ax.bar(xs, [R[f]["peak_sec"] for f in FACT], color=TEAL, label="securities (TIMS)")
    ax.bar(xs, [R[f]["peak_fut"] for f in FACT], bottom=[R[f]["peak_sec"] for f in FACT], color=GOLD, label="futures")
    ax.plot(xs, [R[f]["E"][PB.DAYS.index(date.fromisoformat(R[f]["peak_m_day"]))] for f in FACT], color=INK, marker="o", ms=3, lw=1, label="equity that day")
    ax.set_xticks(list(xs)); ax.set_xticklabels([f"{f:g}" for f in FACT], fontsize=6.8); ax.set_xlabel("size factor", fontsize=7); ax.yaxis.set_major_formatter(MONEY)
    ax.set_title("Peak-day margin $ vs equity"); ax.legend(fontsize=6.3); return fig_img(fig, 3.35)
def ch_excess():
    fig, ax = plt.subplots(figsize=(3.4, 2.4)); xs = range(len(FACT)); v = [R[f]["min_excess"] for f in FACT]
    ax.bar(xs, v, color=[GREEN if x > .25 * NAV else GOLD if x > 0 else RED for x in v]); ax.axhline(0, color=INK, lw=.7)
    ax.set_xticks(list(xs)); ax.set_xticklabels([f"{f:g}" for f in FACT], fontsize=6.8); ax.set_xlabel("size factor", fontsize=7); ax.yaxis.set_major_formatter(MONEY)
    ax.set_title("Lowest excess liquidity (equity − margin)"); return fig_img(fig, 3.35)

# ───────────────────────── document ─────────────────────────
pdf = OUTD / f"TEF_Margin_Dollars_{ASOF}.pdf"
doc = BaseDocTemplate(str(pdf), pagesize=letter, leftMargin=.75 * inch, rightMargin=.75 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch,
                      title="Traveler's Exhaustion Fund - Portfolio Margin Dollars by Size Factor", author="AlphaQuery Intelligence")
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Traveler's Exhaustion Fund", "Margin Dollars by Size Factor", "IBKR Portfolio Margin used by our booked trades, from 1x to the limit",
    [f"Every desk trade booked {START} to {ASOF}, exactly as traded", f"Size factors {FACT[0]:g}x to {FACT[-1]:g}x; full capacity is reached at {k100:.2f}x",
     "Maintenance and initial margin $, excess liquidity, margin calls, biggest margin users"],
    [f"Prepared {date.today():%B %d, %Y}. CONFIDENTIAL - for discussion only; not an offer to sell or a solicitation of an offer to buy any interest.",
     "Hypothetical results: a simulation of model-ledger trades at larger size. Not audited, not actual trading. Read Important Information (last page)."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)],
                 onPage=footer(f"TEF · Portfolio Margin Dollars by Size Factor · {START} to {ASOF} · Confidential · hypothetical simulation, see Important Information"))])
r1, rk = DESK, R[round(k100, 2)]
first_over = min(over) if over else None
E_ = [NextPageTemplate("body"), PageBreak(), Pp("SUMMARY", "kick"), Pp("How many margin dollars each size uses", "h1"),
      Pp(f"Every booked trade is re-run at a size factor: the factor is each trade's size relative to the desk's own at the start, and sizes then grow with equity "
         f"(so the 1x run is slightly larger than the desk as booked by October; the desk's own figures are the first row). Each session the scaled book is "
         f"margined under IBKR Portfolio Margin and the requirement is recorded in dollars. Full capacity - margin equal to equity on the heaviest day - is reached at "
         f"<b>{k100:.2f}x</b>; past it the account would have met a margin call, and those rows are shown to mark the edge, not as achievable results."),
      kpis([("Desk · peak margin", ub(r1["peak_m"]), f'{r1["peak_util"]:.0f}% of equity · {r1["peak_m_day"][5:]}', SLATE),
            ("Desk · average margin", ub(r1["avg_m"]), f'{r1["avg_util"]:.0f}% of equity', SLATE),
            (f"{k100:.2f}x · peak margin", ub(rk["peak_m"]), f'{rk["peak_util"]:.0f}% of equity · {rk["peak_m_day"][5:]}', RED),
            ("First margin call", f"{first_over:g}x" if first_over else "none", (f'{R[first_over]["first_call"][5:]} · {len(R[first_over]["calls"])} session(s)' if first_over else ""), RED)]),
      Spacer(1, 8)]
rows = [["Factor", "Avg margin", "Peak margin (day)", "Peak initial", "Peak % equity", "Lowest excess liquidity", "Margin-call days", "Return", "Max DD"],
        ["Desk as booked", ub(DESK["avg_m"]), f'{ub(DESK["peak_m"])} ({DESK["peak_m_day"][5:]})', ub(DESK["peak_init"]), f'{DESK["peak_util"]:.0f}%',
         f'${DESK["min_excess"]:,.0f}', "0", pc(DESK["ret"], 0), pc(DESK["mdd"])]]
for f in FACT:
    r = R[f]; bad = bool(r["calls"])
    rows.append([f"{f:g}x" + (" ★" if f == round(k100, 2) else ""), ub(r["avg_m"]), f'{ub(r["peak_m"])} ({r["peak_m_day"][5:]})', ub(r["peak_init"]), f'{r["peak_util"]:.0f}%',
                 (m(r["min_excess"]) if r["min_excess"] < 0 else f'${r["min_excess"]:,.0f}'), (f'<font color="{RED}"><b>{len(r["calls"])}</b> (from {r["first_call"][5:]})</font>' if bad else "0"),
                 (f'<font color="{MUTE}">{pc(r["ret"], 0)}*</font>' if bad else pc(r["ret"], 0)), (f'<font color="{MUTE}">{pc(r["mdd"])}*</font>' if bad else pc(r["mdd"]))])
E_ += [table(rows, [.78, .62, 1.05, .62, .6, .9, .92, .7, .65]),
       Pp(f"★ full capacity: the largest factor whose heaviest day stays at or under equity. * Not achievable: IBKR would have liquidated positions at the first margin call; "
          f"the replay keeps them, so the figure is shown only to mark the edge. Initial margin = 110% of maintenance (needed to OPEN positions; maintenance is what must be held). "
          f"Sizes compound: a 2x run trades 2x the desk's size scaled by equity at each entry.", "s")]
E_ += [PageBreak(), Pp("1 · THE MARGIN MAP", "kick"), Pp("Every session, every factor", "h1"), ch_maint(), ch_heat(),
       Pp(f"Read across a row to see one size through time; read down a column to see one day at every size. The heaviest stretch is late September to early October "
          f"(peak {r1['peak_util_day']} for the desk as booked). Margin calls begin at {first_over:g}x on {R[first_over]['first_call']}." if first_over else "No factor in this ladder met a margin call.", "s"),
       side_by_side(ch_peak(), ch_excess()),
       Pp("Peak-day margin splits into the securities requirement (TIMS stress of stocks, ETFs and options, or the house concentration test where larger) and futures "
          "(IBKR overnight what-if per structure where probed, otherwise desk estimates). Excess liquidity is what is left before IBKR acts; green = more than 25% of the starting $1.25M.", "s")]
# heaviest-day users at 1x, ~2x, full capacity
def users_tbl(f):
    r = DESK if f == "desk" else R[f]; tot = r["M"][PB.DAYS.index(date.fromisoformat(r["users_day"]))]
    return KeepTogether([Pp(("Desk as booked" if f == "desk" else f"{f:g}x") + f" · heaviest day {r['users_day']} · total {ub(tot)} on equity {ub(r['E'][PB.DAYS.index(date.fromisoformat(r['users_day']))])}", "h2"),
                         table([["Margin user", "Margin $", "Share of the day's total"]] + [[u, f"${v:,.0f}", f"{v / tot * 100:.0f}%"] for u, v in r["users"]], [3.6, 1.6, 1.8])])
E_ += [PageBreak(), Pp("2 · WHAT USES THE MARGIN", "kick"), Pp("The biggest margin users on the heaviest day", "h1"),
       Pp("Per-underlying stress requirement (stocks and their options netted within one name; no offset between different names) and per-position futures margin. "
          "Shares can sum to more than 100% when the book-level concentration test or index-group offsets change the total."),
       users_tbl("desk"), users_tbl(2.0), users_tbl(round(k100, 2))]
frows = [["Factor", "Avg margin", "Peak margin (day)", "Peak % equity", "Lowest excess liquidity", "Margin-call days", "Return"]]
for f in FX:
    r = RX[f]; bad = bool(r["calls"])
    frows.append([f"{f:g}x" + (" ★" if f == round(k100_fx, 2) else ""), ub(r["avg_m"]), f'{ub(r["peak_m"])} ({r["peak_m_day"][5:]})', f'{r["peak_util"]:.0f}%',
                  (m(r["min_excess"]) if r["min_excess"] < 0 else f'${r["min_excess"]:,.0f}'), (f'<font color="{RED}"><b>{len(r["calls"])}</b> (from {r["first_call"][5:]})</font>' if bad else "0"),
                  (f'<font color="{MUTE}">{pc(r["ret"], 0)}*</font>' if bad else pc(r["ret"], 0))])
E_ += [PageBreak(), Pp("APPENDIX", "kick"), Pp("Fixed $1.25M sizing base", "h1"),
       Pp(f"The same ladder with every trade sized off $1.25M throughout (no compounding). Margin dollars then scale exactly with the factor, while equity grows with the "
          f"gains, so the ceiling sits much higher - full capacity at <b>{k100_fx:.1f}x</b> - but only because profits arrived before the heaviest days; in a different "
          f"order those sizes would have met a margin call early."),
       table(frows, [.7, .85, 1.35, .8, 1.2, 1.25, .85]),
       Spacer(1, 10), Pp("Method", "h2"),
       *bullets(["<b>Replay.</b> pm_backtest.py: every booked trade with its daily marks and cumulative P&amp;L from the model ledger; one size factor per run, rounded to whole shares and contracts.",
                 "<b>Margin each close.</b> IBKR Portfolio Margin (OCC TIMS): stocks and sector ETFs ±15%, broad-index ETFs −8/+6% with 90% group offset, options repriced with implied-volatility shocks, "
                 "option minimum, house concentration test; futures at IBKR overnight what-if per structure where probed, desk estimates otherwise; initial = 110% of maintenance.",
                 "<b>Not modelled.</b> Intraday margin peaks (closes only), forced liquidation (positions are kept past a margin call), slippage, changes in exchange margins over time."]),
       Spacer(1, 6), KeepTogether([Pp("Important information", "h2"),
       Pp("Provided by AlphaQuery Intelligence for discussion only; not an offer to sell or a solicitation of an offer to buy any interest. All figures are hypothetical: a simulation "
          "of model-ledger trades at larger size under assumed IBKR Portfolio Margin rules, not actual trading, not audited. Margin requirements are AlphaQuery's reading of published "
          "IBKR and OCC methodology and IBKR what-if figures; actual requirements can differ and can change without notice. Leverage magnifies losses; an account at or near "
          "100% margin usage can be liquidated without notice. Past performance is not indicative of future results.", "s")])]
doc.build(E_)
print("saved", pdf)
for f in FACT:
    r = R[f]; print(f"{f:5g}x avg {r['avg_m']:>11,.0f} peak {r['peak_m']:>11,.0f} ({r['peak_util']:.0f}%) minExcess {r['min_excess']:>12,.0f} calls {len(r['calls'])} ret {r['ret']:+.0f}%")
