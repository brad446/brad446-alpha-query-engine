"""
market_analog.py - "WHEN HAS THE MARKET LOOKED LIKE THIS BEFORE?"  (Brad, 2026-11-21, after M. McDonough's cross-asset
regime map: replicate the concept, with a window dial of 5 / 21 / 42 / 65 / 90 sessions, back to 1995.)

A HISTORY PROJECT, NOT A SIGNAL.  Nothing here ranks, sizes, or feeds the ledger or the desk.  The matcher only finds
the past stretches whose cross-asset move looked most like the latest one; the value is the EPISODE LIBRARY
(analog_episodes.json) that says, for each, what the market was pricing, what ended it and how the exit unfolded -
so we can theorise about the ways out of this one.  It is a deliberate exception to the post-COVID recency rule
because it is history, not evidence for a trade.

The method (all of it also runs in the browser, market_analog_map.js, so the dials are live):
  1. 14 CORE legs, daily, from 1995:  S&P 500, Nasdaq, Russell 2000, CHIPS vs the S&P (semiconductor index / S&P, the
     leadership leg, added 2026-11-22; its volatility needs a year of history, so scoring starts May 1995) | 2y, 10y, 3m yields | Baa and Aaa spreads over the
     10y | dollar index, dollar-yen | WTI, GSCI | VIX.   Gold, copper (2000+) and MOVE (2002+) are SHOWN, never scored,
     so every comparison uses the same legs.
  2. For a window W, each leg's move over W sessions (log return for prices, change for yields / spreads / vol) is
     divided by that leg's own trailing daily volatility x sqrt(W)  ->  a z-move.  Vol = std of daily changes over the
     trailing 756 sessions (min 252), known on the day - causal.
  3. Similarity of two windows = w x cosine(z_now, z_then)  +  (1 - w) x magnitude match (shorter vector / longer).
     Default w = 0.75 (direction 75%, size 25%).
  4. A candidate must END at least max(W, 63) sessions before the latest window ENDS, so it never overlaps today and
     has at least three months of "what happened next".  One match per library episode and none within max(W, 42)
     sessions of a better one - neighbouring days are the same event, not extra evidence.
  5. THE YARDSTICK (the null): the same search run from ~800 other reference dates.  "81%" means nothing until we know
     what an ordinary date's best match scores; that distribution is shipped per window and per blend.

Data: Yahoo (indices, dollar, VIX, futures) + FRED via curl (yields, Moody's spreads, pre-1996 yen, pre-2000 WTI).
FRED now serves only three years of the ICE high-yield OAS, so the credit legs are Moody's Baa / Aaa over the 10y.
Cached to web/data/analog_cache/; a failed download falls back to the cache.
Writes web/data/market_analog.js (levels + vols + episodes + null), web/data/market_analog.json (summary) and the standalone
page web/analog_map.html (dark; rendered in the browser by market_analog_map.js: the map, the matches, the story, the paths).
Run before regime_protocol.py (which links to the page).
"""
import json, io, sys, subprocess, warnings
from pathlib import Path
from datetime import datetime
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.stdout.reconfigure(encoding="ascii", errors="replace")
ROOT = Path(__file__).parent; WEB = ROOT / "web"; CACHE = WEB / "data" / "analog_cache"; CACHE.mkdir(parents=True, exist_ok=True)

START = "1995-01-01"                       # matching history starts here (data is pulled from 1990 for the vol estimate)
WINDOWS = [5, 21, 42, 65, 90]; BLENDS = [1.0, 0.75, 0.5]; W_DEF, B_DEF = 65, 0.75
VOL_N, VOL_MIN = 756, 252
MIN_AGE, MIN_GAP, TOP_N = 63, 42, 8
HORIZONS = [21, 63, 126, 252]
# key, label, group, kind ("r" = log return %, "d" = change), unit, scored
LEGS = [("spx", "S&P 500", "Equities", "r", "%", 1), ("ndq", "Nasdaq Comp", "Equities", "r", "%", 1), ("rut", "Russell 2000", "Equities", "r", "%", 1),
        ("soxr", "Chips vs S&P", "Equities", "r", "%", 1),      # LEADERSHIP (Brad 2026-11-22: "an AI reversal, NVDA thematic"): the broad legs cannot see one theme breaking
       
        ("y2", "2y yield", "Rates", "d", "bp", 1), ("y10", "10y yield", "Rates", "d", "bp", 1), ("y3m", "3m yield", "Rates", "d", "bp", 1),
        ("baa", "Baa spread", "Credit", "d", "bp", 1), ("aaa", "Aaa spread", "Credit", "d", "bp", 1),
        ("dxy", "Dollar index", "FX", "r", "%", 1), ("jpy", "Dollar-yen", "FX", "r", "%", 1),
        ("wti", "WTI crude", "Commodities", "r", "%", 1), ("gsci", "GSCI", "Commodities", "r", "%", 1),
        ("vix", "VIX", "Volatility", "d", "pt", 1),
        ("gold", "Gold", "Commodities", "r", "%", 0), ("cu", "Copper", "Commodities", "r", "%", 0), ("move", "MOVE", "Volatility", "d", "pt", 0)]
CORE = [l[0] for l in LEGS if l[5]]; KIND = {l[0]: l[3] for l in LEGS}

def fred(s):
    fp = CACHE / f"fred_{s}.csv"
    try:                                                    # curl, not urllib: FRED stalls Python's default TLS client from this machine
        raw = subprocess.run(["curl", "-s", "-m", "90", f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}"], capture_output=True, text=True, timeout=120).stdout
        if raw.count("\n") > 1000: fp.write_text(raw, encoding="utf-8")
        else: print(f"  FRED {s}: short reply - using cache")
    except Exception as e:
        print(f"  FRED {s}: download failed ({str(e)[:50]}) - using cache")
    d = pd.read_csv(io.StringIO(fp.read_text(encoding="utf-8"))); d.columns = ["d", s]
    return pd.to_numeric(d.assign(d=pd.to_datetime(d["d"])).set_index("d")[s], errors="coerce").dropna()

def yahoo(t):
    fp = CACHE / ("yf_" + "".join(c if c.isalnum() else "_" for c in t) + ".csv")
    try:
        import yfinance as yf
        d = yf.download(t, start="1990-01-01", progress=False, auto_adjust=True)
        c = d["Close"]; c = c.iloc[:, 0] if isinstance(c, pd.DataFrame) else c
        c = c.dropna()
        if len(c) > 1000: c.to_csv(fp, header=["v"])
        else: print(f"  Yahoo {t}: short reply - using cache")
    except Exception as e:
        print(f"  Yahoo {t}: download failed ({str(e)[:50]}) - using cache")
    s = pd.read_csv(fp, index_col=0, parse_dates=True)["v"]; s.index = pd.to_datetime(s.index).tz_localize(None).normalize()
    return s[~s.index.duplicated()].dropna()

def splice(old, new):                                       # old history up to new's first date, scaled to meet it; then new
    j = new.index[0]; a = old[:j]
    if len(a) and a.index[-1] == j: a = a.iloc[:-1]
    k = old.reindex([j], method="ffill").iloc[0]
    return pd.concat([a * (float(new.iloc[0]) / float(k)) if np.isfinite(k) and k > 0 else a, new])

def extend(main, tail):                                    # main is the record; tail only adds the sessions after main ends, scaled to meet it
    j = main.index[-1]; t = tail[tail.index > j]; k = tail.reindex([j], method="ffill").iloc[0]
    return pd.concat([main, t * (float(main.iloc[-1]) / float(k))]) if len(t) and np.isfinite(k) and k > 0 else main

print("market analog: pulling data ...")
_spx = yahoo("^GSPC"); _sox = yahoo("^SOX")           # PHLX semiconductor index, from 1994-05-04 (checked 2026-11-22: no gaps, no bad prints)
raw = {"soxr": (_sox / _spx.reindex(_sox.index)).dropna() * 1000, "spx": _spx, "ndq": yahoo("^IXIC"), "rut": yahoo("^RUT"), "dxy": yahoo("DX-Y.NYB"), "gsci": yahoo("^SPGSCI"), "vix": yahoo("^VIX"),
       "y2": fred("DGS2") * 100, "y10": fred("DGS10") * 100, "y3m": fred("DGS3MO") * 100, "baa": fred("BAA10Y") * 100, "aaa": fred("AAA10Y") * 100,
       # yen: FRED's H.10 rate is the record (Yahoo JPY=X has bad prints, e.g. +17.7% on 2008-12-08); Yahoo only carries the last few days FRED lags
       "jpy": extend(fred("DEXJPUS"), yahoo("JPY=X")),
       # WTI: FRED spot before the futures history starts.  Floored at $5: the April 2020 negative print has no log return.
       "wti": splice(fred("DCOILWTICO").clip(lower=5), yahoo("CL=F").clip(lower=5)),
       "gold": yahoo("GC=F"), "cu": yahoo("HG=F"), "move": yahoo("^MOVE")}
cal = raw["spx"].index                                      # the S&P's trading days are the calendar
df = pd.DataFrame({k: v.reindex(cal.union(v.index)).ffill(limit=10).reindex(cal) for k, v in raw.items()})
last_ok = min(raw[k].index[-1] for k in CORE)               # never carry a stale core leg into the latest window
df = df[:last_ok]
bad = [k for k in CORE if df[k][START:].isna().any()]
if bad: print(f"  WARNING core legs with gaps after {START}: {bad}")
stale = {k: raw[k].index[-1].strftime("%Y-%m-%d") for k in CORE}

def chg(s, k, n=1): return (np.log(s).diff(n) * 100) if KIND[k] == "r" else s.diff(n)
vol = pd.DataFrame({k: chg(df[k], k).rolling(VOL_N, min_periods=VOL_MIN).std() for k in CORE})
i0 = int(np.searchsorted(df.index, pd.Timestamp(START)))    # first session of the matching history
D = df.iloc[i0:]; V = vol.iloc[i0:]; N = len(D); dates = D.index
L = df[CORE].to_numpy(float); VV = vol[CORE].to_numpy(float)
LOGL = np.where(np.array([KIND[k] == "r" for k in CORE]), np.log(L) * 100, L)   # so every leg's move is a plain difference

def zmat(W):
    """z-moves for every window END in the matching history (rows aligned to D); rows before i0+W are NaN."""
    Z = np.full((N, len(CORE)), np.nan)
    Z[W:] = (LOGL[i0 + W:] - LOGL[i0:len(L) - W]) / (VV[i0 + W:] * np.sqrt(W))     # a window must START inside the matching history
    return Z

def scores(Z, zr, w):
    nz = np.sqrt((Z ** 2).sum(1)); nr = np.sqrt((zr ** 2).sum())
    cos = (Z @ zr) / (nz * nr); mag = np.minimum(nz, nr) / np.maximum(nz, nr)
    return w * cos + (1 - w) * mag

# ---- the episode library ----
EP = json.loads((ROOT / "analog_episodes.json").read_text(encoding="utf-8"))
eps = sorted(EP["episodes"], key=lambda e: e["start"])
ep_start = np.array([np.datetime64(e["start"]) for e in eps]); ep_end = np.array([np.datetime64(e["end"]) if e.get("end") else np.datetime64("2100-01-01") for e in eps])
dnp = dates.to_numpy().astype("datetime64[D]")
ep_of = np.full(N, -1)
for j in range(len(eps)): ep_of[(dnp >= ep_start[j]) & (dnp <= ep_end[j])] = j

def pick(sc, W, ref, n=TOP_N):
    """Greedy: best score first; skip anything overlapping the reference, inside a better match's gap, or in an episode already taken."""
    ok = np.isfinite(sc); ok[max(0, ref - max(W, MIN_AGE) + 1):] = False
    order = np.argsort(-np.where(ok, sc, -9)); out = []; used = set(); gap = max(W, MIN_GAP)
    for t in order:
        if not ok[t] or len(out) >= n: break
        if any(abs(t - u) < gap for u, _ in out): continue
        e = ep_of[t]
        if e >= 0 and e in used: continue
        used.add(e) if e >= 0 else None; out.append((int(t), float(sc[t])))
    return out

# ---- the yardstick: the best match from ~800 other reference dates, per window and blend ----
null = {}; top = {}
for W in WINDOWS:
    Z = zmat(W); refs = np.arange(max(W, 252) + MIN_AGE, N - 1, 10)
    for w in BLENDS:
        best = []
        for r in refs:
            if not np.isfinite(Z[r]).all(): continue
            sc = scores(Z, Z[r], w); sc[max(0, r - max(W, MIN_AGE) + 1):] = np.nan       # same rule as today: only the past, no overlap
            if np.isfinite(sc).sum() > 250: best.append(np.nanmax(sc))
        q = np.percentile(best, [10, 25, 50, 75, 90])
        sc = scores(Z, Z[-1], w); m = pick(sc, W, N - 1)
        pct = float((np.array(best) < m[0][1]).mean() * 100) if m else None
        null[f"{W}|{w:g}"] = {"n": len(best), "q": [round(float(x), 3) for x in q], "pct": None if pct is None else round(pct)}
        top[f"{W}|{w:g}"] = [{"i": t, "d": dates[t].strftime("%Y-%m-%d"), "s": round(s, 3), "ep": (eps[ep_of[t]]["id"] if ep_of[t] >= 0 else None)} for t, s in m]

# ---- ship levels + vols so the browser can turn the dials ----
def arr(s, nd): return [None if not np.isfinite(v) else round(float(v), nd) for v in s]
levels = {k: arr(D[k], 2 if k in ("y2", "y10", "y3m", "baa", "aaa", "vix", "move") else 3) for k in [l[0] for l in LEGS]}
payload = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "asof": dates[-1].strftime("%Y-%m-%d"), "start": START,
           "dates": [t.strftime("%Y-%m-%d") for t in dates], "legs": [list(l) for l in LEGS], "core": CORE,
           "lv": levels, "vol": {k: arr(V[k], 4) for k in CORE},
           "windows": WINDOWS, "blends": BLENDS, "w_def": W_DEF, "b_def": B_DEF, "min_age": MIN_AGE, "min_gap": MIN_GAP, "top_n": TOP_N, "horizons": HORIZONS,
           "episodes": eps, "exit_types": EP["exit_types"], "null": null, "check": top, "stale": stale}
(WEB / "market_analog_map.js").write_bytes((ROOT / "market_analog_map.js").read_bytes())   # web/ is git-ignored: the page script's source lives in the repo root
(WEB / "data" / "market_analog.js").write_text("window.MKT_ANALOG=" + json.dumps(payload, separators=(",", ":")) + ";", encoding="utf-8")

# ---- summary json + console ----
def fwd(t, k, h):
    if t + h >= N: return None
    a, b = D[k].iloc[t], D[k].iloc[t + h]
    return round(float((b / a - 1) * 100), 1) if KIND[k] == "r" else round(float(b - a))
key = f"{W_DEF}|{B_DEF:g}"; summ = []
for m in top[key]:
    e = next((x for x in eps if x["id"] == m["ep"]), None)
    summ.append({**m, "episode": e["name"] if e else None, "exit_type": e["exit_type"] if e else None, "fwd_spx": {str(h): fwd(m["i"], "spx", h) for h in HORIZONS}})
(WEB / "data" / "market_analog.json").write_text(json.dumps({"generated": payload["generated"], "asof": payload["asof"], "window": W_DEF, "blend": B_DEF,
    "null": null[key], "matches": summ, "n_episodes": len(eps), "n_draft": sum(1 for e in eps if e.get("status") != "reviewed")}, separators=(",", ":")), encoding="utf-8")
print(f"market analog: {N} sessions {START} -> {payload['asof']} | {len(eps)} episodes ({sum(1 for e in eps if e.get('status') != 'reviewed')} still draft) | unmapped sessions {int((ep_of < 0).sum())}")
for W in WINDOWS:
    k = f"{W}|{B_DEF:g}"; m = top[k]; q = null[k]["q"]
    print(f"  W{W:>2}: best {m[0]['d']} {m[0]['s']*100:.0f}% ({m[0]['ep']}) | an ordinary date's best match: median {q[2]*100:.0f}%, 10-90% {q[0]*100:.0f}-{q[4]*100:.0f}% | today beats {null[k]['pct']}% of dates")
print(f"  top at W{W_DEF}: " + " | ".join(f"{m['d']} {m['s']*100:.0f}% {m['episode'] or 'no story yet'}" for m in summ[:5]))

# ---- the standalone page (Brad 2026-11-21: "a standalone tab that has some of the interactiveness and design like the screenshot") ----
try:
    sys.path.insert(0, str(ROOT))
    from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
except Exception as e:
    print(f"  page chrome unavailable ({str(e)[:60]}) - writing the page without the site menu")
    _build_research_nav_html = lambda *a, **k: ""; _aq_chrome_header = lambda *a, **k: ""; _aq_chrome_footer = lambda *a, **k: ""; _fmt_stamp = lambda: datetime.now().strftime("%b %d, %Y")
v = datetime.now().strftime("%Y%m%d%H%M")
page = ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Analog Map - Alpha Query</title></head><body>"
        + _aq_chrome_header("Analog Map", f"When has the market looked like this before? A history project, not a signal - {_fmt_stamp()}")
        + _build_research_nav_html("TESTING", "🗺 Analog Map")
        + f"<div id='amap'></div><script src='market_analog_map.js?v={v}'></script><script>window.addEventListener('load',()=>analogMapInit());</script>"
        + _aq_chrome_footer(f"Analog Map - {_fmt_stamp()} - data through {payload['asof']} - display only") + "</body></html>")
(WEB / "analog_map.html").write_text(page, encoding="utf-8")
print(f"Saved: {WEB / 'analog_map.html'}")

# ---- the CLIENT site (Brad 2026-11-23: "create our own standalone site to deliver to clients ... just want an address I can forward to people") ----
# web_analog/ = the Analog Map ALONE: no research menu, no link back to the research site, nothing from the desk. Its own Cloudflare Pages
# project (aq-analog-map), no login - anyone with the address can open it - and noindex so search engines leave it alone.
# The disclosure below is a DRAFT: it has not been signed off by the CCO.
CL = ROOT / "web_analog"; (CL / "data").mkdir(parents=True, exist_ok=True)
(CL / "market_analog_map.js").write_bytes((ROOT / "market_analog_map.js").read_bytes())
(CL / "data" / "market_analog.js").write_bytes((WEB / "data" / "market_analog.js").read_bytes())
DISCLOSURE = ("For informational and educational purposes only. This page is not investment advice, a recommendation, or an offer to buy or sell any security, "
              "and it does not take account of any person's objectives or circumstances. Historical analogues describe what followed similar market conditions "
              "in the past; they are not forecasts, the number of comparable episodes is small, and past performance does not indicate future results. "
              "Data comes from public sources believed to be reliable but is not guaranteed and may be revised. Episode narratives are drafts under review.")
client = ("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
          "<meta name='robots' content='noindex,nofollow'><title>Analog Map - Alpha Query</title>"
          "<style>html,body{margin:0;background:#0A0F1E}.aqh{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:6px 16px;padding:14px 26px;border-bottom:1px solid #22304F;"
          "font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif}.aqh b{color:#fff;font-size:15px;letter-spacing:.14em}.aqh span{color:#8FA0BF;font-size:12px}"
          ".aqf{padding:4px 26px 34px;color:#8FA0BF;font:11.5px/1.6 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;max-width:1100px}@media(max-width:600px){.aqh,.aqf{padding-left:16px;padding-right:16px}}</style></head><body>"
          f"<div class='aqh'><b>ALPHA QUERY</b><span>Analog Map &middot; data through {payload['asof']} &middot; updated {datetime.now().strftime('%b %d, %Y')}</span></div>"
          f"<div id='amap'></div><div class='aqf'>{DISCLOSURE} &copy; {datetime.now().year} Alpha Query.</div>"
          f"<script>window.AMAP_CLIENT=true;</script><script src='market_analog_map.js?v={v}'></script><script>window.addEventListener('load',()=>analogMapInit());</script></body></html>")
(CL / "index.html").write_text(client, encoding="utf-8")
(CL / "404.html").write_text("<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='robots' content='noindex,nofollow'><title>Not found</title></head>"
                             "<body style='margin:0;background:#0A0F1E;color:#8FA0BF;font:14px -apple-system,Segoe UI,Roboto,Arial,sans-serif;padding:40px'>Nothing here. <a style='color:#4FD1E8' href='/'>Open the Analog Map</a></body></html>", encoding="utf-8")   # without this, Pages serves the map for ANY path
print(f"Saved: {CL / 'index.html'} (client site bundle: index.html + market_analog_map.js + data/market_analog.js)")
