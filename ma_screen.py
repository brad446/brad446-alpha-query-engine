"""
ma_screen — multi-MA extreme screen + opportunity basket.

Scans a universe (stocks, ETFs, ratio spreads) for extreme MA-stretch reads vs
the 21 / 65 / 200-day MAs, re-based to each name's post-2021 distribution.
Generates a recency-weighted regime study for every extreme, builds:
  · web/extremes.html      — per-name 3-timeframe screen
  · web/opportunities.html — the Action Basket (best setups, ranked by edge)
and files everything into the Studies Library (web/data/query_studies.json).

  python ma_screen.py
"""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
import ma_query as Q
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

NAVY, GOLD, GREEN, RED, INK = Q.NAVY, Q.GOLD, Q.GREEN, Q.RED, Q.INK
WEB = Q.WEB
MAS, FWD, START = [21, 65, 200], 21, "2005-01-01"
REC_START = pd.Timestamp("2021-01-01")
HI, LO = 90, 10

UNIVERSE = [
    ("Mega-cap stocks", "stock", ["MSFT", "AAPL", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "LLY",
                                    "JPM", "XOM", "UNH", "V", "MA", "HD", "COST", "WMT", "NFLX", "AMD", "CRM"]),
    ("Index & sector ETFs", "etf", ["SPY", "QQQ", "IWM", "DIA", "XLK", "XLF", "XLE", "XLI", "XLP", "XLY",
                                     "XLV", "XLB", "XLU", "XLRE", "XLC", "SMH", "IBB", "XBI", "GLD", "TLT", "HYG"]),
    ("Ratio spreads", "ratio", ["IWF/IWD", "SPY/RSP", "QQQ/SPY", "SMH/SPY", "XLK/XLF", "IWM/SPY",
                                 "GLD/SLV", "XLY/XLP", "HYG/TLT"]),
]

# ── batch fetch every unique leg once ────────────────────────────────────────
tickers = set()
for _, _, specs in UNIVERSE:
    for sp in specs:
        tickers.update(x.strip() for x in sp.split("/")) if "/" in sp else tickers.add(sp)
print(f"Fetching {len(tickers)} tickers...")
raw = yf.download(sorted(tickers), start=START, progress=False, auto_adjust=True)["Close"]
if isinstance(raw, pd.Series): raw = raw.to_frame()

def series_of(spec):
    if "/" in spec:
        a, b = (x.strip() for x in spec.split("/"))
        if a not in raw.columns or b not in raw.columns: return None
        return (raw[a] / raw[b]).dropna()
    return raw[spec].dropna() if spec in raw.columns else None

# ── scan: current read per name × MA ─────────────────────────────────────────
recs = []
for group, kind, specs in UNIVERSE:
    for spec in specs:
        s = series_of(spec)
        if s is None or len(s) < max(MAS) + 80: continue
        reads = {}
        for ma in MAS:
            st = (s / s.rolling(ma).mean() - 1.0).dropna() * 100.0
            rec = st[st.index >= REC_START]
            if len(rec) < 120: rec = st
            cur = float(st.iloc[-1]); pct = float((rec.values <= cur).mean() * 100)
            reads[ma] = {"cur": cur, "pct": pct, "rec": rec}
        recs.append(dict(spec=spec, group=group, kind=kind, s=s, reads=reads))
print(f"Scanned {len(recs)} names × {len(MAS)} MAs")

# ── generate a recency study for every extreme + score the opportunity ───────
def score_opp(res, above):
    ts = res["ts_rw"] or res["ts_full"]
    if not ts: return None
    best = None
    for t in ts:                                        # best favorable move across horizons
        fav = (-t["med"] if above else t["med"])        # fade wants fwd<0 · long wants fwd>0
        favpos = (100 - t["pos"]) if above else t["pos"]
        if best is None or fav > best["fav"]:
            best = dict(fav=fav, h=t["h"], med=t["med"], favpos=favpos)
    n = res["n_recent"] or res["n_full"]
    conf = min(1.0, n / 8.0)
    return dict(edge=best["fav"], horizon=best["h"], raw=best["med"], favpos=best["favpos"], n=n,
                score=best["fav"] * conf * (best["favpos"] / 100 + 0.4))

opps, n_studies = [], 0
for r in recs:
    for ma in MAS:
        rd = r["reads"][ma]; pct = rd["pct"]
        if not (pct >= HI or pct <= LO): continue
        above = pct >= HI
        thr = round(float(np.percentile(rd["rec"].values, 90 if above else 10)), 1)
        res = Q.run(r["spec"], ma, thr, above, FWD, min(ma, 42), START, s=r["s"])
        if not res["ts"]: continue
        slug = r["spec"].replace("/", "-")
        fn = f"query_{slug}_{ma}d_{'a' if above else 'b'}{abs(thr):.0f}_{FWD}f.html"
        (WEB / fn).write_text(Q.study_html(res), encoding="utf-8"); n_studies += 1
        Q.register_study({"href": fn, "title": f'{r["spec"]} · {"+" if above else "−"}{abs(thr):.0f}% {"above" if above else "below"} {ma}d MA',
                          "date": res["end"], "category": "MA-Stretch Query",
                          "blurb": f'{r["spec"]} is at its {pct:.0f}th-pctile {ma}-day stretch (post-2021). Recency-weighted forward outcome from the {"top" if above else "bottom"} decile.',
                          "tags": [r["spec"], f"{ma}d MA", r["kind"]]})
        rd["study"] = fn
        op = score_opp(res, above)
        if op and op["edge"] >= 1.5 and op["n"] >= 3:
            opps.append({**op, "spec": r["spec"], "ma": ma, "kind": r["kind"], "cur": rd["cur"], "pct": pct,
                         "dir": "Fade" if above else "Long", "study": fn})
opps.sort(key=lambda o: -o["score"])
basket = opps[:18]
print(f"Generated {n_studies} studies · {len(opps)} opportunities · basket of {len(basket)}")

# ── shared bits ──────────────────────────────────────────────────────────────
KIND = {"stock": "Stock", "etf": "ETF", "ratio": "Ratio"}
def flag(pct):
    if pct >= 97: return ("🔴", RED)
    if pct >= HI: return ("🔴", RED)
    if pct <= 3: return ("🟢", GREEN)
    if pct <= LO: return ("🟢", GREEN)
    return ("·", "#8A7C63")
updated = pd.Timestamp(recs[0]["s"].index[-1]).strftime("%B %d, %Y") if recs else ""
CSS = f"""
*{{box-sizing:border-box}} body{{margin:0;background:#FAF7F0;color:{INK};font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14px}}
.wrap{{max-width:980px;margin:0 auto;padding:26px 22px 48px}}
.kick{{font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:{GOLD}}}
h1{{font-size:26px;margin:4px 0 2px;color:{NAVY}}} .sub{{font-size:13px;color:#5C4A38;margin-bottom:16px}}
.tabs{{display:flex;gap:8px;margin-bottom:14px}} .tabs a{{font-size:13px;font-weight:700;color:#8A7C63;text-decoration:none;padding:6px 13px;border-radius:8px;background:#fff;border:1px solid #E6DDCB}} .tabs a.on{{background:{NAVY};color:#fff;border-color:{NAVY}}}
.summ{{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:16px}} .sc{{background:#fff;border:1px solid #E6DDCB;border-radius:11px;padding:11px 15px;flex:1;min-width:130px}}
.sc .l{{font-size:10px;text-transform:uppercase;letter-spacing:.05em;color:#8A7C63;font-weight:700}} .sc .v{{font-size:20px;font-weight:800;color:{NAVY};margin-top:2px}}
.tw{{overflow-x:auto;border:1px solid #E6DDCB;border-radius:12px}} table{{width:100%;border-collapse:collapse;font-size:13px;background:#fff}}
th{{background:{NAVY};color:#D7E0EC;padding:8px 10px;font-size:10px;text-transform:uppercase;letter-spacing:.04em;text-align:left;white-space:nowrap}}
td{{padding:8px 10px;border-top:1px solid #F1EADC;vertical-align:middle;white-space:nowrap}} tr:hover{{background:#FAF6EE}}
.nm{{font-weight:800;color:{NAVY}}} .nm a{{color:{NAVY};text-decoration:underline}} .kd{{font-size:11px;color:#8A7C63}}
.mc{{font-variant-numeric:tabular-nums;font-weight:700}} .mc a{{color:inherit}} .pp{{font-size:10px;color:#8A7C63;font-weight:600}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}
.badge{{font-size:10px;font-weight:800;padding:2px 8px;border-radius:20px}} .b-long{{background:#E4F2E9;color:{GREEN}}} .b-fade{{background:#F6E4E4;color:{RED}}}
.rk{{color:#8A7C63;font-weight:700}} .edge{{font-weight:800}} .cv{{font-size:11.5px;color:#8A7C63}}
.cav{{background:#FBF4E6;border:1px solid #E8D9B8;border-radius:11px;padding:13px 16px;font-size:12.5px;color:#6A5A38;line-height:1.6;margin-top:20px}}
"""

# ── SCREEN page (per-name × 3 MAs) ───────────────────────────────────────────
def mval(rd):
    pct = rd["pct"]; ext = pct >= HI or pct <= LO
    fg, col = flag(pct)
    val = f'{rd["cur"]:+.1f}%'
    val = f'<a href="{rd["study"]}">{val}</a>' if rd.get("study") else val
    return (f'<td class="mc" style="color:{col if ext else "#5C4A38"}">{(fg + " ") if ext else ""}{val} '
            f'<span class="pp">{pct:.0f}</span></td>')
def extremity(r): return max(abs(r["reads"][ma]["pct"] - 50) for ma in MAS)
srows = "".join(
    f'<tr><td class="nm">{r["spec"]}</td><td class="kd">{KIND[r["kind"]]}</td>'
    + "".join(mval(r["reads"][ma]) for ma in MAS) + "</tr>"
    for r in sorted(recs, key=extremity, reverse=True))
n_ext = sum(1 for r in recs for ma in MAS if r["reads"][ma]["pct"] >= HI or r["reads"][ma]["pct"] <= LO)
screen = f"""<!doctype html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Extreme Reads · Multi-MA Screen</title><style>{CSS}</style></head><body><div class="wrap">
  <div class="kick">MA-Stretch Screen · Extreme Reads</div><h1>Who's at an extreme — 21 / 65 / 200-day</h1>
  <div class="sub">Each name's distance from its 21-, 65- and 200-day MA, ranked in its own <b>post-2021</b> distribution. 🔴 ≥{HI}th = overbought · 🟢 ≤{LO}th = oversold. The number after each read is its percentile. Click a flagged read for its recency-weighted regime study. As of {updated}.</div>
  <div class="tabs"><a href="extremes.html" class="on">Screen</a><a href="opportunities.html">Action Basket ({len(basket)})</a></div>
  <div class="summ"><div class="sc"><div class="l">Names</div><div class="v">{len(recs)}</div></div>
    <div class="sc"><div class="l">Extreme reads</div><div class="v">{n_ext}</div></div>
    <div class="sc"><div class="l">Studies</div><div class="v">{n_studies}</div></div>
    <div class="sc"><div class="l">Best opportunities</div><div class="v">{len(basket)}</div></div></div>
  <div class="tw"><table><thead><tr><th>Name</th><th>Type</th><th>vs 21-day</th><th>vs 65-day</th><th>vs 200-day</th></tr></thead><tbody>{srows}</tbody></table></div>
  <div class="cav"><b>How to read it.</b> A name can be overbought vs its 21-day (short-term stretched) yet below its 200-day (below the primary trend) — the three columns separate those. Percentiles are re-based to the post-2021 regime. Each study is recency-weighted (9-mo half-life) with the AI-era / rally regime breakdown. Educational research, not advice.</div>
</div></body></html>"""
(WEB / "extremes.html").write_text(screen, encoding="utf-8")

# ── ACTION BASKET (ranked opportunities) ─────────────────────────────────────
def conv(o):
    if o["n"] >= 6 and o["favpos"] >= 60: return ("High", GREEN)
    if o["n"] >= 4 and o["favpos"] >= 52: return ("Medium", GOLD)
    return ("Low", "#8A7C63")
def orow(o, i):
    b = "b-long" if o["dir"] == "Long" else "b-fade"
    cvl, cvc = conv(o)
    return (f'<tr><td class="rk">{i}</td>'
            f'<td class="nm"><a href="{o["study"]}">{o["spec"]}</a> <span class="kd">· {o["ma"]}d</span></td>'
            f'<td><span class="badge {b}">{"▲ Long" if o["dir"]=="Long" else "▼ Fade"}</span></td>'
            f'<td class="n">{o["cur"]:+.1f}% <span class="pp">p{o["pct"]:.0f}</span></td>'
            f'<td class="n edge" style="color:{GREEN}">+{o["edge"]:.1f}%</td><td class="n">{o["horizon"]}d</td>'
            f'<td class="n">{o["favpos"]:.0f}%</td><td class="n">{o["n"]}</td>'
            f'<td style="color:{cvc};font-weight:700;font-size:11.5px">{cvl}</td></tr>')
brows = "".join(orow(o, i) for i, o in enumerate(basket, 1))
nlong = sum(1 for o in basket if o["dir"] == "Long"); nfade = len(basket) - nlong
basket_pg = f"""<!doctype html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Action Basket · Best Setups</title><style>{CSS}</style></head><body><div class="wrap">
  <div class="kick">MA-Stretch Screen · Action Basket</div><h1>Best opportunities to review</h1>
  <div class="sub">The extreme reads with the strongest <b>recency-weighted forward edge</b>, ranked. <b>Edge</b> = the best favorable move across the 2/5/8/11/15/21-day term structure (up for oversold longs, down-capture for overbought fades); <b>Fav%</b> = the win rate in that direction. A statistical shortlist to <b>cross-check against the mandate</b> before any portfolio action — not orders.</div>
  <div class="tabs"><a href="extremes.html">Screen</a><a href="opportunities.html" class="on">Action Basket ({len(basket)})</a></div>
  <div class="summ"><div class="sc"><div class="l">Setups</div><div class="v">{len(basket)}</div></div>
    <div class="sc"><div class="l">▲ Long (oversold)</div><div class="v">{nlong}</div></div>
    <div class="sc"><div class="l">▼ Fade (overbought)</div><div class="v">{nfade}</div></div>
    <div class="sc"><div class="l">As of</div><div class="v" style="font-size:14px">{updated}</div></div></div>
  <div class="tw"><table><thead><tr><th>#</th><th>Setup</th><th>Direction</th><th>Now</th><th>Edge</th><th>Horizon</th><th>Fav%</th><th>n</th><th>Conviction</th></tr></thead><tbody>{brows}</tbody></table></div>
  <div class="cav"><b>Before acting.</b> Edge is a recency-weighted median over a thin, post-2021 sample (see n) — a probability tilt, not a promise. Cross-check every candidate against the TEF mandate (behavioral exhaustion, exit-before-entry, 20/30/30/20 ladder, size to the risk budget) and current market health before it earns a place in the book. Conviction blends sample size and the win rate. Educational research, not advice.</div>
</div></body></html>"""
(WEB / "opportunities.html").write_text(basket_pg, encoding="utf-8")
Q.register_study({"href": "opportunities.html", "title": "Action Basket — Best MA-Stretch Setups",
                  "date": pd.Timestamp(recs[0]["s"].index[-1]).strftime("%Y-%m-%d") if recs else "",
                  "category": "Screen", "blurb": f"Ranked shortlist of the {len(basket)} best MA-stretch setups (21/65/200-day) by recency-weighted forward edge — {nlong} long / {nfade} fade — each linked to its regime study.",
                  "tags": ["basket", "opportunities", "MA-stretch"]})
Q.register_study({"href": "extremes.html", "title": "Extreme Reads — Multi-MA Screen",
                  "date": pd.Timestamp(recs[0]["s"].index[-1]).strftime("%Y-%m-%d") if recs else "",
                  "category": "Screen", "blurb": f"Live screen of {len(recs)} names vs their 21/65/200-day MAs, ranked by post-2021 stretch percentile. {n_ext} extreme reads.",
                  "tags": ["screen", "MA-stretch", "extremes"]})
print(f"Saved: extremes.html + opportunities.html  (basket {len(basket)}: {nlong}L/{nfade}F)")
