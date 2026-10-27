"""
Trigger Portal — a standardized signal scanner across products & ratio spreads
==============================================================================
Fires three standardized triggers on every single name AND every ratio spread,
then attaches each instrument's OWN historical forward-return edge so a trigger
becomes a candidate trade idea:

  1. Significant move ≥2σ  — the latest session's return exceeded 2 std-devs
  2. Stretch Z-extreme      — composite MA-distance Z-score ≥ +2 / ≤ −2
  3. 21d Alignment cross    — 21d re-crosses into an already-aligned longer trend

Each row links straight into the deep research (Threshold Lab for singles,
Pair Explorer for ratios), pre-loaded on that instrument.
Data: yfinance daily adjusted close.  Outputs: web/trigger_portal.html
"""
import sys, json
from pathlib import Path
import os
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date,
                              _fwd_detail, _dedup_idx, _scan_fetch, _write_candidates)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"
FWD_H = (5, 21)           # forward-return horizons (sessions)
ZLOOK = 756               # 3y for the composite-Z
XC_GAP, XC_RECENT = 10, 6

# ── single-name universe (mirrors the MA Stretch lab) ────────────────────────
INDEXES = [("SPX","^GSPC"),("NDX","^NDX"),("RTY","^RUT"),("DJIA","^DJI"),
           ("MID","^MID"),("RUA","^RUA"),("OEX","^OEX")]
STOCKS = ["NVDA","MSFT","AAPL","GOOGL","AMZN","META","AVGO","TSLA","BRK-B","LLY",
"JPM","WMT","V","ORCL","MA","NFLX","XOM","COST","JNJ","HD","PG","ABBV","BAC","KO",
"UNH","PLTR","CRM","CVX","TMUS","WFC","CSCO","PM","IBM","ABT","GE","MRK","LIN","AMD",
"NOW","MS","AXP","ISRG","GS","INTU","ACN","DIS","TXN","RTX","QCOM","BKNG","ADBE","CAT",
"T","VZ","PFE","AMGN","SPGI","BSX","UBER","BLK","C","NEE","HON","SYK","TJX","LOW","DHR",
"PGR","GILD","BA","UNP","ETN","ADP","MMC","COP","MU","ADI","LRCX","KLAC","PANW","CRWD",
"ANET","MDT","VRTX","REGN","CB","SCHW","FI","SO","DE","MO","BMY","PLD","DUK","APH","CME",
"ICE","ELV","MCD","KKR"]
ETFS = ["SPY","IVV","VOO","VTI","QQQ","VUG","VEA","IEFA","VTV","BND","AGG","VGT","IWF",
"IJH","VXUS","IEMG","IJR","GLD","VIG","VO","IWM","VWO","XLK","BNDX","SCHD","VB","IWD",
"RSP","VYM","ITOT","IVW","VEU","TLT","VT","MUB","LQD","IWB","QUAL","DIA","XLF","VCSH",
"IXUS","MBB","JEPI","DGRO","USMV","VV","EFA","GOVT","SCHF"]

# ── ratio universe from pairs.csv ────────────────────────────────────────────
def load_pairs():
    f = Path(__file__).parent / "pairs.csv"
    if not f.exists(): return []
    out, seen = [], set()
    for ln in f.read_text(encoding="utf-8-sig").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#"): continue
        p = [x.strip() for x in ln.split(",")]
        if len(p) < 2 or not p[0] or not p[1]: continue
        a, b = p[0].upper(), p[1].upper()
        if a.lower() in ("a","symbol1","long","numerator","leg1"): continue
        if (a, b) in seen: continue
        seen.add((a, b))
        out.append((a, b, p[2] if len(p) > 2 and p[2] else f"{a} vs {b}"))
    return out
PAIRS = load_pairs()

def leg_tickers(x): return [t.strip() for t in x.split("+") if t.strip()]
def legdisp(x):
    ts = leg_tickers(x); return x if len(ts) <= 1 else f"Σ{len(ts)}"
def pkey(a, b): return f"{a}_{b}"

# ── fetch everything ─────────────────────────────────────────────────────────
print("Fetching universe..." + (" [intraday]" if INTRADAY else ""))
syms = set(s for _, s in INDEXES) | set(STOCKS) | set(ETFS)
for a, b, _ in PAIRS:
    for leg in (a, b):
        syms |= set(leg_tickers(leg))
syms = sorted(syms)
px = _scan_fetch(syms, "scan_universe", INTRADAY)["Close"]
if isinstance(px, pd.Series): px = px.to_frame()
asof = px["SPY"].dropna().index[-1] if "SPY" in px.columns else px.dropna(how="all").index[-1]
print(f"Fetched {len(syms)} symbols, asof {asof.date()}")

def leg_series(leg):
    ts = leg_tickers(leg); cols = [px[t] for t in ts if t in px.columns]
    if len(cols) != len(ts): return None
    if len(cols) == 1: return cols[0].dropna()
    df = pd.concat(cols, axis=1).dropna()
    return df.sum(axis=1) if len(df) else None

def ratio_series(a, b):
    sa, sb = leg_series(a), leg_series(b)
    if sa is None or sb is None: return None
    df = pd.concat([sa, sb], axis=1).dropna()
    return (df.iloc[:, 0] / df.iloc[:, 1]) if len(df) > 320 else None

# ── shared trigger maths ─────────────────────────────────────────────────────
def fwd_edge(cv, N, idxs):
    idxs = [i for i in idxs if i < N - 1 - max(FWD_H)]
    out = {"n": len(idxs)}
    for h in FWD_H:
        fr = np.array([cv[i+h]/cv[i]-1 for i in idxs if i+h < N])
        out[f"m{h}"] = round(float(np.median(fr))*100, 2) if len(fr) else None
        out[f"w{h}"] = int(round(float((fr > 0).mean())*100)) if len(fr) else None
    return out

def comp_z(s):
    parts = []
    for m in (21, 65, 200):
        dist = s / s.rolling(m).mean() - 1
        parts.append((dist - dist.rolling(ZLOOK).mean()) / dist.rolling(ZLOOK).std())
    return pd.concat(parts, axis=1).mean(axis=1)

def align_idx(s):
    d21 = (s/s.rolling(21).mean()-1).values
    d65 = (s/s.rolling(65).mean()-1).values
    d200 = (s/s.rolling(200).mean()-1).values
    up_al = (d65 > 0) & (d200 > 0); dn_al = (d65 < 0) & (d200 < 0)
    up, dn = [], []
    for i in range(1, len(s)):
        if np.isnan(d200[i]) or np.isnan(d21[i]) or np.isnan(d21[i-1]): continue
        if d21[i-1] < 0 and d21[i] >= 0 and up_al[i]: up.append(i)
        if d21[i-1] > 0 and d21[i] <= 0 and dn_al[i]: dn.append(i)
    def dd(x):
        o, last = [], -10**9
        for i in x:
            if i - last >= XC_GAP: o.append(i); last = i
        return o
    return dd(up), dd(dn)

def since_true(arr):
    """sessions since a boolean array entered its current True run (0 = just entered); None if not True now."""
    if len(arr) == 0 or not arr[-1]:
        return None
    i = len(arr) - 1
    while i > 0 and arr[i-1]:
        i -= 1
    return len(arr) - 1 - i

def _dedup(x, gap):
    o, last = [], -10**9
    for i in x:
        if i - last >= gap:
            o.append(i); last = i
    return o

def eval_inst(s, disp, cls, href):
    s = s.dropna()
    if len(s) < 340: return []
    cv = s.values; N = len(cv); out = []
    dates = [d.strftime("%Y-%m-%d") for d in s.index]
    _ret = np.diff(cv) / cv[:-1]
    _vol = float(np.nanstd(_ret[-21:])) if len(_ret) >= 21 else (float(np.nanstd(_ret)) if len(_ret) else 0.0)
    _pxnow = float(cv[-1])
    def add(trig, direction, reading, idxs, since):
        ev = _dedup_idx(list(idxs), 5)                        # distinct events
        e = fwd_edge(cv, N, ev); detail = _fwd_detail(cv, N, ev, dates)
        m21, w21, n = e.get("m21"), e.get("w21"), e["n"]
        samp = min(n, 50) / 50.0
        conv = abs((w21 if w21 is not None else 50) - 50) / 50.0
        escore = round(abs(m21 or 0) * samp * (0.5 + 0.5 * conv), 2)      # edge strength (magnitude)
        trade = "long" if (m21 or 0) > 0 else ("short" if (m21 or 0) < 0 else "")
        out.append(dict(inst=disp, cls=cls, trig=trig, dir=direction, reading=reading,
                        n=n, m5=e.get("m5"), w5=e.get("w5"), m21=m21, w21=w21,
                        since=(since if since is not None else 0), fresh=(since == 0),
                        trade=trade, escore=escore, href=href, spag=detail,
                        px=round(_pxnow, 4), vol=round(_vol, 5)))
    d21 = s / s.rolling(21).mean() - 1
    d21v = d21.values
    d65v = (s / s.rolling(65).mean() - 1).values
    d200v = (s / s.rolling(200).mean() - 1).values

    # (Single-session & multi-day ≥2σ moves live in the Large Movers scanner.)
    # 1) composite Z-extreme (current state; 'since' = how long it's been extreme)
    zc = comp_z(s); cur = float(zc.iloc[-1]) if pd.notna(zc.iloc[-1]) else None
    if cur is not None and abs(cur) >= 2:
        zvv = zc.values; mask = zvv >= 2 if cur > 0 else zvv <= -2
        cond = np.where(np.isnan(zvv), False, (zvv >= 2) if cur > 0 else (zvv <= -2))
        add("Stretch Z-extreme", "overbought" if cur > 0 else "oversold", f"Z {cur:+.1f}",
            list(np.where(mask)[0]), since_true(cond))

    # raw 21d crosses
    up_al = (d65v > 0) & (d200v > 0); dn_al = (d65v < 0) & (d200v < 0)
    cu = [i for i in range(1, N) if not np.isnan(d21v[i]) and not np.isnan(d21v[i-1]) and d21v[i-1] < 0 and d21v[i] >= 0]
    cd = [i for i in range(1, N) if not np.isnan(d21v[i]) and not np.isnan(d21v[i-1]) and d21v[i-1] > 0 and d21v[i] <= 0]

    # 3) 21d alignment cross (aligned; last XC_RECENT sessions)
    for side, lst in (("up", _dedup([i for i in cu if up_al[i]], XC_GAP)),
                      ("dn", _dedup([i for i in cd if dn_al[i]], XC_GAP))):
        if lst and lst[-1] >= N - XC_RECENT:
            since = N - 1 - lst[-1]
            add("21d Alignment cross", "reclaim" if side == "up" else "loss",
                f"crossed {since}d ago", lst, since)

    # 4) Fresh 21d cross (raw, last 2 sessions, NOT alignment-qualified)
    for side, lst in (("up", _dedup(cu, 5)), ("dn", _dedup(cd, 5))):
        if lst and lst[-1] >= N - 3:
            i = lst[-1]
            if (up_al[i] if side == "up" else dn_al[i]):
                continue                       # already an alignment cross
            since = N - 1 - i
            add("Fresh 21d cross", "up" if side == "up" else "down",
                f"crossed {since}d ago", lst, since)

    # 5) Decile extreme (21d distance in the top / bottom 10% of its own history)
    dd = d21.dropna().values
    if len(dd) >= 260:
        curd = float(dd[-1]); p10 = np.percentile(dd, 10); p90 = np.percentile(dd, 90)
        if curd >= p90 or curd <= p10:
            hi = curd >= p90; start = N - len(dd)
            mask = dd >= p90 if hi else dd <= p10
            idxs = [start + j for j in np.where(mask)[0]]
            cond = np.zeros(N, dtype=bool); cond[start:] = mask
            add("Decile extreme", "overbought ext" if hi else "oversold ext",
                f"{curd*100:+.1f}% vs 21d · {'top' if hi else 'bottom'} 10%",
                idxs, since_true(cond))
    return out

# ── scan ─────────────────────────────────────────────────────────────────────
print("Scanning single names...")
ROWS = []
def _px(sym): return px[sym].dropna() if sym in px.columns else None
for code, sym in INDEXES:
    s = _px(sym);  s is not None and ROWS.extend(eval_inst(s, code, "Index", f"ma_stretch.html?t={code}"))
for t in STOCKS:
    s = _px(t);    s is not None and ROWS.extend(eval_inst(s, t, "Stock", f"ma_stretch.html?t={t}"))
for t in ETFS:
    s = _px(t);    s is not None and ROWS.extend(eval_inst(s, t, "ETF", f"ma_stretch.html?t={t}"))
print("Scanning ratio spreads...")
for a, b, label in PAIRS:
    s = ratio_series(a, b)
    if s is not None:
        disp = f"{legdisp(a)}/{legdisp(b)}"
        ROWS.extend(eval_inst(s, disp, "Ratio", f"pairs.html?p={pkey(a,b)}"))

# sort: strongest historical edge first (fresh-today gets a small nudge up)
ROWS.sort(key=lambda r: -((r["escore"] or 0) + (2.0 if r["fresh"] else 0)))
for _i, _r in enumerate(ROWS): _r["_i"] = _i
counts = {}
for r in ROWS: counts[r["trig"]] = counts.get(r["trig"], 0) + 1
n_new = sum(1 for r in ROWS if r["fresh"])
print(f"Active triggers: {len(ROWS)}  |  {n_new} new today  |  " +
      " · ".join(f"{k.split(' ')[0]}:{v}" for k, v in counts.items()))

# emit candidates for the STORM Book portfolio builder
_write_candidates("portal", [dict(
    inst=r["inst"], cls=r["cls"], trade=r["trade"], signal=f'{r["trig"]} · {r["reading"]}',
    n=r["n"], m5=r["m5"], w5=r["w5"], m21=r["m21"], w21=r["w21"], escore=r["escore"],
    px=r["px"], vol=r["vol"], href=r["href"], fresh=r["fresh"], spag=r["spag"])
    for r in ROWS if r["trade"] and (r["n"] or 0) >= 4 and (r["escore"] or 0) > 0])

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "Trigger Portal")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; as of {updated} &middot; computed off the live (delayed) price; signals confirm at the close</div>'
                   if INTRADAY else '')
n_single = sum(1 for r in ROWS if r["cls"] != "Ratio")
n_ratio  = sum(1 for r in ROWS if r["cls"] == "Ratio")
chrome_hdr = _aq_chrome_header("Trigger Portal — Standardized Signal Scanner",
    f"Four standardized triggers across {len(STOCKS)+len(ETFS)+len(INDEXES)} products &amp; {len(PAIRS)} ratio spreads, "
    f"each with its own historical forward-return edge · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Triggers: composite MA-distance Z ≥ ±2 · decile extreme · 21d alignment cross · fresh 21d cross · "
    "(2σ single- &amp; multi-session moves live in the Large Movers scanner) · Edge score = forward-return size × win conviction × sample · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Active triggers", f"{len(ROWS)}", f"{n_single} products · {n_ratio} spreads", "navy"),
    card("🆕 New today", f"{n_new}", "fired on the latest session", "navy"),
    card("Z-extreme / Decile", f"{counts.get('Stretch Z-extreme',0)} / {counts.get('Decile extreme',0)}", "overbought / oversold", "navy"),
    card("21d crosses", f"{counts.get('21d Alignment cross',0)+counts.get('Fresh 21d cross',0)}", "alignment + fresh", "navy"),
])
trig_json = json.dumps(ROWS, separators=(",", ":"))

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Trigger Portal</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}}
.wrap{{max-width:1400px;margin:0 auto;padding:16px}}
.bar{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;padding:10px 12px}}
.fb{{font-size:11px;font-weight:600;padding:4px 11px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:16px;cursor:pointer}}
.fb:hover{{background:#F0E6D3}}
.fbon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.sep{{width:1px;height:20px;background:#E8D5B0;margin:0 4px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1000px}}
table.tp{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.tp th{{background:#2C1A0A;color:#F5DEB3;padding:8px 9px;font-size:10px;font-weight:700;cursor:pointer;white-space:nowrap;text-align:right;position:sticky;top:0}}
table.tp th.lft{{text-align:left}}
table.tp th:hover{{background:#3C2A1A}}
table.tp td{{padding:6px 9px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.tp td.lft{{text-align:left}}
table.tp tr:hover td{{background:#FBF6EC}}
.pill{{font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:10px;white-space:nowrap}}
.tag-cls{{background:#EFE7D6;color:#7A5F45}}
.go{{font-weight:700;color:{ACCENT}}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">A live scan of the whole universe for <b>four standardized triggers</b> — a composite MA-distance Z-extreme, a decile extreme, and the 21-day alignment &amp; fresh crosses. <i>(2σ single- and multi-day moves have their own home in the <a href="large_movers.html">📊 Large Movers</a> scanner.)</i> Every hit carries <b>that instrument's own historical forward-return edge</b> (median &amp; win-rate 5 and 21 sessions after the same trigger). The <b>Edge ★ score</b> ranks by edge size × win-conviction × sample, and the <b>Trade</b> column takes its direction from the edge itself — not the textbook bias (so an overbought name whose history keeps rising reads <b>▲ Long</b>, not "fade"). <b>🆕 = fired on the latest session</b> (toggle "New today"). Default-sorted by Edge; <b>click any row</b> to open the deep research pre-loaded on that name.</div>
  <div class="bar">
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Trigger:</span>
    <button class="fb fbon" data-t="all" onclick="setF('trig','all',this)">All</button>
    <button class="fb" data-t="Stretch Z-extreme" onclick="setF('trig','Stretch Z-extreme',this)">↕ Z-extreme</button>
    <button class="fb" data-t="Decile extreme" onclick="setF('trig','Decile extreme',this)">▚ Decile</button>
    <button class="fb" data-t="21d Alignment cross" onclick="setF('trig','21d Alignment cross',this)">✚ Alignment</button>
    <button class="fb" data-t="Fresh 21d cross" onclick="setF('trig','Fresh 21d cross',this)">↗ Fresh cross</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Class:</span>
    <button class="fb fbon" data-c="all" onclick="setF('cls','all',this)">All</button>
    <button class="fb" data-c="single" onclick="setF('cls','single',this)">Products</button>
    <button class="fb" data-c="Ratio" onclick="setF('cls','Ratio',this)">Ratio</button>
    <span class="sep"></span>
    <button class="fb" id="newbtn" onclick="toggleNew(this)">🆕 New today</button>
    <span id="cnt" style="margin-left:auto;font-size:11px;color:#8B6F47"></span>
  </div>
  <div style="overflow-x:auto"><table class="tp" id="tbl"><thead><tr>
    <th class="lft" onclick="sortT(this)" data-c="0">Instrument</th>
    <th class="lft" onclick="sortT(this)" data-c="1">Class</th>
    <th class="lft" onclick="sortT(this)" data-c="2">Trigger</th>
    <th onclick="sortT(this)" data-c="3">New</th>
    <th class="lft" onclick="sortT(this)" data-c="4">Read</th>
    <th class="lft" onclick="sortT(this)" data-c="5">Trade (from edge)</th>
    <th onclick="sortT(this)" data-c="6">n</th>
    <th onclick="sortT(this)" data-c="7">5d med</th>
    <th onclick="sortT(this)" data-c="8">21d med</th>
    <th onclick="sortT(this)" data-c="9">21d win</th>
    <th onclick="sortT(this)" data-c="10">Edge ★</th>
    <th class="lft">→</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
  <div class="note">Triggers evaluated on daily adjusted closes (price for products, the A/B ratio for spreads). <b>2σ move</b> fires only on the latest session; <b>Z-extreme</b> is a current-state read (composite of the 21/65/200-day distance Z-scores vs 3-yr history); <b>21d alignment cross</b> fired within the last 6 sessions. The forward-return edge is that instrument's own history after the identical trigger (n = prior instances) — small n = anecdote, not signal. A trigger is a starting point, not a trade; use the linked research to confirm.</div>
</div>
<div id="modal" style="display:none;position:fixed;inset:0;background:rgba(44,26,10,.45);z-index:2000;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)closeDetail()">
  <div style="background:#fff;border-radius:8px;max-width:940px;width:100%;max-height:92vh;overflow:auto;box-shadow:0 14px 44px rgba(0,0,0,.32)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid #E8D5B0;position:sticky;top:0;background:#F0E6D3;z-index:1">
      <div id="mtitle" style="font-size:13px;font-weight:700;color:#2C1A0A"></div>
      <button onclick="closeDetail()" style="border:none;background:none;font-size:22px;line-height:1;cursor:pointer;color:#7A5F45">&times;</button>
    </div>
    <div id="mstats" style="padding:11px 16px 2px;font-size:12.5px;color:#3C2A1A"></div>
    <div id="mchart" style="height:360px;padding:2px 8px"></div>
    <div style="padding:8px 16px 3px;font-size:11px;font-weight:700;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px">Prior instances by date (most recent first)</div>
    <div id="mtable" style="padding:0 16px 10px;overflow-x:auto"></div>
    <div style="padding:8px 16px 16px;border-top:1px solid #F0E6D3"><a id="mlink" class="go" href="#">Open in the full research tool &rsaquo;</a></div>
  </div>
</div>
<script>
const TRIG={trig_json}, ACC="{ACCENT}";
const BYID={{}}; TRIG.forEach(r=>BYID[r._i]=r);
let F={{trig:'all',cls:'all',nw:false}}, SORT={{c:10,asc:false}};
const clsColor={{Index:'#2D6A9F',Stock:'#6554C0',ETF:'#B26A00',Ratio:'#1F7A5A'}};
function setF(k,v,btn){{F[k]=v;btn.parentNode.querySelectorAll('.fb[data-'+(k==='trig'?'t':'c')+']').forEach(b=>b.classList.remove('fbon'));btn.classList.add('fbon');render();}}
function toggleNew(btn){{F.nw=!F.nw;btn.classList.toggle('fbon',F.nw);render();}}
function c(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function render(){{
  let rows=TRIG.filter(r=>(F.trig==='all'||r.trig===F.trig)&&(F.cls==='all'||(F.cls==='Ratio'?r.cls==='Ratio':r.cls!=='Ratio'))&&(!F.nw||r.fresh));
  const val=(r,cc)=>[r.inst,r.cls,r.trig,r.since,r.reading,r.trade,r.n,r.m5,r.m21,r.w21,r.escore][cc];
  rows.sort((a,b)=>{{let x=val(a,SORT.c),y=val(b,SORT.c);if(typeof x==='string'){{x=x||'';y=y||'';return SORT.asc?x.localeCompare(y):y.localeCompare(x);}}x=(x==null?-1e9:x);y=(y==null?-1e9:y);return SORT.asc?x-y:y-x;}});
  document.getElementById('cnt').textContent=rows.length+' triggers'+(F.nw?' · new today':'');
  let h='';
  rows.forEach(r=>{{
    const cc=clsColor[r.cls]||'#7A5F45';
    const nw=r.fresh?'<span style="color:#C0392B;font-weight:800">🆕</span>':('<span style="color:#B39B78">'+r.since+'d</span>');
    const td=r.trade==='long'?'<span style="color:#00875A;font-weight:700">▲ Long</span>':(r.trade==='short'?'<span style="color:#C0392B;font-weight:700">▼ Short</span>':'—');
    h+='<tr onclick="openDetail('+r._i+')" style="cursor:pointer">'+
      '<td class="lft"><b>'+r.inst+'</b></td>'+
      '<td class="lft"><span class="pill tag-cls" style="background:'+cc+'1A;color:'+cc+'">'+r.cls+'</span></td>'+
      '<td class="lft">'+r.trig+'</td>'+
      '<td>'+nw+'</td>'+
      '<td class="lft">'+r.dir+' <span style="color:#8B6F47;font-size:10px">'+r.reading+'</span></td>'+
      '<td class="lft">'+td+' <span style="color:#8B6F47;font-size:10px">'+(r.w21==null?'':r.w21+'% wr')+'</span></td>'+
      '<td>'+r.n+'</td>'+
      '<td style="color:'+c(r.m5)+'">'+pf(r.m5)+'</td>'+
      '<td style="font-weight:700;color:'+c(r.m21)+'">'+pf(r.m21)+'</td>'+
      '<td>'+(r.w21==null?'—':r.w21+'%')+'</td>'+
      '<td style="font-weight:800;color:'+ACC+'">'+(r.escore||0).toFixed(1)+'</td>'+
      '<td class="lft"><span class="go">open ›</span></td></tr>';
  }});
  document.getElementById('tb').innerHTML=h||'<tr><td colspan="12" style="text-align:center;color:#8B6F47;padding:24px">No triggers match this filter.</td></tr>';
}}
function sortT(th){{const cc=+th.dataset.c;SORT.asc=(SORT.c===cc)?!SORT.asc:false;SORT.c=cc;render();}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BYID[id], sp=r&&r.spag;
  if(!sp){{location.href=r.href;return;}}
  document.getElementById('mtitle').innerHTML=r.inst+' &mdash; '+r.trig+' ('+r.dir+') &middot; forward returns from '+sp.n+' prior instances';
  const md=sp.med[sp.med.length-1], md10=sp.med[10], md5=sp.med[5];
  document.getElementById('mstats').innerHTML='Median forward return &mdash; <b>5d</b> '+pf(md5)+' &middot; <b>10d</b> '+pf(md10)+' &middot; <b>21d</b> <b style="color:'+c(md)+'">'+pf(md)+'</b>. Trade from edge: '+(r.trade==='long'?'<b style="color:#00875A">▲ Long</b>':(r.trade==='short'?'<b style="color:#C0392B">▼ Short</b>':'&mdash;'))+(r.w21==null?'':' ('+r.w21+'% of instances positive at 21d)')+'.';
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.8}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(44,26,10,0.06)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',line:{{color:'#2C1A0A',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Forward return paths from each prior instance (median dashed)',font:{{size:12}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,21],zeroline:false}},
    yaxis:{{title:'Return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]}},{{displayModeBar:false,responsive:true}});
  let th='<table style="width:100%;border-collapse:collapse;font-size:11.5px"><thead><tr style="background:#2C1A0A;color:#F5DEB3"><th style="text-align:left;padding:5px 8px">Date</th><th style="text-align:right;padding:5px 8px">+5d</th><th style="text-align:right;padding:5px 8px">+10d</th><th style="text-align:right;padding:5px 8px">+21d</th></tr></thead><tbody>';
  sp.inst.forEach(row=>{{th+='<tr><td style="padding:4px 8px;border-bottom:1px solid #F0E6D3">'+row.d+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+c(row.f5)+'">'+pf(row.f5)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+c(row.f10)+'">'+pf(row.f10)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;font-weight:700;color:'+c(row.f21)+'">'+pf(row.f21)+'</td></tr>';}});
  document.getElementById('mtable').innerHTML=th+'</tbody></table>';
  document.getElementById('mlink').href=r.href;
  document.getElementById('modal').style.display='flex';
}}
document.addEventListener('keydown',e=>{{if(e.key==='Escape')closeDetail();}});
render();
</script>
</body></html>"""

out = WEB / "trigger_portal.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({out.stat().st_size:,} bytes)  ·  {len(ROWS)} active triggers")
