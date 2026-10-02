# One-shot tranches (Brad 2026-10-02): IWF/IWD $200k/side + SPY/RSP $300k/side in 3 x 1/3 at the HH:MM 1-min prints. ASCII-only.
param([string]$Time, [string]$Tag, [string]$Frac)
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\bsul\Documents\weighted_ad"
$env:PYTHONIOENCODING = "ascii:replace"
$PY = "C:\Python314\python.exe"; $log = "logs\pairs_d02.log"
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] tranche $Tag @ $Time start")
for ($j = 0; $j -lt 40; $j++) {
  $busy = @(Get-CimInstance Win32_Process -Filter "name='powershell.exe'" | Where-Object { $_.CommandLine -match 'hourly_update[.]ps1|pnl15[.]ps1' -and $_.CommandLine -notmatch 'Get-CimInstance' -and $_.ProcessId -ne $PID }).Count
  if ($busy -eq 0) { break }
  Start-Sleep -Seconds 15
}
$n1 = "Testing 15 (Ensemble 25): IWF/IWD long 72% vs 58% base, n43, median +1.02% over ~21 sessions (+4.5% / 10d +2.4 lead). OVERRIDE CONFIRMED (Brad 2026-10-02): house Kelly 0 (median too small for the odds), Brier 4.0% -> Blend 0; Brad's size `$200k per side (16% NAV/leg, 32% gross) in 3 tranches. House ratio-pair ladder (tripwires); 21-session horizon."
$n2 = "Brad's own event study (not on file): LONG SPY / SHORT RSP (cap-weight over equal-weight). OVERRIDE CONFIRMED (Brad 2026-10-02): no study on file to size -> Blend not measurable (= 0); our spread screen reads the ratio RICH (z +1.2, +3.8% 65d, 'fade') and the movers screen +2.9%/15d shows no edge (48% n33) - Brad chose long knowingly. `$300k per side (24% NAV/leg, 48% gross) in 3 tranches. House ratio-pair ladder; 21-session horizon."
& $PY pair_tranche.py --stem iwfiwd_d02 --long IWF --short IWD --usd 200000 --frac $Frac --time $Time --tag $Tag --date 2026-10-02 --horizon 21 --no-rebuild --note $n1 >> $log 2>&1
& $PY pair_tranche.py --stem spyrsp_d02 --long SPY --short RSP --usd 300000 --frac $Frac --time $Time --tag $Tag --date 2026-10-02 --horizon 21 --no-rebuild --note $n2 >> $log 2>&1
Add-Content $log ("[" + (Get-Date -Format "yyyy-MM-dd HH:mm:ss") + "] tranche $Tag done")
