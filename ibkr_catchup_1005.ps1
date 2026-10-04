# One-shot catch-up (2026-10-05 07:00): re-run the IBKR-dependent research pieces that failed in Friday's nightly (TWS down):
# fut_base.py (futures base rates) and range_close.py (commodity range-close scan). The 08:00 hourly pass deploys research. ASCII-only.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\ibkr_catchup.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-05") { Add-Content $log "wrong day - skipped"; exit 0 }
$tws = Test-NetConnection -ComputerName 127.0.0.1 -Port 7496 -WarningAction SilentlyContinue -InformationLevel Quiet
if (-not $tws) { Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] TWS port 7496 closed - catch-up NOT run"); exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] catch-up start")
foreach ($s in @("fut_base.py", "range_close.py")) { & $PY $s >> $log 2>&1; Add-Content $log ("-- " + $s + " exit " + $LASTEXITCODE) }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] catch-up done")
