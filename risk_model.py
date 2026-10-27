"""AQI Trading Risk model — metrics carved from Grant, 'Trading Risk'.
Reads the live book (live_curve / order_log / option_positions / option_marks), fetches SPY for the
alpha-vs-beta test, and writes web/data/risk_model.json for the terminal's Risk tab.

Exposure is a BLEND: cash notional for equities/options, MARGIN for futures (a copper future is a
margin instrument, not $167k of cash) — so the exposure pie reflects capital at risk, not gross cash.
Run in the mark chain, before aqi_trading.py.
"""
import json, math, re, statistics as st
from datetime import date, datetime
from collections import OrderedDict, defaultdict
from pathlib import Path
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
from feeds import feed_of

import vehicle as _veh                                    # LIVE desk (live/desk, NAV = IBKR net liquidation) or the frozen DEMO (vehicle.py)
D = _veh.desk_dir()
NAV = _veh.nav(1_250_000)
CAP_PER_TRADE = round(NAV * 0.0075)      # TEF 0.75%/trade risk budget

# per-contract overnight margin (approx SPAN, USD) — futures exposure = margin, NOT full notional
FUT_MARGIN = {"CL": 6000, "HO": 6500, "RB": 6500, "NG": 4000, "BZ": 6000, "HG": 5500, "GC": 11000,
              "SI": 12000, "PL": 6000, "PA": 12000, "HE": 2500, "LE": 2500, "GF": 3500, "CC": 4000,
              "CT": 3000, "KC": 6000, "SB": 1500, "OJ": 3000, "ZC": 2000, "ZS": 3000, "ZL": 2000,
              "ZM": 2500, "ZW": 2500, "ZB": 4500, "ZN": 2000, "ZF": 1200}
# intra-commodity CALENDAR spreads margin far below an outright (the legs offset) - approx, per spread; override per position with `margin_per`
CAL_MARGIN = {"CL": 1000, "HO": 1200, "RB": 1200, "NG": 1500, "BZ": 1000, "ZC": 500, "ZS": 700, "ZW": 600, "GC": 800, "SI": 1200, "HG": 800}
COMMODITY_ROOTS = set(FUT_MARGIN) - {"ZB", "ZN", "ZF"}   # for the commodity-shock scenario
RATE_ROOTS = {"ZB", "ZN", "ZF"}
CRYPTO_ROOTS = {"BTC", "MBT", "ETH", "MET"}
# THEMES (Brad 2026-09-23 terminal review): one bet wearing several tickers. Exposure is summed by theme so the Risk tab can flag
# concentration the per-position view hides (AMD + MU + MRVL + XSD + SPHB are all one high-beta semis/AI bet).
THEMES = {
    "Semis / AI hardware": {"AMD", "MU", "MRVL", "XSD", "SMH", "SOXX", "NVDA", "AVGO", "ARM", "INTC", "TSM", "ASML", "LRCX", "AMAT", "KLAC",
                            "ANET", "CRDO", "LITE", "CIEN", "DELL", "SMCI", "RMBS", "WDC", "STX", "MPWR", "QCOM", "SPHB", "COHR", "GLW", "VRT"},
    "Energy": {"XLE", "XOP", "OIH", "VDE", "CRAK", "VLO", "MPC", "PSX", "DINO", "PBF", "DK", "XOM", "CVX", "COP", "EOG", "DVN", "OXY", "FANG",
               "CL", "HO", "RB", "BZ", "NG"},
    "Crypto": {"BTC", "MBT", "ETH", "MET", "IBIT", "COIN", "MSTR"},
    "Financials": {"JPM", "BAC", "C", "WFC", "GS", "MS", "KRE", "XLF", "SCHW", "PGR", "AXP", "MA", "V", "CME", "KKR"},
    "Defensives / low-vol": {"SPLV", "XLP", "XLU", "VYM", "VZ", "PG", "KO", "PEP", "JNJ", "NEE", "SCHD", "UNP", "AMGN", "EW", "MRK"},
    "Index / broad": {"SPY", "QQQ", "IWM", "DIA", "RSP", "VT", "VTV", "VO", "VB", "IJH", "VIG"},
}
def _root_tk(tk):
    t = (tk or "").upper().replace("=F", "").split(".")[0]
    return re.sub(r"[FGHJKMNQUVXZ]\d{2}$", "", t) if len(t) > 3 else t
def theme_of(tk):
    t = _root_tk(tk)
    for th, names in THEMES.items():
        if t in names: return th
    return "Other"


def load(name, d):
    p = D / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d


def pct(n, d):
    return (100.0 * n / d) if d else 0.0


def fut_root(p):
    c = (p.get("contract") or p.get("ticker", "")).replace("=F", "")
    m = re.match(r"([A-Z]{1,3}?)[FGHJKMNQUVXZ]\d{2}$", c) or re.match(r"([A-Z]+)", c)   # CLZ26 -> CL (the greedy match read "CLZ", missed the margin table and fell back to NOTIONAL)
    return m.group(1) if m else ""


def sleeve_of_trade(kind):
    k = (kind or "").lower()
    if k in ("future", "futures"): return "Futures"
    if k in ("option", "options", "call", "put", "spread"): return "Options"
    return "Equity"


def strategy_of(o):
    """Attribute a closed trade to a strategy from its id/detail."""
    i = (o.get("id") or "").lower(); d = (o.get("detail") or "").lower(); kind = (o.get("kind") or "").lower()
    if kind in ("future", "futures"): return "Commodity futures"
    if i.endswith("_bps") or i.endswith("_cs") or "put spread" in d or "call spread" in d or "putspread" in i: return "Option structures"
    if any(i.startswith(x) or i.endswith(y) for x in ("mtum", "rsp", "smh", "qqqe", "gld", "gdx", "xli", "xhb", "slv", "sil", "tan", "xle") for y in ("_sx", "_xt", "_gg", "_xs")) or "ratio" in d or "pair" in d: return "Ratio spreads"
    if i.endswith("_dep"): return "Cash-sleeve singles"
    if "ladder" in d or "take-profit" in d or "cut-loss" in d: return "Laddered singles"
    return "Other"


def main():
    lc = load("live_curve.json", [])
    ol = load("order_log.json", [])
    op = load("option_positions.json", [])
    mk = load("option_marks.json", {})

    # ---- daily P&L series ----
    byday = OrderedDict()
    for ptp in lc:
        byday[ptp["t"][:10]] = ptp["pnl"]
    days = list(byday.items())
    dser = [{"d": days[i][0], "p": days[i][1] - days[i - 1][1]} for i in range(1, len(days))]
    dp = [x["p"] for x in dser]
    cum = lc[-1]["pnl"] if lc else 0
    n = len(dp)

    mean = st.mean(dp) if dp else 0
    sd = st.pstdev(dp) if n > 1 else 0
    dd_dev = math.sqrt(sum(min(0, x) ** 2 for x in dp) / n) if n else 0
    ann = math.sqrt(252)
    sharpe_d = (mean / sd) if sd else 0                        # per-day Sharpe (honest, un-annualized)
    sharpe = sharpe_d * ann
    sortino = (mean / dd_dev * ann) if dd_dev else 0
    # standard error of the annualized Sharpe (Lo 2002): SE = sqrt((1 + 0.5 SR_d^2)/n) * sqrt(252)
    sharpe_se = (math.sqrt((1 + 0.5 * sharpe_d ** 2) / n) * ann) if n > 1 else 0
    up_days = pct(sum(1 for x in dp if x > 0), n)
    best = max(dp) if dp else 0
    worst = min(dp) if dp else 0
    # Grant slugging ratio (DAILY basis = his canonical form): avg up-day $ / |avg down-day $|,
    # read paired with up_days (the daily win rate). >1 means winning days outsize losing days.
    _up = [x for x in dp if x > 0]; _dn = [x for x in dp if x < 0]
    avg_up = (sum(_up) / len(_up)) if _up else 0
    avg_dn = (sum(_dn) / len(_dn)) if _dn else 0
    slug_d = (avg_up / abs(avg_dn)) if avg_dn else 0
    # rolling 10-day annualized Sharpe series
    win = 10; roll = []
    for i in range(len(dser)):
        seg = dp[max(0, i - win + 1):i + 1]
        if len(seg) >= 5:
            m2, s2 = st.mean(seg), st.pstdev(seg)
            roll.append(round(m2 / s2 * ann, 2) if s2 else 0)
        else:
            roll.append(0)

    # ---- P&L by trading day of the month (1..N), stacked by month ----
    trading = [(dt, cumv) for dt, cumv in days if date.fromisoformat(dt).weekday() < 5]   # weekdays only
    counters = defaultdict(int); dom = defaultdict(lambda: defaultdict(float))
    for i, (dt, cumv) in enumerate(trading):
        mo = dt[:7]; counters[mo] += 1
        dom[counters[mo]][mo] += (cumv - trading[i - 1][1]) if i > 0 else 0
    dom_months = sorted({dt[:7] for dt, _ in trading})
    dom_max = max(dom.keys()) if dom else 0
    dom_out = {"months": dom_months, "days": list(range(1, dom_max + 1)),
               "stacks": [[round(dom.get(dn, {}).get(mo, 0)) for mo in dom_months] for dn in range(1, dom_max + 1)]}

    # ---- drawdown ----
    # A HIGH-WATER MARK must HOLD for SUSTAIN_MIN minutes (one full mark cycle) to count; troughs count exactly as printed.
    # Mismarks spike the curve for a pass or two (2026-09-09 12:55-13:05: +$48k in 17 min, gone 10 min later) and set a false
    # high-water mark that inflated max drawdown $93.5k -> the real $71.2k (Brad 2026-09-21). Asymmetric on purpose: a mismark can
    # never INFLATE the drawdown, and a real loss can never be filtered AWAY.
    SUSTAIN_MIN = 30
    from datetime import datetime as _dtm, timedelta as _td
    _T = [_dtm.strptime(p_["t"][:16], "%Y-%m-%d %H:%M") for p_ in lc]; _V = [p_["pnl"] for p_ in lc]
    def _held(i):
        j = i; lo = _V[i]
        while j + 1 < len(_V) and _T[j + 1] <= _T[i] + _td(minutes=SUSTAIN_MIN): j += 1; lo = min(lo, _V[j])
        return lo
    peak = -1e18; maxdd = 0; peak_i = trough_i = mdd_peak_i = 0; uw = []
    raw_peak = -1e18; raw_maxdd = 0
    for i, ptp in enumerate(lc):
        v = ptp["pnl"]; h = _held(i)
        if h > peak: peak = h; peak_i = i
        d_here = max(0.0, peak - v); uw.append(-round(d_here))
        if d_here > maxdd: maxdd = d_here; trough_i = i; mdd_peak_i = peak_i
        raw_peak = max(raw_peak, v); raw_maxdd = max(raw_maxdd, raw_peak - v)
    cur_dd = max(0.0, peak - lc[-1]["pnl"]) if lc else 0
    _cl = OrderedDict()                                          # daily-close view (last mark per day) - the fund-NAV convention
    for p_ in lc: _cl[p_["t"][:10]] = p_["pnl"]
    _cp = -1e18; close_maxdd = 0
    for _v in _cl.values(): _cp = max(_cp, _v); close_maxdd = max(close_maxdd, _cp - _v)
    try:
        mdd_days = (date.fromisoformat(lc[trough_i]["t"][:10]) - date.fromisoformat(lc[mdd_peak_i]["t"][:10])).days
    except Exception:
        mdd_days = 0
    calmar = (cum / maxdd) if maxdd else 0

    # ---- trade stats ----
    rl = [o for o in ol if o.get("realized") is not None]
    rv = [o["realized"] for o in rl]
    w = [x for x in rv if x > 0]; l = [x for x in rv if x < 0]; nz = [x for x in rv if x != 0]
    win_rate = pct(len(w), len(nz))
    avg_win = (sum(w) / len(w)) if w else 0
    avg_loss = (sum(l) / len(l)) if l else 0
    pl_ratio = (avg_win / abs(avg_loss)) if avg_loss else 0
    expectancy = (win_rate / 100 * avg_win + (1 - win_rate / 100) * avg_loss) if nz else 0
    tm, ts = (st.mean(rv), st.pstdev(rv)) if len(rv) > 1 else (0, 0)
    def moment(k): return sum(((x - tm) / ts) ** k for x in rv) / len(rv) if (rv and ts) else 0
    skew = moment(3); kurt = moment(4) - 3

    hist = []
    if rv:
        lo, hi = min(rv), max(rv); span = (hi - lo) or 1; nb = 11; counts = [0] * nb
        for x in rv:
            counts[min(nb - 1, int((x - lo) / span * nb))] += 1
        hist = [{"lo": round(lo + span * b / nb), "hi": round(lo + span * (b + 1) / nb), "c": counts[b]} for b in range(nb)]

    byc = defaultdict(list)
    for o in rl: byc[sleeve_of_trade(o.get("kind"))].append(o["realized"])
    by_sleeve = []
    for cls, vals in sorted(byc.items()):
        nzv = [x for x in vals if x != 0]
        wv = [x for x in nzv if x > 0]; lv = [x for x in nzv if x < 0]
        aw = (sum(wv) / len(wv)) if wv else 0; al = (sum(lv) / len(lv)) if lv else 0
        by_sleeve.append({"cls": cls, "n": len(vals), "win": round(pct(len(wv), len(nzv))),
                          "total": round(sum(vals)), "avg": round(sum(vals) / len(vals)) if vals else 0,
                          "slug": round(aw / abs(al), 2) if al else (None if wv else 0)})   # None = wins, no losses yet (inf)

    # per-strategy attribution
    bystr = defaultdict(list)
    for o in rl: bystr[strategy_of(o)].append(o["realized"])
    strat = []
    for s, vals in bystr.items():
        nzv = [x for x in vals if x != 0]
        wv = [x for x in nzv if x > 0]; lv = [x for x in nzv if x < 0]
        aw = (sum(wv) / len(wv)) if wv else 0; al = (sum(lv) / len(lv)) if lv else 0
        strat.append({"s": s, "n": len(vals), "win": round(pct(len(wv), len(nzv))),
                      "total": round(sum(vals)), "exp": round(sum(vals) / len(vals)) if vals else 0,
                      "slug": round(aw / abs(al), 2) if al else (None if wv else 0)})   # None = wins, no losses yet (inf)
    strat.sort(key=lambda r: -r["total"])

    # ---- COMPLETED-ONLY curve: banked P&L from trades exited in full (the Completed tab), no marks ----
    #      x = exit order (last closing fill in the blotter; falls back to the open date), y = cumulative realized.
    tb = load("trading_book.json", {})
    closed = [p for p in tb.get("live", []) if p.get("closed")]
    exit_ts = {}
    for o in ol:
        if o.get("action") in ("sell", "trim", "cut") and o.get("id") and o.get("ts", "") > exit_ts.get(o["id"], ""):
            exit_ts[o["id"]] = o["ts"]
    def _xts(p):
        return exit_ts.get(p.get("id"), "") or ((p.get("fills") or [{}])[0].get("dt", "") + " 16:00")
    seq = sorted(({"id": p.get("id"), "sym": p.get("sym", ""), "ts": _xts(p), "r": round(p.get("realized") or 0)} for p in closed),
                 key=lambda r: r["ts"])
    c_cum = []; run = 0; c_peak = -1e18; c_maxdd = 0; c_uw = []; c_streak = c_worst_streak = 0
    for r in seq:
        run += r["r"]; c_cum.append(run)
        if run > c_peak: c_peak = run
        d_here = c_peak - run; c_uw.append(-round(d_here)); c_maxdd = max(c_maxdd, d_here)
        c_streak = (c_streak + 1) if r["r"] < 0 else 0; c_worst_streak = max(c_worst_streak, c_streak)
    _pos = {p.get("id"): p for p in op}
    for r in seq: r["feed"] = feed_of(_pos.get(r["id"], {"id": r["id"], "sym": r["sym"]}))
    _bf = defaultdict(list)
    for r in seq: _bf[r["feed"]].append(r["r"])
    by_feed = []                                        # research-to-results: banked P&L per research feed (Brad 2026-09-23)
    for f, vals in _bf.items():
        nzv = [x for x in vals if x != 0]; wv = [x for x in nzv if x > 0]; lv = [x for x in nzv if x < 0]
        aw = (sum(wv) / len(wv)) if wv else 0; al = (sum(lv) / len(lv)) if lv else 0
        by_feed.append({"feed": f, "n": len(vals), "win": round(pct(len(wv), len(nzv))), "total": round(sum(vals)),
                        "exp": round(sum(vals) / len(vals)) if vals else 0, "slug": round(aw / abs(al), 2) if al else (None if wv else 0),
                        "best": round(max(vals)), "worst": round(min(vals))})
    by_feed.sort(key=lambda r: -r["total"])
    c_r = [r["r"] for r in seq]; c_nz = [x for x in c_r if x != 0]
    c_w = [x for x in c_nz if x > 0]; c_l = [x for x in c_nz if x < 0]
    c_aw = (sum(c_w) / len(c_w)) if c_w else 0; c_al = (sum(c_l) / len(c_l)) if c_l else 0
    c_win = pct(len(c_w), len(c_nz))
    c_bymo = defaultdict(lambda: [0, 0, 0])            # month -> [n, wins, total]
    for r in seq:
        m = c_bymo[r["ts"][:7]]; m[0] += 1; m[1] += (1 if r["r"] > 0 else 0); m[2] += r["r"]
    c_byday = OrderedDict()
    for r in seq: c_byday[r["ts"][:10]] = c_byday.get(r["ts"][:10], 0) + r["r"]
    completed = {
        "n": len(seq), "total": round(run), "win": round(c_win), "avg_win": round(c_aw), "avg_loss": round(c_al),
        "slug": round(c_aw / abs(c_al), 2) if c_al else None, "exp": round(run / len(seq)) if seq else 0,
        "big_win": max(c_r) if c_r else 0, "big_loss": min(c_r) if c_r else 0,
        "maxdd": round(c_maxdd), "cur_dd": round(c_peak - run) if seq else 0, "worst_streak": c_worst_streak,
        "last_exit": seq[-1]["ts"] if seq else "", "open_at_risk": round(cum - run),   # marked book − banked = still exposed
        "x": [r["ts"][:10] for r in seq], "y": c_cum, "uw": c_uw,
        "seq": [{"sym": r["sym"], "ts": r["ts"], "r": r["r"], "feed": r["feed"]} for r in seq], "by_feed": by_feed,
        "by_month": [{"m": m, "n": v[0], "win": round(pct(v[1], v[0])), "total": round(v[2])} for m, v in sorted(c_bymo.items())],
        "day_x": list(c_byday.keys()), "day_y": [round(v) for v in c_byday.values()],
    }
    # banked vs marked overlay: banked sampled onto the equity-curve day grid (cum realized of exits on/before each day)
    ov_b = []; _run = 0; _k = 0
    for dstr, _ in days:
        while _k < len(seq) and seq[_k]["ts"][:10] <= dstr: _run += seq[_k]["r"]; _k += 1
        ov_b.append(round(_run))
    completed.update({"ov_x": [d for d, _ in days], "ov_marked": [round(v) for _, v in days], "ov_banked": ov_b,
                      "ov_gap_max": max((m - b) for (_, m), b in zip(days, ov_b)) if days else 0})

    # ---- exposure (BLEND: cash notional for equity/options, MARGIN for futures) ----
    def cls_of(p):
        if p.get("asset_class") == "future": return "Futures"
        if "spread" in str(p.get("structure", "")) or p.get("structure") in ("short_call", "short_put", "straddle", "iron_fly"): return "Options"
        return "Equity"
    gross = defaultdict(float); net = 0.0; concentration = ("", 0.0); n_open = 0
    commod_notional = 0.0; rate_notional = 0.0; crypto_notional = 0.0
    long_x = short_x = 0.0; theme_x = defaultdict(lambda: [0.0, 0.0, []]); feed_x = defaultdict(float)
    for p in op:
        if p.get("closed") or p.get("pending"): continue
        n_open += 1
        q = int(p.get("shares") or p.get("contracts") or 0)
        m = float(mk.get(p["id"], {}).get("mark") or p.get("entry_prem") or 0)
        mult = float(p.get("mult", 1))
        notion = q * m * mult
        sign = 1 if p.get("side") == "Long" else -1
        c = cls_of(p)
        if c == "Futures":                                    # margin basis
            root = fut_root(p)
            per = p.get("margin_per") or (CAL_MARGIN.get(root) if p.get("contract2") else None) or FUT_MARGIN.get(root)   # desk override > calendar-spread margin > outright margin
            expo = (float(per) * abs(q)) if per else abs(notion) * 0.10          # unknown root: 10% of notional (was multiplied by contracts twice)
            if root in COMMODITY_ROOTS: commod_notional += sign * abs(notion)
            if root in RATE_ROOTS: rate_notional += sign * abs(notion)
            if root in CRYPTO_ROOTS: crypto_notional += sign * abs(notion)
        else:
            expo = abs(notion)
        gross[c] += expo
        if sign > 0: long_x += expo
        else: short_x += expo
        _tk = _root_tk(p.get("contract") or p.get("ticker") or "") if c == "Futures" else _root_tk(p.get("ticker") or "")
        _th = theme_of(_tk); theme_x[_th][0] += sign * expo; theme_x[_th][1] += expo
        if _tk and _tk not in theme_x[_th][2]: theme_x[_th][2].append(_tk)
        feed_x[feed_of(p)] += expo
        net += sign * (expo if c == "Futures" else notion)     # net uses margin for futures too
        if expo > concentration[1]: concentration = (p.get("sym", p["id"]), expo)
    gross_total = sum(gross.values())

    # ---- VaR: parametric + historical ----
    var95 = 1.645 * sd; var99 = 2.326 * sd
    srt = sorted(dp)
    def hv(p):
        if not srt: return 0
        k = max(0, int(math.floor((1 - p) * len(srt))) - 0)
        return -min(0, srt[min(k, len(srt) - 1)])
    hvar95 = hv(0.95); hvar99 = hv(0.99)

    # ---- alpha vs beta + scenario grid ----
    beta = corr = alpha = 0.0; spy_close = OrderedDict()
    try:
        d0 = days[0][0] if days else "2026-08-03"
        spy = yf.download("SPY", start=d0, end=date.today().isoformat(), interval="1d", progress=False, auto_adjust=False)
        sc = (spy["Close"].iloc[:, 0] if hasattr(spy["Close"], "columns") else spy["Close"]).dropna()
        spr = {}; prev = None
        for idx, v in zip(sc.index, sc):
            ds = str(idx.date())
            if prev is not None: spr[ds] = (float(v) / prev - 1) * 100
            prev = float(v)
            spy_close[ds] = float(v)
        pairs = [(spr[x["d"]], x["p"]) for x in dser if x["d"] in spr]
        if len(pairs) > 3:
            xs = [a for a, _ in pairs]; ys = [b for _, b in pairs]
            mx, my = st.mean(xs), st.mean(ys)
            cov = sum((a - mx) * (b - my) for a, b in pairs) / len(pairs)
            vx = st.pvariance(xs); sxx = st.pstdev(xs); syy = st.pstdev(ys)
            beta = cov / vx if vx else 0
            corr = cov / (sxx * syy) if (sxx and syy) else 0
            alpha = my - beta * mx
    except Exception as e:
        print("SPY regression skipped:", str(e)[:60])

    scenarios = [
        {"name": "Equity -5% (SPY)", "pnl": round(beta * -5)},
        {"name": "Equity -10% (SPY)", "pnl": round(beta * -10)},
        {"name": "Commodities -10%", "pnl": round(commod_notional * -0.10)},
        {"name": "Commodities +10%", "pnl": round(commod_notional * 0.10)},
        {"name": "Rates +50bps", "pnl": round(rate_notional * -0.005 * 12)},   # ~12y dur proxy on bond notional
        {"name": "Crypto -10%", "pnl": round(crypto_notional * -0.10)},
        {"name": "Crypto +10%", "pnl": round(crypto_notional * 0.10)},
        {"name": "1-day 99% VaR (hist)", "pnl": -round(hvar99)},
    ]

    out = {
        "asof": datetime.now().strftime("%Y-%m-%d %H:%M"), "nav": NAV,
        "perf": {"days": len(days), "cum_pnl": round(cum), "cum_ret": round(pct(cum, NAV), 2),
                 "avg_day": round(mean), "daily_vol": round(sd), "sharpe": round(sharpe, 2),
                 "sharpe_d": round(sharpe_d, 2), "sharpe_se": round(sharpe_se, 2),
                 "sharpe_lo": round(sharpe - sharpe_se, 2), "sharpe_hi": round(sharpe + sharpe_se, 2),
                 "sortino": round(sortino, 2), "up_days": round(up_days), "best": round(best), "worst": round(worst),
                 "slug_d": round(slug_d, 2), "avg_up": round(avg_up), "avg_dn": round(avg_dn),
                 "roll_x": [x["d"] for x in dser], "roll_y": roll},
        "dd": {"max": round(maxdd), "max_pct": round(pct(maxdd, NAV), 2), "cur": round(cur_dd),
               "cur_pct": round(pct(cur_dd, NAV), 2), "days": mdd_days, "calmar": round(calmar, 1),
               "raw_max": round(raw_maxdd), "close_max": round(close_maxdd), "sustain_min": SUSTAIN_MIN,
               "peak_t": (lc[mdd_peak_i]["t"] if lc else ""), "peak_v": (round(_held(mdd_peak_i)) if lc else 0),
               "trough_t": (lc[trough_i]["t"] if lc else ""), "trough_v": (round(lc[trough_i]["pnl"]) if lc else 0)},
        "trades": {"n": len(rl), "win": round(win_rate), "avg_win": round(avg_win), "avg_loss": round(avg_loss),
                   "pl": round(pl_ratio, 2), "slug": round(pl_ratio, 2), "exp": round(expectancy), "big_win": round(max(rv) if rv else 0),
                   "big_loss": round(min(rv) if rv else 0), "skew": round(skew, 2), "kurt": round(kurt, 2),
                   "hist": hist, "by_sleeve": by_sleeve, "strat": strat},
        "exp_": {"gross": round(gross_total), "gross_pct": round(pct(gross_total, NAV)),
                 "net": round(net), "net_pct": round(pct(net, NAV)),
                 "by_class": {k: round(v) for k, v in gross.items()},
                 "conc_name": concentration[0], "conc_pct": round(pct(concentration[1], NAV), 1),
                 "var95": round(var95), "var95_pct": round(pct(var95, NAV), 2),
                 "var99": round(var99), "var99_pct": round(pct(var99, NAV), 2),
                 "hvar95": round(hvar95), "hvar95_pct": round(pct(hvar95, NAV), 2),
                 "hvar99": round(hvar99), "hvar99_pct": round(pct(hvar99, NAV), 2),
                 "beta": round(beta), "corr": round(corr, 2), "alpha": round(alpha),
                 "cap": CAP_PER_TRADE, "n_open": n_open, "scenarios": scenarios, "basis": "margin (futures) + cash (equity/options)",
                 "long": round(long_x), "short": round(short_x), "long_pct": round(pct(long_x, NAV), 1), "short_pct": round(pct(short_x, NAV), 1),
                 "themes": sorted([{"theme": k, "net": round(v[0]), "gross": round(v[1]), "gross_pct": round(pct(v[1], NAV), 1),
                                    "net_pct": round(pct(v[0], NAV), 1), "names": v[2]} for k, v in theme_x.items()], key=lambda r: -r["gross"]),
                 "by_feed": sorted([{"feed": k, "gross": round(v), "gross_pct": round(pct(v, NAV), 1)} for k, v in feed_x.items()], key=lambda r: -r["gross"])},
        "daily": dser,
        "spy": ({"x": list(spy_close.keys()), "y": [round(NAV * (v / list(spy_close.values())[0] - 1)) for v in spy_close.values()]} if spy_close else {}),
        "eq_x": [days[i][0] for i in range(len(days))], "eq_y": [days[i][1] for i in range(len(days))],
        "uw_x": [p["t"][:10] for p in lc], "uw_y": uw, "dom": dom_out,
        "completed": completed,
    }
    (D / "risk_model.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"risk_model.json: Sharpe {out['perf']['sharpe']} (+/-{out['perf']['sharpe_se']}, daily {out['perf']['sharpe_d']}) | "
          f"maxDD {out['dd']['max_pct']}% | win {out['trades']['win']}% P/L {out['trades']['pl']} | "
          f"gross {out['exp_']['gross_pct']}% (margin-blended) | strat={len(strat)} | SPY corr {out['exp_']['corr']}")
    print("  exposure by class:", out["exp_"]["by_class"])


if __name__ == "__main__":
    main()
