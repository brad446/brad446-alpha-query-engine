"""risk_nav_view.py -> body of the terminal's RISK NAVIGATION tab (web_trading/risknav.html). Brad 2026-12-02: mimic the structure of IBKR's TWS Risk Navigator
for our connector and account, in a separate new tab.

Layout follows IBKR's own guide to Risk Navigator: menu bar (Portfolio / Edit / Report / Dimensions / Metrics / View / Settings / Margin), the Risk Dashboard
(Net Liquidation, P&L, Maintenance Margin, Initial Margin, VAR, Expected Shortfall, Average Beta, Portfolio Beta + warning / refresh / info icons), product tabs,
the report selector, the drill-down report viewer, the custom scenario panel, the Portfolio Relative P&L graph and the info bar. Every number is computed by
risk_nav.py (live/desk/risk_nav.json) and, for anything that responds to a setting, by the page's own JavaScript with the same pricing as risk_nav.py. The page
states this: AQI model numbers on IBKR marks, not IBKR's own risk figures. Read-only: no control here sends, stages or changes an order.
"""
import json
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
SRC = BASE / "live" / "desk" / "risk_nav.json"

CSS = r"""<style>
.wrap:has(.rn){max-width:none;padding:14px 16px 30px}
.rn{--g:#4cc38a;--r:#f2555a;--y:#e5b454;--b:#7fb2e5;--t:#e8ecf1;--bd:#c8d0da;--m:#98a2b0;--ln:#2a3442;--ln2:#384456;--pn:#0e131a;--pn2:#121923;--hd:#18202b;
 font-size:13px;color:var(--bd);font-variant-numeric:tabular-nums}
.rn button{font:inherit;color:inherit;background:none;border:0;cursor:pointer}
.rn :focus-visible{outline:2px solid var(--b);outline-offset:1px}
.rn-menubar{display:flex;align-items:stretch;gap:0;background:var(--pn2);border:1px solid var(--ln);border-radius:8px 8px 0 0;padding:0 6px;position:relative;z-index:6}
.rn-menu{position:relative}
.rn-menu>button{padding:8px 11px;font-weight:600;color:var(--bd)}
.rn-menu>button:hover,.rn-menu.open>button{background:var(--hd);color:var(--t)}
.rn-drop{display:none;position:absolute;left:0;top:100%;min-width:250px;background:#141b25;border:1px solid var(--ln2);border-radius:0 0 8px 8px;box-shadow:0 10px 28px #0009;padding:5px 0}
.rn-menu.open .rn-drop{display:block}
.rn-drop button,.rn-drop .it{display:flex;width:100%;align-items:center;gap:8px;text-align:left;padding:6px 14px;color:var(--bd)}
.rn-drop button:hover{background:var(--hd);color:var(--t)}
.rn-drop .ck{width:14px;color:var(--b);flex:none}
.rn-drop .hdr{font-size:11px;letter-spacing:.07em;text-transform:uppercase;color:var(--m);padding:7px 14px 3px;font-weight:700}
.rn-drop hr{border:0;border-top:1px solid var(--ln);margin:4px 0}
.rn-ttl{margin-left:auto;display:flex;align-items:center;gap:10px;color:var(--m);font-size:12px;padding:0 6px}
.rn-ttl b{color:var(--t);font-size:13.5px;letter-spacing:.02em}
.rn-dash{display:flex;flex-wrap:wrap;align-items:stretch;background:var(--pn);border:1px solid var(--ln);border-top:0}
.rn-tile{flex:1 1 120px;padding:9px 14px;border-right:1px solid var(--ln);min-width:118px}
.rn-tile .l{font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--m);font-weight:700;white-space:nowrap}
.rn-tile .v{font-size:18px;font-weight:800;color:var(--t);margin-top:2px;white-space:nowrap}
.rn-tile .s{font-size:11px;color:var(--m);margin-top:1px}
.rn-tile.sc{background:#1a1f14}
.rn-icons{display:flex;align-items:center;gap:4px;padding:0 10px}
.rn-ic{width:30px;height:30px;border-radius:7px;display:grid;place-items:center;font-size:15px;color:var(--m);position:relative}
.rn-ic:hover{background:var(--hd);color:var(--t)}
.rn-ic .n{position:absolute;top:-3px;right:-4px;background:var(--y);color:#111;font-size:10.5px;font-weight:800;border-radius:9px;padding:0 5px;line-height:15px}
.rn-tabs{display:flex;flex-wrap:wrap;gap:0;border:1px solid var(--ln);border-top:0;background:var(--pn2)}
.rn-tabs button{padding:8px 14px;font-weight:600;color:var(--m);border-right:1px solid var(--ln);border-bottom:2px solid transparent}
.rn-tabs button.on{color:var(--t);background:var(--pn);border-bottom-color:var(--y)}
.rn-tabs button .c{font-size:11px;color:var(--m);margin-left:5px}
.rn-tabs button.empty{opacity:.55}
.rn-sel{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;padding:8px 12px;border:1px solid var(--ln);border-top:0;background:var(--pn)}
.rn-sel label{color:var(--m);font-size:12px;display:flex;align-items:center;gap:6px}
.rn select,.rn input[type=number],.rn input[type=text]{background:#0a0e14;color:var(--t);border:1px solid var(--ln2);border-radius:6px;padding:4px 7px;font:inherit;font-size:12.5px}
.rn input[type=number]{width:84px}
.rn .btn{border:1px solid var(--ln2);border-radius:6px;padding:4px 11px;font-weight:600;color:var(--t);background:var(--hd)}
.rn .btn:hover{border-color:var(--b)}
.rn .btn.pri{border-color:#7fb2e588;background:#16273a}
.rn .chip{display:inline-block;font-size:11px;font-weight:700;border-radius:10px;padding:1px 8px;border:1px solid var(--ln2);color:var(--m)}
.rn .chip.y{color:var(--y);border-color:#e5b45466}.rn .chip.b{color:var(--b);border-color:#7fb2e566}
.rn-main{display:flex;border:1px solid var(--ln);border-top:0;background:var(--pn);min-height:160px}
.rn-view{flex:1;min-width:0;overflow:auto;max-height:62vh}
.rn-scen{width:290px;flex:none;border-left:1px solid var(--ln);background:var(--pn2);padding:12px 14px;overflow:auto;max-height:62vh}
.rn-scen h3{margin:0 0 8px;font-size:13px;color:var(--t)}
.rn-scen .row{display:grid;grid-template-columns:96px 1fr;align-items:center;gap:6px;margin:6px 0}
.rn-scen .row span{color:var(--m);font-size:12px}
.rn-scen .grp{border-top:1px solid var(--ln);margin-top:10px;padding-top:8px;font-size:11px;letter-spacing:.06em;text-transform:uppercase;color:var(--m);font-weight:700}
.rn-scen .acts{display:flex;gap:8px;margin-top:12px}
.rn-scen .note{font-size:11.5px;color:var(--m);margin-top:10px;line-height:1.45}
table.rn-t{border-collapse:separate;border-spacing:0;width:max-content;min-width:100%}
.rn-t th,.rn-t td{border-right:1px solid #222b37;border-bottom:1px solid #222b37;padding:4px 9px;white-space:nowrap;text-align:right}
.rn-t thead th{position:sticky;top:0;z-index:3;background:var(--hd);color:var(--t);font-weight:700;font-size:12px;cursor:pointer;user-select:none}
.rn-t thead tr.gh th{top:0;font-size:10.5px;letter-spacing:.07em;text-transform:uppercase;color:var(--m);cursor:default;text-align:center;background:#141b24}
.rn-t thead tr.ch th{top:23px}
.rn-t th.sorted::after{content:attr(data-dir);color:var(--y);margin-left:3px}
.rn-t td:first-child,.rn-t th:first-child{position:sticky;left:0;z-index:2;text-align:left;background:var(--pn);min-width:250px}
.rn-t thead th:first-child{z-index:4;background:var(--hd)}
.rn-t tr.tot td{background:#151d28;font-weight:800;color:var(--t)}
.rn-t tr.tot td:first-child{background:#151d28}
.rn-t tr.pin td{position:sticky;top:47px;z-index:2}
.rn-t tr.pin td:first-child{z-index:3}
.rn-t tr.g1 td{background:#111823;font-weight:700;color:var(--t)}.rn-t tr.g1 td:first-child{background:#111823}
.rn-t tr.g2 td{background:#0f151e;font-weight:600}.rn-t tr.g2 td:first-child{background:#0f151e}
.rn-t tr:hover td{background:#18212d}
.rn-t tr.off td{opacity:.42}
.rn-t tr.wi td:first-child{box-shadow:inset 3px 0 0 var(--b)}
.rn-t .tg{display:inline-block;width:16px;color:var(--m);cursor:pointer}
.rn-t .ind{display:inline-block}
.rn-t input[type=checkbox]{accent-color:#7fb2e5;margin:0 6px 0 0;vertical-align:-2px}
.rn-t .pos{color:var(--g)}.rn-t .neg{color:var(--r)}.rn-t .na{color:#4f5b6b}
.rn-t .tag{font-size:10.5px;font-weight:700;color:var(--m);border:1px solid var(--ln2);border-radius:4px;padding:0 4px;margin-left:6px}
.rn-t .tag.y{color:var(--y);border-color:#e5b45466}
.rn-t td.heat{font-weight:700}
.rn-pane{padding:12px 14px}
.rn-pane h3{margin:2px 0 8px;font-size:13.5px;color:var(--t)}
.rn-pane .sub{color:var(--m);font-size:12px;margin:-4px 0 10px;max-width:880px;line-height:1.45}
.rn-grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(380px,1fr));gap:16px}
.rn-kv{border-collapse:collapse;width:100%}
.rn-kv td{padding:5px 10px;border-bottom:1px solid #222b37}
.rn-kv td:last-child{text-align:right;color:var(--t);font-weight:600}
.rn-kv tr.h td{color:var(--m);font-size:11px;letter-spacing:.06em;text-transform:uppercase;font-weight:700;padding-top:12px}
.rn-graph{border:1px solid var(--ln);border-top:0;background:var(--pn);padding:8px 12px 10px}
.rn-graph .bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px;margin-bottom:6px}
.rn-graph .bar b{color:var(--t)}
.rn-lg{display:flex;flex-wrap:wrap;gap:4px 12px}
.rn-lg button{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--bd);padding:2px 4px;border-radius:5px}
.rn-lg button.off{opacity:.38}
.rn-lg i{display:inline-block;width:18px;height:0;border-top:2px solid}
.rn-svg{width:100%;height:300px;display:block}
.rn-svg text{fill:#98a2b0;font-size:11px}
.rn-info{display:flex;flex-wrap:wrap;gap:4px 18px;border:1px solid var(--ln);border-top:0;border-radius:0 0 8px 8px;background:var(--pn2);padding:7px 12px;font-size:12px;color:var(--m)}
.rn-info b{color:var(--bd);font-weight:600}
.rn-pop{position:fixed;inset:0;background:#0008;z-index:50;display:none;align-items:flex-start;justify-content:center;padding-top:9vh}
.rn-pop.on{display:flex}
.rn-pop .box{background:#121923;border:1px solid var(--ln2);border-radius:10px;box-shadow:0 20px 50px #000a;max-width:760px;width:92vw;max-height:78vh;overflow:auto;padding:16px 18px}
.rn-pop h3{margin:0 0 10px;color:var(--t);font-size:14.5px}
.rn-pop p,.rn-pop li{line-height:1.5;color:var(--bd)}
.rn-pop .x{float:right;font-size:18px;color:var(--m)}
.rn-stale{background:#2a2110;border:1px solid #e5b45466;color:var(--y);border-radius:8px;padding:8px 12px;margin-bottom:8px;font-weight:600}
.rn-tip{position:fixed;z-index:60;pointer-events:none;background:#0b1017;border:1px solid var(--ln2);border-radius:7px;padding:7px 10px;font-size:12px;color:var(--bd);box-shadow:0 8px 20px #0009;display:none;white-space:nowrap}
.rn-tip b{color:var(--t)}
@media (prefers-reduced-motion:reduce){.rn *{transition:none!important}}
</style>"""

HTML = r"""<div class="rn" id="rn">
<div class="rn-menubar" id="rn-menubar"></div>
<div class="rn-dash" id="rn-dash"></div>
<div class="rn-tabs" id="rn-tabs" role="tablist"></div>
<div class="rn-sel" id="rn-sel"></div>
<div class="rn-main"><div class="rn-view" id="rn-view"></div><aside class="rn-scen" id="rn-scen" hidden></aside></div>
<div class="rn-graph" id="rn-graph"></div>
<div class="rn-info" id="rn-info"></div>
<div class="rn-pop" id="rn-pop"><div class="box" id="rn-popbox"></div></div>
<div class="rn-tip" id="rn-tip"></div>
</div>"""

JS = r"""<script>
(function(){
'use strict';
const D=JSON.parse(document.getElementById('rn-data').textContent);
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const NS=D.nscen, R=D.r, NLV=D.account.nlv||1, GMV=D.account.gross||1;
const Z={'95':1.6449,'99':2.3263,'99.5':2.5758};
const TABS=['All products','Equities','Bonds','FX','Commodities','MoneyMarket','Structured Products','Volatility Products'];
const PLOTS=[-15,-12,-9,-6,-3,3,6,9,12,15];
const KEY='aqi_rn_v1';
const DEF={tab:'All products',report:'und',dims:['und'],conf:'99',ref:'SPX',groups:['value','pos','beta'],margin:'ibkr',range:30,agg:'beta',focus:'',pct:'nlv',pin:true,graph:true,
  curves:{base:1,t1:1,vu:1,vd:1,vc:0},sort:null,mat:'dUsd',pvU:'',betaOv:{}};
let st;try{st=Object.assign({},DEF,JSON.parse(localStorage.getItem(KEY)||'{}'))}catch(e){st=Object.assign({},DEF)}
const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(st))}catch(e){}};
const excl=new Set(), toggled=new Set(), WI=[];
let scen=null;

/* ---------- pricing: the same formulas as risk_nav.py ---------- */
function erf(x){const s=x<0?-1:1;x=Math.abs(x);const t=1/(1+0.3275911*x);return s*(1-(((((1.061405429*t-1.453152027)*t)+1.421413741)*t-0.284496736)*t+0.254829592)*t*Math.exp(-x*x))}
const ncdf=x=>0.5*(1+erf(x/Math.SQRT2));
function optPx(m,S,K,T,v,rt){
  if(S<=0)return 0; if(!(T>0)||!(v>0))return Math.max(0,rt==='C'?S-K:K-S);
  const sq=v*Math.sqrt(T);
  if(m==='b76'){const d1=(Math.log(S/K)+v*v/2*T)/sq,d2=d1-sq,df=Math.exp(-R*T);return rt==='C'?df*(S*ncdf(d1)-K*ncdf(d2)):df*(K*ncdf(-d2)-S*ncdf(-d1))}
  const d1=(Math.log(S/K)+(R+v*v/2)*T)/sq,d2=d1-sq;
  return rt==='C'?S*ncdf(d1)-K*Math.exp(-R*T)*ncdf(d2):K*Math.exp(-R*T)*ncdf(-d2)-S*ncdf(-d1)}
const isOpt=p=>p.model==='bs'||p.model==='b76';
function unitPx(p,S,T,v){return isOpt(p)?optPx(p.model,S,p.K,T==null?p.T:T,v==null?p.iv:v,p.right):S}
function greeksAt(p,S,T,v){
  if(!isOpt(p))return[1,0,0,0];
  const h=Math.max(S*1e-4,1e-6),up=unitPx(p,S+h,T,v),md=unitPx(p,S,T,v),dn=unitPx(p,S-h,T,v);
  const vg=unitPx(p,S,T,v+0.005)-unitPx(p,S,T,Math.max(1e-4,v-0.005)),th=unitPx(p,S,Math.max(0,T-1/365),v)-md;
  return[(up-dn)/(2*h),(up-2*md+dn)/(h*h),vg,th]}

/* ---------- positions + 504-day scenario vectors (1 day of decay, vols held) ---------- */
const U=D.und;
const P=D.pos.map((p,i)=>Object.assign({},p,{key:'p'+i,n:p.qty*p.mult*p.fx}));
function prep(p){p.b=unitPx(p,p.S);const r=U[p.und].ret,T1=p.T==null?null:Math.max(0,p.T-1/365),v=new Float64Array(NS);
  for(let k=0;k<NS;k++){const x=r[k]==null?0:r[k];v[k]=p.n*(unitPx(p,p.S*(1+x),T1)-p.b)}p.vec=v;return p}
P.forEach(prep);
const all=()=>P.concat(WI);
const inc=p=>!excl.has(p.key);
const betaOf=u=>{const o=st.betaOv[u];if(o!=null&&o!=='')return +o;const b=(U[u].beta||{})[st.ref];return b==null?1:b};
const refPx=()=>D.ref[st.ref].price;
const futMult=u=>{const f=P.find(p=>p.und===u&&(p.st==='FUT'||p.st==='FOP'));return f?f.mult:1};
function quant(a,q){const s=Float64Array.from(a).sort(),pos=(s.length-1)*q,lo=Math.floor(pos),hi=Math.ceil(pos);return s[lo]+(s[hi]-s[lo])*(pos-lo)}
function varES(vec,c){const q=quant(vec,1-(+c)/100);let s=0,n=0;for(const x of vec)if(x<=q){s+=x;n++}return[-q,n?-s/n:0]}
function sumVec(ps){const v=new Float64Array(NS);for(const p of ps)for(let k=0;k<NS;k++)v[k]+=p.vec[k];return v}
const sd=a=>{const b=a.filter(x=>x!=null);const m=b.reduce((s,x)=>s+x,0)/b.length;return Math.sqrt(b.reduce((s,x)=>s+(x-m)*(x-m),0)/(b.length-1))};

/* ---------- scenario state (custom scenario panel) ---------- */
function stateOf(p){
  if(!scen)return{S:p.S,T:p.T,v:p.iv};
  const hit=scen.und==='__all'||scen.und===p.und;let S=p.S,v=p.iv;
  if(hit){S=(scen.setP!=null&&scen.und===p.und)?p.S*scen.setP/U[p.und].S:p.S*(1+scen.dP/100);
    if(v!=null)v=Math.max(0.005,v*(1+scen.dVr/100)+scen.dVa/100)}
  return{S:Math.max(S,1e-9),T:p.T==null?null:Math.max(0,p.T-scen.days/365),v}}

/* ---------- per-position measures ---------- */
function calc(p){
  const s=stateOf(p),u=U[p.und],unit=unitPx(p,s.S,s.T,s.v),[d,g,vg,th]=greeksAt(p,s.S,s.T,s.v),qm=p.qty*p.mult,n=p.n,beta=betaOf(p.und);
  const fut=p.st==='FUT'||(p.wi&&p.mult>1);
  const r={p,leaf:true,und:p.und,value:fut?null:n*unit,gross:fut?null:Math.abs(n*unit),notional:fut?n*s.S:null,dUnits:d*qm,dUsd:d*n*s.S,gUnits:g*qm,gUsd:0.5*g*Math.pow(0.01*s.S,2)*n,vega:vg*n,theta:th*n,
    beta,corr:(u.corr||{})[st.ref],S:s.S,iv:isOpt(p)?s.v:null,hv:u.hv30,d1:d,g1:g,v1:isOpt(p)?vg:0,t1:isOpt(p)?th:0,px:isOpt(p)||scen?unit:p.px,avg:p.avg,
    unreal:p.unreal_ibkr,day:p.pnl_day,scen:scen?n*(unit-p.b):null,vec:p.vec,
    sector:u.sector,industry:u.industry,country:u.country,exp:p.exp,K:p.K,right:p.right,mult:p.mult,ccy:p.ccy};
  r.bwUsd=r.dUsd*beta;r.bwIdx=r.bwUsd/refPx();
  r.tv=isOpt(p)?n*(unit-Math.max(0,p.right==='C'?s.S-p.K:p.K-s.S)):null;
  PLOTS.forEach(k=>{r['p'+k]=n*(unitPx(p,p.S*(1+k/100))-p.b)});
  r.var=varES(p.vec,st.conf)[0];
  return r}

/* ---------- columns (Metrics menu groups, as in Risk Navigator) ---------- */
const GROUPS=[['value','Value'],['pos','Position Risk'],['beta','Beta Risk'],['contract','Contract Risk'],['plot','Plot Data'],['desc','Descriptive']];
const pctL=()=>st.pct==='nlv'?'% NLV':'% GMV';
function cols(){
  const C=[
   ['scen','scen','Scenario P&L','pl','sum','P&L of the custom scenario against now (full revaluation)'],
   ['value','unreal','Unrealized P&L','pl','sum','IBKR unrealized P&L; where the sync sent none, qty × (mark × multiplier − average cost), tagged “calc”'],
   ['value','day','P&L for Day','pl','sum','the position’s own daily mark record (pnl_history.json), last marked session — the Cockpit’s figure'],
   ['value','px','Price','px','leaf','IBKR mark (model price under a scenario)'],
   ['value','value','Value','money','sum','qty × multiplier × price. Futures carry no market value (blank; see Futures Notional and Delta Dollars), as in IBKR’s gross position value'],
   ['value','valPct','Value '+pctL(),'pct','sum',''],
   ['value','gross','Gross Value','money','sum','absolute value; futures excluded'],
   ['value','notional','Futures Notional','money','sum','futures only: qty × multiplier × price'],
   ['value','S','Underlying Price','px','ufirst','IBKR underlying price; held stock’s mark or bar-store close where IBKR sent none'],
   ['value','avg','Average Cost','px','leaf','IBKR average cost (per share; per contract incl. multiplier for derivatives)'],
   ['value','tv','Time Value','money','sum','option premium above intrinsic, $'],
   ['value','var','VAR','money','var','1-day VAR at '+st.conf+'% of this row on its own (historical simulation, 504 days)'],
   ['pos','dUnits','Delta','num','usum','underlying units: shares, or contracts × multiplier'],
   ['pos','dUsd','Delta Dollars','money','sum','delta × underlying price × multiplier'],
   ['pos','dPct','Delta $ '+pctL(),'pct','sum',''],
   ['pos','hedge','Delta Hedge','text','ufirst','the trade in the underlying (shares, or futures contracts) that flattens this underlying’s delta. Display only.'],
   ['pos','gUnits','Gamma','num','usum','change in delta per 1 point of the underlying'],
   ['pos','gUsd','Gamma Dollars','money','sum','0.5 × gamma × (1% move)² × multiplier: the P&L gamma adds on a 1% move'],
   ['pos','vega','Vega','money','sum','$ per 1 vol point'],
   ['pos','theta','Theta','money','sum','$ per calendar day'],
   ['beta','beta','Beta','beta','ufirst','vs '+st.ref+', 504 equal-weighted daily returns (edit in Edit › Edit Beta Values)'],
   ['beta','corr','Correlation','beta','ufirst','vs '+st.ref+', same window'],
   ['beta','bwIdx',st.ref+' (β-Wtd) Delta','num','sum','beta-weighted delta in '+st.ref+' index units'],
   ['beta','bwUsd','β-Wtd Delta $','money','sum','delta dollars × beta'],
   ['beta','bwPct','β-Wtd Delta '+pctL(),'pct','sum',''],
   ['contract','d1','Delta','g','leaf','per unit of the contract'],['contract','g1','Gamma','g','leaf','per unit'],['contract','v1','Vega','g','leaf','per unit, per vol point'],
   ['contract','t1','Theta','g','leaf','per unit, per day'],['contract','iv','Implied Vol','vol','leaf','solved from the IBKR mark (fallback flagged in warnings)'],['contract','hv','Historical Vol','vol','ufirst','30-day, annualised'],
  ];
  PLOTS.forEach(k=>C.push(['plot','p'+k,(k>0?'+':'')+k+'%','pl','sum','P&L if the underlying moves '+k+'% now (vols held)']));
  C.push(['desc','sector','Sector','text','ufirst',''],['desc','industry','Industry','text','ufirst',''],['desc','country','Country','text','ufirst',''],
    ['desc','exp','Expiry','text','leaf',''],['desc','K','Strike','px','leaf',''],['desc','right','P/C','text','leaf',''],['desc','mult','Multiplier','num','leaf',''],['desc','ccy','Currency','text','leaf','']);
  const g=st.report==='plot'?['plot']:st.groups;
  return C.filter(c=>(c[0]==='scen'?!!scen:g.includes(c[0])))}

/* ---------- formatting ---------- */
const nf0=new Intl.NumberFormat('en-US',{maximumFractionDigits:0}),nf2=new Intl.NumberFormat('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
function fmt(x,kind){
  if(x==null||x===''||(typeof x==='number'&&!isFinite(x)))return'<span class="na">–</span>';
  if(kind==='text')return esc(x);
  if(kind==='pl')return'<span class="'+(x>0.5?'pos':x<-0.5?'neg':'')+'">'+nf0.format(x)+'</span>';
  if(kind==='money')return nf0.format(x);
  if(kind==='px')return Math.abs(x)>=1000?nf2.format(x):(+x).toFixed(Math.abs(x)<1?4:2);
  if(kind==='pct')return(x*100).toFixed(1)+'%';
  if(kind==='beta')return(+x).toFixed(2);
  if(kind==='vol')return(x*100).toFixed(1)+'%';
  if(kind==='g'){const a=Math.abs(x);return a===0?'0':a>=100?nf0.format(x):a>=1?x.toFixed(2):x.toPrecision(3)}
  return Math.abs(x)>=100?nf0.format(x):(+x).toFixed(2)}
const $$=x=>(x<0?'-$':'$')+nf0.format(Math.abs(x));

/* ---------- tree for the drill-down reports ---------- */
const DIMS={product:['Product',p=>p.tab],und:['Underlying',p=>p.und],sector:['Sector',p=>U[p.und].sector],industry:['Industry',p=>U[p.und].industry],
  country:['Country',p=>U[p.und].country],expiry:['Expiry',p=>p.exp?p.exp.slice(0,4)+'-'+p.exp.slice(4,6)+'-'+p.exp.slice(6):'No expiry'],ccy:['Currency',p=>p.ccy]};
const REPORTS=[['portfolio','Portfolio Report',['product','und']],['pos','Risk by Position',[]],['und','Risk by Underlying',['und']],['plot','Plot Data by Underlying',['und']],
  ['ind','Risk by Industry',['sector','industry','und']],['cty','Risk by Country',['country','und']],['mat','Measure by Underlying and Maturity',null],
  ['pv','Measure by Price Change and Volatility Change',null],['stats','Portfolio Statistics',null],['var','Value at Risk Report',null],['pie','P&L Pie Chart',null]];
const DIMSETS=[['und','Underlying › Position',['und']],['product','Product › Underlying › Position',['product','und']],['industry','Sector › Industry › Underlying › Position',['sector','industry','und']],
  ['country','Country › Underlying › Position',['country','und']],['expiry','Expiry › Underlying › Position',['expiry','und']],['ccy','Currency › Underlying › Position',['ccy','und']],['flat','Position (flat)',[]]];
function inView(p){return(st.tab==='All products'||p.tab===st.tab)&&(!st.focus||p.und===st.focus)}
function agg(rows,label,depth,key){
  const nd={label,depth,key,kids:[],rows,leaf:false};
  const live=rows.filter(r=>inc(r.p));
  ['value','gross','notional','dUsd','gUsd','vega','theta','bwUsd','bwIdx','unreal','day','scen','tv'].concat(PLOTS.map(k=>'p'+k)).forEach(f=>{
    let s=0,any=false;for(const r of live){if(r[f]!=null){s+=r[f];any=true}}nd[f]=any?s:null});
  if(!scen)nd.scen=null;
  const unds=new Set(rows.map(r=>r.und));
  if(unds.size===1){const r0=rows[0],u=r0.und;nd.und=u;['S','beta','corr','hv','sector','industry','country'].forEach(f=>nd[f]=r0[f]);
    nd.dUnits=live.reduce((s,r)=>s+r.dUnits,0);nd.gUnits=live.reduce((s,r)=>s+r.gUnits,0);
    const m=futMult(u),h=-nd.dUnits/m;nd.hedge=Math.abs(h)<(m>1?0.05:0.5)?'flat':(h>0?'Buy ':'Sell ')+(m>1?Math.abs(h).toFixed(2)+' fut':nf0.format(Math.abs(h))+' sh')}
  nd.vec=live.length?sumVec(live.map(r=>r.p)):null;nd.var=nd.vec?varES(nd.vec,st.conf)[0]:null;
  return nd}
function addPct(o){const b=st.pct==='nlv'?NLV:GMV;o.valPct=o.value==null?null:o.value/b;o.dPct=o.dUsd==null?null:o.dUsd/b;o.bwPct=o.bwUsd==null?null:o.bwUsd/b;
  if(o.kids)o.kids.forEach(addPct);return o}
function build(rows,dims,depth,pfx){
  if(!dims.length)return sortRows(rows.map(r=>Object.assign(r,{depth,key:pfx+'|'+r.p.key})));
  const [d,...rest]=dims,f=DIMS[d][1],m=new Map();
  rows.forEach(r=>{const k=f(r.p)||'–';if(!m.has(k))m.set(k,[]);m.get(k).push(r)});
  const out=[];m.forEach((rs,k)=>{const nd=agg(rs,k,depth,pfx+'|'+k);nd.dim=d;nd.kids=build(rs,rest,depth+1,nd.key);out.push(nd)});
  return sortRows(out)}
function sortRows(a){
  if(!st.sort)return a.sort((x,y)=>Math.abs(y.dUsd||0)-Math.abs(x.dUsd||0));          // default: biggest risk first (gross delta dollars)
  const {k,dir}=st.sort,sg=dir==='▲'?1:-1;
  return a.sort((x,y)=>{const u=x[k],v=y[k];if(u==null&&v==null)return 0;if(u==null)return 1;if(v==null)return-1;return(typeof u==='string'?u.localeCompare(v):u-v)*sg})}
const isOpen=(nd,ndims)=>{const def=nd.depth<ndims-1;return toggled.has(nd.key)?!def:def};

function renderTree(){
  const rep=REPORTS.find(r=>r[0]===st.report),dims=st.report==='custom'?st.dims:rep[2];
  const rows=all().filter(inView).map(calc);
  if(!rows.length)return'<div class="rn-pane"><h3>No positions</h3><div class="sub">Nothing held in '+esc(st.tab)+(st.focus?' for '+esc(st.focus):'')+'.</div></div>';
  const C=cols(),tot=addPct(agg(rows,st.tab==='All products'?'Portfolio':st.tab,-1,'T'));
  const tree=build(rows,dims,0,'T').map(addPct);
  let h='<table class="rn-t"><thead><tr class="gh"><th></th>';
  let prev=null,span=0;const gl=Object.fromEntries(GROUPS.concat([['scen','Scenario']]));const segs=[];
  C.forEach(c=>{if(c[0]!==prev){if(prev)segs.push([prev,span]);prev=c[0];span=0}span++});if(prev)segs.push([prev,span]);
  segs.forEach(([g,n])=>{h+='<th colspan="'+n+'">'+esc(gl[g])+'</th>'});
  h+='</tr><tr class="ch"><th data-k="label">'+(dims.length?dims.map(d=>DIMS[d][0]).join(' › ')+' › ':'')+'Position</th>';
  C.forEach(c=>{const s=st.sort&&st.sort.k===c[1];h+='<th data-k="'+c[1]+'" title="'+esc(c[5])+'"'+(s?' class="sorted" data-dir="'+st.sort.dir+'"':'')+'>'+esc(c[2])+'</th>'});
  h+='</tr></thead><tbody>';
  const cell=(o,c)=>{const [g,k,,kind,ag]=c;if(!o.leaf&&ag==='leaf')return'<td></td>';if(!o.leaf&&(ag==='ufirst'||ag==='usum')&&o.und==null)return'<td></td>';
    if(k==='scen'&&o.leaf&&!inc(o.p))return'<td><span class="na">–</span></td>';return'<td>'+fmt(o[k],kind)+'</td>'};
  const chk=(o)=>{if(o.leaf)return'<input type="checkbox" data-inc="'+o.p.key+'"'+(inc(o.p)?' checked':'')+' title="Include in every figure (what-if)">';
    const ks=o.rows.map(r=>r.p.key),n=ks.filter(k=>!excl.has(k)).length;return'<input type="checkbox" data-incg="'+ks.join(',')+'"'+(n===ks.length?' checked':'')+(n>0&&n<ks.length?' data-mixed="1"':'')+'>'};
  h+='<tr class="tot'+(st.pin?' pin':'')+'"><td>'+chk(tot)+esc(tot.label)+' <span class="tag">'+rows.filter(r=>inc(r.p)).length+'/'+rows.length+'</span></td>'+C.map(c=>cell(tot,c)).join('')+'</tr>';
  const walk=(list)=>{list.forEach(o=>{
    const pad='<span class="ind" style="width:'+(o.depth*16)+'px"></span>';
    if(o.leaf){const p=o.p,tags=(p.wi?'<span class="tag y">WHAT-IF</span><button class="tag" data-delwi="'+p.key+'" title="Remove">×</button>':'')+(p.iv_src&&p.iv_src.startsWith('fallback')?'<span class="tag y" title="'+esc(p.iv_src)+'">vol?</span>':'')+(p.stale?'<span class="tag y">stale mark</span>':'')+(p.unreal_src&&p.unreal_src!=='IBKR'?'<span class="tag" title="'+esc(p.unreal_src)+'">calc</span>':'');
      h+='<tr class="'+(inc(p)?'':'off')+(p.wi?' wi':'')+'"><td>'+pad+'<span class="tg"></span>'+chk(o)+esc(p.sym)+' <span class="tag">'+esc(p.st==='WHATIF'?'WI':p.st)+'</span>'+tags+'</td>'+C.map(c=>cell(o,c)).join('')+'</tr>'}
    else{const op=isOpen(o,dims.length);h+='<tr class="g'+Math.min(2,o.depth+1)+'"><td>'+pad+'<span class="tg" data-tg="'+esc(o.key)+'">'+(op?'▾':'▸')+'</span>'+chk(o)+esc(o.label)
      +(o.dim==='und'&&U[o.label]?' <span class="tag" title="'+esc(U[o.label].name)+'">'+esc(U[o.label].tab.split(' ')[0])+'</span>':'')+'</td>'+C.map(c=>cell(o,c)).join('')+'</tr>';if(op)walk(o.kids)}})};
  walk(tree);h+='</tbody></table>';return h}

/* ---------- other reports ---------- */
function curPos(){return all().filter(p=>inc(p)&&inView(p))}
function renderMat(){
  const ms=[['dUsd','Delta Dollars'],['bwUsd','β-Wtd Delta $'],['gUsd','Gamma Dollars'],['vega','Vega'],['theta','Theta'],['value','Value'],['day','P&L for Day'],['var','VAR (standalone)']];
  const rows=curPos().map(calc);const mats=[...new Set(rows.map(r=>r.p.exp?r.p.exp.slice(0,4)+'-'+r.p.exp.slice(4,6)+'-'+r.p.exp.slice(6):'No expiry'))].sort((a,b)=>a==='No expiry'?-1:b==='No expiry'?1:a.localeCompare(b));
  const unds=[...new Set(rows.map(r=>r.und))].sort();const mk=r=>r.p.exp?r.p.exp.slice(0,4)+'-'+r.p.exp.slice(4,6)+'-'+r.p.exp.slice(6):'No expiry';
  const val=rs=>{if(!rs.length)return null;if(st.mat==='var')return varES(sumVec(rs.map(r=>r.p)),st.conf)[0];return rs.reduce((s,r)=>s+(r[st.mat]||0),0)};
  const kind=st.mat==='day'?'pl':'money';
  let h='<div class="rn-pane"><h3>Measure by Underlying and Maturity</h3><div class="sub">Rows are underlyings, columns are expiries (stocks sit in “No expiry”). Measure: <select id="rn-matsel">'+ms.map(m=>'<option value="'+m[0]+'"'+(m[0]===st.mat?' selected':'')+'>'+m[1]+'</option>').join('')+'</select></div>';
  h+='<div style="overflow:auto"><table class="rn-t"><thead><tr class="ch" style="top:0"><th>Underlying</th>'+mats.map(m=>'<th>'+m+'</th>').join('')+'<th>Total</th></tr></thead><tbody>';
  unds.forEach(u=>{const ru=rows.filter(r=>r.und===u);h+='<tr><td>'+esc(u)+'</td>'+mats.map(m=>'<td>'+fmt(val(ru.filter(r=>mk(r)===m)),kind)+'</td>').join('')+'<td><b>'+fmt(val(ru),kind)+'</b></td></tr>'});
  h+='<tr class="tot"><td>Total</td>'+mats.map(m=>'<td>'+fmt(val(rows.filter(r=>mk(r)===m)),kind)+'</td>').join('')+'<td>'+fmt(val(rows),kind)+'</td></tr></tbody></table></div></div>';return h}
function moveFor(p,x,mode){return Math.max(-0.99,mode==='und'||mode==='equal'?x:betaOf(p.und)*x)}
function renderPV(){
  const PX=[-15,-12,-9,-6,-3,0,3,6,9,12,15],VX=[-30,-20,-10,0,10,20,30];
  const unds=[...new Set(curPos().map(p=>p.und))].sort();const sel=st.pvU&&unds.includes(st.pvU)?st.pvU:'';
  const ps=curPos().filter(p=>!sel||p.und===sel),mode=sel?'und':st.agg;
  const cellv=(x,vc)=>ps.reduce((s,p)=>s+p.n*(unitPx(p,p.S*(1+moveFor(p,x/100,mode)),p.T,p.iv==null?null:Math.max(0.005,p.iv*(1+vc/100)))-p.b),0);
  const M=PX.map(x=>VX.map(v=>cellv(x,v)));const mx=Math.max(1,...M.flat().map(Math.abs));
  let h='<div class="rn-pane"><h3>Measure by Price Change and Volatility Change</h3><div class="sub">P&L now against today if the underlying moves by the row and implied vols change by the column (relative). Portfolio rows move each underlying '+(st.agg==='beta'?'by its beta × the '+st.ref+' move':'by the same percentage')+' (Settings › Graph aggregation). Underlying: <select id="rn-pvsel"><option value="">Portfolio</option>'+unds.map(u=>'<option'+(u===sel?' selected':'')+'>'+esc(u)+'</option>').join('')+'</select></div>';
  h+='<div style="overflow:auto"><table class="rn-t"><thead><tr class="ch" style="top:0"><th>'+(sel?esc(sel):(st.agg==='beta'?st.ref:'Each underlying'))+' move ↓ / vol →</th>'+VX.map(v=>'<th>'+(v>0?'+':'')+v+'%</th>').join('')+'</tr></thead><tbody>';
  PX.forEach((x,i)=>{h+='<tr'+(x===0?' class="g2"':'')+'><td>'+(x>0?'+':'')+x+'%</td>'+M[i].map(v=>{const a=Math.min(1,Math.abs(v)/mx)*0.55;return'<td class="heat" style="background:'+(v>=0?'rgba(76,195,138,'+a+')':'rgba(242,85,90,'+a+')')+';color:#e8ecf1">'+nf0.format(v)+'</td>'}).join('')+'</tr>'});
  return h+'</tbody></table></div></div>'}
function renderStats(){
  const ps=all().filter(inc),rs=ps.map(calc),lin=rs.filter(r=>r.p.st!=='FUT'&&r.p.st!=='WHATIF');
  const L=lin.filter(r=>r.value>0).reduce((s,r)=>s+r.value,0),S=lin.filter(r=>r.value<0).reduce((s,r)=>s+r.value,0);
  const fut=rs.filter(r=>r.p.st==='FUT').reduce((s,r)=>s+r.value,0),sum=f=>rs.reduce((s,r)=>s+(r[f]||0),0),gsum=f=>rs.reduce((s,r)=>s+Math.abs(r[f]||0),0);
  const byU={};rs.forEach(r=>{byU[r.und]=(byU[r.und]||0)+Math.abs(r.dUsd)});const top=Object.entries(byU).sort((a,b)=>b[1]-a[1]);const gd=gsum('dUsd')||1;
  const vec=sumVec(ps);const sorted=[...vec].sort((a,b)=>a-b);const mrg=marg();
  const kv=(k,v)=>'<tr><td>'+k+'</td><td>'+v+'</td></tr>',hd=k=>'<tr class="h"><td colspan="2">'+k+'</td></tr>';
  let a='<table class="rn-kv">'+hd('Exposure (included positions)')+kv('Long gross value (stocks + options)',$$(L))+kv('Short gross value',$$(S))+kv('Net value',$$(L+S))+kv('Futures notional (net)',$$(fut))
    +kv('Net delta $',$$(sum('dUsd')))+kv('Gross delta $',$$(gd))+kv('Net β-weighted delta $ ('+st.ref+')',$$(sum('bwUsd')))+kv('Gross β-weighted delta $',$$(gsum('bwUsd')))
    +kv('Gamma $ (1% move)',$$(sum('gUsd')))+kv('Vega $ / vol pt',$$(sum('vega')))+kv('Theta $ / day',$$(sum('theta')))+'</table>';
  let b='<table class="rn-kv">'+hd('Concentration')+kv('Positions / underlyings',ps.length+' / '+Object.keys(byU).length)+top.slice(0,5).map(([u,v])=>kv(esc(u)+' share of gross delta $',(v/gd*100).toFixed(1)+'%')).join('')
    +hd('Risk')+['95','99','99.5'].map(c=>{const[v,e]=varES(vec,c);return kv('VAR / ES '+c+'% (1 day)',$$(v)+' / '+$$(e))}).join('')
    +kv('Worst of the 504 days (full revaluation)',$$(sorted[0]))+kv('Best of the 504 days',$$(sorted[NS-1]))
    +hd('Account ('+mrg.name+')')+kv('Net liquidation',$$(NLV))+kv('Maintenance margin',$$(mrg.maint)+' · '+(mrg.maint/NLV*100).toFixed(1)+'% NLV')+kv('Initial margin',$$(mrg.init))
    +kv('Excess liquidity (IBKR)',$$(D.account.excess||0))+'</table>';
  return'<div class="rn-pane"><h3>Portfolio Statistics</h3><div class="sub">Included positions only (untick a position to see the book without it). Gross value excludes futures notional, as IBKR’s gross position value does.</div><div class="rn-grid2"><div>'+a+'</div><div>'+b+'</div></div></div>'}
function renderVar(){
  const ps=all().filter(inc),vec=sumVec(ps),c=st.conf,[v,e]=varES(vec,c),q=-v;
  const unds=[...new Set(ps.map(p=>p.und))];const tail=[];for(let k=0;k<NS;k++)if(vec[k]<=q)tail.push(k);
  const rowsU=unds.map(u=>{const uv=sumVec(ps.filter(p=>p.und===u));const sa=varES(uv,c);const ctb=tail.length?-tail.reduce((s,k)=>s+uv[k],0)/tail.length:0;return[u,sa[0],sa[1],ctb]}).sort((a,b)=>b[3]-a[3]);
  const worst=[...vec.keys()].sort((a,b)=>vec[a]-vec[b]).slice(0,10),refr=D.ref[st.ref].ret;
  // histogram
  const lo=Math.min(...vec),hi=Math.max(...vec),nb=40,w=(hi-lo)/nb||1,bins=new Array(nb).fill(0);vec.forEach(x=>bins[Math.min(nb-1,Math.floor((x-lo)/w))]++);
  const W=640,H=180,bm=Math.max(...bins);let svg='<svg viewBox="0 0 '+W+' '+(H+30)+'" style="width:100%;max-width:720px;height:auto">';
  bins.forEach((n,i)=>{const x0=lo+i*w,bh=n/bm*H;svg+='<rect x="'+(i*W/nb+1)+'" y="'+(H-bh)+'" width="'+(W/nb-2)+'" height="'+bh+'" fill="'+(x0+w<=q?'#f2555a':x0<0?'#f2555a88':'#4cc38a88')+'"><title>'+$$(x0)+' to '+$$(x0+w)+': '+n+' days</title></rect>'});
  const xq=(q-lo)/(hi-lo)*W;svg+='<line x1="'+xq+'" x2="'+xq+'" y1="0" y2="'+H+'" stroke="#e5b454" stroke-dasharray="4 3"/><text x="'+(xq+4)+'" y="12">VAR '+c+'% '+$$(v)+'</text>';
  svg+='<text x="0" y="'+(H+18)+'">'+$$(lo)+'</text><text x="'+W+'" y="'+(H+18)+'" text-anchor="end">'+$$(hi)+'</text></svg>';
  let h='<div class="rn-pane"><h3>Value at Risk Report</h3><div class="sub">Historical simulation: today’s included positions revalued in full on each of the last '+NS+' daily moves of their own underlyings ('+D.scen_dates[0]+' to '+D.scen_dates[NS-1]+'), one day of time decay, implied vols held. VAR is the loss at the '+c+'% point of those '+NS+' outcomes; Expected Shortfall is the average loss beyond it. IBKR’s own VAR method is not published in the pages we read; this is ours.</div>';
  h+='<div class="rn-grid2"><div><table class="rn-kv"><tr class="h"><td>Confidence</td><td>VAR &nbsp;/&nbsp; ES</td></tr>'+['95','99','99.5'].map(cc=>{const[a,b]=varES(vec,cc);return'<tr><td>'+cc+'%'+(cc===c?' ←':'')+'</td><td>'+$$(a)+' &nbsp;/&nbsp; '+$$(b)+'</td></tr>'}).join('')+'<tr><td>VAR '+c+'% as % of NLV</td><td>'+(v/NLV*100).toFixed(2)+'%</td></tr></table>'+svg+'</div>';
  h+='<div><table class="rn-t" style="min-width:0"><thead><tr class="ch" style="top:0"><th>Underlying</th><th title="this underlying alone">VAR '+c+'%</th><th>ES '+c+'%</th><th title="average P&L of this underlying on the portfolio’s tail days; the column sums to the portfolio ES">Contribution to ES</th></tr></thead><tbody>'
    +rowsU.map(r=>'<tr><td>'+esc(r[0])+'</td><td>'+nf0.format(r[1])+'</td><td>'+nf0.format(r[2])+'</td><td>'+nf0.format(r[3])+'</td></tr>').join('')
    +'<tr class="tot"><td>Portfolio</td><td>'+nf0.format(v)+'</td><td>'+nf0.format(e)+'</td><td>'+nf0.format(rowsU.reduce((s,r)=>s+r[3],0))+'</td></tr></tbody></table>';
  h+='<h3 style="margin-top:14px">The 10 worst days for today’s book</h3><table class="rn-t" style="min-width:0"><thead><tr class="ch" style="top:0"><th>Date</th><th>Book P&L</th><th>'+st.ref+' that day</th></tr></thead><tbody>'
    +worst.map(k=>'<tr><td>'+D.scen_dates[k]+'</td><td>'+fmt(vec[k],'pl')+'</td><td>'+(refr[k]==null?'–':(refr[k]*100).toFixed(2)+'%')+'</td></tr>').join('')+'</tbody></table></div></div></div>';
  return h}
function renderPie(){
  const rs=curPos().map(calc),by={};rs.forEach(r=>{if(r.day!=null)by[r.und]=(by[r.und]||0)+r.day});
  const ent=Object.entries(by).filter(e=>Math.abs(e[1])>=1).sort((a,b)=>b[1]-a[1]);const gains=ent.filter(e=>e[1]>0),loss=ent.filter(e=>e[1]<0).reverse();
  const pal=['#4cc38a','#7fb2e5','#e5b454','#c792ea','#56d4c0','#ff8fb1','#f2a65a','#9ecbff','#b5e48c','#e8ecf1','#98a2b0'];
  const donut=(list,title)=>{const tot=list.reduce((s,e)=>s+Math.abs(e[1]),0);if(!tot)return'<div><h3>'+title+'</h3><div class="sub">None.</div></div>';
    let a=0,svg='<svg viewBox="-110 -110 220 220" style="width:220px;height:220px">';
    list.forEach((e,i)=>{const f=Math.abs(e[1])/tot,a2=a+f*2*Math.PI,lg=f>0.5?1:0,r=100,ri=58,p=(ang,rr)=>[rr*Math.sin(ang),-rr*Math.cos(ang)];
      const[x1,y1]=p(a,r),[x2,y2]=p(a2,r),[x3,y3]=p(a2,ri),[x4,y4]=p(a,ri);
      svg+=f>0.9999?'<circle r="79" fill="none" stroke="'+pal[i%pal.length]+'" stroke-width="42"><title>'+esc(e[0])+' '+$$(e[1])+'</title></circle>'
        :'<path d="M'+x1+' '+y1+'A'+r+' '+r+' 0 '+lg+' 1 '+x2+' '+y2+'L'+x3+' '+y3+'A'+ri+' '+ri+' 0 '+lg+' 0 '+x4+' '+y4+'Z" fill="'+pal[i%pal.length]+'" stroke="#0e131a" stroke-width="1.5"><title>'+esc(e[0])+' '+$$(e[1])+'</title></path>';a=a2});
    svg+='<text text-anchor="middle" y="5" style="font-size:15px;font-weight:800;fill:#e8ecf1">'+$$(list.reduce((s,e)=>s+e[1],0))+'</text></svg>';
    return'<div><h3>'+title+'</h3><div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap">'+svg+'<table class="rn-kv" style="width:auto">'+list.map((e,i)=>'<tr><td><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:'+pal[i%pal.length]+';margin-right:6px"></span>'+esc(e[0])+'</td><td>'+fmt(e[1],'pl')+'</td></tr>').join('')+'</table></div></div>'};
  const dd=[...new Set(rs.map(r=>r.p.pnl_day_d).filter(Boolean))].sort();
  return'<div class="rn-pane"><h3>P&L Pie Chart</h3><div class="sub">P&L for Day by underlying, from each position’s own daily mark record'+(dd.length?' (marked '+dd[dd.length-1]+')':'')+'. Gains and losses are drawn separately so neither hides the other.</div><div class="rn-grid2">'+donut(gains,'Gains')+donut(loss,'Losses')+'</div></div>'}

/* ---------- margin ---------- */
function marg(){return st.margin==='pm'&&D.pm.maint!=null?{name:'AQI portfolio-margin model',maint:D.pm.maint,init:D.pm.init}:{name:'IBKR account',maint:D.account.maint,init:D.account.init}}

/* ---------- dashboard ---------- */
function renderDash(){
  const ps=all().filter(inc),rs=ps.map(calc),vec=sumVec(ps),[v,e]=varES(vec,st.conf),m=marg();
  const gd=rs.reduce((s,r)=>s+Math.abs(r.dUsd),0),avgB=gd?rs.reduce((s,r)=>s+r.beta*Math.abs(r.dUsd),0)/gd:0,bw=rs.reduce((s,r)=>s+r.bwUsd,0);
  const today=D.bn&&D.bn.today!=null?D.bn.today:null,openDay=P.reduce((s,p)=>s+(p.pnl_day||0),0);
  const T=(l,val,s,tip,cls)=>'<div class="rn-tile'+(cls?' '+cls:'')+'" title="'+esc(tip)+'"><div class="l">'+l+'</div><div class="v">'+val+'</div><div class="s">'+s+'</div></div>';
  let h=T('Net Liquidation',$$(NLV),'IBKR · '+esc(D.account.checked||''),'IBKR net liquidation value from the read-only sync')
   +T('P&L',today==null?'–':'<span style="color:'+(today>=0?'#4cc38a':'#f2555a')+'">'+$$(today)+'</span>','open positions '+$$(openDay)+(today==null?'':' · other '+$$(today-openDay)),'Today = book_numbers Today, the Cockpit headline: NLV change'+(D.bn&&D.bn.today_ref?' since '+D.bn.today_ref:'')+'. Open positions = the sum of P&L for Day on the positions held now (all of them, ticked or not). Other = trades closed today, commissions, interest and anything else that moved NLV.')
   +T('Maintenance Margin',$$(m.maint),(m.maint/NLV*100).toFixed(1)+'% NLV · '+(st.margin==='pm'?'PM model':'IBKR'),'Margin menu chooses IBKR’s actual requirement or the AQI portfolio-margin model')
   +T('Initial Margin',$$(m.init),(m.init/NLV*100).toFixed(1)+'% NLV','')
   +T('VAR',$$(v),st.conf+'% · 1 day · '+(v/NLV*100).toFixed(2)+'% NLV','historical simulation, full revaluation, 504 days')
   +T('Expected Shortfall',$$(e),'avg loss beyond VAR','')
   +T('Average Beta',avgB.toFixed(2),'vs '+st.ref+', |delta $|-weighted','average of position betas weighted by gross delta dollars')
   +T('Portfolio Beta',(bw/NLV).toFixed(2),'β-wtd delta $ ÷ NLV','beta-weighted delta dollars over net liquidation: the book moves about this many % for a 1% move in '+st.ref);
  if(scen){const sp=rs.reduce((s,r)=>s+(r.scen||0),0);h+=T('Scenario P&L','<span style="color:'+(sp>=0?'#4cc38a':'#f2555a')+'">'+$$(sp)+'</span>',scenTxt(),'custom scenario against now','sc')}
  const nw=D.warnings.length+(parity.bad?1:0);
  h+='<div class="rn-icons"><button class="rn-ic" id="rn-warn" title="Warnings">⚠'+(nw?'<span class="n">'+nw+'</span>':'')+'</button><button class="rn-ic" id="rn-refresh" title="Reload (built '+esc(D.asof)+')">⟳</button><button class="rn-ic" id="rn-infob" title="How these numbers are made">ⓘ</button></div>';
  $('rn-dash').innerHTML=h;
  $('rn-warn').onclick=showWarn;$('rn-refresh').onclick=()=>location.reload();$('rn-infob').onclick=showInfo}
function scenTxt(){if(!scen)return'';const p=[];if(scen.setP!=null)p.push(scen.und+' at '+scen.setP);else if(scen.dP)p.push((scen.und==='__all'?'all':scen.und)+' '+(scen.dP>0?'+':'')+scen.dP+'%');
  if(scen.dVr)p.push('vol '+(scen.dVr>0?'+':'')+scen.dVr+'%');if(scen.dVa)p.push('vol '+(scen.dVa>0?'+':'')+scen.dVa+' pts');if(scen.days)p.push('+'+scen.days+'d');return p.join(' · ')||'no change'}

/* ---------- menus ---------- */
function menus(){
  const ck=b=>'<span class="ck">'+(b?'✓':'')+'</span>';
  const M=[
   ['Portfolio','<div class="hdr">Positions</div><button data-a="incall">'+ck(0)+'Include all positions</button><button data-a="excall">'+ck(0)+'Exclude all positions</button><button data-a="addwi">'+ck(0)+'Add what-if position…</button><button data-a="clrwi">'+ck(0)+'Clear what-if positions ('+WI.length+')</button><hr><button data-a="csv">'+ck(0)+'Export report to CSV</button>'],
   ['Edit','<button data-a="beta">'+ck(0)+'Edit Beta Values…</button><button data-a="betareset">'+ck(0)+'Reset betas to computed</button><hr><button data-a="scen">'+ck(!!scen)+'Custom scenario…</button><button data-a="scenclr">'+ck(0)+'Clear scenario</button>'],
   ['Report',REPORTS.map(r=>'<button data-rep="'+r[0]+'">'+ck(st.report===r[0])+r[1]+'</button>').join('')],
   ['Dimensions','<div class="hdr">Drill-down order</div>'+DIMSETS.map(d=>'<button data-dim="'+d[0]+'">'+ck(st.report==='custom'&&st.dims.join()===d[2].join())+d[1]+'</button>').join('')],
   ['Metrics','<div class="hdr">Column groups</div>'+GROUPS.map(g=>'<button data-grp="'+g[0]+'">'+ck(st.groups.includes(g[0]))+g[1]+'</button>').join('')],
   ['View','<button data-a="graph">'+ck(st.graph)+'Portfolio Relative P&L graph</button><button data-a="pin">'+ck(st.pin)+'Pin first row</button><hr><div class="hdr">Percentages of</div><button data-pct="nlv">'+ck(st.pct==='nlv')+'Net liquidation (NLV)</button><button data-pct="gmv">'+ck(st.pct==='gmv')+'Gross market value (GMV)</button>'],
   ['Settings','<div class="hdr">Confidence level (VAR, ES, graph)</div>'+['95','99','99.5'].map(c=>'<button data-conf="'+c+'">'+ck(st.conf===c)+c+'%</button>').join('')
     +'<div class="hdr">Beta reference index</div>'+Object.keys(D.ref).map(k=>'<button data-ref="'+k+'">'+ck(st.ref===k)+k+' ('+esc(D.ref[k].sym)+')</button>').join('')
     +'<div class="hdr">Graph aggregation</div><button data-agg="beta">'+ck(st.agg==='beta')+'Beta weighted (x = '+st.ref+' move)</button><button data-agg="equal">'+ck(st.agg==='equal')+'Equal percentage</button>'
     +'<div class="hdr">Graph range</div>'+[10,20,30,50].map(r=>'<button data-rng="'+r+'">'+ck(st.range===r)+'±'+r+'%</button>').join('')],
   ['Margin','<div class="hdr">Reference margin</div><button data-mrg="ibkr">'+ck(st.margin==='ibkr')+'My account (IBKR actual requirement)</button><button data-mrg="pm"'+(D.pm.maint==null?' disabled':'')+'>'+ck(st.margin==='pm')+'Portfolio margin (AQI PM model'+(D.pm.asof?', '+esc(D.pm.asof):'')+')</button>'],
  ];
  $('rn-menubar').innerHTML=M.map(m=>'<div class="rn-menu"><button aria-haspopup="true">'+m[0]+'</button><div class="rn-drop">'+m[1]+'</div></div>').join('')
    +'<div class="rn-ttl"><b>Risk Navigation</b><span>'+esc(D.account_id||'')+'</span><span class="chip b">AQI model on IBKR data</span><span class="chip'+(D.account.connected?'':' y')+'">'+(D.account.connected?'sync live':'last sync '+esc(D.account.checked||'?'))+'</span></div>'}
document.addEventListener('click',e=>{
  const mb=e.target.closest('.rn-menu>button');document.querySelectorAll('.rn-menu.open').forEach(m=>{if(!mb||m!==mb.parentNode)m.classList.remove('open')});
  if(mb){mb.parentNode.classList.toggle('open');return}
  const b=e.target.closest('.rn-drop button');if(!b)return;b.closest('.rn-menu').classList.remove('open');const ds=b.dataset;
  if(ds.rep){st.report=ds.rep;st.sort=null;toggled.clear()}
  else if(ds.dim){const d=DIMSETS.find(x=>x[0]===ds.dim);st.report='custom';st.dims=d[2];toggled.clear()}
  else if(ds.grp){const i=st.groups.indexOf(ds.grp);if(i>=0)st.groups.splice(i,1);else st.groups.push(ds.grp);st.groups.sort((a,b)=>GROUPS.findIndex(g=>g[0]===a)-GROUPS.findIndex(g=>g[0]===b))}
  else if(ds.pct)st.pct=ds.pct;else if(ds.conf)st.conf=ds.conf;else if(ds.ref)st.ref=ds.ref;else if(ds.agg)st.agg=ds.agg;else if(ds.rng)st.range=+ds.rng;else if(ds.mrg)st.margin=ds.mrg;
  else if(ds.a){const a=ds.a;
    if(a==='incall')excl.clear();else if(a==='excall')all().forEach(p=>excl.add(p.key));else if(a==='addwi')return showAddWI();else if(a==='clrwi'){WI.length=0}
    else if(a==='csv')return csv();else if(a==='beta')return showBeta();else if(a==='betareset')st.betaOv={};else if(a==='scen'){$('rn-scen').hidden=false;renderScen();return}
    else if(a==='scenclr'){scen=null}else if(a==='graph')st.graph=!st.graph;else if(a==='pin')st.pin=!st.pin}
  save();renderAll()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){document.querySelectorAll('.rn-menu.open').forEach(m=>m.classList.remove('open'));$('rn-pop').classList.remove('on')}});

/* ---------- tabs + selector ---------- */
function renderTabs(){
  const cnt=t=>t==='All products'?all().length:all().filter(p=>p.tab===t).length;
  $('rn-tabs').innerHTML=TABS.map(t=>'<button role="tab" data-tab="'+t+'" class="'+(st.tab===t?'on':'')+(cnt(t)?'':' empty')+'">'+t+'<span class="c">'+cnt(t)+'</span></button>').join('');
  $('rn-tabs').querySelectorAll('button').forEach(b=>b.onclick=()=>{st.tab=b.dataset.tab;if(st.focus&&!all().some(p=>p.und===st.focus&&inView(p)))st.focus='';save();renderAll()})}
function renderSel(){
  const unds=[...new Set(all().filter(p=>st.tab==='All products'||p.tab===st.tab).map(p=>p.und))].sort();if(st.focus&&!unds.includes(st.focus))st.focus='';
  const rep=st.report==='custom'?'Custom: '+DIMSETS.find(d=>d[2].join()===st.dims.join())[1]:REPORTS.find(r=>r[0]===st.report)[1];
  $('rn-sel').innerHTML='<label>Report <select id="rn-rep">'+REPORTS.map(r=>'<option value="'+r[0]+'"'+(st.report===r[0]?' selected':'')+'>'+r[1]+'</option>').join('')+(st.report==='custom'?'<option value="custom" selected>'+esc(rep)+'</option>':'')+'</select></label>'
   +'<label>Underlying <select id="rn-focus"><option value="">All underlyings</option>'+unds.map(u=>'<option'+(u===st.focus?' selected':'')+'>'+esc(u)+'</option>').join('')+'</select></label>'
   +'<label>Confidence <select id="rn-conf">'+['95','99','99.5'].map(c=>'<option'+(c===st.conf?' selected':'')+'>'+c+'</option>').join('')+'</select></label>'
   +'<label>Beta reference <select id="rn-ref">'+Object.keys(D.ref).map(k=>'<option'+(k===st.ref?' selected':'')+'>'+k+'</option>').join('')+'</select></label>'
   +'<button class="btn'+(scen?' pri':'')+'" id="rn-scenb">'+(scen?'Scenario: '+esc(scenTxt()):'Custom scenario…')+'</button>'
   +(excl.size?'<span class="chip y">'+excl.size+' position'+(excl.size>1?'s':'')+' excluded</span>':'')+(WI.length?'<span class="chip b">'+WI.length+' what-if</span>':'');
  $('rn-rep').onchange=e=>{st.report=e.target.value;st.sort=null;toggled.clear();save();renderAll()};
  $('rn-focus').onchange=e=>{st.focus=e.target.value;save();renderAll()};
  $('rn-conf').onchange=e=>{st.conf=e.target.value;save();renderAll()};
  $('rn-ref').onchange=e=>{st.ref=e.target.value;save();renderAll()};
  $('rn-scenb').onclick=()=>{$('rn-scen').hidden=!$('rn-scen').hidden;renderScen()}}

/* ---------- report viewer ---------- */
function renderView(){
  const r=st.report,v=$('rn-view');
  v.innerHTML=r==='mat'?renderMat():r==='pv'?renderPV():r==='stats'?renderStats():r==='var'?renderVar():r==='pie'?renderPie():renderTree();
  v.querySelectorAll('input[data-mixed]').forEach(i=>i.indeterminate=true);
  const ms=$('rn-matsel');if(ms)ms.onchange=e=>{st.mat=e.target.value;save();renderView()};
  const pv=$('rn-pvsel');if(pv)pv.onchange=e=>{st.pvU=e.target.value;save();renderView()}}
$('rn-view').addEventListener('click',e=>{
  const t=e.target;
  if(t.dataset.tg){toggled.has(t.dataset.tg)?toggled.delete(t.dataset.tg):toggled.add(t.dataset.tg);renderView();return}
  if(t.dataset.delwi){const i=WI.findIndex(p=>p.key===t.dataset.delwi);if(i>=0)WI.splice(i,1);excl.delete(t.dataset.delwi);renderAll();return}
  const th=t.closest('thead tr.ch th[data-k]');if(th&&th.dataset.k!=='label'){const k=th.dataset.k;st.sort=st.sort&&st.sort.k===k?(st.sort.dir==='▼'?{k,dir:'▲'}:null):{k,dir:'▼'};save();renderView()}});
$('rn-view').addEventListener('change',e=>{const t=e.target;
  if(t.dataset.inc){t.checked?excl.delete(t.dataset.inc):excl.add(t.dataset.inc);renderAll()}
  else if(t.dataset.incg){const ks=t.dataset.incg.split(',');ks.forEach(k=>t.checked?excl.delete(k):excl.add(k));renderAll()}});

/* ---------- custom scenario panel ---------- */
function renderScen(){
  const el=$('rn-scen');if(el.hidden)return;const s=scen||{und:'__all',dP:0,setP:null,dVr:0,dVa:0,days:0};
  const unds=[...new Set(all().map(p=>p.und))].sort();const d0=new Date();
  el.innerHTML='<button class="x" style="float:right;color:#98a2b0;font-size:16px" id="rn-scx" title="Close">×</button><h3>Custom scenario</h3>'
   +'<div class="row"><span>Underlying</span><select id="sc-u"><option value="__all">All underlyings</option>'+unds.map(u=>'<option'+(u===s.und?' selected':'')+'>'+esc(u)+'</option>').join('')+'</select></div>'
   +'<div class="grp">Underlying price</div>'
   +'<div class="row"><span>Chg %</span><input type="number" id="sc-dp" step="0.5" value="'+(s.setP==null?s.dP:0)+'"></div>'
   +'<div class="row"><span>ExpV (price)</span><input type="number" id="sc-sp" step="any" placeholder="'+(s.und!=='__all'?U[s.und].S.toFixed(2):'one underlying only')+'" value="'+(s.setP==null?'':s.setP)+'"'+(s.und==='__all'?' disabled':'')+'></div>'
   +'<div class="grp">Volatility</div>'
   +'<div class="row"><span>Chg % (rel.)</span><input type="number" id="sc-vr" step="5" value="'+s.dVr+'"></div>'
   +'<div class="row"><span>Chg (vol pts)</span><input type="number" id="sc-va" step="1" value="'+s.dVa+'"></div>'
   +'<div class="grp">Date</div>'
   +'<div class="row"><span>Days forward</span><input type="number" id="sc-dd" min="0" max="400" step="1" value="'+s.days+'"></div><div class="row"><span>Scenario date</span><b id="sc-date" style="color:#e8ecf1"></b></div>'
   +'<div class="acts"><button class="btn pri" id="sc-ap">Apply</button><button class="btn" id="sc-rs">Reset</button></div>'
   +'<div class="note">Every column, the dashboard and the graph re-price under the scenario (Black-Scholes / Black-76 on today’s implied vols). A “Scenario P&L” column and dashboard tile show the change against now. ExpV sets one underlying’s price; for futures it scales every contract month by the same ratio. Nothing here touches an order.</div>';
  const dt=()=>{const n=+$('sc-dd').value||0,x=new Date(d0.getTime()+n*864e5);$('sc-date').textContent=x.toISOString().slice(0,10)};dt();
  $('sc-dd').oninput=dt;$('sc-u').onchange=e=>{const sp=$('sc-sp');sp.disabled=e.target.value==='__all';sp.value='';sp.placeholder=e.target.value==='__all'?'one underlying only':U[e.target.value].S.toFixed(2)};
  $('rn-scx').onclick=()=>{el.hidden=true};
  $('sc-ap').onclick=()=>{const u=$('sc-u').value,sp=$('sc-sp').value;scen={und:u,dP:+$('sc-dp').value||0,setP:(u!=='__all'&&sp!=='')?+sp:null,dVr:+$('sc-vr').value||0,dVa:+$('sc-va').value||0,days:Math.max(0,+$('sc-dd').value||0)};
    if(!scen.dP&&scen.setP==null&&!scen.dVr&&!scen.dVa&&!scen.days)scen=null;renderAll()};
  $('sc-rs').onclick=()=>{scen=null;renderAll()}}

/* ---------- Portfolio Relative P&L graph ---------- */
const CURVES=[['base','Now','#e8ecf1',''],['t1','1 day later','#7fb2e5','5 4'],['vu','Vol +15%','#4cc38a',''],['vd','Vol −15%','#f2555a',''],['vc','Vol-coordinated','#c792ea','2 3']];
function volCo(v,mv,T){const m=Math.abs(mv)*100,days=(T||0)*365,w=Math.min(1,Math.max(0,(days-30)/335));
  const k=mv<0?10+(2-10)*w:1+(0.2-1)*w;return Math.min(5,Math.max(0.01,v*(1+(mv<0?1:-1)*k*m/100)))}
let G=null;
function renderGraph(){
  const el=$('rn-graph');if(!st.graph){el.hidden=true;return}el.hidden=false;
  const ps=all().filter(p=>inc(p)&&inView(p)),single=st.focus||'',mode=single?'und':st.agg,R0=st.range,N=61;
  const xs=[...Array(N).keys()].map(j=>-R0+2*R0*j/(N-1));
  const ys={};CURVES.forEach(([c])=>{ys[c]=xs.map(x=>ps.reduce((s,p)=>{const mv=moveFor(p,x/100,mode),S=p.S*(1+mv);let T=p.T,v=p.iv;
    if(c==='t1'&&T!=null)T=Math.max(0,T-1/365);if(v!=null){if(c==='vu')v*=1.15;else if(c==='vd')v*=0.85;else if(c==='vc')v=volCo(v,mv,p.T)}
    return s+p.n*(unitPx(p,S,T,v)-p.b)},0))});
  const sig=single?sd(U[single].ret):sd(D.ref[st.ref].ret),ci=Z[st.conf]*sig*100;
  G={xs,ys,ci,mode,single};
  const xl=single?single+' move':(mode==='beta'?st.ref+' move (each underlying × its beta)':'Equal % move in every underlying');
  el.innerHTML='<div class="bar"><b>Portfolio Relative P&L</b><span class="chip">'+esc(single||st.tab)+'</span><span style="color:#98a2b0">x: '+esc(xl)+' · y: P&L against now</span>'
   +'<div class="rn-lg">'+CURVES.map(([c,l,col,da])=>'<button data-cv="'+c+'" class="'+(st.curves[c]?'':'off')+'"><i style="border-color:'+col+(da?';border-top-style:dashed':'')+'"></i>'+l+'</button>').join('')
   +'<button disabled><i style="border-color:#e5b454;border-top-style:dashed"></i>'+st.conf+'% 1-day range (±'+ci.toFixed(1)+'%)</button></div></div><svg class="rn-svg" id="rn-svg"></svg>';
  el.querySelectorAll('[data-cv]').forEach(b=>b.onclick=()=>{st.curves[b.dataset.cv]=st.curves[b.dataset.cv]?0:1;save();renderGraph()});
  drawGraph()}
function drawGraph(){
  const svg=$('rn-svg');if(!svg||!G)return;const W=svg.clientWidth||900,H=300,ml=72,mr=14,mt=12,mb=30;svg.setAttribute('viewBox','0 0 '+W+' '+H);
  const on=CURVES.filter(c=>st.curves[c[0]]);const vals=on.flatMap(c=>G.ys[c[0]]);let lo=Math.min(0,...vals),hi=Math.max(0,...vals);if(hi-lo<1){hi+=1;lo-=1}const pad=(hi-lo)*0.06;lo-=pad;hi+=pad;
  const R0=st.range,X=x=>ml+(x+R0)/(2*R0)*(W-ml-mr),Y=y=>mt+(hi-y)/(hi-lo)*(H-mt-mb);
  const step=(()=>{const r=(hi-lo)/5,p=Math.pow(10,Math.floor(Math.log10(r))),m=r/p;return(m<1.5?1:m<3.5?2:m<7.5?5:10)*p})();
  let s='';for(let y=Math.ceil(lo/step)*step;y<=hi;y+=step)s+='<line x1="'+ml+'" x2="'+(W-mr)+'" y1="'+Y(y)+'" y2="'+Y(y)+'" stroke="#1d2631"/><text x="'+(ml-6)+'" y="'+(Y(y)+4)+'" text-anchor="end">'+$$(y)+'</text>';
  const xt=R0<=10?2:R0<=20?5:10;for(let x=-R0;x<=R0;x+=xt)s+='<line x1="'+X(x)+'" x2="'+X(x)+'" y1="'+mt+'" y2="'+(H-mb)+'" stroke="#161e28"/><text x="'+X(x)+'" y="'+(H-10)+'" text-anchor="middle">'+(x>0?'+':'')+x+'%</text>';
  s+='<line x1="'+ml+'" x2="'+(W-mr)+'" y1="'+Y(0)+'" y2="'+Y(0)+'" stroke="#3a4656"/><line x1="'+X(0)+'" x2="'+X(0)+'" y1="'+mt+'" y2="'+(H-mb)+'" stroke="#3a4656"/>';
  if(G.ci<R0)[-G.ci,G.ci].forEach(c=>{s+='<line x1="'+X(c)+'" x2="'+X(c)+'" y1="'+mt+'" y2="'+(H-mb)+'" stroke="#e5b454" stroke-dasharray="5 4" opacity=".85"/>'});
  on.forEach(([c,,col,da])=>{s+='<polyline fill="none" stroke="'+col+'" stroke-width="'+(c==='base'?2.2:1.5)+'"'+(da?' stroke-dasharray="'+da+'"':'')+' points="'+G.xs.map((x,j)=>X(x).toFixed(1)+','+Y(G.ys[c][j]).toFixed(1)).join(' ')+'"/>'});
  s+='<line id="rn-cx" y1="'+mt+'" y2="'+(H-mb)+'" stroke="#98a2b0" stroke-width="1" opacity="0"/><rect x="'+ml+'" y="'+mt+'" width="'+(W-ml-mr)+'" height="'+(H-mt-mb)+'" fill="transparent" id="rn-hov"/>';
  svg.innerHTML=s;const tip=$('rn-tip'),cx=$('rn-cx');
  $('rn-hov').onmousemove=e=>{const bx=svg.getBoundingClientRect(),px=(e.clientX-bx.left)*W/bx.width,x=(px-ml)/(W-ml-mr)*2*R0-R0,j=Math.max(0,Math.min(G.xs.length-1,Math.round((x+R0)/(2*R0)*(G.xs.length-1))));
    cx.setAttribute('x1',X(G.xs[j]));cx.setAttribute('x2',X(G.xs[j]));cx.setAttribute('opacity','.6');
    tip.innerHTML='<b>'+(G.xs[j]>0?'+':'')+G.xs[j].toFixed(1)+'%</b>'+on.map(([c,l,col])=>'<div><span style="color:'+col+'">●</span> '+l+': <b>'+$$(G.ys[c][j])+'</b></div>').join('');
    tip.style.display='block';tip.style.left=Math.min(innerWidth-200,e.clientX+14)+'px';tip.style.top=(e.clientY+12)+'px'};
  $('rn-hov').onmouseleave=()=>{tip.style.display='none';cx.setAttribute('opacity','0')}}
addEventListener('resize',()=>{if(st.graph)drawGraph()});

/* ---------- info bar, popups ---------- */
const parity=(()=>{const vec=sumVec(P),o={};['95','99','99.5'].forEach(c=>{o[c]=[varES(vec,c)[0],D.py.var[c]]});o.bad=Object.values(o).some(a=>Array.isArray(a)&&Math.abs(a[0]-a[1])>Math.max(50,0.01*a[1]));return o})();
function renderInfo(){
  $('rn-info').innerHTML='<span>Beta reference: <b>'+st.ref+' '+nf2.format(refPx())+'</b> ('+esc(D.ref[st.ref].sym)+', 504 equal-weighted daily returns)</span>'
   +'<span>Greeks: <b>AQI model</b> (Black-Scholes / Black-76, r '+(R*100).toFixed(0)+'%) on IBKR marks</span>'
   +'<span>VAR: <b>historical simulation</b>, '+NS+' days, full revaluation</span>'
   +'<span>Built <b>'+esc(D.asof)+'</b> · IBKR sync <b>'+esc(D.account.checked||'?')+'</b> · stock marks ~15 min delayed</span>'
   +'<span>Margin: <b>'+esc(marg().name)+'</b></span>'}
function pop(html){$('rn-popbox').innerHTML='<button class="x" onclick="document.getElementById(\'rn-pop\').classList.remove(\'on\')" title="Close">×</button>'+html;$('rn-pop').classList.add('on')}
$('rn-pop').addEventListener('click',e=>{if(e.target.id==='rn-pop')$('rn-pop').classList.remove('on')});
function showWarn(){
  const w=D.warnings.map(x=>'<li><b>'+esc(x.sym)+'</b>: '+esc(x.why)+'</li>');if(parity.bad)w.push('<li><b>Model check</b>: the browser VAR differs from the nightly Python VAR by more than 1% — '+['95','99','99.5'].map(c=>c+'%: '+$$(parity[c][0])+' vs '+$$(parity[c][1])).join(', ')+'</li>');
  pop('<h3>Warnings ('+w.length+')</h3>'+(w.length?'<ul>'+w.join('')+'</ul>':'<p>None. Every position has a price, an underlying price, a vol and two years of history.</p>')+(D.notes.length?'<h3>Notes</h3><ul>'+D.notes.map(n=>'<li>'+esc(n)+'</li>').join('')+'</ul>':''))}
function showInfo(){
  pop('<h3>How Risk Navigation is built</h3><p>This tab follows the layout of IBKR’s Risk Navigator: dashboard, product tabs, reports with drill-down, custom scenarios and the relative P&L graph. <b>The numbers are AQI’s, computed from the read-only IBKR sync. They are not IBKR’s own risk figures.</b></p><ul>'
   +'<li><b>Positions, marks, NLV, margin</b>: IBKR sync (live/positions.json, live/account.json). Stock marks are about 15 minutes delayed on this account.</li>'
   +'<li><b>Greeks</b>: Black-Scholes (equity options, European, no dividends) or Black-76 (futures options), r = '+(R*100).toFixed(0)+'%, on an implied vol solved from each IBKR mark. If a mark can’t be reached by the model, the 30-day historical vol is used and the warning icon says so.</li>'
   +'<li><b>Beta / correlation</b>: '+NS+' daily returns against the reference index (IBKR bar store; futures from IBKR continuous contracts; VIX futures from CBOE front-month settles). Names with under 60 sessions get beta 1.00.</li>'
   +'<li><b>VAR / ES</b>: historical simulation, full revaluation, 1 day. Browser vs nightly Python check: '+['95','99','99.5'].map(c=>c+'% '+$$(parity[c][0])+' vs '+$$(parity[c][1])).join(' · ')+(parity.bad?' <b style="color:#e5b454">(mismatch)</b>':' (match)')+'.</li>'
   +'<li><b>Average Beta</b> = position betas weighted by gross delta dollars. <b>Portfolio Beta</b> = beta-weighted delta dollars ÷ NLV.</li>'
   +'<li><b>P&L</b> (dashboard) = book_numbers Today, the Cockpit’s headline. <b>P&L for Day</b> (rows) = each position’s own daily mark record.</li>'
   +'<li><b>Vol-coordinated curve</b> (AQI version): on a fall of X%, vols rise 10×X% (relative) for options inside 30 days, easing to 2×X% at one year; on a rise, vols fall 1×X% easing to 0.2×X%.</li>'
   +'<li><b>What-if</b>: unticking a position, adding a what-if position, edited betas and scenarios change only this page in this browser. Unticks, what-ifs and scenarios clear when the page reloads with new data; edited betas are kept in this browser.</li></ul>')}
function showBeta(){
  const unds=Object.keys(U).sort();
  pop('<h3>Edit Beta Values (vs '+st.ref+')</h3><p style="color:#98a2b0">Blank = the computed value. Used in beta-weighted columns, Average / Portfolio Beta and the beta-weighted graph. Not used in VAR (VAR uses each underlying’s own history).</p><table class="rn-kv">'
    +unds.map(u=>{const c=(U[u].beta||{})[st.ref];return'<tr><td>'+esc(u)+' <span style="color:#98a2b0">'+esc(U[u].name||'')+(U[u].beta_src?' · '+esc(U[u].beta_src):'')+'</span></td><td><input type="number" step="0.01" data-bu="'+esc(u)+'" placeholder="'+(c==null?'1.00':c.toFixed(2))+'" value="'+(st.betaOv[u]==null?'':st.betaOv[u])+'"></td></tr>'}).join('')
    +'</table><div style="margin-top:12px;display:flex;gap:8px"><button class="btn pri" id="bt-ok">Apply</button><button class="btn" id="bt-rs">Reset all</button></div>');
  $('bt-ok').onclick=()=>{const o={};document.querySelectorAll('[data-bu]').forEach(i=>{if(i.value!=='')o[i.dataset.bu]=+i.value});st.betaOv=o;save();$('rn-pop').classList.remove('on');renderAll()};
  $('bt-rs').onclick=()=>{st.betaOv={};save();$('rn-pop').classList.remove('on');renderAll()}}
function showAddWI(){
  const unds=Object.keys(U).sort();
  pop('<h3>Add what-if position</h3><p style="color:#98a2b0">A hypothetical stock or futures position in an underlying you already hold, priced at today’s underlying price and revalued on that underlying’s own history. Display only: it does not create an order.</p><table class="rn-kv"><tr><td>Underlying</td><td><select id="wi-u">'+unds.map(u=>'<option>'+esc(u)+'</option>').join('')+'</select></td></tr><tr><td>Quantity (shares, or futures contracts; negative = short)</td><td><input type="number" id="wi-q" step="1" value="-100"></td></tr><tr><td colspan="2" id="wi-h" style="color:#98a2b0;text-align:left"></td></tr></table><div style="margin-top:12px"><button class="btn pri" id="wi-ok">Add</button></div>');
  const hint=()=>{const u=$('wi-u').value,m=futMult(u);$('wi-h').textContent=m>1?u+' trades as futures here: 1 contract = '+m+' × '+U[u].S.toFixed(2)+' = '+$$(m*U[u].S)+' notional':'1 share = '+$$(U[u].S)};hint();$('wi-u').onchange=hint;
  $('wi-ok').onclick=()=>{const u=$('wi-u').value,q=+$('wi-q').value;if(!q)return;const m=futMult(u);
    WI.push(prep({key:'w'+Date.now(),wi:true,sym:'What-if '+u+' '+(q>0?'+':'')+q+(m>1?' fut':' sh'),und:u,st:'WHATIF',tab:U[u].tab,qty:q,mult:m,fx:1,n:q*m,px:U[u].S,S:U[u].S,model:'stk',T:null,iv:null,ccy:'USD'}));
    $('rn-pop').classList.remove('on');renderAll()}}
function csv(){
  const rows=all().filter(inView).map(calc).map(addPct),C=cols();
  const lines=[['Position','Underlying','Included'].concat(C.map(c=>c[2])).join(',')].concat(rows.map(r=>[r.p.sym,r.und,inc(r.p)?'yes':'no'].concat(C.map(c=>{const v=r[c[1]];return v==null?'':typeof v==='number'?(+v.toFixed(c[3]==='pct'||c[3]==='vol'?6:4)):'"'+String(v).replace(/"/g,'""')+'"'})).join(',')));
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([lines.join('\n')],{type:'text/csv'}));a.download='risk_navigation_'+D.asof.slice(0,10)+'.csv';a.click()}

function renderAll(){menus();renderDash();renderTabs();renderSel();renderView();renderScen();renderGraph();renderInfo()}
renderAll();
})();
</script>"""


def body():
    try:
        d = json.loads(SRC.read_text(encoding="utf-8"))
    except Exception as e:
        return f'<div class="empty">Risk Navigation has no data yet ({type(e).__name__}): run risk_nav.py.</div>'
    stale = ""
    try:
        age_h = (datetime.now() - datetime.strptime(d["asof"], "%Y-%m-%d %H:%M")).total_seconds() / 3600
        if age_h > 30:
            stale = f'<div class="rn-stale">Risk Navigation data is {age_h/24:.1f} days old (built {d["asof"]}). risk_nav.py has not run since; every figure below is from then.</div>'
    except Exception:
        pass
    data = json.dumps(d, separators=(",", ":")).replace("</", "<\\/")
    return (CSS + stale + HTML + f'<script type="application/json" id="rn-data">{data}</script>' + JS)


if __name__ == "__main__":
    out = BASE / "logs" / "risknav_preview.html"
    out.write_text('<!doctype html><html><head><meta charset="utf-8"><title>Risk Navigation preview</title><style>body{background:#090c11;color:#c8d0da;font-family:Inter,Segoe UI,sans-serif;margin:0}.wrap{padding:14px}</style></head><body><div class="wrap">' + body() + "</div></body></html>", encoding="utf-8")
    print("preview ->", out)
