@echo off
setlocal
title Set AQI terminal access code
cd /d "C:\Users\bsul\Documents\weighted_ad"
echo ============================================================
echo   Set YOUR access code for the AQI trading terminal
echo ============================================================
echo.
echo   Type the code you want (8+ characters), then press Enter.
echo   (You WILL see it here - only you can see this window.)
echo.
set /p CODE=Access code:
echo.
echo   Saving your code (stored encrypted on Cloudflare)...
echo %CODE%| "C:\Program Files\nodejs\npx.cmd" wrangler pages secret put ACCESS_CODE --project-name=aqi-trading
set CODE=
echo.
echo   Activating it (redeploying the terminal)...
"C:\Program Files\nodejs\npx.cmd" wrangler pages deploy web_trading/ --project-name=aqi-trading --branch=main --commit-dirty=true
echo.
echo ============================================================
echo   Done. Your terminal now uses YOUR code. Close this window.
echo ============================================================
pause
endlocal
