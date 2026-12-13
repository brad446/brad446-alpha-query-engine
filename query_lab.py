"""Query Lab - ask an MA-stretch question in plain English, get the event study back instantly.

    python query_lab.py        -> web/query_lab.html (static shell; the answers come from the worker)

The page posts the question to the research site's worker (/api/query, master session only). The worker parses it
into a spec (ticker or A/B ratio, MA length, threshold, side, date window, horizons), shows that reading back as
editable fields, and answers from Yahoo adjusted daily history - the same source as yfinance / ma_query.py. The MA
warms up on the full history, so a window that starts in 2023 has a 200-day MA on day one. Events are counted as
EPISODES (runs of signal days merged within `gap` sessions), with every-signal-day, baseline and full-history columns
beside them so a thin sample is visible, not hidden. Engine: qlParse / qlClean / qlRun in web/_worker.js.
The advisor Idea Lab uses the Query Machine (advisor_idea_lab.html), not this component. advisor_query.html redirects there.
"""
import json
from pathlib import Path
import pandas as pd
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer

WEB = Path(__file__).parent / "web"

PAGE_CSS = """body{margin:0;background:#F6F8F9;color:#14212B;font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:18px 16px 30px}h1{font-size:22px;margin:6px 0}
.intro{color:#2B3A44;max-width:900px;margin:4px 0 14px}
"""

CSS = """.qlab{--acc:var(--accent,#1B7A6E);--line:#E2E8EC;--mut:#5F6E78;--ink:#14212B;--up:#0F6B5F;--dn:#9C2F23;--warn:#B4442F;color:var(--ink)}
.qlab h2{font-size:16px;margin:24px 0 8px}
.qlab .card{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:12px 0}
.qlab textarea{width:100%;box-sizing:border-box;min-height:64px;font:inherit;padding:10px 12px;border:1px solid var(--line);border-radius:10px;resize:vertical}
.qlab textarea:focus,.qlab input:focus,.qlab select:focus{outline:2px solid var(--acc);outline-offset:1px}
.qlab button{font:inherit;font-weight:600;border:0;border-radius:8px;padding:8px 16px;background:var(--acc);color:#fff;cursor:pointer}
.qlab button.ghost{background:#EEF3F5;color:var(--ink)}.qlab button:disabled{opacity:.55;cursor:default}
.qlab .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
.qlab .ex{font-size:12px;background:#EEF3F5;border-radius:999px;padding:3px 10px;cursor:pointer;color:#2B3A44;border:0;font-weight:400}
.qlab .spec{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px 12px}
.qlab .spec label{font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.3px;display:flex;flex-direction:column;gap:3px}
.qlab .spec input,.qlab .spec select{font:inherit;font-size:13px;padding:5px 8px;border:1px solid var(--line);border-radius:7px;text-transform:none;letter-spacing:0;color:var(--ink);background:#fff}
.qlab .notes{font-size:12px;color:var(--warn);margin-top:6px}
.qlab .err{background:#F8E4E1;color:var(--dn);border-radius:10px;padding:10px 14px;margin:12px 0}
.qlab .lead{font-size:15.5px;max-width:980px}
.qlab .kpis{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}.qlab .kpi{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;min-width:150px}
.qlab .kpi b{display:block;font-size:20px;font-variant-numeric:tabular-nums}.qlab .kpi span{font-size:11.5px;color:var(--mut)}
.qlab .thin{background:#FFF4E0;border:1px solid #F0D9A8;border-radius:10px;padding:9px 13px;font-size:13px;margin:10px 0}
.qlab .tw{overflow-x:auto;background:#fff;border:1px solid var(--line);border-radius:12px}
.qlab table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
.qlab th,.qlab td{padding:7px 10px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
.qlab th:first-child,.qlab td:first-child{text-align:left}
.qlab thead th{background:#EEF3F5;font-size:11px;color:var(--mut);text-transform:uppercase;letter-spacing:.3px}
.qlab thead th span{display:block;text-transform:none;letter-spacing:0;font-weight:400}
.qlab td small{color:var(--mut);margin-left:4px}.qlab .p{color:var(--up);font-weight:700}.qlab .n{color:var(--dn);font-weight:700}.qlab .na{color:#B9C3C9}
.qlab tr.feat td{background:#F2F8F7}
.qlab .note{font-size:11.5px;color:var(--mut);margin-top:10px;line-height:1.6;max-width:1000px}
.qlab .chart{position:relative}.qlab .chart svg{width:100%;height:auto;display:block}
.qlab .tip{position:absolute;pointer-events:none;background:#fff;border:1px solid var(--line);border-radius:8px;box-shadow:0 4px 14px rgba(0,0,0,.12);padding:5px 9px;font-size:12px;white-space:nowrap}
.qlab .hist{font-size:12px;color:var(--mut)}.qlab .hist a{color:var(--acc);cursor:pointer;margin-right:10px}
.qlab .spin{display:inline-block;width:14px;height:14px;border:2px solid #cfe3df;border-top-color:var(--acc);border-radius:50%;animation:sp 0.8s linear infinite;vertical-align:-2px}
@keyframes sp{to{transform:rotate(360deg)}}
"""

HEAD = """
<h1>Query Lab</h1>
<p class="intro">Ask what happens after a ticker or a ratio stretches away from a moving average, in plain English. The answer is computed
on the spot from adjusted daily history, counted in <b>episodes</b> (not days), and set against the baseline and the full history.</p>
"""

COMPONENT = """
<div class="qlab">
<div class="card">
  <textarea id="q" aria-label="Your question" placeholder="What happens when KBWB/SPY is -5% or more below its 200-day MA? Forward returns from 2023 through today."></textarea>
  <div class="row">
    <button id="go">Run</button>
    <span id="status" class="hist"></span>
  </div>
  <div class="row" id="examples">
    <button class="ex">KBWB/SPY -5% or more below its 200-day MA, from 2023</button>
    <button class="ex">SMH 15% above its 200-day MA</button>
    <button class="ex">TSLA 20% above its 50-day MA since 2020, 21 days forward</button>
    <button class="ex">GLD/SLV 8% below the 65-day MA</button>
    <button class="ex">IWM/SPY 6% below the 200-day since 2015</button>
  </div>
  <div class="row hist" id="recent"></div>
</div>

<div class="card" id="specCard" hidden>
  <div style="font-weight:600;margin-bottom:8px">I read your question as</div>
  <div class="spec">
    <label>Ticker or A/B<input id="f_ticker"></label>
    <label>MA length (sessions)<input id="f_ma" type="number" min="2" max="400"></label>
    <label>Side<select id="f_side"><option value="below">At or below</option><option value="above">At or above</option></select></label>
    <label>Distance from MA (%)<input id="f_thr" type="number" step="0.1"></label>
    <label>From<input id="f_start" type="date"></label>
    <label>To (blank = today)<input id="f_end" type="date"></label>
    <label>Horizons (sessions)<input id="f_h"></label>
    <label>Merge runs within (sessions)<input id="f_gap" type="number" min="1" max="252"></label>
  </div>
  <div class="notes" id="notes"></div>
  <div class="row"><button class="ghost" id="rerun">Re-run with these settings</button></div>
</div>

<div id="err" class="err" hidden></div>
<div id="out" hidden>
  <p class="lead" id="lead"></p>
  <div class="kpis" id="kpis"></div>
  <div id="thin" class="thin" hidden></div>
  <h2>Forward returns</h2>
  <div class="tw"><table id="tbl"></table></div>
  <p class="note" id="colnote"></p>
  <h2>Distance from the MA</h2>
  <div class="card chart" id="chart"></div>
  <h2>Episodes in the window</h2>
  <div class="tw"><table id="eps"></table></div>
  <p class="note" id="srcnote"></p>
</div>
</div>
"""

JS = r"""
(() => {
const T = Object.assign({sigLabel:'Signal today', on:'ON', off:'off', sigDays:'signal days', sigCol:'Every signal day', sigDaysCap:'Signal days', foot:'Research only; not a trade signal.', key:'ql_recent'}, window.QL_TEXT || {});
const $ = id => document.getElementById(id);
const pct = (v, d = 1) => { if(v == null) return '—'; const r = Number(v.toFixed(d)); return (r > 0 ? '+' : r < 0 ? '−' : '') + Math.abs(r).toFixed(d) + '%'; };
const cls = v => v == null ? 'na' : v > 0 ? 'p' : v < 0 ? 'n' : '';
const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmtD = s => { const d = new Date(s + 'T00:00:00Z'); return d.toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric', timeZone:'UTC'}); };
let busy = false, lastR = null;

function recent(add){
  let r = []; try { r = JSON.parse(localStorage.getItem(T.key) || '[]'); } catch(e){}
  if(add){ r = [add, ...r.filter(x => x !== add)].slice(0, 6); try { localStorage.setItem(T.key, JSON.stringify(r)); } catch(e){} }
  const box = $('recent'); box.replaceChildren();
  if(r.length){ box.append('Recent: '); r.forEach(q => { const a = document.createElement('a'); a.textContent = q.length > 60 ? q.slice(0, 57) + '…' : q; a.title = q; a.onclick = () => { $('q').value = q; ask({q}); }; box.append(a); }); }
}

async function ask(body){
  if(busy) return; busy = true;
  $('go').disabled = $('rerun').disabled = true;
  $('status').innerHTML = '<span class="spin"></span> pulling history and running the study…';
  $('err').hidden = true;
  try {
    const r = await fetch('/api/query', {method:'POST', headers:{'content-type':'application/json'}, credentials:'same-origin', body:JSON.stringify(body)});
    const j = await r.json().catch(() => ({error:'The server sent back something unreadable.'}));
    if(r.status === 401){ location.reload(); return; }
    if(j.parsed || j.spec) fillSpec(j.parsed || j.spec);
    if(!r.ok || j.error){ showErr(j.error || ('Request failed (' + r.status + ').')); return; }
    if(body.q) recent(body.q);
    fillSpec(j.spec); render(j);
  } catch(e){ showErr('Could not reach the query engine: ' + e.message); }
  finally { busy = false; $('go').disabled = $('rerun').disabled = false; $('status').textContent = ''; }
}
function showErr(m){ $('err').textContent = m; $('err').hidden = false; $('out').hidden = true; }

function fillSpec(s){
  $('specCard').hidden = false;
  $('f_ticker').value = s.ticker || ''; $('f_ma').value = s.ma || '';
  $('f_side').value = s.side || 'below'; $('f_thr').value = s.thr == null ? '' : Math.abs(s.thr);
  $('f_start').value = s.start || ''; $('f_end').value = s.end || '';
  $('f_h').value = (s.horizons || []).join(', '); $('f_gap').value = s.gap || 10;
  $('f_h').dataset.featured = s.featured || '';
  $('notes').textContent = (s.notes || []).join(' ');
}
function specFromFields(){
  return { ticker:$('f_ticker').value.trim(), ma:Number($('f_ma').value), side:$('f_side').value, thr:Number($('f_thr').value),
           start:$('f_start').value || null, end:$('f_end').value || null, gap:Number($('f_gap').value),
           horizons:$('f_h').value.split(/[^0-9]+/).filter(Boolean).map(Number), featured:Number($('f_h').dataset.featured) || null };
}

function render(R){
  const s = R.spec, below = s.side === 'below', H = s.horizons, feat = s.featured || (H.includes(21) ? 21 : H[Math.floor(H.length / 2)]);
  const cond = `${s.ticker} ${below ? 'at or below' : 'at or above'} ${pct(s.thr, Math.abs(s.thr) % 1 ? 1 : 0)} from its ${s.ma}-day MA`;
  const win = `${fmtD(R.history.window_first)} – ${fmtD(R.history.window_last)}`;
  const e = R.cols.episodes[feat], b = R.cols.baseline[feat], f = R.cols.full_history[feat];
  let lead = `<b>${esc(cond)}</b>, ${win}: <b>${R.n.episodes}</b> episode${R.n.episodes === 1 ? '' : 's'} (${R.n.signal_days} ${T.sigDays} of ${R.n.sessions}). `;
  if(e && e.n) lead += `Over ${feat} sessions the median ${s.ticker.includes('/') ? 'relative ' : ''}return after an episode began was <b class="${cls(e.med)}">${pct(e.med)}</b> (${Math.round(e.up)}% up, n=${e.n}) against a baseline of ${pct(b.med)} (${Math.round(b.up)}% up).`;
  else lead += `None has a completed ${feat}-session forward window yet.`;
  $('lead').innerHTML = lead;
  const now = R.now;
  $('kpis').innerHTML = [
    [pct(now.stretch), `Distance from MA, ${fmtD(now.date)}`],
    [now.on ? `${T.on} · ${now.run_days} day${now.run_days === 1 ? '' : 's'}` : T.off, T.sigLabel],
    [String(R.n.episodes), 'Episodes in window'],
    [String(R.n.episodes_full), `Episodes, full history since ${R.history.first.slice(0, 4)}`],
  ].map(([v, l]) => `<div class="kpi"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join('');
  const t = $('thin');
  t.hidden = !R.thin;
  if(R.thin) t.innerHTML = `<b>Thin sample.</b> ${R.n.episodes} episode${R.n.episodes === 1 ? '' : 's'} in the window is too few for a base rate; read this as a description of what happened. The ${T.sigCol.toLowerCase()} column overlaps heavily (one long episode can supply most of it), so lean on the full-history column for a broader read.`;
  const cols = [['episodes', 'Episodes', 'from each episode’s first day'], ['signal_days', T.sigCol, 'overlapping'],
                ['baseline', 'Baseline', 'all days in window'], ['full_history', 'Full history', 'episodes since ' + R.history.first.slice(0, 4)]];
  const cell = st => st && st.n ? `<span class="${cls(st.med)}">${pct(st.med)}</span><small>${Math.round(st.up)}% up · n=${st.n}</small>` : '<span class="na">—</span>';
  $('tbl').innerHTML = `<thead><tr><th>Horizon</th>${cols.map(([, n, sub]) => `<th>${n}<span>${sub}</span></th>`).join('')}</tr></thead><tbody>` +
    H.map(h => `<tr class="${h === feat ? 'feat' : ''}"><td>${h} sessions</td>${cols.map(([k]) => `<td>${cell(R.cols[k][h])}</td>`).join('')}</tr>`).join('') + '</tbody>';
  $('colnote').innerHTML = `Median forward return, share of cases up, and count. ${s.ticker.includes('/') ? 'For a ratio, “up” means the first leg outperformed the second. ' : ''}${T.sigDaysCap} within ${s.gap} sessions of each other are merged into one episode. Forward windows may run past the window’s end date; an episode too recent to have a full window is left out of that horizon.`;
  $('eps').innerHTML = `<thead><tr><th>Start</th><th>End</th><th>${T.sigDaysCap}</th><th>At start</th><th>${below ? 'Deepest' : 'Furthest'}</th>${H.map(h => `<th>${h}d</th>`).join('')}</tr></thead><tbody>` +
    (R.episodes.length ? R.episodes.slice().reverse().map(x => `<tr><td>${fmtD(x.start)}</td><td>${fmtD(x.end)}</td><td>${x.days}</td><td>${pct(x.entry)}</td><td>${pct(x.extreme)}</td>${H.map(h => `<td class="${cls(x.fwd[h])}">${pct(x.fwd[h])}</td>`).join('')}</tr>`).join('')
      : `<tr><td colspan="${5 + H.length}" class="na">No episodes in this window.</td></tr>`) + '</tbody>';
  $('srcnote').textContent = `Source: ${R.source}. History ${R.history.first} to ${R.history.last}; the MA warms up on the full history. The last bar can be today’s intraday price while the market is open. ${T.foot}`;
  $('out').hidden = false;
  lastR = R; drawChart(R);
}

function drawChart(R){
  const box = $('chart'); box.replaceChildren();
  const d = R.chart.d, v = R.chart.v, thr = R.spec.thr; if(!d.length) return;
  const W = Math.max(320, box.clientWidth - 32), Hh = 240, ml = 46, mr = 10, mt = 10, mb = 24;
  const x0 = Date.parse(d[0]), x1 = Date.parse(d[d.length - 1]) || x0 + 1;
  const vals = v.filter(z => z != null); let lo = Math.min(thr, ...vals, 0), hi = Math.max(thr, ...vals, 0); const pad = (hi - lo) * .06 || 1; lo -= pad; hi += pad;
  const X = t => ml + (Date.parse(t) - x0) / Math.max(1, x1 - x0) * (W - ml - mr), Y = z => mt + (hi - z) / (hi - lo) * (Hh - mt - mb);
  const step = (() => { const r = (hi - lo) / 6, p = Math.pow(10, Math.floor(Math.log10(r))); return [1, 2, 5, 10].map(m => m * p).find(m => m >= r); })();
  let g = '';
  for(let t = Math.ceil(lo / step) * step; t <= hi; t += step){ g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(t)}" y2="${Y(t)}" stroke="#E2E8EC"/><text x="${ml - 6}" y="${Y(t) + 4}" text-anchor="end" font-size="11" fill="#5F6E78">${(+t.toFixed(6))}%</text>`; }
  const y0 = new Date(x0).getUTCFullYear(), y1 = new Date(x1).getUTCFullYear(), ys = Math.max(1, Math.ceil((y1 - y0 + 1) / Math.max(2, Math.floor(W / 90))));
  for(let y = y0 + 1; y <= y1; y += ys){ const xx = X(`${y}-01-01`); if(xx > ml + 10) g += `<text x="${xx}" y="${Hh - 6}" text-anchor="middle" font-size="11" fill="#5F6E78">${y}</text>`; }
  g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(0)}" y2="${Y(0)}" stroke="#9AA7AF"/>`;
  g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(thr)}" y2="${Y(thr)}" stroke="#B4442F" stroke-dasharray="5 4"/><text x="${ml + 6}" y="${Y(thr) + (thr < 0 ? 14 : -5)}" font-size="11" fill="#B4442F" paint-order="stroke" stroke="#fff" stroke-width="3">threshold ${pct(thr, Math.abs(thr) % 1 ? 1 : 0)}</text>`;
  let path = '', pen = false;
  v.forEach((z, i) => { if(z == null){ pen = false; return; } path += (pen ? 'L' : 'M') + X(d[i]).toFixed(1) + ',' + Y(z).toFixed(1); pen = true; });
  g += `<path d="${path}" fill="none" stroke="#1B7A6E" stroke-width="1.6" stroke-linejoin="round"/>`;
  R.episodes.forEach(e => { g += `<circle cx="${X(e.start)}" cy="${Y(e.entry)}" r="4" fill="#B4442F" stroke="#fff" stroke-width="1.5"><title>${e.start} · episode start ${pct(e.entry)}</title></circle>`; });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${Hh}" role="img" aria-label="Distance from the moving average over the window">${g}<line id="qlx" y1="${mt}" y2="${Hh - mb}" stroke="#14212B" stroke-opacity=".25" visibility="hidden"/></svg>`;
  const tip = document.createElement('div'); tip.className = 'tip'; tip.hidden = true; box.append(tip);
  const svg = box.querySelector('svg'), rule = svg.querySelector('#qlx');
  svg.addEventListener('pointermove', ev => {
    const r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) / r.width * W; if(px < ml) return;
    const t = x0 + (px - ml) / (W - ml - mr) * (x1 - x0); let i = d.findIndex(z => Date.parse(z) >= t); if(i < 0) i = d.length - 1;
    rule.setAttribute('x1', X(d[i])); rule.setAttribute('x2', X(d[i])); rule.setAttribute('visibility', 'visible');
    tip.textContent = `${fmtD(d[i])} · ${pct(v[i])}`; tip.hidden = false;
    const sx = X(d[i]) / W * r.width + 16; tip.style.left = Math.min(r.width - tip.offsetWidth + 16, Math.max(16, sx - tip.offsetWidth / 2)) + 'px'; tip.style.top = '8px';
  });
  svg.addEventListener('pointerleave', () => { tip.hidden = true; rule.setAttribute('visibility', 'hidden'); });
}

$('go').onclick = () => { const q = $('q').value.trim(); if(q) ask({q}); };
$('q').addEventListener('keydown', e => { if(e.key === 'Enter' && (e.ctrlKey || e.metaKey)) $('go').click(); });
$('rerun').onclick = () => ask({spec:specFromFields()});
document.querySelectorAll('#examples .ex').forEach(b => b.onclick = () => { $('q').value = b.textContent; ask({q:b.textContent}); });
let rz; window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { if(lastR && !$('out').hidden) drawChart(lastR); }, 150); });
recent();
})();
"""


def component(text=None):
    """The query box as a drop-in block (scoped CSS + markup + script). `text` overrides wording per audience."""
    pre = f"<script>window.QL_TEXT={json.dumps(text)};</script>" if text else ""
    return f"<style>{CSS}</style>" + COMPONENT + pre + f"<script>{JS}</script>"


def build():
    now = pd.Timestamp.now()
    html = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Query Lab</title><style>{PAGE_CSS}</style></head><body>'
            + _build_research_nav_html("TESTING", "🔎 Query Lab")
            + _aq_chrome_header("Query Lab", "Plain-English MA-stretch questions, answered from the data")
            + '<div class="wrap">' + HEAD + component() + '</div>'
            + _aq_chrome_footer(f"Built {now:%b %d, %Y}")
            + "</body></html>")
    # 2026-10-11 (Brad): the internal Query Lab is folded into the Name Report's Ask tab - the page redirects there.
    # Advisors use Idea Lab (the Query Machine), not this component.
    html = ('<!DOCTYPE html><html><head><meta charset="UTF-8"><meta http-equiv="refresh" content="0; url=name_report.html#ak">'
            '<title>Name Report</title></head><body><a href="name_report.html#ak">The Query Lab is now the Name Report\'s Ask tab.</a></body></html>')
    out = WEB / "query_lab.html"
    out.write_text(html, encoding="utf-8")
    print(f"Saved: {out}")


if __name__ == "__main__":
    build()
