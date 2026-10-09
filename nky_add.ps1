# STEP WATCHDOG (2026-10-09): every step runs through run_step.py with a hard time limit (minutes) - a hung step is killed
# (whole process tree), logged to logs\watchdog.log, and the pass carries on. A hung IBKR call froze the 10:30 pass until 18:14 on 2026-10-08.
$repo = "C:\Users\bsul\Documents\weighted_ad"
Set-Location $repo
# nky_add.py writes nky_add.log itself; the console goes to a SEPARATE file - redirecting it into nky_add.log locked the file and the
# script's own log() raised PermissionError right after the 2026-10-07 fill (the fill booked; the book rebuild was skipped).
$out = Join-Path $repo "nky_add_console.log"
"NKY_ADD $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -Encoding utf8 $out
& C:\Python314\python.exe run_step.py 50 nky_add.py *>> $out
"-- nky_add exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $out
