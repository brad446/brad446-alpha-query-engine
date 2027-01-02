"""Advisor Idea Lab — the Query Machine in advisor chrome, without the desk.

The internal page (query_machine.py, ADVISOR false) is unchanged: it still builds
a trading brief, sizes with Kelly/Brier, suggests option structures, and can send
to the desk. This module flips that one flag and wraps the same engine for firms.

Old URLs advisor_intake.html and advisor_query.html redirect here.
"""
import query_machine as QM

# Placeholder the desk page uses. The advisor edition asks a client-style question.
_DESK_PLACEHOLDER = (
    'placeholder="Silver futures were down over 5% today - show me the forward returns '
    'for any session in which SI dropped at least that much and was already below its 65-day MA"'
)
_ADVISOR_PLACEHOLDER = (
    'placeholder="What happens to SPY over the next 21 sessions after it closes below its 200-day moving average?"'
)


def advisor_script():
    js = QM.JS
    needle = "const ADVISOR = false;"
    if js.count(needle) != 1:
        raise RuntimeError("query_machine.js must contain exactly one advisor flag")
    return js.replace(needle, "const ADVISOR = true;", 1)


def advisor_qm_body():
    body = QM.BODY.replace('<div class="qm">', '<div class="qm adv">', 1)
    body = body.replace(_DESK_PLACEHOLDER, _ADVISOR_PLACEHOLDER, 1)
    body = body.replace(
        '<button id="go">Ask</button>',
        '<button id="go">Ask</button><button type="button" class="sec" id="il-save">Save to your firm</button>',
        1)
    return body


ADV_CSS = """
.qm.adv{--acc:#0E2340;--ink:#1A1508;--line:#E6DDCB;--mut:#6A5F4A;--up:#1B7A43;--dn:#B22222;--gold:#B8935A}
.qm.adv button{background:#0E2340}
.qm.adv button.sec{background:#fff;color:#0E2340;border:1px solid #D8CBAF}
.qm.adv .ex span{border-color:#E6DDCB;background:#fff}
.qm.adv .ex span:hover{border-color:#B8935A;color:#0E2340}
.il-rule{background:#fff;border:1px solid #E6DDCB;border-left:3px solid #B8935A;border-radius:0 10px 10px 0;padding:12px 16px;margin:8px 0 16px;font-size:14px;color:#4A4030;max-width:78ch}
.il-starts{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 14px}
.il-starts button{font:inherit;font-size:13px;font-weight:700;padding:8px 12px;border-radius:999px;border:1px solid #D8CBAF;background:#fff;color:#0E2340;cursor:pointer}
.il-starts button:hover{border-color:#B8935A}
.il-firm{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;margin-top:22px}
@media(max-width:800px){.il-firm{grid-template-columns:1fr}}
.il-card{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:16px 18px}
.il-card h2{font-size:16px;margin:0 0 8px;color:#0E2340}
.il-card p{font-size:13.5px;color:#4A4030;margin:0 0 10px}
.il-card textarea{width:100%;box-sizing:border-box;min-height:72px;font:inherit;padding:8px 10px;border:1px solid #D8CBAF;border-radius:8px}
.il-card button{font:inherit;font-weight:700;background:#0E2340;color:#fff;border:0;border-radius:8px;padding:8px 14px;cursor:pointer;margin-top:8px}
.il-msg{font-size:13px;min-height:1.2em;margin-top:8px}
.il-msg.err{color:#B22222}.il-msg.ok{color:#1B7A43}
.il-item{border:1px solid #E6DDCB;border-radius:10px;padding:10px 12px;background:#FBF9F4;margin-top:8px}
.il-item .q{font-size:14px;color:#1A1508;margin:4px 0}
.il-meta{font-size:12px;color:#6A5F4A;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.il-chip{display:inline-block;font-size:11px;font-weight:800;letter-spacing:.04em;text-transform:uppercase;padding:2px 8px;border-radius:999px;background:#F5EDD9;color:#8A6400}
.il-chip.done{background:#E3F0E7;color:#1B7A43}
.il-chip.failed{background:#F6E4E3;color:#B22222}
.il-item a{color:#0E2340;font-weight:700}
#il-frame{width:100%;height:720px;border:1px solid #E6DDCB;border-radius:8px;background:#fff;margin-top:8px}
"""

FIRM_JS = r"""
<script>
(function(){
  var lastIntake = null, lastQ = '';
  var $ = function(id){ return document.getElementById(id); };
  function esc(s){ return String(s==null?'':s).replace(/[&<>"]/g,function(c){return ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'})[c];}); }
  var STARTERS = [
    {t:'Moving-average cross', q:'What happens to SPY over the next 21 sessions after it closes below its 200-day moving average?',
     intake:{kind:'ma_cross', ticker:'SPY', h:21, ma:200, side:'below'}},
    {t:'Big down day', q:'What happens to QQQ over the next 10 sessions after it falls 3% or more in one day?',
     intake:{kind:'move', ticker:'QQQ', h:10, days:1, pct:-3}},
    {t:'Opening gap', q:'What happens to IWM over the next 5 sessions after it gaps down 1% or more?',
     intake:{kind:'gap', ticker:'IWM', h:5, pct:-1}},
    {t:'Month-end window', q:'How does SPY do over the last 3 trading days of each month and the first 2 of the next?',
     intake:{kind:'calendar', ticker:'SPY', month:0, last:3, first:2}}
  ];
  var box = $('il-starts');
  STARTERS.forEach(function(s){
    var b = document.createElement('button');
    b.type = 'button';
    b.textContent = s.t;
    b.onclick = function(){
      lastIntake = s.intake; lastQ = s.q;
      var q = $('q'); if(!q) return;
      q.value = s.q; q.focus();
      var go = $('go'); if(go) go.click();
    };
    box.appendChild(b);
  });
  var LAB = {pending:'Waiting to run', running:'Testing now', queued:'With our analysts', done:'Ready', failed:'Could not test'};
  function kindText(it){
    var p = {}; try{ p = JSON.parse(it.params || '{}'); }catch(e){}
    if(it.kind === 'ma_cross') return it.ticker + ': close ' + (p.side || '') + ' its ' + p.ma + '-day average, ' + p.h + ' sessions ahead';
    if(it.kind === 'move') return it.ticker + ': ' + (p.pct < 0 ? 'a drop of ' : 'a rise of ') + Math.abs(p.pct) + '% in ' + p.days + ' days';
    if(it.kind === 'gap') return it.ticker + ': a ' + Math.abs(p.pct) + '% gap ' + (p.pct < 0 ? 'down' : 'up');
    if(it.kind === 'calendar') return it.ticker + ': last ' + (p.last || 0) + ' and first ' + (p.first || 0) + ' trading days';
    return it.question || 'Your idea';
  }
  function load(){
    var L = $('il-list'); if(!L) return;
    fetch('/api/intake', {credentials:'same-origin'}).then(function(r){ return r.json().then(function(j){ return {ok:r.ok, status:r.status, j:j}; }); }).then(function(res){
      if(res.status === 401){ L.innerHTML = '<div class="il-meta">Sign in with your firm code to see ideas saved for your firm. <a href="/__gate?next=/advisor_idea_lab.html">Advisor login</a></div>'; return; }
      if(!res.ok){ L.innerHTML = '<div class="il-msg err">' + esc(res.j.error || 'Could not load your ideas.') + '</div>'; return; }
      var items = res.j.items || [];
      if(!items.length){ L.innerHTML = '<div class="il-meta">Nothing saved yet. Run a question, then save it, or ask the analyst.</div>'; return; }
      L.innerHTML = items.map(function(it){
        var link = it.status === 'done' ? ' <a href="/api/intake/' + esc(it.id) + '" data-brief="' + esc(it.id) + '">Open the brief</a>' : '';
        var sum = it.summary ? '<div class="q"><b>' + esc(it.summary) + '</b></div>' : '';
        return '<div class="il-item"><div class="il-meta"><span class="il-chip ' + esc(it.status) + '">' + esc(LAB[it.status] || it.status) + '</span><span>' + esc((it.created || '').slice(0,16)) + ' UTC</span></div>'
          + '<div class="q">' + esc(kindText(it)) + '</div>' + sum + '<div class="il-meta">' + link + '</div></div>';
      }).join('');
    }).catch(function(){ L.innerHTML = '<div class="il-msg err">Could not load your ideas.</div>'; });
  }
  function say(el, ok, text){ el.className = 'il-msg ' + (ok ? 'ok' : 'err'); el.textContent = text; }
  function submit(body, msg){
    say(msg, true, 'Saving…');
    return fetch('/api/intake', {method:'POST', credentials:'same-origin', headers:{'content-type':'application/json'}, body:JSON.stringify(body)})
      .then(function(r){ return r.json().then(function(j){ return {ok:r.ok, j:j}; }); })
      .then(function(res){
        if(!res.ok){ say(msg, false, res.j.error || 'Could not save.'); return; }
        if(body.kind === 'freeform'){ say(msg, true, 'With the analyst. The brief will appear here for your firm when it is ready.'); load(); return; }
        say(msg, true, 'Testing it against the price history…');
        return fetch('/api/intake/' + res.j.id + '/run', {method:'POST', credentials:'same-origin'})
          .then(function(r){ return r.json(); })
          .then(function(rr){
            if(rr.status === 'done'){
              say(msg, true, rr.summary || 'Your brief is ready.');
              $('il-frame').src = '/api/intake/' + res.j.id;
              $('il-brief').hidden = false;
            } else {
              say(msg, true, 'Saved. The brief will appear in your list within about 30 minutes.');
            }
            load();
          });
      })
      .catch(function(){ say(msg, false, 'Could not save. Check your connection.'); });
  }
  $('il-save').onclick = function(){
    var q = ($('q') && $('q').value || '').trim();
    var msg = $('il-save-msg');
    if(q.length < 10){ say(msg, false, 'Ask a question first, then save it.'); return; }
    var body = (lastIntake && lastQ === q) ? Object.assign({question:q}, lastIntake) : {kind:'freeform', question:q, ticker:''};
    submit(body, msg);
  };
  $('il-analyst').onsubmit = function(ev){
    ev.preventDefault();
    var q = ($('il-aq') && $('il-aq').value || '').trim();
    var msg = $('il-an-msg');
    if(q.length < 10){ say(msg, false, 'Describe the idea in a sentence or two.'); return; }
    submit({kind:'freeform', question:q, ticker:''}, msg).then(function(){ $('il-aq').value = ''; });
  };
  $('il-list').addEventListener('click', function(ev){
    var a = ev.target.closest('a[data-brief]'); if(!a) return;
    ev.preventDefault();
    $('il-frame').src = '/api/intake/' + a.getAttribute('data-brief');
    $('il-brief').hidden = false;
    $('il-brief').scrollIntoView({behavior:'smooth', block:'start'});
  });
  load();
})();
</script>
"""

HERO = """
<div class="hero" style="padding-bottom:18px">
  <div class="kick">Idea Lab</div>
  <h1 style="max-width:18ch">Test a belief against the record.</h1>
  <p>Ask in plain English. The lab reads the question, runs the daily history, and shows what followed. A pattern is worth a conversation only when it has at least <b>10 independent episodes</b>, an edge of at least <b>5 points</b> over what that market does anyway, and a result unlikely to be chance (<b>p below 0.10</b>). Most ideas do not pass. The page says so.</p>
</div>
<div class="il-rule">Counts are episodes, not days. Ten days in one spell are one episode. The client PDF is a description of the history — not a recommendation, not a size, and not a model portfolio.</div>
<div class="il-starts" id="il-starts" aria-label="Guided starters"></div>
"""

FIRM = """
<div class="il-firm">
  <div class="il-card">
    <h2>Ask the analyst</h2>
    <p>If the question is not a price pattern the lab can run — a relationship, a filing, a client&rsquo;s wording — describe it. The brief comes back only to your firm. It is never sent to a trading desk.</p>
    <form id="il-analyst">
      <textarea id="il-aq" maxlength="1500" placeholder="What your client is asking, in a sentence or two"></textarea>
      <button type="submit">Send to the analyst</button>
      <div class="il-msg" id="il-an-msg"></div>
    </form>
    <p class="il-meta" id="il-save-msg" style="margin-top:12px"></p>
  </div>
  <div class="il-card">
    <h2>Your firm&rsquo;s ideas</h2>
    <p>Saved questions and the briefs that came back. Only your firm can open them.</p>
    <div id="il-list"><div class="il-meta">Loading…</div></div>
  </div>
</div>
<div class="il-card" id="il-brief" hidden style="margin-top:16px">
  <h2>Your brief</h2>
  <iframe id="il-frame" title="Private idea brief"></iframe>
</div>
"""


def idea_lab_css():
    return "<style>" + QM.CSS + ADV_CSS + "</style>"


def idea_lab_body():
    return HERO + advisor_qm_body() + FIRM + "<script>" + advisor_script() + "</script>" + FIRM_JS


REDIRECT_HTML = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="0; url=advisor_idea_lab.html">
<link rel="canonical" href="advisor_idea_lab.html">
<title>Idea Lab — AlphaQuery for Advisors</title>
<script>location.replace("advisor_idea_lab.html");</script>
</head><body>
<p><a href="advisor_idea_lab.html">Continue to Idea Lab</a></p>
</body></html>
"""

REDIRECTS = """/advisor_intake.html /advisor_idea_lab.html 301
/advisor_intake /advisor_idea_lab.html 301
/advisor_query.html /advisor_idea_lab.html 301
/advisor_query /advisor_idea_lab.html 301
"""
