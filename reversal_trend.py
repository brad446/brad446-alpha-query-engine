"""
Reversal & Trend — 4% intraday reversals in context (short-covering vs exhaustion)
==================================================================================
A cleaner reversal definition than a strict outside bar: any asset that traded
adversely ≥2% intraday and closed ≥2% the OTHER way (a ≥4% reversal) qualifies —
on DAY bars and WEEK bars alike.
    BULLISH reversal = low ≤ prior close ×0.98 (down ≥2% intraday) AND close ≥ ×1.02
    BEARISH reversal = high ≥ prior close ×1.02 (up ≥2%)          AND close ≤ ×0.98
Each is then read through the 200-day trend:
    bullish in a DOWNTREND → short-covering bounce
    bullish in an UPTREND  → dip bought / possible blow-off
    bearish in an UPTREND  → exhaustion / distribution
    bearish in a DOWNTREND → continuation / failed bounce
The forward-return edge is conditioned on the SAME direction+trend, so the data
says whether the short-cover / exhaustion actually plays out.
Data: yfinance daily OHLC (shared touch_universe cache). Output: web/reversal_trend.html
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _fwd_detail, _scan_fetch)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#7A2E7A"
MOVE = 0.02          # ±2% adverse-intraday and ±2% close (≥4% reversal)
FWD_H = 20           # forward daily sessions
DLIVE, WLIVE = 5, 10 # live windows (daily sessions) for day / week signals
DEDUP = 5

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

print("Fetching OHLC..." + (" [intraday]" if INTRADAY else ""))
syms = sorted(set(s for _, s in INDEXES) | set(STOCKS) | set(ETFS))
raw = _scan_fetch(syms, "touch_universe", INTRADAY)
def _field(df, fld):
    d = df[fld]
    if isinstance(d, pd.Series): d = d.to_frame()
    return d
OP, HI, LO, CL = _field(raw, "Open"), _field(raw, "High"), _field(raw, "Low"), _field(raw, "Close")
asof = CL["SPY"].dropna().index[-1] if "SPY" in CL.columns else CL.dropna(how="all").index[-1]
print(f"Fetched {len(syms)} symbols, asof {asof.date()}")

# setup read: (dir, trend) -> (label, emoji, color, read)
SETUP = {
    ("Bull", "Down"): ("Short-cover", "↩", "#1B7A43", "downtrend reversal — shorts covering; looking for a bounce"),
    ("Bull", "Up"):   ("Dip bought", "🪤", "#2D6A9F", "uptrend dip reclaimed — buyable continuation, or a blow-off"),
    ("Bear", "Up"):   ("Exhaustion", "⚠", "#C0392B", "uptrend reversal down — distribution / possible top"),
    ("Bear", "Down"): ("Continuation", "↪", "#8E1B0F", "downtrend failed bounce — trend likely resumes lower"),
}

def fwd_edge(cv, N, idxs):
    idxs = [i for i in idxs if i < N - 1]
    out = {"n": len(idxs)}
    for h in (5, 10, 20):
        fr = np.array([cv[i+h]/cv[i]-1 for i in idxs if i+h < N])
        out[f"m{h}"] = round(float(np.median(fr))*100, 2) if len(fr) else None
        out[f"w{h}"] = int(round(float((fr > 0).mean())*100)) if len(fr) else None
    return out

def _dedup(idxs, li):
    ded, last = [], -10**9
    for i in idxs:
        if i - last >= DEDUP: ded.append(i); last = i
    if li not in ded: ded = sorted(set(ded + [li]))
    return ded

def make_row(disp, cls, href, cv, N, dates, cat_idxs, li, tf, dirn, trend, swing, since):
    ded = _dedup(cat_idxs, li)
    e = fwd_edge(cv, N, [i for i in ded if i != li])
    detail = _fwd_detail(cv, N, ded, dates, H=FWD_H)
    m20, w20, n = e.get("m20"), e.get("w20"), e["n"]
    samp = min(n, 40) / 40.0; conv = abs((w20 if w20 is not None else 50) - 50) / 50.0
    escore = round(abs(m20 or 0) * samp * (0.5 + 0.5 * conv), 2)
    trade = "long" if (m20 or 0) > 0 else ("short" if (m20 or 0) < 0 else "")
    lab, emo, col, read = SETUP[(dirn, trend)]
    return dict(inst=disp, cls=cls, tf=tf, dir=dirn, trend=trend, setup=lab, emo=emo, setupcol=col, read=read,
                swing=round(swing * 100, 1), since=since, fresh=(since <= (0 if tf == "Day" else 4)),
                n=n, m5=e.get("m5"), w5=e.get("w5"), m10=e.get("m10"), w10=e.get("w10"),
                m20=m20, w20=w20, trade=trade, escore=escore, href=href, spag=detail)

def eval_inst(o, h, l, c, disp, cls, href):
    df = pd.concat([o, h, l, c], axis=1).dropna()
    df.columns = ["O", "H", "L", "C"]
    if len(df) < 260:
        return []
    di = df.index; N = len(df); cv = df["C"].values
    ma200 = df["C"].rolling(200).mean().values
    dates = [d.strftime("%Y-%m-%d") for d in di]
    rows = []

    def cats(bull_mask, bear_mask, idx_of, revmag):
        """Build category index-lists (as daily positions) keyed by (dir,trend)."""
        cat = {("Bull", "Up"): [], ("Bull", "Down"): [], ("Bear", "Up"): [], ("Bear", "Down"): []}
        for j, (isb, ise) in enumerate(zip(bull_mask, bear_mask)):
            if not (isb or ise): continue
            p = idx_of(j)
            if np.isnan(ma200[p]): continue
            trend = "Up" if cv[p] >= ma200[p] else "Down"
            cat[("Bull" if isb else "Bear", trend)].append(p)
        return cat

    # ── DAY signals ──────────────────────────────────────────────────────────
    prevC = df["C"].shift(1)
    dbull = ((df["L"] <= prevC * (1 - MOVE)) & (df["C"] >= prevC * (1 + MOVE))).fillna(False).values
    dbear = ((df["H"] >= prevC * (1 + MOVE)) & (df["C"] <= prevC * (1 - MOVE))).fillna(False).values
    dcat = cats(dbull, dbear, lambda j: j, None)
    # latest day signal
    dsig = [(j, "Bull" if dbull[j] else "Bear") for j in range(N) if dbull[j] or dbear[j]]
    if dsig:
        li, dirn = dsig[-1]
        if (N - 1) - li <= DLIVE and not np.isnan(ma200[li]):
            trend = "Up" if cv[li] >= ma200[li] else "Down"
            swing = (cv[li] - df["L"].values[li]) / cv[li-1] if dirn == "Bull" else (df["H"].values[li] - cv[li]) / cv[li-1]
            rows.append(make_row(disp, cls, href, cv, N, dates, dcat[(dirn, trend)], li, "Day", dirn, trend, swing, int((N-1)-li)))

    # ── WEEK signals ─────────────────────────────────────────────────────────
    wkkey = di.to_period("W-FRI")
    last_pos = {}
    for pos, k in enumerate(wkkey): last_pos[k] = pos
    dfw = df.copy(); dfw["wk"] = wkkey
    wk = dfw.groupby("wk").agg(O=("O", "first"), H=("H", "max"), L=("L", "min"), C=("C", "last")).dropna()
    if len(wk) >= 40:
        wprevC = wk["C"].shift(1)
        wbull = ((wk["L"] <= wprevC * (1 - MOVE)) & (wk["C"] >= wprevC * (1 + MOVE))).fillna(False).values
        wbear = ((wk["H"] >= wprevC * (1 + MOVE)) & (wk["C"] <= wprevC * (1 - MOVE))).fillna(False).values
        wkeys = list(wk.index)
        wcat = cats(wbull, wbear, lambda j: last_pos[wkeys[j]], None)
        wsig = [(j, "Bull" if wbull[j] else "Bear") for j in range(len(wk)) if wbull[j] or wbear[j]]
        if wsig:
            wj, dirn = wsig[-1]; li = last_pos[wkeys[wj]]
            if (N - 1) - li <= WLIVE and not np.isnan(ma200[li]):
                trend = "Up" if cv[li] >= ma200[li] else "Down"
                prevwc = float(wk["C"].values[wj-1]) if wj > 0 else cv[li-1]
                swing = (wk["C"].values[wj] - wk["L"].values[wj]) / prevwc if dirn == "Bull" else (wk["H"].values[wj] - wk["C"].values[wj]) / prevwc
                rows.append(make_row(disp, cls, href, cv, N, dates, wcat[(dirn, trend)], li, "Week", dirn, trend, swing, int((N-1)-li)))
    return rows

print("Scanning reversals in context...")
ROWS = []
def push(disp, sym, cls, href):
    for X in (OP, HI, LO, CL):
        if sym not in X.columns: return
    for r in eval_inst(OP[sym].dropna(), HI[sym].dropna(), LO[sym].dropna(), CL[sym].dropna(), disp, cls, href):
        ROWS.append(r)
for code, sym in INDEXES: push(code, sym, "Index", f"ma_stretch.html?t={code}")
for t in STOCKS: push(t, t, "Stock", f"ma_stretch.html?t={t}")
for t in ETFS: push(t, t, "ETF", f"ma_stretch.html?t={t}")

ROWS.sort(key=lambda r: (r["since"], -(r["escore"] or 0)))
for _i, _r in enumerate(ROWS): _r["_i"] = _i
n_bull = sum(1 for r in ROWS if r["dir"] == "Bull"); n_bear = len(ROWS) - n_bull
n_sc = sum(1 for r in ROWS if r["setup"] == "Short-cover"); n_ex = sum(1 for r in ROWS if r["setup"] == "Exhaustion")
n_new = sum(1 for r in ROWS if r["fresh"])
print(f"Reversals in context: {len(ROWS)}  |  {n_bull} bull / {n_bear} bear  |  {n_sc} short-cover · {n_ex} exhaustion  |  {n_new} fresh")
for r in ROWS:
    print(f"  {r['inst']:6s} {r['tf']:4s} {r['dir']:4s}/{r['trend']:4s} {r['setup']:12s} swing {r['swing']:+5.1f}%  {r['since']}d  n{r['n']:>3}  20d {str(r['m20']):>6}/{str(r['w20']):>4}  {r['trade']}")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "Reversal + Trend")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; as of {updated} &middot; off the live (delayed) price; the bar confirms at the close</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("Reversal &amp; Trend — 4% Reversals in Context",
    f"Any asset that traded adversely <b>≥2% intraday</b> and closed <b>≥2% the other way</b> (a ≥4% reversal), on <b>day</b> or <b>week</b> bars — "
    f"read through the 200-day trend: <b>short-covering</b> (downtrend bull) vs <b>exhaustion</b> (uptrend bear) · with the trend-conditioned forward edge · "
    f"Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Bullish reversal = intraday low ≤ prior close −2% AND close ≥ prior close +2% · bearish = intraday high ≥ +2% AND close ≤ −2% · "
    "trend = close vs the 200-day MA · the forward-return edge is measured over prior occurrences of the SAME direction+trend (so short-cover and exhaustion are "
    "tested, not assumed) · Trade comes from the edge, not the read · Not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Live reversals", f"{len(ROWS)}", "≥4% reversal bars (day + week)", "navy"),
    card("↩ Short-cover", f"{n_sc}", "bullish in a downtrend", "navy"),
    card("⚠ Exhaustion", f"{n_ex}", "bearish in an uptrend", "navy"),
    card("🆕 Fresh", f"{n_new}", "on the latest bar", "navy"),
])
rows_json = json.dumps(ROWS, separators=(",", ":"))

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Reversal &amp; Trend</title>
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
.wrap{{max-width:1320px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1030px}}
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
.tf{{font-size:9px;font-weight:800;padding:2px 6px;border-radius:4px;background:#EEE7DA;color:#5C4A38}}
.setup{{font-size:9.5px;font-weight:800;padding:2px 8px;border-radius:5px;white-space:nowrap;color:#fff}}
.go{{font-weight:700;color:{ACCENT}}} .up{{color:#1B7A43}} .dn{{color:#B22222}}
.note{{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55;max-width:1030px}}
.chico{{font-size:10px;opacity:.7}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">A cleaner reversal than a strict outside bar: any asset that traded <b>down ≥2% intraday and closed up ≥2%</b> (a bullish ≥4% reversal), or
  <b>up ≥2% and closed down ≥2%</b> (bearish) — on a <b>day</b> or a <b>week</b> bar. Each is read through the <b>200-day trend</b>: a bullish reversal in a
  <b>downtrend</b> is a <b>↩ short-covering</b> bounce; a bearish reversal in an <b>uptrend</b> is <b>⚠ exhaustion</b>. Crucially, the <b>Edge ★</b> is that
  instrument's forward return after prior reversals of the <b>same direction AND trend</b> — so the read is <b>tested, not assumed</b>, and <b>Trade</b> takes its
  direction from that edge. <b>Click any row 📈</b> for the forward-return paths + this occurrence live.</div>
  <div class="bar">
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Frame:</span>
    <button class="fb fbon" data-tf="all" onclick="setF('tf','all',this)">All</button>
    <button class="fb" data-tf="Day" onclick="setF('tf','Day',this)">Day</button>
    <button class="fb" data-tf="Week" onclick="setF('tf','Week',this)">Week</button>
    <span class="sep"></span>
    <span style="font-size:11px;color:#8B6F47;font-weight:700">Setup:</span>
    <button class="fb fbon" data-su="all" onclick="setF('setup','all',this)">All</button>
    <button class="fb" data-su="Short-cover" onclick="setF('setup','Short-cover',this)">↩ Short-cover</button>
    <button class="fb" data-su="Dip bought" onclick="setF('setup','Dip bought',this)">🪤 Dip bought</button>
    <button class="fb" data-su="Exhaustion" onclick="setF('setup','Exhaustion',this)">⚠ Exhaustion</button>
    <button class="fb" data-su="Continuation" onclick="setF('setup','Continuation',this)">↪ Continuation</button>
    <span class="sep"></span>
    <button class="fb" id="newbtn" onclick="toggleNew(this)">🆕 Fresh</button>
    <span id="cnt" style="margin-left:auto;font-size:11px;color:#8B6F47"></span>
  </div>
  <div style="overflow-x:auto"><table class="tp" id="tbl"><thead><tr>
    <th class="lft" onclick="sortT(this)" data-c="0">Instrument</th>
    <th class="lft" onclick="sortT(this)" data-c="1">Class</th>
    <th class="lft" onclick="sortT(this)" data-c="2">Frame</th>
    <th class="lft" onclick="sortT(this)" data-c="3">Setup</th>
    <th onclick="sortT(this)" data-c="5">Swing</th>
    <th onclick="sortT(this)" data-c="6">Ago</th>
    <th class="lft" onclick="sortT(this)" data-c="7">Trade</th>
    <th onclick="sortT(this)" data-c="8">n</th>
    <th onclick="sortT(this)" data-c="9">20d med</th>
    <th onclick="sortT(this)" data-c="10">20d win</th>
    <th onclick="sortT(this)" data-c="11">Edge ★</th>
    <th class="lft">→</th>
  </tr></thead><tbody id="tb"></tbody></table></div>
  <div class="note"><b>Swing</b> = the reversal size (adverse extreme → close), % of the prior close. <b>Setup</b> reads the reversal through the trend; the
  <b>Trade / Edge</b> is the empirical answer from that instrument's prior same-direction, same-trend reversals (small n = anecdote). A bullish downtrend reversal
  with a <b>positive</b> edge is short-covering that historically <i>worked</i>; a bearish uptrend reversal with a <b>negative</b> edge is exhaustion that
  historically <i>followed through</i>. Click a row for the forward paths + the live occurrence.</div>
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
let F={{tf:'all',setup:'all',nw:false}}, SORT={{c:6,asc:true}};
function c(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function setF(k,v,btn){{F[k]=v;const at=k==='tf'?'tf':'su';btn.parentNode.querySelectorAll('.fb[data-'+at+']').forEach(b=>b.classList.remove('fbon'));btn.classList.add('fbon');render();}}
function toggleNew(btn){{F.nw=!F.nw;btn.classList.toggle('fbon',F.nw);render();}}
function render(){{
  let rows=R.filter(r=>(F.tf==='all'||r.tf===F.tf)&&(F.setup==='all'||r.setup===F.setup)&&(!F.nw||r.fresh));
  const val=(r,cc)=>[r.inst,r.cls,r.tf,r.dir,r.trend,r.swing,r.since,r.trade,r.n,r.m20,r.w20,r.escore][cc];
  rows.sort((a,b)=>{{let x=val(a,SORT.c),y=val(b,SORT.c);if(typeof x==='string'){{x=x||'';y=y||'';return SORT.asc?x.localeCompare(y):y.localeCompare(x);}}x=(x==null?-1e9:x);y=(y==null?-1e9:y);return SORT.asc?x-y:y-x;}});
  document.getElementById('cnt').textContent=rows.length+' reversals'+(F.nw?' · fresh':'');
  let h='';
  rows.forEach(r=>{{
    const td=r.trade==='long'?'<span style="color:#00875A;font-weight:700">▲ Long</span>':(r.trade==='short'?'<span style="color:#C0392B;font-weight:700">▼ Short</span>':'—');
    const nw=r.fresh?'<span style="color:#C0392B;font-weight:800">🆕</span>':(r.since+'d');
    h+='<tr onclick="openDetail('+r._i+')" title="'+r.read+'">'+
      '<td class="lft"><b>'+r.inst+'</b> <span class="chico">📈</span></td>'+
      '<td class="lft">'+r.cls+'</td>'+
      '<td class="lft"><span class="tf">'+r.tf+'</span></td>'+
      '<td class="lft"><span class="setup" style="background:'+r.setupcol+'">'+r.emo+' '+r.setup+'</span> <span style="color:#8B6F47;font-size:9px">'+r.dir.toLowerCase()+'/'+r.trend.toLowerCase()+'</span></td>'+
      '<td style="font-weight:700;color:'+(r.dir==='Bull'?'#00875A':'#C0392B')+'">'+(r.swing>0?'+':'')+r.swing+'%</td>'+
      '<td>'+nw+'</td>'+
      '<td class="lft">'+td+' <span style="color:#8B6F47;font-size:10px">'+(r.w20==null?'':r.w20+'% wr')+'</span></td>'+
      '<td>'+r.n+'</td>'+
      '<td style="font-weight:700;color:'+c(r.m20)+'">'+pf(r.m20)+'</td>'+
      '<td>'+(r.w20==null?'—':r.w20+'%')+'</td>'+
      '<td style="font-weight:800;color:'+ACC+'">'+(r.escore||0).toFixed(1)+'</td>'+
      '<td class="lft"><span class="go">open ›</span></td></tr>';
  }});
  document.getElementById('tb').innerHTML=h||'<tr><td colspan="12" style="text-align:center;color:#8B6F47;padding:24px">No reversals match this filter.</td></tr>';
}}
function sortT(th){{const cc=+th.dataset.c;SORT.asc=(SORT.c===cc)?!SORT.asc:(cc===6);SORT.c=cc;render();}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BYID[id], sp=r&&r.spag;
  if(!sp){{location.href=r.href;return;}}
  const dirtxt=r.trade==='long'?'▲ Long':(r.trade==='short'?'▼ Short':'—');
  document.getElementById('mtitle').innerHTML='<b>'+r.inst+'</b> &mdash; '+r.tf+' '+r.emo+' '+r.setup+' ('+r.dir.toLowerCase()+' reversal, '+r.trend.toLowerCase()+'trend) &middot; '+sp.n+' prior';
  const md=sp.med[sp.med.length-1], md10=sp.med[10], md5=sp.med[5];
  const lv=sp.live||[], lday=lv.length-1, lret=lv.length?lv[lv.length-1]:null;
  let livetxt='';
  if(lv.length>1){{const mAt=sp.med[lday];livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">'+pf(lret)+' at session '+lday+'</b>'+(mAt!=null?' (median '+pf(mAt)+' by now)':'');}}
  else if(lv.length===1){{livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">signalled '+(sp.live_date||'now')+'</b> — path builds from here.';}}
  document.getElementById('mstats').innerHTML='<i>'+r.read+'.</i><br>Median forward &mdash; <b>5d</b> '+pf(md5)+' &middot; <b>10d</b> '+pf(md10)+' &middot; <b>20d</b> <b style="color:'+c(md)+'">'+pf(md)+'</b>. Trade from edge: <b style="color:'+c(r.trade==='short'?-1:1)+'">'+dirtxt+'</b>'+(r.w20==null?'':' ('+r.w20+'% of prior same-context reversals positive at 20d)')+'.'+livetxt;
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.9}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(122,46,122,0.08)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',line:{{color:'{ACCENT}',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  if(lv.length){{tr.push({{x:lv.map((_,i)=>i),y:lv,type:'scatter',mode:'lines+markers',line:{{color:'#B8860B',width:3.5}},marker:{{size:6,color:'#B8860B'}},hovertemplate:'live · session %{{x}} · %{{y}}%<extra></extra>',showlegend:false}});}}
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Gold = this occurrence · dashed = median of prior same-context reversals · 1–20 sessions',font:{{size:11.5}}}},
    xaxis:{{title:'Sessions after the signal',gridcolor:'#E8D5B0',range:[0,{FWD_H}],zeroline:false}},
    yaxis:{{title:'Return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]}},{{displayModeBar:false,responsive:true}});
  let th='<table style="width:100%;border-collapse:collapse;font-size:11.5px"><thead><tr style="background:#2C1A0A;color:#F5DEB3"><th style="text-align:left;padding:5px 8px">Signal</th><th style="text-align:right;padding:5px 8px">+5d</th><th style="text-align:right;padding:5px 8px">+10d</th><th style="text-align:right;padding:5px 8px">+21d</th></tr></thead><tbody>';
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

out = WEB / "reversal_trend.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)  ·  {len(ROWS)} reversals")
