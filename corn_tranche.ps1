# Corn TWAP tranche runner: re-mark, sell one tranche at the fresh mark,
# rebuild the terminal, deploy. Scheduled at 9:35/9:45/9:55/10:05/10:15.
# ASCII only (PowerShell 5.1 parse-safe).
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "corn_twap.log"
Set-Location $repo
"==================================================================" | Out-File -Append -Encoding utf8 $log
"CORN tranche  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe remark_options.py *>> $log
& C:\Python314\python.exe corn_sell.py 1 *>> $log
"-- corn_sell exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
