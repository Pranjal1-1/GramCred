# 16 — Phase C5 Final QA & Acceptance Report (Application Shell & Navigation)

**Status:** **ACCEPTED WITH DOCUMENTED MINOR LIMITATIONS** — ready for owner review before committing and pushing Phase C.  
**Branch:** `feature/gramcred-phase-b-technical-ux` (HEAD `3630881`, `master` untouched at `e72d4e7`).  
**Git Actions:** None performed. All C1–C5 changes remain uncommitted in the working tree awaiting explicit approval.

---

## 1. Full DPI & Window-Size QA Matrix

**Methodology (clearly documented):**
Each scaling target (`100%`, `125%`, `150%`, `175%`, `200%`) ran in a fresh isolated subprocess using Qt's native **`windows`** platform plugin with `QT_QPA_PLATFORM=windows:dpiawareness=0`, `QT_AUTO_SCREEN_SCALE_FACTOR=0`, `QT_ENABLE_HIGHDPI_SCALING=1`, and `QT_SCALE_FACTOR=<scale>`. This rendered native Windows DirectWrite/GDI text and SVG icons at the **exact measured `devicePixelRatioF()`** without modifying Windows OS display settings *(note: simulates per-scale Windows DPI inside Qt rather than toggling physical monitor settings in Control Panel)*.

| Scale | Measured DPR | Themes Verified | Window Sizes Checked | Geometry Checks Passed | Status |
| --- | --- | --- | --- | --- | --- |
| **100%** | `1.0` | Light & Dark | `1024×660`, `1280×800`, `1440×900`, `1920×1080` + collapsed | `7 / 7` | **PASS** |
| **125%** | `1.25` | Light & Dark | `1024×660`, `1280×800`, `1440×900`, `1920×1080` | `6 / 6` | **PASS** |
| **150%** *(OS native)* | `1.5` | Light & Dark | `1024×660`, `1280×800`, `1440×900`, `1920×1080` + collapsed | `7 / 7` | **PASS** |
| **175%** | `1.75` | Light & Dark | `1024×660`, `1280×800`, `1440×900`, `1920×1080` | `6 / 6` | **PASS** |
| **200%** | `2.0` | Light & Dark | `1024×660`, `1280×800`, `1440×900`, `1920×1080` + collapsed | `7 / 7` | **PASS** |
| **Total** | **5 / 5 exact** | **Light & Dark** | **4 breakpoints × 5 scales** | **`33 / 33` (`ALL_GEOMETRY_CHECKS_OK=True`)** | **PASS** |

### Two Real Phase C Defects Caught & Fixed During C5 Visual QA
1. **`StatusBar._transient_label` mid-glyph clipping at `175%`–`200%`:** `_render_transient_text()` previously subtracted `SPACING.sm` (`8px`) instead of actual QSS padding (`padding: 0 12px`, `24px` total), clipping text at the right edge without ellipsis. **Fixed** in `status_bar.py` by measuring `self._transient_label.contentsRect().width()` (DPI-exact across all scales). Recaptured screenshots confirm clean `…` ellipsis at `175%` and `200%`.
2. **Bright Light-mode scrollbar inside dark `SidebarScroll` at `175%`–`200%`:** When the dark slate-navy sidebar overflowed vertically in Light mode, Qt rendered the global light scrollbar track. **Fixed** in `theme.py` with a scoped slim `5px` translucent dark scrollbar (`QScrollArea#SidebarScroll QScrollBar:vertical`) matching `sidebar_border`.

---

## 2. Screenshot Inventory Inspected Directly

- **C5 Matrix (`phase_c5_qa/`):** `dpi_100_light_1280x800.png`, `dpi_100_dark_1920x1080.png`, `dpi_125_dark_1280x800.png`, `dpi_150_light_1280x800.png`, `dpi_175_light_1280x800.png` *(re-inspected after fix)*, `dpi_200_dark_1024x660.png` *(re-inspected after fix)*, `dpi_200_light_collapsed_1024x660.png` *(re-inspected after fix)*. *(19 total matrix PNGs saved; `matrix_summary.json` records all 33 checks.)*
- **Prior C2–C4 QA suites preserved:** `phase_c2_qa/` (6 captures), `phase_c3_qa/` (7 captures, incl. fixed native DWM `QMenu`), `phase_c4_qa/` (5 captures, incl. eyebrow/no-eyebrow/narrow-wrap/shells).

---

## 3. Functional Shell Regression Summary

| Area | Verified Behaviors | Test Evidence |
| --- | --- | --- |
| **Navigation & Sidebar (C2)** | All 12 items in visual order; `Ctrl+1..9` derived from `NAV_ITEMS` (`Ctrl+4=Documents`, `Ctrl+9=AI Assistant`, no `Ctrl+9=Admin`); zero shortcut collisions; `Up`/`Down`/`Home`/`End`/`Return`; zero `_collapse_btn` reparenting across 5 toggle cycles; collapsed `64px` rail hairlines & tooltips; simplified `v0.1.0` footer | `test_sidebar_c2.py` (9/9) |
| **TopBar & StatusBar (C3)** | No visible fake `Search… Ctrl+K` or `Ctrl+K` shortcut; preserved `search_requested` never alters DB/vault health; native `QMenu` (`Settings`, `About GramCred`, `Exit GramCred`, no fake `Lock`, no `QGraphicsDropShadowEffect`); honest `None`/`True`/`False` DB & vault states; independent DB vs vault vs transient areas; `unbind_event_bus()` & `deleteLater()` auto-cleanup | `test_topbar_statusbar_c3.py` (10/10), `test_ui_shell.py` (7/7) |
| **Page Architecture (C1 + C4)** | `PageRegistry` single instance per key, lazy first-visit binding, lazy `_dirty_themes`, non-clobbering error isolation; opt-in `PageContainer` (`scrollable=False/True`, `max_width`, margins, insert/remove); `PageHeader` optional `eyebrow`, title wrapping, actions; all 12 existing screens render cleanly | `test_shell_router.py` (5/5), `test_page_container_c4.py` (8/8) |
| **Shutdown Recovery (C1)** | Normal shutdown drains executors & flushes vault; flush failure prompts keep-open; choosing Keep Open calls `resume()` leaving `DbExecutor` & `TaskRunner` usable; subsequent normal shutdown drains & closes cleanly | `test_shell_router.py`, `test_ui_shell.py`, `test_stage_g_durability.py` |
| **Resource / Signal Hygiene** | Single `QTimer` (`StatusBar._transient_timer`, parent-owned); exactly 2 `AppEventBus` subscriptions (`MainWindow`, `StatusBar`, both `owner`-scoped); zero duplicate `connect()` calls; zero DB queries during clean repeated navigation (`0` SQL statements traced) | Code audit + benchmark trace |

---

## 4. Accessibility Audit

- **Verified:** Persistent accessible names/descriptions on all 12 `SidebarButton`s (including collapsed `text() == ""`), `_collapse_btn`, `TopBar` (`_theme_btn`, `_user_btn`, `user_menu`, `_sync_badge`, `_context_label`), `StatusBar` labels, and `PageHeader` (`Page section`, `Page title`, `Page description`).
- **Keyboard:** Full keyboard flow (`Tab`/`Shift+Tab`, `Up`/`Down`/`Home`/`End`, `Return`/`Space`, `Ctrl+B`, `Ctrl+Shift+T`, `Ctrl+1..9`, menu mnemonics `&Settings`, `&About GramCred`, `E&xit GramCred`).
- **Contrast:** Sidebar tokens `4.66–12.08:1`; sidebar focus ring `#38B2D6` (`7.19:1` Light / `7.77:1` Dark); `PageEyebrow` `text_tertiary` on `background` `>= 4.5:1` in both themes (automated test).
- **Reduced motion:** Phase C uses instant QSS state transitions (no global `MotionController` or continuous animations); Win32 reduced-motion controller remains scheduled for Phase F per blueprint.
- **Honest limitation:** No manual screen-reader session (NVDA/Narrator) was executed, so full screen-reader compliance is **not claimed**.

---

## 5. Performance Measurements (`benchmark_phase_c5.py`)

**Methodology:** `time.perf_counter()` on Python `3.14.6`, PySide6/Qt `6.11.1` (`offscreen`), median of **5 runs** with `deleteLater()` cleanup between window iterations, against a realistic SQLite fixture (**15 enterprises, 1,500 transactions**).

| Operation | Measured Median | Comparison / Notes |
| --- | --- | --- |
| Cold `MainWindow` construction | **`576.18 ms`** | Instantiates all 12 page widgets + initial global QSS |
| `bind_services(..., eager_bind=False)` *(C1 default)* | **`9.27 ms`** | C1 baseline: `8.97 ms` (only `dashboard` + `settings` bound) |
| `bind_services(..., eager_bind=True)` | **`57.68 ms`** | C1 baseline: `57.75 ms` |
| **Lazy vs. eager bind speedup** | **`6.22×`** | C1 baseline: `6.4×` |
| Repeated nav across 12 clean bound pages | **`39.36 ms`** (`~3.3 ms/page`) | **`0` SQL statements traced** |
| Full `theme.toggle()` *(incl. `app.setStyleSheet`)* | **`880.67 ms`** | Dominated by global QSS re-parse/re-polish across all 12 live widgets *(vs C1 router-only `_dirty_themes` `5.74 ms`)* — documented candidate for future QSS optimization |
| Sidebar collapse/expand round-trip | **`2.18 ms`** | Zero reparenting |
| `PageContainer` 4-size resize (`1024×660`→`1920×1080`) | **`5.03 ms`** | Smooth across all 4 breakpoints |

---

## 6. Full Regression & Static-Analysis Results

Executed after the final C5 fixes (`status_bar.py` + `theme.py`):

| Gate | Command | Result |
| --- | --- | --- |
| **Pytest + coverage** | `$env:QT_QPA_PLATFORM="offscreen"; .venv\Scripts\python.exe -m pytest --cov=gramcred -q` | **`207 passed in 74.10s`**, **`90%` total coverage** (`11,905` stmts, `1,202` missed) |
| **Ruff** | `.venv\Scripts\ruff.exe check src tests` | **`All checks passed!`** |
| **Mypy** | `.venv\Scripts\mypy.exe src tests` | **`Success: no issues found in 153 source files`** |

Key shell module coverage: `icons.py` `100%`, `page_container.py` `99%`, `page_header.py` `98%`, `top_bar.py` `98%`, `sidebar.py` `97%`, `status_bar.py` `95%`, `event_bus.py` `93%`, `main_window.py` `92%`, `theme.py` `90%`, `shell_router.py` `87%`.

---

## 7. Remaining Known Issues & Deferred Scope

1. **Global `theme.toggle()` QSS cost (`~881 ms`):** Caused by `QApplication.setStyleSheet()` re-polishing all 12 pre-instantiated page widget trees simultaneously. Router-level `_dirty_themes` already defers hidden page `apply_theme()`/`QChart` redraws; further reduction would require lazy widget instantiation (future optimization).
2. **`VaultStateChanged` granularity:** Only carries `(ok: bool, message: str)`. No separate `locked`/`saving`/`closing` backend state exists today.
3. **Enterprise scope chip:** Deferred until a single shared workspace enterprise context exists across pages.
4. **Screen-reader QA:** Automated a11y names/descriptions/tab order are verified; live NVDA/Windows Narrator testing remains outstanding.
5. **12 business screens:** Original outer margins remain intact pending screen-by-screen adoption of `PageContainer` during **Phases D/E**.
6. **Physical monitor DPI toggle:** Tested via Qt `windows:dpiawareness=0` + `QT_SCALE_FACTOR` simulation rather than changing OS Display Settings.
7. **Deferred features (out of Phase C scope):** `CommandPalette` (`Ctrl+K`), `NotificationCenter`, global `MotionController`.

---

## 8. Final Phase C Acceptance Assessment

| Criterion | Status |
| --- | --- |
| Clean architecture (`PageRegistry`, lazy bind, lazy theme, safe `closeEvent` recovery) | **PASS** |
| Authoritative `NAV_ITEMS` shortcuts (`SH-01`), zero reparenting (`SH-07`), slim footer (`SH-08`) | **PASS** |
| Fake `Ctrl+K` removed (`SH-02`), interactive native `QMenu` (`SH-09`), event-driven vault state (`SH-03`) | **PASS** |
| Opt-in `PageContainer` & refined `PageHeader` with zero business-page regressions | **PASS** |
| `100%–200%` DPI × Light/Dark × `1024×660`–`1920×1080` visual QA (`33/33` checks, 2 real defects fixed) | **PASS** |
| Full regression (`207` tests, `90%` coverage), Ruff & Mypy clean | **PASS** |
| Scope discipline (zero business-page redesigns, zero schema/crypto/logic changes, `master` untouched) | **PASS** |

**Recommendation:** **Phase C is ACCEPTED and ready for owner sign-off to commit and push on `feature/gramcred-phase-b-technical-ux`.**
