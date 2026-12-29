# 18 — Phase D Implementation Blueprint & Roadmap

**Status:** **COMPLETE (D1–D6 complete)** — Final Phase D6 integration, regression, benchmark, visual QA, and acceptance report complete (`docs/ui-redesign/24_PHASE_D6_FINAL_INTEGRATION_AND_ACCEPTANCE_REPORT.md`). Awaiting owner review before committing.  
**Scope:** Redesign of the five core financial screens (**Dashboard, Enterprises, Financials, Forecasting, Risk**) plus shared financial components and `QtCharts` upgrades.  
**Stack Constraints:** Native Python `3.12+` / PySide6 Qt `6.11.1`, QSS design tokens, `PageContainer`, `PageHeader`, `DataTable`, `PageRegistry`, `AppEventBus`, `DbExecutor` (SQLite only, `max=1`), `TaskRunner` (non-SQLite only). Zero web/JS frameworks, zero new dependencies, zero DB schema or formula changes.

---

## 1. Shared Component Specifications (Phase D2)

### 1.1 `FinancialValue` (`components/financial_value.py`)
- **Existing equivalent checked:** `KpiCard._value` (`widgets.py:155`) and `format_currency()` (`formatters.py:20`). Neither provides tabular numerals + semantic tone + unavailable/restricted state + a11y description as a reusable label/cell widget.
- **Contract:**
  - Accepts `amount_minor: int | None`, `currency: str = "INR"`, `*, signed: bool = False`, `unavailable_text: str = "Restricted"`. *(Rejects/discourages `float`; exact `int` minor units converted via `minor_to_decimal()`.)*
  - Positive (`> 0`) → `p.success` (when `signed=True` or `semantic=True`); Negative (`< 0`) → `p.danger`; Zero (`0`) → `p.text_primary` / `p.text_secondary`; `None` → muted `unavailable_text` (`"—"` or `"Restricted"`).
  - Applies verified `QFont.Tag.fromString("tnum")` tabular numerals (`tokens.TYPOGRAPHY.family`).
  - Sets `accessibleName` / `accessibleDescription` (e.g., `"Positive INR 12,500.50"`, `"Negative INR 6,500.00"`, `"Unavailable"`).
  - Conforms to `Themeable` (`apply_theme(palette)` re-paints cleanly without re-querying DB).
- **Also tighten `formatters.py`:** Add optional `format_currency_strict(amount_minor: int, ...)` (or keep backward-compatible `int` typing warning) and ensure **zero** new callers pass `float`.

### 1.2 `RiskBadge` (`components/risk_badge.py`)
- **Existing equivalent checked:** `StatusBadge` (`widgets.py:42`) renders text pills without icons; `RiskGaugeBar` (`widgets.py:201`) is color-only.
- **Contract:**
  - Displays **SVG icon + severity text** simultaneously (`WCAG 1.4.1` non-color cue & grayscale distinction):
    - `low` → `shield_check` icon + `"Low"` (optional score `"(20)"`), `success` / `success_subtle` tokens.
    - `medium` → `alert` icon + `"Medium"`, `warning` / `warning_subtle` tokens.
    - `high` → `risk` icon + `"High"`, `danger` / `danger_subtle` tokens.
    - `none` / `unassessed` → `info` icon + `"Unassessed"`, neutral tokens.
  - Distinct icon shapes ensure `Low` / `Medium` / `High` remain immediately distinguishable in **grayscale**.
  - Explicit `accessibleName` (e.g., `"High risk, score 75 out of 100"`) and `apply_theme(palette)`.
  - Enhance `RiskGaugeBar` to pair its bar with an inline `RiskBadge` label and accessible description (preserving `set_score(score, level)` compatibility).

### 1.3 `DateRangePicker` (`components/date_range_picker.py`)
- **Existing equivalent checked:** `_date_combo` in `dashboard.py:59-65` (presets only, no custom dates); raw `QLineEdit` in `financials.py:121`.
- **Contract:**
  - Native Qt controls only: preset `QComboBox` (`All Time`, `Last 30 Days`, `Last 90 Days`, `Last 6 Months`, `This Year`, `Custom…`) + start/end `QDateEdit` (`setCalendarPopup(True)`, `displayFormat="yyyy-MM-dd"`) + compact `Reset` button.
  - Validates `start <= end` inline (subtle danger hint + disables signal emit on invalid range; never throws unhandled exceptions).
  - Emits `range_changed = Signal(object, object)` carrying `(from_iso: str | None, to_iso: str | None)`.
  - Full keyboard accessibility (`Tab`, `Enter`, arrow keys in calendar popup, `accessibleName` on preset, start, end, and reset controls).
  - Conforms to `Themeable`.

### 1.4 `QtCharts` Upgrades (`charts.py`)
- **Compact INR Y-axis labels:** Use `QValueAxis` custom ticks / `QCategoryAxis` mapped via `format_compact_currency()` (e.g., `INR 0`, `INR 50k`, `INR 1.2L`, `INR 1.5Cr`) — never raw `%.0f` floats.
- **Accurate hover tooltips:** Wire `QBarSet.hovered`, `QLineSeries.hovered`, `QPieSlice.hovered` to show exact `format_currency(minor_val, currency)` (exact integer minor-unit display via `QToolTip.showText()`), never rounded float guesses.
- **Readable legends & zero-baseline:** Keep bottom-aligned theme-colored legend; draw subtle zero reference line on `CashFlowLineChart` and `ForecastBandChart` when values cross `0`.
- **Built-in empty state:** Host a centered `MutedLabel` inside `_BaseChartWidget` (using `QStackedLayout` or toggle) so every chart degrades gracefully when empty without every page duplicating `_bar_empty_lbl` / `_trend_empty_lbl`.
- **Currency & reduced motion:** Add `currency: str = "INR"` parameter to `ForecastBandChart.set_data()`; explicitly set `self._chart.setAnimationOptions(QChart.AnimationOption.NoAnimation)` on all 4 charts for calm precision & reduced-motion consistency (verified compatible with Qt `6.11.1`).
- **Theme safety:** Re-render cleanly in `apply_theme(palette)` without touching DB or dropping `QAreaSeries` ownership refs (`_series_refs`).

---

## 2. Screen-by-Screen Redesign Strategy

### 2.1 Dashboard (`dashboard.py` — Phase D3)
- Adopt `PageContainer(scrollable=True)` + `PageHeader(eyebrow="Overview")`.
- Upgrade `_date_combo` to `DateRangePicker` (forwarding both `from_date` and `to_date` into `build_dashboard_summary()` — **add optional `to_date: str | None = None` passthrough in `analytics_service.py` & `financial_service.py` if needed without altering SQL math**).
- Upgrade `KpiCard`s to display `FinancialValue`-grade tabular numerals (`tnum`), accessible descriptions, and click-to-navigate signals (`enterprises`, `financials`, `risk`).
- Keep live factual `Banner` (zero fabricated claims).
- Charts use upgraded `IncomeExpenseBarChart`, `CashFlowLineChart`, `RiskDonutChart` (compact INR axes, hover tooltips, built-in empty states).
- Migrate `_perf_table` → `DataTable[EnterprisePerformanceRow]` (fixes stale theme colors automatically, adds `RiskBadge` cell rendering or icon column, row-click navigates to `Enterprises`!).
- Migrate `_recent_table` → `DataTable[Transaction]` (bounded `LIMIT 8`, `tnum` right-aligned amounts, row-click navigates to `Financials`!).
- Distinguish **no enterprises** vs **restricted financial access** in `EmptyState`.

### 2.2 Enterprises (`enterprises.py` — Phase D3)
- Adopt `PageContainer(scrollable=False)` + `PageHeader(eyebrow="Portfolio")`.
- **Eliminate `2N+2` N+1 queries:** Add a single batched SQL summary/risk lookup inside `EnterpriseService` or `AnalyticsService` (zero schema changes — pure read query using `connection_read(conn)`), and fetch `list_enterprises(limit=500)` **once** per refresh, filtering in-memory or cleanly separated.
- **Stop `apply_theme()` from reloading DB!** Migrate `_table` to `DataTable[Enterprise]` so `apply_theme()` re-paints foregrounds via `dataChanged(ForegroundRole)` in `<1 ms` with **zero SQL queries**.
- **Async refresh guard:** Keep fast cached/single-query refresh, or route heavy portfolio refresh via `DbExecutor` if benchmark exceeds `180 ms`.
- **Publish `AppEventBus` events:** Wire `set_event_bus()` in `MainWindow.bind_services()`; emit `EnterpriseCreated` / `EnterpriseUpdated` on create, update, archive, and restore.
- **Inspector & dialog polish:** Add `RiskBadge` + `FinancialValue` + `Open Financials` / `Open Forecasting` / `Open Risk` quick drilldown buttons; add confirmation prompt on Archive; expand `test_ui_enterprises.py` to raise coverage from `54%` → **`>= 80%`**.

### 2.3 Financials (`financials.py` — Phase D4)
- Adopt `PageContainer(scrollable=False)` + `PageHeader(eyebrow="Portfolio")`.
- **Account selector:** Add enterprise account dropdown (defaulting to first account, allowing selection when multiple exist instead of silently hardcoding `accounts[0]`).
- **Date range filter:** Add `DateRangePicker` passing **identical** `from_date` & `to_date` to BOTH `list_transactions_page()` AND `get_summary()` — guaranteeing authoritative KPI totals over **all** matching records (never computed from the visible table page!).
- **Native `QDateEdit` in `_TransactionDialog`:** Replace raw `QLineEdit` date input with `QDateEdit` (`calendarPopup=True`, `yyyy-MM-dd`), keeping exact validation & error preservation intact.
- **Inline Reverse Entry workflow:**
  - Add contextual `Reverse Entry` button / action enabled **only** when selected row is reversible (`tx_type != REVERSAL`, not already reversed, and actor holds `Permission.FINANCIAL_CORRECT`).
  - Confirmation dialog asks for mandatory/default **reason**, then calls `FinancialService.reverse_transaction()` — **never** mutates or deletes the original entry!
  - Visually mark `REVERSAL` rows (`"Reversal"` label/badge + tooltip `"Reversal of <id>"`) and already-reversed originals (`"Reversed"` muted/badge indicator, tracked cleanly via metadata/page query without altering DB schema).
  - Publish **`TransactionReversed(ent_id, reversal.id)`** on `AppEventBus` (plus refresh KPIs & current page cleanly!).
- **Deduplicate range label:** Keep `_summary_label` accessible hook (check existing tests!) while removing redundant duplicate count display.
- **Error safety:** Wrap `list_enterprises()` and `get_summary()` in `try/except AuthorizationError` showing honest restricted state inside `_table.set_error(...)` / `FinancialValue(None)`.
- **Preserve:** Save Entry flow, `StrEnum` `QVariant` safety, `VaultPersistenceError` preservation, SQL pagination (`page_size=250`), CSV import deduplication & `batch_commit_hooks()`.

### 2.4 Forecasting (`forecasting.py` — Phase D5)
- Adopt `PageContainer(scrollable=True)` + `PageHeader(eyebrow="Intelligence")`.
- **Fix D-04a (remove `limit=5000` Python reversal loop):** Replace `forecasting.py:345-363` with **`FinancialService.get_monthly_flows()`** (exact SQL integer buckets, zero reversal duplication in UI!).
- **Async `_run_forecast()` via `DbExecutor`:** Offload `pipeline.build_feature_dataset()` + `forecasting.run_forecast()` onto `DbExecutor` (SQLite work **never** in `TaskRunner`!), showing non-blocking inline loading state & disabling `Run Forecast` until complete; marshal immutable `ForecastRun` back to GUI thread safely with enterprise-selection stale guard!
- **Publish `ForecastCreated(ent_id, run.id)`** on `AppEventBus`.
- **Honest model & insufficient-data UX:** Explicit banner when `len(series) < 3` (backtest `N/A`) or `data_stale=True`; remove hardcoded `"(INR)"` and pass actual `currency` into `ForecastBandChart` & `format_currency`.
- **Upgrade schedule table:** Migrate `_table` to `DataTable[ForecastPoint]` with `tnum` right-aligned values and compact provenance summary.
- **Strict constraint:** Zero changes to `MovingAverageForecastModel` math, window, or 80% interval formula; never fabricate confidence scores.

### 2.5 Risk (`risk.py` — Phase D5)
- Adopt `PageContainer(scrollable=True)` + `PageHeader(eyebrow="Intelligence")`.
- **Eliminate `2N+1` N+1 queries + `apply_theme()` DB reload:** Cache latest portfolio risk rows in memory; `apply_theme()` repaints `DataTable` + `RiskDonutChart` + `RiskGaugeBar` with **zero** SQL queries!
- **Async `_run_assessment()` via `DbExecutor`:** Offload pipeline build + `risk.assess_risk()` onto `DbExecutor`, with inline busy indicator and stale-enterprise guard.
- **Publish `RiskAssessmentCompleted(ent_id, assessment.id)`** on `AppEventBus`.
- **Accessible severity everywhere:** Replace color-only band cells in `_comp_table` with `RiskBadge` semantics (icon + text + grayscale-distinguishable cue); upgrade `RiskGaugeBar` with text band + a11y description.
- **Fix ambiguous `EmptyState`:** Move `"No risk assessment yet"` inside the *Selected Enterprise* card only — never below a populated portfolio table looking like an empty page!
- **Threshold transparency card:** Read live `RiskThresholds` values (`< 35 Low`, `35–69 Medium`, `70–100 High`, `DTI > 0.60`, `positive months < 50%`) to display an honest rule-reference legend.
- **Interactive comparison table:** Clicking a row in `_comp_table` selects that enterprise in `_enterprise_combo` and scrolls/updates the deep-dive panel smoothly.
- **Strict constraint:** Zero changes to risk scoring rules, weights, or thresholds.

---

## 3. Complete Phase D Roadmap (D1–D6)

| Subphase | Scope | Key Files | Dependencies | Key Tests & Visual QA | Acceptance Criteria |
| --- | --- | --- | --- | --- | --- |
| **D1** *(Done)* | Discovery, audit, blueprint & QA checklist | `docs/ui-redesign/17..19_*.md` | Phase C (`fe3aa70`) | Source line verification; clean `git status` | All 3 docs complete; zero code changes |
| **D2** *(Done)* | Shared components (`FinancialValue`, `RiskBadge`, `DateRangePicker`), `KpiCard`/`RiskGaugeBar` a11y & `tnum`, `QtCharts` compact INR axes, hover tooltips, empty state, `NoAnimation`, `currency` param | `components/financial_value.py`, `risk_badge.py`, `date_range_picker.py`, `widgets.py`, `charts.py`, `theme.py`, `components/__init__.py` | D1 approval | Unit tests for all 3 widgets + chart tooltips/axes/empty/theme + grayscale check + Light/Dark PNGs | Complete (`221 passed`, `90%` cov, report `20`) |
| **D3** *(Done)* | **Dashboard** & **Enterprises** redesign (`PageContainer`, `PageHeader.eyebrow`, `DateRangePicker`, `DataTable`, drilldowns, batched SQL queries, `EnterpriseCreated/Updated` events, archive confirmation, RBAC guard) | `pages/dashboard.py`, `pages/enterprises.py`, `main_window.py`, `data_table.py`, `analytics_service.py`, `enterprise/financial/risk/forecast` ports/repos/services | D2 | `test_phase_d3_dashboard_enterprises.py` (`dashboard.py` `93%`, `enterprises.py` `90%`), 15/1,505 benchmark, 100–200% DPI & grayscale PNGs | Complete (report `21`); `0` SQL on theme toggle & inspector switch |
| **D4** *(Done)* | **Financials** redesign (`PageContainer`, `PageHeader(eyebrow="Financial activity")`, native `QDateEdit`, account selector, SQL-scoped `DateRangePicker` + `IncomeExpenseBarChart` + KPIs + ledger, inline `Reverse Entry` & `Correct Entry` dialogs, `TransactionReversed` event, status icons/tooltips, `AuthorizationError` guards, `QtCharts` axis-reset fix) | `pages/financials.py`, `charts.py`, `domain/ports/financial.py`, `financial_repositories.py`, `financial_service.py` | D2, D3 | `test_phase_d4_financials.py`, updated `test_ui_record_transaction.py`, 15/1,515 benchmark, 11+ Light/Dark/DPI PNGs | Complete (report `22`); zero SQL on theme toggle; atomic validation before reversal |
| **D5** *(Done)* | **Forecasting** & **Risk** redesign (`PageContainer`, `PageHeader(eyebrow="Intelligence")`, remove `limit=5000` loop via `get_monthly_flows()`, dynamic non-INR currency, insufficient-history/stale banners, `DbExecutor` async runs with cooperative cancel & stale-result guards, `ForecastCreated`/`RiskAssessmentCompleted` events, batched Risk overview (`31 → 3` SQL), live `RiskService.thresholds` legend, grayscale-safe `DataTable` icons, proxy-safe comparison selection, scoped `EmptyState`, RBAC polish) | `pages/forecasting.py`, `pages/risk.py`, `charts.py`, `empty_state.py`, `risk_service.py`, `main_window.py` | D2, D3 | `test_phase_d5_forecasting_risk.py`, updated `test_ui_stage_d.py`, 15/1,500 benchmark, 18+ Light/Dark/grayscale/DPI PNGs | Complete (report `23`); zero `limit=5000` loop; zero SQL on `apply_theme()`; formulas/thresholds untouched |
| **D6** *(Done)* | Full Phase D integration, cross-phase regression, security/RBAC audit, `15×1,500` & `50×5,000` benchmarks, 20-screenshot Windows Qt visual QA matrix, packaging inspection, full `pytest --cov=gramcred -q`, Ruff, Mypy | `tests/integration/test_phase_d6_integration.py`, `docs/ui-redesign/24_PHASE_D6_FINAL_INTEGRATION_AND_ACCEPTANCE_REPORT.md` | D2–D5 | `248 passed`, `92%` cov, Ruff/Mypy clean (`161` files), `O(1)` SQL scaling verified up to `50×5,000` | Complete — awaiting owner approval (no commit/push/merge) |

---

## 4. Risks & Mitigations

| Risk | Mitigation |
| --- | --- |
| Existing integration tests reference internal attributes (`_kpi_container`, `_summary_label`, `_table.rowCount()`) | Preserve attribute names and read-only contracts; update assertions only when UX intentionally improves (e.g., `DateRangePicker` replacing `_date_combo`) |
| `DbExecutor` async forecast/risk runs racing with user switching enterprises or closing window | Capture `(generation, enterprise_id)` token before submission; ignore stale completions; `MainWindow.closeEvent()` already drains `DbExecutor` before vault flush |
| `QDateEdit` vs ISO `YYYY-MM-DD` edge cases | Format explicitly via `qdate.toString(Qt.DateFormat.ISODate)` and keep domain `_validate_iso_date()` authoritative |
| `EnterprisesPage` / `RiskPage` still slow on 500 enterprises | Replace per-enterprise loop with batched SQL summary/latest-risk read query (using existing indexes + `connection_read(conn)`) |
| `QBarSet`/`QLineSeries` hover tooltips misbehaving in `offscreen` tests | Guard tooltip rendering cleanly (`QToolTip.showText` only on hover signal); unit-test tooltip text formatter directly |
| `record_repayment()` `limit=5000` | Documented separately — do **not** alter repayment domain semantics inside Phase D |

---

## 5. Measurable Phase D Acceptance Criteria

1. All 5 screens adopt `PageContainer` and `PageHeader(eyebrow=...)` consistently across Light & Dark themes.
2. Zero `apply_theme()` calls trigger SQLite queries on any of the 5 screens.
3. Zero `limit=5000` Python reversal loops remain in `presentation/` (`ForecastingPage` uses `get_monthly_flows()`).
4. All mutations across the 5 screens emit their corresponding `AppEventBus` event (`EnterpriseCreated/Updated`, `TransactionRecorded/Reversed`, `ForecastCreated`, `RiskAssessmentCompleted`).
5. `FinancialsPage` supports native `QDateEdit`, SQL-scoped date range (KPI totals == all matching rows), account selection, and RBAC-gated inline `Reverse Entry` with zero history mutation.
6. Every risk severity indicator across Dashboard, Enterprises, and Risk displays **icon + text** (`RiskBadge`), distinguishable in grayscale.
7. Every `QtCharts` chart shows compact INR Y-axis formatting, exact hover tooltips, built-in empty state, and `NoAnimation`.
8. Zero SQLite work runs in `TaskRunner`; zero `QWidget` access occurs in worker threads; median UI-thread work during page switches and theme repaints stays under **`180 ms`** *(excluding Qt's known global `app.setStyleSheet()` baseline tracked from Phase C5)*.
9. `EnterprisesPage` coverage rises from `54%` → **`>= 80%`**, overall repo coverage stays **`>= 90%`**, Ruff and Mypy pass cleanly.
10. Real Windows visual QA passes across Light/Dark themes and `100%`, `125%`, `150%`, `175%`, `200%` DPI.
