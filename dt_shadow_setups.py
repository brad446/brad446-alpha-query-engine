"""FROZEN COPY of daily_testing.py as of git 026b866^ (before Nov 5 2026: candle setups, Reversal Day, Open & Go, 2%/5% screen). Runs the signals Brad retired from Daily Testing so they keep a forward record
(Brad 2026-11-09: 'build 1 and 2'). Do not edit the logic: it is here to be scored exactly as it was. Only the outputs and the IBKR client id (66) differ: web/data/dt_shadow_setups[_commodities].json,
occurrence files in cache/dt_shadow_occ_setups, no HTML page. Ideas go to the idea ledger only (idea_feeds.LEDGER_ONLY): never Flash, never the funnel, never a trade.
"""
"""
daily_testing.py — Daily Testing tab
====================================
Pools EVERY highlighted single-session reversal/trend candidate for the latest bar —
hammers, shooting stars, strict Reversal-Day (bull/bear), Open & Go (bull/bear), plus a
new intraday-reversal screen (closed >=2% in a direction AND >=5 points off the opposite
extreme) — into one master list. Then it runs the forward-return probability study on each
(from the name's own rc_hist), ranks the best up to 30 as trade ideas, and shows for each:
direction, the horizon where the edge is strongest (duration), the expected move, a
recommended trade structure (long / short / options / spreads, per the STORM playbook),
and a quarter-Kelly size hint.

Reads: the shared scan_rangeclose OHLC cache (+ IBKR fresh tail) and web/data/rc_hist/*.json.
Writes: web/daily_testing.html (PUBLIC, TRADING IDEAS nav).  Run after build_rc_history.py.
"""
import sys, os, json, math
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import tw_model as TWM                   # recency focus (Brad 2026-11-05): recent vs older split of the winning horizon
from regime_blend import regime_for, blend, pack   # THEME regime defaults (energy Mar-2026 · memory/semis Aug-2025): adaptive blend with all history (Brad 2026-09-18)
def _regline(best, sym="", dirw=""):
    """one sentence for the brief when the stats are regime-blended (energy names)."""
    b = (best or {}).get("blend")
    if not b: return ""
    g, a = b["reg"], b["all"]; sym = str(sym).replace("'", ""); _btn = f' <button class="rgbtn" onclick="event.stopPropagation();rgOpenIdea(&#39;{b.get('theme','')}&#39;,&#39;{sym}&#39;,&#39;{dirw}&#39;)">&#8599; regime chart</button>'
    if not g["n"]:
        return (f' <b>{b.get("label","Regime default")}:</b> no analogs of this setup since {b["regime"]} yet, so the figures are all-history '
                f'({a["win"]:.0f}% / {a["med"]:+.2f}%, n{a["n"]}) until the regime builds a sample.' + _btn)
    return (f' <b>{b.get("label","Regime default")}:</b> these are <b>regime-blended</b> — since {b["regime"]} the setup ran '
            f'<b>{g["win"]:.0f}% / {g["med"]:+.2f}%</b> (n{g["n"]}{", thin" if b["thin"] else ""}) vs {a["win"]:.0f}% / {a["med"]:+.2f}% over all '
            f'history (n{a["n"]}); the blend weights the regime {b["lam"]*100:.0f}% and grows as the regime adds analogs.' + _btn)
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _scan_fetch)

INTRADAY = bool(os.environ.get("AQ_INTRADAY"))
COMMO = "--commodities" in sys.argv            # equities (default) or the 20 IBKR commodity outrights
WEB = Path(__file__).parent / "web"
RCH = WEB / "data" / "rc_hist"
ACCENT = "#0E7C86"
GRN, RED, INK, MUT = "#1B7A43", "#B22222", "#12303A", "#6B7A82"
HZ = [5, 10, 21]
DUR = {5: "~1 week", 10: "~2 weeks", 21: "~1 month"}

# commodity universe (=F continuous futures, mirrors range_close.py) — only used with --commodities
_CMDTY_ROOTS = {"CL": "WTI Crude", "NG": "Nat Gas", "RB": "RBOB Gasoline", "HO": "Heating Oil",
                "GC": "Gold", "SI": "Silver", "HG": "Copper", "PL": "Platinum", "PA": "Palladium",
                "ZC": "Corn", "ZW": "Wheat", "ZS": "Soybeans", "ZL": "Soybean Oil", "ZM": "Soybean Meal",
                "KC": "Coffee", "SB": "Sugar", "CT": "Cotton", "CC": "Cocoa", "LE": "Live Cattle", "HE": "Lean Hogs"}
_SECTOR = {"CL": "Energy", "NG": "Energy", "RB": "Energy", "HO": "Energy",
           "GC": "Metals", "SI": "Metals", "HG": "Metals", "PL": "Metals", "PA": "Metals",
           "ZC": "Grains", "ZW": "Grains", "ZS": "Grains", "ZL": "Grains", "ZM": "Grains",
           "KC": "Softs", "SB": "Softs", "CT": "Softs", "CC": "Softs", "LE": "Meats", "HE": "Meats"}

# ── universe + fetch ────────────────────────────────────────────────────────────
if COMMO:
    import ib_fetch
    ib_fetch.connect.__defaults__ = (None, 66, "127.0.0.1", 8, 3, 3)   # IBKR client 66, so a shadow run never collides with a live job on the default 17
    _cf = ib_fetch.futures_many(list(_CMDTY_ROOTS), duration="2 Y")   # keyed CL=F, GC=F, …
    if _cf is None:
        sys.exit("commodities mode needs IBKR up.")
    H, L, C, O = _cf["High"].copy(), _cf["Low"].copy(), _cf["Close"].copy(), _cf["Open"].copy()
    if not INTRADAY:
        # Drop any FORMING/unsettled globex bar. Futures trade Sun-eve → Fri, so a
        # weekend or pre-settle (before ~17:15 ET) run otherwise ingests a half-formed
        # next-session bar and flips signals (e.g. a Sunday-night bar). The nightly
        # weekday run fires after settle, so its latest bar is kept untouched.
        _now = pd.Timestamp.now()                      # machine clock = ET
        _settle = _now.normalize()
        if (_now.hour, _now.minute) < (17, 15):
            _settle -= pd.Timedelta(days=1)
        while _settle.weekday() >= 5:                    # roll back over Sat/Sun
            _settle -= pd.Timedelta(days=1)
        _mask = C.index.normalize() <= _settle
        if _mask.any() and not _mask.all():
            _drop = [str(d.date()) for d, m in zip(C.index, _mask) if not m]
            H, L, C, O = H.loc[_mask], L.loc[_mask], C.loc[_mask], O.loc[_mask]
            print(f"dropped unsettled globex bar(s): {_drop} -> settled close {C.index[-1].date()}")
    tickers = list(C.columns)
    CLS = {t: _SECTOR.get(t[:-2] if t.endswith("=F") else t, "Commodity") for t in tickers}
    CMDTY_NAME = {k + "=F": v for k, v in _CMDTY_ROOTS.items()}
    asof = C.dropna(how="all").index[-1]
    print(f"Daily Testing (commodities) · {len(tickers)} futures")
else:
    _uni = json.loads((WEB / "data" / "rangeclose_universe.json").read_text(encoding="utf-8"))
    STOCKS = [s for s, _ in _uni["stocks"]]
    ETFS = [s for s, _ in _uni["etfs"]]
    CLS = {**{s: "Stock" for s in STOCKS}, **{s: "ETF" for s in ETFS}}
    CMDTY_NAME = {}
    tickers = STOCKS + ETFS
    print(f"Daily Testing · universe {len(tickers)}")
    raw = _scan_fetch(sorted(set(tickers)), "scan_rangeclose", INTRADAY)
    H, L, C, O = raw["High"].copy(), raw["Low"].copy(), raw["Close"].copy(), raw["Open"].copy()
    try:
        import ib_fetch
        ib_fetch.connect.__defaults__ = (None, 66, "127.0.0.1", 8, 3, 3)   # IBKR client 66, so a shadow run never collides with a live job on the default 17
        (H, L, C, O), _ibok = ib_fetch.merge_tail((H, L, C, O), list(tickers), days=12)
        if _ibok: print("IBKR fresh-tail merged")
    except Exception as _e:
        print("IBKR merge skipped:", _e)
    asof = C["SPY"].dropna().index[-1] if "SPY" in C.columns else C.dropna(how="all").index[-1]
ASOF_D = _fmt_date(asof)
print(f"asof {asof.date()}")

# ── per-name latest-bar metrics + vol/50-day (for structure) ───────────────────
rows = []
for t in tickers:
    if t not in C.columns:
        continue
    c = C[t].dropna()
    if len(c) < 60:
        continue
    d = c.index[-1]
    try:
        h, l, o = float(H[t].loc[d]), float(L[t].loc[d]), float(O[t].loc[d])
        close, cprev = float(c.iloc[-1]), float(c.iloc[-2])
    except (KeyError, ValueError, TypeError):
        continue
    if not np.isfinite([h, l, o, close, cprev]).all() or h <= l or cprev <= 0:
        continue
    rng = h - l
    clr = (close - l) / rng
    low_exc = (l - cprev) / cprev * 100
    high_exc = (h - cprev) / cprev * 100
    net = (close - cprev) / cprev * 100
    rngpct = rng / cprev * 100
    ma50 = float(c.tail(50).mean()) if len(c) >= 50 else close
    d50 = (close / ma50 - 1) * 100 if ma50 else 0.0
    lr = np.diff(np.log(c.tail(63).values))
    vol21 = float(np.std(lr)) * 100 * np.sqrt(21) if len(lr) > 5 else None
    bull = (-low_exc) * clr if (low_exc < 0 and clr >= 0.60) else 0.0     # hammer score
    bear = (high_exc) * (1 - clr) if (high_exc > 0 and clr <= 0.40) else 0.0  # star score
    rows.append(dict(t=t, cls=CMDTY_NAME.get(t, CLS.get(t, "")), stale=(d != asof), close=close, o=o, h=h, l=l,
                     clr=clr, low_exc=low_exc, high_exc=high_exc, net=net, rngpct=rngpct,
                     d50=d50, vol21=vol21, bull=bull, bear=bear))
fresh = [r for r in rows if not r["stale"]]
print(f"computed {len(rows)} names, {len(fresh)} fresh on {asof.date()}")


# ── today's category detection (on the fresh latest bar) ───────────────────────
def _og_dir(r):
    rng = r["h"] - r["l"]
    if rng <= 0 or r["o"] <= 0:
        return None
    olr = (r["o"] - r["l"]) / rng * 100
    cfo = (r["close"] - r["o"]) / r["o"] * 100
    if olr <= 5 and r["clr"] >= 0.90 and cfo >= 2.5:  return "bull"
    if olr >= 95 and r["clr"] <= 0.10 and cfo <= -2.5: return "bear"
    return None

# category -> (label, direction, today-predicate)
CATS = {
    "hammer":     ("🔨 Hammer",        "long",  lambda r: r["bull"] > 0),
    "star":       ("⭐ Star",          "short", lambda r: r["bear"] > 0),
    "rd_bull":    ("🔁 Reversal Day",  "long",  lambda r: r["low_exc"] <= -2.5 and r["clr"] >= 0.90 and r["net"] > 0),
    "rd_bear":    ("🔁 Reversal Day",  "short", lambda r: r["high_exc"] >= 2.5 and r["clr"] <= 0.10 and r["net"] < 0),
    "og_bull":    ("🚀 Open & Go",     "long",  lambda r: _og_dir(r) == "bull"),
    "og_bear":    ("🚀 Open & Go",     "short", lambda r: _og_dir(r) == "bear"),
    "tf_bull":    ("↩ 2%/5% Reversal", "long",  lambda r: r["net"] >= 2 and (r["net"] - r["low_exc"]) >= 5),
    "tf_bear":    ("↩ 2%/5% Reversal", "short", lambda r: r["net"] <= -2 and (r["high_exc"] - r["net"]) >= 5),
}
# hammers/stars capped to the highlighted boards (top-15 by score, like range_close)
_ham = {r["t"] for r in sorted([r for r in fresh if r["bull"] > 0], key=lambda r: -r["bull"])[:15]}
_star = {r["t"] for r in sorted([r for r in fresh if r["bear"] > 0], key=lambda r: -r["bear"])[:15]}


# ── historical analog matchers (read rc_hist, return prior-setup forward paths) ─
def _m_hammer(d, i, mr):  return d["rng"][i] >= mr and d["clr"][i] >= 60 and d["lexc"][i] <= -1.0
def _m_star(d, i, mr):    return d["rng"][i] >= mr and d["clr"][i] <= 40 and d["hexc"][i] >= 1.0
def _m_rdbull(d, i, mr):  return d["lexc"][i] <= -2.5 and d["clr"][i] >= 90 and d["net"][i] > 0
def _m_rdbear(d, i, mr):  return d["hexc"][i] >= 2.5 and d["clr"][i] <= 10 and d["net"][i] < 0
def _m_tfbull(d, i, mr):  return d["net"][i] >= 2 and (d["net"][i] - d["lexc"][i]) >= 5
def _m_tfbear(d, i, mr):  return d["net"][i] <= -2 and (d["hexc"][i] - d["net"][i]) >= 5
def _cfo(d, i):           # reconstruct close-off-open % from the compact rc_hist fields
    cp = d["c"][i] / (1 + d["net"][i] / 100.0); rabs = d["rng"][i] / 100.0 * cp
    if rabs <= 0: return None
    lo = d["c"][i] - d["clr"][i] / 100.0 * rabs; o = lo + d["ocl"][i] / 100.0 * rabs
    return None if o <= 0 else (d["c"][i] - o) / o * 100.0
def _m_ogbull(d, i, mr):
    cfo = _cfo(d, i); return d["ocl"][i] <= 5 and d["clr"][i] >= 90 and cfo is not None and cfo >= 2.5
def _m_ogbear(d, i, mr):
    cfo = _cfo(d, i); return d["ocl"][i] >= 95 and d["clr"][i] <= 10 and cfo is not None and cfo <= -2.5
MATCH = {"hammer": _m_hammer, "star": _m_star, "rd_bull": _m_rdbull, "rd_bear": _m_rdbear,
         "og_bull": _m_ogbull, "og_bear": _m_ogbear, "tf_bull": _m_tfbull, "tf_bear": _m_tfbear}

_RCH_CACHE = {}
def _hist(t):
    if t in _RCH_CACHE:
        return _RCH_CACHE[t]
    fp = RCH / f"{t}.json"
    d = None
    if fp.exists():
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            if len(d.get("c", [])) < 300:
                d = None
        except Exception:
            d = None
    _RCH_CACHE[t] = d
    return d

# ── TIME-WEIGHTED MODEL (Brad 2026-10-12): every analog counts by WHEN it happened ────────────────────────────────
#   Apr 1 2023 -> Tariffs (Apr 1 2025) = 6 · Tariffs -> Q1 2026 = 8 · Q1 2026 -> now = 10 · before Apr 2023 = 1 (Brad set no
#   weight for it; kept in, barely). Win rate, median, p25/p75 AND the base rate use the same weights, so edge-over-base stays
#   like-for-like. Replaces the theme regime blend on this page (the weights ARE the recency model; blending too would double-count).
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

def study(t, cat, direction):
    """Best-horizon forward-return study for this signal on this name's own history.
    Returns the winning horizon's win/median/edge PLUS the forward distribution
    (p25/p75) and the unconditional base rate — the evidence the brief cites."""
    d = _hist(t)
    if not d:
        return None
    c = d["c"]; N = len(c); mr = float(np.median(d["rng"]))
    match = MATCH[cat]
    ev = [i for i in range(1, N - 1) if match(d, i, mr)]
    if len(ev) < 15:
        return None
    best = None
    _sg = 1 if direction == "long" else -1
    dts = d["dates"]
    for h in HZ:
        idx = [i for i in ev if i + h < N]
        vals = [(c[i + h] / c[i] - 1) * 100 for i in idx]
        if len(vals) < 15:
            continue
        wts = [tw(dts[i]) for i in idx]
        favm, favw, p25, p75, neff = wstats(vals, wts, _sg)
        uw = sum(1 for x in vals if x * _sg > 0) / len(vals) * 100; um = float(np.median(vals)) * _sg     # unweighted, for reference
        allv = [(c[i + h] / c[i] - 1) * 100 for i in range(N - h)]         # unconditional base rate, same weights
        bfm, bfw, _, _, _ = wstats(allv, [tw(dts[i]) for i in range(N - h)], _sg)
        # Brad 2026-10-12 - the house truth test on the WEIGHTED sample: edge >= +5 pts over this name's weighted base AND p < 0.10
        # (one-sided, normal approx on the effective n). The recency weights shrink n_eff ON PURPOSE (regime capture) - the p-value
        # simply makes a recent-heavy edge prove itself on what it actually rests on.
        _z = (favw - bfw) / 100 / math.sqrt(max(bfw / 100 * (1 - bfw / 100), 1e-9) / neff)
        _p = 0.5 * math.erfc(_z / math.sqrt(2))
        if favm < 0.3 or favw < 50 or round(favw) - round(bfw) < EDGE_MIN or _p >= P_MAX:
            continue
        esc = abs(favm) * (favw - bfw) / 10         # ranked by the edge over base (10 pts = 1), not the raw win rate
        if best is None or esc > best["esc"]:
            best = dict(h=h, favm=favm, favw=favw, n=len(vals), neff=round(neff, 1), pval=round(_p, 3), esc=esc,
                        p25=round(float(p25), 1), p75=round(float(p75), 1),
                        base_favm=round(bfm, 2), base_favw=round(bfw),
                        uw_favw=round(uw), uw_favm=round(um, 2), blend=None,
                        focus=TWM.focus(list(zip([dts[i] for i in idx], vals)), list(zip(dts[:N - h], allv)), _sg))
    return best

PATHS = [1, 3, 5, 10, 15, 21]                          # forward horizons for the interactive chart
def occ_paths(t, cat):
    """Every historical occurrence of this signal on this name: [date, r1,r3,r5,r10,r15,r21].
    Powers the per-brief chart + client-side regime-window recompute."""
    d = _hist(t)
    if not d:
        return []
    c = d["c"]; N = len(c); mr = float(np.median(d["rng"])); match = MATCH[cat]
    rows = []
    for i in range(1, N - 1):
        if match(d, i, mr):
            row = [d["dates"][i]]
            for h in PATHS:
                row.append(round((c[i + h] / c[i] - 1) * 100, 1) if i + h < N else None)
            rows.append(row)
    return rows


# ── assemble candidate groups (ticker+direction) with all category tags ────────
groups = {}   # (t, dir) -> {t, dir, cls, close, d50, vol21, cats:set, net, ...}
for r in fresh:
    for cat, (lab, direction, pred) in CATS.items():
        if cat == "hammer" and r["t"] not in _ham:   continue
        if cat == "star" and r["t"] not in _star:     continue
        try:
            if not pred(r):
                continue
        except Exception:
            continue
        key = (r["t"], direction)
        g = groups.setdefault(key, dict(t=r["t"], dir=direction, cls=r["cls"], close=r["close"],
                                        d50=r["d50"], vol21=r["vol21"], net=r["net"],
                                        low_exc=r["low_exc"], high_exc=r["high_exc"], clr=r["clr"],
                                        cats=[]))
        if lab not in g["cats"]:
            g["cats"].append(lab)

print(f"candidate groups: {len(groups)}")


# ── run the study per group, keep the best-scoring signal + confluence bonus ───
def rec_structure(px, favm, favw, direction, favd50, vol21):
    em = abs(favm); L = direction == "long"
    overext = favd50 > 15
    strong = (em >= 2.0 and (em / vol21 if vol21 else 0) >= 0.30)
    hi = favw >= 64; conv = favw >= 60
    up = lambda v: px * (1 + v / 100); dn = lambda v: px * (1 - v / 100)
    if L:
        if overext: return ("Long stock + short call (buy-write)",
            f"Own it; sell a call near {up(max(5,em)):.2f} (~1 expected-move OTM). It&rsquo;s +{favd50:.0f}% over its 50-day &mdash; take exposure but cap the chase.")
        if strong and conv and em >= 5: return ("Long calls",
            f"Slightly-ITM / ATM calls (~{px:.2f}), 4&ndash;8 weeks out. High odds + a {em:.0f}% expected move &mdash; convex upside, risk = premium.")
        if strong: return ("Long call spread",
            f"Buy ~ATM ({px:.2f}), sell ~{up(em):.2f} (about the expected move wide). Strong edge, defined risk.")
        if hi: return ("Short put spread (bull put)",
            f"Sell the {dn(3):.2f} put, buy the {dn(7):.2f} put (3&ndash;7% below spot). High-prob, modest move &mdash; win if it holds, rises, or dips slightly.")
        return ("Long stock", "Straight long; add on a pullback toward the 50-day. Moderate edge, no premium decay.")
    else:
        if overext: return ("Short call spread (bear call)",
            f"Sell the {up(3):.2f} call, buy the {up(7):.2f} call (3&ndash;7% above spot). Already stretched down &mdash; sell upside premium, don&rsquo;t press a naked short.")
        if strong: return ("Long put spread (bear put)",
            f"Buy ~ATM ({px:.2f}), sell ~{dn(em):.2f} (about the down-move wide). Big expected drop, risk = the debit.")
        if hi: return ("Short call spread (bear call)",
            f"Sell the {up(3):.2f} call, buy the {up(7):.2f} call. High-prob fade &mdash; win if it drops, holds, or ticks up only.")
        return ("Long puts", "~ATM puts 4&ndash;8 weeks out (or short the stock with a stop above the signal high). Moderate down-edge, risk = premium.")

def qkelly(favw, em):
    pw = min(max(favw / 100.0, 0.01), 0.99); q = 1 - pw
    b = (em / 6.0) if em else 1.0
    kelly = max(0.0, pw - q / b) if b > 0 else 0.0
    return round(min(max(0.25 * kelly * 100.0, 0.25), 3.0), 2)   # % NAV, floor 0.25 / cap 3

_THESIS = {
    "🔨 Hammer": "it was slammed intraday then bought back hard into the close — intraday sellers got absorbed and buyers stepped in. That exhaustion signature is the tell.",
    "⭐ Star": "it spiked intraday then got sold into the close — the rally was distributed rather than held. That is the shooting-star tell.",
    "🔁 Reversal Day": "it moved sharply one way intraday, then fully reversed and settled pinned to the opposite extreme — a genuine same-session sentiment flip, not just a wick.",
    "🚀 Open & Go": "it opened at one extreme and trended the whole range one way — a one-way conviction day, and momentum like this tends to carry.",
    "↩ 2%/5% Reversal": "it closed decisively one way after reversing hard off the opposite intraday extreme — a sharp about-face in the tape.",
}

def _sess_after(h):
    try: return _fmt_date(__import__("datetime").datetime.strptime(str(np.busday_offset(np.datetime64(str(asof)[:10]), int(h), roll="forward")), "%Y-%m-%d"))
    except Exception: return f"{h} sessions"

def build_brief(t, direction, cls, cats, lead, best, struct, sdet, size, g):
    """The research-brief pop-out (redesigned 2026-10-12, Brad: 'better constructed'): numbers first, then the trade plan in
    PRICES, then the forward-path chart (moved into #rgslot by openBrief), then the narrative and the TEF checklist."""
    L = direction == "long"; dc = GRN if L else RED
    dirw = "long" if L else "short"; winw = "rose" if L else "fell"
    favm, favw, n, h = round(best["favm"], 2), round(best["favw"]), best["n"], best["h"]
    bfavw = best["base_favw"]; p25, p75 = best["p25"], best["p75"]
    adverse = p25 if L else p75                      # the tail that hurts the trade (signed price move)
    edge_w = favw - bfavw; px = float(g["close"])
    tgt = px * (1 + favm / 100) if L else px * (1 - favm / 100)
    fail = px * (1 + adverse / 100)
    rev = (g["net"] - g["low_exc"]) if L else (g["high_exc"] - g["net"])
    clr = g["clr"] * 100; where = f'top {100 - clr:.0f}%' if clr >= 50 else f'bottom {max(clr, 1):.0f}%'
    fm = lambda v: f'{"+" if v >= 0 else ""}{v:.2f}%'
    momentum = "Open" in lead
    thesis = _THESIS.get(lead, ""); thesis = thesis[:1].upper() + thesis[1:]
    tags = "".join(f'<span class="btag">{c}</span>' for c in cats)
    def kpi(k, v, s_, col=INK):
        return f'<div class="bk"><div class="bkk">{k}</div><div class="bkv" style="color:{col}">{v}</div><div class="bks">{s_}</div></div>'
    kpis = (kpi("Win rate", f"{favw}%", f"vs {bfavw}% base", GRN if edge_w > 0 else INK)
            + kpi("Edge", f'{"+" if edge_w >= 0 else ""}{edge_w:.0f} pts', f"over base &middot; p {best.get('pval', 0):.2f}", GRN if edge_w > 0 else RED)
            + kpi("Median move", fm(favm), "in the trade&rsquo;s favor", GRN if favm > 0 else RED)
            + kpi("Hold", DUR[h], f"{h} sessions &middot; to {_sess_after(h)}")
            + kpi("Analogs", f"{n}", f"eff. n {best.get('neff', n):g} weighted" + (" &middot; small" if n < 20 else ""), RED if n < 20 else INK)
            + kpi("Size", f"{size}%", "NAV &middot; &frac14;-Kelly, capped"))
    reg = (f'<div class="breg"><b>Time-weighted model</b> ({TW_LABEL}). Unweighted, all history: {best.get("uw_favw")}% win / '
           f'{fm(best.get("uw_favm") or 0)} median &mdash; the weighting moves the read {"+" if favw - (best.get("uw_favw") or favw) >= 0 else ""}{favw - (best.get("uw_favw") or favw):.0f} pts.</div>')
    plan = (f'<div class="bplan"><div class="bph">The trade</div>'
            f'<div class="bpst">{struct}</div><div class="bpd">{sdet}</div>'
            f'<table class="bpt"><tr><td>Reference price</td><td><b>{px:,.2f}</b> <span class="dim">({ASOF_D} close)</span></td></tr>'
            f'<tr><td>Target</td><td><b style="color:{GRN}">{tgt:,.2f}</b> <span class="dim">median move {fm(favm)} {"up" if L else "down"} over {DUR[h]}</span></td></tr>'
            f'<tr><td>Thesis fails</td><td><b style="color:{RED}">{fail:,.2f}</b> <span class="dim">{adverse:+.1f}% against = its typical adverse tail (re-evaluate / stop)</span></td></tr>'
            f'<tr><td>Time exit</td><td><b>{_sess_after(h)}</b> <span class="dim">{h} sessions if neither level prints</span></td></tr></table></div>')
    return (
        f'<div class="bhd"><div class="bhl"><span class="btk">{t}</span><span class="bcl">{cls}</span>'
        f'<span class="bdir" style="background:{dc}">{"LONG" if L else "SHORT"}</span></div>'
        f'<div class="bhs">{tags} &middot; signal of {ASOF_D}</div></div>'
        f'<div class="bkpis">{kpis}</div>'
        f'{plan}'
        f'<div id="rgslot"></div>'
        f'<div class="bsec"><div class="brfk">Why it registers</div>'
        f'<p>{t} tripped a <b>{lead}</b> on {ASOF_D}. The call is {dirw} because <b>this name&rsquo;s own history at this setup leans {dirw}</b>: '
        f'in {n} prior instances it {winw} <b>{favw}%</b> of the time over ~{h} sessions (base {bfavw}%), with a median move of <b>{fm(favm)}</b> in the trade&rsquo;s favor.'
        + (f' It also tripped {len(cats)} signals at once &mdash; independent confirmation, not one screen.' if len(cats) > 1 else "")
        + f'</p>{reg}</div>'
        f'<div class="bsec"><div class="brfk">The setup</div>'
        f'<p>Closed <b>{"+" if g["net"] >= 0 else ""}{g["net"]:.1f}%</b>, {rev:.1f} points off the session {"low" if L else "high"}, settling in the <b>{where}</b> of its range. {thesis}</p></div>'
        + (f'<div class="bsec"><div class="brfk">Recent vs older</div><p>{TWM.focus_txt(best.get("focus"))}.</p>'
           f'<p class="dim">Each period judged against its own normal (recent drift is not counted as edge); display only &mdash; the time-weighted test above decides.</p></div>' if best.get("focus") else "")
        + f'<div class="bsec"><div class="brfk">The evidence</div>'
        f'<p>The middle half of past outcomes ran <b>{p25:+.1f}%</b> to <b>{p75:+.1f}%</b> (price move) &mdash; read the spread, not only the median.'
        + (' <b>Small sample</b> (n&lt;20): treat it as directional, not precise.' if n < 20 else "") + '</p></div>'
        f'<div class="bsec"><div class="brfk">TEF checklist</div><ul class="bchk">'
        f'<li><b>Probability first</b> &mdash; {favw}% win vs {bfavw}% base ({"+" if edge_w >= 0 else ""}{edge_w:.0f} pts).</li>'
        f'<li><b>Stress read</b> &mdash; {"a one-way conviction day: we ride the momentum history rewarded" if momentum else "a behavioral extreme: we fade the exhaustion on the side history rewarded"}.</li>'
        f'<li><b>Exit before entry</b> &mdash; target {tgt:,.2f}, thesis fails at {fail:,.2f}, time exit {_sess_after(h)}.</li>'
        f'<li><b>Risk budget</b> &mdash; ~{size}% NAV; the {struct.lower()} defines the downside.</li></ul></div>'
        f'<div class="brfcav">Base rates are odds, not promises &mdash; measured on {t}&rsquo;s own analogs since 2011. Regimes change. '
        f'<a href="name_report.html?t={t}" target="_blank" rel="noopener">Open the full {t} Name Report &rarr;</a></div>'
    )

ideas = []
for (t, direction), g in groups.items():
    best = None; best_cat = None; best_key = None
    for cat, (lab, cdir, _p) in CATS.items():
        if cdir != direction or lab not in g["cats"]:
            continue
        s = study(t, cat, direction)
        if s and (best is None or s["esc"] > best["esc"]):
            best, best_cat, best_key = s, lab, cat
    if not best:
        continue
    conf = len(g["cats"])
    rank = best["esc"] * (1 + 0.15 * (conf - 1))
    em = abs(best["favm"]); sz = qkelly(50 + best["favw"] - best["base_favw"], em)   # sized from the EDGE over base (coin flip + lift), not the raw win rate
    struct, sdet = rec_structure(g["close"], best["favm"], best["favw"], direction, g["d50"], g["vol21"])
    brief = build_brief(t, direction, g["cls"], g["cats"], best_cat, best, struct, sdet, sz, g)
    ideas.append(dict(t=t, dir=direction, cls=g["cls"], cats=g["cats"], lead=best_cat,
                      px=round(g["close"], 2), favm=round(best["favm"], 2), favw=round(best["favw"]),
                      n=best["n"], h=best["h"], dur=DUR[best["h"]], esc=round(best["esc"], 2),
                      base_favw=best["base_favw"], base_favm=best["base_favm"], neff=best.get("neff"), favw_x=round(best["favw"], 2), pval=best.get("pval"), p25=best.get("p25"), p75=best.get("p75"),
                      edge=round(best["favw"] - best["base_favw"]),   # win-rate lift over the unconditional base
                      blend=best.get("blend"), focus=best.get("focus"),  # focus = recent vs older (tw_model.focus); blend = energy war-regime blend detail (None for non-energy)
                      rank=round(rank, 2), conf=conf, struct=struct, sdet=sdet, size=sz,
                      d50=round(g["d50"], 1), vol=(round(g["vol21"], 1) if g["vol21"] else None),
                      key=f"{t}|{direction}", ckey=best_key, brief=brief))
ideas.sort(key=lambda x: -x["rank"])
top = ideas[:30]
print(f"ideas with a confirming edge: {len(ideas)} · showing top {len(top)}")

# per-idea forward-path files (lazy-loaded by the brief's chart + regime tester)
DT_OCC = Path(__file__).parent / "cache" / "dt_shadow_occ_setups"; DT_OCC.mkdir(parents=True, exist_ok=True)
for r in top:
    rows = occ_paths(r["t"], r["ckey"])
    fn = f'{r["t"]}_{r["dir"]}.json'.replace("/", "-")
    (DT_OCC / fn).write_text(json.dumps({"t": r["t"], "dir": r["dir"], "lead": r["lead"],
                                         "paths": PATHS, "rows": rows}, separators=(",", ":")), encoding="utf-8")
print(f"wrote {len(top)} dt_occ path files")

# machine-readable slate for the deployment planner (drop the heavy brief HTML)
_slate = [{k: v for k, v in r.items() if k != "brief"} for r in top]
_slate_fn = "dt_shadow_setups_commodities.json" if COMMO else "dt_shadow_setups.json"
(WEB / "data" / _slate_fn).write_text(
    json.dumps({"asof": str(asof), "mode": ("commodities" if COMMO else "equities"),
                "ideas": _slate}, separators=(",", ":")), encoding="utf-8")
print(f"wrote data/{_slate_fn} ({len(_slate)} ideas)")

# master-list rows = every candidate group (whether or not it made the ranked ideas)
master = sorted(groups.values(), key=lambda g: -abs(g["net"]))


# ── render ─────────────────────────────────────────────────────────────────────
STAMP = _fmt_stamp(asof)
ASOF_D = _fmt_date(asof)
_DCOL = {"long": GRN, "short": RED}
if COMMO:
    PAGE_TITLE, NAV_GROUP, NAV_LABEL = "Commodity Daily Testing", "COMMODITIES", "🧪 Daily Testing"
    HTML_FILE, TITLE_TAG = "daily_testing_commodities.html", "Commodity Daily Testing — Alpha Query"
    H1, UNIV = "Commodity Daily Testing — signal to ranked idea", "the 20 commodity futures (energy · metals · grains · softs · meats)"
else:
    PAGE_TITLE, NAV_GROUP, NAV_LABEL = "Daily Testing", "TRADING IDEAS", "🧪 Daily Testing"
    HTML_FILE, TITLE_TAG = "daily_testing.html", "Daily Testing — Alpha Query"
    H1, UNIV = "Daily Testing — from signal to ranked trade idea", "the range-close universe"

def _cat_tags(cats):
    return " ".join(f'<span class="tag">{c}</span>' for c in cats)

_cards = ""
for i, r in enumerate(top, 1):
    dc = _DCOL[r["dir"]]
    conf = f' &middot; <b>{r["conf"]} signals</b>' if r["conf"] > 1 else ""
    _cards += (
        f'<div class="idea">'
        f'<div class="ihead"><span class="irk">{i}</span>'
        f'<span class="itk">{r["t"]}<span class="icls">{r["cls"]}</span></span>'
        f'<span class="idir" style="color:{dc}">{"LONG" if r["dir"]=="long" else "SHORT"}</span>'
        f'<span class="itags">{_cat_tags(r["cats"])}{conf}</span></div>'
        f'<div class="istat">'
        f'<span><b style="color:{GRN if r["favw"]>=55 else INK}">{r["favw"]}%</b> win</span>'
        f'<span><b style="color:{dc}">{"+" if r["favm"]>=0 else ""}{r["favm"]}%</b> median</span>'
        f'<span>{r["dur"]} <span class="dim">({r["h"]}d, n={r["n"]})</span></span>'
        f'<span>&frac14;-Kelly <b>{r["size"]}%</b> NAV</span>'
        f'<span class="dim">edge {r["esc"]}</span></div>'
        f'<div class="istruct"><b>{r["struct"]}</b> &mdash; {r["sdet"]}</div>'
        f'<button class="brfbtn" onclick="openBrief(\'{r["key"]}\')">📋 Research brief &rarr;</button>'
        f'</div>')
if not _cards:
    _cards = '<div class="empty">No candidates cleared a confirming forward edge on this session.</div>'

_mrows = ""
for g in master:
    direction = g["dir"]; dc = _DCOL[direction]
    revoff = (g["net"] - g["low_exc"]) if direction == "long" else (g["high_exc"] - g["net"])
    _mrows += (
        f'<tr><td class="tk"><b>{g["t"]}</b><span class="cl">{g["cls"]}</span></td>'
        f'<td>{_cat_tags(g["cats"])}</td>'
        f'<td style="color:{dc};font-weight:700">{"Long" if direction=="long" else "Short"}</td>'
        f'<td class="num" style="color:{GRN if g["net"]>=0 else RED}">{"+" if g["net"]>=0 else ""}{g["net"]:.1f}%</td>'
        f'<td class="num">{revoff:.1f}</td>'
        f'<td class="num">{g["clr"]*100:.0f}</td></tr>')

_nlong = sum(1 for g in groups.values() if g["dir"] == "long")
_nshort = sum(1 for g in groups.values() if g["dir"] == "short")
_topstat = (f'<div class="stat"><div class="k">Top idea</div><div class="v" style="color:{_DCOL[top[0]["dir"]]}">{top[0]["t"]}</div>'
            f'<div class="s">{top[0]["favw"]}% &middot; {"+" if top[0]["favm"]>=0 else ""}{top[0]["favm"]}% median</div></div>') if top else \
           '<div class="stat"><div class="k">Top idea</div><div class="v">&mdash;</div><div class="s">none</div></div>'
strip = "".join([
    f'<div class="stat"><div class="k">Candidates</div><div class="v">{len(groups)}</div><div class="s">{_nlong} bull &middot; {_nshort} bear</div></div>',
    f'<div class="stat"><div class="k">Ranked ideas</div><div class="v" style="color:{ACCENT}">{len(top)}</div><div class="s">confirmed forward edge</div></div>',
    _topstat,
    f'<div class="stat"><div class="k">Session</div><div class="v" style="font-size:19px">{ASOF_D}</div><div class="s">latest settled bar</div></div>',
])

CSS = f"""<style>
.wrap{{max-width:1080px;margin:0 auto;padding:26px 18px 60px}}
.intro h1{{font-size:26px;font-weight:800;letter-spacing:-.3px;color:{INK};margin:0 0 8px}}
.intro p{{font-size:14.5px;line-height:1.6;color:#33312d;max-width:80ch;margin:0}}
.intro .eg{{font-size:12.5px;color:{MUT};margin-top:10px;background:#F2F7F8;border-left:3px solid {ACCENT};border-radius:0 8px 8px 0;padding:9px 13px;max-width:82ch}}
.strip{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:22px 0}}
.stat{{background:#fff;border:1px solid #E4E7E7;border-radius:11px;padding:13px 15px}}
.stat .k{{font-size:10.5px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:{MUT}}}
.stat .v{{font-size:26px;font-weight:800;color:{INK};line-height:1.1;margin-top:2px}}
.stat .s{{font-size:11.5px;color:{MUT};margin-top:2px}}
.sec{{margin-top:34px}}
.sec h2{{font-size:19px;font-weight:800;color:{INK};margin:0 0 4px}}
.sec .sub{{font-size:13px;color:{MUT};margin-bottom:14px;max-width:80ch}}
.ideas{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
@media(max-width:760px){{.ideas{{grid-template-columns:1fr}}}}
.idea{{background:#fff;border:1px solid #E4E7E7;border-radius:12px;padding:13px 15px}}
.idea:hover{{border-color:{ACCENT}}}
.ihead{{display:flex;align-items:center;gap:9px;flex-wrap:wrap}}
.irk{{width:22px;height:22px;border-radius:50%;background:{INK};color:#fff;font-size:11px;font-weight:800;display:flex;align-items:center;justify-content:center;flex:none}}
.itk{{font-size:17px;font-weight:800;color:{INK}}} .icls{{font-size:10px;color:{MUT};margin-left:5px;font-weight:600}}
.idir{{font-size:12px;font-weight:800;letter-spacing:.4px}}
.itags{{font-size:10.5px;color:{MUT};margin-left:auto;text-align:right}}
.tag{{display:inline-block;background:#EEF4F4;color:#2A4A4A;border-radius:11px;padding:1.5px 8px;font-size:10px;font-weight:700;margin-left:3px}}
.istat{{display:flex;gap:14px;flex-wrap:wrap;font-size:12.5px;color:#3a3833;margin:9px 0 8px;border-top:1px solid #F0EFEA;padding-top:9px}}
.istat .dim{{color:{MUT}}}
.istruct{{font-size:12.5px;line-height:1.5;color:#33312d;background:#FAFAF8;border-radius:8px;padding:9px 11px}}
.istruct b{{color:{ACCENT}}}
.empty{{color:{MUT};padding:24px;text-align:center;background:#fff;border:1px solid #E4E7E7;border-radius:12px}}
table.ft{{width:100%;border-collapse:collapse;font-size:13px;background:#fff;border:1px solid #E4E7E7;border-radius:12px;overflow:hidden}}
table.ft th{{text-align:left;font-size:10.5px;text-transform:uppercase;letter-spacing:.3px;color:{MUT};padding:9px 12px;border-bottom:1px solid #E4E7E7;background:#FAFAF8}}
table.ft td{{padding:9px 12px;border-bottom:1px solid #F0EFEA}}
table.ft td.num{{text-align:right;font-variant-numeric:tabular-nums}}
table.ft tr:last-child td{{border-bottom:none}}
.tk b{{color:{INK}}} .tk .cl{{font-size:10px;color:{MUT};margin-left:6px}}
.note{{font-size:11.5px;color:{MUT};margin-top:14px;line-height:1.6;max-width:88ch}}
.brfbtn{{margin-top:9px;font:inherit;font-size:11.5px;font-weight:700;color:{ACCENT};background:none;border:1px solid {ACCENT};border-radius:7px;padding:5px 11px;cursor:pointer}}
.brfbtn:hover{{background:{ACCENT};color:#fff}}
.wrap,.bov{{font-family:Inter,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif}}
.bov{{display:none;position:fixed;inset:0;background:rgba(18,48,58,.55);z-index:99990;align-items:flex-start;justify-content:center;padding:28px 16px;overflow:auto}}
.bbox{{position:relative;background:#fff;border-radius:14px;max-width:900px;width:100%;padding:0 26px 22px;box-shadow:0 20px 60px rgba(0,0,0,.3)}}
.bbar{{position:sticky;top:0;z-index:2;display:flex;justify-content:flex-end;padding:12px 0 6px;pointer-events:none}}
.bxc{{pointer-events:auto;font:inherit;font-size:12px;font-weight:700;border:1px solid #DCE4E8;background:#fff;color:{INK};border-radius:8px;padding:5px 11px;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.08)}}
.bxc:hover{{border-color:{ACCENT};color:{ACCENT}}}
.bhd{{border-bottom:2px solid {ACCENT};padding:0 110px 10px 0;margin-top:-34px}}
.bhl{{display:flex;align-items:center;gap:10px;flex-wrap:wrap}} .btk{{font-size:26px;font-weight:800;color:{INK};letter-spacing:-.3px}}
.bcl{{font-size:11px;color:{MUT};font-weight:700;text-transform:uppercase;letter-spacing:.4px}}
.bdir{{color:#fff;font-size:11.5px;font-weight:800;letter-spacing:.6px;border-radius:6px;padding:3px 9px}}
.bhs{{font-size:12px;color:{MUT};margin-top:6px}} .btag{{display:inline-block;background:#EEF4F4;color:#2A4A4A;border-radius:11px;padding:2px 9px;font-size:11px;font-weight:700;margin-right:4px}}
.bkpis{{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;margin:14px 0}}
@media(max-width:760px){{.bkpis{{grid-template-columns:repeat(3,minmax(0,1fr))}} .bbox{{padding:0 16px 18px}} .bhd{{padding-right:0;margin-top:0}}}}
.bk{{background:#F7F9F9;border:1px solid #E4E7E7;border-radius:10px;padding:9px 10px}}
.bkk{{font-size:10px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:{MUT}}}
.bkv{{font-size:20px;font-weight:800;line-height:1.15;margin-top:2px;font-variant-numeric:tabular-nums}} .bks{{font-size:10.5px;color:{MUT};margin-top:1px;line-height:1.3}}
.bplan{{border:1px solid #CFE3E5;background:#F4FAFA;border-radius:12px;padding:12px 14px}}
.bph{{font-size:11px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:{ACCENT}}}
.bpst{{font-size:16px;font-weight:800;color:{INK};margin-top:3px}} .bpd{{font-size:13px;line-height:1.5;color:#33312d;margin:3px 0 8px}}
.bpt{{width:100%;border-collapse:collapse;font-size:13px}} .bpt td{{padding:5px 0;border-top:1px solid #DCEBEC;vertical-align:top}}
.bpt td:first-child{{width:130px;color:{MUT};font-weight:700;font-size:12px}} .bpt .dim{{color:{MUT};font-size:12px}}
.breg{{font-size:12.5px;line-height:1.55;color:#3a3833;background:#FBF7EC;border-left:3px solid #D4B896;border-radius:0 8px 8px 0;padding:8px 11px;margin-top:8px}}
.bchk{{margin:4px 0 0;padding-left:18px}} .bchk li{{font-size:13px;line-height:1.55;color:#33312d;margin:3px 0}}
.brfcav a{{color:{ACCENT};font-weight:700;text-decoration:none;white-space:nowrap}}
body.bopen{{overflow:hidden}}
.brfh{{font-size:18px;color:{INK};border-bottom:2px solid {ACCENT};padding-bottom:9px;margin-bottom:4px}} .brfh .bcl{{font-size:11px;color:{MUT};font-weight:600}}
.brfk{{font-size:11px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:{ACCENT};margin:14px 0 3px}}
.bbox p{{font-size:13.5px;line-height:1.6;color:#33312d;margin:0}}
.brfu{{margin:4px 0 0;padding-left:18px}} .brfu li{{font-size:13px;line-height:1.55;color:#33312d;margin:4px 0}}
.brfcav{{font-size:11px;color:{MUT};margin-top:14px;border-top:1px solid #EFE7DE;padding-top:9px;line-height:1.5}}
.rgblk{{border:1px solid #E4E7E7;border-radius:12px;margin-top:12px;padding:12px 14px}}
.rgh{{font-size:11px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:{ACCENT};margin-bottom:8px}}
.rgrow{{display:flex;align-items:center;gap:10px;flex-wrap:wrap}}
.rgsel{{font:inherit;font-size:12.5px;font-weight:600;color:{INK};background:#fff;border:1px solid #CFC9BE;border-radius:8px;padding:6px 10px;cursor:pointer}}
.rgsel:focus{{outline:none;border-color:{ACCENT}}}
.rgstat{{font-size:12.5px;color:#33312d;margin:10px 0 4px;line-height:1.6}}
#fchart{{width:100%;height:300px;margin-top:4px}}
</style>"""

BRIEFS_JSON = json.dumps({r["key"]: r["brief"] for r in top}, separators=(",", ":"))
_PLOTLY = '<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>'
_MODAL_JS = """<script>
const BRIEFS=__BRIEFS__;
const RGW=[['wtd','Weighted 6 / 8 / 10',''],['all','All time (unweighted)',''],['2021-11','Nov 2021','2021-11-01'],['2023-04','Apr 2023 · AI / Banks','2023-04-01'],['2023-10','Oct 2023 · Bottom','2023-10-30'],['2024-11','Nov 2024 · Election','2024-11-01'],['2025Q2','Q2 2025 · Tariffs','2025-04-01'],['2025Q4','Q4 2025','2025-10-01'],['2026Q1','Q1 2026','2026-01-01'],['2026Q2','Q2 2026','2026-04-01']];
const PATHS=[1,3,5,10,15,21];
let CUR=null, OCC=null;
function _med(a){const b=a.slice().sort((x,y)=>x-y),n=b.length;return n%2?b[(n-1)/2]:(b[n/2-1]+b[n/2])/2;}
function _pctl(a,p){const b=a.slice().sort((x,y)=>x-y),i=(b.length-1)*p/100,lo=Math.floor(i),hi=Math.ceil(i);return lo===hi?b[lo]:b[lo]+(b[hi]-b[lo])*(i-lo);}
function openBrief(k){
  const b=BRIEFS[k]; if(!b)return; CUR=k; OCC=null;
  const rb=document.getElementById('rgblk'); document.querySelector('.bbox').appendChild(rb);
  document.getElementById('bbody').innerHTML=b;
  const slot=document.getElementById('rgslot'); if(slot)slot.appendChild(rb);
  const sel=document.getElementById('rgsel'); sel.innerHTML=RGW.map(w=>'<option value="'+w[0]+'">'+w[1]+'</option>').join(''); sel.value='wtd';
  document.getElementById('rgstat').innerHTML='Loading this name&rsquo;s history&hellip;';
  if(window.Plotly)try{Plotly.purge('fchart');}catch(e){}
  document.getElementById('bov').style.display='flex'; document.getElementById('bov').scrollTop=0; document.body.classList.add('bopen');
  const p=k.split('|'); fetch('data/dt_occ/'+p[0]+'_'+p[1]+'.json').then(r=>r.json()).then(d=>{OCC=d; drawRegime();})
    .catch(e=>{document.getElementById('rgstat').innerHTML='<span style=\\'color:#B22222\\'>Forward-path data unavailable for this name.</span>';});
}
function closeBrief(e){if(e&&e.target!==document.getElementById('bov')&&e.type==='click')return; document.getElementById('bov').style.display='none'; document.body.classList.remove('bopen');}
function drawRegime(){
  if(!OCC)return; const we=RGW.find(w=>w[0]===document.getElementById('rgsel').value)||RGW[0];
  const since=we[2], dir=OCC.dir, ds=dir==='long'?1:-1;
  const rows=OCC.rows.filter(r=>!since||r[0]>=since);
  const W=we[0]==='wtd'?(d=>d>='2026-01-01'?10:d>='2025-04-01'?8:d>='2023-04-01'?6:1):(d=>1);
  const wq=(pr,p)=>{const o=pr.slice().sort((a,b)=>a[0]-b[0]),T=o.reduce((s,x)=>s+x[1],0);let a=0;for(const x of o){a+=x[1];if(a>=p*T)return x[0];}return o.length?o[o.length-1][0]:null;};
  const HZC={5:3,10:4,21:6};
  const parts=[5,10,21].map(h=>{const col=HZC[h],pr=rows.filter(r=>r[col]!=null).map(r=>[r[col],W(r[0])]);
    if(pr.length<8)return '<b>'+h+'d</b> &mdash;';
    const T=pr.reduce((s,x)=>s+x[1],0), m=wq(pr,.5)*ds, w=pr.filter(x=>x[0]*ds>0).reduce((s,x)=>s+x[1],0)/T*100;
    return '<b>'+h+'d</b> <span style=\\'color:'+(m>=0?'#1B7A43':'#B22222')+'\\'>'+(m>=0?'+':'')+m.toFixed(1)+'%</span> · '+w.toFixed(0)+'% win';}).join(' &nbsp;&middot;&nbsp; ');
  document.getElementById('rgstat').innerHTML='<b>'+rows.length+'</b> analogs '+(we[0]==='wtd'?'(all history, time-weighted)':since?'since '+we[1]:'(all history)')+' &mdash; forward move in the '+dir+'&rsquo;s favor: &nbsp;'+parts;
  if(!window.Plotly){setTimeout(drawRegime,300);return;}
  const X=[0].concat(PATHS);
  const paths=rows.map(r=>[0].concat(r.slice(1)));
  const med=[],q1=[],q3=[];
  for(let j=0;j<X.length;j++){const v=paths.map(p=>p[j]).filter(x=>x!=null).sort((a,b)=>a-b);
    if(!v.length){med.push(null);q1.push(null);q3.push(null);continue;}
    const pr=paths.map((p,k)=>[p[j],W(rows[k][0])]).filter(x=>x[0]!=null); med.push(wq(pr,.5));q1.push(wq(pr,.25));q3.push(wq(pr,.75));}
  const tr=[{x:X,y:q3,mode:'lines',line:{width:0},hoverinfo:'skip',showlegend:false},
            {x:X,y:q1,mode:'lines',fill:'tonexty',fillcolor:'rgba(14,124,134,.12)',line:{width:0},name:'25\\u201375%',hoverinfo:'skip'}];
  let show=paths,note=''; const CAP=24;
  if(paths.length>CAP){show=[];const st=paths.length/CAP;for(let m2=0;m2<CAP;m2++)show.push(paths[Math.floor(m2*st)]);note=' ('+CAP+' of '+paths.length+' shown)';}
  show.forEach(p=>tr.push({x:X,y:p,mode:'lines',line:{width:.7,color:'rgba(120,140,150,.4)'},hoverinfo:'skip',showlegend:false}));
  tr.push({x:X,y:med,mode:'lines+markers',line:{width:3,color:'#0E7C86'},marker:{size:5},name:'Median',hovertemplate:'%{x}d: %{y:.1f}%<extra></extra>'});
  Plotly.react('fchart',tr,{margin:{l:44,r:12,t:6,b:32},height:300,paper_bgcolor:'#fff',plot_bgcolor:'#FCFAF4',
    font:{color:'#4A4030',family:'Inter,-apple-system,sans-serif',size:11},
    xaxis:{title:{text:'sessions forward'+note,font:{size:10,color:'#8A7C63'}},tickvals:X,gridcolor:'#EFE7E0'},
    yaxis:{title:{text:'return %',font:{size:10,color:'#8A7C63'}},ticksuffix:'%',gridcolor:'#EFE7E0',zerolinecolor:'#D4B896'},
    legend:{orientation:'h',y:1.14,font:{size:10}}},{displayModeBar:false,responsive:true});
}
document.addEventListener('keydown',function(e){if(e.key==='Escape')closeBrief();});
</script>"""
body = f"""
{_aq_chrome_header(PAGE_TITLE, f"Reversal &amp; trend candidates &rarr; forward-probability ideas &middot; {len(top)} ranked &middot; {ASOF_D}")}
{_build_research_nav_html(NAV_GROUP, NAV_LABEL)}
{CSS}
<div class="wrap">
  <div class="intro">
    <h1>{H1}</h1>
    <p>Every highlighted single-session signal across {UNIV} for the latest bar &mdash; <b>hammers</b> &amp; <b>shooting stars</b>, the strict <b>Reversal Day</b>, <b>Open &amp; Go</b>, and a new <b>2%/5% intraday-reversal</b> screen &mdash; pooled, then each run through its own forward-return study. The best probability results become ranked trade ideas with a direction, the horizon where the edge is strongest, a structure, and a quarter-Kelly size.</p>
    <div class="eg">2%/5% screen &middot; <b>bull</b> = closed &ge;+2% <b>and</b> &ge;5 points off the session low (e.g. dumped &minus;3% intraday, closed +2%); <b>bear</b> = closed &le;&minus;2% <b>and</b> &ge;5 points off the high. Probability = that name&rsquo;s own history at the same setup (win-rate &amp; median forward move); the edge must confirm the trade&rsquo;s direction.</div>
  </div>
  <div class="strip">{strip}</div>

  <div class="sec">
    <h2>🎯 Top trade ideas &middot; best probability first</h2>
    <div class="sub">Every idea passes the truth test on <b>time-weighted</b> history (2026 &times;10 &middot; Tariffs&rarr;2025 &times;8 &middot; Apr 2023&rarr;Tariffs &times;6 &middot; earlier &times;1): a win-rate edge of <b>+5 pts or more</b> over the name&rsquo;s own weighted base, with <b>p &lt; 0.10</b> on the weighted sample. Ranked by edge &times; median move, with a confluence bonus when a name trips more than one signal. Structure follows the STORM playbook; size is quarter-Kelly, capped.</div>
    <div class="ideas">{_cards}</div>
  </div>

  <div class="sec">
    <h2>🧪 Master candidate list</h2>
    <div class="sub">Every bull/bear candidate detected this session, whether or not it cleared a forward edge. &ldquo;Rev off&rdquo; = points recovered off the low (bull) or faded off the high (bear).</div>
    <table class="ft"><thead><tr><th>Name</th><th>Signal(s)</th><th>Dir</th><th style="text-align:right">Net</th><th style="text-align:right">Rev off</th><th style="text-align:right">Close-in-range</th></tr></thead>
    <tbody>{_mrows}</tbody></table>
    <div class="note">Forward studies use each name&rsquo;s own daily history (rc_hist, from 2011). Win-rate and median are measured at 5/10/21 sessions and the strongest horizon is shown as the duration. Probability-based research on historical analogs &mdash; not a recommendation; base rates are odds, not promises, and regimes change.</div>
  </div>
</div>
<div class="bov" id="bov" onclick="closeBrief(event)">
  <div class="bbox" onclick="event.stopPropagation()">
    <div class="bbar"><button class="bxc" onclick="closeBrief()">Close &#10005;</button></div>
    <div id="bbody"></div>
    <div class="rgblk" id="rgblk">
      <div class="rgh">📊 Every past instance &middot; forward path</div>
      <div class="rgrow"><label style="font-size:12px;color:#6B7A82;font-weight:700">Test since</label><select class="rgsel" id="rgsel" onchange="drawRegime()"></select></div>
      <div class="rgstat" id="rgstat"></div>
      <div id="fchart"></div>
    </div>
  </div>
</div>
{_MODAL_JS}
<script src="regime_popout.js"></script>
{_aq_chrome_footer(f"{PAGE_TITLE} · {STAMP} · forward-probability scan over {UNIV}")}
"""
html = f"<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{TITLE_TAG}</title>{_PLOTLY}</head><body>{body}</body></html>"
html = html.replace("__BRIEFS__", BRIEFS_JSON)
# no page: shadow record only
print(f"Saved: {WEB / HTML_FILE}  ({len(html):,} bytes) · {len(top)} ideas / {len(groups)} candidates")
