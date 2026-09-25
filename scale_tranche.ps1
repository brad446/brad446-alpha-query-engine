# AQI Trading — scale-in tranche runner: fill one tranche, rebuild, deploy, self-delete the task.
param([string]$Id,[string]$Ticker,[int]$Shares,[string]$Side,[string]$Tag,[string]$TaskName)
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "scale_tranche.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"SCALE $Id  $Tag  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe scale_tranche.py --id $Id --ticker $Ticker --shares $Shares --side $Side --tag "$Tag" *>> $log
$tx = $LASTEXITCODE
"-- tranche exit $tx" | Out-File -Append -Encoding utf8 $log
if ($tx -ne 0) { "!! tranche FILL FAILED (exit $tx) — NOT rebuilding/deploying; fill in-session at IBKR" | Out-File -Append -Encoding utf8 $log; exit }
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
if ($TaskName) { schtasks /delete /tn $TaskName /f *>> $log 2>&1 }   # one-shot cleanup
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
