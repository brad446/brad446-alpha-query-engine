"""stretch_lab_page.py - web/stretch_lab.html for the MA Stretch Lab scanner (ma_stretch_lab.py calls build(out)). Research site, TESTING nav.

Sections: today's scan (every stock / ETF / commodity / ratio with >= 1 of its 5 / 21 / 65 / 200-day stretch legs at >= 95th or <= 5th
percentile of its own history), filterable by asset class, side and leg; each triggered leg's total odds and the group verdict; admitted
shadow trades; the group odds map by leg; and a lookup for any instrument (fetches data/stretch_lab_lib.json)."""
import json
from html import escape as esc
from pathlib import Path

BASE = Path(__file__).resolve().parent
WEB = BASE / "web"
try:
    from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
except Exception:
    _build_research_nav_html = lambda *a, **k: ""; _aq_chrome_header = lambda *a, **k: ""; _aq_chrome_footer = lambda *a, **k: ""; _fmt_stamp = lambda: ""

GL = {"stocks": "Stocks", "equity_etfs": "Equity ETFs", "bond_etfs": "Bond ETFs", "futures": "Commodities / futures", "ratios": "Ratio spreads"}

CSS = """<style>:root{--acc:#1B7A6E;--line:#E2E8EC;--mut:#5F6E78;--ink:#14212B;--up:#0F6B5F;--dn:#9C2F23;--hi:#B4442F;--lo:#1F6FA8}
body{margin:0;background:#F6F8F9;color:var(--ink);font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:1440px;margin:0 auto;padding:18px 16px 30px}h1{font-size:22px;margin:6px 0;text-wrap:balance}h2{font-size:16px;margin:26px 0 6px}
.intro p{max-width:1020px;color:#2B3A44;margin:6px 0}.tw{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
thead th{background:#EEF3F5;font-size:11.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.3px;white-space:nowrap}
td span.s{display:block;font-size:10.5px;color:var(--mut)}.na{color:#B9C3C9}
.note{font-size:11.5px;color:var(--mut);margin-top:10px;line-height:1.6;max-width:1020px}
.kpis{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}.kpi{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:140px}
.kpi b{display:block;font-size:20px}.kpi span{font-size:11.5px;color:var(--mut)}
.call{display:inline-block;padding:1px 7px;border-radius:999px;font-weight:700;font-size:10.5px;white-space:nowrap;margin:1px 2px 1px 0}
.call.F{background:#F8E4E1;color:var(--dn)}.call.M{background:#DDF1EE;color:var(--up)}.call.A{background:var(--acc);color:#fff}.call.X{background:#EEF1F3;color:var(--mut)}
.e-p{color:var(--up);font-weight:700}.e-n{color:var(--dn);font-weight:700}
.lg{display:inline-flex;align-items:center;gap:3px;margin-right:8px;font-size:11px;white-space:nowrap}
.lg i{display:inline-block;width:38px;height:7px;background:#EEF1F3;border-radius:4px;position:relative}.lg i b{position:absolute;top:-1px;width:3px;height:9px;border-radius:2px}
.lg.hot{font-weight:800}.lg.hot.h{color:var(--hi)}.lg.hot.l{color:var(--lo)}
.tg{border-left:3px solid var(--line);padding:2px 0 2px 8px;margin:3px 0}.tg.h{border-color:var(--hi)}.tg.l{border-color:var(--lo)}
.tg .hd{font-weight:700;font-size:12px}.od{display:grid;grid-template-columns:repeat(4,minmax(96px,1fr));gap:2px 10px;font-size:11px;color:#2B3A44}
.od div span{display:block;color:var(--mut);font-size:10px}
.flt{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 0}.flt button{border:1px solid var(--line);background:#fff;border-radius:999px;padding:4px 11px;font:600 12px system-ui;cursor:pointer;color:var(--ink)}
.flt button.on{background:var(--acc);color:#fff;border-color:var(--acc)}.flt button:focus-visible{outline:2px solid #E8A838;outline-offset:2px}.flt span{font-size:11px;color:var(--mut);margin:0 4px 0 8px}
.look{display:flex;gap:8px;align-items:center;margin:8px 0}.look input{font:14px system-ui;padding:8px 10px;border:1px solid #C9D3D8;border-radius:8px;width:180px}
.look button{font:600 13px system-ui;padding:8px 14px;border-radius:8px;border:1px solid var(--acc);background:var(--acc);color:#fff;cursor:pointer}
.look input:focus-visible,.look button:focus-visible{outline:2px solid #E8A838;outline-offset:2px}
#board tbody tr{cursor:pointer}#board tbody tr:hover td{background:#F2F7F8}
.slm{position:fixed;inset:0;background:rgba(20,33,43,.55);z-index:1000;display:flex;align-items:flex-start;justify-content:center;padding:28px 12px;overflow:auto}
.slm[hidden]{display:none}.slc{background:#fff;border-radius:14px;max-width:1180px;width:100%;padding:16px 18px;box-shadow:0 20px 60px rgba(0,0,0,.35)}
.slc h3{margin:0 90px 4px 0;font-size:18px}.sls{font-size:12.5px;color:#2B3A44;margin-bottom:8px}.sln{font-size:11.5px;color:var(--mut);margin:6px 0 10px;line-height:1.5}
.slx{float:right;border:1px solid var(--line);background:#fff;border-radius:8px;padding:5px 11px;font:600 12px system-ui;cursor:pointer}
.slctl{display:flex;flex-wrap:wrap;gap:5px;align-items:center;margin:6px 0 8px}.slctl span{font-size:11px;color:var(--mut);margin:0 3px 0 8px}.slctl br{flex-basis:100%;content:""}
.slb{border:1px solid var(--line);background:#fff;border-radius:999px;padding:3px 10px;font:600 11.5px system-ui;cursor:pointer;color:var(--ink)}
.slb.on{background:var(--acc);color:#fff;border-color:var(--acc)}.slb:focus-visible,.slx:focus-visible{outline:2px solid #E8A838;outline-offset:2px}
.slctl input{font:12px system-ui;padding:3px 6px;border:1px solid #C9D3D8;border-radius:6px}
tr.slr{cursor:pointer}tr.slr:hover td{background:#F2F7F8}tr.slr.on td{background:#E6F2F0}body.slnoscroll{overflow:hidden}
</style>"""


def _e(x):
    return '<span class="na">&mdash;</span>' if x is None else f'<span class="{"e-p" if x > 0 else "e-n"}">{x:+.1f}</span>'


def _legbars(legs, trig):
    hot = {(t["leg"]): t["side"] for t in trig}
    out = ""
    for m, p in legs.items():
        m = int(m)
        if p is None: out += f'<span class="lg">{m}d <span class="na">n/a</span></span>'; continue
        sd = hot.get(m); cls = f' hot {"h" if sd == "high" else "l"}' if sd else ""
        col = "#B4442F" if p >= 95 else ("#1F6FA8" if p <= 5 else "#9AA7B0")
        out += f'<span class="lg{cls}" title="{m}-day leg at the {p:.0f}th percentile of its history">{m}d <i><b style="left:{max(0, min(35, p * 0.35)):.0f}px;background:{col}"></b></i>{p:.0f}</span>'
    return out


def _gc(g):
    if not g or not g.get("verdict"): return '<span class="call X">no group edge</span>'
    cls = "A" if g.get("admitted") else ("F" if g["verdict"] == "FADE" else "M")
    return f'<span class="call {cls}" title="group q {g.get("q")} &middot; OOS {g.get("oos")}">{g["verdict"].lower()} {g["dir"]}{" &#10003;" if g.get("admitted") else ""}</span>'


def _trig(t, HS):
    od = ""
    for h in HS:
        c = t["odds"].get(str(h)) or t["odds"].get(h) or {}
        a, b = c.get("all"), c.get("base")
        g = (t["group"].get(str(h)) or t["group"].get(h))
        if a:
            od += (f'<div><b>+{h}d</b> {a["up"]:.0f}% vs {b}% {_e(c.get("edge"))}<span>med {a["med"]:+.2f}% &middot; n{a["n"]}</span>{_gc(g)}</div>')
        else:
            od += f'<div><b>+{h}d</b> <span class="na">no history</span>{_gc(g)}</div>'
    sd = "h" if t["side"] == "high" else "l"
    return (f'<div class="tg {sd}"><div class="hd">{t["leg"]}-day leg {t["side"]} &middot; {t["pct"]:.1f}th pct &middot; {t["dist"]:+.2f}% from MA &middot; '
            f'{"<b>fresh episode</b>" if t.get("fresh") else ("stretched since " + str(t.get("ep_start")))}</div>'
            f'<div class="od">{od}</div></div>')


def build(o):
    P, F = o["params"], o["funnel"]; HS = P["hs"]; MAS = P["mas"]
    rows = ""
    o["board"].sort(key=lambda r: (0 if (r.get("trade") and not r["trade"].get("sized_zero")) else (1 if r.get("trade") else 2), -r["n_trig"], -max(abs(t["pct"] - 50) for t in r["trig"])))
    for r in o["board"]:
        tr = r.get("trade")
        if tr and tr.get("verdict") == "STALE":
            trade = f'<span class="call X">no trade: not fresh</span><span class="s">{esc(tr["why"])}</span>'
        elif tr and tr.get("sized_zero"):
            trade = (f'<span class="call X">admitted: {tr["verdict"].lower()} {tr["dir"]} {tr["h"]}d</span><span class="s">{tr["leg"]}d-{tr["side"]} &middot; win {tr["win"]}% vs {tr["base"]}% &middot; '
                     f'<b>{"index - not tradeable" if "index" in tr.get("why", "") else "sizes to 0"}</b> - no trade</span>')
        elif tr:
            trade = (f'<span class="call A">{tr["dir"]} {tr["h"]}d &middot; shadow</span><span class="s">{esc(tr["struct"])}</span><span class="s">win {tr["win"]}% vs {tr["base"]}% &middot; Blend {tr["blend"]}%</span>')
        else:
            trade = '<span class="na">no admitted setup</span>'
        sides = " ".join(sorted({t["side"] for t in r["trig"]})); legs_t = " ".join(str(t["leg"]) for t in r["trig"])
        t0 = r["trig"][0]
        rows += (f'<tr data-g="{r["group"]}" data-side="{sides}" data-legs="{legs_t}" data-n="{r["n_trig"]}" title="Open the spaghetti chart" '
                 f'onclick="slOpen(&#39;{esc(r["t"])}&#39;,{t0["leg"]},&#39;{t0["side"]}&#39;)">'
                 f'<td><b>{esc(r["t"])}</b><span class="s">{esc(r["label"]) if r["label"] != r["t"] else ""}</span><span class="s">{GL[r["group"]]} &middot; {r["close"]} &middot; vol {r["vol"]}%</span></td>'
                 f'<td style="min-width:250px">{_legbars(r["legs"], r["trig"])}<span class="s">{r["n_trig"]} of 4 legs at an extreme</span></td>'
                 f'<td style="min-width:520px">{"".join(_trig(t, HS) for t in r["trig"])}</td><td style="min-width:150px">{trade}</td></tr>')
    trows = "".join(f'<tr><td><b>{esc(t["t"])}</b><span class="s">{GL[t["group"]]}</span></td><td>{t["leg"]}-day {t["side"]} &rarr; {t["verdict"].lower()} {t["dir"]} &middot; {t["h"]}d</td>'
                    f'<td>{t["win"]}% vs {t["base"]}%<span class="s">OOS {t.get("oos_win")}% vs {t.get("oos_base")}%</span></td><td>{t["kelly"]} / {t["brier"]} / <b>{t["blend"]}%</b></td>'
                    f'<td>{esc(t["struct"])}</td><td>stop {t["stop_pct"]}%<span class="s">{esc(t["tp"])}</span></td>'
                    f'<td>{("$" + format(t["pm_est"], ",")) if t.get("pm_est") else "&mdash;"}<span class="s">{esc(t["pm_note"])}</span></td></tr>' for t in o["trades"])
    grow = ""
    for g in GL:
        for m in MAS:
            for side in ("high", "low"):
                cs = {c["h"]: c for c in o["groups"] if c["g"] == g and c["leg"] == m and c["side"] == side}
                if not cs: continue
                tds = ""
                for h in HS:
                    c = cs.get(h)
                    if not c: tds += '<td class="na">&mdash;</td>'; continue
                    oos = (f'2023+ {c.get("oos_win")}% vs {c.get("oos_base")}%' if c.get("oos") in ("confirmed", "failed") else f'2023+ thin ({c["clusters_test"]} wk)')
                    tds += (f'<td>{_gc(c)}<span class="s">{_e(c["edge"])} pts vs own base &middot; t {c.get("t")} ({c["clusters_train"]} wk)</span>'
                            f'<span class="s">{("q " + str(c["q"])) if c.get("q") is not None else "no test"} &middot; {oos if c.get("verdict") else ""}</span></td>')
                grow += f'<tr data-g="{g}"><td><b>{GL[g]}</b><span class="s">{m}-day leg stretched {side}</span></td>{tds}</tr>'
    fg = F["flag_by_group"]; fl = F["flag_by_leg"]
    kpis = (f'<div class="kpi"><b>{F["flagged"]}</b><span>flagged today (of {F["names"]})</span></div>'
            + "".join(f'<div class="kpi"><b>{fg.get(g, 0)}</b><span>{GL[g]}</span></div>' for g in GL)
            + "".join(f'<div class="kpi"><b>{fl.get(str(m), 0)}</b><span>{m}-day leg extreme</span></div>' for m in MAS)
            + f'<div class="kpi" style="border-color:#1B7A6E"><b>{F["g_admitted"]}</b><span>admitted group setups</span></div><div class="kpi"><b>{F["trades"]}</b><span>shadow trades today</span></div>')
    flt = ('<div class="flt" id="flt"><span>Class</span>' + '<button class="on" data-f="g" data-v="">All</button>' + "".join(f'<button data-f="g" data-v="{g}">{GL[g]}</button>' for g in GL)
           + '<span>Side</span><button class="on" data-f="side" data-v="">Both</button><button data-f="side" data-v="high">High (95-100)</button><button data-f="side" data-v="low">Low (0-5)</button>'
           + '<span>Leg</span><button class="on" data-f="legs" data-v="">Any</button>' + "".join(f'<button data-f="legs" data-v="{m}">{m}d</button>' for m in MAS)
           + '<span>Min legs</span><button class="on" data-f="n" data-v="1">1+</button><button data-f="n" data-v="2">2+</button><button data-f="n" data-v="3">3+</button><span id="shown"></span></div>')
    head = _aq_chrome_header("MA Stretch Lab", f"Daily stretch scanner - 5 / 21 / 65 / 200-day - {_fmt_stamp()}")
    nav = _build_research_nav_html("TESTING", "📏 MA Stretch Lab")
    foot = _aq_chrome_footer(f"MA Stretch Lab &middot; {F['names']} instruments &middot; data through {o['data_asof']} &middot; built {o['asof']}")
    js = """<script>
var FL={g:'',side:'',legs:'',n:'1'};
function apply(){var k=0;document.querySelectorAll('#board tbody tr').forEach(function(tr){var ok=(!FL.g||tr.dataset.g===FL.g)&&(!FL.side||tr.dataset.side.split(' ').indexOf(FL.side)>=0)&&
 (!FL.legs||tr.dataset.legs.split(' ').indexOf(FL.legs)>=0)&&(+tr.dataset.n>=+FL.n);tr.style.display=ok?'':'none';if(ok)k++;});document.getElementById('shown').textContent=k+' shown';}
document.querySelectorAll('#flt button').forEach(function(b){b.addEventListener('click',function(){var f=b.dataset.f;document.querySelectorAll('#flt button[data-f="'+f+'"]').forEach(function(x){x.classList.toggle('on',x===b);});
 FL[f]=b.dataset.v;apply();});});apply();
var LIB=null;function ff(x){return x==null?'&mdash;':x;}
function look(){var t=(document.getElementById('lk').value||'').trim().toUpperCase();var out=document.getElementById('lkout');if(!t)return;
 var go=function(){var r=LIB[t];if(!r){out.innerHTML='<p class="note">'+t+' is not in the universe (or is cash-like). Ratios are written A/B, e.g. SPY/RSP.</p>';return;}
  var now='';[5,21,65,200].forEach(function(m){var p=r.now[m];now+='<b>'+m+'d</b> '+(p==null?'n/a':p.toFixed(0)+'th')+' &nbsp; ';});
  var rows='';[5,21,65,200].forEach(function(m){['h','l'].forEach(function(s){var tds='';[5,10,21,63].forEach(function(h){var c=r.cells[m+s+'_'+h];
   if(!c||!c.all){tds+='<td class="na">&mdash;</td>';return;}var a=c.all,e=c.edge;
   tds+='<td><b>'+a.up.toFixed(0)+'%</b> vs '+ff(c.base)+'% '+(e==null?'':'<span class="'+(e>0?'e-p':'e-n')+'">'+(e>0?'+':'')+e.toFixed(1)+'</span>')+
   '<span class="s">med '+(a.med>0?'+':'')+a.med.toFixed(2)+'% &middot; n'+a.n+(c.read?' &middot; own read: '+c.read:'')+'</span></td>';});
   rows+='<tr><td><b>'+m+'-day '+(s=='h'?'high':'low')+'</b><span class="s">leg at '+(s=='h'?'95-100':'0-5')+'th pct</span></td>'+tds+'</tr>';});});
  out.innerHTML='<p class="note"><b>'+t+'</b> ('+r.g.replace('_',' ')+', vol '+r.vol+'%) today: '+now+'</p><div class="tw"><table><thead><tr><th>Stretch</th><th>+5d</th><th>+10d</th><th>+21d</th><th>+63d</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
  '<p class="note">Every past episode of each leg at each extreme, vs the instrument\\'s own base. Own reads are context only - the tradeable call is the group verdict.</p>';};
 if(LIB)return go();out.innerHTML='<p class="note">loading...</p>';fetch('data/stretch_lab_lib.json').then(function(x){return x.json();}).then(function(j){LIB=j;go();})
  .catch(function(){out.innerHTML='<p class="note">Could not load the odds library.</p>';});}
</script>"""
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MA Stretch Lab</title>{CSS}</head><body>
{head}
{nav}
<div class="wrap"><div class="intro"><h1>MA Stretch Lab: what is stretched today, and what usually happens next</h1>
<p>Every stock, ETF, commodity future and ratio spread in the universe ({F['names']}), scanned each day on four inputs: its distance from the <b>5, 21, 65 and 200-day</b>
moving averages, each ranked against the instrument's <b>own full history</b> (no look-ahead). It appears below when <b>at least one</b> of the four is at the
<b>95th-100th</b> percentile (stretched high) or the <b>0-5th</b> (stretched low).</p>
<p>For every triggered leg: the <b>total odds</b> at +5, +10, +21 and +63 sessions from every past episode of that same leg at that same extreme &mdash; chance of being up vs
the instrument's normal drift, median, sample size &mdash; and the <b>group verdict</b> (fade or momentum) for that leg in its asset class. Group verdicts are the tradeable
call: decided on data before {P['split']}, corrected for how many setups we test (q &le; {P['q_max']}), and confirmed on {P['split'][:4]}+ (&#10003; = admitted).
Admitted setups go to the <b>Auto Zone shadow book</b> first.</p></div>
<div class="kpis">{kpis}</div>
<h2>1 &middot; Stretched today <span style="font-size:12px;font-weight:400;color:#5F6E78">&mdash; click any row for the spaghetti chart by start date</span></h2>{flt}
<div class="tw"><table id="board"><thead><tr><th>Instrument</th><th>Legs today (percentile of history)</th><th>Triggered legs: total odds and group verdict</th><th>Shadow trade</th></tr></thead>
<tbody>{rows or '<tr><td colspan="4">Nothing at an extreme today.</td></tr>'}</tbody></table></div>
{('<div class="note" style="color:#9C2F23"><b>Excluded as data suspects</b> (a one-day move over 50% - usually an unadjusted split or spin-off, which fakes a stretch): ' + ", ".join(f"{esc(x['t'])} {x['move']:+.0f}% on {x['date']}" for x in o.get("suspects", [])) + '</div>') if o.get("suspects") else ""}
<div class="note">Leg bars: red marker = 95th+ (stretched high), blue = 5th or below (stretched low). Odds: up-rate vs the instrument's own base (the coloured number is the gap),
median and n. A "no group edge" tag means that leg/side in this asset class has done no better or worse than an ordinary week.</div>
<h2>2 &middot; Admitted shadow trades ({len(o['trades'])})</h2>
<div class="tw"><table><thead><tr><th>Instrument</th><th>Call</th><th>Win vs base</th><th>Kelly / Brier / Blend</th><th>Structure</th><th>Exits</th><th>Portfolio Margin</th></tr></thead>
<tbody>{trows or '<tr><td colspan="7">None today.</td></tr>'}</tbody></table></div>
<h2>3 &middot; Group odds map: by asset class, leg and side</h2>
<div class="tw"><table><thead><tr><th>Group &middot; leg &middot; side</th>{"".join(f"<th>+{h}d</th>" for h in HS)}</tr></thead><tbody>{grow}</tbody></table></div>
<div class="note">Each event is scored against ITS OWN instrument's base for that window (hit rate and return over its normal drift), so a ratio's orientation or a name's trend cannot
pass for an edge; events cluster to one observation per week; t-test on the weekly excess. {F['g_cells']} group cells tested &rarr; {F['g_verdicts']} verdicts &rarr; {F['g_pass_q']} survive
multiple testing &rarr; {F['g_oos']} hold on {P['split'][:4]}+ &rarr; <b>{F['g_admitted']} admitted</b>.</div>
<h2>4 &middot; Look up any instrument</h2>
<div class="look"><input id="lk" placeholder="e.g. NVDA or SPY/RSP" aria-label="Ticker or ratio" onkeydown="if(event.key==='Enter')look()"><button onclick="look()">Show odds</button>
<button onclick="var t=(document.getElementById('lk').value||'').trim().toUpperCase();if(t)slOpen(t,21,'low')">Open chart</button></div><div id="lkout"></div>
<div class="note">Data: rc_hist daily closes and Spread Lab closes (ratios, 2018+) through {o['data_asof']}. Cash-like instruments excluded. Educational research, not advice.</div>
</div>{js}<script src="stretch_lab_explorer.js"></script>
{foot}</body></html>"""
    (WEB / "stretch_lab.html").write_text(html, encoding="utf-8")
    (WEB / "stretch_lab_explorer.js").write_text((BASE / "stretch_lab_explorer.js").read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Saved: web/stretch_lab.html ({len(html):,} bytes)")


if __name__ == "__main__":
    build(json.loads((WEB / "data" / "stretch_lab.json").read_text(encoding="utf-8")))
