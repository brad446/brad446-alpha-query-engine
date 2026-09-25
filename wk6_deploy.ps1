param([int]$Tranche = 4, [int]$Total = 4)

$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
$PY = "C:\Python314\python.exe"
$WR = "C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
$log = "logs\wk6_tranche.log"
"[{0}] === Weekly-6 tranche {1}/{2} ===" -f (Get-Date), $Tranche, $Total | Add-Content $log

& $PY deploy_opt_tranche.py --tranche $Tranche --plan wk6_deploy_plan.json  *>> $log
& $PY remark_options.py    *>> $log
& $PY live_protocol.py     *>> $log
& $PY aqi_trading.py       *>> $log

if (Test-Path "web_trading\.netlify") { Remove-Item -Recurse -Force "web_trading\.netlify" }
& $WR pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log
"[{0}] Weekly-6 tranche {1} deployed" -f (Get-Date), $Tranche | Add-Content $log

if ($Tranche -ge $Total) {
    Unregister-ScheduledTask -TaskName "AQI_WK6_T4" -Confirm:$false -ErrorAction SilentlyContinue
}
