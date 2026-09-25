# AQI Trading — dip-buy tranche runner. Buys 1/3 of ANET/APH/PANW at the live price,
# re-marks the book, rebuilds + deploys. On tranche 3, removes all three tranche tasks.
param([int]$Tranche)
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "dipbuy.log"
Set-Location $repo

"==================================================================" | Out-File -Append -Encoding utf8 $log
"DIPBUY tranche $Tranche  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')" | Out-File -Append -Encoding utf8 $log

& C:\Python314\python.exe dipbuy_tranche.py --tranche $Tranche *>> $log
"-- tranche exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

& C:\Python314\python.exe remark_options.py *>> $log          # refresh the whole book at the tranche time (entries preserved)
"-- remark exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log

& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

if ($Tranche -ge 3) {   # final tranche — clean up all three one-shot tasks
    schtasks /delete /tn AQI_DipBuy_T1 /f *>> $log 2>&1
    schtasks /delete /tn AQI_DipBuy_T2 /f *>> $log 2>&1
    schtasks /delete /tn AQI_DipBuy_T3 /f *>> $log 2>&1
}
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
