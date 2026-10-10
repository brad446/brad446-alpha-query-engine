"""Name Report - one page of research on one name, with a question box that can test any condition on it.

    python name_report.py      -> web/name_report.html  (static shell; open as name_report.html?t=PLTR)

Tabs:
  Overview      where the name sits today: returns, distance from its 21/50/200-day MAs and how unusual that is in its own
                history, drawdown from the all-time high, 52-week range, realized vol, a 2-year chart.
  Studies       the standard event studies, several keyed to where the name is TODAY (e.g. "18% or more above the 50-day"),
                each graded by the truth test (Test-an-Idea rule) at 5 / 21 / 63 sessions. Click one to open it in Ask.
  Our research  every research feed that mentions the name today (Testing 15, Best Trades, Daily/Weekly Testing, Ensemble,
                STORM, MA Stretch Lab, Fade vs Momentum, Regime Protocol, Gap regime, Reversal band, Semi top-5, Range-Close,
                Outside reversal), read straight from web/data/*.json, plus the ratios it is a leg of.
  Ask           a plain-English question ("what happens when PLTR closes at a new ATH on a Friday?") -> conditions you can
                see and edit -> episodes, every-signal-day / baseline / full-history columns, and the truth-test verdict per
                horizon, with the multiple-horizon caveat.
Engine: web/_worker.js (qcRun / qcReport / qcParseRules / qcParseClaude; routes /api/report and /api/ask, master session).
Claude reads the question when the site has an ANTHROPIC_API_KEY secret; otherwise the built-in rules do.
"""
from pathlib import Path
import pandas as pd
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer
import query_lab as QL

WEB = Path(__file__).parent / "web"

CSS = """
.nr-top{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:4px 0 6px}
.nr-top input{font:inherit;font-size:15px;padding:7px 10px;border:1px solid #E2E8EC;border-radius:8px;width:150px;text-transform:uppercase}
.nr-tabs{display:flex;gap:4px;border-bottom:1px solid #E2E8EC;margin:12px 0 4px;flex-wrap:wrap}
.nr-tabs button{background:none;color:#5F6E78;border:0;border-bottom:3px solid transparent;border-radius:0;padding:8px 12px;font-weight:600}
.nr-tabs button[aria-selected=true]{color:#14212B;border-bottom-color:#1B7A6E}
.qlab .kpis .kpi small{display:block;font-size:11px;color:#5F6E78}
.qlab .vd{display:inline-block;padding:1px 8px;border-radius:999px;font-weight:700;font-size:11px;white-space:nowrap}
.qlab .vd.up{background:#DDF1EE;color:#0F6B5F}.qlab .vd.dn{background:#F8E4E1;color:#9C2F23}.qlab .vd.no{background:#EEF1F3;color:#5F6E78}.qlab .vd.few{background:#FFF4E0;color:#8A6400}
.qlab .on{color:#B4442F;font-weight:800}
.qlab tr.click{cursor:pointer}.qlab tr.click:hover td{background:#F2F8F7}
.qlab .feed h3{font-size:14px;margin:16px 0 6px}.qlab .feed h3 a{font-weight:400;font-size:12px;color:#1B7A6E;margin-left:6px}
.qlab .feed .ln{background:#fff;border:1px solid #E2E8EC;border-radius:8px;padding:6px 10px;margin:4px 0;font-size:12.5px}
.qlab .feed .ln b{margin-right:6px}
.qlab .cond{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0}
.qlab .cond select,.qlab .cond input{font:inherit;font-size:13px;padding:4px 7px;border:1px solid #E2E8EC;border-radius:7px}
.qlab .cond input{width:76px}.qlab .cond button{padding:3px 9px;background:#EEF3F5;color:#14212B}
.qlab .reader{font-size:11.5px;color:#5F6E78;margin-left:6px}
"""

BODY = r"""
<div class="qlab">
<div class="nr-top">
  <input id="tk" aria-label="Ticker" placeholder="PLTR or KBWB/SPY">
  <button id="load">Open report</button>
  <span id="st" class="hist"></span>
</div>
<div class="nr-tabs" role="tablist">
  <button role="tab" data-tab="ov" aria-selected="true">Overview</button>
  <button role="tab" data-tab="sd" aria-selected="false">Studies</button>
  <button role="tab" data-tab="rs" aria-selected="false">Our research</button>
  <button role="tab" data-tab="ak" aria-selected="false">Ask</button>
</div>
<div id="err" class="err" hidden></div>

<section id="t-ov">
  <p class="lead" id="ov-lead"></p>
  <div class="kpis" id="ov-kpis"></div>
  <div class="card chart" id="ov-chart"></div>
  <div class="tw"><table id="ov-ma"></table></div>
  <p class="note" id="ov-note"></p>
</section>

<section id="t-sd" hidden>
  <p class="note">Each study runs over the name's full history. Rows marked <b class="on">●</b> are true on the latest close. The verdict is the
  Test-an-Idea truth test: episodes spaced further apart than the horizon, up-rate against every day's up-rate, exact binomial p; an edge needs
  at least 10 episodes, 5 points of difference and p &lt; 0.10. Click a row to open it in Ask.</p>
  <div class="tw"><table id="sd-tbl"></table></div>
  <p class="note" id="sd-note"></p>
</section>

<section id="t-rs" hidden>
  <p class="note" id="rs-note">Every research feed that mentions this name, from the latest nightly and hourly runs.</p>
  <div class="feed" id="rs-out"></div>
</section>

<section id="t-ak" hidden>
  <div class="card">
    <textarea id="q" aria-label="Your question" placeholder="What happens when PLTR closes at a new all-time high on a Friday?"></textarea>
    <div class="row"><button id="ask">Ask</button><span id="ak-st" class="hist"></span></div>
    <div class="row" id="ak-ex"></div>
  </div>
  <div class="card" id="ak-spec" hidden>
    <div style="font-weight:600">I read your question as <span class="reader" id="ak-reader"></span></div>
    <div class="row"><label class="hist">Ticker <input id="ak-tk" style="width:130px;text-transform:uppercase"></label></div>
    <div id="ak-conds"></div>
    <div class="row"><button class="ghost" id="ak-add">+ Add condition</button></div>
    <div class="spec" style="margin-top:8px">
      <label>From<input id="ak-start" type="date"></label>
      <label>To (blank = today)<input id="ak-end" type="date"></label>
      <label>Horizons (sessions)<input id="ak-h"></label>
      <label>Merge runs within (sessions)<input id="ak-gap" type="number" min="1" max="252"></label>
    </div>
    <div class="notes" id="ak-notes"></div>
    <div class="row"><button class="ghost" id="ak-rerun">Run these conditions</button></div>
  </div>
  <div id="ak-out" hidden>
    <p class="lead" id="ak-lead"></p>
    <h2>Truth test</h2>
    <div class="tw"><table id="ak-truth"></table></div>
    <p class="note" id="ak-mt"></p>
    <div class="kpis" id="ak-kpis"></div>
    <div id="ak-thin" class="thin" hidden></div>
    <h2>Forward returns</h2>
    <div class="tw"><table id="ak-tbl"></table></div>
    <h2>Price, with each episode marked</h2>
    <div class="card chart" id="ak-chart"></div>
    <h2>Episodes</h2>
    <div class="tw"><table id="ak-eps"></table></div>
    <p class="note" id="ak-src"></p>
  </div>
</section>
</div>
"""

JS = r"""
(() => {
const $ = id => document.getElementById(id);
const pct = (v, d = 1) => { if(v == null || !Number.isFinite(+v)) return '—'; const r = Number((+v).toFixed(d)); return (r > 0 ? '+' : r < 0 ? '−' : '') + Math.abs(r).toFixed(d) + '%'; };
const cls = v => v == null ? 'na' : v > 0 ? 'p' : v < 0 ? 'n' : '';
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const fmtD = s => s ? new Date(s + 'T00:00:00Z').toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric', timeZone:'UTC'}) : '—';
const vdClass = v => v === 'Upside edge' ? 'up' : v === 'Downside edge' ? 'dn' : v === 'Too few episodes' ? 'few' : 'no';
const vd = t => t ? `<span class="vd ${vdClass(t.verdict)}" title="${t.n} episodes · up ${t.up == null ? '—' : Math.round(t.up)}% vs ${t.bup == null ? '—' : Math.round(t.bup)}% · p=${t.p}">${esc(t.verdict)}</span>` : '';
const KINDS = {ath:'New all-time high', atl:'New all-time low', new_high:'New N-day high', new_low:'New N-day low', ma_dist:'Distance from MA',
  ma_cross:'Crosses MA', move:'Move over N sessions', gap:'Gap at the open', day_range:'Close in day’s range', streak:'Streak of closes', weekday:'Weekday', month:'Month'};
const FIELDS = {ath:[], atl:[], new_high:['n'], new_low:['n'], ma_dist:['n','side','pct'], ma_cross:['n','side'], move:['n','side','pct'],
  gap:['side','pct'], day_range:['side','pct'], streak:['n','side'], weekday:['days'], month:['days']};
const SIDES = {ma_dist:['above','below'], ma_cross:['above','below'], move:['up','down'], gap:['up','down'], day_range:['top','bottom'], streak:['up','down']};
let TK = '', REPORT = null, RS_FOR = null, busy = false, lastAsk = null;

async function post(path, body){
  const r = await fetch(path, {method:'POST', headers:{'content-type':'application/json'}, credentials:'same-origin', body:JSON.stringify(body)});
  if(r.status === 401){ location.reload(); throw new Error('Please sign in.'); }
  const j = await r.json().catch(() => ({error:'The server sent back something unreadable.'}));
  return { ok: r.ok && !j.error, j };
}
function showErr(m){ $('err').textContent = m || ''; $('err').hidden = !m; }

// ---- tabs ----
function tab(name){
  document.querySelectorAll('.nr-tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === name));
  ['ov','sd','rs','ak'].forEach(t => $('t-' + t).hidden = t !== name);
  if(name === 'rs' && TK && RS_FOR !== TK) loadResearch();
  if(name === 'ov' && REPORT) drawPrice($('ov-chart'), REPORT.overview.chart, null);
  if(name === 'ak' && lastAsk) drawAskChart(lastAsk);
  try { history.replaceState(null, '', `?t=${encodeURIComponent(TK)}#${name}`); } catch(e){}
}
document.querySelectorAll('.nr-tabs button').forEach(b => b.onclick = () => tab(b.dataset.tab));

// ---- report (overview + studies) ----
async function openReport(tk){
  tk = (tk || '').trim().toUpperCase(); if(!tk || busy) return;
  TK = tk; $('tk').value = tk; $('ak-tk').value = tk; busy = true; showErr('');
  $('st').innerHTML = '<span class="spin"></span> pulling the full history and running the studies…';
  exampleQs();
  try {
    const { ok, j } = await post('/api/report', {ticker: tk});
    if(!ok){ showErr(j.error || 'The report failed.'); return; }
    REPORT = j; renderOverview(j); renderStudies(j);
    RS_FOR = null; if(!$('t-rs').hidden) loadResearch();
    try { history.replaceState(null, '', `?t=${encodeURIComponent(tk)}${location.hash || ''}`); } catch(e){}
  } catch(e){ showErr(e.message); }
  finally { busy = false; $('st').textContent = ''; }
}
function renderOverview(R){
  const o = R.overview, rt = o.ret;
  $('ov-lead').innerHTML = `<b>${esc(o.ticker)}</b> closed at <b>${o.close}</b> on ${fmtD(o.date)}. ` +
    (o.drawdown >= -0.01 ? `That is a <b>new all-time high</b>.` : `It is ${pct(Math.abs(o.drawdown)).replace('+', '')} below its all-time high of ${fmtD(o.ath_date)}.`) +
    ` It sits at ${Math.round(o.range52)}% of its 52-week range` + (o.streak.n >= 2 ? `, with ${o.streak.n} ${o.streak.side} closes in a row.` : '.');
  const k = (v, l, s) => `<div class="kpi"><b class="${cls(v)}">${pct(v)}</b><span>${esc(l)}</span>${s ? `<small>${esc(s)}</small>` : ''}</div>`;
  $('ov-kpis').innerHTML = k(rt['1d'], '1 day') + k(rt['5d'], '5 days') + k(rt['21d'], '1 month') + k(rt['63d'], '3 months') + k(rt.ytd, 'Year to date') + k(rt['1y'], '1 year') +
    `<div class="kpi"><b>${o.vol21 == null ? '—' : o.vol21.toFixed(0) + '%'}</b><span>Realized vol, 21 days</span><small>${o.vol_pctile == null ? '' : o.vol_pctile < 2 ? 'among the calmest 2% of its history' : o.vol_pctile > 98 ? 'among the most volatile 2% of its history' : 'higher than ' + Math.round(o.vol_pctile) + '% of its history'}</small></div>`;
  $('ov-ma').innerHTML = '<thead><tr><th>Moving average</th><th>Distance today</th><th>Percentile in its own history</th></tr></thead><tbody>' +
    ['21','50','200'].map(n => { const m = o.ma[n]; return `<tr><td>${n}-day</td><td class="${cls(m.dist)}">${pct(m.dist)}</td><td>${m.pctile == null ? '—' : Math.round(m.pctile) + 'th' + (m.pctile >= 95 ? ' · extreme high' : m.pctile <= 5 ? ' · extreme low' : '')}</td></tr>`; }).join('') + '</tbody>';
  $('ov-note').textContent = `Source: ${R.source}. History ${o.first} to ${o.date} (${o.sessions.toLocaleString()} sessions). Percentiles compare today's distance with every past day's. Research only.`;
  drawPrice($('ov-chart'), o.chart, null);
}
function renderStudies(R){
  const H = R.horizons;
  $('sd-tbl').innerHTML = `<thead><tr><th>Study</th><th>Today</th><th>Episodes</th>${H.map(h => `<th>${h} sessions<span>median · up · vs base</span></th>`).join('')}<th>Truth test, 21 sessions</th></tr></thead><tbody>` +
    R.studies.map((s, i) => s.error ? `<tr><td>${esc(s.label)}</td><td colspan="${H.length + 3}" class="na">${esc(s.error)}</td></tr>` :
      `<tr class="click" data-i="${i}"><td>${esc(s.label)}${s.today ? ' <small class="hist">(like today)</small>' : ''}</td><td>${s.on ? '<b class="on">●</b>' : ''}</td><td>${s.n.episodes}<small>last ${fmtD(s.last)}</small></td>` +
      H.map(h => { const e = s.ep[h], b = s.base[h]; return e && e.n ? `<td><span class="${cls(e.med)}">${pct(e.med)}</span><small>${Math.round(e.up)}% up vs ${Math.round(b.up)}%</small></td>` : '<td class="na">—</td>'; }).join('') +
      `<td>${vd(s.truth[21])}</td></tr>`).join('') + '</tbody>';
  $('sd-tbl').querySelectorAll('tr.click').forEach(tr => tr.onclick = () => {
    const s = REPORT.studies[+tr.dataset.i];
    tab('ak'); $('q').value = ''; runSpec({ticker: TK, conditions: s.conditions, horizons: [5, 10, 21, 42, 63]}, 'study');
  });
  const on = R.studies.filter(s => s.on && !s.error).length;
  $('sd-note').textContent = `${on} of ${R.studies.length} studies are true on the latest close. Episode medians use each episode's first day; verdicts use the truth test's own spacing, so counts differ.`;
}

// ---- our research (client-side, straight from the feeds) ----
const g = (o, p) => p.split('.').reduce((a, k) => a == null ? a : a[k], o);
const n0 = v => v == null || v === '' ? '—' : (typeof v === 'number' ? (Math.round(v * 100) / 100) : v);
const FEEDS = [
  {file:'testing15.json', page:'testing.html', name:'Testing 15 · picks', rows:j => j.picks, key:'sym', line:r => `${n0(r.dir)} · win ${n0(r.win)}% vs base ${n0(r.base)}% (edge ${n0(r.edge)}) · median ${n0(r.med)}% · n=${n0(r.n)} · ${n0(r.dur)} · ${(r.buckets || []).join(', ')}`},
  {file:'testing15.json', page:'testing.html', name:'Testing 15 · candidates', rows:j => j.cands, key:'sym', line:r => `${n0(r.dir)} · win ${n0(r.win)}% vs base ${n0(r.base)}% (edge ${n0(r.edge)}) · median ${n0(r.med)}% · n=${n0(r.n)} · ${n0(r.dur)}`},
  {file:'best_trades.json', page:'best_trades.html', name:'Best Trades', rows:j => j.board, key:'tk', line:r => `${n0(g(r,'idea.dir'))} · win ${n0(g(r,'idea.win'))}% · edge ${n0(g(r,'idea.edge'))} · n=${n0(g(r,'idea.n'))} · best structure ${n0(g(r,'best.name'))} (POP ${n0(g(r,'best.pop'))}%, EV ${n0(g(r,'best.ev_pct'))}%) · exp ${n0(r.exp)}`},
  {file:'dt_ideas.json', page:'daily_testing.html', name:'Daily Testing', rows:j => j.ideas, key:'t', line:r => `${n0(r.dir)} · ${n0(r.lead)} · win ${n0(r.favw)}% · median ${n0(r.favm)}% · n=${n0(r.n)} · ${n0(r.dur)} · edge ${n0(r.edge)}`},
  {file:'dt_ideas_commodities.json', page:'daily_testing_commodities.html', name:'Daily Testing · Commodities', rows:j => j.ideas, key:'t', line:r => `${n0(r.dir)} · ${n0(r.lead)} · win ${n0(r.favw)}% · median ${n0(r.favm)}% · n=${n0(r.n)} · ${n0(r.dur)}`},
  {file:'dt_ideas_weekly.json', page:'weekly_testing.html', name:'Weekly Ideas', rows:j => j.ideas, key:'t', line:r => `${n0(r.dir)} · ${n0(r.lead)} · win ${n0(r.favw)}% · median ${n0(r.favm)}% · n=${n0(r.n)} · ${n0(r.dur)} · edge ${n0(r.edge)}`},
  {file:'dt_ideas_weekly_spreads.json', page:'weekly_spreads.html', name:'Weekly Spreads', rows:j => [...(j.commodities || []), ...(j.ratios || [])], key:'t', line:r => `${n0(r.dir)} · ${n0(r.lead)} · win ${n0(r.favw)}% · median ${n0(r.favm)}% · n=${n0(r.n)} · ${n0(r.struct)}`},
  {file:'ensemble25.json', page:'ensemble25.html', name:'Ensemble 25', rows:j => j, key:'inst', line:r => `#${n0(r.rank)} · ${n0(r.trade)} · ${n0(r.signal)} · win ${n0(r.fav_w)}% vs base ${n0(r.base)}% (edge ${n0(r.edge)}) · median ${n0(r.fav_m)}% · n=${n0(r.n)}`},
  {file:'storm50.json', page:'storm50.html', name:'STORM 50', rows:j => j, key:'inst', line:r => `#${n0(r.rank)} · ${n0(r.trade)} · ${n0(r.signal)} · win ${n0(r.fav_w)}% · median ${n0(r.fav_m)}% · n=${n0(r.n)} · ${n0(r.verdict)} (score ${n0(r.score)})`},
  {file:'stretch_lab.json', page:'stretch_lab.html', name:'MA Stretch Lab · board', rows:j => j.board, key:'t', line:r => `${n0(r.group)} · from MA 5/21/65/200: ${[5,21,65,200].map(k => pct(g(r, 'dist.' + k))).join(' / ')} · ${n0(r.n_trig)} leg(s) at an extreme: ${(r.trig || []).map(t => `${t.leg}d ${t.side}${t.fresh ? ' (fresh)' : ''}`).join(', ')}`},
  {file:'stretch_lab.json', page:'stretch_lab.html', name:'MA Stretch Lab · shadow trade', rows:j => j.trades, key:'t', line:r => `${n0(r.dir)} · ${n0(r.verdict)} · ${n0(r.leg)}d ${n0(r.side)} · win ${n0(r.win)}% vs base ${n0(r.base)}% · median ${n0(r.med)}% · ${n0(r.h)} sessions`},
  {file:'ratio_regime.json', page:'ratio_regime.html', name:'Fade vs Momentum', rows:j => j.rows, key:'pair', line:r => `${n0(r.state)} (z ${n0(r.zc)}) · ${n0(g(r,'verdict.call'))} · edge ${n0(g(r,'verdict.edge_pts'))} pts · n=${n0(g(r,'verdict.n'))} · window ${n0(g(r,'verdict.regime_window'))}`},
  {file:'ratio_regime.json', page:'ratio_regime.html', name:'Fade vs Momentum · candidates', rows:j => j.candidates, key:'pair', line:r => `${n0(r.call)} · long ${n0(r.long)} / short ${n0(r.short)} · win ${n0(r.win)}% vs base ${n0(r.base)}% · n=${n0(r.n)}${r.admissible === false ? ' · not admissible' : ''}`},
  {file:'ratio_regime.json', page:'ratio_regime.html', name:'Fade vs Momentum · filtered out', rows:j => j.filtered, key:'pair', line:r => `${n0(r.why)}`},
  {file:'regime_protocol.json', page:'regime_protocol.html', name:'Regime Protocol', rows:j => (j.themes || []).flatMap(t => (t.rows || []).map(r => Object.assign({_theme: t.short || t.name}, r))), key:'t', line:r => `${n0(r._theme)} · ${n0(r.setup)} · win ${n0(r.win)}% vs base ${n0(r.base)}% (edge ${n0(r.edge)}) · median ${n0(r.med)}% · regime n=${n0(g(r,'reg.n'))} · all n=${n0(g(r,'all.n'))}${r.thin ? ' · thin' : ''}`},
  {file:'gap_regime.json', page:'gap_regime.html', name:'Gap-Open Regime', rows:j => Object.values(j.groups || {}).flatMap(G => (G.names || []).map(r => Object.assign({_g: G.label}, r))), key:'tk', line:r => `${n0(r._g)} · gap ${pct(r.gap)} · win ${n0(r.win_abs)}% · median ${n0(r.med_abs)}% · n=${n0(r.n)}`},
  {file:'reversal_band.json', page:'reversal_band.html', name:'Reversal Band', rows:j => Object.values(j.groups || {}).flatMap(G => (G.names || []).map(r => Object.assign({_g: G.regime_lbl}, r))), key:'tk', line:r => `${n0(r._g)} · n=${n0(r.n)} · up ${n0(r.win_up)}% · median ${n0(r.med)}%`},
  {file:'semi_top5.json', page:'semi_top5.html', name:'Top-5 Days · Semis & Memory', rows:j => j.stocks, key:'tk', line:r => `21 sessions after a top-5 day: win ${n0(r.cur_w21)}% vs base ${n0(r.cur_bw21)}% · median ${n0(r.cur_m21)}% · n=${n0(r.cur_n)}`},
  {file:'cand_rangeclose.json', page:'range_close.html', name:'Range-Close Reversals', rows:j => j, key:'inst', line:r => `${n0(r.trade)} · ${n0(r.signal)} · 21d win ${n0(r.w21)}% · median ${n0(r.m21)}% · n=${n0(r.n)}${r.fresh ? ' · fresh' : ''}`},
  {file:'cand_outrev.json', page:'outside_reversal.html', name:'Outside Reversals', rows:j => j, key:'inst', line:r => `${n0(r.trade)} · ${n0(r.signal)} · 5d win ${n0(r.w5)}% · 21d win ${n0(r.w21)}% · median ${n0(r.m21)}% · n=${n0(r.n)}`},
];
const fileCache = {};
async function loadResearch(){
  const tk = TK; RS_FOR = tk;
  const out = $('rs-out'); out.innerHTML = '<span class="spin"></span> reading the research feeds…';
  const files = [...new Set(FEEDS.map(f => f.file))];
  await Promise.all(files.map(async f => { if(fileCache[f] !== undefined) return;
    try { const r = await fetch('/data/' + f, {cache:'no-cache'}); fileCache[f] = r.ok ? await r.json() : null; } catch(e){ fileCache[f] = null; } }));
  if(RS_FOR !== tk) return;
  const exact = [], legs = [], missing = [];
  for(const F of FEEDS){
    const j = fileCache[F.file]; if(!j){ missing.push(F.file); continue; }
    let rows; try { rows = F.rows(j) || []; } catch(e){ rows = []; }
    for(const r of rows){
      const k = String(r[F.key] || '').toUpperCase(); if(!k) continue;
      let line; try { line = F.line(r); } catch(e){ line = '(could not read this record)'; }
      if(k === tk) exact.push([F, k, line]);
      else if(k.includes('/') && k.split('/').includes(tk)) legs.push([F, k, line]);
    }
  }
  const group = arr => { const by = new Map(); arr.forEach(x => { const id = x[0].name; if(!by.has(id)) by.set(id, []); by.get(id).push(x); });
    return [...by.values()].map(xs => `<h3>${esc(xs[0][0].name)}<a href="${xs[0][0].page}">open page</a></h3>` + xs.map(([F, k, l]) => `<div class="ln"><b>${esc(k)}</b>${esc(l)}</div>`).join('')).join(''); };
  out.innerHTML = (exact.length ? group(exact) : `<p class="hist">No research feed mentions ${esc(tk)} on its own today.</p>`) +
    (legs.length ? `<h2>Ratios with ${esc(tk)} as a leg</h2>` + group(legs) : '') +
    `<p class="note">Also: <a href="ma_stretch.html?t=${encodeURIComponent(tk)}">MA Stretch history for ${esc(tk)}</a>.` +
    (missing.length ? ` Could not read: ${missing.map(esc).join(', ')}.` : '') + '</p>';
}

// ---- ask ----
function exampleQs(){
  const t = TK || 'PLTR', box = $('ak-ex'); box.replaceChildren();
  [`What happens when ${t} closes at a new all-time high on a Friday?`, `${t} down 4 days in a row`, `${t} 10% above its 50-day MA since 2020`,
   `${t} falls 8% in 5 days`, `${t} new 52-week low`].forEach(q => { const b = document.createElement('button'); b.className = 'ex'; b.textContent = q;
     b.onclick = () => { $('q').value = q; ask(); }; box.append(b); });
}
async function ask(){ const q = $('q').value.trim(); if(q) return run({q, ticker: TK || null}); }
function runSpec(spec, reader){ return run({spec}, reader); }
async function run(body, readerHint){
  if(busy) return; busy = true; $('ask').disabled = $('ak-rerun').disabled = true;
  $('ak-st').innerHTML = '<span class="spin"></span> reading the question and running it…'; showErr('');
  try {
    const { ok, j } = await post('/api/ask', body);
    if(j.parsed || j.spec) fillSpec(j.parsed || j.spec, j.reader || readerHint);
    if(!ok){ showErr(j.error || 'The question failed.'); $('ak-out').hidden = true; return; }
    fillSpec(j.spec, j.reader || readerHint); renderAsk(j);
  } catch(e){ showErr(e.message); }
  finally { busy = false; $('ask').disabled = $('ak-rerun').disabled = false; $('ak-st').textContent = ''; }
}
function condRow(c){
  const row = document.createElement('div'); row.className = 'cond';
  const sel = document.createElement('select'); Object.entries(KINDS).forEach(([k, l]) => sel.append(new Option(l, k))); sel.value = c.kind || 'ath';
  row.append(sel);
  const draw = () => {
    [...row.querySelectorAll('[data-f]')].forEach(x => x.remove());
    const kind = sel.value, f = FIELDS[kind], rm = row.querySelector('.rm');
    const add = el => row.insertBefore(el, rm);
    if(f.includes('n')){ const i = document.createElement('input'); i.type = 'number'; i.dataset.f = 'n'; i.placeholder = kind.startsWith('ma') ? 'MA days' : 'sessions'; i.value = c.n ?? (kind.startsWith('ma') ? 200 : kind === 'streak' ? 3 : kind === 'move' ? 1 : 252); i.title = 'sessions'; add(i); }
    if(f.includes('side')){ const s = document.createElement('select'); s.dataset.f = 'side'; SIDES[kind].forEach(v => s.append(new Option(v, v))); s.value = SIDES[kind].includes(c.side) ? c.side : SIDES[kind][0]; add(s); }
    if(f.includes('pct')){ const i = document.createElement('input'); i.type = 'number'; i.step = '0.1'; i.dataset.f = 'pct'; i.placeholder = '%'; i.value = c.pct ?? (kind === 'day_range' ? 25 : 5); i.title = '%'; add(i); }
    if(f.includes('days')){ const i = document.createElement('input'); i.dataset.f = 'days'; i.style.width = '120px'; i.placeholder = kind === 'weekday' ? '1=Mon … 5=Fri' : '1-12'; i.value = (c.days || []).join(','); add(i); }
  };
  const rm = document.createElement('button'); rm.className = 'rm'; rm.textContent = '×'; rm.title = 'Remove'; rm.onclick = () => row.remove(); row.append(rm);
  sel.onchange = () => { c = {kind: sel.value}; draw(); }; draw();
  return row;
}
function fillSpec(s, reader){
  $('ak-spec').hidden = false;
  $('ak-tk').value = s.ticker || TK || '';
  const box = $('ak-conds'); box.replaceChildren(); (s.conditions || []).forEach(c => box.append(condRow(c)));
  $('ak-start').value = s.start || ''; $('ak-end').value = s.end || '';
  $('ak-h').value = (s.horizons && s.horizons.length ? s.horizons : [5, 10, 21, 42, 63]).join(', '); $('ak-gap').value = s.gap || 10;
  $('ak-h').dataset.featured = s.featured || '';
  $('ak-reader').textContent = reader === 'claude' ? '(read by Claude)' : reader === 'rules' ? '(read by the built-in rules; Claude is not switched on yet)' : reader === 'study' ? '(from the Studies tab)' : '';
  $('ak-notes').textContent = (s.notes || []).join(' ');
}
function specFromFields(){
  const conditions = [...$('ak-conds').querySelectorAll('.cond')].map(row => { const o = {kind: row.querySelector('select').value};
    row.querySelectorAll('[data-f]').forEach(el => { const f = el.dataset.f; o[f] = f === 'days' ? el.value.split(/[^0-9]+/).filter(Boolean).map(Number) : f === 'side' ? el.value : Number(el.value); });
    return o; });
  return { ticker: $('ak-tk').value.trim(), conditions, start: $('ak-start').value || null, end: $('ak-end').value || null, gap: Number($('ak-gap').value),
           horizons: $('ak-h').value.split(/[^0-9]+/).filter(Boolean).map(Number), featured: Number($('ak-h').dataset.featured) || null };
}
$('ak-add').onclick = () => $('ak-conds').append(condRow({kind: 'ma_dist'}));
$('ak-rerun').onclick = () => runSpec(specFromFields(), 'edited');
$('ask').onclick = ask;
$('q').addEventListener('keydown', e => { if(e.key === 'Enter' && (e.ctrlKey || e.metaKey)) ask(); });

function renderAsk(R){
  const s = R.spec, H = s.horizons, feat = s.featured || (H.includes(21) ? 21 : H[Math.floor(H.length / 2)]);
  const win = `${fmtD(R.history.window_first)} – ${fmtD(R.history.window_last)}`;
  const e = R.cols.episodes[feat], b = R.cols.baseline[feat], t = R.truth[feat];
  $('ak-lead').innerHTML = `<b>${esc(R.desc)}</b>, ${win}: <b>${R.n.episodes}</b> episode${R.n.episodes === 1 ? '' : 's'} (${R.n.signal_days} signal days of ${R.n.sessions}). ` +
    (e && e.n ? `Over ${feat} sessions the median ${s.ticker.includes('/') ? 'relative ' : ''}return after an episode began was <b class="${cls(e.med)}">${pct(e.med)}</b> (${Math.round(e.up)}% up) against ${pct(b.med)} (${Math.round(b.up)}% up) on all days. The truth test calls it ${vd(t)}.`
              : `None has a completed ${feat}-session window yet.`);
  $('ak-truth').innerHTML = `<thead><tr><th>Horizon</th><th>Verdict</th><th>Episodes</th><th>Up after the event</th><th>Up on all days</th><th>Difference</th><th>p (binomial)</th><th>Median vs all days</th></tr></thead><tbody>` +
    H.map(h => { const x = R.truth[h]; return `<tr class="${h === feat ? 'feat' : ''}"><td>${h} sessions</td><td>${vd(x)}</td><td>${x.n}</td><td>${x.up == null ? '—' : Math.round(x.up) + '%'}</td><td>${x.bup == null ? '—' : Math.round(x.bup) + '%'}</td><td class="${cls(x.diff)}">${x.diff == null ? '—' : (x.diff > 0 ? '+' : '') + x.diff.toFixed(1) + ' pts'}</td><td>${x.p}</td><td>${pct(x.med)} vs ${pct(x.bmed)}</td></tr>`; }).join('') + '</tbody>';
  const pass = H.filter(h => /edge$/.test(R.truth[h].verdict) && !/No edge/.test(R.truth[h].verdict));
  $('ak-mt').innerHTML = `${H.length} horizons were tested. ` + (pass.length ? `<b>${pass.length} passed</b> (${pass.map(h => h + 'd').join(', ')}). With ${H.length} tries at p &lt; 0.10, at least one pass happens by chance alone about ${Math.round((1 - Math.pow(0.9, H.length)) * 100)}% of the time if the horizons were independent (they overlap, so somewhat less), so one isolated pass is a lead to re-test, not an edge.` : 'None passed.');
  $('ak-kpis').innerHTML = [[R.now.on ? `ON · ${R.now.run_days} day${R.now.run_days === 1 ? '' : 's'}` : 'off', `Signal on ${fmtD(R.now.date)}`], [String(R.n.episodes), 'Episodes in window'], [String(R.n.episodes_full), `Episodes since ${R.history.first.slice(0, 4)}`]]
    .map(([v, l]) => `<div class="kpi"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join('');
  $('ak-thin').hidden = !R.thin;
  if(R.thin) $('ak-thin').innerHTML = `<b>Thin sample.</b> ${R.n.episodes} episode${R.n.episodes === 1 ? '' : 's'} is too few for a base rate; read this as what happened, not what will.`;
  const cols = [['episodes', 'Episodes', 'from each episode’s first day'], ['signal_days', 'Every signal day', 'overlapping'], ['baseline', 'Baseline', 'all days in window'], ['full_history', 'Full history', 'episodes since ' + R.history.first.slice(0, 4)]];
  const cell = st => st && st.n ? `<span class="${cls(st.med)}">${pct(st.med)}</span><small>${Math.round(st.up)}% up · n=${st.n}</small>` : '<span class="na">—</span>';
  $('ak-tbl').innerHTML = `<thead><tr><th>Horizon</th>${cols.map(([, n, sub]) => `<th>${n}<span>${sub}</span></th>`).join('')}</tr></thead><tbody>` +
    H.map(h => `<tr class="${h === feat ? 'feat' : ''}"><td>${h} sessions</td>${cols.map(([k]) => `<td>${cell(R.cols[k][h])}</td>`).join('')}</tr>`).join('') + '</tbody>';
  $('ak-eps').innerHTML = `<thead><tr><th>Start</th><th>End</th><th>Signal days</th><th>Close</th>${H.map(h => `<th>${h}d</th>`).join('')}</tr></thead><tbody>` +
    (R.episodes.length ? R.episodes.slice().reverse().map(x => `<tr><td>${fmtD(x.start)}</td><td>${fmtD(x.end)}</td><td>${x.days}</td><td>${x.close}</td>${H.map(h => `<td class="${cls(x.fwd[h])}">${pct(x.fwd[h])}</td>`).join('')}</tr>`).join('')
      : `<tr><td colspan="${4 + H.length}" class="na">No episodes in this window.</td></tr>`) + '</tbody>';
  $('ak-src').textContent = `Source: ${R.source}. History ${R.history.first} to ${R.history.last}. Conditions combine with AND. Episodes merge signal days within ${s.gap} sessions; the truth test spaces them further apart than each horizon. The last bar can be intraday while the market is open. Research only; not a trade signal.`;
  $('ak-out').hidden = false; lastAsk = R; drawAskChart(R);
}
function drawAskChart(R){ drawPrice($('ak-chart'), {d: R.chart.d, c: R.chart.v}, R.marks); }

// ---- price chart (log scale when the range is wide) ----
function drawPrice(box, ch, marks){
  box.replaceChildren(); if(!ch || !ch.d.length || box.offsetParent === null || box.clientWidth < 80) return;   // hidden / not laid out yet: the ResizeObserver redraws
  const d = ch.d, W = Math.max(320, box.clientWidth - 32), Hh = 240, ml = 52, mr = 10, mt = 10, mb = 24;
  const all = [...ch.c, ...(ch.ma50 || []), ...(ch.ma200 || [])].filter(v => v != null && v > 0);
  let lo = Math.min(...all), hi = Math.max(...all); const logy = hi / lo > 4; const f = v => logy ? Math.log(v) : v;
  const pad = (f(hi) - f(lo)) * .05 || 1, flo = f(lo) - pad, fhi = f(hi) + pad;
  const t0 = Date.parse(d[0]), t1 = Date.parse(d[d.length - 1]) || t0 + 1;
  const X = t => ml + (Date.parse(t) - t0) / Math.max(1, t1 - t0) * (W - ml - mr), Y = v => mt + (fhi - f(v)) / (fhi - flo) * (Hh - mt - mb);
  let g = '';
  const ticks = []; { const a = logy ? Math.exp(flo) : flo, b = logy ? Math.exp(fhi) : fhi, r = (b - a) / 5, p = Math.pow(10, Math.floor(Math.log10(r))), st = [1, 2, 5, 10].map(m => m * p).find(m => m >= r);
    for(let v = Math.ceil(a / st) * st; v <= b; v += st) ticks.push(v); }
  if(logy){ ticks.length = 0; for(let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) [1, 2, 5].forEach(m => { const v = m * Math.pow(10, e); if(f(v) >= flo && f(v) <= fhi) ticks.push(v); }); }
  ticks.forEach(v => { g += `<line x1="${ml}" x2="${W - mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="#E2E8EC"/><text x="${ml - 6}" y="${Y(v) + 4}" text-anchor="end" font-size="11" fill="#5F6E78">${+v.toPrecision(4)}</text>`; });
  const y0 = new Date(t0).getUTCFullYear(), y1 = new Date(t1).getUTCFullYear(), span = (t1 - t0) / 31536e6;
  if(span > 1.5){ const ys = Math.max(1, Math.ceil((y1 - y0 + 1) / Math.max(2, Math.floor(W / 90)))); for(let y = y0 + 1; y <= y1; y += ys){ const xx = X(`${y}-01-01`); if(xx > ml + 10) g += `<text x="${xx}" y="${Hh - 6}" text-anchor="middle" font-size="11" fill="#5F6E78">${y}</text>`; } }
  else { for(let k = 0; k < 6; k++){ const i = Math.floor(k * (d.length - 1) / 5); g += `<text x="${X(d[i])}" y="${Hh - 6}" text-anchor="middle" font-size="11" fill="#5F6E78">${fmtD(d[i]).replace(/, \d{4}/, '')}</text>`; } }
  const line = (arr, col, w, dash) => { let p = '', pen = false; arr.forEach((v, i) => { if(v == null || !(v > 0)){ pen = false; return; } p += (pen ? 'L' : 'M') + X(d[i]).toFixed(1) + ',' + Y(v).toFixed(1); pen = true; });
    return `<path d="${p}" fill="none" stroke="${col}" stroke-width="${w}" ${dash ? 'stroke-dasharray="4 3"' : ''} stroke-linejoin="round"/>`; };
  if(ch.ma200) g += line(ch.ma200, '#B4442F', 1.2, true);
  if(ch.ma50) g += line(ch.ma50, '#E8A838', 1.2, true);
  g += line(ch.c, '#1B7A6E', 1.6);
  if(ch.ma50) g += `<text x="${W - mr}" y="${mt + 10}" text-anchor="end" font-size="11" fill="#5F6E78">— price  · · 50-day  · · 200-day${logy ? '  (log scale)' : ''}</text>`;
  else if(logy) g += `<text x="${W - mr}" y="${mt + 10}" text-anchor="end" font-size="11" fill="#5F6E78">log scale</text>`;
  const idx = new Map(d.map((x, i) => [x, i]));
  (marks || []).forEach(m => { let i = idx.get(m); if(i == null){ i = d.findIndex(x => x >= m); if(i < 0) return; } g += `<circle cx="${X(d[i])}" cy="${Y(ch.c[i])}" r="3.5" fill="#B4442F" stroke="#fff" stroke-width="1.2"><title>${m}</title></circle>`; });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${Hh}" role="img" aria-label="Price chart">${g}<line class="rl" y1="${mt}" y2="${Hh - mb}" stroke="#14212B" stroke-opacity=".25" visibility="hidden"/></svg>`;
  const tip = document.createElement('div'); tip.className = 'tip'; tip.hidden = true; box.append(tip);
  const svg = box.querySelector('svg'), rule = svg.querySelector('.rl');
  svg.addEventListener('pointermove', ev => { const r = svg.getBoundingClientRect(), px = (ev.clientX - r.left) / r.width * W; if(px < ml) return;
    const t = t0 + (px - ml) / (W - ml - mr) * (t1 - t0); let i = d.findIndex(z => Date.parse(z) >= t); if(i < 0) i = d.length - 1;
    rule.setAttribute('x1', X(d[i])); rule.setAttribute('x2', X(d[i])); rule.setAttribute('visibility', 'visible');
    tip.textContent = `${fmtD(d[i])} · ${ch.c[i]}`; tip.hidden = false;
    tip.style.left = Math.min(r.width - tip.offsetWidth + 16, Math.max(16, X(d[i]) / W * r.width + 16 - tip.offsetWidth / 2)) + 'px'; tip.style.top = '8px'; });
  svg.addEventListener('pointerleave', () => { tip.hidden = true; rule.setAttribute('visibility', 'hidden'); });
}
// redraw whenever a chart's box changes width (window resize, tab shown, a pane that was hidden while drawing)
let rz; const ro = new ResizeObserver(() => { clearTimeout(rz); rz = setTimeout(() => { if(REPORT && !$('t-ov').hidden) drawPrice($('ov-chart'), REPORT.overview.chart, null); if(lastAsk && !$('t-ak').hidden) drawAskChart(lastAsk); }, 120); });
ro.observe($('ov-chart')); ro.observe($('ak-chart'));

// ---- start ----
$('load').onclick = () => openReport($('tk').value);
$('tk').addEventListener('keydown', e => { if(e.key === 'Enter') openReport($('tk').value); });
const qs = new URLSearchParams(location.search), first = (qs.get('t') || 'SPY').toUpperCase(), h = (location.hash || '').slice(1);
exampleQs(); openReport(first).then(() => { if(['sd','rs','ak'].includes(h)) tab(h); });
})();
"""


def build():
    now = pd.Timestamp.now()
    html = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Name Report</title><style>{QL.PAGE_CSS}</style><style>{QL.CSS}</style><style>{CSS}</style></head><body>'
            + _build_research_nav_html("TESTING", "📑 Name Report")
            + _aq_chrome_header("Name Report", "One name: where it sits, how its setups have played out, what our research says - and ask anything")
            + '<div class="wrap"><h1>Name Report</h1>'
            '<p class="intro">Type a ticker or a ratio (A/B). The report pulls the full adjusted history, shows where the name sits today, grades the '
            'standard event studies with the truth test, collects every research feed that mentions it, and answers any condition question in Ask.</p>'
            + BODY + f"<script>{JS}</script></div>"
            + _aq_chrome_footer(f"Built {now:%b %d, %Y}")
            + "</body></html>")
    out = WEB / "name_report.html"
    out.write_text(html, encoding="utf-8")
    print(f"Saved: {out}")


if __name__ == "__main__":
    build()
