# One-shot: buy MU (Testing 15, Blend 7.5% NAV) at the open, after the 09:30 mark pass has written (Brad 2026-10-02). ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\mu_buy.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-02") { Add-Content $log "wrong day - skipped"; exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] MU buy start")
for ($i = 0; $i -lt 40; $i++) {
  $busy = @(Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object { $_.CommandLine -match 'hourly_update[.]ps1|pnl15[.]ps1' -and $_.CommandLine -notmatch 'Get-CimInstance' -and $_.ProcessId -ne $PID }).Count
  if ($busy -eq 0) { break }
  Add-Content $log "mark pass running - waiting"; Start-Sleep -Seconds 15
}
& $PY deploy_kelly_tranche.py --tranche 1 --plan mu_plan_2026-10-02.json >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] MU buy done")
