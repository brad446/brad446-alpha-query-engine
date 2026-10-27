"""research_referee.py - THE REFEREE for the research engine (Brad 2026-10-19: "lets go" on step 1 of the agentic plan: a referee before more researchers).

Every hypothesis - written by Brad, by me in chat, or later by a research agent - goes through ONE fixed harness and ONE global error budget:
  1. PRE-REGISTRATION: `register spec.json` stores the spec + its SHA-256 before any result exists; specs are immutable (a change = a new hypothesis).
     `seen: true` marks an idea someone has already looked at (e.g. found in chat): it is graded but can never be PROMOTED on its backtest -
     it has to earn on data that arrives after its registration date (`live` tracks it).
  2. FIXED HARNESS (`run`): conditions judged only on information up to each session (causal); events = episode starts (signal on after >= 10 sessions
     off); return in the thesis direction from the event close, MINUS the instrument's own causal median return for that horizon (drift-adjusted, so
     50% is the no-edge line); one observation per calendar week (the mean across instruments); in-sample before 2015, OUT-OF-SAMPLE from 2015;
     a random-date PLACEBO with the same counts. The decision uses ONE number per hypothesis: the out-of-sample week-hit at the pre-registered
     primary horizon (other horizons are reported, never decide).
  3. GLOBAL BUDGET: LORD++ online false-discovery control (Javanmard & Montanari 2018) at alpha 0.10 over EVERY fresh hypothesis ever tested, in
     order - each test's threshold depends on how many discoveries came before, so 10,000 tests cannot manufacture winners.
  4. VERDICT: PROMOTE (to a SHADOW feed, never the desk) = p <= LORD threshold AND out-of-sample edge >= +5 pts AND in-sample edge > 0 AND the placebo
     scores at least 3 pts lower; else REJECT. SEEN ideas get SEEN-PASS / SEEN-FAIL and no budget is spent on them.
Ledger: ledger/research.db (hypotheses, tests). Live feed: web/data/referee_live.json (promoted + seen-pass specs firing on the last session).
Universes: funds15 (chartbook ETFs), sectors (11 SPDRs), etfs75 / stocks250 (rangeclose_universe.json - today's largest names = SURVIVORSHIP-BIASED,
flagged on every result). Prices: yfinance adjusted OHLC (cache/referee_px.pkl, refreshed daily).
   python research_referee.py register referee/hypotheses/<file>.json      python research_referee.py run      python research_referee.py board
   python research_referee.py live
"""
import argparse, hashlib, json, math, sqlite3, sys, bisect
from datetime import datetime, date
from pathlib import Path
import numpy as np, pandas as pd
from scipy.stats import binomtest
BASE = Path(__file__).resolve().parent; DB = BASE / "ledger" / "research.db"; CACHE = BASE / "cache" / "referee_px.pkl"
ALPHA, W0, SPLIT, GAP, EDGE_MIN, PLACEBO_GAP = 0.10, 0.05, "2015-01-01", 10, 5.0, 3.0
FUNDS15 = ["QQQ", "SPY", "IWM", "MDY", "RSP", "QQQE", "IWD", "IWF", "SMH", "MTUM", "VLUE", "EWY", "SPHB", "XLP", "XLE"]
SECTORS = ["XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY"]
KINDS = {"move", "ret_rank", "ma_dist", "new_high", "new_low", "gap", "close_open", "ytd_giveback", "weekday", "month"}

def universe(name):
    if name == "funds15": return FUNDS15, False
    if name == "sectors": return SECTORS, False
    U = json.loads((BASE / "web" / "data" / "rangeclose_universe.json").read_text(encoding="utf-8"))
    if name == "stocks250": return [t for t, _ in U["stocks"]], True
    if name == "etfs75": return [t for t, _ in U["etfs"]], False
    if "," in name: return [x.strip().upper() for x in name.split(",")], False
    raise SystemExit(f"unknown universe {name}")

def load_px(tickers):
    import yfinance as yf
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    have = pd.read_pickle(CACHE) if CACHE.exists() else {}
    # cache key = the day AND whether the session had closed when it was built: a cache built before 16:00 lacks today's bar,
    # so the nightly (after the close) must refetch (2026-10-20: a 15:xx build left the nightly judging Oct 19)
    _now = pd.Timestamp.now(); key = str(date.today()) + ("|post" if _now.weekday() >= 5 or _now.hour >= 16 else "|pre")
    stale = have.get("_built") != key
    need = [t for t in tickers if stale or t not in have]
    if need:
        if stale: have = {"_built": key}; need = list(tickers)
        for k in range(0, len(need), 60):
            df = yf.download(need[k:k + 60], start="1998-01-01", auto_adjust=True, progress=False, group_by="ticker", threads=True)
            for t in need[k:k + 60]:
                try: x = df[t] if isinstance(df.columns, pd.MultiIndex) else df
                except KeyError: continue
                x = x[["Open", "High", "Low", "Close"]].dropna(); x.index = pd.to_datetime(x.index).tz_localize(None)
                now = pd.Timestamp.now()                                             # never keep today's unfinished session
                if len(x) and x.index[-1].date() == now.date() and (now.weekday() < 5 and now.hour < 16): x = x.iloc[:-1]
                if len(x) > 300: have[t] = x
        pd.to_pickle(have, CACHE)
    return {t: have[t] for t in tickers if t in have}

# ───────── conditions (same meanings as the Query Machine's) ─────────
def causal_rank(v):
    h, o = [], np.full(len(v), np.nan)
    for i, x in enumerate(v):
        if np.isnan(x): continue
        k = bisect.bisect_right(h, x); h.insert(k, x)
        if len(h) >= 504: o[i] = k / len(h) * 100
    return o
def cond_mask(df, c):
    o, h, l, cl = (df[k].values for k in ("Open", "High", "Low", "Close")); N = len(cl); d = df.index; m = np.zeros(N, bool); k = c["kind"]
    if k == "move":
        n = c.get("n", 1); r = np.full(N, np.nan); r[n:] = (cl[n:] / cl[:-n] - 1) * 100; p = c.get("pct", 0)
        m = (r > 0 if p == 0 else r >= p) if c["side"] == "up" else (r < 0 if p == 0 else r <= -p)
        if c.get("max") is not None: m &= (np.abs(r) <= c["max"])
    elif k == "ret_rank":
        n = c.get("n", 4); r = np.full(N, np.nan); r[n:] = cl[n:] / cl[:-n] - 1; pc = causal_rank(r)
        m = (pc <= c.get("pct", 3)) if c["side"] == "bottom" else (pc >= 100 - c.get("pct", 3))
    elif k == "ma_dist":
        ma = pd.Series(cl).rolling(c["n"]).mean().values; st = (cl / ma - 1) * 100
        m = (st >= c.get("pct", 0)) if c["side"] == "above" else (st <= -c.get("pct", 0))
        if c.get("pct", 0) == 0: m = (st > 0) if c["side"] == "above" else (st < 0)
    elif k in ("new_high", "new_low"):
        s = pd.Series(cl); prev = (s.shift(1).rolling(c["n"]).max() if k == "new_high" else s.shift(1).rolling(c["n"]).min()).values
        m = (cl > prev) if k == "new_high" else (cl < prev)
    elif k == "gap":
        g = np.full(N, np.nan); g[1:] = (o[1:] / cl[:-1] - 1) * 100
        m = (g >= c["pct"]) if c["side"] == "up" else (g <= -c["pct"])
        if c.get("max") is not None: m &= (np.abs(g) <= c["max"])
    elif k == "close_open":
        r = (cl / o - 1) * 100; p = c.get("pct", 0)
        m = (r < 0 if p == 0 else r <= -p) if c["side"] == "below" else (r > 0 if p == 0 else r >= p)
    elif k == "ytd_giveback":
        yend = pd.Series(cl, index=d).groupby(d.year).last()
        if c.get("per", "week") == "day": idx = np.arange(N)
        else: wk = pd.Series(np.arange(N), index=d).groupby(d.to_period("W-FRI")).last().values; idx = wk[:-1] if len(wk) and d[-1].weekday() != 4 else wk
        for a, b in zip(idx[:-1], idx[1:]):
            y0 = yend.get(d[b].year - 1)
            if y0 is None or not cl[a] > y0 or (cl[a] / y0 - 1) * 100 < c.get("gain", 10): continue
            m[b] = (cl[a] - cl[b]) / (cl[a] - y0) * 100 >= c.get("pct", 20)
    elif k == "weekday": m = np.isin(d.weekday + 1, c["days"])
    elif k == "month": m = np.isin(d.month, c["days"])
    m = np.nan_to_num(m.astype(float)).astype(bool)
    if c.get("lag"): m = np.r_[False, m[:-1]]
    return m

def evaluate(spec, PX, placebo_seed=7):
    H = sorted(set([spec["horizon"]] + spec.get("horizons", []))); sg = 1 if spec["thesis"] == "long" else -1
    rng = np.random.default_rng(placebo_seed); res = {h: {"is": {}, "oos": {}, "pl": {}} for h in H}; n_ev = 0; per_inst = {}
    for t, df in PX.items():
        sig = np.ones(len(df), bool)
        for c in spec["conditions"]: sig &= cond_mask(df, c)
        cl = df["Close"].values; d = df.index; N = len(cl); ev, last = [], -10 ** 9
        for i in np.where(sig)[0]:
            if i - last > GAP: ev.append(i)
            last = i
        warm = 504 + 10 if any(c["kind"] == "ret_rank" for c in spec["conditions"]) else 260
        valid = np.arange(warm, N); pl = rng.choice(valid, size=min(len(ev), len(valid)), replace=False) if len(ev) and len(valid) else []
        per_inst[t] = len(ev); n_ev += len(ev)
        for h in H:
            rh = np.full(N, np.nan); rh[:N - h] = cl[h:] / cl[:N - h] - 1
            realized = pd.Series(rh).shift(h); med = realized.expanding(min_periods=126).median().values      # causal: only returns already realized
            for src, idx in (("ev", ev), ("pl", pl)):
                for i in idx:
                    if i + h >= N or np.isnan(med[i]): continue
                    adj = sg * (rh[i] - med[i]); wk = str(d[i].to_period("W")); seg = "oos" if str(d[i].date()) >= SPLIT else "is"
                    key = "pl" if src == "pl" else seg
                    if src == "pl" and seg != "oos": continue
                    res[h][key].setdefault(wk, []).append(adj)
    out = {}
    for h in H:
        row = {}
        for key in ("is", "oos", "pl"):
            wv = [np.mean(v) for v in res[h][key].values()]; n = len(wv); k = int(sum(x > 0 for x in wv))
            row[key] = {"weeks": n, "hit": round(k / n * 100, 1) if n else None, "edge": round(k / n * 100 - 50, 1) if n else None,
                        "p": binomtest(k, n, 0.5, alternative="greater").pvalue if n else 1.0, "med": round(float(np.median(wv)) * 100, 3) if n else None}
        out[h] = row
    return {"by_h": out, "events": n_ev, "per_inst": {k: v for k, v in sorted(per_inst.items(), key=lambda z: -z[1])[:20]}}

# ───────── LORD++ online FDR ─────────
_C = None
def gamma(j):
    global _C
    if _C is None: _C = 1 / sum(math.log(max(i, 2)) / (i * math.exp(math.sqrt(math.log(i)))) for i in range(1, 200000))
    return _C * math.log(max(j, 2)) / (j * math.exp(math.sqrt(math.log(j))))
def lord_alpha(t, discoveries):
    if not discoveries: return gamma(t) * W0
    a = gamma(t) * W0 + (ALPHA - W0) * gamma(t - discoveries[0])
    return a + ALPHA * sum(gamma(t - tj) for tj in discoveries[1:])

# ───────── ledger ─────────
def db():
    DB.parent.mkdir(exist_ok=True); con = sqlite3.connect(DB)
    con.execute("CREATE TABLE IF NOT EXISTS hypotheses (id TEXT PRIMARY KEY, created TEXT, author TEXT, sha TEXT UNIQUE, spec TEXT, seen INT, status TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS tests (t INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, run_at TEXT, p REAL, alpha REAL, discovery INT, verdict TEXT, metrics TEXT)")
    return con
def register(path):
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    specs = spec if isinstance(spec, list) else [spec]; con = db()
    for s in specs:
        for f in ("name", "universe", "conditions", "thesis", "horizon", "rationale", "author"):
            if f not in s: raise SystemExit(f"{s.get('name')}: missing '{f}'")
        if s["thesis"] not in ("long", "short"): raise SystemExit("thesis must be long or short")
        for c in s["conditions"]:
            if c["kind"] not in KINDS: raise SystemExit(f"unknown condition kind {c['kind']}")
        universe(s["universe"])
        canon = json.dumps({k: s[k] for k in ("universe", "conditions", "thesis", "horizon")}, sort_keys=True)
        sha = hashlib.sha256(canon.encode()).hexdigest()
        if con.execute("SELECT id FROM hypotheses WHERE sha=?", (sha,)).fetchone(): print(f"  {s['name']}: already registered (same spec) - skipped"); continue
        hid = f"H{con.execute('SELECT COUNT(*) FROM hypotheses').fetchone()[0] + 1:04d}-{sha[:8]}"
        con.execute("INSERT INTO hypotheses VALUES (?,?,?,?,?,?,?)", (hid, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), s["author"], sha, json.dumps(s), int(bool(s.get("seen"))), "registered"))
        print(f"  registered {hid} {s['name']}{' (SEEN)' if s.get('seen') else ''}")
    con.commit()
def run():
    con = db(); todo = con.execute("SELECT id, spec, seen FROM hypotheses WHERE status='registered' ORDER BY created, id").fetchall()
    for hid, sj, seen in todo:
        s = json.loads(sj); tick, surv = universe(s["universe"]); PX = load_px(tick)
        R = evaluate(s, PX); h = s["horizon"]; prim = R["by_h"][h]; o, i_, pl = prim["oos"], prim["is"], prim["pl"]
        ok_shape = o["edge"] is not None and o["edge"] >= EDGE_MIN and (i_["edge"] or 0) > 0 and (pl["hit"] is None or pl["hit"] <= o["hit"] - PLACEBO_GAP)
        if seen:
            verdict = "SEEN-PASS" if ok_shape and o["p"] < ALPHA else "SEEN-FAIL"; alpha = None; disc = 0
        else:
            t = con.execute("SELECT COUNT(*) FROM tests WHERE alpha IS NOT NULL").fetchone()[0] + 1
            prior = con.execute("SELECT discovery FROM tests WHERE alpha IS NOT NULL ORDER BY t").fetchall()
            discs = [k + 1 for k, (dsc,) in enumerate(prior) if dsc]                      # LORD++ times (1-based, in test order) of earlier discoveries
            alpha = lord_alpha(t, discs); disc = int(o["p"] <= alpha and ok_shape); verdict = "PROMOTE" if disc else "REJECT"
        R["survivorship"] = surv; R["n_instruments"] = len(PX)
        con.execute("INSERT INTO tests (id, run_at, p, alpha, discovery, verdict, metrics) VALUES (?,?,?,?,?,?,?)",
                    (hid, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), o["p"], alpha, disc, verdict, json.dumps(R, default=float)))
        con.execute("UPDATE hypotheses SET status=? WHERE id=?", (verdict, hid)); con.commit()
        print(f"  {hid} {s['name'][:60]:60} | IS {i_['hit']}% OOS {o['hit']}% (wk {o['weeks']}, p {o['p']:.4f}) placebo {pl['hit']}% | "
              + (f"LORD alpha {alpha:.5f} | " if alpha is not None else "seen | ") + verdict + (" | SURVIVORSHIP-BIASED universe" if surv else ""))
def board():
    con = db(); rows = con.execute("SELECT h.id, h.spec, h.seen, h.status, t.p, t.alpha, t.metrics FROM hypotheses h LEFT JOIN tests t ON t.id=h.id ORDER BY h.id").fetchall()
    out = []
    for hid, sj, seen, st, p, a, mj in rows:
        s = json.loads(sj); m = json.loads(mj) if mj else {}; pr = (m.get("by_h") or {}).get(str(s["horizon"])) or {}
        out.append({"id": hid, "name": s["name"], "universe": s["universe"], "thesis": s["thesis"], "horizon": s["horizon"], "seen": bool(seen), "status": st,
                    "p": p, "alpha": a, "is": pr.get("is"), "oos": pr.get("oos"), "placebo": pr.get("pl"), "events": m.get("events"), "survivorship": m.get("survivorship")})
    fresh = [r for r in out if not r["seen"] and r["status"] not in ("registered",)]
    summ = {"hypotheses": len(out), "fresh_tested": len(fresh), "discoveries": sum(r["status"] == "PROMOTE" for r in out), "alpha": ALPHA,
            "next_alpha": lord_alpha(len(fresh) + 1, [i + 1 for i, r in enumerate(fresh) if r["status"] == "PROMOTE"])}
    (BASE / "backtest" / "referee_board.json").write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "summary": summ, "rows": out}, indent=1, default=float), encoding="utf-8")
    print(f"referee: {summ['hypotheses']} hypotheses, {summ['fresh_tested']} fresh tested, {summ['discoveries']} promoted; next test's threshold {summ['next_alpha']:.5f}")
    for r in out: print(f"  {r['id']} {r['status']:10} {r['name'][:70]}")
def live():
    con = db(); rows = con.execute("SELECT id, spec, status, created FROM hypotheses WHERE status IN ('PROMOTE','SEEN-PASS')").fetchall(); feed = []; asof = None
    for hid, sj, st, cr in rows:
        s = json.loads(sj); tick, surv = universe(s["universe"]); PX = load_px(tick)
        mj = con.execute("SELECT metrics FROM tests WHERE id=? ORDER BY t DESC LIMIT 1", (hid,)).fetchone()
        oos = ((json.loads(mj[0]).get("by_h") or {}).get(str(s["horizon"])) or {}).get("oos", {}) if mj else {}
        for t, df in PX.items():
            sig = np.ones(len(df), bool)
            for c in s["conditions"]: sig &= cond_mask(df, c)
            asof = max(asof or "", str(df.index[-1].date()))
            if sig[-1] and not (len(sig) > 1 and sig[-GAP - 1:-1].any()):
                feed.append({"id": hid, "name": s["name"], "status": st, "ticker": t, "date": str(df.index[-1].date()), "thesis": s["thesis"], "horizon": s["horizon"],
                             "shadow_only": True, "needs_live_record": st == "SEEN-PASS", "registered": cr, "survivorship": surv,
                             "oos_hit": oos.get("hit"), "oos_weeks": oos.get("weeks"), "oos_med": oos.get("med"), "oos_p": oos.get("p")})
    (BASE / "web" / "data" / "referee_live.json").write_text(json.dumps({"built": datetime.now().strftime("%Y-%m-%d %H:%M"), "asof": asof, "signals": feed}, indent=1, default=float), encoding="utf-8")
    print(f"referee live: {len(feed)} signal(s) firing on the last session: " + ", ".join(f"{x['ticker']} ({x['id']} {x['thesis']})" for x in feed))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["register", "run", "board", "live"]); ap.add_argument("path", nargs="?"); a = ap.parse_args()
    {"register": lambda: register(a.path), "run": run, "board": board, "live": live}[a.cmd]()
