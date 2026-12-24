# Reproducible Windows x64 build & installer script for GramCred.
# IMPORTANT: Public releases MUST be Authenticode code-signed with a valid OV/EV
# certificate before distribution. Never store certificates or passwords in Git.

param(
    [switch]$SkipTests,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"

if (-not $SkipTests) {
    Write-Host "==> Running verification suite (pytest, ruff, mypy)..."
    $env:QT_QPA_PLATFORM = "offscreen"
    .venv\Scripts\python.exe -m pytest -q
    .venv\Scripts\ruff.exe check src tests
    .venv\Scripts\mypy.exe src tests
}

Write-Host "==> Generating application icon..."
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe packaging\generate_icon.py

Write-Host "==> Checking PyInstaller availability..."
$pyinstaller = ".venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $pyinstaller)) {
    Write-Error "PyInstaller is not installed in .venv. Install with: uv pip install --python .venv\Scripts\python.exe pyinstaller"
}

Write-Host "==> Building Windows x64 PyInstaller bundle..."
& $pyinstaller --clean --noconfirm packaging\gramcred.spec

$exePath = "dist\GramCred\GramCred.exe"
if (-not (Test-Path $exePath)) {
    Write-Error "Expected executable not found: $exePath"
}

$exeHash = (Get-FileHash -Algorithm SHA256 $exePath).Hash.ToLowerInvariant()
"$exeHash  GramCred.exe" | Set-Content -Encoding UTF8 "dist\GramCred\GramCred.exe.sha256"
Write-Host "Built $exePath (SHA-256: $exeHash)"

# Safety check: fail build if any plaintext DB, key, or env file slipped into dist\GramCred.
$forbidden = Get-ChildItem -Path "dist\GramCred" -Recurse -Include "*.db", "*.db.enc", "*.gcbackup", "keyring.json", "*.dpapi", ".env"
if ($forbidden) {
    Write-Error "Forbidden user/secret files found inside dist\GramCred: $($forbidden.FullName -join ', ')"
}

if (-not $SkipInstaller) {
    Write-Host "==> Checking Inno Setup compiler (ISCC.exe)..."
    $isccCmd = Get-Command iscc -ErrorAction SilentlyContinue
    $isccPaths = @(
        "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe"
    )
    $iscc = if ($isccCmd) { $isccCmd.Source } else { $isccPaths | Where-Object { Test-Path $_ } | Select-Object -First 1 }
    if (-not $iscc) {
        Write-Warning "Inno Setup 6 (ISCC.exe) not found. Install with: winget install JRSoftware.InnoSetup"
        Write-Host "Skipping installer compilation. PyInstaller bundle is ready at dist\GramCred\."
        exit 0
    }

    Write-Host "==> Compiling Windows installer via $iscc..."
    & $iscc "packaging\gramcred.iss"

    $installer = Get-ChildItem -Path "dist\installer" -Filter "GramCred-Setup-*.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($installer) {
        $instHash = (Get-FileHash -Algorithm SHA256 $installer.FullName).Hash.ToLowerInvariant()
        "$instHash  $($installer.Name)" | Set-Content -Encoding UTF8 "$($installer.FullName).sha256"
        Write-Host "Built installer: $($installer.FullName) (SHA-256: $instHash)"
        Write-Host "NOTE: UNSIGNED BUILD. Sign with signtool.exe before public distribution."
    } else {
        Write-Error "Installer executable was not produced under dist\installer."
    }
}
