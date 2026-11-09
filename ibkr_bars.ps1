# AQ IBKR bars (Brad 2026-10-27: "yes, convert to IBKR tonight after the close").
# Task AQ_IBKR_Bars, 16:35 Mon-Fri. 1) build the IBKR daily-bar store, 2) check it against Yahoo symbol by symbol,
# 3) build the primary feeds twice (Yahoo, then IBKR) into cache\compare\<date>\, 4) ibkr_compare.py decides KEEP IBKR (flag file
# IBKR_PRIMARY written -> the 18:30 nightly runs on IBKR bars) or REVERT (flag removed -> Yahoo as before). Every step under run_step.
# 2026-10-28 (after the Oct 27 run died mid-way with the flag left ON for the whole nightly):
#  - the comparison builds pick their source with the env var AQ_IBKR_PRIMARY (this process tree only) - the shared flag file is
#    written ONLY by ibkr_compare.py at the end, so a pass that dies can no longer switch the nightly's source;
#  - hard deadline 18:15: no step starts after it, and every step's time limit is cut so it ends by 18:20; ibkr_compare always runs last
#    and puts the winning source's feeds back in web\data. 2026-11-08: a pass that runs out of time keeps the last verified verdict (HOLD);
#    only coverage or the symbol check failing on the day reverts to Yahoo.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "logs\ibkr_bars.log"
$py   = "C:\Python314\python.exe"
Set-Location $repo
$env:PYTHONIOENCODING = "utf-8"
$deadline = (Get-Date).Date.AddHours(18).AddMinutes(15)
$hardEnd  = (Get-Date).Date.AddHours(18).AddMinutes(20)
function Limit([int]$want) {
    $left = [int][math]::Floor(($hardEnd - (Get-Date)).TotalMinutes)
    if ($left -lt $want) { return [math]::Max($left, 1) } else { return $want }
}
function Step([int]$want, [string[]]$a, [string]$label) {
    if ((Get-Date) -ge $deadline) { "-- $label SKIPPED (past the 18:15 deadline)" | Out-File -Append -Encoding utf8 $log; return }
    $m = Limit $want
    & $py run_step.py $m @a *>> $log
    "-- $label exit $LASTEXITCODE (limit $m min)" | Out-File -Append -Encoding utf8 $log
}
"==================================================================" | Out-File -Append -Encoding utf8 $log
"IBKR bars  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
for ($i = 0; $i -lt 40; $i++) {
    $busy = @(Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -match 'hourly_update\.ps1|pnl15\.ps1' }).Count
    if ($busy -eq 0) { break }
    Start-Sleep -Seconds 30
}
Step 75 @("ibkr_bars.py") "ibkr_bars"
Step 20 @("ibkr_bars.py", "--check") "ibkr_bars --check"
$d = Get-Date -Format 'yyyy-MM-dd'
$cmp = Join-Path $repo "cache\compare\$d"
if (Test-Path $cmp) { Remove-Item (Join-Path $cmp "yahoo"), (Join-Path $cmp "ibkr") -Recurse -Force -ErrorAction SilentlyContinue }
$feeds = @("dt_ideas.json", "dt_ideas_commodities.json", "cand_rangeclose.json")
$steps = @("daily_testing.py", "daily_testing.py --commodities", "range_close.py")
foreach ($src in @("yahoo", "ibkr")) {
    if ($src -eq "yahoo") { $env:AQ_IBKR_PRIMARY = "0" } else { $env:AQ_IBKR_PRIMARY = "1" }
    $dst = Join-Path $cmp $src
    New-Item -ItemType Directory -Force $dst | Out-Null
    foreach ($s in $steps) {
        $a = $s.Split(" ")
        $before = @{}
        foreach ($f in $feeds) { $p = Join-Path $repo "web\data\$f"; if (Test-Path $p) { $before[$f] = (Get-Item $p).LastWriteTime } }
        Step 25 $a "[$src] $s"
        # copy only a feed this step actually rewrote (a killed or skipped step must not pass off the previous build as this source's)
        foreach ($f in $feeds) {
            $p = Join-Path $repo "web\data\$f"
            if ((Test-Path $p) -and ((-not $before.ContainsKey($f)) -or ((Get-Item $p).LastWriteTime -gt $before[$f]))) { Copy-Item $p $dst -Force }
        }
    }
}
Remove-Item Env:\AQ_IBKR_PRIMARY -ErrorAction SilentlyContinue
# FX (Brad 2026-10-28: IBKR's NY-close dating): the IBKR FX day closes at 17:00 ET, after this pass starts - refresh FX after 17:05 so the
# 18:30 nightly finds today's FX bar (a stale FX store makes ibkr_yf fall back to Yahoo for FX)
$fxAt = (Get-Date).Date.AddHours(17).AddMinutes(6)
if ((Get-Date) -lt $fxAt) { Start-Sleep -Seconds ([int][math]::Ceiling(($fxAt - (Get-Date)).TotalSeconds)) }
Step 15 @("ibkr_bars.py", "--fx") "ibkr_bars --fx"
& $py run_step.py 10 ibkr_compare.py *>> $log
"-- ibkr_compare exit $LASTEXITCODE  *  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
