"""unusual_moves.py - the UNUSUAL MOVES screen (Brad 2026-11-13: "a new totally different testing mechanism ... we only test unusual behavior as
defined by price and performance ... across single name, index, etf, debt, ratio spreads everything. We index off normal movement in the asset and
begin to read on unusual days ... a screen model that shows movement and is silo'd into a daily briefing ... start with any up or down daily move
that is in the top/bottom 10% of all daily moves for that asset from 2023-current"; then "lets use your ideas and deliver in both").

A SCREEN, NOT A SIGNAL: no size, no trade, no pass/fail. It says "this move is abnormal for this asset" and lets the house tests (Query Machine,
truth test, structures) decide what is worth more work.

v1 lens = the close-to-close daily move. For each instrument (the MA Stretch Lab universe: rc_hist stocks / equity ETFs / bond ETFs / futures,
every pairs.csv ratio, plus the main indexes; yields move in basis points, everything else in %):
  * RANK = the day's move against the instrument's OWN daily moves since 2023-01-01, CAUSAL (each day only against the days before it, needs 252
    prior moves, so ranks start in early 2024). Tiers: top/bottom 10% (screen net), 2.5% and 1% (the headline).
  * VOL MULTIPLE = the move / the standard deviation of the previous 63 daily moves (a second ruler that sees volatility regimes).
  * CLUSTERS = flags grouped by theme / sector / class, with the share of each group that flagged (one event, not N names).
  * OWN RECORD = after the instrument's past 10%-tail days on the same side (causal, episodes >= 5 sessions apart), share up 5 and 21 sessions on
    vs its normal share. Context only.
  * SCREEN CONTEXT = per class and side: after past 10%-tail days, the class-median 5-session move minus each name's own drift, one observation per
    date, binomial vs 50%, Benjamini-Hochberg. Says whether the screen has been predictive, not whether today's flag is a trade.
Data suspects (a > 50% one-day move in the last 63 sessions, a futures roll-sized day) are listed apart, never ranked.

Outputs: web/data/unusual_moves.json (PUBLIC research: no held / live data), backtest/unusual_moves.json (private: + held markers, for the Morning
Desk), reports/Unusual_Moves_<asof>.pdf (daily briefing). Every 10%-tail flag goes to the idea ledger only (idea_feeds.LEDGER_ONLY, feed 'unusual',
dir = the move's own direction, horizon 5) so the screen itself gets a forward record. Run: morning_refresh.ps1 (settled closes), before the Morning Desk.
   python unusual_moves.py [--no-pdf]
"""
import argparse, bisect, json, math, sys
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download
from scipy.stats import binomtest
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import ma_stretch_lab as MSL
from regime_blend import SEMIS, MEMORY, ENERGY
from synthetic_symbols import SYNTHETIC

ap = argparse.ArgumentParser(); ap.add_argument("--no-pdf", action="store_true"); A = ap.parse_args()
START, WARM, VOLN = pd.Timestamp("2023-01-01"), 252, 63
TIERS = ((0.99, "1%"), (0.975, "2.5%"), (0.90, "10%"))
CLASS = {"stocks": "Single stocks", "equity_etfs": "Equity ETFs", "bond_etfs": "Bond ETFs", "futures": "Futures", "ratios": "Ratio spreads", "index": "Indexes"}
INDEXES = {"^GSPC": "S&P 500", "^NDX": "Nasdaq 100", "^DJI": "Dow Jones", "^RUT": "Russell 2000", "^VIX": "VIX", "^MOVE": "MOVE (bond vol)",
           "^IRX": "US 3m yield", "^FVX": "US 5y yield", "^TNX": "US 10y yield", "^TYX": "US 30y yield", "^N225": "Nikkei 225", "^STOXX50E": "Euro Stoxx 50",
           "^FTSE": "FTSE 100", "^HSI": "Hang Seng", "DX-Y.NYB": "US dollar index"}
YIELDS = {"^IRX", "^FVX", "^TNX", "^TYX"}
VOLX = ("^VIX", "^MOVE", "^VVIX", "VXX", "UVXY", "VIXY")
NEO = {"CRWV", "NBIS", "IREN", "APLD", "CIFR", "WULF", "CORZ", "GLXY"}; AI = {"ORCL", "VRT", "ANET", "DELL", "PLTR", "SMCI", "HPE"}
SEMI = set(SEMIS) | set(MEMORY) | set(SYNTHETIC["SMHEW"]["members"]); ENER = {t for t in ENERGY if "=" not in t}
FUTFAM = {**{r: "Energy futures" for r in ("CL", "HO", "RB", "NG", "BZ")}, **{r: "Metals futures" for r in ("GC", "SI", "HG", "PL", "PA")},
          **{r: "Grain futures" for r in ("ZC", "ZW", "KE", "ZS", "ZL", "ZM", "ZO", "ZR")}, **{r: "Livestock futures" for r in ("LE", "HE", "GF")},
          **{r: "Softs futures" for r in ("KC", "SB", "CC", "CT", "OJ")}, **{r: "Rates futures" for r in ("ZT", "ZF", "ZN", "ZB", "UB", "TN", "GBL", "GBM", "GBS", "GBX")},
          **{r: "FX futures" for r in ("6E", "6J", "6B", "6A", "6C", "6S", "DX")}, **{r: "Index futures" for r in ("ES", "NQ", "YM", "RTY")}}

# ── universe ──
S = MSL.load_universe()
try:
    ix = yf.download(list(INDEXES), start="2021-01-01", auto_adjust=True, progress=False)["Close"]; ix.index = pd.to_datetime(ix.index).tz_localize(None)
    for t, nm in INDEXES.items():
        if t in ix and ix[t].notna().sum() > 400: S[t] = {"c": ix[t].dropna(), "g": "index", "label": nm}
except Exception as e:
    print(f"  indexes not loaded: {e}")
try:
    SECTOR = {x["t"]: x.get("sector") or "" for x in json.loads((BASE / "web/data/earnings_universe.json").read_text(encoding="utf-8"))["stocks"]}
except Exception:
    SECTOR = {}
try:
    EC = json.loads((BASE / "web/data/earnings_calendar.json").read_text(encoding="utf-8")).get("names", {})
except Exception:
    EC = {}

def cluster_of(t, x):
    g = x["g"]
    if g == "ratios": return "Ratio spreads" + (f" · {x['fam']}" if x.get("fam") else "")
    if g == "futures": return FUTFAM.get(t.replace("=F", ""), "Futures")
    if g == "index": return "Rates" if t in YIELDS else "Volatility" if t in VOLX else "Indexes"
    if g == "bond_etfs": return "Bond ETFs"
    if t in NEO: return "Neoclouds"
    if t in SEMI: return "Semis & memory"
    if t in AI: return "AI infrastructure"
    if t in ENER: return "Energy"
    if g == "equity_etfs": return "Equity ETFs"
    return SECTOR.get(t) or "Other stocks"

# the session being screened = the most common last date among stocks (rc_hist + the nightly cache)
lasts = pd.Series([x["c"].dropna().index[-1] for x in S.values() if x["g"] == "stocks" and len(x["c"].dropna())])
ASOF = lasts.value_counts().idxmax() if len(lasts) else pd.Timestamp(date.today())
print(f"unusual_moves: {len(S)} instruments, screening {ASOF.date()}")

def tier_of(p):
    for th, lab in TIERS:
        if p >= th: return "up", lab
        if p <= 1 - th: return "down", lab
    return None, None

rows, suspects, stale, past, n_eval = [], [], [], [], 0      # past: (class, side, date, fwd5 - drift) for the screen-context test
for t, x in S.items():
    c = x["c"].dropna(); c = c[~c.index.duplicated()].sort_index()
    if len(c) < WARM + 80: continue
    if c.index[-1] < ASOF: stale.append(t); continue
    c = c[c.index <= ASOF]
    bp = t in YIELDS
    r = (c.diff() * 100 if bp else c.pct_change() * 100).dropna()       # bp for yields, % for everything else
    r = r.replace([np.inf, -np.inf], np.nan).dropna()
    if x["g"] not in ("ratios", "index") and r.tail(252).std() * math.sqrt(252) < 3: continue   # cash-like
    w = r[r.index >= START]
    if len(w) < WARM + 1: continue
    n_eval += 1
    vals, dts = w.values, w.index
    # causal rank inside the since-2023 window (strictly below, ties half), vol multiple vs the previous 63 moves
    srt, pct = [], np.full(len(vals), np.nan)
    for i, v in enumerate(vals):
        if i >= WARM:
            lo, hi = bisect.bisect_left(srt, v), bisect.bisect_right(srt, v)
            pct[i] = (lo + 0.5 * (hi - lo)) / len(srt)
        bisect.insort(srt, v)
    allr = r.values; pos = {d: k for k, d in enumerate(r.index)}
    cc = c.reindex(r.index).values
    mean5 = np.nanmean([(cc[k + 5] / cc[k] - 1) * 100 for k in range(len(cc) - 5)]) if not bp else np.nanmean([cc[k + 5] - cc[k] for k in range(len(cc) - 5)])
    def fwd(k, h): return None if k + h >= len(cc) else ((cc[k + h] - cc[k]) if bp else (cc[k + h] / cc[k] - 1) * 100)
    # past 10%-tail days (not today) -> own record + screen context
    own = {"up": {5: [], 21: []}, "down": {5: [], 21: []}}; lastk = {"up": -99, "down": -99}
    for i in range(WARM, len(vals) - 1):
        sd, _ = tier_of(pct[i])
        if not sd: continue
        k = pos[dts[i]]
        f5 = fwd(k, 5)
        if f5 is not None: past.append((x["g"], sd, str(dts[i].date()), f5 - mean5))
        if k - lastk[sd] >= 5:
            lastk[sd] = k
            for h in (5, 21):
                f = fwd(k, h)
                if f is not None: own[sd][h].append(f)
    p_now = pct[-1]; side, tier = tier_of(p_now)
    if dts[-1] != ASOF or not side: continue
    prior = allr[-VOLN - 1:-1]; sdv = float(np.std(prior, ddof=1)) if len(prior) > 10 else np.nan
    move = float(vals[-1]); vm = move / sdv if sdv and sdv > 0 else None
    jump = (t not in VOLX) and not bp and (r.tail(63).abs() > 50).any()
    roll = x["g"] == "futures" and vm is not None and abs(vm) > 6 and abs(move) > 6
    base = {h: (np.mean([f > 0 for f in (fwd(k, h) for k in range(len(cc) - h)) if f is not None]) * 100) for h in (5, 21)}
    rec = {h: ({"n": len(own[side][h]), "up": round(float(np.mean([f > 0 for f in own[side][h]]) * 100), 1), "bup": round(float(base[h]), 1),
                "med": round(float(np.median(own[side][h])), 2)} if own[side][h] else None) for h in (5, 21)}
    e = EC.get(t) or {}
    ern_react = any(str(p.get("session")) == str(ASOF.date()) for p in (e.get("past") or [])[:2])
    nxt = (e.get("next") or {}).get("date")
    ern_soon = bool(nxt) and str(ASOF.date()) < nxt <= str((ASOF + pd.tseries.offsets.BDay(10)).date())
    row = {"t": t, "label": x.get("label", t), "class": x["g"], "cluster": cluster_of(t, x), "side": side, "tier": tier, "move": round(move, 2),
           "unit": "bp" if bp else "%", "pct": round(float(p_now) * 100, 1), "volx": round(vm, 1) if vm is not None else None,
           "px": round(float(c.iloc[-1]), 4), "n_hist": len(srt) - 1, "own": rec,
           "earnings": "reaction" if ern_react else (f"reports {nxt}" if ern_soon else "")}
    (suspects if (jump or roll) else rows).append(dict(row, why=("a >50% one-day move in the last 63 sessions" if jump else "futures roll-sized day") if (jump or roll) else None))

if n_eval < 200:
    print(f"unusual_moves: only {n_eval} instruments have a close for {ASOF.date()} - data not in yet, not building"); sys.exit(0)
order = {"1%": 0, "2.5%": 1, "10%": 2}
rows.sort(key=lambda r: (order[r["tier"]], -abs(r["pct"] - 50)))

# ── clusters: share of each group that flagged today ──
scanned = {}
for t, x in S.items():
    c = x["c"].dropna()
    if len(c) and c.index[-1] >= ASOF: scanned.setdefault(cluster_of(t, x), set()).add(t)
CL = {}
for r_ in rows:
    k = CL.setdefault(r_["cluster"], {"cluster": r_["cluster"], "up": 0, "down": 0, "top_up": 0, "top_down": 0, "names": []})
    k[r_["side"]] += 1
    if r_["tier"] != "10%": k["top_" + r_["side"]] += 1
    k["names"].append(r_["t"])
clusters = []
for k in CL.values():
    n = len(scanned.get(k["cluster"], ())) or 1
    k["scanned"] = n; k["share"] = round((k["up"] + k["down"]) / n * 100); k["names"] = k["names"][:8]
    k["read"] = ("one move: " if k["share"] >= 40 and k["up"] + k["down"] >= 4 else "") + (f"{k['up']} up" if k["up"] else "") + (" / " if k["up"] and k["down"] else "") + (f"{k['down']} down" if k["down"] else "")
    clusters.append(k)
clusters.sort(key=lambda k: (-(k["share"] >= 40 and k["up"] + k["down"] >= 4), -(k["top_up"] + k["top_down"]), -(k["up"] + k["down"])))   # group-wide moves first

# ── screen context: has a 10%-tail day been followed by a fade or a continuation, per class and side? ──
P = pd.DataFrame(past, columns=["g", "side", "d", "f5"]); cells = []
for g in CLASS:
    for sd in ("up", "down"):
        day = P[(P.g == g) & (P.side == sd)].groupby("d")["f5"].median()
        if len(day) < 20: continue
        fade = (day < 0) if sd == "up" else (day > 0); k = int(fade.sum())
        cells.append({"g": g, "side": sd, "days": len(day), "fade": round(k / len(day) * 100, 1), "med": round(float(day.median()), 2),
                      "p": float(binomtest(k, len(day), .5).pvalue)})
ps = sorted(range(len(cells)), key=lambda i: cells[i]["p"]); qm = 1.0
for rk, i in enumerate(ps, 1): cells[i]["qr"] = cells[i]["p"] * len(cells) / rk
for i in reversed(ps): qm = min(qm, cells[i]["qr"]); cells[i]["q"] = round(min(1, qm), 3)
for c_ in cells:
    c_.pop("qr", None)
    c_["read"] = ("fades" if c_["fade"] >= 55 else "keeps going" if c_["fade"] <= 45 else "no lean") if c_["q"] <= 0.20 else "no edge"

ntier = {lab: {"up": sum(1 for r in rows if r["tier"] == lab and r["side"] == "up"), "down": sum(1 for r in rows if r["tier"] == lab and r["side"] == "down")} for _, lab in TIERS}
out = {"asof": str(ASOF.date()), "built": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"), "window_start": str(START.date()), "warm": WARM,
       "n_universe": len(S), "n_eval": n_eval, "n_stale": len(stale), "tiers": ntier, "rows": rows, "clusters": clusters, "suspects": suspects, "context": cells,
       "method": "Daily close-to-close move ranked against the instrument's own daily moves since 2023-01-01, causal (each day vs the days before it, 252+ prior). "
                 "Tiers 10% / 2.5% / 1% each tail. Vol multiple = move / sd of the previous 63 moves. A screen: no size, no trade."}
(BASE / "web/data/unusual_moves.json").write_text(json.dumps(out, separators=(",", ":"), default=str), encoding="utf-8")
print(f"unusual_moves {ASOF.date()}: {n_eval} ranked ({len(stale)} stale) -> {len(rows)} flags: " +
      ", ".join(f"{lab} {v['up']} up / {v['down']} down" for lab, v in ntier.items()) + f"; {len(suspects)} data suspects; {len(clusters)} clusters")
for k in clusters[:8]: print(f"   {k['cluster']:<28} {k['up']:>3} up {k['down']:>3} down of {k['scanned']:>3} ({k['share']}%)  {', '.join(k['names'][:6])}")

# ── private copy with the live book (Morning Desk + the PDF; never in web/) ──
try:
    import flash; HELD = {}
    for h in flash.held_book(): HELD.setdefault(h["sym"], h["dir"])
except Exception as e:
    print(f"  held book unavailable: {e}"); HELD = {}
def held_of(t):
    if t in HELD: return f"held {HELD[t]}"
    legs = t.split("/") if "/" in t else []
    if len(legs) == 2 and all(l in HELD for l in legs) and HELD[legs[0]] != HELD[legs[1]]: return f"pair held {'long' if HELD[legs[0]] == 'long' else 'short'}"
    return ""
for r_ in rows: r_["held"] = held_of(r_["t"])
(BASE / "backtest/unusual_moves.json").write_text(json.dumps(out, separators=(",", ":"), default=str), encoding="utf-8")

if A.no_pdf: sys.exit(0)
# ───────────────────────── PDF briefing ─────────────────────────
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.platypus import BaseDocTemplate, Frame, NextPageTemplate, PageBreak, PageTemplate, Spacer, TableStyle
from pdf_kit import MUTE, RED, Pp, table, footer, cover
OUT = BASE / "reports" / f"Unusual_Moves_{ASOF.date()}.pdf"
def mv(r): return f'{r["move"]:+.1f} bp' if r["unit"] == "bp" else f'{r["move"]:+.2f}%'
def ownt(r, h):
    o = r["own"].get(h)
    return "—" if not o else f'{o["up"]:.0f}% <font color="{MUTE}">vs {o["bup"]:.0f} · n{o["n"]}</font>'
def style(tb, hdr=()):
    tb.setStyle(TableStyle([("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)] +
                           [("BACKGROUND", (0, i), (-1, i), colors.HexColor("#e8eef1")) for i in hdr] + [("SPAN", (0, i), (-1, i)) for i in hdr])); return tb
def flag_tbl(rr):
    t = [["Instrument", "Move", "Rank", "Vol x", "After past tails: 5d up", "21d up", "Note"]]; hdr = []; cur = None
    for r in sorted(rr, key=lambda r: (r["cluster"], -r["move"])):
        if r["cluster"] != cur: cur = r["cluster"]; hdr.append(len(t)); t.append([f"<b>{cur}</b>", "", "", "", "", "", ""])
        nm = r["t"] + (f' <font size="6" color="{MUTE}">{r["label"][:20]}</font>' if r["label"] != r["t"] else "") + (f' <font size="6" color="{RED}"><b>{r["held"]}</b></font>' if r.get("held") else "")
        t.append([nm, mv(r), f'{r["pct"]:.1f} · {r["tier"]}', "" if r["volx"] is None else f'{r["volx"]:+.1f}', ownt(r, 5), ownt(r, 21), r["earnings"]])
    return style(table(t, [1.85, .7, .8, .45, 1.25, 1.1, .85]), hdr)
doc = BaseDocTemplate(str(OUT), pagesize=letter, leftMargin=.7 * inch, rightMargin=.7 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch,
                      title=f"Unusual Moves - {ASOF.date()}", author="AlphaQuery Intelligence")
top = [r for r in rows if r["tier"] != "10%"]; n1 = sum(1 for r in rows if r["tier"] == "1%")
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Unusual Moves", f"Session of {ASOF:%A, %B %d, %Y}", "Every instrument whose daily move ranks in its own top or bottom 10% since 2023",
    [f"{n_eval} instruments ranked: single stocks, ETFs, bond ETFs, futures, ratio spreads, indexes and yields",
     f"{len(rows)} flags · {len(top)} in the 2.5% tails · {n1} in the 1% tails · {len(suspects)} data suspects set aside",
     "Clusters first: one event across many names is one event"],
    ["CONFIDENTIAL - internal research. A screen of unusual price behaviour, not a signal, a size or a recommendation.",
     "Anything here still goes through the house tests (Query Machine, truth test, structures) before the desk."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=footer(f"Unusual Moves · {ASOF.date()} · internal research"))])
summ = [["Tail", "Up", "Down"]] + [[f"{lab} tail", v["up"], v["down"]] for lab, v in ntier.items()]
clt = [["Cluster", "Flagged up", "Flagged down", "Of", "Share", "In the 2.5% tails", "Names"]] + [[k["cluster"], k["up"], k["down"], k["scanned"], f'{k["share"]}%',
       k["top_up"] + k["top_down"], ", ".join(k["names"][:6])] for k in clusters[:25]]
E = [NextPageTemplate("body"), PageBreak(), Pp("TODAY", "kick"), Pp(f"{len(rows)} unusual moves on {ASOF:%b %d}", "h1"),
     Pp(f"Each instrument's close-to-close move ranked against its own daily moves since {START:%b %Y}, each day only against the days before it. "
        "The 10% tails are the screen's net; the 2.5% and 1% tails are the headline. Vol x = the move in multiples of the instrument's typical daily move "
        "over the previous 63 sessions. Yields are in basis points; ratio spreads are A/B."), style(table(summ, [2.2, 1.2, 1.2])),
     Spacer(1, 6), Pp("Clusters", "h2"), style(table(clt, [1.9, .7, .75, .4, .5, .85, 2.0])),
     Pp("A cluster with a large share flagged is one event across many names, not many separate ideas.", "s")]
hl = [r for r in rows if r.get("held")]
if hl: E += [Pp("In the book", "h2"), flag_tbl(hl)]
E += [PageBreak(), Pp("1 · THE HEADLINE", "kick"), Pp("2.5% and 1% tails", "h1"), flag_tbl(top) if top else Pp("No move reached the 2.5% tails today."),
      PageBreak(), Pp("2 · THE NET", "kick"), Pp("10% tails (not in the headline)", "h1"), flag_tbl([r for r in rows if r["tier"] == "10%"]),
      Pp("Rank = the share of the instrument's earlier since-2023 daily moves below today's. After past tails = after every earlier 10%-tail day on the same side "
         "(episodes at least 5 sessions apart), the share of 5- and 21-session moves that finished higher, vs the instrument's normal share. Context, not a test.", "s")]
if suspects: E += [Pp("Set aside - data suspects", "h2"), table([["Instrument", "Class", "Move", "Why"]] + [[s["t"], CLASS[s["class"]], mv(s), s["why"]] for s in suspects], [1.6, 1.2, .9, 3.4])]
gc = [["Class · side", "Days", "Faded", "Median 5d (drift-adj.)", "p", "BH q", "Read"]] + [[f'{CLASS[c["g"]]} · {c["side"]} day', c["days"], f'{c["fade"]:.0f}%',
      f'{c["med"]:+.2f}', f'{c["p"]:.3f}', f'{c["q"]:.2f}', c["read"]] for c in cells]
E += [PageBreak(), Pp("3 · HAS THE SCREEN BEEN PREDICTIVE?", "kick"), Pp("Screen context", "h1"),
      Pp("Every earlier 10%-tail day of every instrument since early 2024, ranked the same causal way. For each date, the class median of the next 5 sessions' "
         "move minus each name's own average 5-session move (so drift cannot fake a fade). Faded = share of dates where that median went against the day's move. "
         "Benjamini-Hochberg across cells; a read needs q ≤ 0.20."), table(gc, [2.1, .6, .6, 1.3, .55, .55, 1.0]),
      Pp("A class with no edge means today's flags are unusual, not predictive. The screen's own forward record starts in the idea ledger today.", "s")]
doc.build(E)
print("saved", OUT)
