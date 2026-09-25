# Register today's Kelly Radar schedule: 09:33 live-strike re-snap, then 10 TWAP tranches.
# One-time triggers dated today. No -RunLevel Highest (Access Denied otherwise). ASCII-only.
$ErrorActionPreference = "Stop"
$dir = "C:\Users\bsul\Documents\weighted_ad"
$ps  = "C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
$today = (Get-Date).ToString("yyyy-MM-dd")
$set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Minutes 25)

function Reg($name, $timeHHmm, $script, $trArg) {
    $act = New-ScheduledTaskAction -Execute $ps -Argument ("-NoProfile -ExecutionPolicy Bypass -File `"$dir\$script`" $trArg") -WorkingDirectory $dir
    $trg = New-ScheduledTaskTrigger -Once -At ([datetime]("$today $timeHHmm"))
    Register-ScheduledTask -TaskName $name -Action $act -Trigger $trg -Settings $set -Force | Out-Null
    Write-Host ("registered " + $name + " @ " + $timeHHmm)
}

Reg "AQI_Kelly_snap" "09:33" "kelly_snap.ps1" ""
$times = @("09:58","10:28","10:58","11:28","11:58","12:28","12:58","13:28","13:58","14:28")
for ($i = 0; $i -lt $times.Count; $i++) {
    Reg ("AQI_Kelly_t" + ($i + 1)) $times[$i] "kelly_tranche.ps1" ("-Tranche " + ($i + 1))
}
# self-cleanup after the last tranche
$cAct = New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -Command `"Get-ScheduledTask -TaskName 'AQI_Kelly_*' | Unregister-ScheduledTask -Confirm:`$false`""
$cTrg = New-ScheduledTaskTrigger -Once -At ([datetime]("$today 14:40"))
Register-ScheduledTask -TaskName "AQI_Kelly_cleanup" -Action $cAct -Trigger $cTrg -Settings $set -Force | Out-Null
Write-Host "registered AQI_Kelly_cleanup @ 14:40"
Write-Host "ARMED: 11 tasks (snap + 10 tranches) + cleanup for $today"
