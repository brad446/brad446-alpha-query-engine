# AQI Trading - option-spread TWAP opener runner: fill to cumulative pct, refresh, rebuild, deploy,
# self-delete the one-shot task. CAT/GS Sep-4 spreads: 50pct @ 9:58, 100pct @ 10:58. ASCII-only.
param([int]$Pct,[string]$TaskName)
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "tranche_open.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"SPREAD TRANCHE to $Pct pct  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe tranche_spread.py --pct $Pct *>> $log
$tx = $LASTEXITCODE
"-- tranche exit $tx" | Out-File -Append -Encoding utf8 $log
if ($tx -ne 0) { "!! SPREAD TRANCHE FAILED (exit $tx) - not rebuilding/deploying" | Out-File -Append -Encoding utf8 $log; exit }
& C:\Python314\python.exe remark_options.py *>> $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
if ($TaskName) { schtasks /delete /tn $TaskName /f *>> $log 2>&1 }
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
