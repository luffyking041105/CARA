# Run by the CARA installer when "Install Ollama and download Llama 3" is ticked.
# Installs Ollama (from the official winget package) if it is missing, then downloads the llama3:8b model.
$ErrorActionPreference = "Continue"
$Host.UI.RawUI.WindowTitle = "CARA: installing Ollama and Llama 3"
Write-Host "CARA voice chat uses Llama 3, run locally by Ollama."

function Find-Ollama {
    $c = Get-Command ollama -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    $p = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
    if (Test-Path $p) { return $p }
    return $null
}

$ollama = Find-Ollama
if (-not $ollama) {
    Write-Host "Installing Ollama..."
    winget install --id Ollama.Ollama -e --accept-package-agreements --accept-source-agreements
    $ollama = Find-Ollama
}
if (-not $ollama) {
    Write-Host "Ollama could not be installed automatically. Install it from https://ollama.com, then run: ollama pull llama3:8b" -ForegroundColor Yellow
    Write-Host "CARA still works without it (fixed wording instead of Llama 3)."
    Start-Sleep 15
    exit 0
}

# Make sure the Ollama service answers before pulling.
try { Invoke-WebRequest http://127.0.0.1:11434/api/tags -UseBasicParsing -TimeoutSec 3 | Out-Null }
catch { Start-Process $ollama -ArgumentList "serve" -WindowStyle Hidden; Start-Sleep 5 }

Write-Host "Downloading llama3:8b (about 4.7 GB)..."
& $ollama pull llama3:8b
if ($LASTEXITCODE -eq 0) { Write-Host "Llama 3 is ready." -ForegroundColor Green }
else { Write-Host "Download failed. Later, run: ollama pull llama3:8b" -ForegroundColor Yellow }
Start-Sleep 5
