# 06 — Implementation Roadmap & Acceptance Criteria

**Strategy:** Incremental, low-risk, verified milestones — never a big-bang rewrite. Separate **technical/architecture work** from **visual polish** so regressions stay isolated and easy to bisect.

---

## 1. Priority Matrix

| Priority | Item | Category | Primary Impact |
| --- | --- | --- | --- |
| **P0** | Fix hardcoded `LIGHT_PALETTE` in `auth_dialogs.py` & `_CsvImportDialog` | Visual / Dark Mode | Dark Mode startup & CSV preview legibility |
| **P0** | Upgrade `text_tertiary`, Light `success`, and `border_control` tokens for WCAG 2.2 AA (`4.5:1` normal / `3.0:1` large & non-text UI) | Design System / A11y | Fixes mathematically failing small-text & control-border contrast |
| **P0** | Add SVG/`QProxyStyle` checkmark to `QCheckBox::indicator:checked` (`theme.py:710`) | Visual / Usability | Clear ticked vs. unticked state |
| **P0** | Replace silent `limit=500` cap in Financials & `limit=5000` in Dashboard with **SQL pagination (`COUNT(*)` + `page_size=250`), DB-side aggregation & bounded chart datasets** (never unlimited loading) | Correctness / Trust | Prevents incomplete financial figures without blowing up RAM |
| **P1** | Centralize `AnalyticsService.build_dashboard_summary()` & remove reversal logic from UI pages | Architecture | Single source of truth for exact minor-unit financial math |
| **P1** | Build two-lane `TaskRunner` (serialized `DbExecutor` + non-SQLite `QThreadPool`), guard standalone repo reads under `get_connection_lock(conn)`, replace `ai_assistant.py:576` `processEvents()` | Performance / Safety | Zero GUI freezes without risking concurrent SQLite reads |
| **P1** | Lazy page hydration + `AppEventBus` invalidation | Performance / UX | Faster login & always-fresh cross-page totals |
| **P1** | Build `DataTable` (`QTableView` + `QAbstractTableModel` + sort proxy) for Financials, Enterprises, Admin | Scalability / UX | True numeric/date sorting & large-dataset speed |
| **P1** | Implement real `CommandPalette` (`Ctrl+K`) & `NotificationCenter` (TopBar bell) | Global Shell UX | Replaces placeholder toast; instant navigation |
| **P1** | Add icon+text `RiskBadge`, compact chart Y-axis labels, and chart hover tooltips | Data Presentation | Colorblind-safe risk + readable INR chart scales |
| **P1** | Expose `Verify Backup` / `Restore Backup` in Admin UI + remove direct repo imports | Architecture / UX | Complete recovery workflow in UI |
| **P1** | Add `QDateEdit` calendar picker & inline `Reverse Entry` action in Financials | Core Workflow UX | Fewer typos, discoverable immutable corrections |
| **P2** | Native `MotionController` (`QPropertyAnimation`, reduced-motion aware) | Interaction Polish | Smooth Apple-inspired transitions |
| **P2** | Native `ChatMessage` widget cards & compact AI header | AI Experience | Copy button, deep links, more chat reading height |
| **P2** | Settings section navigation & deduplicate `preferences.json` write | Usability | Clean navigation, single write path |
| **P2** | Documents drag-and-drop + safe in-memory image thumbnail preview | Productivity | Faster encrypted attachment workflows |
| **P3** | Automated visual regression diffs & Analytics enterprise side-by-side compare | Future Polish | Long-term UI confidence & executive insights |

---

## 2. Recommended Phased Rollout

*(Order chosen so foundation → shell → correctness/perf infrastructure precede screen-level polish, avoiding rework across 12 pages.)*

### Phase A — Design Foundation & P0 Theme/Visual Bug Fixes *(Tightly Scoped)*
- **In Scope:**
  - `tokens.py`, `theme.py`, `icons.py`, `auth_dialogs.py`, `financials.py` (`_CsvImportDialog`), `Themeable` protocol.
  - WCAG 2.2 AA token corrections (`text_tertiary`, Light `success`, new `border_control`) + automated contrast tests for normal text (`>= 4.5:1`), large text (`>= 3.0:1`), non-text UI (`>= 3.0:1`), and alpha-composited pairs.
  - Dark-mode hardcoded `LIGHT_PALETTE` fixes in `LoginDialog`, `RecoveryKeyDialog`, and `_CsvImportDialog`.
  - PyInstaller-safe SVG / `QProxyStyle` checkbox checkmark rendering (`theme.py:710`).
  - Theme consistency (`Themeable` protocol + passing active palette to dialogs including `EnterpriseDialog`).
  - Validated native elevation helper (`QGraphicsDropShadowEffect` for L2/L3 popovers/modals, replacing dead CSS `ELEVATION` strings).
  - Version-source investigation & documented ADR decision *(no arbitrary release bump, no speculative build rewrite during Phase A)*.
- **Explicitly OUT of Scope for Phase A:** `TaskRunner`, `DbExecutor`, `AppEventBus`, `DataTable`, `CommandPalette`, `NotificationCenter`, `MotionController`, pagination/service refactors, or any screen redesigns.
- **Dependencies:** Owner review & approval of `09_TECHNICAL_REVIEW_AND_DECISIONS.md`.
- **Acceptance criteria:** Automated tests verify target semantic token pairs (normal `>= 4.5:1`, large & non-text `>= 3.0:1`) and rendered alpha-composited sidebar/badge combinations; Dark Mode `LoginDialog`/`RecoveryKeyDialog`/`_CsvImportDialog` show crisp contrast; checkboxes render visible checkmarks in frozen & dev modes; zero unrelated architectural changes.

### Phase B — Technical UX & Data Completeness Infrastructure (`DbExecutor`, `TaskRunner`, `AppEventBus`, `DataTable`)
- **Scope:** New `tasks.py` (two-lane `DbExecutor` `maxThreadCount=1` + general non-SQLite `QThreadPool`), `event_bus.py`, `data_table.py`, `LoadingState`/`ErrorState`, standalone read locking under `get_connection_lock(conn)`, `AnalyticsService.build_dashboard_summary()`, `FinancialService` paginated query + `count_for_enterprise()`, and `AdminService`.
- **Work:** Implement serialized `DbExecutor` + non-SQLite IO pool with `threading.Event` cancel flags, generation tokens, 180ms delayed skeleton, and ordered `closeEvent()` drain before `vault.close()`; lock standalone SQLite repo reads; remove reversal-filtering from `dashboard.py`/`analytics.py`/`forecasting.py`; add SQL pagination (`page_size=250`, max `500`, `COUNT(*)`, `Filtered` indicator) + DB-side integer minor-unit aggregates + bounded chart datasets; route `AdminPage` reads via `AdminService`.
- **Dependencies:** Phase A.
- **Acceptance criteria:** Zero `QApplication.processEvents()` calls; recording a transaction auto-marks Dashboard/Analytics/Risk dirty and updates them on visit; Financials paginates accurately with exact totals across all matching rows (never unlimited loading); concurrent read/write/shutdown stress tests pass cleanly.

### Phase C — Application Shell (`Sidebar`, `TopBar`, `StatusBar`, `CommandPalette`, `NotificationCenter`)
- **Scope:** `main_window.py`, `sidebar.py`, `top_bar.py`, `status_bar.py`, new `command_palette.py`, new `notification_center.py`.
- **Work:** Live `Ctrl+K` `CommandPalette` (RBAC-filtered), persistent `NotificationCenter` bell popover, dynamic `StatusBar` vault/encryption state, `Ctrl+1..9` tooltip hints, lazy theme repaint for hidden pages.
- **Dependencies:** Phases A & B.
- **Acceptance criteria:** `Ctrl+K` opens palette and jumps to any page/enterprise/guide; `StatusBar` reflects real vault state including persistence error state; zero placeholder toasts remain.

### Phase D — Core Financial Experience (Dashboard, Enterprises, Financials, Forecasting, Risk)
- **Scope:** 5 core screens + `charts.py` + `FinancialValue` + `RiskBadge` + `DateRangePicker`.
- **Work:** Compact currency Y-axes & hover tooltips on all `QtCharts`, tabular numerals, click-through drilldowns from Dashboard/Enterprises, `QDateEdit` + inline `Reverse Entry` in Financials, smart default enterprise on Forecasting, icon+text WCAG `RiskBadge` on Risk.
- **Dependencies:** Phases B & C.
- **Acceptance criteria:** All 5 pages load asynchronously if >180ms, zero business-logic duplication in UI, Risk badges distinguishable in grayscale.

### Phase E — Intelligence, Productivity, Admin & Settings
- **Scope:** Analytics, Reports, Documents, AI Assistant, Knowledge, Administration, Settings.
- **Work:** Humanized categories + inline proportion bars on Analytics; non-truncating report title + Copy SHA-256 + Open Folder on Reports; async attach/export + in-memory image preview on Documents; native `ChatMessage` widgets + compact header on AI; responsive narrow-width collapse on Knowledge; async `Verify/Restore Backup` + privilege strip on Admin; left-rail sub-nav + deduplicated theme write on Settings.
- **Dependencies:** Phases B & C.
- **Acceptance criteria:** Zero synchronous file/backup/AI blocking on GUI thread; Settings saves `preferences.json` once per change; Verify/Restore backup flows work end-to-end with confirmations.

### Phase F — Native Qt Motion & Accessibility Polish
- **Scope:** New `motion.py` (`MotionController`), `Sidebar`, `Toast`, `RiskGaugeBar`, `CommandPalette`, dialogs.
- **Work:** Restrained transitions (`140–240 ms` `OutCubic`), Windows reduced-motion detection + Settings toggle, explicit `setAccessibleName()` on all icon-only buttons, keyboard Tab-order audit across all 12 screens.
- **Dependencies:** Phases C–E.
- **Acceptance criteria:** Smooth 60fps feel at 150% DPI, instant swaps when reduced-motion is enabled, zero trapped keyboard focus.

### Phase G — Final Visual QA, Regression & Release Verification
- **Scope:** Automated tests + real Windows 10/11 scaling checks + packaging rebuild.
- **Work:** Add contrast unit tests, pagination tests, async worker cancellation tests, keyboard navigation tests; execute `07_VISUAL_QA_CHECKLIST.md` at 100%, 125%, 150%, 200% DPI; rebuild `GramCred.exe` + `GramCred-Setup-0.1.0-x64.exe` and verify clean smoke launch.
- **Dependencies:** Phases A–F.
- **Acceptance criteria:** All pytest/ruff/mypy gates green, zero P0/P1 defects open, signed/unsigned release status documented honestly.

---

## 3. Key Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Thread-safety regressions on live `:memory:` SQLite | Use single-thread `DbExecutor` (`maxThreadCount=1`), guard **all** standalone reads with `get_connection_lock(conn)`, never pass `conn` to Lane 2 IO pool, drain both pools before `vault.close()`. |
| Visual flicker from `QGraphicsOpacityEffect` on `QtCharts` | Attach opacity effect only during 140ms transition and detach on `finished`; disable on charts if GPU artifacts appear. |
| Breaking existing UI test hooks (`_table`, `_summary_label`, col 3 `"Yes"`, `_diag_view`) | Preserve documented test hook attributes or update tests atomically in the same commit as each refactor. |
| Scope creep into business logic | Keep financial math, encryption, RBAC, and migration modules strictly untouched except read-only DTO helpers. |
