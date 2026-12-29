# 10 — Phase B Implementation Report (Technical UX Infrastructure)

**Branch:** `feature/gramcred-phase-b-technical-ux` (based on Phase A `4a41bd792783539509acb51e0df1bdc5f1b9dcba`)  
**Status:** Complete & uncommitted — awaiting owner review before committing or starting Phase C.  
**Runtime:** Python `3.14.6` · SQLite `3.50.4` (`threadsafety=3`) · PySide6 `6.11.1` / Qt `6.11.1` · Windows 11.

---

## 1. Architecture Overview

Phase B delivers five cohesive, native PySide6 infrastructure components integrated into GramCred's existing 4-layer modular monolith with **zero new dependencies** and **zero database schema migrations**:

```mermaid
flowchart LR
    UI["UI Pages / Widgets (GUI Thread)"] -->|"DB work"| DBX["DbExecutor (QThreadPool max=1)"]
    UI -->|"Non-DB IO / CPU / LLM"| TR["TaskRunner (QThreadPool 2-4)"]
    DBX -->|"get_connection_lock(conn)"| Vault["Live :memory: SQLite Vault"]
    DBX -->|"QueuedConnection immutable DTO"| UI
    TR -->|"QueuedConnection result / progress"| UI
    UI -->|"After mutation"| Bus["AppEventBus (Typed + Dedupe)"]
    Bus -->|"Hidden page marked dirty"| Lazy["MainWindow._dirty_pages"]
    Lazy -->|"Refresh once on navigate"| UI
```

---

## 2. Sub-Phase Completion Summary (B1–B5)

| Sub-phase | Component | Files | Key Capabilities |
| --- | --- | --- | --- |
| **B1** | `DbExecutor` + Repository Read Locking | `engine.py`, `db_executor.py`, all 8 `*_repositories.py`, `diagnostics.py` | Added `connection_read(conn)` re-entrant RLock across all 8 SQLite repository modules and `collect_diagnostics()`. Single-lane `DbExecutor` (`maxThreadCount=1`) enforces `RUNNING -> SHUTTING_DOWN -> CLOSED`, cooperative pre-execution cancellation, generation-token superseding, and ordered drain before `vault.close(save=True)`. |
| **B2** | `TaskRunner` + AI Async Migration | `task_runner.py`, `ai_assistant.py` | Bounded non-SQLite worker pool (`2–4` threads) with `threading.Event` cooperative cancel, `progress(pct, msg)` signals, `dedupe_mode` (`cancel_previous` / `reject_if_running` / `allow`), and bounded `shutdown()`. Removed `QApplication.processEvents()` from `AiAssistantPage._set_loading()` and routed `send_message()` through `DbExecutor` when attached (with enterprise-switch stale-reply guard). |
| **B3** | `AppEventBus` + Lazy Invalidation | `event_bus.py`, `main_window.py`, `financials.py` | 10 typed frozen dataclass events (`EnterpriseCreated`, `EnterpriseUpdated`, `TransactionRecorded`, `TransactionReversed`, `ForecastCreated`, `RiskAssessmentCompleted`, `DocumentAdded`, `ReportGenerated`, `SettingsUpdated`, `VaultStateChanged`), `QObject.destroyed` auto-cleanup, in-dispatch duplicate/re-entrancy loop guard, and `MainWindow._dirty_pages` lazy refresh on navigate. |
| **B4** | Financial SQL Pagination & Aggregates | `domain/entities/financial.py`, `domain/ports/financial.py`, `financial_repositories.py`, `financial_service.py`, `analytics_service.py`, `dashboard.py` | Added `TransactionPage`, `MonthlyFlowBucket`, `DashboardSummary`, `EnterprisePerformanceRow`. SQL `LIMIT/OFFSET` pagination (`page_size=250`, hard clamp `500`), exact `COUNT(*)`, deterministic tie-breakers (`id DESC`/`ASC`), integer minor-unit `SUM(amount_minor)` (**zero SQLite `REAL`**), authoritative reversal exclusion matching domain rules, and bounded chart series (`max_months=24`, `recent_limit=8`). Removed duplicated reversal-filtering loop & `limit=5000` cap from `dashboard.py` and `get_summary()`. |
| **B5** | Reusable `DataTable` + Ledger Migration | `components/data_table.py`, `financials.py`, `design_system/__init__.py` | `ColumnDef[T]`, `TypedTableModel[T]` (immutable tuple snapshot, zero I/O in `data()`, verified `QFont.Tag.fromString("tnum")`), `SortProxyModel` (sorts by `UserRole` raw integer minor units), and `DataTable[T]` (`QTableView` + `EmptyState` + loading/error strip + pagination bar + `Filtered` badge + accessible names). Migrated `FinancialsPage` ledger while preserving `page._table.rowCount()` and `page._summary_label.text()` test hooks. |

---

## 3. Screen Table Migration Matrix (All 9 `QTableWidget` Areas)

| Screen / Widget | Status After Phase B | Planned Phase |
| --- | --- | --- |
| **Financials** ledger (`_table`) | **Migrated to `DataTable[Transaction]` + SQL pagination (`page_size=250`)** | **Done (B5)** |
| Dashboard (`_perf_table`, `_recent_table`) | Uses DB-side `DashboardSummary` (bounded `LIMIT 8`) — widget remains `QTableWidget` | Phase D |
| Enterprises (`_table`) | Remains `QTableWidget` | Phase D |
| Financials CSV preview (`_preview_table`) | Remains `QTableWidget` (small ephemeral preview) | Phase D |
| Forecasting (`_table`) | Remains `QTableWidget` (3–12 rows) | Phase D |
| Risk (`_comp_table`, `_factors_table`) | Remains `QTableWidget` | Phase D |
| Analytics (`_cat_table`, `_loan_table`) | Remains `QTableWidget` | Phase E |
| Reports (`_table`) | Remains `QTableWidget` | Phase E |
| Documents (`_table`) | Remains `QTableWidget` (preserves test `"Yes"` col 3 hook) | Phase E |
| Administration (`_backups_table`, `_audit_table`, `_users_table`, `_roles_table`) | Remains `QTableWidget` | Phase E |

---

## 4. Ordered Shutdown Lifecycle

1. `MainWindow.closeEvent()` calls `self._task_runner.shutdown(timeout_ms=5000)`.
2. Calls `self._db_executor.shutdown(timeout_ms=5000)`: rejects new submissions → sets cancel flags → clears unstarted queued runnables → waits for active transaction to complete → marks `CLOSED` → drops post-close signal callbacks.
3. Invokes `self._vault_flush_callback()`.
4. `app.py` calls `vault.close(save=True)` only after `app.exec()` exits.

---

## 5. Measured Performance Benchmark

**Environment:** `Windows-11-10.0.26300-SP0` · Python `3.14.6` · SQLite `3.50.4` · Synthetic dataset: **21 enterprises, 7,500 transactions** (including one 2,500-row enterprise).

| Operation | Measured Time | Peak Allocation (`tracemalloc`) | Notes |
| --- | ---: | ---: | --- |
| Seed 20×250 + 2,500 (`7,500` txs) | `3,989.2 ms` | — | Batched via `batch_commit_hooks()` |
| **Paginated page (`250` of `2,500`)** | **`5.58 ms`** | **`289.0 KiB`** | **8.6× faster & 10× lower RAM vs. legacy bulk!** |
| Legacy bulk (`2,500` rows) | `48.13 ms` | `2,897.4 KiB` | Baseline comparison |
| Filtered page (`search + type`, total=50) | `1.67 ms` | — | Parameterized SQL `LIKE` + `tx_type` |
| Exact SQL `get_summary()` (`2,500` rows) | `1.21 ms` | — | Integer minor units, zero `REAL` |
| `build_dashboard_summary()` (`21` ents, `7,500` txs) | `16.98 ms` | — | Bounded `recent=8`, `months=24` |

**Verified `EXPLAIN QUERY PLAN`:**
- **Pagination query:** `SEARCH transactions USING INDEX idx_transactions_ent_date (enterprise_id=?)` → `USE TEMP B-TREE FOR LAST TERM OF ORDER BY` *(no new migration required!)*.
- **Summary query:** `SEARCH transactions USING INDEX idx_transactions_ent_date (enterprise_id=?)` + `LIST SUBQUERY 1` using `idx_transactions_ent_date` + SQLite Bloom filter.

---

## 6. Final Verification Gate & Concurrency Audit

- **Full test suite (`$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest --cov=gramcred -q`):** **`175 passed in 59.18s`**, **`90%` total coverage** (`11,353` statements, `1,171` missed).
- **Ruff (`.venv\Scripts\ruff.exe check src tests`):** **`All checks passed!`**
- **Mypy (`.venv\Scripts\mypy.exe src tests`):** **`Success: no issues found in 147 source files`**.
- **AST SQLite Concurrency Audit (`114` `.execute()` sites across all 8 `*_repositories.py`, `diagnostics.py`, `application/*.py`, and `presentation/**/*.py`):**
  - During the final gate, 4 additional unlocked standalone reads were discovered and wrapped in `connection_read(conn)`:
    - `src/gramcred/presentation/pages/reports.py:224` (`ReportsPage.refresh`)
    - `src/gramcred/application/ai_service.py:590` (portfolio report read)
    - `src/gramcred/application/sync_service.py:269` (`list_open_conflicts`)
    - `src/gramcred/application/sync_service.py:329` (`_list_pending`)
  - Result: **`113/114`** directly inside `with connection_read/transaction`; the lone remaining site is private helper `enterprise_repositories.py:232 (_insert_revision)`, called exclusively inside `with transaction(self._conn):` in `create()` and `update()`.
  - Zero `QApplication.processEvents()` calls remain in `src/gramcred/presentation/`.
  - Note: `commit_hooks` (`_fire_commit_hooks`) run outside `with conn_lock:` in `engine.py`, and `EncryptedDatabaseVault.save()` re-acquires `get_connection_lock(conn)`.
- **Screenshot alignment:** `financials_datatable_light.png` (`15:19:15`) and `financials_datatable_dark_filtered.png` (`15:19:17`) were captured after the final edits to `financials.py` (`15:16:38`) and `data_table.py` (`15:17:20`).

---

## 7. Known Limitations & Remaining Technical Risks

1. **Flush-failure-on-close edge case:** If `closeEvent()` drains `TaskRunner`/`DbExecutor` and `_vault_flush_callback()` then throws `VaultPersistenceError` and the user chooses **"Yes (keep open)"**, the executors are already `CLOSED` until restart (safe against corruption, though AI async queries won't execute until restart). Separating `pause/drain` from permanent `close` is a recommended refinement in Phase F.
2. **Separate issue — `FinancialService.record_repayment()` `limit=5000`:** `record_repayment()` still reads up to `5000` rows to sum cumulative active loan repayments; left untouched intentionally to preserve existing domain semantics pending dedicated review/tests.
3. **Full `Financials` reload remains synchronous:** Page switches and `list_transactions_page()` are fast (`5.58 ms` / `289 KiB`), so `FinancialsPage` stays synchronous for instant paint and deterministic tests; migrating heavy backup/report/document encryption to `DbExecutor` + `TaskRunner` is recommended in Phase E.
4. **Raw query location in `ReportsPage`:** `reports.py:224` is now lock-guarded with `connection_read(conn)`, though moving report-list reads into `AnalyticsService` is a clean future refactor.
5. **Remaining 8 `QTableWidget` screens:** Intentionally unmigrated in Phase B to avoid scope creep.

---

## 8. Phase C Recommendations

Proceed to **Phase C — Application Shell** (`CommandPalette` for `Ctrl+K`, session-only `NotificationCenter` bell popover + derived persistent alerts, dynamic `StatusBar` vault state, and lazy hidden-page theme repaint) built on top of `DbExecutor`, `TaskRunner`, `AppEventBus`, and `DataTable`.
