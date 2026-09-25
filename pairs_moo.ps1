# Market-on-open profit-take runner: re-mark (capture the open), close both pairs
# at the open, rebuild the AQI terminal, deploy. One-shot at 9:32 ET. ASCII only.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "pairs_moo.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"PAIRS MOO  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe remark_options.py *>> $log
& C:\Python314\python.exe exit_pairs_moo.py *>> $log
"-- exit_pairs_moo exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
