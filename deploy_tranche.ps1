# AQI Trading - TWAP tranche runner: fill tranche N, rebuild, deploy, self-delete the task.
param([int]$Tranche,[string]$TaskName)
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "deploy_tranche.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"DEPLOY tranche $Tranche  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
# check spot-level stops first (e.g. COIN buy-stop) so a hit closes before we add more
& C:\Python314\python.exe tripwires.py *>> $log
"-- tripwires exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe deploy_tranche.py --tranche $Tranche *>> $log
$tx = $LASTEXITCODE
"-- deploy_tranche exit $tx" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
# hold the advisor wrangler.toml aside so it cannot override the aqi-trading project config
$_toml = Join-Path $repo "wrangler.toml"
$_hold = Join-Path $repo "wrangler.toml.hold"
if (Test-Path $_toml) { Move-Item -Force $_toml $_hold }
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
$_dx = $LASTEXITCODE
if (Test-Path $_hold) { Move-Item -Force $_hold $_toml }
"-- deploy exit $_dx" | Out-File -Append -Encoding utf8 $log
if ($TaskName) { schtasks /delete /tn $TaskName /f *>> $log 2>&1 }   # one-shot cleanup
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
