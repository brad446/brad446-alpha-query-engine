"""weekly_testing.py — Weekly Ideas (the "weekly twist" on Daily Testing).
Resamples the scan universe to W-FRI weekly candles and runs the same reversal/trend pattern
family on the LATEST COMPLETE WEEK (e.g. 8/31–9/4), then a forward-return study on each name's
own WEEKLY history (prior weekly occurrences → forward 1–4 week returns), TIME-WEIGHTED 1/6/8/10 with the house
truth test (edge >= +5 pts over the weighted base, p < 0.10 on effective n) - same model as daily_testing.py (Brad 2026-10-12). Writes
web/data/dt_ideas_weekly.json for the AQI Radar's "Weekly Ideas" section.

Thresholds are scaled ~2× the daily ones (a week ranges wider than a day). Reads the shared
scan_rangeclose OHLC cache. Run after build_rc_history / daily_testing in the nightly.
"""
import sys, json, math
import tw_model as TWM                   # recency focus (Brad 2026-11-05)
import payoff_route as PR               # size-of-move second route, LEDGER ONLY (Brad 2026-11-29)
PR_C = PR.Collector("wk", "Weekly Ideas")
from pathlib import Path
import numpy as np
import pandas as pd
from datetime import datetime as _dt, time as _tm
def _week_done(fri):   # 2026-11-29 (Brad: fix both weekly pages): a W-FRI week counts only after its Friday 17:00 ET (machine clock = ET; futures settle by then).
    return _dt.now() >= _dt.combine(fri.date(), _tm(17, 0))   # A Thursday-night build used to judge the week in progress (RB=F "weekly hammer" Nov 27 was not one at the close)

sys.path.insert(0, str(Path(__file__).parent))
# (regime_blend no longer used here - Brad 2026-10-12: the time-weighted model below replaces it; blending too would double-count recency)
from export_dashboard import (_scan_fetch, _build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp)

WEB = Path(__file__).parent / "web"
HZ = [1, 2, 3, 4]
DUR = {1: "~1 week", 2: "~2 weeks", 3: "~3 weeks", 4: "~1 month"}

_uni = json.loads((WEB / "data" / "rangeclose_universe.json").read_text(encoding="utf-8"))
STOCKS = [s for s, _ in _uni["stocks"]]
ETFS = [s for s, _ in _uni["etfs"]]
CLS = {**{s: "Stock" for s in STOCKS}, **{s: "ETF" for s in ETFS}}
tickers = STOCKS + ETFS
print(f"Weekly Testing · universe {len(tickers)}")
raw = _scan_fetch(sorted(set(tickers)), "scan_rangeclose", False)
H, L, C, O = raw["High"], raw["Low"], raw["Close"], raw["Open"]

last = C.dropna(how="all").index[-1]
Hw = H.resample("W-FRI").max(); Lw = L.resample("W-FRI").min()
Cw = C.resample("W-FRI").last(); Ow = O.resample("W-FRI").first()
# drop an incomplete current week (Friday later than the last printed session, or its Friday close not yet passed)
while len(Cw) and (Cw.index[-1].date() > last.date() or not _week_done(Cw.index[-1])):
    Hw, Lw, Cw, Ow = Hw.iloc[:-1], Lw.iloc[:-1], Cw.iloc[:-1], Ow.iloc[:-1]
week_end = Cw.index[-1]
print(f"latest complete week ending {week_end.date()}  ({len(Cw)} weekly bars)")

# category → (label, direction, weekly predicate on the metric row)
def _og(o, h, l, c):
    rng = h - l
    if rng <= 0 or o <= 0:
        return None
    olr = (o - l) / rng * 100; cfo = (c - o) / o * 100; clr = (c - l) / rng
    if olr <= 8 and clr >= 0.88 and cfo >= 5:   return "bull"
    if olr >= 92 and clr <= 0.12 and cfo <= -5: return "bear"
    return None
CATS = {
    "hammer":  ("🔨 Weekly Hammer",   "long",  lambda m: m["lexc"] < 0 and m["clr"] >= 0.60),
    "star":    ("⭐ Weekly Star",      "short", lambda m: m["hexc"] > 0 and m["clr"] <= 0.40),
    "rev_bull":("🔁 Weekly Reversal",  "long",  lambda m: m["lexc"] <= -5 and m["clr"] >= 0.85 and m["net"] > 0),
    "rev_bear":("🔁 Weekly Reversal",  "short", lambda m: m["hexc"] >= 5 and m["clr"] <= 0.15 and m["net"] < 0),
    "og_bull": ("🚀 Weekly Open & Go", "long",  lambda m: m["og"] == "bull"),
    "og_bear": ("🚀 Weekly Open & Go", "short", lambda m: m["og"] == "bear"),
    "tf_bull": ("↩ 4%/10% Reversal",   "long",  lambda m: m["net"] >= 4 and (m["net"] - m["lexc"]) >= 10),
    "tf_bear": ("↩ 4%/10% Reversal",   "short", lambda m: m["net"] <= -4 and (m["hexc"] - m["net"]) >= 10),
}


def _metrics(o, h, l, c, pc):
    rng = h - l
    if rng <= 0 or pc <= 0 or not np.isfinite([o, h, l, c, pc]).all():
        return None
    return {"o": o, "h": h, "l": l, "c": c, "clr": (c - l) / rng,
            "lexc": (l - pc) / pc * 100, "hexc": (h - pc) / pc * 100, "net": (c - pc) / pc * 100,
            "og": _og(o, h, l, c), "rng": rng / pc * 100}


# ── TIME-WEIGHTED MODEL (Brad 2026-10-12, same as daily_testing.py): every weekly analog counts by WHEN it happened ──
#   Apr 1 2023 -> Tariffs (Apr 1 2025) = 6 · Tariffs -> Q1 2026 = 8 · Q1 2026 -> now = 10 · before Apr 2023 = 1. Win rate, median,
#   p25/p75 AND the base rate use the same weights (edge over base stays like-for-like). Replaces the theme regime blend.
TW = [("2026-01-01", 10), ("2025-04-01", 8), ("2023-04-01", 6)]; TW_PRE = 1
EDGE_MIN, P_MAX = 5, 0.10                         # truth-test bar (Brad 2026-10-12)
TW_LABEL = "weights 1 / 6 / 8 / 10 &mdash; pre-Apr 2023 / Apr 2023&rarr;Tariffs / Tariffs&rarr;2025 / 2026&rarr;now"
def tw(dt):
    for d0, w in TW:
        if dt >= d0: return w
    return TW_PRE
def wpct(vals, wts, q):
    o = sorted(zip(vals, wts)); tot = sum(w for _, w in o); acc = 0.0
    for v, w in o:
        acc += w
        if acc >= q * tot: return v
    return o[-1][0]
def wstats(vals, wts, sg):
    """weighted read of signed-for-the-trade outcomes: (favm, favw, p25, p75 (raw price move), effective n)."""
    tot = sum(wts); fav = [v * sg for v in vals]
    favw = sum(w for v, w in zip(fav, wts) if v > 0) / tot * 100
    return (wpct(fav, wts, .5), favw, wpct(vals, wts, .25), wpct(vals, wts, .75), tot * tot / sum(w * w for w in wts))
def qkelly(favw, em):
    pw = min(max(favw / 100.0, 0.01), 0.99); q = 1 - pw
    b = (em / 6.0) if em else 1.0
    kelly = max(0.0, pw - q / b) if b > 0 else 0.0
    return round(min(max(0.25 * kelly * 100.0, 0.25), 3.0), 2)   # % NAV, floor 0.25 / cap 3 (same as daily_testing.qkelly)


WK_PATHS = [1, 2, 3, 4, 6, 8]                                 # forward WEEKS for the interactive chart
def study(cw, hw, lw, ow, cat, inst=None):
    """Forward weekly-return study: prior weeks matching this pattern -> best horizon win/median, TIME-WEIGHTED
    (TW) with a weighted base rate and the house truth test, plus the forward-path matrix (per occurrence) for the chart."""
    pc = cw.shift(1); rng = (hw - lw); clr = (cw - lw) / rng
    lexc = (lw - pc) / pc * 100; hexc = (hw - pc) / pc * 100; net = (cw - pc) / pc * 100
    olr = (ow - lw) / rng * 100; cfo = (cw - ow) / ow * 100
    masks = {"hammer": (lexc < 0) & (clr >= 0.60), "star": (hexc > 0) & (clr <= 0.40),
             "rev_bull": (lexc <= -5) & (clr >= 0.85) & (net > 0), "rev_bear": (hexc >= 5) & (clr <= 0.15) & (net < 0),
             "og_bull": (olr <= 8) & (clr >= 0.88) & (cfo >= 5), "og_bear": (olr >= 92) & (clr <= 0.12) & (cfo <= -5),
             "tf_bull": (net >= 4) & ((net - lexc) >= 10), "tf_bear": (net <= -4) & ((hexc - net) >= 10)}
    mask = masks.get(cat)
    if mask is None:
        return None
    long = CATS[cat][1] == "long"; sgn = 1 if long else -1
    vals = cw.values
    idx = [i for i in np.where(mask.values)[0] if i < len(vals) - 1]     # exclude the live bar
    best = None
    dts = [str(x.date()) for x in cw.index]
    for k in HZ:
        ii = [i for i in idx if i + k < len(vals) and vals[i] > 0 and np.isfinite(vals[i + k])]
        raw_ = [(vals[i + k] / vals[i] - 1) * 100 for i in ii]          # raw price move (p25/p75 read on this, as daily)
        if len(raw_) < 8:
            continue
        wts = [tw(dts[i]) for i in ii]
        favm, favw, p25, p75, neff = wstats(raw_, wts, sgn)
        uw = sum(1 for x in raw_ if x * sgn > 0) / len(raw_) * 100; um = float(np.median([x * sgn for x in raw_]))   # unweighted, reference
        jj = [i for i in range(len(vals) - k) if vals[i] > 0 and np.isfinite(vals[i + k])]   # unconditional base, same weights
        if not jj:
            continue
        _bv = [(vals[i + k] / vals[i] - 1) * 100 for i in jj]
        bfm, bfw, _, _, _ = wstats(_bv, [tw(dts[i]) for i in jj], sgn)
        # Brad 2026-10-12 - the house truth test on the WEIGHTED sample: edge >= +5 pts over this name's weighted weekly base AND
        # p < 0.10 (one-sided, normal approx on the effective n). The n_eff shrink is INTENDED (recency = regime capture).
        _z = (favw - bfw) / 100 / math.sqrt(max(bfw / 100 * (1 - bfw / 100), 1e-9) / neff)
        _p = 0.5 * math.erfc(_z / math.sqrt(2))
        if favm < 0.5 or favw < 50 or round(favw) - round(bfw) < EDGE_MIN or _p >= P_MAX:
            if inst is not None and favm > 0 and round(favw) >= round(bfw):   # failed the odds test: ask the size question (ledger only); weekly horizons in sessions
                PR_C.add(inst, CATS[cat][1], 5 * k, CATS[cat][0], PR.route(list(zip([dts[i] for i in ii], raw_)), list(zip([dts[i] for i in jj], _bv)), sgn,
                                                                     gap=0, seed=f"wk|{inst}|{cat}|{k}|{len(raw_)}"), px=round(float(vals[-1]), 4))
            continue
        esc = abs(favm) * (favw - bfw) / 10         # ranked by the edge over base (10 pts = 1) x median, as daily
        if best is None or esc > best["esc"]:
            best = {"h": k, "favw": round(favw), "favw_x": round(favw, 2), "favm": round(favm, 2), "n": len(raw_),
                    "neff": round(neff, 1), "pval": round(_p, 3), "dur": DUR[k], "esc": round(esc, 2),
                    "p25": round(float(p25), 1), "p75": round(float(p75), 1),
                    "base_favw": round(bfw), "base_favm": round(bfm, 2),
                    "uw_favw": round(uw), "uw_favm": round(um, 2), "blend": None,
                    "focus": TWM.focus(list(zip([dts[i] for i in ii], raw_)), list(zip([dts[i] for i in jj], _bv)), sgn)}   # recency focus (2026-11-05)
    if best is None:
        return None
    paths = []                                                            # forward-path matrix for the chart (direction-adjusted)
    for i in idx:
        row = [str(cw.index[i].date())]
        for kk in WK_PATHS:
            row.append(round((vals[i + kk] / vals[i] - 1) * 100 * sgn, 1)
                       if i + kk < len(vals) and vals[i] > 0 and np.isfinite(vals[i + kk]) else None)
        paths.append(row)
    best["paths"] = paths
    return best


GRN, RED = "#1B7A43", "#B22222"
def build_brief_weekly(t, direction, cls, lead, b, struct, week_lbl, size):
    L = direction == "long"; winw = "rose" if L else "fell"
    favw, favm, n, h = b["favw"], b["favm"], b["n"], b["h"]
    edge = favw - b["base_favw"]; adverse = b["p25"] if L else b["p75"]
    neff, pval = b.get("neff", n), b.get("pval", 0)
    a = lambda s: "".join(ch for ch in s if ord(ch) < 128)
    small = ' <b>Small sample</b> (effective n&lt;15) &mdash; directional, not precise.' if neff < 15 else ""
    dw = favw - (b.get("uw_favw") or favw)
    return (
      f'<div class="brfh"><b>{t}</b> <span class="bcl">{cls}</span> &middot; '
      f'<span style="color:{GRN if L else RED};font-weight:800">{"LONG" if L else "SHORT"}</span> &middot; {struct}</div>'
      f'<div class="brfk">Why it registers</div>'
      f'<p>{t} printed a <b>{a(lead)}</b> on the <b>{week_lbl}</b> weekly candle. It leans {"long" if L else "short"} because its own '
      f'weekly history at this exact setup does: across {n} prior weekly instances (time-weighted, effective n <b>{neff:g}</b>) it {winw} '
      f'<b>{favw}%</b> of the time over ~{h} week(s) with a <b>{"+" if favm>=0 else ""}{favm}%</b> median &mdash; a '
      f'<b>{"+" if edge>=0 else ""}{edge:.0f} pt</b> edge over its {b["base_favw"]}% weighted weekly base rate (one-sided <b>p {pval:.2f}</b>).</p>'
      f'<div class="brfk">The evidence</div>'
      f'<p>Forward move over ~{h} week(s): median <b>{"+" if favm>=0 else ""}{favm}%</b> in the trade&rsquo;s favour, win <b>{favw}%</b> '
      f'vs a {b["base_favw"]}% unconditional base, both on the same weights. The middle half of price moves ran <b>{b["p25"]:+.1f}%</b> to '
      f'<b>{b["p75"]:+.1f}%</b> &mdash; the spread, not just the point estimate.</p>'
      f'<p style="font-size:12.5px;color:#6b665a"><b>Time-weighted model</b> ({TW_LABEL}). Passes the truth test: edge &ge; +{EDGE_MIN} pts '
      f'and p &lt; {P_MAX:.2f} on the effective n. Unweighted, all history: {b.get("uw_favw")}% win / '
      f'{"+" if (b.get("uw_favm") or 0)>=0 else ""}{b.get("uw_favm")}% median &mdash; the weighting moves the read {"+" if dw>=0 else ""}{dw:.0f} pts.</p>'
      + (f'<div class="brfk">Recent vs older</div><p>{TWM.focus_txt(b.get("focus"))}.</p>'
         f'<p style="font-size:12.5px;color:#6b665a">Each period judged against its own weekly normal (recent drift is not counted as edge); display only &mdash; the time-weighted test above decides.</p>' if b.get("focus") else "")
      + f'<div class="brfk">The trade</div>'
      f'<p><b>{struct}</b> &mdash; expected hold <b>{b["dur"]}</b>, &frac14;-Kelly <b>{size}%</b> NAV (sized on 50% + edge, capped). '
      f'Target ~{"+" if favm>=0 else ""}{favm}%; if price moves <b>{adverse:+.1f}%</b> '
      f'(its typical adverse tail) the thesis is failing &mdash; re-evaluate / stop.</p>'
      f'<div class="brfcav">Weekly base rates are odds, not promises; measured on this name&rsquo;s own weekly analogs.{small} Regimes change.</div>'
    )

ideas = []; N_CAND = 0
for t in tickers:
    if t not in Cw.columns:
        continue
    cw = Cw[t].dropna()
    if len(cw) < 60:
        continue
    hw, lw, ow = Hw[t].reindex(cw.index), Lw[t].reindex(cw.index), Ow[t].reindex(cw.index)
    if week_end not in cw.index:
        continue
    i = cw.index.get_loc(week_end)
    if i < 1:
        continue
    m = _metrics(float(ow.iloc[i]), float(hw.iloc[i]), float(lw.iloc[i]), float(cw.iloc[i]), float(cw.iloc[i - 1]))
    if m is None:
        continue
    hits = [c for c, (lbl, d, pred) in CATS.items() if pred(m)]
    if not hits:
        continue
    N_CAND += 1
    best_idea = None
    for cat in hits:
        st = study(cw, hw, lw, ow, cat, inst=t)
        if st and (best_idea is None or st["esc"] > best_idea["esc"]):
            best_idea = {**st, "cat": cat}
    if not best_idea:
        continue
    lbl, direction, _ = CATS[best_idea["cat"]]
    close = float(cw.iloc[i])
    ma10 = float(cw.tail(10).mean())
    d50 = (close / ma10 - 1) * 100 if ma10 else 0.0
    lr = np.diff(np.log(cw.tail(52).values))
    vol = float(np.std(lr)) * 100 * np.sqrt(52) if len(lr) > 8 else None
    # structure hint (STORM playbook): higher-vol/convex → call/put spread; steadier → bull put / long
    hv = (vol or 20) >= 35
    struct_l = "Long call spread" if hv else "Short put spread (bull put)"   # bullish expression
    struct_s = "Long put spread" if hv else "Bear call spread"               # bearish expression
    struct = struct_l if direction == "long" else struct_s
    wk_lbl = week_end.strftime("%b %d, %Y")
    sz = qkelly(50 + best_idea["favw"] - best_idea["base_favw"], abs(best_idea["favm"]))   # sized from the EDGE over base, not the raw win
    ideas.append({"t": t, "dir": direction, "cls": CLS.get(t, ""), "cats": [lbl], "lead": lbl,
                  "px": round(close, 2), "favm": best_idea["favm"], "favw": best_idea["favw"],
                  "n": best_idea["n"], "h": best_idea["h"], "dur": best_idea["dur"],
                  "esc": best_idea["esc"], "rank": best_idea["esc"], "struct": struct,
                  "struct_l": struct_l, "struct_s": struct_s,
                  "p25": best_idea["p25"], "p75": best_idea["p75"],
                  "base_favw": best_idea["base_favw"], "base_favm": best_idea["base_favm"], "blend": None, "focus": best_idea.get("focus"),
                  "edge": best_idea["favw"] - best_idea["base_favw"], "neff": best_idea["neff"], "pval": best_idea["pval"],
                  "favw_x": best_idea["favw_x"], "uw_favw": best_idea["uw_favw"], "uw_favm": best_idea["uw_favm"],
                  "sdet": f"Weekly {''.join(ch for ch in lbl if ord(ch)<128).strip().lower()} on the {week_end.strftime('%b %d')} week; "
                          f"{best_idea['favw']}% win (vs {best_idea['base_favw']}% base, p {best_idea['pval']:.2f}) / {best_idea['favm']:+.1f}% median over {best_idea['dur']} "
                          f"on {best_idea['n']} prior weekly analogs (time-weighted, eff. n {best_idea['neff']:g}).",
                  "size": sz, "d50": round(d50, 1), "vol": round(vol, 1) if vol else None,
                  "key": f"{t}|{direction}",
                  "brief": build_brief_weekly(t, direction, CLS.get(t, ""), lbl, best_idea, struct, wk_lbl, sz),
                  "paths": best_idea["paths"]})

ideas.sort(key=lambda x: -x["rank"])
top = ideas[:30]
PR_C.write(week_end.date(), listed=[x["key"] for x in ideas])   # second route, ledger only

# slim JSON for the Radar (drop the heavy brief + paths)
slim = [{k: v for k, v in r.items() if k not in ("brief", "paths")} for r in top]
(WEB / "data" / "dt_ideas_weekly.json").write_text(
    json.dumps({"asof": str(week_end.date()), "week_end": week_end.strftime("%b %d, %Y"), "mode": "weekly",
                "model": "time-weighted 1/6/8/10; truth test edge>=5 & p<0.10 on eff. n", "candidates": N_CAND, "ideas": slim},
               ensure_ascii=False, indent=1), encoding="utf-8")
print(f"dt_ideas_weekly.json: {len(ideas)} weekly ideas pass the weighted truth test (top {len(top)} kept) "
      f"of {N_CAND} weekly pattern candidates, week ending {week_end.date()}")

# ── build the Weekly Ideas research page (clickable brief + forward-return chart) ──
BYID = {r["key"]: {"brief": r["brief"], "paths": r["paths"], "wkp": WK_PATHS,
                   "favm": r["favm"], "favw": r["favw"], "n": r["n"], "dur": r["dur"], "h": r["h"],
                   "base_favw": r["base_favw"], "lead": "".join(c for c in r["lead"] if ord(c) < 128).strip(),
                   "dir": r["dir"], "t": r["t"], "struct_l": r["struct_l"], "struct_s": r["struct_s"]} for r in top}
def _card(i, r):
    L = r["dir"] == "long"
    lead = "".join(c for c in r["lead"] if ord(c) < 128).strip()
    return (f'<div class="wkc" onclick="openIdea(\'{r["key"]}\')" data-k="{r["key"]}">'
            f'<div class="wkr">#{i}</div>'
            f'<div class="wkm"><span class="wkt">{r["t"]}</span> <span class="wkcl">{r["cls"]}</span>'
            f'<span class="wkd {"lg" if L else "sh"}">{"LONG" if L else "SHORT"}</span></div>'
            f'<div class="wkp">{lead}</div>'
            f'<div class="wks"><b>{r["favw"]}%</b> win vs {r["base_favw"]}% · <b>+{r["edge"]}</b> pts · <b>{"+" if r["favm"]>=0 else ""}{r["favm"]}%</b> med · {r["dur"]}'
            f' <span class="wkn">n={r["n"]} · eff {r["neff"]:g} · p {r["pval"]:.2f} · {r["size"]}% NAV</span></div>'
            f'<div class="wkst">{r["struct"]}</div></div>')
cards = "".join(_card(i + 1, r) for i, r in enumerate(top))

CSS = """
body{margin:0;background:#f4f1ea;color:#26241f;font:15px/1.55 Georgia,'Times New Roman',serif}
.wrap{max-width:1080px;margin:0 auto;padding:20px 18px 60px}
.intro{font-size:15.5px;color:#403c34;margin:12px 0 18px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:20px}
@media(max-width:820px){.grid{grid-template-columns:1fr}}
.wkc{background:#fff;border:1px solid #e6e0d4;border-left:3px solid #7A2E7A;border-radius:9px;padding:10px 13px;margin-bottom:9px;cursor:pointer;transition:.12s}
.wkc:hover{border-left-color:#a371f7;box-shadow:0 2px 10px rgba(0,0,0,.06);transform:translateX(2px)}
.wkc.on{border-left-color:#a371f7;background:#faf7ff}
.wkr{float:right;font:700 12px Oswald,sans-serif;color:#b7ae9d}
.wkt{font:700 16px Oswald,sans-serif;letter-spacing:.5px}
.wkcl{font-size:11px;color:#8a8577;text-transform:uppercase;margin-left:4px}
.wkd{font-size:11px;font-weight:800;margin-left:6px}.wkd.lg{color:#1B7A43}.wkd.sh{color:#B22222}
.wkp{font-size:12.5px;color:#7A2E7A;font-weight:700;margin-top:2px}
.wks{font-size:12.5px;color:#403c34;margin-top:2px;font-variant-numeric:tabular-nums}
.wkn{color:#a8a294;font-size:11px}
.wkst{font-size:11.5px;color:#6b665a;font-style:italic;margin-top:2px}
.detail{position:sticky;top:12px;align-self:start;background:#fff;border:1px solid #e6e0d4;border-radius:11px;padding:16px 18px;min-height:340px}
.dempty{color:#9a9486;text-align:center;padding:80px 20px;font-style:italic}
.brfh{font-size:15px;margin-bottom:8px;padding-bottom:8px;border-bottom:1px solid #eee6d8}
.bcl{font-size:11px;color:#8a8577;text-transform:uppercase}
.brfk{font:700 11.5px Oswald,sans-serif;text-transform:uppercase;letter-spacing:.5px;color:#7A2E7A;margin:12px 0 2px}
.brfcav{font-size:11.5px;color:#9a9486;font-style:italic;margin-top:10px;border-top:1px solid #eee6d8;padding-top:8px}
#wkchart{width:100%;height:320px;margin-top:6px}
.wkctl{display:flex;gap:9px;align-items:center;margin:9px 0 2px;flex-wrap:wrap}
.wklab2{font-size:11.5px;color:#8a8577}
.wksel{font:inherit;font-size:12.5px;padding:4px 8px;border:1px solid #d8cbaf;border-radius:6px;background:#fff;color:#26241f;cursor:pointer}
.wkbtn{font:inherit;font-size:12px;font-weight:700;padding:5px 11px;border:1px solid #7A2E7A;background:#fff;color:#7A2E7A;border-radius:7px;cursor:pointer}
.wkbtn:hover{background:#faf7ff}
.wkmov{display:none;position:fixed;inset:0;background:rgba(20,22,26,.5);z-index:200;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.wkmbox{background:#fff;border-radius:14px;max-width:860px;width:100%;padding:18px 22px;box-shadow:0 20px 60px rgba(0,0,0,.32)}
.wkmhead{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;border-bottom:2px solid #7A2E7A;padding-bottom:10px;flex-wrap:wrap}
.wkmx{background:none;border:none;font-size:24px;color:#8a8577;cursor:pointer;line-height:1;padding:0 2px}
#wkmchart{width:100%;height:440px;margin-top:10px}
.rgv{font-size:12.5px;color:#403c34;background:#f7f4ec;border:1px solid #e6e0d4;border-left:3px solid #7A2E7A;border-radius:8px;padding:8px 11px;margin:8px 0 4px}
.rgv.flip{border-left-color:#B22222;background:#fbf3f2}
.rgflip{color:#B22222;font-weight:800;font-size:11.5px}
.rgsm{color:#a8a294;font-size:11px}
@media print{
  body.wkprint>*:not(.wkmov){display:none!important}
  body.wkprint .wkmov{position:static!important;display:block!important;background:#fff;padding:0;overflow:visible}
  body.wkprint .wkmbox{box-shadow:none;max-width:100%;border:none;padding:0}
  body.wkprint .wkmact{display:none!important}
  body.wkprint{background:#fff}
}
"""
JS = r"""
const BY=__BYID__; let CUR=null, CURCUT='wtd';
const REGIMES=[['Weighted 6 / 8 / 10','wtd'],['All-time (unweighted)',''],['Nov 2021','2021-11-01'],['Apr 2023','2023-04-01'],['Oct 30 2023','2023-10-30'],['Nov Election 2024','2024-11-05'],['Tariff Apr 2025','2025-04-01'],['Iran Mar 2026','2026-03-01']];
function selHtml(id,cb){return '<select class="wksel" id="'+id+'" onchange="'+cb+'">'+REGIMES.map(function(r){return '<option value="'+r[1]+'">'+r[0]+'</option>';}).join('')+'</select>';}
function cutOf(c){return c==='wtd'?'':c;}
function Wf(c){return c==='wtd'?(d=>d>='2026-01-01'?10:d>='2025-04-01'?8:d>='2023-04-01'?6:1):(d=>1);}
const wq=(pr,p)=>{const o=pr.slice().sort((a,b)=>a[0]-b[0]),T=o.reduce((s,x)=>s+x[1],0);let a=0;for(const x of o){a+=x[1];if(a>=p*T)return x[0];}return o.length?o[o.length-1][0]:null;};
function pctile(a,p){a=a.filter(v=>v!=null).sort((x,y)=>x-y);if(!a.length)return null;const idx=(a.length-1)*p,lo=Math.floor(idx),hi=Math.ceil(idx);return lo===hi?a[lo]:a[lo]+(a[hi]-a[lo])*(idx-lo);}
const REGLABEL={'wtd':'all history, time-weighted 6/8/10','':'all-time','2021-11-01':'Nov 2021','2023-04-01':'Apr 2023','2023-10-30':'Oct 30 2023','2024-11-05':'Nov Election 2024','2025-04-01':'Tariff Apr 2025','2026-03-01':'Iran Mar 2026'};
function regimeRead(d,cut){
 const cc=cutOf(cut), W=Wf(cut);
 const rows=d.paths.filter(function(r){return !cc||r[0]>=cc;});
 const hi=d.wkp.indexOf(d.h); if(hi<0)return {n:0};
 const pr=rows.filter(function(r){return r[hi+1]!=null;}).map(function(r){return [r[hi+1],W(r[0])];});
 if(!pr.length)return {n:0};
 const T=pr.reduce(function(s,x){return s+x[1];},0), med=wq(pr,.5);
 const winFav=pr.filter(function(x){return x[0]>0;}).reduce(function(s,x){return s+x[1];},0)/T*100, flips=med<0;
 const effDir=flips?(d.dir==='long'?'short':'long'):d.dir;
 return {n:pr.length,wtd:cut==='wtd',flips:flips,effDir:effDir,effMed:Math.round((flips?-med:med)*10)/10,effWin:Math.round(flips?100-winFav:winFav),struct:(effDir==='long'?d.struct_l:d.struct_s),nominal:d.dir,reg:REGLABEL[cut]||cut,h:d.h};
}
function verdictHtml(r){
 if(!r||!r.n)return '<div class="rgv">No analog weeks in this window - widen the lookback to read the regime.</div>';
 const dc=r.effDir==='long'?'#1B7A43':'#B22222', sm=r.n<6?' <span class="rgsm">&middot; thin (n&lt;6)</span>':'';
 return '<div class="rgv'+(r.flips?' flip':'')+'"><b>'+(r.wtd?'Time-weighted 6 / 8 / 10':'Since '+r.reg)+'</b> (n='+r.n+', ~'+r.h+'w): median <b>'+(r.effMed>=0?'+':'')+r.effMed+'%</b> &middot; '+r.effWin+'% win &rarr; '
  +'<span style="color:'+dc+';font-weight:800">'+r.effDir.toUpperCase()+'</span> &middot; '+r.struct
  +(r.flips?' <span class="rgflip">&#9888; inverts vs the idea\'s '+r.nominal.toUpperCase()+'</span>':'')+sm+'</div>';
}
function draw(divId,d,cut){
 const cc=cutOf(cut), W=Wf(cut);
 const rows=d.paths.filter(function(r){return !cc||r[0]>=cc;});
 const el=document.getElementById(divId); if(!el)return 0;
 if(!rows.length){el.innerHTML='<div style="color:#9a9486;font-style:italic;text-align:center;padding:56px 10px">No analog weeks in this window — widen the lookback.</div>';return 0;}
 const cols=rows.map(function(r){return r.slice(1);}),wkp=[0].concat(d.wkp),med=[0],p25=[0],p75=[0];
 for(let j=0;j<d.wkp.length;j++){const pr=rows.filter(function(r){return r[j+1]!=null;}).map(function(r){return [r[j+1],W(r[0])];});med.push(wq(pr,0.5));p25.push(wq(pr,0.25));p75.push(wq(pr,0.75));}
 const band={x:wkp.concat(wkp.slice().reverse()),y:p75.concat(p25.slice().reverse()),fill:'toself',fillcolor:'rgba(122,46,122,0.12)',line:{width:0},hoverinfo:'skip',showlegend:false};
 const strands=cols.slice(0,40).map(function(r){return {x:wkp,y:[0].concat(r.map(v=>v==null?null:v)),mode:'lines',line:{width:1,color:'rgba(122,46,122,0.16)'},hoverinfo:'skip',showlegend:false};});
 const medln={x:wkp,y:med,mode:'lines+markers',line:{width:3,color:'#7A2E7A'},marker:{size:5},name:'median',hovertemplate:'wk %{x}: %{y:+.1f}%<extra></extra>'};
 Plotly.newPlot(divId,[band].concat(strands,[medln]),{margin:{l:44,r:12,t:10,b:34},font:{family:'Georgia',size:12},xaxis:{title:'weeks forward',tickvals:wkp,gridcolor:'#eee6d8',zeroline:false},yaxis:{title:'return %',gridcolor:'#eee6d8',zeroline:true,zerolinecolor:'#c9c2b2',ticksuffix:'%'},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
 return rows.length;
}
function openIdea(k){
 const d=BY[k];if(!d)return;CUR=k;
 document.querySelectorAll('.wkc').forEach(function(e){e.classList.toggle('on',e.dataset.k===k);});
 document.getElementById('detail').innerHTML='<div class="brf">'+d.brief+'</div>'
  +'<div class="brfk">Forward-return study · <span id="wknlab"></span></div>'
  +'<div class="wkctl"><span class="wklab2">Regime since</span>'+selHtml('wksel','onReg(this.value)')+'<button class="wkbtn" onclick="popOut()">Pop out / print &#8599;</button></div>'
  +'<div id="rgvbox"></div>'
  +'<div id="wkchart"></div>';
 document.getElementById('wksel').value=CURCUT;
 const n=draw('wkchart',d,CURCUT);document.getElementById('wknlab').textContent=n+' prior weekly analogs';
 document.getElementById('rgvbox').innerHTML=verdictHtml(regimeRead(d,CURCUT));
}
function onReg(v){CURCUT=v;if(!CUR)return;const n=draw('wkchart',BY[CUR],v);const lb=document.getElementById('wknlab');if(lb)lb.textContent=n+' prior weekly analogs';var b=document.getElementById('rgvbox');if(b)b.innerHTML=verdictHtml(regimeRead(BY[CUR],v));}
function popOut(){
 if(!CUR)return;const d=BY[CUR];
 document.getElementById('wkmttl').textContent=(d.t||CUR)+(d.lead?' · '+d.lead:'');
 document.getElementById('wkmov').style.display='flex';
 const ms=document.getElementById('wkmsel');if(ms)ms.value=CURCUT;
 const n=draw('wkmchart',d,CURCUT);document.getElementById('wkmsub').textContent=n+' prior weekly analogs · direction-adjusted forward returns';
 document.getElementById('rgvboxm').innerHTML=verdictHtml(regimeRead(d,CURCUT));
}
function wkmReg(v){CURCUT=v;const d=BY[CUR];const s=document.getElementById('wksel');if(s)s.value=v;
 const n=draw('wkmchart',d,v);document.getElementById('wkmsub').textContent=n+' prior weekly analogs · direction-adjusted forward returns';
 const nn=draw('wkchart',d,v);const lb=document.getElementById('wknlab');if(lb)lb.textContent=nn+' prior weekly analogs';
 var vh=verdictHtml(regimeRead(d,v));var b1=document.getElementById('rgvbox');if(b1)b1.innerHTML=vh;var b2=document.getElementById('rgvboxm');if(b2)b2.innerHTML=vh;}
function wkClose(){document.getElementById('wkmov').style.display='none';}
function wkPrint(){document.body.classList.add('wkprint');window.print();setTimeout(function(){document.body.classList.remove('wkprint');},400);}
window.addEventListener('load',function(){var h=document.getElementById('wkmselhost');if(h)h.innerHTML=selHtml('wkmsel','wkmReg(this.value)');const f=document.querySelector('.wkc');if(f)openIdea(f.dataset.k);});
""".replace("__BYID__", json.dumps(BYID, separators=(",", ":")))

body = (f'<div class="wrap"><style>{CSS}</style>'
        f'<p class="intro"><b>Weekly Ideas — the same reversal/trend family, read on the full weekly candle.</b> '
        f'For the week ending <b>{week_end.strftime("%b %d, %Y")}</b>, each name that printed a weekly hammer, star, reversal, '
        f'open-&amp;-go or 4%/10% intra-week reversal is run through its own <b>weekly</b> forward-return history. '
        f'Every analog week is <b>time-weighted</b> by when it happened (2026 &times;10 &middot; Tariffs Apr 2025&rarr;2025 &times;8 &middot; '
        f'Apr 2023&rarr;Tariffs &times;6 &middot; earlier &times;1); win rate, median, the p25&ndash;p75 range AND the name&rsquo;s own weekly '
        f'base rate all use the same weights. An idea is shown only if it passes the <b>truth test</b> on that weighted sample: a win-rate edge of '
        f'<b>+{EDGE_MIN} pts or more</b> over the weighted base with one-sided <b>p &lt; {P_MAX:.2f}</b> on the effective n (the recency weights '
        f'shrink the effective n on purpose). Ranked by edge &times; median move; size is quarter-Kelly on 50% + edge, capped at 3% NAV. '
        f'{N_CAND} names printed a weekly pattern; {len(ideas)} passed. Click any idea for its brief and the forward-return study '
        f'(default view: Weighted 6 / 8 / 10).</p>'
        f'<div class="grid"><div class="list">{cards}</div>'
        f'<div class="detail" id="detail"><div class="dempty">Select an idea for its brief and forward-return study.</div></div></div>'
        f'</div>'
        '<div class="wkmov" id="wkmov" onclick="if(event.target===this)wkClose()"><div class="wkmbox">'
        '<div class="wkmhead"><div>'
        '<div style="font-size:11px;font-weight:800;letter-spacing:.5px;color:#7A2E7A;text-transform:uppercase">AlphaQuery &middot; Weekly forward-return study</div>'
        '<div style="font-size:19px;font-weight:800;color:#26241f" id="wkmttl">&mdash;</div>'
        '<div style="font-size:12px;color:#8a8577" id="wkmsub"></div></div>'
        '<div class="wkmact" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">'
        '<span style="font-size:11px;color:#8a8577">Regime since</span><span id="wkmselhost"></span>'
        '<button class="wkbtn" onclick="wkPrint()">Print</button><button class="wkmx" onclick="wkClose()">&times;</button></div></div>'
        '<div id="rgvboxm"></div>'
        '<div id="wkmchart"></div>'
        '<div style="font-size:11px;color:#9a9486;margin-top:10px;border-top:1px solid #eee6d8;padding-top:8px">Median (bold) with the p25&ndash;p75 band (time-weighted in the Weighted view) and up to 40 direction-adjusted analog paths. Educational &mdash; not investment advice.</div>'
        '</div></div>'
        f'<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script><script>{JS}</script>')

page = ("<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Weekly Ideas · Alpha Query</title>"
        "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?family=Oswald:wght@700&display=swap'>"
        "</head><body>"
        + _aq_chrome_header("Weekly Ideas", "Weekly-bar reversal/trend signals with forward-return studies · " + _fmt_stamp())
        + _build_research_nav_html("TRADING IDEAS", "🗓 Weekly Ideas")
        + body + _aq_chrome_footer("Weekly Ideas · week ending " + week_end.strftime("%b %d, %Y")) + "</body></html>")
(WEB / "weekly_testing.html").write_text(page, encoding="utf-8")
print(f"weekly_testing.html: {len(top)} ideas, week ending {week_end.date()}")
