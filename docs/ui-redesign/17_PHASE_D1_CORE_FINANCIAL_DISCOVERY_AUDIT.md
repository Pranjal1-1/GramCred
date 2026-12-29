# 17 — Phase D1 Core Financial Discovery & Audit

**Status:** **DISCOVERY & AUDIT COMPLETE** — no production code, tests, or packaging files modified.  
**Repository:** `Pranjal1-1/GramCred`  
**Branch:** `feature/gramcred-phase-b-technical-ux`  
**Verified HEAD (Local & Remote):** `fe3aa7086704258a81b300af7009726b8d978844` (`fe3aa70`)  
**`master` (Local & Remote, untouched):** `e72d4e745fc2b5e8a722605bd70de4bdfb9ee783` (`e72d4e7`)  
**Commit History Verified:** `fe3aa70` (Phase C) → `3630881` (Phase B) → `4a41bd7` (Phase A) → `e72d4e7` (`master`)  
**Runtime Baseline:** Python `3.14.6` · PySide6/Qt `6.11.1` · SQLite `3.50.4` (`threadsafety=3`) · Windows 11  
**Test Baseline (from Phase C5):** `207 passed`, `90%` coverage (`11,905` stmts, `1,202` miss), Ruff clean, Mypy clean (`153` files).

---

## 1. Architecture & Reusable Component Inventory

All five core financial screens sit inside GramCred's 4-layer modular monolith (`presentation` → `application` → `domain` → `infrastructure`), hosted by `MainWindow` / `PageRegistry` (`shell_router.py`). Phase A–C assets verified in source:

| Asset | Verified Path | Current State | Phase D Readiness |
| --- | --- | --- | --- |
| Design tokens | `src/gramcred/presentation/design_system/tokens.py` | Light & Dark `ColorPalette`, WCAG AA `text_tertiary`/`border_control`, `risk_low`/`risk_medium`/`risk_high`, `chart_*` series | Ready (preserve tokens) |
| Formatters | `src/gramcred/presentation/design_system/formatters.py` | `format_currency`, `format_compact_currency`, `format_date_human`, `format_datetime_human`, `format_evidence_text`, `humanize_label` | **Gap:** `format_currency` accepts `int \| float` (`L20`); `format_compact_currency` converts via `float()` (`L31`) — unused by `QtCharts` Y-axes |
| Core widgets | `src/gramcred/presentation/design_system/components/widgets.py` | `StatusBadge`, `SectionCard`, `KpiCard`, `RiskGaugeBar`, `Banner`, `ToastNotification` | **Gaps:** `KpiCard` lacks `tnum` & a11y; `RiskGaugeBar` lacks severity icon/text & a11y; no `FinancialValue`, `RiskBadge`, or `DateRangePicker` |
| DataTable | `src/gramcred/presentation/design_system/components/data_table.py` | `ColumnDef[T]`, `TypedTableModel[T]` (verified `QFont.Tag.fromString("tnum")`), `SortProxyModel` (`UserRole`), pagination bar, `Filtered` badge, `EmptyState`, loading/error strip | Ready — only `FinancialsPage` uses it today |
| Shell layout | `components/page_container.py`, `components/page_header.py` | Opt-in `PageContainer(scrollable=..., max_width=...)`, `PageHeader(eyebrow=...)`, wrapping title/subtitle | Ready — **0 of 5** screens adopted yet |
| Charts | `src/gramcred/presentation/design_system/charts.py` | `IncomeExpenseBarChart`, `CashFlowLineChart`, `ForecastBandChart`, `RiskDonutChart` | **Gaps:** Raw `%.0f` Y-axes, zero hover tooltips, zero built-in empty state, `ForecastBandChart` lacks `currency`, animation option not pinned to `NoAnimation` |
| Async & Events | `db_executor.py`, `task_runner.py`, `event_bus.py` | Single-lane `DbExecutor` (`max=1`), `TaskRunner` (`2–4` threads), `AppEventBus` (10 typed events, `owner`-scoped auto-cleanup) | **Gap:** **0 of 5** screens use `DbExecutor`; only `FinancialsPage` publishes `TransactionRecorded` |

### Phase B–C Infrastructure Adoption Matrix (5 Screens)

| Screen | `PageContainer` | `PageHeader.eyebrow` | `DataTable` | `DbExecutor` | `AppEventBus` Publish | Existing Test Coverage (Phase C5) |
| --- | :---: | :---: | :---: | :---: | :---: | ---: |
| **Dashboard** (`dashboard.py`, 501 lines) | No (manual `QScrollArea`) | No | No (`QTableWidget` ×2) | No | Consumer only (via `MainWindow`) | **`91%`** (`292` stmts) |
| **Enterprises** (`enterprises.py`, 815 lines) | No | No | No (`QTableWidget` ×1 + dialog ×3) | No | **Missing** (`EnterpriseCreated`/`Updated`) | **`54%`** (`523` stmts — **lowest in repo**) |
| **Financials** (`financials.py`, 710 lines) | No | No | **Yes** (ledger; preview `QTableWidget`) | No | Partial (`TransactionRecorded` only; no `TransactionReversed`) | **`85%`** (`407` stmts) |
| **Forecasting** (`forecasting.py`, 416 lines) | No (manual `QScrollArea`) | No | No (`QTableWidget` ×1) | No | **Missing** (`ForecastCreated`) | **`88%`** (`260` stmts) |
| **Risk** (`risk.py`, 472 lines) | No (manual `QScrollArea`) | No | No (`QTableWidget` ×2) | No | **Missing** (`RiskAssessmentCompleted`) | **`90%`** (`304` stmts) |

---

## 2. Screen-by-Screen Audits (Verified Source References)

### 2.1 Dashboard — `src/gramcred/presentation/pages/dashboard.py` (501 lines)

- **Data sources & flow:**
  - `DashboardPage.refresh()` (`L319-L497`) calls `analytics.build_dashboard_summary(actor, enterprise_id=..., from_date=cutoff)` (`analytics_service.py:173-300`), which performs SQL-side minor-unit aggregation via `FinancialService.get_summary()`, `get_monthly_flows(max_months=24)`, and `list_recent_effective(limit=8)`.
  - Enterprise selector populated via `enterprises.list_enterprises(actor, limit=500)` (`L304`).
- **Layout & hierarchy:** Manual `QScrollArea` (`L128-L135`, margins `24/20/24/24`) → `PageHeader` with `_date_combo`, `_ent_combo`, `_refresh_btn` → `EmptyState` → 3×2 `KpiCard` grid (`L181-L196`) → contextual `Banner` (`L199-L200`) → `IncomeExpenseBarChart` + `CashFlowLineChart` (`L202-L234`) → `Enterprise Performance` `QTableWidget` (5 cols) + `RiskDonutChart` (`L236-L265`) → `Recent Transactions` `QTableWidget` (6 cols, `L267-L290`).
- **Confirmed defects:**
  - **D-06a (`P2`, Stale theme colors):** `apply_theme()` (`L113-L121`) does **not** recolor foreground `QColor` cells inside `_perf_table` (`L451-L473`) or `_recent_table` (`L491-L497`), leaving Light-mode ink after switching to Dark until next `refresh()`.
  - **D-06b (`P2`, Color-only risk label):** `_perf_table` column 4 (`L467-L473`) uses colored text only (`High (75)`), lacking semantic icon + text badge.
  - **D-06c (`P2`, Missing drilldowns):** Neither KPI cards, `_perf_table`, nor `_recent_table` emit navigation/drilldown signals to `Enterprises`, `Financials`, or `Risk`.
  - **D-06d (`P2`, No custom date range):** `_date_combo` (`L59-L65`) supports only 5 fixed presets (`all`, `30`, `90`, `180`, `ytd`); no custom start/end date picker.
  - **D-06e (`P3`, Float display ratio & raw chart Y-axes):** `margin_hint` uses float division (`L374`: `(net_cash_flow / total_income) * 100` — display percentage only, not monetary sum); charts display raw `%.0f` Y-axes without compact INR or hover tooltips.
  - **D-06f (`P3`, Shell standardization):** Manual `QScrollArea` wrapper; no `PageContainer` or `PageHeader.eyebrow`.
- **Financial integrity & RBAC:** Preserves `can_read_financials` (`L361-L386`, renders `"Restricted"` when unauthorized). Uses SQL minor-unit totals with reversals excluded (`financial_repositories.py:345-395`). **Zero duplicated reversal math** on Dashboard.
- **Loading / error states:** Shows `EmptyState` on `AuthorizationError` or zero enterprises (`L335-L343`); lacks a distinct **permission-restricted** vs **zero-enterprises** empty message, and lacks an inline error banner or async loading indicator.

### 2.2 Enterprises — `src/gramcred/presentation/pages/enterprises.py` (815 lines)

- **Data sources & flow:**
  - `EnterpriseService` (`list_enterprises`, `create_enterprise`, `update_enterprise`, `archive_enterprise`, `restore_enterprise`, `get_history`, `list_documents`).
  - Cross-service reads via optional `self._app_services`: `financials.get_summary()`, `financials.list_transactions(limit=25)`, `risk.list_assessments(limit=1)`, `forecasting.list_runs(limit=1)`.
- **Layout & hierarchy:** `QVBoxLayout` (`24/20/24/20`, `L418-L420`) → `PageHeader` (`Refresh`, `New Enterprise`) → 4 `KpiCard` strip → search/status/sector/sort filter bar → `QSplitter` with 7-col `QTableWidget` + right `SectionCard` detail inspector (`L510-L575`). Multi-tab `EnterpriseDialog` (`Details`, `Financials`, `Forecast & Risk`, `History`, `Documents`, `L74-L110`).
- **Confirmed defects:**
  - **D-02a (`P1`, N+1 DB queries + duplicate list fetch):** `refresh()` (`L591-L654`) calls `list_enterprises(limit=500)` **twice** (unfiltered `all_ents` + filtered `rows`) and inside `for e in all_ents:` calls `get_summary()` + `list_assessments(limit=1)` synchronously (**`2N + 2` SQLite queries** — e.g., `1,002` queries for 500 enterprises!).
  - **D-02b (`P1`, `apply_theme()` triggers full DB reload):** `apply_theme()` (`L406-L414`) calls `self.refresh()` solely to repaint `QColor` table cells — executing `2N + 2` queries on every theme toggle!
  - **D-02c (`P1`, Selection causes 3 sync DB queries per click/keypress):** `_update_inspector(row)` (`L729-L760`) re-queries `get_summary`, `list_assessments`, and `list_runs` on every `currentCellChanged` event.
  - **D-02d (`P1`, Missing `AppEventBus` publish):** Creating, editing, archiving, or restoring an enterprise inside `EnterpriseDialog` (`L326-L369`) never publishes `EnterpriseCreated` / `EnterpriseUpdated`, leaving `Dashboard`, `Financials`, `Forecasting`, `Risk`, `Analytics`, `Documents`, and `AI Assistant` stale!
  - **D-02e (`P2`, Color-only Risk & Status cells, raw `QTableWidget`, no pagination):** `_table` (`L504-L520`) uses `QTableWidget` (no `DataTable[Enterprise]`, no pagination, no `tnum` on Net Cash Flow, color-only Status/Risk text).
  - **D-02f (`P2`, Lowest test coverage in repo — `54%`):** `523` stmts, `241` missed (`EnterpriseDialog` tabs, filters, sorting, inspector, RBAC largely untested).
  - **D-02g (`P2`, Missing quick navigation to child views):** Inspector has only `View / Edit`; no direct `Open Financials` / `Run Forecast` / `Inspect Risk` drilldown buttons.
  - **D-02h (`P3`, Archive/restore lacks confirmation):** `_toggle_archive()` (`L358-L369`) archives immediately without a confirmation dialog.
- **Note:** `EnterpriseDialog` uses `QMessageBox.warning` for validation errors and preserves entered values cleanly on failure (`L354-L356`).

### 2.3 Financials — `src/gramcred/presentation/pages/financials.py` (710 lines)

- **Data sources & flow:**
  - Uses `FinancialService.get_summary()` (`L604`), `list_transactions_page()` (`L634`, SQL `LIMIT/OFFSET`, default `page_size=250`, hard clamp `500`, deterministic `id` tie-breakers in `financial_repositories.py:290-334`), `record_transaction()`, `preview_csv_import()`, `commit_csv_import()` (batched via `batch_commit_hooks()`).
  - Already migrated to `DataTable[Transaction]` in Phase B5 (`L542-L552`) and publishes `TransactionRecorded` (`L683`).
- **Confirmed defects:**
  - **D-03a (`P1`, Raw `QLineEdit` date field):** `_TransactionDialog` (`L121-L123`) uses plain `QLineEdit(date.today().isoformat())` instead of a native `QDateEdit` with calendar popup and ISO validation.
  - **D-03b (`P1`, No inline Reverse / Correct Entry UI):** `FinancialService.reverse_transaction()` (`financial_service.py:326-369`) and `correct_transaction()` (`L371-L426`) are fully implemented with RBAC (`Permission.FINANCIAL_CORRECT`), immutability, linked `reversal_of_id`, and audit logging — **yet `FinancialsPage` exposes zero UI control to reverse or inspect reversed entries!** `TransactionReversed` event (`event_bus.py:55`) is never published anywhere in `src/`.
  - **D-03c (`P1`, Missing date-range filter & summary scoping):** `FinancialService.list_transactions_page()` (`L197-L205`) and `aggregate_summary()` (`financial_repositories.py:336-380`) already accept `from_date` and `to_date` — **yet `FinancialsPage` exposes no date filter UI** (`L454-L496`). When added in D4, `get_summary()` **must** pass the identical `from_date`/`to_date` so KPI totals stay authoritative across all matching records (never computed from the visible page!).
  - **D-03d (`P2`, Hardcoded `accounts[0].id`):** `_open_tx_dialog()` (`L665-L672`) and `_open_csv_dialog()` (`L690-L698`) silently pick `accounts[0]` (or auto-create `"Primary Cash"`) with no account selector dropdown when multiple accounts exist.
  - **D-03e (`P2`, Duplicate pagination/summary text):** Both `_count_label` (`L504, L654-L659`) and `DataTable._range_label` (`data_table.py:254, 305`) render `"Showing 1-250 of N"`. `_summary_label` duplicates the 4 `KpiCard`s *(note: preserve `_summary_label` text for existing integration tests or update tests intentionally in D4!)*.
  - **D-03f (`P2`, Reversal rows lack visual link/badge):** `REVERSAL` entries appear in the ledger with no badge or tooltip indicating `"Reversal of <id>"` / `"Reversed"`.
  - **D-03g (`P2`, No error/permission handling in `_reload_ledger()`):** `_reload_ledger()` (`L587-L616`) calls `get_summary()` and `refresh()` calls `list_enterprises()` without `try/except AuthorizationError` (unlike `_load_current_page()` which catches errors cleanly at `L643`).
  - **D-03h (`P3`, `_CsvImportDialog` preview table + `limit=5000` note):** `_preview_table` uses `QTableWidget` (acceptable for small ephemeral preview; `apply_theme` already works properly since Phase A). Separately carried from Phase B: `FinancialService.record_repayment()` still reads up to `5,000` rows — **out of scope for Phase D** (documented, not altered).
- **Verified financial correctness:** Exact `Decimal` parsing (`parse_amount_minor`), integer minor-unit SQL `SUM(amount_minor)` (zero SQLite `REAL`), reversals excluded symmetrically in `aggregate_summary` and `aggregate_monthly_flows` (`financial_repositories.py:345-351, 398-403`).

### 2.4 Forecasting — `src/gramcred/presentation/pages/forecasting.py` (416 lines)

- **Data sources & flow:**
  - `ForecastingService.list_runs(actor, ent_id, limit=20)` (`L275`), `run_forecast(actor, enterprise_id=..., dataset_id=..., horizon_months=horizon)` (`L401-L406`).
  - Built-in offline model: `MovingAverageForecastModel(window=3)` (`forecasting_models.py:22-82`), supporting `horizon_months` `1..36` with 80% normal residual-std interval (`1.28 * std_dev * sqrt(step)`).
  - Time-aware holdout backtest: `evaluate_backtest()` (`forecasting_models.py:85-113`), returning `None` when `len(series) <= eval_periods` (needs `>= 3` monthly periods for `eval_window >= 1`).
- **Confirmed defects:**
  - **D-04a (`P1`, Legacy `limit=5000` Python reversal loop!):** `_display_run()` (`L345-L363`) calls `self._services.financials.list_transactions(self._actor, enterprise_id, limit=5000)` and **manually re-implements reversal filtering in Python**! Phase B4 already added SQL-aggregated `FinancialService.get_monthly_flows()` specifically to replace this exact anti-pattern.
  - **D-04b (`P1`, Synchronous pipeline build + forecast execution on GUI thread):** `_run_forecast()` (`L388-L410`) runs `pipeline.build_feature_dataset()` + `forecasting.run_forecast()` synchronously on the GUI thread without loading feedback or `DbExecutor`.
  - **D-04c (`P1`, Missing `ForecastCreated` publish):** `_run_forecast()` never publishes `ForecastCreated(ent_id, run.id)` on `AppEventBus`, leaving `Dashboard` and `Enterprises` stale.
  - **D-04d (`P2`, Hardcoded `"(INR)"` & missing currency propagation):** Schedule card subtitle hardcodes `"(INR)"` (`L195`), and `ForecastBandChart.set_data()` (`charts.py:216-225`) takes no `currency` argument.
  - **D-04e (`P2`, Insufficient-data & model assumptions under-explained):** When `run.metrics is None` (`< 3` periods) or `data_stale=True`, warnings are buried in muted text rather than a clear contextual banner showing exact period count (`n`), model window (`w=3`), and 80% interval assumption.
  - **D-04f (`P2`, Raw `QTableWidget`, no `tnum`, no chart tooltips/empty state):** `_table` (`L197-L209`) lacks tabular numerals; `_band_chart` shows raw `%.0f` Y-axis without compact INR or hover tooltip.
  - **D-04g (`P3`, Hardcoded `location_key="default"`, `commodity="general"`, `start_date="2020-01-01"`):** Documented clearly in `_run_forecast()` (`L395-L400`); do NOT fabricate scenario controls that backend doesn't support.

### 2.5 Risk — `src/gramcred/presentation/pages/risk.py` (472 lines)

- **Data sources & flow:**
  - `RiskService.assess_risk()` (`risk_service.py:48-199`) & `list_assessments(limit=20)` (`risk.py:372`).
  - Verified deterministic rules & thresholds (`domain/entities/risk.py:19-26` + `risk_service.py:67-147`):
    - **Bands:** `LOW < 35` · `MEDIUM 35–69` · `HIGH >= 70`.
    - **Rules:** `NEGATIVE_NET_CASH_FLOW` (`+35`), `VOLATILE_CASH_FLOW` (`+25`, positive-months ratio `< 0.50`), `HIGH_DEBT_TO_INCOME` (`+30`, DTI `> 0.60`, or `10.0` if `total_income == 0`), `STALE_EXTERNAL_DATA` (`+10`).
    - Optional hybrid classifier (`0.6 * rule + 0.4 * model`) when plugged in.
- **Confirmed defects:**
  - **D-05a (`P1`, N+1 synchronous DB queries + `apply_theme()` DB reload!):** `_populate_portfolio_overview()` (`L287-L348`) loops up to 500 enterprises calling `list_assessments(limit=1)` + `get_summary()` (`2N + 1` queries), AND `apply_theme()` (`L88-L90`) invokes it on every theme toggle!
  - **D-05b (`P1`, Color-only severity indicators):** `_comp_table` column 2 (`L338-L343`) uses colored text only (`HIGH`/`MEDIUM`/`LOW`); `RiskGaugeBar` (`widgets.py:201-243`) renders a color-only progress bar with no severity icon or accessible label.
  - **D-05c (`P1`, Missing `RiskAssessmentCompleted` publish & synchronous run):** `_run_assessment()` (`L444-L470`) executes pipeline build + risk scoring synchronously on the GUI thread and never publishes `RiskAssessmentCompleted`.
  - **D-05d (`P2`, Ambiguous EmptyState placement):** `_empty` (`L194-L203`) appears below the populated portfolio overview when only the *selected* enterprise is unassessed — confusing users into thinking the whole Risk workspace is empty.
  - **D-05e (`P2`, Missing threshold transparency legend):** Users are never shown the deterministic band thresholds (`0–34 Low`, `35–69 Medium`, `70–100 High`, `DTI > 0.60`, `< 50%` positive months) alongside rule factors.
  - **D-05f (`P2`, Raw `QTableWidget` ×2, missing `tnum`, no row-click sync to inspector):** Clicking a row in `_comp_table` does NOT select that enterprise in `_enterprise_combo`!
  - **D-05g (`P3`, Shell standardization):** Manual `QScrollArea`, no `PageContainer` or `PageHeader.eyebrow`.

---

## 3. Severity-Ranked Issue Summary

| ID | Severity | Area | Confirmed Defect |
| --- | :---: | --- | --- |
| **D-02a/b/c** | **P1** | Enterprises | `2N+2` sync queries in `refresh()`, full DB reload on `apply_theme()`, `3` queries per row click |
| **D-03b** | **P1** | Financials | Missing inline Reverse/Correct Entry UI despite implemented RBAC service methods |
| **D-03a/c** | **P1** | Financials | Raw `QLineEdit` date input; missing SQL-backed `from_date`/`to_date` filter & summary scoping |
| **D-04a** | **P1** | Forecasting | Legacy `limit=5000` Python reversal loop instead of SQL `get_monthly_flows()` |
| **D-05a** | **P1** | Risk | `2N+1` sync queries in `_populate_portfolio_overview()` + full DB reload on `apply_theme()` |
| **D-02d / D-04c / D-05c** | **P1** | Cross-screen | Missing `AppEventBus` publishes (`EnterpriseCreated/Updated`, `TransactionReversed`, `ForecastCreated`, `RiskAssessmentCompleted`) |
| **D-05b / D-06b** | **P1** | A11y / Risk | Color-only risk severity indicators (no icon+text `RiskBadge`, color-only `RiskGaugeBar`) |
| **D-01** | **P1** | Charts / Format | Raw `%.0f` Y-axes (no compact INR), zero hover tooltips, no chart empty state, `float` signature in `format_currency` |
| **D-04b / D-05c** | **P2** | Performance | Synchronous pipeline build + forecast/risk scoring on GUI thread (can exceed `180 ms` target) |
| **D-02f** | **P2** | Quality | `EnterprisesPage` coverage at `54%` (`241` missed lines) |
| **D-06a** | **P2** | Theme | `Dashboard` table `QColor` foregrounds go stale on theme toggle |
| **D-03d/e/f/g** | **P2** | Financials | Hardcoded `accounts[0]`, duplicate count labels, unbadged reversals, uncaught `AuthorizationError` in `_reload_ledger()` |
| **D-04d/e/f** | **P2** | Forecasting | Hardcoded `"(INR)"`, missing `currency` on band chart, buried insufficient-data/staleness warnings |
| **D-05d/e/f** | **P2** | Risk | Confusing nested `EmptyState`, missing threshold legend, no `_comp_table` click-to-inspect |
| **D-02e/g/h / D-06c/d** | **P2** | UX | Missing cross-screen drilldowns, archive confirmation, custom `DateRangePicker`, `DataTable` adoption |
| **D-06f / D-05g** | **P3** | Consistency | Manual `QScrollArea` and missing `PageContainer` / `PageHeader.eyebrow` |

---

## 4. Accessibility, Performance & Financial Integrity Notes

- **Accessibility:** Keyboard `Tab` order and `DataTable` `accessibleName` exist on `FinancialsPage`, while `KpiCard`, `RiskGaugeBar`, chart widgets, and legacy `QTableWidget` tables lack accessible names/descriptions. Color-only risk bands fail WCAG 1.4.1 (Use of Color) — addressed via `RiskBadge` in D2.
- **Performance (`180 ms` roadmap target):**
  - Operations already fast in Phase B: `list_transactions_page` (`5.58 ms`), `get_summary` (`1.21 ms`), `build_dashboard_summary` (`16.98 ms` on 21 ents / 7,500 txs).
  - Operations **likely to exceed `180 ms`** on larger portfolios (`>100` enterprises or heavy pipeline builds): `EnterprisesPage.refresh()` (`2N+2` sync queries), `RiskPage._populate_portfolio_overview()` (`2N+1` sync queries), `ForecastingPage._run_forecast()` (dataset build + model + backtest), `RiskPage._run_assessment()` (dataset build + rule scoring). **All SQLite work MUST execute exclusively on `DbExecutor` (`maxThreadCount=1`), never on `TaskRunner`**, and workers must never touch `QWidget` objects.
- **Financial integrity verified intact:** Zero floating-point summation in SQL or domain services; `Decimal` + integer minor units everywhere; append-only triggers enforced; reversals excluded identically in `aggregate_summary`, `aggregate_monthly_flows`, and `list_recent_effective`.
- **Unchanged boundaries:** No changes proposed to `domain/entities/financial.py`, `domain/entities/risk.py` thresholds, `MovingAverageForecastModel` math, encryption, `EncryptedDatabaseVault`, or SQLite schema. *(Separate note: `FinancialService.record_repayment()` `limit=5000` remains documented separately from Phase B.)*
