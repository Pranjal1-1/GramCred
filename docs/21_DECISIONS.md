# Architecture Decision Records

Use this file for decisions that materially affect architecture.

## ADR-001 — Offline-first

Status: Accepted

Context:
The application must remain useful where internet connectivity is unreliable.

Decision:
Local storage is the primary working store. Cloud is used for synchronization and encrypted backup.

Consequences:
More complex sync/conflict handling, but much better reliability.

## ADR-002 — Modular monolith first

Status: Accepted

Context:
Microservices add operational complexity before they are needed.

Decision:
Use modular/clean architecture in the desktop application and keep cloud services separated by clear contracts.

Consequences:
Simpler development now; future cloud extraction remains possible.

## ADR-003 — Native-feeling Windows UI

Status: Accepted

Decision:
Use PySide6 with a custom GramCred design system.

## ADR-004 — Financial history is not silently overwritten

Status: Accepted

Decision:
Use correction/reversal/history mechanisms and audit events.

## ADR-005 — Client-side encryption for sensitive cloud content

Status: Accepted in principle

Decision:
Sensitive financial content should be encrypted before cloud storage when E2EE is enabled.

Implementation details must be reviewed and tested before production.

## ADR-006 — No microservices for V1

Status: Accepted

Decision:
Do not introduce distributed services merely for architectural fashion.

## ADR-007 — AI is decision support

Status: Accepted

Decision:
AI predictions and recommendations do not automatically make high-impact financial decisions.

## ADR-008 — Python src-layout with modular monolith packages

Status: Accepted

Decision:
Place all application code under `src/gramcred/` separated into `domain`, `application`, `infrastructure`, and `presentation` packages. Configure pytest with `pythonpath = ["src"]` so tests run cleanly in isolated environments.

## ADR-009 — Structured logging with structlog

Status: Accepted

Decision:
Use `structlog` backed by standard-library logging with rotating file handlers (`RotatingFileHandler`). Console output uses human-readable rendering; file output respects `LoggingConfig.json_format` (JSON lines by default) for diagnostics and future correlation-ID tracing.

## ADR-010 — Local SQLite engine with WAL mode

Status: Accepted

Decision:
Use SQLite with `WAL` journal mode, enforced foreign keys (`PRAGMA foreign_keys = ON`), configurable `busy_timeout`, `sqlite3.Row`, and a versioned `schema_version` table for sequential migrations.

## ADR-011 — Pydantic validated configuration

Status: Accepted

Decision:
Use Pydantic `BaseModel` schemas (`AppConfig`, `DatabaseConfig`, `LoggingConfig`, `UIConfig`) with platform-appropriate data directories (`%LOCALAPPDATA%\GramCred` on Windows) and no secrets stored in configuration models.

## ADR-012 — Reference catalog for optional external public APIs

Status: Accepted (for Stage 7+ external connectors only)

Context:
The user requested using `https://github.com/public-apis/public-apis` as a reference when external APIs are needed during development.

Decision:
Evaluate candidate external APIs (e.g., weather, commodity/currency feeds) from `https://github.com/public-apis/public-apis` when implementing Stage 7 data pipeline connectors behind domain port interfaces. Core workflows MUST remain strictly offline-first (ADR-001), with no runtime dependency on external APIs in Milestone 1 or core financial paths.

Consequences:
External APIs remain optional, replaceable adapters with caching, retries, and graceful offline degradation.

## ADR-013 — Stage 3 local persistence, DPAPI secret storage, and online SQLite backups

Status: Accepted

Context:
Stage 3 requires durable local persistence, atomic schema migrations, OS-protected secret storage, and crash-safe backup/restore before implementing Identity (Stage 4) or Enterprise Management (Stage 5).

Decision:
- Use ULIDs (`python-ulid`) for offline-safe primary keys and canonical UTC ISO-8601 (`Z`) timestamps.
- Execute versioned schema migrations atomically using explicit `BEGIN`/`COMMIT`/`ROLLBACK` transactions (avoiding `executescript()` implicit commits). Migration v2 adds `system_settings`, append-only `audit_events` (enforced via `BEFORE UPDATE`/`BEFORE DELETE` triggers), and `backups`.
- Implement OS secret storage on Windows via native DPAPI (`crypt32.CryptProtectData`/`CryptUnprotectData`) with `CRYPTPROTECT_UI_FORBIDDEN`, strict name validation, SHA-256 blob filenames, and atomic temp-file writes. Never silently downgrade to plaintext storage on unsupported platforms.
- Implement online backups via SQLite's `Connection.backup()` API with SHA-256 checksums, sidecar files, pre-restore verification, automatic pre-restore safety snapshots, and post-restore integrity checks.

Consequences:
Stage 3 local SQLite databases and backup snapshots are **integrity-verified but not yet encrypted at rest** (`BackupRecord.encrypted == False`). Full database/backup encryption with the envelope key hierarchy will be added and verified before production release per `docs/04_DATA_AND_DATABASE_DESIGN.md`.

---

Add new ADRs as the project evolves.
