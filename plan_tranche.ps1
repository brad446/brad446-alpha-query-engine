param([int]$Tranche, [string]$Day, [string]$Plan)
# Generic tranche runner for any deploy plan in web/data (e.g. meta_plan_2026-09-25.json). ASCII-only.
# FILLS ONLY, 2 minutes before a half-hour pass, which marks, runs the exits, rebuilds and deploys.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"; $PY = "C:\Python314\python.exe"; $log = "logs\plan_tranche.log"
if ($Day -and ((Get-Date -Format "yyyy-MM-dd") -ne $Day)) { Add-Content $log ($Plan + " tranche " + $Tranche + " scheduled for " + $Day + " - skipped"); exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] " + $Plan + " tranche " + $Tranche + " start")
& $PY deploy_kelly_tranche.py --tranche $Tranche --plan $Plan >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] " + $Plan + " tranche " + $Tranche + " done")
