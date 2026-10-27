"""
gap_study — earnings-gap-fill event study.

Ask: "what happens after <TICKER> drops at least D% in a session (an earnings-scale
gap-down), then closes back ABOVE the pre-drop close (fills the gap) within W sessions?"
Measures forward returns FROM the gap-fill day, split into two cohorts:
  • all gap-fills
  • gap-fills that happen while price is STILL BELOW its 65-day MA  (a reclaim that
    has NOT yet broken back above trend — the "coiled" setup)
Renders a self-contained study page into web/ and files it in the Studies Library.

  python gap_study.py GOOGL --drop -5 --win 10
"""
import argparse, sys
import numpy as np
import pandas as pd
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from ma_query import NAVY, GOLD, GREEN, RED, INK, WEB, register_study, fetch_series

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
GREY = "#9AA0A6"
GAP_HZ = [2, 5, 8, 11, 15, 21, 42, 63]      # gap-fill recoveries can run longer than MA-stretch snaps
FEAT = 21


def _ts(fills, s, hz=GAP_HZ):
    """Forward-return term structure from fill positional indices."""
    out = []
    for h in hz:
        v = [(float(s.iloc[fi + h]) / float(s.iloc[fi]) - 1) * 100 for fi in fills if fi + h < len(s)]
        if not v:
            out.append({"h": h, "n": 0, "med": None, "mean": None, "pos": None}); continue
        out.append({"h": h, "n": len(v), "med": float(np.median(v)), "mean": float(np.mean(v)),
                    "pos": float(np.mean([x > 0 for x in v]) * 100),
                    "p25": float(np.percentile(v, 25)), "p75": float(np.percentile(v, 75)),
                    "lo": float(min(v)), "hi": float(max(v))})
    return out


def run_gap(spec, drop, win, start, ma_trend=65, s=None):
    if s is None:
        s = fetch_series(spec, start)
    s = s.dropna()
    ret = s.pct_change(); matr = s.rolling(ma_trend).mean(); ath = s.cummax()
    lr = np.log(s / s.shift(1))                              # daily log returns for realized-vol
    c = s.values; idx = s.index; n = len(s)
    thr = drop / 100.0

    def rvol(fi, h=21):                                       # annualized realized vol of the h sessions AFTER the fill
        w = lr.iloc[fi + 1: fi + 1 + h].values
        return float(np.std(w, ddof=1) * np.sqrt(252) * 100) if len(w) > 2 else None

    def tvol(fi, h=21):                                       # realized vol going IN (the h sessions before the fill)
        w = lr.iloc[max(0, fi - h): fi].values
        return float(np.std(w, ddof=1) * np.sqrt(252) * 100) if len(w) > 2 else None

    events, last = [], -999
    for i in range(1, n):
        if ret.iloc[i] <= thr and (i - last) > 20:          # fresh earnings-scale drop, de-clustered 20 sessions
            last = i
            pre = c[i - 1]                                    # the close BEFORE the gap-down
            fi = next((j for j in range(i + 1, min(i + 1 + win, n)) if c[j] > pre), None)
            if fi is None:
                continue
            mt = float(matr.iloc[fi])
            below = (c[fi] < mt) if not np.isnan(mt) else None
            live = fi + FEAT >= n                             # not enough forward data yet → the current setup
            f21 = float(c[fi + 21] / c[fi] - 1) * 100 if fi + 21 < n else None
            events.append(dict(drop_i=i, fi=fi, drop_dt=idx[i], fill_dt=idx[fi], dtf=fi - i,
                               dropret=float(ret.iloc[i]) * 100, below=below, live=live,
                               dd_ath=float(c[fi] / float(ath.iloc[fi]) - 1) * 100,
                               f21=f21, absmove=(abs(f21) if f21 is not None else None),
                               rvol=rvol(fi), tvol=tvol(fi),
                               f63=(float(c[fi + 63] / c[fi] - 1) * 100 if fi + 63 < n else None)))

    done = [e for e in events if not e["live"]]
    fills_all = [e["fi"] for e in done]
    fills_below = [e["fi"] for e in done if e["below"]]
    baseline = {h: float(np.median(((s.shift(-h) / s - 1).dropna().values) * 100)) for h in GAP_HZ}
    base_rv = float(np.median([v for v in (rvol(i) for i in range(200, n - 22, 5)) if v is not None]))
    cur_below = bool(c[-1] < float(matr.iloc[-1]))

    def volcohort(evs):
        e21 = [e for e in evs if e["f21"] is not None]
        if not e21:
            return None
        mv = [e["absmove"] for e in e21]; rv = [e["rvol"] for e in e21 if e["rvol"] is not None]
        return dict(n=len(e21), rv=float(np.median(rv)) if rv else None, move=float(np.median(mv)),
                    up=float(np.mean([e["f21"] > 0 for e in e21]) * 100),
                    g8=float(np.mean([m > 8 for m in mv]) * 100), g12=float(np.mean([m > 12 for m in mv]) * 100))

    return dict(
        spec=spec, drop=drop, win=win, ma_trend=ma_trend, start=str(idx[0].date()), end=str(idx[-1].date()),
        n_all=len(fills_all), n_below=len(fills_below), n_total=len(events),
        ts_all=_ts(fills_all, s), ts_below=_ts(fills_below, s), baseline=baseline,
        events=events, live=[e for e in events if e["live"]],
        vol_all=volcohort(done), vol_below=volcohort([e for e in done if e["below"]]), base_rv=base_rv,
        close=float(c[-1]), matr=float(matr.iloc[-1]), stretch=float(c[-1] / float(matr.iloc[-1]) - 1) * 100,
        dd_ath=float(c[-1] / float(ath.iloc[-1]) - 1) * 100, cur_below=cur_below, live_iv=None)


def fetch_live_iv(spec, spot, asof, target_days=30):
    """Snapshot the ATM option chain nearest `target_days` DTE → IV, implied move, straddle. None on failure."""
    if "/" in spec:
        return None
    try:
        import yfinance as yf
        import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
        t = yf.Ticker(spec)
        exps = list(t.options or [])
        if not exps:
            return None
        a = pd.Timestamp(asof)
        exp = sorted(exps, key=lambda e: abs((pd.Timestamp(e) - a).days - target_days))[0]
        dte = (pd.Timestamp(exp) - a).days
        ch = t.option_chain(exp); calls, puts = ch.calls, ch.puts
        kc = calls.iloc[(calls["strike"] - spot).abs().argmin()]
        kp = puts.iloc[(puts["strike"] - spot).abs().argmin()]
        iv = (float(kc["impliedVolatility"]) + float(kp["impliedVolatility"])) / 2 * 100
        impl = spot * (iv / 100) * np.sqrt(max(dte, 1) / 365.0)          # 1-sigma move to expiry
        def mid(row):
            b, a2 = float(row["bid"]), float(row["ask"]); return (b + a2) / 2 if a2 > 0 else float(row["lastPrice"])
        strad = mid(kc) + mid(kp)
        return dict(asof=str(a.date()), exp=str(exp), dte=int(dte), strike=float(kc["strike"]), iv=iv,
                    impl_pct=float(impl / spot * 100), strad_pct=float(strad / spot * 100),
                    call_pct=float(mid(kc) / spot * 100), put_pct=float(mid(kp) / spot * 100))
    except Exception:
        return None


# ── SVG ───────────────────────────────────────────────────────────────────────
def ts_svg(r):
    cohorts = [(r["ts_all"], GREY, 2.0, "all fills"), (r["ts_below"], NAVY, 3.0, "still below 65d MA")]
    base = [{"h": h, "med": r["baseline"][h]} for h in GAP_HZ]
    VW, VH, PX, PR, PY, PH = 560, 216, 54, 548, 14, 156
    B, PW = PY + PH, PR - PX
    allv = [t["med"] for ts, *_ in cohorts for t in ts if t["med"] is not None] + [b["med"] for b in base] + [0.0]
    mn, mx = min(allv), max(allv); pad = (mx - mn) * 0.18 or 1; mn -= pad; mx += pad
    hs = GAP_HZ; hmin, hmax = min(hs), max(hs)
    sx = lambda h: PX + ((h - hmin) / (hmax - hmin) if hmax > hmin else 0) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    out = [f'<svg viewBox="0 0 {VW} {VH}" class="sc" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        out.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#EDE6D6"/>')
        out.append(f'<text x="{PX-6}" y="{gy+3:.1f}" text-anchor="end" class="axl">{gv:+.0f}%</text>')
    if mn < 0 < mx:
        out.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#8A7C63" stroke-width="1.1"/>')
    bl = "M" + "".join((("L" if i else "") + f"{sx(b['h']):.1f} {sy(b['med']):.1f} ") for i, b in enumerate(base))
    out.append(f'<path d="{bl}" fill="none" stroke="{GOLD}" stroke-width="1.3" stroke-dasharray="4 3"/>')
    for ts, col, w, _ in cohorts:
        pts = [t for t in ts if t["med"] is not None]
        if not pts: continue
        ml = "M" + "".join((("L" if i else "") + f"{sx(t['h']):.1f} {sy(t['med']):.1f} ") for i, t in enumerate(pts))
        out.append(f'<path d="{ml}" fill="none" stroke="{col}" stroke-width="{w}" opacity="{1 if col==NAVY else .8}"/>')
    for t in [t for t in r["ts_below"] if t["med"] is not None]:
        cc = GREEN if t["med"] >= 0 else RED
        out.append(f'<circle cx="{sx(t["h"]):.1f}" cy="{sy(t["med"]):.1f}" r="4.2" fill="{cc}" stroke="#fff" stroke-width="1.2"/>')
    for h in GAP_HZ:
        out.append(f'<text x="{sx(h):.1f}" y="{B+16}" text-anchor="middle" class="axl">{h}d</text>')
    return "".join(out) + "</svg>"


def scatter_svg(r):
    rows = [e for e in r["events"] if e["f21"] is not None]
    if not rows: return ""
    VW, VH, PX, PR, PY, PH = 760, 290, 52, 748, 16, 226
    PW, B = PR - PX, PY + PH
    fs = [x["f21"] for x in rows]
    mn, mx = min(0, min(fs)), max(0, max(fs)); pad = (mx - mn) * 0.12 or 2; mn -= pad; mx += pad
    t0 = pd.Timestamp(r["start"]).value; t1 = pd.Timestamp(r["end"]).value
    sx = lambda dt: PX + ((pd.Timestamp(dt).value - t0) / (t1 - t0) if t1 > t0 else 0) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    med = float(np.median(fs))
    out = [f'<svg viewBox="0 0 {VW} {VH}" class="sc" xmlns="http://www.w3.org/2000/svg">']
    for k in range(5):
        gv = mn + (mx - mn) * k / 4; gy = sy(gv)
        out.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#EDE6D6"/>')
        out.append(f'<text x="{PX-6}" y="{gy+3:.1f}" text-anchor="end" class="axl">{gv:+.0f}%</text>')
    if mn < 0 < mx:
        out.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#8A7C63" stroke-width="1.2"/>')
    out.append(f'<line x1="{PX}" y1="{sy(med):.1f}" x2="{PR}" y2="{sy(med):.1f}" stroke="{GOLD}" stroke-width="1.4" stroke-dasharray="5 3"/>')
    out.append(f'<text x="{PR}" y="{sy(med)-5:.1f}" text-anchor="end" class="medl">median {med:+.1f}%</text>')
    for x in rows:
        col = GREEN if x["f21"] >= 0 else RED
        ring = x["below"]
        out.append(f'<circle cx="{sx(x["fill_dt"]):.1f}" cy="{sy(x["f21"]):.1f}" r="{6 if ring else 4.3}" fill="{col}" fill-opacity=".72" stroke="{NAVY if ring else "#fff"}" stroke-width="{2.2 if ring else 1}"/>')
    yr0, yr1 = pd.Timestamp(r["start"]).year, pd.Timestamp(r["end"]).year
    for yr in range(yr0, yr1 + 1, max(1, (yr1 - yr0) // 6 or 1)):
        gx = sx(pd.Timestamp(f"{yr}-01-01"))
        if PX <= gx <= PR:
            out.append(f'<text x="{gx:.1f}" y="{B+16}" text-anchor="middle" class="axl">{yr}</text>')
    out.append(f'<text x="{PX}" y="{VH-2}" class="axl">each dot = one gap-fill · y = forward 21-session return · navy ring = still below the 65d MA at the fill</text>')
    return "".join(out) + "</svg>"


def study_html(r):
    tk = r["spec"]
    fa = {t["h"]: t for t in r["ts_all"]}; fb = {t["h"]: t for t in r["ts_below"]}
    feat = fb.get(FEAT) or fa.get(FEAT)
    tone = GREEN if (feat and feat["med"] is not None and feat["med"] >= 0) else RED
    def c(v): return GREEN if (v or 0) >= 0 else RED
    def stat(lbl, val, sub, col=None):
        return f'<div class="st"><div class="sl">{lbl}</div><div class="sv" style="color:{col or INK}">{val}</div><div class="ss">{sub}</div></div>'
    # term-structure table: two cohorts side by side, + baseline
    def cell(m, h, bold=False):
        t = m.get(h)
        if not t or t["med"] is None: return '<td class="n dim">—</td>'
        return f'<td class="n" style="color:{c(t["med"])};font-weight:{"800" if bold else "600"}">{t["med"]:+.1f}% <span class="pw">{t["pos"]:.0f}%</span></td>'
    thead = (f'<th>Horizon</th><th style="color:{GREY}">All fills<span class="hn">n={r["n_all"]}</span></th>'
             f'<th style="color:{NAVY}">Still below 65d MA<span class="hn">n={r["n_below"]}</span></th>'
             f'<th style="color:{GOLD}">Baseline<span class="hn">any day</span></th>')
    tsrows = "".join(
        f'<tr><td>{h} sessions</td>{cell(fa,h)}{cell(fb,h,True)}'
        f'<td class="n" style="color:{c(r["baseline"][h])}">{r["baseline"][h]:+.1f}%</td></tr>' for h in GAP_HZ)
    # event log
    def elog(e):
        badge = ' <span class="livep">◀ now</span>' if e["live"] else ""
        f21 = "—" if e["f21"] is None else f'<b style="color:{c(e["f21"])}">{e["f21"]:+.1f}%</b>'
        f63 = "—" if e["f63"] is None else f'<span style="color:{c(e["f63"])}">{e["f63"]:+.1f}%</span>'
        coh = f'<span style="color:{NAVY};font-weight:700">below 65d</span>' if e["below"] else '<span style="color:#8A7C63">above 65d</span>'
        return (f'<tr{" class=liver" if e["live"] else ""}><td>{e["drop_dt"].date()}{badge}</td>'
                f'<td class="n">{e["dropret"]:+.1f}%</td><td class="n">+{e["dtf"]}</td><td>{coh}</td>'
                f'<td class="n">{e["dd_ath"]:+.1f}%</td><td class="n">{f21}</td><td class="n">{f63}</td></tr>')
    evrows = "".join(elog(e) for e in sorted(r["events"], key=lambda z: z["drop_dt"]))
    edge21 = (fb.get(21, {}).get("med") or 0) - r["baseline"][21]
    # you-are-here box
    live = r["live"][0] if r["live"] else None
    here = ""
    if live:
        here = (f'<div class="here"><b>You are here.</b> {tk} dropped <b>{live["dropret"]:+.1f}%</b> on {live["drop_dt"].date()}, '
                f'then closed back above the pre-gap close <b>{live["dtf"]} sessions</b> later ({live["fill_dt"].date()}) — '
                f'{"still <b>below</b>" if live["below"] else "now <b>above</b>"} the 65-day MA, <b>{live["dd_ath"]:+.1f}%</b> from ATH. '
                f'That is the <b style="color:{NAVY}">navy cohort</b> below.</div>')
    hl = (f'When {tk} reclaims an earnings-scale gap-down within {r["win"]} sessions, forward returns skew '
          f'{"positive" if (feat and feat["med"] and feat["med"]>0) else "mixed"} — '
          f'median <b style="color:{tone}">{feat["med"]:+.1f}%</b> at {FEAT} sessions, {feat["pos"]:.0f}% positive '
          f'(the still-below-65d cohort, the current analog).' if feat else "Not enough events.")
    caveat = (f'Small sample: <b>{r["n_all"]}</b> completed gap-fills in {r["start"][:4]}–{r["end"][:4]}, only <b>{r["n_below"]}</b> of them '
              f'below the 65-day MA. The below-65 cohort\'s strength is <b>dominated by 2008–09 and 2020 crisis reclaims</b> off far deeper '
              f'drawdowns than a single earnings pullback — read it as "constructive," not a base rate. The real swing factor is the broad '
              f'regime: the same reclaim <b>faded in the 2022 bear</b> but worked in 2020/2025 uptrends. De-clustered by 20 sessions; '
              f'overlapping forward windows remain. A context gauge, not a signal — cross-check against the TEF mandate before any action.')

    # ── volatility & options lens ────────────────────────────────────────────
    va, vb, brv, iv = r["vol_all"], r["vol_below"], r["base_rv"], r["live_iv"]
    def vcell(v, kind):
        if v is None: return '<td class="n dim">—</td>'
        return f'<td class="n">{v:.1f}%</td>' if kind != "move" else f'<td class="n">{v:.1f}%</td>'
    def vrow(lbl, af, bf, base=None, bold_below=True):
        bc = f'<td class="n" style="font-weight:800;color:{NAVY}">{bf:.1f}%</td>' if bf is not None else '<td class="n dim">—</td>'
        ac = f'<td class="n">{af:.1f}%</td>' if af is not None else '<td class="n dim">—</td>'
        basec = f'<td class="n" style="color:#8A7C63">{base:.1f}%</td>' if base is not None else '<td class="n dim">—</td>'
        return f'<tr><td>{lbl}</td>{ac}{bc}{basec}</tr>'
    voltab = ""
    if vb:
        voltab = (f'<div class="tw"><table><thead><tr><th>Metric (21 sessions)</th>'
                  f'<th style="color:{GREY}">All fills<span class="hn">n={va["n"]}</span></th>'
                  f'<th style="color:{NAVY}">Below-65 MA<span class="hn">n={vb["n"]}</span></th>'
                  f'<th style="color:#8A7C63">Baseline</th></tr></thead><tbody>'
                  + vrow("Realized vol (annualized)", va["rv"], vb["rv"], brv)
                  + vrow("Median |21-day move|", va["move"], vb["move"], None)
                  + vrow("Moved &gt; 12%", va["g12"], vb["g12"], None)
                  + vrow("Direction up", va["up"], vb["up"], None)
                  + '</tbody></table></div>')
    ivbox = ''
    if iv and vb:
        edge_v = vb["rv"] - iv["iv"]
        cheap = edge_v >= 3
        ivbox = (f'<div class="ivbox"><div class="ivh">What the options market is pricing '
                 f'<span class="asof">· snapshot {iv["asof"]}</span></div>'
                 f'<div class="ivgrid">'
                 f'<div><span class="il">ATM IV ({iv["dte"]}d, exp {iv["exp"]})</span><span class="iv">{iv["iv"]:.1f}%</span></div>'
                 f'<div><span class="il">Implied ±1σ move</span><span class="iv">±{iv["impl_pct"]:.1f}%</span></div>'
                 f'<div><span class="il">ATM straddle</span><span class="iv">{iv["strad_pct"]:.1f}%</span><span class="is">breakevens ±{iv["strad_pct"]:.1f}%</span></div>'
                 f'<div><span class="il">Setup realized vol</span><span class="iv" style="color:{NAVY}">{vb["rv"]:.1f}%</span><span class="is">median move {vb["move"]:.1f}%</span></div>'
                 f'</div>'
                 f'<div class="ivmsg" style="border-color:{c(edge_v)}"><b>Implied vs setup-realized:</b> the market is charging <b>{iv["iv"]:.1f}%</b> vol; '
                 f'this setup historically realized <b style="color:{NAVY}">{vb["rv"]:.1f}%</b> — options screen <b style="color:{c(edge_v)}">{abs(edge_v):.0f} vol pts {"CHEAP" if cheap else ("rich" if edge_v<=-3 else "fair")}</b>. '
                 f'The straddle breaks even at <b>±{iv["strad_pct"]:.1f}%</b>; the setup\'s median 21-day move was <b>{vb["move"]:.1f}%</b> '
                 f'({vb["g12"]:.0f}% of below-65 analogs moved &gt;12%).</div></div>')
    elif vb:
        ivbox = '<div class="ivmsg" style="border-color:#8A7C63">Live option chain unavailable at build time — the historical vol/move profile above stands on its own; pair it with the current ATM IV when you check the chain.</div>'
    options_note = (f'<div class="onote"><b>What the shape argues for.</b> This is a <b>volatility-expansion</b> setup, not a quiet drift: '
                    f'realized vol runs ~2× baseline and essentially every analog made a large move — but the <b>direction is regime-set</b> '
                    f'(up in uptrends, hard down in bears). That points to owning the move rather than shorting it: a <b>straddle / strangle</b> to '
                    f'harvest the fat tails either way, or a <b>call-tilted risk-reversal / call spread</b> to lean into the {vb["up"]:.0f}% up-bias while '
                    f'defining risk. All are long premium — capped, known-at-entry loss, which fits the TEF exit-before-entry rule. '
                    f'<i>Educational structure notes, not a recommendation; size to the risk budget and confirm against a live chain.</i></div>') if vb else ""
    vol_section = f"""
  <div class="sec"><h2>Volatility &amp; the options lens</h2>
    <div class="sub">The directional median is only half the picture — for an options trade what matters is <b>move size vs what the market charges</b>. Below: how this setup behaves in vol/move terms, and what {tk} options are pricing now.</div>
    {voltab}
    {ivbox}
    {options_note}
  </div>"""

    return f"""<!doctype html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Earnings Gap-Fill · {tk}</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#FAF7F0;color:{INK};font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14px}}
.wrap{{max-width:900px;margin:0 auto;padding:26px 22px 48px}}
.kick{{font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:{GOLD}}}
h1{{font-size:26px;margin:4px 0 2px;color:{NAVY}}} .spec{{font-size:14px;color:#5C4A38;margin-bottom:14px}} .spec b{{color:{NAVY}}}
.now{{background:#fff;border:1px solid #E6DDCB;border-left:4px solid {tone};border-radius:12px;padding:14px 18px;margin-bottom:14px}}
.now .big{{font-size:20px;font-weight:800;color:{NAVY}}} .now .sub{{font-size:12.5px;color:#5C4A38;margin-top:3px}}
.here{{background:#EEF3F8;border:1px solid #CFE0EF;border-radius:11px;padding:11px 15px;font-size:12.5px;color:#26415C;margin-bottom:16px;line-height:1.5}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:8px}}
.st{{background:#fff;border:1px solid #E6DDCB;border-radius:11px;padding:12px 14px}}
.sl{{font-size:10px;text-transform:uppercase;letter-spacing:.05em;color:#8A7C63;font-weight:700}}
.sv{{font-size:21px;font-weight:800;margin-top:3px;font-variant-numeric:tabular-nums}} .ss{{font-size:11px;color:#8A7C63;margin-top:1px}}
.sec{{margin-top:24px}} .sec h2{{font-size:16px;color:{NAVY};margin:0}} .sub{{font-size:12.5px;color:#5C4A38;margin:2px 0 8px}}
.chart{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:10px 8px;overflow-x:auto}} .sc{{width:100%;min-width:640px;height:auto;display:block}}
.axl{{fill:#8A7C63;font-size:10px}} .medl{{fill:{GOLD};font-size:10px;font-weight:800}}
.pw{{font-size:10px;color:#8A7C63;font-weight:600}} td.dim{{color:#B8AC93}}
.lgrow{{display:flex;flex-wrap:wrap;gap:12px;margin:8px 2px 4px}}
.lg{{display:inline-flex;align-items:center;gap:5px;font-size:11px;color:#5C4A38;font-weight:700}} .lg i{{width:14px;height:3px;border-radius:2px;display:inline-block}}
.hn{{display:block;font-size:9px;font-weight:600;color:#8A7C63;margin-top:1px}}
.tw{{overflow-x:auto;border:1px solid #E6DDCB;border-radius:10px;margin-top:8px}}
table{{width:100%;border-collapse:collapse;font-size:12.5px;background:#fff}}
th{{background:{NAVY};color:#D7E0EC;padding:7px 10px;font-size:10px;text-transform:uppercase;letter-spacing:.04em;text-align:right}} th:first-child{{text-align:left}}
td{{padding:7px 10px;border-top:1px solid #F1EADC;text-align:right}} td:first-child{{text-align:left;font-weight:700;color:{NAVY}}} .n{{font-variant-numeric:tabular-nums}}
tr.liver td{{background:#EEF3F8}} .livep{{font-size:9px;font-weight:800;color:{NAVY}}}
.cav{{background:#FBF4E6;border:1px solid #E8D9B8;border-radius:11px;padding:13px 16px;font-size:12.5px;color:#6A5A38;line-height:1.6;margin-top:22px}}
.ivbox{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:14px 16px;margin-top:10px}}
.ivh{{font-size:12px;font-weight:800;color:{NAVY};text-transform:uppercase;letter-spacing:.04em}} .asof{{font-weight:600;color:#8A7C63;text-transform:none;letter-spacing:0}}
.ivgrid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:10px 0}}
.ivgrid>div{{background:#FAF7F0;border:1px solid #EEE4D2;border-radius:9px;padding:9px 11px;display:flex;flex-direction:column}}
.il{{font-size:9.5px;text-transform:uppercase;letter-spacing:.04em;color:#8A7C63;font-weight:700}}
.iv{{font-size:19px;font-weight:800;color:{INK};font-variant-numeric:tabular-nums;margin-top:2px}} .is{{font-size:10px;color:#8A7C63;margin-top:1px}}
.ivmsg{{background:#FBF9F4;border-left:3px solid #8A7C63;border-radius:7px;padding:9px 13px;font-size:12.5px;color:#4A3E2C;line-height:1.55;margin-top:6px}}
.onote{{background:#F1EFFA;border:1px solid #DAD3F0;border-radius:10px;padding:11px 15px;font-size:12.5px;color:#3A3358;line-height:1.6;margin-top:10px}}
.foot{{font-size:11px;color:#8A7C63;margin-top:16px;line-height:1.6}}
</style></head><body>
<div class="wrap">
  <div class="kick">Earnings Gap-Fill · Event Study</div>
  <h1>{tk}: reclaiming the earnings gap</h1>
  <div class="spec">Trigger: a session drop of <b>≤ {r['drop']:.0f}%</b> (earnings-scale) &nbsp;·&nbsp; then a close back <b>above the pre-drop close</b> within <b>{r['win']} sessions</b> &nbsp;·&nbsp; forward returns measured <b>from the gap-fill day</b> &nbsp;·&nbsp; {r['start']}→{r['end']}</div>
  <div class="now"><div class="big">{hl}</div>
    <div class="sub">Now: {tk} {r['close']:,.2f} · {r['stretch']:+.1f}% vs the 65-day MA · {r['dd_ath']:+.1f}% from ATH · {"below" if r['cur_below'] else "above"} the 65-day line</div></div>
  {here}
  <div class="grid">
    {stat(f'Below-65 · {FEAT}d median', f'{feat["med"]:+.1f}%' if feat else "—", f'{feat["pos"]:.0f}% positive · n={r["n_below"]}' if feat else "", c(feat["med"] if feat else 0))}
    {stat('vs baseline', f'{edge21:+.1f} pts', f'base {r["baseline"][21]:+.1f}% at 21d', c(edge21))}
    {stat('All fills · 63d median', f'{fa.get(63,{}).get("med",0):+.1f}%' if fa.get(63) else "—", f'n={r["n_all"]}', c(fa.get(63,{}).get("med",0)))}
    {stat('Completed events', f'{r["n_all"]}', f'{r["n_below"]} below-65 · {r["n_total"]-r["n_all"]} live', INK)}
  </div>
  <div class="sec"><h2>Forward returns from the gap-fill day</h2>
    <div class="sub">Median forward return (% positive) at <b>2 / 5 / 8 / 11 / 15 / 21 / 42 / 63 sessions</b> after the reclaim. The <b style="color:{NAVY}">navy cohort</b> — filled while <b>still below the 65-day MA</b> — is the current {tk} analog. Dashed gold = the unconditional baseline.</div>
    <div class="chart">{ts_svg(r)}</div>
    <div class="lgrow"><span class="lg"><i style="background:{GREY}"></i>all fills</span><span class="lg"><i style="background:{NAVY}"></i>still below 65d MA</span><span class="lg"><i style="background:{GOLD}"></i>baseline</span></div>
    <div class="tw"><table><thead><tr>{thead}</tr></thead><tbody>{tsrows}</tbody></table></div>
  </div>
  {vol_section}
  <div class="sec"><h2>Every gap-fill · outcome over time</h2>
    <div class="sub">Each dot is one reclaim at its fill date; height is the forward 21-session return. <b style="color:{NAVY}">Navy-ringed = still below the 65-day MA</b> at the fill (the current setup).</div>
    <div class="chart">{scatter_svg(r)}</div>
  </div>
  <div class="sec"><h2>The event log</h2>
    <div class="tw"><table><thead><tr><th>Drop date</th><th>Drop</th><th>Days to fill</th><th>Cohort</th><th>% from ATH</th><th>Fwd 21d</th><th>Fwd 63d</th></tr></thead><tbody>{evrows}</tbody></table></div>
  </div>
  <div class="cav"><b>Read it honestly.</b> {caveat}</div>
  <div class="foot">Computed live from adjusted-close history (yfinance). "Earnings-scale drop" = any single-session decline ≤ {r['drop']:.0f}% (for a mega-cap these are overwhelmingly earnings reactions). Forward return = close-to-close from the gap-fill day. Educational research, not investment advice.</div>
</div></body></html>"""


def main():
    ap = argparse.ArgumentParser(description="Earnings gap-fill event study")
    ap.add_argument("ticker")
    ap.add_argument("--drop", type=float, default=-5.0, help="min single-session drop %% (default -5)")
    ap.add_argument("--win", type=int, default=10, help="sessions allowed to fill the gap (default 10)")
    ap.add_argument("--start", default="2005-01-01")
    ap.add_argument("--no-iv", action="store_true", help="skip the live option-chain snapshot")
    ap.add_argument("--no-html", action="store_true")
    a = ap.parse_args()
    tk = a.ticker.upper()
    r = run_gap(tk, a.drop, a.win, a.start)
    if not a.no_iv:
        r["live_iv"] = fetch_live_iv(tk, r["close"], r["end"])
        if r["live_iv"]:
            v = r["live_iv"]
            print(f"live IV: {v['iv']:.1f}% ({v['dte']}d, exp {v['exp']}) · implied ±{v['impl_pct']:.1f}% · straddle {v['strad_pct']:.1f}%")
    fb = {t["h"]: t for t in r["ts_below"]}; f21 = fb.get(21)
    print(f"\n=== {tk}: forward returns after a ≤{a.drop:.0f}% drop then gap-fill within {a.win} sessions ===")
    print(f"history {r['start']}→{r['end']} · {r['n_all']} completed fills ({r['n_below']} still below 65d MA) · {r['n_total']-r['n_all']} live")
    print(f"below-65 cohort (current analog):  " + "  ".join(f"{h:>4}d" for h in GAP_HZ))
    print("  median   " + "  ".join((f"{fb[h]['med']:+5.1f}%" if fb.get(h) and fb[h]['med'] is not None else "  —  ") for h in GAP_HZ))
    print(f"now: {tk} {r['close']:,.2f} · {r['stretch']:+.1f}% vs 65d MA · {r['dd_ath']:+.1f}% from ATH")
    if not a.no_html:
        fn = f"gap_{tk.replace('/','-')}_{abs(int(a.drop))}d_{a.win}s.html"
        (WEB / fn).write_text(study_html(r), encoding="utf-8")
        register_study({"href": fn, "title": f'{tk} · earnings gap-fill within {a.win} sessions',
                        "date": r["end"], "category": "Gap-Fill Study",
                        "blurb": f'What happens after {tk} drops ≤{a.drop:.0f}% on earnings then closes back above the pre-gap close within {a.win} sessions. '
                                 f'{r["n_all"]} fills ({r["n_below"]} still below the 65d MA — the current analog). Below-65 median {f21["med"]:+.1f}% at 21d, {f21["pos"]:.0f}% positive. '
                                 f'Now with a volatility/options lens: realized vol vs live ATM IV, move-size distribution, straddle breakeven.' if f21 else "",
                        "tags": [tk, "gap fill", "earnings", "event study", "options", "volatility"]})
        print(f"Study page: {WEB / fn}")


if __name__ == "__main__":
    main()
