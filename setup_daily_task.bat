@echo off
:: ============================================================
:: AQ Research — Windows Task Scheduler setup for daily web build
::
:: Creates a task that runs run_daily.bat every weekday at 18:30
:: (6:30 PM ET — after market close).
::
:: Rebuilds all dashboard pages with fresh yfinance data and
:: deploys to Netlify automatically.
::
:: Run once as Administrator (or it will prompt for elevation).
:: ============================================================

echo Creating scheduled task: AQ_Daily_Build
echo.

schtasks /Create ^
  /TN "AQ_Daily_Build" ^
  /TR "\"C:\Users\bsul\Documents\weighted_ad\run_daily.bat\"" ^
  /SC WEEKLY ^
  /D MON,TUE,WED,THU,FRI ^
  /ST 18:30 ^
  /F

if errorlevel 1 (
    echo.
    echo ERROR: Task creation failed.
    echo Try running this script as Administrator.
    pause
    exit /b 1
)

echo.
echo Task created successfully.
echo.
echo Schedule: Mon-Fri at 18:30 ET (after market close)
echo Command:  C:\Users\bsul\Documents\weighted_ad\run_daily.bat
echo Log file: C:\Users\bsul\Documents\weighted_ad\logs\daily_run.log
echo.
echo Useful commands:
echo   Check status:  schtasks /Query /TN "AQ_Daily_Build" /FO LIST
echo   Run now:       schtasks /Run /TN "AQ_Daily_Build"
echo   Disable:       schtasks /Change /TN "AQ_Daily_Build" /DISABLE
echo   Re-enable:     schtasks /Change /TN "AQ_Daily_Build" /ENABLE
echo   Delete:        schtasks /Delete /TN "AQ_Daily_Build" /F
echo.
pause
