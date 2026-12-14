# Builds the CARA Windows installer (installer\output\CARA-Setup-<version>.exe).
#
# What goes inside: a private copy of Python 3.12 (the official "embeddable" build from python.org) with every
# package CARA needs, the backend, the trained models, the processed datasets, the built interface and the desktop
# launcher. The person installing CARA needs nothing else except Microsoft Edge (part of Windows) and, for the voice
# chat, Ollama (the installer offers to install it).
#
# Needs on THIS computer: Python 3.12.8, Node.js (npm), Inno Setup 6, internet (python.org + PyPI), and the trained
# models in ml\models (python ml\run_training_pipeline.py). backend\.env is copied in only with -IncludeKeys.
#
#   powershell -ExecutionPolicy Bypass -File installer\build_installer.ps1 -IncludeKeys
param(
    [string]$Version = "1.0.0",
    [switch]$IncludeKeys
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Build = Join-Path $PSScriptRoot "build"
$App = Join-Path $Build "app"
$PyVersion = "3.12.8"

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Invoke-Checked([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe failed with exit code $LASTEXITCODE" }
}

# ---------------------------------------------------------------- checks
Step "Checking tools"
$py = (Get-Command python -ErrorAction Stop).Source
$v = (& $py -c "import platform; print(platform.python_version())").Trim()
if ($v -ne $PyVersion) { throw "Python $PyVersion is needed to build (found $v): package wheels must match the bundled Python." }
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found (winget install JRSoftware.InnoSetup)." }
$models = Get-ChildItem (Join-Path $Root "ml\models") -Recurse -Include *.joblib, *.keras
if ($models.Count -lt 19) { throw "Only $($models.Count) model files in ml\models: run python ml\run_training_pipeline.py first." }
if ($IncludeKeys -and -not (Test-Path (Join-Path $Root "backend\.env"))) { throw "-IncludeKeys given but backend\.env does not exist." }

if (Test-Path $Build) { Remove-Item $Build -Recurse -Force }
New-Item -ItemType Directory -Force $App | Out-Null

# ---------------------------------------------------------------- interface
Step "Building the interface (npm run build)"
Push-Location (Join-Path $Root "frontend")
try { Invoke-Checked "npm.cmd" @("run", "build") } finally { Pop-Location }

# ---------------------------------------------------------------- private Python
Step "Downloading embeddable Python $PyVersion"
$zip = Join-Path $Build "python-embed.zip"
Invoke-WebRequest "https://www.python.org/ftp/python/$PyVersion/python-$PyVersion-embed-amd64.zip" -OutFile $zip
$PyDir = Join-Path $App "python"
Expand-Archive $zip -DestinationPath $PyDir
Remove-Item $zip
# Let the embedded Python find its site-packages and the standard "import site" behaviour.
Set-Content (Join-Path $PyDir "python312._pth") -Encoding ascii -Value @("python312.zip", ".", "Lib\site-packages", "import site")

Step "Installing CARA's Python packages into the private Python (this takes a few minutes)"
$Site = Join-Path $PyDir "Lib\site-packages"
Invoke-Checked $py @("-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                     "--target", $Site, "-r", (Join-Path $Root "backend\requirements.txt"),
                     "-r", (Join-Path $Root "ml\requirements.txt"))

Step "Adding tkinter (start-up window) from the local Python $PyVersion"
$SysPy = Split-Path -Parent $py
Copy-Item (Join-Path $SysPy "Lib\tkinter") (Join-Path $PyDir "Lib\tkinter") -Recurse
foreach ($f in "_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "zlib1.dll") { Copy-Item (Join-Path $SysPy "DLLs\$f") $PyDir }
Copy-Item (Join-Path $SysPy "tcl") (Join-Path $PyDir "tcl") -Recurse
Set-Content (Join-Path $PyDir "python312._pth") -Encoding ascii -Value @("python312.zip", ".", "Lib", "Lib\site-packages", "import site")

# ---------------------------------------------------------------- CARA files
Step "Copying CARA"
$exclude = @("__pycache__", "tests", ".pytest_cache")
function Copy-Tree($from, $to) {
    robocopy (Join-Path $Root $from) (Join-Path $App $to) /E /NFL /NDL /NJH /NJS /NP /XD @exclude /XF "*.pyc" ".env" | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "copying $from failed" }
}
Copy-Tree "backend" "backend"
Copy-Tree "ml" "ml"
Copy-Tree "dataset\processed" "dataset\processed"
Copy-Tree "frontend\dist" "frontend\dist"
New-Item -ItemType Directory -Force (Join-Path $App "desktop") | Out-Null
Copy-Item (Join-Path $Root "desktop\cara_app.py"), (Join-Path $Root "desktop\cara.ico") (Join-Path $App "desktop")
Copy-Item (Join-Path $PSScriptRoot "install_ollama.ps1") $App
Copy-Item (Join-Path $Root "README.md") $App
if ($IncludeKeys) {
    Copy-Item (Join-Path $Root "backend\.env") (Join-Path $App "backend\.env")
    Write-Host "backend\.env INCLUDED: do not share this installer publicly." -ForegroundColor Yellow
} else {
    Copy-Item (Join-Path $Root "backend\.env.example") (Join-Path $App "backend\.env.example")
}

Step "Checking the packaged CARA starts its engine"
$env:PYTHONDONTWRITEBYTECODE = "1"
Invoke-Checked (Join-Path $PyDir "python.exe") @("-c",
    "import sys; sys.path.insert(0, r'$App\backend'); import tkinter, tensorflow, xgboost, sklearn; from app.main import app; print('packaged backend imports OK')")

# ---------------------------------------------------------------- installer
Step "Compiling the installer (Inno Setup)"
Invoke-Checked $iscc @("/Qp", "/DAppVersion=$Version", "/DSourceDir=$App", "/O$(Join-Path $PSScriptRoot 'output')",
                       (Join-Path $PSScriptRoot "cara.iss"))
Get-ChildItem (Join-Path $PSScriptRoot "output") | Select-Object Name, @{n = "MB"; e = { [math]::Round($_.Length / 1MB) } }
