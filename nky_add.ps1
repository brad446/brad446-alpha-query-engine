$repo = "C:\Users\bsul\Documents\weighted_ad"
Set-Location $repo
$log = Join-Path $repo "nky_add.log"
"NKY_ADD $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -Append -Encoding utf8 $log
& C:\Python314\python.exe nky_add.py *>> $log
"-- nky_add exit $LASTEXITCODE" | Out-File -Append -Encoding utf8 $log
