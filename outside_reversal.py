"""
Weekly Outside-Reversal Scanner
===============================
Across every research single-name (indexes, mega-caps, ETFs), flag the assets
whose most recent weekly bar is a BULLISH or BEARISH outside reversal —
    outside week = week high > prior week high AND week low < prior week low
    bullish      = closes ABOVE the prior week's HIGH (a true engulfing reversal up)
    bearish      = closes BELOW the prior week's LOW  (a true engulfing reversal down)
— and, for each, the instrument's own forward-return edge over the next
1–20 TRADING SESSIONS (daily) after prior occurrences of the same signal.
Click any row for the forward-return paths + the live occurrence through today.
Data: yfinance daily OHLC resampled to W-FRI.  Output: web/outside_reversal.html
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _fwd_detail, _scan_fetch,
                              _write_candidates)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#2D6A9F"
FWD_H = 20            # forward daily sessions
LIVE_WIN = 12         # a signal is "live" if its Friday is within this many sessions of today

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
ETFS = ["SPY","IVV","VOO","VTI","QQQ","VUG","VEA","IEFA","VTV","VGT","IWF",
"IJH","VXUS","IEMG","IJR","GLD","VIG","VO","IWM","VWO","XLK","SCHD","VB","IWD",
"RSP","VYM","ITOT","IVW","VEU","VT","IWB","QUAL","DIA","XLF",
"IXUS","VV","EFA","SCHF","SMH","XLE","XLY","XLV","XLI","XLC","GDX"]

# ── ratio spreads (pairs.csv) — scanned as the weekly OHLC of the A/B series ──
def _legs(x): return [t.strip() for t in x.split("+") if t.strip()]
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
        if a.lower() in ("a", "symbol1", "long"): continue
        legset = frozenset(_legs(a.replace("/", "+")) + _legs(b.replace("/", "+")))
        if (a, b) in seen or legset in seen: continue    # dedup exact + inverse (A/B == B/A event)
        seen.add((a, b)); seen.add(legset)
        out.append((a, b, p[2] if len(p) > 2 and p[2] else f"{a}/{b}"))
    return out
PAIRS = load_pairs()
_pair_legs = set()
for _a, _b, _ in PAIRS:
    for _s in (_a, _b): _pair_legs |= set(_legs(_s))

print("Fetching OHLC..." + (" [intraday]" if INTRADAY else ""))
syms = sorted(set(s for _, s in INDEXES) | set(STOCKS) | set(ETFS) | _pair_legs)
raw = _scan_fetch(syms, "outrev_universe", INTRADAY)
def _field(df, fld):
    d = df[fld]
    if isinstance(d, pd.Series): d = d.to_frame()
    return d
OP, HI, LO, CL = _field(raw, "Open"), _field(raw, "High"), _field(raw, "Low"), _field(raw, "Close")
asof = CL["SPY"].dropna().index[-1] if "SPY" in CL.columns else CL.dropna(how="all").index[-1]
print(f"Fetched {len(syms)} symbols, asof {asof.date()}")


def fwd_edge(cv, N, idxs):
    idxs = [i for i in idxs if i < N - 1]
    out = {"n": len(idxs)}
    for h in (5, 10, 20):
        fr = np.array([cv[i+h]/cv[i]-1 for i in idxs if i+h < N])
        out[f"m{h}"] = round(float(np.median(fr))*100, 2) if len(fr) else None
        out[f"w{h}"] = int(round(float((fr > 0).mean())*100)) if len(fr) else None
    return out


def eval_or(o, h, l, c, disp, cls, href):
    df = pd.concat([o, h, l, c], axis=1).dropna()
    df.columns = ["O", "H", "L", "C"]
    if len(df) < 300:
        return None
    di = df.index
    wkkey = di.to_period("W-FRI")
    last_pos = {}
    for pos, k in enumerate(wkkey):
        last_pos[k] = pos                                    # ends as the last daily bar of each week
    dfw = df.copy(); dfw["wk"] = wkkey
    wk = dfw.groupby("wk").agg(O=("O", "first"), H=("H", "max"), L=("L", "min"), C=("C", "last")).dropna()
    if len(wk) < 40:
        return None
    outside = (wk["H"] > wk["H"].shift(1)) & (wk["L"] < wk["L"].shift(1))
    bull = outside & (wk["C"] > wk["H"].shift(1))     # closes ABOVE the prior week's HIGH
    bear = outside & (wk["C"] < wk["L"].shift(1))     # closes BELOW the prior week's LOW
    bull_idx = [last_pos[k] for k in wk.index[bull.fillna(False)]]
    bear_idx = [last_pos[k] for k in wk.index[bear.fillna(False)]]
    if not bull_idx and not bear_idx:
        return None
    N = len(df); cv = df["C"].values
    last_bull = bull_idx[-1] if bull_idx else -1
    last_bear = bear_idx[-1] if bear_idx else -1
    li = max(last_bull, last_bear)
    if (N - 1) - li > LIVE_WIN:                              # no recent signal → skip
        return None
    typ = "Bullish" if last_bull > last_bear else "Bearish"
    idxs = bull_idx if typ == "Bullish" else bear_idx
    since = int((N - 1) - li)                                # daily sessions since the signal Friday
    wks_ago = round(since / 5.0, 1)
    dates = [d.strftime("%Y-%m-%d") for d in di]
    prior = [i for i in idxs if i != li]
    e = fwd_edge(cv, N, prior)                               # edge from PRIOR occurrences
    detail = _fwd_detail(cv, N, idxs, dates, H=FWD_H)        # spaghetti + live occurrence (li)
    # per-occurrence [date, f5, f10, f20] so the forward edge can be recomputed for any start window
    occ = []
    for _p in prior:
        _row = [di[_p].strftime("%Y-%m-%d")]
        for _h in (5, 10, 20):
            _row.append(round((cv[_p + _h] / cv[_p] - 1) * 100, 2) if _p + _h < N else None)
        occ.append(_row)
    m20, w20, n = e.get("m20"), e.get("w20"), e["n"]
    samp = min(n, 40) / 40.0
    conv = abs((w20 if w20 is not None else 50) - 50) / 50.0
    escore = round(abs(m20 or 0) * samp * (0.5 + 0.5 * conv), 2)
    trade = "long" if (m20 or 0) > 0 else ("short" if (m20 or 0) < 0 else "")
    # confirmed = signal week already closed; forming = fired on the current, still-open week
    _sig_wk = di[li].to_period("W-FRI"); _cur_wk = pd.Timestamp(asof).to_period("W-FRI")
    _partial = pd.Timestamp(asof).weekday() < 4
    stage = "forming" if (_sig_wk == _cur_wk and _partial) else "confirmed"
    newest = bool(_sig_wk == _cur_wk)                        # fired on THE most-recent week (off the latest close)
    # edge-backed = a real, non-anecdotal edge in the trade's direction
    edge_backed = bool(n >= 8 and w20 is not None and abs(w20 - 50) >= 7 and (escore or 0) >= 0.4)
    return dict(inst=disp, cls=cls, type=typ, since=since, wks=wks_ago, fresh=(since <= 5),
                newest=newest, stage=stage, edge_backed=edge_backed,
                n=n, m5=e.get("m5"), w5=e.get("w5"), m10=e.get("m10"), w10=e.get("w10"),
                m20=m20, w20=w20, trade=trade, escore=escore, href=href, spag=detail, occ=occ)


print("Scanning weekly outside reversals...")
ROWS = []
def push(disp, sym, cls, href):
    for X in (OP, HI, LO, CL):
        if sym not in X.columns:
            return
    r = eval_or(OP[sym].dropna(), HI[sym].dropna(), LO[sym].dropna(), CL[sym].dropna(), disp, cls, href)
    if r: ROWS.append(r)
for code, sym in INDEXES: push(code, sym, "Index", f"ma_stretch.html?t={code}")
for t in STOCKS: push(t, t, "Stock", f"ma_stretch.html?t={t}")
for t in ETFS: push(t, t, "ETF", f"ma_stretch.html?t={t}")

def _leg_close(side):
    ts = _legs(side); cols = [CL[t] for t in ts if t in CL.columns]
    if len(cols) != len(ts): return None
    return cols[0].dropna() if len(cols) == 1 else pd.concat(cols, axis=1).dropna().sum(axis=1)
def push_ratio(disp, a, b, href):
    ca, cb = _leg_close(a), _leg_close(b)
    if ca is None or cb is None: return
    r = (ca / cb).dropna()
    if len(r) < 300: return
    res = eval_or(r, r, r, r, disp, "Ratio", href)       # ratio close as O=H=L=C → weekly OHLC of the ratio
    if res: ROWS.append(res)
for a, b, disp in PAIRS:
    push_ratio(disp, a, b, "pairs.html")

ROWS.sort(key=lambda r: (r["since"], -(r["escore"] or 0)))   # most recent first, then edge
for _i, _r in enumerate(ROWS): _r["_i"] = _i
n_bull = sum(1 for r in ROWS if r["type"] == "Bullish"); n_bear = len(ROWS) - n_bull
n_new = sum(1 for r in ROWS if r["fresh"])
n_conf = sum(1 for r in ROWS if r.get("stage") == "confirmed"); n_form = len(ROWS) - n_conf
n_ratio = sum(1 for r in ROWS if r["cls"] == "Ratio"); n_eb = sum(1 for r in ROWS if r.get("edge_backed"))
print(f"Outside reversals live: {len(ROWS)}  |  {n_bull} bullish / {n_bear} bearish  |  "
      f"{n_conf} confirmed / {n_form} forming  |  {n_ratio} ratios  |  {n_eb} edge-backed")

# ── Emit candidates for The Board (weekly outside reversals; edge over next 20 sessions) ──
# confirmed-week signals only feed the Board/STORM (a forming week isn't a signal yet)
_orc = [dict(inst=r["inst"], cls=r["cls"], trade=r["trade"],
             signal=f"{r['type']} outside-reversal week ({r['wks']}w ago)",
             n=r["n"], m5=r.get("m5"), w5=r.get("w5"), m21=r.get("m20"), w21=r.get("w20"),
             escore=r.get("escore"), px=None, vol=None, href=r["href"], fresh=bool(r["fresh"]))
        for r in ROWS if r["trade"] in ("long", "short") and r.get("stage") == "confirmed"]
_write_candidates("outrev", _orc)
print(f"Candidates: {len(_orc)} outside-reversal rows -> cand_outrev.json")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "Outside Reversals")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; as of {updated} &middot; off the live (delayed) price; the weekly bar confirms at Friday\'s close</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("Weekly Outside-Reversal Scanner",
    f"Every research name whose latest weekly bar is a <b>bullish</b> or <b>bearish outside reversal</b> "
    f"(engulfs the prior week's range and closes beyond it) · with the forward-return edge over the next 1–20 sessions · "
    f"Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Outside reversal = week high &gt; prior week high AND week low &lt; prior week low · "
    "bullish CLOSES ABOVE the prior week's HIGH / bearish CLOSES BELOW the prior week's LOW · forward returns measured over the next "
    "1–20 DAILY sessions from the signal-week close · Trade direction comes from the edge, not the label · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Live reversals", f"{len(ROWS)}", f"stocks · ETFs · ratios · ≤{LIVE_WIN} sessions ago", "navy"),
    card("▲ Bullish / ▼ Bearish", f"{n_bull} / {n_bear}", "outside-reversal weeks", "navy"),
    card("✓ Confirmed / ⏳ Forming", f"{n_conf} / {n_form}", "closed week vs current forming week", "navy"),
    card("★ Edge-backed", f"{n_eb}", "forward edge confirms (n≥8, win≠50)", "navy"),
])
rows_json = json.dumps(ROWS, separators=(",", ":"))

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Weekly Outside-Reversal Scanner</title>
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
.wrap{{max-width:1300px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}}
.bar{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-bottom:12px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;padding:10px 12px}}
.fb{{font-size:11px;font-weight:600;padding:4px 11px;border:1px solid #C8A97A;background:#fff;color:#7A5F45;border-radius:16px;cursor:pointer}}
.fb:hover{{background:#F0E6D3}} .fbon{{background:{ACCENT};color:#fff;border-color:{ACCENT}}}
.sep{{width:1px;height:20px;background:#E8D5B0;margin:0 4px}}
table.tp{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.tp th{{background:#2C1A0A;color:#F5DEB3;padding:8px 8px;font-size:10px;font-weight:700;cursor:pointer;white-space:nowrap;text-align:right}}
table.tp th.lft{{text-align:left}} table.tp th:hover{{background:#3C2A1A}}
table.tp td{{padding:6px 8px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.tp td.lft{{text-align:left}} table.tp tr[onclick]{{cursor:pointer}} table.tp tr:hover td{{background:#FBF6EC}}
.pill{{font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:10px;white-space:nowrap}}
.bullp{{background:#E4F2E9;color:#1B7A43}} .bearp{{background:#FBE9E7;color:#B22222}}
.go{{font-weight:700;color:{ACCENT}}} .up{{color:#1B7A43}} .dn{{color:#B22222}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55}}
.chico{{font-size:10px;opacity:.7}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">An <b>outside reversal week</b> engulfs the prior week's range — a <b>higher high and a lower low</b> — and then
  closes <b>beyond it</b>: <b>▲ bullish</b> closing <b>above the prior week's high</b>, <b>▼ bearish</b> closing <b>below the prior week's low</b>. This scans every research name for one on
  its <b>most recent</b> weekly bar and shows that instrument's own <b>forward-return edge over the next 1–20 trading sessions</b>
  (median &amp; win-rate at 5, 10 &amp; 20 sessions) after prior occurrences of the same signal. The <b>Trade</b> comes from the edge, not
  the label — outside reversals are frequently <i>bought</i> even when they look bearish. <b>Click any row 📈</b> for the forward-return
  paths from every prior instance, with this occurrence tracked live through today's close.</div>
  <div class="bar">
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Pattern:</span>
    <button class="fb fbon" data-t="all" onclick="setF('type','all',this)">All</button>
    <button class="fb" data-t="Bullish" onclick="setF('type','Bullish',this)">▲ Bullish</button>
    <button class="fb" data-t="Bearish" onclick="setF('type','Bearish',this)">▼ Bearish</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Class:</span>
    <button class="fb fbon" data-c="all" onclick="setF('cls','all',this)">All</button>
    <button class="fb" data-c="single" onclick="setF('cls','single',this)">Stocks/Index</button>
    <button class="fb" data-c="ETF" onclick="setF('cls','ETF',this)">ETFs</button>
    <button class="fb" data-c="Ratio" onclick="setF('cls','Ratio',this)">Ratios</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Stage:</span>
    <button class="fb fbon" data-s="confirmed" onclick="setF('stage','confirmed',this)">✓ Confirmed</button>
    <button class="fb" data-s="forming" onclick="setF('stage','forming',this)">⏳ Forming</button>
    <button class="fb" data-s="all" onclick="setF('stage','all',this)">All</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Edge since:</span>
    <select id="since" onchange="F.since=this.value;render()" style="font-size:11px;padding:4px 8px;border:1px solid #C8A97A;border-radius:6px;background:#fff;color:#5C4A38;font-weight:600">
      <option value="all">All history</option>
      <option value="2021-01">Jan 2021</option>
      <option value="2021-11">Nov 2021 · tech top</option>
      <option value="2023-04">Apr 2023 · AI / banks</option>
      <option value="2023-10">Oct 30 2023 · bottom</option>
      <option value="2024-11">Nov 2024 · election</option>
      <option value="2025Q2">Q2 2025</option>
      <option value="2025Q4">Q4 2025</option>
      <option value="2026Q1">Q1 2026</option>
      <option value="2026Q2">Q2 2026</option>
    </select>
    <span class="sep"></span>
    <button class="fb" id="ebbtn" onclick="toggleEB(this)">★ Edge-backed</button>
    <button class="fb" id="newbtn" onclick="toggleNew(this)">🆕 New (latest close)</button>
    <span id="cnt" style="margin-left:auto;font-size:11px;color:#8B6F47"></span>
  </div>
  <div style="overflow-x:auto"><table class="tp" id="tbl"><thead><tr>
    <th class="lft" onclick="sortT(this)" data-c="0">Instrument</th>
    <th class="lft" onclick="sortT(this)" data-c="1">Class</th>
    <th class="lft" onclick="sortT(this)" data-c="2">Pattern</th>
    <th onclick="sortT(this)" data-c="3">Wks ago</th>
    <th class="lft" onclick="sortT(this)" data-c="4">Trade</th>
    <th onclick="sortT(this)" data-c="5">n</th>
    <th onclick="sortT(this)" data-c="6">5d med</th>
    <th onclick="sortT(this)" data-c="7">10d med</th>
    <th onclick="sortT(this)" data-c="8">20d med</th>
    <th onclick="sortT(this)" data-c="9">20d win</th>
    <th onclick="sortT(this)" data-c="10">Edge ★</th>
    <th class="lft">→</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
  <div class="note"><b>Wks ago</b> = trading weeks since the signal-week close (0 = this week). <b>n</b> = prior occurrences of the same
  signal on that name; small n = anecdote. The edge is that instrument's own history after the identical weekly signal, measured over
  1–20 daily sessions. Click a row for the forward-return spaghetti + the by-date instance table + the live occurrence line.</div>
</div>
<div id="modal" style="display:none;position:fixed;inset:0;background:rgba(44,26,10,.45);z-index:2000;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)closeDetail()">
  <div style="background:#fff;border-radius:8px;max-width:940px;width:100%;max-height:92vh;overflow:auto;box-shadow:0 14px 44px rgba(0,0,0,.32)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid #E8D5B0;position:sticky;top:0;background:#F0E6D3;z-index:1">
      <div id="mtitle" style="font-size:13px;font-weight:700;color:#2C1A0A"></div>
      <button onclick="closeDetail()" style="border:none;background:none;font-size:22px;line-height:1;cursor:pointer;color:#7A5F45">&times;</button>
    </div>
    <div id="mstats" style="padding:11px 16px 2px;font-size:12.5px;color:#3C2A1A"></div>
    <div id="mchart" style="height:360px;padding:2px 8px"></div>
    <div style="padding:8px 16px 3px;font-size:11px;font-weight:700;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px">Prior occurrences by date (most recent first)</div>
    <div id="mtable" style="padding:0 16px 10px;overflow-x:auto"></div>
    <div style="padding:8px 16px 16px;border-top:1px solid #F0E6D3"><a id="mlink" class="go" href="#">Open in the full research tool &rsaquo;</a></div>
  </div>
</div>
<script>
const R={rows_json}, ACC="{ACCENT}";
const BYID={{}}; R.forEach(r=>BYID[r._i]=r);
let F={{type:'all',cls:'all',nw:false,stage:'confirmed',eb:false,since:'all'}}, SORT={{c:3,asc:true}};
const _AM={{type:'t',cls:'c',stage:'s'}};
const SINCE={{'all':'','2021-01':'2021-01-01','2021-11':'2021-11-01','2023-04':'2023-04-01','2023-10':'2023-10-30','2024-11':'2024-11-01','2025Q2':'2025-04-01','2025Q4':'2025-10-01','2026Q1':'2026-01-01','2026Q2':'2026-04-01'}};
function edgeFor(occ){{
  const stt=SINCE[F.since]||'';
  const f=(stt?occ.filter(o=>o[0]>=stt):occ);
  const md=a=>{{const v=a.filter(x=>x!=null).sort((p,q)=>p-q);if(!v.length)return null;const m=Math.floor(v.length/2);return v.length%2?v[m]:(v[m-1]+v[m])/2;}};
  const m5=md(f.map(o=>o[1])),m10=md(f.map(o=>o[2])),m20=md(f.map(o=>o[3]));
  const wa=f.map(o=>o[3]).filter(x=>x!=null);
  const w20=wa.length?Math.round(wa.filter(x=>x>0).length/wa.length*100):null;
  const n=f.length, trade=(m20==null?'':(m20>0?'long':(m20<0?'short':'')));
  const escore=Math.round(Math.abs(m20||0)*(Math.min(n,40)/40)*(0.5+0.5*Math.abs((w20==null?50:w20)-50)/50)*10)/10;
  const eb=(n>=8&&w20!=null&&Math.abs(w20-50)>=7&&escore>=0.4);
  return {{n,m5,m10,m20,w20,trade,escore,eb}};
}}
function c(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function setF(k,v,btn){{F[k]=v;btn.parentNode.querySelectorAll('.fb[data-'+_AM[k]+']').forEach(b=>b.classList.remove('fbon'));btn.classList.add('fbon');render();}}
function toggleNew(btn){{F.nw=!F.nw;btn.classList.toggle('fbon',F.nw);render();}}
function toggleEB(btn){{F.eb=!F.eb;btn.classList.toggle('fbon',F.eb);render();}}
function render(){{
  const win=(F.since!=='all');
  R.forEach(r=>{{ r._e = win? edgeFor(r.occ||[]) : {{n:r.n,m5:r.m5,m10:r.m10,m20:r.m20,w20:r.w20,trade:r.trade,escore:r.escore,eb:r.edge_backed}}; }});
  let rows=R.filter(r=>(F.type==='all'||r.type===F.type)&&(F.cls==='all'||(F.cls==='single'?(r.cls==='Stock'||r.cls==='Index'):r.cls===F.cls))&&(!F.eb||r._e.eb)&&(F.nw?r.newest:(F.stage==='all'||r.stage===F.stage)));
  const val=(r,cc)=>[r.inst,r.cls,r.type,r.since,r._e.trade,r._e.n,r._e.m5,r._e.m10,r._e.m20,r._e.w20,r._e.escore][cc];
  rows.sort((a,b)=>{{let x=val(a,SORT.c),y=val(b,SORT.c);if(typeof x==='string'){{x=x||'';y=y||'';return SORT.asc?x.localeCompare(y):y.localeCompare(x);}}x=(x==null?-1e9:x);y=(y==null?-1e9:y);return SORT.asc?x-y:y-x;}});
  const stx=win?(' · edge since '+document.getElementById('since').selectedOptions[0].text):'';
  document.getElementById('cnt').textContent=rows.length+' reversals'+(F.nw?' · latest close':'')+stx;
  let h='';
  rows.forEach(r=>{{
    const E=r._e;
    const pat=r.type==='Bullish'?'<span class="pill bullp">▲ Bullish</span>':'<span class="pill bearp">▼ Bearish</span>';
    const td=E.trade==='long'?'<span style="color:#00875A;font-weight:700">▲ Long</span>':(E.trade==='short'?'<span style="color:#C0392B;font-weight:700">▼ Short</span>':'—');
    const nw=r.newest?'<span style="color:#C0392B;font-weight:800">🆕</span>':(r.wks+'w');
    h+='<tr onclick="openDetail('+r._i+')">'+
      '<td class="lft"><b>'+r.inst+'</b> <span class="chico">📈</span></td>'+
      '<td class="lft">'+r.cls+'</td>'+
      '<td class="lft">'+pat+(r.stage==='forming'?' <span style="font-size:8px;color:#B8860B;font-weight:800" title="current week still forming">⏳</span>':'')+'</td>'+
      '<td>'+nw+'</td>'+
      '<td class="lft">'+td+' <span style="color:#8B6F47;font-size:10px">'+(E.w20==null?'':E.w20+'% wr')+'</span></td>'+
      '<td>'+E.n+'</td>'+
      '<td style="color:'+c(E.m5)+'">'+pf(E.m5)+'</td>'+
      '<td style="color:'+c(E.m10)+'">'+pf(E.m10)+'</td>'+
      '<td style="font-weight:700;color:'+c(E.m20)+'">'+pf(E.m20)+'</td>'+
      '<td>'+(E.w20==null?'—':E.w20+'%')+'</td>'+
      '<td style="font-weight:800;color:'+ACC+'">'+(E.escore||0).toFixed(1)+'</td>'+
      '<td class="lft"><span class="go">open ›</span></td></tr>';
  }});
  document.getElementById('tb').innerHTML=h||'<tr><td colspan="12" style="text-align:center;color:#8B6F47;padding:24px">No outside reversals match this filter.</td></tr>';
}}
function sortT(th){{const cc=+th.dataset.c;SORT.asc=(SORT.c===cc)?!SORT.asc:(cc===3);SORT.c=cc;render();}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BYID[id], sp=r&&r.spag;
  if(!sp){{location.href=r.href;return;}}
  const dirtxt=r.trade==='long'?'▲ Long':(r.trade==='short'?'▼ Short':'—');
  document.getElementById('mtitle').innerHTML='<b>'+r.inst+'</b> &mdash; '+r.type+' outside reversal &middot; forward returns from '+sp.n+' prior occurrences';
  const md=sp.med[sp.med.length-1], md10=sp.med[10], md5=sp.med[5];
  const lv=sp.live||[], lday=lv.length-1, lret=lv.length?lv[lv.length-1]:null;
  let livetxt='';
  if(lv.length>1){{const mAt=sp.med[lday];livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">'+pf(lret)+' at session '+lday+'</b>'+(mAt!=null?' (median '+pf(mAt)+' by now)':'');}}
  else if(lv.length===1){{livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">signalled '+(sp.live_date||'this week')+'</b> — path builds from here.';}}
  document.getElementById('mstats').innerHTML='Median forward return &mdash; <b>5d</b> '+pf(md5)+' &middot; <b>10d</b> '+pf(md10)+' &middot; <b>20d</b> <b style="color:'+c(md)+'">'+pf(md)+'</b>. Trade from edge: <b style="color:'+c(r.trade==='short'?-1:1)+'">'+dirtxt+'</b>'+(r.w20==null?'':' ('+r.w20+'% of occurrences positive at 20 sessions)')+'.'+livetxt;
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.9}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(45,106,159,0.08)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',line:{{color:'{ACCENT}',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  if(lv.length){{tr.push({{x:lv.map((_,i)=>i),y:lv,type:'scatter',mode:'lines+markers',line:{{color:'#B8860B',width:3.5}},marker:{{size:6,color:'#B8860B'}},hovertemplate:'live · session %{{x}} · %{{y}}%<extra></extra>',showlegend:false}});}}
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Gold = this occurrence through today · dashed = median of prior occurrences · 1–20 sessions',font:{{size:11.5}}}},
    xaxis:{{title:'Sessions after the signal week',gridcolor:'#E8D5B0',range:[0,{FWD_H}],zeroline:false}},
    yaxis:{{title:'Return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]}},{{displayModeBar:false,responsive:true}});
  let th='<table style="width:100%;border-collapse:collapse;font-size:11.5px"><thead><tr style="background:#2C1A0A;color:#F5DEB3"><th style="text-align:left;padding:5px 8px">Signal week</th><th style="text-align:right;padding:5px 8px">+5d</th><th style="text-align:right;padding:5px 8px">+10d</th><th style="text-align:right;padding:5px 8px">+21d</th></tr></thead><tbody>';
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

out = WEB / "outside_reversal.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)  ·  {len(ROWS)} live reversals")
