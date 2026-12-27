# 12 — Phase C1 Implementation Report (Shell Router, Lazy Lifecycle & Drain Recovery)

**Branch:** `feature/gramcred-phase-b-technical-ux` (base `3630881`, **uncommitted**)  
**Scope:** Approved **C1 only** — zero commits, zero pushes, C2–C5 **not** started.

---

## 1. Files Changed

- **New (2):**
  - `src/gramcred/presentation/shell_router.py` — `PageSpec`, `PageRegistry`
  - `tests/unit/test_shell_router.py` — 5 focused UI/lifecycle tests
- **Modified (4 source + 5 test + 1 doc):**
  - `src/gramcred/presentation/main_window.py` — wired `PageRegistry`, removed unused `PlaceholderPage`, replaced hardcoded `"#0B6E8C"` with `self._theme.palette.primary.hex()`, wired non-destructive `drain()` / `resume()` into `closeEvent()`
  - `src/gramcred/presentation/design_system/db_executor.py` — added `ExecutorState.PAUSED`, `drain()`, `resume()`
  - `src/gramcred/presentation/design_system/task_runner.py` — added `drain()`, `resume()`
  - `tests/integration/test_stage13c_flows.py`, `test_stage_f_qa.py`, `test_ui_stage13b.py`, `test_ui_knowledge_ai.py`, `test_ui_stage_d.py` — added explicit `window._navigate_to(...)` before inspecting lazily-bound pages (verifying real first-visit binding!)
  - `docs/ui-redesign/11_PHASE_C_DISCOVERY_AND_IMPLEMENTATION_PLAN.md` — status updated to reflect C1 completion
- **Zero business pages, domain modules, application services, DB migrations, or security code modified.**

---

## 2. Architecture & Lifecycle Implemented

- **`PageRegistry` (`shell_router.py`):**
  - Rejects duplicate keys (`ValueError`).
  - Stores one preserved `QWidget` instance per key inside `QStackedWidget`.
  - **`attach_context(eager_bind=False)`:** binds `dashboard` and `settings` immediately; defers the remaining 10 pages to first `activate(key)`.
  - **`mark_dirty(keys)`:** marks bound non-active pages stale on `AppEventBus` events without prematurely refreshing hidden or unbound pages.
  - **`apply_theme(palette)`:** repaints the active visible page immediately; marks hidden pages in `_dirty_themes` so they repaint lazily on next `activate()` (or inside `_ensure_bound()` before first bind).
  - **Error isolation:** `bind()` / `refresh()` / `theme_fn()` exceptions are logged (sanitized error type only) and returned so navigation never crashes the shell (`MainWindow` surfaces a danger toast).
- **Non-destructive executor drain/recovery (`closeEvent`):**
  1. `self._task_runner.drain(timeout_ms=5000)` + `self._db_executor.drain(timeout_ms=5000)` → pauses new submissions, cancels pending work, waits for active transaction completion, transitions `DbExecutor` to `PAUSED` while keeping `conn` intact.
  2. Runs `self._vault_flush_callback()`.
  3. If flush raises and user selects **"Yes (keep open)"**: calls `resume()` on both executors and `event.ignore()` → executors remain fully usable!
  4. Otherwise: calls permanent `shutdown()` on both executors before window teardown.

---

## 3. Verification Results

- **Full test suite (`$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest --cov=gramcred -q`):** **`180 passed in 59.92s`**, **`90%` total coverage** (`11,478` statements, `1,191` missed).
  - `shell_router.py`: `87%` · `main_window.py`: `93%` · `db_executor.py`: `94%` · `task_runner.py`: `94%`.
- **Ruff (`.venv\Scripts\ruff.exe check src tests`):** **`All checks passed!`**
- **Mypy (`.venv\Scripts\mypy.exe src tests`):** **`Success: no issues found in 149 source files`**.

---

## 4. Measured Performance (`15` enterprises, `1,500` transactions)

| Operation | Measured Time |
| --- | ---: |
| `bind_services()` **lazy** (default, `2/12` pages bound) | **`8.97 ms`** |
| `bind_services()` **eager** (`12/12` pages bound) | **`57.75 ms`** (**`6.4×` faster login hydration**) |
| Lazy theme repaint (`1` visible, `11` deferred) | **`5.74 ms`** |

---

## 5. Visual Behavior & Remaining Risks

- **Visual changes:** None — C1 is pure shell architecture/lifecycle refactoring (no pixel changes to `Sidebar`, `TopBar`, `StatusBar`, or business pages).
- **Remaining risks / deferred to C2–C5:**
  - `SH-01` (`Ctrl+1..9` shortcut mismatch vs. visual `NAV_ITEMS` order) → **C2**
  - `SH-02` / `SH-03` (fake `Ctrl+K` placeholder clobbering `_db_label`, static `_enc_label`) → **C3**
  - `PageContainer` & `PageHeader.eyebrow` → **C4**
  - `CommandPalette`, `NotificationCenter`, and `MotionController` remain deferred per blueprint reconciliation.
