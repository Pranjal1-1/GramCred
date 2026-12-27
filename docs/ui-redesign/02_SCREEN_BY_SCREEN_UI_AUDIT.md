# 02 — Screen-by-Screen UI Audit (All 12 Areas + Auth Dialogs)

Every finding is tagged: **Confirmed issue** · **Potential issue** · **Improvement opportunity**.  
Inspected against baseline commit `e72d4e7` and live Windows 11 150% DPI (`2040×1290`) screenshots.

---

## Screen 01 — Dashboard (`src/gramcred/presentation/pages/dashboard.py`)

- **Current implementation:** Scrollable `QScrollArea` with `PageHeader` (Date Range, Enterprise filter, Refresh), 3×2 `KpiCard` grid, dynamic `Banner` insight, 2 `QtCharts` (`IncomeExpenseBarChart`, `CashFlowLineChart`), bottom row (`Enterprise Performance` `QTableWidget` + `RiskDonutChart`), and `Recent Transactions` `QTableWidget`.
- **Strengths:** Clean 3×2 KPI hierarchy, real live DB figures (zero mocks), semantic insight banner, polished Light/Dark balance.
- **Confirmed issues:**
  - `dashboard.py:372-385` duplicates reversed-entry filtering and loan/cash-flow aggregation in presentation code with silent `limit=500` enterprises (`dashboard.py:314,332`) / `limit=5000` transactions (`dashboard.py:373`) truncation.
  - `charts.py:130,206` renders raw Y-axis numbers (`100000` instead of `INR 1L` / `100k`) despite importing `format_compact_currency`.
  - Refresh never runs automatically after mutations in Financials/Enterprises until user clicks `Refresh`.
- **Potential issues:** On 100+ enterprises × thousands of transactions, `DashboardPage.refresh()` runs N+1 synchronous SQLite calls on the GUI thread, risking visible frame stalls.
- **Improvement opportunities:** Add sparkline micro-trends or period-over-period delta pills (`+8.2% vs prior period`) inside KPI cards; allow clicking an `Enterprise Performance` row to jump straight to that enterprise's inspector; add quick-action chips (`Record Entry`, `Run Forecast`, `Generate Report`).
- **Visual hierarchy / Interaction / Technical:** Hierarchy is strong above the fold; below-the-fold `Enterprise Performance` + `Risk Donut` sit partially clipped at `1360×860`. Replace `QTableWidget` with `DataTable` backed by a single `AnalyticsService.build_dashboard_dto()` query.
- **Proposed redesign direction:** Move aggregation into `AnalyticsService` using **database-side SQL aggregates and bounded chart datasets** (never unlimited in-memory loading), tighten top KPI vertical padding by 8px so charts sit cleanly inside `1360×860`, enable compact axis labels & hover tooltips, and support click-through drilldown.
- **Priority:** **P0** (aggregation centralization & silent limit removal) / **P1** (hover tooltips, drilldown, auto-refresh).

---

## Screen 02 — Enterprises (`src/gramcred/presentation/pages/enterprises.py`)

- **Current implementation:** 4-KPI strip (`Total`, `Active`, `Inactive/Archived`, `High Risk`), search/status/sector/sort toolbar, master-detail `QSplitter` (`QTableWidget` 7 cols + `Enterprise Details` panel with `RiskGaugeBar` and `View / Edit`), and 5-tab `EnterpriseDialog`.
- **Strengths:** Clean master-detail workflow, complete multi-tab edit dialog (`Details`, `Financials`, `Forecast & Risk`, `History`, `Documents`), crisp status color coding.
- **Confirmed issues:**
  - `enterprises.py:618,759` runs N+1 `list_assessments(e.id, limit=1)` and `get_summary` calls on the GUI thread for every enterprise row.
  - Inline `Enterprise Details` panel omits direct quick actions (`Record Transaction`, `Open Documents`, `Run Risk`), forcing users to open the modal `EnterpriseDialog` or switch sidebar pages manually.
- **Potential issues:** Very long enterprise names or wide sector tags may compress the table `Name` column at `1024px` minimum window width; `EnterpriseDialog` does not subscribe to `apply_theme(palette)`.
- **Improvement opportunities:** Add segmented status pills (`All | Active | Inactive | Archived`), quick-copy enterprise code, breadcrumb jump links (`View Ledger →`, `View Forecast →`), and structured 2-column metadata grid in `Enterprise Details` instead of stacked single-line labels.
- **Priority:** **P1** (cross-page quick navigation & dialog theme sync) / **P2** (metadata grid polish).

---

## Screen 03 — Financials (`src/gramcred/presentation/pages/financials.py`)

- **Current implementation:** 4-KPI strip, toolbar (`Enterprise`, search, type filter, sort), summary line, 6-col append-only `QTableWidget`, `_TransactionDialog` (`Save Entry` with `VaultPersistenceError` handling), `_CsvImportDialog` (using `batch_commit_hooks`).
- **Strengths:** Exact `Decimal` / integer minor-unit math, color-coded `Income`/`Expense` amounts, append-only reversal safety, batch-coalesced encrypted CSV import, honest validation & persistence error dialogs.
- **Confirmed issues:**
  - `financials.py:553` hard-caps ledger loading at `limit=500` with **zero pagination or truncation warning** — enterprises with >500 entries silently hide older transactions!
  - `financials.py:338,340,342` (`_CsvImportDialog._run_preview`) hardcodes `LIGHT_PALETTE.success/warning/danger` instead of active theme palette (poor contrast in Dark Mode).
  - Date input in `_TransactionDialog` uses plain text `QLineEdit` instead of a native `QDateEdit` calendar picker (higher typo friction).
  - Missing visible inline **Reverse Entry** action in the ledger row / toolbar (reversal workflow exists in `FinancialService` but requires discovering it programmatically/outside primary table actions).
- **Potential issues:** Currency column alignment and category free-text casing (`milk_sales` vs `Milk Sales` vs `yarn`) can visually fragment summaries.
- **Improvement opportunities:** Upgrade to `QTableView` + `QAbstractTableModel` with **server/SQL pagination (`page_size=250`, hard max `500`), exact `COUNT(*)` total indicator, clear `(Filtered)` badge, and SQL-side summary totals across all matching rows** (never unlimited in-memory loading), humanize category chips cleanly, add inline `Reverse` confirmation drawer, add right-aligned tabular figures, and adopt `QDateEdit` with calendar popup.
- **Priority:** **P0** (replace silent 500-row cap with SQL pagination + accurate totals & fix Dark Mode colors in `_CsvImportDialog`) / **P1** (`QDateEdit`, `Reverse` action, Model/View ledger).

---

## Screen 04 — Forecasting (`src/gramcred/presentation/pages/forecasting.py`)

- **Current implementation:** Scrollable layout with horizon selector (`3/6/12m`), `Refresh`, `Run Forecast`, enterprise strip, advisory `Banner`, 4 KPIs, `ForecastBandChart` (historical actuals + dashed prediction + shaded uncertainty band), 5-col horizon schedule `QTableWidget`, and selectable `Run History` list.
- **Strengths:** Honest baseline provenance (`moving_average_baseline`), clear uncertainty band, real historical actuals, explicit advisory disclaimer, `QAreaSeries` ownership bug already fixed.
- **Confirmed issues:**
  - `forecasting.py:366-369` duplicates reversal-filtering logic directly in presentation code.
  - Defaults to alphabetically first enterprise (`HT-02`), often showing the empty state even when another enterprise already has forecast runs.
  - `ForecastBandChart` has no hover readout showing exact month, point estimate, lower bound, and upper bound.
- **Potential issues:** Clicking `Run Forecast` executes dataset build + forecast synchronously on the GUI thread.
- **Improvement opportunities:** Add scenario sensitivity strip (Conservative / Baseline / Optimistic explanation derived transparently from existing bounds — never invented!), clear plain-language takeaway callout explaining what MAE/RMSE mean in INR, and smart default selecting the first enterprise with runs (or showing a portfolio switcher badge).
- **Priority:** **P1** (hover crosshairs, smart enterprise default, plain-language metric explanations) / **P2** (scenario comparison UI).

---

## Screen 05 — Risk (`src/gramcred/presentation/pages/risk.py`)

- **Current implementation:** 4 portfolio KPIs (`Assessed`, `Low`, `Medium`, `High`), advisory `Banner`, `RiskDonutChart` + band-filterable `Enterprise Risk Comparison` table, inspector with `RiskGaugeBar`, 5-col rule factor table (`format_evidence_text`), recommendations list, and assessment history.
- **Strengths:** Excellent explainability, deterministic rule evidence with zero raw `minor` leaks, clear separation of facts vs. advisory assessments, restrained palette.
- **Confirmed issues:**
  - Band column in `Enterprise Risk Comparison` relies primarily on uppercase colored text (`LOW`/`MEDIUM`/`HIGH`) rather than icon + pill badge (`StatusBadge`) for colorblind accessibility.
  - `RiskPage.refresh()` queries latest assessments per enterprise in a synchronous loop on the GUI thread.
- **Potential issues:** On long factor explanations, `QTableWidget` row height may clip multi-line wrapped evidence text unless `resizeRowsToContents()` is invoked after population.
- **Improvement opportunities:** Add non-color geometric icons inside risk badges (check circle / triangle / octagon), sparkline/delta showing score change since previous assessment (`↓ -12 pts vs last run`), and quick `Run Risk for All Enterprises` batch workflow with progress indicator.
- **Priority:** **P1** (icon+text risk badges for WCAG color independence, `resizeRowsToContents` check) / **P2** (delta vs prior assessment).

---

## Screen 06 — Analytics (`src/gramcred/presentation/pages/analytics.py`)

- **Current implementation:** Date/enterprise filters, 4 KPIs (`Income`, `Expenses`, `Latest MoM Net`, `Data Warnings`), coverage note `Banner`, `IncomeExpenseBarChart`, `CashFlowLineChart`, `Category Breakdown` `QTableWidget`, `Loan & Balance Analysis` `QTableWidget`.
- **Strengths:** Honest omission of unsupported YoY metrics (<24 months), real MoM delta, live data-quality warning count, crisp chart pairing.
- **Confirmed issues:**
  - `analytics.py:305-309` duplicates reversed-entry filtering & aggregation on the GUI thread (identical to `dashboard.py`).
  - Category names display raw snake_case (`milk_sales`, `loom_sales`) instead of humanized labels (`Milk Sales`, `Loom Sales`).
  - Charts lack interactive hover tooltips, period-drilldown click events, and compact currency Y-axis labels.
- **Potential issues:** On small datasets with 0 loans, `Loan & Balance Analysis` renders an empty table box with headers instead of a subtle inline empty state message.
- **Improvement opportunities:** Replace empty loan table with concise inline empty hint; add horizontal proportion bar inside `Category Breakdown` `Share` column (painted via `QStyledItemDelegate`); add CSV export of filtered analytics breakdown; support comparing 2 selected enterprises side by side.
- **Priority:** **P1** (deduplicate aggregation into `AnalyticsService`, humanize categories, inline loan empty state) / **P2** (inline share bars, side-by-side comparison).

---

## Screen 07 — Reports (`src/gramcred/presentation/pages/reports.py`)

- **Current implementation:** Catalogue/title/currency strip, `QSplitter` with `Snapshot History` `QTableWidget` (left) and `Report Preview` card (right: SHA-256 badge, 5 KPIs, `RiskDonutChart`, `Export CSV`, `Export JSON`).
- **Strengths:** SHA-256 reproducibility badge, live visual preview before export, atomic CSV/JSON exports, honest error handling.
- **Confirmed issues:**
  - `Title` column truncates typical titles (`"Year-End Portfoli..."`) because `SHA-256` and `Created` consume fixed content width inside the left splitter pane.
  - Report catalogue currently exposes only **one** report type (`Portfolio Summary`) without a visual report picker for future enterprise-specific snapshots.
  - Export uses synchronous file write on GUI thread and shows a modal `QMessageBox` instead of a crisp toast with `"Open Folder"` action.
- **Potential issues:** `currency_combo` lets users pick `USD` even when ledger records are `INR` — should clearly label it as display/snapshot tag or lock/warn when mismatched with ledger currency.
- **Improvement opportunities:** Add `"Copy SHA-256"` button on the preview badge, `"Open Containing Folder"` action after export, cleaner splitter ratio (`55/45` or stacked date under title so titles never truncate), and explicit empty-state preview when no row is selected.
- **Priority:** **P1** (prevent title truncation, currency-mismatch warning, Copy SHA-256) / **P2** (Open Folder toast action).

---

## Screen 08 — Documents (`src/gramcred/presentation/pages/documents.py`)

- **Current implementation:** 3-KPI strip (`Total`, `Encrypted at Rest`, `Total Storage`), enterprise/search/MIME filter toolbar, `QSplitter` with 5-col `QTableWidget` (col 3 preserved as `"Yes"`/`"No"`) and `Document Details` inspector (`Encrypted at Rest` badge, metadata, `4×16` wrapped SHA-256, `Verify && Save Copy`, `Archive Document` with confirmation).
- **Strengths:** Honest encryption badge strictly bound to `doc.encrypted`, crisp `4×16` SHA-256 fingerprint, confirmation-gated archival, clean empty state.
- **Confirmed issues:**
  - `documents.py:448` reads full attachment bytes (`src.read_bytes()`) and encrypts synchronously on the GUI thread (freezes UI on large PDFs/scans up to `DEFAULT_MAX_BLOB_BYTES`).
  - No inline image/text preview inside `Document Details` (even for safe small PNG/JPEG attachments decrypted in memory).
- **Potential issues:** Table shows `"Yes"`/`"No"` plain text (retained for test compatibility) while visual richness could improve via a custom `QStyledItemDelegate` pill painting `"Yes"` cleanly without breaking `item(row, 3).text()`.
- **Improvement opportunities:** Add drag-and-drop file attachment zone, safe in-memory thumbnail preview for image attachments (never writing decrypted bytes to temp disk!), `"Copy SHA-256"` button, and background worker for attach/verify/export.
- **Priority:** **P1** (async file read/encrypt/export) / **P2** (drag-and-drop, in-memory image preview, delegate badge).

---

## Screen 09 — AI Assistant (`src/gramcred/presentation/pages/ai_assistant.py`)

- **Current implementation:** Provider status card (`OFFLINE AVAILABLE` / `REQUIRES CONSENT` / `MODEL UNAVAILABLE`), controls bar (`Provider`, `Context`, `Enterprise`, warning `Banner` + external consent checkbox), `QSplitter` (`Selected Enterprise` / `All My Chats` history list + `QTextBrowser` solid table-bubble chat view + quick-prompt chips + composer).
- **Strengths:** Exemplary AI honesty & safety (clear distinction between rule-based explainer vs. unconfigured local LLM vs. consent-gated cloud stub), advisory-only labels, RBAC denial banners, enterprise isolation, confirmation on clear.
- **Confirmed issues:**
  - `ai_assistant.py:576` calls `QApplication.processEvents()` synchronously as a pseudo-loading state instead of using a real async worker with animated thinking indicator.
  - At `1360×860` / 150% DPI, a single 12-line financial summary bubble slightly clips at the bottom viewport edge because the status banner + controls bar + quick chips consume ~260px of vertical height.
- **Potential issues:** `QTextBrowser` HTML table rendering does not support true rounded message bubbles, inline interactive buttons (e.g., `"Open Risk Page →"`), or copy-message buttons without moving to native Qt widget message cards (`QWidget` inside `QScrollArea`).
- **Improvement opportunities:** Migrate chat transcript from `QTextBrowser` HTML to native `ChatMessage` widgets (rounded corners, copy button, clickable source links opening Knowledge/Risk/Financials directly!), compact the status + controls strip into a single cohesive header row to gain +80px reading height, and show context-pill tokens (`Enterprise: SD-01`, `Scope: Financials`) above the composer.
- **Priority:** **P1** (async worker replacing `processEvents()`, compact vertical header) / **P2** (native `ChatMessage` widgets with copy & deep links).

---

## Screen 10 — Knowledge (`src/gramcred/presentation/pages/knowledge.py`)

- **Current implementation:** 3-KPI strip, carded search toolbar with result summary, 3-pane `QSplitter` (`Categories` | `Articles` | `QTextBrowser` Markdown reader + stacked full-width Related Guides buttons).
- **Strengths:** 100% offline, instant relevance-ranked search, clean inline `<code>` pills, full-width escaped Related Guides buttons, crisp Light/Dark readability, `Reset Filters` empty state.
- **Confirmed issues:** None critical — cleanest page in the application.
- **Potential issues:** Three horizontal panes (`255 + 290 + 560`) become cramped near minimum window width (`1024px`).
- **Improvement opportunities:** Add `"Copy Code"` / `"Open Related Screen"` interactive links inside guides, highlight matched search tokens subtly in article previews, show reading-time estimate (e.g., `"2 min read"`), and collapse `Categories` into a compact dropdown automatically below `1120px` width.
- **Priority:** **P2** (narrow-width responsive collapse, search-term highlighting, reading time).

---

## Screen 11 — Administration (`src/gramcred/presentation/pages/admin.py`)

- **Current implementation:** 5-tab `QTabWidget`: **Diagnostics** (4 health KPIs, counts, copyable JSON), **Backups** (3 KPIs, `Create Encrypted Backup`, 6-col table), **Sync Conflicts** (empty state + confirmation-gated resolution), **Audit Log** (RBAC-gated, event filter, shortened IDs with tooltips, formatted currency), **Users & Roles** (RBAC-gated non-secret user list + read-only `ROLE_PERMISSIONS` matrix).
- **Strengths:** Strict secret hygiene (zero hashes/keys/secrets displayed), clear RBAC gating with permission banners, confirmation gates on conflict resolution, formatted audit amounts.
- **Confirmed issues:**
  - `admin.py:490,550` imports `SqliteAuditLogger` and `SqliteUserRepository` directly (`ARCH-08`) instead of calling an application service.
  - `Create Encrypted Backup` runs synchronously on the GUI thread (freezes UI for large DBs).
  - No UI action to **verify** or **restore** an existing backup directly from the Backups table (even though `EncryptedBackupService.verify_backup()` and `restore_backup()` exist!).
- **Potential issues:** `AdminPage` mixes read-only observability tabs (`Diagnostics`, `Audit Log`) with privileged operational tabs (`Backups`, `Sync Conflicts`) without a stronger visual privilege boundary.
- **Improvement opportunities:** Add `Verify Backup` and confirmation-gated `Restore Backup` buttons in `Backups` tab (running on background worker with progress!), route user/audit reads through an `AdminService`, and style privileged/destructive action groups inside a subtle tinted danger/warning footer strip.
- **Priority:** **P1** (async backup create/verify/restore, expose existing Verify/Restore actions, service-layer routing) / **P2** (visual privilege distinction).

---

## Screen 12 — Settings (`src/gramcred/presentation/pages/settings.py`)

- **Current implementation:** Scrollable bounded `860px` column with 5 `SectionCard` blocks: **Appearance** (persisted `System`/`Light`/`Dark`), **Security & Encryption** (key ID, retained count, DPAPI badge, Password vs Recovery Key vs Root Key explanation), **Backup & Recovery** (backup path, warning banner, confirmation-gated `Rotate Encryption Key`), **AI Assistant & Privacy** (read-only status), **About GramCred**.
- **Strengths:** Bounded readable line length, honest settings only (zero fake controls), crystal-clear cryptographic credential distinction, confirmation-gated rotation defaulting to `No`, working `preferences.json` persistence.
- **Confirmed issues:**
  - Single long vertical scroll requires scrolling past Security & Backup to reach AI or About; no left-rail category jump list.
  - No UI button to **open the backups folder** or **change login password** / **test recovery key** directly (even though users manage encryption carefully here).
- **Potential issues:** `SettingsPage._on_theme_changed()` writes `preferences.json` **in addition to** `MainWindow._persist_theme_preference()` (redundant duplicate write on every dropdown change).
- **Improvement opportunities:** Add compact section anchor list (or horizontal pill tabs: `General | Security | Backup & Recovery | AI & Privacy | About`), deduplicate `preferences.json` write to `MainWindow` / `ThemeEngine`, add `"Open Backup Folder"` and `"Verify Recovery Key"` (read-only check without exposing secrets!) utilities.
- **Priority:** **P1** (remove duplicate theme write) / **P2** (category sub-navigation, Verify Recovery Key & Open Folder helpers).

---

## Auth & Onboarding Dialogs (`src/gramcred/presentation/pages/auth_dialogs.py`)

- **Confirmed issue (`P0`):** `RecoveryKeyDialog` (`lines 51, 80`) and `LoginDialog` (`lines 145, 197, 236`) **hardcode `LIGHT_PALETTE`** for SVG icons (`key`, `copy`, `brand`, `eye`/`eye_off`). When Dark Mode is persisted via `preferences.json`, launching GramCred renders dark ink icons on dark obsidian backgrounds with poor contrast.
- **Improvement opportunity (`P2`):** Add explicit `setDefault(True)` on `submit_btn` in `LoginDialog` so `Enter` always submits cleanly, and add a password-strength meter bar (non-blocking) in bootstrap mode.
