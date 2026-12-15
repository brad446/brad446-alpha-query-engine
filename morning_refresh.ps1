# AQ morning refresh (Brad 2026-10-22: "yes, add the 7am refresh").
# The 18:30 nightly runs before Yahoo has settled the day's daily bar, so the primary feeds it builds carry the PREVIOUS session
# (Oct 22: Daily Testing was dated Oct 20 at 07:00). This re-runs the primary feeds on the settled bar, rebuilds the candidate funnel
# and the Flash Report, and publishes the research site - before the 07:00 Flash push.
# Task AQ_Morning_Refresh, 06:30 Mon-Sat. Waits (up to 20 min) for a still-running nightly; every step under the run_step watchdog.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "logs\morning_refresh.log"
Set-Location $repo
$env:PYTHONIOENCODING = "utf-8"; $env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
"==================================================================" | Out-File -Append -Encoding utf8 $log
"MORNING refresh  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
for ($i = 0; $i -lt 40; $i++) {
    $busy = @(Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" | Where-Object { $_.CommandLine -match 'run_daily\.bat' }).Count
    if ($busy -eq 0) { break }
    if ($i -eq 0) { "-- nightly still running, waiting" | Out-File -Append -Encoding utf8 $log }
    Start-Sleep -Seconds 30
}
# Forward-test scoreboard (Brad 2026-11-29): Saturdays, before the Flash build so the page carries it. Status only.
if ((Get-Date).DayOfWeek -eq 'Saturday') {
    & C:\Python314\python.exe run_step.py 3 forward_scoreboard.py *>> $log
    "-- forward_scoreboard.py exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
}
foreach ($s in @("theme_reversals.py", "range_close.py", "range_close.py --commodities", "daily_testing.py", "daily_testing.py --commodities", "signal_board.py", "candidates.py", "flash.py")) {
    $a = $s.Split(" ")
    & C:\Python314\python.exe run_step.py 12 @a *>> $log
    "-- $s exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
}
# publish the research site (advisor D1 binding active for this deploy only, as in hourly_update.ps1)
$adv = Join-Path $repo "wrangler.advisor.toml"; $live = Join-Path $repo "wrangler.toml"
$bw = Join-Path $repo "web\_wt.mjs"; if (Test-Path $bw) { Remove-Item -Force $bw }
if (Test-Path $adv) { Move-Item -Force $adv $live }
& C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web/ --project-name=alphaquery-research --branch=main --commit-dirty=true *>> $log 2>&1
if (Test-Path $live) { Move-Item -Force $live $adv }
"-- deploy (research) exit $LASTEXITCODE  *  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
# Shadow record of what Daily Testing dropped (Brad 2026-11-09): frozen copies of the old code, after the deploy so they can never delay the 07:00 Flash.
# Their ideas reach the idea ledger only, at the next nightly (idea_feeds.LEDGER_ONLY).
# Unusual Moves screen (Brad 2026-11-13): about 4 min, after the deploy so it cannot delay the 07:00 Flash; the Morning Desk (08:54) reads it.
& C:\Python314\python.exe run_step.py 12 unusual_moves.py *>> $log
"-- unusual_moves.py exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
# Unusual Moves Strategy (Brad 2026-11-13: "yes make it daily"): tests every flag, TEF gate, 20/30/30/20 P/L -> backtest/strategy_dash (uploaded at 07:15 by the Claude task unusual-strategy-daily)
& C:\Python314\python.exe run_step.py 8 unusual_strategy.py *>> $log
"-- unusual_strategy.py exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
# TEF trade sheet (Brad 2026-12-15: "go back to the original ... 20/30/30/20 rules"; "Go with one sheet"): the ONE daily list of trades, each with its 20/30/30/20 ladder -> tef/ (private, git-ignored)
& C:\Python314\python.exe run_step.py 3 tef_sheet.py *>> $log
"-- tef_sheet.py exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
# Weekly Unusual Moves (Brad 2026-11-15: "yes run it, ledger only"): Saturdays only, the completed week -> web/data/weekly_unusual.json -> idea ledger
if ((Get-Date).DayOfWeek -eq 'Saturday') {
    & C:\Python314\python.exe run_step.py 15 weekly_strategy.py *>> $log
    "-- weekly_strategy.py exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
    & C:\Python314\python.exe run_step.py 10 idea_ledger.py *>> $log
    "-- idea_ledger.py (weekly) exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
}
foreach ($s in @("dt_shadow_stretch.py", "dt_shadow_stretch.py --commodities", "dt_shadow_setups.py", "dt_shadow_setups.py --commodities")) {
    $a = $s.Split(" ")
    & C:\Python314\python.exe run_step.py 25 @a *>> $log
    "-- $s exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
}
# WAKE-UP GUARD (Brad 2026-11-29: "yes add the wake-up guard"). The laptop in standby can skip the 18:30 nightly entirely (Nov 27: no build,
# no catch-up despite StartWhenAvailable). If AQ_Daily_Build has not started since the last weekday's 18:00, run the nightly steps that feed the
# daily reports and the idea ledger, then publish the research site again. Runs at the END so it never delays the 07:00 Flash.
$prev = (Get-Date).Date.AddDays(-1)
while ($prev.DayOfWeek -eq 'Saturday' -or $prev.DayOfWeek -eq 'Sunday') { $prev = $prev.AddDays(-1) }
$prev = $prev.AddHours(18)
$lastBuild = (Get-ScheduledTask -TaskName "AQ_Daily_Build" | Get-ScheduledTaskInfo).LastRunTime
if ($lastBuild -lt $prev) {
    "-- WAKE GUARD: nightly missed (AQ_Daily_Build last started $lastBuild, expected after $prev) - catching up" | Out-File -Append -Encoding utf8 $log
    foreach ($s in @("build_rc_history.py", "sector_compass.py", "compass_lookbook.py", "lookbook_vol.py", "compass_lookbook.py", "rs_turn_feed.py", "accel_fade_feed.py", "commodity_accel_feed.py", "idea_ledger.py", "cockpit_export.py", "cockpit.py")) {
        $a = $s.Split(" ")
        & C:\Python314\python.exe run_step.py 25 @a *>> $log
        "-- wake guard: $s exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
    }
    $mtx = New-Object System.Threading.Mutex($false, "Global\AQI_Pages_Deploy")
    if ($mtx.WaitOne(600000)) {
        try {
            $busy = @(Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object { $_.CommandLine -match 'pages deploy' }).Count
            if ($busy -eq 0 -and -not (Test-Path $live) -and (Test-Path $adv)) {
                Move-Item -Force $adv $live
                & C:\Python314\python.exe run_step.py 10 "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web/ --project-name=alphaquery-research --branch=main --commit-dirty=true *>> $log 2>&1
                if (Test-Path $live) { Move-Item -Force $live $adv }
                "-- wake guard: deploy (research) exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
            } else { "-- wake guard: deploy skipped (another deploy running or toml state unexpected)" | Out-File -Append -Encoding utf8 $log }
        } finally { $mtx.ReleaseMutex() }
    } else { "-- wake guard: deploy lock timeout" | Out-File -Append -Encoding utf8 $log }
    "-- WAKE GUARD done $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
}
