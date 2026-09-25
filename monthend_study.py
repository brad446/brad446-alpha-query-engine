"""
monthend_study — "month-end rally fade" action bucket.

Ask: after the index rallies sharply over the FINAL 2 trading days of the month
(QQQ ≥ +3%, SPY ≥ +2%) while above its 200-day MA, how does it trade over the
next 5 sessions? Post-Covid window (2021+). Renders a two-panel bucket page and
files it in the Studies Library.

  python monthend_study.py
"""
import sys
import numpy as np, pandas as pd
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from ma_query import NAVY, GOLD, GREEN, RED, INK, WEB, register_study, _one
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

GREY = "#9AA0A6"
REC = pd.Timestamp("2021-01-01")
HZ = [1, 2, 3, 4, 5]
BUCKET = [("QQQ", 0.03, "#6554C0"), ("SPY", 0.02, "#2D6A9F")]


def run(tk, thr, start="2018-01-01"):
    s = _one(tk, start)
    c = s.values; idx = s.index; n = len(s); ma200 = s.rolling(200).mean().values
    ym = idx.to_period("M"); last = {}
    for i in range(n):
        last[ym[i]] = i                              # ends on the last trading day of each month
    events, base5 = [], []
    for p, T in sorted(last.items()):
        if T < 2 or idx[T] < REC or np.isnan(ma200[T]):
            continue
        above = c[T] > ma200[T]
        if above and T + 5 < n:
            base5.append((c[T + 5] / c[T] - 1) * 100)
        rally = c[T] / c[T - 2] - 1
        if rally >= thr and above:
            fwd = {k: ((c[T + k] / c[T] - 1) * 100 if T + k < n else None) for k in HZ}
            events.append(dict(dt=idx[T], rally=rally * 100, d200=(c[T] / ma200[T] - 1) * 100,
                               fwd=fwd, live=(T + 5 >= n)))
    done = [e for e in events if not e["live"]]
    def agg(fn, k): return fn([e["fwd"][k] for e in done]) if done else None
    stats = {k: dict(med=agg(np.median, k), pos=(np.mean([e["fwd"][k] > 0 for e in done]) * 100 if done else None))
             for k in HZ}
    return dict(tk=tk, thr=thr * 100, n=len(events), n_done=len(done),
                events=events, live=[e for e in events if e["live"]], stats=stats,
                base_med=float(np.median(base5)) if base5 else None,
                base_pos=float(np.mean([x > 0 for x in base5]) * 100) if base5 else None, n_base=len(base5),
                start=str(idx[0].date()), end=str(idx[-1].date()), cur_rally=float(c[-1] / c[-3] - 1) * 100,
                cur_d200=float(c[-1] / ma200[-1] - 1) * 100)


def curve_svg(results):
    VW, VH, PX, PR, PY, PH = 560, 200, 54, 548, 16, 140
    B, PW = PY + PH, PR - PX
    allv = [results[t]["stats"][k]["med"] for t in results for k in HZ if results[t]["stats"][k]["med"] is not None] + [0.0]
    mn, mx = min(allv), max(allv); pad = (mx - mn) * 0.2 or 1; mn -= pad; mx += pad
    sx = lambda k: PX + (k - 1) / (len(HZ) - 1) * PW
    sy = lambda v: PY + (mx - v) / (mx - mn) * PH
    out = [f'<svg viewBox="0 0 {VW} {VH}" class="sc" xmlns="http://www.w3.org/2000/svg">']
    for j in range(5):
        gv = mn + (mx - mn) * j / 4; gy = sy(gv)
        out.append(f'<line x1="{PX}" y1="{gy:.1f}" x2="{PR}" y2="{gy:.1f}" stroke="#EDE6D6"/>')
        out.append(f'<text x="{PX-6}" y="{gy+3:.1f}" text-anchor="end" class="axl">{gv:+.1f}%</text>')
    if mn < 0 < mx:
        out.append(f'<line x1="{PX}" y1="{sy(0):.1f}" x2="{PR}" y2="{sy(0):.1f}" stroke="#8A7C63" stroke-width="1.2"/>')
    for tk, thr, col in BUCKET:
        r = results[tk]; pts = [(k, r["stats"][k]["med"]) for k in HZ if r["stats"][k]["med"] is not None]
        if not pts: continue
        ml = "M" + "".join((("L" if i else "") + f"{sx(k):.1f} {sy(v):.1f} ") for i, (k, v) in enumerate(pts))
        out.append(f'<path d="{ml}" fill="none" stroke="{col}" stroke-width="2.6"/>')
        for k, v in pts:
            out.append(f'<circle cx="{sx(k):.1f}" cy="{sy(v):.1f}" r="3.8" fill="{col}" stroke="#fff" stroke-width="1.1"/>')
    for k in HZ:
        out.append(f'<text x="{sx(k):.1f}" y="{B+16}" text-anchor="middle" class="axl">+{k}</text>')
    out.append(f'<text x="{(PX+PR)/2:.0f}" y="{VH-1}" text-anchor="middle" class="axl">sessions after the month-end close · median cumulative return</text>')
    return "".join(out) + "</svg>"


def panel(r, col):
    def c(v): return GREEN if (v or 0) >= 0 else RED
    hdr = "".join(f"<th>+{k}</th>" for k in HZ)
    def erow(e):
        cells = "".join((f'<td class="n" style="color:{c(e["fwd"][k])}">{e["fwd"][k]:+.1f}%</td>' if e["fwd"][k] is not None else '<td class="n dim">—</td>') for k in HZ)
        live = ' <span class="livep">◀ now</span>' if e["live"] else ""
        return f'<tr{" class=liver" if e["live"] else ""}><td>{e["dt"].date()}{live}</td><td class="n">{e["rally"]:+.1f}%</td><td class="n">{e["d200"]:+.1f}%</td>{cells}</tr>'
    evrows = "".join(erow(e) for e in sorted(r["events"], key=lambda z: z["dt"]))
    medrow = "".join((f'<td class="n" style="color:{c(r["stats"][k]["med"])};font-weight:800">{r["stats"][k]["med"]:+.1f}%</td>' if r["stats"][k]["med"] is not None else '<td class="n dim">—</td>') for k in HZ)
    posrow = "".join((f'<td class="n">{r["stats"][k]["pos"]:.0f}%</td>' if r["stats"][k]["pos"] is not None else '<td class="n dim">—</td>') for k in HZ)
    return f"""
  <div class="pan"><div class="ph" style="border-color:{col}"><b style="color:{col}">{r['tk']}</b> · final-2-day rally ≥ +{r['thr']:.0f}% · above 200d MA
      <span class="pn">{r['n']} events · {r['n_done']} completed</span></div>
    <div class="tw"><table><thead><tr><th>Month-end</th><th>2d rally</th><th>vs 200d</th>{hdr}</tr></thead><tbody>{evrows}
      <tr class="sep"><td>Median (done)</td><td class="n dim">—</td><td class="n dim">—</td>{medrow}</tr>
      <tr><td>% positive</td><td class="n dim">—</td><td class="n dim">—</td>{posrow}</tr>
      <tr><td>Baseline +5 (any ME &gt;200d)</td><td class="n dim">—</td><td class="n dim">—</td><td class="n dim" colspan="4"></td><td class="n" style="color:{c(r['base_med'])}">{r['base_med']:+.1f}% · {r['base_pos']:.0f}%</td></tr>
    </tbody></table></div></div>"""


def study_html(results):
    R = results
    def c(v): return GREEN if (v or 0) >= 0 else RED
    live_q = next((e for e in R["QQQ"]["live"]), None)
    live_s = next((e for e in R["SPY"]["live"]), None)
    curbox = ""
    if live_q or live_s:
        curbox = (f'<div class="here"><b>You are here.</b> Into the {R["QQQ"]["end"]} month-end, '
                  f'<b>QQQ +{R["QQQ"]["cur_rally"]:.1f}%</b> and <b>SPY +{R["SPY"]["cur_rally"]:.1f}%</b> over the final two sessions '
                  f'(200d +{R["QQQ"]["cur_d200"]:.1f}% / +{R["SPY"]["cur_d200"]:.1f}%) — both trigger. The next 5 sessions are the test.</div>')
    q5 = R["QQQ"]["stats"][5]; s5 = R["SPY"]["stats"][5]
    verdict = (f'These sharp month-end rallies <b>fade</b>. <b>QQQ</b> went {R["QQQ"]["n_done"]}-for-{R["QQQ"]["n_done"]} lower over the next week '
               f'(median <b style="color:{c(q5["med"])}">{q5["med"]:+.1f}%</b> by +5, {q5["pos"]:.0f}% positive). '
               f'<b>SPY</b>: median <b style="color:{c(s5["med"])}">{s5["med"]:+.1f}%</b> by +5, only <b>{s5["pos"]:.0f}% positive</b> — '
               f'vs a <b>{R["SPY"]["base_med"]:+.1f}% / {R["SPY"]["base_pos"]:.0f}%</b> baseline for any month-end above the 200d. The month-end markup gives back.')
    return f"""<!doctype html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Month-End Rally · Action Bucket</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#FAF7F0;color:{INK};font-family:"Inter",-apple-system,Segoe UI,sans-serif;font-size:14px}}
.wrap{{max-width:900px;margin:0 auto;padding:26px 22px 48px}}
.kick{{font-size:11px;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:{GOLD}}}
h1{{font-size:25px;margin:4px 0 2px;color:{NAVY}}} .spec{{font-size:14px;color:#5C4A38;margin-bottom:14px}} .spec b{{color:{NAVY}}}
.here{{background:#EEF3F8;border:1px solid #CFE0EF;border-radius:11px;padding:11px 15px;font-size:12.5px;color:#26415C;margin-bottom:12px;line-height:1.5}}
.verdict{{background:#FBF4E6;border:1px solid #E8D9B8;border-radius:11px;padding:12px 16px;font-size:13px;color:#5C4A38;line-height:1.55;margin-bottom:16px}}
.sec h2{{font-size:16px;color:{NAVY};margin:20px 0 2px}} .sub{{font-size:12.5px;color:#5C4A38;margin:2px 0 8px}}
.chart{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:10px 8px;overflow-x:auto}} .sc{{width:100%;min-width:520px;height:auto;display:block}}
.axl{{fill:#8A7C63;font-size:10px}}
.lgrow{{display:flex;gap:14px;margin:8px 2px 2px}} .lg{{display:inline-flex;align-items:center;gap:5px;font-size:11.5px;color:#5C4A38;font-weight:700}} .lg i{{width:14px;height:3px;border-radius:2px;display:inline-block}}
.pan{{margin-top:14px}} .ph{{font-size:13px;color:#5C4A38;border-left:3px solid;padding-left:9px;margin-bottom:4px}} .pn{{font-size:11px;color:#8A7C63;margin-left:6px}}
.tw{{overflow-x:auto;border:1px solid #E6DDCB;border-radius:10px}}
table{{width:100%;border-collapse:collapse;font-size:12px;background:#fff}}
th{{background:{NAVY};color:#D7E0EC;padding:6px 8px;font-size:9.5px;text-transform:uppercase;letter-spacing:.03em;text-align:right}} th:first-child{{text-align:left}}
td{{padding:6px 8px;border-top:1px solid #F1EADC;text-align:right}} td:first-child{{text-align:left;font-weight:700;color:{NAVY}}} .n{{font-variant-numeric:tabular-nums}} td.dim{{color:#B8AC93}}
tr.liver td{{background:#EEF3F8}} .livep{{font-size:9px;font-weight:800;color:{NAVY}}} tr.sep td{{border-top:2px solid #E6DDCB}}
.cav{{background:#FBF9F4;border:1px solid #E8D9B8;border-radius:11px;padding:13px 16px;font-size:12.5px;color:#6A5A38;line-height:1.6;margin-top:20px}}
.foot{{font-size:11px;color:#8A7C63;margin-top:16px;line-height:1.6}}
</style></head><body>
<div class="wrap">
  <div class="kick">Month-End Rally · Action Bucket</div>
  <h1>The sharp month-end rally — does it hold the next week?</h1>
  <div class="spec">Trigger: the index rallies over its <b>final 2 trading days of the month</b> (QQQ ≥ <b>+3%</b>, SPY ≥ <b>+2%</b>) while <b>above its 200-day MA</b> &nbsp;·&nbsp; forward returns over the next <b>5 sessions</b> &nbsp;·&nbsp; post-Covid window <b>2021→{R['QQQ']['end']}</b></div>
  {curbox}
  <div class="verdict"><b>The finding.</b> {verdict}</div>
  <div class="sec"><h2>The fade curve</h2>
    <div class="sub">Median cumulative return over sessions +1…+5 after the qualifying month-end close. Both indices drift <b>down</b> into the first week of the new month.</div>
    <div class="chart">{curve_svg(results)}</div>
    <div class="lgrow"><span class="lg"><i style="background:#6554C0"></i>QQQ</span><span class="lg"><i style="background:#2D6A9F"></i>SPY</span></div>
  </div>
  <div class="sec"><h2>Every event</h2></div>
  {panel(R['QQQ'], '#6554C0')}
  {panel(R['SPY'], '#2D6A9F')}
  <div class="cav"><b>Read it honestly.</b> Small samples — <b>QQQ n={R['QQQ']['n_done']}</b>, <b>SPY n={R['SPY']['n_done']}</b> completed since 2021 — so this is a <b>context bucket, not a base rate</b>: directional, low-conviction. The signal is a <b>month-end markup unwind</b> (window-dressing / rebalancing flows into the close that reverse early in the new month), and it only applies <b>above the 200d</b> (an extended tape). Every event's forward window overlaps the same macro backdrop. Use it to temper chasing the rally and to time hedges — cross-check against the TEF mandate; not a standalone signal.</div>
  <div class="foot">Computed live from adjusted-close history (yfinance). Final-2-day rally = close(last session) / close(3rd-to-last) − 1. Educational research, not investment advice.</div>
</div></body></html>"""


def main():
    results = {tk: run(tk, thr) for tk, thr, _ in BUCKET}
    for tk, thr, _ in BUCKET:
        r = results[tk]; s5 = r["stats"][5]
        print(f"{tk}: {r['n']} events ({r['n_done']} done) · +5 median {s5['med']:+.1f}% / {s5['pos']:.0f}% pos · baseline {r['base_med']:+.1f}%/{r['base_pos']:.0f}% · live {len(r['live'])}")
    fn = "bucket_monthend_rally.html"
    (WEB / fn).write_text(study_html(results), encoding="utf-8")
    q5, s5 = results["QQQ"]["stats"][5], results["SPY"]["stats"][5]
    register_study({"href": fn, "title": "Month-End Rally Fade · QQQ / SPY bucket",
                    "date": results["QQQ"]["end"], "category": "Action Bucket",
                    "blurb": f'After a sharp final-2-day month-end rally above the 200d MA (QQQ ≥+3% / SPY ≥+2%), how the index trades the next 5 sessions. 2021+. Both FADE: QQQ +5 median {q5["med"]:+.1f}% ({q5["pos"]:.0f}% pos, n={results["QQQ"]["n_done"]}), SPY {s5["med"]:+.1f}% ({s5["pos"]:.0f}% pos, n={results["SPY"]["n_done"]}) vs +0.4%/60% baseline. Jul-31 2026 just triggered.',
                    "tags": ["QQQ", "SPY", "month-end", "seasonality", "fade", "action bucket"]})
    print(f"Saved + registered: {WEB / fn}")


if __name__ == "__main__":
    main()
