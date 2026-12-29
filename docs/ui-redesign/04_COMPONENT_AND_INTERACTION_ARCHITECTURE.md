# 04 — Component & Interaction Architecture

**Scope:** Blueprint for evolving GramCred's native PySide6 component library and adding restrained, Apple-inspired Qt motion — **no web frameworks, zero implementation performed in this milestone.**

---

## 1. Proposed Component Hierarchy

```mermaid
flowchart TD
    Theme["ThemeEngine + Themeable Protocol"] --> AppShell["AppShell (MainWindow)"]
    Anim["MotionController (QPropertyAnimation / Reduced Motion)"] --> AppShell
    Pool["TaskRunner (QThreadPool + Cancellable QRunnable)"] --> Pages["BasePage (lazy refresh, dirty flag, theme hook)"]

    AppShell --> Sidebar["Sidebar (Retain + Animate width)"]
    AppShell --> TopBar["TopBar (Add NotificationCenter trigger + live Search)"]
    AppShell --> StatusBar["StatusBar (Bind real Vault/Encryption state)"]
    AppShell --> Cmd["CommandPalette (New, Ctrl+K modal)"]
    AppShell --> Notif["NotificationCenter (New, persistent bell popover)"]
    AppShell --> Toast["Toast (Retain + slide/fade motion)"]

    Pages --> Shared["Shared Primitives"]
    Shared --> DataTable["DataTable (New: QTableView + AbstractTableModel + Proxy)"]
    Shared --> FinancialValue["FinancialValue (New: tabular nums + polarity)"]
    Shared --> ChartCard["ChartCard (Consolidate SectionCard + Chart + Hover Tooltip + Empty)"]
    Shared --> FilterBar["FilterBar (Consolidate toolbar card pattern)"]
    Shared --> States["EmptyState (Retain) / LoadingState (New) / ErrorState (New)"]
    Shared --> Badges["RiskBadge (Upgrade StatusBadge w/ icons) / SyncIndicator (New)"]
    Shared --> Inputs["DateRangePicker (New: QDateEdit presets) / FormSection (New)"]
    Shared --> AI["ChatMessage (New widget) / ChatInput / AIStatusIndicator"]
```

---

## 2. Existing vs. Proposed Component Responsibility Matrix

| Component | Status | Current File | Action | Proposed Interface / Notes |
| --- | --- | --- | --- | --- |
| `Sidebar` / `SidebarButton` | Existing | `components/sidebar.py` | **Improve** | Smooth width animation (`QPropertyAnimation`), active left-bar slide, tooltip when collapsed, dynamic `Themeable` |
| `TopBar` | Existing | `components/top_bar.py` | **Improve** | Connect `Search` button to `CommandPalette`, add bell icon button for `NotificationCenter`, keep user chip |
| `StatusBar` | Existing | `components/status_bar.py` | **Improve** | Drive encryption label dynamically from live `EncryptedDatabaseVault` state (never hardcoded `"Encrypted vault active"`) |
| `PageHeader` | Existing | `components/page_header.py` | **Retain** | Already clean; add optional breadcrumb slot for enterprise drilldowns |
| `KpiCard` | Existing | `components/widgets.py` | **Improve** | Embed `FinancialValue` (tabular numerals), optional sparkline or delta pill (`+4.2% vs prior`), optional click signal for drilldown |
| `SectionCard` | Existing | `components/widgets.py` | **Retain** | Backbone card primitive |
| `StatusBadge` / `RiskBadge` | Existing | `components/widgets.py` | **Improve** | Optional leading SVG icon (`check_circle`, `alert`, `risk`) for color-independent WCAG status |
| `RiskGaugeBar` | Existing | `components/widgets.py` | **Improve** | Animate value change smoothly via `QPropertyAnimation` (`maximum=100`, 240ms OutCubic) |
| `Banner` | Existing | `components/widgets.py` | **Retain** | Clean semantic callout; ensure `minimumHeight` wraps multi-line text reliably |
| `ToastNotification` | Existing | `components/widgets.py` | **Improve** | Add subtle fade-in/out + 12px rise (`QGraphicsOpacityEffect` + `pos` animation) and action button slot (`"Open Folder"`, `"Undo"`) |
| `EmptyState` | Existing | `components/empty_state.py` | **Retain** | Already vector-SVG-based with CTA signal |
| `LoadingState` / `SkeletonCard` | Missing | *(new)* | **Add** | `QPainter` shimmer placeholder (static subtle pulse if reduced-motion enabled) for async page loads |
| `ErrorState` | Missing | *(new)* | **Add** | Inline recoverable error card with sanitized message + `Retry` signal |
| `DataTable` | Missing | *(new)* | **Add** | `QTableView` + typed `QAbstractTableModel` + `QSortFilterProxyModel` (correct numeric/date sorting, virtual scrolling, pagination bar, styled `RiskBadge` & proportion-bar delegates) |
| `FilterBar` | Duplicated in 7 pages | inline `QFrame` | **Consolidate** | Standard horizontal card container with consistent `12px × 10px` padding, search slot, combo slots, and `Clear` button |
| `FinancialValue` | Missing | *(new)* | **Add** | Exact minor-unit `QLabel` with tabular numerals (`tnum`), polarity icon/sign, tooltip showing full currency code |
| `ChartCard` | Duplicated pattern | inline `SectionCard` + chart | **Consolidate** | Wraps `SectionCard` + `QtCharts` view + empty overlay + hover crosshair readout |
| `DateRangePicker` | Missing | inline `QComboBox` | **Add** | Presets (`All`, `30d`, `90d`, `6m`, `YTD`) + optional custom `QDateEdit` start/end |
| `CommandPalette` | Missing | placeholder toast | **Add** | Modal `Ctrl+K` quick-switcher (`QDialog` frameless L3 shadow) searching pages, enterprises, Knowledge articles, and safe actions (respects RBAC!) |
| `NotificationCenter` | Missing | *(none)* | **Add** | Bell-triggered popover listing session persistence alerts, backup confirmations, sync conflicts, and errors (never logs secrets!) |
| `ChatMessage` | Missing | `QTextBrowser` HTML | **Add** | Native Qt bubble widget supporting rounded corners, Copy button, explicit `Facts`/`Advisory` tag, and clickable deep-link chips |
| `ConfirmationDialog` | Scattered `QMessageBox` | pages | **Consolidate** | Styled theme-aware modal distinguishing `Standard`, `Warning`, and `Destructive` actions (always defaults focus to `Cancel`) |
| `Themeable` Protocol | Missing | *(new)* | **Add** | `@runtime_checkable class Themeable(Protocol): def apply_theme(self, palette: ColorPalette) -> None: ...` — auto-applies theme to registered dialogs & pages |

---

## 3. Native Qt Motion & Interaction Architecture

**Principle:** *Restrained, tactile, hardware-friendly, zero workflow slowdown.*

Create a centralized `presentation/design_system/motion.py` module exposing a `MotionController` that honors:
1. **Windows System Reduced Motion (verified against Qt 6.11.1):** `QStyleHints.accessibility()` (`QAccessibilityHints`) in **PySide6 6.11.1 / Qt 6.11.1 does NOT expose a `motionPreference` API** (only `contrastPreference` / `contrastPreferenceChanged`). Therefore, reduced-motion detection **must** read Win32 **`SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION = 0x1042, ...)`** via `ctypes` (verified working: `ok=1, enabled=True`) plus an explicit override toggle in `Settings`.
2. Existing `ANIMATION` duration tokens in `tokens.py` (`instant=50`, `fast=120`, `normal=180`, `slow=260`).
3. **`QChart.AnimationOption` verified values (Qt 6.11.1):** `NoAnimation (0)`, `GridAxisAnimations (1)`, `SeriesAnimations (2)`, `AllAnimations (3)`.

| Interaction | Trigger | Duration | Easing | Native Qt Behavior | Reduced-Motion Alternative |
| --- | --- | --- | --- | --- | --- |
| Page switch | Sidebar / `Ctrl+1..9` / Palette | `140 ms` | `OutCubic` | Subtle cross-fade (`QGraphicsOpacityEffect` `0.85 → 1.0`) — **never slide full heavy tables** | Instant switch |
| Sidebar collapse | `Ctrl+B` / header toggle | `180 ms` | `InOutCubic` | Animate `minimumWidth`/`maximumWidth` (`236 ↔ 64`), cross-fade labels before resize | Instant snap |
| Nav item active indicator | Click / keyboard | `120 ms` | `OutCubic` | Subtle icon tint + left 3px accent bar transition | Instant state flip |
| Button hover / press | Pointer | `90 ms` | `OutQuad` | QSS tint shift + 1px pressed feel | Keep color shift |
| Card hover (clickable only) | Pointer on drilldown card | `120 ms` | `OutQuad` | Border tint toward `primary_border` (never bounce/lift!) | Static border tint |
| Dialog / `CommandPalette` open | Trigger / `Ctrl+K` | `150 ms` | `OutCubic` | Opacity `0.0 → 1.0` (no slow scaling) | Instant show |
| Toast enter / exit | Notification event | `180 / 140 ms` | `OutCubic` / `InQuad` | Rise 10px + fade in; fade out | Instant show/hide |
| `RiskGaugeBar` value update | Run assessment | `240 ms` | `OutCubic` | Smooth progress bar fill from previous score to new score | Instant value |
| Loading shimmer | Async `TaskRunner` > 180ms | `1200 ms` loop | `InOutSine` | Subtle alpha pulse on `SkeletonCard` (only shown if task >180ms to avoid flash!) | Static muted `"Loading…"` label |
| Chart series reveal | Data update | `220 ms` | `OutCubic` | `QChart.AnimationOption.SeriesAnimations` (disabled when >500 points for perf) | `NoAnimation` |
| Theme switch | Toggle / Settings | `100 ms` | Instant QSS | Fast palette swap without jarring full-window flicker | Instant swap |

**Performance Rule:** Never stack `QGraphicsOpacityEffect` permanently on complex `QTableWidget` or `QChartView` hosts (Qt allocates an offscreen pixmap buffer!). Attach the effect only during the 140ms transition and remove it immediately on `finished`.

---

## 4. Global Keyboard & Accessibility Specification

| Shortcut | Existing | Proposed Blueprint Behavior |
| --- | --- | --- |
| `Ctrl+B` | Toggle sidebar collapse | Retain + animate |
| `Ctrl+K` | Placeholder toast | Open `CommandPalette` (search pages, enterprises, articles, quick actions) |
| `Ctrl+Shift+T` | Toggle Light/Dark theme | Retain + persist via `ThemeEngine` |
| `Ctrl+1..9` | Navigate pages 1–9 | Retain; verify exact mapping matches visual sidebar order (currently `Ctrl+8` = Documents, `Ctrl+9` = Admin — update tooltip hints so users can discover them!) |
| `Esc` | Dialog reject | Close `CommandPalette`, `NotificationCenter`, or modal dialogs cleanly |
| `Enter` | Partial (`_prompt_input`, `LoginDialog` implicit) | Explicitly set `setDefault(True)` on primary form submit buttons; `Enter` activates selected table row inspector |
| `Tab` / `Shift+Tab` | Standard Qt focus | Explicit focus ring (`2px border_focus`) on all interactive controls; add accessible names (`setAccessibleName`) to icon-only buttons (`TopBarIconBtn`, `SidebarCollapseBtn`, `pw_toggle`) |

*(Note: Keep zero-secret handling in `CommandPalette` and `NotificationCenter` — search queries and notifications never log prompts, financial amounts, passwords, or keys.)*

---

## 5. Notification Architecture (No Unnecessary Storage)

GramCred separates ephemeral feedback, session activity, and authoritative persisted alerts so **no new `notifications` SQLite table is introduced unnecessarily**:

| Tier | Examples | Lifetime & Storage | Deduplication |
| --- | --- | --- | --- |
| **Transient Toast** (`ToastNotification`) | Preference saved, theme switched, SHA-256 copied, filter reset, minor validation hint, CSV preview summary | Auto-dismiss `3–5 s`; **never stored** | Replace identical active toast message rather than stacking |
| **Session Notification Center** (`NotificationCenter` bell) | Transaction recorded (`"Entry recorded — SD-01"`, no amount), forecast completed, report exported (filename only), backup created/verified, AI provider error | **In-memory ring buffer** (max 50 entries); **cleared on logout / user switch / exit** | Keyed by `(event_code, entity_id, severity)` with cooldown collapsing repeats into `×N` badge |
| **Persistent / Derived Alerts** | Open sync conflicts (`sync_conflicts WHERE status='open'`), database integrity warnings, latest `VaultPersistenceError` | **Derived dynamically** from existing authoritative tables + `gramcred.log` on startup/refresh — **zero new schema table** | Naturally deduplicated by underlying row/state |

### Mandatory Security & RBAC Rules
- **No sensitive payloads:** Never embed currency amounts, ledger descriptions, passwords, recovery keys, device private keys, or raw AI prompts in toasts or Notification Center entries.
- **RBAC & enterprise isolation:** Each notification carries optional `required_permission` and `enterprise_id`; items are filtered against the current `AuthenticatedContext` before rendering and wiped on logout/account switch.
- **Zero speculative persistence:** Do not add a persistent notification inbox table unless an approved future product requirement specifically needs cross-restart read/unread acknowledgment tracking.
