param([string]$Day)
# Re-price the Best Trades board on LIVE option chains, rebuild the deploy plan + Radar, deploy both sites. ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"; $env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $WR = "C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"; $log = "logs\bt_refresh.log"
if ($Day -and ((Get-Date -Format "yyyy-MM-dd") -ne $Day)) { Add-Content $log "scheduled for $Day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] refresh start")
& $PY testing15.py        >> $log 2>&1
& $PY trade_types.py      >> $log 2>&1
& $PY build_bt_plan.py    >> $log 2>&1
& $PY build_radar_slate.py >> $log 2>&1
& $PY aqi_trading.py      >> $log 2>&1
$mx = New-Object System.Threading.Mutex($false, "Global\AQI_Pages_Deploy")   # shared deploy lock (2026-11-05) - see pnl15.ps1
$got = $false; try { $got = $mx.WaitOne(300000) } catch [System.Threading.AbandonedMutexException] { $got = $true }
try {
if (Test-Path "web_trading\.netlify") { Remove-Item -Recurse -Force "web_trading\.netlify" }
if (Test-Path "web\.netlify") { Remove-Item -Recurse -Force "web\.netlify" }
& $WR pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true >> $log 2>&1
# research site: activate the advisor D1 login binding for this deploy only, then put it back (never left live for aqi-trading)
$adv = "wrangler.advisor.toml"; $live = "wrangler.toml"
if (Test-Path $adv) { Move-Item -Force $adv $live }
& $WR pages deploy web --project-name=alphaquery-research --branch=main --commit-dirty=true >> $log 2>&1
if (Test-Path $live) { Move-Item -Force $live $adv }
} finally { if ($got) { $mx.ReleaseMutex() } }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] refresh done")
