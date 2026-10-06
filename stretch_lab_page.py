"""stretch_lab_page.py - web/stretch_lab.html for the MA Stretch Lab (ma_stretch_lab.py calls build(out)). Research site, TESTING nav.

Sections: the honest funnel (name-level vs group-level), the group odds map (fade / momentum by group x side x level x horizon, train vs
out-of-sample), today's stretched names with their total odds per horizon, any admitted shadow trades, and a lookup for any name
(fetches data/stretch_lab_lib.json in the browser)."""
import json
from html import escape as esc
from pathlib import Path

BASE = Path(__file__).resolve().parent
WEB = BASE / "web"
try:
    from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer, _fmt_stamp
except Exception:
    _build_research_nav_html = lambda *a, **k: ""; _aq_chrome_header = lambda *a, **k: ""; _aq_chrome_footer = lambda *a, **k: ""; _fmt_stamp = lambda: ""

CSS = """<style>:root{--acc:#1B7A6E;--line:#E2E8EC;--mut:#5F6E78;--ink:#14212B;--up:#0F6B5F;--dn:#9C2F23}
body{margin:0;background:#F6F8F9;color:var(--ink);font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:1400px;margin:0 auto;padding:18px 16px 30px}h1{font-size:22px;margin:6px 0;text-wrap:balance}h2{font-size:16px;margin:26px 0 6px}
.intro p{max-width:1000px;color:#2B3A44;margin:6px 0}.tw{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
thead th{background:#EEF3F5;font-size:11.5px;color:var(--mut);text-transform:uppercase;letter-spacing:.3px;white-space:nowrap}
td span{display:block;font-size:10.5px;color:var(--mut)}.na{color:#B9C3C9}
.note{font-size:11.5px;color:var(--mut);margin-top:10px;line-height:1.6;max-width:1000px}
.kpis{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}.kpi{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:150px}
.kpi b{display:block;font-size:20px}.kpi span{font-size:11.5px;color:var(--mut)}
.call{display:inline-block;padding:2px 8px;border-radius:999px;font-weight:700;font-size:11px;white-space:nowrap}
.call.F{background:#F8E4E1;color:var(--dn)}.call.M{background:#DDF1EE;color:var(--up)}.call.A{background:var(--acc);color:#fff}.call.X{background:#EEF1F3;color:var(--mut)}
.e-p{color:var(--up);font-weight:700}.e-n{color:var(--dn);font-weight:700}
.funnel{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:10px 0}.fstep{background:#fff;border:1px solid var(--line);border-radius:9px;padding:7px 12px;font-size:12px}
.fstep b{font-size:16px;display:block}.farr{color:var(--mut)}
.look{display:flex;gap:8px;align-items:center;margin:8px 0}.look input{font:14px system-ui;padding:8px 10px;border:1px solid #C9D3D8;border-radius:8px;width:160px}
.look button{font:600 13px system-ui;padding:8px 14px;border-radius:8px;border:1px solid var(--acc);background:var(--acc);color:#fff;cursor:pointer}
.look input:focus-visible,.look button:focus-visible{outline:2px solid #E8A838;outline-offset:2px}
.legbar{display:inline-block;width:46px;height:7px;background:#EEF1F3;border-radius:4px;position:relative;vertical-align:middle;margin-right:4px}
.legbar i{position:absolute;top:0;bottom:0;width:3px;border-radius:2px}
</style>"""


def _e(x):
    if x is None: return '<span class="na">&mdash;</span>'
    return f'<span class="{"e-p" if x > 0 else "e-n"}">{x:+.1f}</span>'


def _odds(c):
    """one horizon's total odds for a name cell: up% vs base, median, IQR, n."""
    if not c or not c.get("all"): return '<td class="na">&mdash;</td>'
    a = c["all"]; b = c.get("base_all"); e = (a["up"] - b) if b is not None else None
    return (f'<td><b>{a["up"]:.0f}%</b> vs {b if b is not None else "?"}% {_e(e)}<span>med {a["med"]:+.2f}% &middot; IQR {a["p25"]:+.1f} / {a["p75"]:+.1f} &middot; n{a["n"]}</span></td>')


def _gcall(g):
    if not g or not g.get("verdict"): return '<span class="call X">no edge</span>'
    cls = "A" if g.get("admitted") else ("F" if g["verdict"] == "FADE" else "M")
    return f'<span class="call {cls}">{g["verdict"].lower()} {g["dir"]}{" &#10003;" if g.get("admitted") else ""}</span>'


def build(o):
    P, F = o["params"], o["funnel"]; HS = P["hs"]
    # group map
    grow = ""
    for g in ("stocks", "equity_etfs", "bond_etfs", "futures"):
        for side in ("high", "low"):
            for lvl in (2, 3):
                cs = {c["h"]: c for c in o["groups"] if c["g"] == g and c["side"] == side and c["lvl"] == lvl}
                if not cs: continue
                tds = ""
                for h in HS:
                    c = cs.get(h)
                    if not c: tds += '<td class="na">&mdash;</td>'; continue
                    oos = (f'OOS {c.get("oos_win")}% vs {c.get("oos_base")}% ({c["clusters_test"]} wk)' if c.get("oos") in ("confirmed", "failed")
                           else f'OOS thin ({c["clusters_test"]} wk)')
                    tds += (f'<td>{_gcall(c)}<span>train {c["up_train"]}% vs {c["base_train"]}% {_e(c["edge"])} ({c["clusters_train"]} wk)</span>'
                            f'<span>{("q " + str(c["q"])) if c.get("q") is not None else "no test"} &middot; {oos}</span></td>')
                grow += f'<tr><td><b>{g.replace("_", " ")}</b><span>stretched {side} &middot; {"2 of 3" if lvl == 2 else "all 3"} legs</span></td>{tds}</tr>'
    # today's board
    brow = ""
    for r in o["board"]:
        lg = " ".join(f'<span class="legbar" title="{m}d leg at the {p:.0f}th pct"><i style="left:{max(0, min(43, p * 0.43)):.0f}px;background:{"#9C2F23" if r["side"] == "high" else "#0F6B5F"}"></i></span>{m}d {p:.0f}'
                      for m, p in r["legs"].items())
        gc = {c["h"]: c for c in (r.get("gcells") or []) if c}
        tr = r.get("trade")
        trade = (f'<span class="call A">{tr["dir"]} {tr["h"]}d &middot; shadow</span><span>{esc(tr["struct"])} &middot; Blend {tr["blend"]}% &middot; win {tr["win"]}% vs {tr["base"]}%</span>'
                 if tr else '<span class="na">no admitted setup</span>')
        brow += (f'<tr><td><b>{esc(r["t"])}</b><span>{r["group"].replace("_", " ")} &middot; {r["close"]}</span></td>'
                 f'<td><span class="call {"F" if r["side"] == "high" else "M"}">{r["side"]} L{r["lvl"]}</span><span>day {r["day"]} &middot; vol {r["vol"]}%</span></td>'
                 f'<td style="white-space:nowrap">{lg}</td>'
                 + "".join(_odds(c) for c in r["cells"]) +
                 f'<td>{" ".join(_gcall(gc.get(h)) for h in HS if gc.get(h) and gc[h].get("verdict")) or _gcall(None)}</td><td>{trade}</td></tr>')
    trows = "".join(f'<tr><td><b>{esc(t["t"])}</b></td><td>{t["verdict"]} {t["dir"]} &middot; {t["h"]}d</td><td>{t["win"]}% vs {t["base"]}%<span>group {t["g_win"]}% vs {t["g_base"]}%</span></td>'
                    f'<td>{t["kelly"]} / {t["brier"]} / <b>{t["blend"]}%</b></td><td>{esc(t["struct"])}</td><td>stop {t["stop_pct"]}%<span>{esc(t["tp"])}</span></td>'
                    f'<td>{("$" + format(t["pm_est"], ",")) if t.get("pm_est") else "&mdash;"}<span>{esc(t["pm_note"])}</span></td></tr>' for t in o["trades"])
    hd = "".join(f"<th>+{h}d odds</th>" for h in HS)
    head = _aq_chrome_header("MA Stretch Lab", f"Total odds after an MA stretch - tested honestly - {_fmt_stamp()}")
    nav = _build_research_nav_html("TESTING", "📏 MA Stretch Lab")
    foot = _aq_chrome_footer(f"MA Stretch Lab &middot; {F['names']} names &middot; data through {o['data_asof']} &middot; built {o['asof']}")
    js = """<script>
var LIB=null;function f(x){return x==null?'&mdash;':x;}
function look(){var t=(document.getElementById('lk').value||'').trim().toUpperCase();var out=document.getElementById('lkout');if(!t)return;
 var go=function(){var r=LIB[t];if(!r){out.innerHTML='<p class="note">'+t+' is not in the universe (or is cash-like and excluded).</p>';return;}
  var rows='';['high','low'].forEach(function(s){[2,3].forEach(function(l){var tds='';[5,10,21,63].forEach(function(h){var c=r.cells[s+l+'_'+h];
   if(!c||!c.all){tds+='<td class="na">&mdash;</td>';return;}var a=c.all,e=c.base_all!=null?(a.up-c.base_all):null;
   tds+='<td><b>'+a.up.toFixed(0)+'%</b> vs '+f(c.base_all)+'% '+(e==null?'':'<span class="'+(e>0?'e-p':'e-n')+'" style="display:inline">'+(e>0?'+':'')+e.toFixed(1)+'</span>')+
   '<span>med '+(a.med>0?'+':'')+a.med.toFixed(2)+'% &middot; n'+a.n+(c.verdict?' &middot; name read: '+c.verdict.toLowerCase()+' '+c.dir+' (q '+f(c.q)+', OOS '+f(c.oos)+')':'')+'</span></td>';});
   rows+='<tr><td><b>'+s+' L'+l+'</b><span>'+(l==2?'2 of 3':'all 3')+' legs</span></td>'+tds+'</tr>';});});
  out.innerHTML='<div class="tw"><table><thead><tr><th>'+t+' &middot; vol '+r.vol+'%</th><th>+5d</th><th>+10d</th><th>+21d</th><th>+63d</th></tr></thead><tbody>'+rows+'</tbody></table></div>'+
  '<p class="note">All years. Name-level reads are shown for context only: none of them survives the multiple-testing correction on its own.</p>';};
 if(LIB)return go();out.innerHTML='<p class="note">loading...</p>';fetch('data/stretch_lab_lib.json').then(function(x){return x.json();}).then(function(j){LIB=j;go();})
  .catch(function(){out.innerHTML='<p class="note">Could not load the odds library.</p>';});}
</script>"""
    html = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>MA Stretch Lab</title>{CSS}</head><body>
{head}
{nav}
<div class="wrap"><div class="intro"><h1>MA Stretch Lab: what really happens after a name is stretched from its moving averages</h1>
<p>Every name in the universe ({F['names']} stocks, ETFs and futures, daily closes 2011+). A leg is <b>stretched</b> when its distance from the 21, 65 or 200-day
average is at the 95th percentile of its own last three years (no look-ahead); a setup is <b>L2</b> (2 of 3 legs) or <b>L3</b> (all 3), counted once per episode.
For each, the <b>total odds</b> at +5, +10, +21 and +63 sessions: the chance of being up, the median and the middle half of outcomes &mdash; always against the
name's own base drift. Fade or momentum is <b>measured</b>, never assumed.</p>
<p><b>The honesty gates.</b> Calls are made on data before {P['split']} and must hold on {P['split'][:4]}+ data; every edge is corrected for how many things we tested
(Benjamini-Hochberg, q &le; {P['q_max']}); and same-week events count once. Admitted setups trade in the <b>Auto Zone shadow book</b> first &mdash; nothing reaches the
desk until it earns it.</p></div>
<h2>The honest funnel</h2>
<div class="funnel"><div class="fstep"><b>{F['cells']:,}</b>name-level cells</div><span class="farr">&rarr;</span><div class="fstep"><b>{F['verdicts']:,}</b>looked like an edge</div><span class="farr">&rarr;</span>
<div class="fstep"><b>{F['pass_q']}</b>survive multiple testing</div><span class="farr">|</span>
<div class="fstep"><b>{F['g_cells']}</b>group-level cells</div><span class="farr">&rarr;</span><div class="fstep"><b>{F['g_verdicts']}</b>verdicts</div><span class="farr">&rarr;</span>
<div class="fstep"><b>{F['g_pass_q']}</b>survive multiple testing</div><span class="farr">&rarr;</span><div class="fstep"><b>{F['g_oos']}</b>hold out of sample</div><span class="farr">&rarr;</span><div class="fstep" style="border-color:#1B7A6E"><b>{F['g_admitted']}</b>admitted</div></div>
<div class="note">A single name has 5-20 stretch episodes: far too few to tell an edge from luck once you account for testing {F['cells']:,} combinations. Pooled by group, with one
observation per event week, the samples are large enough to say something real.</div>
<h2>1 &middot; Group odds map: does a stretch fade or keep going?</h2>
<div class="tw"><table><thead><tr><th>Group &middot; setup</th>{"".join(f"<th>+{h}d</th>" for h in HS)}</tr></thead><tbody>{grow}</tbody></table></div>
<div class="note">Each cell: the verdict (&#10003; = admitted: passes multiple testing AND holds out of sample), the train-period up-rate vs the group's own weekly base, the q-value, and the
{P['split'][:4]}+ result. "No edge" means the stretch did no better or worse than an ordinary week.</div>
<h2>2 &middot; Stretched today ({len(o['board'])})</h2>
<div class="tw"><table><thead><tr><th>Name</th><th>Stretch</th><th>Legs (percentile)</th>{hd}<th>Group verdicts</th><th>Shadow trade</th></tr></thead><tbody>{brow or '<tr><td colspan="9">Nothing stretched at L2+ today.</td></tr>'}</tbody></table></div>
<div class="note">Odds columns are the name's own all-years record at today's stretch side and level, vs its base. A shadow trade appears only when the name's group has an
admitted setup at that level and the name's own record does not clearly disagree.</div>
<h2>3 &middot; Admitted shadow trades ({len(o['trades'])})</h2>
<div class="tw"><table><thead><tr><th>Name</th><th>Call</th><th>Win vs base</th><th>Kelly / Brier / Blend</th><th>Structure</th><th>Exits</th><th>Portfolio Margin</th></tr></thead><tbody>{trows or '<tr><td colspan="7">None today - no stretched name sits in an admitted setup.</td></tr>'}</tbody></table></div>
<h2>4 &middot; Look up any name</h2>
<div class="look"><input id="lk" placeholder="e.g. NVDA" aria-label="Ticker" onkeydown="if(event.key==='Enter')look()"><button onclick="look()">Show odds</button></div><div id="lkout"></div>
<div class="note">Data: rc_hist daily closes through {o['data_asof']}. Cash-like instruments are excluded. Educational research, not advice.</div>
</div>{js}
{foot}</body></html>"""
    (WEB / "stretch_lab.html").write_text(html, encoding="utf-8")
    print(f"Saved: web/stretch_lab.html ({len(html):,} bytes)")


if __name__ == "__main__":
    build(json.loads((WEB / "data" / "stretch_lab.json").read_text(encoding="utf-8")))
