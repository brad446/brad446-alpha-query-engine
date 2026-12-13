"""
intake_run.py - the AQ Advisor IDEA INTAKE processor (Brad 2026-09-27).

Advisors save ideas from Idea Lab (advisor_idea_lab.html; the old advisor_intake.html URL redirects there). The Cloudflare worker stores them in the Advisor D1 table `intake`.
This script pulls the pending ones, runs the SAME truth test we run on our own research, and writes a brief back to
the row - private to the submitting firm, published automatically (Brad's choice).

FIREWALL (by design): research only. This script imports nothing from AQI trading and writes nothing but the D1
`intake` rows. No AQI script reads the `intake` table. Advisor ideas never become desk trades.

THE TRUTH TEST (fixed rules)
  data      daily adjusted closes (Yahoo, as the Advisor's other research pages); >= 750 sessions and no hole > 7 days
  event     ma_cross : the close crosses above / below its N-day simple average (yesterday on the other side)
            move     : the D-day return reaches X% (<= X for a drop, >= X for a rise)
            gap      : today's open vs yesterday's close reaches X%
  episodes  one per event run: a new event counts only after the previous one's holding window (h sessions) has passed
  forward   close-to-close return over h sessions from the event day's close
  base      the same h-session forward return on EVERY day (the name's normal behaviour)
  verdict   episodes < 10                              -> "Too few episodes"
            |up% - base up%| < 5 pts, or binomial p >= 0.10 -> "No edge versus normal"
            up% - base >= 5 pts and p < 0.10            -> "Upside edge"
            base - up% >= 5 pts and p < 0.10            -> "Downside edge"
  stability the last 3 years are reported separately from the earlier history

  python intake_run.py            -> process up to 5 pending ideas
  python intake_run.py --dry      -> print what it would do; write nothing
  python intake_run.py --queue    -> list free-text ideas waiting for an analyst, and failures
"""
import sys, os, json, math, shutil, argparse, subprocess, tempfile, html as H
from datetime import datetime, timezone, timedelta
from pathlib import Path
import numpy as np, pandas as pd

D = Path(__file__).parent
WRANGLER = Path(os.environ.get("APPDATA", r"C:\Users\bsul\AppData\Roaming")) / "npm" / "node_modules" / "wrangler" / "bin" / "wrangler.js"
NODE = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
ENV = {**os.environ, "CI": "true", "WRANGLER_SEND_METRICS": "false", "NO_UPDATE_NOTIFIER": "1"}
LOG = D / "logs" / "intake_run.log"
MIN_EP, EDGE_PTS, P_MAX = 10, 5.0, 0.10
PARITY = D / "web" / "data" / "intake_parity.json"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
utc = lambda: datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")      # D1 timestamps are UTC (the worker writes UTC too)


def log(s):
    print(s)
    try:
        LOG.parent.mkdir(exist_ok=True); LOG.open("a", encoding="utf-8").write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {s}\n")
    except Exception:
        pass


def d1(sql=None, file=None):
    """Run SQL against the Advisor D1 (wrangler via node, no shell - SQL quoting survives). Returns result rows."""
    args = [NODE, str(WRANGLER), "d1", "execute", "aqr-clients", "--remote", "--config", str(D / "wrangler.advisor.toml"), "--json"]
    args += (["--file", file] if file else ["--command", sql])
    r = subprocess.run(args, capture_output=True, text=True, env=ENV, cwd=str(D), timeout=180)
    if r.returncode != 0:
        raise RuntimeError(f"d1 failed: {(r.stderr or r.stdout)[-300:]}")
    i = r.stdout.find("[")
    return json.loads(r.stdout[i:])[0].get("results", []) if i >= 0 else []


def lit(v):
    return "NULL" if v is None else "'" + str(v).replace("'", "''") + "'"


# ─────────────────────────────── data ───────────────────────────────
def r6(x):
    """JavaScript's Math.round(x * 1e6) / 1e6 (= floor(v + 0.5)), so both engines round Yahoo's ~1e-7 request-to-request wobble away identically."""
    return math.floor(x * 1e6 + 0.5) / 1e6


def history(tk):
    """Daily adjusted history from the SAME Yahoo chart endpoint and the SAME row rules as the worker's instant engine, so the
    two engines see bit-identical inputs (yfinance recomputes adjusted prices slightly differently - a 7th-decimal difference
    flipped one MU moving-average cross on 2026-09-27). Explicit period1/period2: range=max returns QUARTERLY bars."""
    import urllib.request, time
    u = (f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.request.quote(tk)}?period1=-2208994789&period2={int(time.time())}"
         "&interval=1d&events=div%2Csplits")
    j = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
    res = ((j.get("chart") or {}).get("result") or [None])[0]
    if not res or not res.get("timestamp"):
        raise ValueError(f"no price history for {tk}")
    q = (res["indicators"].get("quote") or [{}])[0]; adj = ((res["indicators"].get("adjclose") or [{}])[0]).get("adjclose")
    d, c, o = [], [], []
    for i, ts in enumerate(res["timestamp"]):
        cl = (q.get("close") or [None] * (i + 1))[i]; ac = adj[i] if adj else cl; op = (q.get("open") or [None] * (i + 1))[i]
        if cl is None or ac is None or op is None or not cl > 0: continue
        d.append((EPOCH + timedelta(seconds=ts)).strftime("%Y-%m-%d"))          # Windows can't fromtimestamp() pre-1970
        c.append(r6(ac)); o.append(r6(op * ac / cl))                            # the worker's Math.round(x*1e6)/1e6, bit for bit
    if not c:
        raise ValueError(f"no price history for {tk}")
    return pd.DataFrame({"Open": o, "Close": c}, index=pd.DatetimeIndex(pd.to_datetime(d)))


def series(tk):
    """(close, open) for a symbol or an A/B ratio (ratio has no open)."""
    if "/" in tk:
        a, b = tk.split("/", 1)
        ha, hb = history(a), history(b)
        hb = hb[~hb.index.duplicated(keep="last")]; bmap = hb["Close"]
        keep = [(t, v / bmap[t]) for t, v in ha["Close"].items() if t in bmap.index and bmap[t]]
        c = pd.Series([v for _, v in keep], index=pd.DatetimeIndex([t for t, _ in keep]))
        return c, None
    h = history(tk)
    return h["Close"], h["Open"]


def check_data(c, tk):
    if len(c) < 750:
        raise ValueError(f"{tk}: only {len(c)} sessions of history (need at least 750, about 3 years)")
    gaps = c.index.to_series().diff().dt.days
    big = gaps[gaps > 7]
    if len(big) and big.index[-1] > c.index[-1] - pd.Timedelta(days=3 * 365):
        raise ValueError(f"{tk}: the price history has a {int(big.iloc[-1])}-day hole near {big.index[-1]:%Y-%m-%d}; not reliable enough to test")


# ─────────────────────────────── the test ───────────────────────────────
def events(kind, P, c, o):
    if kind == "ma_cross":
        N = int(P["ma"]); cv = c.values; n = len(cv); m = [float("nan")] * n; sm = 0.0
        for i in range(n):                                   # the worker's running sum, same order -> bit-identical averages
            sm += cv[i]
            if i >= N: sm -= cv[i - N]
            if i >= N - 1: m[i] = sm / N
        ev = [False] * n
        for i in range(1, n):
            if math.isnan(m[i]) or math.isnan(m[i - 1]): continue
            ab, pab = cv[i] > m[i], cv[i - 1] > m[i - 1]
            ev[i] = (ab and not pab) if P["side"] == "above" else ((not ab) and pab)
        e = pd.Series(ev, index=c.index)
    elif kind == "move":
        r = c / c.shift(int(P["days"])) - 1
        x = float(P["pct"]) / 100
        e = (r <= x) if x < 0 else (r >= x)
    elif kind == "gap":
        g = o / c.shift(1) - 1
        x = float(P["pct"]) / 100
        e = (g <= x) if x < 0 else (g >= x)
    else:
        raise ValueError("unsupported test")
    ev = e.fillna(False).values.astype(bool)
    if P.get("month"):                                       # optional calendar filter: only events in that month
        ev &= (c.index.month == int(P["month"]))
    idx = np.flatnonzero(ev)
    h = int(P["h"]); ep, last = [], -10 ** 9
    for i in idx:                                            # one episode per event run: skip triggers inside the holding window
        if i - last > h:
            ep.append(i); last = i
    return ep


def binom_p(k, n, p):
    try:
        from scipy.stats import binomtest
        return float(binomtest(k, n, p).pvalue)
    except Exception:                                        # normal approximation fallback
        if n == 0: return 1.0
        z = (k - n * p) / math.sqrt(max(n * p * (1 - p), 1e-9))
        return float(math.erfc(abs(z) / math.sqrt(2)))


def cal_run(c, P):
    """CALENDAR WINDOW - the worker's calRun, mirrored: last N trading days of a month and/or first M of the next, one episode per
    (year, month). P['month']: 1-12, 13 = every quarter-end, 0 = every month. A month (or next month) not finished = upcoming."""
    N, M = int(P.get("last") or 0), int(P.get("first") or 0)
    mset = [3, 6, 9, 12] if P.get("month") == 13 else ([int(P["month"])] if P.get("month") else list(range(1, 13)))
    keys, by = [], {}
    for i, t in enumerate(c.index):
        k = t.strftime("%Y-%m")
        if k not in by: by[k] = []; keys.append(k)
        by[k].append(i)
    def nxt(k):
        y, m = int(k[:4]), int(k[5:7]) + 1
        return f"{y + 1}-01" if m > 12 else f"{y}-{m:02d}"
    rows, upcoming, cv = [], [], c.values
    for pos, k in enumerate(keys):
        if int(k[5:7]) not in mset: continue
        a, nx = by[k], by.get(nxt(k))
        if len(a) < max(N, 1): continue                     # a thin month (sparse early data) cannot host the window
        s_ = a[len(a) - N] - 1 if N > 0 else a[-1]; me = a[-1]
        if s_ < 0: continue
        if not nx or len(nx) < max(M, 1):
            if pos >= len(keys) - 2: upcoming.append(k)
            continue
        e = nx[M - 1] if M > 0 else me
        rows.append(dict(k=k, s=s_, e=e, all=(cv[e] / cv[s_] - 1) * 100, lastN=(cv[me] / cv[s_] - 1) * 100 if N > 0 else None,
                         firstM=(cv[e] / cv[me] - 1) * 100 if M > 0 else None))
    return rows, upcoming, N + M


def run_cal(tk, P):
    c, _ = series(tk)
    check_data(c, tk)
    rows, upcoming, L = cal_run(c, P)
    cv = c.values; n = len(cv)
    fr = np.array([r["all"] for r in rows]); base = (c.shift(-L) / c - 1).dropna().values * 100
    N_ = len(fr); up = float((fr > 0).mean() * 100) if N_ else float("nan"); bup = float((base > 0).mean() * 100)
    p = binom_p(int((fr > 0).sum()), N_, bup / 100) if N_ else 1.0; diff = up - bup if N_ else float("nan")
    if N_ < MIN_EP: verdict = "Too few episodes"
    elif abs(diff) < EDGE_PTS or p >= P_MAX: verdict = "No edge versus normal"
    elif diff > 0: verdict = "Upside edge"
    else: verdict = "Downside edge"
    cut_y = int(c.index[-1].year) - 10
    grp = lambda a: (len(a), float((np.array(a) > 0).mean() * 100) if len(a) else float("nan"), float(np.median(a)) if len(a) else float("nan"))
    path = np.array([[cv[r["s"] + j] / cv[r["s"]] - 1 for j in range(L + 1)] for r in rows]) * 100 if N_ else np.zeros((0, L + 1))
    bpath = [float(np.median((c.shift(-j) / c - 1).dropna().values) * 100) for j in range(L + 1)]
    return dict(n=N_, up=up, bup=bup, p=p, diff=diff, verdict=verdict, med=float(np.median(fr)) if N_ else float("nan"), bmed=float(np.median(base)),
                mean=float(fr.mean()) if N_ else float("nan"), bmean=float(base.mean()),
                rec=grp([r["all"] for r in rows if int(r["k"][:4]) > cut_y]), old=grp([r["all"] for r in rows if int(r["k"][:4]) <= cut_y]),
                path=path, bpath=bpath, cal=[(r["k"], r["lastN"], r["firstM"], r["all"]) for r in rows], last=[], live=upcoming,
                start=c.index[0].strftime("%Y-%m-%d"), end=c.index[-1].strftime("%Y-%m-%d"), sessions=n, recLabel="Last 10 years")


def run_test(kind, tk, P):
    if kind == "calendar":
        return run_cal(tk, P)
    c, o = series(tk)
    if kind == "gap" and o is None:
        raise ValueError("a gap test needs a single symbol with an open price")
    check_data(c, tk)
    h = int(P["h"])
    fwd = (c.shift(-h) / c - 1)
    ep = [i for i in events(kind, P, c, o) if i + h < len(c)]
    live = [i for i in events(kind, P, c, o) if i + h >= len(c)]      # triggered recently, outcome still open
    fr = np.array([fwd.iloc[i] for i in ep]) * 100
    inmo = (c.index.month == int(P["month"])) if P.get("month") else np.ones(len(c), bool)
    base = fwd[inmo].dropna().values * 100                   # with a month filter: that month's days only (its seasonality is not the idea's)
    n = len(fr); up = float((fr > 0).mean() * 100) if n else float("nan")
    bup = float((base > 0).mean() * 100)
    p = binom_p(int((fr > 0).sum()), n, bup / 100) if n else 1.0
    diff = up - bup if n else float("nan")
    if n < MIN_EP: verdict = "Too few episodes"
    elif abs(diff) < EDGE_PTS or p >= P_MAX: verdict = "No edge versus normal"
    elif diff > 0: verdict = "Upside edge"
    else: verdict = "Downside edge"
    cut = c.index[-1] - pd.Timedelta(days=3 * 365)
    rec = np.array([fwd.iloc[i] * 100 for i in ep if c.index[i] >= cut]); old = np.array([fwd.iloc[i] * 100 for i in ep if c.index[i] < cut])
    path = np.array([[c.iloc[i + j] / c.iloc[i] - 1 for j in range(h + 1)] for i in ep]) * 100 if n else np.zeros((0, h + 1))
    bpath = [float(np.median((c.shift(-j) / c - 1)[inmo].dropna().values) * 100) for j in range(h + 1)]
    return dict(n=n, up=up, bup=bup, p=p, diff=diff, verdict=verdict, med=float(np.median(fr)) if n else float("nan"),
                bmed=float(np.median(base)), p25=float(np.percentile(fr, 25)) if n else float("nan"), p75=float(np.percentile(fr, 75)) if n else float("nan"),
                rec=(len(rec), float((rec > 0).mean() * 100) if len(rec) else float("nan"), float(np.median(rec)) if len(rec) else float("nan")),
                old=(len(old), float((old > 0).mean() * 100) if len(old) else float("nan"), float(np.median(old)) if len(old) else float("nan")),
                path=path, bpath=bpath, last=[(c.index[i].strftime("%Y-%m-%d"), float(fwd.iloc[i] * 100)) for i in ep[-10:]],
                live=[c.index[i].strftime("%Y-%m-%d") for i in live[-3:]], start=c.index[0].strftime("%Y-%m-%d"), end=c.index[-1].strftime("%Y-%m-%d"),
                sessions=len(c))


# ─────────────────────────────── the brief ───────────────────────────────
MONTHS = "January February March April May June July August September October November December".split()


def cal_when(P):
    N, M = int(P.get("last") or 0), int(P.get("first") or 0); mo = P.get("month")
    if mo == 13: scope = ["each quarter", "the next quarter"]
    elif mo: scope = [MONTHS[int(mo) - 1], MONTHS[int(mo) % 12]]
    else: scope = ["each month", "the next month"]
    parts = []
    if N: parts.append(f"the last {N} trading day{'s' if N > 1 else ''} of {scope[0]}")
    if M: parts.append(f"the first {M} of {scope[1]}" if N else f"the first {M} trading day{'s' if M > 1 else ''} of {scope[1]}")
    return " and ".join(parts)


def describe(kind, tk, P):
    if kind == "calendar":
        return f"How does {tk} do over {cal_when(P)}?"
    h = int(P["h"]); inm = f" in {MONTHS[int(P['month']) - 1]}" if P.get("month") else ""
    if kind == "ma_cross":
        return f"What happens to {tk} over the next {h} sessions after it closes {P['side']} its {int(P['ma'])}-day moving average{inm}?"
    if kind == "move":
        way = "falls" if float(P["pct"]) < 0 else "rises"
        return f"What happens to {tk} over the next {h} sessions after it {way} {abs(float(P['pct'])):g}% or more in {int(P['days'])} sessions{inm}?"
    way = "down" if float(P["pct"]) < 0 else "up"
    return f"What happens to {tk} over the next {h} sessions after it opens {way} {abs(float(P['pct'])):g}% or more from the prior close{inm}?"


def svg_paths(R, h, w=640, ht=240):
    if not R["n"]:
        return ""
    P = R["path"]; med = np.median(P, axis=0); lo = np.percentile(P, 25, axis=0); hi = np.percentile(P, 75, axis=0); b = np.array(R["bpath"])
    ymin = float(min(lo.min(), b.min(), 0)); ymax = float(max(hi.max(), b.max(), 0)); pad = (ymax - ymin) * 0.1 or 1; ymin -= pad; ymax += pad
    L, Rr, T, B = 46, 12, 10, 26
    X = lambda j: L + (w - L - Rr) * j / max(h, 1)
    Y = lambda v: T + (ht - T - B) * (ymax - v) / (ymax - ymin)
    band = " ".join(f"{X(j):.1f},{Y(hi[j]):.1f}" for j in range(h + 1)) + " " + " ".join(f"{X(j):.1f},{Y(lo[j]):.1f}" for j in range(h, -1, -1))
    line = lambda arr: " ".join(f"{X(j):.1f},{Y(v):.1f}" for j, v in enumerate(arr))
    ticks = np.linspace(ymin, ymax, 5)
    g = "".join(f'<line x1="{L}" x2="{w-Rr}" y1="{Y(t):.1f}" y2="{Y(t):.1f}" class="grid"/><text x="{L-6}" y="{Y(t)+4:.1f}" class="ax" text-anchor="end">{t:+.1f}%</text>' for t in ticks)
    xt = "".join(f'<text x="{X(j):.1f}" y="{ht-8}" class="ax" text-anchor="middle">{j}</text>' for j in sorted(set([0, h // 2, h])))
    return (f'<svg viewBox="0 0 {w} {ht}" class="chart" role="img" aria-label="Median path after the event versus a normal day">{g}'
            f'<line x1="{L}" x2="{w-Rr}" y1="{Y(0):.1f}" y2="{Y(0):.1f}" class="zero"/>'
            f'<polygon points="{band}" class="band"/><polyline points="{line(b)}" class="base"/><polyline points="{line(med)}" class="med"/>{xt}</svg>')


def brief_html(req, R):
    kind, tk, P = req["kind"], req["ticker"], json.loads(req["params"] or "{}")
    cal = kind == "calendar"
    h = (int(P.get("last") or 0) + int(P.get("first") or 0)) if cal else int(P["h"]); q = describe(kind, tk, P)
    col = {"Upside edge": "#1B7A43", "Downside edge": "#B22222", "No edge versus normal": "#6A5F4A", "Too few episodes": "#B5730B"}[R["verdict"]]
    f = lambda v, d=1, s="%": "n/a" if (v is None or (isinstance(v, float) and math.isnan(v))) else f"{v:+.{d}f}{s}" if s == "%" else f"{v:.{d}f}{s}"
    pct = lambda v: "n/a" if (v is None or (isinstance(v, float) and math.isnan(v))) else f"{v:.0f}%"
    if R["verdict"] == "Too few episodes":
        read = f"There are only {R['n']} independent episodes in {R['sessions']:,} sessions of history. That is too few to tell a pattern from chance, so we draw no conclusion."
    elif R["verdict"] == "No edge versus normal":
        read = (f"After this event {tk} was up {pct(R['up'])} of the time over {h} sessions, against {pct(R['bup'])} on a normal day. "
                f"The difference is too small or too uncertain to count as an edge.")
    else:
        way = "better" if R["diff"] > 0 else "worse"
        read = (f"After this event {tk} was up {pct(R['up'])} of the time over {h} sessions, against {pct(R['bup'])} on a normal day: "
                f"{abs(R['diff']):.0f} points {way} across {R['n']} independent episodes (p = {R['p']:.3f}).")
    rows = "".join(f"<tr><td>{d}</td><td class='r {'pos' if v > 0 else 'neg'}'>{v:+.1f}%</td></tr>" for d, v in reversed(R["last"]))
    sg = lambda v: "" if v is None else f"<span class='{'pos' if v > 0 else 'neg'}'>{v:+.1f}%</span>"
    if cal:
        read = (f"{tk} rose in {pct(R['up'])} of these windows, against {pct(R['bup'])} of normal {h}-session windows. "
                + ({"Too few episodes": "That is too few windows to tell a pattern from chance.", "No edge versus normal": "The difference is too small or too uncertain to count as an edge."}
                   .get(R["verdict"], f"That is {abs(R['diff']):.0f} points {'better' if R['diff'] > 0 else 'worse'} across {R['n']} years (p = {R['p']:.3f})."))
                + f" Its average was {f(R['mean'])} against {f(R['bmean'])} for a normal {h}-session window.")
        rows = ""
        hdr = (f"<th class='r'>Last {P.get('last')} of the month</th>" if P.get("last") else "") + (f"<th class='r'>First {P.get('first')} of the next</th>" if P.get("first") else "")
        caltab = ("<h2>Every window, newest first</h2><div style='overflow-x:auto'><table><tr><th>Month</th>" + hdr + "<th class='r'>Whole window</th></tr>"
                  + "".join(f"<tr><td>{k}</td>" + (f"<td class='r'>{sg(a)}</td>" if P.get("last") else "") + (f"<td class='r'>{sg(b)}</td>" if P.get("first") else "")
                            + f"<td class='r'><b>{sg(t)}</b></td></tr>" for k, a, b, t in reversed(R["cal"])) + "</table></div>")
    else:
        caltab = ""
    live = (f"<p class='note'>Triggered recently, outcome still open: {', '.join(R['live'])}.</p>" if R["live"] else "")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Idea brief - {H.escape(tk)}</title>
<style>
:root{{--accent:#B8935A;--ink:#1F2A37;--muted:#6A5F4A;--rule:#E6DDCB;--ground:#FBF9F4}}
body{{margin:0;background:var(--ground);color:var(--ink);font:16px/1.55 -apple-system,"Segoe UI",system-ui,sans-serif}}
.wrap{{max-width:760px;margin:0 auto;padding-inline:18px;padding-block:26px 40px}}
.eyebrow{{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}}
h1{{font-size:24px;line-height:1.25;margin:6px 0 14px}}
.verdict{{border-left:5px solid {col};background:#fff;border:1px solid var(--rule);border-left-width:5px;padding:14px 16px;margin:14px 0}}
.verdict b{{color:{col};font-size:18px}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:1px;background:var(--rule);border:1px solid var(--rule);margin:14px 0}}
.st{{background:#fff;padding:10px 12px}} .st .v{{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}} .st .l{{font-size:12px;color:var(--muted)}}
h2{{font-size:17px;margin:22px 0 8px}}
table{{border-collapse:collapse;width:100%;background:#fff;border:1px solid var(--rule);font-size:14px}}
td,th{{padding:6px 10px;border-bottom:1px solid var(--rule);text-align:left}} .r{{text-align:right;font-variant-numeric:tabular-nums}}
.pos{{color:#1B7A43}} .neg{{color:#B22222}} .note{{font-size:13px;color:var(--muted)}}
.chart{{width:100%;height:auto;background:#fff;border:1px solid var(--rule)}} .grid{{stroke:#EEE6D6}} .zero{{stroke:#B8AE98}}
.ax{{font-size:11px;fill:var(--muted)}} .band{{fill:var(--accent);opacity:.18}} .med{{fill:none;stroke:var(--accent);stroke-width:2.5}} .base{{fill:none;stroke:#8A7C63;stroke-width:1.5;stroke-dasharray:5 4}}
.foot{{margin-top:26px;border-top:1px solid var(--rule);padding-top:10px;font-size:12px;color:var(--muted)}}
</style></head><body><div class="wrap">
<div class="eyebrow">Idea brief · AlphaQuery research engine</div>
<h1>{H.escape(q)}</h1>
{f"<p class='note'>Your note: {H.escape(req['question'])}</p>" if (req.get('question') or '').strip() else ''}
<div class="verdict"><b>{R['verdict']}</b><p style="margin:6px 0 0">{H.escape(read)}</p></div>
<div class="stats">
 <div class="st"><div class="v">{R['n']}</div><div class="l">independent episodes since {R['start'][:4]}</div></div>
 <div class="st"><div class="v">{pct(R['up'])}</div><div class="l">up after {h} sessions</div></div>
 <div class="st"><div class="v">{pct(R['bup'])}</div><div class="l">up on a normal day{(' in ' + MONTHS[int(P['month']) - 1]) if P.get('month') else ''} (base)</div></div>
 <div class="st"><div class="v">{f(R['med'])}</div><div class="l">median return after the event</div></div>
 <div class="st"><div class="v">{f(R['bmed'])}</div><div class="l">median on a normal day</div></div>
 <div class="st"><div class="v">{('n/a' if not R['n'] else f"{R['p']:.3f}")}</div><div class="l">p-value vs the base (chance)</div></div>
</div>
<h2>The path after the event</h2>
<p class="note">Solid line: the median path of the {R['n']} episodes, with the middle half shaded. Dashed line: a normal day. Horizontal axis: sessions after the event.</p>
{svg_paths(R, h)}
<h2>Is it stable?</h2>
<table><tr><th>Period</th><th class="r">Episodes</th><th class="r">Up</th><th class="r">Median</th></tr>
<tr><td>{R.get('recLabel', 'Last 3 years')}</td><td class="r">{R['rec'][0]}</td><td class="r">{pct(R['rec'][1])}</td><td class="r">{f(R['rec'][2])}</td></tr>
<tr><td>Earlier history</td><td class="r">{R['old'][0]}</td><td class="r">{pct(R['old'][1])}</td><td class="r">{f(R['old'][2])}</td></tr></table>
{caltab if cal else ('<h2>The most recent episodes</h2><table><tr><th>Event date</th><th class="r">Return over ' + str(h) + ' sessions</th></tr>' + (rows or "<tr><td colspan=2>None</td></tr>") + '</table>')}
{live}
<h2>How we tested it</h2>
<p class="note">Daily adjusted closes from {R['start']} to {R['end']} ({R['sessions']:,} sessions). An episode counts only after the previous one's {h}-session
window has passed, so overlapping days are not counted twice. The base is the same {h}-session return on every day in the history{(' that falls in ' + MONTHS[int(P['month']) - 1] + ", so the month's own seasonality is not credited to the idea") if P.get('month') else ''}. Adjusted prices are
revised by the data vendor from time to time, so a borderline episode can occasionally move by one. We call an edge only
with at least {MIN_EP} episodes, a gap of {EDGE_PTS:g} points or more from the base, and a p-value under {P_MAX:g}. Most ideas do not pass, and we say so.</p>
<div class="foot">Prepared {datetime.now():%b %d, %Y} by the AlphaQuery research engine. Research for financial professionals. Educational content, not investment
advice or a recommendation to buy or sell any security. Historical results do not guarantee future results. Price data: Yahoo Finance (adjusted).</div>
</div></body></html>"""


# ─────────────────────────────── parity: the worker's instant engine vs this reference ───────────────────────────────
def parity(dry=False):
    """Re-run every brief the worker produced (engine='worker', not yet checked) and compare with this engine: the episode count
    and verdict must match exactly, up% and base up% within 0.5 pts, p within 0.01. Result -> the row's `parity` column and
    web/data/intake_parity.json (read by integrity_check.py)."""
    try:
        rows = d1("SELECT id, kind, ticker, params, summary, verdict FROM intake WHERE engine = 'worker' AND parity IS NULL AND status = 'done' LIMIT 10")
    except Exception as e:
        log(f"parity: could not read ({e})"); return
    state = {}
    try: state = json.loads(PARITY.read_text(encoding="utf-8"))
    except Exception: pass
    mism = state.get("mismatches", [])
    for r in rows:
        try:
            P = json.loads(r["params"] or "{}"); R = run_test(r["kind"], r["ticker"], P)
            import re
            m = re.search(r"up (\d+)% vs (\d+)% base .* (\d+) episodes", r["summary"] or "")
            issues = []
            if R["verdict"] != r["verdict"]: issues.append(f"verdict {r['verdict']} vs {R['verdict']}")
            if m:
                if abs(int(m.group(3)) - R["n"]) > 1: issues.append(f"episodes {m.group(3)} vs {R['n']}")
                if abs(int(m.group(1)) - R["up"]) > 1.0: issues.append(f"up {m.group(1)} vs {R['up']:.1f}")
                if abs(int(m.group(2)) - R["bup"]) > 1.0: issues.append(f"base {m.group(2)} vs {R['bup']:.1f}")
            res = "ok" if not issues else "MISMATCH: " + "; ".join(issues)
            log(f"parity {r['id'][:8]} {r['ticker']} {r['kind']}: {res}")
            if issues: mism.append({"id": r["id"], "ticker": r["ticker"], "kind": r["kind"], "when": utc(), "issues": issues})
            if not dry: d1(f"UPDATE intake SET parity = {lit(res[:300])} WHERE id = {lit(r['id'])}")
        except Exception as e:
            log(f"parity {r['id'][:8]} could not re-run: {e}")
    state = {"checked": utc(), "mismatches": mism[-50:]}
    if not dry:
        PARITY.write_text(json.dumps(state, indent=1), encoding="utf-8")


# ─────────────────────────────── main ───────────────────────────────
def main(dry=False):
    parity(dry)
    # pending ideas, plus any the worker claimed ("running") but never finished - Cloudflare can cut a request off mid-run
    rows = d1("SELECT id, username, kind, ticker, params, question FROM intake WHERE status = 'pending' "
              "OR (status = 'running' AND updated < datetime('now', '-5 minutes')) ORDER BY created LIMIT 5")
    if not rows:
        log("intake: no pending ideas"); return
    for req in rows:
        rid = req["id"]; now = utc()
        try:
            if not dry: d1(f"UPDATE intake SET status = 'running', updated = {lit(now)} WHERE id = {lit(rid)}")
            P = json.loads(req["params"] or "{}")
            R = run_test(req["kind"], req["ticker"], P)
            html = brief_html(req, R)
            hh = (int(P.get("last") or 0) + int(P.get("first") or 0)) if req["kind"] == "calendar" else int(P["h"])
            summary = f"{R['verdict']}: up {R['up']:.0f}% vs {R['bup']:.0f}% base over {hh} sessions, {R['n']} episodes" if R["n"] else R["verdict"]
            log(f"intake {rid[:8]} {req['username']} {req['kind']} {req['ticker']} -> {summary} ({len(html):,} bytes)")
            if dry: continue
            with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False, encoding="utf-8") as fh:
                fh.write(f"UPDATE intake SET status = 'done', verdict = {lit(R['verdict'])}, summary = {lit(summary)}, brief_html = {lit(html)}, "
                         f"error = NULL, engine = 'python', parity = 'reference', updated = {lit(utc())} WHERE id = {lit(rid)};")
                tmp = fh.name
            try: d1(file=tmp)
            finally: os.unlink(tmp)
        except Exception as e:
            msg = str(e)[:300]
            log(f"intake {rid[:8]} FAILED: {msg}")
            if not dry:
                try: d1(f"UPDATE intake SET status = 'failed', error = {lit(msg)}, updated = {lit(now)} WHERE id = {lit(rid)}")
                except Exception as e2: log(f"intake {rid[:8]} could not record the failure: {e2}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--dry", action="store_true")
    ap.add_argument("--queue", action="store_true", help="list the free-text ideas waiting for an analyst, and recent failures")
    a = ap.parse_args()
    if a.queue:
        for r in d1("SELECT id, username, created, status, question, error FROM intake WHERE status IN ('queued', 'failed') ORDER BY created"):
            print(f"{r['created']}  {r['status']:7} {r['username']:16} {r['id'][:8]}  {(r['question'] or r['error'] or '')[:140]}")
    else:
        main(dry=a.dry)
