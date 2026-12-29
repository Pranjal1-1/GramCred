# 05 — Performance & Technical UX Audit

**Baseline Commit:** `e72d4e7`  
**Benchmark Reference:** Stage F measured `20` enterprises / `2,000` transactions (`~2.22 MB` encrypted DB container) on Python `3.14.6` / Windows 11.

---

## 1. Confirmed GUI-Thread & Performance Risks

| ID | Classification | Location | Evidence & User Impact |
| --- | --- | --- | --- |
| PERF-01 | **Confirmed issue** | `dashboard.py:372,409`; `analytics.py:305`; `enterprises.py:618,759`; `risk.py` | **Synchronous N+1 loops on GUI thread.** Each refresh iterates across all enterprises (up to `500`), issuing separate `list_transactions(...)` and `list_assessments(...)` calls before painting. |
| PERF-02 | **Confirmed issue** | `main_window.py` (`bind_services`) | **Eager startup hydration of all 12 pages.** At login, every page loads and renders immediately even though the user only views `Dashboard`. Increases time-to-first-frame linearly as DB grows. |
| PERF-03 | **Confirmed issue** | `ai_assistant.py:576` | **Calls `QApplication.processEvents()` synchronously** as a pseudo-loading state. Risks re-entrant button clicks/signal storms and freezes during slow future LLM providers (Ollama / cloud API). |
| PERF-04 | **Confirmed issue** | `admin.py` (`_create_backup`); `reports.py` (`_generate_report`, exports); `documents.py:448` (`read_bytes` + AES-GCM) | **Disk I/O, compression, crypto, and report generation run synchronously on the GUI thread.** Large attachments or >50 MB DB backups will show Windows "Not Responding" ghosting. |
| PERF-05 | **Confirmed issue** | All 9 table screens | **`QTableWidget` object overhead.** Every cell instantiates a Python `QTableWidgetItem` wrapper, making sorting, filtering, and rendering above ~5,000 rows slow and memory-heavy compared to `QTableView` + `QAbstractTableModel`. |
| PERF-06 | **Confirmed issue** | `encrypted_vault.py` (`save()`) | **Post-commit synchronous `serialize()` + AEAD + `fsync` + `os.replace()`.** Fast at `2.22 MB` (`12.7 ms`), **but** scales linearly with total DB size (full DB re-encrypted on every save). Without `batch_checkpoint()` in all multi-row loops, bulk ops repeat full writes unnecessarily. |
| PERF-07 | **Potential issue** | `aead_container.py` (`decrypt_container_bytes`) | Loads full encrypted container into memory (`file_path.read_bytes()`) during open/verify/restore. Fine at <50 MB; risky (>300 MB RAM peak) for very large future archives without streaming chunk verification. |
| PERF-08 | **Potential issue** | `dashboard.py`, `analytics.py`, `risk.py` (`apply_theme`) | Switching Light/Dark re-renders all `QChart` series on all 12 pages (including 11 hidden pages!) immediately on the GUI thread. |

---

## 2. Measured Baseline vs. Scaling Projection

From Stage F benchmark (`20` enterprises, `2,000` transactions, real Argon2id 64 MiB + AES-256-GCM):

| Operation | Measured (2k txs, 2.2 MB) | Expected Risk at 50k+ txs (~55 MB) |
| --- | ---: | --- |
| Cold vault open + decrypt | `65.0 ms` | `~1.0–1.8 s` (needs splash/loading state off GUI thread) |
| Encrypted vault `save()` | `12.7 ms` | `~250–400 ms` per commit (noticeable frame drop on synchronous GUI call!) |
| Portfolio analytics snapshot (20 ents) | `13.55 ms` | `~350+ ms` (definitely needs worker!) |
| Encrypted backup create | `35.2 ms` | `~0.9–1.5 s` (must move to worker with progress bar!) |
| Encrypted backup restore + safety snapshot | `60.2 ms` | `~1.8–3.0 s` (must move to worker!) |
| Ledger load (100 txs) | `0.71 ms` | `~15 ms` with SQL pagination (`LIMIT/OFFSET`) |

---

## 3. Recommended Background Task Architecture (Two-Lane Native Qt)

> **Critical Correction (SQLite Thread Safety):** `get_connection_lock(conn)` alone does **NOT** make an existing SQLite connection safe across arbitrary `QThreadPool` workers!

### Verified SQLite Configuration & Lock Coverage (`e72d4e7`)
- **Runtime:** SQLite `3.50.4`, `sqlite3.threadsafety = 3` (C-level serialized), `check_same_thread=False`.
- **Live vault connection (`encrypted_vault.py:128,266`):** Single private **`:memory:`** connection (`row_factory = sqlite3.Row`, `PRAGMA foreign_keys = ON`). Separate worker-owned connections **cannot** open the live encrypted database independently without decrypting a stale duplicate copy. *(File-based `create_engine()` in `engine.py:125` uses WAL mode only for legacy/test paths.)*
- **Current lock gap:** `get_connection_lock(conn)` currently guards **only** `engine.transaction()` (writes) and `EncryptedDatabaseVault.save()/flush()/close()`. **Standalone repository reads** (`self._conn.execute(...)` in `SqliteTransactionRepository`, `SqliteLoanRepository`, `SqliteUserRepository`, `SqliteAuditLogger`, `collect_diagnostics`) do **NOT** acquire `get_connection_lock(conn)`.
- **Post-commit hook window:** `_fire_commit_hooks(conn)` runs **outside** `with conn_lock:` in `engine.py:173-174`, leaving a brief window between `COMMIT` and `vault.save()` if multiple threads touch the connection concurrently.

### Safe Two-Lane Execution Strategy (Zero DB Architecture Rewrite)

Do **not** change the `:memory:` encrypted vault architecture for UI animations or convenience. Split background work into **two strict lanes**:

1. **Lane 1 — Serialized `DbExecutor` (`QThreadPool` with `maxThreadCount=1`):** Runs **all** SQLite-touching service calls sequentially on one dedicated thread. **Prerequisite before enabling background DB reads:** guard standalone repository reads with `get_connection_lock(conn)` (or route all DB work strictly through `DbExecutor` while never querying `conn` directly from the GUI thread once async mode is active).
2. **Lane 2 — General `QThreadPool` (CPU / File / Network I/O):** Strictly for work that **never** touches `sqlite3.Connection` — PDF/image `read_bytes()`, SHA-256 hashing, AES-GCM blob encryption, CSV file parsing, report CSV/JSON serialization, verifying an already-written `.gcbackup` file, and future HTTP/LLM provider calls. Returns immutable bytes/DTOs to the GUI thread or Lane 1.

```mermaid
sequenceDiagram
    participant Page as "Page (GUI Thread)"
    participant Runner as "TaskRunner (Main Thread)"
    participant DB as "Lane 1: DbExecutor (maxThreadCount=1)"
    participant IO as "Lane 2: General QThreadPool (No SQLite)"
    participant Lock as "get_connection_lock(conn)"

    Page->>Runner: run_db(key, fn, on_success, on_error)
    Runner->>Runner: Bump generation token for key (discard stale replies)
    Runner->>Page: Show SkeletonCard if elapsed > 180ms
    Runner->>DB: Dispatch CancellableRunnable
    DB->>Lock: Serialize SQLite access + post-commit save
    Lock-->>DB: Immutable frozen DTO
    DB-->>Runner: QueuedConnection signal (generation, result)
    Runner->>Page: on_success(result) if generation matches latest

    Page->>Runner: run_io(key, fn_no_sqlite, on_success, on_error)
    Runner->>IO: File/crypto/LLM work (zero conn access)
    IO-->>Runner: QueuedConnection signal (bytes / DTO)
```

### Mandatory Safety Rules for Workers
1. **Never touch `QWidget` from any worker thread.** Deliver frozen dataclasses/DTOs over `Qt.ConnectionType.QueuedConnection` signals only.
2. **Never pass `sqlite3.Connection` to Lane 2.** Only Lane 1 (`DbExecutor`) touches the live `:memory:` connection, and standalone reads must acquire `get_connection_lock(conn)` before background DB calls ship.
3. **Cooperate on cancellation:** `QThreadPool.clear()` (`verified in Qt 6.11.1`) removes only **unstarted** queued runnables; already-running tasks cannot be forcibly killed in Qt and must check a `threading.Event` cancel flag between steps.
4. **Generation token deduplication:** Rapid filter changes discard superseded responses so stale results never overwrite newer UI state.
5. **Delayed loading indicator (`180 ms`):** Fast local queries paint instantaneously with zero skeleton flash.
6. **Ordered shutdown:** `MainWindow.closeEvent()` sets cancel flags → calls `clear()` on both pools → calls `waitForDone(timeout_ms)` on both Lane 1 (`DbExecutor`) and Lane 2 (`QThreadPool`) → **only then** calls `vault.close(save=True)`.
7. **Exception sanitization:** Workers catch exceptions, log structured error type (never secrets/amounts), and surface sanitized messages to `ErrorState` / `ToastNotification`.

---

## 4. Financial Data Completeness & Rendering Optimizations

> **Rule:** Never replace existing row limits with unlimited in-memory loading. Preserve exact `Decimal` and integer minor-unit (`amount_minor`) arithmetic throughout SQL and DTO layers (never SQLite floating-point `REAL`).

1. **Financials SQL Pagination (No Silent Truncation):**
   - Add `count_for_enterprise(...)` and filter parameters (`search`, `tx_type`, `account_id`, `from_date`, `to_date`) alongside existing `limit`/`offset` (`bounded_limit` in `financial_repositories.py:203`).
   - Display explicit page controls (`page_size=250`, hard max `500`), total count (`"Showing 1–250 of 1,432"`), and a **`Filtered`** indicator when filters narrow results.
   - Compute KPI summary strips (`Income`, `Expenses`, `Net Cash Flow`) via **SQL `SUM(amount_minor)` across ALL matching effective rows** — never only the visible page!
2. **Correct Reversal Handling in SQL (Single Source of Truth):**
   - Match existing effective-entry semantics (`dashboard.py:379-385`, `analytics.py:309-313`): exclude both reversal rows (`tx_type != 'reversal'`) and original rows targeted by any reversal (`id NOT IN (SELECT reversal_of_id FROM transactions WHERE reversal_of_id IS NOT NULL AND enterprise_id = ?)`).
   - Leverages existing indexes verified in `migrations.py:391,399`: `idx_transactions_ent_date` and `idx_transactions_reversal_of`.
3. **Database-Side Dashboard Aggregation & Bounded Chart Datasets:**
   - Replace N+1 loops with `AnalyticsService.build_dashboard_summary(...)` returning exact integer minor-unit aggregates, **bounded monthly buckets** (e.g., max 24–36 `YYYY-MM` points for bar/line charts), top-N + `"Other"` category shares, and `LIMIT 10` recent transactions.
4. **Lazy Page Hydration & `AppEventBus`:**
   - Emit domain-scoped invalidation events (`"enterprises"`, `"financials"`, `"risk"`, `"forecast"`, `"reports"`, `"documents"`, `"ai"`, `"backups"`). Refresh the **active visible page** immediately; mark hidden pages dirty until visited.
5. **Adopt `QTableView` + `QAbstractTableModel`:**
   - Paginated `Financials` ledger and `Admin` Audit Log with exact numeric minor-unit sorting (never lexicographical string sort on `"INR 1,000"`).
6. **Lazy Theme Repaint & Chart Animation Threshold:**
   - Re-render `QChart` widgets immediately only on the visible page; defer hidden pages via `_chart_theme_dirty = True` until `showEvent()`.
   - Enable `QChart.AnimationOption.SeriesAnimations` only when total data points `<= 500` and reduced-motion is off (otherwise `NoAnimation`).
