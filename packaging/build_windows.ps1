# Reproducible Windows build script for GramCred V1
# NOTE: Public release builds MUST be Authenticode code-signed with a valid certificate
# before distribution (docs/07_SECURITY_ARCHITECTURE.md, docs/24_RELEASE_CHECKLIST.md).

$ErrorActionPreference = "Stop"

Write-Host "==> Running verification checks..."
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\ruff.exe check src tests
.venv\Scripts\mypy.exe src tests

Write-Host "==> Checking PyInstaller availability..."
if (-not (Test-Path ".venv\Scripts\pyinstaller.exe")) {
    Write-Error "PyInstaller is not installed in .venv. Install with: uv pip install --python .venv\Scripts\python.exe pyinstaller"
}

Write-Host "==> Building Windows bundle..."
.venv\Scripts\pyinstaller.exe --clean --noconfirm packaging\gramcred.spec

Write-Host "==> Generating SHA-256 manifest..."
$exePath = "dist\GramCred\GramCred.exe"
if (Test-Path $exePath) {
    $hash = (Get-FileHash -Algorithm SHA256 $exePath).Hash.ToLowerInvariant()
    "$hash  GramCred.exe" | Set-Content -Encoding UTF8 "dist\GramCred\GramCred.exe.sha256"
    Write-Host "Built $exePath (SHA-256: $hash)"
    Write-Host "NEXT: Sign $exePath with signtool.exe before creating/shipping installer."
} else {
    Write-Error "Expected output not found: $exePath"
}
