# AQI Trading - cumulative-pct TWAP opener runner: fill up to cumulative pct of target, refresh,
# rebuild, deploy, self-delete the one-shot task. Plan: 50pct off yesterday's close, then 10pct clips.
# ASCII-only on purpose: PowerShell 5.1 reads .ps1 as ANSI, so non-ASCII chars break parsing.
param([int]$Pct,[switch]$Ref,[string]$TaskName)
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "tranche_open.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"TRANCHE to $Pct pct  ref=$Ref  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
$pyArgs = @('tranche_open.py','--pct',"$Pct"); if($Ref){ $pyArgs += '--ref' }
& C:\Python314\python.exe @pyArgs *>> $log
$tx = $LASTEXITCODE
"-- tranche exit $tx" | Out-File -Append -Encoding utf8 $log
if ($tx -ne 0) { "!! TRANCHE FILL FAILED (exit $tx) - not rebuilding/deploying" | Out-File -Append -Encoding utf8 $log; exit }
& C:\Python314\python.exe remark_options.py *>> $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
if ($TaskName) { schtasks /delete /tn $TaskName /f *>> $log 2>&1 }   # one-shot cleanup
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
