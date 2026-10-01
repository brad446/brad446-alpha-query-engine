# One-shot: re-buy the IBIT Nov20 47/54 call spread x34 at 12:28 at the live mid (Brad 2026-10-01). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\ibit_rebuy.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-01") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] IBIT re-buy start")
& $PY deploy_kelly_tranche.py --tranche 1 --plan ibit_rebuy_plan_2026-10-01.json >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] IBIT re-buy done")
