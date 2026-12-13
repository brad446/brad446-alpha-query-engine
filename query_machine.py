"""query_machine.py - the QUERY MACHINE (Brad 2026-10-14): ask any price-condition question in plain English, get the answer graded by the
truth test, see it in every regime window and as spaghetti paths, then turn it into a TRADING BRIEF and send it to the desk.

    python query_machine.py   -> web/query_machine.html  (research nav: top-level QUERY MACHINE tab)

Engine: web/_worker.js  POST /api/ask  (qcRun: conditions with an optional `lag` = judged on the previous session, the truth test per
horizon, `regimes` = the same test in Brad's windows, `paths` = every episode's forward path).  Claude reads the question for signed-in
desk/firm sessions; anyone else gets the built-in rules reader. Nothing is stored by asking.
Brief: built in the browser from the result - best horizon, direction, expected returns, stop / target from the episodes' paths,
house Kelly / Brier / Blend, regime check, trade ideas by instrument type. "Send to desk" -> POST /api/brief (desk sessions ONLY, D1
qm_briefs) -> qm_ingest.py on the trading machine stages it on the AQI terminal. Nothing is ever placed without Brad.
"""
from pathlib import Path
import pandas as pd
from export_dashboard import _build_research_nav_html, _aq_chrome_header, _aq_chrome_footer
import query_lab as QL

WEB = Path(__file__).parent / "web"

CSS = r"""
.qm{--acc:#1B7A6E;--line:#E2E8EC;--mut:#5F6E78;--ink:#14212B;--up:#0F6B5F;--dn:#9C2F23;--gold:#B7791F}
.qm .askbar{display:flex;gap:8px;align-items:stretch;margin:6px 0 8px}
.qm .askbar textarea{flex:1;font:inherit;font-size:15px;line-height:1.45;padding:10px 12px;border:1px solid var(--line);border-radius:10px;min-height:54px;resize:vertical;background:#fff}
.qm .askbar button{font-size:15px;padding:0 22px}
.qm button{font:inherit;font-weight:700;border:0;border-radius:8px;padding:7px 14px;background:var(--acc);color:#fff;cursor:pointer}
.qm button.sec{background:#EEF3F5;color:var(--ink)} .qm button:disabled{opacity:.5;cursor:default}
.qm button:focus-visible,.qm textarea:focus-visible,.qm input:focus-visible,.qm select:focus-visible{outline:2px solid var(--acc);outline-offset:1px}
.qm .ex{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 10px}
.qm .ex span{font-size:12px;background:#fff;border:1px solid var(--line);border-radius:999px;padding:3px 10px;cursor:pointer;color:#33454D}
.qm .ex span:hover{border-color:var(--acc);color:var(--acc)}
.qm .panel{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:12px 0}
.qm .panel h2{font-size:15px;margin:0 0 8px;letter-spacing:-.01em}
.qm .lbl{font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;color:var(--mut)}
.qm .cond{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0}
.qm .cond select,.qm .cond input,.qm .row input{font:inherit;font-size:13px;padding:4px 7px;border:1px solid var(--line);border-radius:7px;background:#fff}
.qm .cond input[type=number]{width:74px!important;flex:0 0 auto} .qm .cond select{width:auto!important;flex:0 0 auto} .qm .cond button{flex:0 0 auto} .qm .cond label{font-size:12.5px;color:#33454D;display:flex;gap:4px;align-items:center}
.qm .cond button{padding:3px 9px;background:#EEF3F5;color:var(--ink)}
.qm .row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-top:8px}
.qm .row label{font-size:12.5px;color:#33454D;display:flex;gap:6px;align-items:center}
.qm .desc{font-size:16px;font-weight:700;margin:2px 0 6px;text-wrap:balance}
.qm .meta{font-size:12px;color:var(--mut);line-height:1.6}
.qm .chip{display:inline-block;padding:2px 9px;border-radius:999px;font-weight:700;font-size:11.5px;white-space:nowrap}
.qm .chip.up{background:#DDF1EE;color:var(--up)} .qm .chip.dn{background:#F8E4E1;color:var(--dn)} .qm .chip.no{background:#EEF1F3;color:var(--mut)}
.qm .chip.few{background:#FFF4E0;color:#8A6400} .qm .chip.live{background:#FFF1D6;color:#8A5A00}
.qm .chip.lean{background:#fff;border:1.5px dashed currentColor}
.qm .tw{overflow-x:auto}
.qm table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}
.qm th{font-size:10.5px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);text-align:right;padding:6px 9px;border-bottom:1px solid var(--line);white-space:nowrap}
.qm th:first-child,.qm td:first-child{text-align:left}
.qm td{padding:6px 9px;border-bottom:1px solid #F1F4F6;text-align:right;vertical-align:top}
.qm td .s{display:block;font-size:11px;color:var(--mut);font-weight:500}
.qm .pos{color:var(--up)} .qm .neg{color:var(--dn)}
.qm tr.rw{cursor:pointer} .qm tr.rw:hover td{background:#F2F8F7} .qm tr.rw.on td{background:#E6F3F1}
.qm .ctl{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:4px 0 8px}
.qm .ctl button{padding:4px 11px;font-size:12px;background:#fff;color:var(--mut);border:1px solid var(--line)}
.qm .ctl button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
.qm .chart{width:100%;height:min(560px,62vh)}
.qm .note{font-size:11.5px;color:var(--mut);margin-top:6px;line-height:1.5}
.qm .err{background:#F8E4E1;color:var(--dn);border-radius:10px;padding:10px 14px;margin:10px 0}
.qm .ans{font-size:14px;margin:9px 0;line-height:1.55;max-width:100ch} .qm .ans.pass{border-left:4px solid var(--up);padding-left:11px} .qm .ans.fail{border-left:4px solid var(--dn);padding-left:11px}
.qm .ans.live{background:#FFF1D6;border-radius:8px;padding:7px 11px} .qm .ans .s{color:var(--mut);font-size:12px}
.qm button.fw{padding:1px 8px;font-size:11px;margin-left:8px;background:#EEF3F5;color:var(--ink);font-weight:700}
.qm .focus{background:#E6F3F1;border:1px solid #BFE0DA;border-radius:10px;padding:9px 13px;margin:8px 0;font-size:13px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.qm .warn{background:#FFF4E0;color:#7A5200;border-radius:10px;padding:9px 13px;margin:8px 0;font-size:13px}
.qm .busy{color:var(--mut);font-size:13px;padding:10px 2px}
/* brief */
.qm .brief{border:2px solid var(--ink);border-radius:14px;padding:18px 20px;background:#fff;margin:16px 0}
.qm .brief .bh{display:flex;flex-wrap:wrap;align-items:baseline;gap:10px;border-bottom:1px solid var(--line);padding-bottom:10px;margin-bottom:12px}
.qm .brief .bh h2{font-size:22px;margin:0;letter-spacing:-.02em}
.qm .brief .bh .dir{font-size:13px;font-weight:800;padding:3px 10px;border-radius:6px}
.qm .brief .dir.long{background:#DDF1EE;color:var(--up)} .qm .brief .dir.short{background:#F8E4E1;color:var(--dn)} .qm .brief .dir.none{background:#EEF1F3;color:var(--mut)}
.qm .kp{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:10px 0}
.qm .kp div{background:#F7FAFA;border:1px solid var(--line);border-radius:10px;padding:9px 12px}
.qm .kp b{display:block;font-size:19px;letter-spacing:-.01em} .qm .kp span{font-size:11px;color:var(--mut)}
.qm .ideas li{margin:6px 0;font-size:13.5px;line-height:1.5}
.qm .bact{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.qm .sent{font-size:13px;margin-top:8px}
.qm .printonly{display:none}
.qm .rpt-head{border-bottom:2px solid var(--ink);padding-bottom:8px;margin-bottom:10px}
.qm .rpt-head h1{font-size:20px;margin:0 0 4px;letter-spacing:-.01em} .qm .rpt-head .q{font-size:14px;margin:4px 0} .qm .rpt-head .m{font-size:11.5px;color:var(--mut);line-height:1.5}
.qm .rpt-foot{font-size:10.5px;color:var(--mut);border-top:1px solid var(--line);padding-top:6px;margin-top:10px;line-height:1.45}
/* STUDY REVIEW (Brad 2026-11-03): the client edition - a reporter's write-up of the study, no desk content */
.qm .review{background:#fff;border:1px solid var(--line);border-radius:14px;padding:22px 26px;margin:16px 0}
.qm .review .mast{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px;font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--mut);border-bottom:2px solid var(--ink);padding-bottom:7px}
.qm .review .kick{font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--acc);margin:16px 0 4px}
.qm .review .kick .new{background:#FFF1D6;color:#8A5A00;border-radius:999px;padding:1px 8px;margin-left:6px;letter-spacing:.02em}
.qm .review h1{font-family:Georgia,'Times New Roman',serif;font-size:30px;line-height:1.15;letter-spacing:-.01em;margin:0 0 8px;text-wrap:balance}
.qm .review .dek{font-family:Georgia,'Times New Roman',serif;font-size:16px;line-height:1.5;color:#33454D;margin:0 0 14px;max-width:68ch}
.qm .review h3{font-size:12px;font-weight:800;letter-spacing:.07em;text-transform:uppercase;color:var(--ink);margin:18px 0 4px}
.qm .review p{font-family:Georgia,'Times New Roman',serif;font-size:15px;line-height:1.62;margin:6px 0;max-width:68ch}
.qm .review .facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:0;border:1px solid var(--line);border-radius:10px;margin:12px 0;overflow:hidden}
.qm .review .facts div{padding:9px 12px;border-right:1px solid var(--line)} .qm .review .facts div:last-child{border-right:0}
.qm .review .facts b{display:block;font-size:18px;letter-spacing:-.01em;font-variant-numeric:tabular-nums} .qm .review .facts span{font-size:11px;color:var(--mut)}
.qm .review .verdict{border-left:4px solid var(--mut);padding:2px 0 2px 12px} .qm .review .verdict.pass{border-color:var(--up)} .qm .review .verdict.fail{border-color:var(--dn)}
.qm .review td:first-child, .qm .panel td:first-child{white-space:nowrap} .qm .review table{font-size:11.5px}
.qm .review .disc{font-size:10.5px;color:var(--mut);line-height:1.5;border-top:1px solid var(--line);margin-top:16px;padding-top:8px}
.qm .review .draft{background:#FFF4E0;color:#7A5200;border-radius:6px;padding:4px 8px;font-weight:700;display:inline-block;margin-bottom:4px}
/* FULL REPORT (Brad 2026-10-22: "make the trading brief a PDF of the entire look ... the tables, the chart with occurrences ... everything") */
@media print{
  @page{size:letter;margin:11mm}
  html,body{background:#fff!important}
  body>*:not(.wrap), .wrap>*:not(.qm){display:none!important}
  .qm .askbar, .qm .ex, .qm #err, .qm #edPanel, .qm .bact, .qm .ctl, .qm .screenonly{display:none!important}
  .qm{display:flex;flex-direction:column} .qm #briefWrap{order:-1} .qm #rptHead{order:-2}
  .qm .printonly{display:block}
  .qm .panel, .qm .brief{box-shadow:none;border-color:#c9d1d6;break-inside:auto;margin:8px 0}
  .qm .brief{border-width:1px}
  .qm h2, .qm h3{break-after:avoid} .qm .chart, .qm .kp, .qm tr{break-inside:avoid}
  .qm .tw{overflow:visible!important;max-height:none!important}
  .qm #chart{height:440px!important}
  .qm tr.rw.on td{background:none}
  .qm .chip{border:1px solid #c9d1d6;white-space:normal} .qm td .chip{font-size:9.5px;padding:1px 6px;line-height:1.3}
  .qm table{font-size:11px;width:100%} .qm .modebar, .qm .modebar-container{display:none!important}
  .qm button.fw, .qm .focus button{display:none!important}
  /* client edition: the Study Review alone - no answer block, no brief, no desk numbers */
  body.qm-client .qm > *:not(#reviewWrap){display:none!important}
  .qm .review{border:0;padding:0;margin:0} .qm .review p, .qm .review .dek{max-width:none} .qm #rvchart{height:400px!important}
}
@media (max-width:640px){ .qm .askbar{flex-direction:column} .qm .askbar button{padding:10px} }
"""

BODY = r"""
<div class="qm">
<div class="askbar">
  <textarea id="q" aria-label="Your question" placeholder="Silver futures were down over 5% today - show me the forward returns for any session in which SI dropped at least that much and was already below its 65-day MA"></textarea>
  <button id="go">Ask</button>
</div>
<div class="ex" id="ex"></div>
<div id="err" class="err" hidden></div>

<div class="panel" id="edPanel" hidden>
  <h2>The question, as conditions <span class="meta" id="reader"></span></h2>
  <div class="meta" id="notes"></div>
  <div class="row"><label>Ticker <input id="tk" style="width:130px;text-transform:uppercase" aria-label="Ticker"></label></div>
  <div id="conds"></div>
  <div class="row">
    <button class="sec" id="addc" type="button">+ Add a condition</button>
    <label>Horizons (sessions) <input id="hz" style="width:150px" aria-label="Horizons"></label>
    <label>Episode gap <input id="gp" type="number" min="1" max="252" style="width:64px" aria-label="Episode gap"></label>
    <label>Entry <select id="en" aria-label="Entry"><option value="close">at the signal day's close</option><option value="open">at the signal day's open</option></select></label>
    <button id="rerun" type="button">Run</button>
  </div>
  <div class="note">All conditions must hold on the same session. Tick <b>prior session</b> to judge a condition on the day before the event (e.g. "was already below its 65-day MA" before the drop). Episodes = signal days more than the gap apart.</div>
</div>

<div id="rptHead" class="printonly"></div>
<div id="res"></div>
<div id="briefWrap"></div>
<div id="reviewWrap"></div>
<div id="rptFoot" class="printonly"></div>
</div>
"""

JS = r"""
(() => {
// Advisor Idea Lab sets this true. The desk Query Machine leaves it false:
// send-to-desk, Kelly/Brier size, and option structures stay on this page only.
const ADVISOR = false;
const ordN = n => { n = Math.round(+n); const a = Math.abs(n) % 100; const suf = (a >= 11 && a <= 13) ? 'th' : ({1:'st',2:'nd',3:'rd'}[a % 10] || 'th'); return n + suf; };
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let PU = null;                                   // calendar spreads (2026-10-21): values are POINTS in the spread's quote ($/bbl, ¢/bu ...), not %
const pct = (v, d = 2) => v == null || !isFinite(v) ? '&mdash;' : (v > 0 ? '+' : '') + (+v).toFixed(PU ? Math.max(d, 2) : d) + (PU ? ' ' + PU : '%');
const cl = v => v == null ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '';
// Sizes stay in % of NAV on this public page and in the desk payload: the private terminal (qm_view.py) converts to dollars from live NLV.
let MO = false;                                  // calendar-month / quarter questions (2026-10-30): label horizons in months as well as sessions
const HL = k => k === 0 ? 'Signal day' : '+' + k + 'd' + (MO && k >= 21 && k % 21 === 0 ? ' (~' + (k / 21) + ' mo)' : '');
const pvF = p => p == null ? '?' : p < 0.001 ? '<0.001' : (+p).toFixed(3);
const KINDS = {ath:'New all-time high', atl:'New all-time low', new_high:'New N-day high', new_low:'New N-day low', ma_dist:'Distance from MA',
  ma_cross:'Crosses MA', move:'Close-to-close move', excursion:'Intraday low/high vs prior close', gap:'Gap at the open', day_range:'Close in day’s range', streak:'Streak of closes', cluster:'Big days within a window', period:'Calendar week / month / quarter move', period_high:'New high / low during a calendar week / month / quarter', drought:'Sessions without a big one-day move', peer_rsi:'Peer-relative RSI (Sector Compass)', ret_rank:'N-day return in its own top / bottom %', ytd_giveback:'Gives back % of its YTD gain', close_open:'Close vs its own open', earnings:'Earnings session (the report day)', weekday:'Weekday', month:'Month', tdom:'Trading day of the month', cycle:'Presidential cycle year', candle:'Candle (hammer / star / reversal / Open & Go)'};
const FIELDS = {ath:[], atl:[], new_high:['n'], new_low:['n'], ma_dist:['n','side','pct'], ma_cross:['n','side'], move:['n','side','pct','unit'], excursion:['side','pct','unit'],
  gap:['side','pct','max'], day_range:['side','pct'], streak:['n','side'], cluster:['k','side','pct','unit','n','nonconsec'], period:['per','side','pct','unit','ref'], period_high:['per','side','n','ref'], drought:['n','side','pct','unit','ref'], peer_rsi:['n','side','pct','basis'], ret_rank:['n','side','pct'], ytd_giveback:['per','pct','gain'], close_open:['side','pct'], earnings:[], weekday:['days'], month:['days'], tdom:['side','n','exact'], cycle:['days'], candle:['per','pattern']};
const SIDES = {ma_dist:['above','below'], ma_cross:['above','below'], move:['up','down'], excursion:['down','up'], gap:['up','down'], day_range:['top','bottom'], streak:['up','down'], cluster:['down','up'], period:['up','down'], period_high:['up','down'], drought:['down','up','either'], tdom:['last','first'], peer_rsi:['above','below'], ret_rank:['bottom','top'], close_open:['below','above']};
const SIDEL = {period_high:{up:'new high', down:'new low'}, drought:{down:'down day', up:'up day', either:'move either way'}};
const REFS = {period:[['prior',"vs the prior period's close"],['open',"vs the period's own open"]], period_high:[['none','any close'],['back','closes back below the old high (above the old low)']], drought:[['reach','the day the run reaches N'],['break','the first big day after N+']]};
const FLBL = {n:'N', pct:'size', side:'', days:'days', k:'count', max:'max (optional)', gain:'min YTD gain %'};
const EX_ADVISOR = ['What happens to SPY over the next 21 sessions after it closes below its 200-day moving average?',
  'What happens to QQQ over the next 10 sessions after it falls 3% or more in one day?',
  'What happens to IWM over the next 5 sessions after it gaps down 1% or more?',
  'SPY returns over the first 10 days of November',
  'QQQ closes at least -2% on the last trading day of the month',
  'What happens to GLD over the next 21 sessions after it closes above its 50-day moving average?',
  'TLT falls 2% or more in a day while below its 200-day moving average'];
const EX_DESK = ['Silver futures (SI=F) fell at least 5% in a day while already below its 65-day MA',
  'QQQ closes at a new all-time high on a Friday', 'QQQ makes a new all-time high during a calendar month and closes the month lower', 'SPY consecutive sessions without a -2% down day', 'QQQ closes at least -3% on the last trading day of the month', 'SPY returns over the first 10 days of November during a mid-term election year', 'SPY gaps down 2% while above its 200-day MA',
  'ZB 30-yr bond futures traded down 30/32 only to reverse and finish +14/32', 'Crude (CL=F) rises 5% in a day', 'MTUM/SPYV has fallen at least 5% over 10 sessions', 'QQQ has 2 down days of at least 1.5% in a rolling 5 day window, non consecutive', 'RSP/QQQ rallied 5% or more in a calendar week', 'RB=F printed a weekly hammer', 'TSLA bullish outside reversal month', 'IHI 10-day peer RSI at the 98th percentile or higher', 'SMH 4-day return in its bottom 3% while above its 200-day MA', 'QQQ is down at least 1.3% after 3 hours of trading - the rest of the session and days forward', 'SMH is lower by at least -1.5% through 3pm and at least -3.5% below the session high', 'QQQ gaps up at least 1% but not above 1.5% - open print to the close', 'QQQ has a week in Q3 or Q4 that takes back at least 20% of its YTD gains', 'AMAT gapped higher at least 3% but closed below the gap, still positive on the day', 'NVDA 3 down closes in a row while above its 50-day MA', 'Hedge 3,000 shares of SPCX into earnings - which upside calls or call structures to sell?', 'Crude Dec26/Mar27 spread (CLZ26-H27) falls at least $1.00 over 5 sessions', 'HOZ26-H27 heating oil spread is 10 cents above its 21-day MA',   'Any large cap that gaps down at least 3% on its earnings day and closes up at least 3%'];
const EXAMPLES = ADVISOR ? EX_ADVISOR : EX_DESK;
let R = null, CHW = 0, CHH = 21, busy = false;

async function post(path, body){
  const r = await fetch(path, {method:'POST', headers:{'content-type':'application/json'}, credentials:'same-origin', body:JSON.stringify(body)});
  const j = await r.json().catch(() => ({error:'The server sent back something unreadable.'}));
  j._status = r.status; return j;
}
function showErr(m){ const e = $('err'); e.hidden = !m; e.textContent = m || ''; }

// ---- condition editor ----
function condRow(c){
  const w = document.createElement('div'); w.className = 'cond';
  const sel = document.createElement('select'); sel.setAttribute('aria-label', 'Condition');
  Object.entries(KINDS).forEach(([k, l]) => sel.append(new Option(l, k))); sel.value = c.kind || 'move';
  const box = document.createElement('span'); box.style.display = 'contents';
  const draw = () => {
    box.innerHTML = ''; const k = sel.value;
    for(const f of FIELDS[k]){
      if(f === 'basis'){ const s = document.createElement('select'); s.dataset.f = 'basis'; [['pctile','percentile (since 2021, Compass)'],['pctile_full','percentile (full history)'],['level','RSI level']].forEach(([v, l]) => s.append(new Option(l, v))); s.value = c.basis || 'pctile'; box.append(s); }
      else if(f === 'per'){ const s = document.createElement('select'); s.dataset.f = 'per'; (k === 'ytd_giveback' || k === 'candle' ? [['day','single session'],['week','calendar week'],['month','calendar month']] : [['week','calendar week'],['month','calendar month'],['quarter','calendar quarter']]).forEach(([v, l]) => s.append(new Option(l, v))); s.value = c.per || 'week'; box.append(s); }
      else if(f === 'pattern'){ const s = document.createElement('select'); s.dataset.f = 'pattern'; [['hammer','hammer (below the prior close, closes top 40%)'],['star','shooting star (above the prior close, closes bottom 40%)'],['reversal_up','bullish reversal (5%+ below, closes top 15%, up)'],['reversal_down','bearish reversal (5%+ above, closes bottom 15%, down)'],['tf_up','4%/10% reversal up'],['tf_down','4%/10% reversal down'],['og_up','Open & Go up'],['og_down','Open & Go down'],['outside_up','bullish outside reversal (takes out the prior high and low, closes above the prior high)'],['outside_down','bearish outside reversal (closes below the prior low)']].forEach(([v, l]) => s.append(new Option(l, v))); s.value = c.pattern || 'hammer'; box.append(s); }
      else if(f === 'exact'){ const lb = document.createElement('label'); const cb = document.createElement('input'); cb.type = 'checkbox'; cb.dataset.f = 'exact'; cb.checked = !!c.exact; lb.append(cb, document.createTextNode(' exactly that day')); box.append(lb); }
      else if(f === 'nonconsec'){ const lb = document.createElement('label'); const cb = document.createElement('input'); cb.type = 'checkbox'; cb.dataset.f = 'nonconsec'; cb.checked = !!c.nonconsec; lb.append(cb, document.createTextNode(' not back-to-back')); box.append(lb); }
      else if(f === 'unit'){ const s = document.createElement('select'); s.dataset.f = 'unit'; [['pct','%'],['pts','points']].forEach(([v, l]) => s.append(new Option(l, v))); s.value = c.unit === 'pts' ? 'pts' : 'pct'; box.append(s); }
      else if(f === 'ref'){ const s = document.createElement('select'); s.dataset.f = 'ref'; REFS[k].forEach(([v, l]) => s.append(new Option(l, v))); s.value = c.ref || REFS[k][0][0]; box.append(s); }
      else if(f === 'side'){ const s = document.createElement('select'); s.dataset.f = 'side'; SIDES[k].forEach(x => s.append(new Option((SIDEL[k] || {})[x] || x, x))); if(c.side && SIDES[k].includes(c.side)) s.value = c.side; box.append(s); }
      else if(f === 'days'){ const i = document.createElement('input'); i.dataset.f = 'days'; i.placeholder = k === 'weekday' ? '1-5, e.g. 5' : k === 'cycle' ? '0 elect,1 post,2 mid,3 pre' : '1-12, e.g. 10'; i.value = (c.days || []).join(','); i.style.width = '110px'; box.append(i); }
      else { const lb = document.createElement('label'); lb.textContent = (k === 'tdom' && f === 'n' ? 'within N days of that end (1 = the day itself)' : k === 'drought' && f === 'n' ? 'run of sessions (blank = today\'s run)' : k === 'drought' && f === 'pct' ? 'one-day move' : k === 'period_high' && f === 'n' ? 'lookback sessions (blank = all-time)' : k === 'period' && f === 'pct' ? 'by at least (0 = any)' : k === 'close_open' && f === 'pct' ? 'by at least % (0 = any)' : k === 'ytd_giveback' && f === 'pct' ? 'gives back %' : k === 'ret_rank' && f === 'n' ? 'return days' : k === 'ret_rank' && f === 'pct' ? 'tail %' : k === 'peer_rsi' && f === 'n' ? 'RSI days (10/21/65)' : k === 'peer_rsi' && f === 'pct' ? 'threshold' : k === 'cluster' && f === 'n' ? 'within sessions' : k === 'cluster' && f === 'pct' ? 'day move' : FLBL[f]) + ' '; const i = document.createElement('input'); i.type = 'number'; i.dataset.f = f; i.step = f === 'pct' ? '0.5' : '1';
             i.value = f === 'max' ? (c.max != null ? c.max : '') : k === 'tdom' && f === 'n' ? (c.n || 1) : (k === 'period_high' || k === 'drought') && f === 'n' ? (c.n_today ? '' : c.n || '') : c[f] != null ? c[f] : (f === 'n' ? (k === 'move' ? 1 : k === 'cluster' ? 5 : k === 'peer_rsi' ? 21 : k === 'ret_rank' ? 4 : 50) : k === 'peer_rsi' && f === 'pct' ? 95 : k === 'ret_rank' && f === 'pct' ? 3 : k === 'ytd_giveback' && f === 'pct' ? 20 : k === 'close_open' && f === 'pct' ? 0 : k === 'ytd_giveback' && f === 'gain' ? 10 : k === 'cluster' && f === 'pct' ? 1.5 : 2); lb.append(i); box.append(lb); }
    }
    if(!['weekday','month','tdom','cycle'].includes(k)){ const lb = document.createElement('label'); const cb = document.createElement('input'); cb.type = 'checkbox'; cb.dataset.f = 'lag'; cb.checked = !!c.lag; lb.append(cb, document.createTextNode(' prior session')); box.append(lb); }
  };
  sel.onchange = () => { c = {kind: sel.value}; draw(); };
  const rm = document.createElement('button'); rm.type = 'button'; rm.textContent = 'Remove'; rm.onclick = () => w.remove();
  draw(); w.append(sel, box, rm); return w;
}
function fillEditor(spec, reader, notes){
  $('en').value = spec.entry === 'open' ? 'open' : 'close';
  $('edPanel').hidden = false; $('tk').value = spec.ticker || '';
  $('conds').innerHTML = ''; (spec.conditions || []).forEach(c => $('conds').append(condRow(c)));
  $('hz').value = (spec.horizons || [5,10,21,42,63]).join(', '); $('gp').value = spec.gap || 10;
  $('reader').textContent = reader === 'claude' ? '· read by Claude' : reader === 'rules' ? '· read by the built-in rules (sign in for the Claude reader)' : '';
  $('notes').innerHTML = (notes || []).map(n => '&bull; ' + esc(n)).join('<br>');
}
function readEditor(){
  const conds = [...$('conds').children].map(w => {
    const o = {kind: w.querySelector('select').value};
    w.querySelectorAll('[data-f]').forEach(i => {
      const f = i.dataset.f;
      if(f === 'lag') o.lag = i.checked ? 1 : 0;
      else if(f === 'nonconsec'){ if(i.checked) o.nonconsec = 1; }
      else if(f === 'exact'){ if(i.checked) o.exact = 1; }
      else if(f === 'per') o.per = i.value;
      else if(f === 'pattern') o.pattern = i.value;
      else if(f === 'basis') o.basis = i.value;
      else if(f === 'ref'){ if(['open', 'back', 'break', 'reach'].includes(i.value)) o.ref = i.value; }
      else if(f === 'side') o.side = i.value;
      else if(f === 'unit'){ if(i.value === 'pts') o.unit = 'pts'; }
      else if(f === 'days') o.days = i.value.split(/[ ,]+/).filter(x => x !== '').map(Number).filter(x => Number.isFinite(x) && (o.kind === 'cycle' ? x >= 0 : x > 0));
      else if(f === 'max'){ if(i.value !== '' && Number(i.value) > 0) o.max = Number(i.value); }
      else o[f] = Number(i.value);
    });
    return o;
  });
  return {ticker: $('tk').value.trim().toUpperCase(), conditions: conds,
          horizons: $('hz').value.split(/[ ,]+/).filter(x => x !== '').map(Number).filter(x => x >= ($('en').value === 'open' ? 0 : 1) && x <= 252), gap: Number($('gp').value) || 10, entry: $('en').value};
}

// ---- run ----
async function run(body){
  if(busy) return; busy = true; showErr(''); $('briefWrap').innerHTML = ''; $('reviewWrap').innerHTML = ''; FOCUS = FULLR = OLDR = null;
  $('res').innerHTML = '<div class="busy">Running the full history…</div>'; $('go').disabled = $('rerun').disabled = true;
  try {
    const j = await post('/api/ask', body);
    if(j.mode !== 'intraday') IR = null;
    if(j.parsed && j.parsed.ticker) fillEditor(j.parsed, j.reader, j.parsed.notes);
    if(j.error){ $('res').innerHTML = ''; showErr(j.error); return; }
    if(j.mode === 'hedge'){
      if(ADVISOR){ $('res').innerHTML = '<div class="panel"><h2>Not on Idea Lab</h2><div class="note">Option structures and hedges are not part of this page. Ask what the price did after the event, or send the question to the analyst below.</div></div>'; return; }
      showHedge(j); return;
    }
    if(j.mode === 'intraday'){ R = null; HG = null; PR = null; IR = j; $('edPanel').hidden = true; renderIntraday(); return; }
    if(j.mode === 'pooled'){ R = null; HG = null; PR = j; fillEditor(j.spec, j.reader, j.spec.notes); $('tk').value = 'EARN400'; renderPooled(); return; }
    R = j; MO = (j.spec.conditions || []).some(c => (c.kind === 'period' || c.kind === 'period_high' || c.kind === 'candle') && c.per !== 'week' && c.per !== 'day'); fillEditor(j.spec, j.reader, j.spec.notes);
    CHH = j.spec.featured || (j.spec.horizons.includes(21) ? 21 : j.spec.horizons[Math.floor(j.spec.horizons.length / 2)]); CHW = 0;
    render();
    if(WINQ && !WDONE){ WDONE = true; const gi = R.regimes.findIndex(g => g.start === WINQ); if(gi > 0){ busy = false; await focusWindow(gi); busy = true; } }
    if(RVQ && !RVDONE){ RVDONE = true; if(RVQ === 'client'){ CLIENT = true; document.body.classList.add('qm-client'); } makeReview(); }
  } catch(e){ $('res').innerHTML = ''; showErr('Could not run: ' + e.message); }
  finally { busy = false; $('go').disabled = $('rerun').disabled = false; }
}
// ---- EARNINGS HEDGE (2026-10-20): covered overlays on a long stock position into its report - income vs protect, expiry P&L by scenario ----
let HG = null, HON = new Set();
function renderHedge(){
  const j = HG, f$ = v => (v < 0 ? '−$' : '$') + Math.abs(v).toLocaleString(), fp = (v, d = 1) => v == null ? '&mdash;' : (v > 0 ? '+' : '') + (+v).toFixed(d) + '%';
  const ev = j.event, evs = ev ? `earnings ${esc(ev.date)} ${ev.when === 'amc' ? 'after the close' : ev.when === 'bmo' ? 'before the open' : ev.when === 'during' ? 'during the session' : ev.when === 'non-session' ? 'on a non-trading day (the next session reacts)' : '(time not on file)'} &rarr; first reaction session ${esc(ev.react)}${ev.eps_est != null ? ' &middot; EPS estimate ' + ev.eps_est : ''}` : 'no earnings date on file';
  let h = notScoredBanner((j.study && (j.study.reason || j.study.error)) || 'An earnings hedge prices option structures. It is not a daily episode study, so the Honest check does not score it.');
  h += `<div class="panel"><div class="desc">${esc(j.ticker)} &middot; hedging ${j.shares.toLocaleString()} shares (${j.contracts} contract${j.contracts === 1 ? '' : 's'} per leg) into its report</div>
    <div class="meta">${evs} &middot; chain as of ${esc(j.asof.replace('T', ' '))} ET (CBOE delayed)</div>
    <div class="row"><label>Shares <input id="hsh" type="number" min="100" step="100" value="${j.shares}" style="width:100px" aria-label="Shares held"></label>
      <label>Expiry <select id="hex" aria-label="Expiry">${j.expiries.map(e => `<option value="${e}" ${e === j.expiry ? 'selected' : ''}>${e}${ev && e === j.expiries[0] ? ' (first after the report)' : ''}</option>`).join('')}</select></label>
      <button type="button" id="hrun">Re-price</button></div>
    <div class="kp"><div><b>$${j.spot.toFixed(2)}</b><span>stock</span></div><div><b>±${j.implied_move.toFixed(1)}%</b><span>implied move (straddle $${j.straddle.toFixed(2)} at ${j.atm_k})</span></div>
      <div><b>${j.avg_abs_move == null ? '&mdash;' : '±' + j.avg_abs_move.toFixed(1) + '%'}</b><span>average past report move (${j.past.length})</span></div><div><b>${f$(Math.round(j.shares * j.spot))}</b><span>position value</span></div>
      <div><b>${f$(Math.round(j.shares * j.spot * j.implied_move / 100))}</b><span>one implied move on the position</span></div></div>
    <div class="warn">${esc(j.read)}</div>${(j.notes || []).map(n => `<div class="note">&bull; ${esc(n)}</div>`).join('')}</div>`;
  const grp = (g, title, sub) => { const rows = j.structures.filter(s => s.group === g); if(!rows.length) return '';
    return `<div class="panel"><h2>${title}</h2><div class="meta">${sub}</div><div class="tw" style="margin-top:6px"><table><thead><tr><th>Structure</th><th>Legs (${j.contracts}× each)</th><th>Credit / share</th><th>Total</th><th>Capped at</th><th>Upside back above</th><th>Floor</th><th>P(called)</th></tr></thead><tbody>` +
      rows.map(s => `<tr class="rw ${HON.has(s.id) ? 'on' : ''}" data-s="${s.id}"><td><b>${esc(s.name)}</b>${s.thin ? ' <span class="chip few" title="Open interest under 50 or a bid/ask wider than 30% of mid on a leg - expect a worse fill">thin</span>' : ''}<span class="s">${esc(s.why)}</span></td>
        <td>${s.legs.map(l => `<span style="white-space:nowrap">${l.side} ${l.k} ${l.type} <span style="color:var(--mut)">${l.bid.toFixed(2)}/${l.ask.toFixed(2)} &middot; &Delta;${Math.abs(l.delta).toFixed(2)} &middot; OI ${l.oi.toLocaleString()}</span></span>`).join('<br>')}</td>
        <td class="${cl(s.credit)}"><b>${s.credit >= 0 ? '' : '−'}$${Math.abs(s.credit).toFixed(2)}</b><span class="s">natural ${s.natural >= 0 ? '' : '−'}$${Math.abs(s.natural).toFixed(2)} &middot; ${fp(s.credit_pct, 2)}</span></td>
        <td class="${cl(s.credit_total)}"><b>${f$(s.credit_total)}</b><span class="s">natural ${f$(s.natural_total)}</span></td>
        <td>${s.cap ? s.cap + '<span class="s">' + fp(s.cap_pct) + '</span>' : '&mdash;'}</td><td>${s.reopen ? s.reopen + '<span class="s">' + fp(s.reopen_pct) + '</span>' : '&mdash;'}</td>
        <td>${s.floor ? s.floor + '<span class="s">' + fp(s.floor_pct) + (s.gap_put ? ' to ' + s.gap_put + ' (' + fp(s.gap_put_pct) + ')' : '') + '</span>' : 'premium only'}</td><td>${s.p_called == null ? '&mdash;' : s.p_called + '%'}</td></tr>`).join('') + `</tbody></table></div></div>`; };
  h += grp('income', 'Income &middot; sell upside calls', 'Covered by the shares. The premium is kept whatever happens; the cost is the upside above the strike. Ranked from most premium (closest strike) to least.');
  h += grp('protect', 'Protect &middot; collars', 'The call pays for a put. A floor under the report for little or no cost; the put spread version is cheaper but protection stops at its lower strike.');
  // scenario matrix: the whole position (shares + options) at expiry
  h += `<div class="panel"><h2>The whole position at expiry (${esc(j.expiry)})</h2><div class="tw"><table><thead><tr><th>Stock at expiry</th>${j.scen.map(s => `<th>${esc(s.l)}<span class="s" style="text-transform:none">${s.x.toFixed(2)} &middot; ${fp(s.pct)}</span></th>`).join('')}</tr></thead><tbody>
    <tr><td><b>Unhedged</b></td>${j.unhedged.scen.map(v => `<td class="${cl(v)}">${f$(v)}</td>`).join('')}</tr>` +
    j.structures.map(s => `<tr><td><b>${esc(s.name)}</b></td>${s.scen.map((v, i) => { const d = v - j.unhedged.scen[i]; return `<td class="${cl(v)}">${f$(v)}<span class="s ${cl(d)}">${d >= 0 ? '+' : '−'}$${Math.abs(d).toLocaleString()} vs unhedged</span></td>`; }).join('')}</tr>`).join('') +
    `</tbody></table></div><h2 style="margin-top:14px">P&amp;L curve &middot; click structures above to compare</h2>
    <div id="hchart" class="chart" style="height:380px" role="img" aria-label="Position P&L at expiry against the stock price"></div></div>`;
  if(j.past.length) h += `<div class="panel"><h2>Past report reactions</h2>
    <div id="hpast" class="chart" style="height:300px" role="img" aria-label="Opening gap and close-to-close move after each past report, against today's implied move"></div>
    <div class="note">Each report: the gap at the first reaction session's open and its close, both against the close before the news. Dashed = today's implied move (±${j.implied_move.toFixed(1)}%), so you can see how often the stock moved more than the market is pricing now.${j.past.length < 4 ? ' Only ' + j.past.length + ' report' + (j.past.length === 1 ? '' : 's') + ' on file - a thin record.' : ''}</div>
    <div class="tw"><table><thead><tr><th>Report</th><th>Reaction session</th><th>Gap at the open</th><th>Close vs before</th><th>EPS vs estimate</th></tr></thead><tbody>` +
    j.past.map(p => `<tr><td>${esc(p.date)} <span class="s">${p.when === 'amc' ? 'after close' : p.when === 'bmo' ? 'before open' : esc(p.when)}</span></td><td>${esc(p.session)}</td><td class="${cl(p.gap)}">${fp(p.gap, 2)}</td><td class="${cl(p.day)}"><b>${fp(p.day, 2)}</b></td><td>${p.eps == null ? '&mdash;' : p.eps + ' vs ' + (p.est == null ? '?' : p.est)}</td></tr>`).join('') + `</tbody></table></div></div>`;
  h += `<div class="bact"><button type="button" id="hbrief">Client briefing (pop-out)</button><span class="meta">a printable brief for the client: pick the structures, add names and a note, then print or save a PDF</span></div>`;
  h += `<div class="note">${esc(j.caveat)} P(called) = the short call's delta, the market's rough odds it finishes in the money. Short puts appear only inside put spreads (no naked short options).</div>`;
  $('res').innerHTML = h;
  $('hrun').onclick = () => runHedge({ticker: j.ticker, shares: +$('hsh').value || j.shares, expiry: $('hex').value});
  $('hbrief').onclick = hedgeBriefOpen;
  $('res').querySelectorAll('tr.rw[data-s]').forEach(r => r.onclick = () => { const id = r.dataset.s; HON.has(id) ? HON.delete(id) : HON.add(id); r.classList.toggle('on', HON.has(id)); drawHedge(); });
  drawHedge(); drawPast();
}
// ---- CLIENT BRIEFING (Brad 2026-10-21: "a pop out trade briefing button to deliver to clients ... the option hedging during earnings") ----
// Opens a self-contained, printable document in its own window: the advisor fills in names, picks the structures, adds a note (screen-only bar,
// nothing stored), then prints / saves a PDF or downloads the HTML. Co-branded from the firm session (window.__TENANT). Hedge-mode data only -
// no AQI desk data ever reaches it (firewall).
const CB_CSS = `
:root{--ink:#16222B;--mut:#5B6A74;--line:#D9E1E5;--soft:#F4F7F8;--bg:#FFFFFF;--acc:#1B7A6E;--up:#0F6B5F;--dn:#9C2F23}
*{box-sizing:border-box} html{background:#E9EEF0} body{margin:0;background:#E9EEF0;color:var(--ink);font:14px/1.55 "IBM Plex Sans",system-ui,-apple-system,"Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
.bar{position:sticky;top:0;z-index:5;display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center;padding:10px 16px;background:#16222B;color:#E8EEF1;font-size:13px}
.bar b{font-size:14px;letter-spacing:.02em;margin-right:4px} .bar input,.bar textarea{font:inherit;border:1px solid #3B4A53;background:#22313A;color:#fff;border-radius:6px;padding:4px 8px}
.bar input:not([type=checkbox]){width:170px} .bar textarea{flex:1 1 100%;min-height:44px;resize:vertical} .bar label{display:flex;gap:6px;align-items:center}
.bar details{position:relative} .bar summary{cursor:pointer;border:1px solid #3B4A53;border-radius:6px;padding:4px 10px} .bar details[open] .dd{display:flex}
.bar .dd{display:none;position:absolute;top:32px;left:0;flex-direction:column;gap:4px;background:#22313A;border:1px solid #3B4A53;border-radius:8px;padding:10px 12px;min-width:300px;z-index:9}
.bar button{font:inherit;font-weight:600;border:0;border-radius:6px;padding:6px 14px;background:var(--acc);color:#fff;cursor:pointer} .bar button.sec{background:#33434C}
.bar button:focus-visible,.bar input:focus-visible,.bar textarea:focus-visible,.bar summary:focus-visible{outline:2px solid #9FD6CC;outline-offset:1px}
.bar .warn{flex:1 1 100%;font-size:12px;color:#F3D9A4}
main{max-width:840px;margin:18px auto 40px;background:var(--bg);padding:40px 48px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
header.top{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;border-bottom:2px solid var(--acc);padding-bottom:12px}
header.top .firm{display:flex;align-items:center;gap:10px;font-weight:600;font-size:15px} header.top .firm img{max-height:34px;max-width:160px}
header.top .dt{font-size:12px;color:var(--mut);text-align:right}
h1{font-family:"IBM Plex Serif",Georgia,serif;font-weight:600;font-size:27px;line-height:1.2;margin:22px 0 4px;text-wrap:balance;letter-spacing:-.01em}
.sub{color:var(--mut);font-size:14px} .for{margin-top:8px;font-size:13px}
h2{font-family:"IBM Plex Serif",Georgia,serif;font-weight:600;font-size:18px;margin:28px 0 8px;break-after:avoid}
.kp{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:18px 0 6px}
.kp div{background:var(--soft);border-radius:8px;padding:10px 12px} .kp b{display:block;font-size:19px;letter-spacing:-.01em} .kp span{font-size:11.5px;color:var(--mut)}
p{margin:6px 0;max-width:68ch} .note{border-left:3px solid var(--acc);background:var(--soft);padding:10px 14px;border-radius:0 8px 8px 0;margin:10px 0;white-space:pre-wrap}
.card{border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0;break-inside:avoid}
.card h3{margin:0 0 6px;font-size:15px} .card .tag{display:inline-block;font-size:11px;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:var(--acc);margin-bottom:4px}
.card dl{display:grid;grid-template-columns:150px 1fr;gap:4px 12px;margin:8px 0 0;font-size:13.5px} .card dt{color:var(--mut)} .card dd{margin:0}
table{border-collapse:collapse;width:100%;font-size:13px;margin-top:6px} th{font-size:11px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut);text-align:right;padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:bottom}
td{text-align:right;padding:6px 8px;border-bottom:1px solid #EDF1F3} th:first-child,td:first-child{text-align:left} .tw{overflow-x:auto}
.pos{color:var(--up)} .neg{color:var(--dn)} .chart{width:100%;height:330px;break-inside:avoid}
ul.w{padding-left:18px;margin:6px 0} ul.w li{margin:5px 0;max-width:72ch}
.disc{margin-top:26px;border-top:1px solid var(--line);padding-top:10px;font-size:11px;color:var(--mut);line-height:1.5}
@media (max-width:700px){ main{padding:24px 18px;margin:0} .kp{grid-template-columns:repeat(2,1fr)} .card dl{grid-template-columns:1fr} }
@media print{ @page{size:letter;margin:14mm} html,body{background:#fff} .noprint{display:none!important} main{box-shadow:none;margin:0;max-width:none;padding:0} }
`;
function cbRender(D){
  const j = D.j, d = document, $ = id => d.getElementById(id);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const usd = v => (v < 0 ? '−$' : '$') + Math.abs(Math.round(v)).toLocaleString('en-US');
  const ps = v => (v < 0 ? '−$' : '$') + Math.abs(v).toFixed(2);
  const pc = (v, k = 1) => v == null ? '—' : (v > 0 ? '+' : '') + (+v).toFixed(k) + '%';
  const cl = v => v > 0 ? 'pos' : v < 0 ? 'neg' : '';
  const dt = s => new Date(s + 'T12:00:00Z').toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric', timeZone:'UTC'});
  const firm = D.tenant.firm && D.tenant.firm !== '(master)' ? D.tenant.firm : '', wl = D.tenant.mode === 'whitelabel';
  if(D.tenant.accent) d.documentElement.style.setProperty('--acc', D.tenant.accent);
  const st = {for:'', by:'', note:'', sel:new Set(D.sel.filter(id => j.structures.some(s => s.id === id))), scen:true, chart:true, past:j.past.length > 0};
  if(!st.sel.size) ['cc1', 'zc'].forEach(id => { if(j.structures.some(s => s.id === id)) st.sel.add(id); });
  if(!st.sel.size && j.structures[0]) st.sel.add(j.structures[0].id);
  const ev = j.event, whenTxt = !ev ? '' : ev.when === 'amc' ? 'after the close' : ev.when === 'bmo' ? 'before the open' : ev.when === 'non-session' ? 'on a non-trading day' : ev.when === 'during' ? 'during the trading day' : '(time not confirmed)';
  const kind = id => /^cc/.test(id) ? 'Income · covered call' : /^cs/.test(id) ? 'Income · call spread' : id === 'zc' ? 'Protection · zero-cost collar' : id === 'psc' ? 'Protection · put-spread collar' : 'Protection · collar';
  const legTxt = l => `${l.side === 'sell' ? 'Sell' : 'Buy'} ${l.contracts} ${esc(j.ticker)} ${dt(j.expiry)} $${l.k} ${l.type}${l.contracts === 1 ? '' : 's'}`;
  function card(s){
    const prem = s.credit >= 0 ? `You receive about <b>${usd(s.credit_total)}</b> (${ps(s.credit)} a share) at mid-market prices; about ${usd(s.natural_total)} at the less favorable side of the market.`
                               : `This costs about <b>${usd(-s.credit_total)}</b> (${ps(-s.credit)} a share) at mid-market prices; about ${usd(-s.natural_total)} at the less favorable side of the market.`;
    const up = s.cap ? (s.reopen ? `Gains between $${s.cap} (${pc(s.cap_pct)}) and $${s.reopen} (${pc(s.reopen_pct)}) are given up; above $${s.reopen} the shares participate again.` : `Gains above $${s.cap} (${pc(s.cap_pct)}) are given up; the shares may be called away at $${s.cap}.`) : 'Upside is not capped.';
    const dn = s.floor ? (s.gap_put ? `Losses are offset from $${s.floor} (${pc(s.floor_pct)}) down to $${s.gap_put} (${pc(s.gap_put_pct)}); below $${s.gap_put} losses resume.` : `Losses below $${s.floor} (${pc(s.floor_pct)}) are offset by the put.`) : `No protection beyond the premium received (${ps(Math.max(s.credit, 0))} a share).`;
    return `<div class="card"><div class="tag">${kind(s.id)}</div><h3>${esc(s.name)}</h3><dl>
      <dt>What you do</dt><dd>${s.legs.map(legTxt).join('<br>')}</dd><dt>Premium</dt><dd>${prem}</dd><dt>Upside</dt><dd>${up}</dd><dt>Downside</dt><dd>${dn}</dd>
      ${s.p_called != null ? `<dt>Chance of assignment</dt><dd>The options market implies roughly a ${s.p_called}% chance the call finishes in the money.</dd>` : ''}
      ${s.thin ? `<dt>Liquidity</dt><dd>At least one of these options trades thinly; expect a worse fill than shown.</dd>` : ''}</dl></div>`;
  }
  function draw(){
    const S = j.structures.filter(s => st.sel.has(s.id)), now = new Date(D.built);
    const pastN = j.past.length, avg = j.avg_abs_move;
    let h = `<header class="top"><div class="firm">${D.tenant.logo ? `<img src="${esc(D.tenant.logo)}" alt="">` : ''}${esc(firm || (wl ? '' : 'AlphaQuery'))}</div>
      <div class="dt">Prepared ${now.toLocaleDateString('en-US', {month:'long', day:'numeric', year:'numeric'})}${st.by ? '<br>by ' + esc(st.by) : ''}</div></header>
      <h1>Managing your ${esc(j.ticker)} position into earnings</h1>
      <div class="sub">${j.shares.toLocaleString('en-US')} shares${ev ? ` · report ${dt(ev.date)} ${whenTxt}` : ''} · options expiring ${dt(j.expiry)}</div>
      ${st.for ? `<div class="for">Prepared for <b>${esc(st.for)}</b></div>` : ''}
      <div class="kp"><div><b>$${j.spot.toFixed(2)}</b><span>share price (delayed)</span></div><div><b>${usd(j.shares * j.spot)}</b><span>position value</span></div>
        <div><b>±${j.implied_move.toFixed(1)}%</b><span>move priced by options</span></div><div><b>${avg == null ? '—' : '±' + avg.toFixed(1) + '%'}</b><span>average past report move${pastN ? ' (' + pastN + ')' : ''}</span></div></div>
      <h2>What the options market expects</h2>
      <p>Options expiring ${dt(j.expiry)} are priced for a move of about <b>±${j.implied_move.toFixed(1)}%</b> in ${esc(j.ticker)} — roughly ${ps(j.spot * j.implied_move / 100)} a share, or ${usd(j.shares * j.spot * j.implied_move / 100)} on this position, in either direction.
      ${ev && (new Date(j.expiry) - new Date(ev.react)) / 864e5 > 10 ? `These are the first options expiring after the report, ${Math.round((new Date(j.expiry) - Date.now()) / 864e5 / 30.4) > 1 ? 'about ' + Math.round((new Date(j.expiry) - Date.now()) / 864e5 / 30.4) + ' months' : 'several weeks'} away, so this figure includes ordinary movement over that whole period, not just the report itself. `
        : ev ? 'These options expire just after the report, so most of this is the report itself. ' : ''}
      ${pastN ? `Over its last ${pastN} report${pastN === 1 ? '' : 's'}, the stock moved an average of ${avg.toFixed(1)}% on the first trading day after the news (largest ${Math.max(...j.past.map(x => Math.abs(x.day))).toFixed(1)}%).${pastN < 4 ? ' That is a short record, so history is only a rough guide.' : ''}` : 'There is no reporting history on file for this company.'}</p>
      ${st.note ? `<h2>A note from your advisor</h2><div class="note">${esc(st.note)}</div>` : ''}
      <h2>Choices we looked at</h2>${S.length ? S.map(card).join('') : '<p>No structures selected.</p>'}`;
    if(st.scen && S.length) h += `<h2>The whole position at expiry</h2><p>Gain or loss on the ${j.shares.toLocaleString('en-US')} shares plus the options, if the stock is at each price on ${dt(j.expiry)}.</p>
      <div class="tw"><table><thead><tr><th>Stock at expiry</th><th>No hedge</th>${S.map(s => `<th>${esc(s.name)}</th>`).join('')}</tr></thead><tbody>` +
      j.scen.map((sc, i) => `<tr><td>$${sc.x.toFixed(2)} <span style="color:var(--mut)">(${pc(sc.pct)})</span></td><td class="${cl(j.unhedged.scen[i])}">${usd(j.unhedged.scen[i])}</td>${S.map(s => `<td class="${cl(s.scen[i])}">${usd(s.scen[i])}</td>`).join('')}</tr>`).join('') + `</tbody></table></div>`;
    if(st.chart && S.length) h += `<h2>How the outcomes compare</h2><div id="c_pay" class="chart" role="img" aria-label="Position gain or loss at expiry against the share price, hedged and unhedged"></div>`;
    if(st.past && pastN) h += `<h2>How ${esc(j.ticker)} has reacted to past reports</h2><div id="c_past" class="chart" style="height:270px" role="img" aria-label="Opening gap and first-day move after each past report"></div>`;
    h += `<h2>Things to weigh</h2><ul class="w">
      <li>Selling calls caps the upside: if the stock rises above the call strike, the shares can be called away at that price. Assignment can happen before expiration, particularly ahead of an ex-dividend date.</li>
      <li>A put protects only below its strike, and a put spread stops protecting below its lower strike.</li>
      <li>Option prices typically fall after the report as uncertainty resolves. That helps the seller of options and works against the buyer.</li>
      <li>Prices shown are delayed and at the middle of the market. Actual fills are usually less favorable, and spreads widen around earnings.</li>
      <li>Writing calls or collars on shares with gains can have tax consequences (for example the straddle and constructive-sale rules). Please review with your tax professional before acting.</li></ul>
      <div class="disc">For discussion only. This is an illustration of option strategies on an existing stock position, not a recommendation; suitability depends on your objectives, tax situation and the account's option approval. Outcomes shown are hypothetical values at expiration using option prices delayed about 15 minutes (as of ${esc(String(j.asof).replace('T', ' '))} ET, Cboe); they exclude commissions, early assignment, dividends and taxes. Past price reactions do not predict future results. Options involve risk and are not suitable for all investors; read <i>Characteristics and Risks of Standardized Options</i> (OCC) before trading options. Earnings dates are company estimates and can change.${wl ? '' : ' Analysis: AlphaQuery.'}</div>`;
    $('doc').innerHTML = h;
    if(!window.Plotly) return;
    const PAL = ['#1B7A6E', '#B7791F', '#2F5D9C', '#9C2F23', '#6B4C9A', '#3D8B37'], im = j.implied_move / 100, cfg = {displayModeBar:false, responsive:true};
    if($('c_pay')) Plotly.react('c_pay', [{x:j.grid, y:j.unhedged.curve, mode:'lines', name:'No hedge', line:{width:2, dash:'dash', color:'#5B6A74'}}].concat(S.map((s, i) => ({x:j.grid, y:s.curve, mode:'lines', name:s.name, line:{width:2.6, color:PAL[i % PAL.length]}}))),
      {margin:{l:66, r:12, t:8, b:42}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', hovermode:'x unified', font:{family:'IBM Plex Sans, sans-serif', size:11.5},
       shapes:[-1, 1].map(m => ({type:'rect', xref:'x', yref:'paper', x0:j.spot, x1:j.spot * (1 + m * im), y0:0, y1:1, fillcolor:'rgba(183,121,31,.08)', line:{width:0}})),
       xaxis:{title:j.ticker + ' at expiry ($) · shaded = the move options are pricing', gridcolor:'#EEF2F4'}, yaxis:{title:'gain / loss', tickprefix:'$', gridcolor:'#EEF2F4', zerolinecolor:'#9AA7B0'},
       legend:{orientation:'h', y:1.02, yanchor:'bottom', x:0}}, cfg);
    if($('c_past')){ const P = j.past.slice().reverse(), mx = 1.25 * Math.max(j.implied_move, ...P.map(p => Math.abs(p.day)), ...P.map(p => Math.abs(p.gap)));
      Plotly.react('c_past', [{x:P.map(p => p.session), y:P.map(p => p.gap), type:'bar', name:'opening gap', marker:{color:'rgba(91,106,116,.45)'}},
        {x:P.map(p => p.session), y:P.map(p => p.day), type:'bar', name:'first-day close', marker:{color:P.map(p => p.day >= 0 ? '#1B7A6E' : '#9C2F23')}}],
        {barmode:'group', bargap:0.35, margin:{l:48, r:12, t:8, b:36}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', font:{family:'IBM Plex Sans, sans-serif', size:11.5},
         xaxis:{type:'category', gridcolor:'#EEF2F4'}, yaxis:{ticksuffix:'%', range:[-mx, mx], gridcolor:'#EEF2F4', zerolinecolor:'#9AA7B0'},
         shapes:[im * 100, -im * 100].map(v => ({type:'line', xref:'paper', x0:0, x1:1, y0:v, y1:v, line:{width:1.4, dash:'dash', color:'#B7791F'}})),
         legend:{orientation:'h', y:1.02, yanchor:'bottom', x:0}}, cfg); }
  }
  $('ctl').innerHTML = `<div class="bar"><b>Client briefing</b>
    <label>Prepared for <input id="f_for" placeholder="Client name" aria-label="Prepared for"></label><label>Prepared by <input id="f_by" placeholder="Advisor name" aria-label="Prepared by"></label>
    <details><summary>Structures</summary><div class="dd">${j.structures.map(s => `<label><input type="checkbox" data-s="${s.id}" ${st.sel.has(s.id) ? 'checked' : ''}> ${esc(s.name)}</label>`).join('')}</div></details>
    <label><input type="checkbox" id="f_scen" checked> scenario table</label><label><input type="checkbox" id="f_chart" checked> payoff chart</label><label><input type="checkbox" id="f_past" ${st.past ? 'checked' : ''}> past reactions</label>
    <button type="button" id="b_print">Print / save PDF</button><button type="button" class="sec" id="b_dl">Download HTML</button>
    <textarea id="f_note" placeholder="A note to the client (optional) - appears in the briefing" aria-label="Advisor note"></textarea>
    <div class="warn">Review before sending: client communications go through your firm's compliance review. Nothing typed here is saved.</div></div>`;
  const re = () => draw();
  $('f_for').oninput = e => { st.for = e.target.value; re(); }; $('f_by').oninput = e => { st.by = e.target.value; re(); }; $('f_note').oninput = e => { st.note = e.target.value; re(); };
  $('f_scen').onchange = e => { st.scen = e.target.checked; re(); }; $('f_chart').onchange = e => { st.chart = e.target.checked; re(); }; $('f_past').onchange = e => { st.past = e.target.checked; re(); };
  d.querySelectorAll('[data-s]').forEach(c => c.onchange = () => { c.checked ? st.sel.add(c.dataset.s) : st.sel.delete(c.dataset.s); re(); });
  $('b_print').onclick = () => window.print();
  $('b_dl').onclick = async () => {                                     // a static copy: charts become images, the control bar is left out
    const doc = $('doc').cloneNode(true);
    for(const id of ['c_pay', 'c_past']){ const el = $(id); if(!el || !window.Plotly) continue;
      try { const url = await Plotly.toImage(el, {format:'png', width:el.clientWidth * 2, height:el.clientHeight * 2}); const im = d.createElement('img'); im.src = url; im.alt = el.getAttribute('aria-label'); im.style.width = '100%';
        const t = doc.querySelector('#' + id); t.replaceWith(im); } catch(e){} }
    const html = '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + esc(d.title) + '</title>' +
      '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Serif:wght@600&display=swap"><style>' + d.querySelector('style').textContent +
      ':root{--acc:' + getComputedStyle(d.documentElement).getPropertyValue('--acc') + '}<\/style><\/head><body><main>' + doc.innerHTML + '<\/main><\/body><\/html>';
    const a = d.createElement('a'); a.href = URL.createObjectURL(new Blob([html], {type:'text/html'})); a.download = j.ticker + '_earnings_hedge_briefing.html'; a.click();
  };
  draw();
  if(!window.Plotly){ const t = setInterval(() => { if(window.Plotly){ clearInterval(t); draw(); } }, 200); }
}
function hedgeBriefOpen(){
  const T = window.__TENANT || {};
  const data = {j: HG, sel: [...HON], built: new Date().toISOString(), tenant: {firm: T.firm || '', logo: T.logo || '', accent: T.accent || '', mode: T.mode || 'master'}};
  const html = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + esc(HG.ticker) + ' earnings hedge briefing</title>' +
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Serif:wght@500;600&display=swap"><style>' + CB_CSS + '</style></head>' +
    '<body><div id="ctl" class="noprint"></div><main id="doc"></main><script src="https://cdn.plot.ly/plotly-2.27.0.min.js"><\/script><script>(' + cbRender.toString() + ')(' +
    JSON.stringify(data).replace(/</g, '\\u003c') + ');<\/script></body></html>');
  const w = window.open('', '_blank');
  if(w){ w.document.open(); w.document.write(html); w.document.close(); return; }
  // pop-ups blocked: the same briefing in a full-screen panel on this page (its own print / download buttons work inside the frame)
  const ov = document.createElement('div');
  ov.style.cssText = 'position:fixed;inset:0;z-index:99999;background:rgba(15,25,32,.55);display:flex;flex-direction:column';
  ov.innerHTML = '<div style="display:flex;justify-content:flex-end;padding:6px 10px;background:#16222B"><button type="button" style="font:inherit;font-weight:700;border:0;border-radius:6px;padding:6px 14px;background:#EEF3F5;color:#14212B;cursor:pointer">Close briefing</button></div>';
  const fr = document.createElement('iframe'); fr.title = 'Client briefing'; fr.style.cssText = 'flex:1;border:0;width:100%;background:#E9EEF0'; fr.srcdoc = html;
  ov.append(fr); document.body.append(ov);
  const onKey = e => { if(e.key === 'Escape') close(); }, close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
  ov.querySelector('button').onclick = close; document.addEventListener('keydown', onKey);
}
function drawPast(){
  const j = HG; if(!j || !j.past.length || !$('hpast') || !window.Plotly) return;
  const P = j.past.slice().reverse(), x = P.map(p => p.session), im = j.implied_move, f2 = v => (v > 0 ? '+' : '') + (+v).toFixed(2) + '%';
  const lbl = P.map(p => `report ${p.date} (${p.when === 'amc' ? 'after close' : p.when === 'bmo' ? 'before open' : p.when})<br>EPS ${p.eps == null ? '?' : p.eps} vs ${p.est == null ? '?' : p.est}`);
  Plotly.react('hpast', [
    {x, y: P.map(p => p.gap), type:'bar', name:'gap at the open', marker:{color:'rgba(95,110,120,.45)'}, text: lbl, textposition:'none', hovertemplate:'%{x}<br>gap <b>%{y:+.2f}%</b><br>%{text}<extra></extra>'},
    {x, y: P.map(p => p.day), type:'bar', name:'close vs before', marker:{color: P.map(p => p.day >= 0 ? '#1B7A6E' : '#9C2F23')}, text: P.map(p => f2(p.day)), textposition:'outside', hovertemplate:'%{x}<br>close <b>%{y:+.2f}%</b><extra></extra>'}],
    {barmode:'group', bargap:0.35, margin:{l:50, r:14, t:14, b:40}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', hovermode:'closest',
     xaxis:{type:'category', title:'reaction session', gridcolor:'#EEF1F3'}, yaxis:{title:'move (%)', ticksuffix:'%', gridcolor:'#EEF1F3', zeroline:true, zerolinecolor:'#9AA7B0',
       range:[-1.25 * Math.max(im, ...P.map(p => Math.abs(p.day)), ...P.map(p => Math.abs(p.gap))), 1.25 * Math.max(im, ...P.map(p => Math.abs(p.day)), ...P.map(p => Math.abs(p.gap)))]},
     shapes:[im, -im].map(v => ({type:'line', xref:'paper', x0:0, x1:1, y0:v, y1:v, line:{width:1.5, dash:'dash', color:'#B7791F'}})),
     annotations:[{xref:'paper', x:1, y:im, yanchor:'bottom', xanchor:'right', showarrow:false, text:'implied now ±' + im.toFixed(1) + '%', font:{size:11, color:'#8A5A00'}}],
     legend:{orientation:'h', y:1.02, yanchor:'bottom', x:0, xanchor:'left'}}, {displaylogo:false, responsive:true});
}
function drawHedge(){
  const j = HG; if(!j || !$('hchart') || !window.Plotly) return;
  const PAL = ['#1B7A6E', '#B7791F', '#2F5D9C', '#9C2F23', '#6B4C9A', '#3D8B37', '#C25E00', '#00838F', '#7A5200'];
  const tr = [{x: j.grid, y: j.unhedged.curve, mode:'lines', name:'unhedged', line:{width:2, dash:'dash', color:'#5F6E78'}, hovertemplate:'$%{x:.2f}: %{y:$,.0f}<extra>unhedged</extra>'}];
  j.structures.forEach((s, i) => { if(HON.has(s.id)) tr.push({x: j.grid, y: s.curve, mode:'lines', name: s.name, line:{width:2.6, color: PAL[i % PAL.length]}, hovertemplate:'$%{x:.2f}: %{y:$,.0f}<extra>' + s.name + '</extra>'}); });
  const im = j.implied_move / 100, sh = [-1, 1].map(m => ({type:'rect', xref:'x', yref:'paper', x0: j.spot, x1: j.spot * (1 + m * im), y0:0, y1:1, fillcolor:'rgba(183,121,31,.07)', line:{width:0}}));
  Plotly.react('hchart', tr, {margin:{l:70, r:14, t:10, b:44}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', hovermode:'x unified', shapes: sh.concat([{type:'line', xref:'x', yref:'paper', x0: j.spot, x1: j.spot, y0:0, y1:1, line:{width:1, color:'#9AA7B0'}}]),
    xaxis:{title: j.ticker + ' at expiry ($) - shaded = ±1 implied move', gridcolor:'#EEF1F3'}, yaxis:{title:'position P&L', gridcolor:'#EEF1F3', zeroline:true, zerolinecolor:'#9AA7B0', tickprefix:'$'},
    legend:{orientation:'h', y:1.02, yanchor:'bottom', x:1, xanchor:'right'}}, {displaylogo:false, responsive:true});
}
async function runHedge(hb){
  if(busy) return; busy = true; showErr('');
  $('res').innerHTML = '<div class="busy">Pricing the chain…</div>';
  try { const j = await post('/api/ask', {hedge: hb}); if(j.error){ $('res').innerHTML = ''; showErr(j.error); return; } showHedge(j); }
  catch(e){ $('res').innerHTML = ''; showErr('Could not price: ' + e.message); }
  finally { busy = false; }
}
function showHedge(j){
  HG = j; R = null; $('edPanel').hidden = true;
  const first = j.structures.find(s => s.group === 'income' && s.id === 'cc1') || j.structures[0], col = j.structures.find(s => s.id === 'zc');
  HON = new Set([first && first.id, col && col.id].filter(Boolean)); renderHedge();
}
// ---- POOLED EARNINGS PANEL (2026-10-21): the same earnings-day question across every top-400 report since 2019 ----
let PR = null;
function renderPooled(){
  const j = PR, H = j.horizons, f = (v, d = 2) => v == null ? '&mdash;' : (v > 0 ? '+' : '') + (+v).toFixed(d) + '%', pc = v => v == null ? '&mdash;' : v.toFixed(0) + '%';
  PU = null;
  let h = notScoredBanner((j.study && (j.study.reason || j.study.error)) || 'A pooled earnings panel mixes many companies. The Honest check scores one series at a time, so this result is not scored.');
  h += `<div class="panel"><div class="desc">${esc(j.desc)}</div>
    <div class="meta"><b>${j.n.events}</b> report days from <b>${j.n.names}</b> companies in <b>${j.n.weeks}</b> distinct weeks, out of ${j.n.base.toLocaleString()} earnings sessions
      (${j.panel.names} names, ${esc(j.panel.first)} to ${esc(j.panel.last)}) &middot; on the report day itself the close finished a median ${f(j.day.oc_med)} from the open (every report: ${f(j.day.base_oc_med)})
      ${j.n.top_week ? `&middot; busiest week ${esc(j.n.top_week.week)}: ${j.n.top_week.n} events` : ''} &middot; panel built ${esc(j.built)}</div>
    ${j.live.length ? `<div class="warn"><b>On the latest session in the panel (${esc(j.live[0].d)}):</b> ${j.live.map(e => `${esc(e.t)} opened ${f(e.gap, 1)}, closed ${f(e.day, 1)}`).join(' &middot; ')} - no forward returns yet.</div>` : ''}
    ${j.n.events < 10 ? `<div class="note"><b>Rare event:</b> ${j.n.events} report day${j.n.events === 1 ? '' : 's'}. Every one is listed below; reads are leans, not tests.</div>` : ''}
    <div class="tw" style="margin-top:8px"><table><thead><tr><th>After</th><th>Beat SPY</th><th>Normal</th><th>Median vs SPY</th><th>Normal</th><th>Up (raw)</th><th>Normal</th><th>Median raw</th><th>Events &middot; names &middot; weeks</th><th>p</th><th>Read</th></tr></thead><tbody>` +
    H.map(k => { const x = j.truth[k] || {}; return `<tr><td><b>+${k}d</b></td><td><b>${pc(x.up)}</b></td><td>${pc(x.bup)}</td><td class="${cl(x.med)}"><b>${f(x.med)}</b></td><td>${f(x.bmed)}</td>
      <td>${pc(x.raw_up)}</td><td>${pc(x.raw_bup)}</td><td class="${cl(x.raw_med)}">${f(x.raw_med)}</td><td>${x.n} &middot; ${x.names} &middot; ${x.weeks}</td><td>${x.p}</td><td>${vchip(x)}</td></tr>`; }).join('') +
    `</tbody></table></div><div class="note">${esc(j.base_note)} Tested (solid) = p &lt; 0.10 and a gap of 5+ points vs normal; lean (dashed) = the direction, untested. Several names reporting in one week are not independent events - the names and weeks counts show the real breadth behind each number.</div></div>`;
  h += `<div class="bact"><button type="button" id="rpt">Full report (PDF)</button><span class="meta">every table, the chart and the full event list, ready to save as a PDF</span></div>`;
  h += `<div class="panel"><h2>Median return after the report day, vs SPY</h2><div id="pchart" class="chart" style="height:300px" role="img" aria-label="Median market-relative return after the signal report days versus every report day"></div></div>`;
  if(j.years.length) h += `<div class="panel"><h2>By year (+${j.featured}d vs SPY)</h2><div class="tw"><table><thead><tr><th>Year</th><th>Events</th><th>Scored</th><th>Beat SPY</th><th>Median vs SPY</th></tr></thead><tbody>` +
    j.years.map(y => `<tr><td>${esc(y.y)}</td><td>${y.n}</td><td>${y.scored}</td><td>${pc(y.up)}</td><td class="${cl(y.med)}">${f(y.med)}</td></tr>`).join('') + `</tbody></table></div></div>`;
  h += `<div class="panel"><h2>Every event (most recent first${j.events.length >= 80 ? ', latest 80' : ''})</h2><div class="tw" style="max-height:460px;overflow:auto"><table><thead><tr><th>Company</th><th>Report session</th><th>Gap</th><th>Close</th><th>Close vs open</th>${H.map(k => `<th>+${k}d vs SPY</th>`).join('')}</tr></thead><tbody>` +
    j.events.map(e => `<tr><td><a href="name_report.html?t=${encodeURIComponent(e.t)}" target="_blank" rel="noopener"><b>${esc(e.t)}</b></a><span class="s">${esc(e.sector)}</span></td><td>${esc(e.d)}<span class="s">${e.when === 'amc' ? 'after-close report' : e.when === 'bmo' ? 'before-open report' : esc(e.when)}</span></td>
      <td class="${cl(e.gap)}">${f(e.gap, 1)}</td><td class="${cl(e.day)}"><b>${f(e.day, 1)}</b></td><td class="${cl(e.oc)}">${f(e.oc, 1)}</td>${H.map(k => `<td class="${cl(e.x[k])}">${f(e.x[k], 1)}</td>`).join('')}</tr>`).join('') +
    `</tbody></table></div><div class="note">Gap = the report session's open vs the prior close; close = vs the prior close; returns after run from the report session's close. Yahoo daily bars (adjusted for the forward returns).</div></div>`;
  $('res').innerHTML = h; $('rpt').onclick = printReport;
  if(window.Plotly){ const xs = H.map(k => '+' + k + 'd');
    Plotly.react('pchart', [{x: xs, y: H.map(k => (j.truth[k] || {}).med), type:'bar', name:'signal report days', marker:{color:'#1B7A6E'}},
      {x: xs, y: H.map(k => (j.truth[k] || {}).bmed), type:'bar', name:'every report day', marker:{color:'rgba(95,110,120,.4)'}}],
      {barmode:'group', margin:{l:52, r:14, t:10, b:36}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', yaxis:{title:'median vs SPY', ticksuffix:'%', gridcolor:'#EEF1F3', zerolinecolor:'#9AA7B0'},
       legend:{orientation:'h', y:1.02, yanchor:'bottom', x:1, xanchor:'right'}}, {displaylogo:false, responsive:true}); }
}
// ---- INTRADAY (Brad 2026-10-29): "QQQ down 1.3% after 3 hours of trading - the rest of the session and the days forward" ----
let IR = null;
function renderIntraday(){
  const j = IR, s = j.spec, f = (v, d = 2) => v == null ? '&mdash;' : (v > 0 ? '+' : '') + (+v).toFixed(d) + '%', pc = v => v == null ? '&mdash;' : (+v).toFixed(0) + '%';
  const CP = ['10:00','10:30','11:00','11:30','12:00','12:30','13:00','13:30','14:00','14:30','15:00','15:30'];
  const t = j.today, c = j.close, pv = v => v == null ? '&mdash;' : v < 0.001 ? '&lt;0.001' : (+v).toFixed(3);
  let h = notScoredBanner((j.study && (j.study.reason || j.study.error)) || 'An intraday checkpoint uses half-hour bars. The Honest check scores daily episodes, so this result is not scored.');
  h += `<div class="panel"><h2>Ask it differently</h2><div class="bact" style="flex-wrap:wrap;gap:8px">
      <label>Ticker <input id="iTk" value="${esc(s.ticker)}" size="6"></label>
      <label>At <select id="iAt">${CP.map(x => `<option${x === s.at ? ' selected' : ''}>${x}</option>`).join('')}</select> ET</label>
      <label><select id="iSd"><option value="down"${s.side === 'down' ? ' selected' : ''}>down</option><option value="up"${s.side === 'up' ? ' selected' : ''}>up</option></select> at least
        <input id="iPc" type="number" step="0.1" min="0" value="${s.pct}" style="width:64px">%</label>
      <label>from <select id="iRf"><option value="pc"${s.ref === 'pc' ? ' selected' : ''}>the prior close</option><option value="open"${s.ref === 'open' ? ' selected' : ''}>the open</option></select></label>
      <label>and &ge; <input id="iOh" type="number" step="0.1" min="0" value="${s.offhi != null ? s.offhi : ''}" style="width:58px">% below the session high</label>
      <label>and &ge; <input id="iOl" type="number" step="0.1" min="0" value="${s.offlo != null ? s.offlo : ''}" style="width:58px">% above the session low</label>
      <label>since <input id="iSt" type="date" value="${esc(s.start || '')}"></label>
      <button type="button" id="iGo">Re-run</button></div>
      <div class="meta">Built-in panels: QQQ, SPY, IWM, DIA, SMH, XLK, XLF, XLE, TLT, GLD &middot; IBKR 30-min bars since 2020 &middot; panel through ${esc(j.panel.last)} (built ${esc(j.built)})</div></div>`;
  h += `<div class="panel"><div class="desc">${esc(j.desc)}</div>
    <div class="meta"><b>${j.n.events}</b> signal days out of ${j.n.base.toLocaleString()} full sessions (${esc(j.panel.first)} to ${esc(j.panel.last)}) &middot; ${j.n.recent30} in the last 30 sessions</div>`;
  if(t && !t.pending) h += `<div class="${t.met ? 'warn' : 'note'}"><b>Today (${esc(t.d)}):</b> ${esc(s.ticker)} ${f(t.mv)} at ${esc(s.at)} vs ${s.ref === 'open' ? 'the open' : 'the prior close'}${t.off_hi != null && s.offhi != null ? ', ' + f(t.off_hi) + ' vs its session high' : ''}${t.off_lo != null && s.offlo != null ? ', ' + f(t.off_lo) + ' vs its session low' : ''} &mdash; condition <b>${t.met ? 'MET' : 'not met'}</b>. ${esc(t.src)}; its path since ${esc(s.at)} is the black line on the chart.</div>`;
  else if(t && t.pending) h += `<div class="note"><b>Today (${esc(t.d)}):</b> no ${esc(s.at)} print yet (${esc(t.src)}).</div>`;
  h += `<div class="tw" style="margin-top:8px"><table><thead><tr><th>${esc(s.at)} &rarr; close</th><th>Finished higher</th><th>Normal</th><th>Median</th><th>Normal</th><th>25th / 75th</th><th>Days</th><th>p</th><th>Read</th></tr></thead><tbody>
    <tr><td><b>Rest of the session</b></td><td><b>${pc(c.up)}</b></td><td>${pc(c.bup)}</td><td class="${cl(c.med)}"><b>${f(c.med)}</b></td><td>${f(c.bmed)}</td><td>${f(c.p25)} / ${f(c.p75)}</td><td>${c.n}</td><td>${pv(c.p)}</td><td>${vchip(c)}</td></tr></tbody></table></div>
    <div class="meta">After ${esc(s.at)}: the median further low was ${f(j.ext.low_med)} (10th pct ${f(j.ext.low_p10)}); the median best bounce ${f(j.ext.high_med)} (90th pct ${f(j.ext.high_p90)}) &mdash; both from the ${esc(s.at)} price.</div></div>`;
  h += `<div class="panel"><h2>The rest of the session &mdash; every signal day from ${esc(s.at)}</h2><div id="ichart" class="chart" style="height:340px" role="img" aria-label="Intraday paths from the checkpoint to the close on every signal day, with the median and every day's median"></div>
    <div class="tw"><table><thead><tr><th>By</th>${j.rest.map(r => `<th>${esc(r.t)}</th>`).join('')}</tr></thead><tbody>
      <tr><td>Median (signal)</td>${j.rest.map(r => `<td class="${cl(r.med)}">${f(r.med)}</td>`).join('')}</tr>
      <tr><td>Median (every day)</td>${j.rest.map(r => `<td>${f(r.bmed)}</td>`).join('')}</tr>
      <tr><td>Higher than at ${esc(s.at)}</td>${j.rest.map(r => `<td>${pc(r.up)}</td>`).join('')}</tr>
      <tr><td>Every day</td>${j.rest.map(r => `<td>${pc(r.bup)}</td>`).join('')}</tr></tbody></table></div></div>`;
  h += `<div class="panel"><h2>Days forward</h2><div class="tw"><table><thead><tr><th>After</th><th>Up (from the close)</th><th>Normal</th><th>Median</th><th>Normal</th><th>Episodes</th><th>p</th><th>Read</th><th>From the ${esc(s.at)} entry: up</th><th>median</th></tr></thead><tbody>` +
    j.fwd.map(x => `<tr><td><b>+${x.h}d</b></td><td><b>${pc(x.up)}</b></td><td>${pc(x.bup)}</td><td class="${cl(x.med)}"><b>${f(x.med)}</b></td><td>${f(x.bmed)}</td><td>${x.n}</td><td>${pv(x.p)}</td><td>${vchip(x)}</td><td>${pc(x.entry_up)}</td><td class="${cl(x.entry_med)}">${f(x.entry_med)}</td></tr>`).join('') +
    `</tbody></table></div><div class="note">Episodes = signal days more than h sessions apart, so overlapping windows are not counted twice.</div></div>`;
  h += `<div class="panel"><h2>Rest of the session by regime</h2><div class="tw"><table><thead><tr><th>Window</th><th>Days</th><th>Finished higher</th><th>Normal</th><th>Median</th><th>Normal</th><th>p</th><th>Read</th></tr></thead><tbody>` +
    j.regimes.map(x => `<tr><td>${esc(x.label)}<span class="s">from ${esc(x.start)}</span></td><td>${x.n}</td><td><b>${pc(x.up)}</b></td><td>${pc(x.bup)}</td><td class="${cl(x.med)}">${f(x.med)}</td><td>${f(x.bmed)}</td><td>${pv(x.p)}</td><td>${vchip(x)}</td></tr>`).join('') + `</tbody></table></div></div>`;
  h += `<div class="panel"><h2>Every signal day (most recent first${j.events.length >= 80 ? ', latest 80' : ''})</h2><div class="tw" style="max-height:420px;overflow:auto"><table><thead><tr><th>Session</th><th>At ${esc(s.at)}</th><th>vs session high</th><th>Rest of day</th><th>Low after</th><th>+1d</th><th>+5d</th><th>+10d</th></tr></thead><tbody>` +
    j.events.map(e => `<tr><td>${esc(e.d)}</td><td class="${cl(e.mv)}">${f(e.mv)}</td><td class="neg">${f(e.off_hi)}</td><td class="${cl(e.rest)}"><b>${f(e.rest)}</b></td><td class="neg">${f(e.lo)}</td><td class="${cl(e.f1)}">${f(e.f1)}</td><td class="${cl(e.f5)}">${f(e.f5)}</td><td class="${cl(e.f10)}">${f(e.f10)}</td></tr>`).join('') +
    `</tbody></table></div><div class="note">${esc(j.base_note)}</div></div>`;
  h += ADVISOR
    ? `<div class="bact"><button type="button" id="irpt">Full report (PDF)</button><span class="meta">the study, ready to save as a PDF</span></div>`
    : `<div class="bact"><button type="button" id="imk">Create trading brief</button><button type="button" class="sec" id="irpt">Full report (PDF)</button><span class="meta">the brief plus every table and chart, ready to save as a PDF</span></div>`;
  $('res').innerHTML = h;
  if($('imk')) $('imk').onclick = makeIntradayBrief;
  $('irpt').onclick = printReport;
  $('iGo').onclick = () => run({intraday: {ticker: $('iTk').value.trim().toUpperCase(), at: $('iAt').value, side: $('iSd').value, pct: Number($('iPc').value) || 0, ref: $('iRf').value, start: $('iSt').value || null, offhi: $('iOh').value === '' ? null : Number($('iOh').value), offlo: $('iOl').value === '' ? null : Number($('iOl').value)}});
  if(window.Plotly){
    const P = j.paths, tr = P.ev.map(e => ({x: P.x, y: e.y, type: 'scatter', mode: 'lines', line: {color: 'rgba(178,34,34,.14)', width: 1}, hoverinfo: 'text', text: P.x.map((x, k) => `${e.d} ${x}: ${e.y[k] == null ? '' : e.y[k].toFixed(2)}%`), showlegend: false}));
    tr.push({x: P.x, y: P.bmed, type: 'scatter', mode: 'lines', name: 'every day (median)', line: {color: '#9AA7B0', width: 2, dash: 'dot'}});
    tr.push({x: P.x, y: P.med, type: 'scatter', mode: 'lines+markers', name: 'signal days (median)', line: {color: '#B22222', width: 3}});
    if(t && !t.pending && t.path) tr.push({x: P.x, y: t.path, type: 'scatter', mode: 'lines+markers', name: 'today', line: {color: '#12303A', width: 3}, connectgaps: false});
    Plotly.react('ichart', tr, {margin: {l: 52, r: 14, t: 10, b: 36}, paper_bgcolor: '#fff', plot_bgcolor: '#fff', yaxis: {title: `from the ${s.at} price`, ticksuffix: '%', gridcolor: '#EEF1F3', zerolinecolor: '#9AA7B0'},
      xaxis: {type: 'category'}, legend: {orientation: 'h', y: 1.02, yanchor: 'bottom', x: 1, xanchor: 'right'}}, {displaylogo: false, responsive: true});
  }
}
// ---- INTRADAY TRADING BRIEF (Brad 2026-10-30: "on the intraday build ... can we get a trading brief or full pdf available like we have for other
// studies? Send it to the desk etc") - the daily brief's house rules: the best TESTED read among the rest of the session and the days forward;
// a read that fails the test gets no size, no structure and no send (Brad 2026-10-15). Same payload shape, so qm_ingest / the terminal take it as is.
function pickIntraday(){
  const j = IR, cands = [{h: 0, x: j.close}].concat(j.fwd.map(x => ({h: x.h, x})));
  let best = null;
  for(const k of cands){ const x = k.x; if(!x || !x.n || x.up == null || x.bup == null) continue;
    const edge = !!x.tested, sc = (edge ? 1e6 : 0) + Math.abs(x.up - x.bup) * Math.sqrt(x.n) - (edge ? x.p * 100 : 0);
    if(!best || sc > best.sc) best = Object.assign({sc, edge}, k); }
  return best;
}
function makeIntradayBrief(){
  if(ADVISOR) return;
  const j = IR, s = j.spec, pk = pickIntraday(); if(!pk){ showErr('Not enough history to build a brief.'); return; }
  const x = pk.x, h = pk.h, long = x.lean === 'up', dir = (x.lean === 'up' || x.lean === 'down') ? (long ? 'long' : 'short') : 'none', passes = false;
  const win = long ? x.up : 100 - x.up, base = long ? x.bup : 100 - x.bup;
  const sz = {kelly: 0, brier: 0, blend: 0, blend_raw: 0, tier: 'skip'};
  const tk = s.ticker, hl = h === 0 ? `${s.at} → close` : `+${h} session${h === 1 ? '' : 's'}`;
  // same session: stop = the 90th-pct run-up (short) / 10th-pct further low (long) after the checkpoint, target = the 25th / 75th-pct rest of day.
  // A multi-day hold has no daily paths in the intraday panel: house exits and the time stop.
  const stop = h === 0 ? (long ? j.ext.low_p10 : j.ext.high_p90) : null, target = h === 0 ? (long ? x.p75 : x.p25) : null;
  const recent = j.regimes.filter(g => ['Tariffs Apr 2025', 'Q4 2025', 'Iran War 2026'].includes(g.label) && g.n && g.up != null && g.bup != null);
  const against = h === 0 && dir !== 'none' ? recent.filter(g => (long ? g.up - g.bup : g.bup - g.up) < 0) : [];
  const td = j.today, live = !!(td && !td.pending && td.met), pc = v => v == null ? '&mdash;' : (+v).toFixed(0) + '%';
  const ideas = [];
  ideas.push(`<b>Not scored by the Honest check.</b> An intraday checkpoint uses half-hour bars. The check scores daily episodes, so nothing here is sized.`);
  ideas.push(`The checkpoint reading is still shown: ${x.n} signal days, ${pc(x.up)} finished higher vs ${pc(x.bup)} normally (p ${pvF(x.p)}). That is a description, not a size.`);
  const B = {v: 1, mode: 'intraday', created: new Date().toISOString(), question: $('q').value.trim() || j.desc, ticker: tk, kind: 'single', desc: j.desc, spec: s,
    honest: {scored: false, action: 'none', reason: 'Intraday checkpoint studies are not scored by the daily Honest check.'},
    horizon: h, horizon_label: h === 0 ? s.at + ' to close' : '+' + h + 'd', direction: dir, verdict: x.read, tested: !!x.tested,
    now: {on: live, date: td ? td.d : null, move: td && !td.pending ? td.mv : null},
    stats: {up: x.up, base: x.bup, n: x.n, p: x.p, med: x.med, bmed: x.bmed, p25: x.p25, p75: x.p75, episodes: j.n.events},
    sizing: Object.assign({}, sz), risk: {stop_pct: stop, target_pct: target, time_stop: h, exit: h === 0 ? 'market-on-close' : h + ' sessions'},
    ext: j.ext, regimes: j.regimes.map(g => ({label: g.label, start: g.start, n: g.n, up: g.up, bup: g.bup, med: g.med, p: g.p, read: g.read})),
    regime_flag: against.map(g => g.label), ideas: ideas.map(z => z.replace(/<[^>]+>/g, '')),
    path: {x: j.paths.x, median: j.paths.med, normal: j.paths.bmed}};
  window.QM_BRIEF = B;
  const dl = dir === 'long' ? 'Long' : dir === 'short' ? 'Short' : 'No trade';
  let hh = `<div class="brief" id="brief"><div class="bh"><h2>${esc(tk)} &middot; ${h === 0 ? 'same-session (' + esc(s.at) + ' to the close)' : h + '-session'} brief</h2><span class="dir ${dir}">${dl}${dir !== 'none' && !passes ? ' (lean)' : ''}</span>${vchip(x)}
      <span class="meta" style="margin-left:auto">AlphaQuery Query Machine &middot; ${new Date().toLocaleString('en-US', {dateStyle:'medium', timeStyle:'short'})}</span></div>
    <div class="meta"><b>Question:</b> ${esc(B.question)}<br><b>Tested as:</b> ${esc(j.desc)} &middot; ${live ? `<b>condition met today</b> (${esc(td.d)}, ${pct(td.mv)} at ${esc(s.at)})` : td && !td.pending ? 'not met today' : 'no checkpoint print yet today'}</div>
    <div class="kp">
      <div><span>Odds, ${esc(hl)}</span><b>${win.toFixed(0)}% vs ${base.toFixed(0)}%</b><span>${dir === 'short' ? 'down' : 'up'} vs normal &middot; n${x.n} &middot; p ${pvF(x.p)}</span></div>
      <div><span>Expected move (median)</span><b class="${cl(x.med)}">${pct(x.med, 2)}</b><span>normal ${pct(x.bmed, 2)}</span></div>
      <div><span>Range (25th / 75th)</span><b>${pct(x.p25, 2)} / ${pct(x.p75, 2)}</b><span>across ${x.n} signal days</span></div>
      <div><span>Stop / target</span><b>${stop == null ? 'house' : pct(stop, 1)} / ${target == null ? 'house' : pct(target, 1)}</b><span>${h === 0 ? (long ? '10th-pct further low' : '90th-pct run-up') + ' / ' + (long ? '75th' : '25th') + '-pct close' : 'no intraday path past the day'}</span></div>
      <div><span>Desk size (Brier)</span><b>${sz.blend}%</b><span>of NAV &middot; Brier ${sz.brier}% &middot; Kelly ${sz.kelly}% (ref.)</span></div>
      <div><span>Exit</span><b>${h === 0 ? 'the close' : h + ' sessions'}</b><span>${h === 0 ? 'market-on-close' : 'time stop'} &middot; entry at the ${h === 0 ? esc(s.at) + ' print' : 'signal close'}</span></div>
    </div>
    ${against.length ? `<div class="warn">&#9888; Recent regime disagrees: ${against.map(g => `${esc(g.label)} ${pc(g.up)} vs ${pc(g.bup)} (n${g.n})`).join(' &middot; ')}.</div>` : ''}
    ${h === 0 ? '<div id="ibchart" class="chart" style="height:320px"></div>' : ''}
    <h3 style="font-size:14px;margin:14px 0 4px">Trade ideas</h3><ul class="ideas">${ideas.map(z => `<li>${z}</li>`).join('')}</ul>
    <h3 style="font-size:14px;margin:14px 0 4px">Rest of the session by regime window</h3><div class="tw"><table><thead><tr><th>Window</th><th>Days</th><th>Finished higher</th><th>Normal</th><th>Median</th><th>Read</th></tr></thead><tbody>` +
    j.regimes.map(g => `<tr><td>${esc(g.label)}</td><td>${g.n}</td><td>${pc(g.up)}</td><td>${pc(g.bup)}</td><td class="${cl(g.med)}">${pct(g.med, 2)}</td><td>${vchip(g)}</td></tr>`).join('') +
    `</tbody></table></div>
    <div class="note">Research, not an order. Not scored by the Honest check, so the desk size is 0. The numbers above describe the checkpoint; they are not a size.</div>
    <div class="bact"><button type="button" id="send">Send to the trading desk</button><button type="button" class="sec" id="prn">Full report (PDF)</button><button type="button" class="sec" id="dlj">Download brief (JSON)</button></div>
    <div class="sent" id="sent"></div></div>`;
  $('briefWrap').innerHTML = hh;
  if(h === 0 && window.Plotly && $('ibchart')) Plotly.react('ibchart', [
      {x: j.paths.x, y: j.paths.bmed, type: 'scatter', mode: 'lines', name: 'every day (median)', line: {color: '#9AA7B0', width: 2, dash: 'dot'}},
      {x: j.paths.x, y: j.paths.med, type: 'scatter', mode: 'lines+markers', name: 'signal days (median)', line: {color: long ? '#0F6B5F' : '#9C2F23', width: 3}}].concat(
      td && !td.pending && td.path ? [{x: j.paths.x, y: td.path, type: 'scatter', mode: 'lines+markers', name: 'today', line: {color: '#12303A', width: 3}}] : []),
    {margin: {l: 52, r: 14, t: 10, b: 36}, paper_bgcolor: '#fff', plot_bgcolor: '#fff', yaxis: {title: `from the ${s.at} price`, ticksuffix: '%', gridcolor: '#EEF1F3', zerolinecolor: '#9AA7B0'},
     xaxis: {type: 'category'}, legend: {orientation: 'h', y: 1.02, yanchor: 'bottom', x: 1, xanchor: 'right'}}, {displaylogo: false, responsive: true});
  if(!passes){ $('send').disabled = true; $('send').title = 'Not scored by the Honest check'; }
  $('prn').onclick = printReport;
  $('dlj').onclick = () => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(B, null, 1)], {type:'application/json'})); a.download = `qm_brief_${tk.replace(/[^A-Z0-9]/g, '')}_${s.at.replace(':', '')}_${h}d.json`; a.click(); };
  $('send').onclick = async () => {
    $('send').disabled = true; $('sent').textContent = 'Sending…';
    const r = await post('/api/brief', {brief: B}).catch(e => ({error: e.message}));
    if(r.ok){ $('sent').innerHTML = `<b>Sent.</b> Brief <code>${esc(r.id)}</code> is queued for the desk; it appears on the trading terminal at the next hourly pass. Nothing is placed until you say so.`; }
    else { $('send').disabled = false; $('sent').innerHTML = `<span class="neg">${esc(r.error || 'Not sent.')}</span>`; }
  };
  $('brief').scrollIntoView({behavior:'smooth', block:'start'});
}
// ---- FULL REPORT PDF (Brad 2026-10-22): the whole result - brief, every table, every chart incl. the forward paths of each occurrence ----
const RPT_CHARTS = ['chart', 'rchart', 'dbars', 'dchart', 'bchart', 'pchart', 'ichart', 'ibchart', 'rvchart', 'rvdays', 'rvscat', 'qmscat'];
function rptHeader(){
  const q = $('q').value.trim(), now = new Date().toLocaleString('en-US', {dateStyle:'long', timeStyle:'short'});
  let what = '', meta = '';
  if(R){ what = R.desc; meta = `${esc(R.spec.ticker)} &middot; ${R.n.episodes} episodes (${R.n.signal_days} signal days) in ${R.n.sessions.toLocaleString()} sessions &middot; ${esc(R.history.window_first)} to ${esc(R.history.window_last)} &middot; entry at the ${R.entry === 'open' ? 'signal-day open' : 'signal close'} &middot; ${esc(R.source)}`; }
  else if(IR){ what = IR.desc; meta = `${esc(IR.spec.ticker)} &middot; ${IR.n.events} signal days out of ${IR.n.base.toLocaleString()} full sessions (${esc(IR.panel.first)} to ${esc(IR.panel.last)}) &middot; checkpoint ${esc(IR.spec.at)} ET vs ${IR.spec.ref === 'open' ? 'the open' : 'the prior close'} &middot; IBKR 30-min RTH bars; days forward from the adjusted daily store`; }
  else if(PR){ what = PR.desc; meta = `${PR.n.events} report days from ${PR.n.names} companies in ${PR.n.weeks} weeks &middot; ${PR.n.base.toLocaleString()} earnings sessions in the panel (${esc(PR.panel.first)} to ${esc(PR.panel.last)})`; }
  if(R && FOCUS) meta += `<br><b>Focus window: ${esc(FOCUS.label)}</b> (from ${esc(FOCUS.start)}) &mdash; every figure uses that window alone; compared with everything before it (${esc(OLDR.history.window_first)} to ${esc(OLDR.history.window_last)})`;
  return `<div class="rpt-head"><h1>Query Machine report</h1>${q ? `<div class="q"><b>Question:</b> ${esc(q)}</div>` : ''}<div class="q"><b>Tested as:</b> ${esc(what)}</div>
    <div class="m">${meta}<br>Generated ${esc(now)} &middot; AlphaQuery research</div></div>`;
}
function rptFooter(){
  return `<div class="rpt-foot">Research, not an order or a recommendation. Episodes are signal days more than the episode gap apart; up % and medians use independent episodes and are compared with every session in the same window. The house chip needs at least 10 episodes, a gap of 5+ points and p &lt; 0.10 (or a payoff pass at that size). The honest check is the one that can call an edge: it also wants the holdout to agree, the regimes with a real sample to agree, and a q-value at or under 0.20. An episode counts in the regime of its event date. Past episodes do not guarantee future results. Prices: Yahoo / IBKR daily bars as noted.</div>`;
}
function rptLayout(on){
  if(!window.Plotly) return;
  RPT_CHARTS.forEach(id => { const el = $(id); if(!el || !el.data) return;
    if(on) Plotly.relayout(el, {width: 680, height: id === 'chart' ? 440 : ((el._fullLayout || {}).height || 420), autosize: false});
    else Plotly.relayout(el, {autosize: true, width: null}).then(() => Plotly.Plots.resize(el)); });
}
function printReport(){
  if(!R && !PR && !IR) return;
  if(R && !$('brief')) makeBrief();                                  // the brief leads the report
  else if(!R && IR && !$('brief')) makeIntradayBrief();
  $('rptHead').innerHTML = rptHeader(); $('rptFoot').innerHTML = rptFooter();
  rptLayout(true);
  setTimeout(() => window.print(), 450);
}
window.addEventListener('beforeprint', () => { if(CLIENT){ rptLayout(true); return; } if(R || PR || IR){ if(R && !$('brief')) makeBrief(); else if(!R && IR && !$('brief')) makeIntradayBrief(); $('rptHead').innerHTML = rptHeader(); $('rptFoot').innerHTML = rptFooter(); rptLayout(true); } });
window.addEventListener('afterprint', () => { rptLayout(false); if(CLIENT){ CLIENT = false; document.body.classList.remove('qm-client'); } });
const PASSES = x => !!x && !!(x.tested || x.pays);
const vchip = x => !x || !x.read ? '' : `<span class="chip ${x.lean === 'up' ? 'up' : x.lean === 'down' ? 'dn' : 'no'}${PASSES(x) ? '' : ' lean'}" title="${x.tested ? 'House test: at least 10 episodes, p < 0.10 and a gap of 5+ points. The honest check is the panel below.' : x.pays ? 'Payoff pass, at least 10 episodes: the median beats the same condition at p < 0.10' : 'Lean: the direction the episodes point. A small sample is not an edge.'}">${esc(x.read)}</span>`;
const arrow = x => !x || !x.lean || x.lean === 'none' || x.lean === 'flat' ? '' : (x.lean === 'up' ? '&#9650;' : '&#9660;') + (PASSES(x) ? '' : '<span style="font-size:10px">?</span>');
const payVs = x => x.pay.vs === 'every session' ? 'any session' : x.pay.vs === 'the same calendar sessions' ? 'the same calendar sessions' : 'days where it ' + esc(x.pay.vs);
// the odds of a big move, every horizon (Brad 2026-11-10). Display only: it does not change the test result, the size or the send button.
const BIGS = [['up', 'p_up', 'bup', 'up'], ['dn', 'p_dn', 'bdn', 'down'], ['either', 'p_either', 'beither', 'either way']];
const bigHit = (b, k) => Math.abs(b[k[0]] - b[k[2]]) >= 5 && b[k[1]] < 0.10;
function bigHtml(){
  const t = R.truth, H = R.spec.horizons.filter(k => t[k] && t[k].big); if(!H.length) return '';
  const c = (b, k) => { const on = bigHit(b, k); return `<td>${on ? '<b>' : ''}${b[k[0]].toFixed(0)}%${on ? '</b> &#9679;' : ''}<span class="s">vs ${b[k[2]].toFixed(0)}% &middot; p ${pvF(b[k[1]])}</span></td>`; };
  return `<div class="panel"><h2>The odds of a big move</h2><div class="tw"><table><thead><tr><th>Horizon</th><th>A move of at least</th><th>Up that far</th><th>Down that far</th><th>Either way</th><th>Readings</th></tr></thead><tbody>` +
    H.map(k => { const b = t[k].big; return `<tr><td><b>${HL(k)}</b></td><td>${PU ? b.T.toFixed(2) + ' ' + PU : b.T.toFixed(1) + '%'}</td>${BIGS.map(q => c(b, q)).join('')}<td>${b.n}</td></tr>`; }).join('') +
    `</tbody></table></div><div class="note">Finishing higher says nothing about how far. A big move here is at least the size of the largest quarter of this name's ordinary moves over the same span, the same size up and down. &#9679; = 5+ points from normal and p &lt; 0.10. <b>Display only: it does not change the house test, the size or the send button.</b> Three measures across several horizons is many looks: random dates clear at least one about half the time, and big moves in either direction often just reflect a volatile period.</div></div>`;
}
// the payoff test, every horizon: the second way to pass (Brad 2026-11-09)
function payoffHtml(){
  const t = R.truth, H = R.spec.horizons.filter(k => t[k] && t[k].pay); if(!H.length) return `<div class="panel"><h2>The payoff test</h2><div class="note">Not available here: this signal fires too often to draw separate sets of non-overlapping random dates.</div></div>`;
  const short = H.some(k => t[k].pay.short > 0), vs = payVs(t[H[0]]);
  return `<div class="panel"><h2>The payoff test</h2><div class="tw"><table><thead><tr><th>Horizon</th><th>Episodes</th><th>Median after the signal</th><th>Median on random dates</th><th>p</th><th>Result</th></tr></thead><tbody>` +
    H.map(k => { const y = t[k].pay; return `<tr><td><b>${HL(k)}</b></td><td>${y.n}</td><td class="${cl(y.med)}"><b>${pct(y.med, 1)}</b></td><td>${pct(y.cmp, 1)}</td><td>${pvF(y.p)}</td><td>${y.pass ? '<b>Passes</b>' : 'Does not pass'}</td></tr>`; }).join('') +
    `</tbody></table></div><div class="note">The second way to pass. It asks whether the typical result is bigger than on <b>${vs}</b>, using ${H.length ? t[H[0]].pay.sims.toLocaleString() : ''} or so random sets of the same number of non-overlapping dates. A pass needs p &lt; 0.10, two-sided, the median pointing the same way, and at least 10 episodes. Two routes across several horizons raise the chance that one clears by luck. The honest check below is what can call an edge.${short ? ' At least one horizon has too few eligible dates for fully non-overlapping draws.' : ''}</div></div>`;
}

// All History and each named regime, with a holdout and a multiple-testing check. The worker computes it (study_stats.py).
function notScoredBanner(why){
  return `<div class="panel" id="honest"><h2>Honest check <span class="chip no">Not scored</span></h2><p class="ans fail"><b>Not scored by the Honest check.</b> ${esc(why)} Nothing from this result is sized.</p></div>`;
}
function studyHtml(){
  const S = R && R.study;
  if(!S || S.scored === false || S.error){
    const why = (S && (S.reason || S.error)) || 'This result did not go through the daily episode check.';
    return notScoredBanner(why);
  }
  const ACT = {long: 'Long candidate', short: 'Short candidate', neutral: 'Neutral candidate', none: 'No action'};
  const Hn = S.headline || {}, act = Hn.action || 'none';
  const chip = act === 'long' ? 'up' : act === 'short' ? 'dn' : act === 'neutral' ? 'few' : 'no';
  let h = `<div class="panel" id="honest"><h2>Honest check <span class="chip ${chip}">${esc(ACT[act] || act)}</span></h2>`;
  h += `<p class="ans ${act === 'none' ? 'fail' : 'pass'}">${esc(Hn.text || '')}</p>`;
  h += `<div class="note">The event is not a trade. A long or a short candidate means the follow-through cleared the check in that direction. A neutral candidate is a range reading only: a premium-selling spread when the path was reliably narrower, a long-volatility structure when it was reliably wider. No strike is chosen.</div>`;
  for(const block of (S.horizons || [])){
    const ba = block.action || 'none';
    const bc = ba === 'long' ? 'up' : ba === 'short' ? 'dn' : ba === 'neutral' ? 'few' : 'no';
    h += `<h2 style="margin-top:14px">${HL(block.h)} <span class="chip ${bc}">${esc(ACT[ba] || ba)}</span></h2>`;
    h += `<div class="tw"><table><thead><tr><th>Window</th><th>n</th><th>Hit rate</th><th>90% CI</th><th>Median</th><th>Average</th><th>Edge vs normal</th><th>Holdout</th><th>q</th></tr></thead><tbody>`;
    for(const row of block.rows){
      const ci = row.hit_lo == null ? '&mdash;' : `${(+row.hit_lo).toFixed(0)}&ndash;${(+row.hit_hi).toFixed(0)}%`;
      const hit = row.hit == null ? '&mdash;' : `${(+row.hit).toFixed(1)}%`;
      const edge = row.edge == null ? '&mdash;' : `${(+row.edge) > 0 ? '+' : ''}${(+row.edge).toFixed(1)} pts`;
      const eci = row.edge_lo == null ? '' : `<span class="s">${(+row.edge_lo).toFixed(0)} to ${(+row.edge_hi).toFixed(0)}</span>`;
      const qv = row.q == null ? '&mdash;' : (+row.q).toFixed(2);
      const hold = {confirmed: 'agrees', failed: 'disagrees', thin: 'too few', none: 'no gap'}[row.oos.status] || row.oos.status;
      const small = row.small ? ' <span class="chip few">small sample</span>' : '';
      const when = row.start ? esc(row.start) + ' to ' + (row.end ? esc(row.end) : 'present') : 'full sample';
      h += `<tr><td><b title="${esc(row.description || '')}">${esc(row.label)}</b>${small}<span class="s">${when}</span></td><td>${row.n}</td><td><b>${hit}</b></td><td>${ci}</td>` +
        `<td class="${cl(row.med)}">${pct(row.med, 2)}</td><td class="${cl(row.avg)}">${pct(row.avg, 2)}</td><td class="${cl(row.edge)}"><b>${edge}</b>${eci}</td>` +
        `<td>${esc(hold)}<span class="s">${row.oos.kind === 'within-window' ? 'split inside the window' : 'split 2023-01-01'}</span></td>` +
        `<td>${row.q != null && row.q <= 0.2 ? '<b>' + qv + '</b>' : qv}</td></tr>`;
    }
    h += `</tbody></table></div>`;
    if(block.range_rows){
      h += `<div class="tw" style="margin-top:8px"><table><thead><tr><th>Forward range</th><th>n</th><th>Median</th><th>Normal</th><th>Wider than normal</th><th>Holdout</th><th>p</th><th>q</th></tr></thead><tbody>`;
      for(const row of block.range_rows){
        const hit = row.hit == null ? '&mdash;' : `${(+row.hit).toFixed(0)}%`;
        const base = row.base_hit == null ? '&mdash;' : `${(+row.base_hit).toFixed(0)}%`;
        const pv = row.p == null ? '&mdash;' : (+row.p).toFixed(4);
        const qv = row.q == null ? '&mdash;' : (+row.q).toFixed(2);
        const hold = {confirmed: 'agrees', failed: 'disagrees', thin: 'too few', none: 'no gap'}[row.oos.status] || row.oos.status;
        const small = row.small ? ' <span class="chip few">small sample</span>' : '';
        h += `<tr><td><b>${esc(row.label)}</b>${small}</td><td>${row.n}</td><td>${pct(row.med, 2)}</td><td>${pct(row.base_med, 2)}</td><td>${hit} vs ${base}</td><td>${esc(hold)}</td><td>${pv}</td><td>${row.q != null && row.q <= 0.2 ? '<b>' + qv + '</b>' : qv}</td></tr>`;
      }
      h += `</tbody></table></div>`;
      if(block.range_reason) h += `<div class="note">${esc(block.range_reason)}</div>`;
    }
    if(block.reason) h += `<div class="note">${esc(block.reason)}</div>`;
  }
  h += `<div class="note">${esc(S.note || '')}</div>`;
  if(S.regimes && S.regimes.length) h += `<div class="note"><b>Regimes, by event date.</b> ` + S.regimes.map(r => `${esc(r.label)} ${esc(r.start)} to ${r.end ? esc(r.end) : 'present'}`).join(' &middot; ') + `.</div>`;
  return h + `</div>`;
}
// THE ANSWER (2026-10-30 Brad: "the best thing about the query machine is keeping ideas that you think might work out of the PNL ... make it as
// intuitive for the user to ultimately find out"): one block on top - what was tested if the reading looks off, pass / fail on the house test,
// whether every condition earns its place (or a simpler idea carries the evidence), and where the period in progress stands
function answerHtml(){
  const t = R.truth, H = R.spec.horizons, best = pickHorizon(), parts = R.parts || [], fm = R.forming;
  const fx = x => `<b>${x.up.toFixed(0)}%</b> up vs ${x.bup.toFixed(0)}% normally (${x.n} independent episode${x.n === 1 ? '' : 's'}, p ${pvF(x.p)})`;
  const tested = H.filter(k => PASSES(t[k]));
  let s = '';
  if(R.spec.warn) s += `<div class="warn"><b>Check the reading:</b> ${esc(R.spec.warn)}</div>`;
  if(tested.length){ const k = best && tested.includes(best.h) ? best.h : tested[0], x = t[k];
    const oth = tested.filter(z => z !== k).map(HL).join(', ');
    if(x.tested) s += `<p class="ans pass"><b>Passes the house test at ${HL(k)}${x.lean === 'down' ? ' (to the downside)' : ''}:</b> ${fx(x)}; median ${pct(x.med, 1)} vs ${pct(x.bmed, 1)} normally.${oth ? ' Also passes at ' + oth + '.' : ''}</p>`;
    else s += `<p class="ans pass"><b>Passes the payoff test at ${HL(k)}${x.lean === 'down' ? ' (to the downside)' : ''}:</b> median ${pct(x.pay.med, 1)} vs ${pct(x.pay.cmp, 1)} on ${payVs(x)} (p ${pvF(x.pay.p)}). The odds of finishing higher did not pass: ${fx(x)}.${oth ? ' Also passes at ' + oth + '.' : ''}</p>`; }
  else s += `<p class="ans fail"><b>Fails the house test at every horizon &mdash; no trade.</b> ${best ? 'Strongest read: ' + HL(best.h) + ', ' + fx(best.x) + '.' : 'No completed episode yet.'} A house pass needs at least 10 episodes, a gap of 5+ points and p below 0.10, or a median that beats the same condition at p below 0.10.</p>`;
  if(R.study && R.study.headline && !R.study.error){ const Hn = R.study.headline;
    s += `<p class="ans ${Hn.calls_edge ? 'pass' : 'fail'}"><b>Honest check${Hn.horizon == null ? '' : ', ' + HL(Hn.horizon)}:</b> ${esc(Hn.text)}</p>`; }
  else if(R.study && R.study.error) s += `<p class="ans fail"><b>Honest check failed to run:</b> ${esc(R.study.error)}</p>`;
  if(parts.length && best){ const k = best.h;
    const lines = parts.map(p => { const y = p.h[k], a = p.add[k]; if(!y || !y.n || y.up == null) return '';
      return `Without &ldquo;${esc(p.drop)}&rdquo;, the rest alone reads ${fx(y)}${y.tested ? ' &mdash; <b>a tested edge on its own</b>' : ''}. Adding it back ${a.d == null ? 'changes nothing measurable' : 'moves the hit rate ' + (a.d > 0 ? '+' : '') + a.d.toFixed(0) + ' pts'}: ${a.real ? '<b>evidence it matters</b>' : 'not enough evidence it adds anything'} (p ${pvF(a.p)}).`; }).filter(Boolean);
    if(lines.length) s += `<p class="ans"><b>Does every piece matter?</b> ${lines.join(' ')} <span class="s">At ${HL(k)}; every horizon is in the table below.</span></p>`;
    // a simpler version (one condition dropped) that is a TESTED edge at ANY horizon where adding the condition back shows no evidence of helping
    const simpler = parts.map(p => { const ks = H.filter(z => p.h[z] && p.h[z].tested && !(p.add[z] || {}).real).sort((a, b) => p.h[a].p - p.h[b].p); return ks.length ? {p, z: ks[0]} : null; }).filter(Boolean);
    if(simpler.length) s += `<p class="ans pass"><b>&#8594; The simpler idea carries the evidence:</b> ` + simpler.map(({p, z}) => `&ldquo;${esc(p.keep.join(' + '))}&rdquo; on its own is a tested edge at ${HL(z)}: ${fx(p.h[z])}, and adding &ldquo;${esc(p.drop)}&rdquo; does not improve it`).join('; ') +
      `. Test the simpler version as its own idea &mdash; the extra condition is decoration.</p>`;
  }
  const rr = R.rolling;
  if(rr && rr.unit === 'sess'){ const longer = rr.top.filter(x => x.len > rr.now).length;
    s += `<p class="ans live"><b>Today:</b> ${esc(R.spec.ticker)} ${rr.ending_today ? 'came into today' : 'is'} <b>${rr.now} sessions</b> past its last ${esc(rr.mv)} (${esc(rr.last_big)}) &mdash; longer than ${rr.pctile.toFixed(0)}% of the ${rr.count} completed runs on record (median ${rr.median}, longest ${rr.max}). ${rr.now >= rr.max ? '<b>The longest run on record.</b>' : longer < 5 ? `Only ${longer} completed run${longer === 1 ? ' has' : 's have'} gone longer.` : ''}</p>`;
    if(rr.unfinished && rr.today_move != null){ const tm = rr.today_move, hit = rr.big_side === 'up' ? tm >= rr.big_pct : rr.big_side === 'either' ? Math.abs(tm) >= rr.big_pct : tm <= -rr.big_pct;
      s += `<p class="ans live"><b>Today's session is still open</b> (${esc(rr.today)}): ${pct(tm)} so far. ${hit ? `That is already a ${esc(rr.mv)} &mdash; <b>if it closes there, the run ends today</b> and the count above resets to 0 at the close. What usually follows a run ending like this: ask &ldquo;${esc(R.spec.ticker)}'s first ${esc(rr.mv)} after ${Math.max(20, Math.floor(rr.now / 10) * 10)} sessions without one&rdquo;.` : `A close ${rr.big_side === 'up' ? 'at +' + rr.big_pct + '% or better' : rr.big_side === 'either' ? 'beyond ' + rr.big_pct + '% either way' : 'at &minus;' + rr.big_pct + '% or worse'} would end the run today; the count above includes today's unfinished session.`}</p>`; } }
  if(fm){ const per = fm.per, lbl = fm.each.map(e => (e.on ? '&#10003; ' : '&#10007; ') + esc(e.label)).join(' &middot; ');
    if(R.now.on) s += `<p class="ans live"><b>Live: the ${per} that just ended qualifies</b> (${esc(R.now.date)}).</p>`;
    else s += `<p class="ans${fm.on ? ' live' : ''}"><b>This ${per} so far</b> (through ${esc(fm.date)}): ${fm.on ? '<b>qualifies if it closes this way</b>' : 'does not qualify yet'} &mdash; ${lbl}. A ${per} counts only once it is over.</p>`; }
  { let top = null; H.forEach(k => { const b = t[k] && t[k].big; if(b) BIGS.forEach(q => { if(bigHit(b, q) && (!top || Math.abs(b[q[0]] - b[q[2]]) > Math.abs(top.b[top.q[0]] - top.b[top.q[2]]))) top = {k, b, q}; }); });
    if(top) s += `<p class="ans live"><b>The odds of a big move read differently${tested.length ? '' : ', even though the odds of finishing higher do not'}:</b> at ${HL(top.k)}, a move of at least ${PU ? top.b.T.toFixed(2) + ' ' + PU : top.b.T.toFixed(1) + '%'} ${top.q[3]} came ${top.b[top.q[0]].toFixed(0)}% of the time against ${top.b[top.q[2]].toFixed(0)}% normally (${top.b.n} readings, p ${pvF(top.b[top.q[1]])}). <span class="s">Display only; see the panel below.</span></p>`; }
  return `<div class="panel"><h2>The answer</h2>${s}</div>` + bigHtml() + payoffHtml();
}
// each condition dropped in turn, the same test re-run: a row that already shows the read without a condition means that condition is decoration
function partsHtml(){
  const P = R.parts || []; if(!P.length) return '';
  const H = R.spec.horizons, t = R.truth;
  const cell = x => !x || !x.n || x.up == null ? '<td>&mdash;</td>' : `<td><b>${x.up.toFixed(0)}%</b> <span style="color:var(--mut)">vs ${x.bup.toFixed(0)}%</span><span class="s">n${x.n} &middot; p ${pvF(x.p)}${x.tested ? ' &middot; <b>tested</b>' : ''}</span></td>`;
  return `<div class="panel"><h2>Does every piece matter?</h2><div class="tw"><table><thead><tr><th>Test</th>${H.map(k => `<th>${HL(k)}</th>`).join('')}</tr></thead><tbody>` +
    `<tr><td><b>All conditions</b><span class="s">${esc(R.desc)}</span></td>${H.map(k => cell(t[k])).join('')}</tr>` +
    P.map(p => `<tr><td><b>Without</b> &ldquo;${esc(p.drop)}&rdquo;<span class="s">only: ${esc(p.keep.join(' + '))}</span></td>${H.map(k => cell(p.h[k])).join('')}</tr>`).join('') +
    `</tbody></table></div><div class="note">Each row drops one condition and re-runs the same test (independent episodes, the same normal). If a row without a condition already shows the read, that condition is decoration &mdash; the simpler idea is the one to trust. Calendar filters (weekday / month / earnings) always stay in.</div></div>`;
}
// ---- OPTION STRUCTURES (Brad 2026-11-11, ORCL +9%): a fixed menu of defined-risk structures on the delayed CBOE chain at the expiry nearest the
// horizon, scored on every past episode's forward return to that expiry. Directional rows FIT only when that horizon passes the house test in their
// direction; volatility rows are research only. Nothing here sizes or sends: the trading brief does that.
function structuresHtml(){
  const Z = R && R.structures; if(!Z) return '';
  if(Z.error) return `<div class="panel" id="qsPanel"><h2>Option structures</h2><div class="note">${esc(Z.error)}</div></div>`;
  const sg = v => v == null ? '&mdash;' : (v > 0 ? '+' : '') + (+v).toFixed(0) + '%';
  const leg = l => `${l.side === 'buy' ? '+' : '&minus;'}${l.k}${l.type === 'call' ? 'C' : 'P'}`;
  const best = Z.rows.find(r => r.id === Z.best);
  const opts = Z.expiries.map(x => `<option value="${esc(x.e)}"${x.e === Z.expiry ? ' selected' : ''}>${esc(x.e)} &middot; ${x.h} sessions${x.earn ? ' &middot; holds the report' : ''}</option>`).join('');
  const grp = ['Bullish', 'Bearish', 'Long volatility', 'Short volatility'];
  const rowH = r => `<tr${r.id === Z.best ? ' style="background:#EAF6F3"' : ''}><td><b>${esc(r.name)}</b>${r.thin ? ' <span class="chip few" title="a leg with open interest under 50 or a bid/ask wider than 30% of mid">thin</span>' : ''}<div class="s">${r.legs.map(leg).join(' ')} &middot; ${esc(r.why)}</div></td>` +
    `<td>${r.natural >= 0 ? 'debit ' + r.natural.toFixed(2) : 'credit ' + (-r.natural).toFixed(2)}<span class="s">mid ${Math.abs(r.mid).toFixed(2)}</span></td>` +
    `<td>${r.risk.toFixed(2)}<span class="s">${r.risk_pct}% of the stock${r.max_gain == null ? ' &middot; upside open' : ' &middot; max gain ' + r.max_gain.toFixed(2)}</span></td>` +
    `<td>${r.full.win}%<span class="s">weighted ${r.full.tw_win}%</span></td>` +
    `<td class="${r.full.avg > 0 ? 'pos' : r.full.avg < 0 ? 'neg' : ''}"><b>${sg(r.full.avg)}</b><span class="s">weighted ${sg(r.full.tw_avg)} &middot; median ${sg(r.full.med)} &middot; p ${(+r.full.p).toFixed(3)}</span></td>` +
    `<td>${r.recent.n ? r.recent.win + '% &middot; ' + sg(r.recent.avg) : '&mdash;'}<span class="s">${r.recent.n} episode${r.recent.n === 1 ? '' : 's'}</span></td>` +
    `<td>${r.fits ? '<span class="chip up">fits the test</span>' : '<span class="s">' + esc(r.why_not || '') + '</span>'}</td></tr>`;
  const body = grp.map(g => { const rs = Z.rows.filter(r => r.group === g); return rs.length ? `<tr><td colspan="7" style="background:#F4F6F7;font-weight:700">${g}</td></tr>` + rs.map(rowH).join('') : ''; }).join('');
  const t = Z.test || {};
  return `<div class="panel" id="qsPanel"><h2>Option structures &middot; ${esc(Z.ticker)} ${esc(Z.expiry)} (${Z.h} sessions)</h2>
    <p class="ans${best ? ' live' : ''}"><b>${esc(Z.verdict)}</b></p>
    ${Z.read ? `<p class="ans">${esc(Z.read)}</p>` : ''}
    <div class="meta">Stock ${(+Z.spot).toFixed(2)} &middot; CBOE delayed ${esc(Z.asof)} &middot; ${Z.n} past episodes scored (${Z.n_recent} since Oct 30 2023) &middot; ${esc(Z.why)}${Z.event ? ' &middot; next report ' + esc(Z.event.date) + ' (' + esc(Z.event.when) + ')' : ''}
      &nbsp; <label>Expiry <select id="qsExp">${opts}</select></label></div>
    <div class="tw"><table><thead><tr><th>Structure</th><th>Price (natural)</th><th>Risk / share</th><th>Wins</th><th>Avg return on risk</th><th>Since Oct 2023</th><th>House test at ${Z.h} sessions</th></tr></thead><tbody>${body}</tbody></table></div>
    ${(Z.notes || []).map(n => `<div class="note">${esc(n)}</div>`).join('')}
    <div class="note">${esc(Z.caveat)}</div></div>`;
}
function wireStructures(){
  if(ADVISOR) return;
  const s = $('qsExp'); if(s) s.onchange = () => run({spec: R.spec, structures: {expiry: s.value}});
  const b = $('qsBtn'); if(b) b.onclick = () => run({spec: R.spec, structures: {h: R.spec.featured || (pickHorizon() || {}).h || 21}});
}
function render(){
  const H = R.spec.horizons, t = R.truth; PU = R.units === 'pts' ? R.unit : null;
  const live = R.now.on ? `<span class="chip live">Live today &middot; ${esc(R.now.date)}${R.now.run_days > 1 ? ' (' + R.now.run_days + ' sessions running)' : ''}</span>` : `<span class="chip no">Not on today (${esc(R.now.date)})</span>`;
  let h = focusHtml() + answerHtml() + structuresHtml() + `<div class="panel"><div class="desc">${esc(R.desc)}</div>
    <div class="meta">${live} &nbsp; <b>${R.n.episodes}</b> episodes (${R.n.signal_days} signal days) in ${R.n.sessions.toLocaleString()} sessions &middot; ${esc(R.history.window_first)} to ${esc(R.history.window_last)}
      &middot; ${R.kind === 'spread' ? 'calendar spread' : R.kind === 'future' ? 'futures' : R.kind === 'ratio' ? 'ratio A/B' : R.kind} &middot; ${R.kind === 'spread' ? 'daily move (1 sd) ' + R.vol + ' ' + esc(R.unit) : 'realized vol ' + R.vol + '%'} &middot; <b>entry at the ${R.entry === 'open' ? "signal day's OPEN" : "signal close"}</b> &middot; ${esc(R.source)}</div>
    ${R.peer_now ? `<div class="note"><b>Peer-relative RSI today</b> (Sector Compass, ${esc(R.peer_now.basket)}, ${R.peer_now.n_peers} peers): ` + [10, 21, 65].map(k => { const x = R.peer_now.q[k], cp = (R.peer_now.compass || {})[k]; return x ? `${k}-day <b>${(+x.v).toFixed(0)}</b> &middot; ${x.pct == null ? 'n/a' : x.pct} pct since 2021 (Compass ${cp ? cp.pct : '?'}) &middot; ${x.pct_full == null ? 'n/a' : x.pct_full} pct full history` : ''; }).join(' &middot; ') + `</div>` : ''}
    ${R.kind === 'future' ? '<div class="note">Futures use IBKR&#39;s full-session daily bars where IBKR has them (about 1.5-3 years); older sessions are Yahoo closes only. IBKR&#39;s daily bar closes at the end of the evening session, not at the 2pm settlement. Deeper IBKR-quality history needs a futures data vendor.</div>' : ''}
    ${R.kind === 'spread' ? `<div class="note"><b>Calendar spread ${esc(R.spread.label)}</b> = buy ${esc(R.spread.label.split(' ')[1].split('/')[0])} / sell ${esc(R.spread.label.split('/')[1])}. Every number is in ${esc(R.unit)} (the spread's own quote; 1 ${esc(R.unit)} = $${(+R.usd_per_unit).toLocaleString()} per spread), never %. "Up" = the spread rises (the near month gains on the far). Closes only - IBKR's spread opens, highs and lows are thin-market prints.</div>` : ''}
    ${R.entry_note ? `<div class="note"><b>Entry timing:</b> ${esc(R.entry_note)}</div>` : ''}
    ${R.pool_hint ? `<div class="bact"><button type="button" id="pool">Run this across the top 400</button><span class="meta">${R.n.episodes} episode${R.n.episodes === 1 ? '' : 's'} for ${esc(R.spec.ticker)} alone - the pooled panel has every top-400 earnings report since 2019</span></div>` : ''}
    ${R.thin ? `<div class="note"><b>Rare event:</b> ${R.n.episodes} episode${R.n.episodes === 1 ? '' : 's'}. Every one is shown and counts; reads below are leans unless marked tested - check the episode list.</div>` : ''}
    <div class="tw" style="margin-top:8px"><table><thead><tr><th>After</th><th>Up % (episodes)</th><th>Normal</th><th>Median</th><th>Normal median</th><th>25th / 75th</th><th>Independent n</th><th>p</th><th>Read</th></tr></thead><tbody>`;
  for(const k of H){
    const e = R.cols.episodes[k] || {}, x = t[k] || {};
    h += `<tr><td><b>${HL(k)}</b>${k === 0 ? '<span class="s">open &rarr; close</span>' : ''}</td><td><b>${x.up == null ? '&mdash;' : x.up.toFixed(0) + '%'}</b></td><td>${x.bup == null ? '&mdash;' : x.bup.toFixed(0) + '%'}</td>
      <td class="${cl(x.med)}"><b>${pct(x.med)}</b></td><td>${pct(x.bmed)}</td><td>${pct(e.p25, 1)} / ${pct(e.p75, 1)}</td><td>${x.n}</td><td>${x.p}</td><td>${vchip(x)}</td></tr>`;
  }
  h += `</tbody></table></div><div class="note">Up % and median use independent episodes (signal days more than the horizon apart). Normal = every session in the same window${R.base_note ? ' (' + esc(R.base_note) + ')' : ''}. <b>Tested</b> (solid) needs at least 10 episodes, p &lt; 0.10 and a gap of 5+ points. <b>Payoff</b> (solid) is the payoff panel, also at 10 or more episodes. <b>Lean</b> (dashed) is a direction, including every small sample. The honest check below is what can call an edge.</div></div>` + studyHtml() + partsHtml();
  // DAY RETURN (2026-10-19): open -> close of every signal day, with the run-up and drawdown on the way
  if(R.day && R.day.sig.n){ const D = R.day, s = D.sig, b = D.base, f = (v, d) => v == null ? '&mdash;' : (v > 0 ? '+' : '') + (+v).toFixed(d == null ? 2 : d) + '%';
    const tr = (lbl, a, bb, sub) => `<tr><td><b>${lbl}</b>${sub ? '<span class="s">' + sub + '</span>' : ''}</td><td class="${cl(a)}"><b>${typeof a === 'string' ? a : f(a)}</b></td><td>${typeof bb === 'string' ? bb : f(bb)}</td></tr>`;
    h += `<div class="panel"><h2>Day return &middot; open &rarr; close</h2>
      <div class="meta"><b>${s.n}</b> signal days traded from the open print to the close, against <b>${b.n.toLocaleString()}</b> days in the same window &middot; close above the open on <b>${s.up.toFixed(0)}%</b> vs ${b.up.toFixed(0)}% normally (${D.diff > 0 ? '+' : ''}${D.diff} pts, p ${D.p}) &middot; <b>${esc(D.verdict)}</b></div>
      <div class="tw" style="margin-top:8px"><table><thead><tr><th></th><th>Signal days</th><th>Every day</th></tr></thead><tbody>
      ${tr('Close above the open', s.up.toFixed(0) + '%', b.up.toFixed(0) + '%')}
      ${tr('Average open &rarr; close', s.avg, b.avg)}${tr('Median open &rarr; close', s.med, b.med)}
      ${tr('25th / 75th percentile', f(s.p25) + ' / ' + f(s.p75), f(b.p25) + ' / ' + f(b.p75))}${tr('10th / 90th percentile', f(s.p10) + ' / ' + f(s.p90), f(b.p10) + ' / ' + f(b.p90))}
      ${tr('Run-up: open &rarr; high', s.oh_med, b.oh_med, 'median; average ' + f(s.oh_avg) + ' vs ' + f(b.oh_avg))}
      ${tr('Drawdown: open &rarr; low', s.ol_med, b.ol_med, 'median; 1 day in 4 dips below ' + f(s.ol_p25) + ', 1 in 10 below ' + f(s.ol_p10))}
      ${tr('Close in the top / bottom 20% of the range', s.top20.toFixed(0) + '% / ' + s.bot20.toFixed(0) + '%', b.top20.toFixed(0) + '% / ' + b.bot20.toFixed(0) + '%')}
      </tbody></table></div>
      <h2 style="margin-top:14px">Open &rarr; close, every event day</h2>
      <div id="dbars" class="chart" style="height:300px" role="img" aria-label="Open-to-close net change of each event day"></div>
      <h2 style="margin-top:14px">How the outcomes spread</h2>
      <div id="dchart" class="chart" style="height:280px" role="img" aria-label="Distribution of open-to-close returns"></div>
      <h2 style="margin-top:14px">Every signal day (most recent first)</h2>
      <div class="tw" style="max-height:340px;overflow:auto"><table><thead><tr><th>Date</th><th>Gap</th><th>Open &rarr; close</th><th>Open &rarr; high</th><th>Open &rarr; low</th><th>Close in range</th></tr></thead><tbody>` +
      D.rows.slice().reverse().map(r => `<tr><td>${esc(r.d)}</td><td class="${cl(r.gap)}">${f(r.gap)}</td><td class="${cl(r.oc)}"><b>${f(r.oc)}</b></td><td>${f(r.oh)}</td><td>${f(r.ol)}</td><td>${r.pos}%</td></tr>`).join('') +
      `</tbody></table></div>` + (D.live ? `<div class="note"><b>Today (${esc(D.live.d)}) is a signal day, still in progress:</b> gap ${f(D.live.gap)}, so far open &rarr; last ${f(D.live.oc)} (high ${f(D.live.oh)}, low ${f(D.live.ol)}). Not counted until the session closes.</div>` : '') +
      `<div class="note">One trade per signal day: buy (or sell) at the open print, out at that day's close - no overlap, so every signal day counts. Run-up and drawdown are the day's high and low against the open (how far it went for you and against you before the close). Every day = all sessions in the same window, the normal day. Yahoo daily bars; the open is the official opening print.${D.note ? ' ' + esc(D.note) : ''}</div></div>`; }
  // regimes
  h += `<div class="panel"><h2>Every regime window</h2><div class="tw"><table><thead><tr><th>Window</th><th>Episodes</th>${H.map(k => `<th>${HL(k)}</th>`).join('')}</tr></thead><tbody>`;
  R.regimes.forEach((g, gi) => {
    if(FOCUS && (g.start || '') < FOCUS.start) return;               // focus: windows that start before the choice are not shown
    h += `<tr class="rw ${gi === CHW ? 'on' : ''}" data-w="${gi}"><td><b>${esc(g.label)}</b>${gi && !FOCUS && g.start ? `<button type="button" class="fw" data-fw="${gi}" title="Re-run the whole study on this window alone and compare it with everything before it">Focus &#9656;</button>` : ''}<span class="s">${esc(g.from || g.start || '')}</span></td><td>${g.episodes}</td>` +
      H.map(k => { const x = g.h[k]; if(!x || !x.n) return '<td>&mdash;</td>';
        return `<td><b>${x.up.toFixed(0)}%</b> <span style="color:var(--mut)">vs ${x.bup == null ? '?' : x.bup.toFixed(0)}%</span> <span class="${cl(x.diff)}">${x.diff > 0 ? '+' : ''}${x.diff.toFixed(0)}</span><span class="s"><span class="${cl(x.med)}">med ${pct(x.med, 1)}</span> &middot; n${x.n} ${arrow(x)}</span></td>`; }).join('') + '</tr>';
  });
  h += `</tbody></table></div><div class="note">Click a window to draw only its episodes; <b>Focus &#9656;</b> re-runs the whole study on that window alone. These are the older overlapping &ldquo;since this date&rdquo; windows, so later ones share episodes with the longer ones. The honest check above uses the named regimes, which do not overlap, and it is the one that can call an edge. &#9650;/&#9660; = house test; with ? = untested lean.</div></div>`;
  // spaghetti
  if(R.rolling && R.rolling.unit === 'sess'){ const rr = R.rolling;
    h += `<div class="panel"><h2>${esc(rr.label)} &middot; every run</h2>
      <div class="meta">Today <b>${rr.now}</b> sessions (last ${esc(rr.mv)}: ${esc(rr.last_big)}) &middot; longer than <b>${rr.pctile.toFixed(0)}%</b> of ${rr.count} completed runs &middot; median run ${rr.median} &middot; 95th pct ${rr.p95} &middot; ${rr.hit_share}% of runs reached ${rr.thr}</div>
      <div class="tw" style="margin-top:6px"><table><thead><tr><th>Longest runs</th><th>Sessions</th><th>From</th><th>To</th><th>Ended by the big day on</th></tr></thead><tbody>` +
      rr.top.map((x, i) => `<tr><td>#${i + 1}</td><td><b>${x.len}</b></td><td>${esc(x.from)}</td><td>${esc(x.to)}</td><td>${esc(x.ended)}</td></tr>`).join('') + `</tbody></table></div>
      <div id="rchart" class="chart" style="height:320px" role="img" aria-label="Run length over time"></div></div>`; }
  else if(R.rolling){ const rr = R.rolling, u = rr.unit === 'pts' ? ' pts' : '%';
    h += `<div class="panel"><h2>${rr.label ? esc(rr.label) + ' history' : 'Rolling ' + rr.n + '-session ' + (rr.unit === 'pts' ? 'change' : 'return')}</h2>
      <div class="meta">${rr.per ? 'Last completed ' + rr.per + ' (' + esc(rr.now_date) + ')' : 'Today'} <b class="${cl(rr.now)}">${rr.now > 0 ? '+' : ''}${rr.now}${u}</b>${rr.per && rr.to_date != null ? ' &middot; ' + rr.per + ' in progress so far ' + (rr.to_date > 0 ? '+' : '') + rr.to_date + u : ''} &middot; <b>${ordN(rr.pctile)}</b> percentile of its own history &middot; threshold ${rr.thr > 0 ? '+' : ''}${rr.thr}${u}
        (${rr.side === 'down' ? 'at or below' : 'at or above'}) on ${rr.hit_share}% of ${rr.per ? rr.per + 's (' + rr.count + ')' : 'days'} &middot; 5th / 95th pct ${rr.p5}${u} / ${rr.p95}${u} &middot; range ${rr.min}${u} to ${rr.max}${u}</div>
      <div id="rchart" class="chart" style="height:340px" role="img" aria-label="Rolling return history"></div></div>`; }
  h += `<div class="panel"><h2>Forward paths</h2><div class="ctl"><span class="lbl">Horizon</span>${H.filter(k => k <= R.paths.len).map(k => `<button type="button" data-h="${k}" class="${k === CHH ? 'on' : ''}">${HL(k)}</button>`).join('')}</div>
    <div id="chart" class="chart" role="img" aria-label="Forward paths after each episode"></div>
    <div class="note">Thin lines = each episode in the selected window (green ended up, red ended down); gold = an episode still running; teal = median episode path; dashed = the instrument's normal (any-day) median path.</div></div>`;
  h += extrasHtml();
  // episodes
  const eps = R.episodes.slice(-15).reverse(), epsAll = R.episodes.slice().reverse();
  const epRow = e => `<tr><td>${esc(e.start)}</td><td>${e.days}</td><td>${e.close}</td>${H.map(k => `<td class="${cl(e.fwd[k])}">${pct(e.fwd[k], 1)}</td>`).join('')}</tr>`;
  if(!QX) h += `<div class="panel printonly"><h2>Every episode (${epsAll.length}, most recent first)</h2><div class="tw"><table><thead><tr><th>Start</th><th>Days</th><th>Close</th>${H.map(k => `<th>${HL(k)}</th>`).join('')}</tr></thead><tbody>` +
    epsAll.map(epRow).join('') + `</tbody></table></div></div>`;   // the measured table replaces it when episodes carry measurements
  h += `<div class="panel screenonly"><h2>Most recent episodes</h2><div class="tw"><table><thead><tr><th>Start</th><th>Days</th><th>Close</th>${H.map(k => `<th>${HL(k)}</th>`).join('')}</tr></thead><tbody>` +
    eps.map(e => `<tr><td>${esc(e.start)}</td><td>${e.days}</td><td>${e.close}</td>${H.map(k => `<td class="${cl(e.fwd[k])}">${pct(e.fwd[k], 1)}</td>`).join('')}</tr>`).join('') + `</tbody></table></div></div>`;
  const _deskBtns = `<div class="bact"><button type="button" id="mk">Create trading brief</button>${R.kind === 'single' && !(R.structures && !R.structures.error) ? '<button type="button" class="sec" id="qsBtn">Option structures</button>' : ''}<button type="button" class="sec" id="rpt">Full report (PDF)</button><button type="button" class="sec" id="rv">Study Review (client)</button><span class="meta">the brief plus every table and chart, ready to save as a PDF &middot; or a reporter-style review for clients, no desk content</span></div>`;
  const _advBtns = `<div class="bact"><button type="button" class="sec" id="rpt">Full report (PDF)</button><button type="button" id="rv">Client PDF</button><span class="meta">The client PDF is a reporter-style review of how unusual this was and what followed. No size, no option structure, and no recommendation.</span></div>`;
  h += ADVISOR ? _advBtns : _deskBtns;
  $('res').innerHTML = h;
  $('res').querySelectorAll('tr.rw').forEach(r => r.onclick = () => { CHW = +r.dataset.w; $('res').querySelectorAll('tr.rw').forEach(x => x.classList.toggle('on', x === r)); drawChart('chart', CHH, CHW); });
  $('res').querySelectorAll('.ctl button[data-h]').forEach(b => b.onclick = () => { CHH = +b.dataset.h; $('res').querySelectorAll('.ctl button[data-h]').forEach(x => x.classList.toggle('on', x === b)); drawChart('chart', CHH, CHW); });
  if($('mk')) $('mk').onclick = makeBrief;
  if($('rpt')) $('rpt').onclick = printReport;
  if($('rv')) $('rv').onclick = makeReview;
  if(!ADVISOR) wireStructures();
  $('res').querySelectorAll('button.fw').forEach(x => x.onclick = ev => { ev.stopPropagation(); focusWindow(+x.dataset.fw); });
  if($('unf')) $('unf').onclick = unfocus;
  if($('pool')) $('pool').onclick = () => run({spec: Object.assign({}, R.spec, {ticker: 'EARN400'})});
  drawChart('chart', CHH, CHW); drawRolling(); drawDay(); drawExtras();
}
function drawDay(){
  const D = R && R.day; if(!D || !D.sig.n || !$('dchart') || !window.Plotly) return;
  // one bar per event day: the open-print -> close net change (Brad 2026-10-19: "the open to close net change for each event")
  const rw = D.rows, f2 = v => (v > 0 ? '+' : '') + (+v).toFixed(2) + '%';
  const xs = rw.map(r => r.d).concat(D.live ? [D.live.d] : []), ys = rw.map(r => r.oc).concat(D.live ? [D.live.oc] : []);
  const cols = rw.map(r => r.oc >= 0 ? '#1B7A6E' : '#9C2F23').concat(D.live ? ['#B7791F'] : []);
  const txt = rw.map(r => `${r.d}<br>gap ${f2(r.gap)}<br>open → close <b>${f2(r.oc)}</b><br>high ${f2(r.oh)} · low ${f2(r.ol)}`).concat(D.live ? [`${D.live.d} (in progress)<br>gap ${f2(D.live.gap)}<br>so far ${f2(D.live.oc)}`] : []);
  Plotly.react('dbars', [
    {x: xs, y: ys, type:'bar', marker:{color: cols}, text: txt, hovertemplate:'%{text}<extra></extra>', name:'open → close'},
    {x: [xs[0], xs[xs.length - 1]], y: [D.sig.avg, D.sig.avg], mode:'lines', line:{width:1.6, dash:'dash', color:'#B7791F'}, name:'event-day average ' + f2(D.sig.avg), hoverinfo:'skip'},
    {x: [xs[0], xs[xs.length - 1]], y: [D.base.avg, D.base.avg], mode:'lines', line:{width:1.2, dash:'dot', color:'#5F6E78'}, name:'every-day average ' + f2(D.base.avg), hoverinfo:'skip'}],
    {margin:{l:50, r:14, t:10, b:40}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', bargap:0.15, hovermode:'closest',
     xaxis:{type:'date', gridcolor:'#EEF1F3'}, yaxis:{title:'open → close (%)', gridcolor:'#EEF1F3', zeroline:true, zerolinecolor:'#9AA7B0', ticksuffix:'%'},
     legend:{orientation:'h', y:1.02, yanchor:'bottom', x:1, xanchor:'right'}}, {displaylogo:false, responsive:true});
  const e = D.edges, lab = ['< ' + e[0] + '%'].concat(e.slice(0, -1).map((v, k) => v + ' to ' + e[k + 1] + '%'), ['>= ' + e[e.length - 1] + '%']);
  const x = [e[0] - 0.125].concat(e.slice(0, -1).map((v, k) => (v + e[k + 1]) / 2), [e[e.length - 1] + 0.125]);
  Plotly.react('dchart', [
    {x, y: D.hist_base, type:'bar', name:'every day', marker:{color:'rgba(95,110,120,.35)'}, text: lab, hovertemplate:'%{text}<br>every day %{y:.1f}%<extra></extra>'},
    {x, y: D.hist_sig, type:'bar', name:'signal days (n' + D.sig.n + ')', marker:{color:'#1B7A6E'}, text: lab, hovertemplate:'%{text}<br>signal days %{y:.1f}%<extra></extra>'}],
    {barmode:'group', bargap:0.05, margin:{l:46, r:14, t:10, b:40}, paper_bgcolor:'#fff', plot_bgcolor:'#fff',
     xaxis:{title:'open → close return (%)', gridcolor:'#EEF1F3', zeroline:true, zerolinecolor:'#9AA7B0', ticksuffix:'%'}, yaxis:{title:'share of days', gridcolor:'#EEF1F3', ticksuffix:'%'},
     legend:{orientation:'h', y:1.02, yanchor:'bottom', x:1, xanchor:'right'}}, {displaylogo:false, responsive:true});
}
function drawRolling(){
  const rr = R && R.rolling; if(!rr || !$('rchart') || !window.Plotly) return;
  const u = rr.unit === 'pts' ? ' pts' : rr.unit === 'sess' ? ' sessions' : '%';
  Plotly.react('rchart', [
    {x: rr.d, y: rr.v, mode:'lines', line:{width:1.2, color:'#5F6E78'}, name: rr.label || (rr.n + '-session ' + (rr.unit === 'pts' ? 'change' : 'return')), hovertemplate:'%{x}<br>%{y:.2f}' + u + '<extra></extra>'},
    {x: [rr.d[0], rr.d[rr.d.length - 1]], y: [rr.thr, rr.thr], mode:'lines', line:{width:1.5, dash:'dash', color: rr.side === 'down' ? '#9C2F23' : '#0F6B5F'}, name:'threshold ' + rr.thr + u, hoverinfo:'skip'},
    {x: [rr.d[rr.d.length - 1]], y: [rr.now], mode:'markers', marker:{size:10, color:'#B7791F', line:{width:1.5, color:'#fff'}}, name:(rr.per ? 'last ' + rr.per + ' ' : 'today ') + rr.now + u}],
    {margin:{l:52, r:14, t:10, b:36}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', hovermode:'x',
     xaxis:{gridcolor:'#EEF1F3', rangeslider:{visible:false}}, yaxis:{gridcolor:'#EEF1F3', zerolinecolor:'#9AA7B0', ticksuffix: rr.unit === 'pts' || rr.unit === 'sess' ? '' : '%', title: rr.unit === 'sess' ? 'sessions in the run' : ''},
     legend:{orientation:'h', y:1.02, yanchor:'bottom', x:1, xanchor:'right'}}, {displaylogo:false, responsive:true});
}
function epsIn(w){ const st = (R.regimes[w] || {}).start || ''; return R.paths.eps.filter(e => !st || e.d >= st); }
function med(a){ const b = a.filter(x => x != null).sort((x, y) => x - y); if(!b.length) return null; const m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; }
function q(a, f){ const b = a.filter(x => x != null).sort((x, y) => x - y); if(!b.length) return null; return b[Math.min(b.length - 1, Math.max(0, Math.round(f * (b.length - 1))))]; }
function drawChart(id, H, w){
  if(!window.Plotly){ $(id).innerHTML = '<div class="busy">Loading the chart library…</div>'; return; }
  const eps = epsIn(w), x = [...Array(H + 1).keys()], tr = [];
  eps.forEach(e => { const y = e.p.slice(0, H + 1), last = [...y].reverse().find(v => v != null), done = y[H] != null;
    tr.push({x, y, mode:'lines', hoverinfo:'text', text: x.map(k => e.d + ' · +' + k + 'd ' + (y[k] == null ? '' : y[k].toFixed(2) + (PU ? ' ' + PU : '%'))),
      line:{width: done ? 1 : 2.6, color: done ? (last >= 0 ? 'rgba(15,107,95,.35)' : 'rgba(156,47,35,.35)') : '#B7791F'}, showlegend:false}); });
  tr.push({x, y: R.paths.base.slice(0, H + 1), mode:'lines', name:'normal (any-day median)', line:{width:2, dash:'dash', color:'#5F6E78'}});
  tr.push({x, y: x.map(k => med(eps.map(e => e.p[k]))), mode:'lines', name:'median episode (n' + eps.length + ')', line:{width:3.4, color:'#1B7A6E'}});
  Plotly.react(id, tr, {margin:{l:52, r:14, t:30, b:40}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', hovermode:'closest',
    title:{text: R.spec.ticker + ' · ' + (R.regimes[w] || {}).label + ' · ' + eps.length + ' episodes', x:0.01, xanchor:'left', font:{size:13}},
    xaxis:{title: R.entry === 'open' ? 'sessions after the signal (0 = the signal day close; entry at its open)' : 'sessions after the signal', gridcolor:'#EEF1F3', zeroline:false},
    yaxis:{title: PU ? 'change from the signal close (' + PU + ')' : R.entry === 'open' ? '% from the signal-day open' : '% from the signal close', gridcolor:'#EEF1F3', zerolinecolor:'#9AA7B0', ticksuffix: PU ? '' : '%'},
    legend:{orientation:'h', y:1.02, yanchor:'bottom', x:1, xanchor:'right'}}, {displaylogo:false, responsive:true});
}

// ---- trading brief ----
function sizing(win, base, n, medv){
  const p = (win / 100 * n + 12.5) / (n + 25), b = Math.min(medv, 8) / 3;
  // HOUSE BAND (2026-10-17): Blend (each estimate capped 7.5%, no floor) -> tier: < 1% skip | 1-3 -> 2% | 3-5 -> 4% | >= 5 -> 6%; cap 7%
  let k = 0; if(b > 0){ const f = p - (1 - p) / b; if(f > 0) k = Math.min(f / 4, 0.075); }
  const e = (win - base) / 100 * n / (n + 25), br = (e <= 0 || b <= 0) ? 0 : Math.min(1.32 * e * b, 0.075);
  // BRIER ONLY (Brad 2026-11-02): the desk size = the house band on Brier alone; Kelly is shown for reference only
  const raw = br > 0 ? br : 0, tier = raw < 0.01 ? 0 : raw < 0.03 ? 0.02 : raw < 0.05 ? 0.04 : 0.06;
  return {kelly: +(k * 100).toFixed(2), brier: +(br * 100).toFixed(2), blend_raw: +(raw * 100).toFixed(2), blend: +(Math.min(tier, 0.07) * 100).toFixed(2),
          tier: tier === 0 ? 'skip' : tier === 0.02 ? 'probe' : tier === 0.04 ? 'standard' : 'full'};
}
function pickHorizon(){
  let best = null;
  for(const h of R.spec.horizons){ const x = R.truth[h]; if(!x || !x.n || x.diff == null) continue;
    const edge = PASSES(x), sc = (x.tested ? 2e6 : x.pays ? 1e6 : 0) + Math.abs(x.diff || 0) * Math.sqrt(x.n) - (x.tested ? x.p * 100 : x.pays ? x.pay.p * 100 : 0);
    if(!best || sc > best.sc) best = {h, sc, edge, x}; }
  return best;
}
function makeBrief(){
  if(ADVISOR) return;
  const pk = pickHorizon(); if(!pk){ showErr('Not enough history to build a brief.'); return; }
  const h = pk.h, x = pk.x;
  // Brad 2026-10-14 (DELL): 'if it doesnt pass the test, then no trade'. The honest check decides the direction.
  // A short candidate is sized short. A neutral candidate is a structure label only, with no size and no strike.
  // Nothing here is sent. The event itself is not a trade.
  const scored = !!(R.study && R.study.scored !== false && !R.study.error && R.study.headline);
  const hzStudy = scored && (R.study.horizons || []).find(z => z.h === h);
  const action = hzStudy && hzStudy.action;
  let long = x.lean === 'up', dir = (x.lean === 'up' || x.lean === 'down') ? (long ? 'long' : 'short') : 'none';
  if(action === 'long' || action === 'short'){ dir = action; long = action === 'long'; }
  const win = long ? x.up : 100 - x.up, base = long ? x.bup : 100 - x.bup, mv = long ? x.med : -x.med;
  const approved = action === 'long' || action === 'short';
  const neutral = action === 'neutral';
  const passes = scored && approved;
  const eps = R.paths.eps.filter(e => e.p[h] != null), ends = eps.map(e => e.p[h]);
  const adverse = eps.map(e => { const s = e.p.slice(1, h + 1).filter(v => v != null); return long ? Math.min(...s) : Math.max(...s); });
  const stop0 = long ? q(adverse, 0.10) : q(adverse, 0.90), target = long ? q(ends, 0.75) : q(ends, 0.25);
  const SPD = R.kind === 'spread', sdist = SPD && stop0 != null ? Math.max(Math.abs(stop0), 1e-9) : null;
  const sz = !passes ? {kelly: 0, brier: 0, blend: 0, blend_raw: 0, tier: 'skip'} : SPD ? sizing(win, base, x.n, sdist ? 3 * Math.max(mv, 0) / sdist : 0) : sizing(win, base, x.n, mv);
  const rpct = SPD && sz.blend > 0 && sdist ? +(0.75 * sz.blend / 6).toFixed(3) : 0, rper = SPD && sdist ? +(sdist * R.usd_per_unit).toFixed(2) : null;
  const stop = h === 0 ? null : stop0, stopTxt = stop == null ? 'none (same-day; flat at the close)' : pct(stop, 1), tstop = h === 0 ? 'exit at the close' : `time stop ${h} sessions`;
  const e = R.cols.episodes[h] || {};
  const recent = R.regimes.filter(g => ['Tariffs Apr 2025', 'Q4 2025', 'Iran War 2026'].includes(g.label)).map(g => ({label: g.label, x: g.h[h]})).filter(r => r.x && r.x.n);
  const against = recent.filter(r => (long ? r.x.diff : -r.x.diff) < 0);
  const tk = R.spec.ticker, kind = R.kind, vol = R.vol;
  const ideas = [];
  if(!scored) ideas.push(`<b>Not scored by the Honest check.</b> ${esc((R.study && (R.study.reason || R.study.error)) || 'This result did not go through the daily episode check.')} Nothing is sized.`);
  else if(neutral) ideas.push(`<b>No directional size.</b> The event is not a trade. ${esc(hzStudy.text)} Nothing is sized, and no strike is chosen.`);
  else if(hzStudy && !approved) ideas.push(`<b>No action.</b> ${esc(hzStudy.text)} Nothing is sized.`);
  if(!scored || neutral || (hzStudy && !approved)){ /* the honest check refused a size, or it never ran */ }
  else if(dir !== 'none' && !passes) ideas.push(`<b>No trade - fails the house test.</b> ${x.n} episode${x.n === 1 ? '' : 's'} lean ${long ? 'up' : 'down'} (${x.up}% vs ${x.bup}% normal, p ${x.p}), but a trade needs at least 10 episodes, a gap of 5+ points AND p &lt; 0.10, or a median that beats the same condition at p &lt; 0.10. Keep it as research.`);
  else if(dir === 'none') ideas.push(`<b>No trade.</b> The episodes show no difference from normal at any horizon (best: +${h}d, ${x.up}% vs ${x.bup}% normal). Keep it as research.`);
  else {
    if(h === 0) ideas.push(`<b>Same-day trade:</b> ${long ? 'buy' : 'sell short'} at the open, flatten at the close (market-on-close). Options are not used for a one-session hold.`);
    if(false) ideas.push(`<b>Untested lean</b> - ${x.n} episode${x.n === 1 ? '' : 's'} point ${long ? 'up' : 'down'} (${x.up}% vs ${x.bup}% normal, p ${x.p}). Rare-event read: size and risk accordingly.`);
    const side = long ? 'long' : 'short';
    if(kind === 'spread'){
      const lg = R.spread.label.split(' ')[1].split('/');
      ideas.push(`<b>${long ? 'BUY' : 'SELL'} the ${esc(R.spread.label)} calendar spread</b> (${long ? 'buy ' + lg[0] + ' / sell ' + lg[1] : 'sell ' + lg[0] + ' / buy ' + lg[1]}), ${rpct ? 'risk ' + rpct + '% NAV' : 'size 0'} - risk budget 0.75% NAV x the Blend tier (${sz.tier}), the desk converts to spreads, stop at ${pct(stop, 2)} (the 10th-pct adverse path) = $${sdist ? Math.round(sdist * R.usd_per_unit).toLocaleString() : '?'} per spread. Target ${pct(target, 2)}, ${tstop}. Exchange-listed spread (one order, spread margin); both legs or none.`);
      ideas.push(`Median move ${pct(mv * (long ? 1 : -1), 2)} = $${Math.round(Math.abs(x.med) * R.usd_per_unit).toLocaleString()} per spread. Futures margin ladder applies on the spread's own margin.`);
    } else if(kind === 'future'){
      ideas.push(`<b>Outright ${esc(tk.replace('=F', ''))} front-month futures, ${side}</b> - ${sz.blend}% NAV notional (Brier size); the desk converts to contracts. Futures margin ladder (take profits at +20/30/40% of margin, stop -20 -> half, -40 -> all), ${tstop}.`);
      ideas.push(`<b>Options on futures</b>: a ${long ? 'call' : 'put'} debit spread about 8-16% wide expiring just past ${h} sessions, risk capped at 0.75% NAV. Priced on the live chain at the desk.`);
    } else if(kind === 'ratio'){
      const [a, b] = tk.split('/');
      ideas.push(`<b>Pair trade, dollar-neutral</b>: ${long ? 'long ' + esc(a) + ' / short ' + esc(b) : 'short ' + esc(a) + ' / long ' + esc(b)}, ${sz.blend}% NAV per leg (Brier size). Ratio stop ${stopTxt}, target ${pct(target, 1)}, ${tstop}.`);
    } else {
      const und = kind === 'index' ? ({'^GSPC':'SPY', '^NDX':'QQQ', '^RUT':'IWM', '^DJI':'DIA'}[tk] || tk) : tk;
      ideas.push(`<b>${esc(und)} ${long ? 'stock long' : 'short'}</b> - house band ${sz.tier} ${sz.blend}% NAV from Brier ${sz.blend_raw}%. House ladder; stop ${stopTxt}, ${tstop}.`);
      if(h === 0){} else if(vol >= 30) ideas.push(`<b>${esc(und)} ${long ? 'call' : 'put'} debit spread</b>, 8-16% wide, expiring just past ${h} sessions (realized vol ${vol}% favors buying a spread). Risk up to 0.75% NAV.`);
      else ideas.push(`<b>${esc(und)} ${long ? 'bull put' : 'bear call'} credit spread</b>, short strike near the ${long ? '25th' : '75th'} percentile path, 8-16% wide (realized vol ${vol}% favors selling premium). Risk up to 0.75% NAV; no naked short options.`);
    }
    if(sz.blend === 0) ideas.unshift(`<b>Brier size 0 - placing this would OVERRIDE the sizing policy.</b> Brier ${sz.brier}% (Kelly ${sz.kelly}%, reference only). Only on your deliberate call, with the reason recorded.`);
  }
  const B = {v:1, created: new Date().toISOString(), question: $('q').value.trim() || R.spec.q || R.desc, ticker: tk, kind, desc: R.desc, spec: R.spec,
    honest: scored ? {scored: true, action: action || 'none', horizon: h, q: (R.study.headline || {}).q, range_q: (R.study.headline || {}).range_q} : {scored: false, action: 'none', reason: (R.study && (R.study.reason || R.study.error)) || 'not scored'},
    focus: FOCUS ? {label: FOCUS.label, start: FOCUS.start} : null,
    horizon: h, direction: dir, verdict: x.read, tested: !!x.tested, pass_route: x.tested ? 'odds' : x.pays ? 'payoff' : 'none', now: R.now, vol,
    stats: {up: x.up, base: x.bup, n: x.n, p: x.p, med: x.med, bmed: x.bmed, mean: e.mean, p25: e.p25, p75: e.p75, episodes: R.n.episodes, payoff: x.pay || null},
    sizing: Object.assign(SPD ? {risk_pct_nav: rpct, usd_risk_per_spread: rper} : {}, sz), risk: {stop_pct: stop, target_pct: target, time_stop: h},
    regimes: R.regimes.map(g => ({label: g.label, start: g.start, episodes: g.episodes, h: g.h[h] || null})),
    regime_flag: against.map(r => r.label), ideas: ideas.map(s => s.replace(/<[^>]+>/g, '')),
    path: {median: R.paths.med.slice(0, h + 1), normal: R.paths.base.slice(0, h + 1),
           p25: [...Array(h + 1).keys()].map(k => q(eps.map(z => z.p[k]), .25)), p75: [...Array(h + 1).keys()].map(k => q(eps.map(z => z.p[k]), .75))}};
  window.QM_BRIEF = B;
  const dl = dir === 'long' ? 'Long' : dir === 'short' ? 'Short' : 'No trade';
  let hh = `<div class="brief" id="brief"><div class="bh"><h2>${esc(tk)} &middot; ${h === 0 ? 'same-day (open to close)' : h + '-session'} brief</h2><span class="dir ${dir}">${dl}${dir !== 'none' && !pk.edge ? ' (lean)' : ''}</span>${vchip(x)}
      <span class="meta" style="margin-left:auto">AlphaQuery Query Machine &middot; ${new Date().toLocaleString('en-US', {dateStyle:'medium', timeStyle:'short'})}</span></div>
    <div class="meta"><b>Question:</b> ${esc(B.question)}<br><b>Tested as:</b> ${esc(R.desc)} &middot; ${R.now.on ? '<b>live today</b>' : 'not on today'}${FOCUS ? ' &middot; <b>focus window ' + esc(FOCUS.label) + '</b> (odds and size from that window alone)' : ''}</div>
    <div class="kp">
      <div><span>Odds after ${h} sessions</span><b>${win.toFixed(0)}% vs ${base.toFixed(0)}%</b><span>${dir === 'short' ? 'down' : 'up'} vs normal &middot; n${x.n} &middot; p ${x.p}</span></div>
      <div><span>Expected move (median)</span><b class="${cl(x.med)}">${pct(x.med, 1)}</b><span>normal ${pct(x.bmed, 1)} &middot; mean ${pct(e.mean, 1)}</span></div>
      <div><span>Range (25th / 75th)</span><b>${pct(e.p25, 1)} / ${pct(e.p75, 1)}</b><span>across ${R.n.episodes} episodes</span></div>
      <div><span>Stop / target</span><b>${stop == null ? 'none' : pct(stop, 1)} / ${pct(target, 1)}</b><span>10th-pct adverse path / ${long ? '75th' : '25th'}-pct outcome</span></div>
      <div><span>Desk size (Brier)</span><b>${sz.blend}%</b><span>Brier ${sz.brier}% &middot; Kelly ${sz.kelly}% (ref.) &middot; ${SPD ? (sz.blend ? 'risk ' + rpct + '% NAV (budget)' : 'Brier 0') : (sz.blend ? 'of NAV' : 'Blend 0')}</span></div>
      <div><span>Time stop</span><b>${h === 0 ? 'the close' : h + ' sessions'}</b><span>${R.entry === 'open' ? 'entry at the open' : 'entry at the close'} &middot; house exits apply</span></div>
    </div>
    ${against.length ? `<div class="warn">&#9888; Recent regime disagrees: ${against.map(r => `${esc(r.label)} ${r.x.up.toFixed(0)}% vs ${r.x.bup.toFixed(0)}% (n${r.x.n})`).join(' &middot; ')}. The full-history edge has not held lately.</div>` : ''}
    <div id="bchart" class="chart" style="height:380px"></div>
    <h3 style="font-size:14px;margin:14px 0 4px">Best trade ideas</h3><ul class="ideas">${ideas.map(s => `<li>${s}</li>`).join('')}</ul>
    <h3 style="font-size:14px;margin:14px 0 4px">By regime window (${HL(h)})</h3><div class="tw"><table><thead><tr><th>Window</th><th>Episodes</th><th>Up %</th><th>Normal</th><th>Median</th><th>Read</th></tr></thead><tbody>` +
    R.regimes.filter(g => !FOCUS || (g.start || '') >= FOCUS.start).map(g => { const z = g.h[h]; return z && z.n ? `<tr><td>${esc(g.label)}</td><td>${g.episodes}</td><td>${z.up.toFixed(0)}%</td><td>${z.bup.toFixed(0)}%</td><td class="${cl(z.med)}">${pct(z.med, 1)}</td><td>${vchip(z)}</td></tr>` : `<tr><td>${esc(g.label)}</td><td>0</td><td colspan="4">&mdash;</td></tr>`; }).join('') +
    `</tbody></table></div>
    <div class="note">Research, not an order. Sizing uses the house Kelly and Brier rules on the independent-episode odds; the desk prices structures on the live chain and books only on your instruction.</div>
    <div class="bact"><button type="button" id="send">Send to the trading desk</button><button type="button" class="sec" id="prn">Full report (PDF)</button><button type="button" class="sec" id="dlj">Download brief (JSON)</button></div>
    <div class="sent" id="sent"></div></div>`;
  $('briefWrap').innerHTML = hh; drawChart('bchart', h, 0);
  if(!passes){ $('send').disabled = true; $('send').title = scored ? 'The Honest check did not approve a long or a short' : 'Not scored by the Honest check'; }
  $('prn').onclick = printReport;
  $('dlj').onclick = () => { const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(B, null, 1)], {type:'application/json'})); a.download = `qm_brief_${tk.replace(/[^A-Z0-9]/g, '')}_${h}d.json`; a.click(); };
  $('send').onclick = async () => {
    $('send').disabled = true; $('sent').textContent = 'Sending…';
    const j = await post('/api/brief', {brief: B}).catch(e => ({error: e.message}));
    if(j.ok){ $('sent').innerHTML = `<b>Sent.</b> Brief <code>${esc(j.id)}</code> is queued for the desk; it appears on the trading terminal at the next pass. Nothing is placed until you say so.`; }
    else { $('send').disabled = false; $('sent').innerHTML = `<span class="neg">${esc(j.error || 'Not sent.')}</span>`; }
  };
  $('brief').scrollIntoView({behavior:'smooth', block:'start'});
}

// ---- STUDY REVIEW (Brad 2026-11-03: "a reporter style take on the study that can be downloaded for the pdf distribution") ----
// The client edition: the study told as a short news piece. Every figure comes from R (the same result as the page) - a fixed template, no free text,
// so the same study always reads the same way. Observational language only ("was followed by", never "will"); no desk content at all - no size,
// structure, stop, target, "trade" or desk verdict (Advisor firewall: research to clients, never AQI signals). NO VERDICT (Brad 2026-11-10: "we dont need to recommend or
// not recommend the idea in these client study reviews ... show the historic unusualness and forward returns"): it says how unusual the event has been and what followed,
// against normal, and never whether it passes anything. The house tests stay on the internal page, the brief and the desk gate. NO FEATURED HORIZON (Brad 2026-11-10: "encapsulate
// all of the days, looking for anomalies and commonalities"): it reads every session of the forward path, so no single horizon can be picked for looking best.
const RV_DISCLOSURE_APPROVED = false;            // flip to true once the CCO signs off the disclosure text (SEC Marketing Rule: hypothetical results)
let CLIENT = false, RVDRAW = null, RVQ = new URLSearchParams(location.search).get('review'), RVDONE = false;   // ?review=client opens the client edition (link / headless PDF)
const fmtD = s => { if(!s) return ''; const d = new Date(s + 'T12:00:00'); return isNaN(d) ? s : d.toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric'}); };
const HW = k => k === 0 ? 'the same session' : k + ' sessions' + ({5:' (about a week)', 10:' (about two weeks)', 21:' (about a month)', 42:' (about two months)', 63:' (about three months)', 126:' (about six months)', 252:' (about a year)'}[k] || '');
const DUR = d => d < 60 ? `${Math.max(1, Math.round(d / 7))} week${Math.round(d / 7) === 1 || d < 11 ? '' : 's'}` : d < 730 ? `${Math.round(d / 30.44)} months` : `${(d / 365.25).toFixed(1)} years`;
const ORD = n => n + (n % 100 >= 11 && n % 100 <= 13 ? 'th' : ({1: 'st', 2: 'nd', 3: 'rd'})[n % 10] || 'th');
const NW = n => ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'][n] || String(n);
const CAP = s => s.charAt(0).toUpperCase() + s.slice(1);
const SHARE = (u, n) => u >= 99.95 ? `all ${n}` : u <= 0.05 ? `none of the ${n}` : `${(+u).toFixed(0)}% of the ${n}`;
const ONEIN = p => p == null ? 'an unknown share of the time' : p < 0.10 ? 'less than 1 time in 10' : p >= 0.5 ? 'about half the time or more' : `about 1 time in ${Math.round(1 / p)}`;
// episode labels by what the question measured (Brad 2026-11-03: "put the name of the month the decline occurred")
const MONL = (ym, short) => { const [y, m] = ym.split('-').map(Number); return new Date(y, m - 1, 15).toLocaleDateString('en-US', {month: short ? 'short' : 'long', year:'numeric'}); };
const MNAME = m => new Date(2000, m - 1, 15).toLocaleDateString('en-US', {month:'long'});
const EPL = (e, short) => { const p = e.m && e.m.per, s = e.start; if(p === 'month') return MONL(s.slice(0, 7), short); if(p === 'quarter') return 'Q' + (Math.floor((+s.slice(5, 7) - 1) / 3) + 1) + ' ' + s.slice(0, 4);
  if(p === 'week') return (short ? 'Wk ' : 'Week to ') + fmtD(s); return fmtD(s); };
const NEXTYM = ym => { let [y, m] = ym.split('-').map(Number); m++; if(m > 12){ m = 1; y++; } return y + '-' + String(m).padStart(2, '0'); };
const CORR = (a, b) => { const n = a.length; if(n < 3) return null; const ma = a.reduce((s, v) => s + v, 0) / n, mb = b.reduce((s, v) => s + v, 0) / n;
  let sab = 0, saa = 0, sbb = 0; for(let i = 0; i < n; i++){ sab += (a[i] - ma) * (b[i] - mb); saa += (a[i] - ma) ** 2; sbb += (b[i] - mb) ** 2; } return saa && sbb ? sab / Math.sqrt(saa * sbb) : null; };
// ranked correlation (Spearman, ties averaged): a few extreme episodes cannot carry it the way they carry the measured one (QQQ 2026-11-03: Pearson
// -0.82 rested on the 2000-01 give-backs of 126% and 284%; ranked it is -0.46)
const RANKS = a => { const o = a.map((v, i) => [v, i]).sort((x, y) => x[0] - y[0]), r = new Array(a.length);
  for(let i = 0; i < o.length;){ let j = i; while(j + 1 < o.length && o[j + 1][0] === o[i][0]) j++; for(let q = i; q <= j; q++) r[o[q][1]] = (i + j) / 2 + 1; i = j + 1; } return r; };
const SPEAR = (a, b) => CORR(RANKS(a), RANKS(b));
// the historic reference scatter: what each episode measured (x) against what followed (y); an episode still playing out = a dashed line at its x
function drawScatter(id, X, sh, xl, xpct){
  if(!window.Plotly || !$(id)) return;
  const done = R.episodes.filter(e => X(e) != null && e.fwd[sh] != null), open = R.episodes.filter(e => X(e) != null && e.fwd[sh] == null);
  const ys = done.map(e => e.fwd[sh]), bm = (R.truth[sh] || {}).bmed, sfx = PU ? '' : '%';
  const shapes = [{type:'line', xref:'paper', x0:0, x1:1, y0:0, y1:0, line:{color:'#9AA7B0', width:1}}], ann = [];
  if(bm != null){ shapes.push({type:'line', xref:'paper', x0:0, x1:1, y0:bm, y1:bm, line:{color:'#5F6E78', width:1.2, dash:'dot'}});
    ann.push({xref:'paper', x:1, y:bm, text:'normal median ' + (bm > 0 ? '+' : '') + bm.toFixed(1) + sfx, showarrow:false, xanchor:'right', yanchor:'bottom', font:{size:10, color:'#5F6E78'}}); }
  open.forEach(e => { shapes.push({type:'line', yref:'paper', y0:0, y1:1, x0:X(e), x1:X(e), line:{color:'#B7791F', width:2, dash:'dash'}});
    ann.push({x:X(e), yref:'paper', y:1, text:EPL(e, true) + ' (outcome pending)', showarrow:false, yanchor:'bottom', font:{size:10, color:'#8A5A00'}}); });
  Plotly.react(id, [{x: done.map(X), y: ys, mode:'markers+text', type:'scatter', text: done.map(e => EPL(e, true)), textposition:'top center', textfont:{size:9, color:'#5F6E78'},
      marker:{size:10, color: ys.map(v => v >= 0 ? '#0F6B5F' : '#9C2F23'), line:{width:1, color:'#fff'}}, hovertemplate:'%{text}<br>%{x:.1f}' + (xpct ? '%' : '') + '<br>' + (sh === 'avg' ? 'average' : '+' + sh + 'd') + ' %{y:.2f}' + sfx + '<extra></extra>'}],
    {margin:{l:56, r:16, t:30, b:48}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', showlegend:false, shapes, annotations: ann,
     xaxis:{title: xl, gridcolor:'#EEF1F3', zeroline:false, ticksuffix: xpct ? '%' : ''}, yaxis:{title: sh === 'avg' ? 'average move across every session that followed' : 'move over the next ' + sh + ' sessions', gridcolor:'#EEF1F3', zeroline:false, ticksuffix: sfx}},
    {displaylogo:false, responsive:true});
}
// the measured episodes, the historic-reference scatter (+ its plain-English read) and the calendar angle - shared by the client Study Review AND
// every daily study's page + Full report PDF (Brad 2026-11-03: "with our full report pdf ... make that addition ... for each one going forward")
function rvExtras(k, avg){
  const T = R.spec.ticker, H = R.spec.horizons, eps = R.episodes, last = eps[eps.length - 1], yr0 = (R.history.window_first || '').slice(0, 4);
  // EACH EPISODE, MEASURED (Brad 2026-11-03: "the measurement table to include each move as a % total"): what qualified it, then what followed
  const isY = eps.some(e => e.m && e.m.give != null), isP = eps.some(e => e.m && e.m.pr != null), mvE = eps.find(e => e.m && e.m.mv);
  const per = (eps.find(e => e.m && e.m.per) || {m: {}}).m.per, perW = {month: "month's", week: "week's", quarter: "quarter's"}[per] || "period's";
  const gv = v => v == null ? '&mdash;' : (+v).toFixed(1) + '%';
  const mcols = isY ? [['YTD going in', e => e.m.ytd_in, pct], [`The ${perW} move`, e => e.m.pr, pct], ['YTD at the close', e => e.m.ytd_out, pct], ['Share of the YTD gain given back', e => e.m.give, gv]]
    : isP ? [[`The ${perW} move`, e => e.m.pr, pct]] : mvE ? [[`${mvE.m.mv.n}-session move`, e => e.m.mv && e.m.mv.v, pct]] : [["The day's move", e => e.m && e.m.day, pct]];
  const ept = `<div class="tw"><table><thead><tr><th>Episode</th>${mcols.map(c => `<th>${c[0]}</th>`).join('')}<th>Close</th>${H.map(z => `<th>+${z}d</th>`).join('')}</tr></thead><tbody>` +
    eps.slice().reverse().map(e => `<tr><td><b>${EPL(e)}</b></td>${mcols.map(c => { const v = e.m ? c[1](e) : null; return `<td class="${c[2] === gv ? '' : cl(v)}">${c[2](v, 1)}</td>`; }).join('')}<td>${(+e.close).toFixed(2)}</td>` +
      H.map(z => `<td class="${cl(e.fwd[z])}">${e.fwd[z] == null ? 'pending' : pct(e.fwd[z], 1)}</td>`).join('') + `</tr>`).join('') + `</tbody></table></div>`;
  const X = isY ? e => e.m && e.m.give != null ? e.m.give : null : isP ? e => e.m && e.m.pr != null ? e.m.pr : null : mvE ? e => e.m && e.m.mv ? e.m.mv.v : null : e => e.m ? e.m.day : null;
  const xl = isY ? 'share of the YTD gain given back' : isP ? `the ${perW} move` : mvE ? `${mvE.m.mv.n}-session move` : "the signal day's move";
  const sh = avg ? 'avg' : H.includes(21) ? 21 : k, sd = eps.filter(e => X(e) != null && e.fwd[sh] != null), rr = CORR(sd.map(X), sd.map(e => e.fwd[sh]));
  let sct = `Each dot is one completed episode: how big the ${esc(xl.replace(/^the /, ''))} was, against ${avg ? `where ${esc(T)} stood on average across the sessions that followed` : `where ${esc(T)} stood ${HW(sh)} later`}.`;
  const rs = sd.length >= 3 ? SPEAR(sd.map(X), sd.map(e => e.fwd[sh])) : null;
  if(rr != null && rs != null){
    // judged on the RANKED correlation; the measured one is shown too, and when they disagree the extreme episodes doing the work are named
    sct += ` Across the ${NW(sd.length)} of them, the two are ${Math.abs(rs) < 0.2 ? 'barely related' : Math.abs(rs) < 0.5 ? 'loosely related' : 'clearly related'}` +
      (Math.abs(rs) < 0.2 ? ': a larger value has not meant a better or worse result.' : `: larger values have tended to be followed by ${rs > 0 ? 'stronger' : 'weaker'} results.`) +
      ` Ranked, the correlation is ${rs.toFixed(2)}; measured, ${rr.toFixed(2)}.`;
    if(Math.abs(rr - rs) >= 0.2){ const mx = med(sd.map(X)), far = sd.slice().sort((a, b) => Math.abs(X(b) - mx) - Math.abs(X(a) - mx)).slice(0, 2);
      sct += ` The gap between the two means a few extreme episodes carry the measured figure &mdash; here ${far.map(e => `${EPL(e)} (${(+X(e)).toFixed(1)}${isY || !PU ? '%' : ''})`).join(' and ')}.`; }
    sct += sd.length < 30 ? ' With so few points, one or two episodes can make or break a correlation, and it says nothing about cause.' : ' A correlation says nothing about cause.'; }
  // THE CALENDAR ANGLE (Brad 2026-11-03: "see if there is any calendar history around that"): which months the episodes fell in, how the latest
  // episode's month and the month after it usually go, and what the month after each earlier episode did - all from the same completed-month history
  let cal = [];
  const MON = new Map(R.monthly || []), allM = [...MON.values()];
  if(allM.length >= 24 && last){
    const st = a => ({n: a.length, up: a.filter(v => v > 0).length / a.length * 100, med: med(a)});
    const byM = {}; eps.forEach(e => { const m = +e.start.slice(5, 7); (byM[m] = byM[m] || []).push(e.start.slice(0, 4)); });
    const ord = Object.keys(byM).map(Number).sort((a, b) => byM[b].length - byM[a].length || a - b);
    cal.push(`By calendar month, the ${NW(eps.length)} episodes fell in ${ord.map(m => `${MNAME(m)} (${byM[m].join(', ')})`).join('; ')}.`);
    const lm = +last.start.slice(5, 7), nm = lm % 12 + 1, sameM = [...MON].filter(([ym]) => +ym.slice(5, 7) === lm).map(r => r[1]), nextM = [...MON].filter(([ym]) => +ym.slice(5, 7) === nm).map(r => r[1]);
    const A = st(allM), L = st(sameM), Nx = st(nextM), lym = last.start.slice(0, 7);
    let s = `The latest episode came in ${MNAME(lm)}. Across ${L.n} ${MNAME(lm)}s since ${esc(yr0)}, ${esc(T)} rose in ${L.up.toFixed(0)}% (median ${pct(L.med, 1)}), against ${A.up.toFixed(0)}% for all ${A.n} months (median ${pct(A.med, 1)}).`;
    if(per === 'month' && MON.has(lym)){ const v = MON.get(lym), worse = sameM.filter(z => z < v).length; s += ` ${MONL(lym)}'s ${pct(v, 1)} ranks ${worse === 0 ? 'as the weakest' : 'number ' + (worse + 1) + ' from the bottom'} of those ${L.n}.`; }
    cal.push(s);
    cal.push(`The month after it, ${MNAME(nm)}, has risen in ${Nx.up.toFixed(0)}% of ${Nx.n} years (median ${pct(Nx.med, 1)}).`);
    if(per === 'month'){ const fol = eps.filter(e => MON.has(NEXTYM(e.start.slice(0, 7)))).map(e => [e, MON.get(NEXTYM(e.start.slice(0, 7)))]);
      if(fol.length){ const F = st(fol.map(r => r[1])), same = fol.filter(([e]) => +e.start.slice(5, 7) === lm);
        cal.push(`After the earlier episodes, ${esc(T)} rose in the following month after ${SHARE(F.up, fol.length)} (median ${pct(F.med, 1)}), against ${A.up.toFixed(0)}% of all months.` +
          (same.length ? ` The ${MNAME(lm)} episodes before this one were followed by ${same.map(([e, v]) => `${MONL(NEXTYM(e.start.slice(0, 7)))} ${pct(v, 1)}`).join(', ')}.` : '')); } }
    cal.push(`Calendar patterns are fragile: there is one ${MNAME(nm)} a year, so ${Nx.n} of them is a small sample, and none of these calendar figures is tested.`);
  }
  return {ept, X, xl, sh, sct, cal, xpct: isY || !PU};
}
let QX = null;
function extrasHtml(){
  const b = pickHorizon(); if(!b || !R.episodes.length || !R.episodes.some(e => e.m)){ QX = null; return ''; }
  QX = rvExtras(b.h);
  return `<div class="panel"><h2>Each episode, measured (${QX.ept ? R.episodes.length : 0}, most recent first)</h2>${QX.ept}
    <h2 style="margin-top:14px">Historic reference: size of the move vs what followed</h2>
    <div id="qmscat" class="chart" style="height:380px" role="img" aria-label="Each episode's measured move against its forward return"></div><div class="note">${QX.sct}</div>
    ${QX.cal.length ? `<h2 style="margin-top:14px">The calendar angle</h2>${QX.cal.map(s => `<p class="ans">${s}</p>`).join('')}` : ''}</div>`;
}
const drawExtras = () => { if(R && QX) drawScatter('qmscat', QX.X, QX.sh, QX.xl, QX.xpct); };
function makeReview(){
  const T = R.spec.ticker, H = R.spec.horizons, t = R.truth, eps = R.episodes;
  const hs = H.filter(z => t[z] && t[z].n && t[z].up != null);
  if(!hs.length){ showErr('Not enough history to write a review.'); return; }
  const k = hs[hs.length - 1];                                     // only rvExtras' fallback: nothing in this review features one horizon
  const last = eps[eps.length - 1], yr0 = (R.history.window_first || '').slice(0, 4);
  const lastOpen = last && H.every(z => last.fwd[z] == null);
  const recent = R.now.on || (last && (Date.parse(R.now.date) - Date.parse(last.start)) / 864e5 <= 35);
  const normal = `any ${esc(T)} session in the same years${R.base_note ? ' (' + esc(R.base_note) + ')' : ''}`;
  // EVERY SESSION OF THE FORWARD PATH: per session, the share of episodes above the signal close and the median, against normal; per episode, its average across the whole span
  const P = R.paths, L0 = Math.min(Math.max(...H), P.len), byD = new Map(eps.map(e => [e.start, e]));
  const rows = []; for(let d = 1; d <= L0; d++){ const v = P.eps.map(e => e.p[d]).filter(z => z != null); if(v.length >= 3) rows.push({d, n: v.length, up: v.filter(z => z > 0).length / v.length * 100, med: med(v), base: P.base[d], bup: P.bup ? P.bup[d] : null}); }
  const D = rows.length, done = P.eps.filter(e => e.p[L0] != null).map(e => { const a = e.p.slice(1, L0 + 1), lo = Math.min(...a), hi = Math.max(...a); return {e, ep: byD.get(e.d), avg: a.reduce((u, v) => u + v, 0) / a.length, lo, hi, loD: a.indexOf(lo) + 1, hiD: a.indexOf(hi) + 1, end: e.p[L0]}; });
  eps.forEach(e => { e.fwd.avg = null; }); done.forEach(c => { if(c.ep) c.ep.fwd.avg = Math.round(c.avg * 100) / 100; });
  const {ept, X, xl, sh, sct, cal, xpct} = rvExtras(k, true);
  const SES = d => `session ${d}`, GAP = v => Math.abs(v).toFixed(1) + (PU ? ' ' + PU : ' points'), runOf = f => { let best = null, a = null; rows.forEach((r, i) => { if(f(r)){ if(a == null) a = i; const n = i - a + 1; if(!best || n > best.n) best = {n, a: rows[a].d, b: r.d}; } else a = null; }); return best; };
  const ahead = rows.filter(r => r.med > r.base).length, behind = rows.filter(r => r.med < r.base).length, moreUp = rows.filter(r => r.bup != null && r.up > r.bup).length;
  const widest = rows.length ? rows.reduce((a, b) => Math.abs(b.med - b.base) > Math.abs(a.med - a.base) ? b : a) : null;
  const common = [], odd = [];
  if(D){ const lead = ahead >= behind, run = runOf(r => lead ? r.med > r.base : r.med < r.base);
    common.push(`Reading all ${D} sessions after the signal, the median episode ran ahead of ${esc(T)}'s normal path on ${ahead} of them and behind it on ${behind}.${run && run.n > 1 ? ` The longest unbroken stretch ${lead ? 'ahead' : 'behind'} ran from session ${run.a} to session ${run.b}.` : ''}`);
    if(rows.some(r => r.bup != null)){ const hi = rows.reduce((a, b) => b.up > a.up ? b : a), lo = rows.reduce((a, b) => b.up < a.up ? b : a);
      common.push(`On ${moreUp} of the ${D} sessions, a larger share of episodes stood above the signal close than is normal. That share ranged from ${lo.up.toFixed(0)}% on ${SES(lo.d)} to ${hi.up.toFixed(0)}% on ${SES(hi.d)}.`); }
    const mh = rows.reduce((a, b) => b.med > a.med ? b : a), ml = rows.reduce((a, b) => b.med < a.med ? b : a);
    common.push(`The median episode stood at its lowest on ${SES(ml.d)} (${pct(ml.med, 1)}) and its highest on ${SES(mh.d)} (${pct(mh.med, 1)}).`); }
  if(done.length >= 3){ const below = done.filter(c => c.lo < 0).length, above = done.filter(c => c.hi > 0).length;
    common.push(`${CAP(SHARE(below / done.length * 100, done.length))} completed episodes traded below the signal close at some point, and ${SHARE(above / done.length * 100, done.length)} traded above it. The typical low was ${pct(med(done.map(c => c.lo)), 1)}, around ${SES(Math.round(med(done.map(c => c.loD))))}; the typical high was ${pct(med(done.map(c => c.hi)), 1)}, around ${SES(Math.round(med(done.map(c => c.hiD))))}.`); }
  if(done.length >= 6){ const so = done.slice().sort((a, b) => b.avg - a.avg), n3 = Math.min(5, Math.floor(so.length / 3)), top = so.slice(0, n3), bot = so.slice(-n3), yrsOf = a => a.map(c => c.e.d.slice(0, 4)).sort().join(', ');
    let w = `Averaged across every session, the ${NW(n3)} strongest episodes began in ${yrsOf(top)}; the ${NW(n3)} weakest in ${yrsOf(bot)}.`;
    const dc = a => { const m = {}; a.forEach(c => { const q = c.e.d.slice(0, 3) + '0s'; m[q] = (m[q] || 0) + 1; }); const b = Object.keys(m).sort((u, v) => m[v] - m[u])[0]; return m[b] / a.length >= 0.6 ? [m[b], b] : null; };
    [[top, 'strongest'], [bot, 'weakest']].forEach(([a, nm]) => { const c = dc(a); if(c) w += ` ${CAP(NW(c[0]))} of the ${nm} came in the ${c[1]}.`; });
    const sz = a => med(a.map(c => c.ep && X(c.ep) != null ? X(c.ep) : null)); const zt = sz(top), zb = sz(bot);
    if(zt != null && zb != null) w += ` The median size (${esc(xl.replace(/^the /, ''))}) was ${(+zt).toFixed(1)}${xpct ? '%' : ''} for the strongest and ${(+zb).toFixed(1)}${xpct ? '%' : ''} for the weakest.`;
    common.push(w); }
  const cs = hs.map(z => { const q = eps.filter(e => X(e) != null && e.fwd[z] != null); return q.length >= 5 ? SPEAR(q.map(X), q.map(e => e.fwd[z])) : null; }).filter(v => v != null);
  if(cs.length > 1){ const sa = cs.every(v => v > 0.1), sb = cs.every(v => v < -0.1);
    common.push(`Size and outcome: across the ${NW(cs.length)} horizons, the ranked correlation between the ${esc(xl.replace(/^the /, ''))} and the later return ran from ${Math.min(...cs).toFixed(2)} to ${Math.max(...cs).toFixed(2)}${sa ? ', positive throughout' : sb ? ', negative throughout' : ', with no consistent sign'}.`); }
  if(widest) odd.push(`The widest gap from normal came on ${SES(widest.d)}: a median of ${pct(widest.med, 1)} against ${pct(widest.base, 1)} normally, a difference of ${GAP(widest.med - widest.base)}.`);
  const flips = []; for(let i = 1; i < D; i++){ const was = rows[i - 1].med > rows[i - 1].base, now0 = rows[i].med > rows[i].base; if(was !== now0 && rows.slice(i, i + 5).length === 5 && rows.slice(i, i + 5).every(r => (r.med > r.base) === now0) && (!flips.length || flips[flips.length - 1].up !== now0)) flips.push({d: rows[i].d, up: now0}); }
  if(flips.length) odd.push(`The median moved ${flips.slice(0, 3).map(f => `${f.up ? 'ahead of' : 'behind'} normal on ${SES(f.d)}`).join(', then ')}, holding there for at least five sessions${flips.length > 3 ? `; ${flips.length - 3} more such turns followed` : ''}.`);
  const wins = []; if(rows.some(r => r.bup != null)){ let a = null; const flush = e => { if(a != null && e - a >= 5){ const b = rows.slice(a, e), up = b.reduce((u, r) => u + r.up, 0) / b.length, nn = b.reduce((u, r) => u + r.bup, 0) / b.length; wins.push({a: b[0].d, b: b[b.length - 1].d, up, nn}); } a = null; };
    rows.forEach((r, i) => { const on = r.bup != null && Math.abs(r.up - r.bup) >= 10, sign = i && a != null ? Math.sign(rows[a].up - rows[a].bup) === Math.sign(r.up - r.bup) : true; if(on && sign){ if(a == null) a = i; } else { flush(i); if(on) a = i; } }); flush(D);
    wins.sort((u, v) => Math.abs(v.up - v.nn) * (v.b - v.a + 1) - Math.abs(u.up - u.nn) * (u.b - u.a + 1));
    odd.push(wins.length ? `The share of episodes above the signal close differed from normal by 10 points or more for at least five sessions in a row ${wins.length === 1 ? 'once' : wins.length + ' times'}: ${wins.slice(0, 3).map(u => `sessions ${u.a} to ${u.b} (${u.up.toFixed(0)}% vs ${u.nn.toFixed(0)}%)`).join('; ')}.` : 'The share of episodes above the signal close never differed from normal by 10 points or more for five sessions in a row.'); }
  if(done.length >= 5){ const a = done.map(c => c.avg).sort((u, v) => u - v), qt = f => a[Math.min(a.length - 1, Math.floor(f * a.length))], q1 = qt(0.25), q3 = qt(0.75), iq = q3 - q1, out = done.filter(c => c.avg < q1 - 1.5 * iq || c.avg > q3 + 1.5 * iq).sort((u, v) => Math.abs(v.avg - med(a)) - Math.abs(u.avg - med(a)));
    if(out.length){ const rest = done.filter(c => !out.includes(c)), m0 = med(done.map(c => c.end)), m1 = med(rest.map(c => c.end));
      odd.push(`${CAP(NW(out.length))} episode${out.length === 1 ? ' falls' : 's fall'} well outside the usual range: ${out.slice(0, 4).map(c => `${fmtD(c.e.d)} (averaged ${pct(c.avg, 1)}, low ${pct(c.lo, 1)}, high ${pct(c.hi, 1)})`).join('; ')}. Without ${out.length === 1 ? 'it' : 'them'}, the median at session ${L0} ${Math.abs(m1 - m0) < 0.05 ? 'is unchanged at ' + pct(m0, 1) : 'moves from ' + pct(m0, 1) + ' to ' + pct(m1, 1)}.`); }
    else odd.push('No episode falls far outside the usual range.'); }
  const pend = P.eps[P.eps.length - 1]; if(pend && pend.p[L0] == null){ let dn0 = 0; for(let d = 1; d <= L0; d++) if(pend.p[d] != null) dn0 = d; const row = rows.find(r => r.d === dn0);
    if(dn0 && row) odd.push(`The latest episode is ${dn0} session${dn0 === 1 ? '' : 's'} in, at ${pct(pend.p[dn0], 1)}, against a median of ${pct(row.med, 1)} at the same point. It is not in the figures above beyond the sessions it has completed.`); }
  // HOW UNUSUAL: how often, how spread out, and where the latest one ranks
  const N = R.n.episodes, DAY = 864e5, yrs = Math.max((Date.parse(R.history.window_last) - Date.parse(R.history.window_first)) / (365.25 * DAY), 0.05), perY = N / yrs;
  const span = yrs < 1.5 ? `${Math.max(1, Math.round(yrs * 12))} months` : `${Math.round(yrs)} years`;
  const rarity = perY <= 0.2 ? 'very rare' : perY <= 1 ? 'rare' : perY <= 3 ? 'uncommon' : perY <= 8 ? 'occasional' : 'common';
  const often = perY >= 1 ? (perY < 1.5 ? 'about once a year' : `about ${perY.toFixed(0)} times a year`) : `about once every ${DUR(365.25 / perY * 1)}`;
  const unusual = [`${esc(T)} met this condition on ${R.n.signal_days.toLocaleString()} of ${R.n.sessions.toLocaleString()} sessions since ${esc(yr0)} (${(R.n.signal_days / R.n.sessions * 100).toFixed(1)}%). Grouped, that is ${NW(N)} separate episode${N === 1 ? '' : 's'}, ${often}.`];
  if(eps.length >= 3){ const g = eps.slice(1).map((e, i) => ({d: (Date.parse(e.start) - Date.parse(eps[i].start)) / DAY, a: eps[i], b: e})), mg = med(g.map(y => y.d)), lg = g.reduce((a, b) => b.d > a.d ? b : a), pv = g[g.length - 1];
    unusual.push(`The typical wait between episodes has been ${DUR(mg)}. The longest stretch without one ran ${DUR(lg.d)}, from ${fmtD(lg.a.start)} to ${fmtD(lg.b.start)}. The latest episode came ${DUR(pv.d)} after the one before it.`); }
  const dec = {}; eps.forEach(e => { const d = e.start.slice(0, 3) + '0s'; dec[d] = (dec[d] || 0) + 1; });
  const decs = Object.keys(dec).sort(), n5 = eps.filter(e => Date.parse(R.history.window_last) - Date.parse(e.start) <= 5 * 365.25 * DAY).length;
  if(decs.length > 1) unusual.push(`They are spread unevenly through time: ${decs.map(d => `${dec[d]} in the ${d}`).join(', ')}.${yrs > 7 ? ` ${CAP(NW(n5))} came in the last five years.` : ''}`);
  const ms = eps.filter(e => X(e) != null);
  if(last && X(last) != null && ms.length >= 3){ const rk = ms.slice().sort((a, b) => Math.abs(X(b)) - Math.abs(X(a))).indexOf(last) + 1, fv = (+X(last)).toFixed(1) + (xpct ? '%' : '');
    unusual.push(`By size, the latest episode (${fmtD(last.start)}, ${esc(xl)} of ${fv}) ranks ${rk === 1 ? 'as the largest' : ORD(rk) + ' largest'} of the ${NW(ms.length)} on record.`); }
  // headline + dek
  const head = `${CAP(rarity)} for ${esc(T)}: ${N} episode${N === 1 ? '' : 's'} in ${span}, and what came next`;
  const dek = `Each time ${esc(R.desc)}, we tracked what came next. ${CAP(NW(N))} episode${N === 1 ? '' : 's'} since ${esc(yr0)}.` +
    (FOCUS ? ` This review covers only the ${esc(FOCUS.label)} period: the episodes from ${fmtD(FOCUS.start)} on, each compared with that period's own normal.` : '');
  // lede
  let lede = `Since ${esc(yr0)}, this has happened ${NW(N)} time${N === 1 ? '' : 's'}${last ? ', most recently on ' + fmtD(last.start) : ''}.`;
  if(R.now.on) lede += ` It is on again as of the latest session (${fmtD(R.now.date)}).`;
  if(lastOpen) lede += ` That latest episode is too recent to have an outcome yet, so its outcome is not in the figures below.`;
  // what followed: the whole set of horizons at once, then the arc from first to last
  const rngOf = z => { const a = eps.map(e => e.fwd[z]).filter(v => v != null); return a.length ? {lo: Math.min(...a), hi: Math.max(...a), n: a.length} : null; };
  // the odds of a large move: how far, not just which way
  const bz = hs.filter(z => t[z].big), bigP = [];
  let bigT = '';
  if(bz.length){ const sz = v => PU ? v.toFixed(2) + ' ' + PU : v.toFixed(1) + '%', rg0 = f => { const a = bz.map(z => f(t[z].big)); const lo = Math.min(...a).toFixed(0), hi = Math.max(...a).toFixed(0); return lo === hi ? lo + '%' : `${lo}% to ${hi}%`; };
    bigP.push(`Finishing higher says nothing about how far. So we also looked at how often ${esc(T)} made a large move. &ldquo;Large&rdquo; means at least the size of the largest quarter of its ordinary moves over the same span, the same size up and down: from ${sz(t[bz[0]].big.T)} over ${HW(bz[0])} to ${sz(t[bz[bz.length - 1]].big.T)} over ${HW(bz[bz.length - 1])}.`);
    bigP.push(`Large gains followed ${rg0(b => b.up)} of readings, against ${rg0(b => b.bup)} normally. Large losses followed ${rg0(b => b.dn)}, against ${rg0(b => b.bdn)} normally. Large moves in either direction followed ${rg0(b => b.either)}, against ${rg0(b => b.beither)} normally.`);
    let wd = null; bz.forEach(z => [['up', 'bup', 'large gains'], ['dn', 'bdn', 'large losses'], ['either', 'beither', 'large moves in either direction']].forEach(q => { const b = t[z].big, g = b[q[0]] - b[q[1]]; if(!wd || Math.abs(g) > Math.abs(wd.g)) wd = {z, b, q, g}; }));
    if(wd) bigP.push(`The widest departure from normal was in ${wd.q[2]} after ${HW(wd.z)}: ${wd.b[wd.q[0]].toFixed(0)}% of readings, against ${wd.b[wd.q[1]].toFixed(0)}% normally. A study can look ordinary on whether price finished higher and very different on how far it moved, so we show both.`);
    bigT = `<div class="tw"><table><thead><tr><th>After</th><th>A move of at least</th><th>Up that far</th><th>Normally</th><th>Down that far</th><th>Normally</th><th>Either way</th><th>Normally</th></tr></thead><tbody>` +
      bz.map(z => { const b = t[z].big; return `<tr><td><b>${HW(z)}</b></td><td>${sz(b.T)}</td><td><b>${b.up.toFixed(0)}%</b></td><td>${b.bup.toFixed(0)}%</td><td><b>${b.dn.toFixed(0)}%</b></td><td>${b.bdn.toFixed(0)}%</td><td><b>${b.either.toFixed(0)}%</b></td><td>${b.beither.toFixed(0)}%</td></tr>`; }).join('') + `</tbody></table></div>`; }
  const span0 = f => { const a = hs.map(z => f(t[z])); return [Math.min(...a), Math.max(...a)]; }, [u0, u1] = span0(y => y.up), [b0, b1] = span0(y => y.bup), [m0, m1] = span0(y => y.med), [n0, n1] = span0(y => y.bmed);
  let fol = `From ${HW(hs[0])} out to ${HW(hs[hs.length - 1])}, the share of readings that finished higher ran from ${u0.toFixed(0)}% to ${u1.toFixed(0)}%, against ${b0.toFixed(0)}% to ${b1.toFixed(0)}% for ${normal}. The median move ran from ${pct(m0, 1)} to ${pct(m1, 1)}, against ${pct(n0, 1)} to ${pct(n1, 1)} normally.`;
  if(hs.length > 1){ const a = t[hs[0]], z = t[hs[hs.length - 1]];
    const sa = Math.abs(a.diff) < 5 ? 0 : Math.sign(a.diff), sz = Math.abs(z.diff) < 5 ? 0 : Math.sign(z.diff);
    if(sa !== sz) fol += ` The picture shifts with time: after ${HW(hs[0])} the episodes ran ${sa > 0 ? 'ahead of' : sa < 0 ? 'behind' : 'in line with'} normal (${a.up.toFixed(0)}% vs ${a.bup.toFixed(0)}%), and by ${HW(hs[hs.length - 1])} they were ${sz > 0 ? 'ahead of' : sz < 0 ? 'behind' : 'in line with'} it (${z.up.toFixed(0)}% vs ${z.bup.toFixed(0)}%).`;
    else fol += ` The read is similar across horizons: from ${HW(hs[0])} to ${HW(hs[hs.length - 1])} the episodes ran ${sa > 0 ? 'ahead of' : sa < 0 ? 'behind' : 'in line with'} normal.`; }
  // what the record can't tell us
  const cav = [`This is an observational study: it records what followed each episode, not why. It does not account for the market backdrop, the news, or anything else happening at the time.`];
  const xn = t[hs[hs.length - 1]].n;
  if(xn < 30) cav.push(`At the longest horizon there ${xn === 1 ? 'is one independent reading' : 'are ' + NW(xn) + ' independent readings'}, a small sample. Each one moves the share finishing higher by about ${(100 / Math.max(xn, 1)).toFixed(0)} percentage points, so a couple of outcomes going the other way would change the picture.`);
  if(done.length >= 6){ const m = Math.floor(done.length / 2), A = done.slice(0, m), B = done.slice(m), ua = med(A.map(c => c.avg)), ub = med(B.map(c => c.avg));
    cav.push(`Splitting them in half: the ${NW(A.length)} earliest (${A[0].e.d.slice(0, 4)}&ndash;${A[A.length - 1].e.d.slice(0, 4)}) averaged ${pct(ua, 1)} across every session, at the median; the ${NW(B.length)} most recent (${B[0].e.d.slice(0, 4)}&ndash;${B[B.length - 1].e.d.slice(0, 4)}), ${pct(ub, 1)}.${Math.sign(ua) !== Math.sign(ub) ? ' Different eras tell different stories, and the overall figure averages them.' : ''}`); }
  let rg = null; R.regimes.forEach((g, gi) => { if(!gi || (FOCUS && !((g.start || '') > FOCUS.start))) return; H.forEach(z => { const y = g.h[z], f = t[z]; if(!y || !y.n || y.n < 5 || !f || f.diff == null || y.diff == null) return;
    const gap = y.diff - f.diff; if(!rg || Math.abs(gap) > Math.abs(rg.gap)) rg = {g, z, y, gap}; }); });
  if(rg && Math.abs(rg.gap) >= 15) cav.push(`Recent history reads differently. In the &ldquo;${esc(rg.g.label)}&rdquo; window (episodes from ${fmtD(rg.g.start)} on), ${esc(T)} finished higher after ${HW(rg.z)} following ${SHARE(rg.y.up, rg.y.n)} episodes, against ${rg.y.bup.toFixed(0)}% normally. That is a smaller sample, and a window chosen after the fact flatters whatever it shows.`);
  if(bz.length) cav.push(`Large moves in either direction often simply reflect a volatile period, so a higher share of them describes how turbulent the backdrop was as much as anything about the event itself.`);
  if(D > 1) cav.push(`Reading every session is a way of describing the path, not ${D} separate observations. Each session builds on the one before it, so a long run ahead of or behind normal can come from just a few days early on.`);
  if(H.length > 1) cav.push(`We show ${NW(H.length)} horizons. Looking at several raises the odds that one of them looks notable by luck.`);
  // does every piece matter (multi-condition questions)
  const parts = (R.parts || []).map(p => { const zs = hs.filter(z => p.h[z] && p.h[z].n && p.h[z].up != null); if(!zs.length) return '';
    return `After ${zs.join(', ')} sessions, ${esc(T)} finished higher ${zs.map(z => t[z].up.toFixed(0) + '%').join(', ')} of the time with every condition, and ${zs.map(z => p.h[z].up.toFixed(0) + '%').join(', ')} without &ldquo;${esc(p.drop)}&rdquo;. Normally: ${zs.map(z => p.h[z].bup.toFixed(0) + '%').join(', ')}.`; }).filter(Boolean);
  // where things stand
  let now = '';
  if(R.now.on) now = `${esc(T)} meets the condition as of ${fmtD(R.now.date)}, closing at ${R.now.close}. What follows has not happened yet; the history above is the only guide, and it is the limited one described.`;
  else if(lastOpen){ const sc = R.now.close / last.close * 100 - 100;
    now = `The newest episode is still playing out. ${esc(T)} closed at ${last.close} on ${fmtD(last.start)}; as of ${fmtD(R.now.date)} it was at ${R.now.close}, ${pct(sc, 1)} since. Its outcome is not part of any figure in this review.`; }
  else if(last) now = `${esc(T)} does not meet the condition as of ${fmtD(R.now.date)}. The last episode was ${fmtD(last.start)}.`;
  const fm = R.forming; if(fm && !R.now.on) now += ` The ${esc(fm.per)} in progress (through ${fmtD(fm.date)}) ${fm.on ? 'would qualify if it closed this way' : 'does not qualify so far'}; a ${esc(fm.per)} counts only once it is over.`;
  // the page
  const facts = `<div class="facts"><div><span>Episodes</span><b>${N}</b><span>${esc(yr0)}&ndash;${esc((R.history.window_last || '').slice(0, 4))}</span></div>
    <div><span>How often</span><b>${perY >= 1 ? perY.toFixed(1) + ' a year' : '1 per ' + (1 / perY).toFixed(1) + ' yrs'}</b><span>${esc(rarity)}</span></div>
    <div><span>Ahead of normal</span><b>${ahead} of ${D}</b><span>sessions after the signal</span></div>
    <div><span>Widest gap from normal</span><b class="${widest ? cl(widest.med - widest.base) : ''}">${widest ? (widest.med >= widest.base ? '+' : '-') + GAP(widest.med - widest.base).replace(' points', ' pts') : '&mdash;'}</b><span>${widest ? SES(widest.d) : ''}</span></div></div>`;
  const tbl = `<div class="tw"><table><thead><tr><th>After</th><th>Finished higher</th><th>Normally</th><th>Median</th><th>Normal median</th><th>Worst</th><th>Best</th><th>Readings</th></tr></thead><tbody>` +
    hs.map(z => { const y = t[z], g = rngOf(z); return `<tr><td><b>${HW(z)}</b></td><td><b>${y.up.toFixed(0)}%</b></td><td>${y.bup.toFixed(0)}%</td><td class="${cl(y.med)}">${pct(y.med, 1)}</td><td>${pct(y.bmed, 1)}</td><td class="${g ? cl(g.lo) : ''}">${g ? pct(g.lo, 1) : '&mdash;'}</td><td class="${g ? cl(g.hi) : ''}">${g ? pct(g.hi, 1) : '&mdash;'}</td><td>${y.n}</td></tr>`; }).join('') + `</tbody></table></div><div class="note">Finished higher and the medians use independent readings: qualifying sessions more than the horizon apart, so the count differs by horizon and from the episode count. Worst and best span every completed episode.</div>`;
  const ch = Math.min(Math.max(...H), R.paths.len);
  const disc = `${RV_DISCLOSURE_APPROVED ? '' : '<span class="draft">DRAFT DISCLOSURE &mdash; pending compliance review. Not for distribution until approved.</span><br>'}
    This review describes how ${esc(T)} has behaved in the past after a defined price condition. It is research, not a recommendation to buy, sell or hold any security,
    and it does not describe any account's actual trading. The results are hypothetical: they come from applying a rule to historical prices with the benefit of hindsight,
    and they exclude fees, taxes and trading costs. Past performance does not guarantee future results. Small samples can produce results that look meaningful by chance,
    and examining several horizons increases that risk. &ldquo;Normally&rdquo; means ${normal}. Episodes are qualifying sessions more than ${R.spec.gap || 10} sessions apart;
    hit rates and medians use independent episodes. Data: ${esc(R.source)}, ${esc(R.history.window_first)} to ${esc(R.history.window_last)}. Prepared by AlphaQuery Research.`;
  const asof = new Date().toLocaleDateString('en-US', {dateStyle:'long'});
  $('reviewWrap').innerHTML = `<div class="review" id="review">
    <div class="mast"><span>AlphaQuery Research &middot; Study Review</span><span>${esc(asof)}</span></div>
    <div class="kick">${esc(T)}${recent && last ? `<span class="new">${R.now.on ? 'On as of ' + fmtD(R.now.date) : 'Latest: ' + fmtD(last.start)}</span>` : ''}</div>
    <h1>${head}</h1><p class="dek">${dek}</p>${facts}
    <p>${lede}</p>
    <h3>How unusual is this?</h3>${unusual.map(u => `<p>${u}</p>`).join('')}
    <h3>What followed</h3><p>${fol}</p>
    ${tbl}
    ${bigP.length ? `<h3>The odds of a large move</h3>${bigP.map(c => `<p>${c}</p>`).join('')}${bigT}` : ''}
    <h3>Every episode, ${HW(ch)} forward</h3><div id="rvchart" class="chart" style="height:380px" role="img" aria-label="Forward path after each episode"></div>
    <div class="note">Each thin line is one episode (green finished higher, red lower); the bold line is the median episode; the dashed line is ${esc(T)}'s normal path over the same span.</div>
    <h3>Across every session: what the episodes had in common</h3>${common.map(c => `<p>${c}</p>`).join('')}
    ${P.bup ? `<div id="rvdays" class="chart" style="height:300px" role="img" aria-label="Share of episodes above the signal close on each session after it, against normal"></div>
    <div class="note">The solid line is the share of episodes standing above the signal close on each session after it; the dashed line is the same share for any ${esc(T)} session.</div>` : ''}
    <h3>Across every session: where they broke from the pattern</h3>${odd.map(c => `<p>${c}</p>`).join('')}
    ${now ? `<h3>Where things stand</h3><p>${now}</p>` : ''}
    <h3>What the record can't tell us</h3>${cav.map(c => `<p>${c}</p>`).join('')}
    ${parts.length ? `<h3>How each condition shapes the record</h3>${parts.map(c => `<p>${c}</p>`).join('')}` : ''}
    ${cal.length ? `<h3>The calendar angle</h3>${cal.map(c => `<p>${c.replace('and none of these calendar figures is tested', 'and these figures are descriptive only')}</p>`).join('')}` : ''}
    <h3>Each episode, measured</h3>${ept}
    <h3>Historic reference: size of the move vs what followed</h3><div id="rvscat" class="chart" style="height:380px" role="img" aria-label="Scatter of each episode's measured move against its forward return"></div>
    <div class="note">${sct}</div>
    <div class="disc">${disc}</div>
    <div class="bact"><button type="button" id="rvpdf">Download client PDF</button><button type="button" class="sec" id="rvx">Close</button></div></div>`;
  RVDRAW = () => { drawChart('rvchart', ch, 0); drawScatter('rvscat', X, sh, xl, xpct);
    if(window.Plotly && $('rvdays')) Plotly.react('rvdays', [{x: rows.map(r => r.d), y: rows.map(r => r.up), mode:'lines', name:'episodes above the signal close', line:{width:3, color:'#1B7A6E'}}, {x: rows.map(r => r.d), y: rows.map(r => r.bup), mode:'lines', name:'normal', line:{width:2, dash:'dash', color:'#5F6E78'}}],
      {margin:{l:52, r:14, t:30, b:40}, paper_bgcolor:'#fff', plot_bgcolor:'#fff', hovermode:'x unified', xaxis:{title:'sessions after the signal', gridcolor:'#EEF1F3', zeroline:false}, yaxis:{title:'share above the signal close', range:[0, 100], gridcolor:'#EEF1F3', ticksuffix:'%'}, legend:{orientation:'h', y:1.02, yanchor:'bottom', x:1, xanchor:'right'}}, {displaylogo:false, responsive:true});
    if(CLIENT) rptLayout(true); }; RVDRAW();   // again once Plotly loads
  $('rvpdf').onclick = () => { CLIENT = true; document.body.classList.add('qm-client'); rptLayout(true); setTimeout(() => window.print(), 450); };
  $('rvx').onclick = () => { $('reviewWrap').innerHTML = ''; };
  $('review').scrollIntoView({behavior:'smooth', block:'start'});
}

// ---- RECENCY FOCUS (Brad 2026-11-03: "if I click on the time frame showing Oct 30 2023, then lets only extrapolate that period of time and events; we
// could run it against the previous data to show net differentials ... My focus is recency vs the older studies") ----
// Focus = the same spec re-run with start = the window's start (signals, base, episodes, regimes of THAT period - warm-ups still use the full history,
// so nothing is look-ahead) AND with end = the day before (everything older). Each period is judged against ITS OWN normal, so a stronger market drift
// in recent years never counts as an edge; the change in edge is then tested (two-proportion, approximate) - a recent window that merely looks better
// is not evidence until the gap is unlikely by chance at those sample sizes.
let FOCUS = null, FULLR = null, OLDR = null, WDONE = false;
const WINQ = new URLSearchParams(location.search).get('win');
const DAYB = s => { const d = new Date(s + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() - 1); return d.toISOString().slice(0, 10); };
const PHI = z => { const u = 1 / (1 + 0.2316419 * Math.abs(z)), f = 0.3989423 * Math.exp(-z * z / 2) * u * (0.3193815 + u * (-0.3565638 + u * (1.781478 + u * (-1.821256 + u * 1.330274)))); return z > 0 ? 1 - f : f; };
async function focusWindow(gi){
  const base = FULLR || R, g = base && base.regimes[gi]; if(!g || !g.start || busy) return;
  busy = true; showErr(''); $('briefWrap').innerHTML = ''; $('reviewWrap').innerHTML = '';
  $('res').insertAdjacentHTML('afterbegin', `<div class="busy" id="fbusy">Running ${esc(g.label)} on its own, and everything before it&hellip;</div>`);
  try {
    const sp = Object.assign({}, base.spec); delete sp.warn; delete sp.notes;
    const [a, o] = await Promise.all([post('/api/ask', {spec: Object.assign({}, sp, {start: g.start, end: null})}),
                                      post('/api/ask', {spec: Object.assign({}, sp, {start: null, end: DAYB(g.start)})})]);
    if(a.error) throw new Error(a.error); if(o.error) throw new Error('the older period: ' + o.error);
    FULLR = base; OLDR = o; R = a; FOCUS = {label: g.label, start: g.start}; CHW = Math.max(0, R.regimes.findIndex(x => x.start === g.start)); render();
  } catch(e){ const fb = $('fbusy'); if(fb) fb.remove(); showErr('Could not run that window: ' + e.message); }
  finally { busy = false; }
}
function unfocus(){ if(!FULLR) return; R = FULLR; FULLR = OLDR = FOCUS = null; CHW = 0; $('briefWrap').innerHTML = ''; $('reviewWrap').innerHTML = ''; render(); }
function focusHtml(){
  if(!FOCUS || !OLDR) return '';
  return `<div class="focus"><span><b>Focus: ${esc(FOCUS.label)}</b> &mdash; every number on this page now uses only the episodes and sessions from ${fmtD(FOCUS.start)} on, judged against that period's own normal.</span><button type="button" class="sec" id="unf">Back to full history</button></div>` +
    `<div class="panel"><h2>Recent vs older &middot; ${esc(FOCUS.label)} vs everything before it</h2>${compareHtml(false)}</div>`;
}
function compareHtml(client){
  if(!FOCUS || !OLDR) return '';
  const H = R.spec.horizons, A = OLDR.truth, B = R.truth, y0 = (OLDR.history.window_first || '').slice(0, 4), y1 = (OLDR.history.window_last || '').slice(0, 4), lab = esc(FOCUS.label);
  const rows = H.map(k => { const a = A[k], b = B[k]; if(!a || !b || !a.n || !b.n || a.up == null || b.up == null) return null;
    const ea = a.up - a.bup, eb = b.up - b.bup, d = eb - ea, pa = a.up / 100, pb = b.up / 100;
    const se = Math.sqrt(pa * (1 - pa) / a.n + pb * (1 - pb) / b.n) * 100, pz = se > 0 ? Math.min(1, 2 * (1 - PHI(Math.abs(d) / se))) : null;
    const ma = a.med != null && a.bmed != null ? a.med - a.bmed : null, mb = b.med != null && b.bmed != null ? b.med - b.bmed : null;
    return {k, a, b, ea, eb, d, pz, ma, mb}; }).filter(Boolean);
  if(!rows.length) return `<p class="ans">Not enough completed episodes in one of the two periods to compare.</p>`;
  const HX = client ? HW : HL, test = client ? 'our test' : 'the house test';
  const tb = rows.filter(r => r.b.tested).map(r => HX(r.k)), ta = rows.filter(r => r.a.tested).map(r => HX(r.k));
  const big = rows.slice().sort((x, z) => Math.abs(z.d) - Math.abs(x.d))[0], sig = rows.filter(r => r.pz != null && r.pz < 0.10);
  const ed = v => v == null ? '&mdash;' : `<span class="${cl(v)}">${v > 0 ? '+' : ''}${(+v).toFixed(1)} pts</span>`, mdx = v => v == null ? '&mdash;' : `<span class="${cl(v)}">${pct(v, 1)}</span>`;
  let s = `<p class="ans ${tb.length ? 'pass' : 'fail'}"><b>${lab} on its own ${tb.length ? 'passes ' + test + ' at ' + tb.join(', ') : 'does not pass ' + test + ' at any horizon'}</b> (${R.n.episodes} episode${R.n.episodes === 1 ? '' : 's'}, against its own normal). ` +
    `Before it (${esc(y0)}&ndash;${esc(y1)}, ${OLDR.n.episodes} episodes): ${ta.length ? 'passes at ' + ta.join(', ') : 'does not pass at any horizon'}.</p>`;
  s += `<p class="ans"><b>Biggest change:</b> at ${HX(big.k)} the edge over normal went from ${ed(big.ea)} before to ${ed(big.eb)} in ${lab} &mdash; ${ed(big.d)} net. ` +
    (big.pz == null ? '' : `A change that size between samples of ${big.a.n} and ${big.b.n} episodes would turn up by chance ${ONEIN(big.pz)} (p ${pvF(big.pz)}). `) +
    (sig.length ? `<b>That is evidence the pattern has changed</b>${sig.length > 1 || sig[0].k !== big.k ? ' (at ' + sig.map(r => HX(r.k)).join(', ') + ')' : ''}.` : 'Not enough evidence that the pattern has really changed &mdash; the recent sample may simply be noisy.') + `</p>`;
  s += `<div class="tw"><table><thead><tr><th>After</th><th>Before: higher vs normal</th><th>Edge</th><th>${lab}: higher vs normal</th><th>Edge</th><th>Net change</th><th>Median vs normal (before &rarr; recent)</th><th>p (change)</th></tr></thead><tbody>` +
    rows.map(r => `<tr><td><b>${HX(r.k)}</b></td><td>${r.a.up.toFixed(0)}% vs ${r.a.bup.toFixed(0)}%<span class="s">n${r.a.n}${r.a.tested ? ' &middot; tested' : ''}</span></td><td>${ed(r.ea)}</td>` +
      `<td>${r.b.up.toFixed(0)}% vs ${r.b.bup.toFixed(0)}%<span class="s">n${r.b.n}${r.b.tested ? ' &middot; tested' : ''}</span></td><td>${ed(r.eb)}</td><td><b>${ed(r.d)}</b></td><td>${mdx(r.ma)} &rarr; ${mdx(r.mb)}</td><td>${pvF(r.pz)}</td></tr>`).join('') + `</tbody></table></div>`;
  s += `<div class="note">Edge = how much more often the move finished higher than in an ordinary session OF THE SAME PERIOD, so a stronger market drift in recent years is not counted as an edge. Net change = recent edge minus older edge; p tests that change (two-proportion, approximate, treating each period's normal as known). The windows are preset stop points, but comparing several and keeping the one that differs most raises the odds of a false difference.</div>`;
  return s;
}

// ---- start ----
EXAMPLES.forEach(t => { const s = document.createElement('span'); s.textContent = t; s.tabIndex = 0; s.onclick = () => { $('q').value = t; run({q: t}); }; s.onkeydown = e => { if(e.key === 'Enter') s.click(); }; $('ex').append(s); });
$('go').onclick = () => { const v = $('q').value.trim(); if(v.length < 3) return showErr('Ask a question.'); run({q: v}); };
$('q').addEventListener('keydown', e => { if(e.key === 'Enter' && (e.ctrlKey || e.metaKey)) $('go').click(); });
$('rerun').onclick = () => run({spec: readEditor()});
$('addc').onclick = () => $('conds').append(condRow({kind:'move', n:1, side:'down', pct:2}));
const s = document.createElement('script'); s.src = 'https://cdn.plot.ly/plotly-2.27.0.min.js'; s.onload = () => { if(R){ drawChart('chart', CHH, CHW); drawRolling(); drawExtras(); } else if(PR && $('pchart')) renderPooled(); else if(IR && $('ichart')) renderIntraday(); if(RVDRAW) RVDRAW(); }; document.head.append(s);
const qs = new URLSearchParams(location.search).get('q'); if(qs){ $('q').value = qs; run({q: qs}); }
})();
"""


def build():
    now = pd.Timestamp.now()
    html = ('<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Query Machine</title><style>{QL.PAGE_CSS}</style><style>{CSS}</style></head><body>'
            + _build_research_nav_html("QUERY MACHINE", "")
            + _aq_chrome_header("Query Machine", "Ask any price-condition question - graded by the truth test, in every regime window - and turn it into a trading brief")
            + '<div class="wrap"><h1>Query Machine</h1>'
            '<p class="intro">Ask in plain English: a ticker, a future (SI=F), an index or a ratio (A/B), and the conditions. The machine reads it into '
            'conditions you can edit, runs the full daily history, grades every horizon against normal, repeats the test in each regime window, '
            'draws every episode\'s path - and builds a trading brief you can send straight to the desk.</p>'
            + BODY + f"<script>{JS}</script></div>"
            + _aq_chrome_footer(f"Built {now:%b %d, %Y} &middot; Engine: daily adjusted prices (Yahoo) &middot; Research, not investment advice")
            + "</body></html>")
    out = WEB / "query_machine.html"
    out.write_text(html, encoding="utf-8")
    print(f"Saved: {out} ({len(html):,} bytes)")


if __name__ == "__main__":
    build()
