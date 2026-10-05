<script src="https://cdn.plot.ly/plotly-2.27.0.min.js"></script>
<script>
/* Fade vs Momentum - interactive explorer. Server embeds each ratio's daily Spread Lab z-score (zc); the browser loads the Spread Lab
   daily closes (data/pair_universe.json) and recomputes every event, outcome and verdict from ANY starting point, with the same rules
   as ratio_regime.py: event = in-state day (zc >= +1 rich / <= -1 cheap), de-overlapped to one per H sessions, counted only when its
   H-session window has elapsed; base = all days since the start whose H-session move went the stretch's way; verdict needs
   n >= MIN_N, edge >= EDGE pts, p < PMAX (exact two-sided binomial, scipy 'minlike') and an agreeing median. */
const RR = __RRDATA__;
const H = RR.H, MIN_N = RR.min_n, EDGE = RR.edge, PMAX = RR.pmax;
let PX = null, SER = {}, START = RR.default_start, OPEN = null, SHOWALL = false;

function lgam(x){const g=7,c=[0.99999999999980993,676.5203681218851,-1259.1392167224028,771.32342877765313,-176.61502916214059,12.507343278686905,-0.13857109526572012,9.9843695780195716e-6,1.5056327351493116e-7];
 if(x<0.5)return Math.log(Math.PI/Math.sin(Math.PI*x))-lgam(1-x);x-=1;let a=c[0];const t=x+g+0.5;for(let i=1;i<g+2;i++)a+=c[i]/(x+i);return 0.5*Math.log(2*Math.PI)+(x+0.5)*Math.log(t)-t+Math.log(a);}
function binP(k,n,p){if(n<=0)return 1;if(p<=0)return k===0?1:0;if(p>=1)return k===n?1:0;
 const lf=lgam(n+1),pm=i=>Math.exp(lf-lgam(i+1)-lgam(n-i+1)+i*Math.log(p)+(n-i)*Math.log(1-p)),d=pm(k)*(1+1e-7);let s=0;for(let i=0;i<=n;i++){const q=pm(i);if(q<=d)s+=q;}return Math.min(1,s);}
function med(a){if(!a.length)return null;const s=a.slice().sort((x,y)=>x-y),m=s.length>>1;return s.length%2?s[m]:(s[m-1]+s[m])/2;}
const pct=x=>x==null?'-':(x>=0?'+':'')+(x*100).toFixed(2)+'%';

function series(pair){                       // compact (dropna) ratio series, exactly as ratio_regime.py builds r
 if(SER[pair])return SER[pair];const [a,b]=pair.split('/'),A=PX.px[a],B=PX.px[b],z=RR.zc[pair],st=RR.st[pair];if(!A||!B||!z||!st)return null;
 const ix=[],v=[],zz=[],ss=[];for(let i=0;i<RR.dates.length;i++){const x=A[i],y=B[i];if(x==null||y==null||!isFinite(x/y)||y===0)continue;ix.push(i);v.push(x/y);zz.push(z[i]);ss.push(st[i]);}
 return SER[pair]={ix,v,z:zz,st:ss};}
function startPos(s,d){let lo=0;while(lo<s.ix.length&&RR.dates[s.ix[lo]]<d)lo++;return lo;}
function fw(s,j,h){return j+h<s.v.length?s.v[j+h]/s.v[j]-1:null;}
function events(pair,side,d){                // -> {ev:[{j,date,z,lvl,f5,f10,f21,mfe,mae,mom}], base, n}
 const s=series(pair);if(!s)return null;const j0=startPos(s,d);const ev=[];let last=-1e9,bn=0,bk=0;
 for(let j=j0;j<s.v.length;j++){const z=s.z[j],c=s.st[j],f=fw(s,j,H);if(c!=='-'&&f!=null){bn++;if(side*f>0)bk++;}
  if(c==='-')continue;const inS=side>0?c==='R':c==='C';     // exact state from the server (z is rounded for display)
  if(inS&&j-last>H&&f!=null){last=j;let mfe=-1e9,mae=1e9;for(let t=1;t<=H;t++){const q=side*(s.v[j+t]/s.v[j]-1);if(q>mfe)mfe=q;if(q<mae)mae=q;}
   ev.push({j,date:RR.dates[s.ix[j]],z,lvl:s.v[j],f5:fw(s,j,5),f10:fw(s,j,10),f21:f,mfe,mae,mom:side*f>0});}}
 return {ev,base:bn?bk/bn:null,bn};}
function verdict(e,side){                    // e = events(); returns stats + call for this side
 const n=e.ev.length;if(!n||e.base==null)return {n,call:'NO EVENTS'};const k=e.ev.filter(x=>x.mom).length,w=k/n,b=e.base,p=binP(k,n,b),
  ms=med(e.ev.map(x=>side*x.f21)),edge=(w-b)*100;let call='NO EDGE';
 if(n<MIN_N)call='TOO FEW';else if(edge>=EDGE&&p<PMAX&&ms>0)call='MOMENTUM';else if(-edge>=EDGE&&p<PMAX&&ms<0)call='FADE';
 return {n,k,w,b,p,edge,ms,call};}

function setStart(d){START=d;document.querySelectorAll('.stbtn').forEach(x=>x.classList.toggle('on',x.dataset.d===d));
 const ci=document.getElementById('cust');if(ci&&ci.value!==d)ci.value=d;document.getElementById('stLbl').textContent=d;run();}
function run(){if(!PX)return;table();pooled();if(OPEN)detail(OPEN,false);}
function table(){
 const rows=[];for(const m of RR.meta){if(!SHOWALL&&m.state==='neutral')continue;const side=m.state==='cheap'?-1:1,e=events(m.pair,side,START);if(!e)continue;
  rows.push([m,side,verdict(e,side)]);}
 rows.sort((a,b)=>(b[0].state!=='neutral')-(a[0].state!=='neutral')||Math.abs(b[0].zc)-Math.abs(a[0].zc));
 const cls=c=>c==='FADE'?'F':c==='MOMENTUM'?'M':'X';
 document.getElementById('xtb').innerHTML=rows.map(([m,side,v])=>`<tr class="clk${OPEN===m.pair?' sel':''}" onclick="detail('${m.pair}',true)"><td><b>${m.pair}</b>${m.held||''}<div class="sm">${m.label}</div></td><td class="sm">${m.group}</td>`+
  `<td>${m.state} ${m.zc>=0?'+':''}${m.zc.toFixed(2)}</td><td>${side>0?'rich':'cheap'}</td><td>${v.n}</td><td>${v.n?(v.w*100).toFixed(0)+'% vs '+(v.b*100).toFixed(0)+'%':'-'}</td>`+
  `<td class="${v.edge<0?'f':'m'}">${v.n?(v.edge>=0?'+':'')+v.edge.toFixed(1):'-'}</td><td>${v.n?pct(v.ms):'-'}</td><td>${v.n?v.p.toFixed(3):'-'}</td><td><span class="call ${cls(v.call)}">${v.call}</span></td></tr>`).join('')||'<tr><td colspan="10">No ratios.</td></tr>';
 document.getElementById('xcount').textContent=rows.length+' ratios';}
function pooled(){
 const fam={};for(const m of RR.meta){for(const side of [1,-1]){const e=events(m.pair,side,START);if(!e)continue;const k=e.ev.filter(x=>x.mom).length;
  for(const g of [m.group,'ALL']){const f=fam[g]||(fam[g]={n:0,k:0,bs:0});f.n+=e.ev.length;f.k+=k;f.bs+=(e.base||0)*e.ev.length;}}}
 for(const [g,f] of Object.entries(fam)){const td=document.getElementById('pc_'+g.replace(/[^A-Za-z0-9]/g,'_'));if(!td)continue;
  if(!f.n){td.innerHTML='-';td.style.background='';continue;}const w=f.k/f.n,b=f.bs/f.n,e=(w-b)*100,p=binP(f.k,f.n,b),a=Math.min(Math.abs(e)/20,1);
  const tag=p<PMAX&&Math.abs(e)>=3?(e<0?' FADE':' MOM'):'';td.style.background=e<0?`rgba(176,58,46,${(0.10+0.55*a).toFixed(2)})`:`rgba(27,122,110,${(0.10+0.55*a).toFixed(2)})`;
  td.title=`momentum win ${(w*100).toFixed(1)}% vs base ${(b*100).toFixed(1)}%, p ${p.toFixed(4)}`;td.innerHTML=`<b>${e>=0?'+':''}${e.toFixed(1)}</b>${tag}<span>n${f.n}</span>`;}}
function detail(pair,scroll){
 OPEN=pair;document.querySelectorAll('#xtb tr').forEach(t=>t.classList.toggle('sel',t.querySelector('b')&&t.querySelector('b').textContent===pair));
 const s=series(pair),m=RR.meta.find(x=>x.pair===pair);if(!s)return;const j0=startPos(s,START),box=document.getElementById('pop');if(box.hidden){box.hidden=false;document.body.classList.add('noscroll');LASTFOCUS=document.activeElement;setTimeout(()=>{const b=box.querySelector('.popx');if(b)b.focus();},0);}
 const R=events(pair,1,START),C=events(pair,-1,START),vR=verdict(R,1),vC=verdict(C,-1);
 const sum=(v,lbl)=>v.n?`<div class="kpi"><b>${lbl}: ${v.call}</b><span>n${v.n} &middot; momentum ${(v.w*100).toFixed(0)}% vs base ${(v.b*100).toFixed(0)}% (${v.edge>=0?'+':''}${v.edge.toFixed(1)}) &middot; median ${pct(v.ms)} &middot; p ${v.p.toFixed(3)}</span></div>`:`<div class="kpi"><b>${lbl}: no events</b><span>since ${START}</span></div>`;
 document.getElementById('detH').innerHTML=`${pair} <span class="sm">${m?m.label:''} &middot; from ${START} &middot; today ${m?m.state+' '+m.zc.toFixed(2):''}</span>`;
 document.getElementById('detK').innerHTML=sum(vR,'Rich stretches')+sum(vC,'Cheap stretches');
 const X=s.ix.slice(j0).map(i=>RR.dates[i]),Y=s.v.slice(j0),Zs=s.z.slice(j0),all=[...R.ev.map(e=>({...e,side:1})),...C.ev.map(e=>({...e,side:-1}))].sort((a,b)=>a.j-b.j);
 const mk=(arr,col,name)=>({x:arr.map(e=>e.date),y:arr.map(e=>e.lvl),mode:'markers',name,marker:{size:10,color:col,symbol:arr.map(e=>e.side>0?'triangle-down':'triangle-up'),line:{width:1,color:'#fff'}},
  text:arr.map(e=>`${e.date} ${e.side>0?'rich':'cheap'} z ${e.z.toFixed(2)}<br>+21: ${pct(e.f21)} -> ${e.mom?'MOMENTUM':'FADE'}`),hoverinfo:'text',xaxis:'x',yaxis:'y'});
 Plotly.newPlot('detC',[{x:X,y:Y,mode:'lines',name:pair,line:{color:'#2C5468',width:1.6},xaxis:'x',yaxis:'y'},mk(all.filter(e=>e.mom),'#1B7A6E','momentum won'),mk(all.filter(e=>!e.mom),'#B03A2E','fade won'),
  {x:X,y:Zs,mode:'lines',name:'z-score (zc)',line:{color:'#B4711E',width:1.2},xaxis:'x',yaxis:'y2'}],
  {grid:{rows:2,columns:1,roworder:'top to bottom'},height:520,margin:{l:56,r:16,t:10,b:36},paper_bgcolor:'#fff',plot_bgcolor:'#fff',font:{size:12,color:'#14212B'},legend:{orientation:'h',y:1.08},hovermode:'closest',
   yaxis:{domain:[0.36,1],title:'ratio',gridcolor:'#EEF2F4'},yaxis2:{domain:[0,0.28],title:'zc',gridcolor:'#EEF2F4',zeroline:true},xaxis:{anchor:'y2',gridcolor:'#EEF2F4'},
   shapes:[1,-1].map(v=>({type:'line',xref:'paper',x0:0,x1:1,yref:'y2',y0:v,y1:v,line:{color:'#9AA8B1',width:1,dash:'dot'}}))},{displaylogo:false,responsive:true});
 document.getElementById('detT').innerHTML=all.map(e=>`<tr><td>${e.date}</td><td>${e.side>0?'rich':'cheap'}</td><td>${e.z.toFixed(2)}</td><td>${e.lvl.toPrecision(5)}</td><td>${pct(e.f5)}</td><td>${pct(e.f10)}</td><td>${pct(e.f21)}</td><td>${pct(e.side*e.mfe)} / ${pct(e.side*e.mae)}</td><td><span class="call ${e.mom?'M':'F'}">${e.mom?'MOMENTUM':'FADE'}</span></td></tr>`).reverse().join('')||'<tr><td colspan="9">No events since this start.</td></tr>';
 spaghetti(pair,s,j0,R.ev,C.ev);
 if(scroll)box.scrollTop=0;}
let LASTFOCUS=null;
function closePop(){const box=document.getElementById('pop');if(box.hidden)return;box.hidden=true;document.body.classList.remove('noscroll');OPEN=null;document.querySelectorAll('#xtb tr').forEach(t=>t.classList.remove('sel'));try{Plotly.purge('detC');Plotly.purge('detS');}catch(e){}if(LASTFOCUS&&LASTFOCUS.focus)LASTFOCUS.focus();}
document.addEventListener('keydown',e=>{if(e.key==='Escape')closePop();});
/* ---- PDF export of the pop-out (jsPDF + autoTable from cdnjs, loaded on first use) ---- */
function loadScript(src){return new Promise((ok,no)=>{if([...document.scripts].some(x=>x.src===src))return ok();const t=document.createElement('script');t.src=src;t.onload=ok;t.onerror=()=>no(new Error('could not load '+src));document.head.appendChild(t);});}
async function pdfLibs(){
 if(!(window.jspdf&&window.jspdf.jsPDF))await loadScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js');
 const probe=new window.jspdf.jsPDF();if(typeof probe.autoTable!=='function')await loadScript('https://cdnjs.cloudflare.com/ajax/libs/jspdf-autotable/3.8.2/jspdf.plugin.autotable.min.js');
 return window.jspdf.jsPDF;}
async function buildPdf(){
 if(!OPEN)throw new Error('open a spread first');
 const JsPDF=await pdfLibs(),pair=OPEN,m=RR.meta.find(x=>x.pair===pair)||{},doc=new JsPDF({orientation:'landscape',unit:'pt',format:'letter'});
 const W=doc.internal.pageSize.getWidth(),Hh=doc.internal.pageSize.getHeight(),M=36;let y=M;
 const teal=[27,122,110],ink=[20,33,43],mut=[95,110,120];
 doc.setFillColor(...teal);doc.rect(0,0,W,46,'F');doc.setTextColor(255,255,255);doc.setFont('helvetica','bold');doc.setFontSize(16);doc.text('ALPHA QUERY',M,29);
 doc.setFont('helvetica','normal');doc.setFontSize(10);doc.text('Fade vs Momentum - ratio regimes',W-M,22,{align:'right'});doc.text('closes through '+(PX&&PX.asof||''),W-M,36,{align:'right'});
 doc.setFillColor(212,88,10);doc.rect(0,46,W,3,'F');y=74;
 doc.setTextColor(...ink);doc.setFont('helvetica','bold');doc.setFontSize(17);doc.text(pair+'  '+(m.label||''),M,y);
 doc.setFont('helvetica','normal');doc.setFontSize(10);doc.setTextColor(...mut);
 doc.text(`Window from ${START}  |  today: ${m.state||''} (zc ${m.zc!=null?(m.zc>=0?'+':'')+m.zc.toFixed(2):'-'})  |  event = Spread Lab zc beyond +/-1, one per ${H} sessions; outcome over ${H} sessions vs the window's own base`,M,y+15);
 y+=34;
 const kp=[...document.querySelectorAll('#detK .kpi')].map(k=>[k.querySelector('b')?k.querySelector('b').innerText:'',k.querySelector('span')?k.querySelector('span').innerText:'']);
 const bw=(W-2*M-12)/2;kp.forEach((k,i)=>{const x=M+i*(bw+12);doc.setDrawColor(226,232,236);doc.setFillColor(246,248,249);doc.roundedRect(x,y,bw,40,5,5,'FD');
  doc.setTextColor(...ink);doc.setFont('helvetica','bold');doc.setFontSize(11);doc.text(k[0],x+10,y+16);doc.setFont('helvetica','normal');doc.setFontSize(8.5);doc.setTextColor(...mut);doc.text(doc.splitTextToSize(k[1].replace(/\u00b7/g,'|'),bw-20),x+10,y+29);});
 y+=54;
 const img=async(id,w,h)=>Plotly.toImage(document.getElementById(id),{format:'jpeg',width:w,height:h,scale:2});   // JPEG: no alpha, ~50x smaller than PNG in jsPDF
 const c1=await img('detC',1400,600),c2=await img('detS',1400,520);const iw=W-2*M;
 doc.setTextColor(...ink);doc.setFont('helvetica','bold');doc.setFontSize(11);doc.text('Ratio since the start, every event marked (zc below)',M,y);y+=6;
 let ih=iw*600/1400;if(y+ih>Hh-M){ih=Hh-M-y;}doc.addImage(c1,'JPEG',M,y,iw*(ih/(iw*600/1400)),ih);
 doc.addPage();y=M+10;doc.setFont('helvetica','bold');doc.setFontSize(11);doc.setTextColor(...ink);doc.text('Spaghetti: the ratio\'s path after each event (% from the event close) - green = momentum, red = fade; thick = median, dashed = any day',M,y);y+=8;
 doc.addImage(c2,'JPEG',M,y,iw,iw*520/1400);y+=iw*520/1400+16;
 const rows=[...document.querySelectorAll('#detT tr')].map(tr=>[...tr.children].map(td=>td.innerText.replace(/\u2212/g,'-')));
 doc.addPage();doc.setFont('helvetica','bold');doc.setFontSize(11);doc.setTextColor(...ink);doc.text(`Every event and its outcome (${rows.length})`,M,M+10);
 doc.autoTable({startY:M+18,head:[['Event date','Stretch','zc','Ratio','+5','+10','+'+H,'Best / worst inside '+H,'Outcome']],body:rows,theme:'grid',
  styles:{fontSize:8.5,cellPadding:3,textColor:ink},headStyles:{fillColor:[238,243,245],textColor:mut,fontStyle:'bold'},margin:{left:M,right:M},
  didParseCell:d=>{if(d.section==='body'&&d.column.index===8){d.cell.styles.fontStyle='bold';d.cell.styles.textColor=d.cell.raw==='MOMENTUM'?[15,107,95]:[156,47,35];}}});
 const n=doc.getNumberOfPages();for(let i=1;i<=n;i++){doc.setPage(i);doc.setFontSize(8);doc.setTextColor(...mut);
  doc.text('Alpha Query  |  Educational research, not investment advice. Historical, hypothetical results; past outcomes do not predict future results.  |  generated '+new Date().toLocaleString(),M,Hh-16);
  doc.text(`page ${i} of ${n}`,W-M,Hh-16,{align:'right'});}
 return doc;}
async function downloadPdf(){
 const b=document.getElementById('pdfBtn'),t=b.innerHTML;b.disabled=true;b.textContent='Building PDF...';
 try{const doc=await buildPdf();doc.save(`FadeMomentum_${OPEN.replace(/[^A-Za-z0-9]+/g,'-')}_from-${START}.pdf`);}
 catch(e){alert('PDF could not be built: '+e.message);}finally{b.disabled=false;b.innerHTML=t;}}

function spaghetti(pair,s,j0,rich,cheap){                // forward path of the ratio after each event, per side, vs the window's any-day median path
 const T=[...Array(H+1).keys()],path=j=>T.map(t=>j+t<s.v.length?(s.v[j+t]/s.v[j]-1)*100:null);
 const base=T.map(t=>{if(t===0)return 0;const a=[];for(let j=j0;j+t<s.v.length;j++)a.push((s.v[j+t]/s.v[j]-1)*100);return med(a);});
 const tr=[],ann=[];const sides=[[rich,'Rich stretches','x','y'],[cheap,'Cheap stretches','x2','y2']];
 for(const [ev,title,xa,ya] of sides){
  for(const e of ev){const p=path(e.j);tr.push({x:T,y:p,mode:'lines',line:{width:1.1,color:e.mom?'rgba(27,122,110,.55)':'rgba(176,58,46,.55)'},xaxis:xa,yaxis:ya,showlegend:false,
   hovertemplate:e.date+' '+(title.startsWith('Rich')?'rich':'cheap')+' z '+e.z.toFixed(2)+'<br>+%{x}: %{y:.2f}%<br>'+(e.mom?'MOMENTUM':'FADE')+'<extra></extra>'});}
  if(ev.length){const mp=T.map(t=>med(ev.map(e=>path(e.j)[t]).filter(v=>v!=null)));tr.push({x:T,y:mp,mode:'lines',line:{width:3.2,color:'#14212B'},name:'median of events',xaxis:xa,yaxis:ya,showlegend:xa==='x',hovertemplate:'median +%{x}: %{y:.2f}%<extra></extra>'});}
  tr.push({x:T,y:base,mode:'lines',line:{width:2,color:'#8b98a8',dash:'dash'},name:'any day (base)',xaxis:xa,yaxis:ya,showlegend:xa==='x',hovertemplate:'any day +%{x}: %{y:.2f}%<extra></extra>'});
  const k=ev.filter(e=>e.mom).length;ann.push({text:`<b>${title}</b> - ${ev.length} event${ev.length===1?'':'s'}${ev.length?` - ${k} momentum / ${ev.length-k} fade`:''}`,xref:xa==='x'?'x domain':'x2 domain',yref:ya==='y'?'y domain':'y2 domain',x:0,y:1.12,showarrow:false,xanchor:'left',font:{size:12}});}
 Plotly.newPlot('detS',tr,{grid:{rows:1,columns:2,pattern:'independent'},height:400,margin:{l:52,r:16,t:40,b:40},paper_bgcolor:'#fff',plot_bgcolor:'#fff',font:{size:12,color:'#14212B'},
  legend:{orientation:'h',y:-0.18},annotations:ann,hovermode:'closest',xaxis:{title:'sessions after the event',gridcolor:'#EEF2F4',dtick:5},xaxis2:{title:'sessions after the event',gridcolor:'#EEF2F4',dtick:5},
  yaxis:{title:'% from the event close',gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'},yaxis2:{gridcolor:'#EEF2F4',zeroline:true,zerolinecolor:'#9AA8B1'}},{displaylogo:false,responsive:true});}

window.addEventListener('load',()=>{
 document.getElementById('xstat').textContent='loading the Spread Lab closes...';
 fetch('data/pair_universe.json').then(r=>r.json()).then(j=>{if(j.dates.length!==RR.dates.length||j.dates[j.dates.length-1]!==RR.dates[RR.dates.length-1]){document.getElementById('xstat').textContent='Spread Lab closes ('+j.asof+') and this page are from different builds - reload after the nightly run.';return;}PX=j;document.getElementById('xstat').textContent='closes through '+j.asof;setStart(START);})
  .catch(e=>{document.getElementById('xstat').textContent='Could not load data/pair_universe.json - the explorer needs the Spread Lab closes ('+e+').';});
});
</script>
