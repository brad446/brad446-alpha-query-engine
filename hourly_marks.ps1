# AQI Trading — hourly mark-to-market (11:00 → 16:00 ET, top of each hour into the close).
# Re-marks the 7 live positions to the live tape (entries FIXED at the fills — no --restrike),
# recomputes P&L/stats, rebuilds the terminal and redeploys. Logs to hourly_marks.log.
$ErrorActionPreference = "Continue"
$repo = "C:\Users\bsul\Documents\weighted_ad"
$log  = Join-Path $repo "hourly_marks.log"
Set-Location $repo

"----------------------------------------------------------------" | Out-File -Append -Encoding utf8 $log
"hourly mark  $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz')"        | Out-File -Append -Encoding utf8 $log

# 1) re-mark to the tape (NO --restrike → entries stay at the fills, marks + open P&L refresh)
& C:\Python314\python.exe remark_options.py *>> $log
"-- remark exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 1a) mark FUTURES off IBKR (remark skips =F; this puts the futures book on the IBKR tape)
& C:\Python314\python.exe mark_futures_ibkr.py *>> $log
"-- mark_futures_ibkr exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 1b) fire the 20-30-30-20 auto-ladder off session high/low prints (AFTER marks, BEFORE export)
& C:\Python314\python.exe ladder_exec.py *>> $log
"-- ladder_exec exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 1c) tripwire guardrails (spot-level stops: RUT floor close<295.4, MA band, pairs)
& C:\Python314\python.exe tripwires.py *>> $log
"-- tripwires exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 2) full rebuild so stats + the 'as of' stamp refresh
& C:\Python314\python.exe live_protocol.py *>> $log
"-- live_protocol exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 3) rebuild the terminal
& C:\Python314\python.exe aqi_trading.py *>> $log
"-- aqi_trading exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log

# 4) deploy -- hold the advisor wrangler.toml aside so it can't override the aqi-trading project config
$_toml = Join-Path $repo "wrangler.toml"
$_hold = Join-Path $repo "wrangler.toml.hold"
if (Test-Path $_toml) { Move-Item -Force $_toml $_hold }
& "C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true *>> $log 2>&1
$_dx = $LASTEXITCODE
if (Test-Path $_hold) { Move-Item -Force $_hold $_toml }
"-- deploy exit $_dx  DONE $(Get-Date -Format 'HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
