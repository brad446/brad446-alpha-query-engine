# 3:30 ET one-shot: re-mark, exit TSLA in full + cancel the CAT order, rebuild + deploy. ASCII only.
$ErrorActionPreference="Continue"
$repo="C:\Users\bsul\Documents\weighted_ad"
$log=Join-Path $repo "cat_tsla_exit.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"CAT/TSLA EXIT  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe remark_options.py *>> $log
& C:\Python314\python.exe exit_cat_tsla.py *>> $log
"-- exit_cat_tsla exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
