$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
$PY = "C:\Python314\python.exe"
$WR = "C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
$log = "logs\be_cover.log"
"[{0}] === BE cover 60% + LLY full exit ===" -f (Get-Date) | Add-Content $log

& $PY be_cover.py         *>> $log
& $PY lly_exit.py         *>> $log
& $PY remark_options.py   *>> $log
& $PY live_protocol.py    *>> $log
& $PY aqi_trading.py      *>> $log

if (Test-Path "web_trading\.netlify") { Remove-Item -Recurse -Force "web_trading\.netlify" }
& $WR pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log
"[{0}] BE cover deployed" -f (Get-Date) | Add-Content $log

Unregister-ScheduledTask -TaskName "AQI_BE_Cover" -Confirm:$false -ErrorAction SilentlyContinue
