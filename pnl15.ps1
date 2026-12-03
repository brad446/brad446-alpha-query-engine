# AQI Trading - THE terminal update, every 10 minutes 06:30-16:30 Mon-Fri (task AQI_PnL15; window extended to 16:30 on 2026-11-10, Brad).
# 2026-11-05 (Brad: "move the updated times to 10 minutes for PNL etc into AQI Trading"): this pass is now the ONLY writer of the live P&L
# chain and the ONLY terminal deploy, at EVERY slot including :00 / :30. Before, it stood aside at :00 / :30 and whenever hourly_update.ps1
# was running (15-35 min), and the terminal only refreshed at the END of the half-hour pass - the real cadence was 20-60 minutes.
# hourly_update.ps1 keeps the research work only; nothing here and there writes the same files.
# Dropped: the frozen DEMO writers (remark_options, mark_*, sa_mark, ladder_exec, exit_guard, time_rung, tripwires, live_protocol) - they print
# why and exit while DEMO_FROZEN exists; if the demo is ever unfrozen, put them back (logs\ps1_backup\pnl15_before_20261105.ps1).
# STEP WATCHDOG: every step runs through run_step.py with a hard time limit; a hung step's process tree is killed and the pass carries on.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "pnl15.log"
Set-Location $repo
$self = Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object { $_.CommandLine -match "pnl15\.ps1" -and $_.ProcessId -ne $PID }
if ($self) { "PNL15 $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') skipped - the previous 10-minute pass is still running" | Out-File -Append -Encoding utf8 $log; exit 0 }
# 2026-12-01 (Brad: "Fix the trigger"): the task now also starts at logon and on wake (the laptop slept through the 06:30 start and Windows skipped
# the whole day's 10-minute runs). Those triggers can fire at any hour, so: weekdays 06:25-16:35 only (night_fut.ps1 covers nights), and never
# twice inside 7 minutes (two repetition grids can land close together).
$now = Get-Date
if ($now.DayOfWeek -eq "Saturday" -or $now.DayOfWeek -eq "Sunday" -or $now.TimeOfDay -lt [TimeSpan]"06:25:00" -or $now.TimeOfDay -gt [TimeSpan]"16:35:00") { exit 0 }
$lastHdr = Get-Content $log -Tail 400 -ErrorAction SilentlyContinue | Where-Object { $_ -match "^PNL15 (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})" } | Select-Object -Last 1
if ($lastHdr -and $lastHdr -match "^PNL15 (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})") {
  $lastT = [datetime]::ParseExact($Matches[1], "yyyy-MM-dd HH:mm:ss", $null)
  if (($now - $lastT).TotalMinutes -lt 7 -and ($now - $lastT).TotalMinutes -ge 0) { exit 0 }
}
"==================================================================" | Out-File -Append -Encoding utf8 $log
"PNL15 $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
foreach ($s in @("live_sync.py", "live_desk.py", "risk_model.py", "pm_margin.py", "pnl_history.py", "risk_nav.py", "integrity_check.py", "macro_dials.py", "aqi_trading.py")) {
  $t0 = Get-Date
  & C:\Python314\python.exe run_step.py 8 $s *>> $log
  "-- $s exit $LASTEXITCODE ($([int]((Get-Date) - $t0).TotalSeconds)s)" | Out-File -Append -Encoding utf8 $log
}
# one deploy at a time across the passes: the research deploy renames wrangler.advisor.toml -> wrangler.toml for its duration, and a terminal
# deploy that starts inside that window would publish with the advisor config (it breaks the terminal access gate)
$mx = New-Object System.Threading.Mutex($false, "Global\AQI_Pages_Deploy")
$got = $false
try { $got = $mx.WaitOne(240000) } catch [System.Threading.AbandonedMutexException] { $got = $true }
if ($got) {
  # 2026-12-01: a research deploy killed mid-swap (hourly_update ran past its 25-min limit at 08:25) left the advisor config as wrangler.toml and
  # every terminal deploy skipped. Holding the lock, with no pages deploy running and no wrangler.advisor.toml, that file is stale: put it back.
  $stale = Join-Path $repo "wrangler.toml"; $advf = Join-Path $repo "wrangler.advisor.toml"
  if ((Test-Path $stale) -and -not (Test-Path $advf)) {
    $busy = @(Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object { $_.CommandLine -match 'pages deploy' }).Count
    if ($busy -eq 0) { Move-Item -Force $stale $advf; "-- restored a stale wrangler.toml -> wrangler.advisor.toml (research deploy killed mid-swap)" | Out-File -Append -Encoding utf8 $log }
  }
}
if (-not $got) {
  "-- deploy SKIPPED: another Pages deploy held the lock for 4 minutes" | Out-File -Append -Encoding utf8 $log
} elseif (Test-Path (Join-Path $repo "wrangler.toml")) {
  "-- deploy SKIPPED: wrangler.toml present (it breaks the terminal access gate)" | Out-File -Append -Encoding utf8 $log
  $mx.ReleaseMutex()
} else {
  try {
    if (Test-Path (Join-Path $repo "web_trading\.netlify")) { Remove-Item -Recurse -Force (Join-Path $repo "web_trading\.netlify") }
    $env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
    $t0 = Get-Date
    & C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
    "-- deploy (trading) exit $LASTEXITCODE ($([int]((Get-Date) - $t0).TotalSeconds)s)" | Out-File -Append -Encoding utf8 $log
    if ($LASTEXITCODE -ne 0) {   # 2026-11-13: one retry after 20 s (a Cloudflare "Unknown internal error" left the 10:20 build unpublished)
      Start-Sleep -Seconds 20; $t0 = Get-Date
      & C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
      "-- deploy (trading) RETRY exit $LASTEXITCODE ($([int]((Get-Date) - $t0).TotalSeconds)s)" | Out-File -Append -Encoding utf8 $log
    }
  } finally { $mx.ReleaseMutex() }
}
"-- PNL15 DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
