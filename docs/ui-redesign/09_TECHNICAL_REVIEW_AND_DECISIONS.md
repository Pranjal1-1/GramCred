# 09 — Technical Review & Decisions

**Status:** Review-corrected blueprint — **zero production source code, tests, or packaging files modified; Phase A has NOT started.**  
**Verified Against:** Commit `e72d4e7` (`master`), Python `3.14.6`, SQLite `3.50.4` (`threadsafety=3`), PySide6 `6.11.1` / Qt `6.11.1`.

---

## 1. Technical Risks Identified

| # | Risk | Verified Evidence | Severity |
| --- | --- | --- | --- |
| R1 | **Unsafe assumption that `get_connection_lock(conn)` alone secures multi-thread `QThreadPool` SQLite access.** | Live vault uses a **single `:memory:` connection** (`encrypted_vault.py:128,266`, `check_same_thread=False`). `get_connection_lock(conn)` guards only `engine.transaction()` and `vault.save()/flush()/close()` — **standalone repository reads do NOT hold the lock**, and `_fire_commit_hooks()` runs **outside** `with conn_lock:` (`engine.py:173-174`). | **High** |
| R2 | **Replacing silent row limits with unbounded memory loads.** | `financial_repositories.py:203` caps `list_for_enterprise()` at `5000`; `financials.py:553` passes `limit=500`. Removing limits without SQL pagination would degrade RAM/UI scaling on large ledgers. | **High** |
| R3 | **Overstating WCAG compliance from raw palette checks.** | Existing `text_tertiary` fails `4.5:1` in Light (`3.93:1`) and Dark (`4.26:1`); Light `success / success_subtle` is `4.41:1`; existing `border` fails WCAG 1.4.11 non-text `3.0:1` (`1.42:1` / `1.51:1`). Alpha-composited overlays (`sidebar_active_bg`) and rendered states must be tested directly. | **Medium** |
| R4 | **Fragmented version metadata across 5 files (plus non-PEP-440 string).** | `pyproject.toml:3` = `"0.1.0"`; `src/gramcred/__init__.py:3` = `"0.1.0-dev"` (invalid PEP 440, imported by UI + `diagnostics.py`); `packaging/version_info.txt` = `FileVersion "0.1.0.0"` / `ProductVersion "0.1.0-dev"`; `packaging/gramcred.iss` = `MyAppVersion "0.1.0"` / `MyAppDisplayVersion "0.1.0-dev"`. | **Medium** |
| R5 | **Proposed Qt APIs incompatible with installed PySide6 `6.11.1` / Qt `6.11.1`.** | (a) `QFont.setFeature("tnum", 1)` raises **`ValueError`** — must pass **`QFont.Tag.fromString("tnum")`**. (b) `QStyleHints.accessibility()` (`QAccessibilityHints`) exposes **no `motionPreference`** attribute — only `contrastPreference`. (c) CSS `box-shadow`, `transition`, `font-variant-numeric`, `line-height`, `letter-spacing` are ignored by Qt QSS. | **Medium** |
| R6 | **Over-scoped notification storage & sensitive-data leakage risk.** | Unconstrained notifications could leak financial amounts/prompts or introduce an unnecessary persistent SQLite schema table. | **Medium** |
| R7 | **Minor line-number drift in initial audit docs.** | `theme.py:678` → actual `710`; `admin.py:451,488` → actual `490,550`; `dashboard.py:372` → `373`. | **Low** |

---

## 2. Corrections Made Across Blueprint (`01`–`08`)

1. **SQLite & Background Workers (`01`, `05`, `06`, `07`, `08`):** Replaced naive shared-connection `QThreadPool` design with a **two-lane executor**:
   - **Lane 1 (`DbExecutor`, `maxThreadCount=1`):** Serializes all SQLite reads/writes on the single `:memory:` connection; requires guarding standalone repository reads under `get_connection_lock(conn)` first.
   - **Lane 2 (general `QThreadPool`):** Strictly non-SQLite file/CPU/crypto/LLM work returning immutable bytes/DTOs.
   - Added cooperative `threading.Event` cancel note (`QThreadPool.clear()` drops only unstarted tasks) and ordered `closeEvent()` drain **before** `vault.close(save=True)`.
2. **Financial Data Completeness (`01`, `02`, `05`, `06`, `07`, `08`):** Specified SQL pagination (`count_for_enterprise()`, `page_size=250`, hard max `500`, `Filtered` badge), DB-side integer minor-unit `SUM(amount_minor)` summaries across all matching rows (preserving exact `Decimal`/minor-unit math, never SQLite `REAL`), reversal exclusion matching `dashboard.py:379-385`, existing index reuse (`idx_transactions_ent_date`, `idx_transactions_reversal_of`), and bounded chart datasets.
3. **WCAG 2.2 AA Criteria (`03`, `06`, `07`, `08`):** Separated thresholds (`4.5:1` normal text, `3.0:1` large text, `3.0:1` non-text UI), added `border_control` (`#8391A4` Light `3.21:1` / `#66758E` Dark `3.30:1`), computed alpha-composited `sidebar_active_text` (`14.63:1` Light / `14.19:1` Dark), and removed blanket WCAG compliance claims.
4. **Version Consistency (`01`, `06`, `09`):** Cataloged all 5 version locations; locked rule against arbitrary version bumps. Recommended single authoritative source (`pyproject.toml` with PEP 440 version) feeding `importlib.metadata.version("gramcred")` + build-time generation/injection into `version_info.txt` and `ISCC.exe /DMyAppVersion=...`.
5. **Notification Architecture (`04`, `08`):** Defined 3-tier model (transient toast / in-memory session ring buffer max 50 / derived alerts from existing authoritative tables), `(event_code, entity_id, severity)` deduplication, strict RBAC + enterprise isolation, logout wipe, and zero-secret payload rules — **no new DB table**.
6. **Qt 6.11.1 API Verification (`03`, `04`, `07`, `08`):**
   - `QFont.setFeature(QFont.Tag.fromString("tnum"), 1)` verified (`Segoe UI` on Windows 11 already renders `111111` and `888888` at equal width `51.75px`).
   - Reduced motion via Win32 `SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION = 0x1042, ...)` (`ctypes`, verified `ok=1, enabled=True`) + Settings override.
   - `QChart.AnimationOption` verified (`NoAnimation=0`, `GridAxisAnimations=1`, `SeriesAnimations=2`, `AllAnimations=3`).
   - `QGraphicsDropShadowEffect` frameless margin/translucency requirement & `QGraphicsOpacityEffect` attach/detach lifecycle documented.
   - PyInstaller-safe checkbox checkmark strategy (absolute/resource SVG or `QProxyStyle`).
7. **Phase A Scope Tightening (`06`, `08`):** Locked Phase A exclusively to WCAG tokens, Dark-mode hardcoded palette fixes, checkbox checkmark, `Themeable` consistency, validated native elevation helper, and version-source decision. Explicitly deferred `TaskRunner`, `DbExecutor`, `AppEventBus`, `DataTable`, `CommandPalette`, `NotificationCenter`, `MotionController`, and screen redesigns.
8. **Line-Reference Accuracy (`01`, `02`, `03`, `06`, `08`):** Fixed `theme.py:678→710`, `admin.py:451,488→490,550`, `dashboard.py:372→373`.

---

## 3. Decisions Requiring Further Investigation (Before Implementation)

1. **Authoritative version format:** Confirm whether GramCred should stay **`0.1.0`** (clean PEP 440 final/MVP tag) or **`0.1.0.dev0`** (PEP 440 pre-release) before aligning `pyproject.toml`, `__init__.py`, `version_info.txt`, and `gramcred.iss` — *no change until owner decides.*
2. **Checkbox checkmark implementation:** Choose between a small `QProxyStyle` painter (zero temp files, perfect crispness at 100%–200% DPI) vs. bundled absolute SVG path in PyInstaller `_MEIPASS`.
3. **Standalone DB read locking timing:** Confirm whether to guard all standalone repository reads under `get_connection_lock(conn)` right at the start of Phase B (recommended) vs. keeping `DbExecutor` strictly sole owner with zero direct GUI `conn` access.
4. **Large-ledger benchmark:** Benchmark serialized `DbExecutor` at `50,000` synthetic transactions (`~55 MB` container) during Phase B before deciding whether the `:memory:` vault architecture needs future reconsideration.

---

## 4. Revised Acceptance Criteria (Gates)

- **Phase A Gate:**
  - Automated unit tests assert `>= 4.5:1` for normal-text semantic pairs, `>= 3.0:1` for large-text & non-text `border_control`/`border_focus`/chart pairs, and alpha-composited `sidebar_active_text` contrast.
  - Dark Mode `LoginDialog`, `RecoveryKeyDialog`, and `_CsvImportDialog` contain zero hardcoded `LIGHT_PALETTE` colors.
  - Checkboxes render a visible tick mark at 100%–200% DPI (dev and frozen builds).
  - Dead CSS `box-shadow` strings replaced with documented native `QGraphicsDropShadowEffect` helper (L2/L3 only).
  - Zero `TaskRunner`/`DbExecutor`/`DataTable`/`CommandPalette`/`NotificationCenter`/`MotionController` code or screen redesigns introduced in Phase A.
- **Phase B Gate:**
  - All standalone SQLite repo reads acquire `get_connection_lock(conn)` (or execute strictly inside `DbExecutor` `maxThreadCount=1`).
  - Zero `sqlite3.Connection` objects passed to Lane 2 `QThreadPool`.
  - Ordered `closeEvent()` cancel → drain both pools → `vault.close(save=True)` verified by shutdown stress test.
  - Financials displays accurate `COUNT(*)`, `page_size=250` pagination, `(Filtered)` badge, and SQL-computed integer minor-unit totals across **all** matching effective rows.

---

## 5. Recommendations Rejected & Why

| Rejected Proposal | Reason |
| --- | --- |
| **Worker-owned second SQLite connection per thread** | Impossible on the live `:memory:` encrypted vault without decrypting stale duplicate copies (or changing the entire DB architecture to on-disk encrypted pages). |
| **Assuming `get_connection_lock(conn)` alone secures `QThreadPool` reads** | Standalone repository reads currently bypass the lock, risking mid-transaction dirty reads and race errors. |
| **Removing `limit=500` / `5000` for unlimited in-memory loading** | Violates scalability and causes memory spikes / UI freezes on large enterprise ledgers. |
| **Persistent `notifications` SQLite table** | Adds schema migration/maintenance and privacy surface with no approved requirement for cross-restart inbox tracking. |
| **Using `QFont.setFeature("tnum", 1)` raw string** | Raises `ValueError` in PySide6 `6.11.1`; must use `QFont.Tag.fromString("tnum")`. |
| **Relying on `QAccessibilityHints.motionPreference`** | Does not exist in installed Qt `6.11.1`; must use Win32 `SPI_GETCLIENTAREAANIMATION` + Settings override. |
| **Arbitrarily bumping version beyond `0.1.0`** | Unauthorized release version change; reconcile single source first under owner direction. |
| **Expanding Phase A to include `TaskRunner` / `DataTable` / `CommandPalette`** | Mixes safe visual/token fixes with concurrency and data-model refactors, increasing regression risk. |
