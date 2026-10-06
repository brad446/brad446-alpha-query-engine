"""plchart.py - interactive P&L charts for the AQI terminal (Brad 2026-10-06: "wherever there is a PL graph ... some key command and
the ability to scroll back and forth and see what prior PL levels were").

One small client-side engine (no CDN) that turns any time-series chart into a scrubbable, zoomable one. The server still writes the
static SVG as a fallback; plc(spec, fallback_svg) wraps it in a <div class="plc"> carrying the data, and the engine renders over it.

    hover / tap ........ crosshair + readout (time, every series)
    click or C ......... focus a chart (C cycles through the page's charts)
    <- / ->  ........... step one point        Shift+<- / -> ... step 10        Home / End ... first / last point
    + / - .............. zoom in / out around the cursor          [ / ] ... pan back / forward    0 ... reset    Esc ... clear
    drag ............... pan                  Ctrl + wheel ... zoom
The Y axis rescales to the visible window, so a zoomed stretch shows its own levels.

spec = {"x": [labels], "s": [{"y": [...], "c": "#hex", "name": "...", "w": 2.2, "area": bool, "dash": "6 4"}],
        "fmt": "money" | "num1" | "pct", "band": [i, j] (shade between two series), "bars": {"y": [...], "name": "..."}, "h": 300,
        "marks": [{"i": index, "label": "...", "c": "#hex"}] (vertical markers, e.g. the time-rung horizon)}
"""
import json
from html import escape as _esc

CSS = """<style>
.plc{position:relative;outline:none;border-radius:10px}
.plc:focus-visible{box-shadow:0 0 0 2px #d4a24e}
.plc svg{width:100%;height:auto;display:block;touch-action:pan-y;cursor:crosshair;user-select:none}
.plc .plbar{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;min-height:22px;margin:0 0 4px;font-size:11.5px;color:#9aa7b8;font-variant-numeric:tabular-nums}
.plc .plread{flex:1;min-width:200px;color:#c9d3df} .plc .plread b{color:#e8eef5}
.plc .plbtn{background:#11161e;border:1px solid #26313f;color:#c9d3df;border-radius:6px;font:700 11px Inter,Segoe UI,sans-serif;padding:2px 8px;cursor:pointer}
.plc .plbtn:hover{border-color:#d4a24e;color:#e8eef5} .plc .plbtn:focus-visible{outline:2px solid #d4a24e}
.plc .plhint{font-size:10.5px;color:#6b7686}
.plc .plwin{font-size:10.5px;color:#d4a24e}
</style>"""

JS = r"""<script>
(function(){
var NS='http://www.w3.org/2000/svg';
function fm(v,f){if(v==null||isNaN(v))return '&mdash;';if(f==='num1')return v.toFixed(1);if(f==='pct')return (v>=0?'+':'')+v.toFixed(2)+'%';
  v=Math.round(v);return (v>=0?'+$':'-$')+Math.abs(v).toLocaleString();}
function ax(v,f){if(f==='num1')return v.toFixed(1);if(f==='pct')return v.toFixed(1)+'%';var a=Math.abs(v);
  return (v<0?'-':'')+'$'+(a>=1e6?(a/1e6).toFixed(2)+'M':(a>=1e4?(a/1e3).toFixed(0)+'k':Math.round(a).toLocaleString()));}
function mount(el,spec){
  if(el._pl)return;var x=spec.x||[],n=x.length;if(n<2)return;el._pl=1;
  var S=spec.s||[],F=spec.fmt||'money',W=1000,H=spec.h||300,PL=70,PR=16,PT=18,PB=30,PW=W-PL-PR,PH=H-PT-PB;
  var st={a:0,b:n-1,c:null,drag:null};
  var bar=document.createElement('div');bar.className='plbar';
  bar.innerHTML='<span class="plread" aria-live="polite"></span><span class="plwin"></span>'+
   '<button class="plbtn" data-k="-" title="zoom out (-)">&minus;</button><button class="plbtn" data-k="+" title="zoom in (+)">+</button>'+
   '<button class="plbtn" data-k="[" title="pan back ([)">&#9664;</button><button class="plbtn" data-k="]" title="pan forward (])">&#9654;</button>'+
   '<button class="plbtn" data-k="0" title="reset (0)">reset</button><span class="plhint">&larr; &rarr; step &middot; +/&minus; zoom &middot; [ ] pan &middot; drag &middot; C next chart</span>';
  var svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 '+W+' '+H);svg.setAttribute('class','eq');svg.setAttribute('role','img');
  svg.setAttribute('aria-label',(spec.title||'P&L chart')+' - use arrow keys to step through history');
  el.innerHTML='';el.appendChild(bar);el.appendChild(svg);el.tabIndex=0;el.classList.add('plc-on');
  var read=bar.querySelector('.plread'),win=bar.querySelector('.plwin');
  function rng(){var mn=Infinity,mx=-Infinity;for(var k=0;k<S.length;k++){var y=S[k].y;for(var i=st.a;i<=st.b;i++){var v=y[i];if(v==null)continue;if(v<mn)mn=v;if(v>mx)mx=v;}}
    if(spec.bars){var by=spec.bars.y;for(var i=st.a;i<=st.b;i++){var v=by[i];if(v<mn)mn=v;if(v>mx)mx=v;}}
    if(spec.zero!==false&&F!=='num1'){mn=Math.min(mn,0);mx=Math.max(mx,0);}var p=(mx-mn)*.08||1;return [mn-p,mx+p];}
  function draw(){
    var r=rng(),mn=r[0],mx=r[1],m=st.b-st.a;
    var sx=function(i){return PL+(m>0?(i-st.a)/m*PW:PW/2);},sy=function(v){return PT+(mx-v)/(mx-mn)*PH;};
    var h='';for(var k=0;k<5;k++){var gv=mn+(mx-mn)*k/4,gy=sy(gv);h+='<line x1="'+PL+'" y1="'+gy.toFixed(1)+'" x2="'+(W-PR)+'" y2="'+gy.toFixed(1)+'" stroke="#1c2430"/>'+
      '<text x="'+(PL-8)+'" y="'+(gy+4).toFixed(1)+'" text-anchor="end" class="axl">'+ax(gv,F)+'</text>';}
    if(mn<0&&mx>0)h+='<line x1="'+PL+'" y1="'+sy(0).toFixed(1)+'" x2="'+(W-PR)+'" y2="'+sy(0).toFixed(1)+'" stroke="#3a4453" stroke-width="1.2"/>';
    if(spec.bars){var by=spec.bars.y,bw=Math.max(1.5,Math.min(24,PW/(m+1)*.6));for(var i=st.a;i<=st.b;i++){var v=by[i];if(v==null)continue;
      h+='<rect x="'+(sx(i)-bw/2).toFixed(1)+'" y="'+sy(Math.max(v,0)).toFixed(1)+'" width="'+bw.toFixed(1)+'" height="'+Math.max(Math.abs(v)/(mx-mn)*PH,.8).toFixed(1)+'" fill="'+(v>=0?'#3fb950':'#f85149')+'" opacity=".3"/>';}}
    function pts(y){var o=[];for(var i=st.a;i<=st.b;i++){if(y[i]!=null)o.push(sx(i).toFixed(1)+' '+sy(y[i]).toFixed(1));}return o;}
    if(spec.band&&S[spec.band[0]]&&S[spec.band[1]]){var p1=pts(S[spec.band[0]].y),p2=pts(S[spec.band[1]].y).reverse();
      if(p1.length>1)h+='<path d="M'+p1.join(' L')+' L'+p2.join(' L')+' Z" fill="#e3b341" opacity=".14"/>';}
    for(var k=0;k<S.length;k++){var s=S[k],p=pts(s.y);if(p.length<2)continue;
      if(s.area){var z=sy(Math.max(mn,Math.min(mx,0))).toFixed(1);h+='<path d="M'+p[0].split(' ')[0]+' '+z+' L'+p.join(' L')+' L'+p[p.length-1].split(' ')[0]+' '+z+' Z" fill="'+s.c+'" opacity=".10"/>';}
      h+='<path d="M'+p.join(' L')+'" fill="none" stroke="'+s.c+'" stroke-width="'+(s.w||2)+'"'+(s.dash?' stroke-dasharray="'+s.dash+'"':'')+'/>';}
    (spec.marks||[]).forEach(function(mk){if(mk.i<st.a||mk.i>st.b)return;var mx_=sx(mk.i);
      h+='<line x1="'+mx_.toFixed(1)+'" y1="'+PT+'" x2="'+mx_.toFixed(1)+'" y2="'+(PT+PH)+'" stroke="'+(mk.c||'#f85149')+'" stroke-width="1.4" stroke-dasharray="5 4" opacity=".85"/>'+
      '<text x="'+(mx_+5).toFixed(1)+'" y="'+(PT+12)+'" class="axl" fill="'+(mk.c||'#f85149')+'">'+mk.label+'</text>';});
    var nl=Math.min(6,m+1);for(var j=0;j<nl;j++){var i=Math.round(st.a+(m)*j/Math.max(nl-1,1));
      h+='<text x="'+sx(i).toFixed(1)+'" y="'+(H-9)+'" text-anchor="'+(j===0?'start':(j===nl-1?'end':'middle'))+'" class="axl">'+String(x[i]).slice(5,16)+'</text>';}
    var c=st.c;
    if(c!=null){var cx=sx(c);h+='<line x1="'+cx.toFixed(1)+'" y1="'+PT+'" x2="'+cx.toFixed(1)+'" y2="'+(PT+PH)+'" stroke="#d4a24e" stroke-width="1.2" stroke-dasharray="3 3"/>';
      for(var k=0;k<S.length;k++){var v=S[k].y[c];if(v!=null)h+='<circle cx="'+cx.toFixed(1)+'" cy="'+sy(v).toFixed(1)+'" r="4.5" fill="'+S[k].c+'" stroke="#0b0f15" stroke-width="1.5"/>';}
      var parts=['<b>'+String(x[c])+'</b>'];for(var k=0;k<S.length;k++){if(S[k].y[c]!=null)parts.push('<span style="color:'+S[k].c+'">'+(S[k].name||'')+' '+fm(S[k].y[c],F)+'</span>');}
      if(spec.bars&&spec.bars.y[c]!=null)parts.push((spec.bars.name||'change')+' '+fm(spec.bars.y[c],F));
      if(S.length===1&&c>0&&S[0].y[c-1]!=null&&!spec.bars)parts.push('<span style="color:#9aa7b8">vs prior '+fm(S[0].y[c]-S[0].y[c-1],F)+'</span>');
      read.innerHTML=parts.join(' &middot; ');}
    else{var lt=S[0]?S[0].y[st.b]:null;read.innerHTML='<span style="color:#6b7686">hover, or click and use &larr; &rarr;</span>'+(lt!=null?' &middot; last shown <b>'+fm(lt,F)+'</b> ('+String(x[st.b]).slice(5,16)+')':'');}
    win.textContent=(st.a>0||st.b<n-1)?('window '+String(x[st.a]).slice(5,16)+' → '+String(x[st.b]).slice(5,16)+' ('+(m+1)+' of '+n+' pts)'):'';
    svg.innerHTML=h;}
  function clamp(){var m=st.b-st.a;if(st.a<0){st.a=0;st.b=m;}if(st.b>n-1){st.b=n-1;st.a=Math.max(0,n-1-m);}}
  function zoom(f){var m=st.b-st.a,mid=st.c!=null?st.c:Math.round((st.a+st.b)/2),nm=Math.max(4,Math.min(n-1,Math.round(m*f)));
    var t=(mid-st.a)/(m||1);st.a=Math.round(mid-t*nm);st.b=st.a+nm;clamp();draw();}
  function pan(d){st.a+=d;st.b+=d;clamp();draw();}
  function setc(i){i=Math.max(0,Math.min(n-1,i));st.c=i;if(i<st.a)pan(i-st.a);else if(i>st.b)pan(i-st.b);else draw();}
  function idxAt(ev){var b=svg.getBoundingClientRect(),px=(ev.clientX-b.left)/b.width*W,m=st.b-st.a;return Math.max(st.a,Math.min(st.b,Math.round(st.a+(px-PL)/PW*m)));}
  svg.addEventListener('pointermove',function(ev){if(st.drag){var b=svg.getBoundingClientRect(),m=st.b-st.a,d=Math.round((st.drag.x-ev.clientX)/b.width*W/PW*m);
      if(d){st.a=st.drag.a+d;st.b=st.drag.b+d;clamp();} st.c=idxAt(ev);draw();return;} st.c=idxAt(ev);draw();});
  svg.addEventListener('pointerdown',function(ev){st.drag={x:ev.clientX,a:st.a,b:st.b};el.focus({preventScroll:true});});
  window.addEventListener('pointerup',function(){st.drag=null;});
  svg.addEventListener('pointerleave',function(){if(!st.drag&&document.activeElement!==el){st.c=null;draw();}});
  svg.addEventListener('wheel',function(ev){if(!ev.ctrlKey)return;ev.preventDefault();zoom(ev.deltaY<0?0.8:1.25);},{passive:false});
  bar.addEventListener('click',function(ev){var k=ev.target.getAttribute&&ev.target.getAttribute('data-k');if(!k)return;key(k,false);el.focus({preventScroll:true});});
  function key(k,sh){var m=st.b-st.a,c=st.c==null?st.b:st.c;
    if(k==='ArrowLeft'){setc(c-(sh?10:1));return true;} if(k==='ArrowRight'){setc(c+(sh?10:1));return true;}
    if(k==='Home'){setc(0);return true;} if(k==='End'){setc(n-1);return true;}
    if(k==='+'||k==='='){zoom(0.7);return true;} if(k==='-'||k==='_'){zoom(1/0.7);return true;}
    if(k==='['||k==='PageUp'){pan(-Math.max(1,Math.round(m/2)));return true;} if(k===']'||k==='PageDown'){pan(Math.max(1,Math.round(m/2)));return true;}
    if(k==='0'){st.a=0;st.b=n-1;draw();return true;} if(k==='Escape'&&st.c!=null){st.c=null;draw();return true;} return false;}
  el.addEventListener('keydown',function(ev){if(key(ev.key,ev.shiftKey)){ev.preventDefault();ev.stopPropagation();}});
  draw();}
function mountAll(root){[].forEach.call((root||document).querySelectorAll('.plc[data-plc]'),function(el){try{mount(el,JSON.parse(el.getAttribute('data-plc')));}catch(e){}});}
window.PLChart={mount:mount,mountAll:mountAll};
document.addEventListener('keydown',function(ev){if((ev.key==='c'||ev.key==='C')&&!ev.ctrlKey&&!ev.metaKey&&!ev.altKey){
  var t=ev.target;if(t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.tagName==='SELECT'||t.isContentEditable))return;
  var all=[].filter.call(document.querySelectorAll('.plc-on'),function(e){return e.offsetParent!==null;});if(!all.length)return;
  var i=all.indexOf(document.activeElement);var nx=all[(i+1)%all.length];nx.focus();nx.scrollIntoView({block:'center',behavior:'smooth'});ev.preventDefault();}});
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',function(){mountAll();});else mountAll();
})();
</script>"""


def plc(spec, fallback_svg="", title="P&L chart"):
    """wrap a static SVG chart with the data the engine needs; the static SVG stays as the no-JS fallback."""
    spec = dict(spec); spec.setdefault("title", title)
    for s in spec.get("s", []):
        s["y"] = [None if v is None else round(float(v), 4) for v in s["y"]]
    if spec.get("bars"): spec["bars"]["y"] = [None if v is None else round(float(v), 4) for v in spec["bars"]["y"]]
    data = _esc(json.dumps(spec, separators=(",", ":")), quote=True)
    return f'<div class="plc" data-plc="{data}">{fallback_svg}</div>'
