# AQ IBKR bars (Brad 2026-10-27: "yes, convert to IBKR tonight after the close").
# Task AQ_IBKR_Bars, 16:35 Mon-Fri. 1) build the IBKR daily-bar store, 2) check it against Yahoo symbol by symbol,
# 3) build the primary feeds twice (Yahoo, then IBKR) into cache\compare\<date>\, 4) ibkr_compare.py decides KEEP IBKR (flag file
# IBKR_PRIMARY stays -> the 18:30 nightly runs on IBKR bars) or REVERT (flag removed -> Yahoo as before). Every step under run_step.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "logs\ibkr_bars.log"
$py   = "C:\Python314\python.exe"
Set-Location $repo
$env:PYTHONIOENCODING = "utf-8"
"==================================================================" | Out-File -Append -Encoding utf8 $log
"IBKR bars  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
for ($i = 0; $i -lt 40; $i++) {
    $busy = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -match 'hourly_update\.ps1|pnl15\.ps1' }).Count
    if ($busy -eq 0) { break }
    Start-Sleep -Seconds 30
}
& $py run_step.py 75 ibkr_bars.py *>> $log
"-- ibkr_bars exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& $py run_step.py 20 ibkr_bars.py --check *>> $log
"-- ibkr_bars --check exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
$d = Get-Date -Format 'yyyy-MM-dd'
$cmp = Join-Path $repo "cache\compare\$d"
$feeds = @("dt_ideas.json", "dt_ideas_commodities.json", "cand_rangeclose.json")
$steps = @("daily_testing.py", "daily_testing.py --commodities", "range_close.py")
foreach ($src in @("yahoo", "ibkr")) {
    $flag = Join-Path $repo "IBKR_PRIMARY"
    if ($src -eq "yahoo") { if (Test-Path $flag) { Remove-Item $flag -Force } } else { "IBKR primary (comparison build $d)" | Out-File -Encoding ascii $flag }
    foreach ($s in $steps) {
        $a = $s.Split(" ")
        & $py run_step.py 25 @a *>> $log
        "-- [$src] $s exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
    }
    $dst = Join-Path $cmp $src
    New-Item -ItemType Directory -Force $dst | Out-Null
    foreach ($f in $feeds) { $p = Join-Path $repo "web\data\$f"; if (Test-Path $p) { Copy-Item $p $dst -Force } }
}
& $py run_step.py 10 ibkr_compare.py *>> $log
"-- ibkr_compare exit $LASTEXITCODE  *  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
