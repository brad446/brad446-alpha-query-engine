$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
$PY = "C:\Python314\python.exe"
$WR = "C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
$log = "logs\pwr_fill.log"
"[{0}] === PWR 610/580 bull put spread fill ===" -f (Get-Date) | Add-Content $log

& $PY pwr_fill.py          *>> $log
& $PY remark_options.py    *>> $log
& $PY live_protocol.py     *>> $log
& $PY aqi_trading.py       *>> $log

if (Test-Path "web_trading\.netlify") { Remove-Item -Recurse -Force "web_trading\.netlify" }
& $WR pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log
"[{0}] PWR deployed" -f (Get-Date) | Add-Content $log

Unregister-ScheduledTask -TaskName "AQI_PWR_Fill" -Confirm:$false -ErrorAction SilentlyContinue
