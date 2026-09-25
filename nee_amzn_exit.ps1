# 10:59 ET one-shot: re-mark, exit NEE + AMZN in full, rebuild + deploy. ASCII only.
$ErrorActionPreference="Continue"
$repo="C:\Users\bsul\Documents\weighted_ad"
$log=Join-Path $repo "nee_amzn_exit.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"NEE/AMZN EXIT  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe remark_options.py *>> $log
& C:\Python314\python.exe exit_nee_amzn.py *>> $log
"-- exit_nee_amzn exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
