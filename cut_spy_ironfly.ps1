# AQI Trading — one-shot: trim SPY iron fly 13→8 at the Aug-4 open, then self-delete.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "cut_spy.log"
Set-Location $repo

"==================================================================" | Out-File -Append -Encoding utf8 $log
"CUT-SPY run  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')"          | Out-File -Append -Encoding utf8 $log

# 1) refresh marks at the open (default = update marks, entries preserved)
& C:\Python314\python.exe remark_options.py *>> $log
"-- remark exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 1b) strike the Aug-3 working orders (IBM/LLY/SMH) to the open mid + flip to filled
& C:\Python314\python.exe strike_new_opens.py *>> $log
"-- strike_new exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 2) close 5 contracts, book realized at the open mark, resize/annotate
& C:\Python314\python.exe cut_spy_ironfly.py *>> $log
"-- cut exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 3) full rebuild of the book (folds realized into P&L) + terminal
& C:\Python314\python.exe live_protocol.py *>> $log
"-- live_protocol exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe aqi_trading.py *>> $log
"-- aqi_trading exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 4) deploy
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
"-- deploy exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 5) one-shot: remove the task so it never fires again
schtasks /delete /tn AQI_CutSPY_Aug4 /f *>> $log 2>&1
"DONE  $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
