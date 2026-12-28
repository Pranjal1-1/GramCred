# 23 — Phase D5 Implementation Report: Forecasting & Risk

**Status:** COMPLETE — Verified and awaiting owner review before Phase D6.  
**Repository:** `Pranjal1-1/GramCred` (`C:\GramCred`)  
**Branch:** `feature/gramcred-phase-b-technical-ux`  
**Committed Baseline:** `fe3aa7086704258a81b300af7009726b8d978844` (Phase C5; **unmodified**)  
**Master Baseline:** `e72d4e745fc2b5e8a722605bd70de4bdfb9ee783` (**untouched**)  
**Prior Completed Uncommitted Work Preserved:** D1 (`17..19`), D2 (`20`), D3 (`21`), D4 (`22`)  
**Date:** 2026-12-28

---

## 1. Executive Summary

Phase D5 completes the redesign of GramCred's final two core financial intelligence screens — **Forecasting** (`src/gramcred/presentation/pages/forecasting.py`) and **Risk Management** (`src/gramcred/presentation/pages/risk.py`) — using the established Calm Precision Fintech design system (`PageContainer`, `PageHeader(eyebrow="Intelligence")`, `DataTable`, `RiskBadge`, `RiskGaugeBar`, `ForecastBandChart`, `RiskDonutChart`, `DbExecutor`, and `AppEventBus`).

Key engineering outcomes:
- Eliminated the legacy `limit=5000` Python reversal loop in `ForecastingPage`, replacing it with exact SQL-aggregated monthly integer minor-unit buckets via `FinancialService.get_monthly_flows()`.
- Eliminated `2N+1` portfolio SQL queries in `RiskPage` (`31 → 3` SQL queries, **`-90.3%`**) and completely removed SQL execution from `RiskPage.apply_theme()` (`62 → 0` SQL queries, **`33.13 ms → 10.60 ms`**, **`3.1×` faster**).
- Moved pipeline dataset building, forecasting runs, and risk assessments onto `DbExecutor` (single-lane SQLite executor; zero `TaskRunner` SQLite access; zero `QWidget` worker access) with cooperative `Cancel`, loading/running/failed/cancelled feedback banners, and generation-based stale-result protection.
- Published `ForecastCreated` and `RiskAssessmentCompleted` on `AppEventBus` strictly after authoritative persistence succeeds (zero duplicates; none emitted on failure, cancellation, or stale completions).
- Preserved all forecasting math, uncertainty formulas, risk rules, weights, thresholds, database schemas, encryption/vault durability, authentication, and RBAC without modification.

---

## 2. Git Baseline & Scope Safety

- Verified `HEAD == origin/feature/gramcred-phase-b-technical-ux == fe3aa7086704258a81b300af7009726b8d978844`.
- Verified `master == origin/master == e72d4e745fc2b5e8a722605bd70de4bdfb9ee783`.
- No commits, pushes, merges, rebases, stashes, or resets performed.
- No modifications to D1–D4 reports (`17`, `19`, `20`, `21`, `22`).
- Out-of-scope items strictly untouched: Phase D6, `CommandPalette`, `NotificationCenter`, `MotionController`, DB schema, encryption/vault/auth/RBAC, packaging, `record_repayment()` `limit=5000`, and Dashboard/Enterprises/Financials pages.

---

## 3. Files Created or Modified in Phase D5

### Modified Source Files
| File | Purpose |
| --- | --- |
| `src/gramcred/application/risk_service.py` | Added read-only `@property def thresholds(self) -> RiskThresholds` exposing live authoritative thresholds to the UI legend. |
| `src/gramcred/presentation/design_system/charts.py` | Switched `ForecastBandChart._render()` and `RiskDonutChart._render()` to `self._reset_chart()` matching D4's axis-reset fix. |
| `src/gramcred/presentation/design_system/components/empty_state.py` | Stored `_title_label`, `_msg_label`, and `_action_btn` and added `set_content(title, message, show_action=True)` for clean restricted/error states. |
| `src/gramcred/presentation/pages/forecasting.py` | Full D5 redesign: `PageContainer`, `PageHeader(eyebrow="Intelligence")`, `FinancialService.get_monthly_flows()`, dynamic non-INR currency, `DataTable[ForecastPoint]`, insufficient-history/stale banners, `DbExecutor` async execution with `Cancel`, `ForecastCreated` event, zero-SQL theme toggle, RBAC/error states. |
| `src/gramcred/presentation/pages/risk.py` | Full D5 redesign: `PageContainer`, `PageHeader(eyebrow="Intelligence")`, batched portfolio overview (`list_enterprises`, `risk.get_latest_batch`, `financials.get_summaries_batch`), live `RiskThresholds` legend, grayscale-safe `DataTable` icons, `RiskBadge` + `RiskGaugeBar`, proxy-safe row-to-inspector sync, scoped enterprise `EmptyState`, `DbExecutor` async execution with `Cancel`, `RiskAssessmentCompleted` event, zero-SQL theme/filter, RBAC/error polish. |
| `src/gramcred/presentation/main_window.py` | Wired `set_db_executor(self._db_executor)` and `set_event_bus(self._event_bus)` for both `_forecasting_page` and `_risk_page` in `bind_services()`. |

### Tests & Documentation
| File | Purpose |
| --- | --- |
| `tests/integration/test_ui_stage_d.py` | Added `Qt` import, updated `_factors_table` assertion to `DataTable` model API, and waited cleanly for async `DbExecutor` completion via `qtbot.waitUntil`. |
| `tests/integration/test_phase_d5_forecasting_risk.py` | 7 new comprehensive integration tests covering SQL monthly equivalence, dynamic USD currency, insufficient-history/stale banners, async success/failure/cancel/event guards, batched Risk SQL counts, zero-SQL theme/filter, custom `RiskThresholds` legend, grayscale icons, row selection sync, RBAC, and empty states. |
| `docs/ui-redesign/18_PHASE_D_IMPLEMENTATION_BLUEPRINT.md` | Marked D5 complete with final summary. |
| `docs/ui-redesign/23_PHASE_D5_IMPLEMENTATION_REPORT.md` | This report. |

---

## 4. Forecasting Redesign Details

- **Layout:** `PageContainer(scrollable=True)` + `PageHeader(eyebrow="Intelligence", title="Forecasting", ...)`, enterprise filter strip, dedicated `_status_banner`, `_quality_banner`, `_advisory_banner`, 4 `KpiCard`s (`Horizon`, `Next Period Est.`, `Backtest MAE`, `Backtest RMSE`), `ForecastBandChart`, `DataTable[ForecastPoint]` schedule table with currency `StatusBadge`, and run history/provenance panel.
- **SQL Monthly Series:** Replaced `list_transactions(..., limit=5000)` Python reversal aggregation with `FinancialService.get_monthly_flows(actor, enterprise_id, currency=currency, max_months=12)`. Net flow is computed from exact integer minor units (`bucket.income_minor - bucket.expense_minor`), excluding reversal entries and reversed originals deterministically in SQL.
- **Currency Accuracy:** Removed hardcoded `"(INR)"`. Active currency is resolved from `FinancialService.list_accounts(actor, enterprise_id)` (defaulting to `"INR"` only when no accounts exist) and passed consistently to `ForecastBandChart.set_data(..., currency=currency)`, `KpiCard.set_financial_value()`, `format_currency()`, `_currency_badge`, and provenance text.
- **Honest Data-Quality & Uncertainty Communication:**
  - Parses trained monthly period count and `"external data stale"` from `run.data_quality_note` without altering `ForecastingService` math.
  - Displays a warning banner when trained periods `< 3` (`run.metrics is None`, backtest KPIs show `"N/A"`) and/or when external data inputs are flagged stale.
- **Schedule Table:** Migrated `_table` from `QTableWidget` to `DataTable[ForecastPoint]` with right-aligned `tnum` numerals and raw integer minor-unit `sort_value` keys.

---

## 5. Risk Management Redesign Details

- **Layout:** `PageContainer(scrollable=True)` + `PageHeader(eyebrow="Intelligence", title="Risk Management", ...)`, 4 portfolio `KpiCard`s, `_status_banner`, `_notice_banner`, live **Risk Thresholds Legend**, `_portfolio_banner`, `RiskDonutChart` + `Enterprise Risk Comparison` (`1:2` ratio, verified against legend truncation and high-DPI compression), and **Selected Enterprise Inspection** `SectionCard` housing the enterprise selector, `RiskBadge`, scoped `EmptyState`, `RiskGaugeBar`, `DataTable[RiskFactor]`, advisory recommendations, and assessment history.
- **Batched Portfolio Overview (Zero N+1):** Uses `enterprises.list_enterprises(actor, limit=500)`, `risk.get_latest_batch(actor, ent_ids)`, and `financials.get_summaries_batch(actor, ent_ids)`. Missing `FINANCIAL_READ` degrades gracefully to `"Restricted"` monetary columns while preserving risk visibility for `RISK_READ` actors.
- **In-Memory Caching:** Caches immutable `_PortfolioRow` snapshots so both `_band_filter` and `apply_theme()` execute **0 SQL queries**.
- **Live Risk Thresholds Legend:** Dynamically reads `self._services.risk.thresholds` (falling back to `RiskThresholds()` only when unbound) and renders grayscale-safe SVG icons + text chips (`Low`, `Medium`, `High`) alongside Debt/Income and positive-month trigger rules.
- **Grayscale-Safe Comparison & Factors Tables:**
  - `_comp_table` (`DataTable[_PortfolioRow]`) renders `DecorationRole` SVG icons (`shield_check` / `alert` / `risk` / `info`) + text (`Low` / `Medium` / `High` / `Unassessed` / `Restricted`), `tnum` right-aligned monetary columns, and proxy-safe click/keyboard row selection synchronized with `_enterprise_combo` (guarded by `_syncing_selection`).
  - `_factors_table` (`DataTable[RiskFactor]`) uses `format_evidence_text(fac.evidence)` with zero raw `"minor"` integer leaks.
- **Scoped Empty & Restricted States:** `"No risk assessment for this enterprise"` is scoped strictly inside `Selected Enterprise Inspection`, eliminating the previous ambiguity beneath a populated portfolio overview.

---

## 6. Background Execution & Event Bus Architecture

- **Executor Discipline:** Both `ForecastingPage._run_forecast()` and `RiskPage._run_assessment()` submit pipeline build + persistence exclusively onto `DbExecutor` (`maxThreadCount=1`), never `TaskRunner` and never touching `QWidget` inside worker threads. No `QApplication.processEvents()` calls exist in production code.
- **Cooperative Cancellation & Stale-Result Guards:** Each run increments `_run_generation` and attaches a `threading.Event` checked before dataset build, before summary read (Risk), and before persistence. Clicking `Cancel` cancels the handle, sets the event, bumps `_run_generation`, restores controls, and suppresses late callbacks and events.
- **Background Enterprise Guard:** If the user switches enterprises while a job completes, the page still publishes the event and refreshes portfolio counts (Risk) without overwriting the newly inspected enterprise's detail view.
- **Authoritative Events:** `ForecastCreated(enterprise_id, run.id)` and `RiskAssessmentCompleted(enterprise_id, assessment.id)` are emitted strictly after persistence succeeds. Zero duplicates; none emitted on failure or cancellation.
- **Sync Fallback:** Direct widget tests/benchmarks without `set_db_executor()` execute synchronously cleanly; `MainWindow` always attaches `DbExecutor`.

---

## 7. Performance Benchmark (15 Enterprises, 1,500 Transactions)

Script: `scratch/benchmark_phase_d5.py` (median of 7 runs, isolated in-memory SQLite v11).

| Metric | Before D5 | After D5 | Delta |
| --- | --- | --- | --- |
| `forecasting_initial_bind` | `14.38 ms` / `4` SQL | `16.36 ms` / `5` SQL | `+1` SQL (dynamic account currency + exact SQL monthly buckets replacing `limit=5000` scan) |
| `forecasting_theme_toggle` | `10.33 ms` / `0` SQL | `12.75 ms` / `0` SQL | **`0` SQL** |
| `forecasting_pipeline_compute` | `5.21 ms` / `19` SQL | `5.44 ms` / `19` SQL | Engine unchanged (runs async in `DbExecutor`) |
| `risk_initial_bind` | `14.41 ms` / **`33` SQL** | **`11.56 ms` / `4` SQL** | **`-87.9%` SQL queries**, `-19.8%` ms |
| `risk_portfolio_overview` | `10.34 ms` / **`31` SQL** | **`7.83 ms` / `3` SQL** | **`-90.3%` SQL queries**, `-24.3%` ms |
| `risk_theme_toggle` | `33.13 ms` / **`62` SQL** | **`10.60 ms` / `0` SQL** | **`-100%` SQL queries**, **`3.1×` faster** |
| `risk_pipeline_compute` | `5.50 ms` / `14` SQL | `4.58 ms` / `14` SQL | Engine unchanged (runs async in `DbExecutor`) |

---

## 8. Chart & Theme Consistency

- `ForecastBandChart._render()` and `RiskDonutChart._render()` now use `_reset_chart()`, matching D4's `IncomeExpenseBarChart` and `CashFlowLineChart` to eliminate orphaned axes/labels across repeated renders and theme toggles.
- Both pages repaint all icons, cards, banners, charts, tables, gauges, and threshold legend chips in `apply_theme()` with **0 SQL queries**.

---

## 9. Visual QA Matrix & Polish Fixes Applied

Captured with native Windows DirectWrite font rendering via `scratch/capture_phase_d5_qa.py` under:
`C:\Users\rajpa\.gemini\antigravity\brain\18e86b68-1313-4cc4-9359-0e878c1da854\phase_d5_qa\`

### Forecasting (8 states + DPI)
- `fc_01_light_completed_1280x800.png` — Light completed (8 actual months + 6 forecast horizon, compact INR axis, dotted zero line)
- `fc_02_dark_completed_1280x800.png` — Dark completed (crisp contrast & translucent band)
- `fc_03_insufficient_and_stale.png` — Warning banner displaying both limited history (`1` month, backtest `N/A`) and stale data notice
- `fc_04_running_cancel_state.png` — Running banner, disabled `Run Forecast` / `Refresh`, visible `Cancel`
- `fc_05_failure_banner.png` — Inline danger error banner preserving view
- `fc_06_narrow_1024x660.png` — Clean fit at `1024×660` with zero button/chart clipping
- `fc_07_wide_1920x1080.png` — Balanced widescreen displaying chart, `DataTable` schedule, and run history together
- `fc_08_restricted_state.png` — Restricted `forecast:read` state

### Risk (10 states + DPI)
- `rk_01_light_high_risk_1280x860.png` — Light overview, live Thresholds Legend, donut chart, icon+text comparison, `RiskBadge`, `RiskGaugeBar`
- `rk_02_grayscale_severity.png` — Grayscale conversion confirming distinct shapes + text (`Low` / `Medium` / `High`)
- `rk_03_dark_high_risk_1280x860.png` — Dark mode parity across cards, banners, legend, donut, tables, and gauge
- `rk_04_band_filtered_high.png` — In-memory High Risk band filter (0 SQL)
- `rk_05_scoped_unassessed_empty.png` — Unassessed enterprise `EmptyState` scoped cleanly under Selected Enterprise Inspection
- `rk_06_running_cancel_state.png` — Running banner + `Cancel` button
- `rk_07_narrow_1024x660.png` — Narrow window layout
- `rk_08_wide_1920x1080.png` — Widescreen showing formatted rule factors with zero `"minor"` leaks
- `rk_09_restricted_financials.png` — `RISK_READ` without `FINANCIAL_READ` showing `"Restricted"` financial columns
- `rk_10_no_risk_permission.png` — Missing `RISK_READ` state

### DPI Scaling Captures
- `dpi_1p25_forecasting_light.png`, `dpi_1p5_forecasting_light.png`, `dpi_1p75_forecasting_light.png`, `dpi_2p0_forecasting_light.png`
- `dpi_1p25_risk_light.png`, `dpi_1p5_risk_light.png`, `dpi_1p75_risk_light.png`, `dpi_2p0_risk_light.png`

### Issues Found & Resolved During Visual Inspection
1. Initial capture ran under `QT_QPA_PLATFORM=offscreen` producing tofu glyphs; switched capture to native Windows platform font rendering and called `theme.apply_to_app()` on theme toggle.
2. `fc_08_restricted_state.png` showed `"No forecasts yet"` with an active `"Run Forecast"` CTA when `forecast:read` was denied → added `EmptyState.set_content(..., show_action=False)` and disabled `_run_btn`.
3. `rk_10_no_risk_permission.png` rendered duplicate restricted banners → tracked `_portfolio_restricted` to suppress the redundant inspector banner and hid the CTA inside `_empty` while disabling `_assess_btn`.
4. Briefly tested `1:3` ratio on Risk `overview_row`, caught legend truncation (`Mediu...`) on `rk_01` and column squeeze (`erp`) on `dpi_2p0_risk_light.png` during visual re-inspection, and reverted to the balanced `1:2` ratio.

---

## 10. Accessibility & Grayscale Findings

- All controls carry explicit `accessibleName` attributes (`_horizon_combo`, `_refresh_btn`, `_cancel_btn`, `_run_btn`, `_enterprise_combo`, `_band_filter`, `_history_list`, legend frame, `DataTable`s).
- Risk severity is communicated via **SVG icon shape + text + semantic color** (`WCAG 1.4.1`) in the Thresholds Legend, comparison table (`DecorationRole`), `RiskBadge`, and `RiskGaugeBar`.
- Confirmed distinguishable in `rk_02_grayscale_severity.png`.
- Note: Full screen-reader (Narrator/NVDA) testing remains part of Phase D6 / release QA.

---

## 11. Security, RBAC & Data Integrity

- Zero raw SQL inside presentation pages; all data flows through `AppServices`.
- Missing `forecast:read` or `risk:read` surfaces honest restricted states without leaking data or exposing active mutation buttons.
- Missing `financial:read` masks `Net Cash Flow` and `Outstanding Loan` as `"Restricted"` while preserving permitted risk assessments.
- `ForecastCreated` / `RiskAssessmentCompleted` carry only IDs (no financial amounts or sensitive text).
- No financial formulas, risk weights, thresholds, audit logging, encryption, or database schemas were modified.

---

## 12. Automated Verification Results

| Check | Command | Result |
| --- | --- | --- |
| Full pytest regression + coverage | `.venv\Scripts\pytest.exe --cov=gramcred -q` | **`240 passed in 368.98s (0:06:08)` — `92%` total coverage** (`13,759` stmts, `1,109` miss) |
| Ruff lint | `.venv\Scripts\ruff.exe check src tests` | **`All checks passed!`** |
| Mypy strict typing | `.venv\Scripts\mypy.exe src tests` | **`Success: no issues found in 160 source files`** |

### Per-Module Coverage (Phase D5 Scope)
| Module | Stmts | Miss | Cover |
| --- | --- | --- | --- |
| `src/gramcred/presentation/pages/forecasting.py` | 396 | 49 | **`88%`** |
| `src/gramcred/presentation/pages/risk.py` | 526 | 75 | **`86%`** |
| `src/gramcred/presentation/design_system/charts.py` | 348 | 14 | **`96%`** |
| `src/gramcred/presentation/design_system/components/empty_state.py` | 51 | 0 | **`100%`** |
| `src/gramcred/presentation/main_window.py` | 233 | 17 | **`93%`** |
| `src/gramcred/presentation/design_system/components/data_table.py` | 229 | 16 | **`93%`** |
| `src/gramcred/presentation/design_system/db_executor.py` | 167 | 8 | **`95%`** |
| `src/gramcred/presentation/design_system/event_bus.py` | 126 | 5 | **`96%`** |

---

## 13. Known Limitations & Items Deferred to Phase D6

1. **DPI Simulation vs Native Per-Monitor Hardware Scaling:** Automated captures used `QT_SCALE_FACTOR` (`1.25`–`2.0`). Real Windows multi-DPI hardware verification belongs to Phase D6.
2. **At `200%` DPI on `1280px` logical width**, `Enterprise Risk Comparison` column widths are compact inside the `1:2` split (expected because 5 columns compete for half the window at 2× zoom); consider optional compact formatting or horizontal scroll verification during D6.
3. **Global QSS `setStyleSheet()` timing** during full-app theme switch (tracked since Phase C5) remains outside D5 scope.
4. **`record_repayment()` `limit=5000`** remains tracked separately (do not alter repayment semantics without dedicated tests).
5. **Screen-reader verification** (Windows Narrator / NVDA) deferred to D6.
6. **Note on `risk.py` `1:2` revert timing:** The final 1-line revert of `overview_row.addWidget(comp_card, 3 → 2)` was applied before the full `pytest` run (`240 passed`, `92%`) and verified clean by `ruff` and `mypy`; `rk_01` at `1:2` was previously captured and visually inspected cleanly in the first native-font pass.

---

## 14. Next Step — Stop Gate

Phase D5 is **complete and verified**. No commit, push, merge, or modification to `master` has been performed, and Phase D6 has **not** been started. Waiting for owner review and explicit approval before proceeding to **Phase D6**.

---

## 15. Architecture Verification & Execution-Lane Correction

An explicit post-D5 architecture audit against the Phase B execution design identified that the initial D5 pass wrapped pipeline dataset building (`load + aggregate/SHA-256 + save`), forecasting model execution (`MovingAverageForecastModel.forecast` + `evaluate_backtest`), and risk scoring (deterministic rules + pluggable `RiskClassifier`) inside single monolithic `DbExecutor` jobs. That held the single-lane SQLite execution slot during CPU-intensive computation.

### 15.1 Corrected Three-Lane Execution Architecture

Zero-breaking-change decomposition across existing application services preserves all legacy entry points (`build_feature_dataset`, `run_forecast`, `assess_risk`), domain formulas, thresholds, RBAC checks, and audit records:

| Layer / File | New Methods Added | Lane Responsibility |
| --- | --- | --- |
| `src/gramcred/application/pipeline_service.py` | `FeatureDatasetInputs` (frozen DTO), `load_feature_inputs()`, `compute_feature_dataset()`, `save_feature_dataset()` | `load_*` / `save_*` run on **`DbExecutor`**; `compute_*` is pure CPU (zero SQLite) on **`TaskRunner`**. |
| `src/gramcred/application/forecasting_service.py` | `require_run_permission()`, `compute_forecast_run()`, `save_forecast_run()` | `require_*` / `save_*` run on **`DbExecutor`**; `compute_*` is pure CPU (zero SQLite) on **`TaskRunner`**. |
| `src/gramcred/application/risk_service.py` | `require_assess_permission()`, `compute_risk_assessment()`, `save_risk_assessment()` | `require_*` / `save_*` run on **`DbExecutor`**; `compute_*` is pure CPU (zero SQLite) on **`TaskRunner`**. |
| `src/gramcred/presentation/main_window.py` | Wired `set_task_runner(self._task_runner)` on `_forecasting_page` and `_risk_page`. | Injects the bounded non-SQLite `TaskRunner`. |
| `src/gramcred/presentation/pages/forecasting.py` | `set_task_runner()`, `weakref.ref(self)` callback guards, `closeEvent()` cancellation, 3-stage `_run_forecast()`. | `DbExecutor` load → `TaskRunner` compute → `DbExecutor` persist → GUI apply + `ForecastCreated`. |
| `src/gramcred/presentation/pages/risk.py` | `set_task_runner()`, `weakref.ref(self)` callback guards, `closeEvent()` cancellation, 3-stage `_run_assessment()`. | `DbExecutor` load → `TaskRunner` compute → `DbExecutor` persist → GUI apply + `RiskAssessmentCompleted`. |

### 15.2 Verified Worker Execution Paths

#### Forecasting Path
1. **A. SQLite Input Retrieval (`DbExecutor`, key `forecast_load`):** `ForecastingService.require_run_permission(actor)` (audits denial cleanly if unauthorized) + `DataPipelineService.load_feature_inputs(...)` → returns frozen `FeatureDatasetInputs` DTO.
2. **B. DTO / Data Preparation (`TaskRunner`, key `forecast_compute`):** `DataPipelineService.compute_feature_dataset(inputs)` — reversal filtering, monthly aggregation, canonical SHA-256 hash (`0` SQLite statements).
3. **C. Forecast Model & Backtest (`TaskRunner`, key `forecast_compute`):** `ForecastingService.compute_forecast_run(actor, enterprise_id=..., dataset=..., horizon_months=...)` — `MovingAverageForecastModel.forecast()` / pluggable `ForecastModel` + `evaluate_backtest()` (`0` SQLite statements; `DbExecutor` stays **100% free**).
4. **D. Persistence (`DbExecutor`, key `forecast_persist`):** `DataPipelineService.save_feature_dataset(dataset)` + `ForecastingService.save_forecast_run(actor, run)` (atomic save + `forecast.run_created` audit entry).
5. **E. UI Result Application (GUI Thread):** Guarded by `weakref.ref(self)`, `_run_generation`, and `cancel_event`; updates ledger/chart/KPIs if still viewing the target enterprise.
6. **F. Event Publishing (GUI Thread):** `ForecastCreated(enterprise_id, run.id)` emitted strictly after Stage D succeeds. Zero events on failure, cancellation, or stale completion.

#### Risk Assessment Path
1. **A. SQLite Input Retrieval (`DbExecutor`, key `risk_load`):** `RiskService.require_assess_permission(actor)` + `DataPipelineService.load_feature_inputs(...)` + `FinancialService.get_summary(actor, ent_id)` → returns `(FeatureDatasetInputs, outstanding_loan_minor)`.
2. **B. Risk Calculation (`TaskRunner`, key `risk_compute`):** `DataPipelineService.compute_feature_dataset(inputs)` + `RiskService.compute_risk_assessment(actor, enterprise_id=..., dataset=..., outstanding_loan_minor=...)` — Rules 1–4 + optional pluggable `RiskClassifier.score()` (`0` SQLite statements; `DbExecutor` stays **100% free**).
3. **C. Persistence (`DbExecutor`, key `risk_persist`):** `DataPipelineService.save_feature_dataset(dataset)` + `RiskService.save_risk_assessment(actor, assessment)` (atomic save + `risk.assessed` audit entry).
4. **D. UI Result Application (GUI Thread):** Guarded by `weakref.ref(self)`, `_run_generation`, and `cancel_event`; refreshes batched portfolio overview and updates inspector if still viewing target enterprise.
5. **E. Event Publishing (GUI Thread):** `RiskAssessmentCompleted(enterprise_id, assessment.id)` emitted strictly after Stage C succeeds. Zero events on failure, cancellation, or stale completion.

### 15.3 Separate Per-Stage SQL Statement Counts & Timings

Measured independently via `scratch/audit_d5_lanes.py` (original Section 7 benchmark preserved unchanged above).

| Pipeline | Stage | Execution Lane | SQL Statements | Wall Time (ms) |
| --- | --- | --- | --- | --- |
| **Forecasting** | Stage 1 — RBAC + input load | `DbExecutor` | `3` | `1.090` |
| **Forecasting** | Stage 2a — Feature dataset & SHA-256 | `TaskRunner` | **`0`** | `0.337` |
| **Forecasting** | Stage 2b — Forecast model & backtest | `TaskRunner` | **`0`** | `0.258` |
| **Forecasting** | Stage 3 — Persist dataset + run + audit | `DbExecutor` | `15` | `1.227` |
| **Forecasting** | **Total** | | **`18`** *(down from `19`)* | `2.912` |
| **Risk** | Stage 1 — RBAC + input load + summary | `DbExecutor` | `4` | `1.157` |
| **Risk** | Stage 2a — Feature dataset & SHA-256 | `TaskRunner` | **`0`** | `0.270` |
| **Risk** | Stage 2b — Rules & classifier scoring | `TaskRunner` | **`0`** | `0.076` |
| **Risk** | Stage 3 — Persist dataset + assessment + audit | `DbExecutor` | `9` | `0.811` |
| **Risk** | **Total** | | **`13`** *(down from `14`)* | `2.314` |

*(Total SQL decreased by `1` in both pipelines because Stage 3 no longer re-reads the just-built dataset via `dataset_repo.get_by_id()`.)*

### 15.4 Cancellation, Thread-Affinity, Destroyed-Widget & Shutdown Evidence

New tests in `tests/integration/test_phase_d5_forecasting_risk.py` prove:
- **`test_execution_lanes_non_blocking_db_and_thread_affinity`:** Captures `threading.get_ident()` across GUI, `DbExecutor`, and `TaskRunner`. Blocks inside `compute_forecast_run` and `compute_risk_assessment` on `TaskRunner`, submits a live SQLite `SELECT COUNT(*)` probe on `DbExecutor`, and asserts:
  - The probe completes on `DbExecutor` **while model/rule computation is still blocked**;
  - `load_tid == save_tid == probe_tid != gui_tid`;
  - `compute_tid != gui_tid` and `compute_tid != probe_tid`;
  - **0 SQL statements execute on the `TaskRunner` compute thread** (while `>= 1` probe statement executes concurrently on `DbExecutor`).
- **`test_forecasting_async_event_cancel_and_failure`:** Verifies Stage 2 failure emits no event, cooperative cancel during Stage 2 prevents Stage 3 persistence (unchanged DB run count) and emits no event, and normal 3-lane success emits exactly one `ForecastCreated`.
- **`test_risk_cancel_stale_destroyed_and_shutdown_safety`:** Verifies cooperative cancel during Stage 2 leaves `0` persisted assessments and `0` events; closing and calling `deleteLater()` on `RiskPage` mid-compute triggers `closeEvent()` cancellation, `weakref.ref` suppresses late callbacks, and `MainWindow.closeEvent()`'s ordered shutdown (`TaskRunner.shutdown()` then `DbExecutor.shutdown()`) drains cleanly with zero crashes, zero corrupted writes, and zero events.
- **`test_forecasting_sql_counts_by_stage`:** Asserts exact Stage 1 (`3` SQL), Stage 2 dataset (`0` SQL), Stage 2 model (`0` SQL), and Stage 3 (`>= 1` SQL) isolation.

### 15.5 Updated Full Verification Results (Post-Correction)

| Check | Command | Result |
| --- | --- | --- |
| Full pytest regression + coverage | `.venv\Scripts\pytest.exe --cov=gramcred -q` | **`243 passed in 366.14s (0:06:06)` — `92%` total coverage** (`13,941` stmts, `1,140` miss) |
| Ruff lint | `.venv\Scripts\ruff.exe check src tests` | **`All checks passed!`** |
| Mypy strict typing | `.venv\Scripts\mypy.exe src tests` | **`Success: no issues found in 160 source files`** |

Updated per-module coverage: `forecasting.py` **`86%`**, `risk.py` **`86%`**, `main_window.py` **`93%`**, `db_executor.py` **`94%`**, `task_runner.py` **`95%`**, `event_bus.py` **`96%`**.

### 15.6 Remaining Notes & Stop Gate

- Original D5 visual QA screenshots and Section 7 benchmark results remain valid (zero UI layout/styling changes were introduced during the lane separation).
- **No commit, push, merge, or modification to `master` occurred.**
- **Phase D6 has NOT started.** Waiting for review and explicit authorization.
