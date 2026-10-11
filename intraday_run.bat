@echo off
cd /d "C:\Users\bsul\Documents\weighted_ad"

:: ============================================================================
:: Alpha Query - INTRADAY (hourly) refresh of the trigger scanners + live book
:: Trigger Portal / Large Movers / 65d Touch & Go / Live Trading Protocol,
:: rebuilt off the live (~15-min delayed) yfinance price and redeployed to
:: Cloudflare Pages with a gold "PROVISIONAL" banner. The nightly run_daily.bat
:: close (18:30 ET) stays authoritative; this only refreshes these pages during
:: market hours.
::
:: AQ_INTRADAY=1 makes each scanner load the cached deep history (written by the
:: nightly build) and pull only a fresh ~5-day tail, so we don't re-download all
:: history every hour. First run before any nightly simply does a full fetch.
:: ============================================================================
set PY=C:\Python314\python.exe
set LOG=logs\intraday_run.log
set WRANGLER=C:\Users\bsul\AppData\Roaming\npm\wrangler.cmd
set CF_PROJECT=alphaquery-research
set AQ_INTRADAY=1
:: keep wrangler strictly non-interactive (else it can hang on a prompt under Task Scheduler)
set CI=true
set WRANGLER_SEND_METRICS=false
set NO_UPDATE_NOTIFIER=1

:: -- Market-hours / weekday gate (US Eastern), independent of machine TZ --------
for /f %%i in ('powershell -NoProfile -Command "$et=[System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([datetime]::UtcNow,'Eastern Standard Time'); if($et.DayOfWeek -ge 1 -and $et.DayOfWeek -le 5 -and $et.Hour -ge 9 -and $et.Hour -le 16){'GO'}else{'SKIP'}"') do set GATE=%%i
if not "%GATE%"=="GO" (
  echo [%date% %time%] Outside market hours ^(gate=%GATE%^) - skipping >> %LOG%
  goto :eof
)

echo [%date% %time%] Intraday refresh start >> %LOG%
%PY% trigger_portal.py >> %LOG% 2>&1
%PY% large_movers.py >> %LOG% 2>&1
%PY% range_close.py >> %LOG% 2>&1
%PY% range_close.py --commodities >> %LOG% 2>&1
%PY% daily_testing.py >> %LOG% 2>&1
%PY% daily_testing.py --commodities >> %LOG% 2>&1
%PY% high_low_breaks.py >> %LOG% 2>&1
%PY% touch_go.py >> %LOG% 2>&1
%PY% outside_reversal.py >> %LOG% 2>&1
:: outside_reversal_day.py ARCHIVED 2026-10-11 (Brad: full prune)
:: reversal_trend.py ARCHIVED 2026-10-11 (Brad: full prune)
%PY% new_highs_lows.py >> %LOG% 2>&1
:: squeeze_shorts.py ARCHIVED 2026-10-11 (Brad: full prune)
:: soybean_storm.py ARCHIVED 2026-10-11 (Brad: cut the obvious)
%PY% storm_book.py >> %LOG% 2>&1
:: storm50.py RETIRED 2026-10-10 (Brad)
%PY% the_board.py >> %LOG% 2>&1
%PY% mark_futures_ibkr.py >> %LOG% 2>&1
%PY% live_protocol.py >> %LOG% 2>&1
echo [%date% %time%] Scanner + live-book builds complete >> %LOG%

:: -- Deploy to Cloudflare (CALL so control returns; strip Netlify cache first) --
if exist web\.netlify rmdir /s /q web\.netlify
call %WRANGLER% pages deploy "C:\Users\bsul\Documents\weighted_ad\web" --project-name=%CF_PROJECT% --branch=main --commit-dirty=true >> %LOG% 2>&1
echo [%date% %time%] Intraday deploy complete >> %LOG%
