"""
breadth_nhnl_study.py - S&P 500 252-day NEW HIGHS / NEW LOWS, CAP-WEIGHTED vs EQUAL-WEIGHT (Brad 2026-09-24).

Companion to breadth_ma_study.py and built the same way, on the same IBKR closes (data/sp500_closes_5y.parquet):
  new high  = today's close is the highest close of the trailing 252 sessions (today included)
  new low   = today's close is the lowest close of the trailing 252 sessions
  weighted  = share of INDEX WEIGHT at a new high / low (renormalised to names with 252 valid closes that day)
  regular   = share of NAMES at a new high / low
  net       = highs minus lows
plus the cap-minus-equal spread for each, and SPY forward 5 / 21 / 63-day returns when the spread sat where it sits today.

Closes, not intraday highs/lows (the archived model did the same). Today's weights and constituents are applied to all
of history (survivorship). The count of names behind every reading is stored (N) and printed.

  python breadth_nhnl_study.py            -> data/breadth_nhnl.parquet + web/breadth_nhnl.html
  (run breadth_ma_study.py first when the closes need refreshing)
"""
import sys, json
from pathlib import Path
import pandas as pd
D = Path(__file__).parent; sys.path.insert(0, str(D))
from spy_weights import fetch_spy_weights
from breadth_ma_study import pct

WIN = 252
KEYS = (("NH", "New highs"), ("NL", "New lows"), ("NET", "Net highs − lows"))


def build():
    p = pd.read_parquet(D / "data/sp500_closes_5y.parquet")
    ma = pd.read_parquet(D / "data/breadth_ma.parquet")
    w, _ = fetch_spy_weights()
    w.index = [t.replace(".", "-") for t in w.index]
    w = w[~w.index.duplicated()].reindex(p.columns).fillna(0)
    hi = p.rolling(WIN, min_periods=WIN).max()
    lo = p.rolling(WIN, min_periods=WIN).min()
    ok = hi.notna() & p.notna()
    nh, nl = (p >= hi) & ok, (p <= lo) & ok
    wok = ok.astype(float).mul(w, axis=1).sum(axis=1)
    out = pd.DataFrame(index=p.index)
    out["N"] = ok.sum(axis=1)
    out["WNH"] = nh.astype(float).mul(w, axis=1).sum(axis=1) / wok * 100
    out["WNL"] = nl.astype(float).mul(w, axis=1).sum(axis=1) / wok * 100
    out["UNH"] = nh.sum(axis=1) / out["N"] * 100
    out["UNL"] = nl.sum(axis=1) / out["N"] * 100
    out["WNET"], out["UNET"] = out["WNH"] - out["WNL"], out["UNH"] - out["UNL"]
    for k, _ in KEYS:
        out[f"S{k}"] = out[f"W{k}"] - out[f"U{k}"]
    out["SPY"], out["RSP"] = ma["SPY"].reindex(out.index), ma["RSP"].reindex(out.index)
    out = out[out["N"] >= 0.9 * len(p.columns)]                          # only days with (nearly) the whole index behind them
    out.to_parquet(D / "data/breadth_nhnl.parquet")
    return out, w, p, nh.iloc[-1], nl.iloc[-1]


def study(df):
    last = df.iloc[-1]
    rows = {}
    for k, _ in KEYS:
        rows[k] = dict(N=int(last["N"]), W=last[f"W{k}"], U=last[f"U{k}"], S=last[f"S{k}"], W_pct=pct(df[f"W{k}"], last[f"W{k}"]),
                       U_pct=pct(df[f"U{k}"], last[f"U{k}"]), S_pct=pct(df[f"S{k}"], last[f"S{k}"]),
                       W_5d=last[f"W{k}"] - df[f"W{k}"].iloc[-6], U_5d=last[f"U{k}"] - df[f"U{k}"].iloc[-6])
    fwd = {h: df["SPY"].shift(-h) / df["SPY"] - 1 for h in (5, 21, 63)}
    rel = {h: (df["SPY"].shift(-h) / df["SPY"]) / (df["RSP"].shift(-h) / df["RSP"]) - 1 for h in (5, 21, 63)}
    an = {}
    for k, _ in KEYS:
        s = df[f"S{k}"]; q = s.rank(pct=True); qt = q.iloc[-1]
        lo, hi = max(0, qt - .1), min(1, qt + .1)
        m = (q >= lo) & (q <= hi)
        ep = []                                                          # independent episodes: runs separated by > 30 days
        for t in df.index[m]:
            if not ep or (t - ep[-1]).days > 30: ep.append(t)
            else: ep[-1] = t
        r = {}
        for h in (5, 21, 63):
            f, b, rr = fwd[h][m].dropna(), fwd[h].dropna(), rel[h][m].dropna()
            r[h] = dict(n=len(f), win=float((f > 0).mean() * 100), med=float(f.median() * 100), base_win=float((b > 0).mean() * 100),
                        base_med=float(b.median() * 100), spy_vs_rsp=float(rr.median() * 100))
        an[k] = dict(band=(float(s[m].min()), float(s[m].max())), episodes=len(ep), fwd=r)
    return rows, an


def render(df, rows, an, since="2024-09-01"):
    """Same layout as web/breadth_ma.html: one panel per series (cap-wt vs equal-wt) + the spread panel + the tables."""
    d = df[df.index >= since]
    X = [t.strftime("%Y-%m-%d") for t in d.index]
    L = lambda s: [None if pd.isna(v) else round(float(v), 2) for v in s]
    tr, lay = [], {}
    for i, (k, lbl) in enumerate(KEYS, 1):
        ax = "" if i == 1 else str(i)
        tr += [dict(x=X, y=L(d[f"U{k}"]), name=f"Equal-wt", line=dict(color="#e0a458", width=1.4), xaxis=f"x{ax}", yaxis=f"y{ax}", legendgroup="u", showlegend=i == 1),
               dict(x=X, y=L(d[f"W{k}"]), name=f"Cap-wt", line=dict(color="#5fb3d9", width=1.8), fill="tonexty", fillcolor="rgba(95,179,217,.10)",
                    xaxis=f"x{ax}", yaxis=f"y{ax}", legendgroup="w", showlegend=i == 1)]
        lay[f"yaxis{ax}"] = dict(domain=[1 - i * .25 + .03, 1 - (i - 1) * .25], title=f"{lbl.split(' ')[0] if k != 'NET' else 'Net'}  %",
                                 gridcolor="#2a2f3a", zeroline=k == "NET", zerolinecolor="#556")
        lay[f"xaxis{ax}"] = dict(anchor=f"y{ax}", matches="x", showticklabels=False, gridcolor="#2a2f3a")
    for (k, lbl), c in zip(KEYS, ("#9aa5b1", "#c792ea", "#ff6b6b")):
        tr.append(dict(x=X, y=L(d[f"S{k}"]), name=f"Spread {lbl.lower()}", line=dict(color=c, width=1.3), xaxis="x4", yaxis="y4"))
    lay["yaxis4"] = dict(domain=[0, .22], title="cap − equal", gridcolor="#2a2f3a", zeroline=True, zerolinecolor="#556")
    lay["xaxis4"] = dict(anchor="y4", matches="x", gridcolor="#2a2f3a")
    lay.update(paper_bgcolor="#11141a", plot_bgcolor="#11141a", font=dict(color="#c9d1d9", family="IBM Plex Sans, sans-serif", size=12),
               height=900, margin=dict(l=60, r=20, t=20, b=40), legend=dict(orientation="h", y=1.04), hovermode="x unified")
    lbls = dict(KEYS)
    trs = "".join(
        f"<tr><td>{lbls[k]}</td><td>{r['N']}</td><td>{r['W']:.1f}%</td><td>p{r['W_pct']:.0f}</td><td>{r['W_5d']:+.1f}</td>"
        f"<td>{r['U']:.1f}%</td><td>p{r['U_pct']:.0f}</td><td>{r['U_5d']:+.1f}</td><td class=s>{r['S']:+.1f}</td><td>p{r['S_pct']:.0f}</td></tr>"
        for k, r in rows.items())
    ans = "".join(
        f"<tr><td>{lbls[k]} spread {a['band'][0]:+.1f} to {a['band'][1]:+.1f}</td><td>{a['episodes']}</td>" + "".join(
            f"<td>{v['win']:.0f}% <span class=m>({v['base_win']:.0f})</span></td><td>{v['med']:+.1f}% <span class=m>({v['base_med']:+.1f})</span></td>"
            for h, v in a["fwd"].items()) + "</tr>" for k, a in an.items())
    html = f"""<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>S&amp;P 500 New Highs &amp; Lows</title>
<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono&display=swap">
<script src="https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"></script>
<style>:root{{--bg:#11141a;--card:#181c24;--ln:#2a2f3a;--tx:#c9d1d9;--mu:#8b949e;--cap:#5fb3d9;--eq:#e0a458}}
body{{background:var(--bg);color:var(--tx);font:14px 'IBM Plex Sans',sans-serif;margin:0;padding:20px 16px;max-width:1200px;margin:auto}}
h1{{font-size:20px;margin:0 0 4px}} .sub{{color:var(--mu);margin-bottom:16px}} .wrap{{overflow-x:auto}}
table{{border-collapse:collapse;font:13px 'IBM Plex Mono',monospace;margin:8px 0 18px;font-variant-numeric:tabular-nums}}
th,td{{padding:5px 10px;border-bottom:1px solid var(--ln);text-align:right}} th:first-child,td:first-child{{text-align:left}}
th{{color:var(--mu);font-weight:400}} .s{{color:#ff8f8f;font-weight:600}} .m{{color:var(--mu)}} .cap{{color:var(--cap)}} .eq{{color:var(--eq)}}
.note{{color:var(--mu);font-size:12.5px;max-width:75ch}}</style></head><body>
<h1>S&amp;P 500: 252-day new highs &amp; new lows, <span class=cap>cap-weighted</span> vs <span class=eq>equal-weight</span></h1>
<div class=sub>As of the close on {df.index[-1]:%b %d, %Y} · {rows['NH']['N']} stocks with a full 252-day history · prices from IBKR (dividend-adjusted closes) · percentiles are against {df.index[0]:%b %Y}–today</div>
<div class=wrap><table><tr><th>Reading</th><th>Names</th><th>Cap-wt</th><th>pctile</th><th>5d Δ</th><th>Equal-wt</th><th>pctile</th><th>5d Δ</th><th>Spread</th><th>pctile</th></tr>{trs}</table></div>
<div id=c></div>
<h1 style="font-size:16px;margin-top:18px">SPY after a spread like today's <span class=m style="font-weight:400">(win % and median return; base rate in brackets)</span></h1>
<div class=wrap><table><tr><th>Condition</th><th>Episodes</th><th>5d win</th><th>5d med</th><th>21d win</th><th>21d med</th><th>63d win</th><th>63d med</th></tr>{ans}</table></div>
<p class=note>A new high or low is today's close at the top or bottom of the trailing 252 closes. Weighted readings are the share of index weight;
equal-weight readings are the share of stocks. Overlapping daily windows: the independent sample is the episode count, not the day count.
Today's SPY weights and today's constituents are applied to all of history.</p>
<script>Plotly.newPlot('c',{json.dumps(tr)},{json.dumps(lay)},{{displayModeBar:false,responsive:true}});</script></body></html>"""
    (D / "web/breadth_nhnl.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    df, w, p, nh, nl = build()
    rows, an = study(df)
    print(f"as of {df.index[-1]:%Y-%m-%d}  history {df.index[0]:%Y-%m-%d}..  names behind the reading, last 6 sessions: {list(df['N'].tail(6))}")
    for k, lbl in KEYS:
        r = rows[k]
        print(f"  {lbl:18} cap-wt {r['W']:5.1f}% (p{r['W_pct']:3.0f}, 5d {r['W_5d']:+5.1f})   equal {r['U']:5.1f}% (p{r['U_pct']:3.0f}, 5d {r['U_5d']:+5.1f})   spread {r['S']:+5.1f} (p{r['S_pct']:3.0f})")
    for k, lbl in KEYS:
        a = an[k]
        print(f"  {lbl} spread band {a['band'][0]:+.1f}..{a['band'][1]:+.1f}, {a['episodes']} episodes: " + " | ".join(
            f"{h}d win {v['win']:.0f}% (base {v['base_win']:.0f}) med {v['med']:+.2f}% (base {v['base_med']:+.2f}) SPYvsRSP {v['spy_vs_rsp']:+.2f}%" for h, v in a['fwd'].items()))
    top = w.sort_values(ascending=False)
    print("  at a 252d HIGH today (by weight):", ", ".join(f"{t} {w[t]:.1f}" for t in top.index if nh.get(t, False))[:600])
    print("  at a 252d LOW today (by weight):", ", ".join(f"{t} {w[t]:.1f}" for t in top.index if nl.get(t, False))[:600])
    render(df, rows, an)
    json.dump(dict(asof=str(df.index[-1].date()), rows=rows, analog=an), open(D / "data/breadth_nhnl_summary.json", "w"), indent=1, default=float)
