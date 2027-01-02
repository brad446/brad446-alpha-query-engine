"""
AlphaQuery for Advisors — the RIA product surface
=================================================
A stripped-back, client-appropriate view of the platform: Market Pulse, the
Studies Library, the Factor Weekly, Sector Compass, etc. Self-contained chrome
(NOT the trader nav); the execution/blotter/scanner engine stays hidden. E.g.:
  advisor.html          home / value prop
  advisor_pulse.html    a co-brandable Market Pulse brief
  advisor_factors.html  the Cross-Asset & Factor Weekly (wraps factor_weekly.py)
"""
import sys, json
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import _fmt_stamp, _fmt_date
from advisor_format import ORD_JS, ma_phrase, ordinal, ordinal_suffix, signed_pct, xaw_pdf_for_issue, xaw_year
from advisor_editorial import (
    EDITORIAL_CSS, daily_page_body, home_card, jump_card, load_editorials, publish_articles,
)
import pandas as pd

WEB = Path(__file__).parent / "web"
# A Daily Note is on file only when editorials/ holds one. See editorials/README.md.
# An empty folder is not a page in the nav. The recorder does not publish this page.
_EDITORIALS = load_editorials()
DAILY_NOTES = bool(_EDITORIALS)
NAVY, CREAM, GOLD, INK = "#0E2340", "#FAF7F0", "#B8935A", "#1A1508"
# Gold and muted labels on cream failed 4.5:1. These keep the look and pass.
LABEL, MUTED = "#7A5A28", "#5C5346"
# Owner-supplied contact. No published price.
CONTACT_EMAIL = "info@alphaquery.net"
updated = _fmt_stamp()

# live bits
try:
    sb = json.loads((WEB / "data" / "stretch_screen.json").read_text(encoding="utf-8"))
except Exception:
    sb = {"by_ma": {}, "top": None}
n_ext = sum(len(v) for v in sb.get("by_ma", {}).values())
try:
    mh = json.loads((WEB / "data" / "market_health.json").read_text(encoding="utf-8"))
except Exception:
    mh = {}
# ── shared live-health values (used by Market Pulse; Risk Lens page retired) ───
part = (mh.get("participation") or {}).get("200")
uni = mh.get("universe", 100)
above = mh.get("spx_above200")
d200 = mh.get("spx_d200")
ne = mh.get("n_extremes", n_ext)
lo = mh.get("n_ext_lo", 0)
hi = mh.get("n_ext_hi", 0)
part_s = str(part) if part is not None else "—"
# signed_pct puts the sign in the format, so a down tape is "-3.8%" and never "+-3.8%".
d200s = signed_pct(d200) if d200 is not None else "—"
# Sentences need the word: "3.8% below its 200-day", not "-3.8% its 200-day".
d200_rel = ma_phrase(d200) if d200 is not None else None
c10 = mh.get("conc_top10")
c1 = mh.get("conc_top1")
cnames = mh.get("conc_names") or []
c10s = ("%.0f%%" % c10) if c10 is not None else "near-record"
try:
    sc = json.loads((WEB / "data" / "sector_compass.json").read_text(encoding="utf-8"))
except Exception:
    sc = {"adds": [], "trims": [], "sectors": []}
_sec_lo = [r for r in sc.get("sectors", []) if r["pct"] <= 25]
_sec_hi = [r for r in sc.get("sectors", []) if r["pct"] >= 75]
sec_lo_s = ", ".join(f'{r["name"]} ({r["t"]})' for r in _sec_lo[:3]) or "no sector stands out as washed-out"
sec_hi_s = ", ".join(f'{r["name"]} ({r["t"]})' for r in _sec_hi[:3]) or "no sector stands out as extended"
# One stamp, same place, on every advisor page. Compass date when the build has one.
ASOF = sc.get("asof") or mh.get("asof") or updated

# ── the auto-written house view (one advisor-ready sentence) ──────────────────
_ow = ", ".join(r["name"] for r in _sec_lo[:3])
_uw = ", ".join(r["name"] for r in _sec_hi[:3])
_segs = []
if _ow: _segs.append(f'<b style="color:#7FE0A0">Overweight</b> {_ow}')
if _uw: _segs.append(f'<b style="color:#F5A9A0">Underweight</b> {_uw}')
_hv_core = " &nbsp;·&nbsp; ".join(_segs) if _segs else "Balanced across sectors — nothing at an actionable extreme"
hv_sentence = _hv_core + f' &nbsp;·&nbsp; and diversify away from the concentrated top of the index (top 10 &asymp; {c10s}).'
def house_banner(margin="0 0 16px"):
    return ""   # "From the desk" banner removed 2026-08-16
import glob, os, html as _html
try:
    _man = json.loads((WEB / "studies" / "_manifest.json").read_text(encoding="utf-8"))
except Exception:
    _man = {}
_pdfs = sorted(os.path.basename(p) for p in glob.glob(str(WEB / "studies" / "*.pdf")))
n_studies = max(len(_pdfs), len(_man) if isinstance(_man, dict) else 0)

CSS = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,Segoe UI,sans-serif;background:{CREAM};color:{INK};font-size:15px;line-height:1.6}}
a{{color:{NAVY};text-decoration:none}} a:hover{{text-decoration:underline}}
.top{{background:{NAVY};color:#fff}}
.top .in{{max-width:1080px;margin:0 auto;padding:14px 22px;display:flex;align-items:center;gap:22px;flex-wrap:wrap}}
.brand{{font-size:17px;font-weight:800;letter-spacing:.2px;color:#fff}}
.brand .aq{{color:{GOLD}}}
.asof{{margin-left:auto;font-size:12px;font-weight:600;color:#AEBBCE;white-space:nowrap}}
.nav{{display:flex;gap:8px 16px;flex-wrap:wrap;justify-content:flex-end}}
.nav a{{color:#D7DEE8;font-size:13.5px;font-weight:600}} .nav a:hover{{color:#fff;text-decoration:none}} .nav a.on{{color:{GOLD}}}
.navtog{{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none}}
.navbtn{{display:none;align-items:center;gap:8px;margin-left:12px;background:transparent;border:1px solid #7C8AA0;color:#fff;border-radius:8px;padding:8px 12px;font:inherit;font-weight:700;font-size:13px;cursor:pointer}}
.navbtn .bars{{display:block;width:16px;height:2px;background:#fff;box-shadow:0 5px 0 #fff,0 -5px 0 #fff}}
.wrap{{max-width:1080px;margin:0 auto;padding:30px 22px 40px}}
.hero{{padding:46px 0 30px;border-bottom:1px solid #E6DDCB}}
.hero h1{{font-size:40px;line-height:1.12;font-weight:800;letter-spacing:-.5px;max-width:16ch}}
.hero p{{font-size:17px;color:#4A4030;margin-top:14px;max-width:60ch}}
.kick{{font-size:12px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;color:{LABEL}}}
.cta{{display:inline-block;margin-top:22px;background:{NAVY};color:#fff;font-weight:700;font-size:14px;padding:12px 22px;border-radius:7px}}
.cta:hover{{background:#16325c;text-decoration:none}} .cta.g{{background:{GOLD};color:{INK};margin-left:8px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:18px;margin:30px 0}}
.card{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:22px}}
.card .t{{font-size:12px;font-weight:800;letter-spacing:1px;text-transform:uppercase;color:{LABEL}}}
.card h3{{font-size:19px;font-weight:800;margin:5px 0 8px}}
.card p{{font-size:14px;color:#4A4030}}
.card .lk{{display:inline-block;margin-top:12px;font-weight:700;font-size:13.5px;color:{NAVY}}}
.sec{{margin:40px 0}}
.sec h2{{font-size:26px;font-weight:800;letter-spacing:-.3px;margin-bottom:6px}}
.sec .sub{{color:#6A5F4A;font-size:15px;margin-bottom:18px;max-width:66ch}}
.rowline{{display:flex;gap:16px;flex-wrap:wrap;margin-top:14px}}
.stat{{background:#fff;border:1px solid #E6DDCB;border-radius:10px;padding:16px 18px;flex:1;min-width:170px}}
.stat .n{{font-size:26px;font-weight:800;color:{NAVY}}} .stat .l{{font-size:12.5px;color:#6A5F4A;margin-top:2px}}
.how{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;margin-top:8px}}
.step{{background:#fff;border:1px solid #E6DDCB;border-radius:10px;padding:18px}}
.step .num{{width:28px;height:28px;border-radius:50%;background:{NAVY};color:#fff;font-weight:800;display:flex;align-items:center;justify-content:center;font-size:14px}}
.step h4{{font-size:15px;font-weight:800;margin:10px 0 4px}} .step p{{font-size:13px;color:#4A4030}}
.foot{{border-top:1px solid #E6DDCB;margin-top:44px;padding:22px 0;color:{MUTED};font-size:12px;line-height:1.7}}
.discl{{background:#F3ECDD;border-left:3px solid {GOLD};border-radius:0 8px 8px 0;padding:12px 16px;font-size:12px;color:#6A5F4A;margin-top:16px}}
/* brief */
.brief{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:0;overflow:hidden}}
.brief .mast{{background:{NAVY};color:#fff;padding:20px 26px;display:flex;justify-content:space-between;align-items:flex-end;flex-wrap:wrap;gap:10px}}
.brief .mast .co{{border:1px dashed #7C8AA0;color:#AEBBCE;font-size:12px;padding:8px 14px;border-radius:6px}}
.brief .mast h2{{font-size:24px;font-weight:800;color:#fff}} .brief .mast .d{{color:{GOLD};font-size:13px;font-weight:700}}
.brief .body{{padding:24px 26px}}
.bsec{{padding:16px 0;border-bottom:1px solid #EFE7D6}} .bsec:last-child{{border-bottom:none}}
.bsec .h{{font-size:12px;font-weight:800;letter-spacing:1px;text-transform:uppercase;color:{LABEL};margin-bottom:5px}}
.bsec .lead{{font-size:16px;font-weight:700;color:{INK};margin-bottom:4px}}
.bsec p{{font-size:14px;color:#4A4030}}
/* gauges */
.gauges{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px}}
.gauge{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:18px;border-top:4px solid #ccc}}
.gauge.red{{border-top-color:#B22222}} .gauge.amber{{border-top-color:#C88A00}} .gauge.green{{border-top-color:#1B7A43}}
.gauge .lab{{font-size:12px;font-weight:800;letter-spacing:.6px;text-transform:uppercase;color:#6A5F4A}}
.gauge .rd{{font-size:20px;font-weight:800;margin:4px 0 4px}}
.gauge.red .rd{{color:#B22222}} .gauge.amber .rd{{color:#B5730B}} .gauge.green .rd{{color:#1B7A43}}
.gauge p{{font-size:13px;color:#4A4030}}
@media(max-width:640px){{.hero h1{{font-size:30px}}}}
@media(max-width:820px){{
  .navbtn{{display:inline-flex}}
  .asof{{order:3;flex:1 0 100%;margin:2px 0 0}}
  .nav{{display:none;order:4;flex:1 0 100%;flex-direction:column;gap:0;margin:0;padding:4px 0 6px;border-top:1px solid #23406b}}
  .nav a,.nav summary{{display:block;padding:11px 2px;border-bottom:1px solid rgba(255,255,255,.08);font-size:15px}}
  .navtog:checked ~ .nav{{display:flex}}
  .navtog:focus-visible + .navbtn{{outline:2px solid {GOLD};outline-offset:2px}}
}}
/* ---- tenant / co-branding (driven by window.__TENANT, default = AlphaQuery gold) ---- */
:root{{--accent:{GOLD}}}
.brand .firm{{color:var(--accent);font-weight:800}}
.brand .pw{{font-weight:500;color:#AEBBCE;font-size:12px;letter-spacing:.2px}}
.brand .pw .aq{{color:{GOLD}}}
.nav a.on{{color:var(--accent)}}
#foot-prepared b{{color:var(--accent)}}
/* client PDF handout */
.pdfbtn{{display:inline-flex;align-items:center;gap:6px;font-size:12px;font-weight:700;padding:7px 13px;border:1px solid #D8CBAF;background:#fff;color:{NAVY};border-radius:8px;cursor:pointer}}
.pdfbtn:hover{{border-color:var(--accent);color:var(--accent)}}
.print-only{{display:none}}
@media print{{
  @page{{margin:14mm}}
  body>*:not(.wrap),.foot,.stsearch,.sthcard,.stchips,.stboard,.stglos,.pdfbtn,.sthd,.stmatabs,.stintro{{display:none!important}}
  body{{background:#fff;font-size:12px}}
  .wrap{{padding:0;max-width:100%}}
  .print-only{{display:block}}
  #stdetail{{break-inside:avoid}}
  .stfwd,.stchart-wrap{{break-inside:avoid}}
  a[href]:after{{content:""}}
}}
.phead{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2px solid var(--accent);padding-bottom:10px;margin-bottom:16px}}
.phead .pf{{font-size:20px;font-weight:800;color:{NAVY}}}
.phead .pmeta{{font-size:12px;color:#6A5F4A;text-align:right;line-height:1.5}}
.pfoot{{border-top:1px solid #E6DDCB;margin-top:18px;padding-top:10px;font-size:12px;color:{MUTED};line-height:1.5}}
a:focus-visible,button:focus-visible,summary:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{{outline:2px solid {NAVY};outline-offset:2px}}
.nav a:focus-visible,.nav summary:focus-visible,.navbtn:focus-visible,.brand:focus-visible{{outline:2px solid {GOLD};outline-offset:2px}}
.navdrop{{position:relative}}
.navdrop summary{{list-style:none;cursor:pointer;color:#D7DEE8;font-size:13.5px;font-weight:600}}
.navdrop summary::-webkit-details-marker{{display:none}}
.navdrop[open] summary,.navdrop summary:hover{{color:#fff}}
.navdrop .drop{{display:flex;flex-direction:column;gap:2px;position:absolute;top:calc(100% + 8px);left:0;min-width:200px;background:#122c4f;border:1px solid #23406b;border-radius:8px;padding:8px;z-index:20}}
.navdrop .drop a{{display:block;padding:8px 10px;border-radius:6px}}
.navdrop .drop a:hover{{background:#0E2340;text-decoration:none}}
.navcta{{background:{GOLD};color:{INK}!important;border-radius:7px;padding:7px 12px}}
.navlogin{{border:1px solid #7C8AA0;border-radius:7px;padding:7px 12px}}
.table-scroll{{overflow-x:auto;-webkit-overflow-scrolling:touch;max-width:100%}}
.table-scroll table th:first-child,.table-scroll table td:first-child{{position:sticky;left:0;background:#fff;z-index:1}}
.scrollhint{{display:none;font-size:12px;color:{MUTED};margin:0 0 8px}}
.hero.land h1{{max-width:22ch}}
.todo{{background:#F3ECDD;border:1px dashed {LABEL};border-radius:8px;padding:12px 14px;font-size:14px;color:{INK}}}
.faq details{{background:#fff;border:1px solid #E6DDCB;border-radius:10px;padding:12px 16px;margin:0 0 10px}}
.faq summary{{cursor:pointer;font-weight:700;color:{NAVY}}}
.faq p{{margin-top:8px;color:#4A4030}}
@media(max-width:820px){{
  .navdrop .drop{{position:static;border:none;background:transparent;padding:0 0 6px 10px;min-width:0}}
  .navcta,.navlogin{{display:block;width:100%;text-align:center;margin:8px 0 0;box-sizing:border-box}}
}}
@media(max-width:720px){{
  .scrollhint{{display:block}}
  .wrap{{padding-left:16px;padding-right:16px}}
  body{{overflow-x:hidden}}
}}
"""

# Applies per-firm branding at runtime from window.__TENANT (injected by web/_worker.js).
# Default (no tenant / master) leaves the AlphaQuery look untouched.
TENANT_JS = r"""
(function(){
  try{
    var T=window.__TENANT||{}, firm=(T.firm||'').trim(), mode=T.mode||'master',
        accent=(T.accent||'').trim(), logo=(T.logo||'').trim();
    function esc(s){return String(s).replace(/[&<>"]/g,function(c){return({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c];});}
    if(accent){document.documentElement.style.setProperty('--accent',accent);}
    var brand=document.querySelector('.brand');
    if(brand&&firm){
      var mark=logo?'<img src="'+esc(logo)+'" alt="'+esc(firm)+'" style="height:24px;vertical-align:middle">':'<span class="firm">'+esc(firm)+'</span>';
      brand.innerHTML = (mode==='whitelabel') ? mark : mark+' <span class="pw">powered by Alpha<span class="aq">Query</span></span>';
    }
    if(accent){var top=document.querySelector('.top');if(top)top.style.borderBottom='3px solid '+accent;}
    var fn=document.getElementById('foot-name');
    if(firm&&mode==='whitelabel'&&fn)fn.textContent=firm;
    var fp=document.getElementById('foot-prepared');
    if(firm&&fp)fp.innerHTML=' · Prepared for the clients of <b>'+esc(firm)+'</b>';
    var hf=document.getElementById('homeForFirm');
    if(hf&&firm)hf.textContent=' · for '+firm;
    window.__brandFirm=firm; window.__brandMode=mode;
    window.__brandLine=firm?(mode==='whitelabel'?firm:firm+'  ·  powered by AlphaQuery'):'AlphaQuery for Advisors';
  }catch(e){}
})();
"""

def _scope_tables(body):
    """Give every header cell a scope so a screen reader can name the column."""
    import re
    return re.sub(r"<th(?![^>]*\bscope=)", '<th scope="col"', body)


def chrome(active, title, body, sub="", asof=None, marketing=False):
    groups = [
        ("today", "Today", "advisor_today.html", None),
        ("markets", "Markets", None, [
            ("factors", "Factor Weekly", "advisor_factors.html"),
            ("credit", "Credit Lens", "advisor_credit.html"),
            ("compass", "Sector Compass", "advisor_sectors.html"),
            ("rrg", "RRG", "advisor_rrg.html"),
            ("board", "The Board", "advisor_board.html"),
            ("stretch", "Stretch History", "advisor_stretch.html"),
        ]),
        ("research", "Research", None, [
            ("daily", "Daily Note", "advisor_daily.html"),
            ("studies", "Research Library", "advisor_studies.html"),
            ("analog", "Oil Shock Analog", "advisor_analog.html"),
        ]),
        ("tools", "Tools", None, [
            ("lab", "Idea Lab", "advisor_idea_lab.html"),
            ("pairs", "Spread Lab", "advisor_pairs.html"),
        ]),
        ("method", "Method", "advisor_method.html", None),
    ]
    if not DAILY_NOTES:
        groups = [
            (key, label, href, None if kids is None else [k for k in kids if k[0] != "daily"])
            for key, label, href, kids in groups
        ]
    child_keys = {kid[0] for _, _, _, kids in groups if kids for kid in kids}
    nav_bits = []
    for key, label, href, kids in groups:
        on = active == key or active in ({k[0] for k in kids} if kids else set())
        if kids:
            links = "".join(
                f'<a href="{h}"{" class=on" if a == active else ""}>{t}</a>' for a, t, h in kids
            )
            nav_bits.append(
                f'<details class="navdrop{" on" if on else ""}"><summary>{label}</summary>'
                f'<div class="drop">{links}</div></details>'
            )
        else:
            nav_bits.append(f'<a href="{href}"{" class=on" if on else ""}>{label}</a>')
    nav_bits.append('<a class="navlogin" href="/__gate?next=/advisor_today.html">Advisor login</a>')
    nav_bits.append('<a class="navcta" href="advisor.html#request">Request access</a>')
    nav = "".join(nav_bits)
    stamp = asof or ASOF
    robots = "index, follow" if marketing else "noindex, nofollow, noarchive"
    desc = ("Institutional-grade market research, in language you can take into a client meeting."
            if marketing else
            "AlphaQuery for Advisors — market research for financial professionals.")
    body = _scope_tables(body)
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<meta name="description" content="{desc}">
<meta name="robots" content="{robots}">
<link rel="icon" href="favicon.ico" sizes="any">
<link rel="icon" href="favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="favicon.png">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:image" content="og-advisors.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{desc}">
<meta name="twitter:image" content="og-advisors.png">
<style>{CSS}</style>
<script>__ORD_JS__</script></head><body>
<div class="top"><div class="in"><a href="advisor.html" class="brand" style="text-decoration:none">Alpha<span class="aq">Query</span> <span style="font-weight:500;color:#AEBBCE;font-size:13px">for Advisors</span></a>
<input type="checkbox" id="navtog" class="navtog" aria-label="Open the menu">
<label for="navtog" class="navbtn"><span class="bars" aria-hidden="true"></span> Menu</label>
<span class="asof">As of {stamp}</span>
<nav class="nav" aria-label="Advisors">{nav}</nav></div></div>
<div class="wrap">{body}
<div class="foot"><b id="foot-name">AlphaQuery Intelligence</b><span id="foot-prepared"></span> · Research for financial professionals. <b>Educational market context — not investment advice</b>,
not a recommendation, and not an offer to buy or sell any security. Figures describe published prices and the current reading; they are not a forecast and not a model portfolio. Past performance does not
guarantee future results. As of {stamp}.</div>
</div>__TENANT_SCRIPT__</body></html>"""
    return html.replace("__ORD_JS__", ORD_JS).replace("__TENANT_SCRIPT__", "<script>" + TENANT_JS + "</script>")

# ── HOME — a living, branded market read (leads with today's real numbers) ────
_HP = mh.get("participation") or {}
_hb21 = _HP.get("21"); _hb200 = _HP.get("200")
_hb21s = f"{_hb21}%" if _hb21 is not None else part_s + "%"
_hb200s = f"{_hb200}%" if _hb200 is not None else part_s + "%"
if _hb21 is not None and _hb200 is not None:
    if _hb21 >= _hb200 + 3:   _hbword, _hbcol = "broadening", "#1B7A43"
    elif _hb21 <= _hb200 - 3: _hbword, _hbcol = "thinning", "#B22222"
    else:                     _hbword, _hbcol = "steady", "#1B7A43"
else:
    _hbword, _hbcol = "mixed", "#C88A00"
if d200 is not None and d200 > 0:
    _hregime, _hregcol = "constructive", "#1B7A43"
elif d200 is not None and d200 < 0:
    _hregime, _hregcol = "broken", "#B22222"
else:
    _hregime, _hregcol = "at the line", "#C88A00"
# adaptive one-line market call
if d200 is not None and d200 > 0 and _hbword == "thinning":
    _home_h1 = "The trend holds — but breadth is thinning."
    _home_p  = (f"The S&amp;P is still <b>{d200_rel}</b> its 200-day, yet fewer names are carrying it "
                f"(<b>{_hb21s}</b> above the 21-day vs <b>{_hb200s}</b> above the 200-day). The quieter risk is "
                f"concentration — the ten largest are <b>{c10s}</b> of the index. Stay invested; lean toward the "
                f"broader, lagging parts of the market.")
elif d200 is not None and d200 > 0:
    _home_h1 = "Healthy tape. The real risk is concentration."
    _home_p  = (f"The primary trend is <b>constructive</b> (<b>{d200_rel}</b> the 200-day) with breadth "
                f"<b>{_hbword}</b> (<b>{_hb21s}</b> above the 21-day). The live risk isn't the tape — it's that the "
                f"ten largest companies now make up <b>{c10s}</b> of the S&amp;P. Own the market, but diversify "
                f"away from the crowded top.")
elif d200 is not None and d200 < 0:
    _home_h1 = "The primary trend has broken."
    _home_p  = (f"The S&amp;P sits <b>{d200_rel}</b> its 200-day and breadth is weak (<b>{_hb21s}</b> above the "
                f"21-day). A backdrop that rewards raising quality, trimming beta, and patience over hero trades.")
else:
    _home_h1 = "A market in the balance."
    _home_p  = (f"The S&amp;P is right at its 200-day with mixed participation (<b>{_hb21s}</b> above the 21-day). "
                f"Neither trend nor breadth is giving a clean signal — a time for discipline over conviction.")
_home_lo = ", ".join(f'{r["name"]}' for r in _sec_lo[:3]) or "Nothing deeply oversold"
_home_hi = ", ".join(f'{r["name"]}' for r in _sec_hi[:3]) or "Nothing at an extreme"
_ne_s = str(ne) if ne is not None else "—"
_daily_card = jump_card(_EDITORIALS)
_home_note = home_card(_EDITORIALS)

home_body = f"""
<div class="hero">
  <div class="kick">Your market read<span id="homeForFirm"></span> · {updated}</div>
  <h1>{_home_h1}</h1>
  <p>{_home_p}</p>
</div>

{_home_note}
<div class="sec" style="margin-top:26px">
  <h2 style="font-size:20px">Today&rsquo;s vital signs</h2>
  <div class="sub">The four readings that frame every client conversation right now — live, not last quarter&rsquo;s.</div>
  <div class="rowline">
    <div class="stat"><div class="n" style="color:{_hregcol}">{d200s}</div><div class="l">S&amp;P vs its 200-day — primary trend is <b>{_hregime}</b></div></div>
    <div class="stat"><div class="n" style="color:{_hbcol}">{_hb21s}</div><div class="l">above the 21-day (vs {_hb200s} above the 200-day) — breadth is <b>{_hbword}</b></div></div>
    <div class="stat"><div class="n" style="color:#B22222">{c10s}</div><div class="l">of the S&amp;P is the top 10 — concentration is the live risk</div></div>
    <div class="stat"><div class="n">{_ne_s}</div><div class="l">names at a statistical stretch ({lo} washed-out / {hi} extended)</div></div>
  </div>
</div>

<div class="sec">
  <h2>Where to look right now</h2>
  <div class="sub">Straight from today&rsquo;s data — where the odds and the crowding are, and the one-screen read.</div>
  <div class="grid">
    <div class="card" style="border-top:3px solid #1B7A43"><div class="t" style="color:#1B7A43">▼ Washed-out · potential adds</div><h3>{_home_lo}</h3>
      <p>Sectors oversold versus their own trend — statistically where the diversification setup is strongest right now.</p>
      <a class="lk" href="advisor_sectors.html">Open the Sector Compass →</a></div>
    <div class="card" style="border-top:3px solid {NAVY}"><div class="t" style="color:{NAVY}">Factor rotation · this week</div><h3>The Factor Weekly</h3>
      <p>Which style factors led and lagged across the full cross-asset sleeve — sized in each line&rsquo;s own volatility, not just raw returns.</p>
      <a class="lk" href="advisor_factors.html">Open the Factor Weekly →</a></div>
    <div class="card" style="border-top:3px solid {GOLD}"><div class="t" style="color:{LABEL}">The 60-second read</div><h3>The Board</h3>
      <p>Adds vs trims and the full sub-sector rotation map on one screen — the check before any client call.</p>
      <a class="lk" href="advisor_board.html">Open The Board →</a></div>
  </div>
</div>

<div class="sec">
  <h2>Jump into the desk</h2>
  <div class="how">
    <a class="step" href="advisor_stretch.html" style="text-decoration:none;color:inherit"><h4>Stretch History →</h4><p>Chart any name&rsquo;s distance from trend over five years — and what history says tends to follow from here.</p></a>
    <a class="step" href="advisor_factors.html" style="text-decoration:none;color:inherit"><h4>Factors →</h4><p>The Cross-Asset &amp; Factor Weekly — which tilts earned their keep, what was a genuinely big move, and how the year is stacking up.</p></a>
    {_daily_card}
    <a class="step" href="advisor_studies.html" style="text-decoration:none;color:inherit"><h4>Research Library →</h4><p>{n_studies}+ probability-based event studies — &ldquo;when this happens, here&rsquo;s what historically follows.&rdquo;</p></a>
  </div>
</div>

<div class="sec">
  <h2>And when a client asks something specific — <span style="color:{LABEL}">it becomes your research.</span></h2>
  <div class="sub">Send us the question — gold, small-caps, whatever they&rsquo;re worried about — and it comes back as a probability-based study with <b>your firm&rsquo;s name on it</b>, usually within a day. That&rsquo;s the part no big shop offers an advisor.</div>
</div>
"""


# Sample research PDF: reuse a file the build already publishes. Prefer the
# current Factor Weekly note; fall back to the Daily Note PDF.
def _sample_pdf_href():
    names = [p.name for p in WEB.glob("AQI-RN-*XAW-*.pdf")]
    issue = None
    asof = None
    note = WEB / "advisor_factors_note.html"
    if note.exists():
        import re as _re_sample
        text = note.read_text(encoding="utf-8")
        mi = _re_sample.search(r'"issue":\s*(\d+)', text)
        ma = _re_sample.search(r'"asof":\s*"([^"]+)"', text)
        issue = mi.group(1) if mi else None
        asof = ma.group(1) if ma else None
    pdf = xaw_pdf_for_issue(names, issue, xaw_year(asof)) if issue else None
    if pdf:
        return pdf, f"Factor Weekly issue {issue}"
    if _EDITORIALS and _EDITORIALS[0].pdf:
        note0 = _EDITORIALS[0]
        return f"editorials/{note0.id}/{note0.pdf}", note0.title
    if names:
        return sorted(names)[-1], "Factor Weekly"
    return "advisor_studies.html", "Research Library"


def landing_body():
    _sample_href, _sample_label = _sample_pdf_href()
    return f"""
<div class="hero land">
  <div class="kick">AlphaQuery for Advisors</div>
  <h1>Institutional-grade market research, in language you can take into a client meeting.</h1>
  <p>Daily notes, sector maps, and the Factor Weekly — written so an advisor can walk a client through the tape without a research desk in the room.</p>
  <a class="cta" href="#request">Request a demo</a>
  <a class="cta g" href="advisor_today.html">See sample research</a>
</div>

<div class="sec">
  <h2>Three reads advisors open first</h2>
  <div class="sub">Each one is a published research page. Open it, then decide whether the format belongs in your client work.</div>
  <div class="grid">
    <div class="card"><div class="t">Daily Note</div><h3>The morning editorial</h3>
      <p>A short written note on the tape, with exhibits and a PDF when one is on file.</p>
      <a class="lk" href="advisor_daily.html">Open the Daily Note →</a></div>
    <div class="card"><div class="t">Sector Compass</div><h3>Where the map is stretched</h3>
      <p>Sectors, sub-industries, and themes against their own stretch range — the map for a diversification conversation.</p>
      <a class="lk" href="advisor_sectors.html">Open the Sector Compass →</a></div>
    <div class="card"><div class="t">Factor Weekly</div><h3>Which tilts led this week</h3>
      <p>Cross-asset and factor leadership, relative strength, and the weekly grid.</p>
      <a class="lk" href="advisor_factors.html">Open the Factor Weekly →</a></div>
  </div>
</div>

<div class="sec">
  <h2>Sample research</h2>
  <div class="sub">A published PDF from the current research set. It is the product format, not a performance record.</div>
  <p><a class="cta" href="{_sample_href}" target="_blank" rel="noopener">Download {_sample_label} (PDF) →</a></p>
</div>

<div class="sec" id="founding">
  <h2>Founding firm access</h2>
  <div class="sub">Early firms help shape the delivered service. Pricing is not published on this page.</div>
  <p><a class="cta" href="#request">Contact us for founding-firm terms</a></p>
</div>

<div class="sec faq">
  <h2>Questions advisors ask</h2>
  <details open><summary>Who is this for?</summary><p>Financial professionals who need a market read they can take into a client meeting. It is educational research, not a model portfolio and not investment advice.</p></details>
  <details><summary>What do I get?</summary><p>The Daily Note, Sector Compass, Factor Weekly, Credit Lens, Stretch History, Idea Lab, and the rest of the Advisors desk. A firm login adds the firm’s name to the pages.</p></details>
  <details><summary>Can I see the research before a demo?</summary><p>Yes. The sample pages and the sample PDF on this site are the same format the delivered service uses.</p></details>
  <details><summary>Is this investment advice?</summary><p>No. Figures describe published prices and the current reading. They are not a forecast, not a recommendation, and not an offer to buy or sell any security.</p></details>
  <details><summary>How does a firm sign in?</summary><p>Use <a href="/__gate?next=/advisor_today.html">Advisor login</a> with the access code issued to the firm.</p></details>
</div>

<div class="sec" id="request">
  <h2>Request a demo</h2>
  <div class="sub">Tell us the firm name and what you want to see. The form opens a message to <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.</div>
  <form class="card" action="mailto:{CONTACT_EMAIL}" method="get">
    <input type="hidden" name="subject" value="AlphaQuery for Advisors demo request">
    <p style="margin-bottom:10px"><label for="rq-firm">Firm</label><br>
      <input id="rq-firm" name="firm" style="width:100%;padding:10px;border:1px solid #D8CBAF;border-radius:8px;font:inherit"></p>
    <p style="margin-bottom:10px"><label for="rq-name">Your name</label><br>
      <input id="rq-name" name="name" style="width:100%;padding:10px;border:1px solid #D8CBAF;border-radius:8px;font:inherit"></p>
    <p style="margin-bottom:10px"><label for="rq-note">What should the demo cover?</label><br>
      <textarea id="rq-note" name="body" rows="4" style="width:100%;padding:10px;border:1px solid #D8CBAF;border-radius:8px;font:inherit"></textarea></p>
    <button class="cta" type="submit" style="border:0;cursor:pointer">Request a demo</button>
  </form>
  <noscript><p class="sub" style="margin-top:12px">If the form does not open a complete message, write to <a href="mailto:{CONTACT_EMAIL}?subject=AlphaQuery%20for%20Advisors%20demo%20request">{CONTACT_EMAIL}</a> and include the firm name, your name, and what the demo should cover.</p></noscript>
  <script src="advisor_demo_form.js"></script>
</div>
"""

# ── THE METHOD — advisor-facing philosophy + per-instrument thinking ──────────
def _belief(n, head, body):
    return (f'<div class="mbelief"><div class="mbnum">{n}</div><div><h3>{head}</h3><p>{body}</p></div></div>')
def _instrument(tag, head, answers, why, read, isnot, client=None):
    return (f'<div class="mins"><div class="mih"><span class="mtag">{tag}</span><h3>{head}</h3></div>'
            f'<div class="migrid">'
            f'<div><div class="mil">What it answers</div><p>{answers}</p></div>'
            f'<div><div class="mil">Why we built it this way</div><p>{why}</p></div>'
            f'<div><div class="mil">How to read it</div><p>{read}</p></div>'
            f'<div><div class="mil">What it is <i>not</i></div><p>{isnot}</p></div>'
            f'</div></div>')

method_body = f"""
<div class="hero" style="padding-bottom:22px">
  <div class="kick">The method &middot; how we read the tape</div>
  <h1>The Method.</h1>
  <p>Every screen on this desk is an argument, not a number. Here is the argument &mdash; the four things we believe
  about markets, and how each instrument was built to express them. Read this once and every chip, band and
  percentile on the platform stops being decoration and starts being a case you can make to a client.</p>
</div>

<div class="sec">
  <h2>Four beliefs. Everything else is plumbing.</h2>
  <div class="mbeliefs">
    {_belief("1","Probability over prediction.","We don&rsquo;t forecast &mdash; we measure. No one knows what the market does next, but we <i>do</i> know, with real numbers, what has followed thousands of times from a given setup. So every read here is a base rate and a distribution, never a call. <b>&ldquo;When a name has been this stretched, the next 21 days ran +7% two times out of three&rdquo;</b> is a defensible sentence. &ldquo;This goes higher&rdquo; is not. We only make the defensible kind.")}
    {_belief("2","Judge everything against its own history &mdash; never a generic threshold.","&ldquo;70 is overbought,&rdquo; says the textbook. Overbought for <i>what?</i> A utility and a semiconductor don&rsquo;t share a nervous system. Every reading here is scored as a <b>percentile of that specific name&rsquo;s own five-year distribution</b> &mdash; so a 67 that&rsquo;s the 96th percentile for it is a genuine extreme, and a 67 that&rsquo;s the 40th is noise. We threw out the universal thresholds. They flatter the eye and lie to the portfolio.")}
    {_belief("3","Breadth is the foundation. Price is the symptom.","An index can rise while it rots underneath &mdash; a handful of names carrying a market that&rsquo;s quietly narrowing. So we start <i>under</i> the surface: what share of stocks sit above their own trend, across four horizons at once. When near-term participation runs ahead of the primary trend, the advance is broadening &mdash; the healthiest tape there is. When it rolls beneath, the index is standing on fewer and fewer shoulders. That&rsquo;s the pre-wobble tell, and you only see it if you read breadth <i>before</i> you read price.")}
    {_belief("4","Respect the extremes &mdash; the edges are where the edge is.","The middle of a distribution is a coin flip, and we don&rsquo;t trade coin flips. The information lives at the tails: washed-out enough that reversion has historically paid, or stretched enough that chasing has historically hurt. Every tool here is built to find those edges &mdash; and, just as important, to say plainly when nothing is at one. <b>&ldquo;Nothing actionable today&rdquo; is a real answer.</b> Most desks can&rsquo;t bring themselves to give it.")}
  </div>
</div>

<div class="sec">
  <h2>The instruments</h2>
  <div class="sub">Four beliefs, six expressions. Each answers a specific question &mdash; and each was built the way it was for a reason.</div>
  {_instrument("Stretch History","Distance from trend &mdash; and what history did next.",
    "How far has this name run from its own trend, and the last hundred times it was here, what followed?",
    "Distance from a moving average is old news. Pairing it with the <b>forward-return distribution conditioned on that exact level of stretch</b> is the part that matters. We don&rsquo;t just show you the rubber band &mdash; we show you what happened the prior times it was pulled this tight.",
    "The line is % above/below the 65-day trend; the shaded bands are &plusmn;2&sigma; of its own history; the dot is today. The snapback table beneath is the payoff &mdash; forward 5/10/21-day median, win rate and range, computed <i>only</i> from days it was as stretched as it is now.",
    "a timing trigger. A name can stay stretched for months. It&rsquo;s a base rate, not a buy button.",
    "&ldquo;It&rsquo;s not that tech is &lsquo;expensive&rsquo; &mdash; it&rsquo;s that it&rsquo;s more stretched from its own trend than 97% of the last five years, and here&rsquo;s what tended to follow.&rdquo;")}
  {_instrument("Sector Compass","Where&rsquo;s the setup &mdash; across the tools you actually allocate with.",
    "Which sectors and sub-sectors are washed-out (potential adds) vs extended (crowded) &mdash; and are they turning this week?",
    "The same stretch lens as the names, aimed at the 11 sectors, sub-sectors, factors and fixed income &mdash; because that&rsquo;s where an advisor actually tilts. The <b>1-week return</b> on every tile tells you whether a washed-out sector is already starting to turn.",
    "Percentile of each ETF&rsquo;s distance from trend &mdash; green &le; 25th (washed-out), red &ge; 75th (extended). The &ldquo;1w&rdquo; figure is the trailing five-day return, color-coded. Click any tile for its rolling-return history.",
    "a buy/sell list. It&rsquo;s where the odds and the crowding sit; sizing and timing stay yours.",
    "&ldquo;The diversification opportunity isn&rsquo;t a guess &mdash; Comm Services is oversold versus its own trend while Energy is crowded. That&rsquo;s where we lean.&rdquo;")}
  {_instrument("Peer-Relative RSI","Is a name&rsquo;s <i>outperformance</i> stretched?",
    "Is this name winning or losing versus its peers &mdash; and is that relative move at an extreme?",
    "Absolute RSI tells you if a <i>price</i> is stretched. We care about <i>relative</i> strength, so we run Wilder&rsquo;s RSI on the ratio of a name&rsquo;s cumulative return to a <b>leave-one-out basket of its peers</b> (cap-weighted for sectors, equal-weighted for sub-sectors) &mdash; then percentile it against its own history. A 67 RSI is nothing; a 67 at the 96th percentile of <i>relative</i> strength is a crowded leadership trade.",
    "RSI at 21 and 65 days on the relative line, each with its own percentile. High = outperforming and stretched; low = lagging and washed-out.",
    "a price call. A name&rsquo;s relative line can be at an extreme while its price does very little.",
    "&ldquo;Cloud isn&rsquo;t just up &mdash; it&rsquo;s outperforming its peer group about as hard as it ever has. We respect the strength, but we don&rsquo;t chase it here.&rdquo;")}
  {_instrument("RRG &mdash; Relative Rotation","Which way is leadership rotating?",
    "Is a sector leading, improving, weakening or lagging the S&P &mdash; and which direction is it headed?",
    "A snapshot of relative strength misses <i>direction</i>. RRG plots relative strength against its own momentum, with a tail, so you read rotation as <b>motion</b> &mdash; what&rsquo;s rotating in before it&rsquo;s obviously strong, and rolling over before it&rsquo;s obviously weak.",
    "X = relative strength vs the S&P (100 = on par); Y = the momentum of that strength. Leading (top-right), Improving (top-left, rotating in), Weakening (bottom-right, rolling over), Lagging (bottom-left). The tail is the path it took to get there.",
    "precise timing. Quadrants can whipsaw near the center. It&rsquo;s a map of flow, not an entry.",
    "&ldquo;Financials aren&rsquo;t the leader yet, but they&rsquo;re rotating in &mdash; improving relative momentum off a weak base. That&rsquo;s where early tilts live.&rdquo;")}
  {_instrument("The Board","The 60-second read.",
    "If I had one screen before a client call, what do I need to know?",
    "Everything above, synthesized. Adds vs trims, the rotation map, and the concentration read in one place &mdash; because the point of rigor is a <b>fast, confident answer</b>, not more tabs to open.",
    "Left: where the odds favor adding vs trimming. Right: the rotation picture. Top: the one-line house read of the tape.",
    "a portfolio. It&rsquo;s a disciplined starting point for judgment, not a substitute for it.",
    "The screen you glance at before you pick up the phone &mdash; so you&rsquo;re never caught flat-footed.")}
  {_instrument("The Research Library","When this happens, here&rsquo;s what historically follows.",
    "A client asked something specific &mdash; what does the data actually say?",
    "Every entry is an <b>event study</b>: define a trigger, measure the forward-return distribution across decades, report the base rate and the honest caveats. It&rsquo;s the archive of &lsquo;probability over prediction&rsquo; &mdash; and it&rsquo;s where your bespoke, co-branded questions become permanent research.",
    f"Searchable by theme across {n_studies}+ studies. Each one: the trigger, forward returns, win rate, base rate, and the caveats spelled out.",
    "a guarantee. Base rates are odds, not promises &mdash; and regimes change.",
    "&ldquo;You asked about concentration &mdash; here is every prior time the top ten got this large, and what the following year looked like.&rdquo;")}
</div>

<div class="sec">
  <h2>How they fit together</h2>
  <div class="sub">They&rsquo;re not six tools. They&rsquo;re one argument in four layers.</div>
  <div class="mflow">
    <div class="mfstep" style="border-top-color:{NAVY}"><div class="mfk">The floor</div><h4>Breadth</h4><p>Is the tape healthy or hollow? <span>The Board</span></p></div>
    <div class="mfstep" style="border-top-color:#1B7A43"><div class="mfk">The setup</div><h4>Stretch</h4><p>Where&rsquo;s the rubber band &mdash; name and sector? <span>Stretch History &middot; Sector Compass &middot; Peer-Relative RSI</span></p></div>
    <div class="mfstep" style="border-top-color:#C88A00"><div class="mfk">The flow</div><h4>Rotation</h4><p>Which way is leadership moving? <span>RRG</span></p></div>
    <div class="mfstep" style="border-top-color:{GOLD}"><div class="mfk">The base rate</div><h4>Studies</h4><p>When we&rsquo;ve been here before, what followed? <span>Research Library</span></p></div>
  </div>
  <div class="mflownote">Start at the floor, find the setup, check the flow, cite the base rate. That&rsquo;s the whole method &mdash; and <b>The Board</b> is all four on one screen.</div>
</div>

<div class="sec">
  <h2>What we won&rsquo;t pretend to do</h2>
  <div class="sub">Rigor means owning the limits. A desk that tells you what it can&rsquo;t do is one you can trust with what it can.</div>
  <div class="mdont">
    <div class="mditem"><b>We don&rsquo;t predict.</b> No price targets, no &ldquo;this goes higher.&rdquo; Base rates and distributions only.</div>
    <div class="mditem"><b>We don&rsquo;t time to the day.</b> Extremes can persist &mdash; a washed-out name can get more washed-out before it turns.</div>
    <div class="mditem"><b>We&rsquo;re not advice.</b> This is probability-based market context, not a recommendation, and no substitute for your judgment or a client&rsquo;s plan.</div>
    <div class="mditem"><b>Past isn&rsquo;t future.</b> Every base rate carries the caveat that regimes change &mdash; and we print that caveat, we don&rsquo;t bury it.</div>
  </div>
</div>
"""

METHOD_CSS = f"""<style>
.mbeliefs{{display:grid;gap:14px;margin-top:8px}}
.mbelief{{display:flex;gap:16px;background:#fff;border:1px solid #E6DDCB;border-left:4px solid {GOLD};border-radius:0 12px 12px 0;padding:18px 22px}}
.mbnum{{flex:0 0 auto;width:34px;height:34px;border-radius:50%;background:{NAVY};color:#fff;font-weight:800;display:flex;align-items:center;justify-content:center;font-size:16px}}
.mbelief h3{{font-size:17px;font-weight:800;margin:2px 0 5px;letter-spacing:-.2px}}
.mbelief p{{font-size:14.5px;color:#4A4030;line-height:1.6}}
.mins{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:20px 24px;margin-bottom:16px}}
.mih{{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;border-bottom:1px solid #EFE7D6;padding-bottom:12px;margin-bottom:14px}}
.mtag{{font-size:12px;font-weight:800;letter-spacing:.7px;text-transform:uppercase;color:#fff;background:{NAVY};padding:4px 10px;border-radius:20px;white-space:nowrap}}
.mih h3{{font-size:18px;font-weight:800;letter-spacing:-.3px;color:{INK}}}
.migrid{{display:grid;grid-template-columns:1fr 1fr;gap:14px 26px}}
@media(max-width:640px){{.migrid{{grid-template-columns:1fr}}}}
.mil{{font-size:12px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:{LABEL};margin-bottom:3px}}
.migrid p{{font-size:14px;color:#4A4030;line-height:1.55}}
.miuse{{margin-top:16px;background:#F3ECDD;border-radius:8px;padding:12px 16px;font-size:14.5px;color:#2C1A0A;line-height:1.55;font-style:italic}}
.miuse span{{display:block;font-style:normal;font-size:12px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:#5C5346;margin-bottom:4px}}
.mflow{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:14px;margin-top:6px}}
.mfstep{{background:#fff;border:1px solid #E6DDCB;border-top:4px solid #ccc;border-radius:10px;padding:16px 18px}}
.mfk{{font-size:12px;font-weight:800;letter-spacing:.6px;text-transform:uppercase;color:#5C5346}}
.mfstep h4{{font-size:18px;font-weight:800;margin:3px 0 6px;color:{NAVY}}}
.mfstep p{{font-size:13px;color:#4A4030;line-height:1.5}} .mfstep p span{{display:block;margin-top:7px;font-size:12px;color:#5C5346;font-weight:600}}
.mflownote{{margin-top:16px;background:{NAVY};color:#fff;border-radius:10px;padding:16px 20px;font-size:15px;line-height:1.55}}
.mflownote b{{color:{GOLD}}}
.mdont{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:6px}}
@media(max-width:640px){{.mdont{{grid-template-columns:1fr}}}}
.mditem{{background:#fff;border:1px solid #E6DDCB;border-left:3px solid #B22222;border-radius:0 8px 8px 0;padding:13px 16px;font-size:14px;color:#4A4030;line-height:1.55}}
.mditem b{{color:{INK}}}
</style>"""

(WEB / "advisor_method.html").write_text(
    chrome("method", "The Method — AlphaQuery for Advisors", method_body).replace("</head>", METHOD_CSS + "</head>"),
    encoding="utf-8")
print("Saved: advisor_method.html")

# ── MARKET PULSE (client one-pager) ──────────────────────────────────────────
top = sb.get("top") or {}
topname = top.get("code", "—")
if above:
    _pulse_lead = "The tape is healthy — the real risk is concentration, not the trend."
    _pulse_one = ("The primary uptrend is intact and participation is reasonably broad. The quieter risk is how much of "
                  "&ldquo;the index&rdquo; a few mega-caps now represent. Stay invested, but be deliberate about diversifying away from crowded-winner dominance.")
elif above is False:
    _pulse_lead = "The primary trend has broken."
    _pulse_one = ("The S&amp;P is below its 200-day and breadth is not confirming a healthy advance. "
                  "That backdrop rewards raising quality, trimming beta, and patience over hero trades.")
else:
    _pulse_lead = "The trend reading is unavailable this build."
    _pulse_one = "Index-trend data did not load, so this one-pager does not characterize the tape."
pulse_body = f"""
<div class="sec" style="margin-top:8px">
  <div class="kick">Client one-pager</div>
  <h2 style="margin-top:4px">Market Pulse — the weekly one-pager</h2>
  <div class="sub">A one-page market read for clients, co-branded to your firm. The figures below are the current reading — educational market context, not a sample of a future product.</div>
</div>
<div class="brief">
  <div class="mast">
    <div><div class="d">{_fmt_date(pd.Timestamp.now())}</div><h2>Market Pulse</h2></div>
    <div class="co">[ Your firm's logo ]</div>
  </div>
  <div class="body">
        <div class="bsec"><div class="h">The one thing this week</div>
      <div class="lead">{_pulse_lead}</div>
      <p>{_pulse_one}</p></div>
    <div class="bsec"><div class="h">The tape — participation &amp; trend</div>
      <p>Breadth is the share of stocks holding above their long-term trend — <b>{part_s}% of large-caps are above their 200-day</b>, and the S&amp;P sits <b>{d200_rel or "—"}</b> its own 200-day.</p></div>
    <div class="bsec"><div class="h">The concentration story</div>
      <p>The ten largest companies now make up <b>{c10s} of the S&amp;P 500</b> — a level seen only a few times in the last 35 years, and well above the ~20–27% norm. That's not automatically bearish, but it raises the stakes of owning "the index." We address it with deliberate diversification. <a href="advisor_studies.html">See the concentration studies →</a></p></div>
    <div class="bsec"><div class="h">Sector rotation</div>
      <p>Where the map is stretched right now: <b>{sec_lo_s}</b> sit washed-out versus their own trend (potential adds), while <b>{sec_hi_s}</b> are extended — which is also where the index's crowding risk concentrates. <a href="advisor_sectors.html">Open the Sector Compass →</a></p></div>
    <div class="bsec"><div class="h">Study of the week</div>
      <p>A fresh probability study from the desk this week: <b>{topname if topname!='—' else 'a current mean-reversion setup'}</b> and what history says happens next. Full library open to you any time.</p></div>
    <div class="discl" style="margin:14px 0 0">For educational purposes only. Not investment advice or a recommendation. Prepared by AlphaQuery Intelligence for [Your Firm]. Past performance does not guarantee future results.</div>
  </div>
</div>
<div style="text-align:center;margin-top:22px"><a class="cta" href="advisor.html">← Back to overview</a></div>
"""

# ── RISK LENS (live) ─────────────────────────────────────────────────────────
def gauge(color, lab, rd, txt):
    return f'<div class="gauge {color}"><div class="lab">{lab}</div><div class="rd">{rd}</div><p>{txt}</p></div>'

part = (mh.get("participation") or {}).get("200")
uni = mh.get("universe", 100)
# Participation
if part is None:
    g_part = gauge("amber", "Participation", "—", "Breadth data unavailable this build.")
else:
    pc = "green" if part >= 60 else ("amber" if part >= 45 else "red")
    pw = "broad" if part >= 60 else ("mixed" if part >= 45 else "narrow")
    g_part = gauge(pc, "Participation", f"{part}% above 200-day",
                   f"{part}% of the {uni} largest U.S. stocks are above their 200-day trend — a <b>{pw}</b> tape. Healthy advances are broad; watch for this thinning out.")
# Regime
above = mh.get("spx_above200")
d200 = mh.get("spx_d200")
if above is None:
    g_reg = gauge("amber", "Regime", "—", "Index-trend data unavailable this build.")
elif above:
    g_reg = gauge("green", "Regime", "Constructive",
                  f"The S&amp;P 500 sits <b>{ma_phrase(d200) if d200 is not None else 'above'}</b> its 200-day average — the primary uptrend is intact. Argues against getting defensive on fear alone.")
else:
    g_reg = gauge("red", "Regime", "Defensive",
                  f"The S&amp;P 500 is <b>{ma_phrase(d200) if d200 is not None else 'below'}</b> its 200-day average — the primary trend has broken. A reason to raise quality and reduce beta.")
# Extension
ne = mh.get("n_extremes", n_ext); lo = mh.get("n_ext_lo", 0); hi = mh.get("n_ext_hi", 0)
tilt = ("more <b>down-stretched</b> (potential mean-reversion) than euphoric" if lo >= hi
        else "tilting <b>up-stretched</b> — pockets of froth to watch")
g_ext = gauge("amber", "Extension", f"{ne} at extremes",
              f"{ne} names sit at a statistical stretch from trend ({lo} down / {hi} up, 2023-window) — {tilt}. We treat these as risk signals, not trade tips.")
# Concentration (live — top-10 S&P 500 weight from SSGA SPY holdings)
if c10 is None:
    g_conc = gauge("red", "Concentration", "Near-record",
                   "The largest handful of companies are a historically large share of the S&amp;P 500 — owning 'the index' is a bigger single-name bet than it looks. <a href='advisor_studies.html'>See the studies →</a>")
else:
    cc = "red" if c10 >= 33 else ("amber" if c10 >= 26 else "green")
    clab = "Near-record" if c10 >= 35 else ("Elevated" if c10 >= 30 else ("Above-average" if c10 >= 25 else "Normal"))
    top3 = ", ".join(cnames[:3]) if cnames else "the mega-caps"
    g_conc = gauge(cc, "Concentration", f"Top 10 = {c10:.0f}%",
                   f"The 10 largest companies ({top3}…) are <b>{c10:.0f}% of the S&amp;P 500</b> — {clab.lower()} against a ~20–27% historical norm. Owning 'the index' is a bigger single-name bet than it looks. <a href='advisor_studies.html'>See the studies →</a>")

# headline synthesis from the live reads
if above and (part or 0) >= 55:
    headline = f"The backdrop is healthy — a constructive trend with reasonably broad participation. The live risk isn't the tape, it's <b>concentration</b>: the ten largest companies are <b>{c10s} of the S&amp;P 500</b>. Own the market, but don't let a handful of mega-caps quietly become the whole portfolio."
elif above:
    headline = "The trend is intact but participation is thinning — a narrowing, concentrated advance. Stay invested, lean toward quality and the lagging, broader parts of the market."
else:
    headline = "The primary trend has broken and breadth is weak — a backdrop that rewards raising quality, trimming beta, and patience over hero trades."

# ── BREADTH term structure — our core research (% of the S&P above each MA) ────
_PART = mh.get("participation") or {}
def _bcol(v): return "#1B7A43" if v >= 60 else ("#C88A00" if v >= 45 else "#B22222")
_brows = ""
for _lab, _k, _hz in [("21-day", "21", "short-term"), ("65-day", "65", "intermediate"),
                       ("130-day", "130", "six-month"), ("200-day", "200", "primary trend")]:
    _v = _PART.get(_k)
    if _v is None: continue
    _c = _bcol(_v)
    _brows += (f'<div class="brow"><span class="blab">{_lab} <i>· {_hz}</i></span>'
               f'<span class="bbar"><span class="bfill" style="width:{_v}%;background:{_c}"></span></span>'
               f'<span class="bval" style="color:{_c}">{_v}%</span></div>')
_bs, _bl = _PART.get("21"), _PART.get("200")
if _bs is not None and _bl is not None:
    _gap = _bs - _bl
    if _gap >= 5:
        _bread = f"Near-term breadth (<b>{_bs}%</b> above the 21-day) is running <b>ahead</b> of the primary trend (<b>{_bl}%</b> above the 200-day) — the advance is <b style='color:#1B7A43'>broadening</b>, the healthiest kind of tape."
        _bkick = "Confirming · broadening"
    elif _gap <= -8:
        _bread = f"Near-term breadth (<b>{_bs}%</b> above the 21-day) has <b>rolled below</b> the primary trend (<b>{_bl}%</b> above the 200-day) — participation is <b style='color:#B22222'>thinning</b> under the surface even as the index holds. The classic pre-wobble tell."
        _bkick = "Diverging · thinning"
    else:
        _bread = f"Near-term breadth (<b>{_bs}%</b> above the 21-day) is <b>tracking</b> the primary trend (<b>{_bl}%</b> above the 200-day) — participation is <b style='color:#1B7A43'>confirming</b> the move, not diverging from it."
        _bkick = "Confirming · in-line"
    _bavg = round(sum(v for v in _PART.values()) / len(_PART))
    _bstr = "broad" if _bavg >= 60 else ("mixed" if _bavg >= 45 else "narrow")
else:
    _bread = "Breadth term structure unavailable this build."; _bkick = "—"; _bavg = None; _bstr = "—"

# ── "Is the concentration broadening?" — cap-weight vs equal-weight ratio tell ──
_ratio_map = {r["t"]: r for r in sc.get("ratios", [])}
def _bcall(t):
    r = _ratio_map.get(t)
    if not r: return None
    p = int(r["pct"]); mom = (r.get("rr") or {}).get("21")
    if mom is None: mom = r.get("d200")
    broad = (mom is not None and mom < 0)   # cap/EW ratio falling → cap-weight lagging → broadening
    return {"pct": p, "broad": broad, "col": ("#1B7A43" if broad else "#B22222"),
            "call": ("broadening" if broad else "narrowing"),
            "detail": ("the average stock is beating the mega-caps" if broad else "the mega-caps are pulling ahead")}
_bc_spy = _bcall("SPY/RSP"); _bc_qqq = _bcall("QQQ/QQQE")
if _bc_spy and _bc_qqq:
    if _bc_spy["broad"] and _bc_qqq["broad"]:
        _broad_note = "Both the S&amp;P and the Nasdaq are <b style='color:#1B7A43'>broadening</b> — the equal-weighted indexes are outrunning their cap-weighted twins, so the average stock is beating the giants. Concentration is <b>easing, not intensifying</b> — the healthiest way for this backdrop to resolve."
    elif (not _bc_spy["broad"]) and (not _bc_qqq["broad"]):
        _broad_note = "Both indexes are <b style='color:#B22222'>narrowing</b> — the cap-weighted benchmarks are pulling ahead of their equal-weighted twins, so a shrinking group of mega-caps is doing the work. Concentration is <b>intensifying</b> — exactly the risk to watch."
    else:
        _broad_note = "A <b>mixed</b> picture — one index broadening, the other narrowing. Worth watching which way both resolve."
    def _bstat(label, bc):
        return (f'<div class="stat" style="border-top:3px solid {bc["col"]}">'
                f'<div class="n" style="color:{bc["col"]}">{ordinal(bc["pct"])} &middot; {bc["call"]}</div>'
                f'<div class="l"><b>{label}</b> · cap vs equal-weight — {bc["detail"]}</div></div>')
    _broaden_block = (f'<div class="sec" style="margin-top:14px"><div class="kick" style="color:{LABEL}">Is the concentration broadening?</div>'
        f'<h2 style="font-size:18px;margin-top:2px">Cap-weight vs equal-weight &mdash; the tell</h2>'
        f'<div class="sub">The cleanest read on whether the mega-caps are still carrying the market, or the average stock is catching up. When a cap-weighted index lags its equal-weighted twin, breadth is improving under the surface. (Percentile = where the ratio sits in its own history; call = the past-month direction.)</div>'
        f'<div class="rowline" style="margin-top:6px">{_bstat("S&amp;P 500", _bc_spy)}{_bstat("Nasdaq 100", _bc_qqq)}</div>'
        f'<div class="breadnote">{_broad_note} <a href="advisor_sectors.html" style="font-weight:700;color:{NAVY}">See it on the Compass →</a></div></div>')
else:
    _broaden_block = ""

# Risk Lens page removed (2026-08-30). The shared breadth/health values computed above
# (_brows, g_conc, g_ext, g_reg, _broaden_block, …) are retained for Market Pulse.

# ── STRETCH HISTORY (client-facing port of the flagship MA Stretch Lab) ───────
try:
    _sth = json.loads((WEB / "data" / "stretch_history.json").read_text(encoding="utf-8"))
    _n_stretch = len(_sth.get("board", []))
except Exception:
    _n_stretch = 0
stretch_body = f"""
<div class="sec stintro" style="margin-top:8px">
  <div class="kick">The stretch lens · live</div>
  <h2 style="margin-top:4px">Stretch History</h2>
  <div class="sub">How far each name has run from its own trend — and what history says tends to happen next. Start with the board, or search any of <b>{_n_stretch}</b> tracked names, to chart its distance-from-trend over five years with its own &plusmn;2&sigma; bands and the forward-return study from prior times it was this stretched.</div>
</div>
<div id="stwrap"><div class="stload">Loading the stretch dataset&hellip;</div></div>
"""
STRETCH_CSS = """<style>
.stload{color:#5C5346;padding:26px;text-align:center}
.stsearch{position:relative;margin:6px 0 18px}
#stq{width:100%;padding:11px 15px;border:1px solid #D8CBAF;border-radius:9px;font-size:15px;outline:none;background:#fff}
#stq:focus{border-color:#0E2340}
#stsug{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.stsg{font-size:12px;font-weight:800;padding:5px 11px;border:1px solid #D8CBAF;background:#fff;border-radius:16px;cursor:pointer;color:#0E2340}
.stsg:hover{background:#0E2340;color:#fff}
.stboard{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:640px){.stboard{grid-template-columns:1fr}}
.stcol{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:14px 16px}
.stcolh{font-size:12px;font-weight:800;letter-spacing:.3px;margin-bottom:8px}
.stitem{display:flex;align-items:center;gap:10px;padding:8px 6px;border-radius:7px;cursor:pointer}
.stitem:hover{background:#F3ECDD}
.stt{font-weight:800;color:#0E2340;width:58px}
.stnm{flex:1;font-size:12.5px;color:#6A5F4A;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.stz{font-weight:800;font-variant-numeric:tabular-nums}
.stcard{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:18px 20px;margin-top:18px}
.sthd{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:12px;margin-bottom:10px}
.sttk{font-size:24px;font-weight:800;color:#0E2340} .stsub2{font-size:12.5px;color:#5C5346}
.stmatabs{display:flex;gap:5px} .stmatab{font-size:12px;font-weight:700;padding:6px 11px;border:1px solid #D8CBAF;background:#fff;color:#6A5F4A;border-radius:7px;cursor:pointer}
.stmatab.on{background:#0E2340;color:#fff;border-color:#0E2340}
.stsvg{width:100%;height:auto;background:#FCFAF4;border:1px solid #EFE7D6;border-radius:8px}
.staxl{font-size:12px;fill:#5C5346} .stcur{font-size:14px;margin-top:8px;color:#4A4030}
.stfwd{margin-top:16px;border-top:1px solid #EFE7D6;padding-top:14px}
.stfh{font-size:12px;font-weight:800;letter-spacing:.4px;text-transform:uppercase;color:#7A5A28;margin-bottom:8px}
.stft{width:100%;border-collapse:collapse;font-size:13.5px} .stft th{text-align:left;font-size:12px;text-transform:uppercase;letter-spacing:.3px;color:#5C5346;padding:4px 8px;border-bottom:1px solid #EFE7D6}
.stft td{padding:7px 8px;border-bottom:1px solid #F3ECDD;font-variant-numeric:tabular-nums} .stft td.p{color:#1B7A43;font-weight:700} .stft td.n{color:#B22222;font-weight:700} .stft td.dim{color:#5C5346}
.stfn{font-size:12px;color:#5C5346;margin-top:8px;line-height:1.5} .stnone{color:#5C5346;padding:14px}
.stchips{display:flex;gap:8px;align-items:center;margin:0 0 16px;flex-wrap:wrap} .stchip{font-size:12px;font-weight:700;padding:6px 14px;border:1px solid #D8CBAF;background:#fff;color:#6A5F4A;border-radius:18px;cursor:pointer} .stchip.on{background:#0E2340;color:#fff;border-color:#0E2340}
.stsell{font-size:12px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:#5C5346} .stsel{font-size:13px;font-weight:700;color:#0E2340;background:#fff;border:1px solid #D8CBAF;border-radius:9px;padding:8px 12px;cursor:pointer;min-width:210px} .stsel:focus{outline:none;border-color:#B8935A}
.stglos{font-size:12px;color:#5C5346;margin-top:12px;padding:0 2px;line-height:1.5}
.stfn2{font-size:13px;color:#4A4030;margin-bottom:10px;line-height:1.5}
.sthcard{border:1px solid #E6DBC3;background:linear-gradient(180deg,#FCFAF4,#F7F1E4);border-radius:12px;padding:14px 16px;margin:0 0 18px}
.sthch{font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.4px;color:#0E2340;margin-bottom:9px}
.sthinw{display:flex;gap:8px;flex-wrap:wrap}
#sthin{flex:1;min-width:220px;font-size:13.5px;padding:9px 12px;border:1px solid #D8CBAF;border-radius:8px;background:#fff;color:#0E2340}
#sthin:focus{outline:none;border-color:#B8935A;box-shadow:0 0 0 2px rgba(184,147,90,.18)}
.sthbtn{font-size:12.5px;font-weight:700;padding:9px 18px;border:none;border-radius:8px;background:#0E2340;color:#fff;cursor:pointer} .sthbtn:hover{background:#163156}
.sthold td:first-child,.sthold th:first-child{padding-left:2px}
tr.sthrow{cursor:pointer} tr.sthrow:hover td{background:#FBF6EA}
.stharr{color:#B8935A;font-weight:800;text-align:right;width:18px} tr.sthmiss td{color:#5C5346}
</style>"""
STRETCH_JS = r"""<script>
let D=null,CURMA='65',_curT=null,GRP='All';
fetch('data/stretch_history.json').then(r=>r.json()).then(j=>{D=j;renderBoard();autoOpen();}).catch(e=>{var w=document.getElementById('stwrap');if(w)w.innerHTML='<div class="stnone">Stretch dataset unavailable this build.</div>';});
const CATORDER=['Stock','Index','Broad Market','Sector','Factor / Style','International','Commodity','Fixed Income','Ratio'];
function setGrp(g){GRP=g;renderBoard();if(_curT)openName(_curT);}
function autoOpen(){const pref=['SPX','S&P 500','SPY','QQQ'];let d=null;for(const p of pref){d=D.board.find(r=>r.t===p);if(d)break;}if(!d)d=D.board[D.board.length-1];if(d)openName(d.t);}
function loadHoldings(){try{return (localStorage.getItem('aq_holdings')||'').trim();}catch(e){return '';}}
function applyHoldings(){const el=document.getElementById('sthin');if(!el)return;const v=el.value;try{localStorage.setItem('aq_holdings',v);}catch(e){}renderHoldings(v);}
function renderHoldings(v){const box=document.getElementById('stholdings');if(!box)return;
  const toks=[...new Set((v||'').toUpperCase().split(/[^A-Z0-9.\/]+/).filter(Boolean))];
  if(!toks.length){box.innerHTML='<div class="stfn2" style="margin:6px 0 0">Paste your client’s tickers above to see each holding’s stretch at a glance — saved on this device for next time.</div>';return;}
  const cell=x=>{if(x==null)return '<td class="dim">—</td>';const c=x>=8?'#B22222':x>=3?'#C88A00':x<=-8?'#1B7A43':x<=-3?'#3E7D52':'#6A5F4A';return '<td style="color:'+c+';font-weight:700">'+(x>=0?'+':'')+x+'%</td>';};
  let ext=0,wash=0,found=0,rows='';
  toks.forEach(t=>{const r=D.board.find(x=>x.t===t);
    if(!r){rows+='<tr class="sthmiss"><td>'+t+'</td><td colspan="4" class="dim">not in the tracked universe</td><td></td></tr>';return;}
    found++;if(r.z>=1)ext++;else if(r.z<=-1)wash++;const c=r.cur||{},zc=r.z>=0.5?'#B22222':r.z<=-0.5?'#1B7A43':'#6A5F4A';
    rows+='<tr class="sthrow" onclick="openName(\''+t+'\')"><td class="stt">'+t+'</td>'+cell(c['21'])+cell(c['65'])+cell(c['200'])+'<td style="color:'+zc+';font-weight:800">'+(r.z>=0?'+':'')+r.z+'σ</td><td class="stharr">›</td></tr>';});
  const sum='<div class="stfn2" style="margin:6px 0 8px"><b>'+found+'</b> tracked · <b style="color:#B22222">'+ext+'</b> extended (≥+1σ) · <b style="color:#1B7A43">'+wash+'</b> washed-out (≤−1σ). Click a holding for its chart &amp; snapback.</div>';
  box.innerHTML=sum+'<table class="stft sthold"><thead><tr><th>Holding</th><th>21d</th><th>65d</th><th>200d</th><th>Composite</th><th></th></tr></thead><tbody>'+rows+'</tbody></table>';}
function stHl(r){const c=r.cur||{};const m=c['65']!=null?['65',c['65']]:(c['200']!=null?['200',c['200']]:(c['21']!=null?['21',c['21']]:null));return m?((m[1]>=0?'+':'')+m[1]+'% vs '+m[0]+'d'):'';}
// ---- any-symbol snapback: live fetch (/__series) + client-side stretch/snapback compute ----
let _LOOKED={};
function _maDist(cs,m){const d=new Array(cs.length).fill(null);let s=0;for(let i=0;i<cs.length;i++){s+=cs[i];if(i>=m)s-=cs[i-m];if(i>=m-1)d[i]=cs[i]/(s/m)-1;}return d;}
function _med(a){if(!a.length)return null;const b=a.slice().sort((x,y)=>x-y),n=b.length;return n%2?b[(n-1)/2]:(b[n/2-1]+b[n/2])/2;}
function _pctl(a,p){if(!a.length)return null;const b=a.slice().sort((x,y)=>x-y),i=(b.length-1)*p/100,lo=Math.floor(i),hi=Math.ceil(i);return lo===hi?b[lo]:b[lo]+(b[hi]-b[lo])*(i-lo);}
const _r2=x=>x==null?null:Math.round(x*100)/100,_r1=x=>x==null?null:Math.round(x*10)/10;
function _wkAlign(dates,dist,weeks){const out=new Array(weeks.length).fill(null);let j=0,val=null;for(let w=0;w<weeks.length;w++){while(j<dates.length&&dates[j]<=weeks[w]){if(dist[j]!=null)val=dist[j];j++;}out[w]=val;}return out;}
function _snap(cv,mas){const N=cv.length,out={},FWD=[5,10,21],BUCK=[['lo1',1,'lo'],['lo5',5,'lo'],['lo10',10,'lo'],['hi90',90,'hi'],['hi95',95,'hi'],['hi99',99,'hi']];if(N<320)return out;
  for(const m of mas){const dist=[],pos=[];let s=0;for(let i=0;i<N;i++){s+=cv[i];if(i>=m)s-=cv[i-m];if(i>=m-1){dist.push(cv[i]/(s/m)-1);pos.push(i);}}
    if(dist.length<260)continue;const cur=dist[dist.length-1],cur_pct=dist.filter(x=>x<=cur).length/dist.length*100;
    const rec={cur_dist:_r2(cur*100),cur_pct:_r1(cur_pct),buckets:{}};
    for(const bk of BUCK){const side=bk[2],thr=_pctl(dist,bk[1]),sel=[];
      for(let k=0;k<dist.length;k++){if(side==='lo'?dist[k]<=thr:dist[k]>=thr){const i=pos[k];if(i<N-22)sel.push(i);}}
      const b={};for(const k of FWD){const fr=[];for(const i of sel){if(i+k<N)fr.push(cv[i+k]/cv[i]-1);}
        b['f'+k]=fr.length?{n:fr.length,med:_r2(_med(fr)*100),win:_r1(fr.filter(x=>x>0).length/fr.length*100),p25:_r2(_pctl(fr,25)*100),p75:_r2(_pctl(fr,75)*100)}:{n:0,med:null,win:null,p25:null,p75:null};}
      rec.buckets[bk[0]]=b;}
    const base={};for(const k of FWD){const br=[];for(let i=0;i+k<N;i++)br.push(cv[i+k]/cv[i]-1);base['f'+k]={med:_r2(_med(br)*100),win:_r1(br.filter(x=>x>0).length/br.length*100)};}
    rec.base=base;out[String(m)]=rec;}
  return out;}
function _sugMsg(html){const s=document.getElementById('stsug');if(s)s.innerHTML=html;}
function lookupSym(sym){
  sym=(sym||(document.getElementById('stq')||{}).value||'').toUpperCase().trim().replace(/[^A-Z0-9.\-=^]/g,'').slice(0,12);
  if(!sym)return;
  if(D.hist[sym]&&D.snap[sym]){_sugMsg('');openName(sym);return;}
  const err=t=>'<span class="stsg" style="cursor:default;background:#FBEAEA;color:#B22222;border-color:#E7C4C4">'+t+'</span>';
  _sugMsg('<span class="stsg" style="cursor:default;background:#F3ECDD;color:#5C5346">Fetching '+sym+'…</span>');
  fetch('/__series?t='+encodeURIComponent(sym)).then(r=>r.json().then(j=>({ok:r.ok,j:j}))).then(res=>{
    const j=res.j;
    if(!res.ok||!j||!j.close||!j.close.length){_sugMsg(err('No data for '+sym+(j&&j.error?' — '+j.error:'')));return;}
    if(j.close.length<320){_sugMsg(err(sym+': only '+j.close.length+' sessions — need ~320+ for a snapback.'));return;}
    const close=j.close,dates=j.dates,mas=[21,65,200],H={};
    for(const m of mas){const df=_maDist(close,m);H['d'+m]=_wkAlign(dates,df.map(v=>v==null?null:v*100),D.weeks);}
    D.hist[sym]=H;D.snap[sym]=_snap(close,mas);_LOOKED[sym]=1;
    _sugMsg('');openName(sym);
  }).catch(e=>{_sugMsg(err('Network error fetching '+sym));});
}
function renderBoard(){
  const pool=GRP==='All'?D.board:D.board.filter(r=>r.cat===GRP);
  const n=Math.min(10,Math.floor(pool.length/2)||1);const wash=pool.slice(0,n),ext=pool.slice(pool.length-n).reverse();
  const col=(title,arr,tone)=>{const c=tone==='wash'?'#1B7A43':'#B22222';let h='<div class="stcol"><div class="stcolh" style="color:'+c+'">'+title+'</div>';
    arr.forEach(r=>{h+='<div class="stitem" onclick="openName(\''+r.t+'\')"><span class="stt">'+r.t+'</span><span class="stnm">'+stHl(r)+'</span><span class="stz" style="color:'+c+'">'+(r.z>=0?'+':'')+r.z+'σ</span></div>';});return h+'</div>';};
  const present=CATORDER.filter(c=>D.board.some(r=>r.cat===c));const cnt=c=>D.board.filter(r=>r.cat===c).length;
  const dd='<label class="stsell">Show</label><select class="stsel" onchange="setGrp(this.value)"><option value="All"'+(GRP==='All'?' selected':'')+'>All products · '+D.board.length+'</option>'+present.map(c=>'<option value="'+c+'"'+(c===GRP?' selected':'')+'>'+c+' · '+cnt(c)+'</option>').join('')+'</select>';
  document.getElementById('stwrap').innerHTML='<div class="stsearch"><input id="stq" placeholder="Type any ticker for its snapback — AAPL, XLE, SPX, or one not tracked…" oninput="filt()" onkeydown="if(event.key===\'Enter\')lookupSym()"><div id="stsug"></div></div>'
    +'<div class="sthcard"><div class="sthch">◆ Your holdings — your client’s book at a glance</div><div class="sthinw"><input id="sthin" placeholder="Paste tickers — AAPL, NVDA, SPY, QQQ…" onkeydown="if(event.key===\'Enter\')applyHoldings()"><button class="sthbtn" onclick="applyHoldings()">Check stretch</button></div><div id="stholdings"></div></div>'
    +'<div class="stchips">'+dd+'</div>'
    +'<div class="stboard">'+col('▼ Most washed-out · oversold vs their own trend',wash,'wash')+col('▲ Most extended · stretched to the high side',ext,'ext')+'</div>'
    +'<div class="stglos">σ = standard deviations from a name’s own five-year average stretch. |σ| ≥ 2 ≈ more stretched than ~97.5% of its own history.</div>'
    +'<div id="stdetail"></div>';
  const hv=loadHoldings(),hi=document.getElementById('sthin');if(hi){hi.value=hv;renderHoldings(hv);}
}
function filt(){const q=(document.getElementById('stq').value||'').toUpperCase().trim(),s=document.getElementById('stsug');if(!q){s.innerHTML='';return;}
  const m=D.board.filter(r=>r.t.indexOf(q)>=0||(r.name||'').toUpperCase().indexOf(q)>=0).slice(0,12);
  let html=m.map(r=>'<span class="stsg" onclick="openName(\''+r.t+'\')">'+r.t+'</span>').join('');
  const exact=D.board.some(r=>r.t===q);
  if(/^[A-Z0-9.\-=^]{1,12}$/.test(q)&&!exact){html+='<span class="stsg" style="background:#0E2340;color:#fff;border-color:#0E2340" onclick="lookupSym(\''+q+'\')">↗ Snapback for '+q+' &middot; live</span>';}
  s.innerHTML=html;}
function openName(t){const r=(D.board.find(x=>x.t===t))||{t:t,name:(_LOOKED[t]?'Live lookup · not in the tracked universe':t),grp:''};_curT=t;
  const mas=['21','65','130','200'].filter(m=>D.hist[t]&&D.hist[t]['d'+m]&&D.hist[t]['d'+m].some(v=>v!=null));
  if(!mas.includes(CURMA))CURMA=mas.includes('65')?'65':(mas[0]||'65');
  const tabs=mas.map(m=>'<button class="stmatab'+(m===CURMA?' on':'')+'" data-ma="'+m+'" onclick="setMA(\''+m+'\')">'+m+'-day</button>').join('');
  document.getElementById('stdetail').innerHTML='<div class="stcard"><div class="phead print-only" id="phead"></div><div class="sthd"><div><div class="sttk">'+t+'</div><div class="stsub2">'+(r.name||'')+(r.grp?' · '+r.grp:'')+'</div></div><div class="stmatabs">'+tabs+'</div><button class="pdfbtn" onclick="savePdf()" title="Save a co-branded one-page PDF for a client">&#x2913; Save as PDF</button></div><div class="stchart-wrap"><div id="stchart" style="height:400px"></div><div id="stnow" class="stcur"></div></div><div id="stfwd"></div><div class="pfoot print-only" id="pfoot"></div></div>';
  drawStretch(t,CURMA);
  document.getElementById('stdetail').scrollIntoView({behavior:'smooth',block:'nearest'});}
function savePdf(){
  var firm=window.__brandFirm||'AlphaQuery for Advisors', mode=window.__brandMode||'master';
  var pw=(mode==='whitelabel')?'':' &middot; powered by AlphaQuery';
  var asof=((typeof D!=='undefined'&&D.asof)||'').slice(0,10);
  function e(s){return String(s==null?'':s).replace(/[&<>\"]/g,function(c){return({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'})[c];});}
  var ph=document.getElementById('phead'); if(ph)ph.innerHTML='<div class="pf">'+e(firm)+'</div><div class="pmeta"><b>Market Stretch Report</b>'+pw+'<br>'+e(_curT)+' &middot; '+CURMA+'-day trend &middot; prepared '+e(asof)+'</div>';
  var pf=document.getElementById('pfoot'); if(pf)pf.innerHTML='Educational content &mdash; not investment advice, not a recommendation, and not an offer to buy or sell any security. Probability-based analysis of historical data; past performance does not guarantee future results.'+(mode==='whitelabel'?'':' Research powered by AlphaQuery Intelligence.');
  window.print();}
function setMA(m){CURMA=m;document.querySelectorAll('.stmatab').forEach(b=>b.classList.toggle('on',b.dataset.ma===m));drawStretch(_curT,m);}
function drawStretch(t,ma){const s=(D.hist[t]||{})['d'+ma]||[],W=D.weeks,v=s.filter(z=>z!=null),now=document.getElementById('stnow');
  if(!window.Plotly){if(now)now.innerHTML='<div class="stnone">Chart engine still loading — try again in a moment.</div>';return;}
  if(v.length<10){Plotly.purge('stchart');if(now)now.innerHTML='<div class="stnone">No '+ma+'-day history for this name.</div>';return;}
  const mean=v.reduce((a,b)=>a+b,0)/v.length,sd=Math.sqrt(v.reduce((a,b)=>a+(b-mean)*(b-mean),0)/v.length),up=mean+2*sd,dn=mean-2*sd;
  let last=null,lastX=null;for(let i=s.length-1;i>=0;i--){if(s[i]!=null){last=s[i];lastX=W[i];break;}}
  const z=sd?(last-mean)/sd:0;
  const traces=[{x:W,y:s,type:'scatter',mode:'lines',line:{color:'#0E2340',width:1.7},fill:'tozeroy',fillcolor:'rgba(14,35,64,0.07)',connectgaps:false,name:'stretch',hovertemplate:'%{x|%b %Y}<br><b>%{y:.1f}%</b> from '+ma+'-day trend<extra></extra>'},
    {x:[lastX],y:[last],type:'scatter',mode:'markers',marker:{color:(last>=0?'#B22222':'#1B7A43'),size:10,line:{color:'#fff',width:1.5}},name:'now',showlegend:false,hovertemplate:'now: <b>%{y:.1f}%</b><extra></extra>'}];
  const hl=(yv,col,dash)=>({type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:yv,y1:yv,line:{color:col,width:1,dash:dash}});
  Plotly.react('stchart',traces,{height:400,margin:{l:56,r:46,t:12,b:34},paper_bgcolor:'#fff',plot_bgcolor:'#FCFAF4',font:{color:'#4A4030',family:'Inter,-apple-system,sans-serif'},hovermode:'x unified',
    xaxis:{gridcolor:'#EFE7D6',showspikes:true,spikecolor:'#B8935A',spikethickness:1,spikedash:'dot',spikemode:'across'},
    yaxis:{title:{text:'Distance from '+ma+'-day trend (%)',font:{size:11,color:'#5C5346'}},ticksuffix:'%',gridcolor:'#EFE7D6',zerolinecolor:'#D4B896'},
    shapes:[hl(0,'#B9AE95','solid'),hl(mean,'#B8935A','dash'),hl(up,'#B22222','dot'),hl(dn,'#1B7A43','dot')],
    annotations:[{xref:'paper',x:1,y:up,text:'+2σ',showarrow:false,font:{size:10,color:'#B22222'},xanchor:'left'},{xref:'paper',x:1,y:mean,text:'avg',showarrow:false,font:{size:10,color:'#B8935A'},xanchor:'left'},{xref:'paper',x:1,y:dn,text:'−2σ',showarrow:false,font:{size:10,color:'#1B7A43'},xanchor:'left'}]},
    {displayModeBar:false,responsive:true});
  if(now)now.innerHTML='Now: <b style="color:'+(last>=0?'#B22222':'#1B7A43')+'">'+(last>=0?'+':'')+last.toFixed(1)+'%</b> from its '+ma+'-day trend · <b>'+(z>=0?'+':'')+z.toFixed(1)+'σ</b> vs its own 5-year range — '+(Math.abs(z)>=2?'a statistical <b>extreme</b>':Math.abs(z)>=1?'meaningfully stretched':'within its normal range')+'.';renderSnap(t,ma);}
function renderSnap(t,ma){const box=document.getElementById('stfwd');if(!box)return;
  const S=(D.snap||{})[t],m=S&&S[ma];
  if(!m){box.innerHTML='';return;}
  const pct=m.cur_pct;let bk=null,lab='';
  if(pct<=10){bk=pct<=1?'lo1':pct<=5?'lo5':'lo10';lab=bk==='lo1'?'bottom 1%':bk==='lo5'?'bottom 5%':'bottom 10%';}
  else if(pct>=90){bk=pct>=99?'hi99':pct>=95?'hi95':'hi90';lab=bk==='hi99'?'top 1%':bk==='hi95'?'top 5%':'top 10%';}
  if(!bk){box.innerHTML='<div class="stfwd"><div class="stfh">Snapback study</div><div class="stfn2">'+t+' is at the <b>'+Math.round(pct)+aqOrd(pct)+' percentile</b> of its own '+ma+'-day stretch — <b>within its normal range</b>, not a statistical extreme. The forward study activates when a name reaches the top or bottom decile of its own history.</div></div>';return;}
  const b=m.buckets[bk],base=m.base||{},n=(b.f21&&b.f21.n)||0;
  const rows=[['f5','5-day'],['f10','10-day'],['f21','21-day']].map(k=>{const o=b[k[0]];if(!o||o.med==null||!o.n)return '';const bo=base[k[0]]||{};
    return '<tr><td>'+k[1]+'</td><td class="'+(o.med>=0?'p':'n')+'">'+(o.med>=0?'+':'')+o.med+'%</td><td>'+o.win+'%</td><td class="dim">'+(o.p25>=0?'+':'')+o.p25+'% … '+(o.p75>=0?'+':'')+o.p75+'%</td><td class="dim">'+(bo.med!=null?(bo.med>=0?'+':'')+bo.med+'% · '+bo.win+'%':'—')+'</td></tr>';}).join('');
  if(!rows){box.innerHTML='';return;}
  box.innerHTML='<div class="stfwd"><div class="stfh">Snapback — what followed when '+t+' was this stretched on its '+ma+'-day</div>'
    +'<div class="stfn2">Now at the <b>'+Math.round(pct)+aqOrd(pct)+' percentile</b> ('+lab+') of its five-year '+ma+'-day stretch. Across every prior day at that extreme (n='+n+'), here’s the forward distribution:</div>'
    +'<table class="stft"><thead><tr><th>Forward</th><th>Median</th><th>Win rate</th><th>25–75% range</th><th>vs base</th></tr></thead><tbody>'+rows+'</tbody></table>'
    +'<div class="stfn">Conditioned on this name’s own '+ma+'-day distance reaching the '+lab+' of its history. Base = its all-history average over the same horizon. Educational context, not a forecast — past performance does not guarantee future results.</div></div>';}
</script>"""
_PLOTLY = '<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>'
(WEB / "advisor_stretch.html").write_text(
    chrome("stretch", "Stretch History — AlphaQuery for Advisors", stretch_body).replace("</head>", _PLOTLY + STRETCH_CSS + "</head>").replace("</body>", STRETCH_JS + "</body>"),
    encoding="utf-8")

# ── STUDIES (advisor chrome) ─────────────────────────────────────────────────
_rows = []
for fn in _pdfs:
    m = _man.get(fn, {})
    _rows.append(dict(fn=fn, title=m.get("title") or fn[:-4].replace("_", " "),
                      cat=m.get("category") or "Study", date=m.get("date") or "",
                      blurb=m.get("blurb") or "", featured=bool(m.get("featured"))))
# LIVE studies (Brad 2026-10-14): manifest entries with an "href" are interactive pages rebuilt nightly (no PDF) - e.g. the Oil Shock Analog
for _k, m in _man.items():
    if m.get("href") and _k not in _pdfs:
        _rows.append(dict(fn=_k, href=m["href"], title=m.get("title") or _k, cat=m.get("category") or "Study", date=m.get("date") or "",
                          blurb=m.get("blurb") or "", featured=bool(m.get("featured"))))
def _dkey(r):
    return r["date"] or "0000-00-00"
_rows.sort(key=_dkey, reverse=True)
# ── recency helpers: a study is "new" for ~6 weeks after its date ─────────────
_TODAY_TS = pd.Timestamp.now().normalize()
NEW_DAYS = 45
def _pdate(r):
    try:
        return pd.Timestamp(r["date"]) if r["date"] else None
    except Exception:
        return None
def _is_new(r):
    d = _pdate(r)
    return d is not None and 0 <= (_TODAY_TS - d).days <= NEW_DAYS
_cats = sorted({r["cat"] for r in _rows})
def _fmt_short(r):
    if r["date"]:
        try:
            return pd.Timestamp(r["date"]).strftime("%b %Y")
        except Exception:
            return r["date"]
    return ""
def scard(r):
    hay = _html.escape((r["title"] + " " + r["cat"] + " " + r["blurb"]).lower())
    badge = '<span class="snew">New</span>' if _is_new(r) else ""
    return (f'<a class="scard" href="{r.get("href") or "studies/" + r["fn"]}" target="_blank" data-cat="{_html.escape(r["cat"])}" data-hay="{hay}">'
            f'<div class="t">{_html.escape(r["cat"])}{badge}</div><h3>{_html.escape(r["title"])}</h3>'
            f'<div class="sd">{_fmt_short(r)}</div><p>{_html.escape(r["blurb"])}</p></a>')

# ── LATEST RESEARCH band — pinned (featured) first, then most-recent by date ──
def _lcard(r):
    if r["featured"]:
        badge, cls = '<span class="lbadge feat">★ Featured</span>', "feat"
    elif _is_new(r):
        badge, cls = '<span class="lbadge new">New</span>', "new"
    else:
        badge, cls = '<span class="lbadge">Latest</span>', ""
    try:
        dt = pd.Timestamp(r["date"]).strftime("%b %d, %Y") if r["date"] else ""
    except Exception:
        dt = r["date"]
    meta = " &middot; ".join(x for x in (_html.escape(r["cat"]), dt) if x)
    return (f'<a class="lcard {cls}" href="{r.get("href") or "studies/" + r["fn"]}" target="_blank">'
            f'<div class="lhead">{badge}<span class="lmeta">{meta}</span></div>'
            f'<h3>{_html.escape(r["title"])}</h3><p>{_html.escape(r["blurb"])}</p>'
            f'<span class="lopen">Open study &rarr;</span></a>')
_pinned = [r for r in _rows if r["featured"]]
_dated = [r for r in _rows if _pdate(r) is not None]  # _rows already date-sorted desc
# EVERY study carrying the newest date leads the band, not just one (Brad 2026-09-23: two studies added the same day -
# the second was landing in the full library only). Capped so a bulk drop can't swamp the featured picks.
_newest = _pdate(_dated[0]) if _dated else None
_leads = [r for r in _dated if _pdate(r) == _newest][:3] if _newest else []
_lead_new = [r for r in _leads if not any(p["fn"] == r["fn"] for p in _pinned)]
_cap = max(4, len(_pinned) + len(_lead_new))
_latest, _seen = [], set()
for r in _leads + _pinned + _dated:
    if r["fn"] in _seen:
        continue
    _seen.add(r["fn"]); _latest.append(r)
    if len(_latest) >= _cap:
        break
_latest_band = ""
if _latest:
    _latest_band = (
        '<div class="lsec">'
        '<div class="lkick">Fresh off the desk</div>'
        '<h2 class="lh">Latest research</h2>'
        '<div class="lsub">The newest studies, first — pinned picks and this cycle&rsquo;s new work. '
        'The full searchable library is below.</div>'
        '<div class="lgrid">' + "".join(_lcard(r) for r in _latest) + '</div>'
        '</div>')
chips = ('<button class="chip on" onclick="cf(this,\'\')">All (' + str(len(_rows)) + ')</button>'
         + "".join(f'<button class="chip" onclick="cf(this,\'{_html.escape(c)}\')">{_html.escape(c)} '
                   f'({sum(1 for r in _rows if r["cat"]==c)})</button>' for c in _cats))
studies_body = f"""
{_latest_band}
<div class="sec" style="margin-top:8px">
  <div class="kick">On demand</div>
  <h2 style="margin-top:4px">Full library</h2>
  <div class="sub">{len(_rows)} probability-based studies you can cite in a client conversation — searchable, categorized, and yours to reference. New studies added weekly, and we'll run bespoke ones on request.</div>
  <div class="sctrl"><input id="q" type="search" placeholder="Search studies…" oninput="rf()"><div class="chips">{chips}</div></div>
</div>
<div class="sgrid" id="grid">{''.join(scard(r) for r in _rows)}</div>
<div class="none" id="none" style="display:none">No studies match your search.</div>
<script>
let CAT='';
function cf(b,c){{CAT=c;document.querySelectorAll('.chip').forEach(x=>x.classList.remove('on'));b.classList.add('on');rf();}}
function rf(){{const q=(document.getElementById('q').value||'').toLowerCase().trim();let n=0;
 document.querySelectorAll('.scard').forEach(e=>{{const ok=(!CAT||e.dataset.cat===CAT)&&(!q||e.dataset.hay.indexOf(q)>=0);e.style.display=ok?'':'none';if(ok)n++;}});
 document.getElementById('none').style.display=n?'none':'';}}
</script>
"""
STUDIES_CSS = f"""<style>
.sctrl{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:8px 0 18px}}
#q{{flex:1;min-width:200px;padding:9px 13px;border:1px solid #D8CBAF;border-radius:8px;font-size:14px;outline:none;background:#fff}}
#q:focus{{border-color:{NAVY}}}
.chips{{display:flex;flex-wrap:wrap;gap:6px}}
.chip{{font-size:12px;font-weight:700;padding:6px 12px;border:1px solid #D8CBAF;background:#fff;color:#6A5F4A;border-radius:20px;cursor:pointer}}
.chip.on{{background:{NAVY};color:#fff;border-color:{NAVY}}}
.sgrid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(290px,1fr));gap:14px}}
.scard{{background:#fff;border:1px solid #E6DDCB;border-top:3px solid {NAVY};border-radius:10px;padding:15px 16px;color:{INK}}}
.scard:hover{{box-shadow:0 6px 16px rgba(14,35,64,.10);text-decoration:none}}
.scard .t{{font-size:12px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:{LABEL}}}
.scard h3{{font-size:15px;font-weight:800;margin:3px 0 2px;line-height:1.3}}
.scard .sd{{font-size:12px;color:#5C5346;margin-bottom:6px}}
.scard p{{font-size:12.5px;color:#4A4030;line-height:1.5}}
.scard .snew{{display:inline-block;margin-left:7px;font-size:12px;font-weight:900;letter-spacing:.4px;color:#fff;background:{GOLD};padding:1.5px 6px;border-radius:9px;vertical-align:middle}}
.none{{color:#5C5346;padding:16px;text-align:center}}
/* Latest research band */
.lsec{{margin:6px 0 26px;padding:18px 20px 20px;background:linear-gradient(180deg,#FFFDF8,#F6EFE0);border:1px solid #EADFC6;border-radius:14px}}
.lkick{{font-size:12px;font-weight:800;letter-spacing:1.4px;text-transform:uppercase;color:{LABEL}}}
.lh{{font-size:23px;font-weight:800;letter-spacing:-.3px;margin:3px 0 2px;color:{NAVY}}}
.lsub{{font-size:13.5px;color:#6A5F4A;max-width:64ch;margin-bottom:14px}}
.lgrid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:12px}}
.lcard{{position:relative;display:flex;flex-direction:column;background:#fff;border:1px solid #E6DDCB;border-left:4px solid {NAVY};border-radius:11px;padding:14px 16px 13px;color:{INK}}}
.lcard.feat{{border-left-color:{GOLD}}}
.lcard.new{{border-left-color:#2E7D5B}}
.lcard:hover{{box-shadow:0 8px 20px rgba(14,35,64,.13);text-decoration:none;transform:translateY(-1px)}}
.lhead{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px}}
.lbadge{{font-size:12px;font-weight:900;letter-spacing:.5px;text-transform:uppercase;color:#fff;background:{NAVY};padding:2px 8px;border-radius:10px}}
.lbadge.feat{{background:{GOLD}}} .lbadge.new{{background:#2E7D5B}}
.lmeta{{font-size:12px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;color:#5C5346}}
.lcard h3{{font-size:16px;font-weight:800;line-height:1.28;margin:0 0 5px}}
.lcard p{{font-size:12.5px;color:#4A4030;line-height:1.5;margin:0 0 10px;flex:1}}
.lopen{{font-size:12px;font-weight:800;color:{NAVY}}}
.lcard.feat .lopen{{color:{LABEL}}}
</style>"""
studies_html = chrome("studies", "Studies Library — AlphaQuery for Advisors", studies_body).replace("</head>", STUDIES_CSS + "</head>")
(WEB / "advisor_studies.html").write_text(studies_html, encoding="utf-8")

# ── PAIRS / SPREAD LAB (advisor) ─────────────────────────────────────────────
# Re-home the trader "Pairs / Spread Lab" (built by pairs_study.py → web/pairs.html)
# inside the advisor chrome as its own tab, keeping the exact click-to-chart lab.
# We lift the lab's first <style> block + the body (from the stats bar through its
# <script>) and wrap them in chrome(); the lab's own global body/link rules are
# scoped to .plab so they don't clobber the advisor shell. Reads the previously
# built pairs.html (advisor.py runs before pairs_study.py, same one-build lag the
# stretch export already has); if it's ever missing we just skip the tab.
try:
    _plab = (WEB / "pairs.html").read_text(encoding="utf-8")
    _pi0, _pi1 = _plab.find("<style>"), _plab.find("</style>")
    _pb0, _pb1 = _plab.find('<div class="aq-stats">'), _plab.rfind("</body>")
    if min(_pi0, _pi1, _pb0, _pb1) < 0:
        raise ValueError("pairs.html markers not found")
    _pstyle = (_plab[_pi0:_pi1 + len("</style>")]
               .replace("body{", ".plab{")
               .replace("a{color:#0052CC", ".plab a{color:#0052CC"))
    _pbody = '<div class="plab">' + _plab[_pb0:_pb1] + "</div>"
    # The lab's own header ("Data through …") is above aq-stats and is not copied.
    # Pull that date into the shared as-of chip so Spread Lab matches the other pages.
    _pairs_asof = None
    _mark = "Data through "
    _at = _plab.find(_mark)
    if _at >= 0:
        _pairs_asof = _plab[_at + len(_mark):].split("·")[0].split("<")[0].strip() or None
    _PLOTLY_CDN = '<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>'
    # replace ONLY the chrome's first </head> — the lab body can contain the literal
    # "</head>" inside a JS string (e.g. printChart's document.write), and a global
    # replace would inject a stray </script> there and break the whole lab script.
    _pairs_html = chrome("pairs", "Spread Lab — AlphaQuery for Advisors", _pbody, asof=_pairs_asof).replace(
        "</head>", _PLOTLY_CDN + _pstyle + "</head>", 1)
    (WEB / "advisor_pairs.html").write_text(_pairs_html, encoding="utf-8")
    print("Saved: advisor_pairs.html (Pairs / Spread Lab re-homed)")
except Exception as _e:
    print("advisor_pairs.html SKIPPED —", _e)

# ── SECTOR COMPASS (advisor) ─────────────────────────────────────────────────
def _w1ret(r):
    """1-week (5-day) trailing return, as a color-coded HTML snippet (or '—')."""
    v = (r.get("rr") or {}).get("5")
    if v is None:
        return "—"
    return f'<b style="color:{"#1B7A43" if v >= 0 else "#B22222"}">{v:+.1f}%</b>'
def _pill(r, tone):
    col = {"add": "#1B7A43", "trim": "#B22222"}[tone]
    fwd = (f'{r["fwd_med"]:+.1f}% / {r["fwd_win"]:.0f}%' if r.get("fwd_med") is not None else "—")
    return (f'<div class="scitem" onclick="scPanel(\'{r["t"]}\')" title="see the rolling-return profile"><div class="sctop"><b>{r["t"]}</b> <span class="scn">{r["name"]}</span>'
            f'<span class="scpct" style="color:{col}">{ordinal(int(r["pct"]))} pctile</span><span class="scarrow">↗</span></div>'
            f'<div class="scbot">1-week {_w1ret(r)} · vs 200-day <b>{r["d200"]:+.1f}%</b> · 21-day forward from here <b>{fwd}</b></div></div>')
adds_html = "".join(_pill(r, "add") for r in sc.get("adds", [])) or '<div class="scnone">Nothing washed-out enough to flag right now.</div>'
trims_html = "".join(_pill(r, "trim") for r in sc.get("trims", [])) or '<div class="scnone">Nothing stretched enough to flag right now.</div>'
def _secchip(r):
    p = int(r["pct"])
    c = "green" if p <= 25 else ("red" if p >= 75 else "amber")
    return (f'<div class="sechip {c}" onclick="scPanel(\'{r["t"]}\')" title="see the rolling-return profile">'
            f'<div class="st">{r["t"]}</div><div class="sp">{p}<span>{ordinal_suffix(p)}</span></div><div class="snm">{r["name"]}</div>'
            f'<div class="sr">1w {_w1ret(r)}</div></div>')
sectors_strip = "".join(_secchip(r) for r in sc.get("sectors", []))
_rot = sc.get("rotation", {})
_rot_map = _rot.get("map", [])
def _cyccell(v):
    if v is None: return '<span class="cyv">—</span>'
    col = "#1B7A43" if v >= 0 else "#B22222"
    return f'<span class="cyv" style="color:{col}">{v:+.1f}%</span>'
def _rotmember(r):
    c = r.get("cyc", {})
    return (f'<div class="rotm" onclick="scPanel(\'{r["t"]}\')" title="see the rolling-return profile">'
            f'<div class="rmnm"><b>{r["t"]}</b> <span>{r["name"]}</span></div>'
            f'<div class="rmcyc">{_cyccell(c.get("w4"))}{_cyccell(c.get("w13"))}{_cyccell(c.get("w26"))}</div></div>')
_QMETA = {  # quadrant → (label, sub, border color)
    "leading":   ("● Leading", "strong trend &amp; strong momentum", "#1B7A43"),
    "improving": ("↗ Improving — rotating in", "weak trend, momentum turning up", "#2D6A9F"),
    "weakening": ("↘ Weakening — rotating out", "strong trend, momentum rolling over", "#C88A00"),
    "lagging":   ("· Lagging", "weak trend &amp; weak momentum", "#B22222"),
}
def _quadcard(q):
    lbl, sub, col = _QMETA[q]
    members = [r for r in _rot_map if r.get("quad") == q]
    body = "".join(_rotmember(r) for r in members) or '<div class="scnone">—</div>'
    return (f'<div class="quad" style="border-top:3px solid {col}"><div class="qh" style="color:{col}">{lbl}</div>'
            f'<div class="qs">{sub}</div><div class="qhdr"><span></span><span>4w</span><span>13w</span><span>26w</span></div>{body}</div>')
industries_strip = "".join(_secchip(r) for r in sc.get("industries", []))
themes_strip = "".join(_secchip(r) for r in sc.get("themes", []))
def _ratiochip(r):
    p = int(r["pct"]); c = "green" if p <= 25 else ("red" if p >= 75 else "amber")
    d = r.get("d200"); dtxt = (f'{"+" if (d or 0) >= 0 else ""}{d}%' if d is not None else "—")
    return (f'<div class="sechip {c}" onclick="scPanel(\'{r["t"]}\')" title="spread stretch · click for the profile">'
            f'<div class="st" style="font-size:12px">{r["t"]}</div><div class="sp">{p}<span>{ordinal_suffix(p)}</span></div>'
            f'<div class="snm">{r["name"]}</div><div class="sr">vs 200d {dtxt}</div></div>')
ratios_strip = "".join(_ratiochip(r) for r in sc.get("ratios", [])) or '<div class="scnone">No spreads computed this build.</div>'
# rolling-return data for the click-to-expand panel (dedup by ticker across every list)
_rr_all = {}
for r in (sc.get("sectors", []) + sc.get("industries", []) + sc.get("themes", [])
          + sc.get("adds", []) + sc.get("trims", []) + sc.get("ratios", []) + _rot_map):
    if r["t"] not in _rr_all:
        _rr_all[r["t"]] = {"name": r["name"], "rr": r.get("rr", {}), "d200": r["d200"],
                           "pct": int(r["pct"]), "rrgspr": r.get("rrgspr"), "rrg": r.get("rrg"),
                           "rrg2q": r.get("rrg2q"), "rrg5q": r.get("rrg5q"),
                           "bands": r.get("bands"), "rsi": r.get("rsi"), "rsib": r.get("rsib"), "chart": r.get("chart")}
_RR_JSON = json.dumps(_rr_all)
# ── Peer-Relative RSI heatmap tiles (21-day primary; click → 10/21/65 detail) ──
def _rsitile(r):
    o = (r.get("rsi") or {}).get("21")
    if not o: return ""
    v, pc = o["v"], o["pct"]
    col = ("#B22222" if v >= 65 else "#C88A00" if v >= 55 else "#6A5F4A" if v > 45 else "#3E7D52" if v > 35 else "#1B7A43")
    return (f'<div class="rstile" onclick="scPanel(\'{r["t"]}\')" title="peer-relative RSI · click for 10/21/65-day">'
            f'<div class="rstt"><b>{r["t"]}</b> <span>{r["name"]}</span></div>'
            f'<div class="rstb"><span class="rsval" style="color:{col}">{v}</span>'
            f'<span class="rspb"><span style="width:{pc}%;background:{col}"></span></span>'
            f'<span class="rspp">{pc}<i>pct</i></span></div></div>')
_sec_rsi = sorted([r for r in sc.get("sectors", []) if r.get("rsi")], key=lambda r: -r["rsi"]["21"]["v"])
_sub_rsi = sorted([r for r in (sc.get("industries", []) + sc.get("themes", [])) if r.get("rsi")], key=lambda r: -r["rsi"]["21"]["v"])
rsi_sectors_html = "".join(_rsitile(r) for r in _sec_rsi) or '<div class="scnone">No RSI computed.</div>'
rsi_subs_html = "".join(_rsitile(r) for r in _sub_rsi)
compass_body = f"""
<div class="sec" style="margin-top:8px">
  <div class="kick">Where to tilt · live</div>
  <h2 style="margin-top:4px">Sector Compass</h2>
  <div class="sub">The stretch lens on the tools you actually allocate with — the 11 sectors, key sub-sectors, factors and fixed income. The natural companion to the concentration read: when the cap-weighted index is crowded into a few mega-caps, this is where the diversification opportunity is statistically set up. As of {sc.get('asof', updated)}.</div>
</div>
<div class="grid">
  <div class="card" style="border-top:3px solid #1B7A43"><div class="t" style="color:#1B7A43">▲ Opportunity set up</div><h3>Washed-out, with a reversion edge</h3>
    <p style="margin-bottom:8px">Oversold vs their own 2023 range and historically due to bounce — where adds have odds.</p>{adds_html}</div>
  <div class="card" style="border-top:3px solid #B22222"><div class="t" style="color:#B22222">▼ Crowding risk</div><h3>Extended, and vulnerable</h3>
    <p style="margin-bottom:8px">Stretched to the high end with a soft forward read — where trimming or waiting has odds.</p>{trims_html}</div>
</div>
<div class="sec">
  <h2>The 11 sectors — washed-out → extended</h2>
  <div class="sub">Each sector's position in its own 2023→current stretch range. Green = oversold (potential add), red = extended (potential trim). This is the map you talk a client through.</div>
  <div class="sectorbar">{sectors_strip}</div>
</div>
<div class="sec">
  <div class="sctabs">
    <button class="sctab on" data-tab="rotation" onclick="scTab('rotation')">Rotation map</button>
    <button class="sctab" data-tab="stretch" onclick="scTab('stretch')">Sub-industry stretch</button>
    <button class="sctab" data-tab="rsi" onclick="scTab('rsi')">Peer-Relative RSI</button>
    <button class="sctab" data-tab="ratios" onclick="scTab('ratios')">Relative-value</button>
    <a class="scmethod" href="advisor_method.html">How we build these →</a>
  </div>
  <div class="sctabpanel" data-panel="stretch" style="display:none">
    <div class="sub">The industry layer beneath the 11 sectors — banks, semis, software, pharma, miners, homebuilders and more. Same stretch lens: green = washed-out, red = extended. Click any tile for its profile.</div>
    <div class="sectorbar" style="margin-bottom:16px">{industries_strip}</div>
    <h3 style="font-size:15px;margin-bottom:4px">Themes</h3>
    <div class="sub" style="margin-bottom:10px">Cross-cutting exposures advisors field questions on.</div>
    <div class="sectorbar">{themes_strip}</div>
  </div>
  <div class="sctabpanel" data-panel="rotation">
    <div class="sub">Every sub-industry &amp; theme on the 4 / 13 / 26-week cycles at once, sorted into quadrants — <b style="color:#1B7A43">Leading</b>, <b style="color:#2D6A9F">Improving</b> (early rotation in), <b style="color:#8A6400">Weakening</b> (leaders rolling over), <b style="color:#B22222">Lagging</b>. Read a row left-to-right to see a move accelerate or fade.</div>
    <div class="rotgrid" style="margin-top:12px">
      {_quadcard('leading')}
      {_quadcard('improving')}
      {_quadcard('weakening')}
      {_quadcard('lagging')}
    </div>
  </div>
  <div class="sctabpanel" data-panel="rsi" style="display:none">
    <div class="sub">RSI of each name&rsquo;s <b>relative-strength line</b> vs a leave-one-out peer basket — high = overbought vs the group, low = oversold. The percentile bar is the sharper extreme gauge. Click any tile for the 10 / 21 / 65-day reads.</div>
    <h3 style="font-size:14px;margin-top:14px">The 11 sectors <span style="font-weight:500;color:#5C5346">· cap-weighted peer basket</span></h3>
    <div class="rsgrid">{rsi_sectors_html}</div>
    <h3 style="font-size:14px;margin-top:18px">Sub-industries &amp; themes <span style="font-weight:500;color:#5C5346">· equal-weighted peer basket</span></h3>
    <div class="rsgrid">{rsi_subs_html}</div>
  </div>
  <div class="sctabpanel" data-panel="ratios" style="display:none">
    <div class="sub">The relative-value spreads that frame risk appetite — each is the A&divide;B ratio run through the same stretch lens. <b style="color:#1B7A43">Green</b> = the spread is washed-out (the first name cheap vs the second); <b style="color:#B22222">red</b> = extended. Click any for its history.</div>
    <div class="sectorbar" style="margin-top:14px">{ratios_strip}</div>
  </div>
</div>
<script>function scTab(n){{document.querySelectorAll('.sctab').forEach(function(b){{b.classList.toggle('on',b.dataset.tab===n);}});document.querySelectorAll('.sctabpanel').forEach(function(p){{p.style.display=(p.dataset.panel===n)?'':'none';}});}}</script>
<div class="discl">Educational market context, not investment advice. "Stretch percentile" is where an ETF sits vs its own 2023→current distance-from-trend; the forward read is the 21-day median return from prior days in the same zone (overlapping — a context gauge, not a signal). "Peer-Relative RSI" is a Wilder RSI on a name's relative-strength line vs a leave-one-out basket of its peers — a rotation oscillator, not a signal to act. <b>Click any sector or name above</b> for its full profile. Computed live each build.</div>
<div style="text-align:center;margin-top:22px"><a class="cta" href="advisor_studies.html">Open the Research Library →</a></div>
"""

# ── shared click-panel — modal + rolling-return / RRG renderer (Compass & Board both use it) ──
SCMODAL_HTML = """
<div id="scmodal" onclick="if(event.target.id==='scmodal')scClose()">
  <div class="scmcard">
    <div class="scmhd"><h3 id="scmTitle"></h3><button class="scmx" onclick="scClose()" aria-label="close">×</button></div>
    <div class="scmsub" id="scmSub"></div>
    <div class="scmbody" id="scmBody"></div>
    <div class="scmfoot">Trailing total return over each window (price change to today) — a rolling-return profile: short windows read near-term drift, long windows the structural trend. Computed live each build · educational, not advice.</div>
  </div>
</div>"""
_PANEL_CODE = r"""
// Relative Rotation Graph — quadrant scatter with a 26-week tail (26w·13w·4w·1w·now)
function rrgSVG(tail,t){
  if(!tail||tail.length<2)return '';
  const rs=tail.map(p=>p[0]),ms=tail.map(p=>p[1]);
  let miX=Math.min(100,...rs),maX=Math.max(100,...rs),miY=Math.min(100,...ms),maY=Math.max(100,...ms);
  const pX=(maX-miX)*0.16||3,pY=(maY-miY)*0.16||3; miX-=pX;maX+=pX;miY-=pY;maY+=pY;
  const PX=38,PW=266,PY=14,PH=192, R=PX+PW, B=PY+PH;
  const sx=v=>PX+(v-miX)/(maX-miX)*PW, sy=v=>PY+(maY-v)/(maY-miY)*PH;
  const cx=sx(100),cy=sy(100), f=n=>n.toFixed(1);
  let s='<svg viewBox="0 0 320 242" class="rrgsvg" xmlns="http://www.w3.org/2000/svg">';
  s+='<rect x="'+f(cx)+'" y="'+PY+'" width="'+f(R-cx)+'" height="'+f(cy-PY)+'" fill="#1B7A43" opacity=".07"/>';
  s+='<rect x="'+f(cx)+'" y="'+f(cy)+'" width="'+f(R-cx)+'" height="'+f(B-cy)+'" fill="#C88A00" opacity=".07"/>';
  s+='<rect x="'+PX+'" y="'+f(cy)+'" width="'+f(cx-PX)+'" height="'+f(B-cy)+'" fill="#B22222" opacity=".07"/>';
  s+='<rect x="'+PX+'" y="'+PY+'" width="'+f(cx-PX)+'" height="'+f(cy-PY)+'" fill="#2D6A9F" opacity=".07"/>';
  s+='<line x1="'+f(cx)+'" y1="'+PY+'" x2="'+f(cx)+'" y2="'+B+'" stroke="#B9AE95" stroke-width="1" stroke-dasharray="3 3"/>';
  s+='<line x1="'+PX+'" y1="'+f(cy)+'" x2="'+R+'" y2="'+f(cy)+'" stroke="#B9AE95" stroke-width="1" stroke-dasharray="3 3"/>';
  s+='<rect x="'+PX+'" y="'+PY+'" width="'+PW+'" height="'+PH+'" fill="none" stroke="#E6DDCB" stroke-width="1"/>';
  s+='<text x="'+(R-4)+'" y="'+(PY+11)+'" text-anchor="end" class="rrgq" fill="#1B7A43">Leading</text>';
  s+='<text x="'+(R-4)+'" y="'+(B-5)+'" text-anchor="end" class="rrgq" fill="#C88A00">Weakening</text>';
  s+='<text x="'+(PX+4)+'" y="'+(B-5)+'" class="rrgq" fill="#B22222">Lagging</text>';
  s+='<text x="'+(PX+4)+'" y="'+(PY+11)+'" class="rrgq" fill="#2D6A9F">Improving</text>';
  let d='';tail.forEach((p,i)=>{d+=(i?'L':'M')+f(sx(p[0]))+' '+f(sy(p[1]))+' ';});
  s+='<path d="'+d+'" fill="none" stroke="#5C5346" stroke-width="1.6" opacity=".5"/>';
  tail.forEach((p,i)=>{const hd=i===tail.length-1,r=hd?5:1.8+i*0.7;
    s+='<circle cx="'+f(sx(p[0]))+'" cy="'+f(sy(p[1]))+'" r="'+f(r)+'" fill="'+(hd?'#1a2233':'#B7AD95')+'"'+(hd?' stroke="#fff" stroke-width="1.5"':'')+'/>';});
  const h=tail[tail.length-1],hx=sx(h[0]),right=hx>R-40;
  s+='<text x="'+f(right?hx-8:hx+8)+'" y="'+f(sy(h[1])-6)+'" text-anchor="'+(right?'end':'start')+'" class="rrghd">'+t+'</text>';
  s+='<text x="'+(PX+PW/2)+'" y="236" text-anchor="middle" class="rrgax">RS-Ratio · relative strength vs SPY →</text>';
  s+='<text x="11" y="'+(PY+PH/2)+'" text-anchor="middle" class="rrgax" transform="rotate(-90 11 '+(PY+PH/2)+')">Momentum ↑</text>';
  return s+'</svg>';
}
const _HZL={rrgspr:['Sprint','5-wk tail · 1-wk momentum · trading & hedge timing'],rrg:['Tactical','26-wk tail · 4-wk momentum · timing & hedge triggers'],rrg2q:['2-Quarter','26-wk tail · 26-wk momentum'],rrg5q:['5-Quarter','65-wk tail · 65-wk momentum · secular leadership']};
function rrgBlock(t,key){
  const tail=SCRR[t][key];
  if(!tail||tail.length<2)return '<div class="rrgcap">No tail at this horizon — not enough history.</div>';
  const h=tail[tail.length-1];
  const q=h[0]>=100?(h[1]>=100?['Leading','#1B7A43']:['Weakening','#C88A00']):(h[1]>=100?['Improving','#2D6A9F']:['Lagging','#B22222']);
  return '<div class="rrgttl">Relative Rotation vs SPY<span class="rrgtag" style="background:'+q[1]+'">'+q[0]+'</span></div>'
    +rrgSVG(tail,t)
    +'<div class="rrgcap"><b>'+_HZL[key][0]+'</b> · '+_HZL[key][1]+'. Right of center = outperforming SPY; above center = that lead is accelerating. The dark dot is today; follow the tail back in time.</div>';
}
let _curT=null;
function scPanel(t){
  const d=SCRR[t]; if(!d)return;
  _curT=t;
  const wins=[['5','5-day'],['15','15-day'],['21','21-day'],['65','65-day'],['200','200-day'],['500','500-day']];
  const vals=wins.map(w=>d.rr[w[0]]).filter(v=>v!=null&&isFinite(v));
  const mx=Math.max(1,...vals.map(v=>Math.abs(v)));
  const hasB=!!d.bands;
  let bars='';
  wins.forEach(w=>{
    const v=d.rr[w[0]];
    const clk=hasB&&d.bands[w[0]];
    const attr='<div class="rrrow'+(clk?' clk':'')+'" data-tf="'+w[0]+'">';
    if(v==null){bars+=attr+'<span class="rrlab">'+w[1]+'</span><span class="rrbar"><span class="rrmid"></span></span><span class="rrval">—</span></div>';return;}
    const pos=v>=0, wd=Math.abs(v)/mx*49;
    const fill=pos?'<span class="rrfill pos" style="left:50%;width:'+wd+'%"></span>':'<span class="rrfill neg" style="right:50%;width:'+wd+'%"></span>';
    const hint=clk?'<span class="rrmag">▸</span>':'';
    bars+=attr+'<span class="rrlab">'+w[1]+'</span><span class="rrbar"><span class="rrmid"></span>'+fill+'</span><span class="rrval '+(pos?'pos':'neg')+'">'+(pos?'+':'')+v+'%</span>'+hint+'</div>';
  });
  if(hasB)bars+='<div class="rrhint">▸ click any horizon for its rolling-return history &amp; ±2σ bands since 2021</div>';
  let rrgHtml='';
  if(d.rrg&&d.rrg.length>=2){
    const tg=[['rrgspr','Sprint'],['rrg','Tactical'],['rrg2q','2-Qtr'],['rrg5q','5-Qtr']].filter(x=>d[x[0]])
      .map(x=>'<button class="rhz'+(x[0]==='rrg'?' on':'')+'" data-rhz="'+x[0]+'">'+x[1]+'</button>').join('');
    rrgHtml='<div class="rrgwrap"><div class="rrghz">'+tg+'</div><div id="rrgHzBox">'+rrgBlock(t,'rrg')+'</div></div>';
  }
  let rsiHtml='';
  if(d.rsi){
    const basis=d.rsib==='cap'?'the cap-weighted basket of its peer sectors':'the equal-weighted basket of its peer sub-industries';
    const per=[['10','10-day'],['21','21-day'],['65','65-day']];
    const ord=v=>{const a=v%100; if(a>=11&&a<=13)return 'th'; const b=v%10; return b===1?'st':b===2?'nd':b===3?'rd':'th';};
    let rows='';
    per.forEach(p=>{
      const o=d.rsi[p[0]]; if(!o)return;
      const v=o.v, pc=o.pct;
      const col=v>=65?'#B22222':v>=55?'#C88A00':v>45?'#6A5F4A':v>35?'#3E7D52':'#1B7A43';
      const tag=pc>=85?'<span class="rsflag hi">stretched</span>':pc<=15?'<span class="rsflag lo">washed</span>':'';
      rows+='<div class="rsrow"><span class="rslab">'+p[1]+'</span><span class="rsv" style="color:'+col+'">'+v+'</span>'
        +'<span class="rspbar"><span class="rspfill" style="width:'+pc+'%;background:'+col+'"></span></span>'
        +'<span class="rspct">'+pc+ord(pc)+'</span>'+tag+'</div>';
    });
    rsiHtml='<div class="rsgwrap"><div class="rrgttl">Peer-Relative RSI<span class="rrgtag" style="background:#0E2340">'+(d.rsib==='cap'?'cap-wtd':'equal-wtd')+'</span></div>'
      +'<div class="rscap0">RSI of the relative-strength line of '+t+' vs '+basis+' (leave-one-out). The bar is where today sits in its own since-2021 range.</div>'
      +rows
      +'<div class="rrgcap">High = <b>overbought vs peers</b> (a rotation-out tell, not a sell); low = <b>oversold vs peers</b> (rotation-in). A relative line mean-reverts, so it rarely reaches the classic 70/30 — the <b>percentile</b> is the sharper read: &ge;85th is stretched vs its own history, &le;15th washed out.</div>'
      +(d.chart?'<button class="cvbtn">▤ Open price + peer-RSI chart</button>':'')+'</div>';
  }
  document.getElementById('scmTitle').innerHTML='<b>'+t+'</b> &nbsp;'+d.name;
  document.getElementById('scmSub').innerHTML='Rolling return by horizon &nbsp;·&nbsp; '+d.pct+aqOrd(d.pct)+'-pctile stretch &nbsp;·&nbsp; vs 200-day '+(d.d200>=0?'+':'')+d.d200+'%';
  document.getElementById('scmBody').innerHTML=bars+rrgHtml+rsiHtml;
  document.getElementById('scmodal').style.display='flex';
}
const _TFL={'5':'5-day','15':'15-day','21':'21-day','65':'65-day','200':'200-day','500':'500-day'};
function bandChart(t,tf){
  const d=SCRR[t]; if(!d||!d.bands||!d.bands[tf])return;
  const b=d.bands[tf], n=b.r.length;
  let vv=[]; for(let i=0;i<n;i++){vv.push(b.r[i]); if(b.u[i]!=null)vv.push(b.u[i]); if(b.l[i]!=null)vv.push(b.l[i]);}
  let mn=Math.min(0,...vv), mx=Math.max(0,...vv); const pad=(mx-mn)*0.08||1; mn-=pad; mx+=pad;
  const VW=560,VH=300,PX=46,PW=502,PY=14,PH=250,R=PX+PW,B=PY+PH;
  const sx=i=>PX+(n<=1?0:i/(n-1)*PW), sy=v=>PY+(mx-v)/(mx-mn)*PH, f=x=>x.toFixed(1);
  let s='<svg viewBox="0 0 '+VW+' '+VH+'" class="bcsvg" xmlns="http://www.w3.org/2000/svg">';
  for(let k=0;k<=4;k++){const gv=mn+(mx-mn)*k/4, gy=sy(gv); s+='<line x1="'+PX+'" y1="'+f(gy)+'" x2="'+R+'" y2="'+f(gy)+'" stroke="#F1EADC" stroke-width="1"/>'; s+='<text x="'+(PX-6)+'" y="'+f(gy+3)+'" text-anchor="end" class="bcax">'+gv.toFixed(0)+'%</text>';}
  (b.xt||[]).forEach(xt=>{const gx=sx(xt[0]); s+='<line x1="'+f(gx)+'" y1="'+PY+'" x2="'+f(gx)+'" y2="'+B+'" stroke="#F1EADC" stroke-width="1"/>'; s+='<text x="'+f(gx)+'" y="'+(B+15)+'" text-anchor="middle" class="bcax">'+xt[1]+'</text>';});
  const idxs=[]; for(let i=0;i<n;i++) if(b.u[i]!=null&&b.l[i]!=null) idxs.push(i);
  if(idxs.length>1){
    let p='M';
    idxs.forEach((i,k)=>{p+=(k?'L':'')+f(sx(i))+' '+f(sy(b.u[i]))+' ';});
    for(let k=idxs.length-1;k>=0;k--){const i=idxs[k]; p+='L'+f(sx(i))+' '+f(sy(b.l[i]))+' ';}
    p+='Z'; s+='<path d="'+p+'" fill="#2D6A9F" opacity=".10"/>';
    let pu='M',pl='M';
    idxs.forEach((i,k)=>{pu+=(k?'L':'')+f(sx(i))+' '+f(sy(b.u[i]))+' '; pl+=(k?'L':'')+f(sx(i))+' '+f(sy(b.l[i]))+' ';});
    s+='<path d="'+pu+'" fill="none" stroke="#2D6A9F" stroke-width="1" stroke-dasharray="3 3" opacity=".5"/>';
    s+='<path d="'+pl+'" fill="none" stroke="#2D6A9F" stroke-width="1" stroke-dasharray="3 3" opacity=".5"/>';
  }
  if(mn<0&&mx>0){const zy=sy(0); s+='<line x1="'+PX+'" y1="'+f(zy)+'" x2="'+R+'" y2="'+f(zy)+'" stroke="#C7BCA3" stroke-width="1"/>';}
  let pr='M'; for(let i=0;i<n;i++) pr+=(i?'L':'')+f(sx(i))+' '+f(sy(b.r[i]))+' ';
  s+='<path d="'+pr+'" fill="none" stroke="#0E2340" stroke-width="1.7"/>';
  s+='<rect x="'+PX+'" y="'+PY+'" width="'+PW+'" height="'+PH+'" fill="none" stroke="#E6DDCB"/>';
  s+='<circle cx="'+f(sx(n-1))+'" cy="'+f(sy(b.r[n-1]))+'" r="4" fill="#B8935A" stroke="#fff" stroke-width="1.5"/>';
  s+='</svg>';
  const zt=(b.z==null)?'':(' &nbsp;·&nbsp; <b>'+(b.z>=0?'+':'')+b.z+'σ</b> vs its 1-yr mean'+(Math.abs(b.z)>=2?' — <b style="color:#B22222">2σ extreme</b>':''));
  const html='<button class="bcback">‹ back to horizons</button>'
    +'<div class="bcttl">'+_TFL[tf]+' rolling return · <b>'+t+'</b> <span class="bcsub">since 2021 · rolling ±2σ band</span></div>'
    +s
    +'<div class="bccur">Now: <b class="'+(b.cur>=0?'pos':'neg')+'">'+(b.cur>=0?'+':'')+b.cur+'%</b>'+zt+'</div>'
    +'<div class="rrgcap">The dark line is the trailing '+_TFL[tf]+' return on every day since 2021; the shaded envelope is a rolling <b>1-year ±2σ</b> band of that series. When the line pushes outside the band, the move at that horizon is a ~2-sigma event versus its own recent history — statistically stretched.</div>';
  document.getElementById('scmBody').innerHTML=html;
}
function chartView(t){
  const d=SCRR[t]; if(!d||!d.chart)return;
  const c=d.chart, n=c.px.length;
  const VW=560, PX=42, PR=VW-12, PW=PR-PX;
  const sx=i=>PX+(n<=1?0:i/(n-1)*PW), f=x=>x.toFixed(1);
  const price={y0:14,h:130};
  const panes=[['r10','10-day',162,58],['r21','21-day',234,58],['r65','65-day',306,58]];
  const VH=398;
  let s='<svg viewBox="0 0 '+VW+' '+VH+'" class="cvsvg" xmlns="http://www.w3.org/2000/svg">';
  (c.xt||[]).forEach(xt=>{const gx=sx(xt[0]); s+='<line x1="'+f(gx)+'" y1="14" x2="'+f(gx)+'" y2="364" stroke="#F1EADC" stroke-width="1"/>'; s+='<text x="'+f(gx)+'" y="380" text-anchor="middle" class="bcax">'+xt[1]+'</text>';});
  let pmn=Math.min(...c.px), pmx=Math.max(...c.px); const pp=(pmx-pmn)*0.06||1; pmn-=pp; pmx+=pp;
  const psy=v=>price.y0+(pmx-v)/(pmx-pmn)*price.h;
  s+='<rect x="'+PX+'" y="'+price.y0+'" width="'+PW+'" height="'+price.h+'" fill="none" stroke="#E6DDCB"/>';
  for(let k=0;k<=2;k++){const gv=pmn+(pmx-pmn)*k/2,gy=psy(gv); s+='<line x1="'+PX+'" y1="'+f(gy)+'" x2="'+PR+'" y2="'+f(gy)+'" stroke="#F6F0E4"/>'; s+='<text x="'+(PX-5)+'" y="'+f(gy+3)+'" text-anchor="end" class="bcax">'+gv.toFixed(gv<20?1:0)+'</text>';}
  let pl='M'; for(let i=0;i<n;i++) pl+=(i?'L':'')+f(sx(i))+' '+f(psy(c.px[i]))+' ';
  s+='<path d="'+pl+'" fill="none" stroke="#0E2340" stroke-width="1.6"/>';
  s+='<circle cx="'+f(sx(n-1))+'" cy="'+f(psy(c.px[n-1]))+'" r="3.5" fill="#B8935A" stroke="#fff" stroke-width="1.2"/>';
  s+='<text x="'+(PX+3)+'" y="'+(price.y0+12)+'" class="cvlab">'+t+' price</text>';
  panes.forEach(pn=>{
    const key=pn[0],lab=pn[1],y0=pn[2],h=pn[3];
    const rsy=v=>y0+(100-v)/100*h;
    s+='<rect x="'+PX+'" y="'+f(rsy(100))+'" width="'+PW+'" height="'+f(rsy(70)-rsy(100))+'" fill="#B22222" opacity=".05"/>';
    s+='<rect x="'+PX+'" y="'+f(rsy(30))+'" width="'+PW+'" height="'+f(rsy(0)-rsy(30))+'" fill="#1B7A43" opacity=".05"/>';
    s+='<rect x="'+PX+'" y="'+y0+'" width="'+PW+'" height="'+h+'" fill="none" stroke="#E6DDCB"/>';
    [30,50,70].forEach(g=>{s+='<line x1="'+PX+'" y1="'+f(rsy(g))+'" x2="'+PR+'" y2="'+f(rsy(g))+'" stroke="#E9E0CE" stroke-dasharray="'+(g===50?'1 3':'3 3')+'"/>'; s+='<text x="'+(PX-5)+'" y="'+f(rsy(g)+3)+'" text-anchor="end" class="bcax">'+g+'</text>';});
    const arr=c[key];
    let rl='M'; for(let i=0;i<n;i++) rl+=(i?'L':'')+f(sx(i))+' '+f(rsy(arr[i]))+' ';
    s+='<path d="'+rl+'" fill="none" stroke="#6554C0" stroke-width="1.4"/>';
    const lv=arr[n-1];
    s+='<circle cx="'+f(sx(n-1))+'" cy="'+f(rsy(lv))+'" r="3" fill="#6554C0" stroke="#fff" stroke-width="1.2"/>';
    s+='<text x="'+(PX+3)+'" y="'+(y0+12)+'" class="cvlab">'+lab+' peer-RSI</text>';
    const lc=lv>=65?'#B22222':lv<=35?'#1B7A43':'#5C4A38';
    s+='<text x="'+(PR-2)+'" y="'+(y0+12)+'" text-anchor="end" class="cvval" fill="'+lc+'">'+lv+'</text>';
  });
  s+='</svg>';
  const html='<button class="bcback">‹ back</button>'
    +'<div class="bcttl">'+t+' · price &amp; peer-relative RSI <span class="bcsub">since 2021 · 10 / 21 / 65-day</span></div>'
    +s
    +'<div class="rrgcap">Top: '+t+' price. Below: the peer-relative RSI at each horizon — shaded red &ge;70 (overbought vs peers), green &le;30 (oversold). All four panes share the time axis, so you can line price turns up against where the relative RSIs were.</div>';
  document.getElementById('scmBody').innerHTML=html;
}
function scClose(){document.getElementById('scmodal').style.display='none';}
document.addEventListener('keydown',e=>{if(e.key==='Escape')scClose();});
document.addEventListener('click',e=>{
  if(!e.target||!e.target.closest)return;
  const bt=e.target.closest('.bevtg');                       // birds-eye horizon toggle (Tactical / 2Q / 5Q)
  if(bt){const sec=bt.closest('.bsec'),hz=bt.getAttribute('data-hz');
    sec.querySelectorAll('.bevtg').forEach(b=>b.classList.toggle('on',b===bt));
    sec.querySelectorAll('.bevpane').forEach(p=>p.classList.toggle('hidden',p.getAttribute('data-hz')!==hz));return;}
  const rz=e.target.closest('.rhz');                         // panel RRG horizon toggle
  if(rz&&_curT){const key=rz.getAttribute('data-rhz');
    document.querySelectorAll('.rhz').forEach(b=>b.classList.toggle('on',b===rz));
    document.getElementById('rrgHzBox').innerHTML=rrgBlock(_curT,key);return;}
  if(e.target.closest('.bcback')){if(_curT)scPanel(_curT);return;}
  if(e.target.closest('.cvbtn')){if(_curT)chartView(_curT);return;}
  const row=e.target.closest('.rrrow.clk');
  if(row&&_curT)bandChart(_curT,row.getAttribute('data-tf'));
});
"""
SCPANEL_JS = "<script>\nconst SCRR=" + _RR_JSON + ";\n" + _PANEL_CODE + "\n</script>"
# panel drill-down styles (rolling-return ±2σ band chart) — injected into every page that hosts the click-panel
PANEL_XCSS = """<style>
.rrrow.clk{cursor:pointer;border-radius:6px;transition:background .12s}
.rrrow.clk:hover{background:#F1EBDD}
.rrmag{color:#B8935A;font-weight:800;margin-left:5px;font-size:12px}
.rrhint{font-size:12px;color:#5C5346;margin-top:9px;font-style:italic}
.bcback{border:1px solid #D8CBB2;background:#fff;color:#5C4A38;border-radius:8px;padding:5px 12px;font-size:12px;font-weight:700;cursor:pointer;font-family:inherit;margin-bottom:12px}
.bcback:hover{background:#F4EFE4}
.bcttl{font-size:14.5px;font-weight:800;color:#0E2340;margin-bottom:6px}
.bcttl .bcsub{font-size:12px;font-weight:600;color:#5C5346}
.bcsvg{width:100%;height:auto;display:block;margin:4px 0}
.bcax{font-size:12px;font-weight:700;fill:#5C5346}
.bccur{font-size:13px;color:#5C4A38;margin:8px 0 2px}
.bccur .pos{color:#1B7A43}.bccur .neg{color:#B22222}
.rsgwrap{margin-top:16px;border-top:1px solid #EFE7D6;padding-top:12px}
.rscap0{font-size:12px;color:#6A5F4A;line-height:1.5;margin:4px 0 10px}
.rsrow{display:flex;align-items:center;gap:9px;margin:7px 0}
.rslab{flex:0 0 52px;font-size:12px;color:#6A5F4A;font-weight:700;text-align:right}
.rsv{flex:0 0 30px;font-size:16px;font-weight:800;text-align:center;font-variant-numeric:tabular-nums}
.rspbar{flex:1;position:relative;height:8px;background:#F0E9DB;border-radius:5px;overflow:hidden}
.rspfill{position:absolute;left:0;top:0;bottom:0;border-radius:5px}
.rspct{flex:0 0 46px;font-size:12px;font-weight:700;color:#5C4A38;text-align:right;font-variant-numeric:tabular-nums}
.rsflag{flex:0 0 auto;font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.03em;padding:1px 6px;border-radius:10px}
.rsflag.hi{background:#F6E4E4;color:#B22222}.rsflag.lo{background:#E4F2E9;color:#1B7A43}
.cvbtn{margin-top:12px;border:none;background:#0E2340;color:#fff;border-radius:8px;padding:8px 15px;font-size:12px;font-weight:800;cursor:pointer;font-family:inherit}
.cvbtn:hover{background:#16345a}
.cvsvg{width:100%;height:auto;display:block;margin:4px 0}
.cvlab{font-size:12px;font-weight:800;fill:#5C5346}
.cvval{font-size:12px;font-weight:800}
.rrghz{display:flex;gap:6px;margin:6px 0 4px}
.rhz{border:1px solid #D8CBB2;background:#fff;color:#6A5F4A;border-radius:7px;padding:4px 11px;font-size:12px;font-weight:800;cursor:pointer;font-family:inherit}
.rhz.on{background:#0E2340;color:#fff;border-color:#0E2340}
</style>"""
compass_body = compass_body + SCMODAL_HTML + SCPANEL_JS
COMPASS_CSS = f"""<style>
.sctabs{{display:flex;gap:4px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #E6DDCB;margin-bottom:18px}}
.sctab{{font-size:13.5px;font-weight:700;padding:10px 16px;border:none;background:none;color:#6A5F4A;cursor:pointer;border-bottom:2px solid transparent;margin-bottom:-1px}}
.sctab:hover{{color:{NAVY}}} .sctab.on{{color:{NAVY};border-bottom-color:{GOLD}}}
.scmethod{{margin-left:auto;font-size:12px;font-weight:700;color:{NAVY};align-self:center}}
.scitem{{border-top:1px solid #EFE7D6;padding:8px 0;cursor:pointer;transition:background .12s}} .scitem:first-of-type{{border-top:none}}
.scitem:hover{{background:#FAF6EE}}
.sctop{{display:flex;align-items:baseline;gap:7px;flex-wrap:wrap}} .scn{{color:#6A5F4A;font-size:12px}}
.scpct{{margin-left:auto;font-weight:700;font-size:12px}} .scbot{{font-size:12px;color:#5C4A38;margin-top:2px}}
.scarrow{{color:{NAVY};font-weight:800;font-size:12px;margin-left:6px}} .scitem:hover .scarrow{{color:{GOLD}}}
.scnone{{color:#5C5346;font-size:13px;padding:6px 0}}
.sectorbar{{display:grid;grid-template-columns:repeat(auto-fit,minmax(84px,1fr));gap:8px}}
.sechip{{background:#fff;border:1px solid #E6DDCB;border-radius:9px;padding:10px 6px;text-align:center;border-top:4px solid #ccc;cursor:pointer;transition:box-shadow .12s,transform .12s}}
.sechip:hover{{box-shadow:0 6px 16px rgba(14,35,64,.12);transform:translateY(-2px)}}
.sechip.green{{border-top-color:#1B7A43}} .sechip.amber{{border-top-color:#C88A00}} .sechip.red{{border-top-color:#B22222}}
.sechip .st{{font-weight:800;font-size:14px}} .sechip .sp{{font-size:18px;font-weight:800;color:{NAVY}}} .sechip .sp span{{font-size:12px;color:#5C5346}}
.sechip .snm{{font-size:12px;color:#6A5F4A;line-height:1.2;margin-top:2px}}
.sechip .sr{{font-size:12px;color:#5C5346;margin-top:4px;padding-top:4px;border-top:1px solid #F0E9DA}} .sechip .sr b{{font-weight:800}}
#scmodal{{display:none;position:fixed;inset:0;background:rgba(14,35,64,.55);z-index:200;align-items:center;justify-content:center;padding:20px}}
.scmcard{{background:#fff;border-radius:14px;max-width:460px;width:100%;padding:20px 24px 18px;box-shadow:0 24px 70px rgba(0,0,0,.35);max-height:90vh;overflow:auto}}
.rrgwrap{{margin-top:16px;border-top:1px solid #EFE7D6;padding-top:12px}}
.rrgttl{{font-size:12px;font-weight:800;color:{NAVY};letter-spacing:.02em;display:flex;align-items:center;gap:8px}}
.rrgtag{{color:#fff;font-size:12px;font-weight:800;padding:2px 8px;border-radius:20px;letter-spacing:.04em;text-transform:uppercase}}
.rrgsvg{{width:100%;height:auto;display:block;margin:8px 0 2px}}
.rrgq{{font-size:12px;font-weight:800;letter-spacing:.03em;opacity:.85}}
.rrghd{{font-size:12px;font-weight:800;fill:#1a2233}}
.rrgax{{font-size:12px;font-weight:700;fill:#5C5346}}
.rrgcap{{font-size:12px;color:#6A5F4A;line-height:1.5;margin-top:4px}}
.scmhd{{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}}
.scmhd h3{{font-size:19px;font-weight:800;color:{NAVY};line-height:1.2}} .scmhd h3 b{{color:{GOLD}}}
.scmx{{border:none;background:none;font-size:26px;line-height:1;color:#5C5346;cursor:pointer;padding:0}}
.scmsub{{font-size:12px;color:#6A5F4A;margin:2px 0 14px}}
.rrrow{{display:flex;align-items:center;gap:11px;margin:8px 0}}
.rrlab{{flex:0 0 54px;font-size:12px;color:#6A5F4A;font-weight:700;text-align:right}}
.rrbar{{flex:1;position:relative;height:17px;background:#F4F1EA;border-radius:4px}}
.rrmid{{position:absolute;left:50%;top:0;bottom:0;width:1px;background:#D8CBAF}}
.rrfill{{position:absolute;top:2px;bottom:2px;border-radius:3px}}
.rrfill.pos{{background:#1B7A43}} .rrfill.neg{{background:#B22222}}
.rrval{{flex:0 0 56px;font-size:12.5px;font-weight:800;text-align:right;font-variant-numeric:tabular-nums}}
.rrval.pos{{color:#1B7A43}} .rrval.neg{{color:#B22222}}
.scmfoot{{font-size:12px;color:#5C5346;line-height:1.5;margin-top:14px;border-top:1px solid #EFE7D6;padding-top:10px}}
.rotgrid{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
@media(max-width:640px){{.rotgrid{{grid-template-columns:1fr}}}}
.quad{{background:#fff;border:1px solid #E6DDCB;border-radius:11px;padding:14px 16px}}
.qh{{font-size:13.5px;font-weight:800}} .qs{{font-size:12px;color:#5C5346;margin:1px 0 8px}}
.qhdr{{display:grid;grid-template-columns:1fr 46px 46px 46px;gap:4px;font-size:12px;font-weight:800;color:{MUTED};text-transform:uppercase;text-align:right;padding:0 2px 4px;border-bottom:1px solid #EFE7D6}}
.rotm{{display:grid;grid-template-columns:1fr 46px 46px 46px;gap:4px;align-items:baseline;padding:6px 2px;border-bottom:1px solid #F3ECDD;cursor:pointer}}
.rotm:hover{{background:#FAF6EE}} .rotm:last-child{{border-bottom:none}}
.rmnm{{grid-column:1;font-size:12px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}} .rmnm b{{color:{NAVY}}} .rmnm span{{color:#6A5F4A;font-size:12px}}
.rmcyc{{grid-column:2 / 5;display:grid;grid-template-columns:46px 46px 46px;gap:4px}}
.cyv{{font-size:12px;font-weight:700;text-align:right;font-variant-numeric:tabular-nums}}
.rsgrid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin-top:8px}}
.rstile{{background:#fff;border:1px solid #E6DDCB;border-radius:10px;padding:9px 11px;cursor:pointer;transition:box-shadow .12s,transform .12s}}
.rstile:hover{{box-shadow:0 6px 16px rgba(14,35,64,.12);transform:translateY(-2px)}}
.rstt{{font-size:12px;color:#6A5F4A;line-height:1.2;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;margin-bottom:5px}} .rstt b{{color:{NAVY};font-size:12px}}
.rstb{{display:flex;align-items:center;gap:7px}}
.rsval{{flex:0 0 auto;font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}}
.rspb{{flex:1;position:relative;height:7px;background:#F0E9DB;border-radius:5px;overflow:hidden}} .rspb span{{position:absolute;left:0;top:0;bottom:0;border-radius:5px}}
.rspp{{flex:0 0 auto;font-size:12px;font-weight:800;color:#5C4A38;font-variant-numeric:tabular-nums}} .rspp i{{font-style:normal;font-size:12px;color:#5C5346;font-weight:700}}
</style>"""
(WEB / "advisor_sectors.html").write_text(
    chrome("compass", "Sector Compass — AlphaQuery for Advisors", compass_body).replace("</head>", COMPASS_CSS + PANEL_XCSS + "</head>"),
    encoding="utf-8")

# ═══════════════════════════════════════════════════════════════════════════
#  THE BOARD — advisor command center (Board-style layout) + birds-eye RRG
# ═══════════════════════════════════════════════════════════════════════════
_QC = {"leading": "#1B7A43", "improving": "#2D6A9F", "weakening": "#C88A00", "lagging": "#B22222"}
def _quad_of(h):
    return ("leading"   if h[0] >= 100 and h[1] >= 100 else
            "improving" if h[0] <  100 and h[1] >= 100 else
            "weakening" if h[0] >= 100 and h[1] <  100 else "lagging")

def _rrg_label_layout(heads, cx, cy, VW, VH, R, B, PX, PY):
    """Greedy de-collider: place each ticker label at the first non-overlapping slot,
    preferring the radially-outward direction; fall back to an outer ring + leader line."""
    import math
    CW, LH = 6.3, 11.0                                   # per-char width & label height (font 9.5, bold)
    def _box(ax, ay, anc, w):
        x0 = ax if anc == "start" else (ax - w if anc == "end" else ax - w / 2)
        return (x0 - 1, ay - 8.5, x0 + w + 1, ay + 3.0)  # x0,y0,x1,y1  (baseline at ay)
    def _hit(a, b):
        return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
    def _inb(bx):
        return bx[0] >= 22 and bx[2] <= VW - 3 and bx[1] >= 10 and bx[3] <= VH - 14
    # fixed obstacles: the four quadrant corner captions, so tickers never hide under them
    placed = [(R - 8 - 52, PY + 11, R - 8, PY + 23), (R - 8 - 66, B - 19, R - 8, B - 7),
              (PX + 8, B - 19, PX + 8 + 56, B - 7), (PX + 8, PY + 11, PX + 8 + 66, PY + 23)]
    dirs = [(0, "start"), (180, "end"), (-90, "up"), (90, "dn"),
            (-45, "start"), (-135, "end"), (45, "start"), (135, "end")]
    out = {}
    for hd in sorted(heads, key=lambda h: (h["hx"] - cx) ** 2 + (h["hy"] - cy) ** 2):  # crowded centre first
        hx, hy = hd["hx"], hd["hy"]; w = len(hd["t"]) * CW + 3
        oang = math.degrees(math.atan2(hy - cy, hx - cx)) if (hx != cx or hy != cy) else -90
        best, bestpen = None, 1e9
        for ring, leader in ((8.0, False), (17.0, True), (27.0, True), (38.0, True)):
            for ang, kind in sorted(dirs, key=lambda d: abs(((d[0] - oang + 180) % 360) - 180)):
                a = math.radians(ang); dx, dy = math.cos(a) * ring, math.sin(a) * ring
                if kind == "start":  ax, ay, anc = hx + dx + 2, hy + dy + 3.5, "start"
                elif kind == "end":  ax, ay, anc = hx + dx - 2, hy + dy + 3.5, "end"
                elif kind == "up":   ax, ay, anc = hx, hy - ring, "middle"
                else:                ax, ay, anc = hx, hy + ring + 6, "middle"
                bx = _box(ax, ay, anc, w)
                if not _inb(bx): continue
                pen = sum(1 for pb in placed if _hit(bx, pb))
                if pen == 0: best, bestpen = (ax, ay, anc, bx, leader), 0; break
                if pen < bestpen: best, bestpen = (ax, ay, anc, bx, leader), pen
            if bestpen == 0: break
        ax, ay, anc, bx, leader = best
        placed.append(bx)
        out[id(hd)] = dict(ax=ax, ay=ay, anc=anc, leader=leader, lxc=ax, lyc=ay - 3)
    return out

def birdseye_rrg(items, key="rrg"):
    """Server-rendered RRG scatter — every member as a dot + short direction tail, one field · `key` picks the horizon."""
    items = [it for it in items if it.get(key) and len(it[key]) >= 3]
    if not items: return '<div class="scnone" style="padding:24px">No tails at this horizon (insufficient history).</div>'
    VW, VH, PX, PW, PY, PH = 760, 476, 50, 646, 20, 400
    R, B = PX + PW, PY + PH
    pts = [p for it in items for p in it[key][-3:]]
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    miX, maX = min([100] + xs), max([100] + xs)
    miY, maY = min([100] + ys), max([100] + ys)
    padX = (maX - miX) * 0.06 or 3; padY = (maY - miY) * 0.06 or 3
    miX -= padX; maX += padX; miY -= padY; maY += padY
    sx = lambda v: PX + (v - miX) / (maX - miX) * PW
    sy = lambda v: PY + (maY - v) / (maY - miY) * PH
    cx, cy = sx(100), sy(100)
    s = [f'<svg viewBox="0 0 {VW} {VH}" class="bevsvg" xmlns="http://www.w3.org/2000/svg">']
    s += [f'<rect x="{cx:.1f}" y="{PY}" width="{R-cx:.1f}" height="{cy-PY:.1f}" fill="#1B7A43" opacity=".06"/>',
          f'<rect x="{cx:.1f}" y="{cy:.1f}" width="{R-cx:.1f}" height="{B-cy:.1f}" fill="#C88A00" opacity=".06"/>',
          f'<rect x="{PX}" y="{cy:.1f}" width="{cx-PX:.1f}" height="{B-cy:.1f}" fill="#B22222" opacity=".06"/>',
          f'<rect x="{PX}" y="{PY}" width="{cx-PX:.1f}" height="{cy-PY:.1f}" fill="#2D6A9F" opacity=".06"/>',
          f'<rect x="{PX}" y="{PY}" width="{PW}" height="{PH}" fill="none" stroke="#E6DDCB"/>',
          f'<line x1="{cx:.1f}" y1="{PY}" x2="{cx:.1f}" y2="{B}" stroke="#C7BCA3" stroke-dasharray="4 4"/>',
          f'<line x1="{PX}" y1="{cy:.1f}" x2="{R}" y2="{cy:.1f}" stroke="#C7BCA3" stroke-dasharray="4 4"/>',
          f'<text x="{R-8}" y="{PY+21}" text-anchor="end" class="bevq" fill="#1B7A43">LEADING</text>',
          f'<text x="{R-8}" y="{B-9}" text-anchor="end" class="bevq" fill="#C88A00">WEAKENING</text>',
          f'<text x="{PX+8}" y="{B-9}" class="bevq" fill="#B22222">LAGGING</text>',
          f'<text x="{PX+8}" y="{PY+21}" class="bevq" fill="#2D6A9F">IMPROVING</text>']
    heads = []
    for it in items:
        tail = it[key][-3:]; h = tail[-1]
        heads.append(dict(it=it, t=it["t"], tail=tail, col=_QC[_quad_of(h)],
                          hx=sx(h[0]), hy=sy(h[1])))
    lay = _rrg_label_layout(heads, cx, cy, VW, VH, R, B, PX, PY)
    for hd in heads:                                 # tails first, so dots + labels sit on top
        d = "".join(("M" if i == 0 else "L") + f"{sx(p[0]):.1f} {sy(p[1]):.1f} " for i, p in enumerate(hd["tail"]))
        s.append(f'<path d="{d}" fill="none" stroke="{hd["col"]}" stroke-width="1.4" opacity=".33"/>')
    for hd in heads:
        pl = lay[id(hd)]; hx, hy, col, t = hd["hx"], hd["hy"], hd["col"], hd["t"]
        led = (f'<line x1="{hx:.1f}" y1="{hy:.1f}" x2="{pl["lxc"]:.1f}" y2="{pl["lyc"]:.1f}" '
               f'stroke="{col}" stroke-width=".6" opacity=".4"/>') if pl["leader"] else ''
        s.append(f'<g class="bevpt" onclick="scPanel(\'{t}\')">{led}'
                 f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="11" fill="transparent"/>'
                 f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="4.3" fill="{col}" stroke="#fff" stroke-width="1"/>'
                 f'<text x="{pl["ax"]:.1f}" y="{pl["ay"]:.1f}" text-anchor="{pl["anc"]}" class="bevlab" fill="{col}">{t}</text></g>')
    s.append(f'<text x="{PX+PW/2:.0f}" y="{VH-7}" text-anchor="middle" class="bevax">RS-Ratio · relative strength vs SPY  →</text>')
    s.append(f'<text x="15" y="{PY+PH/2:.0f}" text-anchor="middle" class="bevax" transform="rotate(-90 15 {PY+PH/2:.0f})">RS-Momentum  ↑</text>')
    s.append('</svg>')
    return "".join(s)

# horizon toggle + 3 stacked RRG panes (Tactical / 2-Quarter / 5-Quarter), one shown at a time
_HZ = [("rrgspr", "Sprint", "1-wk momentum"), ("rrg", "Tactical", "4-wk momentum"),
       ("rrg2q", "2-Quarter", "26-wk momentum"), ("rrg5q", "5-Quarter", "65-wk momentum")]
_HZ_DEF = "rrg"                                          # Tactical is the default view
def bev_block(items):
    tg = "".join(f'<button class="bevtg{" on" if k == _HZ_DEF else ""}" data-hz="{k}">{lbl}<span> · {sub}</span></button>'
                 for k, lbl, sub in _HZ)
    panes = "".join(f'<div class="bevpane{"" if k == _HZ_DEF else " hidden"}" data-hz="{k}">{birdseye_rrg(items, k)}</div>'
                    for k, _, _ in _HZ)
    return f'<div class="bevtoggle">{tg}</div><div class="bevwrap">{panes}</div>'

# ── bucket tables ─────────────────────────────────────────────────────────────
def _btrow_stretch(r, i):
    fwd = f'{r["fwd_med"]:+.1f}%' if r.get("fwd_med") is not None else "—"
    win = f'{int(r["fwd_win"])}%' if r.get("fwd_win") is not None else "—"
    fc  = "#1B7A43" if (r.get("fwd_med") or 0) >= 0 else "#B22222"
    dc  = "#1B7A43" if r["d200"] >= 0 else "#B22222"
    return (f'<tr onclick="scPanel(\'{r["t"]}\')"><td class="rk">{i}</td>'
            f'<td class="inst"><b>{r["t"]}</b> <span>{r["name"]}</span></td>'
            f'<td>{int(r["pct"])}<span class="th">{ordinal_suffix(int(r["pct"]))}</span></td>'
            f'<td style="color:{dc};font-weight:700">{r["d200"]:+.1f}%</td>'
            f'<td style="color:{fc};font-weight:700">{fwd}</td><td>{win}</td></tr>')
def _btable_stretch(rows, empty):
    if not rows: return f'<div class="bempty">{empty}</div>'
    body = "".join(_btrow_stretch(r, i) for i, r in enumerate(rows, 1))
    return ('<p class="scrollhint">Swipe sideways to see every column.</p>'
            '<div class="btwrap"><table class="bt"><thead><tr><th>#</th>'
            '<th class="lft">Sector / sub-industry</th><th>Stretch</th><th>vs 200-day</th>'
            f'<th>21d fwd</th><th>Win</th></tr></thead><tbody>{body}</tbody></table></div>')
def _cyc_td(v):
    if v is None: return '<td>—</td>'
    c = "#1B7A43" if v >= 0 else "#B22222"
    return f'<td style="color:{c};font-weight:700">{v:+.1f}%</td>'
def _btrow_rot(r, i):
    c = r.get("cyc", {})
    return (f'<tr onclick="scPanel(\'{r["t"]}\')"><td class="rk">{i}</td>'
            f'<td class="inst"><b>{r["t"]}</b> <span>{r["name"]}</span></td>'
            f'{_cyc_td(c.get("w4"))}{_cyc_td(c.get("w13"))}{_cyc_td(c.get("w26"))}</tr>')
def _btable_rot(rows, empty):
    if not rows: return f'<div class="bempty">{empty}</div>'
    body = "".join(_btrow_rot(r, i) for i, r in enumerate(rows, 1))
    return ('<p class="scrollhint">Swipe sideways to see every column.</p>'
            '<div class="btwrap"><table class="bt"><thead><tr><th>#</th>'
            '<th class="lft">Name</th><th>4-wk</th><th>13-wk</th><th>26-wk</th>'
            f'</tr></thead><tbody>{body}</tbody></table></div>')

_lead = [r for r in _rot_map if r.get("quad") == "leading"]
_impr = [r for r in _rot_map if r.get("quad") == "improving"]
_weak = [r for r in _rot_map if r.get("quad") == "weakening"]
_lag  = [r for r in _rot_map if r.get("quad") == "lagging"]
_adds = sc.get("adds", []); _trims = sc.get("trims", [])
_bstat = lambda lbl, val, sub: f'<div class="becell"><div class="beh">{lbl}</div><div class="bev">{val}</div><div class="bes">{sub}</div></div>'
_bstats = (_bstat("Sub-sectors", str(len(_rot_map)), "tracked vs SPY")
           + _bstat("Add odds", str(len(_adds)), "washed-out + edge")
           + _bstat("Trim odds", str(len(_trims)), "extended + soft")
           + _bstat("● Leading", str(len(_lead)), f"+ {len(_impr)} improving")
           + _bstat("Breadth", part_s + "%", "large-caps &gt; 200-day"))

board_body = f"""
<div class="bthesis">
  <div class="bt1">◆ The read — tilt toward opportunity, away from crowding</div>
  <div class="bt2">One screen for the whole allocation picture. Every sector, sub-industry and theme mapped by where it sits in its own <b>stretch range</b> and how it's rotating <b>relative to the S&amp;P 500</b> — then the actionable edges bucketed.
  <b style="color:#7BE0A6">Green lanes = odds favor adding</b> (washed-out with a reversion edge); <b style="color:#F1A6A6">red = odds favor trimming</b> (extended, soft forward read).
  Rotation is benchmark-relative: <b>Leading</b> names are out front, <b>Improving</b> names are the early rotation-in. Probability-first — a map of where the odds sit, not a prediction.</div>
</div>
<div class="begrid">{_bstats}</div>

<div class="bsec">
  <div class="bkick">S&amp;P sectors · relative rotation vs SPY</div>
  <h2>The 11 sectors at a glance</h2>
  <div class="bsub">The SPDR sectors (XLK, XLF, XLE, XLI, XLP …) mapped the same way — <b>right</b> of center is outperforming the S&amp;P 500, <b>above</b> center means that lead is accelerating. Toggle the <b>horizon</b>: <b>Sprint</b> (1-wk momentum — the trading &amp; hedge-timing radar), <b>Tactical</b> (4-wk), and <b>2-Quarter</b> / <b>5-Quarter</b> (26- / 65-wk momentum — the strategic, secular-leadership read). On the longer horizons the dots crawl and it's an <i>arc/trajectory</i> read, not a mean-reversion one. <b>Click any dot</b> for its full profile.</div>
  <div class="bevkey"><span><i style="background:#1B7A43"></i>Leading</span><span><i style="background:#2D6A9F"></i>Improving</span><span><i style="background:#C88A00"></i>Weakening</span><span><i style="background:#B22222"></i>Lagging</span></div>
  {bev_block([r for r in sc.get('sectors', []) if r.get('rrg')])}
</div>

<div class="bsec">
  <div class="bkick">Sub-industries + themes · relative rotation vs SPY</div>
  <h2>The whole field at a glance</h2>
  <div class="bsub">Every sub-industry and theme plotted at once — <b>right</b> of center is outperforming the S&amp;P, <b>above</b> center means that lead is accelerating. Each dot's short tail shows its path over the last 4 weeks, so you can read the direction of travel. Clockwise drift — Leading → Weakening → Lagging → Improving → back to Leading — is the normal rotation cycle. <b>Click any dot</b> for its full profile and 26-week tail.</div>
  <div class="bevkey"><span><i style="background:#1B7A43"></i>Leading</span><span><i style="background:#2D6A9F"></i>Improving</span><span><i style="background:#C88A00"></i>Weakening</span><span><i style="background:#B22222"></i>Lagging</span></div>
  {bev_block(_rot_map)}
</div>

<div class="blanes">
  <div class="blane">
    <div class="blh green"><span class="bln">◎ Where odds favor ADDING</span><span class="bld">washed-out vs their own range, with a positive forward read</span></div>
    {_btable_stretch(_adds, "Nothing washed-out enough to flag right now.")}
  </div>
  <div class="blane">
    <div class="blh red"><span class="bln">▼ Where odds favor TRIMMING</span><span class="bld">stretched to the high end with a soft forward read</span></div>
    {_btable_stretch(_trims, "Nothing stretched enough to flag right now.")}
  </div>
</div>
<div class="blanes">
  <div class="blane">
    <div class="blh green"><span class="bln">● Leadership — out front</span><span class="bld">strong trend, still carrying momentum (4 / 13 / 26-week)</span></div>
    {_btable_rot(_lead, "Nothing in the leading quadrant.")}
  </div>
  <div class="blane">
    <div class="blh blue"><span class="bln">↗ Rotating in — the early move</span><span class="bld">trailing on trend but momentum turning up first</span></div>
    {_btable_rot(_impr, "Nothing rotating up right now.")}
  </div>
</div>
<div class="blanes">
  <div class="blane">
    <div class="blh amber"><span class="bln">↘ Rolling over — crowded leaders to watch</span><span class="bld">still-strong trend but momentum fading (the trims-in-waiting)</span></div>
    {_btable_rot(_weak, "Nothing rolling over.")}
  </div>
  <div class="blane">
    <div class="blh grey"><span class="bln">· Lagging — behind and soft</span><span class="bld">weak trend, momentum not yet turning</span></div>
    {_btable_rot(_lag, "Nothing lagging.")}
  </div>
</div>

<div class="discl">A read-only synthesis of the live Sector Compass — the same stretch and rotation math, organized as one command board. "Stretch" is where an ETF sits vs its own 2023→current distance-from-trend; the forward read is the 21-day median return from prior days in the same zone (overlapping — a context gauge, not a signal). Rotation is measured relative to the S&amp;P 500. Educational market context — <b>not investment advice</b>, not a recommendation. Computed live each build · {sc.get('asof', updated)}.</div>
<div style="text-align:center;margin-top:22px"><a class="cta" href="advisor_sectors.html">Open the Sector Compass →</a></div>
"""
board_body = board_body + SCMODAL_HTML + SCPANEL_JS

BOARD_CSS = f"""<style>
.bthesis{{background:{NAVY};color:#E7EDF5;border-radius:12px;padding:16px 20px;margin:8px 0 14px}}
.bt1{{font-size:15px;font-weight:800;color:#fff;margin-bottom:5px}}
.bt2{{font-size:12.5px;line-height:1.6;color:#C4D0E0}} .bt2 b{{color:#fff}}
.begrid{{display:flex;flex-wrap:wrap;gap:1px;background:#E6DDCB;border:1px solid #E6DDCB;border-radius:10px;overflow:hidden;margin-bottom:20px}}
.becell{{flex:1 1 130px;background:#fff;padding:11px 14px}}
.beh{{font-size:12px;color:#5C5346;text-transform:uppercase;letter-spacing:.4px;font-weight:700}}
.bev{{font-size:21px;font-weight:800;color:{NAVY};font-variant-numeric:tabular-nums;margin-top:2px}}
.bes{{font-size:12px;color:#5C5346;margin-top:1px}}
.bsec{{margin:6px 0 20px}}
.bkick{{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:{LABEL}}}
.bsec h2{{font-size:20px;font-weight:800;color:{NAVY};margin:2px 0 4px}}
.bsub{{font-size:12.5px;color:#5C4A38;line-height:1.6;max-width:720px}}
.bevkey{{display:flex;gap:16px;flex-wrap:wrap;margin:12px 0 4px;font-size:12px;font-weight:700;color:#5C4A38}}
.bevkey span{{display:flex;align-items:center;gap:5px}} .bevkey i{{width:11px;height:11px;border-radius:3px;display:inline-block}}
.bevwrap{{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:10px 8px;overflow-x:auto}}
.bevsvg{{width:100%;max-width:100%;height:auto;display:block}}
@media(max-width:720px){{.bevwrap{{overflow-x:auto}}.bevsvg{{min-width:520px}}}}
.bevtoggle{{display:flex;gap:7px;margin:6px 0 8px;flex-wrap:wrap}}
.bevtg{{border:1px solid #C9BFA6;background:#fff;color:#5C4A38;border-radius:8px;padding:6px 13px;font-size:12px;font-weight:800;cursor:pointer;font-family:inherit}}
.bevtg span{{font-weight:500;color:#5C5346;font-size:12px}}
.bevtg.on{{background:{NAVY};color:#fff;border-color:{NAVY}}} .bevtg.on span{{color:#AEBBCE}}
.bevpane.hidden{{display:none}}
.bevq{{font-size:12px;font-weight:800;letter-spacing:.08em;opacity:.5}}
.bevlab{{font-size:12px;font-weight:800;paint-order:stroke;stroke:#fff;stroke-width:2.4px;stroke-linejoin:round}}
.bevax{{font-size:12px;font-weight:700;fill:#5C5346}}
.bevpt{{cursor:pointer}} .bevpt:hover .bevlab{{font-size:12px}} .bevpt:hover circle:nth-child(2){{r:6}}
.blanes{{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:16px}}
.blanes,.blane{{min-width:0;max-width:100%}}
.btwrap{{width:100%}}
.blh{{border-left:4px solid #ccc;padding:2px 0 2px 10px;margin-bottom:8px}}
.blh .bln{{font-size:14.5px;font-weight:800;display:block;line-height:1.2}}
.blh .bld{{font-size:12px;color:#5C5346}}
.blh.green{{border-color:#1B7A43}} .blh.green .bln{{color:#1B7A43}}
.blh.red{{border-color:#B22222}} .blh.red .bln{{color:#B22222}}
.blh.blue{{border-color:#2D6A9F}} .blh.blue .bln{{color:#2D6A9F}}
.blh.amber{{border-color:#C88A00}} .blh.amber .bln{{color:#8A6400}}
.blh.grey{{border-color:#5C5346}} .blh.grey .bln{{color:#6A5F4A}}
.btwrap{{overflow-x:auto;border:1px solid #E6DDCB;border-radius:9px;max-width:100%}}
.btwrap table td.inst{{position:sticky;left:0;background:#fff;z-index:1}}
.btwrap table th.lft{{position:sticky;left:0;background:{NAVY};color:#D7E0EC;z-index:1}}
table.bt{{width:100%;border-collapse:collapse;font-size:12px;background:#fff}}
table.bt th{{background:{NAVY};color:#D7E0EC;padding:7px 8px;font-size:12px;font-weight:700;text-align:right;white-space:nowrap}}
table.bt th.lft{{text-align:left}}
table.bt td{{padding:7px 8px;text-align:right;border-top:1px solid #F1EADC;font-variant-numeric:tabular-nums;white-space:nowrap}}
table.bt tr{{cursor:pointer;transition:background .1s}} table.bt tbody tr:hover{{background:#FAF6EE}}
.bt .rk{{color:{MUTED};font-weight:700}}
.bt .inst{{text-align:left}} .bt .inst b{{color:{NAVY}}} .bt .inst span{{color:#6A5F4A;font-size:12px}}
.bt .th{{font-size:12px;color:{MUTED}}}
.bempty{{background:#fff;border:1px dashed #D8CBB2;border-radius:9px;padding:14px;color:#5C5346;font-size:12px;text-align:center}}
@media(max-width:720px){{.blanes{{grid-template-columns:1fr}}}}
/* shared click-panel styles reused from Compass */
#scmodal{{display:none;position:fixed;inset:0;background:rgba(14,35,64,.55);z-index:200;align-items:center;justify-content:center;padding:20px}}
.scmcard{{background:#fff;border-radius:14px;max-width:460px;width:100%;padding:20px 24px 18px;box-shadow:0 24px 70px rgba(0,0,0,.35);max-height:90vh;overflow:auto}}
.scmhd{{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}}
.scmhd h3{{font-size:19px;font-weight:800;color:{NAVY};line-height:1.2}} .scmhd h3 b{{color:{GOLD}}}
.scmx{{border:none;background:none;font-size:26px;line-height:1;color:#5C5346;cursor:pointer;padding:0}}
.scmsub{{font-size:12px;color:#6A5F4A;margin:2px 0 14px}}
.rrrow{{display:flex;align-items:center;gap:11px;margin:8px 0}}
.rrlab{{flex:0 0 54px;font-size:12px;color:#6A5F4A;font-weight:700;text-align:right}}
.rrbar{{flex:1;position:relative;height:17px;background:#F4F1EA;border-radius:4px}}
.rrmid{{position:absolute;left:50%;top:0;bottom:0;width:1px;background:#C7BCA3}}
.rrfill{{position:absolute;top:0;bottom:0;border-radius:3px}} .rrfill.pos{{background:#1B7A43}} .rrfill.neg{{background:#B22222}}
.rrval{{flex:0 0 52px;font-size:12px;font-weight:800;text-align:left}} .rrval.pos{{color:#1B7A43}} .rrval.neg{{color:#B22222}}
.scmfoot{{font-size:12px;color:#5C5346;margin-top:14px;line-height:1.5;border-top:1px solid #EFE7D6;padding-top:10px}}
.rrgwrap{{margin-top:16px;border-top:1px solid #EFE7D6;padding-top:12px}}
.rrgttl{{font-size:12px;font-weight:800;color:{NAVY};letter-spacing:.02em;display:flex;align-items:center;gap:8px}}
.rrgtag{{color:#fff;font-size:12px;font-weight:800;padding:2px 8px;border-radius:20px;letter-spacing:.04em;text-transform:uppercase}}
.rrgsvg{{width:100%;height:auto;display:block;margin:8px 0 2px}}
.rrgq{{font-size:12px;font-weight:800;letter-spacing:.03em;opacity:.85}}
.rrghd{{font-size:12px;font-weight:800;fill:#1a2233}}
.rrgax{{font-size:12px;font-weight:700;fill:#5C5346}}
.rrgcap{{font-size:12px;color:#6A5F4A;line-height:1.5;margin-top:4px}}
</style>"""
(WEB / "advisor_board.html").write_text(
    chrome("board", "The Board — AlphaQuery for Advisors", board_body).replace("</head>", BOARD_CSS + PANEL_XCSS + "</head>"),
    encoding="utf-8")

# ═══════════════════════════════════════════════════════════════════════════
#  THE RRG — standalone Relative Rotation Graph tab (fast-reference landing)
#  Reuses the birds-eye scatter (bev_block) + rotation quadrant tables; the
#  horizon toggle and click-through drill-down come from SCPANEL_JS.
# ═══════════════════════════════════════════════════════════════════════════
_bevkey = ('<div class="bevkey"><span><i style="background:#1B7A43"></i>Leading</span>'
           '<span><i style="background:#2D6A9F"></i>Improving</span>'
           '<span><i style="background:#C88A00"></i>Weakening</span>'
           '<span><i style="background:#B22222"></i>Lagging</span></div>')
rrg_body = f"""
<div class="bsec" style="border-bottom:none;padding-bottom:4px">
  <div class="bkick" style="color:{LABEL}">The rotation map · fast reference</div>
  <h2 style="margin:2px 0 2px">Relative Rotation Graph</h2>
  <div class="bsub">Where everything sits versus the S&amp;P 500 on one graph — <b>right</b> of center is outperforming SPY, <b>above</b> center means that lead is accelerating. Four quadrants: <b style="color:#1B7A43">Leading</b> (out front), <b style="color:#2D6A9F">Improving</b> (the early rotation-in), <b style="color:#8A6400">Weakening</b> (crowded leaders rolling over), <b style="color:#B22222">Lagging</b>. Toggle the horizon — <b>Sprint</b> / <b>Tactical</b> / <b>2-Quarter</b> / <b>5-Quarter</b> — and <b>click any dot</b> for its full profile. As of {sc.get('asof', updated)}.</div>
</div>
<div class="bsec">
  <div class="bkick">S&amp;P sectors · relative rotation vs SPY</div>
  <h2>The 11 sectors at a glance</h2>
  {_bevkey}
  {bev_block([r for r in sc.get('sectors', []) if r.get('rrg')])}
</div>
<div class="bsec">
  <div class="bkick">Sub-industries + themes · relative rotation vs SPY</div>
  <h2>The whole field at a glance</h2>
  <div class="bsub">Every sub-industry and theme plotted at once — each dot's short tail is its path over the last 4 weeks, so you can read the direction of travel. Clockwise drift (Leading → Weakening → Lagging → Improving) is the normal rotation cycle.</div>
  {_bevkey}
  {bev_block(_rot_map)}
</div>
<div class="blanes">
  <div class="blane"><div class="blh green"><span class="bln">● Leadership — out front</span><span class="bld">strong trend, still carrying momentum (4 / 13 / 26-week)</span></div>
    {_btable_rot(_lead, "Nothing in the leading quadrant.")}</div>
  <div class="blane"><div class="blh blue"><span class="bln">↗ Rotating in — the early move</span><span class="bld">trailing on trend but momentum turning up first</span></div>
    {_btable_rot(_impr, "Nothing rotating up right now.")}</div>
</div>
<div class="blanes">
  <div class="blane"><div class="blh amber"><span class="bln">↘ Rolling over — crowded leaders to watch</span><span class="bld">still-strong trend but momentum fading</span></div>
    {_btable_rot(_weak, "Nothing rolling over.")}</div>
  <div class="blane"><div class="blh grey"><span class="bln">· Lagging — behind and soft</span><span class="bld">weak trend, momentum not yet turning</span></div>
    {_btable_rot(_lag, "Nothing lagging.")}</div>
</div>
<div class="discl">Relative Rotation Graph vs the S&amp;P 500 — RS-Ratio (relative strength) on the x-axis, RS-Momentum on the y-axis, 100 = the benchmark. A companion snapshot to the Sector Compass. Educational market context — <b>not investment advice</b>, not a recommendation. Computed live each build · {sc.get('asof', updated)}.</div>
<div style="text-align:center;margin-top:22px"><a class="cta" href="advisor_sectors.html">Open the Sector Compass →</a></div>
"""
rrg_body = rrg_body + SCMODAL_HTML + SCPANEL_JS
(WEB / "advisor_rrg.html").write_text(
    chrome("rrg", "Relative Rotation Graph — AlphaQuery for Advisors", rrg_body).replace("</head>", BOARD_CSS + PANEL_XCSS + "</head>"),
    encoding="utf-8")
print("Saved: advisor_rrg.html")

# ═══════════════════════════════════════════════════════════════════════════
#  THE DAILY NOTE — editorials in editorials/<ID>/ (see editorials/README.md)
# ═══════════════════════════════════════════════════════════════════════════
# With no note on file the nav hides this page and the body says so. Do not invent a note.
(WEB / "advisor_daily.html").write_text(
    chrome("daily", "The Daily Note — AlphaQuery for Advisors", daily_page_body(_EDITORIALS)).replace("</head>", EDITORIAL_CSS + "</head>"),
    encoding="utf-8")
publish_articles(WEB, chrome, _EDITORIALS)

# ── the private recorder (captures WAV in-browser via Web Audio; saves to the local audio folder) ──
record_body = r"""
<div class="sec" style="margin-top:8px">
  <div class="kick">Advisor tool · private</div>
  <h2 style="margin-top:4px">Record the Daily Note</h2>
  <div class="sub">Audio stays on this machine — <b>nothing is uploaded from this page</b>. This recorder does not publish the Daily Note. A note is an editorial in <code>editorials/</code> (see <code>editorials/README.md</code>).</div>
</div>
<div class="rec">
  <div class="recfield"><label for="rTitle">Title</label><input id="rTitle" placeholder="e.g. Fed day and the concentration tape"></div>
  <div class="recfield"><label for="rDate">Date</label><input id="rDate" type="date"></div>
  <div class="recfield col"><label for="rTx">Transcript <span class="ropt">optional</span></label><textarea id="rTx" rows="4" placeholder="Type or paste what you said — it publishes as a readable transcript under the audio. Saved alongside the recording. Leave blank to skip."></textarea></div>
  <div class="recbar">
    <button id="rRec" class="rbtn rec">● Record</button>
    <button id="rStop" class="rbtn" disabled>■ Stop</button>
    <span id="rTimer" class="rtimer">0:00</span>
    <span id="rLevel" class="rlevel"><i id="rLevelBar"></i></span>
  </div>
  <audio id="rPrev" class="dnaudio" controls style="display:none;margin:6px 0"></audio>
  <div class="recbar">
    <button id="rSave" class="rbtn save" disabled>⬇ Save to audio folder</button>
    <button id="rReset" class="rbtn ghost" disabled>↺ Re-record</button>
  </div>
  <div id="rMsg" class="recmsg"></div>
  <div class="rechelp"><b>This recorder does not publish the Daily Note.</b> Save keeps a recording on your machine. The note itself is an editorial: a folder in <code>editorials/</code> with <code>note.md</code>, the PDF, and the exhibit images. Then run <code>python advisor.py</code>. See <code>editorials/README.md</code>.</div>
</div>
<script>
(function(){
  var $=function(id){return document.getElementById(id);};
  var TARGET_SR=16000;
  var ctx,stream,proc,srcNode,analyser,levelRAF,chunks=[],recSR=48000,recording=false,t0,timer,wavBlob=null,dirHandle=null;
  var now=new Date(),pad=function(n){return String(n).padStart(2,'0');};
  $('rDate').value=now.getFullYear()+'-'+pad(now.getMonth()+1)+'-'+pad(now.getDate());
  function fmtT(s){var m=Math.floor(s/60),ss=Math.floor(s%60);return m+':'+(ss<10?'0':'')+ss;}
  function drawLevel(){
    if(!analyser)return;
    var buf=new Uint8Array(analyser.fftSize); analyser.getByteTimeDomainData(buf);
    var peak=0; for(var i=0;i<buf.length;i++){var vv=Math.abs(buf[i]-128); if(vv>peak)peak=vv;}
    $('rLevelBar').style.width=Math.min(100,peak/128*160)+'%';
    levelRAF=requestAnimationFrame(drawLevel);
  }
  async function start(){
    try{ stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}}); }
    catch(e){ $('rMsg').textContent='Microphone access was blocked. Allow the mic and try again.'; return; }
    ctx=new (window.AudioContext||window.webkitAudioContext)();
    recSR=ctx.sampleRate;
    srcNode=ctx.createMediaStreamSource(stream);
    analyser=ctx.createAnalyser(); analyser.fftSize=512; srcNode.connect(analyser);
    proc=ctx.createScriptProcessor(4096,1,1);
    chunks=[];
    proc.onaudioprocess=function(e){ if(!recording)return; chunks.push(new Float32Array(e.inputBuffer.getChannelData(0))); };
    srcNode.connect(proc); proc.connect(ctx.destination);
    recording=true; t0=Date.now();
    $('rRec').disabled=true; $('rStop').disabled=false; $('rSave').disabled=true; $('rReset').disabled=true;
    $('rPrev').style.display='none'; wavBlob=null;
    timer=setInterval(function(){$('rTimer').textContent=fmtT((Date.now()-t0)/1000);},250);
    drawLevel();
    $('rMsg').textContent='Recording… speak naturally.';
  }
  function stop(){
    recording=false; clearInterval(timer); cancelAnimationFrame(levelRAF); $('rLevelBar').style.width='0%';
    try{ proc.disconnect(); srcNode.disconnect(); stream.getTracks().forEach(function(t){t.stop();}); ctx.close(); }catch(e){}
    var len=0,i; for(i=0;i<chunks.length;i++)len+=chunks[i].length;
    var buf=new Float32Array(len),o=0; for(i=0;i<chunks.length;i++){buf.set(chunks[i],o);o+=chunks[i].length;}
    var ds=downsample(buf,recSR,TARGET_SR);
    wavBlob=encodeWAV(ds,TARGET_SR);
    $('rPrev').src=URL.createObjectURL(wavBlob); $('rPrev').style.display='block';
    $('rRec').disabled=false; $('rStop').disabled=true; $('rSave').disabled=false; $('rReset').disabled=false;
    $('rMsg').textContent='Recorded '+fmtT(ds.length/TARGET_SR)+' · '+(wavBlob.size/1048576).toFixed(1)+' MB. Preview below, then save.';
  }
  function downsample(buf,from,to){
    if(to>=from)return buf;
    var ratio=from/to,n=Math.floor(buf.length/ratio),out=new Float32Array(n),i;
    for(i=0;i<n;i++)out[i]=buf[Math.floor(i*ratio)];
    return out;
  }
  function encodeWAV(samples,sr){
    var b=new ArrayBuffer(44+samples.length*2),v=new DataView(b),i;
    function ws(off,s){for(var j=0;j<s.length;j++)v.setUint8(off+j,s.charCodeAt(j));}
    ws(0,'RIFF');v.setUint32(4,36+samples.length*2,true);ws(8,'WAVE');ws(12,'fmt ');
    v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
    v.setUint32(24,sr,true);v.setUint32(28,sr*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
    ws(36,'data');v.setUint32(40,samples.length*2,true);
    var o=44; for(i=0;i<samples.length;i++){var s=Math.max(-1,Math.min(1,samples[i]));v.setInt16(o,s<0?s*0x8000:s*0x7FFF,true);o+=2;}
    return new Blob([v],{type:'audio/wav'});
  }
  function fname(){
    var dt=$('rDate').value||new Date().toISOString().slice(0,10);
    var t=($('rTitle').value||'').trim().replace(/[^\w \-]+/g,'').replace(/\s+/g,' ');
    return dt+(t?'__'+t:'')+'.wav';
  }
  function dl(blob,nm){ var a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download=nm; document.body.appendChild(a); a.click(); a.remove(); }
  async function save(){
    if(!wavBlob)return;
    var name=fname(), tx=($('rTx').value||'').trim(), txName=name.replace(/\.wav$/,'.txt'), pngName=name.replace(/\.wav$/,'.png');
    var txBlob=tx?new Blob([tx],{type:'text/plain'}):null;
    if(window.showDirectoryPicker){
      try{
        if(!dirHandle)dirHandle=await window.showDirectoryPicker({mode:'readwrite'});
        var fh=await dirHandle.getFileHandle(name,{create:true});
        var w=await fh.createWritable(); await w.write(wavBlob); await w.close();
        if(txBlob){ var tfh=await dirHandle.getFileHandle(txName,{create:true}); var tw=await tfh.createWritable(); await tw.write(txBlob); await tw.close(); }
        $('rMsg').innerHTML='Saved <b>'+name+'</b> on this machine. This recording is not the Daily Note. Add the editorial under <code>editorials/</code> (see editorials/README.md), then run <code>python advisor.py</code>.';
        return;
      }catch(e){ if(e&&e.name==='AbortError'){ $('rMsg').textContent='Save cancelled.'; return; } }
    }
    dl(wavBlob,name); if(txBlob) dl(txBlob,txName);
    $('rMsg').innerHTML='Downloaded <b>'+name+'</b>. This recording is not the Daily Note. Add the editorial under <code>editorials/</code> (see editorials/README.md), then run <code>python advisor.py</code>.';
  }
  function reset(){ wavBlob=null; $('rPrev').style.display='none'; $('rSave').disabled=true; $('rReset').disabled=true; $('rTimer').textContent='0:00'; $('rMsg').textContent=''; }
  $('rRec').onclick=start; $('rStop').onclick=stop; $('rSave').onclick=save; $('rReset').onclick=reset;
})();
</script>
"""
RECORD_CSS = """<style>
.rec{background:#fff;border:1px solid #E6DDCB;border-radius:16px;padding:22px 24px;max-width:640px}
.recfield{display:flex;align-items:center;gap:12px;margin-bottom:12px}
.recfield.col{flex-direction:column;align-items:stretch;gap:6px}
.recfield label{flex:0 0 46px;font-size:12px;font-weight:800;color:#5C4A38}
.recfield.col label{flex:none} .ropt{font-weight:500;color:#A08A6A;font-size:12px}
.recfield input{flex:1;border:1px solid #D8CBB2;border-radius:8px;padding:9px 11px;font-size:14px;font-family:inherit;color:#1A1508;background:#fff}
.recfield textarea{border:1px solid #D8CBB2;border-radius:8px;padding:9px 11px;font-size:13.5px;font-family:inherit;color:#1A1508;background:#fff;resize:vertical;line-height:1.6}
.recbar{display:flex;align-items:center;gap:12px;margin:14px 0}
.rbtn{border:none;border-radius:9px;padding:10px 18px;font-size:14px;font-weight:800;cursor:pointer;font-family:inherit;background:#0E2340;color:#fff}
.rbtn:disabled{opacity:.4;cursor:default}
.rbtn.rec{background:#B22222}
.rbtn.save{background:#1B7A43}
.rbtn.ghost{background:#EFE7D6;color:#5C4A38}
.rtimer{font-size:18px;font-weight:800;color:#0E2340;font-variant-numeric:tabular-nums}
.rlevel{flex:1;height:8px;background:#F0E9DB;border-radius:5px;overflow:hidden;max-width:180px}
.rlevel i{display:block;height:100%;width:0;background:#B8935A;transition:width .06s}
.recmsg{font-size:13px;color:#5C4A38;margin:8px 0;min-height:20px}
.recmsg code,.rechelp code,.rec code{background:#F4EFE4;padding:1px 5px;border-radius:4px;font-size:12px}
.rechelp{font-size:12px;color:#5C5346;line-height:1.7;border-top:1px solid #EFE7D6;padding-top:12px;margin-top:6px}
</style>"""
# The public Daily Note is editorials/<ID>/ (editorials/README.md), published above.
# This recorder is the operator page. web/desk_gate.js lists advisor_record.html as an
# internal page, so anonymous visitors and firm logins do not get it. The public note
# does not link here. A saved recording is not a note. Do not invent one.
# The recorder stays off the public site. A leftover file from an older build
# is removed so the next deploy cannot publish it.
_record_pub = WEB / "advisor_record.html"
if _record_pub.exists():
    _record_pub.unlink()
_priv = Path(__file__).parent / "advisor_private"
_priv.mkdir(exist_ok=True)
(_priv / "advisor_record.html").write_text(
    chrome("record", "Record the Daily Note — AlphaQuery for Advisors", record_body).replace("</head>", RECORD_CSS + "</head>"),
    encoding="utf-8")
print(f"Saved: advisor_daily.html ({len(_EDITORIALS)} note{'' if len(_EDITORIALS)==1 else 's'}); recorder kept in advisor_private/")

# ── Factors — Cross-Asset & Factor Weekly (wraps the standalone XAW research note) ──
import re as _re_xaw
_xaw_fp = WEB / "advisor_factors_note.html"
_xaw_issue = _xaw_asof = None
if _xaw_fp.exists():
    _xt = _xaw_fp.read_text(encoding="utf-8")
    _mi = _re_xaw.search(r'"issue":\s*(\d+)', _xt)
    _ma = _re_xaw.search(r'"asof":\s*"([^"]+)"', _xt)
    _xaw_issue = _mi.group(1) if _mi else None
    _xaw_asof = _ma.group(1) if _ma else None
_xaw_meta = (f"Issue {_xaw_issue} · week ending {_xaw_asof}" if _xaw_issue and _xaw_asof else "Refreshes weekly")
# The PDF must be THIS issue. The note's issue is the ISO week (AQI-RN-YYYY-XAW-NN).
# Linking the highest XAW number on disk advertised an older note under the current header.
_xaw_year = xaw_year(_xaw_asof)
_xaw_pdf = xaw_pdf_for_issue(
    [p.name for p in WEB.glob("AQI-RN-*XAW-*.pdf")], _xaw_issue, _xaw_year) if _xaw_issue else None
_xaw_notebtn = (f'<a href="{_xaw_pdf}" target="_blank" rel="noopener" style="display:inline-block;'
                f'padding:8px 16px;background:{NAVY};color:#fff;border-radius:8px;text-decoration:none;'
                f'font-size:12.5px;font-weight:700">&#128196; Read the full Issue {_xaw_issue} note (PDF) &rarr;</a>'
                if _xaw_pdf else "")

# ── Factor Leadership dashboard (RS lines · RRG · momentum + base-rate scorecard) ──
_fl_fp = WEB / "data" / "factor_leadership.json"
FL = json.loads(_fl_fp.read_text(encoding="utf-8")) if _fl_fp.exists() else None
_PLOTLY_FL = '<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>'
LEAD_CSS = """<style>
.fltab{width:100%;border-collapse:collapse;font-size:13.5px}
.fltab th{text-align:right;font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;color:#5C5346;padding:0 10px 8px;border-bottom:1px solid #E6DDCB;white-space:nowrap}
.fltab th:first-child,.fltab td:first-child{text-align:left}
.leadtab th:nth-child(2),.leadtab td:nth-child(2){text-align:left}
.fltab td{padding:8px 10px;border-bottom:1px solid #F0E9DB}
.fltab tr:last-child td{border-bottom:none}
.fltab tbody tr:hover{background:#FAF7F0}
.flbtn{font:inherit;font-size:12.5px;font-weight:600;padding:5px 12px;border:1px solid #D8CBAF;background:#fff;color:#0E2340;border-radius:7px;cursor:pointer}
.flbtn.on{background:#0E2340;color:#fff;border-color:#0E2340}
.flctl{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
.flctl .g{display:flex;gap:6px}
.flchart{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:10px 8px}
.fttabs{display:flex;gap:2px;flex-wrap:wrap;border-bottom:2px solid #E6DDCB;margin:8px 0 18px}
.fttab{font:inherit;font-size:13.5px;font-weight:700;color:#6A5F4A;background:none;border:none;border-bottom:3px solid transparent;padding:9px 15px;margin-bottom:-2px;cursor:pointer;white-space:nowrap}
.fttab:hover{color:#0E2340}
.fttab.on{color:#0E2340;border-bottom-color:var(--accent)}
.ftpanel{display:none}
.ftpanel.on{display:block;animation:ftfade .18s ease}
@keyframes ftfade{from{opacity:.3}to{opacity:1}}
.fclick{cursor:pointer;color:#0E2340}
.fclick:hover{text-decoration:underline;text-decoration-color:var(--accent)}
.fmov{display:none;position:fixed;inset:0;background:rgba(20,22,26,.5);z-index:200;align-items:flex-start;justify-content:center;padding:34px 16px;overflow:auto}
.fmbox{background:#fff;border-radius:14px;max-width:780px;width:100%;padding:20px 24px;box-shadow:0 20px 60px rgba(0,0,0,.32)}
.fmhead{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:2px solid var(--accent);padding-bottom:10px}
.fmbrand{font-size:12px;font-weight:800;letter-spacing:.5px;color:#0E2340;text-transform:uppercase}
.fmtitle{font-size:20px;font-weight:800;margin-top:3px;color:#1A1508}
.fmact{display:flex;gap:8px;align-items:center}
.fmx{background:none;border:none;font-size:24px;color:#5C5346;cursor:pointer;line-height:1;padding:0 2px}
.fmfoot{font-size:12px;color:#5C5346;margin-top:12px;border-top:1px solid #E6DDCB;padding-top:8px;line-height:1.5}
@media print{
  body.fprint .top,body.fprint .foot{display:none!important}
  body.fprint .wrap>*:not(.fmov){display:none!important}
  body.fprint .fmov{position:static;display:block!important;background:#fff;padding:0;overflow:visible}
  body.fprint .fmbox{box-shadow:none;max-width:100%;border:none;padding:0}
  body.fprint .fmact,body.fprint .flctl{display:none!important}
  body.fprint{background:#fff}
}
</style>"""

if FL:
    _QCOL = {"Leading": "#1B7A43", "Improving": "#2D6A9F", "Weakening": "#C88A00", "Lagging": "#B22222"}
    def _qchip(q):
        return (f'<span style="display:inline-block;padding:2px 9px;border-radius:20px;font-size:12px;'
                f'font-weight:700;color:#fff;background:{_QCOL.get(q,"#5C5346")}">{q}</span>')
    def _mcol(v):
        if v is None:
            return '<td style="text-align:right;color:#5C5346">&mdash;</td>'
        c = "#1B7A43" if v > 0 else "#B22222" if v < 0 else "#5C5346"
        return (f'<td style="text-align:right;color:{c};font-weight:600;font-variant-numeric:tabular-nums">'
                f'{"+" if v>0 else ""}{v:.1f}%</td>')
    _srows = ""
    for _r in FL["lead"]:
        _b = FL["base"].get(_r["t"], {})
        if _b.get("med") is not None:
            _m = _b["med"]; _mc = "#1B7A43" if _m > 0 else "#B22222" if _m < 0 else "#5C5346"
            _br = f'<b style="color:{_mc}">{"+" if _m>0 else ""}{_m:.1f}%</b> median &middot; {_b["pos"]}% beat &middot; n={_b["n"]}'
        else:
            _br = f'<span style="color:#5C5346">n={_b.get("n",0)} &mdash; too thin</span>'
        _srows += (f'<tr><td class="fclick" style="font-weight:600" onclick="openFactor(\'{_r["t"]}\')">{_r["n"]}</td><td>{_qchip(_r["quad"])}</td>'
                   f'{_mcol(_r["m3"])}{_mcol(_r["m6"])}{_mcol(_r["m12"])}'
                   f'<td style="text-align:right;font-size:12px;color:#4A4030">{_br}</td></tr>')
    _P = FL.get("perf", [])
    def _pheat(v, mx):
        if v is None:
            return '<td style="text-align:right;color:#5C5346">&mdash;</td>'
        a = min(0.82, abs(v) / (mx or 1))
        bg = f"rgba(27,122,67,{a:.2f})" if v > 0 else f"rgba(178,34,34,{a:.2f})" if v < 0 else "transparent"
        tc = "#fff" if a > 0.72 else "#1A1508"
        return (f'<td style="text-align:right;background:{bg};color:{tc};font-weight:600;'
                f'font-variant-numeric:tabular-nums">{"+" if v>0 else ""}{v:.1f}%</td>')
    def _ptable(weeks, rankwk, minw):
        cols = [(f"w{wk}", f"{wk}w") for wk in weeks]
        mx = {k: (max((abs(r[k]) for r in _P if r.get(k) is not None), default=1) or 1) for k, _ in cols}
        rows = "".join(f'<tr><td class="fclick" style="font-weight:600" onclick="openFactor(\'{r["t"]}\')">' + r["n"] + '</td>'
                       + "".join(_pheat(r.get(k), mx[k]) for k, _ in cols) + '</tr>'
                       for r in sorted(_P, key=lambda r: -(r.get(f"w{rankwk}") if r.get(f"w{rankwk}") is not None else -999)))
        heads = "".join(f'<th>{lbl}</th>' for _, lbl in cols)
        return (f'<p class="scrollhint">Swipe sideways to see every horizon. The factor name stays put.</p>'
                f'<div class="table-scroll"><table class="fltab" style="min-width:{minw}px">'
                f'<thead><tr><th>Factor</th>{heads}</tr></thead><tbody>{rows}</tbody></table></div>')
    perf_html = f"""
<div class="sec" style="margin-top:8px">
  <div class="kick">Performance scan &middot; total return</div>
  <h2>Factor performance across horizons</h2>
  <div class="sub">Total return over each window &mdash; warmer = stronger. The fast read before the leadership detail below.</div>
  <div style="font-size:12px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:#5C5346;margin:4px 0 6px">Short &middot; 1&ndash;12 weeks</div>
  {_ptable([1, 4, 6, 8, 12], 12, 520)}
  <div style="font-size:12px;font-weight:800;letter-spacing:.5px;text-transform:uppercase;color:#5C5346;margin:22px 0 6px">Long &middot; 26&ndash;104 weeks</div>
  {_ptable([26, 39, 52, 65, 78, 104], 52, 640)}
</div>
"""
    panel_lead = f"""
<div class="sec" style="margin-top:6px">
  <div class="kick">Factor leadership · live</div>
  <h2>Who&rsquo;s actually leading &mdash; and which way it&rsquo;s rotating</h2>
  <div class="sub">Relative strength (each factor vs the S&amp;P 500), the direction it&rsquo;s rotating, and what that
    state has historically meant for the <b>next quarter</b>. Trend and rotation carry information a single week doesn&rsquo;t. As of {FL['asof']}. <b>Click any factor</b> for its return chart.</div>
  <p class="scrollhint">Swipe sideways to see every column. The factor name stays put.</p>
  <div class="table-scroll"><table class="fltab leadtab" style="min-width:660px">
    <thead><tr><th>Factor</th><th>Trend</th><th>3M</th><th>6M</th><th>12M rel. S&amp;P</th><th>Next quarter, when here (base rate)</th></tr></thead>
    <tbody>{_srows}</tbody></table></div>
  <div class="discl" style="margin-top:12px">Base rate = every prior time this factor sat in its current rotation quadrant, the
    median forward-quarter return <i>relative to the S&amp;P</i> and how often it beat it. Odds from history &mdash; not a forecast.</div>
</div>
"""
    panel_rs = f"""
<div class="sec" style="margin-top:6px">
  <div class="kick">Relative strength &middot; not an oscillator</div>
  <h2>Cumulative performance vs the benchmark</h2>
  <div class="sub">Each line is a factor&rsquo;s total return <b>relative to the benchmark</b>, rebased to 100 at the window
    start &mdash; rising = leading, falling = lagging. Switch the benchmark to Equal-Weight to strip the mega-cap distortion. Click a name in the legend to isolate it.</div>
  <div class="flctl">
    <span style="font-size:12px;color:#5C5346;font-weight:700">BENCHMARK</span>
    <div class="g"><button class="flbtn rsb on" onclick="rsBench('SPY',this)">vs S&amp;P 500</button><button class="flbtn rsb" onclick="rsBench('RSP',this)">vs Equal-Weight</button></div>
    <span style="font-size:12px;color:#5C5346;font-weight:700;margin-left:8px">WINDOW</span>
    <div class="g"><button class="flbtn rsr" onclick="rsRange('1W',this)">1W</button><button class="flbtn rsr" onclick="rsRange('4W',this)">4W</button><button class="flbtn rsr" onclick="rsRange('8W',this)">8W</button><button class="flbtn rsr on" onclick="rsRange('15M',this)">15M</button><button class="flbtn rsr" onclick="rsRange('3Y',this)">3Y</button><button class="flbtn rsr" onclick="rsRange('5Y',this)">5Y</button></div>
  </div>
  <div class="flchart"><div id="rschart" style="width:100%;height:420px"></div></div>
</div>
"""
    panel_rrg = f"""
<div class="sec" style="margin-top:6px">
  <div class="kick">Rotation map &middot; RRG</div>
  <h2>Where each factor sits in its cycle</h2>
  <div class="sub">Relative strength (x) against the momentum of that strength (y), with a 26-week tail.
    <b style="color:#1B7A43">Leading</b> stays strong, <b style="color:#2D6A9F">Improving</b> is rotating in,
    <b style="color:#8A6400">Weakening</b> is rolling over, <b style="color:#B22222">Lagging</b> is out of favor. The tail is the path; the dot is now.</div>
  <div class="flchart"><div id="rrgchart" style="width:100%;height:460px"></div></div>
</div>
"""
    _LEAD_JS_TMPL = """<script>
const FL=__FL__;
const PAL=['#0E2340','#B8935A','#1B7A43','#B22222','#2D6A9F','#7B4269','#C88A00','#4E6E5D','#8B5A2B','#A0522D','#556B8D','#6B4C6B'];
const FCOL={},FNAME={}; FL.factors.forEach((f,i)=>{FCOL[f.t]=PAL[i%PAL.length];FNAME[f.t]=f.n;});
const RSWIN={'1W':{s:'d',n:5},'4W':{s:'d',n:20},'8W':{s:'d',n:40},'15M':{s:'w',n:65},'3Y':{s:'w',n:156},'5Y':{s:'w',n:260}};
let RSB='SPY',RSK='15M';
function _mk(el,cls){el.parentNode.querySelectorAll(cls).forEach(x=>x.classList.remove('on'));el.classList.add('on');}
function rsBench(b,el){RSB=b;_mk(el,'.rsb');rsDraw();}
function rsRange(k,el){RSK=k;_mk(el,'.rsr');rsDraw();}
function rsDraw(){
  const w=RSWIN[RSK]||RSWIN['15M'], src=(w.s==='d'?FL.rsd:FL.rs), d=src&&src[RSB]; if(!d)return;
  const N=d.dates.length,s=Math.max(0,N-w.n),x=d.dates.slice(s);
  const traces=Object.keys(d.series).map(t=>{const raw=d.series[t].slice(s),b=raw.find(v=>v!=null)||1;
    return {x,y:raw.map(v=>v==null?null:v/b*100),name:FNAME[t]||t,mode:'lines',line:{width:1.5,color:FCOL[t]},
      hovertemplate:'%{y:.1f}<extra>'+(FNAME[t]||t)+'</extra>'};});
  Plotly.react('rschart',traces,{margin:{l:46,r:14,t:8,b:30},paper_bgcolor:'#fff',plot_bgcolor:'#FCFAF4',
    font:{color:'#4A4030',family:'Inter,-apple-system,sans-serif'},hovermode:'closest',
    xaxis:{gridcolor:'#EFE7D6',showspikes:true,spikecolor:'#B8935A',spikethickness:1,spikedash:'dot',spikemode:'across'},
    yaxis:{title:{text:'Relative strength (rebased 100)',font:{size:11,color:'#5C5346'}},gridcolor:'#EFE7D6',zerolinecolor:'#D4B896'},
    legend:{orientation:'h',font:{size:11},y:-0.12},
    shapes:[{type:'line',xref:'paper',x0:0,x1:1,y0:100,y1:100,line:{color:'#B9AE95',width:1,dash:'dot'}}]},
    {displayModeBar:false,responsive:true});
}
const QC={Leading:'#1B7A43',Improving:'#2D6A9F',Weakening:'#C88A00',Lagging:'#B22222'};
function rrgDraw(){
  const R=FL.rrg; let xs=[],ys=[]; R.forEach(f=>{xs=xs.concat(f.x);ys=ys.concat(f.y);}); xs.push(100);ys.push(100);
  const pad=a=>{const mn=Math.min.apply(null,a),mx=Math.max.apply(null,a),m=Math.max(1.2,(mx-mn)*0.14);return [mn-m,mx+m];};
  const xr=pad(xs),yr=pad(ys),tr=[];
  R.forEach(f=>{const c=QC[f.quad]||'#5C5346',L=f.x.length-1;
    tr.push({x:f.x,y:f.y,mode:'lines',line:{color:c,width:1.3},opacity:0.4,hoverinfo:'skip',showlegend:false});
    tr.push({x:[f.x[L]],y:[f.y[L]],mode:'markers+text',marker:{color:c,size:11,line:{color:'#fff',width:1.2}},
      text:[f.n],textposition:'top center',textfont:{size:10,color:'#4A4030'},
      hovertemplate:f.n+'<br>RS-Ratio %{x:.1f} \\u00b7 Mom %{y:.1f}<br>'+f.quad+'<extra></extra>',showlegend:false});});
  const rc=(x0,x1,y0,y1,col)=>({type:'rect',xref:'x',yref:'y',x0,x1,y0,y1,fillcolor:col,opacity:0.06,line:{width:0}});
  const shapes=[rc(100,xr[1],100,yr[1],'#1B7A43'),rc(100,xr[1],yr[0],100,'#C88A00'),rc(xr[0],100,yr[0],100,'#B22222'),rc(xr[0],100,100,yr[1],'#2D6A9F'),
    {type:'line',x0:100,x1:100,y0:yr[0],y1:yr[1],line:{color:'#B9AE95',width:1,dash:'dot'}},
    {type:'line',x0:xr[0],x1:xr[1],y0:100,y1:100,line:{color:'#B9AE95',width:1,dash:'dot'}}];
  const lb=(x,y,xa,ya,t,c)=>({x,y,xanchor:xa,yanchor:ya,text:t,showarrow:false,font:{size:10,color:c},opacity:0.85});
  const ann=[lb(xr[1],yr[1],'right','top','LEADING','#1B7A43'),lb(xr[1],yr[0],'right','bottom','WEAKENING','#C88A00'),
    lb(xr[0],yr[0],'left','bottom','LAGGING','#B22222'),lb(xr[0],yr[1],'left','top','IMPROVING','#2D6A9F')];
  Plotly.react('rrgchart',tr,{margin:{l:44,r:14,t:8,b:36},paper_bgcolor:'#fff',plot_bgcolor:'#FCFAF4',
    font:{color:'#4A4030',family:'Inter,-apple-system,sans-serif'},
    xaxis:{title:{text:'RS-Ratio \\u00b7 relative strength vs S&P \\u2192',font:{size:11,color:'#5C5346'}},range:xr,gridcolor:'#EFE7D6'},
    yaxis:{title:{text:'Momentum of relative strength \\u2191',font:{size:11,color:'#5C5346'}},range:yr,gridcolor:'#EFE7D6'},
    shapes,annotations:ann},{displayModeBar:false,responsive:true});
}
// one-click per-symbol total-return chart (+ branded print)
let FSYM=null,FPER=52;
function openFactor(t){if(!FL.lvl||!FL.lvl.series||!FL.lvl.series[t])return; FSYM=t;
  document.getElementById('fmName').textContent=FNAME[t]||t;
  document.getElementById('fmBrand').textContent=(window.__brandLine||'AlphaQuery for Advisors');
  var fa=document.getElementById('fmAsof'); if(fa)fa.textContent=FL.asof||'';
  document.getElementById('fmov').style.display='flex'; fDraw();}
function fClose(e){if(e&&e.target!==document.getElementById('fmov')&&e.type==='click')return; document.getElementById('fmov').style.display='none';}
function fPer(w,el){FPER=w;_mk(el,'.fper');fDraw();}
function fPrint(){document.body.classList.add('fprint');window.print();setTimeout(function(){document.body.classList.remove('fprint');},600);}
function fDraw(){
  const L=FL.lvl; if(!L||!FSYM)return; const N=L.dates.length,s=Math.max(0,N-FPER),x=L.dates.slice(s);
  const f=L.series[FSYM]||[],sp=L.series['SPY']||[],fb=f[s]||1,sb=sp[s]||1;
  const yf=f.slice(s).map(v=>v==null?null:(v/fb-1)*100), ys=sp.slice(s).map(v=>v==null?null:(v/sb-1)*100);
  const c=FCOL[FSYM]||'#0E2340', lf=yf[yf.length-1]||0, lsp=ys[ys.length-1]||0;
  document.getElementById('fmStat').innerHTML='<b style="color:'+(lf>=0?'#1B7A43':'#B22222')+'">'+(lf>=0?'+':'')+lf.toFixed(1)+'%</b> total return over the window \\u00b7 S&amp;P 500 '+(lsp>=0?'+':'')+lsp.toFixed(1)+'% \\u00b7 excess '+((lf-lsp)>=0?'+':'')+(lf-lsp).toFixed(1)+'%';
  Plotly.react('fmChart',[
    {x,y:yf,name:FNAME[FSYM]||FSYM,mode:'lines',line:{width:2,color:c},hovertemplate:'%{y:.1f}%<extra>'+(FNAME[FSYM]||FSYM)+'</extra>'},
    {x,y:ys,name:'S&P 500',mode:'lines',line:{width:1.3,color:'#5C5346',dash:'dot'},hovertemplate:'%{y:.1f}%<extra>S&P 500</extra>'}
  ],{margin:{l:52,r:16,t:8,b:30},paper_bgcolor:'#fff',plot_bgcolor:'#FCFAF4',
    font:{color:'#4A4030',family:'Inter,-apple-system,sans-serif'},hovermode:'x unified',
    xaxis:{gridcolor:'#EFE7D6'},yaxis:{title:{text:'Total return (%)',font:{size:11,color:'#5C5346'}},ticksuffix:'%',gridcolor:'#EFE7D6',zerolinecolor:'#D4B896'},
    legend:{orientation:'h',y:-0.14,font:{size:11}},
    shapes:[{type:'line',xref:'paper',x0:0,x1:1,y0:0,y1:0,line:{color:'#B9AE95',width:1}}]},
    {displayModeBar:false,responsive:true});
}
document.addEventListener('keydown',function(e){if(e.key==='Escape')fClose();});
// sub-tabs — panels toggle; charts lazy-init on first open (landing = Performance, no chart)
const _ftInit={perf:1,lead:1};
function ftTab(t,el){
  document.querySelectorAll('.fttab').forEach(x=>x.classList.remove('on')); el.classList.add('on');
  document.querySelectorAll('.ftpanel').forEach(p=>p.classList.toggle('on',p.getAttribute('data-p')===t));
  if(t==='rs'){ if(!_ftInit.rs){_ftInit.rs=1;setTimeout(rsDraw,20);} else setTimeout(function(){try{Plotly.Plots.resize('rschart');}catch(e){}},20); }
  if(t==='rrg'){ if(!_ftInit.rrg){_ftInit.rrg=1;setTimeout(rrgDraw,20);} else setTimeout(function(){try{Plotly.Plots.resize('rrgchart');}catch(e){}},20); }
  if(t==='grid'){var f=document.getElementById('xawframe'); if(f&&!f.src&&f.dataset.src){f.src=f.dataset.src;}}
}
</script>"""
    LEAD_JS = _LEAD_JS_TMPL.replace("__FL__", json.dumps(FL, separators=(",", ":")))
else:
    perf_html = panel_lead = panel_rs = panel_rrg = LEAD_JS = ""

factors_body = f"""
<div class="phead">
  <div><div class="kick">Factor &amp; Cross-Asset</div>
    <h1 class="pf">The Factor Weekly</h1></div>
  <div class="pmeta">{_xaw_meta}<br>Friday close · USD total return{('<div style="margin-top:9px">'+_xaw_notebtn+'</div>') if _xaw_notebtn else ''}</div>
</div>
<p style="font-size:14.5px;color:#4A4030;max-width:70ch;margin:0 0 14px">
  Interactive factor leadership for the allocation conversation — start with the quick performance read, then step
  through who&rsquo;s leading, their relative strength, the rotation map, and this week&rsquo;s full grid. <b>Click any factor</b> for its return chart.</p>
<div class="fttabs">
  <button class="fttab on" data-t="perf" onclick="ftTab('perf',this)">Performance</button>
  <button class="fttab" data-t="lead" onclick="ftTab('lead',this)">Leadership</button>
  <button class="fttab" data-t="rs" onclick="ftTab('rs',this)">Relative Strength</button>
  <button class="fttab" data-t="rrg" onclick="ftTab('rrg',this)">Rotation</button>
  <button class="fttab" data-t="grid" onclick="ftTab('grid',this)">Weekly Grid</button>
</div>
<div class="ftpanel on" data-p="perf">{perf_html}</div>
<div class="ftpanel" data-p="lead">{panel_lead}</div>
<div class="ftpanel" data-p="rs">{panel_rs}</div>
<div class="ftpanel" data-p="rrg">{panel_rrg}</div>
<div class="ftpanel" data-p="grid">
  <div class="sec" style="margin-top:6px"><div class="kick">This week&rsquo;s read</div><h2>The Factor Weekly grid</h2>
    <div class="sub" style="margin-bottom:12px">The full cross-asset and factor sleeve for the week, ranked and sized in each line&rsquo;s own volatility.</div>
    <div class="discl" style="margin-bottom:14px">Computed from US-listed ETF total returns — grid layout after the SG Cross-Asset framework. Educational content, not investment advice.</div>
    {('<div style="margin-bottom:16px;padding:14px 16px;background:#fff;border:1px solid #E6DDCB;border-left:3px solid '+GOLD+';border-radius:10px"><div style="font-size:12.5px;color:#4A4030;margin-bottom:9px">The full branded research note — narrative, the 52-ETF heatmaps, one-week ranking and the year-to-date leaders/laggards.</div>'+_xaw_notebtn+'</div>') if _xaw_notebtn else ''}
    <iframe id="xawframe" data-src="advisor_factors_note.html" title="Cross-Asset &amp; Factor Weekly" scrolling="no"
      style="width:100%;border:1px solid #E6DDCB;border-radius:12px;background:#f2f0ec;display:block;min-height:960px"></iframe>
    <script>
    (function(){{var f=document.getElementById('xawframe');
     function fit(){{try{{var h=f.contentWindow.document.body.scrollHeight;if(h)f.style.height=(h+30)+'px';}}catch(e){{}}}}
     f.addEventListener('load',function(){{fit();[150,600,1500].forEach(function(t){{setTimeout(fit,t);}});}});
     window.addEventListener('resize',fit);}})();
    </script>
  </div>
</div>
<div class="fmov" id="fmov" onclick="fClose(event)">
  <div class="fmbox" onclick="event.stopPropagation()">
    <div class="fmhead">
      <div><div class="fmbrand" id="fmBrand">AlphaQuery for Advisors</div>
        <div class="fmtitle">Factor total return &mdash; <span id="fmName">&mdash;</span></div></div>
      <div class="fmact"><button class="flbtn" onclick="fPrint()">Print</button><button class="fmx" onclick="fClose()">&times;</button></div>
    </div>
    <div class="flctl" style="margin-top:12px">
      <span style="font-size:12px;color:#5C5346;font-weight:700">PERIOD</span>
      <div class="g"><button class="flbtn fper" onclick="fPer(13,this)">13w</button><button class="flbtn fper" onclick="fPer(26,this)">26w</button><button class="flbtn fper on" onclick="fPer(52,this)">52w</button><button class="flbtn fper" onclick="fPer(104,this)">104w</button><button class="flbtn fper" onclick="fPer(260,this)">5Y</button></div>
    </div>
    <div id="fmStat" style="font-size:13.5px;margin:10px 0 2px;color:#4A4030"></div>
    <div class="flchart" style="margin-top:6px"><div id="fmChart" style="width:100%;height:380px"></div></div>
    <div class="fmfoot">AlphaQuery Intelligence &middot; weekly total return, auto-adjusted for distributions &amp; splits &middot; as of <span id="fmAsof">&mdash;</span>. Educational content &mdash; not investment advice.</div>
  </div>
</div>
{LEAD_JS}
"""
(WEB / "advisor_factors.html").write_text(
    chrome("factors", "Factors — AlphaQuery for Advisors", factors_body).replace(
        "</head>", _PLOTLY_FL + LEAD_CSS + "</head>", 1), encoding="utf-8")
print("Saved: advisor_factors.html" + (f" (XAW issue {_xaw_issue})" if _xaw_issue else " — WARNING: advisor_factors_note.html missing"))

# ── Credit Lens — hyperscaler credit: the AI capex cycle, priced (hyperscaler_credit.py → hyper_credit.json) ──
_hc_fp = WEB / "data" / "hyper_credit.json"
try:
    HC = json.loads(_hc_fp.read_text(encoding="utf-8"))
except Exception as _e:
    HC = None; print("advisor_credit.html SKIPPED —", _e)
if HC:
    _P = HC["per"]; _T = HC["totals"]
    def _b(v, plus=False):
        if v is None: return "&mdash;"
        return f'{"+" if (plus and v >= 0) else ""}{"-" if v < 0 else ""}${abs(v):,.0f}B'
    def _schip(s):
        col = "#B22222" if s >= 0.75 else ("#C88A00" if s >= 0.35 else "#1B7A43")
        lbl = "elevated" if s >= 0.75 else ("building" if s >= 0.35 else "calm")
        return f'<span style="display:inline-block;padding:2px 9px;border-radius:12px;font-size:12px;font-weight:800;color:#fff;background:{col}">{s:+.2f} · {lbl}</span>'
    _latest_cds = {}
    for r in HC.get("cds", []):
        _latest_cds[r["name"]] = r
    _rows = ""
    for c in HC["composite"]:
        p = _P[c["tk"]]; cd = _latest_cds.get(c["tk"])
        _rows += (f'<tr><td style="font-weight:700">{p["name"]} <span style="color:#5C5346;font-weight:600">{c["tk"]}</span></td><td>{_schip(c["score"])}</td>'
                  f'<td>{p["spread_bp"]:.0f} bp</td><td>{p["dd"] if p["dd"] is not None else "&mdash;"}</td><td>{(str(p["skew"]) + " pts") if p["skew"] is not None else "&mdash;"}</td>'
                  f'<td style="color:{"#B22222" if (p["capex_ocf"] or 0) > 1 else "#2A2418"};font-weight:{700 if (p["capex_ocf"] or 0) > 1 else 500}">{(f"{p["capex_ocf"]:.2f}" if p["capex_ocf"] is not None else "&mdash;")}</td>'
                  f'<td style="color:{"#B22222" if (p["fcf_ttm"] or 0) < 0 else "#2A2418"}">{_b(p["fcf_ttm"], True)}</td><td>{_b(p["net_debt"])}</td>'
                  f'<td>{(str(p["int_cov"]) + "x") if p["int_cov"] else "&mdash;"}</td>'
                  f'<td>{(f"{cd["bp"]:.0f} bp <span style=\"color:#5C5346;font-size:12px\">{cd["date"][5:]}</span>") if cd else "<span style=\"color:#5C5346\">not yet logged</span>"}</td></tr>')
    _bank = _latest_cds.get("BANKS")
    _cds_rows = "".join(f'<tr><td>{r["date"]}</td><td style="font-weight:700">{r["name"]}</td><td>{r["tenor"]}</td><td>{r["bp"]:.0f} bp</td><td style="color:#6A5F4A">{r.get("src","")}</td></tr>'
                        for r in sorted(HC.get("cds", []), key=lambda r: (r["date"], r["name"]), reverse=True)) or '<tr><td colspan="5" style="color:#5C5346">No reported levels logged yet.</td></tr>'
    _CREDIT_JS = r"""
<script>
const HC=__HC__; const NCOL={MSFT:'#2D6A9F',AMZN:'#C88A00',GOOGL:'#1B7A43',META:'#7B4FA6',ORCL:'#B22222'};
const LAY={paper_bgcolor:'#fff',plot_bgcolor:'#FCFAF4',font:{family:'Inter,-apple-system,Segoe UI,sans-serif',size:12,color:'#2A2418'},margin:{l:56,r:16,t:16,b:40},
  xaxis:{gridcolor:'#EFE7D6',zeroline:false},yaxis:{gridcolor:'#EFE7D6',zeroline:false},legend:{orientation:'h',x:0,y:1.12,font:{size:11}},hovermode:'x unified'};
const CT={}; function ctTab(t,el){document.querySelectorAll('.ftpanel').forEach(p=>p.classList.toggle('on',p.dataset.p===t));
  document.querySelectorAll('.fttab').forEach(b=>b.classList.toggle('on',b===el)); if(!CT[t]){CT[t]=true; if(t==='impl')drawImpl(); if(t==='fund')drawFund(HC.names[4]); if(t==='cds')drawCDS(); if(t==='ctx')drawCtx();}
  else{document.querySelectorAll('.ftpanel.on .js-plotly-plot').forEach(el=>Plotly.Plots.resize(el));}}
let IMPL_EX=false;
function drawImpl(){const tr=HC.names.filter(t=>!(IMPL_EX&&t==='ORCL')).map(t=>({x:HC.per[t].hist.d,y:HC.per[t].hist.spread,name:HC.per[t].name+' ('+t+')',mode:'lines',line:{color:NCOL[t],width:t==='ORCL'?2.6:1.8},hovertemplate:'%{y:.0f} bp<extra>'+t+'</extra>'}));
  Plotly.newPlot('c_impl',tr,Object.assign({},LAY,{yaxis:Object.assign({},LAY.yaxis,{ticksuffix:' bp',rangemode:'tozero'})}),{displayModeBar:false,responsive:true});
  const dd=HC.names.map(t=>({x:HC.per[t].hist.d,y:HC.per[t].hist.dd,name:t,mode:'lines',line:{color:NCOL[t],width:1.6},hovertemplate:'%{y:.2f}<extra>'+t+'</extra>'}));
  Plotly.newPlot('c_dd',dd,Object.assign({},LAY,{yaxis:Object.assign({},LAY.yaxis,{title:'distance to default (σ)'})}),{displayModeBar:false,responsive:true});}
function implEx(on,el){IMPL_EX=on;document.querySelectorAll('.cex').forEach(b=>b.classList.toggle('on',b===el));drawImpl();}
let FSEL='ORCL';
function drawFund(t){FSEL=t;document.querySelectorAll('.cfn').forEach(b=>b.classList.toggle('on',b.dataset.t===t));const p=HC.per[t],q=p.q;
  const x=q.map(r=>r.q);
  Plotly.newPlot('c_fund',[{x:x,y:q.map(r=>r.ocf),type:'bar',name:'Operating cash flow',marker:{color:'#1B7A43'}},{x:x,y:q.map(r=>r.capex),type:'bar',name:'Capex',marker:{color:'#B22222'}},
    {x:x,y:q.map(r=>r.fcf),type:'scatter',mode:'lines+markers',name:'Free cash flow',line:{color:'#2A2418',width:2.4},marker:{size:7}}],
    Object.assign({},LAY,{barmode:'group',xaxis:Object.assign({},LAY.xaxis,{type:'category'}),yaxis:Object.assign({},LAY.yaxis,{ticksuffix:'B',tickprefix:'$'})}),{displayModeBar:false,responsive:true});
  Plotly.newPlot('c_debt',[{x:x,y:q.map(r=>r.debt),type:'bar',name:'Total debt',marker:{color:'#7B4FA6'}},{x:x,y:q.map(r=>r.cash),type:'bar',name:'Cash',marker:{color:'#2D6A9F'}},
    {x:x,y:q.map(r=>(r.debt!=null&&r.cash!=null)?+(r.debt-r.cash).toFixed(1):null),type:'scatter',mode:'lines+markers',name:'Net debt',line:{color:'#2A2418',width:2.4,dash:'dot'}}],
    Object.assign({},LAY,{barmode:'group',xaxis:Object.assign({},LAY.xaxis,{type:'category'}),yaxis:Object.assign({},LAY.yaxis,{ticksuffix:'B',tickprefix:'$'})}),{displayModeBar:false,responsive:true});
  document.getElementById('c_fund_t').textContent=p.name+' — quarterly, $B · capex/OCF ttm '+(p.capex_ocf!=null?p.capex_ocf.toFixed(2):'—')+' · interest coverage '+(p.int_cov?p.int_cov+'x':'—');}
function drawCDS(){const by={};HC.cds.forEach(r=>{(by[r.name]=by[r.name]||[]).push(r);});const tr=[];
  Object.keys(by).forEach(n=>{const rs=by[n].sort((a,b)=>a.date<b.date?-1:1);tr.push({x:rs.map(r=>r.date),y:rs.map(r=>r.bp),name:n,mode:rs.length>1?'lines+markers':'markers',marker:{size:9,color:NCOL[n]||'#5C5346'},line:{color:NCOL[n]||'#5C5346',width:2}});});
  if(!tr.length){document.getElementById('c_cds').innerHTML='<div style="padding:30px;color:#5C5346;font-size:13px">No reported levels yet — add the first with <code>cds_add.py</code>.</div>';return;}
  Plotly.newPlot('c_cds',tr,Object.assign({},LAY,{yaxis:Object.assign({},LAY.yaxis,{ticksuffix:' bp',rangemode:'tozero'})}),{displayModeBar:false,responsive:true});}
function drawCtx(){const c=HC.ctx;
  Plotly.newPlot('c_div',[{x:c.d,y:c.hyper_rs,name:'Hyperscalers (eq-wt) vs S&P',mode:'lines',line:{color:'#B22222',width:2.4}},{x:c.d,y:c.banks_rs,name:'Financials (XLF) vs S&P',mode:'lines',line:{color:'#2D6A9F',width:2}}],
    Object.assign({},LAY,{yaxis:Object.assign({},LAY.yaxis,{title:'relative strength · rebased 100'})}),{displayModeBar:false,responsive:true});
  Plotly.newPlot('c_credit',[{x:c.d,y:c.ig,name:'IG credit proxy (LQD/IEF)',mode:'lines',line:{color:'#1B7A43',width:2}},{x:c.d,y:c.hy,name:'HY credit proxy (HYG/IEF)',mode:'lines',line:{color:'#C88A00',width:2}},
    {x:c.spread_d,y:c.hyper_spread_avg,name:'Hyperscaler implied spread · avg (bp, right)',mode:'lines',yaxis:'y2',line:{color:'#B22222',width:1.8,dash:'dot'}}],
    Object.assign({},LAY,{yaxis:Object.assign({},LAY.yaxis,{title:'rebased 100'}),yaxis2:{overlaying:'y',side:'right',ticksuffix:' bp',showgrid:false,rangemode:'tozero'}}),{displayModeBar:false,responsive:true});}
</script>"""
    _CREDIT_CSS = """<style>
.cex,.cfn{font:inherit;font-size:12px;font-weight:700;padding:4px 11px;border:1px solid #E6DDCB;background:#fff;color:#6A5F4A;border-radius:8px;cursor:pointer;margin-right:4px}
.cex.on,.cfn.on{background:#1F2A3A;color:#fff;border-color:#1F2A3A}
.ctot{display:flex;flex-wrap:wrap;gap:12px;margin:14px 0 18px}
.ctot .c{background:#fff;border:1px solid #E6DDCB;border-radius:10px;padding:10px 16px;min-width:150px}
.ctot .v{font-size:22px;font-weight:800;color:#1F2A3A}.ctot .l{font-size:12px;color:#5C5346;margin-top:2px}
.cchart{width:100%;height:340px;background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:8px}
</style>"""
    _n = HC["names"]
    credit_body = f"""
<div class="phead">
  <div><div class="kick">Credit &amp; the AI capex cycle</div>
    <div class="pf">Hyperscaler Credit Lens</div></div>
  <div class="pmeta">As of {HC["asof"]} &middot; {len(_n)} names<br>Reported CDS + equity-implied credit + fundamentals</div>
</div>
<p style="font-size:14.5px;color:#4A4030;max-width:72ch;margin:0 0 10px">
  Hyperscaler credit spreads have been widening while <b>bank CDS sits flat near {(f"{_bank['bp']:.0f} bp" if _bank else "40 bp")}</b> &mdash; and banks are the largest
  source of investment-grade supply. So the widening is not dealers hedging new issuance; the market is repricing the
  <b>fundamentals of a debt-financed AI capex cycle</b>: rising leverage, negative free cash flow at the heaviest spenders, and an
  uncertain payback on assets that depreciate. This lens tracks that repricing from four angles.</p>
<div class="ctot">
  <div class="c"><div class="v">{_b(_T["capex_ttm"])}</div><div class="l">five-name capex, trailing 12m</div></div>
  <div class="c"><div class="v" style="color:{"#B22222" if _T["fcf_ttm"] < 0 else "#1F2A3A"}">{_b(_T["fcf_ttm"], True)}</div><div class="l">free cash flow, trailing 12m</div></div>
  <div class="c"><div class="v">{_b(_T["debt"])}</div><div class="l">total debt outstanding</div></div>
  <div class="c"><div class="v" style="color:#B22222">{HC["composite"][0]["name"]}</div><div class="l">highest credit-stress score</div></div>
</div>
<div class="fttabs">
  <button class="fttab on" data-t="ov" onclick="ctTab('ov',this)">Overview</button>
  <button class="fttab" data-t="impl" onclick="ctTab('impl',this)">Implied credit</button>
  <button class="fttab" data-t="fund" onclick="ctTab('fund',this)">Fundamentals</button>
  <button class="fttab" data-t="cds" onclick="ctTab('cds',this)">Reported CDS</button>
  <button class="fttab" data-t="ctx" onclick="ctTab('ctx',this)">Context</button>
</div>
<div class="ftpanel on" data-p="ov">
  <div class="sec" style="margin-top:6px"><div class="kick">The scorecard</div><h2>Credit stress by name</h2>
    <div class="sub">One row per hyperscaler, ranked by a composite stress score: the equity-implied spread against its own year, 30-day put skew against its history, capex as a share of operating cash flow, and whether free cash flow is negative. Reported CDS (from desk notes and terminals) sits alongside when we have it.</div>
    <div style="overflow-x:auto"><table class="fltab"><thead><tr><th>Name</th><th>Stress</th><th>Implied 5y spread</th><th>Dist. to default</th><th>30d put skew</th><th>Capex / OCF</th><th>FCF (ttm)</th><th>Net debt</th><th>Int. coverage</th><th>Reported CDS</th></tr></thead><tbody>{_rows}</tbody></table></div>
    <div class="discl">Implied spread = a Merton distance-to-default read (5-year horizon, 40% recovery) off market cap, total debt and 60-day realized vol. It is a <b>relative and directional</b> gauge, not a quote: the mega-cap equity cushions at Microsoft and Alphabet read near zero by construction, which is exactly why their CDS moving is a capex-payback repricing rather than a solvency one. Oracle is where equity already prices credit. Educational content, not investment advice.</div>
  </div>
</div>
<div class="ftpanel" data-p="impl">
  <div class="sec" style="margin-top:6px"><div class="kick">Equity-implied</div><h2>Implied 5-year spread, one year</h2>
    <div class="sub">Daily, per name. Oracle dominates the scale &mdash; toggle it off to see the other four move.</div>
    <div style="margin-bottom:8px"><button class="cex on" onclick="implEx(false,this)">All five</button><button class="cex" onclick="implEx(true,this)">Ex-Oracle</button></div>
    <div class="cchart" id="c_impl"></div>
    <h2 style="margin-top:22px">Distance to default</h2><div class="sub">Standard deviations of asset value above the debt barrier. Lower is closer.</div>
    <div class="cchart" id="c_dd"></div>
  </div>
</div>
<div class="ftpanel" data-p="fund">
  <div class="sec" style="margin-top:6px"><div class="kick">The thesis in numbers</div><h2>Capex vs. cash generation</h2>
    <div class="sub">Quarterly operating cash flow against capital expenditure, with free cash flow as the line &mdash; and the balance sheet that funds the gap.</div>
    <div style="margin-bottom:8px">{"".join(f'<button class="cfn{" on" if t == "ORCL" else ""}" data-t="{t}" onclick="drawFund(\'{t}\')">{_P[t]["name"]}</button>' for t in _n)}</div>
    <div id="c_fund_t" style="font-size:12.5px;color:#6A5F4A;margin:4px 0 6px"></div>
    <div class="cchart" id="c_fund"></div>
    <div class="cchart" id="c_debt" style="margin-top:12px"></div>
  </div>
</div>
<div class="ftpanel" data-p="cds">
  <div class="sec" style="margin-top:6px"><div class="kick">Reported levels</div><h2>CDS as quoted</h2>
    <div class="sub">Single-name CDS quotes come from desk notes and terminals, not from a feed &mdash; they are logged here as they arrive and charted once a name has more than one point. BANKS is the reference basket.</div>
    <div class="cchart" id="c_cds"></div>
    <div style="overflow-x:auto;margin-top:12px"><table class="fltab"><thead><tr><th>Date</th><th>Name</th><th>Tenor</th><th>Level</th><th>Source</th></tr></thead><tbody>{_cds_rows}</tbody></table></div>
  </div>
</div>
<div class="ftpanel" data-p="ctx">
  <div class="sec" style="margin-top:6px"><div class="kick">The divergence</div><h2>Hyperscalers vs. banks</h2>
    <div class="sub">If the widening were a dealer-inventory story, financials would be under the same pressure. Equity relative strength of the two groups against the S&amp;P, rebased to 100 a year ago.</div>
    <div class="cchart" id="c_div"></div>
    <h2 style="margin-top:22px">Credit backdrop</h2><div class="sub">Investment-grade and high-yield credit proxies (price ratios to Treasuries) with the average hyperscaler implied spread overlaid.</div>
    <div class="cchart" id="c_credit"></div>
  </div>
</div>
{_CREDIT_JS.replace("__HC__", json.dumps({"asof": HC["asof"], "names": _n, "per": {t: {k: v for k, v in _P[t].items()} for t in _n}, "ctx": HC["ctx"], "cds": HC.get("cds", [])}, separators=(",", ":")))}
"""
    (WEB / "advisor_credit.html").write_text(
        chrome("credit", "Credit Lens — AlphaQuery for Advisors", credit_body).replace("</head>", _PLOTLY_FL + LEAD_CSS + _CREDIT_CSS + "</head>", 1), encoding="utf-8")
    print(f"Saved: advisor_credit.html (stress leader {HC['composite'][0]['tk']}, {len(HC.get('cds', []))} reported CDS rows)")

# ── Oil Shock Analog — today against the 1990-92 Gulf War path (analog_regime.py → analog_regime.json; charts = the shared regime_popout.js) ──
try:
    AN = json.loads((WEB / "data" / "analog_regime.json").read_text(encoding="utf-8"))
except Exception as _e:
    AN = None; print("advisor_analog.html SKIPPED —", _e)
if AN:
    _a = AN["phases"][0]; _now = AN["now"]; _rec = AN.get("recent") or _now; _v = AN["verdict"]
    _PLAIN = {"d10": "10-year yield", "d2": "2-year yield", "s2_10": "2s10s curve", "s2_30": "2s30s curve", "s5_30": "5s30s curve", "s10_30": "10s30s curve"}
    def _c(x): return "—" if x is None else f"{x:+.2f}"
    _nm = sum(1 for k in _PLAIN if _a["legs"][k]["match"]); _ns = sum(1 for k in _PLAIN if _a["legs"][k]["match"] is not None)
    _legrows = "".join(
        f'<tr class="anrow" onclick="advAn(&#39;leg:{k}&#39;)" title="Show the chart"><td style="text-align:left"><b>Crude vs the {l}</b></td><td>{_c(_a["legs"][k]["then"])}</td><td>{_c(_a["legs"][k]["now"])}</td><td>{_c(_rec["weekly"][k])}</td>'
        f'<td><span class="anp {"ok" if _a["legs"][k]["match"] else "no"}">{"matches 1990" if _a["legs"][k]["match"] else ("no signal" if _a["legs"][k]["match"] is None else "does not match")}</span></td></tr>' for k, l in _PLAIN.items())
    _aft = "".join(f'<tr><td style="text-align:left">{r["h"].replace("+", "")} later</td><td>{r["cl"]:+d}%</td><td>{r["y10"]:+d} bp</td><td>{r["y2"]:+d} bp</td><td><b>{r["s2_10"]:+d} bp</b></td><td><b>{r["s2_30"]:+d} bp</b></td></tr>' for r in AN["after"])
    _drift = _rec["weekly"]["s2_10"] - _now["weekly"]["s2_10"]
    _ANALOG_CSS = """<style>
.ctot{display:flex;flex-wrap:wrap;gap:12px;margin:14px 0 18px}.ctot .c{background:#fff;border:1px solid #E6DDCB;border-radius:10px;padding:10px 16px;min-width:150px}.ctot .v{font-size:22px;font-weight:800;color:#1F2A3A}.ctot .l{font-size:12px;color:#5C5346;margin-top:2px;line-height:1.4}
.anv{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 8px}.anv button{font:inherit;font-size:12px;font-weight:700;padding:5px 12px;border:1px solid #E6DDCB;background:#fff;color:#6A5F4A;border-radius:8px;cursor:pointer}
.anv button.on{background:#1F2A3A;color:#fff;border-color:#1F2A3A}
.anchart{width:100%;height:500px;box-sizing:border-box;overflow:hidden;background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:8px}
.anp{display:inline-block;font-size:12px;font-weight:800;border-radius:9px;padding:2px 9px}.anp.ok{background:#1B7A431A;color:#1B7A43}.anp.no{background:#C0392B1A;color:#C0392B}
.anrow{cursor:pointer}.anrow:hover td{background:#FBF7EE}
.ancap{font-size:12.5px;color:#6A5F4A;margin:8px 2px 0;max-width:80ch;line-height:1.55}
.anles{background:#1F2A3A;color:#EDE6D6;border-radius:12px;padding:16px 20px;margin:18px 0 6px;font-size:14.5px;line-height:1.6}.anles b{color:#fff}
</style>"""
    _CAPS = {"path": "Crude oil, the 10-year yield and the 2s10s curve, each measured from day 0. Crude has followed the 1990 path closely; rates have not.",
             "path2": "The 2-year yield and the long-end curves. In 1990 the 2-year led everything lower once the Fed began to ease.",
             "corr": "How tightly crude and rates have moved together, over a rolling three months. Solid = crude with the 10-year; dashed = crude with the 2s10s curve."}
    _CAPS.update({f"leg:{k}": f"Left: the rolling three-month link between crude and the {l}, now against 1990. Right: every week as a dot — crude's weekly move against the {l}'s — with the fitted line for the 1990 shock, the 1990 unwind, and now." for k, l in _PLAIN.items()})
    analog_body = f"""
<div class="phead">
  <div><div class="kick">Oil, rates &amp; the curve</div>
    <div class="pf">Oil Shock Analog — today against 1990–92</div></div>
  <div class="pmeta">Data through {AN["data_through"]} &middot; FRED daily<br>Spot WTI + Treasury constant-maturity yields</div>
</div>
<p style="font-size:14.5px;color:#4A4030;max-width:74ch;margin:0 0 10px">
  The last time a war-driven oil shock collided with a late-cycle economy was the <b>Gulf War, 1990–92</b>. We line today's market up against that
  episode from <b>day 0</b> — the invasion of Kuwait then, the start of the current energy regime ({AN["now_start"]}) now — and ask one question leg by leg:
  <b>is crude driving rates the way it did then?</b> This is a map for conversations about duration and the curve, not a forecast: one historical episode is one path.</p>
<div class="ctot">
  <div class="c"><div class="v">{_c(_now["weekly"]["d10"])}</div><div class="l">crude ↔ 10-year link now<br>(1990 shock: {_c(_a["weekly"]["d10"])})</div></div>
  <div class="c"><div class="v">{_c(_now["weekly"]["s2_10"])}</div><div class="l">crude ↔ 2s10s curve link now<br>(1990 shock: {_c(_a["weekly"]["s2_10"])})</div></div>
  <div class="c"><div class="v">{_nm} of {_ns}</div><div class="l">legs matching the<br>1990 shock signature</div></div>
  <div class="c"><div class="v">{AN["after"][-1]["s2_10"]:+d} bp</div><div class="l">2s10s steepening in the 24 months<br>after the 1990 crude peak</div></div>
</div>
<div class="sec" style="margin-top:8px"><div class="kick">The chart</div><h2>Today overlaid on 1990–92</h2>
  <div class="sub">Both windows start at day 0. Brown = 1990–92, blue = now. The shaded bands are the three 1990 phases — shock, unwind, aftermath — and the dotted line is the 1990 crude peak.</div>
  <div class="anv"><button class="on" data-an="path" onclick="advAn('path')">Crude · 10-year · 2s10s</button><button data-an="path2" onclick="advAn('path2')">2-year · 2s30s · 10s30s</button><button data-an="corr" onclick="advAn('corr')">Rolling link</button>{"".join(f'<button data-an="leg:{k}" onclick="advAn(&#39;leg:{k}&#39;)">Crude vs {l.replace(" yield", "").replace(" curve", "")}</button>' for k, l in _PLAIN.items())}</div>
  <div class="anchart" id="advAnChart"></div>
  <div class="ancap" id="advAnCap">{_CAPS["path"]}</div>
</div>
<div class="sec"><div class="kick">The test</div><h2>Does today match the 1990 shock? Leg by leg</h2>
  <div class="sub">Each number is the correlation between crude's weekly move and that rate's weekly move (+1 = lockstep, 0 = unrelated, −1 = opposite). A leg matches when today has the same sign and sits within {AN["tol"]:.2f} of 1990. Click a row for its chart.</div>
  <div style="overflow-x:auto"><table class="fltab"><thead><tr><th style="text-align:left">Relationship</th><th>1990 shock</th><th>Now, regime to date</th><th>Now, last 3 months</th><th>Verdict</th></tr></thead><tbody>{_legrows}</tbody></table></div>
  <p class="ancap" style="font-size:14px;color:#4A4030;margin-top:14px"><b>What it says.</b> In 1990, oil up meant the long end sold off while the front end held — the curve <b>steepened with crude</b>. Today the <b>10-year is behaving the same way</b>
  ({_c(_now["weekly"]["d10"])} now vs {_c(_a["weekly"]["d10"])} then): crude is setting the direction of long yields. The <b>curve is not</b>: this time crude is also pulling the <i>2-year</i> up
  ({_c(_v["front_end_now"])} vs {_c(_v["front_end_then"])}), so higher oil has meant a <b>flatter</b> curve. The difference is the Fed — in 1990 the market was pricing rate cuts into a recession; today it is pricing a central bank that leans against the oil.
  {"<b>That is starting to change:</b> over the last three months the crude ↔ 2s10s link has moved from " + _c(_now["weekly"]["s2_10"]) + " to " + _c(_rec["weekly"]["s2_10"]) + " and the crude ↔ 2-year link has faded from " + _c(_now["weekly"]["d2"]) + " to " + _c(_rec["weekly"]["d2"]) + " — the front end is beginning to let go." if _drift >= 0.15 else ""}</p>
</div>
<div class="sec"><div class="kick">What happened next</div><h2>After the 1990 crude peak ({AN["peak"]})</h2>
  <div class="sub">Changes measured from the day crude peaked.</div>
  <div style="overflow-x:auto"><table class="fltab"><thead><tr><th style="text-align:left">Horizon</th><th>Crude</th><th>10-year</th><th>2-year</th><th>2s10s</th><th>2s30s</th></tr></thead><tbody>{_aft}</tbody></table></div>
  <div class="anles"><b>The lesson of the analog is sequence.</b> The great steepening of 1990–92 did not happen while oil was rising, and once it began it had nothing to do with oil — it came <b>after the crude peak</b>,
  led by the 2-year falling as the Fed cut rates into a recession. While crude is the driver, the conversation is about the <b>10-year</b>. The <b>curve</b> becomes the conversation only when crude breaks and the front end lets go.</div>
  <p class="ancap">One episode is one path (n = 1). Correlations describe how markets have moved together, not what will happen. Educational research — not investment advice.</p>
</div>
<script src="regime_popout.js?v={AN["generated"].replace("-", "").replace(":", "").replace(" ", "")}"></script>
<script>
const ADV_CAPS={json.dumps(_CAPS)};
function advAn(w){{document.querySelectorAll('.anv button').forEach(b=>b.classList.toggle('on',b.getAttribute('data-an')===w));document.getElementById('advAnCap').textContent=ADV_CAPS[w]||'';rgAnalogInline('advAnChart',w);document.getElementById('advAnChart').scrollIntoView({{block:'nearest',behavior:'smooth'}});}}
window.addEventListener('load',()=>rgAnalogInline('advAnChart','path'));
</script>
"""
    (WEB / "advisor_analog.html").write_text(
        chrome("analog", "Oil Shock Analog — AlphaQuery for Advisors", analog_body).replace("</head>", LEAD_CSS + _ANALOG_CSS + "</head>", 1), encoding="utf-8")
    print(f"Saved: advisor_analog.html (data through {AN['data_through']}, {_nm}/{_ns} legs match the 1990 shock)")


# ── IDEA LAB: advisor edition of the Query Machine. The old intake and query URLs redirect here.
#    Desk features (send to desk, Kelly/Brier, option structures) stay on query_machine.html only.
from advisor_idea_lab import REDIRECT_HTML, REDIRECTS, idea_lab_body, idea_lab_css
(WEB / "advisor_idea_lab.html").write_text(
    chrome("lab", "Idea Lab — AlphaQuery for Advisors", idea_lab_body()).replace("</head>", idea_lab_css() + "</head>", 1),
    encoding="utf-8")
(WEB / "advisor_intake.html").write_text(REDIRECT_HTML, encoding="utf-8")
(WEB / "advisor_query.html").write_text(REDIRECT_HTML, encoding="utf-8")
(WEB / "_redirects").write_text(REDIRECTS, encoding="utf-8")
print("Saved: advisor_idea_lab.html (advisor_intake.html and advisor_query.html redirect)")

(WEB / "advisor_today.html").write_text(chrome("today", "Today — AlphaQuery for Advisors", home_body), encoding="utf-8")
(WEB / "advisor_demo_form.js").write_bytes((Path(__file__).parent / "advisor_demo_form.js").read_bytes())
(WEB / "advisor.html").write_text(
    chrome("landing", "AlphaQuery for Advisors", landing_body(), marketing=True), encoding="utf-8")
(WEB / "advisor_pulse.html").write_text(chrome("pulse", "Market Pulse — AlphaQuery for Advisors", pulse_body), encoding="utf-8")
from advisor_brand import publish_brand
publish_brand(WEB)
print("Saved: advisor.html, advisor_today.html, advisor_board.html, advisor_pulse.html")
