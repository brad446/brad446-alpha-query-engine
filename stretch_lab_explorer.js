/* stretch_lab_explorer.js - MA Stretch Lab pop-out (Brad 2026-10-07: "add the pop out window with various start dates we have used in the
   past to determine what the spaghetti return lines look like visually").
   Opens from a board row or the lookup. For one instrument and one leg/side it draws every past episode's forward path (cumulative % from the
   event close) since the chosen start date, coloured by outcome, with the median episode path, the instrument's own any-day median path (its
   normal drift) and today's episode in gold; plus a table of the odds at +5/10/21/63 for EVERY start date side by side.
   Episode dates come from data/stretch_lab_lib.json (computed nightly by ma_stretch_lab.py - causal, one per episode); closes are fetched on
   demand (data/rc_hist/<T>.json, ratios from data/pair_universe.json), so the page stays light. */
var SL = {lib: null, pu: null, cl: {}, st: null};
var SL_STARTS = [["All", null], ["Nov-21", "2021-11-01"], ["Apr-23", "2023-04-01"], ["Oct-30-23", "2023-10-30"], ["Election-24", "2024-11-05"], ["Tariffs-25", "2025-04-02"], ["War-26", "2026-03-01"]];
var SL_HS = [5, 10, 21, 63], SL_LEGS = [5, 21, 65, 200];

function slLib() { return SL.lib ? Promise.resolve(SL.lib) : fetch('data/stretch_lab_lib.json').then(function (r) { return r.json(); }).then(function (j) { SL.lib = j; return j; }); }
function slPlotly() {
  if (window.Plotly) return Promise.resolve();
  return new Promise(function (ok, bad) { var s = document.createElement('script'); s.src = 'https://cdn.plot.ly/plotly-2.27.0.min.js'; s.onload = ok; s.onerror = bad; document.head.appendChild(s); });
}
function slCloses(t) {
  if (SL.cl[t]) return Promise.resolve(SL.cl[t]);
  if (t.indexOf('/') > 0) {
    var p = SL.pu ? Promise.resolve(SL.pu) : fetch('data/pair_universe.json').then(function (r) { return r.json(); }).then(function (j) { SL.pu = j; return j; });
    return p.then(function (u) {
      var ab = t.split('/'), A = u.px[ab[0]], B = u.px[ab[1]], d = [], c = [];
      for (var i = 0; i < u.dates.length; i++) { if (A[i] != null && B[i] != null && B[i] !== 0) { d.push(u.dates[i]); c.push(A[i] / B[i]); } }
      return (SL.cl[t] = {d: d, c: c});
    });
  }
  return fetch('data/rc_hist/' + encodeURIComponent(t) + '.json').then(function (r) { return r.json(); }).then(function (j) {
    var d = [], c = []; for (var i = 0; i < j.dates.length; i++) { if (j.c[i] != null) { d.push(j.dates[i]); c.push(j.c[i]); } }
    return (SL.cl[t] = {d: d, c: c});
  });
}
function slMed(a) { if (!a.length) return null; var b = a.slice().sort(function (x, y) { return x - y; }), m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; }
function slPct(v) { return v == null ? '&mdash;' : (v > 0 ? '+' : '') + (v * 100).toFixed(2) + '%'; }

function slOpen(t, leg, side) {
  var box = document.getElementById('slM');
  if (!box) {
    box = document.createElement('div'); box.id = 'slM'; box.className = 'slm'; box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true');
    box.innerHTML = '<div class="slc"><button class="slx" onclick="slClose()" aria-label="Close">Close &#10005;</button><h3 id="slT"></h3><div class="sls" id="slS"></div>' +
      '<div class="slctl" id="slCtl"></div><div id="slP" style="height:440px"></div><div class="sln" id="slN"></div><div class="tw"><table id="slTab"></table></div></div>';
    box.addEventListener('click', function (e) { if (e.target === box) slClose(); });
    document.body.appendChild(box);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && SL.st) slClose(); });
  }
  box.hidden = false; document.body.classList.add('slnoscroll');
  SL.st = {t: t, leg: leg || 21, side: side || 'low', h: 21, start: null};
  document.getElementById('slT').textContent = t + ' · loading…';
  Promise.all([slLib(), slCloses(t), slPlotly()]).then(slRender).catch(function (e) { document.getElementById('slT').textContent = t + ' · could not load (' + e + ')'; });
}
function slClose() { var b = document.getElementById('slM'); if (b) b.hidden = true; document.body.classList.remove('slnoscroll'); SL.st = null; }
function slSet(k, v) { SL.st[k] = v; slRender(); }

function slEpisodes(r, st) { return ((r.ep || {})[st.leg + st.side.charAt(0)] || []); }

function slRender() {
  var st = SL.st, r = SL.lib[st.t], C = SL.cl[st.t]; if (!r || !C) return;
  var n = C.c.length, idx = {}; for (var i = 0; i < n; i++) idx[C.d[i]] = i;
  var H = st.h, eps = slEpisodes(r, st).filter(function (d) { return !st.start || d >= st.start; });
  var traces = [], finals = [], comp = [];
  eps.forEach(function (d) {
    var i = idx[d]; if (i == null || i + 1 >= n) return;
    var kmax = Math.min(H, n - 1 - i), x = [], y = [];
    for (var k = 0; k <= kmax; k++) { x.push(k); y.push((C.c[i + k] / C.c[i] - 1) * 100); }
    var done = kmax === H, last = y[y.length - 1];
    if (done) { finals.push(last / 100); comp.push(y); }
    traces.push({x: x, y: y, mode: 'lines', hoverinfo: 'text', text: x.map(function (k, j) { return d + ' · +' + k + 'd ' + y[j].toFixed(2) + '%'; }),
      line: {width: done ? 1 : 2.4, color: done ? (last >= 0 ? 'rgba(15,107,95,.38)' : 'rgba(156,47,35,.38)') : '#E8A838'}, showlegend: false});
  });
  // median of complete episode paths, and the instrument's own any-day median path since the start (its normal drift)
  var medEp = [], base = [], i0 = 0;
  if (st.start) { while (i0 < n && C.d[i0] < st.start) i0++; }
  for (var k = 0; k <= H; k++) {
    medEp.push(comp.length ? slMed(comp.map(function (p) { return p[k]; })) : null);
    if (k === 0) { base.push(0); continue; }
    var v = []; for (var j = i0; j + k < n; j++) v.push(C.c[j + k] / C.c[j] - 1); base.push(v.length ? slMed(v) * 100 : null);
  }
  var ks = []; for (k = 0; k <= H; k++) ks.push(k);
  traces.push({x: ks, y: base, mode: 'lines', name: 'normal drift (any-day median)', line: {width: 2, dash: 'dash', color: '#5F6E78'}});
  if (comp.length) traces.push({x: ks, y: medEp, mode: 'lines', name: 'median after a ' + st.leg + 'd-' + st.side + ' stretch (n' + comp.length + ')', line: {width: 3.4, color: '#1B7A6E'}});
  var win = finals.length ? finals.filter(function (v) { return v > 0; }).length / finals.length * 100 : null;
  var bwin = (function () { var c = 0, t = 0; for (var j = i0; j + H < n; j++) { t++; if (C.c[j + H] > C.c[j]) c++; } return t ? c / t * 100 : null; })();
  var sname = SL_STARTS.filter(function (s) { return s[1] === st.start; }).map(function (s) { return s[0]; })[0] || ('from ' + st.start);
  document.getElementById('slT').textContent = st.t + (r.label && r.label !== st.t ? ' · ' + r.label : '') + ' · ' + st.leg + '-day leg stretched ' + st.side;
  var now = r.now || {};
  document.getElementById('slS').innerHTML = 'Today: ' + SL_LEGS.map(function (m) { return m + 'd ' + (now[m] == null ? 'n/a' : Math.round(now[m]) + 'th'); }).join(' &middot; ') +
    ' pct &middot; ' + r.g.replace('_', ' ') + ' &middot; window <b>' + sname + '</b>: ' + comp.length + ' complete episodes at +' + H + 'd' +
    (win != null ? ', up <b>' + win.toFixed(0) + '%</b> vs ' + (bwin != null ? bwin.toFixed(0) : '?') + '% on any day' : '');
  var b = function (k, v, lab, on) { return '<button class="slb' + (on ? ' on' : '') + '" onclick="slSet(\'' + k + '\',' + v + ')">' + lab + '</button>'; };
  document.getElementById('slCtl').innerHTML =
    '<span>Leg</span>' + SL_LEGS.map(function (m) { return b('leg', m, m + 'd', st.leg === m); }).join('') +
    '<span>Side</span>' + b('side', "'high'", 'High 95-100', st.side === 'high') + b('side', "'low'", 'Low 0-5', st.side === 'low') +
    '<span>Horizon</span>' + SL_HS.map(function (h) { return b('h', h, '+' + h + 'd', st.h === h); }).join('') +
    '<br><span>Start</span>' + SL_STARTS.map(function (s) { return b('start', s[1] ? "'" + s[1] + "'" : 'null', s[0], st.start === s[1]); }).join('') +
    '<input type="date" min="2011-01-01" aria-label="Custom start" value="' + (st.start || '') + '" onchange="slSet(\'start\',this.value?\'\'+this.value+\'\':null)">';
  Plotly.react('slP', traces, {margin: {l: 52, r: 16, t: 10, b: 40}, paper_bgcolor: '#fff', plot_bgcolor: '#fff', hovermode: 'closest',
    xaxis: {title: 'sessions after the stretch', zeroline: false, gridcolor: '#EEF1F3'}, yaxis: {title: '% from the event close', zeroline: true, zerolinecolor: '#9AA7B0', gridcolor: '#EEF1F3'},
    legend: {orientation: 'h', y: 1.08}}, {displaylogo: false, responsive: true});
  document.getElementById('slN').innerHTML = 'Thin lines = every ' + st.leg + 'd-' + st.side + ' episode since the start (green ended up, red ended down); gold = an episode still running (today). ' +
    'Teal = median episode path; dashed = the instrument\'s own any-day median path over the same window. Episodes are the lab\'s own (causal percentile of its full history, one per episode).';
  // odds by START DATE (rows) x horizon (columns)
  var head = '<thead><tr><th>Start</th>' + SL_HS.map(function (h) { return '<th>+' + h + 'd</th>'; }).join('') + '</tr></thead>', rows = '';
  SL_STARTS.forEach(function (s) {
    var e2 = slEpisodes(r, st).filter(function (d) { return !s[1] || d >= s[1]; }), j0 = 0; if (s[1]) { while (j0 < n && C.d[j0] < s[1]) j0++; }
    var tds = SL_HS.map(function (h) {
      var f = []; e2.forEach(function (d) { var i = idx[d]; if (i != null && i + h < n) f.push(C.c[i + h] / C.c[i] - 1); });
      var c = 0, t = 0; for (var j = j0; j + h < n; j++) { t++; if (C.c[j + h] > C.c[j]) c++; }
      if (!f.length) return '<td class="na">&mdash;</td>';
      var w = f.filter(function (v) { return v > 0; }).length / f.length * 100, bw = t ? c / t * 100 : null, ed = bw != null ? w - bw : null;
      return '<td><b>' + w.toFixed(0) + '%</b> vs ' + (bw != null ? bw.toFixed(0) : '?') + '% ' + (ed == null ? '' : '<span class="' + (ed > 0 ? 'e-p' : 'e-n') + '" style="display:inline">' + (ed > 0 ? '+' : '') + ed.toFixed(0) + '</span>') +
        '<span class="s">med ' + slPct(slMed(f)) + ' &middot; n' + f.length + '</span></td>';
    }).join('');
    rows += '<tr class="slr' + (st.start === s[1] ? ' on' : '') + '" onclick="slSet(\'start\',' + (s[1] ? "'" + s[1] + "'" : 'null') + ')"><td><b>' + s[0] + '</b><span class="s">' + (s[1] || 'full history') + '</span></td>' + tds + '</tr>';
  });
  document.getElementById('slTab').innerHTML = head + '<tbody>' + rows + '</tbody>';
}
