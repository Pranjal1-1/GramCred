# 01 — Repository & Architecture Audit

**Baseline Commit:** `e72d4e7` (`master`) — `https://github.com/Pranjal1-1/GramCred`  
**Working Tree Status:** Clean prior to creating `docs/ui-redesign/`  
**Scope:** Strictly read-only audit. Zero production source files were modified.

---

## 1. Verified Technology Stack

| Layer / Concern | Verified Technology | Source Evidence |
| --- | --- | --- |
| Language & Runtime | Python `>=3.12` (verified `3.14.6` locally) | `pyproject.toml`, `.venv` |
| Desktop UI | PySide6 `6.11.1` (`QtCore`, `QtGui`, `QtWidgets`, `QtSvg`, `QtCharts`) | `pyproject.toml`, `icons.py`, `charts.py` |
| Styling | Centralized QSS (`ThemeEngine`) + dataclass tokens (`tokens.py`) | `presentation/design_system/theme.py`, `tokens.py` |
| Persistence | SQLite (`:memory:` decrypted + `GCENC001` encrypted container on disk) | `infrastructure/database/encrypted_vault.py`, `engine.py` |
| Cryptography | `cryptography` AES-256-GCM + HKDF-SHA256, `argon2-cffi`, Win32 DPAPI, Ed25519 | `infrastructure/security/*.py` |
| Validation & Logging | `pydantic>=2.7`, `structlog>=24.1`, `python-ulid>=2.0` | `pyproject.toml`, `infrastructure/logging/__init__.py` |
| Testing & QA | `pytest`, `pytest-qt`, `pytest-cov`, `ruff`, `mypy` | `pyproject.toml`, `tests/` |
| Packaging | PyInstaller `6.22.3` (`--onedir`, `console=False`), Inno Setup `6.7.3` | `packaging/gramcred.spec`, `packaging/gramcred.iss` |

---

## 2. Current Architecture Overview

GramCred uses a clean 4-layer modular monolith wired in `src/gramcred/app.py` and `src/gramcred/presentation/bootstrap_flow.py`:

```mermaid
flowchart TD
    Entry["src/gramcred/__main__.py -> app.main()"] --> Config["infrastructure/config (AppConfig + preferences.json)"]
    Entry --> Log["infrastructure/logging (structlog redacted JSON)"]
    Entry --> Keys["infrastructure/security/KeyManager (DPAPI + Recovery Key)"]
    Entry --> Vault["infrastructure/database/EncryptedDatabaseVault (GCENC001 + RLock)"]
    Vault --> Engine["infrastructure/database/engine.py (transaction + commit hooks)"]
    Entry --> Bootstrap["presentation/bootstrap_flow.build_services_for_connection()"]
    Bootstrap --> Services["presentation/services.AppServices (12 service refs + key_manager)"]
    Entry --> AuthDlg["presentation/pages/auth_dialogs (RecoveryKeyDialog, LoginDialog)"]
    Entry --> Shell["presentation/main_window.MainWindow"]
    Shell --> Sidebar["Sidebar (12 NavItems, 5 sections)"]
    Shell --> TopBar["TopBar (Breadcrumb, Search Ctrl+K, StatusBadge, Theme, UserChip)"]
    Shell --> Stack["QStackedWidget (12 page instances bound eagerly)"]
    Shell --> StatusBar["StatusBar (Offline dot, DB status, Enc label, Version)"]
    Shell --> Toast["ToastNotification (bottom-right overlay)"]
    Stack --> Services
```

### Application Shell & Page Registration
- All 12 pages are instantiated once inside `MainWindow._register_pages()` (`src/gramcred/presentation/main_window.py`) and stored inside a `QStackedWidget`.
- `MainWindow.bind_services(services, actor)` eagerly invokes `.bind(services, actor)` (or `set_context`) on **all 12 pages** at login, immediately executing synchronous SQLite queries even for pages the user never opens.
- `MainWindow._navigate_to(key)` switches the `QStackedWidget` index, updates `Sidebar.set_active(key)` and `TopBar.set_context(display_title)`, and emits a log line — it does **not** trigger a lazy refresh or dirty-state reload.

### Theme & Design Token Architecture
- `tokens.py` defines `Color`, `ColorPalette` (`LIGHT_PALETTE`, `DARK_PALETTE`), `TypographyScale`, `SpacingScale`, `RadiiScale`, `ElevationTokens`, `ControlTokens`, `AnimationTokens`, and `FocusTokens`.
- `ThemeEngine` (`theme.py`) compiles a single 842-line QSS string and applies it globally via `QApplication.setStyleSheet()`.
- Theme changes emit `ThemeEngine.theme_changed(ColorPalette)`, handled in `MainWindow._on_theme_changed()`, which manually fans out `.apply_theme(palette)` to the shell and all 12 pages (plus `_persist_theme_preference()` saving `preferences.json`).
- **No base class or protocol (`Themeable`) enforces `apply_theme(palette)`** — each new page or dialog must be manually wired into `MainWindow._on_theme_changed()`.

### Service Integration & Persistence Durability
- All services receive `AuthenticatedContext` and enforce RBAC (`Permission`) and enterprise scoping.
- Stage G (`d7c6d0e`) added `get_connection_lock(conn)` and post-commit hooks in `engine.py`, so every committed top-level transaction triggers `EncryptedDatabaseVault.save()` synchronously with atomic `os.replace()` and round-trip AEAD verification.
- CSV import (`financials.py`) wraps bulk commit inside `batch_commit_hooks(conn)` so multi-row imports coalesce into a single encrypted save.

---

## 3. Existing Strengths (Preserve These)

1. **Clean domain/application/infrastructure separation** with zero raw SQL inside presentation classes (all data passes through `AppServices` or read-only repos `SqliteAuditLogger`/`SqliteUserRepository` in `admin.py`).
2. **Strong security & durability posture:** AES-256-GCM containers, HKDF-SHA256 subkeys, Argon2id (64 MiB), Windows DPAPI, post-commit encrypted checkpoints, `VaultPersistenceError` alerts, and `closeEvent()` guard.
3. **Calm Precision Fintech identity already established:** Anchored slate-navy sidebar, deep slate-teal brand (`#0B6E8C` / `#38B2D6`), crisp SVG vector icon system (`icons.py` using `PySide6.QtSvg`), zero emoji glyphs, consistent `KpiCard`/`SectionCard`/`StatusBadge`/`Banner` primitives.
4. **Honest AI & offline guarantees:** Deterministic `Offline Grounded Explainer`, explicit consent gate for future cloud AI, advisory-only disclaimers, zero fabricated financial values or fake LLM claims.
5. **Solid packaging foundation:** Working PyInstaller x64 bundle + Inno Setup installer preserving `%LOCALAPPDATA%\GramCred` on upgrade and uninstall.

---

## 4. Confirmed Technical Risks & Architectural Findings

| ID | Classification | File / Symbol | Finding |
| --- | --- | --- | --- |
| ARCH-01 | **Confirmed issue** | `dashboard.py:372-385`, `analytics.py:305-313`, `forecasting.py:366-369` | Business aggregation logic leaks into presentation: three pages manually fetch `list_transactions(...)` and re-implement reversed-entry filtering (`reversed_ids = {t.reversal_of_id ...}`) instead of calling centralized service aggregations. |
| ARCH-02 | **Confirmed issue** | `dashboard.py:373` (`limit=5000`), `financials.py:553` (`limit=500`) | Inconsistent silent row caps across pages with no pagination controls, total record count, or truncation warning. Portfolios exceeding 500 transactions/enterprise silently hide older rows in Financials while Dashboard aggregates up to 5,000. **Correction:** Never replace caps with unlimited in-memory loading — require SQL pagination, `COUNT(*)` totals, and DB-side aggregation. |
| ARCH-03 | **Confirmed issue** | `main_window.py` (`bind_services`, `_navigate_to`) | All 12 pages eagerly query the DB at login (`bind_services`), while switching pages never refreshes stale views after mutations in another tab (e.g., recording a transaction in Financials does not update Dashboard until manual Refresh). |
| ARCH-04 | **Confirmed issue** | Entire `src/gramcred/presentation/`; `engine.py`; `encrypted_vault.py:128,266` | Zero background task infrastructure (`QThread`, `QRunnable`, `QThreadPool`). `ai_assistant.py:576` calls `QApplication.processEvents()` synchronously as a pseudo-loading state. Live encrypted DB runs on a **single `:memory:` SQLite connection** (`check_same_thread=False`, `sqlite3 3.50.4`, `threadsafety=3`); `get_connection_lock(conn)` currently guards **only** `transaction()` and `vault.save()/flush()/close()`, **not** standalone repository reads. See `05_PERFORMANCE_AND_TECHNICAL_UX_AUDIT.md` for the safe two-lane executor design. |
| ARCH-05 | **Confirmed issue** | `tokens.py:322` (`ELEVATION`), `tokens.py:356` (`ANIMATION`) | `ELEVATION` uses CSS `box-shadow` strings ignored by Qt QSS; `ANIMATION` duration tokens exist but zero `QPropertyAnimation`/`QVariantAnimation`/`QGraphicsOpacityEffect` instances exist anywhere in the codebase. |
| ARCH-06 | **Confirmed issue** | `auth_dialogs.py:51,80,145,197,236`; `financials.py:338-342` | Hardcoded `LIGHT_PALETTE` references inside `RecoveryKeyDialog`, `LoginDialog`, and `_CsvImportDialog._run_preview` degrade icon/text contrast when Dark Mode is active. |
| ARCH-07 | **Confirmed issue** | `theme.py:710` (`QCheckBox::indicator:checked`) | Checked checkbox rule sets solid fill/border with no SVG checkmark image — ticked checkboxes render as solid teal squares without a tick glyph. |
| ARCH-08 | **Confirmed issue** | `admin.py:490,550` | `AdminPage` imports infrastructure repositories directly (`SqliteAuditLogger`, `SqliteUserRepository`) bypassing an application service layer (unlike the other 11 pages). |
| ARCH-09 | **Confirmed issue** | All 9 table-bearing pages | Every table uses `QTableWidget` with per-cell Python `QTableWidgetItem` objects rather than `QTableView` + `QAbstractTableModel` + sort/filter proxy, limiting scaling and numeric/date sorting fidelity. |
| ARCH-10 | **Potential issue** | `main_window.py` (`_on_search_requested`), `status_bar.py:63` | `TopBar` search (`Ctrl+K`) is a placeholder toast; `StatusBar` statically displays `"Encrypted vault active"` even when unbound or after a persistence error (only `_db_label` turns red). |
| ARCH-11 | **Improvement opportunity** | `ThemeEngine` / `MainWindow._on_theme_changed` | No shared `Themeable` protocol or `QEvent`/signal auto-subscription; manual fan-out risks missing newly added dialogs or pages (as already happened with `auth_dialogs.py`). |

---

## 5. Documentation Discrepancies

| Document | Documented State | Actual Codebase State (`e72d4e7`) |
| --- | --- | --- |
| `docs/05_UI_UX_SPECIFICATION.md` | Lists `Knowledge (future)`, `AI (future)`, and 29 target screens including `Notification center`, `Command palette`, `Device approval`, `Workspace selection`, `Data quality`. | `Knowledge` and `AI Assistant` are **live and enabled** (`d86fef3`, `6c6c0e1`). `NotificationCenter`, `CommandPalette`, `LoadingState`, and `ErrorState` are **not yet implemented**. |
| `docs/18_PREMIUM_UI_IMPLEMENTATION.md` | Prescribes Qt Model/View, background worker abstraction, `DataTable`, `DatePicker`, `LoadingState`, `ErrorState`, `NotificationCenter`, `CommandPalette`. | Current app uses `QTableWidget`, synchronous GUI-thread calls, plain `QLineEdit` date inputs (`YYYY-MM-DD`), and no `CommandPalette`/`NotificationCenter`/`LoadingState`. |
| `docs/26_V1_RELEASE_NOTES_AND_QA.md` | States Windows visual QA and PyInstaller build/installer are "Pending". | Stage H (`e72d4e7`) **built and smoke-verified** `GramCred.exe` and `GramCred-Setup-0.1.0-x64.exe` (unsigned); real 150% DPI Windows QPA screenshots inspected. Document is stale. |
| Version metadata (5 locations) | `pyproject.toml:3` → `"0.1.0"`; `packaging/version_info.txt` → `FileVersion="0.1.0.0"`, `ProductVersion="0.1.0-dev"`; `packaging/gramcred.iss` → `MyAppVersion="0.1.0"`, `MyAppDisplayVersion="0.1.0-dev"`, `OutputBaseFilename="GramCred-Setup-0.1.0-x64"`. | `src/gramcred/__init__.py:3` defines `"0.1.0-dev"` (not valid PEP 440; read by `sidebar.py:241`, `status_bar.py:67`, `settings.py:242`, `admin.py:408`, `diagnostics.py`). Requires one authoritative version source without arbitrarily bumping `0.1.0`. See `09_TECHNICAL_REVIEW_AND_DECISIONS.md`. |

---

## 6. Can the Current Architecture Support a Premium Redesign Without a Rewrite?

**Yes — unequivocally.** GramCred already has strong layering, centralized tokens, a single QSS engine, crisp SVG icon rendering, working `QtCharts` wrappers, and durable encrypted persistence. Upgrading to a truly flagship enterprise fintech experience requires **targeted presentation-layer evolution** (Model/View tables, shared `AnimationManager`, `TaskRunner` background worker pool, `CommandPalette`, `NotificationCenter`, `Themeable` dialog support, and moving duplicated aggregation helpers into `AnalyticsService`/`FinancialService`) — **zero rewrite of domain, crypto, or database layers.**
