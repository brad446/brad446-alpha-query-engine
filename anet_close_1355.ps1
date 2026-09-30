# One-shot: exit the ENTIRE ANET buy-write (stock + covered call) at 13:55 (Brad 2026-09-30). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"; $env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\anet_close.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-09-30") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] ANET close start")
& $PY close_opt_now.py --ids anet_bw_cc --tag 13:55 --why "exit both ANET positions at 1:55pm (Brad)" >> $log 2>&1
& $PY close_at.py --ids anet_bw_stk --time 13:55 --no-rebuild --why "exit both ANET positions at 1:55pm (Brad)" >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] ANET close done")
