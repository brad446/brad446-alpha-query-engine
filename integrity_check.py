"""
integrity_check.py - automated "test for truth" on the system itself (Brad 2026-09-25).

Every silent failure this system has had leaves a trace one of these checks reads: a whole date dropped by a data source,
a spread priced off a closed market, a plan file that wasn't there while the runner said "done", a step hung on IBKR, a
laptop asleep through the half-hour passes, a nightly that ran 10 hours. Runs at the end of every half-hour pass (before the
terminal build, so the Desk shows the result) and on demand.

  python integrity_check.py        -> web/data/integrity.json  {generated, status OK|WARN|FAIL, checks:[{name,status,detail}]}

It never changes the book. Exit code is always 0 (a check must never break the pass that runs it).
"""
import json, re, subprocess, sys, time
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np

D = Path(__file__).parent; DATA = D / "web/data"; sys.path.insert(0, str(D))
NOW = datetime.now(); TODAY = NOW.strftime("%Y-%m-%d")
WEEKDAY = NOW.weekday() < 5
RTH = WEEKDAY and (NOW.replace(hour=9, minute=35) <= NOW <= NOW.replace(hour=16, minute=5))
PASS_HOURS = WEEKDAY and (NOW.replace(hour=8, minute=5) <= NOW <= NOW.replace(hour=16, minute=40))
checks = []

def add(name, status, detail):
    checks.append({"name": name, "status": status, "detail": detail})

def jl(p, default=None):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return default

def ts(s):
    m = re.match(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})", str(s or ""))
    return datetime.strptime(m.group(1) + " " + m.group(2), "%Y-%m-%d %H:%M") if m else None

def last_session(d=None):
    """The most recent weekday strictly before `d` (default today) - nightly builds should be from it or newer."""
    return str(np.busday_offset(np.datetime64(d or TODAY), -1, roll="backward"))

# 1) scheduled tasks
try:
    ps = ("Get-ScheduledTask | Where-Object { $_.TaskName -like 'AQ*' -and $_.State -ne 'Disabled' } | ForEach-Object { "
          "$i = $_ | Get-ScheduledTaskInfo; '{0}|{1}|{2}|{3}' -f $_.TaskName, $i.LastTaskResult, $i.LastRunTime.ToString('yyyy-MM-dd HH:mm'), $_.State }")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=60).stdout
    bad = []
    for ln in out.splitlines():
        p = ln.strip().split("|")
        if len(p) != 4: continue
        name, res, last, state = p
        if last.startswith("1999"): continue                                         # never run (future one-shot)
        if res not in ("0", "267009", "267011") and last >= (NOW - timedelta(days=3)).strftime("%Y-%m-%d"):
            code = {"2147946720": "0x80070420 already running when triggered (overran its interval)", "267014": "terminated by the time limit",
                    "1": "script error (a .ps1 that failed to parse?)"}.get(res, f"code {res}")
            bad.append(f"{name}: last run {last} -> {code}")
    add("Scheduled tasks", "WARN" if bad else "OK", "; ".join(bad) or "every AQ task's last run returned success")
except Exception as e:
    add("Scheduled tasks", "WARN", f"could not query Task Scheduler ({e})")

# 2) half-hour pass cadence today
try:
    log = (D / "hourly_update.log").read_bytes().decode("utf-8", "ignore").replace("\x00", "")
    runs = sorted(set(re.findall(rf"HOURLY (?:mark|research)\s+{TODAY} (\d\d:\d\d)", log)))   # the pass header reads "HOURLY research" since 2026-11-05
    if PASS_HOURS:
        slots, t = [], NOW.replace(hour=8, minute=0, second=0, microsecond=0)
        while t <= NOW - timedelta(minutes=4) and t <= NOW.replace(hour=16, minute=0):
            slots.append(t); t += timedelta(minutes=30)
        got = [datetime.strptime(f"{TODAY} {r}", "%Y-%m-%d %H:%M") for r in runs]
        missed = [s.strftime("%H:%M") for s in slots if not any(timedelta(0) <= g - s < timedelta(minutes=25) for g in got)]
        add("Half-hour passes", "FAIL" if len(missed) >= 2 else ("WARN" if missed else "OK"),
            (f"missed {', '.join(missed)} (laptop asleep or the task failed)" if missed else f"all {len(slots)} passes ran today"))
    plog = (D / "pnl15.log").read_bytes().decode("utf-8", "ignore").replace("\x00", "") if (D / "pnl15.log").exists() else ""   # the terminal deploy moved to pnl15 (2026-11-05)
    tail = plog[plog.rfind("PNL15 "):] if plog else log[log.rfind("HOURLY mark"):]
    dep = re.search(r"deploy \(trading\) exit (\S+)", tail)
    if dep and dep.group(1) != "0": add("Terminal deploy", "FAIL", f"last pass's terminal deploy exited {dep.group(1)}")
except Exception as e:
    add("Half-hour passes", "WARN", f"could not read hourly_update.log ({e})")

# 3) open positions: marks fresh, quantities sane
pos = jl(DATA / "option_positions.json", []) or []; marks = jl(DATA / "option_marks.json", {}) or {}
openp = [p for p in pos if not p.get("closed") and not p.get("pending")]
stale, nomark, zero = [], [], []
for p in openp:
    q = p.get("contracts") if p.get("contracts") not in (None, 0) else p.get("shares")
    if not q: zero.append(p["id"])
    m = marks.get(p["id"])
    if not m: nomark.append(p["id"]); continue
    t = ts(m.get("asof"))
    lim = timedelta(minutes=50) if RTH else timedelta(hours=20)
    if t and NOW - t > lim and WEEKDAY: stale.append(f"{p['id']} ({m.get('asof','')[:16]})")
entry_mm = [f"{p['id']} ({float(marks[p['id']]['entry']):g} vs {float(p['entry_prem']):g})" for p in openp
            if marks.get(p["id"], {}).get("entry") is not None and float(p.get("entry_prem") or 0)
            and abs(float(marks[p["id"]]["entry"]) / float(p["entry_prem"]) - 1) > 0.002]            # the P&L reads the marks entry (SPHB/SPLV, 2026-09-25)
closed_qty = [p["id"] for p in pos if p.get("closed") and ((p.get("contracts") or 0) if p.get("asset_class") == "future" else (p.get("shares") or 0)) > 0
              and p.get("structure") in ("long_equity", "short_index")]
st = "FAIL" if (zero or nomark or entry_mm) else ("WARN" if (stale or closed_qty) else "OK")
import vehicle as _veh
if _veh.demo_frozen():                     # Brad 2026-10-21: the demo book is frozen by design - its marks stop; check the LIVE sync instead
    st, stale = "OK", []
    _A = jl(_veh.LIVE / "account.json", {}) or {}; _t = ts(_A.get("checked"))
    _lst = ("OK" if _A.get("connected") and _t and (not PASS_HOURS or NOW - _t < timedelta(minutes=50)) else
            "FAIL" if PASS_HOURS and WEEKDAY else "WARN")
    add("Live account sync", _lst, (f"IBKR live account synced {_A.get('checked')}"
                                    if _A.get("connected") and _A.get("nlv") else f"not synced: {_A.get('note') or 'live_sync.py has not run'} (last check {_A.get('checked', 'never')})"))
add("Desk book" + (" (DEMO, frozen 2026-10-21)" if _veh.demo_frozen() else ""), st, "; ".join(x for x in (
    f"{len(openp)} open positions",
    f"STALE marks: {', '.join(stale[:8])}" if stale else "",
    f"NO mark: {', '.join(nomark)}" if nomark else "",
    f"open with ZERO quantity: {', '.join(zero)}" if zero else "",
    f"closed but still holding shares: {', '.join(closed_qty[:6])}" if closed_qty else "",
    f"marks ENTRY differs from the book entry (P&L wrong): {', '.join(entry_mm)}" if entry_mm else "") if x))

# 4) Auto Zone ledger
Z = jl(DATA / "zone/zone_ledger.json")
if Z:
    upd = ts(Z.get("updated")); nb = len(Z.get("books", {}))
    over = [b["name"] for b in Z["books"].values() if b.get("curve") and b["curve"][-1].get("gross", 0) > 100.5]
    old = [f"{b['name']}:{p['sym']}" for b in Z["books"].values() for p in b["positions"] if ts(p.get("marked") or p.get("entry_ts")) and NOW - ts(p.get("marked") or p.get("entry_ts")) > timedelta(days=4)]
    zst = "FAIL" if (PASS_HOURS and upd and NOW - upd > timedelta(minutes=45)) else ("WARN" if (over or old) else "OK")
    add("Auto Zone", zst, "; ".join(x for x in (f"{nb} books, updated {Z.get('updated')}",
        f"over the 100% gross cap: {', '.join(over)}" if over else "", f"unmarked > 4 days: {', '.join(old[:8])}" if old else "") if x))
else:
    add("Auto Zone", "WARN", "no zone ledger")

# 5) the nightly build
try:
    dl = (D / "logs/daily_run.log").read_bytes().decode("utf-8", "ignore")
    starts = [m for m in re.finditer(r"\[\w{3} (\d\d/\d\d/\d{4})\s+(\d+:\d\d:\d\d)\.\d+\] Building research analytics", dl)]
    if starts:
        s = starts[-1]; t0 = datetime.strptime(s.group(1) + " " + s.group(2), "%m/%d/%Y %H:%M:%S"); seg = dl[s.start():]
        done = re.search(r"\[\w{3} (\d\d/\d\d/\d{4})\s+(\d+:\d\d:\d\d)\.\d+\] All done", seg)
        tb = seg.count("Traceback (most recent call last)")
        if done:
            t1 = datetime.strptime(done.group(1) + " " + done.group(2), "%m/%d/%Y %H:%M:%S"); hrs = (t1 - t0).total_seconds() / 3600
            nst = "WARN" if (tb or hrs > 8) else "OK"
            add("Nightly build", nst, f"started {t0:%m-%d %H:%M}, finished {t1:%m-%d %H:%M} ({hrs:.1f} h)" + (f"; {tb} traceback(s) in the run" if tb else ""))
        else:
            age = (NOW - t0).total_seconds() / 3600
            add("Nightly build", "FAIL" if age > 14 else "OK", f"started {t0:%m-%d %H:%M}, not finished ({age:.1f} h in)" + (f"; {tb} traceback(s) so far" if tb else ""))
except Exception as e:
    add("Nightly build", "WARN", f"could not read logs/daily_run.log ({e})")

# 6) model idea files refreshed by the last nightly
MODELS = ["testing15", "best_trades", "storm_book", "dt_ideas", "dt_ideas_weekly", "dt_ideas_weekly_spreads",
          "cand_rangeclose", "cand_outrev", "cand_touch", "cand_hilo", "board_ranked", "gap_regime", "dt_ideas_top5", "reversal_band", "stretch_model", "theme_reversals", "unusual_moves"]
cut = last_session()
stale_m = [m for m in MODELS if not (DATA / f"{m}.json").exists() or datetime.fromtimestamp((DATA / f"{m}.json").stat().st_mtime).strftime("%Y-%m-%d") < cut]
add("Model files", "WARN" if stale_m else "OK", (f"not rebuilt since {cut}: {', '.join(stale_m)}" if stale_m else f"all {len(MODELS)} model files built {cut} or later"))

# 6b) FEED CONTRACTS (Brad 2026-10-10): every idea feed the idea ledger reads (idea_feeds.FEEDS) still has the shape its reader expects.
#     Why: reversal_band.json renamed its win field and the Testing Hub silently dropped every Reversal Band name for days.
try:
    import idea_feeds as IF, sqlite3
    _cut = last_session(); _fails, _warns, _ok = [], [], 0
    _hist = {}
    try:                                                     # how often each feed had ideas in the ledger's last 10 feed dates
        _c = sqlite3.connect(D / "ledger" / "ideas.db")
        _dates = [r[0] for r in _c.execute("SELECT DISTINCT asof FROM ideas ORDER BY asof DESC LIMIT 10")]
        for k, nd in _c.execute(f"SELECT feed, COUNT(DISTINCT asof) FROM ideas WHERE asof IN ({','.join('?' * len(_dates))}) GROUP BY feed", _dates):
            _hist[k] = (nd, len(_dates))
    except Exception:
        pass
    for f in IF.FEEDS + IF.LEDGER_ONLY:
        j = IF._load(f["file"])
        if j is None:
            (_fails if f["expect"] else _warns).append(f"{f['file']} missing or unreadable"); continue
        try: rows = f["rows"](j) or []
        except Exception as e: _fails.append(f"{f['file']}: cannot find its idea rows ({e})"); continue
        bad = {}
        for r in rows:
            for k in f["need"]:
                if not isinstance(r, dict) or r.get(k) is None: bad[k] = bad.get(k, 0) + 1
        if "stats" in f:                                     # a feed whose ideas are scored from a separate statistics table (Reversal Band)
            try: srows = f["stats"](j) or []
            except Exception: srows = []
            for r in srows:
                for k in f["stats_need"]:
                    if not isinstance(r, dict) or r.get(k) is None: bad["stats." + k] = bad.get("stats." + k, 0) + 1
        if bad:
            _fails.append(f"{f['file']}: rows missing " + ", ".join(f"'{k}' ({v})" for k, v in bad.items())); continue
        try: n_read = len([i for i in f["read"](j) if i.get("sym")])
        except Exception as e: _fails.append(f"{f['file']}: reader failed ({e})"); continue
        if n_read < len(rows): _warns.append(f"{f['file']}: read {n_read} of {len(rows)} rows")
        asof = None
        try: asof = IF._iso(f["asof"](j))
        except Exception: pass
        asof = asof or IF.mtime_date(f["file"])
        if asof and asof < _cut: _warns.append(f"{f['file']}: dated {asof}, older than {_cut}")
        h = _hist.get(f["key"])
        if not rows and f["expect"]:
            _warns.append(f"{f['file']}: no ideas" + (f" (had ideas on {h[0]} of the last {h[1]} feed dates)" if h else ""))
        if not bad and not (not rows and f["expect"]): _ok += 1
    _st = "FAIL" if _fails else ("WARN" if _warns else "OK")
    add("Feed contracts", _st, ("; ".join(_fails + _warns))[:900] if (_fails or _warns) else f"all {len(IF.FEEDS)} idea feeds have their required fields and are current")
except Exception as e:
    add("Feed contracts", "WARN", f"check could not run ({e})")

# 6c) TESTING HUB CONSISTENCY: the hub must keep the same ideas, with the same direction and favourable win, as the feeds it reads.
#     2026-10-10 it was dropping every Reversal Band name, labelling short Gap-Open standouts long, and showing Range-Close shorts' raw
#     up-probability as their win. Runs the hub's own bucket code (everything before its page writing) - nothing is written.
try:
    _src = (D / "testing_hub.py").read_text(encoding="utf-8")
    _g = {"__file__": str(D / "testing_hub.py"), "__name__": "hub_check"}
    exec(compile(_src[:_src.index("TODAY = date.today().isoformat()")], "testing_hub.py", "exec"), _g)
    _hub = {b["key"]: b["ideas"] for b in _g["BUCKETS"]}
    _feed = {f["key"]: f for f in IF.FEEDS}
    _map = {"dt": "dt", "dtc": "dtc", "wk": "wk", "wks": "wks", "t5": "t5", "slab": "slab", "gap": "gap", "rev": "rev", "rc": "cand_rangeclose"}
    _issues = []
    for hk, fk in _map.items():
        if hk not in _hub or fk not in _feed: continue
        fi = [i for i in _feed[fk]["read"](IF._load(_feed[fk]["file"])) if i.get("sym")]
        hi = _hub[hk]
        if len(hi) < len(fi): _issues.append(f"{hk}: hub keeps {len(hi)} of the feed's {len(fi)} ideas")
        fsd = {}                                              # a feed can list a name twice (gap: tested + mirror lens) - match on (name, direction)
        for i in fi: fsd.setdefault((str(i["sym"]).upper(), i["dir"]), []).append(i.get("win"))
        fnames = {k[0] for k in fsd}
        wrong_dir = sorted({s for s, d in ((str(i["sym"]).upper(), i["dir"]) for i in hi) if s in fnames and (s, d) not in fsd})
        if wrong_dir: _issues.append(f"{hk}: {len(wrong_dir)} name(s) the hub lists in a direction the feed never gives (e.g. {', '.join(wrong_dir[:3])})")
        wrong_win = sorted({s for s, d, w in ((str(i["sym"]).upper(), i["dir"], i.get("win")) for i in hi)
                            if (s, d) in fsd and w is not None and all(fw is not None and abs(w - fw) > 0.5 for fw in fsd[(s, d)])})
        if wrong_win: _issues.append(f"{hk}: {len(wrong_win)} idea(s) whose win differs from the feed's favourable win (e.g. {', '.join(wrong_win[:3])})")
    add("Testing Hub consistency", "WARN" if _issues else "OK", "; ".join(_issues)[:900] if _issues else "the hub keeps every feed idea with the feed's direction and win")
except Exception as e:
    add("Testing Hub consistency", "WARN", f"check could not run ({e})")

# 7) price-history coverage (stretch model, daily testing, range-close)
rc = list((DATA / "rc_hist").glob("*.json"))
rc_new = datetime.fromtimestamp(max(p.stat().st_mtime for p in rc)).strftime("%Y-%m-%d") if rc else ""
# rc_hist is rebuilt WEEKLY (build_rc_history skips < 6 days), so most files lag by design - report the OLDEST too (2026-10-07: 'newest
# 2026-10-06' read OK while 346 of 358 files were Oct 1). Daily readers (ma_stretch_lab) extend from cache/scan_rangeclose.pkl.
_ages = [(time.time() - p.stat().st_mtime) / 86400 for p in rc] if rc else [99]
_old = sum(1 for a_ in _ages if a_ > 8)
add("Price history (rc_hist)", "FAIL" if len(rc) < 300 else ("WARN" if (rc_new < cut or _old) else "OK"),
    f"{len(rc)} files, newest {rc_new}, oldest {max(_ages):.1f}d (weekly rebuild by design){'; ' + str(_old) + ' older than 8d' if _old else ''}")

# 7b) STEP WATCHDOG (run_step.py, 2026-10-09): steps killed for hanging today - the pass carried on, but that step's output is stale
try:
    _wd = [l.strip() for l in (D / "logs" / "watchdog.log").read_text(encoding="utf-8").splitlines() if l.startswith(NOW.strftime("%Y-%m-%d"))]
except Exception:
    _wd = []
add("Step watchdog", "WARN" if _wd else "OK", (f"{len(_wd)} hung step(s) killed today - last: {_wd[-1][:150]}" if _wd else "no hung steps today"))

# 8) IBKR reachable with fresh prints (market hours only)
if RTH:
    try:
        import ib_fetch
        ib, port = ib_fetch.connect(client_id=45, retries=1, timeout=6)
        ib.RequestTimeout = 20                                          # 2026-10-08: TWS stopped answering at 10:38 and an UNTIMED qualifyContracts
        try:                                                            # hung this check (and the whole 10:30 pass) until 18:14 - every later pass skipped
            from ib_async import Stock
            c = Stock("SPY", "SMART", "USD"); ib.qualifyContracts(c)
            b = ib.reqHistoricalData(c, endDateTime="", durationStr="1800 S", barSizeSetting="1 min", whatToShow="TRADES", useRTH=True, formatDate=1, timeout=20)
            if b:
                import pandas as pd
                t = pd.Timestamp(b[-1].date); t = (t.tz_convert("America/New_York") if t.tzinfo else t).tz_localize(None)
                age = (NOW - t.to_pydatetime()).total_seconds() / 60
                add("IBKR data", "WARN" if age > 25 else "OK", f"port {port}; SPY last 1-min print {t:%H:%M} ({age:.0f} min ago - this account's IBKR bars run ~15 min delayed)")
            else:
                add("IBKR data", "FAIL", f"port {port} connected but no SPY bars (TWS lost its data link?)")
        finally:
            ib.disconnect()
    except Exception as e:
        add("IBKR data", "FAIL", f"not reachable ({str(e)[:120]})")

# 9) AQ Advisor client logins (2026-09-27): a research-site deploy without the D1 binding silently breaks every FIRM login
#    while the owner's master code still works - so check the public, booleans-only /__health endpoint every pass
try:
    import urllib.request
    _rq = urllib.request.Request("https://alphaquery-research.pages.dev/__health", headers={"User-Agent": "Mozilla/5.0 (AQI integrity check)"})
    with urllib.request.urlopen(_rq, timeout=15) as r:                   # Cloudflare 403s python's default user agent
        hh = json.loads(r.read().decode())
    bad_h = [k for k in ("d1_bound", "d1_readable", "firm_logins_available", "session_secret_set") if not hh.get(k)]
    add("Advisor logins", "FAIL" if bad_h else "OK", (f"NOT OK: {', '.join(bad_h)} - firm logins are failing (redeploy the research site WITH wrangler.advisor.toml)" if bad_h
                                                     else "client-login database bound and readable; firm logins available"))
except Exception as e:
    add("Advisor logins", "WARN", f"could not reach /__health ({str(e)[:80]})")

# 10) ADVISOR/AQI FIREWALL (2026-09-27): advisor-submitted ideas are research only. No AQI trading script may read the
#     D1 `intake` table - only intake_run.py (the processor) and the worker touch it.
_fw = []
for _p in D.glob("*.py"):
    if _p.name in ("intake_run.py", "integrity_check.py", "advisor_intake_page.py", "advisor.py"): continue
    try:
        _t = _p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    if "FROM intake" in _t or "api/intake" in _t or "import intake_run" in _t or "from intake_run" in _t:
        _fw.append(_p.name)
add("Advisor/AQI firewall", "FAIL" if _fw else "OK", (f"these scripts touch the advisor idea intake: {', '.join(_fw)}" if _fw
                                                        else "no AQI script reads advisor-submitted ideas"))

# 11) INSTANT ENGINE PARITY (2026-09-27): intake_run.py re-runs every brief the worker produced; a verdict that disagrees (or an
#     episode count off by more than one) lands in web/data/intake_parity.json
try:
    _pj = json.loads((DATA / "intake_parity.json").read_text(encoding="utf-8"))
    _cut = (datetime.utcnow() - timedelta(days=7)).strftime("%Y-%m-%d")
    _mm = [m for m in _pj.get("mismatches", []) if str(m.get("when", "")) >= _cut]
    add("Idea engine parity", "WARN" if _mm else "OK",
        (f"{len(_mm)} instant brief(s) disagreed with the reference engine in 7 days: " + "; ".join(f"{m['ticker']} {m['kind']} ({', '.join(m['issues'])})" for m in _mm[:4])
         if _mm else f"instant briefs agree with the reference engine (last check {_pj.get('checked', '?')} UTC)"))
except FileNotFoundError:
    add("Idea engine parity", "OK", "no instant briefs checked yet")
except Exception as e:
    add("Idea engine parity", "WARN", f"could not read the parity file ({str(e)[:80]})")

# 12) DATA QUALITY (Brad 2026-11-02: "we need to have alerts for incorrect data ... the IB is built to roll into front month, so the data
#     should be clean"). The stored DATA, not the jobs: a series that stopped while its store moved on (HO=F / LE=F sat at Oct 20-21 for 12
#     days while every other future reached Oct 30 - IBKR refused their long histories after the roll), an unfinished session stored as a
#     day (a Sunday-night run stored CL=F's Nov 2 Globex bar), a one-day jump too big to be real, and every miss the fetchers logged
#     (data_events.py). Peer-relative staleness (vs the newest file in the same store) is holiday-proof. Any problem on a symbol that is
#     HELD live or a Flash primary TRADE is a FAIL. Machine-readable items -> candidates' data gate + primary_ideas (no TRADE on bad data).
try:
    import data_events
    _items = []
    def _it(sym, level, what, kind="data"):
        if not any(x["sym"] == sym and x["what"] == what for x in _items): _items.append({"sym": sym, "level": level, "what": what, "kind": kind})
    def _bd(a, b):                                      # business days from a to b (a < b -> positive)
        try: return int(np.busday_count(a, b))
        except Exception: return 0
    def _settled(h, m):                                 # the last session that has SETTLED: stocks 16:00, futures ~17:15 ET
        d = NOW if (NOW.hour, NOW.minute) >= (h, m) else NOW - timedelta(days=1)
        while d.weekday() >= 5: d -= timedelta(days=1)
        return d.strftime("%Y-%m-%d")
    _set_stk, _set_fut = _settled(16, 5), _settled(17, 15)
    def _last_dates(folder, key, pattern="*.json", skip=("_index.json",)):
        out = {}
        for f in (DATA / folder).glob(pattern):
            if f.name in skip or f.name.startswith("_"): continue
            j = jl(f, {}) or {}
            d = j.get(key) if isinstance(j, dict) else None
            if isinstance(d, list) and d: out[f.stem] = (str(d[-1])[:10], j)
        return out
    def _earn_day(sym, last):                          # a big move on the name's own earnings session is real, not a data error (INTC -25.5% 2026-10-30)
        try: return last in ((jl(DATA / "earn_sess" / f"{sym}.json", {}) or {}).get("sessions") or [])
        except Exception: return False
    def _store(label, folder, key, settled, jump_pct, close_key, live_ok=False, lag_ok=0):
        # lag_ok = sessions a file may trail the store BY DESIGN: rc_hist mixes daily futures files with WEEKLY stock / ETF rebuilds (build_rc_history
        # skips < 6 days), so on 2026-11-04 every stock read '3 sessions behind' and the Flash gate turned all 12 primary ideas into WATCH - a false block
        L = _last_dates(folder, key)
        if not L: return 0
        top = max(v[0] for v in L.values())
        if live_ok: top = min(top, settled)             # a forming bar on some roots (Globex overnight) must not make day-session roots (LE, HE) look behind
        for s, (last, j) in L.items():
            # live_ok: the Query Machine's futures store is exported hourly and carries the session still trading on purpose (qcRun leaves an
            # unfinished bar out of every statistic) - only a bar BEYOND the next session is wrong there
            if last > (str(np.busday_offset(np.datetime64(settled), 1, roll="forward")) if live_ok else settled):
                _it(s, "FAIL", f"{label}: last bar {last} is a session still trading (last settled {settled}) - an unfinished bar stored as a day")
            elif last < top and _bd(last, top) > lag_ok:
                n = _bd(last, top)
                _it(s, "WARN" if n < lag_ok + 3 else "FAIL", f"{label}: stopped at {last}, {n} session{'s' if n != 1 else ''} behind the rest of the store ({top})")
            cs = j.get(close_key) if close_key else None
            if isinstance(cs, list) and len(cs) >= 2 and cs[-1] and cs[-2]:
                try:
                    mv = (float(cs[-1]) / float(cs[-2]) - 1) * 100
                    if abs(mv) > jump_pct and not _earn_day(s, last): _it(s, "WARN", f"{label}: last bar moved {mv:+.1f}% ({last}) - check it is real before trading on it")
                except Exception: pass
        if _bd(top, settled) >= 2:
            _it("(" + label + ")", "WARN", f"{label}: newest file is {top}, {_bd(top, settled)} sessions before the last settled session {settled} - the whole store is behind")
        return len(L)
    _n_fut = _store("IBKR futures history (Query Machine)", "ibkr_hist", "d", _set_fut, 12, "c", live_ok=True)
    _n_rcs = _store("price history (rc_hist)", "rc_hist", "dates", _set_fut, 25, "c", lag_ok=6)   # weekly rebuild + a holiday
    _n_int = _store("intraday panel", "intraday", "d", _set_stk, 15, "close")
    # the IBKR daily bar store's own nightly verdict (ibkr_compare): coverage + symbols IBKR could not serve
    _cmp = sorted((D / "cache" / "compare").glob("*/report.json"))
    if _cmp:
        _r = jl(_cmp[-1], {}) or {}
        if (_r.get("coverage_pct") or 100) < 90: _it("(IBKR bar store)", "WARN", f"IBKR daily bar store covers {_r.get('coverage_pct')}% of the universe ({_cmp[-1].parent.name})")
    # what the fetchers logged in the last 36 h (misses / failures; short histories were spliced and are listed as handled)
    _ev = data_events.recent(36)
    _short = sorted({e["sym"] for e in _ev if e["kind"] == "short_history"})
    for e in _ev:
        if e["kind"] in ("fetch_miss", "fetch_failed"):
            # kind 'fetch': a missed fetch is shown but never gates an idea or escalates - the STORED-data checks above already say whether the
            # series is actually stale (2026-11-04: last night's TWS outage misses kept HE=F / LE=F as WATCH after the 06:30 refresh had fresh bars)
            _it(e["sym"], "WARN", f"{e['source']}: {e['kind'].replace('_', ' ')} at {e['at'][5:16]} - {e['detail']}", kind="fetch")
    # escalate: a problem on something HELD live or on a Flash primary TRADE is a FAIL
    _held = set()
    for _p in ((jl(D / "live" / "positions.json", {}) or {}).get("positions") or []):
        _sy = str(_p.get("symbol") or "")
        _held.add(_sy + "=F" if _p.get("sec_type") in ("FUT", "FOP") else _sy)
    _prim = {x.get("sym") for x in ((jl(D / "candidates" / "flash_meta.json", {}) or {}).get("primary") or []) if x.get("tier") == "trade"}
    for x in _items:
        if x["level"] == "WARN" and x.get("kind") != "fetch" and (x["sym"] in _held or x["sym"] in _prim):
            x["level"] = "FAIL"; x["what"] += " - " + ("HELD in the live account" if x["sym"] in _held else "a Flash primary TRADE idea")
    # LIVE LEDGER vs IBKR (2026-11-05): a desk row whose fills do not net to IBKR's position is missing a fill (TWS down, an overnight fill past
    # IBKR's one-day execution window, an expiry / assignment / cash settlement) - its realized P&L on the Desk / P&L tabs is incomplete
    try:
        _lr = jl(D / "live" / "desk" / "option_positions.json", []) or []
        _lr = _lr if isinstance(_lr, list) else (_lr.get("positions") or [])
        _gaps = [r for r in _lr if r.get("fills_gap")]
        checks.append({"name": "Live ledger vs IBKR", "status": "FAIL" if _gaps else "OK",
                       "detail": (f"{len(_gaps)} trade(s) whose fills on file do not net to IBKR's position - realized P&L incomplete until the IBKR statement fills them in: "
                                  + "; ".join(f"{r.get('ticker')} {r.get('fills_gap'):+g}" for r in _gaps[:12]) + (" ..." if len(_gaps) > 12 else ""))
                                 if _gaps else f"every live trade's fills net to IBKR's position ({len(_lr)} rows)"})
    except Exception as e:
        checks.append({"name": "Live ledger vs IBKR", "status": "WARN", "detail": f"could not check: {e}"})
    _st = "FAIL" if any(x["level"] == "FAIL" for x in _items) else "WARN" if _items else "OK"
    _syms = sorted({x["sym"] for x in _items})
    checks.append({"name": "Data quality", "status": _st,
                   "detail": ((f"{len(_items)} problem(s) on {len(_syms)} symbol(s): " + "; ".join(f"{x['sym']} {x['what']}" for x in _items[:6])
                               + (" ..." if len(_items) > 6 else "")) if _items else
                              f"stored data current and clean: {_n_fut} IBKR futures histories, {_n_rcs} price histories, {_n_int} intraday panels; no fetch misses in 36 h")
                              + (f" | handled: IBKR served short continuous history for {', '.join(_short)} - spliced onto the older bars" if _short else ""),
                   "items": _items})
except Exception as e:
    add("Data quality", "WARN", f"the data-quality check itself failed ({str(e)[:100]})")

# 13) WHICH PRICES IS RESEARCH ON? (Brad 2026-11-08: research sat on Yahoo from Nov 4 with nothing saying so)
try:
    import ibkr_compare as _ic
    _src = _ic.source_status()
    add("Research data source", _src["level"], _src["text"])
except Exception as e:
    add("Research data source", "WARN", f"could not read the IBKR go/no-go ({str(e)[:100]})")

rank = {"OK": 0, "WARN": 1, "FAIL": 2}
status = max((c["status"] for c in checks), key=lambda s: rank[s]) if checks else "OK"
(DATA / "integrity.json").write_text(json.dumps({"generated": NOW.strftime("%Y-%m-%d %H:%M"), "status": status, "checks": checks}, indent=1), encoding="utf-8")
print(f"integrity {status} at {NOW:%H:%M}")
for c in checks:
    print(f"  [{c['status']:4}] {c['name']}: {c['detail']}")
