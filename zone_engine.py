"""
zone_engine.py - the AUTO ZONE (Brad 2026-09-25): every model trades its own ideas, independently, with no discretion.

  One $1,000,000 book per model. Quarter-Kelly sizing (the house formula). Fixed rules, written before day one:

  ENTRY    each pass (the half-hour update), every idea the model currently shows that the book does not hold is entered
           at the LIVE price - never back-dated. An idea is (symbol, direction); after an exit it is re-entered only when
           the model re-issues it in a later build (a fresh signal), never on the same stale signal. Sources that mark a
           signal `fresh` are only traded while fresh. Untradeable symbols (indices ^, synthetic baskets) are skipped and logged.
  SIZE     p* = (w*n + 12.5)/(n + 25);  b = min(med, 8)/3;  f = p* - (1 - p*)/b;  q = f/4, clamped 3.5%..7.5% of the book.
           f <= 0 -> no trade. Ratios: each leg q (dollar-neutral). Options (Best Trades): risk <= min(q, 0.75%) of the book.
           Gross cap 100% of the book: ideas are taken in the model's own rank order until it is full.
  FILLS    stocks / ETFs / futures (continuous, as notional exposure): the last IBKR 1-min print, which must be <= 15 min old,
           plus 2 bp cost each side. Options: buy at the ask, sell at the bid (yfinance chain - IBKR's option feed is not wired).
  EXIT     at the model's own horizon (the window its odds were measured on): the first pass on/after entry + h sessions.
           Disaster stop: a -25% move against a linear position. STORM Book also uses its own stop and 2nd target.
           Options: horizon, or the session before expiry.
  NO INTERFERENCE: nothing here reads the desk book; the desk never reads this ledger.

  python zone_engine.py            -> one pass (mark, exit, enter) -> web/data/zone/zone_ledger.json
  python zone_engine.py --dry      -> print what it would do, write nothing
"""
import sys, json, re, math, argparse
from datetime import datetime
from pathlib import Path
import numpy as np, pandas as pd

D = Path(__file__).parent; sys.path.insert(0, str(D))
DATA = D / "web/data"; ZD = DATA / "zone"; ZD.mkdir(exist_ok=True)
LEDGER = ZD / "zone_ledger.json"
NAV0 = 1_000_000
QMIN, QMAX, OPT_RISK_MAX, GROSS_MAX = 0.035, 0.075, 0.0075, 1.00
COST = 0.0002                       # 2 bp each side, linear fills
STOP = -0.25                        # disaster stop on a linear position's own move
STALE_MIN = 25                      # IBKR stock/futures bars on this account arrive ~15 min delayed (checked 2026-09-25)

BOOKS = [  # key, name, colour (terminal feed colours where they exist)
    ("t15", "Testing 15", "#f0b429"), ("bt", "Best Trades", "#c792ea"), ("ens", "Ensemble 25", "#2fd4c4"),
    ("storm50", "STORM 50", "#ff9e64"), ("stormbook", "STORM Book", "#ffb86c"), ("dt", "Daily Testing", "#79c0ff"),
    ("wk", "Weekly Ideas", "#a371f7"), ("wks", "Weekly Spreads", "#ff8fb1"), ("rc", "Completed Reversals", "#9ece6a"),
    ("outrev", "Outside Reversal", "#e0af68"), ("touch", "Touch & Go", "#39c5cf"), ("hilo", "High/Low Breaks", "#58a6ff"),
    ("board", "Research Board", "#8b98a8"), ("gap", "Gap Study", "#56d4dd"), ("semi5", "Semi Top-5", "#d2a8ff"),
    ("revband", "Reversal Band", "#f0883e"), ("stretch", "Stretch Model", "#7ee787"),
    ("stretchlab", "MA Stretch Lab", "#56d364"),   # ma_stretch_lab.py - group-tested, OOS-confirmed stretch setups (Brad 2026-10-06, shadow first)
    ("peerrsi", "Peer-RSI Lookbook", "#e3b341"),   # compass_lookbook.py SHADOW/TRADE cards - washed-out funds vs their proxy (Brad 2026-10-17, shadow first)
    ("referee", "Referee (pre-registered)", "#c9a227"),   # research_referee.py PROMOTE + SEEN-PASS signals (Brad 2026-10-20, shadow first - the live record)
]

# -- BRIER TWINS (Brad 2026-09-26, A/B test of sizing; paper: Gu, Kagan, Sun, Wu, Xu - "When do prophets profit in prediction
#    markets?", arXiv 2607.06166). Every model gets a twin book trading the SAME ideas with the SAME entries / exits / fills; ONLY the
#    size differs. Adapted proper-(Brier) sizing: size on the edge over the BASE (the market's own probability of the outcome), not on
#    the raw forecast, scaled by payoff because our payoffs are not $1 binaries:
#        q     = the name's unconditional win rate for the same direction and horizon (rc_hist closes; else the model's own base)
#        edge  = (win - q) x n/(n+25)          (shrunk toward zero for small samples)
#        raw   = edge x min(median, 8)/3        (payoff scale, as in house Kelly's b)
#        size  = BRIER_C x raw, clamped 1% .. 7.5% of the book; edge <= 0 or median <= 0 -> no trade
#    BRIER_C = 1.32 fixed 2026-09-26 (the median positive raw across that day's 204 ideas -> 5%). Options: risk <= min(size, 0.75%).
BRIER_C, BMIN, BMAX = 1.32, 0.01, 0.075
TWINS = [(k + "_brier", n + " \u00b7 Brier", c) for k, n, c in BOOKS]
# -- BLEND twins (Brad 2026-09-26): a third arm. Trade only when BOTH rules see an edge (Kelly: payoff beats break-even; Brier: win
#    beats the outcome's own base rate) and size at the AVERAGE of the two sizes. Filters each rule's typical miss - Kelly alone bets
#    on drift, Brier alone takes tiny-payoff trades. Options: risk <= min(average, 0.75%).
BLENDS = [(k + "_blend", n + " \u00b7 Blend", c) for k, n, c in BOOKS]
BOOKS_ALL = BOOKS + TWINS + BLENDS
_RC = {}

def _closes(sym):
    if sym not in _RC:
        p = DATA / "rc_hist" / f"{sym}.json"; c = None
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8")); c = pd.Series(d["c"], index=pd.to_datetime(d["dates"]), dtype=float).dropna()
        _RC[sym] = c
    return _RC[sym]

def _base_closes(sym):
    """Futures ('=F'): the fut_base.py series (IBKR from its real-volume start + validated Yahoo depth; Brad 2026-09-28). rc_hist's IBKR
    continuous history is zero-volume before ~2025 and too short for a base (SI=F: 65.8% up over 57 sessions from Jun 2024 vs 53.1% over
    2010-2026). Everything else: rc_hist, unchanged."""
    if sym.endswith("=F"):
        p = DATA / "fut_base" / f"{sym}.json"
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            return pd.Series(d["c"], index=pd.to_datetime(d["dates"]), dtype=float).dropna()
    return _closes(sym)

def base_rate(sym, d, h):
    """The name's own unconditional chance of the idea's outcome (direction, h sessions) - the 'market price' q of the event."""
    cs = [_base_closes(l) for l in sym.split("/")]
    if any(c is None for c in cs): return None
    c = cs[0] if len(cs) == 1 else (cs[0] / cs[1]).dropna()
    f = (c.shift(-int(h)) / c - 1).dropna()
    if len(f) < 250: return None
    return float(((f > 0) if d == "long" else (f < 0)).mean() * 100)

def brier_q(x):
    q = base_rate(x["sym"], x["dir"], x["h"]); src = "rc_hist"
    if q is None and x.get("base") is not None: q, src = float(x["base"]), "model"
    if q is None: return 0.0, None, "no base rate for the outcome (not in rc_hist and the model reports none)"
    edge = (x["win"] - q) / 100 * x["n"] / (x["n"] + 25); b = min(x["med"], 8) / 3
    if edge <= 0 or b <= 0:
        return 0.0, q, f"Brier edge {edge*100:+.1f} pts over base {q:.0f}% ({src}) / median {x['med']:+.2f}% - no trade"
    return min(max(BRIER_C * edge * b, BMIN), BMAX), q, ""

def fresh_asof(asof):
    """Nightly-signal models: only act on a build of the LAST session (never on a file left stale by a failed night)."""
    prev = str(np.busday_offset(np.datetime64(datetime.now().strftime("%Y-%m-%d")), -1, roll="backward"))
    return str(asof or "")[:10] >= prev

def jl(name, default=None):
    p = DATA / f"{name}.json"
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return default

def src_date(name):
    p = DATA / f"{name}.json"
    return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if p.exists() else ""

# ───────────────────────── ideas: every model normalised to one shape ─────────────────────────
TICK = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}(=F)?$")

def ticker_of(x):
    """A tradeable symbol for a candidate row: its own ticker field, else ?t= / ?p= in its link, else inst if it is a ticker."""
    for k in ("ticker", "tk", "t", "sym"):
        if x.get(k): return str(x[k])
    h = str(x.get("href") or "")
    m = re.search(r"[?&]t=([^&#]+)", h)
    if m: return m.group(1)
    m = re.search(r"[?&]p=([^&#]+)", h)
    if m: return m.group(1).replace("_", "/")
    return str(x.get("inst") or "")

def dur_sessions(d, default=21):
    s = str(d or "").lower()
    m = re.search(r"(\d+)\s*d", s)
    if m: return int(m.group(1))
    if "month" in s: return 21
    m = re.search(r"(\d+)\s*week", s)
    if m: return 5 * int(m.group(1))
    if "week" in s: return 5
    return default

def idea(sym, d, win, n, med, h, why, extra=None):
    return {"sym": sym, "dir": d, "win": float(win or 0), "n": int(n or 0), "med": float(med or 0), "h": int(h), "why": why, **(extra or {})}

def raw_to_fav(x, d, w="w21", m="m21"):
    """cand_* files carry the PRICE-direction 21d stats; a short's favourable win / median are the mirror."""
    wv, mv = x.get(w), x.get(m)
    if wv is None or mv is None: return None, None
    return (wv, mv) if d == "long" else (100 - wv, -mv)

def load_ideas():
    I = {k: [] for k, _, _ in BOOKS}
    for x in (jl("testing15", {}) or {}).get("picks", []):
        I["t15"].append(idea(x["sym"], x["dir"], x["win"], x["n"], x["med"], dur_sessions(x.get("dur")), x.get("lead", ""), {"base": x.get("base")}))
    # ens + storm50 books RETIRED 2026-10-10 (Brad): no new ideas; open paper positions keep running their exits to a clean record.
    for x in (jl("storm_book", {}) or {}).get("book", []):
        w, m = raw_to_fav(x, x["trade"])
        if w is None: continue
        I["stormbook"].append(idea(x.get("ticker") or x["inst"], x["trade"], w, x.get("n"), m, 21, f"STORM book #{x.get('rank')}",
                                   {"stop_px": x.get("stop"), "tgt_px": x.get("t2")}))
    for f in ("dt_ideas", "dt_ideas_commodities"):
        for x in (jl(f, {}) or {}).get("ideas", []):
            I["dt"].append(idea(x["t"], x["dir"], x.get("favw"), x.get("n"), x.get("favm"), int(x.get("h") or 21), x.get("lead", ""), {"base": x.get("base_favw")}))
    for x in (jl("dt_ideas_weekly", {}) or {}).get("ideas", []):
        I["wk"].append(idea(x["t"], x["dir"], x.get("favw"), x.get("n"), x.get("favm"), 5 * int(x.get("h") or 4), x.get("lead", ""), {"base": x.get("base_favw")}))
    ws = jl("dt_ideas_weekly_spreads", {}) or {}
    for x in ws.get("commodities", []) + ws.get("ratios", []):
        I["wks"].append(idea(x["t"], x["dir"], x.get("favw"), x.get("n"), x.get("favm"), 5 * int(x.get("h") or 4), x.get("lead", ""), {"base": x.get("base_favw")}))
    for key, f, sub in (("rc", "cand_rangeclose", None), ("outrev", "cand_outrev", None), ("touch", "cand_touch", None),
                        ("hilo", "cand_hilo", None), ("board", "board_ranked", "act")):
        d = jl(f, [] if sub is None else {}) or ([] if sub is None else {})
        for x in (d.get(sub, []) if sub else d):
            if "fresh" in x and not x["fresh"]: continue                 # only live signals where the model says so
            w, m = raw_to_fav(x, x["trade"])
            if w is None: continue
            I[key].append(idea(ticker_of(x), x["trade"], w, x.get("n"), m, 21, str(x.get("signal", ""))[:90]))
    # GAP STUDY - a standout is a name that historically ROSE after its group's trigger gap (win/median over the 10-session path
    # from the gap-day open, both >= its pool). It trades only while LIVE (today's gap crossed the trigger, refreshed each pass).
    gp = jl("gap_regime", {}) or {}
    for x in gp.get("standouts", []):
        if x.get("live"):
            I["gap"].append(idea(x["tk"], "long", x.get("win"), x.get("n"), x.get("med"), int(gp.get("fwd_sessions") or 10),
                                 f"{x.get('glabel')} gap {x.get('last_gap')}% (trigger {x.get('thr')}%)"))
    # SEMI TOP-5 - the nightly bucket (top-5 up-day of the trailing year; fixed 10-session horizon; already edge-filtered)
    st = jl("dt_ideas_top5", {}) or {}
    if fresh_asof(st.get("asof")):
        for x in st.get("ideas", []):
            I["semi5"].append(idea(x["t"], x["dir"], x.get("favw"), x.get("n"), x.get("favm"), int(x.get("h") or 10), x.get("lead", "top-5 day"), {"base": x.get("base_favw")}))
    # REVERSAL BAND - today's reversal-at-the-highs triggers; the DIRECTION follows the measured 30-session outcome (the name's
    # own when it has >= 3 events, else its group's) - these groups have historically bounced, so most trades are long
    rb = jl("reversal_band", {}) or {}
    for gk, g in (rb.get("groups") or {}).items():
        if not fresh_asof(g.get("asof")): continue
        for tr in g.get("today", []):
            tk = tr.get("tk"); nm = next((r for r in g.get("names", []) if r["tk"] == tk), None)
            if nm and (nm.get("n") or 0) >= 3 and nm.get("med") is not None:
                med, wu, cd, n = nm["med"], nm.get("win_up"), nm.get("cont_dn"), nm["n"]
            else:
                med, wu, cd, n = g.get("med_end"), g.get("win_up"), (100 - (g.get("win_up") or 0)), g.get("n_events")
            if med is None: continue
            d = "long" if med > 0 else "short"
            I["revband"].append(idea(tk, d, wu if d == "long" else cd, n, abs(med), int(g.get("h") or 30),
                                     f"{g.get('label')} reversal at the highs ({tr.get('kind')}) - measured 30d {med:+.1f}%"))
    # STRETCH MODEL - universe-wide MA-stretch reverts with measured odds (stretch_model.py; published only if they beat drift)
    sm = jl("stretch_model", {}) or {}
    if fresh_asof(sm.get("asof")):
        for x in sm.get("ideas", []):
            I["stretch"].append(idea(x["t"], x["dir"], x.get("favw"), x.get("n_eff") or x.get("n"), x.get("favm"), int(x.get("h") or 10), x.get("lead", ""), {"base": x.get("base_favw")}))
    # MA STRETCH LAB - only setups admitted at the GROUP level (multiple-testing corrected + out-of-sample confirmed); shadow first
    sl = jl("stretch_lab", {}) or {}
    if fresh_asof(sl.get("asof")):
        for x in sl.get("trades", []):
            I["stretchlab"].append(idea(x["t"], x["dir"], x["win"], x.get("n_train") or x.get("n"), x["med"], int(x["h"]),
                                        f"MA Stretch Lab {x['verdict'].lower()} after a {x.get('leg')}d-{x['side']} stretch - {x.get('basis', '')}, q {x.get('q')}", {"base": x["base"]}))
    # PEER-RSI LOOKBOOK (Brad 2026-10-17: "put URA, XLK, SMH, XLI into an Auto Zone shadow book") - every SHADOW / TRADE card of the
    # lookbook (backtest/compass_lookbook.json): the fund vs its proxy (SPY for sectors, RSP for sub-sectors) as a dollar-neutral ratio, long when
    # washed out. Odds = the GROUP cell the card was built on (pooled hit / normal / event-weeks / median); stop + target = the card's % moves of
    # the ratio from the entry print; horizon = the card's. A card only trades while the lookbook that issued it is from the last session.
    try:
        _lbp = D / "backtest" / "compass_lookbook.json"
        LB = json.loads(_lbp.read_text(encoding="utf-8"))
        if not fresh_asof(datetime.fromtimestamp(_lbp.stat().st_mtime).strftime("%Y-%m-%d")): LB = {}      # stale lookbook -> no NEW entries (open ones keep their exits)
        for c in LB.get("cards", []):
            b, k = c.get("best"), c.get("card")
            if c.get("verdict") not in ("SHADOW", "TRADE") or not b or not k: continue
            I["peerrsi"].append(idea(f'{c["t"]}/{c["proxy"]}', "long" if c["side"] == "low" else "short", b["hit"], b["weeks"], b["med"], int(k["h"]),
                                     f'Peer-RSI {c["side"] == "low" and "washed out" or "stretched"} ({b["n"]}-day, {b["wn"]}): group {b["hit"]:.0f}% vs {b["base"]:.0f}% normal at +{k["h"]}d',
                                     {"base": b["base"], "stop_pct": k.get("stop"), "tgt_pct": k.get("target"), "fixed_q": 0.05}))
    # FIXED 5% per leg (Brad asked for these four by name; an EVIDENCE book): the group's typical relative edge is small (median +0.4..+1.1%),
    # so house Kelly is negative and the Blend 0 - it would never enter on Kelly/Brier. The desk rule is unchanged (Blend 0 = no desk trade).
    except Exception as e:
        print(f"  peer-RSI lookbook ideas unavailable: {e}")
    # REFEREE (Brad 2026-10-20: "build the shadow book") - every signal in web/data/referee_live.json: hypotheses the referee PROMOTED (they passed the
    # global LORD++ budget out-of-sample) and SEEN-PASS ones (already looked at, so they can ONLY earn here, on data after their registration).
    # The trade = the pre-registered spec: the instrument, the thesis direction, the primary horizon as a pure time exit (exactly what was tested -
    # no stop or target the harness never saw). FIXED 5% evidence size: these edges are small per trade, house Kelly sizes them 0; this book exists
    # to build the live record that decides whether any of them ever reaches the desk. No entries off a feed older than the last session.
    try:
        RL = jl("referee_live", {}) or {}
        if fresh_asof(RL.get("asof")):
            for x in RL.get("signals", []):
                I["referee"].append(idea(x["ticker"], x["thesis"], x.get("oos_hit") or 50, x.get("oos_weeks") or 0, x.get("oos_med") or 0, int(x["horizon"]),
                                         f'Referee {x["id"]} ({x["status"]}{", survivorship-biased universe" if x.get("survivorship") else ""}): {x["name"][:90]} '
                                         f'- OOS {x.get("oos_hit")}% of weeks vs 50% (n{x.get("oos_weeks")})', {"base": 50, "fixed_q": 0.05, "ref_id": x["id"]}))
    except Exception as e:
        print(f"  referee ideas unavailable: {e}")
    return I

# ───────────────────────── sizing ─────────────────────────
def kelly_q(win, n, med):
    p = (win / 100 * n + 12.5) / (n + 25)
    b = min(med, 8) / 3
    if b <= 0: return 0.0, 0.0
    f = p - (1 - p) / b
    if f <= 0: return 0.0, f
    return min(max(f / 4, QMIN), QMAX), f

# ───────────────────────── prices ─────────────────────────
def tradeable(sym):
    legs = sym.split("/")
    return all(TICK.match(l) for l in legs) and len(legs) in (1, 2)

class Px:
    """Last IBKR 1-min print per symbol (ET), cached for the pass. Stocks/ETFs SMART RTH; '=F' -> continuous future."""
    def __init__(self):
        import ib_fetch
        self.F = ib_fetch; self.ib, _ = ib_fetch.connect(client_id=55); self.c = {}
    def close(self):
        try: self.ib.disconnect()
        except Exception: pass
    def get(self, sym):
        if sym in self.c: return self.c[sym]
        out = (None, None)
        try:
            from ib_async import Stock, ContFuture
            if sym.endswith("=F"):
                root = sym[:-2]; exch = self.F._SPEC_EXCH.get(root)
                c = ContFuture(root, exch, currency=self.F._CCY.get(exch, "USD")) if exch else None; rth = False
            else:
                c = Stock(self.F._SYM_MAP.get(sym, sym), "SMART", "USD"); rth = False   # RTH-only returns nothing early in the session;
                                                                                        # the print is required to be >= 09:30 today below
            if c is not None and self.ib.qualifyContracts(c):
                b = self.ib.reqHistoricalData(c, endDateTime="", durationStr="1 D", barSizeSetting="1 min", whatToShow="TRADES",
                                              useRTH=rth, formatDate=1, timeout=20)
                if b:
                    t = pd.Timestamp(b[-1].date)
                    t = (t.tz_convert("America/New_York") if t.tzinfo else t).tz_localize(None)
                    if not sym.endswith("=F"):                              # stocks/ETFs: regular-session prints only, never pre/post-market
                        rs = [x for x in b if pd.Timestamp(x.date).tz_convert("America/New_York").tz_localize(None).strftime("%H:%M") >= "09:30"
                              and pd.Timestamp(x.date).tz_convert("America/New_York").tz_localize(None).strftime("%H:%M") < "16:00"] if hasattr(pd.Timestamp(b[-1].date), "tz") and pd.Timestamp(b[-1].date).tzinfo else b
                        if not rs: self.c[sym] = (None, None); return self.c[sym]
                        t = pd.Timestamp(rs[-1].date); t = (t.tz_convert("America/New_York") if t.tzinfo else t).tz_localize(None)
                        out = (float(rs[-1].close), t)
                    else:
                        out = (float(b[-1].close), t)
        except Exception:
            pass
        self.c[sym] = out; return out
    def live(self, sym):
        """(price, ts) when the print is fresh enough to trade on, else (None, reason)."""
        legs = sym.split("/"); pxs = []
        for l in legs:
            v, t = self.get(l)
            if v is None: return None, f"no IBKR price for {l}"
            age = (pd.Timestamp.now() - t).total_seconds() / 60
            if age > STALE_MIN: return None, f"{l} last traded {t:%m-%d %H:%M} ({age:.0f} min ago)"
            pxs.append(v)
        self.last_ts = max(self.get(l)[1] for l in legs)
        return (pxs if len(pxs) > 1 else pxs[0]), None

def opt_quote(tk, exp, right, strike):
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    try:
        ch = yf.Ticker(tk).option_chain(exp); df = ch.calls if right == "C" else ch.puts
        r = df.iloc[(df["strike"] - strike).abs().argsort()[:1]]
        if not len(r) or abs(float(r["strike"].iloc[0]) - strike) > 1e-6: return None
        bid, ask, last = (float(r[k].iloc[0] or 0) for k in ("bid", "ask", "lastPrice"))
        return {"bid": bid, "ask": ask, "mid": (bid + ask) / 2 if bid > 0 and ask > 0 else last}
    except Exception:
        return None

# ───────────────────────── ledger ─────────────────────────
def load_ledger():
    if LEDGER.exists():
        L = json.loads(LEDGER.read_text(encoding="utf-8"))
        for k, n, c in BOOKS_ALL:                                          # a model (or twin) added later joins with a fresh $1M book
            L["books"].setdefault(k, {"name": n, "color": c, "positions": [], "closed": [], "curve": [], "joined": datetime.now().strftime("%Y-%m-%d %H:%M")})
        return L
    return {"started": datetime.now().strftime("%Y-%m-%d %H:%M"), "nav0": NAV0,
            "rules": __doc__.split("NO INTERFERENCE")[0].strip(), "orders": [], "skips": {},
            "books": {k: {"name": n, "color": c, "positions": [], "closed": [], "curve": []} for k, n, c in BOOKS_ALL}}

def pos_value(p):
    """Open P&L of a position at its marks."""
    if p["kind"] == "option":
        return sum(l["side"] * (l["mark"] - l["entry"]) * l["qty"] * 100 for l in p["legs"])
    return sum(l["side"] * (l["mark"] - l["entry"]) * l["qty"] for l in p["legs"])

def gross(p):
    if p["kind"] == "option": return p.get("risk", 0)
    return sum(abs(l["mark"] * l["qty"]) for l in p["legs"])

def book_equity(b):
    return NAV0 + sum(c["pnl"] for c in b["closed"]) + sum(pos_value(p) for p in b["positions"])

def exit_due(entry_date, h):
    return str(np.busday_offset(np.datetime64(entry_date), int(h), roll="forward"))

# ───────────────────────── the pass ─────────────────────────
def run(dry=False):
    L = load_ledger(); now = datetime.now(); NOW = now.strftime("%Y-%m-%d %H:%M"); TODAY = NOW[:10]
    I = load_ideas()
    srcdate = {"t15": src_date("testing15"), "bt": src_date("best_trades"), "ens": src_date("ensemble25"), "storm50": src_date("storm50"),
               "stormbook": src_date("storm_book"), "dt": src_date("dt_ideas"), "wk": src_date("dt_ideas_weekly"),
               "wks": src_date("dt_ideas_weekly_spreads"), "rc": src_date("cand_rangeclose"), "outrev": src_date("cand_outrev"),
               "touch": src_date("cand_touch"), "hilo": src_date("cand_hilo"), "board": src_date("board_ranked"),
               "gap": src_date("gap_regime"), "semi5": src_date("dt_ideas_top5"), "revband": src_date("reversal_band"), "stretch": src_date("stretch_model"), "stretchlab": src_date("stretch_lab"),
               "peerrsi": (datetime.fromtimestamp((D / "backtest" / "compass_lookbook.json").stat().st_mtime).strftime("%Y-%m-%d %H:%M") if (D / "backtest" / "compass_lookbook.json").exists() else ""),
               "referee": src_date("referee_live")}
    px = Px(); log = []; L["skips"] = {}
    _RG = None
    try:
        import regime_gate as _RG
        _gate = _RG.entry_reading(fetch=True)          # flag OFF -> multiplier 1.0, no size change
    except Exception as e:
        _gate = {"enabled": False, "ok": False, "multiplier": 1.0, "warning": str(e)}
        print(f"regime_gate WARNING: overlay unavailable ({e}) - multiplier 1.0")
    if _gate.get("warning"):
        log.append(f"  regime_gate: {_gate['warning']} - stretch entries ungated (multiplier 1.0)")
    elif _gate.get("enabled"):
        log.append(f"  regime_gate: {_gate.get('date')} AR2 {_gate.get('ar2')} pct {_gate.get('ar2_pct')} "
                   f"multiplier {_gate.get('multiplier')} ({_gate.get('state')})")
    def order(bk, p, action, legtxt, pnl=None):
        L["orders"].append({"ts": NOW, "book": bk, "id": p["id"], "sym": p["sym"], "dir": p["dir"], "action": action, "detail": legtxt,
                            "pnl": None if pnl is None else round(pnl)})
    try:
        # 1) MARK + EXIT
        for bk, B in L["books"].items():
            keep = []
            for p in B["positions"]:
                reason = None
                if p["kind"] == "option":
                    marks = [opt_quote(p["und"], p["exp"], l["right"], l["strike"]) for l in p["legs"]]
                    if all(marks):
                        for l, q in zip(p["legs"], marks): l["mark"] = q["mid"]; l["_q"] = q
                        p["marked"] = NOW
                    if TODAY >= p["due"]: reason = f"horizon ({p['h']} sessions)"
                    if p["exp"] <= exit_due(TODAY, 1) and TODAY < p["exp"]: reason = reason or "session before expiry"
                    if reason and all(marks):
                        fill = {id(l): (q["bid"] if l["side"] > 0 else q["ask"]) or q["mid"] for l, q in zip(p["legs"], marks)}
                        pnl = sum(l["side"] * (fill[id(l)] - l["entry"]) * l["qty"] * 100 for l in p["legs"])
                        for l in p["legs"]: l["exit"] = fill[id(l)]; l.pop("_q", None)
                        p.update(exit_ts=NOW, why_exit=reason, pnl=round(pnl, 2)); B["closed"].append(p)
                        order(bk, p, "exit", reason + " - " + ", ".join(f"{'sold' if l['side'] > 0 else 'bought'} {l['qty']} {l['right']}{l['strike']:g} @ {l['exit']:.2f}" for l in p["legs"]), pnl)
                        log.append(f"  [{bk}] EXIT {p['sym']} {reason} {pnl:+,.0f}"); continue
                    for l in p["legs"]: l.pop("_q", None)
                    keep.append(p); continue
                v, why = px.live(p["sym"])
                if v is None:
                    keep.append(p); continue
                vs = v if isinstance(v, list) else [v]
                for l, x in zip(p["legs"], vs): l["mark"] = x
                p["marked"] = NOW
                move = pos_value(p) / p["notional"]
                ratio = vs[0] / vs[1] if len(vs) == 2 else vs[0]
                if TODAY >= p["due"]: reason = f"horizon ({p['h']} sessions)"
                elif move <= STOP: reason = f"disaster stop ({move*100:.1f}%)"
                elif p.get("stop_px") and ((ratio >= p["stop_px"]) if p["dir"] == "short" else (ratio <= p["stop_px"])): reason = f"model stop {p['stop_px']}"
                elif p.get("tgt_px") and ((ratio <= p["tgt_px"]) if p["dir"] == "short" else (ratio >= p["tgt_px"])): reason = f"model target {p['tgt_px']}"
                if reason:
                    for l in p["legs"]: l["exit"] = l["mark"] * (1 - COST * l["side"])
                    pnl = sum(l["side"] * (l["exit"] - l["entry"]) * l["qty"] for l in p["legs"])
                    p.update(exit_ts=NOW, why_exit=reason, pnl=round(pnl, 2)); B["closed"].append(p)
                    order(bk, p, "exit", reason + " - " + ", ".join(f"{l['sym']} @ {l['exit']:.4g}" for l in p["legs"]), pnl)
                    log.append(f"  [{bk}] EXIT {p['sym']} {reason} {pnl:+,.0f}"); continue
                keep.append(p)
            B["positions"] = keep

        # 2) ENTER
        bt_rows = []
        try:
            import bt_rules
            bt_rows = bt_rules.deployable((jl("best_trades", {}) or {}).get("board", []), held=())
        except Exception as e:
            log.append(f"  [bt] rulebook unavailable ({e})")
        for bk, B in L["books"].items():
            held = {(p["sym"], p["dir"]) for p in B["positions"]}
            last_exit = {}
            for c in B["closed"]: last_exit[(c["sym"], c["dir"])] = max(last_exit.get((c["sym"], c["dir"]), ""), c["exit_ts"])
            g = sum(gross(p) for p in B["positions"]) / NAV0
            skips = []
            sizing = "brier" if bk.endswith("_brier") else ("blend" if bk.endswith("_blend") else "kelly")
            model = bk.rsplit("_", 1)[0] if sizing != "kelly" else bk; twin = sizing != "kelly"
            stretch_book = model == "stretch"
            cap = GROSS_MAX
            if stretch_book and _RG is not None:
                cap = _RG.gross_cap(GROSS_MAX, _gate)
            cands = I.get(model, []) if model != "bt" else []
            if model == "bt":
                for r in bt_rows:
                    if r["status"] != "deploy": skips.append(f"{r['tk']}: {r['reason']}"); continue
                    it = r["idea"]; cands.append(idea(r["tk"], r["dir"], it.get("win"), it.get("n"), it.get("med"), dur_sessions(it.get("dur")),
                                                      it.get("lead", ""), {"bt": r, "base": it.get("base")}))
            if sizing != "blend":                   # Kelly + Brier arms RETIRED 2026-10-11 (Brad): the desk sizes with the Blend; no new ideas,
                cands = []                          # open paper positions keep running their exits to a clean record
            seen = set()
            for x in cands:
                key = (x["sym"], x["dir"])
                if key in seen: continue
                seen.add(key)
                if key in held: continue
                if key in last_exit and srcdate[model] <= last_exit[key]:
                    skips.append(f"{x['sym']}: exited {last_exit[key]} - waits for the model to re-issue it"); continue
                if not tradeable(x["sym"]):
                    skips.append(f"{x['sym']}: not a tradeable symbol (index / synthetic basket)"); continue
                if x.get("bt") and x["bt"]["s"]["kind"] != "stock":
                    if not (now.weekday() < 5 and "09:45" <= NOW[11:] <= "15:55"):     # option quotes (yfinance) carry no timestamp:
                        skips.append(f"{x['sym']}: options enter only 09:45-15:55 on a weekday (quotes outside it are stale)"); continue   # 2026-09-26
                    r = x["bt"]; s = r["s"]; exp = r["exp"]
                    f = float(s.get("kelly") or 0)
                    if sizing == "brier":
                        bq, _q0, bwhy = brier_q(x)
                        if bq <= 0: skips.append(f"{x['sym']}: {bwhy}"); continue
                        budget = min(bq, OPT_RISK_MAX) * NAV0
                    elif sizing == "blend":
                        bq, _q0, bwhy = brier_q(x)
                        if f <= 0 or bq <= 0: skips.append(f"{x['sym']}: blend needs both - Kelly f {f:+.3f}, Brier {bq*100:.1f}% {bwhy}"); continue
                        budget = min((min(f / 4, OPT_RISK_MAX) + min(bq, OPT_RISK_MAX)) / 2, OPT_RISK_MAX) * NAV0
                    else:
                        if f <= 0: skips.append(f"{x['sym']}: structure Kelly <= 0"); continue
                        budget = min(f / 4, OPT_RISK_MAX) * NAV0
                    legs, ok = [], True
                    for lg in s["legs"]:
                        right, strike, _, side = lg[0], float(lg[1]), lg[2], lg[3]
                        q = opt_quote(r["tk"], exp, right, strike)
                        if not q or (q["ask"] <= 0 and side == "buy") or (q["bid"] <= 0 and side == "sell"): ok = False; break
                        legs.append({"right": right, "strike": strike, "side": 1 if side == "buy" else -1,
                                     "entry": q["ask"] if side == "buy" else q["bid"], "mark": q["mid"]})
                    if not ok: skips.append(f"{x['sym']}: option chain not quoted - {s['name']}"); continue
                    debit = sum(l["side"] * l["entry"] for l in legs)
                    ks = sorted(l["strike"] for l in legs)
                    width = (ks[-1] - ks[0]) if len(legs) == 2 else None
                    per = (debit if debit > 0 else (width + debit if width else None))
                    if not per or per <= 0: skips.append(f"{x['sym']}: undefined risk on {s['name']}"); continue
                    qty = int(budget // (per * 100))
                    if qty < 1: skips.append(f"{x['sym']}: 1 contract risks ${per*100:,.0f} > budget ${budget:,.0f}"); continue
                    if g + qty * per * 100 / NAV0 > cap: skips.append(f"{x['sym']}: book full (gross cap)"); continue
                    for l in legs: l["qty"] = qty
                    p = {"id": f"{bk}_{x['sym']}_{x['dir']}_{TODAY}", "sym": x["sym"], "dir": x["dir"], "kind": "option", "und": r["tk"], "exp": exp,
                         "struct": s["name"], "legs": legs, "risk": round(qty * per * 100, 2), "notional": round(qty * per * 100, 2),
                         "entry_ts": NOW, "h": x["h"], "due": min(exit_due(TODAY, x["h"]), exp), "win": x["win"], "n": x["n"], "med": x["med"],
                         "kelly_f": round(f, 3), "q": round(budget / NAV0, 4), "why": f"{s['name']} - {x['why']}"}
                    if not dry: B["positions"].append(p); g += p["risk"] / NAV0; held.add(key)
                    order(bk, p, "enter", f"{s['name']} x{qty}: " + ", ".join(f"{'bought' if l['side'] > 0 else 'sold'} {l['right']}{l['strike']:g} @ {l['entry']:.2f}" for l in legs))
                    log.append(f"  [{bk}] ENTER {x['sym']} {s['name']} x{qty} risk ${qty*per*100:,.0f}"); continue
                if x.get("fixed_q"):                                    # evidence book at a fixed size (peer-RSI shadow, 2026-10-17)
                    q = f = float(x["fixed_q"])
                elif sizing == "brier":
                    q, qbase, bwhy = brier_q(x); f = q
                    if q <= 0: skips.append(f"{x['sym']}: {bwhy}"); continue
                elif sizing == "blend":
                    kq, kf = kelly_q(x["win"], x["n"], x["med"]); bq, qbase, bwhy = brier_q(x)
                    if kq <= 0 or bq <= 0:
                        skips.append(f"{x['sym']}: blend needs both - Kelly {kq*100:.1f}% (f {kf:+.3f}), Brier {bq*100:.1f}%{' - ' + bwhy if bwhy else ''}"); continue
                    q = (kq + bq) / 2; f = q
                else:
                    q, f = kelly_q(x["win"], x["n"], x["med"])
                    if q <= 0: skips.append(f"{x['sym']}: Kelly f {f:+.3f} <= 0 (win {x['win']:.0f}% n{x['n']} med {x['med']:+.2f}%)"); continue
                q_ungated, regime_m = q, 1.0
                if stretch_book and _RG is not None:
                    try:
                        q, cap, _meta = _RG.scale_stretch_entry(q, GROSS_MAX, _gate)
                        q_ungated, regime_m = _meta["q_ungated"], _meta["regime_multiplier"]
                    except Exception as e:
                        print(f"regime_gate WARNING: stretch scale failed ({e}) - multiplier 1.0")
                        q, cap, q_ungated, regime_m = q_ungated, GROSS_MAX, q_ungated, 1.0
                legs_sym = x["sym"].split("/")
                add_g = q * len(legs_sym)
                if g + add_g > cap: skips.append(f"{x['sym']}: book full (gross {g*100:.0f}% + {add_g*100:.1f}% > {cap*100:.0f}%)"); continue
                v, why = px.live(x["sym"])
                if v is None: skips.append(f"{x['sym']}: {why}"); continue
                vs = v if isinstance(v, list) else [v]
                sgn = 1 if x["dir"] == "long" else -1
                if x.get("stop_pct") is not None and len(vs) == 2:          # % stop / target on the RATIO (peer-RSI cards) -> levels off the entry print
                    r0 = vs[0] / vs[1]; x = dict(x, stop_px=round(r0 * (1 + sgn * x["stop_pct"] / 100), 6), tgt_px=round(r0 * (1 + sgn * x["tgt_pct"] / 100), 6))
                legs = [{"sym": s_, "side": sgn * (1 if i == 0 else -1), "qty": round(q * NAV0 / vv, 4), "mark": vv,
                         "entry": vv * (1 + COST * sgn * (1 if i == 0 else -1))} for i, (s_, vv) in enumerate(zip(legs_sym, vs))]
                p = {"id": f"{bk}_{x['sym']}_{x['dir']}_{TODAY}", "sym": x["sym"], "dir": x["dir"], "kind": "ratio" if len(legs) == 2 else ("future" if x["sym"].endswith("=F") else "equity"),
                     "legs": legs, "notional": round(q * NAV0, 2), "entry_ts": NOW, "h": x["h"], "due": exit_due(TODAY, x["h"]),
                     "win": x["win"], "n": x["n"], "med": x["med"], "kelly_f": round(f, 3), "q": round(q, 4), "sizing": "fixed 5%/leg (evidence book)" if x.get("fixed_q") else sizing, "why": x["why"], **({"ref_id": x["ref_id"]} if x.get("ref_id") else {}),
                     **({"blend": round(q_ungated, 4), "q_ungated": round(q_ungated, 4), "regime_multiplier": regime_m} if stretch_book else {}),
                     **({"stop_px": x["stop_px"], "tgt_px": x["tgt_px"]} if x.get("stop_px") else {})}
                if not dry: B["positions"].append(p); g += add_g; held.add(key)
                p["px_ts"] = f"{px.last_ts:%Y-%m-%d %H:%M}"
                order(bk, p, "enter", ", ".join(f"{'bought' if l['side'] > 0 else 'sold'} {l['qty']:.2f} {l['sym']} @ {l['entry']:.4g}" for l in legs) + f" (IBKR print {px.last_ts:%H:%M})")
                log.append(f"  [{bk}] ENTER {x['dir']} {x['sym']} q {q*100:.1f}% (f {f:.3f}) h{x['h']}"
                           + (f" blend {q_ungated*100:.1f}% regime_multiplier {regime_m:.2f}" if stretch_book else ""))
            L["skips"][bk] = skips[:60]
            B["curve"].append({"t": NOW, "equity": round(book_equity(B), 2), "open": len(B["positions"]), "gross": round(g * 100, 1)})
    finally:
        px.close()
    L["updated"] = NOW
    if not dry:
        LEDGER.write_text(json.dumps(L, indent=1, default=str), encoding="utf-8")
    for s in log: print(s)
    for bk, B in L["books"].items():
        print(f"{B['name']:20} equity ${book_equity(B):>12,.0f}  open {len(B['positions']):>2}  closed {len(B['closed']):>3}  skipped {len(L['skips'].get(bk, []))}")
    return L

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true"); a = ap.parse_args()
    run(dry=a.dry)
