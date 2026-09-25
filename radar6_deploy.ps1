$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
$PY = "C:\Python314\python.exe"
$WR = "C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
$log = "logs\radar6.log"
"[{0}] === Radar top-6 one-swoop fill ===" -f (Get-Date) | Add-Content $log

& $PY deploy_opt_tranche.py --tranche 1 --plan radar6_deploy_plan.json  *>> $log
& $PY remark_options.py    *>> $log
& $PY live_protocol.py     *>> $log
& $PY aqi_trading.py       *>> $log

if (Test-Path "web_trading\.netlify") { Remove-Item -Recurse -Force "web_trading\.netlify" }
& $WR pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log
"[{0}] Radar-6 deployed" -f (Get-Date) | Add-Content $log

Unregister-ScheduledTask -TaskName "AQI_Radar6_Fill" -Confirm:$false -ErrorAction SilentlyContinue
