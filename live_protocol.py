"""
Live Trading Protocol — the active trade book
=============================================
Turns published AlphaQuery trade dossiers into live, auto-marked positions.
Each trade is defined once (thesis, entry, sizing, targets, stops, time-stops,
invalidation) and this script re-marks it every build against the live
(~15-min delayed) yfinance price: current level, P&L, sessions-in-trade,
distance to each target / stop, time-stop countdown, and a status verdict.

Seed book (triggered / live as of Jul 2026):
  1. NVDA 65-Day Low Reversal ............. AQI-TR-2026-007  (long NVDA, rent-the-bounce)
  2. AAPL/NVDA Breakout-After-Base ........ Trade Execution Proposal (long AAPL / short NVDA ratio)
  3. IWF/IWD STORM short .................. AQI-RN-2026-0707 (short IWF/IWD = long IWD / short IWF)

Outputs: web/live_protocol.html, blotter.html, ladders.html, storm_blotter.html, production.html, prod_pnl.html, portfolio.html.
Those pages and the book JSON under web/data are desk-only on the public site (web/desk_gate.js).
A rebuild still writes them; the worker refuses them without the desk session. Renaming a file
requires the same name in desk_gate.js or the next deploy publishes it.
Source dossiers: web/reports/*.pdf
"""
import vehicle; vehicle.guard(__file__)     # DEMO frozen at the 2026-10-21 close - live trading reads IBKR (vehicle.py)
import sys, os, json
from pathlib import Path
import numpy as np
import pandas as pd
try:                                    # Windows console/log is cp1252; status strings carry ≥/·/— etc.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).parent))
from export_dashboard import (_build_research_nav_html, _aq_chrome_header,
                              _aq_chrome_footer, _fmt_stamp, _fmt_date, _scan_fetch, _soybean_series, _rvx_series, _ust2y_series)
INTRADAY = bool(os.environ.get("AQ_INTRADAY"))

WEB = Path(__file__).parent / "web"; WEB.mkdir(exist_ok=True)
ACCENT = "#6554C0"

BLOTTER_TMPL = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Blotter</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}
a{color:#0052CC;text-decoration:none}
.wrap{max-width:1240px;margin:0 auto;padding:16px}
.intro{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}
.bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.btn{font-size:11.5px;font-weight:700;padding:7px 13px;border:1px solid #C8A97A;background:#fff;color:#5A4A38;border-radius:6px;cursor:pointer}
.btn:hover{background:#F0E6D3}
.btn.pri{background:#6554C0;color:#fff;border-color:#6554C0}
.btn.pri:hover{background:#5646a8}
.btn.dgr{color:#B22222;border-color:#E0B4B4}
.spacer{margin-left:auto;font-size:11px;color:#8B6F47}
table.bl{width:100%;border-collapse:collapse;font-size:12px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}
table.bl th{background:#2C1A0A;color:#F5DEB3;padding:8px 7px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}
table.bl th.lft{text-align:left}
table.bl td{padding:3px 5px;border-bottom:1px solid #F0E6D3;text-align:right;font-variant-numeric:tabular-nums}
table.bl td.lft{text-align:left}
table.bl tr:hover td{background:#FBF6EC}
table.bl input,table.bl select{width:100%;border:1px solid transparent;background:transparent;font:inherit;font-size:12px;padding:4px 5px;border-radius:4px;text-align:right;font-variant-numeric:tabular-nums;color:#2C1A0A}
table.bl input.lft{text-align:left}
table.bl input:focus,table.bl select:focus{outline:none;border-color:#6554C0;background:#fff}
table.bl input[type=date]{font-size:11px;color:#5C4A38}
.cpnl{font-weight:800} .up{color:#1B7A43} .dn{color:#B22222}
.cpnl.breach{color:#B22222;background:#FBE9E7}
.navin{font-size:11px;font-weight:700;color:#5C4A38;display:inline-flex;align-items:center;gap:2px;border:1px solid #C8A97A;background:#fff;border-radius:6px;padding:5px 9px}
.navin input{width:88px;border:none;background:transparent;font:inherit;font-weight:800;color:#2C1A0A;text-align:right;outline:none}
.portsum{display:flex;flex-wrap:wrap;gap:0;background:#2C1A0A;border-radius:8px;overflow:hidden;margin-bottom:10px}
.psg{flex:1;min-width:120px;padding:9px 15px;border-right:1px solid rgba(245,222,179,.15)}
.psg:last-child{border-right:none}
.psl{font-size:9.5px;font-weight:800;color:#C8A97A;text-transform:uppercase;letter-spacing:.5px}
.psv{font-size:17px;font-weight:800;color:#F5DEB3;font-variant-numeric:tabular-nums;margin-top:2px}
.psv.up{color:#5FCf8a} .psv.dn{color:#F08a80}
.pss{font-size:10px;color:#9A8062;margin-top:1px}
.marks{font-size:11px;color:#8B6F47;margin:0 2px 10px;display:flex;align-items:center;gap:7px}
.marks .dot{width:7px;height:7px;border-radius:50%;background:#1B7A43;display:inline-block}
.marks .dot.prov{background:#B8860B}
.riskmon{font-size:12px;color:#5C4A38;line-height:1.5;background:#fff;border:1px solid #E8D5B0;border-left:4px solid #C8A97A;border-radius:6px;padding:9px 13px;margin-bottom:12px}
.riskmon.ok{border-left-color:#1B7A43} .riskmon.breach{border-left-color:#B22222;background:#FDF3F2}
.rm-ok{color:#1B7A43;font-weight:700} .rm-bad{color:#B22222;font-weight:800}
.st{font-size:10px;font-weight:800;padding:2px 7px;border-radius:10px;white-space:nowrap}
.st.open{background:#EAF0FB;color:#2D6A9F} .st.closed{background:#E4F2E9;color:#1B7A43} .st.na{background:#F0E6D3;color:#8B6F47}
.st.partial{background:#FBEBD2;color:#8A5A00}
.xb{border:none;background:none;color:#B22222;font-size:16px;cursor:pointer;line-height:1;padding:0 4px}
.arb{border:1px solid #C8A97A;background:#fff;color:#6B563A;font-size:12px;font-weight:800;cursor:pointer;line-height:1;padding:2px 6px;border-radius:5px;margin-right:3px}
.arb:hover{background:#F0E6D3} .arb.done{border-color:#BFE0C8;color:#1B7A43;background:#EAF3EC;cursor:default}
tfoot td{background:#FBF7EF;font-weight:800;border-top:2px solid #C8A97A;padding:8px 7px}
.note{font-size:11px;color:#8B6F47;margin-top:10px;line-height:1.55}
.cx{cursor:pointer;color:#6554C0;font-weight:800;-webkit-user-select:none;user-select:none;text-align:center}
.cx:hover{color:#4a3a94}
input.fillin{width:52px}
/* ── exit-plan panel ─────────────────────────────────────────────── */
.planwrap{background:#FCFAF5;border:1px solid #E8D5B0;border-radius:8px;margin:2px 0 6px;padding:11px 13px}
.planhd{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:9px}
.planhd b{font-size:12.5px;color:#2C1A0A}
.pill{font-size:10px;font-weight:800;padding:2px 8px;border-radius:10px;background:#EFE7D6;color:#6B563A}
.callout{font-size:11.5px;font-weight:700;padding:6px 11px;border-radius:6px;margin-left:auto}
.callout.fire{background:#FDECEA;color:#B22222;border:1px solid #F0B7B0}
.callout.armed{background:#FBF1DD;color:#8A5A00;border:1px solid #E7CE9E}
.callout.calm{background:#EAF3EC;color:#1B7A43;border:1px solid #BFE0C8}
table.tr2{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #EEE2CB;border-radius:6px;overflow:hidden}
table.tr2 th{background:#4A3A24;color:#F5DEB3;padding:5px 7px;font-size:9.5px;font-weight:700;text-align:right;white-space:nowrap}
table.tr2 th.l{text-align:left}
table.tr2 td{padding:2px 6px;border-bottom:1px solid #F3ECDD;text-align:right;font-variant-numeric:tabular-nums}
table.tr2 td.l{text-align:left}
table.tr2 select,table.tr2 input{border:1px solid transparent;background:transparent;font:inherit;font-size:11.5px;padding:2px 4px;border-radius:4px;font-variant-numeric:tabular-nums;text-align:right;color:#2C1A0A;width:100%}
table.tr2 input.wq{width:56px} table.tr2 input.lvlq{width:82px}
table.tr2 select:focus,table.tr2 input:focus{outline:none;border-color:#6554C0;background:#fff}
.fchip{font-size:9px;font-weight:800;color:#6554C0;background:#EDEAF8;border-radius:8px;padding:1px 5px;vertical-align:middle}
/* view tabs (Live / Library) */
.viewtabs{display:flex;gap:6px;margin-bottom:12px}
.vtab{font-size:12px;font-weight:800;padding:7px 15px;border:1px solid #C8A97A;background:#fff;color:#8B6F47;border-radius:7px;cursor:pointer}
.vtab.active{background:#2C1A0A;color:#F5DEB3;border-color:#2C1A0A}
.vtab:hover:not(.active){background:#F0E6D3}
/* execution timeline */
.tl{position:relative;margin:4px 0 2px;padding-left:6px}
.tle{display:grid;grid-template-columns:16px 1.6fr 78px 1.3fr 92px;align-items:center;gap:8px;padding:5px 4px;border-bottom:1px solid #F3ECDD;font-size:11.5px}
.tle:last-child{border-bottom:none}
.tldot{width:9px;height:9px;border-radius:50%;justify-self:center}
.tle.tin .tldot{background:#1B7A43} .tle.tout .tldot{background:#B22222}
.tlmain{color:#2C1A0A} .tlmain b{font-weight:800}
.tldate{font-size:10px;color:#8B6F47} .tlrun{font-size:10.5px;color:#5C4A38;font-variant-numeric:tabular-nums}
.tlrd{text-align:right;font-weight:800;font-variant-numeric:tabular-nums}
.tlleg{font-size:9px;font-weight:800;color:#8A5A00;background:#FBEBD2;border-radius:7px;padding:1px 5px;margin-left:3px}
.tlsum{display:flex;flex-wrap:wrap;gap:14px;font-size:11px;color:#5C4A38;margin-top:7px;padding-top:7px;border-top:1px dashed #E0CFA8}
.tlsum b{color:#2C1A0A} .tlsum .up{color:#1B7A43} .tlsum .dn{color:#B22222}
.tag{font-size:9px;font-weight:800;padding:2px 7px;border-radius:9px;white-space:nowrap}
.tag.tp{background:#E4F2E9;color:#1B7A43} .tag.gb{background:#FBEBD2;color:#8A5A00} .tag.be{background:#EDEAF8;color:#5B46B8}
.tstate{font-size:9.5px;font-weight:800;white-space:nowrap}
.tstate.pending{color:#9A8062} .tstate.armed{color:#B8860B} .tstate.fire{color:#B22222} .tstate.done{color:#1B7A43}
.mfl{display:inline-block;margin-left:6px;font-size:9px;font-weight:700;color:#5B46B8;border:1px dashed #B7ADE0;border-radius:8px;padding:0 6px;white-space:nowrap}
.mfl.gap{color:#8A5A00;border-color:#D9B26A;background:#FBF1DC}
.upt{display:inline-block;margin-left:5px;font-size:9px;font-weight:800;color:#1B7A43;white-space:nowrap}
.fullw{display:block;font-size:8.5px;color:#8B6F47;margin-top:1px;white-space:nowrap}
.mfbtn{font-size:10px;font-weight:800;padding:3px 9px;border:1px solid #6554C0;background:#EDEAF8;color:#5B46B8;border-radius:10px;cursor:pointer}
.planfoot{display:flex;gap:16px;flex-wrap:wrap;font-size:11px;color:#5C4A38;margin-top:8px;padding-top:7px;border-top:1px dashed #E0CFA8}
.planfoot b{color:#2C1A0A} .planfoot .up{color:#1B7A43} .planfoot .dn{color:#B22222}
.trbtn{font-size:10.5px;font-weight:700;padding:4px 9px;border:1px solid #C8A97A;background:#fff;color:#5A4A38;border-radius:5px;cursor:pointer;margin-top:7px}
.trbtn:hover{background:#F0E6D3}
.trx{border:none;background:none;color:#B22222;font-size:14px;cursor:pointer;line-height:1}
.detrow td{background:#FBF7EF;padding:0 8px 4px 30px}
/* STORM ranking header */
.stormhdr{background:#fff;border:1px solid #E8D5B0;border-top:3px solid #6554C0;border-radius:8px;padding:12px 14px;margin-bottom:14px}
.sh-cap{display:flex;flex-wrap:wrap;gap:16px;align-items:baseline;font-size:12px;color:#5C4A38;margin-bottom:10px}
.sh-cap b{color:#2C1A0A} .sh-cap span:first-child{font-size:13px}
table.srank{width:100%;border-collapse:collapse;font-size:11px;font-variant-numeric:tabular-nums}
table.srank th{background:#2C1A0A;color:#F5DEB3;padding:5px 7px;font-size:9.5px;font-weight:700;text-align:right;white-space:nowrap}
table.srank th.sr-nm{text-align:left}
table.srank td{padding:4px 7px;border-bottom:1px solid #F3ECDD;text-align:right;white-space:nowrap}
table.srank td.sr-nm{text-align:left;font-weight:700;color:#2C1A0A}
table.srank td.sr-rk{color:#8B6F47;font-weight:700} table.srank td.sr-wt{font-weight:800;color:#6554C0}
table.srank tr:hover td{background:#FBF6EC}
.sh-note{font-size:10.5px;color:#8B6F47;line-height:1.5;margin-top:9px}
</style></head><body>
__HDR__
__NAV__
__BANNER__
<div class="wrap">
  <div class="intro">Your working <b>blotter</b> — log the fills you actually got. For a single-clip trade just fill <b>Price paid</b>, <b>Qty</b> and <b>Live</b>.
  Trade in pieces? Click the <b>▸</b> and use the <b>Fills ledger</b> to log <b>every entry (buy/short) and exit (sell/cover) leg</b> at its own price/size/date —
  the sheet builds a <b>weighted-average entry</b>, books <b>realized P&amp;L</b> as you scale out, and marks the open balance to market (the <b>ƒ</b> chip
  shows a row is fills-driven). Expanding a trade opens a vertical <b>Execution timeline</b> — every buy and sell in order, with running average, open size and realized P&amp;L down the page.
  <b>Ratio trades</b> (XLI/SPY, NEM/GLD, …) open a <b>two-leg ledger</b> — log each leg's real share fills in dollars and it sums both legs into the spread P&amp;L (the <b>2-leg</b> chip).
  A fully-closed trade drops out of <b>● Live positions</b> and moves to the <b>📚 Trade library</b> (tabs above the table), keeping its full timeline —
  or click the <b>⤓</b> on any row to <b>close &amp; archive it to the Library by hand</b> (with a <b>↩</b> restore in the Library). Archived positions stop counting toward open P&amp;L and allocation.
  Below the ledger, the <b>Exit plan</b> — a <b>20/30/30/20 tranche ladder</b> that manages partial fills and
  <b>give-backs</b>: a rung <b>arms</b> once price trades through it (a real profit was built), then <b>fires</b> if price comes back to it,
  with the <b>final tranche stopped just above entry</b> (+0.25%). The <b>Live</b> column auto-fills from the live book's <b>marks feed</b> (refreshed every 2h intraday + nightly, and every 5 min while this page is open),
  so <b>Open P&amp;L is true mark-to-market</b>. The top bar totals <b>Open · Realized · Total</b> portfolio P&amp;L; enter your <b>Portfolio NAV</b> for %-of-NAV and the
  <b>◆ TEF Risk Monitor</b> (10% max-allocation, counting <i>open</i> shares only). Your fills, sizes and exit plans are never overwritten by the marks — only the <b>Live</b>/high/low update.</div>
  __STORMHDR__
  <div class="bar">
    <button class="btn pri" onclick="addRow()">+ Add position</button>
    <button class="btn" onclick="exportCSV()">⬇ Export CSV</button>
    <label class="btn" style="margin:0">⬆ Import CSV<input type="file" accept=".csv" style="display:none" onchange="importCSV(event)"></label>
    <button class="btn dgr" onclick="resetSeed()">↺ Reset to live book</button>
    <button class="btn" onclick="refreshMarks(true)" title="Pull the latest marks from the live book">↻ Refresh marks</button>
    <label class="navin">Portfolio NAV&nbsp;$<input id="nav" type="number" placeholder="125000" oninput="saveNav()"></label>
    <span class="spacer" id="saved">saved locally</span>
  </div>
  <div class="portsum" id="portsum"></div>
  <div class="marks" id="marks"></div>
  <div class="riskmon" id="riskmon"></div>
  <div class="viewtabs">
    <button id="tab_live" class="vtab active" onclick="setView('live')">● Live positions (<span id="n_live">0</span>)</button>
    <button id="tab_lib" class="vtab" onclick="setView('lib')">📚 Trade library (<span id="n_lib">0</span>)</button>
    <button id="tab_af" class="vtab" style="margin-left:auto" onclick="setAutofill(!AUTOFILL)" title="When ON, a breached take-profit or stop books the fill automatically at the level">⚡ Auto-fill on breach: <span id="af_state">OFF</span></button>
  </div>
  <div style="overflow-x:auto"><table class="bl"><thead><tr>
    <th></th><th class="lft">Symbol</th><th class="lft">Side</th><th>Qty</th><th>Fill %</th><th>Price paid</th><th>Live</th><th class="lft">Date in</th>
    <th>Price sold</th><th class="lft">Date out</th><th>P&amp;L $</th><th>P&amp;L %</th><th>Alloc %</th><th class="lft">Status</th><th class="lft">Note</th><th></th>
  </tr></thead><tbody id="tb"></tbody>
  <tfoot><tr><td class="lft" colspan="9">Realized P&amp;L (closed rows + executed tranches)</td><td id="totpnl">–</td><td colspan="6"></td></tr></tfoot>
  </table></div>
  <div class="note">P&amp;L $ = (sold − paid) × qty, sign-adjusted for shorts. The <b>Exit plan</b> (▸) sizes each tranche as a <b>% of the shares still open</b>
  at that step; the <b>final tranche is the balance</b>, stopped at entry +0.25%. <b>Give-back</b> rungs <b>arm</b> when your <b>Live</b> mark shows price
  traded through the level, then <b>fire</b> on a return; <b>take-profit</b> rungs fire on reaching the level. Tick <b>✔</b> when you actually execute a tranche —
  its realized P&amp;L books at the rung price and its shares leave the open allocation. Rows persist in this browser only (localStorage). Not investment advice.</div>
</div>
__FTR__
<script>
const CFG=__CFG__;          // {key, navLock, margin, cap, storm, marks} — lets this template run as a 2nd book
const SEED=__SEED__;
const KEY=CFG.key||"aq_blotter_v2";
const NAVKEY=(CFG.key||"aq_blotter")+"_nav_v1";
const OPEN={};              // which rows have their exit-plan panel expanded
const MARGIN=CFG.margin||1;
function acct(){return CFG.navLock!=null?CFG.navLock:num(document.getElementById('nav').value);}   // equity
function bp(){const a=acct();return isFinite(a)?a*MARGIN:NaN;}                                        // buying power
function inScope(r){return !CFG.prodOnly||!CFG.prodOnly.length||CFG.prodOnly.indexOf(r.tid)>=0;}      // Production Blotter: show only promoted trades
const SEEDBYTID={};SEED.forEach(r=>{if(r.tid)SEEDBYTID[r.tid]=r;});
// returning users saved rows before the two-leg feature existed → restore the leg
// structure from the seed for ratio trades (only when nothing has been logged yet)
function backfillLegs(d){let ch=false;d.forEach(r=>{
  if(r.tid&&(!Array.isArray(r.legs)||!r.legs.length)&&(!Array.isArray(r.fills)||!r.fills.length)){
    const sr=SEEDBYTID[r.tid];
    if(sr&&Array.isArray(sr.legs)&&sr.legs.length){r.legs=JSON.parse(JSON.stringify(sr.legs));ch=true;}
  }});return ch;}
let DATA=load();
function load(){if(CFG.readonly){const d=JSON.parse(JSON.stringify(SEED));d.forEach(migrate);backfillLegs(d);return d;}try{const s=localStorage.getItem(KEY);if(s){const d=JSON.parse(s);d.forEach(migrate);backfillLegs(d);return d;}}catch(e){}return JSON.parse(JSON.stringify(SEED));}
function migrate(r){if(r.fillpct==null)r.fillpct='';if(r.live==null)r.live='';if(!Array.isArray(r.plan))r.plan=[];if(!Array.isArray(r.fills))r.fills=[];if(!Array.isArray(r.legs))r.legs=[];if(r.archived==null)r.archived=false;if(r.hi==null)r.hi=null;if(r.lo==null)r.lo=null;if(r.ds==null)r.ds=(r.side==='Short'?-1:1);}
function save(){if(CFG.readonly){render();return;}localStorage.setItem(KEY,JSON.stringify(DATA));const el=document.getElementById('saved');if(el)el.textContent='✓ saved '+new Date().toLocaleTimeString();}
function num(x){const v=parseFloat(String(x).replace(/[^0-9.\-]/g,''));return isFinite(v)?v:NaN;}
function fmtMoney(x){return isFinite(x)?(x<0?'-$':'$')+Math.abs(x).toLocaleString(undefined,{maximumFractionDigits:2}):'–';}
function fmtPx(x){return isFinite(x)?(Math.abs(x)>=10?x.toLocaleString(undefined,{minimumFractionDigits:2,maximumFractionDigits:2}):x.toFixed(4)):'–';}
function cls(x){return x>=0?'up':'dn';}
function sgn(r){return r.side==='Short'?-1:1;}

// ── fills ledger — multiple entry (buy/short) and exit (sell/cover) legs ──
// Running average-cost book: entries build the average; exits realize P&L
// against it. Handles any number of scale-in / scale-out pieces, in order.
function fillsCompute(r){
  const ds=sgn(r), live=num(r.live), MULT=(isFinite(num(r.mult))&&num(r.mult)>0)?num(r.mult):1;   // $ per 1.0 price-point per contract (grains: $50/cent)
  const fills=Array.isArray(r.fills)?r.fills:[];
  let pos=0, avg=0, inQ=0, outQ=0, realized=0, hasReal=false;
  fills.forEach(f=>{
    const px=num(f.px), q=num(f.qty);
    if(!isFinite(px)||!isFinite(q)||q<=0)return;
    if(f.k==='in'){ const np=pos+q; avg=(avg*pos+px*q)/np; pos=np; inQ+=q; }
    else { const cq=Math.min(q,pos); if(cq>0){ realized+=(px-avg)*cq*ds*MULT; pos-=cq; outQ+=cq; hasReal=true; } }
  });
  const has=inQ>0;
  const openQ=pos, avgEntry=has?avg:NaN;
  const openPnl=(openQ>0&&isFinite(live)&&isFinite(avgEntry))?(live-avgEntry)*openQ*ds*MULT:NaN;
  return {has,inQ,outQ,openQ,avgEntry,realized:hasReal?realized:NaN,hasReal,openPnl,nFills:fills.length};
}
// effective entry/qty for a row: the fills ledger when present, else the single Price-paid / Qty
function effRow(r){
  const F=(Array.isArray(r.fills)&&r.fills.length)?fillsCompute(r):null;
  if(F&&F.has)return {paid:F.avgEntry,qty:F.openQ,fromFills:true,F};
  return {paid:num(r.paid),qty:num(r.qty),fromFills:false,F:null};
}
// two-leg ratio execution: each leg (e.g. XLI, SPY) is its own $-denominated fills book; the position P&L is the sum
function hasLegs(r){return Array.isArray(r.legs)&&r.legs.length>0;}
function legFills(leg){return fillsCompute({side:leg.side,live:num(leg.live),fills:leg.fills||[]});}
function legsCompute(r){
  let realized=0,openPnl=0,hasReal=false,anyOpen=false,openAny=false,outAny=false,notionals=[];
  const legRes=(r.legs||[]).map(leg=>{
    const F=legFills(leg);
    if(F.hasReal){realized+=F.realized;hasReal=true;}
    if(isFinite(F.openPnl)){openPnl+=F.openPnl;anyOpen=true;}
    if(F.openQ>0){openAny=true;if(isFinite(F.avgEntry))notionals.push(Math.abs(F.avgEntry*F.openQ));}
    if(F.outQ>0)outAny=true;
    return {leg,F};
  });
  const avgNotional=notionals.length?notionals.reduce((a,b)=>a+b,0)/notionals.length:NaN;   // per-side capital (dollar-neutral)
  return {legRes,realized:hasReal?realized:NaN,hasReal,openPnl:anyOpen?openPnl:NaN,anyOpen,openAny,outAny,avgNotional};
}
// chronological execution journal — every entry/exit with running avg, open size, realized
function timelineEvents(r){
  const evs=[];
  function walk(fills,legSym,ds){
    const arr=(fills||[]).map((f,idx)=>({f,idx})).filter(o=>isFinite(num(o.f.px))&&isFinite(num(o.f.qty))&&num(o.f.qty)>0);
    arr.sort((a,b)=>{const da=a.f.dt||'',db=b.f.dt||'';return da&&db?(da<db?-1:da>db?1:a.idx-b.idx):(da?-1:db?1:a.idx-b.idx);});
    let pos=0,avg=0,real=0;
    arr.forEach(o=>{const px=num(o.f.px),q=num(o.f.qty);
      if(o.f.k==='in'){const np=pos+q;avg=(avg*pos+px*q)/np;pos=np;
        evs.push({k:'in',dir:ds<0?'Short':'Bought',icon:'▲',legSym,px,qty:q,dt:o.f.dt||'',avg,pos,rd:0,auto:!!o.f.auto});
      }else{const cq=Math.min(q,pos);const rd=(px-avg)*cq*ds;real+=rd;pos-=cq;
        evs.push({k:'out',dir:ds<0?'Covered':'Sold',icon:'▼',legSym,px,qty:cq,dt:o.f.dt||'',avg,pos,rd,auto:!!o.f.auto});
      }
    });
  }
  if(hasLegs(r)) r.legs.forEach(leg=>walk(leg.fills,leg.sym,leg.side==='Short'?-1:1));
  else walk(r.fills,null,sgn(r));
  evs.sort((a,b)=>a.dt&&b.dt?(a.dt<b.dt?-1:a.dt>b.dt?1:0):(a.dt?-1:b.dt?1:0));
  return evs;
}
function timelinePanel(r,i){
  const evs=timelineEvents(r);
  if(!evs.length)return '';
  const body=evs.map(e=>{
    const leg=e.legSym?'<span class="tlleg">'+e.legSym+'</span>':'';
    const au=e.auto?'<span class="tlleg" style="color:#6554C0;background:#EDEAF8">⚡ auto</span>':'';
    const rd=e.k==='out'?'<span class="'+(e.rd>=0?'up':'dn')+'">'+(e.rd>=0?'+':'')+fmtMoney(e.rd)+'</span>':'';
    return '<div class="tle '+(e.k==='in'?'tin':'tout')+'">'+
      '<span class="tldot"></span>'+
      '<span class="tlmain">'+e.icon+' <b>'+e.dir+' '+e.qty+' sh</b> @ '+fmtPx(e.px)+leg+au+'</span>'+
      '<span class="tldate">'+(e.dt||'—')+'</span>'+
      '<span class="tlrun">avg '+fmtPx(e.avg)+' &middot; '+e.pos+' open</span>'+
      '<span class="tlrd">'+rd+'</span></div>';
  }).join('');
  const useLegs=hasLegs(r);
  const agg=useLegs?legsCompute(r):fillsCompute(r);
  const openP=agg.openPnl,realP=agg.realized;
  const dts=evs.map(e=>e.dt).filter(Boolean).sort();
  const held=(dts.length>=2)?('held '+dtDiff(dts[0],dts[dts.length-1])):'';
  const lbl=r.archived?'Archived':(isClosed(r)?'Closed':'Working');
  const badge='<span class="st '+(r.archived||isClosed(r)?'closed':'open')+'" style="margin-left:6px">'+lbl+'</span>';
  const m=x=>isFinite(x)?fmtMoney(x):'–';
  return '<div class="planwrap" style="border-left:3px solid #1B7A43">'+
    '<div class="planhd"><b>Execution timeline'+(r.sym?' — '+r.sym:'')+'</b>'+badge+
      '<span class="pill" style="margin-left:auto">'+evs.length+' executions</span></div>'+
    '<div class="tl">'+body+'</div>'+
    '<div class="tlsum">'+
      '<span>Realized: <b class="'+(realP>=0?'up':'dn')+'">'+(agg.hasReal?m(realP):'–')+'</b></span>'+
      '<span>Open (mark): <b class="'+(openP>=0?'up':'dn')+'">'+(isFinite(openP)?m(openP):'–')+'</b></span>'+
      '<span>Total: <b class="'+(((agg.hasReal?realP:0)+(isFinite(openP)?openP:0))>=0?'up':'dn')+'">'+m((agg.hasReal?realP:0)+(isFinite(openP)?openP:0))+'</b></span>'+
      (held?'<span>'+held+'</span>':'')+
    '</div></div>';
}
function dtDiff(a,b){const d=Math.round((new Date(b)-new Date(a))/864e5);return isFinite(d)?d+' day'+(d===1?'':'s'):'';}

// ── tranche exit engine ──────────────────────────────────────────────
// Sizes are % of the shares STILL OPEN at each step; final tranche = balance.
// Give-back (gb): arms once the extreme (hi for long / lo for short) trades
// beyond the level, then fires when the live mark returns to it. Take-profit
// (tp): fires on reaching the level. Breakeven (be): stop on adverse return.
function planCompute(r){
  const eff=effRow(r);
  const ds=sgn(r), qty=eff.qty, paid=eff.paid, live=num(r.live);
  const MULT=(isFinite(num(r.mult))&&num(r.mult)>0)?num(r.mult):1;   // grain contracts: $ per 1.0 price-point
  const hi=(r.hi!=null&&isFinite(+r.hi))?+r.hi:(isFinite(live)?live:NaN);
  const lo=(r.lo!=null&&isFinite(+r.lo))?+r.lo:(isFinite(live)?live:NaN);
  const ext=ds>0?hi:lo;                                  // running extreme in the profit direction
  let rem=isFinite(qty)?qty:NaN;                          // shares still open (pre-execution ordering)
  let realized=0, hasReal=false;
  const rows=r.plan.map((t,ti)=>{
    const isBal=(t.type==='be');
    const lvl=num(t.lvl), w=num(t.w);
    let sh=NaN;
    if(isFinite(rem)){ sh = isBal?rem:Math.round(rem*(isFinite(w)?w:0)/100); if(sh>rem)sh=rem; rem-= (isFinite(sh)?sh:0); }
    // state
    let state='pending', fireLvl=lvl;
    const up=num(t.up);
    const upFire = isFinite(up)&&isFinite(live) && ds*(live-up)>=0;   // recovered to the up-target (R3) → take profit
    const armed = (t.type==='gb') && isFinite(ext)&&isFinite(lvl) && (ds*(ext-lvl)>0);
    let fire=false;
    if(isFinite(live)&&isFinite(lvl)){
      if(t.type==='tp')      fire = ds*(live-lvl)>=0;
      else if(t.type==='gb'){ if(upFire){fire=true;fireLvl=up;} else fire = armed && ds*(live-lvl)<=0; }
      else if(t.type==='be'){ if(upFire){fire=true;fireLvl=up;} else fire = ds*(live-lvl)<=0; }
    }
    if(t.done)      state='done';
    else if(fire)   state='fire';
    else if(armed)  state='armed';
    const rLvl=(t.done&&t.fpx!=null&&isFinite(+t.fpx))?+t.fpx:fireLvl;   // realized at actual fill if logged, else the level that fired
    if(t.done&&isFinite(sh)&&isFinite(rLvl)&&isFinite(paid)){realized+=(rLvl-paid)*sh*ds*MULT;hasReal=true;}
    const fullw=(isFinite(qty)&&qty)?Math.round(sh/qty*100):null;   // this tranche as a % of the FULL position
    return {t,ti,sh,lvl,w,state,isBal,up,upFire,fireLvl,fullw};
  });
  // open shares = qty minus executed tranche shares
  let execSh=0; rows.forEach(x=>{if(x.t.done&&isFinite(x.sh))execSh+=x.sh;});
  const openSh=isFinite(qty)?Math.max(0,qty-execSh):NaN;
  const openPnl=(isFinite(openSh)&&isFinite(live)&&isFinite(paid))?(live-paid)*openSh*ds*MULT:NaN;
  // next actionable tranche (fire first, else nearest armed)
  let action=null;
  const fireRow=rows.find(x=>x.state==='fire');
  const armRow=rows.find(x=>x.state==='armed');
  if(fireRow)action={kind:'fire',row:fireRow};
  else if(armRow)action={kind:'armed',row:armRow};
  return {rows,openSh,execSh,openPnl,realized,hasReal,ds};
}
function legPanel(r,i,gi){
  const leg=r.legs[gi], F=legFills(leg);
  const inLbl=leg.side==='Short'?'Short':'Buy', outLbl=leg.side==='Short'?'Cover':'Sell';
  const m=x=>isFinite(x)?fmtMoney(x):'–';
  let body='';
  (leg.fills||[]).forEach((f,fi)=>{
    const isIn=f.k==='in';
    body+='<tr>'+
      '<td class="l"><select data-i="'+i+'" data-g="'+gi+'" data-f="'+fi+'" data-k="k">'+
        '<option value="in"'+(isIn?' selected':'')+'>▲ '+inLbl+'</option><option value="out"'+(!isIn?' selected':'')+'>▼ '+outLbl+'</option></select></td>'+
      '<td><input class="lvlq" data-i="'+i+'" data-g="'+gi+'" data-f="'+fi+'" data-k="px" value="'+(f.px!=null?f.px:'')+'" placeholder="$ price"></td>'+
      '<td><input class="wq" data-i="'+i+'" data-g="'+gi+'" data-f="'+fi+'" data-k="qty" value="'+(f.qty!=null?f.qty:'')+'" placeholder="sh"></td>'+
      '<td class="l"><input type="date" data-i="'+i+'" data-g="'+gi+'" data-f="'+fi+'" data-k="dt" value="'+(f.dt||'')+'" style="width:118px"></td>'+
      '<td><button class="trx" title="remove fill" onclick="delLegFill('+i+','+gi+','+fi+')">&times;</button></td></tr>';
  });
  return '<div style="margin:4px 0 8px">'+
    '<div class="planhd" style="margin-bottom:5px"><b>'+leg.sym+'</b> <span class="tag '+(leg.side==='Short'?'gb':'tp')+'">'+leg.side.toUpperCase()+'</span>'+
      '<span class="pill">live $'+fmtPx(num(leg.live))+'</span>'+(F.has?'<span class="pill">avg $'+fmtPx(F.avgEntry)+' &middot; '+F.openQ+' open</span>':'')+
      '<span style="margin-left:auto;font-size:11px">real <b class="'+(F.realized>=0?'up':'dn')+'">'+(F.hasReal?m(F.realized):'–')+'</b> &middot; open <b class="'+(F.openPnl>=0?'up':'dn')+'">'+(isFinite(F.openPnl)?m(F.openPnl):'–')+'</b></span></div>'+
    (leg.fills&&leg.fills.length?'<table class="tr2"><thead><tr><th class="l">Leg</th><th>Price</th><th>Qty</th><th class="l">Date</th><th></th></tr></thead><tbody>'+body+'</tbody></table>':'')+
    '<button class="trbtn" onclick="addLegFill('+i+','+gi+',\'in\')">+ '+inLbl+'</button> '+
    '<button class="trbtn" onclick="addLegFill('+i+','+gi+',\'out\')">+ '+outLbl+'</button></div>';
}
function legsPanel(r,i){
  const Lc=legsCompute(r);const m=x=>isFinite(x)?fmtMoney(x):'–';
  const co='<span class="callout '+((Lc.openPnl>=0||!isFinite(Lc.openPnl))?'calm':'fire')+'" style="margin-left:auto">combined &nbsp;real <b>'+(Lc.hasReal?m(Lc.realized):'–')+'</b> &middot; open <b>'+(isFinite(Lc.openPnl)?m(Lc.openPnl):'–')+'</b></span>';
  return '<div class="planwrap" style="border-left:3px solid #B26A00">'+
    '<div class="planhd"><b>Fills — two-leg ratio ('+r.legs.map(l=>l.sym).join(' / ')+')</b><span class="pill">log each leg\'s real share fills, in $</span>'+co+'</div>'+
    r.legs.map((l,gi)=>legPanel(r,i,gi)).join('<hr style="border:none;border-top:1px dashed #E0CFA8;margin:2px 0">')+
    '<div class="planfoot"><span>Each leg books P&amp;L in dollars on its own side; the <b>position total is the sum of both legs</b>. Leg live prices refresh from the marks feed.</span></div></div>';
}
function fillsPanel(r,i){
  const F=fillsCompute(r);
  const inLbl=r.side==='Short'?'Short':'Buy', outLbl=r.side==='Short'?'Cover':'Sell';
  let body='';
  (r.fills||[]).forEach((f,fi)=>{
    const isIn=f.k==='in';
    body+='<tr>'+
      '<td class="l"><select data-i="'+i+'" data-f="'+fi+'" data-k="k">'+
        '<option value="in"'+(isIn?' selected':'')+'>▲ '+inLbl+' (entry)</option>'+
        '<option value="out"'+(!isIn?' selected':'')+'>▼ '+outLbl+' (exit)</option></select></td>'+
      '<td><input class="lvlq" data-i="'+i+'" data-f="'+fi+'" data-k="px" value="'+(f.px!=null?f.px:'')+'" placeholder="price"></td>'+
      '<td><input class="wq" data-i="'+i+'" data-f="'+fi+'" data-k="qty" value="'+(f.qty!=null?f.qty:'')+'" placeholder="qty"></td>'+
      '<td class="l"><input type="date" data-i="'+i+'" data-f="'+fi+'" data-k="dt" value="'+(f.dt||'')+'" style="width:118px"></td>'+
      '<td><button class="trx" title="remove fill" onclick="delFill('+i+','+fi+')">&times;</button></td>'+
    '</tr>';
  });
  const m=x=>isFinite(x)?fmtMoney(x):'–';
  const head=F.has?('<span class="pill">avg entry '+fmtPx(F.avgEntry)+'</span><span class="pill">'+F.openQ+' sh open &middot; '+F.inQ+' in / '+F.outQ+' out</span>')
                  :'<span class="pill">no fills logged — the single <b>Price paid</b> / <b>Qty</b> above are used</span>';
  return '<div class="planwrap" style="border-left:3px solid #6554C0">'+
    '<div class="planhd"><b>Fills — actual executions (scale in &amp; out)</b>'+head+'</div>'+
    (r.fills&&r.fills.length?'<table class="tr2"><thead><tr><th class="l">Leg</th><th>Price</th><th>Qty</th><th class="l">Date</th><th></th></tr></thead><tbody>'+body+'</tbody></table>':'')+
    '<button class="trbtn" onclick="addFill('+i+',\'in\')">+ '+inLbl+' (entry)</button> '+
    '<button class="trbtn" onclick="addFill('+i+',\'out\')">+ '+outLbl+' (exit)</button>'+
    '<div class="planfoot">'+
      '<span>Realized (closed legs): <b class="'+(F.realized>=0?'up':'dn')+'">'+(F.hasReal?m(F.realized):'–')+'</b></span>'+
      '<span>Open P&amp;L (mark): <b class="'+(F.openPnl>=0?'up':'dn')+'">'+(isFinite(F.openPnl)?m(F.openPnl):'–')+'</b></span>'+
      '<span>Average-cost basis — exits realize against the running average entry; the exit plan below sizes off the '+(F.has?F.openQ+' open shares':'open shares')+'.</span>'+
    '</div></div>';
}
const TYPES={tp:'Take-profit',gb:'Give-back',be:'Breakeven stop'};
function mdY(s){try{const d=new Date(s+'T00:00');return isNaN(d)?s:d.toLocaleDateString('en-US',{month:'short',day:'numeric'});}catch(e){return s;}}
function acceptModelFills(i){const r=DATA[i];if(!r||!Array.isArray(r.plan))return;let n=0;r.plan.forEach(t=>{if(t.mfill&&!t.done){t.done=true;if(!t.fdt)t.fdt=t.mfill;n++;}});if(n){save();render();}}
function planPanel(r,i){
  const P=planCompute(r);
  const _pm=!!(CFG.prodOnly&&CFG.prodOnly.length);       // model fills live ONLY in the Production silo
  let body='';
  P.rows.forEach((x,ti)=>{
    const tp=x.t;
    const badge='<span class="tag '+tp.type+'">'+({tp:'TP',gb:'GIVE-BACK',be:'BE STOP'}[tp.type])+'</span>';
    const fdt=tp.fdt||tp.mfill;
    const stx=(x.state==='done'?('✔ executed'+(fdt?' · '+mdY(fdt):'')):{pending:'· pending',armed:'◉ armed — watch',fire:'▶ FIRE NOW'}[x.state]);
    const mflBadge=(_pm&&tp.mfill&&!tp.done)?'<span class="mfl'+(tp.mgap?' gap':'')+'" title="'+(tp.mgap?'price GAPPED through several rungs this day — a fill at the rung price is optimistic; ':'')+'the rung was crossed on this date (model, close-based, filled at the rung price) — Accept to book it">↳ '+(tp.mgap?'⚡':'')+'model hit '+mdY(tp.mfill)+'</span>':'';
    const shtxt=isFinite(x.sh)?x.sh+' sh':'—';
    const ofbook=(x.fullw!=null)?'<span class="fullw" title="share of the FULL position (weights are remaining-basis)">'+x.fullw+'% of book</span>':'';
    const wcell = tp.type==='be' ? '<span title="the balance of the open position">balance</span>'+ofbook
                                 : '<input class="wq" data-i="'+i+'" data-t="'+ti+'" data-k="w" value="'+(tp.w!=null?tp.w:'')+'">%'+ofbook;
    body+='<tr>'+
      '<td class="l">'+badge+'</td>'+
      '<td class="l"><select data-i="'+i+'" data-t="'+ti+'" data-k="type">'+
        Object.keys(TYPES).map(k=>'<option value="'+k+'"'+(tp.type===k?' selected':'')+'>'+TYPES[k]+'</option>').join('')+'</select></td>'+
      '<td>'+wcell+'</td>'+
      '<td><input class="lvlq" data-i="'+i+'" data-t="'+ti+'" data-k="lvl" value="'+(tp.lvl!=null?tp.lvl:'')+'">'+(isFinite(num(tp.up))?'<span class="upt" title="OCO — takes profit here if price recovers instead of giving back">↑'+fmtPx(num(tp.up))+'</span>':'')+'</td>'+
      '<td>'+shtxt+'</td>'+
      '<td class="l"><span class="tstate '+x.state+'">'+stx+'</span>'+mflBadge+'</td>'+
      '<td><label style="cursor:pointer"><input type="checkbox" data-i="'+i+'" data-t="'+ti+'" data-k="done"'+(tp.done?' checked':'')+'> ✔</label></td>'+
      '<td><button class="trx" title="remove tranche" onclick="delTranche('+i+','+ti+')">&times;</button></td>'+
    '</tr>';
  });
  // header callout
  let co='<span class="callout calm">no tranche armed — holding</span>';
  const fr=P.rows.find(x=>x.state==='fire'), ar=P.rows.find(x=>x.state==='armed');
  if(fr)co='<span class="callout fire">▶ FIRE — '+(fr.upFire?'take profit':({tp:'take profit',gb:'give back',be:'stop'}[fr.t.type]))+' '+(isFinite(fr.sh)?fr.sh+' sh':'')+' at '+fmtPx(fr.fireLvl)+'</span>';
  else if(ar)co='<span class="callout armed">◉ armed — give back '+(isFinite(ar.sh)?ar.sh+' sh':'')+' if it returns to '+fmtPx(ar.lvl)+'</span>';
  const _prodMode=(CFG.prodOnly&&CFG.prodOnly.length);
  const fillTxt=(r.fillpct!==''&&r.fillpct!=null)?(r.fillpct+'% '+(_prodMode?'committed (NAV)':'filled')):'fill % not set';
  const nMF=_pm?(r.plan||[]).filter(t=>t.mfill&&!t.done).length:0;
  const mfBtn=nMF?'<button class="mfbtn" onclick="acceptModelFills('+i+')" title="Book the '+nMF+' rung(s) that were crossed on the way — records each as a fill at the rung price, on the date it was hit. Model, close-based; edit any price to your actual execution.">✓ Accept '+nMF+' model fill'+(nMF>1?'s':'')+'</button>':'';
  return '<div class="planwrap">'+
    '<div class="planhd"><b>Exit plan — 20/30/30/20</b><span class="pill">'+fillTxt+'</span>'+
      '<span class="pill">'+(isFinite(P.openSh)?P.openSh+' sh open':'qty not set')+'</span>'+mfBtn+co+'</div>'+
    '<table class="tr2"><thead><tr><th class="l">Kind</th><th class="l">Type</th><th>Size</th><th>Level</th><th>Shares</th><th class="l">State</th><th>Done</th><th></th></tr></thead>'+
    '<tbody>'+body+'</tbody></table>'+
    '<button class="trbtn" onclick="addTranche('+i+')">+ Add tranche</button>'+
    '<div class="planfoot">'+
      '<span>Realized (executed tranches): <b class="'+(P.realized>=0?'up':'dn')+'">'+(P.hasReal?fmtMoney(P.realized):'–')+'</b></span>'+
      '<span>Open P&amp;L: <b class="'+(P.openPnl>=0?'up':'dn')+'">'+(isFinite(P.openPnl)?fmtMoney(P.openPnl):'–')+'</b></span>'+
      '<span>Peak-reverse give-back: after 20/30 is taken up top, the 3rd 30% gives back at rung 1 and the final 20% at breakeven on a reversal — but each has an <b>↑ OCO</b> to take at rung 3 if price recovers instead.</span>'+
    '</div></div>';
}
function render(){
  autoFillBreaches();                          // execute any breached orders before drawing
  const tb=document.getElementById('tb');tb.innerHTML='';
  let nLive=0,nLib=0;
  DATA.forEach((r,i)=>{
    if(!inScope(r))return;                     // Production Blotter: only the promoted trades
    const inLib=isLibrary(r); inLib?nLib++:nLive++;
    if(VIEW==='live'&&inLib)return;           // closed/archived trades drop out of Live → into the Library
    if(VIEW==='lib'&&!inLib)return;
    const tr=document.createElement('tr');
    const car=OPEN[i]?'▾':'▸';
    const useLegs=hasLegs(r);
    const F=(!useLegs&&Array.isArray(r.fills)&&r.fills.length)?fillsCompute(r):null;
    const useF=F&&F.has;
    const hasplan=Array.isArray(r.plan)&&r.plan.length>0;
    // Qty / Price-paid cells: two-leg chip for ratios, ƒ avg for a single fills ledger, else editable
    const qtyCell = useLegs ? '<td title="two-leg ratio — see the ledger"><span class="fchip">2-leg</span></td>'
                   : useF   ? '<td title="open shares (from fills)"><span class="fchip">ƒ</span> '+F.openQ+'</td>'
                            : '<td><input data-i="'+i+'" data-k="qty" value="'+(r.qty||'')+'"></td>';
    const paidCell = useLegs ? '<td title="ratio entry">'+(r.paid?fmtPx(num(r.paid)):'—')+'</td>'
                    : useF   ? '<td title="weighted-average entry (from '+F.inQ+' entry fills)"><span class="fchip">ƒ</span> '+fmtPx(F.avgEntry)+'</td>'
                             : '<td><input data-i="'+i+'" data-k="paid" value="'+(r.paid||'')+'"></td>';
    tr.innerHTML=
      '<td class="cx" title="fills &amp; exit plan" onclick="toggleRow('+i+')">'+(hasplan||r.paid||useF?car:'')+'</td>'+
      '<td class="lft"><input class="lft" data-i="'+i+'" data-k="sym" value="'+(r.sym||'')+'"></td>'+
      '<td class="lft"><select data-i="'+i+'" data-k="side"><option'+(r.side==='Long'?' selected':'')+'>Long</option><option'+(r.side==='Short'?' selected':'')+'>Short</option></select></td>'+
      qtyCell+
      '<td><input class="fillin" data-i="'+i+'" data-k="fillpct" value="'+(r.fillpct!=null?r.fillpct:'')+'"></td>'+
      paidCell+
      '<td><input data-i="'+i+'" data-k="live" value="'+(r.live!=null?r.live:'')+'"></td>'+
      '<td class="lft"><input type="date" data-i="'+i+'" data-k="din" value="'+(r.din||'')+'"></td>'+
      '<td><input data-i="'+i+'" data-k="sold" value="'+(r.sold||'')+'"></td>'+
      '<td class="lft"><input type="date" data-i="'+i+'" data-k="dout" value="'+(r.dout||'')+'"></td>'+
      '<td class="cpnl" id="pnl_'+i+'">–</td><td class="cpnl" id="pct_'+i+'">–</td>'+
      '<td class="cpnl" id="alc_'+i+'">–</td>'+
      '<td class="lft"><span class="st na" id="st_'+i+'">–</span></td>'+
      '<td class="lft"><input class="lft" data-i="'+i+'" data-k="note" value="'+(r.note||'')+'"></td>'+
      '<td style="white-space:nowrap">'+
        (isLibrary(r)
          ? (r.archived?'<button class="arb" title="restore to Live" onclick="restoreRow('+i+')">↩</button>':'<span class="arb done" title="auto-closed (position flat)">✓</span>')
          : '<button class="arb" title="close &amp; move to Library" onclick="archiveRow('+i+')">⤓</button>')+
        '<button class="xb" title="delete permanently" onclick="delRow('+i+')">&times;</button></td>';
    tb.appendChild(tr);
    if(OPEN[i]){
      const dr=document.createElement('tr');dr.className='detrow';
      const ledger=hasLegs(r)?legsPanel(r,i):fillsPanel(r,i);
      dr.innerHTML='<td></td><td colspan="15">'+timelinePanel(r,i)+ledger+planPanel(r,i)+'</td>';
      tb.appendChild(dr);
    }
  });
  // tab counts + active state
  const nl=document.getElementById('n_live'),nb=document.getElementById('n_lib');
  if(nl)nl.textContent=nLive; if(nb)nb.textContent=nLib;
  const tl=document.getElementById('tab_live'),tlb=document.getElementById('tab_lib');
  if(tl)tl.className='vtab'+(VIEW==='live'?' active':''); if(tlb)tlb.className='vtab'+(VIEW==='lib'?' active':'');
  const taf=document.getElementById('tab_af'),afs=document.getElementById('af_state');
  if(afs)afs.textContent=AUTOFILL?'ON':'OFF'; if(taf)taf.className='vtab'+(AUTOFILL?' active':'');
  tb.querySelectorAll('input,select').forEach(el=>{
    const i=+el.dataset.i,k=el.dataset.k,ti=el.dataset.t,fi=el.dataset.f,gi=el.dataset.g;
    // live update DATA + computed cells on every keystroke (no re-render → focus kept)
    el.addEventListener('input',()=>{
      const v=(el.type==='checkbox')?el.checked:el.value;
      if(gi!=null&&fi!=null)DATA[i].legs[+gi].fills[+fi][k]=v;
      else if(fi!=null)DATA[i].fills[+fi][k]=v;
      else if(ti!=null)DATA[i].plan[+ti][k]=v;
      else DATA[i][k]=v;
      save();refresh();
    });
    // structural recompute (fill/tranche shares, side flip) on commit/toggle
    const structural=(el.type==='checkbox'||el.tagName==='SELECT');
    el.addEventListener('change',()=>{
      if(structural||ti!=null||fi!=null||gi!=null||k==='qty'||k==='paid'||k==='live'||k==='fillpct')render();
    });
  });
  refresh();
}
function toggleRow(i){OPEN[i]=!OPEN[i];render();}
// ── Live vs Library: closed = position flat after activity, OR manually archived ──
let VIEW='live';
function setView(v){VIEW=v;render();}
function isClosed(r){
  if(hasLegs(r)){const L=legsCompute(r);return L.hasReal&&!L.openAny;}
  if(Array.isArray(r.fills)&&r.fills.length){const F=fillsCompute(r);return F.has&&F.openQ===0;}
  const p=num(r.paid),s=num(r.sold);return isFinite(p)&&isFinite(s);
}
function isLibrary(r){return !!r.archived||isClosed(r);}
function archiveRow(i){DATA[i].archived=true;save();render();}
function restoreRow(i){DATA[i].archived=false;save();render();}
// ── Auto-fill on breach: when a plan rung is breached, book the order automatically ──
let AUTOFILL=(function(){const v=localStorage.getItem(KEY+'_autofill');return v==null?!!CFG.autofill:v==='1';})();
function todayStr(){return new Date().toISOString().slice(0,10);}
function hasManualFills(r){
  if((r.fills||[]).some(f=>!f.auto))return true;
  if((r.legs||[]).some(l=>(l.fills||[]).some(f=>!f.auto)))return true;
  return false;
}
function setAutofill(on){AUTOFILL=on;localStorage.setItem(KEY+'_autofill',on?'1':'0');if(on)autoFillBreaches();render();}
function autoFillBreaches(){
  if(!AUTOFILL)return false;let ch=false;
  DATA.forEach(r=>{
    if(hasLegs(r)||hasManualFills(r))return;               // two-leg / hand-managed rows are left alone
    if(!Array.isArray(r.plan)||!r.plan.length)return;
    const P=planCompute(r), paid=effRow(r).paid, ds=sgn(r);
    const priorDone=r.plan.some(t=>t.done);
    const favExt=ds>0?(r.hi!=null&&+r.hi>paid):(r.lo!=null&&+r.lo<paid);
    const toFill=[];
    P.rows.forEach((x,ti)=>{
      const t=r.plan[ti];
      if(t.done||x.state!=='fire'||!isFinite(x.sh)||x.sh<=0)return;
      if(t.type==='be'){
        const hardStop=ds*(x.lvl-paid)<0;                  // level on the adverse side of entry = a genuine stop
        if(!hardStop&&!priorDone&&!favExt)return;          // breakeven-protect needs prior profit before it auto-fires
      }
      toFill.push({ti,x});
    });
    if(!toFill.length)return;
    if(!Array.isArray(r.fills))r.fills=[];
    const q=num(r.qty),p=num(r.paid);
    if(!r.fills.length&&isFinite(q)&&isFinite(p)&&q>0)r.fills.push({k:'in',px:p,qty:q,dt:r.din||todayStr(),auto:true});
    toFill.forEach(({ti,x})=>{r.fills.push({k:'out',px:x.lvl,qty:x.sh,dt:todayStr(),auto:true});r.plan[ti].done=true;});
    ch=true;
  });
  if(ch)save();
  return ch;
}
const CAP=CFG.cap||10;      // max allocation per trade (% of NAV / buying power)
function refresh(){
  const nav=acct(), base=bp();   // P&L % uses equity; allocation uses buying power
  let gross=0,over=0,biggest=null;
  let sumReal=0,sumOpen=0,anyReal=false,anyOpen=false;
  DATA.forEach((r,i)=>{
    if(!inScope(r))return;                     // Production Blotter aggregates only the promoted trades
    const sign=sgn(r);const p=num(r.paid),s=num(r.sold),q=num(r.qty),v=num(r.live);
    const useLegs=hasLegs(r);
    const Lc=useLegs?legsCompute(r):null;
    const F=(!useLegs&&Array.isArray(r.fills)&&r.fills.length)?fillsCompute(r):null;
    const P=(Array.isArray(r.plan)&&r.plan.length)?planCompute(r):null;
    let status='na',realized=NaN,openPnl=NaN,pctv=NaN,openSh=NaN,basis=p,allocNot=NaN;
    if(Lc){                                           // ── two-leg ratio: sum of both legs' $ P&L ──
      realized=Lc.realized;openPnl=Lc.openPnl;allocNot=Lc.avgNotional;
      status=Lc.openAny?(Lc.outAny?'partial':'open'):(Lc.hasReal?'closed':'na');
      const tot=(isFinite(realized)?realized:0)+(isFinite(openPnl)?openPnl:0);
      if(isFinite(allocNot)&&allocNot>0)pctv=tot/allocNot*100;   // % return on per-side capital
    }else if(F&&F.has){                               // ── single fills ledger ──
      basis=F.avgEntry;openSh=F.openQ;realized=F.realized;openPnl=F.openPnl;
      status=F.openQ>0?(F.outQ>0?'partial':'open'):'closed';
      if(isFinite(v)&&isFinite(basis))pctv=(v-basis)/basis*100*sign;
      allocNot=(isFinite(basis)&&isFinite(openSh))?Math.abs(basis*openSh):NaN;
    }else if(isFinite(p)&&isFinite(s)){               // single closed via Price sold
      status='closed';realized=isFinite(q)?(s-p)*q*sign:NaN;pctv=(s-p)/p*100*sign;openSh=0;
    }else if(isFinite(p)){                             // single open (+ any plan-done tranches)
      status=(P&&P.execSh>0)?'partial':'open';
      realized=(P&&P.hasReal)?P.realized:NaN;
      openSh=(P&&isFinite(P.openSh))?P.openSh:(isFinite(q)?q:NaN);
      if(isFinite(openSh)&&isFinite(v))openPnl=(v-p)*openSh*sign;
      if(isFinite(v))pctv=(v-p)/p*100*sign;
      allocNot=(isFinite(basis)&&isFinite(openSh))?Math.abs(basis*openSh):NaN;
    }
    // manually archived → treat as done: keep realized, drop open P&L / allocation
    if(r.archived){openPnl=NaN;allocNot=NaN;if(status!=='closed')status='closed';}
    // row total P&L = realized + open (mark-to-market)
    const rowTot=(isFinite(realized)?realized:0)+(isFinite(openPnl)?openPnl:0);
    const showTot=(isFinite(realized)||isFinite(openPnl))?rowTot:NaN;
    // ── aggregate over ALL rows (Live + Library), for the portfolio bar & risk monitor ──
    let a=NaN;
    if(status!=='closed'&&isFinite(allocNot)&&allocNot>0&&isFinite(base)&&base>0){
      a=allocNot/base*100; gross+=a; if(a>CAP)over++; if(!biggest||a>biggest.a)biggest={sym:(r.sym||'row '+(i+1)),a:a};
    }
    if(isFinite(realized)){sumReal+=realized;anyReal=true;}
    if(isFinite(openPnl)){sumOpen+=openPnl;anyOpen=true;}
    // ── DOM cell updates only for currently-rendered rows ──
    const pnl=document.getElementById('pnl_'+i),pct=document.getElementById('pct_'+i),st=document.getElementById('st_'+i),alc=document.getElementById('alc_'+i);
    if(!pnl)return;
    pnl.textContent=isFinite(showTot)?fmtMoney(showTot):'–';pnl.className='cpnl '+(isFinite(showTot)?cls(showTot):'');
    pct.textContent=isFinite(pctv)?(pctv>=0?'+':'')+pctv.toFixed(1)+'%':'–';pct.className='cpnl '+(isFinite(pctv)?cls(pctv):'');
    st.textContent=status==='closed'?'Closed':(status==='partial'?'Partial':(status==='open'?'Open':'—'));st.className='st '+status;
    if(alc){ if(isFinite(a)){alc.textContent=a.toFixed(1)+'%';alc.className='cpnl'+(a>CAP?' breach':'');}else{alc.textContent='–';alc.className='cpnl';} }
  });
  const t=document.getElementById('totpnl');t.textContent=anyReal?fmtMoney(sumReal):'–';t.className=anyReal?cls(sumReal):'';
  updateRisk(nav,gross,over,biggest);
  updatePortSum(sumReal,anyReal,sumOpen,anyOpen,nav);
}
function updatePortSum(real,anyReal,open,anyOpen,nav){
  const el=document.getElementById('portsum');if(!el)return;
  const total=(anyReal?real:0)+(anyOpen?open:0),anyTot=anyReal||anyOpen;
  const pct=(x)=>(isFinite(nav)&&nav>0)?' <span class="pss">'+(x>=0?'+':'')+(x/nav*100).toFixed(2)+'% of NAV</span>':'';
  const g=(lbl,val,any,sub)=>'<div class="psg"><div class="psl">'+lbl+'</div>'+
    '<div class="psv '+(any?cls(val):'')+'">'+(any?fmtMoney(val):'–')+'</div><div class="pss">'+(sub||'')+'</div></div>';
  el.innerHTML=
    g('Open P&amp;L (mark-to-market)',open,anyOpen,(isFinite(nav)&&nav>0&&anyOpen)?((open>=0?'+':'')+(open/nav*100).toFixed(2)+'% of NAV'):'unrealized, at live marks')+
    g('Realized P&amp;L',real,anyReal,'lifetime — live scale-outs + library')+
    g('Total P&amp;L',total,anyTot,(isFinite(nav)&&nav>0&&anyTot)?((total>=0?'+':'')+(total/nav*100).toFixed(2)+'% of NAV'):'realized + open');
}
function addTranche(i){const r=DATA[i];const eff=effRow(r);const e=eff.paid;const ds=sgn(r);
  r.plan.push({type:'tp',w:20,lvl:isFinite(e)?+(e*(1+ds*0.02)).toFixed(4):'',done:false});save();render();}
function delTranche(i,ti){DATA[i].plan.splice(ti,1);save();render();}
function addFill(i,kind){const r=DATA[i];if(!Array.isArray(r.fills))r.fills=[];
  const e=num(r.paid),v=num(r.live);
  r.fills.push({k:kind,px:(kind==='in'&&isFinite(e)?e:(isFinite(v)?v:'')),qty:'',dt:''});save();render();}
function delFill(i,fi){DATA[i].fills.splice(fi,1);save();render();}
function addLegFill(i,gi,kind){const leg=DATA[i].legs[gi];if(!Array.isArray(leg.fills))leg.fills=[];
  const v=num(leg.live);leg.fills.push({k:kind,px:isFinite(v)?v:'',qty:'',dt:''});save();render();}
function delLegFill(i,gi,fi){DATA[i].legs[gi].fills.splice(fi,1);save();render();}
function money0(x){return isFinite(x)?(x<0?'-$':'$')+Math.abs(x).toLocaleString(undefined,{maximumFractionDigits:0}):'–';}
function updateRisk(nav,gross,over,biggest){
  const el=document.getElementById('riskmon');if(!el)return;
  const base=bp();
  if(!isFinite(base)||base<=0){el.className='riskmon';
    el.innerHTML='◆ <b>Risk Monitor</b> — enter your <b>NAV</b> above to check allocations.';return;}
  const breach=over>0;
  const b=biggest?(biggest.sym+' '+biggest.a.toFixed(1)+'%'):'—';
  const baseLbl=CFG.storm?'buying power':'NAV';
  if(CFG.storm){                                   // STORM book: deployment vs 2× buying power
    const acctTxt=money0(nav), bpTxt=money0(base);
    const deployed=gross;                          // % of buying power in open positions
    el.className='riskmon'+(breach?' breach':' ok');
    el.innerHTML='◆ <b>STORM Risk Monitor</b> &nbsp; Account <b>'+acctTxt+'</b> · Margin <b>'+MARGIN+'×</b> · Buying power <b>'+bpTxt+'</b> — '+
      (breach?('<span class="rm-bad">⚠ '+over+' name'+(over>1?'s':'')+' over the '+CAP+'% cap</span>')
             :'<span class="rm-ok">✓ all names within the '+CAP+'% cap</span>')+
      ' &nbsp;·&nbsp; largest: <b>'+b+'</b> &nbsp;·&nbsp; deployed: <b>'+deployed.toFixed(0)+'% of buying power</b>'+(deployed>100?' <span class="rm-bad">(⚠ over-deployed)</span>':'');
    return;
  }
  const gtxt=gross.toFixed(0)+'% of NAV'+(gross>300?' <span class="rm-bad">(⚠ over 3× gross)</span>':'');
  el.className='riskmon'+(breach?' breach':' ok');
  el.innerHTML='◆ <b>TEF Risk Monitor</b> · cap <b>'+CAP+'% / trade</b> — '+
    (breach?('<span class="rm-bad">⚠ '+over+' position'+(over>1?'s':'')+' over the '+CAP+'% limit — reduce on the next open</span>')
           :'<span class="rm-ok">✓ all open positions within the '+CAP+'% limit</span>')+
    ' &nbsp;·&nbsp; largest: <b>'+b+'</b> &nbsp;·&nbsp; gross exposure: <b>'+gtxt+'</b>';
}
function saveNav(){if(CFG.navLock!=null)return;localStorage.setItem(NAVKEY,document.getElementById('nav').value||'');refresh();}
function loadNav(){const el=document.getElementById('nav');
  if(CFG.navLock!=null){el.value=CFG.navLock;el.readOnly=true;el.style.opacity=.75;return;}
  const v=localStorage.getItem(NAVKEY);if(v!=null)el.value=v;}
// ── live / updated marks — overlay the build's marks onto seeded rows ──
let MARKS_ASOF='', MARKS_PROV=false;
function renderMarks(ok,manual){
  const el=document.getElementById('marks');if(!el)return;
  if(!ok){el.innerHTML='<span class="dot" style="background:#B22222"></span> marks feed unavailable — the <b>Live</b> column is editable by hand';return;}
  el.innerHTML='<span class="dot'+(MARKS_PROV?' prov':'')+'"></span> Marks '+(MARKS_PROV?'<b>provisional (intraday)</b>':'as of last close')+
    ' &middot; updated <b>'+MARKS_ASOF+'</b> &middot; overlays the live-book rows only (your fills &amp; plans are untouched)'+(manual?' &middot; <span style="color:#1B7A43">✓ refreshed</span>':'');
}
const SYM2TID={};SEED.forEach(r=>{if(r.tid)SYM2TID[r.sym]=r.tid;});   // fallback for rows saved before tid existed
function applyMarks(m){
  if(!m)return 0;MARKS_ASOF=m.asof||'';MARKS_PROV=!!m.provisional;let n=0;
  if(CFG.storm&&Array.isArray(m.book)){                 // STORM feed: match rows to the current top-10 by ticker
    const px={};m.book.forEach(c=>{if(c.ticker!=null)px[c.ticker]=c.px;});
    DATA.forEach(r=>{const t=r.tid||r.sym;if(t!=null&&px[t]!=null){r.live=px[t];n++;}});
    if(n)save();return n;
  }
  const rows=m.rows||{},syms=m.syms||{};
  DATA.forEach(r=>{const tid=r.tid||SYM2TID[r.sym];if(tid&&!r.tid)r.tid=tid;const mk=tid&&rows[tid];if(mk){
    if(mk.live!=null)r.live=mk.live; if(mk.hi!=null)r.hi=mk.hi; if(mk.lo!=null)r.lo=mk.lo; n++;}
    if(Array.isArray(r.legs))r.legs.forEach(leg=>{if(leg.sym&&syms[leg.sym]!=null)leg.live=syms[leg.sym];});});
  if(n){save();}return n;
}
function refreshMarks(manual){
  fetch((CFG.marks||'data/blotter_marks.json')+'?cb='+Date.now()).then(x=>x.ok?x.json():Promise.reject()).then(m=>{
    const n=applyMarks(m);renderMarks(true,manual);render();
  }).catch(()=>{renderMarks(false,manual);});
}
function addRow(){DATA.push({tid:null,sym:'',side:'Long',qty:'',fillpct:'',paid:'',live:'',din:'',sold:'',dout:'',note:'',hi:null,lo:null,ds:1,plan:[],fills:[],legs:[],archived:false});save();render();}
function delRow(i){DATA.splice(i,1);delete OPEN[i];save();render();}
function resetSeed(){if(confirm('Reset the blotter to the live-book seed? This clears your edits and exit plans.')){DATA=JSON.parse(JSON.stringify(SEED));for(const k in OPEN)delete OPEN[k];save();render();}}
function exportCSV(){
  const cols=['sym','side','qty','fillpct','paid','live','din','sold','dout','note'];
  const head=['Symbol','Side','Qty','Fill%','PricePaid','Live','DateIn','PriceSold','DateOut','Note','AvgEntry','OpenSh','Realized$','Open$','Status','FillsJSON','LegsJSON','ExitPlanJSON','Archived'];
  const lines=[head.join(',')];
  DATA.forEach(r=>{
    const useLegs=hasLegs(r);
    const Lc=useLegs?legsCompute(r):null;
    const F=(!useLegs&&Array.isArray(r.fills)&&r.fills.length)?fillsCompute(r):null;
    const P=(Array.isArray(r.plan)&&r.plan.length)?planCompute(r):null;
    const sign=sgn(r),p=num(r.paid),s=num(r.sold);
    let avg=NaN,osh=NaN,real=NaN,open=NaN,status='';
    if(Lc){real=Lc.realized;open=Lc.openPnl;status=Lc.openAny?(Lc.outAny?'Partial':'Open'):(Lc.hasReal?'Closed':'');}
    else if(F&&F.has){avg=F.avgEntry;osh=F.openQ;real=F.realized;open=F.openPnl;status=F.openQ>0?(F.outQ>0?'Partial':'Open'):'Closed';}
    else if(isFinite(p)&&isFinite(s)){real=(s-p)*num(r.qty)*sign;status='Closed';avg=p;osh=0;}
    else if(isFinite(p)){status=(P&&P.execSh>0)?'Partial':'Open';real=P&&P.hasReal?P.realized:NaN;open=P?P.openPnl:NaN;avg=p;osh=(P&&isFinite(P.openSh))?P.openSh:num(r.qty);}
    const row=cols.map(k=>'"'+String(r[k]==null?'':r[k]).replace(/"/g,'""')+'"');
    row.push(isFinite(avg)?avg.toFixed(4):'',isFinite(osh)?osh:'',isFinite(real)?real.toFixed(2):'',isFinite(open)?open.toFixed(2):'',status,
      '"'+JSON.stringify(r.fills||[]).replace(/"/g,'""')+'"','"'+JSON.stringify(r.legs||[]).replace(/"/g,'""')+'"','"'+JSON.stringify(r.plan||[]).replace(/"/g,'""')+'"',r.archived?'1':'');
    lines.push(row.join(','));});
  const blob=new Blob([lines.join('\n')],{type:'text/csv'});const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);a.download='aq_blotter.csv';a.click();
}
function importCSV(ev){
  const f=ev.target.files[0];if(!f)return;const rd=new FileReader();
  rd.onload=()=>{const lines=rd.result.split(/\r?\n/).filter(x=>x.trim());if(lines.length<2){alert('Empty CSV');return;}
    const parse=l=>{const o=[];let cur='',q=false;for(let ch of l){if(ch==='"'){q=!q;}else if(ch===','&&!q){o.push(cur);cur='';}else cur+=ch;}o.push(cur);return o;};
    const rows=lines.slice(1).map(parse);
    DATA=rows.map(c=>{let fills=[],legs=[],plan=[];try{fills=JSON.parse(c[15]||'[]');}catch(e){}try{legs=JSON.parse(c[16]||'[]');}catch(e){}try{plan=JSON.parse(c[17]||'[]');}catch(e){}
      const r={sym:c[0]||'',side:(c[1]==='Short'?'Short':'Long'),qty:c[2]||'',fillpct:c[3]||'',paid:c[4]||'',live:c[5]||'',din:c[6]||'',sold:c[7]||'',dout:c[8]||'',note:c[9]||'',hi:null,lo:null,plan:plan,fills:fills,legs:legs,archived:(c[18]==='1'||c[18]==='true')};
      migrate(r);return r;});
    for(const k in OPEN)delete OPEN[k];save();render();};
  rd.readAsText(f);ev.target.value='';
}
loadNav();render();
refreshMarks(false);                                  // pull the latest build marks on load
setInterval(()=>refreshMarks(false),5*60*1000);       // and every 5 min while the page is open
</script>
</body></html>"""

# ── Data ─────────────────────────────────────────────────────────────────────
SYMS = ["AAPL", "NVDA", "IWF", "IWD", "INTC", "META", "BRK-B", "IWM", "SPY", "EEM", "IWV", "SHY", "PLTR", "XLI", "MTUM", "MU", "NEM", "GLD", "CAT", "PANW", "SPCX", "TSLA", "XPH", "RSP"]
print("Fetching protocol universe..." + (" [intraday]" if INTRADAY else ""))
raw = _scan_fetch(SYMS, "protocol_universe", INTRADAY)
CL = raw["Close"];  LO = raw["Low"]
if isinstance(CL, pd.Series): CL = CL.to_frame()
if isinstance(LO, pd.Series): LO = LO.to_frame()
CL = CL.dropna(how="all"); LO = LO.reindex(CL.index)
asof = CL["SPY"].dropna().index[-1] if "SPY" in CL.columns else CL.dropna(how="all").index[-1]
CL = CL.loc[:asof]; LO = LO.loc[:asof]
print(f"Fetched {len(SYMS)} symbols, asof {asof.date()}")


def _sessions_since(idx, trig):
    """Trading sessions elapsed after the trigger date (trigger day = session 0)."""
    t = pd.Timestamp(trig)
    return int((idx > t).sum())

def _at(series, trig):
    """Value locked at the trigger-date close (as-of at-or-before)."""
    s = series.dropna()
    v = s.asof(pd.Timestamp(trig))
    return float(v) if pd.notna(v) else float(s.iloc[-1])

def _pct(a, b):
    return (a / b - 1.0) * 100.0


# ── Trade compute ────────────────────────────────────────────────────────────
def build_nvda():
    s = CL["NVDA"].dropna(); lo = LO["NVDA"].reindex(s.index)
    trig = "2026-07-07"
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    pnl = _pct(cur, entry)                       # long
    sig_low = _at(lo, trig)
    below_sig_low = cur < sig_low
    # rent-the-bounce clock: edge lives ~sessions 10-15, dies after ~20
    if sess >= 20:
        stt, sc = "CLOCK EXPIRED", "red"
    elif below_sig_low and sess >= 1:
        stt, sc = "INVALIDATION WATCH", "red"
    elif sess >= 10:
        stt, sc = "EXIT WINDOW (10-15d)", "amber"
    else:
        stt, sc = "ACTIVE", "green"
    return dict(
        id="nvda65", code="AQI-TR-2026-007", pdf="AQI-TR-2026-007_NVDA_65Day_Low_Reversal.pdf",
        title="NVDA — 65-Day Low Reversal", sub="Rent the bounce, don't buy the bottom",
        cls="Single · Directional", dir="LONG NVDA", dcolor="#1B7A43",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}", entry_note="at the Jul 7 close (signal session)",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, sess=sess,
        status=stt, scolor=sc,
        horizon="Tactical · edge concentrates at sessions 10-15 (80% hit), decays after 20",
        sizing="Standard tactical clip — this is an oversold bounce, not a position-initiation",
        rows=[
            ("Time stop", "Session ~15", "edge dies past 3 weeks — 3 of 4 prior winners round-tripped by day 30"),
            ("Soft target", "+4 to +4.5%", "mean drift by sessions 10-15 in prior events"),
            ("Invalidation", f"close &lt; ${sig_low:,.2f}", "back below the signal-day reversal low = failed capitulation"),
        ],
        edge=[("+1d", "-1.4%", "40%"), ("+5d", "+6.1%", "60%"), ("+10d", "+3.0%", "80%"),
              ("+15d", "+4.1%", "80%"), ("+30d", "-5.6%", "20%")],
        edge_note="Median forward return / win-rate after the 5 prior 65-day-low reversal prints (Apr 2023–Jul 2026; 3 independent episodes, 1 drawdown regime).",
        caveat="Data honesty: in the BATS file the Jul 7 session low did <b>not</b> strictly undercut the prior 65-session low — today's bar qualifies in spirit (gap to range low, positive reversal) but not under the strict definition. n=5, all in one regime; descriptive, not inferential.",
        prog=None,
    )

def build_aapl_nvda():
    r = (CL["AAPL"] / CL["NVDA"]).dropna()
    trig = "2026-07-02"
    entry = 1.584                                # fixed live entry from the proposal
    cur = float(r.iloc[-1]); sess = _sessions_since(r.index, trig)
    sig_close = _at(r, trig)
    pnl = _pct(cur, entry)                        # long the ratio
    underwater = cur < entry
    TIMESTOP = 5
    if sess >= TIMESTOP and underwater:
        stt, sc = "ABORT — TIME STOP", "red"
    elif cur < sig_close * 0.99:            # past the 1% chop the note tolerates
        stt, sc = "INVALIDATION WATCH", "amber"
    elif sess >= TIMESTOP:
        stt, sc = "PAST GATE — HELD", "green"
    else:
        stt, sc = f"ACTIVE · SESSION {sess} OF {TIMESTOP}", "green"
    return dict(
        id="aaplnvda", code="Trade Execution Proposal", pdf="AAPL_NVDA_Trade_Thesis.pdf",
        title="AAPL / NVDA — Breakout After the Base", sub="Trade the momentum, leash it to the AI-era base rate",
        cls="Ratio spread · Dollar-neutral", dir="LONG AAPL / SHORT NVDA", dcolor="#1B7A43",
        trig=trig, entry=entry, entry_lbl=f"{entry:.3f}", entry_note="live ratio at the Jul 2 signal",
        cur=cur, cur_lbl=f"{cur:.3f}", pnl=pnl, sess=sess,
        status=stt, scolor=sc,
        horizon="Momentum with a hard clock — the Session-5 close is the decision point",
        sizing="Reduced. Sized for a threadbare n=3 AI-era base rate, not the 27-year average",
        rows=[
            ("⏱ Time stop (the ultimatum)", f"Session {TIMESTOP}",
             f"if the ratio is underwater vs {entry:.3f} at the Session-5 close, abort — all 3 AI-era events were underwater by session 5"),
            ("Trailing risk", f"hold &gt; {sig_close:.3f}", "allow 1-3% chop, but invalidate on a break below the signal-day close"),
            ("Base rate", "AI-era n=3", "post-2023 breakouts averaged -11.2% by session 45 (0% hit at sessions 5 &amp; 10)"),
        ],
        edge=[("Pre-2016", "+18.0%", "n=18"), ("2016-22", "neg", "n=9"), ("AI-era 23+", "-11.2%", "n=3")],
        edge_note="Mean forward return of the drought→compression→breakout signal by regime (27 years, 28 occurrences). The base rate you actually live in is the AI-era row.",
        caveat="The dossier's live-path exhibit was drawn off intraday strength; close-to-close the ratio is marking near its 1.584 entry. Don't over-read the first two sessions — even the pre-2016 winners gave back 1-3% early before working, and all three AI-era analogs were underwater by session 5. The Session-5 close is the real tell.",
        prog=None,
    )

def build_iwf_iwd():
    r = (CL["IWF"] / CL["IWD"]).dropna()
    ma65 = r.rolling(65).mean()
    trig = "2026-07-07"
    entry = _at(r, trig); cur = float(r.iloc[-1])
    sess = _sessions_since(r.index, trig)
    pnl = _pct(entry, cur)                        # SHORT the ratio: gain when ratio falls
    ma = float(ma65.iloc[-1]); dist_ma = _pct(cur, ma)
    roc65 = _pct(cur, float(r.iloc[-66])) if len(r) > 66 else float("nan")
    below = (r < ma65)
    consec = 0
    for v in below.iloc[::-1]:
        if bool(v): consec += 1
        else: break
    ma_falling = ma < float(ma65.iloc[-22]) if len(ma65) > 22 else False
    STOP = round(ma, 4); SHELF = 0.4675          # invalidation = reclaim of the DECLINING 65-day MA (not a fixed price)
    # targets (ratio falls): (label, level)
    tgts = [("Shelf break → full size", 0.4675), ("Target 1", 0.4500),
            ("Target 2 (base case)", 0.4360), ("Target 3 (extension)", 0.4192)]
    if cur >= STOP:
        stt, sc = "STOPPED / INVALIDATED", "red"
    elif cur < SHELF:
        stt, sc = "TRANCHE 2 ARMED — FULL SIZE", "green"
    else:
        stt, sc = "TRANCHE 1 — HALF SIZE", "green"
    # progress from entry(0.4888) toward base-case target 0.4360
    lo_t, hi_t = 0.4360, entry
    prog = max(0.0, min(1.0, (entry - cur) / (entry - lo_t))) if entry > lo_t else 0.0
    trows = []
    for lbl, lv in tgts:
        d = _pct(lv, cur)
        hit = cur <= lv
        trows.append((lbl, f"{lv:.4f}", f"{d:+.1f}%", hit))
    return dict(
        id="iwfiwd", code="AQI-RN-2026-0707", pdf="AQI_IWF_IWD_STORM_Report.pdf",
        title="IWF / IWD — STORM Short", sub="The terms of the deal have changed: short growth at the Nov-2023 shelf",
        cls="Ratio spread · Dollar-neutral", dir="SHORT IWF / LONG IWD", dcolor="#B22222",
        trig=trig, entry=entry, entry_lbl=f"{entry:.4f}", entry_note="IWF/IWD at the Jul 7 close · tranche 1 (50%) at market",
        cur=cur, cur_lbl=f"{cur:.4f}", pnl=pnl, sess=sess,
        status=stt, scolor=sc,
        horizon="6-12 month factor unwind · staged entry, staged exits",
        sizing="3-5% NAV at quarter-Kelly · complete the position on a confirmed daily close below 0.4675",
        rows=[
            ("Stop / invalidation", f"~{STOP:.4f}", "65d MA reclaim (declining) + a 2-day hold with ROC65 turning positive"),
            ("65-day MA", f"{ma:.4f}", f"ratio is {dist_ma:+.1f}% vs the 65d ({'declining' if ma_falling else 'rising'}) · {consec} consecutive closes below"),
            ("Momentum (ROC65)", f"{roc65:+.1f}%", "65-day rate-of-change — a sustained move above zero is the lead invalidation"),
        ],
        targets=trows,
        edge=[("6M base", "-8.1%", "50%"), ("12M base", "-14.6%", "prob-wtd"), ("Bull inval.", "+11%", "35%")],
        edge_note="Probability-weighted Monte-Carlo expectation (50% 2022-style unwind / 15% 2000-style tail / 35% bull resumption). Reward-to-risk ≈ 4:1 to Target 1, 5.4:1 to the base case.",
        caveat="Regime-conditioned samples are small (7 AI-leg vs 9 post-peak dip-buys; the post-peak entries overlap) and the unwind analog set is n=2. The shelf has not broken on a closing basis — third tests of major support do sometimes hold; tranche sizing is why.",
        prog=prog,
    )

def build_soybean():
    s = _soybean_series(INTRADAY)["close"]
    s.index = pd.to_datetime(s.index)
    trig = "2026-07-08"                               # study trade date — the signal-session close (~1,201)
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    pnl = _pct(cur, entry)                        # long
    ma65 = float(s.rolling(65).mean().iloc[-1])
    hi200 = float(s.shift(1).rolling(200).max().iloc[-1])
    T1, T2, T3 = hi200, entry * 1.08, entry * 1.15
    STOP = entry * 0.95
    if cur <= STOP:
        stt, sc = "STOPPED", "red"
    elif cur < ma65:
        stt, sc = "INVALIDATION WATCH", "amber"
    elif sess >= 21:
        stt, sc = "CLOCK — SCALE OUT", "amber"
    else:
        stt, sc = "ACTIVE", "green"
    prog = max(0.0, min(1.0, (cur - entry) / (T1 - entry))) if T1 > entry else 0.0
    _r1, _r2 = entry * 1.026, entry * 1.08; _mid = _r1 + 0.5 * (_r2 - _r1)   # ladder R1/R2 + the 50% exhaustion arm
    trows = []
    for lbl, lv in [("Target 1 · 200d high", T1), ("Target 2 · winner MFE", T2),
                    ("Target 3 · drought path", T3)]:
        trows.append((lbl, f"{lv:,.0f}", f"{_pct(lv, cur):+.1f}%", cur >= lv))
    return dict(
        id="soybean", code="Soybean STORM", href="soybean_storm.html", pdf=None,
        title="Soybeans — Summer-Thrust Long", sub="Rent the front-loaded weather thrust, hard-stop the tail",
        cls="Future · Directional", dir="LONG ZS", dcolor="#5A7302",
        trig=trig, entry=entry, entry_lbl=f"{entry:,.0f}", entry_note="at the Jul 7 close (signal session)",
        cur=cur, cur_lbl=f"{cur:,.0f}", pnl=pnl, sess=sess,
        status=stt, scolor=sc,
        horizon="Tactical · edge concentrates through ~session 21, fades by day 42",
        sizing="Modest / tactical — a weather-market rental (n=7 with a -13% tail)",
        rows=[
            ("Hard stop", f"{STOP:,.0f} (-5%)", "caps the 2015-style tail — winners never breached -2% in 21 sessions"),
            ("Soft invalidation", f"2-day close &lt; {ma65:,.0f}", "back below the 65-day MA voids the reclaim"),
            ("Time stop", "~Session 21", "hold past 3 weeks only on new highs / rising 65d (the 2010-2012 trend path)"),
            ("Exhaustion-out", f"sell balance @ R1 {_r1:,.0f}", f"protective out: after the 20% take at R1, if price runs ≥50% toward R2 (≥~{_mid:,.0f}) then rolls back to R1 WITHOUT tagging R2 ({_r2:,.0f}), dump the balance at R1 — locks the gain vs round-tripping to breakeven"),
        ],
        targets=trows,
        edge=[("+5d", "+3.2% · 57%", ""), ("+10d", "+2.9% · 71%", ""),
              ("+21d", "+1.0% · 71%", ""), ("+42d", "-2.3% · 29%", "the fade")],
        edge_note="Median forward return / win-rate after the 7 prior summer thrusts (CBOT continuous, since 2010). Front-loaded: rewarded through ~3 weeks, then a mid-cycle fade — hence the short clock.",
        caveat="n=7, one seasonal regime (all summer weather markets). The -13% Aug-2015 tail is the entire reason for the -5% stop and modest size; a drought (2012 ran +20%) is the upside tail. See the full <a href='soybean_storm.html'>STORM study</a>.",
        prog=prog,
    )

def build_intc():
    s = CL["INTC"].dropna()
    trig = "2026-07-07"
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    SHORT_K, LONG_K = 103.0, 85.0        # 65d MA and measured-move floor
    cushion = _pct(cur, SHORT_K)          # INTC above the short strike = the win line
    expiry = pd.Timestamp(trig) + pd.Timedelta(days=63)
    dte = max(0, (expiry.normalize() - asof.normalize()).days)
    if cur < LONG_K:
        stt, sc = "BELOW FLOOR — INVALIDATION", "red"
    elif cur < SHORT_K:
        stt, sc = "IN THE SPREAD (drawdown)", "amber"
    elif dte <= 21:
        stt, sc = "MANAGE — 21 DTE WINDOW", "amber"
    else:
        stt, sc = "ABOVE SHORT STRIKE", "green"
    return dict(
        id="intc", code="AQI-RN-2026-0707", pdf="AQI-RN-2026-0707_INTC_Crash_Above_Trend.pdf", href=None,
        title="INTC — Crash Above the Trend", sub="The edge lives past the drawdown — express it as short puts, not stock",
        cls="Options · Defined-risk short put spread", dir="SHORT 103/85 PUT SPREAD", dcolor="#0B7285",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=f"INTC at the signal close · sell the ~63-DTE 103/85 put spread for ~$7.5 credit ($10.4 wide, ~$2.9 net risk)",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=cushion, sess=sess,
        pnl_label="Cushion", pnl_sub=f"INTC vs the $103 short strike · {dte} DTE",
        status=stt, scolor=sc,
        horizon=f"~63 DTE (expiry ~{expiry.strftime('%b %d')}) · day 10 is the historical low-water mark · manage at 75% credit or 21 DTE",
        sizing="10-15% of the options risk budget — deep fractional Kelly (empirical Kelly 84% full, AQ small-sample haircut applied)",
        rows=[
            ("Structure", "Short $103 / Long $85 put", "strikes at the 65-day MA and the measured-move floor; the structure is the stop"),
            ("Take profit", "75% of credit, or 21 DTE", "whichever comes first — max loss defined at entry, no price stop"),
            ("Thesis invalidation", "weekly close &lt; $85", "would mark a 2002-style trend failure &amp; argue against re-loading"),
            ("Watch", "~session 10 low-water mark", "weakness into day 10 is expected behaviour, not signal failure"),
        ],
        edge=[("+10d", "-2.6% · 44%", "chop"), ("21d MAE", "-10.1%", "the drawdown"),
              ("+63d stock", "+7.2% · 75%", "resolution"), ("Put spread", "+5.3% · 88%", "empirical 63d")],
        edge_note="Broadened cohort N=9 (8 completed, ROC5 ≤ -10% with close &gt; 65d MA): the pattern chops for ~10 days, suffers ~-10% max adverse excursion, then resolves +19.0% mean / 75% win at 63 days because the trend filter guarantees an intact uptrend. The 103/85 put-spread sale monetizes that drawdown-then-recovery — +5.3% mean / 88% win across the 8 outcomes.",
        caveat="N=3 strict / N=9 broadened, regime-concentrated in 2025-26 with one +94% underlier outcome. The edge survives ONLY without a stop (a MA-stop rule gets hit 7 of 8 times for -4.7% expectancy) — which is why this is a defined-risk short-put structure, not stock. Option marks aren't tracked live here; the card marks the underlying vs the strikes. See the full <a href='reports/AQI-RN-2026-0707_INTC_Crash_Above_Trend.pdf'>dossier</a>.",
        prog=None,
    )

def build_panw():
    s = CL["PANW"].dropna()
    trig = "2026-07-20"                                   # study date — enter at this close
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    SHORT_K, LONG_K, BREAKEVEN = 355.0, 385.0, 365.0     # bear call spread: short 355 / long 385
    cushion = _pct(SHORT_K, cur)                          # how far the short strike sits ABOVE spot (+ = safe)
    ma200 = float(CL["PANW"].rolling(200).mean().iloc[-1])
    ext = _pct(cur, ma200)
    expiry = pd.Timestamp("2026-08-21")
    dte = max(0, (expiry.normalize() - asof.normalize()).days)
    if cur >= LONG_K:
        stt, sc = "MAX-LOSS ZONE (&gt; long strike)", "red"
    elif cur >= BREAKEVEN:
        stt, sc = "ABOVE BREAKEVEN — MANAGE", "red"
    elif cur >= SHORT_K:
        stt, sc = "IN THE SPREAD", "amber"
    elif dte <= 21:
        stt, sc = "DECAYING — 21 DTE WINDOW", "green"
    else:
        stt, sc = "BELOW SHORT STRIKE — DECAYING", "green"
    return dict(
        id="panw", code="AQI-ES-2026-PANW", pdf="PANW_Exhaustion_Strategy.pdf", href=None,
        title="PANW — Selling the Pause, Not the Crash", sub="Fade a record 200-day extension with a defined-risk call-spread sale",
        cls="Options · Defined-risk short call spread", dir="SHORT 355/385 CALL SPREAD", dcolor="#B22222",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=f"PANW at the {pd.Timestamp(trig).strftime('%b %d')} study close (+{ext:.0f}% ext = record exhaustion) · sell the Aug 21 355/385 call spread for ~$10 credit ($30 wide, ~$20 net risk)",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=cushion, sess=sess,
        pnl_label="Cushion", pnl_sub=f"PANW below the $355 short strike · {dte} DTE to Aug 21",
        status=stt, scolor=sc,
        horizon=f"~{dte} DTE (Aug 21 monthly) · a probability sale, not a vol sale · win anywhere below ~$365 at expiry · manage at 50% of max profit or into earnings",
        sizing="~7% discretionary Kelly of the options risk budget — short ~20-delta, treat as a directional fade wearing an income costume",
        rows=[
            ("Structure", "Short $355 / Long $385 call", "Aug 21 '26 · credit ≥$10 (≥33% of the $30 width); the structure is the stop"),
            ("Breakeven / max loss", "~$365 (+4.7%) / ~$20", "loses only if PANW closes above ~$365 at expiry; R:R ~1:2"),
            ("Take profit", "50% of max profit, or into earnings", "back-loaded theta — clean decay in week 4 on a pre-earnings expiry"),
            ("Thesis invalidation", "close &gt; ~$365 / earnings inside window", "a reclaim above breakeven, or a Q4 report landing before Aug 21, breaks the setup"),
        ],
        edge=[("Setup", f"+{ext:.0f}% vs 200d", "record extension"), ("Rejections", "3× at $366–369", "exhaustion, not pullback"),
              ("Req. win", "~66% · 20Δ", "probability sale"), ("Analog", "1 of 1 broke it", "risk = the thesis")],
        edge_note=f"PANW ran a textbook exhaustion sequence — a record <b>+{ext:.0f}% above its 200-day</b>, three probes of $366–369 in ten sessions each rejected, realized vol at the 85–95th percentile, and insiders reducing. The call-spread sale needs only a <b>pause</b>: it wins anywhere below ~$365 at the Aug 21 expiry and dies before the estimated Q4 report. Since the {pd.Timestamp(trig).strftime('%b %d')} study close (${entry:,.2f}) PANW has fallen to <b>${cur:,.2f}</b> ({_pct(cur,entry):+.1f}%) — into the profit zone.",
        caveat=f"AI-generated briefing (NotebookLM) — the numbers were re-checked against real PANW: the {pd.Timestamp(trig).strftime('%b %d')} close (${entry:,.2f}) and the +{ext:.0f}% 200-day extension tie out exactly (our 10-day realized vol reads ~48% / 85th-pctile, a touch tamer than the deck's 67% / 95th). The loss scenario — a close above ~$365 in 24 sessions with no earnings catalyst — has happened <b>once</b> in the file's history (the last eight weeks up into this print), so the sample behind the win rate is thin. <b>Key dependency:</b> the thesis requires PANW's Q4 earnings to fall AFTER Aug 21 — confirm the report date; if it lands inside the window the edge inverts. Option marks aren't tracked live; the card marks the underlying vs the strikes. See the <a href='reports/PANW_Exhaustion_Strategy.pdf'>full dossier</a>.",
        prog=None,
    )

def build_iwd_island():
    if "IWD" not in CL.columns:
        return None
    s = CL["IWD"].dropna()
    trig = "2026-07-08"                                   # confirmation session (t+1 ≤ −1%) — the trade date
    ISLAND_HI = 249.26                                    # Jul-7 intraday high (the island top); a close above negates it
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    pnl = _pct(entry, cur)                                # SHORT: gain when IWD falls
    TAIL = round(ISLAND_HI * 0.88, 2)                     # the ~1-in-8 crack (2010 analog ≈ −12%)
    negated = cur > ISLAND_HI
    if negated:
        stt, sc = "SIGNAL NEGATED — CLOSE &gt; $249.26 ISLAND HIGH", "red"
    elif cur <= TAIL:
        stt, sc = "TAIL PAID — the 1-in-8 crack", "green"
    else:
        stt, sc = "TAIL HEDGE LIVE · signal weak (drifting up, as modeled)", "amber"
    return dict(
        id="iwdisland", code="AQ-QNT-2026-0708-IWD", pdf="AQ-QNT-2026-0708-IWD_Island-Top-Analog.pdf", href=None,
        title="IWD — Island-Top Analog", sub="New-high/weak-close exhaustion — LOW conviction by design; a tail hedge, not a reliable short",
        cls="Options · Bearish tail hedge (island-top analog)", dir="SHORT IWD · defined-risk tail hedge", dcolor="#8B5E00",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=f"the {pd.Timestamp(trig).strftime('%b %d')} confirmation close (${entry:,.2f}) after the Jul-7 new-high/weak-close island top — a SMALL defined-risk bearish clip (long puts / put spread); the median path is near-noise, so this is tail insurance sized as a lottery ticket",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, pnl_label="P&amp;L · short (tail hedge)",
        pnl_sub=f"IWD vs the ${entry:,.2f} entry · island top ${ISLAND_HI:.2f} ({_pct(cur, ISLAND_HI):+.1f}%)", sess=sess,
        status=stt, scolor=sc,
        horizon="A fat-left-tailed insurance clip, NOT a grind-lower short. The median t+20 is +0.16% (62% green) — you are paying for the ~1-in-8 event (2010 ran −12%). Small size, defined risk, or don't bother",
        sizing="Lottery / tail-insurance clip — the smallest position in the book. The study's own read is 'strip the 2010 tail and the pattern is close to noise', so size to the premium you'd spend on insurance, not to a thesis",
        rows=[
            ("Signal", "new 200-day high + close bottom 20% of range + t+1 ≤ −1%", "island-top analog; fired Jul-7 (close bottom 11% of range) → Jul-8 (−1.0%)"),
            ("Honest read", "median near-noise; 62% green by t+20", "NOT a reliable short — the forecasting content is the fat left tail (the ~1-in-8 first-crack event), nothing more"),
            ("Structure", "defined-risk bearish (small put / put spread)", "premium capped; the study gave the signal, not the vehicle — this is the honest low-conviction expression"),
            ("Invalidation", "a close above the $249.26 island high", "a new high negates the island top — stand down (already within ~0.3%: the modeled drift-up)"),
        ],
        edge=[("t+20 median", "+0.16%", "near-noise"), ("% green t+20", "62%", "usually drifts up"),
              ("The tail", "~1-in-8", "2010 ran −12%"), ("Sample", "n=10 (8 full)", "2 pairs non-indep")],
        edge_note=f"10 island-top analogs in 26 years of IWD (8 with complete t+60). The t+1 drop is DEFINITIONAL (baked into the trigger), so the forecasting content starts at t+5 — and there it is weak: median t+5 −0.63% (22% green), median t+20 +0.16% (62% green). What poisons the mean is one tail — the 2010-04-26 event atop the flash-crash ran to −12% by t+30–60. Strip it and the pattern is close to noise. This is <b>tail insurance against the ~1-in-8 first-crack event, not a reliable short</b>. Verified on yfinance: Jul-7 new high, close in the bottom 11% of range; Jul-8 −1.0%.",
        caveat=f"By the study's own account this is a WEAK, fat-left-tailed signal — implement it small or not at all. n=10 (8 complete), two non-independent pairs, and the live signal is partly a re-fire of a Jun-16 event ~15 sessions earlier (which went −0.8% at t+5 then recovered to +0.4% by t+10). <b>Status now: IWD has drifted back to ${cur:,.2f}, +${_pct(cur, entry):.1f}% above the entry and within ~0.3% of the ${ISLAND_HI:.2f} island high</b> — exactly the modeled 62%-green drift-up; the short is underwater and near its invalidation. The tail is still open, but this is the lowest-conviction position in the book. Option marks aren't tracked live; the card marks IWD vs the levels. See the <a href='reports/AQ-QNT-2026-0708-IWD_Island-Top-Analog.pdf'>full signal study</a>.",
        prog=None,
    )

def build_spyrsp():
    if "SPY" not in CL.columns or "RSP" not in CL.columns:
        return None
    r = (CL["SPY"] / CL["RSP"]).dropna()
    trig = "2026-06-29"                                   # t+1 after the Jun-26 study date (user directive)
    entry = _at(r, trig); cur = float(r.iloc[-1])
    sess = _sessions_since(r.index, trig)
    pnl = _pct(cur, entry)                                # LONG the ratio: gain when SPY/RSP rises (the snapback)
    T1, T2, T3 = round(entry * 1.03, 4), round(entry * 1.05, 4), round(entry * 1.0795, 4)   # +3 / +5 / +7.95% (12W bounce)
    STOP = round(entry * 0.978, 4)                        # −2.2%: a break down = the structural inversion starting
    WIN12 = 60                                            # ~12 weeks in sessions — the tactical window
    if cur <= STOP:
        stt, sc = "STOPPED — structural inversion underway", "red"
    elif cur >= T3:
        stt, sc = "12W SNAPBACK CAPTURED — book / rotate to RSP", "green"
    elif sess >= WIN12:
        stt, sc = "TIME STOP — 12W window elapsed", "amber"
    else:
        stt, sc = f"TACTICAL LONG — awaiting snapback (s{sess})", "amber"
    trows = [(lbl, f"{lv:.4f}", f"{_pct(lv, cur):+.1f}%", (cur <= lv if stp else cur >= lv)) for lbl, lv, stp in
             [("Snapback T1 (+3%)", T1, False), ("Snapback T2 (+5%)", T2, False),
              ("12W bounce (+7.95%)", T3, False), ("Structural-inversion stop (−2.2%)", STOP, True)]]
    return dict(
        id="spyrsp", code="AQI-2026-SPYRSP", pdf="SPY_RSP_Ratio_Anomaly.pdf", href=None,
        title="SPY / RSP — Breadth-Shock Snapback", sub="Fade a 99.9th-pctile ratio drop for the ~12-week cap-weighted snapback — n=1, a coin toss by the study's own heatmap",
        cls="Ratio spread · Dollar-neutral (LONG the ratio)", dir="LONG SPY / SHORT RSP", dcolor="#1F6F8B",
        trig=trig, entry=entry, entry_lbl=f"{entry:.4f}",
        entry_note=f"SPY/RSP at the t+1 close ({entry:.4f}) after the Jun-26 −3.28% breadth shock — a tactical LONG the ratio for the cap-weighted snapback; the 52-week view is the OPPOSITE (rotate to RSP)",
        cur=cur, cur_lbl=f"{cur:.4f}", pnl=pnl, pnl_label="P&amp;L · long ratio",
        pnl_sub=f"SPY/RSP vs the {entry:.4f} t+1 entry · signal wk ~3.46 (−3.28%)", sess=sess,
        status=stt, scolor=sc,
        horizon="Tactical 1–12 weeks (the cap-weighted snapback window). The 52-week horizon INVERTS — historically 0% win for SPY/RSP — so this is time-boxed; do NOT hold it into the structural-rotation regime",
        sizing="5% NAV (user directive) — but treat as a low-conviction clip: the edge is n=1 and the study's own probability heatmap is a 50% coin-toss through 26 weeks",
        rows=[
            ("Signal", "−3.28% weekly SPY/RSP drop", "99.9th-pctile weekly move; only 1 other time in 23yr (the 2020-06-01 twin, −4.31%)"),
            ("Near-term (the trade)", "+7.95% mean 12W bounce", "cap-weighted snapback — but from a SINGLE analog; the heatmap win rate is 50% at every horizon 1–26W"),
            ("Long-term (the warning)", "−4.09% at 52W (0% win)", "structural inversion → equal-weight (RSP) outperforms; this is the ALLOCATION warning, not the trade"),
            ("Invalidation", "−2.2% ratio break", "a break down = the snapback failed and the structural rotation began early — cut"),
        ],
        targets=trows,
        edge=[("12W bounce", "+7.95%", "n=1"), ("Win rate 1–26W", "50%", "coin toss"),
              ("52W", "−4.09%", "0% win, rotate"), ("Sample", "n=1", "one 2020 twin")],
        edge_note="The only precise precedent (weekly SPY/RSP drop of this magnitude) is 2020-06-01 (−4.31%): +3.04% at 1W, +7.95% at 12W (peak cap-weighted rebound), then −4.09% at 52W (structural inversion into equal-weight). The 'Elastic Snap' model reads this as concentration-peak → breadth-shock → mean reversion. Verified on yfinance: the signal week printed SPY/RSP ~3.4663 (−2.92% here vs the deck's 3.4532 / −3.28%, a BATS-vs-yfinance gap); since the t+1 entry the ratio has gone essentially FLAT (~3.47), so ~4 weeks in the snapback has NOT begun.",
        caveat="Honest read up front: this is <b>n=1</b>. The '99.9th percentile / 100% win rate' framing rests on a SINGLE 2020 analog; the study's own probability heatmap is an explicit <b>50% coin-toss at every horizon through 26 weeks</b>, only 'resolving' to 0%/100% at 52W on that one observation. On-mandate in TYPE (L1 ratio-spread reversion — fading a &gt;3σ dislocation) but near-zero statistical edge. It is time-boxed (the 52-week view inverts), and 4 weeks in it is flat. Sized at 5% per your directive — I'd treat it as the lowest-conviction position after the IWD-class signals. See the <a href='reports/SPY_RSP_Ratio_Anomaly.pdf'>full study</a>.",
        prog=None,
    )

def build_xph():
    if "XPH" not in CL.columns:
        return None
    s = CL["XPH"].dropna()
    trig = "2026-07-07"                                   # t+1 after the Jul-6 study date (user directive)
    SHELF, RETEST_HI = 57.0, 61.0                        # decade-range top / breakout shelf — weekly close < ~$57 invalidates
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    pnl = _pct(cur, entry)                                # long
    if cur < SHELF:
        stt, sc = "INVALIDATED — WEEKLY CLOSE &lt; ~$57", "red"
    elif cur <= RETEST_HI:
        stt, sc = "RETEST ZONE — the $57–61 shelf holds", "amber"
    else:
        stt, sc = f"BREAKOUT INTACT — thrust phase (s{sess})", "green"
    return dict(
        id="xph", code="AQI-TR-2026-XPH", pdf="XPH_Decade_Breakout.pdf", href=None,
        title="XPH — The Decade Base Resolves", sub="A 10-year-base breakout in SPDR S&amp;P Pharma — momentum continuation (labeled off-mandate exception)",
        cls="Single · Elongated-base breakout (momentum)", dir="LONG XPH", dcolor="#B8860B",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=f"tranche at the t+1 close (${entry:,.2f}) after the Jul-6 study — the deck says DON'T chase the $67 print; history tolerates a red week 1–2 and offered a pullback within the first fortnight",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, pnl_label="P&amp;L · long", pnl_sub=f"XPH vs the ${entry:,.2f} t+1 entry · {_pct(cur, SHELF):+.0f}% above the $57 shelf",
        sess=sess, status=stt, scolor=sc,
        horizon="Multi-week to ~2 quarters — the edge is weeks 5–8 (100% historical win, n=5) into a +11.8% mean by week 26. A structural breakout, not a fast trade",
        sizing="Kelly-fractional, 3.0–8.5% portfolio band — sized to survive a full retest of the $57–61 shelf and absorb the max historical ~8% intraweek draw",
        rows=[
            ("Signal", "decade-base breakout · $67.16 ATH", "10-yr ceiling broken — 528 weeks inside the $28–57 range, +37.6% ignition thrust over 39 weeks"),
            ("Entry", "t+1 · don't chase the $67 print", "history tolerates a red week 1–2; the median episode offered a pullback entry within the first fortnight"),
            ("Invalidation", "weekly close below ~$57", "falling back inside the decade range negates the pattern — NONE of the 5 bullish analogs did this after the thrust began"),
            ("The alpha driver", "the long-base filter", "strict multi-year-dormancy breakouts 5/5; loose 52-wk-high cousins WITHOUT dormancy failed 3/3 (−4% to −20% by wk 8)"),
        ],
        edge=[("Weeks 5–8", "100% win", "n=5"), ("Week 26", "+11.8% mean", "5/5 positive"),
              ("Strict filter", "5/5", "loose 3/3 FAILED"), ("Sample", "n=5 / 20yr", "prior, not promise")],
        edge_note=f"Only 5 elongated-multi-year-base breakouts in 20 years of XPH; all 5 were positive at weeks 5–8 and +11.8% mean at week 26 (5/5). The robustness check is the honest part: the bullish expectancy belongs SPECIFICALLY to breakouts that resolve long dormant bases — the loose 52-week-high cousin (compressed range WITHOUT multi-year dormancy) failed 3 of 3 (−4% to −20% by week 8). Verified on yfinance: XPH tagged $67.16 (Jul 2) → $70.05 ATH (Jul 9), now ${cur:,.2f}, +{_pct(cur, SHELF):.0f}% above the $57 shelf.",
        caveat=f"OFF-MANDATE — a momentum/breakout continuation (enters INTO strength toward new highs); TEF's edge is behavioral EXHAUSTION, so this runs as a labeled exception like USD/JPY & Soybean. n=5 remains n=5 — 'treat the table as a prior, not a promise'. The t+1 entry (${entry:,.2f}) sits slightly above the $67 print the deck says not to chase (your directive was the t+1 date); currently {pnl:+.1f}% (a tolerated red week). Real ETF, verified. Hard invalidation = a weekly close below ~$57. See the <a href='reports/XPH_Decade_Breakout.pdf'>full pattern study</a>.",
        prog=None,
    )

def build_tsla():
    if "TSLA" not in CL.columns:
        return None
    s = CL["TSLA"].dropna()
    trig = "2026-07-24"                                   # execution today — tranche 1 at current levels
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    EVENT_LOW = 291.72                                    # invalidation shelf / short-put strike (study; BATS OHLC)
    ma65 = float(CL["TSLA"].rolling(65).mean().iloc[-1])
    cushion = _pct(cur, EVENT_LOW)                        # TSLA above the event-low invalidation = the win line
    reclaimed = cur >= ma65
    if cur < EVENT_LOW:
        stt, sc = "INVALIDATED — CLOSE &lt; $291.72 EVENT LOW", "red"
    elif reclaimed:
        stt, sc = "65d RECLAIMED — DEPLOY TRANCHE 2", "green"
    elif sess >= 10:
        stt, sc = "REASSESS — 10 SESSIONS, NO RECLAIM", "amber"
    else:
        stt, sc = f"TRANCHE 1 ON — awaiting 65d reclaim (s{sess})", "green"
    return dict(
        id="tsla", code="AQI-ES-2026-TSLA-01", pdf="AQI-ES-2026-TSLA-01.pdf", href=None,
        title="TSLA — The Panic Below the Line", sub="Buy the post-earnings capitulation below the 65-day — split: put-spread core + call-spread satellite",
        cls="Options · Capitulation reversal (split structure)", dir="LONG (short put spread + call satellite)", dcolor="#1B7A43",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=f"tranche 1 at the {pd.Timestamp(trig).strftime('%b %d')} close (${entry:,.2f}) — sell the 30–45 DTE put spread (short strike ≤ ${EVENT_LOW:.2f}) into elevated post-earnings IV + a ¼-size 50–70 DTE long call spread financed from the credit",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=cushion, sess=sess,
        pnl_label="Cushion", pnl_sub=f"TSLA above the ${EVENT_LOW:.2f} event-low invalidation · 65d at ${ma65:,.0f}",
        status=stt, scolor=sc,
        horizon="Split by horizon: the CORE monetizes the reliable front-loaded 10-session bounce (5/5 positive, +14% mean); the SATELLITE owns the back-loaded 50-session tail. Reassess at 10 sessions if no reclaim",
        sizing="Quarter-Kelly with an explicit sample-size discount (n=5 ≈ 4 episodes) → 8–10% terminal; TRANCHE 1 now = 4–5%, tranche 2 (4–5%) staged on a 65-day reclaim within 10 sessions (~Aug 6)",
        rows=[
            ("Core", "short put spread 30–45 DTE · strike ≤ $291.72", "sells the reliable part — filtered cohort 5/5 positive at 5 &amp; 10 sessions (+14.1% mean 10d), into elevated post-earnings IV"),
            ("Satellite", "long call spread 50–70 DTE · ~¼ core risk", "owns the +40.5% mean tail (financed from the credit) — real but cluster-concentrated, too much to size as thesis"),
            ("Staging", "tranche 2 on 65d reclaim ≤10 sessions (~Aug 6)", "the panic fired BELOW the 65-day — a reclaim is the first genuine trend confirmation; buys protection vs the Jan-2024 dud path"),
            ("Invalidation", "closing violation of $291.72", "the event low; every completed filtered event held its shelf — a close below ends it, no averaging"),
        ],
        edge=[("+10d filtered", "+14.1% · 5/5", "reliable bounce"), ("+50d filtered", "+40.5% mean", "median +54.8%"),
              ("Bootstrap", "98th pctile", "p 0.004–0.021"), ("Sample", "n=5 (~4 epi)", "cluster-dependent")],
        edge_note=f"The screen: a close in the bottom quartile of the day's range AND a ≤−11% single-session loss, with the prior close already below the 65-day MA — panic into an established downtrend, not interrupting an uptrend. 6 of 10 since 2021 qualify, including the live Jul 23 event (−14.5%, closed at 15% of range). The filtered cohort (n=5) is stronger and more reliable exactly where it monetizes: <b>+14.1% mean at 10 sessions, 5/5 positive</b> (vs +1.1% baseline), and +40.5% mean / +54.8% median at 50 sessions (80% positive). The filter earns its keep by removing April 2022 — the one panic that occurred above trend and kept falling. Verified on yfinance: Jul 23 −14.5% close at 15% of range, −22.7% below the 65-day; Jul 24 −3.0%.",
        caveat=f"Strong stats but small: <b>n=5 completed events, ≈4 independent episodes</b>; three of the five best outcomes trace to the late-2022 bottoming cluster, so the <b>median (+54.8%) is the honest central tendency, not the mean</b>. The live event already broke pattern once — Jul 24 closed −3% (only the 2nd next-day decline in the 10-event sample): a better entry, or an early tell toward the Jan-2024 dud (the one filtered event that finished −5.3% at 50d). The staging exists so the position never has to decide. Data note: the study's ${EVENT_LOW:.2f} event low is from BATS OHLC and sits below yfinance's 2-day low (~$308) — using the documented ${EVENT_LOW:.2f} as the invalidation shelf. Option marks aren't tracked live; the card marks TSLA vs the levels. See the <a href='reports/AQI-ES-2026-TSLA-01.pdf'>full event study</a>.",
        prog=None,
    )

def build_spcx():
    if "SPCX" not in CL.columns:
        return None
    s = CL["SPCX"].dropna()
    trig = "2026-07-16"                                   # first close below the $135 IPO par — the breach entry
    PAR = 135.0
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    pnl = _pct(entry, cur)                                # SHORT: gain when price falls
    T1, T2, T3 = round(PAR * 0.75, 2), round(PAR * 0.60, 2), round(PAR * 0.48, 2)   # −25 / −40 / −52% of par
    reclaimed = cur > PAR
    if reclaimed:
        stt, sc = "INVALIDATED — RECLAIMED $135 PAR · STAND DOWN", "red"
    elif cur <= T3:
        stt, sc = "BASE-RATE LOW (−52%) — COVER / BOOK", "green"
    elif cur <= T2:
        stt, sc = "REGIME-CHANGE LEG · past −40%", "green"
    elif cur <= T1:
        stt, sc = "CORE SHORT · past −25%, unlock ahead", "green"
    else:
        stt, sc = "SHORT ACTIVE · below par, pre-unlock", "green"
    trows = [(lbl, f"${lv:,.2f}", f"{_pct(lv, cur):+.1f}%", hit) for lbl, lv, hit in
             [("IPO par / invalidation — reclaim &gt; $135", PAR, reclaimed),
              ("Target 1 · −25% of par", T1, cur <= T1),
              ("Target 2 · −40% of par", T2, cur <= T2),
              ("Base-rate low · −52% of par", T3, cur <= T3)]]
    return dict(
        id="spcx", code="AQI-ES-2026-SPCX", pdf="The_SPCX__135_Threshold.pdf", href=None,
        title="SPCX — Breaking the IPO ($135 Par)", sub="Short the mega-IPO par breach; the base rate is a −52% eventual median low unless it reclaims fast",
        cls="Single · IPO par-breach short (SpaceX)", dir="SHORT SPCX (on close &lt; $135)", dcolor="#B22222",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=f"filled short at the ${entry:,.2f} close on {pd.Timestamp(trig).strftime('%b %d')} — the first daily close below the $135 IPO par · the $4.3B Nasdaq-100 passive bid could not hold the line",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, pnl_label="P&amp;L · short", pnl_sub=f"short SPCX vs the ${entry:,.2f} par-breach entry · {_pct(cur, PAR):+.1f}% vs $135 par",
        sess=sess, status=stt, scolor=sc,
        horizon="Multi-week to multi-quarter — the −52% is the EVENTUAL median low; the August 911M-share unlock is the catalyst. Reclaim of $135 within 1–3 weeks is the failed-breakdown off-ramp (Scenario A)",
        sizing="Structural short — base-rate-driven; the hard invalidation is a reclaim of the $135 par (a defined, not-far stop from here), so size to that distance",
        rows=[
            ("Entry", "close &lt; $135 IPO par", f"the par breach filled {pd.Timestamp(trig).strftime('%b %d')} at ${entry:,.2f}; not a support level — a structural threshold over ~2M locked retail allocations"),
            ("Base rate", "−52% eventual median low", "mega-IPO par breaches: history's median low is 52% below par unless the line is reclaimed within 1–3 weeks"),
            ("The tell", "$4.3B forced bid failed", "Nasdaq-100 inclusion buying showed up and price fell anyway — the marginal seller is revealed before the 911M unlock even hits"),
            ("Invalidation", "reclaim &gt; $135 (Scenario A)", "a snap back above par = failed breakdown, supply absorbed — cover and stand down"),
        ],
        targets=trows,
        edge=[("Base rate", "−52% median low", "mega-IPO par breach"), ("vs par now", f"{_pct(cur, PAR):+.0f}%", "already below"),
              ("Catalyst", "911M unlock (Aug)", "supply cascade"), ("Off-ramp", "reclaim $135 in 1–3wk", "failed breakdown")],
        edge_note=f"SPCX (Space Exploration Technologies) IPO'd at $135, popped to ${float(s.max()):,.0f}, then bled back to par. The first daily close below $135 came {pd.Timestamp(trig).strftime('%b %d')} (${entry:,.2f}); it has since fallen to <b>${cur:,.2f}</b> ({_pct(cur, PAR):+.1f}% vs par), a {pnl:+.1f}% gain on the short. The structural case: even a $4.3B mechanical Nasdaq-100 inclusion bid could not hold par, and a 911M-share unlock looms — the base rate for a mega-IPO that breaches par without a fast reclaim is a −52% eventual median low (target ~${T3:,.0f}).",
        caveat=f"AI-generated briefing (NotebookLM), but the underlier is REAL and re-checked on yfinance: SPCX resolves to Space Exploration Technologies, a Nasdaq (NMS) equity, IPO 2026-06-12, {len(s)} sessions of data, now ${cur:,.2f}. Two honesty flags: (1) it's a <b>~6-week-old IPO</b> — no long history, thin float, and short borrow on a hot name can be expensive/hard; the −52% is a cross-sectional base rate from OTHER mega-IPOs, not this one. (2) The 911M unlock and $4.3B-bid figures are the deck's — verify the unlock date/size independently before pressing. Hard invalidation is a reclaim of $135. See the <a href='reports/The_SPCX__135_Threshold.pdf'>full study</a>.",
        prog=None,
    )

def build_usdjpy():
    # USD/JPY trades on its own FX calendar — fetch independently, don't pollute the SPY-anchored equity batch.
    jraw = _scan_fetch(["JPY=X"], "usdjpy_fx", INTRADAY)
    js = jraw["Close"]
    if hasattr(js, "columns"):
        js = js["JPY=X"] if "JPY=X" in js.columns else js.iloc[:, 0]
    s = js.dropna()
    trig = "2026-06-30"                                   # June 2026 monthly close — the structural breakout print
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    LOWER_K, UPPER_K, STOP, TARGET, BREAKOUT = 165.0, 185.0, 152.0, 200.0, 160.75
    move = _pct(cur, entry)                               # underlying's directional progress since the breakout close
    if cur < STOP:
        stt, sc = "STOPPED — 152 MONTHLY CLOSE BROKEN", "red"
    elif cur <= BREAKOUT:
        stt, sc = "BACK IN THE 36-YR RANGE — WATCH", "amber"
    elif cur < LOWER_K:
        stt, sc = "ABOVE BREAKOUT — PRE-STRIKE", "green"
    elif cur < UPPER_K:
        stt, sc = "IN THE SPREAD — WORKING", "green"
    else:
        stt, sc = "AT MAX VALUE (&ge;185)", "green"
    return dict(
        id="usdjpy", code="AQI-ES-2026-JPY", pdf="USD_JPY_160.75_Structural_Breakout.pdf", href=None,
        title="USD/JPY — 36-Year Ceiling Becomes a Floor", sub="A monthly close above the 1990 high; express the upside as a defined-risk call spread",
        cls="FX Options · Defined-risk long call spread", dir="LONG 165/185 CALL SPREAD", dcolor="#B8860B",
        trig=trig, entry=entry, entry_lbl=f"{entry:,.2f}",
        entry_note=f"the Jun-2026 monthly close ({entry:,.2f}) cleared the 36-yr 160.75 ceiling · buy the 12-mo 165/185 call spread (premium is the max loss; skip spot — MoF gap-risk blows through a 152 stop)",
        cur=cur, cur_lbl=f"{cur:,.2f}", pnl=move, sess=sess,
        pnl_label="Spot vs entry", pnl_sub=f"USD/JPY vs the {entry:,.2f} breakout close · needs 165 to start paying at expiry",
        status=stt, scolor=sc,
        horizon=f"~12-month structure (expiry ~mid-2027) · target {TARGET:.0f} (spot) / {UPPER_K:.0f} (spread cap) · R/R ~4.5:1 · a macro breakout, not a fast trade",
        sizing="Defined-risk — the premium paid IS the position; a longer-dated directional call spread, sized as a small % of the options budget",
        rows=[
            ("Structure", "Buy 165C / Sell 185C · 12-mo", "premium is the max loss; capped at 185 (~3–5x leverage on the paid premium)"),
            ("Levels", "breakout 160.75 · target 200 · stop 152", "the 36-yr ceiling is now the floor; R/R ~4.5:1"),
            ("Why a spread, not spot", "MoF intervenes on yen strength", "spot faces a 5–7% intervention gap that blows through stops; the spread's loss is defined &amp; the vol skew (fears yen strength) is your edge"),
            ("Thesis invalidation", "monthly close &lt; 152", "a monthly close back below reclaims the ceiling as resistance — the structural signal fails"),
        ],
        edge=[("Breakout", "monthly &gt; 160.75", "36-yr ceiling"), ("Carry", "~340bps", "Fed 4.4 / BOJ 1.0"),
              ("To 185 cap", f"+{_pct(UPPER_K, cur):.0f}%", "spread max"), ("To 200", f"+{_pct(TARGET, cur):.0f}%", "spot target")],
        edge_note=f"The paradox of Jun 16: the BOJ hiked 25bps to 1.0% (a 30-yr high), the textbook yen-bullish catalyst — and USD/JPY <b>absorbed it and printed a monthly close above the 36-year 160.75 ceiling</b>. A currency that won't rally on its most bullish news has revealed the path of least resistance. Carry stays historically wide (~340bps), Japanese capital outflows are structural, and the energy shock is yen-negative. Since the Jun close ({entry:,.2f}) USD/JPY has pushed to <b>{cur:,.2f}</b> ({move:+.1f}%).",
        caveat=f"AI-generated briefing (NotebookLM), re-checked on yfinance JPY=X: the breakout is real — monthly closes went 159.27 (May) → {entry:,.2f} (Jun) → {cur:,.2f} now, clearing 160.75. The deck's 160.76 vs our {entry:,.2f} Jun close is a data-source gap (TradingView vs yfinance FX fixings, ~0.7%). This is a <b>monthly-close macro signal, n=1 of this exact 36-yr break — a thesis, not a base rate</b>. MoF intervention is a genuine two-sided gap risk (precisely why the vehicle is a defined-risk spread, not stopped spot). Option marks aren't tracked live; the card marks USD/JPY spot vs the strikes, and FX leads the equity book by ~a day. See the <a href='reports/USD_JPY_160.75_Structural_Breakout.pdf'>full dossier</a>.",
        prog=None,
    )

def build_meta():
    s = CL["META"].dropna()
    trig = "2026-07-09"
    t1 = _at(s, trig); cur = float(s.iloc[-1])              # tranche 1: 50% at the Jul 9 signal close
    sess = _sessions_since(s.index, trig)
    ZLO, ZHI, INVAL, MON = 577.0, 584.0, 577.07, 633.27   # retest zone / hard invalidation / monitor (Jul 9 high)
    pnl = _pct(cur, t1)                                     # realized P&L on the deployed 50%
    if cur < INVAL:
        stt, sc = "INVALIDATED", "red"
    elif cur <= ZHI:
        stt, sc = "TRANCHE 2 — DEPLOY (retest)", "green"
    else:
        stt, sc = "50% IN · TRANCHE 2 PENDING", "green"
    return dict(
        id="meta", code="AQI-RN-2026-0710", pdf="META_Signal_Analysis.pdf", href=None,
        title="META — Capitulation Reversal", sub="Trade the signal — 50% on at the close, 50% reserved for the retest",
        cls="Single · Capitulation reversal (scaled in)", dir="LONG META", dcolor="#1877F2",
        trig=trig, entry=t1, entry_lbl=f"${t1:,.2f}",
        entry_note=f"tranche 1 (50%) at the Jul 9 signal close · tranche 2 (50%) reserved for a ${ZLO:.0f}–${ZHI:.0f} retest",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl,
        pnl_label="P&amp;L · 50% in", pnl_sub=f"on tranche 1 (${t1:,.0f}); the other 50% is reserved for the retest",
        sess=sess, status=stt, scolor=sc,
        horizon="The signature is delay then drift · optimize for +21d / +63d realization · watch for a lower high over 3–6 weeks",
        sizing="Strict / scaled — 50% at the signal close, 50% reserved; this magnitude earns disciplined sizing, not unblinking conviction",
        rows=[
            ("Tranche 1 (50%)", f"${t1:,.2f} · on now", "entered at the Jul 9 signal close — trade the signal, don't chase the bounce"),
            ("Tranche 2 (50%)", f"${ZLO:.0f}–${ZHI:.0f} retest", "deploy the second half on a retest over 1–2 weeks (analogs retest within 8–12% of the low)"),
            ("Hard invalidation", f"close &lt; ${INVAL:.2f}", "a decisive close below removes the capitulation thesis; caps the reserved tranche"),
            ("Monitor zone", f"${MON:,.2f} (Jul 9 high)", "the failure mode is a rally into a LOWER high over 3–6 weeks, then drawdown — reduce risk there"),
        ],
        edge=[("T+5", "flat · 38%", "chop — don't chase"), ("+21d", "+10.1% · 86%", "edge realization"),
              ("+63d", "+18.9% · 71%", "delay then drift"), ("cohort", "n=7", "since 2023")],
        edge_note="N=7 high-magnitude capitulation analogs since 2023 — intraday range ≥4.5% of the prior close, a down open, then a strong reversal close (Jul 9: 9.3% range, close in the top quartile off a 6-day low). The signature is <b>delay then drift</b>: a chop zone through T+5, then edge realization at +21d (86% win / +10.1% mean) and +63d (71% / +18.9%).",
        caveat="N=7 is a cohort, not a distribution — every analog sits in a distinct macro narrative (Jan-2023 recovery, DeepSeek shock, April-2025 tariffs), so the operative question is whether the current macro rhymes. The Apr-7 &amp; Apr-9 2025 events overlap forward windows (double-count one regime). Symmetric discipline: had Jul 9 closed weak, this same magnitude would read as breakdown confirmation. See the <a href='reports/META_Signal_Analysis.pdf'>full study</a>.",
        prog=None,
    )

def build_brkb():
    s = CL["BRK-B"].dropna()
    trig = "2026-07-06"                       # the bearish outside-reversal week
    SIG, LOW, HARD = 491.63, 490.95, 477.0    # reversal-week close / low / hard-invalidation (~-3%)
    cur = float(s.iloc[-1]); sess = _sessions_since(s.index, trig)
    pnl = _pct(cur, SIG)
    T1, T2, T3 = SIG * 1.025, SIG * 1.041, SIG * 1.05     # drift targets: w4 / w5-peak / stretch (strict-def, 2023+ wtd)
    if cur < HARD:
        stt, sc = "INVALIDATED", "red"
    elif cur < LOW:
        stt, sc = "BELOW REVERSAL LOW — WATCH", "amber"
    elif cur >= T2:
        stt, sc = "DRIFT TARGET REACHED", "green"
    else:
        stt, sc = "SCALING IN", "green"
    prog = max(0.0, min(1.0, (cur - SIG) / (T2 - SIG))) if T2 > SIG else 0.0
    trows = [(lbl, f"{lv:,.2f}", pc, cur >= lv) for lbl, lv, pc in
             [("Target 1 · week 4", T1, "+2.5%"), ("Target 2 · week 5 (peak)", T2, "+4.1%"),
              ("Target 3 · stretch", T3, "+5.0%")]]
    return dict(
        id="brkb", code="Bearish Outside Reversal (weekly)", pdf=None, href=None,
        title="BRK.B — Bearish Outside-Reversal Dip-Buy", sub="The scary weekly bar gets bought — delay then drift; slow-scale in, don't chase week 1",
        cls="Single · Weekly reversal (slow scale-in)", dir="LONG BRK-B · slow scale", dcolor="#1B7A43",
        trig=trig, entry=SIG, entry_lbl=f"${SIG:,.2f}",
        entry_note="reversal-week close · slow-scale 4× over 1–2 weeks; add into week-1 weakness, don't chase the bar",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl,
        pnl_label="vs signal", pnl_sub="reversal-week close; position still scaling in",
        sess=sess, status=stt, scolor=sc,
        horizon="Delay then drift — the edge realizes weeks 4–8, not week 1; scale in slowly",
        sizing="Full position built over 1–2 weeks via a slow 4-tranche scale (25% × 4) — patience on entry",
        rows=[
            ("Slow scale-in", "25% × 4 over 1–2 wks", "quarter at the reversal close, add into week-1 weakness — the 2023+ regime's first week is a coin-flip (61% win), so don't chase"),
            ("Structural line", f"reversal-week low ${LOW:,.2f}", "defend it; if it breaks intraweek, pause adding"),
            ("Hard invalidation", f"weekly close &lt; ${HARD:,.0f} (-3%)", "below the normal week-1 dip = thesis broken, cut the position"),
            ("Horizon", "4–8 weeks (delayed drift)", "the edge realizes weeks 4–8; week 1 is noise — the slow scale keeps size small until the low proves itself"),
        ],
        targets=trows,
        edge=[("w+1", "+0.7% · 61%", "chop — don't chase"), ("w+4", "+2.5% · 81%", ""),
              ("w+5", "+4.1% · 87%", "peak conviction"), ("w+8", "+3.1% · 77%", "drift")],
        edge_note="22 true bearish outside-reversal weeks since 2010 (higher high + lower low that <b>CLOSES BELOW the prior week's low</b>), STORM-weighted 3× toward the 2023+ regime (the primary weighting). Contrarian-bullish: week 1 is a coin-flip (~61% win, flat), then the drift builds to +4.1% / 87% win by week 5 and holds through week 8. This 'bearish' bar has been <b>bought</b> in BRK.B, not a top.",
        caveat="A direction-of-tape signal on a structurally strong compounder; the one clear modern-regime failure (Sep 2023) ran ~-8%, which the hard invalidation caps — and the slow scale keeps size small until the reversal low proves itself. n=5 in the 2023+ primary cohort — a cohort, not a distribution. Not investment advice.",
        prog=prog,
    )

def build_rvx_iwm():
    THRESH, TRIGGER = 20.0, 11
    s = CL["IWM"].dropna(); cur = float(s.iloc[-1])
    rvx = _rvx_series()
    if rvx is None or not len(rvx):
        return None
    rvx_last = float(rvx.iloc[-1])
    streak = 0
    for v in (rvx < THRESH).iloc[::-1]:
        if bool(v): streak += 1
        else: break
    to_go = max(0, TRIGGER - streak)
    triggered = streak >= TRIGGER
    if triggered:
        trig_date = rvx.index[-(streak - (TRIGGER - 1))]           # the 11th day of the streak
        entry = float(s.asof(trig_date)) if pd.notna(s.asof(trig_date)) else cur
        pnl = _pct(cur, entry)
        pnl_label, pnl_sub = "P&amp;L", f"since the day-{TRIGGER} trigger ({trig_date.date()})"
        entry_lbl = f"${entry:,.2f}"
        entry_note = f"long IWM · entered on the day-{TRIGGER} trigger ({trig_date.date()})"
    else:
        # not yet triggered — arming; show IWM drift since the streak began
        if streak >= 1:
            sstart = rvx.index[-streak]
            base = s.asof(sstart)
            pnl = _pct(cur, float(base)) if pd.notna(base) else 0.0
        else:
            pnl = 0.0
        entry = cur; entry_lbl = f"~${cur:,.2f}"
        entry_note = f"long IWM once RVX has closed &lt; {int(THRESH)} for {TRIGGER} sessions — arming, day {streak} of {TRIGGER}"
        pnl_label, pnl_sub = "IWM since streak", f"day {streak} of {TRIGGER} · {to_go} session{'s' if to_go != 1 else ''} to trigger"
    if streak == 0:
        stt, sc = "STANDBY · RVX ≥ 20", "amber"
    elif streak < TRIGGER:
        stt, sc = f"ARMING · DAY {streak} OF {TRIGGER}", "amber"
    elif streak <= 15:
        stt, sc = "TRIGGERED · LONG IWM", "green"
    else:
        stt, sc = "ENTRENCHED · RIDE & TRAIL", "green"
    return dict(
        id="rvxiwm", code="RVX Duration Edge", pdf=None, href="rvx_duration.html",
        title="IWM — RVX Duration (low-vol regime)", sub="Long IWM once RVX holds < 20 for 11 sessions — a durable low-vol backdrop, not a 92%-win lock",
        cls="Single · Vol-regime duration (auto-trigger)", dir="LONG IWM · on RVX day-11", dcolor="#1B5E4A",
        trig=str((rvx.index[-streak] if streak >= 1 else rvx.index[-1]).date()),
        entry=entry, entry_lbl=entry_lbl, entry_note=entry_note,
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, pnl_label=pnl_label, pnl_sub=pnl_sub,
        sess=streak, status=stt, scolor=sc,
        horizon=f"RVX {rvx_last:.2f} · hold for the regime (~19-day avg streak) · pivot to trailing past day 16",
        sizing="Regime long — sized as a low-vol backdrop tilt, not a high-win timing entry",
        rows=[
            ("Trigger", f"RVX &lt; {int(THRESH)} for {TRIGGER} sessions", (f"TRIGGERED — day {streak}" if triggered else f"arming — day {streak}, {to_go} to go")),
            ("Hold / horizon", "regime length (~19d avg)", "ride the low-vol backdrop; pivot to trailing stops past day 16"),
            ("Invalidation", f"RVX daily close ≥ {int(THRESH)}", "the streak breaks and the regime ends — exit / reset to standby"),
        ],
        edge=[("Regime", f"RVX {rvx_last:.2f}", "low-vol backdrop"), ("Over-streak", "+2.95%", "avg IWM in the regime"),
              ("Avg streak", "~19d", "hold horizon"), ("Fwd-10d", "~50%", "muted — regime, not timing")],
        edge_note="Once RVX has closed below 20 for 11 sessions, the low-vol regime has proven durable — historically a bullish backdrop for small caps (77 sub-20 streaks since 2009, avg ~19 days, +2.95% mean IWM over the regime). This is a <b>duration/regime</b> long, entered automatically at the day-11 threshold.",
        caveat="The research's headline '&gt;92% at days 11-15' is a <b>survivorship-conditioned over-the-streak</b> figure (streaks that lasted that long were up over the span); the clean forward-10-day edge from day 11 is far more muted (~50%). Treat day 11 as <b>regime confirmation</b> — a durable low-vol, bullish-small-cap backdrop worth a multi-week hold — not a 92%-win timing lock. See the <a href='rvx_duration.html'>RVX Duration study</a>.",
        prog=None,
    )

def build_eem():
    if "EEM" not in CL.columns:
        return None
    s = CL["EEM"].dropna()
    ma65 = s.rolling(65).mean()
    cur = float(s.iloc[-1]); ma_cur = float(ma65.iloc[-1])
    BREAK = "2026-07-13"; BREAK_REF = 64.67           # study break close (BATS); live series drives marks
    bts = pd.Timestamp(BREAK)
    sess = _sessions_since(s.index, BREAK)
    entry = _at(s, BREAK)                              # live break-day close (retained core reference)
    dist_ma = _pct(cur, ma_cur)
    ma_falling = ma_cur < float(ma65.iloc[-16]) if len(ma65) > 16 else False
    pnl = _pct(cur, entry)                             # retained core long

    # above/below-MA run structure
    ab = (s > ma65).astype(bool)
    consec_above = 0
    for v in ab.iloc[::-1]:
        if v: consec_above += 1
        else: break
    consec_below = 0
    for v in ab.iloc[::-1]:
        if not v: consec_below += 1
        else: break
    # failed-reclaim (2018 fingerprint): a post-break recovery above the MA that
    # rolled back below within ~15 sessions — a completed above-run of length <15
    post = s[s.index >= bts]
    abp = (post > ma65.reindex(post.index)).astype(bool).tolist()
    failed_reclaim = False; run = 0
    for v in abp:
        if v: run += 1
        elif 0 < run < 15: failed_reclaim = True; run = 0
        else: run = 0
    reclaimed_ever = any(abp[1:]) if len(abp) > 1 else False

    if asof < bts:                                     # data not through the break yet
        stt, sc = "AWAITING BREAK PRINT · Jul 13", "amber"
        entry = BREAK_REF; pnl = _pct(cur, entry)
        state_desc = "awaiting the July 13 close to confirm the break"
    elif failed_reclaim:
        stt, sc = "⚠ FAILED RECLAIM · KILL SWITCH", "red"
        state_desc = "a reclaim rolled back below within ~15 sessions — the 2018 fingerprint; cut core to minimum, extend the put spreads"
    elif consec_above >= 15:
        stt, sc = "SHAKEOUT CONFIRMED · DE-RISK HEDGE", "green"
        state_desc = f"reclaimed and held {consec_above} sessions above — history reclassifies this as a shakeout; roll/close the hedge"
    elif consec_above >= 1:
        stt, sc = f"RECLAIM TEST · HELD {consec_above}/15", "green"
        state_desc = f"back above the MA — holding {consec_above} of the 15 sessions that confirm a shakeout"
    elif consec_below >= 5:
        stt, sc = f"TRANCHE 1 ZONE · {consec_below} CLOSES BELOW", "green"
        state_desc = f"{consec_below} consecutive closes below — the k=5 add zone (best entry in the panel), absent a failed reclaim"
    else:
        stt, sc = f"SHAKEOUT WATCH · BELOW MA (day {sess})", "amber"
        state_desc = f"{consec_below} consecutive close{'s' if consec_below != 1 else ''} below the MA — hedge on, don't add day one; wait for the reclaim test"

    return dict(
        id="eem", code="AQI-ES-2026-001", pdf="AQI-EEM-65dMA-Break-Study.pdf", href=None,
        title="EEM — 65-Day MA Break (Trigger or Shakeout?)", sub="A hard break of the crowded EM long — hedge and wait for the reclaim test, don't liquidate or add day one",
        cls="Single · 65d-MA break (collared long + reclaim test)", dir="LONG EEM · collared", dcolor="#0E7C7B",
        trig=BREAK, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note="break-day close (Jul 13) · retain 50–75% of thematic gross, collar with the Sep 62/55 put spread + short 67 call",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl,
        pnl_label="EEM since break", pnl_sub=f"retained core long vs the ${entry:,.2f} break close · {sess} sessions",
        sess=sess, status=stt, scolor=sc,
        horizon="Reclaim test over ~10–15 sessions · the 3 prior hard breaks troughed day 39–40 · Sep expiry (~47 sessions) covers the full damage window",
        sizing="Management overlay on a retained core — 50–75% gross held; quarter-Kelly on any add (the conditional edge rests on n=3). Don't add day one; scale at the k=5 close only absent a failed reclaim.",
        rows=[
            ("65-day MA · reclaim level", f"${ma_cur:,.2f}", f"EEM {dist_ma:+.1f}% vs the 65d ({'falling' if ma_falling else 'rising'}) · {state_desc}"),
            ("Collar structure", "Sep 62/55 put spread + short 67 call", "retain 50–75% gross; net premium ≈ 0 · the 62/55 covers −4% to −15% from the break; the short 67 sits above the falling MA, tested only if the reclaim succeeds"),
            ("Add · tranche 1 (k=5)", "5th consecutive close below", "the best entry in the escalation panel (+4.9% / 65% at 63d) — or via a Sep 60–61 cash-secured put assignment, whichever comes first; conditional on no failed reclaim"),
            ("Add · tranche 2", "reclaim holds 5+ sessions", "confirm the shakeout before deploying the second half"),
            ("Kill switch / de-risk", "failed reclaim &lt; ~15d", "a recovery above the MA that rolls back below = the 2018 fingerprint (cut core, extend puts); conversely, 15 sessions held above ⇒ de-risk the hedge"),
        ],
        edge=[("Base rate 63d", "+6.0%", "86% · ≥40-run first break"), ("Hard/deep break", "−4.3%", "25% · n≈3, the bad cohort"),
              ("k=5 add", "+4.9%", "65% · best entry in panel"), ("Verdict", "WAIT", "reclaim test, then buy")],
        edge_note="<b>Two base rates collide.</b> Unconditionally, a first break of the 65-day after a ≥40-session run above has been a <b>shakeout</b> — +6.0% median / 86% positive at 63 days (15 priors since 2016). But conditioned on <i>how</i> it broke, today is a <b>hard</b> break (−3.33%, tied for the most violent in the sample) <b>and</b> a deep one (1.68% below the MA): the 3 prior hard breaks (2018 Volmageddon, 2018 trade war, 2020 COVID) all preceded intermediate drawdowns (−4.3% median / 25% at 63d). Test 2 showed the count of closes below is <b>not</b> the trigger (no escalation) — the discriminator was the <b>failed reclaim</b>. So: hedge rather than liquidate, don't add day one, and scale at the k=5 close only if no failed-reclaim signature forms.",
        caveat="The hard-break cohort is n=3 — anecdote-adjacent, and each prior (Volmageddon, the 2018 trade war, COVID) was an exogenous macro shock that expressed through this pattern rather than being caused by it. In-sample, single-instrument, with the 65-day parameter selected off the current tape (a forward-looking bias the study can't fully purge). This is a <b>management overlay on a retained core long</b>, not a fresh directional bet — the study argues against flipping outright short even on confirmation (Jan 2020 finished +2.3% at 126d). See the full <a href='reports/AQI-EEM-65dMA-Break-Study.pdf'>event study</a>.",
        prog=None,
    )

def build_macrodiv():
    if "IWV" not in CL.columns:
        return None
    iwv = CL["IWV"].dropna()
    trig = "2026-07-13"
    entry_iwv = _at(iwv, trig); cur_iwv = float(iwv.iloc[-1])
    sess = _sessions_since(iwv.index, trig)
    pnl = _pct(entry_iwv, cur_iwv)                    # SHORT-IWV convergence leg: gain when IWV falls
    # structure levels (from the blueprint)
    PUT_L, PUT_S, CALL_S, MANAGE, STOP_2Y = 415.0, 395.0, 445.0, 440.0, 4.50
    # 2-year Treasury yield (Treasury.gov)
    y = _ust2y_series()
    if y is not None and len(y):
        cur_2y = float(y.iloc[-1]); y2_date = y.index[-1]
        entry_2y = float(y.asof(pd.Timestamp(trig))) if pd.notna(y.asof(pd.Timestamp(trig))) else cur_2y
        wk = y.resample("W-FRI").last().dropna()
        wk_2y = float(wk.iloc[-1]) if len(wk) else cur_2y
        mar_win = y.loc["2026-03-01":"2026-03-09"]        # the study's "first week of March" cyclical low
        mar_2y = float(mar_win.min()) if len(mar_win) else 3.556
        y2_str = f"{cur_2y:.2f}%"; d2y = (cur_2y - mar_2y) * 100.0
    else:
        cur_2y = entry_2y = wk_2y = 4.27; mar_2y = 3.556; d2y = 71.3; y2_str = "~4.27% (cached)"
    mar_iwv_win = iwv.loc["2026-03-01":"2026-03-09"]       # IWV cyclical low 380.76 (Mar 6) — matches the study
    mar_iwv = float(mar_iwv_win.min()) if len(mar_iwv_win) else 380.76
    d_iwv = _pct(cur_iwv, mar_iwv)

    if y is None:
        stt, sc = "ACTIVE · yield feed pending", "amber"
    elif wk_2y >= STOP_2Y:
        stt, sc = "STOPPED · MACRO INVALIDATION", "red"
    elif cur_iwv >= MANAGE:
        stt, sc = "MANAGE · BUY BACK 445 CALL", "amber"
    elif cur_iwv <= PUT_L:
        stt, sc = "WORKING · IN THE PUT ZONE", "green"
    elif cur_iwv > entry_iwv and cur_2y > entry_2y:
        stt, sc = "DIVERGENCE WIDENING · WATCH", "amber"
    else:
        stt, sc = "ACTIVE · AWAITING CONVERGENCE", "green"

    return dict(
        id="macrodiv", code="Macro Divergence — back-tested", pdf="Macro-Divergence-Study.pdf", href="macro_divergence.html",
        title="2Y Yield / Russell 3000 — Macro Divergence", sub="The rate–equity correlation fractured; a market-neutral bet the rubber band snaps back",
        cls="Two-leg · Macro relative-value (options, market-neutral)", dir="SHORT IWV / LONG SHY · convergence", dcolor="#5B4B8A",
        trig=trig, entry=entry_iwv, entry_lbl=f"${entry_iwv:,.2f}",
        entry_note="IWV at the Jul 13 study close · Leg 1 bear put spread (Sep 415/395) financed by a short 445 call; Leg 2 long SHY 82.50/84.00 call spread",
        cur=cur_iwv, cur_lbl=f"${cur_iwv:,.2f}", pnl=pnl,
        pnl_label="Convergence · IWV↓", pnl_sub=f"short-IWV leg vs the ${entry_iwv:,.2f} entry · {sess} sessions (option marks not tracked)",
        sess=sess, status=stt, scolor=sc,
        horizon="60–90 day window · exit both legs at 65% of max aggregate value · relative-value, not short beta",
        sizing="Thesis expression, not a sample-backed edge — modest & defined-risk. The 4.50% weekly-close 2Y stop is the hard invalidation.",
        rows=[
            ("Leg 1 · Bearish IWV", "Sep 415/395 put spread · short 445 call", f"financed bear put spread on multiple contraction; net premium ≈ 0 · IWV ${cur_iwv:,.2f} · the $415 long put is {_pct(cur_iwv, PUT_L):.1f}% OTM (IWV must fall to it to start working)"),
            ("Leg 2 · Bullish SHY", "SHY 82.50/84.00 call spread", "long bond prices as the 2-year unwinds toward its 3-yr downtrend; low debit"),
            ("Structural macro stop", "2Y weekly close &gt; 4.50%", f"live 2Y {y2_str} (wk {wk_2y:.2f}%) · a weekly close above 4.50% invalidates the unwind — close the structure"),
            ("Upside call mgmt", f"IWV &gt; ${MANAGE:.0f}", f"buy back the short $445 call to cap tail risk · IWV is {_pct(cur_iwv, MANAGE):+.1f}% vs $440"),
            ("Profit target", "65% of max aggregate value", "exit both legs simultaneously within the 60–90 day window"),
        ],
        edge=[("Corr ρ · 3yr", "−0.76", "now fractured"), ("2Y since Mar", f"{d2y:+.0f} bps", "tightening shock"),
              ("IWV since Mar", f"{d_iwv:+.1f}%", "defied the drain"), ("Thesis", "converge", "yield↓ and/or equity↓")],
        edge_note="This is a <b>structural mean-reversion thesis, not a sample-backed event edge</b>. Over Jul-2023→Jul-2026 the 2-year yield and IWV ran a −0.76 correlation; since the March-2026 cyclical low the two decoupled — 2Y +71 bps (a tightening shock) while IWV +12% (treating the surge as pure growth confirmation). The trade bets the rubber band snaps back — yields unwind and/or equities give back multiple — expressed market-neutral (a bear put spread financed by a short call, plus a long-SHY call spread) so it isn't merely short beta.",
        caveat="Honesty check: the source's −0.76 is a <b>levels</b> correlation (a trend artifact — the daily-change correlation is only ~+0.10), and correlation is not cointegration. Our <a href='macro_divergence.html'>back-test of 20 prior decouplings</a> tempers the thesis: the divergence Z <b>does</b> mean-revert (~78% narrow by 63d), but it reverts through <b>equity underperformance</b> (IWV lagged its baseline by ~5 pts at 63d), <b>not</b> the yield-normalization the blueprint's Leg 2 leans on — the 2-year barely moved. So the edge is in the bearish-IWV leg, the long-SHY leg is weakly supported, and the 4.50% weekly-close 2Y stop is the right rail. See the <a href='macro_divergence.html'>back-tested study</a> &amp; the <a href='reports/Macro-Divergence-Study.pdf'>source blueprint</a>.",
        prog=None,
    )

def build_pltr():
    if "PLTR" not in CL.columns:
        return None
    s = CL["PLTR"].dropna(); lo = LO["PLTR"].reindex(s.index)
    N = len(s); cv = s.values; cur = float(cv[-1])
    prevC = s.shift(1)
    dd200 = (s / s.rolling(200).max() - 1)
    bull = (lo <= prevC * 0.98) & (s >= prevC * 1.02)     # -2 intraday / +2 close reversal
    cond = ((dd200 <= -0.30) & bull).fillna(False).values
    idx = [i for i in range(N) if cond[i]]
    if not idx:
        return None
    li = idx[-1]
    trig = s.index[li].strftime("%Y-%m-%d")
    entry = float(cv[li]); sess = _sessions_since(s.index, trig)
    pnl = _pct(cur, entry)                                  # long
    sig_low = float(lo.iloc[li]) if pd.notna(lo.iloc[li]) else entry * 0.98
    ma200 = float(s.rolling(200).mean().iloc[-1]); cur_dd = float(dd200.iloc[-1])
    reclaimed = cur > ma200
    if "pltr" in RETIRED:
        stt, sc = "RETIRED — booked to Library", "red"
    elif cur < sig_low:
        stt, sc = "STOPPED — turn failed", "red"
    elif reclaimed:
        stt, sc = "RECLAIMED 200d — PRESS", "green"
    elif sess >= 63:
        stt, sc = "MATURED — trail / manage", "amber"
    elif sess <= 5:
        stt, sc = f"ACTIVE · the pop (s{sess})", "green"
    else:
        stt, sc = f"ACTIVE · hold the turn (s{sess})", "green"
    return dict(
        id="pltr", code="PLTR Washout — back-tested", href="pltr_washout.html", pdf=None,
        title="PLTR — Washout-Reversal (buy the turn)", sub="A −2/+2 reversal >30% below the 200d high — weighted to the modern construct, hold the turn, don't rent",
        cls="Single · Deep-drawdown reversal (regime-weighted)", dir="LONG PLTR", dcolor="#2D1B54",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=f"−2/+2 reversal at {cur_dd * 100:+.0f}% below the 200d high — a moderate drawdown matching the 2023/2025 modern turns",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, sess=sess, status=stt, scolor=sc,
        horizon="Hold the turn — current-construct-weighted (23+ ×6, 26 ×9), the edge builds through 42–63 sessions (not a 21-day rent)",
        sizing="Moderate conviction — regime-weighted to the modern PLTR construct; the up-weighted turn cohort is n=3, so size it as a regime bet",
        rows=[
            ("Entry", "the 3–5d pop", "+1.8% median / 60% green, tight risk — the reliable get-in; don't sell it at three weeks"),
            ("Stop", f"close &lt; reversal low ${sig_low:,.2f}", "the turn failed — revert to the bear read"),
            ("Hold / target", "21–63 sessions", "weighted edge builds: +21d +5.9% / 71%, +42d +10.2%, +63d +1.7%m / +17%avg — trail, don't time-stop"),
            ("Press on strength", f"reclaim 200d ${ma200:,.2f}", "puts the +80–99% 2023/2025 tail in play — add there"),
        ],
        edge=[("+5d", "+1.8% · 60%", "the pop"), ("+21d", "+5.9% · 71%", "wtd swing"),
              ("+42d", "+10.2%", "wtd — builds"), ("+63d", "+1.7%m/+17%avg", "wtd · 23+ heavy")],
        shares=75, port_pct=8.0,
        edge_note="20 occurrences since PLTR's 2020 IPO, <b>regime-weighted to the current construct</b> (pre-23 ×2, 23–25 ×6, 26 ×9). The weighting flips the intermediate horizon from a fade to a hold: +21d +5.9% / 71% win, +42d +10.2%, +63d +1.7% median / +17% average — because the modern, profitable, S&amp;P-500 PLTR turned every one of these (all at today's ~−35% moderate drawdown) into a winner, two into +80–99% moonshots.",
        caveat="A weighting is a <b>view, not new data</b>. Unweighted, this fades hard (+63d −9.8%, 39% green) — the ~15 dead-cat events were PLTR's 2021–22 −80% bear. The reweight expresses that the current construct rhymes with 2023+, but the up-weighted modern cohort is only <b>n=3</b> and its average is tail-carried; if PLTR is entering a real downtrend it reverts to the bear read, which is why the reversal-day low is the hard stop. See the <a href='pltr_washout.html'>back-tested study</a> for the weighted vs unweighted paths.",
        prog=None,
    )

def build_xli_spy():
    if "XLI" not in CL.columns or "SPY" not in CL.columns:
        return None
    r = (CL["XLI"] / CL["SPY"]).dropna()
    trig = "2026-07-14"
    entry = 0.240014                                   # doc trigger level (authoritative)
    cur = float(r.iloc[-1]); sess = _sessions_since(r.index, trig)
    pnl = _pct(entry, cur)                              # SHORT the ratio: gain when it falls
    ma65 = float(r.rolling(65).mean().iloc[-1])
    EMA21, STOP = 0.2406, round(entry * 1.0094, 5)     # 21-EMA / July-14 outside-bar high (+0.94%)
    T1, T2a, T2b = round(entry * 0.988, 5), round(entry * 0.98, 5), round(entry * 0.975, 5)
    tranche2 = cur < ma65                               # daily close below the 65-MA = regime confirm
    if cur > STOP:
        stt, sc = "STOPPED / INVALIDATED", "red"
    elif cur <= T2a:
        stt, sc = "TARGET 2 ZONE — BOOK", "green"
    elif cur <= T1:
        stt, sc = "TARGET 1 — TAKE HALF", "green"
    elif tranche2:
        stt, sc = "TRANCHE 2 — FULL · time-stop off", "green"
    elif sess >= 21:
        stt, sc = "FLAT MANDATE — SESSION 21", "amber"
    elif sess >= 15:
        stt, sc = "REASSESS — SESSION 15", "amber"
    else:
        stt, sc = f"TRANCHE 1 — HALF (s{sess})", "green"
    prog = max(0.0, min(1.0, (entry - cur) / (entry - T1))) if entry > T1 else 0.0
    trows = [(lbl, f"{lv:.5f}", f"{_pct(lv, cur):+.1f}%", cur <= lv) for lbl, lv in
             [(f"65-MA break → tranche 2", ma65), ("Target 1 · take half (~day 10)", T1),
              ("Target 2a", T2a), ("Target 2b · stretch", T2b)]]
    return dict(
        id="xlispy", code="AQI-ES-2026-002", pdf="AQI-ES-2026-002_Short-XLI-SPY.pdf", href=None,
        title="XLI / SPY — Short the Ratio (clustered reversal)", sub="Second bearish outside reversal within 10 sessions — a rare cluster; a time-boxed tactical short",
        cls="Ratio spread · Clustered reversal (tranched, $-neutral)", dir="SHORT XLI / LONG SPY", dcolor="#B22222",
        trig=trig, entry=entry, entry_lbl=f"{entry:.5f}",
        entry_note="XLI/SPY at the Jul-14 trigger · tranche 1 (0.5×) short at market, dollar-neutral · quarter-Kelly",
        cur=cur, cur_lbl=f"{cur:.5f}", pnl=pnl, pnl_label="P&amp;L · short ratio",
        pnl_sub=f"short XLI / long SPY ($-neutral) · {'tranche 2 on' if tranche2 else 'tranche 1 (0.5×)'}",
        sess=sess, status=stt, scolor=sc,
        horizon="Tactical 2–3 weeks — the edge window is T+1→T+15; mandatory flat by session 21 unless the 65-MA break confirms (then the time-stop comes off)",
        sizing="Quarter-Kelly, tranched 0.5× now / 0.5× on the 65-MA break (1.0× max) — cluster Kelly 0.59 vs ~0 full-sample; the divergence IS the sizing instruction",
        rows=[
            ("Tranche 1 (0.5×)", "short at market · 21-EMA 0.2406", "half unit now, $-neutral, against the Jul-14 outside-bar high — entered at the trigger"),
            ("Tranche 2 (0.5×)", f"daily close &lt; 65-MA {ma65:.5f}", "regime confirmation → add to 1.0× max; the time-stop comes off"),
            ("Stop / invalidation", f"close &gt; {STOP:.5f} (+0.94%)", "a close above the Jul-14 outside-bar high structurally &amp; statistically negates the reversal"),
            ("Time stop", "reassess s15 · flat by s21", "the edge is T+1→T+15; past day 21 the weighted composite turns against you — unless the 65-MA break has confirmed"),
        ],
        targets=trows,
        edge=[("Wtd hit", "80%", "cluster · n=5"), ("Cluster Kelly", "0.59", "vs ~0 full-sample"),
              ("Expectancy", "+0.75%", "per unit, blended"), ("Edge window", "T+1→15", "flat by T+21")],
        edge_note="The single-bar bearish outside reversal (open in the top-20%, close pinned to the low, engulfing the prior bar) has fired 39 times since 2020 with <b>soggy medians that recover by day 43</b> — barely tradeable (unconditioned horizon Kelly −0.06). But the <b>CLUSTERED</b> condition — a 2nd trigger within 10 sessions (Jul 9 then Jul 14) — has occurred only <b>5 times</b> and is a different animal: <b>80% weighted hit rate, cluster Kelly 0.59, ~+0.75% blended expectancy</b>. The entire edge lives in the cluster + the first ~15 sessions.",
        caveat="n=5 cluster events, recency-weighted (Oct-2025 = 7×) — the modern regime is less forgiving than the 2023 vintage (weighted day-43 mean +0.26% vs +0.84% unweighted). The edge is <b>time-boxed</b>: profitable T+1→T+15, turns against you past day 21 (mandatory flat). One 2023 analog (Mar-31, the SVB regime break) ran −4.56% and carries the right tail; the others mean-reverted. A tactical 2–3-week short, not a trend trade. See the full <a href='reports/AQI-ES-2026-002_Short-XLI-SPY.pdf'>blueprint</a>.",
        prog=prog,
    )

def build_mtum():
    if "MTUM" not in CL.columns:
        return None
    s = CL["MTUM"].dropna()
    trig = "2026-07-16"                                # the loud break: −3.3% session, closed 1.4% below the 65d
    entry = _at(s, trig); cur = float(s.iloc[-1])
    sess = _sessions_since(s.index, trig)
    pnl = _pct(cur, entry)                              # long
    ma65 = s.rolling(65).mean()
    ma_now = float(ma65.iloc[-1])
    ma_prior = float(ma65.iloc[-22]) if len(ma65) > 22 else ma_now
    rising = ma_now > ma_prior                          # the ex-ante discriminator (slope vs 21 sessions ago)
    slope_pace = _pct(ma_now, ma_prior)
    above = cur > ma_now; dist_ma = _pct(cur, ma_now)
    if not rising:
        stt, sc = "REGIME DEGRADED — 65d ROLLING OVER", "amber"
    elif sess >= 63:
        stt, sc = "MATURED — QUARTER COMPLETE", "amber"
    elif above:
        stt, sc = "RECLAIMED 65d — ON PLAN", "green"
    elif sess < 10:
        stt, sc = f"CHOP WINDOW — EDGE FROM DAY 10 (s{sess})", "green"
    else:
        stt, sc = f"EDGE WINDOW · D10–63 (s{sess})", "green"
    return dict(
        id="mtum65", code="AQI-ES-2026-002 · MTUM", pdf="AQI-ES-2026-002_MTUM_65dMA_Break.pdf", href=None,
        title="MTUM — Breaking Below the Line, Loudly", sub="A ≥2.5% crack below a RISING 65-day average — the shakeout cell (82% at 63d), not the 2022 bleed",
        cls="Single · 65d-MA break (rising-MA regime)", dir="LONG MTUM", dcolor="#1B7A43",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note="the Jul-16 signal close (−3.3% session, 1.4% below a 65d rising at ~+9%/21s) — the first, shallow break of a healthy trend",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, sess=sess, status=stt, scolor=sc,
        horizon="The edge accrues from day 10 (next session is a coin flip with negative skew) and realizes over 10–63 sessions — a one-quarter hold",
        sizing="Standard tactical clip — an event-study long with honest stats (18 independent episodes; bootstrap p ≈ 0.12–0.17, favorable but not conventionally significant)",
        rows=[
            ("The conditioning", f"65d MA rising ({slope_pace:+.1f}%/21s)", "the ex-ante discriminator: rising-MA breaks resolved +10.6% median / 82% positive at 63d; falling-MA breaks were a 53% coin flip (2022 was actively harmful)"),
            ("Chop window", "sessions 0–10", "the next session is historically a coin flip with negative skew — don't judge the trade early; the edge starts at day 10"),
            ("65-day MA", f"${ma_now:,.2f}", f"MTUM {dist_ma:+.1f}% vs the average · a reclaim is on-plan behavior (the shakeout resolving)"),
            ("Regime invalidation", "65d MA turns falling", "degrades the signal to the coin-flip cell — the 2022 profile of repeat failures beneath a declining average; reassess the hold"),
        ],
        edge=[("+10d", "+1.8% · 69%", "edge onset"), ("+21d", "+3.5% · 59%", "builds"),
              ("+63d · rising", "+10.6% · 82%", "median, n=22"), ("+63d · falling", "+2.0% · 53%", "the trap cell")],
        edge_note="40 events since 2021 of MTUM closing below its 65-day SMA on a ≥2.5% down session. All-events forward returns beat baseline from day 5 out (+1.8%/69% at 10d, +7.6%/69% at 63d vs +3.7% baseline). The useful result: <b>depth below the average carries no information</b> (U-shaped, ρ≈0) — the <b>slope of the average</b> is the discriminator, and it is known at the trigger close. Today's print is the benign cell: a first, shallow (−1.4%) break beneath a rising average — the 2024/2026 shakeout profile (recent analogs: Feb-26 +21%, Mar-26 +32%/+37% at 63d).",
        caveat="Sample-size humility, straight from the study: the 40 events collapse to <b>18 independent episodes</b> under a 21-session exclusion window; block-bootstrap p-values are 0.12–0.17 (favorable, <b>not</b> conventionally significant); and the winning subset is concentrated in regimes (2021/2024/2025-26) where buying momentum weakness was broadly rewarded. The trigger is a <i>situation, not a signal</i> — the rising 65d resolves it, so the MA rolling over is the real invalidation. See the <a href='reports/AQI-ES-2026-002_MTUM_65dMA_Break.pdf'>full event study</a>.",
        prog=None,
    )

def build_mu():
    if "MU" not in CL.columns:
        return None
    s = CL["MU"].dropna()
    trig = "2026-07-17"
    entry = 897.80                                     # doc reference/reclaim close (authoritative)
    cur = float(s.iloc[-1]); sess = _sessions_since(s.index, trig)
    pnl = _pct(cur, entry)                             # long
    ma65 = float(s.rolling(65).mean().iloc[-1])
    HARD, ADD, MAGNET = 804.0, 950.0, 1254.0           # today's low / add-on-confirm / prior-high magnet
    T1, T2 = 983.0, 1088.0                             # +5d & +10d analog-path midpoints
    if cur < HARD:
        stt, sc = "STOPPED / INVALIDATED", "red"
    elif cur < ma65:
        stt, sc = "BELOW 65d — SOFT-STOP WATCH", "amber"
    elif cur >= MAGNET:
        stt, sc = "MAGNET $1254 — BOOK", "green"
    elif sess >= 21:
        stt, sc = "CLOCK — SCALE / TRAIL", "amber"
    elif cur > ADD:
        stt, sc = "ADD ZONE (>$950) — TRAIL", "green"
    else:
        stt, sc = f"ACTIVE · long the reclaim (s{sess})", "green"
    prog = max(0.0, min(1.0, (cur - entry) / (T1 - entry))) if T1 > entry else 0.0
    trows = [(lbl, f"${lv:,.0f}", f"{_pct(lv, cur):+.1f}%", cur >= lv) for lbl, lv in
             [("Add · close &gt; $950", ADD), ("Target 1 · +5d (940–1025)", T1),
              ("Target 2 · +10d (965–1210)", T2), ("Prior-high magnet", MAGNET)]]
    return dict(
        id="mu", code="AQI-RN-2026-0717", pdf="AQI-RN-2026-0717_MU_65d_Reclaim.pdf", href=None,
        title="MU — The Gap Below the 65-Day That Wasn't", sub="Gapped below a rising 65-day, flushed −5.8%, reclaimed +5.2% by the close — a defined-risk long at a violently-defended level",
        cls="Single · 65-day reclaim (tactical long)", dir="LONG MU", dcolor="#1B7A43",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note="the Jul-17 reclaim close · entries near/below the 65-day (~$835) improve the ratio · quarter-Kelly starter",
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, sess=sess, status=stt, scolor=sc,
        horizon="Tactical 5–21 sessions — a defined-risk reclaim long; analog targets $940–1,025 (5d) → the $1,254 prior-high magnet",
        sizing="Quarter-Kelly starter (N=3 haircut), add only on confirmation (close &gt; $950) — 9.1% daily ATR, so size a gap-through of the $804 stop as survivable",
        rows=[
            ("Reference / entry", "$897.80 (Jul-17 close)", "the reclaim close; entries near/below the reclaimed 65-day (~$835) improve the reward-to-risk"),
            ("Hard invalidation", "close &lt; $804.00 (−10.4%)", "today's intraday low — a close below it ends the thesis cleanly"),
            ("Soft stop", f"65-day MA ${ma65:,.0f}", "a closing violation of the reclaimed 65-day softly invalidates (the level that defines the HBM-era uptrend)"),
            ("Adds / trail", "on close &gt; $950", "per the tranche state machine; trail via the 21-day MA once +1 ATR in the money"),
        ],
        targets=trows,
        edge=[("Sep-2 analog", "+54% / 21d", "the 1 prior 65d-reclaim"), ("Study-2 cousins", "+21–53%", "n=2 · capitulation"),
              ("Uncond. 21d", "+17.6% / 74%", "MU's own drift"), ("Risk to stop", "−10.4%", "close &lt; $804")],
        edge_note="MU gapped 3.6% below a <b>rising</b> 65-day MA, flushed to −5.8% intraday, then closed +5.2% back above it — a gap-below-the-65-day that <b>reclaimed by the close</b>. The one prior instance in 15 months (Sep 2, 2025) ran +14% at 5d, +34% at 10d, <b>+54% at 21d</b>. Two capitulation cousins (−3%+ low / +3%+ close: Apr-7-25 +21%/21d, Mar-31-26 +53%/21d) rhyme. Today matches the reversal shape but <b>not</b> the new-50-day-low condition (the 50-day low sits far below at $605) — a pullback reclaim <i>within</i> an uptrend, the Sep-2 setup, not capitulation.",
        caveat="Honest read: <b>N=1</b> (the exact setup) <b>+ N=2</b> (the cousins) — anecdotal by construction, clears no significance bar. MU's <b>unconditional</b> 21-day drift is already +17.6% / 74% positive, so the analog's +54% is ~93rd percentile of normal paths, not a proven conditional edge — the claim is <b>directional consistency</b> (3-for-3 at +21d), not magnitude. The trade rests on <b>structure</b>: a defined-risk long at a level the market just violently defended, with an unusually close invalidation (close &lt; $804 = −10.4%). Fractional Kelly-Thorp → quarter-Kelly starter, add only on confirmation. The 9.1% daily ATR cuts both ways — the stop can gap through. See the <a href='reports/AQI-RN-2026-0717_MU_65d_Reclaim.pdf'>full note</a>.",
        prog=prog,
    )

def build_nem_gld():
    if "NEM" not in CL.columns or "GLD" not in CL.columns:
        return None
    r = (CL["NEM"] / CL["GLD"]).dropna()
    trig = "2026-07-17"                                 # week ended Fri Jul 17 — the BORW bar
    entry = 0.2435                                      # reversal-week low / close (doc trigger, authoritative)
    cur = float(r.iloc[-1]); sess = _sessions_since(r.index, trig)
    pnl = _pct(entry, cur)                              # SHORT the ratio: gain when it falls
    STOP = 0.2612                                       # reversal-week high — a weekly close above negates (+7.3%)
    T1, T2 = round(entry * 0.95, 4), round(entry * 0.92, 4)   # -5% / -8% mechanical take-profit zone
    ma65 = float(r.rolling(65).mean().iloc[-1])
    is_friday = r.index[-1].weekday() == 4          # invalidation & take-profits arm only on the weekly (Fri) close
    if cur > STOP and is_friday:
        stt, sc = "STOPPED / INVALIDATED (wkly close)", "red"
    elif cur > STOP:
        stt, sc = "ABOVE 0.2612 — WKLY-CLOSE WATCH", "amber"
    elif cur <= T2 and is_friday:
        stt, sc = "TARGET 2 (-8%) — BOOK (wkly close)", "green"
    elif cur <= T1 and is_friday:
        stt, sc = "TARGET 1 (-5%) — TAKE PROFIT (wkly close)", "green"
    elif cur <= T1:
        stt, sc = f"IN PROFIT — AWAIT FRI CLOSE (s{sess})", "green"
    elif sess >= 30:
        stt, sc = "TIME-STOP — 6 WEEKS, FLAT", "amber"
    elif sess >= 15:
        stt, sc = f"EDGE FADING — WEEK 3+ (s{sess})", "amber"
    else:
        stt, sc = f"ACTIVE · short the reversal · wkly-close basis (s{sess})", "green"
    prog = max(0.0, min(1.0, (entry - cur) / (entry - T1))) if entry > T1 else 0.0
    trows = [(lbl, f"{lv:.4f}", f"{_pct(lv, cur):+.1f}%", cur <= lv) for lbl, lv in
             [("Target 1 · take profit (-5%)", T1), ("Target 2 · book (-8%)", T2),
              ("65-MA (mean-reversion pull)", ma65)]]
    return dict(
        id="nemgld", code="AQI-RN-NEM-GLD", pdf="AQI_RN_NEM_GLD_BORW.pdf", href=None,
        title="NEM / GLD — The Miner Who Blinked", sub="A strict weekly bearish outside reversal at the top of a +37% run — a small, time-boxed exhaustion short",
        cls="Ratio spread · Bearish outside-reversal week ($-neutral)", dir="SHORT NEM / LONG GLD", dcolor="#B22222",
        trig=trig, entry=entry, entry_lbl=f"{entry:.4f}",
        entry_note="NEM/GLD at the Jul-17 reversal-week low · short the miner / long the metal, dollar-neutral · STORM weight ~1.0% NAV (lottery-ticket clip)",
        cur=cur, cur_lbl=f"{cur:.4f}", pnl=pnl, pnl_label="P&amp;L · short ratio",
        pnl_sub="short NEM / long GLD ($-neutral) · 1.0% NAV starter · <b>weekly-close basis</b> — the live mark is a daily proxy; only Friday's close arms the +7.3% invalidation and the −5/−8% take-profits",
        sess=sess, status=stt, scolor=sc,
        horizon="Time-boxed 4–6 weeks — the edge is concentrated in weeks 1–3; mandatory flat at the 6-week time-stop regardless of P&amp;L (flat at week 4 historically means the bullish fork is about to run)",
        sizing="STORM weight ~1.0% NAV — escore 0.45 (|6%| × n3/40 sample × 100% conviction); the n=3 sample factor floors it at the bottom of the quarter-Kelly range. A lottery-adjacent asymmetry bet, not a conviction trade",
        rows=[
            ("Reference / entry", "0.2435 (Jul-17 wk low)", "the reversal-week low, where the close pinned — short NEM / long GLD, dollar-neutral"),
            ("Hard invalidation", "weekly close &gt; 0.2612 (+7.3%)", "a weekly close back above the reversal-week high structurally &amp; statistically negates the signal — each trade's own data-derived trigger"),
            ("Take-profit zone", "-5% to -8% (0.2313 → 0.2240)", "mechanical scale-out where the 3 bearish analogs stalled; don't hold for more"),
            ("Time stop", "6 weeks (~s30)", "the edge lives in weeks 1–3; flat at week 4 historically precedes the bullish fork — exit on the clock regardless of P&amp;L"),
        ],
        targets=trows,
        edge=[("Analog subset", "3/3 bearish", "hot runs +22–44%"), ("Full sample", "bimodal", "n=7 · no signif."),
              ("Invalidation", "+7.3%", "wkly close &gt; 0.2612"), ("Edge window", "W+1→W+3", "6-wk time-stop")],
        edge_note="NEM/GLD printed a <b>strict weekly bearish outside reversal</b> (higher high 0.2612, lower low, close pinned to the low 0.2435) conditioned on a <b>+37.4% 65-week run</b> — buyer exhaustion at the top of a crowded miner-over-metal trade (TEF Layer 1). Seven independent precedents since 2004 split <b>bimodal</b>: the reversal fired off <b>hot</b> runs (May-2020 +38.7%, Jan-2026 +44.1%, Apr-2022 +21.6%) rolled over; off <b>cool</b> runs it kept trending. Today's +37.4% sits <b>bracketed by the two cleanest failures</b>, and the Jan-2026 analog is this same spread / same regime six months ago — recency tilts the read bearish.",
        caveat="Brutally honest small-n: <b>n=7</b>, block-bootstrap bands straddle zero, <b>no statistic survives significance testing</b>. The <i>full-sample</i> forward medians actually drift the ratio UP (+3.4% at W+6) — <b>against</b> the short; the bearish case rests entirely on the hot-run subset (n=3) plus recency-weighting. STORM scores it accordingly — escore 0.45, ~1.0% NAV — a <b>lottery-adjacent asymmetry bet</b>, sized as one. Week-1 is the soft spot (mean −0.9% for the ratio, i.e. weak early edge). See the <a href='reports/AQI_RN_NEM_GLD_BORW.pdf'>full note</a>.",
        prog=prog, port_pct=1.0,
    )

def build_cat():
    if "CAT" not in CL.columns:
        return None
    s = CL["CAT"].dropna()
    trig = "2026-07-15"                                 # study close date — sell stop armed from here
    SELLSTOP = 903.0                                    # doc trigger / 65-day MA at signal (~903) · the user's sell stop
    cur = float(s.iloc[-1])
    ma65 = float(s.rolling(65).mean().iloc[-1])
    post = s[s.index > pd.Timestamp(trig)]
    broke = post[post < SELLSTOP]                       # first close below the sell stop = the break (t0)
    armed = len(broke) == 0
    if armed:                                           # ── sell stop still pending (CAT above the line) ──
        buf = _pct(cur, SELLSTOP)                       # buffer above the trigger
        entry = SELLSTOP; sess = 0; pnl = 0.0
        stt, sc = f"STANDBY · sell stop armed &lt; $903 (buffer {buf:+.1f}%)", "amber"
        entry_note = "no capital committed — the short arms only on a daily CLOSE below the $903 sell stop; entry is the t+1 close after the break"
        pnl_sub = f"unfilled · buffer to the $903 sell stop {buf:+.1f}%"
    else:                                               # ── triggered: 30-day bearish playbook ──
        t0 = broke.index[0]
        after = s[s.index > t0]
        entry = float(after.iloc[0]) if len(after) else float(s.loc[t0])   # t+1 close fill
        sess = max(0, int((s.index > t0).sum()) - 1)    # sessions since the t+1 entry
        pnl = _pct(entry, cur)                           # SHORT: gain when price falls
        reclaim = cur > ma65
        entry_note = f"filled at the t+1 close after the {t0.date()} break of the $903 line · fade the d5–9 bounce, don't chase"
        pnl_sub = f"short CAT · {'reclaim watch' if reclaim else 'below the 65-day'}"
        if reclaim and sess <= 12:
            stt, sc = "INVALIDATED · reclaimed 65-day — STAND DOWN", "red"
        elif cur <= entry * 0.955 or sess >= 25:
            stt, sc = "COVER ZONE d25–30 — BOOK / FLIP LONG", "green"
        elif sess >= 10:
            stt, sc = f"CORE SHORT · d10–24 (s{sess})", "green"
        elif sess >= 5:
            stt, sc = f"SCALE INTO BOUNCE · d5–9 — fade (s{sess})", "green"
        else:
            stt, sc = f"SHORT ACTIVE · d0–4 noise (s{sess})", "green"
    T1, T2, T3 = round(entry * 0.97, 2), round(entry * 0.955, 2), round(entry * 0.93, 2)   # -3 / -4.5 / -7%
    trows = [(lbl, f"${lv:,.2f}", f"{_pct(lv, cur):+.1f}%", (cur <= lv if hit else cur < SELLSTOP)) for lbl, lv, hit in
             [("Sell stop (entry) · close &lt; $903", SELLSTOP, False),
              ("Core-short target · d10–24 (−3%)", T1, True),
              ("Cover zone · d25–30 (−4.5%)", T2, True),
              ("Trough / stretch (−7%)", T3, True)]]
    return dict(
        id="cat", code="AQI-ES-2026-002 · CAT", pdf="AQI-ES-2026-002_CAT_65DMA_Break_Study.pdf", href=None,
        title="CAT — Caterpillar at the 65-Day Line", sub="A tactically-bearish 30-day short on a close below the 65-day (~$903) — fade the reflexive bounce, ride to the trough",
        cls="Single · 65-day break (tactical bearish · conditional sell stop)", dir="SHORT CAT (on close &lt; $903)", dcolor="#B22222",
        trig=trig, entry=entry, entry_lbl=f"${entry:,.2f}",
        entry_note=entry_note,
        cur=cur, cur_lbl=f"${cur:,.2f}", pnl=pnl, pnl_label="P&amp;L · short" if not armed else "P&amp;L · unfilled",
        pnl_sub=pnl_sub, sess=sess, status=stt, scolor=sc,
        horizon="Tactical 30 days — the bearish edge is the 2–6 week window: fade the d5–9 reflexive bounce (median +1.5%), ride to the d25–30 median trough (−4.4% to −7%), then flip long on the 3–6 month base rate (+12–15%)",
        sizing="Quarter-Kelly (N=8 thin cohort) — the honest stop distance is the ~+12% max-adverse-excursion (the d9–10 bounce extreme), not a tight stop; no capital committed until the $903 sell stop fills",
        rows=[
            ("Sell stop (entry)", "daily close &lt; $903", "the 65-day MA at signal (~$903.05); a close below it arms the short — entry is the t+1 close, per the study"),
            ("65-day MA (live)", f"${ma65:,.2f}", "rising ~10%/month — part of any break is arithmetic catching up to price, which is why the posture is 30-day tactical, not a thesis change"),
            ("Bounce to fade", "d5–9 · median +1.5%", "scale into the reflexive bounce (63% positive) — fade it, don't chase; the median path local max is day 9"),
            ("Invalidation", "reclaim + hold 65-day ≤10 sessions", "the Mar-26 analog: a 1-session break that ran +27.6% in 30d — a clean reclaim covers and stands the trade down"),
        ],
        targets=trows,
        edge=[("+30d median", "−4.4%", "1 of 8 positive"), ("Cover zone", "d25–30", "trough −4.4/−7%"),
              ("Bounce", "d5–9 +1.5%", "fade, 63% pos"), ("Stop dist", "~+12%", "max adverse exc")],
        edge_note="Since 2019, entering a CAT short at the t+1 close after a break of the 65-day following a <b>≥40-session run</b> has been negative in <b>7 of 8</b> instances: at +30 sessions the median path is <b>−4.4%</b>, mean −2.9%, only 1 of 8 positive. The entry mechanics favor the short (losers filled at/better than signal; the lone winner — Mar-26 — gapped ~6% away at the fill). CAT arrives at the line having already surrendered <b>−14.1% off the 6/30 high</b>, at the extreme of the historical high-to-break distribution — so the damage that usually precedes a break has largely preceded the signal, leaving the reflexive-bid case resting on a single observation from the same parabola now in question.",
        caveat="N=8 — a thin long-run cohort; medians are the operative statistic (means are hostage to the Mar-26 outlier). Regime dependence: the one contradicting path (Mar-26, +27.6%) is the most recent, from the same reflexive-bid tape in question — whether it's the new base case or the outlier is a regime judgment, not a statistic. The signal is <b>late by construction</b> (a rising MA means part of the break is arithmetic), which is exactly why the posture is 30-day tactical. See the <a href='reports/AQI-ES-2026-002_CAT_65DMA_Break_Study.pdf'>full event study</a>.",
        prog=None,
    )

def build_stretch_beta():
    """BETA execution template — MOC + TWAP entry on the current top MA-Stretch-Screen pick."""
    p = WEB / "data" / "stretch_screen.json"
    if not p.exists():
        return None
    try:
        sb = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    pool = [r for rows in sb.get("by_ma", {}).values() for r in rows]
    if not pool:
        return None
    def is_long(r): return "▲" in (r.get("play") or "")
    def near_fit(r):
        f5, f10 = r["f5"]["med"], r["f10"]["med"]
        if f5 is None or f10 is None:
            return False
        return (f5 >= 0 and f10 >= 0) if is_long(r) else (f5 <= 0 and f10 <= 0)
    fits = sorted([r for r in pool if near_fit(r)], key=lambda r: -r["escore"])
    ex = fits[0] if fits else max(pool, key=lambda r: r["escore"])
    long = is_long(ex)
    m21 = ex["m21"] or 0.0; w21 = ex["w21"] or 50.0; n21 = ex["n21"]
    px = ex["px"]; code = ex["code"]; ma = ex["ma"]; play = (ex["play"] or "").strip()
    # quarter-Kelly of the edge (binary): reward = |21d median|, risk = assumed 6% adverse stop
    pw = min(max(w21 / 100.0, 0.01), 0.99); q = 1 - pw
    b = (abs(m21) / 6.0) if m21 else 1.0
    kelly = max(0.0, pw - q / b) if b > 0 else 0.0
    qk = 0.25 * kelly * 100.0
    qk_cap = min(qk, 10.0); beta_sz = round(qk_cap / 2.0, 1)
    fk = lambda k: f"{ex[f'f{k}']['med']:+.1f}% / {ex[f'f{k}']['win']:.0f}%"
    return dict(
        id="stretchbeta", beta=True, code="AQI-BETA-EXEC-001", pdf=None, href="ma_stretch.html",
        title="🅑 Stretch-Screen Beta — MOC + TWAP Execution",
        sub=f"50% on today's closing auction + 50% TWAP tomorrow (open→1:30 ET) · quarter-Kelly · example: {code} ({ma}d {play})",
        cls="Beta · execution template (MA Stretch Screen · 2023-window)",
        dir=f"{'LONG' if long else 'SHORT'} · {play} (example {code})", dcolor="#1B7A43" if long else "#B22222",
        trig=str(pd.Timestamp(asof).date()), entry=px, entry_lbl=f"${px:,.2f} · today's close (MOC)",
        entry_note="Tranche 1 fills at today's closing auction (a known print); tranche 2 TWAPs tomorrow from the open to 1:30 PM ET",
        cur=px, cur_lbl=f"${px:,.2f}", pnl=0.0, pnl_label="beta · unfilled",
        pnl_sub="execution-style template — not a committed position; the example rotates to the current top pick each build",
        sess=0, status="BETA · TEMPLATE — 50% MOC today / 50% TWAP tomorrow", scolor="amber",
        horizon="~21-session hold — the Stretch-Screen forward window; the edge is measured 5 / 10 / 21 days from the location extreme",
        sizing=f"Quarter-Kelly of the edge — p {w21:.0f}% · reward {abs(m21):.1f}% vs a ~6% stop → qK ≈ {qk:.0f}% NAV, capped 10% (TEF); beta ½-haircut ≈ {beta_sz:.1f}% NAV, split 50/50 across the two tranches",
        rows=[
            ("Tranche 1 · 50%", "today's closing auction (MOC)", "half the clip filled on the close today at the auction print — no intraday timing risk"),
            ("Tranche 2 · 50%", "TWAP tomorrow · open → 1:30 PM ET", "the balance worked evenly across the liquid morning session"),
            ("Signal", f"{code} · {ex['cur_dist']:+.1f}% vs {ma}d MA ({ex['cur_pct']:.0f}th pctile · 2023-window)", "MA Stretch Screen location extreme — auto-rotates to the current top near-term-confirming pick"),
            ("Sizing", f"quarter-Kelly ≈ {qk:.0f}% → capped 10% · beta {beta_sz:.1f}%", f"off the forward edge — {w21:.0f}% win / {m21:+.1f}% at 21d"),
        ],
        targets=[(f"Fwd {k}d (2023)", fk(k), "", False) for k in (5, 10, 21)],
        edge=[("Fwd 5d", f"{ex['f5']['med']:+.1f}%", f"{ex['f5']['win']:.0f}% win"),
              ("Fwd 10d", f"{ex['f10']['med']:+.1f}%", f"{ex['f10']['win']:.0f}%"),
              ("Fwd 21d", f"{m21:+.1f}%", f"{w21:.0f}% · n{n21}"),
              ("Location", f"{ex['cur_pct']:.0f}th", f"{ex['cur_dist']:+.1f}% vs {ma}d")],
        edge_note=f"A <b>beta execution template</b> for the MA Stretch Screen. Current example: <b>{code}</b>, at the <b>{ex['cur_pct']:.0f}th percentile</b> of its distance from the {ma}-day MA (2023-window) — a <b>{play}</b> with a forward edge of <b>{m21:+.1f}% / {w21:.0f}% at 21 sessions</b> (n={n21}), and near-term confirmation ({fk(10)} at 10d). Execution style being tested: <b>50% on today's closing auction</b> (a known print, zero intraday timing) then <b>50% via TWAP tomorrow, open→1:30&nbsp;PM&nbsp;ET</b> (spreads the balance across the liquid morning). The example rotates to the current top near-term-confirming Stretch-Screen pick each build.",
        caveat="<b>BETA — execution-style test, not a committed position.</b> Size is quarter-Kelly of the screen's forward edge, capped at the 10% TEF limit and halved for the first beta run. The 50/50 MOC+TWAP split assumes the auction print and even morning fills. The example instrument rotates as the screen re-ranks — point it at any Bucket-1 name to take it live. Open the <a href='ma_stretch.html'>Stretch Screen</a>.",
        prog=None,
    )

# Discretionary force-retire → books the open balance to the Production Library at the last close, even if the mechanical stop never fired.
RETIRED = {"pltr": {"dt": "2026-07-29", "why": "washout-reversal thesis abandoned — defended the stop on a closing basis but the turn stalled; booked out by hand"}}
# ── FLATTEN the whole Production book to the Library at Friday's close (still-open positions booked at the mark),
#    to reset into a tighter model beginning Mon Aug 3, 2026. Already-closed names are untouched (the `not closed` guard). ──
for _tid in ("meta", "mu", "panw", "mtum65", "usdjpy", "spcx", "tsla", "soybean", "xph", "spyrsp", "cat", "iwfiwd"):
    RETIRED[_tid] = {"dt": "2026-07-31", "why": "book flattened to the Library for the tighter-model reset — new Production model begins Mon Aug 3, 2026"}
# Discretionary thesis exits → override a research thesis card to a closed/EXITED state at the current mark
# (these are advisory calls, not capitalized Production positions — no NAV/P&L impact; the card just reads EXITED).
EXITED_THESIS = {
    "eem": {"dt": "2026-09-13", "why": "failed-reclaim kill switch fired — a reclaim above the 65d MA rolled back below within ~15 sessions (the 2018 fingerprint); exited the collared core at the mark"},
}
TRADES = [build_aapl_nvda(), build_xli_spy(), build_mtum(), build_mu(), build_nem_gld(), build_cat(), build_meta(), build_brkb(), build_eem(), build_macrodiv(), build_pltr(), build_rvx_iwm(), build_soybean(), build_intc(), build_panw(), build_usdjpy(), build_spcx(), build_tsla(), build_xph(), build_spyrsp(), build_nvda(), build_iwf_iwd(), build_stretch_beta()]
# build_iwd_island() dropped July 24, 2026 (user: signal faded/near-noise, not worth tracking) — helper defs left dormant
TRADES = [t for t in TRADES if t]           # drop any that couldn't build (e.g. RVX feed down)
for t in TRADES:                             # discretionary thesis exits: stamp the card CLOSED at the mark
    ex = EXITED_THESIS.get(t["id"])
    if ex:
        t["exited"] = True; t["exit_dt"] = ex["dt"]; t["exit_note"] = ex["why"]
        t["status"] = f"✕ EXITED {t['pnl']:+.1f}% · {ex['dt']}"; t["scolor"] = "red"
for t in TRADES:
    tag = t["status"]
    print(f"  {t['id']:9s} {t['dir']:24s} entry {t['entry_lbl']:>8s}  cur {t['cur_lbl']:>8s}  "
          f"P&L {t['pnl']:+5.1f}%  s{t['sess']}  [{tag}]")

# ── Take-It scaled-exit ladders (enter 100%, scale 20/30/30/balance, mirror loss) ──
WEIGHTS = [20, 30, 30, 20]
LADDERS = {   # id -> dsign(+1 long/-1 short), 4 favorable %s, hard-stop %, price-fmt, note
    "aaplnvda": dict(dsign=1,  devs=[2, 4, 6, 8],           stop=None, pf=lambda v: f"{v:.3f}",
                     gov="Session-5 time stop governs the downside; the ladder is the scale-out into strength if it holds."),
    "soybean":  dict(dsign=1,  devs=[2.6, 8, 15, 20],       stop=5,    exhaust=True, pf=lambda v: f"{v:,.0f}",
                     gov="Hard stop -5% sits inside the mirror — it caps the loss-taker at ~rung 2. "
                         "EXHAUSTION-OUT (user rule): after the 20% take at R1, if price runs at least halfway to R2 (the 30 level) but then rolls back to the R1 exit price WITHOUT ever tagging R2, "
                         "sell the whole balance at R1 — a protective out that locks the R1 gain instead of round-tripping to breakeven. The 50%-of-R1→R2 filter screens out shallow pokes."),
    "nvda65":   dict(dsign=1,  devs=[3, 5, 8, 11],          stop=None, pf=lambda v: f"${v:,.2f}",
                     gov="Front-loaded bounce; invalidation is a close back below the signal-day low."),
    "iwfiwd":   dict(dsign=-1, devs=[4.4, 7.9, 10.8, 14.2], stop=5.6,  pf=lambda v: f"{v:.4f}",
                     gov="Short growth/value ratio: rungs are the study's staged targets (0.4682 / 0.4511 / 0.4369 / 0.4203). Hard stop +5.6% = a reclaim of the DECLINING 65-day MA (~0.517 at entry) — the study's real invalidation, NOT a tight price stop. "
                         "The ratio chopped 0.49-0.50 for six sessions post-entry (a third test of the Nov-2023 shelf) yet never came within 3% of the 65-MA; the study said to hold through it with staged sizing, which is exactly why the stop sits at the MA, not at +2%."),
    "pltr":     dict(dsign=1,  devs=[5, 10, 17, 30],        stop=8.3,  pf=lambda v: f"${v:,.2f}",
                     gov="Profit rungs track the current-construct-weighted path (+21d ~+6%, +42d +10%, +63d ~+17%, then a runner toward the 200d-reclaim tail). "
                         "Hard stop = the reversal-day low $122.64 (−8.3%), which sits inside the mirror — the −5% cut takes the first 20% off, then the reversal-low "
                         "stop cuts the balance (the deeper loss rungs are the invalidation zone, not scale-out levels). 75 sh = 15 / 23 / 22 / 15."),
    "xlispy":   dict(dsign=-1, devs=[1.2, 1.8, 2.2, 2.6],   stop=0.94, pf=lambda v: f"{v:.5f}",
                     gov="Short ratio: profit rungs are the study's convergence targets (T1 −1.2% take half, T2 −2.0 to −2.5%); "
                         "hard stop +0.94% (a daily close above the Jul-14 outside-bar high) is each trade's own data-derived trigger — it caps the mirror."),
    "mu":       dict(dsign=1,  devs=[5, 10, 21, 37],        stop=10.4, pf=lambda v: f"${v:,.0f}",
                     gov="Analog-path profit rungs (+5d, +10d, +21d, toward the $1,254 prior-high magnet). Hard stop −10.4% = a daily close below the $804 flush low, "
                         "the trade's own trigger — it caps the mirror. 9.1% daily ATR: the stop can gap through, so size accordingly."),
    "brkb":     dict(dsign=1,  devs=[1.5, 2.5, 4.1, 5.0],   stop=3.0,  pf=lambda v: f"${v:,.2f}",
                     gov="Delayed-drift profit rungs (w4 +2.5%, w5 peak +4.1%, stretch +5%). Hard stop −3% = a weekly close below the reversal-week low ($477), "
                         "the trade's own data-derived trigger — it caps the mirror."),
    "nemgld":   dict(dsign=-1, devs=[4, 5.5, 7, 9],         stop=7.3,  pf=lambda v: f"{v:.4f}",
                     gov="Short ratio: profit rungs sit in the −5% to −8% zone where the 3 bearish analogs stalled. Hard stop +7.3% = a weekly close above the "
                         "reversal-week high (0.2612), the trade's own data-derived trigger — it caps the mirror. Sized ~1.0% NAV (STORM), so the whole ladder is a lottery-ticket clip; 6-week time-stop overrides."),
    "cat":      dict(dsign=-1, devs=[3, 4.5, 5.8, 7],       stop=12.0, pf=lambda v: f"${v:,.2f}",
                     gov="Short (armed only below the $903 sell stop): profit rungs track the 30-day median path — core −3% (d10–24), cover zone −4.5% to −7% (d25–30 trough). "
                         "Hard stop +12% = the sample's max-adverse-excursion (the d9–10 bounce extreme), the honest stop-distance input — it caps the mirror. Invalidation is a clean 65-day reclaim within ~10 sessions (stand down)."),
    # ── the rest of the book — the 20/30/30/20 is mandatory on EVERY trigger (TEF lifeblood) ──
    "mtum65":   dict(dsign=1,  devs=[3, 6, 10, 17],         stop=5.0,  pf=lambda v: f"${v:,.2f}",
                     gov="Long: profit rungs track the rising-MA cohort path (+10.6% median 63d, tail to the +18–37% modern winners). Hard stop −5% caps the mirror; the TRUE invalidation is the 65-day SLOPE turning down (regime flip) — cut there even if price hasn't hit −5%."),
    "meta":     dict(dsign=1,  devs=[4, 8, 12, 18],         stop=8.5,  pf=lambda v: f"${v:,.2f}",
                     gov="Long (once fully scaled in): delay-then-drift rungs (+21d ~+10%, +63d ~+19%). Hard stop −8.5% = a close below the $577 capitulation low — it caps the mirror and voids the reserved tranche."),
    "eem":      dict(dsign=1,  devs=[3, 5, 8, 12],          stop=5.0,  pf=lambda v: f"${v:,.2f}",
                     gov="Long (collared 65-day break): scale out 20/30/30/20 into strength; hard stop −5% caps the mirror. The collar already defines the tail — the ladder governs the profit-taking."),
    "macrodiv": dict(dsign=-1, devs=[2, 4, 6, 9],           stop=3.5,  pf=lambda v: f"${v:,.2f}",
                     gov="Options RV — scale the IWV-short leg 20/30/30/20 as convergence pays (IWV falls); mirror caps the give-back. The MACRO invalidation is the 2Y WEEKLY close ≥ 4.50% (hard stop), independent of the ±3.5% price mirror."),
    "rvxiwm":   dict(dsign=1,  devs=[2, 4, 6, 9],           stop=4.0,  pf=lambda v: f"${v:,.2f}",
                     gov="Long IWM (arms only on the RVX day-11 trigger): a small low-vol-duration clip — scale out 20/30/30/20; hard stop −4% caps the mirror. Regime invalidation is RVX closing back ≥ 20."),
    "intc":     dict(dsign=1,  devs=[3, 6, 10, 15],         stop=12.0, pf=lambda v: f"${v:,.2f}",
                     gov="DEFINED-RISK short 103/85 put spread — the 20/30/30/20 scales the CONTRACTS (buy back 20/30/30/20 at ~25/50/75/90% of max credit as INTC holds/rises above $103); mirror = the underlying weakening toward the $85 floor. Max loss (~$2.9 net) is already capped by the structure; the cut is a weekly close < $85."),
    "panw":     dict(dsign=-1, devs=[4, 8, 12, 16],         stop=4.7,  pf=lambda v: f"${v:,.2f}",
                     gov="DEFINED-RISK short 355/385 call spread — the 20/30/30/20 scales the CONTRACTS (buy back 20/30/30/20 at ~25/50/75/90% of max profit as PANW stays below the $355 short strike). Hard stop +4.7% = a reclaim of the ~$365 breakeven (cut). Max loss (~$20) is capped by the structure."),
    "usdjpy":   dict(dsign=1,  devs=[2, 5, 9, 14],          stop=6.1,  pf=lambda v: f"{v:,.2f}",
                     gov="DEFINED-RISK long 165/185 call spread — the 20/30/30/20 scales the CONTRACTS as USD/JPY clears 165 → 178 → 185 (spread cap). Hard stop −6.1% = a monthly close below the 152 line (cut). Max loss = premium, capped by the structure."),
    "spcx":     dict(dsign=-1, devs=[12, 23, 38, 50],       stop=3.0,  pf=lambda v: f"${v:,.2f}",
                     gov="Short: cover 20/30/30/20 into the base-rate rungs — −12%, then the −25% / −40% / −52%-of-par targets ($101 / $81 / $65). Hard stop +3% = a reclaim of the $135 IPO par (Scenario A failed-breakdown) — it caps the mirror."),
    "stretchbeta": dict(dsign=1, devs=[2, 4, 6, 9],         stop=3.0,  pf=lambda v: f"${v:,.2f}",
                     gov="Beta template — scale out 20/30/30/20; hard stop −3% caps the mirror. Rungs are the generic MA-Stretch clip; tune when the live name is set."),
    "iwdisland": dict(dsign=-1, devs=[3, 6, 9, 12],         stop=1.7,  pf=lambda v: f"${v:,.2f}",
                     gov="Bearish tail hedge (LOW conviction): cover 20/30/30/20 into a crack toward the −12% 2010-analog tail. Hard stop +1.7% = a close above the $249.26 island high (negates the top) — very tight, which is the point: a defined-risk lottery clip, not a thesis short. The median path is near-noise; you hold it only for the fat left tail."),
    "spyrsp":   dict(dsign=1,  devs=[2.5, 5, 7.95, 10],     stop=2.2,  pf=lambda v: f"{v:.4f}",
                     gov="LONG the ratio (snapback): scale out 20/30/30/20 into +2.5/+5/+7.95% (the single 2020-analog 12W bounce), runner +10%. Hard stop −2.2% = a ratio break down (the structural inversion starting) — it caps the mirror. TIME-BOXED: the 52-week horizon inverts, so exit by ~week 12 regardless. n=1 — low conviction."),
    "xph":      dict(dsign=1,  devs=[5, 8, 11.8, 18],       stop=18.4, pf=lambda v: f"${v:,.2f}",
                     gov="Long breakout: scale out 20/30/30/20 into strength — rungs track the forward path (+5/+8%, the +11.8% wk-26 mean, then a +18% runner). Hard stop −18.4% = a weekly close below the ~$57 decade-range shelf (the study's defined invalidation) — WIDE by design, which is why size stays in the 3–8.5% band to absorb the ~8% intraweek draw."),
    "tsla":     dict(dsign=1,  devs=[7, 14, 28, 50],        stop=5.9,  pf=lambda v: f"${v:,.2f}",
                     gov="Long capitulation split: rungs track the filtered forward-return path — +7/+14% (the reliable 5–10-session core bounce, 5/5 positive) then +28/+50% (the back-loaded satellite tail, median +54.8% at 50d). Hard stop −5.9% = a CLOSE below the $291.72 event low (invalidation, no averaging) — it caps the mirror. Tranche 2 adds on a 65-day reclaim within 10 sessions."),
}
def _default_ladder(t):
    # STRUCTURAL BACKSTOP — no trigger may EVER lack a 20/30/30/20 ladder (TEF lifeblood).
    ds = -1 if t.get("dir", "").strip().upper().startswith("SHORT") else 1
    e = t.get("entry") or 0
    pf = (lambda v: f"${v:,.2f}") if (e or 0) >= 10 else (lambda v: f"{v:.4f}")
    return dict(dsign=ds, devs=[3, 6, 10, 15], stop=6.0, pf=pf,
                gov="Default TEF ladder — scale out 20 / 30 / 30 / 20 into strength; the mirror + hard stop cut the loss. Generic rungs — tune to this trigger's own study levels.")
for t in TRADES:
    t["ladder"] = LADDERS.get(t["id"]) or _default_ladder(t)   # EVERY trigger carries the 20/30/30/20 (TEF lifeblood)

def _pos_series(t):
    """The close series of a trade's underlying / ratio, book-wide, for model-fill first-touch dating.
    Ratios return the spread; options return the underlying; specials (soybean) their own series.
    Returns None for FX/independent series (usdjpy) — those skip the model-fill pass."""
    tid = t["id"]
    pair = {"aaplnvda": ("AAPL", "NVDA"), "xlispy": ("XLI", "SPY"), "iwfiwd": ("IWF", "IWD"),
            "nemgld": ("NEM", "GLD"), "spyrsp": ("SPY", "RSP")}
    if tid in pair:
        a, b = pair[tid]
        if a in CL.columns and b in CL.columns:
            rr = (CL[a] / CL[b]).dropna()
            if tid == "nemgld":
                rr = rr.resample("W-FRI").last().dropna()   # weekly-close basis
            return rr
        return None
    if tid == "soybean":
        try:
            ss = _soybean_series(INTRADAY)["close"]; ss.index = pd.to_datetime(ss.index); return ss.dropna()
        except Exception:
            return None
    sm = {"mu": "MU", "pltr": "PLTR", "brkb": "BRK-B", "nvda65": "NVDA", "cat": "CAT",
          "mtum65": "MTUM", "meta": "META", "intc": "INTC", "eem": "EEM", "panw": "PANW",
          "spcx": "SPCX", "tsla": "TSLA", "xph": "XPH", "macrodiv": "IWV", "rvxiwm": "IWM"}
    if tid in sm and sm[tid] in CL.columns:
        ser = CL[sm[tid]].dropna()
        if tid == "cat":                                 # conditional short — only track once the $903 sell stop fills
            post = ser[ser.index > pd.Timestamp(t["trig"])]
            broke = post[post < 903.0]
            if not len(broke):
                return None
            ser = ser[ser.index >= broke.index[0]]
        return ser
    return None

def _ladder_fire_dates(t):
    """{prof:{dev:date}, loss:{dev:date}, stop:date} — the first close that crossed each 20/30/30/20
    rung (and the hard stop) since the trigger. Model, close-based; the assumed fill is the rung price."""
    out = {"prof": {}, "loss": {}, "stop": None}
    L = t.get("ladder"); s = _pos_series(t)
    if not L or s is None or not len(s):
        return out
    e = t["entry"]; ds = L["dsign"]
    post = s[s.index >= pd.Timestamp(t["trig"])]
    if not len(post):
        return out
    def ft(lvl, fav):
        cond = ((post >= lvl) if ds > 0 else (post <= lvl)) if fav else ((post <= lvl) if ds > 0 else (post >= lvl))
        h = post[cond]
        return str(h.index[0].date()) if len(h) else None
    for dev in L["devs"]:
        d = ft(e * (1 + ds * dev / 100.0), True)
        if d: out["prof"][round(dev, 4)] = d
        d2 = ft(e * (1 - ds * dev / 100.0), False)
        if d2: out["loss"][round(dev, 4)] = d2
    if L.get("stop"):
        out["stop"] = ft(e * (1 - ds * L["stop"] / 100.0), False)
    return out

def ladder_rungs(t):
    L = t["ladder"]; e = t["entry"]; ds = L["dsign"]; pf = L["pf"]
    prof, loss = [], []; cum = 0
    for dev, w in zip(L["devs"], WEIGHTS):
        cum += w
        prof.append((w, pf(e * (1 + ds * dev / 100.0)), f"+{dev:g}%", cum, dev))
        loss.append((w, pf(e * (1 - ds * dev / 100.0)), f"-{dev:g}%", cum, dev))
    blended = sum(w * dev for dev, w in zip(L["devs"], WEIGHTS)) / 100.0
    stop = None
    if L["stop"]:
        stop = (pf(e * (1 - ds * L["stop"] / 100.0)), L["stop"])
    return prof, loss, blended, stop

def render_ladder(t):
    prof, loss, blended, stop = ladder_rungs(t)
    sh = t.get("shares")
    fd = _ladder_fire_dates(t)
    def _fmt_d(s):  # 2026-07-15 -> Jul 15
        try:
            return pd.Timestamp(s).strftime("%b %-d") if os.name != "nt" else pd.Timestamp(s).strftime("%b %#d")
        except Exception:
            return s
    def rungs(rws, cls):
        out = ""
        for w, lv, dv, cum, dev in rws:
            shtxt = ""
            if sh:
                n = round(cum / 100 * sh) - round((cum - w) / 100 * sh)
                shtxt = f' <span class="rsh">{n} sh</span>'
            hit = fd["prof"].get(round(dev, 4)) if cls == "up" else None
            gp = '⚡' if (hit and hit in _gapd) else ''
            fill = (f'<span class="rfill hit" title="{"gapped through — fill at the rung is optimistic" if gp else ""}">✓{gp} {_fmt_d(hit)}</span>' if hit
                    else ('<span class="rfill">— not yet</span>' if cls == "up" else ''))
            out += (f'<div class="rung"><span class="rw">{w}%</span>'
                    f'<span class="rl">{lv}{shtxt}</span><span class="rd {cls}">{dv}</span>{fill}</div>')
        return out
    _pdates = list(fd["prof"].values())
    _gapd = {d for d in _pdates if _pdates.count(d) > 1}
    stop_dt = fd.get("stop")
    stop_html = (f'<div class="lad-stop">⛔ Hard stop {stop[0]} · -{stop[1]:g}%'
                 + (f' <span class="rfill hit">✓ {_fmt_d(stop_dt)}</span>' if stop_dt else '') + '</div>' if stop else '')
    return (f'<div class="ladder"><div class="lad-title">🪜 Take-It scaled exit</div>'
            f'<div class="lad-cols"><div class="lad-col"><div class="lad-h up">▲ Profit-taker</div>{rungs(prof,"up")}</div>'
            f'<div class="lad-col"><div class="lad-h dn">▼ Loss-taker (mirror)</div>{rungs(loss,"dn")}{stop_html}</div></div>'
            f'<div class="lad-meta">Enter 100% within 2 sessions · scale out 20 / 30 / 30 / 20 · blended profit target &asymp; '
            f'<b>+{blended:.1f}%</b> · {t["ladder"]["gov"]}</div></div>')

# ── TEF mandate cross-check (the central node) ───────────────────────────────
# Every trade is classified against the Traveler's Exhaustion Fund edge —
# behavioral stress reversal. on = exhaustion/ratio-reversion (L1/L2/L3);
# off = momentum-chasing / regime-following / macro-destination (TEF rejects).
TEF = {  # id -> (fit, layer, note)
    "xlispy":  ("on",  "L1", "Ratio-spread exhaustion — clustered bearish reversal, mean-reversion"),
    "nemgld":  ("on",  "L1", "Ratio-spread exhaustion — bearish outside-reversal off a +37% run, mean-reversion"),
    "iwfiwd":  ("on",  "L1", "Ratio-spread exhaustion — growth/value factor unwind"),
    "macrodiv":("on",  "L1", "Cross-asset stress transmission — rate/equity re-convergence"),
    "eem":     ("on",  "L2", "Directional exhaustion — hard 65-day break, reclaim test"),
    "pltr":    ("on",  "L2", "Directional exhaustion — deep-drawdown washout, short-covering"),
    "meta":    ("on",  "L2", "Directional exhaustion — capitulation reversal"),
    "brkb":    ("on",  "L2", "Directional exhaustion — weekly outside-reversal dip-buy"),
    "intc":    ("on",  "L2", "Directional exhaustion — crash-above-trend flush"),
    "nvda65":  ("on",  "L2", "Directional exhaustion — 65-day-low reversal, rent the bounce"),
    "mtum65":  ("on",  "L2", "Directional exhaustion — 65-day break reclaim"),
    "mu":      ("on",  "L2", "Directional exhaustion — seller exhaustion at the 65-day reclaim (target leans momentum)"),
    "cat":     ("on",  "L2", "Directional exhaustion — fade the reflexive post-break bounce off a broken parabola (tactical, most trend-flavored L2)"),
    "stretchbeta": ("on", "L2", "Directional exhaustion — buy the oversold MA-stretch bounce / fade the overbought (beta execution template)"),
    "panw":    ("on",  "L2", "Directional exhaustion — fade a record +67% 200-day overbought extension (sell the pause)"),
    "spcx":    ("on",  "L3", "Behavioral-anchoring break — the $135 IPO-par anchor fails, forced-seller unwind (the deck's 'social convention ends'); the −52% destination target has a trend-following flavor"),
    "tsla":    ("on",  "L2", "Directional exhaustion — post-earnings capitulation below the 65-day, buy the panic low into elevated IV"),
    "usdjpy":  ("off", "—", "OFF-MANDATE: 36-yr structural breakout CONTINUATION + macro destination (target 200) — TEF enters at exhaustion, not on a breakout; run as a labeled exception"),
    "iwdisland": ("on", "L2", "Directional exhaustion — island-top (new-high/weak-close) reversal; on-mandate in TYPE but LOW conviction (median near-noise), a tail hedge only"),
    "xph":     ("off", "—", "OFF-MANDATE: decade-base breakout CONTINUATION into new highs — TEF enters at exhaustion, not into strength; labeled exception (like usdjpy, soybean)"),
    "spyrsp":  ("on",  "L1", "Ratio-spread exhaustion — fade a 99.9th-pctile SPY/RSP dislocation for the snapback; on-mandate in TYPE but LOW conviction (n=1, 50% coin-toss heatmap)"),
    "aaplnvda":("off", "—", "OFF-MANDATE: momentum breakout — TEF enters AT exhaustion, not into strength"),
    "soybean": ("off", "—", "OFF-MANDATE: momentum weather-thrust — chasing a trend, not fading it"),
    "rvxiwm":  ("off", "—", "OFF-MANDATE: regime-following — rides low-vol persistence, doesn't fade an over-extension"),
}
def tef_of(tid): return TEF.get(tid, ("unk", "?", "unclassified — cross-check against the TEF mandate"))
n_tef_on = sum(1 for t in TRADES if tef_of(t["id"])[0] == "on")
n_tef_off = sum(1 for t in TRADES if tef_of(t["id"])[0] == "off")

n_active = sum(1 for t in TRADES if t["scolor"] == "green")
n_alert = sum(1 for t in TRADES if t["scolor"] in ("amber", "red"))
agg = float(np.mean([t["pnl"] for t in TRADES]))

# ── HTML ─────────────────────────────────────────────────────────────────────
nav_html = _build_research_nav_html("PORTFOLIO", "📋 Model Book")
updated = _fmt_stamp(); asof_str = _fmt_date(asof)
intraday_banner = (f'<div style="background:#B8860B;color:#fff;text-align:center;padding:7px 12px;font-size:12px;font-weight:700">'
                   f'⚡ INTRADAY &middot; PROVISIONAL &mdash; live marks as of {updated} &middot; positions are marked off the live (delayed) price; the close is authoritative</div>'
                   if INTRADAY else '')
chrome_hdr = _aq_chrome_header("Live Trading Protocol — The Active Book",
    f"Published trade dossiers, marked live against price: entry, P&amp;L, sessions-in-trade, targets, stops &amp; time-stops · "
    f"{len(TRADES)} tracked · Data through {asof_str} · Updated {updated}")
chrome_ftr = _aq_chrome_footer("Each trade is defined from its source dossier and re-marked every build · "
    "P&amp;L is direction-adjusted (short ratios gain as the ratio falls) · time-stops &amp; invalidations are mechanical rules from the note · "
    "Marks use ~15-min-delayed data · This is research, not investment advice")

def card(l, v, s, c=""):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
stats = "".join([
    card("Tracked trades", f"{len(TRADES)}", "in the live book", "navy"),
    card("Active", f"{n_active}", "running to plan", "navy"),
    card("⚠ Alerts", f"{n_alert}", "time-stop / invalidation zone", "navy"),
    card("Book avg P&amp;L", f"{agg:+.1f}%", "unweighted, since each trigger", "navy"),
    card("◆ TEF on-mandate", f"{n_tef_on}/{len(TRADES)}", f"{n_tef_off} off-mandate (momentum/regime)", "navy"),
])

SC = {"green": "#1B7A43", "amber": "#B8860B", "red": "#B22222"}
def pnl_cls(p): return "up" if p >= 0 else "dn"

def render_card(t):
    sccol = SC[t["scolor"]]
    rows_html = ""
    for lbl, val, note in t["rows"]:
        rows_html += (f'<div class="prow"><div class="pk">{lbl}</div>'
                      f'<div class="pv">{val}</div><div class="pn">{note}</div></div>')
    # optional target ladder
    tgt_html = ""
    if t.get("targets"):
        tr = ""
        for lbl, lv, d, hit in t["targets"]:
            mk = "✓ " if hit else ""
            cls = "thit" if hit else ""
            tr += (f'<div class="trow {cls}"><div class="tk">{mk}{lbl}</div>'
                   f'<div class="tv">{lv}</div><div class="td">{d}</div></div>')
        tgt_html = f'<div class="tgt"><div class="sech">Target ladder</div>{tr}</div>'
    prog_html = ""
    if t.get("prog") is not None:
        pct = int(round(t["prog"] * 100))
        prog_html = (f'<div class="pbar"><div class="pbar-f" style="width:{pct}%"></div>'
                     f'<span class="pbar-t">{pct}% to base-case target</span></div>')
    edge_html = ""
    for a, b, c in t["edge"]:
        edge_html += f'<div class="ecell"><div class="eh">{a}</div><div class="ev">{b}</div><div class="es">{c}</div></div>'
    # dossier chip: page link, PDF link, or (for in-house analysis) a plain label
    if t.get("href"):
        dossier = f'<a class="tag lnk" href="{t["href"]}" target="_blank">📊 {t["code"]}</a>'
    elif t.get("pdf"):
        dossier = f'<a class="tag lnk" href="reports/{t["pdf"]}" target="_blank">📄 {t["code"]}</a>'
    else:
        dossier = f'<span class="tag">📈 {t["code"]}</span>'
    tfit, tlayer, tnote = tef_of(t["id"])
    tef_chip = (f'<span class="tefb on" title="{tnote}">TEF &#10003; · {tlayer}</span>' if tfit == "on"
                else f'<span class="tefb off" title="{tnote}">TEF &#10007; off-mandate</span>' if tfit == "off"
                else '<span class="tefb unk">TEF ?</span>')
    tefnote_html = f'<div class="tefnote {tfit}">◆ {tnote}</div>'
    return f"""
<div class="tc" style="border-left:5px solid {sccol}">
  <div class="tc-h">
    <div>
      <div class="tc-title">{t['title']}</div>
      <div class="tc-sub">{t['sub']}</div>
      <div class="tc-meta"><span class="dir" style="background:{t['dcolor']}">{t['dir']}</span>
        <span class="tag">{t['cls']}</span>
        <span class="tag">Triggered {_fmt_date(pd.Timestamp(t['trig']))}</span>
        {dossier}{tef_chip}</div>
      {tefnote_html}
    </div>
    <div class="tc-status" style="color:{sccol};border-color:{sccol}">{t['status']}</div>
  </div>
  <div class="tc-live">
    <div class="lv"><div class="lvk">Entry</div><div class="lvv">{t['entry_lbl']}</div><div class="lvs">{t['entry_note']}</div></div>
    <div class="lv"><div class="lvk">Live mark</div><div class="lvv">{t['cur_lbl']}</div><div class="lvs">session {t['sess']} · {'delayed' if INTRADAY else 'last close'}</div></div>
    <div class="lv"><div class="lvk">{t.get('pnl_label','P&amp;L')}</div><div class="lvv {pnl_cls(t['pnl'])}">{t['pnl']:+.1f}%</div><div class="lvs">{t.get('pnl_sub','direction-adjusted')}</div></div>
    <div class="lv grow"><div class="lvk">Horizon</div><div class="lvs2">{t['horizon']}</div>
      <div class="lvk" style="margin-top:6px">Sizing</div><div class="lvs2">{t['sizing']}</div></div>
  </div>
  {prog_html}
  <div class="tc-body">
    <div class="tc-rules">
      <div class="sech">Mechanics &amp; risk rails</div>
      {rows_html}
      {tgt_html}
    </div>
    <div class="tc-edge">
      <div class="sech">The base rate</div>
      <div class="egrid">{edge_html}</div>
      <div class="enote">{t['edge_note']}</div>
      <div class="caveat"><b>Caveat.</b> {t['caveat']}</div>
    </div>
  </div>
  {render_ladder(t) if t.get('ladder') else ''}
</div>"""

cards_html = "".join(render_card(t) for t in TRADES)

LP_CSS = f"""
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}}
.wrap{{max-width:1180px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 14px;max-width:1010px}}
.tc{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 3px rgba(44,26,10,.05)}}
.tc-h{{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;padding:14px 18px 12px;background:#FBF7EF;border-bottom:1px solid #F0E6D3}}
.tc-title{{font-size:16px;font-weight:800;color:#2C1A0A;letter-spacing:-.2px}}
.tc-sub{{font-size:12px;color:#7A5F45;margin-top:2px;font-style:italic}}
.tc-meta{{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin-top:8px}}
.dir{{font-size:10px;font-weight:800;color:#fff;padding:3px 9px;border-radius:4px;letter-spacing:.3px}}
.tag{{font-size:10px;font-weight:600;color:#7A5F45;background:#F0E6D3;padding:3px 8px;border-radius:4px}}
.tag.lnk{{color:#0052CC;background:#EAF0FB}}
.tefb{{font-size:9.5px;font-weight:800;padding:3px 8px;border-radius:4px;letter-spacing:.3px;white-space:nowrap}}
.tefb.on{{background:#E4F2E9;color:#1B7A43}} .tefb.off{{background:#FBE9E7;color:#B22222}} .tefb.unk{{background:#F0E6D3;color:#8B6F47}}
.tefnote{{font-size:10px;line-height:1.4;margin-top:6px;max-width:660px}}
.tefnote.on{{color:#5C7A5C}} .tefnote.off{{color:#B22222;font-weight:600}} .tefnote.unk{{color:#8B6F47}}
.tc-status{{font-size:10.5px;font-weight:800;text-transform:uppercase;letter-spacing:.4px;border:2px solid;border-radius:6px;padding:6px 10px;text-align:center;width:150px;flex:0 0 150px;line-height:1.25}}
.tc-live{{display:flex;gap:1px;background:#F0E6D3}}
.lv{{background:#fff;padding:11px 18px;min-width:120px}}
.lv.grow{{flex:1;min-width:240px}}
.lvk{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.5px}}
.lvv{{font-size:22px;font-weight:800;font-variant-numeric:tabular-nums;margin-top:1px}}
.lvs{{font-size:10px;color:#8B6F47;margin-top:1px}}
.lvs2{{font-size:11.5px;color:#5C4A38;line-height:1.4;margin-top:2px}}
.up{{color:#1B7A43}} .dn{{color:#B22222}}
.pbar{{position:relative;height:22px;background:#F0E6D3;margin:0}}
.pbar-f{{height:100%;background:linear-gradient(90deg,#B22222,#8B1A1A)}}
.pbar-t{{position:absolute;left:10px;top:0;line-height:22px;font-size:10px;font-weight:700;color:#2C1A0A}}
.tc-body{{display:flex;gap:0;flex-wrap:wrap}}
.tc-rules{{flex:1.15;min-width:320px;padding:14px 18px;border-right:1px solid #F0E6D3}}
.tc-edge{{flex:1;min-width:280px;padding:14px 18px;background:#FCFAF6}}
.sech{{font-size:10px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:9px}}
.prow{{display:grid;grid-template-columns:1fr auto;gap:2px 12px;padding:7px 0;border-bottom:1px solid #F5EFE4;align-items:baseline}}
.pk{{font-size:11.5px;font-weight:700;color:#2C1A0A}}
.pv{{font-size:12px;font-weight:800;font-variant-numeric:tabular-nums;color:#2C1A0A;text-align:right}}
.pn{{grid-column:1/-1;font-size:10.5px;color:#8B6F47;line-height:1.45}}
.tgt{{margin-top:12px}}
.trow{{display:grid;grid-template-columns:1fr 70px 60px;gap:8px;padding:5px 8px;font-variant-numeric:tabular-nums;border-radius:4px}}
.trow:nth-child(even){{background:#F7F1E6}}
.trow.thit{{background:#E4F2E9;color:#1B7A43;font-weight:700}}
.tk{{font-size:11px}} .tv{{font-size:11px;font-weight:700;text-align:right}} .td{{font-size:11px;text-align:right;color:#8B6F47}}
.egrid{{display:flex;flex-wrap:wrap;gap:1px;background:#E8D5B0;border-radius:6px;overflow:hidden;margin-bottom:10px}}
.ecell{{flex:1;min-width:56px;background:#fff;padding:8px 5px;text-align:center}}
.eh{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.3px}}
.ev{{font-size:14px;font-weight:800;font-variant-numeric:tabular-nums;margin-top:2px}}
.es{{font-size:9px;color:#8B6F47;margin-top:1px}}
.enote{{font-size:10.5px;color:#5C4A38;line-height:1.5}}
.caveat{{font-size:10.5px;color:#7A5F45;line-height:1.5;margin-top:9px;padding:8px 10px;background:#FBF3E6;border-left:3px solid #C8A97A;border-radius:0 4px 4px 0}}
.foot-note{{font-size:11px;color:#8B6F47;margin-top:6px;line-height:1.55}}
.ladder{{border-top:2px solid #E8D5B0;background:#FBF7EF}}
.lad-title{{font-size:10px;font-weight:800;color:#5A7302;text-transform:uppercase;letter-spacing:.6px;padding:9px 18px 4px}}
.lad-cols{{display:flex;flex-wrap:wrap}}
.lad-col{{flex:1;min-width:210px;padding:2px 18px 10px;border-right:1px solid #F0E6D3}}
.lad-h{{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.4px;margin:4px 0 5px}}
.lad-h.up{{color:#1B7A43}} .lad-h.dn{{color:#B22222}}
.rung{{display:grid;grid-template-columns:38px 1fr 46px 62px;gap:7px;padding:3px 0;font-size:11.5px;font-variant-numeric:tabular-nums;align-items:baseline;border-bottom:1px solid #F5EFE4}}
.rw{{color:#8B6F47;font-weight:700}} .rl{{font-weight:800;color:#2C1A0A}} .rd{{text-align:right;font-weight:800}}
.rfill{{text-align:right;font-size:9px;color:#B0A084;white-space:nowrap}} .rfill.hit{{color:#1B7A43;font-weight:800}}
.rsh{{color:#8B6F47;font-weight:600;font-size:10px}}
.rd.up{{color:#1B7A43}} .rd.dn{{color:#B22222}}
.lad-stop{{margin-top:6px;font-size:11px;font-weight:800;color:#B22222}}
.lad-meta{{padding:8px 18px 11px;font-size:10.5px;color:#8B6F47;line-height:1.5;border-top:1px solid #F0E6D3}}
.prodhdr{{background:linear-gradient(135deg,#0d3b1e,#12592e);color:#fff;border-radius:10px;padding:16px 20px;margin:0 0 14px;display:flex;flex-wrap:wrap;gap:20px;align-items:baseline}}
.prodhdr .pt{{font-size:17px;font-weight:800;letter-spacing:.3px}} .prodhdr .pt b{{color:#8FE0AC}}
.prodhdr .pm{{font-size:12.5px}} .prodhdr .pm b{{font-size:16px;font-weight:800}}
.prodhdr .up{{color:#8FE0AC}} .prodhdr .dn{{color:#F5A9A0}}
"""

html = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Model Book</title>
<style>{LP_CSS}</style></head><body>
{chrome_hdr}
{nav_html}
{intraday_banner}
<div class="aq-stats">{stats}</div>
<div class="wrap">
  <div class="intro">The <b>Model Book</b> — every published AlphaQuery trade dossier, converted into a tracked position and <b>re-marked against price every build</b>. This is the <b>modeling &amp; on-deck</b> layer: signals running, waiting, or being evaluated. When you commit real capital to one, promote it to the <a href="production.html"><b>🟢 Production</b></a> book. Each card shows the entry (locked at the trigger-session close), the live mark and direction-adjusted P&amp;L, sessions-in-trade, and the <b>mechanical rails</b> from the note: targets, stops, time-stops and invalidation. Ratio spreads are dollar-neutral; a <b>short</b> ratio gains as the ratio falls. Each carries its <b>🪜 Take-It ladder</b>. Log actual fills in the <a href="blotter.html">📒 Blotter</a>. Marks are ~15-minute delayed intraday, locked to the close each night.</div>
  {cards_html}
  <div class="foot-note">Status logic is mechanical — the note's own rules applied to the live mark, not discretionary calls. This is the model layer; <b>Production</b> is where committed capital lives.</div>
</div>
{chrome_ftr}
</body></html>"""

out = WEB / "live_protocol.html"
out.write_text(html.replace("Live Trading Protocol", "Model Book"), encoding="utf-8")
print(f"Saved: {out}  ({len(html):,} bytes)  ·  {len(TRADES)} tracked trades")

# ── PRODUCTION list (committed money book) — rendered as the Production Blotter
#    after the blotter helpers are defined ─────────────────────────────────────
PROD_CFG = Path(__file__).parent / "production_list.json"
prod_meta = {}; PROD_NAV = 500000.0; prod_closed = []
if PROD_CFG.exists():
    try:
        _pc = json.loads(PROD_CFG.read_text(encoding="utf-8"))
        prod_meta = _pc.get("positions", {})
        PROD_NAV = float(_pc.get("nav", 500000) or 500000)
        prod_closed = _pc.get("closed", [])          # [{id,size,entry,exit,exit_px,pnl_usd?}] — realized track record
    except Exception:
        prod_meta = {}
prod_ids = [t["id"] for t in TRADES if t["id"] in prod_meta]

# ── manual live positions — long-vol / option structures the 20/30/30/20 ladder can't model ──
#   A straddle is long premium (both legs), so it's marked at its OPTION DEBIT, not the underlying.
#   Economics live in web/data/option_positions.json (single source of truth); the live option
#   MARK is refreshed by remark_options.py → web/data/option_marks.json. Appended to the AQI
#   Trading book's `live` list at emit; size/since come from prod_meta.
MANUAL_LIVE = []
try:
    MANUAL_LIVE = json.loads((WEB / "data" / "option_positions.json").read_text(encoding="utf-8"))
except Exception:
    MANUAL_LIVE = []
_OPT_MARKS = {}
try:
    _OPT_MARKS = json.loads((WEB / "data" / "option_marks.json").read_text(encoding="utf-8"))
except Exception:
    _OPT_MARKS = {}

def _prod_size_num(tid):
    s = str(prod_meta.get(tid, {}).get("size", "")).replace("%", "").strip()
    try:
        v = float(s)
        return int(v) if v == int(v) else v
    except Exception:
        return ""

# ═══ PORTFOLIO · Take-It Ladders page ════════════════════════════════════════
LAD_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}
a{color:#0052CC;text-decoration:none}
.wrap{max-width:1120px;margin:0 auto;padding:16px}
.intro{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 14px;max-width:1000px}
.lc{background:#fff;border:1px solid #E8D5B0;border-radius:8px;margin-bottom:14px;overflow:hidden}
.lc-h{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:12px 18px;background:#FBF7EF;border-bottom:1px solid #F0E6D3}
.dir{font-size:10px;font-weight:800;color:#fff;padding:3px 9px;border-radius:4px;letter-spacing:.3px}
.lc-t{font-size:14px;font-weight:800}
.lc-e{font-size:11px;color:#8B6F47;font-variant-numeric:tabular-nums;margin-left:auto}
.ladder{background:#fff}
.lad-title{font-size:10px;font-weight:800;color:#5A7302;text-transform:uppercase;letter-spacing:.6px;padding:9px 18px 4px}
.lad-cols{display:flex;flex-wrap:wrap}
.lad-col{flex:1;min-width:220px;padding:2px 18px 10px;border-right:1px solid #F0E6D3}
.lad-h{font-size:10px;font-weight:800;text-transform:uppercase;letter-spacing:.4px;margin:4px 0 5px}
.lad-h.up{color:#1B7A43} .lad-h.dn{color:#B22222}
.rung{display:grid;grid-template-columns:38px 1fr 46px 62px;gap:7px;padding:3px 0;font-size:12px;font-variant-numeric:tabular-nums;align-items:baseline;border-bottom:1px solid #F5EFE4}
.rw{color:#8B6F47;font-weight:700} .rl{font-weight:800;color:#2C1A0A} .rd{text-align:right;font-weight:800}
.rfill{text-align:right;font-size:9px;color:#B0A084;white-space:nowrap} .rfill.hit{color:#1B7A43;font-weight:800}
.rsh{color:#8B6F47;font-weight:600;font-size:10px}
.rd.up{color:#1B7A43} .rd.dn{color:#B22222}
.lad-stop{margin-top:6px;font-size:11px;font-weight:800;color:#B22222}
.lad-meta{padding:8px 18px 11px;font-size:10.5px;color:#8B6F47;line-height:1.5;border-top:1px solid #F0E6D3}
"""
lad_nav = _build_research_nav_html("PORTFOLIO", "Take-It Ladders")
lad_hdr = _aq_chrome_header("Take-It Ladders — Scaled-Exit Plans",
    f"The same scaled-exit strategy applied to every live trade: enter 100%, take 20/30/30/20 into strength, "
    f"mirror the loss-taker · {len(TRADES)} active · Updated {updated}")
lad_ftr = _aq_chrome_footer("Enter 100% within 2 sessions · profit rungs are scaled takes into strength · "
    "loss-taker mirrors the same distances on the downside, capped by the dossier hard stop · Not investment advice")
lad_blocks = ""
for t in TRADES:
    if not t.get("ladder"):
        continue                         # options structures have no scaled-stock ladder
    lad_blocks += (f'<div class="lc" style="border-left:5px solid {SC[t["scolor"]]}">'
                   f'<div class="lc-h"><span class="dir" style="background:{t["dcolor"]}">{t["dir"]}</span>'
                   f'<span class="lc-t">{t["title"]}</span>'
                   f'<span class="lc-e">entry {t["entry_lbl"]} · mark {t["cur_lbl"]} · {t["pnl"]:+.1f}% · s{t["sess"]}</span></div>'
                   f'{render_ladder(t)}</div>')
lad_html = (f'<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Alpha Query — Take-It Ladders</title><style>{LAD_CSS}</style></head><body>'
            f'{lad_hdr}{lad_nav}{intraday_banner}<div class="wrap">'
            f'<div class="intro"><b>This is the risk rule for the book</b> — every position exits via the <b>Take-It 20 / 30 / 30 / 20 scaled ladder, up AND down</b>, '
            f'backstopped by <b>a full downside hard stop at each trade\'s own trigger level, derived from its own study data</b> (not a flat account rule). '
            f'<b>Enter 100%</b> within two sessions, then <b>scale out 20 / 30 / 30 / 20</b> at rising profit deviations (the position\'s own targets / '
            f'percentage-of-historical-outcome levels). The <b>loss-taker mirrors those exact distances on the downside</b> — first take +4% &rarr; first cut -4% — '
            f'and the trade\'s data-derived <b>hard stop caps the mirror</b> (e.g. XLI/SPY +0.94% outside-bar high, MU the $804 flush low, PLTR the reversal-day low). '
            f'Levels recompute from the locked entry each build. Options structures (INTC, EEM collar, Macro-RV) and regime trades (MTUM, RVX) are defined-risk by '
            f'construction — their hard stop is the structure / regime-invalidation shown on the trade card, so they carry no price ladder here.</div>'
            f'{lad_blocks}</div>{lad_ftr}</body></html>')
(WEB / "ladders.html").write_text(lad_html, encoding="utf-8")
print(f"Saved: {WEB / 'ladders.html'}  ({len(lad_html):,} bytes)")

# ═══ PORTFOLIO · Blotter (editable, browser-saved, CSV in/out) ═══════════════
SIDE = {"aaplnvda": "Long", "soybean": "Long", "nvda65": "Long", "iwfiwd": "Short",
        "intc": "Short", "meta": "Long", "brkb": "Long", "rvxiwm": "Long", "eem": "Long", "macrodiv": "Short", "pltr": "Long", "xlispy": "Short", "mtum65": "Long", "mu": "Long", "nemgld": "Short", "cat": "Short", "panw": "Short", "usdjpy": "Long", "spcx": "Short", "tsla": "Long", "iwdisland": "Short", "xph": "Long", "spyrsp": "Long"}
SYMS_LBL = {"aaplnvda": "AAPL/NVDA", "soybean": "ZS (Soybeans)", "nvda65": "NVDA",
            "iwfiwd": "IWF/IWD", "intc": "INTC 103/85 put spread", "meta": "META (50% + retest)",
            "brkb": "BRK.B (reversal scale-in)", "rvxiwm": "IWM (RVX day-11 trigger)",
            "eem": "EEM (65d break · collared)", "macrodiv": "IWV 415/395 put + SHY call (macro RV)",
            "pltr": "PLTR (washout-reversal tactical)", "xlispy": "XLI/SPY (short ratio · clustered)",
            "mtum65": "MTUM (65d break · rising-MA)", "mu": "MU (65d reclaim · tactical)",
            "nemgld": "NEM/GLD (short ratio · outside-reversal)", "cat": "CAT (65d break short · sell stop &lt; $903)",
            "panw": "PANW 355/385 call spread (exhaustion fade)",
            "usdjpy": "USD/JPY 165/185 call spread (36yr breakout)",
            "spcx": "SPCX (IPO par-breach short)",
            "tsla": "TSLA (capitulation split · put+call spread)",
            "iwdisland": "IWD (island-top tail hedge)",
            "xph": "XPH (decade-base breakout)",
            "spyrsp": "SPY/RSP (breadth-shock snapback)"}
QTY = {"pltr": 75, "soybean": 5}           # actual filled positions / grain CONTRACTS (else blank for the user to fill)
FUT_MULT = {"soybean": 50.0, "corn": 50.0, "wheat": 50.0}   # grain futures: $50 per 1¢ point per contract (¼¢ tick = $12.50); price quoted in cents
FUT_TICK = {"soybean": 0.25, "corn": 0.25, "wheat": 0.25}   # ¼-cent tick — rung prices snap to 0/.25/.50/.75
FILL = {"pltr": 100, "brkb": 50}   # % of the intended position that is actually on (partial fills)
NOTE_X = {"pltr": " · full 8% position (75 sh)",
          "brkb": " · 50% filled — give back 30% of the FULL position (60% of the remaining) at the 1st profit rung (~$499), final 20% (balance) stopped just above entry (+0.25%)"}

def _hi_lo_since(t):
    """Running high / low of the position's instrument (or ratio) since the trigger."""
    tid = t["id"]
    pair = {"aaplnvda": ("AAPL", "NVDA"), "xlispy": ("XLI", "SPY"), "iwfiwd": ("IWF", "IWD"), "nemgld": ("NEM", "GLD"), "spyrsp": ("SPY", "RSP")}
    s = None
    if tid in pair:
        a, b = pair[tid]
        if a in CL.columns and b in CL.columns:
            s = (CL[a] / CL[b]).dropna()
    else:
        sm = {"mu": "MU", "pltr": "PLTR", "brkb": "BRK-B", "nvda65": "NVDA", "mtum65": "MTUM",
              "meta": "META", "intc": "INTC", "eem": "EEM", "cat": "CAT", "spcx": "SPCX", "tsla": "TSLA", "iwdisland": "IWD", "xph": "XPH"}
        if tid in sm and sm[tid] in CL.columns:
            s = CL[sm[tid]].dropna()
    if s is None or len(s) == 0:
        return (None, None)
    seg = s[s.index >= pd.Timestamp(t["trig"])]
    if len(seg) == 0:
        seg = s.iloc[-1:]
    return (round(float(seg.max()), 4), round(float(seg.min()), 4))

def _blotter_plan(t):
    """Default Take-It / give-back tranche ladder for a laddered trade (empty otherwise)."""
    L = t.get("ladder")
    if not L:
        return []
    e = t["entry"]; ds = L["dsign"]; devs = L["devs"]
    _tk = FUT_TICK.get(t["id"])                        # grain ¼¢ tick → rung prices snap to 0/.25/.50/.75
    def _snap(v): return round(round(v / _tk) * _tk, 4) if _tk else round(v, 4)
    def lv(dev): return _snap(e * (1 + ds * dev / 100.0))
    be = _snap(e * (1 + ds * 0.25 / 100.0))           # entry +0.25% on the profit side — the final-tranche stop
    if t["id"] == "brkb":                             # the user's worked example — 30% / 20% of the FULL position
        return [{"type": "gb", "w": 60, "lvl": lv(devs[0]), "done": False},   # 60% of remaining = 30% of full, at the 1st profit rung
                {"type": "be", "w": 100, "lvl": be, "done": False}]           # balance (40% of remaining = final 20% of full) stopped just above entry
    R1, R2, R3 = lv(devs[0]), lv(devs[1]), lv(devs[2])
    # weights are remaining-basis (like BRK.B) → 20 / 37.5 / 60 / balance resolves to a true 20/30/30/20 of the FULL position
    return [{"type": "tp", "w": 20,   "lvl": R1, "done": False},                   # take 20% of full @ R1 (up)
            {"type": "tp", "w": 37.5, "lvl": R2, "done": False},                   # take 30% of full @ R2 (up)  [37.5% of the 80% left]
            {"type": "gb", "w": 60,   "lvl": R1, "up": R3, "done": False},         # 3rd 30% of full: give back @ R1 on reversal, OR take @ R3  [60% of the 50% left]
            {"type": "be", "w": 100,  "lvl": be, "up": R3, "done": False}]         # final 20% of full: breakeven @ entry on reversal, OR take @ R3 (ends it)

RATIO_LEGS = {"aaplnvda": ("AAPL", "NVDA"), "xlispy": ("XLI", "SPY"), "iwfiwd": ("IWF", "IWD"), "nemgld": ("NEM", "GLD"), "spyrsp": ("SPY", "RSP")}

def _leg_price(sym):
    if sym in CL.columns and len(CL[sym].dropna()):
        return round(float(CL[sym].dropna().iloc[-1]), 2)
    return ""

def _blotter_legs(t, side):
    """Two-leg execution model for a ratio trade: short A / long B (or the reverse for a long ratio)."""
    if t["id"] not in RATIO_LEGS:
        return []
    a, b = RATIO_LEGS[t["id"]]
    if a not in CL.columns or b not in CL.columns:
        return []
    lb = "Long" if side == "Short" else "Short"          # leg B is the opposite side of leg A (= the position side)
    return [{"sym": a, "side": side, "live": _leg_price(a), "fills": []},
            {"sym": b, "side": lb,   "live": _leg_price(b), "fills": []}]

seed = []
marks = {}
def _attach_mfills(t, plan):
    """Non-destructive model overlay: stamp each plan tranche with the DATE its level was first crossed
    (close-based, at the rung price). Leaves `done` untouched — the blotter's Accept action books them."""
    s = _pos_series(t)
    if s is None or not len(s) or not plan:
        return
    L = t.get("ladder"); ds = L["dsign"] if L else 1
    post = s[s.index >= pd.Timestamp(t["trig"])]
    if not len(post):
        return
    for tr in plan:
        if tr.get("type") != "tp":                       # ONLY profit-takers fill cleanly "on the way";
            continue                                     # give-back/breakeven stops keep the live arm→return logic
        lvl = tr.get("lvl")
        if lvl is None:
            continue
        cond = (post >= lvl) if ds > 0 else (post <= lvl)   # profit direction
        h = post[cond]
        if len(h):
            tr["mfill"] = str(h.index[0].date())
    tp_dates = [tr["mfill"] for tr in plan if tr.get("type") == "tp" and tr.get("mfill")]
    gapped = {d for d in tp_dates if tp_dates.count(d) > 1}   # ≥2 rungs same day = price GAPPED through them
    for tr in plan:
        if tr.get("type") == "tp" and tr.get("mfill") in gapped:
            tr["mgap"] = True

for t in TRADES:
    if t.get("beta"):        # beta execution templates are not real positions — keep them off the blotter/marks
        continue
    hi, lo = _hi_lo_since(t)
    side = SIDE.get(t["id"], "Short" if (t.get("ladder") and t["ladder"]["dsign"] < 0) else "Long")
    _plan = _blotter_plan(t)
    _attach_mfills(t, _plan)                              # non-destructive: stamp each rung that was crossed with its DATE
    seed.append({
        "tid": t["id"],
        "sym": SYMS_LBL.get(t["id"], t["id"]), "side": side,
        "qty": QTY.get(t["id"], ""),
        "fillpct": (_prod_size_num(t["id"]) if t["id"] in prod_ids else FILL.get(t["id"], "")),
        "paid": round(t["entry"], 4), "live": round(t["cur"], 4),
        "din": str(pd.Timestamp(t["trig"]).date()), "sold": "", "dout": "",
        "hi": hi, "lo": lo, "ds": (-1 if side == "Short" else 1),
        "mult": FUT_MULT.get(t["id"], 1),                # grain futures: $50/¢ per contract; stocks: 1
        "plan": _plan, "legs": _blotter_legs(t, side),
        "note": t["title"] + NOTE_X.get(t["id"], ""),
    })
    marks[t["id"]] = {"live": round(t["cur"], 4), "hi": hi, "lo": lo}

# per-symbol last close, so two-leg ratio rows can mark each leg (XLI, SPY, …) in dollars
sym_marks = {c: round(float(CL[c].dropna().iloc[-1]), 4) for c in CL.columns if len(CL[c].dropna())}

# Live/updated marks feed — same-origin JSON the blotter overlays onto seeded rows
# (refreshed on every build: nightly + every-2h intraday). Keyed by trade id + per-symbol.
(WEB / "data").mkdir(exist_ok=True)
(WEB / "data" / "blotter_marks.json").write_text(
    json.dumps({"asof": updated, "provisional": bool(INTRADAY), "rows": marks, "syms": sym_marks}), encoding="utf-8")
print(f"Saved: {WEB / 'data' / 'blotter_marks.json'}  ({len(marks)} marks · {len(sym_marks)} syms · asof {updated})")
blot_nav = _build_research_nav_html("PORTFOLIO", "Blotter")
blot_hdr = _aq_chrome_header("Blotter — Positions &amp; P&amp;L",
    f"Your working trade blotter: log actual fills (price paid, sold, size) and see cost, proceeds &amp; P&amp;L · "
    f"saved in your browser · seeded with the {len(TRADES)} live-book trades · Updated {updated}")
blot_ftr = _aq_chrome_footer("Editable spreadsheet · saves to this browser (localStorage) · CSV import/export · "
    "P&amp;L is sign-adjusted for shorts · seed rows use each trade's signal-session entry — overwrite with your real fills · Not investment advice")
MAIN_CFG = {"key": "aq_blotter_v2", "navLock": None, "margin": 1, "cap": 10,
            "storm": False, "marks": "data/blotter_marks.json", "autofill": False}
blot_html = (BLOTTER_TMPL.replace("__HDR__", blot_hdr).replace("__NAV__", blot_nav)
             .replace("__BANNER__", intraday_banner).replace("__FTR__", blot_ftr)
             .replace("__STORMHDR__", "")
             .replace("__CFG__", json.dumps(MAIN_CFG))
             .replace("__SEED__", json.dumps(seed)).replace("__STAMP__", updated))
(WEB / "blotter.html").write_text(blot_html, encoding="utf-8")
print(f"Saved: {WEB / 'blotter.html'}  ({len(blot_html):,} bytes)")

# ═══ STORM Live Book — a 2nd, independent execution book seeded from the STORM top-10 ══
#     $125,000 account · 2× margin ($250,000 buying power) · positions sized to STORM weight.
STORM_ACCT, STORM_MARGIN = 125000, 2
STORM_BP = STORM_ACCT * STORM_MARGIN
_sb_path = WEB / "data" / "storm_book.json"
if _sb_path.exists():
    try:
        _sb = json.loads(_sb_path.read_text(encoding="utf-8"))
    except Exception:
        _sb = {"book": []}
    sbook = _sb.get("book", [])
    def _storm_plan(c):
        e = c["entry"]; ds = 1 if c["trade"] == "long" else -1
        devs = c.get("devs") or [2, 4, 6, 8]
        rows = [{"type": "tp", "w": w, "lvl": round(e * (1 + ds * d / 100.0), 4), "done": False}
                for w, d in zip([20, 30, 30], devs[:3])]
        rows.append({"type": "be", "w": 100, "lvl": round(float(c["stop"]), 4), "done": False})   # balance → the STORM hard stop
        return rows
    storm_seed = []
    for c in sbook:
        e = c["entry"]; side = "Long" if c["trade"] == "long" else "Short"
        tgt_sh = int(round(c["wt"] / 100.0 * STORM_BP / e)) if e else ""
        edge = f"{c['m21']:+.1f}% 21d" if c.get("m21") is not None else "—"
        srcs = "+".join(c.get("srcs", [])) or "storm"
        storm_seed.append({
            "tid": c["ticker"], "sym": c["inst"], "side": side,
            "qty": tgt_sh, "fillpct": "",
            "paid": e, "live": c.get("px", e),
            "din": "", "sold": "", "dout": "",
            "hi": None, "lo": None, "ds": (-1 if side == "Short" else 1),
            "plan": _storm_plan(c), "legs": [], "archived": False,
            "note": f"#{c['rank']} STORM · wt {c['wt']}% · score {c['score']} · {edge} · target {tgt_sh} sh · [{srcs}]",
        })
    # STORM ranking header (always the current top-10 — informational, above the execution table)
    def _srow(c):
        e = c["entry"]; side = "L" if c["trade"] == "long" else "S"
        sc = "#1B7A43" if c["trade"] == "long" else "#B22222"
        tgt = int(round(c["wt"] / 100.0 * STORM_BP / e)) if e else 0
        tgt_usd = c["wt"] / 100.0 * STORM_BP
        edge = f"{c['m21']:+.1f}%" if c.get("m21") is not None else "—"
        pf = (lambda v: f"${v:,.2f}") if e >= 10 else (lambda v: f"{v:.3f}")
        return (f'<tr><td class="sr-rk">{c["rank"]}</td><td class="sr-nm">{c["inst"]}</td>'
                f'<td style="color:{sc};font-weight:800">{side}</td><td class="sr-wt">{c["wt"]}%</td>'
                f'<td>{c["score"]}</td><td style="color:{"#1B7A43" if (c.get("m21") or 0)>=0 else "#B22222"}">{edge}</td>'
                f'<td>{tgt}</td><td>${tgt_usd:,.0f}</td><td>{pf(e)}</td><td>{pf(c["t1"])}</td>'
                f'<td>{pf(c["t2"])}</td><td style="color:#B22222">{pf(c["stop"])}</td></tr>')
    storm_rows_html = "".join(_srow(c) for c in sbook)
    stormhdr = (
        '<div class="stormhdr">'
        f'<div class="sh-cap"><span>◆ <b>STORM Live Book</b></span>'
        f'<span>Account <b>${STORM_ACCT:,}</b></span><span>Margin <b>{STORM_MARGIN}×</b></span>'
        f'<span>Buying power <b>${STORM_BP:,}</b></span>'
        f'<span>{_sb.get("n_long",0)}L / {_sb.get("n_short",0)}S · wtd 21d edge <b>{_sb.get("w_edge",0):+.1f}%</b> · wtd win <b>{_sb.get("w_win",0):.0f}%</b></span></div>'
        '<div style="overflow-x:auto"><table class="srank"><thead><tr>'
        '<th>#</th><th class="sr-nm">Name</th><th>Side</th><th>Wt</th><th>STORM</th><th>21d</th>'
        '<th>Tgt sh</th><th>Tgt $</th><th>Entry</th><th>T1</th><th>T2</th><th>Stop</th>'
        f'</tr></thead><tbody>{storm_rows_html}</tbody></table></div>'
        '<div class="sh-note">Rankings re-rank every build (conviction-weighted to 100% of buying power). '
        'The table above is the current model book; the execution rows below are <b>yours</b> — seeded at target size, '
        'then log your real fills. Names that drop out of the top-10 stay in your book until you archive them.</div></div>')
    STORM_CFG = {"key": "aq_storm_blotter_v1", "navLock": STORM_ACCT, "margin": STORM_MARGIN,
                 "cap": 25, "storm": True, "marks": "data/storm_book.json", "autofill": True}
    storm_nav = _build_research_nav_html("PORTFOLIO", "STORM Live Book")
    storm_hdr = _aq_chrome_header("STORM Live Book — Execution",
        f"A dedicated execution book for the STORM top-10 · ${STORM_ACCT:,} account · {STORM_MARGIN}× margin "
        f"(${STORM_BP:,} buying power) · positions sized to STORM weight · saved in your browser · Updated {updated}")
    storm_ftr = _aq_chrome_footer("Independent from the main blotter (separate local storage) · seeded from the live STORM rankings · "
        "sizes are model targets — log your real fills · Not investment advice")
    storm_html = (BLOTTER_TMPL.replace("__HDR__", storm_hdr).replace("__NAV__", storm_nav)
                  .replace("__BANNER__", intraday_banner).replace("__FTR__", storm_ftr)
                  .replace("__STORMHDR__", stormhdr)
                  .replace("__CFG__", json.dumps(STORM_CFG))
                  .replace("__SEED__", json.dumps(storm_seed)).replace("__STAMP__", updated))
    (WEB / "storm_blotter.html").write_text(storm_html, encoding="utf-8")
    print(f"Saved: {WEB / 'storm_blotter.html'}  ({len(storm_html):,} bytes · {len(storm_seed)} STORM names)")
else:
    print("STORM Live Book skipped — web/data/storm_book.json not found (run storm_book.py first)")

# ═══ PORTFOLIO · PRODUCTION BLOTTER — committed trades, marked to your real fills ══
#     Shares the main blotter's fills store (aq_blotter_v2) but shows only promoted
#     trades (CFG.prodOnly). The money book — real avg entry / realized / open P&L.
prod_trades = [t for t in TRADES if t["id"] in prod_ids]
FUT_IDS = set(FUT_MULT.keys())
def _mech_pnl(t):
    """Mechanically EXECUTE the peak-reverse 20/30/30/20 ladder along the daily-close path and return the
    running $ P&L (realized + open). Takes profits at rungs on the way up; on a reversal gives back the 3rd
    tranche at R1 and closes the balance at breakeven; a close through the hard stop shuts the whole position
    at the stop. Returns (daily_$series, realized_$, open_$, closed, pv, is_fut)."""
    L = t.get("ladder"); s = _pos_series(t)
    if not L or s is None or not len(s):
        return None
    tid = t["id"]; e = float(t["entry"]); ds = L["dsign"]; devs = L["devs"]; stopdev = L.get("stop")
    post = s[s.index >= pd.Timestamp(t["trig"])].dropna()
    if not len(post) or e == 0:
        return None
    R = [e * (1 + ds * d / 100.0) for d in devs]
    be = e * (1 + ds * 0.25 / 100.0)
    stoplvl = e * (1 - ds * stopdev / 100.0) if stopdev else None
    _tk = FUT_TICK.get(tid)                                   # grain ¼¢ tick — match the blotter plan's snapped rungs
    if _tk:
        R = [round(round(r / _tk) * _tk, 4) for r in R]
        be = round(round(be / _tk) * _tk, 4)
        if stoplvl is not None: stoplvl = round(round(stoplvl / _tk) * _tk, 4)
    mid_r1r2 = R[0] + 0.5 * (R[1] - R[0])                    # halfway from R1 (20 exit) to R2 (30 exit)
    if _tk: mid_r1r2 = round(round(mid_r1r2 / _tk) * _tk, 4)
    exhaust = bool(L.get("exhaust", True))                   # protective exhaustion-out — ON book-wide (set exhaust=False on a ladder to opt out)
    is_fut = tid in FUT_MULT
    if is_fut:
        pv = float(QTY.get(tid, 0) or 0) * FUT_MULT[tid]
    else:
        sz = _prod_size_num(tid); size_usd = (sz / 100.0 * PROD_NAV) if isinstance(sz, (int, float)) and sz else 0.0
        pv = size_usd / e if e else 0.0
    W = [0.20, 0.30, 0.30, 0.20]
    units = float(QTY.get(tid, 0) or 0) if is_fut else pv     # contracts (grains) or shares (stocks; pv=size_usd/e)
    taken = [False] * 4; armed = False; openf = 1.0; realized = 0.0; closed = False; out = []; events = []
    peak = e                                                 # running favorable extreme (for the exhaustion-out)
    def fav(p, lvl): return ds * (p - lvl) >= 0
    def fire(dt, lvl, frac, kind):
        nonlocal realized, openf
        realized += frac * (lvl - e) * pv * ds; openf -= frac
        events.append({"dt": str(pd.Timestamp(dt).date()), "px": float(lvl), "frac": frac, "kind": kind})
    for dt, p in post.items():
        p = float(p)
        if closed:
            out.append(realized); continue
        if stoplvl is not None and ds * (p - stoplvl) <= 0:
            fire(dt, stoplvl, openf, "stop"); closed = True; out.append(realized); continue
        if ds * (p - peak) > 0: peak = p                                # track the favorable extreme reached
        if not taken[0] and fav(p, R[0]): fire(dt, R[0], W[0], "take"); taken[0] = True
        if not taken[1] and fav(p, R[1]): fire(dt, R[1], W[1], "take"); taken[1] = True
        if fav(p, R[0]): armed = True                                   # in profit (crossed R1)
        # exhaustion-out: R1 taken, R2 NOT reached, price ran ≥50% of the way to R2 then fell back to R1 → sell the balance at R1
        if exhaust and taken[0] and not taken[1] and ds * (peak - mid_r1r2) >= 0 and ds * (p - R[0]) <= 0:
            fire(dt, R[0], openf, "exhaust"); closed = True; out.append(realized); continue
        if not taken[2]:
            if fav(p, R[2]): fire(dt, R[2], W[2], "take"); taken[2] = True
            elif taken[1] and ds * (p - R[0]) <= 0: fire(dt, R[0], W[2], "giveback"); taken[2] = True   # give-back only AFTER R2 taken
        if not taken[3]:
            if fav(p, R[2]): fire(dt, R[2], W[3], "take"); taken[3] = True
            elif armed and ds * (p - be) <= 0:                          # breakeven catch-all once in profit & reversed
                fire(dt, be, openf, "breakeven"); closed = True
        out.append(realized + openf * (p - e) * pv * ds)
    if tid in RETIRED and not closed:                            # force-retire to the Library; book any open balance at the last close
        rpx = float(post.iloc[-1])
        if openf > 0:                                            # still-open size → close it at the mark
            realized += openf * (rpx - e) * pv * ds
            events.append({"dt": RETIRED[tid]["dt"], "px": rpx, "frac": openf, "kind": "retire"})
            openf = 0.0
        closed = True                                           # already flat (rungs took 100%) → just file it as complete
        if out: out[-1] = realized
    cur = float(post.iloc[-1])
    return (pd.Series(out, index=post.index), realized, openf * (cur - e) * pv * ds, closed, pv, is_fut, events, units, e, openf)
_MECH = {t["id"]: _mech_pnl(t) for t in prod_trades}          # cache: run the ladder once per production trade
def _psize(tid):
    s = str(prod_meta.get(tid, {}).get("size", "")).replace("%", "").strip()
    try: return float(s)
    except Exception: return None
_pexpo = sum(v for v in (_psize(t["id"]) for t in prod_trades) if v is not None)
_KL = {"take": "take", "giveback": "give-back R1", "breakeven": "breakeven", "stop": "stop", "exhaust": "exhaustion-out @ R1", "retire": "retired (manual close)"}
def _fills_cell(events):
    if not events:
        return '<span style="color:#8FE0AC;opacity:.55">— no rungs hit yet</span>'
    parts = []
    for ev in events:
        col = "#8FE0AC" if ev["kind"] in ("take", "giveback") else "#F5DEB3"
        parts.append(f'<span style="color:{col}"><b>{round(ev["frac"]*100)}%</b> {_KL.get(ev["kind"], ev["kind"])} @ {ev["px"]:,.2f} '
                     f'<span style="opacity:.6">{ev["dt"][5:]}</span></span>')
    return ' &nbsp;·&nbsp; '.join(parts)
def _prow_live(t, mp):
    m = prod_meta.get(t["id"], {}); side = SIDE.get(t["id"], "Long")
    sc = "#8FE0AC" if side == "Long" else "#F5A9A0"
    _, realized, open_usd, closed, pv, is_fut, events, units, e0, openf = mp
    total = realized + open_usd; tc = "#8FE0AC" if total >= 0 else "#F5A9A0"
    return (f'<tr><td class="sr-nm">{SYMS_LBL.get(t["id"], t["id"])}</td>'
            f'<td style="color:{sc};font-weight:800">{side}</td>'
            f'<td class="sr-wt">{m.get("size", "—") or "—"}</td>'
            f'<td>{t["entry_lbl"]}</td><td>{t["cur_lbl"]}</td>'
            f'<td style="font-size:10.5px;line-height:1.5">{_fills_cell(events)}</td>'
            f'<td style="text-align:right"><b>{round(openf*100)}%</b></td>'
            f'<td style="color:{tc};font-weight:800;text-align:right">${total:,.0f}</td></tr>')
def _prow_lib(t, mp):
    side = SIDE.get(t["id"], "Long"); sc = "#8FE0AC" if side == "Long" else "#F5A9A0"
    if not mp:                                                   # no mechanical P&L (FX / options proxy) — retired to Library by hand
        return (f'<tr><td class="sr-nm">{SYMS_LBL.get(t["id"], t["id"])}</td>'
                f'<td style="color:{sc};font-weight:800">{side}</td><td>{t["entry_lbl"]}</td>'
                f'<td style="font-size:10.5px;line-height:1.5"><span style="color:#F5DEB3">retired to Library · manual close (no ladder P&amp;L)</span></td>'
                f'<td style="text-align:right;color:#8B6F47">—</td>'
                f'<td style="text-align:center"><b style="color:#F5A9A0">✕ CLOSED</b></td></tr>')
    _, realized, open_usd, closed, pv, is_fut, events, units, e0, openf = mp
    tc = "#8FE0AC" if realized >= 0 else "#F5A9A0"
    return (f'<tr><td class="sr-nm">{SYMS_LBL.get(t["id"], t["id"])}</td>'
            f'<td style="color:{sc};font-weight:800">{side}</td>'
            f'<td>{t["entry_lbl"]}</td>'
            f'<td style="font-size:10.5px;line-height:1.5">{_fills_cell(events)}</td>'
            f'<td style="color:{tc};font-weight:800;text-align:right">${realized:,.0f}</td>'
            f'<td style="text-align:center"><b style="color:#F5A9A0">✕ CLOSED</b></td></tr>')
def _is_lib(t):                                                  # filed to Library if retired OR the ladder closed it 100%
    return t["id"] in RETIRED or (_MECH.get(t["id"]) and _MECH[t["id"]][3])
live_trades = [t for t in prod_trades if not _is_lib(t)]
lib_trades = [t for t in prod_trades if _is_lib(t)]
live_html = "".join(_prow_live(t, _MECH[t["id"]]) for t in live_trades if _MECH.get(t["id"]))
lib_html = "".join(_prow_lib(t, _MECH.get(t["id"])) for t in lib_trades)
_book_pnl = sum((mp[1] + (0.0 if mp[3] else mp[2])) for mp in (_MECH.get(t["id"]) for t in prod_trades) if mp)
prodhdr = (
    '<div class="stormhdr" style="border-top-color:#1B7A43">'
    f'<div class="sh-cap"><span>🟢 <b>PRODUCTION</b> · the live money book</span>'
    f'<span>Live <b>{len(live_trades)}</b> · Completed <b>{len(lib_trades)}</b></span>'
    f'<span>Committed <b>{_pexpo:.0f}%</b> of NAV</span>'
    f'<span>Book P&amp;L <b class="{"up" if _book_pnl >= 0 else "dn"}">${_book_pnl:,.0f}</b> (ladder-executed)</span></div>'
    + ('<div style="overflow-x:auto"><table class="srank"><thead><tr>'
       '<th class="sr-nm">Position</th><th>Side</th><th>Committed</th><th>Entry</th><th>Mark</th><th class="sr-nm">Fills (ladder-executed)</th><th>Open</th><th>$ P&amp;L</th>'
       f'</tr></thead><tbody>{live_html}</tbody></table></div>' if live_trades else
       '<div class="sh-note" style="padding:8px 0">No open positions.</div>')
    + (f'<div class="sh-note" style="margin-top:10px"><b>📚 Completed — Library</b> (exited 100%, moved out of the live book):</div>'
       '<div style="overflow-x:auto"><table class="srank"><thead><tr>'
       '<th class="sr-nm">Position</th><th>Side</th><th>Entry</th><th class="sr-nm">Fills (full exit path)</th><th>Realized</th><th>Status</th>'
       f'</tr></thead><tbody>{lib_html}</tbody></table></div>' if lib_trades else '')
    + '<div class="sh-note"><b>Ladder-executed, mechanically.</b> Each rung is filled at its level on the date it was crossed (take-profit on the way up; on a reversal the 3rd tranche gives back at R1 and the balance closes at breakeven; a stop-through closes it all). <b>Exhaustion-out (book-wide):</b> after the 20% take at R1, if price runs ≥50% of the way to R2 then rolls back to the R1 exit without ever tagging R2, the balance sells at R1 — a protective out that locks the R1 gain. When a position exits 100% it drops to the <b>Completed / Library</b> above with its result locked. The editable <a href="blotter.html">Blotter</a> below is for logging your own real fills.</div></div>')
# Production seed — pre-loaded with the MECHANICAL fills (entry + each executed rung), so the blotter's
# realized/open P&L IS the ladder execution. Read-only + re-seeded every build → always current.
prod_seed = []
for r in seed:
    if r["tid"] not in prod_ids:
        continue
    row = dict(r)
    mp = _MECH.get(r["tid"])
    if mp:
        _series, _real, _open, _closed, _pv, _isfut, _events, _units, _e0, _openf = mp
        fills = [{"k": "in", "px": round(_e0, 4), "qty": round(_units, 4), "dt": r["din"]}]
        for ev in _events:
            fills.append({"k": "out", "px": round(ev["px"], 4), "qty": round(ev["frac"] * _units, 4), "dt": ev["dt"]})
        row["fills"] = fills
        row["qty"] = round(_units, 4)
        row["archived"] = bool(_closed)
    prod_seed.append(row)
PROD_BCFG = {"key": "aq_prod_v1", "navLock": None, "margin": 1, "cap": 10, "readonly": True,
             "storm": False, "marks": "data/blotter_marks.json", "autofill": False, "prodOnly": prod_ids}
prod_nav = _build_research_nav_html("PORTFOLIO", "🟢 Production")
prod_bhdr = _aq_chrome_header("Production Blotter — the live money book",
    f"Your committed positions, marked to your real fills · {len(prod_trades)} live · log entries &amp; exits for real avg entry &amp; P&amp;L, "
    f"with the take/cut plan &amp; execution timeline · Updated {updated}")
prod_bftr = _aq_chrome_footer("Only promoted trades appear here · shares the main blotter's fills store · promote/retire with "
    "python promote.py &lt;id&gt; · Not investment advice")
prod_html = (BLOTTER_TMPL.replace("__HDR__", prod_bhdr).replace("__NAV__", prod_nav)
             .replace("__BANNER__", intraday_banner).replace("__FTR__", prod_bftr)
             .replace("__STORMHDR__", prodhdr)
             .replace("__CFG__", json.dumps(PROD_BCFG))
             .replace("__SEED__", json.dumps(prod_seed)).replace("__STAMP__", updated))
(WEB / "production.html").write_text(prod_html, encoding="utf-8")
print(f"Saved: {WEB / 'production.html'}  ({len(prod_html):,} bytes · {len(prod_trades)} PRODUCTION positions)")

# ═══ Production P&L — dollar equity curve (rebuilds every build; from each position's entry) ═══
import plotly.graph_objects as go
import plotly.io as pio
OPT_IDS = {"panw", "tsla", "usdjpy", "intc", "macrodiv"}          # options — $ P&L PROXIED off the underlying

def _mech_pnl_DEAD(t):   # (superseded — the live _mech_pnl is hoisted above the production section; kept dead to avoid churn)
    L = t.get("ladder"); s = _pos_series(t)
    if not L or s is None or not len(s):
        return None
    tid = t["id"]; e = float(t["entry"]); ds = L["dsign"]; devs = L["devs"]; stopdev = L.get("stop")
    post = s[s.index >= pd.Timestamp(t["trig"])].dropna()
    if not len(post) or e == 0:
        return None
    R = [e * (1 + ds * d / 100.0) for d in devs]                  # profit rungs (favorable dir)
    be = e * (1 + ds * 0.25 / 100.0)                              # breakeven (+0.25% profit side)
    stoplvl = e * (1 - ds * stopdev / 100.0) if stopdev else None
    is_fut = tid in FUT_MULT
    if is_fut:
        pv = float(QTY.get(tid, 0) or 0) * FUT_MULT[tid]          # $ per 1.0 price-point (contracts × $50/¢)
    else:
        sz = _prod_size_num(tid); size_usd = (sz / 100.0 * PROD_NAV) if isinstance(sz, (int, float)) and sz else 0.0
        pv = size_usd / e if e else 0.0
    W = [0.20, 0.30, 0.30, 0.20]
    def fav(p, lvl): return ds * (p - lvl) >= 0                   # p reached lvl in the favorable direction
    taken = [False] * 4; armed = False; openf = 1.0; realized = 0.0; closed = False
    out = []
    for p in post.values:
        p = float(p)
        if closed:
            out.append(realized); continue
        if stoplvl is not None and ds * (p - stoplvl) <= 0:       # hard stop — close everything at the stop
            realized += openf * (stoplvl - e) * pv * ds; openf = 0.0; closed = True; out.append(realized); continue
        if not taken[0] and fav(p, R[0]): realized += W[0] * (R[0] - e) * pv * ds; openf -= W[0]; taken[0] = True
        if not taken[1] and fav(p, R[1]): realized += W[1] * (R[1] - e) * pv * ds; openf -= W[1]; taken[1] = True
        if fav(p, R[0]): armed = True
        if not taken[2]:                                          # 3rd 30%: take @ R3 (up) or give back @ R1 (return)
            if fav(p, R[2]): realized += W[2] * (R[2] - e) * pv * ds; openf -= W[2]; taken[2] = True
            elif armed and ds * (p - R[0]) <= 0: realized += W[2] * (R[0] - e) * pv * ds; openf -= W[2]; taken[2] = True
        if not taken[3]:                                          # final 20% + catch-all: take @ R3 (up) or breakeven close-all
            if fav(p, R[2]): realized += W[3] * (R[2] - e) * pv * ds; openf -= W[3]; taken[3] = True
            elif armed and ds * (p - be) <= 0:
                realized += openf * (be - e) * pv * ds; openf = 0.0; taken[3] = True; closed = True
        out.append(realized + openf * (p - e) * pv * ds)
    cur = float(post.iloc[-1])
    open_usd = openf * (cur - e) * pv * ds
    return (pd.Series(out, index=post.index), realized, open_usd, closed, pv, is_fut)

pnl_series = {}; contrib = []
for t in TRADES:
    tid = t["id"]
    if tid not in prod_meta:
        continue
    r = _MECH.get(tid)
    if r is None:
        continue
    series, realized, open_usd, closed, pv, is_fut = r[0], r[1], r[2], r[3], r[4], r[5]
    sz2 = (float(QTY.get(tid, 0) or 0) if is_fut else _prod_size_num(tid) / 100.0 * PROD_NAV)
    pnl_series[tid] = series
    contrib.append((tid, SYMS_LBL.get(tid, tid), sz2, float(series.iloc[-1]), tid in OPT_IDS, is_fut, realized, open_usd, closed))

if pnl_series:
    idx = pd.DatetimeIndex(sorted(set().union(*[set(p.index) for p in pnl_series.values()])))
    idx = idx[idx <= asof]
    port = pd.Series(0.0, index=idx)
    for p in pnl_series.values():
        port = port + p.reindex(idx).ffill().fillna(0.0)
    closed_realized = sum(float(c.get("pnl_usd", 0) or 0) for c in prod_closed)   # v1: 0 (no closed prod yet)
    port = port + closed_realized
    cur = float(port.iloc[-1]); mdd = float((port - port.cummax()).min())
    dchg = port.diff(); best = float(dchg.max()) if len(dchg) > 1 else 0.0; worst = float(dchg.min()) if len(dchg) > 1 else 0.0
    committed = sum(c[2] for c in contrib if not c[5])          # $ committed (futures store contracts, not $)
    line_c = "#1B7A43" if cur >= 0 else "#B22222"
    xs = [d.strftime("%Y-%m-%d") for d in port.index]; ys = [round(float(v), 0) for v in port.values]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", line=dict(color=line_c, width=2.5),
        fill="tozeroy", fillcolor=("rgba(27,122,67,0.10)" if cur >= 0 else "rgba(178,34,34,0.10)"),
        name="Cumulative $ P&L", hovertemplate="%{x}<br>$%{y:,.0f}<extra></extra>"))
    fig.add_hline(y=0, line_color="#8B6F47", line_width=1)
    fig.add_trace(go.Scatter(x=[xs[-1]], y=[ys[-1]], mode="markers+text", marker=dict(color=line_c, size=11),
        text=[f"  ${cur:,.0f}"], textposition="middle right", textfont=dict(color=line_c, size=13), showlegend=False))
    fig.update_layout(height=430, margin=dict(l=64, r=30, t=16, b=40), hovermode="x unified", showlegend=False,
        yaxis=dict(title="Cumulative $ P&L", tickprefix="$", tickformat=",.0f", zeroline=False),
        xaxis=dict(title=""), plot_bgcolor="#FFFFFF", paper_bgcolor="#FFFFFF", font=dict(family="Inter", size=12))
    chart_div = pio.to_html(fig, full_html=False, include_plotlyjs=False, config=dict(displayModeBar=False, responsive=True))

    # ── data export for the standalone AQI Trading terminal (separate site) ──
    def _fills_json(events):
        return [{"pct": round(ev["frac"] * 100), "kind": ev["kind"], "px": round(ev["px"], 4), "dt": ev["dt"]} for ev in events]
    def _kind_of(tid):
        if tid in FUT_IDS: return "futures"
        if tid in OPT_IDS: return "options"
        if tid in RATIO_LEGS: return "ratio"
        return "equity"
    def _pos_json(t, mp):
        _, realized, open_usd, closed, pv, is_fut, events, units, e0, openf = mp
        return {"sym": SYMS_LBL.get(t["id"], t["id"]), "side": SIDE.get(t["id"], "Long"),
                "kind": _kind_of(t["id"]),
                "size": prod_meta.get(t["id"], {}).get("size", "") or "", "entry": t.get("entry_lbl", ""),
                "mark": t.get("cur_lbl", ""), "open_pct": round(openf * 100),
                "pnl": round(realized + (0.0 if closed else open_usd)), "realized": round(realized),
                "fills": _fills_json(events), "since": prod_meta.get(t["id"], {}).get("since", "")}
    _live_j = [_pos_json(t, _MECH[t["id"]]) for t in live_trades if _MECH.get(t["id"])]
    for m in MANUAL_LIVE:                                       # long-vol / option structures marked at premium
        meta = prod_meta.get(m["id"], {}); mk = _OPT_MARKS.get(m["id"], {})
        pk = mk.get("premium_kind", m.get("premium_kind", "debit"))
        entry_p = float(mk.get("entry", m.get("entry_prem", m.get("entry_debit", 0))))   # re-struck entry (Mon open) overrides spec
        mark_p = float(mk.get("mark", entry_p))                      # live mark (falls back to entry → flat)
        _has = ("contracts" in m and m.get("contracts") is not None) or ("shares" in m and m.get("shares") is not None)
        units = max(int(m.get("contracts") or 0), int(m.get("shares") or 0)) if _has else 1   # 2026-09-28: an EMPTY open position (0 ct / 0 sh) is worth 0 -
        # the old `or 1` valued a 0-lot cotton placeholder (entry 0) as 1 contract = +$41,450 of phantom P&L
        mult = float(mk.get("mult") or m.get("mult") or 100)   # float: some contracts have fractional mult (e.g. ALSI 0.621/pt)
        pnl = round(((entry_p - mark_p) if pk == "credit" else (mark_p - entry_p)) * mult * units)   # credit/short: decay; debit: (mark−paid)
        _rlz = round(float(m.get("realized", 0)))                    # booked realized from ladder cuts (e.g. QQQ L1 partial cover)
        struct = m.get("structure", ""); kind = "index" if struct in ("short_index", "long_equity") else "options"
        suf = "" if struct in ("short_index", "long_equity") else (" cr" if pk == "credit" else " db")
        entry_dt = mk.get("entry_dt", m.get("open_dt", "")); asof_mk = mk.get("asof", "")
        _stat = m.get("status")                                  # explicit override: "filled" (live now) / "pending" (staged)
        _pend = False if _stat == "filled" else (True if _stat == "pending" else (entry_dt == m.get("open_dt", "")))
        _cl = bool(m.get("closed"))                              # closed → no open exposure: pnl is realized only, open_pnl 0
        if _cl: pnl = 0                                          # units falls back to 1 when contracts/shares are 0 — kill the phantom mark
        _live_j.append({"id": m["id"], "sym": m["sym"], "side": m.get("side", "Long"), "kind": kind,
                        "size": meta.get("size", "") or "", "entry": f"${entry_p:.2f}{suf}", "mark": f"${mark_p:.2f}",
                        "open_pct": 0 if _cl else round(100 * units / max(1, int(m.get("orig_qty") or units))), "pnl": pnl + _rlz, "open_pnl": pnl, "realized": _rlz,
                        "fills": [{"pct": 100, "kind": "open", "px": round(entry_p, 2), "dt": entry_dt}],
                        "since": meta.get("since", ""), "manual": True,
                        "closed": bool(m.get("closed")),         # fully exited — books realized, drops from ladder/open
                        "tp_fired": m.get("tp_fired", []), "cl_fired": m.get("cl_fired", []),   # auto-ladder executed rungs
                        "pending": (_pend and not _cl),          # staged (working order) vs filled/live — a CLOSED trade is never a working order
                        "note": m.get("note", "") + (f" · marked {asof_mk}" if asof_mk else "")})
    _lib_j = []
    for t in lib_trades:
        mp = _MECH.get(t["id"])
        if mp: _lib_j.append(_pos_json(t, mp))
        else:  _lib_j.append({"sym": SYMS_LBL.get(t["id"], t["id"]), "side": SIDE.get(t["id"], "Long"),
                              "kind": _kind_of(t["id"]),
                              "size": prod_meta.get(t["id"], {}).get("size", "") or "", "entry": t.get("entry_lbl", ""),
                              "mark": t.get("cur_lbl", ""), "open_pct": 0, "pnl": None, "realized": None,
                              "fills": [{"pct": 100, "kind": "retire", "px": 0, "dt": ""}],
                              "since": prod_meta.get(t["id"], {}).get("since", ""), "manual": True})
    _lr = [round(_MECH[t["id"]][1]) for t in lib_trades if _MECH.get(t["id"])]
    _nwin = sum(1 for v in _lr if v > 0); _nloss = sum(1 for v in _lr if v < 0)
    def _sizenum(s):
        try: return float(str(s).replace("%", "").strip())
        except Exception: return 0.0
    _long = round(sum(_sizenum(p["size"]) for p in _live_j if p["side"] == "Long"), 1)
    _short = round(sum(_sizenum(p["size"]) for p in _live_j if p["side"] == "Short"), 1)
    _committed_live = round(_long + _short, 1)                  # gross capital committed (% of NAV)
    _bykind = {}
    for p in _live_j:
        _bykind[p["kind"]] = _bykind.get(p["kind"], 0) + 1
    trading_book = {
        "asof": updated, "nav": PROD_NAV, "curve": {"x": xs, "y": ys},
        "stats": {"total": round(cur), "book_pnl": round(_book_pnl), "mdd": round(mdd),
                  "best": round(best), "worst": round(worst),
                  "committed_pct": _committed_live, "gross_pct": _committed_live,
                  "net_pct": round(_long - _short, 1), "long_pct": _long, "short_pct": _short,
                  "n_long": sum(1 for p in _live_j if p["side"] == "Long"),
                  "n_short": sum(1 for p in _live_j if p["side"] == "Short"),
                  "by_kind": _bykind,
                  "n_live": len(_live_j), "n_lib": len(lib_trades), "n_win": _nwin, "n_loss": _nloss,
                  "win_rate": round(_nwin / (_nwin + _nloss) * 100) if (_nwin + _nloss) else None},
        "live": _live_j, "library": _lib_j}
    (WEB / "data" / "trading_book.json").write_text(json.dumps(trading_book), encoding="utf-8")
    print(f"Saved: trading_book.json · {len(_live_j)} live · {len(lib_trades)} library · ${cur:,.0f} total")

    # ── today-forward live P&L curve: snapshot the live book's OPEN P&L each build ──
    _lc_path = WEB / "data" / "live_curve.json"
    try: _lc = json.loads(_lc_path.read_text(encoding="utf-8"))
    except Exception: _lc = []
    if not _lc:                                          # seed the day-open anchor at $0 so the curve renders from the go-live
        _lc.append({"t": pd.Timestamp.now().strftime("%Y-%m-%d") + " 09:58", "pnl": 0})
    _open_pnl = round(sum((p.get("pnl") or 0) for p in _live_j))
    _ts = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")
    if _lc and _lc[-1].get("t") == _ts:                 # same minute → update the point
        _lc[-1]["pnl"] = _open_pnl
    else:
        _lc.append({"t": _ts, "pnl": _open_pnl})
    (WEB / "data").mkdir(exist_ok=True)
    _lc_path.write_text(json.dumps(_lc[-1000:]), encoding="utf-8")
    print(f"live_curve.json · {len(_lc)} pts · open P&L ${_open_pnl:,}")

    def _c(v): return "#00875A" if v >= 0 else "#C0392B"
    def _card(l, v, s, k=""):
        return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
                f'<div class="aq-stat-value {k}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
    ret_pct = 100 * cur / PROD_NAV if PROD_NAV else 0
    stat = "".join([
        _card("Total P&L", f"${cur:,.0f}", f"{ret_pct:+.2f}% of ${PROD_NAV/1000:.0f}k base", "pos" if cur >= 0 else "neg"),
        _card("Committed", f"${committed:,.0f}", f"{100*committed/PROD_NAV:.0f}% of NAV · {len(contrib)} positions"),
        _card("Best day", f"${best:,.0f}", "largest 1-day gain", "pos"),
        _card("Worst day", f"${worst:,.0f}", "largest 1-day loss", "neg"),
        _card("Max drawdown", f"${mdd:,.0f}", "peak-to-trough of the curve", "neg"),
    ])
    crows = ""
    for tid, sym, sz2, pnl, isopt, is_fut, realized, open_usd, closed in sorted(contrib, key=lambda x: -x[3]):
        tag = (' <span style="font-size:9px;color:#8B5E00;background:#FBF1DC;border-radius:6px;padding:0 5px">⚑ opt proxy</span>' if isopt
               else ' <span style="font-size:9px;color:#0d3b1e;background:#E4F2E9;border-radius:6px;padding:0 5px">⛓ futures @ $50/¢</span>' if is_fut else "")
        sz_disp = f"{sz2:,.0f} contracts" if is_fut else f"${sz2:,.0f}"
        status = ('<span style="font-size:9px;font-weight:800;color:#B22222;background:#FBE9E9;border-radius:6px;padding:0 6px">✕ CLOSED</span>' if closed
                  else '<span style="font-size:9px;font-weight:700;color:#1B7A43">● open</span>')
        crows += (f'<tr><td><b>{sym}</b>{tag}</td>'
                  f'<td style="text-align:right">{sz_disp}</td>'
                  f'<td style="text-align:right;color:{_c(realized)}">${realized:,.0f}</td>'
                  f'<td style="text-align:right;color:{_c(open_usd)}">{("$"+format(open_usd,",.0f")) if not closed else "—"}</td>'
                  f'<td style="text-align:right;color:{_c(pnl)};font-weight:800">${pnl:,.0f}</td>'
                  f'<td style="text-align:center">{status}</td></tr>')
    updated_p = _fmt_stamp()
    nav_p = _build_research_nav_html("PORTFOLIO", "Production P&L")
    hdr_p = _aq_chrome_header("Production P&L — the live money book",
        f"Cumulative dollar P&amp;L, marked each build · ${PROD_NAV:,.0f} capital base · {len(contrib)} positions · "
        f"from each position's entry · <b>${cur:,.0f} ({ret_pct:+.2f}%)</b> · Data through {_fmt_date(asof)} · Updated {updated_p}")
    _excl = [t["id"] for t in TRADES if t["id"] in prod_meta and t["id"] not in pnl_series]
    ftr_p = _aq_chrome_footer(f"Dollar P&amp;L = each position's committed size (% × ${PROD_NAV:,.0f}) × its price move from entry, summed daily · "
        "OPTIONS positions (PANW / TSLA) are PROXIED off the underlying — not true option marks, flagged ⚑ · "
        + (f"USD/JPY (FX) is not yet in the curve — its ~+$117 shows in the blotter but not here · " if "usdjpy" in _excl else "")
        + "closed production folds into realized as trades exit · change the base in production_list.json &quot;nav&quot; · Not investment advice")
    page_pnl = f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Alpha Query — Production P&amp;L</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script><style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.wrap{{max-width:1180px;margin:0 auto;padding:18px 16px 44px}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:150px;background:#fff;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:18px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.pos{{color:#00875A}}.neg{{color:#C0392B}}
.chart-wrap{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;margin-bottom:16px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.05)}}
.chart-title{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:800}}
.tbl-wrap{{background:#fff;border:1px solid #E8D5B0;border-radius:8px;overflow:hidden;margin-bottom:16px}}
.tbl-h{{background:#F0E6D3;border-bottom:1px solid #E8D5B0;padding:9px 14px;font-size:12px;font-weight:800}}
table.pt{{width:100%;border-collapse:collapse;font-size:12px;background:#fff}}
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:8px 12px;text-align:right;font-size:10px;font-weight:700}}
table.pt th:first-child{{text-align:left}}
table.pt td{{padding:6px 12px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums}}
.note{{font-size:11.5px;color:#5C4A38;padding:8px 14px 12px;line-height:1.6}}
</style></head><body>
{hdr_p}
{nav_p}
<div class="aq-stats">{stat}</div>
<div class="wrap">
  <div class="chart-wrap"><div class="chart-title">Cumulative dollar P&amp;L · production book</div>{chart_div}
  <div class="note">Each position contributes its committed dollars (% × ${PROD_NAV:,.0f}) times its price move from entry, summed across the book each day. Options (⚑) are proxied off the underlying — a directional approximation, not the true capped option payoff.</div></div>
  <div class="tbl-wrap"><div class="tbl-h">Per-position contribution — ladder mechanically executed (profits taken, stops closed)</div>
  <table class="pt"><thead><tr><th>Position</th><th>Size</th><th>Realized $</th><th>Open $</th><th>Total P&amp;L $</th><th>Status</th></tr></thead><tbody>{crows}</tbody></table>
  <div class="note">Realized = profit tranches taken at their rungs + any give-back/stop already executed. Open = the remaining size marked at today's price. A position that reversed through its breakeven/stop shows <b>✕ CLOSED</b> (zero open) with its result locked in realized.</div></div>
</div>
{ftr_p}
</body></html>"""
    (WEB / "prod_pnl.html").write_text(page_pnl, encoding="utf-8")
    print(f"Saved: {WEB / 'prod_pnl.html'}  (${cur:,.0f} P&L · {len(contrib)} positions · ${PROD_NAV:,.0f} base)")


# ═══ PORTFOLIO · Live Portfolio + execution log ══════════════════════════════
# For each laddered trade, walk the close series from entry and detect when each
# Take-It rung (profit / loss) or the hard stop was first crossed — a signal-based
# execution log (not broker fills). Also shows live marks, size remaining after
# scaled exits, and the next armed level per position.
def _trade_series(t):
    return _pos_series(t)                             # unified, book-wide (defined near the ladder helpers)

def _exec_events(t):
    """Return (events, size_remaining%, next_tp, next_stop) for a laddered trade."""
    L = t.get("ladder")
    if not L:
        return [], 100.0, None, None
    s = _trade_series(t)
    if s is None or not len(s):
        return [], 100.0, None, None
    e = t["entry"]; ds = L["dsign"]
    post = s[s.index >= pd.Timestamp(t["trig"])]
    if not len(post):
        return [], 100.0, None, None
    prof = [(e * (1 + ds * d / 100.0), w, d) for d, w in zip(L["devs"], WEIGHTS)]
    loss = [(e * (1 - ds * d / 100.0), w, d) for d, w in zip(L["devs"], WEIGHTS)]
    stoplvl = e * (1 - ds * L["stop"] / 100.0) if L.get("stop") else None
    def first_touch(lvl, favorable):
        cond = ((post >= lvl) if ds > 0 else (post <= lvl)) if favorable else ((post <= lvl) if ds > 0 else (post >= lvl))
        h = post[cond]
        return h.index[0] if len(h) else None
    ev = []
    for lvl, w, d in prof:
        dt = first_touch(lvl, True)
        if dt is not None: ev.append(dict(dt=dt, kind="tp", w=w, dev=d, lvl=lvl))
    for lvl, w, d in loss:
        dt = first_touch(lvl, False)
        if dt is not None: ev.append(dict(dt=dt, kind="loss", w=w, dev=d, lvl=lvl))
    if stoplvl is not None:
        dt = first_touch(stoplvl, False)
        if dt is not None: ev.append(dict(dt=dt, kind="stop", w=None, dev=L["stop"], lvl=stoplvl))
    ev.sort(key=lambda x: x["dt"])
    fired = sum(x["w"] for x in ev if x["kind"] in ("tp", "loss") and x["w"])
    stopped = any(x["kind"] == "stop" for x in ev)
    rem = 0.0 if stopped else max(0.0, 100.0 - fired)
    fired_dev = set(round(x["dev"], 4) for x in ev if x["kind"] == "tp")
    next_tp = next(((lvl, w, d) for lvl, w, d in prof if round(d, 4) not in fired_dev), None)
    next_stop = (stoplvl, L["stop"]) if stoplvl is not None else None
    return ev, rem, next_tp, next_stop

PORT = [(t,) + _exec_events(t) for t in TRADES if not t.get("beta")]
ALL_EV = sorted([(e, t) for (t, ev, *_ ) in PORT for e in ev], key=lambda x: x[0]["dt"], reverse=True)
n_fired = len(ALL_EV)
n_lad = sum(1 for t in TRADES if t.get("ladder"))

def _lvl_fmt(t, lv):
    L = t.get("ladder")
    return L["pf"](lv) if L else f"{lv:,.2f}"

port_nav = _build_research_nav_html("PORTFOLIO", "Live Portfolio")
port_hdr = _aq_chrome_header("Live Portfolio — Positions &amp; Execution Log",
    f"Every live position marked to the latest price, with size remaining after scaled exits and the next armed Take-It level · "
    f"plus a signal-based execution log of each 20/30/30/20 take-profit / loss rung as price crosses it · "
    f"{len(TRADES)} positions · {n_fired} scale events · Updated {updated}")
port_ftr = _aq_chrome_footer("Marks use ~15-min-delayed data and refresh every build (every 2h intraday + nightly) — not tick-real-time · the execution log is "
    "SIGNAL-BASED: a rung fires when a daily close crosses its level (not a broker fill — log actual fills in the Blotter) · size remaining = 100% minus fired "
    "20/30/30/20 weights, 0% if the hard stop was crossed · Not investment advice")

def _pcard(l, v, s, c="navy"):
    return (f'<div class="aq-stat"><div class="aq-stat-label">{l}</div>'
            f'<div class="aq-stat-value {c}">{v}</div><div class="aq-stat-sub">{s}</div></div>')
port_stats = "".join([
    _pcard("Positions", f"{len(TRADES)}", f"{n_lad} laddered · {len(TRADES)-n_lad} structure/regime", "navy"),
    _pcard("Scale events", f"{n_fired}", "take-profit / loss rungs fired", "navy"),
    _pcard("Book avg P&amp;L", f"{agg:+.1f}%", "unweighted, since each trigger", "navy"),
    _pcard("◆ TEF on-mandate", f"{n_tef_on}/{len(TRADES)}", f"{n_tef_off} off-mandate", "navy"),
])

prows = ""
for (t, ev, rem, next_tp, next_stop) in PORT:
    tfit, tlayer, tnote = tef_of(t["id"])
    tefb = (f'<span class="pf on">✓ {tlayer}</span>' if tfit == "on" else
            f'<span class="pf off">✗ off</span>' if tfit == "off" else '<span class="pf unk">?</span>')
    dcol = "#1B7A43" if t["pnl"] >= 0 else "#B22222"
    cur = t["cur"]
    if t.get("ladder"):
        remcell = f'<td><b>{rem:.0f}%</b></td>'
        if next_tp:
            lv, w, d = next_tp; dist = (lv / cur - 1) * 100 if cur else 0
            nt = f'{_lvl_fmt(t, lv)} <span class="mut">take {w}% · {dist:+.1f}% away</span>'
        else:
            nt = '<span class="mut">all TP rungs hit</span>'
        if next_stop:
            slv, sp = next_stop; dists = (slv / cur - 1) * 100 if cur else 0
            ns = f'{_lvl_fmt(t, slv)} <span class="mut">{dists:+.1f}% away</span>'
        else:
            ns = '<span class="mut">—</span>'
    else:
        remcell = '<td class="mut">100%</td>'; nt = '<span class="mut">structure / regime</span>'; ns = '<span class="mut">see card</span>'
    prows += (f'<tr><td class="lft"><b>{SYMS_LBL.get(t["id"], t["id"])}</b></td>'
              f'<td class="lft"><span class="pdir" style="background:{t["dcolor"]}">{t["dir"]}</span></td>'
              f'<td class="lft">{tefb}</td>'
              f'<td>{t["entry_lbl"]}</td><td>{t["cur_lbl"]}</td>'
              f'<td style="color:{dcol};font-weight:800">{t["pnl"]:+.1f}%</td>'
              f'{remcell}<td class="lft">{nt}</td><td class="lft">{ns}</td>'
              f'<td class="lft"><span class="pst" style="color:{SC[t["scolor"]]}">{t["status"]}</span></td></tr>')

if ALL_EV:
    logrows = ""
    for e, t in ALL_EV:
        sym = SYMS_LBL.get(t["id"], t["id"])
        if e["kind"] == "tp":
            act = f'<span class="up">▲ Take {e["w"]}%</span>'; d = f'+{e["dev"]:g}%'
        elif e["kind"] == "loss":
            act = f'<span class="dn">▼ Cut {e["w"]}%</span>'; d = f'-{e["dev"]:g}%'
        else:
            act = '<span class="dn">⛔ STOPPED (full exit)</span>'; d = f'-{e["dev"]:g}%'
        logrows += (f'<tr><td class="lft">{_fmt_date(e["dt"])}</td>'
                    f'<td class="lft"><b>{sym}</b></td><td class="lft">{act}</td>'
                    f'<td>{_lvl_fmt(t, e["lvl"])}</td><td class="lft">{d}</td></tr>')
    log_html = (f'<div style="overflow-x:auto"><table class="pt"><thead><tr>'
                f'<th class="lft">Date</th><th class="lft">Position</th><th class="lft">Action</th>'
                f'<th>Level</th><th class="lft">vs entry</th></tr></thead><tbody>{logrows}</tbody></table></div>')
else:
    n_armed = sum(1 for (t, ev, rem, ntp, ns) in PORT if ntp)
    log_html = (f'<div class="empty">No scale-outs have triggered yet — the book is freshly entered. '
                f'<b>{n_armed} Take-It rungs are armed</b> across the laddered positions (see the <b>Next take</b> column above); '
                f'each will log here the moment a daily close crosses its level.</div>')

port_html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Alpha Query — Live Portfolio</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",-apple-system,sans-serif;background:#F7F3EC;color:#2C1A0A;font-size:13px}}
a{{color:#0052CC;text-decoration:none}}
.aq-stats{{display:flex;gap:1px;background:#E8D5B0;border-bottom:2px solid #C8A97A;flex-wrap:wrap}}
.aq-stat{{flex:1;min-width:160px;background:#FFFFFF;padding:11px 16px}}
.aq-stat-label{{font-size:9px;color:#8B6F47;text-transform:uppercase;letter-spacing:.6px;margin-bottom:4px}}
.aq-stat-value{{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums}}
.aq-stat-sub{{font-size:10px;color:#8B6F47;margin-top:2px}}
.navy{{color:{ACCENT}}} .up{{color:#1B7A43}} .dn{{color:#B22222}} .mut{{color:#8B6F47;font-size:10px}}
.wrap{{max-width:1320px;margin:0 auto;padding:16px}}
.intro{{font-size:12.5px;color:#5C4A38;line-height:1.6;margin:2px 2px 12px;max-width:1010px}}
.sect-h{{font-size:11px;font-weight:800;color:#8B6F47;text-transform:uppercase;letter-spacing:.7px;margin:16px 2px 9px}}
table.pt{{width:100%;border-collapse:collapse;font-size:11.5px;background:#fff;border:1px solid #E8D5B0;border-radius:6px;overflow:hidden}}
table.pt th{{background:#2C1A0A;color:#F5DEB3;padding:8px 8px;font-size:10px;font-weight:700;text-align:right;white-space:nowrap}}
table.pt th.lft,table.pt td.lft{{text-align:left}}
table.pt td{{padding:7px 8px;border-bottom:1px solid #F0E6D3;font-variant-numeric:tabular-nums;text-align:right;vertical-align:top}}
table.pt tr:hover td{{background:#FBF6EC}}
.pdir{{font-size:9px;font-weight:800;color:#fff;padding:2px 7px;border-radius:4px;white-space:nowrap}}
.pst{{font-size:10px;font-weight:800}}
.pf{{font-size:9px;font-weight:800;padding:2px 6px;border-radius:4px}}
.pf.on{{background:#E4F2E9;color:#1B7A43}} .pf.off{{background:#FBE9E7;color:#B22222}} .pf.unk{{background:#F0E6D3;color:#8B6F47}}
.empty{{background:#fff;border:1px solid #E8D5B0;border-left:4px solid #C8A97A;border-radius:6px;padding:13px 16px;font-size:12.5px;color:#5C4A38;line-height:1.6}}
.note{{font-size:11px;color:#8B6F47;margin-top:9px;line-height:1.55;max-width:1010px}}
</style></head><body>
{port_hdr}
{port_nav}
{intraday_banner}
<div class="aq-stats">{port_stats}</div>
<div class="wrap">
  <div class="intro">The <b>live portfolio</b> — every open position marked to the latest price, with the <b>size remaining</b> after any scaled exits, the
  <b>next Take-It rung</b> to take profit into, and each trade's <b>hard stop</b>. Below, the <b>execution log</b> records every 20/30/30/20 take-profit or loss
  rung as a daily close crosses its level. Laddered trades carry the full up/down scale; options structures &amp; regime trades are managed by their own
  invalidation (shown on the <a href="live_protocol.html">trade card</a>). Log your <i>actual</i> fills in the <a href="blotter.html">📒 Blotter</a>.</div>

  <div class="sect-h">Positions &amp; next actionable levels</div>
  <div style="overflow-x:auto"><table class="pt"><thead><tr>
    <th class="lft">Position</th><th class="lft">Direction</th><th class="lft">TEF</th><th>Entry</th><th>Live</th><th>P&amp;L</th>
    <th>Size left</th><th class="lft">Next take (TP)</th><th class="lft">Hard stop</th><th class="lft">Status</th>
  </tr></thead><tbody>{prows}</tbody></table></div>
  <div class="note"><b>Size left</b> = 100% minus the 20/30/30/20 weights of any rungs already crossed (0% if the hard stop was hit). <b>Next take</b> is the nearest
  un-filled profit rung; <b>Hard stop</b> is the trade's own data-derived downside trigger. Structure/regime trades show 100% until their invalidation fires.</div>

  <div class="sect-h">Execution log · take-profit &amp; loss rungs (signal-based)</div>
  {log_html}
  <div class="note">A rung fires here when a <b>daily close</b> crosses its level — a signal-based record of the mechanical 20/30/30/20 plan, not your broker fills.
  Enter your actual executed prices in the <a href="blotter.html">Blotter</a> for true realized P&amp;L.</div>
</div>
{port_ftr}
</body></html>"""

(WEB / "portfolio.html").write_text(port_html, encoding="utf-8")
print(f"Saved: {WEB / 'portfolio.html'}  ({len(port_html):,} bytes)  ·  {len(TRADES)} positions · {n_fired} scale events")
