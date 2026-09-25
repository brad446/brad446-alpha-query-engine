# One BLK/ABBV entry tranche: add the tranche, rebuild + deploy. ASCII only.
param([int]$Tranche=1)
$ErrorActionPreference="Continue"
$repo="C:\Users\bsul\Documents\weighted_ad"
$log=Join-Path $repo "es_tranche.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"ES TRANCHE $Tranche  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe add_blk_abbv_tranche.py $Tranche *>> $log
"-- add_blk_abbv_tranche exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
