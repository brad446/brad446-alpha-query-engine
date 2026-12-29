"""idea_ledger.py - every idea from every protocol, every night, with what actually happened (Brad 2026-10-10).

    python idea_ledger.py              log tonight's ideas (all feeds in idea_feeds.FEEDS), then score every idea that has matured
    python idea_ledger.py --score      score only
    python idea_ledger.py --summary    print the per-protocol record so far
    python idea_ledger.py --forward    append realized outcomes for ideas on or after the forward-start date only

Store: ledger/ideas.db (SQLite, local; kept out of web/ because Testing 15 / Best Trades are desk research).
  ideas(idea_id PK, asof, logged_at, protocol, feed, sym, px_sym, dir, horizon, win, base, n, med, px_feed, signal, extra)
      one row per idea per feed date; idea_id = hash(asof|feed|sym|dir|signal) so re-running a night never duplicates.
      win / med are FAVOURABLE to the idea's direction (idea_feeds normalizes every feed's convention).
  outcomes(idea_id, h, entry_date, entry_px, exit_date, exit_px, ret, hit)  for h in 5 / 10 / 21 and the idea's own horizon.
      entry = the close of the idea's asof session (the close that produced it - event-study convention, not a fill);
      exit = the close h sessions later on the instrument's own calendar; ret is in the idea's favour; hit = ret > 0.
Prices: Yahoo adjusted daily closes (ratios = ratio of closes). An idea whose instrument cannot be priced stays unscored
and is counted in the summary, never silently dropped.
Why: until now every feed overwrote itself nightly, so only desk / Auto Zone trades had track records. This gives every protocol an
out-of-sample record of what it claimed versus what happened - the input to calibration, shrinkage and lifecycle gates.
"""
import hashlib, json, sqlite3, sys, warnings
from datetime import datetime, timedelta
from pathlib import Path
import idea_feeds as F

warnings.filterwarnings("ignore")
ROOT = Path(__file__).parent
DB = ROOT / "ledger" / "ideas.db"
HS = (5, 10, 21)


def db():
    DB.parent.mkdir(exist_ok=True)
    c = sqlite3.connect(DB)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS ideas(idea_id TEXT PRIMARY KEY, asof TEXT, logged_at TEXT, protocol TEXT, feed TEXT, sym TEXT, px_sym TEXT,
        dir TEXT, horizon INTEGER, win REAL, base REAL, n REAL, med REAL, px_feed REAL, signal TEXT, extra TEXT);
    CREATE TABLE IF NOT EXISTS outcomes(idea_id TEXT, h INTEGER, entry_date TEXT, entry_px REAL, exit_date TEXT, exit_px REAL, ret REAL, hit INTEGER,
        PRIMARY KEY(idea_id, h));
    CREATE INDEX IF NOT EXISTS ix_ideas_asof ON ideas(asof); CREATE INDEX IF NOT EXISTS ix_ideas_proto ON ideas(protocol);
    CREATE TABLE IF NOT EXISTS outcome_log(
        idea_id TEXT NOT NULL, horizon INTEGER NOT NULL, logged_at TEXT NOT NULL,
        realized_ret REAL NOT NULL, hit INTEGER NOT NULL, claimed_win REAL,
        vs_claimed REAL, entry_date TEXT, exit_date TEXT,
        PRIMARY KEY(idea_id, horizon));
    CREATE TABLE IF NOT EXISTS outcome_log_meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
    """)
    return c


def forward_start(c, today=None):
    """The first asof date the forward log will score. Set once, never moved backward."""
    row = c.execute("SELECT v FROM outcome_log_meta WHERE k='forward_start'").fetchone()
    if row:
        return row[0]
    start = today or datetime.now().strftime("%Y-%m-%d")
    c.execute("INSERT INTO outcome_log_meta(k, v) VALUES ('forward_start', ?)", (start,))
    c.commit()
    return start


def append_outcome(c, idea_id, horizon, realized_ret, claimed_win=None, entry_date=None, exit_date=None, logged_at=None):
    """Append one realized outcome. A second write for the same idea and horizon is ignored.

    hit is 1 when the realized return, already signed in the idea's favour, is above zero.
    vs_claimed is hit*100 minus the idea's claimed win rate, in points. Nothing is updated or deleted.
    """
    hit = int(float(realized_ret) > 0)
    vs = None if claimed_win is None else round(hit * 100.0 - float(claimed_win), 4)
    cur = c.execute(
        "INSERT OR IGNORE INTO outcome_log(idea_id, horizon, logged_at, realized_ret, hit, claimed_win, vs_claimed, entry_date, exit_date) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (idea_id, int(horizon), logged_at or datetime.now().strftime("%Y-%m-%d %H:%M"),
         round(float(realized_ret), 4), hit, claimed_win, vs, entry_date, exit_date))
    return cur.rowcount


def log_forward(c, prices=None, today=None):
    """Score ideas whose asof is on or after the forward-start date, once the horizon has printed.

    Ideas logged before that date are left unscored. Past outcomes are not filled in.
    `prices` maps px_sym -> a pandas Close series. When omitted, prices are fetched.
    """
    start = forward_start(c, today=today)
    rows = c.execute(
        """SELECT i.idea_id, i.asof, i.px_sym, i.dir, i.horizon, i.win FROM ideas i
           WHERE i.asof >= ? AND NOT EXISTS (
             SELECT 1 FROM outcome_log o WHERE o.idea_id = i.idea_id AND o.horizon = i.horizon)""",
        (start,)).fetchall()
    if not rows:
        return 0, 0, start
    if prices is None:
        prices = _forward_prices(rows)
    import pandas as pd
    done = unpriced = 0
    for iid, asof, psym, direction, hz, claimed in rows:
        legs = str(psym).split("/")
        if any(l not in prices for l in legs):
            unpriced += 1
            continue
        s = prices[legs[0]] if len(legs) == 1 else (prices[legs[0]] / prices[legs[1]]).dropna()
        s = s[~s.index.duplicated()]
        on = s.index[s.index <= pd.Timestamp(asof)]
        if not len(on):
            unpriced += 1
            continue
        i0 = s.index.get_loc(on[-1])
        h = int(hz)
        if i0 + h >= len(s):
            continue
        e_px = float(s.iloc[i0]); x_px = float(s.iloc[i0 + h])
        ret = (x_px / e_px - 1.0) * 100.0 * (1 if direction == "long" else -1)
        done += append_outcome(c, iid, h, ret, claimed_win=claimed,
                               entry_date=str(s.index[i0].date()), exit_date=str(s.index[i0 + h].date()))
    c.commit()
    return done, unpriced, start


def _forward_prices(rows):
    import yfinance as yf
    import ibkr_yf  # noqa
    legs = sorted({l for r in rows for l in str(r[2]).split("/")})
    start = (datetime.strptime(min(r[1] for r in rows), "%Y-%m-%d") - timedelta(days=10)).strftime("%Y-%m-%d")
    px = {}
    for k in range(0, len(legs), 60):
        chunk = legs[k:k + 60]
        try:
            df = yf.download(chunk, start=start, auto_adjust=True, progress=False, group_by="ticker", threads=True)
        except Exception:
            continue
        for t in chunk:
            try:
                s = (df[t]["Close"] if len(chunk) > 1 else df["Close"]).squeeze().dropna()
                if len(s):
                    px[t] = s
            except Exception:
                pass
    return px


def log(c):
    now = datetime.now().strftime("%Y-%m-%d %H:%M"); added = {}
    for f, asof, ideas in F.read_all(ledger=True):
        if not asof: continue
        ids = {hashlib.sha1(f"{asof}|{f['key']}|{i['sym']}|{i['dir']}|{i.get('signal', '')}".encode()).hexdigest()[:16] for i in ideas}
        # a feed rebuilt for the SAME date (intraday re-run, a manual rebuild) supersedes its earlier build: drop that date's rows the
        # new build no longer has - only while they have no outcomes (a scored row is history and is never rewritten)
        stale = [r[0] for r in c.execute("SELECT idea_id FROM ideas WHERE feed = ? AND asof = ? AND idea_id NOT IN (SELECT idea_id FROM outcomes)",
                                         (f["key"], asof)) if r[0] not in ids]
        for iid in stale: c.execute("DELETE FROM ideas WHERE idea_id = ?", (iid,))
        if stale: added[f["key"] + " superseded"] = -len(stale)
        for i in ideas:
            iid = hashlib.sha1(f"{asof}|{f['key']}|{i['sym']}|{i['dir']}|{i.get('signal', '')}".encode()).hexdigest()[:16]
            cur = c.execute("INSERT OR IGNORE INTO ideas VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            (iid, asof, now, f["protocol"], f["key"], i["sym"], F.price_sym(i["sym"]), i["dir"], int(i.get("horizon") or 21),
                             i.get("win"), i.get("base"), i.get("n"), i.get("med"), i.get("px"), i.get("signal", ""),
                             json.dumps(i.get("extra") or {}, default=str)))
            added[f["key"]] = added.get(f["key"], 0) + cur.rowcount
    c.commit()
    return added


def score(c):
    import yfinance as yf, pandas as pd
    import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
    # re-resolve the pricing symbol of every not-yet-scored idea (a resolver fix then reaches ideas logged before it)
    for iid, sym, old in c.execute("SELECT idea_id, sym, px_sym FROM ideas WHERE idea_id NOT IN (SELECT idea_id FROM outcomes)").fetchall():
        new = F.price_sym(sym)
        if new != old: c.execute("UPDATE ideas SET px_sym = ? WHERE idea_id = ?", (new, iid))
    c.commit()
    rows = c.execute("""SELECT i.idea_id, i.asof, i.px_sym, i.dir, i.horizon FROM ideas i
                        WHERE (SELECT COUNT(*) FROM outcomes o WHERE o.idea_id = i.idea_id) <
                              (CASE WHEN i.horizon IN (5, 10, 21) THEN 3 ELSE 4 END)""").fetchall()
    if not rows: return 0, 0
    legs = sorted({l for r in rows for l in r[2].split("/")})
    start = (datetime.strptime(min(r[1] for r in rows), "%Y-%m-%d") - timedelta(days=10)).strftime("%Y-%m-%d")
    px = {}
    for k in range(0, len(legs), 60):
        chunk = legs[k:k + 60]
        try:
            df = yf.download(chunk, start=start, auto_adjust=True, progress=False, group_by="ticker", threads=True)
        except Exception:
            continue
        for t in chunk:
            try:
                s = (df[t]["Close"] if len(chunk) > 1 else df["Close"]).squeeze().dropna()
                if len(s): px[t] = s
            except Exception:
                pass
    done = unpriced = 0
    for iid, asof, psym, d, hz in rows:
        ls = psym.split("/")
        if any(l not in px for l in ls): unpriced += 1; continue
        s = px[ls[0]] if len(ls) == 1 else (px[ls[0]] / px[ls[1]]).dropna()
        s = s[~s.index.duplicated()]
        on = s.index[s.index <= pd.Timestamp(asof)]
        if not len(on): unpriced += 1; continue
        i0 = s.index.get_loc(on[-1]); e_px = float(s.iloc[i0])
        for h in sorted(set(HS) | {int(hz)}):
            if i0 + h >= len(s): continue
            x_px = float(s.iloc[i0 + h]); r = (x_px / e_px - 1) * 100 * (1 if d == "long" else -1)
            cur = c.execute("INSERT OR IGNORE INTO outcomes VALUES(?,?,?,?,?,?,?,?)",
                            (iid, h, str(s.index[i0].date()), e_px, str(s.index[i0 + h].date()), x_px, round(r, 4), int(r > 0)))
            done += cur.rowcount
    c.commit()
    return done, unpriced


def summary(c, quiet=False):
    """per protocol: ideas logged, days, scored at the idea's own horizon, claimed win (mean) vs realized hit rate."""
    q = """SELECT i.protocol, COUNT(DISTINCT i.idea_id), COUNT(DISTINCT i.asof), MIN(i.asof), MAX(i.asof),
                  SUM(o.hit IS NOT NULL), AVG(CASE WHEN o.hit IS NOT NULL THEN i.win END), AVG(o.hit) * 100, AVG(o.ret)
           FROM ideas i LEFT JOIN outcomes o ON o.idea_id = i.idea_id AND o.h = i.horizon
           GROUP BY i.protocol ORDER BY COUNT(DISTINCT i.idea_id) DESC"""
    out = []
    for p, n, days, d0, d1, scored, claim, hit, ret in c.execute(q):
        out.append({"protocol": p, "ideas": n, "days": days, "first": d0, "last": d1, "scored": scored or 0,
                    "claimed_win": None if claim is None else round(claim, 1), "realized_hit": None if hit is None else round(hit, 1),
                    "mean_ret": None if ret is None else round(ret, 2)})
    if not quiet:
        print(f"{'protocol':<36}{'ideas':>6}{'days':>5}  {'first':<10} {'last':<10}{'scored':>7}{'claimed':>8}{'actual':>8}{'mean ret':>9}")
        for r in out:
            f = lambda v, s="": "—" if v is None else f"{v}{s}"
            print(f"{r['protocol'][:35]:<36}{r['ideas']:>6}{r['days']:>5}  {r['first']:<10} {r['last']:<10}{r['scored']:>7}{f(r['claimed_win'], '%'):>8}{f(r['realized_hit'], '%'):>8}{f(r['mean_ret'], '%'):>9}")
    (DB.parent / "summary.json").write_text(json.dumps({"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "protocols": out}, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    c = db()
    if "--forward" in sys.argv:
        done, unpriced, start = log_forward(c)
        print(f"idea_ledger: forward log from {start}: appended {done} outcomes; {unpriced} idea(s) could not be priced yet")
    elif "--summary" not in sys.argv:
        if "--score" not in sys.argv:
            added = log(c)
            sup = -sum(v for k, v in added.items() if k.endswith("superseded"))
            print(f"idea_ledger: logged {sum(v for k, v in added.items() if not k.endswith('superseded'))} new ideas"
                  + (f"; {sup} superseded by a same-date rebuild" if sup else ""))
        done, unpriced = score(c)
        print(f"idea_ledger: scored {done} outcomes; {unpriced} idea(s) could not be priced yet")
    tot = c.execute("SELECT COUNT(*), COUNT(DISTINCT asof), (SELECT COUNT(*) FROM outcomes) FROM ideas").fetchone()
    print(f"idea_ledger: {tot[0]} ideas over {tot[1]} feed date(s), {tot[2]} outcomes")
    summary(c, quiet="--summary" not in sys.argv)
