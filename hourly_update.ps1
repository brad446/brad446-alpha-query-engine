# AQI research refresh every :00 / :30 08:00-16:00 Mon-Fri (task AQI_HourlyUpdate).
# 2026-11-05 (Brad: "move the updated times to 10 minutes for PNL etc into AQI Trading"): the live P&L chain (live_sync, live_desk, risk_model,
# pm_margin, pnl_history, integrity, macro dials, aqi_trading) and the TERMINAL deploy moved to pnl15.ps1, which now runs every 10 minutes at
# every slot. This pass keeps only the research work below; the terminal picks its outputs up at the next 10-minute pass. The frozen DEMO
# writers are gone from here too (old version: logs\ps1_backup\hourly_update_before_20261105.ps1).
# STEP WATCHDOG (2026-10-09): every step runs through run_step.py with a hard time limit (minutes) - a hung step is killed
# (whole process tree), logged to logs\watchdog.log, and the pass carries on. A hung IBKR call froze the 10:30 pass until 18:14 on 2026-10-08.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "hourly_update.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"HOURLY research  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
foreach ($s in @(@(8, "stretch_book.py"), @(8, "gap_regime.py --live"), @(8, "testing15.py"), @(8, "testing_hub.py"), @(8, "zone_engine.py"),
                 @(8, "intake_run.py"), @(6, "ibkr_hist_export.py"), @(4, "qm_ingest.py"))) {
  $t0 = Get-Date
  $parts = $s[1].Split(" ")
  & C:\Python314\python.exe run_step.py $s[0] @parts *>> $log
  "-- $($s[1]) exit $LASTEXITCODE ($([int]((Get-Date) - $t0).TotalSeconds)s)" | Out-File -Append -Encoding utf8 $log
}
# AQ Advisor idea intake above is research only - firewalled from AQI trading.
# research site: gap_regime --live re-renders web/gap_regime.html (today's live-trigger strip), so it needs a push; wrangler uploads only changed
# files. The advisor D1 login binding is activated for this deploy only (2026-09-27 - without it firm logins fail), under the shared deploy lock
# so the 10-minute terminal deploy can never start while wrangler.toml exists.
$mx = New-Object System.Threading.Mutex($false, "Global\AQI_Pages_Deploy")
$got = $false
try { $got = $mx.WaitOne(300000) } catch [System.Threading.AbandonedMutexException] { $got = $true }
if (-not $got) {
  "-- deploy (research) SKIPPED: the terminal deploy held the lock for 5 minutes  *  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
} else {
  try {
    $adv = Join-Path $repo "wrangler.advisor.toml"; $live = Join-Path $repo "wrangler.toml"
    if (Test-Path $adv) { Move-Item -Force $adv $live }
    & C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web/ --project-name=alphaquery-research --branch=main --commit-dirty=true *>> $log 2>&1
    "-- deploy (research) exit $LASTEXITCODE  *  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
  } finally {
    if (Test-Path $live) { Move-Item -Force $live $adv }
    $mx.ReleaseMutex()
  }
}
