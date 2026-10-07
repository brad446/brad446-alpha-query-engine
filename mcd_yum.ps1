$repo = "C:\Users\bsul\Documents\weighted_ad"
Set-Location $repo
$log = Join-Path $repo "mcd_yum.log"
if ((Get-Date -Format "yyyy-MM-dd") -ne "2026-10-07") { "MCD/YUM: not 2026-10-07 - skip" | Out-File -Append -Encoding utf8 $log; exit 0 }
"MCD/YUM $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe deploy_kelly_tranche.py --tranche 1 --plan mcd_yum_plan.json *>> $log
"-- tranche exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe live_protocol.py *>> $log
& C:\Python314\python.exe aqi_trading.py *>> $log
if (-not (Test-Path (Join-Path $repo "wrangler.toml"))) {
  if (Test-Path (Join-Path $repo "web_trading\.netlify")) { Remove-Item -Recurse -Force (Join-Path $repo "web_trading\.netlify") }
  $env:CI = "true"; $env:WRANGLER_SEND_METRICS = "false"; $env:NO_UPDATE_NOTIFIER = "1"
  & npx.cmd wrangler pages deploy web_trading --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log
}
