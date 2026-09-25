@echo off
setlocal
title Add Financial Health login
cd /d "C:\Users\bsul\Documents\weighted_ad"

echo ============================================================
echo   Create the Financial Health login for AQ Advisor
echo ============================================================
echo.
echo   Type the ACCESS CODE you want to give Financial Health, then Enter.
echo   (This single code is all they type to log in - no username.)
echo   (You WILL see it on screen here - that is fine, only you can see it.)
echo.
set /p AQ_PROVISION_PW=Access code:
echo.

where python >nul 2>nul
if %errorlevel%==0 (
  python provision_client.py --username financialhealth --firm "Financial Health" --accent "#0FA968" --mode cobrand
) else (
  py provision_client.py --username financialhealth --firm "Financial Health" --accent "#0FA968" --mode cobrand
)

set AQ_PROVISION_PW=
echo.
echo ============================================================
echo   If you saw "[d1] provisioned financialhealth" above, it worked.
echo   You can close this window.
echo ============================================================
pause
endlocal
