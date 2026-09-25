# AQI Trading - timed cover/exit: close one position at market, rebuild, deploy, self-delete.
param([string]$Id,[string]$Tag,[string]$TaskName)
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "cover_at_market.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"COVER $Id  $Tag  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe cover_at_market.py --id $Id --tag "$Tag" *>> $log
$tx = $LASTEXITCODE
"-- cover exit $tx" | Out-File -Append -Encoding utf8 $log
if ($tx -ne 0) { "!! cover FAILED (exit $tx) - not rebuilding/deploying" | Out-File -Append -Encoding utf8 $log; exit }
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
if ($TaskName) { schtasks /delete /tn $TaskName /f *>> $log 2>&1 }
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
