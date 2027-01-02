import Anthropic from "@anthropic-ai/sdk";      // Name Report question reader (qcParseClaude)
import { accessFor, isDeskPage, isDeskUser as deskUser, isHomePath, isSoft404, isMarketingPath, robotsTagFor, normPath, rateLimit, ROBOTS_TAG, ROBOTS_INDEX, ASK_WINDOW_MS, ASK_LIMIT, SERIES_LIMIT, GATE_LIMIT, ASK_MAX_BODY } from "./desk_gate.js";
import { scoreStudy } from "./study_panel.js"; // regime table, holdout, BH — port of study_stats.py
// AlphaQuery Advisor — MULTI-TENANT access gate. Cloudflare Pages advanced-mode Worker.
// Research and Advisor pages stay public. A firm session only adds its branding.
// advisor_record.html is the exception: an operator tool, desk session only
// (desk_gate.js INTERNAL_PAGES). A rebuild cannot publish it back into the open.
// Live and model books (positions, fills, P&L, risk, deploy plans) require the desk
// session — the same check as /api/brief (master, or a username in DESK_USERS).
// The path list is web/desk_gate.js, so a nightly rebuild cannot republish those files
// just by rewriting the HTML. /__series requires any signed-in session. /api/ask stays
// public and is rate-limited. Unknown paths return 404. Product, client, and desk
// responses stay noindex. The public Advisors landing (/advisor) may be indexed.
//
// Each advisor firm ("client") gets its own username + password and its own branding.
// Credentials live in a D1 database (binding: CLIENTS_DB), table `clients`:
//   username(PK) TEXT, salt TEXT, hash TEXT, firm_name TEXT, logo TEXT, accent TEXT, brand_mode TEXT, active INTEGER
// Passwords are stored ONLY as PBKDF2-SHA256 hashes (100k iters) — never plaintext, never in git.
// Provision with provision_client.py (you type the password; it is hashed locally; only the hash reaches D1).
//
// Sessions are stateless: an HMAC-signed cookie (secret in env.SESSION_SECRET, an encrypted Pages var).
// env.ACCESS_CODE stays as a MASTER fallback (your own access) so nothing locks out during rollout.
// For LOCAL testing without KV, the worker also reads a CLIENTS_JSON env var (same record shape, keyed by username).

const COOKIE = "aqr_sess";
const MAXAGE = 604800;            // 7 days
const HOME = "/advisor_today.html";   // firms land on Today after login
const PBKDF2_ITERS = 100000;
const PBKDF2_LEN = 32;
// One-time browser setup key: lets /__admin?setup=<this> reach the "Manage firms" form
// WITHOUT the master code — used to bootstrap the first firm from a browser. Bearer token,
// not the gate password. DISABLED (empty) now that setup is done — re-set to a fresh value
// and redeploy only if you need the tokenless setup path again.
const SETUP_TOKEN = "";

// ---- encoding helpers -------------------------------------------------------
function bytesToHex(b){ return [...b].map(x => x.toString(16).padStart(2,"0")).join(""); }
function hexToBytes(h){ const o = new Uint8Array(h.length/2); for(let i=0;i<o.length;i++) o[i]=parseInt(h.substr(i*2,2),16); return o; }
function b64url(bytes){ let s=""; for(const b of bytes) s+=String.fromCharCode(b); return btoa(s).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,""); }
function b64urlToBytes(s){ s=s.replace(/-/g,"+").replace(/_/g,"/"); while(s.length%4)s+="="; const bin=atob(s); const o=new Uint8Array(bin.length); for(let i=0;i<bin.length;i++)o[i]=bin.charCodeAt(i); return o; }
function timingSafeEq(a,b){ if(typeof a!=="string"||typeof b!=="string"||a.length!==b.length) return false; let r=0; for(let i=0;i<a.length;i++) r|=a.charCodeAt(i)^b.charCodeAt(i); return r===0; }
function esc(s){ return String(s==null?"":s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }

// ---- crypto -----------------------------------------------------------------
async function pbkdf2Hex(password, saltHex){
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(password), {name:"PBKDF2"}, false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({name:"PBKDF2", salt:hexToBytes(saltHex), iterations:PBKDF2_ITERS, hash:"SHA-256"}, key, PBKDF2_LEN*8);
  return bytesToHex(new Uint8Array(bits));
}
async function hmac(secret, msg){
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret||""), {name:"HMAC", hash:"SHA-256"}, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(msg));
  return b64url(new Uint8Array(sig));
}
async function signSession(env, obj){
  const payload = b64url(new TextEncoder().encode(JSON.stringify(obj)));
  return payload + "." + await hmac(env.SESSION_SECRET, payload);
}
async function readSession(env, token){
  if(!token || token.indexOf(".") < 0) return null;
  const dot = token.lastIndexOf(".");
  const payload = token.slice(0, dot), sig = token.slice(dot+1);
  if(!timingSafeEq(sig, await hmac(env.SESSION_SECRET, payload))) return null;
  let obj; try { obj = JSON.parse(new TextDecoder().decode(b64urlToBytes(payload))); } catch(e){ return null; }
  if(!obj || !obj.exp || obj.exp < Math.floor(Date.now()/1000)) return null;
  return obj;
}

// ---- client store (D1, with CLIENTS_JSON fallback for local dev) ------------
async function getClient(env, username){
  const u = (username||"").toLowerCase();
  if(!u) return null;
  if(env.CLIENTS_DB && env.CLIENTS_DB.prepare){
    try {
      const row = await env.CLIENTS_DB
        .prepare("SELECT salt, hash, firm_name AS firmName, logo, accent, brand_mode AS brandMode, active FROM clients WHERE username = ?1")
        .bind(u).first();
      if(row) return { salt:row.salt, hash:row.hash, firmName:row.firmName, logo:row.logo, accent:row.accent, brandMode:row.brandMode, active: row.active !== 0 };
    } catch(e){}
  }
  if(env.CLIENTS_JSON){
    try { const map = JSON.parse(env.CLIENTS_JSON); if(map && map[u]) return map[u]; } catch(e){}
  }
  return null;
}

// All active firms (username + credential only) — used to match a login code to its firm.
async function getAllClients(env){
  const out = [];
  if(env.CLIENTS_DB && env.CLIENTS_DB.prepare){
    try {
      const rs = await env.CLIENTS_DB.prepare("SELECT username, salt, hash FROM clients WHERE active = 1").all();
      if(rs && rs.results) for(const r of rs.results) out.push({ username:r.username, salt:r.salt, hash:r.hash });
    } catch(e){}
  }
  if(!out.length && env.CLIENTS_JSON){
    try { const map = JSON.parse(env.CLIENTS_JSON); for(const u in map){ const r = map[u]; if(r && r.active !== false) out.push({ username:u, salt:r.salt, hash:r.hash }); } } catch(e){}
  }
  return out;
}

// ---- IDEA ENGINE (instant, in the worker) ------------------------------------------------------------------
// A line-for-line port of intake_run.py's truth test (Brad 2026-09-27: "can it display instantly?"). Same data (Yahoo
// adjusted daily history, max range), same events, episodes, base rate, exact two-sided binomial test and verdict rule.
// intake_run.py re-runs every worker-made brief each night and flags any disagreement (web/data/intake_parity.json).
const ENG = { MIN_EP: 10, EDGE_PTS: 5.0, P_MAX: 0.10 };

async function yHist(t){
  // explicit period1/period2 (as yfinance does): "range=max" silently returns QUARTERLY bars (MU: 169 bars for 42 years)
  const p2 = Math.floor(Date.now() / 1000);
  const r = await fetch("https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(t) + "?period1=-2208994789&period2=" + p2 + "&interval=1d&events=div%2Csplits",
    { headers:{ "User-Agent":"Mozilla/5.0" }, cf:{ cacheTtl:3600, cacheEverything:true } });
  if(!r.ok) throw new Error("no price history for " + t);
  const j = await r.json(); const res = j && j.chart && j.chart.result && j.chart.result[0];
  if(!res || !res.timestamp) throw new Error("no price history for " + t);
  const q = (res.indicators.quote && res.indicators.quote[0]) || {};
  const adj = res.indicators.adjclose && res.indicators.adjclose[0] && res.indicators.adjclose[0].adjclose;
  const d = [], c = [], o = [], h = [], l = [];
  for(let i = 0; i < res.timestamp.length; i++){
    const cl = q.close ? q.close[i] : null, ac = adj ? adj[i] : cl, op = q.open ? q.open[i] : null;
    const hi = q.high ? q.high[i] : null, lo = q.low ? q.low[i] : null;
    if(cl == null || ac == null || op == null || !(cl > 0)) continue;           // yfinance history() drops incomplete rows too
    // round to 6 decimals (intake_run.py applies the identical floor(x*1e6+0.5)/1e6). This removes tiny float noise only: Yahoo's
    // adjusted history also changes between requests (tested 2026-09-27: one borderline episode in ~50-800 can move), so the nightly
    // parity check requires the same VERDICT and episodes within one - verdicts matched in 20 of 20 comparisons.
    d.push(new Date(res.timestamp[i] * 1000).toISOString().slice(0, 10)); c.push(Math.round(ac * 1e6) / 1e6); o.push(Math.round(op * ac / cl * 1e6) / 1e6);
    h.push(hi == null ? NaN : Math.round(hi * ac / cl * 1e6) / 1e6); l.push(lo == null ? NaN : Math.round(lo * ac / cl * 1e6) / 1e6);   // condition engine: close-in-range
  }
  if(!c.length) throw new Error("no price history for " + t);
  return { d, c, o, h, l };
}
// ---- IBKR futures history (Query Machine v3) ----
let QM_ENV = null, QM_ORIGIN = "";                     // set per request in fetch(); the static IBKR export is read through ASSETS
async function qmIbkr(tk){
  if(!QM_ENV || !QM_ENV.ASSETS || !/=F$/.test(tk)) return null;
  try { const r = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/ibkr_hist/" + encodeURIComponent(tk) + ".json")); if(!r.ok) return null; const j = await r.json(); return j && j.d && j.d.length >= 60 ? j : null; }
  catch(e){ return null; }
}
// Sector Compass peer-relative RSI (web/data/peer_rsi/<T>.json, written nightly by sector_compass.py): Wilder RSI on the leave-one-out RS line
async function qmPeer(tk){
  if(!QM_ENV || !QM_ENV.ASSETS || tk.includes("/") || /=F$|^\^/.test(tk)) return null;
  try { const r = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/peer_rsi/" + encodeURIComponent(tk) + ".json")); if(!r.ok) return null; return await r.json(); }
  catch(e){ return null; }
}
// aligned to the price series' dates, with a CAUSAL percentile: each day ranks against the member's own peer-RSI history up to that day
// (min 504 sessions), so no signal uses the future. The Compass's own percentile is a fixed since-2021 window (shown beside it as today's read).
function qmPeerAligned(S, n){
  // two CAUSAL percentiles (each day ranks against the history up to that day): p21 = since 2021-01-01, the Compass's own window (min 252
  // sessions, so it matches the Compass today exactly), pf = the full history from 2008 (min 504 sessions).
  if(!S.peer) return null; S._peerA = S._peerA || {};
  if(S._peerA[n]) return S._peerA[n];
  const P = S.peer, col = P["r" + n], mv = new Map(), m21 = new Map(), mf = new Map();
  const rank = (arr, v) => { let lo = 0, hi = arr.length; while(lo < hi){ const mid = (lo + hi) >> 1; if(arr[mid] <= v) lo = mid + 1; else hi = mid; } arr.splice(lo, 0, v); return lo; };
  const hf = [], h21 = []; let last = {};
  for(let i = 0; i < P.d.length; i++){
    const v = col[i], kf = rank(hf, v); let p21 = null, pf = hf.length >= 504 ? Math.round(kf / hf.length * 1000) / 10 : null;
    if(P.d[i] >= "2021-01-01"){ const k = rank(h21, v); if(h21.length >= 252) p21 = Math.round(k / h21.length * 1000) / 10; }
    mv.set(P.d[i], v); m21.set(P.d[i], p21); mf.set(P.d[i], pf); last = { date: P.d[i], v, pct: p21, pct_full: pf };
  }
  const g = m => S.d.map(x => m.has(x) ? m.get(x) : null);
  const out = { v: g(mv), p21: g(m21), pf: g(mf), now: last };
  S._peerA[n] = out; return out;
}
// futures trade date (ET): the Globex session that opens at 18:00 ET belongs to the next day; it ends 17:00 ET on its trade date
const QM_ETF = new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hour12: false });
function qmTradeDate(ms){
  const p = Object.fromEntries(QM_ETF.formatToParts(new Date(ms)).map(x => [x.type, x.value]));
  const d = new Date(Date.UTC(+p.year, +p.month - 1, +p.day)); if(+p.hour % 24 >= 18) d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}
// COMPLETED full sessions from Yahoo hourly bars (high/low/open), with Yahoo's daily settle as the close where it has one
async function qmYSessions(tk, Y){
  try {
    const r = await fetch("https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(tk) + "?range=1mo&interval=60m",
      { headers:{ "User-Agent":"Mozilla/5.0" }, cf:{ cacheTtl:900, cacheEverything:true } });
    if(!r.ok) return [];
    const res = (await r.json()).chart.result[0], q = res.indicators.quote[0], now = qmTradeDate(Date.now()), m = new Map();
    res.timestamp.forEach((t, i) => {
      const c = q.close[i], h = q.high[i], l = q.low[i], o = q.open[i]; if(c == null || h == null || l == null || o == null) return;
      const d = qmTradeDate(t * 1000); if(d >= now) return;                      // the session still trading is left out
      const s = m.get(d); if(!s) m.set(d, { d, o, h, l, c }); else { s.h = Math.max(s.h, h); s.l = Math.min(s.l, l); s.c = c; }
    });
    const settle = new Map(); if(Y) Y.d.forEach((d, k) => settle.set(d, Y.c[k]));
    return [...m.values()].sort((a, b) => a.d < b.d ? -1 : 1).map(s => settle.has(s.d) ? Object.assign(s, { c: settle.get(s.d) }) : Object.assign(s, { est: true }));
  } catch(e){ return []; }
}
async function fSeries(tk){
  const I = await qmIbkr(tk); let Y = null; try { Y = await yHist(tk); } catch(e){ if(!I) throw e; }
  if(!I) return Object.assign(Y, { srcNote: "Yahoo daily bars (no IBKR export for " + tk + ")" });
  // an evening export carries a stub bar for the NEXT trade date (the Globex session that opened at 18:00 ET) - not a finished day, so it
  // is dropped; a bar for today itself stays (the engine treats today's bar as in progress during US hours)
  const etToday = (p => `${p.year}-${p.month}-${p.day}`)(Object.fromEntries(QM_ETF.formatToParts(new Date()).map(x => [x.type, x.value])));
  let nI = I.d.length; while(nI > 1 && I.d[nI - 1] > etToday) nI--;
  if(nI < I.d.length) for(const k of ["d", "o", "h", "l", "c", "v"]) if(I[k]) I[k] = I[k].slice(0, nI);
  const start = I.d[0], out = { d: [], c: [], o: [], h: [], l: [] };
  let yn = 0;
  if(Y){
    let k0 = Y.d.indexOf(start); if(k0 < 0){ k0 = Y.d.findIndex(x => x > start) - 1; }
    const scale = k0 >= 0 && Y.c[k0] > 0 ? I.c[0] / Y.c[k0] : 1;
    for(let k = 0; k < Y.d.length && Y.d[k] < start; k++){ out.d.push(Y.d[k]); out.c.push(Y.c[k] * scale); out.o.push(NaN); out.h.push(NaN); out.l.push(NaN); yn++; }
  }
  // STALE-EXPORT TOP-UP (Brad 2026-10-22: "ZB ... isnt updating the 10/22 results"): the export runs only while TWS is up, so when it lags,
  // its partial last bar and the missing sessions are rebuilt from Yahoo hourly bars and chained onto IBKR's level
  let keep = I.d.length, top = [];
  const done = d => !I.built || I.built >= d + " 17:00";                 // was that session over when the file was exported?
  if(I.built && qmTradeDate(Date.now()) > I.d[I.d.length - 1]){          // (a bar for the session still trading stays as exported)
    const S = await qmYSessions(tk, Y);
    while(keep > 1 && !done(I.d[keep - 1])) keep--;
    const a = S.findIndex(s => s.d === I.d[keep - 1]);
    if(a >= 0 && S[a].c > 0){ const k = I.c[keep - 1] / S[a].c; top = S.slice(a + 1).map(s => ({ d: s.d, o: s.o * k, h: s.h * k, l: s.l * k, c: s.c * k, est: s.est })); }
    else keep = I.d.length;
  }
  for(let i = 0; i < keep; i++){ out.d.push(I.d[i]); out.c.push(I.c[i]); out.o.push(I.o[i]); out.h.push(I.h[i]); out.l.push(I.l[i]); }
  for(const s of top){ out.d.push(s.d); out.c.push(s.c); out.o.push(s.o); out.h.push(s.h); out.l.push(s.l); }
  out.srcNote = `IBKR full-session bars from ${start} (${keep} sessions${I.built ? ", exported " + I.built : ""})` +
    (yn ? `; before that ${yn} Yahoo CLOSES scaled to IBKR's roll-adjusted level - intraday conditions (excursion, gap, close-in-range) can only match IBKR bars` : "") +
    (top.length ? `; the IBKR export is behind (TWS not connected), so the last ${top.length} session${top.length > 1 ? "s" : ""} (${top.map(s => s.d + (s.est ? "*" : "")).join(", ")}) are Yahoo full-session bars (hourly highs/lows, daily settle) chained to IBKR's level` +
      (top.some(s => s.est) ? " - * = no settle yet, close is the last hourly print" : "") : "");
  out.ibkrFrom = start;
  return out;
}
// ---- CALENDAR SPREADS (Brad 2026-10-21: "provide spread trading data (calendar spreads) to our Query portal ... such as CLZ2026-H2027") ----
// web/data/ibkr_spd/<KEY>.json (spread_export.py, nightly, IBKR spread-combo TRADES bars). KEY = CLZ26-H27 = Dec26 minus Mar27 (buy near / sell far).
// Spreads cross zero, so every return is a POINT change in the spread's own unit (the file's unit: $/bbl, ¢/bu ...). Closes only: IBKR combo
// highs / lows / opens are thin-market prints, so gap / range / excursion conditions and open entries are refused for spreads.
const QM_MC = "FGHJKMNQUVXZ", QM_MON = ["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"];
const QM_SPD_ROOTS = new Set(["CL","HO","RB","NG","ZC","ZW","KE","ZS","ZL","ZM","GC","SI","HG","LE","HE"]);
const QM_SPD_NAMES = [[/heating oil|\bulsd\b/, "HO"], [/\brbob\b|gasoline/, "RB"], [/natural gas|\bnat ?gas\b/, "NG"], [/\b(crude|wti)\b/, "CL"], [/kc wheat|kansas/, "KE"],
  [/\bwheat\b/, "ZW"], [/\bcorn\b/, "ZC"], [/soy(?:bean)? ?oil/, "ZL"], [/soy(?:bean)? ?meal|\bmeal\b/, "ZM"], [/soybeans?|\bbeans\b/, "ZS"], [/\bgold\b/, "GC"],
  [/\bsilver\b/, "SI"], [/\bcopper\b/, "HG"], [/live cattle|\bcattle\b/, "LE"], [/lean hogs?|\bhogs?\b/, "HE"]];
const qmYY = y => y.length === 1 ? "2" + y : y.length === 4 ? y.slice(2) : y;
// a canonical spread key from a ticker-like string: CLZ26-H27, CLZ6-H7, CLZ2026-H2027, CLZ26/CLH27, CLZ2026-CLH2027
function qmSpreadKey(t){
  const m = /^([A-Z]{2})([FGHJKMNQUVXZ])(\d{1,4})\s*[-\/]\s*(?:([A-Z]{2}))?([FGHJKMNQUVXZ])(\d{1,4})$/.exec(String(t || "").trim().toUpperCase());
  if(!m || !QM_SPD_ROOTS.has(m[1]) || (m[4] && m[4] !== m[1]) || ![1, 2, 4].includes(m[3].length) || ![1, 2, 4].includes(m[6].length)) return null;
  return m[1] + m[2] + qmYY(m[3]) + "-" + m[5] + qmYY(m[6]);
}
// find a calendar spread anywhere in a question: the ticker forms above, or "crude Dec26/Mar27", "CL Dec 2026 - Mar 2027 spread"
function qmFindSpread(q){
  const s = String(q || ""), lo = s.toLowerCase();
  const a = s.match(/\b([A-Z]{2}[FGHJKMNQUVXZ]\d{1,4}\s*[-\/]\s*(?:[A-Z]{2})?[FGHJKMNQUVXZ]\d{1,4})\b/);
  if(a){ const k = qmSpreadKey(a[1]); if(k) return { key:k, raw:a[1] }; }
  const b = s.match(/\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*'?(\d{2}|\d{4})\s*[-\/]\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*'?(\d{2}|\d{4})\b/i);
  if(b){
    let root = (s.match(/\b(CL|HO|RB|NG|ZC|ZW|KE|ZS|ZL|ZM|GC|SI|HG|LE|HE)\b/) || [])[1];
    if(!root) for(const [re, r] of QM_SPD_NAMES) if(re.test(lo)){ root = r; break; }
    if(root){ const mc = x => QM_MC[QM_MON.indexOf(x.toLowerCase().slice(0, 3))];
      return { key: root + mc(b[1]) + qmYY(b[2]) + "-" + mc(b[3]) + qmYY(b[4]), raw:b[0] }; }
  }
  return null;
}
async function qmSpread(key){
  let r = null;
  try { r = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/ibkr_spd/" + encodeURIComponent(key) + ".json")); } catch(e){}
  if(!r || !r.ok){
    let have = [];
    try { const x = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/ibkr_spd/_index.json")); if(x.ok) have = ((await x.json()).spreads || []).filter(z => z.root === key.slice(0, 2)).map(z => z.t); } catch(e){}
    throw new Error(`No history on file for the ${key} calendar spread.` + (have.length ? ` On file for ${key.slice(0, 2)}: ${have.slice(0, 24).join(", ")}${have.length > 24 ? " ..." : ""}.` : "") +
      " Add it to spread_watch.txt (built nightly from IBKR) or run spread_export.py " + key + ".");
  }
  const j = await r.json();
  // an evening export carries a stub bar for the NEXT trade date (Globex reopened at 18:00 ET) - not a finished session (as in fSeries)
  const etToday = (p => `${p.year}-${p.month}-${p.day}`)(Object.fromEntries(QM_ETF.formatToParts(new Date()).map(x => [x.type, x.value])));
  let nJ = j.d.length; while(nJ > 1 && j.d[nJ - 1] > etToday) nJ--;
  if(nJ < j.d.length){ j.d = j.d.slice(0, nJ); j.c = j.c.slice(0, nJ); j.last = j.d[nJ - 1]; }
  if(j.active_from){ const k0 = j.d.findIndex(x => x >= j.active_from); if(k0 > 0){ j.dropped = k0; j.d = j.d.slice(k0); j.c = j.c.slice(k0); } }
  if(!j.d || j.d.length < 60) throw new Error(`${key}: only ${j.d ? j.d.length : 0} sessions of ACTIVE spread history (the far leg barely traded before ${j.active_from || "then"}).`);
  return { d:j.d, c:j.c, o:null, h:null, l:null, pts:true, unit:j.unit, usd_per_unit:j.usd_per_unit,
           spd:{ key:j.t, label:j.label, root:j.root, near:j.near, far:j.far, last_trade:j.last_trade, what:j.what, built:j.built },
           srcNote:`${j.src} - ${j.d.length} active sessions ${j.d[0]} to ${j.last} (exported ${j.built}). Values in ${j.unit}; 1 ${j.unit} = $${(+j.usd_per_unit).toLocaleString()} per spread.` +
             (j.dropped ? ` ${j.dropped} earlier sessions dropped: the spread barely traded then (unchanged on most days), which would dilute every statistic.` : "") +
             (j.zero_share != null ? ` Unchanged closes in the active window: ${j.zero_share}% of sessions.` : "") };
}
async function ySeries(tk){
  { const sk = qmSpreadKey(tk); if(sk) return qmSpread(sk); }
  if(/=F$/.test(tk)) return fSeries(tk);
  if(tk.includes("/")){
    const [a, b] = tk.split("/", 2); const A = await yHist(a), B = await yHist(b);
    const m = new Map(); B.d.forEach((x, i) => m.set(x, B.c[i]));
    const d = [], c = [];
    A.d.forEach((x, i) => { const bv = m.get(x); if(bv) { d.push(x); c.push(A.c[i] / bv); } });
    return { d, c, o: null, h: null, l: null };
  }
  return yHist(tk);
}
const dayDiff = (a, b) => (Date.parse(b) - Date.parse(a)) / 86400000;
function checkData(S, tk){
  if(S.c.length < 750) throw new Error(`${tk}: only ${S.c.length} sessions of history (need at least 750, about 3 years)`);
  const cut = Date.parse(S.d[S.d.length - 1]) - 3 * 365 * 86400000; let last = null;
  for(let i = 1; i < S.d.length; i++){ const g = dayDiff(S.d[i - 1], S.d[i]); if(g > 7) last = [i, g]; }
  if(last && Date.parse(S.d[last[0]]) > cut) throw new Error(`${tk}: the price history has a ${Math.round(last[1])}-day hole near ${S.d[last[0]]}; not reliable enough to test`);
}
function kth(a, k){                                   // quickselect on a Float64Array copy (O(n))
  let lo = 0, hi = a.length - 1;
  while(lo < hi){
    const p = a[(lo + hi) >> 1]; let i = lo, j = hi;
    while(i <= j){ while(a[i] < p) i++; while(a[j] > p) j--; if(i <= j){ const t = a[i]; a[i] = a[j]; a[j] = t; i++; j--; } }
    if(k <= j) hi = j; else if(k >= i) lo = i; else return a[k];
  }
  return a[k];
}
function median(arr){ const n = arr.length; if(!n) return NaN; const a = Float64Array.from(arr);
  return n % 2 ? kth(a, (n - 1) >> 1) : (kth(a, n / 2 - 1) + kth(Float64Array.from(arr), n / 2)) / 2; }
function pctile(arr, q){ const n = arr.length; if(!n) return NaN; const a = Float64Array.from(arr).sort(); const r = (n - 1) * q / 100, f = Math.floor(r);
  return f + 1 < n ? a[f] + (a[f + 1] - a[f]) * (r - f) : a[f]; }         // numpy's default (linear)
function lgam(x){ const g = [676.5203681218851, -1259.1392167224028, 771.32342877765313, -176.61503916999185, 12.507343278686905, -0.13857109526572012, 9.9843695780195716e-6, 1.5056327351493116e-7];
  if(x < 0.5) return Math.log(Math.PI / Math.sin(Math.PI * x)) - lgam(1 - x); x -= 1; let a = 0.99999999999980993; const t = x + 7.5;
  for(let i = 0; i < 8; i++) a += g[i] / (x + i + 1); return 0.5 * Math.log(2 * Math.PI) + (x + 0.5) * Math.log(t) - t + Math.log(a); }
function binomP(k, n, p){                             // scipy.stats.binomtest two-sided ("minlike"), same 1e-7 tolerance
  if(!n) return 1; if(p <= 0 || p >= 1) return 1;
  const lpmf = j => lgam(n + 1) - lgam(j + 1) - lgam(n - j + 1) + j * Math.log(p) + (n - j) * Math.log(1 - p);
  const d = lpmf(k); let s = 0;
  for(let j = 0; j <= n; j++){ const l = lpmf(j); if(l <= d + Math.log(1 + 1e-7)) s += Math.exp(l); }
  return Math.min(1, s);
}
function engEvents(kind, P, S){
  const c = S.c, o = S.o, n = c.length, e = new Array(n).fill(false);
  if(kind === "ma_cross"){
    const N = P.ma, m = new Array(n).fill(NaN); let sum = 0;
    for(let i = 0; i < n; i++){ sum += c[i]; if(i >= N) sum -= c[i - N]; if(i >= N - 1) m[i] = sum / N; }
    for(let i = 1; i < n; i++){
      if(isNaN(m[i]) || isNaN(m[i - 1])) continue;
      const ab = c[i] > m[i], pab = c[i - 1] > m[i - 1];
      e[i] = P.side === "above" ? (ab && !pab) : (!ab && pab);
    }
  } else if(kind === "move"){
    const D = P.days, x = P.pct / 100;
    for(let i = D; i < n; i++){ const r = c[i] / c[i - D] - 1; e[i] = x < 0 ? r <= x : r >= x; }
  } else if(kind === "gap"){
    const x = P.pct / 100;
    for(let i = 1; i < n; i++){ const g = o[i] / c[i - 1] - 1; e[i] = x < 0 ? g <= x : g >= x; }
  } else throw new Error("unsupported test");
  const mo = P.month ? String(P.month).padStart(2, "0") : null;          // optional calendar filter: only events in that month
  const ep = []; let last = -1e9;
  for(let i = 0; i < n; i++) if(e[i] && (!mo || S.d[i].slice(5, 7) === mo) && i - last > P.h){ ep.push(i); last = i; }
  return ep;
}
// CALENDAR WINDOW (Brad 2026-09-27): the last N trading days of a month and/or the first M of the next, one episode per
// (year, month). P.month: 1-12, 13 = every quarter-end, 0 = every month. Base = every same-length window in the history.
// A window whose month (or next month) is not finished is "upcoming", never counted. intake_run.py mirrors this exactly.
function calRun(S, P){
  const c = S.c, n = c.length, N = P.last || 0, M = P.first || 0, L = N + M;
  const mset = P.month === 13 ? [3, 6, 9, 12] : (P.month ? [P.month] : [1,2,3,4,5,6,7,8,9,10,11,12]);
  const by = new Map(); S.d.forEach((d, i) => { const k = d.slice(0, 7); if(!by.has(k)) by.set(k, []); by.get(k).push(i); });
  const keys = [...by.keys()], nextKey = k => { let y = +k.slice(0, 4), m = +k.slice(5, 7) + 1; if(m > 12){ m = 1; y++; } return `${y}-${String(m).padStart(2, "0")}`; };
  const rows = [], upcoming = [];
  keys.forEach(k => {
    if(!mset.includes(+k.slice(5, 7))) return;
    const a = by.get(k), nx = by.get(nextKey(k));
    if(a.length < Math.max(N, 1)) return;                     // a thin month (sparse early data) cannot host the window
    const s = N > 0 ? a[a.length - N] - 1 : a[a.length - 1], me = a[a.length - 1];
    if(s < 0) return;
    if(!nx || nx.length < Math.max(M, 1)){ if(keys.indexOf(k) >= keys.length - 2) upcoming.push(k); return; }   // month or next month not finished
    const e = M > 0 ? nx[M - 1] : me;
    rows.push({ k, s, e, all:(c[e] / c[s] - 1) * 100, lastN: N > 0 ? (c[me] / c[s] - 1) * 100 : null, firstM: M > 0 ? (c[e] / c[me] - 1) * 100 : null });
  });
  return { rows, upcoming, L };
}
async function engRun(kind, tk, P){
  const S = await ySeries(tk);
  if(kind === "calendar"){
    checkData(S, tk);
    const { rows, upcoming, L } = calRun(S, P), c = S.c, n = c.length;
    const fr = rows.map(r => r.all), base = []; for(let i = 0; i + L < n; i++) base.push((c[i + L] / c[i] - 1) * 100);
    const N = fr.length, up = N ? fr.filter(v => v > 0).length / N * 100 : NaN, bup = base.filter(v => v > 0).length / base.length * 100;
    const p = N ? binomP(fr.filter(v => v > 0).length, N, bup / 100) : 1, diff = up - bup;
    const verdict = N < ENG.MIN_EP ? "Too few episodes" : (Math.abs(diff) < ENG.EDGE_PTS || p >= ENG.P_MAX) ? "No edge versus normal" : diff > 0 ? "Upside edge" : "Downside edge";
    const cutY = +S.d[n - 1].slice(0, 4) - 10;
    const grp = a => [a.length, a.length ? a.filter(v => v > 0).length / a.length * 100 : NaN, median(a)];
    const mean = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : NaN;
    const path = rows.map(r => { const o = []; for(let j = 0; j <= L; j++) o.push((c[r.s + j] / c[r.s] - 1) * 100); return o; });
    const bpath = []; for(let j = 0; j <= L; j++){ const v = []; for(let i = 0; i + j < n; i++) v.push((c[i + j] / c[i] - 1) * 100); bpath.push(median(v)); }
    return { n: N, up, bup, p, diff, verdict, med: median(fr), bmed: median(base), mean: mean(fr), bmean: mean(base),
             rec: grp(rows.filter(r => +r.k.slice(0, 4) > cutY).map(r => r.all)), old: grp(rows.filter(r => +r.k.slice(0, 4) <= cutY).map(r => r.all)),
             path, bpath, cal: rows.map(r => [r.k, r.lastN, r.firstM, r.all]), last: [], live: upcoming,
             start: S.d[0], end: S.d[n - 1], sessions: n, recLabel: "Last 10 years" };
  }
  if(kind === "gap" && !S.o) throw new Error("a gap test needs a single symbol with an open price");
  checkData(S, tk);
  const c = S.c, n = c.length, h = P.h, all = engEvents(kind, P, S);
  const ep = all.filter(i => i + h < n), live = all.filter(i => i + h >= n).slice(-3);
  const fr = ep.map(i => (c[i + h] / c[i] - 1) * 100);
  // base = the same horizon on every day - or, with a month filter, every day IN THAT MONTH (September's own weakness is not the idea's)
  const mo = P.month ? String(P.month).padStart(2, "0") : null, inMo = i => !mo || S.d[i].slice(5, 7) === mo;
  const base = []; for(let i = 0; i + h < n; i++) if(inMo(i)) base.push((c[i + h] / c[i] - 1) * 100);
  const N = fr.length, up = N ? fr.filter(v => v > 0).length / N * 100 : NaN, bup = base.filter(v => v > 0).length / base.length * 100;
  const p = N ? binomP(fr.filter(v => v > 0).length, N, bup / 100) : 1, diff = up - bup;
  const verdict = N < ENG.MIN_EP ? "Too few episodes" : (Math.abs(diff) < ENG.EDGE_PTS || p >= ENG.P_MAX) ? "No edge versus normal" : diff > 0 ? "Upside edge" : "Downside edge";
  const cut = Date.parse(S.d[n - 1]) - 3 * 365 * 86400000;
  const rec = ep.filter(i => Date.parse(S.d[i]) >= cut).map(i => (c[i + h] / c[i] - 1) * 100), old = ep.filter(i => Date.parse(S.d[i]) < cut).map(i => (c[i + h] / c[i] - 1) * 100);
  const grp = a => [a.length, a.length ? a.filter(v => v > 0).length / a.length * 100 : NaN, median(a)];
  const path = ep.map(i => { const r = []; for(let j = 0; j <= h; j++) r.push((c[i + j] / c[i] - 1) * 100); return r; });
  const bpath = []; for(let j = 0; j <= h; j++){ const v = []; for(let i = 0; i + j < n; i++) if(inMo(i)) v.push((c[i + j] / c[i] - 1) * 100); bpath.push(median(v)); }
  return { n: N, up, bup, p, diff, verdict, med: median(fr), bmed: median(base), rec: grp(rec), old: grp(old), path, bpath,
           last: ep.slice(-10).map(i => [S.d[i], (c[i + h] / c[i] - 1) * 100]), live: live.map(i => S.d[i]),
           start: S.d[0], end: S.d[n - 1], sessions: n };
}
const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];
function calWhen(P){
  const N = P.last || 0, M = P.first || 0;
  const mo = P.month === 13 ? null : (P.month ? MONTHS[P.month - 1] : null), nx = P.month && P.month !== 13 ? MONTHS[P.month % 12] : null;
  const scope = P.month === 13 ? ["each quarter", "the next quarter"] : (mo ? [mo, nx] : ["each month", "the next month"]);
  const parts = [];
  if(N) parts.push(`the last ${N} trading day${N > 1 ? "s" : ""} of ${scope[0]}`);
  if(M) parts.push(N ? `the first ${M} of ${scope[1]}` : `the first ${M} trading day${M > 1 ? "s" : ""} of ${scope[1]}`);
  return parts.join(" and ");
}
function engDescribe(kind, tk, P){
  if(kind === "calendar") return `How does ${tk} do over ${calWhen(P)}?`;
  const inm = P.month ? ` in ${MONTHS[P.month - 1]}` : "";
  if(kind === "ma_cross") return `What happens to ${tk} over the next ${P.h} sessions after it closes ${P.side} its ${P.ma}-day moving average${inm}?`;
  if(kind === "move") return `What happens to ${tk} over the next ${P.h} sessions after it ${P.pct < 0 ? "falls" : "rises"} ${Math.abs(P.pct)}% or more in ${P.days} sessions${inm}?`;
  return `What happens to ${tk} over the next ${P.h} sessions after it opens ${P.pct < 0 ? "down" : "up"} ${Math.abs(P.pct)}% or more from the prior close${inm}?`;
}
function engSvg(R, h){
  if(!R.n) return "";
  const w = 640, ht = 240, L = 46, Rr = 12, T = 10, B = 26;
  const col = j => R.path.map(r => r[j]);
  const med = [], lo = [], hi = []; for(let j = 0; j <= h; j++){ const v = col(j); med.push(median(v)); lo.push(pctile(v, 25)); hi.push(pctile(v, 75)); }
  let ymin = Math.min(...lo, ...R.bpath, 0), ymax = Math.max(...hi, ...R.bpath, 0); const pad = (ymax - ymin) * 0.1 || 1; ymin -= pad; ymax += pad;
  const X = j => L + (w - L - Rr) * j / Math.max(h, 1), Y = v => T + (ht - T - B) * (ymax - v) / (ymax - ymin);
  const pts = a => a.map((v, j) => `${X(j).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  const band = hi.map((v, j) => `${X(j).toFixed(1)},${Y(v).toFixed(1)}`).join(" ") + " " + lo.map((v, j) => [j, v]).reverse().map(([j, v]) => `${X(j).toFixed(1)},${Y(v).toFixed(1)}`).join(" ");
  let g = ""; for(let k = 0; k < 5; k++){ const t = ymin + (ymax - ymin) * k / 4; g += `<line x1="${L}" x2="${w - Rr}" y1="${Y(t).toFixed(1)}" y2="${Y(t).toFixed(1)}" class="grid"/><text x="${L - 6}" y="${(Y(t) + 4).toFixed(1)}" class="ax" text-anchor="end">${t >= 0 ? "+" : ""}${t.toFixed(1)}%</text>`; }
  const xt = [...new Set([0, Math.floor(h / 2), h])].map(j => `<text x="${X(j).toFixed(1)}" y="${ht - 8}" class="ax" text-anchor="middle">${j}</text>`).join("");
  return `<svg viewBox="0 0 ${w} ${ht}" class="chart" role="img" aria-label="Median path after the event versus a normal day">${g}<line x1="${L}" x2="${w - Rr}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" class="zero"/><polygon points="${band}" class="band"/><polyline points="${pts(R.bpath)}" class="base"/><polyline points="${pts(med)}" class="med"/>${xt}</svg>`;
}
function engBrief(req, R){
  const P = JSON.parse(req.params || "{}"), cal = req.kind === "calendar", h = cal ? (P.last || 0) + (P.first || 0) : P.h, tk = req.ticker, q = engDescribe(req.kind, tk, P);
  const col = { "Upside edge":"#1B7A43", "Downside edge":"#B22222", "No edge versus normal":"#6A5F4A", "Too few episodes":"#B5730B" }[R.verdict];
  const nan = v => v == null || Number.isNaN(v);
  const f = v => nan(v) ? "n/a" : `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`, pct = v => nan(v) ? "n/a" : `${Math.round(v)}%`;
  let read;
  if(cal){
    const avg = `Its average was ${f(R.mean)} against ${f(R.bmean)} for a normal ${h}-session window, and its median ${f(R.med)} against ${f(R.bmed)}.`;
    if(R.verdict === "Too few episodes") read = `There are only ${R.n} of these windows in the history. That is too few to tell a pattern from chance. ${avg}`;
    else if(R.verdict === "No edge versus normal") read = `${tk} rose in ${pct(R.up)} of these windows, against ${pct(R.bup)} of normal ${h}-session windows. The difference is too small or too uncertain to count as an edge. ${avg}`;
    else read = `${tk} rose in ${pct(R.up)} of these windows, against ${pct(R.bup)} of normal ${h}-session windows: ${Math.abs(R.diff).toFixed(0)} points ${R.diff > 0 ? "better" : "worse"} across ${R.n} years (p = ${R.p.toFixed(3)}). ${avg}`;
  }
  else if(R.verdict === "Too few episodes") read = `There are only ${R.n} independent episodes in ${R.sessions.toLocaleString("en-US")} sessions of history. That is too few to tell a pattern from chance, so we draw no conclusion.`;
  else if(R.verdict === "No edge versus normal") read = `After this event ${tk} was up ${pct(R.up)} of the time over ${h} sessions, against ${pct(R.bup)} on a normal day. The difference is too small or too uncertain to count as an edge.`;
  else read = `After this event ${tk} was up ${pct(R.up)} of the time over ${h} sessions, against ${pct(R.bup)} on a normal day: ${Math.abs(R.diff).toFixed(0)} points ${R.diff > 0 ? "better" : "worse"} across ${R.n} independent episodes (p = ${R.p.toFixed(3)}).`;
  const rows = R.last.slice().reverse().map(([d, v]) => `<tr><td>${d}</td><td class='r ${v > 0 ? "pos" : "neg"}'>${v >= 0 ? "+" : ""}${v.toFixed(1)}%</td></tr>`).join("");
  const live = R.live.length ? (cal ? `<p class='note'>Not finished yet, so not counted: ${R.live.join(", ")}.</p>` : `<p class='note'>Triggered recently, outcome still open: ${R.live.join(", ")}.</p>`) : "";
  const sg = v => v == null ? "" : `<span class='${v > 0 ? "pos" : "neg"}'>${v >= 0 ? "+" : ""}${v.toFixed(1)}%</span>`;
  const calTable = cal ? `<h2>Every window, newest first</h2><div style="overflow-x:auto"><table><tr><th>Month</th>${P.last ? `<th class="r">Last ${P.last} of the month</th>` : ""}${P.first ? `<th class="r">First ${P.first} of the next</th>` : ""}<th class="r">Whole window</th></tr>`
    + R.cal.slice().reverse().map(([k, a, b, t]) => `<tr><td>${k}</td>${P.last ? `<td class="r">${sg(a)}</td>` : ""}${P.first ? `<td class="r">${sg(b)}</td>` : ""}<td class="r"><b>${sg(t)}</b></td></tr>`).join("") + `</table></div>` : "";
  const note = (req.question || "").trim() ? `<p class='note'>Your note: ${esc(req.question)}</p>` : "";
  const today = new Date().toLocaleDateString("en-US", { month:"short", day:"2-digit", year:"numeric" });
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Idea brief - ${esc(tk)}</title>
<style>
:root{--accent:#B8935A;--ink:#1F2A37;--muted:#6A5F4A;--rule:#E6DDCB;--ground:#FBF9F4}
body{margin:0;background:var(--ground);color:var(--ink);font:16px/1.55 -apple-system,"Segoe UI",system-ui,sans-serif}
.wrap{max-width:760px;margin:0 auto;padding-inline:18px;padding-block:26px 40px}
.eyebrow{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}
h1{font-size:24px;line-height:1.25;margin:6px 0 14px}
.verdict{border-left:5px solid ${col};background:#fff;border:1px solid var(--rule);border-left-width:5px;padding:14px 16px;margin:14px 0}
.verdict b{color:${col};font-size:18px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:1px;background:var(--rule);border:1px solid var(--rule);margin:14px 0}
.st{background:#fff;padding:10px 12px} .st .v{font-size:20px;font-weight:800;font-variant-numeric:tabular-nums} .st .l{font-size:12px;color:var(--muted)}
h2{font-size:17px;margin:22px 0 8px}
table{border-collapse:collapse;width:100%;background:#fff;border:1px solid var(--rule);font-size:14px}
td,th{padding:6px 10px;border-bottom:1px solid var(--rule);text-align:left} .r{text-align:right;font-variant-numeric:tabular-nums}
.pos{color:#1B7A43} .neg{color:#B22222} .note{font-size:13px;color:var(--muted)}
.chart{width:100%;height:auto;background:#fff;border:1px solid var(--rule)} .grid{stroke:#EEE6D6} .zero{stroke:#B8AE98}
.ax{font-size:11px;fill:var(--muted)} .band{fill:var(--accent);opacity:.18} .med{fill:none;stroke:var(--accent);stroke-width:2.5} .base{fill:none;stroke:#8A7C63;stroke-width:1.5;stroke-dasharray:5 4}
.foot{margin-top:26px;border-top:1px solid var(--rule);padding-top:10px;font-size:12px;color:var(--muted)}
</style></head><body><div class="wrap">
<div class="eyebrow">Idea brief · AlphaQuery research engine</div>
<h1>${esc(q)}</h1>
${note}
<div class="verdict"><b>${R.verdict}</b><p style="margin:6px 0 0">${esc(read)}</p></div>
<div class="stats">
 <div class="st"><div class="v">${R.n}</div><div class="l">${cal ? "windows" : "independent episodes"} since ${R.start.slice(0, 4)}</div></div>
 <div class="st"><div class="v">${pct(R.up)}</div><div class="l">${cal ? "of windows up" : "up after " + h + " sessions"}</div></div>
 <div class="st"><div class="v">${pct(R.bup)}</div><div class="l">up on a normal day${P.month ? " in " + MONTHS[P.month - 1] : ""} (base)</div></div>
 <div class="st"><div class="v">${f(R.med)}</div><div class="l">median ${cal ? "window return" : "return after the event"}</div></div>
 <div class="st"><div class="v">${f(R.bmed)}</div><div class="l">median on a normal day</div></div>
 <div class="st"><div class="v">${R.n ? R.p.toFixed(3) : "n/a"}</div><div class="l">p-value vs the base (chance)</div></div>
</div>
<h2>The path after the event</h2>
<p class="note">Solid line: the median path of the ${R.n} ${cal ? "windows" : "episodes"}, with the middle half shaded. Dashed line: a normal day. Horizontal axis: sessions ${cal ? "into the window" : "after the event"}.</p>
${engSvg(R, h)}
<h2>Is it stable?</h2>
<table><tr><th>Period</th><th class="r">Episodes</th><th class="r">Up</th><th class="r">Median</th></tr>
<tr><td>${R.recLabel || "Last 3 years"}</td><td class="r">${R.rec[0]}</td><td class="r">${pct(R.rec[1])}</td><td class="r">${f(R.rec[2])}</td></tr>
<tr><td>Earlier history</td><td class="r">${R.old[0]}</td><td class="r">${pct(R.old[1])}</td><td class="r">${f(R.old[2])}</td></tr></table>
${cal ? calTable : `<h2>The most recent episodes</h2>
<table><tr><th>Event date</th><th class="r">Return over ${h} sessions</th></tr>${rows || "<tr><td colspan=2>None</td></tr>"}</table>`}
${live}
<h2>How we tested it</h2>
<p class="note">${cal ? `Daily adjusted closes from ${R.start} to ${R.end}. Each window runs from the close before its first session to the close of its last, one per ${P.month === 13 ? "quarter" : "year"}${P.month ? "" : " and month"}; a window not yet finished is not counted. The base is every ${h}-session window in the history. Adjusted prices are revised by the data vendor from time to time.` : ""} ${cal ? "" : `Daily adjusted closes from ${R.start} to ${R.end} (${R.sessions.toLocaleString("en-US")} sessions).`} ${cal ? "<!--" : ""}An episode counts only after the previous one's ${h}-session
window has passed, so overlapping days are not counted twice. The base is the same ${h}-session return on every day in the history${P.month ? " that falls in " + MONTHS[P.month - 1] + ", so the month's own seasonality is not credited to the idea" : ""}. Adjusted prices are
revised by the data vendor from time to time, so a borderline episode can occasionally move by one.${cal ? "-->" : ""} We call an edge only
with at least ${ENG.MIN_EP} episodes, a gap of ${ENG.EDGE_PTS} points or more from the base, and a p-value under ${ENG.P_MAX}. Most ideas do not pass, and we say so.</p>
<div class="foot">Prepared ${today} by the AlphaQuery research engine. Research for financial professionals. Educational content, not investment
advice or a recommendation to buy or sell any security. Historical results do not guarantee future results. Price data: Yahoo Finance (adjusted).</div>
</div></body></html>`;
}

// ---- QUERY LAB (Brad 2026-10-09): ask an MA-stretch question in plain English -----------------------------
// "What happens when KBWB/SPY is -5% or more below its 200-day MA, 2023 thru today?" -> qlParse reads it into a spec
// (ticker or A/B ratio, MA, threshold, side, window, horizons), shown back to the user as editable fields, and qlRun
// answers from the same Yahoo adjusted history as the idea engine. The MA always warms up on the FULL history, so a
// window that starts in 2023 still has a 200-day MA on its first day. Events are counted as EPISODES (runs of signal
// days, merged when they sit within `gap` sessions of each other), never as days, per "we do NOT manufacture an edge".
// Research only: master (Query Lab). Advisor firms use Idea Lab (the Query Machine, /api/ask). Nothing is stored and nothing here touches the desk.
const QL = { HORIZONS: [5, 10, 21, 42, 63], GAP: 10, THIN: 10 };
const QL_STOP = new Set(["MA","SMA","DMA","EMA","DAY","DAYS","THE","AND","OR","ITS","IS","WHAT","WHEN","FROM","THRU","TO","SHOW",
  "ONLY","TODAY","ABOVE","BELOW","SPREAD","RATIO","VS","FWD","US","A","I","OF","ON","IN","AT","MOVING","AVERAGE","RETURNS",
  "RETURN","FORWARD","HAPPENS","OVER","UNDER","GREATER","LESS","THAN","MORE","SINCE","THROUGH","BETWEEN","IF","IT","ETF","NOW"]);

function qlParse(q){
  const raw = String(q || "").slice(0, 400);
  const s = raw.replace(/[\u2212\u2013\u2014]/g, "-");
  const spec = { horizons: QL.HORIZONS.slice(), gap: QL.GAP, notes: [] };
  const TK = "(\\^?[A-Za-z][A-Za-z0-9.=]{0,9}(?:-[A-Za-z0-9]{1,4})?)";
  const pair = s.match(new RegExp("\\b" + TK + "\\s*(?:/|\\bvs\\.?|\\bversus\\b)\\s*" + TK, "i"));
  const caret = s.match(/\^[A-Za-z]{2,6}\b/);           // an explicit index symbol wins: "S&P 500 (^GSPC)" read as S (2026-11-02)
  if(pair) spec.ticker = (pair[1] + "/" + pair[2]).toUpperCase();
  else if(caret) spec.ticker = caret[0].toUpperCase();
  else {
    const sp = /s&p/i.test(s);                            // the S and P of "S&P" are never tickers (the name map turns "S&P 500" into ^GSPC)
    const toks = (s.match(/\^?\b[A-Z][A-Z0-9.=]{0,9}(?:-[A-Z0-9]{1,4})?\b/g) || []).filter(x => !(sp && (x === "S" || x === "P")));
    const t = toks.find(x => !QL_STOP.has(x.replace(/^\^/, "")));
    if(t) spec.ticker = t;
  }
  const ma = s.match(/(\d{1,3})\s*-?\s*(?:day|d|session)s?\b[^.%\d]{0,25}?\b(?:ma|sma|dma|ema|moving average|average)\b/i)
          || s.match(/(\d{1,3})\s*-?\s*(?:dma|sma|ma)\b/i)
          || s.match(/(\d{1,3})\s*-?\s*(?:day|d|session)s?\b(?!\s+(?:forward|fwd|later|out|ahead|after))/i);
  if(ma) spec.ma = Number(ma[1]); else { spec.ma = 200; spec.notes.push("No MA length given, so I used the 200-day."); }
  const pm = s.match(/([+-]?\s?\d+(?:\.\d+)?)\s*%/);
  const words = s.toLowerCase().replace(/\bor (greater|more|worse|lower|higher|less|further|beyond)\b|\bat least\b/g, " ");
  let side = null;
  if(/\b(below|under|beneath|less than|lower than|discount|oversold)\b/.test(words)) side = "below";
  else if(/\b(above|over|greater than|higher than|premium|extended|overbought)\b/.test(words)) side = "above";
  if(pm){
    const v = Number(pm[1].replace(/\s/g, ""));
    const signed = /[+-]/.test(pm[1]);
    if(signed) side = v < 0 ? "below" : "above";
    if(!side){ side = "below"; spec.notes.push("No direction given, so I read it as below the MA."); }
    spec.side = side; spec.thr = side === "below" ? -Math.abs(v) : Math.abs(v);
  }
  const dates = [...s.matchAll(/\b((?:19|20)\d{2})(?:-(\d{2})(?:-(\d{2}))?)?\b/g)];
  const iso = (m, end) => m[3] ? `${m[1]}-${m[2]}-${m[3]}` : m[2] ? `${m[1]}-${m[2]}-${end ? "31" : "01"}` : `${m[1]}-${end ? "12-31" : "01-01"}`;
  if(dates.length >= 2){ spec.start = iso(dates[0], false); spec.end = iso(dates[1], true); }
  else if(dates.length === 1){
    const before = s.slice(Math.max(0, dates[0].index - 14), dates[0].index).toLowerCase();
    if(/\b(until|before|through|thru|to)\s*$/.test(before)) spec.end = iso(dates[0], true); else spec.start = iso(dates[0], false);
  }
  const fh = s.match(/(\d{1,3})\s*-?\s*(?:day|d|session)s?\s+(?:forward|fwd|later|out|ahead|after)/i);
  if(fh){ const h = Number(fh[1]); if(h >= 1 && h <= 252 && !spec.horizons.includes(h)) spec.horizons = [...spec.horizons, h].sort((a, b) => a - b); spec.featured = h; }
  spec.q = raw;
  return spec;
}

function qlClean(b){
  const spec = { notes: [] };
  spec.ticker = String(b.ticker || "").toUpperCase().replace(/[^A-Z0-9.\-=^\/]/g, "").slice(0, 25);
  if(!spec.ticker || spec.ticker.split("/").length > 2 || spec.ticker.split("/").some(x => !x)) throw new Error("Name a ticker, or two as A/B for a ratio.");
  spec.ma = Math.round(Number(b.ma));
  if(!(spec.ma >= 2 && spec.ma <= 400)) throw new Error("The MA length must be between 2 and 400 sessions.");
  spec.side = b.side === "above" ? "above" : "below";
  const t = Number(b.thr);
  if(!Number.isFinite(t) || t === 0 || Math.abs(t) > 300) throw new Error("Give a threshold in %, e.g. -5% (below) or 8% (above).");
  spec.thr = spec.side === "below" ? -Math.abs(t) : Math.abs(t);
  const okd = x => typeof x === "string" && /^\d{4}-\d{2}-\d{2}$/.test(x) && !isNaN(Date.parse(x));
  if(b.start) { if(!okd(b.start)) throw new Error("The start date must look like 2023-01-01."); spec.start = b.start; }
  if(b.end)   { if(!okd(b.end))   throw new Error("The end date must look like 2025-12-31."); spec.end = b.end; }
  if(spec.start && spec.end && spec.start > spec.end) throw new Error("The start date is after the end date.");
  const hz = (Array.isArray(b.horizons) ? b.horizons : QL.HORIZONS).map(Number).filter(h => Number.isInteger(h) && h >= 1 && h <= 252);
  spec.horizons = [...new Set(hz)].sort((a, b) => a - b).slice(0, 8);
  if(!spec.horizons.length) spec.horizons = QL.HORIZONS.slice();
  spec.gap = Math.round(Number(b.gap == null ? QL.GAP : b.gap));
  if(!(spec.gap >= 1 && spec.gap <= 252)) throw new Error("The episode gap must be between 1 and 252 sessions.");
  if(b.featured && spec.horizons.includes(Number(b.featured))) spec.featured = Number(b.featured);
  return spec;
}

function qlStats(a){
  const x = a.filter(v => v != null && Number.isFinite(v)).sort((p, q) => p - q);
  if(!x.length) return { n: 0 };
  const qt = p => { const i = (x.length - 1) * p, lo = Math.floor(i), hi = Math.ceil(i); return x[lo] + (x[hi] - x[lo]) * (i - lo); };
  const r = v => Math.round(v * 100) / 100;
  return { n: x.length, med: r(qt(.5)), mean: r(x.reduce((s, v) => s + v, 0) / x.length), up: r(x.filter(v => v > 0).length / x.length * 100),
           p25: r(qt(.25)), p75: r(qt(.75)) };
}

async function qlRun(spec){
  const S = await ySeries(spec.ticker);
  const c = S.c, d = S.d, N = c.length, M = spec.ma;
  if(N < M + 30) throw new Error(`${spec.ticker}: only ${N} sessions of history, too few for a ${M}-day MA test.`);
  const st = new Array(N).fill(null); let sum = 0;
  for(let i = 0; i < N; i++){ sum += c[i]; if(i >= M) sum -= c[i - M]; if(i >= M - 1) st[i] = (c[i] / (sum / M) - 1) * 100; }
  const below = spec.side === "below";
  const sig = st.map(v => v != null && (below ? v <= spec.thr : v >= spec.thr));
  const first = M - 1;
  let i0 = first; if(spec.start){ while(i0 < N && d[i0] < spec.start) i0++; }
  let i1 = N - 1; if(spec.end){ while(i1 >= 0 && d[i1] > spec.end) i1--; }
  if(i0 > i1) throw new Error("No sessions in that date window (after the MA warm-up).");
  const fwd = (i, h) => i + h < N ? Math.round((c[i + h] / c[i] - 1) * 1e4) / 100 : null;
  const episodes = (lo, hi) => {
    const out = []; let cur = null, lastSig = -1e9;
    for(let i = lo; i <= hi; i++){
      if(!sig[i]) continue;
      if(cur && i - lastSig <= spec.gap){ cur.days++; cur.endI = i; if(below ? st[i] < cur.extreme : st[i] > cur.extreme) cur.extreme = st[i]; }
      else { cur = { i, days: 1, endI: i, extreme: st[i] }; out.push(cur); }
      lastSig = i;
    }
    return out;
  };
  const H = spec.horizons;
  const block = idx => Object.fromEntries(H.map(h => [h, qlStats(idx.map(i => fwd(i, h)))]));
  const range = (lo, hi) => { const a = []; for(let i = lo; i <= hi; i++) a.push(i); return a; };
  const win = range(i0, i1);
  const epW = episodes(i0, i1), epF = episodes(first, N - 1);
  const sigDays = win.filter(i => sig[i]);
  const rnd = v => v == null ? null : Math.round(v * 100) / 100;
  let run = 0; for(let i = N - 1; i >= 0 && sig[i]; i--) run++;
  const step = Math.max(1, Math.ceil(win.length / 1500));
  const chart = { d: [], v: [] };
  for(let k = 0; k < win.length; k += step){ chart.d.push(d[win[k]]); chart.v.push(rnd(st[win[k]])); }
  if(chart.d[chart.d.length - 1] !== d[i1]){ chart.d.push(d[i1]); chart.v.push(rnd(st[i1])); }
  return {
    spec, source: "Yahoo Finance adjusted daily closes" + (spec.ticker.includes("/") ? " (ratio of the two legs' closes; forward returns are the ratio's, i.e. A relative to B)" : ""),
    history: { first: d[0], last: d[N - 1], window_first: d[i0], window_last: d[i1], sessions: win.length },
    now: { date: d[N - 1], stretch: rnd(st[N - 1]), on: !!sig[N - 1], run_days: run },
    days_on: sigDays.length,
    cols: {
      episodes: block(epW.map(e => e.i)),
      signal_days: block(sigDays),
      baseline: block(win),
      full_history: block(epF.map(e => e.i)),
    },
    n: { episodes: epW.length, episodes_full: epF.length, signal_days: sigDays.length, sessions: win.length },
    thin: epW.length < QL.THIN,
    episodes: epW.map(e => ({ start: d[e.i], end: d[e.endI], days: e.days, entry: rnd(st[e.i]), extreme: rnd(e.extreme),
                              fwd: Object.fromEntries(H.map(h => [h, fwd(e.i, h)])) })),
    chart,
  };
}

// ---- CONDITION ENGINE (Brad 2026-10-10): any question built from conditions, graded by the truth test -------------------
// A spec is { ticker, conditions:[...], start, end, horizons, featured, gap }. Every condition is a daily boolean on the
// name's adjusted history; they combine with AND. Answers come back three ways, all from the same signal days:
//  - EPISODES: runs of signal days merged within `gap` sessions (what happened, one row per event)
//  - the TRUTH TEST per horizon h: the Test-an-Idea rule exactly - signal days spaced more than h sessions apart, up-rate vs
//    the base up-rate of every day in the window, exact two-sided binomial p, verdict (>= ENG.MIN_EP episodes, >= ENG.EDGE_PTS
//    points of edge, p < ENG.P_MAX)
//  - every signal day / baseline / full history columns, so a thin or overlapping sample is visible, not hidden.
// Kinds: ath, atl, new_high, new_low, ma_dist, ma_cross, move, gap, day_range, streak, weekday, month.
const QC_KINDS = ["ath", "atl", "new_high", "new_low", "ma_dist", "ma_cross", "move", "gap", "day_range", "streak", "weekday", "month", "excursion", "cluster", "period", "period_high", "drought", "tdom", "cycle", "peer_rsi", "ret_rank", "ytd_giveback", "ytd_round", "close_open", "earnings", "inside_run", "candle"];
// CANDLES (2026-11-29 Brad: "RB=F printed a candlestick weekly hammer ... put this type of language into the Query Machine. It is used in the workshop"):
// the Workshop's own candle setups (weekly_testing.py / weekly_spreads.py CATS; Range-Close uses the same hammer / star on days), judged on a
// session, a calendar week or a calendar month built from daily bars: open = first open, high / low = the extremes, close = the last close, prior =
// the previous period's last close. clr = close in range (0 low .. 1 high); lexc / hexc = low / high vs the prior close, %; net = close vs prior, %.
const QC_CANDLES = {
  hammer:        { dir: "long",  name: "hammer",                 says: "traded below the prior close, then closed in the top 40% of its range",               t: m => m.lexc < 0 && m.clr >= 0.60 },
  star:          { dir: "short", name: "shooting star",          says: "traded above the prior close, then closed in the bottom 40% of its range",            t: m => m.hexc > 0 && m.clr <= 0.40 },
  reversal_up:   { dir: "long",  name: "bullish reversal",       says: "traded 5%+ below the prior close, then closed in the top 15% of its range and up",    t: m => m.lexc <= -5 && m.clr >= 0.85 && m.net > 0 },
  reversal_down: { dir: "short", name: "bearish reversal",       says: "traded 5%+ above the prior close, then closed in the bottom 15% of its range and down", t: m => m.hexc >= 5 && m.clr <= 0.15 && m.net < 0 },
  tf_up:         { dir: "long",  name: "4%/10% reversal up",     says: "closed up 4%+ on the prior close after a 10%+ swing up off its low",                   t: m => m.net >= 4 && (m.net - m.lexc) >= 10 },
  tf_down:       { dir: "short", name: "4%/10% reversal down",   says: "closed down 4%+ on the prior close after a 10%+ swing down off its high",              t: m => m.net <= -4 && (m.hexc - m.net) >= 10 },
  og_up:         { dir: "long",  name: "Open & Go up",           says: "opened in the bottom 8% of its range, closed in the top 12%, 5%+ above its open",     t: m => m.olr <= 8 && m.clr >= 0.88 && m.cfo >= 5 },
  og_down:       { dir: "short", name: "Open & Go down",         says: "opened in the top 8% of its range, closed in the bottom 12%, 5%+ below its open",     t: m => m.olr >= 92 && m.clr <= 0.12 && m.cfo <= -5 },
  // OUTSIDE REVERSAL (Brad 2026-11-30: "TSLA bullish outside reversal month") - outside_reversal.py's definition: the bar takes out the PRIOR bar's high AND
  // low, then closes beyond it (bullish above the prior high, bearish below the prior low)
  outside_up:    { dir: "long",  name: "bullish outside reversal", says: "took out the prior one's high and low, then closed above the prior high",            t: m => m.ohi && m.olo && m.cph },
  outside_down:  { dir: "short", name: "bearish outside reversal", says: "took out the prior one's high and low, then closed below the prior low",             t: m => m.ohi && m.olo && m.cpl },
};
// EARNINGS DAY (Brad 2026-10-21, DHR: "finished up over 3% today after being down at least 3% on the opening ... on its earnings release day"):
// the session is the FIRST to trade on a report (after-close report -> the next session; before-open -> that session). web/data/earn_sess/<T>.json,
// written by earnings_export.py (2019+, top 400 + Range-Close + held + watch list). The baseline becomes every earnings session of the name.
async function qmEarnSess(tk){
  if(!QM_ENV || !QM_ENV.ASSETS || tk.includes("/") || /=F$|^\^/.test(tk)) return null;
  try { const r = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/earn_sess/" + encodeURIComponent(tk) + ".json")); if(!r.ok) return null; return await r.json(); }
  catch(e){ return null; }
}
const QC_DAY = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];
const QC_CYC = ["presidential-election year", "post-election year", "midterm-election year", "pre-election year"];   // index = year % 4
const QC_MON = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function qcClean(b){
  const spec = { notes: Array.isArray(b.notes) ? b.notes.map(String).slice(0, 6) : [] };
  spec.ticker = String(b.ticker || "").toUpperCase().replace(/[^A-Z0-9.\-=^\/]/g, "").slice(0, 25);
  { const sk = qmSpreadKey(spec.ticker); if(sk) spec.ticker = sk; }
  if(!spec.ticker || spec.ticker.split("/").length > 2 || spec.ticker.split("/").some(x => !x)) throw new Error("Name a ticker, or two as A/B for a ratio.");
  const conds = Array.isArray(b.conditions) ? b.conditions : [];
  if(!conds.length) throw new Error("Add at least one condition.");
  if(conds.length > 5) throw new Error("Use at most five conditions.");
  const int = (v, lo, hi, what) => { const x = Math.round(Number(v)); if(!(x >= lo && x <= hi)) throw new Error(`${what} must be between ${lo} and ${hi}.`); return x; };
  const num = (v, lo, hi, what) => { const x = Number(v); if(!Number.isFinite(x) || x < lo || x > hi) throw new Error(`${what} must be between ${lo} and ${hi}.`); return x; };
  const sideOf = (s, ok, what) => { const v = String(s || "").toLowerCase(); if(!ok.includes(v)) throw new Error(`${what}: pick ${ok.join(" or ")}.`); return v; };
  spec.conditions = conds.map(c => {
    const kind = String(c.kind || "");
    if(!QC_KINDS.includes(kind)) throw new Error(`Unknown condition "${kind}".`);
    const o = { kind };
    if(kind === "new_high" || kind === "new_low") o.n = int(c.n, 2, 2520, "The high/low lookback");
    if(kind === "ma_dist"){ o.n = int(c.n, 2, 400, "The MA length"); o.side = sideOf(c.side, ["above", "below"], "MA distance"); o.pct = Math.abs(num(c.pct, 0, 1e6, "The MA distance")); if(c.unit === "pts") o.unit = "pts"; }
    if(kind === "ma_cross"){ o.n = int(c.n, 2, 400, "The MA length"); o.side = sideOf(c.side, ["above", "below"], "MA cross"); }
    if(kind === "move"){ o.n = int(c.n == null ? 1 : c.n, 1, 252, "The move window"); o.side = sideOf(c.side, ["up", "down"], "Move"); o.pct = Math.abs(num(c.pct, 0, 1e6, "The move size")); if(c.unit === "pts") o.unit = "pts"; }
    if(kind === "move" && c.max != null && c.max !== "" && +c.max !== 0){   // RANGE (2026-10-19): "gaps up at least 1% but not above 1.5%"
      o.max = Math.abs(num(c.max, 0, 1e6, "The upper bound")); if(!(o.max > o.pct)) throw new Error(`The upper bound (${o.max}) must be above the lower one (${o.pct}).`); }
    if(kind === "inside_run"){                     // Query Machine (2026-11-16 Brad: "after a -4% SPY day the next 6 sessions stayed inside its range, then closed -1.5% lower on day 7 but still within the range")
      o.side = sideOf(c.side, ["down", "up"], "The big day's direction"); o.pct = Math.abs(num(c.pct, 0.1, 100, "The big day's move"));
      o.n = int(c.n == null ? 6 : c.n, 1, 60, "The sessions inside the range");
    }
    if(kind === "excursion"){ o.side = sideOf(c.side, ["up", "down"], "Intraday excursion"); o.pct = Math.abs(num(c.pct, 0, 1e6, "The intraday excursion")); if(c.unit === "pts") o.unit = "pts"; }
    if(kind === "gap"){ o.side = sideOf(c.side, ["up", "down"], "Gap"); o.pct = Math.abs(num(c.pct, 0, 100, "The gap size"));
      if(c.max != null && c.max !== "" && +c.max !== 0){ o.max = Math.abs(num(c.max, 0, 100, "The gap's upper bound")); if(!(o.max > o.pct)) throw new Error(`The gap's upper bound (${o.max}%) must be above its lower one (${o.pct}%).`); } }
    if(kind === "day_range"){ o.side = sideOf(c.side, ["top", "bottom"], "Close in range"); o.pct = num(c.pct, 1, 50, "The range band"); }
    if(kind === "streak"){ o.n = int(c.n, 2, 20, "The streak length"); o.side = sideOf(c.side, ["up", "down"], "Streak"); }
    if(kind === "cluster"){                        // Query Machine (2026-10-16): k big one-day moves inside a rolling n-session window
      o.k = int(c.k == null ? 2 : c.k, 2, 20, "The count of days"); o.n = int(c.n == null ? 5 : c.n, 2, 63, "The window");
      o.side = sideOf(c.side, ["up", "down"], "Cluster"); o.pct = Math.abs(num(c.pct, 0, 1e6, "The daily move size")); if(c.unit === "pts") o.unit = "pts";
      if(c.nonconsec) o.nonconsec = 1;
      if(o.n < (o.nonconsec ? 2 * o.k - 1 : o.k)) throw new Error(`${o.k} ${o.nonconsec ? "non-consecutive " : ""}days cannot fit in a ${o.n}-session window.`);
    }
    if(kind === "weekday"){ o.days = [...new Set((c.days || []).map(Number))].filter(d => d >= 1 && d <= 5).sort(); if(!o.days.length) throw new Error("Pick at least one weekday (1 = Monday ... 5 = Friday)."); }
    if(kind === "tdom"){                           // Query Machine (2026-10-30 Brad: "QQQ closes at least -3% and its the last trading day of the month")
      o.side = sideOf(c.side, ["last", "first"], "Trading day of the month"); o.n = int(c.n == null ? 1 : c.n, 1, 23, "Days from that end of the month");
      if(c.exact) o.exact = 1;                     // exactly the n-th day from that end (seasonal windows), not 'within n'
    }
    if(kind === "cycle"){                          // Query Machine (2026-11-02 Brad: "SPY returns over the first 10 days of November during a mid-term election year")
      o.days = [...new Set((c.days || []).map(Number))].filter(d => d >= 0 && d <= 3).sort(); if(!o.days.length) throw new Error("Pick a presidential-cycle year: 0 election, 1 post-election, 2 midterm, 3 pre-election.");
    }
    if(kind === "month"){ o.days = [...new Set((c.days || []).map(Number))].filter(d => d >= 1 && d <= 12).sort((a, b) => a - b); if(!o.days.length) throw new Error("Pick at least one month (1-12)."); }
    if(kind === "period"){                         // Query Machine (2026-10-17): a CALENDAR week / month / quarter move, close to close
      o.per = sideOf(c.per, ["week", "month", "quarter"], "Calendar period"); o.side = sideOf(c.side, ["up", "down"], "Calendar period move");
      o.pct = Math.abs(num(c.pct, 0, 1e6, "The period move size")); if(c.unit === "pts") o.unit = "pts";
      if(c.ref === "open") o.ref = "open";                         // 2026-10-30: vs the period's OWN first open ("closes the month below where it opened")
    }
    if(kind === "drought"){                        // Query Machine (2026-10-30 Brad: "SPY consecutive sessions without a -2% down day")
      o.side = sideOf(c.side, ["down", "up", "either"], "Big-move direction"); o.pct = Math.abs(num(c.pct == null ? 2 : c.pct, 0.1, 1e6, "The one-day move size"));
      if(c.unit === "pts") o.unit = "pts";
      if(c.n != null && c.n !== "" && +c.n > 0) o.n = int(c.n, 1, 5000, "The run length");    // none = today's run (resolved in qcRun)
      o.ref = c.ref === "break" ? "break" : "reach";
    }
    if(kind === "period_high"){                    // Query Machine (2026-10-30 Brad: "QQQ makes a new all time high during a calendar month and reverses to close lower on that month")
      o.per = sideOf(c.per, ["day", "week", "month", "quarter"], "Calendar period");     // day = one session (2026-11-16)
      o.side = sideOf(c.side === "high" ? "up" : c.side === "low" ? "down" : c.side, ["up", "down"], "New high or low during the period");
      if(c.n != null && c.n !== "" && +c.n > 0) o.n = int(c.n, 5, 2520, "The high/low lookback");     // none = all-time
      if(c.ref === "back") o.ref = "back";                         // and the period closed back on the old side of the record (failed breakout / breakdown)
    }
    if(kind === "candle"){                         // Workshop candle setups (2026-11-29)
      o.per = sideOf(c.per == null || c.per === "none" ? "week" : c.per, ["day", "week", "month"], "Candle period");
      o.pattern = String(c.pattern || "").toLowerCase(); if(!QC_CANDLES[o.pattern]) throw new Error(`Pick a candle: ${Object.keys(QC_CANDLES).join(", ")}.`);
    }
    if(kind === "peer_rsi"){                       // Query Machine (2026-10-17): Sector Compass peer-relative RSI, by percentile or level
      o.n = int(c.n == null ? 21 : c.n, 10, 65, "The peer-RSI length"); if(![10, 21, 65].includes(o.n)) throw new Error("Peer RSI comes in 10, 21 or 65 days.");
      o.side = sideOf(c.side, ["above", "below"], "Peer RSI"); o.basis = ["level", "pctile_full"].includes(c.basis) ? c.basis : "pctile";
      o.pct = num(c.pct, 0, 100, o.basis === "level" ? "The peer-RSI level" : "The peer-RSI percentile");
    }
    if(kind === "close_open"){                     // Query Machine (2026-10-19 Brad: "gapped higher ... but closed below the gap, still positive on the day")
      o.side = sideOf(c.side, ["below", "above"], "Close vs the open"); o.pct = Math.abs(num(c.pct == null ? 0 : c.pct, 0, 100, "The close-vs-open distance"));
    }
    if(kind === "ytd_giveback"){                   // Query Machine (2026-10-19 Brad): a period that TAKES BACK >= pct% of the year-to-date gain it started with
      o.per = ["day", "week", "month"].includes(c.per) ? c.per : "week"; o.pct = num(c.pct == null ? 20 : c.pct, 1, 1000, "The share of the YTD gain given back");
      o.gain = num(c.gain == null ? 10 : c.gain, 0, 10000, "The YTD gain going in");
      if(c.max != null && c.max !== "" && +c.max !== 0){ o.max = num(c.max, 0, 10000, "The giveback upper bound"); if(!(o.max > o.pct)) throw new Error("The giveback upper bound must be above the lower one."); }
    }
    if(kind === "ytd_round"){                      // Query Machine (2026-11-20 Brad, QQQ: "was up over 20% YTD and now is negative and it is Q4")
      o.gain = num(c.gain == null ? 20 : c.gain, 1, 10000, "The YTD peak earlier in the year");
      o.pct = num(c.pct == null ? 0 : c.pct, -100, 10000, "The YTD level now");
      if(!(o.pct < o.gain)) throw new Error("The YTD level now must be below the earlier YTD peak.");
    }
    if(kind === "ret_rank"){                       // Query Machine (2026-10-19): the Four-Day Lookbook signal - an N-day return ranked against its OWN history to that day
      o.n = int(c.n == null ? 4 : c.n, 1, 63, "The return length"); o.side = sideOf(c.side, ["bottom", "top"], "Return rank");
      o.pct = num(c.pct == null ? 3 : c.pct, 0.1, 50, "The tail size (e.g. 3 = the top or bottom 3%)");
    }
    if(c.lag && !["weekday", "month", "tdom", "cycle"].includes(kind)) o.lag = 1;      // Query Machine: judged on the PREVIOUS session
    return o;
  });
  const okd = x => typeof x === "string" && /^\d{4}-\d{2}-\d{2}$/.test(x) && !isNaN(Date.parse(x));
  if(b.start){ if(!okd(b.start)) throw new Error("The start date must look like 2023-01-01."); spec.start = b.start; }
  if(b.end){ if(!okd(b.end)) throw new Error("The end date must look like 2025-12-31."); spec.end = b.end; }
  if(spec.start && spec.end && spec.start > spec.end) throw new Error("The start date is after the end date.");
  spec.entry = b.entry === "open" ? "open" : "close";            // Query Machine v5: enter at the signal day's OPEN (gap trades)
  // NO LOOKAHEAD (2026-10-19): entering at the open is only honest when the signal is KNOWN at the open - a gap, weekday / month, or conditions judged on
  // the PRIOR session. Anything decided by the signal day's own close (a 1-day move, the close in its range, a 4-day return rank...) would put the answer
  // inside the trade (SMH 4-day washout 'open -> close' read 15% up vs 51% - the drop that made the signal). Such a question enters at the close instead.
  if(spec.entry === "open"){ const late = spec.conditions.filter(x => !x.lag && !["gap", "weekday", "month", "tdom", "cycle", "earnings"].includes(x.kind));
    if(late.length){ spec.entry = "close"; spec.entry_note = `Entry moved to the signal day's CLOSE: "${qcLabel(late[0])}" is only known at the close, so an open entry would trade on information the open did not have. Tick "prior session" on it to enter at the next open instead.`; } }
  if(spec.entry === "open" && spec.ticker.includes("/")) throw new Error("Entry at the open needs a single symbol (a ratio has only closes).");
  if(spec.entry === "open" && qmSpreadKey(spec.ticker)) throw new Error("Calendar spreads run on closes only - entry is at the signal close.");
  const candC = spec.conditions.find(x => x.kind === "candle" && x.per !== "day");
  const perC = spec.conditions.find(x => x.kind === "period_high") || candC || spec.conditions.find(x => x.kind === "period" && x.per !== "week");
  const perH = perC ? (perC === candC && perC.per === "week" ? [5, 10, 15, 20, 63] : { week: [5, 10, 21, 63], month: [5, 21, 63, 126, 252], quarter: [21, 63, 126, 252] }[perC.per]) : null;   // ~1 wk, 1 / 3 / 6 / 12 months
  const hz = (Array.isArray(b.horizons) && b.horizons.length ? b.horizons : perH && spec.entry !== "open" ? perH : (spec.entry === "open" ? [0].concat(QL.HORIZONS) : QL.HORIZONS)).map(Number)
    .filter(h => Number.isInteger(h) && h >= (spec.entry === "open" ? 0 : 1) && h <= 252);
  spec.horizons = [...new Set(hz)].sort((a, c) => a - c).slice(0, 8);
  if(!spec.horizons.length) spec.horizons = QL.HORIZONS.slice();
  if(spec.entry === "open" && !spec.horizons.includes(0)) spec.horizons = [0].concat(spec.horizons).slice(0, 8);   // +0d = the gap day open->close
  spec.gap = int(b.gap == null ? QL.GAP : b.gap, 1, 252, "The episode gap");
  if(b.featured && spec.horizons.includes(Number(b.featured))) spec.featured = Number(b.featured);
  if(b.q) spec.q = String(b.q).slice(0, 400);
  return spec;
}

function qcLabel(c){ const t = qcLabel0(c); return c.lag ? t.replace(/^closes /, "closed ").replace(/^crosses /, "crossed ").replace(/^gaps /, "gapped ") + " the session before" : t; }
function qcLabel0(c){
  const p = v => (Math.round(v * 100) / 100) + "%";
  switch(c.kind){
    case "ath": return "closes at a new all-time high";
    case "atl": return "closes at a new all-time low";
    case "new_high": return c.n === 252 ? "closes at a new 52-week high" : `closes at a new ${c.n}-day high`;
    case "new_low": return c.n === 252 ? "closes at a new 52-week low" : `closes at a new ${c.n}-day low`;
    case "ma_dist": return c.pct > 0 ? `closes ${c.unit === "pts" ? (Math.round(c.pct * 1e4) / 1e4) + " pts" : p(c.pct)} or more ${c.side} its ${c.n}-day MA` : `closes ${c.side} its ${c.n}-day MA`;
    case "ma_cross": return `crosses ${c.side} its ${c.n}-day MA`;
    case "move": { const a = c.unit === "pts" ? (Math.round(c.pct * 1e4) / 1e4) + " pts" : p(c.pct);
      const a2 = c.max == null ? null : c.unit === "pts" ? (Math.round(c.max * 1e4) / 1e4) + " pts" : p(c.max);
      if(a2) return c.n === 1 ? `${c.side === "up" ? "closes up" : "closes down"} between ${a} and ${a2} on the day` : `${c.side === "up" ? "rises" : "falls"} between ${a} and ${a2} over ${c.n} sessions`;
      if(c.n === 1 && !(c.pct > 0)) return c.side === "up" ? "closes positive on the day (above the prior close)" : "closes negative on the day (below the prior close)";
      return c.n === 1 ? `${c.side === "up" ? "closes up" : "closes down"} ${a} or more on the day` : `${c.side === "up" ? "rises" : "falls"} ${a} or more over ${c.n} sessions`; }
    case "excursion": { const a = c.unit === "pts" ? (Math.round(c.pct * 1e4) / 1e4) + " pts" : p(c.pct);
      return `trades ${c.side} ${a} or more intraday (session ${c.side === "down" ? "low" : "high"} vs the prior close)`; }
    case "gap": return c.max != null ? `gaps ${c.side} between ${p(c.pct)} and ${p(c.max)} at the open` : `gaps ${c.side} ${p(c.pct)} or more at the open`;
    case "inside_run": return `${c.n} session${c.n === 1 ? "" : "s"} trade inside the high-low range of a ${c.pct}% ${c.side} day, then the next session closes still inside that range`;
    case "day_range": return `closes in the ${c.side} ${c.pct}% of the day's range`;
    case "streak": return `${c.n}+ ${c.side} closes in a row`;
    case "cluster": { const a = c.unit === "pts" ? (Math.round(c.pct * 1e4) / 1e4) + " pts" : p(c.pct), o = c.k === 2 ? "2nd" : c.k === 3 ? "3rd" : c.k + "th";
      return `closes ${c.side} ${a} or more for the ${o} time within ${c.n} sessions${c.nonconsec ? " (the counted days not back-to-back)" : ""}`; }
    case "period": { const a = c.unit === "pts" ? (Math.round(c.pct * 1e4) / 1e4) + " pts" : p(c.pct), ref = c.ref === "open" ? `the ${c.per}'s own first open` : `the prior ${c.per}'s last close`;
      return c.pct > 0 ? `closes a calendar ${c.per} ${c.side} ${a} or more (vs ${ref})` : `closes a calendar ${c.per} ${c.side === "up" ? "higher" : "lower"} (vs ${ref})`; }
    case "drought": { const a = c.unit === "pts" ? (Math.round(c.pct * 1e4) / 1e4) + " pts" : p(c.pct), mv = c.side === "either" ? `${a} move either way` : `${a} ${c.side} day`;
      const n = c.n == null ? "N" : c.n, tday = c.n_today ? " - today's run" : "";
      return c.ref === "break" ? `has its first ${mv} after ${n}+ sessions without one${tday}` : `reaches ${n} sessions in a row without a ${mv}${tday} (fires the day the run gets there)`; }
    case "period_high": { const rec = c.n ? (c.n === 252 ? "52-week" : c.n + "-session") : "all-time", hl = c.side === "down" ? "low" : "high";
      if(c.per === "day") return `trades to a new ${rec} ${hl} during the session (intraday ${hl} beats ${c.n ? `the prior ${c.n} sessions' ${hl}s` : `every prior ${hl}`})` + (c.ref === "back" ? ` and closes back ${c.side === "down" ? "above" : "below"} the old ${hl}` : "");
      return `trades to a new ${rec} ${hl} during a calendar ${c.per}` + (c.ref === "back" ? ` and closes the ${c.per} back ${c.side === "down" ? "above" : "below"} the old ${hl}` : ""); }
    case "candle": { const k = QC_CANDLES[c.pattern], pw = c.per === "day" ? "session" : c.per;
      return `prints a ${c.per === "day" ? "daily" : c.per + "ly"} ${k.name} (the ${pw} ${k.says})`; }
    case "peer_rsi": { const o = v => { const k = Math.round(v); return k + ((k % 100 >= 11 && k % 100 <= 13) ? "th" : ({ 1: "st", 2: "nd", 3: "rd" })[k % 10] || "th"); };
      return c.basis === "level" ? `closes with its ${c.n}-day peer RSI ${c.side === "above" ? "at or above" : "at or below"} ${c.pct}`
      : `closes with its ${c.n}-day peer RSI ${c.side === "above" ? "at or above" : "at or below"} the ${o(c.pct)} percentile of its ${c.basis === "pctile_full" ? "own full history (2008+)" : "history since 2021 (the Compass window)"}`; }
    case "close_open": return c.pct > 0 ? `closes at least ${p(c.pct)} ${c.side} its open` : `closes ${c.side} its open`;
    case "ytd_giveback": return `${c.per === "day" ? "closes a session" : "closes a calendar " + c.per} that gives back ${c.max != null ? "between " + c.pct + "% and " + c.max + "%" : c.pct + "% or more"} of its year-to-date gain (up at least ${c.gain}% YTD going in)`;
    case "ytd_round": return `closes ${c.pct === 0 ? "the year in the red (below the previous year's last close)" : "at or below " + (c.pct > 0 ? "+" : "") + c.pct + "% year-to-date"} after closing at least +${c.gain}% YTD earlier in the same year`;
    case "ret_rank": return `closes with its ${c.n}-day return in the ${c.side} ${c.pct}% of its own history (ranked only against the days before it)`;
    case "weekday": return "on a " + c.days.map(d => QC_DAY[d]).join(" or ");
    case "month": return "in " + c.days.map(d => QC_MON[d]).join(" or ");
    case "tdom": { const od = k => k + ((k % 100 >= 11 && k % 100 <= 13) ? "th" : ({ 1: "st", 2: "nd", 3: "rd" })[k % 10] || "th");
      if(c.exact && c.n > 1) return c.side === "last" ? `on the ${od(c.n)}-to-last trading day of the month` : `on the ${od(c.n)} trading day of the month`;
      return c.n === 1 ? `on the ${c.side} trading day of the month` : `in the ${c.side} ${c.n} trading days of the month`; }
    case "cycle": return "in a " + c.days.map(k => QC_CYC[k]).join(" or ");
    case "earnings": return "trades on its earnings report (the first session after the release)";
  }
  return c.kind;
}

// One boolean per session for one condition. Needs open/high/low for gap and day_range (a ratio has only closes).
function qcMask(S, c){
  const { c: cl, o, h, l, d } = S, N = cl.length, m = new Uint8Array(N);
  const need = what => { throw new Error(`"${qcLabel(c)}" needs ${what}, which a ratio does not have. Use a single symbol.`); };
  if(c.kind === "ath" || c.kind === "atl"){
    let ext = cl[0];
    for(let i = 1; i < N; i++){ if(c.kind === "ath" ? cl[i] > ext : cl[i] < ext){ m[i] = 1; ext = cl[i]; } }
  } else if(c.kind === "new_high" || c.kind === "new_low"){
    const hi = c.kind === "new_high";
    const dq = [];                                   // monotonic deque over the previous n closes: O(N), not O(N*n)
    for(let i = 0; i < N; i++){
      if(i >= c.n){ while(dq.length && dq[0] < i - c.n) dq.shift(); const ext = cl[dq[0]]; m[i] = hi ? +(cl[i] > ext) : +(cl[i] < ext); }
      while(dq.length && (hi ? cl[dq[dq.length - 1]] <= cl[i] : cl[dq[dq.length - 1]] >= cl[i])) dq.pop();
      dq.push(i);
    }
  } else if(c.kind === "ma_dist" || c.kind === "ma_cross"){
    const st = new Array(N).fill(null); let sum = 0;
    for(let i = 0; i < N; i++){ sum += cl[i]; if(i >= c.n) sum -= cl[i - c.n]; if(i >= c.n - 1) st[i] = c.unit === "pts" || S.pts ? cl[i] - sum / c.n : (cl[i] / (sum / c.n) - 1) * 100; }
    for(let i = 0; i < N; i++){
      if(st[i] == null) continue;
      if(c.kind === "ma_dist") m[i] = c.side === "above" ? +(st[i] >= c.pct) : +(st[i] <= -c.pct);
      else if(i > 0 && st[i - 1] != null) m[i] = c.side === "above" ? +(st[i] > 0 && st[i - 1] <= 0) : +(st[i] < 0 && st[i - 1] >= 0);
    }
  } else if(c.kind === "move"){
    for(let i = c.n; i < N; i++){ const r = c.unit === "pts" ? cl[i] - cl[i - c.n] : (cl[i] / cl[i - c.n] - 1) * 100; m[i] = c.side === "up" ? +((c.pct > 0 ? r >= c.pct : r > 0) && (c.max == null || r <= c.max)) : +((c.pct > 0 ? r <= -c.pct : r < 0) && (c.max == null || r >= -c.max)); }
  } else if(c.kind === "inside_run"){
    // 2026-11-16: the BIG day = a close-to-close move of pct in its direction; the next n sessions each trade inside its high-low range (high <= its high,
    // low >= its low); fires on the session after them (n + 1 after the big day) when that session also CLOSES inside the range. A ratio has no range.
    if(!h || !l) need("a high and low");
    for(let i = c.n + 2; i < N; i++){
      const b = i - c.n - 1, r = (cl[b] / cl[b - 1] - 1) * 100;
      if(c.side === "down" ? !(r <= -c.pct) : !(r >= c.pct)) continue;
      const H = h[b], L = l[b];
      if(!(H > 0) || !(L > 0) || Math.abs(H / cl[b] - 1) > 0.25 || Math.abs(L / cl[b] - 1) > 0.25) continue;      // data suspect
      let ok = true;
      for(let j = b + 1; j < i; j++){ if(!(h[j] <= H * (1 + 1e-6)) || !(l[j] >= L * (1 - 1e-6))){ ok = false; break; } }
      if(ok) m[i] = +(cl[i] <= H * (1 + 1e-6) && cl[i] >= L * (1 - 1e-6));
    }
  } else if(c.kind === "excursion"){
    if(!h || !l) need("a high and low");
    for(let i = 1; i < N; i++){
      const hi = h[i], lo = l[i], pc = cl[i - 1];
      if(!(hi > 0) || !(lo > 0) || lo > Math.min(cl[i], o ? o[i] : cl[i]) + 1e-9 || hi < Math.max(cl[i], o ? o[i] : cl[i]) - 1e-9) continue;   // bad bar
      if(Math.abs(lo / pc - 1) > 0.25 || Math.abs(hi / pc - 1) > 0.25) continue;                                                  // data suspect (roll / spike)
      const x = c.side === "down" ? (c.unit === "pts" ? lo - pc : (lo / pc - 1) * 100) : (c.unit === "pts" ? hi - pc : (hi / pc - 1) * 100);
      m[i] = c.side === "down" ? +(x <= -c.pct) : +(x >= c.pct);
    }
  } else if(c.kind === "gap"){
    if(!o) need("an open price");
    for(let i = 1; i < N; i++){ const g = (o[i] / cl[i - 1] - 1) * 100; m[i] = c.side === "up" ? +(g >= c.pct && (c.max == null || g <= c.max)) : +(g <= -c.pct && (c.max == null || g >= -c.max)); }
  } else if(c.kind === "day_range"){
    if(!h || !l) need("a high and low");
    for(let i = 0; i < N; i++){ const rg = h[i] - l[i]; if(!(rg > 0)) continue; const pos = (cl[i] - l[i]) / rg * 100; m[i] = c.side === "top" ? +(pos >= 100 - c.pct) : +(pos <= c.pct); }
  } else if(c.kind === "streak"){
    let run = 0;
    for(let i = 1; i < N; i++){ const up = cl[i] > cl[i - 1], dn = cl[i] < cl[i - 1]; run = (c.side === "up" ? up : dn) ? run + 1 : 0; m[i] = +(run >= c.n); }
  } else if(c.kind === "cluster"){
    // fires on the day the cluster COMPLETES: today is itself a qualifying day and, counting back through the window (today included),
    // at least k qualifying days. Non-consecutive: count greedily from today backwards, skipping the day after each counted one (optimal on a line).
    const q = new Uint8Array(N);
    for(let i = 1; i < N; i++){ const r = c.unit === "pts" ? cl[i] - cl[i - 1] : (cl[i] / cl[i - 1] - 1) * 100; q[i] = c.side === "up" ? +(r >= c.pct) : +(r <= -c.pct); }
    for(let i = c.n; i < N; i++){
      if(!q[i]) continue;
      let k = 0;
      for(let j = i; j > i - c.n; j--){ if(q[j]){ k++; if(c.nonconsec) j--; } }
      m[i] = +(k >= c.k);
    }
  } else if(c.kind === "period"){
    // fires on the LAST session of each COMPLETED calendar week / month / quarter; move = that close vs the previous period's last close.
    // The current period counts only once it is over (the last bar is a period end when the next business day starts a new period).
    // ref open (2026-10-30): vs the period's own FIRST OPEN instead of the prior close. pct 0 = strictly higher / lower.
    const endIdx = qmPeriodEnds(d, c.per, S.openEnd);
    if(c.ref === "open" && !o) need("an open price");
    for(let k = 1; k < endIdx.length; k++){
      const i = endIdx[k], j = endIdx[k - 1], b0 = c.ref === "open" ? o[j + 1] : cl[j];
      if(c.unit !== "pts" && !(b0 > 0)) continue;
      const r = c.unit === "pts" ? cl[i] - b0 : (cl[i] / b0 - 1) * 100;
      m[i] = c.side === "up" ? +(c.pct > 0 ? r >= c.pct : r > 0) : +(c.pct > 0 ? r <= -c.pct : r < 0);
    }
  } else if(c.kind === "drought"){
    // sessions since the last big one-day close-to-close move (cnt = 0 on such a day, -1 before the first one). reach = the day the run gets to
    // exactly n (one signal per run, no overlap); break = a big day that ends a run of n+ sessions without one
    const q = qmDroughtQ(S, c), cnt = qmDroughtCount(q);
    for(let i = 1; i < N; i++) m[i] = c.ref === "break" ? +(q[i] === 1 && cnt[i - 1] >= c.n) : +(cnt[i] === c.n);
  } else if(c.kind === "period_high"){
    // 2026-10-30: fires on the LAST session of each completed period whose intraday HIGH (LOW) beat every high (low) before the period began -
    // all-time, or the n sessions before it. ref back = and the period's close finished back on the old side of that record (a failed breakout).
    // A ratio has no highs / lows: its closes stand in. A bar whose high / low sits more than 25% from its close is a data suspect and is skipped.
    const up = c.side !== "down", X = up ? (h || cl) : (l || cl), PT = c.unit === "pts" || S.pts;
    const endIdx = c.per === "day" ? Array.from({ length: N }, (_, i) => i) : qmPeriodEnds(d, c.per, S.openEnd);   // day: each session is its own period (2026-11-16)
    const ok = i => { const v = X[i]; if(!Number.isFinite(v) || (!PT && !(v > 0))) return false; return PT || X === cl || Math.abs(v / cl[i] - 1) <= 0.25; };
    const better = (a, b) => up ? a > b : a < b;
    // a tie is not a new record: Yahoo's adjusted highs carry float noise (QQQ 2019-05-01 high 182.812994 vs 2019-04-29 182.812939 - the same
    // print, flipping call to call), so the period must beat the old record by more than 0.001% (under a cent at $700) / 1e-9 points
    const beats = (a, b) => PT ? (up ? a > b + 1e-9 : a < b - 1e-9) : (up ? a > b * (1 + 1e-5) : a < b * (1 - 1e-5));
    let rec = null, pi = 0;
    for(let k = 1; k < endIdx.length; k++){
      const s = endIdx[k - 1] + 1, e = endIdx[k];
      let old = null;
      if(c.n){ if(s - c.n < 0) continue; for(let i = s - c.n; i < s; i++) if(ok(i) && (old == null || better(X[i], old))) old = X[i]; }
      else { while(pi < s){ if(ok(pi) && (rec == null || better(X[pi], rec))) rec = X[pi]; pi++; } old = rec; }
      if(old == null) continue;
      let ext = null; for(let i = s; i <= e; i++) if(ok(i) && (ext == null || better(X[i], ext))) ext = X[i];
      if(ext == null || !beats(ext, old)) continue;
      m[e] = c.ref === "back" ? +(up ? cl[e] < old : cl[e] > old) : 1;
    }
  } else if(c.kind === "candle"){
    // fires on the LAST session of each completed period (day = every session). A ratio has only closes: its week / month bar is built from the
    // daily ratio closes (weekly_spreads.py does the same); a daily candle needs a real high / low. A bar 25%+ from its close is a data suspect.
    const def = QC_CANDLES[c.pattern], noHL = !h || !l;
    if(c.per === "day" && noHL) need("a session high and low");
    if(c.per === "day" && /^og/.test(c.pattern) && !o) need("an open price");
    const H = noHL ? cl : h, L = noHL ? cl : l, O = noHL || !o ? cl : o;
    const ends = c.per === "day" ? Array.from({ length: N }, (_, i) => i) : qmPeriodEnds(d, c.per, S.openEnd);
    let ph = null, pl = null;                                       // the PRIOR period's high / low (outside reversals); a bad or missing period resets them
    for(let k = 1; k < ends.length; k++){
      const s = ends[k - 1] + 1, e = ends[k], pc = cl[ends[k - 1]];
      if(!(pc > 0) || !(cl[e] > 0)){ ph = pl = null; continue; }
      let hi = -Infinity, lw = Infinity, bad = false;
      for(let i = s; i <= e; i++){ const a = H[i], z = L[i]; if(!(a > 0) || !(z > 0) || !(cl[i] > 0) || Math.abs(a / cl[i] - 1) > 0.25 || Math.abs(z / cl[i] - 1) > 0.25){ bad = true; break; }
        if(a > hi) hi = a; if(z < lw) lw = z; }
      const op = O[s], rg = hi - lw; if(bad || !(rg > 0) || !(op > 0)){ ph = pl = null; continue; }
      const mm = { clr: (cl[e] - lw) / rg, lexc: (lw / pc - 1) * 100, hexc: (hi / pc - 1) * 100, net: (cl[e] / pc - 1) * 100, olr: (op - lw) / rg * 100, cfo: (cl[e] / op - 1) * 100,
                   ohi: ph != null && hi > ph, olo: pl != null && lw < pl, cph: ph != null && cl[e] > ph, cpl: pl != null && cl[e] < pl };
      m[e] = +def.t(mm);
      ph = hi; pl = lw;
    }
  } else if(c.kind === "peer_rsi"){
    const pr = qmPeerAligned(S, c.n);
    if(!pr) throw new Error(`${S.tk || "This ticker"} is not in the Sector Compass peer-RSI universe (the 11 sector SPDRs and ~50 sub-sector / thematic ETFs).`);
    for(let i = 0; i < N; i++){
      const v = c.basis === "level" ? pr.v[i] : c.basis === "pctile_full" ? pr.pf[i] : pr.p21[i]; if(v == null) continue;
      const tol = c.basis === "level" ? 0 : 0.5;                     // percentiles compare the way the Compass shows them (rounded)
      m[i] = c.side === "above" ? +(v >= c.pct - tol) : +(v <= c.pct + tol);
    }
  } else if(c.kind === "close_open"){
    if(!o) need("an open price");
    for(let i = 0; i < N; i++){ if(!(o[i] > 0)) continue; const r = (cl[i] / o[i] - 1) * 100; m[i] = c.side === "below" ? +(c.pct > 0 ? r <= -c.pct : r < 0) : +(c.pct > 0 ? r >= c.pct : r > 0); }
  } else if(c.kind === "ytd_giveback"){
    // the period's close vs the previous period's close, measured against the gain since the PREVIOUS YEAR'S last close: give = (prev - cur) / (prev - y0)
    const yEnd = new Map(); for(let i = 0; i < N; i++) yEnd.set(+d[i].slice(0, 4), cl[i]);          // last close of each calendar year
    const idx = c.per === "day" ? null : qmPeriodEnds(d, c.per), K = idx ? idx.length : N;
    for(let k = 1; k < K; k++){
      const i = idx ? idx[k] : k, j = idx ? idx[k - 1] : k - 1, y0 = yEnd.get(+d[i].slice(0, 4) - 1);
      if(!(y0 > 0)) continue;
      const prev = cl[j], cur = cl[i]; if(!(prev > y0) || (prev / y0 - 1) * 100 < c.gain) continue;
      const give = (prev - cur) / (prev - y0) * 100;
      m[i] = +(give >= c.pct && (c.max == null || give <= c.max));
    }
  } else if(c.kind === "ytd_round"){
    // YTD = close vs the PREVIOUS year's last close; peak = the best YTD close earlier in the SAME year (closing basis, strictly before today).
    // True on every session the round trip stands (pct 0 = strictly below zero, else at or below pct); the episode rule groups a spell into one episode,
    // so a month / quarter filter still finds the year (2000: negative YTD from April - its Q4 episode starts Oct 2).
    const yEnd = new Map(); for(let i = 0; i < N; i++) yEnd.set(+d[i].slice(0, 4), cl[i]);
    let yr = null, pk = -Infinity;
    for(let i = 0; i < N; i++){
      const y = +d[i].slice(0, 4); if(y !== yr){ yr = y; pk = -Infinity; }
      const y0 = yEnd.get(y - 1); if(!(y0 > 0) || !(cl[i] > 0)) continue;
      const ytd = (cl[i] / y0 - 1) * 100;
      if(pk >= c.gain && (c.pct === 0 ? ytd < 0 : ytd <= c.pct)) m[i] = 1;
      if(ytd > pk) pk = ytd;
    }
  } else if(c.kind === "ret_rank"){
    // CAUSAL expanding percentile (fourday_lookbook.py): each day's N-day return ranked against itself and every earlier one; judged once >= 504 exist
    const hist = []; let lo_, hi_, mid;
    for(let i = c.n; i < N; i++){
      if(c.unit !== "pts" && (!(cl[i] > 0) || !(cl[i - c.n] > 0))) continue;
      const r = c.unit === "pts" ? cl[i] - cl[i - c.n] : cl[i] / cl[i - c.n] - 1;
      lo_ = 0; hi_ = hist.length; while(lo_ < hi_){ mid = (lo_ + hi_) >> 1; if(hist[mid] <= r) lo_ = mid + 1; else hi_ = mid; }   // bisect_right
      hist.splice(lo_, 0, r);
      if(hist.length < 504) continue;
      const pc = lo_ / hist.length * 100;                                              // = fourday_lookbook.py: earlier returns <= today / (count incl. today)
      m[i] = c.side === "bottom" ? +(pc <= c.pct) : +(pc >= 100 - c.pct);
    }
  } else if(c.kind === "weekday"){
    for(let i = 0; i < N; i++) m[i] = +c.days.includes(new Date(d[i] + "T00:00:00Z").getUTCDay());
  } else if(c.kind === "tdom"){
    const pos = qmMonthPos(d), P = c.side === "first" ? pos.first : pos.last;
    for(let i = 0; i < N; i++) m[i] = c.exact ? +(P[i] === c.n) : +(P[i] <= c.n);
  } else if(c.kind === "cycle"){
    // US presidential cycle by calendar year: year % 4 = 0 election (2024), 1 post-election (2025), 2 midterm (2026), 3 pre-election (2027)
    for(let i = 0; i < N; i++) m[i] = +c.days.includes(+d[i].slice(0, 4) % 4);
  } else if(c.kind === "month"){
    for(let i = 0; i < N; i++) m[i] = +c.days.includes(+d[i].slice(5, 7));
  } else if(c.kind === "earnings"){
    if(!S.earn) throw new Error(`No earnings history on file for ${S.tk || "this ticker"} (the top 400 US stocks by market cap are covered; add others to earnings_watch.txt).`);
    const E = new Set(S.earn.sessions); for(let i = 0; i < N; i++) m[i] = +E.has(d[i]);
  }
  return m;
}
// First session on which a condition can be judged at all (MA / lookback warm-up), so the window starts after it.
function qmDroughtQ(S, c){                        // 1 on each session whose close-to-close move is a 'big day' for a drought condition
  const cl = S.c, N = cl.length, q = new Uint8Array(N), PT = c.unit === "pts" || S.pts;
  for(let i = 1; i < N; i++){ if(!PT && !(cl[i - 1] > 0)) continue; const r = PT ? cl[i] - cl[i - 1] : (cl[i] / cl[i - 1] - 1) * 100;
    q[i] = c.side === "up" ? +(r >= c.pct) : c.side === "either" ? +(Math.abs(r) >= c.pct) : +(r <= -c.pct); }
  return q;
}
function qmDroughtCount(q){                        // sessions since the last big day: 0 on one, -1 before the first
  const N = q.length, cnt = new Int32Array(N).fill(-1); let last = -1;
  for(let i = 0; i < N; i++){ if(q[i]){ cnt[i] = 0; last = i; } else if(last >= 0) cnt[i] = i - last; }
  return cnt;
}
// each session's place in its calendar month: first[i] = 1 on the month's first session, last[i] = 1 on its last. The month in progress adds the
// weekdays still to come in it (exchange holidays aside), so the latest bar reads right live - Oct 30 2026 (a Friday) = 1 = the last trading day.
function qmMonthPos(d){
  const N = d.length, first = new Int16Array(N), last = new Int16Array(N); let s = 0, e = N - 1;
  for(let i = 0; i < N; i++){ if(i === 0 || d[i].slice(0, 7) !== d[i - 1].slice(0, 7)) s = i; first[i] = i - s + 1; }
  for(let i = N - 1; i >= 0; i--){ if(i === N - 1 || d[i].slice(0, 7) !== d[i + 1].slice(0, 7)) e = i; last[i] = e - i + 1; }
  const mo = d[N - 1].slice(0, 7), tt = new Date(d[N - 1] + "T00:00:00Z"); let extra = 0;
  for(;;){ tt.setUTCDate(tt.getUTCDate() + 1); if(tt.toISOString().slice(0, 7) !== mo) break; const wd = tt.getUTCDay(); if(wd > 0 && wd < 6) extra++; }
  for(let i = N - 1; i >= 0 && d[i].slice(0, 7) === mo; i--) last[i] += extra;
  return { first, last };
}
function qmPeriodKey(per){                        // calendar period id for an ISO date: week = its Monday, month = YYYY-MM, quarter = YYYY-Qn
  if(per === "month") return d => d.slice(0, 7);
  if(per === "quarter") return d => d.slice(0, 4) + "-Q" + (Math.floor((+d.slice(5, 7) - 1) / 3) + 1);
  return d => { const t = new Date(d + "T00:00:00Z"), wd = (t.getUTCDay() + 6) % 7; t.setUTCDate(t.getUTCDate() - wd); return t.toISOString().slice(0, 10); };
}
// STUDY REVIEW measurements (2026-11-03 Brad: "put the name of the month the decline occurred ... the measurement table to include each move as a
// % total ... a scatter plot as a good historic ref point"): what each episode actually measured - the signal day's move, the calendar period's move
// (and its label), the n-day move, and for a YTD giveback the gain going in, the YTD at the close and the share of the gain given back
function qmMeasure(spec, c, d, i, PTS, PE){
  const ch = (a, b) => b < 0 || !(PTS || c[b] > 0) ? null : PTS ? +(c[a] - c[b]).toFixed(4) : +((c[a] / c[b] - 1) * 100).toFixed(2);
  const m = { day: i > 0 ? ch(i, i - 1) : null };
  const pc = spec.conditions.find(x => ["period", "period_high", "ytd_giveback", "candle"].includes(x.kind) && x.per && x.per !== "day" && !x.lag);
  let prev = null;
  if(pc){ const ix = PE[pc.per] || (PE[pc.per] = qmPeriodEnds(d, pc.per, true)), k = ix.indexOf(i);
    m.per = pc.per; if(k > 0){ prev = ix[k - 1]; m.pr = ch(i, prev); } }
  const mv = spec.conditions.find(x => x.kind === "move" && x.n > 1 && !x.lag);
  if(mv && i - mv.n >= 0) m.mv = { n: mv.n, v: ch(i, i - mv.n) };
  const yg = spec.conditions.find(x => x.kind === "ytd_giveback" && !x.lag);
  if(yg && !PTS){ const j = yg.per === "day" ? i - 1 : prev, yr = +d[i].slice(0, 4); let y = i; while(y >= 0 && +d[y].slice(0, 4) >= yr) y--;
    if(j != null && j >= 0 && y >= 0 && c[y] > 0 && c[j] > c[y]){ const y0 = c[y];
      m.ytd_in = +((c[j] / y0 - 1) * 100).toFixed(2); m.ytd_out = +((c[i] / y0 - 1) * 100).toFixed(2); m.give = +((c[j] - c[i]) / (c[j] - y0) * 100).toFixed(1); } }
  const yr2 = spec.conditions.find(x => x.kind === "ytd_round" && !x.lag);
  if(yr2 && !PTS){ const yr = +d[i].slice(0, 4); let y = i; while(y >= 0 && +d[y].slice(0, 4) >= yr) y--;
    if(y >= 0 && c[y] > 0){ let pk = -Infinity, pd = null; for(let k = y + 1; k < i; k++){ const v = (c[k] / c[y] - 1) * 100; if(v > pk){ pk = v; pd = d[k]; } }
      m.ytd_peak = +pk.toFixed(2); m.ytd_peak_d = pd; m.ytd_now = +((c[i] / c[y] - 1) * 100).toFixed(2); } }
  return m;
}
// every COMPLETED calendar month in the window: [yyyy-mm, the month's move] - the calendar history the review reads (seasonality of the month and the next)
function qmMonthly(c, d, i0, i1, PTS){
  const ix = qmPeriodEnds(d, "month", false), out = [];
  for(let k = 1; k < ix.length; k++){ const i = ix[k], j = ix[k - 1]; if(i < i0 || i > i1 || !(PTS || c[j] > 0)) continue;
    out.push([d[i].slice(0, 7), PTS ? +(c[i] - c[j]).toFixed(4) : +((c[i] / c[j] - 1) * 100).toFixed(2)]); }
  return out;
}
function qmPeriodEnds(d, per, openEnd){          // indexes of the last session of each COMPLETED period (the last bar counts once the next business day starts a new period; openEnd = count it anyway)
  const pk = qmPeriodKey(per), N = d.length, key = d.map(pk), out = [];
  for(let i = 0; i < N; i++){
    let end = i + 1 < N ? key[i + 1] !== key[i] : false;
    if(i === N - 1){ const nx = new Date(d[i] + "T00:00:00Z"); do { nx.setUTCDate(nx.getUTCDate() + 1); } while(nx.getUTCDay() === 0 || nx.getUTCDay() === 6);
      end = !!openEnd || pk(nx.toISOString().slice(0, 10)) !== key[i]; }
    if(end) out.push(i);
  }
  return out;
}
function qcWarm(c){ if(c.kind === "drought") return 1; if(c.kind === "candle") return { day: 2, week: 6, month: 23 }[c.per] || 6; if(c.kind === "inside_run") return c.n + 2; if(c.kind === "period_high") return (c.n || 252) + ({ day: 1, week: 5, month: 21, quarter: 63 }[c.per] || 5); if(c.kind === "period") return { week: 6, month: 23, quarter: 66 }[c.per] || 6; if(c.kind === "ytd_giveback") return { day: 2, week: 6, month: 23 }[c.per] || 6; if(c.kind === "ret_rank") return (c.lag ? 1 : 0) + c.n + 503; return (c.lag ? 1 : 0) + (["ma_dist", "ma_cross"].includes(c.kind) ? c.n : ["new_high", "new_low", "move"].includes(c.kind) ? c.n : c.kind === "streak" ? c.n : c.kind === "cluster" ? c.n + 1 : 1); }   // excursion: 1
function qcMaskL(S, c){ const m = qcMask(S, c); if(!c.lag) return m; const o = new Uint8Array(m.length); for(let i = 1; i < m.length; i++) o[i] = m[i - 1]; return o; }
const QM_WIN = [["Full history", ""], ["Since 2011", "2011-01-01"], ["Nov 2021", "2021-11-01"], ["Apr 2023", "2023-04-01"], ["Oct 30 2023", "2023-10-30"],
                ["Election 2024", "2024-11-05"], ["Tariffs Apr 2025", "2025-04-02"], ["Q4 2025", "2025-10-01"], ["Iran War 2026", "2026-03-01"]];

// ---- EARNINGS HEDGE MODE (Brad 2026-10-20: "hedge my long 3000 shares of SPCX heading into today's earnings by selling some upside calls
// or call structures"). Overlays on LONG STOCK only: every short call is covered by the shares, every short put sits inside a put spread
// (no naked short options). Chain = CBOE's public delayed quotes (~15 min late, not a licensed feed); the event = web/data/earnings_calendar.json
// (earnings_export.py, nightly). Legs priced at MID, with the natural (sell the bid / buy the ask) beside it. Expiry P&L, intrinsic only.
// An analysis of structures for the person who knows the account - not advice; suitability and compliance stay with them.
async function qhChain(tk){
  const r = await fetch("https://cdn.cboe.com/api/global/delayed_quotes/options/" + encodeURIComponent(tk) + ".json", { headers:{ "user-agent":"Mozilla/5.0", "accept":"application/json" } });
  if(!r.ok) throw new Error("No listed options found for " + tk + " (CBOE " + r.status + ").");
  const j = await r.json(), D = j.data || {}, X = {};
  for(const o of D.options || []){
    const m = /^([A-Z.]+?)(\d{6})([CP])(\d{8})$/.exec(o.option || ""); if(!m) continue;
    const e = "20" + m[2].slice(0, 2) + "-" + m[2].slice(2, 4) + "-" + m[2].slice(4, 6), bid = +o.bid || 0, ask = +o.ask || 0;
    (X[e] = X[e] || { C:[], P:[] })[m[3]].push({ k:+m[4] / 1000, bid, ask, mid: ask > 0 ? (bid + ask) / 2 : 0, iv:+o.iv || null, delta:+o.delta || 0, oi:+o.open_interest || 0, vol:+o.volume || 0 });
  }
  for(const e in X){ X[e].C.sort((a, b) => a.k - b.k); X[e].P.sort((a, b) => a.k - b.k); }
  return { spot:+D.current_price || +D.close || 0, iv30:+D.iv30 || null, asof:String(D.last_trade_time || j.timestamp || ""), exps:X };
}
async function qhEarnings(tk){
  try { const r = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/earnings_calendar.json")); if(!r.ok) return null; const j = await r.json(); return (j.names || {})[tk] || null; }
  catch(e){ return null; }
}
function qhNextSession(iso){ const d = new Date(iso + "T12:00:00Z"); do d.setUTCDate(d.getUTCDate() + 1); while(d.getUTCDay() === 0 || d.getUTCDay() === 6); return d.toISOString().slice(0, 10); }
async function qhHedge(h){
  // share classes: Yahoo / the earnings calendar say BRK-B, CBOE says BRK.B
  const tk = String(h.ticker || "").toUpperCase().replace(/[^A-Z.\-]/g, "").replace(".", "-").slice(0, 10);
  if(!tk) throw new Error("Name the stock to hedge.");
  const sh = Math.max(100, Math.min(10000000, Math.round(+h.shares || 100))), n = Math.floor(sh / 100), notes = [];
  if(sh % 100) notes.push((sh % 100) + " shares are below a round lot and stay unhedged.");
  const [C, E] = await Promise.all([qhChain(tk.replace("-", ".")), qhEarnings(tk)]), S = C.spot;
  if(!(S > 0)) throw new Error("No stock price in the chain for " + tk + ".");
  const et = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" })), today = et.getFullYear() + "-" + String(et.getMonth() + 1).padStart(2, "0") + "-" + String(et.getDate()).padStart(2, "0");
  const open = et.getDay() > 0 && et.getDay() < 6 && et.getHours() * 60 + et.getMinutes() < 16 * 60;
  let ev = null;
  if(E && E.next){
    const w = E.next.when, react = w === "bmo" || w === "during" ? E.next.date : qhNextSession(E.next.date);
    ev = { date:E.next.date, when:w, react, eps_est:E.next.eps_est };
    if(w === "unknown") notes.push("The report time is not on file; treated as after the close (the reaction is the next session).");
  } else notes.push("No earnings date on file for " + tk + " - add it to earnings_watch.txt (read nightly). The nearest expiry is used.");
  const all = Object.keys(C.exps).sort().filter(e => e > today || (e === today && open));
  const exps = all.filter(e => !ev || e >= ev.react);
  if(!exps.length) throw new Error("No listed expiry after the event for " + tk + ".");
  const ex = h.expiry && exps.includes(h.expiry) ? h.expiry : exps[0], ch = C.exps[ex];
  // implied move = the ATM straddle at mid (a strike listed on both sides), as a fraction of the stock
  let atm = null;
  for(const c of ch.C){ const p = ch.P.find(x => x.k === c.k); if(p && c.mid > 0 && p.mid > 0 && (!atm || Math.abs(c.k - S) < Math.abs(atm.c.k - S))) atm = { c, p }; }
  if(!atm) throw new Error("No usable at-the-money quotes for " + tk + " " + ex + ".");
  const strad = atm.c.mid + atm.p.mid, IM = strad / S;
  const past = (E && E.past) || [], absd = past.map(x => Math.abs(x.day)), avgAbs = absd.length ? absd.reduce((a, b) => a + b, 0) / absd.length : null;
  // strike pickers: the listed strike nearest a target, short legs need a real bid
  const near = (arr, tgt, f) => { let b = null; for(const o of arr) if(f(o) && (!b || Math.abs(o.k - tgt) < Math.abs(b.k - tgt))) b = o; return b; };
  const sc = m => near(ch.C, S * (1 + m * IM), o => o.k > S && o.bid > 0);
  const leg = (t, q, o) => ({ t, q, k:o.k, o });
  const thin = o => o.oi < 50 || (o.mid > 0 && (o.ask - o.bid) / o.mid > 0.3);
  const lo = S * Math.max(0.05, 1 - 3 * IM), hi = S * (1 + 3 * IM), grid = Array.from({ length:61 }, (_, i) => lo + (hi - lo) * i / 60);
  const scen = [[-2, "−2× implied"], [-1, "−1× implied"], [-0.5, "−½×"], [0, "unchanged"], [0.5, "+½×"], [1, "+1× implied"], [2, "+2× implied"]].map(([m, l]) => ({ l, x:S * (1 + m * IM) }));
  if(past.length){
    const dn = past.reduce((a, b) => b.day < a.day ? b : a), up = past.reduce((a, b) => b.day > a.day ? b : a);
    if(dn.day < 0) scen.push({ l:"worst past (" + dn.session + ")", x:S * (1 + dn.day / 100) });
    if(up.day > 0) scen.push({ l:"best past (" + up.session + ")", x:S * (1 + up.day / 100) });
  }
  scen.sort((a, b) => a.x - b.x);
  const rem = sh - n * 100, out = [], seen = new Set();
  const mk = (id, group, name, legs, why) => {
    if(legs.some(l => !l.o)) return;
    const key = legs.map(l => l.t + l.q + l.k).join("|"); if(seen.has(key)) return; seen.add(key);
    const cr = legs.reduce((a, l) => a - l.q * l.o.mid, 0), nat = legs.reduce((a, l) => a + (l.q < 0 ? l.o.bid : -l.o.ask), 0);
    const ps = x => (x - S) + legs.reduce((a, l) => a + l.q * Math.max(0, l.t === "C" ? x - l.k : l.k - x), 0) + cr;
    const tot = x => Math.round(n * 100 * ps(x) + rem * (x - S));
    const shc = legs.filter(l => l.t === "C" && l.q < 0), lgc = legs.filter(l => l.t === "C" && l.q > 0), lgp = legs.filter(l => l.t === "P" && l.q > 0), shp = legs.filter(l => l.t === "P" && l.q < 0);
    const cap = shc.length ? shc[0].k : null, reopen = lgc.length ? lgc[0].k : null, floor = lgp.length ? lgp[0].k : null, gapP = shp.length ? shp[0].k : null;
    out.push({ id, group, name, why, legs:legs.map(l => ({ side:l.q < 0 ? "sell" : "buy", type:l.t === "C" ? "call" : "put", k:l.k, contracts:n, bid:l.o.bid, ask:l.o.ask, mid:+l.o.mid.toFixed(2),
                 delta:l.o.delta, iv:l.o.iv, oi:l.o.oi, thin:thin(l.o) })),
      credit:+cr.toFixed(2), natural:+nat.toFixed(2), credit_total:Math.round(cr * n * 100), natural_total:Math.round(nat * n * 100), credit_pct:+(cr / S * 100).toFixed(2),
      cap, cap_pct:cap ? +((cap / S - 1) * 100).toFixed(1) : null, reopen, reopen_pct:reopen ? +((reopen / S - 1) * 100).toFixed(1) : null,
      floor, floor_pct:floor ? +((floor / S - 1) * 100).toFixed(1) : null, gap_put:gapP, gap_put_pct:gapP ? +((gapP / S - 1) * 100).toFixed(1) : null,
      p_called:shc.length ? Math.round(Math.abs(shc[0].o.delta) * 100) : null, thin:legs.some(l => thin(l.o)),
      scen:scen.map(s => tot(s.x)), curve:grid.map(tot) });
  };
  // INCOME: covered calls at 0.75 / 1 / 1.5 / 2x the implied move (cap = the strike; downside cushion = the premium only)
  for(const m of [0.75, 1, 1.5, 2]){ const c = sc(m); if(c) mk("cc" + m, "income", "Covered call " + c.k, [leg("C", -1, c)], "Sell the " + c.k + " call (~" + m + "× the implied move). Keeps the stock to " + c.k + "; the premium is the only downside cushion."); }
  // SQUEEZE-SAFE: sell K1, buy K2 one implied move higher - the upside comes back above K2 if the report rips
  for(const m of [1, 1.5]){ const c1 = sc(m), c2 = c1 && near(ch.C, c1.k + S * IM, o => o.k > c1.k && o.ask > 0);
    if(c1 && c2) mk("cs" + m, "income", "Call-spread overwrite " + c1.k + "/" + c2.k, [leg("C", -1, c1), leg("C", 1, c2)], "Sell the " + c1.k + " call, buy the " + c2.k + " back: less premium than the covered call, but the shares participate again above " + c2.k + " if the report squeezes higher."); }
  // PROTECT: zero-cost collar (the put the call pays for), and a put-spread collar (protection from -1x to -2x, paid by the call)
  { const c = sc(1); if(c){ let p = null; for(const o of ch.P) if(o.k < S && o.ask > 0 && (!p || Math.abs(o.mid - c.mid) < Math.abs(p.mid - c.mid))) p = o;
      if(p) mk("zc", "protect", "Zero-cost collar " + p.k + "/" + c.k, [leg("C", -1, c), leg("P", 1, p)], "The " + c.k + " call pays for the " + p.k + " put: a floor at " + p.k + " for roughly nothing, the stock capped at " + c.k + ".");
      const p1 = near(ch.P, S * (1 - IM), o => o.k < S && o.ask > 0), p2 = p1 && near(ch.P, S * (1 - 2 * IM), o => o.k < p1.k && o.bid > 0);
      if(p1 && p2) mk("psc", "protect", "Put-spread collar " + p2.k + "/" + p1.k + "/" + c.k, [leg("C", -1, c), leg("P", 1, p1), leg("P", -1, p2)], "Sell the " + c.k + " call, buy the " + p1.k + "/" + p2.k + " put spread: protected from " + p1.k + " down to " + p2.k + " (a covered spread, no naked put), losses resume below " + p2.k + "."); } }
  { const c = sc(1.5); if(c){ const p = near(ch.P, S * (1 - IM), o => o.k < S && o.ask > 0);
      if(p) mk("wc", "protect", "Wide collar " + p.k + "/" + c.k, [leg("C", -1, c), leg("P", 1, p)], "A put one implied move down paid (partly) by a call 1.5× the move up - more upside room, a net debit if the put costs more."); } }
  if(!out.length) throw new Error("The " + ex + " chain has no out-of-the-money calls with a bid - nothing to sell.");
  const unh = { scen:scen.map(s => Math.round(sh * (s.x - S))), curve:grid.map(x => Math.round(sh * (x - S))) };
  let read = "Options price a move of ±" + (IM * 100).toFixed(1) + "% ($" + strad.toFixed(2) + " straddle at " + atm.c.k + ") through " + ex + ".";
  if(avgAbs != null) read += " " + tk + "'s last " + absd.length + " report" + (absd.length > 1 ? "s" : "") + " moved " + avgAbs.toFixed(1) + "% on average (biggest " + Math.max(...absd).toFixed(1) + "%)" +
    (absd.length < 4 ? " - too few to lean on." : IM * 100 > avgAbs * 1.15 ? " - the market prices MORE than it has delivered, which favors selling premium." : IM * 100 < avgAbs * 0.85 ? " - the market prices LESS than it has delivered; sold calls are cheap insurance against a squeeze, not rich income." : " - priced about in line with history.");
  if(ev && ex > qhNextSession(ev.react)) notes.push("The " + ex + " expiry runs past the reaction session, so its straddle includes non-event days - the event move is a bit less than shown.");
  return { mode:"hedge", ticker:tk, shares:sh, contracts:n, spot:S, asof:C.asof, iv30:C.iv30, event:ev, past, expiry:ex, expiries:exps.slice(0, 6), implied_move:+(IM * 100).toFixed(2), straddle:+strad.toFixed(2), atm_k:atm.c.k,
           avg_abs_move:avgAbs != null ? +avgAbs.toFixed(2) : null, read, scen:scen.map(s => ({ l:s.l, x:+s.x.toFixed(2), pct:+((s.x / S - 1) * 100).toFixed(1) })), grid:grid.map(x => +x.toFixed(2)),
           unhedged:unh, structures:out, notes,
           study: notScoredStudy("An earnings hedge prices option structures. It is not a daily episode study."),
           caveat:"CBOE delayed quotes (~15 min), not a licensed feed. Mid prices; fills are usually worse - the natural column is sell-the-bid / buy-the-ask. Expiry P&L only (no early assignment, dividends or taxes). An analysis of structures, not advice: suitability, the client's tax lots and compliance review stay with the advisor." };
}
// hedge intent in a plain-English question: a hedge word and a long position (shares) or an earnings mention
function qhIntent(q){
  const lo = q.toLowerCase();
  if(!/\b(hedge|hedging|collar|covered calls?|overwrite|over-write|protect|sell(?:ing)? (?:some |a few )?(?:upside |otm |out[- ]of[- ]the[- ]money )?(?:calls?|call (?:spreads?|structures?)))\b/.test(lo)) return null;
  const s = /(\d[\d,]*(?:\.\d+)?)\s*(k)?\s*(?:shares|shs|sh\b)/i.exec(q);
  if(!s && !/earnings|report/.test(lo)) return null;
  const shares = s ? Math.round(parseFloat(s[1].replace(/,/g, "")) * (s[2] ? 1000 : 1)) : 100;
  const STOP = new Set(["I","A","OTM","ATM","ITM","IV","ETF","EPS","USD","THE","AND","OR","MY","SPX"]);
  const t = (q.match(/\b[A-Z][A-Z.]{0,5}(?:-[A-Z])?\b/g) || []).find(w => !STOP.has(w));
  return { ticker:t || "", shares, defaulted_shares:!s };
}

// ---- OPTION STRUCTURE MODE (Brad 2026-11-11, ORCL +9%: "what is a good option structure given the forward return history to take advantage of
// impending moves over the next 30 days ... build this type of language into the Query Machine"). After a daily stock / ETF answer, price a fixed
// menu of DEFINED-RISK structures on the delayed CBOE chain at the expiry nearest the horizon (skipping expiries that hold the next report), and
// score each one against every past episode's forward return to that expiry (expiry payoff at the natural price: buy the ask, sell the bid).
// House rules kept: no naked short options; a directional structure FITS only when the horizon to that expiry passes the house test (odds or payoff)
// in its direction; volatility structures (straddle / strangle / iron fly / condor) have no house test for size of move, so they are research only;
// fails = no trade, no size. Display + research only: nothing is sized or sent from here (the brief does that).
const QS_HOL = new Set(["2026-01-01","2026-01-19","2026-02-16","2026-04-03","2026-05-25","2026-06-19","2026-07-03","2026-09-07","2026-11-26","2026-12-25",
  "2027-01-01","2027-01-18","2027-02-15","2027-03-26","2027-05-31","2027-06-18","2027-07-05","2027-09-06","2027-11-25","2027-12-24",
  "2028-01-17","2028-02-21","2028-04-14","2028-05-29","2028-06-19","2028-07-04","2028-09-04","2028-11-23","2028-12-25"]);
function qsSessions(from, to){
  const d = new Date(from + "T12:00:00Z"), e = new Date(to + "T12:00:00Z"); let n = 0;
  for(;;){ d.setUTCDate(d.getUTCDate() + 1); if(d > e) break; const w = d.getUTCDay(), s = d.toISOString().slice(0, 10); if(w > 0 && w < 6 && !QS_HOL.has(s)) n++; }
  return n;
}
const qsTw = d => d >= "2026-01-01" ? 10 : d >= "2025-04-01" ? 8 : d >= "2023-04-01" ? 6 : 1;       // the house time weights (tw_model)
const QS_FOCUS = "2023-10-30";
function qsIntent(q){
  return /\b(?:options?)\s+(?:structures?|trades?|strateg\w*|plays?|positions?|ideas?|spreads?)\b|\b(?:what|which|best|good|right)\s+(?:kind\s+of\s+)?(?:options?|structures?)\b|\bstructures?\b|\bstraddles?\b|\bstrangles?\b|\b(?:call|put|debit|credit|vertical)\s+spreads?\b|\biron\s+(?:fly|butterfly|condor)\b|\bvia\s+options\b|\bwith\s+options\b|\busing\s+options\b/i.test(String(q || ""));
}
// the house test's direction at h: tested -> the odds lean; payoff pass -> the payoff direction
function qsDir(x){ if(!x) return null; if(x.tested) return x.lean === "up" || x.lean === "down" ? x.lean : null; if(x.pays && x.pay) return x.pay.dir || null; return null; }
// target horizon: what the question named, else the strongest PASSING horizon, else 21
function qsTarget(spec, R){
  if(spec.featured) return +spec.featured;
  let best = null;
  for(const h of spec.horizons){ const x = R.truth[h]; if(!x || !(x.tested || x.pays)) continue; const p = x.tested ? x.p : x.pay.p; if(!best || p < best.p) best = { h, p }; }
  return best ? best.h : 21;
}
// chain + expiry choice (no scoring yet: the scoring needs the forward return to the expiry, which may need a re-run with that horizon)
async function qsPrep(spec, R, opt){
  const tk = String(spec.ticker).toUpperCase().replace(".", "-");
  const [C, E] = await Promise.all([qhChain(tk.replace("-", ".")), qhEarnings(tk)]);
  if(!(C.spot > 0)) throw new Error("No stock price in the CBOE chain for " + tk + ".");
  const et = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" })), today = et.getFullYear() + "-" + String(et.getMonth() + 1).padStart(2, "0") + "-" + String(et.getDate()).padStart(2, "0");
  const open = et.getDay() > 0 && et.getDay() < 6 && et.getHours() * 60 + et.getMinutes() < 16 * 60;
  // the signal close = R.now.date; sessions to expiry are counted from it (today's forming bar = the signal when the market is open)
  const from = R.now.date || today;
  let ev = null;
  if(E && E.next && E.next.date >= today){ const w = E.next.when; ev = { date:E.next.date, when:w, react: w === "bmo" || w === "during" ? E.next.date : qhNextSession(E.next.date) }; }
  const exps = Object.keys(C.exps).sort().filter(e => e > today || (e === today && open)).map(e => ({ e, h:qsSessions(from, e), earn:!!(ev && e >= ev.react) }))
                 .filter(x => x.h >= 3 && x.h <= 130 && C.exps[x.e].C.length && C.exps[x.e].P.length);
  if(!exps.length) throw new Error("No listed expiry 3-130 sessions out for " + tk + ".");
  const H = Math.max(3, Math.min(130, +opt.h || qsTarget(spec, R)));
  let pick = opt.expiry ? exps.find(x => x.e === opt.expiry) : null, why = pick ? "the expiry chosen" : "";
  if(!pick){
    const clean = exps.filter(x => !x.earn && x.h >= Math.max(3, Math.round(0.6 * H)) && x.h <= Math.round(1.5 * H));
    const byGap = a => a.slice().sort((x, y) => Math.abs(x.h - H) - Math.abs(y.h - H) || x.h - y.h)[0];
    if(clean.length){ pick = byGap(clean); why = "the listed expiry nearest " + H + " sessions" + (ev && exps.some(x => x.earn && Math.abs(x.h - H) < Math.abs(pick.h - H)) ? " that ends before the " + ev.date + " report" : ""); }
    else { pick = byGap(exps); why = "the listed expiry nearest " + H + " sessions" + (pick.earn ? " (no expiry near it ends before the " + ev.date + " report)" : ""); }
  }
  return { C, ev, today, from, H, exps, pick, why, live:open && R.now.date === today };
}
function qsBuild(spec, R, P){
  const { C, ev, H, exps, pick, why } = P, h = pick.h, ex = pick.e, ch = C.exps[ex], S = C.spot, notes = [];
  const near = (arr, tgt, f) => { let b = null; for(const o of arr) if(f(o) && (!b || Math.abs(o.k - tgt) < Math.abs(b.k - tgt))) b = o; return b; };
  const buy = o => o && o.ask > 0, sell = o => o && o.bid > 0;
  const ac = near(ch.C, S, buy), ap = ac && ch.P.find(p => p.k === ac.k && buy(p));
  const atm = ac && ap ? ac.k : null;
  const Cn = (pct, f) => near(ch.C, S * (1 + pct), f || buy), Pn = (pct, f) => near(ch.P, S * (1 + pct), f || buy);
  const Cs = (pct) => near(ch.C, S * (1 + pct), sell), Ps = (pct) => near(ch.P, S * (1 + pct), sell);
  const at = (arr, k, f) => arr.find(o => o.k === k && f(o));
  const L = (t, q, o) => o ? { t, q, k:o.k, o } : null;
  const defs = [];
  const add = (id, group, bias, name, legs, why) => defs.push({ id, group, bias, name, legs, why });
  if(atm){
    const c0 = at(ch.C, atm, buy), p0 = at(ch.P, atm, buy);
    add("lc", "Bullish", "up", "Long call " + atm, [L("C", 1, c0)], "Unlimited upside; the whole premium is at risk.");
    for(const w of [0.08, 0.12, 0.16]){ const k2 = Cs(w); if(k2 && k2.k > atm) add("cs" + w * 100, "Bullish", "up", "Call spread " + atm + "/" + k2.k, [L("C", 1, c0), L("C", -1, k2)], "Debit; pays the move up to " + k2.k + " (+" + ((k2.k / S - 1) * 100).toFixed(0) + "%)."); }
    { const s1 = Ps(-0.04), l1 = s1 && near(ch.P, s1.k - 0.12 * S, o => buy(o) && o.k < s1.k); if(s1 && l1) add("bp", "Bullish", "up", "Bull put spread " + l1.k + "/" + s1.k, [L("P", -1, s1), L("P", 1, l1)], "Credit; keeps it if the stock holds above " + s1.k + "."); }
    add("lp", "Bearish", "down", "Long put " + atm, [L("P", 1, p0)], "The whole premium is at risk.");
    for(const w of [0.08, 0.12, 0.16]){ const k2 = Ps(-w); if(k2 && k2.k < atm) add("ps" + w * 100, "Bearish", "down", "Put spread " + atm + "/" + k2.k, [L("P", 1, p0), L("P", -1, k2)], "Debit; pays the move down to " + k2.k + " (" + ((k2.k / S - 1) * 100).toFixed(0) + "%)."); }
    { const s1 = Cs(0.04), l1 = s1 && near(ch.C, s1.k + 0.12 * S, o => buy(o) && o.k > s1.k); if(s1 && l1) add("bc", "Bearish", "down", "Bear call spread " + s1.k + "/" + l1.k, [L("C", -1, s1), L("C", 1, l1)], "Credit; keeps it if the stock stays below " + s1.k + "."); }
    add("st", "Long volatility", "vol+", "Long straddle " + atm, [L("C", 1, c0), L("P", 1, p0)], "Pays a move either way past the premium.");
    { const p = Pn(-0.08), c = Cn(0.08); if(p && c && p.k < atm && c.k > atm) add("sg", "Long volatility", "vol+", "Long strangle " + p.k + "/" + c.k, [L("P", 1, p), L("C", 1, c)], "Cheaper than the straddle; needs a bigger move."); }
    { const sc = at(ch.C, atm, sell), sp = at(ch.P, atm, sell), lc = near(ch.C, atm + 0.12 * S, o => buy(o) && o.k > atm), lp = near(ch.P, atm - 0.12 * S, o => buy(o) && o.k < atm);
      if(sc && sp && lc && lp) add("if", "Short volatility", "vol-", "Iron fly " + lp.k + "/" + atm + "/" + lc.k, [L("P", 1, lp), L("P", -1, sp), L("C", -1, sc), L("C", 1, lc)], "Credit; pays if the stock stays near " + atm + "."); }
    { const sp = Ps(-0.08), sc = Cs(0.08), lp = sp && near(ch.P, S * 0.84, o => buy(o) && o.k < sp.k), lc = sc && near(ch.C, S * 1.16, o => buy(o) && o.k > sc.k);
      if(sp && sc && lp && lc && sp.k < atm && sc.k > atm) add("ic", "Short volatility", "vol-", "Iron condor " + lp.k + "/" + sp.k + "/" + sc.k + "/" + lc.k, [L("P", 1, lp), L("P", -1, sp), L("C", -1, sc), L("C", 1, lc)], "Credit; pays if the stock stays between " + sp.k + " and " + sc.k + "."); }
  }
  if(!defs.length) throw new Error("The " + ex + " chain has no usable at-the-money quotes for " + spec.ticker + ".");
  // outcomes: one per episode, episodes spaced more than h sessions apart (like the house test), forward return to the expiry horizon
  const all = (R.episodes || []).filter(e => e.fwd && e.fwd[h] != null).sort((a, b) => a.start < b.start ? -1 : 1);
  const obs = []; let lastD = null;
  for(const e of all){ if(lastD && qsSessions(lastD, e.start) <= h) continue; obs.push({ d:e.start, r:e.fwd[h] }); lastD = e.start; }
  if(obs.length < 3) throw new Error("Fewer than 3 past episodes have a " + h + "-session return - nothing to score the structures on.");
  const IM = ac && ap ? (ac.mid + ap.mid) / S : null, absr = obs.map(o => Math.abs(o.r)).sort((a, b) => a - b);
  const past = IM ? Math.round(100 * absr.filter(a => a > IM * 100).length / absr.length) : null, medAbs = absr[absr.length >> 1];
  const x = R.truth[h], dir = qsDir(x), pass = !!(x && (x.tested || x.pays)), route = x && x.tested ? "odds" : x && x.pays ? "payoff" : null;
  const st = arr => {
    if(!arr.length) return { n:0 };
    const v = arr.map(a => a.ror), n = v.length, w = arr.map(a => qsTw(a.d)), sw = w.reduce((a, b) => a + b, 0);
    const avg = v.reduce((a, b) => a + b, 0) / n, sd = n > 1 ? Math.sqrt(v.reduce((a, b) => a + (b - avg) ** 2, 0) / (n - 1)) : 0, srt = v.slice().sort((a, b) => a - b);
    const z = sd > 0 ? avg / (sd / Math.sqrt(n)) : 0;
    return { n, win:+(100 * v.filter(a => a > 0).length / n).toFixed(0), avg:+avg.toFixed(1), med:+srt[n >> 1].toFixed(1), worst:+srt[0].toFixed(0), best:+srt[n - 1].toFixed(0),
             tw_win:+(100 * arr.reduce((a, o, i) => a + (o.ror > 0 ? w[i] : 0), 0) / sw).toFixed(0), tw_avg:+(arr.reduce((a, o, i) => a + o.ror * w[i], 0) / sw).toFixed(1),
             p:+(0.5 * qsErfc(z / Math.SQRT2)).toFixed(3) };
  };
  const rows = [];
  for(const D of defs){
    if(D.legs.some(l => !l)) continue;
    const key = D.legs.map(l => l.t + l.q + l.k).join("|"); if(rows.some(r => r.key === key)) continue;
    const nat = D.legs.reduce((a, l) => a + l.q * (l.q > 0 ? l.o.ask : l.o.bid), 0), mid = D.legs.reduce((a, l) => a + l.q * l.o.mid, 0);
    const pay = P0 => D.legs.reduce((a, l) => a + l.q * Math.max(0, l.t === "C" ? P0 - l.k : l.k - P0), 0);
    const kinks = [0, ...D.legs.map(l => l.k), 3 * S], pl = kinks.map(P0 => pay(P0) - nat);
    const risk = Math.max(0, -Math.min(...pl)), netC = D.legs.filter(l => l.t === "C").reduce((a, l) => a + l.q, 0);
    if(!(risk > 0)) continue;
    const maxg = netC > 0 ? null : Math.max(...pl);
    const res = obs.map(o => ({ d:o.d, ror:(pay(S * (1 + o.r / 100)) - nat) / risk * 100 }));
    const full = st(res), rec = st(res.filter(a => a.d >= QS_FOCUS));
    const fits = (D.bias === "up" || D.bias === "down") && pass && dir === D.bias && R.now.on;
    const why_not = D.bias === "vol+" || D.bias === "vol-" ? "no house test for the size of a move: research only"
      : !R.now.on ? "the signal is not on today"
      : !pass ? "the " + h + "-session horizon fails the house test"
      : dir !== D.bias ? "the test points " + dir + ", this structure bets " + D.bias : null;
    const thin = D.legs.some(l => l.o.oi < 50 || (l.o.mid > 0 && (l.o.ask - l.o.bid) / l.o.mid > 0.3));
    rows.push({ key, id:D.id, group:D.group, bias:D.bias, name:D.name, why:D.why, legs:D.legs.map(l => ({ side:l.q > 0 ? "buy" : "sell", type:l.t === "C" ? "call" : "put", k:l.k, bid:l.o.bid, ask:l.o.ask, mid:+l.o.mid.toFixed(2), iv:l.o.iv, oi:l.o.oi })),
                natural:+nat.toFixed(2), mid:+mid.toFixed(2), risk:+risk.toFixed(2), max_gain:maxg == null ? null : +maxg.toFixed(2), risk_pct:+(risk / S * 100).toFixed(1),
                full, recent:rec, fits, why_not, thin });
  }
  rows.forEach(r => delete r.key);
  const fit = rows.filter(r => r.fits && r.full.avg > 0 && r.full.tw_avg > 0).sort((a, b) => b.full.tw_avg - a.full.tw_avg);
  const best = fit[0] || null, top = rows.slice().sort((a, b) => b.full.tw_avg - a.full.tw_avg)[0];
  const tk = spec.ticker, xs = x && x.up != null && x.bup != null ? `${x.up.toFixed(0)}% up vs ${x.bup.toFixed(0)}% normally (p ${(+x.p).toFixed(2)})${x.pay ? ", median " + (+x.pay.med).toFixed(1) + "% vs " + (+x.pay.cmp).toFixed(1) + "% (payoff p " + (+x.pay.p).toFixed(3) + ")" : ""}` : "no read";
  let verdict;
  if(!R.now.on) verdict = `The signal is not on today, so nothing here is a trade: the table shows what each structure would have paid after past signals.`;
  else if(!pass) verdict = `No trade: the ${h}-session horizon to ${ex} fails the house test (${xs}). The table is research only.`;
  else if(best) verdict = `Best fit: ${best.name} (${ex}), ${best.natural >= 0 ? "debit" : "credit"} ${Math.abs(best.natural).toFixed(2)} at the natural, risk ${best.risk.toFixed(2)} a share. Past episodes: wins ${best.full.win}%, average ${best.full.avg > 0 ? "+" : ""}${best.full.avg}% on risk (time-weighted ${best.full.tw_avg > 0 ? "+" : ""}${best.full.tw_avg}%). The ${h}-session horizon passes on ${route} ${dir} (${xs}).`;
  else verdict = `The ${h}-session horizon passes on ${route} ${dir} (${xs}), but no ${dir === "up" ? "bullish" : "bearish"} structure here has paid on this record at today's prices: no trade.`;
  let read = IM ? `Options price a move of about ±${(IM * 100).toFixed(1)}% to ${ex} (the ${atm} straddle at mid, ${h} sessions). After this signal ${tk} moved more than that ${past}% of the time (median move ${medAbs.toFixed(1)}%, ${obs.length} episodes): ` +
     (past >= 60 ? "it has outrun the priced move - long volatility has been cheap." : past <= 40 ? "options price more than it delivered - premium has been rich." : "options price it about fairly.") : "";
  if(top && top !== best && top.full.tw_avg > 0 && !top.fits) notes.push(`${top.name} has the best record here (${top.full.tw_avg > 0 ? "+" : ""}${top.full.tw_avg}% time-weighted on risk) but does not fit: ${top.why_not}.`);
  if(pick.earn) notes.push(`The ${ex} expiry holds the ${ev.date} report (${ev.when}); past episodes mostly did not, so the record understates the event risk - and the option prices include it.`);
  else if(ev && ev.react > ex) notes.push(`Ends before the ${ev.date} report (${ev.when}).`);
  if(Math.abs(h - H) > 3) notes.push(`The question's horizon is about ${H} sessions; this expiry is ${h} sessions out, and the house test is judged at ${h}.`);
  if(P.live && R.now.on) notes.push("Today's session is still open: the signal is judged on the price so far and may not hold at the close.");
  if(rows.some(r => r.thin)) notes.push("Rows marked thin have a leg with open interest under 50 or a bid/ask wider than 30% of mid: real fills will be worse.");
  return { mode:"structures", ticker:tk, spot:S, asof:C.asof, iv30:C.iv30, expiry:ex, h, target_h:H, why, expiries:exps.slice(0, 12), event:ev,
           implied_move:IM ? +(IM * 100).toFixed(2) : null, atm_k:atm, moved_past:past, med_abs:+medAbs.toFixed(2), n:obs.length,
           n_recent:obs.filter(o => o.d >= QS_FOCUS).length, test:{ h, pass, route, dir, up:x ? x.up : null, bup:x ? x.bup : null, p:x ? x.p : null, pay_p:x && x.pay ? x.pay.p : null },
           rows, best:best ? best.id : null, verdict, read, notes,
           caveat:"CBOE delayed quotes (~15 min), not a licensed feed. Expiry payoff at the natural price (buy the ask, sell the bid), intrinsic only - no early exit, no house exit ladder, no assignment, dividends or taxes. Each past episode = the stock's return from the signal close over the same number of sessions as today's expiry, applied to today's price and today's option prices. Episodes spaced more than that horizon apart, like the house test. Time-weighted = the house weights (2026+ x10, Apr 2025 x8, Apr 2023 x6, earlier x1). The p beside the average is a display-only t-test. Research, not advice; size comes from the trading brief (Brier band, option risk capped at 0.75% of NAV)." };
}
function qsErfc(x){ const z = Math.abs(x), t = 1 / (1 + 0.5 * z), r = t * Math.exp(-z * z - 1.26551223 + t * (1.00002368 + t * (0.37409196 + t * (0.09678418 + t * (-0.18628806 + t * (0.27886807 + t * (-1.13520398 + t * (1.48851587 + t * (-0.82215223 + t * 0.17087277))))))))); return x >= 0 ? r : 2 - r; }
// run the answer with structures attached: re-runs qcRun with the expiry's horizon when the spec does not already carry it
async function qsAttach(spec, R, opt){
  if(R.kind !== "single" || R.units === "pts") throw new Error("Option structures are available for US stocks and ETFs only (not futures, ratios, spreads or indexes).");
  const P = await qsPrep(spec, R, opt || {});
  let R2 = R;
  if(!(R.spec.horizons || []).includes(P.pick.h)){
    let hz = [...new Set([...(R.spec.horizons || []), P.pick.h])].sort((a, b) => a - b);
    while(hz.length > 8){ const drop = hz.filter(k => k !== P.pick.h && k !== R.spec.featured).sort((a, b) => Math.abs(b - P.pick.h) - Math.abs(a - P.pick.h))[0]; hz = hz.filter(k => k !== drop); }
    const s2 = qcClean(Object.assign(JSON.parse(JSON.stringify(R.spec)), { horizons:hz }));
    R2 = await qcRun(s2); R2.reader = R.reader;
  }
  R2.structures = qsBuild(R2.spec, R2, P);
  return R2;
}

// ---- POOLED EARNINGS PANEL (Brad 2026-10-21, DHR) - one name has a handful of reports; the same question across every TOP-400 earnings
// session since 2019 (web/data/earnings_reactions.json, earnings_export.py nightly). Each row = one report: gap, close vs prior close, close vs
// open, close in range, forward returns from the reaction close and the same minus SPY. The TEST runs on the SPY-relative return (earnings
// seasons bunch many names into the same weeks, so the market's own move would otherwise count many times); raw returns are shown beside it.
// Normal = EVERY earnings session in the panel. Distinct names and report weeks are reported - events in one week are not independent.
const QE_TICKER = "EARN400";
let QE_CACHE = null;
async function qePanel(){
  if(QE_CACHE && Date.now() - QE_CACHE.at < 3600e3) return QE_CACHE.j;
  const r = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/earnings_reactions.json"));
  if(!r.ok) throw new Error("The pooled earnings panel is not built yet (earnings_export.py).");
  const j = await r.json(); QE_CACHE = { at: Date.now(), j }; return j;
}
async function qePooled(spec){
  const P = await qePanel(), C = P.cols, N = C.t.length, HZ = P.horizons;
  const ok = ["earnings", "gap", "move", "close_open", "day_range", "weekday", "month"];
  const bad = spec.conditions.find(c => !ok.includes(c.kind) || c.lag || (c.kind === "move" && c.n !== 1));
  if(bad) throw new Error(`"${qcLabel(bad)}" is not available across the top 400 - the pooled panel knows each report day's gap, close, close vs open, close in range and calendar. Ask it about one name instead.`);
  const r2 = v => v == null ? null : Math.round(v * 100) / 100, pct = (a, f) => a.length ? a.filter(f).length / a.length * 100 : null;
  const test = (c, i) => {
    const g = C.gap[i], dy = C.day[i], oc = C.oc[i], ps = C.pos[i], d = C.d[i];
    if(c.kind === "earnings") return true;
    if(c.kind === "gap"){ if(g == null) return false; return c.side === "up" ? g >= c.pct && (c.max == null || g <= c.max) : g <= -c.pct && (c.max == null || g >= -c.max); }
    if(c.kind === "move"){ if(dy == null) return false; const lo = c.unit === "pts" ? null : dy; return c.side === "up" ? (c.pct > 0 ? lo >= c.pct : lo > 0) && (c.max == null || lo <= c.max) : (c.pct > 0 ? lo <= -c.pct : lo < 0) && (c.max == null || lo >= -c.max); }
    if(c.kind === "close_open"){ if(oc == null) return false; return c.side === "below" ? (c.pct > 0 ? oc <= -c.pct : oc < 0) : (c.pct > 0 ? oc >= c.pct : oc > 0); }
    if(c.kind === "day_range"){ if(ps == null) return false; return c.side === "top" ? ps >= 100 - c.pct : ps <= c.pct; }
    if(c.kind === "weekday") return c.days.includes(new Date(d + "T00:00:00Z").getUTCDay());
    if(c.kind === "month") return c.days.includes(+d.slice(5, 7));
    return false;
  };
  const calK = spec.conditions.filter(c => c.kind === "weekday" || c.kind === "month");
  const sig = [], base = [];
  for(let i = 0; i < N; i++){
    if(spec.start && C.d[i] < spec.start) continue; if(spec.end && C.d[i] > spec.end) continue;
    if(calK.every(c => test(c, i))) base.push(i);
    if(spec.conditions.every(c => test(c, i))) sig.push(i);
  }
  const H = spec.horizons.filter(h => HZ.includes(h)).length ? spec.horizons.filter(h => HZ.includes(h)) : HZ.slice(1);
  const wk = d => { const t = new Date(d + "T00:00:00Z"); t.setUTCDate(t.getUTCDate() - ((t.getUTCDay() + 6) % 7)); return t.toISOString().slice(0, 10); };
  const truth = {};
  for(const h of H){
    const F = C["f" + h], X = C["x" + h];
    const s = sig.filter(i => X[i] != null), b = base.filter(i => X[i] != null);
    const sx = s.map(i => X[i]), bx = b.map(i => X[i]), sf = s.map(i => F[i]), bf = b.map(i => F[i]);
    const n = s.length, ups = sx.filter(v => v > 0).length, up = n ? ups / n * 100 : null, bup = pct(bx, v => v > 0);
    const p = n && bup != null ? binomP(ups, n, bup / 100) : 1, diff = up == null ? null : up - bup;
    const verdict = n < ENG.MIN_EP ? "Too few events" : (Math.abs(diff) < ENG.EDGE_PTS || p >= ENG.P_MAX) ? "No edge versus normal" : diff > 0 ? "Beats the market" : "Lags the market";
    truth[h] = { n, names: new Set(s.map(i => C.t[i])).size, weeks: new Set(s.map(i => wk(C.d[i]))).size, up: r2(up), bup: r2(bup), diff: r2(diff), p: Math.round(p * 1e4) / 1e4, verdict,
                 med: n ? r2(median(sx)) : null, bmed: bx.length ? r2(median(bx)) : null, raw_up: r2(pct(sf, v => v > 0)), raw_bup: r2(pct(bf, v => v > 0)),
                 raw_med: n ? r2(median(sf)) : null, raw_bmed: bf.length ? r2(median(bf)) : null, base_n: b.length,
                 ...qmLean(n, diff, p, n ? median(sx) : null, bx.length ? median(bx) : null) };
  }
  const fh = H.includes(21) ? 21 : H[Math.floor(H.length / 2)], X = C["x" + fh];
  const years = {};
  for(const i of sig){ const y = C.d[i].slice(0, 4); (years[y] = years[y] || { y, n: 0, xs: [] }).n++; if(X[i] != null) years[y].xs.push(X[i]); }
  const ylist = Object.values(years).sort((a, b) => a.y < b.y ? -1 : 1).map(o => ({ y: o.y, n: o.n, scored: o.xs.length, up: r2(pct(o.xs, v => v > 0)), med: o.xs.length ? r2(median(o.xs)) : null }));
  const last = C.d.reduce((a, b) => a > b ? a : b, "");
  const ev = i => ({ t: C.t[i], sector: (P.sector || {})[C.t[i]] || "", d: C.d[i], when: C.w[i], gap: C.gap[i], day: C.day[i], oc: C.oc[i], pos: C.pos[i],
                     f: Object.fromEntries(HZ.map(h => [h, C["f" + h][i]])), x: Object.fromEntries(HZ.map(h => [h, C["x" + h][i]])) });
  const sigSorted = sig.slice().sort((a, b) => C.d[a] < C.d[b] ? 1 : -1);
  const topWeek = (() => { const m = {}; for(const i of sig){ const w = wk(C.d[i]); m[w] = (m[w] || 0) + 1; } const e = Object.entries(m).sort((a, b) => b[1] - a[1])[0]; return e ? { week: e[0], n: e[1] } : null; })();
  return { mode: "pooled", ticker: QE_TICKER, spec, built: P.built, panel: { n: N, names: P.names, first: C.d.reduce((a, b) => a < b ? a : b, "9999"), last },
           desc: "Top-400 US stocks on an earnings session: " + (spec.conditions.filter(c => c.kind !== "earnings").map(qcLabel).join(", and ") || "every report"),
           n: { events: sig.length, names: new Set(sig.map(i => C.t[i])).size, weeks: new Set(sig.map(i => wk(C.d[i]))).size, base: base.length, top_week: topWeek },
           horizons: H, featured: fh, truth, years: ylist, events: sigSorted.slice(0, 80).map(ev), live: sigSorted.filter(i => C.d[i] === last).map(ev),
           day: { n: sig.length, oc_med: r2(median(sig.map(i => C.oc[i]).filter(v => v != null))), base_oc_med: r2(median(base.map(i => C.oc[i]).filter(v => v != null))) },
           notes: spec.notes || [],
           study: notScoredStudy("A pooled earnings panel mixes many companies. The Honest check scores one series at a time."),
           base_note: `Normal = every earnings session in the panel${calK.length ? " in the same months / weekdays" : ""} (${base.length.toLocaleString()} reports, ${P.names} names, ${C.d.reduce((a, b) => a < b ? a : b, "9999")} to ${last}). ` +
             "The test is on the return MINUS SPY over the same days; raw returns are shown beside it. Survivorship: today's top 400, so names that fell out of it since 2019 are missing." };
}

// ---- INTRADAY mode (Brad 2026-10-29: "QQQ is lower by at least -1.3% after 3 hours of trading, show the rest of the session ... and a days
// forward as well"). Panel web/data/intraday/<T>.json (intraday_panel.py: IBKR 30-min RTH bars since 2020, price at every half-hour checkpoint,
// prior close, running high/low, adjusted closes +1/+2/+5/+10/+21 sessions). Signal = the move at a checkpoint vs the prior close (or the open).
// Base = every full session in the same window. Truth test = the house rule (ENG) on checkpoint -> close; days forward use signals spaced > h.
const QI_CPS = ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00", "15:30", "16:00"];
const QI_WORDS = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, half: 0.5 };
function qiIntent(q){
  const s = String(q || "").replace(/[−–—]/g, "-"), lo = s.toLowerCase();
  let mins = null, m;
  if((m = lo.match(/after\s+(?:the\s+)?(?:first\s+)?(\d+(?:\.\d+)?|one|two|three|four|five|six|half)\s*(?:an?\s+)?(?:hours?|hrs?)\b/))) mins = 570 + 60 * (QI_WORDS[m[1]] != null ? QI_WORDS[m[1]] : +m[1]);
  else if(/after\s+(?:the\s+)?first\s+hour/.test(lo)) mins = 630;
  else if(/after\s+(?:the\s+)?first\s+(?:half[- ]hour|30\s*min)/.test(lo)) mins = 600;
  else if((m = lo.match(/(\d+)\s*min(?:ute)?s?\s+(?:into|after)\s+(?:the\s+)?(?:open|session|trading)/))) mins = 570 + +m[1];
  else if(/\b(?:at|by)\s+(?:noon|midday|lunch)|\bat\s+mid-?day\b|\bmidday\b/.test(lo)) mins = 720;
  else if((m = lo.match(/\b(?:at|by|as of|through|thru|into|until|till)\s+(\d{1,2})(?::(\d{2}))\s*(am|pm|a\.m\.|p\.m\.)?(?!\s*%)/) || lo.match(/\b(?:at|by|as of|through|thru|into|until|till)\s+(\d{1,2})()\s*(am|pm|a\.m\.|p\.m\.)(?!\s*%)/))){
    let h = +m[1]; const mm = +(m[2] || 0), ap = (m[3] || "").replace(/\./g, "");
    if(ap === "pm" && h < 12) h += 12; if(!ap && h < 9) h += 12;
    mins = h * 60 + mm;
  }
  if(mins == null) return null;
  mins = Math.floor(mins / 30) * 30;                                  // half-hour checkpoints: 12:45 reads as 12:30
  if(mins < 600 || mins > 930) return null;
  const at = String(Math.floor(mins / 60)).padStart(2, "0") + ":" + String(mins % 60).padStart(2, "0");
  // DISTANCE FROM THE SESSION HIGH / LOW (2026-11-02 Brad: "SMH is lower by at least -1.5% on the session through 3pm est and is also at least
  // -3.5% lower than the session high"): the checkpoint price vs the running high (low) of the session so far. Read and removed first, so the
  // move reader below takes the day's change, not this phrase.
  let lo2 = lo, offhi = null, offlo = null;
  const HX = "(?:the\\s+|its\\s+|today'?s\\s+)?(?:session|day'?s?|intraday|daily|intra-?day)?\\s*";
  const oh = lo2.match(new RegExp("(?:at\\s+least\\s+|more\\s+than\\s+|over\\s+)?-?(\\d+(?:\\.\\d+)?)\\s*%\\s*(?:or\\s+more\\s+)?(?:lower|below|off|under|down)\\s+(?:than\\s+|from\\s+)?" + HX + "highs?\\b"))
          || lo2.match(new RegExp("(?:lower|below|off|under|down)\\s+(?:than\\s+|from\\s+)?" + HX + "highs?\\s+(?:by\\s+)?(?:at\\s+least\\s+|more\\s+than\\s+|over\\s+)?-?(\\d+(?:\\.\\d+)?)\\s*%"));
  if(oh){ offhi = +oh[1]; lo2 = lo2.replace(oh[0], " "); }
  const ol = lo2.match(new RegExp("(?:at\\s+least\\s+|more\\s+than\\s+|over\\s+)?\\+?(\\d+(?:\\.\\d+)?)\\s*%\\s*(?:or\\s+more\\s+)?(?:higher|above|off|over|up)\\s+(?:than\\s+|from\\s+)?" + HX + "lows?\\b"))
          || lo2.match(new RegExp("(?:higher|above|off|over|up)\\s+(?:than\\s+|from\\s+)?" + HX + "lows?\\s+(?:by\\s+)?(?:at\\s+least\\s+|more\\s+than\\s+|over\\s+)?\\+?(\\d+(?:\\.\\d+)?)\\s*%"));
  if(ol){ offlo = +ol[1]; lo2 = lo2.replace(ol[0], " "); }
  const mv = lo2.match(/(lower|down|off|fallen|falling|fell|drop(?:ped|ping|s)?|declin\w*|loss|negative|higher|up|gain\w*|ris(?:en|ing)|rall\w*|positive)\b[^%\d-]{0,24}?(-?\d+(?:\.\d+)?)\s*%/)
          || lo2.match(/(-?\d+(?:\.\d+)?)\s*%\s*(lower|down|higher|up)/);
  if(!mv) return null;
  let word, num;
  if(/^-?\d/.test(mv[1])){ num = +mv[1]; word = mv[2]; } else { word = mv[1]; num = +mv[2]; }
  const side = /lower|down|off|fall|fell|drop|declin|loss|negative/.test(word) || num < 0 ? "down" : "up";
  const tk = qmTicker(qlParse(q).ticker, lo);
  return { ticker: tk, at, side, pct: Math.abs(num), ref: /from\s+(?:the\s+)?open|vs\.?\s+(?:the\s+)?open|below\s+(?:the\s+)?open|above\s+(?:the\s+)?open/.test(lo2) ? "open" : "pc",
           start: null, offhi, offlo };
}
async function qiPanel(tk){
  const r = await QM_ENV.ASSETS.fetch(new Request(QM_ORIGIN + "/data/intraday/" + encodeURIComponent(tk) + ".json"));
  return r.ok ? await r.json() : null;
}
async function qiToday(tk){
  // IBKR FIRST (2026-11-02 Brad: "we need to use IBKR for this - YHOO is too late for intraday usage"): intraday_live.py on the trading machine
  // writes each panel ticker's 1-min IBKR read into D1 qi_live every 2 min during the session (src carries how many minutes behind it is).
  // Yahoo 30-min is the fallback only when that row is missing or not today's, and says so.
  try {
    const db = QM_ENV && QM_ENV.CLIENTS_DB;
    if(db && db.prepare){
      const row = await db.prepare("SELECT js FROM qi_live WHERE t = ?1").bind(tk).first();
      if(row && row.js){ const x = JSON.parse(row.js); if(x.d === qmTradeDate(Date.now())) return x; }
    }
  } catch(e){ /* table not created yet / D1 unbound -> Yahoo */ }
  const y = await qiTodayYahoo(tk);
  if(y) y.src = "Yahoo 30-min (delayed ~15 min) - the IBKR live feed (intraday_live.py) has no row for today";
  return y;
}
async function qiTodayYahoo(tk){                                     // fallback: today's half-hour path from Yahoo (delayed)
  try {
    const r = await fetch("https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(tk) + "?range=5d&interval=30m",
      { headers:{ "User-Agent":"Mozilla/5.0" }, cf:{ cacheTtl:120, cacheEverything:true } });
    if(!r.ok) return null;
    const res = (await r.json()).chart.result[0], q = res.indicators.quote[0], today = qmTradeDate(Date.now()), pts = {};
    let open = null, pc = res.meta.chartPreviousClose, rh = null, rl = null; const hi = {}, lo = {};
    const days = {};
    res.timestamp.forEach((t, i) => { const d = qmTradeDate(t * 1000); (days[d] = days[d] || []).push(i); });
    const ds = Object.keys(days).sort(); if(!ds.includes(today)) return null;
    const prev = ds[ds.indexOf(today) - 1]; if(prev){ const ix = days[prev]; for(let k = ix.length - 1; k >= 0; k--) if(q.close[ix[k]] != null){ pc = q.close[ix[k]]; break; } }
    for(const i of days[today]){
      const et = new Date(res.timestamp[i] * 1000 + 30 * 60e3).toLocaleTimeString("en-US", { timeZone:"America/New_York", hour12:false, hour:"2-digit", minute:"2-digit" });
      if(open == null && q.open[i] != null) open = q.open[i];
      if(q.high[i] != null) rh = rh == null ? q.high[i] : Math.max(rh, q.high[i]);
      if(q.low[i] != null) rl = rl == null ? q.low[i] : Math.min(rl, q.low[i]);
      if(q.close[i] != null && QI_CPS.includes(et)){ pts[et] = q.close[i]; hi[et] = rh; lo[et] = rl; }
    }
    return { d: today, pc, open, pts, hi, lo, src: "Yahoo 30-min (delayed ~15 min)" };
  } catch(e){ return null; }
}
async function qiRun(spec){
  const P = await qiPanel(spec.ticker);
  if(!P) throw new Error(`No intraday panel for ${spec.ticker} yet. Built so far: QQQ, SPY, IWM, DIA, SMH, XLK, XLF, XLE, TLT, GLD (intraday_panel.py adds more).`);
  const k0 = P.cps.indexOf(spec.at); if(k0 < 0) throw new Error("Checkpoints are the half hours from 10:00 to 15:30.");
  const N = P.d.length, kc = P.cps.length - 1, r2 = v => v == null || !Number.isFinite(v) ? null : Math.round(v * 100) / 100;
  const pct = (a, f) => a.length ? a.filter(f).length / a.length * 100 : null;
  const move = i => { const ref = spec.ref === "open" ? P.o[i] : P.pc[i], x = P.cp[i][k0]; return ref && x != null ? (x / ref - 1) * 100 : null; };
  const hit = v => v != null && (spec.side === "down" ? v <= -spec.pct : v >= spec.pct);
  // off the session high / low at the checkpoint (running high / low from the open through the checkpoint bar)
  const offH = i => P.hi[i][k0] && P.cp[i][k0] != null ? (P.cp[i][k0] / P.hi[i][k0] - 1) * 100 : null, offL = i => P.lo[i][k0] && P.cp[i][k0] != null ? (P.cp[i][k0] / P.lo[i][k0] - 1) * 100 : null;
  const extraOK = i => (spec.offhi == null || (offH(i) != null && offH(i) <= -spec.offhi)) && (spec.offlo == null || (offL(i) != null && offL(i) >= spec.offlo));
  const full = i => P.last[i] === "16:00" && P.cp[i][k0] != null && P.cp[i][kc] != null;
  const win = (i, st) => !st || P.d[i] >= st;
  const restOf = i => (P.cp[i][kc] / P.cp[i][k0] - 1) * 100;
  const test = (s, b, f) => {                                         // up-rate of f over signal days s vs base days b + the house verdict
    const sx = s.map(f).filter(v => v != null && Number.isFinite(v)), bx = b.map(f).filter(v => v != null && Number.isFinite(v));
    const n = sx.length, ups = sx.filter(v => v > 0).length, up = n ? ups / n * 100 : null, bup = pct(bx, v => v > 0);
    const p = n && bup != null ? binomP(ups, n, bup / 100) : 1, diff = up == null ? null : up - bup;
    return { n, up: r2(up), bup: r2(bup), diff: r2(diff), p: Math.round(p * 1e4) / 1e4, med: n ? r2(median(sx)) : null, bmed: bx.length ? r2(median(bx)) : null,
             p25: n ? r2(pctile(sx, 25)) : null, p75: n ? r2(pctile(sx, 75)) : null, base_n: bx.length,
             verdict: n < ENG.MIN_EP ? "Too few events" : (Math.abs(diff) < ENG.EDGE_PTS || p >= ENG.P_MAX) ? "No edge versus normal" : diff > 0 ? "Finishes higher than normal" : "Finishes lower than normal",
             ...qmLean(n, diff, p, n ? median(sx) : null, bx.length ? median(bx) : null) };
  };
  const sel = st => { const s = [], b = []; for(let i = 0; i < N; i++){ if(!full(i) || !win(i, st)) continue; b.push(i); if(hit(move(i)) && extraOK(i)) s.push(i); } return { s, b }; };
  const { s: sig, b: base } = sel(spec.start);
  const spaced = (ix, h) => { const o = []; let last = -1e9; for(const i of ix){ if(i - last > h){ o.push(i); last = i; } } return o; };
  const rest = P.cps.slice(k0 + 1).map((t, j) => { const k = k0 + 1 + j, f = i => (P.cp[i][k] / P.cp[i][k0] - 1) * 100; const x = test(sig, base, f); return { t, n: x.n, med: x.med, up: x.up, bmed: x.bmed, bup: x.bup }; });
  const close = test(sig, base, restOf);
  // AFTER the checkpoint = the half-hour BARS after it (bh / bl). FIX 2026-11-02: these read the RUNNING high / low (hi / lo), which carry the
  // morning in - the 'best bounce' after a 12:30 drop was really the session high (the open), overstating it. Old panels without bars: no read.
  const BAR = Array.isArray(P.bh) && Array.isArray(P.bl);
  const aft = (A, i, f) => { const v = (A[i] || []).slice(k0 + 1).filter(x => x != null); return v.length ? (f(...v) / P.cp[i][k0] - 1) * 100 : null; };
  const lowAfter = BAR ? sig.map(i => aft(P.bl, i, Math.min)).filter(v => v != null) : [];
  const highAfter = BAR ? sig.map(i => aft(P.bh, i, Math.max)).filter(v => v != null) : [];
  const fwd = [1, 2, 5, 10].map(h => {
    const F = P["f" + h], s = spaced(sig, h).filter(i => F[i] != null), b = base.filter(i => F[i] != null);
    const x = test(s, b, i => F[i]), ent = s.map(i => ((1 + restOf(i) / 100) * (1 + F[i] / 100) - 1) * 100);
    return { h, ...x, entry_up: r2(pct(ent, v => v > 0)), entry_med: ent.length ? r2(median(ent)) : null };
  });
  const regimes = QM_WIN.filter(w => !w[1] || w[1] >= "2020-01-01" || w[0] === "Full history").map(([lab, st]) => {
    const { s, b } = sel(st || spec.start); const x = test(s, b, restOf); return { label: lab === "Full history" ? "Full panel (2020+)" : lab, start: st || P.d[0], ...x };
  }).filter((w, i, a) => a.findIndex(z => z.label === w.label) === i);
  const xs = P.cps.slice(k0);
  const pathOf = i => xs.map((t, j) => r2((P.cp[i][k0 + j] / P.cp[i][k0] - 1) * 100));
  const medPath = ix => xs.map((t, j) => r2(median(ix.map(i => (P.cp[i][k0 + j] / P.cp[i][k0] - 1) * 100).filter(Number.isFinite))));
  const recent = sig.slice().reverse();
  const T = await qiToday(spec.ticker);
  let today = null;
  if(T && T.pts[spec.at] != null){
    const ref = spec.ref === "open" ? T.open : T.pc, mv = (T.pts[spec.at] / ref - 1) * 100;
    const toh = T.hi && T.hi[spec.at] ? (T.pts[spec.at] / T.hi[spec.at] - 1) * 100 : null, tol = T.lo && T.lo[spec.at] ? (T.pts[spec.at] / T.lo[spec.at] - 1) * 100 : null;
    const xok = (spec.offhi == null || (toh != null && toh <= -spec.offhi)) && (spec.offlo == null || (tol != null && tol >= spec.offlo));
    today = { d: T.d, mv: r2(mv), off_hi: r2(toh), off_lo: r2(tol), met: hit(mv) && xok, at_px: T.pts[spec.at], ref_px: ref, path: xs.map(t => T.pts[t] != null ? r2((T.pts[t] / T.pts[spec.at] - 1) * 100) : null), src: T.src };
  } else if(T) today = { d: T.d, pending: true, src: T.src };
  const refTxt = spec.ref === "open" ? "the open" : "the prior close";
  return { mode: "intraday", ticker: spec.ticker, spec, built: P.asof, source: P.source,
           desc: `${spec.ticker} ${spec.side === "down" ? "down" : "up"} at least ${spec.pct}% from ${refTxt} at ${spec.at} ET` +
                 (spec.offhi != null ? `, and at least ${spec.offhi}% below its session high` : "") + (spec.offlo != null ? `, and at least ${spec.offlo}% above its session low` : ""),
           panel: { n: N, first: P.d[0], last: P.d[N - 1] }, n: { events: sig.length, base: base.length, recent30: sig.filter(i => i >= N - 30).length },
           rest, close, ext: BAR ? { low_med: r2(median(lowAfter)), low_p10: r2(pctile(lowAfter, 10)), high_med: r2(median(highAfter)), high_p90: r2(pctile(highAfter, 90)), from: "bars after the checkpoint" }
                                : { low_med: null, low_p10: null, high_med: null, high_p90: null, from: "panel without bar highs / lows - rebuild with intraday_panel.py --full" },
           fwd, regimes, paths: { x: xs, ev: recent.slice(0, 60).map(i => ({ d: P.d[i], y: pathOf(i) })), med: medPath(sig), bmed: medPath(base) },
           events: recent.slice(0, 80).map(i => ({ d: P.d[i], mv: r2(move(i)), off_hi: r2(offH(i)), rest: r2(restOf(i)), lo: BAR ? r2(aft(P.bl, i, Math.min)) : null,
                                                  f1: P.f1[i], f5: P.f5[i], f10: P.f10[i] })),
           today, notes: [],
           study: notScoredStudy("An intraday checkpoint uses half-hour bars. The Honest check scores daily episodes."),
           base_note: `Normal = every full session ${spec.start ? "since " + spec.start : "in the panel"} (${base.length.toLocaleString()} sessions, ${P.d[0]} to ${P.d[N - 1]}), measured over the same window. ` +
             `Rest of the session runs from the ${spec.at} price (the close of the 30-min bar ending then) to the 16:00 close; half-days are left out. Days forward run from the signal day's close (adjusted daily closes); ` +
             `"from the entry" compounds the ${spec.at} -> close leg in. Forward reads use signal days more than h sessions apart. IBKR 30-min bars since 2020 (post-COVID).` };
}

// PAYOFF TEST (Brad 2026-11-09, XLI up 3% below its 200-day: "add the payoff test as a second way to pass"). The hit-rate test asks how often price finished
// higher; on a name that rises two-thirds of the time anyway it cannot see a signal whose gains are simply larger. This asks whether the signal's MEDIAN return
// beats random dates drawn from the same condition: n non-overlapping dates (> h sessions apart, like the signal's own episodes), two-sided as the binomial is,
// seeded from the question so the same study always returns the same p. No minimum sample (Brad 2026-11-09); the brief's Brier shrinkage still sizes thin evidence down.
function qmSeed(t){ let h = 2166136261; for(let i = 0; i < t.length; i++){ h ^= t.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; }
function qcPayoff(obs, idx, val, h, seed){
  const n = obs.length, m = idx.length;
  if(!n || m < 2 * n) return null;                                  // the signal is most of its own comparison: nothing to compare with
  // a signal that fires on most days leaves no room for n fresh non-overlapping dates: the test cannot be run, and retrying burned the worker's CPU (503, SPY above its 50-day)
  if(n * (2 * h + 1) > 0.6 * (idx[m - 1] - idx[0] + 1)) return null;
  const SIMS = Math.max(400, Math.min(2000, Math.floor(8e6 / (n * (2 * h + 1)))));
  let a = seed >>> 0;
  const rnd = () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const off = idx[0], span = idx[m - 1] - off + 1, mark = new Int32Array(span), buf = new Float64Array(n), sims = new Float64Array(SIMS);
  const med = b => { b.sort(); const k = b.length >> 1; return b.length % 2 ? b[k] : (b[k - 1] + b[k]) / 2; };
  let short = 0;
  for(let s = 1; s <= SIMS; s++){
    let got = 0, tries = 0; const lim = 40 * n + 200;
    while(got < n && tries++ < lim){
      const j = Math.floor(rnd() * m), at = idx[j] - off;
      if(mark[at] === s) continue;
      buf[got++] = val[j];
      for(let q = Math.max(0, at - h), e = Math.min(span - 1, at + h); q <= e; q++) mark[q] = s;
    }
    if(got < n){ short++; while(got < n) buf[got++] = val[Math.floor(rnd() * m)]; }   // the pool cannot hold n non-overlapping dates: top up (reported)
    sims[s - 1] = med(buf);
  }
  const o = median(obs); let hi = 0, lo = 0;
  for(let s = 0; s < SIMS; s++){ if(sims[s] >= o) hi++; if(sims[s] <= o) lo++; }
  const cmp = med(sims.slice()), p = Math.min(1, 2 * (Math.min(hi, lo) + 1) / (SIMS + 1));
  const dir = o > cmp ? "up" : o < cmp ? "down" : "flat";
  return { n, med: o, cmp, p, dir, pass: p < ENG.P_MAX && ((dir === "up" && o > 0) || (dir === "down" && o < 0)), sims: SIMS, pool: m, short };
}
async function qcRun(spec, S0){
  const S = S0 || await ySeries(spec.ticker);
  const PTS = !!S.pts;
  if(PTS){                                                         // calendar spread: point changes, closes only
    const bad = spec.conditions.find(x => ["gap", "excursion", "day_range", "close_open", "peer_rsi", "ytd_giveback", "ytd_round", "candle"].includes(x.kind));
    if(bad) throw new Error(`"${qcLabel(bad)}" is not available for calendar spreads: IBKR's spread opens, highs and lows are thin-market prints, so spreads are tested on closes only (moves, MA distance, highs/lows, streaks, return rank, calendar).`);
    spec.conditions.forEach(x => { if(["move", "cluster", "period", "ret_rank", "ma_dist"].includes(x.kind)) x.unit = "pts"; });
  }
  if(spec.conditions.some(x => x.kind === "peer_rsi") && !S.peer){ S.peer = await qmPeer(spec.ticker); S.tk = spec.ticker; }
  if(spec.conditions.some(x => x.kind === "earnings") && !S.earn){ S.earn = await qmEarnSess(spec.ticker); S.tk = spec.ticker; }
  const c = S.c, d = S.d, N = c.length;
  if(N < 60) throw new Error(`${spec.ticker}: only ${N} sessions of history.`);
  for(const x of spec.conditions) if(x.kind === "drought" && !x.n){        // no length given: test at TODAY's run (resolved before anything runs)
    const cn = qmDroughtCount(qmDroughtQ(S, x));
    // today's UNFINISHED session is itself a big day (it may not close there): test the run it would end, the count through yesterday
    const et0 = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" })), td0 = et0.getFullYear() + "-" + String(et0.getMonth() + 1).padStart(2, "0") + "-" + String(et0.getDate()).padStart(2, "0");
    const open0 = et0.getDay() >= 1 && et0.getDay() <= 5 && et0.getHours() < 16 && d[N - 1] === td0;
    const now = cn[N - 1] === 0 && open0 && N > 1 && cn[N - 2] > 0 ? cn[N - 2] : cn[N - 1];
    if(!(now > 0)) throw new Error(`${spec.ticker}'s latest session is itself a ${x.pct}% ${x.side === "either" ? "move" : x.side + " day"} - give the run a length (for example 100 sessions).`);
    x.n = now; x.n_today = 1;
    (spec.notes = spec.notes || []).push(`No run length given, so it is tested at TODAY's run: ${now} sessions since the last ${x.pct}% ${x.side === "either" ? "move" : x.side + " day"} (change the number to test another length).`);
  }
  const masks = spec.conditions.map(x => qcMaskL(S, x));
  const sig = new Uint8Array(N); for(let i = 0; i < N; i++) sig[i] = masks.every(m => m[i]) ? 1 : 0;
  // CALENDAR-SLICE BASELINE (2026-10-19): when the question names months / weekdays, 'normal' = sessions in those same months / weekdays, so ordinary
  // seasonality (Q4 drift, Mondays) cannot pass for an edge. Questions without a calendar condition are unchanged (every session).
  // A question made ONLY of calendar filters (a seasonal window: "SPY over the last 5 trading days of December") is compared with EVERY session -
  // its own slice would be the signal itself (2026-11-02: it read 'no difference' by construction)
  const CALK = ["weekday", "month", "tdom", "earnings"], earnOn = spec.conditions.some(x => x.kind === "earnings" && !x.lag);
  const cal = new Uint8Array(N).fill(1), calOn = spec.conditions.some(x => CALK.includes(x.kind)) && spec.conditions.some(x => !CALK.includes(x.kind));
  if(calOn) spec.conditions.forEach((x, k) => { if(CALK.includes(x.kind)) for(let i = 0; i < N; i++) if(!masks[k][i]) cal[i] = 0; });
  // a peer-RSI condition can only be judged once its percentile exists: start the window (and the base rate) there, not at the price history's start
  let peerFirst = 0;
  for(const x of spec.conditions) if(x.kind === "peer_rsi"){ const pa = qmPeerAligned(S, x.n); if(pa){ const arr = x.basis === "level" ? pa.v : x.basis === "pctile_full" ? pa.pf : pa.p21;
    const k = arr.findIndex(v => v != null); if(k > peerFirst) peerFirst = k; } }
  const first = Math.min(N - 1, Math.max(...spec.conditions.map(qcWarm), peerFirst));
  let i0 = first; if(spec.start){ while(i0 < N && d[i0] < spec.start) i0++; }
  let i1 = N - 1; if(spec.end){ while(i1 >= 0 && d[i1] > spec.end) i1--; }
  // TODAY'S UNFINISHED SESSION (2026-10-19): while the US market is open the last Yahoo bar is a partial day - it can say whether the signal is on
  // today (now.on), but it is never counted in any statistic (its 'close' is just the last trade)
  { const et = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" })), td = et.getFullYear() + "-" + String(et.getMonth() + 1).padStart(2, "0") + "-" + String(et.getDate()).padStart(2, "0");
    if(et.getDay() >= 1 && et.getDay() <= 5 && et.getHours() < 16 && d[N - 1] === td && i1 === N - 1) i1 = N - 2; }
  if(i0 > i1) throw new Error("No sessions in that date window (after the warm-up the conditions need).");
  const O = spec.entry === "open" ? S.o : null;
  if(spec.entry === "open" && !O) throw new Error("Entry at the open needs open prices.");
  const ent = i => O ? O[i] : c[i];                                 // entry price: the signal day's open, or its close
  const fwd = PTS ? (i, h) => i + h < N ? Math.round((c[i + h] - c[i]) * 1e4) / 1e4 : null
                  : (i, h) => i + h < N && ent(i) > 0 ? Math.round((c[i + h] / ent(i) - 1) * 1e4) / 100 : null;
  const H = spec.horizons;
  const episodes = (lo, hi) => {
    const out = []; let cur = null, lastSig = -1e9;
    for(let i = lo; i <= hi; i++){
      if(!sig[i]) continue;
      if(cur && i - lastSig <= spec.gap){ cur.days++; cur.endI = i; }
      else { cur = { i, days: 1, endI: i }; out.push(cur); }
      lastSig = i;
    }
    return out;
  };
  const range = (lo, hi) => { const a = []; for(let i = lo; i <= hi; i++) a.push(i); return a; };
  const block = idx => Object.fromEntries(H.map(h => [h, qlStats(idx.map(i => fwd(i, h)))]));
  const win = range(i0, i1), sigDays = win.filter(i => sig[i]);
  const epW = episodes(i0, i1), epF = episodes(first, N - 1);
  // the payoff test's comparison: the same STATE (MA distance, peer RSI) without the trigger, so a stock is not credited just for being beaten down.
  // A question that is only state conditions, or only calendar, has no trigger to strip: it compares with the same sessions as the hit-rate test.
  const PAY_STATE = ["ma_dist", "peer_rsi"], payTrig = spec.conditions.some(x => !PAY_STATE.includes(x.kind) && !CALK.includes(x.kind) && x.kind !== "cycle");
  const payK = payTrig ? spec.conditions.map((x, k) => k).filter(k => PAY_STATE.includes(spec.conditions[k].kind)) : [];
  const payVs = payK.length ? payK.map(k => qcLabel(spec.conditions[k])).join(" and ") : calOn ? "the same calendar sessions" : "every session";
  // truth test per horizon (the Test-an-Idea rule)
  const truth = {};
  for(const h of H){
    const ev = []; let last = -1e9;
    for(const i of sigDays) if(i - last > h){ if(i + h < N) ev.push(i); last = i; }
    const fr = ev.map(i => fwd(i, h)), base = win.filter(i => i + h < N && cal[i]).map(i => fwd(i, h));
    const n = fr.length, ups = fr.filter(v => v > 0).length, up = n ? ups / n * 100 : null;
    const bup = base.length ? base.filter(v => v > 0).length / base.length * 100 : null;
    const p = n && bup != null ? binomP(ups, n, bup / 100) : 1, diff = up == null ? null : up - bup;
    const verdict = n < ENG.MIN_EP ? "Too few episodes" : (Math.abs(diff) < ENG.EDGE_PTS || p >= ENG.P_MAX) ? "No edge versus normal" : diff > 0 ? "Upside edge" : "Downside edge";
    const r2 = v => v == null ? null : Math.round(v * 100) / 100;
    truth[h] = { n, up: r2(up), bup: r2(bup), diff: r2(diff), p: Math.round(p * 1e4) / 1e4, verdict, med: n ? r2(median(fr)) : null, bmed: base.length ? r2(median(base)) : null,
                 ...qmLean(n, diff, p, n ? median(fr) : null, base.length ? median(base) : null) };
    const payI = [], payV = [];
    for(const i of win){ if(i + h >= N || !cal[i] || !payK.every(k => masks[k][i])) continue; const v = fwd(i, h); if(v != null){ payI.push(i); payV.push(v); } }
    const pr = n ? qcPayoff(fr.filter(v => v != null), payI, payV, h, qmSeed(`${spec.ticker}|${h}|${n}|${spec.start || ""}|${spec.end || ""}`)) : null;
    if(pr){
      const payOk = pr.pass && n >= ENG.MIN_EP;
      truth[h].pay = { n: pr.n, med: r2(pr.med), cmp: r2(pr.cmp), p: Math.round(pr.p * 1e4) / 1e4, dir: pr.dir, pass: pr.pass, sims: pr.sims, pool: pr.pool, short: pr.short, vs: payVs };
      truth[h].pays = payOk;
      if(payOk && !truth[h].tested){ truth[h].lean = pr.dir; truth[h].read = `Payoff edge: ${pr.dir === "up" ? "larger gains" : "larger losses"} than the same condition (${n} episode${n === 1 ? "" : "s"})`; }
    }
    // THE ODDS OF A BIG MOVE (Brad 2026-11-10: "the probability of a significant directional movements for the reader"): finishing higher says nothing about how far. A big move = at least
    // the size of the largest quarter of the name's ordinary moves over this span, the SAME size up and down (a bottom-quarter cut on a rising market is only a small loss). Display only.
    { const bv = base.filter(v => v != null), fv = fr.filter(v => v != null), m = fv.length;
      if(m && bv.length){ const ab = bv.map(Math.abs).sort((a, b) => a - b), T = ab[Math.min(ab.length - 1, Math.floor(0.75 * ab.length))], cnt = (a, f) => a.filter(f).length;
        const ku = cnt(fv, v => v >= T), kd = cnt(fv, v => v <= -T), bu = cnt(bv, v => v >= T) / bv.length, bd = cnt(bv, v => v <= -T) / bv.length, rp = v => Math.round(v * 1e4) / 1e4;
        truth[h].big = { n: m, T: r2(T), up: r2(ku / m * 100), dn: r2(kd / m * 100), either: r2((ku + kd) / m * 100), bup: r2(bu * 100), bdn: r2(bd * 100), beither: r2((bu + bd) * 100),
                         p_up: rp(binomP(ku, m, bu)), p_dn: rp(binomP(kd, m, bd)), p_either: rp(binomP(ku + kd, m, bu + bd)) }; } }
  }
  // WHAT EACH PIECE ADDS (2026-10-30 Brad: the Query Machine's job is keeping ideas that only LOOK like they work out of the P&L). With 2+
  // conditions, re-run the same test with each one dropped: if the rest already shows the read, the dropped condition is decoration. 'add' =
  // the full signal's hit rate against the reduced signal's (rough: the full set is a subset of the reduced one).
  const parts = [];
  const nonCal = spec.conditions.map((x, k) => k).filter(k => !CALK.includes(spec.conditions[k].kind));
  if(spec.conditions.length >= 2 && nonCal.length >= 2) for(const k of nonCal){
    const sk = new Uint8Array(N); for(let i = 0; i < N; i++) sk[i] = masks.every((m, j) => j === k || m[i]) ? 1 : 0;
    const sd = win.filter(i => sk[i]), hh = {}, add = {};
    for(const h of H){
      const ev = []; let last = -1e9;
      for(const i of sd) if(i - last > h){ if(i + h < N) ev.push(i); last = i; }
      const fr = ev.map(i => fwd(i, h)), n = fr.length, ups = fr.filter(v => v > 0).length, tt = truth[h], bup = tt.bup;
      const up = n ? ups / n * 100 : null, p = n && bup != null ? binomP(ups, n, bup / 100) : 1, diff = up == null || bup == null ? null : up - bup, r2 = v => v == null ? null : Math.round(v * 100) / 100;
      hh[h] = { n, up: r2(up), bup, diff: r2(diff), p: Math.round(p * 1e4) / 1e4, med: n ? r2(median(fr)) : null, tested: diff != null && Math.abs(diff) >= ENG.EDGE_PTS && p < ENG.P_MAX };
      const fu = tt.n ? Math.round(tt.up / 100 * tt.n) : 0, pa = tt.n && up != null ? binomP(fu, tt.n, Math.min(Math.max(up / 100, 1e-6), 1 - 1e-6)) : 1, da = tt.up == null || up == null ? null : tt.up - up;
      add[h] = { d: r2(da), p: Math.round(pa * 1e4) / 1e4, real: da != null && Math.abs(da) >= ENG.EDGE_PTS && pa < ENG.P_MAX };
    }
    parts.push({ drop: qcLabel(spec.conditions[k]), keep: spec.conditions.filter((x, j) => j !== k).map(qcLabel), h: hh, add });
  }
  // THE PERIOD IN PROGRESS (2026-10-30): a calendar-period condition only fires once its week / month / quarter is over; judge the current one as
  // if it closed at the latest print, so the page can say 'this month qualifies so far' (or which piece is missing)
  let forming = null;
  const pc0 = spec.conditions.find(x => x.kind === "period_high" || x.kind === "period" || (x.kind === "candle" && x.per !== "day"));
  if(pc0){
    const S2 = Object.assign({}, S, { openEnd: true }), fm = spec.conditions.map(x => qcMaskL(S2, x)), ends = qmPeriodEnds(d, pc0.per);
    const et = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" })), td = et.getFullYear() + "-" + String(et.getMonth() + 1).padStart(2, "0") + "-" + String(et.getDate()).padStart(2, "0");
    forming = { per: pc0.per, date: d[N - 1], ends_today: ends.length > 0 && ends[ends.length - 1] === N - 1, unfinished: et.getDay() >= 1 && et.getDay() <= 5 && et.getHours() < 16 && d[N - 1] === td,
                on: fm.every(m => m[N - 1] === 1), each: spec.conditions.map((x, k) => ({ label: qcLabel(x), on: fm[k][N - 1] === 1 })) };
  }
  let run = 0; for(let i = N - 1; i >= 0 && sig[i]; i--) run++;
  const step = Math.max(1, Math.ceil(win.length / 1500)), chart = { d: [], v: [], on: [] };
  for(let k = 0; k < win.length; k += step){ chart.d.push(d[win[k]]); chart.v.push(+c[win[k]].toPrecision(6)); }
  if(chart.d[chart.d.length - 1] !== d[i1]){ chart.d.push(d[i1]); chart.v.push(+c[i1].toPrecision(6)); }
  const desc = `${spec.ticker} ${spec.conditions.map(qcLabel).join(", and ")}`;
  // DAY RETURN (2026-10-19 Brad: "show the returns from the open print to the daily close"): every signal day traded open -> close, with the run-up
  // (open -> high) and drawdown (open -> low) on the way, vs EVERY day in the window. Each day is its own trade (no overlap), so all signal days count.
  let day = null;
  if(spec.entry === "open" && S.o && S.h && S.l){
    const Op = S.o, Hh = S.h, Ll = S.l, R2 = v => Math.round(v * 100) / 100;
    const ok = i => i > 0 && Op[i] > 0 && Hh[i] > 0 && Ll[i] > 0 && c[i - 1] > 0 && Ll[i] <= Math.min(Op[i], c[i]) * (1 + 1e-9) && Hh[i] >= Math.max(Op[i], c[i]) * (1 - 1e-9) && Hh[i] > Ll[i];
    const row = i => ({ d: d[i], gap: R2((Op[i] / c[i - 1] - 1) * 100), oc: R2((c[i] / Op[i] - 1) * 100), oh: R2((Hh[i] / Op[i] - 1) * 100), ol: R2((Ll[i] / Op[i] - 1) * 100),
                        pos: Math.round((c[i] - Ll[i]) / (Hh[i] - Ll[i]) * 100) });
    const qq = (a, f) => { if(!a.length) return null; const b = Float64Array.from(a).sort(); return R2(b[Math.min(b.length - 1, Math.max(0, Math.round(f * (b.length - 1))))]); };
    const mean = a => a.length ? R2(a.reduce((s, v) => s + v, 0) / a.length) : null;
    const summ = rows => { const oc = rows.map(r => r.oc), oh = rows.map(r => r.oh), ol = rows.map(r => r.ol), ps = rows.map(r => r.pos);
      return { n: rows.length, up: rows.length ? R2(oc.filter(v => v > 0).length / rows.length * 100) : null, avg: mean(oc), med: qq(oc, .5), p10: qq(oc, .1), p25: qq(oc, .25), p75: qq(oc, .75), p90: qq(oc, .9),
               oh_med: qq(oh, .5), oh_avg: mean(oh), ol_med: qq(ol, .5), ol_avg: mean(ol), ol_p25: qq(ol, .25), ol_p10: qq(ol, .1),
               top20: rows.length ? R2(ps.filter(v => v >= 80).length / rows.length * 100) : null, bot20: rows.length ? R2(ps.filter(v => v <= 20).length / rows.length * 100) : null }; };
    // the CURRENT session while the US market is still open is an unfinished bar: shown as 'in progress', never counted
    const et = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" })), todayET = et.getFullYear() + "-" + String(et.getMonth() + 1).padStart(2, "0") + "-" + String(et.getDate()).padStart(2, "0");
    const openNow = et.getDay() >= 1 && et.getDay() <= 5 && (et.getHours() < 16), liveI = openNow && d[N - 1] === todayET ? N - 1 : -1;
    const sd = sigDays.filter(i => ok(i) && i !== liveI), bd = win.filter(i => ok(i) && i !== liveI && cal[i]), sr = sd.map(row), br = bd.map(row), sg = summ(sr), bs = summ(br);
    const live = liveI >= 0 && sig[liveI] && ok(liveI) ? row(liveI) : null;
    const ups = sr.filter(r => r.oc > 0).length, p = sg.n && bs.up != null ? binomP(ups, sg.n, bs.up / 100) : 1, diff = sg.up == null ? null : R2(sg.up - bs.up);
    const verdict = sg.n < ENG.MIN_EP ? "Too few days" : (Math.abs(diff) < ENG.EDGE_PTS || p >= ENG.P_MAX) ? "No edge versus normal" : diff > 0 ? "Upside edge (close above the open)" : "Downside edge (close below the open)";
    const edges = []; for(let x = -4; x <= 4.0001; x += 0.25) edges.push(R2(x));
    const bin = rows => { const cnt = new Array(edges.length + 1).fill(0); for(const r of rows){ let k = 0; while(k < edges.length && r.oc >= edges[k]) k++; cnt[k]++; }
      return cnt.map(v => rows.length ? R2(v / rows.length * 100) : 0); };
    const dropped = sigDays.filter(i => i !== liveI).length - sd.length;
    day = { sig: sg, base: bs, diff, p: Math.round(p * 1e4) / 1e4, verdict, edges, live, hist_sig: bin(sr), hist_base: bin(br), rows: sr.slice(-500),
            dropped, note: dropped ? `${dropped} signal day${dropped === 1 ? "" : "s"} left out: the bar's open / high / low were inconsistent (old Yahoo bars sometimes carry open = close).` : null };
  }
  return {
    spec, desc, engine: "conditions", day, entry_note: spec.entry_note || null,
    source: S.srcNote || ("Yahoo Finance adjusted daily prices" + (spec.ticker.includes("/") ? " (ratio of the two legs' closes; forward returns are the ratio's, i.e. A relative to B)" : "")),
    ibkr_from: S.ibkrFrom || null,
    history: { first: d[0], last: d[N - 1], window_first: d[i0], window_last: d[i1], sessions: win.length },
    now: { date: d[N - 1], close: +c[N - 1].toPrecision(6), on: !!sig[N - 1], run_days: run },
    pool_hint: earnOn && spec.conditions.every(x => ["earnings", "gap", "move", "close_open", "day_range", "weekday", "month"].includes(x.kind) && !x.lag && (x.kind !== "move" || x.n === 1)),
    base_note: earnOn ? `Normal = EVERY earnings session of ${spec.ticker} in the window (${S.earn ? S.earn.sessions.length : 0} reports on file since 2019), so the test asks whether this kind of report day differs from an ordinary one.`
             : calOn ? "Normal = sessions in the same calendar slice the question names (months / weekdays / trading days of the month), not every session." : null,
    cols: { episodes: block(epW.map(e => e.i)), signal_days: block(sigDays), baseline: block(win.filter(i => cal[i])), full_history: block(epF.map(e => e.i)) },
    n: { episodes: epW.length, episodes_full: epF.length, signal_days: sigDays.length, sessions: win.length },
    thin: epW.length < QL.THIN, truth, parts, forming,
    episodes: (PE => epW.map(e => ({ start: d[e.i], end: d[e.endI], days: e.days, close: +c[e.i].toPrecision(6),
                              fwd: Object.fromEntries(H.map(h => [h, fwd(e.i, h)])), m: qmMeasure(spec, c, d, e.i, PTS, PE) })))({}),
    monthly: qmMonthly(c, d, i0, i1, PTS),
    chart, marks: epW.map(e => d[e.i]),
    regimes: qmRegimes(sig, c, d, first, i1, H, spec.gap, O, cal, PTS),
    study: qmStudy(d, c, sigDays, H, fwd, cal, i0, i1, N, spec.gap, PTS),
    rolling: qmRolling(spec, c, d),
    paths: qmPaths(c, d, epW, i0, i1, H, O, cal, PTS),
    entry: spec.entry,
    peer_now: S.peer ? { basket: S.peer.basket, n_peers: (S.peer.peers || []).length, built: S.peer.built, compass: S.peer.compass,
                         q: Object.fromEntries([10, 21, 65].map(k => { const a = qmPeerAligned(S, k); return [k, a ? a.now : null]; })) } : null,
    vol: PTS ? qmVolPts(c) : qmVol(c), units: PTS ? "pts" : "pct", unit: PTS ? S.unit : null, usd_per_unit: PTS ? S.usd_per_unit : null, spread: PTS ? S.spd : null,
    kind: PTS ? "spread" : spec.ticker.includes("/") ? "ratio" : /=F$/.test(spec.ticker) ? "future" : /^\^/.test(spec.ticker) ? "index" : "single",
  };
}
// Honest check for one query: All History plus each named regime, a holdout, and Benjamini-Hochberg.
// An episode is counted in the regime of its event date. See study_stats.py.
function qmStudy(d, closes, sigDays, H, fwd, cal, i0, i1, N, gap, pts){
  try {
    const F = {}, B = {}, Rng = {};
    for(const h of H){
      const f = new Array(N).fill(null), b = new Array(N).fill(null), rg = new Array(N).fill(null);
      for(let i = i0; i <= i1; i++){
        if(i + h >= N) break;
        const v = fwd(i, h);
        if(v != null){ f[i] = v; if(!cal || cal[i]) b[i] = v; }
        let hi = -Infinity, lo = Infinity, ok = true;
        for(let k = i; k <= i + h; k++){
          const px = closes[k];
          if(px == null || (!pts && !(px > 0))){ ok = false; break; }
          if(px > hi) hi = px; if(px < lo) lo = px;
        }
        const start = closes[i];
        if(ok && hi > -Infinity && (pts || start > 0)) rg[i] = pts ? (hi - lo) : (hi - lo) / start * 100;
      }
      F[h] = f; B[h] = b; Rng[h] = rg;
    }
    return scoreStudy({ dates: d, eventIdx: sigDays, fwd: F, base: B, rng: Rng, horizons: H, gap });
  } catch(e) {
    const msg = String(e && e.message || e);
    return { scored: false, action: "none", calls_edge: false, error: msg, reason: msg };
  }
}
function notScoredStudy(reason){
  return { scored: false, action: "none", calls_edge: false, structure: null, reason,
           text: "Not scored by the Honest check. " + reason };
}
// Query Machine (rare events, Brad 2026-10-15): every horizon gets a read however few episodes - the LEAN (direction of the hit-rate gap,
// or of the median gap when hit rates tie). TESTED needs the house bar AND at least ENG.MIN_EP episodes. A smaller sample is shown
// and called a small sample, not an edge. The honest check (holdout, regimes, multiple testing) is qmStudy / study_stats.py.
function qmLean(n, diff, p, med, bmed){
  if(!n || diff == null) return { lean: "none", tested: false, read: "No completed episode yet" };
  let dir = diff > 0 ? "up" : diff < 0 ? "down" : (med != null && bmed != null ? (med > bmed ? "up" : med < bmed ? "down" : "flat") : "flat");
  const tested = n >= ENG.MIN_EP && Math.abs(diff) >= ENG.EDGE_PTS && p < ENG.P_MAX;
  const read = dir === "flat" ? `No difference vs normal (${n} episode${n === 1 ? "" : "s"})`
    : n < ENG.MIN_EP ? (dir === "up" ? "Upside lean" : "Downside lean") + ` (small sample, ${n} episode${n === 1 ? "" : "s"})`
    : tested ? (dir === "up" ? "Upside edge" : "Downside edge") + ` (tested, ${n} episode${n === 1 ? "" : "s"})`
    : (dir === "up" ? "Upside lean" : "Downside lean") + ` (untested, ${n} episode${n === 1 ? "" : "s"})`;
  return { lean: dir, tested, read };
}
// Query Machine: the truth test per regime window (independent episodes = signal days more than h sessions apart; base = every day in the window)
function qmRegimes(sig, c, d, first, i1, H, gap, O, cal, pts){
  const N = c.length, r2 = v => v == null ? null : Math.round(v * 100) / 100, out = [];
  for(const [label, start] of QM_WIN){
    let lo = first; if(start){ while(lo <= i1 && d[lo] < start) lo++; }
    if(lo > i1){ out.push({ label, start, episodes: 0, h: {} }); continue; }
    let ep = 0, last = -1e9; for(let i = lo; i <= i1; i++) if(sig[i]){ if(i - last > gap) ep++; last = i; }
    const hs = {};
    for(const h of H){
      const fr = [], base = []; let lst = -1e9;
      for(let i = lo; i <= i1; i++){
        if(i + h >= N) break;
        const e0 = O ? O[i] : c[i]; if(!pts && !(e0 > 0)) continue;
        const v = pts ? c[i + h] - e0 : (c[i + h] / e0 - 1) * 100; if(!cal || cal[i]) base.push(v);
        if(sig[i] && i - lst > h){ fr.push(v); lst = i; }
      }
      const n = fr.length, ups = fr.filter(v => v > 0).length, up = n ? ups / n * 100 : null;
      const bup = base.length ? base.filter(v => v > 0).length / base.length * 100 : null;
      const p = n && bup != null ? binomP(ups, n, bup / 100) : 1, diff = up == null ? null : up - bup;
      const verdict = n < ENG.MIN_EP ? "Too few episodes" : (Math.abs(diff) < ENG.EDGE_PTS || p >= ENG.P_MAX) ? "No edge versus normal" : diff > 0 ? "Upside edge" : "Downside edge";
      hs[h] = { n, up: r2(up), bup: r2(bup), diff: r2(diff), p: Math.round(p * 1e4) / 1e4, verdict, med: n ? r2(median(fr)) : null, bmed: base.length ? r2(median(base)) : null,
                ...qmLean(n, diff, p, n ? median(fr) : null, base.length ? median(base) : null) };
    }
    out.push({ label, start, from: d[lo], episodes: ep, h: hs });
  }
  return out;
}
// the rolling N-session return behind a move condition: the series, today's value and where it ranks in the instrument's own history
function qmRolling(spec, c, d){
  const dr = spec.conditions.find(x => x.kind === "drought");
  if(dr){                                                          // the run-length counter: today's run vs every completed run
    const N = c.length, q = qmDroughtQ({ c, pts: dr.unit === "pts" }, dr), cnt = qmDroughtCount(q), runs = [];
    const et = new Date(new Date().toLocaleString("en-US", { timeZone: "America/New_York" })), td = et.getFullYear() + "-" + String(et.getMonth() + 1).padStart(2, "0") + "-" + String(et.getDate()).padStart(2, "0");
    const unfinished = et.getDay() >= 1 && et.getDay() <= 5 && et.getHours() < 16 && d[N - 1] === td;
    const endingToday = unfinished && q[N - 1] === 1;              // today's open session is a big day so far: the run is ending, not over
    const lim = endingToday ? N - 1 : N;
    let st = -1; for(let i = 0; i < lim; i++) if(q[i]){ if(st >= 0) runs.push({ len: i - st - 1, from: d[st + 1] || d[st], to: d[i - 1], ended: d[i] }); st = i; }
    if(runs.length < 5) return null;
    const lens = runs.map(r => r.len), sorted = Float64Array.from(lens).sort(), now = endingToday ? cnt[N - 2] : cnt[N - 1], r2 = x => Math.round(x * 10) / 10;
    const step = Math.max(1, Math.ceil(N / 2500)), out = { d: [], v: [] };
    for(let i = 0; i < lim; i += step) if(cnt[i] >= 0){ out.d.push(d[i]); out.v.push(cnt[i]); }
    if(out.d[out.d.length - 1] !== d[lim - 1]){ out.d.push(d[lim - 1]); out.v.push(now); }
    const top = runs.slice().sort((a, b) => b.len - a.len).slice(0, 5);
    const lastBig = st >= 0 ? d[st] : null, mv = dr.side === "either" ? `${dr.pct}% move` : `${dr.pct}% ${dr.side} day`;
    // today's session still open: its move so far (a close past the threshold would end the run)
    const tmove = N > 1 && c[N - 2] > 0 ? Math.round((dr.unit === "pts" ? c[N - 1] - c[N - 2] : (c[N - 1] / c[N - 2] - 1) * 100) * 100) / 100 : null;
    return { n: dr.n, label: `Sessions since the last ${mv}`, unit: "sess", side: "up", thr: dr.n, now, last_big: lastBig, mv, unfinished, ending_today: endingToday, today_move: tmove, today: d[N - 1], big_side: dr.side, big_pct: dr.pct,
             pctile: r2(sorted.filter(x => x < now).length / sorted.length * 100), min: sorted[0], max: sorted[sorted.length - 1],
             p5: sorted[Math.floor(0.05 * (sorted.length - 1))], p95: sorted[Math.floor(0.95 * (sorted.length - 1))], median: median(lens),
             hit_share: r2(lens.filter(x => x >= dr.n).length / lens.length * 100), count: runs.length, top, ...out };
  }
  const pc = spec.conditions.find(x => x.kind === "period");
  if(pc && !spec.conditions.find(x => x.kind === "move")){            // calendar-period returns, one value per completed period
    const N = c.length, ends = qmPeriodEnds(d, pc.per);
    const pts = pc.unit === "pts", v = [], dd = [];
    for(let k = 1; k < ends.length; k++){ const i = ends[k], j = ends[k - 1]; v.push(pts ? c[i] - c[j] : (c[i] / c[j] - 1) * 100); dd.push(d[i]); }
    if(v.length < 12) return null;
    const r2 = x => Math.round(x * 100) / 100, last = v[v.length - 1], sorted = Float64Array.from(v).sort();
    const thr = pc.side === "down" ? -pc.pct : pc.pct, hits = v.filter(x => pc.side === "down" ? x <= thr : x >= thr).length;
    const lastEnd = ends[ends.length - 1], wtd = lastEnd === N - 1 ? null : (pts ? c[N - 1] - c[lastEnd] : (c[N - 1] / c[lastEnd] - 1) * 100);
    return { n: 1, per: pc.per, label: `Calendar-${pc.per} ${pts ? "change" : "return"}`, unit: pts ? "pts" : "pct", side: pc.side, thr, now: r2(last), now_date: dd[dd.length - 1],
             to_date: wtd == null ? null : r2(wtd), pctile: Math.round(sorted.filter(x => x <= last).length / sorted.length * 1000) / 10, min: r2(sorted[0]), max: r2(sorted[sorted.length - 1]),
             p5: r2(sorted[Math.floor(0.05 * (sorted.length - 1))]), p95: r2(sorted[Math.floor(0.95 * (sorted.length - 1))]), hit_share: Math.round(hits / v.length * 1000) / 10,
             d: dd, v: v.map(r2), count: v.length };
  }
  const mv = spec.conditions.find(x => x.kind === "move"); if(!mv) return null;
  const n = mv.n, N = c.length, pts = mv.unit === "pts", v = [];
  for(let i = n; i < N; i++) v.push(pts ? c[i] - c[i - n] : (c[i] / c[i - n] - 1) * 100);
  if(v.length < 30) return null;
  const now = v[v.length - 1], sorted = Float64Array.from(v).sort(), rank = sorted.filter(x => x <= now).length / sorted.length * 100;
  const thr = mv.side === "down" ? -mv.pct : mv.pct, hits = v.filter(x => mv.side === "down" ? x <= thr : x >= thr).length;
  const step = Math.max(1, Math.ceil(v.length / 2500)), out = { d: [], v: [] };
  for(let k = 0; k < v.length; k += step){ out.d.push(d[k + n]); out.v.push(Math.round(v[k] * 100) / 100); }
  if(out.d[out.d.length - 1] !== d[N - 1]){ out.d.push(d[N - 1]); out.v.push(Math.round(now * 100) / 100); }
  const r2 = x => Math.round(x * 100) / 100;
  return { n, unit: pts ? "pts" : "pct", side: mv.side, thr, now: r2(now), pctile: Math.round(rank * 10) / 10, min: r2(sorted[0]), max: r2(sorted[sorted.length - 1]),
           p5: r2(sorted[Math.floor(0.05 * (sorted.length - 1))]), p95: r2(sorted[Math.floor(0.95 * (sorted.length - 1))]), hit_share: Math.round(hits / v.length * 1000) / 10, ...out };
}
// every episode's forward path (cumulative %, day 0 = the signal close) out to the longest horizon (max 126), plus the any-day median path
function qmPaths(c, d, ep, i0, i1, H, O, cal, pts){
  // entry at the CLOSE: p[k] = close k sessions later vs the signal close (p[0] = 0). Entry at the OPEN: p[k] = close k sessions later vs the
  // signal day's open, so p[0] = the signal day's own open->close.
  const N = c.length, L = Math.min(126, Math.max(...H)), r2 = v => Math.round(v * 100) / 100, en = i => O ? O[i] : c[i];
  const rr = (a, b) => pts ? a - b : (a / b - 1) * 100, okE = i => pts || en(i) > 0;
  const eps = ep.slice(-400).map(e => { const p = []; for(let k = 0; k <= L; k++) p.push(e.i + k < N && okE(e.i) ? r2(rr(c[e.i + k], en(e.i))) : null); return { d: d[e.i], p }; });
  const med = [], base = [], bup = [];                              // bup[k]: share of ordinary sessions above their own start k sessions later (the client review reads every day)
  for(let k = 0; k <= L; k++){
    const v = eps.map(e => e.p[k]).filter(x => x != null); med.push(v.length ? r2(median(v)) : null);
    const b = []; for(let i = i0; i <= i1 && i + k < N; i++) if(okE(i) && (!cal || cal[i])) b.push(rr(c[i + k], en(i))); base.push(b.length ? r2(median(b)) : null);
    bup.push(b.length ? r2(b.filter(x => x > 0).length / b.length * 100) : null);
  }
  return { len: L, eps, med, base, bup, entry: O ? "open" : "close" };
}
// a spread's volatility: the standard deviation of its daily POINT change over the last year (a spread can sit at or through zero)
function qmVolPts(c){ const N = c.length, k = Math.min(252, N - 1); let s = 0, s2 = 0;
  for(let i = N - k; i < N; i++){ const r = c[i] - c[i - 1]; s += r; s2 += r * r; }
  return Math.round(Math.sqrt(Math.max(0, (s2 - s * s / k) / (k - 1))) * 1e4) / 1e4; }
function qmVol(c){ const N = c.length, k = Math.min(252, N - 1); let s = 0, s2 = 0;
  for(let i = N - k; i < N; i++){ const r = Math.log(c[i] / c[i - 1]); s += r; s2 += r * r; }
  return Math.round(Math.sqrt(Math.max(0, (s2 - s * s / k) / (k - 1))) * Math.sqrt(252) * 1000) / 10; }

// MISREAD GUARD (2026-10-30): the question names a calendar week / month / quarter but nothing tested is one (the reader kept "all-time high" as a
// daily close and dropped "during a calendar month") -> say so at the top of the answer, never silently answer a different question
function qmMissedPeriod(q, spec){
  const lo = String(q || "").toLowerCase();
  const m = lo.match(/\bcalendar\s+(week|month|quarter)\b|\b(?:during|on|for|within|inside|that|this|each)\s+(?:the\s+|that\s+|a\s+)?(week|month|quarter)\b|\b(monthly|weekly|quarterly)\b|\b(?:down|up|red|green)\s+(week|month|quarter)\b|\bintra[- ]?(week|month|quarter)\b|\b(week|month|quarter)s?\s+(?:that|which|when|where|with|in\s+which)\b/);
  if(!m) return null;
  if(spec.conditions.some(c => ["period", "period_high", "ytd_giveback", "month", "tdom"].includes(c.kind) || (c.kind === "candle" && c.per !== "day") || (c.kind === "move" && [5, 21, 63].includes(c.n)))) return null;
  const per = m[1] || m[2] || m[4] || m[5] || m[6] || { monthly: "month", weekly: "week", quarterly: "quarter" }[m[3]];
  return `Your question mentions a calendar ${per}, but nothing tested below is a ${per}: it was read as "${spec.conditions.map(qcLabel).join(", and ")}". Change the conditions before trusting this answer.`;
}
// Rule-based reader: the fallback when no Claude key is set (or the API call fails). Covers the common phrasings;
// anything it can't place is left out and said so, and the user can add it in the editable conditions.
// futures / commodity / index names the rules reader should resolve (Claude reads these itself)
const QM_ROOTS = new Set(["SI", "GC", "CL", "NG", "HG", "HO", "RB", "BZ", "ZB", "ZN", "ZF", "ZT", "ES", "NQ", "YM", "RTY", "ZC", "ZW", "ZS", "KC", "SB", "CT", "CC", "PL", "PA", "LE", "HE", "6E", "6J", "6B"]);
const QM_NAMES = [[/\bsilver\b/, "SI=F"], [/\bgold\b/, "GC=F"], [/\bbrent\b/, "BZ=F"], [/\b(crude|wti|oil)\b/, "CL=F"], [/natural gas|\bnat ?gas\b/, "NG=F"],
  [/\bcopper\b/, "HG=F"], [/heating oil/, "HO=F"], [/\b(rbob|gasoline)\b/, "RB=F"], [/\bplatinum\b/, "PL=F"], [/\bcorn\b/, "ZC=F"], [/\bwheat\b/, "ZW=F"],
  [/\bsoybeans?\b/, "ZS=F"], [/\bcoffee\b/, "KC=F"], [/\bsugar\b/, "SB=F"], [/\bcotton\b/, "CT=F"], [/\bcocoa\b/, "CC=F"], [/\bbitcoin\b/, "BTC-USD"],
  [/s&p 500|\bs&p\b|\bspx\b/, "^GSPC"], [/nasdaq/, "^NDX"], [/russell 2000/, "^RUT"]];
function qmTicker(tk, lo){
  if(tk && QM_ROOTS.has(tk) && /futures?|contract/.test(lo)) return tk + "=F";
  if(tk && /^(ZB|ZN|ZF|ZT|ZC|ZW|ZS|NQ|YM|RTY|BZ|6E|6J|6B)$/.test(tk)) return tk + "=F";       // roots that are no stock's ticker

  if(tk) return tk;
  for(const [re, sym] of QM_NAMES) if(re.test(lo)) return sym;
  return tk;
}
function qcParseRules(q){
  const spd = qmFindSpread(String(q || "").replace(/[−–—]/g, "-"));
  if(spd) q = String(q).replace(/[−–—]/g, "-").replace(spd.raw, " the spread ");
  const base = qlParse(q), s = base.q.replace(/[−–—]/g, "-"), lo = s.toLowerCase();
  base.ticker = spd ? spd.key : qmTicker(base.ticker, lo);
  const pooled = /\b(?:any|all|every)\s+(?:of\s+the\s+)?(?:large[- ]?cap\s+)?(?:stocks?|names|companies|large[- ]?caps?)\b|\btop\s*400\b|\blarge[- ]?caps?\b|\bacross\s+(?:the\s+)?(?:market|top|large)/.test(lo);
  if(pooled && !spd) base.ticker = QE_TICKER;
  const out = { ticker: base.ticker, conditions: [], start: base.start || null, end: base.end || null, horizons: base.horizons,
                featured: base.featured || null, notes: [], q: base.q };
  const C = x => out.conditions.push(x);
  const unit = u => /week|wk/.test(u) ? 5 : /month/.test(u) ? 21 : /year/.test(u) ? 252 : 1;
  // 2026-11-11 (ORCL): "over the next 30 days" / "next 6 weeks" / "the next month" -> a featured horizon (plain days = calendar days -> sessions)
  { const nx = lo.match(/\b(?:next|out|forward(?:\s+out)?|out\s+to)\s+(\d{1,3})\s*(trading\s+days?|sessions?|days?|weeks?|months?)\b/) || lo.match(/\b(\d{1,3})\s*(trading\s+days?|sessions?|days?|weeks?|months?)\s+(?:forward|out|later|ahead)\b/) || (/\bnext\s+month\b/.test(lo) ? [null, "1", "month"] : null);
    const tdCtx = nx && nx[0] ? /trading\s+days?|\bsessions?\b/.test(lo.replace(nx[0], " ")) || [21, 42, 63, 126, 252].includes(+nx[1]) : false;   // 2026-11-20: 21 / 42 / 63 / 126 / 252 "days" are the standard session counts     // 2026-11-17: "after 11 trading days ... next 40 days" = 40 sessions
    if(nx && !out.featured){ const k = +nx[1], u = nx[2], hh = /trading|session/.test(u) || (/^days?$/.test(u) && tdCtx) ? k : /week/.test(u) ? 5 * k : /month/.test(u) ? 21 * k : Math.max(1, Math.round(k * 252 / 365));
      if(hh >= 1 && hh <= 252){ out.horizons = [...new Set([...(out.horizons || []), hh])].sort((a, b) => a - b); out.featured = hh;
        if(/^days?$/.test(u)) out.notes.push(tdCtx ? `Read "${k} days" as ${k} trading sessions (${[21, 42, 63, 126, 252].includes(k) ? "the standard session count" : "the question counts in trading days"}).` : `Read "next ${k} days" as calendar days = about ${hh} trading sessions.`); } } }
  if(/all[- ]time high|\bath\b|record (close|high)/i.test(s)) C({ kind: "ath" });
  if(/all[- ]time low|\batl\b|record low/i.test(s)) C({ kind: "atl" });
  for(const m of lo.matchAll(/(\d+|fifty[- ]two)[- ]?(day|d|week|wk|month|year)s?[- ](high|low)/g)){
    const k = /fifty/.test(m[1]) ? 52 : +m[1], n = /week|wk/.test(m[2]) && k === 52 ? 252 : k * unit(m[2]); C({ kind: m[3] === "high" ? "new_high" : "new_low", n });
  }
  const cross = lo.match(/cross(?:es|ed|ing)?\s+(above|below|over|under)\s+(?:its\s+|the\s+)?(\d{1,3})/);
  if(cross) C({ kind: "ma_cross", n: +cross[2], side: /above|over/.test(cross[1]) ? "above" : "below" });
  // GAP RANGE (2026-10-19 Brad: "QQQ gaps up at least 1%, but not above 1.5%"): "between 1% and 1.5%", "1% to 1.5%", "1-1.5%", or a cap phrase after the gap
  const gapR = lo.match(/(?:gap(?:s|ped|ping)?|opens?|opened|opening)\s+(up|down|higher|lower)\s+(?:by\s+)?(?:between\s+)?[-+]?(\d+(?:\.\d+)?)\s*%?\s*(?:and|to|-|–)\s*[-+]?(\d+(?:\.\d+)?)\s*%/);
  const gap = gapR || lo.match(/(?:gap(?:s|ped|ping)?|opens?|opened|opening)\s+(up|down|higher|lower)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|another\s+)?[-+]?(\d+(?:\.\d+)?)\s*%/)
    // "down at least 3% on the opening (of trading)" / "up 2% at the open" (Brad 2026-10-21, DHR)
    || lo.match(/\b(up|down|higher|lower)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?(\d+(?:\.\d+)?)\s*%\s+(?:on|at|in)\s+(?:the\s+)?open(?:ing)?\b/);
  let gapMax = gapR ? +gapR[3] : null, gapCap = "";
  if(gap && !gapR){
    const after = lo.slice(lo.indexOf(gap[0]) + gap[0].length);
    const cap = after.match(/^[^.;]{0,25}?\b(?:but\s+)?(?:not\s+(?:above|over|more\s+than|greater\s+than|bigger\s+than|exceeding)|no\s+(?:more|greater|bigger)\s+than|less\s+than|under|below|up\s+to|at\s+most|max(?:imum)?(?:\s+of)?)\s+[-+]?(\d+(?:\.\d+)?)\s*%/);
    if(cap){ gapMax = +cap[1]; gapCap = cap[0]; }
  }
  if(gap){ const gside = /up|higher/.test(gap[1]) ? "up" : "down", glo = +gap[2];
    if(gapMax != null && gapMax > glo){ C({ kind: "gap", side: gside, pct: glo, max: gapMax }); out.notes.push(`Read as a gap ${gside} of at least ${glo}% and at most ${gapMax}% (open vs the prior close).`); }
    else C({ kind: "gap", side: gside, pct: glo }); }
  const rng = lo.match(/clos(?:es|ed|ing)?\s+(?:in|at|near)\s+the\s+(top|bottom|upper|lower|high|low)\s+(\d{1,2})\s*%/);
  if(rng) C({ kind: "day_range", side: /top|upper|high/.test(rng[1]) ? "top" : "bottom", pct: +rng[2] });
  // CLOSE vs OPEN + a no-number day direction (2026-10-19 Brad: "AMAT gapped higher at least X%, but closed below the gap, still positive on the day")
  let coSpec = null, dirSpec = null;
  { const co = lo.match(/\b(?:clos(?:e|ed|es|ing)|finish(?:ed|es|ing)?|end(?:ed|s|ing)?|settled?)\s+(?:the\s+(?:day|session)\s+)?(?:at\s+least\s+([-+]?\d+(?:\.\d+)?)\s*%\s+)?(below|under|beneath|above|over)\s+(?:the\s+|its\s+|that\s+)?(gap|open(?:ing)?(?:\s+(?:print|price|level|bell))?)\b/)
             || (/\bfad(?:ed|es|ing)\s+the\s+(?:gap|open)\b|\bsold\s+off\s+from\s+the\s+open\b/.test(lo) ? [null, null, "below", "open"] : null);
    if(co){ coSpec = { kind: "close_open", side: /below|under|beneath/.test(co[2]) ? "below" : "above", pct: co[1] ? Math.abs(+co[1]) : 0 }; C(coSpec);
      if(co[3] === "gap") out.notes.push(`Read "${coSpec.side} the gap" as a close ${coSpec.side} the OPEN print (the top of the gap). Say "filled the gap" for a close back ${gap && /down|lower/.test(gap[1]) ? "above" : "below"} the prior close.`); }
    const fill = /\b(?:filled|fills|filling|closed|closes)\s+the\s+gap\b/.test(lo) && !/\bfilled\s+half\b/.test(lo);
    if(fill && gap){ dirSpec = { kind: "move", n: 1, pct: 0, side: /down|lower/.test(gap[1]) ? "up" : "down" }; C(dirSpec);
      out.notes.push(`Read "filled the gap" as a close back ${dirSpec.side === "down" ? "below" : "above"} the prior close.`); }
    const nn = "(?!\\s+(?:by\\s+)?[-+]?\\d)";
    const pos = new RegExp("\\b(?:still\\s+)?(?:(?:clos(?:e|ed|es|ing)|finish(?:ed|es|ing)?|end(?:ed|s|ing)?|settled?)\\s+(?:the\\s+day\\s+)?(?:still\\s+)?)?(positive|green|in\\s+the\\s+green|negative|red|in\\s+the\\s+red)\\s+(?:on\\s+the\\s+(?:day|session))" + nn).exec(lo)
             || new RegExp("\\b(?:clos(?:e|ed|es|ing)|finish(?:ed|es|ing)?|end(?:ed|s|ing)?|settled?)\\s+(?:the\\s+day\\s+)?(?:still\\s+)?(up|higher|positive|green|down|lower|negative|red)\\s+(?:on\\s+the\\s+(?:day|session)|for\\s+the\\s+day)" + nn).exec(lo);
    if(pos && !dirSpec){ dirSpec = { kind: "move", n: 1, pct: 0, side: /positive|green|up|higher/.test(pos[1]) ? "up" : "down" }; C(dirSpec); }
  }
  // PEER RSI (2026-10-17): "IHI peer RSI at the 98th percentile or higher", "URA 21-day peer-relative RSI below the 2nd percentile", "XLP peer RSI above 70"
  let peerSpec = null;
  if(/peer[- ]?(?:relative\s+)?rsi|rsi\s+(?:vs|versus|against|relative to)\s+(?:its\s+)?peers/.test(lo)){
    const nm = lo.match(/\b(10|21|65)[- ]?(?:day|d|session)\b/), pm = lo.match(/(\d{1,3}(?:\.\d+)?)\s*(?:st|nd|rd|th)?\s*(?:percentile|pctile|pct\b|%ile)/);
    const lv = pm ? null : lo.match(/rsi[^0-9]{0,40}?(above|over|below|under|at least|at or above|at or below|>=?|<=?)\s*(\d{1,2}(?:\.\d+)?)/);
    const below = /\b(below|under|washed|oversold|bottom|lowest|at or below|<)/.test(lo) && !/\b(above|over|stretched|overbought|top|highest|or higher|at or above)\b/.test(lo);
    const fullH = /full history|all history|since 2008|whole history|entire history/.test(lo);
    if(pm) peerSpec = { kind: "peer_rsi", n: nm ? +nm[1] : 21, basis: fullH ? "pctile_full" : "pctile", pct: +pm[1], side: below || +pm[1] < 50 && !/above|over|higher|stretched/.test(lo) ? "below" : "above" };
    else if(lv) peerSpec = { kind: "peer_rsi", n: nm ? +nm[1] : 21, basis: "level", pct: +lv[2], side: /below|under|<|at or below/.test(lv[1]) ? "below" : "above" };
    else if(/stretched|overbought|washed|oversold/.test(lo)) peerSpec = { kind: "peer_rsi", n: nm ? +nm[1] : 21, basis: "pctile", pct: /washed|oversold/.test(lo) ? 15 : 85, side: /washed|oversold/.test(lo) ? "below" : "above" };
    if(peerSpec){ C(peerSpec); out.notes.push(`Read as the Sector Compass peer-relative RSI (${peerSpec.n}-day${nm ? "" : ", the Compass's primary length - say 10-day or 65-day for the others"}): Wilder RSI on the fund's strength vs a leave-one-out basket of its peers. ` +
      (peerSpec.basis === "level" ? "Raw RSI level." : peerSpec.basis === "pctile_full" ? "Percentile vs the fund's FULL history from 2008, causal (each day ranks only against the days before it)." :
       "Percentile vs its history since 2021 - the Compass's own window - causal (each day ranks only against the days before it), so today's read equals the Compass's. Say 'full history' to rank against 2008+.")); }
  }
  // RETURN RANK (2026-10-19, the Four-Day Lookbook signal): "SMH 4-day return in its bottom 3%", "QQQ 4 day rolling return touches the 97th percentile",
  // "XLP 5-day return in the top 2% of its history", "4-day return at or below the 3rd percentile"
  let retSpec = null;
  { const rr = lo.match(/\b(\d{1,2})[- ]?(?:day|session|d)\s+(?:rolling\s+)?(?:return|move|change|performance|gain|loss)\b[^.;]{0,70}?(?:(top|bottom|highest|lowest|best|worst|upper|lower)\s+(\d+(?:\.\d+)?)\s*%|(\d{1,2}(?:\.\d+)?)\s*(?:st|nd|rd|th)?\s*(?:percentile|pctile|%ile))/);
    if(rr){
      let side, pct;
      if(rr[2]){ side = /top|highest|best|upper/.test(rr[2]) ? "top" : "bottom"; pct = +rr[3]; }
      else { const v = +rr[4]; side = v >= 50 ? "top" : "bottom"; pct = v >= 50 ? Math.round((100 - v) * 10) / 10 : v; }
      if(pct > 0 && pct <= 50){ retSpec = { kind: "ret_rank", n: +rr[1], side, pct }; C(retSpec);
        out.notes.push(`Read as the Four-Day Lookbook signal: the ${rr[1]}-day return ranked against the instrument's OWN history up to that day (causal; ranks start after 504 sessions), in its ${side} ${pct}%.`); }
    }
  }
  // YTD GIVEBACK (2026-10-19): "a week that takes back at least 20% of its YTD gains", "gives back 25% of its year-to-date gain in a day", "erases 30% of YTD gains in a month"
  let ytdSpec = null;
  { const yg = lo.match(/\b(?:give|gives|gave|giving|take|takes|took|taking|erase[sd]?|erasing|wipe[sd]?\s+out|wiping\s+out|lose|loses|lost|losing|retrace[sd]?|retracing|surrender(?:s|ed)?|hand(?:s|ed)?)\s+(?:back\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|roughly\s+|about\s+|nearly\s+)?(\d+(?:\.\d+)?)\s*%\s+(?:or\s+more\s+)?of\s+(?:its\s+|their\s+|the\s+|his\s+)?(?:ytd|year[- ]to[- ]date)\s+(?:gains?|rally|advance|return|move|performance)/);
    if(yg){
      const per = /\b(?:in\s+a\s+(?:single\s+)?day|on\s+the\s+day|one[- ]day|in\s+a\s+(?:single\s+)?session|daily)\b/.test(lo) ? "day" : /\bmonth/.test(lo) ? "month" : "week";
      const gm = lo.match(/(?:ytd|year[- ]to[- ]date)\s+(?:gain|return|rally|advance)s?\s+(?:of\s+|was\s+|is\s+)?(?:at\s+least\s+|over\s+|above\s+|more\s+than\s+)?(\d+(?:\.\d+)?)\s*%|up\s+(?:at\s+least\s+|over\s+|more\s+than\s+)?(\d+(?:\.\d+)?)\s*%\s+(?:on\s+the\s+year|ytd|year[- ]to[- ]date)/);
      ytdSpec = { kind: "ytd_giveback", per, pct: +yg[1], gain: gm ? +(gm[1] || gm[2]) : 10 }; C(ytdSpec);
      out.notes.push(`Read as: a ${per === "day" ? "session" : "calendar " + per} whose close gives back at least ${yg[1]}% of the year-to-date gain it started with (the gain since the previous year's last close), only when that gain was at least ${ytdSpec.gain}%${gm ? "" : " (the default floor - say e.g. 'with a YTD gain of at least 5%' to change it)"}. Fires on the ${per === "day" ? "session" : per + "'s last session"}; forward returns run from that close.`);
    }
  }
  // YTD ROUND TRIP (2026-11-20 Brad, QQQ): "was up over 20% YTD and now is negative", "up 25% on the year, now only +2%", "a YTD gain of 20% that has turned red"
  if(!ytdSpec){ const ru = lo.match(/\b(?:was|were|had\s+been|been|got|is|went)\s+up\s+(?:by\s+)?(?:at\s+least\s+|over\s+|more\s+than\s+|above\s+|nearly\s+|about\s+)?(\d+(?:\.\d+)?)\s*%\s*(?:or\s+more\s+)?(?:ytd|year[- ]to[- ]date|on\s+the\s+year|for\s+the\s+year|this\s+year|in\s+the\s+year)/)
      || lo.match(/(?:ytd|year[- ]to[- ]date)\s+(?:gain|return|high|peak)\s+(?:of\s+|was\s+)?(?:at\s+least\s+|over\s+|above\s+|more\s+than\s+)?(\d+(?:\.\d+)?)\s*%/);
    if(ru){ const after = lo.slice(lo.indexOf(ru[0]) + ru[0].length);
      const nw = after.match(/\b(?:now|is|has|turned|turns|fell|falls?|dropped|gone|went|back)\b[^.;]{0,40}?(negative|in\s+the\s+red|red\b|down\s+(?:on\s+the\s+year|ytd|year[- ]to[- ]date|for\s+the\s+year)|below\s+(?:zero|where\s+it\s+started|last\s+year'?s?\s+close)|flat|unchanged|(?:below|under|at\s+or\s+below|less\s+than)\s+\+?(\d+(?:\.\d+)?)\s*%|(?:up\s+)?(?:only|just|barely)\s+(?:up\s+)?\+?(\d+(?:\.\d+)?)\s*%)/);
      if(nw){ const lvl = nw[2] != null ? +nw[2] : nw[3] != null ? +nw[3] : /flat|unchanged/.test(nw[1]) ? 2 : 0;
        if(lvl < +ru[1]){ ytdSpec = { kind: "ytd_round", gain: +ru[1], pct: lvl }; C(ytdSpec);
          out.notes.push(`Read as: a session that closes ${lvl === 0 ? "below the previous year's last close (YTD negative)" : "at or below +" + lvl + "% YTD"} after closing at least +${ru[1]}% YTD earlier that year${/flat|unchanged/.test(nw[1]) ? " (\"flat\" read as +2% or less - change the level to test another)" : ""}. Forward returns run from that close; normal = every session in the same calendar months when a month or quarter is named.`); } } } }
  // CALENDAR PERIOD (2026-10-17): "rallied 5% or more in a calendar week", "fell 10% in a calendar month", "a quarterly gain of 8%"
  // the period must be DEFINITE ("the week", "this/last week", "the week just ended", "for the month", "this quarter"), say "calendar", or be a
  // quarter; "in a week", "over 2 weeks" and "past week" stay ROLLING 5/21-session moves (Brad 2026-10-17: "down at least 5% in the week just ended")
  const PV = "rall(?:ied|ies|y)|rose|rises?|risen|gained?|gains|up|jumped|climbed|advanced|fell|falls?|fallen|dropped|drops?|down|lost|loses?|declined?|sold off|slid|sank|tumbled?|plunged?|surged?|soared";
  const per = lo.match(new RegExp("\\b(?<verb>" + PV + ")\\s+(?:by\\s+)?(?:at\\s+least\\s+|more\\s+than\\s+|over\\s+|another\\s+|nearly\\s+|about\\s+)?[-+]?(?<pct>\\d+(?:\\.\\d+)?)\\s*%\\s*" +
    "(?:or\\s+(?:more|worse|better|greater)\\s+)?(?:(?:in|during|over|for|on|across|through|throughout|within)\\s+)?(?<art>a|an|one|any|the|this|last|its|that)?\\s*" +
    "(?<mod>single|full|whole|entire|prior|previous|past|last)?\\s*(?<cal>calendar\\s+)?(?<per>week|month|quarter)\\b(?<ended>\\s+(?:just\\s+)?(?:ended|ending|that\\s+(?:just\\s+)?ended|to\\s+date))?"));
  let perSpec = null, perRoll = null;
  if(per && !ytdSpec){
    const g = per.groups, art = g.art || "", mod = g.mod || "", up = /^(rall|rose|rise|risen|gain|up|jump|climb|advanc|surg|soar)/.test(g.verb);
    const rolling = /^(past|last)$/.test(mod) && !g.cal && !g.ended;                       // "the past week", "the last month" = trailing sessions
    const calendar = !rolling && (!!g.cal || !!g.ended || g.per === "quarter" || /^(the|this|last|that|its)$/.test(art));
    if(calendar) perSpec = { per: g.per, pct: +g.pct, side: up ? "up" : "down" };
    else perRoll = { kind: "move", n: { week: 5, month: 21, quarter: 63 }[g.per], pct: +g.pct, side: up ? "up" : "down" };   // "in a week" = rolling 5 sessions
  }
  if(!perSpec){ const b = lo.match(/\b(week|month|quarter)[- ]over[- ](?:week|month|quarter)\s+(?:gain|rise|move|loss|drop|decline|fall)?\s*(?:of\s+)?[-+]?(\d+(?:\.\d+)?)\s*%/);
    if(b) perSpec = { per: b[1], pct: +b[2], side: /loss|drop|decline|fall|-\s*\d/.test(b[0]) ? "down" : "up" }; }
  if(!perSpec){ const b = lo.match(/\b(weekly|monthly|quarterly)\s+(gain|rise|rally|return|move|loss|drop|decline|fall)\s+(?:of\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?(\d+(?:\.\d+)?)\s*%/);
    if(b) perSpec = { per: { weekly: "week", monthly: "month", quarterly: "quarter" }[b[1]], pct: +b[3], side: /loss|drop|decline|fall/.test(b[2]) ? "down" : "up" }; }
  if(!perSpec){ const b = lo.match(/\b(up|down)\s+[-+]?(\d+(?:\.\d+)?)\s*%\s*(?:or more\s+)?(?:on|for)\s+the\s+(week|month|quarter)\b/);
    if(b) perSpec = { per: b[3], pct: +b[2], side: b[1] }; }
  if(perRoll && !perSpec){ C(perRoll); out.notes.push(`Read as a ROLLING ${perRoll.n}-session move (add "calendar" or say "the week" for a calendar ${perRoll.n === 5 ? "week" : perRoll.n === 21 ? "month" : "quarter"}).`); }
  if(perSpec){
    C({ kind: "period", ...perSpec });
    out.notes.push(`Read as a CALENDAR ${perSpec.per}: fires on the last session of each completed ${perSpec.per} whose close is ${perSpec.side === "up" ? "up" : "down"} ${perSpec.pct}% or more on the previous ${perSpec.per}'s last close; forward returns run from that close. The ${perSpec.per} in progress counts only once it is over.`);
    if(!base.featured && perSpec.per === "quarter") out.horizons = [21, 42, 63, 126, 252];
    if(!base.featured && perSpec.per === "month") out.horizons = [5, 10, 21, 42, 63, 126];
  }
  // NEW HIGH / LOW INSIDE A CALENDAR PERIOD (2026-10-30 Brad: "What happens when QQQ makes a new All time high during a calendar month and reverses
  // to close lower on that month?") - before this the reader kept "all-time high" as a DAILY close and silently dropped the month
  { const PERW = "(?:during|in|within|inside|over|at\\s+some\\s+point\\s+(?:in|during))\\s+(?:the\\s+course\\s+of\\s+)?(?:a|an|the|that|this|any|one|each|its)?\\s*(?:single\\s+|given\\s+|same\\s+)?(?:calendar\\s+)?(session|trading\\s+day|day|week|month|quarter)\\b(?!\\s+of\\b)";
    const REC = "(?:(?:new|fresh|record)\\s+)?(?:(all[- ]time|52[- ]week|fifty[- ]two[- ]week)\\s+|record\\s+)?(high|low)s?\\b|\\b(ath|atl)\\b";
    let g = null, ph = lo.match(new RegExp("(?:" + REC + ")[^.;?]{0,24}?\\b" + PERW));
    if(ph && /new|fresh|record|all[- ]time|52|fifty|ath|atl/.test(ph[0])) g = { rec: ph[1] || (ph[3] ? "all-time" : ""), hl: ph[2] || (ph[3] === "atl" ? "low" : "high"), per: ph[4] };
    if(!g){ ph = lo.match(/\bintra[- ]?(day|week|month|quarter)\s+(?:new\s+|fresh\s+)?(all[- ]time\s+|52[- ]week\s+|record\s+)?(high|low)/);
      if(ph) g = { rec: ph[2] || "", hl: ph[3], per: ph[1] }; }
    if(!g){ ph = lo.match(/\b(session|day|week|month|quarter)s?\s+(?:that|which|when|where|with|in\s+which)\s+(?:it\s+|\w+\s+)?(?:makes?|made|hits?|sets?|prints?|printed|reach(?:es|ed)?|trades?\s+to|traded\s+to|tags?|tagged)\s+(?:an?\s+)?(?:new\s+|fresh\s+)?(all[- ]time\s+|52[- ]week\s+|record\s+)?(high|low)/);
      if(ph) g = { rec: ph[2] || "", hl: ph[3], per: ph[1] }; }
    // N-DAY HIGH INSIDE ONE SESSION (2026-12-02 Brad: "ZS=F up at least 1% in the session and a 30 day high then reverses to close negative"): the reader kept
    // "30 day high" as a CLOSING high, so a session that traded to the high and then reversed could never qualify. In a session / reversal context it is
    // the session's intraday high beating the prior N sessions' highs; "closes at a 30-day high" stays a closing high.
    if(!g){ ph = lo.match(/\b(?:new\s+|fresh\s+)?(\d{1,3})[- ]?(day|session|week|month)s?[- ](high|low)s?\b/);
      if(ph && !/\bclos\w*\s+(?:at\s+)?(?:a|an|its|the)\s+(?:new\s+|fresh\s+)?$/.test(lo.slice(Math.max(0, ph.index - 32), ph.index))
            && /\b(?:in|during|within|on)\s+the\s+(?:session|day|trading\s+day)\b|\bintra[- ]?day\b|\brevers|\b(?:then|but|only\s+to)\s+(?:(?:it\s+)?revers\w*\s+(?:and\s+|to\s+)?)?(?:clos|finish|end|settl)/.test(lo)){
        const k = +ph[1], nN = /week/.test(ph[2]) ? (k === 52 ? 252 : 5 * k) : /month/.test(ph[2]) ? 21 * k : k;
        if(nN >= 2 && nN <= 2520) g = { rec: "", hl: ph[3], per: "day", n: nN, nTxt: `${k}-${ph[2].replace(/s$/, "")}` };
      } }
    if(g && /session|day/.test(g.per)) g.per = "day";                 // one session (2026-11-16)
    if(g){
      const n52 = /52|fifty/.test(g.rec), side = g.hl === "low" ? "down" : "up";
      out.conditions = out.conditions.filter(c => !(["ath", "atl", "new_high", "new_low"].includes(c.kind) && ((c.kind === "ath" || c.kind === "new_high") === (side === "up"))));
      const phc = { kind: "period_high", per: g.per, side };
      if(n52) phc.n = 252;
      if(g.n) phc.n = g.n;
      const backRe = side === "up" ? /\b(?:back\s+)?(?:below|under)\s+(?:the|its|that)\s+(?:old|prior|previous|former|earlier)\s+(?:all[- ]time\s+|record\s+|52[- ]week\s+)?(?:high|peak|record)|back\s+below\s+(?:the|its)\s+(?:breakout|record|old\s+high|prior\s+high)/
                                   : /\b(?:back\s+)?(?:above|over)\s+(?:the|its|that)\s+(?:old|prior|previous|former|earlier)\s+(?:all[- ]time\s+|record\s+|52[- ]week\s+)?(?:low|trough|record)/;
      if(backRe.test(lo)) phc.ref = "back";
      C(phc);
      if(g.per === "day") out.notes.push(g.n ? `Read as: a session whose intraday ${g.hl} beat the ${g.hl}s of the previous ${g.n} sessions (a new ${g.nTxt} ${g.hl} traded during the day, not necessarily the close); forward returns run from that close. Say 'closes at a ${g.nTxt} ${g.hl}' for a closing ${g.hl}.`
                                       : `Read as: a session whose intraday ${g.hl} beat every ${g.hl} before it (a new ${n52 ? "52-week" : "all-time"} ${g.hl} traded during the day), whatever the close; forward returns run from that close.`);
      else out.notes.push(`Read as: a calendar ${g.per} that TRADED to a new ${n52 ? "52-week" : "all-time"} ${g.hl} at some point (its intraday ${g.hl} beat every ${g.hl} before the ${g.per} began), judged on the ${g.per}'s last session; forward returns run from that close.` +
        (phc.ref === "back" ? ` Plus: the ${g.per} closed back ${side === "up" ? "below" : "above"} the old ${g.hl} (a failed ${side === "up" ? "breakout" : "breakdown"}).` : "") + (g.rec ? "" : " A bare 'new high' is read as all-time; say '52-week' for that instead."));
    }
    // "closes the month lower", "close lower on that month", "finished the week in the red", "a down month", "closes the month below its open"
    const PD = "(lower|down|negative|red|in\\s+the\\s+red|higher|up|positive|green|in\\s+the\\s+green)";
    let cm = lo.match(new RegExp("\\b(?:clos|finish|end|settl)\\w*\\s+(?:out\\s+)?(?:the|that|this|its|a)\\s+(week|month|quarter)\\s+(?:out\\s+)?(?:on\\s+)?" + PD + "\\b"));
    let cper = cm ? cm[1] : null, cdir = cm ? cm[2] : null;
    if(!cm){ cm = lo.match(new RegExp("\\b(?:clos|finish|end|settl)\\w*\\s+" + PD + "\\s+(?:on|for|over|in)\\s+(?:the|that|this|its|a)\\s+(?:same\\s+)?(week|month|quarter)\\b")); if(cm){ cdir = cm[1]; cper = cm[2]; } }
    if(!cm){ cm = lo.match(/\b(down|up|red|green|negative|positive|losing|winning)\s+(week|month|quarter)\b/); if(cm){ cdir = cm[1]; cper = cm[2]; } }
    const openRef = /\b(?:below|under|above|over)\s+(?:its|the|that)\s+(?:(?:week|month|quarter)(?:'s|ly)?\s+|own\s+)?open(?:ing)?\b|\b(?:below|above)\s+where\s+it\s+opened\b/.exec(lo);
    if(!cm && openRef && g){ cper = g.per; cdir = /below|under/.test(openRef[0]) ? "lower" : "higher"; cm = openRef; }
    if(cm && !perSpec && !out.conditions.some(c => c.kind === "period")){
      const per2 = cper || (g && g.per) || "month", side2 = /lower|down|negative|red|losing|below|under/.test(cdir) ? "down" : "up";
      const pc2 = { kind: "period", per: per2, side: side2, pct: 0 };
      if(openRef) pc2.ref = "open";
      // SIZE (2026-12-01 Brad: "finished the month down at least -3%"): a % right after the close phrase is the period's move, not a one-day move
      const csz = cm.index != null ? lo.slice(cm.index, cm.index + cm[0].length + 32).match(/^[^%]*?\b(?:down|lower|up|higher|red|green|negative|positive|in\s+the\s+(?:red|green))\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|by\s+)?([-+]?\d+(?:\.\d+)?)\s*%/) : null;
      if(csz){ pc2.pct = Math.abs(+csz[1]); out._pbar = { side: side2, pct: pc2.pct }; }
      out._pbarKeep = true;                                           // an explicit 'closes / finished the month ...' is a monthly BAR: the trading-day rule keeps it
      C(pc2);
      out.notes.push(`Read as: the calendar ${per2} CLOSED ${side2 === "down" ? "lower" : "higher"}${pc2.pct ? ` by at least ${pc2.pct}%` : ""} than ${pc2.ref === "open" ? "its own first open" : `the previous ${per2}'s last close (say 'below its open' to measure from the ${per2}'s own open instead)`}.`);
    }
    if((g || cm) && !base.featured) out.horizons = [];                // -> qcClean's calendar defaults: ~1 week, 1 / 3 / 6 / 12 months for a month
  }
  // CLUSTER (2026-10-16): "2 down days of at least 1.5% in a rolling 5 day window, non consecutive"
  const NW = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6 }, nw = x => NW[x] || +x;
  let clu = lo.match(/\b(\d{1,2}|two|three|four|five|six)\s+(?:(?:non[- ]?consecutive|separate|distinct)\s+)?(down|up|red|green|losing|winning|negative|positive)\s+(?:days?|sessions?|closes?)\s+(?:of\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|worse\s+than\s+)?[-+]?(\d+(?:\.\d+)?)\s*%\s*(?:or\s+(?:more|worse|better|greater)\s+)?(?:\w+\s+){0,2}?(?:in|within|over|during|inside|of)\s+(?:a\s+|the\s+(?:last|past)\s+|any\s+)?(?:rolling\s+)?(\d{1,2})[- ]?(?:day|session|trading[- ]day)s?/);
  if(!clu){ const b = lo.match(/\b(\d{1,2}|two|three|four|five|six)\s+(?:(?:non[- ]?consecutive|separate|distinct)\s+)?(?:days?|sessions?|closes?)\s+(down|up|lower|higher)\s+(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?(\d+(?:\.\d+)?)\s*%\s*(?:or\s+more\s+)?(?:in|within|over|during|inside|of)\s+(?:a\s+|the\s+(?:last|past)\s+|any\s+)?(?:rolling\s+)?(\d{1,2})[- ]?(?:day|session|trading[- ]day)s?/);
           if(b) clu = b; }
  if(clu){
    const nonc = /non[- ]?consecutive|not consecutive|not back[- ]to[- ]back|separate days|not in a row/.test(lo), ck = nw(clu[1]), cup = /up|green|winning|positive|higher/.test(clu[2]);
    C({ kind: "cluster", k: ck, n: +clu[4], pct: +clu[3], side: cup ? "up" : "down", ...(nonc ? { nonconsec: 1 } : {}) });
    out.notes.push(`Read as: the event day is the day the ${ck === 2 ? "2nd" : ck === 3 ? "3rd" : ck + "th"} ${cup ? "up" : "down"} close of ${clu[3]}% or more lands inside a rolling ${clu[4]}-session window${nonc ? ", the counted days not back-to-back" : ""}. Forward returns run from that close.`);
  }
  let stk = clu ? null : lo.match(/(\d{1,2})\s+(?:straight\s+|consecutive\s+)?(up|down|green|red|higher|lower)\s+(?:days|closes|sessions)/), sn, sw;
  if(stk){ sn = +stk[1]; sw = stk[2]; } else if(!clu){ stk = lo.match(/(up|down)\s+(\d{1,2})\s+days?\s+in\s+a\s+row/); if(stk){ sn = +stk[2]; sw = stk[1]; } }
  if(stk) C({ kind: "streak", n: sn, side: /up|green|higher/.test(sw) ? "up" : "down" });
  // INTRADAY REVERSAL IN % (2026-11-16 Brad: "LLY trades to a new ATH up at least 1% during the session, then reverses and closes the session down at least -1%"):
  // the session HIGH (LOW) at least X% from the prior close, then a close at least Y% the other way (or the same way when it says so). The points version is exm below.
  // MONTH TO DATE AS OF THE N-th TRADING DAY (2026-11-17 Brad: "QQQ is lower by at least -2% in November after 11 trading days, show all other Novembers down by
  // this amount and what the next 40 days returned"): the N-th trading day of the month, closing at least X% below (above) the previous month's last close =
  // tdom first N exact + move over N sessions (N sessions back from the N-th trading day is the prior month's last session) + the named month
  const MONS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
  const mtdS = lo.match(/\b(lower|down|higher|up)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?(\d+(?:\.\d+)?)\s*%\s+(?:month[- ]to[- ]date\s+)?(?:in|for|during|into)\s+(?:the\s+month\s+of\s+)?(january|february|march|april|may|june|july|august|september|october|november|december|the\s+month|a\s+month)\s+(?:after|through|thru|by|over|as\s+of|at)\s+(?:the\s+)?(?:first\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:trading\s+days?|sessions?)/)
            || lo.match(/\b(lower|down|higher|up)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?(\d+(?:\.\d+)?)\s*%\s+month[- ]to[- ]date\s+(?:in\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+)?(?:after|through|by|at|as\s+of)\s+(?:the\s+)?(?:first\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:trading\s+days?|sessions?)/);
  if(mtdS){
    const nT = +mtdS[4], dn = /lower|down/.test(mtdS[1]), mi = MONS.indexOf(mtdS[3] || "");
    if(nT >= 1 && nT <= 23){
      C({ kind: "tdom", side: "first", n: nT, exact: 1 });
      C({ kind: "move", n: nT, side: dn ? "down" : "up", pct: +mtdS[2] });
      mtdS.month = mi + 1;                                            // the month filter itself comes from the general month rule (or below if it did not fire)
      out.notes.push(`Read as: on the ${nT}${({ 1: "st", 2: "nd", 3: "rd" })[nT % 10] && ![11, 12, 13].includes(nT) ? ({ 1: "st", 2: "nd", 3: "rd" })[nT % 10] : "th"} trading day of ${mi >= 0 ? MONS[mi][0].toUpperCase() + MONS[mi].slice(1) : "the month"}, the close at least ${+mtdS[2]}% ${dn ? "below" : "above"} the previous month's last close (month to date).`);
    }
  }
  // INSIDE RUN (2026-11-16 Brad: "after a large down day of at least -4% in SPY, the next 6 sessions stayed inside the range of that down day...then closed at least
  // -1.5% lower on day 7, but still within the range"): the big day + n inside sessions; the trigger day's close move is read from the text after it
  const insr = mtdS ? null : lo.match(/\b(down|up|red|green)\s+day\s+(?:of\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?(\d+(?:\.\d+)?)\s*%[^.;]*?\bnext\s+(\d{1,2})\s+(?:trading\s+)?(?:sessions?|days?)\s+(?:all\s+)?(?:stayed|stay|stays|remained|remain|held|holds?|traded|trade|were|are|kept)\s+(?:\w+\s+)?(?:inside|within)\s+(?:the\s+|its\s+|that\s+)?(?:day'?s\s+|bar'?s\s+)?range/)
            || lo.match(/[-+]?(\d+(?:\.\d+)?)\s*%\s*(down|up)\s+day[^.;]*?\bnext\s+(\d{1,2})\s+(?:trading\s+)?(?:sessions?|days?)\s+(?:all\s+)?(?:stayed|stay|stays|remained|remain|held|holds?|traded|trade|were|are|kept)\s+(?:\w+\s+)?(?:inside|within)\s+(?:the\s+|its\s+|that\s+)?(?:day'?s\s+|bar'?s\s+)?range/);
  if(insr){
    const numFirst = /^[-+]?\d/.test(insr[0]), dirW = numFirst ? insr[2] : insr[1], pctB = numFirst ? +insr[1] : +insr[2], nIn = +insr[3];
    const sideB = /down|red/.test(dirW) ? "down" : "up";
    C({ kind: "inside_run", side: sideB, pct: pctB, n: nIn });
    const rest = lo.slice(lo.indexOf(insr[0]) + insr[0].length);
    const tm = rest.match(/\b(?:clos(?:es|ed|e|ing)|finish(?:es|ed)?|ends?|ended|settles?|settled)\s+(?:the\s+(?:day|session)\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|by\s+)?([-+])?\s*(\d+(?:\.\d+)?)\s*%\s*(lower|higher|down|up)?/);
    if(tm){ const dn = tm[1] === "-" || /lower|down/.test(tm[3] || "") || (!tm[1] && !tm[3] && sideB === "down");
      C({ kind: "move", n: 1, side: dn ? "down" : "up", pct: +tm[2] }); }
    out.notes.push(`Read as: a ${pctB}% ${sideB} day (close to close); the next ${nIn} sessions each trade inside its high-low range; the study fires on session ${nIn + 1} after it, which must close still inside that range` +
      (tm ? `, and close at least ${+tm[2]}% ${tm[1] === "-" || /lower|down/.test(tm[3] || "") || (!tm[1] && !tm[3] && sideB === "down") ? "below" : "above"} the session before.` : "."));
  }
  let irv = insr || mtdS ? null : (gap ? lo.replace(gap[0], " ") : lo).match(/\b(up|higher|down|lower)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|as\s+much\s+as\s+)?[-+]?(\d+(?:\.\d+)?)\s*%[^.;?]*?\b(?:then|but|only\s+to|before|and\s+then|and)\s+(?:(?:it\s+)?revers(?:es|ed|e|ing)\s+(?:and\s+|to\s+)?)?(?:clos(?:es|ed|e|ing)|finish(?:es|ed)?|ends?|ended|settles?|settled)\s+(?:the\s+(?:session|day)\s+|on\s+the\s+(?:session|day)\s+)?(?:(down|lower|up|higher)\s+)?(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?([-+])?\s*(\d+(?:\.\d+)?)\s*%/);
  if(!irv && !insr && !mtdS){   // 2026-12-02 (Brad, ZS=F): "... up 1% in the session ... then reverses to close negative" - the close carries no size = any close past the prior close
    const z = (gap ? lo.replace(gap[0], " ") : lo).match(/\b(up|higher|down|lower)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|as\s+much\s+as\s+)?[-+]?(\d+(?:\.\d+)?)\s*%[^.;?]*?\b(?:then|but|only\s+to|before|and\s+then|and)\s+(?:(?:it\s+)?revers(?:es|ed|e|ing)\s+(?:and\s+|to\s+)?)?(?:clos(?:es|ed|e|ing)|finish(?:es|ed)?|ends?|ended|settles?|settled)\s+(?:the\s+(?:session|day)\s+|on\s+the\s+(?:session|day)\s+)?(negative|positive|lower|higher|down|up|red|green|in\s+the\s+(?:red|green)|(?:below|under|above)\s+(?:the\s+)?(?:prior|previous|yesterday'?s?)\s+(?:day'?s\s+|session'?s\s+)?close)\b(?!\s*(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?\d)/);
    if(z) irv = [z[0], z[1], z[2], /negative|lower|down|red|below|under/.test(z[3]) ? "down" : "up", null, "0"];
    else if(!out.conditions.some(c => c.kind === "move" && c.n === 1 || c.kind === "period")){
      const zb = lo.match(/\b(?:then|but|only\s+to|and\s+then)\s+(?:(?:it\s+)?revers(?:es|ed|e|ing)\s+(?:and\s+|to\s+)?)?(?:clos(?:es|ed|e|ing)|finish(?:es|ed)?|ends?|ended|settles?|settled)\s+(?:the\s+(?:session|day)\s+)?(negative|positive|lower|higher|down|up|red|green|in\s+the\s+(?:red|green))\b(?!\s*(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+)?[-+]?\d)(?!\s+(?:on|for|over)\s+the\s+(?:week|month|quarter))/);
      if(zb){ const dn = /negative|lower|down|red/.test(zb[1]); C({ kind: "move", n: 1, side: dn ? "down" : "up", pct: 0 });
        out.notes.push(`Read "${zb[0].trim()}" as: the session closed ${dn ? "below" : "above"} the prior close (any ${dn ? "loss" : "gain"} on the day).`); }
    }
  }
  if(irv){
    const xUp = /up|higher/.test(irv[1]), cDown = irv[3] ? /down|lower/.test(irv[3]) : irv[4] ? irv[4] === "-" : xUp;
    C({ kind: "excursion", side: xUp ? "up" : "down", pct: +irv[2] });
    C({ kind: "move", n: 1, side: cDown ? "down" : "up", pct: +irv[5] });
    out.notes.push(`Read as: the session ${xUp ? "high" : "low"} at least ${+irv[2]}% ${xUp ? "above" : "below"} the prior close, then a close ${+irv[5] ? `at least ${+irv[5]}% ` : ""}${cDown ? "below" : "above"} the prior close${+irv[5] ? "" : ` (any ${cDown ? "loss" : "gain"} on the day)`} (an intraday reversal).`);
  }
  // 2026-11-11 (Brad: "ORCL rallies at least 8% in one day" read nothing): qualifiers before the number, "one / a single day", more verbs
  const mv = mtdS || insr || irv || clu || perSpec || perRoll || retSpec || ytdSpec ? null : lo.match(/\b(up|down|rises?|rose|rall(?:y|ies|ied)|falls?|fell|drops?|dropped|gains?|gained|loses?|lost|declines?|declined|jump(?:s|ed)?|surge[sd]?|climb(?:s|ed)?|soar(?:s|ed)?|pop(?:s|ped)?|spike[sd]?|advance[sd]?|plunge[sd]?|tumble[sd]?|sinks?|sank|slump(?:s|ed)?|tank(?:s|ed)?)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|nearly\s+|about\s+|roughly\s+)?[-+]?(\d+(?:\.\d+)?)\s*%\s*(?:or\s+(?:more|better|worse)\s+)?(?:in|over|within|on)\s+(?:a\s+single\s+|one\s+single\s+|a\s+|one\s+|single\s+|(\d{1,3})\s*)(day|session|week|month)s?/);
  if(mv) C({ kind: "move", n: (mv[3] ? +mv[3] : 1) * unit(mv[4]), pct: +mv[2], side: /^(up|ris|rose|rall|gain|jump|surg|climb|soar|pop|spik|advanc)/.test(mv[1]) ? "up" : "down" });
  // Query Machine v4: "has fallen at least 5% over 10 sessions", "rallied more than 8% in 3 weeks", "10-session (rolling) return below -5%"
  let mvw = null;
  if(!mtdS && !insr && !irv && !mv && !clu && !perSpec && !perRoll && !retSpec && !ytdSpec){
    const a = lo.match(/\b(fallen|fell|falls?|dropped|drops?|declined?|lost|loses?|sold off|down|gained?|rallied|rall(?:y|ies)|risen|rose|rises?|up|jumped|climbed)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|over\s+-?)?[-+]?(\d+(?:\.\d+)?)\s*%\s*(?:or\s+(?:more|worse|better)\s+)?(?:in|over|within|during)\s+(?:the\s+(?:last|past)\s+)?(\d{1,3})\s*(day|session|week|month|trading day)s?/);
    if(a) mvw = { n: +a[3] * unit(a[4]), pct: +a[2], side: /gain|rall|risen|rose|rise|up|jump|climb/.test(a[1]) ? "up" : "down" };
    const b = mvw ? null : lo.match(/(\d{1,3})[- ]?(day|session|week|month|trading[- ]day)s?\s+(?:rolling\s+)?(?:return|change|move|performance|gain|loss)\s+(?:is\s+|of\s+|was\s+)?(below|under|less than|worse than|<=?|above|over|more than|better than|greater than|>=?|of|at least)?\s*([-+]?\d+(?:\.\d+)?)\s*%/);
    if(b){ const v = +b[4], below = /below|under|less|worse|</.test(b[3] || "") || v < 0; mvw = { n: +b[1] * unit(b[2]), pct: Math.abs(v), side: below ? "down" : "up" }; }
    if(mvw) C({ kind: "move", ...mvw });
  }
  // Query Machine v2: "traded down -30/32 only to reverse and finish +14/32" -> intraday excursion down + close up, in POINTS (32nds / handles / pts)
  const amt = "[-+]?(\\d+(?:\\.\\d+)?)\\s*(?:(\\/\\s*32(?:nds?)?)|\\s*(pts?|points?|handles?|ticks?)|\\s*(%))?";
  const toV = (m, i) => { const v = +m[i]; if(m[i + 1]) return { pct: v / 32, unit: "pts" }; if(m[i + 2]) return { pct: /tick/.test(m[i + 2]) ? v / 32 : v, unit: "pts" }; return { pct: v, unit: m[i + 3] ? "pct" : "pts" }; };
  const exm = lo.match(new RegExp("(?:traded|trades|trading|was|went|fell|dropped|sold off|down)\\s+(?:as much as\\s+|as low as\\s+)?(down|lower|up|higher)?\\s*(?:by\\s+)?" + amt + "[^.]*?(?:only to|then|before|but|and)\\s+(?:reverse\\s+(?:and\\s+)?)?(?:finish|finished|close|closed|settle|settled|end|ended)\\s+(?:the\\s+(?:day|session)\\s+)?(?:at\\s+)?(up|down|higher|lower)?\\s*" + amt));
  if(exm && !irv && (/\/\s*32|pts?\b|points?|handles?|ticks?/.test(exm[0]) || !/%/.test(exm[0]))){
    const a = toV(exm, 2), b = toV(exm, 7), downFirst = !exm[1] || /down|lower/.test(exm[1]) || /-\s*\d/.test(exm[0].split(/only to|then|before|but/)[0]);
    const finUp = exm[6] ? /up|higher/.test(exm[6]) : !/-/.test(exm[0].split(/finish|close|settle|end/).pop());
    C({ kind: "excursion", side: downFirst ? "down" : "up", pct: a.pct, unit: a.unit });
    C({ kind: "move", n: 1, side: finUp ? "up" : "down", pct: b.pct, unit: b.unit });
    out.notes.push(`Read as: the session ${downFirst ? "low" : "high"} at least ${+(a.pct).toFixed(4)} ${a.unit === "pts" ? "points" : "%"} ${downFirst ? "below" : "above"} the prior close, and the close at least ${+(b.pct).toFixed(4)} ${b.unit === "pts" ? "points" : "%"} ${finUp ? "above" : "below"} it ("of this extreme" = this size or bigger). 32nds converted to points.`);
  }
  // Query Machine (2026-10-14): a bare "% drop" with no window is a one-day move ("SI dropped at least 5%", "down over -5% today")
  // the GAP's own words ("gaps up over 1%") must not be read again as the day's move (2026-10-19 Brad: "QQQ gaps up over 1% and closed down -2% or more
  // on the day the session before" came back as "closed UP 1%"; even "QQQ gaps down 2%" grew a phantom "closes down 2%") - read the one-day move on
  // the text with the gap phrase taken out
  const loM = gap ? lo.replace(gap[0], " ").replace(gapCap || "\u0000", " ") : lo;
  let mv2 = mtdS || insr || irv || mv || mvw || exm || clu || perSpec || perRoll || peerSpec || retSpec || ytdSpec || dirSpec ? null : loM.match(/\b(down|fell|falls?|dropped|drops?|lost|loses?|declined?|plunged?|sank|sinks?|tumbled?|slump(?:s|ed)?|tank(?:s|ed)?|up|rose|rises?|rall(?:y|ies|ied)|gain(?:s|ed)?|jump(?:s|ed)?|surge[sd]?|climb(?:s|ed)?|soar(?:s|ed)?|pop(?:s|ped)?|spike[sd]?|advance[sd]?)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|nearly\s+|about\s+|roughly\s+)?[-+]?(\d+(?:\.\d+)?)\s*%/);
  if(mv2) C({ kind: "move", n: 1, pct: +mv2[2], side: /^(up|rose|rise|rall|gain|jump|surg|climb|soar|pop|spik|advanc)/.test(mv2[1]) ? "up" : "down" });
  else if(!(mtdS || insr || irv || mv || mvw || exm || clu || perSpec || perRoll || peerSpec || retSpec || ytdSpec || dirSpec)){                 // number-first: "after a 2% drop", "a 3% rally the day before"
    const nf = loM.match(/[-+]?(\d+(?:\.\d+)?)\s*%\s*(?:or (?:more|worse|bigger|greater)\s+)?(drop|decline|fall|loss|sell[- ]?off|down day|plunge|slide|rally|gain|rise|jump|surge|up day|pop)\b/);
    if(nf){ mv2 = nf; C({ kind: "move", n: 1, pct: +nf[1], side: /rally|gain|rise|jump|surge|up day|pop/.test(nf[2]) ? "up" : "down" }); }
    // SIGNED CLOSE (2026-10-30 Brad: "QQQ closes at least -3% and its the last trading day of the month" - read nothing before): the sign is the side
    if(!nf){ const sg = loM.match(/\b(?:clos(?:es|ed|ing|e)|finish(?:es|ed|ing)?|ends?|ended|settles?|settled)\s+(?:the\s+(?:day|session)\s+)?(?:at\s+least\s+|by\s+at\s+least\s+|more\s+than\s+|over\s+|nearly\s+|about\s+|by\s+|at\s+)?([-+])\s*(\d+(?:\.\d+)?)\s*%/);
      if(sg){ mv2 = sg; C({ kind: "move", n: 1, pct: +sg[2], side: sg[1] === "+" ? "up" : "down" }); } }
  }
  // an MA STATE with no % of its own ("below its 65-day MA"); "already / was / had been" = judged on the session before the event
  const pctMA = /\d+(?:\.\d+)?\s*%\s*(?:or more\s+|or greater\s+)?(?:below|above|under|over)\s+(?:its\s+|the\s+)?\d{1,3}/.test(lo);
  const mst = pctMA || cross ? null : lo.match(/(?:\b(already|was|were|had\s+been|still)\s+(?:\w+\s+){0,2}?)?(below|above|under|over)\s+(?:its\s+|the\s+)?(\d{1,3})[- ]?(?:day|d)\b/);
  if(mst) C({ kind: "ma_dist", n: +mst[3], side: /below|under/.test(mst[2]) ? "below" : "above", pct: 0,
              lag: (mst[1] && (mv || mvw || mv2 || gap || perSpec || perRoll)) || /before the (drop|fall|decline|move|selloff|sell-off|rally)/.test(lo) ? 1 : 0 });
  if(!gap && !mv && !mvw && !mv2 && !exm && !irv && !clu && !perSpec && !perRoll && !peerSpec && !retSpec && !ytdSpec && !mst && !cross && base.thr != null && /\b(ma|sma|dma|ema|moving average)\b|\d+\s*-?\s*day\b(?!s?\s*-?\s*(?:high|low)s?\b)/.test(lo))
    C({ kind: "ma_dist", n: base.ma, side: base.side, pct: Math.abs(base.thr) });
  const days = ["monday", "tuesday", "wednesday", "thursday", "friday"].map((w, i) => new RegExp("\\b" + w + "s?\\b").test(lo) ? i + 1 : 0).filter(Boolean);
  if(days.length) C({ kind: "weekday", days });
  const mons = QC_MON.slice(1).map((m, i) => new RegExp("\\b(in|during)\\s+" + m.toLowerCase() + "\\b").test(lo) ? i + 1 : 0).filter(Boolean);
  if(mons.length) C({ kind: "month", days: mons });
  else {                                           // 2026-10-19: "in Q3 or Q4", "in the second half", "in Q4", "during the fourth quarter"
    const qm = /\b(?:q3\s*(?:or|and|\/|&|\+|-)\s*q4|second half(?: of the year)?|back half|\bh2\b)/.test(lo) ? [7, 8, 9, 10, 11, 12]
      : /\b(?:q1\s*(?:or|and|\/|&|\+|-)\s*q2|first half(?: of the year)?|\bh1\b)/.test(lo) ? [1, 2, 3, 4, 5, 6]
      : /\bq4\b|fourth quarter/.test(lo) ? [10, 11, 12] : /\bq3\b|third quarter/.test(lo) ? [7, 8, 9] : /\bq2\b|second quarter/.test(lo) ? [4, 5, 6] : /\bq1\b|first quarter/.test(lo) ? [1, 2, 3] : null;
    if(qm){ C({ kind: "month", days: qm }); out.notes.push("Read the quarter / half as months " + qm.join(", ") + "; the normal baseline uses the same months."); }
  }
  // SEQUENCE (v5): "fell 2% yesterday and gaps lower 1% the next session" - the earlier event is judged on the PREVIOUS session
  const seqPrev = /\byesterday\b|\bthe (?:day|session) before\b|\bprior (?:day|session)\b|\bprevious (?:day|session)\b|\b(?:the\s+)?(?:day|session|morning) after\b|\b(?:after|following)\s+(?:a|an|closing|falling|dropping|rallying|rising)\b/.test(lo);
  const seqNext = /\b(?:the\s+)?(?:next|following)\s+(?:day|session|morning|open)\b|\bthen\b/.test(lo);
  if(gap && (seqPrev || seqNext)){
    let tagged = 0;
    for(const c of out.conditions) if(c.kind === "move" && c.n === 1 && !c.lag){ c.lag = 1; tagged++; }
    if(tagged) out.notes.push("Read as a sequence: the one-day move happened the session BEFORE the gap; the event day is the gap day.");
  }
  const dayAsk = /\bopen(?:ing)?\s+(?:print\s+|price\s+|bell\s+)?(?:to|until|till|through)\s+(?:the\s+)?(?:daily\s+|day'?s?\s+|session'?s?\s+)?close|open[- ]to[- ]close|(?<![\d-])\bday(?:'s)?\s+return|from the open/.test(lo);
  if(gap || dayAsk){ out.entry = "open"; out.notes.push("Entry at the signal day's OPEN: +0d = that day's open-to-close (the Day return panel breaks it down: open-to-high, open-to-low, the spread of outcomes, every day); later horizons run from the same open."); }
  // EARNINGS DAY (2026-10-21): "on its earnings release day", "after earnings", "the day it reported" -> the session that first trades on a report
  if((out.ticker === QE_TICKER || /\bearnings\b|\breport(?:ed|s|ing)?\s+(?:day|date|results|earnings|numbers)\b|\bthe\s+(?:day|session)\s+(?:after\s+)?it\s+reported\b|\bresults\s+day\b/.test(lo)) && !out.conditions.some(c => c.kind === "earnings")){
    C({ kind: "earnings" });
    out.notes.push("Read as an EARNINGS session: the first session to trade on the report (after-close reports -> the next day). Normal = every earnings session of the name since 2019, so the test asks whether this kind of report day differs from an ordinary one.");
  }
  // SEASONAL WINDOW (2026-11-02 Brad: "SPY returns over the first 10 days of November during a mid-term election year"): the return OVER a
  // calendar window = the event is the close just before it, the horizon is its length. "first N days of November" = October's last close
  // -> +N sessions; "last N days of December" = the close N+1 sessions before December's end -> +N.
  { const MW = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
    const NW = { one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, fifteen: 15, twenty: 20 };
    const sw = lo.match(new RegExp("\\b(first|opening|last|final|closing)\\s+(\\d{1,2}|" + Object.keys(NW).join("|") + ")\\s+(?:trading\\s+|business\\s+)?(?:days|sessions)\\s+(?:of|in)\\s+(" + MW.join("|") + ")\\b"));
    if(sw){
      const n = NW[sw[2]] || +sw[2], mo = MW.indexOf(sw[3]) + 1, first = /first|opening/.test(sw[1]);
      out.conditions = out.conditions.filter(c => !["month", "tdom"].includes(c.kind));
      if(first){ C({ kind: "tdom", side: "last", n: 1, exact: 1 }); C({ kind: "month", days: [mo === 1 ? 12 : mo - 1] }); }
      else { C({ kind: "tdom", side: "last", n: n + 1, exact: 1 }); C({ kind: "month", days: [mo] }); }
      if(!base.featured){ out.horizons = [...new Set([5, n, 21].filter(h => h >= 1 && h <= 252))].sort((a, b) => a - b); out.featured = n; }
      out.notes.push(first ? `Read as the return OVER the first ${n} trading days of ${QC_MON[mo]}: from ${QC_MON[mo === 1 ? 12 : mo - 1]}'s last close to the close of ${QC_MON[mo]}'s ${n}th trading day (+${n} sessions). Normal = that same window in every year.`
                           : `Read as the return OVER the last ${n} trading days of ${QC_MON[mo]}: from the close ${n + 1} sessions before ${QC_MON[mo]}'s end to its last close (+${n} sessions). Normal = that same window in every year.`);
    }
  }
  // PRESIDENTIAL CYCLE: "midterm / mid-term election year", "presidential election year", "post-election year", "pre-election year"
  { const cy = /\bmid[- ]?term(?:\s+election)?\s+years?\b|\bmid[- ]?terms?\b/.test(lo) ? 2 : /\bpre[- ]election\s+years?\b/.test(lo) ? 3 : /\bpost[- ]election\s+years?\b/.test(lo) ? 1
           : /\b(?:presidential\s+)?election\s+years?\b/.test(lo) ? 0 : null;
    if(cy != null){ C({ kind: "cycle", days: [cy] }); out.notes.push(`Read as: the US presidential cycle - a ${QC_CYC[cy]} (calendar years ${[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map(k => new Date().getFullYear() - k).filter(y => y % 4 === cy).join(", ")} ...). Normal = the same calendar window in EVERY year, so the test asks whether this year type differs.`); }
  }
  // A MOVE OVER THE MONTH'S FINAL N DAYS (2026-12-01 Brad: "rallied at least 3% in the final 3 days of the month"): an N-session move judged on the
  // month's LAST session (the N days end there) - not "any of the last N days". Up words: rallied / rose / gained / climbed / jumped / up; down: fell / dropped / lost / slid / down.
  let lastNMove = false;
  { const NN = { two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10 };
    const lm = lo.match(/\b(rall(?:y|ied|ies|ying)|ros[e]|ris(?:es|ing|en)|gain(?:ed|s|ing)?|climb(?:ed|s|ing)?|jump(?:ed|s|ing)?|up|fell|fall(?:s|ing)?|drop(?:ped|s|ping)?|declin(?:ed|es|ing)|lost|los(?:es|ing)|slid|slump(?:ed|s)?|down)\s+(?:by\s+)?(?:at\s+least\s+|more\s+than\s+|over\s+|by\s+)?([-+]?\d+(?:\.\d+)?)\s*%\s+(?:(?:in|over|during|across|for|on)\s+)?(?:the\s+)?(?:final|last|closing)\s+(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+(?:trading\s+|business\s+)?(?:days|sessions)\s+(?:of|in)\s+(?:the|a|each|every|that)\s+(?:calendar\s+)?month\b/);
    if(lm){
      const up = !/fell|fall|drop|declin|lost|los|slid|slump|down/.test(lm[1]) && !/^-/.test(lm[2]), pct = Math.abs(+lm[2]), n = NN[lm[3]] || +lm[3];
      out.conditions = out.conditions.filter(c => !(c.kind === "move" && Math.abs((c.pct || 0) - pct) < 1e-9 && (c.n === 1 || c.n === n)) && c.kind !== "tdom");
      // "QQQ down at least -3% for a month but up 3% the last 3 days of the month" (Brad 2026-12-01): the month here is the calendar month, so a rolling
      // 21-session move read from "for a / the month" becomes the month's close vs the prior month's close (same side, same size)
      const roll = out.conditions.find(c => c.kind === "move" && c.n === 21);
      if(roll && !out.conditions.some(c => c.kind === "period") && /\b(?:for|over|in|during|on)\s+(?:a|the|that)\s+(?:calendar\s+)?month\b|\b(?:a|the)\s+month\s+(?:down|lower|up|higher)\b|\bmonthly\b/.test(lo.replace(lm[0], " "))){
        out.conditions = out.conditions.filter(c => c !== roll);
        C({ kind: "period", per: "month", side: roll.side, pct: roll.pct || 0 });
        out.notes = out.notes.filter(t => !/ROLLING 21-session move/.test(t));
        out.notes.push(`Read "${roll.side} ${roll.pct || 0}% for a month" as the CALENDAR month (the month's close vs the previous month's last close), since the question is about that month's last days.`);
      }
      C({ kind: "move", n, side: up ? "up" : "down", pct });
      C({ kind: "tdom", side: "last", n: 1, exact: 1 });
      lastNMove = true;
      if(out.conditions.some(c => c.kind === "period") && !base.featured) out.horizons = [];   // a calendar-month question -> the monthly defaults (~1 wk, 1 / 3 / 6 / 12 mo)
      out.notes.push(`Read as: ${up ? "up" : "down"} at least ${pct}% over the month's final ${n} trading days (from the close ${n} sessions before the month ends to the month's last close), judged on the last trading day of the month. Normal = every month-end.`);
    }
  }
  // TRADING DAY OF THE MONTH (2026-10-30 Brad: "QQQ closes at least -3% and its the last trading day of the month")
  { const ORD = { first: 1, second: 2, third: 3, fourth: 4, fifth: 5, two: 2, three: 3, four: 4, five: 5 };
    const tm = lo.match(/\b(last|final|first|opening)\s+(?:(\d|two|three|four|five)\s+)?(?:trading\s+|business\s+)?(?:days?|sessions?)\s+(?:of|in)\s+(?:the|a|each|every|any)\s+(?:calendar\s+)?month\b/)
            || lo.match(/\bthe\s+month'?s\s+(last|final|first|opening)\s+(?:(\d|two|three|four|five)\s+)?(?:trading\s+)?(?:days?|sessions?)\b/);
    const me = !tm && /\bmonth[- ]end\b|\bend\s+of\s+(?:the\s+)?month\b/.test(lo) && !/end\s+of\s+(?:the\s+)?month\s+(?:return|close|bar)/.test(lo);
    if((tm || me) && !lastNMove){
      const side = tm ? (/first|opening/.test(tm[1]) ? "first" : "last") : "last", n = tm && tm[2] ? (ORD[tm[2]] || +tm[2]) : 1;
      if(!out._pbarKeep) out.conditions = out.conditions.filter(c => c.kind !== "period");   // "of the month" here is a day in the month, not a monthly bar (kept when the question says the month CLOSED ...)
      C({ kind: "tdom", side, n });
      out.notes.push(`Read as: ${n === 1 ? `the ${side} trading day of the month` : `any of the ${side} ${n} trading days of the month`}. Normal = ${n === 1 ? `every ${side} trading day of the month` : `those same days in every month`}, so ordinary month-end / month-start drift cannot pass for an edge.`);
    }
  }
  // DROUGHT (2026-10-30 Brad: "SPY consecutive sessions without a -2% down day"): sessions since the last big one-day move.
  // "N sessions without a 2% down day", "no 2% decline in 100 days", "since the last -2% day", "first 2% drop after N sessions" (= break)
  { const dm = lo.match(/\b(?:without|with\s+no|since|no|free\s+of|absent)\s+(?:a|an|any|the\s+last|one|single)?\s*(?:single\s+)?(?:daily\s+)?([-+]?\d+(?:\.\d+)?)\s*%\s*(?:or\s+(?:more|worse|bigger|greater|larger)\s+)?(?:(down|up|red|green|losing|negative|positive|daily)\s+)?(days?|sessions?|closes?|drops?|declines?|falls?|loss(?:es)?|sell[- ]?offs?|moves?|gains?|rall(?:y|ies)|rises?|pops?)\b/);
    const db = !dm && lo.match(/\bfirst\s+([-+]?\d+(?:\.\d+)?)\s*%\s*(?:(down|up|red|green|losing|negative|positive)\s+)?(days?|sessions?|drops?|declines?|falls?|loss|sell[- ]?off|moves?|gains?|rall(?:y|ies)|rises?)\b/);
    const g = dm || db;
    if(g && (dm ? /consecutive|in\s+a\s+row|streak|straight|\bruns?\b|sessions?|days?|since/.test(lo.replace(g[0], " ")) : true)){
      const raw = g[1], word = (g[2] || "") + " " + g[3];
      const side = /^-/.test(raw) || /down|red|losing|negative|drop|decline|fall|loss|sell/.test(word) ? "down" : /up|green|positive|gain|rall|rise|pop/.test(word) ? "up" : "either";
      const pct = Math.abs(+raw), rest = lo.replace(g[0], " ");
      const nm = rest.match(/\b(\d{1,4})\s+(?:consecutive\s+|straight\s+|more\s+)?(?:trading\s+)?(?:sessions?|days?)\b(?!\s*(?:ma|moving|average))/);
      const brk = !!db || /\b(?:ends?|ended|ending|breaks?|broke|broken|snaps?|snapped)\s+(?:a|the|its|that)\s+(?:\w+\s+){0,3}?(?:streak|run)\b|\bfinally\s+(?:has|gets|sees)\b/.test(lo);
      out.conditions = out.conditions.filter(c => !((c.kind === "move" && c.n === 1 && Math.abs((c.pct || 0) - pct) < 1e-9) || c.kind === "streak" || c.kind === "cluster"));
      const dc = { kind: "drought", side, pct, ref: brk ? "break" : "reach" }; if(nm) dc.n = +nm[1];
      C(dc);
      const mv = side === "either" ? `${pct}% move either way` : `${pct}% ${side} day`;
      out.notes.push(brk ? `Read as: the FIRST ${mv} after a run of ${nm ? nm[1] + "+" : "N+"} sessions without one (close to close). Forward returns run from that day's close.`
                         : `Read as: a run of ${nm ? nm[1] : "N"} sessions in a row without a ${mv} (close to close); it fires once per run, the day the run reaches that length. Forward returns run from that close.`);
    }
  }
  // CANDLES (2026-11-29 Brad: "RB=F printed a candlestick weekly hammer"): the Workshop's setups by name; period from weekly / monthly / daily words
  { const cs = lo.match(/\boutside\s+(?:reversal|bar|candle|day|week|month|session)s?\b|\b(?:daily|weekly|monthly|day|week|month)\s+outside\b|\bhammers?\b|\bshooting\s+stars?\b|\b(?:daily|weekly|monthly|week|month|day)\s+(?:candle(?:stick)?\s+)?stars?\b|\bstar\s+candle|\b(?:bull(?:ish)?|bear(?:ish)?)\s+(?:daily\s+|weekly\s+|monthly\s+)?(?:candle(?:stick)?\s+)?reversal|\b(?:daily|weekly|monthly)\s+reversal\s+(?:up|higher|down|lower)\b|\b(?:4|four)\s*%?\s*\/\s*10\s*%?\s+reversal|\bopen\s*(?:and|&|n)\s*go\b/);
    if(/\b(?:morning|evening)\s+star|\bdoji|\bengulf|\bharami|\bpiercing|\bdark\s+cloud|\bhanging\s+man|\binverted\s+hammer|\bthree\s+(?:white|black)/.test(lo))
      out.notes.push("Only the Workshop's candles are built (hammer, shooting star, bullish / bearish reversal, 4%/10% reversal, Open & Go, outside reversal). Other candlestick names (doji, engulfing, morning / evening star, hanging man, inverted hammer ...) were not tested.");
    if(cs && !/\b(?:morning|evening)\s+star|\binverted\s+hammer/.test(lo)){
      const t = cs[0], bear = /\bbear|\bdown\b|\blower\b|\bshort\b/.test(lo), bull = /\bbull|\bup\b|\bhigher\b|\blong\b/.test(lo);
      let pat = /outside/.test(t) ? (bear && !bull ? "outside_down" : bull && !bear ? "outside_up" : null) : /hammer/.test(t) ? "hammer" : /star/.test(t) ? "star" : /bear/.test(t) || /reversal\s+(?:down|lower)/.test(t) ? "reversal_down" : /bull/.test(t) || /reversal\s+(?:up|higher)/.test(t) ? "reversal_up"
              : /10/.test(t) ? (bear && !bull ? "tf_down" : bull && !bear ? "tf_up" : null) : (bear && !bull ? "og_down" : bull && !bear ? "og_up" : null);
      const lp = lo.replace(/\b(?:over\s+the\s+next|the\s+next|next|out|forward|within|after|later)\s+(?:a\s+|one\s+|\d{1,3}\s+)?(?:trading\s+)?(?:weeks?|months?)\b|\b\d{1,3}\s+(?:weeks?|months?)\s+(?:later|forward|out|ahead)\b/g, " ");   // horizon words are not the candle's period
      const per = /\bweekly\b|\bweek\b/.test(lp) ? "week" : /\bmonthly\b|\bmonth\b/.test(lp) ? "month" : "day";
      if(!pat) out.notes.push(`"${t}" needs a direction (up or down, bullish or bearish) - not tested.`);
      else {
        if(/^(tf|og)/.test(pat)) out.conditions = out.conditions.filter(c => !(c.kind === "move" || c.kind === "gap" || c.kind === "close_open"));
        out.conditions = out.conditions.filter(c => !(c.kind === "day_range" || c.kind === "excursion"));
        C({ kind: "candle", per, pattern: pat });
        const k = QC_CANDLES[pat], pw = per === "day" ? "session" : per;
        out.notes.push(`Read as the Workshop's ${per === "day" ? "daily" : per + "ly"} ${k.name}: the ${pw} ${k.says}` + (per === "day" ? "" : ` (the ${per} built from daily bars, judged on its last session; the ${per} in progress counts only once it is over)`) +
          `. The Workshop trades it ${k.dir}; the test reads both directions.` + (per === "day" && !/\bdaily\b|\bsession\b|\bday\b/.test(lo) ? " No period named, so it is read as a DAILY candle: say weekly or monthly for those." : ""));
        if(!out.featured) out.horizons = per === "week" ? [5, 10, 15, 20, 63] : per === "month" ? [5, 21, 63, 126, 252] : out.horizons;
      }
    }
  }
  if(qsIntent(lo)) out.notes.push("Option structures: priced on the delayed CBOE chain at the expiry nearest the horizon and scored on every past episode (see the Option structures panel).");
  // 2026-11-16: "intraday" alone is no longer a dropped idea when the session high / low IS tested (excursion, a new high during the session)
  const ixTested = out.conditions.some(c => c.kind === "excursion" || c.kind === "candle" || (c.kind === "period_high" && c.per === "day"));
  if(/volume|implied|\biv\b|news|\beps\b|revenue|minute/.test(lo) || (/intraday/.test(lo) && !ixTested) || (/options?\b/.test(lo) && !qsIntent(lo)))
    out.notes.push("Only daily prices are available here, so anything about volume, EPS figures, options or intraday moves was left out of the condition.");
  if(spd){                                          // CALENDAR SPREAD (2026-10-21): sizes are POINTS in the spread's own quote, no % sign needed
    out.entry = "close"; out.conditions = out.conditions.filter(c => !["gap", "excursion", "day_range", "close_open"].includes(c.kind));
    // a size in the user's words -> the spread's own quote: crude, gold and meal quote in DOLLARS, everything else in CENTS ("50 cents" on CL = 0.50)
    const cents = !["CL", "GC", "ZM"].includes(spd.key.slice(0, 2)), qu = cents ? "cents" : "dollars";
    const val = (lead, x, u) => { u = u || ""; if(/¢|cent|^c$/.test(u) && !cents) return x / 100; if((lead || /dollar|\$/.test(u)) && cents) return x * 100; return x; };
    const NUM = "(\\$)?\\s*(\\d+(?:\\.\\d+)?)\\s*(¢|cents?\\b|c\\b|pts?\\b|points?\\b|dollars?\\b|\\$)?";
    const mv = lo.match(new RegExp("\\b(ris(?:e|es|ing)|rose|rall(?:y|ies|ied)|gain(?:s|ed)?|widen(?:s|ed)?|strengthen(?:s|ed)?|up|fall(?:s|ing)?|fell|drop(?:s|ped)?|declin(?:e|es|ed)|narrow(?:s|ed)?|weaken(?:s|ed)?|down)\\b[^.\\d$]{0,20}?" + NUM + "(?!\\s*(?:sessions?|days?|weeks?|months?|in a row)\\b)" +
      "(?:\\s*(?:over|in|within)\\s+(?:the\\s+)?(?:last\\s+|past\\s+)?(\\d+|a|one)\\s*(sessions?|days?|weeks?|months?))?"));
    if(mv){
      const up = /^(ris|rose|rall|gain|widen|strength|up)/.test(mv[1]), k = mv[5] ? (/^(a|one)$/.test(mv[5]) ? 1 : +mv[5]) : 1, n = k * (mv[6] ? unit(mv[6]) : 1), v = val(mv[2], +mv[3], mv[4]);
      out.conditions = out.conditions.filter(c => c.kind !== "move");
      C({ kind: "move", n, side: up ? "up" : "down", pct: v, unit: "pts" });
      out.notes.push(`Calendar spread: "${up ? "up" : "down"}" = the spread's value (near minus far) ${up ? "rises" : "falls"} by at least ${v} (${qu}, the spread's own quote) over ${n} session${n === 1 ? "" : "s"}. A widening/strengthening is read as up, narrowing/weakening as down.`);
    }
    const md = lo.match(new RegExp(NUM + "\\s*(?:or more\\s+)?(above|below|under|over)\\s+(?:its|the)\\s+(\\d{1,3})[- ]?(?:day|d|session)"));
    if(md){ out.conditions = out.conditions.filter(c => c.kind !== "ma_dist"); C({ kind: "ma_dist", n: +md[5], side: /above|over/.test(md[4]) ? "above" : "below", pct: val(md[1], +md[2], md[3]), unit: "pts" }); }
    out.notes.push("Calendar spread: tested on IBKR spread closes in points (no %), entry at the signal close.");
  }
  // 2026-11-17: the month-to-date rule's month, if the general month rule did not add it; and no condition twice
  if(mtdS && mtdS.month > 0 && !out.conditions.some(c => c.kind === "month")) out.conditions.push({ kind: "month", days: [mtdS.month] });
  if(out._pbar) out.conditions = out.conditions.filter(c => !(c.kind === "move" && c.n === 1 && c.side === out._pbar.side && Math.abs((c.pct || 0) - out._pbar.pct) < 1e-9));
  delete out._pbar; delete out._pbarKeep;
  { const seen = new Set(); out.conditions = out.conditions.filter(c => { const k = JSON.stringify(c); if(seen.has(k)) return false; seen.add(k); return true; }); }
  return out;
}

// Claude reader: one structured-output call turns the question into a spec. The spec then goes through qcClean like any
// edited spec, so the model never decides what runs: it only proposes conditions the user sees and can change.
const QC_SCHEMA = {
  type: "object", additionalProperties: false,
  required: ["ticker", "conditions", "start", "end", "horizons", "featured", "notes", "unsupported", "entry"],
  properties: {
    ticker: { type: "string" },
    conditions: { type: "array", items: { type: "object", additionalProperties: false, required: ["kind", "n", "pct", "max", "gain", "side", "days", "lag", "unit", "k", "nonconsec", "per", "basis", "ref", "exact", "pattern"],
      properties: { kind: { type: "string", enum: QC_KINDS }, n: { anyOf: [{ type: "integer" }, { type: "null" }] }, lag: { type: "boolean" },
                    pct: { anyOf: [{ type: "number" }, { type: "null" }] }, max: { anyOf: [{ type: "number" }, { type: "null" }] }, gain: { anyOf: [{ type: "number" }, { type: "null" }] },
                    side: { type: "string", enum: ["above", "below", "up", "down", "either", "top", "bottom", "first", "last", "none"] },
                    days: { type: "array", items: { type: "integer" } }, unit: { type: "string", enum: ["pct", "pts"] },
                    k: { anyOf: [{ type: "integer" }, { type: "null" }] }, nonconsec: { type: "boolean" },
                    per: { type: "string", enum: ["day", "week", "month", "quarter", "none"] }, basis: { type: "string", enum: ["pctile", "pctile_full", "level", "none"] },
                    ref: { type: "string", enum: ["prior", "open", "back", "reach", "break", "none"] }, exact: { type: "boolean" },
                    pattern: { type: "string", enum: Object.keys(QC_CANDLES).concat(["none"]) } } } },
    start: { anyOf: [{ type: "string" }, { type: "null" }] }, end: { anyOf: [{ type: "string" }, { type: "null" }] },
    horizons: { type: "array", items: { type: "integer" } }, featured: { anyOf: [{ type: "integer" }, { type: "null" }] },
    notes: { type: "array", items: { type: "string" } }, unsupported: { anyOf: [{ type: "string" }, { type: "null" }] },
    entry: { type: "string", enum: ["close", "open"] },
  },
};
const QC_SYSTEM = [
  "You translate a market-research question into conditions for an event-study engine that runs on DAILY adjusted prices (open, high, low, close) of one Yahoo Finance symbol or a ratio of two.",
  "",
  "Return one JSON object. Fields:",
  "- ticker: the Yahoo symbol in capitals. A ratio, spread or relative question (\"A vs B\", \"A/B\", \"A relative to B\") is \"A/B\". Indexes: S&P 500 ^GSPC, Nasdaq 100 ^NDX, Dow ^DJI, Russell 2000 ^RUT, VIX ^VIX. Futures: CL=F crude, GC=F gold, SI=F silver, NG=F natural gas, ZB=F 30-year bonds, ZN=F 10-year notes, ZF=F 5-year, ZT=F 2-year, ES=F S&P, NQ=F Nasdaq. Crypto: BTC-USD. Use an ETF only if the user names it. A futures CALENDAR SPREAD (\"CLZ26-H27\", \"CLZ2026-H2027\", \"crude Dec26/Mar27\") is ROOT + month code + 2-digit year - month code + 2-digit year, e.g. CLZ26-H27 (codes F G H J K M N Q U V X Z = Jan..Dec; roots CL HO RB NG ZC ZW KE ZS ZL ZM GC SI HG LE HE). Spread sizes are price points in the spread's quote (crude $/bbl; HO, RB, NG, silver, copper in cents; grains cents/bu): use unit pts.",
  "- conditions: every condition must hold on the same day (AND). Kinds and fields (unused fields: n null, pct null, side \"none\", days []):",
  "  ath / atl: closes at a new all-time high / low.",
  "  new_high / new_low: n = lookback in sessions (52-week = 252, N weeks = 5N, N months = 21N).",
  "  ma_dist: n = MA length, side above|below, pct = distance from the MA in % as a positive number. \"-5% from its 200-day\" = side below, pct 5. \"or more\" / \"or greater\" means at least that far.",
  "  ma_cross: n = MA length, side above|below (the close crosses that day).",
  "  move: n = sessions (1 = one day), side up|down, pct = size in % as a positive number. An \"up day\" is move n 1, side up, pct 0.",
  "  gap: side up|down, pct = open versus prior close in % (the minimum); max = an optional upper bound in % (\"gaps up at least 1% but not above 1.5%\" = pct 1, max 1.5). Single symbols only. Use max null unless the user gives a range (move takes the same optional max).",
  "  day_range: side top|bottom, pct = band (closes in the top 25% of the day's range = top, 25). Single symbols only.",
  "  streak: n = consecutive closes, side up|down.",
  "  peer_rsi: the Sector Compass PEER-RELATIVE RSI (Wilder RSI on the fund's strength vs a leave-one-out basket of its peers; sector SPDRs and sub-sector ETFs only): n = 10, 21 or 65 (default 21), side above|below, basis pctile (pct = percentile of its history since 2021, the Compass window; pctile_full if the user asks for full history) or level (pct = the RSI value, e.g. 70). \"IHI is stretched in its peer RSI at the 98th percentile\" = peer_rsi n 21 above pct 98 basis pctile (use the length the user names). Use basis \"none\" for every other kind.",
  "  close_open: the session's close vs its OWN open print: side below|above, pct = minimum distance in % (0 = simply below / above). \"gapped up 3% but closed below the gap, still positive on the day\" = gap up pct 3 AND close_open below pct 0 AND move n 1 up pct 0 (pct 0 = strictly positive). \"Closed below the gap\" means below the OPEN; \"filled the gap\" means back below the prior close (move n 1 down pct 0 after a gap up).",
  "  ytd_giveback: a calendar week (per week, the default), month (per month) or single session (per day) whose close gives back pct% or more of the year-to-date gain it started with (gain = previous period close vs the previous year's last close); gain = the minimum YTD gain going in, in % (default 10). \"weeks in Q3 or Q4 that take back at least 20% of YTD gains\" = ytd_giveback per week pct 20 gain 10 AND month days [7..12]. Use gain null and per none for every other kind (per stays as given for period).",
  "  ytd_round: a YTD ROUND TRIP - a session that closes at or below pct% year-to-date (pct 0 = strictly NEGATIVE YTD) after a close at least gain% YTD earlier in the same year (YTD = vs the previous year's last close). \"QQQ was up over 20% YTD and now is negative and it is Q4\" = ytd_round gain 20 pct 0 AND month days [10,11,12]; \"up 25% on the year and now only up 2%\" = ytd_round gain 25 pct 2. Use it, not move, whenever the % is year-to-date.",
  "  ret_rank: an N-day close-to-close return ranked against the instrument's OWN history up to that day (the Four-Day Lookbook signal): n = return length in sessions (default 4), side bottom|top, pct = the tail in % (3 = bottom/top 3%). \"SMH 4-day return in its bottom 3%\" = ret_rank n 4 bottom pct 3; \"4-day return touches the 97th percentile\" = ret_rank n 4 top pct 3.",
  "  period: a CALENDAR week / month / quarter move, close to close vs the previous period's last close: per week|month|quarter, side up|down, pct positive. It fires on the last session of each completed period. \"Rallied 5% or more in a calendar week\" = period per week, side up, pct 5. pct 0 = simply higher / lower (\"closes the month lower\" = side down, pct 0). ref prior (vs the previous period's last close, the default) or open (vs the period's own first open: \"closes the month below where it opened\"). Use per \"none\" for every other kind. A rolling \"N sessions\" move stays kind move.",
  "  period_high: per day = a single SESSION whose intraday high beat every prior high (\"trades to a new all-time high during the session\", \"intraday ATH\"), however it closed; combine with excursion and move for 'up X% intraday then closes down Y%'. An N-day high reached INSIDE a session that then reverses is per day with n = N, not new_high (new_high is a CLOSING high): \"ZS=F up at least 1% in the session and a 30 day high then reverses to close negative\" = period_high per day side up n 30 + excursion up 1 + move n 1 side down pct 0 (pct 0 = any close below the prior close). Otherwise: the calendar week / month / quarter TRADED to a new high (side up) or low (side down) at some point - its intraday high beat every high before the period began. n null = all-time; n = the lookback in sessions (a 52-week high = 252). Fires on the period's last session. ref back = and the period closed back below the old high (above the old low) - a failed breakout; otherwise ref none. \"QQQ makes a new all-time high during a calendar month and reverses to close lower on that month\" = period_high per month side up n null ref none AND period per month side down pct 0 ref prior. A DAILY new high (\"closes at a new all-time high\") stays ath / new_high. Use ref none for every kind except period and period_high.",
  "  drought: a run of sessions WITHOUT a big one-day close-to-close move: side down|up|either (the move's direction), pct = the move size in % (positive), n = the run length in sessions (null = today's run). ref reach = fires the day the run reaches n (one signal per run); ref break = the first such move after n+ sessions without one. \"SPY 100 sessions without a -2% down day\" = drought side down pct 2 n 100 ref reach; \"SPY's first 2% drop after 100 sessions\" = ref break.",
  "  cluster: k = how many big one-day moves, n = the rolling window in sessions, side up|down, pct = the one-day move size in % (positive), nonconsec true when the counted days must not be back-to-back. It fires on the day the k-th such move lands inside the window. \"2 down days of at least 1.5% in a rolling 5-day window, non consecutive\" = cluster k 2, n 5, side down, pct 1.5, nonconsec true. Use k null and nonconsec false for every other kind.",
  "  weekday: days = 1 Monday ... 5 Friday.   month: days = 1-12.",
  "  tdom: the session's place in its calendar month: side last|first, n = how many sessions from that end count (1 = only the last / first trading day; \"the last 3 trading days of the month\" = n 3). A MOVE OVER the month's final N days is NOT tdom n N: \"QQQ finished the month down at least 3% and rallied (was up) at least 3% in / over the last 3 days of the month\" = period per month side down pct 3 AND move n 3 side up pct 3 AND tdom side last n 1 exact true (the 3-day move ends on the month's last session); \"down 3% for a month\" in such a question is the CALENDAR month (period), not a 21-session move. \"QQQ closes down 3% on the last trading day of the month\" = move n 1 down 3 AND tdom side last n 1. Like weekday / month it is a calendar filter: normal = the same days in every month. exact true = exactly the n-th session from that end (false for every other kind).",
  "  cycle: the US presidential cycle by calendar year, days = [year % 4]: 0 presidential-election year, 1 post-election, 2 midterm, 3 pre-election. NOT a baseline filter: normal = the same calendar window in every year.",
  "  SEASONAL WINDOW: the return OVER a calendar window = the event is the close just BEFORE it and the horizon is its length. \"SPY returns over the first 10 days of November in a midterm year\" = tdom side last n 1 exact true AND month days [10] AND cycle days [2], horizons [5, 10, 21], featured 10. \"the last 5 trading days of December\" = tdom last n 6 exact true AND month [12], featured 5.",
  "  lag: true when a condition describes the state BEFORE the event day, so it is judged on the previous session (\"fell 5% while it was ALREADY below its 65-day MA\" = move n 1 down 5 with lag false, plus ma_dist n 65 below pct 0 with lag true). Otherwise false.",
  "  A plain \"below / above its N-day MA\" with no distance is ma_dist with pct 0.",
  "  candle: the Workshop's candle setups on a session (per day), a calendar week (per week) or a calendar month (per month); pattern = hammer (traded below the prior close, closed in the top 40% of its range) | star (shooting star: traded above the prior close, closed in the bottom 40%) | reversal_up (5%+ below the prior close, closed in the top 15% and up) | reversal_down | tf_up (the 4%/10% reversal: closed up 4%+ after a 10%+ swing off the low) | tf_down | og_up (Open & Go: opened in the bottom 8% of the range, closed in the top 12%, 5%+ above the open) | og_down | outside_up (bullish outside reversal: took out the prior period's high AND low, closed above the prior high) | outside_down (bearish: closed below the prior low). \"RB=F printed a weekly hammer\" = candle per week pattern hammer; \"TSLA bullish outside reversal month\" = candle per month pattern outside_up. No period named = per day. Doji, engulfing, morning / evening star and other names are NOT available: say so in unsupported. Use pattern \"none\" for every other kind.",
  "  inside_run: side down|up, pct = the BIG day's close-to-close move in % (positive), n = how many sessions after it each traded inside its high-low range. Fires on the next session (n + 1 after the big day) when it also closes inside the range. \"After a -4% SPY day the next 6 sessions stayed inside its range, then day 7 closed -1.5% lower but still within the range\" = inside_run side down pct 4 n 6 + move n 1 side down pct 1.5.",
  "  excursion: side down|up, pct = how far the session LOW (down) or HIGH (up) got from the PRIOR CLOSE. \"Traded down 30/32 then finished up 14/32\" = excursion down 0.9375 + move n 1 up 0.4375, both unit pts.",
  "  unit: \"pts\" when the user gives price points, ticks or 32nds (Treasury futures quote in 32nds of a point: 30/32 = 0.9375; a tick = 1/32), else \"pct\". Applies to move and excursion; use \"pct\" for other kinds.",
  "- start / end: ISO dates for the study window, or null. \"from 2023\" = 2023-01-01; \"through today\" = end null; \"last 5 years\" = five years before today's date.",
  "- horizons: forward horizons in sessions only if the user names them (\"next week\" 5, \"a month later\" 21, \"3 months\" 63); otherwise []. featured: the one they care about most, or null.",
  "- notes: short plain-English assumptions you made, one per item (for example \"Read 'record close' as a new all-time closing high\").",
  "- unsupported: if the question needs anything beyond daily prices of one symbol or ratio (volume, earnings, options, fundamentals, news, intraday, several unrelated symbols), say briefly what was left out; otherwise null. Still express whatever part you can.",
  "- entry: \"open\" when the event is known at the open (a gap condition) so the trade is entered at that day's open; otherwise \"close\". With entry open, horizons may include 0 (the event day's open-to-close).",
  "Sequences: when one event happens the session BEFORE another (\"fell 2% yesterday and gaps lower 1% the next session\"), the event day is the later one and the earlier condition gets lag true.",
  "Never add conditions the user did not ask for.",
].join("\n");

async function qcParseClaude(apiKey, q, today){
  const client = new Anthropic({ apiKey, maxRetries: 1, timeout: 25000 });
  const msg = await client.beta.messages.create({
    model: "claude-opus-5-5", max_tokens: 4000,
    betas: ["server-side-fallback-2026-07-01"], fallbacks: "default",
    output_config: { effort: "low", format: { type: "json_schema", schema: QC_SCHEMA } },
    system: QC_SYSTEM,
    messages: [{ role: "user", content: `Today's date: ${today}\n\nQuestion: ${q}` }],
  });
  if(msg.stop_reason === "refusal") throw new Error("The question could not be read.");
  if(msg.stop_reason === "max_tokens") throw new Error("The reading was cut off.");
  const j = JSON.parse(msg.content.filter(b => b.type === "text").map(b => b.text).join(""));
  j.conditions = (j.conditions || []).map(c => { const o = { kind: c.kind };
    if(c.n != null) o.n = c.n; if(c.pct != null) o.pct = c.pct; if(c.side && c.side !== "none") o.side = c.side; if(c.days && c.days.length) o.days = c.days; if(c.lag) o.lag = 1; if(c.unit === "pts" && ["move", "excursion", "cluster"].includes(c.kind)) o.unit = "pts"; if(c.k != null) o.k = c.k; if(c.nonconsec) o.nonconsec = 1; if(c.per && c.per !== "none") o.per = c.per; if(c.basis && c.basis !== "none") o.basis = c.basis; if(c.max != null && c.max > 0) o.max = c.max; if(c.gain != null) o.gain = c.gain; return o; });
  j.notes = (j.notes || []).slice(0, 5); if(j.unsupported) j.notes.push("Left out: " + j.unsupported);
  j.q = q;
  return j;
}

// NAME REPORT: one history fetch -> overview + the standard studies (several keyed to where the name sits TODAY), each graded.
function qcPctRank(arr, v){ const a = arr.filter(x => x != null && Number.isFinite(x)); if(!a.length || v == null) return null; return Math.round(a.filter(x => x <= v).length / a.length * 1000) / 10; }
async function qcReport(tk){
  const S = await ySeries(tk), c = S.c, d = S.d, N = c.length, single = !!S.o;
  if(N < 260) throw new Error(`${tk}: only ${N} sessions of history; the report needs at least a year.`);
  const r2 = v => v == null || !Number.isFinite(v) ? null : Math.round(v * 100) / 100, px = v => v == null || !Number.isFinite(v) ? null : +v.toPrecision(6);
  const ret = k => N > k ? r2((c[N - 1] / c[N - 1 - k] - 1) * 100) : null;
  const ytdI = d.findIndex(x => x.slice(0, 4) === d[N - 1].slice(0, 4)), ytd = ytdI > 0 ? r2((c[N - 1] / c[ytdI - 1] - 1) * 100) : null;
  const maS = n => { const st = new Array(N).fill(null), ma = new Array(N).fill(null); let s = 0;
    for(let i = 0; i < N; i++){ s += c[i]; if(i >= n) s -= c[i - n]; if(i >= n - 1){ ma[i] = s / n; st[i] = (c[i] / ma[i] - 1) * 100; } } return { st, ma }; };
  const mas = {}; for(const n of [21, 50, 200]){ const m = maS(n); mas[n] = { dist: r2(m.st[N - 1]), pctile: qcPctRank(m.st, m.st[N - 1]), ma: m.ma }; }
  let peak = c[0], peakI = 0; for(let i = 1; i < N; i++) if(c[i] >= peak){ peak = c[i]; peakI = i; }
  const last = c.slice(-252), lo52 = Math.min(...last), hi52 = Math.max(...last);
  const vol = new Array(N).fill(null);
  for(let i = 21; i < N; i++){ let s = 0, s2 = 0; for(let j = i - 20; j <= i; j++){ const r = Math.log(c[j] / c[j - 1]); s += r; s2 += r * r; } vol[i] = Math.sqrt(Math.max(0, (s2 - s * s / 21) / 20)) * Math.sqrt(252) * 100; }
  const sdir = c[N - 1] >= c[N - 2] ? "up" : "down"; let streak = 0;
  for(let i = N - 1; i > 0 && (sdir === "up" ? c[i] > c[i - 1] : c[i] < c[i - 1]); i--) streak++;
  const k0 = Math.max(0, N - 504), chart = { d: [], c: [], ma50: [], ma200: [] };
  for(let i = k0; i < N; i++){ chart.d.push(d[i]); chart.c.push(px(c[i])); chart.ma50.push(px(mas[50].ma[i])); chart.ma200.push(px(mas[200].ma[i])); }
  const overview = {
    ticker: tk, date: d[N - 1], close: px(c[N - 1]), first: d[0], sessions: N, single,
    ret: { "1d": ret(1), "5d": ret(5), "21d": ret(21), "63d": ret(63), ytd, "1y": ret(252) },
    ma: Object.fromEntries([21, 50, 200].map(n => [n, { dist: mas[n].dist, pctile: mas[n].pctile }])),
    drawdown: r2((c[N - 1] / peak - 1) * 100), ath_date: d[peakI], range52: r2((c[N - 1] - lo52) / ((hi52 - lo52) || 1) * 100),
    vol21: r2(vol[N - 1]), vol_pctile: qcPctRank(vol, vol[N - 1]), streak: { n: streak, side: sdir }, chart,
  };
  // the studies: fixed ones, plus ones built from where the name sits today (thresholds rounded down so today qualifies)
  const fl = v => Math.max(1, Math.floor(Math.abs(v)));
  const studies = [
    { id: "ath", label: "New all-time closing high", conditions: [{ kind: "ath" }] },
    { id: "hi52", label: "New 52-week closing high", conditions: [{ kind: "new_high", n: 252 }] },
    { id: "lo52", label: "New 52-week closing low", conditions: [{ kind: "new_low", n: 252 }] },
  ];
  const d200 = mas[200].dist, d50 = mas[50].dist, r5 = ret(5), r1 = ret(1);
  if(d200 != null && Math.abs(d200) >= 1) studies.push({ id: "ma200", today: true, label: `${fl(d200)}% or more ${d200 > 0 ? "above" : "below"} the 200-day MA`, conditions: [{ kind: "ma_dist", n: 200, side: d200 > 0 ? "above" : "below", pct: fl(d200) }] });
  if(d50 != null && Math.abs(d50) >= 1) studies.push({ id: "ma50", today: true, label: `${fl(d50)}% or more ${d50 > 0 ? "above" : "below"} the 50-day MA`, conditions: [{ kind: "ma_dist", n: 50, side: d50 > 0 ? "above" : "below", pct: fl(d50) }] });
  if(r5 != null && Math.abs(r5) >= 2) studies.push({ id: "mv5", today: true, label: `A 5-session ${r5 > 0 ? "gain" : "drop"} of ${fl(r5)}% or more`, conditions: [{ kind: "move", n: 5, side: r5 > 0 ? "up" : "down", pct: fl(r5) }] });
  if(r1 != null && Math.abs(r1) >= 1.5) studies.push({ id: "mv1", today: true, label: `A one-day ${r1 > 0 ? "gain" : "drop"} of ${fl(r1)}% or more`, conditions: [{ kind: "move", n: 1, side: r1 > 0 ? "up" : "down", pct: fl(r1) }] });
  if(streak >= 3) studies.push({ id: "streak", today: true, label: `${streak} ${sdir} closes in a row`, conditions: [{ kind: "streak", n: streak, side: sdir }] });
  if(single){
    studies.push({ id: "gapdn", label: "Gaps down 2% or more", conditions: [{ kind: "gap", side: "down", pct: 2 }] });
    studies.push({ id: "gapup", label: "Gaps up 2% or more", conditions: [{ kind: "gap", side: "up", pct: 2 }] });
  }
  const mon = +d[N - 1].slice(5, 7);
  studies.push({ id: "month", label: `Any day in ${QC_MON[mon]} (seasonality)`, conditions: [{ kind: "month", days: [mon] }] });
  const H = [5, 21, 63], out = [];
  for(const st of studies){
    try {
      const R = await qcRun(qcClean({ ticker: tk, conditions: st.conditions, horizons: H }), S);
      out.push({ id: st.id, label: st.label, today: !!st.today, conditions: st.conditions, on: R.now.on, n: R.n, truth: R.truth,
                 ep: Object.fromEntries(H.map(h => [h, R.cols.episodes[h]])), base: Object.fromEntries(H.map(h => [h, R.cols.baseline[h]])),
                 last: R.episodes.length ? R.episodes[R.episodes.length - 1].start : null });
    } catch(e){ out.push({ id: st.id, label: st.label, error: String(e.message || e) }); }
  }
  return { overview, studies: out, horizons: H, source: "Yahoo Finance adjusted daily prices" };
}

// ---- routing ----------------------------------------------------------------
function isGated(pathname){
  const base = pathname.replace(/^\/+/, "").toLowerCase().split("/").pop();
  const name = base.replace(/\.html?$/, "");
  return name === "advisor" || name.startsWith("advisor_") || name === "sector_compass" || name === "query_lab" || name === "name_report" || name === "candidates" || name === "cockpit" || name === "flash";
}
function safeNext(next){
  if (typeof next !== "string" || !next.startsWith("/") || next.startsWith("//")) return HOME;
  const path = normPath(next);
  // Advisor pages and the desk books may be the page we send someone back to. Nothing else
  // (an off-site URL, or a public page) is accepted as `next`.
  if (isGated(path) || isDeskPage(path)) return path;
  return HOME;
}
function getCookie(request, name){
  const raw = request.headers.get("cookie") || "";
  for(const part of raw.split(";")){ const c = part.trim(); if(c.startsWith(name+"=")) return c.slice(name.length+1); }
  return "";
}

// ---- login page -------------------------------------------------------------
function gatePage(msg, next, status){
  const html = `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AlphaQuery for Advisors</title>
<meta name="robots" content="noindex, nofollow, noarchive">
<style>
 html,body{height:100%;margin:0;background:#0E2340;color:#FAF7F0;font-family:"Inter",-apple-system,system-ui,sans-serif}
 .wrap{min-height:100%;display:flex;align-items:center;justify-content:center;padding:20px}
 .card{width:100%;max-width:370px;background:#122c4f;border:1px solid #23406b;border-radius:16px;padding:36px 32px;box-shadow:0 24px 70px rgba(0,0,0,.45)}
 .brand{font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:#B8935A;font-weight:800;margin-bottom:6px}
 h1{font-size:18px;margin:0 0 3px;font-weight:700}
 .sub{font-size:12.5px;color:#9fb3d0;margin-bottom:24px;line-height:1.5}
 label{display:block;font-size:10.5px;text-transform:uppercase;letter-spacing:.09em;color:#9fb3d0;margin:14px 0 7px}
 input{width:100%;box-sizing:border-box;background:#0b1d38;border:1px solid #2a4870;border-radius:9px;color:#FAF7F0;font-size:15px;padding:12px 13px;outline:none}
 input:focus{border-color:#B8935A}
 button{width:100%;margin-top:22px;background:#B8935A;border:0;border-radius:9px;color:#0E2340;font-size:14px;font-weight:800;padding:12px;cursor:pointer}
 button:hover{background:#c9a56c}
 .err{color:#f2a5a0;font-size:12px;margin-top:14px;min-height:14px}
 .foot{margin-top:20px;font-size:10.5px;color:#6f86a8;line-height:1.5}
</style></head><body>
<div class="wrap"><form class="card" method="POST" action="/__gate">
 <div class="brand">AlphaQuery</div>
 <h1>For Advisors</h1>
 <div class="sub">Private research &amp; advisory. Enter the access code issued to your firm.</div>
 <label for="c">Access code</label>
 <input id="c" name="code" type="password" autocomplete="current-password" autofocus>
 <input type="hidden" name="next" value="${esc(safeNext(next))}">
 <button type="submit">Enter</button>
 <div class="err">${esc(msg)}</div>
 <div class="foot">Authorized viewers only · for informational use, not investment advice.</div>
</form></div></body></html>`;
  return new Response(html, { status: status || (msg ? 401 : 200),
    headers: { "content-type":"text/html;charset=utf-8", "cache-control":"no-store", "x-robots-tag": ROBOTS_TAG } });
}

function sessionCookie(value, maxAge){
  return `${COOKIE}=${value}; Path=/; Max-Age=${maxAge}; HttpOnly; Secure; SameSite=Lax`;
}

// ---- admin page: add/update a firm (master session only) --------------------
async function adminPage(env, opts){
  opts = opts || {};
  let firms = [];
  try {
    const rs = await env.CLIENTS_DB.prepare("SELECT firm_name, accent, brand_mode FROM clients WHERE active = 1 AND username NOT LIKE '\\_%' ESCAPE '\\' ORDER BY firm_name").all();
    if(rs && rs.results) firms = rs.results;
  } catch(e){}
  let hasMaster = false, hasDemo = false;
  try {
    const mr = await env.CLIENTS_DB.prepare("SELECT username FROM clients WHERE username IN ('_master','_demo')").all();
    if(mr && mr.results){ hasMaster = mr.results.some(r => r.username === '_master'); hasDemo = mr.results.some(r => r.username === '_demo'); }
  } catch(e){}
  const rows = firms.length
    ? firms.map(f => `<li><span class="sw" style="background:${esc(f.accent||'#B8935A')}"></span><b>${esc(f.firm_name)}</b> <span class="h">${esc(f.brand_mode)}</span></li>`).join("")
    : '<li class="none">No firms yet — add your first one above.</li>';
  const banner = opts.ok ? `<div class="ok">${opts.ok}</div>` : (opts.err ? `<div class="err">${esc(opts.err)}</div>` : "");
  const html = `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AQ Advisor · Manage firms</title>
<style>
 html,body{margin:0;background:#0E2340;color:#FAF7F0;font-family:"Inter",-apple-system,system-ui,sans-serif}
 .wrap{max-width:560px;margin:0 auto;padding:38px 20px}
 .card{background:#122c4f;border:1px solid #23406b;border-radius:16px;padding:30px 28px;box-shadow:0 24px 70px rgba(0,0,0,.4)}
 .brand{font-size:12px;letter-spacing:.16em;text-transform:uppercase;color:#B8935A;font-weight:800;margin-bottom:6px}
 h1{font-size:21px;margin:0 0 4px} .sub{font-size:13px;color:#9fb3d0;margin-bottom:20px;line-height:1.5}
 label{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:#9fb3d0;margin:16px 0 6px}
 input[type=text],select{width:100%;box-sizing:border-box;background:#0b1d38;border:1px solid #2a4870;border-radius:9px;color:#FAF7F0;font-size:15px;padding:11px 12px;outline:none}
 input:focus,select:focus{border-color:#B8935A}
 input[type=color]{width:100%;height:44px;background:#0b1d38;border:1px solid #2a4870;border-radius:9px;padding:3px;cursor:pointer}
 .row{display:flex;gap:14px} .row>div{flex:1}
 button{margin-top:24px;width:100%;background:#B8935A;border:0;border-radius:9px;color:#0E2340;font-size:15px;font-weight:800;padding:13px;cursor:pointer} button:hover{background:#c9a56c}
 .ok{background:#0f3d2e;border:1px solid #17714f;color:#a7f3cf;border-radius:10px;padding:13px 15px;font-size:13.5px;margin-bottom:18px;line-height:1.6;white-space:pre-line}
 .ok code{background:#08301f;color:#e8c98a;padding:2px 7px;border-radius:5px;font-size:13px}
 .err{background:#4a1414;border:1px solid #7a2020;color:#f2a5a0;border-radius:10px;padding:12px 15px;font-size:13.5px;margin-bottom:18px}
 .firms{margin-top:28px;border-top:1px solid #23406b;padding-top:16px}
 .firms h2{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:#9fb3d0;margin-bottom:10px}
 .firms ul{list-style:none;padding:0;margin:0} .firms li{padding:8px 0;font-size:14px;border-bottom:1px solid #1a3457;display:flex;align-items:center;gap:9px}
 .firms .sw{width:14px;height:14px;border-radius:4px;display:inline-block;flex:0 0 auto} .firms .h{color:#6f86a8;font-size:11.5px;margin-left:auto;text-transform:uppercase;letter-spacing:.05em}
 .firms .none{color:#6f86a8;justify-content:flex-start}
 .foot{margin-top:18px;font-size:11px;color:#6f86a8;line-height:1.5}
 .foot a{color:#B8935A}
</style></head><body><div class="wrap"><div class="card">
 <div class="brand">AlphaQuery</div>
 <h1>Manage firms</h1>
 <div class="sub">Add or update a firm login. You choose the access code — it is hashed and stored, and you give that same code to the firm. Re-adding a firm with the same name updates it (and resets its code).</div>
 ${banner}
 <form method="POST" action="/__admin">
  <input type="hidden" name="setup" value="${esc(opts.setup||"")}">
  <label>Firm name</label>
  <input type="text" name="firm" placeholder="Financial Health" value="${esc(opts.firm||"")}" autofocus required>
  <label>Access code — what they type to log in (make it unique &amp; hard to guess)</label>
  <input type="text" name="code" placeholder="e.g. FinHealth-Ridge-2026" required>
  <div class="row">
   <div><label>Accent color</label><input type="color" name="accent" value="${esc(opts.accent||"#0FA968")}"></div>
   <div><label>Branding</label><select name="mode">
     <option value="cobrand"${opts.mode!=="whitelabel"?" selected":""}>Co-brand · powered by AlphaQuery</option>
     <option value="whitelabel"${opts.mode==="whitelabel"?" selected":""}>White-label · their brand only</option>
   </select></div>
  </div>
  <button type="submit">Save firm</button>
 </form>
 <div class="firms"><h2>Current firms (${firms.length})</h2><ul>${rows}</ul></div>
 <div class="firms"><h2>Your master code ${hasMaster ? "· set ✓" : "· not set yet"}</h2>
  <div class="sub" style="margin:0 0 10px">This is <b>your own</b> code — it signs you into the plain (unbranded) site and lets you reach this Manage-firms page anytime. It is separate from any firm's code.</div>
  <form method="POST" action="/__admin">
   <input type="hidden" name="setup" value="${esc(opts.setup||"")}">
   <input type="text" name="mastercode" placeholder="Choose your master code (8+ characters)">
   <button type="submit">${hasMaster ? "Update my master code" : "Set my master code"}</button>
  </form>
 </div>
 <div class="firms"><h2>Free-look code ${hasDemo ? "· set ✓" : "· not set yet"}</h2>
  <div class="sub" style="margin:0 0 10px">One <b>shared</b> code you can hand to prospects. It lets them into the full platform to look around — <b>unbranded</b> (plain AlphaQuery), no firm identity, and it can&rsquo;t reach this page. Update or rotate it anytime.</div>
  <form method="POST" action="/__admin">
   <input type="hidden" name="setup" value="${esc(opts.setup||"")}">
   <input type="text" name="democode" placeholder="Choose a free-look code for prospects (8+ characters)">
   <button type="submit">${hasDemo ? "Update the free-look code" : "Set the free-look code"}</button>
  </form>
 </div>
 <div class="foot"><a href="${HOME}">← Back to the advisor site</a> &nbsp;·&nbsp; <a href="/__logout">Sign out</a></div>
</div></div></body></html>`;
  return new Response(html, { headers:{ "content-type":"text/html;charset=utf-8", "cache-control":"no-store" } });
}

// ---- co-brand injection -----------------------------------------------------
class HeadInject {
  constructor(snippet){ this.snippet = snippet; }
  element(el){ el.append(this.snippet, { html: true }); }
}
function brandSnippet(client){
  const t = {
    firm: client ? (client.firmName || "") : "",
    accent: client ? (client.accent || "") : "",
    mode: client ? (client.brandMode || "cobrand") : "master",
    logo: client ? (client.logo || "") : ""
  };
  // apply the accent immediately (in <head>) to avoid a flash of the default gold before TENANT_JS runs
  return `<script>window.__TENANT=${JSON.stringify(t)};try{if(window.__TENANT.accent)document.documentElement.style.setProperty('--accent',window.__TENANT.accent);}catch(e){}</script>`;
}

// Same rule as /api/brief: the master session, or a username listed in DESK_USERS.
// An advisor firm login is not the desk (firewall).
function isDeskUser(env, session){
  return deskUser(session, env && env.DESK_USERS);
}

const RL = new Map();
function tooFast(request, bucket, limit){
  const ip = (request.headers.get("cf-connecting-ip") || request.headers.get("x-forwarded-for") || "unknown").split(",")[0].trim();
  if(RL.size > 5000) RL.clear();
  return rateLimit(RL, bucket + "|" + ip, limit, ASK_WINDOW_MS);
}
function tooFastResponse(hit){
  return new Response(JSON.stringify({ error:"Too many requests. Try again in a few minutes." }), {
    status: 429,
    headers: { "content-type":"application/json", "cache-control":"no-store", "retry-after": String(hit.retry || 60), "x-robots-tag": ROBOTS_TAG },
  });
}
async function readJsonLimited(request){
  const cl = Number(request.headers.get("content-length") || 0);
  if(cl > ASK_MAX_BODY) return { error:"too_large" };
  // Stop reading once the cap is passed, so a missing Content-Length cannot buffer a huge body.
  let raw = "";
  if(request.body && request.body.getReader){
    const reader = request.body.getReader();
    const dec = new TextDecoder();
    try {
      while(true){
        const step = await reader.read();
        if(step.done) break;
        raw += dec.decode(step.value, { stream:true });
        if(raw.length > ASK_MAX_BODY) return { error:"too_large" };
      }
      raw += dec.decode();
    } finally { try { await reader.cancel(); } catch(e){} }
  } else {
    raw = await request.text();
    if(raw.length > ASK_MAX_BODY) return { error:"too_large" };
  }
  try { return { json: raw ? JSON.parse(raw) : null }; }
  catch(e){ return { error:"bad" }; }
}

class RobotsInject {
  constructor(tag){ this.tag = tag || ROBOTS_TAG; }
  element(el){ el.append('<meta name="robots" content="' + this.tag + '">', { html: true }); }
}
function stamp(res, nostore, robotsTag){
  const h = new Headers(res.headers);
  h.set("x-robots-tag", robotsTag || ROBOTS_TAG);
  if(nostore){ h.set("cache-control", "private, no-store"); h.set("cdn-cache-control", "no-store"); h.set("vary", "cookie"); }
  return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
}
function notFound(){
  const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="robots" content="noindex, nofollow, noarchive"><title>Not found</title></head><body><p>Not found.</p></body></html>`;
  return new Response(html, { status: 404, headers: { "content-type":"text/html; charset=utf-8", "cache-control":"no-store", "x-robots-tag": ROBOTS_TAG } });
}
function robotsTxt(){
  const body = [
    "User-agent: *",
    "Allow: /advisor",
    "Allow: /advisor.html",
    "Allow: /favicon.ico",
    "Allow: /favicon.svg",
    "Allow: /favicon.png",
    "Allow: /og-advisors.png",
    "Disallow: /",
    "",
  ].join("\n");
  return new Response(body, { status: 200, headers: { "content-type":"text/plain; charset=utf-8", "cache-control":"public, max-age=3600", "x-robots-tag": ROBOTS_INDEX } });
}
let PROBE = null;
async function fallbackProbe(env, origin){
  if(PROBE) return PROBE;
  const res = await env.ASSETS.fetch(new Request(origin + "/__aq_missing_probe"));
  const buf = await res.arrayBuffer();
  // 480 bytes separates the research home (the catch-all body) from every other page checked on 2026-12-05.
  PROBE = { status: res.status, len: buf.byteLength, head: new TextDecoder().decode(buf.slice(0, 480)) };
  return PROBE;
}
async function readHead(res, n){
  if(!res.body || !res.body.getReader) return "";
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let head = "";
  try {
    while(head.length < n){
      const step = await reader.read();
      if(step.done) break;
      head += dec.decode(step.value, { stream: true });
    }
  } finally { try { await reader.cancel(); } catch(e){} }
  return head.slice(0, n);
}
function decorateHtml(res, client, robotsTag){
  const ct = res.headers.get("content-type") || "";
  if(!ct.includes("text/html")) return res;
  let rw = new HTMLRewriter().on("head", new RobotsInject(robotsTag));
  if(client) rw = rw.on("head", new HeadInject(brandSnippet(client)));
  return rw.transform(res);
}

export default {
  async fetch(request, env){
    const res = await handleFetch(request, env);
    const h = new Headers(res.headers);
    if(!h.has("x-robots-tag")) h.set("x-robots-tag", robotsTagFor(new URL(request.url).pathname));
    return new Response(res.body, { status: res.status, statusText: res.statusText, headers: h });
  }
};

async function handleFetch(request, env){
    const url = new URL(request.url);
    // Retired advisor URLs. Idea Lab is the one page. The worker answers even if
    // web/_redirects was not regenerated on this deploy.
    const legacyAdvisor = {
      "/advisor_intake": "/advisor_idea_lab.html",
      "/advisor_intake.html": "/advisor_idea_lab.html",
      "/advisor_query": "/advisor_idea_lab.html",
      "/advisor_query.html": "/advisor_idea_lab.html",
    };
    const legacyTo = legacyAdvisor[url.pathname.toLowerCase()];
    if(legacyTo){
      return new Response(null, { status:301, headers:{ location: legacyTo, "cache-control":"public, max-age=3600", "x-robots-tag": ROBOTS_TAG } });
    }

    // ---- login page -------------------------------------------------------
    if(request.method === "GET" && url.pathname === "/__gate"){
      const next = safeNext((url.searchParams.get("next") || HOME).toString());
      return gatePage("", next);
    }

    // ---- login submission -------------------------------------------------
    if(request.method === "POST" && url.pathname === "/__gate"){
      const hit = tooFast(request, "gate", GATE_LIMIT);
      if(!hit.ok) return gatePage("Too many attempts. Wait a few minutes and try again.", HOME, 429);
      const form = await request.formData();
      const code = (form.get("code")||"").toString();
      const next = safeNext((form.get("next")||"").toString());

      // 1) the code itself identifies the firm — match it against each firm's stored hash
      if(code){
        const clients = await getAllClients(env);
        for(const c of clients){
          if(c.salt && c.hash){
            const got = await pbkdf2Hex(code, c.salt);
            if(timingSafeEq(got, c.hash)){
              const token = await signSession(env, { u: c.username, exp: Math.floor(Date.now()/1000)+MAXAGE });
              return new Response(null, { status:302, headers:{ "location":next, "set-cookie":sessionCookie(token, MAXAGE), "cache-control":"no-store" } });
            }
          }
        }
      }
      // 2) master fallback (your own access) — the master code, unbranded session
      const master = (env.ACCESS_CODE||"").trim();
      if(master && code === master){
        const token = await signSession(env, { u: "_master", exp: Math.floor(Date.now()/1000)+MAXAGE });
        return new Response(null, { status:302, headers:{ "location":next, "set-cookie":sessionCookie(token, MAXAGE), "cache-control":"no-store" } });
      }
      return gatePage("Incorrect access code.", next);
    }

    // ---- logout -----------------------------------------------------------
    if(url.pathname === "/__logout"){
      return new Response(null, { status:302, headers:{ "location":HOME, "set-cookie":`${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax`, "cache-control":"no-store" } });
    }

    // ---- admin: add/update a firm (master session OR one-time setup token) --
    if(url.pathname === "/__admin"){
      const s = await readSession(env, getCookie(request, COOKIE));
      const form = (request.method === "POST") ? await request.formData() : null;
      const setupGiven = (url.searchParams.get("setup") || (form && form.get("setup")) || "").toString();
      const bySetup = !!SETUP_TOKEN && setupGiven === SETUP_TOKEN;
      const authed = (s && s.u === "_master") || bySetup;
      if(!authed){
        return gatePage("Enter your master access code to manage firms.", "/__admin");
      }
      const setupTok = bySetup ? SETUP_TOKEN : "";   // keep the form authorized on submit
      if(request.method === "POST"){
        // set/reset the master code (Brad's own login) — stored as the special "_master" row
        const mastercode = (form.get("mastercode")||"").toString();
        if(mastercode){
          if(mastercode.length < 8) return adminPage(env, { err:"Master code must be at least 8 characters.", setup:setupTok });
          const msalt = bytesToHex(crypto.getRandomValues(new Uint8Array(16)));
          const mhash = await pbkdf2Hex(mastercode, msalt);
          try {
            await env.CLIENTS_DB
              .prepare("INSERT OR REPLACE INTO clients (username, salt, hash, firm_name, logo, accent, brand_mode, active) VALUES ('_master', ?1, ?2, '(master)', '', '#B8935A', 'cobrand', 1)")
              .bind(msalt, mhash).run();
          } catch(e){
            return adminPage(env, { err:"Could not save the master code — " + (e.message||e), setup:setupTok });
          }
          return adminPage(env, { ok:"✓ Your master code is set. Use it to sign in to the site, and to open this Manage-firms page anytime (no setup link needed).", setup:setupTok });
        }
        // set/reset the shared free-look code (prospects) — stored as "_demo", UNBRANDED (empty firm), no admin access
        const democode = (form.get("democode")||"").toString();
        if(democode){
          if(democode.length < 8) return adminPage(env, { err:"Free-look code must be at least 8 characters.", setup:setupTok });
          const dsalt = bytesToHex(crypto.getRandomValues(new Uint8Array(16)));
          const dhash = await pbkdf2Hex(democode, dsalt);
          try {
            await env.CLIENTS_DB
              .prepare("INSERT OR REPLACE INTO clients (username, salt, hash, firm_name, logo, accent, brand_mode, active) VALUES ('_demo', ?1, ?2, '', '', '', 'cobrand', 1)")
              .bind(dsalt, dhash).run();
          } catch(e){
            return adminPage(env, { err:"Could not save the free-look code — " + (e.message||e), setup:setupTok });
          }
          return adminPage(env, { ok:`✓ Free-look code set. Hand it to prospects with the link ${url.origin}${HOME} — they'll see the full platform, unbranded.`, setup:setupTok });
        }
        const firm = (form.get("firm")||"").toString().trim();
        const code = (form.get("code")||"").toString();
        const accent = (form.get("accent")||"#0FA968").toString().trim();
        const mode = ((form.get("mode")||"cobrand").toString() === "whitelabel") ? "whitelabel" : "cobrand";
        let err = "";
        if(!firm) err = "Enter a firm name.";
        else if(code.length < 8) err = "Access code must be at least 8 characters.";
        if(err) return adminPage(env, { err, firm, accent, mode, setup:setupTok });
        const username = (firm.toLowerCase().replace(/[^a-z0-9]+/g, "") || ("firm" + Date.now())).slice(0, 40);
        const salt = bytesToHex(crypto.getRandomValues(new Uint8Array(16)));
        const hash = await pbkdf2Hex(code, salt);
        try {
          await env.CLIENTS_DB
            .prepare("INSERT OR REPLACE INTO clients (username, salt, hash, firm_name, logo, accent, brand_mode, active) VALUES (?1, ?2, ?3, ?4, '', ?5, ?6, 1)")
            .bind(username, salt, hash, firm, accent, mode).run();
        } catch(e){
          return adminPage(env, { err: "Could not save — is the database connected? " + (e.message||e), firm, accent, mode, setup:setupTok });
        }
        const ok = `✓ “${esc(firm)}” is live. Send them these two things:\nLink:  ${url.origin}${HOME}\nAccess code:  <code>${esc(code)}</code>`;
        return adminPage(env, { ok, setup:setupTok });
      }
      return adminPage(env, { setup:setupTok });
    }

    // ---- public health check (2026-09-27): is the client-login database wired and readable? -------------
    // Firm logins match codes against CLIENTS_DB. If a deploy ever drops the D1 binding, every firm code fails
    // while the master ACCESS_CODE still works - so the failure is invisible to the owner. Booleans only: no
    // usernames, firm names or counts leave the worker.
    if(url.pathname === "/__health"){
      const h = { d1_bound: !!(env.CLIENTS_DB && env.CLIENTS_DB.prepare), d1_readable: false, firm_logins_available: false,
                  session_secret_set: !!env.SESSION_SECRET };
      if(h.d1_bound){
        try {
          const r = await env.CLIENTS_DB.prepare("SELECT COUNT(*) AS n FROM clients WHERE active = 1 AND username NOT LIKE '\\_%' ESCAPE '\\'").first();
          h.d1_readable = true; h.firm_logins_available = !!(r && r.n > 0);
        } catch(e){}
      }
      return new Response(JSON.stringify(h), { headers:{ "content-type":"application/json", "cache-control":"no-store" } });
    }

    // ---- IDEA INTAKE (2026-09-27): advisors put ideas into the RESEARCH engine ----------------------------
    // Research only. Submitted ideas are stored in D1 table `intake`, run by intake_run.py (the truth test:
    // episodes, base rate, significance) and returned as a brief private to the submitting firm. Nothing here
    // or in the processor feeds AQI trading - the firewall is by design.
    if(url.pathname === "/api/intake" || url.pathname.startsWith("/api/intake/")){
      const J = (o, st) => new Response(JSON.stringify(o), { status: st || 200, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      const s = await readSession(env, getCookie(request, COOKIE));
      if(!s) return J({ error:"Please sign in." }, 401);
      if(s.u === "_demo") return J({ error:"The free-look access is read-only. Ask us for a firm login to submit ideas." }, 403);
      if(!(env.CLIENTS_DB && env.CLIENTS_DB.prepare)) return J({ error:"The idea store is unavailable right now." }, 503);
      const DB = env.CLIENTS_DB;
      if(url.pathname === "/api/intake" && request.method === "POST"){
        let b; try { b = await request.json(); } catch(e){ return J({ error:"Bad request." }, 400); }
        const kind = String(b.kind || "");
        if(!["ma_cross", "move", "gap", "calendar", "freeform"].includes(kind)) return J({ error:"Pick a test type." }, 400);
        const tk = String(b.ticker || "").toUpperCase().replace(/[^A-Z0-9.\-=^\/]/g, "").slice(0, 25);
        const q = String(b.question || "").slice(0, 1500);
        const P = {};
        const num = (k, lo, hi) => { const v = Number(b[k]); if(!Number.isFinite(v) || v < lo || v > hi) throw new Error(k); return v; };
        try {
          if(kind === "calendar"){
            if(!tk) throw new Error("ticker");
            P.month = Math.round(num("month", 0, 13)); P.last = Math.round(num("last", 0, 10)); P.first = Math.round(num("first", 0, 10));
            if(P.last + P.first < 1) throw new Error("window (pick at least one day)");
          }
          else if(kind !== "freeform"){ if(!tk) throw new Error("ticker"); P.h = Math.round(num("h", 1, 63));
            if(b.month != null && b.month !== "" && Number(b.month) !== 0) P.month = Math.round(num("month", 1, 12)); }
          if(kind === "ma_cross"){ P.ma = Math.round(num("ma", 5, 250)); P.side = b.side === "below" ? "below" : "above"; }
          if(kind === "move"){ P.days = Math.round(num("days", 1, 63)); P.pct = num("pct", -60, 60); if(P.pct === 0) throw new Error("pct"); }
          if(kind === "gap"){ if(tk.includes("/")) throw new Error("ticker (gaps need a single symbol)"); P.pct = num("pct", -30, 30); if(P.pct === 0) throw new Error("pct"); }
          if(kind === "freeform" && q.trim().length < 10) throw new Error("question");
        } catch(e){ return J({ error:"Check the " + e.message + " field." }, 400); }
        const pend = await DB.prepare("SELECT COUNT(*) AS n FROM intake WHERE username = ?1 AND status IN ('pending','running','queued')").bind(s.u).first();
        if(pend && pend.n >= 10) return J({ error:"You have 10 ideas in the queue. Please wait for some to finish." }, 429);
        const id = crypto.randomUUID(); const now = new Date().toISOString().slice(0, 19).replace("T", " ");
        await DB.prepare("INSERT INTO intake (id, username, created, kind, ticker, params, question, status, updated) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?3)")
          .bind(id, s.u, now, kind, tk, JSON.stringify(P), q, kind === "freeform" ? "queued" : "pending").run();
        return J({ ok:true, id });
      }
      if(url.pathname === "/api/intake" && request.method === "GET"){
        const rs = await DB.prepare("SELECT id, created, kind, ticker, params, question, status, verdict, summary, updated FROM intake WHERE username = ?1 ORDER BY created DESC LIMIT 60").bind(s.u).all();
        return J({ items: (rs && rs.results) || [] });
      }
      // instant run (2026-09-27): the page calls this right after submitting. Any failure leaves the idea PENDING for
      // intake_run.py (which also re-takes a "running" row left >5 min, e.g. if Cloudflare cut this request off mid-run).
      const runM = url.pathname.match(/^\/api\/intake\/([a-f0-9\-]{36})\/run$/);
      if(runM && request.method === "POST"){
        const r0 = await DB.prepare("SELECT id, username, kind, ticker, params, question, status FROM intake WHERE id = ?1").bind(runM[1]).first();
        if(!r0 || (r0.username !== s.u && s.u !== "_master")) return J({ error:"Not found." }, 404);
        if(r0.status !== "pending") return J({ status:r0.status });
        const ts = () => new Date().toISOString().slice(0, 19).replace("T", " ");
        const claim = await DB.prepare("UPDATE intake SET status = 'running', updated = ?2 WHERE id = ?1 AND status = 'pending'").bind(r0.id, ts()).run();
        if(!claim || !claim.meta || claim.meta.changes !== 1) return J({ status:"running" });
        try {
          const P = JSON.parse(r0.params || "{}");
          const R = await engRun(r0.kind, r0.ticker, P);
          const html = engBrief(r0, R);
          const hh = r0.kind === "calendar" ? (P.last || 0) + (P.first || 0) : P.h;
          const summary = R.n ? `${R.verdict}: up ${Math.round(R.up)}% vs ${Math.round(R.bup)}% base over ${hh} sessions, ${R.n} episodes` : R.verdict;
          await DB.prepare("UPDATE intake SET status = 'done', verdict = ?2, summary = ?3, brief_html = ?4, error = NULL, engine = 'worker', parity = NULL, updated = ?5 WHERE id = ?1")
            .bind(r0.id, R.verdict, summary, html, ts()).run();
          return J({ status:"done", verdict:R.verdict, summary });
        } catch(e){
          await DB.prepare("UPDATE intake SET status = 'pending', updated = ?2 WHERE id = ?1").bind(r0.id, ts()).run();
          return J({ status:"pending", note:"The instant run could not finish; the idea stays in the queue and runs within 30 minutes." });
        }
      }
      const id = url.pathname.slice("/api/intake/".length).replace(/[^a-f0-9\-]/g, "");
      const row = id ? await DB.prepare("SELECT username, status, brief_html FROM intake WHERE id = ?1").bind(id).first() : null;
      if(!row || (row.username !== s.u && s.u !== "_master")) return J({ error:"Not found." }, 404);
      if(row.status !== "done" || !row.brief_html) return J({ error:"This brief is not ready yet." }, 409);
      const who = s.u === "_master" ? null : await getClient(env, s.u);
      return new HTMLRewriter().on("head", new HeadInject(brandSnippet(who)))
        .transform(new Response(row.brief_html, { headers:{ "content-type":"text/html;charset=utf-8", "cache-control":"no-store" } }));
    }

    // ---- QUERY LAB API (2026-10-09): plain-English MA-stretch questions, answered instantly --------------
    // POST {q} parses the question; POST {spec} re-runs edited fields. Any signed-in session except the free-look demo:
    // The research Query Lab engine. Advisor Idea Lab uses /api/ask instead. Computed live and
    // never stored, so nothing an advisor asks reaches the desk (firewall).
    if(url.pathname === "/api/query"){
      const J = (o, st) => new Response(JSON.stringify(o), { status: st || 200, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      if(request.method !== "POST") return J({ error:"POST a question." }, 405);
      // Public research tool (rules parser, nothing stored). Rate-limited so one caller cannot
      // run the history engine without bound. The Claude reader is not on this route.
      const hit = tooFast(request, "ask", ASK_LIMIT);
      if(!hit.ok) return tooFastResponse(hit);
      const got = await readJsonLimited(request);
      if(got.error === "too_large") return J({ error:"Request too large." }, 413);
      if(got.error) return J({ error:"Bad request." }, 400);
      let b = got.json; if(!b || typeof b !== "object") return J({ error:"Bad request." }, 400);
      let spec, parsed = null;
      try {
        if(b.spec) spec = qlClean(b.spec);
        else {
          parsed = qlParse(b.q);
          if(!parsed.ticker) return J({ error:"I couldn't find a ticker. Write it in capitals (KBWB) or as a ratio (KBWB/SPY).", parsed }, 400);
          if(parsed.thr == null) return J({ error:"I couldn't find a threshold. Add a % distance from the MA, e.g. -5%.", parsed }, 400);
          spec = qlClean(parsed); spec.notes = parsed.notes; spec.q = parsed.q;
        }
      } catch(e){ return J({ error:String(e.message || e), parsed }, 400); }
      try { return J(await qlRun(spec)); }
      catch(e){ return J({ error:String(e.message || e), spec }, 502); }
    }

    // ---- NAME REPORT + ASK (2026-10-10): any condition question, graded by the truth test ------------------
    // POST /api/report {ticker} -> overview + standard studies. POST /api/ask {q} reads the question (Claude when
    // ANTHROPIC_API_KEY is set, else the built-in rules) and runs it; POST /api/ask {spec} re-runs edited conditions.
    // Any signed-in session (opened to all 2026-10-11). Nothing is stored.
    if(url.pathname === "/api/report" || url.pathname === "/api/ask"){
      QM_ENV = env; QM_ORIGIN = url.origin;
      const J = (o, st) => new Response(JSON.stringify(o), { status: st || 200, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      if(request.method !== "POST") return J({ error:"POST only." }, 405);
      const s = await readSession(env, getCookie(request, COOKIE));
      // Public research tool. The Claude reader (paid API) runs only for signed-in firm / master
      // sessions; anonymous and free-look visitors get the built-in rules reader, so a public page cannot run up the API bill.
      // A per-IP cap and a body-size cap stop a single caller from running the history engine without bound.
      const hit = tooFast(request, "ask", ASK_LIMIT);
      if(!hit.ok) return tooFastResponse(hit);
      const got = await readJsonLimited(request);
      if(got.error === "too_large") return J({ error:"Request too large." }, 413);
      if(got.error) return J({ error:"Bad request." }, 400);
      let b = got.json; if(!b || typeof b !== "object") return J({ error:"Bad request." }, 400);
      const useClaude = !!(s && s.u !== "_demo" && env.ANTHROPIC_API_KEY);
      if(url.pathname === "/api/report"){
        const tk = String(b.ticker || "").toUpperCase().replace(/[^A-Z0-9.\-=^\/]/g, "").slice(0, 25);
        if(!tk) return J({ error:"Name a ticker." }, 400);
        try { return J(await qcReport(tk)); } catch(e){ return J({ error:String(e.message || e) }, 502); }
      }
      // EARNINGS HEDGE MODE (2026-10-20): {hedge:{ticker, shares, expiry}} re-runs the panel; a hedge question is routed here before the condition reader
      if(b.hedge || (!b.spec && b.q)){
        const hi = b.hedge || qhIntent(String(b.q || "").slice(0, 400));
        if(hi){
          if(!hi.ticker) return J({ error:"Name the stock to hedge in capitals (e.g. hedge 3,000 shares of SPCX into earnings)." }, 400);
          try { const R = await qhHedge(hi); if(hi.defaulted_shares) R.notes.unshift("No share count in the question - 100 shares assumed; change it above."); R.reader = b.hedge ? "edited" : "rules"; return J(R); }
          catch(e){ return J({ error:String(e.message || e) }, 502); }
        }
      }
      // INTRADAY mode (2026-10-29): "QQQ down 1.3% after 3 hours of trading" -> the half-hour panel; {intraday:{ticker, at, side, pct, ref, start}} re-runs it
      if(b.intraday || (!b.spec && b.q)){
        const ii = b.intraday || qiIntent(String(b.q || "").slice(0, 400));
        if(ii){
          if(!ii.ticker) return J({ error:"Name the ticker in capitals (e.g. QQQ down 1.3% after 3 hours of trading)." }, 400);
          const sp = { ticker: String(ii.ticker).toUpperCase().slice(0, 12), at: QI_CPS.includes(ii.at) ? ii.at : "12:30", side: ii.side === "up" ? "up" : "down",
                       pct: Math.min(50, Math.max(0, +ii.pct || 0)), ref: ii.ref === "open" ? "open" : "pc", start: /^\d{4}-\d{2}-\d{2}$/.test(ii.start || "") ? ii.start : null,
                       offhi: ii.offhi != null && ii.offhi !== "" && +ii.offhi > 0 ? Math.min(50, +ii.offhi) : null, offlo: ii.offlo != null && ii.offlo !== "" && +ii.offlo > 0 ? Math.min(50, +ii.offlo) : null };
          try { const R = await qiRun(sp); R.reader = b.intraday ? "edited" : "rules"; return J(R); }
          catch(e){ return J({ error:String(e.message || e), spec: sp }, 502); }
        }
      }
      let spec, parsed = null, reader = "edited";
      try {
        if(b.spec) spec = qcClean(b.spec);
        else {
          const q = String(b.q || "").slice(0, 400);
          if(q.trim().length < 3) return J({ error:"Ask a question." }, 400);
          if(useClaude){
            try { parsed = await qcParseClaude(env.ANTHROPIC_API_KEY, q, new Date().toISOString().slice(0, 10)); reader = "claude"; }
            catch(e){ parsed = qcParseRules(q); reader = "rules"; parsed.notes.push("Claude could not read it (" + String(e.message || e).slice(0, 120) + "), so the built-in rules did."); }
          } else { parsed = qcParseRules(q); reader = "rules"; }
          if(b.ticker && !parsed.ticker) parsed.ticker = String(b.ticker);
          if(!parsed.ticker) return J({ error:"I couldn't find a ticker. Write it in capitals (PLTR) or as a ratio (KBWB/SPY).", parsed, reader }, 400);
          if(!parsed.conditions || !parsed.conditions.length) return J({ error:"I couldn't find a condition to test. Add one below, or rephrase.", parsed, reader }, 400);
          spec = qcClean(parsed);
          const mw = qmMissedPeriod(q, spec); if(mw) spec.warn = mw;
        }
      } catch(e){ return J({ error:String(e.message || e), parsed, reader }, 400); }
      try {
        if(spec.ticker === QE_TICKER){ const R = await qePooled(spec); R.reader = reader; return J(R); }
        let R = await qcRun(spec); R.reader = reader;
        const wantS = b.structures || (!b.spec && qsIntent(b.q));
        if(wantS){
          try { R = await qsAttach(spec, R, typeof b.structures === "object" ? b.structures : {}); }
          catch(e){ R.structures = { mode:"structures", error:String(e.message || e) }; }
        }
        return J(R);
      }
      catch(e){ return J({ error:String(e.message || e), spec, reader }, 502); }
    }

    // ---- QUERY MACHINE briefs (Brad 2026-10-14): a research result turned into a trading brief, sent to the desk ----------------
    // POST /api/brief {brief} stores it in D1 qm_briefs (status 'new'); qm_ingest.py on the trading machine pulls 'new' rows and stages
    // them on the AQI terminal. DESK ONLY: the master session or a username listed in DESK_USERS - an advisor session can never send
    // (firewall: advisor-submitted ideas must not reach the desk). GET /api/brief lists the last 30 for the same sessions.
    if(url.pathname === "/api/brief"){
      const J = (o, st) => new Response(JSON.stringify(o), { status: st || 200, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      const s = await readSession(env, getCookie(request, COOKIE));
      if(!isDeskUser(env, s)) return J({ error:"Sign in as the desk to send briefs to the trading system." }, 403);
      if(!(env.CLIENTS_DB && env.CLIENTS_DB.prepare)) return J({ error:"The brief store is not bound on this deploy." }, 500);
      await env.CLIENTS_DB.prepare("CREATE TABLE IF NOT EXISTS qm_briefs (id TEXT PRIMARY KEY, created TEXT, username TEXT, ticker TEXT, direction TEXT, horizon INTEGER, verdict TEXT, payload TEXT, status TEXT)").run();
      if(request.method === "GET"){
        const rs = await env.CLIENTS_DB.prepare("SELECT id, created, ticker, direction, horizon, verdict, status FROM qm_briefs ORDER BY created DESC LIMIT 30").all();
        return J({ briefs: rs.results || [] });
      }
      if(request.method !== "POST") return J({ error:"POST or GET." }, 405);
      let b; try { b = await request.json(); } catch(e){ return J({ error:"Bad request." }, 400); }
      const br = b && b.brief; if(!br || typeof br !== "object") return J({ error:"No brief." }, 400);
      // A size is allowed only when the Honest check scored the idea and called it long or short.
      const honest = br.honest, sized = honest && honest.scored === true && (honest.action === "long" || honest.action === "short");
      if(!sized && br.sizing && typeof br.sizing === "object"){
        br.sizing.blend = 0; br.sizing.kelly = 0; br.sizing.brier = 0; br.sizing.blend_raw = 0; br.sizing.tier = "skip";
        if("risk_pct_nav" in br.sizing) br.sizing.risk_pct_nav = 0;
      }
      const payload = JSON.stringify(br); if(payload.length > 400000) return J({ error:"The brief is too large." }, 413);
      const id = "qm_" + new Date().toISOString().replace(/[-:TZ.]/g, "").slice(0, 14) + "_" + bytesToHex(crypto.getRandomValues(new Uint8Array(3)));
      const now = new Date().toISOString().replace("T", " ").slice(0, 19);
      await env.CLIENTS_DB.prepare("INSERT INTO qm_briefs (id, created, username, ticker, direction, horizon, verdict, payload, status) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, 'new')")
        .bind(id, now, s.u, String(br.ticker || "").slice(0, 25), String(br.direction || "").slice(0, 10), Number(br.horizon) || null, String(br.verdict || "").slice(0, 40), payload).run();
      return J({ ok:true, id, created: now });
    }

    // ---- whoami (debug/health; any authenticated session) -----------------
    if(url.pathname === "/__whoami"){
      const s = await readSession(env, getCookie(request, COOKIE));
      if(!s) return new Response(JSON.stringify({ auth:false }), { status:401, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      const c = s.u === "_master" ? null : await getClient(env, s.u);
      return new Response(JSON.stringify({ auth:true, user:s.u, firm:c&&c.firmName||null, mode:c?(c.brandMode||"cobrand"):"master", accent:c&&c.accent||null }, null, 2),
        { headers:{ "content-type":"application/json", "cache-control":"no-store" } });
    }

    // ---- price proxy for the Spread Lab custom-pair lookup (auth required) --
    // Off-universe tickers: the browser asks the worker for daily closes, which
    // it fetches from Yahoo (same source yfinance uses for the nightly build),
    // adjusted-close, ~6y, cached ~12h at the edge. Session required so it is
    // not an open proxy; ticker is sanitized to block SSRF/abuse.
    if(url.pathname === "/__series" || url.pathname === "/__px"){
      // Any signed-in session (firm, master, or free-look). Anonymous callers are not an open
      // Yahoo proxy. In-universe pairs still come from /data/pair_universe.json with no call here.
      const hit = tooFast(request, "series", SERIES_LIMIT);
      if(!hit.ok) return tooFastResponse(hit);
      const s = await readSession(env, getCookie(request, COOKIE));
      if(!s) return new Response(JSON.stringify({ error:"Sign in to look up a price series." }), { status:401, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      const t = (url.searchParams.get("t")||"").toUpperCase().replace(/[^A-Z0-9.\-=^]/g,"").slice(0,12);
      if(!t) return new Response(JSON.stringify({ error:"bad ticker" }), { status:400, headers:{ "content-type":"application/json" } });
      const useCache = (typeof caches !== "undefined") && caches.default;
      const ckey = new Request(url.origin + "/__series?t=" + t);
      if(useCache){ const hit = await caches.default.match(ckey); if(hit) return hit; }
      try{
        const y = await fetch("https://query1.finance.yahoo.com/v8/finance/chart/" + encodeURIComponent(t) + "?range=6y&interval=1d",
          { headers:{ "User-Agent":"Mozilla/5.0" }, cf:{ cacheTtl:43200, cacheEverything:true } });
        if(!y.ok) throw new Error("upstream " + y.status);
        const j = await y.json();
        const r = j && j.chart && j.chart.result && j.chart.result[0];
        if(!r || !r.timestamp) throw new Error("no data for " + t);
        const q = (r.indicators && r.indicators.quote && r.indicators.quote[0]) || {};
        const adj = r.indicators && r.indicators.adjclose && r.indicators.adjclose[0] && r.indicators.adjclose[0].adjclose;
        const cl = adj || q.close || [];
        const dates = [], close = [];
        for(let i=0;i<r.timestamp.length;i++){
          const c = cl[i]; if(c == null) continue;
          dates.push(new Date(r.timestamp[i]*1000).toISOString().slice(0,10));
          close.push(Math.round(c*1e4)/1e4);
        }
        if(!close.length) throw new Error("empty series for " + t);
        const out = new Response(JSON.stringify({ t, dates, close }), { headers:{ "content-type":"application/json", "cache-control":"private, max-age=43200" } });
        if(useCache) await caches.default.put(ckey, out.clone());
        return out;
      }catch(e){
        return new Response(JSON.stringify({ error:String((e&&e.message)||e), t }), { status:502, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      }
    }

    // ---- desk books (positions, fills, P&L, risk, plans) -------------------
    // Same session as /api/brief. Research pages are not in this list. The check
    // runs on the path, so a rebuild that rewrites production.html stays gated.
    if(accessFor(url.pathname) === "desk"){
      const s = await readSession(env, getCookie(request, COOKIE));
      if(!isDeskUser(env, s)){
        const path = normPath(url.pathname);
        if(request.method === "GET" && !path.toLowerCase().startsWith("/data/"))
          return gatePage("Sign in with the desk access code to view this book.", path);
        return new Response(JSON.stringify({ error:"Sign in as the desk to view this." }), { status:403, headers:{ "content-type":"application/json", "cache-control":"no-store" } });
      }
      return serveAsset(request, env, url, null, true);
    }

    // Research and Advisor pages stay public. isGated only means "add the firm's
    // branding when that firm is signed in". It is not a login wall.
    let client = null;
    if(isGated(url.pathname)){
      const session = await readSession(env, getCookie(request, COOKIE));
      client = (!session || session.u === "_master") ? null : await getClient(env, session.u);
    }
    return serveAsset(request, env, url, client, false);
}

async function serveAsset(request, env, url, client, nostore){
  if(request.method !== "GET" && request.method !== "HEAD") return notFound();
  const path = normPath(url.pathname);
  if(path.toLowerCase() === "/robots.txt") return robotsTxt();
  const getReq = request.method === "HEAD" ? new Request(request.url, { method:"GET", headers: request.headers }) : request;
  const res = await env.ASSETS.fetch(getReq);
  if(res.status === 404 || res.status === 410) return notFound();
  const home = isHomePath(path);
  if(!home && res.status === 200){
    const probe = await fallbackProbe(env, url.origin);
    const clen = res.headers.get("content-length");
    const len = clen == null ? null : Number(clen);
    let head = null;
    if(probe.status === 200 && (len == null || len === probe.len)) head = await readHead(res.clone(), probe.head.length);
    if(isSoft404(path, res.status, len, head, probe)) return notFound();
  }
  const robotsTag = robotsTagFor(path);
  let out = decorateHtml(stamp(res, nostore, robotsTag), client, robotsTag);
  if(request.method === "HEAD") return new Response(null, { status: out.status, headers: out.headers });
  return out;
}
