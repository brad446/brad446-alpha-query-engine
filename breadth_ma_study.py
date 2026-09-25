"""
breadth_ma_study.py - S&P 500 % above the 21 / 50 / 200-day MAs, CAP-WEIGHTED vs EQUAL-WEIGHT (Brad 2026-09-24).

Rebuilds the MA-breadth piece of the retired weighted-breadth model (weighted_ad.py, archived) on fresh data:
  weighted % = share of INDEX WEIGHT whose close is above its own MA (renormalised to the names with a valid MA that day)
  regular  % = share of NAMES above their MA
for 21, 50 and 200 days, plus the cap-minus-equal spread at each MA and the 21-vs-50-vs-200 term structure.
Then an honest read: SPY forward 5 / 21 / 63-day returns when the spread sat where it sits today, against the base rate.

Caveats: today's SPY weights are applied to all of history (the archive did the same), and the universe is today's
constituents (survivorship). Both flatter the long history a little, not the recent readings.

  python breadth_ma_study.py            -> data/breadth_ma.parquet + web/breadth_ma.html
"""
import sys, json, warnings
from pathlib import Path
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
D = Path(__file__).parent; sys.path.insert(0, str(D))
from spy_weights import fetch_spy_weights

MAS = (21, 50, 200)
CACHE = D / "data/sp500_closes_5y.parquet"


def closes(tickers, duration="6 Y"):
    """Daily dividend-adjusted closes from IBKR (ADJUSTED_LAST). No yfinance: on 2026-09-22 it silently dropped a whole
    date for 443 of 503 names and the reading shrank to 60 stocks without anyone noticing."""
    import ib_fetch
    x = ib_fetch.hist_many(tickers, duration=duration, verbose=True)
    p = x["Close"] if x is not None else pd.DataFrame()
    miss = [t for t in tickers if t not in p.columns]
    if miss:                                                             # one retry for the names IBKR did not return
        y = ib_fetch.hist_many(miss, duration=duration, verbose=True)
        if y is not None: p = pd.concat([p, y["Close"]], axis=1)
    p.index = pd.to_datetime(p.index).normalize()
    p = p.loc[:, ~p.columns.duplicated()].sort_index()
    # a name missing ONE day between two good prints would blank every MA spanning it: carry the prior close for that
    # single day and COUNT it, so the fill is visible rather than silent
    interior = p.ffill().notna() & p.bfill().notna() & p.isna()
    if interior.values.sum():
        print(f"  filled {int(interior.values.sum())} single interior gaps from the prior close "
              f"({int(interior.any(axis=0).sum())} names)")
        p = p.where(~interior, p.ffill(limit=1))
    return p


def build():
    w, _ = fetch_spy_weights()
    w.index = [t.replace(".", "-") for t in w.index]
    w = w[~w.index.duplicated()]
    p = closes(list(w.index))
    p = p.dropna(axis=1, how="all")
    spy = closes(["SPY", "RSP"])
    p.to_parquet(CACHE)
    w = w.reindex(p.columns).fillna(0)
    out = pd.DataFrame(index=p.index)
    for n in MAS:
        ma = p.rolling(n, min_periods=n).mean()
        ok = ma.notna() & p.notna()
        up = (p > ma) & ok
        out[f"W{n}"] = up.astype(float).mul(w, axis=1).sum(axis=1) / ok.astype(float).mul(w, axis=1).sum(axis=1) * 100
        out[f"U{n}"] = up.sum(axis=1) / ok.sum(axis=1) * 100
        out[f"S{n}"] = out[f"W{n}"] - out[f"U{n}"]
        out[f"N{n}"] = ok.sum(axis=1)                                   # names behind this reading - always reported
    out["SPY"], out["RSP"] = spy["SPY"], spy["RSP"]
    out = out.dropna(subset=["W200", "U200"])
    thin = out["N200"][out["N200"] < 0.9 * out["N200"].rolling(20, min_periods=1).max()]
    if len(thin): print(f"  WARNING thin 200d coverage on {len(thin)} day(s), last {thin.index[-1]:%Y-%m-%d} = {thin.iloc[-1]} names")
    out.to_parquet(D / "data/breadth_ma.parquet")
    return out, w, p


def pct(s, v):
    return float((s.dropna() < v).mean() * 100)


def study(df):
    last = df.iloc[-1]
    rows = {}
    for n in MAS:
        rows[n] = dict(N=int(last[f"N{n}"]), W=last[f"W{n}"], U=last[f"U{n}"], S=last[f"S{n}"], W_pct=pct(df[f"W{n}"], last[f"W{n}"]),
                       U_pct=pct(df[f"U{n}"], last[f"U{n}"]), S_pct=pct(df[f"S{n}"], last[f"S{n}"]),
                       W_5d=last[f"W{n}"] - df[f"W{n}"].iloc[-6], U_5d=last[f"U{n}"] - df[f"U{n}"].iloc[-6])
    # forward SPY returns when the cap-minus-equal spread at each MA is in the same quintile as today
    fwd = {h: df["SPY"].shift(-h) / df["SPY"] - 1 for h in (5, 21, 63)}
    rel = {h: (df["SPY"].shift(-h) / df["SPY"]) / (df["RSP"].shift(-h) / df["RSP"]) - 1 for h in (5, 21, 63)}
    an = {}
    for n in MAS:
        s = df[f"S{n}"]; q = s.rank(pct=True); qt = q.iloc[-1]
        lo, hi = max(0, qt - .1), min(1, qt + .1)
        m = (q >= lo) & (q <= hi)
        r = {}
        for h in (5, 21, 63):
            f, b, rr = fwd[h][m].dropna(), fwd[h].dropna(), rel[h][m].dropna()
            r[h] = dict(n=len(f), win=float((f > 0).mean() * 100), med=float(f.median() * 100), base_win=float((b > 0).mean() * 100),
                        base_med=float(b.median() * 100), spy_vs_rsp=float(rr.median() * 100))
        an[n] = dict(band=(float(s[q >= lo].min()), float(s[q <= hi].max())), fwd=r)
    # term structure: 21 below 50 below 200 = short-term washout inside a longer uptrend, etc.
    return rows, an


def render(df, rows, an, since="2024-09-01"):
    """Standalone page: one panel per MA (cap-wt vs equal-wt, spread shaded) + the spread panel + today's table."""
    d = df[df.index >= since]
    X = [t.strftime("%Y-%m-%d") for t in d.index]
    L = lambda s: [None if pd.isna(v) else round(float(v), 2) for v in s]
    tr, lay = [], {}
    for i, n in enumerate(MAS, 1):
        ax = "" if i == 1 else str(i)
        tr += [dict(x=X, y=L(d[f"U{n}"]), name=f"Equal-wt {n}d", line=dict(color="#e0a458", width=1.4), xaxis=f"x{ax}", yaxis=f"y{ax}", legendgroup="u", showlegend=i == 1),
               dict(x=X, y=L(d[f"W{n}"]), name=f"Cap-wt {n}d", line=dict(color="#5fb3d9", width=1.8), fill="tonexty", fillcolor="rgba(95,179,217,.10)",
                    xaxis=f"x{ax}", yaxis=f"y{ax}", legendgroup="w", showlegend=i == 1)]
        lay[f"yaxis{ax}"] = dict(domain=[1 - i * .25 + .03, 1 - (i - 1) * .25], range=[0, 100], title=f"{n}d  %", gridcolor="#2a2f3a", zeroline=False)
        lay[f"xaxis{ax}"] = dict(anchor=f"y{ax}", matches="x", showticklabels=False, gridcolor="#2a2f3a")
    for n, c in zip(MAS, ("#9aa5b1", "#c792ea", "#ff6b6b")):
        tr.append(dict(x=X, y=L(d[f"S{n}"]), name=f"Spread {n}d", line=dict(color=c, width=1.3), xaxis="x4", yaxis="y4"))
    lay["yaxis4"] = dict(domain=[0, .22], title="cap − equal", gridcolor="#2a2f3a", zeroline=True, zerolinecolor="#556")
    lay["xaxis4"] = dict(anchor="y4", matches="x", gridcolor="#2a2f3a")
    lay.update(paper_bgcolor="#11141a", plot_bgcolor="#11141a", font=dict(color="#c9d1d9", family="IBM Plex Sans, sans-serif", size=12),
               height=900, margin=dict(l=60, r=20, t=20, b=40), legend=dict(orientation="h", y=1.04), hovermode="x unified")
    trs = "".join(
        f"<tr><td>{n}-day</td><td>{r['N']}</td><td>{r['W']:.1f}%</td><td>p{r['W_pct']:.0f}</td><td>{r['W_5d']:+.1f}</td>"
        f"<td>{r['U']:.1f}%</td><td>p{r['U_pct']:.0f}</td><td>{r['U_5d']:+.1f}</td><td class=s>{r['S']:+.1f}</td><td>p{r['S_pct']:.0f}</td></tr>"
        for n, r in rows.items())
    ans = "".join(
        f"<tr><td>{n}-day spread {a['band'][0]:+.0f} to {a['band'][1]:+.0f}</td>" + "".join(
            f"<td>{v['win']:.0f}% <span class=m>({v['base_win']:.0f})</span></td><td>{v['med']:+.1f}% <span class=m>({v['base_med']:+.1f})</span></td>"
            for h, v in a["fwd"].items()) + "</tr>" for n, a in an.items())
    html = f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>S&amp;P 500 MA Breadth</title>
<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono&display=swap">
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>:root{{--bg:#11141a;--card:#181c24;--ln:#2a2f3a;--tx:#c9d1d9;--mu:#8b949e;--cap:#5fb3d9;--eq:#e0a458}}
body{{background:var(--bg);color:var(--tx);font:14px 'IBM Plex Sans',sans-serif;margin:0;padding:20px 16px;max-width:1200px;margin:auto}}
h1{{font-size:20px;margin:0 0 4px}} .sub{{color:var(--mu);margin-bottom:16px}} .wrap{{overflow-x:auto}}
table{{border-collapse:collapse;font:13px 'IBM Plex Mono',monospace;margin:8px 0 18px;font-variant-numeric:tabular-nums}}
th,td{{padding:5px 10px;border-bottom:1px solid var(--ln);text-align:right}} th:first-child,td:first-child{{text-align:left}}
th{{color:var(--mu);font-weight:400}} .s{{color:#ff8f8f;font-weight:600}} .m{{color:var(--mu)}} .cap{{color:var(--cap)}} .eq{{color:var(--eq)}}
.note{{color:var(--mu);font-size:12.5px;max-width:75ch}}</style></head><body>
<h1>S&amp;P 500: % above the 21 / 50 / 200-day MAs, <span class=cap>cap-weighted</span> vs <span class=eq>equal-weight</span></h1>
<div class=sub>As of the close on {df.index[-1]:%b %d, %Y} · {rows[200]['N']} of {rows[21]['N']} stocks behind the 200-day reading · prices from IBKR (dividend-adjusted) · percentiles are against {df.index[0]:%b %Y}–today</div>
<div class=wrap><table><tr><th>MA</th><th>Names</th><th>Cap-wt</th><th>pctile</th><th>5d Δ</th><th>Equal-wt</th><th>pctile</th><th>5d Δ</th><th>Spread</th><th>pctile</th></tr>{trs}</table></div>
<div id=c></div>
<h1 style="font-size:16px;margin-top:18px">SPY after a spread this wide <span class=m style="font-weight:400">(win % and median return; base rate in brackets)</span></h1>
<div class=wrap><table><tr><th>Condition</th><th>5d win</th><th>5d med</th><th>21d win</th><th>21d med</th><th>63d win</th><th>63d med</th></tr>{ans}</table></div>
<p class=note>The first run of this page (yfinance) was wrong for Sep 22–24: one missing date left only 60 stocks behind the reading. This version uses IBKR and prints the stock count on every row. Overlapping daily windows: the independent sample is the number of separate episodes (about 10 at 50 days and 5 at 200 days), not the day count.
Today's SPY weights and today's constituents are applied to all of history.</p>
<script>Plotly.newPlot('c',{json.dumps(tr)},{json.dumps(lay)},{{displayModeBar:false,responsive:true}});</script></body></html>"""
    (D / "web/breadth_ma.html").write_text(html, encoding="utf-8")


if __name__ == "__main__" and "--render" in sys.argv:
    df = pd.read_parquet(D / "data/breadth_ma.parquet"); rows, an = study(df); render(df, rows, an); print("rendered web/breadth_ma.html"); sys.exit()

if __name__ == "__main__":
    df, w, p = build()
    rows, an = study(df)
    print(f"as of {df.index[-1]:%Y-%m-%d}  universe {p.shape[1]}  history {df.index[0]:%Y-%m-%d}..")
    print("  names behind each reading, last 6 sessions:"); print(df[[f"N{n}" for n in MAS]].tail(6).to_string())
    for n in MAS:
        r = rows[n]
        print(f"  {n:>3}d  cap-wt {r['W']:5.1f}% (p{r['W_pct']:3.0f}, 5d {r['W_5d']:+5.1f})   equal {r['U']:5.1f}% (p{r['U_pct']:3.0f}, 5d {r['U_5d']:+5.1f})   spread {r['S']:+5.1f} (p{r['S_pct']:3.0f})")
    for n in MAS:
        a = an[n]
        print(f"  spread {n}d band {a['band'][0]:+.1f}..{a['band'][1]:+.1f}: " + " | ".join(
            f"{h}d n{v['n']} win {v['win']:.0f}% (base {v['base_win']:.0f}) med {v['med']:+.2f}% (base {v['base_med']:+.2f}) SPYvsRSP {v['spy_vs_rsp']:+.2f}%" for h, v in a['fwd'].items()))
    render(df, rows, an)
    json.dump(dict(asof=str(df.index[-1].date()), rows=rows, analog=an), open(D / "data/breadth_ma_summary.json", "w"), indent=1, default=float)
