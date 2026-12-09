# Removes the CARA shortcuts. Add -RemoveData to also delete CARA's window profile (saved sign-in, microphone
# permission) and logs in %LOCALAPPDATA%\CARA. The project folder itself is never touched.
param([switch]$RemoveData)
$places = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))
foreach ($dir in $places) {
    $lnk = Join-Path $dir 'CARA.lnk'
    if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host "Removed $lnk" }
}
if ($RemoveData) {
    $data = Join-Path $env:LOCALAPPDATA 'CARA'
    if (Test-Path $data) { Remove-Item $data -Recurse -Force; Write-Host "Removed $data" }
}
