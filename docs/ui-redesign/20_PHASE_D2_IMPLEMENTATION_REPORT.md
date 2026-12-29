# 20 — Phase D2 Implementation Report: Shared Financial Components & Chart Improvements

**Status:** **IMPLEMENTED & VERIFIED** (uncommitted on `feature/gramcred-phase-b-technical-ux`; awaiting owner review before starting D3).  
**Confirmed:** Phase D3 has **NOT** started. All 5 business screens remain untouched.

---

## 1. Git Baseline

- **Repository:** `Pranjal1-1/GramCred`
- **Branch:** `feature/gramcred-phase-b-technical-ux`
- **Local & remote HEAD (`git ls-remote`):** `fe3aa7086704258a81b300af7009726b8d978844` (`fe3aa70`)
- **`master` (local & remote, untouched):** `e72d4e745fc2b5e8a722605bd70de4bdfb9ee783` (`e72d4e7`)
- **Commit history intact:** `fe3aa70` (Phase C) → `3630881` (Phase B) → `4a41bd7` (Phase A) → `e72d4e7` (`master`)
- **D1 documents preserved untouched:** `17_PHASE_D1_CORE_FINANCIAL_DISCOVERY_AUDIT.md`, `18_PHASE_D_IMPLEMENTATION_BLUEPRINT.md`, `19_PHASE_D_VISUAL_QA_AND_ACCEPTANCE_CHECKLIST.md`
- **No commit, push, merge, reset, or rebase performed.**

---

## 2. Files Inspected

- Docs: `docs/ui-redesign/17..19_*.md`
- Design system: `tokens.py`, `theme.py`, `icons.py`, `components/widgets.py`, `components/data_table.py`, `components/__init__.py`, `design_system/__init__.py`, `charts.py`, `formatters.py`
- Domain / reference: `domain/entities/risk.py`, `pages/dashboard.py`, `pages/financials.py`, `pages/forecasting.py`, `pages/risk.py`
- Existing tests: `tests/unit/test_design_system.py`, `tests/unit/test_phase_a_foundation.py`

---

## 3. Files Created & Modified (Phase D2 Only)

| File | Action | Summary |
| --- | --- | --- |
| `src/gramcred/presentation/design_system/components/financial_value.py` | **New** | `FinancialValue(QLabel)` — exact `int \| None` minor-unit display, tabular numerals, semantic tones, compact/full modes, a11y metadata, `Themeable` |
| `src/gramcred/presentation/design_system/components/risk_badge.py` | **New** | `RiskBadge(QFrame)` — icon + severity text mapped to `RiskLevel` + `unassessed`/`unavailable`, grayscale-safe, WCAG AA contrast, `Themeable` |
| `src/gramcred/presentation/design_system/components/date_range_picker.py` | **New** | `DateRangePicker(QWidget)` — native presets + `QDateEdit(calendarPopup=True)` + `Reset`, `start <= end` validation, ISO `range_changed` signal, keyboard accessible |
| `src/gramcred/presentation/design_system/components/widgets.py` | Modified | Upgraded `KpiCard` (`FinancialValue` / `tnum`, `set_financial_value()`, `set_loading()`, `wordWrap` hint, a11y) and `RiskGaugeBar` (inline `RiskBadge`, `set_unavailable()`, a11y) |
| `src/gramcred/presentation/design_system/charts.py` | Modified | Compact currency `QCategoryAxis` ticks, exact hover tooltips, built-in `QStackedLayout` empty states, zero baselines (hidden from legend), `ForecastBandChart` `currency` param, `QChart.AnimationOption.NoAnimation` |
| `src/gramcred/presentation/design_system/formatters.py` | Modified | Currency-aware `format_compact_currency()` (`k`/`L`/`Cr` for `INR`; `k`/`M`/`B` for non-INR) |
| `src/gramcred/presentation/design_system/theme.py` | Modified | Added Light/Dark QSS rules for `FinancialValue`, `RiskBadge*`, `DateRangeError`, `QDateEdit`, `QDateEdit::drop-down`, `QCalendarWidget` |
| `src/gramcred/presentation/design_system/components/__init__.py` & `design_system/__init__.py` | Modified | Re-exported `FinancialValue`, `RiskBadge`, `DateRangePicker` |
| `tests/unit/test_phase_d2_components.py` | **New** (14 tests) | Unit/widget coverage for all 6 D2 areas |
| `docs/ui-redesign/20_PHASE_D2_IMPLEMENTATION_REPORT.md` | **New** | This report |

**Zero changes to:** `dashboard.py`, `enterprises.py`, `financials.py`, `forecasting.py`, `risk.py`, domain/application/infrastructure layers, DB schema, encryption, RBAC, or packaging.

---

## 4–9. Component & Chart Implementation Summary

- **`FinancialValue` (`98%` cov):** Rejects `float` and `bool` explicitly with `TypeError`; converts exact `int` minor units via existing `format_currency()` / `format_compact_currency()`. Uses verified `QFont.Tag.fromString("tnum")`. Always stores the full exact amount in `toolTip()` and `accessibleDescription()`, even in compact mode. Exposes polarity (`Positive`/`Negative`/`Zero`/`Unavailable`) in `accessibleName`.
- **`RiskBadge` (`98%` cov):** Maps strictly to existing `RiskLevel` (`low` → `shield_check`, `medium` → `alert`, `high` → `risk`) plus neutral `unassessed`/`unavailable` (`info`). Rejects unknown strings with `ValueError`. All 3 severity icons use distinct geometric silhouettes, verified legible in pure grayscale (`risk_badge_grayscale_150.png`). Contrast ratios verified **`>= 4.5:1`** in both Light and Dark themes.
- **`DateRangePicker` (`90%` cov):** Uses native `QComboBox` (`All Time`, `Last 30 Days`, `Last 90 Days`, `Last 6 Months`, `This Year`, `Custom Range`), dual `QDateEdit` (`calendarPopup=True`, `displayFormat="yyyy-MM-dd"`, `minimumWidth=146`), `Reset` button, and inline `DateRangeError` label. Blocks `range_changed` emit when `start > end`. Logical tab order with `StrongFocus` on all 4 controls.
- **`KpiCard` (`99%` cov):** Embeds `FinancialValue` as `_value` (keeping `objectName="MetricValue"` and `set_value()` 100% backward compatible). Adds `set_financial_value()`, `set_loading()`, wrapped hint text, and dynamic `accessibleName`/`Description`.
- **`RiskGaugeBar` (`99%` cov):** Pairs the linear progress bar with an inline `RiskBadge` (eliminating color-only severity communication). Adds `set_unavailable()` and updates accessible name/description (`"Risk score 78 out of 100, High risk"`).
- **`QtCharts` (`93%` cov):**
  - Compact currency Y-axis via `QCategoryAxis` (`AxisLabelsPositionOnValue`) and clean `1/2/5 x 10^k` tick steps.
  - Exact hover tooltips via `QToolTip.showText()` backed by testable pure helpers (`format_bar_tooltip`, `format_line_tooltip`, `format_forecast_tooltip`, `format_slice_tooltip`).
  - Built-in `QStackedLayout` empty state on every chart (`is_empty` property; `RiskDonutChart(0,0,0)` shows empty state instead of a dummy slice).
  - `ForecastBandChart` supports optional `currency` param (default `"INR"`, backward compatible) and preserves `_series_refs` ownership.
  - All 4 charts set `QChart.AnimationOption.NoAnimation` (calm precision & reduced-motion ready, no global `MotionController`).
  - Subtle dotted zero baseline drawn when values cross `0`, with redundant `"Zero Baseline"` legend markers hidden.

---

## 10. API Compatibility Decisions

- Existing `KpiCard(label, value, ...)` / `set_value()`, `RiskGaugeBar.set_score(score, level)`, and all 4 chart `set_data()` / `set_counts()` positional signatures remain 100% backward compatible.
- `format_currency()` in `formatters.py` was **not** narrowed in D2 to avoid breaking any external callers passing `float` — `FinancialValue` enforces strict `int | None` at the widget boundary instead.

---

## 11–13. Tests & Static-Analysis Results

| Gate | Command | Result |
| --- | --- | --- |
| Focused D2 tests | `pytest tests/unit/test_phase_d2_components.py tests/unit/test_design_system.py -q` | **`22 passed in 0.50s`** |
| Full regression suite | `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest --cov=gramcred -q` | **`221 passed in 144.30s`**, **`90%` total coverage** (`12,476` stmts, `1,249` miss) |
| Lint | `.venv\Scripts\ruff.exe check src tests` | **`All checks passed!`** *(fixed `RUF002` `×`→`x` and `I001` import order)* |
| Type check | `.venv\Scripts\mypy.exe src tests` | **`Success: no issues found in 157 source files`** |

Key module coverage: `financial_value.py` **`98%`**, `risk_badge.py` **`98%`**, `date_range_picker.py` **`90%`**, `widgets.py` **`99%`**, `charts.py` **`93%`**, `formatters.py` **`83%`**.

---

## 14. Visual QA Screenshots & Methodology

**Methodology:** Isolated subprocesses using Qt's native `windows` platform plugin with `QT_QPA_PLATFORM=windows:dpiawareness=0`, `QT_AUTO_SCREEN_SCALE_FACTOR=0`, `QT_ENABLE_HIGHDPI_SCALING=1`, and `QT_SCALE_FACTOR` (`1.0`, `1.25`, `1.5`, `1.75`, `2.0`). Exact measured `devicePixelRatioF()` confirmed at all 5 scales. *(Simulates Windows display scaling in Qt without toggling physical monitor OS settings.)*

**Inspected artifacts (`phase_d2_qa/`):**
- `d2_gallery_150_light.png` & `d2_gallery_150_dark.png` (Light/Dark showcase of `FinancialValue`, `RiskBadge`, `DateRangePicker`, `KpiCard`, `RiskGaugeBar`, and charts)
- `d2_charts_150_light.png` & `d2_charts_150_dark.png` (full-height `2x2` QtCharts grid)
- `risk_badge_grayscale_150.png` (pure 8-bit grayscale proof of icon + text distinguishability)
- `d2_gallery_200_dark.png` & `d2_gallery_150_light_narrow.png` (`200%` DPI & `760px` narrow check)

**Defects caught & fixed during visual QA:**
1. `IncomeExpenseBarChart` Y-axis rendered `...` when `addSeries()` ran before `addAxis()` — fixed by registering both axes before `addSeries()`, setting `axis_y.setStartValue(axis_min)`, increasing chart margins to `(10, 8, 10, 6)`, and bumping default `_BaseChartWidget.minimumHeight` to `230`.
2. `QDateEdit` clipped the final digit of `2026-12-28` — fixed with `setMinimumWidth(146)` and adjusted horizontal padding in `theme.py`.
3. `format_compact_currency()` used Indian `L`/`Cr` suffixes on non-INR currencies (`USD 1.0L`) — fixed to use `k`/`M`/`B` for non-INR (`USD 100.0k`).
4. Redundant `"Zero Baseline"` legend markers removed via `legend().markers(zero_line)[i].setVisible(False)`.

---

## 15–17. Performance, Limitations & D1 Deviations

- **Performance:** All D2 widgets are pure in-memory presentation controls (zero SQLite calls, zero worker threads). `22` widget/chart tests complete in `0.50s`.
- **Known limitations:**
  - `DateRangePicker` presets compute relative dates from `date.today()` (screen callers should refresh on day rollover if kept open overnight).
  - Non-interactive `offscreen` hover tests validate tooltip text formatters directly rather than synthetic mouse cursor hovers.
  - `QDateEdit` popups and full 5-screen integration will be visually re-verified when wired into `Dashboard`, `Financials`, `Forecasting`, and `Risk` in D3–D5.
- **Deviation from D1:** `format_currency()` parameter type was left backward-compatible (`int | float`) while `FinancialValue` strictly enforces `int | None`, avoiding unrelated churn in existing helpers. `QCategoryAxis` was used directly for compact currency Y-ticks (verified sharp in Light & Dark).

---

## 18–19. Git Status & Stop Confirmation

Working tree contains only the preserved D1 docs (`17..19`), new D2 report (`20`), and reviewed D2 source/test changes on `feature/gramcred-phase-b-technical-ux`. **`master` untouched at `e72d4e7`. No commit or push performed. Phase D3 has NOT started.**
