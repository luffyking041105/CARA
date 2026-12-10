# CARA one-step setup for a new Windows laptop.
#
#   ON THE OLD LAPTOP (the one where CARA already works), pack what GitHub does not have:
#       powershell -ExecutionPolicy Bypass -File desktop\setup.ps1 -Pack
#     -> makes CARA-transfer.zip on the Desktop: the trained models (ml\models, ~470 MB) and backend\.env (your keys).
#        The zip holds your Supabase and YouTube keys: move it by USB stick or a private cloud folder, never GitHub or
#        e-mail, and delete it once the new laptop works.
#
#   ON THE NEW LAPTOP, after downloading the project (git clone https://github.com/luffyking041105/CARA.git):
#       powershell -ExecutionPolicy Bypass -File desktop\setup.ps1
#     (or add  -Transfer D:\CARA-transfer.zip  if the zip is not on the Desktop or in Downloads)
#     It checks each piece and ASKS before installing anything:
#       1. Python 3.12, Node.js, Ollama (installed with winget, Windows' own installer) and Microsoft Edge
#       2. the Python libraries CARA needs (exact versions, so the saved models load)
#       3. the trained models and backend\.env (unpacked from CARA-transfer.zip)
#       4. the Llama 3 model for CARA's chat (ollama pull llama3:8b, about 4.7 GB)
#       5. the CARA Desktop and Start-menu shortcuts (desktop\install.ps1)
#     Running it again is safe: what is already there is skipped.
param(
    [switch]$Pack,
    [string]$Transfer = '',
    [string]$Out = ''          # -Pack only: where to write the zip (default: the Desktop)
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$models = Join-Path $root 'ml\models'
$envFile = Join-Path $root 'backend\.env'
$llm = 'llama3:8b'

# The model files the CARA backend loads (not in git: too big for GitHub).
$modelFiles = @(
    'cara_drv_stress_rf_v1\model.joblib',
    'cara_drv_wellness_rf_v1\model.joblib',
    'cara_veh_battery_soh_lstm_v1\model_seed0.keras',
    'cara_veh_battery_soh_lstm_v1\model_seed1.keras',
    'cara_veh_battery_soh_lstm_v1\model_seed2.keras',
    'cara_veh_battery_soh_lstm_v1\model_seed3.keras',
    'cara_veh_battery_soh_lstm_v1\model_seed4.keras',
    'cara_veh_battery_soh_rf_v1\model.joblib',
    'cara_veh_battery_soh_xgb_v1\model.joblib',
    'cara_veh_brake_health_rf_v1\model.joblib',
    'cara_veh_brake_health_xgb_v1\model.joblib',
    'cara_veh_engine_rul_lstm_v1\model.keras',
    'cara_veh_engine_rul_rf_v1\model.joblib',
    'cara_veh_engine_rul_rf_v1\regime_normaliser.joblib',
    'cara_veh_engine_rul_xgb_v1\model.joblib',
    'cara_veh_engine_rul_xgb_v1\regime_normaliser.joblib',
    'cara_veh_machine_failure_clf_rf_v1\model.joblib',
    'cara_veh_tire_health_rf_v1\model.joblib',
    'cara_veh_tire_health_xgb_v1\model.joblib'
)

function Write-Step([string]$text) { Write-Host ''; Write-Host "== $text" -ForegroundColor Cyan }
function Write-Ok([string]$text) { Write-Host "   OK   $text" -ForegroundColor Green }
function Write-Warn([string]$text) { Write-Host "   !!   $text" -ForegroundColor Yellow }
function Confirm-Step([string]$question) {
    $a = Read-Host "   $question [y/n]"
    return ($a -match '^(y|yes)$')
}
function Update-SessionPath {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
# Runs a program and returns its output, ignoring its error messages (in Windows PowerShell 5.1 a program writing to
# stderr would otherwise stop the script). $LASTEXITCODE still tells whether it worked.
function Invoke-Quiet([scriptblock]$block) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try { return (& $block 2>$null) } finally { $ErrorActionPreference = $old }
}
function Get-MissingModels { return @($modelFiles | Where-Object { -not (Test-Path (Join-Path $models $_)) }) }

# ------------------------------------------------------------------------------------------------ pack (old laptop)
if ($Pack) {
    Write-Step 'Packing the models and backend\.env for the new laptop'
    $missing = Get-MissingModels
    if ($missing.Count -gt 0) { throw "These model files are missing here, so they cannot be packed: $($missing -join ', ')" }
    if (-not (Test-Path $envFile)) { throw 'backend\.env is missing on this laptop.' }
    $stage = Join-Path ([IO.Path]::GetTempPath()) ('cara-transfer-' + [Guid]::NewGuid().ToString('N'))
    try {
        foreach ($f in $modelFiles) {
            $dest = Join-Path $stage (Join-Path 'ml\models' $f)
            New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
            Copy-Item (Join-Path $models $f) $dest
        }
        New-Item -ItemType Directory -Force (Join-Path $stage 'backend') | Out-Null
        Copy-Item $envFile (Join-Path $stage 'backend\.env')
        $zip = if ($Out) { $Out } else { Join-Path ([Environment]::GetFolderPath('Desktop')) 'CARA-transfer.zip' }
        if (Test-Path $zip) { Remove-Item $zip -Force -Confirm:$false }
        Write-Host '   Compressing (this takes a minute)...'
        Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip
    } finally {
        if (Test-Path $stage) { Remove-Item $stage -Recurse -Force -Confirm:$false }
    }
    $mb = [Math]::Round((Get-Item $zip).Length / 1MB)
    Write-Ok "Made $zip ($mb MB)"
    Write-Warn 'It contains your Supabase and YouTube keys. Move it by USB stick or a private folder; never GitHub or e-mail.'
    Write-Host '   On the new laptop: put it on the Desktop or in Downloads, then run desktop\setup.ps1'
    exit 0
}

# ------------------------------------------------------------------------------------------------ setup (new laptop)
Write-Host 'CARA setup. Nothing is installed without asking you first.' -ForegroundColor Cyan
$problems = New-Object System.Collections.Generic.List[string]
$hasWinget = [bool](Get-Command winget -ErrorAction SilentlyContinue)

function Install-WithWinget([string]$name, [string]$id) {
    if (-not $hasWinget) {
        Write-Warn "winget is not available. Install $name yourself, then run this setup again."
        return $false
    }
    if (-not (Confirm-Step "$name is not installed. Install it now with winget?")) { return $false }
    winget install -e --id $id --accept-package-agreements --accept-source-agreements | Out-Host
    Update-SessionPath
    return $true
}

function Get-PythonVersion {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) { return $null }
    $v = Invoke-Quiet { python --version } | Out-String
    if ($v -match 'Python (\d+\.\d+)') { return $Matches[1] }
    return $null
}
# If another Python comes first on PATH, use Python 3.12 (found with the "py" launcher) for this setup; the CARA
# shortcut then points straight at it.
function Use-Python312 {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) { return }
    $exe = (Invoke-Quiet { py -3.12 -c "import sys; print(sys.executable)" } | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $exe -and (Test-Path $exe)) {
        $dir = Split-Path $exe
        $env:Path = "$dir;$dir\Scripts;$env:Path"
    }
}

# 1. programs ------------------------------------------------------------------------------------------------------
Write-Step '1/5  Programs: Python 3.12, Node.js, Ollama, Microsoft Edge'
$pyv = Get-PythonVersion
if ($pyv -ne '3.12') { Use-Python312; $pyv = Get-PythonVersion }
if ($pyv -ne '3.12') {
    if ($pyv) { Write-Warn "Python $pyv is installed, but CARA's saved models need Python 3.12." }
    if (Install-WithWinget 'Python 3.12' 'Python.Python.3.12') { Use-Python312; $pyv = Get-PythonVersion }
}
if ($pyv -eq '3.12') { Write-Ok 'Python 3.12' }
else {
    $problems.Add('Python 3.12 is missing (or another Python comes first on PATH). If you just installed it, close this window, open a new one and run the setup again.')
}

if (-not (Get-Command node -ErrorAction SilentlyContinue)) { Install-WithWinget 'Node.js (LTS)' 'OpenJS.NodeJS.LTS' | Out-Null }
if (Get-Command node -ErrorAction SilentlyContinue) { Write-Ok "Node.js $(node --version)" }
else { $problems.Add('Node.js is missing: it is needed to build the CARA interface.') }

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { Install-WithWinget 'Ollama (runs Llama 3 for CARA chat)' 'Ollama.Ollama' | Out-Null }
$hasOllama = [bool](Get-Command ollama -ErrorAction SilentlyContinue)
if ($hasOllama) { Write-Ok 'Ollama' }
else { $problems.Add('Ollama is missing: CARA still works, but chat replies use fixed templates instead of Llama 3.') }

$edge = @("${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe", "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if ($edge) { Write-Ok 'Microsoft Edge' } else { $problems.Add('Microsoft Edge was not found: CARA opens in Edge and listens with its speech recognition.') }

# 2. Python libraries ----------------------------------------------------------------------------------------------
Write-Step '2/5  Python libraries (backend\requirements.txt, exact versions)'
if ($pyv -eq '3.12') {
    $null = Invoke-Quiet { python -c "import fastapi, uvicorn, sklearn, xgboost, tensorflow, langchain_ollama, PIL" }
    if ($LASTEXITCODE -eq 0) { Write-Ok 'already installed' }
    elseif (Confirm-Step 'Install the Python libraries now? (about 1 GB, mostly TensorFlow)') {
        & python -m pip install --upgrade pip
        & python -m pip install -r (Join-Path $root 'backend\requirements.txt') pillow
        if ($LASTEXITCODE -eq 0) { Write-Ok 'installed' } else { $problems.Add('pip could not install the Python libraries (see the messages above).') }
    } else { $problems.Add('The Python libraries are not installed.') }
} else { Write-Warn 'skipped: needs Python 3.12 first' }

# 3. models and keys -----------------------------------------------------------------------------------------------
Write-Step '3/5  Trained models and backend\.env (from CARA-transfer.zip)'
$missing = Get-MissingModels
$needEnv = -not (Test-Path $envFile)
if ($missing.Count -gt 0 -or $needEnv) {
    if (-not $Transfer) {
        $Transfer = @(
            (Join-Path ([Environment]::GetFolderPath('Desktop')) 'CARA-transfer.zip'),
            (Join-Path $env:USERPROFILE 'Downloads\CARA-transfer.zip'),
            (Join-Path $root 'CARA-transfer.zip')
        ) | Where-Object { Test-Path $_ } | Select-Object -First 1
    }
    if ($Transfer -and (Test-Path $Transfer)) {
        Write-Host "   Found $Transfer"
        $tmp = Join-Path ([IO.Path]::GetTempPath()) ('cara-unpack-' + [Guid]::NewGuid().ToString('N'))
        try {
            Expand-Archive -Path $Transfer -DestinationPath $tmp
            foreach ($f in $missing) {
                $src = Join-Path $tmp (Join-Path 'ml\models' $f)
                if (Test-Path $src) {
                    $dest = Join-Path $models $f
                    New-Item -ItemType Directory -Force (Split-Path $dest) | Out-Null
                    Copy-Item $src $dest
                }
            }
            $srcEnv = Join-Path $tmp 'backend\.env'
            if ($needEnv -and (Test-Path $srcEnv)) { Copy-Item $srcEnv $envFile }
        } finally {
            if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force -Confirm:$false }
        }
    } else {
        Write-Warn 'CARA-transfer.zip was not found (Desktop, Downloads or the project folder).'
        Write-Host '   On the old laptop run:  powershell -ExecutionPolicy Bypass -File desktop\setup.ps1 -Pack'
        Write-Host '   and copy the zip here; or rebuild the models (python ml\run_training_pipeline.py, see README).'
    }
}
$missing = Get-MissingModels
if ($missing.Count -eq 0) { Write-Ok "all $($modelFiles.Count) model files" }
else { $problems.Add("$($missing.Count) model files are missing in ml\models: copy CARA-transfer.zip here and run the setup again.") }
if (Test-Path $envFile) {
    Write-Ok 'backend\.env'
} else {
    Copy-Item (Join-Path $root 'backend\.env.example') $envFile
    $problems.Add('backend\.env was made from the example but has no keys yet: fill in SUPABASE_URL, SUPABASE_SECRET_KEY and YOUTUBE_API_KEY (sign-in and YouTube need them).')
}

# 4. Llama 3 -------------------------------------------------------------------------------------------------------
Write-Step "4/5  Llama 3 for CARA's chat ($llm)"
if ($hasOllama) {
    $list = Invoke-Quiet { ollama list } | Out-String
    if ($list -match [regex]::Escape($llm)) { Write-Ok "$llm is downloaded" }
    elseif (Confirm-Step "Download $llm now? (about 4.7 GB)") {
        & ollama pull $llm
        if ($LASTEXITCODE -eq 0) { Write-Ok "$llm downloaded" } else { $problems.Add("ollama pull $llm failed (see above). Is the Ollama app running?") }
    } else { $problems.Add("$llm is not downloaded: chat replies use fixed templates until you run  ollama pull $llm") }
} else { Write-Warn 'skipped: needs Ollama' }

# 5. shortcuts -----------------------------------------------------------------------------------------------------
Write-Step '5/5  CARA app and shortcuts (desktop\install.ps1)'
if ($pyv -eq '3.12' -and (Get-Command node -ErrorAction SilentlyContinue)) {
    if (-not (Confirm-Step 'Build the CARA interface and create the Desktop and Start-menu shortcuts now?')) {
        $problems.Add('The CARA shortcuts were not created: run  powershell -ExecutionPolicy Bypass -File desktop\install.ps1')
    } else {
    try {
        & (Join-Path $PSScriptRoot 'install.ps1')
    } catch {
        $problems.Add("desktop\install.ps1 failed: $($_.Exception.Message)")
    }
    }
} else { Write-Warn 'skipped: needs Python 3.12 and Node.js' }

# summary ----------------------------------------------------------------------------------------------------------
Write-Host ''
if ($problems.Count -eq 0) {
    Write-Host 'All done. Double-click "CARA" on the Desktop and sign in with your CARA account.' -ForegroundColor Green
    Write-Host 'If you copied CARA-transfer.zip here, delete it now: it contains your keys.'
} else {
    Write-Host 'Setup finished, but some things still need you:' -ForegroundColor Yellow
    foreach ($p in $problems) { Write-Host "   - $p" -ForegroundColor Yellow }
    Write-Host 'Fix them and run this setup again; finished steps are skipped.'
}
