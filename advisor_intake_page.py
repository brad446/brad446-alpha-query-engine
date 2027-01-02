"""
advisor_intake_page.py - the body of advisor_intake.html ("Test an Idea"), used by advisor.py (Brad 2026-09-27).

Advisors submit an idea to the AlphaQuery RESEARCH engine; the worker stores it (/api/intake), intake_run.py runs the
truth test and the brief comes back here, private to the firm. Research only - never an avenue for AQI trading.
Plain string (no f-string) so the page's CSS/JS braces need no escaping.
"""

INTAKE_BODY = r"""
<style>
.ti-hero{margin:8px 0 18px}
.ti-hero h1{font-size:30px;line-height:1.15;margin:0 0 8px;color:#16233A}
.ti-hero p{max-width:70ch;color:#4A4030;margin:0 0 6px}
.ti-grid{display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,.95fr);gap:22px;align-items:start}
@media(max-width:860px){.ti-grid{grid-template-columns:1fr}}
.ti-card{background:#fff;border:1px solid #E6DDCB;border-radius:12px;padding:18px}
.ti-card h2{font-size:16px;margin:0 0 12px;color:#16233A}
.ti-types{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-bottom:14px}
.ti-type{border:1px solid #E6DDCB;border-radius:10px;padding:10px 12px;cursor:pointer;background:#FBF9F4;text-align:left;font:inherit;color:inherit}
.ti-type b{display:block;font-size:14px;color:#16233A}
.ti-type span{font-size:12px;color:#6A5F4A}
.ti-type[data-kind="freeform"]{grid-column:1/-1}
.ti-type[aria-pressed="true"]{border-color:var(--accent);box-shadow:inset 0 0 0 1px var(--accent);background:#fff}
.ti-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:10px}
.ti-f label{display:block;font-size:12px;font-weight:700;color:#6A5F4A;margin-bottom:4px;text-transform:uppercase;letter-spacing:.04em}
.ti-f input,.ti-f select,.ti-f textarea{width:100%;box-sizing:border-box;border:1px solid #D8CBAF;border-radius:8px;padding:8px 10px;font:inherit;background:#fff;color:#16233A}
.ti-f textarea{min-height:84px;resize:vertical}
.ti-f input:focus,.ti-f select:focus,.ti-f textarea:focus,.ti-type:focus-visible,.ti-btn:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.ti-preview{background:#FBF9F4;border:1px dashed #D8CBAF;border-radius:8px;padding:10px 12px;font-size:14px;color:#16233A;margin:4px 0 12px}
.ti-btn{background:var(--accent);color:#fff;border:0;border-radius:8px;padding:10px 18px;font:inherit;font-weight:700;cursor:pointer}
.ti-btn[disabled]{opacity:.55;cursor:default}
.ti-msg{font-size:14px;margin-top:10px;min-height:1.2em}
.ti-msg.err{color:#B22222} .ti-msg.ok{color:#1B7A43}
.ti-list{display:grid;gap:10px}
.ti-item{border:1px solid #E6DDCB;border-radius:10px;padding:10px 12px;background:#FBF9F4}
.ti-item .q{font-size:14px;color:#16233A;margin:4px 0}
.ti-item .meta{font-size:12px;color:#6A5F4A;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.chip{display:inline-block;font-size:11px;font-weight:800;letter-spacing:.05em;text-transform:uppercase;padding:3px 8px;border-radius:999px}
.chip.pending,.chip.running{background:#F5EDD9;color:#8A6400}
.chip.queued{background:#EEF1F4;color:#44546A}
.chip.done{background:#E3F0E7;color:#1B7A43}
.chip.failed{background:#F6E4E3;color:#B22222}
.ti-item a{color:var(--accent);font-weight:700;text-decoration:none}
.ti-empty{font-size:14px;color:#6A5F4A}
.ti-fw{font-size:13px;color:#6A5F4A;margin-top:14px;border-top:1px solid #E6DDCB;padding-top:10px}
</style>

<div class="ti-hero">
  <h1>Test an idea</h1>
  <p>Bring us a pattern you or a client believes in. Our research engine tests it against the full price history with the same rules we apply to our own work:
     it counts independent episodes, compares the result with the stock's normal behaviour, and checks whether the difference could be chance.</p>
  <p>Most ideas do not pass. We tell you when they don't, and why. That is the point. Results appear in a few seconds.</p>
</div>

<div class="ti-grid">
  <div class="ti-card">
    <h2>Your idea</h2>
    <div class="ti-types" role="group" aria-label="Type of test">
      <button type="button" class="ti-type" data-kind="ma_cross" aria-pressed="true"><b>Moving-average cross</b><span>after a close above or below its N-day average</span></button>
      <button type="button" class="ti-type" data-kind="move" aria-pressed="false"><b>Big move</b><span>after a rise or drop of X% in N days</span></button>
      <button type="button" class="ti-type" data-kind="gap" aria-pressed="false"><b>Opening gap</b><span>after it opens X% above or below the prior close</span></button>
      <button type="button" class="ti-type" data-kind="calendar" aria-pressed="false"><b>Calendar window</b><span>the last days of a month and/or the first days of the next</span></button>
      <button type="button" class="ti-type" data-kind="freeform" aria-pressed="false"><b>Something else</b><span>describe it; our analysts will design the test</span></button>
    </div>
    <form id="ti-form" novalidate>
      <div class="ti-row">
        <div class="ti-f" data-show="ma_cross move gap calendar"><label for="ti-ticker">Symbol</label><input id="ti-ticker" placeholder="e.g. MSFT or SPY/TLT" autocomplete="off" maxlength="25"></div>
        <div class="ti-f" data-show="ma_cross move gap"><label for="ti-h">Look ahead (sessions)</label><input id="ti-h" type="number" min="1" max="63" value="10"></div>
        <div class="ti-f" data-show="ma_cross move gap"><label for="ti-month">Only in</label><select id="ti-month"><option value="0">any month</option><option value="1">January</option><option value="2">February</option><option value="3">March</option><option value="4">April</option><option value="5">May</option><option value="6">June</option><option value="7">July</option><option value="8">August</option><option value="9">September</option><option value="10">October</option><option value="11">November</option><option value="12">December</option></select></div>
      </div>
      <div class="ti-row" data-show="calendar">
        <div class="ti-f"><label for="ti-cmonth">Month</label><select id="ti-cmonth"><option value="13">every quarter-end</option><option value="0">every month</option><option value="1">January</option><option value="2">February</option><option value="3">March</option><option value="4">April</option><option value="5">May</option><option value="6">June</option><option value="7">July</option><option value="8">August</option><option value="9">September</option><option value="10">October</option><option value="11">November</option><option value="12">December</option></select></div>
        <div class="ti-f"><label for="ti-clast">Last trading days of the month</label><input id="ti-clast" type="number" min="0" max="10" value="3"></div>
        <div class="ti-f"><label for="ti-cfirst">First trading days of the next</label><input id="ti-cfirst" type="number" min="0" max="10" value="2"></div>
      </div>
      <div class="ti-row" data-show="ma_cross">
        <div class="ti-f"><label for="ti-ma">Average (days)</label><input id="ti-ma" type="number" min="5" max="250" value="50"></div>
        <div class="ti-f"><label for="ti-side">Close</label><select id="ti-side"><option value="above">crosses above</option><option value="below">crosses below</option></select></div>
      </div>
      <div class="ti-row" data-show="move">
        <div class="ti-f"><label for="ti-days">Over (days)</label><input id="ti-days" type="number" min="1" max="63" value="5"></div>
        <div class="ti-f"><label for="ti-mpct">Move (%)</label><input id="ti-mpct" type="number" step="0.5" min="-60" max="60" value="-5"></div>
      </div>
      <div class="ti-row" data-show="gap">
        <div class="ti-f"><label for="ti-gpct">Gap (%)</label><input id="ti-gpct" type="number" step="0.5" min="-30" max="30" value="-3"></div>
      </div>
      <div class="ti-f" style="margin-bottom:10px"><label for="ti-q" id="ti-qlab">Why you think it matters (optional)</label><textarea id="ti-q" maxlength="1500" placeholder="The context, or what your client is asking"></textarea></div>
      <div class="ti-preview" id="ti-preview" aria-live="polite"></div>
      <button class="ti-btn" id="ti-send" type="submit">Submit for testing</button>
      <div class="ti-msg" id="ti-msg" role="status"></div>
    </form>
    <div class="ti-fw">Your ideas are used only to produce your research brief, which only your firm can see. They are never used for trading.</div>
  </div>

  <div class="ti-card ti-result" id="ti-result" hidden style="grid-column:1/-1;grid-row:2">
    <h2 id="ti-rtitle">Your brief</h2>
    <iframe id="ti-frame" title="Idea brief" style="width:100%;height:900px;border:1px solid #E6DDCB;border-radius:8px;background:#fff"></iframe>
  </div>

  <div class="ti-card">
    <h2>Your ideas</h2>
    <div class="ti-list" id="ti-list"><div class="ti-empty">Loading…</div></div>
  </div>
</div>

<script>
(function(){
  var kind = "ma_cross";
  var $ = function(id){ return document.getElementById(id); };
  function esc(s){ return String(s==null?"":s).replace(/[&<>"]/g,function(c){return({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"})[c];}); }
  function show(){
    document.querySelectorAll("[data-show]").forEach(function(el){ el.hidden = el.getAttribute("data-show").split(" ").indexOf(kind) < 0; });
    $("ti-qlab").textContent = kind === "freeform" ? "Describe the idea" : "Why you think it matters (optional)";
    preview();
  }
  function num(id){ return Number($(id).value); }
  function preview(){
    var t = ($("ti-ticker").value || "the symbol").toUpperCase(), h = num("ti-h"), s = "";
    var mo = Number($("ti-month").value), inm = mo ? " in " + $("ti-month").options[$("ti-month").selectedIndex].text : "";
    if(kind === "ma_cross") s = "What happens to " + t + " over the next " + h + " sessions after it closes " + $("ti-side").value + " its " + num("ti-ma") + "-day average" + inm + "?";
    else if(kind === "move"){ var p = num("ti-mpct"); s = "What happens to " + t + " over the next " + h + " sessions after it " + (p < 0 ? "falls " : "rises ") + Math.abs(p) + "% or more in " + num("ti-days") + " sessions" + inm + "?"; }
    else if(kind === "gap"){ var g = num("ti-gpct"); s = "What happens to " + t + " over the next " + h + " sessions after it opens " + (g < 0 ? "down " : "up ") + Math.abs(g) + "% or more" + inm + "?"; }
    else if(kind === "calendar"){
      var cm = Number($("ti-cmonth").value), N = num("ti-clast"), M = num("ti-cfirst");
      var MN = ["January","February","March","April","May","June","July","August","September","October","November","December"];
      var sc = cm === 13 ? ["each quarter", "the next quarter"] : (cm ? [MN[cm - 1], MN[cm % 12]] : ["each month", "the next month"]);
      var parts = [];
      if(N) parts.push("the last " + N + " trading day" + (N > 1 ? "s" : "") + " of " + sc[0]);
      if(M) parts.push(N ? "the first " + M + " of " + sc[1] : "the first " + M + " trading day" + (M > 1 ? "s" : "") + " of " + sc[1]);
      s = parts.length ? "How does " + t + " do over " + parts.join(" and ") + "?" : "Pick at least one day for the window.";
    }
    else s = "Our analysts will read your description and design the test. You will see it here when it is ready.";
    $("ti-preview").textContent = s;
  }
  document.querySelectorAll(".ti-type").forEach(function(b){
    b.addEventListener("click", function(){
      kind = b.getAttribute("data-kind");
      document.querySelectorAll(".ti-type").forEach(function(x){ x.setAttribute("aria-pressed", x === b ? "true" : "false"); });
      show();
    });
  });
  ["ti-ticker","ti-h","ti-ma","ti-side","ti-days","ti-mpct","ti-gpct","ti-month","ti-cmonth","ti-clast","ti-cfirst"].forEach(function(id){ $(id).addEventListener("input", preview); $(id).addEventListener("change", preview); });

  var LAB = {pending:"Waiting to run", running:"Testing now", queued:"With our analysts", done:"Ready", failed:"Could not test"};
  function kindText(it){
    var p = {}; try{ p = JSON.parse(it.params || "{}"); }catch(e){}
    if(it.kind === "ma_cross") return it.ticker + ": close " + p.side + " its " + p.ma + "-day average, " + p.h + " sessions ahead";
    var MN = ["","Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"], im = p.month ? " (" + MN[p.month] + " only)" : "";
    if(it.kind === "move") return it.ticker + ": " + (p.pct < 0 ? "a drop of " : "a rise of ") + Math.abs(p.pct) + "% in " + p.days + " days, " + p.h + " sessions ahead" + im;
    if(it.kind === "calendar"){ var MQ = ["every month","Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec","every quarter-end"];
      return it.ticker + ": last " + (p.last || 0) + " + first " + (p.first || 0) + " trading days, " + MQ[p.month || 0]; }
    if(it.kind === "gap") return it.ticker + ": a " + Math.abs(p.pct) + "% gap " + (p.pct < 0 ? "down" : "up") + ", " + p.h + " sessions ahead";
    return it.question || "Your idea";
  }
  function load(){
    fetch("/api/intake", {credentials:"same-origin"}).then(function(r){ return r.json().then(function(j){ return {ok:r.ok, j:j}; }); }).then(function(res){
      var L = $("ti-list");
      if(!res.ok){ L.innerHTML = '<div class="ti-empty">' + esc(res.j.error || "Could not load your ideas.") + (res.j.error === "Please sign in." ? ' <a href="/__gate?next=/advisor_idea_lab.html">Advisor login</a>' : '') + '</div>'; return; }
      var items = res.j.items || [];
      if(!items.length){ L.innerHTML = '<div class="ti-empty">Nothing yet. Submit an idea and it will appear here with its status.</div>'; return; }
      L.innerHTML = items.map(function(it){
        var link = it.status === "done" ? ' <a href="/api/intake/' + esc(it.id) + '" data-brief="' + esc(it.id) + '">Open the brief →</a>' : "";
        var sum = it.summary ? '<div class="q"><b>' + esc(it.summary) + '</b></div>' : "";
        return '<div class="ti-item"><div class="meta"><span class="chip ' + esc(it.status) + '">' + esc(LAB[it.status] || it.status) + '</span><span>' + esc((it.created || "").slice(0,16)) + ' UTC</span></div>'
             + '<div class="q">' + esc(kindText(it)) + '</div>' + sum + '<div class="meta">' + link + '</div></div>';
      }).join("");
    }).catch(function(){ $("ti-list").innerHTML = '<div class="ti-empty">Could not load your ideas. Check your connection and refresh.</div>'; });
  }
  $("ti-form").addEventListener("submit", function(ev){
    ev.preventDefault();
    var m = $("ti-msg"); m.className = "ti-msg"; m.textContent = "";
    var body = {kind:kind, ticker:$("ti-ticker").value.trim(), h:num("ti-h"), month:Number($("ti-month").value), question:$("ti-q").value};
    if(kind === "ma_cross"){ body.ma = num("ti-ma"); body.side = $("ti-side").value; }
    if(kind === "move"){ body.days = num("ti-days"); body.pct = num("ti-mpct"); }
    if(kind === "gap"){ body.pct = num("ti-gpct"); }
    if(kind === "calendar"){ body = {kind:kind, ticker:$("ti-ticker").value.trim(), month:Number($("ti-cmonth").value), last:num("ti-clast"), first:num("ti-cfirst"), question:$("ti-q").value};
      if(body.last + body.first < 1){ m.className = "ti-msg err"; m.textContent = "Pick at least one day for the window."; return; } }
    if(kind !== "freeform" && !body.ticker){ m.className = "ti-msg err"; m.textContent = "Enter a symbol, for example MSFT, or a pair such as SPY/TLT."; return; }
    if(kind === "freeform" && body.question.trim().length < 10){ m.className = "ti-msg err"; m.textContent = "Describe the idea in a sentence or two."; return; }
    $("ti-send").disabled = true;
    fetch("/api/intake", {method:"POST", credentials:"same-origin", headers:{"content-type":"application/json"}, body:JSON.stringify(body)})
      .then(function(r){ return r.json().then(function(j){ return {ok:r.ok, j:j}; }); })
      .then(function(res){
        if(!res.ok){ m.className = "ti-msg err"; m.textContent = res.j.error || "Could not submit. Please try again."; return; }
        $("ti-q").value = "";
        if(kind === "freeform"){ m.className = "ti-msg ok"; m.textContent = "Submitted. Our analysts will design the test."; load(); return; }
        m.className = "ti-msg"; m.textContent = "Testing your idea against the full price history…"; load();
        return fetch("/api/intake/" + res.j.id + "/run", {method:"POST", credentials:"same-origin"})
          .then(function(r){ return r.json(); })
          .then(function(rr){
            if(rr.status === "done"){
              m.className = "ti-msg ok"; m.textContent = rr.summary || "Your brief is ready.";
              $("ti-rtitle").textContent = "Your brief: " + (rr.verdict || "");
              $("ti-frame").src = "/api/intake/" + res.j.id; $("ti-result").hidden = false;
              $("ti-result").scrollIntoView({behavior: "smooth", block: "start"});
            } else {
              m.className = "ti-msg ok"; m.textContent = "Submitted. The instant test could not finish, so it is in the queue; your brief will appear on the right within about 30 minutes.";
            }
            load();
          })
          .catch(function(){ m.className = "ti-msg ok"; m.textContent = "Submitted. Your brief will appear on the right within about 30 minutes."; load(); });
      })
      .catch(function(){ m.className = "ti-msg err"; m.textContent = "Could not submit. Check your connection and try again."; })
      .then(function(){ $("ti-send").disabled = false; });
  });
  $("ti-list").addEventListener("click", function(ev){
    var a = ev.target.closest("a[data-brief]"); if(!a) return;
    ev.preventDefault(); $("ti-frame").src = "/api/intake/" + a.getAttribute("data-brief"); $("ti-rtitle").textContent = "Your brief";
    $("ti-result").hidden = false; $("ti-result").scrollIntoView({behavior: "smooth", block: "start"});
  });
  show(); load(); setInterval(load, 60000);
})();
</script>
"""
