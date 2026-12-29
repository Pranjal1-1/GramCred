# 07 — Visual QA & Release Verification Checklist

**Purpose:** Actionable QA protocol for every redesigned screen and release candidate.  
**Rule:** Never mark an item verified unless actually tested on the target display/environment.

---

## 1. Automated UI Test Suite Audit (Baseline `e72d4e7`)

### Actual UI-Related Test Files Found
- `tests/unit/test_design_system.py` (formatters, SVG icons, sidebar collapse, top bar, widgets, charts)
- `tests/integration/test_ui_shell.py` (`ThemeEngine`, `MainWindow`, search placeholder, `app.main()` bootstrap)
- `tests/integration/test_ui_enterprises.py`
- `tests/integration/test_ui_knowledge_ai.py`
- `tests/integration/test_ui_record_transaction.py`
- `tests/integration/test_ui_stage13b.py`
- `tests/integration/test_ui_stage_d.py`
- `tests/integration/test_ui_stage_e.py`
- `tests/integration/test_stage13c_flows.py`
- `tests/integration/test_stage_f_qa.py` *(note: actual filename has no `test_ui_` prefix)*
- `tests/integration/test_stage_g_durability.py` *(note: actual filename has no `test_ui_` prefix)*

### Current Coverage Gaps to Close in Future Redesign
1. **WCAG contrast assertions:** Zero automated checks verifying `>= 4.5:1` ratio for Light & Dark token pairs.
2. **Dark Mode dialogs:** `LoginDialog`, `RecoveryKeyDialog`, and `_CsvImportDialog` not visually asserted in Dark Mode.
3. **Keyboard navigation & Tab order:** No automated tests walking `Tab`/`Shift+Tab`/`Esc`/`Enter` across primary forms.
4. **Pagination & large datasets:** No UI test verifying `> 500` ledger rows paginate accurately (`COUNT(*)`, page 2, exact SQL summary across all matching filtered rows).
5. **Async safety & cancellation:** Not yet tested — requires `DbExecutor` serialization, standalone-read lock stress test, cancel flag cooperation, and ordered `closeEvent()` drain before `vault.close()`.
6. **Qt API & visual regression checks:** Add automated checks for `QFont.Tag.fromString("tnum")` (never raw `str`), Win32 `SPI_GETCLIENTAREAANIMATION`, and pixel-diff baselines for Light/Dark screenshots.

---

## 2. Screen-by-Screen Visual Checklist

Check every item in **both Light and Dark modes** at `1360×860` and `1024×660`:

- [ ] **Dashboard:** All 6 KPIs aligned; compact currency Y-axes; bar/line/donut legends clear; hover tooltips legible; recent transactions formatted; empty state CTA works.
- [ ] **Enterprises:** Status badges crisp; long 80-char names don't break table or inspector; `View / Edit` modal matches active theme; quick jump links work.
- [ ] **Financials:** Tabular numeric alignment; positive/negative signs + colors clear; pagination bar visible on >250 rows; `Record Transaction` uses `QDateEdit`; inline `Reverse Entry` confirms safely; `_CsvImportDialog` colors readable in Dark Mode.
- [ ] **Forecasting:** Smart default enterprise or clear empty state; shaded uncertainty band visible in Light & Dark; hover readout exact; provenance & advisory banner clear.
- [ ] **Risk:** Risk badges show **icon + text + color** (legible in grayscale); evidence text wraps cleanly without row clipping; zero raw `minor` substrings.
- [ ] **Analytics:** Humanized category labels; proportion bars clean; inline empty message when zero loans; YoY honestly omitted when <24 months.
- [ ] **Reports:** Snapshot titles readable (no awkward `"Portfoli..."` cut-off); SHA-256 copy button works; export toast offers `Open Folder`; currency tag matches data.
- [ ] **Documents:** `4×16` SHA-256 never clips; `Encrypted at Rest` badge accurate; attach/export runs without freezing UI; archive confirms cleanly.
- [ ] **AI Assistant:** Full single-turn explanation fits comfortably without awkward clipping; rounded `ChatMessage` cards; copy button + deep links work; unavailable LLM & consent gate unmistakably clear.
- [ ] **Knowledge:** Categories & articles readable at `1024px`; inline `<code>` crisp; Related Guides unclipped (`&` escaped); offline badge accurate.
- [ ] **Administration:** Privileged actions visually distinguished; `Verify Backup` / `Restore Backup` work asynchronously with confirmations; zero password hashes, keys, or secrets shown.
- [ ] **Settings:** Section nav jumps cleanly; `preferences.json` written once; Recovery Key vs Password vs Root Key banner unclipped; rotation confirms defaulting to `No`.
- [ ] **Auth Dialogs:** `LoginDialog` and `RecoveryKeyDialog` render crisp icons in **Dark Mode** when persisted theme is `dark`; `Enter` submits login; password toggle icon visible.

---

## 3. Windows Scaling & Display Matrix

| Setting | Min Window (`1024×660`) | Standard (`1360×860`) | Maximized / Wide (`1920×1080+`) |
| --- | :---: | :---: | :---: |
| **100% DPI** (`1.0x`) | [ ] | [ ] | [ ] |
| **125% DPI** (`1.25x`) | [ ] | [ ] | [ ] |
| **150% DPI** (`1.5x`) | [ ] | [ ] | [ ] |
| **200% DPI** (`2.0x`) | [ ] | [ ] | [ ] |

- [ ] No clipped text, overlapping labels, or blurry bitmap icons at any scale.
- [ ] Sidebar expanded (`236px`) and collapsed (`64px`) align centered icons cleanly.
- [ ] Dragging window between two monitors with different DPI rescales cleanly without ghosting.

---

## 4. Accessibility, Keyboard & Motion Checks

- [ ] **Normal text** (`< 24 px` regular / `< 18.67 px` bold) achieves `>= 4.5:1`; **large text** (`>= 24 px` regular / `>= 18.67 px` bold) achieves `>= 3.0:1`; **non-text UI indicators** (WCAG 1.4.11: input/checkbox borders, focus rings, chart series, risk icons) achieve `>= 3.0:1`.
- [ ] Rendered foreground/background combinations tested (including alpha-composited `sidebar_active_bg`, hover, selected rows, and subtle badges) — **do not claim universal WCAG compliance from raw palette pairs alone**.
- [ ] Checkboxes display crisp visible checkmark when checked (verified in both dev and frozen PyInstaller builds).
- [ ] `Ctrl+B`, `Ctrl+K`, `Ctrl+Shift+T`, `Ctrl+1..9`, `Esc`, `Enter`, `Tab`, `Shift+Tab` all work predictably with visible `2px` focus rings.
- [ ] Icon-only buttons expose clear accessible names and tooltips.
- [ ] Enabling Windows reduced-motion (`SPI_GETCLIENTAREAANIMATION = False`) or Settings override disables slide/fade/shimmer animations cleanly.

---

## 5. Security, Performance & Release Regression Checks

- [ ] `pytest --cov=gramcred -q` passes with `>= 88%` coverage.
- [ ] `ruff check src tests` returns zero issues.
- [ ] `mypy src tests` returns zero issues.
- [ ] Diagnostics, logs, exports, notifications, and `CommandPalette` never expose passwords, keys, raw prompts, or unredacted amounts.
- [ ] No UI operation blocks GUI thread >100ms on a 20-enterprise / 2,000-tx dataset.
- [ ] Packaged `GramCred.exe` + `GramCred-Setup-0.1.0-x64.exe` install, launch cleanly (zero `app.fatal_error`), upgrade without data loss, and uninstall while preserving `%LOCALAPPDATA%\GramCred`.
