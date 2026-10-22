# AQI Trading - 15-minute P&L pass (Brad 2026-09-29): runs at :15 and :45 between the :00/:30 hourly_update passes.
# Marks -> exits -> book -> P&L -> terminal. No studies, no Auto Zone, no research deploy (the half-hour pass does those).
# Skips itself if a half-hour pass (hourly_update.ps1) is still running, so two writers never touch the ledgers at once.
# STEP WATCHDOG (2026-10-09): every step runs through run_step.py with a hard time limit (minutes) - a hung step is killed
# (whole process tree), logged to logs\watchdog.log, and the pass carries on. A hung IBKR call froze the 10:30 pass until 18:14 on 2026-10-08.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "pnl15.log"
Set-Location $repo
$env:PYTHONIOENCODING = "ascii:replace"
$busy = Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object { $_.CommandLine -match "hourly_update\.ps1" }
if ($busy) { "PNL15 $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') skipped - hourly_update.ps1 still running" | Out-File -Append -Encoding utf8 $log; exit 0 }
"==================================================================" | Out-File -Append -Encoding utf8 $log
"PNL15 $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
foreach ($s in @("live_sync.py", "live_desk.py", "remark_options.py", "mark_futures_ibkr.py", "mark_fop_ibkr.py", "mark_ose_ibkr.py", "sa_mark.py", "ladder_exec.py", "exit_guard.py", "time_rung.py", "tripwires.py",
                 "live_protocol.py", "risk_model.py", "pm_margin.py", "pnl_history.py", "integrity_check.py", "macro_dials.py", "live_sync.py", "live_desk.py", "aqi_trading.py")) {
  & C:\Python314\python.exe run_step.py 8 $s *>> $log
  "-- $s exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
}
if (Test-Path (Join-Path $repo "wrangler.toml")) {
  "-- deploy SKIPPED: wrangler.toml present (it breaks the terminal access gate)" | Out-File -Append -Encoding utf8 $log
} else {
  if (Test-Path (Join-Path $repo "web_trading\.netlify")) { Remove-Item -Recurse -Force (Join-Path $repo "web_trading\.netlify") }
  $env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
  & C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
  "-- deploy (trading) exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
}
"-- PNL15 DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
