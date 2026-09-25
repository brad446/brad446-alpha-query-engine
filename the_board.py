"""
The Board — Extremes Command
============================
One landing page that UNIONS every extreme reading the scanners emit
(cand_*.json: Trigger Portal · Large Movers · High/Low Breaks · 65d Touch),
de-dupes to one line per instrument (rewarding multi-scanner confluence),
scores each by STORM outcome-potential, classifies it against the TEF thesis
(fade behavioral exhaustion), and buckets the result:

  BUCKET 1 · ACT     high-conviction, thesis-cleared (or momentum the study earns)
  BUCKET 2 · WATCH   promising but lower conviction / thinner sample
  BUCKET 3 · PARKED  momentum with NO supporting forward edge (fails the gate)

The Soybean rule: momentum/trend signals are admitted to Bucket 1 ONLY when their
own forward study clears the bar (win-rate >= 60% and n >= 8 in the trade's
direction). Reversion/exhaustion setups pass on the thesis by default.

Consumes web/data/cand_*.json.  Output: web/the_board.html
"""
import sys, os, re, json, glob
from pathlib import Path
import numpy as np

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp)
WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"

SRC_LBL = {"portal": "⚡ Trigger Portal", "movers": "📊 Large Movers",
           "touch": "🎯 65d Touch", "hilo": "🚀 High/Low Breaks",
           "outrev": "🔀 Outside Reversal", "soybean": "🌾 Soybean STORM"}
SRC_HREF = {"portal": "trigger_portal.html", "movers": "large_movers.html",
            "touch": "touch_go.html", "hilo": "high_low_breaks.html",
            "outrev": "outside_reversal.html", "soybean": "soybean_storm.html"}

# ── Pool every candidate, de-dupe by instrument (confluence-aware) ────────────
pool = {}
raw_n = 0
for f in sorted(glob.glob(str(WEB / "data" / "cand_*.json"))):
    try:
        rows = json.load(open(f, encoding="utf-8"))
    except Exception:
        continue
    for c in rows:
        if not c.get("inst") or c.get("trade") not in ("long", "short"):
            continue
        raw_n += 1
        k = c["inst"]
        c = dict(c); c["srcs"] = {c.get("source")}
        c["signals"] = [c.get("signal")] if c.get("signal") else []
        if k not in pool:
            pool[k] = c
        else:
            keep = pool[k]
            keep["srcs"] |= c["srcs"]
            for s in c["signals"]:
                if s and s not in keep["signals"]:
                    keep["signals"].append(s)
            keep["fresh"] = keep.get("fresh") or c.get("fresh")
            if (c.get("escore") or 0) > (keep.get("escore") or 0):   # keep the strongest read's stats
                for fld in ("escore", "m21", "w21", "m5", "w5", "n", "px", "href", "cls", "trade", "signal"):
                    keep[fld] = c.get(fld, keep.get(fld))
cands = list(pool.values())
print(f"Pooled {raw_n} readings -> {len(cands)} unique instruments")

# ── STORM score (edge × confluence × front) ──────────────────────────────────
def storm_score(c):
    base = c.get("escore") or 0.0
    k = len(c.get("srcs", set())) or 1
    confluence = 1.0 + 0.25 * (k - 1)
    m5, m21 = c.get("m5"), c.get("m21")
    front = 1.10 if (m5 is not None and m21 is not None and np.sign(m5) == np.sign(m21) and m5 != 0) else 1.0
    return round(base * confluence * front, 3), k, confluence, front

# ── TEF thesis classification (fade = on-mandate; momentum = edge-gated) ──────
def ext_sign(sig):
    s = (sig or "").lower()
    if "high" in s or "top" in s: return 1
    if "low" in s or "bottom" in s: return -1
    m = re.search(r"([+\-])\s*\d", sig or "")
    return (1 if m.group(1) == "+" else -1) if m else 0

MOM_KW = ("cross", "high", "thrust", "breakout", "momentum")   # ride-the-trend families
def is_momentum(c):
    sigs = " ".join(c.get("signals") or []).lower()
    fam_mom = any(k in sigs for k in MOM_KW)
    td = 1 if c["trade"] == "long" else -1
    ride = any(ext_sign(s) != 0 and ext_sign(s) == td for s in (c.get("signals") or []))
    return fam_mom or ride

def edge_ok(c):
    # the Soybean gate — a signal earns its seat if its forward study clears the bar
    # at EITHER horizon (5d OR 21d): front-loaded edges (soybean 10d) count too.
    n = c.get("n") or 0
    if n < 8: return False
    td = 1 if c["trade"] == "long" else -1
    def clears(m, w): return (m is not None and w is not None and m * td > 0 and w >= 60)
    return clears(c.get("m21"), c.get("w21")) or clears(c.get("m5"), c.get("w5"))

def tef_layer(c):
    if is_momentum(c): return ("mom", "⚡ Momentum")
    return ("fade", "◆ Fade" + (" · pair" if c.get("cls") == "Ratio" else ""))

for c in cands:
    c["score"], c["k"], c["conf"], c["front"] = storm_score(c)
    c["mom"] = is_momentum(c)
    c["edge_ok"] = edge_ok(c)
    c["mand"], c["mand_lbl"] = tef_layer(c)

# ── Bucketing ────────────────────────────────────────────────────────────────
eligible = [c for c in cands if (not c["mom"]) or c["edge_ok"]]
parked   = [c for c in cands if c["mom"] and not c["edge_ok"]]
ACT_PCTILE = 75            # Bucket-1 cut (tunable): top quartile of eligible STORM scores
P_ACT = np.percentile([c["score"] for c in eligible], ACT_PCTILE) if eligible else 0.0

def bucket(c):
    if c["mom"] and not c["edge_ok"]:
        return 3
    if c["score"] >= P_ACT and (c.get("n") or 0) >= 8:
        return 1
    return 2

for c in cands:
    c["bucket"] = bucket(c)
b1 = sorted([c for c in cands if c["bucket"] == 1], key=lambda c: -c["score"])
b2 = sorted([c for c in cands if c["bucket"] == 2], key=lambda c: -c["score"])
b3 = sorted([c for c in cands if c["bucket"] == 3], key=lambda c: -c["score"])
print(f"Bucket 1 ACT {len(b1)} · Bucket 2 WATCH {len(b2)} · Bucket 3 PARKED {len(b3)}  (P75 score {P_ACT:.2f})")
# machine-readable dump of the ranked board (for trade-selection passes)
_flds = ("inst", "score", "escore", "m21", "w21", "m5", "w5", "n", "px", "cls", "trade", "signal")
def _row(c):
    r = {k: c.get(k) for k in _flds}; r["signals"] = c.get("signals"); r["srcs"] = sorted(c.get("srcs") or []); return r
_dump = {"act": [_row(c) for c in b1], "watch": [_row(c) for c in b2]}
json.dump(_dump, open(str(WEB / "data" / "board_ranked.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)

# ── Research Watch (qualitative studies — NOT scanner-scored) ─────────────────
# Fed by ingest_study.py -> web/data/watch_studies.json. These carry a human's
# judgement and often AI-generated stats, so they are kept visibly separate from
# the STORM-scored quant buckets rather than laundered in with a fake escore.
def _load_watches():
    p = WEB / "data" / "watch_studies.json"
    if not p.exists():
        return []
    try:
        d = json.load(open(p, encoding="utf-8"))
        return d.get("watches", []) if isinstance(d, dict) else []
    except Exception:
        return []

WATCHES = _load_watches()

def _state_chip(st):
    st = (st or "WAIT").upper()
    col = {"WAIT": ("#B26A00", "#F6ECD8"), "ARMED": ("#0052CC", "#E4EEFB"),
           "TRIGGERED": ("#1B7A43", "#E4F2E9")}.get(st, ("#8B6F47", "#F0E6D3"))
    return f'<span class="wstate" style="color:{col[0]};background:{col[1]}">{st}</span>'

def _wrow(label, val):
    if not val:
        return ""
    return f'<div class="wr"><span class="wl">{label}</span><span class="wv">{val}</span></div>'

def watch_card(w):
    import html as _h
    e = _h.escape
    proxies = f' <span class="wprx">via {e(w["proxies"])}</span>' if w.get("proxies") else ""
    note = (f'<div class="wnote">⚠ {e(w["source_note"])}</div>' if w.get("source_note") else "")
    study = (f'<a class="wpdf" href="{e(w["study"])}" target="_blank">📄 open study ↗</a>'
             if w.get("study") else "")
    base = (f'<a class="wpdf" href="{e(w["study_page"])}">📊 base rate ↗</a>'
            if w.get("study_page") else "")
    return (
        f'<div class="wcard">'
        f'  <div class="whd"><div class="wtitle">{e(w.get("inst",""))}{proxies}</div>'
        f'    <div class="wtags">{_state_chip(w.get("state"))}'
        f'      <span class="wbias">{e(w.get("bias",""))}</span></div></div>'
        f'  <div class="wthesis">{e(w.get("thesis",""))}</div>'
        f'  <div class="wgrid">'
        f'    {_wrow("Entry", e(w.get("entry","")))}'
        f'    {_wrow("Invalidate", e(w.get("invalidate","")))}'
        f'    {_wrow("Confirm", e(w.get("confirm","")))}'
        f'    {_wrow("Size", e(w.get("size","")))}'
        f'    {_wrow("Horizon", e(w.get("horizon","")))}'
        f'    {_wrow("Hedge", e(w.get("hedge","")))}'
        f'  </div>'
        f'  {note}'
        f'  <div class="wfoot">{study}{base}<span class="wsince">watch since {e(w.get("since",""))} · '
        f'promote via <code>promote.py</code> when triggered</span></div>'
        f'</div>')

if WATCHES:
    _cards = "".join(watch_card(w) for w in WATCHES)
    watch_html = (
        '<div class="bkt bw"><span class="bn">◆ Research Watch</span>'
        '<span class="bd2">conditional setups drawn from your studies — human judgement, '
        'NOT scanner-scored · a watch is not a position until its trigger fires</span></div>'
        f'<div class="wwrap">{_cards}</div>')
else:
    watch_html = ""
print(f"Research Watch: {len(WATCHES)} study watch(es)")

# ── Render ───────────────────────────────────────────────────────────────────
updated = _fmt_stamp()
nav = _build_research_nav_html("PORTFOLIO", "The Board")
hdr = _aq_chrome_header("The Board — Extremes Command",
    f"Every extreme reading, unified · Trigger Portal · Large Movers · High/Low Breaks · 65d Touch · Outside Reversals · Soybean STORM · "
    f"de-duped by instrument, scored by STORM, gated by the TEF thesis, bucketed · {len(cands)} names · Updated {updated}")
ftr = _aq_chrome_footer("STORM score = |21d edge| × sample × win-conviction, × confluence when multiple scanners agree · "
    "Fade = on-thesis by default · Momentum admitted to Bucket 1 only when its own study clears win ≥60% & n ≥8 (the Soybean rule) · "
    "Read-only synthesis of the live scanners · Not investment advice")

def _cc(x):
    return "#1B7A43" if (x or 0) >= 0 else "#B22222"

def pf(v):
    if v is None: return "—"
    return f"{v:,.2f}" if abs(v) >= 10 else f"{v:.3f}"

def row_html(c, rk):
    td = c["trade"]
    dc = "#1B7A43" if td == "long" else "#B22222"
    dlab = "▲ Long" if td == "long" else "▼ Short"
    srcs = "".join(f'<a class="srcpill" href="{SRC_HREF.get(s,"#")}" title="{SRC_LBL.get(s,s)}">{SRC_LBL.get(s,s).split(" ")[0]}</a>' for s in sorted(c["srcs"]) if s)
    conf = f'<span class="conf">×{c["k"]}</span>' if c["k"] > 1 else ""
    fresh = '<span class="fresh">🆕</span>' if c.get("fresh") else ""
    sig = (c.get("signals") or ["—"])[0]
    more = f' <span class="more">+{len(c["signals"])-1}</span>' if len(c.get("signals") or []) > 1 else ""
    if c["mom"]:
        if c["edge_ok"]:
            mtxt = "✓ edge"
        else:
            nn = c.get("n") or 0
            mtxt = f"thin n{nn}" if nn < 8 else "✗ no edge"
        mchip = f'<span class="mchip {"ok" if c["edge_ok"] else "no"}">⚡ Mom {mtxt}</span>'
    else:
        mchip = f'<span class="mchip fade">{c["mand_lbl"]}</span>'
    href = c.get("href") or "#"
    w21 = c.get("w21"); n = c.get("n")
    edge = f'{c["m21"]:+.1f}%' if c.get("m21") is not None else "—"
    return (
        f'<tr>'
        f'<td class="rk">{rk}</td>'
        f'<td class="inst"><a href="{href}">{c["inst"]}</a>{fresh}</td>'
        f'<td class="cls">{c.get("cls","")}</td>'
        f'<td class="sig">{sig}{more}</td>'
        f'<td style="color:{dc};font-weight:800">{dlab}</td>'
        f'<td class="scr">{c["score"]:.2f}</td>'
        f'<td style="color:{_cc(c.get("m21"))};font-weight:700">{edge}</td>'
        f'<td>{("" if w21 is None else str(int(w21))+"%")}</td>'
        f'<td>{("" if n is None else n)}</td>'
        f'<td>{mchip}</td>'
        f'<td class="src">{srcs}{conf}</td>'
        f'</tr>')

def table(rows, empty):
    if not rows:
        return f'<div class="empty">{empty}</div>'
    body = "".join(row_html(c, i) for i, c in enumerate(rows, 1))
    return (
        '<div style="overflow-x:auto"><table class="bd"><thead><tr>'
        '<th>#</th><th class="lft">Instrument</th><th class="lft">Class</th><th class="lft">Signal</th>'
        '<th class="lft">Dir</th><th>STORM</th><th>21d</th><th>Win</th><th>n</th>'
        '<th class="lft">Thesis</th><th class="lft">Scanners</th>'
        f'</tr></thead><tbody>{body}</tbody></table></div>')

n_long = sum(1 for c in cands if c["trade"] == "long")
n_short = len(cands) - n_long
stat = lambda lbl, val, sub: f'<div class="ecell"><div class="eh">{lbl}</div><div class="ev">{val}</div><div class="es">{sub}</div></div>'
stats = (
    stat("Names", str(len(cands)), f"{n_long}L / {n_short}S") +
    stat("◎ Bucket 1 · Act", str(len(b1)), "thesis-cleared") +
    stat("Bucket 2 · Watch", str(len(b2)), "lower conviction") +
    stat("Bucket 3 · Parked", str(len(b3)), "momentum, no edge") +
    stat("Confluence", str(sum(1 for c in cands if c["k"] > 1)), "multi-scanner names"))

# ── Best-Odds view: the same graded field, re-ranked by pure 21-day WIN% (reliable sample) ──
odds = sorted([c for c in cands if c.get("w21") is not None and (c.get("n") or 0) >= 20],
              key=lambda c: (-(c.get("w21") or 0), -(c.get("m21") or 0)))[:18]
odds_html = table(odds, "No graded candidates with a 20+ sample this build.")

html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — The Board</title><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}} a:hover{{text-decoration:underline}}
.wrap{{max-width:1240px;margin:0 auto;padding:16px}}
.thesis{{background:#2C1A0A;color:#F5DEB3;border-radius:10px;padding:14px 18px;margin-bottom:14px}}
.thesis b{{color:#fff}} .thesis .t1{{font-size:14px;font-weight:800;margin-bottom:4px}} .thesis .t2{{font-size:12px;line-height:1.55;color:#E8D5B0}}
.egrid{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-radius:8px;overflow:hidden;margin-bottom:14px}}
.ecell{{flex:1;min-width:120px;background:#fff;padding:10px 8px;text-align:center}}
.eh{{font-size:9.5px;color:#8B6F47;text-transform:uppercase;letter-spacing:.4px}}
.ev{{font-size:19px;font-weight:800;font-variant-numeric:tabular-nums;margin-top:2px;color:#2C1A0A}}
.es{{font-size:9.5px;color:#8B6F47;margin-top:1px}}
.bkt{{margin:18px 0 8px;display:flex;align-items:baseline;gap:10px}}
.bkt .bn{{font-size:15px;font-weight:800}} .bkt .bd2{{font-size:11.5px;color:#8B6F47}}
.b1 .bn{{color:#1B7A43}} .b2 .bn{{color:#B26A00}} .b3 .bn{{color:#8B6F47}} .bo .bn{{color:#B8860B}}
table.bd{{width:100%;border-collapse:collapse;font-size:12px;background:#fff;border:1px solid #E8D5B0;border-radius:8px;overflow:hidden}}
table.bd th{{background:#2C1A0A;color:#F5DEB3;padding:7px 8px;font-size:9.5px;font-weight:700;text-align:right;white-space:nowrap}}
table.bd th.lft{{text-align:left}}
table.bd td{{padding:5px 8px;border-bottom:1px solid #F3ECDD;text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
table.bd td.lft{{text-align:left}}
table.bd tr:hover td{{background:#FBF6EC}}
.rk{{color:#8B6F47;font-weight:700}} .inst{{text-align:left;font-weight:800}} .inst a{{color:#2C1A0A}}
.cls{{text-align:left;font-size:10px;color:#8B6F47}} .sig{{text-align:left;font-size:11px;color:#5C4A38}}
.scr{{font-weight:800;color:{ACCENT}}} .src{{text-align:left}}
.srcpill{{display:inline-block;font-size:11px;margin-right:2px}} .conf{{font-size:10px;font-weight:800;color:{ACCENT};margin-left:2px}}
.more{{font-size:9px;font-weight:800;color:#8B6F47;background:#F0E6D3;border-radius:7px;padding:1px 5px}}
.fresh{{margin-left:3px}}
.mchip{{font-size:9.5px;font-weight:800;padding:2px 7px;border-radius:9px;white-space:nowrap}}
.mchip.fade{{background:#EDEAF8;color:#5B46B8}} .mchip.ok{{background:#E4F2E9;color:#1B7A43}} .mchip.no{{background:#F0E6D3;color:#8B6F47}}
.empty{{background:#fff;border:1px dashed #C8A97A;border-radius:8px;padding:14px;color:#8B6F47;font-size:12px;text-align:center}}
.legend{{font-size:11px;color:#8B6F47;line-height:1.6;margin-top:14px}}
.legend b{{color:#2C1A0A}}
.bw .bn{{color:#5B46B8}}
.wwrap{{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:12px}}
.wcard{{background:#fff;border:1px solid #E8D5B0;border-left:4px solid #6554C0;border-radius:10px;padding:13px 15px}}
.whd{{display:flex;justify-content:space-between;align-items:flex-start;gap:8px;flex-wrap:wrap}}
.wtitle{{font-size:15px;font-weight:800;color:#2C1A0A}}
.wprx{{font-size:10.5px;font-weight:600;color:#8B6F47}}
.wtags{{display:flex;align-items:center;gap:6px;flex-wrap:wrap}}
.wstate{{font-size:9.5px;font-weight:800;padding:2px 8px;border-radius:9px;letter-spacing:.4px}}
.wbias{{font-size:10.5px;font-weight:800;color:#5B46B8}}
.wthesis{{font-size:11.5px;color:#5C4A38;line-height:1.5;margin:8px 0 10px}}
.wgrid{{display:flex;flex-direction:column;gap:5px}}
.wr{{display:flex;gap:8px;font-size:11.5px;line-height:1.45}}
.wl{{flex:0 0 74px;font-size:9.5px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.4px;padding-top:1px}}
.wv{{flex:1;color:#2C1A0A}}
.wnote{{font-size:10.5px;color:#8A5A00;background:#FBF1DC;border-radius:6px;padding:6px 9px;margin-top:9px;line-height:1.45}}
.wfoot{{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-top:10px;padding-top:9px;border-top:1px solid #F0E6D3}}
.wpdf{{font-size:11px;font-weight:800;color:#6554C0}}
.wsince{{font-size:9.5px;color:#A89478;margin-left:auto}}
</style></head><body>
{hdr}
{nav}
<div class="wrap">
  <div class="thesis">
    <div class="t1">◆ The thesis — fade behavioral exhaustion</div>
    <div class="t2">Enter at the point of maximum stress reversal: <b>probability-first</b>, <b>exit-before-entry</b>, <b>sized by edge</b>.
    Every extreme below is scored by STORM and gated by this thesis. <b>Fade/reversion setups pass by default.</b>
    <b>Momentum must earn its seat</b> — a trend signal reaches <b>Bucket 1</b> only when its own forward study clears <b>win ≥ 60% and n ≥ 8</b> in the trade's direction (the <b>Soybean rule</b>); otherwise it is parked.
    <a href="thesis.html" style="color:#D9A64E;font-weight:700;text-decoration:none">Read the first principles ›</a></div>
  </div>
  <div class="egrid">{stats}</div>
  <div class="bkt bo"><span class="bn">◆ Best Odds · by strike rate</span><span class="bd2">the same graded field re-sorted by 21-day <b>WIN%</b> (n ≥ 20) — highest historical odds first, regardless of STORM score. Note: raw odds favour low-move index ETFs; weigh Win% against the 21d edge.</span></div>
  {odds_html}

  {watch_html}
  <div class="bkt b1"><span class="bn">◎ Bucket 1 · ACT</span><span class="bd2">high-conviction, thesis-cleared — STORM ≥ 60th-pctile &amp; n ≥ 8 (fades on-thesis; momentum edge-gated)</span></div>
  {table(b1, "No names cleared into Bucket 1 this build.")}

  <div class="bkt b2"><span class="bn">Bucket 2 · WATCH</span><span class="bd2">eligible but lower conviction / thinner sample / near-trigger</span></div>
  {table(b2, "Nothing on watch.")}

  <div class="bkt b3"><span class="bn">Bucket 3 · PARKED</span><span class="bd2">momentum / trend signals with no supporting forward edge — failed the Soybean gate</span></div>
  {table(b3, "No parked momentum this build.")}

  <div class="legend">
    <b>How to read it.</b> <b>STORM</b> = |21d median edge| × sample × win-conviction, boosted ×confluence when several scanners flag the same name (the <b>×N</b> tag) and ×1.1 when the 5-day edge confirms the 21-day.
    <b>Dir</b> is taken from the edge (sign of the 21-day median), not the naive bias. The <b>Thesis</b> chip: <b>◆ Fade</b> = on-mandate reversion; <b>⚡ Mom ✓ edge</b> = momentum the study earns; <b>⚡ Mom ✗ no edge</b> = parked.
    Click any instrument or scanner to open the underlying research. <b>Momentum is edge-gated at either horizon</b> — a front-loaded edge (e.g. Soybeans' 10-day thrust) earns a seat via the 5-day study even if the 21-day has faded. New Highs/Lows joins next (it needs per-name forward-edge computation).
  </div>
</div>
{ftr}
</body></html>"""
(WEB / "the_board.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB / 'the_board.html'}  ({len(html):,} bytes)")
