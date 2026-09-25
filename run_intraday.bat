@echo off
cd /d "C:\Users\bsul\Documents\weighted_ad"

if not exist logs mkdir logs

:: ── Step 1: Fetch intraday data and build live pages ──────────────────────────
echo [%date% %time%] Starting intraday update >> logs\intraday_run.log
C:\Python314\python.exe weighted_ad.py --intraday >> logs\intraday_run.log 2>&1
echo [%date% %time%] Intraday build complete >> logs\intraday_run.log

:: ── Step 2: Deploy intraday pages to Netlify ──────────────────────────────────
echo [%date% %time%] Deploying to Netlify >> logs\intraday_run.log
C:\Users\bsul\AppData\Roaming\npm\netlify.cmd deploy --prod --dir web --site e6725bcc-420e-433e-a01c-c207aadd3ab8 >> logs\intraday_run.log 2>&1
echo [%date% %time%] Deploy complete >> logs\intraday_run.log
