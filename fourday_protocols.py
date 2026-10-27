"""fourday_protocols.py -> reports/FourDay_Protocols_<date>.pdf + backtest/fourday_protocols.json - is there a TRADE PROTOCOL in the 4-day extremes of the
chartbook funds? (Brad 2026-10-19: "now look at each of these events and lets see if there is a protocol for a trade to be found").

Universe = the 15 tradeable chartbook funds (QQQ SPY IWM MDY RSP QQQE IWD IWF SMH MTUM VLUE EWY SPHB XLP XLE; ^RUI ~ SPY and the memory proxy / DRAM
are left out). Signal = causal expanding percentile (>= 504 sessions) of the 4-day return; washout <= 3rd, stretch >= 97th; an episode starts after 10
sessions out of the zone.
PRE-REGISTERED protocols (12, fixed before any result was seen), per side - washout = LONG, stretch = SHORT (TEF exhaustion):
  1 at the close, hold 5        2 at the close, hold 10
  3 CONFIRMED: enter at the first close in the trade's direction (up day after a washout / down day after a stretch) within 5 sessions, hold 5
  4 TREND: as 1, only when the fund was on the right side of its 200-day MA five sessions before the extreme (above for washouts, below for stretches)
  5 CLUSTER: as 1, only when >= 4 of the 15 funds were at the same extreme within the last 3 sessions
  6 NORMALISE: enter at the close, exit at the first close where the 4-day return is back through zero, at most 10 sessions
Outcome per trade = return in the trade direction, raw and minus the fund's own median return for that hold (drift-adjusted). One observation per
calendar week (the mean of that week's trades). IN-SAMPLE 2001-2014, OUT-OF-SAMPLE 2015+. A protocol is FOUND when the out-of-sample week-hit is
>= 55% with p < 0.10, it survives Benjamini-Hochberg across the 12 out-of-sample tests (q <= 0.20), in-sample agrees in sign, and its random-date
placebo (same funds, same counts) does not do as well.
   python fourday_protocols.py
"""
import bisect, json, sys
from datetime import date
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import matplotlib.pyplot as plt
from scipy.stats import binomtest
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak, PageTemplate, Spacer
BASE = Path(__file__).resolve().parent; sys.path.insert(0, str(BASE))
import tw_model as TWM
from pdf_kit import INK, MUTE, TEAL, GOLD, RED, SLATE, GREEN, PLUM, PCT, Pp, bullets, table, fig_img, side_by_side, footer, cover, pc

FUNDS = ["QQQ", "SPY", "IWM", "MDY", "RSP", "QQQE", "IWD", "IWF", "SMH", "MTUM", "VLUE", "EWY", "SPHB", "XLP", "XLE"]
LO, HI, MINN, GAP, SPLIT, NAV = 3, 97, 504, 10, pd.Timestamp("2015-01-01"), 1_250_000
now = pd.Timestamp.now(); LAST = pd.Timestamp(np.busday_offset(np.datetime64(now.date()), 0 if (now.weekday() >= 5 or now.hour >= 16) else -1, roll="backward"))
px = yf.download(FUNDS, start="1999-01-01", auto_adjust=True, progress=False)["Close"]; px.index = pd.to_datetime(px.index).tz_localize(None); px = px[px.index <= LAST]
def cpct(v):
    h, o = [], np.full(len(v), np.nan)
    for i, x in enumerate(v):
        if np.isnan(x): continue
        k = bisect.bisect_right(h, x); h.insert(k, x)
        if len(h) >= MINN: o[i] = k / len(h) * 100
    return o
F = {}
for t in FUNDS:
    c = px[t].dropna(); v = c.values; r4 = v / np.r_[np.full(4, np.nan), v[:-4]] - 1
    F[t] = {"c": v, "d": c.index, "r4": r4, "pct": cpct(r4), "ma200": pd.Series(v).rolling(200).mean().values,
            "med": {h: float(np.median(v[h:] / v[:-h] - 1)) for h in (5, 10)}, "med_var": None}
# cluster count: funds at each extreme on each date (any of the last 3 sessions)
cal = px.index
zone = {side: pd.DataFrame({t: pd.Series(((F[t]["pct"] <= LO) if side == "low" else (F[t]["pct"] >= HI)), index=F[t]["d"]) for t in FUNDS}).reindex(cal).fillna(False)
        for side in ("low", "high")}
clus = {side: zone[side].rolling(3).max().sum(axis=1) for side in zone}
def episodes(f, side):
    on = (f["pct"] <= LO) if side == "low" else (f["pct"] >= HI); out, last = [], -10 ** 9
    for i in range(len(on)):
        if on[i]:
            if i - last > GAP: out.append(i)
            last = i
    return out
def run(proto, side, t, i0):
    """-> (entry_idx, exit_idx) or None"""
    f = F[t]; c = f["c"]; n = len(c); sg = 1 if side == "low" else -1
    if proto in (1, 4, 5): e, x = i0, i0 + 5
    elif proto == 2: e, x = i0, i0 + 10
    elif proto == 3:
        e = next((j for j in range(i0 + 1, min(i0 + 6, n)) if sg * (c[j] - c[j - 1]) > 0), None)
        if e is None: return None
        x = e + 5
    elif proto == 6:
        e = i0; x = next((j for j in range(i0 + 1, min(i0 + 11, n)) if sg * f["r4"][j] >= 0), i0 + 10)
    if proto == 4:
        k = i0 - 5
        if k < 200 or np.isnan(f["ma200"][k]): return None
        if (c[k] > f["ma200"][k]) != (side == "low"): return None
    if proto == 5 and clus[side].get(f["d"][i0], 0) < 4: return None
    if x >= n: return None
    return e, x
NAMES = {1: "at the close, hold 5", 2: "at the close, hold 10", 3: "confirmed (first close in the trade's direction), hold 5",
         4: "trend filter (right side of the 200-day), hold 5", 5: "cluster (>= 4 of 15 funds at the extreme), hold 5", 6: "exit when the 4-day return normalises (max 10)"}
rng = np.random.default_rng(23)
def evaluate(side, proto, placebo=False):
    trades = []
    for t in FUNDS:
        f = F[t]; ev = episodes(f, side)
        if placebo:
            ok = np.where(~np.isnan(f["pct"]))[0]; ev = sorted(rng.choice(ok, size=min(len(ev), len(ok)), replace=False).tolist())
        for i0 in ev:
            r = run(proto, side, t, i0)
            if not r: continue
            e, x = r; c = f["c"]; sg = 1 if side == "low" else -1; hold = x - e
            ret = sg * (c[x] / c[e] - 1); med = float(np.median(c[hold:] / c[:-hold] - 1)) if hold > 0 else 0.0
            path = sg * (c[e:x + 1] / c[e] - 1)
            trades.append({"t": t, "d0": str(f["d"][i0].date()), "entry": str(f["d"][e].date()), "exit": str(f["d"][x].date()), "hold": int(hold),
                           "ret": float(ret), "adj": float(ret - sg * med), "mae": float(path.min()), "r4": float(f["r4"][i0]), "wk": str(f["d"][i0].to_period("W"))})
    return trades
def stats(tr, lo=None, hi=None):
    tr = [x for x in tr if (lo is None or x["d0"] >= lo) and (hi is None or x["d0"] < hi)]
    if not tr: return None
    wk = {}
    for x in tr: wk.setdefault(x["wk"], []).append(x["adj"])
    wv = [np.mean(v) for v in wk.values()]; k = sum(v > 0 for v in wv); n = len(wv)
    return {"trades": len(tr), "weeks": n, "hit": round(k / n * 100, 1), "p": binomtest(k, n, .5, alternative="greater").pvalue if n else 1,
            "win_raw": round(np.mean([x["ret"] > 0 for x in tr]) * 100, 1), "avg": round(np.mean([x["ret"] for x in tr]) * 100, 2),
            "med": round(float(np.median([x["ret"] for x in tr])) * 100, 2), "avg_adj": round(np.mean([x["adj"] for x in tr]) * 100, 2),
            "mae10": round(float(np.percentile([x["mae"] for x in tr], 10)) * 100, 2), "worst": round(min(x["ret"] for x in tr) * 100, 2),
            "hold": round(np.mean([x["hold"] for x in tr]), 1)}
S0 = str(SPLIT.date()); RES = []
for side in ("low", "high"):
    for p in range(1, 7):
        tr = evaluate(side, p); pl = evaluate(side, p, placebo=True)
        RES.append({"side": side, "p": p, "name": NAMES[p], "all": stats(tr), "is": stats(tr, hi=S0), "oos": stats(tr, lo=S0), "plac_oos": stats(pl, lo=S0), "trades": tr})
ps = [(i, r["oos"]["p"]) for i, r in enumerate(RES) if r["oos"]]; ps.sort(key=lambda z: z[1]); m = len(ps); qmin = 1.0; qs = {}
for rank, (i, p) in list(enumerate(ps, 1))[::-1]: qmin = min(qmin, p * m / rank); qs[i] = qmin
for i, r in enumerate(RES):
    o, s_, pl = r["oos"], r["is"], r["plac_oos"]; r["q"] = round(qs.get(i, 1.0), 3)
    r["found"] = bool(o and s_ and o["hit"] >= 55 and o["p"] < .10 and r["q"] <= .20 and s_["hit"] > 50 and (not pl or pl["hit"] < o["hit"]))
    print(f"{'WASHOUT long ' if r['side'] == 'low' else 'STRETCH short'} {r['p']} {r['name'][:46]:46} | IS {s_['hit'] if s_ else '-':>5} | OOS {o['hit']:5} (wk {o['weeks']}, p {o['p']:.3f}, q {r['q']:.2f}) "
          f"avg {o['avg']:+.2f}% med {o['med']:+.2f}% mae10 {o['mae10']:+.2f}% | placebo {pl['hit'] if pl else '-'} | {'FOUND' if r['found'] else ''}")

# ── today: which funds are live under the protocols ──
today = []
for t in FUNDS:
    f = F[t]; last3 = f["pct"][-3:]
    for side in ("low", "high"):
        hit = (np.nanmin(last3) <= LO) if side == "low" else (np.nanmax(last3) >= HI)
        if not hit: continue
        i0 = len(f["c"]) - 3 + int(np.nanargmin(last3) if side == "low" else np.nanargmax(last3))
        k = i0 - 5; trend_ok = (f["c"][k] > f["ma200"][k]) == (side == "low")
        cl = int(clus[side].get(f["d"][i0], 0)); sg = 1 if side == "low" else -1
        conf = next((str(f["d"][j].date()) for j in range(i0 + 1, len(f["c"])) if sg * (f["c"][j] - f["c"][j - 1]) > 0), None)
        today.append({"t": t, "side": side, "d0": str(f["d"][i0].date()), "r4": round(float(f["r4"][i0]) * 100, 2), "pct": round(float(f["pct"][i0]), 1),
                      "trend_ok": bool(trend_ok), "cluster": cl, "confirmed": conf, "px": round(float(f["c"][-1]), 2), "above200": bool(f["c"][-1] > f["ma200"][-1])})
print("today:", [(x["t"], x["side"], x["d0"], x["r4"], "trend" if x["trend_ok"] else "-", "cluster", x["cluster"], "conf", x["confirmed"]) for x in today])
json.dump({"asof": str(LAST.date()), "split": S0, "results": [{k: v for k, v in r.items() if k != "trades"} for r in RES], "today": today},
          open(BASE / "backtest" / "fourday_protocols.json", "w", encoding="utf-8"), indent=1, default=str)
pd.DataFrame([dict(x, side=r["side"], proto=r["p"]) for r in RES for x in r["trades"]]).to_csv(BASE / "backtest" / "fourday_protocol_trades.csv", index=False)

# ───────────────────────── PDF ─────────────────────────
def ch_bars():
    f, axs = plt.subplots(1, 2, figsize=(7.2, 2.4), sharey=True)
    for ax, side, ttl in ((axs[0], "low", "Washout → LONG"), (axs[1], "high", "Stretch → SHORT")):
        rr = [r for r in RES if r["side"] == side]; x = np.arange(len(rr)); w = .27
        ax.bar(x - w, [r["is"]["hit"] if r["is"] else 0 for r in rr], w, color=SLATE, label="in-sample 2001-14")
        ax.bar(x, [r["oos"]["hit"] if r["oos"] else 0 for r in rr], w, color=[GREEN if r["found"] else TEAL for r in rr], label="out-of-sample 2015+")
        ax.bar(x + w, [r["plac_oos"]["hit"] if r["plac_oos"] else 0 for r in rr], w, color=MUTE, alpha=.6, label="placebo (random dates) 2015+")
        ax.axhline(50, color=INK, lw=.7); ax.axhline(55, color=RED, lw=.6, ls="--"); ax.set_xticks(x); ax.set_xticklabels([str(r["p"]) for r in rr]); ax.set_ylim(30, 80)
        ax.set_title(ttl); ax.set_xlabel("protocol", fontsize=7)
    axs[0].set_ylabel("% of weeks beating normal drift", fontsize=7); h_, l_ = axs[0].get_legend_handles_labels()
    f.legend(h_, l_, fontsize=6.5, ncol=3, loc="lower center", bbox_to_anchor=(.5, -.1)); return fig_img(f)
def ch_trades(r):
    tr = sorted(r["trades"], key=lambda x: x["entry"]); f, ax = plt.subplots(figsize=(7.2, 2.0))
    d = pd.to_datetime([x["entry"] for x in tr]); y = [x["ret"] * 100 for x in tr]
    ax.scatter(d, y, s=7, c=[GREEN if v > 0 else RED for v in y], alpha=.7); ax.axhline(0, color=INK, lw=.5); ax.axvline(SPLIT, color=GOLD, lw=1, ls="--")
    ax.set_title(f"every trade, protocol {r['p']} ({'washout long' if r['side'] == 'low' else 'stretch short'}) - return in the trade's favour; dashed = out-of-sample starts", fontsize=7.5)
    ax.yaxis.set_major_formatter(PCT); ax.tick_params(labelsize=6.5); return fig_img(f)
OUT = BASE / "reports" / f"FourDay_Protocols_{date.today()}.pdf"
found = [r for r in RES if r["found"]]
doc = BaseDocTemplate(str(OUT), pagesize=letter, leftMargin=.7 * inch, rightMargin=.7 * inch, topMargin=.7 * inch, bottomMargin=.85 * inch, title="Four-Day Extremes Protocols", author="AlphaQuery Intelligence")
doc.addPageTemplates([PageTemplate("cover", [Frame(0, 0, 8.5 * inch, 11 * inch)], onPage=cover(
    "ALPHAQUERY INTELLIGENCE", "Four-Day Extremes · Protocols", f"Chartbook funds · as of {LAST:%B %d, %Y}", "Is there a trade protocol in the 4-day extremes of index, factor and sector funds?",
    ["15 tradeable funds, every 4-day washout and stretch since their own history allows (causal)", "12 protocols fixed in advance; picked on 2001-2014, proved on 2015+",
     f"{len(found)} protocol(s) pass every test" + (": " + "; ".join(f"{'washout long' if r['side'] == 'low' else 'stretch short'} #{r['p']}" for r in found) if found else "")],
    ["CONFIDENTIAL - internal research. Hypothetical tests on historical prices, gross of costs; not an offer or a recommendation to any outside party.",
     "Any protocol still goes through the house truth test, sizing band and exit rules before the desk."])),
    PageTemplate("body", [Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height)], onPage=footer(f"Four-Day Extremes Protocols · {LAST.date()} close · internal research"))])
rows = [["#", "Side", "Protocol", "In-sample", "Out-of-sample (weeks)", "OOS p · q", "Avg / median trade", "10th-pct MAE", "Placebo OOS", "Verdict"]]
for r in RES:
    o, s_, pl = r["oos"], r["is"], r["plac_oos"]
    rows.append([r["p"], "long" if r["side"] == "low" else "short", f'<font size="6.5">{r["name"]}</font>', f'{s_["hit"]:.0f}%' if s_ else "—", f'{o["hit"]:.0f}% ({o["weeks"]})',
                 f'{o["p"]:.3f} · {r["q"]:.2f}', f'{o["avg"]:+.2f}% / {o["med"]:+.2f}%', f'{o["mae10"]:+.1f}%', f'{pl["hit"]:.0f}%' if pl else "—",
                 f'<font color="{GREEN}"><b>FOUND</b></font>' if r["found"] else f'<font color="{MUTE}">no</font>'])
E = [NextPageTemplate("body"), PageBreak(), Pp("THE TEST", "kick"), Pp("Twelve protocols, fixed in advance", "h1"),
     Pp("Every 4-day washout (bottom 3% of the fund's own history, judged only on the history up to that day) is a LONG; every stretch (top 3%) a SHORT - the exhaustion "
        "thesis. Six ways to trade each side were written down before any result: enter at the close and hold 5 or 10 sessions, wait for a confirming close, keep only "
        "trend-aligned events, keep only CLUSTERS (at least 4 of the 15 funds at the extreme together - like today), or exit as soon as the 4-day return normalises. "
        "Hit = share of calendar weeks in which the trades beat the fund's normal drift; 2001-2014 picks, 2015+ proves, Benjamini-Hochberg across the 12 out-of-sample "
        "tests, and a random-date placebo for each."), ch_bars(), table(rows, [.2, .38, 1.65, .55, .8, .65, .85, .55, .55, .5]),
     Pp("Avg / median trade and the 10th-percentile maximum adverse excursion (MAE) are out-of-sample, raw returns in the trade's favour, gross of costs. "
        "FOUND = out-of-sample hit ≥ 55% with p &lt; 0.10, survives BH (q ≤ 0.20), in-sample agrees, and beats its placebo.", "s")]
E += [PageBreak(), Pp("THE TRADES", "kick"), Pp("Every event, protocol by protocol", "h1")]
for r in sorted(RES, key=lambda r: (not r["found"], r["oos"]["p"]))[:4]:
    E += [KeepTogether([Pp(f'#{r["p"]} {"washout long" if r["side"] == "low" else "stretch short"} · {r["name"]}' + (" · FOUND" if r["found"] else ""), "h2"), ch_trades(r)])]
fund_rows = [["Fund", "Washouts", "#1 long hit · avg", "Stretches", "#1 short hit · avg"]]
for t in FUNDS:
    def fs(side):
        tr = [x for x in next(r for r in RES if r["side"] == side and r["p"] == 1)["trades"] if x["t"] == t]
        return len(tr), (f'{np.mean([x["ret"] > 0 for x in tr]) * 100:.0f}% · {np.mean([x["ret"] for x in tr]) * 100:+.2f}%' if tr else "—")
    a, b = fs("low"), fs("high"); fund_rows.append([t, a[0], a[1], b[0], b[1]])
E += [PageBreak(), Pp("BY FUND", "kick"), Pp("Each fund's own events (protocol 1, all years)", "h1"), table(fund_rows, [1.0, .9, 1.6, .9, 1.6]),
      Pp("One fund's record is a small sample - read it as colour, not as the test. Raw win rate and average trade over 5 sessions, gross.", "s")]
trows = [["Fund", "Extreme", "Date", "4-day", "Trend filter", "Cluster", "Confirmed", "Live under"]]
for x in today:
    live = []
    for r in found:
        if r["side"] != x["side"]: continue
        if r["p"] == 4 and not x["trend_ok"]: continue
        if r["p"] == 5 and x["cluster"] < 4: continue
        if r["p"] == 3 and not x["confirmed"]: continue
        live.append(f'#{r["p"]}')
    trows.append([x["t"], "washout" if x["side"] == "low" else "stretch", x["d0"], pc(x["r4"]), "yes" if x["trend_ok"] else "no", x["cluster"], x["confirmed"] or "not yet",
                  f'<b>{", ".join(live)}</b>' if live else "—"])
E += [PageBreak(), Pp("TODAY", "kick"), Pp("The funds at an extreme now", "h1"), table(trows, [.6, .7, .8, .65, .8, .6, .9, 1.2]),
      Pp("Live under = the FOUND protocols whose conditions this fund meets today. Entries are at the close (or the confirming close for #3); trades already more than a "
         "session or two old have used part of their window.", "s")]
doc.build(E); print("saved", OUT)
