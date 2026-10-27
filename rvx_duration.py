"""
RVX Duration Edge — live low-volatility regime tracker (IWM)
===========================================================
Tracks the CBOE Russell 2000 Volatility Index (RVX) sub-20 regime and its
DURATION. The research thesis (AQI RVX Duration Edge): once RVX has closed below
20 for a sustained streak, small caps (IWM) grind higher — the edge is the
DURATION, with a day-11 "crystallized signal" and a day-16+ entrenched regime.
This page live-counts the current sub-20 streak and counts down to the day-11
trigger, and validates the framework on our own data (with an honest note on the
survivorship in the headline number).
Data: CBOE RVX_History.csv (daily) + yfinance IWM.  Output: web/rvx_duration.html
"""
import sys, os, io, json, urllib.request
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#1B5E4A"; GREEN = "#1B7A43"; AMBER = "#B8860B"; RED = "#B22222"
THRESH = 20.0; TRIGGER = 11

# ── Data ─────────────────────────────────────────────────────────────────────
print("Fetching CBOE RVX..." )
CACHE = Path(__file__).parent / "cache"; CACHE.mkdir(exist_ok=True)
rvx = None
try:
    req = urllib.request.Request("https://cdn.cboe.com/api/global/us_indices/daily_prices/RVX_History.csv",
                                 headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(req, timeout=25).read()
    (CACHE / "rvx_history.csv").write_bytes(raw)
    rvx = pd.read_csv(io.BytesIO(raw), parse_dates=["DATE"]).set_index("DATE")["CLOSE"].sort_index()
except Exception as e:
    print(f"  CBOE fetch failed ({e}); using cache")
    if (CACHE / "rvx_history.csv").exists():
        rvx = pd.read_csv(CACHE / "rvx_history.csv", parse_dates=["DATE"]).set_index("DATE")["CLOSE"].sort_index()
if rvx is None or not len(rvx):
    raise SystemExit("no RVX data")

import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)
iwm = yf.download("IWM", start="2005-01-01", progress=False, auto_adjust=True)["Close"]
if hasattr(iwm, "columns"): iwm = iwm.iloc[:, 0]
iwm = iwm.dropna()
df = pd.concat([rvx.rename("rvx"), iwm.rename("iwm")], axis=1).dropna()
asof = rvx.index[-1]
rvx_last = float(rvx.iloc[-1])

# ── Current sub-20 streak ────────────────────────────────────────────────────
below = (rvx < THRESH)
streak = 0
for v in below.iloc[::-1]:
    if bool(v): streak += 1
    else: break
in_regime = streak >= 1
days_to_trigger = max(0, TRIGGER - streak)
# IWM return since the streak started
if streak >= 1:
    start_i = df.index.get_indexer([rvx.index[-streak]], method="nearest")[0]
    iwm_since = (float(df["iwm"].iloc[-1]) / float(df["iwm"].iloc[start_i]) - 1) * 100 if start_i >= 0 else None
else:
    iwm_since = None

if streak == 0:
    regime, action, rc = "ABOVE 20", "No signal — RVX above the threshold", "na"
elif streak <= 5:
    regime, action, rc = "COIN-FLIP (Days 1-5)", "Wait & observe — fragile, mean-reverting", "amber"
elif streak <= 10:
    regime, action, rc = "BUILDING (Days 6-10)", "Approaching the filter — hold fire", "amber"
elif streak <= 15:
    regime, action, rc = "CRYSTALLIZED (Days 11-15)", "Deploy long IWM delta — the signal has fired", "green"
else:
    regime, action, rc = "ENTRENCHED (Days 16+)", "Ride & trail stops — self-sustaining trend", "green"

# ── Streak stats & duration table (our validation on full history) ───────────
b = below.reindex(df.index).fillna(False).values.astype(bool)
iv = df["iwm"].values; N = len(df)
streaks = []; i = 0
while i < N:
    if b[i]:
        j = i
        while j < N and b[j]: j += 1
        streaks.append((i, j - 1)); i = j
    else:
        i += 1
streaks = [s for s in streaks if s[1] > s[0]]
durs = [e - s + 1 for s, e in streaks]
def overstreak(lo, hi):
    rs = []
    for s, e in streaks:
        if lo <= (e - s + 1) <= hi:
            base = iv[s - 1] if s > 0 else iv[s]
            rs.append(iv[e] / base - 1)
    rs = np.array(rs)
    return len(rs), (round(float((rs > 0).mean()) * 100, 0) if len(rs) else None), (round(float(np.mean(rs)) * 100, 2) if len(rs) else None)
def fwd_from_day(day_lo, day_hi, H=10):
    sd = np.zeros(N, int)
    for k in range(N): sd[k] = (sd[k-1] + 1 if (b[k] and k > 0) else (1 if b[k] else 0))
    idx = [k for k in range(N - H) if day_lo <= sd[k] <= day_hi]
    fr = np.array([iv[k + H] / iv[k] - 1 for k in idx])
    return (round(float((fr > 0).mean()) * 100, 0) if len(fr) else None)
DUR = []
for lab, lo, hi in [("2–5", 2, 5), ("6–10", 6, 10), ("11–15", 11, 15), ("16+", 16, 9999)]:
    n, w, m = overstreak(lo, hi)
    DUR.append(dict(lab=lab, n=n, pos=w, mean=m, fwd=fwd_from_day(lo, hi)))
n_streaks = len(streaks); avg_dur = round(float(np.mean(durs)), 1) if durs else 0
allr = np.array([iv[e] / (iv[s - 1] if s > 0 else iv[s]) - 1 for s, e in streaks])
avg_over = round(float(allr.mean()) * 100, 2) if len(allr) else 0
print(f"RVX {rvx_last:.2f} asof {asof.date()} · sub-20 streak = {streak} · {days_to_trigger} to trigger · "
      f"{n_streaks} streaks, avg {avg_dur}d, +{avg_over}% over-streak")

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("TRADING IDEAS", "RVX Duration")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
chrome_hdr = _aq_chrome_header("RVX Duration Edge — Low-Vol Regime Tracker (IWM)",
    f"When the Russell 2000 vol index (RVX) closes below 20 and <b>stays</b> there, small caps grind higher — the edge is the "
    f"<b>duration</b>. Live-tracking the current sub-20 streak &amp; the day-{TRIGGER} trigger · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer(f"RVX = CBOE Russell 2000 Volatility Index (daily close) · streak = consecutive daily closes below {int(THRESH)} · "
    f"the day-{TRIGGER} 'crystallized signal' is when the low-vol regime has proven durable · over-streak return is measured from the bar before the "
    "streak to its last day (survivorship-conditioned) · Not investment advice")

RC = {"green": GREEN, "amber": AMBER, "red": RED, "na": "#8B6F47"}
hero_col = RC[rc]
prog = min(1.0, streak / TRIGGER) if streak else 0.0
prog_txt = (f"Day {streak} of {TRIGGER} · {days_to_trigger} session{'s' if days_to_trigger != 1 else ''} to the trigger"
            if 0 < streak < TRIGGER else
            (f"Day {streak} · signal is LIVE" if streak >= TRIGGER else "RVX is above 20 — no streak"))

def sc(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    sc("RVX (last close)", f"{rvx_last:.2f}", ("below 20 ✓" if rvx_last < THRESH else "above 20"), ("grn" if rvx_last < THRESH else "amb")),
    sc("Sub-20 streak", f"{streak}d", f"{days_to_trigger} to the day-{TRIGGER} trigger", "navy"),
    sc("Regime", regime.split(" (")[0], action.split(" — ")[0], ("grn" if rc == "green" else "amb")),
    sc("IWM since streak", (f"{iwm_since:+.1f}%" if iwm_since is not None else "—"), "small-cap move in the regime", "navy"),
])

# regime matrix rows
MATRIX = [
    ("2–5 days", "≈53%", "Fragile / mean-reverting", "Wait &amp; observe", 1 <= streak <= 5),
    ("6–10 days", "building", "Filter forming", "Hold fire", streak in range(6, 11)),
    (f"{TRIGGER}–15 days", "&gt;92%*", "Crystallized signal", "Deploy long IWM delta", 11 <= streak <= 15),
    ("16+ days", "high continuation", "Self-sustaining trend", "Ride &amp; trail stops", streak >= 16),
]
mrows = ""
for dur, wp, ms, act, here in MATRIX:
    cls = ' class="hererow"' if here else ''
    mrows += (f'<tr{cls}><td class="lft"><b>{dur}</b></td><td>{wp}</td>'
              f'<td class="lft">{ms}</td><td class="lft">{act}</td></tr>')

drows = ""
for r in DUR:
    hot = ' style="background:#E4F2E9"' if r["lab"] == "11–15" else ''
    drows += (f'<tr{hot}><td class="lft">{r["lab"]} days</td><td>{r["n"]}</td>'
              f'<td class="{ "up" if (r["pos"] or 0)>=50 else "dn" }">{int(r["pos"]) if r["pos"] is not None else "—"}%</td>'
              f'<td class="{ "up" if (r["mean"] or 0)>=0 else "dn" }">{r["mean"]:+.2f}%</td>'
              f'<td>{int(r["fwd"]) if r["fwd"] is not None else "—"}%</td></tr>')

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — RVX Duration Edge</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}} .grn{{color:{GREEN}}} .amb{{color:{AMBER}}}
.wrap{{max-width:1120px;margin:0 auto;padding:16px}}
.dlbtn{{display:inline-flex;align-items:center;gap:7px;background:{ACCENT};color:#fff;font-weight:700;font-size:12px;padding:8px 15px;border-radius:6px;text-decoration:none;margin:2px 6px 12px 2px}}
.hero{{background:#12100B;border-radius:10px;padding:18px 20px;margin-bottom:14px;color:#F5DEB3}}
.hero-top{{display:flex;justify-content:space-between;align-items:baseline;flex-wrap:wrap;gap:10px}}
.hero-reg{{font-size:19px;font-weight:800;color:{hero_col}}}
.hero-act{{font-size:13px;color:#E8D5B0}}
.pbar{{position:relative;height:26px;background:#2A2419;border-radius:6px;overflow:hidden;margin:12px 0 6px}}
.pbar-f{{height:100%;background:linear-gradient(90deg,{AMBER},{GREEN});width:{int(prog*100)}%}}
.pbar-t{{position:absolute;inset:0;display:flex;align-items:center;padding-left:11px;font-size:11.5px;font-weight:700;color:#fff}}
.ticks{{display:flex;justify-content:space-between;font-size:9px;color:#94886F;margin-top:2px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1000px}}
.sect-h{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.7px;margin:16px 2px 9px}}
table.t{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.t th{{background:#2C1A0A;color:#F5DEB3;padding:7px 8px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}}
table.t th.lft,table.t td.lft{{text-align:left}}
table.t td{{padding:6px 8px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right}}
.hererow td{{background:#E4F2E9!important;font-weight:700}}
.up{{color:#1B7A43}} .dn{{color:#B22222}}
.grid2{{display:flex;gap:16px;flex-wrap:wrap}} .g-l{{flex:1;min-width:300px}} .g-r{{flex:1;min-width:300px}}
.note{{font-size:11px;color:#8B6F47;margin-top:9px;line-height:1.55}}
.warn{{font-size:12px;color:#7A3A12;line-height:1.55;background:#FBF0E2;border-left:4px solid {AMBER};border-radius:0 5px 5px 0;padding:11px 13px;margin:6px 0 12px}}
</style></head><body>
{chrome_hdr}
{nav_html}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <a class="dlbtn" href="reports/AQI-RVX-Duration-Edge.pdf" target="_blank">📄 Download client brief (PDF)</a>
  <a class="dlbtn" href="reports/RVX-Duration-Edge.pdf" target="_blank" style="background:#6b5c44">📑 Source research deck</a>
  <div class="hero">
    <div class="hero-top">
      <div><div class="hero-reg">{regime}</div><div class="hero-act">{action}</div></div>
      <div style="text-align:right"><div style="font-size:11px;color:#B8A98A">RVX {rvx_last:.2f} · {asof_str}</div>
        <div style="font-size:11px;color:#B8A98A">{n_streaks} prior streaks · avg {avg_dur} days · +{avg_over}% over-streak</div></div>
    </div>
    <div class="pbar"><div class="pbar-f"></div><div class="pbar-t">{prog_txt}</div></div>
    <div class="ticks"><span>0</span><span>Day 2</span><span>Day 6</span><span>Day 11 · trigger</span><span>16+</span></div>
  </div>
  <div class="intro">The <b>RVX Duration Edge</b> tracks how long the Russell 2000 volatility index (RVX) has held below <b>20</b>. A sub-20 RVX
  is a low-vol backdrop that has historically favoured small caps — but the research's key claim is that <b>duration is the edge</b>: the signal
  "crystallizes" once the streak survives to <b>day {TRIGGER}</b>. This page live-counts the current streak and the countdown to that trigger.
  RVX just closed at <b>{rvx_last:.2f}</b>, putting us on <b>day {streak}</b> of a sub-20 streak — <b>{days_to_trigger} session{'s' if days_to_trigger!=1 else ''}</b> from the day-{TRIGGER} trigger.</div>

  <div class="sect-h">AQI regime classification matrix</div>
  <div style="overflow-x:auto"><table class="t"><thead><tr>
    <th class="lft">Streak duration</th><th>Win prob</th><th class="lft">Market state</th><th class="lft">Strategic action</th>
  </tr></thead><tbody>{mrows}</tbody></table></div>
  <div class="note">Your current position is highlighted. *The &gt;92% headline is an <b>over-the-streak</b> figure — see the validation below.</div>

  <div class="sect-h">Validation on our data — and the honest caveat</div>
  <div class="grid2">
    <div class="g-l"><table class="t"><thead><tr><th class="lft">Streak lasted</th><th>n</th><th>% up over streak</th><th>mean</th><th>fwd-10d win</th></tr></thead>
      <tbody>{drows}</tbody></table>
      <div class="note">Reproduced on CBOE RVX + IWM, {int(df.index[0].year)}–{int(asof.year)}: {n_streaks} sub-20 streaks, avg {avg_dur} days, <b>+{avg_over}%</b> mean over-streak IWM return.</div>
    </div>
    <div class="g-r"><div class="warn"><b>Read the number correctly.</b> The "&gt;92% at days 11–15" is the return measured <b>over</b> a streak that <i>turned out</i>
      to last that long — a low-vol regime that persists 11+ days is, almost by construction, one where small caps ground higher, and you can't know at
      day 11 that it won't break on day 12. That is <b>survivorship-conditioned</b>. The cleaner, tradeable measure — the forward 10-day IWM return <i>from</i>
      a given streak-day (last column) — is far more muted (~50%). So treat day 11 as <b>regime confirmation</b> (a durable low-vol, bullish-small-cap backdrop
      worth a longer IWM hold), not a 92%-win timing entry.</div>
    </div>
  </div>

  <div class="sect-h">The trade, at the day-{TRIGGER} trigger</div>
  <div style="overflow-x:auto"><table class="t"><thead><tr><th class="lft">Desk</th><th class="lft">Action once RVX has closed &lt; 20 for {TRIGGER} sessions</th></tr></thead><tbody>
    <tr><td class="lft"><b>Equity PMs</b></td><td class="lft">Rotate into small-cap (IWM) long delta — the regime favours a multi-week hold (avg streak resolves ~{avg_dur} days).</td></tr>
    <tr><td class="lft"><b>Options / vol</b></td><td class="lft">Sell IWM puts or put spreads — the established low-vol regime supports premium collection with limited downside-expansion risk.</td></tr>
    <tr><td class="lft"><b>Risk mgmt</b></td><td class="lft">Expand risk limits on existing longs; pivot from entry to trend-riding once past day 16, and trail stops as the streak approaches its ~{avg_dur}-day average.</td></tr>
  </tbody></table></div>
  <div class="note">Invalidation: a daily RVX close back <b>above 20</b> ends the streak and the regime — the whole thesis resets. Source: AQI RVX Duration Edge brief
  &amp; the <a href="https://docs.google.com/document/d/1jKxkslxuo_aJdsK4GTSBHxIz9lUEPEEN7z4Dm-Cudms/edit" target="_blank">RVX &amp; IWM findings doc</a>. This live study re-counts the streak every build.</div>
</div>
{chrome_ftr}
</body></html>"""

out = WEB / "rvx_duration.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)")


# ── Branded AQI PDF (client distribution) ────────────────────────────────────
def build_pdf():
    import tempfile
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                    TableStyle, Image, HRFlowable, KeepTogether)

    TEAL = colors.HexColor("#1B5E4A"); GRN = colors.HexColor("#1B7A43")
    AMB = colors.HexColor("#B8860B"); DARK = colors.HexColor("#12100B")
    TAN = colors.HexColor("#8B6F47"); CREAM = colors.HexColor("#F7F3EC")
    RED = colors.HexColor("#B22222")

    # -- chart: over-streak %-up vs forward-10d win, by duration (the survivorship gap) --
    labs = [r["lab"] for r in DUR]
    over = [r["pos"] or 0 for r in DUR]; fwd = [r["fwd"] or 0 for r in DUR]
    x = np.arange(len(labs)); w = 0.38
    fig, ax = plt.subplots(figsize=(7.0, 3.2), dpi=150)
    ax.bar(x - w/2, over, w, color="#1B7A43", label="% up OVER the streak (survivorship)")
    ax.bar(x + w/2, fwd, w, color="#9AA7B0", label="forward 10-day win % (tradeable)")
    ax.axhline(50, color="#C8A97A", ls=":", lw=1)
    ax.set_xticks(x); ax.set_xticklabels([f"{l} days" for l in labs], fontsize=9)
    ax.set_ylabel("% positive", fontsize=9); ax.set_ylim(0, 105); ax.tick_params(labelsize=8)
    for sp in ("top", "right"): ax.spines[sp].set_visible(False)
    ax.legend(fontsize=7.5, frameon=False, loc="upper left")
    ax.grid(True, axis="y", color="#F0E6D3", lw=0.6)
    fig.tight_layout()
    chart_png = Path(tempfile.gettempdir()) / "aq_rvx_chart.png"
    fig.savefig(chart_png, bbox_inches="tight"); plt.close(fig)

    pdf_path = WEB / "reports" / "AQI-RVX-Duration-Edge.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", fontSize=9.2, leading=13.5, textColor=DARK, spaceAfter=6)
    h = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11, textColor=TEAL, spaceBefore=8, spaceAfter=4)
    title = ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=19, textColor=DARK, leading=22, spaceAfter=2)
    sub = ParagraphStyle("sub", fontName="Helvetica-Oblique", fontSize=10.5, textColor=TAN, spaceAfter=8)
    small = ParagraphStyle("small", fontName="Helvetica", fontSize=7.6, textColor=TAN, leading=10)

    e = []
    e.append(Paragraph("RVX Duration Edge", title))
    e.append(Paragraph("Isolating high-probability IWM triggers in low-volatility regimes", sub))
    e.append(Paragraph(f"<b>AQI-QNT RVX-Duration</b> &nbsp;|&nbsp; {asof_str} &nbsp;|&nbsp; CBOE RVX (daily close) + IWM &nbsp;|&nbsp; "
                       f"{n_streaks} sub-20 streaks since {int(df.index[0].year)}", small))
    e.append(HRFlowable(width="100%", thickness=1.2, color=TEAL, spaceBefore=6, spaceAfter=8))

    # live-state banner
    scol = {"green": GRN, "amber": AMB, "na": TAN}[rc]
    live_txt = (f"Day {streak} of {TRIGGER} &mdash; {days_to_trigger} session(s) to the trigger" if 0 < streak < TRIGGER
                else (f"Day {streak} &mdash; signal is LIVE" if streak >= TRIGGER else "RVX above 20 &mdash; no active streak"))
    e.append(Table([[Paragraph(f'<b><font color="white">LIVE: {regime}</font></b>', body),
                     Paragraph(f'<font color="white">RVX {rvx_last:.2f} &middot; {live_txt} &middot; {action}</font>', small)]],
                   colWidths=[2.4*inch, 4.4*inch],
                   style=TableStyle([("BACKGROUND", (0, 0), (-1, -1), scol), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                     ("LEFTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)])))
    e.append(Spacer(1, 8))

    e.append(Paragraph("The thesis", h))
    e.append(Paragraph(f"When the CBOE Russell 2000 Volatility Index (RVX) closes below <b>20</b> and <b>stays</b> there, small caps (IWM) have "
                       f"historically ground higher. The key claim is that <b>duration is the edge</b>: merely crossing the threshold is a coin flip, "
                       f"but a streak that survives to <b>day {TRIGGER}</b> marks a durable, self-sustaining low-volatility regime. Across {n_streaks} sub-20 "
                       f"streaks since {int(df.index[0].year)}, the average streak ran <b>{avg_dur} days</b> and IWM returned <b>+{avg_over}%</b> over the regime. "
                       f"RVX last closed at <b>{rvx_last:.2f}</b>, placing us on day {streak} of a streak &mdash; {days_to_trigger} session(s) from the day-{TRIGGER} trigger.", body))

    e.append(Paragraph("AQI regime classification matrix", h))
    def _san(t):
        for a, b in [("&gt;", ">"), ("&amp;", "&"), ("≈", "~"), ("✓", ""), ("–", "-"), ("—", "-")]:
            t = t.replace(a, b)
        return t.strip()
    mx = [["Streak duration", "Win prob", "Market state", "Strategic action"]]
    for dur, wp, ms, act, here in MATRIX:
        mx.append([_san(dur), _san(wp) + ("  <- here" if here else ""), _san(ms), _san(act)])
    mt = Table(mx, colWidths=[1.3*inch, 1.15*inch, 2.05*inch, 2.3*inch])
    mt.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.4),
                            ("BACKGROUND", (0, 0), (-1, 0), DARK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#F5DEB3")),
                            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CREAM]),
                            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    for i, (_, _, _, _, here) in enumerate(MATRIX, 1):
        if here:
            mt.setStyle(TableStyle([("BACKGROUND", (0, i), (-1, i), colors.HexColor("#E4F2E9")), ("FONTNAME", (0, i), (-1, i), "Helvetica-Bold")]))
    e.append(mt); e.append(Spacer(1, 8))

    e.append(Paragraph("Validation on our data &mdash; and the honest caveat", h))
    e.append(Image(str(chart_png), width=6.6*inch, height=3.0*inch))
    e.append(Paragraph("<b>Read the number correctly.</b> The research's headline &ldquo;&gt;92% at days 11-15&rdquo; is the return measured <b>over</b> a streak "
                       "that <i>turned out</i> to last that long &mdash; a low-vol regime that persists 11+ days is, almost by construction, one where small caps rose, "
                       "and you cannot know at day 11 that it won&rsquo;t break on day 12. That is <b>survivorship-conditioned</b> (green bars). The cleaner, tradeable "
                       "measure &mdash; the forward 10-day IWM win from a given streak-day (grey bars) &mdash; is far more muted (~50%). Treat day 11 as <b>regime "
                       "confirmation</b>: a durable low-volatility, bullish-small-cap backdrop worth a multi-week IWM hold, not a 92%-win timing entry.", body))

    e.append(KeepTogether([Paragraph("The trade, at the day-11 trigger", h),
        Table([["Desk", "Action once RVX has closed < 20 for 11 sessions"],
               ["Equity PMs", "Rotate into small-cap (IWM) long delta; the regime favours a multi-week hold (avg streak ~%s days)." % avg_dur],
               ["Options / vol", "Sell IWM puts or put spreads - the low-vol regime supports premium collection with limited downside-expansion risk."],
               ["Risk mgmt", "Expand limits on existing longs; pivot from entry to trend-riding past day 16 and trail stops toward the ~%s-day average." % avg_dur],
               ["Invalidation", "A daily RVX close back ABOVE 20 ends the streak and the regime - the thesis resets."]],
              colWidths=[1.3*inch, 5.5*inch],
              style=TableStyle([("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTSIZE", (0, 0), (-1, -1), 8.4),
                                ("BACKGROUND", (0, 0), (-1, 0), TEAL), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, 1), (0, -1), "Helvetica-Bold"),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CREAM]), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)])) ]))

    def _decorate(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(TEAL); canvas.rect(0, 10.55*inch, letter[0], 0.45*inch, fill=1, stroke=0)
        canvas.setFillColor(colors.white); canvas.setFont("Helvetica-Bold", 11)
        canvas.drawString(0.6*inch, 10.68*inch, "ALPHA QUERY INTELLIGENCE")
        canvas.setFont("Helvetica", 8); canvas.drawRightString(letter[0]-0.6*inch, 10.69*inch, "Quantitative Research - RVX Duration Edge")
        canvas.setFillColor(TAN); canvas.setFont("Helvetica", 7)
        canvas.drawString(0.6*inch, 0.45*inch, "AlphaQuery Intelligence - research, not investment advice - RVX: CBOE (daily close), IWM: adjusted")
        canvas.drawRightString(letter[0]-0.6*inch, 0.45*inch, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(pdf_path), pagesize=letter, topMargin=1.15*inch, bottomMargin=0.75*inch,
                            leftMargin=0.6*inch, rightMargin=0.6*inch,
                            title="Alpha Query Intelligence - RVX Duration Edge", author="Alpha Query Intelligence")
    doc.build(e, onFirstPage=_decorate, onLaterPages=_decorate)
    print(f"Saved: {pdf_path}  ({pdf_path.stat().st_size:,} bytes)")

try:
    build_pdf()
except Exception as ex:
    print(f"PDF build skipped: {ex}")
