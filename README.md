# GramCred

**Offline-first financial intelligence platform for rural micro-enterprises.**

GramCred connects enterprise data, immutable financial records, market prices,
weather, and crop information into forecasts, explainable risk signals,
portfolio analytics, encrypted sync-ready records, and a PySide6 Windows desktop
application — all working without internet connectivity.

## Quick Start

```powershell
# Activate virtual environment
.venv\Scripts\activate

# Run the encrypted desktop application (using src layout)
$env:PYTHONPATH = "src"
python -m gramcred

# Run full test suite with coverage
pytest --cov=gramcred

# Lint and type-check
ruff check src tests
mypy src tests

# Build Windows bundle (requires PyInstaller; sign before release)
.\packaging\build_windows.ps1
```

## Architecture

GramCred uses a modular monolith with hexagonal (ports & adapters) architecture:

```text
Presentation (PySide6 + Design System + Encrypted Startup Flow)
    ↓
Application Services (Auth, Enterprise, Financial, Pipeline, Forecasting, Risk, Analytics, Sync)
    ↓
Domain (Entities, Value Objects, RBAC, Ports — zero framework dependencies)
    ↓
Infrastructure Adapters (AES-256-GCM GCENC001 Vault v10, Windows DPAPI + Recovery Key, Argon2id, Ed25519, Encrypted Backups & Document Vault, Log Redaction, Diagnostics)
```

## V1 Readiness Status

- **Encrypted application startup:** Implemented & headless-tested (`app.py` + `RecoveryKeyDialog` + opt-in legacy migration + `EncryptedDatabaseVault` + `LoginDialog`).
- **Core financial, AI, Documents, CSV Import & Settings screens:** Implemented (`Dashboard`, `Enterprises`, `Financials` + CSV Import, `Forecasting`, `Risk`, `Reports`, `Documents`, `Administration`, `Settings`).
- **Manual Windows visual QA:** Pending on an interactive Windows desktop (see [docs/26_V1_RELEASE_NOTES_AND_QA.md](docs/26_V1_RELEASE_NOTES_AND_QA.md)).
- **Installer & release prep:** `packaging/gramcred.spec` and `packaging/build_windows.ps1` ready; Authenticode code signing required before public release.

## Documentation

See `docs/` for the full engineering specification, `docs/21_DECISIONS.md` (ADR-001 through ADR-025), `docs/25_DATA_AT_REST_ENCRYPTION.md`, and `docs/26_V1_RELEASE_NOTES_AND_QA.md`.
