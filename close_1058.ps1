# One-shot: exit VYM, AXP (stock, 10:58 1-min print) and the LQD Nov20 101/99 bull put spread (live mid) - Brad 2026-10-01. ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\close_1058.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-01") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] close start")
for ($i = 0; $i -lt 6; $i++) {
  & $PY close_opt_now.py --ids lqd_es_lqd_nov20_101_99_bps --tag 10:58 --why "exit LQD at 10:58 (Brad)" >> $log 2>&1
  $done = & $PY -c "import json;print([p for p in json.load(open('web/data/option_positions.json',encoding='utf-8')) if p['id']=='lqd_es_lqd_nov20_101_99_bps'][0].get('closed') is True)"
  if ($done -eq "True") { break }
  Add-Content $log "LQD: no live quote yet - retry in 30s"; Start-Sleep -Seconds 30
}
& $PY close_at.py --ids d25_vym_t15,d25_axp_t15 --time 10:58 --no-rebuild --why "exit VYM and AXP at 10:58 (Brad)" >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] close done")
