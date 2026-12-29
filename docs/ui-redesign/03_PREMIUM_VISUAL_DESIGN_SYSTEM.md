# 03 — Premium Visual Design System Specification

**Direction:** **Premium Financial Intelligence × Calm Precision × Native Windows Craft**  
**Status:** Blueprint (clearly distinguishes **Existing** `e72d4e7` values from **Proposed** refinements — nothing modified yet).

---

## 1. Design Philosophy & Brand Identity

GramCred must feel like a **calm, authoritative private-banking / institutional desktop workstation** — never a noisy web SaaS template and never a generic Python utility.

- **Restraint builds trust:** Crisp 1px hairlines, disciplined spacing, exact aligned numbers, and purposeful semantic accents.
- **Zero visual gimmicks:** No flashy gradients, fake glassmorphism, oversized pill cards, or gratuitous neon glows.
- **Color never speaks alone:** Every risk band, sync state, and transaction type combines **color + icon/glyph + concise text label**.
- **Native Windows respect:** Uses Windows 11-native `Segoe UI` (or `Segoe UI Variable` where available with clean fallback), `Cascadia Code` monospace for hashes/keys/IDs, and crisp `QtSvg` vector glyphs at 100%–200% DPI.

---

## 2. Color System & Verified WCAG Contrast Ratios

### Audit of Existing Tokens (`tokens.py`) — Computed Contrast Ratios

Measured programmatically against actual `LIGHT_PALETTE` and `DARK_PALETTE` values:

| Pair | Existing Light | Existing Status | Existing Dark | Existing Status |
| --- | --- | --- | --- | --- |
| `text_primary / surface` | `17.33:1` | AAA | `14.37:1` | AAA |
| `text_secondary / surface` | `6.42:1` | AA | `7.09:1` | AAA |
| **`text_tertiary / surface`** | **`3.93:1`** (`#738294`) | **FAILS AA (<4.5)** | **`4.26:1`** (`#728095`) | **FAILS AA (<4.5)** |
| **`text_tertiary / background`** | **`3.63:1`** (`#738294`) | **FAILS AA (<4.5)** | `4.64:1` | AA |
| `primary / surface` | `5.80:1` | AA | `6.91:1` | AA |
| `text_on_primary / primary` | `5.80:1` | AA | `7.77:1` | AAA |
| **`success / success_subtle`** | **`4.41:1`** (`#15803D`) | **FAILS AA by 0.09** | `7.15:1` | AAA |
| `warning / warning_subtle` | `4.56:1` | AA | `8.10:1` | AAA |
| `danger / danger_subtle` | `5.45:1` | AA | `5.64:1` | AA |
| `info / info_subtle` | `4.71:1` | AA | `5.70:1` | AA |
| `sidebar_text / sidebar_bg` | `12.04:1` | AAA | `12.08:1` | AAA |
| `sidebar_text_muted / sidebar_bg` | `5.22:1` | AA | `4.66:1` | AA |

### Proposed Semantic Token Refinements (WCAG 2.2 AA Criteria)

**Evaluation thresholds:**
- **Normal text** (`< 24 px` regular / `< 18.67 px` bold): **`>= 4.5:1`**
- **Large text** (`>= 24 px` regular / `>= 18.67 px` bold, e.g., Hero KPI values): **`>= 3.0:1`**
- **Non-text UI & graphical objects** (WCAG 1.4.11 — interactive input/checkbox borders, focus rings, chart series, meaningful status icons): **`>= 3.0:1`** *(purely decorative card hairlines `border_subtle` are exempt)*.

> **Important:** Palette-level contrast math checks are **necessary but not sufficient**. Do **not** claim universal WCAG compliance until **actual rendered foreground/background combinations** — including translucent alpha overlays (`sidebar_active_bg`), hover states, selected table rows, and subtle badge tints — are tested and verified.

| Token | Existing Light | **Proposed Light (Measured Ratio)** | Existing Dark | **Proposed Dark (Measured Ratio)** | Rationale |
| --- | --- | --- | --- | --- | --- |
| `text_tertiary` | `#738294` (`3.93:1`) | **`#59687A`** (`5.70:1` surface / `5.22:1` bg / `4.94:1` sunken) | `#728095` (`4.26:1`) | **`#8493A9`** (`5.54:1` surface / `6.06:1` bg / `4.94:1` elevated) | Fixes muted captions, KPI hints, timestamps, status bar contrast |
| `success` | `#15803D` (`4.41:1` subtle) | **`#116B34`** (`5.82:1` on `#E2F5E9`) | `#34D399` | `#34D399` (`7.15:1` unchanged) | Passes AA on subtle badges & banners |
| `border_control` *(new)* | *(reuses `#D1D9E3`, `1.42:1`)* | **`#8391A4`** (`3.21:1` on `#FFFFFF`) | *(reuses `#303A4C`, `1.51:1`)* | **`#66758E`** (`3.30:1` on `#1D2532`) | Meets WCAG 1.4.11 `>= 3.0:1` for inputs & checkboxes without making card hairlines heavy |
| `background` | `#F4F6F9` | `#F3F5F8` (unchanged feel) | `#0F131A` | `#0D1117` | Deeper neutral base for cleaner card lift |
| `surface` | `#FFFFFF` | `#FFFFFF` | `#171C26` | `#151B24` | Distinct 1-step separation above dark canvas |
| `surface_elevated` | `#FFFFFF` | `#FFFFFF` + border `#C8D2DE` | `#202634` | `#1D2532` | Clearer modal/menu/command-palette layering |
| `financial_gain` | *(reuses `success`)* | **`#116B34`** | *(reuses `success`)* | **`#34D399`** | Explicit semantic token decoupled from UI success |
| `financial_loss` | *(reuses `danger`)* | **`#B91C1C`** | *(reuses `danger`)* | **`#F87171`** | Explicit semantic token decoupled from error state |
| `border_focus` | `#0B6E8C` (`5.80:1`) | `#0B6E8C` + 2px outer ring tint | `#38B2D6` (`7.01:1`) | `#38B2D6` + 2px ring tint | Unmistakable keyboard focus state |
| `accent_ai` | *(none — reuses `primary`)* | **`#0E7490`** (`5.36:1` surface) | *(none)* | **`#22D3EE`** (`9.57:1` surface) | Subtle distinction for AI Assistant provenance chips |

*Alpha-composited sidebar check (measured):* Light `sidebar_active_text` (`#FFFFFF`) over `sidebar_active_bg` (`rgba(11,110,140,56)`) on `#111827` = **`14.63:1`**; Dark `#F1F5F9` over `rgba(56,163,204,40)` on `#0B0F17` = **`14.19:1`**; `sidebar_accent` (`#38B2D6`) = **`7.19:1`** (Light sidebar) / **`7.77:1`** (Dark sidebar).

*(All brand colors `#0B6E8C` / `#38B2D6`, anchored dark sidebar, and Light/Dark surface philosophy remain preserved.)*

---

## 3. Typography System

- **Primary UI Font:** `"Segoe UI Variable Text", "Segoe UI", system-ui` (gracefully falls back to `Segoe UI` on Windows 10).
- **Monospace / Identifier Font:** `"Cascadia Code", "Consolas", monospace` — reserved for SHA-256 hashes, key IDs, enterprise codes, and JSON diagnostics.
- **Verified Numeric Rule (Financial Values, PySide6 6.11.1 / Qt 6.11.1):** Use **`font.setFeature(QFont.Tag.fromString("tnum"), 1)`** — **NOT** `font.setFeature("tnum", 1)`, which raises `ValueError` in PySide6 6.11.1! *(Verified: Windows 11 `Segoe UI` already renders equal-width digits `51.75px` vs `51.75px` for `'111111'` vs `'888888'`, so `Tag.fromString("tnum")` acts as a defensive guarantee for fallback fonts.)*
- **Unsupported QSS Typography Properties:** Do **not** rely on CSS `font-variant-numeric`, `line-height`, or `letter-spacing` inside Qt QSS; use `QFont.setLetterSpacing()` (`verified supported in Qt 6.11.1`) or HTML rich text where exact tracking/leading is needed.

| Role | Size | Weight | Line Height | Existing vs. Proposed |
| --- | --- | --- | --- | --- |
| Display / Hero KPI | `26 px` | `700` | `1.15` | Proposed (`KpiCard` hero currently `20px`) |
| Page Title (`PageTitle`) | `22 px` | `700` | `1.20` | Existing `20–24px` (standardize to `22px`) |
| Section Heading | `15 px` | `600` | `1.30` | Existing `14px` (slight bump for clarity) |
| Card Subtitle / Body | `13 px` | `400` | `1.45` | Existing `size_base = 13px` (keep) |
| Table Cell / Controls | `12.5–13 px` | `400/500` | `1.35` | Existing `13px` (keep) |
| Label / Table Header | `11 px` | `600` | `1.20` | Existing `size_xs = 11px`, uppercase tracking `0.4px` |
| Metadata / Caption | `11 px` | `400` | `1.30` | Existing `11px` (upgraded contrast via `#59687A` / `#8493A9`) |

---

## 4. Spacing, Density & Layout Grid

Strict **4 px base grid** (`SPACING` tokens retained):
- **Page outer margins:** `24px` horizontal, `20px` top, `24px` bottom (`SPACING.xl / lg`).
- **Inter-section gap:** `16px` (`SPACING.base`).
- **Card internal padding:** `16px` (`SPACING.base`), compact toolbar cards `12px × 10px`.
- **Table row density:**
  - *Standard financial ledger:* `36px` row height (balanced scannability).
  - *Compact audit/diagnostics:* `32px` row height.
  - *Minimum cell horizontal padding:* `12px`.
- **Shell dimensions (retained):**
  - Sidebar expanded: `236px` · collapsed: `64px`.
  - Top Bar: `56px`.
  - Status Bar: `28px`.
  - Window minimum: `1024 × 660` (with responsive single-column collapse below `1160px` for 3-pane screens).

---

## 5. Surface, Border, Radius & Elevation System

**Critical Qt Fix:** Replace dead CSS `box-shadow` strings in `ELEVATION` (`tokens.py:322`) with real Qt elevation primitives:

| Level | Purpose | Light Mode | Dark Mode | Native Qt Technique |
| --- | --- | --- | --- | --- |
| **L0 — Canvas** | Main window background | `#F3F5F8` | `#0D1117` | QSS `background-color` |
| **L1 — Card** | `SectionCard`, `MetricCard`, filter strips | `#FFFFFF`, `1px solid #E0E6EE` | `#151B24`, `1px solid #242C3A` | QSS border + crisp hairline (no blurry shadow on dense grids) |
| **L2 — Interactive Popover** | `QMenu`, `QComboBox` popup, `NotificationCenter` | `#FFFFFF`, `1px solid #C8D2DE` | `#1D2532`, `1px solid #303A4C` | Subtle `QGraphicsDropShadowEffect(blurRadius=16, offset=(0,4), alpha=24)` |
| **L3 — Modal / Palette** | `CommandPalette`, `LoginDialog`, `RecoveryKeyDialog` | `#FFFFFF`, `1px solid #B8C4D4` | `#202836`, `1px solid #3B475C` | `QGraphicsDropShadowEffect(blurRadius=28, offset=(0,8), alpha=40)` |

**Corner Radius Scale (retained, refined):**
- `4px`: Checkbox indicators, inline `<code>` tags, micro badges.
- `6px`: Buttons, inputs, dropdowns, sidebar nav pills, status badges.
- `8px`: Tables, inner panels, banners.
- `10px`: Top-level cards (`SectionCard`, `MetricCard`).
- `12px`: Modals, `CommandPalette`, `ToastNotification`.

**Fix Checkbox Indicator (`theme.py:710`):** Paint a crisp 12×12 white checkmark via a PyInstaller-safe absolute/resource SVG path (`image: url(...)`) or a lightweight `QProxyStyle` override inside `QCheckBox::indicator:checked` (never rely on relative filesystem URLs that break inside frozen PyInstaller bundles).

**Native Elevation Note:** `QGraphicsDropShadowEffect` on frameless Windows dialogs (`CommandPalette`, popovers) requires `Qt.WA_TranslucentBackground` plus outer layout margins equal to the blur radius so shadows are not clipped at the window edge. Never use CSS `box-shadow` or CSS `transition` in Qt QSS (ignored by Qt).

---

## 6. Icon System

- Keep single unified monochrome SVG vector library (`icons.py`, Lucide-inspired `24×24` viewBox, `stroke-width: 1.8`, rounded caps/joins).
- Standard sizes: `14px` (inline badges/status bar), `16px` (buttons/inputs), `18px` (sidebar nav), `22px` (empty states/dialog headers).
- Add missing semantic icons: `sort`, `filter`, `calendar`, `folder_open`, `command`, `bell_dot`, `loader`, `shield_alert`, `arrow_up_right`, `check_circle`, `x_octagon`.
- Never mix OS emoji or third-party filled icon packs with GramCred's stroke icons.

---

## 7. Financial Data Presentation & Risk Semantics

1. **Exact Decimal & Signed Polarity:** Always format from integer minor units via `format_currency()` (`INR 1,44,100.00` or `INR 144,100.00` — pick one consistent grouping standard across V1.1, keeping exact decimals). Negatives use explicit `-` prefix + `financial_loss` color.
2. **Chart Axes:** Replace raw `%.0f` Y-axis ticks in `charts.py` with `format_compact_currency()` (`INR 40k`, `INR 1L`). Add crisp hover tooltip showing exact date + full formatted amount.
3. **Color-Independent Risk Badges:**
   - **LOW:** Check-circle icon + `"Low Risk"` + green tint (`risk_low`).
   - **MEDIUM:** Alert-triangle icon + `"Medium Risk"` + amber tint (`risk_medium`).
   - **HIGH:** Shield-alert / octagon icon + `"High Risk"` + red tint (`risk_high`).
4. **Freshness & Provenance:** Every KPI/forecast/report card displays a subtle timestamp or `"As of <date>"` / `"SHA-256: <8 chars>"` chip so institutional users always know what data they are reading.
5. **Advisory vs. Fact Distinction:** Observed ledger facts sit on neutral cards; deterministic calculated scores sit with engine/version metadata; AI & risk recommendations always carry an `"Advisory Only"` badge.
