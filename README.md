# GramCred

**Offline-first financial intelligence platform for rural micro-enterprises.**

GramCred is a Python and PySide6 Windows desktop application intended to bring
financial records, enterprise information, forecasting, explainable risk signals,
and portfolio analytics into one local-first workspace. Its design prioritizes
operation without a continuous internet connection and protection of locally
stored business data.

> **Development status:** GramCred is under active development. Manual Windows
> visual/accessibility QA and Authenticode signing remain pending. It is not yet
> presented as a production-ready public release. See the
> [V1 release and QA checklist](docs/26_V1_RELEASE_NOTES_AND_QA.md).

## Project goals

- Keep core workflows usable when internet connectivity is unavailable.
- Provide structured enterprise and financial record management.
- Surface forecasts and explainable risk indicators to support decision-making.
- Protect locally stored records with an encrypted data-at-rest design.
- Maintain a modular, testable Python codebase.

## Current capabilities

The current codebase includes the following application areas:

- Dashboard and enterprise management.
- Financial records and CSV import workflows.
- Forecasting and risk screens.
- Reports, document management, administration, and settings.
- Encrypted application startup, authentication, recovery-key flow, and opt-in
  legacy-data migration.
- Local encrypted storage and supporting security/diagnostic infrastructure.

Feature implementation does not imply that every workflow has completed manual
Windows acceptance testing. Refer to the QA checklist for verified and pending
items.

## Technology

- **Language:** Python 3.12+
- **Desktop UI:** PySide6 / Qt
- **Persistence:** SQLite with an application-managed encrypted vault
- **Security components:** AES-256-GCM, Argon2id, Windows DPAPI, recovery-key
  support, and Ed25519-related infrastructure
- **Quality tooling:** pytest, pytest-qt, pytest-cov, Ruff, and mypy
- **Packaging:** PyInstaller and an Inno Setup installer workflow

## Architecture

GramCred follows a modular-monolith structure with hexagonal (ports and
adapters) boundaries:

```text
Presentation
  PySide6 UI, design system, encrypted startup flow
        |
Application services
  Authentication, enterprise, finance, forecasting, risk, analytics, sync
        |
Domain
  Entities, value objects, RBAC, ports
        |
Infrastructure adapters
  Encrypted vault, Windows DPAPI, recovery key, backups,
  document vault, log redaction, diagnostics
```

The domain layer is intended to remain independent of UI and infrastructure
frameworks. Adapters implement the ports required by application services.

## Getting started (development)

### Requirements

- Windows 10 or Windows 11 is the primary desktop target.
- Python 3.12 or newer.
- Git.
- A virtual environment.

Clone the repository and create an environment:

```powershell
git clone https://github.com/Pranjal1-1/GramCred.git
cd GramCred

py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Run the application from the source checkout:

```powershell
$env:PYTHONPATH = "src"
python -m gramcred
```

If PowerShell blocks activation, run the environment's Python directly:

```powershell
.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:PYTHONPATH = "src"
.venv\Scripts\python.exe -m gramcred
```

## Development checks

Run the automated test suite and static checks:

```powershell
pytest --cov=gramcred
ruff check src tests
mypy src tests
```

For headless Qt test execution:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
pytest
```

## Windows packaging

The repository includes a PyInstaller specification and a Windows build script:

```powershell
.\packaging\build_windows.ps1
```

The script runs tests and static checks by default, builds the Windows bundle,
checks for forbidden user-data/secret files in the output, and can compile an
Inno Setup installer when the compiler is installed.

**Important:** The build script explicitly treats its output as unsigned.
Authenticode signing with a valid certificate is required before public
distribution. A successful local bundle build alone is not a release approval.

## Security and data protection

GramCred is designed to protect local business records. The repository
documents its data-at-rest design in
[docs/25_DATA_AT_REST_ENCRYPTION.md](docs/25_DATA_AT_REST_ENCRYPTION.md).

Important operational considerations:

- Keep recovery material secure and separate from the computer.
- Losing both access to the Windows DPAPI-protected key material and the
  recovery key can make encrypted data permanently unrecoverable.
- Decrypted database pages may exist in process memory while the application
  is running.
- Do not commit real business records, databases, recovery keys, credentials,
  certificates, or environment files.

This project is not a substitute for independent security review or a tested
backup and recovery policy.

## Release readiness

Before a public V1 release, complete the items in
[docs/26_V1_RELEASE_NOTES_AND_QA.md](docs/26_V1_RELEASE_NOTES_AND_QA.md),
including manual Windows 10/11 visual and accessibility QA, high-DPI checks,
restart/data-durability checks, packaging verification, and Authenticode
signing.

No downloadable release is published yet.

## Contributing

Issues and pull requests are welcome. Before opening a pull request:

1. Describe the problem and the intended change.
2. Add or update tests for behavior changes.
3. Run pytest, Ruff, and mypy locally.
4. Never include real user data, secrets, keys, or unsigned binaries.
5. Document security-sensitive or data-format changes.

Please use GitHub Issues for bugs and focused feature proposals.

## Documentation

The `docs/` directory contains the engineering specification and implementation
history. Useful starting points include:

- [Architecture decisions](docs/21_DECISIONS.md)
- [Data-at-rest encryption](docs/25_DATA_AT_REST_ENCRYPTION.md)
- [V1 release notes and Windows QA checklist](docs/26_V1_RELEASE_NOTES_AND_QA.md)

## Licence

GramCred is distributed under the [MIT License](LICENSE).
