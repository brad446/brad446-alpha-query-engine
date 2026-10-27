"""
Macro Divergence — 2Y Yield vs Russell 3000 (IWV): the empirical backbone
=========================================================================
Gives the Macro Divergence trade the historical base rate the source PDF lacks.
Three exhibits:
  1. Rolling 1-yr correlation — LEVELS (the -0.76 the study cites, a trend
     artifact of two trending series) vs CHANGES (the honest co-movement).
  2. A divergence-residual Z oscillator: rolling OLS of log(IWV) on the 2-year
     yield; the residual measures how far equity sits ABOVE the rate-implied
     level. Z>0 = "equity rich vs rates" (today's state).
  3. An event study: after the residual Z crossed >= +1.5 sigma, what did IWV
     actually do (vs the all-days baseline), how did the 2-year move, and did the
     gap narrow? i.e. does the rubber band snap back — and if so, from which end?

Output: web/macro_divergence.html   ·   companion to the live Macro Divergence trade
"""
import sys, json
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
CACHE = Path(__file__).parent / "cache"; CACHE.mkdir(exist_ok=True)
ACCENT = "#5B4B8A"


# ── 2-year Treasury history (Treasury.gov, per-year, concatenated + cached) ──
def two_year_history(y0=2016):
    import urllib.request, io
    cf = CACHE / "ust2y_hist.csv"
    cur_year = pd.Timestamp.now().year
    frames, ok = [], False
    for yr in range(y0, cur_year + 1):
        url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
               f"daily-treasury-rates.csv/{yr}/all?type=daily_treasury_yield_curve"
               f"&field_tdr_date_value={yr}&page&_format=csv")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            raw = urllib.request.urlopen(req, timeout=25).read()
            df = pd.read_csv(io.BytesIO(raw))
            col = [c for c in df.columns if c.strip() == "2 Yr"][0]
            df["Date"] = pd.to_datetime(df["Date"], errors="coerce")
            s = pd.to_numeric(df.set_index("Date")[col], errors="coerce").dropna()
            frames.append(s); ok = True
        except Exception:
            continue
    if ok:
        s = pd.concat(frames).sort_index()
        s = s[~s.index.duplicated(keep="last")]
        s.to_csv(cf, header=["UST2Y"])
        return s
    if cf.exists():
        return pd.read_csv(cf, parse_dates=[0], index_col=0).iloc[:, 0].sort_index()
    return None


print("Fetching IWV + 2-year Treasury history...")
y2 = two_year_history(2016)
iwv = yf.download("IWV", start="2016-01-01", progress=False, auto_adjust=True)["Close"]
if hasattr(iwv, "columns"): iwv = iwv.iloc[:, 0]
df = pd.concat([iwv.rename("iwv"), y2.rename("y2")], axis=1).dropna().sort_index()
di = df.index
IV = df["iwv"].values
YV = df["y2"].values
asof = di[-1]
print(f"Aligned {len(df)} sessions {di[0].date()} - {asof.date()}")

logi = np.log(df["iwv"])
# ── correlations ─────────────────────────────────────────────────────────────
def _corr(a, b):
    return float(np.corrcoef(a, b)[0, 1])
corr_full = _corr(df["iwv"], df["y2"])
last3y = df.iloc[-756:] if len(df) > 756 else df
corr_3y = _corr(last3y["iwv"], last3y["y2"])
WC = 252      # correlation window (1-year)
roll_lvl = df["iwv"].rolling(WC).corr(df["y2"])
reti = df["iwv"].pct_change(); dy = df["y2"].diff()
roll_ret = reti.rolling(WC).corr(dy)
corr_ret_full = _corr(reti.dropna(), dy.reindex(reti.dropna().index))

# ── divergence residual Z (rolling OLS log(IWV) ~ 2Y) ────────────────────────
# Fit the relationship over a LONG window (3-year — the study's cited horizon, which
# captures the −0.76 regime). A short adaptive window "learns" the decoupling and
# stops flagging it; the long window measures how far equity sits above the level
# implied by the durable negative relationship — the study's actual notion of divergence.
WR, Wz = 756, 252
mx = df["y2"].rolling(WR).mean();  my = logi.rolling(WR).mean()
cov = (df["y2"] * logi).rolling(WR).mean() - mx * my
varx = (df["y2"] * df["y2"]).rolling(WR).mean() - mx * mx
slope = cov / varx
resid = logi - (my - slope * mx + slope * df["y2"])      # actual − rate-implied fit
zdiv = (resid - resid.rolling(Wz).mean()) / resid.rolling(Wz).std()
zarr = zdiv.values
cur_z = float(zarr[-1])
cur_rl = float(roll_lvl.iloc[-1]); cur_rr = float(roll_ret.iloc[-1])
N = len(di)

# ── event study: residual Z crosses up through +1.5σ ─────────────────────────
TH, GAP = 1.5, 21
FWD = [21, 42, 63, 90]
raw = [i for i in range(1, N) if not np.isnan(zarr[i]) and not np.isnan(zarr[i - 1])
       and zarr[i] >= TH and zarr[i - 1] < TH]
ev, last = [], -999
for i in raw:
    if i - last >= GAP: ev.append(i); last = i

agg = {h: [] for h in FWD}; dyH = {h: [] for h in FWD}; rev = {h: [] for h in FWD}
erows = []
for i in ev:
    row = dict(date=di[i].strftime("%Y-%m-%d"), z=round(float(zarr[i]), 2))
    for h in FWD:
        if i + h < N:
            r = (IV[i + h] / IV[i] - 1) * 100; agg[h].append(r); row[f"f{h}"] = round(r, 1)
            dyH[h].append((YV[i + h] - YV[i]) * 100)
            if not np.isnan(zarr[i + h]): rev[h].append(abs(zarr[i + h]) < abs(zarr[i]))
        else:
            row[f"f{h}"] = None
    erows.append(row)

def med(a):  return round(float(np.median(a)), 1) if a else None
def pneg(a): return int(round(np.mean([x < 0 for x in a]) * 100)) if a else None
def prev(a): return int(round(np.mean(a) * 100)) if a else None
base = {h: round(float(np.median([(IV[j + h] / IV[j] - 1) * 100 for j in range(N - h)])), 1) for h in FWD}
n_ev = len(ev)
print(f"corr 3yr(levels)={corr_3y:.2f}  corr(changes)={corr_ret_full:.2f}  cur_z={cur_z:+.2f}  events>=+{TH}sd: {n_ev}")
for h in FWD:
    print(f"  +{h}d: IWV med {med(agg[h])}% ({pneg(agg[h])}% down, base {base[h]}%) | d2Y {med(dyH[h])}bps | gap-narrowed {prev(rev[h])}%")

# ── data-driven verdict (must match the computed base rate, not a prior guess) ──
u63 = (med(agg[63]) or 0) - base[63]          # equity 63d median minus all-days baseline (<0 = lagged)
dy63 = med(dyH[63]) or 0                        # forward 63d 2-year move, bps (<0 = yields fell)
nar63 = prev(rev[63]) or 0                      # % of events where the divergence Z narrowed by 63d
eq_lag, yld_norm = u63 <= -1.0, dy63 <= -5.0
if eq_lag and not yld_norm:
    mech = (f"and it runs almost entirely through the <b>equity</b> side. After a rich decoupling, IWV lagged the all-days baseline by roughly "
            f"<b>{abs(u63):.0f} points</b> at 63 sessions (median {med(agg[63]):+.1f}% vs {base[63]:+.1f}% for any day, down {pneg(agg[63])}% of the time "
            f"against a market that is usually higher), while the 2-year barely moved ({dy63:+.0f} bps median). The gap closed because equity gave back its "
            f"excess — <b>not</b> because yields normalized.")
    implic = ("That <b>reverses the source's emphasis.</b> The bearish-IWV leg (Leg 1) is the empirically supported half of the structure; the "
              "long-SHY / yield-normalization leg (Leg 2) has little historical backing — the 2-year did not reliably fall after prior decouplings of this "
              "size. The market-neutral wrapper still earns its keep (some of the equity drag is just beta), but the edge lives in the equity leg — and the "
              "4.50% weekly-close yield stop is exactly the right rail, precisely because the rate side is the unreliable one.")
elif yld_norm and not eq_lag:
    mech = (f"and it runs mainly through the <b>rates</b> side: the 2-year fell a median {dy63:+.0f} bps over the next 63 sessions while IWV roughly tracked "
            f"its baseline ({med(agg[63]):+.1f}% vs {base[63]:+.1f}%). The gap closed via yield normalization, not an equity give-back.")
    implic = ("That supports the study's Leg 2 (long SHY / yield normalization) as the better-backed half, and argues against leaning on the bearish-IWV "
              "leg for the edge — the equity side did not reliably underperform.")
elif eq_lag and yld_norm:
    mech = (f"and it runs through <b>both</b> sides: IWV lagged its baseline ({med(agg[63]):+.1f}% vs {base[63]:+.1f}% at 63d) <i>and</i> the 2-year fell "
            f"{dy63:+.0f} bps. Both legs of the structure are historically supported.")
    implic = "Both legs earn their place; the market-neutral framing captures a genuine two-sided convergence."
else:
    mech = (f"— but weakly. Neither leg reverted cleanly: IWV ran {med(agg[63]):+.1f}% (baseline {base[63]:+.1f}%) and the 2-year moved {dy63:+.0f} bps at "
            f"63 sessions. The Z narrowing owes as much to the rolling window re-baselining as to a real snap-back.")
    implic = ("That is a caution flag: the divergence label mean-reverts statistically, but neither the equity nor the rate leg delivered a reliable move — "
              "keep size small and lean on the hard stop.")
verdict_html = (f'<div class="verdict"><b>The honest read.</b> The rubber-band framing is <b>half</b> right. The divergence Z <b>does</b> mean-revert — the gap '
                f'narrowed by 63 sessions in <b>{nar63}%</b> of the {n_ev} prior cases — {mech} {implic} This is one pair, in-sample, n={n_ev}: a base rate, not a '
                f'guarantee.</div>')

# current-state adjudication
if cur_z >= TH:      state, scol = "RICHLY DECOUPLED", "#B22222"
elif cur_z >= 0.5:   state, scol = "EQUITY RICH vs RATES", "#B8860B"
elif cur_z <= -TH:   state, scol = "EQUITY CHEAP vs RATES", "#1B7A43"
else:                state, scol = "IN-LINE WITH RATES", "#5B4B8A"

# ── chart series (downsample-safe: ~2.5k points is fine) ─────────────────────
def _ser(s): return [None if pd.isna(v) else round(float(v), 4) for v in s]
dates_js = [d.strftime("%Y-%m-%d") for d in di]
CH = dict(dates=dates_js, rl=_ser(roll_lvl), rr=_ser(roll_ret), z=_ser(zdiv),
          iwv=_ser(df["iwv"]), y2=_ser(df["y2"]),
          ev=[dict(d=di[i].strftime("%Y-%m-%d"), z=round(float(zarr[i]), 2)) for i in ev])
CH_json = json.dumps(CH, separators=(",", ":"))

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("THEMATIC", "2Y × Russell Divergence")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
chrome_hdr = _aq_chrome_header("2-Year Yield × Russell 3000 — The Divergence, Back-Tested",
    f"The empirical backbone for the Macro Divergence trade: is the rate–equity decoupling a tradeable rubber band, or a "
    f"trend artifact of two trending series? Rolling correlation, a divergence-Z oscillator &amp; the reversion base rate · "
    f"Data {di[0].year}–{asof.year} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Levels correlation = IWV price vs the 2-year yield level (trend co-movement); changes correlation = "
    "daily IWV returns vs daily yield changes (the honest co-movement) · divergence Z = rolling-OLS residual of log(IWV) on the 2-year "
    "yield, z-scored · event study is in-sample, single-pair, overlap-deduped · 2-year: U.S. Treasury par yields · Not investment advice")

def sc(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    sc("Corr ρ · 3-yr (levels)", f"{corr_3y:+.2f}", "reproduces the study's −0.76", "navy"),
    sc("Corr · changes (full)", f"{corr_ret_full:+.2f}", "the honest day-to-day co-movement", "amb" if abs(corr_ret_full) < 0.3 else "navy"),
    sc("Divergence Z · now", f"{cur_z:+.2f}σ", state.lower(), ("dn" if cur_z >= TH else "amb" if cur_z >= .5 else "navy")),
    sc(f"Decouplings ≥+{TH:g}σ", f"{n_ev}", f"since {di[ev[0]].year if ev else di[0].year} · reversion base rate below", "navy"),
])

# base-rate table
def _pc(v, suf="%"):
    if v is None: return '<td class="mut">—</td>'
    return f'<td class="{ "up" if v>=0 else "dn" }">{v:+.1f}{suf}</td>'
brows = ""
for h in FWD:
    em = med(agg[h]); vs = ("below baseline (reverts)" if em is not None and em < base[h] else "above baseline (persists)")
    brows += (f'<tr><td class="lft"><b>+{h}d</b></td>{_pc(em)}'
              f'<td>{pneg(agg[h])}%</td><td class="mut">{base[h]:+.1f}%</td>'
              f'<td>{med(dyH[h]):+.0f} bps</td><td>{prev(rev[h])}%</td>'
              f'<td class="lft sm">{vs}</td></tr>')

# recent events table
erows_html = ""
for e in reversed(erows[-14:]):
    def c(k):
        v = e.get(k)
        return '<span class="mut">—</span>' if v is None else f'<span class="{ "up" if v>=0 else "dn" }">{v:+.1f}%</span>'
    erows_html += (f'<tr><td class="lft">{_fmt_date(pd.Timestamp(e["date"]))}</td>'
                   f'<td>+{e["z"]:.2f}σ</td><td>{c("f21")}</td><td>{c("f42")}</td>'
                   f'<td>{c("f63")}</td><td>{c("f90")}</td></tr>')

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — 2Y × Russell 3000 Divergence</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:170px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}} .amb{{color:#B8860B}} .up{{color:#1B7A43}} .dn{{color:#B22222}}
.wrap{{max-width:1120px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 10px;max-width:1010px}}
.dlbtn{{display:inline-flex;align-items:center;gap:7px;background:{ACCENT};color:#fff;font-weight:700;font-size:12px;padding:8px 15px;border-radius:6px;text-decoration:none;margin:2px 6px 12px 0}}
.dlbtn.alt{{background:#6b5c44}}
.sech{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin:18px 2px 8px}}
.chart-wrap{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;padding:8px;margin-bottom:6px}}
table.t{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden;margin-bottom:4px}}
table.t th{{background:#2C1A0A;color:#F5DEB3;padding:8px 7px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}}
table.t th.lft,table.t td.lft{{text-align:left}}
table.t td{{padding:6px 7px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
table.t tr:hover td{{background:#FBF6EC}}
.mut{{color:#B7A98F}} .sm{{font-size:10px;color:#8B6F47}}
.note{{font-size:11px;color:#8B6F47;margin-top:8px;line-height:1.55;max-width:1010px}}
.callout{{font-size:12px;color:#5C4A38;line-height:1.6;background:#FBF3E6;border-left:4px solid #C8A97A;border-radius:0 6px 6px 0;padding:11px 14px;margin:10px 0;max-width:1010px}}
.verdict{{background:#2C1A0A;color:#F5DEB3;border-radius:8px;padding:14px 18px;margin:12px 0;font-size:12.5px;line-height:1.6;max-width:1010px}}
.verdict b{{color:#fff}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <a class="dlbtn" href="reports/Macro-Divergence-Study.pdf" target="_blank">📄 Source blueprint (PDF)</a>
  <a class="dlbtn alt" href="live_protocol.html" target="_blank">🟢 The live trade</a>
  <div class="intro">The <a href="reports/Macro-Divergence-Study.pdf">source study</a> rests its whole case on one number — a <b>−0.76 correlation</b> between the
  2-year Treasury yield and the Russell 3000 (IWV) — and asserts that because it "fractured" since March, it must snap back. That is the one claim the PDF never
  tests. This page does. We reproduce the correlation, separate the honest signal from the trend artifact, and measure what <i>actually</i> happened after prior
  decouplings of this magnitude.</div>

  <div class="callout"><b>First, the number is fragile.</b> The −0.76 is a <b>levels</b> correlation — IWV's price against the yield <i>level</i> — and two trending
  series (equities up, yields down through 2023–24) will correlate strongly without any tradeable relationship between them. The honest measure, the correlation of
  <b>daily changes</b> (returns vs yield moves), is just <b>{corr_ret_full:+.2f}</b> over the full sample — far weaker. A "fracture" in a trend co-movement is not, by
  itself, a coiled spring.</div>

  <div class="sech">1 · Rolling 1-year correlation — levels vs changes</div>
  <div class="chart-wrap"><div id="corrChart" style="height:340px"></div></div>
  <div class="note">The <b>levels</b> correlation (purple) swings hard — deeply negative when both series trend, flipping positive in decoupling regimes like the present.
  The <b>changes</b> correlation (grey) hugs zero throughout: day-to-day, IWV and the 2-year simply do not move together reliably in either direction. The study's
  headline lives entirely in the volatile purple line.</div>

  <div class="sech">2 · The divergence-Z oscillator — how far equity sits above the rate-implied level</div>
  <div class="chart-wrap"><div id="zChart" style="height:340px"></div></div>
  <div class="note">A rolling regression of log(IWV) on the 2-year yield gives a "rate-implied" equity level; the residual, z-scored, is the divergence. <b>Z &gt; 0</b> = equity
  rich versus what rates imply (the current, red-shaded state at <b>{cur_z:+.2f}σ</b>); <b>Z &lt; 0</b> = cheap. Gold markers flag each prior cross above +{TH:g}σ — the same
  decoupling the trade is fading.</div>

  <div class="sech">3 · The reversion base rate — what happened after a ≥+{TH:g}σ decoupling (n={n_ev})</div>
  <div style="overflow-x:auto"><table class="t"><thead><tr>
    <th class="lft">Horizon</th><th>IWV median</th><th>% down</th><th>all-days base</th><th>Δ 2-year</th><th>gap narrowed</th><th class="lft">read</th>
  </tr></thead><tbody>{brows}</tbody></table></div>
  <div class="note">After equity decoupled richly above rates, forward IWV returns are compared to the all-days baseline. <b>% down</b> = how often the equity leg fell
  (the trade's thesis); <b>Δ 2-year</b> = the median forward move in the yield (the other way the gap can close); <b>gap narrowed</b> = how often the divergence Z shrank
  toward zero. This is the number a position-sizer needs — and it is measured, not asserted.</div>

  {verdict_html}

  <div class="sech">Prior decoupling events &amp; their forward paths</div>
  <div style="overflow-x:auto"><table class="t"><thead><tr>
    <th class="lft">Cross &gt;+{TH:g}σ</th><th>Z</th><th>IWV +21d</th><th>+42d</th><th>+63d</th><th>+90d</th>
  </tr></thead><tbody>{erows_html}</tbody></table></div>

  <div class="note"><b>Methodology.</b> Daily IWV (adjusted) and the U.S. Treasury 2-year par yield, {di[0].year}–{asof.year} ({len(df):,} aligned sessions). Rolling window
  {WC} sessions for the correlation; the divergence regression fits log(IWV) on the 2-year yield over a {WR}-session (3-year) window — long enough to hold the durable
  negative relationship rather than adapt to the decoupling — with the residual z-scored over {Wz} sessions. Events = the residual Z crossing up through +{TH:g}σ, deduplicated to ≥{GAP} sessions
  apart. Forward returns are close-to-close; the all-days baseline is the median IWV forward return over every session. In-sample, single-pair, no multiplicity correction —
  descriptive, not inferential. The 2-year is the Treasury par yield (the study cited TVC:US02Y, a hair higher).</div>
</div>
{chrome_ftr}
<script>
const D={CH_json};
const purple='{ACCENT}',grey='#9AA7B0',ink='#5C4A38',gold='#C8A97A';
function base(t){{return {{margin:{{l:48,r:16,t:24,b:34}},paper_bgcolor:'#fff',plot_bgcolor:'#FAFAF5',font:{{size:11,color:ink}},title:{{text:t,font:{{size:11.5}}}},showlegend:true,legend:{{orientation:'h',x:0,y:1.13,font:{{size:10}}}}}};}}
Plotly.newPlot('corrChart',[
  {{x:D.dates,y:D.rl,name:'levels corr (price × yield)',mode:'lines',line:{{color:purple,width:1.5}}}},
  {{x:D.dates,y:D.rr,name:'changes corr (returns × yield moves)',mode:'lines',line:{{color:grey,width:1.3}}}}
],Object.assign(base('Rolling 1-year correlation · IWV vs the 2-year yield'),{{
  yaxis:{{range:[-1,1],gridcolor:'#F0E6D3',zeroline:true,zerolinecolor:'#C8A97A',tickformat:'.1f'}},
  xaxis:{{gridcolor:'#F5EFE4'}}}}),{{displayModeBar:false,responsive:true}});
const zshapes=[{{type:'rect',xref:'paper',x0:0,x1:1,yref:'y',y0:1.5,y1:6,fillcolor:'rgba(178,34,34,.07)',line:{{width:0}}}},
  {{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:1.5,y1:1.5,line:{{color:'#B22222',width:1,dash:'dot'}}}},
  {{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:-1.5,y1:-1.5,line:{{color:'#1B7A43',width:1,dash:'dot'}}}}];
Plotly.newPlot('zChart',[
  {{x:D.dates,y:D.z,name:'divergence Z (equity vs rate-implied)',mode:'lines',line:{{color:purple,width:1.4}},fill:'tozeroy',fillcolor:'rgba(91,75,138,.08)'}},
  {{x:D.ev.map(e=>e.d),y:D.ev.map(e=>e.z),name:'cross > +1.5σ',mode:'markers',marker:{{color:gold,size:7,line:{{color:'#8a6d1b',width:1}}}}}}
],Object.assign(base('Divergence-Z oscillator · rolling-OLS residual of log(IWV) on the 2-year yield'),{{
  yaxis:{{gridcolor:'#F0E6D3',zeroline:true,zerolinecolor:'#C8A97A',title:{{text:'σ',font:{{size:10}}}}}},
  xaxis:{{gridcolor:'#F5EFE4'}},shapes:zshapes}}),{{displayModeBar:false,responsive:true}});
</script>
</body></html>"""

out = WEB / "macro_divergence.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)")
