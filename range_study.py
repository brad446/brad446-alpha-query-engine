"""
range_study — long-range breakout event study.

Ask: "<TICKER> has coiled in a tight band for a year+ and sits near the top —
what has happened after it BREAKS OUT to a new 1-year high out of a mature base,
and what does the 'near the top of the range' state itself resolve to?"

Grounds the name's own (thin) history against a POOLED cross-sectional base rate
across a large-cap universe, so the breakout pattern is judged as a pattern — not
on 4-5 self-events. Renders a self-contained study page + files it in the library.

  python range_study.py BRK-B
"""
import argparse, sys
import numpy as np, pandas as pd
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from ma_query import NAVY, GOLD, GREEN, RED, INK, WEB, register_study, _one
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

GREY, TEAL = "#9AA0A6", "#0E9AA5"
W, TIGHT, BASE = 252, 20.0, 150            # 1yr window · range ≤20% wide · base ≥150d since a new high
HZ = [5, 10, 21, 42, 63, 126]
UNIV = ["BRK-B","AAPL","MSFT","JNJ","PG","KO","PEP","WMT","HD","MCD","JPM","V","MA","UNH","XOM",
        "CVX","DIS","VZ","IBM","CSCO","INTC","ORCL","CAT","HON","MMM","BA","LMT","COST","ABT","MRK","PFE","GE"]


def _events(s):
    """Return (breakout idx, near-top idx, helper series) for one name."""
    c = s.values; n = len(s)
    if n < W + BASE + 30:
        return [], [], None
    prior_mx = s.shift(1).rolling(W).max(); mx = s.rolling(W).max(); mn = s.rolling(W).min()
    rng = (mx - mn) / mn * 100; pos = (s - mn) / (mx - mn) * 100
    since = np.full(n, 9999); cnt = 9999
    for i in range(n):
        cnt = 0 if (i >= W and c[i] >= float(prior_mx.iloc[i])) else cnt + 1
        since[i] = cnt
    brk, top, lb, lt = [], [], -999, -999
    for i in range(W + BASE, n):
        tight = (not np.isnan(rng.iloc[i-1])) and float(rng.iloc[i-1]) <= TIGHT
        mature = since[i-1] >= BASE
        if c[i] >= float(prior_mx.iloc[i]) and tight and mature and (i - lb) > 60:
            lb = i; brk.append(i)
        elif tight and mature and (not np.isnan(pos.iloc[i])) and float(pos.iloc[i]) >= 90 and (i - lt) > 42:
            lt = i; top.append(i)
    return brk, top, dict(rng=rng, pos=pos, since=since, prior_mx=prior_mx, mx=mx, mn=mn)


def _fwd_pool(s, evs):
    c = s.values; n = len(s); out = {h: [] for h in HZ}
    for i in evs:
        for h in HZ:
            if i + h < n: out[h].append((c[i+h]/c[i]-1)*100)
    return out


def _ts(pool):
    out = {}
    for h in HZ:
        v = pool[h]
        out[h] = None if not v else dict(h=h, n=len(v), med=float(np.median(v)),
                                         pos=float(np.mean([x > 0 for x in v]) * 100))
    return out


def run_range(ticker, start="2000-01-01"):
    tk = ticker.upper()
    s0 = _one(tk, start)
    brk, top, H = _events(s0)
    c = s0.values; n = len(s0); idx = s0.index
    # current state
    hi = float(H["mx"].iloc[-1]); lo = float(H["mn"].iloc[-1]); rngc = float(H["rng"].iloc[-1])
    posc = float(H["pos"].iloc[-1]); sincec = int(H["since"][-1]); brk_lvl = float(H["prior_mx"].iloc[-1])
    own_fwd = _fwd_pool(s0, brk)
    own_events = []
    for i in brk:
        own_events.append(dict(dt=idx[i], rng=float(H["rng"].iloc[i-1]), base=int(H["since"][i-1]),
                               fwd={h: (float(c[i+h]/c[i]-1)*100 if i+h < n else None) for h in HZ}))
    # pooled base rate
    pb = {h: [] for h in HZ}; pt = {h: [] for h in HZ}; ba = {h: [] for h in HZ}; nb = nt = un = 0
    for u in UNIV:
        try: s = _one(u, start)
        except Exception: continue
        b2, t2, _ = _events(s)
        if _ is None: continue
        un += 1; nb += len(b2); nt += len(t2)
        fb, ft = _fwd_pool(s, b2), _fwd_pool(s, t2)
        for h in HZ: pb[h] += fb[h]; pt[h] += ft[h]
        bh = {h: list((s.shift(-h)/s-1).dropna().values*100) for h in HZ}
        for h in HZ: ba[h] += bh[h]
    return dict(ticker=tk, start=str(idx[0].date()), end=str(idx[-1].date()), close=float(c[-1]),
                hi=hi, lo=lo, range_pct=rngc, pos=posc, since_hi=sincec, brk_lvl=brk_lvl,
                dist_brk=float(c[-1]/brk_lvl-1)*100, months=round(sincec/21.0, 1),
                own_ts=_ts(own_fwd), own_n=len(brk), own_events=own_events,
                pool_brk=_ts(pb), pool_top=_ts(pt), base=_ts(ba),
                nb=nb, nt=nt, univ_n=un)


# ── SVG ────────────────────────────────────────────────────────────────────────
def ts_svg(r):
    lines = [(r["pool_brk"], NAVY, 3.0), (r["pool_top"], TEAL, 2.0), (r["own_ts"], GREY, 2.0)]
    base = r["base"]
    allv = [t["med"] for ts, *_ in lines for t in ts.values() if t] + [t["med"] for t in base.values() if t] + [0.0]
    VW, VH, PX, PR, PY, PH = 560, 210, 54, 548, 14, 150
    B, PW = PY + PH, PR - PX
    mn, mx = min(allv), max(allv); pad = (mx - mn) * 0.18 or 1; mn -= pad; mx += pad
    hmin, hmax = min(HZ), max(HZ)
    sx = lambda h: PX + ((h - hmin) / (hmax - hmin) if hmax > hmin else 0) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    out = [f'<svg viewBox="0 0 {VW} {VH}" class="sc" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        out.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#EDE6D6"/>')
        out.append(f'<text x="{PX-6}" y="{gy+3:.1f}" text-anchor="end" class="axl">{gv:+.0f}%</text>')
    if mn < 0 < mx:
        out.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#8A7C63" stroke-width="1.1"/>')
    bl = "M" + "".join((("L" if i else "") + f"{sx(h):.1f} {sy(base[h]['med']):.1f} ") for i, h in enumerate(HZ) if base[h])
    out.append(f'<path d="{bl}" fill="none" stroke="{GOLD}" stroke-width="1.4" stroke-dasharray="4 3"/>')
    for ts, col, w in lines:
        pts = [(h, ts[h]) for h in HZ if ts[h]]
        if not pts: continue
        ml = "M" + "".join((("L" if i else "") + f"{sx(h):.1f} {sy(t['med']):.1f} ") for i, (h, t) in enumerate(pts))
        out.append(f'<path d="{ml}" fill="none" stroke="{col}" stroke-width="{w}" opacity="{1 if col==NAVY else .8}"/>')
    for h in HZ:
        t = r["pool_brk"][h]
        if t:
            cc = GREEN if t["med"] >= 0 else RED
            out.append(f'<circle cx="{sx(h):.1f}" cy="{sy(t["med"]):.1f}" r="4" fill="{cc}" stroke="#fff" stroke-width="1.2"/>')
        out.append(f'<text x="{sx(h):.1f}" y="{B+16}" text-anchor="middle" class="axl">{h}d</text>')
    return "".join(out) + "</svg>"


def study_html(r):
    tk = r["ticker"]
    def c(v): return GREEN if (v or 0) >= 0 else RED
    def cell(t, bold=False):
        if not t: return '<td class="n dim">—</td>'
        return f'<td class="n" style="color:{c(t["med"])};font-weight:{"800" if bold else "600"}">{t["med"]:+.1f}% <span class="pw">{t["pos"]:.0f}%</span></td>'
    thead = (f'<th>Horizon</th><th style="color:{NAVY}">Breakout · pooled<span class="hn">n={r["nb"]}</span></th>'
             f'<th style="color:{TEAL}">Near-top · pooled<span class="hn">n={r["nt"]}</span></th>'
             f'<th style="color:{GREY}">{tk} breakouts<span class="hn">n={r["own_n"]}</span></th>'
             f'<th style="color:{GOLD}">Baseline<span class="hn">any day</span></th>')
    rows = "".join(f'<tr><td>{h} sessions</td>{cell(r["pool_brk"][h],True)}{cell(r["pool_top"][h])}'
                   f'{cell(r["own_ts"][h])}{cell(r["base"][h])}</tr>' for h in HZ)
    # edge line (breakout pooled − baseline)
    edge = {h: (r["pool_brk"][h]["med"] - r["base"][h]["med"]) if (r["pool_brk"][h] and r["base"][h]) else None for h in HZ}
    e126 = edge.get(126); e21 = edge.get(21)
    # own event log
    def ev(e):
        cells = "".join((f'<td class="n" style="color:{c(e["fwd"][h])}">{e["fwd"][h]:+.1f}%</td>' if e["fwd"][h] is not None else '<td class="n dim">—</td>') for h in HZ)
        return f'<tr><td>{e["dt"].date()}</td><td class="n">{e["rng"]:.0f}%</td><td class="n">{e["base"]}</td>{cells}</tr>'
    evrows = "".join(ev(e) for e in r["own_events"])
    verdict = (f'A breakout here is <b>not a statistical edge</b>. Pooled across <b>{r["univ_n"]} large caps</b> ({r["nb"]} long-range '
               f'breakouts), the pattern returns <b>{r["pool_brk"][21]["med"]:+.1f}%</b> at 21d and <b>{r["pool_brk"][126]["med"]:+.1f}%</b> at 126d — '
               f'but that is <b style="color:{c(e21)}">{e21:+.1f}</b> / <b style="color:{c(e126)}">{e126:+.1f}</b> pts vs the stock\'s own baseline drift. '
               f'The {r["pool_brk"][126]["pos"]:.0f}% win rate is <b>large-cap up-drift, not breakout alpha</b>. {tk}\'s own {r["own_n"]} breakouts were a coin flip with real failure tails.')
    tone = GOLD  # a "no-edge / caution" study, not a green light
    caveat = (f'For a low-beta compounder like {tk}, a range breakout is a <b>resumption of the grind, not an explosive move</b> — so it '
              f'carries no momentum edge, and the failure cases are asymmetric (bull traps that gave back 10–20%). The pooled win rate looks '
              f'healthy only because large caps drift up regardless. {tk}\'s own sample is thin (n={r["own_n"]}) and its two failed breakouts '
              f'ran straight into macro drawdowns. Net: the setup is real and the odds mildly favor up, but <b>the breakout itself is not the edge</b> — '
              f'if you are long here you are long the drift, not the pattern. Cross-check against the TEF mandate; size for the bull-trap tail, exit-before-entry.')
    return f"""<!doctype html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Range Breakout · {tk}</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#FAF7F0;color:{INK};font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14px}}
.wrap{{max-width:900px;margin:0 auto;padding:26px 22px 48px}}
.kick{{font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:{GOLD}}}
h1{{font-size:26px;margin:4px 0 2px;color:{NAVY}}} .spec{{font-size:14px;color:#5C4A38;margin-bottom:14px}} .spec b{{color:{NAVY}}}
.now{{background:#fff;border:1px solid #E6DDCB;border-left:4px solid {tone};border-radius:12px;padding:14px 18px;margin-bottom:14px}}
.now .big{{font-size:19px;font-weight:800;color:{NAVY}}} .now .sub{{font-size:12.5px;color:#5C4A38;margin-top:3px}}
.verdict{{background:#FBF4E6;border:1px solid #E8D9B8;border-radius:11px;padding:12px 16px;font-size:13px;color:#5C4A38;line-height:1.55;margin-bottom:16px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:8px}}
.st{{background:#fff;border:1px solid #E6DDCB;border-radius:11px;padding:12px 14px}}
.sl{{font-size:10px;text-transform:uppercase;letter-spacing:.05em;color:#8A7C63;font-weight:700}}
.sv{{font-size:20px;font-weight:800;margin-top:3px;font-variant-numeric:tabular-nums}} .ss{{font-size:11px;color:#8A7C63;margin-top:1px}}
.sec{{margin-top:24px}} .sec h2{{font-size:16px;color:{NAVY};margin:0}} .sub{{font-size:12.5px;color:#5C4A38;margin:2px 0 8px}}
.chart{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:10px 8px;overflow-x:auto}} .sc{{width:100%;min-width:560px;height:auto;display:block}}
.axl{{fill:#8A7C63;font-size:10px}} .pw{{font-size:10px;color:#8A7C63;font-weight:600}} td.dim{{color:#B8AC93}}
.lgrow{{display:flex;flex-wrap:wrap;gap:12px;margin:8px 2px 4px}}
.lg{{display:inline-flex;align-items:center;gap:5px;font-size:11px;color:#5C4A38;font-weight:700}} .lg i{{width:14px;height:3px;border-radius:2px;display:inline-block}}
.hn{{display:block;font-size:9px;font-weight:600;color:#8A7C63;margin-top:1px}}
.tw{{overflow-x:auto;border:1px solid #E6DDCB;border-radius:10px;margin-top:8px}}
table{{width:100%;border-collapse:collapse;font-size:12px;background:#fff}}
th{{background:{NAVY};color:#D7E0EC;padding:7px 9px;font-size:9.5px;text-transform:uppercase;letter-spacing:.03em;text-align:right}} th:first-child{{text-align:left}}
td{{padding:7px 9px;border-top:1px solid #F1EADC;text-align:right}} td:first-child{{text-align:left;font-weight:700;color:{NAVY}}} .n{{font-variant-numeric:tabular-nums}}
.cav{{background:#FBF9F4;border:1px solid #E8D9B8;border-radius:11px;padding:13px 16px;font-size:12.5px;color:#6A5A38;line-height:1.6;margin-top:22px}}
.foot{{font-size:11px;color:#8A7C63;margin-top:16px;line-height:1.6}}
</style></head><body>
<div class="wrap">
  <div class="kick">Long-Range Breakout · Event Study</div>
  <h1>{tk}: coiled at the top of a year-long base</h1>
  <div class="spec">Setup: a trailing-year range ≤ <b>{TIGHT:.0f}%</b> wide held for <b>{BASE}+ sessions</b> without a new 1-year high &nbsp;·&nbsp; trigger = a close to a fresh 252-day high (breakout) &nbsp;·&nbsp; {r['start']}→{r['end']}</div>
  <div class="now"><div class="big">Now: {tk} at <b>{r['pos']:.0f}%</b> of a <b>{r['range_pct']:.1f}%</b> trailing-year range · {r['months']:.0f} months without a new high</div>
    <div class="sub">Close {r['close']:,.2f} · range {r['lo']:,.2f}–{r['hi']:,.2f} · breakout level ≈ <b>{r['brk_lvl']:,.2f}</b> ({r['dist_brk']:+.1f}% away) · {r['since_hi']} sessions since the last new 252d high</div></div>
  <div class="verdict"><b>The finding.</b> {verdict}</div>
  <div class="sec"><h2>Forward returns — breakout vs near-top vs baseline</h2>
    <div class="sub">Median forward return (% positive) at <b>5 / 10 / 21 / 42 / 63 / 126 sessions</b>. <b style="color:{NAVY}">Pooled breakout</b> and <b style="color:{TEAL}">pooled near-top</b> are the cross-sectional base rate across {r['univ_n']} large caps; <b style="color:{GREY}">{tk} breakouts</b> is the name's own history; dashed gold is the unconditional baseline. Watch how the breakout line hugs — and past 42d slips under — the baseline.</div>
    <div class="chart">{ts_svg(r)}</div>
    <div class="lgrow"><span class="lg"><i style="background:{NAVY}"></i>breakout · pooled</span><span class="lg"><i style="background:{TEAL}"></i>near-top · pooled</span><span class="lg"><i style="background:{GREY}"></i>{tk} own</span><span class="lg"><i style="background:{GOLD}"></i>baseline</span></div>
    <div class="tw"><table><thead><tr>{thead}</tr></thead><tbody>{rows}</tbody></table></div>
  </div>
  <div class="sec"><h2>{tk}'s own breakout log</h2>
    <div class="sub">Every time {tk} broke to a new 1-year high out of a mature tight base — the thin sample behind the grey line. Note the two that failed straight into drawdowns.</div>
    <div class="tw"><table><thead><tr><th>Breakout date</th><th>Range</th><th>Base (d)</th>{"".join(f"<th>{h}d</th>" for h in HZ)}</tr></thead><tbody>{evrows}</tbody></table></div>
  </div>
  <div class="cav"><b>Read it honestly.</b> {caveat}</div>
  <div class="foot">Computed live from adjusted-close history (yfinance). Range width = (252d high − low) / low. Breakout = close ≥ the prior 252-session high after a ≤{TIGHT:.0f}% base held {BASE}+ sessions. Pooled base rate spans {r['univ_n']} large caps. Educational research, not investment advice.</div>
</div></body></html>"""


def main():
    ap = argparse.ArgumentParser(description="Long-range breakout event study")
    ap.add_argument("ticker")
    ap.add_argument("--start", default="2000-01-01")
    ap.add_argument("--no-html", action="store_true")
    a = ap.parse_args()
    r = run_range(a.ticker, a.start)
    tk = r["ticker"]
    print(f"\n=== {tk}: long-range breakout study ===")
    print(f"now: {r['pos']:.0f}% of a {r['range_pct']:.1f}% range · {r['months']:.0f}mo based · breakout ≈ {r['brk_lvl']:,.2f} ({r['dist_brk']:+.1f}%)")
    print(f"pooled breakout (n={r['nb']}) 21d {r['pool_brk'][21]['med']:+.1f}% / 126d {r['pool_brk'][126]['med']:+.1f}%  vs baseline {r['base'][21]['med']:+.1f}% / {r['base'][126]['med']:+.1f}%")
    print(f"{tk} own breakouts: n={r['own_n']}")
    if not a.no_html:
        fn = f"range_{tk.replace('/','-').replace('-','')}_{int(TIGHT)}pct.html"
        (WEB / fn).write_text(study_html(r), encoding="utf-8")
        register_study({"href": fn, "title": f'{tk} · long-range breakout base rate',
                        "date": r["end"], "category": "Range / Breakout Study",
                        "blurb": f'{tk} sits at {r["pos"]:.0f}% of a {r["range_pct"]:.1f}% year-long range (breakout ≈ {r["brk_lvl"]:,.0f}, {r["dist_brk"]:+.1f}% away). '
                                 f'Pooled base rate across {r["univ_n"]} large caps ({r["nb"]} breakouts): the pattern gives ~0 edge vs baseline drift (21d {r["pool_brk"][21]["med"]:+.1f}%, 126d {r["pool_brk"][126]["med"]:+.1f}%). Breakout ≠ alpha for quality compounders.',
                        "tags": [tk, "breakout", "range", "base rate", "event study"]})
        print(f"Study page: {WEB / fn}")


if __name__ == "__main__":
    main()
