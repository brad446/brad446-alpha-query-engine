"""cockpit.py - the Research Cockpit: every idea from every protocol, filterable, scored, with the Name Report beside it (Brad 2026-10-11).

    python cockpit.py      -> web/cockpit.html  (static shell; reads web/data/cockpit.json written nightly by cockpit_export.py)

Left: filters (feed dates, protocols, side, regime theme, scored only, search).  Middle: the claimed-vs-actual strip for the current
filter, the per-protocol calibration table (claimed win vs realized hit at each idea's own horizon) and the ideas table.  Right: the
selected idea and its Name Report (name_report.html?t=...). The page is MASTER-ONLY in the worker (the Name Report API is too).
"""
from datetime import datetime
from pathlib import Path
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer
import query_lab as QL

WEB = Path(__file__).parent / "web"

CSS = """
.wrap{max-width:1680px}
.ck{display:grid;grid-template-columns:230px minmax(0,1fr) minmax(0,560px);gap:16px;align-items:start}
@media(max-width:1300px){.ck{grid-template-columns:220px minmax(0,1fr)}.ck-detail{grid-column:1/-1}}
@media(max-width:820px){.ck{grid-template-columns:minmax(0,1fr)}.qlab .ck-f,.qlab .ck-detail{position:static;max-height:none}}
.qlab .ck-f{background:#fff;border:1px solid #E2E8EC;border-radius:12px;padding:12px 14px;position:sticky;top:96px;max-height:calc(100vh - 110px);overflow:auto}
.qlab .ck-f h4{font-size:11px;text-transform:uppercase;letter-spacing:.3px;color:#5F6E78;margin:12px 0 6px}
.qlab .ck-f h4:first-child{margin-top:0}
.qlab .ck-f label{display:flex;align-items:center;gap:6px;font-size:12.5px;margin:3px 0;color:#14212B;text-transform:none;letter-spacing:0}
.qlab .ck-f label small{margin-left:auto;color:#5F6E78}
.qlab .ck-f input[type=date],.qlab .ck-f input[type=search],.qlab .ck-f select{width:100%;box-sizing:border-box;font:inherit;font-size:12.5px;padding:5px 8px;border:1px solid #E2E8EC;border-radius:7px}
.qlab .ck-f .lnk{font-size:11.5px;color:#1B7A6E;cursor:pointer;margin-right:8px}
.qlab .strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin-bottom:10px}
.qlab .strip div{background:#fff;border:1px solid #E2E8EC;border-radius:10px;padding:8px 12px}
.qlab .strip b{display:block;font-size:19px;font-variant-numeric:tabular-nums}.qlab .strip span{font-size:11px;color:#5F6E78}
.qlab th.s{cursor:pointer}.qlab tr.sel td{background:#E8F5F1}.qlab tr.ck-row{cursor:pointer}.qlab tr.ck-row:hover td{background:#F2F8F7}
.qlab td.sig{white-space:normal;min-width:180px;max-width:320px;color:#2B3A44}
.qlab .ck-detail{background:#fff;border:1px solid #E2E8EC;border-radius:12px;padding:12px 14px;position:sticky;top:96px}
.qlab .ck-detail iframe{width:100%;height:calc(100vh - 330px);min-height:460px;border:1px solid #E2E8EC;border-radius:10px;margin-top:8px}
.qlab .kv{display:grid;grid-template-columns:auto 1fr;gap:3px 12px;font-size:12.5px}.qlab .kv span{color:#5F6E78}
"""

BODY = r"""
<div class="qlab ck">
  <aside class="ck-f" id="filters">
    <h4>Feed dates</h4>
    <input type="date" id="f-from" aria-label="From"> <input type="date" id="f-to" aria-label="To" style="margin-top:4px">
    <h4>Search</h4><input type="search" id="f-q" placeholder="Name or signal" aria-label="Search">
    <h4>Side</h4><select id="f-dir"><option value="">Both</option><option value="long">Long</option><option value="short">Short</option></select>
    <h4>Regime theme</h4><select id="f-theme"><option value="">All</option></select>
    <h4>Outcomes</h4><label><input type="checkbox" id="f-scored"> Scored ideas only</label>
    <h4>Protocols <span class="lnk" id="p-all">all</span><span class="lnk" id="p-none">none</span></h4>
    <div id="f-proto"></div>
  </aside>
  <main>
    <div class="strip" id="strip"></div>
    <h2 style="margin-top:4px">Claimed vs actual, by protocol</h2>
    <p class="note" style="margin-top:0">Claimed = the average win rate each protocol stated for ideas that have matured; actual = how often they paid off at their own horizon.
    A protocol that keeps claiming more than it delivers is overconfident by the gap. Click a protocol to filter to it.</p>
    <div class="tw"><table id="cal"></table></div>
    <h2>Ideas</h2>
    <p class="note" id="shown" style="margin-top:0"></p>
    <div class="tw" style="max-height:640px;overflow:auto"><table id="ideas"></table></div>
    <p class="note" id="src"></p>
  </main>
  <aside class="ck-detail" id="detail"><p class="note" style="margin:0">Click an idea to see it here, with its Name Report.</p></aside>
</div>
"""

JS = r"""
(() => {
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const pct = (v, d = 1) => v == null ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(d) + '%';
const cls = v => v == null ? 'na' : v > 0 ? 'p' : v < 0 ? 'n' : '';
let ALL = [], VIEW = [], sortK = 'asof', sortD = -1, protoOn = new Set(), SEL = null, GEN = '';
const avg = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : null;

fetch('/data/cockpit.json', {cache: 'no-cache'}).then(r => r.json()).then(d => {
  GEN = d.generated || '';
  ALL = d.rows.map(r => Object.fromEntries(d.cols.map((c, i) => [c, r[i]])));
  const dates = [...new Set(ALL.map(r => r.asof))].sort();
  $('f-from').value = dates[0] || ''; $('f-to').value = dates[dates.length - 1] || '';
  const protos = {}; ALL.forEach(r => protos[r.protocol] = (protos[r.protocol] || 0) + 1);
  Object.keys(protos).sort().forEach(p => { protoOn.add(p);
    const l = document.createElement('label'); const c = document.createElement('input'); c.type = 'checkbox'; c.checked = true; c.dataset.p = p;
    c.onchange = () => { c.checked ? protoOn.add(p) : protoOn.delete(p); draw(); };
    l.append(c, document.createTextNode(' ' + p)); const s = document.createElement('small'); s.textContent = protos[p]; l.append(s); $('f-proto').append(l); });
  [...new Set(ALL.map(r => r.theme).filter(Boolean))].sort().forEach(t => $('f-theme').append(new Option(t, t)));
  draw();
}).catch(e => { $('shown').textContent = 'Could not load the ledger export (web/data/cockpit.json): ' + e.message; });

['f-from', 'f-to', 'f-dir', 'f-theme', 'f-scored'].forEach(id => $(id).addEventListener('change', draw));
$('f-q').addEventListener('input', draw);
$('p-all').onclick = () => { document.querySelectorAll('#f-proto input').forEach(c => { c.checked = true; protoOn.add(c.dataset.p); }); draw(); };
$('p-none').onclick = () => { document.querySelectorAll('#f-proto input').forEach(c => { c.checked = false; }); protoOn.clear(); draw(); };

function filtered(){
  const f = $('f-from').value, t = $('f-to').value, dr = $('f-dir').value, th = $('f-theme').value, sc = $('f-scored').checked, q = $('f-q').value.trim().toLowerCase();
  return ALL.filter(r => protoOn.has(r.protocol) && (!f || r.asof >= f) && (!t || r.asof <= t) && (!dr || r.dir === dr) && (!th || r.theme === th)
    && (!sc || r.hit_h != null) && (!q || String(r.sym).toLowerCase().includes(q) || String(r.signal).toLowerCase().includes(q)));
}
function draw(){
  VIEW = filtered();
  const scored = VIEW.filter(r => r.hit_h != null);
  const claim = avg(scored.filter(r => r.win != null).map(r => r.win)), act = scored.length ? scored.filter(r => r.hit_h).length / scored.length * 100 : null;
  const names = new Set(VIEW.map(r => r.sym)).size;
  $('strip').innerHTML = [[VIEW.length.toLocaleString(), 'ideas'], [names.toLocaleString(), 'names'], [scored.length.toLocaleString(), 'scored so far'],
    [claim == null ? '—' : claim.toFixed(1) + '%', 'claimed win (scored)'], [act == null ? '—' : act.toFixed(1) + '%', 'actual hit rate'],
    [pct(avg(scored.map(r => r.rh)), 2), 'mean return, own horizon']].map(([v, l]) => `<div><b>${v}</b><span>${l}</span></div>`).join('');
  // calibration by protocol
  const by = {}; VIEW.forEach(r => { (by[r.protocol] = by[r.protocol] || []).push(r); });
  const cal = Object.entries(by).map(([p, rs]) => { const s = rs.filter(r => r.hit_h != null);
    const c = avg(s.filter(r => r.win != null).map(r => r.win)), a = s.length ? s.filter(r => r.hit_h).length / s.length * 100 : null;
    return {p, n: rs.length, s: s.length, c, a, gap: c != null && a != null ? a - c : null, ret: avg(s.map(r => r.rh))}; })
    .sort((x, y) => (y.s - x.s) || (y.n - x.n));
  $('cal').innerHTML = '<thead><tr><th>Protocol</th><th>Ideas</th><th>Scored</th><th>Claimed win</th><th>Actual hit</th><th>Gap</th><th>Mean return</th></tr></thead><tbody>' +
    cal.map(x => `<tr class="ck-row" data-p="${esc(x.p)}"><td>${esc(x.p)}</td><td>${x.n}</td><td>${x.s}</td><td>${x.c == null ? '—' : x.c.toFixed(1) + '%'}</td>` +
      `<td>${x.a == null ? '—' : x.a.toFixed(1) + '%'}</td><td class="${cls(x.gap)}">${x.gap == null ? '—' : (x.gap > 0 ? '+' : '') + x.gap.toFixed(1) + ' pts'}</td><td class="${cls(x.ret)}">${pct(x.ret, 2)}</td></tr>`).join('') + '</tbody>';
  $('cal').querySelectorAll('tr.ck-row').forEach(tr => tr.onclick = () => { protoOn = new Set([tr.dataset.p]);
    document.querySelectorAll('#f-proto input').forEach(c => c.checked = c.dataset.p === tr.dataset.p); draw(); });
  // ideas table
  const cols = [['asof', 'Date'], ['protocol', 'Protocol'], ['sym', 'Name'], ['dir', 'Side'], ['horizon', 'Days'], ['win', 'Claimed win'], ['base', 'Base'], ['n', 'n'],
                ['med', 'Claimed median'], ['r5', '5d'], ['r10', '10d'], ['r21', '21d'], ['rh', 'Own horizon'], ['signal', 'Signal']];
  const num = new Set(['horizon', 'win', 'base', 'n', 'med', 'r5', 'r10', 'r21', 'rh']);
  const rows = VIEW.slice().sort((a, b) => { const x = a[sortK], y = b[sortK]; if(x == null && y == null) return 0; if(x == null) return 1; if(y == null) return -1;
    return sortD * (num.has(sortK) ? x - y : String(x).localeCompare(String(y))); });
  const LIM = 600, shown = rows.slice(0, LIM);
  $('shown').textContent = `${rows.length.toLocaleString()} ideas match` + (rows.length > LIM ? ` · showing the first ${LIM} (narrow the filters to see the rest)` : '') + '. Returns are in the idea’s favour; blank = not matured yet.';
  $('ideas').innerHTML = '<thead><tr>' + cols.map(([k, l]) => `<th class="s" data-k="${k}">${l}${sortK === k ? (sortD > 0 ? ' ▲' : ' ▼') : ''}</th>`).join('') + '</tr></thead><tbody>' +
    shown.map(r => `<tr class="ck-row${SEL === r.id ? ' sel' : ''}" data-id="${r.id}"><td>${r.asof}</td><td>${esc(r.protocol)}</td><td><b>${esc(r.sym)}</b></td><td class="${r.dir === 'long' ? 'p' : 'n'}">${r.dir}</td>` +
      `<td>${r.horizon}</td><td>${r.win == null ? '—' : r.win.toFixed(0) + '%'}</td><td>${r.base == null ? '—' : r.base.toFixed(0) + '%'}</td><td>${r.n == null ? '—' : r.n}</td>` +
      `<td>${pct(r.med, 2)}</td><td class="${cls(r.r5)}">${pct(r.r5)}</td><td class="${cls(r.r10)}">${pct(r.r10)}</td><td class="${cls(r.r21)}">${pct(r.r21)}</td>` +
      `<td class="${cls(r.rh)}">${pct(r.rh)}</td><td class="sig">${esc(r.signal)}</td></tr>`).join('') + '</tbody>';
  $('ideas').querySelectorAll('th.s').forEach(th => th.onclick = () => { const k = th.dataset.k; sortD = sortK === k ? -sortD : (num.has(k) ? -1 : 1); sortK = k; draw(); });
  $('ideas').querySelectorAll('tr.ck-row').forEach(tr => tr.onclick = () => select(tr.dataset.id));
  $('src').textContent = `Source: the idea ledger (ledger/ideas.db), exported ${GEN}. Entry = the close of the idea's feed date; returns are scored at 5 / 10 / 21 sessions and at each idea's own horizon.`;
}
function select(id){
  const r = ALL.find(x => x.id === id); if(!r) return; SEL = id;
  document.querySelectorAll('#ideas tr.ck-row').forEach(tr => tr.classList.toggle('sel', tr.dataset.id === id));
  const t = String(r.sym).replace(/ \(.*$/, '');
  $('detail').innerHTML = `<h2 style="margin:0 0 6px">${esc(r.sym)} · ${r.dir}</h2><div class="kv">` +
    [['Protocol', r.protocol], ['Feed date', r.asof], ['Horizon', r.horizon + ' sessions'], ['Claimed', `${r.win == null ? '—' : r.win + '%'} win vs ${r.base == null ? '—' : r.base + '%'} base · n=${r.n ?? '—'} · median ${pct(r.med, 2)}`],
     ['Signal', r.signal], ['Theme', r.theme || '—'], ['Outcome', r.rh == null ? 'not matured yet' : `${pct(r.rh)} at ${r.horizon} sessions (${r.hit_h ? 'hit' : 'miss'}, exit ${r.exit_h})`]]
      .map(([k, v]) => `<span>${k}</span><div>${esc(v)}</div>`).join('') + '</div>' +
    `<iframe title="Name Report for ${esc(t)}" src="name_report.html?t=${encodeURIComponent(t)}#sd"></iframe>`;
}
})();
"""


def build():
    html = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Research Cockpit</title><style>{QL.PAGE_CSS}</style><style>{QL.CSS}</style><style>{CSS}</style></head><body>'
            + _build_research_nav_html("TESTING", "🧭 Research Cockpit")
            + _aq_chrome_header("Research Cockpit", "Every idea from every protocol, what it claimed and what happened")
            + '<div class="wrap"><h1>Research Cockpit</h1>' + BODY + f"<script>{JS}</script></div>"
            + _aq_chrome_footer(f"Built {datetime.now():%b %d, %Y}") + "</body></html>")
    (WEB / "cockpit.html").write_text(html, encoding="utf-8")
    print(f"Saved: {WEB / 'cockpit.html'}")


if __name__ == "__main__":
    build()
