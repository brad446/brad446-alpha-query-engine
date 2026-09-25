param([string]$Day)
# Re-price Best Trades on live chains, rebuild the day plan and the Radar. ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"; $PY = "C:\Python314\python.exe"; $log = "logs\day_tranche.log"
if ($Day -and ((Get-Date -Format "yyyy-MM-dd") -ne $Day)) { exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] refresh start")
& $PY trade_types.py      >> $log 2>&1
& $PY build_day_plan.py   >> $log 2>&1
& $PY build_radar_slate.py >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] refresh done")
