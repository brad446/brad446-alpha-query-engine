"""risk_dash.py — the AQI terminal Risk page as a dashboard (Brad 2026-10-05: "too large / top to bottom ... more charts or dashboards").

Layout: one status strip (the six numbers that answer "how much risk are we carrying right now"), then five tabs of chart cards:
  Capital & Margin (default) · Exposure & Stress · Performance · Drawdown & Banked · Trade Stats.
Every table that used to fill the page sits behind a "Show the numbers" fold. Pure inline SVG + a few lines of JS (no CDN) so the
page keeps working behind the terminal's access gate. aqi_trading.py calls build(...) and passes in its existing chart helpers.
"""
from html import escape as esc

UP, DN, WARN, TEAL, INFO, MUTED = "#3fb950", "#f85149", "#e3b341", "#39c5cf", "#7aa2c8", "#9aa7b8"
GRID, AXIS = "#1c2430", "#3a4453"

CSS = """<style>
.rk-strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(158px,1fr));gap:10px;margin:4px 0 16px}
.rk-kpi{background:#0d1219;border:1px solid #1c2430;border-radius:12px;padding:12px 14px 10px;position:relative;overflow:hidden}
.rk-kpi::before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--st,#3a4453)}
.rk-kpi .l{font-size:10.5px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);font-weight:700}
.rk-kpi .v{font-size:24px;font-weight:800;color:#e8eef5;font-variant-numeric:tabular-nums;margin-top:3px;line-height:1.1}
.rk-kpi .s{font-size:11px;color:var(--muted);margin-top:3px;font-variant-numeric:tabular-nums}
.rk-kpi svg{display:block;width:100%;height:26px;margin-top:6px}
.rk-tabs{display:flex;flex-wrap:wrap;gap:4px;border-bottom:1px solid #1c2430;margin:6px 0 14px}
.rk-tabs button{background:none;border:0;color:var(--muted);font:700 13px Inter,-apple-system,Segoe UI,sans-serif;padding:9px 14px;cursor:pointer;border-radius:8px 8px 0 0}
.rk-tabs button:hover{color:var(--text);background:#11161e}
.rk-tabs button[aria-selected="true"]{color:var(--text);background:#11161e;box-shadow:inset 0 -2px 0 var(--gold)}
.rk-tabs button:focus-visible{outline:2px solid var(--gold);outline-offset:-2px}
.rk-pane[hidden]{display:none}
.rk-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.rk-card{background:#0d1219;border:1px solid #1c2430;border-radius:14px;padding:14px 16px;min-width:0}
.rk-card.w{grid-column:1/-1}
.rk-card h3{margin:0;font-size:13.5px;font-weight:800;color:#e8eef5}
.rk-card .sub{font-size:11.5px;color:var(--muted);margin:2px 0 10px;line-height:1.45}
.rk-card svg{width:100%;height:auto;display:block}
.rk-mini{display:flex;flex-wrap:wrap;gap:18px;margin:2px 0 10px}
.rk-mini div{display:flex;flex-direction:column} .rk-mini b{font-size:17px;color:#e8eef5;font-variant-numeric:tabular-nums} .rk-mini span{font-size:10.5px;color:var(--muted)}
.rk-legend{display:flex;flex-wrap:wrap;gap:14px;font-size:11px;color:var(--muted);margin-top:8px}
.rk-legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px}
.rk-note{font-size:11.5px;color:var(--muted);line-height:1.5;margin-top:10px}
.rk-note b{color:#c9d3df}
details.rk-more{margin-top:12px}
details.rk-more summary{cursor:pointer;font-size:12px;font-weight:700;color:var(--info);list-style:none;padding:6px 0}
details.rk-more summary::before{content:"\\25B8  "} details.rk-more[open] summary::before{content:"\\25BE  "}
details.rk-more summary:focus-visible{outline:2px solid var(--gold)}
.rk-callout{display:flex;gap:10px;align-items:baseline;background:#0f1a17;border:1px solid #1c4429;border-radius:10px;padding:8px 12px;font-size:12px;color:#c9d3df;margin-top:10px}
.rk-callout.warn{background:#1f1b0e;border-color:#4a3f18}
.rk-callout b{font-variant-numeric:tabular-nums}
@media (max-width:860px){.rk-grid{grid-template-columns:minmax(0,1fr)}}
</style>"""

JS = """<script>
(function(){
  var tabs=[].slice.call(document.querySelectorAll('.rk-tabs button'));
  function show(id){tabs.forEach(function(b){var on=b.dataset.t===id;b.setAttribute('aria-selected',on);document.getElementById('rk-'+b.dataset.t).hidden=!on;});
    try{localStorage.setItem('rk-tab',id);}catch(e){}}
  tabs.forEach(function(b){b.addEventListener('click',function(){show(b.dataset.t);history.replaceState(null,'','#'+b.dataset.t);});});
  var want=(location.hash||'').slice(1); if(!want){try{want=localStorage.getItem('rk-tab')||'';}catch(e){}}
  if(tabs.some(function(b){return b.dataset.t===want;}))show(want);
})();
</script>"""


def money(v, plus=False):
    if v is None: return "&mdash;"
    s = "-" if v < 0 else ("+" if plus and v > 0 else "")
    a = abs(v)
    return f"{s}${a/1e6:.2f}M" if a >= 1e6 else (f"{s}${a/1e3:.1f}k" if a >= 1e4 else f"{s}${a:,.0f}")


# ───────────────────────── small SVG builders ─────────────────────────
def spark(y, color=TEAL, fill=True, zero=False):
    y = [v for v in (y or []) if v is not None]
    if len(y) < 2: return ""
    W, H = 200, 26; mn, mx = min(y + ([0] if zero else [])), max(y + ([0] if zero else [])); r = (mx - mn) or 1
    pts = [(i / (len(y) - 1) * W, H - 2 - (v - mn) / r * (H - 4)) for i, v in enumerate(y)]
    d = "M" + " L".join(f"{x:.1f} {yy:.1f}" for x, yy in pts)
    a = f'<path d="{d} L{W} {H} L0 {H} Z" fill="{color}" opacity=".12"/>' if fill else ""
    return f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="none" aria-hidden="true">{a}<path d="{d}" fill="none" stroke="{color}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg>'


def hbars(items, fmt=money, vmax=None, ghost_lbl=None, threshold=None, thr_lbl="", W=560, label_w=170, row=24, VW=72):
    """items: [(label, value, color, ghost_value_or_None, right_text_or_None)] -> horizontal bar chart."""
    if not items: return '<div class="rk-note">Nothing to show.</div>'
    vmax = vmax or max(max(abs(v or 0), abs(g or 0)) for _, v, _, g, _ in items) or 1
    PW = W - label_w - VW - 8; H = row * len(items) + (18 if threshold is not None else 6)
    sx = lambda v: label_w + min(abs(v), vmax) / vmax * PW
    s = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    for i, (lab, v, col, g, rt) in enumerate(items):
        y = 4 + i * row; bh = row - 9
        s.append(f'<text x="{label_w-8}" y="{y+bh-3}" text-anchor="end" font-size="11" fill="#c9d3df">{esc(str(lab)[:28])}</text>')
        s.append(f'<rect x="{label_w}" y="{y}" width="{PW}" height="{bh}" rx="3" fill="#111821"/>')
        if g: s.append(f'<rect x="{label_w}" y="{y}" width="{sx(g)-label_w:.1f}" height="{bh}" rx="3" fill="none" stroke="#5f6b7a" stroke-dasharray="3 2"/>')
        if v: s.append(f'<rect x="{label_w}" y="{y}" width="{max(2, sx(v)-label_w):.1f}" height="{bh}" rx="3" fill="{col}" opacity=".88"><title>{esc(str(lab))}: {fmt(v)}</title></rect>')
        s.append(f'<text x="{W-4}" y="{y+bh-3}" text-anchor="end" font-size="11" font-weight="700" fill="#e8eef5" style="font-variant-numeric:tabular-nums">{rt if rt is not None else fmt(v)}</text>')
    if threshold is not None:
        tx = sx(threshold)
        s.append(f'<line x1="{tx:.1f}" y1="2" x2="{tx:.1f}" y2="{H-14}" stroke="{WARN}" stroke-dasharray="4 3"/>')
        s.append(f'<text x="{tx:.1f}" y="{H-3}" text-anchor="middle" font-size="10" fill="{WARN}">{thr_lbl}</text>')
    return "".join(s) + "</svg>"


def diverging(items, fmt, W=560, label_w=170, row=24):
    """items: [(label, value)] - losses left of zero in red, gains right in green."""
    if not items: return ""
    vmax = max(abs(v) for _, v in items) or 1; VW = 70; PW = W - label_w - VW - 8; z = label_w + PW / 2
    H = row * len(items) + 6
    s = [f'<svg viewBox="0 0 {W} {H}" role="img">', f'<line x1="{z}" y1="0" x2="{z}" y2="{H}" stroke="{AXIS}"/>']
    for i, (lab, v) in enumerate(items):
        y = 4 + i * row; bh = row - 9; w = abs(v) / vmax * (PW / 2)
        s.append(f'<text x="{label_w-8}" y="{y+bh-3}" text-anchor="end" font-size="11" fill="#c9d3df">{esc(lab)}</text>')
        if v: s.append(f'<rect x="{(z - w) if v < 0 else z:.1f}" y="{y}" width="{max(w, 1.5):.1f}" height="{bh}" rx="3" fill="{DN if v < 0 else UP}" opacity=".85"/>')
        else: s.append(f'<text x="{z+6}" y="{y+bh-3}" font-size="10" fill="{MUTED}">no exposure</text>')
        s.append(f'<text x="{W-4}" y="{y+bh-3}" text-anchor="end" font-size="11" font-weight="700" fill="{DN if v < 0 else (UP if v > 0 else MUTED)}" style="font-variant-numeric:tabular-nums">{fmt(v)}</text>')
    return "".join(s) + "</svg>"


def capital_bar(nav, parts, markers, W=720, H=None, free=True):
    """one 100%-of-NAV bar: stacked used parts + free, with marker ticks (initial margin, Reg T, ...) labelled on staggered rows."""
    x0, x1, y, h = 6, W - 6, 20, 24; PW = x1 - x0
    rows = min(len(markers), 3) if len(markers) > 1 else 1       # one label row per marker: three ticks close together (live: 10-11% NAV) overprinted on two rows
    H = H or (y + h + 8 + 16 * max(1, rows) + (4 if markers else -16))
    s = [f'<svg viewBox="0 0 {W} {H}" role="img">']
    s.append(f'<rect x="{x0}" y="{y}" width="{PW}" height="{h}" rx="6" fill="#16202b"/>')
    cx = x0
    for lab, v, col in parts:
        w = max(0, v) / nav * PW
        s.append(f'<rect x="{cx:.1f}" y="{y}" width="{w:.1f}" height="{h}" fill="{col}"><title>{esc(lab)}: {money(v)} ({v/nav*100:.1f}% NAV)</title></rect>')
        cx += w
    used = (cx - x0) / PW * 100
    if free: s.append(f'<text x="{x1-8}" y="{y+h/2+4}" text-anchor="end" font-size="12" font-weight="700" fill="{MUTED}">{100-used:.0f}% free</text>')
    s.append(f'<text x="{x0+6}" y="{y+h/2+4}" font-size="12" font-weight="800" fill="#0b0f15">{used:.0f}%</text>' if (used > 7 and free) else "")
    for k, (lab, v, col) in enumerate(sorted(markers, key=lambda m: m[1])):
        mx = x0 + min(v, nav) / nav * PW; ly = y + h + 14 + 16 * (k % rows)
        s.append(f'<line x1="{mx:.1f}" y1="{y-4}" x2="{mx:.1f}" y2="{ly-10}" stroke="{col}" stroke-width="2"/>')
        anc = "start" if mx < x0 + 60 else ("end" if mx > x1 - 60 else "middle")
        s.append(f'<text x="{mx:.1f}" y="{ly}" text-anchor="{anc}" font-size="11.5" font-weight="700" fill="{col}">{esc(lab)} {v/nav*100:.0f}%</text>')
    for p in (0, 25, 50, 75, 100):
        s.append(f'<text x="{x0 + p/100*PW:.1f}" y="12" text-anchor="{"start" if p == 0 else ("end" if p == 100 else "middle")}" font-size="10" fill="#6b7686">{p}%</text>')
    return "".join(s) + "</svg>"


def kpi(label, value, sub="", status=None, sparkline=""):
    st = {"good": UP, "warn": WARN, "bad": DN, "info": TEAL}.get(status, "#3a4453")
    return f'<div class="rk-kpi" style="--st:{st}"><div class="l">{label}</div><div class="v">{value}</div><div class="s">{sub}</div>{sparkline}</div>'


def card(title, sub, body, wide=False):
    return f'<section class="rk-card{" w" if wide else ""}"><h3>{title}</h3>' + (f'<div class="sub">{sub}</div>' if sub else "") + body + "</section>"


def more(body, label="Show the numbers"):
    return f'<details class="rk-more"><summary>{label}</summary>{body}</details>'


def mini(pairs):
    return '<div class="rk-mini">' + "".join(f'<div><b style="color:{c or "#e8eef5"}">{v}</b><span>{l}</span></div>' for v, l, c in pairs) + "</div>"


# ───────────────────────── the page ─────────────────────────
def build(riskm, pmm, H):
    """H = helpers from aqi_trading: curve_svg, roll_svg, stack_svg, hist_svg, quad_svg, overlay_svg, seq_svg, tbl, slug_disp, feed_table."""
    P, DDp, T, X, C = riskm["perf"], riskm["dd"], riskm["trades"], riskm["exp_"], riskm.get("completed") or {}
    nav = riskm["nav"]; tbl = H["tbl"]
    PT = (pmm or {}).get("tot") or {}
    IBK = (pmm or {}).get("ibkr") or {}                                 # LIVE: IBKR's own requirement. The model below answers 'what would Portfolio Margin charge'.
    NS = (pmm or {}).get("not_stressed") or []; PM_INC = (pmm or {}).get("status") == "incomplete"

    # ── status strip ──
    cap = PT.get("maint_pct")
    strip = "".join([
        kpi("Capital used &middot; PM model" if IBK else "Capital used &middot; PM", f'{cap}%' if cap is not None else "&mdash;",
            f'{len(NS)} of {pmm.get("n_positions")} positions not priced &middot; no model total' if PM_INC else
            (f'{money(PT.get("maint"))} model &middot; IBKR actual {money(IBK.get("maint"))}' if IBK else f'{money(PT.get("maint"))} maint &middot; {money(PT.get("excess_liq"))} free') if PT else "run pm_margin.py",
            "bad" if PM_INC else None if cap is None else ("good" if cap < 35 else ("warn" if cap < 60 else "bad")),
            f'<svg viewBox="0 0 200 26" preserveAspectRatio="none" aria-hidden="true"><rect x="0" y="9" width="200" height="8" rx="4" fill="#16202b"/>'
            f'<rect x="0" y="9" width="{min(cap or 0, 100)*2:.0f}" height="8" rx="4" fill="{WARN if (cap or 0) >= 35 else UP}"/></svg>'),
        kpi("Drawdown now / max", f'{DDp["cur_pct"]}%', f'max {DDp["max_pct"]}% &middot; Calmar {DDp["calmar"]}',
            "good" if DDp["cur_pct"] < 2 else ("warn" if DDp["cur_pct"] < 5 else "bad"), spark(riskm.get("uw_y", [])[-300:], DN)),
        kpi("1-day 99% VaR", f'{X["var99_pct"]}%', f'{money(X["var99"])} param &middot; hist {X["hvar99_pct"]}%',
            "good" if X["var99_pct"] < 2.5 else ("warn" if X["var99_pct"] < 4 else "bad")),
        kpi("Sharpe (ann.)", f'{P["sharpe"]}', f'&plusmn;{P["sharpe_se"]} SE &middot; {P["days"]} days', "info", spark(P.get("roll_y", []), TEAL)),
        kpi("Net / gross exposure", f'{X["net_pct"]}%', f'gross {X["gross_pct"]}% &middot; long {X.get("long_pct", 0)} / short {X.get("short_pct", 0)}', "info"),
        kpi("Banked P&amp;L", money(C.get("total", 0), True), f'{money(C.get("open_at_risk", 0), True)} still at risk &middot; corr SPY {X["corr"]}',
            "good" if C.get("total", 0) >= 0 else "bad", spark(C.get("y", []), UP)),
    ])

    # ── Capital & Margin ──
    if pmm and PM_INC:
        ib_line = f'IBKR\'s own requirement is unaffected: <b>{money(IBK.get("maint"))}</b> maintenance, <b>{money(IBK.get("init"))}</b> initial (top of this tab).' if IBK.get("maint") is not None else ""
        cap_pane = ('<div class="rk-grid">' + card("Portfolio Margin model: not priced this pass",
                    f'<b style="color:{DN}">{len(NS)} of {pmm.get("n_positions")} positions could not be priced, so the model reports no total.</b> It would understate the requirement, not show it. {ib_line}',
                    tbl(["Position", "Why"], "".join(f'<tr><td class="pos">{esc(str(x["sym"])[:46])}</td><td class="l dim" style="white-space:normal;text-align:left">{esc(x["why"])}</td></tr>' for x in NS)), wide=True) + "</div>")
    elif pmm:
        adv = PT["fut_maint"] + max(PT["sec_tims"], PT["conc_adverse"])
        # the comparison tick: Reg T from the what-if file (demo), else IBKR's real requirement (live)
        real_lbl, real_v = ("Reg T", PT["regt_sum"]) if PT.get("regt_sum") is not None else ("IBKR actual", IBK.get("maint"))
        capbar = capital_bar(nav, [("Securities · PM (TIMS)", PT["sec_maint"], TEAL), ("Futures · SPAN", PT["fut_maint"], "#56d4c0")],
                             [("PM initial", PT["init"], INFO), ("each-adverse test", adv, WARN)] + ([(real_lbl, real_v, "#a371f7")] if real_v is not None else []), W=1000)
        compare = hbars([("Portfolio Margin · maint", PT["maint"], TEAL, None, f'{PT["maint_pct"]}%'),
                         ("Portfolio Margin · initial", PT["init"], INFO, None, f'{PT["init_pct"]}%'),
                         ("Each-adverse test", adv, WARN, None, f'{adv/nav*100:.1f}%')]
                        + ([("Same book under Reg T" if real_lbl == "Reg T" else "IBKR actual today", real_v, "#a371f7", None, f'{real_v/nav*100:.1f}%')] if real_v is not None else []) + [
                         ("Risk-tab gross (cash basis)", X["gross"], "#5f6b7a", None, f'{X["gross_pct"]}%')], vmax=max(nav, X["gross"]), label_w=200)
        rows = [r for r in pmm["rows"] if r["pm_maint"] is not None]
        bytrade = hbars([(r["name"].split(":")[0].split(" (")[0][:26], r["pm_maint"],
                          "#56d4c0" if r["basis"].startswith(("SPAN", "desk")) else TEAL, r.get("regt_maint"), None) for r in rows])
        cls = pmm["classes"]
        stress = hbars([(f'{c["und"]}  {c["range"]}', -c["worst"], TEAL if c["group"] != "-" else "#7aa2c8", None, None) for c in cls])
        grp = next(iter(pmm["groups"].values()), None)
        offs = (f'<div class="rk-callout"><span>Broad-index group ({", ".join(grp["classes"])})</span>'
                f'<b>{money(grp["no_offset"])}</b><span>alone &rarr;</span><b style="color:{UP}">{money(grp["req"])}</b><span>after the 90% offset</span></div>') if grp else ""
        conc = hbars([("TIMS stress (securities)", PT["sec_tims"], TEAL, None, None),
                      ("House test · joint direction", PT["conc"], INFO, None, None),
                      ("House test · each adverse", PT["conc_adverse"], WARN, None, None)], label_w=190)
        pm_tbl = "".join(f'<tr><td class="pos">{esc(r["name"][:46])}</td><td class="l dim" style="white-space:normal;text-align:left">{esc(r["basis"])}</td>'
                         f'<td class="num"><b>{money(r["pm_maint"])}</b></td><td class="num">{money(r["pm_init"])}</td>'
                         f'<td class="num">{(r["pm_maint"] or 0)/nav*100:.1f}%</td><td class="num dim">{money(r["regt_maint"])}</td></tr>' for r in pmm["rows"])
        stale = pmm["asof"][:10] != riskm["asof"][:10] if riskm.get("asof") else False
        cap_pane = ('<div class="rk-grid">'
            + card("Where the capital goes", (f'A <b>model</b> of what Portfolio Margin would charge, as a share of the {money(nav)} NAV. IBKR\'s real requirement on this account today is <b>{money(IBK.get("maint"))}</b> (securities {money(IBK.get("maint_sec"))} + commodities {money(IBK.get("maint_fut"))}); futures here are IBKR\'s own figure.' if IBK else
                   f'Maintenance margin under IBKR Portfolio Margin, as a share of the {money(nav)} NAV. Ticks mark what the same book would need on other bases.')
                   + (' <b style="color:#f85149">Margin data is stale.</b>' if stale else ""),
                   capbar + '<div class="rk-legend"><span><i style="background:#39c5cf"></i>securities &middot; PM</span><span><i style="background:#56d4c0"></i>futures &middot; SPAN</span>'
                   f'<span><i style="background:{INFO}"></i>PM initial</span><span><i style="background:{WARN}"></i>each-adverse sensitivity</span><span><i style="background:#a371f7"></i>{real_lbl}</span></div>'
                   + mini([(money(PT["excess_liq"]), "excess liquidity (model)" if IBK else "excess liquidity", UP), (money(PT["avail_funds"]), "available funds (NAV &minus; initial)", TEAL),
                           (money(PT["sec_maint"]), "securities (TIMS)", None), (money(PT["fut_maint"]), "futures (SPAN)", None)]), wide=True)
            + card("Same book, five ways to count it", "The Portfolio Margin model next to IBKR's real requirement. Futures are IBKR's figure in both." if IBK else "Why Portfolio Margin matters: hedged ETF pairs collapse, futures don't change.", compare)
            + card("Margin by trade" if not IBK else "Margin by underlying", "Bar = Portfolio Margin maintenance; dashed outline = what Reg T charges today (IBKR what-if)." if not IBK else
                   "Bar = the Portfolio Margin model per underlying (futures = IBKR's whole commodities segment). The rule-based figure per name is in the Buying power section above.", bytrade)
            + card("Stress by underlying", "Worst loss across each name's TIMS stress range. Teal = broad-index group (offsets 90%).", stress + offs)
            + card("Concentration test", "IBKR's house test (2 riskiest names &plusmn;30%, the rest &plusmn;5%) applies when larger than the TIMS stress. "
                   f'Riskiest today: <b>{" + ".join(PT.get("conc_top", []))}</b>.', conc
                   + (f'<div class="rk-callout warn">If IBKR moves each name against us separately the test binds: book margin <b>{adv/nav*100:.1f}% NAV</b> instead of <b>{PT["maint_pct"]}%</b>. To confirm once the PM account is live.</div>'
                      if PT["conc_adverse"] > PT["sec_maint"] else f'<div class="rk-note">Neither reading binds today: both house-test figures sit below the {money(PT["sec_tims"])} TIMS stress.</div>'))
            + card("How this is computed", "", '<div class="rk-note">Securities on IBKR\'s published Portfolio Margin method, run on desk marks: each underlying stressed over 10 points '
                   '(<b>&plusmn;15%</b> stocks, sector and other ETFs; <b>+6/&minus;8%</b> high-cap broad-index ETFs; options repriced with IBKR\'s vol shocks), worst loss = requirement, '
                   'broad-index classes offset at 90%, initial = 110% of maintenance. Futures are not Portfolio Margin products: exchange SPAN / IBKR house margin, '
                   + ('from IBKR\'s commodities-segment requirement (one figure for the segment; IBKR gives no per-contract split). ' if IBK else 'from IBKR\'s own what-if. ') +
                   f'As of <b>{pmm["asof"]}</b>' + (f' (IBKR sync {IBK.get("asof")})' if IBK else f' (futures what-if {pmm.get("whatif_asof") or "n/a"})') + '. <b>To confirm when the account is live:</b> RSP / IWD as high-cap broad-based; the concentration test\'s direction.</div>'
                   + more(tbl(["Trade", "Margin basis", "PM maint.", "PM initial", "% NAV", "Reg T today"], pm_tbl)), wide=True)
            + "</div>")
    else:
        cap_pane = '<div class="rk-card">Portfolio Margin model not built yet &mdash; run <b>pm_margin.py</b>.</div>'

    # ── Exposure & Stress ──
    themes = [t for t in X.get("themes", [])]
    th = hbars([(t["theme"], t["gross_pct"], WARN if (t["gross_pct"] >= 20 and t["theme"] != "Other") else TEAL, None,
                 f'{t["gross_pct"]}% <tspan fill="{MUTED}" font-weight="400">net {t["net_pct"]:+}%</tspan>') for t in themes],
               fmt=lambda v: f"{v}%", threshold=20, thr_lbl="20% flag", label_w=150, VW=128)
    th_tbl = "".join(f'<tr><td class="pos">{esc(t["theme"])}</td><td class="num">{t["gross_pct"]}%</td><td class="num">{t["net_pct"]:+}%</td>'
                     f'<td class="l dim" style="white-space:normal;text-align:left">{esc(", ".join(t["names"]))}</td></tr>' for t in themes)
    sc = diverging([(s["name"], s["pnl"] / nav * 100) for s in X["scenarios"]], fmt=lambda v: f"{v:+.2f}%")
    sc_tbl = "".join(f'<tr><td class="pos">{esc(s["name"])}</td><td class="num">{money(s["pnl"], True)}</td><td class="num">{s["pnl"]/nav*100:+.2f}%</td></tr>' for s in X["scenarios"])
    cls_x = hbars([(k, v, {"Equity": "#58a6ff", "Options": "#bc8cff", "Futures": "#56d4c0"}.get(k, TEAL), None, f'{v/nav*100:.0f}%') for k, v in X["by_class"].items()])
    feeds = hbars([(f["feed"], f["gross"], TEAL, None, f'{f["gross_pct"]}% &#183; {money(f["gross"])}') for f in X.get("by_feed", [])], W=1100, label_w=200, VW=140)
    ls = capital_bar(nav * 1.5, [("Long", X.get("long", 0), UP), ("Short", X.get("short", 0), DN)], [], free=False)
    exp_pane = ('<div class="rk-grid">'
        + card("Long vs short", f'Gross {X["gross_pct"]}% of NAV on the cash basis (futures at margin), net {X["net_pct"]}%. Scale = 150% of NAV.',
               ls + mini([(f'{X.get("long_pct", 0)}%', "long", UP), (f'{X.get("short_pct", 0)}%', "short", DN), (f'{X["net_pct"]}%', "net", None),
                          (f'{X["conc_pct"]}%', "largest position", WARN)]) + f'<div class="rk-note">Largest: {esc(X["conc_name"])}</div>')
        + card("Stress scenarios", "Estimated 1-day book impact, % of NAV: equity via SPY beta, commodities on futures notional, rates on duration.",
               sc + mini([(f'-{X["var95_pct"]}%', "95% VaR", WARN), (f'-{X["var99_pct"]}%', "99% VaR", WARN), (f'-{X["hvar99_pct"]}%', "99% VaR hist", WARN)])
               + more(tbl(["Scenario", "P&amp;L", "% NAV"], sc_tbl)))
        + card("Theme concentration", "Gross % of NAV per theme; amber past the 20% flag (Desk flags it too). One bet wearing several tickers.", th
               + more(tbl(["Theme", "Gross", "Net", "Names"], th_tbl), "Show the names"))
        + card("Exposure by asset class", "Cash basis for equities and options, margin for futures.", cls_x)
        + card("Exposure by research feed", "Where the book's gross comes from &mdash; pair with the feed P&amp;L in Trade Stats.", feeds, wide=True)
        + "</div>")

    # ── Performance ──
    perf_pane = ('<div class="rk-grid">'
        + card("Equity curve", f'Cumulative P&amp;L {money(P["cum_pnl"], True)} ({P["cum_ret"]}% of {money(nav)}) over {P["days"]} trading days.',
               mini([(f'{P["sharpe"]}', f'Sharpe &plusmn;{P["sharpe_se"]}', TEAL), (f'{P["sortino"]}', "Sortino", TEAL), (money(P["avg_day"], True), "avg day", None),
                     (f'{P["up_days"]}%', "up days", UP), (f'{P["slug_d"]}', "slugging (daily)", TEAL),
                     (f'{money(P["best"], True)} / {money(P["worst"], True)}', "best / worst day", None)]) + H["curve_svg"](riskm["eq_x"], riskm["eq_y"], "cumulative P&L"), wide=True)
        + card("Rolling 10-day Sharpe", f'Consistency, not one number: the headline {P["sharpe"]} carries a &plusmn;{P["sharpe_se"]} standard-error band on {P["days"]} days.',
               H["roll_svg"](P["roll_x"], P["roll_y"]), wide=True)
        + card("P&amp;L by trading day of the month", "Each bar is the Nth trading day of the month, stacked by month.",
               H["stack_svg"](riskm["dom"]["days"], riskm["dom"]["months"], riskm["dom"]["stacks"]), wide=True)
        + "</div>")

    # ── Drawdown & Banked ──
    cmo = "".join(f'<tr><td class="pos">{r["m"]}</td><td class="num">{r["n"]}</td><td class="num">{r["win"]}%</td><td class="num"><b>{money(r["total"], True)}</b></td></tr>'
                  for r in C.get("by_month", []))
    dd_pane = ('<div class="rk-grid">'
        + card("Underwater &mdash; marked book", f'Distance below the high-water mark. Max {DDp["max_pct"]}% ({money(-DDp["max"])}, {DDp.get("peak_t", "")[5:]} &rarr; {DDp.get("trough_t", "")[5:]}); '
               f'peaks must hold {DDp.get("sustain_min", 30)} min so mismark spikes are excluded.',
               mini([(f'{DDp["cur_pct"]}%', "now", DN if DDp["cur"] else None), (f'{DDp["max_pct"]}%', "max", DN), (f'{DDp["calmar"]}', "Calmar", TEAL)])
               + H["curve_svg"](riskm["uw_x"], riskm["uw_y"], "below high-water"), wide=True)
        + (card("Banked vs marked", f'Teal = kept (completed exits only); thin line = mark-to-market; amber band = open P&amp;L still at risk (widest {money(C.get("ov_gap_max", 0), True)}).',
                mini([(money(C.get("total", 0), True), "banked", UP), (money(C.get("open_at_risk", 0), True), "at risk", WARN), (f'{C.get("win", 0)}%', "win (completed)", UP),
                      (str(H["slug_disp"](C.get("slug"))), "slugging", TEAL), (money(C.get("exp", 0), True), "expectancy / trade", None)])
                + H["overlay_svg"](C.get("ov_x", []), C.get("ov_marked", []), C.get("ov_banked", [])), wide=True)
           + card("Give-back of banked P&amp;L", f'Max {money(-C.get("maxdd", 0))}; worst run {C.get("worst_streak", 0)} losers in a row.', H["curve_svg"](C.get("x", []), C.get("uw", []), "give-back"))
           + card("Completed trades in sequence", "One bar per closed trade in exit order; hover for name and realized.", H["seq_svg"](C.get("seq", []))
                  + more(tbl(["Month (exit)", "Completed", "Win", "Banked"], cmo), "Show by month"))
           if C else "")
        + "</div>")

    # ── Trade Stats ──
    sl = "".join(f'<tr><td class="pos">{r["cls"]}</td><td class="num">{r["n"]}</td><td class="num">{r["win"]}%</td><td class="num">{H["slug_disp"](r.get("slug", 0))}</td>'
                 f'<td class="num">{money(r["avg"], True)}</td><td class="num">{money(r["total"], True)}</td></tr>' for r in T["by_sleeve"])
    st = "".join(f'<tr><td class="pos">{r["s"]}</td><td class="num">{r["n"]}</td><td class="num">{r["win"]}%</td><td class="num">{H["slug_disp"](r.get("slug", 0))}</td>'
                 f'<td class="num">{money(r["exp"], True)}</td><td class="num">{money(r["total"], True)}</td></tr>' for r in T["strat"])
    strat_bars = hbars([(r["s"], r["total"], UP if r["total"] >= 0 else DN, None, money(r["total"], True)) for r in sorted(T["strat"], key=lambda r: -r["total"])])
    ts_pane = ('<div class="rk-grid">'
        + card("P&amp;L per exit fill", f'{T["n"]} fills (a trade trimmed four times counts four). Win rate and slugging are read as a pair.',
               mini([(f'{T["win"]}%', "win rate", UP), (f'{T["slug"]}', "slugging", TEAL), (money(T["exp"], True), "expectancy / fill", None),
                     (f'{T["skew"]} / {T["kurt"]}', "skew / kurtosis", None), (f'{money(T["big_win"], True)} / {money(T["big_loss"], True)}', "largest win / loss", None)])
               + H["hist_svg"](T["hist"]), wide=True)
        + card("Which strategies earn it", "Realized P&amp;L by strategy.", strat_bars + more(tbl(["Strategy", "Fills", "Win", "Slug", "Expectancy", "Total"], st)))
        + card("By sleeve", "Realized P&amp;L by asset sleeve.",
               hbars([(r["cls"], r["total"], UP if r["total"] >= 0 else DN, None, money(r["total"], True)) for r in T["by_sleeve"]])
               + more(tbl(["Sleeve", "Fills", "Win", "Slug", "Avg", "Total"], sl)))
        + card("Win rate &times; slugging", "Credit spreads live bottom-right (many small wins), directional sleeves top-left (few big wins). A sleeve drifting out of its box is the early warning.",
               H["quad_svg"](T["strat"], "s"), wide=True)
        + card("Research feed attribution", "Banked = completed trades; open = still marked. Weight the Radar toward the feeds that bank.", H["feed_table"], wide=True)
        + "</div>")

    tabs = [("capital", "Capital &amp; Margin", cap_pane), ("exposure", "Exposure &amp; Stress", exp_pane), ("perf", "Performance", perf_pane),
            ("dd", "Drawdown &amp; Banked", dd_pane), ("stats", "Trade Stats", ts_pane)]
    tabbar = '<div class="rk-tabs" role="tablist">' + "".join(
        f'<button role="tab" data-t="{k}" aria-selected="{"true" if i == 0 else "false"}" aria-controls="rk-{k}">{lab}</button>' for i, (k, lab, _) in enumerate(tabs)) + "</div>"
    panes = "".join(f'<div class="rk-pane" id="rk-{k}" role="tabpanel"{"" if i == 0 else " hidden"}>{body}</div>' for i, (k, _, body) in enumerate(tabs))
    head = (f'<div class="hero" style="padding:12px 20px"><div><div class="hl">Trading Risk Model</div>'
            f'<div class="hv" style="font-size:26px">Are we paid for the risk we take?</div></div>'
            f'<div class="hstat" style="margin-left:auto"><span class="v" style="font-size:13px">as of {riskm["asof"]}</span><span class="s">carved from Grant, <i>Trading Risk</i></span></div></div>')
    return CSS + head + f'<div class="rk-strip">{strip}</div>' + tabbar + panes + JS
