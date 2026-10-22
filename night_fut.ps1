# AQI night pass for FUTURES + FUTURES OPTIONS (Brad 2026-10-04: "both please" - overnight checks + option ratchet).
# Runs every 30 min 18:30-07:30 ET while Globex trades (Sun 18:00 -> Fri 17:00, daily halt 17:00-18:00). Re-marks futures and
# futures options on IBKR (with the 1-min tape replay), runs their exit rules (ladder_exec, exit_guard: futures margin ladder +
# breakeven stop, brief exits, option ratchet), rebuilds the book and the terminal. Stocks are NOT re-marked (after-hours prints are
# stale) so nothing equity can fire. Stands aside while hourly_update / pnl15 / the nightly build (run_daily) is running - they
# write the same ledgers. ASCII-only.
# STEP WATCHDOG (2026-10-09): every step runs through run_step.py with a hard time limit (minutes) - a hung step is killed
# (whole process tree), logged to logs\watchdog.log, and the pass carries on. A hung IBKR call froze the 10:30 pass until 18:14 on 2026-10-08.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "logs\night_fut.log"
Set-Location $repo
$env:PYTHONIOENCODING = "ascii:replace"
$now = Get-Date; $dow = [int]$now.DayOfWeek; $hm = $now.ToString("HH:mm")
function Note($s) { ("NIGHT " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + " " + $s) | Out-File -Append -Encoding utf8 $log }
# Globex hours (ET): closed Fri 17:00 -> Sun 18:00 and 17:00-18:00 daily; 08:00-16:59 weekdays belong to the day passes
if ($dow -eq 6) { Note "skipped - Saturday"; exit 0 }
if ($dow -eq 0 -and $hm -lt "18:00") { Note "skipped - Globex closed (Sunday before 18:00)"; exit 0 }
if ($dow -eq 5 -and $hm -ge "08:00") { Note "skipped - Friday day/weekend"; exit 0 }
if ($hm -ge "17:00" -and $hm -lt "18:00") { Note "skipped - daily Globex halt"; exit 0 }
if ($dow -ge 1 -and $dow -le 5 -and $hm -ge "08:00" -and $hm -lt "17:00") { Note "skipped - day passes cover this"; exit 0 }
$busy = @(Get-CimInstance Win32_Process | Where-Object { ($_.Name -eq "powershell.exe" -and $_.CommandLine -match 'hourly_update[.]ps1|pnl15[.]ps1') -or ($_.Name -eq "cmd.exe" -and $_.CommandLine -match 'run_daily') } | Where-Object { $_.CommandLine -notmatch 'Get-CimInstance' -and $_.ProcessId -ne $PID }).Count
if ($busy -gt 0) { Note "skipped - a day pass or the nightly build is running"; exit 0 }
$tws = Test-NetConnection -ComputerName 127.0.0.1 -Port 7496 -WarningAction SilentlyContinue -InformationLevel Quiet
if (-not $tws) { Note "skipped - TWS API port 7496 closed (TWS not running / logged off)"; exit 0 }
Note "start"
foreach ($s in @("live_sync.py", "live_desk.py", "mark_futures_ibkr.py", "mark_fop_ibkr.py", "mark_ose_ibkr.py", "ladder_exec.py", "exit_guard.py", "live_protocol.py", "pnl_history.py", "live_sync.py", "live_desk.py", "aqi_trading.py")) {
  & C:\Python314\python.exe run_step.py 8 $s *>> $log
  ("-- " + $s + " exit " + $LASTEXITCODE) | Out-File -Append -Encoding utf8 $log
}
if (Test-Path (Join-Path $repo "wrangler.toml")) { Note "deploy SKIPPED - wrangler.toml present" }
else {
  if (Test-Path (Join-Path $repo "web_trading\.netlify")) { Remove-Item -Recurse -Force (Join-Path $repo "web_trading\.netlify") }
  $env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
  & C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
  ("-- deploy (trading) exit " + $LASTEXITCODE) | Out-File -Append -Encoding utf8 $log
}
Note "done"
