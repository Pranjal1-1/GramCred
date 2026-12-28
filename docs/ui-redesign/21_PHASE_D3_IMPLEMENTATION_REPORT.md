# 21 — Phase D3 Implementation Report: Dashboard & Enterprises

**Status:** **COMPLETE & VERIFIED** — awaiting owner review before starting **D4**.  
**Date:** 2026-12-28  
**Repository:** `Pranjal1-1/GramCred` (`C:\GramCred`)  
**Branch:** `feature/gramcred-phase-b-technical-ux`  
**Accepted Committed Baseline:** Phase C5 `fe3aa7086704258a81b300af7009726b8d978844` (`fe3aa70`)  
**`master` (local & remote, untouched):** `e72d4e745fc2b5e8a722605bd70de4bdfb9ee783` (`e72d4e7`)  
**Git Actions Taken:** None (no commit, push, merge, rebase, or stash). D1 docs (`17`, `19`) and D2 report (`20`) remain unmodified.

---

## 1. Executive Summary

Phase D3 redesigned **Dashboard** and **Enterprises** onto the Calm Precision Fintech foundation established in Phases A–C and D2, while eliminating `O(N)` N+1 query scaling across both screens:

- **Batched SQL reads (zero schema changes):** Replaced per-enterprise loops with single `GROUP BY` / window-function queries in `SqliteTransactionRepository`, `SqliteRiskAssessmentRepository`, `SqliteForecastRepository`, and `SqliteEnterpriseRepository`. Dashboard refresh dropped from **`47` → `5` SQL queries (−89.4%)**; Enterprises refresh dropped from **`36` → `8` SQL queries (−77.8%)**; Enterprises theme toggle dropped from **`72` → `0` SQL queries (−100%, 3.7× faster)**; Enterprises inspector switching dropped from **`8` → `0` SQL queries (−100%)**.
- **Shared D2 component adoption:** Both screens now use `PageContainer`, `PageHeader(eyebrow=...)`, `FinancialValue` / `KpiCard.set_financial_value()`, `RiskBadge`, `RiskGaugeBar`, `DateRangePicker`, `DataTable` (with new optional `DecorationRole` SVG icon support), and upgraded `QtCharts`.
- **RBAC & state honesty:** Fixed a real permission-check gap in `AnalyticsService.build_dashboard_summary()` (now enforces `Permission.ENTERPRISE_READ` up front) and separated empty, filtered-empty, permission-restricted, partial-restriction, and runtime-error states across both screens.
- **Enterprise lifecycle & events:** Wired `EnterpriseCreated` / `EnterpriseUpdated` on `AppEventBus` (ID-only payloads, emitted strictly after authoritative persistence succeeds), added archive confirmation (`QMessageBox.question`), and added quick inspector drilldowns (`Financials`, `Forecasting`, `Risk`).
- **Quality gates:** **`229 passed`** in `323.16s` (**`92%` total coverage**; **`dashboard.py` `95%`**, **`enterprises.py` `93%`** up from `54%`, **`analytics_service.py` `95%`**), **Ruff clean**, **Mypy clean (`158` source files)**.

---

## 2. Scope Boundaries & Non-Changes

Strictly **in scope** (implemented):
- `DashboardPage` redesign (`dashboard.py`)
- `EnterprisesPage` & `EnterpriseDialog` redesign (`enterprises.py`)
- Read-only batched repository/service helpers, `to_date` passthrough, enterprise SQL sorting/pagination
- `DataTable` optional `DecorationRole` icon + `row_at_view()` proxy-safe helper
- `MainWindow` wiring for `navigate_requested` and `enterprises_page.set_event_bus()`
- Phase D3 integration tests, benchmark, visual QA matrix, and Blueprint `18` status update

Strictly **out of scope** (untouched):
- `financials.py`, `forecasting.py`, `risk.py`
- `record_repayment()` `limit=5000`
- DB schema migrations (still v11)
- Encryption, vault, authentication, RBAC role definitions, packaging
- `CommandPalette`, `NotificationCenter`, `MotionController`
- D1 docs `17`, `19` and D2 report `20`

---

## 3. Baseline Verification & Environment

- **Runtime:** Python `3.14.6`, SQLite `3.50.4`, PySide6/Qt `6.11.1`, Windows 11 (native `150%` DPI).
- **Git baseline verified:** `HEAD == origin/feature/gramcred-phase-b-technical-ux == fe3aa7086704258a81b300af7009726b8d978844`; `master == origin/master == e72d4e745fc2b5e8a722605bd70de4bdfb9ee783`.
- **Pre-D3 baseline preserved:** All 6 modified and 8 untracked D1/D2 files intact.

---

## 4. Files Changed (Phase D3)

| Layer | File | Summary |
|---|---|---|
| Domain | `src/gramcred/domain/entities/forecasting.py` | Added frozen `ForecastRunMeta` DTO (no `points` payload) |
| Domain | `src/gramcred/domain/ports/enterprise.py` | Added `sort`, `count_by_status()`, `list_sectors()` |
| Domain | `src/gramcred/domain/ports/financial.py` | Added `to_date` passthrough & batched summary/monthly-flow ports |
| Domain | `src/gramcred/domain/ports/risk.py` | Added `get_latest_for_enterprises()`, `count_latest_by_level()` |
| Domain | `src/gramcred/domain/ports/forecasting.py` | Added `get_latest_meta_for_enterprises()` |
| Infra | `src/gramcred/infrastructure/database/enterprise_repositories.py` | Allowlisted SQL `ORDER BY` sorting, `count_by_status()`, `list_sectors()` |
| Infra | `src/gramcred/infrastructure/database/financial_repositories.py` | Batched chunked (400 IDs/batch) integer `GROUP BY` summaries & monthly flows excluding reversals; `to_date` support |
| Infra | `src/gramcred/infrastructure/database/risk_repositories.py` | Batched `ROW_NUMBER()` latest-risk query + `count_latest_by_level()` without loading JSON payloads |
| Infra | `src/gramcred/infrastructure/database/forecast_repositories.py` | Batched `ROW_NUMBER()` latest-forecast metadata query |
| App | `src/gramcred/application/enterprise_service.py` | Added `EnterprisePageResult`, `list_enterprises_page()`, `count_by_status()`, `list_sectors()`, `sort` param |
| App | `src/gramcred/application/financial_service.py` | Added RBAC-gated `get_summaries_batch()`, `get_monthly_flows_batch()`, `to_date` passthrough |
| App | `src/gramcred/application/risk_service.py` | Added RBAC-gated `get_latest_batch()`, `count_latest_by_level()` |
| App | `src/gramcred/application/forecasting_service.py` | Added RBAC-gated `get_latest_meta_batch()` |
| App | `src/gramcred/application/analytics_service.py` | Rewrote `build_dashboard_summary()` to use batched reads + `ENTERPRISE_READ` guard + `to_date`; added `PortfolioPageView` & `build_enterprise_portfolio_page()` |
| UI DS | `src/gramcred/presentation/design_system/components/data_table.py` | Optional `ColumnDef.icon` (`DecorationRole`), clear auto-sort indicator until clicked, `row_at_view()` proxy-safe helper |
| UI | `src/gramcred/presentation/pages/dashboard.py` | Full D3 redesign (`PageContainer`, `PageHeader`, `DateRangePicker`, `FinancialValue`/`KpiCard`, `RiskBadge` legend, `DataTable` perf & recent tables, drilldowns, theme-safe repaint, error/restricted states) |
| UI | `src/gramcred/presentation/pages/enterprises.py` | Full D3 redesign (`PageContainer`, `PageHeader`, SQL-paginated `DataTable`, zero-SQL cached inspector with `QScrollArea`, `FinancialValue`, `RiskBadge`, `RiskGaugeBar`, drilldowns, archive confirmation, `AppEventBus` publishing) |
| Shell | `src/gramcred/presentation/main_window.py` | Wired `dashboard_page.navigate_requested`, `enterprises_page.navigate_requested`, and `enterprises_page.set_event_bus()` |
| Test | `tests/integration/test_ui_enterprises.py` | Updated legacy `QTableWidget.item()` assertion to `DataTable.model.row_at()` |
| Test | `tests/integration/test_phase_d3_dashboard_enterprises.py` | 8 integration tests covering batching equality, reversals, `to_date`, query counts, theme/selection 0-SQL, pagination, sorting, RBAC/error states, archive confirm, 5 dialog tabs, `AppEventBus` events |
| Docs | `docs/ui-redesign/18_PHASE_D_IMPLEMENTATION_BLUEPRINT.md` | Updated D2/D3 status rows |
| Docs | `docs/ui-redesign/21_PHASE_D3_IMPLEMENTATION_REPORT.md` | This report |

---

## 5. Dashboard Architecture & Features

- **Layout:** `PageContainer(scrollable=True)` + `PageHeader(eyebrow="Overview", title="Dashboard")` with a separate responsive filter card (`DateRangePicker` + enterprise `QComboBox`) so narrow `1024×660` windows never clip titles.
- **KPIs (`3×2` grid):** Preserves `_kpi_container` and all `_cards` keys for test compatibility. Monetary cards (`total_income`, `total_expense`, `net_cash_flow`, `outstanding_loans`) use `KpiCard.set_financial_value()` (`tnum` tabular numerals, exact minor units, `unavailable_text="Restricted"` when `!can_read_financials`).
- **Charts:** Uses D2 `IncomeExpenseBarChart`, `CashFlowLineChart`, and `RiskDonutChart` with built-in empty states (removed redundant `_bar_empty_lbl` / `_trend_empty_lbl`). Added compact grayscale-safe `RiskBadge` count strip (`Low · N`, `Medium · N`, `High · N`) synced cleanly across both `refresh()` and `apply_theme()`.
- **Tables:** Migrated `_perf_table` (`DataTable[EnterprisePerformanceRow]`) and `_recent_table` (`DataTable[Transaction]`). Risk column renders crisp SVG icon + text via `DecorationRole` (`shield_check` / `alert` / `risk` / `info`) — grayscale-distinct with zero widget bloat.
- **Drilldowns:** Header ghost links and `row_activated` signals emit `navigate_requested("enterprises" | "financials" | "risk")` wired in `MainWindow`.
- **States:** Distinct unbound/0-enterprise welcome `EmptyState`, `AuthorizationError` warning banner, partial financial restriction banner + `"Restricted"` KPIs, and unexpected runtime error danger banner.

---

## 6. Enterprises Architecture & Features

- **Layout:** `PageContainer(scrollable=False)` + `PageHeader(eyebrow="Portfolio", title="Enterprises")` with 4-card KPI strip, filter/sort card (`search`, `status`, `sector`, `sort`), and horizontal `QSplitter` pairing SQL-paginated `DataTable[Enterprise]` (`page_size=50`) with a scrollable `SectionCard` inspector (`QScrollArea` prevents vertical clipping at all heights/DPIs).
- **Columns (6 crisp columns):** `Code`, `Name` (`stretch=True`, tooltip includes full code + name + location), `Sector`, `Status` (SVG icon + text), `Net Cash Flow` (exact minor units, `tnum`, right-aligned), `Risk` (SVG icon + text, grayscale-safe). All 6 columns fit inside `1280×800` with zero horizontal scrollbar.
- **Zero-SQL inspector & theme toggle:** Single `build_enterprise_portfolio_page()` call caches `summaries`, `latest_risks`, and `latest_forecasts` dicts for the visible page. `_update_inspector()` uses `DataTable.row_at_view()` (proxy-sort safe!) and makes **zero SQL queries**. `apply_theme()` repaints all icons, badges, `FinancialValue`s, `RiskGaugeBar`, and `DataTable` foregrounds with **zero SQL queries**.
- **Event publishing boundary:** Following the existing `FinancialsPage` convention, `application/` remains **100% Qt-free**. `EnterprisesPage` holds an optional `AppEventBus` wired by `MainWindow.bind_services()` and publishes `EnterpriseCreated(ent.id)` / `EnterpriseUpdated(ent.id)` (ID-only, no duplicates, zero events on cancel/validation/auth error) strictly after `EnterpriseDialog.exec() == Accepted`.
- **Dialog & safety:** `EnterpriseDialog` preserves all 5 tabs (`Details`, `Financials`, `Forecast & Risk`, `History`, `Documents`), upgrades Financials tab KPIs to `set_financial_value()`, and adds `QMessageBox.question` confirmation before archiving (`No` preserves `ACTIVE`, `Yes` archives and keeps all history/revisions/documents).

---

## 7. Before vs. After Performance Benchmarks

Measured with `scratch/benchmark_phase_d3.py` on an identical reproducible SQLite fixture (**`15` enterprises, `1,505` transactions**, `5` loans, `12` risk assessments, `12` forecast runs, `1` archived unit), exact SQL statement counts captured via `conn.set_trace_callback()`, median of 5–7 runs:

| Operation | BEFORE SQL | AFTER SQL | SQL Δ | BEFORE Median (ms) | AFTER Median (ms) | Timing Δ |
|---|---:|---:|---:|---:|---:|---:|
| Dashboard initial bind | 48 | **6** | **−87.5%** | 26.48 ms | **24.01 ms** | −9.3% |
| Dashboard refresh | 47 | **5** | **−89.4%** | 25.27 ms | **23.61 ms** | −6.6% |
| Dashboard theme toggle (Dark↔Light) | 0 *(stale cells)* | **0** *(live repaint)* | fixed | 10.38 ms | 20.20 ms | +9.82 ms *(live repaint)* |
| Enterprises initial bind | 36 | **8** | **−77.8%** | 11.75 ms | 29.36 ms | +17.61 ms *(still 6× under 180 ms)* |
| Enterprises refresh | 36 | **8** | **−77.8%** | 11.70 ms | 23.89 ms | +12.19 ms *(still 7.5× under 180 ms)* |
| Enterprises theme toggle (Dark↔Light) | **72** | **0** | **−100%** | **25.67 ms** | **6.96 ms** | **−72.9% (3.7× faster)** |
| Enterprises inspector switch (2×) | **8** | **0** | **−100%** | 3.86 ms | **2.94 ms** | **−23.8%** |

*Honest note:* Every single operation stays far beneath the `180 ms` budget (`2.9–29.4 ms`). The modest `+12–17 ms` repaint overhead on `Enterprises` initial bind/refresh comes from richer `DataTable` `DecorationRole` icons, `FinancialValue` `tnum` labels, `RiskBadge`, and `RiskGaugeBar` widget styling, while eliminating `O(N)` query growth (`36` → `8` constant regardless of enterprise count) and making theme toggling **3.7× faster**.

---

## 8. Financial Correctness & Security Review

- All batched SQL queries use **exact integer `amount_minor`** sums (`COALESCE(SUM(CASE ...), 0)`), never SQLite `REAL` or Python floats.
- Reversed original transactions and `tx_type = 'reversal'` entries are excluded consistently across `aggregate_summaries_for_enterprises`, `aggregate_monthly_flows_for_enterprises`, and `list_recent_effective`, verified equal to single-enterprise `aggregate_summary()`.
- Enterprise `sort` keys use an explicit allowlist dict (`_ENTERPRISE_SORT_SQL`); all filter values remain parameterized; large `IN (...)` clauses chunk at 400 IDs.
- All new read methods use `connection_read(self._conn)` matching Phase B locking policy.
- Fixed real RBAC gap: `AnalyticsService.build_dashboard_summary()` now enforces `Permission.ENTERPRISE_READ` before querying enterprises.
- `AppEventBus` payloads carry only `enterprise_id` (zero financial values, names, or secrets).

---

## 9. Defects Found & Fixed During Phase D3

1. **Stale Dashboard table colors on theme toggle:** Fixed via `DataTable` `ForegroundRole` + `DecorationRole` emission.
2. **Enterprises theme toggle re-queried DB twice (`72` SQL):** Fixed — now `0` SQL.
3. **Enterprises `Name` column collapsed to ~30px + `Risk` clipped:** Caught in first visual QA screenshot; dropped redundant `Location` column (shown in inspector + `Name` tooltip), added `setMinimumSectionSize(72)`. All 6 columns fit cleanly at `1280×800`.
4. **Inspector `Updated:` line clipped vertically:** Caught in `06` screenshot; wrapped inspector body in frameless `QScrollArea` and added `QFormLayout` horizontal/vertical spacing.
5. **Proxy sort row mismatch on `_update_inspector(row)`:** Caught in `06` screenshot (`ENT-105` highlighted while `ENT-103` inspected); added `DataTable.row_at_view()` and cleared initial auto-sort indicator until user clicks a header.
6. **Dashboard `RiskBadge` legend text/a11y reset on theme toggle:** Caught by unit/integration test; added `_sync_risk_legend_badges()` called on both `refresh()` and `apply_theme()`.
7. **Missing `ENTERPRISE_READ` guard in `build_dashboard_summary()`:** Caught by RBAC test; added `self._require_permission(actor, Permission.ENTERPRISE_READ)`.

---

## 10. Visual QA Matrix & Screenshot Inventory

Captured via native Windows Qt (`QT_QPA_PLATFORM=windows:dpiawareness=0` + `QT_SCALE_FACTOR`) into `<artifact-dir>/phase_d3_qa/` and inspected visually via `read_file`:

| Screenshot | Verified Checks |
|---|---|
| `01_dashboard_light_1280x800.png` | Crisp `OVERVIEW` eyebrow, aligned filter bar, `INR 2,508,000.00` `tnum` KPIs, warning banner, sharp bar & line charts |
| `02_dashboard_dark_1280x800.png` | High-contrast dark slate surfaces, live emerald/coral chart colors, zero stale light backgrounds |
| `03_dashboard_narrow_1024x660.png` | No title clipping, crisp 3×2 KPI grid, horizontal filter row fits cleanly |
| `04_enterprises_light_1280x800.png` | All 6 columns fit with zero horizontal scroll, `tnum` alignment, `Active`/`Archived` & `Low`/`High`/`Unassessed` icons |
| `05_enterprises_dark_1280x800.png` | Balanced dark contrast, readable table headers, icons, and inspector |
| `06_enterprises_selected_inspector_1280x800.png` | `ENT-103` highlighted in table **and** shown in inspector (`High 90 / 100`, unclipped `Updated:`, crisp `Financials`/`Forecasting`/`Risk`/`View / Edit`) |
| `07_enterprises_empty_state_1280x800.png` | Clean zero-enterprise `EmptyState` with `New Enterprise` action |
| `08_risk_status_grayscale_1280x800.png` | All status (`check`, `lock`) and risk (`shield_check`, `risk`, `info`) icons clearly distinct in 8-bit grayscale |
| `09_high_dpi_200_enterprises.png` + `dpi_1p25` / `dpi_1p5` / `dpi_1p75` / `dpi_2p0` | Razor-sharp vector icons & typography across `100%`–`200%` DPI; graceful scrollbars when physical window is smaller than `minSize` in logical pixels |

---

## 11. Accessibility Review

- Meaningful `accessibleName` on filter controls, sort combo, buttons, tables, KPI cards, `FinancialValue`, `RiskBadge`, `RiskGaugeBar`, and inspector drilldowns.
- Dashboard `RiskBadge` count strip preserves `"Low risk: N enterprises"` / `"High risk: N enterprises"` across theme switches.
- Grayscale distinction confirmed visually (`08_risk_status_grayscale_1280x800.png`).
- Keyboard navigation works natively through `QTableView`, `QComboBox`, `DateRangePicker`, and `QPushButton`. *(Full screen-reader compliance with NVDA/Narrator has not been tested in this milestone.)*

---

## 12. Automated Verification Results

| Gate | Command | Result |
|---|---|---|
| Full regression suite | `.venv\Scripts\pytest.exe --cov=gramcred -q` | **`229 passed in 323.16s (0:05:23)`** |
| Total coverage | `--cov=gramcred` | **`92%`** (`12,915` stmts, `1,043` miss — up from `90%`) |
| `dashboard.py` coverage | `--cov=gramcred` | **`95%`** (`304` stmts, `16` miss) |
| `enterprises.py` coverage | `--cov=gramcred` | **`93%`** (`727` stmts, `51` miss — **up from `54%`**) |
| `analytics_service.py` coverage | `--cov=gramcred` | **`95%`** (`292` stmts, `14` miss) |
| `data_table.py` coverage | `--cov=gramcred` | **`93%`** (`229` stmts, `17` miss) |
| Ruff | `.venv\Scripts\ruff.exe check .` | **`All checks passed!`** |
| Mypy | `.venv\Scripts\mypy.exe src tests` | **`Success: no issues found in 158 source files`** |

---

## 13. Known Residual Observations & Minor Polish

1. At `1280×800` (`100%` DPI), long enterprise names in the `Name` column elide after ~10 characters (e.g., `"Ganga ..."`), while full names display immediately in tooltips and the right inspector header. Tightening `QTableView` horizontal cell padding or shifting splitter ratio to `[760, 290]` in a later polish pass would reveal more text.
2. `175%` / `200%` DPI captures at fixed `1280×800` physical pixels yield logical viewports below `minSize` (`1024×660`), so Qt appropriately displays scrollbars inside `DataTable` and the inspector `QScrollArea`.
3. `QA` script passes `auth=None` so `SettingsPage` logs a harmless `shell_router.bind_failed` warning during screenshot capture; production bootstrap passes full `AuthService`.
4. `record_repayment()` `limit=5000` remains intentionally unchanged as documented outside Phase D.
5. `EnterprisesPage` still executes synchronous batched SQL (~`24 ms` on 15/1,505) on the GUI thread; if future enterprise counts grow into thousands, route `build_enterprise_portfolio_page()` through `DbExecutor`.

---

## 14. Git State Confirmation

- **Branch:** `feature/gramcred-phase-b-technical-ux`
- **Local / Remote `HEAD`:** `fe3aa7086704258a81b300af7009726b8d978844` (no commits made in D3)
- **Local / Remote `master`:** `e72d4e745fc2b5e8a722605bd70de4bdfb9ee783` (untouched)
- **Preserved files:** All D1 docs (`17`, `18`, `19`), D2 files & report (`20`), and D3 changes in working tree.

---

## 15. Readiness

Phase D3 is **complete, verified, and stopped cleanly** per milestone boundary. Do **not** begin Phase D4 (`Financials`) until explicit owner approval is granted.
