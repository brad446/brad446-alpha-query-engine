param([int]$Tranche = 1, [int]$Total = 4)

$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
$PY = "C:\Python314\python.exe"
$WR = "C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
$log = "logs\opt_tranche.log"
"[{0}] === option tranche {1}/{2} ===" -f (Get-Date), $Tranche, $Total | Add-Content $log

& $PY deploy_opt_tranche.py --tranche $Tranche  *>> $log
& $PY remark_options.py                          *>> $log
& $PY mark_futures_ibkr.py                        *>> $log
& $PY tripwires.py                                *>> $log
& $PY live_protocol.py                            *>> $log
& $PY aqi_trading.py                              *>> $log

if (Test-Path "web_trading\.netlify") { Remove-Item -Recurse -Force "web_trading\.netlify" }
& $WR pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log
"[{0}] tranche {1} deployed" -f (Get-Date), $Tranche | Add-Content $log

# on the final tranche, remove all four scheduled tasks
if ($Tranche -ge $Total) {
    foreach ($n in 1..$Total) {
        Unregister-ScheduledTask -TaskName ("AQI_OptDeploy_T{0}" -f $n) -Confirm:$false -ErrorAction SilentlyContinue
    }
    "[{0}] all AQI_OptDeploy tasks removed" -f (Get-Date) | Add-Content $log
}
