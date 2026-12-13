"""
Pairs / Spread Lab — MA readings on relative-value ratios
=========================================================
For a curated set of tradeable pairs across ETFs, single stocks and commodities,
build the RATIO R = A/B and run the MA-Stretch machinery on the spread:
  • distance of R from its 21 / 65 / 200-day MAs, Z-scored vs 3-yr history
  • a composite spread-Z (how stretched the pair is right now)
  • forward-return spaghetti of the ratio after it hits a stretch extreme
  • a fresh-cross screener (which ratios just crossed their 21d MA)
Data: yfinance daily adjusted close (auto-refreshes with the nightly build).
Outputs: web/pairs.html
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import plotly.io as pio

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"        # indigo — the spread/trading-ideas accent
MAS = [21, 65, 200]
ZLOOK = 756               # ~3y for the Z-score
FSP_DAYS, FSP_STRAND = 30, 12
# Fetch-integrity floor — a partial yfinance pull must NOT overwrite the good build.
# Normal: ~243 universe tickers, 80 pairs, ~2170 dates. Floors sit well below normal
# but far above a degraded run (which dropped to ~13 pairs / a 487 KB page).
MIN_UNIVERSE, MIN_PAIRS, MIN_DATES = 200, 60, 1500

# ── pair universe: (A, B, label, group) — R = A/B ────────────────────────────
# Loaded from pairs.csv if that file exists (edit it to import your own list);
# otherwise this built-in default is used. CSV format, one pair per line:
#   A,B,label,group     (label and group optional; '#' lines and blanks ignored)
DEFAULT_PAIRS = [
 ("IWM","SPY","Small caps vs Large caps","ETF / Style / Sector"),
 ("SMH","QQQ","Semis vs Nasdaq","ETF / Style / Sector"),
 ("XLK","XLF","Tech vs Financials","ETF / Style / Sector"),
 ("XLE","XLF","Energy vs Financials","ETF / Style / Sector"),
 ("XLY","XLP","Discretionary vs Staples (risk appetite)","ETF / Style / Sector"),
 ("EEM","SPY","Emerging vs US","ETF / Style / Sector"),
 ("EFA","SPY","Intl developed vs US","ETF / Style / Sector"),
 ("HYG","LQD","High-yield vs IG credit","ETF / Style / Sector"),
 ("RSP","SPY","Equal-weight vs Cap-weight","ETF / Style / Sector"),
 ("SPMO","SPYV","Momentum vs Value","ETF / Style / Sector"),
 ("MDY","SPY","Mid caps vs Large caps","ETF / Style / Sector"),
 ("KO","PEP","Coca-Cola vs PepsiCo","Single stocks"),
 ("V","MA","Visa vs Mastercard","Single stocks"),
 ("HD","LOW","Home Depot vs Lowe's","Single stocks"),
 ("XOM","CVX","Exxon vs Chevron","Single stocks"),
 ("JPM","BAC","JPMorgan vs Bank of America","Single stocks"),
 ("GOOGL","META","Alphabet vs Meta","Single stocks"),
 ("NVDA","AMD","Nvidia vs AMD","Single stocks"),
 ("GLD","SLV","Gold vs Silver (gold/silver ratio)","Commodities"),
 ("GLD","GDX","Gold vs Gold miners","Commodities"),
 ("USO","UNG","Oil vs Natural gas","Commodities"),
 ("CPER","GLD","Copper vs Gold (growth signal)","Commodities"),
 ("DBC","SPY","Commodities vs Stocks","Commodities"),
 ("GLD","TLT","Gold vs Long bonds","Commodities"),
 ("SPY","GLD","Stocks vs Gold (risk on/off)","Cross-asset"),
 ("SPY","TLT","Stocks vs Bonds","Cross-asset"),
 ("TLT","HYG","Duration vs Credit","Cross-asset"),
]

PAIRS_FILE = Path(__file__).parent / "pairs.csv"
_HEADER_TOKENS = {"a", "b", "symbol1", "symbol2", "long", "short", "numerator", "denominator", "leg1", "leg2"}

def load_pairs():
    """Read the pair universe from pairs.csv if present (columns: A,B[,label[,group]];
    '#' comments and blank lines ignored; an optional header row is skipped),
    else fall back to DEFAULT_PAIRS."""
    if not PAIRS_FILE.exists():
        print("pairs.csv not found — using built-in default list")
        return DEFAULT_PAIRS
    out, seen = [], set()
    for ln in PAIRS_FILE.read_text(encoding="utf-8-sig").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = [p.strip() for p in ln.split(",")]
        if len(parts) < 2 or not parts[0] or not parts[1]:
            continue
        a, b = parts[0].upper(), parts[1].upper()
        if a.lower() in _HEADER_TOKENS:          # skip a header row
            continue
        if (a, b) in seen:                        # de-dup
            continue
        seen.add((a, b))
        label = parts[2] if len(parts) > 2 and parts[2] else f"{a} vs {b}"
        group = parts[3] if len(parts) > 3 and parts[3] else "Imported"
        out.append((a, b, label, group))
    if not out:
        print("pairs.csv had no valid rows — using built-in default list")
        return DEFAULT_PAIRS
    print(f"Loaded {len(out)} pairs from {PAIRS_FILE.name}")
    return out

PAIRS = load_pairs()

# ── UNIVERSE for the client-side "Custom Pair" builder ───────────────────────
# Daily adjusted closes for these are exported to web/data/pair_universe.json so
# the browser can form ANY A/B ratio among them instantly (offline). Anything not
# here is fetched live via the worker's /__px Yahoo proxy. Curated to liquid US
# names + the major ETFs; the existing pair legs are unioned in automatically.
UNIVERSE = [
 # mega/large-cap stocks by sector
 "AAPL","MSFT","NVDA","GOOGL","GOOG","META","AMZN","AVGO","ORCL","CRM","ADBE","AMD","CSCO","ACN","INTC","TXN","QCOM","IBM","NOW","INTU","AMAT","MU","LRCX","ADI","PANW","SNPS","CDNS","KLAC","ANET","MRVL","SMCI","PLTR",
 "NFLX","DIS","CMCSA","T","VZ","TMUS",
 "HD","LOW","NKE","MCD","SBUX","BKNG","TJX","LULU","ORLY","CMG","MAR","TSLA","ABNB","UBER",
 "PG","KO","PEP","COST","WMT","PM","MO","MDLZ","CL","TGT","KMB",
 "LLY","UNH","JNJ","ABBV","MRK","TMO","ABT","PFE","DHR","AMGN","ISRG","BMY","GILD","CVS","MDT","VRTX","REGN",
 "BRK-B","JPM","V","MA","BAC","WFC","GS","MS","AXP","C","SCHW","BLK","SPGI","CB","PGR","MMC","COIN","PYPL",
 "CAT","GE","HON","UNP","BA","RTX","DE","LMT","UPS","ETN","EMR","FDX","NSC","CSX","GD","MMM",
 "XOM","CVX","COP","SLB","EOG","MPC","PSX","OXY","WMB",
 "LIN","SHW","FCX","NEM","APD","ECL","DOW","NUE",
 "NEE","DUK","SO","D","AEP",
 "PLD","AMT","EQIX","SPG","O",
 # ETFs — broad, sector, industry, factor/style, international, bonds, commodity
 "SPY","QQQ","IWM","DIA","RSP","QQQE","MDY","VOO","VTI",
 "XLK","XLF","XLE","XLV","XLY","XLP","XLI","XLB","XLU","XLRE","XLC",
 "SMH","SOXX","XBI","IBB","KRE","KBE","ITB","XHB","XOP","OIH","TAN","XME","JETS",
 "MTUM","VLUE","QUAL","USMV","SPMO","SPHB","SPLV","SPYV","SPYG","IWF","IWD","IWN","IWO","IJR","IJH",
 "EEM","EFA","VEA","VWO","FXI","MCHI","EWJ","EWZ","INDA","EWG","EWU","EZU",
 "TLT","IEF","SHY","LQD","HYG","AGG","BND","TIP","EMB","MBB",
 "GLD","SLV","GDX","GDXJ","USO","UNG","DBC","CPER","URA","LIT","COPX","PPLT",
 # volatility & rates — for vol-regime / correlation / dispersion conditioning (Yahoo has daily history for these)
 "^VIX","^VVIX","^VXN","^OVX","^GVZ","^MOVE","^SKEW","^TNX",
 "VXX","VIXY","VIXM","VXZ","UVXY","SVXY","UVIX","SVIX",
]

def pid(a, b): return f"{a}_{b}"
def leg_tickers(x): return [t.strip() for t in x.split("+") if t.strip()]   # a leg may be a basket "A+B+C"
def legdisp(x):
    ts = leg_tickers(x)
    return x if len(ts) <= 1 else f"Σ{len(ts)}"      # compact tag for a basket leg

# ── data ─────────────────────────────────────────────────────────────────────
print("Fetching pair legs...")
syms = sorted({t for a, b, *_ in PAIRS for leg in (a, b) for t in leg_tickers(leg)})
try:                                                    # don't send synthetic baskets to Yahoo — injected below
    import synthetic_symbols as _ss0
    syms = [s for s in syms if not _ss0.is_synth(s)]
except Exception:
    pass
raw = yf.download(syms, start="2010-01-01", progress=False, auto_adjust=True)["Close"]
if isinstance(raw, pd.Series):
    raw = raw.to_frame()
# merge a fresh recent tail so the latest bar isn't dropped
recent = yf.download(syms, period="3mo", progress=False, auto_adjust=True)["Close"]
if isinstance(recent, pd.Series):
    recent = recent.to_frame()
px = raw.combine_first(recent)

# ── UNIVERSE extras: download any universe tickers not already among the pair
# legs (kept separate so a big fetch can never regress the curated pairs) ──────
_extra = sorted(set(UNIVERSE) - set(syms))
if _extra:
    print(f"Fetching {len(_extra)} universe extras...")
    try:
        _ex = yf.download(_extra, start="2010-01-01", progress=False, auto_adjust=True)["Close"]
        if isinstance(_ex, pd.Series): _ex = _ex.to_frame()
        _exr = yf.download(_extra, period="3mo", progress=False, auto_adjust=True)["Close"]
        if isinstance(_exr, pd.Series): _exr = _exr.to_frame()
        _ex = _ex.combine_first(_exr)
        px = pd.concat([px, _ex[[c for c in _ex.columns if c not in px.columns]]], axis=1)
    except Exception as _e:
        print("universe extras fetch failed:", _e)

# ── synthetic baskets (equal-weight indices etc.) — behave like a real ticker ──
try:
    import synthetic_symbols as _ss
    for _sy in _ss.SYNTHETIC:
        px[_sy] = _ss.close_series(_sy).reindex(px.index)
    print(f"Injected synthetic symbols: {', '.join(_ss.SYNTHETIC)}")
except Exception as _e:
    print("synthetic inject failed:", _e)

# anchor "as of" to the last equity session (SPY), not weekend crypto bars
asof = (px["SPY"].dropna().index[-1] if "SPY" in px.columns else px.dropna(how="all").index[-1])

def leg_series(leg):
    """Price series for a leg — a single ticker, or the price-sum of a basket 'A+B+C'."""
    ts = leg_tickers(leg)
    cols = [px[t] for t in ts if t in px.columns]
    if len(cols) != len(ts):        # a constituent is missing → drop the pair
        return None
    if len(cols) == 1:
        return cols[0].dropna()
    df = pd.concat(cols, axis=1).dropna()   # require every leg present on a date
    return df.sum(axis=1) if len(df) else None

def ratio(a, b):
    sa, sb = leg_series(a), leg_series(b)
    if sa is None or sb is None:
        return None
    df = pd.concat([sa, sb], axis=1).dropna()
    if len(df) <= 260:
        return None
    return df.iloc[:, 0] / df.iloc[:, 1]

# ── shared weekly axis (from SPY) for the history charter ────────────────────
_base = px["SPY"].dropna()
SHARED_W = _base.resample("W-FRI").last().index[-286:]
WEEKS = [d.strftime("%Y-%m-%d") for d in SHARED_W]

# ── daily master axis + per-pair ratio closes for the client-side Threshold Lab ─
DIDX = px["SPY"].dropna().index
DIDX = DIDX[DIDX >= pd.Timestamp("2018-01-01")]
DATES = [d.strftime("%Y-%m-%d") for d in DIDX]

# ── UNIVERSE close matrix for the client-side Custom Pair builder ─────────────
# One shared DATES axis; per-ticker adjusted closes (null where missing), rounded.
# Same adjusted-close basis as the worker's /__px live fallback, so an in-universe
# ratio and a live-fetched one line up.
_uni_px = {}
for _t in sorted(set(UNIVERSE) | set(px.columns)):
    if _t not in px.columns:
        continue
    _s = px[_t].reindex(DIDX)
    _arr = [None if pd.isna(_v) else round(float(_v), 4) for _v in _s.values]
    if sum(1 for _v in _arr if _v is not None) >= 300:   # need enough history to study
        _uni_px[_t] = _arr
# --- fetch-integrity guard: bail BEFORE overwriting good files if the pull looks partial ---
if len(_uni_px) < MIN_UNIVERSE or len(DATES) < MIN_DATES:
    raise SystemExit(
        f"ABORT: universe fetch looks partial — {len(_uni_px)} tickers / {len(DATES)} dates "
        f"(need >= {MIN_UNIVERSE} / {MIN_DATES}). Keeping the last good pair_universe.json & "
        f"pairs.html untouched so the deploy re-ships them. Re-run when Yahoo is healthy.")
(WEB / "data").mkdir(exist_ok=True)
(WEB / "data" / "pair_universe.json").write_text(
    json.dumps({"dates": DATES, "px": _uni_px, "asof": asof.strftime("%Y-%m-%d")}, separators=(",", ":")),
    encoding="utf-8")
print(f"Saved: data/pair_universe.json ({len(_uni_px)} tickers x {len(DATES)} days)")

RC = {}   # key -> daily ratio closes aligned to DATES (null where missing), 5 sig-figs

def dpct(v): return f"{v*100:+.1f}%" if v is not None else "—"
def zf(v):   return f"{v:+.1f}" if v is not None else "—"

def metrics(r):
    out = {"last": float(r.iloc[-1])}; zs = []
    for m in MAS:
        if len(r) < m + 2:
            out[f"d{m}"] = None; out[f"z{m}"] = None; continue
        dist = (r / r.rolling(m).mean() - 1)
        cur = float(dist.iloc[-1]); out[f"d{m}"] = cur
        win = dist.dropna().tail(ZLOOK)
        out[f"z{m}"] = float((cur - win.mean()) / win.std()) if (len(win) >= 252 and win.std() > 0) else None
        if out[f"z{m}"] is not None: zs.append(out[f"z{m}"])
    out["zc"] = float(np.mean(zs)) if zs else None
    return out

def wk_hist(r):
    out = {}
    for m in MAS:
        dist = (r / r.rolling(m).mean() - 1) * 100
        w = dist.resample("W-FRI").last().reindex(SHARED_W)
        out[f"d{m}"] = [None if pd.isna(v) else round(float(v), 1) for v in w.values]
    return out

def fwd_spag(r):
    cv = r.values; N = len(cv); out = {}
    for m in MAS:
        dist = (r / r.rolling(m).mean() - 1).values
        dv = dist[m-1:]; pos = np.arange(m-1, N)
        if len(dv) < 260:
            continue
        p10, p90 = np.percentile(dv, 10), np.percentile(dv, 90)
        rec = {}
        for side, mask in (("lo", dv <= p10), ("hi", dv >= p90)):
            sel = pos[mask]; sel = sel[sel < N - 1 - FSP_DAYS]
            if len(sel) == 0:
                rec[side] = None; continue
            paths = np.array([[cv[i+k]/cv[i]-1 for k in range(FSP_DAYS+1)] for i in sel]) * 100
            take = paths if len(sel) <= FSP_STRAND else paths[np.linspace(0, len(sel)-1, FSP_STRAND).astype(int)]
            rec[side] = dict(n=int(len(sel)),
                med=np.round(np.median(paths, axis=0), 1).tolist(),
                p25=np.round(np.percentile(paths, 25, axis=0), 1).tolist(),
                p75=np.round(np.percentile(paths, 75, axis=0), 1).tolist(),
                strands=[np.round(p, 1).tolist() for p in take])
        out[str(m)] = rec
    return out

def fresh_cross(r):
    d21 = (r / r.rolling(21).mean()  - 1).values
    d65 = (r / r.rolling(65).mean()  - 1).values
    d200 = (r / r.rolling(200).mean() - 1).values
    N = len(r)
    for since, i in ((1, N-1), (2, N-2)):
        if i < 1: continue
        a, b = d21[i], d21[i-1]
        if np.isnan(a) or np.isnan(b): continue
        up = b < 0 and a >= 0; dn = b > 0 and a <= 0
        if up or dn:
            dr = "up" if up else "dn"
            longs = [d65[i], d200[i]]
            aligned = (not any(np.isnan(x) for x in longs)) and (all(x > 0 for x in longs) if dr == "up" else all(x < 0 for x in longs))
            return dict(since=since, dir=dr, aligned=bool(aligned), d21=round(float(a)*100, 1))
    return None

# ── build per-pair data ──────────────────────────────────────────────────────
ROWS, PH, PS, FRESH = [], {}, {}, []
for a, b, label, group in PAIRS:
    r = ratio(a, b)
    if r is None:
        print(f"  skip {a}/{b} (missing data)"); continue
    key = pid(a, b); disp = f"{legdisp(a)}/{legdisp(b)}"
    mm = metrics(r)
    ROWS.append(dict(a=a, b=b, key=key, disp=disp, label=label, group=group, **mm))
    PH[key] = wk_hist(r)
    PS[key] = fwd_spag(r)
    RC[key] = [None if pd.isna(v) else float(f"{v:.5g}") for v in r.reindex(DIDX).values]
    fc = fresh_cross(r)
    if fc:
        FRESH.append(dict(key=key, a=a, b=b, disp=disp, label=label, **fc))

ROWS_Z = [x for x in ROWS if x["zc"] is not None]
ROWS_Z.sort(key=lambda x: -abs(x["zc"]))       # most-stretched first
FRESH.sort(key=lambda r: (not r["aligned"], r["dir"] != "up", r["since"]))
print(f"Pairs: {len(ROWS)} built | {len(FRESH)} fresh ratio-crosses | asof {asof.date()}")

# ── durable screener export for the AQI Radar (most-stretched pairs) ──────────
_scr = []
for x in ROWS_Z:
    zc = x["zc"]
    if zc is None or abs(zc) < 1.0:
        continue
    if zc <= -1: _v, _d = "cheap - buy ratio (long A/short B)", "buy"
    else:        _v, _d = "rich - fade ratio (short A/long B)", "sell"
    _d65 = x.get("d65")
    _scr.append({"sym": x["disp"], "zc": round(float(zc), 2), "verdict": _v, "dir": _d,
                 "d65": (round(float(_d65) * 100, 1) if _d65 is not None else None)})
(WEB / "data" / "spread_screen.json").write_text(
    json.dumps({"asof": asof.strftime("%Y-%m-%d"), "rows": _scr}, separators=(",", ":")),
    encoding="utf-8")
print(f"Wrote spread_screen.json ({len(_scr)} stretched pairs, |zc|>=1)")

# ── options for the explorer selector (grouped) ──────────────────────────────
groups_order = list(dict.fromkeys(x["group"] for x in ROWS))   # groups in first-seen order
popts = ""
for g in groups_order:
    members = [x for x in ROWS if x["group"] == g]
    if not members: continue
    popts += f'<optgroup label="{g}">'
    for x in members:
        popts += f'<option value="{x["key"]}">{x["disp"]} · {x["label"]}</option>'
    popts += "</optgroup>"

ph_json = json.dumps(PH, separators=(",", ":"))
ps_json = json.dumps(PS, separators=(",", ":"))
wk_json = json.dumps(WEEKS, separators=(",", ":"))
labels_json = json.dumps({x["key"]: x["disp"] for x in ROWS}, separators=(",", ":"))

def cell_bg(v):
    if v is None: return "#F4F1EA"
    a = min(abs(v)/0.15, 1.0)
    return f"rgba(0,135,90,{0.10+0.45*a:.2f})" if v >= 0 else f"rgba(192,57,43,{0.10+0.45*a:.2f})"

def signal(zc):
    if zc is None: return "<span style='color:#8B6F47'>—</span>"
    if zc >= 2:  return "<span style='color:#C0392B;font-weight:700'>rich → fade (short A / long B)</span>"
    if zc <= -2: return "<span style='color:#00875A;font-weight:700'>cheap → long A / short B</span>"
    if zc >= 1:  return "<span style='color:#B8860B'>leaning rich</span>"
    if zc <= -1: return "<span style='color:#1F7A5A'>leaning cheap</span>"
    return "<span style='color:#8B6F47'>neutral</span>"

# ── screener table rows ──────────────────────────────────────────────────────
scr_rows = ""
for x in ROWS_Z:
    tds = f"<td class='clk' onclick=\"openPair('{x['key']}')\" title=\"Explore {x['disp']}\"><b>{x['disp']}</b> <span style='color:#8B6F47;font-size:10px'>{x['label']}</span></td>"
    tds += f"<td style='text-align:right'>{x['last']:.3f}</td>"
    for m in MAS:
        v = x[f"d{m}"]; sv = -999 if v is None else v
        tds += f"<td data-v='{sv}' style='text-align:right;background:{cell_bg(v)}'>{dpct(v)}</td>"
    zc = x["zc"]; szc = -999 if zc is None else zc
    zcol = "#C0392B" if (zc is not None and abs(zc) >= 2) else "#2C1A0A"
    tds += f"<td data-v='{szc}' style='text-align:right;font-weight:700;color:{zcol}'>{zf(zc)}</td>"
    tds += f"<td>{signal(zc)}</td>"
    scr_rows += f"<tr>{tds}</tr>"

fresh_json = json.dumps(FRESH, separators=(",", ":"))
dates_json = json.dumps(DATES, separators=(",", ":"))
rc_json    = json.dumps(RC, separators=(",", ":"))

# ── stats for the header ─────────────────────────────────────────────────────
rich = [x for x in ROWS_Z if x["zc"] and x["zc"] >= 2]
cheap = [x for x in ROWS_Z if x["zc"] and x["zc"] <= -2]
top = ROWS_Z[0] if ROWS_Z else None
nav_html = _build_research_nav_html("TRADING IDEAS", "Pairs / Spread Lab")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
chrome_hdr = _aq_chrome_header("Pairs / Spread Lab — MA Readings on Relative-Value Ratios",
    f"{len(ROWS)} tradeable pairs across ETFs, single stocks &amp; commodities · ratio distance from the "
    f"21/65/200-day MAs, Z-scored · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Ratio = A / B (yfinance daily adjusted close) · Z = (distance − 3yr mean)/3yr std · "
    "A high positive spread-Z = A rich vs B (fade); high negative = A cheap vs B · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Pairs tracked", f"{len(ROWS)}", "ETFs · stocks · commodities", "navy"),
    card("Stretched rich", f"{len(rich)}", "spread-Z ≥ +2 (fade)", "neg"),
    card("Stretched cheap", f"{len(cheap)}", "spread-Z ≤ −2 (accumulate)", "pos"),
    card("Most stretched", (f"{top['a']}/{top['b']}" if top else "—"),
         (f"Z {zf(top['zc'])}" if top else ""), "navy"),
    card("Fresh ratio crosses", f"{len(FRESH)}", "21d cross, last 2 sessions", "navy"),
])

METHOD = f"""
<div class="qc-block"><div class="qc-title">What This Measures</div>
<p>Each pair is a <b>relative-value spread</b> expressed as a price ratio <code>R = A / B</code>. We run the same
moving-average machinery on the ratio that the MA Stretch Lab runs on a single name: the percentage
<b>distance of R from its 21, 65 and 200-day moving averages</b>, each <b>Z-scored against the pair's own
3-year history</b> so "stretched" is normalized per pair. The <b>composite spread-Z</b> averages the three windows.</p></div>
<div class="qc-block"><div class="qc-title">How to Read the Signal</div>
<ul class="qc-list">
<li><b>High positive spread-Z</b> (≥ +2) = A has run rich relative to B versus its own history — a mean-reversion
<i>fade</i> (short A / long B).</li>
<li><b>High negative spread-Z</b> (≤ −2) = A is cheap relative to B — accumulate the spread (long A / short B).</li>
<li><b>The Pair Explorer</b> charts the ratio's distance-from-MA over time with the pair's own ±2σ bands, and a
<b>forward-return spaghetti</b>: what the spread did over the next 1–30 sessions the last time it was this stretched.</li>
<li><b>Fresh Ratio Crosses</b> flags pairs whose ratio just crossed its 21-day MA — momentum turns in the spread.</li>
</ul></div>
<div class="qc-block"><div class="qc-title">Caveats</div>
<p>Distance from a moving average is a <b>positioning gauge, not a directional forecast</b> — a spread can stay
stretched for a long time in a genuine regime shift (e.g. a secular growth-over-value trend). Pairs are equal-dollar
ratios, not beta- or cointegration-weighted; treat this as a relative-value <i>watchlist</i>, not a turnkey stat-arb
system. Commodities use liquid ETFs (GLD, SLV, USO, GDX, CPER, DBC) as tradeable proxies. History since 2010 where
available; new listings show a ratio but a shorter Z window.</p></div>
"""

# ── HTML ─────────────────────────────────────────────────────────────────────
def scr_head():
    th = "<th onclick=\"sortT(this)\" data-c='0' class='lft'>Pair</th><th onclick=\"sortT(this)\" data-c='1'>Ratio</th>"
    for i, m in enumerate(MAS):
        th += f"<th onclick=\"sortT(this)\" data-c='{2+i}'>{m}d %</th>"
    th += "<th onclick=\"sortT(this)\" data-c='5'>Spread&nbsp;Z</th><th class='lft'>Signal</th>"
    return th

# ── Regime Lab: curated single-symbol menu for the composable Signal A / B pickers ──
RL_SYMBOLS = [
    ("Volatility & rates", ["^VIX","^VVIX","^VXN","^OVX","^GVZ","^MOVE","^SKEW","VXX","VXZ","^TNX"]),
    ("Factor / Style",     ["MTUM","QUAL","USMV","VLUE","SPMO","SPHB","SPLV","SPYV","SPYG","IWF","IWD"]),
    ("Indices",            ["SPY","QQQ","IWM","DIA","RSP","MDY"]),
    ("Credit / cross-asset",["HYG","LQD","XLY","XLP","CPER","GLD","TLT","IEF"]),
    ("Semis / baskets",    ["SMHEW","SMH","SOXX","SOXQ"]),
]
def _rlopts(default):
    s = ""
    for grp, syms in RL_SYMBOLS:
        s += f'<optgroup label="{grp}">'
        for t in syms:
            s += f'<option value="{t}"{" selected" if t == default else ""}>{t}</option>'
        s += "</optgroup>"
    return s
RLSYMS_A = _rlopts("^VIX")
RLSYMS_B = _rlopts("^VXN")

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Pairs / Spread Lab</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:130px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:19px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#C0392B}}.navy{{color:{ACCENT}}}
.aq-tabs{{display:flex;background:#FFFFFF;border-bottom:2px solid #E8D5B0;padding:0 16px;flex-wrap:wrap}}
.aq-tab{{padding:10px 16px;border:none;background:none;cursor:pointer;font-size:12px;font-weight:600;
  color:#8B6F47;border-bottom:3px solid transparent;margin-bottom:-2px;white-space:nowrap}}
.aq-tab:hover{{color:{ACCENT}}}
.aq-tab-active{{color:{ACCENT};border-bottom-color:{ACCENT}}}
.aq-section{{position:fixed;visibility:hidden;left:0;right:0;top:0;padding:18px 16px 40px;max-width:1400px;margin:0 auto}}
.aq-section-active{{position:static;visibility:visible}}
.chart-wrap{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:700}}
.note{{font-size:11px;color:#8B6F47;padding:8px 14px 12px;line-height:1.5}}
table.mt{{width:100%;border-collapse:collapse;font-size:11.5px}}
table.mt th{{background:#2C1A0A;color:#F5DEB3;padding:7px 9px;font-size:10px;font-weight:700;cursor:pointer;
  white-space:nowrap;text-align:right;position:sticky;top:0}}
table.mt th.lft{{text-align:left}}
table.mt th:hover{{background:#3C2A1A}}
table.mt td{{padding:5px 9px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums}}
table.mt td:first-child{{text-align:left}}
table.mt tr:hover td{{filter:brightness(0.97)}}
td.clk{{cursor:pointer}}
table.mt td.clk:hover{{outline:2px solid {ACCENT};outline-offset:-2px;filter:none}}
.tbl-scroll{{max-height:660px;overflow:auto;border:1px solid #E8D5B0;border-radius:6px}}
.qc-block{{background:#FFFFFF;border:1px solid #E8D5B0;border-radius:6px;padding:16px 18px;margin-bottom:14px}}
.qc-title{{font-size:12px;font-weight:800;color:{ACCENT};text-transform:uppercase;letter-spacing:.5px;margin-bottom:8px;padding-bottom:6px;border-bottom:1px solid #E8D5B0}}
.qc-block p{{font-size:12.5px;color:#3C2A1A;line-height:1.65;margin-bottom:8px}}
.qc-block p:last-child{{margin-bottom:0}}
.qc-list{{padding-left:18px;margin-top:6px}}
.qc-list li{{font-size:12px;color:#3C2A1A;line-height:1.7;margin-bottom:4px}}
code{{background:#F0E6D3;padding:1px 5px;border-radius:3px;font-size:11px}}
.mabtn,.fzbtn,.prbtn,.cqbtn{{font-size:11px;font-weight:600;padding:4px 10px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:4px;cursor:pointer}}
.mabtn:hover,.fzbtn:hover,.prbtn:hover,.cqbtn:hover{{background:#F0E6D3}}
.maon,.fzon,.pron,.cqon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="aq-tabs">
  <button class="aq-tab" onclick="show('screener',this)">Spread Screener</button>
  <button class="aq-tab aq-tab-active" onclick="show('explorer',this)">🔎 Pair Explorer</button>
  <button class="aq-tab" onclick="show('fresh',this)">🔔 Fresh Ratio Crosses</button>
  <button class="aq-tab" onclick="show('ask',this)">🎯 Threshold Lab</button>
  <button class="aq-tab" onclick="show('custom',this)">➕ Custom Pair</button>
  <button class="aq-tab" onclick="show('regime',this)">🎯 Regime Lab</button>
  <button class="aq-tab" onclick="show('method',this)">📋 Method &amp; Read-Me</button>
</div>

<div id="sec-screener" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">Spread Screener — every pair ranked by how stretched the ratio is (click any header to sort, any row to explore)</div>
  <div class="tbl-scroll"><table class="mt" id="tbl-scr"><thead><tr>{scr_head()}</tr></thead><tbody>{scr_rows}</tbody></table></div>
  <div class="note">Ratio = A / B. Cells shaded green (A above the MA) / red (below) by magnitude. <b>Spread-Z</b> = composite of the three MA-distance Z-scores vs 3-yr history; |Z| ≥ 2 (red) = a statistical extreme. Default order = most-stretched first. <b>Click a row</b> to open the Pair Explorer.</div></div>
</div>

<div id="sec-explorer" class="aq-section aq-section-active">
  <div class="chart-wrap">
    <div class="chart-title">Pair Explorer — the ratio's distance from a moving average over time, with its own ±2σ bands</div>
    <div style="padding:11px 14px;display:flex;gap:18px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:12px;font-weight:600">Pair&nbsp;
        <select id="psel" onchange="drawPH()" style="font-size:12px;padding:5px 8px;border:1px solid #C8A97A;border-radius:4px;background:#fff;min-width:300px">{popts}</select></label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47;margin-right:2px">MA window:</span>
        <button class="mabtn" data-m="21" onclick="setMA(21,this)">21d</button>
        <button class="mabtn" data-m="65" onclick="setMA(65,this)">65d</button>
        <button class="mabtn maon" data-m="200" onclick="setMA(200,this)">200d</button>
      </div>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47;margin-right:2px">Rolling&nbsp;return:</span>
        <button class="prbtn pron" data-r="10" onclick="setPR(10,this)">10d</button>
        <button class="prbtn" data-r="21" onclick="setPR(21,this)">21d</button>
        <button class="prbtn" data-r="65" onclick="setPR(65,this)">65d</button>
        <button class="prbtn" data-r="130" onclick="setPR(130,this)">130d</button>
      </div>
    </div>
    <div style="text-align:right;padding:6px 12px 0"><button class="cqbtn" onclick="printChart('phchart')">🖨 Print chart</button></div>
    <div id="phchart" style="height:430px;padding:6px"></div>
    <div style="text-align:right;padding:6px 12px 0"><button class="cqbtn" onclick="printChart('phroll')">🖨 Print chart</button></div>
    <div id="phroll" style="height:360px;padding:6px"></div>
    <div class="note">Top: distance of the ratio from the selected MA (dashed = the pair's historical mean and ±2σ; poking outside the band = the spread was stretched — the same condition the spread-Z flags). Bottom: the ratio's <b>trailing 10 / 21 / 65 / 130-day rolling return</b> over time with its own mean and ±2σ bands — click a horizon to switch.</div>
  </div>
  <div class="chart-wrap" id="eq-box">
    <div class="chart-title">🎯 Ask the Spread — "when the rolling return breaches a level, what did the ratio do next?"</div>
    <div style="padding:12px 14px;display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3;font-size:12px">
      <span>When the</span>
      <select id="eqW" onchange="drawExpQuery()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px;background:#fff">
        <option value="10">10-day</option><option value="21">21-day</option><option value="65">65-day</option><option value="130">130-day</option></select>
      <span>rolling return</span>
      <div style="display:flex;gap:4px">
        <button class="cqbtn cqon" data-d="above" onclick="setEQD('above',this)">rises above &ge;</button>
        <button class="cqbtn" data-d="below" onclick="setEQD('below',this)">falls below &le;</button></div>
      <input id="eqL" type="number" value="10" step="1" oninput="drawExpQuery()" style="width:64px;font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px"><span>%</span>
      <label>since <select id="eqSince" onchange="drawExpQuery()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px">
        <option value="all">All history</option><option>2019</option><option>2020</option><option>2021</option><option>2022</option><option>2023</option><option>2024</option><option>2025</option><option>2026</option></select></label>
      <button class="cqbtn" onclick="printChart('eqfwd','eqBanner')" style="margin-left:auto;font-weight:700">🖨 Print chart</button>
      <button class="cqbtn" onclick="exportExpQuery()" style="font-weight:700">&darr; CSV</button>
    </div>
    <div id="eqBanner" style="padding:11px 16px 2px"></div>
    <div id="eqfwd" style="height:400px;padding:6px;display:none"></div>
    <div id="eq-tbl" style="padding:2px 16px 8px"></div>
    <div class="note">An event study on the selected pair: pick a rolling-return window, a direction and a level, and every session the ratio's rolling return <i>first breached</i> it seeds a forward 1–30 session path — faint spaghetti, bold median with the 25–75 band, and (indigo) the most recent still-open instance. Data since 2018 (rolling window needs lookback).</div>
  </div>
</div>

<div id="sec-fresh" class="aq-section">
  <div class="chart-wrap"><div class="chart-title">🔔 Fresh Ratio Crosses — pairs whose ratio crossed its 21-day MA in the last two sessions</div>
    <div style="padding:11px 14px;display:flex;gap:6px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <span style="font-size:11px;color:#8B6F47;margin-right:2px">Show:</span>
      <button class="fzbtn fzon" data-f="all" onclick="setFR('all',this)">All</button>
      <button class="fzbtn" data-f="up" onclick="setFR('up',this)">⬆ Crossed up (A gaining)</button>
      <button class="fzbtn" data-f="dn" onclick="setFR('dn',this)">⬇ Crossed down (A losing)</button>
      <button class="fzbtn" data-f="aligned" onclick="setFR('aligned',this)">★ Trend-aligned only</button>
    </div>
    <div id="fresh-summary" style="padding:12px 16px 4px;font-size:12px;color:#3C2A1A"></div>
    <div id="fresh-table" style="padding:0 12px 14px;overflow-x:auto"></div>
    <div class="note">A ratio cross = the spread closed on the opposite side of its 21-day MA vs the prior session. <b>Up</b> = A gaining on B; <b>down</b> = A losing to B. <b>Trend-aligned</b> (★) = the 65 &amp; 200-day ratio MAs were already on the new side (a stronger momentum turn). Click a row to explore the pair.</div>
  </div>
</div>

<div id="sec-ask" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">🎯 Threshold Lab — "the spread just hit X% from its MA — what happened next?"</div>
    <div style="padding:11px 14px;display:flex;gap:12px 18px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:12px;font-weight:600">Pair&nbsp;<select id="asksel" onchange="drawAsk()" style="font-size:12px;padding:5px 8px;border:1px solid #C8A97A;border-radius:4px;background:#fff;min-width:270px">{popts}</select></label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47">MA:</span>
        <button class="mabtn askmabtn maon" data-m="21" onclick="setAM(21,this)">21d</button>
        <button class="mabtn askmabtn" data-m="65" onclick="setAM(65,this)">65d</button>
        <button class="mabtn askmabtn" data-m="200" onclick="setAM(200,this)">200d</button></div>
      <label style="font-size:12px;font-weight:600">Level&nbsp;<input id="asklvl" type="number" value="5" step="0.5" style="width:60px;font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px" oninput="drawAsk()">%</label>
      <div style="display:flex;gap:4px;align-items:center"><span style="font-size:11px;color:#8B6F47">breached:</span>
        <button class="mabtn askdirbtn maon" data-d="above" onclick="setAD('above',this)">≥ above</button>
        <button class="mabtn askdirbtn" data-d="below" onclick="setAD('below',this)">≤ below</button></div>
      <label style="font-size:12px;font-weight:600">Since&nbsp;<select id="asksince" onchange="drawAsk()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px">
        <option>2019</option><option>2020</option><option>2021</option><option>2022</option><option selected>2023</option><option>2024</option></select></label>
      <label style="font-size:12px;font-weight:600">Regime&nbsp;<select id="askreg" onchange="drawAsk()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px">
        <option value="any">Any</option><option value="up">▲ Uptrend (above rising 200d)</option><option value="down">▼ Downtrend (below falling 200d)</option></select></label>
      <button class="mabtn" onclick="exportAsk()" style="margin-left:auto;font-weight:700">⬇ Export CSV</button>
    </div>
    <div id="ask-banner" style="padding:14px 16px 6px"></div>
    <div id="ask-table" style="padding:0 16px 8px;overflow-x:auto"></div>
    <div id="askchart" style="height:430px;padding:6px"></div>
    <div id="askmsg" style="display:none;padding:30px 14px;text-align:center;color:#8B6F47;font-size:12px"></div>
    <div class="note">Type any level and pick a direction: a <b>breach</b> is the session the ratio's distance from the chosen MA <i>first crosses</i> that level (from below for "≥ above", from above for "≤ below"). Each faint strand is the forward 1–30 session path of the ratio from a breach; bold dashed = median with the 25–75 band; the indigo line is the most recent (still-open) instance, if any. Distance and forward returns are computed live in your browser, so any level / start year is instant. Data since 2018 (MA needs lookback); pick the sample start above.</div>
  </div>
</div>

<div id="sec-custom" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">➕ Custom Pair — build any ratio A / B and study it (type any two tickers)</div>
    <div style="padding:12px 14px;display:flex;gap:12px 16px;align-items:flex-end;flex-wrap:wrap;border-bottom:1px solid #F0E6D3">
      <label style="font-size:11px;font-weight:600;color:#7A5F45">Numerator (A)<br><input id="cA" list="unilist" placeholder="e.g. COST" autocomplete="off" style="text-transform:uppercase;width:130px;font-size:13px;padding:6px 8px;border:1px solid #C8A97A;border-radius:4px;margin-top:3px"></label>
      <span style="font-size:20px;color:#8B6F47;padding-bottom:4px">/</span>
      <label style="font-size:11px;font-weight:600;color:#7A5F45">Denominator (B)<br><input id="cB" list="unilist" placeholder="e.g. WMT" autocomplete="off" style="text-transform:uppercase;width:130px;font-size:13px;padding:6px 8px;border:1px solid #C8A97A;border-radius:4px;margin-top:3px"></label>
      <div style="display:flex;gap:4px;align-items:center;padding-bottom:2px"><span style="font-size:11px;color:#8B6F47">MA:</span>
        <button class="mabtn cmabtn" data-m="21" onclick="setCM(21,this)">21d</button>
        <button class="mabtn cmabtn" data-m="65" onclick="setCM(65,this)">65d</button>
        <button class="mabtn cmabtn maon" data-m="200" onclick="setCM(200,this)">200d</button></div>
      <div style="display:flex;gap:4px;align-items:center;padding-bottom:2px"><span style="font-size:11px;color:#8B6F47">Rolling&nbsp;return:</span>
        <button class="mabtn crbtn maon" data-r="10" onclick="setCR(10,this)">10d</button>
        <button class="mabtn crbtn" data-r="21" onclick="setCR(21,this)">21d</button>
        <button class="mabtn crbtn" data-r="65" onclick="setCR(65,this)">65d</button>
        <button class="mabtn crbtn" data-r="130" onclick="setCR(130,this)">130d</button></div>
      <button class="mabtn" style="font-weight:700;background:{ACCENT};color:#fff;border-color:{ACCENT};padding:6px 16px" onclick="runCustom()">Run study &rarr;</button>
      <datalist id="unilist"></datalist>
    </div>
    <div id="cust-status" style="padding:12px 16px;font-size:12.5px;color:#3C2A1A;line-height:1.5">Type two tickers (US stocks or ETFs) and hit <b>Run</b>. Anything in our tracked set is instant; anything else is fetched live.</div>
    <div id="custdistBar" style="display:none;text-align:right;padding:6px 12px 0"><button class="cqbtn" onclick="printChart('custdist','cust-status')">🖨 Print chart</button></div>
    <div id="custdist" style="height:400px;padding:6px;display:none"></div>
    <div id="custrollBar" style="display:none;text-align:right;padding:6px 12px 0"><button class="cqbtn" onclick="printChart('custroll')">🖨 Print chart</button></div>
    <div id="custroll" style="height:360px;padding:6px;display:none"></div>
    <div id="custq" style="padding:12px 16px;border-top:1px solid #F0E6D3;display:none">
      <div style="font-size:12px;font-weight:800;color:#2C1A0A;margin-bottom:9px">🎯 Ask the spread — "when the rolling return breaches a level, what did the ratio do next?"</div>
      <div style="display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;font-size:12px">
        <span>When the</span>
        <select id="cqW" onchange="drawCustQuery()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px;background:#fff">
          <option value="10">10-day</option><option value="21">21-day</option><option value="65">65-day</option><option value="130">130-day</option></select>
        <span>rolling return</span>
        <div style="display:flex;gap:4px">
          <button class="cqbtn cqon" data-d="above" onclick="setCQD('above',this)">rises above &ge;</button>
          <button class="cqbtn" data-d="below" onclick="setCQD('below',this)">falls below &le;</button></div>
        <input id="cqL" type="number" value="10" step="1" oninput="drawCustQuery()" style="width:64px;font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px"><span>%</span>
        <label>since <select id="cqSince" onchange="drawCustQuery()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px"><option value="all">All history</option></select></label>
        <button class="cqbtn" onclick="printChart('custfwd','cqBanner')" style="margin-left:auto;font-weight:700">🖨 Print chart</button>
        <button class="cqbtn" onclick="exportCustQuery()" style="font-weight:700">&darr; CSV</button>
      </div>
      <div id="cqBanner" style="padding:10px 2px 0"></div>
    </div>
    <div id="custfwd" style="height:400px;padding:6px;display:none"></div>
    <div id="cust-tbl" style="padding:2px 16px 10px"></div>
    <div class="note">The ratio A / B is run through the same lens as the curated pairs: its distance from the moving average (dashed = mean and &plusmn;2&sigma;) and the <b>trailing 10 / 21 / 65 / 130-day rolling return</b> over time with its own &plusmn;2&sigma; bands (click a horizon to switch). The <b>query box</b> then runs an event study on the spread itself: pick a rolling-return window, a direction and a level, and every session the ratio's rolling return <i>first breached</i> it seeds a forward 1&ndash;30 session path &mdash; the faint spaghetti, the bold median with the 25&ndash;75 band, and (indigo) the most recent still-open instance. In-universe pairs use ~2018-on daily history; live-fetched tickers span ~6 years. Educational, not advice.</div>
  </div>
  <div style="padding:12px 16px;border-top:1px solid #F0E6D3;display:flex;align-items:center;gap:12px;flex-wrap:wrap">
    <button class="mabtn" style="font-weight:700;background:{ACCENT};color:#fff;border-color:{ACCENT};padding:7px 16px" onclick="toRegime()">🎯 Condition a benchmark on this spread &rarr; Regime Lab</button>
    <span style="font-size:11.5px;color:#8B6F47">Use A / B as a <b>signal</b> and see what an index or factor ETF does next.</span>
  </div>
</div>

<div id="sec-regime" class="aq-section">
  <div class="chart-wrap">
    <div class="chart-title">🎯 Regime Lab — when a volatility / correlation signal hits an extreme, what does a benchmark do next?</div>
    <div style="padding:12px 14px;display:flex;gap:8px 12px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #F0E6D3;font-size:12px">
      <span>Signal spread</span>
      <select id="rlA" onchange="rlLoadSignal()" style="font-size:12px;padding:5px 7px;border:1px solid #C8A97A;border-radius:4px;background:#fff">{RLSYMS_A}</select>
      <span style="font-size:15px;color:#8B6F47;font-weight:600">/</span>
      <select id="rlB" onchange="rlLoadSignal()" style="font-size:12px;padding:5px 7px;border:1px solid #C8A97A;border-radius:4px;background:#fff">{RLSYMS_B}</select>
      <div style="display:flex;gap:4px">
        <button class="cqbtn rlsig cqon" data-v="dist" onclick="setRL('sig','dist',this)">Distance from MA</button>
        <button class="cqbtn rlsig" data-v="roll" onclick="setRL('sig','roll',this)">Rolling return</button>
        <button class="cqbtn rlsig" data-v="corr" onclick="setRL('sig','corr',this)">Correlation</button></div>
      <label>Window <select id="rlWin" onchange="rlSetWin()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px"><option value="21">21d</option><option value="65" selected>65d</option><option value="200">200d</option></select></label>
      <span>Benchmark</span>
      <select id="rlBench" onchange="rlRefresh()" style="font-size:12px;padding:5px 7px;border:1px solid #C8A97A;border-radius:4px;background:#fff">
        <optgroup label="Indices"><option>SPY</option><option>QQQ</option><option>IWM</option><option>DIA</option><option>RSP</option><option>MDY</option></optgroup>
        <optgroup label="Factor ETFs"><option>MTUM</option><option>QUAL</option><option>USMV</option><option>VLUE</option><option>SPMO</option><option>SPHB</option><option>SPLV</option><option>SPYV</option><option>SPYG</option><option>IWF</option><option>IWD</option></optgroup>
      </select>
      <label>Horizon <select id="rlHz" onchange="rlRefresh()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px"><option>10</option><option selected>21</option><option>42</option><option>63</option></select></label>
      <label>Start from <select id="rlSince" onchange="runRegime()" style="font-size:12px;padding:4px 6px;border:1px solid #C8A97A;border-radius:4px">
        <option value="all">All history</option>
        <option value="2021-11-01">Nov 2021 · Tech top / inflation</option>
        <option value="2023-04-01">Apr 2023 · AI + bank crisis</option>
        <option value="2023-10-30">Oct 2023 · Market bottom</option>
        <option value="2024-11-06">Nov 2024 · Election night</option>
        <option value="2025-04-01">Apr 2025 · Tariff tantrum</option>
        <option value="2026-03-01">Mar 2026 · Iran war</option></select></label>
      <button class="cqbtn" onclick="printChart('rlchart','rlBanner')" style="margin-left:auto;font-weight:700">🖨 Print chart</button>
    </div>
    <div id="rlState" style="padding:11px 16px 0;font-size:12px"></div>
    <div id="rlBanner" style="padding:8px 16px 2px"></div>
    <div id="rlSignal" style="height:300px;padding:6px;display:none"></div>
    <div id="rlchart" style="height:410px;padding:6px;display:none"></div>
    <div id="rl-tbl" style="padding:2px 16px 8px"></div>
    <div class="note">Pick a <b>volatility / correlation signal</b> (or any custom spread) and an <b>index or factor ETF</b> as the benchmark: when the signal sits in its rich/cheap decile, this charts the benchmark's forward path (faint spaghetti, bold indigo median, 25&ndash;75 band) against its own <b>unconditional baseline</b> (grey dashed), with the edge, win rate, and <b>n</b>. The <b>state line</b> flags whether the signal is at an extreme <b>right now</b>. Signal choices: distance from the 65d MA, 21-day rolling return, or the 63-day correlation of the two legs (a dispersion read). The edge is only real where the conditioned path <b>separates</b> from the baseline and n is large enough to trust. Educational, not advice.</div>
  </div>
</div>

<div id="sec-method" class="aq-section">{METHOD}</div>

<script>
const PH={ph_json}, PS={ps_json}, PW={wk_json}, PLBL={labels_json}, FRESH={fresh_json};
const DATES={dates_json}, RC={rc_json};
const ACC="{ACCENT}";
let MA=200, FZ=null, FRF='all', ASKMA=21, ASKDIR='above', LASTASK=null, PR=10;
function setMA(m,btn){{MA=m;document.querySelectorAll('.mabtn').forEach(b=>b.classList.remove('maon'));btn.classList.add('maon');drawPH();}}
function setPR(r,btn){{PR=r;document.querySelectorAll('.prbtn').forEach(b=>b.classList.remove('pron'));btn.classList.add('pron');drawPHRoll();}}
function drawPHRoll(){{
  const key=document.getElementById('psel').value, rc=RC[key];
  if(!rc){{Plotly.purge('phroll');return;}}
  const y=new Array(rc.length).fill(null);
  for(let i=PR;i<rc.length;i++){{ if(rc[i]!=null&&rc[i-PR]!=null&&rc[i-PR]!==0) y[i]=(rc[i]/rc[i-PR]-1)*100; }}
  const v=y.filter(z=>z!=null); if(!v.length){{Plotly.purge('phroll');return;}}
  const mean=v.reduce((a,b)=>a+b,0)/v.length, sd=Math.sqrt(v.reduce((a,b)=>a+(b-mean)*(b-mean),0)/v.length);
  const up=mean+2*sd, dn=mean-2*sd, last=v[v.length-1];
  let lastX=null; for(let i=y.length-1;i>=0;i--){{if(y[i]!=null){{lastX=DATES[i];break;}}}}
  const hl=(yv,c,d)=>({{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:yv,y1:yv,line:{{color:c,width:1,dash:d}}}});
  Plotly.react('phroll',[
    {{x:DATES,y:y,type:'scatter',mode:'lines',line:{{color:ACC,width:1.6}},fill:'tozeroy',fillcolor:'rgba(101,84,192,0.09)',connectgaps:false}},
    {{x:[lastX],y:[last],type:'scatter',mode:'markers',marker:{{color:ACC,size:9}},showlegend:false}}
  ],{{height:360,margin:{{l:58,r:20,t:50,b:36}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:PLBL[key]+' — trailing '+PR+'-day rolling return of the ratio · now <b>'+(last>=0?'+':'')+last.toFixed(1)+'%</b> (mean '+mean.toFixed(1)+'%, ±2σ '+up.toFixed(1)+'% / '+dn.toFixed(1)+'%)',font:{{size:13}}}},
    xaxis:{{gridcolor:'#E8D5B0'}},yaxis:{{title:'Trailing '+PR+'d return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[hl(0,'#999','solid'),hl(mean,'#8B6F47','dash'),hl(up,'#C0392B','dot'),hl(dn,'#00875A','dot')]
  }},{{displayModeBar:false,responsive:true}});
}}
function setFZ(z,btn){{FZ=z;document.querySelectorAll('.fzbtn[data-z]').forEach(b=>b.classList.remove('fzon'));if(btn)btn.classList.add('fzon');drawPS();}}
function drawPH(){{
  const key=document.getElementById('psel').value, rc=RC[key];
  if(!rc){{Plotly.purge('phchart');drawPHRoll();drawExpQuery();return;}}
  const distF=_maDist(rc,MA), y=distF.map(z=>z==null?null:z*100), v=y.filter(z=>z!=null);
  if(!v.length){{Plotly.purge('phchart');drawPHRoll();drawExpQuery();return;}}
  const mean=v.reduce((a,b)=>a+b,0)/v.length, sd=Math.sqrt(v.reduce((a,b)=>a+(b-mean)*(b-mean),0)/v.length);
  let last=null,lastX=null; for(let i=y.length-1;i>=0;i--){{if(y[i]!=null){{last=y[i];lastX=DATES[i];break;}}}}
  const up=mean+2*sd, dn=mean-2*sd;
  const hl=(yv,c,d)=>({{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:yv,y1:yv,line:{{color:c,width:1,dash:d}}}});
  Plotly.react('phchart',[
    {{x:DATES,y:y,type:'scatter',mode:'lines',line:{{color:ACC,width:1.6}},fill:'tozeroy',fillcolor:'rgba(101,84,192,0.09)',connectgaps:false,name:'distance'}},
    {{x:[lastX],y:[last],type:'scatter',mode:'markers',marker:{{color:ACC,size:9}},showlegend:false}}
  ],{{height:430,margin:{{l:58,r:20,t:52,b:36}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:PLBL[key]+' — ratio distance from '+MA+'d MA · now <b>'+last.toFixed(1)+'%</b> (mean '+mean.toFixed(1)+'%, ±2σ '+up.toFixed(1)+'% / '+dn.toFixed(1)+'%)',font:{{size:13.5}}}},
    xaxis:{{gridcolor:'#E8D5B0'}},yaxis:{{title:'Distance from '+MA+'d MA (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[hl(0,'#999','solid'),hl(mean,'#8B6F47','dash'),hl(up,'#C0392B','dot'),hl(dn,'#00875A','dot')]
  }},{{displayModeBar:false,responsive:true}});
  drawPHRoll();drawExpQuery();
}}
function drawPS(){{
  const key=document.getElementById('psel').value, rec=PS[key]&&PS[key][''+MA];
  const box=document.getElementById('pschart'), msg=document.getElementById('psmsg');
  const zone=FZ||'lo';
  document.querySelectorAll('.fzbtn[data-z]').forEach(b=>b.classList.toggle('fzon',b.dataset.z===zone));
  if(!rec||!rec[zone]){{Plotly.purge('pschart');box.style.display='none';msg.style.display='block';msg.textContent='No '+(zone==='lo'?'cheap':'rich')+'-decile history for this pair / MA.';return;}}
  msg.style.display='none';box.style.display='';
  const r=rec[zone], xs=r.med.map((_,i)=>i), tr=[];
  r.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs,y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.34)':'rgba(192,57,43,0.34)',width:1.1}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:r.p75.concat(r.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:r.med,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'day %{{x}}: %{{y}}%<extra></extra>',showlegend:false}});
  const me=r.med[r.med.length-1];
  tr.push({{x:[xs[xs.length-1]],y:[me],type:'scatter',mode:'markers+text',marker:{{color:'#2C1A0A',size:8}},text:['  median '+(me>=0?'+':'')+me+'%'],textposition:'middle right',textfont:{{size:11,color:'#2C1A0A'}},hoverinfo:'skip',showlegend:false}});
  Plotly.react('pschart',tr,{{height:410,margin:{{l:54,r:74,t:50,b:42}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:PLBL[key]+' — ratio forward returns after a '+(zone==='lo'?'cheap (bottom 10%)':'rich (top 10%)')+' '+MA+'d extreme · n='+r.n,font:{{size:13}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,{FSP_DAYS}],zeroline:false}},
    yaxis:{{title:'Ratio return from signal (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},showlegend:false,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]
  }},{{displayModeBar:false,responsive:true}});
}}
function openPair(key){{
  const sel=document.getElementById('psel'); if(![...sel.options].some(o=>o.value===key)) return;
  sel.value=key;
  document.querySelectorAll('.aq-section').forEach(s=>s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b=>b.classList.remove('aq-tab-active'));
  document.getElementById('sec-explorer').classList.add('aq-section-active');
  const eb=[...document.querySelectorAll('.aq-tab')].find(b=>(b.getAttribute('onclick')||'').indexOf("'explorer'")>=0);
  if(eb) eb.classList.add('aq-tab-active');
  window.dispatchEvent(new Event('resize')); drawPH(); window.scrollTo({{top:0,behavior:'smooth'}});
}}
function setFR(f,btn){{FRF=f;document.querySelectorAll('.fzbtn[data-f]').forEach(b=>b.classList.remove('fzon'));if(btn)btn.classList.add('fzon');drawFresh();}}
function drawFresh(){{
  let rows=FRESH.slice();
  if(FRF==='up') rows=rows.filter(r=>r.dir==='up'); else if(FRF==='dn') rows=rows.filter(r=>r.dir==='dn'); else if(FRF==='aligned') rows=rows.filter(r=>r.aligned);
  const nU=FRESH.filter(r=>r.dir==='up').length,nD=FRESH.filter(r=>r.dir==='dn').length,nA=FRESH.filter(r=>r.aligned).length;
  document.getElementById('fresh-summary').innerHTML='<b>'+FRESH.length+'</b> ratios crossed their 21-day MA in the last two sessions — <b style="color:#00875A">'+nU+' up</b>, <b style="color:#C0392B">'+nD+' down</b>; <b style="color:#B8860B">'+nA+' trend-aligned ★</b>. Showing <b>'+rows.length+'</b>.';
  let body='';
  rows.forEach(r=>{{
    const dir=r.dir==='up'?'<span style="color:#00875A;font-weight:700">⬆ Up (A gaining)</span>':'<span style="color:#C0392B;font-weight:700">⬇ Down (A losing)</span>';
    const when=r.since===1?'Yesterday':'2 days ago', al=r.aligned?'<span style="color:#B8860B">★</span>':'<span style="color:#C8B79A">–</span>';
    body+='<tr style="cursor:pointer" onclick="openPair(\\''+r.key+'\\')" title="Explore '+r.disp+'">'+
      '<td><b>'+r.disp+'</b> <span style="color:#8B6F47;font-size:10px">'+r.label+'</span></td>'+
      '<td>'+dir+'</td><td>'+when+'</td><td style="text-align:center">'+al+'</td>'+
      '<td style="text-align:right">'+(r.d21>=0?'+':'')+r.d21+'%</td></tr>';
  }});
  if(!body) body='<tr><td colspan="5" style="text-align:center;color:#8B6F47;padding:20px">No ratio crosses match this filter.</td></tr>';
  document.getElementById('fresh-table').innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Pair</th><th class="lft">Direction</th><th class="lft">When</th><th>Aligned</th><th>21d dist</th></tr></thead><tbody>'+body+'</tbody></table>';
}}
// ── Threshold Lab: client-side breach study on any level / date range ────────
function setAM(m,b){{ASKMA=m;document.querySelectorAll('.askmabtn').forEach(x=>x.classList.remove('maon'));b.classList.add('maon');drawAsk();}}
function setAD(d,b){{ASKDIR=d;document.querySelectorAll('.askdirbtn').forEach(x=>x.classList.remove('maon'));b.classList.add('maon');drawAsk();}}
function _maDist(cs,m){{const d=new Array(cs.length).fill(null);let s=0;for(let i=0;i<cs.length;i++){{s+=cs[i];if(i>=m)s-=cs[i-m];if(i>=m-1)d[i]=cs[i]/(s/m)-1;}}return d;}}
function _sma(cs,m){{const a=new Array(cs.length).fill(null);let s=0;for(let i=0;i<cs.length;i++){{s+=cs[i];if(i>=m)s-=cs[i-m];if(i>=m-1)a[i]=s/m;}}return a;}}
function _dl(name,txt){{const b=new Blob([txt],{{type:'text/csv'}}),u=URL.createObjectURL(b),a=document.createElement('a');a.href=u;a.download=name;a.click();URL.revokeObjectURL(u);}}
function exportAsk(){{
  if(!LASTASK||!LASTASK.rows.length){{alert('Run a query with at least one breach first.');return;}}
  let csv='breach_date,dist_at_breach_pct,'+Array.from({{length:30}},(_,k)=>'fwd_'+(k+1)).join(',')+'\\n';
  LASTASK.rows.forEach(r=>{{csv+=r.date+','+r.dist+','+r.path.slice(1).map(x=>x.toFixed(3)).join(',')+'\\n';}});
  _dl(LASTASK.name+'.csv',csv);
}}
function _med(a){{if(!a.length)return null;const b=a.slice().sort((x,y)=>x-y),n=b.length;return n%2?b[(n-1)/2]:(b[n/2-1]+b[n/2])/2;}}
function _pctl(a,p){{if(!a.length)return null;const b=a.slice().sort((x,y)=>x-y),i=(b.length-1)*p/100,lo=Math.floor(i),hi=Math.ceil(i);return lo===hi?b[lo]:b[lo]+(b[hi]-b[lo])*(i-lo);}}
function drawAsk(){{
  const key=document.getElementById('asksel').value, rc=RC[key];
  const box=document.getElementById('askchart'), msg=document.getElementById('askmsg');
  const ban=document.getElementById('ask-banner'), tbl=document.getElementById('ask-table');
  if(!rc){{ban.innerHTML='No data.';tbl.innerHTML='';Plotly.purge('askchart');return;}}
  const cs=[],di=[]; for(let i=0;i<rc.length;i++){{if(rc[i]!=null){{cs.push(rc[i]);di.push(i);}}}}
  const dist=_maDist(cs,ASKMA);
  const mag=Math.abs(parseFloat(document.getElementById('asklvl').value)||0);
  const L=ASKDIR==='above'? mag/100 : -mag/100;
  const since=document.getElementById('asksince').value+'-01-01', H=30;
  const lvlTxt=(ASKDIR==='above'?'+':'−')+mag+'%';
  const reg=document.getElementById('askreg').value;
  const sma200=reg==='any'?null:_sma(cs,200), d200=reg==='any'?null:_maDist(cs,200);
  const br=[];
  for(let i=1;i<cs.length;i++){{
    if(dist[i]==null||dist[i-1]==null) continue;
    if(DATES[di[i]]<since) continue;
    if(!(ASKDIR==='above'? (dist[i-1]<L&&dist[i]>=L) : (dist[i-1]>L&&dist[i]<=L))) continue;
    if(reg!=='any'){{
      if(i<220||d200[i]==null||sma200[i-20]==null) continue;
      const upT=d200[i]>0&&sma200[i]>sma200[i-20], dnT=d200[i]<0&&sma200[i]<sma200[i-20];
      if((reg==='up'&&!upT)||(reg==='down'&&!dnT)) continue;
    }}
    br.push(i);
  }}
  const curD=dist[dist.length-1], curTxt=(curD==null?'—':(curD>=0?'+':'')+(curD*100).toFixed(1)+'%');
  if(!br.length){{
    Plotly.purge('askchart');box.style.display='none';msg.style.display='block';
    msg.innerHTML='No sessions where '+PLBL[key]+' distance from the '+ASKMA+'d MA breached <b>'+lvlTxt+'</b> since '+since.slice(0,4)+'.<br>Current reading: <b>'+curTxt+'</b> — try a smaller level or the other direction.';
    ban.innerHTML='';tbl.innerHTML='';return;
  }}
  msg.style.display='none';box.style.display='';
  const byDay=Array.from({{length:H+1}},()=>[]), strands=[], rows=[]; let live=null;
  br.forEach(i=>{{
    const path=[0]; byDay[0].push(0);
    for(let k=1;k<=H;k++){{ if(i+k<cs.length){{const rr=(cs[i+k]/cs[i]-1)*100;path.push(rr);byDay[k].push(rr);}} else break; }}
    strands.push(path);
    rows.push({{date:DATES[di[i]], dist:(dist[i]*100).toFixed(2), path:path}});
    if(i+H>cs.length-1) live={{path:path}};
  }});
  LASTASK={{name:(PLBL[key]+'_'+ASKMA+'dMA_'+lvlTxt+'_since'+since.slice(0,4)).replace(/[^A-Za-z0-9_.+-]/g,'_'), rows:rows}};
  const xs=[...Array(H+1).keys()];
  const medA=xs.map(k=>{{const v=_med(byDay[k]);return v==null?null:+v.toFixed(2);}});
  const p25=xs.map(k=>{{const v=_pctl(byDay[k],25);return v==null?null:+v.toFixed(2);}});
  const p75=xs.map(k=>{{const v=_pctl(byDay[k],75);return v==null?null:+v.toFixed(2);}});
  let sd=strands; if(sd.length>40){{sd=[];for(let j=0;j<40;j++)sd.push(strands[Math.round(j*(strands.length-1)/39)]);}}
  const tr=[];
  sd.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.34)':'rgba(192,57,43,0.34)',width:1.1}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:p75.concat(p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:medA,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  const me=medA[medA.length-1];
  tr.push({{x:[H],y:[me],type:'scatter',mode:'markers+text',marker:{{color:'#2C1A0A',size:8}},text:['  median '+(me>=0?'+':'')+me+'%'],textposition:'middle right',textfont:{{size:11,color:'#2C1A0A'}},hoverinfo:'skip',showlegend:false}});
  if(live) tr.push({{x:xs.slice(0,live.path.length),y:live.path,type:'scatter',mode:'lines',line:{{color:ACC,width:3}},hovertemplate:'live %{{x}}: %{{y}}%<extra></extra>',showlegend:false}});
  Plotly.react('askchart',tr,{{height:430,margin:{{l:56,r:72,t:50,b:44}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:PLBL[key]+' — forward returns after distance from '+ASKMA+'d MA breaches '+lvlTxt+' · n='+br.length+' since '+since.slice(0,4),font:{{size:13}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,H],zeroline:false}},
    yaxis:{{title:'Ratio return from breach (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},showlegend:false,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]
  }},{{displayModeBar:false,responsive:true}});
  const HS=[5,10,21,30]; let rows2='';
  HS.forEach(h=>{{
    const arr=byDay[h]; if(!arr.length) return;
    const m2=_med(arr),w=arr.filter(x=>x>0).length/arr.length*100,lo=_pctl(arr,25),hi=_pctl(arr,75);
    const c=v=>v==null?'#6B778C':(v>0?'#00875A':'#C0392B');
    rows2+='<tr><td><b>'+h+' sessions</b></td><td style="text-align:right">'+arr.length+'</td>'+
      '<td style="text-align:right;font-weight:700;color:'+c(m2)+'">'+(m2>0?'+':'')+m2.toFixed(2)+'%</td>'+
      '<td style="text-align:right">'+w.toFixed(0)+'%</td>'+
      '<td style="text-align:right;color:#8B6F47">'+lo.toFixed(2)+'% / '+hi.toFixed(2)+'%</td></tr>';
  }});
  tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Horizon</th><th>Breaches w/ data</th><th>Median</th><th>Win%</th><th>25th / 75th</th></tr></thead><tbody>'+rows2+'</tbody></table>';
  const m30=_med(byDay[30]), w30=byDay[30].length?byDay[30].filter(x=>x>0).length/byDay[30].length*100:null;
  ban.innerHTML='<div style="font-size:13px;line-height:1.6"><b>'+PLBL[key]+'</b> — distance from the '+ASKMA+'d MA breached <b>'+lvlTxt+'</b> <b>'+br.length+'</b> time'+(br.length===1?'':'s')+' since '+since.slice(0,4)+
    (m30!=null?('. Median ratio return by session 30: <b style="color:'+(m30>0?'#00875A':'#C0392B')+'">'+(m30>0?'+':'')+m30.toFixed(2)+'%</b> (win '+w30.toFixed(0)+'%).'):'.')+'</div>'+
    '<div style="font-size:12px;color:#8B6F47;margin-top:4px">Current distance from the '+ASKMA+'d MA: <b>'+curTxt+'</b>'+(live?' · the indigo line below is the most recent breach, still developing.':'')+'</div>';
}}
// ── Custom Pair: build ANY A/B ratio (tracked universe + live /__px fallback) ─
let CMA=200, UNIV=null, CUSTLOADED=false, CUST_LAST=null, CUSTZ=null;
let CR=10, CUST_SERIES=null, CQDIR='above', CQLAST=null, EQDIR='above', EQLAST=null;
let RLST={{sig:'dist',win:65}}, REGIME_SERIES=null;
function setCM(m,b){{CMA=m;document.querySelectorAll('.cmabtn').forEach(x=>x.classList.remove('maon'));b.classList.add('maon');if(CUST_LAST)runCustom();}}
function setCR(r,b){{CR=r;document.querySelectorAll('.crbtn').forEach(x=>x.classList.remove('maon'));b.classList.add('maon');drawCustRoll();}}
function drawCustRoll(){{
  if(!CUST_SERIES) return;
  const rc=CUST_SERIES.rc, dates=CUST_SERIES.dates, lbl=CUST_SERIES.lbl;
  const y=new Array(rc.length).fill(null);
  for(let i=CR;i<rc.length;i++){{ if(rc[i]!=null&&rc[i-CR]!=null&&rc[i-CR]!==0) y[i]=(rc[i]/rc[i-CR]-1)*100; }}
  const v=y.filter(z=>z!=null); if(!v.length){{Plotly.purge('custroll');return;}}
  const mean=v.reduce((a,b)=>a+b,0)/v.length, sd=Math.sqrt(v.reduce((a,b)=>a+(b-mean)*(b-mean),0)/v.length);
  const up=mean+2*sd, dn=mean-2*sd, last=v[v.length-1];
  let lastX=null; for(let i=y.length-1;i>=0;i--){{if(y[i]!=null){{lastX=dates[i];break;}}}}
  const hl=(yv,c,d)=>({{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:yv,y1:yv,line:{{color:c,width:1,dash:d}}}});
  document.getElementById('custroll').style.display='';
  Plotly.react('custroll',[
    {{x:dates,y:y,type:'scatter',mode:'lines',line:{{color:ACC,width:1.6}},fill:'tozeroy',fillcolor:'rgba(101,84,192,0.09)',connectgaps:false}},
    {{x:[lastX],y:[last],type:'scatter',mode:'markers',marker:{{color:ACC,size:9}},showlegend:false}}
  ],{{height:360,margin:{{l:58,r:20,t:50,b:36}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:lbl+' — trailing '+CR+'-day rolling return of the ratio · now <b>'+(last>=0?'+':'')+last.toFixed(1)+'%</b> (mean '+mean.toFixed(1)+'%, ±2σ '+up.toFixed(1)+'% / '+dn.toFixed(1)+'%)',font:{{size:13}}}},
    xaxis:{{gridcolor:'#E8D5B0'}},yaxis:{{title:'Trailing '+CR+'d return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[hl(0,'#999','solid'),hl(mean,'#8B6F47','dash'),hl(up,'#C0392B','dot'),hl(dn,'#00875A','dot')]
  }},{{displayModeBar:false,responsive:true}});
}}
async function loadUniv(){{
  if(UNIV) return UNIV;
  const r=await fetch('/data/pair_universe.json?v={asof:%Y%m%d}',{{cache:'no-cache'}}); if(!r.ok) throw new Error('universe HTTP '+r.status);
  let j; try{{ j=await r.json(); }}catch(e){{ throw new Error('universe not ready'); }}
  UNIV=j; return UNIV;
}}
async function initCustom(){{
  if(CUSTLOADED) return;
  try{{const u=await loadUniv();
    document.getElementById('unilist').innerHTML=Object.keys(u.px).sort().map(t=>'<option value="'+t+'">').join('');
    CUSTLOADED=true;
  }}catch(e){{}}
}}
async function getSeries(t){{
  t=(t||'').toUpperCase().trim(); if(!t) throw new Error('enter a ticker');
  try{{ const u=await loadUniv(); if(u.px[t]) return {{dates:u.dates, close:u.px[t], live:false}}; }}catch(e){{}}
  let r; try{{ r=await fetch('/__series?t='+encodeURIComponent(t)); }}catch(e){{ throw new Error('network error fetching '+t); }}
  const j=await r.json().catch(()=>null);
  if(!r.ok||!j||!j.close||!j.close.length) throw new Error('couldn\\'t fetch '+t+(j&&j.error?(' — '+j.error):(' (HTTP '+r.status+')')));
  return {{dates:j.dates, close:j.close, live:true}};
}}
function alignRatio(A,B){{
  const mb=new Map(); for(let i=0;i<B.dates.length;i++){{if(B.close[i]!=null) mb.set(B.dates[i],B.close[i]);}}
  const dates=[], rc=[], av=[], bv=[];
  for(let i=0;i<A.dates.length;i++){{const a1=A.close[i], b1=mb.get(A.dates[i]);
    if(a1!=null&&b1!=null&&b1!==0){{dates.push(A.dates[i]); rc.push(a1/b1); av.push(a1); bv.push(b1);}}}}
  return {{dates:dates, rc:rc, av:av, bv:bv}};
}}
async function runCustom(){{
  const a=document.getElementById('cA').value, b=document.getElementById('cB').value;
  const st=document.getElementById('cust-status'), cd=document.getElementById('custdist'), cf=document.getElementById('custfwd');
  document.getElementById('cust-tbl').innerHTML=''; cf.style.display='none'; cd.style.display='none';
  st.innerHTML='Loading…';
  let A,B; try{{[A,B]=await Promise.all([getSeries(a),getSeries(b)]);}}catch(e){{st.innerHTML='<b style="color:#C0392B">'+e.message+'</b>';return;}}
  const al=alignRatio(A,B);
  if(al.rc.length<260){{st.innerHTML='<b style="color:#C0392B">Only '+al.rc.length+' overlapping sessions for '+a.toUpperCase()+' / '+b.toUpperCase()+' — need ~260+ to study.</b>';return;}}
  CUST_LAST={{a:a.toUpperCase(),b:b.toUpperCase()}};
  const lbl=a.toUpperCase()+' / '+b.toUpperCase(), rc=al.rc;
  const distF=_maDist(rc,CMA), dist=distF.map(v=>v==null?null:v*100), v=dist.filter(z=>z!=null);
  const mean=v.reduce((x,y)=>x+y,0)/v.length, sd=Math.sqrt(v.reduce((x,y)=>x+(y-mean)*(y-mean),0)/v.length);
  const up=mean+2*sd, dn=mean-2*sd, last=v[v.length-1];
  const hl=(yv,c,d)=>({{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:yv,y1:yv,line:{{color:c,width:1,dash:d}}}});
  cd.style.display=''; document.getElementById('custdistBar').style.display=''; document.getElementById('custrollBar').style.display='';
  Plotly.react('custdist',[{{x:al.dates,y:dist,type:'scatter',mode:'lines',line:{{color:ACC,width:1.6}},fill:'tozeroy',fillcolor:'rgba(101,84,192,0.09)',connectgaps:false}}],
    {{height:400,margin:{{l:58,r:20,t:50,b:36}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
     title:{{text:lbl+' — ratio distance from '+CMA+'d MA · now <b>'+last.toFixed(1)+'%</b> (mean '+mean.toFixed(1)+'%, ±2σ '+up.toFixed(1)+'% / '+dn.toFixed(1)+'%)',font:{{size:13}}}},
     xaxis:{{gridcolor:'#E8D5B0'}},yaxis:{{title:'Distance from '+CMA+'d MA (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
     shapes:[hl(0,'#999','solid'),hl(mean,'#8B6F47','dash'),hl(up,'#C0392B','dot'),hl(dn,'#00875A','dot')]}},{{displayModeBar:false,responsive:true}});
  CUST_SERIES={{dates:al.dates, rc:rc, av:al.av, bv:al.bv, lbl:lbl}};
  drawCustRoll();
  // seed the query "since" years from this pair's own history, then run the default query
  const _yrs=[...new Set(al.dates.map(d=>d.slice(0,4)))].sort();
  let _opt='<option value="all">All history</option>';
  for(let _y=(+_yrs[0])+1; _y<=+_yrs[_yrs.length-1]; _y++) _opt+='<option value="'+_y+'">'+_y+'</option>';
  document.getElementById('cqSince').innerHTML=_opt;
  document.getElementById('custq').style.display='';
  drawCustQuery();
  st.innerHTML='<b>'+lbl+'</b> — '+al.rc.length+' overlapping sessions'+((A.live||B.live)?' · <span style="color:#6554C0">live-fetched</span>':'')+'. Distance now <b>'+last.toFixed(1)+'%</b> from its '+CMA+'d MA.';
}}
function setCQD(d,btn){{CQDIR=d;document.querySelectorAll('#custq .cqbtn[data-d]').forEach(x=>x.classList.remove('cqon'));btn.classList.add('cqon');drawCustQuery();}}
function exportCustQuery(){{
  if(!CQLAST||!CQLAST.rows.length){{alert('Run a query that has at least one breach first.');return;}}
  let csv='breach_date,roll_at_breach_pct,'+Array.from({{length:30}},(_,k)=>'fwd_'+(k+1)).join(',')+'\\n';
  CQLAST.rows.forEach(r=>{{csv+=r.date+','+r.roll+','+r.path.slice(1).map(x=>x.toFixed(3)).join(',')+'\\n';}});
  _dl(CQLAST.name+'.csv',csv);
}}
function drawCustQuery(){{
  if(!CUST_SERIES) return;
  const rc=CUST_SERIES.rc, dates=CUST_SERIES.dates, lbl=CUST_SERIES.lbl;
  const W=parseInt(document.getElementById('cqW').value)||10;
  const mag=Math.abs(parseFloat(document.getElementById('cqL').value)||0);
  const L=CQDIR==='above'? mag/100 : -mag/100, H=30;
  const sinceV=document.getElementById('cqSince').value;
  const sinceD=(sinceV&&sinceV!=='all')? sinceV+'-01-01' : '0000';
  const dirTxt=CQDIR==='above'?('rises above +'+mag+'%'):('falls below −'+mag+'%');
  const cf=document.getElementById('custfwd'), ban=document.getElementById('cqBanner'), tbl=document.getElementById('cust-tbl');
  const roll=new Array(rc.length).fill(null);
  for(let i=W;i<rc.length;i++){{ if(rc[i]!=null&&rc[i-W]!=null&&rc[i-W]!==0) roll[i]=rc[i]/rc[i-W]-1; }}
  let curR=null; for(let i=roll.length-1;i>=0;i--){{if(roll[i]!=null){{curR=roll[i]*100;break;}}}}
  const curTxt=curR==null?'—':((curR>=0?'+':'')+curR.toFixed(1)+'%');
  const br=[];
  for(let i=1;i<rc.length;i++){{
    if(roll[i]==null||roll[i-1]==null) continue;
    if(dates[i]<sinceD) continue;
    if(!(CQDIR==='above'? (roll[i-1]<L&&roll[i]>=L) : (roll[i-1]>L&&roll[i]<=L))) continue;
    br.push(i);
  }}
  if(!br.length){{
    Plotly.purge('custfwd'); cf.style.display='none'; tbl.innerHTML=''; CQLAST=null;
    ban.innerHTML='<span style="color:#8B6F47">No session where the '+W+'-day rolling return of <b>'+lbl+'</b> '+dirTxt+(sinceV!=='all'?(' since '+sinceV):'')+'. Current '+W+'-day reading: <b>'+curTxt+'</b> — try a smaller level or the other direction.</span>';
    return;
  }}
  cf.style.display='';
  const byDay=Array.from({{length:H+1}},()=>[]), strands=[], rows=[]; let live=null;
  br.forEach(i=>{{
    const path=[0]; byDay[0].push(0);
    for(let k=1;k<=H;k++){{ if(i+k<rc.length){{const rr=(rc[i+k]/rc[i]-1)*100; path.push(rr); byDay[k].push(rr);}} else break; }}
    strands.push(path); rows.push({{date:dates[i], roll:(roll[i]*100).toFixed(2), path:path}});
    if(i+H>rc.length-1) live={{path:path}};
  }});
  CQLAST={{name:(lbl+'_'+W+'d_roll_'+dirTxt).replace(/[^A-Za-z0-9_.+-]/g,'_'), rows:rows}};
  const xs=[...Array(H+1).keys()];
  const med=xs.map(k=>{{const x=_med(byDay[k]);return x==null?null:+x.toFixed(2);}});
  const p25=xs.map(k=>{{const x=_pctl(byDay[k],25);return x==null?null:+x.toFixed(2);}});
  const p75=xs.map(k=>{{const x=_pctl(byDay[k],75);return x==null?null:+x.toFixed(2);}});
  let sd=strands; if(sd.length>40){{sd=[];for(let j=0;j<40;j++)sd.push(strands[Math.round(j*(strands.length-1)/39)]);}}
  const tr=[];
  sd.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.34)':'rgba(192,57,43,0.34)',width:1.1}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:p75.concat(p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:med,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  const me=med[med.length-1];
  tr.push({{x:[H],y:[me],type:'scatter',mode:'markers+text',marker:{{color:'#2C1A0A',size:8}},text:['  median '+(me>=0?'+':'')+me+'%'],textposition:'middle right',textfont:{{size:11,color:'#2C1A0A'}},hoverinfo:'skip',showlegend:false}});
  if(live) tr.push({{x:xs.slice(0,live.path.length),y:live.path,type:'scatter',mode:'lines',line:{{color:ACC,width:3}},hovertemplate:'live %{{x}}: %{{y}}%<extra></extra>',showlegend:false}});
  Plotly.react('custfwd',tr,{{height:400,margin:{{l:54,r:72,t:50,b:42}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:lbl+' — forward ratio returns after the '+W+'-day rolling return '+dirTxt+' · n='+br.length+(sinceV!=='all'?(' since '+sinceV):''),font:{{size:12.5}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,H],zeroline:false}},
    yaxis:{{title:'Ratio return from breach (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},showlegend:false,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]
  }},{{displayModeBar:false,responsive:true}});
  let r2=''; [5,10,21,30].forEach(h=>{{const arr=byDay[h]; if(!arr||!arr.length)return;
    const m=_med(arr),w=arr.filter(x=>x>0).length/arr.length*100,lo=_pctl(arr,25),hi=_pctl(arr,75),c=v=>v==null?'#6B778C':(v>0?'#00875A':'#C0392B');
    r2+='<tr><td><b>'+h+' sessions</b></td><td style="text-align:right">'+arr.length+'</td><td style="text-align:right;font-weight:700;color:'+c(m)+'">'+(m>0?'+':'')+m.toFixed(2)+'%</td><td style="text-align:right">'+w.toFixed(0)+'%</td><td style="text-align:right;color:#8B6F47">'+lo.toFixed(2)+'% / '+hi.toFixed(2)+'%</td></tr>';}});
  tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Horizon</th><th>n</th><th>Median</th><th>Win%</th><th>25th / 75th</th></tr></thead><tbody>'+r2+'</tbody></table>';
  const m30=_med(byDay[30]), w30=byDay[30].length?byDay[30].filter(x=>x>0).length/byDay[30].length*100:null;
  ban.innerHTML='<div style="font-size:12.5px;line-height:1.55">The '+W+'-day rolling return of <b>'+lbl+'</b> '+dirTxt+' <b>'+br.length+'</b> time'+(br.length===1?'':'s')+(sinceV!=='all'?(' since '+sinceV):'')+
    (m30!=null?('. Median ratio return by session 30: <b style="color:'+(m30>0?'#00875A':'#C0392B')+'">'+(m30>0?'+':'')+m30.toFixed(2)+'%</b> (win '+w30.toFixed(0)+'%).'):'.')+
    ' Current '+W+'-day reading: <b>'+curTxt+'</b>'+(live?' · the indigo line is the most recent, still-developing instance.':'')+'</div>';
}}
// ── Pair Explorer query (rolling-return breach study on the selected curated pair) ──
function setEQD(d,btn){{EQDIR=d;document.querySelectorAll('#eq-box .cqbtn[data-d]').forEach(x=>x.classList.remove('cqon'));btn.classList.add('cqon');drawExpQuery();}}
function exportExpQuery(){{
  if(!EQLAST||!EQLAST.rows.length){{alert('Run a query that has at least one breach first.');return;}}
  let csv='breach_date,roll_at_breach_pct,'+Array.from({{length:30}},(_,k)=>'fwd_'+(k+1)).join(',')+'\\n';
  EQLAST.rows.forEach(r=>{{csv+=r.date+','+r.roll+','+r.path.slice(1).map(x=>x.toFixed(3)).join(',')+'\\n';}});
  _dl(EQLAST.name+'.csv',csv);
}}
function drawExpQuery(){{
  const key=document.getElementById('psel').value, rc=RC[key];
  const cf=document.getElementById('eqfwd'), ban=document.getElementById('eqBanner'), tbl=document.getElementById('eq-tbl');
  if(!cf) return;
  if(!rc){{Plotly.purge('eqfwd');cf.style.display='none';tbl.innerHTML='';ban.innerHTML='';EQLAST=null;return;}}
  const dates=DATES, lbl=PLBL[key];
  const W=parseInt(document.getElementById('eqW').value)||10;
  const mag=Math.abs(parseFloat(document.getElementById('eqL').value)||0);
  const L=EQDIR==='above'? mag/100 : -mag/100, H=30;
  const sinceV=document.getElementById('eqSince').value;
  const sinceD=(sinceV&&sinceV!=='all')? sinceV+'-01-01' : '0000';
  const dirTxt=EQDIR==='above'?('rises above +'+mag+'%'):('falls below −'+mag+'%');
  const roll=new Array(rc.length).fill(null);
  for(let i=W;i<rc.length;i++){{ if(rc[i]!=null&&rc[i-W]!=null&&rc[i-W]!==0) roll[i]=rc[i]/rc[i-W]-1; }}
  let curR=null; for(let i=roll.length-1;i>=0;i--){{if(roll[i]!=null){{curR=roll[i]*100;break;}}}}
  const curTxt=curR==null?'—':((curR>=0?'+':'')+curR.toFixed(1)+'%');
  const br=[];
  for(let i=1;i<rc.length;i++){{
    if(roll[i]==null||roll[i-1]==null) continue;
    if(dates[i]<sinceD) continue;
    if(!(EQDIR==='above'? (roll[i-1]<L&&roll[i]>=L) : (roll[i-1]>L&&roll[i]<=L))) continue;
    br.push(i);
  }}
  if(!br.length){{
    Plotly.purge('eqfwd'); cf.style.display='none'; tbl.innerHTML=''; EQLAST=null;
    ban.innerHTML='<span style="color:#8B6F47">No session where the '+W+'-day rolling return of <b>'+lbl+'</b> '+dirTxt+(sinceV!=='all'?(' since '+sinceV):'')+'. Current '+W+'-day reading: <b>'+curTxt+'</b> — try a smaller level or the other direction.</span>';
    return;
  }}
  cf.style.display='';
  const byDay=Array.from({{length:H+1}},()=>[]), strands=[], rows=[]; let live=null;
  br.forEach(i=>{{
    const path=[0]; byDay[0].push(0);
    for(let k=1;k<=H;k++){{ if(i+k<rc.length){{const rr=(rc[i+k]/rc[i]-1)*100; path.push(rr); byDay[k].push(rr);}} else break; }}
    strands.push(path); rows.push({{date:dates[i], roll:(roll[i]*100).toFixed(2), path:path}});
    if(i+H>rc.length-1) live={{path:path}};
  }});
  EQLAST={{name:(lbl+'_'+W+'d_roll_'+dirTxt).replace(/[^A-Za-z0-9_.+-]/g,'_'), rows:rows}};
  const xs=[...Array(H+1).keys()];
  const med=xs.map(k=>{{const x=_med(byDay[k]);return x==null?null:+x.toFixed(2);}});
  const p25=xs.map(k=>{{const x=_pctl(byDay[k],25);return x==null?null:+x.toFixed(2);}});
  const p75=xs.map(k=>{{const x=_pctl(byDay[k],75);return x==null?null:+x.toFixed(2);}});
  let sd=strands; if(sd.length>40){{sd=[];for(let j=0;j<40;j++)sd.push(strands[Math.round(j*(strands.length-1)/39)]);}}
  const tr=[];
  sd.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.34)':'rgba(192,57,43,0.34)',width:1.1}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:p75.concat(p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:med,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  const me=med[med.length-1];
  tr.push({{x:[H],y:[me],type:'scatter',mode:'markers+text',marker:{{color:'#2C1A0A',size:8}},text:['  median '+(me>=0?'+':'')+me+'%'],textposition:'middle right',textfont:{{size:11,color:'#2C1A0A'}},hoverinfo:'skip',showlegend:false}});
  if(live) tr.push({{x:xs.slice(0,live.path.length),y:live.path,type:'scatter',mode:'lines',line:{{color:ACC,width:3}},hovertemplate:'live %{{x}}: %{{y}}%<extra></extra>',showlegend:false}});
  Plotly.react('eqfwd',tr,{{height:400,margin:{{l:54,r:72,t:50,b:42}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:lbl+' — forward ratio returns after the '+W+'-day rolling return '+dirTxt+' · n='+br.length+(sinceV!=='all'?(' since '+sinceV):''),font:{{size:12.5}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,H],zeroline:false}},
    yaxis:{{title:'Ratio return from breach (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},showlegend:false,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]
  }},{{displayModeBar:false,responsive:true}});
  let r2=''; [5,10,21,30].forEach(h=>{{const arr=byDay[h]; if(!arr||!arr.length)return;
    const m=_med(arr),w=arr.filter(x=>x>0).length/arr.length*100,lo=_pctl(arr,25),hi=_pctl(arr,75),c=v=>v==null?'#6B778C':(v>0?'#00875A':'#C0392B');
    r2+='<tr><td><b>'+h+' sessions</b></td><td style="text-align:right">'+arr.length+'</td><td style="text-align:right;font-weight:700;color:'+c(m)+'">'+(m>0?'+':'')+m.toFixed(2)+'%</td><td style="text-align:right">'+w.toFixed(0)+'%</td><td style="text-align:right;color:#8B6F47">'+lo.toFixed(2)+'% / '+hi.toFixed(2)+'%</td></tr>';}});
  tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Horizon</th><th>n</th><th>Median</th><th>Win%</th><th>25th / 75th</th></tr></thead><tbody>'+r2+'</tbody></table>';
  const m30=_med(byDay[30]), w30=byDay[30].length?byDay[30].filter(x=>x>0).length/byDay[30].length*100:null;
  ban.innerHTML='<div style="font-size:12.5px;line-height:1.55">The '+W+'-day rolling return of <b>'+lbl+'</b> '+dirTxt+' <b>'+br.length+'</b> time'+(br.length===1?'':'s')+(sinceV!=='all'?(' since '+sinceV):'')+
    (m30!=null?('. Median ratio return by session 30: <b style="color:'+(m30>0?'#00875A':'#C0392B')+'">'+(m30>0?'+':'')+m30.toFixed(2)+'%</b> (win '+w30.toFixed(0)+'%).'):'.')+
    ' Current '+W+'-day reading: <b>'+curTxt+'</b>'+(live?' · the indigo line is the most recent, still-developing instance.':'')+'</div>';
}}
// ── Print any chart as a branded, client-headed one-pager (firm banner from the advisor chrome) ──
async function printChart(divId,subId){{
  const gd=document.getElementById(divId);
  if(!gd||!gd.data||!gd.data.length){{alert('Run a study first, then print.');return;}}
  let png; try{{ png=await Plotly.toImage(gd,{{format:'png',width:1120,height:600,scale:2}}); }}catch(e){{alert('Could not render the chart image.');return;}}
  const firm=(window.__brandLine||'AlphaQuery Intelligence');
  const acc=((window.__TENANT&&window.__TENANT.accent)||'#0E2340');
  const ttl=((gd.layout&&gd.layout.title&&gd.layout.title.text)||'').replace(/<[^>]+>/g,'');
  const sub=subId?((document.getElementById(subId)||{{}}).innerText||''):'';
  const d=new Date(), today=d.getFullYear()+'-'+('0'+(d.getMonth()+1)).slice(-2)+'-'+('0'+d.getDate()).slice(-2);
  const forFirm=window.__brandFirm?(' for '+window.__brandFirm):'';
  const w=window.open('','_blank','width=1000,height=780');
  if(!w){{alert('Allow pop-ups for this site to print the chart.');return;}}
  w.document.write('<!doctype html><html><head><meta charset=utf-8><title>'+firm+' — chart</title>'+
    '<style>*{{margin:0;box-sizing:border-box}}body{{font-family:Inter,Arial,Helvetica,sans-serif;color:#1A1508;padding:26px}}'+
    '.bnr{{background:'+acc+';color:#fff;padding:14px 20px;border-radius:8px;display:flex;justify-content:space-between;align-items:center}}'+
    '.bnr .f{{font-size:19px;font-weight:800;letter-spacing:.2px}}.bnr .d{{font-size:12px;opacity:.85}}'+
    '.tt{{font-size:14px;font-weight:700;margin:16px 2px 10px}}img{{width:100%;border:1px solid #E4DCC9;border-radius:6px}}'+
    '.sb{{font-size:12px;color:#6A5F4A;margin:9px 2px 0;line-height:1.5}}'+
    '.dc{{font-size:10.5px;color:#8A7C63;margin-top:16px;border-top:1px solid #E4DCC9;padding-top:10px;line-height:1.5}}'+
    '@media print{{body{{padding:6px}}}}</style></he'+'ad><bo'+'dy>'+
    '<div class=bnr><div class=f>'+firm+'</div><div class=d>Prepared '+today+'</div></div>'+
    '<div class=tt>'+ttl+'</div><img src="'+png+'">'+
    (sub?('<div class=sb>'+sub+'</div>'):'')+
    '<div class=dc>For educational purposes only. Not investment advice or a recommendation. Prepared by AlphaQuery Intelligence'+forFirm+'. Past performance does not guarantee future results.</div>'+
    '<scr'+'ipt>window.onload=function(){{setTimeout(function(){{window.focus();window.print();}},300);}}</scr'+'ipt>'+
    '</bo'+'dy></html>');
  w.document.close();
}}
// ── Benchmark Conditioning: use the custom spread as a SIGNAL, a chosen benchmark as the OUTCOME ──
// ── Regime Lab: a vol/correlation SIGNAL -> index/factor BENCHMARK forward study ──
function _signalSeries(rc,av,bv,sig,win){{
  if(sig==='dist'){{const m=_sma(rc,win);return rc.map((v,i)=>m[i]?v/m[i]-1:null);}}
  if(sig==='roll'){{const w=win;return rc.map((v,i)=>i>=w?v/rc[i-w]-1:null);}}
  const w=win||63, rA=av.map((v,i)=>i?v/av[i-1]-1:null), rB=bv.map((v,i)=>i?v/bv[i-1]-1:null), o=new Array(rc.length).fill(null);
  for(let i=w;i<rc.length;i++){{ let sa=0,sb=0; for(let k=i-w+1;k<=i;k++){{sa+=rA[k];sb+=rB[k];}}
    const ma=sa/w,mb=sb/w; let cov=0,va=0,vb=0;
    for(let k=i-w+1;k<=i;k++){{const da=rA[k]-ma,db=rB[k]-mb;cov+=da*db;va+=da*da;vb+=db*db;}}
    o[i]=(va>0&&vb>0)?cov/Math.sqrt(va*vb):null; }}
  return o;
}}
function setRL(k,v,btn){{RLST[k]=v;[...btn.parentNode.children].forEach(x=>x.classList.remove('cqon'));btn.classList.add('cqon');if(k==='sig')_rlWinFill();runRegime();}}
function _rlWinFill(){{
  const sel=document.getElementById('rlWin'), sig=RLST.sig;
  const opts = sig==='dist'?[21,65,200] : sig==='roll'?[10,21,65,130] : [63];
  const def = sig==='dist'?65 : sig==='roll'?21 : 63;
  sel.innerHTML=opts.map(o=>'<option value="'+o+'"'+(o===def?' selected':'')+'>'+o+'d</option>').join('');
  RLST.win=def;
}}
function rlSetWin(){{ RLST.win=parseInt(document.getElementById('rlWin').value)||65; runRegime(); }}
function rlRefresh(){{ runRegime(); }}
function _rlSet(id,t){{ const s=document.getElementById(id); if(![...s.options].some(o=>o.value===t)){{ const o=document.createElement('option'); o.value=t; o.textContent=t; s.appendChild(o); }} s.value=t; }}
async function rlLoadSignal(){{
  const a=document.getElementById('rlA').value, b=document.getElementById('rlB').value;
  const ban=document.getElementById('rlBanner');
  if(!a||!b) return;
  if(a===b){{ ban.innerHTML='<span style="color:#8B6F47">Pick two different symbols for the signal spread.</span>'; return; }}
  ban.innerHTML='Loading '+a+' / '+b+'…';
  let A,B; try{{[A,B]=await Promise.all([getSeries(a),getSeries(b)]);}}catch(e){{ban.innerHTML='<b style="color:#C0392B">'+e.message+'</b>';return;}}
  const al=alignRatio(A,B);
  if(al.rc.length<260){{ban.innerHTML='<b style="color:#C0392B">Only '+al.rc.length+' overlapping sessions for '+a+' / '+b+'.</b>';return;}}
  REGIME_SERIES={{dates:al.dates, rc:al.rc, av:al.av, bv:al.bv, lbl:a+' / '+b}};
  runRegime();
}}
function initRegime(){{ if(!REGIME_SERIES) rlLoadSignal(); }}
function toRegime(){{
  if(!CUST_LAST) return;
  _rlSet('rlA',CUST_LAST.a); _rlSet('rlB',CUST_LAST.b);
  const rb=[...document.querySelectorAll('.aq-tab')].find(x=>(x.getAttribute('onclick')||'').indexOf("'regime'")>=0);
  show('regime', rb); rlLoadSignal();
}}
function _ord(n){{var a=Math.abs(Math.round(+n))%100;if(a>=11&&a<=13)return 'th';var b=a%10;return b===1?'st':b===2?'nd':b===3?'rd':'th';}}
async function runRegime(){{
  if(!REGIME_SERIES) return;
  const rc=REGIME_SERIES.rc, dates=REGIME_SERIES.dates, av=REGIME_SERIES.av, bv=REGIME_SERIES.bv, lbl=REGIME_SERIES.lbl;
  const cf=document.getElementById('rlchart'), ban=document.getElementById('rlBanner'), tbl=document.getElementById('rl-tbl'), stt=document.getElementById('rlState');
  const H=parseInt(document.getElementById('rlHz').value)||21, win=RLST.win||65;
  const since=document.getElementById('rlSince').value, sinceOK=d=>since==='all'||d>=since;
  const benchT=(document.getElementById('rlBench').value||'SPY').toUpperCase().trim();
  ban.innerHTML='Loading '+benchT+'…';
  let Bs; try{{ Bs=await getSeries(benchT); }}catch(e){{ ban.innerHTML='<b style="color:#C0392B">'+e.message+'</b>'; Plotly.purge('rlchart'); cf.style.display='none'; tbl.innerHTML=''; stt.innerHTML=''; return; }}
  const mb=new Map(); for(let i=0;i<Bs.dates.length;i++){{if(Bs.close[i]!=null) mb.set(Bs.dates[i],Bs.close[i]);}}
  const target=dates.map(d=>{{const x=mb.get(d);return x==null?null:x;}});
  const sig=_signalSeries(rc,av,bv,RLST.sig,win), Nt=rc.length, valid=new Array(Nt).fill(false);
  for(let i=0;i<Nt;i++) valid[i]=(sig[i]!=null && i+H<Nt && target[i]!=null && target[i+H]!=null && sinceOK(dates[i]));
  const pool=[]; for(let i=0;i<Nt;i++) if(valid[i]) pool.push(sig[i]);
  const SW={{dist:'distance from '+win+'d MA',roll:win+'d rolling return',corr:win+'d correlation'}}[RLST.sig];
  if(pool.length<50){{ ban.innerHTML='<span style="color:#8B6F47">Not enough overlapping history for this signal / benchmark'+(since!=='all'?' since '+since:'')+' &mdash; try an earlier start point.</span>'; Plotly.purge('rlchart'); Plotly.purge('rlSignal'); cf.style.display='none'; document.getElementById('rlSignal').style.display='none'; tbl.innerHTML=''; stt.innerHTML=''; return; }}
  let curV=null,curD=null; for(let i=Nt-1;i>=0;i--){{if(sig[i]!=null){{curV=sig[i];curD=dates[i];break;}}}}
  const srt=pool.slice().sort((x,y)=>x-y); let rank=0; for(let i=0;i<srt.length;i++){{if(srt[i]<=curV)rank++;}} const pctile=Math.round(rank/srt.length*100);
  const dir = pctile>=50 ? 'hi' : 'lo', DW=dir==='hi'?'rich/high':'cheap/low';   // auto-resolve to the nearer extreme (no manual toggle)
  const thr=dir==='hi'?_pctl(pool,90):_pctl(pool,10);
  const firing=curV!=null&&(dir==='hi'?curV>=thr:curV<=thr);
  stt.innerHTML=(firing
    ? '<span style="color:#C0392B;font-weight:800">● FIRING NOW</span> &mdash; <b>'+lbl+'</b> '+SW+' is in its <b>'+DW+' decile</b> as of '+curD+' (~'+pctile+_ord(pctile)+' pctile).'
    : '<span style="color:#8B6F47;font-weight:700">○ not at an extreme</span> &mdash; <b>'+lbl+'</b> '+SW+' is ~'+pctile+_ord(pctile)+' pctile as of '+curD+' (extreme = '+(dir==='hi'?'≥90th':'≤10th')+').');
  // construct chart: the ratio spread + the signal construct over time, with the conditioning decile marked
  const sc=document.getElementById('rlSignal'); sc.style.display='';
  const isCorr=RLST.sig==='corr', sScale=v=>v==null?null:(isCorr?v:v*100);
  const sigDisp=sig.map(sScale), thrDisp=isCorr?thr:thr*100, curDisp=isCorr?curV:curV*100;
  Plotly.react('rlSignal',[
    {{x:dates,y:rc,type:'scatter',mode:'lines',name:lbl+' (ratio)',yaxis:'y2',line:{{color:'#C8B79A',width:1}},hoverinfo:'skip'}},
    {{x:dates,y:sigDisp,type:'scatter',mode:'lines',name:SW,line:{{color:ACC,width:1.6}},fill:'tozeroy',fillcolor:'rgba(101,84,192,0.08)',connectgaps:false,hovertemplate:'%{{x}}: %{{y:.2f}}'+(isCorr?'':'%')+'<extra></extra>'}},
    {{x:[curD],y:[curDisp],type:'scatter',mode:'markers',marker:{{color:ACC,size:9}},showlegend:false,hoverinfo:'skip'}}
  ],{{height:300,margin:{{l:52,r:46,t:44,b:28}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:lbl+' · '+SW+' (indigo) & ratio (grey) · dashed = '+DW+' decile ('+(isCorr?thrDisp.toFixed(2):(thrDisp>=0?'+':'')+thrDisp.toFixed(1)+'%')+')',font:{{size:11.5}}}},
    xaxis:{{gridcolor:'#E8D5B0'}},
    yaxis:{{title:isCorr?'correlation':SW.replace(win+'d ','')+' (%)',ticksuffix:isCorr?'':'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    yaxis2:{{title:'ratio',overlaying:'y',side:'right',showgrid:false}},
    showlegend:false,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:thrDisp,y1:thrDisp,line:{{color:'#C0392B',width:1,dash:'dash'}}}}].concat(
      since==='all'?[]:[{{type:'line',x0:since,x1:since,yref:'paper',y0:0,y1:1,line:{{color:'#8B6F47',width:1,dash:'dot'}}}}])
  }},{{displayModeBar:false,responsive:true}});
  const fwd=i=>{{const p=[0]; for(let k=1;k<=H;k++) p.push(target[i+k]!=null?(target[i+k]/target[i]-1)*100:null); return p;}};
  const trig=[],all=[]; for(let i=0;i<Nt;i++){{ if(!valid[i])continue; all.push(i); if(dir==='hi'?sig[i]>=thr:sig[i]<=thr) trig.push(i); }}
  const byC=Array.from({{length:H+1}},()=>[]), byB=Array.from({{length:H+1}},()=>[]), strands=[];
  trig.forEach(i=>{{const p=fwd(i);strands.push(p);p.forEach((x,k)=>{{if(x!=null)byC[k].push(x);}});}});
  all.forEach(i=>{{const p=fwd(i);p.forEach((x,k)=>{{if(x!=null)byB[k].push(x);}});}});
  const xs=[...Array(H+1).keys()];
  const cMed=xs.map(k=>_med(byC[k])), cP25=xs.map(k=>_pctl(byC[k],25)), cP75=xs.map(k=>_pctl(byC[k],75)), bMed=xs.map(k=>_med(byB[k]));
  cf.style.display='';
  let sd=strands; if(sd.length>36){{sd=[];for(let j=0;j<36;j++)sd.push(strands[Math.round(j*(strands.length-1)/35)]);}}
  const tr=[];
  sd.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs,y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:1}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:cP75.concat(cP25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(101,84,192,0.10)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:bMed,type:'scatter',mode:'lines',name:'baseline',line:{{color:'#7C6A9E',width:2,dash:'dash'}},hovertemplate:'baseline %{{x}}: %{{y}}%<extra></extra>'}});
  tr.push({{x:xs,y:cMed,type:'scatter',mode:'lines',name:'conditioned',line:{{color:ACC,width:2.8}},hovertemplate:'conditioned %{{x}}: %{{y}}%<extra></extra>'}});
  const cH=cMed[H], bH=bMed[H];
  Plotly.react('rlchart',tr,{{height:410,margin:{{l:56,r:22,t:52,b:42}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:benchT+' — forward returns after '+lbl+' '+SW+' in its '+DW+' decile · n='+trig.length,font:{{size:12.5}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,H],zeroline:false}},
    yaxis:{{title:benchT+' return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    legend:{{orientation:'h',y:1.16,x:1,xanchor:'right',font:{{size:10}}}},showlegend:true,
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]
  }},{{displayModeBar:false,responsive:true}});
  const winC=byC[H].length?byC[H].filter(x=>x>0).length/byC[H].length*100:null, winB=byB[H].length?byB[H].filter(x=>x>0).length/byB[H].length*100:null;
  const edge=(cH!=null&&bH!=null)?cH-bH:null, chip=x=>'<b style="color:'+(x>=0?'#00875A':'#C0392B')+'">'+(x>=0?'+':'')+x.toFixed(2)+'%</b>';
  ban.innerHTML='<div style="font-size:12.5px;line-height:1.55">When <b>'+lbl+'</b> '+SW+' sits in its <b>'+DW+' decile</b> (n=<b>'+trig.length+'</b>), <b>'+benchT+'</b> median return over the next <b>'+H+'</b> sessions is '+chip(cH)+' vs a baseline of '+chip(bH)+' &mdash; edge <b>'+(edge>=0?'+':'')+edge.toFixed(2)+'pp</b> (win '+winC.toFixed(0)+'% vs '+winB.toFixed(0)+'%).</div>';
  let r2=''; [5,10,21,42,63].filter(h=>h<=H).forEach(h=>{{const c=_med(byC[h]),b=_med(byB[h]); if(c==null||b==null)return;
    const e=c-b, w=byC[h].length?byC[h].filter(x=>x>0).length/byC[h].length*100:null, col=x=>x==null?'#6B778C':(x>0?'#00875A':'#C0392B');
    r2+='<tr><td><b>'+h+' sessions</b></td><td style="text-align:right;font-weight:600;color:'+col(c)+'">'+(c>=0?'+':'')+c.toFixed(2)+'%</td><td style="text-align:right;color:#7C6A9E">'+(b>=0?'+':'')+b.toFixed(2)+'%</td><td style="text-align:right;font-weight:700;color:'+col(e)+'">'+(e>=0?'+':'')+e.toFixed(2)+'pp</td><td style="text-align:right">'+(w==null?'—':w.toFixed(0)+'%')+'</td><td style="text-align:right">'+byC[h].length+'</td></tr>';}});
  tbl.innerHTML='<table class="mt" style="font-size:11.5px"><thead><tr><th class="lft">Horizon</th><th>Conditioned</th><th>Baseline</th><th>Edge</th><th>Win%</th><th>n</th></tr></thead><tbody>'+r2+'</tbody></table>';
}}
function show(id,btn){{
  document.querySelectorAll('.aq-section').forEach(s=>s.classList.remove('aq-section-active'));
  document.querySelectorAll('.aq-tab').forEach(b=>b.classList.remove('aq-tab-active'));
  document.getElementById('sec-'+id).classList.add('aq-section-active');
  btn.classList.add('aq-tab-active'); window.dispatchEvent(new Event('resize'));
  if(id==='explorer') drawPH();
  if(id==='fresh') drawFresh();
  if(id==='ask') drawAsk();
  if(id==='custom') initCustom();
  if(id==='regime'){{ initCustom(); initRegime(); }}
}}
function sortT(th){{
  const tbl=th.closest('table'), tb=tbl.tBodies[0], c=+th.dataset.c;
  const asc=th.dataset.asc==='1'?false:true; th.dataset.asc=asc?'1':'0';
  [...tb.rows].sort((a,b)=>{{
    const av=c===0?a.cells[0].innerText.trim():parseFloat(a.cells[c].dataset.v);
    const bv=c===0?b.cells[0].innerText.trim():parseFloat(b.cells[c].dataset.v);
    if(c===0) return asc?av.localeCompare(bv):bv.localeCompare(av);
    return asc?av-bv:bv-av;
  }}).forEach(r=>tb.appendChild(r));
}}
// Landing = Pair Explorer (also handles the Trigger Portal ?p=PAIRKEY deep-link)
(function(){{
  const p=new URLSearchParams(location.search).get('p'), sel=document.getElementById('psel');
  if(p && sel && [...sel.options].some(o=>o.value===p)) sel.value=p;
  const b=[...document.querySelectorAll('.aq-tab')].find(x=>(x.getAttribute('onclick')||'').indexOf("'explorer'")>=0);
  if(b) show('explorer',b);
}})();
</script>
</body></html>"""

# --- fetch-integrity guard #2: don't overwrite a good page with a thin pair set ---
if len(ROWS) < MIN_PAIRS:
    raise SystemExit(
        f"ABORT: only {len(ROWS)} pairs built (need >= {MIN_PAIRS}) — partial fetch. "
        f"Keeping the last good pairs.html untouched; no deploy of a sparse page. Re-run when Yahoo is healthy.")
out = WEB / "pairs.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)")
if top:
    print(f"Most stretched: {top['a']}/{top['b']} Z{zf(top['zc'])} | rich {len(rich)} cheap {len(cheap)} | fresh {len(FRESH)}")
