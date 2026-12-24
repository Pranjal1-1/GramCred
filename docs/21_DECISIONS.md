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

## ADR-014 — Stage 4 identity, Argon2id, Ed25519 device keys, and RBAC

Status: Accepted

Context:
Stage 4 requires a local/cloud-capable identity model, role-based authorization (FR-002), short-lived revocable sessions, device identity, pluggable MFA, and security auditing before Enterprise Management (Stage 5).

Decision:
- Adopt `argon2-cffi` (Argon2id) for password hashing with transparent rehashing when cost parameters increase, plus a dummy verification path to reduce username-enumeration timing leakage.
- Adopt `cryptography` (Ed25519) for client installation device key pairs. Private keys are persisted strictly inside `SecretStore` (Windows DPAPI in production); only public keys live in the `devices` table.
- Store only SHA-256 hashes of opaque access tokens (15 min TTL) and single-use rotating refresh tokens (7 day TTL) in Migration v3's `sessions` table.
- Implement non-permanent progressive login throttling tracked by both username and `device_id` (`login_attempts`) to defend against brute force and spraying without enabling permanent denial-of-service lockouts.
- Enforce the 7-role RBAC matrix from `docs/02_SRS.md` via `AuthService.require_permission()`, recording all logins, failures, throttles, denials, role changes, and device revocations in append-only `audit_events`.
- Keep MFA behind the pluggable `MfaProvider` port so local offline auth remains intact while cloud-capable TOTP/recovery providers can be wired cleanly.

Consequences:
Adds two vetted cryptography dependencies (`argon2-cffi`, `cryptography`). No home-grown cryptographic primitives are used.

## ADR-015 — Stage 5 enterprise management, immutable revisions, and document vault foundation

Status: Accepted

Context:
Stage 5 delivers complete enterprise management (FR-003), versioned history without silent overwrites (FR-025), officer assignments, and the documents foundation (FR-015) before financial management (Stage 6).

Decision:
- Store enterprises in Migration v4 (`enterprises`) with soft-archival (`status='archived'`, `archived_at`) instead of destructive deletion.
- Record every create, update, archive, and restore as an immutable snapshot in `enterprise_revisions`, protected by SQLite `BEFORE UPDATE`/`BEFORE DELETE` append-only triggers.
- Enforce optimistic concurrency (`expected_version`) on updates to prevent silent lost updates.
- Track officer assignments in `officer_assignments` using soft-unassign (`unassigned_at`) to preserve assignment history.
- Store document bytes via `LocalDocumentBlobStore` using validated ULID storage keys, root-relative containment checks, a 25 MiB size cap, atomic temp-file writes, sanitized display filenames, and SHA-256 verification on read.

Consequences:
Stage 5 document blobs are **SHA-256 verified but not yet encrypted at rest** (`DocumentRecord.encrypted == False`) until envelope vault encryption is implemented and tested.

## ADR-016 — Stage 6 minor-unit monetary arithmetic and append-only ledger

Status: Accepted

Context:
Stage 6 implements accounts, transactions, loans, CSV imports, and data quality checks (FR-004, FR-005, FR-025) while upholding ADR-004 (financial history is never silently overwritten).

Decision:
- Represent all monetary values as exact `Decimal` in memory and integer minor units (`amount_minor`, scale=2) in SQLite; reject binary floats, NaN/Inf, and excess fractional digits.
- Protect `transactions` with SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers (`transactions ledger is append-only`) and a unique partial index on non-empty `idempotency_key`.
- Implement edits exclusively via `reverse_transaction()` (linked `reversal_of_id`, prevents double reversals) and `correct_transaction()` (atomic reversal + linked replacement).
- Enforce `FINANCIAL_READ`, `FINANCIAL_WRITE`, `FINANCIAL_CORRECT`, and `FINANCIAL_IMPORT` RBAC permissions on every method.
- Implement CSV import preview/commit using stdlib `csv` with SHA-256 row fingerprints for in-file and cross-import deduplication, plus non-destructive data-quality checks.

Consequences:
Eliminates floating-point rounding drift and silent financial history tampering. XLSX import support remains behind future parser adapters to avoid adding heavy dependencies before needed.

## ADR-017 — Stage 7 reproducible data pipeline and offline-first connectors

Status: Accepted

Context:
Stage 7 delivers synthetic seasonal data (FR-006), external connector interfaces (FR-007), and versioned feature datasets (FR-008) ahead of Forecasting (Stage 8) and Risk (Stage 9).

Decision:
- Keep external weather, commodity, and crop APIs (referencing `public-apis` per ADR-012) strictly behind domain connector ports (`WeatherConnector`, `CommodityConnector`, `CropConnector`).
- Degrade gracefully on connector failure by returning `stale=True` and continuing with cached/local observations (ADR-001).
- Store observations idempotently in Migration v6 using unique natural keys (`INSERT OR IGNORE`).
- Fingerprint every generated monthly `FeatureDataset` with a canonical sorted-JSON SHA-256 hash (`content_sha256`) to guarantee reproducibility.

## ADR-018 — Stage 8 forecasting port, provenance, and baseline model

Status: Accepted

Context:
Stage 8 implements reproducible forecasting (FR-009) behind pluggable interfaces so Prophet/SARIMA can be added later without coupling domain/application code to heavy ML libraries.

Decision:
- Define `ForecastModel` and `ForecastRepository` ports with Migration v7 (`forecast_runs`, `forecasts`).
- Ship `MovingAverageForecastModel` as the zero-dependency offline baseline producing horizon points with residual-std uncertainty bands (`lower_bound_minor` / `upper_bound_minor`).
- Evaluate forecasts via strict time-aware holdout backtesting (`evaluate_backtest`) with MAE, RMSE, and MAPE.
- Record `dataset_id`, `dataset_sha256`, `model_name`, `model_version`, and advisory `data_quality_note` on every run (ADR-007).

## ADR-019 — Stage 9 explainable risk engine and advisory recommendations

Status: Accepted

Context:
Stage 9 implements risk scoring (FR-010), mandatory explanations (FR-011), and advisory recommendations (FR-012) while keeping human-in-the-loop control (ADR-007).

Decision:
- Implement deterministic rule-based scoring (`NEGATIVE_NET_CASH_FLOW`, `VOLATILE_CASH_FLOW`, `HIGH_DEBT_TO_INCOME`, `STALE_EXTERNAL_DATA`) with configurable `RiskThresholds`.
- Keep ML classifiers behind the pluggable `RiskClassifier` port (blending 60/40 rule/model when supplied).
- Persist every assessment, factor, and advisory disclaimer in Migration v8 (`risk_assessments`) and audit every evaluation in `audit_events`.

## ADR-020 — Stage 10 reproducible portfolio analytics and audited exports

Status: Accepted

Context:
Stage 10 delivers portfolio analytics (FR-013), snapshot-reproducible reports (NFR-008), and safe exports (FR-014).

Decision:
- Persist immutable portfolio report snapshots in Migration v9 (`reports`) with canonical sorted-JSON SHA-256 checksums (`content_sha256`).
- Enforce `REPORT_READ` / `REPORT_EXPORT` permissions and write atomic CSV/JSON exports strictly inside the configured export directory with audit trail entries (`report.exported`).

## ADR-021 — Stage 11 client-side AES-256-GCM sync outbox and conflict preservation

Status: Accepted

Context:
Stage 11 delivers offline-first encrypted synchronization primitives (FR-017, FR-018, ADR-001, ADR-005).

Decision:
- Encrypt queued sync payloads client-side with `AES-256-GCM` (`AesGcmEncryptor`, 96-bit random nonce, AAD bound to `event_id`), storing the 256-bit workspace key via `SecretStore` (Windows DPAPI in production).
- Persist outbox events and preserved conflicts in Migration v10 (`sync_events`, `sync_conflicts`).
- Apply bounded exponential backoff + jitter on failed pushes.
- Never silently overwrite conflicting records; preserve both encrypted local and remote payloads until explicitly resolved (`keep_local` | `accept_remote` | `merged`) and audited.

## ADR-022 — Stage 12 hardening, secret-free diagnostics, and V1 readiness

Status: Accepted

Context:
Stage 12 validates end-to-end integrity across all layers (Stages 1–11) and introduces support diagnostics required before V1 release hardening.

Decision:
- Provide `collect_diagnostics(conn)` returning schema health, integrity checks, foreign-key violation counts, and operational row counts only — strictly excluding passwords, tokens, cryptographic keys, and financial/enterprise payloads.
- Verify the complete offline pipeline (`v0 → v10` migrations, Auth, Enterprise, Financial, Data Pipeline, Forecasting, Risk, Analytics, Encrypted Sync, Online Backup) in a single end-to-end hardening test.

Consequences:
Remaining V1 release tasks outside headless code automation include signed Windows installer packaging (e.g., PyInstaller/Inno Setup + code signing), live desktop visual QA across light/dark/high-DPI displays, optional SQLCipher full-DB encryption evaluation, and cloud backend deployment matching `docs/15_API_AND_CLOUD_CONTRACT.md`.

## ADR-023 — Stage 13A complete data-at-rest encryption (envelope hierarchy + GCENC001 container)

Status: Accepted

Context:
Stage 13A requires encrypting local SQLite databases, backups, and document vault blobs with vetted cryptography, external keys, recovery keys, key rotation, safe zero-loss migration, and log redaction. Empirical testing showed `sqlcipher3-binary` has no Windows wheel for Python 3.14 (`cp314`).

Decision:
- Adopt an envelope key hierarchy in `data_dir/keys/keyring.json` (never inside SQLite): random 256-bit Root Key (`RK`) wrapped independently by Windows DPAPI (`dpapi_slot`) and a user-saved Recovery Key via Argon2id + AES-256-GCM (`recovery_slot`), completely decoupled from user login passwords.
- Derive domain-separated sub-keys (`db`, `backup`, `vault`, `sync`) per `key_id` using `HKDF-SHA256`.
- Define authenticated chunked container format `GCENC001` (`AES-256-GCM`, per-chunk 96-bit nonces, header-hash + chunk-index + final-flag AAD) for encrypted databases (`gramcred.db.enc`) and encrypted backups (`*.gcbackup`).
- Use SQLite `serialize()` / `deserialize()` with `:memory:` connections so zero plaintext DB or backup temp files touch disk during normal encrypted operation.
- Encrypt document vault blobs in memory with `AES-256-GCM` + `doc:<storage_key>` AAD before atomic write.
- Enforce a staged, checkpointed migration (`migration_state.json`) that verifies an encrypted safety backup and exact per-table row counts before renaming the original plaintext DB to `.legacy.bak`.
- Add a recursive `structlog` redaction processor (`redact_sensitive_fields`) to prevent secret or financial payload leakage into logs.

Consequences:
Confidentiality at rest is genuinely verified for closed databases, backups, document blobs, and sync payloads without custom crypto or unapproved Python downgrades. In-memory plaintext exposure while running and permanent unrecoverability if both DPAPI profile and Recovery Key are lost are documented explicitly in `docs/25_DATA_AT_REST_ENCRYPTION.md`.

## ADR-024 — Stage 13B full PySide6 UI wiring and Recovery Key onboarding gate

Status: Accepted

Context:
Stage 13B connects all core backend stages (3–13A) into cohesive, design-token-driven PySide6 pages and dialogs without leaking SQL or secret handling into presentation code.

Decision:
- Bundle live application services behind `AppServices` and attach them cleanly via `MainWindow.bind_services(services, actor)`.
- Implement `RecoveryKeyDialog` requiring explicit user acknowledgement before proceeding and `LoginDialog` supporting both sign-in and first-run Owner bootstrap.
- Replace placeholder pages for `Dashboard`, `Financials`, `Forecasting`, `Risk`, `Reports`, and `Administration` (diagnostics, encrypted backups, sync conflict resolution).
- Add RBAC-gated `FinancialService.list_transactions()` so `FinancialsPage` never touches private repository attributes.

## ADR-025 — Stage 13C encrypted startup wiring, Documents/CSV/Settings UI, and packaging prep

Status: Accepted

Context:
Stage 13C completes local V1 desktop readiness by making encrypted startup the default path in `app.py`, replacing the remaining core UI placeholders (`Documents`, `Settings`, CSV import), and preparing reproducible Windows packaging artifacts.

Decision:
- Make `app.py` initialize `SecretStore` (Windows DPAPI) and `KeyManager` with **no plaintext bypass**: show `RecoveryKeyDialog` **before** writing `keyring.json` so cancelling leaves zero partial state.
- Prompt explicitly (opt-in) before migrating any legacy plaintext `gramcred.db`, calling `recover_interrupted_migration()` first.
- Expose `AuthService.has_users()` and `build_services_for_connection()` so composition remains clean and testable.
- Replace `Documents` and `Settings` placeholders and add `_CsvImportDialog` inside `FinancialsPage`.
- Ship `packaging/gramcred.spec`, `packaging/build_windows.ps1`, and `docs/26_V1_RELEASE_NOTES_AND_QA.md`; manual Windows high-DPI/theme QA and Authenticode code signing remain explicit release gates.

## ADR-026 — Offline Knowledge Center and modular consent-gated AI Assistant

Status: Accepted

Context:
Both `Knowledge` and `AI Assistant` were disabled in the sidebar (`future=True`) and registered as `PlaceholderPage` widgets with no underlying domain, application, or persistence layers. Users need fully functional offline documentation and a modular AI Assistant that never fabricates figures, never sends financial data externally without explicit consent, and honestly reports model availability when no generative LLM is configured.

Decision:
- Enable `knowledge` and `ai` navigation in `Sidebar` and wire live `KnowledgePage` and `AiAssistantPage` via `AppServices` and `MainWindow.bind_services()`.
- Implement a 100% offline **Knowledge Center** (`KnowledgeCategory`, `KnowledgeArticle`, bundled local catalog covering all 6 required topic areas, `KnowledgeService`, 3-pane `KnowledgePage` with search, category navigation, article list, markdown reader, and related links).
- Introduce a modular `AiProvider` port and `AiProviderRegistry` supporting:
  1. `LocalGroundedExplainerProvider` — deterministic, 100% offline explainer grounded exclusively in authorized `AiContextBundle` facts and local Knowledge articles (explicitly labeled as rule-based, not a generative LLM).
  2. `UnconfiguredLocalModelProvider` — honest `UNAVAILABLE` slot for future local LLM runtimes (e.g., Ollama / llama.cpp).
  3. `CloudAiProviderStub` — future external cloud LLM slot enforcing `CloudAiConsentRequiredError` whenever `external_consent_granted=False`, and reporting unavailable until an endpoint/API key is configured.
- Add **Migration v11** (`ai_conversations`, `ai_messages`) for persistent conversation history strictly scoped by `(user_id, enterprise_id)` to prevent cross-user and cross-enterprise leakage.
- Gate every context scope behind existing RBAC permissions (`ENTERPRISE_READ`, `FINANCIAL_READ`, `FORECAST_READ`, `RISK_READ`, `REPORT_READ`) before loading any record; deny enterprise-scoped `REPORT` requests from reading portfolio-wide totals of other enterprises.
- Emit only non-sensitive metadata (`conversation_id`, `provider_id`, `scope`, `error_type`) to logs and audit records — never prompt text, responses, keys, passwords, or financial figures.
- Mark all assistant responses as **advisory only** requiring human review.

Consequences:
Knowledge Center and grounded offline AI explanations work immediately with zero internet access and full data protection. Open-ended conversational generative AI (local Ollama/llama.cpp or cloud APIs) remains intentionally unconfigured until a real model runtime or approved external provider is installed and explicitly consented to by the user.

## ADR-027 — Stage B Calm Precision Fintech design system and application shell

Status: Accepted

Context:
The Phase 1 visual UI audit captured live Light and Dark screenshots revealing 8 rendering/usability defects (unpainted Light Mode sidebar background, clipped TopBar buttons and invisible theme icon, white vertical table headers in Dark Mode, Dashboard vertical stretch void, `Verify _Save Copy` mnemonic bug, colored emoji sidebar icons, `"Ai"` / `"Admin"` breadcrumbs, and hardcoded light colors in Knowledge/AI pages), plus raw minor-unit integers and raw ISO timestamps leaking into UI text.

Decision:
- Establish the **Calm Precision Fintech** design tokens (`#0B6E8C` / `#38B2D6` deep slate-teal, neutral slate Light/Dark surfaces, semantic subtle tints, chart palette tokens, 4px spacing grid).
- Add a dependency-free SVG vector icon system (`icons.py` using `PySide6.QtSvg`) replacing emoji glyphs, sharp across 100%-200% Windows DPI scaling.
- Add centralized `formatters.py` (exact `Decimal` currency formatting, compact axis ticks, human dates/timestamps, file sizes, risk evidence minor-unit rewriting, user initials).
- Add reusable fintech components (`KpiCard`, `StatusBadge`, `SectionCard`, `RiskGaugeBar`, `Banner`, `ToastNotification`) and theme-aware `PySide6.QtCharts` wrappers (`IncomeExpenseBarChart`, `CashFlowLineChart`, `ForecastBandChart`, `RiskDonutChart`).
- Redesign `Sidebar` (grouped sections, collapsible 236px/64px rail, styled viewport, encryption footer), `TopBar` (proper display breadcrumbs, search pill, compact status badge, 34x34 theme toggle, user profile chip), `StatusBar`, `PageHeader`, `EmptyState`, and `MainWindow` toast/theme propagation.
- Polish `LoginDialog` and `RecoveryKeyDialog` (brand header, copy key button, password visibility toggle).
- Fix all 8 audit bugs without altering business logic, cryptography, auth, or RBAC.

Consequences:
GramCred now has a cohesive, high-contrast Light/Dark foundation ready for Stage C (Dashboard, Enterprises, Financials), Stage D (Forecasting, Risk, Analytics, Reports), and Stage E (Knowledge, AI Assistant, Documents, Admin, Settings) page redesigns.

## ADR-028 — Stage E Knowledge Center, AI Assistant, Documents, Administration, and Settings redesign

Status: Accepted

Context:
Following Stages B, C, and D under the Calm Precision Fintech design system, the remaining five application areas (Knowledge Center, AI Assistant, Documents, Administration, and Settings) needed visual parity, consistent Light/Dark theme reactivity, confirmation gates for sensitive/destructive actions, and improved information hierarchy without altering core services, security boundaries, or offline-first invariants.

Decision:
- **Knowledge Center (`knowledge.py`)**: Add compact KPI strip (bundled guides, topic categories, local offline access), carded search toolbar, styled markdown rendering with theme-reactive inline code chips, Reset Filters empty-state action, and full-width stacked Related Guides buttons (escaping `&` mnemonics to prevent truncation/underline artifacts).
- **AI Assistant (`ai_assistant.py`)**: Add `"Selected Enterprise"` vs. `"All My Chats"` history filter (defaulting to selected enterprise to preserve strict isolation view), table-based HTML message bubbles for solid Light/Dark rendering, clear Facts/Advisory/Error visual differentiation, warning banner around the external consent checkbox, and confirmation dialog before clearing non-empty conversations. Preserves all honest unavailable-provider states, RBAC gates, and zero sensitive logging.
- **Documents (`documents.py`)**: Add KPI strip (total documents, encrypted at rest count, storage size), search and MIME-type category filter, master-detail `Document Details` inspector with verified encryption badge (only shown as encrypted when `doc.encrypted` is `True`), wrapped 64-char SHA-256 fingerprint, and confirmation dialog before soft-archival. Keeps table column 3 as `"Yes"`/`"No"` for compatibility.
- **Administration (`admin.py`)**: Upgrade Diagnostics with health KPIs (schema version, integrity, FK violations, open conflicts), record counts, and copyable sanitized JSON snapshot; upgrade Backups with KPIs, formatted sizes, and human timestamps; add confirmation dialogs before sync conflict resolution; add RBAC-gated **Audit Log** tab (formatting raw minor-unit summaries via `format_evidence_text`); and add RBAC-gated **Users & Roles** tab (strictly omitting password hashes, MFA secrets, and keys) plus read-only `ROLE_PERMISSIONS` matrix.
- **Settings (`settings.py`)**: Organize genuinely implemented preferences into bounded scrollable cards (Appearance, Security & Encryption, Backup & Recovery, AI Assistant & Privacy, About GramCred), clearly distinguish Login Password vs. Recovery Key vs. Encryption Root Key, gate root key rotation behind an explicit confirmation dialog defaulting to `No`, and propagate `apply_theme(palette)` to Documents, Administration, and Settings inside `MainWindow._on_theme_changed()`.

Consequences:
All 12 GramCred pages now share the Calm Precision Fintech design system with full Light/Dark parity, confirmation-gated sensitive actions, honest offline/unavailable AI indicators, and zero secret exposure. Live multi-DPI (100%-200%) Windows desktop QA remains scoped to Stage F.

## ADR-029 — Stage G crash-safe persistence via post-commit encrypted checkpoints

Status: Accepted

Context:
Stage F identified a medium-severity durability gap: `EncryptedDatabaseVault` runs SQLite in `:memory:` mode (to guarantee zero plaintext DB/WAL files touch disk) and previously persisted `gramcred.db.enc` only on explicit `save()` or clean shutdown (`vault.close(save=True)`). An abrupt process crash or power loss mid-session would lose committed in-memory transactions.

Decision:
- Add a thread-safe post-commit hook registry (`register_commit_hook`, `unregister_commit_hook`, `batch_commit_hooks`) in `infrastructure/database/engine.py`, invoked inside `transaction(conn)` strictly after a top-level `conn.commit()` succeeds (never on rollback).
- Enable `auto_checkpoint=True` by default in `EncryptedDatabaseVault` so every committed top-level transaction synchronously executes `save()` under `threading.RLock()`: serialize in memory, encrypt to `GCENC001` AES-256-GCM with fresh random 96-bit nonces per chunk, verify full round-trip decryption, `fsync` temp file, and atomically replace `gramcred.db.enc` via `os.replace()`.
- Add `batch_commit_hooks` / `vault.batch_checkpoint()` for high-frequency multi-row workflows (applied to CSV import in `financials.py`), flushing once in `finally` so already-committed rows are never stranded even if a later step raises.
- Defer commit-hook registration until after initial schema migrations finish on a brand-new database.
- Clean up stale orphaned `gramcred.db.enc*.tmp` files safely on `open()` without touching the valid encrypted container.
- Raise `VaultPersistenceError`, keep `_dirty = True`, preserve the previous valid `gramcred.db.enc` byte-for-byte, update the `StatusBar` / warning toast, and guard `MainWindow.closeEvent()` with a warning dialog defaulting to **Keep Open** if durable persistence fails (e.g., `ENOSPC` / `PermissionError`).

Consequences:
Committed financial, enterprise, document-metadata, AI, auth, sync, and audit mutations are durably encrypted on disk before returning control to the caller (no timer window of unsaved committed state), without background writer races or plaintext DB files on disk. Known limitations: synchronous saves scale linearly with DB size; mid-flight errors after an earlier in-memory SQLite commit leave the in-memory DB dirty until retry/flush succeeds (clearly reported to the user, never silently claimed saved).

## ADR-030 — Stage H Windows x64 PyInstaller packaging and Inno Setup installer

Status: Accepted

Context:
GramCred needed a standalone Windows x64 desktop distribution requiring zero manual Python installation, separating binaries from encrypted user financial data (`%LOCALAPPDATA%\GramCred`), supporting in-place upgrades, and never deleting user data on uninstall.

Decision:
- Generate multi-resolution PNG-in-ICO application icon (`packaging/assets/gramcred.ico`, 16-256 px) from GramCred's Calm Precision Fintech brand mark via `packaging/generate_icon.py` and bind it to `MainWindow`, `GramCred.exe`, and the Inno Setup wizard.
- Configure `packaging/gramcred.spec` (Windows x64 `--onedir`) with PE version metadata (`packaging/version_info.txt`), explicit `PySide6.QtSvg`, `PySide6.QtCharts`, `argon2`, `cryptography`, `structlog`, `pydantic`, `ulid`, and `winreg` imports, dev-package exclusions, and zero bundled databases/secrets.
- Author `packaging/gramcred.iss` (Inno Setup 6) with stable `AppId`, `PrivilegesRequired=lowest` (per-user default with optional admin override), `CloseApplications=yes`, Start Menu & optional Desktop shortcuts, and post-uninstall retention notice. Never touch `%LOCALAPPDATA%\GramCred` during install, upgrade, or uninstall.
- Automate build, forbidden-file checks, installer compilation, and SHA-256 manifest generation in `packaging/build_windows.ps1`.
- Keep Authenticode signing strictly external to Git (documented in `docs/27_WINDOWS_DEPLOYMENT_AND_DATA_RETENTION.md`).

Consequences:
Users can install, launch, upgrade, and uninstall GramCred cleanly on Windows x64 without Python. Development builds remain honestly marked **unsigned** until a valid OV/EV Authenticode certificate is applied on the release host.

---

Add new ADRs as the project evolves.
