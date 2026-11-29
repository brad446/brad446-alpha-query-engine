@echo off
cd /d "C:\Users\bsul\Documents\weighted_ad"

:: ============================================================================
:: Alpha Query -- full daily build & deploy (Task Scheduler: Mon-Fri, evening ET)
:: Deploys to Cloudflare Pages (project alphaquery-research) via wrangler.
::
:: ROOT-CAUSE FIX (July 2026): the old batch ran "%WRANGLER% pages deploy" for
:: deploy #1 directly. wrangler.cmd is itself a .cmd, and calling one .cmd from
:: another WITHOUT "call" hands control over and never returns -- so run_daily.bat
:: terminated the instant the (successful) deploy #1 finished, and Step 4 (the
:: study rebuilds) never ran. The studies silently froze for a week.
:: Fixes here: (1) the deploy runs via PowerShell Start-Process, which spawns
:: wrangler as a child, WAITS for it, and returns control (also giving us a 10-min
:: timeout guard); (2) BUILD-FIRST, DEPLOY-LAST -- every page is built before the
:: single deploy, so the deploy can never block a rebuild again; (3) CI/notifier
:: env vars keep wrangler strictly non-interactive under Task Scheduler.
:: ============================================================================
set CI=true
set WRANGLER_SEND_METRICS=false
set NO_UPDATE_NOTIFIER=1
:: STEP WATCHDOG (2026-10-09): every %PY% step runs through run_step.py - killed after 60 min, logged to logs\watchdog.log
set PY=C:\Python314\python.exe run_step.py 60
set LOG=logs\daily_run.log
set WRANGLER=C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd
set CF_PROJECT=alphaquery-research
set WEBDIR=C:\Users\bsul\Documents\weighted_ad\web
set WROUT=C:\Users\bsul\Documents\weighted_ad\logs\wrangler_out.txt
set WRERR=C:\Users\bsul\Documents\weighted_ad\logs\wrangler_err.txt

:: -- Step 1: Research analytics pages + landing ------------------------------
:: (macro / squeeze / hedge / space / news, then the research-home landing that
::  writes both research.html and the root index.html)
echo [%date% %time%] Building research analytics pages + landing >> %LOG%
:: AQ Advisor idea intake (research only - firewalled from AQI trading)
%PY% intake_run.py >> %LOG% 2>&1
%PY% build_research_pages.py >> %LOG% 2>&1
%PY% research_home.py >> %LOG% 2>&1
%PY% studies.py >> %LOG% 2>&1
%PY% thesis.py >> %LOG% 2>&1
%PY% sector_compass.py >> %LOG% 2>&1
:: Peer-RSI Lookbook (Brad 2026-10-17): cards -> straddle/vol page -> PDF with the fresh vol page; feeds the Auto Zone 'peerrsi' book
%PY% compass_lookbook.py >> %LOG% 2>&1
%PY% lookbook_vol.py >> %LOG% 2>&1
%PY% compass_lookbook.py >> %LOG% 2>&1
:: forward test of the Compass stretch roll-over (rs_turn_feed.py, Brad 2026-11-28; ledger only)
%PY% rs_turn_feed.py >> %LOG% 2>&1
:: forward test: fade accelerating breakouts (accel_fade_feed.py, Brad 2026-11-29; ledger only)
%PY% accel_fade_feed.py >> %LOG% 2>&1
:: forward test: commodity ETF acceleration both ways (commodity_accel_feed.py, Brad 2026-11-29; ledger only)
%PY% commodity_accel_feed.py >> %LOG% 2>&1
:: weekly_extremes.py + fourday_lookbook.py RETIRED 2026-11-13 (Brad: 'retire what you think we should') - unusual_moves.py's 5-day and 4-day lenses cover them (morning_refresh)
%PY% bounce_watch.py --arm >> %LOG% 2>&1
%PY% research_referee.py run >> %LOG% 2>&1
%PY% research_referee.py board >> %LOG% 2>&1
%PY% research_referee.py live >> %LOG% 2>&1
:: Earnings calendar (Brad 2026-10-20): next report + past reactions -> web/data/earnings_calendar.json for the Query Machine hedge mode
:: top 400 US-listed stocks by market cap (Brad 2026-10-21) - rebuilds only when older than 6 days
%PY% build_earnings_universe.py >> %LOG% 2>&1
%PY% earnings_export.py >> %LOG% 2>&1
%PY% factor_weekly.py >> %LOG% 2>&1
%PY% hyperscaler_credit.py >> %LOG% 2>&1
%PY% analog_regime.py >> %LOG% 2>&1
%PY% advisor.py >> %LOG% 2>&1

:: -- Step 3: Research studies + scanners + portfolio (each fetches its own) ---
:: (one failing does not block the rest; scanners emit candidate JSON that the
::  STORM Book consumes, so they must run before storm_book.py)
:: ARCHIVED 2026-10-11 (Brad: full prune): meta_qqq lly_echo psce_ijr spmo_spyv mdy_spy rareearth spy_rsp dollar_regime rl left this loop
for %%S in (pairs ma_stretch) do (
  echo [%date% %time%] Building %%S_study.py >> %LOG%
  %PY% %%S_study.py >> %LOG% 2>&1
)
:: fade vs momentum by regime window (Brad 2026-10-04) - reads web/data/pair_universe.json written by pairs_study above
%PY% ratio_regime.py >> %LOG% 2>&1
echo [%date% %time%] Building scanners + portfolio >> %LOG%
%PY% trigger_portal.py >> %LOG% 2>&1
%PY% large_movers.py >> %LOG% 2>&1
%PY% theme_reversals.py >> %LOG% 2>&1
%PY% range_close.py >> %LOG% 2>&1
%PY% range_close.py --commodities >> %LOG% 2>&1
%PY% build_rc_history.py >> %LOG% 2>&1
:: Query Machine: IBKR full-session futures bars (Brad 2026-10-14)
%PY% ibkr_hist_export.py >> %LOG% 2>&1
:: Query Machine calendar spreads (Brad 2026-10-21): IBKR spread-combo history -> web/data/ibkr_spd/ (3-month refresh per spread; list in spread_watch.txt)
%PY% spread_export.py >> %LOG% 2>&1
:: Query Machine INTRADAY panels (Brad 2026-10-29): IBKR 30-min bars -> web/data/intraday/<T>.json, incremental (client id 71)
%PY% intraday_panel.py >> %LOG% 2>&1
%PY% fut_base.py >> %LOG% 2>&1
:: stretch model - universe-wide MA-stretch reverts with measured odds (Auto Zone book, 2026-09-25)
%PY% stretch_model.py >> %LOG% 2>&1
:: MA Stretch Lab - total odds after an MA stretch, group-tested + OOS-confirmed; feeds the Auto Zone 'stretchlab' shadow book (2026-10-06)
%PY% ma_stretch_lab.py >> %LOG% 2>&1
%PY% daily_testing.py >> %LOG% 2>&1
%PY% daily_testing.py --commodities >> %LOG% 2>&1
%PY% weekly_testing.py >> %LOG% 2>&1
%PY% weekly_spreads.py >> %LOG% 2>&1
%PY% smh_ew.py >> %LOG% 2>&1
:: ai_degross.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
%PY% high_low_breaks.py >> %LOG% 2>&1
%PY% touch_go.py >> %LOG% 2>&1
%PY% outside_reversal.py >> %LOG% 2>&1
:: outside_reversal_day.py ARCHIVED 2026-10-11 (Brad: full prune)
:: reversal_trend.py ARCHIVED 2026-10-11 (Brad: full prune)
%PY% dip_buy.py >> %LOG% 2>&1
:: squeeze_shorts.py ARCHIVED 2026-10-11 (Brad: full prune)
:: soybean_storm.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
:: iwd_island.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
:: pltr_washout.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
:: rvx_duration.py ARCHIVED 2026-10-11 (Brad: full prune)
:: macro_divergence.py ARCHIVED 2026-10-11 (Brad: full prune)
%PY% storm_book.py >> %LOG% 2>&1
:: storm50.py RETIRED 2026-10-10 (Brad)
:: ensemble.py RETIRED 2026-10-10 (Brad)
:: gap-open regime study — forward intraday paths after significant gaps, by group/regime
%PY% gap_regime.py >> %LOG% 2>&1
:: reversal band — bearish reversal-at-highs forward returns, regime-tested by group
%PY% reversal_band.py >> %LOG% 2>&1
:: copper_event.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
%PY% the_board.py >> %LOG% 2>&1
:: fire the 20-30-30-20 auto-ladder off session high/low prints (after marks, before the export)
%PY% ladder_exec.py >> %LOG% 2>&1
:: tripwire guardrails (spot-level stops: RUT floor close<295.4, MA band, pairs)
%PY% tripwires.py >> %LOG% 2>&1
:: mark futures positions off IBKR (=F; remark_options skips them) before the book export
%PY% mark_futures_ibkr.py >> %LOG% 2>&1
:: LIVE desk (Brad 2026-10-22): IBKR account -> live/desk ledger + book before the P&L / risk chain
%PY% live_sync.py >> %LOG% 2>&1
%PY% live_desk.py >> %LOG% 2>&1
%PY% live_protocol.py >> %LOG% 2>&1
%PY% risk_model.py >> %LOG% 2>&1
%PY% pnl_history.py >> %LOG% 2>&1
%PY% risk_report.py >> %LOG% 2>&1

:: -- Testing Hub: reads every bucket's JSON export, so it runs after all of them ---
%PY% rates_universe.py >> %LOG% 2>&1
%PY% semi_top5.py >> %LOG% 2>&1
:: analog map (Brad 2026-11-21): cross-asset 'when has the market looked like this before' + episode library -> Regime Protocol page (display only)
%PY% market_analog.py >> %LOG% 2>&1
%PY% regime_protocol.py >> %LOG% 2>&1
rem macro studies (Brad 2026-09-28): global rates curve/vigilante/spread ideas + FX dollar ideas -> research_macro/*_ideas.json (build_day_plan reads the rates file)
%PY% research_macro\global_rates_study.py >> %LOG% 2>&1
%PY% research_macro\fx_dollar_study.py >> %LOG% 2>&1
%PY% research_macro\fx_exhaustion_study.py >> %LOG% 2>&1
%PY% testing15.py >> %LOG% 2>&1
%PY% trade_types.py >> %LOG% 2>&1
%PY% testing_hub.py >> %LOG% 2>&1
:: confluence snapshot for the Research Confluence dashboard + its history (confluence_export.py, 2026-10-10)
:: confluence_export.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
:: candidate funnel: earnings/macro calendar, then the daily + weekly candidate sets (candidates/latest*.json; 2026-10-10)
%PY% event_calendar.py >> %LOG% 2>&1
%PY% candidates.py >> %LOG% 2>&1
%PY% candidates.py --weekly >> %LOG% 2>&1
:: candidates page (master-only, data embedded) + idea ledger AFTER the funnel so it also logs the brief's own picks (2026-10-10)
:: candidates_dash.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
:: idea ledger: log every feed's ideas + score matured outcomes (idea_ledger.py, 2026-10-10)
%PY% idea_ledger.py >> %LOG% 2>&1
:: decision ledger + per-node scorecard (Brad 2026-10-14, docs/decision_records_spec.md) - before flash.py, which shows it
%PY% decisions.py >> %LOG% 2>&1
%PY% scorecard.py >> %LOG% 2>&1
REM Risk Briefing (Brad 2026-10-17): PM replay + sizing/Grant analytics, read by aqi_trading.py's Risk Briefing tab
%PY% fut_margin_probe.py >> %LOG% 2>&1
%PY% pm_backtest.py >> %LOG% 2>&1
%PY% risk_brief.py >> %LOG% 2>&1
%PY% risk_report_pdf.py >> %LOG% 2>&1
:: research cockpit: ledger export + page (cockpit_export.py, cockpit.py; 2026-10-11)
%PY% cockpit_export.py >> %LOG% 2>&1
%PY% cockpit.py >> %LOG% 2>&1
:: FLASH REPORT - the front door for trade ideas (flash.py; replaces candidates_page.py, 2026-10-11)
%PY% flash.py >> %LOG% 2>&1

:: -- Step 4: Patch nav across every page (source of truth, runs last) ---------
%PY% patch_nav.py >> %LOG% 2>&1
echo [%date% %time%] All builds complete >> %LOG%

:: -- Step 5: Deploy the fully-built site to Cloudflare (timeout-guarded) ------
:: Strip the Netlify CLI cache if present (exceeds Pages' 20k-file limit).
if exist web\.netlify rmdir /s /q web\.netlify
echo [%date% %time%] Cloudflare deploy >> %LOG%
:: research site: activate the advisor D1 login binding for this deploy only (2026-09-27 - without it firm logins fail)
if exist wrangler.advisor.toml ren wrangler.advisor.toml wrangler.toml
powershell -NoProfile -Command "$p=Start-Process -FilePath '%WRANGLER%' -ArgumentList 'pages','deploy','%WEBDIR%','--project-name=%CF_PROJECT%','--branch=main','--commit-dirty=true' -NoNewWindow -PassThru -RedirectStandardOutput '%WROUT%' -RedirectStandardError '%WRERR%'; if(-not $p.WaitForExit(600000)){ $p.Kill($true); Add-Content '%LOG%' '[deploy] TIMED OUT after 10 min - killed' } else { Add-Content '%LOG%' ('[deploy] exit ' + $p.ExitCode) }"
if exist wrangler.toml ren wrangler.toml wrangler.advisor.toml
type "%WROUT%" >> %LOG% 2>nul
type "%WRERR%" >> %LOG% 2>nul
echo [%date% %time%] Deploy step done >> %LOG%
:: -- Step 6: Terminal Radar - rebuild the slate off TONIGHT'S ideas (it was only rebuilt by the intraday chain, so the
::    Radar sat on the 16:00 slate until 08:00 next morning) and push the terminal.
%PY% exit_suggest.py >> %LOG% 2>&1
rem build_radar_slate.py retired 2026-10-28 (Brad: Radar removed from the terminal; Completed / Pending Orders tabs instead)
:: LIVE vehicle (Brad 2026-10-21): read-only IBKR account sync -> live/ before the terminal build
%PY% live_sync.py >> %LOG% 2>&1
%PY% live_desk.py >> %LOG% 2>&1
%PY% aqi_trading.py >> %LOG% 2>&1
if exist web_trading\.netlify rmdir /s /q web_trading\.netlify
powershell -NoProfile -Command "$p=Start-Process -FilePath '%WRANGLER%' -ArgumentList 'pages','deploy','web_trading','--project-name=aqi-trading','--branch=main','--commit-dirty=true' -NoNewWindow -PassThru -RedirectStandardOutput '%WROUT%' -RedirectStandardError '%WRERR%'; if(-not $p.WaitForExit(600000)){ $p.Kill($true); Add-Content '%LOG%' '[deploy terminal] TIMED OUT - killed' } else { Add-Content '%LOG%' ('[deploy terminal] exit ' + $p.ExitCode) }"
:: Analog Map client site (Brad 2026-11-23: 'just want an address I can forward to people') - web_analog built by market_analog.py; wrangler.toml must not exist here
powershell -NoProfile -Command "$p=Start-Process -FilePath '%WRANGLER%' -ArgumentList 'pages','deploy','web_analog','--project-name=aq-analog-map','--branch=main','--commit-dirty=true' -NoNewWindow -PassThru -RedirectStandardOutput '%WROUT%' -RedirectStandardError '%WRERR%'; if(-not $p.WaitForExit(600000)){ $p.Kill($true); Add-Content '%LOG%' '[deploy analog map] TIMED OUT - killed' } else { Add-Content '%LOG%' ('[deploy analog map] exit ' + $p.ExitCode) }"
echo [%date% %time%] All done >> %LOG%
