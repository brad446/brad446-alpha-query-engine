// market_analog_map.js - the standalone ANALOG MAP page (analog_map.html, built by market_analog.py).
// Hand-written. SOURCE = this file in the repo root; market_analog.py copies it to web/ on every run (web/ is git-ignored).
// Data = data/market_analog.js. The matcher mirrors market_analog.py exactly (zmat / scores / pick); MKT_ANALOG.check carries
// Python's own top matches so the two can be compared.  A HISTORY PROJECT: display only - nothing here ranks, sizes or feeds a trade.
(function(){
const BG='#0A0F1E',PAN='#111A30',LINE='#22304F',INK='#E6EDF7',MUT='#8FA0BF',CY='#4FD1E8',UP='#4CC38A',DN='#F2555A',AMB='#E5B454';
const XC={policy_pivot:'#5B9BFF',political_reversal:'#B48CF2',data_turn:'#3DD6B5',exhaustion:'#E5B454',worse_first:'#F2555A',none:'#5E6B85',open:'#4FD1E8',_none:'#3A4563'};
const CSS=`#amap{background:${BG};color:${INK};font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;font-size:13px;padding:22px 26px 30px;font-variant-numeric:tabular-nums}
#amap *{box-sizing:border-box}#amap h1{font-size:22px;letter-spacing:.06em;margin:0;font-weight:800;color:#fff}#amap .sub{color:${MUT};margin:4px 0 14px;line-height:1.5;max-width:1000px}
#amap .bar{display:flex;flex-wrap:wrap;gap:18px;align-items:center;margin:0 0 12px}#amap .grp{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
#amap .lbl{font-size:10.5px;font-weight:800;color:${CY};text-transform:uppercase;letter-spacing:.08em}
#amap button.b{font:inherit;font-size:12px;font-weight:700;padding:5px 12px;border:1px solid ${LINE};background:${PAN};color:${MUT};border-radius:8px;cursor:pointer;width:auto;margin:0;box-shadow:none}
#amap button.b:hover{color:${INK}}#amap button.b.on{background:${CY};color:#06202A;border-color:${CY}}
#amap .yard{border:1px solid ${LINE};border-left:3px solid ${AMB};border-radius:8px;padding:9px 12px;margin:0 0 14px;line-height:1.55;background:${PAN};color:#C9D5E8}#amap .yard b{color:#fff}
#amap .top{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(300px,1fr);gap:16px}#amap .two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;margin-top:16px}
@media(max-width:1050px){#amap .top,#amap .two{grid-template-columns:minmax(0,1fr)}}
#amap .pan{background:${PAN};border:1px solid ${LINE};border-radius:12px;padding:12px 14px;min-width:0}#amap .rail{display:flex;flex-direction:column;gap:16px;min-width:0}
#amap .ttl{font-size:11px;font-weight:800;color:#fff;text-transform:uppercase;letter-spacing:.08em;margin:0 0 8px}
#amap .cur{font-size:16px;font-weight:800;color:${CY};margin:0 0 2px}#amap .dim{color:${MUT}}#amap .up{color:${UP}}#amap .dn{color:${DN}}
#amap .cls{font-size:10px;font-weight:800;color:${MUT};text-transform:uppercase;letter-spacing:.07em;margin:8px 0 1px}#amap .legs{line-height:1.6}
#amap .scroll{overflow-x:auto}#amap table{border-collapse:collapse;width:100%}#amap th,#amap td{padding:5px 7px;border-bottom:1px solid ${LINE};text-align:right;white-space:nowrap}
#amap th{font-size:10px;color:${MUT};font-weight:800;text-transform:uppercase;letter-spacing:.06em}#amap td.l,#amap th.l{text-align:left}#amap td.w{white-space:normal}
#amap tr.row{cursor:pointer}#amap tr.row:hover{background:#17223F}#amap tr.sel{background:#1B2A4D}#amap tr.foot td{font-weight:700;color:#C9D5E8;background:#0E1629}
#amap .chip{display:inline-block;font-size:10px;font-weight:800;padding:2px 7px;border-radius:7px;white-space:nowrap;border:1px solid}
#amap .draft{color:${AMB};border-color:${AMB}}#amap .story h3{margin:0 0 3px;font-size:17px;color:#fff}#amap .story h4{margin:12px 0 3px;font-size:10.5px;color:${CY};text-transform:uppercase;letter-spacing:.08em}
#amap .story p{margin:0 0 4px;line-height:1.6;color:#D5DEEE;max-width:1100px}#amap .story a,#amap .note a{color:${CY}}#amap .note{font-size:11.5px;color:${MUT};line-height:1.5;margin-top:7px}
#amap .why li{margin:0 0 3px;line-height:1.5}#amap ul{margin:0;padding-left:18px}#amap .ways li{margin:0 0 7px;line-height:1.5}
#amap .lg{display:flex;flex-wrap:wrap;gap:10px 14px;margin:6px 0 0;font-size:11px;color:${MUT}}#amap .dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:5px;vertical-align:-1px}`;
let D=null,S={W:65,w:0.75,focus:null,asset:'spx'},cache={};
const el=id=>document.getElementById(id);
const sg=(v,d=1,u='%')=>v==null||!isFinite(v)?'—':(v>0?'+':'')+v.toFixed(d)+u;
const cl=v=>v==null||!isFinite(v)?'':(v>0?'up':(v<0?'dn':''));
const srt=a=>a.filter(v=>v!=null&&isFinite(v)).sort((x,y)=>x-y);
const qtl=(a,p)=>{const b=srt(a);if(!b.length)return null;const i=(b.length-1)*p,lo=Math.floor(i),hi=Math.ceil(i);return b[lo]+(b[hi]-b[lo])*(i-lo)};
const med=a=>qtl(a,.5);
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmtD=d=>{const [y,m,dd]=d.split('-');return MON[+m-1]+' '+(+dd)+', '+y},fmtM=d=>{const [y,m]=d.split('-');return MON[+m-1]+' '+y};
function script(src){return new Promise((ok,no)=>{const e=document.createElement('script');e.src=src;e.onload=ok;e.onerror=()=>no(new Error('missing '+src));document.head.appendChild(e)})}
const leg=k=>D.legs.find(l=>l[0]===k),kind=k=>leg(k)[3],unit=k=>leg(k)[4],label=k=>leg(k)[1];
const fmtChg=(k,v)=>sg(v,unit(k)==='bp'?0:1,unit(k)==='%'?'%':' '+unit(k));
const epAt=t=>D.epOf[t]>=0?D.episodes[D.epOf[t]]:null,xt=t=>{const e=epAt(t);return e?e.exit_type:'_none'};
const xname=k=>k==='_none'?'No story yet':(D.exit_types[k]||k).split(' - ')[0];
const chip=k=>`<span class="chip" style="color:${XC[k]||MUT};border-color:${XC[k]||MUT}">${xname(k)}</span>`;
// ---- the matcher (mirrors market_analog.py) ----
function prep(){
  const N=D.dates.length;D.N=N;D.X={};
  for(const k of D.core){const lv=D.lv[k],x=new Float64Array(N),r=kind(k)==='r';for(let t=0;t<N;t++)x[t]=lv[t]==null?NaN:(r?Math.log(lv[t])*100:lv[t]);D.X[k]=x}
  D.epOf=new Int16Array(N).fill(-1);
  D.episodes.forEach((e,j)=>{const a=e.start,b=e.end||'2100-01-01';for(let t=0;t<N;t++){const d=D.dates[t];if(d>=a&&d<=b)D.epOf[t]=j}});
}
function zmat(W){
  if(cache['z'+W])return cache['z'+W];
  const N=D.N,K=D.core.length,Z=new Float64Array(N*K).fill(NaN),sq=Math.sqrt(W);
  D.core.forEach((k,j)=>{const x=D.X[k],v=D.vol[k];for(let t=W;t<N;t++){const s=v[t];Z[t*K+j]=(s==null||!(s>0))?NaN:(x[t]-x[t-W])/(s*sq)}});
  return cache['z'+W]=Z;
}
function norm(W,t){const Z=zmat(W),K=D.core.length;let s=0;for(let j=0;j<K;j++){const a=Z[t*K+j];if(a!==a)return NaN;s+=a*a}return Math.sqrt(s)}
function scores(W,w){
  const key='s'+W+'|'+w;if(cache[key])return cache[key];
  const Z=zmat(W),N=D.N,K=D.core.length,ref=N-1,sc=new Float64Array(N).fill(NaN);let nr=0;
  for(let j=0;j<K;j++)nr+=Z[ref*K+j]*Z[ref*K+j];nr=Math.sqrt(nr);
  const lim=ref-Math.max(W,D.min_age);
  for(let t=W;t<=lim;t++){let dot=0,nz=0,bad=false;for(let j=0;j<K;j++){const a=Z[t*K+j];if(a!==a){bad=true;break}dot+=a*Z[ref*K+j];nz+=a*a}
    if(bad)continue;nz=Math.sqrt(nz);sc[t]=w*dot/(nz*nr)+(1-w)*Math.min(nz,nr)/Math.max(nz,nr)}
  return cache[key]=sc;
}
function pick(W,w,n){
  const key='p'+W+'|'+w+'|'+n;if(cache[key])return cache[key];
  const sc=scores(W,w),idx=[];for(let t=0;t<D.N;t++)if(sc[t]===sc[t])idx.push(t);
  idx.sort((a,b)=>sc[b]-sc[a]);const out=[],used=new Set(),gap=Math.max(W,D.min_gap);
  for(const t of idx){if(out.length>=n)break;if(out.some(m=>Math.abs(t-m.t)<gap))continue;const e=D.epOf[t];if(e>=0&&used.has(e))continue;if(e>=0)used.add(e);out.push({t,s:sc[t],e})}
  return cache[key]=out;
}
function fwd(t,k,h){if(t+h>=D.N)return null;const a=D.lv[k][t],b=D.lv[k][t+h];if(a==null||b==null)return null;return kind(k)==='r'?(b/a-1)*100:b-a}
function base(k,h){const key='b'+k+h;if(cache[key])return cache[key];const a=[];let up=0;for(let t=0;t+h<D.N;t++){const v=fwd(t,k,h);if(v!=null){a.push(v);if(v>0)up++}}return cache[key]={med:med(a),up:a.length?up/a.length*100:null}}
function chg(t,k,W){const a=D.lv[k][t-W],b=D.lv[k][t];if(a==null||b==null)return null;return kind(k)==='r'?(b/a-1)*100:b-a}
// ---- the map: every window as a point. Direction only (unit vectors), flattened from 13 dimensions to 2 by principal components ----
function mapOf(W){
  if(cache['m'+W])return cache['m'+W];
  const Z=zmat(W),K=D.core.length,N=D.N,step=W<=5?5:(W<=21?7:10),nodes=[];
  for(let t=N-1;t>=W;t-=step){const n=norm(W,t);if(n===n&&n>0)nodes.push(t)}
  nodes.reverse();
  const unitv=t=>{const n=norm(W,t),u=new Float64Array(K);for(let j=0;j<K;j++)u[j]=Z[t*K+j]/n;return u};
  const U=nodes.map(unitv),mean=new Float64Array(K);U.forEach(u=>{for(let j=0;j<K;j++)mean[j]+=u[j]/U.length});
  const C=Array.from({length:K},()=>new Float64Array(K));
  U.forEach(u=>{for(let a=0;a<K;a++){const da=u[a]-mean[a];for(let b=a;b<K;b++)C[a][b]+=da*(u[b]-mean[b])}});
  for(let a=0;a<K;a++)for(let b=0;b<a;b++)C[a][b]=C[b][a];
  let tr=0;for(let a=0;a<K;a++)tr+=C[a][a];
  const eig=()=>{let v=new Float64Array(K).fill(1/Math.sqrt(K)),lam=0;for(let it=0;it<300;it++){const w=new Float64Array(K);for(let a=0;a<K;a++){let s=0;for(let b=0;b<K;b++)s+=C[a][b]*v[b];w[a]=s}
      lam=Math.sqrt(w.reduce((s,x)=>s+x*x,0));for(let a=0;a<K;a++)v[a]=w[a]/lam}
    for(let a=0;a<K;a++)for(let b=0;b<K;b++)C[a][b]-=lam*v[a]*v[b];return {v,lam}};
  const e1=eig(),e2=eig(),flip=(e,k)=>{if(e.v[D.core.indexOf(k)]<0)for(let a=0;a<K;a++)e.v[a]=-e.v[a]};
  flip(e1,'spx');flip(e2,'y10');
  const proj=t=>{const u=unitv(t);let x=0,y=0;for(let j=0;j<K;j++){x+=(u[j]-mean[j])*e1.v[j];y+=(u[j]-mean[j])*e2.v[j]}return [x,y]};
  const axis=e=>{const o=D.core.map((k,j)=>[k,e.v[j]]).sort((a,b)=>Math.abs(b[1])-Math.abs(a[1])).slice(0,3);return o.map(x=>label(x[0])+(x[1]>0?' ↑':' ↓')).join(' · ')};
  const norms=nodes.map(t=>norm(W,t)).sort((a,b)=>a-b);
  return cache['m'+W]={nodes,xy:nodes.map(proj),proj,ax1:axis(e1),ax2:axis(e2),kept:(e1.lam+e2.lam)/tr*100,norms};
}
// ---- page ----
function shell(){
  el('amap').innerHTML=`<h1>WHEN HAS THE MARKET LOOKED LIKE THIS BEFORE?</h1>
  <div class="sub">A history project, not a signal. The latest stretch of the market is reduced to a cross-asset fingerprint (equities, rates, credit, the dollar, commodities, volatility) and compared with every stretch since 1995. Each dot is a past window, coloured by <b style="color:${INK}">how that episode ended</b>. The matches matter less than the story beside each one.</div>
  <div class="bar"><div class="grp"><span class="lbl">Window (sessions)</span>${D.windows.map(W=>`<button class="b" data-w="${W}">${W}</button>`).join('')}</div>
  <div class="grp"><span class="lbl">Score: direction / size</span>${D.blends.map(b=>`<button class="b" data-b="${b}">${Math.round(b*100)} / ${Math.round((1-b)*100)}</button>`).join('')}</div></div>
  <div class="yard" id="amYard"></div>
  <div class="top"><div class="pan"><div class="ttl">Historical market map</div><div id="amMap" style="height:600px"></div><div class="lg" id="amLg"></div><div class="note" id="amMapNote"></div></div>
  <div class="rail"><div class="pan" id="amCur"></div><div class="pan"><div class="ttl">Closest historical periods</div><div class="scroll" id="amTab"></div></div><div class="pan" id="amWhy"></div></div></div>
  <div class="pan story" id="amStory" style="margin-top:16px"></div>
  <div class="two"><div class="pan"><div class="grp" id="amAssets" style="margin-bottom:6px"></div><div id="amFan" style="height:360px"></div><div class="note" id="amFanNote"></div></div>
  <div class="pan"><div class="ttl" id="amOutT">Analog outcomes</div><div class="scroll" id="amOut"></div></div></div>
  <div class="two"><div class="pan"><div class="ttl">The ways out</div><div id="amWays"></div></div><div class="pan"><div class="ttl">Which episodes match at more than one window</div><div class="scroll" id="amGrid"></div></div></div>
  <div class="note" id="amFoot"></div>`;
  el('amap').addEventListener('click',e=>{const b=e.target.closest('button.b');if(b){if(b.dataset.w){S.W=+b.dataset.w;S.focus=null}else if(b.dataset.b){S.w=+b.dataset.b;S.focus=null}else if(b.dataset.a){S.asset=b.dataset.a}draw();return}
    const r=e.target.closest('tr.row');if(r){S.focus=+r.dataset.t;draw();return}const g=e.target.closest('td[data-gw]');if(g){S.W=+g.dataset.gw;S.focus=null;draw()}});
}
function draw(){
  document.querySelectorAll('#amap button.b').forEach(b=>b.classList.toggle('on',(b.dataset.w&&+b.dataset.w===S.W)||(b.dataset.b&&+b.dataset.b===S.w)||(b.dataset.a&&b.dataset.a===S.asset)));
  const M=pick(S.W,S.w,D.top_n),nu=D.null[S.W+'|'+S.w];if(S.focus==null)S.focus=M[0].t;
  const q=nu.q.map(v=>Math.round(v*100)),best=Math.round(M[0].s*100);
  const verdict=nu.pct>=90?'an unusually close match':(nu.pct>=60?'a somewhat closer match than usual':(nu.pct>=40?'an ordinary match':'a weaker match than usual'));
  el('amYard').innerHTML=`<b>The yardstick.</b> The ${S.W} sessions to ${fmtD(D.asof)} score <b>${best}%</b> against their closest past stretch. The same search from ${nu.n} other dates scores <b>${q[2]}%</b> on a typical date (eight in ten fall between ${q[0]}% and ${q[4]}%). So this is <b>${verdict}</b>: it beats ${nu.pct}% of dates. A high score alone is normal; there is nearly always something in 30 years that looks alike.`;
  drawCur();drawTab(M);drawWhy(M);drawStory();drawMap(M);drawFan(M);drawOut(M);drawWays(M);drawGrid();
  el('amFoot').innerHTML=`Data through ${fmtD(D.asof)} (built ${D.generated}). ${D.N.toLocaleString()} sessions since 1995. ${D.core.length} scored legs: ${D.core.map(label).join(', ')}. "Chips vs S&P" is the semiconductor index divided by the S&P: the leadership leg, so a theme unwinding under a steady index can be seen. Each leg's move is divided by its own trailing volatility, so a 30bp move in yields and a 5% move in crude are compared on the same footing. Gold, copper and MOVE are shown but not scored (their history starts later). Credit is Moody's Baa and Aaa spreads over the 10-year, because the high-yield series is only public for the last three years. Sources: Yahoo and FRED. Every episode story is a draft until reviewed. ${window.AMAP_CLIENT?'':'Display only: nothing here ranks, sizes or feeds a trade. '}Educational research, not advice.`;
}
function drawCur(){
  const ref=D.N-1,W=S.W,mp=mapOf(W),n=norm(W,ref),pc=Math.round(mp.norms.filter(v=>v<n).length/mp.norms.length*100),e=epAt(ref),groups={};
  D.legs.forEach(l=>{(groups[l[2]]=groups[l[2]]||[]).push(l)});
  el('amCur').innerHTML=`<div class="ttl">Current period</div><div class="cur">${e?e.name:'Now'}</div><div class="dim">${W} sessions to ${fmtD(D.asof)} · size of the move: ${pc}${pc%10===1&&pc!==11?'st':pc%10===2&&pc!==12?'nd':pc%10===3&&pc!==13?'rd':'th'} percentile of all ${W}-session windows</div>
  <div class="legs">${Object.keys(groups).map(g=>`<div class="cls">${g}</div>${groups[g].map(l=>{const v=chg(ref,l[0],W);return `${l[1]} <b class="${cl(v)}">${fmtChg(l[0],v)}</b>`}).join(' &nbsp;·&nbsp; ')}`).join('')}</div>`;
}
function drawTab(M){
  el('amTab').innerHTML=`<table><thead><tr><th class="l">#</th><th class="l">Period</th><th>Sim.</th><th class="l">How it ended</th><th>S&amp;P +3M</th><th>10y +3M</th></tr></thead><tbody>${M.map((m,i)=>{const a=fwd(m.t,'spx',63),b=fwd(m.t,'y10',63);
    return `<tr class="row${m.t===S.focus?' sel':''}" data-t="${m.t}" title="${epAt(m.t)?epAt(m.t).name:''}"><td class="l">${i+1}</td><td class="l">${fmtM(D.dates[m.t])}</td><td><b>${Math.round(m.s*100)}%</b></td><td class="l">${chip(xt(m.t))}</td><td class="${cl(a)}">${sg(a)}</td><td class="${cl(b)}">${sg(b,0,'')}</td></tr>`}).join('')}</tbody></table>
  <div class="note">One match per episode. Click a row, or any dot on the map, for its story.</div>`;
}
function focusInfo(M){const i=M.findIndex(m=>m.t===S.focus),sc=scores(S.W,S.w)[S.focus];return {rank:i,score:sc===sc?sc:null}}
function drawWhy(M){
  const t=S.focus,ref=D.N-1,W=S.W,Z=zmat(W),K=D.core.length,f=focusInfo(M),rows=D.core.map((k,j)=>({k,a:Z[ref*K+j],b:Z[t*K+j]})).filter(r=>r.a===r.a&&r.b===r.b);
  const agree=rows.filter(r=>r.a*r.b>0).sort((x,y)=>y.a*y.b-x.a*x.b).slice(0,4),diff=rows.slice().sort((x,y)=>Math.abs(y.a-y.b)-Math.abs(x.a-x.b)).filter(r=>!agree.includes(r)).slice(0,4);
  const li=(r,ok)=>`<li><span class="${ok?'up':'dn'}">${ok?'✓':'✕'}</span> ${label(r.k)} <span class="dim">now ${fmtChg(r.k,chg(ref,r.k,W))} (${sg(r.a,1,'σ')}) · then ${fmtChg(r.k,chg(t,r.k,W))} (${sg(r.b,1,'σ')})</span></li>`;
  el('amWhy').innerHTML=`<div class="ttl">${f.rank>=0?'Why match #'+(f.rank+1)+' matches':'Compared with today'}</div><div class="cur" style="font-size:14px">${fmtM(D.dates[t])}${f.score!=null?' · '+Math.round(f.score*100)+'% similarity':' · too recent to score'}</div>
  <div class="cls">Biggest matches</div><ul class="why" style="list-style:none;padding:0">${agree.map(r=>li(r,true)).join('')||'<li class="dim">none</li>'}</ul>
  <div class="cls">Biggest differences</div><ul class="why" style="list-style:none;padding:0">${diff.map(r=>li(r,false)).join('')}</ul>
  <div class="note">σ = the move in units of that leg's own normal ${W}-session move at the time. Not scored, for reference: ${D.legs.filter(l=>!l[5]).map(l=>`${l[1]} now ${fmtChg(l[0],chg(ref,l[0],W))}, then ${fmtChg(l[0],chg(t,l[0],W))}`).join('; ')}.</div>`;
}
function drawStory(){
  const t=S.focus,e=epAt(t);
  el('amStory').innerHTML=e?`<div class="ttl">The story · window ended ${fmtD(D.dates[t])}</div><h3>${e.name} ${e.status==='reviewed'?'':'<span class="chip draft">draft · not yet reviewed</span>'}</h3><div class="dim">${fmtD(e.start)} to ${e.end?fmtD(e.end):'today'} &nbsp; ${chip(e.exit_type)} <span class="dim">${(D.exit_types[e.exit_type]||'').split(' - ')[1]||''}</span></div>
    <h4>What the market was pricing</h4><p>${e.priced}</p><h4>What ended it</h4><p>${e.turn}</p><h4>How the exit unfolded</h4><p>${e.exit}</p>${e.sources&&e.sources.length?`<p class="note">Sources: ${e.sources.map(u=>`<a href="${u}" target="_blank" rel="noopener">${new URL(u).hostname.replace('www.','')}</a>`).join(' · ')}</p>`:''}`
    :`<div class="ttl">The story</div><h3>No story yet</h3><p class="dim">The window ending ${fmtD(D.dates[t])} falls outside the episode library.</p>`;
}
async function plotly(){if(typeof Plotly==='undefined')await script('https://cdn.plot.ly/plotly-2.27.0.min.js')}
async function drawMap(M){
  try{await plotly()}catch(e){el('amMap').innerHTML='<div class="dim">Chart library did not load.</div>';return}
  const W=S.W,mp=mapOf(W),sc=scores(W,S.w),ref=D.N-1,tr=[],byX={};
  // the market's path through the map (consecutive windows), faint; the last stretch brighter
  tr.push({x:mp.xy.map(p=>p[0]),y:mp.xy.map(p=>p[1]),mode:'lines',line:{color:'rgba(120,150,210,0.10)',width:1},hoverinfo:'skip',showlegend:false});
  const tail=mp.xy.slice(-9);tr.push({x:tail.map(p=>p[0]),y:tail.map(p=>p[1]),mode:'lines',line:{color:'rgba(79,209,232,0.55)',width:2},hoverinfo:'skip',showlegend:false});
  mp.nodes.forEach((t,i)=>{if(t===ref)return;const k=xt(t);(byX[k]=byX[k]||[]).push(i)});
  const nmax=mp.norms[Math.floor(mp.norms.length*.98)];
  Object.keys(byX).forEach(k=>{const I=byX[k];tr.push({x:I.map(i=>mp.xy[i][0]),y:I.map(i=>mp.xy[i][1]),customdata:I.map(i=>mp.nodes[i]),mode:'markers',name:xname(k),
    marker:{color:XC[k]||MUT,size:I.map(i=>4+9*Math.min(1,norm(W,mp.nodes[i])/nmax)),opacity:.78,line:{width:0}},
    text:I.map(i=>{const t=mp.nodes[i],e=epAt(t),s=sc[t];return `<b>${fmtD(D.dates[t])}</b><br>${e?e.name:'no story yet'}<br>${xname(xt(t))}<br>${s===s?'similarity to today '+Math.round(s*100)+'%':'too recent to score'}`}),hovertemplate:'%{text}<extra></extra>',showlegend:false})});
  // lines from today to the matches, the matches ringed and labelled, the focus, today
  const p0=mp.proj(ref),lx=[],ly=[];M.forEach(m=>{const p=mp.proj(m.t);lx.push(p0[0],p[0],null);ly.push(p0[1],p[1],null)});
  tr.push({x:lx,y:ly,mode:'lines',line:{color:'rgba(255,255,255,0.28)',width:1,dash:'dot'},hoverinfo:'skip',showlegend:false});
  const P=M.map(m=>mp.proj(m.t));
  tr.push({x:P.map(p=>p[0]),y:P.map(p=>p[1]),customdata:M.map(m=>m.t),mode:'markers+text',text:M.map((m,i)=>`${i+1}. ${fmtM(D.dates[m.t])} · ${Math.round(m.s*100)}%`),textposition:M.map((m,i)=>i%2?'bottom center':'top center'),textfont:{color:AMB,size:10.5},
    marker:{color:M.map(m=>XC[xt(m.t)]||MUT),size:13,line:{color:AMB,width:2}},hovertext:M.map(m=>{const e=epAt(m.t);return `<b>${fmtD(D.dates[m.t])}</b><br>${e?e.name:'no story yet'}<br>similarity to today ${Math.round(m.s*100)}%`}),hovertemplate:'%{hovertext}<extra></extra>',showlegend:false});
  if(!M.some(m=>m.t===S.focus)){const p=mp.proj(S.focus);tr.push({x:[p[0]],y:[p[1]],customdata:[S.focus],mode:'markers',marker:{color:'rgba(0,0,0,0)',size:17,line:{color:'#fff',width:2}},hoverinfo:'skip',showlegend:false})}
  tr.push({x:[p0[0]],y:[p0[1]],mode:'markers+text',text:['NOW · '+fmtM(D.asof)],textposition:'middle right',textfont:{color:'#fff',size:12},marker:{color:CY,size:20,line:{color:'#fff',width:2.5}},hovertemplate:`<b>Now</b><br>${S.W} sessions to ${fmtD(D.asof)}<extra></extra>`,showlegend:false});
  const ax=t=>({title:{text:t,font:{size:10.5,color:MUT}},showgrid:false,zeroline:true,zerolinecolor:'#1C2742',showticklabels:false,ticks:''});
  await Plotly.react('amMap',tr,{margin:{l:30,r:14,t:6,b:32},paper_bgcolor:PAN,plot_bgcolor:PAN,hovermode:'closest',dragmode:'pan',font:{family:'-apple-system,Segoe UI,Roboto,Arial,sans-serif',color:INK},
    hoverlabel:{bgcolor:'#0A0F1E',bordercolor:LINE,font:{color:INK,size:12}},xaxis:ax('→ '+mp.ax1),yaxis:ax('↑ '+mp.ax2)},{displayModeBar:false,responsive:true,scrollZoom:true});
  const g=el('amMap');if(!g._amBound){g._amBound=true;g.on('plotly_click',ev=>{const p=ev.points&&ev.points[0];if(p&&p.customdata!=null){S.focus=+p.customdata;draw()}})}
  const used=[...new Set(mp.nodes.map(xt))].sort((a,b)=>Object.keys(XC).indexOf(a)-Object.keys(XC).indexOf(b));
  el('amLg').innerHTML=used.map(k=>`<span><span class="dot" style="background:${XC[k]||MUT}"></span>${xname(k)}</span>`).join('')+`<span><span class="dot" style="background:${CY};border:1.5px solid #fff"></span>Now</span><span><span class="dot" style="background:transparent;border:2px solid ${AMB}"></span>The ${M.length} closest matches</span>`;
  el('amMapNote').innerHTML=`${mp.nodes.length.toLocaleString()} windows of ${W} sessions. Dots that sit close moved in a similar <i>direction</i> across the ${D.core.length} legs; a bigger dot was a bigger move. The faint line is the market's path from window to window, and the bright tail is the path into today. The picture flattens ${D.core.length} dimensions to two and keeps ${Math.round(mp.kept)}% of the differences, so distance here is approximate: the similarity scores in the table are the exact ones, which is why a match can sit further away than a dot that is not one. Scroll to zoom, drag to pan, click a dot for its story.`;
}
const ASSETS=[['spx','S&P 500'],['y10','10y yield'],['wti','WTI crude'],['dxy','Dollar']];
async function drawFan(M){
  el('amAssets').innerHTML=`<span class="lbl">What happened next</span>`+ASSETS.map(a=>`<button class="b${a[0]===S.asset?' on':''}" data-a="${a[0]}">${a[1]}</button>`).join('');
  try{await plotly()}catch(e){return}
  const k=S.asset,HM=252,xs=[...Array(HM+1).keys()],paths=M.map(m=>xs.map(h=>h===0?0:fwd(m.t,k,h))),tr=[];
  const lo=xs.map(h=>qtl(paths.map(p=>p[h]),.25)),hi=xs.map(h=>qtl(paths.map(p=>p[h]),.75));
  tr.push({x:xs,y:hi,mode:'lines',line:{width:0},hoverinfo:'skip',showlegend:false});
  tr.push({x:xs,y:lo,mode:'lines',line:{width:0},fill:'tonexty',fillcolor:'rgba(79,209,232,0.16)',hoverinfo:'skip',showlegend:false});
  M.forEach((m,i)=>{const e=epAt(m.t),on=m.t===S.focus;tr.push({x:xs,y:paths[i],mode:'lines',line:{width:on?2.4:1,color:on?AMB:'rgba(160,180,215,0.42)'},hovertemplate:'%{y:.1f}<extra>'+(e?e.name:D.dates[m.t])+'</extra>',showlegend:false})});
  tr.push({x:xs,y:xs.map(h=>med(paths.map(p=>p[h]))),mode:'lines',line:{width:3,color:CY},hovertemplate:'%{y:.1f}<extra>median of matches</extra>',showlegend:false});
  tr.push({x:xs,y:xs.map(h=>h===0?0:(h%3===0||h<6?base(k,h).med:null)),connectgaps:true,mode:'lines',line:{width:2,color:DN,dash:'dot'},hovertemplate:'%{y:.1f}<extra>any day since 1995</extra>',showlegend:false});
  const u=kind(k)==='r'?'%':unit(k),ax={gridcolor:'#1C2742',zerolinecolor:'#3A4A70',tickfont:{color:MUT,size:10.5}};
  Plotly.react('amFan',tr,{margin:{l:46,r:10,t:6,b:38},paper_bgcolor:PAN,plot_bgcolor:PAN,hovermode:'closest',font:{family:'-apple-system,Segoe UI,Roboto,Arial,sans-serif',color:INK,size:11},hoverlabel:{bgcolor:'#0A0F1E',bordercolor:LINE,font:{color:INK}},
    xaxis:{...ax,title:{text:'sessions after the window ended',font:{size:10.5,color:MUT}},tickvals:[0,21,63,126,189,252],ticktext:['0','+1M','+3M','+6M','+9M','+12M']},yaxis:{...ax,title:{text:'change ('+u+')',font:{size:10.5,color:MUT}}}},{displayModeBar:false,responsive:true});
  el('amFanNote').innerHTML=`Thin lines are the ${M.length} matches (amber = the one selected). Cyan is their median, the shaded band their middle half, and the dotted red line what an ordinary day did. The spread is the point: similar starts, very different endings.`;
}
function drawOut(M){
  const k=S.asset,H=D.horizons,HL=['+1M','+3M','+6M','+12M'],d=unit(k)==='bp'?0:1,u=unit(k)==='%'?'%':'';
  el('amOutT').textContent='Analog outcomes · '+ASSETS.find(a=>a[0]===k)[1]+(unit(k)==='%'?'':' ('+unit(k)+')');
  el('amOut').innerHTML=`<table><thead><tr><th class="l">Horizon</th><th>Median</th><th>Middle half</th><th>Higher</th><th>Any day: median</th><th>Any day: higher</th></tr></thead><tbody>${H.map((h,i)=>{const a=M.map(m=>fwd(m.t,k,h)).filter(v=>v!=null),b=base(k,h),m=med(a);
    return `<tr><td class="l">${HL[i]}</td><td class="${cl(m)}"><b>${sg(m,d,u)}</b></td><td class="dim">${sg(qtl(a,.25),d,u)} to ${sg(qtl(a,.75),d,u)}</td><td>${a.filter(v=>v>0).length} of ${a.length}</td><td class="dim">${sg(b.med,d,u)}</td><td class="dim">${Math.round(b.up)}%</td></tr>`}).join('')}</tbody></table>
  <div class="note">${M.length} matches is a small sample: this describes what happened, it does not estimate what will. Read each row against the "any day" columns. Historical analogues are not forecasts.</div>`;
}
function drawWays(M){
  const by={};M.forEach(m=>{const k=xt(m.t);(by[k]=by[k]||[]).push(m)});
  el('amWays').innerHTML=`<ul class="ways" style="list-style:none;padding:0">${Object.keys(by).sort((a,b)=>by[b].length-by[a].length).map(k=>`<li><b>${by[k].length} of ${M.length}</b> &nbsp;${chip(k)} <span class="dim">${(D.exit_types[k]||'').split(' - ')[1]||''}</span><br><span class="dim">${by[k].map(m=>epAt(m.t)?epAt(m.t).name:D.dates[m.t]).join(' · ')}</span></li>`).join('')}</ul>
  <div class="note">How the matched episodes ended, from the episode library. A list of possibilities to think with, not odds.</div>`;
}
function drawGrid(){
  const all={};D.windows.forEach(W=>pick(W,S.w,D.top_n).forEach((m,i)=>{const id=m.e>=0?'e'+m.e:'d'+D.dates[m.t];(all[id]=all[id]||{name:m.e>=0?D.episodes[m.e].name:D.dates[m.t],c:{}}).c[W]={s:m.s,i}}));
  const rows=Object.values(all).map(r=>({...r,n:Object.keys(r.c).length,tot:Object.values(r.c).reduce((a,b)=>a+b.s,0)})).filter(r=>r.n>=2).sort((a,b)=>b.n-a.n||b.tot-a.tot);
  el('amGrid').innerHTML=rows.length?`<table><thead><tr><th class="l">Episode</th>${D.windows.map(W=>`<th>${W}</th>`).join('')}<th>Windows</th></tr></thead><tbody>${rows.map(r=>`<tr><td class="l w">${r.name}</td>${D.windows.map(W=>r.c[W]?`<td data-gw="${W}" style="cursor:pointer;font-weight:700;background:rgba(79,209,232,${(0.08+0.45*Math.max(0,(r.c[W].s-0.6)/0.4)).toFixed(2)})" title="rank ${r.c[W].i+1} at ${W} sessions">${Math.round(r.c[W].s*100)}%</td>`:'<td class="dim">·</td>').join('')}<td>${r.n} of ${D.windows.length}</td></tr>`).join('')}</tbody></table>
  <div class="note">An episode in the top ${D.top_n} at several window lengths looks like today at more than one speed. Click a cell to switch to that window.</div>`:'<div class="dim">No episode is in the top matches at more than one window.</div>';
}
window.analogMapInit=async function(){
  const box=el('amap');if(!box)return;
  if(!el('amCss')){const st=document.createElement('style');st.id='amCss';st.textContent=CSS;document.head.appendChild(st)}
  box.innerHTML='<div style="color:#8FA0BF;padding:30px">Loading 30 years of cross-asset history…</div>';
  try{if(!window.MKT_ANALOG)await script('data/market_analog.js?v='+Date.now())}catch(e){box.innerHTML='<div style="color:#8FA0BF;padding:30px">The analog data is not built yet (market_analog.py).</div>';return}
  D=window.MKT_ANALOG;S.W=D.w_def;S.w=D.b_def;prep();shell();draw();
};
window.analogMapPick=function(W,w){return pick(W,w,D.top_n).map(m=>({d:D.dates[m.t],s:+m.s.toFixed(3)}))};
window.analogMapInfo=function(W){const m=mapOf(W);return {nodes:m.nodes.length,kept:+m.kept.toFixed(1),ax1:m.ax1,ax2:m.ax2}};
})();
