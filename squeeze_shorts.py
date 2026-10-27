"""
JPM 3Q26 Top Shorts — Squeeze vs. Valid Short screen
====================================================
Runs J.P. Morgan's 3Q26 high-conviction short ideas through our own MA-stretch
(composite 21/65/200-day distance Z), RSI, trend and STORM forward-return read
to bucket each name as a BOUNCE / SQUEEZE RISK (washed-out or trending up —
dangerous to short) vs a VALID SHORT (extended into a fade, or downtrending with
a negative forward edge). A new addition to the Squeeze section.
Output: web/squeeze_shorts.html   Source: web/reports/JPM-Top-Shorts-3Q26.pdf
"""
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#7A2E2E"

# J.P. Morgan 3Q26 top short ideas — ticker: (company, rating, sector)
JPM = {
 "GFL": ("GFL Environmental", "UW", "Industrials"), "CAR": ("Avis Budget", "UW", "Consumer"),
 "BF-B": ("Brown-Forman", "UW", "Consumer"), "FND": ("Floor & Decor", "N", "Consumer"),
 "CVI": ("CVR Energy", "UW", "Energy"), "FCEL": ("FuelCell Energy", "UW", "Energy"),
 "IMO": ("Imperial Oil", "UW", "Energy"), "SOBO": ("South Bow", "UW", "Energy"),
 "RIG": ("Transocean", "UW", "Energy"), "FHI": ("Federated Hermes", "UW", "Financials"),
 "REXR": ("Rexford Industrial", "UW", "Financials"), "RYAN": ("Ryan Specialty", "UW", "Financials"),
 "UDR": ("UDR", "UW", "Financials"), "BMEA": ("Biomea Fusion", "UW", "Healthcare"),
 "MRNA": ("Moderna", "UW", "Healthcare"), "QDEL": ("QuidelOrtho", "UW", "Healthcare"),
 "RXST": ("RxSight", "UW", "Healthcare"), "KALU": ("Kaiser Aluminum", "UW", "Materials"),
 "MOS": ("Mosaic", "UW", "Materials"), "IREN": ("IREN", "UW", "Media/Tel"),
 "PINS": ("Pinterest", "N", "Media/Tel"), "SBGI": ("Sinclair", "UW", "Media/Tel"),
 "TU": ("TELUS", "UW", "Media/Tel"), "INTC": ("Intel", "UW", "Technology"),
 "WIX": ("Wix.com", "UW", "Technology"),
}

print("Fetching JPM short universe...")
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
tk = list(JPM)
d = yf.download(tk, start="2019-01-01", progress=False, auto_adjust=True)["Close"]
if isinstance(d, pd.Series): d = d.to_frame()
asof = d.dropna(how="all").index[-1]

def rsi(s, n=14):
    dl = s.diff(); up = dl.clip(lower=0).ewm(alpha=1/n).mean(); dn = (-dl.clip(upper=0)).ewm(alpha=1/n).mean()
    return 100 - 100 / (1 + up / dn)

def verdict(cz, r, fmed, fwin, above200, d200):
    if fmed is None:
        return ("INSUFFICIENT DATA", "na")
    if cz <= -1.3 or r <= 30:
        return ("SQUEEZE / BOUNCE RISK", "sq")                # washed out — shorting is late
    if above200 and d200 >= 20 and fmed >= 0:
        return ("POOR SHORT · UPTREND", "sq")                 # shorting fights strong momentum
    if fmed >= 1.5 and fwin >= 55:
        return ("BOUNCE LEAN", "sq")                          # STORM says it drifts up
    if cz >= 0.7 and not above200 and fmed <= -1:
        return ("VALID SHORT · FADE THE RIP", "vs")           # overbought rip in a downtrend
    if (not above200) and fmed <= -1:
        return ("VALID SHORT · TREND", "vs")                  # downtrend continuation
    if fmed <= -2:
        return ("VALID SHORT", "vs")
    return ("NEUTRAL / MIXED", "nt")

ROWS = []
for t in tk:
    if t not in d.columns:
        continue
    s = d[t].dropna()
    if len(s) < 300:
        ROWS.append(dict(t=t, name=JPM[t][0], rating=JPM[t][1], sector=JPM[t][2],
                         px=float(s.iloc[-1]) if len(s) else None, cz=None, rsi=None, d200=None,
                         r20=None, fmed=None, fwin=None, above=None, nfwd=0,
                         verdict="INSUFFICIENT DATA", vc="na"))
        continue
    ma21, ma65, ma200 = s.rolling(21).mean(), s.rolling(65).mean(), s.rolling(200).mean()
    zs = []
    for ma in (ma21, ma65, ma200):
        dd = s / ma - 1
        zs.append((dd - dd.rolling(504).mean()) / dd.rolling(504).std())
    cz = sum(zs) / 3
    czc = float(cz.iloc[-1]); cur = float(s.iloc[-1]); r = float(rsi(s).iloc[-1])
    m200 = float(ma200.iloc[-1]); above = cur > m200; d200 = (cur / m200 - 1) * 100
    r20 = (cur / float(s.iloc[-21]) - 1) * 100
    czv = cz.values; N = len(s); sv = s.values
    idx = [i for i in range(N - 22) if not np.isnan(czv[i]) and abs(czv[i] - czc) <= 0.4]
    fwd = np.array([sv[i + 21] / sv[i] - 1 for i in idx]) if idx else np.array([])
    fmed = round(float(np.median(fwd)) * 100, 1) if len(fwd) >= 8 else None
    fwin = int(round(float((fwd > 0).mean()) * 100)) if len(fwd) >= 8 else None
    if np.isnan(czc):
        czc, fmed, fwin = None, None, None
    v, vc = verdict(czc if czc is not None else 0, r, fmed, fwin, above, d200)
    ROWS.append(dict(t=t, name=JPM[t][0], rating=JPM[t][1], sector=JPM[t][2], px=round(cur, 2),
                     cz=round(czc, 2) if czc is not None else None, rsi=round(r), d200=round(d200, 1),
                     r20=round(r20, 1), fmed=fmed, fwin=fwin, above=above, nfwd=len(fwd),
                     verdict=v, vc=vc))

order = {"vs": 0, "nt": 1, "sq": 2, "na": 3}
ROWS.sort(key=lambda r: (order[r["vc"]], -(r["fmed"] if r["fmed"] is not None else 0)))
n_vs = sum(1 for r in ROWS if r["vc"] == "vs")
n_sq = sum(1 for r in ROWS if r["vc"] == "sq")
n_nt = sum(1 for r in ROWS if r["vc"] == "nt")
print(f"Screened {len(ROWS)} JPM shorts · {n_vs} valid shorts · {n_sq} bounce/squeeze risk · {n_nt} neutral")
for r in ROWS:
    print(f"  {r['t']:5s} {r['verdict']:26s} cz {str(r['cz']):>5s}  fwd21 {str(r['fmed']):>5s} / {str(r['fwin']):>4s}")

# ── Earnings — key dates & post-report results ───────────────────────────────
# For each short, fetch its earnings calendar. Names that have REPORTED into
# their 3Q26 key date get a post-report reaction + since-move, and a verdict on
# whether the move confirmed our valid-short (down) / squeeze-risk (up) call.
import time
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
def mdY(x): return f"{MON[x.month-1]} {x.day}, {x.year}"
CACHE = Path(__file__).parent / "cache"; CACHE.mkdir(exist_ok=True)
ECACHE = CACHE / "jpm_earnings.json"
try:    ecache = json.loads(ECACHE.read_text())
except Exception: ecache = {}

def _naive(v):
    x = pd.Timestamp(v)
    return x.tz_localize(None) if x.tzinfo is not None else x

def fetch_earn(t):
    try:
        ed = yf.Ticker(t).get_earnings_dates(limit=16)
        if ed is None or not len(ed): return None
        return sorted({_naive(x).normalize().strftime("%Y-%m-%d") for x in ed.index})
    except Exception:
        return None

print("Fetching earnings dates...")
got_n = 0
for t in tk:
    g = fetch_earn(t)
    if g: ecache[t] = g; got_n += 1
    time.sleep(0.2)
try:    ECACHE.write_text(json.dumps(ecache))
except Exception: pass
print(f"  earnings dates: {got_n}/{len(tk)} live · {len(ecache)} cached")

ROWD = {r["t"]: r for r in ROWS}
asof_d = pd.Timestamp(asof).normalize()
CALL_DATE = pd.Timestamp("2026-07-11")   # screen publication / thesis anchor — only
                                         # count earnings that land ON OR AFTER our call
earn_rows = []
for t in tk:
    ds = [pd.Timestamp(x) for x in ecache.get(t, [])]
    past = [x for x in ds if x <= asof_d]; fut = [x for x in ds if x > asof_d]
    last_e = max(past) if past else None; next_e = min(fut) if fut else None
    rr = ROWD.get(t, {}); vc = rr.get("vc"); call = rr.get("verdict", "—")
    s = d[t].dropna() if t in d.columns else pd.Series(dtype=float)
    reaction = since = None
    reported = last_e is not None and CALL_DATE <= last_e <= asof_d
    if reported and len(s):
        pre = s[s.index < last_e]
        if len(pre):
            prepx = float(pre.iloc[-1]); curpx = float(s.iloc[-1])
            since = round((curpx / prepx - 1) * 100, 1)
            after = s[s.index > last_e]
            if len(after): reaction = round((float(after.iloc[0]) / prepx - 1) * 100, 1)
    status = None
    if reported and since is not None and vc in ("vs", "sq"):
        down = since < 0
        status = "conf" if ((down and vc == "vs") or (not down and vc == "sq")) else "against"
    earn_rows.append(dict(t=t, call=call, vc=vc, last_e=last_e, next_e=next_e,
                          reported=reported, reaction=reaction, since=since, status=status))

def _esort(e):
    if e["reported"]:            return (0, -e["last_e"].toordinal())
    if e["next_e"] is not None:  return (1, e["next_e"].toordinal())
    return (2, 0)
earn_rows.sort(key=_esort)
n_rep  = sum(1 for e in earn_rows if e["reported"])
n_conf = sum(1 for e in earn_rows if e["status"] == "conf")
n_ag   = sum(1 for e in earn_rows if e["status"] == "against")
n_up   = sum(1 for e in earn_rows if not e["reported"] and e["next_e"] is not None)
print(f"  reported into key dates: {n_rep} ({n_conf} confirmed / {n_ag} against) · {n_up} upcoming")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("ANALYTICS", "Short Screen")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
chrome_hdr = _aq_chrome_header("JPM 3Q26 Top Shorts — Squeeze vs. Valid Short",
    f"J.P. Morgan's high-conviction short ideas run through our MA-stretch (composite 21/65/200-day Z), RSI, trend "
    f"&amp; STORM forward-return read — bucketed into <b>valid shorts</b> vs <b>bounce / squeeze risk</b> · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Composite Z = blended 21/65/200-day MA-distance Z-score vs 2-yr history · STORM fwd21 = median forward "
    "21-session return (and win-rate) when the name was at a similar stretch · a <b>valid short</b> is extended into a fade or downtrending "
    "with a negative forward edge; a <b>bounce/squeeze risk</b> is washed-out or trending up · analysis is technical, not a view on JPM's fundamentals · Not investment advice")

def sc(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    sc("JPM shorts", f"{len(ROWS)}", "high-conviction ideas, 3Q26", "navy"),
    sc("✓ Valid shorts", f"{n_vs}", "extended fade / downtrend + neg edge", "vsx"),
    sc("⚠ Bounce / squeeze", f"{n_sq}", "washed-out or uptrending — short risk", "sqx"),
    sc("⏱ Reported since screen", f"{n_rep}", f"{n_conf} confirmed · {n_ag} against · {n_up} pending", "navy"),
])

VC = {"vs": ("#B22222", "VALID"), "sq": ("#1B7A43", "BOUNCE"), "nt": ("#8B6F47", "MIXED"), "na": ("#8B6F47", "N/A")}
def dcell(v, suf="%"):
    if v is None: return '<td class="mut">—</td>'
    return f'<td class="{ "up" if v>=0 else "dn" }">{v:+.1f}{suf}</td>'
rows_html = ""
for r in ROWS:
    col = VC[r["vc"]][0]
    fwd = (f'<span class="{ "up" if (r["fmed"] or 0)>=0 else "dn" }">{r["fmed"]:+.1f}%</span> / {r["fwin"]}%'
           if r["fmed"] is not None else '<span class="mut">—</span>')
    czt = (f'<span class="{ "dn" if (r["cz"] or 0)<0 else "up" }">{r["cz"]:+.2f}</span>' if r["cz"] is not None else '—')
    trend = ('<span class="up">▲ up</span>' if r["above"] else '<span class="dn">▼ down</span>') if r["above"] is not None else '—'
    rows_html += (
        f'<tr><td class="lft"><b>{r["t"]}</b> <span class="rat">{r["rating"]}</span></td>'
        f'<td class="lft nm">{r["name"]}</td><td class="lft sec">{r["sector"]}</td>'
        f'<td>{("$"+format(r["px"],",.2f")) if r["px"] else "—"}</td>'
        f'<td>{czt}</td><td>{r["rsi"] if r["rsi"] is not None else "—"}</td>'
        f'<td class="lft">{trend}<span class="d2"> {("%+.0f%%"%r["d200"]) if r["d200"] is not None else ""}</span></td>'
        f'{dcell(r["r20"])}<td>{fwd}</td>'
        f'<td class="lft"><span class="verd" style="color:{col};border-color:{col}">{r["verdict"]}</span></td></tr>')

# scatter data
sca = [dict(t=r["t"], x=r["cz"], y=r["fmed"], vc=r["vc"], nm=r["name"])
       for r in ROWS if r["cz"] is not None and r["fmed"] is not None]
sca_json = json.dumps(sca, separators=(",", ":"))

# ── earnings results section ─────────────────────────────────────────────────
def _pct(v):
    if v is None: return '<span class="mut">—</span>'
    return f'<span class="{ "up" if v>=0 else "dn" }">{v:+.1f}%</span>'
erows = ""
for e in earn_rows:
    ccol = (VC.get(e["vc"], ("#8B6F47",))[0]) if e["vc"] else "#8B6F47"
    if e["reported"]:
        dstr = mdY(e["last_e"]); when = f'{(asof_d - e["last_e"]).days}d ago'
        rc, scl = _pct(e["reaction"]), _pct(e["since"])
        st = ('<span class="st ok">✓ confirmed</span>' if e["status"] == "conf"
              else '<span class="st bad">✗ against</span>' if e["status"] == "against"
              else '<span class="mut">—</span>')
    elif e["next_e"] is not None:
        dstr = mdY(e["next_e"]); when = f'in {(e["next_e"] - asof_d).days}d'
        rc = scl = '<span class="mut">—</span>'; st = '<span class="st pend">⏳ pending</span>'
    else:
        dstr = "—"; when = ""; rc = scl = '<span class="mut">—</span>'; st = '<span class="mut">unknown</span>'
    erows += (f'<tr><td class="lft"><b>{e["t"]}</b></td>'
              f'<td class="lft"><span class="verd" style="color:{ccol};border-color:{ccol}">{e["call"]}</span></td>'
              f'<td class="lft">{dstr}</td><td class="lft when">{when}</td>'
              f'<td>{rc}</td><td>{scl}</td><td class="lft">{st}</td></tr>')

earn_section = f"""
  <div class="sech">⏱ Earnings — key dates &amp; post-report results</div>
  <div class="intro" style="margin-bottom:8px">Each short tracked into its <b>next earnings date</b> — the key catalyst for a short thesis — with results scored only for reports landing
  <b>on or after our July 11 screen</b> (so the calendar fills in as names report through 3Q26). For a name that has <b>reported</b>, the post-report
  reaction and the move since tell us whether the technical read held: <b style="color:#1B7A43">✓ confirmed</b> means the name moved the way our call
  implied (valid shorts <i>down</i>, squeeze-risks <i>up</i>). <b>{n_rep} reported since the screen</b> ·
  <b style="color:#1B7A43">{n_conf} confirmed</b> · <b style="color:#B22222">{n_ag} against</b> · {n_up} still pending.</div>
  <div style="overflow-x:auto;max-width:780px"><table class="t"><thead><tr>
    <th class="lft">Ticker</th><th class="lft">Our call</th><th class="lft">Earnings date</th><th class="lft">When</th>
    <th>Reaction 1d</th><th>Since</th><th class="lft">Result</th>
  </tr></thead><tbody>{erows}</tbody></table></div>
  <div class="note">Earnings dates via Yahoo Finance (future quarters are estimates, subject to confirmation). <b>Reaction 1d</b> = first close after the
  report vs the last close before it; <b>Since</b> = latest close vs that pre-earnings close. Move coloring is by direction (green up / red down); the
  <b>Result</b> column applies the short-thesis lens. A dash means history is too short or the date is unconfirmed.</div>"""

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — JPM 3Q26 Shorts Screen</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}} .vsx{{color:#B22222}} .sqx{{color:#1B7A43}}
.wrap{{max-width:1240px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 10px;max-width:1010px}}
.dlbtn{{display:inline-flex;align-items:center;gap:7px;background:{ACCENT};color:#fff;font-weight:700;font-size:12px;padding:8px 15px;border-radius:6px;text-decoration:none;margin:2px 2px 12px}}
.grid2{{display:flex;gap:16px;flex-wrap:wrap;margin-bottom:6px}}
.g-l{{flex:1.7;min-width:360px}} .g-r{{flex:1;min-width:300px}}
.chart-wrap{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:8px;height:100%}}
table.t{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.t th{{background:#2C1A0A;color:#F5DEB3;padding:8px 7px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}}
table.t th.lft,table.t td.lft{{text-align:left}}
table.t td{{padding:6px 7px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.t tr:hover td{{background:#FBF6EC}}
.up{{color:#1B7A43}} .dn{{color:#B22222}} .mut{{color:#B7A98F}}
.rat{{font-size:8.5px;font-weight:800;background:#7A2E2E;color:#fff;padding:1px 5px;border-radius:8px}}
.nm{{color:#3C2A1A}} .sec{{font-size:10px;color:#8B6F47}} .d2{{font-size:9px;color:#8B6F47}}
.verd{{font-size:9.5px;font-weight:800;border:1.5px solid;border-radius:5px;padding:2px 7px;white-space:nowrap}}
.st{{font-size:9.5px;font-weight:800;border-radius:5px;padding:2px 7px;white-space:nowrap}}
.st.ok{{color:#1B7A43;background:#E4F2E9}} .st.bad{{color:#B22222;background:#F7E4E4}} .st.pend{{color:#8B6F47;background:#F0E6D3}}
.when{{font-size:10px;color:#8B6F47}}
.sech{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin:16px 2px 9px}}
.note{{font-size:11px;color:#8B6F47;margin-top:9px;line-height:1.55}}
.leg{{display:flex;gap:14px;flex-wrap:wrap;font-size:11px;margin:4px 2px 10px;color:#5C4A38}}
.dot{{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px;vertical-align:middle}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <a class="dlbtn" href="reports/JPM-Top-Shorts-3Q26.pdf" target="_blank">📄 JPM source list (3Q26)</a>
  <div class="intro">J.P. Morgan surveyed its top analysts for their highest-conviction short ideas into 3Q26. We ran each through our own
  technicals — the <b>composite MA-stretch Z</b> (blended 21/65/200-day distance vs 2-yr history), <b>RSI</b>, <b>trend</b> (vs the 200-day),
  recent momentum, and a <b>STORM forward-return read</b> (median &amp; win-rate over the next 21 sessions when the name was at a similar
  stretch) — to separate the <b style="color:#B22222">valid shorts</b> (extended into a fade, or downtrending with a negative forward edge)
  from the <b style="color:#1B7A43">bounce / squeeze risks</b> (washed-out or trending up, where shorting invites a squeeze). This is a
  purely technical timing overlay on JPM's fundamental calls.</div>
  <div class="leg">
    <span><span class="dot" style="background:#B22222"></span>Valid short</span>
    <span><span class="dot" style="background:#1B7A43"></span>Bounce / squeeze risk</span>
    <span><span class="dot" style="background:#8B6F47"></span>Neutral / mixed</span>
  </div>
  <div class="grid2">
    <div class="g-l"><div style="overflow-x:auto"><table class="t"><thead><tr>
      <th class="lft">Ticker</th><th class="lft">Company</th><th class="lft">Sector</th><th>Price</th>
      <th>Stretch Z</th><th>RSI</th><th class="lft">Trend</th><th>20d</th><th>STORM fwd21</th><th class="lft">Verdict</th>
    </tr></thead><tbody>{rows_html}</tbody></table></div></div>
    <div class="g-r"><div class="chart-wrap"><div id="scatter" style="height:340px"></div></div></div>
  </div>
  <div class="note"><b>How to read it:</b> the bottom-right of the map (extended up, negative forward edge) is the sweet spot for a short;
  the top-left (washed-out, positive forward edge) is where a short is most likely to get squeezed. <b>Stretch Z</b> &lt; 0 = below the moving-average
  complex, &gt; 0 = above it. <b>STORM fwd21</b> is the median forward 21-session return at the name's current stretch — positive favours a bounce,
  negative favours continuation lower. Small-history names may lack a forward read.</div>
{earn_section}
</div>
{chrome_ftr}
<script>
const S={sca_json};
const cmap={{vs:'#B22222',sq:'#1B7A43',nt:'#8B6F47'}};
const tr=[{{x:S.map(p=>p.x),y:S.map(p=>p.y),text:S.map(p=>p.t),mode:'markers+text',type:'scatter',
  textposition:'top center',textfont:{{size:9,color:'#5C4A38'}},
  marker:{{size:11,color:S.map(p=>cmap[p.vc]),line:{{color:'#fff',width:1}}}},
  hovertext:S.map(p=>p.nm+' — Z '+p.x+', fwd21 '+p.y+'%'),hoverinfo:'text'}}];
Plotly.newPlot('scatter',tr,{{margin:{{l:46,r:14,t:26,b:40}},paper_bgcolor:'#fff',plot_bgcolor:'#FAFAF5',font:{{size:11,color:'#5C4A38'}},
  title:{{text:'Stretch vs. forward edge · bottom-right = short, top-left = squeeze risk',font:{{size:11}}}},
  xaxis:{{title:'Composite stretch Z (← washed out · extended →)',gridcolor:'#F0E6D3',zeroline:true,zerolinecolor:'#C8A97A'}},
  yaxis:{{title:'STORM fwd-21d median (%)',ticksuffix:'%',gridcolor:'#F0E6D3',zeroline:true,zerolinecolor:'#C8A97A'}},
  showlegend:false}},{{displayModeBar:false,responsive:true}});
</script>
</body></html>"""

out = WEB / "squeeze_shorts.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)")
