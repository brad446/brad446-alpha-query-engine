// Desk-path policy for the public research site. web/_worker.js enforces this on every
// request. The nightly and hourly builds rewrite web/*.html and web/data/*.json and
// then upload the whole folder, so a gate that only edits today's HTML does not hold.
// A new book page or ledger file has to be named here or that deploy publishes it.
//
// Public on purpose: Flash, the Research Cockpit, Query Machine, the scanners, and
// research JSON such as /data/cockpit.json, stretch histories, and pair universes.
// Desk means a live or model book: positions, fills, marks, P&L, account checks,
// deploy plans, or a portfolio / risk book. The sign-in is the same desk session as
// POST /api/brief (master cookie, or a username in DESK_USERS). Advisor firm logins
// are not the desk.

export const ROBOTS_TAG = "noindex, nofollow, noarchive";
export const ROBOTS_INDEX = "index, follow";

// Public marketing pages only. Product, client, and desk pages stay noindexed.
export function isMarketingPath(pathname) {
  const p = normPath(pathname).toLowerCase();
  return p === "/advisor" || p === "/advisor.html"
    || p === "/favicon.ico" || p === "/favicon.svg" || p === "/favicon.png"
    || p === "/og-advisors.png";
}

export function robotsTagFor(pathname) {
  return isMarketingPath(pathname) ? ROBOTS_INDEX : ROBOTS_TAG;
}

// Site-root HTML the book generators write. Stem only, with or without .html.
export const DESK_PAGES = [
  "production",
  "prod_pnl",
  "portfolio",
  "blotter",
  "ladders",
  "live_protocol",
  "storm_blotter",
  "storm_book",
  "risk_report",
];

// Operator page. Not a book and not an advisor research page: the Daily Note
// recorder documents the local publish steps. Desk session only.
export const INTERNAL_PAGES = [
  "advisor_record",
];

// Exact files under /data/. plans, zone/, and a few desk-repair names are matched below.
export const DESK_DATA_FILES = [
  "option_positions.json",
  "option_marks.json",
  "order_log.json",
  "trading_book.json",
  "live_curve.json",
  "blotter_marks.json",
  "pnl_history.json",
  "risk_model.json",
  "pm_margin.json",
  "margin_whatif.json",
  "exit_suggest.json",
  "risk_brief.json",
  "integrity.json",
  "protocols.json",
  "storm_book.json",
  "deploy_plan.json",
  "production_list.json",
  "bounce_watch.json",
];

const DESK_PAGE_SET = new Set(DESK_PAGES);
const DESK_DATA_SET = new Set(DESK_DATA_FILES);
const INTERNAL_SET = new Set(INTERNAL_PAGES);

// Public price-series proxy. Any signed-in session (firm, master, or free-look), not anonymous.
export const SESSION_PATHS = new Set(["/__series", "/__px"]);

export const ASK_WINDOW_MS = 10 * 60 * 1000;
export const ASK_LIMIT = 30;       // /api/ask + /api/report + /api/query, per IP
export const SERIES_LIMIT = 60;    // /__series + /__px, per IP
export const GATE_LIMIT = 20;      // /__gate password attempts, per IP
export const ASK_MAX_BODY = 131072;

export function normPath(pathname) {
  let p = String(pathname == null ? "/" : pathname);
  const q = p.indexOf("?");
  if (q >= 0) p = p.slice(0, q);
  const h = p.indexOf("#");
  if (h >= 0) p = p.slice(0, h);
  try { p = decodeURIComponent(p.replace(/\+/g, "%2B")); } catch (e) { /* keep the raw path */ }
  p = p.replace(/\\/g, "/");
  const parts = [];
  for (const seg of p.split("/")) {
    if (seg === "" || seg === ".") continue;
    if (seg === "..") { parts.pop(); continue; }
    parts.push(seg);
  }
  return "/" + parts.join("/");
}

function pageStem(pathname) {
  const base = normPath(pathname).toLowerCase().split("/").pop() || "";
  return base.replace(/\.html?$/, "");
}

export function isDeskPage(pathname) {
  const p = normPath(pathname).toLowerCase();
  // Book pages are written at the site root. Nested copies (studies, demo) are not these files.
  if (p.split("/").length !== 2) return false;
  return DESK_PAGE_SET.has(pageStem(p));
}

export function isDeskData(pathname) {
  const p = normPath(pathname).toLowerCase();
  if (!p.startsWith("/data/")) return false;
  const rel = p.slice("/data/".length);
  if (!rel || rel.endsWith("/")) return false;
  if (rel.startsWith("zone/")) return true;
  const base = rel.split("/").pop();
  if (DESK_DATA_SET.has(base)) return true;
  if (!base.endsWith(".json")) return false;
  // day_plan_*.json, *_plan_*.json, kelly_deploy_plan.json, bt_deploy_plan.json, ...
  if (base.includes("plan")) return true;
  if (base.includes("gated_removed") || base.includes("tripwire") || base.includes("_reversed")) return true;
  return false;
}

export function isDeskPath(pathname) {
  return isDeskPage(pathname) || isDeskData(pathname);
}

export function isInternalPage(pathname) {
  const p = normPath(pathname).toLowerCase();
  if (p.split("/").length !== 2) return false;
  return INTERNAL_SET.has(pageStem(p));
}

// Same rule as /api/brief. session is the cookie payload {u}. deskUsers is env.DESK_USERS.
// Advisor firm logins and the free-look code are not the desk.
export function isDeskUser(session, deskUsers) {
  if (!session || !session.u) return false;
  if (session.u === "_master") return true;
  const allow = String(deskUsers || "").split(",").map(x => x.trim()).filter(Boolean);
  return allow.includes(session.u);
}

// public | session | desk. Research HTML and research JSON stay public.
export function accessFor(pathname) {
  const p = normPath(pathname).toLowerCase();
  if (p === "/robots.txt") return "public";
  if (SESSION_PATHS.has(p)) return "session";
  if (isDeskPath(p) || isInternalPage(p)) return "desk";
  return "public";
}

// Fixed window per key. `now` is injectable so tests do not sleep.
export function rateLimit(buckets, key, limit, windowMs, now) {
  const t = now == null ? Date.now() : now;
  let b = buckets.get(key);
  if (!b || t - b.start >= windowMs) {
    b = { start: t, n: 0 };
    buckets.set(key, b);
  }
  b.n += 1;
  if (b.n > limit) {
    return { ok: false, retry: Math.max(1, Math.ceil((b.start + windowMs - t) / 1000)) };
  }
  return { ok: true, retry: 0 };
}

// True when Pages served its catch-all document (HTTP 200) for a path that is not a real file.
// Home is the catch-all body on purpose, so /, /index.html and /research.html are never a soft 404.
// Pages pretty-URLs serve research.html at /research and index.html at / and /index.
// Those bodies are also what a missing path is rewritten to, so they are not soft 404s.
const HOME_PATHS = new Set(["/", "/index", "/index.html", "/research", "/research.html"]);

export function isHomePath(pathname) {
  return HOME_PATHS.has(normPath(pathname).toLowerCase());
}

export function isSoft404(pathname, assetStatus, assetLen, assetHead, probe) {
  if (assetStatus === 404 || assetStatus === 410) return true;
  if (!probe || probe.status !== 200 || assetStatus !== 200) return false;
  if (isHomePath(pathname)) return false;
  if (probe.len != null && assetLen != null && Number(assetLen) !== Number(probe.len)) return false;
  if (assetHead == null || probe.head == null) return false;
  return assetHead === probe.head;
}
