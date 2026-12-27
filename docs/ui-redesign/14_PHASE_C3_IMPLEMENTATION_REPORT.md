# 14 — Phase C3 Implementation Report: Premium TopBar & StatusBar

**Status:** **IMPLEMENTED & VERIFIED** (uncommitted on `feature/gramcred-phase-b-technical-ux`; awaiting owner review before C4).  
**Base Commit:** `3630881b936094912fc3b9dcb8fdf663639fd417` (`3630881`) — Phase C1 & C2 uncommitted changes preserved intact.  
**`master` Status:** Untouched (`e72d4e7`). No commits, pushes, merges, or branch switches were performed.

---

## 1. Files Changed (Phase C3 Only)

| File | Action | Purpose |
| --- | --- | --- |
| `src/gramcred/presentation/design_system/components/top_bar.py` | Rewritten | Removed fake visible `Search… Ctrl+K` button while preserving `search_requested` hook; replaced static user chip with `_UserMenuButton` (layout-driven `sizeHint`) opening a native Qt `QMenu` (`Settings`, `About GramCred`, `Exit GramCred`, disabled identity header); explicit a11y names/descriptions and `StrongFocus` |
| `src/gramcred/presentation/design_system/components/status_bar.py` | Rewritten | Split into 4 independent areas: connection status, persistent DB health (`_db_label`), auto-clearing elided transient message area (`_transient_label` with `·` prefix & single-shot `QTimer`), and event-driven encrypted vault indicator (`_enc_label`) subscribing to `VaultStateChanged` with owner-scoped auto-cleanup + `unbind_event_bus()`; honest unknown (`None`) and error (`False`) states |
| `src/gramcred/presentation/design_system/icons.py` | Modified | Added `chevron_down` and `log_out` SVG icon paths |
| `src/gramcred/presentation/design_system/theme.py` | Modified (TopBar/StatusBar/QMenu blocks) | Replaced `TopBarSearchBtn` rules with `TopBarUserBtn` hover/pressed/focus, `TopBarIconBtn:pressed/:focus`, `StatusBarDot`/`StatusBarSep`/`StatusBarTransient`/`StatusBarLabel[tone="danger"]`, and `QMenu::item:disabled` + `QMenu::separator` |
| `src/gramcred/presentation/main_window.py` | Modified | Bound `StatusBar` to `AppEventBus`, wired `settings_requested`/`about_requested`/`exit_requested` (routing Exit through `self.close()` safe shutdown), removed placeholder `Ctrl+K` `QAction` and toast/status clobber in `_on_search_requested()`, decoupled `notify_vault_save_status()` from `set_database_status()` |
| `src/gramcred/app.py` | Modified (+1 line) | Calls `window.notify_vault_save_status(True, "AES-256-GCM vault opened")` immediately after `vault.open()` and `vault.set_status_callback(...)` succeed (without altering DB integrity status) |
| `tests/integration/test_ui_shell.py` | Modified | Updated obsolete `SH-02` test to assert `search_requested` never overwrites `StatusBar._db_label` |
| `tests/unit/test_topbar_statusbar_c3.py` | **New** (10 tests) | Full coverage of all 12 C3 test items (search removal/hook, menu actions, safe Exit, no `Lock`, vault events, DB/vault independence, unknown/error states, transient elision/repeat, theme switching, a11y/focus, no `QGraphicsDropShadowEffect` on `QMenu`, unbind & `deleteLater` auto-cleanup) |
| `docs/ui-redesign/11_PHASE_C_DISCOVERY_AND_IMPLEMENTATION_PLAN.md` | Updated | Marked C1, C2 & C3 implemented & verified; C4–C5 pending |
| `docs/ui-redesign/14_PHASE_C3_IMPLEMENTATION_REPORT.md` | **New** | This report |

**Strictly untouched:** `CommandPalette`, `NotificationCenter`, `PageContainer`, `PageHeader`, global `MotionController`, all 12 business pages, `domain/`, `application/`, `infrastructure/` (including `encrypted_vault.py`), and DB schemas.

---

## 2. Actual State Sources Used & Limitations

| Indicator | Authoritative Source | Represented States | Honest Limitation Documented |
| --- | --- | --- | --- |
| **Database Health (`_db_label`)** | `check_integrity(db_conn)` in `app.py` → `MainWindow.set_database_status(ok, message)` | `None` → `"Database status unavailable"` · `True` → `"Database ready"` · `False` → message / `"Database error"` | Only updated on integrity check or explicit caller; never clobbered by vault or transient messages |
| **Encrypted Vault (`_enc_label`)** | `EncryptedDatabaseVault.set_status_callback` → `MainWindow.notify_vault_save_status` → `AppEventBus` (`VaultStateChanged(ok, message)`) | `None` → `"Vault status unavailable"` · `True` → `"Encrypted vault active"` (tooltip carries latest event message) · `False` → truncated error (`44` chars, danger tone, full message in tooltip) | `VaultStateChanged` only carries `(ok: bool, message: str)`. No separate `locked`/`unlocked`/`closing` state exists in `EncryptedDatabaseVault` today; no new states were invented. Note also `vault.save()` emits `cb(True, "Database ready")` — `StatusBar` preserves `"Encrypted vault active"` as the label while showing the checkpoint message in tooltip |
| **Connection / Sync (`_conn_label`, `_sync_badge`)** | `TopBar.set_sync_status` / `StatusBar.set_connection_status` | Offline (default, honest local-first mode) / Online | No live cloud sync service is active |
| **Enterprise Scope Chip** | Evaluated across all 12 pages | **Not added (deferred)** | No shared global active-enterprise state exists in `MainWindow` (each page maintains its own selector). A static `"All Enterprises"` chip would misrepresent page-level selection |

---

## 3. User Menu Behaviour (`SH-09`)

Replaced the static `QFrame#TopBarUserChip` with an interactive layout-driven `_UserMenuButton` opening a native Qt `QMenu`:
1. **Identity header (disabled):** `<Display Name> · <Role>` (or `"Local Workspace · Not signed in"` when unbound).
2. **`&Settings`:** Emits `settings_requested` → `MainWindow._navigate_to("settings")`.
3. **`&About GramCred`:** Emits `about_requested` → concise `QMessageBox.about()` with app name, version, offline-first note, and local AES-256-GCM note (zero secrets, keys, or filesystem paths).
4. **`E&xit GramCred`:** Emits `exit_requested` → `MainWindow.close()`, routing through the existing safe `closeEvent()` executor drain + vault flush + flush-error recovery prompt.

No fake `Lock` action or unimplemented profile settings were added.

---

## 4. Accessibility Results

- `TopBar`: `StrongFocus` on `_theme_btn` and `_user_btn`; dynamic accessible names (`"Switch to dark/light theme"`, `"Account menu: <Display Name>"`, `"Account menu"`, `"Sync status: <status>"`, `"Current page"`); keyboard mnemonics inside `QMenu` (`&Settings`, `&About GramCred`, `E&xit GramCred`).
- `StatusBar`: Accessible names on `StatusBar`, `_conn_label`, `_db_label`, `_transient_label`, `_enc_label`, and `_version_label`, with full tooltip and `accessibleDescription` on truncated vault errors and elided transient messages.

---

## 5. Visual QA Findings (Real Windows QPA, 150% HiDPI / `dpr=1.5`)

Captured and visually inspected directly under `phase_c3_qa/`:
*(Note: `vault_active` and `vault_error` captures publish real `VaultStateChanged` events on a temporary `MainWindow` test fixture — no real encrypted database was mutated.)*

- `shell_light_full.png` & `shell_dark_full.png` (`1680×1110`): Fake `Search… Ctrl+K` removed cleanly; TopBar balanced in both themes; interactive user menu button fits cleanly at `150%` DPI.
- `statusbar_light_unknown.png` (`1680×69`): Honest neutral initial state (`ⓘ Database status unavailable` · `🔒 Vault status unavailable`).
- `statusbar_light_vault_active_transient.png` (`1680×69`): All areas legible simultaneously (`✓ Database ready` · `·  Report exported cleanly — check Documents folder for saved copy` · `🛡 Encrypted vault active` · `GramCred v0.1.0`).
- `statusbar_dark_vault_error_db_ok.png` (`1680×69`): Independent failure display (`✓ Database ready` stays green while `⚠ Vault save failed - check disk space or per…` renders in danger red).
- `user_menu_light.png` & `user_menu_dark.png` (`810×390`): Crisp opaque rounded native `QMenu` with native Windows 11 DWM drop shadow, SVG icons, disabled identity header, hairline separators, aligned flush under the account chip.

**Critical Windows bug caught & fixed during visual QA:**
Initial captures of `user_menu_light.png` / `user_menu_dark.png` revealed the popup `QMenu` rendered **ghosted/transparent behind sibling widgets** due to attaching `QGraphicsDropShadowEffect` (`apply_elevation(..., ElevationLevel.POPOVER)`) directly to a native top-level `Qt.Popup` `QMenu` HWND on Windows Qt 6. Removing `apply_elevation()` from `self._user_menu` restored native Windows 11 DWM shadows and opaque crisp rendering in both themes. Added regression assertion `assert top.user_menu.graphicsEffect() is None` in `test_topbar_statusbar_c3.py`.

**Minor polish applied:** Added a subtle `·  ` prefix and `12px` horizontal padding on `StatusBarTransient` so transient hints read cleanly apart from `Database ready`.

---

## 6. Verification Results

Executed on final untouched working tree:

| Gate | Command | Result |
| --- | --- | --- |
| Full test suite + coverage | `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest --cov=gramcred -q` | **`199 passed in 67.08s`**, **`90%` total coverage** (`11,769` stmts, `1,200` missed) |
| Module coverage | `top_bar.py` / `status_bar.py` / `sidebar.py` / `event_bus.py` / `main_window.py` / `icons.py` | **`98%`** / **`96%`** / **`97%`** / **`93%`** / **`92%`** / **`100%`** |
| Lint | `.venv\Scripts\ruff.exe check src tests` | **`All checks passed!`** |
| Type check | `.venv\Scripts\mypy.exe src tests` | **`Success: no issues found in 151 source files`** |

---

## 7. Remaining Risks & Notes

1. **Richer vault lifecycle states:** If future milestones need distinct `locked` / `saving` / `closing` indicators, extend `VaultStateChanged` and `EncryptedDatabaseVault` intentionally in a backend-focused change.
2. **Global enterprise scope chip:** Deferred unless a single shared workspace enterprise context is introduced across pages.
3. **Full DPI matrix (`100%–200%`):** C3 visually verified at native Windows `150%` DPI (`dpr=1.5`); full multi-scale sweep remains scheduled for **Phase C5**.
4. **Git working tree:** Contains approved uncommitted C1 + C2 + C3 edits on `feature/gramcred-phase-b-technical-ux`. No commits or pushes performed; `master` remains untouched at `e72d4e7`.
