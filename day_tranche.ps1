param([int]$Tranche, [string]$Day)
# Day plan tranche runner (build_day_plan.py -> web/data/day_plan_<Day>.json). ASCII-only.
# FILLS ONLY: every tranche fires 2 minutes before a :00/:30 half-hour pass, which marks, runs the exits, rebuilds and deploys.
# Running the mark chain here too would overlap that pass and let two writers race on option_positions.json.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"; $PY = "C:\Python314\python.exe"; $log = "logs\day_tranche.log"
if ($Day -and ((Get-Date -Format "yyyy-MM-dd") -ne $Day)) { Add-Content $log ("tranche " + $Tranche + " scheduled for " + $Day + " - skipped"); exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] tranche " + $Tranche + " start")
& $PY deploy_kelly_tranche.py --tranche $Tranche --plan ("day_plan_" + $Day + ".json") >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] tranche " + $Tranche + " done (the next half-hour pass marks + deploys)")
