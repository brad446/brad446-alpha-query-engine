# AQI Trading — GO-LIVE re-strike (scheduled Mon 2026-08-03 9:58 ET)
# Re-strikes every manual option/index position to the live 10:58 mid, rebuilds the
# terminal, and deploys web_trading/ to the aqi-trading Pages project.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "golive_restrike.log"
Set-Location $repo

"==================================================================" | Out-File -Append -Encoding utf8 $log
"GO-LIVE re-strike run  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')"  | Out-File -Append -Encoding utf8 $log

# 1) re-strike all positions to the live mid (sets entry = current mid, entry_dt = today)
& C:\Python314\python.exe remark_options.py --restrike all *>> $log
"-- remark exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 1b) full rebuild so the pending→filled flags are recomputed (the patch alone doesn't touch pending)
& C:\Python314\python.exe live_protocol.py *>> $log
"-- live_protocol exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 2) rebuild the standalone terminal from the book
& C:\Python314\python.exe aqi_trading.py *>> $log
"-- aqi_trading exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 3) deploy the terminal
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
