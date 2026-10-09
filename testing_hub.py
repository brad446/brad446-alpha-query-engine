"""
testing_hub.py — the TESTING hub: every forward-probability testing bucket on one bench, plus the
confluence grid across them (where buckets agree, where they conflict, what's already on the book).
=====================================================================================================
Brad (2026-09-17): "a tab that is essentially a testing bucket which shows the various (Daily Testing,
Commodity daily, Weekly, Ensemble and future testing buckets) as its own tab in research."
NOT another ranking — STORM 50 and the Ensemble already rank. The hub's job is to show where the
buckets agree and disagree. Reads each bucket's nightly JSON export; runs last in run_daily.bat
(before patch_nav) so it is never staler than its sources. Output: web/testing.html.
"""
import json, os, sys, re
from datetime import datetime, date
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
WEB = Path(__file__).parent / "web"; D = WEB / "data"
from regime_blend import regime_for, THEMES          # Regime Protocol: theme chips, the regime strip, the grid filter
try:
    from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
except Exception:
    _build_research_nav_html = lambda *a, **k: ""; _aq_chrome_header = lambda *a, **k: ""; _aq_chrome_footer = lambda *a, **k: ""; _fmt_stamp = lambda: datetime.now().strftime("%b %d, %Y")

def load(name, dflt=None):
    p = D / name
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return dflt
def mtime(name):
    p = D / name
    return datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M") if p.exists() else ""
def d_(trade):
    t = str(trade or "long").lower()
    return "short" if t.startswith(("short", "sell", "fade")) else "long"

# ── buckets: each → list of normalized ideas {sym, dir, win, base, med, n, lead, dur} ────────────────
BUCKETS = []   # (key, title, blurb, href, file, asof, ideas)
def add(key, title, blurb, href, file, asof, ideas):
    BUCKETS.append({"key": key, "title": title, "blurb": blurb, "href": href, "file": file, "asof": asof or mtime(file), "ideas": ideas})

def dt_rows(rows):
    return [{"sym": r.get("t"), "dir": d_(r.get("dir")), "win": r.get("favw"), "base": r.get("base_favw"), "med": r.get("favm"), "n": r.get("n"),
             "lead": str(r.get("lead") or "").replace("?", "").strip(), "dur": r.get("dur") or (f"~{r.get('h')}d" if r.get("h") else ""), "blend": r.get("blend")} for r in rows if r.get("t")]

j = load("dt_ideas.json", {}); add("dt", "Daily Testing · equities", "Candle & reversal setups on the top-250 stocks / 75 ETFs (hammers, stars, 2%/5% intraday reversals, open-&-go) → forward-probability studies with each name's own base rate.",
    "daily_testing.html", "dt_ideas.json", j.get("asof"), dt_rows(j.get("ideas", [])))
j = load("dt_ideas_commodities.json", {}); add("dtc", "Daily Testing · commodities", "The same daily setups on the 20 commodity futures.",
    "daily_testing_commodities.html", "dt_ideas_commodities.json", j.get("asof"), dt_rows(j.get("ideas", [])))
j = load("dt_ideas_weekly.json", {}); add("wk", "Weekly Ideas", f"Weekly-candle signals on equities (Mon open → Fri close), edge measured on prior weekly analogs. Week ending {j.get('week_end','')}.",
    "weekly_testing.html", "dt_ideas_weekly.json", j.get("asof"), dt_rows(j.get("ideas", [])))
j = load("dt_ideas_weekly_spreads.json", {}); add("wks", "Weekly Spreads & Commodities", f"Weekly-candle signals on futures and tradeable ratio spreads. Week ending {j.get('week_end','')}.",
    "weekly_spreads.html", "dt_ideas_weekly_spreads.json", j.get("asof"), dt_rows((j.get("commodities") or []) + (j.get("ratios") or [])))
j = load("dt_ideas_top5.json", {}); add("t5", "Top-5 Days · Semis & Memory", "Stocks that printed one of their 5 biggest up-days of the past year on the last session, with the regime-blended 10-session odds against their own base (listed only when they beat it).",
    "semi_top5.html", "dt_ideas_top5.json", j.get("asof"), dt_rows(j.get("ideas", [])))
j = load("ensemble25.json", []) or []; add("ens", "Ensemble 25", "Every research feed pooled and run through one model — ranked by edge over the name's own base rate × confluence × magnitude.",
    "ensemble25.html", "ensemble25.json", None,
    [{"sym": r.get("inst"), "dir": d_(r.get("trade")), "win": r.get("fav_w"), "base": r.get("base"), "med": r.get("fav_m"), "n": r.get("n"),
      "lead": str(r.get("signal") or "").replace("?", "").strip(), "dur": "~21d", "rank": r.get("rank"), "bench": r.get("bench"), "blend": r.get("blend")} for r in j])
j = load("stretch_lab.json", {}) or {}; add("slab", "MA Stretch Lab", "Stocks, ETFs, commodities and ratios with a 5/21/65/200-day stretch at the 95-100th or 0-5th pct of their own history, that sit in a GROUP setup admitted after multiple-testing correction and out-of-sample confirmation. Shadow first.",
    "stretch_lab.html", "stretch_lab.json", (j.get("asof") or "")[:16] or None,
    [{"sym": r.get("t"), "dir": r.get("dir"), "win": r.get("win"), "base": r.get("base"), "med": r.get("med"), "n": r.get("n"),
      "lead": f"{r.get('verdict', '').lower()} after a {r.get('leg')}d-{r.get('side')} stretch ({r.get('basis', '')}, q {r.get('q')})", "dur": f"~{r.get('h')}d", "blend": r.get("blend")} for r in (j.get("trades") or [])])
j = load("storm50.json", []) or []; add("s50", "STORM 50", "The 50 best ideas across all feeds ranked by the five-dimension STORM rigor (Setup / Timing / Odds / Risk / Magnitude) with PASS / COND / CUT verdicts.",
    "storm50.html", "storm50.json", None,
    [{"sym": r.get("inst"), "dir": d_(r.get("trade")), "win": r.get("fav_w"), "base": None, "med": r.get("fav_m"), "n": r.get("n"),
      "lead": (str(r.get("verdict") or "") + " · " + str(r.get("signal") or "")).replace("?", "").strip(" ·"), "dur": "~21d", "verdict": r.get("verdict")} for r in j])
j = load("gap_regime.json", {}) or {}; so = j.get("standouts", []); add("gap", "Gap-Open Regime · standouts", "Single names whose own forward path after a significant gap beats their pool (tested + mirror lens); LIVE = gapping into the trigger today.",
    "gap_regime.html", "gap_regime.json", j.get("asof"),
    [{"sym": r.get("tk"), "dir": "long", "win": r.get("win"), "base": None, "med": r.get("med"), "n": r.get("n"),
      "lead": f"{'LIVE ' if r.get('live') else ''}gap {r.get('thr'):+.2f}% · {r.get('glabel','')}", "dur": "10 sessions", "live": r.get("live")} for r in so])
j = load("reversal_band.json", {}) or {}; rb = []
for gk, g in (j.get("groups") or {}).items():
    for r in (g.get("names") or []):
        if r.get("n") and (r.get("win_abs") is not None):
            rb.append({"sym": r.get("tk") or r.get("name"), "dir": "short", "win": r.get("win_abs"), "base": None, "med": r.get("med_abs"), "n": r.get("n"),
                       "lead": f"{'TODAY ' if r.get('last') or r.get('today') else ''}reversal band · {g.get('label', gk)}", "dur": f"{j.get('fwd', 10)} sessions"})
add("rev", "Reversal Band", "Regime-tested forward returns after a bearish reversal at the highs (new 20-day high, open-high / close-low or outside reversal). Names with today's own detection.",
    "reversal_band.html", "reversal_band.json", j.get("asof"), rb)
j = load("cand_rangeclose.json", []) or []; add("rc", "Range-Close Reversals", "Daily close-in-range + intraday-reversal scan; feeds STORM 50 and the Ensemble.",
    "range_close.html", "cand_rangeclose.json", None,
    [{"sym": r.get("inst"), "dir": d_(r.get("trade")), "win": r.get("w21"), "base": None, "med": r.get("m21"), "n": r.get("n"),
      "lead": str(r.get("signal") or "").replace("?", "").strip(), "dur": "~21d"} for r in j])

# ── the book: what's already held (ticker → side) ───────────────────────────────────────────────────
held = {}
for p in load("option_positions.json", []) or []:
    if p.get("closed") or p.get("status") != "filled": continue
    held[str(p.get("ticker") or "").upper()] = p.get("side", "Long")
    m = re.search(r"\b([A-Z]{2,5}/[A-Z]{2,5})\b", p.get("sym", "") or "")
    if m: held[m.group(1)] = p.get("side", "Long")

# ── confluence across buckets ───────────────────────────────────────────────────────────────────────
def norm(sym):
    s = str(sym or "").upper().strip()
    return s
grid = defaultdict(dict)          # (sym, dir) -> {bucket: idea}
for b in BUCKETS:
    for i in b["ideas"]:
        k = (norm(i["sym"]), i["dir"])
        if k[0] and k[0] != "NONE" and b["key"] not in grid[k]:
            grid[k][b["key"]] = i
by_sym = defaultdict(set)
for (s, dr) in grid: by_sym[s].add(dr)
conflicts = sorted(s for s, ds in by_sym.items() if len(ds) == 2)
def best_win(d):
    ws = [x.get("win") for x in d.values() if isinstance(x.get("win"), (int, float))]
    return max(ws) if ws else 0
rows = sorted(grid.items(), key=lambda kv: (-len(kv[1]), -best_win(kv[1]), kv[0][0]))
multi = [kv for kv in rows if len(kv[1]) >= 2]
single = [kv for kv in rows if len(kv[1]) == 1]

TODAY = date.today().isoformat()
def fresh_chip(asof):
    a = str(asof or "")[:10]
    try:
        dd = (date.today() - date.fromisoformat(a)).days
    except Exception:
        return '<span class="chip grey">no stamp</span>'
    if dd <= 1: return f'<span class="chip ok">fresh · {a}</span>'
    if dd <= 4: return f'<span class="chip amb">{dd}d old · {a}</span>'
    return f'<span class="chip red">stale · {a}</span>'
def fmtw(i):
    w = i.get("win"); b = i.get("base"); m = i.get("med")
    ws = f"{w:.0f}%" if isinstance(w, (int, float)) else "—"
    bs = f"<span class=dim>/{b:.0f}</span>" if isinstance(b, (int, float)) else ""
    ms = f"{m:+.1f}%" if isinstance(m, (int, float)) else "—"
    return f"{ws}{bs} · {ms}"
def held_tag(sym):
    h = held.get(norm(sym))
    return f' <span class="held">held · {h.lower()}</span>' if h else ""
RP = load("regime_protocol.json", {}) or {}
RP_T = {t["theme"]: t for t in RP.get("themes", [])}
def _health(theme):
    s = (RP_T.get(theme, {}).get("summary") or {})
    st = [v["health"]["status"] for v in s.values() if v.get("health") and v.get("pass")] or [v["health"]["status"] for v in s.values() if v.get("health")]
    for k in ("fading", "cooling", "intact", "thin"):
        if k in st: return k
    return "thin"
HCOL = {"intact": "#1B7A43", "cooling": "#B4711E", "fading": "#C0392B", "thin": "#63727E"}
def theme_of(sym):
    rg = regime_for(sym); return rg["theme"] if rg else ""
def rg_chip(sym, bl=None, dr=""):
    rg = regime_for(sym)
    if not rg: return ""
    h = _health(rg["theme"]); tip = rg["label"]
    if isinstance(bl, dict) and bl.get("reg"):          # the Stretch Lab bucket carries 'blend' as a NAV % number, not a regime-blend dict (2026-10-09 crash)
        g, a = bl["reg"], bl["all"]
        tip += (f' — regime {g["win"]:.0f}% / {g["med"]:+.1f}% (n{g["n"]}{", thin" if bl.get("thin") else ""}) · all-history {a["win"]:.0f}% / {a["med"]:+.1f}% (n{a["n"]}) · regime weight {bl["lam"]*100:.0f}%' if g.get("n") else " — no regime analogs of this setup yet (all-history)")
    tip += f" · regime health: {h}"
    tip += " — click for the chart"; _s = str(sym).replace("'", "")
    return (f' <a class="rgc" href="regime_protocol.html#th_{rg["theme"]}" onclick="event.preventDefault();event.stopPropagation();rgOpenIdea(&#39;{rg["theme"]}&#39;,&#39;{_s}&#39;,&#39;{dr}&#39;)" style="--c:{rg["color"]}" title="{tip}">{rg["short"].split(" ·")[0]}'
            + (f'<i style="background:{HCOL[h]}"></i>' if h in ("fading", "cooling") else "") + "</a>")

cards = ""
for b in BUCKETS:
    ideas = b["ideas"]; top = sorted(ideas, key=lambda i: -(i.get("win") or 0))[:3] if b["key"] not in ("ens", "s50") else ideas[:3]
    lines = "".join(f'<li><b>{i["sym"]}</b> <span class="{i["dir"]}">{i["dir"]}</span>{rg_chip(i["sym"], i.get("blend"), i["dir"])} · {fmtw(i)} <span class=dim>n{i.get("n") or "?"}</span>{held_tag(i["sym"])}<div class="ld">{i.get("lead","")}</div></li>' for i in top) or '<li class="dim">nothing surfaced</li>'
    cards += f"""<div class="card"><div class="ch"><h3><a href="{b['href']}">{b['title']}</a></h3>{fresh_chip(b['asof'])}</div>
      <div class="cn">{len(ideas)} idea{'s' if len(ideas)!=1 else ''}</div><div class="bl">{b['blurb']}</div><ul class="top">{lines}</ul>
      <a class="go" href="{b['href']}">Open the study →</a></div>"""
cards += """<div class="card soon"><div class="ch"><h3>Next bucket</h3><span class="chip grey">reserved</span></div><div class="bl">Every new forward-probability study lands here automatically once it exports a JSON slate — the hub reads the file, not the page.</div></div>"""

_SHORT = {"dt": "Daily · Eq", "dtc": "Daily · Cmdty", "wk": "Weekly Ideas", "wks": "Wk Spreads", "ens": "Ensemble 25", "s50": "STORM 50", "gap": "Gap-Open", "rev": "Reversal Band", "rc": "Range-Close", "slab": "Stretch Lab"}
BK = [(b["key"], _SHORT.get(b["key"], b["title"])) for b in BUCKETS]
def grid_rows(items, limit=None):
    out = ""
    for (s, dr), d in (items[:limit] if limit else items):
        cells = "".join(f'<td class="c{" on" if k in d else ""}" title="{(d[k].get("lead") if k in d else "")}">{("●" if k in d else "")}</td>' for k, _ in BK)
        best = max(d.values(), key=lambda x: (x.get("win") or 0))
        _bl = next((x.get("blend") for x in d.values() if isinstance(x.get("blend"), dict)), None)
        out += (f'<tr class="{"multi" if len(d)>=2 else ""}" data-theme="{theme_of(s)}"><td class="sym">{s} <span class="{dr}">{dr}</span>{rg_chip(s, _bl, dr)}{held_tag(s)}'
                f'{(" <span class=cf>⚠ both ways</span>" if s in conflicts else "")}</td><td class="num">{"×"+str(len(d)) if len(d)>=2 else ""}</td>{cells}'
                f'<td class="num">{fmtw(best)}</td><td class="ld">{best.get("lead","")}</td></tr>')
    return out
heads = "".join(f'<th class="bk">{t}</th>' for _, t in BK)
conf_tbl = f"""<div class="tw"><table class="grid"><thead><tr><th class="l">Name · direction</th><th></th>{heads}<th>best win · med</th><th class="l">lead signal</th></tr></thead>
<tbody>{grid_rows(multi) or '<tr><td colspan="%d" class="dim">No name appears in two buckets tonight.</td></tr>' % (len(BK)+4)}</tbody></table></div>"""
single_tbl = f"""<div class="tw"><table class="grid"><thead><tr><th class="l">Name · direction</th><th></th>{heads}<th>win · med</th><th class="l">lead signal</th></tr></thead><tbody>{grid_rows(single, 60)}</tbody></table></div>"""
conf_html = "".join(f'<span class="cfc">{s}: ' + " vs ".join(f'<b>{k.upper()}</b> ({", ".join(sorted(grid[(s,k)].keys()))})' for k in sorted(by_sym[s])) + "</span>" for s in conflicts) or '<span class="dim">none tonight</span>'
n_ideas = sum(len(b["ideas"]) for b in BUCKETS); n_names = len(grid); n_multi = len(multi)

CSS = """<style>
:root{--acc:#2C5468;--ink:#14212B;--mut:#63727E;--line:#DCE4E8;--card:#fff;--bg:#EEF2F4;--up:#1B7A43;--dn:#C0392B;--amb:#B4711E}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1320px;margin:0 auto;padding:18px 20px 60px}
.intro{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin:14px 0;border-top:3px solid var(--acc)}
.intro h1{font-size:19px;margin:0 0 5px}.intro p{font-size:12.5px;line-height:1.6;color:#33424E;margin:6px 0 0;max-width:1050px}
.stats{display:flex;flex-wrap:wrap;gap:12px;margin:0 0 16px}.st{background:#fff;border:1px solid var(--line);border-radius:10px;padding:9px 14px;min-width:130px}
.st .v{font-size:20px;font-weight:800;color:var(--acc)}.st .k{font-size:10.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.05em;font-weight:700}
table.t15 td.rk{font-weight:800;color:var(--acc)}table.t15 td{text-align:center}table.t15 td.sym,table.t15 td:nth-child(7),table.t15 td:nth-child(8){text-align:left}table.t15 td.up b{color:#1B7A43}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:0 0 22px}@media(max-width:1000px){.cards{grid-template-columns:1fr 1fr}}@media(max-width:640px){.cards{grid-template-columns:1fr}}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:13px 15px;display:flex;flex-direction:column}.card.soon{border-style:dashed;color:var(--mut)}
.ch{display:flex;justify-content:space-between;align-items:center;gap:8px}.ch h3{margin:0;font-size:14.5px}.ch h3 a{color:var(--ink);text-decoration:none}.ch h3 a:hover{color:var(--acc)}
.cn{font-size:11px;color:var(--mut);margin:3px 0 4px;font-weight:700}.bl{font-size:11.5px;color:#4A5763;line-height:1.5;margin:0 0 8px}
ul.top{list-style:none;margin:0;padding:0;font-size:12px}ul.top li{padding:5px 0;border-top:1px solid #F0F3F5}ul.top .ld{font-size:10.5px;color:var(--mut)}
.go{margin-top:auto;padding-top:8px;font-size:11.5px;color:var(--acc);font-weight:700;text-decoration:none}
.chip{font-size:9.5px;font-weight:800;border-radius:10px;padding:2px 8px;letter-spacing:.03em;white-space:nowrap}.chip.ok{background:#E7F1EA;color:var(--up)}.chip.amb{background:#FBF1DD;color:var(--amb)}.chip.red{background:#F3E7E6;color:var(--dn)}.chip.grey{background:#EAF0F3;color:var(--mut)}
.long{color:var(--up);font-weight:800;font-size:10.5px;text-transform:uppercase}.short{color:var(--dn);font-weight:800;font-size:10.5px;text-transform:uppercase}.dim{color:var(--mut)}
.held{font-size:9.5px;font-weight:800;color:#fff;background:var(--acc);border-radius:9px;padding:1px 6px;margin-left:4px}.cf{font-size:9.5px;font-weight:800;color:var(--amb);margin-left:4px}
.sec{margin:22px 0 8px}.sec h2{font-size:16px;margin:0 0 3px}.sec .d{font-size:12px;color:var(--mut);line-height:1.55;max-width:960px}
.tw{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}table.grid{width:100%;border-collapse:collapse;font-size:12px}
table.grid th{font-size:9.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;padding:8px 6px;border-bottom:1px solid var(--line);text-align:center;white-space:nowrap}table.grid th.l{text-align:left}
table.grid td{padding:6px 6px;border-bottom:1px solid #F0F3F5;text-align:center;white-space:nowrap}table.grid td.sym{text-align:left;font-weight:700}table.grid td.num{text-align:right}table.grid td.ld{text-align:left;color:var(--mut);font-size:11px;white-space:normal;min-width:180px}
table.grid td.c{color:#D5DEE3}table.grid td.c.on{color:var(--acc);font-size:14px}table.grid tr.multi td{background:#F5F9FA}
.rgc{display:inline-block;font-size:9px;font-weight:800;letter-spacing:.03em;color:var(--c);background:color-mix(in srgb,var(--c) 12%,#fff);border:1px solid color-mix(in srgb,var(--c) 35%,#fff);border-radius:9px;padding:1px 6px;margin-left:4px;text-decoration:none;vertical-align:middle;white-space:nowrap}
.rgc i{display:inline-block;width:6px;height:6px;border-radius:50%;margin-left:4px;vertical-align:middle}
.rstrip{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px;margin:0 0 18px}@media(max-width:900px){.rstrip{grid-template-columns:1fr}}
.rcard{background:#fff;border:1px solid var(--line);border-top:3px solid var(--c);border-radius:12px;padding:12px 15px;text-decoration:none;color:var(--ink);display:block}
.rcard h4{margin:0;font-size:14px;color:var(--c)}.rcard .rs{font-size:11px;color:var(--mut);margin:2px 0 7px}.rcard .rl{font-size:12px;line-height:1.55;color:#33424E}
.rcard .hc{font-size:9.5px;font-weight:800;border-radius:9px;padding:2px 8px;margin-left:6px}
.gf{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px}.gf button{font:inherit;font-size:11.5px;font-weight:700;padding:5px 12px;border:1px solid var(--line);background:#fff;color:var(--mut);border-radius:8px;cursor:pointer}.gf button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
.cfc{display:inline-block;background:#FBF1DD;border:1px solid #ECD9B4;border-radius:8px;padding:5px 10px;margin:4px 6px 4px 0;font-size:12px}
.note{font-size:11px;color:var(--mut);margin:14px 2px 0;line-height:1.55}
details summary{cursor:pointer;font-size:12.5px;font-weight:700;color:var(--acc);margin:10px 0}
</style>"""

HLBL = {"intact": "regime intact", "cooling": "cooling", "fading": "FADING - last 60 sessions", "thin": "recent sample thin"}
def _strip():
    out = ""
    for th in THEMES:
        k = th["theme"]; rp = RP_T.get(k, {}); c = (rp.get("summary") or {}).get("completed", {}); h = _health(k)
        mine = [(s_, dr, d) for (s_, dr), d in grid.items() if theme_of(s_) == k]
        top = max(mine, key=lambda x: best_win(x[2]), default=None)
        toptxt = ("<b>" + top[0] + "</b> " + top[1] + " · " + fmtw(max(top[2].values(), key=lambda x: (x.get("win") or 0)))) if top else "no themed idea tonight"
        pooled = (f'pooled completed-reversal {c["pooled_all"]["win"]:.0f}% → <b>{c["pooled_reg"]["win"]:.0f}%</b> in the regime (n{c["pooled_reg"]["n"]}, {c["lift"]:+.0f} pts)' if c else "evidence builds nightly")
        hh = c.get("health", {}) if c else {}
        rec = (f' · last 60 sessions {hh.get("recent_win"):.0f}% (n{hh.get("recent_n")})' if hh.get("recent_win") is not None else "")
        out += ('<a class="rcard" style="--c:' + th["color"] + '" href="regime_protocol.html#th_' + k + '"><h4>' + th["name"]
                + '<span class="hc" style="background:' + HCOL[h] + '1A;color:' + HCOL[h] + '">' + HLBL[h] + '</span><button class="rgbtn" onclick="event.preventDefault();event.stopPropagation();rgOpen(&#39;' + k + '&#39;,null,null)">&#8599; chart</button></h4>'
                + '<div class="rs">since ' + th["start"] + ' · governs <b>' + str(len(mine)) + "</b> of tonight's ideas</div>"
                + '<div class="rl">' + pooled + rec + '<br>top themed idea: ' + toptxt + '</div></a>')
    return out
REGIME_STRIP = _strip()
n_themed = sum(1 for (s_, _) in grid if theme_of(s_))

# ---- Testing 15: the 15 best across all buckets (testing15.py -> testing15.json; the same list heads the terminal Radar) ----
T15 = load("testing15.json", {}) or {}
def _t15_rows():
    out = ""
    for r in T15.get("picks", []):
        dr = r["dir"]; bl = None
        if r.get("regime"): bl = {"reg": {"n": r["regime"].get("reg_n") or 0}, "thin": r["regime"].get("thin")}
        also = ", ".join(r.get("also") or []) or "&mdash;"
        out += (f'<tr><td class="rk">{r["rank"]}</td><td class="sym">{r["sym"]} <span class="{dr}">{dr}</span>{rg_chip(r["sym"], None, dr)}</td>'
                f'<td class="{"up" if r["edge"] >= 12 else ""}"><b>{r["edge"]:+.1f}</b></td><td>{r["win"]}% <span class=dim>/ {r["base"]}%</span></td>'
                f'<td>{r["med"]:+.2f}%</td><td>{r["n"]}</td><td title="{" | ".join(r.get("measured") or [])}">{r["k"]} <span class=dim>{", ".join(r["buckets"])}</span></td>'
                f'<td class=dim>{also}</td><td><a href="{r["href"].split("/")[-1]}">{r["anchor"]} &rarr;</a></td></tr>')
    return out
T15_HTML = ("" if not T15.get("picks") else
    f'<div class="sec"><h2>Testing 15 &mdash; the best across every bucket</h2><div class="d">The same list that heads the terminal Radar. '
    f'{T15.get("pooled", 0)} name/direction pairs pooled, {T15.get("eligible", 0)} cleared the bar: a <b>measured</b> base rate, edge &ge; +5 points, n &ge; 15, a positive median. '
    f'Edge is the evidence-weighted average across every bucket that measured one, shrunk for sample size, with a bonus when buckets agree. '
    f'Near-duplicates are one trade (60-day returns correlated &gt; 0.85). Left off: conflicts ({", ".join(T15.get("conflicts") or []) or "none"}) and names already held the same way ({", ".join(T15.get("held") or []) or "none"}). '
    f'Hover the buckets column for each bucket&#39;s own read. Built {T15.get("generated", "")}.</div></div>'
    f'<div class="tw"><table class="grid t15"><thead><tr><th>#</th><th style="text-align:left">Idea</th><th>Edge (pts)</th><th>Win / base</th><th>Median</th><th>n</th><th style="text-align:left">Buckets</th><th style="text-align:left">One trade with</th><th>Study</th></tr></thead>'
    f'<tbody>{_t15_rows()}</tbody></table></div>')
body = f"""
{_aq_chrome_header("Testing Hub", f"Every forward-probability testing bucket on one bench · {_fmt_stamp()}")}
{_build_research_nav_html("TESTING", "🧪 Testing Hub")}
{CSS}
<div class="wrap">
  <div class="intro"><h1>The testing bench — every bucket, side by side</h1>
    <p>Each card is one forward-probability study the platform runs nightly, with its freshness, its idea count and its top three. Below them, the <b>confluence grid</b>: every name any bucket surfaced, with a dot in each bucket that agrees — names in two or more buckets float to the top, names called <b>both ways</b> are flagged, and anything already on the Desk is marked <span class="held">held</span>. This page ranks nothing; <a href="storm50.html">STORM 50</a> and the <a href="ensemble25.html">Ensemble</a> do that. It shows where the studies agree and where they don't. Names governed by a <a href="regime_protocol.html"><b>Regime Protocol</b></a> theme carry a regime chip — hover for the three reads (history · regime · blended); a dot on the chip means the regime's health monitor is flagging it.</p></div>
  <div class="rstrip">{REGIME_STRIP}</div>
  <div class="stats"><div class="st"><div class="v">{len(BUCKETS)}</div><div class="k">buckets</div></div><div class="st"><div class="v">{n_ideas}</div><div class="k">ideas tonight</div></div><div class="st"><div class="v">{n_names}</div><div class="k">distinct name·direction</div></div><div class="st"><div class="v">{n_multi}</div><div class="k">in ≥2 buckets</div></div><div class="st"><div class="v">{len(conflicts)}</div><div class="k">called both ways</div></div><div class="st"><div class="v">{sum(1 for (s,_) in grid if s in held)}</div><div class="k">already held</div></div><div class="st"><div class="v">{n_themed}</div><div class="k">under a regime</div></div></div>
  {T15_HTML}
  <div class="cards">{cards}</div>
  <div class="sec"><h2>Confluence · names in two or more buckets</h2><div class="d">Agreement across independent studies is the signal the Ensemble prices as confluence — here it's visible across <i>every</i> bucket, including the ones the Ensemble doesn't pool (Daily Testing, Weekly, Gap-Open, Reversal Band). Hover a dot for that bucket's lead signal.</div></div>
  <div class="gf"><button class="on" onclick="gF('',this)">All</button><button onclick="gF('energy',this)">Energy · war regime</button><button onclick="gF('memory',this)">Memory · DRAM</button><button onclick="gF('semis',this)">Semis · capex chain</button><button onclick="gF('rates',this)">Rates · war / inflation</button><button onclick="gF('none',this)">No regime</button></div>
  {conf_tbl}
  <div class="sec"><h2>Called both ways</h2><div class="d">The same name long in one bucket and short in another — a real disagreement to resolve, not a silent cancel.</div></div>
  <div style="margin:4px 0 8px">{conf_html}</div>
  <details><summary>Single-bucket names ({len(single)}) — the long tail</summary>{single_tbl}</details>
  <div class="note"><b>Reading the grid.</b> Win % is each bucket's own forward hit-rate at its own horizon (Daily Testing shows win/base); medians are favorable-direction moves. Buckets measure different things over different horizons, so a dot means "this study also flags it," not "same odds." Gap-Open standouts are read as long (bounce or continuation in the name's favor); Reversal Band names are read as short. Held = a live position on the AQI desk in that ticker or ratio. Educational research, not advice.</div>
</div>
<script src="regime_popout.js?v={datetime.now().strftime('%Y%m%d%H%M')}"></script>
<script>function gF(t,b){{document.querySelectorAll('.gf button').forEach(x=>x.classList.remove('on'));b.classList.add('on');
document.querySelectorAll('table.grid tbody tr').forEach(r=>{{const th=r.getAttribute('data-theme')||'';r.style.display=(!t||(t==='none'?!th:th===t))?'':'none';}});}}</script>
{_aq_chrome_footer(f"Testing Hub · {_fmt_stamp()} · {len(BUCKETS)} buckets · {n_ideas} ideas")}
"""
html = ("<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>Testing Hub — Alpha Query</title></head><body>" + body + "</body></html>")
(WEB / "testing.html").write_text(html, encoding="utf-8")
print(f"Saved: {WEB/'testing.html'}  ({len(html):,} bytes) · {len(BUCKETS)} buckets · {n_ideas} ideas · {n_multi} names in >=2 buckets · {len(conflicts)} conflicts · {sum(1 for (s,_) in grid if s in held)} held")
