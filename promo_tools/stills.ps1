param([string]$Layout='down', [string]$Sun='72', [string]$Tag='cine', [string]$Shots='1,2,3,4,5,6,7', [string]$Fr='0.5')
# launch AC, then for each shot set 'still' at fraction T of the shot and grab F8 screenshot
$S='C:\Users\tangg\AppData\Local\hermes\cache\scratch'
$APP='D:\SteamLibrary\steamapps\common\assettocorsa\apps\lua\kk_cinema'
Set-Content "$APP\control.txt" 'idle' -NoNewline
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$S\aclaunch.ps1" -Layout $Layout -Sun $Sun -Tag $Tag -WaitS 200 | Select-Object -First 1
Start-Sleep 10
$data = Get-Content "$APP\shots.json" -Raw | ConvertFrom-Json
foreach ($i in $Shots.Split(',')) {
  $dur = $data.shots[[int]$i-1].dur
  foreach ($f in $Fr.Split(',')) {
    $tt = [double]$f * $dur
    Set-Content "$APP\control.txt" "still $i $tt" -NoNewline
    Start-Sleep -Milliseconds 2500
    $name = "{0}_{1}_{2}" -f $Tag, $i, ($f -replace '\.','')
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$S\gshot.ps1" $name | Out-Null
  }
}
Get-Content "$APP\status.txt" -ErrorAction SilentlyContinue
Get-Process acs -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep 3
"done"
