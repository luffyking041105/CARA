# Installs CARA as a desktop app on this laptop: builds the interface and creates "CARA" shortcuts on the Desktop and
# in the Start menu. Double-clicking CARA starts everything (desktop\cara_app.py) and opens CARA in its own window.
# Run from the repository folder:   powershell -ExecutionPolicy Bypass -File desktop\install.ps1
# Remove again with:                powershell -ExecutionPolicy Bypass -File desktop\uninstall.ps1
$ErrorActionPreference = 'Stop'
$desktopDir = $PSScriptRoot
$root = Split-Path -Parent $desktopDir

Write-Host 'Checking Python...'
$py = (Get-Command python -ErrorAction Stop).Source
$pyw = Join-Path (Split-Path $py) 'pythonw.exe'
if (-not (Test-Path $pyw)) { throw "pythonw.exe was not found next to $py" }

Write-Host 'Building the CARA interface (frontend\dist)...'
Push-Location (Join-Path $root 'frontend')
try {
    if (-not (Test-Path 'node_modules')) { npm ci; if ($LASTEXITCODE -ne 0) { throw 'npm ci failed' } }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'npm run build failed' }
} finally { Pop-Location }

Write-Host 'Drawing the app icon...'
& $py (Join-Path $desktopDir 'make_icon.py')
if ($LASTEXITCODE -ne 0) { throw 'make_icon.py failed (is Pillow installed? pip install pillow)' }

$shell = New-Object -ComObject WScript.Shell
$places = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'))
foreach ($dir in $places) {
    $lnk = $shell.CreateShortcut((Join-Path $dir 'CARA.lnk'))
    $lnk.TargetPath = $pyw
    $lnk.Arguments = '"' + (Join-Path $desktopDir 'cara_app.py') + '"'
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = (Join-Path $desktopDir 'cara.ico')
    $lnk.Description = 'CARA - your driving co-pilot'
    $lnk.Save()
    Write-Host "Shortcut created: $dir\CARA.lnk"
}
Write-Host ''
Write-Host 'Done. Double-click "CARA" on the Desktop (or search CARA in the Start menu).'
Write-Host 'The first time, Edge asks to use the microphone: choose Allow.'
