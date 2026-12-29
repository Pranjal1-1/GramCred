# 11 — Phase C Discovery & Implementation Plan (Premium Application Shell & Navigation)

**Status:** **PHASE C COMPLETE (C1–C5 IMPLEMENTED & VERIFIED)** (uncommitted on `feature/gramcred-phase-b-technical-ux`; see [12_PHASE_C1_IMPLEMENTATION_REPORT.md](12_PHASE_C1_IMPLEMENTATION_REPORT.md), [13_PHASE_C2_IMPLEMENTATION_REPORT.md](13_PHASE_C2_IMPLEMENTATION_REPORT.md), [14_PHASE_C3_IMPLEMENTATION_REPORT.md](14_PHASE_C3_IMPLEMENTATION_REPORT.md), [15_PHASE_C4_IMPLEMENTATION_REPORT.md](15_PHASE_C4_IMPLEMENTATION_REPORT.md), and [16_PHASE_C5_FINAL_QA_AND_ACCEPTANCE_REPORT.md](16_PHASE_C5_FINAL_QA_AND_ACCEPTANCE_REPORT.md)). Awaiting owner approval to commit and push.  
**Verified Baseline:**
- Branch: `feature/gramcred-phase-b-technical-ux`
- Local & Remote HEAD: `3630881b936094912fc3b9dcb8fdf663639fd417` (`3630881`)
- Phase A commit (in history): `4a41bd792783539509acb51e0df1bdc5f1b9dcba` (`4a41bd7`)
- `master` (local & remote, untouched): `e72d4e745fc2b5e8a722605bd70de4bdfb9ee783` (`e72d4e7`)
- Working tree: Clean prior to creating this planning document.

---

## 0. Blueprint Conflict Reconciliation

Before finalizing Phase C scope, three conflicts between earlier blueprint documents and the Phase C charter must be made explicit:

| Topic | Earlier Blueprint Position | Phase C Charter Constraint | Reconciliation |
| --- | --- | --- | --- |
| **`CommandPalette` (`Ctrl+K`)** | `06_IMPLEMENTATION_ROADMAP_AND_ACCEPTANCE_CRITERIA.md` placed it in Phase C | Strictly **excluded** from this Phase C milestone | Defer to dedicated **Phase C+ (Productivity Extensions)** after search scope & RBAC spec approval. **Remove/suppress the fake placeholder toast** instead of advertising a non-functional search trigger. |
| **`NotificationCenter` (bell)** | `06` placed it in Phase C; `04` Section 5 specifies session-only ring buffer | Strictly **excluded** from this Phase C milestone | Defer to **Phase C+ / Phase F**. Keep `ToastNotification` for transient feedback and drive `StatusBar` from live `VaultStateChanged`. |
| **`MotionController` (animations)** | `06` assigned it to **Phase F** | Do **not** implement global animation framework prematurely | Keep **Phase F** as the authoritative milestone for `MotionController` + Win32 `SPI_GETCLIENTAREAANIMATION` reduced-motion integration. Phase C specifies the motion contract only. |

---

## 1. Current Shell Architecture Audit (Verified in Source)

Actual files inspected:
- `src/gramcred/presentation/main_window.py` (**`415` lines**) — `MainWindow`, unused `PlaceholderPage`
- `src/gramcred/presentation/design_system/components/sidebar.py` (**`307` lines**) — `NavItem`, `NAV_SECTIONS`, `NAV_ITEMS`, `NAV_DISPLAY_TITLES`, `SidebarButton`, `Sidebar`
- `src/gramcred/presentation/design_system/components/top_bar.py` (**`149` lines**) — `TopBar`
- `src/gramcred/presentation/design_system/components/status_bar.py` (**`98` lines**) — `StatusBar`
- `src/gramcred/presentation/design_system/components/page_header.py` (**`64` lines**) — `PageHeader`
- Phase A/B foundations already present: `tokens.py`, `theme.py` (`ThemeEngine`, `Themeable`, `GramCredStyle`), `elevation.py`, `db_executor.py`, `task_runner.py`, `event_bus.py`, `components/data_table.py`.

```mermaid
flowchart TD
    MW["MainWindow (415 lines)"] --> SB["Sidebar (236px / 64px, 5 sections, 12 NavItems)"]
    MW --> TB["TopBar (56px: Breadcrumb, Fake Ctrl+K, Offline pill, Theme, Static User Chip)"]
    MW --> ST["QStackedWidget (12 pages eagerly bound at login)"]
    MW --> SBar["StatusBar (28px: Offline dot, _db_label, Static Enc text, Version)"]
    MW --> Toast["ToastNotification (bottom-right overlay)"]
    MW --> DBX["DbExecutor (Phase B, max=1)"]
    MW --> TR["TaskRunner (Phase B, 2-4 threads)"]
    MW --> Bus["AppEventBus (Phase B, _dirty_pages)"]
    MW -.->|"Dead code"| PH["PlaceholderPage (unused)"]
```

---

## 2. Existing Problems & Verified Evidence

| ID | Severity | File / Symbol | Verified Finding |
| --- | --- | --- | --- |
| **SH-01** | **P1** | `main_window.py:258` vs `sidebar.py:53-66` | **`Ctrl+1..9` shortcut order mismatches visual `NAV_ITEMS` order:** visual `4=Documents, 5=Forecasting, 6=Risk, 7=Analytics, 8=Reports, 9=AI Assistant` vs actual shortcuts `4=Forecasting, 5=Risk, 6=Analytics, 7=Reports, 8=Documents, 9=Administration`. Tooltips also omit shortcut hints. |
| **SH-02** | **P1** | `top_bar.py:68-75`, `main_window.py:282` | **Fake `Ctrl+K` search trigger:** advertises `"Search… Ctrl+K"` yet only emits a placeholder toast and **overwrites `StatusBar._db_label`** (`set_message(...)`), clobbering live database health! |
| **SH-03** | **P1** | `status_bar.py:61` | **Static vault indicator:** `_enc_label` hardcodes `"Encrypted vault active"` regardless of vault initialization or `VaultStateChanged(ok=False)` persistence failure. |
| **SH-04** | **P1** | `main_window.py:324-336` | **Eager 12-page login binding:** `bind_services()` executes synchronous DB queries for all 12 pages at login even though only `Dashboard` is visible. |
| **SH-05** | **P1** | `main_window.py:390-415` | **Eager 12-page theme repaint:** `_on_theme_changed()` immediately calls `.apply_theme(palette)` on all 12 pages (including 11 hidden pages with `QChart` redraws). |
| **SH-06** | **P1** | `sidebar.py:80-112`, `top_bar.py:68-92` | **Accessibility gaps:** `SidebarButton` (especially when collapsed and `text()` is `""`), `_collapse_btn`, `_search_btn`, and `_theme_btn` lack explicit `setAccessibleName()` labels. |
| **SH-07** | **P2** | `sidebar.py:265` | **`_collapse_btn` re-parenting:** `set_collapsed()` removes/re-inserts `_collapse_btn` between `_brand_row` and `_brand_box`, creating unnecessary layout thrash and focus disruption. |
| **SH-08** | **P2** | `sidebar.py:241` vs `status_bar.py:61,68` | **Duplicated footer metadata:** Sidebar footer repeats `"AES-256 Encrypted · v0.1.0"` right next to `StatusBar` showing the same encryption & version labels. |
| **SH-09** | **P2** | `top_bar.py:93-118` | **Static user chip:** No interactive account menu (`Account summary`, `Settings`, `About GramCred`, `Exit / Lock`), no optional active-context indicator. |
| **SH-10** | **P2** | `main_window.py:56-75, 175` | **Dead code & hardcoded hex:** `PlaceholderPage` is unused; window-icon SVG fallback hardcodes `"#0B6E8C"` instead of `self._theme.palette.primary.hex()`. |
| **SH-11** | **P2** | `main_window.py:302-322` | **Close-error lifecycle flaw (Phase B risk #1):** If `_vault_flush_callback()` raises and user selects `"Yes (keep open)"`, `TaskRunner` and `DbExecutor` are already permanently `CLOSED`. |
| **SH-12** | **P2** | All 12 pages | **Manual content margins:** Each page sets its own outer margins independently instead of using a single `PageContainer` helper (consistent `24×20×24` rhythm). |

**Existing test couplings to preserve or update atomically:**
- `tests/integration/test_ui_knowledge_ai.py:77-89` (`window._sidebar._buttons["knowledge"|"ai"]`, `window._top_bar._context_label.text()`)
- `tests/integration/test_ui_shell.py:72` (`window._top_bar._context_label.text()`)
- `tests/integration/test_ui_shell.py:77-88` (`test_search_placeholder_updates_status_bar` asserts `"search" in window._status_bar._db_label.text().lower()` — **must be updated intentionally when SH-02 is fixed!**)
- `tests/unit/test_design_system.py:80-99` (`Sidebar` collapse widths `236` / `64`, `TopBar._context_label`, `_avatar`, `_sync_badge`).

---

## 3. Proposed Phase C Shell Design (Calm Precision × Native Windows Craft)

```text
┌──────────────┬──────────────────────────────────────────────────────────────────────┐
│ GramCred  [◧]│ GramCred › Financials   [Scope: All Enterprises]  [● Vault] [☾] [PS▾]│  56px TopBar
│ Financial .. ├──────────────────────────────────────────────────────────────────────┤
│ OVERVIEW     │                                                                      │
│ ▌Dashboard   │  PageHeader (Title · Optional Subtitle · Right-aligned Actions)      │
│ PORTFOLIO    │  ──────────────────────────────────────────────────────────────────  │
│  Enterprises │  PageContainer (consistent 24px/20px margins, clean scroll rhythm)   │
│  Financials  │  • Lazy first-visit hydration (Dashboard eager, 11 deferred)         │
│  Documents   │  • Lazy theme repaint (visible page immediate, hidden deferred)      │
│ INTELLIGENCE │  • Phase B AppEventBus dirty-page refresh on navigate                │
│  Forecasting │                                                                      │
│  Risk        │                                                                      │
│  Analytics   │                                                                      │
│  Reports     │                                                                      │
│  AI Assistant│                                                                      │
│ RESOURCES    │                                                                      │
│  Knowledge   │                                                                      │
│ SYSTEM       │                                                                      │
│  Admin       │                                                                      │
│  Settings    │                                                                      │
├──────────────┼──────────────────────────────────────────────────────────────────────┤
│ 🛡 v0.1.0    │ ● Offline  |  ✓ Database ready  ·  [transient msg] | 🛡 AES-256  | v  │  28px StatusBar
└──────────────┴──────────────────────────────────────────────────────────────────────┘
  236px / 64px
```

---

## 4. Sidebar Design Specification (`sidebar.py`)

- **Retain anchored dark slate-navy sidebar** in both themes (`236px` expanded / `64px` collapsed), 5 semantic sections (`OVERVIEW`, `PORTFOLIO`, `INTELLIGENCE`, `RESOURCES`, `SYSTEM`), and all 12 real destinations.
- **Shortcut alignment (fixes SH-01):** Align `Ctrl+1..9` strictly to the **first 9 visual items** (or derive `shortcut_key` directly from `NAV_ITEMS` so drift is impossible!):
  - `Ctrl+1` Dashboard · `Ctrl+2` Enterprises · `Ctrl+3` Financials · `Ctrl+4` Documents · `Ctrl+5` Forecasting · `Ctrl+6` Risk · `Ctrl+7` Analytics · `Ctrl+8` Reports · `Ctrl+9` AI Assistant *(with Knowledge/Admin/Settings reachable via sidebar, Tab, or future CommandPalette)*.
- **Tooltip & accessible names:** Always set `setAccessibleName(item.label)` (critical in collapsed mode where `text() == ""`) and tooltips showing `"{label} ({shortcut})"` when assigned.
- **Eliminate `_collapse_btn` re-parenting (SH-07):** Use a stable dedicated collapse row/slot inside the brand header so focus never jumps and layout never thrashes on `Ctrl+B`.
- **Clean active state:** Crisp `3px` left accent bar (`sidebar_accent`, verified `7.19:1` / `7.77:1`), bold `sidebar_active_text` over blended `sidebar_active_bg` (`14.63:1` / `14.19:1`), and clear `2px` keyboard focus ring (`border_focus`).
- **Footer deduplication (SH-08):** Compact `shield_check` + `"v{__version__}"` (with tooltip explaining AES-256-GCM encryption at rest), leaving detailed live vault/DB status to `StatusBar`.
- **Arrow-key navigation:** Support `Up` / `Down` arrows moving focus cleanly across visible `SidebarButton`s.

---

## 5. Top Navigation & Status Bar Specification (`top_bar.py`, `status_bar.py`)

### TopBar (`56px`, `top_bar.py`)
- **Left:** Breadcrumb (`GramCred › <Page Title>`) + subtle optional read-only **Workspace Context chip** (`"All Enterprises"` or active enterprise code when set by a page — *does NOT introduce a competing second enterprise filter dropdown that fights page-level filters!*).
- **Search entry point (resolves SH-02 honestly):** **No fake global search / placeholder toast.** Hide the placeholder `"Search… Ctrl+K"` button by default (keeping `search_requested` signal + optional `set_search_enabled(False)` hook ready for future `CommandPalette` so existing APIs don't break!).
- **Right cluster:**
  1. Compact **Sync / Mode pill** (`Offline` — neutral badge; driven honestly by real sync state).
  2. **Theme Toggle button** (`34×34`, explicit `setAccessibleName("Toggle color theme")`, tooltip `"Switch to Light/Dark theme (Ctrl+Shift+T)"`).
  3. **Interactive User Account Menu button** (replaces static chip using native `QMenu` with `ElevationLevel.POPOVER`!):
     - Header label (disabled): Display name · Role
     - `Settings` → navigates to `settings`
     - `About GramCred` → concise version/encryption info dialog (zero secrets!)
     - `Exit GramCred` → triggers `MainWindow.close()` cleanly (safe drain + vault flush!)

### StatusBar (`28px`, `status_bar.py`)
- **Separate health from ephemeral text (fixes SH-02 & SH-03):**
  - Left: Connection dot (`Offline mode` / `Online`) · `|` · DB health icon + **`_db_label`** *(always reflects real DB integrity/ready/error — NEVER overwritten by transient status text!)*.
  - Center-left: Optional **`_transient_label`** (auto-clears after 4s via `QTimer`) for fleeting shell hints.
  - Right: Dynamic **`_enc_label`** driven directly by `VaultStateChanged` (`"Vault active · AES-256-GCM"` when healthy, `"Vault save failed"` in danger color on `ok=False`, `"Vault unbound"` before login) · `|` · `GramCred v0.1.0`.

---

## 6. Main Content Layout Specification (`page_header.py`, new `page_container.py`)

- **New lightweight `PageContainer` (`components/page_container.py`, ~45 lines):**
  - Standardizes outer margins (`24px` horizontal, `20px` top, `20px` bottom), `16px` section spacing, consistent scroll policy (`ScrollBarAsNeeded`, horizontal off on vertical pages), and clean `Themeable` surface handling (`background` transparent over `#ContentStack`).
  - Avoids deeply nested card-inside-card borders.
  - Minimum window size stays `1024×660`; layouts collapse cleanly without clipping at `100%–200%` DPI.
- **`PageHeader` (`page_header.py`):**
  - Keep existing API (`title`, `subtitle`, `set_title`, `set_subtitle`, `add_action`).
  - Add optional `eyebrow: str = ""` (subtle uppercase section context, e.g., `PORTFOLIO`) and `setAccessibleName` / clean keyboard focus order into action buttons.
  - Do **not** rewrite the 12 business screens in Phase C — adopt `PageContainer` / `eyebrow` gradually during Phases D/E (or wrap shell stack padding cleanly without doubling margins!).

---

## 7. Navigation & Page Lifecycle Design

```mermaid
sequenceDiagram
    participant User
    participant SB as Sidebar / Shortcut
    participant Router as PageRegistry (MainWindow)
    participant Page as Target Page (QWidget)
    participant Bus as AppEventBus

    User->>SB: Click "Risk" or press Ctrl+6
    SB->>Router: navigate_to("risk")
    Router->>Router: Check if "risk" bound yet
    alt First visit (not yet bound)
        Router->>Page: bind(services, actor) [sets _bound_pages.add("risk")]
        Router->>Page: apply_theme(active_palette) [if in _dirty_themes]
    else Already bound & in _dirty_pages
        Bus-->>Router: Earlier TransactionRecorded marked "risk" dirty
        Router->>Page: refresh() [clears dirty flag once]
    end
    Router->>Router: Apply deferred theme if key in _dirty_themes
    Router->>Page: setCurrentIndex(idx) + update TopBar breadcrumb
    Router->>Page: Preserve prior scroll/filter state; set predictable focus
```

- **Zero duplicate page instances:** One lazily-hydrated instance per key in `PageRegistry`.
- **Safe navigation errors:** Wrap `bind()` / `refresh()` inside `try/except`, log structured error type (no secrets/amounts), keep user on target page with non-blocking toast / error banner rather than crashing the shell.
- **Lazy binding opt-in:** Bind `dashboard` + `settings` immediately at login; bind the other 10 pages on **first visit** (preserving `window._enterprises_page` etc. widget attributes for test compatibility!). *Note: Verify any test calling `window._financials_page` without navigating first calls `bind_services` eagerly via an optional `eager_bind: bool = False` flag or test helper!*
- **Lazy theme repaint (fixes SH-05):** Immediately repaint shell + **active visible page**; mark hidden pages in `_dirty_themes: set[str]` and apply palette automatically on next visit!
- **Safe `closeEvent()` fix (resolves SH-11):** Add `pause_and_drain()` / `resume()` (or only mark `CLOSED` after vault flush succeeds) so choosing **"Yes (keep open)"** after a `VaultPersistenceError` leaves `DbExecutor` / `TaskRunner` usable!

---

## 8. Component Architecture & File Ownership

**Is `MainWindow` too large?** At `415` lines, yes — it currently mixes window chrome, page registry, shortcut generation, theme fan-out, dirty-invalidation routing, and executor lifecycle. Keep extraction **minimal and purposeful** (only 2 small helpers, no overengineering):

| File | Responsibility | Action |
| --- | --- | --- |
| `presentation/design_system/components/sidebar.py` | Grouped nav, shortcut derivation, accessible names, stable collapse header | Modify |
| `presentation/design_system/components/top_bar.py` | Breadcrumb, scope chip, gated search hook, sync pill, theme button, native `QMenu` user menu | Modify |
| `presentation/design_system/components/status_bar.py` | Separate `_db_label` vs `_transient_label`, dynamic `_enc_label` driven by `VaultStateChanged` | Modify |
| `presentation/design_system/components/page_header.py` | Optional `eyebrow` slot + accessible naming | Modify (minor) |
| `presentation/design_system/components/page_container.py` | Shared margins/scroll helper for Phases D/E adoption | **New** (~45 lines) |
| `presentation/shell_router.py` | `PageRegistry` owning key→page map, `bound_pages`, `dirty_pages`, `dirty_themes`, safe `bind`/`refresh`, and `NAV_ITEMS`-derived shortcuts | **New** (~110 lines) |
| `presentation/main_window.py` | Thin top-level shell wiring (`~260` lines) + safe `closeEvent` drain/resume | Modify (shrink) |
| `presentation/design_system/db_executor.py`, `task_runner.py` | Optional non-destructive `drain()` (leaves `RUNNING` if user cancels close on flush error) | Modify (minor, ~15 lines) |

---

## 9. Motion & Interaction Specification (Contract Only — Implemented in Phase F)

**Do NOT implement `MotionController` in Phase C.** Target contract preserved for **Phase F**:
- Page switch cross-fade: `140 ms`, `OutCubic` (attach/detach `QGraphicsOpacityEffect` transiently; never keep on `QChartView`/`QTableView`).
- Sidebar collapse width: `180 ms`, `InOutCubic` (snap instantly under reduced motion).
- Native menu/popover open: `150 ms`, `OutCubic` with `ElevationLevel.POPOVER`.
- Reduced motion: Win32 `SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION = 0x1042, ...)` via `ctypes` + Settings override *(verified Qt `6.11.1` has no `QAccessibilityHints.motionPreference`)*.

Phase C uses **instant clean QSS state transitions**, crisp hover/pressed tints, and `2px` focus rings.

---

## 10. Accessibility Requirements (WCAG 2.2 AA & Windows)

- **Contrast:** Preserve Phase A verified ratios (`>= 4.5:1` normal text, `>= 3.0:1` large text & non-text UI, alpha-composited `sidebar_active_text` `14.63:1` / `14.19:1`). Verify rendered states in both themes — never claim blanket compliance from palette math alone.
- **Accessible names:** Explicit `setAccessibleName()` on all 12 `SidebarButton`s, `_collapse_btn`, `_theme_btn`, user menu button, and `TopBar` badges.
- **Keyboard-only flow:** `Tab` / `Shift+Tab`, `Up` / `Down` inside sidebar, `Ctrl+B` collapse, `Ctrl+Shift+T` theme toggle, aligned `Ctrl+1..9` matching visual order, `Enter`/`Space` activating nav/menu items, `Esc` closing menus.
- **High-DPI:** All SVG icons rendered dynamically via `PySide6.QtSvg` at target scale; test at **100%, 125%, 150%, 200%** DPI and `1024×660` / `1360×860` / `1920×1080`.

---

## 11. Performance Considerations

- **Faster login:** Binding `dashboard` (+ `settings`) eagerly and deferring the other 10 pages avoids 10 pages of synchronous startup SQLite reads.
- **~85% lighter theme toggle:** Repainting only visible page immediately (`_dirty_themes` defers 11 hidden pages' `QChart` redraws).
- **Zero GUI-thread blocking:** `AppEventBus` marks hidden pages dirty without querying; `DbExecutor`/`TaskRunner` handle async requests cleanly.
- **Signal hygiene:** `AppEventBus` auto-cleans via `owner.destroyed`; `QMenu` created once with `self` parent (zero leaks).

---

## 12. Light & Dark Theme Requirements

- Zero hardcoded hex colors anywhere in shell files (fixes `main_window.py:175` `"#0B6E8C"`).
- `TopBar` user `QMenu` uses `ElevationLevel.POPOVER` with palette-aware shadow alpha (`28` Light / `92` Dark).
- Equal visual polish for both Light and Dark themes on Sidebar, TopBar, StatusBar, menus, tooltips, and focus rings.

---

## 13. Recommended Implementation Subphases (`C1`–`C5`, Consolidated from C1–C6)

*(Combining container/header cohesion and folding keyboard accessibility directly into C2/C3 avoids editing `Sidebar`/`TopBar` twice and keeps each subphase independently testable.)*

| Subphase | Objective | Key Deliverables | Independent Verification |
| --- | --- | --- | --- |
| **C1** | Shell Architecture, `PageRegistry`, Lazy Theme & Safe Lifecycle | `shell_router.py`, delete `PlaceholderPage`, remove hardcoded hex, lazy first-visit bind (with `eager_bind` option if needed), `_dirty_themes`, `drain()` safety on close-cancel | Unit tests for `PageRegistry`, lazy bind, lazy theme, close-error recovery |
| **C2** | Sidebar & Keyboard Navigation | Derive `Ctrl+1..9` from `NAV_ITEMS`, tooltip hints, accessible names, arrow-key nav, stop re-parenting `_collapse_btn`, slim footer | Sidebar shortcut, arrow-key, collapse & a11y tests + Light/Dark captures |
| **C3** | Top Bar, User Menu & Real Status Bar | Gate/remove fake `Ctrl+K` trigger, native `QMenu` on user chip (`Settings`, `About`, `Exit`), optional read-only scope chip, split `StatusBar._db_label` vs `_transient_label`, dynamic `_enc_label` | TopBar menu, vault error state & updated `test_ui_shell.py` |
| **C4** | Content Container & `PageHeader` Standard | New `PageContainer` helper, optional `PageHeader.eyebrow` slot & accessible names (no screen rewrites) | Unit tests for `PageContainer` & `PageHeader` |
| **C5** | Visual QA, Scaling, Performance & Regression Gate | Light/Dark screenshots (`100%–200%` DPI, `1024×660`/`1360×860`), login startup benchmark (eager vs. lazy), full `pytest --cov=gramcred -q`, Ruff, Mypy | Report `12_PHASE_C_IMPLEMENTATION_REPORT.md` |

---

## 14. File-by-File Change Plan

- **New (2):** `src/gramcred/presentation/shell_router.py`, `src/gramcred/presentation/design_system/components/page_container.py`
- **Modified (8):** `main_window.py`, `sidebar.py`, `top_bar.py`, `status_bar.py`, `page_header.py`, `db_executor.py` *(small `drain()` helper)*, `task_runner.py` *(small `drain()` helper)*, `design_system/__init__.py`
- **Tests updated/added:** `tests/integration/test_ui_shell.py` *(update SH-02 placeholder test intentionally)*, new `tests/unit/test_shell_router.py`, expanded `tests/unit/test_design_system.py`
- **Zero changes to:** `domain/`, `application/`, `infrastructure/` (DB/crypto/vault/auth/sync), `packaging/`, or any of the 12 business pages.

---

## 15. Test Strategy & 16. Visual QA Strategy

- **Unit & Integration Tests:** `PageRegistry` lazy bind/refresh/error isolation; `NAV_ITEMS`↔`Ctrl+1..9` order match; Sidebar arrow-key & accessible names; collapsed tooltip + focus stability; TopBar `QMenu` actions & non-clobbering transient StatusBar messages; dynamic `VaultStateChanged` → `_enc_label`; lazy theme repaint deferring hidden pages; `closeEvent` flush-error keeping executors usable.
- **Visual QA Captures (Real Windows QPA):** Light & Dark full shell at `1024×660`, `1360×860`, and `1920×1080`; Sidebar expanded & collapsed; TopBar user `QMenu` open; `StatusBar` healthy vs. simulated vault-save-failed state; `100%` / `125%` / `150%` / `200%` DPI check.

---

## 17. Acceptance Criteria

1. `Ctrl+1..9` matches the exact visual order of the first 9 `NAV_ITEMS` and appears in tooltips.
2. Zero fake/placeholder buttons or toasts exist in `TopBar`, and `StatusBar._db_label` is never overwritten by transient text.
3. `StatusBar._enc_label` reflects live `VaultStateChanged` status (never static `"Encrypted vault active"`).
4. `MainWindow` binds only `dashboard`/`settings` eagerly at login (others bind cleanly on first visit) and repaints only the active visible page on theme switch (others defer cleanly via `_dirty_themes`).
5. Every icon-only shell control exposes an accurate `setAccessibleName()`; full keyboard navigation works without mouse.
6. `PlaceholderPage` removed and zero hardcoded hex colors remain in shell files.
7. `closeEvent()` flush-failure + `"Yes (keep open)"` leaves executors operational.
8. Full `pytest --cov=gramcred -q` (`>= 90%`), Ruff, and Mypy all pass cleanly.
9. Visual QA confirms zero clipping or contrast regression in Light & Dark themes across `100%–200%` DPI.

---

## 18. Risks & Rollback Strategy

| Risk | Mitigation | Rollback |
| --- | --- | --- |
| Existing integration tests access `window._financials_page` directly after `bind_services()` without navigating first | Verify every test in `tests/integration/`; provide `bind_services(..., eager_bind=True)` option **or** keep lightweight context attach so tests bind lazily on `refresh()` | Revert `feature/gramcred-phase-c-*` branch; Phase B `3630881` stays intact |
| Removing fake `Ctrl+K` button breaks `test_search_placeholder_updates_status_bar` | Update test intentionally in C3 to assert honest disabled/hidden state until real `CommandPalette` lands | Atomic single-subphase commit makes revert trivial |
| Lazy theme repaint leaves a custom dialog stale | Only defer `QStackedWidget` pages; keep `ThemeEngine.theme_changed` immediate for shell chrome & active dialogs | Toggle `_dirty_themes` bypass flag |

---

## 19. Explicitly Excluded Work (Out of Scope for Phase C)

- `CommandPalette` (`Ctrl+K`) implementation *(Phase C+ / D-prep)*
- `NotificationCenter` bell popover *(Phase C+ / F)*
- `MotionController` & animation framework *(Phase F)*
- Redesigning any of the 12 business screens
- Migrating remaining 8 `QTableWidget` screens *(Phases D/E)*
- Database schema changes, security/vault/DPAPI changes, or new dependencies
- Any web/Electron/React/Tailwind/DaisyUI frontend technology

---

## Open Questions for Owner Decision Before C1

1. **Search trigger (`SH-02`):** Confirm preference to **hide** the `"Search… Ctrl+K"` button in `TopBar` until the real `CommandPalette` is built *(recommended)* vs. keeping it visibly disabled with a tooltip.
2. **Shortcut assignment (`SH-01`):** Confirm aligning `Ctrl+1..9` strictly to visual sidebar order (`4=Documents … 9=AI Assistant`), shifting `Administration` off `Ctrl+9`.
3. **Lazy login binding (`SH-04`):** Confirm deferring binding of the 10 non-default pages to first visit (faster login; tests calling internal page methods directly updated cleanly or routed via `eager_bind=True`).
4. **User chip menu:** Confirm `"Exit GramCred"` as the session-end action (no in-app account switcher/lock screen exists yet — avoid adding a fake `"Lock"` item!).
