# AQI Trading - top-of-hour mark-to-market: re-price the book, rebuild, deploy.
# NOTE: detached task -> yfinance marks (stocks  IBKR; options on the Yahoo stopgap
# until IBKR's option endpoint returns). Closed trades are skipped (realized booked).
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "hourly_update.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"HOURLY mark  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe remark_options.py *>> $log
"-- remark exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe mark_futures_ibkr.py *>> $log
& C:\Python314\python.exe mark_fop_ibkr.py *>> $log
& C:\Python314\python.exe mark_ose_ibkr.py *>> $log
& C:\Python314\python.exe sa_mark.py *>> $log
"-- mark_futures_ibkr exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe ladder_exec.py *>> $log
"-- ladder_exec exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe exit_guard.py *>> $log
"-- exit_guard exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe time_rung.py *>> $log
"-- time_rung exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe tripwires.py *>> $log
"-- tripwires exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe cl_watch.py *>> $log
"-- cl_watch exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe risk_model.py *>> $log
& C:\Python314\python.exe margin_whatif.py *>> $log
"-- margin_whatif exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe pm_margin.py *>> $log
"-- pm_margin exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe pnl_history.py *>> $log
"-- pnl_history exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe stretch_book.py *>> $log
"-- stretch_book exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe gap_regime.py --live *>> $log
"-- gap_regime --live exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe testing15.py *>> $log
& C:\Python314\python.exe testing_hub.py *>> $log
& C:\Python314\python.exe zone_engine.py *>> $log
# AQ Advisor idea intake (research only - firewalled from AQI trading)
& C:\Python314\python.exe intake_run.py *>> $log
"-- intake_run exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
"-- zone_engine exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe build_radar_slate.py *>> $log
& C:\Python314\python.exe integrity_check.py *>> $log
& C:\Python314\python.exe macro_dials.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy (trading) exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
# gap_regime --live re-renders web/gap_regime.html (today's live-trigger strip is server-rendered), so the
# research site needs a push too; wrangler only uploads changed files so this is a ~1-file deploy.
# research site: activate the advisor D1 login binding for this deploy only, then put it back (2026-09-27 - without it firm logins fail)
$adv = Join-Path $repo "wrangler.advisor.toml"; $live = Join-Path $repo "wrangler.toml"
if (Test-Path $adv) { Move-Item -Force $adv $live }
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web/ --project-name=alphaquery-research --branch=main --commit-dirty=true *>> $log 2>&1
if (Test-Path $live) { Move-Item -Force $live $adv }
"-- deploy (research) exit $LASTEXITCODE  *  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
