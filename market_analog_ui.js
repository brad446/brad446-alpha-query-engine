// market_analog_ui.js - the "When has the market looked like this before?" section of the Regime Protocol page.
// Hand-written (not generated). SOURCE = this file in the repo root; market_analog.py copies it to web/ on every run. Data = data/market_analog.js (market_analog.py, nightly). The matcher here mirrors
// market_analog.py exactly (zmat / scores / pick); MKT_ANALOG.check carries Python's own top matches so the two can be compared.
// A HISTORY PROJECT: display only. Nothing on this section ranks, sizes or feeds anything.
(function(){
const UP='#1B7A43',DN='#C0392B',INK='#14212B',MUT='#63727E',ACC='#2C5468',LINE='#DCE4E8';
const CSS=`#mktAnalog{font-size:13px;color:${INK}}#mktAnalog .ma-bar{display:flex;flex-wrap:wrap;gap:14px;align-items:center;margin:4px 0 10px}
#mktAnalog .ma-grp{display:flex;gap:6px;align-items:center;flex-wrap:wrap}#mktAnalog .ma-lbl{font-size:11px;font-weight:800;color:${MUT};text-transform:uppercase;letter-spacing:.04em}
#mktAnalog button.ma-b{font:inherit;font-size:12px;font-weight:700;padding:5px 11px;border:1px solid ${LINE};background:#fff;color:${MUT};border-radius:8px;cursor:pointer;width:auto;margin:0;box-shadow:none}
#mktAnalog button.ma-b.on{background:${ACC};color:#fff;border-color:${ACC}}
#mktAnalog .ma-yard{background:#F4F7F9;border:1px solid ${LINE};border-radius:10px;padding:9px 12px;margin:0 0 12px;line-height:1.55}
#mktAnalog .ma-scroll{overflow-x:auto}#mktAnalog table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
#mktAnalog th,#mktAnalog td{padding:6px 8px;border-bottom:1px solid ${LINE};text-align:right;white-space:nowrap}
#mktAnalog th{font-size:11px;color:${MUT};font-weight:800;text-transform:uppercase;letter-spacing:.03em}
#mktAnalog td.l,#mktAnalog th.l{text-align:left}#mktAnalog td.w{white-space:normal;min-width:190px}
#mktAnalog tr.ma-row{cursor:pointer}#mktAnalog tr.ma-row:hover{background:#F4F7F9}#mktAnalog tr.ma-sel{background:#E8F0F4}
#mktAnalog tr.ma-foot td{font-weight:700;background:#FAFBFC}
#mktAnalog .up{color:${UP}}#mktAnalog .dn{color:${DN}}#mktAnalog .dim{color:${MUT}}
#mktAnalog .ma-chip{display:inline-block;font-size:10.5px;font-weight:800;padding:2px 8px;border-radius:8px;background:#EEF2F5;color:${ACC};white-space:nowrap}
#mktAnalog .ma-draft{background:#FFF4DC;color:#8A5A00}#mktAnalog .ma-none{background:#FBE9E7;color:${DN}}
#mktAnalog .ma-grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;margin:14px 0}
@media(max-width:900px){#mktAnalog .ma-grid2{grid-template-columns:minmax(0,1fr)}}
#mktAnalog .ma-card{border:1px solid ${LINE};border-radius:12px;padding:12px 14px;background:#fff;min-width:0}
#mktAnalog .ma-card h3{margin:0 0 2px;font-size:15px}#mktAnalog .ma-card h4{margin:12px 0 3px;font-size:11px;color:${MUT};text-transform:uppercase;letter-spacing:.04em}
#mktAnalog .ma-card p{margin:0 0 4px;line-height:1.55}#mktAnalog .ma-h{font-size:14px;font-weight:800;margin:18px 0 6px}
#mktAnalog .ma-note{font-size:11.5px;color:${MUT};line-height:1.5;margin-top:6px}
#mktAnalog .ma-cell{font-weight:700}#mktAnalog .ma-ways li{margin:0 0 6px;line-height:1.5}`;
let D=null,S={W:65,w:0.75,sel:0,asset:'spx'},cache={};
const el=id=>document.getElementById(id);
const sg=(v,d=1,u='%')=>v==null||!isFinite(v)?'—':(v>0?'+':'')+v.toFixed(d)+u;
const cl=v=>v==null||!isFinite(v)?'':(v>0?'up':(v<0?'dn':''));
const med=a=>{const b=a.filter(v=>v!=null&&isFinite(v)).sort((x,y)=>x-y);if(!b.length)return null;const m=b.length>>1;return b.length%2?b[m]:(b[m-1]+b[m])/2};
const fmtD=d=>{const [y,m,dd]=d.split('-');return ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][+m-1]+' '+(+dd)+', '+y};
function script(src){return new Promise((ok,no)=>{const e=document.createElement('script');e.src=src;e.onload=ok;e.onerror=()=>no(new Error('missing '+src));document.head.appendChild(e)})}
function kind(k){return D.legs.find(l=>l[0]===k)[3]}
function unit(k){return D.legs.find(l=>l[0]===k)[4]}
function label(k){return D.legs.find(l=>l[0]===k)[1]}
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
function scores(W,w,ref){
  const Z=zmat(W),N=D.N,K=D.core.length,sc=new Float64Array(N).fill(NaN);let nr=0;
  for(let j=0;j<K;j++)nr+=Z[ref*K+j]*Z[ref*K+j];nr=Math.sqrt(nr);
  const lim=ref-Math.max(W,D.min_age);
  for(let t=W;t<=lim;t++){let dot=0,nz=0,bad=false;for(let j=0;j<K;j++){const a=Z[t*K+j];if(a!==a){bad=true;break}dot+=a*Z[ref*K+j];nz+=a*a}
    if(bad)continue;nz=Math.sqrt(nz);sc[t]=w*dot/(nz*nr)+(1-w)*Math.min(nz,nr)/Math.max(nz,nr)}
  return sc;
}
function pick(W,w,n){
  const key='p'+W+'|'+w+'|'+n;if(cache[key])return cache[key];
  const ref=D.N-1,sc=scores(W,w,ref),idx=[];for(let t=0;t<D.N;t++)if(sc[t]===sc[t])idx.push(t);
  idx.sort((a,b)=>sc[b]-sc[a]);const out=[],used=new Set(),gap=Math.max(W,D.min_gap);
  for(const t of idx){if(out.length>=n)break;if(out.some(m=>Math.abs(t-m.t)<gap))continue;const e=D.epOf[t];if(e>=0&&used.has(e))continue;if(e>=0)used.add(e);out.push({t,s:sc[t],e})}
  return cache[key]=out;
}
function fwd(t,k,h){if(t+h>=D.N)return null;const a=D.lv[k][t],b=D.lv[k][t+h];if(a==null||b==null)return null;return kind(k)==='r'?(b/a-1)*100:b-a}
function base(k,h){const key='b'+k+h;if(cache[key])return cache[key];const a=[];let up=0;for(let t=0;t+h<D.N;t++){const v=fwd(t,k,h);if(v!=null){a.push(v);if(v>0)up++}}return cache[key]={med:med(a),up:a.length?up/a.length*100:null,n:a.length}}
function chg(t,k,W){const a=D.lv[k][t-W],b=D.lv[k][t];if(a==null||b==null)return null;return kind(k)==='r'?(b/a-1)*100:b-a}
// ---- rendering ----
function shell(){
  el('mktAnalog').innerHTML=`<div class="ma-bar"><div class="ma-grp"><span class="ma-lbl">Window (sessions)</span>${D.windows.map(W=>`<button class="ma-b" data-w="${W}">${W}</button>`).join('')}</div>
  <div class="ma-grp"><span class="ma-lbl">Score: direction / size</span>${D.blends.map(b=>`<button class="ma-b" data-b="${b}">${Math.round(b*100)} / ${Math.round((1-b)*100)}</button>`).join('')}</div></div>
  <div class="ma-yard" id="maYard"></div><div class="ma-scroll" id="maTab"></div>
  <div class="ma-grid2"><div class="ma-card" id="maEp"></div><div class="ma-card"><div class="ma-grp" id="maAssets" style="margin-bottom:4px"></div><div id="maChart" style="height:380px"></div><div class="ma-note" id="maChartNote"></div></div></div>
  <div class="ma-grid2"><div class="ma-card"><div class="ma-h" style="margin-top:0">The ways out</div><div id="maWays"></div></div><div class="ma-card"><div class="ma-h" style="margin-top:0">Which episodes match at more than one window</div><div class="ma-scroll" id="maGrid"></div></div></div>
  <div class="ma-note" id="maFoot"></div>`;
  el('mktAnalog').addEventListener('click',e=>{const b=e.target.closest('button.ma-b');if(b){if(b.dataset.w){S.W=+b.dataset.w;S.sel=0}else if(b.dataset.b){S.w=+b.dataset.b;S.sel=0}else if(b.dataset.a){S.asset=b.dataset.a}draw();return}
    const r=e.target.closest('tr.ma-row');if(r){S.sel=+r.dataset.i;draw()}const g=e.target.closest('td[data-gw]');if(g){S.W=+g.dataset.gw;S.sel=0;draw()}});
}
function draw(){
  document.querySelectorAll('#mktAnalog button.ma-b').forEach(b=>{b.classList.toggle('on',(b.dataset.w&&+b.dataset.w===S.W)||(b.dataset.b&&+b.dataset.b===S.w)||(b.dataset.a&&b.dataset.a===S.asset))});
  const M=pick(S.W,S.w,D.top_n),nu=D.null[S.W+'|'+S.w],ref=D.N-1,H=D.horizons,HL=['+1 mo','+3 mo','+6 mo','+12 mo'];
  if(S.sel>=M.length)S.sel=0;
  // the yardstick
  const q=nu.q.map(v=>Math.round(v*100)),best=Math.round(M[0].s*100);
  const verdict=nu.pct>=90?'an unusually close match':(nu.pct>=60?'a somewhat closer match than usual':(nu.pct>=40?'an ordinary match':'a weaker match than usual'));
  el('maYard').innerHTML=`<b>The yardstick.</b> The ${S.W} sessions to ${fmtD(D.asof)} score <b>${best}%</b> against their closest past stretch. Run the same search from ${nu.n} other dates and the best match scores <b>${q[2]}%</b> on a typical date (eight in ten fall between ${q[0]}% and ${q[4]}%). So this is <b>${verdict}</b>: today's best score beats ${nu.pct}% of dates. A high score on its own is normal: there is nearly always something in 30 years that looks alike.`;
  // matches table
  const rows=M.map((m,i)=>{const e=m.e>=0?D.episodes[m.e]:null;
    return `<tr class="ma-row${i===S.sel?' ma-sel':''}" data-i="${i}"><td class="l">${i+1}</td><td class="l">${fmtD(D.dates[m.t])}</td><td class="l w">${e?e.name:'<span class="ma-chip ma-none">no story yet</span>'}</td><td class="l">${e?`<span class="ma-chip">${(D.exit_types[e.exit_type]||e.exit_type).split(' - ')[0]}</span>`:''}</td><td><b>${Math.round(m.s*100)}%</b></td>${H.map(h=>{const v=fwd(m.t,'spx',h);return `<td class="${cl(v)}">${sg(v)}</td>`}).join('')}</tr>`}).join('');
  const meds=H.map(h=>med(M.map(m=>fwd(m.t,'spx',h)))),ups=H.map(h=>{const a=M.map(m=>fwd(m.t,'spx',h)).filter(v=>v!=null);return a.length?a.filter(v=>v>0).length+' of '+a.length:'—'});
  const bs=H.map(h=>base('spx',h));
  el('maTab').innerHTML=`<table><thead><tr><th class="l">#</th><th class="l">Window ended</th><th class="l">Episode</th><th class="l">How it ended</th><th>Score</th>${HL.map(x=>`<th>S&amp;P ${x}</th>`).join('')}</tr></thead><tbody>${rows}
  <tr class="ma-foot"><td class="l" colspan="5">Median of these ${M.length} matches</td>${meds.map(v=>`<td class="${cl(v)}">${sg(v)}</td>`).join('')}</tr>
  <tr class="ma-foot"><td class="l" colspan="5">Matches that were higher</td>${ups.map(v=>`<td>${v}</td>`).join('')}</tr>
  <tr class="ma-foot"><td class="l" colspan="5">Any day since 1995, for comparison (median · share higher)</td>${bs.map(b=>`<td class="dim">${sg(b.med)} · ${Math.round(b.up)}%</td>`).join('')}</tr></tbody></table>
  <div class="ma-note">Click a row for its story. One match per episode; ${M.length} matches is a small sample, so the median row is a description, not an estimate. Read it beside the "any day" row.</div>`;
  drawEp(M[S.sel]);drawChart(M);drawWays(M);drawGrid();
  el('maFoot').innerHTML=`Data through ${fmtD(D.asof)} (built ${D.generated}). ${D.N.toLocaleString()} sessions since 1995. 13 scored legs: ${D.core.map(label).join(', ')}. Each leg's move is divided by its own trailing volatility, so a 30bp move in yields and a 5% move in crude are compared on the same footing. Gold, copper and MOVE are shown but not scored (their history starts later). Credit is Moody's Baa and Aaa spreads over the 10-year, because the high-yield series is only public for the last three years. Sources: Yahoo and FRED. Every episode story is a <b>draft</b> until reviewed. Display only: nothing here ranks, sizes or feeds a trade.`;
}
function drawEp(m){
  const e=m.e>=0?D.episodes[m.e]:null,ref=D.N-1,W=S.W,Z=zmat(W),K=D.core.length;
  const legRows=D.legs.map(l=>{const k=l[0],sc=l[5],j=D.core.indexOf(k),a=chg(ref,k,W),b=chg(m.t,k,W),d=unit(k)==='%'?1:(unit(k)==='bp'?0:1);
    const za=sc?Z[ref*K+j]:null,zb=sc?Z[m.t*K+j]:null,same=a!=null&&b!=null&&Math.sign(a)===Math.sign(b);
    return `<tr><td class="l">${l[1]}${sc?'':' <span class="dim">(not scored)</span>'}</td><td class="${cl(a)}">${sg(a,d,unit(k)==='%'?'%':' '+unit(k))}</td><td class="dim">${sc?sg(za,1,'σ'):''}</td><td class="${cl(b)}">${sg(b,d,unit(k)==='%'?'%':' '+unit(k))}</td><td class="dim">${sc?sg(zb,1,'σ'):''}</td><td>${a==null||b==null?'<span class="dim">no data</span>':(same?`<span class="up">same way</span>`:`<span class="dn">opposite</span>`)}</td></tr>`}).join('');
  const story=e?`<h3>${e.name} ${e.status==='reviewed'?'':'<span class="ma-chip ma-draft">draft · not yet reviewed</span>'}</h3><div class="dim">${fmtD(e.start)} to ${e.end?fmtD(e.end):'today'} · <span class="ma-chip">${D.exit_types[e.exit_type]||e.exit_type}</span></div>
    <h4>What the market was pricing</h4><p>${e.priced}</p><h4>What ended it</h4><p>${e.turn}</p><h4>How the exit unfolded</h4><p>${e.exit}</p>${e.sources&&e.sources.length?`<p class="ma-note">Sources: ${e.sources.map((u,i)=>`<a href="${u}" target="_blank" rel="noopener">${new URL(u).hostname.replace('www.','')}</a>`).join(' · ')}</p>`:''}`
    :`<h3>No story yet</h3><p class="dim">This window falls outside the episode library. Add an entry to analog_episodes.json.</p>`;
  el('maEp').innerHTML=`${story}<h4>The ${W} sessions to ${fmtD(D.dates[m.t])} against the ${W} sessions to ${fmtD(D.asof)} · score ${Math.round(m.s*100)}%</h4>
  <div class="ma-scroll"><table><thead><tr><th class="l">Leg</th><th colspan="2">Now</th><th colspan="2">Then</th><th>Direction</th></tr></thead><tbody>${legRows}</tbody></table></div>
  <div class="ma-note">σ = the move measured in units of that leg's own normal ${W}-session move at the time.</div>`;
}
const ASSETS=[['spx','S&P 500'],['y10','10y yield'],['wti','WTI crude'],['dxy','Dollar']];
async function drawChart(M){
  el('maAssets').innerHTML=`<span class="ma-lbl">What happened next</span>`+ASSETS.map(a=>`<button class="ma-b${a[0]===S.asset?' on':''}" data-a="${a[0]}">${a[1]}</button>`).join('');
  if(typeof Plotly==='undefined'){try{await script('https://cdn.plot.ly/plotly-2.27.0.min.js')}catch(e){el('maChart').innerHTML='<div class="dim">Chart library did not load.</div>';return}}
  const k=S.asset,HM=252,xs=[...Array(HM+1).keys()],tr=[],paths=[];
  M.forEach((m,i)=>{const y=xs.map(h=>h===0?0:fwd(m.t,k,h));paths.push(y);const e=m.e>=0?D.episodes[m.e]:null;
    tr.push({x:xs,y,mode:'lines',name:(e?e.name:D.dates[m.t])+' ('+D.dates[m.t].slice(0,7)+')',line:{width:i===S.sel?3:1.2,color:i===S.sel?ACC:'#9FB3BF'},opacity:i===S.sel?1:.75,hovertemplate:'%{y:.1f}<extra>'+(e?e.name:D.dates[m.t])+'</extra>'})});
  tr.push({x:xs,y:xs.map(h=>med(paths.map(p=>p[h]))),mode:'lines',name:'Median of matches',line:{width:3,color:INK}});
  tr.push({x:xs,y:xs.map(h=>h===0?0:(h%3===0||h<6?base(k,h).med:null)),connectgaps:true,mode:'lines',name:'Any day since 1995 (median)',line:{width:2,color:DN,dash:'dot'}});
  const u=kind(k)==='r'?'%':unit(k);
  Plotly.react('maChart',tr,{margin:{l:46,r:10,t:8,b:36},showlegend:false,hovermode:'closest',font:{family:'-apple-system,Segoe UI,Roboto,Arial,sans-serif',size:11,color:INK},
    xaxis:{title:'sessions after the window ended',gridcolor:'#EEF2F5',tickvals:[0,21,63,126,189,252]},yaxis:{title:'change ('+u+')',gridcolor:'#EEF2F5',zerolinecolor:'#9AA7B0'},paper_bgcolor:'#fff',plot_bgcolor:'#fff'},{displayModeBar:false,responsive:true});
  el('maChartNote').innerHTML=`Thin lines are the ${M.length} matches; the highlighted one is the row selected. Black is their median; the dotted red line is what an ordinary day did. The spread between the thin lines is the point: similar starts, very different endings.`;
}
function drawWays(M){
  const by={};M.forEach(m=>{const e=m.e>=0?D.episodes[m.e]:null,t=e?e.exit_type:'_none';(by[t]=by[t]||[]).push({m,e})});
  const order=Object.keys(by).sort((a,b)=>by[b].length-by[a].length);
  el('maWays').innerHTML=`<ul class="ma-ways" style="margin:0;padding-left:18px">${order.map(t=>`<li><b>${by[t].length} of ${M.length}</b> · ${t==='_none'?'No story yet':D.exit_types[t]||t}<br><span class="dim">${by[t].map(x=>x.e?x.e.name:D.dates[x.m.t]).join(' · ')}</span></li>`).join('')}</ul>
  <div class="ma-note">A tally of how the matched episodes ended, from the episode library. It is a list of possibilities to think with, not odds.</div>`;
}
function drawGrid(){
  const all={};D.windows.forEach(W=>pick(W,S.w,D.top_n).forEach((m,i)=>{const id=m.e>=0?'e'+m.e:'d'+D.dates[m.t];(all[id]=all[id]||{name:m.e>=0?D.episodes[m.e].name:D.dates[m.t],c:{}}).c[W]={s:m.s,i}}));
  const rows=Object.values(all).map(r=>({...r,n:Object.keys(r.c).length,tot:Object.values(r.c).reduce((a,b)=>a+b.s,0)})).filter(r=>r.n>=2).sort((a,b)=>b.n-a.n||b.tot-a.tot);
  el('maGrid').innerHTML=rows.length?`<table><thead><tr><th class="l">Episode</th>${D.windows.map(W=>`<th>${W}</th>`).join('')}<th>Windows</th></tr></thead><tbody>${rows.map(r=>`<tr><td class="l w">${r.name}</td>${D.windows.map(W=>r.c[W]?`<td class="ma-cell" data-gw="${W}" style="cursor:pointer;background:rgba(44,84,104,${(0.10+0.5*Math.max(0,(r.c[W].s-0.6)/0.4)).toFixed(2)})" title="rank ${r.c[W].i+1} at ${W} sessions">${Math.round(r.c[W].s*100)}%</td>`:'<td class="dim">·</td>').join('')}<td>${r.n} of ${D.windows.length}</td></tr>`).join('')}</tbody></table>
  <div class="ma-note">An episode that appears in the top ${D.top_n} at several window lengths looks like today at more than one speed. Click a cell to switch to that window.</div>`:'<div class="dim">No episode is in the top matches at more than one window.</div>';
}
window.mktAnalogInit=async function(){
  const box=el('mktAnalog');if(!box)return;
  if(!document.getElementById('maCss')){const st=document.createElement('style');st.id='maCss';st.textContent=CSS;document.head.appendChild(st)}
  box.innerHTML='<div class="dim">Loading 30 years of cross-asset history…</div>';
  try{if(!window.MKT_ANALOG)await script('data/market_analog.js?v='+Date.now())}catch(e){box.innerHTML='<div class="dim">The analog data is not built yet (market_analog.py).</div>';return}
  D=window.MKT_ANALOG;S.W=D.w_def;S.w=D.b_def;prep();shell();draw();
};
window.mktAnalogPick=function(W,w){return pick(W,w,D.top_n).map(m=>({d:D.dates[m.t],s:+m.s.toFixed(3)}))};
})();
