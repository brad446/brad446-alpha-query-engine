# Re-snap Kelly option strikes to LIVE listed strikes at the open (run before tranche 1). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$PY = "C:\Python314\python.exe"
$log = "logs\kelly_tranche.log"
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] open re-snap start")
& $PY snap_kelly_strikes.py --plan kelly_deploy_plan.json >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] open re-snap done")
