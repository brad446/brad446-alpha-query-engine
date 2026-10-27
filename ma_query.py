"""
ma_query — MA-stretch event-study query engine.

Ask: "what happens after <TICKER> is more than X% above/below its N-day MA,
over the next M sessions?" — against full history, de-clustered, with a baseline
comparison and a regime breakdown. Prints a console summary AND renders a
self-contained study page into web/ (citable dossier).

  python ma_query.py MSFT --ma 21 --above 18 --fwd 30
  python ma_query.py XLE  --ma 50 --below -12 --fwd 42 --gap 30
"""
import argparse, sys, json
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

NAVY, GOLD, GREEN, RED, INK = "#0E2340", "#B8935A", "#1B7A43", "#B22222", "#1A1508"
WEB = Path(__file__).parent / "web"
REG = WEB / "data" / "query_studies.json"
HORIZONS = [2, 5, 8, 11, 15, 21]                    # short-duration forward-return term structure
RECENCY_START = pd.Timestamp("2021-01-01")          # post-Covid regime window (recency weights span this)
HALFLIFE_M = 9.0                                     # FASTER recency tilt (was 18): w = 10 · 0.5^(months_ago/HL) — weights the last ~year hard
REGIMES = [                                          # named regime windows (label, start | None=full, hex colour)
    ("Full history", None,         "#9AA0A6"),
    ("Post-Covid",   "2021-01-01", "#2D6A9F"),
    ("AI era",       "2023-04-01", "#6554C0"),       # ~ChatGPT/AI market regime
    ("Rally",        "2023-10-30", "#0E9AA5"),       # the 10/30/23 bottom
]


def _wmedian(v, w):
    o = np.argsort(v); v = np.asarray(v, float)[o]; w = np.asarray(w, float)[o]
    return float(v[np.searchsorted(np.cumsum(w), w.sum() / 2.0)])


def _ts_from(evi, s, weights=None):
    """Forward-return term structure from event positional indices (weights=None → equal-weight)."""
    out = []
    for h in HORIZONS:
        rs, ws = [], []
        for k, i in enumerate(evi):
            if i + h < len(s):
                p0 = float(s.iloc[i])
                rs.append((float(s.iloc[i + h]) / p0 - 1) * 100)
                ws.append(weights[k] if weights is not None else 1.0)
        if not rs:
            continue
        rs = np.array(rs); ws = np.array(ws)
        if weights is not None and ws.sum() > 0:
            med = _wmedian(rs, ws); mean = float(np.average(rs, weights=ws)); pos = float(ws[rs > 0].sum() / ws.sum() * 100)
        else:
            med = float(np.median(rs)); mean = float(rs.mean()); pos = float((rs > 0).mean() * 100)
        bh = ((s.shift(-h) / s - 1).dropna().values) * 100.0
        out.append({"h": h, "n": len(rs), "med": med, "mean": mean, "pos": pos,
                    "lo": float(rs.min()), "hi": float(rs.max()),
                    "p25": float(np.percentile(rs, 25)), "p75": float(np.percentile(rs, 75)),
                    "base": float(np.median(bh))})
    return out


def _one(tk, start):
    tk = tk.strip()
    try:                                                # synthetic baskets (e.g. SMHEW) behave like a real ticker
        import synthetic_symbols as _ss
        if _ss.is_synth(tk.upper()):
            return _ss.close_series(tk.upper()).loc[str(start):].dropna()
    except Exception:
        pass
    s = yf.download(tk, start=start, progress=False, auto_adjust=True)["Close"]
    return (s.iloc[:, 0] if getattr(s, "ndim", 1) > 1 else s).dropna()


def fetch_series(spec, start):
    """A single ticker, or a ratio spread 'A/B' → the A/B price ratio series."""
    if "/" in spec:
        a, b = spec.split("/", 1)
        return (_one(a, start) / _one(b, start)).dropna()
    return _one(spec, start)


def register_study(meta):
    """Append/replace a computed study in web/data/query_studies.json (the Studies Library feed)."""
    REG.parent.mkdir(exist_ok=True)
    reg = []
    if REG.exists():
        try: reg = json.loads(REG.read_text(encoding="utf-8"))
        except Exception: reg = []
    reg = [m for m in reg if m.get("href") != meta["href"]]
    reg.append(meta)
    reg.sort(key=lambda m: m.get("date", ""), reverse=True)
    REG.write_text(json.dumps(reg), encoding="utf-8")


def run(spec, ma, thr, above, fwd, gap, start, s=None):
    if s is None:
        s = fetch_series(spec, start)
    s = s.dropna()
    if len(s) < ma + fwd + 50:
        raise SystemExit(f"Not enough history for {spec}.")
    mavg = s.rolling(ma).mean()
    stretch = (s / mavg - 1.0).dropna() * 100.0
    idx = s.index
    cur = float(stretch.iloc[-1])
    rec_st = stretch[stretch.index >= RECENCY_START]
    cur_pct = float((rec_st.values <= cur).mean() * 100) if len(rec_st) else float((stretch.values <= cur).mean() * 100)
    cur_pct_full = float((stretch.values <= cur).mean() * 100)
    ext_max = float(stretch.max()); ext_min = float(stretch.min())

    breach = (stretch > thr) if above else (stretch < thr)
    events, last_i = [], -10 ** 9                        # de-clustered event positional indices (full history)
    for dt in stretch.index[breach]:
        i = idx.get_loc(dt)
        if i - last_i >= gap:
            events.append(i); last_i = i
    last_date = idx[-1]
    recent = [i for i in events if idx[i] >= RECENCY_START]
    rw = [10.0 * 0.5 ** (((last_date - idx[i]).days / 30.44) / HALFLIFE_M) for i in recent]   # half-life weights

    regimes = []                                         # forward-return term structure per named regime window
    for name, startd, color in REGIMES:
        evi = events if startd is None else [i for i in events if idx[i] >= pd.Timestamp(startd)]
        regimes.append({"name": name, "start": startd, "color": color, "n": len(evi),
                        "ts": _ts_from(evi, s) if evi else []})
    ts_full = regimes[0]["ts"]
    ts_rw = _ts_from(recent, s, rw)                      # recency-weighted headline (faster half-life)
    head = ts_rw or ts_full
    at = lambda tl, h: next((t for t in tl if t["h"] == h), (tl[-1] if tl else None))
    hf, ff = at(head, fwd), at(ts_full, fwd)
    regime_delta = (hf["med"] - ff["med"]) if (hf and ff) else None

    rows = []                                            # for the scatter / event log (full events, recent-flagged)
    for i in events:
        if i + fwd >= len(s): continue
        p0 = float(s.iloc[i]); pF = float(s.iloc[i + fwd]); win = s.iloc[i:i + fwd + 1].values.astype(float)
        rows.append({"date": idx[i], "stretch": float(stretch.loc[idx[i]]), "fwd": (pF / p0 - 1) * 100,
                     "mfe": (win.max() / p0 - 1) * 100, "mae": (win.min() / p0 - 1) * 100,
                     "recent": bool(idx[i] >= RECENCY_START)})
    _rr = [r for r in rows if r["recent"]] or rows
    base = ((s.shift(-fwd) / s - 1).dropna().values) * 100.0
    res = dict(
        ticker=spec, is_ratio=("/" in spec), ma=ma, thr=thr, above=above, fwd=fwd, gap=gap,
        ts=head, ts_full=ts_full, ts_rw=ts_rw, regimes=regimes, halflife=HALFLIFE_M, regime_delta=regime_delta,
        recency_start=str(RECENCY_START.date()), n_full=len(events), n_recent=len(recent),
        start=str(idx[0].date()), end=str(idx[-1].date()), ndays=len(stretch),
        close=float(s.iloc[-1]), ma_lvl=float(mavg.iloc[-1]), cur=cur, cur_pct=cur_pct, cur_pct_full=cur_pct_full,
        ext_max=ext_max, ext_min=ext_min, in_breach=bool(breach.iloc[-1]),
        n_raw=int(breach.sum()), n_events=len(events), n_use=(len(recent) if ts_rw else len(events)), rows=rows,
        med=hf["med"] if hf else None, mean=hf["mean"] if hf else None, pos=hf["pos"] if hf else None,
        lo=hf["lo"] if hf else None, hi=hf["hi"] if hf else None,
        p25=hf["p25"] if hf else None, p75=hf["p75"] if hf else None,
        mfe=float(np.median([r["mfe"] for r in _rr])) if _rr else None,
        mae=float(np.median([r["mae"] for r in _rr])) if _rr else None,
        base_med=float(np.median(base)), base_pos=float((base > 0).mean() * 100),
    )
    return res


# ── console ──────────────────────────────────────────────────────────────────
def console(r):
    dir_ = "more than %+.1f%% ABOVE" % r["thr"] if r["above"] else "more than %.1f%% BELOW" % r["thr"]
    print(f"\n=== {r['ticker']}: RECENCY-WEIGHTED forward returns when {dir_} its {r['ma']}-day MA ===")
    print(f"history {r['start']}→{r['end']} · recency window from {r['recency_start']} · half-life {r['halflife']:.0f}mo · de-clustered ≥{r['gap']}d")
    print(f"current: {r['cur']:+.1f}% vs {r['ma']}d MA · {r['cur_pct']:.0f}th pctile (2021+) / {r['cur_pct_full']:.0f}th (all-time) · {'IN BREACH' if r['in_breach'] else 'not in breach'}")
    print(f"events: {r['n_full']} full-history · {r['n_recent']} since 2021" + ("   ⚠ THIN recent sample" if r["n_recent"] < 5 else ""))
    if not r["ts"]:
        print("no qualifying events."); return
    print("median forward return by regime:   " + "  ".join(f"{h:>5}d" for h in HORIZONS))
    for rg in r["regimes"] + [{"name": "RECENCY-WTD", "n": r["n_recent"], "ts": r["ts_rw"]}]:
        m = {t['h']: t for t in rg['ts']}
        row = "  ".join((f"{m[h]['med']:+5.1f}%" if h in m else "   —  ") for h in HORIZONS)
        print(f"  {rg['name']:<13} n={rg['n']:>3}   {row}")
    if r["regime_delta"] is not None:
        print(f"regime delta ({r['fwd']}d): {r['regime_delta']:+.1f} pts  (recency-weighted − full-history median)")
    print()


# ── study page ────────────────────────────────────────────────────────────────
def scatter_svg(rows, start, end):
    if not rows: return ""
    VW, VH, PX, PR, PY, PH = 760, 300, 52, 748, 16, 236
    PW, B = PR - PX, PY + PH
    fs = [x["fwd"] for x in rows]
    mn, mx = min(0, min(fs)), max(0, max(fs)); pad = (mx - mn) * 0.12 or 2; mn -= pad; mx += pad
    t0 = pd.Timestamp(start).value; t1 = pd.Timestamp(end).value
    sx = lambda dt: PX + ((pd.Timestamp(dt).value - t0) / (t1 - t0) if t1 > t0 else 0) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    f = lambda n: f"{n:.1f}"
    med = float(np.median(fs))
    s = [f'<svg viewBox="0 0 {VW} {VH}" class="sc" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#EDE6D6"/>')
        s.append(f'<text x="{PX-6}" y="{gy+3:.1f}" text-anchor="end" class="axl">{gv:+.0f}%</text>')
    if mn < 0 < mx:
        s.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#8A7C63" stroke-width="1.2"/>')
    s.append(f'<line x1="{PX}" y1="{sy(med):.1f}" x2="{PR}" y2="{sy(med):.1f}" stroke="{GOLD}" stroke-width="1.4" stroke-dasharray="5 3"/>')
    s.append(f'<text x="{PR}" y="{sy(med)-5:.1f}" text-anchor="end" class="medl">median {med:+.1f}%</text>')
    for x in rows:
        col = GREEN if x["fwd"] >= 0 else RED
        rec = x.get("recent")
        s.append(f'<circle cx="{sx(x["date"]):.1f}" cy="{sy(x["fwd"]):.1f}" r="{6 if rec else 4.3}" fill="{col}" fill-opacity=".72" stroke="{"#B8935A" if rec else "#fff"}" stroke-width="{2.2 if rec else 1}"/>')
    import datetime as _dt
    for yr in range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1, max(1, (pd.Timestamp(end).year - pd.Timestamp(start).year) // 6 or 1)):
        gx = sx(pd.Timestamp(f"{yr}-01-01"))
        if PX <= gx <= PR:
            s.append(f'<text x="{gx:.1f}" y="{B+16}" text-anchor="middle" class="axl">{yr}</text>')
    s.append(f'<text x="{PX}" y="{VH-2}" class="axl">each dot = one event · y = forward {rows and ""}return</text>')
    return "".join(s) + "</svg>"


BLUE = "#2D6A9F"; GREY = "#9AA0A6"
def ts_svg(r):
    """Median forward-return term structure — one line per regime window + the recency-weighted headline."""
    series = [(rg["ts"], rg["color"], 1.7, rg["name"]) for rg in r["regimes"] if rg["ts"] and rg["n"] >= 3]
    if r["ts_rw"]:
        series.append((r["ts_rw"], NAVY, 2.9, "recency-weighted"))
    base_ts = r["ts_full"] or r["ts"]
    series = [x for x in series if x[0]]
    if not series or not base_ts: return ""
    VW, VH, PX, PR, PY, PH = 560, 208, 52, 548, 14, 150
    B, PW = PY + PH, PR - PX
    allv = [t["med"] for ts, *_ in series for t in ts] + [t["base"] for t in base_ts] + [0.0]
    mn, mx = min(allv), max(allv); pad = (mx - mn) * 0.18 or 1; mn -= pad; mx += pad
    hs = [t["h"] for t in base_ts]; hmin, hmax = min(hs), max(hs)
    sx = lambda h: PX + ((h - hmin) / (hmax - hmin) if hmax > hmin else 0) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    s = [f'<svg viewBox="0 0 {VW} {VH}" class="sc" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        s.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#EDE6D6"/>')
        s.append(f'<text x="{PX-6}" y="{gy+3:.1f}" text-anchor="end" class="axl">{gv:+.1f}%</text>')
    if mn < 0 < mx:
        s.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#8A7C63" stroke-width="1.1"/>')
    bl = "M" + "".join((("L" if i else "") + f"{sx(t['h']):.1f} {sy(t['base']):.1f} ") for i, t in enumerate(base_ts))
    s.append(f'<path d="{bl}" fill="none" stroke="{GOLD}" stroke-width="1.3" stroke-dasharray="4 3"/>')
    for ts, c, w, lb in series:
        ml = "M" + "".join((("L" if i else "") + f"{sx(t['h']):.1f} {sy(t['med']):.1f} ") for i, t in enumerate(ts))
        s.append(f'<path d="{ml}" fill="none" stroke="{c}" stroke-width="{w}" opacity="{1 if lb == "recency-weighted" else .85}"/>')
    for t in series[-1][0]:
        cc = GREEN if t["med"] >= 0 else RED
        s.append(f'<circle cx="{sx(t["h"]):.1f}" cy="{sy(t["med"]):.1f}" r="4.2" fill="{cc}" stroke="#fff" stroke-width="1.2"/>')
    for t in base_ts:
        s.append(f'<text x="{sx(t["h"]):.1f}" y="{B+16}" text-anchor="middle" class="axl">{t["h"]}d</text>')
    return "".join(s) + "</svg>"


def study_html(r):
    above = r["above"]
    dirtxt = f'&gt; {r["thr"]:+.0f}% <b>above</b>' if above else f'&gt; {abs(r["thr"]):.0f}% <b>below</b>'
    spec = f'{r["ticker"]} &nbsp;·&nbsp; {dirtxt} its {r["ma"]}-day MA &nbsp;·&nbsp; forward {r["fwd"]} sessions'
    bearish = r["med"] is not None and r["med"] < 0
    tone = RED if bearish else GREEN
    # regime breakdown by decade
    from collections import Counter
    dec = Counter(f'{(x["date"].year//10)*10}s' for x in r["rows"])
    decbar = " ".join(f'<span class="dchip">{k} <b>{v}</b></span>' for k, v in sorted(dec.items()))
    dom = dec.most_common(1)[0] if dec else ("—", 0)
    dom_share = round(dom[1] / max(1, r["n_use"]) * 100)
    edge = (r["med"] - r["base_med"]) if r["med"] is not None else 0
    def c(v): return GREEN if (v or 0) >= 0 else RED
    def stat(lbl, val, sub, col=None):
        return f'<div class="st"><div class="sl">{lbl}</div><div class="sv" style="color:{col or INK}">{val}</div><div class="ss">{sub}</div></div>'
    evrows = "".join(
        f'<tr><td>{x["date"].date()}</td><td class="n">{x["stretch"]:+.1f}%</td>'
        f'<td class="n" style="color:{c(x["fwd"])};font-weight:800">{x["fwd"]:+.1f}%</td>'
        f'<td class="n">{x["mfe"]:+.1f}%</td><td class="n">{x["mae"]:+.1f}%</td></tr>'
        for x in sorted(r["rows"], key=lambda z: z["date"]))
    cav = (f'The <b>recency-weighted</b> read leans on <b>{r["n_recent"]}</b> post-2021 events (half-life {r["halflife"]:.0f}mo); the full-history column carries {r["n_full"]}. '
           + (f'With so few recent analogs the recency read is <b>directional, not a base rate</b> — lean on the full-history column and the regime delta. '
              if r["n_recent"] < 5 else 'The regime delta shows how far recent behaviour has drifted from the long base rate. ')
           + f'De-clustered by a {r["gap"]}-session gap; overlapping windows remain. A context gauge, not a mechanical signal.')
    reg_cols = [(rg["name"], {t["h"]: t for t in rg["ts"]}, rg["n"], rg["color"], False) for rg in r["regimes"]]
    reg_cols.append(("Recency-wtd", {t["h"]: t for t in r["ts_rw"]}, r["n_recent"], NAVY, True))
    def cell(t, bold=False):
        if not t: return '<td class="n dim">—</td>'
        return f'<td class="n" style="color:{c(t["med"])};font-weight:{"800" if bold else "600"}">{t["med"]:+.1f}% <span class="pw">{t["pos"]:.0f}%</span></td>'
    thead = "<th>Horizon</th>" + "".join(f'<th style="color:{col}">{nm}<span class="hn">n={n}</span></th>' for nm, _, n, col, _ in reg_cols)
    tsrows = "".join('<tr><td>' + f'{h} sessions</td>' + "".join(cell(m.get(h), b) for _, m, _, _, b in reg_cols) + '</tr>' for h in HORIZONS)
    legend = "".join(f'<span class="lg"><i style="background:{col}"></i>{nm}</span>' for nm, _, _, col, _ in reg_cols) + f'<span class="lg"><i style="background:{GOLD}"></i>baseline</span>'
    thin = r["n_recent"] < 5
    delta = r["regime_delta"]
    rd_txt = ""
    if r["ts_rw"] and delta is not None:
        drift = ("the recent regime is markedly <b>weaker</b> here" if delta <= -1.5 else
                 "the recent regime is markedly <b>stronger</b> here" if delta >= 1.5 else "little regime change")
        rd_txt = f'<div class="rd"><b>Regime delta:</b> the recency-weighted {r["fwd"]}-day median is <b style="color:{c(delta)}">{delta:+.1f} pts</b> vs the full-history read — {drift}.</div>'
    recency_note = (f'Headline is <b>recency-weighted</b> (faster {r["halflife"]:.0f}-month half-life) over <b>{r["n_recent"]}</b> post-2021 events'
                    + (f' <b style="color:{RED}">⚠ thin — directional only</b>' if thin else '')
                    + f'. Regime windows: <b>AI era</b> from Apr 1 2023 · <b>Rally</b> from the Oct 30 2023 bottom. Tight regimes carry few events (see the n per column) — read them with the recency-weighted line, which keeps sample by fading rather than cutting.')
    ts_section = f"""
  <div class="sec"><h2>Forward returns by regime</h2>
    <div class="sub">Median forward return (% positive) at <b>2 / 5 / 8 / 11 / 15 / 21 sessions</b>, conditioned on each market regime — and the <b style="color:{NAVY}">recency-weighted</b> read (the headline). Watch how the shape shifts as the window tightens toward now.</div>
    <div class="chart">{ts_svg(r)}</div>
    <div class="lgrow">{legend}</div>
    <div class="tw"><table><thead><tr>{thead}</tr></thead><tbody>{tsrows}</tbody></table></div>
    {rd_txt}
    <div class="rn">{recency_note}</div>
  </div>"""
    body = "" if not r["ts"] else f"""{ts_section}
  <div class="grid">
    {stat(f'Forward {r["fwd"]}d · median', f'{r["med"]:+.1f}%', f'mean {r["mean"]:+.1f}%', c(r["med"]))}
    {stat('% positive', f'{r["pos"]:.0f}%', f'{r["n_use"]} events', c(r["pos"]-50))}
    {stat('vs baseline', f'{edge:+.1f} pts', f'base {r["base_med"]:+.1f}% / {r["base_pos"]:.0f}% pos', c(edge))}
    {stat('Range', f'{r["lo"]:+.0f}% … {r["hi"]:+.0f}%', f'25th {r["p25"]:+.1f}% · 75th {r["p75"]:+.1f}%')}
    {stat('Path · max-gain', f'{r["mfe"]:+.1f}%', 'median MFE in window', c(r["mfe"]))}
    {stat('Path · max-draw', f'{r["mae"]:+.1f}%', 'median MAE in window', c(r["mae"]))}
  </div>
  <div class="sec"><h2>Every event · outcome over time</h2>
    <div class="sub">Each dot is one de-clustered event at its date; height is the forward {r["fwd"]}-session return. <b style="color:{GOLD}">Gold-ringed = post-2021</b> — if there are few gold rings, the signal is a pre-Covid-regime artifact.</div>
    <div class="chart">{scatter_svg(r["rows"], r["start"], r["end"])}</div>
    <div class="dbar">By decade: {decbar}</div>
  </div>
  <div class="sec"><h2>The event log</h2>
    <div class="tw"><table><thead><tr><th>Event date</th><th>Stretch</th><th>Fwd {r["fwd"]}d</th><th>Max gain</th><th>Max draw</th></tr></thead><tbody>{evrows}</tbody></table></div>
  </div>"""
    reach = "IN BREACH now" if r["in_breach"] else f'not in breach (needs {"a rise to" if above else "a drop to"} {r["thr"]:+.0f}%)'
    return f"""<!doctype html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>MA-Stretch Query · {r['ticker']}</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#FAF7F0;color:{INK};font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14px}}
.wrap{{max-width:900px;margin:0 auto;padding:26px 22px 48px}}
.kick{{font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:{GOLD}}}
h1{{font-size:26px;margin:4px 0 2px;color:{NAVY}}} .spec{{font-size:14px;color:#5C4A38;margin-bottom:14px}} .spec b{{color:{NAVY}}}
.now{{background:#fff;border:1px solid #E6DDCB;border-left:4px solid {tone};border-radius:12px;padding:14px 18px;margin-bottom:16px}}
.now .big{{font-size:22px;font-weight:800;color:{NAVY}}} .now .sub{{font-size:12.5px;color:#5C4A38;margin-top:3px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:8px}}
.st{{background:#fff;border:1px solid #E6DDCB;border-radius:11px;padding:12px 14px}}
.sl{{font-size:10px;text-transform:uppercase;letter-spacing:.05em;color:#8A7C63;font-weight:700}}
.sv{{font-size:21px;font-weight:800;margin-top:3px;font-variant-numeric:tabular-nums}} .ss{{font-size:11px;color:#8A7C63;margin-top:1px}}
.sec{{margin-top:24px}} .sec h2{{font-size:16px;color:{NAVY};margin:0}} .sub{{font-size:12.5px;color:#5C4A38;margin:2px 0 8px}}
.chart{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:10px 8px;overflow-x:auto}} .sc{{width:100%;min-width:640px;height:auto;display:block}}
.axl{{fill:#8A7C63;font-size:10px}} .medl{{fill:{GOLD};font-size:10px;font-weight:800}} .tsl{{font-size:9.5px;font-weight:800}} .lgd{{fill:#5C4A38;font-size:9.5px;font-weight:700}}
.pw{{font-size:10px;color:#8A7C63;font-weight:600}} td.dim{{color:#B8AC93}}
.rd{{background:#F1EFFA;border:1px solid #DAD3F0;border-radius:10px;padding:10px 14px;font-size:12.5px;color:#3A3358;margin-top:10px}}
.rn{{font-size:11.5px;color:#8A7C63;margin-top:8px;line-height:1.5}}
.hn{{display:block;font-size:9px;font-weight:600;color:#8A7C63;margin-top:1px}}
.lgrow{{display:flex;flex-wrap:wrap;gap:12px;margin:8px 2px 4px}}
.lg{{display:inline-flex;align-items:center;gap:5px;font-size:11px;color:#5C4A38;font-weight:700}} .lg i{{width:14px;height:3px;border-radius:2px;display:inline-block}}
.dbar{{margin-top:10px;font-size:12px;color:#5C4A38}} .dchip{{display:inline-block;background:#F1EADC;border-radius:20px;padding:2px 10px;margin:2px 3px}} .dchip b{{color:{NAVY}}}
.tw{{overflow-x:auto;border:1px solid #E6DDCB;border-radius:10px;margin-top:8px}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;background:#fff}}
th{{background:{NAVY};color:#D7E0EC;padding:7px 10px;font-size:10px;text-transform:uppercase;letter-spacing:.04em;text-align:right}} th:first-child{{text-align:left}}
td{{padding:7px 10px;border-top:1px solid #F1EADC;text-align:right}} td:first-child{{text-align:left;font-weight:700;color:{NAVY}}} .n{{font-variant-numeric:tabular-nums}}
.cav{{background:#FBF4E6;border:1px solid #E8D9B8;border-radius:11px;padding:13px 16px;font-size:12.5px;color:#6A5A38;line-height:1.6;margin-top:22px}}
.foot{{font-size:11px;color:#8A7C63;margin-top:16px;line-height:1.6}}
</style></head><body>
<div class="wrap">
  <div class="kick">MA-Stretch Query · Recency-Weighted Event Study</div>
  <h1>{r['ticker']} at the {r['ma']}-day line</h1>
  <div class="spec">{spec} &nbsp;·&nbsp; recency window from {r['recency_start']} &nbsp;·&nbsp; half-life {r['halflife']:.0f}mo &nbsp;·&nbsp; de-clustered ≥{r['gap']}d</div>
  <div class="now"><div class="big">Now: {r['cur']:+.1f}% vs the {r['ma']}-day MA &nbsp;<span style="font-size:13px;color:#8A7C63">· {r['cur_pct']:.0f}th pctile (2021+) · {r['cur_pct_full']:.0f}th all-time</span></div>
    <div class="sub">Close {r['close']:,.2f} · MA {r['ma_lvl']:,.2f} · {reach} · all-time range {r['ext_min']:+.1f}% … {r['ext_max']:+.1f}%</div></div>
  {body}
  <div class="cav"><b>Read it honestly.</b> {cav}</div>
  <div class="foot">Computed live from adjusted-close history (yfinance). Forward return = close-to-close over {r['fwd']} sessions from each event. MFE/MAE = max favorable / adverse excursion within the window. Educational research, not investment advice.</div>
</div></body></html>"""


def main():
    ap = argparse.ArgumentParser(description="MA-stretch event-study query")
    ap.add_argument("ticker")
    ap.add_argument("--ma", type=int, default=21)
    ap.add_argument("--above", type=float, default=None, help="threshold %% above the MA (e.g. 18)")
    ap.add_argument("--below", type=float, default=None, help="threshold %% below the MA (e.g. -12)")
    ap.add_argument("--fwd", type=int, default=21, help="featured horizon (the term structure always shows 2/5/8/11/15/21)")
    ap.add_argument("--gap", type=int, default=None, help="min sessions between events (default = MA period)")
    ap.add_argument("--start", default="1990-01-01")
    ap.add_argument("--no-html", action="store_true")
    a = ap.parse_args()
    if a.above is None and a.below is None:
        a.above = 18.0
    above = a.above is not None
    thr = a.above if above else a.below
    gap = a.gap if a.gap is not None else a.ma
    tk = a.ticker.upper()
    r = run(tk, a.ma, thr, above, a.fwd, gap, a.start)
    console(r)
    if not a.no_html and r["n_use"]:
        tag = f'{"a" if above else "b"}{abs(thr):.0f}'
        slug = tk.replace("/", "-")
        fn = f"query_{slug}_{a.ma}d_{tag}_{a.fwd}f.html"
        (WEB / fn).write_text(study_html(r), encoding="utf-8")
        register_study({"href": fn, "title": f'{tk} · {"+" if above else "−"}{abs(thr):.0f}% {"above" if above else "below"} {a.ma}d MA',
                        "date": r["end"], "category": "MA-Stretch Query",
                        "blurb": f'Forward {a.fwd}-session outcome after {tk} closes {"+" if above else "−"}{abs(thr):.0f}% {"above" if above else "below"} its {a.ma}-day MA. {r["n_use"]} events · median {r["med"]:+.1f}% · {r["pos"]:.0f}% positive. Now {r["cur"]:+.1f}% ({r["cur_pct"]:.0f}th pctile).',
                        "tags": [tk, f"{a.ma}d MA", "event study"]})
        print(f"Study page: {WEB / fn}")


if __name__ == "__main__":
    main()
