# TEF CLOSE sheet (Brad 2026-12-15: "I would like to have it run so I can execute trades at the close of trading ... sends the update at 3:31 est each day").
# Task AQI_TEF_Close, 15:15 Mon-Fri (machine clock = ET). Re-runs the Unusual Moves screen + strategy on today's FORMING bar (--live: backtest/live,
# backtest/strategy_dash_live; never the morning files or the ledger), then tef_sheet.py --close re-prices the Flash ideas on the latest 1-minute
# price and writes tef/<date>_close.* + tef/email.json. The Claude desktop task tef-close-email (15:31) sends it (docs/tef_close_email_task.md).
# Research only: nothing is transmitted. Every step under the run_step watchdog.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "logs\tef_close.log"
Set-Location $repo
$env:PYTHONIOENCODING = "utf-8"
"==================================================================" | Out-File -Append -Encoding utf8 $log
"TEF CLOSE  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
$dow = (Get-Date).DayOfWeek
if ($dow -eq 'Saturday' -or $dow -eq 'Sunday') { "-- weekend, nothing to do" | Out-File -Append -Encoding utf8 $log; exit 0 }
& C:\Python314\python.exe run_step.py 7 unusual_moves.py --live *>> $log
"-- unusual_moves.py --live exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 5 unusual_strategy.py --live *>> $log
"-- unusual_strategy.py --live exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe run_step.py 3 tef_sheet.py --close *>> $log
"-- tef_sheet.py --close exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
