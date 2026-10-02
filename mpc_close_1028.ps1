# One-shot: fully liquidate MPC at the 10:28 1-min print (Brad 2026-10-02). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\mpc_close.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-02") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] MPC close start")
& $PY close_at.py --ids d28_mpc_t15 --time 10:28 --no-rebuild --why "fully liquidate MPC at 10:28 (Brad)" >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] MPC close done")
