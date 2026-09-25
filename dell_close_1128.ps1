# One-shot: stop out the ENTIRE DELL buy-write at 11:28 (Brad 2026-09-22). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"; $env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\dell_close.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-09-22") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] DELL close start")
& $PY close_opt_now.py --ids dell_bw_cc --tag 11:28 --why "stop out the entire DELL position (Brad)" >> $log 2>&1
& $PY close_at.py --ids dell_bw_stk --time 11:28 --why "stop out the entire DELL position (Brad)" >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] DELL close done")
