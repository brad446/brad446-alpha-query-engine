# AQ Advisor -- midday breadth/sector refresh (Task Scheduler: Mon-Fri ~12:30pm ET).
# ma_stretch_study.py (breadth -> market_health.json + stretch) -> sector_compass.py
# -> advisor.py (rebuild pages) -> deploy web/ to alphaquery-research.
# NOTE: the D1 binding lives in wrangler.advisor.toml -- activate it as wrangler.toml
# for the deploy so the CLIENTS_DB login binding is wired, then restore it after.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "logs\midday_advisor.log"
Set-Location $repo
$py  = "C:\Python314\python.exe"
$npx = "C:\Program Files\nodejs\npx.cmd"

"----------------------------------------------------------------" | Out-File -Append -Encoding utf8 $log
"midday advisor refresh  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log

# 1) breadth + stretch (writes market_health.json)
& $py ma_stretch_study.py *>> $log 2>&1
"-- ma_stretch exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 2) sector compass
& $py sector_compass.py *>> $log 2>&1
"-- sector_compass exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 3) rebuild the advisor pages off the fresh breadth + sector data
& $py advisor.py *>> $log 2>&1
"-- advisor exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 4) deploy (activate the advisor D1 toml for the deploy, restore after)
$adv  = Join-Path $repo "wrangler.advisor.toml"
$live = Join-Path $repo "wrangler.toml"
$mx = New-Object System.Threading.Mutex($false, "Global\AQI_Pages_Deploy")   # shared deploy lock (2026-11-05) - see pnl15.ps1
$got = $false; try { $got = $mx.WaitOne(300000) } catch [System.Threading.AbandonedMutexException] { $got = $true }
try {
$moved = $false
if ((Test-Path $adv) -and -not (Test-Path $live)) { Move-Item -Force $adv $live; $moved = $true }
& $npx wrangler pages deploy web --project-name=alphaquery-research --branch=main --commit-dirty=true *>> $log 2>&1
$dx = $LASTEXITCODE
if ($moved -and (Test-Path $live)) { Move-Item -Force $live $adv }
} finally { if ($got) { $mx.ReleaseMutex() } }
"-- deploy exit $dx  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
