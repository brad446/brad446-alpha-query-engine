# AlphaQuery / AQI — project handbook

Brad's research + trading system: a public/gated **research site** and an internal **trading terminal**, both fed by
Python pipelines in this folder.

## TWO VEHICLES (Brad 2026-10-21) - read this first
- **LIVE** = the IBKR PROFESSIONAL account, firm proprietary capital, live from **2026-10-22**. Brad places EVERY order in TWS. `live_sync.py`
  (client id 35, READ-ONLY) pulls account summary, IBKR's position marks, reqPnL and every execution + commission into **live/** (repo root - NOT
  web/, the research site is public; only the gated terminal shows it): account.json, nav.json (curve), positions.json, fills.json (= the live
  ledger of record, de-duplicated by execId, append-only), tags.json (Brad's research-source tag per trade). Runs in hourly_update, pnl15,
  night_fut and run_daily before aqi_trading. Terminal tab **Live** (live_view.py) is first in the menu. NOTHING in this repo transmits an
  order (only what-if requests in margin_whatif / fut_margin_probe, now frozen with the demo). `order_stage.py` (Level 1, PAPER ONLY, client 81, Brad 2026-11-06) stages untransmitted brackets; no live switch. Recommended: TWS 'Read-Only API' ON.
  flash.held_book() = the live positions while the demo is frozen. Allocation engine stays in SHADOW (single proprietary account).
- **DEMO** = the model ledger Aug -> Oct 21 2026 (mechanical fills, NAV base $1.25M), FROZEN at the Oct 21 2026 close (Brad's choice): open
  demo positions stay at their final marks - NO closing fills were booked. Snapshot demo/ (+ FROZEN.json hashes, a copy of the terminal) and git
  tag `demo-final-2026-10-21`. `DEMO_FROZEN` flag + `vehicle.guard(__file__)` at the top of 40 demo writers (marks, ladder, exit_guard,
  time_rung, tripwires, live_protocol, pnl_history, deploy/close/tranche scripts, margin_whatif, build_day_plan ...) -> they print why and exit 0.
  option_positions.json / order_log.json / option_marks.json are READ-ONLY on disk (backstop). Terminal demo tabs carry a 'DEMO VEHICLE -
  frozen' banner. To unfreeze: delete DEMO_FROZEN and clear the read-only bits (Brad's call only).
- Everything below that says 'the book', 'the desk ledger', fills booked by scripts etc. describes the DEMO era unless it says LIVE.
- **LIVE BUILD (Brad 2026-10-22: "this should become our LIVE build")**: the whole terminal runs on LIVE. `live_desk.py` (after live_sync, at the START
  of every pass and again before aqi_trading) turns IBKR records into the demo SCHEMA in **live/desk/**: option_positions.json (one row per contract,
  ids L_<symbol>; combo fills auto-grouped, covered calls detected, tags.json for feed / group / pair / horizon / exit_levels), option_marks.json
  (IBKR marks), order_log.json (every fill with venue + commission), trading_book.json (NAV = live NLV, curve = NLV - first sync), live_curve.json.
  `vehicle.desk_dir()` / `vehicle.nav()` = live/desk + live NLV while DEMO_FROZEN exists (else web/data + $1.25M): aqi_trading.py (all 10 desk
  reads), risk_model.py, pm_margin.py, pnl_history.py (guard removed - it writes the live desk), risk_brief(_view).py (NAV only - its evidence is
  still the demo record). Risk tab leads with IBKR's own margin (maint / init / excess / gross); the PM model is the 'Capital & Margin' pane (see Margin below). Terminal nav: Live, Desk ... + 'Demo archive' = web_trading/demo/ (static copy of the Oct 21 snapshot, banner, never rebuilt).
  Advisor login: managed accounts = F master (orders, NLV 0) + U sub-accounts; live_sync syncs the U account holding positions (U****7361).
- **FX TO USD (Brad 2026-11-05: 'the Nikkei and HSI trades into USD')**: IBKR serves NO ExchangeRate account values on this login, so live_desk ran HKD on a fixed 1/7.78 peg and JPY (N225M, OSE) + EUR (GBL, Eurex) at 1.0 - the Nikkei's realized +JPY 102,574 showed as +$102,574 (Completed since go-live read $108,251; corrected $4,414). live_sync now pulls an IBKR IDEALPRO MIDPOINT (read-only historical) for EVERY non-USD currency in fills/positions -> account.json fx + fx_src; live_desk never treats a missing rate as dollars silently (row fx_missing + WARNING); pnl_history's one-time conversion fixed the stored Nikkei point (648). OSE numeric local symbols display as 'N225M Dec26' (row ids unchanged); entry / mark PRICES print in the contract currency (Y / HK$ / EUR), P&L in USD; blotter commission shows USD (+ local). OPEN (same day): 9 futures whose fills don't net to IBKR's position (no closing fill on file) - MHIV6 -3 (HKFE cash settlement at the Oct 29 expiry, no fill), CLZ6/CLH7, ZBZ6/ZFZ6, KEZ6, ZWZ6, PLF7, FGBL Dec26 - their realized P&L is missing or partial on the Desk / P&L tabs until the closes are recovered (IBKR statement). SAME DAY: wider than futures - 16 rows (10 futures incl. MHIV6 settlement; SKHY Oct30 160c + USO Oct30 164p expiries, MRVL Nov06 220p; stocks MRVL / LRCX / SMH, and TAN OPEN with a 1,558-share gap). live_desk marks each row fills_gap / realized_incomplete + '⚠ close not on file (N)' in its name; integrity 'Live ledger vs IBKR' FAILs until they net. WHY NOT FROM THE API: reqExecutions + reqCompletedOrders serve TODAY only; the master (F...) and the allocation (U...) report every fill twice under DIFFERENT perm ids (live_sync keeps one). Recovery = IBKR's own record (Activity / Trade Confirmation statement or a Flex query) - never estimated prices. RECOVERED same day from Brad's Activity Statement (U****7361 Oct 22 - Nov 4, live/import/*.csv, git-ignored): `ibkr_statement.py` - live_desk uses the statement's Trades rows (per ORDER, IBKR's prices, codes Ep expiry / A assignment) as the record up to its last trade (CUT 2026-11-04 16:29:29) and the API fills only after it (no merging = no double count). Gotchas fixed: instrument rows each carry their own header; option Trades rows use the DESCRIPTION ('CRWD 20NOV26 265 C') while the instrument key is the OCC code; statement prices are in PORTFOLIO units (KEZ6 6.5775 $) vs the API's exchange units (657.75 c) -> x priceMagnifier; after the cut ibkr_statement.dedupe_alloc drops a master (F) order duplicated by its allocation (U) order (TAN Nov 4: 121 counted twice). Result: 15 of 16 gaps closed (MHIV6 was NOT a settlement - its OPENING buy Oct 26 23:51 was the missing fill, -HK$4,753; FGBL closed Nov 3 20:18/20:59 in the TWS outage; MRVL put assigned Nov 3 at 220); 77 trades closed in the period reconcile to IBKR's realized within ~$16 (FX at today's rate vs trade-date rates; MRVL: IBKR folds the $908.95 put premium into the stock, the desk books it on the put - same total $834.41). Completed since go-live $3,125 (82). OPEN: TAN -879 = overnight buys Nov 4 evening the API missed - clears with the next statement or the Flex nightly reconcile (to build once Brad creates the Flex query + token). New statements: drop the CSV in live/import - the latest file's last trade becomes the new cut automatically.
- **ONE SET OF HEADLINE NUMBERS (Brad 2026-11-07: display review, step 1)**: `book_numbers.py` = the only calculation of the account's headline figures; `strip_html()` is on every tab (via aqi_trading.chrome). Since go-live = IBKR NLV - starting capital (statement Starting Value + deposits, ibkr_statement.anchor(); live_desk's curve uses the same base) = Open (IBKR unrealized) + Realized (fill ledger, net of commissions) + Interest & other (statement) + UNRECONCILED (shown, never absorbed; amber note past $250). Today = NLV vs the last sync at or before 16:15 on the weekday before the last sync, labelled with that sync. IBKR's own daily figure resets overnight, so it differs: only on the Live tab, under its own name. Removed: Desk's 4 P&L tiles, Live's Today / Unrealized / Realized (today) / NLV-since-first-sync tiles (IBKR's reqPnL realized did not reset between Nov 5 and Nov 6: not trusted), P&L hero's open + realized. FRESHNESS: judged in the viewer's browser (BN.JS): in session (weekdays 07:30-16:10 ET) amber after 15 min, red after 30; otherwise red 'MISSED THE CLOSE' if the last sync predates the last 16:00 (market holidays not known). Day one: unreconciled -$6,324 at the Nov 6 09:05 sync, trades with fills missing since the Nov 4 statement: GC / GCZ6, QQQ Nov05 658/654p (11 spreads, no expiry record), TAN; a new statement closes it. `cockpit_mock.py` -> mockups/cockpit.html (git-ignored, never deployed): proposed landing page + colour rules, adds the uncovered-short-options check (Nov 6: CRWD 8, CAT 6).
- **IBKR emailed Daily Trade Reports extend the ledger (Brad 2026-11-07: 'the activity statement should be live or in the email')**: the Daily ACTIVITY Statements emailed to brad@ are the MASTER's (F***73092) and read $0.00 - useless. The Daily TRADE Report PDF itemizes every order allocated to U****7361 (F line = the real side; the U line mirrors it, sign reversed). Verified 94/94 overlapping orders identical to the CSV statement; fill cash + held value matched the statement's trading P&L within $3.88 at Nov 4. `python ibkr_statement.py --import A.pdf ...` writes live/import/tradereport_YYYYMMDD.csv (git-ignored, like the PDFs); precedence = statement CSV, report rows not in it, API fills after the last report trade. Reports have NO expiries, exercises, assignments, interest, conids or realized P/L: those still need a U****7361 CSV or Flex statement. live_desk applies fills only up to positions.json 'updated' (ledger, positions and NLV stay on one timestamp); later ones are listed in live/desk/after_sync_fills.json, shown on the strip, and go in at the next sync. Cost-method-free check when numbers look off: sum(fill cash net of commission) + sum(qty x mark x mult) = NLV - capital - carry. Open (IBKR) + Realized (average cost) can differ from that on a part-closed row: TAN (IBKR cost below any sale price, looks like a wash-sale basis) and HGZ6 (FIFO lot vs average); it clears when the position closes.
- **NIGHTLY TRADE REPORT PULL (Brad 2026-11-10: 'yes set up the nightly pull')**: Claude scheduled task `ibkr-trade-report-pull` (weekdays 17:45; needs the desktop app open, runs on next launch if it was closed) uses the Gmail connector to fetch any report `python ibkr_report_pull.py --missing` lists, then `python ibkr_report_pull.py <saved RAW json>` verifies it (sender, DKIM pass for interactivebrokers.com, subject, one PDF of the right date, full length), writes it to live/import and normalizes it. The 18:30 nightly's live_desk picks it up. Refused messages are reported, never loaded. Trade reports still have no expiries, assignments or interest: those need a U****7361 CSV or Flex.
- **NO LIVE NLV ON THE PUBLIC SITE (2026-11-09)**: integrity_check's 'Live account sync' line said NLV + account + position count, and Flash printed '6.00% NAV = $45,110' (primary_ideas, flash.trade_card): both public, and NLV follows from any size. Now a sync time only, and % of NAV only. candidates.py keeps linear_usd / option_max_risk_usd locally (candidates/ is not in web/); do not print them on a public page. FIXED 2026-11-11 (Brad: 'yes, remove them'): trade_types.py holds no NAV - size = {risk_pct_nav, risk_per_contract} for options, {pct_nav} for stock, no dollars and no contract count (count x risk per contract gives NLV back); at booking contracts = floor(risk_pct_nav / 100 x NLV / risk_per_contract). Flash's PAGE is built without the live book (flash.build: section(.., None) + PI.build([]) + PI.to_html(.., book=False)): no held names, no book-driven tiers, no held-name earnings; the book-aware run goes only to candidates/primary_ideas.json + flash_meta.json (order_stage, 7am push, Morning Desk, which runs flash.book_check itself). So an idea held the other way can read TRADE on Flash and WATCH on the desk - the page says so.
- **LIVE-ONLY PAGES (Brad 2026-10-26: "all Pages only utilize the data starting on the live account. That will be our build!")**: every terminal tab reads the
  live record from go-live Oct 22 2026: Protocols' desk record = live/desk (protocols.desk_records via vehicle.desk_dir); Risk Briefing tab =
  risk_brief_view.live_body() (the Oct 17 rules on live NLV / peak / brake / IBKR margin / regime; the demo evidence lives only in demo/risk_brief.html);
  P&L / Completed / Desk labels say 'since go-live Oct 22'; Historic -> demo/completed.html. Research pages (ideas, studies, market data) are not account
  data and are unaffected. OPEN: Auto Zone paper books (since 2026-09-25) and the Flash decision scorecard (demo decisions.db) - Brad to decide.
- **ORDER TABS (Brad 2026-10-28)**: Radar and Deployments are GONE from the terminal (build_radar_slate off hourly + nightly; radar.html /
  deployments.html redirect). `orders_view.py`: Completed Orders (orders_done.html - today's fills one row per IBKR permId, USD notional /
  commission / realized from live/desk/order_log.json) + Pending Orders (orders_pending.html - live/orders.json from live_sync.sync_orders =
  read-only reqAllOpenOrders incl. TWS-typed orders; role vs held position, positions with NO working stop, orders that stopped working
  (filled vs 'gone' - IBKR won't serve completed orders on this connection), Query Machine briefs as 'briefs, not orders').
  Blotter realized = the trade's own average-cost walk per fill (master-only fills report IBKR realized 0); IBKR's figure kept as ibkr_realized.
- Not yet built for LIVE (next): house exit rules as ALERTS on live positions (ladder / time rung / ratchet / stops need each trade's research
  levels - tags), Kelly/Brier sizing against live NLV, the decision ledger + scorecard on live fills (N8 execution quality now measurable),
  deposits/withdrawals separated from P&L on the NAV curve.

## ORDER STAGING = LEVEL 1, PAPER ONLY (Brad 2026-11-06: 'yes build level 1, paper first')
- `order_stage.py` (tests: `python tests_order_stage.py`, no TWS needed): Flash trade-tier ideas (candidates/primary_ideas.json, written by flash.py) -> bracket (limit at mid, GTC target + stop) placed in TWS UNTRANSMITTED; a person clicks Transmit. One placeOrder call, which refuses anything not marked untransmitted; any leg that reaches the market is cancelled and reported. Paper gates: port 7497/4002 before connecting, every managed account DU/DF after. NO live switch: live needs a code change + Brad's separate sign-off; Levels 2 (auto exits) and 3 (auto entries) not built.
- v1 = US stocks/ETFs. Options + futures refused and listed; --as-stock = stock at the same notional (a different risk). Refused: watch tier, Brier 0, held (--allow-add), stale idea, no bid/ask, spread > 1%, quote > 5% from the idea, crossed levels. Caps: 7.5%/order, 40%/run, 10 tickets, -2% daily loss halt, STOP_ORDERS file. Stop = study fail level unless within 2% of entry (then house -6%): MUB/CVS fail levels sat 0.2-0.4% away. Journal live/paper_stage/. Limits I picked, not Brad: 40%, 10, -2%, 2%, 1%, 5%. Time exit is by hand. Paper test still owed: needs a paper TWS on 7497.

## The ethos (non-negotiable)
- **"We do NOT manufacture an edge."** Every claim is tested; small samples are said to be small; episode counts, not day counts.
- **Complete truth and transparency.** Before reporting any number, check the count behind it (names with data per date,
  fills per leg, marks' timestamps). A one-day extreme jump is a **data suspect first**. When something is wrong, say so up
  front and name every earlier claim it invalidates. Never let a wrong number stand, never back-date a fill.
- `integrity_check.py` runs every half-hour; read `web/data/integrity.json` before trusting a pass.

## Two products, kept apart
- **AQI Trading** = the internal desk and model ledger (terminal, Auto Zone).
- **AQ Advisor** = research for outside advisory firms, plus advisors putting ideas into the research engine. It is NOT an avenue for AQI trading:
  no AQI P&L, track record, signals or model portfolios go to clients, and advisor-submitted ideas never flow into the desk (firewall).

## AQ Advisor idea intake (2026-09-27)
- advisor_intake.html ("Test an Idea", built by advisor.py from advisor_intake_page.py) -> worker /api/intake -> D1 table `intake` (aqr-clients) ->
  intake_run.py (half-hourly + nightly start) runs the truth test (episodes, base rate, binomial p, fixed verdict rule) and stores a brief
  private to the submitting firm (auto-published). Free-text ideas stay `queued` for an analyst: `python intake_run.py --queue`.
  Weekends: scheduled task `AQ_Intake_Weekend` runs intake_run.py hourly 08:00-20:00 Sat/Sun (13 fixed weekly triggers).
- D1 access from Python: node + wrangler.js with `--config wrangler.advisor.toml` (no rename, no shell quoting). Public `/__health` = booleans.
- FIREWALL: no AQI script may read `intake` (integrity_check fails if one does).
- DECISION (Brad 2026-10-11): web/data desk files (option_positions, order_log, trading_book, P&L history, plans, testing15, best_trades ...)
  stay PUBLICLY readable on the research site - 'leave it totally open'. Flagged once; do not re-raise. Cockpit, Candidates and the Name
  Report API are open to ANY signed-in session (Brad approved 2026-10-11).

## EVERYTHING PUBLIC (Brad 2026-10-12: "i want everything public")
- web/_worker.js: no login wall on ANY research/Advisor page (Flash, Cockpit, Name Report, Advisor, Sector Compass ...). A firm session only
  adds its branding. /api/query, /api/report, /api/ask, /__series are open; the Claude reader (paid) runs only for signed-in firm/master
  sessions - anonymous + free-look get qcParseRules. Still login-only: /api/intake (per-firm private briefs), /__admin, /__whoami.
  Older notes below that say 'any signed-in session' / 'gated' are superseded.

## Two sites, two deploys (get this right)
| Site | Project | Built by | Deploy |
|---|---|---|---|
| Research + AQ Advisor | `alphaquery-research` | `run_daily.bat` pages, `advisor.py` | **toml dance**: `mv wrangler.advisor.toml wrangler.toml` → `npx wrangler pages deploy web --project-name=alphaquery-research --branch=main --commit-dirty=true` → `mv wrangler.toml wrangler.advisor.toml` (the toml wires the advisor client-login D1 binding `CLIENTS_DB`) |
| AQI Trading terminal | `aqi-trading` | `aqi_trading.py` → `web_trading/` | `rm -rf web_trading/.netlify` → `CI=true WRANGLER_SEND_METRICS=false NO_UPDATE_NOTIFIER=1 npx.cmd wrangler pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true`. **`wrangler.toml` must NOT exist** during this deploy (it breaks the terminal's access gate). |

Known gap: `run_daily.bat` and `hourly_update.ps1` deploy the research site WITHOUT the toml dance (unverified whether the
D1 binding survives); `bt_refresh.ps1` and `midday_advisor.ps1` do it correctly.

## Schedule (Windows Task Scheduler, machine clock = ET)
- **AQI Morning Desk (Brad 2026-11-10: 'deliver this each morning to the Artifacts dashboard')**: private dashboard https://claude.ai/artifact/66Mzy9Qno4PC1UCteHsNwn. `morning_desk.py` builds `morning_desk/desk.json` from primary ideas, the Gap Read, macro studies, the open book and the event calendar, with exits from `ladder.py`. Claude tasks `morning-desk-preopen` / `-open` / `-final` (about 08:54, 09:42, 10:08 weekdays, desktop app open) upload it and push the link. Page source `morning_desk/page/index.html`. No new study; nothing transmitted. Macro spreads and curves use `ladder.macro_spread_rungs` (Brad 2026-11-10): basis points from entry, takes every 0.5 sigma of the 21-session change, L1 at -0.6 sigma sells 20%, L2 at -1.2 sigma sells the balance; `sigma_h` comes from `global_rates_study.py`. Task `morning-desk-midday` (about 12:44) grades the day's sheet on 1-minute prices (Valid / Weak / Late / Out / In book). Every build writes a PDF to `morning_desk/pdf/` (`morning_desk_pdf.py`, headless Edge). The sheet is fixed at the day's first edition (`frozen_sheet`), because research files can be rewritten intraday.
- Book detail: Position dials are a "Position dials" button at the end of the book filter row (aqi_cockpit.book_html; #kposwrap swaps with the table). The strip's ledger notices (class bnn) are left off the Cockpit page (`_BN_STRIP_ONLY`) and listed at the foot of the System tab; other tabs still show them (Brad 2026-11-10).
- **Night P&L every 30 min (Brad 2026-11-10: "we should also run at night every 30 minutes for PNL updates"):** `AQI_NightFutures` / `night_fut.ps1` (17:30-06:30 every 30 min, Globex hours only) used to stand aside for the whole nightly build, which often runs all night (Nov 9-10: every pass skipped 18:36-06:41). Now a running nightly build switches it to P&L ONLY mode (live_sync, live_desk, pnl_history, aqi_trading, deploy); it still skips while a day pass runs or while the nightly is on its own live steps; its deploy now takes the `Global\AQI_Pages_Deploy` lock. Backup logs/ps1_backup/night_fut_before_20261110.ps1.
- `AQI_PnL15` (10-minute terminal update) runs 06:30-16:30 Mon-Fri since 2026-11-10 (Brad: "yes extend it to 16:30"; was 06:30-15:01, so the last trading hour went unmarked). Trigger duration PT10H1M; backup logs/ps1_backup/AQI_PnL15_before_20261110.xml. CORRECTION 2026-11-13: the trigger StartBoundary carried "-05:00" from its Oct 28 (daylight-time) creation and fired an hour late (07:30-17:30 actual while showing 06:30); reset to a plain local "06:30:00" (no offset), so it now really runs 06:30-16:30. Other AQ tasks carry the same offset but already fire at their intended times. Backup AQI_PnL15_before_20261113.xml.
- **SYSTEM TAB (Brad 2026-11-10: "the System Issues warning light ... its own tab and once something is satisfied let it change back to normal"):** `system_view.py` -> web_trading/system.html, sixth nav item with a light (green OK / amber WARN / red FAIL + open count); replaces the top-right badge and the integrity panel on Book detail. `live/desk/system_state.json` remembers when each check went bad and when it cleared (Cleared list, 3 days). The Open issues list was removed the same day (Brad); the tab shows the light/count header, Cleared, Passing and Ledger notices. Checks themselves are integrity_check.py (pnl15 every 10 min). Same day: integrity_check's Half-hour passes check read the old "HOURLY mark" header and called every pass missed; it now reads "HOURLY research", and the terminal-deploy check reads pnl15.log.
- **ONE THEME + LIVE CHIP (Brad 2026-11-10: "yes finish the colours and the banner"):** `chrome()` returns `_theme(page)`: `_CMAP` folds ~90 hex colours into the Cockpit palette (money green #4cc38a / red #f2555a only, amber #e5b454 = look at this, links #7fb2e5, one set of greys/panels); chart series colours (purple/teal/blue) untouched; any font-size under 11px becomes 11px; body uses tabular digits. The full-width green LIVE banner is gone (`_demo_banner` returns "" while the demo is frozen); a muted "LIVE · IBKR read-only" chip sits in the top bar. NEW colours: add them to `_CMAP` rather than inventing new shades. GRIDLINES (Brad 2026-11-10): every `.wrap table` cell has a 1px #4d5a6c border with a #1a202a header row (SUB_CSS); the Cockpit uses the same colour. Pre-change copy: logs/ps1_backup/aqi_trading_before_theme_20261110.py.
- **COCKPIT (Brad 2026-11-10: "yes go ahead with the Cockpit redesign"):** `cockpit_view.py` (the Nov 7 `cockpit_mock.py` design on live data, CSS scoped under `.ck`) is the first sub-tab of index.html, ahead of Book detail (old Desk) and IBKR account (old Live). One row per trade in a boxed spreadsheet grid (Brad 2026-11-10 later: Act now REMOVED; uncovered shorts still show red in the Exit column), risk facts + since-go-live line, today's fills. A position on any saved Morning Desk sheet shows its source and L1/T1 (long stock re-anchored to avg cost); only an IBKR working order counts as protection.
- Book detail no longer shows the Needs attention block (Brad 2026-11-10; `aqi_cockpit.desk_html`). Working orders keeps its 'No working stop' list.
- **Terminal FIVE TABS (Brad 2026-11-10: "go ahead with the five-tab layout"):** `chrome()` records each page body in `_BODIES`; the end of `aqi_trading.py` composes Cockpit (index.html: Book = old Desk, IBKR account = old Live), Orders (orders.html: Today's fills, Working orders, Exits), P&L (pnl.html: Account P&L, By trade = old Completed), Risk (risk.html: Risk, Risk briefing), Macro; Lab REMOVED later the same day (Brad): protocols.html redirects to the Cockpit; only the Morning Desk link sits beside the five tabs. Sub-tabs are `section.subsec` with `#hash` routing; old pages (live, orders_done, orders_pending, exits, completed, risk_brief, radar, deployments, zone) redirect. The 60-second meta refresh is gone: pages poll their own `aqi-build` stamp and reload only on a new build, keeping scroll. `TP_BLOCK` (trade popup) is kept once per combined page. Pre-change copy: logs/ps1_backup/aqi_trading_before_5tabs_20261110.py.
- **Terminal, 2026-11-10:** Fills by day (`fills_daily.py`, built inside `aqi_trading.py`): `web_trading/fills.html` calendar since go-live, one page + CSV per Eastern calendar day from `ibkr_statement.merged`; futures net cash = commission only; a live-feed-only day reads Preliminary until the trade report loads. Auto Zone tab removed (Brad); `zone.html` redirects to the Desk, `zone_engine.py` still runs for the Protocols shadow record.
- `AQI_GapRead` — `gap_read.ps1`, 09:35 Mon–Fri (Brad 2026-11-10: 'lets update the Gap Read to 9:35 from now on'): `gap_regime.py --live` + research deploy under the shared lock, log `logs/gap_read.log`. Stock opens are Yahoo 1-min bars and are ready at 09:35. Futures gaps (IBKR, about 15 min late) are not, so the 10:00 hourly pass still runs `--live` and catches them.
- `AQI_HourlyUpdate` — `hourly_update.ps1`, 17 fixed triggers 08:00–16:00 every :00/:30, Mon–Fri. Chain: remark_options →
  mark_futures_ibkr → sa_mark → ladder_exec → exit_guard → time_rung → tripwires → cl_watch → live_protocol → risk_model → **margin_whatif** →
  pnl_history → stretch_book → gap_regime --live → testing15 → testing_hub → **zone_engine** → build_radar_slate →
  **integrity_check** → aqi_trading → deploy terminal → deploy research.
- **TERMINAL EVERY 10 MINUTES, FOR REAL (Brad 2026-11-05: 'move the updated times to 10 minutes for PNL etc into AQI Trading')**: the task was already 10-min but the pass stood aside at :00/:30 and whenever hourly_update ran (15-35 min), and the terminal only refreshed at the END of the half-hour pass -> real cadence 20-60 min. NOW: `pnl15.ps1` = the ONLY live P&L writer + the ONLY terminal deploy, at EVERY slot 07:30-16:00 (live_sync, live_desk, risk_model, pm_margin, pnl_history, integrity_check, macro_dials, aqi_trading, deploy; per-step seconds in pnl15.log); skips only if its own previous pass still runs. `hourly_update.ps1` = RESEARCH only (stretch_book, gap_regime --live, testing15, testing_hub, zone_engine, intake_run, ibkr_hist_export, qm_ingest, research deploy) - the terminal picks its files up at the next 10-min pass. Frozen DEMO writers dropped from both (backups logs/ps1_backup/*_before_20261105.ps1 - restore them if the demo is ever unfrozen). SHARED DEPLOY LOCK: named mutex Global\AQI_Pages_Deploy around every Pages deploy in pnl15 / hourly_update / midday_advisor / bt_refresh (the toml dance must never overlap a terminal deploy). Chat deploys: take the same care (no wrangler.toml, no node 'pages deploy' running).
- **STEP WATCHDOG** (`run_step.py`, Brad 2026-10-09): every step of hourly_update / pnl15 / night_fut (8 min; deploys 10), run_daily (60 min via
  `set PY=... run_step.py 60`) and nky_add (50) runs under a hard time limit - a hung step's process tree is killed, logged to logs/watchdog.log,
  and the pass carries on (integrity 'Step watchdog' shows today's kills). Why: 2026-10-08 an untimed IBKR call froze the 10:30 pass until 18:14.
- `AQI_PnL15` — `pnl15.ps1` EVERY 10 MINUTES 07:30–16:00 Mon–Fri (Brad 2026-10-28; was :15/:45 since 2026-09-29): live sync → marks → exits →
  book → P&L → terminal only (3–7 min). Stands aside at the :00/:30 slots from 08:00 (hourly_update.ps1 owns them - so one update every
  10 min), while hourly_update runs, and while its own previous pass runs. hourly_update waits up to 4 min for a running pnl15. One weekly
  trigger with a 10-min repetition (backup of the old 13-trigger task: logs/AQI_PnL15_before_20261028.xml). (AQI_SI01_Close moved to 13:52 to stay off the 13:45 pass.)
- `AQI_NightFutures` — `night_fut.ps1` every 30 min 18:30–07:30 (Brad 2026-10-04): Globex hours only (Sun 18:00 → Fri 17:00, skips the
  17:00 halt); marks futures + futures options on IBKR (FOP 1-min MIDPOINT tape replay catches peaks between passes), runs ladder_exec +
  exit_guard, rebuilds the book + terminal. No stock re-marks. Stands aside while hourly/pnl15/run_daily run; skips if TWS port 7496 is closed.
- `AQ_Daily_Build` — `run_daily.bat` 18:30 (takes ~10h; ends ~5–7 AM): research pages, studies, scanners, build_rc_history →
  **stretch_model** → daily/weekly testing … storm50, ensemble, gap_regime, reversal_band, P&L chain, rates, semi_top5,
  regime_protocol, testing15, trade_types, testing_hub → deploys.
- `AQ_Morning_Refresh` 06:30 Mon-Sat (`morning_refresh.ps1`, Brad 2026-10-22): the nightly runs before Yahoo settles the day's bar, so the
  primary feeds it builds carry the PREVIOUS session; this re-runs range_close (+ --commodities), daily_testing (+ --commodities), candidates,
  flash and publishes the research site before the 07:00 Flash push (waits up to 20 min for a still-running nightly; log logs/morning_refresh.log,
  UTF-16 sections - read with nulls stripped). Commodity steps need the TWS API (IBKR futures). Test run 2026-10-22 07:31-07:41: OK.
- `AQ_Advisor_Midday` 12:30 (`midday_advisor.ps1`), `AQI_TradeTypes_1540` (`trade_types.py`), `AQ_Intraday_Triggers`
  (`intraday_run.bat`, ~every 30 min). One-shot tasks (`AQI_Day_*`, `AQI_BestTrades_*`, `AQI_BestIdeas_*`) carry a `-Day` guard.

## DATA-QUALITY ALERTS (Brad 2026-11-02: "we need to have alerts for incorrect data ... the IB is built to roll into front month")
- `data_events.py`: every fetcher logs misses / failures / short histories to logs/data_events.jsonl (ib_fetch.hist_cont + futures_many,
  ibkr_hist_export, build_rc_history, intraday_panel). integrity_check 12 'Data quality' (every half-hour pass) checks the STORED data:
  a series behind its own store (peer-relative = holiday-proof), an unfinished bar stored as a day (the Query Machine futures store may
  carry ONE forming session by design), a last-bar jump (12% futures / 25% stocks / 15% intraday; skipped on the name's own earnings
  session), the fetch misses of the last 36 h. HELD live or a Flash primary TRADE -> FAIL. Items (sym, level, what) feed the candidates
  data gate and primary_ideas (an idea on a flagged symbol is WATCH 'DATA ALERT', never TRADE); the terminal badge shows the status.
- FALSE BLOCK FIXED 2026-11-04: the Data quality check turned ALL 12 Flash primaries into WATCH 'DATA ALERT' - rc_hist mixes daily futures files with WEEKLY stock/ETF rebuilds, so every stock read '3 sessions behind'. _store(lag_ok=6) for rc_hist (alerts only past a week + holiday); fetch-miss items now carry kind 'fetch' - shown, but they never escalate to FAIL or gate an idea (primary_ideas._data_alert skips them; the stored-data checks decide staleness). After the fix: 8 of 12 primaries TRADE. Still open: rates_universe writes the forming Globex/Eurex session into rc_hist (ZB/ZN/ZF/ZT/GBL/GBM/GBS/GBX last bar = today at 00:22) - drop the unfinished bar there like build_rc_history does. Same night: TWS socket dropped during spread_export (~19:xx) -> intraday_panel / fut_base / ibkr_hist_export failed; intraday panels refilled 08:45.
- IBKR CONTFUT quirk (2026-11-01/02): right after a root's front month expires IBKR may answer 'Unknown contract' (162) to any history longer
  than ~2 Y (HO, LE, PL - other roots still serve 15 Y). hist_cont now steps down 30/20/15/10/5/3/2/1 Y and marks the frame (attrs
  requested / served, ib_fetch.LAST_SHORT); ibkr_hist_export and build_rc_history SPLICE the short series onto the file's older bars
  (the continuous series is NOT roll-adjusted: ~500 shared days matched to the cent). BTC / ETH = KNOWN_NO_CONTFUT (never served, no alert).

## WHICH PRICES RESEARCH IS ON (Brad 2026-11-08: 'yes go ahead')
- `ibkr_compare.py` is the ONLY writer of the IBKR_PRIMARY flag. KEEP = coverage >= 85% and <= 5% of symbols disagree with Yahoo, measured that day. REVERT = either fails on that day's data. HOLD (new) = the symbol check did not run, so nothing was measured: keep the last verified verdict. The three feed builds are still reported, but a missing one is no longer a verdict. Why: Nov 2 (TWS hang, 75-min limit), Nov 4 (started 18:18, past the 18:15 deadline), Nov 5 (laptop in standby 16:52-23:11) all removed the flag at 0.7% flagged; Nov 6 never ran. Research sat on Yahoo with nothing saying so. A symbol whose store is behind still falls back to Yahoo in ibkr_yf. `source_status()` feeds integrity check 'Research data source' (WARN on Yahoo, or more than 2 sessions since a verified check) and the 'Prices:' line under Flash's data gate. Tests: `python tests_ibkr_compare.py` (no TWS, never touches the real flag).
- AQ_IBKR_Bars trigger is now plain local 16:35 (no offset; backup logs/ps1_backup/AQ_IBKR_Bars_before_20261108.xml). It was stored as 15:35-05:00 and showed a 3:35 PM next run after the clocks changed, though it had still started at 16:35 on Nov 2, 3 and 5.
- Query Machine stocks / ETFs / ratios still call Yahoo directly in web/_worker.js (yHist): only futures (ibkr_hist) and intraday are IBKR. Plan: export the store, IBKR-first in the worker with intake_run.py parity, compare saved questions before go-live.

## Data sources — what to trust
- **IBKR first** (`ib_fetch.py`; TWS on 7496). Stocks: `hist` (SMART). Dated futures: `hist_spec` / `_SPEC_EXCH`
  (`_CONT_EXCH` is ONLY the commodity universe `build_rc_history` loops). Intraday bars arrive in the EXCHANGE's zone and are
  converted to ET inside `hist_spec`. ICE gilts are requested by conId. Futures marks are IBKR-only (no yfinance fallback).
- **Client IDs** (collisions make a connect fail): 17 default · 31–33, 41–42 ad-hoc checks · 55 zone_engine · 76 fut_replay ·
  78 mark_futures spread sync · 79 tranche spread sync · 44 si_reclaim_watch · 34 spread_export · 35 live_sync (read-only, LIVE account) · 43 mark_fop_ibkr · 47 gap_regime (IBKR front-month gaps) · 48 margin_whatif (non-read-only: what-if orders only) · 81 order_stage (non-read-only, PAPER only) · 49 mark_ose_ibkr · 51 nky_add.
- **Futures options** (asset_class `future_option` + `fop_class`, e.g. OZB): marked off IBKR two-sided mids by `mark_fop_ibkr.py` (every pass,
  after mark_futures_ibkr). yfinance has none. A leg without a two-sided quote keeps the old mark. First: ZB Nov20 103/105 cs (2026-10-01).
  `mult` = USD per quoted point; `fop_mult` = IBKR's multiplier when different (corn OZC: mult 50 = $/cent, fop_mult 5000 bu).
- **Booking futures options** (2026-10-18, RB Nov24 3.00/2.70 bull put): a deploy_kelly_tranche option leg with `fop_class` / `fop_exch` / `fut_month`
  (+ `fop_mult` if it differs) and `px_src: ibkr` prices off IBKR FuturesOption two-sided mids (ib_price) and stamps asset_class future_option so
  mark_fop_ibkr marks it. Prices keep 4 decimals for FOPs (RB quotes $/gal - a cent of rounding = $420/lot): deploy, exit_guard 2b, tripwires
  exhaustion-out and ladder_exec profit-lock are FOP-aware. Credit legs take `min_credit` AND `max_credit` (gap guards). exit_guard 2b's
  und_close_* reads the root's continuous `=F` for futures options (front month - may differ from fut_month by the calendar spread).
- **brief_exits** (exit_guard 2b) keys: tp_mark, stop_mark, und_close_above/below (16:00 pass), cond_time_stop {date, unless_mark_le}, time_stop.
- **Energy-futures gaps** (gap_regime, 2026-10-05): measured on IBKR's DATED front-month contract (nearest expiry > 2 days out) - prior RTH
  1-min close vs today's first RTH print on the SAME contract, so a Yahoo =F roll can't fake a gap (RBOB 'printed' +5.98% vs a real -1.69%).
  Yahoo 1-min is only the fallback, and it never falls back to the daily open (that was the cross-contract bug).
- **Option marks use only TODAY's market** (remark_options._leg, 2026-10-01): no bid/ask and no trade today -> keep the mark. Pre-market
  chains are 0/0 and the old lastPrice fallback stamped yesterday's trades as marks (and run_hi/run_lo).
- **Two-leg spreads** are valued at the last bar where BOTH legs traded (`ib_fetch.spread_sync`); Euro-BTP stops at 13:00 ET.
- **yfinance**: allowed for option chains (IBKR's option feed isn't wired) and legacy study fetches; it has silently dropped
  whole dates (2026-09-22) — never trust a cross-section from it without a per-date count. Pre-market option chains are blank.
- **Twelve Data** connector: free plan (800 credits/day, 8/min) — spot checks only.
- TWS can lose its account link (positions/executions time out) while market data still works; `exit_suggest.py` hangs on it.

## Ledgers of record (tracked in git)
- `web/data/option_positions.json` (positions), `web/data/order_log.json` (blotter), `web/data/option_marks.json` (marks),
  `web/data/zone/zone_ledger.json` (Auto Zone). `trading_book.json` / `live_curve.json` / `pnl_history.json` are derived.
- Desk deploy plans: `web/data/day_plan_<date>.json`, `bt_deploy_plan.json`; `deploy_kelly_tranche.py --plan` is RELATIVE to
  `web/data` and refuses ("NOTHING DONE", exit 2) when the plan is missing.

## House rules (the desk book)
- **HOUSE BAND (Brad 2026-10-17, replaces the 3.5–7.5% clamp):** `tw_model.blend_size` - Blend = avg(min(f/4, 7.5%), min(Brier, 7.5%)), no floors;
  Blend < 1% skip | 1–3% → 2% | 3–5% → 4% | ≥ 5% → 6%; cap 7% NAV per trade. TEF (same day): gross measured margin-blended, 10% single-asset
  limit = single stocks at levered size (pairs/spreads/futures by margin), TEF layer bands = risk sub-caps. PM dial / 50% ceiling / drawdown brake:
  activate only once the PM account is live and verified (Risk Briefing tab, risk_brief_view.py; PDF = risk_report_pdf.py -> reports/).
- Sizing (house Kelly inputs): `p* = (w·n+12.5)/(n+25)`, `b = min(med,8)/3`, `f = p* − (1−p*)/b`, `q = f/4`;
  options risk ≤ 0.75% NAV, rates b=1 with risk = DV01×10bp ≤ 0.75%.
- **DESK SIZING = BRIER ONLY (Brad 2026-11-02: 'switch to Brier').** tw_model.blend_size / candidates.sizes / ratio_regime.size / macro_dials /
  fx_exhaustion_study / Query Machine sizing(): the desk size (field still named `blend`) = house band on the Brier estimate alone; Kelly is computed
  and shown for reference only. Evidence: Auto Zone twins Sep 25 - Oct 9 - Kelly-took/Brier-refused 118 trades -$298k (49% win), Brier-took/Blend-
  refused 107 +$45k (58%), shared ideas sized alike. Unchanged: the house test gate, bands, caps. Auto Zone paper books keep their own arms.
  Daily / Weekly Testing pages still show their own idea-level size (quarter-Kelly on 50% + edge). Review at 30 closed live trades.
- (SUPERSEDED 2026-11-02) **DESK SIZING = Kelly + Brier BLEND (Brad 2026-09-28: "remember to kelly/brier position size").** Every new desk trade shows house
  Kelly, adapted Brier and the Blend (both must see an edge; size = their average, same caps). When the Blend is 0 say so and let
  Brad decide (he has chosen overrides: label them in the position note). Check the Brier base covers the sample's own period.
- **No naked short options** (short put → bull put spread, naked short call → bear call spread); naked LONG calls/puts OK.
  `bt_rules.py` is the single rulebook. Best Trades structures must agree with the idea's direction (`trade_types.py`).
- Exits: L2 cut = stop the balance; R1 stage (ladder.r1_actions); futures margin ladder (exit_guard 1b, ratchet + tape
  replay + BREAKEVEN stop: a +10 peak with zone 1 unbanked, then back to entry -> flatten, Brad 2026-09-29); time rung (time_rung.py); add-guard (no adds after any exit/rung).
- **Option ratchet** (exit_guard 2c, Brad 2026-10-04 after ZB peaked +50% at 06:45 and closed +3.7%): any option position whose best gain
  reached +25% of premium closes the balance when the gain falls to +5% or less (current mark). Skipped once the house ladder banked a take,
  and for buy-write legs.
- Fills at real prints only; catch-ups fill at the current mark; never back-dated unless Brad explicitly says so.

## ANALOG MAP = a history project (Brad 2026-11-21: "a roadmap to potential ... we must also include the WHY ... treat this as a history project")
- `market_analog.py` (run_daily.bat right before regime_protocol.py, ~1 min) -> web/data/market_analog.js + market_analog.json + the STANDALONE dark page web/analog_map.html (Workshop menu '🗺 Analog Map', export_dashboard nav list; Brad 2026-11-21: 'a standalone tab ... like the screenshot'), rendered in the browser by `market_analog_map.js` (SOURCE in the repo root, copied to web/ each run because web/ is git-ignored). The Regime Protocol page keeps only a pointer (`regime_protocol.market_analog_block`). Page = the MAP (every window a dot, placed by the first two principal components of the direction-only fingerprints, coloured by HOW THE EPISODE ENDED, not by machine clusters; keeps ~47% of the differences, said on the page; faint line = the market's path, click any dot for its story), current-period fingerprint, closest periods, why-it-matches (biggest agreements / differences by leg), the story card, a fan chart (median + middle half + any-day line) with an outcomes table, ways out, and the window agreement grid. After M. McDonough's cross-asset regime map. 14 scored legs daily from 1995 (S&P, Nasdaq, Russell, CHIPS vs S&P = ^SOX / S&P, the leadership leg added 2026-11-22, scored from May 1995 | 2y 10y 3m | Baa + Aaa spreads over the 10y | DXY, USDJPY | WTI, GSCI | VIX); gold / copper (2000+) and MOVE (2002+) shown, not scored. Window dial 5 / 21 / 42 / 65 / 90 sessions; each leg's move / its own trailing 756-session daily vol x sqrt(W); score = w x cosine + (1 - w) x magnitude match, w dial 100 / 75 / 50 (default 75). A candidate must end max(W, 63) sessions before the latest window ends; one match per episode, none within max(W, 42) sessions of a better one; top 8.
- THE YARDSTICK: the same search from ~760 other dates, per window and blend. An ordinary date's best match scores 84-87% (14 legs), so a high score alone is normal. Nov 19 2026 with 14 legs: best match 93-94% at 5 / 21 (beats 93-98% of dates), 92% at 42 and 90 (beats 89-93%), 86% at 65 (beats 60%). Q4 2018 is in the top 8 at all five windows and first at four.
- `analog_episodes.json` (repo root, HAND-EDITED) = the WHY: 60 episodes (Brad 2026-11-22: 'the War seems secondary ... this is now an AI reversal, NVDA thematic' -> the open episode is `2026_ai_reversal` from Oct 7 2026, the day after the index high; War-26's second leg ends Oct 6. Prices agree: Oct 6 - Nov 20 NVDA -47%, SMH -37%, QQQ -20%, SPY -11%, RSP -2%, XLF +1%. The matcher had no leadership leg, so Brad said 'Add the leg': chips vs S&P is now scored. It is 1 leg of 14, so the read is still mostly macro. Effect on Nov 19: Q4 2018 now tops 21 / 42 / 65 / 90 sessions (was 3 of 5), the dot-com bust's first leg rose to #2 at 42; 35 of 40 top-eight slots unchanged; today chips vs S&P -19.7% over 42 sessions, -1.7 sigma); was 59 episodes covering every session 1995 -> today (what was priced, what ended it, how the exit unfolded, exit_type, optional sources shown on the card). ALL are DRAFTS until Brad sets status 'reviewed' (the page badges them): pre-Oct-2025 entries are from Claude's memory, unchecked. Q4 2025 and War-26 were drafted 2026-11-21 from news searches + the project's own prices; War-26 is THREE episodes (Claude's split): the shock Mar 1 - Apr 7, the ceasefire rally Apr 8 - Jul 6 (political reversal), and the open second leg from Jul 7 (fighting resumes, Fed hikes Sep 16). Add / edit episodes there; a window maps to the episode containing its END date.
- DISPLAY ONLY: no ideas, no ledger, no size, no Flash. A deliberate exception to the post-COVID recency rule (history, not trade evidence). The Gulf War analog (analog_regime.py) and its Advisor tab are untouched. Data = Yahoo + FRED via curl (cache web/data/analog_cache/); FRED serves only 3 years of ICE high-yield OAS now, hence Moody's spreads; yen = FRED H.10 (Yahoo JPY=X has bad prints, +17.7% on 2008-12-08); WTI floored at $5 (April 2020). The browser matcher mirrors Python; MKT_ANALOG.check holds Python's top matches (all 15 dial settings matched on day one).

## Fade vs momentum by regime (ratio_regime.py, Brad 2026-10-04)
- Every pairs.csv ratio: a Spread Lab stretch (zc >= +1 / <= -1, rebuilt causally) is scored as MOMENTUM (kept going) or FADE (reversed)
  over 21 sessions vs each window's own base, in regime windows from Brad's stop points: All (2019+), Nov-21, Apr-23, Oct-30-23,
  Election-24 (11-05), Tariffs-25 (04-02), War-26 (03-01). Per-ratio call = most recent window with >= 10 events (edge >= 5, p < 0.10,
  median agrees) -> Kelly/Brier/Blend. Family-POOLED verdicts answer 'fade or momentum market' (pooled n is NOT independent - correlated
  ratios). Nightly after pairs_study -> web/data/ratio_regime.json + research page web/ratio_regime.html (TESTING > Fade vs Momentum: regime map,
  today's regime-consistent candidates with Blend + HELD markers, every stretched ratio by window). Day one: all ratios FADE, strengthening (-3.6 Apr-23 ... -10.5 War-26).

## Margin - PORTFOLIO MARGIN is the basis (Risk tab 4b, Brad 2026-10-05: the AQI account will be an IBKR PM account)
- **LIVE PM MODEL FIXED (2026-11-07; tests: `python tests_pm_margin.py`, no TWS)**: it read tot.maint = $0 from go-live on while IBKR's real maintenance was $81,237. Three causes. (1) live_sync's underlying quote built an unqualified Stock, ib_async can't hash a contract without a conId, a bare except hid the ValueError on every pass, so und_price was never written. Now `live_sync.und_prices`: underlying conId from the option's contract details (cached in live/contracts.json), latest IBKR daily bar by conId (works closed + weekends; in session the forming bar, delayed on this account), fallback the IBKR bar store's close, labelled; und_price + und_src on the row, spot + spot_src in option_marks. FOPs get their underlying FUTURE per contract. (2) FOP rows carry no asset_class, so they would have been stressed as securities: routed on sec_type. (3) Futures read only the frozen demo's what-if file: LIVE now takes IBKR's commodities-segment requirement (account.json, one figure for the segment, no per-contract split). NO FALSE TOTAL: a position nothing can price goes in `not_stressed` with the reason, `status` = incomplete, every tot figure depending on it is None, `partial` = the floor; Risk tab + buying_power show the list, not a number. `ibkr` / `vs_ibkr` (live only, so never in public web/data) carry IBKR's figures. buying_power now compares securities to securities (sec_maint / sec_init) and `regime_of` needs a clear winner: on a small options book the two rebuilds land close in total while disagreeing by name. First run: IBKR securities $76,749 vs rule-based $76,439 (0.4%) vs PM model $73,488 (4.2%), so the account reads REG T; by name rule-based vs model CAT 34.0k/28.0k, LLY 20.0k/18.8k, CRWD 17.4k/13.0k, MU 5.0k/10.4k, AMZN 0/3.2k. So the 4.2% is NOT validation of the TIMS model: only a real PM account or a PM what-if can check it. Not yet seen in a live session (built on a Saturday, closed market).
- `pm_margin.py` (pnl15, after risk_model) -> <desk>/pm_margin.json (live/desk on LIVE). SECURITIES on IBKR's published PM method run on desk marks:
  class = one underlying (stock + options; same name nets across trades), 10-point stress: +/-15% stocks / sector / other ETFs,
  +6/-8% high-cap broad-index ETFs (SPY IWF IWD RSP - RSP/IWD classification to confirm), +/-10% small-cap; options BS-repriced with IV
  implied from the mark + IBKR vol shocks (broad IV +/-75%, others +/-150%, floor 1%); option min $0.375 x mult; broad-index group offsets
  90% of gains; IBKR house concentration (2 riskiest +/-30%, rest +/-5%, joint direction; 'each adverse' shown as a sensitivity);
  initial = 110% maint. FUTURES are not PM products: SPAN / IBKR what-if numbers (Gilt falls back to the desk fm_ladder margin).
- Day one: PM maint $265k = 21% NAV (securities $96k + futures $170k) vs Reg T $567k = 45%; ETF pairs SPY/RSP $2.3k, IWF/IWD $1.7k under PM
  (vs $165k / $110k Reg T). Each-adverse concentration sensitivity = 32% NAV.
- When the PM account is live: margin_whatif.py's what-if numbers become the true PM figures - compare them to pm_margin and fix the assumptions.

## Margin - IBKR what-if (feeds pm_margin; Brad 2026-10-05)
- `margin_whatif.py` (hourly, after risk_model) sends IBKR a WHAT-IF order per open trade (whatIf=True: margin returned, nothing transmitted;
  it checks reqAllOpenOrders = 0 after) -> web/data/margin_whatif.json -> Risk tab "4b Margin". Spreads/pairs/buy-write as one BAG combo
  (SMART stock combos need NonGuaranteed=1); cross-exchange pairs leg by leg; long options add the premium paid (-equityWithLoanChange).
- Caveat: the connected account is REG T with ~USD 100 and no positions, so each trade is margined STANDALONE (30% house concentration
  per trade, no cross-trade offsets) - the total is an upper bound. No ICE Europe permission (Gilt legs not priced). ZN/ZB has no IBKR
  combo definition (legs, spread credit not counted). Day one: maint $567k = 45% NAV vs the Risk tab's 137% gross.

- **DAILY TESTING NARROWED (Brad 2026-11-06: 'narrow it to the 21-day and 200-day lows')**: daily_testing.py now flags ONLY a 21d or 200d stretched low and tests it LONG only; everything in the Nov 5 bullet below other than those two signals is off. Same episode, freshness, suspect and truth-test rules. A shadow record of the dropped signals started 2026-11-09 (see SIGNAL BOARD below). Best of 20 on the same history: judge by the forward record.
- **DAILY TESTING = TWO TESTS ONLY (Brad 2026-11-05: 'lets test only for extreme daily oves and ma stretch')**: daily_testing.py (equities + --commodities) now flags only (a) the close-to-close move and (b) distance from the 5/21/65/200d SMA at the top/bottom 5% of the name's own history (expanding, >= 504 sessions; the MA Stretch Lab spec). Episodes not days (GAP 10), live stretch must have begun in the last 3 sessions, one-day move > 50% in 63 sessions = data suspect. Each signal tested BOTH ways at 5/10/21d on the time-weighted model + truth test; a name passing both ways keeps the stronger read; no confluence bonus (the signals overlap). Candle setups retired from this page only: Range-Close + Weekly Testing unchanged. Placebo Nov 5 (random dates, same counts): 8.3% of tests pass vs 9.1% on random dates; only long after 21d low (15.2 vs 9.0) and 200d low (18.7 vs 11.0) stand out.

## MA Stretch Lab = daily stretch SCANNER (research TESTING > MA Stretch Lab, Brad 2026-10-06)
- Spec (Brad): stocks / ETFs / commodities / ratio spreads that sit at the 95-100th or 0-5th percentile of their HISTORICAL stretch on the 5, 21, 65
  or 200-day MA; flag anything meeting AT LEAST 1 of the 4. `ma_stretch_lab.py` (nightly after stretch_model; ~15 min) -> web/data/stretch_lab.json +
  stretch_lab_lib.json (lookup) -> `stretch_lab_page.py` -> web/stretch_lab.html (filters: class / side / leg / min legs). 437 instruments =
  rc_hist (stocks, equity ETFs, bond ETFs, futures) + pairs.csv ratios (pair_universe.json closes, 2018+). Percentile = EXPANDING over the
  instrument's own history (causal, >= 504 sessions). Odds per triggered leg at +5/10/21/63 from every past episode of that leg/side.
- VERDICTS: group (5 classes) x leg x side x horizon; every event scored vs ITS OWN instrument's base (hit rate and return over its normal drift -
  direction-neutral, so ratio orientation / trend can't fake a fade); one observation per event week; t-test; called pre-2023, BH q <= 0.20,
  confirmed 2023+. Day one: 148 cells -> 26 admitted - stocks: 65d and 200d stretches FADE over 5-10d both sides (t ~3); ratios: 21d/65d fade;
  equity ETFs: short-horizon lows bounce, 65d highs fade. (The FIRST version used the group's raw weekly base and wrongly admitted 'fades' that
  were just the ratio basket's drift - fixed same day.)
- Shadow trades need an admitted group cell, the instrument's own record not disagreeing, a Blend > 0, and a tradeable instrument (no ^index
  ratios). Data-suspect guard: a one-day move > 50% in the last 63 sessions is excluded (CTVA 77.65 -> 12.57 on 2026-10-01, spin-off).
  Trades feed ONLY the Auto Zone book `stretchlab`. Testing Hub bucket 'slab'.
- FRESHNESS (2026-10-07): rc_hist is rebuilt WEEKLY (build_rc_history skips < 6 days), so the lab extends every rc_hist series with
  cache/scan_rangeclose.pkl closes (nightly, ratio-spliced at the last common date). Before this fix the stock/ETF board ran on Oct 1 closes for
  a week. Fresh-episode rule: trades only when the stretch episode began within the last 3 sessions. The pop-out's closes still come from rc_hist.
  FUTURES (2026-11-08): that cache has no =F columns, so futures froze at the weekly rebuild while the page header said current (CL=F read 104.12 from Oct 30 vs 90.83 on Nov 6). `_fut_tail` now extends them from web/data/ibkr_hist (settled sessions only, ratio-spliced); the load prints the futures' last-close dates. Not in that export, so still behind: GBM / GBS / GBX and MBT / MET.

## Query Lab (research TESTING > Query Lab, Brad 2026-10-09)
- Plain-English MA-stretch questions answered instantly: web/query_lab.html (built by `query_lab.py`, static shell) -> worker `/api/query`
  (any session except _demo; page gated via isGated) -> qlParse (question -> spec, shown back as editable fields) / qlClean / qlRun in web/_worker.js.
  Data = Yahoo adjusted daily (yHist/ySeries, same as the idea engine); ratios A/B = ratio of closes. MA warms up on FULL history; events =
  EPISODES (signal runs merged within `gap`=10 sessions), with every-signal-day, baseline and full-history columns; thin flag < 10 episodes.
  No synthetic baskets (SMHEW etc.) - those still need ma_query.py. Parity checked vs Python on KBWB/SPY 200d -5% 2023+ (3 episodes, identical).
- ADVISOR copy = "Ask the Data" tab (advisor_query.html, built in advisor.py from query_lab.component() with client wording + disclaimer; live
  2026-10-09 at Brad's go). Firm logins run it; demo gets 403. Computed live, nothing stored -> firewall intact. No per-firm rate limit yet.

## Name Report + condition engine (research TESTING > Name Report, Brad 2026-10-10)
- web/name_report.html?t=PLTR (built by `name_report.py`, static shell; any signed-in session since 2026-10-11) - tabs: Overview (returns, MA distance + own-history
  percentile, drawdown, 52w range, 21d vol percentile, 2y chart) / Studies (ATH, 52w hi/lo, gaps, seasonality + studies keyed to TODAY's state,
  graded at 5/21/63) / Our research (client-side read of ~15 web/data feeds by ticker + ratios it is a leg of) / Ask (any condition question).
- Engine in web/_worker.js: qcClean / qcMask / qcRun / qcReport; 12 condition kinds (ath atl new_high new_low ma_dist ma_cross move gap day_range
  streak weekday month), AND-combined. Verdict = the Test-an-Idea TRUTH TEST per horizon (signal days spaced > h, up-rate vs window base, binomP,
  ENG rule); the page states the multiple-horizon caveat. Routes POST /api/report, /api/ask. Parity: PLTR ATH-Friday matches Python exactly.
- Question reader: qcParseClaude (claude-opus-5-5, effort low, structured output, fallbacks "default") when the Pages secret ANTHROPIC_API_KEY is
  set; otherwise qcParseRules. Either way the conditions are shown back editable and validated by qcClean.
- **The worker now imports @anthropic-ai/sdk** (package.json; wrangler bundles it from node_modules at deploy, browser build). If node_modules is
  missing, EVERY research deploy fails to compile -> `npm install` in this folder.

## Research Confluence dashboard (claude.ai artifact, Brad 2026-10-10) - ARTIFACT DELETED 2026-10-11 (folded into the Cockpit / ledger)
- (was https://claude.ai/artifact/GHmU1Vo4irYZJWF6qJytke, Dashboard type). Data = `confluence_export.py` (run_daily.bat, right after
  testing_hub.py): re-runs testing_hub.py's own bucket code (everything before its page writing) -> confluence/<asof>/{ideas,buckets}.json (the
  HISTORY, never overwritten) + confluence/latest_*.json. Kept out of web/ (held flags = desk data).
- Independence: Range-Close, STORM 50 and Ensemble 25 = ONE pooled family (STORM + Ensemble pool every cand_*.json); Daily Testing eq+comm = one,
  Weekly ideas+spreads = one. Day one: 39 names in 2+ buckets, only 22 in 2+ independent families; PLTR the only one in 3.
- **STORM 50 + Ensemble 25 RETIRED EVERYWHERE (Brad 2026-10-10)**: storm50.py / ensemble.py no longer run (run_daily, intraday_run); not hub
  buckets or in Testing 15; terminal Radar lost its Ensemble, ETF and Ratio sections (ETF/ratio came only from STORM; ETFs stay covered by
  Daily Testing, ratios by Weekly Spreads + the Spread Lab screener); build_kelly_radar has no STORM source; Auto Zone books ens/storm50 take
  NO new ideas (open paper positions run off their exits); integrity no longer expects their files; out of nav, research home, Name Report;
  protocols status 'Retired'; the old pages carry a retirement banner. NOT retired: STORM Book (storm_book.py, separate scanner portfolio).
  bt_rules.PAUSED_FEEDS still lists 'STORM 50' (harmless).
- Upload = Claude scheduled task `confluence-dashboard-refresh` (08:15 Tue-Sat; desktop app must be open): uploads latest_*, repoints the
  two datasets, deletes the old blobs; asof is stamped in each dataset's updated.by.
- KNOWN BUG (flagged, not fixed): testing_hub.py's Reversal Band bucket reads `win_abs`/`med_abs`, but reversal_band.json has win_up/cont_dn/med
  -> all Reversal Band names are dropped from the hub and from this dashboard.

## Idea ledger + feed checks (Brad 2026-10-10)
- `idea_feeds.py` = THE registry of idea feeds (19: Daily/commodity/Weekly/Weekly Spreads/Top-5, Stretch Lab, Gap-Open, Reversal Band, Testing 15,
  Best Trades, Fade vs Momentum, STORM Book, 7 cand_* scanners) -> one standard idea {protocol, feed, sym, dir, horizon, win, base, n, med, px,
  signal}; win/med FAVOURABLE to direction (cand_* / storm_book store price-direction stats: shorts mirrored; reversal band win = cont_dn).
  price_sym() maps display names to Yahoo symbols (pairs.csv labels, 'A vs B', 'ZS (Soybeans)'). A new feed = one FEEDS entry.
- `idea_ledger.py` (run_daily, after confluence_export) -> ledger/ideas.db (SQLite, git-tracked with -f, NOT in web/): every idea every night
  (idempotent id) + outcomes at 5/10/21 and the idea's own horizon (entry = close of the asof session; ret in the idea's favour).
  A same-date rebuild SUPERSEDES that feed's earlier unscored rows; feeds with no date stamp (cand_*) use the file date rolled back off
  weekends (a Saturday rebuild of Friday's close stays Friday). Same weekend roll in confluence_export. Started with
  the Oct 9 feeds (413 ideas); no backfill exists (web/data feeds are git-ignored). `--summary` = claimed win vs realized hit per protocol.
  IRREPLACEABLE history - needs an offsite copy.
- integrity_check 6b "Feed contracts" (FAIL when a feed's rows lose a required field, WARN on stale / empty-but-usually-full) and 6c "Testing
  Hub consistency" (hub vs feed: dropped ideas, wrong direction, wrong win). FIXED 2026-10-10 by routing the hub's + Testing 15's gap / rev /
  rc buckets through idea_feeds.hub_ideas(): Reversal Band ideas = each group's `today` detections scored from its `names` stats, in the
  EVIDENCE-FAVOURED direction (Brad: cont_dn >= 50 -> short; else long, win = win_up) - was reading a missing win_abs -> 0 ideas; Range-Close shorts now mirrored. Gap-Open standouts are ALL LONG (their `dir` is the GAP's
  direction: down-gaps test the bounce, up-gaps continuation) - the hub was right; my earlier 'shorts labelled long' claim was wrong.
  The ledger logs gap standouts only when LIVE (gapping that day) - the standouts list itself is a name list, not signals.
- Writing files from Python on this repo: keep each file's existing line endings (open(...,'rb') / 'wb'); default 'w' on Windows writes CRLF.

## PRUNE 2026-10-11 (Brad: "cut the obvious") - freeze on new studies/pages unless they replace two
- ARCHIVED (out of run_daily / intraday_run + menus + research home; pages kept with a banner; protocols status 'Archived'): copper_event,
  iwd_island, pltr_washout, soybean_storm (cand_soybean feed dropped from idea_feeds), ai_degross, squeeze_shorts.
- DASHBOARDS FOLDED: the Research Confluence artifact (confluence_export.py off the nightly; task confluence-dashboard-refresh disabled - the
  idea ledger keeps every feed's ideas) and the Daily Candidates artifact (candidates_dash.py off the nightly) -> the Flash Report + Research
  Cockpit. The 07:00 task `candidates-morning` is now PUSH-ONLY (verdict + link from candidates/flash_meta.json).
- QUERY LAB folded into the Name Report's Ask (query_lab.html redirects; query_lab.component() still serves the Advisor 'Ask the Data' tab).
- FULL PRUNE (same day, Brad approved groups A + B; C = the rankers Testing 15 / Best Trades / STORM Book was NOT approved - they stay):
  A) the single-name/pair study loop in run_daily now runs only pairs + ma_stretch (archived: meta_qqq, lly_echo, psce_ijr, spmo_spyv -
  it crashed nightly -, mdy_spy, rareearth, spy_rsp, dollar_regime, rl); B) archived reversal_trend, outside_reversal_day, rvx_duration,
  macro_divergence and the still-running squeeze_shorts (nightly + intraday). dip_buy.py KEPT (it feeds the AI Buy-Writes desk protocol).
  Pages keep a banner and old links; protocols suggest(key) marks reversal_trend + rvx 'Archived'.
- AUTO ZONE: the Kelly and Brier arms take NO new ideas (zone_engine: sizing != "blend" -> no candidates); Blend books carry on; open paper
  positions in the retired arms run off their exits. Ends the Kelly/Brier/Blend A/B/C sizing test.

## PRIMARY IDEAS = Daily Testing + Range-Close Reversals (Brad 2026-10-13: "bring these ideas to the forefront moving forward")
- `tw_model.py` = the shared house model: time-weighted analogs (2026+ x10, Tariffs x8, Apr 2023 x6, earlier x1), weighted base, truth test
  (edge >= +5 pts AND p < 0.10 on effective n), blend_size() (desk Kelly + Brier Blend). range_close.py imports it; daily/weekly_testing keep
  inline copies of the same constants.
- range_close.py COMPLETED REVERSALS now rank by the weighted model (best of 5/10/21 vs the name's weighted base; regime_blend dropped);
  only truth-test PASSES feed cand_rangeclose.json (with h/base/edge/neff/pval/p25/p75). Day one (Oct 13): 53 reversals -> 5 pass.
- `primary_ideas.py` -> Flash Report section "★ Today's primary ideas" ABOVE the funnel (now labelled "Second opinion"): Daily Testing eq +
  commodities + Range-Close passes, same name+side merged (confluence), desk Blend, levels in prices (target / thesis-fails / time exit),
  earnings in the window, book conflicts, data-suspect guard (>50% one-day move in 63 sessions). TRADE = Blend > 0 + no earnings + no
  conflict + clean data + cluster leader; else WATCH with the reason. They skip the funnel's re-test. ONE BET PER CLUSTER (Brad 2026-10-13):
  same direction + 60-session return corr >= 0.7 (rc_hist) or the same regime theme -> the top-ranked TRADE leads, the rest WATCH 'same bet as X';
  each card also lists the HELD positions it adds to (same side, corr >= 0.7 or same theme).
- flash_meta.json carries `primary` [{sym, dir, tier, src, blend}] + primary_asof; the 7am push leads with the primary TRADES.
- Menu: new top-level DAILY IDEAS (Daily Testing, Range-Close Reversals, Daily Testing - Commodities) right after FLASH REPORT; removed from WORKSHOP.
- **SIGNAL BOARD + DROPPED-SIGNAL SHADOW (Brad 2026-11-09: 'i feel like i am losing some of our old tried and true signals ... MA stretch (best and worst); ratio spread returns over x days'; 'ratio's own return over x days')**: `signal_board.py` (morning_refresh before flash; ~80 s) -> web/data/signal_board.json -> Flash section 'The board', read through signal_board.to_html() (never recomputes). Four tables, top 15 each: furthest above / below a 5/21/65/200d average (ma_stretch_lab universe, its legs()), ratios after their biggest gains / drops over 5/10/21/63 days (ratio's own X-day return, top or bottom 5% of its own history, expanding, 504+ sessions). Forward medians at +5/10/21/42/63, graded by BOTH house tests (same rules as qcRun: odds = 10+ episodes, 5+ pts, two-sided binomial; payoff = median vs random non-overlapping dates from every session of the window, two-sided p < 0.10; signal days > h apart). RESEARCH DISPLAY: no size, no desk route. Passing rows -> ledger only (feed board, 'Signal Board'). Day one: flagged 93 above / 106 below / 22 ratio gains / 45 ratio drops; 21 of the 60 shown pass something, about what chance gives (placebo 34-40% across 5 horizons and both tests), so a pass here is a lead. SHADOW: `dt_shadow_stretch.py` (git f4abbd4^, the Nov 5 code: extreme days + 5/21/65/200d stretches, both tails and directions) and `dt_shadow_setups.py` (git 026b866^: hammers, stars, Reversal Day, Open & Go, 2%/5% screen) are FROZEN copies: do not edit the logic. Only their outputs differ (web/data/dt_shadow_*.json, cache/dt_shadow_occ_*, no page) and IBKR client 66. They run with --commodities too, at the END of morning_refresh.ps1 after the deploy (about 10 min in all, so they can never delay the 07:00 Flash). NOT in run_daily.bat: cmd reads a .bat by byte offset, so never edit it while the nightly runs. idea_feeds._dropped removes what the live page still runs (long after a 21d / 200d low). LEDGER_ONLY, so read_all(ledger=True) only: never the funnel, Flash trade lists, Testing Hub or Auto Zone. Protocols registry: signal_board, dt_shadow_stretch, dt_shadow_setups (status lens). Day one (Nov 9): 24 + 19 shadow ideas. WHY THE SHADOW: the live ledger Oct 9 - Nov 8 hit MA Stretch Lab 17% (claimed 70) and Fade vs Momentum 43% (74) at 10 days, about 3-5 weeks of correlated ideas; a warning, not a verdict, and the dropped signals had no forward record at all.
- **UNUSUAL MOVES SCREEN (Brad 2026-11-13: 'a new totally different testing mechanism ... we only test unusual behavior ... a screen model ... silo'd into a daily briefing ... top/bottom 10% of all daily moves for that asset from 2023-current'; 'use your ideas and deliver in both')**: `unusual_moves.py` (morning_refresh.ps1 after signal_board, ~75 s) ranks every instrument's close-to-close move (MA Stretch Lab universe + pairs ratios + main indexes; yields in bp) against its OWN daily moves since 2023-01-01, CAUSAL (each day vs the days before it, 252+ prior, so ranks start early 2024). Tiers 10% (net) / 2.5% / 1% (headline) each tail; vol multiple = move / sd of the previous 63 moves; CLUSTERS by theme/sector/class with the share flagged (group-wide moves sorted first); own record after past tails (5/21d up vs normal); screen-context table per class x side (drift-adjusted class-median 5d, one obs per date, BH) - day one: NO class has an edge at q<=0.20, so flags are unusual, not predictive. Data suspects (>50% day in 63 sessions, futures roll-sized day) set apart. A SCREEN: no size, no trade, no gate. Outputs: web/data/unusual_moves.json (public, no held), backtest/unusual_moves.json (private + held), reports/Unusual_Moves_<asof>.pdf (daily briefing). Morning Desk section 'Unusual moves' (desk.json keys unusual = 2.5/1% tails + held, unusual_clusters; datasets unusual / unusual_clusters; the four morning-desk task prompts write EIGHT datasets). Idea ledger only (idea_feeds.LEDGER_ONLY feed 'unusual', dir = the move's own direction, horizon 5). Protocols 'unusual_moves' (lens); integrity Model files. LENSES (same day, Brad: 'yes add the gap and consecutive day lenses and then retire what you think we should'): day, gap (open vs prior close; stocks/ETFs from cache/scan_rangeclose.pkl, indexes from Yahoo; no futures, no ratios), streak (current run of up/down closes vs every COMPLETED run on the same side since 2023, 40+ runs, side from the run's sign), r4 / r5 (4- and 5-session returns). Base rates + drift = the window's own. Mirror ratios dropped. Runs AFTER the 06:45 deploy in morning_refresh.ps1 (about 4 min, so it can't delay the 07:00 Flash); Morning Desk name table = day/gap/streak at 2.5%+, r5 (else r4) at 1% only, held any tier, cap 60; group table carries the lens. RETIRED same day: weekly_extremes.py (-> r5) and fourday_lookbook.py (-> r4), out of run_daily.bat; both scripts now exit unless --run-anyway. PDF ON THE DASHBOARD (Brad same day: 'yes'): the pre-open job (morning-desk-preopen step 0) uploads reports/Unusual_Moves_<asof>.pdf as an asset of the Morning Desk artifact, records {asof, url, id} in morning_desk/unusual_pdf.json and deletes the previous PDF asset; morning_desk.py puts status.unusual_pdf (only when its asof matches the screen's) and the page shows 'Open the full Unusual Moves PDF' (href must match /_blob/<32 hex>). KEPT: the Signal Board ratio tables (Brad asked for them on Nov 9 and they grade forward odds at 5-63d with both house tests; the screen has no 10/21/63-day lens). Day one with lenses (Nov 12): 649 readings; screen context across 56 lens x class x side cells: NO edge at q<=0.20 (closest: equity-ETF gap-downs bounced 57.5%, p 0.006, q 0.29). Day one (Nov 12 close): 95 flags (1%: 0 up / 3 down; 2.5%: 1 / 6; 10%: 26 / 59), led by a rates + metals selloff (bond ETFs 9 of 14, US yields 3 of 4, metals futures 3 of 5).
- **UNUSUAL MOVES STRATEGY (Brad 2026-11-13: 'build out a recommended trading strategy utilizing these studies - include duration expected, structure and if it passes the gating for the TEF model ... a dashboard list with the 20/30/30/20 model of profit/loss for download'; 'yes make it daily')**: `unusual_strategy.py` (morning_refresh.ps1 right after unusual_moves.py) reads backtest/unusual_moves.json + backtest/unusual_episodes.json (each flag's past tail days with fwd 1..21; unusual_moves also writes wbase = time-weighted base per h and side, sdh, vol1y, next_report). Tests each flag long AND short at 5/10/21 on the house model (tw_model.wstats/truth, favourable median > 0); best pass = the idea, DURATION = its h. TEF GATE: house test, FADE of the move (continuation = off-mandate), Brier size > 0, no earnings in the hold, tradeable vehicle (indexes -> ETF proxy, yields -> Treasury future the other way, ratio ^legs via proxy, synthetic baskets / VIX / bills = none), clean data, not against the book, one bet per cluster + direction (one trade per vehicle + direction first). STRUCTURE = STORM launch prefs (debit spread if 1y vol >= 30% else credit spread, 8-16% wide, indicative strikes, first monthly after the exit; stock alternative); futures outright (whole contracts via FMULT; under one contract -> P/L of ONE contract, labelled); pairs equal dollars. 20/30/30/20 LADDER: stocks +4/8/12/16, L1 -3% (20%), L2 -6% (rest); futures/ratios/yields sigma rungs (0.5 sigma takes, L1 0.6, L2 1.2 of the h-session sd); $ P/L per rung on live NLV; plus a CLOSES-ONLY replay of the ladder on every past episode vs holding to h. Outputs PRIVATE: backtest/unusual_strategy.json, backtest/strategy_dash/{summary,trades,ladder}.json, reports/Unusual_Strategy_<asof>.csv. Dashboard https://claude.ai/artifact/Dghza3DWEdEmgp7mka5UBK (Dashboard type; page source backtest/strategy_dash/index.html, one-writer) - datasets summary/trades/ladder as attached files; CSV download from Sources. Claude task `unusual-strategy-daily` (weekdays ~07:15-07:25, desktop app open) uploads the three files, repoints the datasets (updated.by 'Strategy job <asof>'), deletes the old blobs, pushes a one-line summary. SAME DAY (Brad: 'run the same testing with the current trading day ... place trades before the day is over'; 'stretching our TEF modeling out 21 days'; 'option ideas are too close together and lack liquidity'): `unusual_moves.py --live` replaces/appends today's bar from Yahoo (only on series current through the prior session; outputs backtest/live/, never web/data or the ledger), `unusual_strategy.py --live` reads it; `--h21` judges every idea at 21 sessions only (outputs *_h21). `option_picker.py` builds spreads from the delayed CBOE chain: expiry with the most OI 2-45 days past the exit, every leg OI >= 100 and bid/ask <= 35% (sell) / 40% (buy) of mid or <= $0.10, width 8-16% and >= 2 listed steps, debit 20-60% of width / credit >= 20% of width at mid, debit long leg delta 0.40-0.62, credit short leg 0.25-0.40; tries the other kind, else 'no liquid spread - trade the stock'; contracts sized to min(house size, 0.75% NAV) / max loss. Conflicting read rule: a vehicle passing both ways trades neither. CAVEAT stated on the page: 6 tries per flag, the screen found no class edge, so passes are leads; 'horizons passing' column. Day one (Nov 12): 649 flags -> 171 pass the house test -> 30 pass the TEF gate (81 failed as continuations); ladder replay avg about +0.3 to +1% per trade.
- **WEEKLY UNUSUAL MOVES (Brad 2026-11-15: 'build out a model based on weekly triggers and probability trade ideas from our list'; 'yes run it, ledger only')**: `weekly_strategy.py` (morning_refresh.ps1, SATURDAYS only, then idea_ledger.py) = the Unusual Moves universe on weekly closes (W-FRI last close, the week in progress never used). Triggers vs each instrument's own weeks since 2021 (52-week warm-up, causal): wk = week's return, wrun = run of up/down weeks vs completed runs (20+), w4 = 4-week return; tails 10/2.5/1%. Each tested long + short at 1/2/4 weeks (episodes >= 2 weeks apart) on tw_model, then the same TEF gate / vehicle / option_picker / ladder replay as unusual_strategy.py. Outputs: backtest/weekly_strategy.json + backtest/strategy_dash_weekly/ + reports/Weekly_Strategy_<week>.csv (private); web/data/weekly_unusual.json (public, NO book data: its `tef` = the gate minus the book check, horizon in sessions = weeks x 5) -> idea_feeds LEDGER_ONLY feed weekly_unusual. NOT on the strategy dashboard, Flash, funnel, Testing Hub or Auto Zone until it earns a forward record. Day one (week ending Nov 13): 307 triggers -> 104 pass the house test (34%, about the placebo pass rate seen on the Signal Board) -> 23 pass the TEF gate. Same day: the Workshop Weekly Ideas ledger read ~55% hit at 5d vs 66-69% claimed over 5 weekly batches (Nov 6 batch 28%); Weekly Spreads 47%, last two batches 20% / 8%.
- **THEME REVERSALS (Brad 2026-11-08: 'yes add both lists to the nightly')**: `theme_reversals.py` runs the Completed Reversals rule + house test on the energy regime list (regime_blend.ENERGY, no futures / leveraged / delisted: 56 names) and SMH + its 25 holdings; about half are outside the Range-Close universe. run_daily.bat and morning_refresh.ps1, just before range_close.py, which shows it under Completed Reversals (web/data/theme_reversals.json; own cache scan_theme_reversals; integrity 'Model files'). Latest session only. Fails the test = no size, no levels. Regime column display only. Passes go to the IDEA LEDGER ONLY (Brad 2026-11-08; idea_feeds.LEDGER_ONLY, feed theme_rev, read_all(ledger=True)): scored forward like every feed and visible in the Research Cockpit and ledger summary, but NOT in cand_rangeclose, the candidates funnel, Flash's trade lists or Auto Zone. No held / live data on it (public). Yahoo's calendar goes blank after a report (next_report falls back to its earnings-date list); most of these names are outside earnings_calendar. Day one (Nov 6): 10 fired, RRC short passes (p 0.053, regime window no edge, 53 vs 52), which is what chance gives. Nov 5: 87% of the energy names fired the fade together = one event; after 50%+ days, shorting XLE won 28% vs 40% at 21d (found by looking, a lead only).

## DECISION LEDGER + per-node SCORECARD (Brad 2026-10-14, spec docs/decision_records_spec.md - the North Star before any LLM step)
- `decisions.py` (nightly after idea_ledger) -> ledger/decisions.db (git -f, NOT web/): one row per DECISION (enter / override / exit / skip /
  reverse / restate). A SWEEP of order_log + positions covers every booking/exit script (first fill = enter; each day's closing fills = exit,
  who 'rule' for AUTO/ladder/stop/ratchet/time exits, 'brad' for DESK close / user exits; note 'OVERRIDE' = override). MANUAL rows (chat
  decisions with rule_says + why) replace swept rows with the same dec_id - ADD ONE to decisions.MANUAL whenever Brad makes a call in chat.
  primary_log snapshots each Flash primary list; a primary TRADE not opened by the close of its next session = 'skip' (who brad).
  Outcomes fill when the position closes (realized, return on opening capital, days, best/worst daily-mark P&L, capture).
- `scorecard.py` -> ledger/scorecard.json -> Flash Report section 5 "The decision scorecard". Nodes vs counterfactuals: N3 ideas, N4 filter
  (logging), N5 sizing (within stock / debit option / future - credit spreads excluded: logged capital = credit), N7 overrides (win rate; exits
  pending a price-after counterfactual), N8 execution (not measurable on a model ledger), N9 exits (green trades that finished flat/red).
  MIN_N 10, FLAG at 30+. Day one: 623 decisions back to Aug, 86 overrides, 216 closed entries; FLAGS: stock sizing trails equal size,
  55 of 170 ever-green trades finished flat or red. Pair legs are scored as separate stock entries (caveat).

## FLASH REPORT - the front door for trade ideas (Brad 2026-10-11)
- web/flash.html (flash.py, nightly after cockpit.py; any signed-in session) = the ONE page for "what do we trade": 1 data gate, 2 trade
  cards (candidates.py), 3 watch list with reasons, 4 book check (same name held agrees/CONFLICTS, 60-session corr >= 0.6 with each open
  position, held names reporting / macro in the next 10 sessions + same-theme peers; direction from the position's STRUCTURE), 5 procedure
  scorecard (claimed vs actual per protocol + the Flash Report's own picks from the ledger), plus what changed vs the previous report.
  Menu: FLASH REPORT is the first top-level link; the TESTING group now DISPLAYS as "WORKSHOP" (export_dashboard _DISP - the internal key is
  still TESTING). candidates.html is a redirect to flash.html (candidates_page.py retired from the nightly). flash.py also writes
  candidates/flash_meta.json, which the 07:00 task `candidates-morning` ("Flash Report: 7am push") pushes with the link.

## Candidate funnel (Daily / Weekly Candidates, Brad 2026-10-10)
- `candidates.py` (run_daily after idea_ledger; `--weekly` = Weekly Ideas + Weekly Spreads only) -> candidates/<asof>.json + latest.json /
  latest_weekly.json (local, not web/). Pool = idea_feeds ideas for the latest feed date; per name+direction: feed evidence house-shrunk vs
  the NAME's own base, weighted by the feed's LIVE status in protocols.json (Desk-eligible 1.0 ... Paused 0.2, Retired 0; re-rankers t15/bt/
  sbook = one family); INDEPENDENT re-test (stretch on the more extreme 21/50d MA, truth test at 10/21, both halves pre/since 2023 positive);
  TEF lens; earnings + FOMC/CPI/payrolls in the window; Kelly/Brier/Blend; exits from the re-test's own MAE/MFE; 60-session corr >= 0.7 or
  same regime theme = one bet; data gate from integrity.json (clean/degraded). TRADE = pass + on-mandate + no earnings + Blend > 0 +
  tradeable + not both ways + cluster leader; WATCH = passed but missed a rule (reason written). Day one (Oct 9): 1 trade (GC=F long), 12 watch.
- DELIVERY (Brad 2026-10-11: both + 7am push): (1) research page web/candidates.html (candidates_page.py, data EMBEDDED; any signed-in session -
  opened to all 2026-10-11, was master-only); (2) private dashboard artifact (DELETED 2026-10-11, folded into the Flash Report) was fed by
  candidates_dash.py -> candidates/dash_rows.json + dash_meta.json, uploaded by Claude task `candidates-morning` (07:00 Tue-Sat, ~10 min
  jitter) which also sends the phone push (needs Remote Control connected; else desktop notification). Trade cards: expression + Blend $,
  option alternative per STORM launch prefs (debit spread if 1y vol >= 30%, credit spread if lower, 8-16% wide, indicative strikes), ladder
  at the re-test's own median/75th-pct best moves, hard stop at its 75th-pct adverse move, time exit. The brief's own picks are ledger feeds
  dc_trade / dc_watch ("Daily Candidates · trade|watch") - nightly order: candidates -> page -> dash -> idea_ledger -> deploy.
- `event_calendar.py` -> ledger/events.json: yfinance earnings per name (re-fetched after 3 days or once passed); macro tables FOMC
  (federalreserve.gov) + CPI + payrolls (bls.gov schedules) fetched 2026-10-10 - update when the agencies publish. Nothing estimated.

## Research Cockpit (research TESTING > Research Cockpit, Brad 2026-10-11)
- web/cockpit.html (cockpit.py, any signed-in session - opened to all 2026-10-11) reads web/data/cockpit.json (cockpit_export.py: the idea ledger's last 180 feed
  dates, columnar, outcomes at 5/10/21/own horizon, regime theme). Filters (dates, protocols, side, theme, scored-only, search) -> a
  claimed-vs-actual strip, a per-protocol calibration table (claimed win vs realized hit at own horizon; gap = overconfidence) and the ideas
  table; click an idea -> its Name Report in the side panel. Nightly: idea_ledger -> cockpit_export -> cockpit -> deploy.

## Query Machine (research top-level tab, Brad 2026-10-14)
- `query_machine.py` -> web/query_machine.html. Plain-English price-condition questions -> worker POST /api/ask (qcRun): conditions AND-ed on one
  session, any condition can carry `lag` (judged on the PREVIOUS session: "was already below its 65-day MA"), truth test per horizon, `regimes`
  (same test in Full / 2011 / Nov 2021 / Apr 2023 / Oct 30 2023 / Election 2024 / Tariffs Apr 2025 / Q4 2025 / Iran War 2026), `paths` (spaghetti).
  Claude reader for signed-in sessions; the rules reader now knows futures names (silver -> SI=F, SI + "futures" -> SI=F), bare "% drop" = 1-day
  move, "below its N-day MA" = ma_dist pct 0, "already/was" -> lag.
- Trading brief (in the browser): best horizon, direction, odds, median / 25-75, stop (10th-pct adverse path) / target, house Kelly/Brier/Blend,
  regime-disagreement flag, trade ideas by instrument (futures outright + FOP spread / stock + debit or credit spread by vol / pair legs).
  "Send to the trading desk" -> POST /api/brief -> D1 `qm_briefs` -- DESK SESSIONS ONLY (master or env DESK_USERS); an advisor session gets 403
  (firewall). `qm_ingest.py` (hourly, after intake_run) pulls 'new' rows -> web/data/qm_briefs.json -> terminal Radar "Query Machine briefs"
  (`qm_view.py`). Staged only; Brad books in chat (feed "Query Machine"; protocol registry entry query_machine).
- CALENDAR-PERIOD BARS (Brad 2026-10-30: "QQQ makes a new All time high during a calendar month and reverses to close lower on that month"):
  condition `period_high` (per week|month|quarter, side up = new high / down = new low, n = lookback sessions or none = ALL-TIME, ref back =
  the period closed back below the old high) fires on the period's last session; its intraday high must beat the old record by > 0.001%
  (Yahoo adjusted highs carry float noise - QQQ May 2019 flipped call to call). `period` gained ref open (vs the period's own first open) and
  pct 0 = strictly higher/lower. Month questions default to +5/21/63/126/252 (labelled ~1/3/6/12 mo). The rules reader reads 'new ATH during
  the month', 'intra-month high', 'months where X hit an all-time high', 'closes the month lower / in the red / below its open / back below the old
  high'. EVERY multi-condition answer now carries `parts` (each non-calendar condition dropped, same test re-run) -> page 'The answer' block:
  pass/fail, 'does every piece matter?', 'the simpler idea carries the evidence' when a reduced version is tested and the extra condition adds
  nothing; `forming` = the period in progress judged as if it closed now. MISREAD GUARD: a question naming a calendar week/month/quarter with
  nothing periodic in the spec gets spec.warn at the top of the answer (the old reader silently tested a DAILY ATH close instead).
- DROUGHT (Brad 2026-10-30: "SPY consecutive sessions without a -2% down day"): kind `drought` {side down|up|either, pct one-day move, n run
  length (none = TODAY's run, resolved in qcRun + a note), ref reach = fires the day the run hits n (one per run) | break = the first big day after
  n+}. Rolling panel = the run counter + the 5 longest runs; the answer states today's run vs every completed run and, while the session is
  open, today's move so far (the count includes today's unfinished bar). Parity: SPY 336 completed runs, median 6, max 895 (= Python).
- INTRADAY BRIEF + PDF (Brad 2026-10-30): intraday results get 'Create trading brief' / 'Full report (PDF)' (makeIntradayBrief, pickIntraday): the best
  TESTED read among the rest of the session (h 0, entry at the checkpoint print, MOC exit, stop = 90th-pct run-up / 10th-pct further low after the
  checkpoint, target = 25th / 75th-pct close) and the days forward (house exits, time stop); same payload as the daily brief + mode 'intraday' and
  horizon_label ('12:30 to close', shown by qm_view on the terminal). Fails the test = no size, send disabled. Headless PDF check: Edge
  --headless=new --print-to-pdf on query_machine.html?q=<intraday question> (6 pages for the QQQ 12:30 study).
- TRADING DAY OF THE MONTH (Brad 2026-10-30, "QQQ closes at least -3% and its the last trading day of the month"): kind `tdom` {side last|first, n =
  sessions from that end, 1 = the day itself}; a CALENDAR filter (CALK: normal = the same days in every month, no lag, open entry allowed);
  qmMonthPos adds the weekdays left in the month in progress (holidays aside). Reader: 'last/first (N) trading day(s) of the month', 'month-end'.
  Same day: SIGNED CLOSE rule - 'closes at least -3%', 'closes -3% or worse', 'closed +2%' (the sign = the side; before this they read nothing).
- SEASONAL WINDOWS + PRESIDENTIAL CYCLE (Brad 2026-11-02, "SPY returns over the first 10 days of November during a mid-term election year"):
  kind `cycle` {days: [year % 4]: 0 election, 1 post, 2 midterm, 3 pre} - NOT a baseline filter (normal = the same window every year); tdom
  gained `exact` (exactly the n-th session from that end). Reader: 'first N days of <Month>' = the previous month's last close (tdom last 1
  exact + month) with horizon N featured; 'last N days of <Month>' = tdom last N+1 exact. A question made ONLY of calendar filters is compared
  with EVERY session (its own slice would be the signal - it read 'no difference' by construction). Ticker reader: an explicit ^SYMBOL wins and
  the S / P of 'S&P' are never tickers ('S&P 500 (^GSPC)' read as S before). Day one: ^GSPC 24 midterm Novembers since 1930 - first 10 days
  67% vs 56% (p 0.41, lean); first 5 days 88% vs 68% (p 0.048, tested - one of 3 horizons); SPY since 1994 n8 75% vs 70%.
- STUDY REVIEW = the CLIENT EDITION (Brad 2026-11-03: "a reporter style take on the study that can be downloaded for the pdf distribution"): result button 'Study Review (client)' -> makeReview() in query_machine.py -> a news-style write-up built ONLY from R by a fixed template (same study = same words): headline by verdict, lede, what followed, the test in plain words, what the record can't tell us (observational, n, decades, earliest vs latest half, the regime window that reads most differently), the calendar angle (which months the episodes fell in, the latest episode's month and the next month across every year, what the month after each earlier episode did), each episode MEASURED (engine qmMeasure: the period's move + label; ytd_giveback -> YTD in / out / share given back; n-day move), a historic-reference SCATTER (measure vs +21d, pending episode = dashed line; judged on the RANKED correlation, the measured one shown and the extreme episodes named when they differ), paths chart, horizon table. NO desk content (no size, structure, stop, 'trade') - Advisor firewall. Print = the review alone (body.qm-client). Link / headless PDF: query_machine.html?review=client&q=... (Edge --headless=new --print-to-pdf). Engine adds `episodes[].m` + `monthly` [[yyyy-mm, move]]. DISCLOSURE = DRAFT until the CCO signs off (RV_DISCLOSURE_APPROVED in query_machine.py; the PDF says 'not for distribution'). Daily questions only (not intraday / pooled / hedge yet); the Advisor 'Ask the Data' tab runs the older Query Lab, not this. SAME DAY (Brad: 'for each one going forward'): the measured table + scatter (with its read) + calendar angle are rvExtras(k), shared - every DAILY study's page and Full report PDF now carry them (panel 'Each episode, measured' before the episode lists; it replaces the print-only plain episode list); the small-sample caveat on the correlation only under 30 points. Checked: SPY -3% day (49 eps, ranked -0.04), CL=F +5% day (59), QQQ give-back (13); reports/QM_Full_SPY_down3_2026-11-03.pdf (8 pp). Day one: reports/QQQ_Study_Review_YTD_giveback_2026-11-03.pdf (Oct 2026 qualified: 20.8% YTD -> 12.8%, 38.6% given back; 13 episodes, no horizon tested; give-back size vs +21d ranked -0.46, measured -0.82 = the 2000-01 months).
- STUDY REVIEW CARRIES NO VERDICT (Brad 2026-11-10: 'we dont need to recommend or not recommend the idea in these client study reviews ... show the historic unusualness and forward returns'): makeReview no longer says pass / fail / significant, and has no 'Does it pass our test?', 'Our test' tile or Read column. It leads with a 'How unusual is this?' section (share of sessions, episodes per year, typical and longest wait, spread by decade, last five years, where the latest episode ranks by size; headline tier very rare <= 0.2 a year, rare <= 1, uncommon <= 3, occasional <= 8, else common), then forward returns vs normal at every horizon with worst and best. NO FEATURED HORIZON (Brad same day: 'encapsulate all of the days, looking for anomalies and commonalities'): it reads every session of the forward path (R.paths, up to 126; worker adds paths.bup = normal share above the start per session). 'What the episodes had in common': sessions ahead of normal, longest run, range of the share higher, median low / high, how many traded below and above the signal close, what the strongest and weakest (averaged across every session) shared by era and size, size vs outcome across horizons. 'Where they broke from the pattern': widest gap from normal, turns that held 5+ sessions, 5+ session stretches 10+ pts from normal, episodes outside the Tukey fences on the whole-span average and what removing them does. Chart rvdays; the scatter uses the whole-span average. Descriptive only, no test. Observational caveats, normal comparisons and the draft disclosure stay. The house tests are unchanged on the internal page, the trading brief, the send button and the desk gate. CCO still has to sign off the disclosure (RV_DISCLOSURE_APPROVED).
- MONTH TO DATE AT THE N-th TRADING DAY (Brad 2026-11-17: "QQQ is lower by at least -2% in November after 11 trading days ... what the next 40 days returned"): rules reader `mtdS` -> tdom first N exact + move over N sessions (N back from the N-th trading day = the prior month's last close) + month; conditions are de-duplicated at the end of qcParseRules. "next N days" now counts trading sessions when the question already counts in trading days / sessions (else still calendar days). Day one QQQ: 5 past Novembers (2000, 2007, 2008, 2012, 2025) + 2026 live (-4.16%); 40-session returns -19.9 / -6.5 / +2.7 / +8.0 / +3.1, 3 of 5 up, median +2.7% vs +3.1% normal - no test passes.
- YTD ROUND TRIP (Brad 2026-11-20: "The QQQ was up over 20% YTD and now is negative and it is Q4. What happens forward out 126 days"): worker kind `ytd_round` {gain = the best YTD close earlier in the SAME year, %; pct = YTD now at or below, 0 = strictly negative; YTD vs the previous year's last close, adjusted closes}; true on every session the round trip stands (the episode rule groups a spell, so a Q4 filter still finds 2000, which went negative in April). Rules reader: "was up over 20% YTD and now is negative / only up 2% / flat (= +2%)"; episodes carry m.ytd_peak / ytd_peak_d / ytd_now; refused on calendar spreads. Horizon reader: "out 126 days", "126 days forward"; 21/42/63/126/252 "days" = sessions. CAVEAT: short horizons count several days of one spell (QQQ +5d "n 13" = 2 episodes). Day one: QQQ 2000-10-02 (-60% at +126) and 2018-12-19 (+22.6%); ^NDX 1987 x2 + 2000; no test. Today QQQ +1.4% YTD after +24.1% on Oct 6 (not yet negative). POOLED: `ytd_roundtrip_pooled.py` (Range-Close universe, CSV/JSON in reports/, no page): peak 20 / negative / Q4 = 589 events, 206 names, 28 years; beats SPY 22/27 years at +126 BUT these names beat SPY on 62.3% of ALL same-month sessions (survivorship) vs 62.2% after a round trip - NO EDGE once the baseline is measured; absolute 67% vs 69% normal; 2020+ excess -0.2.
- INSIDE RUN (Brad 2026-11-16: "after a large down day of at least -4% in SPY, the next 6 sessions stayed inside the range of that down day...then closed at least -1.5% lower on day 7, but still within the range"): worker kind `inside_run` (side down|up, pct = the big day's close-to-close move, n = sessions after it that each trade inside its high-low range); fires on session n+1 when it also CLOSES inside the range; pair with move n 1 for the trigger day's close. Rules reader rule `insr` (both "down day of at least -4%" and "-4% down day" word orders; the trigger close is read from the text after it). Day one: SPY has done it exactly once since 1993 and it is TODAY (Nov 5 -4.41%, 6 inside sessions, Nov 16 -1.91% inside) - no history to test; XLY also fired today on a -3% variant.
- SESSION ATH + INTRADAY REVERSAL (Brad 2026-11-16: "LLY trades to a new ATH up at least 1% during the session, then reverses and closes the session down at least -1%"): worker `period_high` accepts per "day" (each session is its own period: intraday high beats every prior high, all-time or n-session); the rules reader maps "during the session / day", "intraday ATH", "session that hits a new high" to it, and a new IRV rule reads "up X% ... then (reverses and) closes down Y%" in % as excursion up X + move down Y (gap phrase excluded; the 32nds/points version stays exm). The "intraday moves were left out" note no longer fires when an excursion or session high is tested. Day one LLY: 14 sessions since 1985 (6 since 2021, latest 2026-11-05); odds test fails at every horizon; payoff test passes at 5 days DOWN (median -1.49%, p 0.071).
- THE ODDS OF A BIG MOVE (Brad 2026-11-10: 'no reliable edge findings ... could actually be significant edge and that is purely the movement odds ... the probability of a significant directional movements for the reader'): worker truth[h].big (qcRun, per horizon): T = 75th percentile of the name's ordinary ABSOLUTE moves over that span, the same size up and down (a bottom-quarter cut on a rising market is only about -1%); shares up / down / either vs normal, exact binomial p. DISPLAY ONLY: not a route to pass, no size, no send button. Internal page: panel 'The odds of a big move' + a line in The answer when something is 5+ pts from normal at p < 0.10; client Study Review: 'The odds of a large move' with the same numbers and no p-values. Day one: XLI up 3% below 200d: odds of finishing higher p 0.61 at +63d, but up 10%+ 53% vs 19% normally; SPY -3% day big moves either way 50-62% vs 25%; QQQ at a new high 10-15% vs 25% (quieter); MU +5% day no effect. PLACEBO (random dates, XLI SPY XLE XLK, 5+ pts and p < 0.10 at any of 5 horizons): finishing higher 24%, big up 26%, big down 22%, either 28%, any of the three 50%. Either-way readings are partly volatility clustering.
- RECENCY FOCUS (Brad 2026-11-03: "if I click on the time frame showing Oct 30 2023, then lets only extrapolate that period ... run it against the previous data to show net differentials ... recency vs the older studies"): every regime row (not Full history) has 'Focus >' -> focusWindow(): the SAME spec re-run twice via /api/ask - start = the window's start (signals, base, episodes, measured table, scatter, calendar, brief, PDF all from that window; warm-ups still use full history) and end = the day before (everything older). Page top: focus banner + 'Recent vs older' panel - each period judged against ITS OWN normal (recent bull drift is not counted as edge), net change in edge per horizon, median-vs-normal before -> recent, p of the change (two-proportion, approximate), the data-mining caveat. Brief / report header / JSON (`focus`) / client Study Review ('Recent vs older', 'our test') carry the focus; 'Back to full history' restores; a new question clears it. Link / headless PDF: query_machine.html?win=2023-10-30&q=... (+ &review=client). CLIENT REVIEW IN FOCUS = ONLY THE CHOSEN WINDOW (Brad same day: 'shadow only what is chosen - not the entire construction'): no Recent-vs-older section, the 'reads differently' caveat quotes only windows inside the choice, and the page + desk-brief regime tables drop windows starting before it (the engine computes every window over the full history); the calendar angle needs 24+ months so a short window shows none. The internal page + Full report keep the comparison. Checked: SPY -2% day, Q4 2025 = 3 episodes in the table = the 3 in the review + 3 scatter points; reports/SPY_Study_Review_down2_Q4-2025_2026-11-03.pdf. Day one: QQQ new ATH close, Oct 30 2023 vs before -> neither period passes; biggest change +21d -10.0 vs -3.5 pts edge (p 0.65) = noise. DEPLOY LESSON (same day): my toml dance collided with the 08:30 hourly research deploy (it failed: 'Missing wrangler.toml'). Before renaming, check no wrangler.toml exists AND no node.exe 'pages deploy' process is running (match node.exe only - a bash -c line contains the same text).
- RECENCY FOCUS IN EVERY PRIMARY FEED (Brad 2026-11-05, "apply the recency focus" to the other feeds): `tw_model.focus()` / `focus_txt()` = the Query Machine Focus comparison applied automatically at each idea's winning horizon: episodes split at FOCUS_START 2023-10-30 (Brad's stop point) into recent vs older, each UNWEIGHTED vs its own period's normal (every session of that period), net edge change tested two-proportion (Agresti-adjusted s.e.; only when both sides have >= 5 episodes, else 'too few episodes to test'). Reads: recent passes on its own / agrees (untested) / shows no edge / disagrees / no episodes since; '- pattern changed (p x)' when p < 0.10. Wired: daily_testing.study (brief 'Recent vs older' section + dt_ideas*.json `focus`), weekly_testing.study (brief + dt_ideas_weekly.json), range_close _rd_score (REVDAY + cand_rangeclose.json + 'Since Oct 2023' column), primary_ideas cards ('Recent' row on Flash). DISPLAY ONLY - the time-weighted test still gates and sizes; NO GATE - Brad 2026-11-05 'no gate needed'. Day one (Nov 5): 9 Flash primaries, none where the recent window disagrees; EQIX recent n1, SYK n2 (thin).
- PAYOFF TEST = SECOND WAY TO PASS (Brad 2026-11-09, XLI up 3% below its 200-day: 'add the payoff test as a second way to pass'): the hit-rate test only counts finishing higher, so it cannot see a signal whose gains are simply larger on a name that rises two-thirds of the time anyway. `qcPayoff` in web/_worker.js (qcRun only, per horizon -> truth[h].pay / .pays): the signal's MEDIAN vs random sets of n non-overlapping dates from the same STATE (ma_dist / peer_rsi conditions kept, the trigger dropped; no state or no trigger = the hit-rate test's own sessions), two-sided p < 0.10 as the binomial is, median must point the same way, NO minimum sample (Brad), seeded from the question so the same study returns the same p. `tested` stays the odds test; PASSES(x) = tested or pays drives the answer, pickHorizon, brief size and the send button; brief payload adds pass_route. Client Study Review: verdict stays on the odds test, payoff stated beside it. A signal too frequent for fresh non-overlapping draws (n x (2h+1) > 60% of the pool's span) gets no payoff test at that horizon (first version 503'd on the hosted worker: SPY above its 50-day). NOT in intraday, pooled EARN400, regime rows, Name Report verdicts or intake. Day one: XLI +63d median +10.6% vs +6.4%, p 0.018, passes; +42d p 0.21 fails. PLACEBO (random dates, XLI XLF XLK XLE, any of 5 horizons): odds route 21-26%, payoff route 26-33%, either 34-40% - the second route raises false passes from about 1 in 4 to about 2 in 5. Sizing unchanged, so a payoff pass can reach the full Brier band. DECIDED (Brad 2026-11-10: 'No...keep it'): no cap on payoff-only passes; they size like any other pass. Do not re-raise.
- BRIEF SIZES IN % OF NAV (2026-11-09): the page and desk payload had a hardcoded $1.25M (the frozen DEMO NAV), overstating every brief about 1.66x against live NLV. query_machine.py now holds no NAV figure: sizes are % of NAV, and a calendar spread sends sizing.risk_pct_nav + usd_risk_per_spread instead of a contract count (a count would reveal NAV). qm_view._size converts to dollars / spreads from vehicle.nav() when the private terminal renders, never in web/data/qm_briefs.json (public). Live NLV unreadable = % only, never the demo figure. Do not add an account figure to query_machine.py.
- OPTION STRUCTURE MODE (Brad 2026-11-11, ORCL +9%: 'what is a good option structure given the forward return history ... over the next 30 days ... build this type of language into the Query Machine'): web/_worker.js qsIntent / qsPrep / qsBuild / qsAttach. A question asking for an option structure / straddle / call spread / iron condor etc., or the page's 'Option structures' button / expiry selector ({structures:{expiry, h}} on /api/ask), prices 15 DEFINED-RISK structures (long call/put, call/put debit spreads 8/12/16% wide, bull put / bear call credit 12% wide, straddle, strangle +/-8%, iron fly +/-12%, iron condor 8/16%) on the delayed CBOE chain at the expiry nearest the horizon (prefers one that ends before the next report), and scores each on every past episode's forward return to that expiry (episodes spaced > h like the house test; natural fills; expiry payoff on today's price) - wins, avg / median return on risk, house time weights, since Oct 30 2023, display t-test. qsAttach re-runs qcRun with the expiry's session count as a horizon. FITS = directional row whose direction matches a house-test pass (odds or payoff) at that horizon and the signal is on today; volatility rows are research only (no house test for size of move); fails = 'No trade'. Best fit = the fitting row with the highest time-weighted avg. Also reads whether options already price the move (share of episodes past the ATM straddle). NO size, no send: the brief sizes. Stocks / ETFs only. Reader same day: 'rallies at least 8% in one day' / 'in a single day' + more verbs; 'over the next 30 days' = calendar days -> ~21 sessions featured, 'next N sessions/weeks/months'. Day one: ORCL +8% day -> Dec 11 129/150 call spread fits (21d passes on payoff only, p 0.032); straddle priced about fairly; Dec 18 (holds the Dec 14 report, 26 sessions) fails.
- RULE (Brad 2026-10-15, DELL): 'if it doesnt pass the test, then no trade'. A brief that fails the truth test (edge < 5 pts or p >= 0.10)
  shows Kelly/Brier/Blend 0, a single 'No trade - fails the house test' line, and the send-to-desk button disabled. Same rule for chat requests.

## Peer-RSI Lookbook (Brad 2026-10-17) - nightly, PDF only (Oct 11 page freeze)
- sector_compass.py writes web/data/peer_rsi/<T>.json (daily 10/21/65 peer RSI from 2008, 61 funds) -> Query Machine `peer_rsi` condition + the lookbook.
- run_daily.bat, right after sector_compass.py: compass_lookbook.py -> lookbook_vol.py -> compass_lookbook.py (cards, then fresh straddle quotes, then the PDF
  with the fresh volatility page) -> reports/Compass_Lookbook_<date>.pdf + backtest/compass_lookbook.json + backtest/lookbook_vol.json.
- GROUP TEST FIRST: pre-registered TEF fade thesis vs proxy (SPY sectors / RSP sub-sectors), causal pcts, one obs per calendar week, BH across cells,
  a family counts only if its edge averages >= +3 pts across the 5 horizons. Day one: stretched = no edge; washed out = modest bounce since 2021; 0 BH survivors.
  Verdicts TRADE / SHADOW / WATCH. Never pick a fund's best single test (my first draft did: ~40 tests per fund -> 10 noise 'trades').
- Auto Zone book `peerrsi` (zone_engine) trades the SHADOW/TRADE cards as ratio pairs, FIXED 5%/leg evidence sizing (Blend is 0 at these medians),
  live prints only, no new entries when the lookbook is older than the last session.

## RESEARCH REFEREE (Brad 2026-10-19 "lets go" - step 1 of the agentic plan: a referee before more researchers)
- `research_referee.py` + ledger/research.db (git -f). EVERY new hypothesis (Brad, chat, later a research agent) is a JSON spec in referee/hypotheses/,
  `register`ed (SHA-256, immutable) BEFORE any result. ONE harness (`run`): causal conditions (Query Machine meanings: move, ret_rank, ma_dist, new_high/low,
  gap, close_open, ytd_giveback, weekday, month, lag), episode starts (10-session gap), thesis-direction return minus the instrument's CAUSAL median,
  one obs per calendar week, IS < 2015 / OOS >= 2015, random-date placebo. Decision = ONE number: OOS week-hit at the pre-registered primary horizon.
- GLOBAL BUDGET: LORD++ online FDR at 0.10 across every FRESH test ever run (thresholds start ~0.006 and shrink until discoveries replenish them).
  PROMOTE = p <= LORD threshold + OOS edge >= +5 + IS edge > 0 + placebo >= 3 pts lower -> SHADOW feed only (web/data/referee_live.json), never the desk.
  `seen: true` ideas (already looked at) spend no budget and can only be SEEN-PASS / SEEN-FAIL - they must earn on data after registration.
- Universes: funds15, sectors, etfs75, stocks250 (today's largest = SURVIVORSHIP-BIASED, flagged). Nightly: run -> board (backtest/referee_board.json) -> live.
- Day one (2026-10-20): 4 fresh -> 4 REJECT (sector 21d washout 75% IS -> 54% OOS = overfit caught; large-cap intraday collapse p 0.037 but placebo
  equal = drift); seen fund-protocol re-run 65.3% OOS (the study said 64.8%) = harness parity.

## QUERY MACHINE EARNINGS HEDGE MODE (Brad 2026-10-20: hedging 3,000 client shares of SPCX into its report)
- A hedge question (hedge / collar / covered call / overwrite / sell ... calls + a share count or 'earnings') in /api/ask is routed to `qhHedge`
  (web/_worker.js) before the condition reader; `{hedge:{ticker, shares, expiry}}` re-prices from the panel. Chain = CBOE public delayed JSON
  (cdn.cboe.com/api/global/delayed_quotes/options/T.json, ~15 min, NOT licensed). Event = web/data/earnings_calendar.json (`earnings_export.py`,
  nightly after the referee; names = TOP 400 US-listed stocks by market cap + Range-Close 250 + held singles + earnings_watch.txt for client
  holdings). amc -> reaction = next session; a non-trading-day report (Berkshire's Saturdays) -> the next session vs the prior close.
- TOP 400 (Brad 2026-10-21, earnings season): `build_earnings_universe.py` (run_daily, rebuilds when > 6 days old) -> web/data/earnings_universe.json
  from Nasdaq's public screener (all NYSE/Nasdaq/American common stocks + ADRs; ~107 non-US), one company once (share classes -> most traded,
  others as `siblings`), preferreds / warrants / units / notes / ZONES excluded, Yahoo liveness check. Day one: floor ~$36B; all 400 caps
  within 1.6x of Yahoo's. earnings_export runs 6 names at a time with retries (Yahoo's KeyError 'Earnings Date' is a transient rate limit);
  an ambiguous next-report time (Yahoo's mid-session placeholders) takes the company's habit from its past reports; Yahoo's calendar is the
  fallback date. Day one: 400/400 on file, 390 with a next date (the other 10 reported that morning), 381 with 4+ past reactions (thin ones =
  new listings and foreign semiannual reporters). Hedge mode maps BRK-B (Yahoo) <-> BRK.B (CBOE).
- KNOWN GAP (flagged 2026-10-21): web/data/rangeclose_universe.json is from 2026-08-27 - build_rangeclose_universe.py is NOT scheduled anywhere
  and its pool is hand-curated (~360 names); 163 of the top 400 are not in it.
- Structures on LONG stock only: covered calls at 0.75/1/1.5/2x the implied move (ATM straddle at mid), call-spread overwrites (upside back above
  K2), zero-cost / put-spread / wide collars. NO naked short options (short puts only inside put spreads). Mid + natural pricing, expiry P&L by
  scenario (+-0.5/1/2x implied, best/worst past reaction) and a P&L curve. It is analysis for the advisor, not advice; never desk/AQI data (firewall).
- CLIENT BRIEFING (Brad 2026-10-21): hedge panel button 'Client briefing (pop-out)' -> hedgeBriefOpen() writes a self-contained printable document
  (cbRender + CB_CSS in query_machine.py, data embedded) into a new window; if pop-ups are blocked, the same document opens in a full-screen
  iframe panel on the page. Screen-only bar: prepared for / by, structures to include (default = the ones on the chart), scenario / payoff /
  past-reaction toggles, advisor note, Print / save PDF, Download HTML (charts as PNG). Nothing typed is stored. Co-branded from window.__TENANT
  (firm, logo, accent; whitelabel drops 'AlphaQuery'). Plain-English cards per structure, things-to-weigh (assignment, put floors, IV crush,
  delayed mids, tax: straddle / constructive sale), disclosures (hypothetical at expiry, delayed Cboe quotes, OCC ODD). When the first expiry
  after the report is > 10 days past the reaction it says the priced move includes that whole period. Hedge-mode data only (firewall).
  The bar reminds the advisor that firm compliance review applies; the template itself wants a CCO sign-off before wide use.
- Fixed same day: the hedge ticker regex lost its trailing word boundary with the BRK-B change - 'Hedge 3,000 shares of SPCX' read as H (Hyatt) from ~10:30 to 15:23.

## QUERY MACHINE EARNINGS-DAY CONDITION + POOLED PANEL (Brad 2026-10-21, DHR: "finished up over 3% after being down at least 3% on the opening ... on its earnings release day")
- Condition kind `earnings` = the first session to trade on a report (after-close -> next day; Saturday -> Monday). Data web/data/earn_sess/<T>.json
  (earnings_export.py, every report since 2019 - post-COVID focus). Baseline = EVERY earnings session of that name (calendar-slice style), so the test
  asks whether this kind of report day differs from an ordinary one. Known at the open (open entry allowed). Rules reader: 'earnings', 'report day',
  'the day it reported'; gap phrasing 'down at least 3% on the opening (of trading)' / 'up 2% at the open'.
- One name has ~30 reports, so the same question runs POOLED: ticker EARN400 (reader: 'any stock / large caps / top 400 / across the market'; or the
  'Run this across the top 400' button on a single-name earnings result). Panel = web/data/earnings_reactions.json (columnar; per report: gap, close
  vs prior close, close vs open, close in range, fwd +1/5/10/21/42/63 from the reaction close on adjusted closes, and the same minus SPY).
  qePooled: conditions gap / 1-day move / close_open / day_range / weekday / month only. TEST on the SPY-relative return (earnings seasons bunch
  names into the same weeks); raw shown beside; distinct names + weeks + busiest week reported; by-year table; every event listed. Survivorship:
  today's top 400. Day one: 11,154 reports from 390 names (2019-01 .. 2026-10-21).
- Day one answer: gap <= -3% & close >= +3% on the report day = 40 events, 38 names, 36 weeks; beat SPY 62.5% vs 50% at +5/+21/+63 (median vs SPY
  +4.0% at +21, +5.1% at +63) but p 0.10-0.15 = an UNTESTED lean (no trade by the house rule). DHR itself opened -2.97% (Yahoo 1-min first print;
  Yahoo's same-day DAILY bar showed a low above its open) and closed +4.38%, so it misses a strict -3% filter.

## QUERY MACHINE CALENDAR SPREADS (Brad 2026-10-21: "provide spread trading data (calendar spreads) to our Query portal ... CLZ2026-H2027")
- `spread_export.py` (run_daily after ibkr_hist_export; TWS, client id 34) -> web/data/ibkr_spd/<KEY>.json + _index.json. KEY = CLZ26-H27 = Dec26 minus
  Mar27 (BUY near / SELL far). IBKR spread-combo BAG daily bars, whatToShow TRADES (deeper than MIDPOINT; CLZ26-H27 back to 2017), bars after the
  near leg's expiry dropped; HO/RB/NG/SI/HG scaled x100 to cents. Pairs: consecutive first 12 months, +2/+3 over the first 6, Dec-Dec, plus
  spread_watch.txt (expired spreads allowed, e.g. CLZ25-H26). First build 5 Y per spread (~30 min for ~390, 3 concurrent - more just time out at
  IBKR), then 3-month refreshes. Roots: CL HO RB NG ZC ZW KE ZS ZL ZM GC SI HG LE HE.
  Day one (2026-10-21): 380 spreads (energy/grains/GC/LE/HE 22-27 each; SI 19 - 9 SI pairs have no IBKR combo definition; HG 26 but 19 have
  < 60 active sessions - copper spreads beyond the front barely trade). IBKR RequestTimeout 420 s (queued combo requests); expired spreads on file
  are not re-requested; `--roots HG,SI` rebuilds chosen roots. Never run two exports at once (client id 34).
- ACTIVE WINDOW: `active_from` = first date after which the trailing 60-session share of UNCHANGED closes stays <= 30%. A far-dated spread barely
  trades (CLZ26-H27 unchanged on 79-95% of 2019-2021 sessions); the worker drops those sessions and says how many.
- Worker: qmSpreadKey / qmFindSpread (CLZ26-H27, CLZ6-H7, CLZ2026-H2027, CLZ26/CLH27, 'crude Dec26/Mar27') -> qmSpread. POINTS mode everywhere
  (fwd, regimes, paths, ma_dist, ret_rank, move/cluster/period forced to pts; vol = 1-sd daily point change). Closes only: gap / excursion /
  day_range / close_open / open entry refused (IBKR spread OHLC is thin-market prints). Rules reader takes plain sizes and converts cents vs
  dollars by root (CL GC ZM quote $, the rest cents). Page: every number in the spread's unit; brief sizes spreads on a RISK budget (0.75% NAV x
  Blend tier / 6, stop = 10th-pct adverse path, Kelly payoff b = median / stop). Truth test unchanged (fails = no trade).
- Depth caveat: one dated spread = ~1-4 active years. A stitched SEASONAL series (same Dec/Mar every year) needs expired contracts: IBKR keeps them
  ~2 years, deeper needs a vendor (Databento / CME DataMine).
  DECIDED (Brad 2026-10-21): NO deep-history vendor - the spread engine stays RECENCY-focused ("since covid, the entire trading protocol has
  changed ... further back events do not hold water"). Every active window already starts 2021 or later.

## QUERY MACHINE INTRADAY MODE (Brad 2026-10-29: "QQQ is lower by at least -1.3% after 3 hours of trading, show the rest of the session ... and a days forward")
- `intraday_panel.py` (nightly after spread_export; TWS client id 71; incremental) -> web/data/intraday/<T>.json: IBKR 30-min RTH TRADES bars since 2020,
  per session the price at every half-hour checkpoint 10:00..16:00 (close of the bar ending then), prior close, open, running high/low, + adjusted
  closes +1/+2/+5/+10/+21 from the daily store. Panels: QQQ SPY IWM DIA SMH XLK XLF XLE TLT GLD (add tickers on the command line / INTRADAY list).
- Worker: `qiIntent` (routed BEFORE the condition reader) reads "after N hours of trading" / "after the first hour" / "at 12:30" / "by 2:30pm" /
  "at noon" + a move "down/lower/up ... X%" (+ "from the open"); times need a colon or am/pm so "falls by 3%" stays a daily question. `qiRun`:
  checkpoint -> close truth test (house ENG rule) vs every full session, per-checkpoint medians, further low / best bounce after, days forward
  from the close and from the entry (signals spaced > h), the QM_WIN regime windows, spaghetti paths, TODAY's live read off Yahoo 30-min (delayed).
  Page: renderIntraday() in query_machine.py with its own re-run bar ({intraday:{ticker, at, side, pct, ref, start}}).
- Day one: QQQ <= -1.3% at 12:30 -> finishes higher only 38% vs 55% (191 days, p < 0.001; holds in every regime window), median -0.22% into the
  close; days forward = no edge (+1d 58% vs 56% ... +10d 59% vs 62%).
- OFF THE SESSION HIGH / LOW (Brad 2026-11-02, "SMH is lower by at least -1.5% on the session through 3pm est and is also at least -3.5% lower than the
  session high"): spec offhi / offlo = checkpoint price vs the RUNNING session high / low through the checkpoint; reader takes 'X% below / lower than /
  off the session (day's) high', 'X% above the session low', and 'through / until 3pm' as a time. Re-run bar has both fields.
- FIX 2026-11-02: 'further low / best bounce after the checkpoint' (and the intraday brief's stop / target) read the RUNNING hi/lo - the morning's
  extremes leaked in. Panels now carry bh / bl (each half-hour BAR's own high / low; `intraday_panel.py --full` rebuilt them); old panels -> no read.
  QQQ 12:30: best bounce median +1.51% -> +0.41%, 90th pct +2.69% -> +1.32% (the brief's stop was ~2x too wide); further low -0.73% -> -0.69%.
- TODAY'S READ = IBKR (Brad 2026-11-02: "YHOO is too late"): `intraday_live.py` (task AQ_QI_Live weekdays 09:31 -> loops every 2 min to 16:10;
  client 72; log logs/intraday_live.log) pulls each panel ticker's 1-min RTH bars and writes D1 table qi_live (t, d, asof, js) via wrangler --file;
  qiToday reads D1 first, Yahoo 30-min only as a labelled fallback. The account has NO real-time US equity subscription: IBKR bars run ~15 min
  behind (14:54 -> newest 14:39); every row stamps lag_min and the page says it. Brad is adding the subscription (Networks A/B/C) - real time then.

## Protocol registry & scorecard (terminal Protocols tab, Brad 2026-10-06)
- `protocols.py` (built inside aqi_trading.py every pass) -> web/data/protocols.json + web_trading/protocols.html. REGISTRY = every testing protocol
  (kind: discretionary / generator / ranker / macro / lens / event; scripts; desk feed via feeds.feed_of; Auto Zone shadow book). Shows desk record
  (n, win, banked, t-stat of the mean trade), shadow record (return, claimed win vs share in profit), ranker overlap (Jaccard) and a SUGGESTED
  lifecycle status (Research -> Shadow -> Desk-eligible -> Retired). Read-only; Brad decides retirements. Register every NEW protocol here.
- **DESK PAUSE** (Brad 2026-10-06): `bt_rules.PAUSED_FEEDS` = Testing 15, Best Trades, STORM 50 -> no NEW desk trades. Enforced in
  deploy_kelly_tranche (every plan leg, feed via feeds.feed_of), build_day_plan (sections skipped), build_bt_plan (refuses). Open positions keep
  their exits; Auto Zone keeps paper-trading them. Lift a pause by removing the feed from the set.
  **LIFTED 2026-10-18 for Testing 15 + Best Trades** (Brad: "lets lift the pause and put them into production"); PAUSED_FEEDS = {STORM 50} only.
  First legs: day_plan_2026-10-19 (SNOW/ORCL/INTC bear calls, MPC bull put, IDXX stock) - the live records were 29% / 25% win when lifted: watch them.
- Day one: Desk-eligible = Desk Call, Event Studies, Gap Study (t >= 2); Move to shadow = Testing 15 (9% win), Best Trades (t -2.2), STORM 50;
  6 one-off event studies = archive candidates; Ensemble 25 overlaps the Research Board 42%.

## Trade allocation (go-live compliance, 2026-10-02)
- `allocation/` = the Firm's Trade Allocation Policy as code (engine / run / review; README has the open questions for CCO sign-off).
  Futures pro rata by trading level in Schedule A allocation units (micro/mini), .4/.6 rounding bands + drift ledger, rotation, small-partial
  and partial procedures; securities pro rata by NLV whole shares; proprietary accounts LAST in partial fills; same average price for all.
- SHADOW mode until go-live: `python -m allocation.run --shadow --date D` replays the desk's fills against the TEST register
  (allocation/config/accounts.json). Book days in CHRONOLOGICAL order (rotation state). Monthly: `python -m allocation.review --month YYYY-MM`.
- Records (allocation/records/YYYY-MM/*.json + .csv) are compliance books: 5-year retention (s10) - never delete; need an offsite copy.

## NKY-01 staggered build (Brad 2026-10-07)
- OSE Nikkei Dec10 72,000/80,000 call spread, ONE contract per Tokyo session after the first hour (10:00 JST = 21:00 ET), 5 sessions (the briefing
  showed ~5 days of flat-to-lower returns). Fill 1 = 1,962 at 10:00 JST Oct 7 (restated from a 5 @ 2,230 US-hours booking - desk error).
  `nky_add.py` via one-shot tasks AQI_NKY01_Add_20261007/08/12/13 at 21:10 ET (Oct 12 = Japan Sports Day): idempotent per JST session, add-guard,
  10:00-15:00 JST window guard, live two-sided mids only; FX-exact average entry (entry-FX points). Marked by `mark_ose_ibkr.py` (all passes).
  Fill 2 = 1,580 (Oct 8 JST). Fill 3 REVERSED 2026-10-09 (Brad): a ~10h TWS hang booked it at 20:23 JST (evening session) stamped 10:10 JST;
  Oct 9 session missed -> build ends 4 of 5. Since then: IBKR RequestTimeout 30s + the window is re-checked at booking.
- **CLOSED 2026-10-12 (Brad: remove entirely):** 3 sold @ 1,289.14 entry-FX pts (OSE IBKR mid 72000C 1465/1505, 80000C 188/201, USDJPY 158.587)
  = -$5,786; L1 (-25%) never fired (-19%). Build ended 3 of 5; tasks AQI_NKY01_Add_20261012/13 DISABLED.

## Daily Testing time-weighted model + brief (Brad 2026-10-12)
- daily_testing.py study(): every analog weighted by date - 2026-01-01+ = 10, 2025-04-01 (Tariffs) = 8, 2023-04-01 = 6, earlier = 1
  (Brad gave no pre-Apr-2023 weight; 1 = kept, barely). Win / median / p25-p75 AND the base rate are weighted (TW, TW_PRE, wstats);
  structure, size and target/stop all follow. Replaces the theme regime blend on this page (no double-counting). Brief pop-out redesigned:
  KPI tiles, trade plan in PRICES (target / thesis-fails / time-exit date), chart under the plan (default 'Weighted 6/8/10'), z-index above the nav.
- Ideas must pass the house TRUTH TEST on the weighted sample (Brad 2026-10-12): edge >= +5 pts over the name's weighted base AND
  p < 0.10 (one-sided, effective n) - EDGE_MIN / P_MAX. The shrink in effective n is INTENDED (Brad: recency = regime capture). Ranked by edge x median;
  size = quarter-Kelly on p = 50% + edge (not the raw win rate), floor 0.25% / cap 3%.
- weekly_testing.py (Weekly Ideas) uses the SAME model (2026-10-12): weekly analogs weighted 1/6/8/10 by signal week, weighted base,
  truth test (edge >= +5, p < 0.10 on effective n), rank = |median| x edge/10, quarter-Kelly on 50% + edge; regime_blend dropped there.
  dt_ideas_weekly.json now carries edge / neff / pval / uw_favw / uw_favm + top-level `candidates`; chart default 'Weighted 6 / 8 / 10'.

## ZC-01 hold to expiry (Brad 2026-10-12)
- The Oct 9 ticket take-profit is restated as a PARTIAL: 4 of 14 bought back @ 0.81 (+$463); 10 short Nov20 520/540 call spreads ride to expiry.
  `hold_to_expiry: true` = exit_guard 2c option ratchet skips it; brief_exits TP / Nov 9 pre-WASDE / Nov 19 flat are OFF; loss stops 6.50 + Dec close > 529 kept.
- 2026-10-12 08:30 the tripwires.py option-spread 20-30-30-20 TP ladder sold all 10 (it ignored hold_to_expiry) - REVERSED with Brad's approval
  (audit web/data/zc01_tripwire_ladder_reversed_2026-10-12.json); tripwires now skips hold_to_expiry too. Any NEW exit path must honour the flag.

## Gated event-study entries
- **SI-01 CANCELLED 2026-10-07 (Brad): both tasks disabled, state 'cancelled' (the script refuses to act); no reclaim had happened (SIZ26 61.61 vs MA 63.47).**
- `si_reclaim_watch.py` (AQI-ES-2026-SI-01, silver 65d-MA reclaim): tasks AQI_SI01_Close (13:45 weekdays to Oct 13) and AQI_SI01_Morning
  (09:40, confirms borderline reads on the official settle). Judges ONE contract (SIZ26) - Yahoo SI=F rolls contracts silently.
  Enters SLV via deploy_kelly_tranche (stock legs accept `exit_levels_pct` + `horizon_d`). State: web/data/si_reclaim_state.json.
- Futures base rates = `fut_base.py` (nightly after build_rc_history -> web/data/fut_base/<ROOT>=F.json; zone_engine.base_rate prefers it).
  IBKR continuous is zero-volume before ~2025, so: IBKR from its real-volume start + Yahoo depth ONLY where it matches IBKR (corr >= 0.98,
  <= 2% of days >1% apart). 2026-09-28: metals (GC SI HG PL PA) validated -> 2009+; energy/grains/softs/meats SHORT (1-3 yrs, one regime).

## Macro tab (web_trading/macro.html, Brad 2026-09-29)
- `macro_dials.py` (every P&L pass, :00/:15/:30/:45) -> web/data/macro_dials.json -> `macro_view.py`. FX dials = the DOLLAR's stretch vs its 200d
  (sd, right = dollar strong) per fx_dollar_study pair; live US yields/curves (CBOE ^IRX/^FVX/^TNX/^TYX); global curves from the nightly
  research_macro/global_rates_study. Each FX card shows the strength-study ideas and the dollar-exhaustion FADE test (research_macro/fx_exhaustion_study.py,
  nightly) with win vs base + Kelly/Brier Blend. IT-Bund (ETF-implied) is excluded: its level read -2.1bp (unreliable proxy).

## Auto Zone (web_trading/zone.html)
51 independent $1M books: each of 17 models three times - house quarter-Kelly, a Brier twin and a Kelly+Brier Blend twin (A/B/C test of sizing since 2026-09-26; the desk stays on Kelly until the twins prove out over 30+ closed trades); fixed rules, no discretion; `zone_engine.py` (rules in its docstring
+ the ledger's `rules` addendum), `zone_view.py`. Nothing reads across between the zone and the desk book.

## Working conventions
- **Terminal P&L charts are interactive** (`plchart.py`, Brad 2026-10-06): wrap any time-series SVG with `PLC.plc(spec, static_svg)` - hover
  readout, click/C to focus, <-/-> step (Shift x10), Home/End, +/- zoom, [ ] pan, 0 reset, drag, Ctrl+wheel. Engine CSS/JS load in `chrome()`.
- `.ps1` files must be **ASCII-only** (PowerShell 5.1 silently fails to parse otherwise).
- Git Bash: `TZ=America/New_York date` lies — use plain `date` (machine is ET). Use `PYTHONIOENCODING=ascii:replace`.
- Python: `C:\Python314\python.exe`. Complex patches → a scratch .py, not heredoc sed.
- **git**: this folder is a repo (local only). Commit after each change set; secrets (.dev.vars, .aqr_d1, clients.local.json)
  are ignored — never force-add them. Hand `.bak` copies are no longer needed.
- Memory notes live in `~/.claude/projects/C--Users-bsul/memory/` (MEMORY.md index).
