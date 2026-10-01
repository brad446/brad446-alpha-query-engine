# One-shot: take profit on the ENTIRE DE 10s30s steepener at the 15:45 1-min close (Brad 2026-10-01). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\de_close.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-01") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] DE close start")
& $PY close_fut_at.py --id d28_de_10s30s_steep --time 15:45 --no-rebuild --why "take profit - 100% off at 15:45 (Brad)" >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] DE close done")
