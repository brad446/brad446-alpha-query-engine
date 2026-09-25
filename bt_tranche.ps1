param([int]$Tranche, [string]$Day)
# Best Trades 5-tranche runner (bt_deploy_plan.json, Brad 2026-09-22) + full mark chain + deploy. ASCII-only (PS 5.1 parses this file).
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
$PY = "C:\Python314\python.exe"
$WR = "C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd"
$log = "logs\bt_tranche.log"
if ($Day -and ((Get-Date -Format "yyyy-MM-dd") -ne $Day)) { Add-Content $log ("tranche " + $Tranche + " scheduled for " + $Day + " - skipped"); exit 0 }
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] tranche " + $Tranche + " start")
& $PY deploy_kelly_tranche.py --tranche $Tranche --plan bt_deploy_plan.json  >> $log 2>&1
& $PY remark_options.py       >> $log 2>&1
& $PY mark_futures_ibkr.py    >> $log 2>&1
& $PY ladder_exec.py          >> $log 2>&1
& $PY tripwires.py            >> $log 2>&1
& $PY live_protocol.py        >> $log 2>&1
& $PY risk_model.py           >> $log 2>&1
& $PY aqi_trading.py          >> $log 2>&1
if (Test-Path "web_trading\.netlify") { Remove-Item -Recurse -Force "web_trading\.netlify" }
& $WR pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] tranche " + $Tranche + " done")
