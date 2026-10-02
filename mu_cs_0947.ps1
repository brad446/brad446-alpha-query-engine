# One-shot: buy the MU Oct30 1095/1270 call spread at the live mid, 0.75% NAV cap, once the chain is quoted (Brad 2026-10-02). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\mu_cs.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-02") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] MU call spread start")
for ($i = 0; $i -lt 15; $i++) {
  for ($j = 0; $j -lt 40; $j++) {
    $busy = @(Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object { $_.CommandLine -match 'hourly_update[.]ps1|pnl15[.]ps1' -and $_.CommandLine -notmatch 'Get-CimInstance' -and $_.ProcessId -ne $PID }).Count
    if ($busy -eq 0) { break }
    Start-Sleep -Seconds 15
  }
  & $PY deploy_kelly_tranche.py --tranche 1 --plan mu_cs_plan_2026-10-02.json >> $log 2>&1
  $have = & $PY -c "import json;print(any(p['id']=='d02_mu_oct30_1095_1270_cs' and int(p.get('contracts') or 0)>0 for p in json.load(open('web/data/option_positions.json',encoding='utf-8'))))"
  if ($have -eq "True") { break }
  Add-Content $log "not filled yet (no live quote / above cap) - retry in 60s"; Start-Sleep -Seconds 60
}
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] MU call spread done")
