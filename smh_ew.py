"""
SMH Equal-Weight — the concentration lens on semiconductors
===========================================================
SMHEW is a synthetic, daily-rebalanced EQUAL-WEIGHT index of SMH's 25 holdings
(synthetic_symbols.py) — it reads the AVERAGE semi instead of the mega-cap tape.
This page charts it against cap-weighted SMH (the concentration premium), scores
every constituent's return + relative strength, and reads basket breadth.

Output: web/smh_ew.html
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import plotly.graph_objects as go
import plotly.io as pio

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _to_aq_theme)
import synthetic_symbols as ss

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
SYM = "SMHEW"; BENCH = "SMH"
ACCENT = ss.meta(SYM)["accent"]          # #B5179E magenta
GRN, RED, INK, MUT = "#1B7A43", "#B22222", "#0E1B2A", "#6B7A8A"
CFG = {"displayModeBar": False, "responsive": True}

print("Building SMH Equal-Weight...")
ew = ss.build_ohlc(SYM)
ewc = ew["Close"]
mem = ss.member_closes(SYM)
members = ss.members(SYM)
smh = yf.download(BENCH, start="2010-01-01", progress=False, auto_adjust=True)["Close"]
if isinstance(smh, pd.DataFrame): smh = smh.iloc[:, 0]
smh = smh.dropna()

# align
df = pd.concat([ewc.rename("EW"), smh.rename("SMH")], axis=1).dropna()
asof = df.index[-1]
prem = (df["SMH"] / df["EW"])                      # concentration premium (raw ratio)
prem_r = prem / prem.iloc[0] * 100                 # rebased for readability
prem_pctl = (prem.rank(pct=True).iloc[-1]) * 100
prem_ma = prem.rolling(200).mean()

def ret(s, n):
    if len(s) <= n: return np.nan
    return (s.iloc[-1] / s.iloc[-1 - n] - 1) * 100
def ytd(s):
    yr = s.index[-1].year
    base = s[s.index.year == yr]
    prev = s[s.index.year < yr]
    b = prev.iloc[-1] if len(prev) else base.iloc[0]
    return (s.iloc[-1] / b - 1) * 100

WINDOWS = [("1W", 5), ("1M", 21), ("3M", 63), ("6M", 126), ("1Y", 252)]
ew_ytd, smh_ytd = ytd(df["EW"]), ytd(df["SMH"])
# breadth: how many of 25 are above their own 50d MA
above50 = int(sum(1 for t in members if t in mem.columns
                  and mem[t].dropna().iloc[-1] > mem[t].dropna().rolling(50).mean().iloc[-1]))
n_live = int(ew["Volume"].iloc[-1])
ew_vs200 = (ewc.iloc[-1] / ewc.rolling(200).mean().iloc[-1] - 1) * 100

# ── constituent scorecard ─────────────────────────────────────────────────────
rows = []
ew_rets = {lbl: ret(df["EW"], n) for lbl, n in WINDOWS}
for t in members:
    if t not in mem.columns: continue
    s = mem[t].dropna()
    if len(s) < 30: continue
    r = {lbl: ret(s, n) for lbl, n in WINDOWS}
    r["YTD"] = ytd(s)
    r["t"] = t; r["px"] = float(s.iloc[-1])
    r["rs3m"] = r["3M"] - ew_rets["3M"]            # relative strength vs the basket, 3M
    rows.append(r)
rows.sort(key=lambda x: -(x["3M"] if np.isfinite(x["3M"]) else -1e9))

# ── premium-extreme mean-reversion study (the concentration spread trade) ──────
# When the SMH/EW premium is stretched, does it revert — i.e. does long-the-loser /
# short-the-winner pay? Trailing 2y percentile so each event is known in real time.
HZP = [5, 10, 21, 42, 63]
def _trailing_pct(s, win=504):
    v = s.values; out = np.empty(len(v))
    for i in range(len(v)):
        w = v[max(0, i - win + 1):i + 1]; out[i] = (w <= v[i]).mean()
    return pd.Series(out, index=s.index)
_pct = _trailing_pct(prem)
_ewv, _smhv = df["EW"].values, df["SMH"].values
def _events(mask, gap=21):
    idx = np.where(mask.values)[0]; out = []; last = -10**9
    for i in idx:
        if i - last >= gap and i < len(prem) - HZP[-1]: out.append(i); last = i
    return out
def _spread(i, h, longEW):
    ewr = _ewv[i + h] / _ewv[i] - 1; smr = _smhv[i + h] / _smhv[i] - 1
    return (ewr - smr) * 100 if longEW else (smr - ewr) * 100
def _paths(evs, longEW):
    return [[0.0] + [_spread(i, h, longEW) for h in range(1, 64) if i + h < len(prem)] for i in evs]
def _summ(P):
    med, q1, q3 = [], [], []
    for h in range(64):
        v = sorted(x[h] for x in P if h < len(x))
        if not v: med.append(None); q1.append(None); q3.append(None); continue
        med.append(v[len(v)//2]); q1.append(v[len(v)//4]); q3.append(v[3*len(v)//4])
    return med, q1, q3
rich_ev = _events(_pct >= 0.90); cheap_ev = _events(_pct <= 0.10)   # rich=mega-caps stretched, cheap=EW stretched
# the premium TRENDS (fading loses), so score the MOMENTUM trade — ride the current leader:
rich_p = _paths(rich_ev, False)   # premium rich → ride mega-caps: long SMH / short EW
cheap_p = _paths(cheap_ev, True)  # premium cheap → ride avg semi: long EW / short SMH
prem_now_pct = float(_pct.iloc[-1]) * 100
def _tbl(P):
    out = []
    for h in HZP:
        v = [x[h] for x in P if h < len(x)]
        if not v: out.append((h, None, 0, 0)); continue
        out.append((h, float(np.median(v)), sum(1 for z in v if z > 0) / len(v) * 100, len(v)))
    return out
rich_tbl, cheap_tbl = _tbl(rich_p), _tbl(cheap_p)

# ── figures ───────────────────────────────────────────────────────────────────
def fig_premium():
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=prem.index, y=prem.values, name="SMH / EW premium",
                             line=dict(color=ACCENT, width=1.7)))
    fig.add_trace(go.Scatter(x=prem_ma.index, y=prem_ma.values, name="200-day mean",
                             line=dict(color="#8894A4", width=1.3, dash="dash")))
    fig.update_layout(title="Concentration premium — cap-weight SMH ÷ equal-weight (rising = mega-caps leading, falling = the average semi leading)",
                      height=430, hovermode="x unified",
                      legend=dict(orientation="h", y=1.06, x=0))
    fig.update_yaxes(title="SMH / EW")
    return _to_aq_theme(fig)

def fig_dual(years=3):
    d = df[df.index >= asof - pd.Timedelta(days=365 * years)]
    d = d / d.iloc[0] * 100
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=d.index, y=d["EW"], name="SMH Equal-Weight",
                             line=dict(color=ACCENT, width=2)))
    fig.add_trace(go.Scatter(x=d.index, y=d["SMH"], name="SMH (cap-weight)",
                             line=dict(color="#2D6A9F", width=2)))
    fig.update_layout(title=f"Equal-weight vs cap-weight SMH — last {years} years, rebased to 100",
                      height=380, hovermode="x unified", legend=dict(orientation="h", y=1.08, x=0))
    fig.update_yaxes(title="growth of 100")
    return _to_aq_theme(fig)

def fig_rs():
    top = rows[:6]; bot = rows[-6:][::-1]
    names = [r["t"] for r in bot] + [r["t"] for r in top]
    vals = [r["rs3m"] for r in bot] + [r["rs3m"] for r in top]
    cols = [RED if v < 0 else GRN for v in vals]
    fig = go.Figure(go.Bar(x=vals, y=names, orientation="h", marker_color=cols,
                           text=[f"{v:+.0f}%" for v in vals], textposition="outside"))
    fig.update_layout(title="Relative strength vs the basket — 3-month leaders & laggards (name return − EW return)",
                      height=380, margin=dict(l=8, r=8))
    fig.update_xaxes(title="3M relative to EW (pts)")
    return _to_aq_theme(fig)

def fig_premstudy():
    x = list(range(64))
    rm, rq1, rq3 = _summ(rich_p); cm, cq1, cq3 = _summ(cheap_p)
    fig = go.Figure()
    fig.add_hline(y=0, line_color="#C7BCA3", line_width=1)
    fig.add_trace(go.Scatter(x=x + x[::-1], y=rq3 + rq1[::-1], fill="toself",
                             fillcolor="rgba(27,122,67,.10)", line=dict(width=0), hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=rm, line=dict(color=GRN, width=3),
                             name=f"Premium RICH → ride mega-caps: long SMH / short EW (n={len(rich_ev)})"))
    fig.add_trace(go.Scatter(x=x + x[::-1], y=cq3 + cq1[::-1], fill="toself",
                             fillcolor="rgba(45,106,159,.10)", line=dict(width=0), hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=cm, line=dict(color="#2D6A9F", width=3),
                             name=f"Premium CHEAP → ride avg semi: long EW / short SMH (n={len(cheap_ev)})"))
    fig.update_layout(title="The concentration premium TRENDS — forward spread from riding the leader after an extreme (fading it loses)",
                      height=400, hovermode="x unified", legend=dict(orientation="h", y=1.12, x=0))
    fig.update_xaxes(title="sessions forward"); fig.update_yaxes(title="spread return %", ticksuffix="%")
    return _to_aq_theme(fig)

divs = {k: pio.to_html(f, full_html=False, include_plotlyjs=False, config=CFG)
        for k, f in dict(prem=fig_premium(), dual=fig_dual(), rs=fig_rs(), study=fig_premstudy()).items()}

def _hrow(tbl):
    def c(v): return GRN if (v or 0) >= 0 else RED
    return "".join(f'<tr><td>{h}d</td>' +
                   (f'<td style="color:{c(m)}">{m:+.2f}%</td><td>{w:.0f}%</td><td>{n}</td>' if m is not None
                    else '<td>—</td><td>—</td><td>0</td>') + '</tr>'
                   for h, m, w, n in tbl)

# ── scorecard table html ──────────────────────────────────────────────────────
def c(v): return GRN if (v or 0) >= 0 else RED
def td(v): return f'<td style="color:{c(v)}">{v:+.1f}%</td>' if np.isfinite(v) else '<td>—</td>'
body = ""
for i, r in enumerate(rows, 1):
    body += (f'<tr><td class="rk">{i}</td><td class="tk"><b>{r["t"]}</b></td>'
             f'<td>{r["px"]:,.2f}</td>' + "".join(td(r[l]) for l, _ in WINDOWS) + td(r["YTD"]) +
             f'<td style="color:{c(r["rs3m"])};font-weight:700">{r["rs3m"]:+.1f}</td></tr>')

# ── stat strip ────────────────────────────────────────────────────────────────
lead = "EW" if ew_ytd > smh_ytd else "SMH"
def stat(k, v, s, col=INK):
    return f'<div class="stat"><div class="k">{k}</div><div class="v" style="color:{col}">{v}</div><div class="s">{s}</div></div>'
strip = "".join([
    stat("Concentration premium", f"{prem_pctl:.0f}<span style='font-size:13px'>th</span>",
         "percentile of SMH/EW vs history", (RED if prem_pctl >= 70 else GRN if prem_pctl <= 30 else INK)),
    stat("EW · YTD", f"{ew_ytd:+.1f}%", f"vs SMH {smh_ytd:+.1f}% — {lead} ahead", c(ew_ytd)),
    stat("Basket breadth", f"{above50}/25", "constituents &gt; their 50-day", (GRN if above50 >= 13 else RED)),
    stat("EW vs 200-day", f"{ew_vs200:+.1f}%", "equal-weight trend stretch", c(ew_vs200)),
    stat("Constituents", f"{n_live}", f"live · history to {df.index[0].year}", INK),
])

STAMP = _fmt_stamp(asof)
sub = (f"Daily-rebalanced equal-weight index of SMH's 25 holdings vs cap-weighted SMH · "
       f"history to {df.index[0].date()} · {_fmt_date(asof)}")
PLOTLY = '<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>'

CSS = """
<style>
:root{--acc:#B5179E;--ink:#0E1B2A;--mut:#6B7A8A;--line:#E6E1EC;--grn:#1B7A43;--red:#B22222;}
*{box-sizing:border-box}
body{margin:0;background:#F6F4F8;color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1180px;margin:0 auto;padding:20px 22px 60px}
.intro{background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px 22px;margin:16px 0 18px}
.intro h1{font-size:20px;margin:0 0 6px;letter-spacing:-.01em}
.intro p{font-size:13px;line-height:1.62;color:#3A4655;margin:8px 0 0;max-width:980px}
.intro code{background:#F3E8F1;color:#8A1A6E;padding:1px 6px;border-radius:5px;font-size:12px}
.strip{display:flex;flex-wrap:wrap;gap:10px;margin:0 0 18px}
.stat{flex:1 1 150px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:11px 14px}
.stat .k{font-size:10.5px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--mut)}
.stat .v{font-size:22px;font-weight:800;margin-top:3px;letter-spacing:-.02em}
.stat .s{font-size:11px;color:var(--mut);margin-top:1px}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:8px 12px 4px;margin-bottom:18px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:880px){.grid2{grid-template-columns:1fr}}
.sc{background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden;margin-bottom:18px}
.sc h2{font-size:15px;margin:0;padding:13px 16px;border-bottom:1px solid var(--line)}
.tblscroll{overflow-x:auto}
table.sct{width:100%;border-collapse:collapse;font-size:12.5px;min-width:760px}
table.sct th{background:#FAF7FB;color:var(--mut);font-size:10px;font-weight:700;letter-spacing:.03em;text-transform:uppercase;padding:8px 10px;text-align:right;border-bottom:2px solid var(--line);white-space:nowrap}
table.sct th:nth-child(-n+2){text-align:left}
table.sct td{padding:6px 10px;text-align:right;border-bottom:1px solid #F2EEF5;font-weight:600;white-space:nowrap}
table.sct td.tk,table.sct td.rk{text-align:left}
table.sct td.rk{color:#B4A9BE;width:22px}
table.sct td.tk b{font-size:12.5px}
table.sct tbody tr:hover{background:#FBF6FA}
table.hstab{border-collapse:collapse;font-size:12px}
table.hstab th{color:var(--mut);font-size:9.5px;text-transform:uppercase;letter-spacing:.03em;padding:3px 10px;text-align:right;border-bottom:1px solid var(--line)}
table.hstab th:first-child{text-align:left}
table.hstab td{padding:3px 10px;text-align:right;font-weight:600}
table.hstab td:first-child{text-align:left;color:var(--mut)}
.note{font-size:11.5px;color:var(--mut);margin:2px 2px 0;line-height:1.55}
</style>
"""

body_html = f"""
{_aq_chrome_header("SMH Equal-Weight — The Concentration Lens", sub)}
{_build_research_nav_html("TRADING IDEAS", "🔬 SMH Equal-Weight")}
{PLOTLY}{CSS}
<div class="wrap">
  <div class="intro">
    <h1>The average semi, not the mega-cap tape</h1>
    <p><b>SMHEW</b> is a synthetic, <b>daily-rebalanced equal-weight</b> index of SMH's 25 semiconductor holdings — each name counts the same 4%, so it reads what the <i>typical</i> chip stock is doing rather than being dominated by NVDA/TSM/AVGO. Compared against cap-weighted <code>SMH</code>, their ratio is the <b>concentration premium</b>: when it <b>rises</b>, leadership is narrowing into the mega-caps; when it <b>falls</b>, the move is broadening across the average semi. SMHEW is a first-class symbol on the platform — history to {df.index[0].year}, and usable in the Spread Lab and MA-Query just like an ETF.</p>
  </div>
  <div class="strip">{strip}</div>
  <div class="card">{divs['prem']}</div>
  <div class="grid2">
    <div class="card">{divs['dual']}</div>
    <div class="card">{divs['rs']}</div>
  </div>
  <div class="card" style="padding:8px 14px 14px">
    {divs['study']}
    <div style="display:flex;gap:22px;flex-wrap:wrap;margin-top:6px">
      <div><div style="font-size:11px;font-weight:700;color:{GRN};text-transform:uppercase;letter-spacing:.04em;margin-bottom:3px">Premium rich → ride mega-caps (long SMH / short EW)</div>
        <table class="hstab"><thead><tr><th>Fwd</th><th>Median</th><th>% up</th><th>n</th></tr></thead><tbody>{_hrow(rich_tbl)}</tbody></table></div>
      <div><div style="font-size:11px;font-weight:700;color:#2D6A9F;text-transform:uppercase;letter-spacing:.04em;margin-bottom:3px">Premium cheap → ride avg semi (long EW / short SMH)</div>
        <table class="hstab"><thead><tr><th>Fwd</th><th>Median</th><th>% up</th><th>n</th></tr></thead><tbody>{_hrow(cheap_tbl)}</tbody></table></div>
      <div style="flex:1 1 180px;font-size:11.5px;color:var(--mut);line-height:1.5;align-self:center">
        Premium now at the <b>{prem_now_pct:.0f}th</b> trailing-2y percentile. Events de-clustered ≥21 sessions. The premium <b>trends, it doesn't revert</b>: a positive median here means the stretch <b>persists</b>, so riding the current leader has paid and fading it has lost.</div>
    </div>
  </div>
  <div class="sc">
    <h2>Constituent scorecard — ranked by 3-month return · RS = relative to the equal-weight basket</h2>
    <div class="tblscroll">
      <table class="sct"><thead><tr><th>#</th><th>Name</th><th>Price</th>
        <th>1W</th><th>1M</th><th>3M</th><th>6M</th><th>1Y</th><th>YTD</th><th>RS 3M</th></tr></thead>
        <tbody>{body}</tbody></table>
    </div>
  </div>
  <div class="note">SMHEW = daily-rebalanced equal-weight of {len(members)} SMH holdings (validated to the source workbook's EW index to 1e-13). Each day earns the mean return of the constituents trading that day, so history runs back as far as the older names allow ({df.index[0].year}, {n_live} names today). Concentration premium = SMH ÷ SMHEW. RS 3M = a name's 3-month return minus the basket's. Adjusted closes, yfinance. Educational research, not advice.</div>
</div>
{_aq_chrome_footer(f"SMH Equal-Weight · {STAMP} · synthetic equal-weight basket vs cap-weighted SMH")}
"""

html = ("<!doctype html><html><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>SMH Equal-Weight — Alpha Query</title></head><body>"
        + body_html + "</body></html>")
(WEB / "smh_ew.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'smh_ew.html'}  ({len(html):,} bytes) · premium {prem_pctl:.0f}pctl · EW YTD {ew_ytd:+.1f}% vs SMH {smh_ytd:+.1f}% · breadth {above50}/25")
