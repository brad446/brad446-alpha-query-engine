@echo off
:: ============================================================
:: AQ Research — Windows Task Scheduler setup for intraday breadth
::
:: Creates a task that runs run_intraday.bat every 15 minutes
:: on weekdays from 09:30 to 16:15 Eastern Time.
::
:: Run this once as Administrator (or it will prompt for elevation).
:: ============================================================

echo Creating scheduled task: AQ_Intraday_Breadth
echo.

schtasks /Create ^
  /TN "AQ_Intraday_Breadth" ^
  /TR "\"C:\Users\bsul\Documents\weighted_ad\run_intraday.bat\"" ^
  /SC WEEKLY ^
  /D MON,TUE,WED,THU,FRI ^
  /ST 09:30 ^
  /RI 15 ^
  /DU 0006:45 ^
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
echo Schedule: Mon-Fri, every 15 minutes, 09:30 - 16:15 ET
echo Command:  C:\Users\bsul\Documents\weighted_ad\run_intraday.bat
echo.
echo To verify:  schtasks /Query /TN "AQ_Intraday_Breadth" /FO LIST
echo To disable: schtasks /Change /TN "AQ_Intraday_Breadth" /DISABLE
echo To delete:  schtasks /Delete /TN "AQ_Intraday_Breadth" /F
echo.
pause
