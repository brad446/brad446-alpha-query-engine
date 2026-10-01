# One-shot: exit the ENTIRE IBIT Nov20 47/54 call spread at 09:58 at the live mid (Brad 2026-10-01). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\ibit_close.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-01") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] IBIT close start")
# retry for up to ~15 min if the chain has no live quote yet (close_opt_now books nothing without one)
for ($i = 0; $i -lt 16; $i++) {
  & $PY close_opt_now.py --ids d30_ibit_nov20_47_54_cs --tag 09:58 --why "exit the IBIT call spread fully at 9:58 (Brad)" >> $log 2>&1
  $open = & $PY -c "import json;print([p for p in json.load(open('web/data/option_positions.json',encoding='utf-8')) if p['id']=='d30_ibit_nov20_47_54_cs'][0].get('closed') is True)"
  if ($open -eq "True") { break }
  Add-Content $log "no live quote yet - retry in 50s"; Start-Sleep -Seconds 50
}
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] IBIT close done")
