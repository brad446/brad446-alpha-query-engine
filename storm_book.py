"""
STORM Book — the weighted top-10 model portfolio
================================================
Runs through the Trading-Ideas scanners (Trigger Portal · Large Movers · 65d
Touch & Go), scores every candidate by STORM outcome-potential, de-dupes to one
line per instrument (rewarding signal confluence), selects the best 10 and
CONVICTION-WEIGHTS them into a model portfolio. Each trade carries an entry, a
Take-It scaled-exit skeleton (20/30/30/20 profit rungs + mirror loss-taker sized
off its own historical 21-day edge) and a hard stop. Re-ranks every build.

Consumes web/data/cand_*.json emitted by the three scanners.
Output: web/storm_book.html and web/data/storm_book.json.
Both are desk-only on the public site (web/desk_gate.js). The nightly rewrite does not un-gate them.
"""
import sys, os, json, glob, re
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))
WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"
SRC_LBL = {"portal": "⚡ Trigger Portal", "movers": "📊 Large Movers", "touch": "🎯 Touch & Go"}
SRC_HREF = {"portal": "trigger_portal.html", "movers": "large_movers.html", "touch": "touch_go.html"}

# ── Pool the scanner candidates ──────────────────────────────────────────────
pool = {}
for f in sorted(glob.glob(str(WEB / "data" / "cand_*.json"))):
    for c in json.load(open(f, encoding="utf-8")):
        if c.get("source") not in SRC_LBL:      # only the STORM Book's defined scanner universe
            continue                            # (newer scanners e.g. hilo write cands but aren't pooled here)
        key = c["inst"]
        c.setdefault("srcs", []); c["srcs"] = [c["source"]]
        if key not in pool or (c.get("escore") or 0) > (pool[key].get("escore") or 0):
            keep = dict(c)
            if key in pool:                      # merge source list, keep richer edge
                keep["srcs"] = sorted(set(pool[key]["srcs"]) | set(c["srcs"]))
            pool[key] = keep
        else:
            pool[key]["srcs"] = sorted(set(pool[key]["srcs"]) | set(c["srcs"]))
cands = list(pool.values())
print(f"Pooled {sum(len(json.load(open(f,encoding='utf-8'))) for f in glob.glob(str(WEB/'data'/'cand_*.json')))} rows "
      f"-> {len(cands)} unique instruments")

# ── STORM outcome-potential score ────────────────────────────────────────────
def storm_score(c):
    base = c.get("escore") or 0.0
    k = len(c.get("srcs", [c["source"]]))
    confluence = 1.0 + 0.25 * (k - 1)                     # multiple scanners agree
    m5, m21 = c.get("m5"), c.get("m21")
    front = 1.10 if (m5 is not None and m21 is not None and np.sign(m5) == np.sign(m21) and m5 != 0) else 1.0
    return round(base * confluence * front, 3)

for c in cands:
    c["score"] = storm_score(c)
cands.sort(key=lambda c: -c["score"])

# select top 10 (already de-duped by instrument)
BOOK = cands[:10]
tot = sum(c["score"] for c in BOOK) or 1.0
for c in BOOK:
    c["wt"] = round(c["score"] / tot * 100, 1)

# ── Two-tranche entry basis: 50% at the prior close + 50% at today's open ────
#    (for a book built today, that is 50% at yesterday's close + 50% at today's
#     open; labelled with the actual bar dates so it stays correct as it re-ranks)
import yfinance as yf
import ibkr_yf  # noqa - IBKR-first daily bars behind yf.download (ibkr_yf.py; flag file IBKR_PRIMARY)

def _ticker(c):
    m = re.search(r"[?&]t=([^&]+)", c.get("href", "") or "")
    return m.group(1) if m else None

_bt = {c["inst"]: _ticker(c) for c in BOOK}
_ticks = sorted({t for t in _bt.values() if t})
_oh = None
if _ticks:
    try:
        _oh = yf.download(_ticks, period="8d", progress=False, auto_adjust=True)
    except Exception:
        _oh = None

def _fld(field, tk):
    if _oh is None: return None
    try:
        d = _oh[field]
        s = d[tk] if hasattr(d, "columns") else d
        s = s.dropna()
        return s if len(s) else None
    except Exception:
        return None

tt_dates = None
for c in BOOK:
    tk = _bt[c["inst"]]; c["twotr"] = False
    op, cl = _fld("Open", tk), _fld("Close", tk)
    if op is not None and cl is not None and len(op) >= 2 and len(cl) >= 2:
        c["tr1_px"] = float(cl.iloc[-2]); c["tr1_dt"] = cl.index[-2]     # prior close (7/7)
        c["tr2_px"] = float(op.iloc[-1]); c["tr2_dt"] = op.index[-1]     # today's open (7/8)
        c["entry"] = 0.5 * c["tr1_px"] + 0.5 * c["tr2_px"]; c["twotr"] = True
        tt_dates = (c["tr1_dt"], c["tr2_dt"])
    else:
        c["entry"] = c["px"]                                            # fallback: single fill at last price
n_twotr = sum(1 for c in BOOK if c["twotr"])
if tt_dates:
    print(f"Two-tranche entry: 50% @ {tt_dates[0].date()} close + 50% @ {tt_dates[1].date()} open  ({n_twotr}/{len(BOOK)})")

# ── Trade construction (entry, Take-It ladder, stop) ─────────────────────────
WEIGHTS = [20, 30, 30, 20]
def pf(v):
    return f"{v:,.2f}" if abs(v) >= 10 else f"{v:.3f}"
def mmdd(d):
    return f"{d.month}/{d.day}"
for c in BOOK:
    ds = 1 if c["trade"] == "long" else -1
    e = c["entry"]; anchor = max(abs(c.get("m21") or 0.0), 2.0)   # blended two-tranche entry; 21d edge floored at 2%
    devs = [round(anchor * m, 2) for m in (0.5, 1.0, 1.5, 2.0)]
    c["ds"] = ds; c["entry"] = e; c["devs"] = devs
    c["prof"] = [(w, e * (1 + ds * d / 100.0), d) for w, d in zip(WEIGHTS, devs)]
    c["loss"] = [(w, e * (1 - ds * d / 100.0), d) for w, d in zip(WEIGHTS, devs)]
    c["t1"] = e * (1 + ds * devs[0] / 100.0)
    c["t2"] = e * (1 + ds * devs[1] / 100.0)
    c["stop"] = e * (1 - ds * devs[3] / 100.0)             # hard stop = last mirror rung
    c["blended"] = round(sum(w * d for w, d in zip(WEIGHTS, devs)) / 100.0, 2)

# ── Portfolio aggregates ─────────────────────────────────────────────────────
n_long = sum(1 for c in BOOK if c["trade"] == "long"); n_short = len(BOOK) - n_long
w_edge = sum(c["wt"] / 100 * abs(c.get("m21") or 0) for c in BOOK)          # weighted expected 21d move
w_win = sum(c["wt"] / 100 * (c.get("w21") or 50) for c in BOOK)
net = sum((c["wt"] if c["trade"] == "long" else -c["wt"]) for c in BOOK)
cls_mix = {}
for c in BOOK: cls_mix[c["cls"]] = cls_mix.get(c["cls"], 0) + 1
asof = _fmt_date(pd.Timestamp.now())
print(f"STORM Book: 10 trades · {n_long}L/{n_short}S · wtd 21d edge {w_edge:+.1f}% · wtd win {w_win:.0f}% · net {net:+.0f}%")
for i, c in enumerate(BOOK, 1):
    print(f"  {i:2d}. {c['wt']:4.1f}%  {c['inst']:14s} {c['trade']:5s}  score {c['score']:.2f}  "
          f"m21 {c.get('m21')}  n{c.get('n')}  [{'+'.join(c['srcs'])}]")

# ── Export the ranked book (the STORM execution blotter in live_protocol reads this) ──
storm_out = []
for rank, c in enumerate(BOOK, 1):
    storm_out.append({
        "rank": rank, "inst": c["inst"], "ticker": _ticker(c) or c["inst"],
        "trade": c["trade"], "wt": round(c["wt"], 1), "score": round(c["score"], 2),
        "escore": round(c.get("escore") or 0.0, 2), "m21": c.get("m21"), "w21": c.get("w21"),
        "n": c.get("n"), "cls": c["cls"], "srcs": c.get("srcs", []),
        "entry": round(float(c["entry"]), 4), "px": round(float(c.get("px") or c["entry"]), 4),
        "t1": round(float(c["t1"]), 4), "t2": round(float(c["t2"]), 4),
        "stop": round(float(c["stop"]), 4), "devs": c["devs"],
    })
(WEB / "data").mkdir(exist_ok=True)
(WEB / "data" / "storm_book.json").write_text(
    json.dumps({"asof": asof, "provisional": bool(INTRADAY), "book": storm_out,
                "n_long": n_long, "n_short": n_short,
                "w_edge": round(float(w_edge), 2), "w_win": round(float(w_win), 1)}),
    encoding="utf-8")
print(f"Saved: {WEB / 'data' / 'storm_book.json'}  ({len(storm_out)} names)")

# concentration read
top_cls = max(cls_mix, key=cls_mix.get)
concentrated = (n_long == 10 or n_short == 10) or (cls_mix.get(top_cls, 0) >= 7)

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("PORTFOLIO", "STORM Book")
updated = _fmt_stamp()
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; scores &amp; entries as of {updated} &middot; the book re-ranks off the live (delayed) price; the close is authoritative</div>'
                   if INTRADAY else '')
_tt_hdr = (f"entered 50% at the {mmdd(tt_dates[0])} close + 50% at the {mmdd(tt_dates[1])} open · " if tt_dates else "")
_tt_intro = (f" (for this book, the {tt_dates[0].strftime('%-m/%-d/%y') if os.name!='nt' else tt_dates[0].strftime('%#m/%#d/%y')} close "
             f"and the {tt_dates[1].strftime('%-m/%-d/%y') if os.name!='nt' else tt_dates[1].strftime('%#m/%#d/%y')} open)"
             if tt_dates else "")
chrome_hdr = _aq_chrome_header("STORM Book — Weighted Top-10 Model Portfolio",
    f"Every Trading-Ideas signal, scored by outcome potential and conviction-weighted into a 10-name book · "
    f"{_tt_hdr}re-ranks each build · {n_long}L / {n_short}S · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Universe: the 3 live scanners (Trigger Portal · Large Movers · 65d Touch & Go) · "
    "STORM score = |21d median edge| × sample × win-conviction, ×confluence when multiple scanners agree · "
    "conviction-weighted to 100% · Take-It rungs sized off each name's own 21d edge · re-ranks every build · Not investment advice")

def sc(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    sc("Model book", "10 trades", "conviction-weighted", "navy"),
    sc("Direction", f"{n_long}L / {n_short}S", f"net {net:+.0f}% · gross 100%", "navy"),
    sc("Wtd 21d edge", f"{w_edge:+.1f}%", "expected move, trade direction", "navy"),
    sc("Wtd win rate", f"{w_win:.0f}%", "prior instances positive at 21d", "navy"),
    sc("Top weight", f"{BOOK[0]['wt']:.1f}%", f"{BOOK[0]['inst']}", "navy"),
])

# weight bar
segs = ""
for c in BOOK:
    col = "#1B7A43" if c["trade"] == "long" else "#B22222"
    segs += (f'<div class="wseg" style="width:{c["wt"]}%;background:{col}" title="{c["inst"]} {c["wt"]}%">'
             f'<span>{c["inst"]}</span></div>')
wbar = f'<div class="wbar">{segs}</div>'

def dcell(v):
    if v is None: return '<td>–</td>'
    return f'<td class="{ "up" if v>=0 else "dn" }">{v:+.1f}%</td>'
rows = ""
for i, c in enumerate(BOOK, 1):
    ds = c["ds"]; d0 = c["devs"][0]; d3 = c["devs"][3]; jid = i - 1
    tdir = ('<span class="lg">▲ Long</span>' if c["trade"] == "long" else '<span class="sh">▼ Short</span>')
    star = " ★" if len(c["srcs"]) > 1 else ""
    src = " · ".join(f'<a href="{SRC_HREF[s]}" onclick="event.stopPropagation()">{SRC_LBL[s].split(" ",1)[1]}</a>' for s in c["srcs"])
    clk = ' style="cursor:pointer"' if c.get("spag") else ''
    tt = (f'50% {mmdd(c["tr1_dt"])}c · 50% {mmdd(c["tr2_dt"])}o' if c.get("twotr") else 'single fill')
    rows += (
        f'<tr onclick="openDetail({jid})"{clk}><td class="rk">{i}</td>'
        f'<td class="wt">{c["wt"]:.1f}%</td>'
        f'<td class="lft"><b class="sym">{c["inst"]}</b> <span class="cls">{c["cls"]}</span>'
        f'{" <span class=chico>📈</span>" if c.get("spag") else ""}</td>'
        f'<td class="lft">{tdir}</td>'
        f'<td class="lft sig">{c["signal"]}<br><span class="src">{src}{star}</span></td>'
        f'<td>{c["n"]}</td>{dcell(c.get("m5"))}{dcell(c.get("m21"))}'
        f'<td>{(str(c.get("w21"))+"%") if c.get("w21") is not None else "–"}</td>'
        f'<td class="scr">{c["score"]:.2f}</td>'
        f'<td>{pf(c["entry"])}<br><span class="dv">{tt}</span></td>'
        f'<td class="up">{pf(c["t1"])}<br><span class="dv">+{d0:g}%</span></td>'
        f'<td class="dn">{pf(c["stop"])}<br><span class="dv">-{d3:g}%</span></td></tr>')

BOOK_MODAL = [{k: c.get(k) for k in ("inst", "signal", "trade", "n", "w21", "m5", "m21", "href", "spag")}
              for c in BOOK]
book_json = json.dumps(BOOK_MODAL, separators=(",", ":"))

# compact per-trade Take-It ladders
lad_cards = ""
for c in BOOK:
    prof = "".join(f'<div class="lr"><span>{w}%</span><b>{pf(lv)}</b><span class="up">+{d:g}%</span></div>' for w, lv, d in c["prof"])
    loss = "".join(f'<div class="lr"><span>{w}%</span><b>{pf(lv)}</b><span class="dn">-{d:g}%</span></div>' for w, lv, d in c["loss"])
    trline = (f'<div class="ltr">entry <b>{pf(c["entry"])}</b> = 50% @ {pf(c["tr1_px"])} ({mmdd(c["tr1_dt"])} close) '
              f'+ 50% @ {pf(c["tr2_px"])} ({mmdd(c["tr2_dt"])} open)</div>' if c.get("twotr")
              else f'<div class="ltr">entry <b>{pf(c["entry"])}</b> (single fill)</div>')
    lad_cards += (f'<div class="lcard"><div class="lch"><b>{c["inst"]}</b> · {c["wt"]:.1f}%'
                  f'<span class="lce">blended target +{c["blended"]:g}%</span></div>'
                  f'{trline}'
                  f'<div class="lcol"><div class="lh up">▲ Take</div>{prof}</div>'
                  f'<div class="lcol"><div class="lh dn">▼ Cut (mirror)</div>{loss}</div></div>')

conc_html = ""
if concentrated:
    conc_html = (f'<div class="warn"><b>⚠ Concentration.</b> This is a pure outcome-potential ranking, and in the current regime the '
                 f'highest-edge signals cluster — the book is <b>{n_long} long / {n_short} short</b> and heavy in <b>{top_cls.lower()}s</b> '
                 f'(momentum / semis / mega-cap tech). Treat it as a <b>directional momentum basket, not a diversified portfolio</b>: '
                 f'the names are correlated, so the real risk is larger than the per-name stops imply. Size the sleeve accordingly.</div>')

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — STORM Book</title>
<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:19px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}}
.wrap{{max-width:1240px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}}
.wbar{{display:flex;height:34px;border-radius:6px;overflow:hidden;border:1px solid #C8A97A;margin:4px 0 14px}}
.wseg{{display:flex;align-items:center;justify-content:center;color:#fff;font-size:9.5px;font-weight:800;overflow:hidden;border-right:1px solid rgba(255,255,255,.35)}}
.wseg span{{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;padding:0 2px}}
.warn{{font-size:12px;color:#7A3A12;line-height:1.55;background:#FBF0E2;border-left:4px solid #B8860B;border-radius:0 5px 5px 0;padding:10px 13px;margin-bottom:14px}}
table.b{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.b th{{background:#2C1A0A;color:#F5DEB3;padding:8px 7px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap;position:sticky;top:0}}
table.b th.lft{{text-align:left}}
table.b td{{padding:6px 7px;border-bottom:1px solid #F0E6D3;text-align:right;font-variant-numeric:tabular-nums;vertical-align:top}}
table.b td.lft{{text-align:left}} table.b tr:hover td{{background:#FBF6EC}}
.rk{{color:#8B6F47;font-weight:700}} .wt{{font-weight:800;color:{ACCENT}}}
.scr{{font-weight:800;color:{ACCENT}}} .cls{{font-size:9px;color:#8B6F47}}
table.b tr[onclick]:hover td{{background:#F2EEE0}} .sym{{color:#0052CC}} .chico{{font-size:10px;opacity:.7}}
.sig{{font-size:10.5px;color:#5C4A38}} .src{{font-size:9.5px;color:#8B6F47}}
.lg{{color:#1B7A43;font-weight:800}} .sh{{color:#B22222;font-weight:800}}
.up{{color:#1B7A43}} .dn{{color:#B22222}} .dv{{font-size:9px;color:#8B6F47}}
.sech{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin:18px 2px 10px}}
.lgrid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(232px,1fr));gap:10px}}
.lcard{{background:#fff;border:1px solid #E8D5B0;border-radius:7px;padding:9px 12px}}
.lch{{font-size:12px;color:#2C1A0A;margin-bottom:6px;display:flex;flex-wrap:wrap;gap:6px;align-items:baseline}}
.lce{{font-size:9.5px;color:#8B6F47;margin-left:auto}}
.ltr{{font-size:10px;color:#5C4A38;margin:-2px 0 7px;line-height:1.4;padding-bottom:6px;border-bottom:1px solid #F0E6D3}}
.lcol{{display:inline-block;width:48%;vertical-align:top}} .lcol+.lcol{{margin-left:3%}}
.lh{{font-size:9px;font-weight:800;text-transform:uppercase;letter-spacing:.4px;margin-bottom:3px}}
.lh.up{{color:#1B7A43}} .lh.dn{{color:#B22222}}
.lr{{display:grid;grid-template-columns:30px 1fr auto;gap:5px;font-size:10.5px;font-variant-numeric:tabular-nums;padding:1.5px 0}}
.lr span:first-child{{color:#8B6F47;font-weight:700}}
.note{{font-size:11px;color:#8B6F47;margin-top:12px;line-height:1.6}}
</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">Every current signal across the three Trading-Ideas scanners — <b>Trigger Portal</b>, <b>Large Movers</b> and
  <b>65-Day Touch &amp; Go</b> — scored by <b>STORM outcome potential</b> (the size of its own historical 21-day edge × sample × win-conviction,
  boosted when more than one scanner flags the same name), de-duped to one line per instrument, and the <b>best 10 conviction-weighted</b>
  into a model book (bigger edge → bigger weight, summing to 100%). Each name carries a <b>Take-It scaled exit</b> sized off its own edge.
  The book <b>re-ranks every build</b>, so it always reflects the live signal set. Each position is <b>scaled in over two tranches
  &mdash; 50% at the prior session's close and 50% at today's open</b>{_tt_intro}; the <b>Entry</b> column shows the blended basis, and
  targets/stops/ladders are measured from it. <b>Click any row 📈</b> for the forward-return paths of that trade against every prior
  instance of its signal, plus a table of those events.</div>
  {wbar}
  {conc_html}
  <div style="overflow-x:auto"><table class="b"><thead><tr>
    <th>#</th><th>Wt</th><th class="lft">Instrument</th><th class="lft">Trade</th><th class="lft">Signal · source</th>
    <th>n</th><th>5d</th><th>21d</th><th>Win</th><th>Score</th><th>Entry</th><th>T1</th><th>Stop</th>
  </tr></thead><tbody>{rows}</tbody></table></div>
  <div class="note"><b>Score</b> = |21-day median forward return| × min(n,50)/50 × win-conviction, ×1.25 per extra scanner in agreement (★),
  ×1.1 when the 5-day edge confirms the 21-day. <b>Weight</b> = score ÷ total, so the book is conviction-weighted. <b>T1</b> is the first
  take (½ of the historical 21-day edge); <b>Stop</b> is the mirror at 2× that edge. Small n = anecdote — the score already discounts it, but read the linked research before acting.</div>

  <div class="sech">Take-It scaled-exit ladders · enter 100% · scale 20 / 30 / 30 / 20 · mirror the loss-taker</div>
  <div class="lgrid">{lad_cards}</div>
  <div class="note">Each ladder is sized off that name's own 21-day edge: profit rungs at 0.5× / 1.0× / 1.5× / 2.0× the historical median,
  the loss-taker mirroring the same distances on the downside with the 2.0× rung as the hard stop. Levels recompute from the live entry each build.</div>
</div>
<div id="modal" style="display:none;position:fixed;inset:0;background:rgba(44,26,10,.45);z-index:2000;align-items:center;justify-content:center;padding:16px" onclick="if(event.target===this)closeDetail()">
  <div style="background:#fff;border-radius:8px;max-width:940px;width:100%;max-height:92vh;overflow:auto;box-shadow:0 14px 44px rgba(0,0,0,.32)">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:12px 16px;border-bottom:1px solid #E8D5B0;position:sticky;top:0;background:#F0E6D3;z-index:1">
      <div id="mtitle" style="font-size:13px;font-weight:700;color:#2C1A0A"></div>
      <button onclick="closeDetail()" style="border:none;background:none;font-size:22px;line-height:1;cursor:pointer;color:#7A5F45">&times;</button>
    </div>
    <div id="mstats" style="padding:11px 16px 2px;font-size:12.5px;color:#3C2A1A"></div>
    <div id="mchart" style="height:360px;padding:2px 8px"></div>
    <div style="padding:8px 16px 3px;font-size:11px;font-weight:700;color:#7A5F45;text-transform:uppercase;letter-spacing:.5px">Prior instances of this signal, by date (most recent first)</div>
    <div id="mtable" style="padding:0 16px 10px;overflow-x:auto"></div>
    <div style="padding:8px 16px 16px;border-top:1px solid #F0E6D3"><a id="mlink" style="color:#0052CC;font-weight:600" href="#">Open in the full research tool &rsaquo;</a></div>
  </div>
</div>
<script>
const BOOK={book_json};
function c(v){{return v==null?'#6B778C':(v>0?'#00875A':'#C0392B');}}
function pf(v){{return v==null?'—':(v>0?'+':'')+v.toFixed(2)+'%';}}
function closeDetail(){{document.getElementById('modal').style.display='none';Plotly.purge('mchart');}}
function openDetail(id){{
  const r=BOOK[id], sp=r&&r.spag;
  if(!sp){{if(r&&r.href)location.href=r.href;return;}}
  const dirtxt=r.trade==='long'?'▲ Long':(r.trade==='short'?'▼ Short':'—');
  document.getElementById('mtitle').innerHTML='<b>'+r.inst+'</b> &mdash; '+r.signal+' &middot; forward returns from '+sp.n+' prior instances';
  const md=sp.med[sp.med.length-1], md10=sp.med[10], md5=sp.med[5];
  const lv=sp.live||[], lday=lv.length-1, lret=lv.length?lv[lv.length-1]:null;
  let livetxt='';
  if(lv.length>1){{const mAt=sp.med[lday];livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">'+pf(lret)+' at session '+lday+'</b>'+(mAt!=null?' (median '+pf(mAt)+' by now)':'');}}
  else if(lv.length===1){{livetxt=' <b>&middot; Live:</b> <b style="color:#B8860B">signalled '+(sp.live_date||'today')+'</b> — path builds from here.';}}
  document.getElementById('mstats').innerHTML='Median forward return &mdash; <b>5d</b> '+pf(md5)+' &middot; <b>10d</b> '+pf(md10)+' &middot; <b>21d</b> <b style="color:'+c(md)+'">'+pf(md)+'</b>. Trade from edge: <b style="color:'+c(r.trade==='short'?-1:1)+'">'+dirtxt+'</b>'+(r.w21==null?'':' ('+r.w21+'% of instances positive at 21d)')+'.'+livetxt;
  const xs=sp.med.map((_,i)=>i), tr=[];
  sp.strands.forEach(s=>{{const u=s[s.length-1]>=0;tr.push({{x:xs.slice(0,s.length),y:s,type:'scatter',mode:'lines',line:{{color:u?'rgba(0,135,90,0.16)':'rgba(192,57,43,0.16)',width:0.9}},hoverinfo:'skip',showlegend:false}});}});
  tr.push({{x:xs.concat(xs.slice().reverse()),y:sp.p75.concat(sp.p25.slice().reverse()),type:'scatter',fill:'toself',fillcolor:'rgba(101,84,192,0.08)',line:{{width:0}},hoverinfo:'skip',showlegend:false}});
  tr.push({{x:xs,y:sp.med,type:'scatter',mode:'lines',name:'Median',line:{{color:'{ACCENT}',width:2.6,dash:'dash'}},hovertemplate:'session %{{x}}: median %{{y}}%<extra></extra>',showlegend:false}});
  if(lv.length){{tr.push({{x:lv.map((_,i)=>i),y:lv,type:'scatter',mode:'lines+markers',name:'This occurrence (live)',line:{{color:'#B8860B',width:3.5}},marker:{{size:6,color:'#B8860B'}},hovertemplate:'live · session %{{x}} · %{{y}}%<extra></extra>',showlegend:false}});}}
  Plotly.newPlot('mchart',tr,{{height:360,margin:{{l:50,r:20,t:30,b:38}},paper_bgcolor:'#FFFFFF',plot_bgcolor:'#FAFAF5',font:{{color:'#2C1A0A'}},
    title:{{text:'Gold = this occurrence through today\\'s close · dashed = median of prior instances · band = 25-75%',font:{{size:11.5}}}},
    xaxis:{{title:'Sessions forward',gridcolor:'#E8D5B0',range:[0,21],zeroline:false}},
    yaxis:{{title:'Return (%)',ticksuffix:'%',gridcolor:'#E8D5B0',zerolinecolor:'#D4B896'}},
    shapes:[{{type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:0,y1:0,line:{{color:'#CCBBAA',width:1}}}}]}},{{displayModeBar:false,responsive:true}});
  let th='<table style="width:100%;border-collapse:collapse;font-size:11.5px"><thead><tr style="background:#2C1A0A;color:#F5DEB3"><th style="text-align:left;padding:5px 8px">Date</th><th style="text-align:right;padding:5px 8px">+5d</th><th style="text-align:right;padding:5px 8px">+10d</th><th style="text-align:right;padding:5px 8px">+21d</th></tr></thead><tbody>';
  sp.inst.forEach(row=>{{th+='<tr><td style="padding:4px 8px;border-bottom:1px solid #F0E6D3">'+row.d+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+c(row.f5)+'">'+pf(row.f5)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;color:'+c(row.f10)+'">'+pf(row.f10)+'</td>'+
    '<td style="text-align:right;padding:4px 8px;border-bottom:1px solid #F0E6D3;font-weight:700;color:'+c(row.f21)+'">'+pf(row.f21)+'</td></tr>';}});
  document.getElementById('mtable').innerHTML=th+'</tbody></table>';
  document.getElementById('mlink').href=r.href||'#';
  document.getElementById('modal').style.display='flex';
}}
document.addEventListener('keydown',e=>{{if(e.key==='Escape')closeDetail();}});
</script>
{chrome_ftr}
</body></html>"""

out = WEB / "storm_book.html"
out.write_text(html, encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)")
