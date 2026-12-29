# 19 — Phase D Visual QA & Acceptance Checklist

**Applies To:** Phase D2–D6 verification across **Dashboard, Enterprises, Financials, Forecasting, Risk**, and shared financial components (`FinancialValue`, `RiskBadge`, `DateRangePicker`, `QtCharts`).  
**Status Legend:** `[ ]` Pending · `[x]` Verified · `N/A` Not applicable.

---

## 1. Themes & Token Compliance (Light & Dark)

- [ ] Light theme (`LIGHT_PALETTE`) and Dark theme (`DARK_PALETTE`) render with equal visual polish across all 5 screens and dialogs (`_TransactionDialog`, `_CsvImportDialog`, `EnterpriseDialog`, `Reverse Entry` confirmation).
- [ ] Zero hardcoded hex colors introduced in any screen or shared component.
- [ ] Zero stale `QColor` foreground cells after toggling Light ↔ Dark (verified on `Dashboard`, `Enterprises`, `Financials`, `Forecasting`, `Risk`).
- [ ] Switching themes triggers **zero SQLite queries** on all 5 screens (verified via `conn.set_trace_callback()`).
- [ ] WCAG 2.2 AA contrast verified:
  - [ ] Normal text `>= 4.5:1` on surface, background, and subtle badge tints.
  - [ ] Large text & meaningful non-text UI (`border_control`, chart series, focus rings) `>= 3.0:1`.
  - [ ] `RiskBadge` (`Low`, `Medium`, `High`, `Unassessed`) remains clearly distinguishable in **grayscale screenshot check**.
- [ ] Consistent `PageContainer` margins (`24/20/24/20` fixed, `24/20/24/24` scrollable) and `PageHeader(eyebrow=...)` left-aligned flush with `TopBar` breadcrumb.

---

## 2. DPI Scaling & Window Breakpoints Matrix

Test using real Windows DPI or isolated Qt `windows:dpiawareness=0` + `QT_SCALE_FACTOR` subprocesses (record exact measured `devicePixelRatioF()` and methodology honestly):

- [ ] **100% (`dpr=1.0`)** — Light & Dark
- [ ] **125% (`dpr=1.25`)** — Light & Dark
- [ ] **150% (`dpr=1.5`, OS native)** — Light & Dark
- [ ] **175% (`dpr=1.75`)** — Light & Dark
- [ ] **200% (`dpr=2.0`)** — Light & Dark

Breakpoints checked at every scale:
- [ ] **`1024 × 660`** (minimum window size — zero clipped buttons/KPIs/tables, horizontal scrolling avoided or clean inside tables only)
- [ ] **`1280 × 800`** (primary laptop baseline)
- [ ] **`1440 × 900`** (standard desktop)
- [ ] **`1920 × 1080`** (full-HD wide — prose/forms bounded cleanly where `max_width` used; tables/charts expand gracefully)

Visual checks at each breakpoint:
- [ ] SVG icons crisp (no blur or pixelation).
- [ ] `KpiCard` & `FinancialValue` numbers do not truncate or wrap awkwardly on large INR values (e.g., `INR 12,34,56,789.50` / `INR 12.3Cr`).
- [ ] `DateRangePicker` preset, `QDateEdit` calendars, and `Reset` fit without overlapping header actions.
- [ ] No double/nested scrollbars inside `Financials` or `Enterprises` (`scrollable=False`).
- [ ] Dark-mode/slim scrollbars consistent inside overflowing views.
- [ ] Long enterprise names, descriptions, and rule evidence wrap or elide with full tooltips.

---

## 3. Keyboard Accessibility & Assistive Metadata

- [ ] Full mouse-free traversal (`Tab` / `Shift+Tab`) across filters, `DateRangePicker`, `DataTable`, row selection, inspector actions, dialogs, and buttons on all 5 screens.
- [ ] Visible high-contrast focus indicator on every interactive control (`border_focus`).
- [ ] `FinancialValue` exposes clear `accessibleName` / `accessibleDescription` (sign + currency + value, or unavailable).
- [ ] `RiskBadge` and `RiskGaugeBar` expose severity text + score in accessible name/description.
- [ ] `DateRangePicker` calendar popup works via keyboard (`Alt+Down`, arrows, `Enter`, `Esc`).
- [ ] `QDateEdit` in `_TransactionDialog` accepts keyboard entry and calendar selection.
- [ ] Screen-reader honesty note: do **not** claim full NVDA/Narrator compliance unless manually tested with a screen reader.

---

## 4. Financial Correctness & Integrity

- [ ] All monetary calculations use exact `Decimal` or integer minor units (zero binary `float` sums).
- [ ] `FinancialsPage` KPI totals reflect **all** matching records for the active enterprise + date range (verified against multi-page dataset `> 250` rows — never computed from visible page alone!).
- [ ] `FinancialsPage` `Save Entry` still closes dialog on success, refreshes ledger & KPIs, emits `TransactionRecorded`, and preserves form inputs on validation / DB / `VaultPersistenceError`.
- [ ] Inline `Reverse Entry`:
  - [ ] Disabled/denied without `Permission.FINANCIAL_CORRECT`.
  - [ ] Disabled on `REVERSAL` entries and already-reversed entries.
  - [ ] Prompts for reason + confirmation.
  - [ ] Never mutates or deletes the original SQLite row (append-only trigger intact).
  - [ ] Excludes original + reversal cleanly from KPI totals, monthly charts, and recent activity.
  - [ ] Emits `TransactionReversed` and updates `Dashboard` / `Forecasting` / `Risk` on next visit.
- [ ] Multi-account enterprises allow selecting target account (no silent `accounts[0]` assumption).
- [ ] `Enterprise` archive/restore prompts for confirmation and preserves revision history.
- [ ] `Forecasting` uses `FinancialService.get_monthly_flows()` (zero `limit=5000` Python reversal loop) and never alters `MovingAverageForecastModel` math or fabricates confidence scores.
- [ ] `Risk` never alters `RiskThresholds` or scoring rule weights; threshold legend matches `domain/entities/risk.py` verbatim.
- [ ] RBAC & enterprise data isolation preserved on every read, mutation, and drilldown.

---

## 5. Chart Accuracy & States (`QtCharts`)

- [ ] Y-axes format compact INR (`k`, `L`, `Cr`) accurately — zero raw `%.0f` floats.
- [ ] Hover tooltips show **exact** currency value (matching underlying integer minor units).
- [ ] Legends readable in both Light & Dark themes with sufficient contrast.
- [ ] Zero-baseline clearly visible when cash flow crosses `0` (negative months).
- [ ] `ForecastBandChart` uses actual `currency` (not hardcoded `INR`) and keeps `QAreaSeries` refs safe against GC.
- [ ] Empty datasets display clean built-in empty state inside every chart (no blank white/black box).
- [ ] `QChart.AnimationOption.NoAnimation` active across all 4 charts (reduced-motion compatible).

---

## 6. Loading, Empty, Error & Async Safety States

- [ ] Zero SQLite operations submitted to `TaskRunner` (verified by audit).
- [ ] Zero `QWidget` mutations from worker threads (results marshaled via queued signals).
- [ ] `ForecastingPage._run_forecast()` and `RiskPage._run_assessment()` show clear inline loading state, disable duplicate clicks, and ignore stale results if user switches enterprises mid-run.
- [ ] `Dashboard` distinguishes **no enterprises** from **permission restricted**.
- [ ] `Forecasting` clearly explains **insufficient history (`< 3` months → backtest `N/A`)** and **`data_stale`**.
- [ ] `Risk` places `"No risk assessment yet"` inside the *Selected Enterprise* card (not looking like an empty portfolio).
- [ ] `Financials` handles `AuthorizationError` gracefully on enterprise list and summary loads.
- [ ] Window close while async job runs drains `DbExecutor` cleanly before encrypted vault flush.

---

## 7. Performance & Automated Verification Gates

- [ ] Benchmark dataset tested: **15 enterprises / 1,500 txs** AND **50 enterprises / 5,000 txs** (median of `>= 5` runs, documented methodology).
- [ ] UI-thread navigation & repaint operations stay under **`180 ms`** target *(separately reporting Qt's global `app.setStyleSheet()` baseline tracked from Phase C5)*.
- [ ] Zero unexpected SQLite queries on clean repeated page switches (`conn.set_trace_callback()` == `0`).
- [ ] `EnterprisesPage` coverage **`>= 80%`** (up from `54%` baseline).
- [ ] Full `pytest --cov=gramcred -q` passes with **`>= 90%`** total coverage (zero weakened/skipped tests).
- [ ] `ruff check src tests` passes cleanly.
- [ ] `mypy src tests` passes cleanly.
