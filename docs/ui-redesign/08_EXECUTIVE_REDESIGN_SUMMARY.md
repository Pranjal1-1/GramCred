# 08 — Executive Redesign Summary

**Baseline Audited:** `e72d4e7` (`master`) — GramCred V1 (`0.1.0-dev`)  
**Status:** Complete Audit & Blueprint — **zero production source code modified**.

---

## 1. Current Product Maturity

GramCred is **far past a prototype**. It already has a disciplined 4-layer modular monolith, strong cryptographic security (AES-256-GCM, HKDF-SHA256, Argon2id 64 MiB, Win32 DPAPI, post-commit crash-safe checkpoints), exact integer minor-unit financial math, 12 functional screens under a cohesive Calm Precision Fintech design system, 146 passing tests (90% coverage), and a working PyInstaller + Inno Setup Windows x64 installer.

## 2. Biggest Design & UX Weaknesses Found (Evidence-Backed)

1. **WCAG 2.2 AA contrast gaps (`tokens.py`):** `text_tertiary` fails `4.5:1` in both Light (`3.93:1`) and Dark (`4.26:1`), Light `success / success_subtle` is `4.41:1`, and current control borders fall under `3.0:1` non-text UI contrast (`1.42:1` Light / `1.51:1` Dark).
2. **Dark Mode hardcoded icons & missing checkbox tick:** `LoginDialog`/`RecoveryKeyDialog` (`auth_dialogs.py`) and `_CsvImportDialog` (`financials.py`) hardcode `LIGHT_PALETTE`; checked checkboxes (`theme.py:710`) lack a checkmark glyph.
3. **Color-only risk text & raw chart axes:** Risk comparison relies on colored text without icons; `QtCharts` Y-axes render raw `100000` instead of `INR 1L` and lack hover tooltips.
4. **Incomplete global shell UX:** `Ctrl+K` search is a placeholder toast; no `NotificationCenter`; `StatusBar` statically claims `"Encrypted vault active"`; `Zero` motion/transitions wired despite existing `ANIMATION` tokens.
5. **Minor workflow friction:** Plain text date input in `_TransactionDialog`, no inline `Reverse Entry` button in Financials, no `Verify/Restore Backup` buttons in Admin, slightly clipped report titles, and tall AI header trimming responses at `1360×860`.

## 3. Biggest Technical Risks Found

1. **Silent truncation & duplicated financial logic (`P0`):** `dashboard.py:373`, `analytics.py:305`, and `forecasting.py:366` re-implement reversal filtering inside UI code, and `financials.py:553` silently caps ledger views at `limit=500`. **Correction:** Never load unlimited rows into memory — use SQL pagination (`COUNT(*)`, `page_size=250`), DB-side minor-unit aggregates, and bounded chart datasets.
2. **Zero background worker infrastructure & SQLite safety (`P1`):** All queries, backups, report exports, document encryption, and AI queries run on the GUI thread (`ai_assistant.py:576` uses `QApplication.processEvents()`). Because the live vault is a **single `:memory:` SQLite connection** and standalone reads lack `get_connection_lock(conn)`, Phase B must use a **two-lane executor** (single-thread `DbExecutor` + non-SQLite `QThreadPool`) with locked standalone reads.
3. **`QTableWidget` & eager 12-page startup (`P1`):** Every page loads eagerly at login and uses `QTableWidget` instead of `QTableView` + `QAbstractTableModel`; conversely, switching pages never refreshes stale totals automatically.
4. **Direct repo imports in `AdminPage` (`ARCH-08`):** Bypasses an application service facade.

## 4. Recommended Visual & Product Direction

**Premium Financial Intelligence × Calm Precision × Native Windows Craft** — stay 100% native PySide6 (zero Electron/React rewrite). Keep GramCred's distinctive deep slate-teal (`#0B6E8C` / `#38B2D6`) and anchored dark sidebar, tighten WCAG AA contrast across every token, introduce tabular numerals for exact currency alignment, use crisp native shadows (`QGraphicsDropShadowEffect`) only on popovers/modals, and add restrained `140–240 ms` `OutCubic` Qt animations honoring Windows reduced-motion settings.

## 5. Key New Shared Components Proposed

- **Infrastructure (Phase B):** Two-lane `TaskRunner` (`DbExecutor` `maxThreadCount=1` + non-SQLite `QThreadPool` + cancel flags + generation tokens), `AppEventBus` (lazy invalidation), `Themeable` protocol (Phase A), `MotionController` (Win32 `SPI_GETCLIENTAREAANIMATION` — verified Qt 6.11 has no `motionPreference`).
- **Shell (Phase C):** Real `CommandPalette` (`Ctrl+K`), session-only `NotificationCenter` bell popover + derived persistent alerts (zero new DB table).
- **Data & Feedback:** Paginated `DataTable` (`QTableView` + `QAbstractTableModel`), `FinancialValue` (`QFont.Tag.fromString("tnum")`), icon+text `RiskBadge`, `ChartCard` (compact axes + hover tooltips), `FilterBar`, `DateRangePicker`, `LoadingState` (180ms delayed skeleton), `ErrorState`, `ChatMessage`.

## 6. Implementation Phases

1. **Phase A — Foundation & P0 fixes (tightly scoped):** Contrast tokens (`4.5:1` / `3.0:1` non-text), checkbox tick, Dark Mode dialog/CSV fixes, `Themeable`, validated native shadow helper, version-source decision *(no `TaskRunner`, `DataTable`, `CommandPalette`, `NotificationCenter`, or screen redesigns)*.
2. **Phase B — Infrastructure:** Two-lane `DbExecutor` + `QThreadPool`, locked standalone reads, `AppEventBus`, `AnalyticsService.build_dashboard_summary()`, SQL pagination + `COUNT(*)`, `AdminService`, `DataTable`.
3. **Phase C — Shell:** `CommandPalette`, `NotificationCenter`, dynamic `StatusBar`, lazy theme repaint.
4. **Phase D — Core Financial:** Dashboard, Enterprises, Financials (`QDateEdit` + `Reverse`), Forecasting, Risk.
5. **Phase E — Intelligence & System:** Analytics, Reports, Documents, AI (`ChatMessage`), Knowledge, Admin (Verify/Restore), Settings (section nav).
6. **Phase F — Motion & A11y:** Restrained native Qt transitions, reduced motion, full keyboard/accessible-name polish.
7. **Phase G — QA & Release:** Automated contrast/pagination/worker tests, Windows 100%–200% scaling sign-off, installer rebuild.

## 7. Expected Product Outcome

A visually distinctive, WCAG AA-compliant, non-blocking, keyboard-fast native Windows financial intelligence workstation whose UX polish matches the strength of its existing security, encryption, and exact-decimal accounting core.

## 8. Blueprint Document Index (`docs/ui-redesign/`)

1. [01_REPOSITORY_AND_ARCHITECTURE_AUDIT.md](01_REPOSITORY_AND_ARCHITECTURE_AUDIT.md)
2. [02_SCREEN_BY_SCREEN_UI_AUDIT.md](02_SCREEN_BY_SCREEN_UI_AUDIT.md)
3. [03_PREMIUM_VISUAL_DESIGN_SYSTEM.md](03_PREMIUM_VISUAL_DESIGN_SYSTEM.md)
4. [04_COMPONENT_AND_INTERACTION_ARCHITECTURE.md](04_COMPONENT_AND_INTERACTION_ARCHITECTURE.md)
5. [05_PERFORMANCE_AND_TECHNICAL_UX_AUDIT.md](05_PERFORMANCE_AND_TECHNICAL_UX_AUDIT.md)
6. [06_IMPLEMENTATION_ROADMAP_AND_ACCEPTANCE_CRITERIA.md](06_IMPLEMENTATION_ROADMAP_AND_ACCEPTANCE_CRITERIA.md)
7. [07_VISUAL_QA_CHECKLIST.md](07_VISUAL_QA_CHECKLIST.md)
8. [08_EXECUTIVE_REDESIGN_SUMMARY.md](08_EXECUTIVE_REDESIGN_SUMMARY.md) *(this file)*
9. [09_TECHNICAL_REVIEW_AND_DECISIONS.md](09_TECHNICAL_REVIEW_AND_DECISIONS.md) *(mandatory technical corrections & review gate)*
