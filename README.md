# GramCred

**Offline-first financial intelligence platform for rural micro-enterprises.**

GramCred connects enterprise data, immutable financial records, market prices,
weather, and crop information into forecasts, explainable risk signals,
portfolio analytics, and encrypted sync-ready records — all working without
internet connectivity.

## Quick Start

```powershell
# Activate virtual environment
.venv\Scripts\activate

# Run the application (using src layout)
$env:PYTHONPATH = "src"
python -m gramcred

# Run full test suite with coverage
pytest --cov=gramcred

# Lint and type-check
ruff check src tests
mypy src tests
```

## Architecture

GramCred uses a modular monolith with hexagonal (ports & adapters) architecture:

```text
Presentation (PySide6 + Design System)
    ↓
Application Services (Auth, Enterprise, Financial, Pipeline, Forecasting, Risk, Analytics, Sync)
    ↓
Domain (Entities, Value Objects, RBAC, Ports — zero framework dependencies)
    ↓
Infrastructure Adapters (SQLite WAL v10, Windows DPAPI, Argon2id, Ed25519, AES-256-GCM, Local Blob Store, Online Backup, Diagnostics)
```

## Implementation Status

- **Stages 0–5:** Documentation/ADRs, Python src-layout, config, structured logging, PySide6 shell + light/dark design system, local SQLite v1–v4, Windows DPAPI secret storage, online backup/restore, Argon2id/Ed25519/RBAC/session auth, enterprise management + immutable revision history + document vault foundation + `EnterprisesPage`.
- **Stages 6–12:** Append-only minor-unit financial ledger + loans + CSV import/QA (v5), synthetic generators + offline-first connector ports + versioned feature datasets (v6), pluggable forecasting + baseline + holdout backtesting (v7), explainable rule/hybrid risk engine (v8), snapshot-reproducible portfolio analytics & CSV/JSON exports (v9), AES-256-GCM encrypted sync outbox + conflict preservation (v10), and secret-free support diagnostics + E2E hardening test.
- **Remaining for V1 Release (Stage 13):** Signed Windows installer packaging, live high-DPI visual QA, optional full-DB SQLCipher encryption evaluation, full UI screens for financials/forecasting/risk/analytics/login/conflicts, and cloud sync API backend matching `docs/15_API_AND_CLOUD_CONTRACT.md`.

## Documentation

See `docs/` for the engineering specification and `docs/21_DECISIONS.md` (ADR-001 through ADR-022).
