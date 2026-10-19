# Sell-the-bounce trigger check (bounce_watch.py --check), 15:55 Mon-Fri. ASCII-only.
# Books ONLY when web/data/bounce_watch.json size_usd > 0 (Brad's Blend-0 override); otherwise records triggers as STAGED.
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"; $PY = "C:\Python314\python.exe"; $log = "logs\stb_check.log"
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] check start")
& $PY bounce_watch.py --check >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] check done")
