// Path policy for the research-site worker. No network, no wrangler.
//   node tests_desk_gate.mjs
import assert from "node:assert/strict";
import {
  accessFor, isDeskPath, isDeskPage, isDeskData, isDeskUser, isHomePath, isInternalPage, isSoft404, isMarketingPath, robotsTagFor, normPath, rateLimit,
  ASK_LIMIT, ASK_WINDOW_MS, SERIES_LIMIT, GATE_LIMIT,
} from "./web/desk_gate.js";

const deskPages = [
  "/production.html", "/prod_pnl.html", "/portfolio.html", "/blotter.html",
  "/ladders.html", "/live_protocol.html", "/storm_blotter.html", "/storm_book.html",
  "/risk_report.html", "/Production.HTML", "/live_protocol",
];
for (const p of deskPages) {
  assert.equal(accessFor(p), "desk", p);
  assert.equal(isDeskPage(p), true, p);
}

const deskData = [
  "/data/option_positions.json",
  "/data/option_marks.json",
  "/data/order_log.json",
  "/data/trading_book.json",
  "/data/live_curve.json",
  "/data/blotter_marks.json",
  "/data/pnl_history.json",
  "/data/risk_model.json",
  "/data/pm_margin.json",
  "/data/margin_whatif.json",
  "/data/exit_suggest.json",
  "/data/risk_brief.json",
  "/data/integrity.json",
  "/data/protocols.json",
  "/data/storm_book.json",
  "/data/deploy_plan.json",
  "/data/production_list.json",
  "/data/bounce_watch.json",
  "/data/zone/zone_ledger.json",
  "/data/zone/other.json",
  "/data/day_plan_2026-10-19.json",
  "/data/kelly_deploy_plan.json",
  "/data/bt_deploy_plan.json",
  "/data/t15_plan_2026-09-28.json",
  "/data/gated_removed_2026-10-08.json",
  "/data/zc01_tripwire_ladder_reversed_2026-10-12.json",
  "/data/nky01_fill3_reversed_2026-10-09.json",
  "/DATA/Option_Positions.json",
  "/data/../data/option_positions.json",
  "/data/foo/../../data/order_log.json",
];
for (const p of deskData) {
  assert.equal(accessFor(p), "desk", p);
  assert.equal(isDeskData(p), true, p);
}

const pub = [
  "/", "/index.html", "/research.html", "/flash.html", "/cockpit.html",
  "/query_machine.html", "/name_report.html", "/pairs.html", "/advisor.html",
  "/advisor_stretch.html", "/sector_compass.html", "/the_board.html", "/thesis.html",
  "/testing.html", "/stretch_lab.html", "/analog_map.html",
  "/data/cockpit.json", "/data/pair_universe.json", "/data/stretch_history.json",
  "/data/stretch_lab.json", "/data/testing15.json", "/data/best_trades.json",
  "/data/ibkr_hist/SPY.json", "/data/peer_rsi/XLE.json", "/data/earn_sess/QQQ.json",
  "/data/updates.json", "/studies/foo.pdf", "/.env", "/_worker.js", "/no/such/page",
  "/api/ask", "/api/query", "/api/report", "/api/brief", "/api/intake",
];
for (const p of pub) {
  assert.equal(accessFor(p), "public", p);
  assert.equal(isDeskPath(p), false, p);
}

assert.equal(accessFor("/production"), "desk");
assert.equal(isDeskUser(null, ""), false);
assert.equal(isDeskUser({ u: "some_firm" }, "brad,other"), false);
assert.equal(isDeskUser({ u: "_demo" }, ""), false);
assert.equal(isDeskUser({ u: "_master" }, ""), true);
assert.equal(isDeskUser({ u: "brad" }, "brad,other"), true);
assert.equal(isDeskUser({ u: "brad" }, ""), false);
assert.equal(accessFor("/advisor_record.html"), "desk");
assert.equal(accessFor("/advisor_record"), "desk");
assert.equal(accessFor("/Advisor_Record.HTML"), "desk");
assert.equal(isInternalPage("/advisor_record.html"), true);
assert.equal(isDeskPage("/advisor_record.html"), false);
assert.equal(accessFor("/advisor.html"), "public");
assert.equal(isMarketingPath("/advisor"), true);
assert.equal(isMarketingPath("/advisor.html"), true);
assert.equal(isMarketingPath("/advisor_factors.html"), false);
assert.equal(robotsTagFor("/advisor"), "index, follow");
assert.equal(robotsTagFor("/advisor_today.html"), "noindex, nofollow, noarchive");
assert.equal(accessFor("/__series"), "session");
assert.equal(accessFor("/__px"), "session");
assert.equal(accessFor("/__series?t=SPY"), "session");
assert.equal(isDeskPath("/studies/production.html"), false);
assert.equal(normPath("/data/../data/option_positions.json"), "/data/option_positions.json");
assert.equal(normPath("/data/%2e%2e/data/order_log.json"), "/data/order_log.json");

const buckets = new Map();
for (let i = 0; i < ASK_LIMIT; i++) {
  assert.equal(rateLimit(buckets, "ask|1.2.3.4", ASK_LIMIT, ASK_WINDOW_MS, 1_000).ok, true);
}
const blocked = rateLimit(buckets, "ask|1.2.3.4", ASK_LIMIT, ASK_WINDOW_MS, 1_000);
assert.equal(blocked.ok, false);
assert.ok(blocked.retry > 0);
assert.equal(rateLimit(buckets, "ask|9.9.9.9", ASK_LIMIT, ASK_WINDOW_MS, 1_000).ok, true);
assert.equal(rateLimit(buckets, "ask|1.2.3.4", ASK_LIMIT, ASK_WINDOW_MS, 1_000 + ASK_WINDOW_MS).ok, true);

const series = new Map();
for (let i = 0; i < SERIES_LIMIT; i++) assert.equal(rateLimit(series, "s", SERIES_LIMIT, ASK_WINDOW_MS, 0).ok, true);
assert.equal(rateLimit(series, "s", SERIES_LIMIT, ASK_WINDOW_MS, 0).ok, false);
const gate = new Map();
for (let i = 0; i < GATE_LIMIT; i++) assert.equal(rateLimit(gate, "g", GATE_LIMIT, ASK_WINDOW_MS, 0).ok, true);
assert.equal(rateLimit(gate, "g", GATE_LIMIT, ASK_WINDOW_MS, 0).ok, false);

const probe = { status: 200, len: 100, head: "<!doctype html><title>Research" };
assert.equal(isSoft404("/.env", 200, 100, probe.head, probe), true);
assert.equal(isSoft404("/", 200, 100, probe.head, probe), false);
assert.equal(isSoft404("/index", 200, null, probe.head, probe), false);
assert.equal(isSoft404("/index.html", 200, 100, probe.head, probe), false);
assert.equal(isSoft404("/research", 200, null, probe.head, probe), false);
assert.equal(isSoft404("/research.html", 200, 100, probe.head, probe), false);
assert.equal(isHomePath("/Research"), true);
assert.equal(isSoft404("/flash.html", 200, 5000, "other", probe), false);
assert.equal(isSoft404("/flash.html", 404, 0, "", probe), true);
assert.equal(isSoft404("/missing", 200, 100, "different head", probe), false);
assert.equal(isSoft404("/missing", 200, null, probe.head, probe), true);
assert.equal(isSoft404("/missing", 200, 100, probe.head, { status: 404, len: 0, head: "" }), false);

console.log("tests_desk_gate: ok");
