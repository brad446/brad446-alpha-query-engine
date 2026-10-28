# AQI Trading - top-of-hour mark-to-market: re-price the book, rebuild, deploy.
# NOTE: detached task -> yfinance marks (stocks  IBKR; options on the Yahoo stopgap
# until IBKR's option endpoint returns). Closed trades are skipped (realized booked).
# STEP WATCHDOG (2026-10-09): every step runs through run_step.py with a hard time limit (minutes) - a hung step is killed
# (whole process tree), logged to logs\watchdog.log, and the pass carries on. A hung IBKR call froze the 10:30 pass until 18:14 on 2026-10-08.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "hourly_update.log"
Set-Location $repo
# 10-minute passes (2026-10-28): a pnl15.ps1 pass started at :20 / :50 may still be writing the ledgers - wait up to 4 minutes for it
for ($i = 0; $i -lt 24; $i++) {
    if (-not (Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object { $_.CommandLine -match "pnl15\.ps1" })) { break }
    Start-Sleep -Seconds 10
}
"==================================================================" | Out-File -Append -Encoding utf8 $log
"HOURLY mark  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
# LIVE desk first (Brad 2026-10-22): IBKR account -> live/ -> live/desk ledger + book, so risk_model / pnl_history below run on fresh live data
& C:\Python314\python.exe run_step.py 8 live_sync.py *>> $log
& C:\Python314\python.exe run_step.py 8 live_desk.py *>> $log
& C:\Python314\python.exe run_step.py 8 remark_options.py *>> $log
"-- remark exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 mark_futures_ibkr.py *>> $log
& C:\Python314\python.exe run_step.py 8 mark_fop_ibkr.py *>> $log
& C:\Python314\python.exe run_step.py 8 mark_ose_ibkr.py *>> $log
& C:\Python314\python.exe run_step.py 8 sa_mark.py *>> $log
"-- mark_futures_ibkr exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 ladder_exec.py *>> $log
"-- ladder_exec exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 exit_guard.py *>> $log
"-- exit_guard exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 time_rung.py *>> $log
"-- time_rung exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 tripwires.py *>> $log
"-- tripwires exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 cl_watch.py *>> $log
"-- cl_watch exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 live_protocol.py *>> $log
& C:\Python314\python.exe run_step.py 8 risk_model.py *>> $log
& C:\Python314\python.exe run_step.py 8 margin_whatif.py *>> $log
"-- margin_whatif exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 pm_margin.py *>> $log
"-- pm_margin exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 pnl_history.py *>> $log
"-- pnl_history exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 stretch_book.py *>> $log
"-- stretch_book exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 gap_regime.py --live *>> $log
"-- gap_regime --live exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 8 testing15.py *>> $log
& C:\Python314\python.exe run_step.py 8 testing_hub.py *>> $log
& C:\Python314\python.exe run_step.py 8 zone_engine.py *>> $log
# AQ Advisor idea intake (research only - firewalled from AQI trading)
& C:\Python314\python.exe run_step.py 8 intake_run.py *>> $log
"-- intake_run exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
"-- zone_engine exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 6 ibkr_hist_export.py *>> $log
"-- ibkr_hist_export exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 4 qm_ingest.py *>> $log
"-- qm_ingest exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
# build_radar_slate.py retired 2026-10-28 (Brad: Radar removed from the terminal; Completed / Pending Orders tabs instead)
& C:\Python314\python.exe run_step.py 8 integrity_check.py *>> $log
& C:\Python314\python.exe run_step.py 8 macro_dials.py *>> $log
# LIVE vehicle (Brad 2026-10-21): read-only sync of the IBKR account -> live/ (positions, fills, NLV); demo writers are frozen by vehicle.py
& C:\Python314\python.exe run_step.py 8 live_sync.py *>> $log
& C:\Python314\python.exe run_step.py 8 live_desk.py *>> $log
& C:\Python314\python.exe run_step.py 8 aqi_trading.py *>> $log
& C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy (trading) exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
# gap_regime --live re-renders web/gap_regime.html (today's live-trigger strip is server-rendered), so the
# research site needs a push too; wrangler only uploads changed files so this is a ~1-file deploy.
# research site: activate the advisor D1 login binding for this deploy only, then put it back (2026-09-27 - without it firm logins fail)
$adv = Join-Path $repo "wrangler.advisor.toml"; $live = Join-Path $repo "wrangler.toml"
if (Test-Path $adv) { Move-Item -Force $adv $live }
& C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web/ --project-name=alphaquery-research --branch=main --commit-dirty=true *>> $log 2>&1
if (Test-Path $live) { Move-Item -Force $live $adv }
"-- deploy (research) exit $LASTEXITCODE  *  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
