# GramCred — Windows Release Build, Installer Validation & Post-Build Readiness Report

**Date:** 2026-12-29  
**Task Type:** Release build & post-build readiness verification (no source, schema, encryption, authentication, or `AppId` changes)  
**Repository:** `C:\GramCred` (`https://github.com/Pranjal1-1/GramCred`)  
**Branch:** `feature/gramcred-phase-b-technical-ux`  
**HEAD (local & remote):** `64e8d5ab0080f86e043dfb9a95fda84b90eb5b95` (`64e8d5a`)  
**Pull Request:** `https://github.com/Pranjal1-1/GramCred/pull/1` (not merged)  
**`master` (untouched):** `e72d4e745fc2b5e8a722605bd70de4bdfb9ee783`  
**Validated Version:** `0.1.0`  
**Preserved Installer `AppId`:** `{{9F7C8A4B-3D2E-4C1A-9B6F-7E8D2A1C5B0E}}` (unchanged)

---

## Executive Summary & Final Release Recommendation

### Final Release Classification: **Internal/Beta Ready** *(NOT Release Candidate Ready / NOT Public GA Ready)*

| Gate | Status | Summary |
|---|---|---|
| Clean PyInstaller & Inno Setup Builds | **PASS** | `GramCred.exe` (`6.39 MB`, `0.1.0`) and `GramCred-Setup-0.1.0-x64.exe` (`43.29 MB`, `0.1.0`) built cleanly into isolated directory |
| Frozen App Interactive Test (Task 1) | **PASS** *(with documented minor caveats)* | Complete onboarding -> owner bootstrap -> enterprise -> 3 transactions -> reversal -> dashboard -> forecast -> risk -> report snapshot -> clean exit -> restart -> sign-in -> persistence verified inside frozen `GramCred.exe` (`gramcred.db.enc` present, `0` plaintext `.db`) |
| Encrypted DB Upgrade `0.1.0-dev` -> `0.1.0` (Task 2) | **PASS** *(partial on pre-upgrade reversal & account/report scope)* | Real legacy `0.1.0-dev` encrypted DB (`438,457` bytes, SHA-256 `43201d35…4db2`) survived in-place upgrade byte-for-byte intact; original credentials unlocked it; enterprise + 3 entries + `preferences.json` Light theme persisted; `0` plaintext `.db`; `0` errors/warnings |
| Clean Windows Environment (Task 3) | **NOT PERFORMED** | Windows Sandbox, VirtualBox, VMware, and QEMU are unavailable on this host; Hyper-V/Sandbox feature query requires elevation |
| Authenticode Code Signing (Task 4) | **BLOCKED** | `signtool.exe` present (Windows SDK `10.0.26100.0`); `0` code-signing certificates in `CurrentUser\My` and `LocalMachine\My`; all binaries `NotSigned` |
| Inno Setup `6.7.3` Licensing (Task 5) | **BLOCKED (commercial)** | **PASS** for internal dev/testing & non-commercial distribution; **BLOCKED** pending commercial license purchase or legal sign-off because `ISCC.exe` prints `Non-commercial use only` and `whatsnew.htm` requests commercial licenses |
| Automated Regression Suite | **PASS** | `248 passed in 134.24s`, `92%` coverage; Ruff clean; Mypy clean (`161` source files) |

### Why Not Public GA Ready Yet?
1. **Unsigned binaries (`BLOCKED`):** Both `GramCred.exe` and `GramCred-Setup-0.1.0-x64.exe` are `NotSigned` (SmartScreen warnings).
2. **Clean-machine test unexecuted (`NOT PERFORMED`):** No clean Windows 11 VM / Windows Sandbox test without Python or dev tooling installed.
3. **Commercial licensing sign-off (`BLOCKED`):** Inno Setup `6.7.3` explicitly requests paid commercial licenses for commercial entities despite permissive `license.txt` terms.
4. **Minor frozen-UI findings to triage before GA:**
   - `Settings -> Backup & Recovery` path label wraps after `C:` and clips horizontally on the right edge when `%LOCALAPPDATA%` contains a long unbroken path (visible in both Dark and Light modes).
   - No standalone in-app "Logout / Sign Out" button exists inside the TopBar user menu (approved Phase C3 actions are `Settings`, `About GramCred`, `Exit GramCred`; session ends on exit and requires sign-in on relaunch).
   - `Task 1` UIA combo-box helper did not flip Qt6 `QComboBox` popup values for `Expense` or `SettingsThemeCombo`; Light theme rendering and persistence were verified in Task 2 via `preferences.json`, and manual mouse clicks for `Expense`, `Export CSV`, and `Export JSON` remain worth including in the clean-VM walkthrough.
   - *(Resolved 2026-12-29 — see Section 10 below)* `Settings -> Backup & Recovery` long path wrapping/clipping defect has been **FIXED** and verified across `100%`–`200%` DPI, Light/Dark themes, and a new isolated frozen PyInstaller build (`249 passed`, `92%` coverage).

---

## 1. Consolidated Status Matrix

| Area | Check | Status | Notes |
|---|---|---|---|
| Baseline | Git branch, HEAD, untouched `master` | **PASS** | `feature/gramcred-phase-b-technical-ux` at `64e8d5a`; `master` at `e72d4e7` |
| Baseline | Existing `dist\` & `%LOCALAPPDATA%\GramCred` untouched | **PASS** | `dist\` still holds Dec 25 `0.1.0-dev` artifacts |
| Baseline | Version consistency (`0.1.0`) | **PASS** | `pyproject.toml`, `__init__.py`, `gramcred.iss`, `version_info.txt`, fresh PE metadata |
| Build | Clean isolated PyInstaller build | **PASS** | Exit `0`, `60.71s`, `272` files (`147.31 MB`), `1` benign warning (`tzdata`) |
| Build | Clean isolated Inno Setup build | **PASS** | Exit `0`, `28.31s`, `45,394,176` bytes (`43.29 MB`) |
| Hygiene | Forbidden files / secrets / dev packages / PDB scan | **PASS** | Zero `*.db`, `*.db.enc`, `*.gcbackup`, `*.dpapi`, `*.env`, `*.pdb`, `keyring.json`, or dev tools |
| Task 1 | First-run onboarding (`RecoveryKeyDialog`) | **PASS** | `Copy` -> `Copied`, acknowledgement enables `Continue`, `keys\keyring.json` + DPAPI secrets created |
| Task 1 | Owner bootstrap (`Create Owner Account`) | **PASS** | Created `qaowner` owner account, Ed25519 device identity registered |
| Task 1 | Dashboard loading (initial & populated) | **PASS** | Renders KPIs, charts, banner, enterprise performance table |
| Task 1 | Enterprise creation & inspection | **PASS** | Created `QA-ENT-01` / `Sunrise Dairy Co` (`Dairy`), inspector displays live details |
| Task 1 | Transaction recording (3 entries) | **PASS** | Recorded `INR 25,000.00`, `INR 8,000.00`, `INR 1,500.00` (all saved as `Income` via UIA; `Expense` dropdown **NOT PERFORMED** due to Qt6 popup UIA limitation) |
| Task 1 | Inline reversal & KPI recalculation | **PASS** | Selected row -> `Reverse Entry` enabled -> confirmed reversal (`QA duplicate reversal test`) -> original marked `Reversed`, new `Reversal` row `-INR 1,500.00`, `TOTAL INCOME` dropped `INR 34,500.00` -> `INR 33,000.00` (`Showing 1-4 of 4`) |
| Task 1 | Forecast execution | **PASS** | Ran 3-month `moving_average_baseline` forecast; logged `forecast.run_created`; honest insufficient-history banner (`Backtest MAE/RMSE: N/A`) |
| Task 1 | Risk assessment | **PASS** | Ran deterministic risk assessment; logged `risk.assessed` (`score: 0`, `Low`); thresholds legend visible |
| Task 1 | Reports snapshot generation | **PASS** | Generated `Portfolio Summary Report` snapshot with SHA-256 `1e4e8630…` & matching `INR 34,500.00` totals |
| Task 1 | Reports CSV / JSON file export dialog | **NOT PERFORMED** | `Export CSV` / `Export JSON` buttons visible & rendered; native `QFileDialog` save was not driven via UIA |
| Task 1 | Theme rendering & persistence (Light & Dark) | **PASS** *(via `preferences.json`)* | Dark verified in Task 1; Light verified visually & across restart/upgrade in Task 2; manual click of `SettingsThemeCombo` **NOT PERFORMED** via UIA |
| Task 1 | Clean shutdown, restart & Sign In | **PASS** | Closed cleanly (`EXITCODE=0`); relaunch opened `Sign In` (not onboarding); original credentials unlocked `gramcred.db.enc` |
| Task 1 | Logout / switch user | **PASS (exit-only)** | `Exit GramCred` ends session & requires re-authentication on relaunch; no standalone in-app `Sign Out` menu item exists by design (Phase C3) |
| Task 1 | Encrypted-at-rest check (`frozen_qa_appdata_5`) | **PASS** | `gramcred.db.enc` (`438,457` bytes), `keyring.json`, `3` `.dpapi` files; `0` plaintext `.db` |
| Task 2 | Legacy `0.1.0-dev` install & encrypted DB creation | **PASS** | Created `Sunrise Dairy Co`, default account, 3 synthetic entries (`INR 34,500.00`), `gramcred.db.enc` SHA-256 `43201d35…4db2`, `0` plaintext `.db`, clean exit `0` |
| Task 2 | Reversal created *inside* `0.1.0-dev` prior to upgrade | **NOT PERFORMED** | Legacy `0.1.0-dev` UI did not have an inline `Reverse Entry` button (added in Phase D4) |
| Task 2 | In-place upgrade `0.1.0-dev` -> `0.1.0` | **PASS** | Exit `0`, binary version `0.1.0-dev` -> `0.1.0`, `gramcred.db.enc` SHA-256 unchanged pre-launch |
| Task 2 | Unlock migrated DB, verify records, prefs & logs | **PASS** | Original credentials unlocked DB; `Sunrise Dairy Co` + 3 entries (`INR 34,500.00`) + Light theme (`preferences.json`) all intact; `0` plaintext `.db`; `0` warning/error/integrity issues |
| Task 2 | Disposable upgrade uninstall & data retention | **PASS** | Exit `0`, `Removed all? Yes`, EXE & Start Menu shortcut removed, registry key absent, `gramcred.db.enc` retained |
| Task 3 | Clean Windows machine / VM / Sandbox | **NOT PERFORMED** | No Windows Sandbox / VirtualBox / VMware / QEMU available on this host |
| Task 4 | `signtool.exe` & certificate-store readiness | **PASS (tool) / BLOCKED (cert)** | Windows SDK `10.0.26100.0` `signtool.exe` ready; `0` code-signing certs installed |
| Task 4 | Authenticode signature verification | **BLOCKED** | Both `GramCred.exe` and setup EXE are `NotSigned` |
| Task 5 | Inno Setup `6.7.3` — internal dev/testing | **PASS** | Permitted under both `license.txt` and maintainer policy |
| Task 5 | Inno Setup `6.7.3` — non-commercial distribution | **PASS** | Explicitly free for non-commercial use |
| Task 5 | Inno Setup `6.7.3` — commercial distribution | **BLOCKED** | Compiler prints `Non-commercial use only`; `whatsnew.htm` requests purchasing a commercial license — obtain license or legal sign-off before commercial GA |
| Regress | Full pytest (`--cov=gramcred`), Ruff, Mypy | **PASS** | `248 passed in 134.24s`, `92%` cov; Ruff clean; Mypy clean (`161` files) |

---

## 2. Environment & Build Baseline

- **OS:** Windows 11 (`Microsoft Windows NT 10.0.26300.0`, `AMD64`)
- **Python / PyInstaller / Inno Setup:** Python `3.14.6` (`.venv`), PyInstaller `6.22.3`, Inno Setup `6.7.3` (`C:\Users\rajpa\AppData\Local\Programs\Inno Setup 6\ISCC.exe`)
- **VC++ Runtime (x64):** `v14.50.35719.00` (`Installed = 1`)
- **Disk (`C:`):** `508.1 GB` total, `145.5 GB` free
- **Existing `C:\GramCred\dist\` (verified untouched):**
  - `dist\GramCred\GramCred.exe` — `6,539,831` bytes, `2026-12-25 02:27:31`, `ProductVersion=0.1.0-dev`
  - `dist\installer\GramCred-Setup-0.1.0-x64.exe` — `45,239,789` bytes, `2026-12-25 02:28:01`, `ProductVersion=0.1.0-dev`
- **Isolated clean build (`scratch\release_val\`):**
  - `dist\GramCred\GramCred.exe` — `6,702,375` bytes (`6.39 MB`), SHA-256 `77f89c4bf69f126c239b7a97eb002b7c6f83fe3594b0b79de27c55c0eb619454`, `ProductVersion=0.1.0`, `FileVersion=0.1.0.0`, `272` files / `154,467,988` bytes (`147.31 MB`), build `60.71s`, `1` benign warning (`WARNING: Hidden import "tzdata" not found!`)
  - `installer\GramCred-Setup-0.1.0-x64.exe` — `45,394,176` bytes (`43.29 MB`), SHA-256 `125b617a4f3d075cac2cf2e4b176fa1deebe94c76642f6f4373351fd47e72e0c`, `ProductVersion=0.1.0`, `FileVersion=0.1.0.0`, build `28.31s`
  - Zero forbidden files (`*.db`, `*.db.enc`, `*.gcbackup`, `*.dpapi`, `*.env`, `*.pdb`, `keyring.json`) and zero dev packages.

---

## 3. Task 1 — Frozen Application Interactive Test Evidence

Executed directly against `release_val\dist\GramCred\GramCred.exe` via Windows UI Automation (`UIAutomationClient` + `System.Drawing` screenshots) using disposable credentials (`qaowner`) and isolated `LOCALAPPDATA` (`scratch\release_val\frozen_qa_appdata_5`).

### Observed Outcomes
- **First-run onboarding:** `RecoveryKeyDialog` displayed; `Copy` toggled to `Copied`; acknowledgement checkbox enabled `Continue`; `keys\keyring.json` (`619` bytes) and `3` `.dpapi` secrets created under `secrets\`. *(Recovery-key screenshot intentionally excluded from retained QA summary.)*
- **Owner bootstrap:** `Create Owner Account` created `qaowner`, registered Ed25519 device identity, opened `GramCred — Financial Intelligence`.
- **Enterprise creation:** Created `QA-ENT-01` / `Sunrise Dairy Co` (`Dairy`); verified in table and inspector panel.
- **Transactions & inline reversal:**
  - Recorded `INR 25,000.00` (`Milk Sales`), `INR 8,000.00` (`Cattle Feed`), `INR 1,500.00` (`Duplicate Entry` / `QA To Reverse`).
  - Pre-reversal authoritative summary: `TOTAL INCOME: INR 34,500.00`, `Showing 1-3 of 3`.
  - Selected `QA To Reverse` row -> `Reverse Entry` enabled -> entered `QA duplicate reversal test` -> `Confirm Reversal`.
  - Post-reversal authoritative summary: `TOTAL INCOME: INR 33,000.00`, `Showing 1-4 of 4`; original marked `Reversed`, new `Reversal` row `-INR 1,500.00` linked to original (`01MAYZ9ARHEX...`).
  - *Honest UIA limitation:* Standard sandbox blocks `SendWait`, and Qt6 `QComboBox` popup items were not exposed to UIA `SelectionItemPattern`, so all 3 entries saved as default `Income` (not `Expense`), and `SettingsThemeCombo` did not switch via UIA in Task 1. Light mode rendering and persistence were verified in Task 2 via `preferences.json`.
- **Forecasting:** Ran 3-month `moving_average_baseline` forecast; logged `pipeline.dataset_built` + `forecast.run_created`; chart and honest limited-history banner (`Backtest MAE/RMSE: N/A`) rendered cleanly.
- **Risk:** Ran deterministic risk assessment; logged `risk.assessed` (`score: 0`, `Low`); donut chart and thresholds legend rendered cleanly.
- **Reports:** Generated `Portfolio Summary Report` snapshot with SHA-256 `1e4e8630306d00ec...`, matching `INR 34,500.00` totals (snapshot ran before script restart; `Export CSV` / `Export JSON` buttons visible — file save dialog not driven via UIA).
- **Clean shutdown & restart persistence:**
  - First run exited `EXITCODE=0` (`CLEAN_EXIT=True`).
  - Disk check before restart: `gramcred.db.enc` (`438,457` bytes), `keys\keyring.json` (`619` bytes), `3` `.dpapi` files, **`PLAINTEXT_DB_COUNT=0`**, **`ENCRYPTED_DB_COUNT=1`**.
  - Relaunch opened `GramCred — Sign In` (not onboarding); original credentials unlocked the encrypted DB; `Sunrise Dairy Co` and all `4` ledger rows (`25,000.00`, `8,000.00`, `1,500.00` `Reversed`, `-INR 1,500.00` `Reversal`, `TOTAL INCOME: INR 33,000.00`) persisted identically; clean exit `0`.
- **Log hygiene:** `gramcred.log` recorded clean schema initialization (`v1`–`v11`), `encrypted_vault.initialized`, `device_identity.registered`, `auth.login_succeeded`, `enterprise.created`, `forecast.run_created`, and `risk.assessed` with **zero errors, zero warnings, and zero leaked secrets, passwords, recovery keys, or transaction amounts**.

### Visual Defects Found (Reported — Not Modified Per Strict Rule #9/#10)
1. **Minor — `Settings -> Backup & Recovery` long path wrapping/clipping:** In both Dark (`13_settings_light.png`) and Light (`verify_upgrade_verify_settings.png`) modes, a long unbroken `%LOCALAPPDATA%` path wraps awkwardly after `C:` and clips on the right edge inside the `SectionCard`. Recommend adding elision / break-anywhere wrapping (`wordWrap` + tooltip or read-only `QLineEdit`).
2. **Note — No standalone in-app `Sign Out` / `Logout` menu action:** TopBar account menu intentionally provides `Settings`, `About GramCred`, and `Exit GramCred` (Phase C3 design). Users end their session via `Exit GramCred` and must re-authenticate on next launch.

### Retained Screenshots (under `scratch\release_val\frozen_screenshots_v2\`)
`01_owner_bootstrap.png`, `02_dashboard_initial.png`, `03_new_enterprise_dialog.png`, `04_enterprises_populated.png`, `05_record_income_dialog.png`, `06_financials_after_entries.png`, `07_reverse_dialog.png`, `08_financials_after_reversal.png`, `09_dashboard_populated.png`, `10_forecasting.png`, `11_risk.png`, `12_reports.png`, `13_settings_light.png`, `verify_restart_dashboard.png`, `verify_restart_enterprises.png`, `verify_restart_financials.png`, `verify_restart_settings.png`.

---

## 4. Task 2 — Encrypted Database Upgrade Test (`0.1.0-dev` -> `0.1.0`)

Executed using the **actual legacy `0.1.0-dev` installer** (`C:\GramCred\dist\installer\GramCred-Setup-0.1.0-x64.exe`) installed silently into disposable `release_val\upgrade_db_app\` with isolated `LOCALAPPDATA=release_val\upgrade_db_appdata\`.

1. **Legacy `0.1.0-dev` install & population:**
   - `OLD_INSTALL_EXIT=0`, `OLD_VER=0.1.0-dev`.
   - Completed onboarding, created `qaowner`, `Sunrise Dairy Co` (`QA-ENT-01`), default account, and `3` synthetic transactions (`25,000.00`, `8,000.00`, `1,500.00`; total `INR 34,500.00`).
   - *Gap noted honestly:* Legacy `0.1.0-dev` UI did **not** expose an inline `Reverse Entry` button (added in Phase D4), so no reversal could be created via the `0.1.0-dev` UI. Reversal handling on `0.1.0` was verified in Task 1.
   - Clean exit: `OLD_CLEAN_EXIT=True EXITCODE=0`.
   - Wrote `preferences.json`: `{"theme": "light"}`.
   - **Pre-upgrade encrypted DB:** `gramcred.db.enc` (`438,457` bytes), SHA-256 `43201d35ef2d05724f012a0c1d442cfd58cae0926f13353f62dc44db52a74db2`, `3` `.dpapi` secrets, `PRE_UPGRADE_PLAINTEXT_DB=0`.
2. **In-place upgrade (`0.1.0-dev` -> `0.1.0`):**
   - `NEW_UPGRADE_EXIT=0`, `NEW_VER=0.1.0`.
   - **Post-install, pre-launch check:** `gramcred.db.enc` SHA-256 remained **`43201d35ef2d05724f012a0c1d442cfd58cae0926f13353f62dc44db52a74db2`** (byte-for-byte intact), `POST_INSTALL_PLAINTEXT_DB=0`, `preferences.json` intact (`{"theme": "light"}`).
3. **Post-upgrade launch & verification:**
   - Opened `GramCred — Sign In` (no false onboarding prompt).
   - Original credentials unlocked `gramcred.db.enc`.
   - Verified **`Light Mode`** rendered across Dashboard, Financials, and Settings (`verify_upgrade_verify_dashboard.png`, `verify_upgrade_verify_financials.png`, `verify_upgrade_verify_settings.png`).
   - Verified `Sunrise Dairy Co` and all `3` entries (`INR 34,500.00`, `Showing 1-3 of 3`) persisted accurately.
   - Post-launch plaintext DB check: **`POST_LAUNCH_PLAINTEXT_DB=0`**.
   - Log scan (`logs\gramcred.log`): `0` `warning`, `error`, or `critical` entries; `0` integrity failures; schema already at `v11` cleanly.
   - Clean exit: `CLEAN_EXIT=True EXITCODE=0`.
4. **Disposable uninstall:**
   - `UNINS_EXIT=0`, `Removed all? Yes`, `Need to restart Windows? No`.
   - `EXE_LEFT=False`, `SHORTCUT_LEFT=False`, `ENC_DB_RETAINED=True`.
   - `reg query` confirmed `{9F7C8A4B-3D2E-4C1A-9B6F-7E8D2A1C5B0E}}_is1` removed cleanly.

### Upgrade Screenshots (under `scratch\release_val\upgrade_screenshots\`)
`upgrade_01_old_dev_financials.png` (legacy `0.1.0-dev` Dark UI), `verify_upgrade_verify_dashboard.png` (upgraded `0.1.0` Light UI), `verify_upgrade_verify_financials.png`, `verify_upgrade_verify_settings.png`.

---

## 5. Task 3 — Clean Windows Environment Status: **NOT PERFORMED**

Inspected host capabilities:
- `WindowsSandbox`: **not installed** (`False`, `C:\Windows\System32\WindowsSandbox.exe` absent)
- `VirtualBox` (`vboxmanage`), `VMware` (`vmrun`), `QEMU`: **not installed** (`False`)
- `Get-WindowsOptionalFeature` query for `Containers-DisposableClientVM` and `Microsoft-Hyper-V`: requires administrator elevation (not elevated)
- `wsl.exe`: present (Linux subsystem only — not valid for Windows GUI/DPAPI installer validation)

*This existing-host test is NOT equivalent to a clean-machine test.*

### Reproducible Clean-Machine Test Procedure
1. Provision a clean **Windows 11 x64 VM** or enable **Windows Sandbox** (no Python, Qt, VC++ dev tools, or prior GramCred install).
2. Copy `GramCred-Setup-0.1.0-x64.exe` and its `.sha256` file into the clean machine; verify `Get-FileHash -Algorithm SHA256`.
3. Install with default wizard options (test both per-user and optional desktop shortcut). Verify SmartScreen behavior once signed.
4. Launch from Start Menu -> verify no missing DLL / VCRUNTIME errors.
5. Complete onboarding (save recovery key) -> create owner -> create enterprise -> record both **Income** and **Expense** -> reverse an entry -> run Forecast & Risk -> generate Report & test **Export CSV** / **Export JSON** -> switch Light/Dark theme via Settings & TopBar -> restart & confirm persistence.
6. Install a newer build in-place over the running version -> confirm data/key/theme preservation and `0` plaintext `.db` files.
7. Uninstall via Windows Settings -> Apps -> verify binary & shortcuts removed while `%LOCALAPPDATA%\GramCred` remains intact.

---

## 6. Task 4 — Authenticode Signing Readiness: **BLOCKED**

- **`signtool.exe` availability:** Present at:
  - `C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe` (`543,064` bytes)
  - `arm64` (`552,824` bytes) and `x86` (`405,848` bytes) also installed
- **Certificate stores inspected (read-only):**
  - `Cert:\CurrentUser\My`: `0` code-signing certificates (`0` total)
  - `Cert:\LocalMachine\My`: `0` code-signing certificates (`0` total)
- **Current binary signatures:**
  - `release_val\dist\GramCred\GramCred.exe`: **`NotSigned`**
  - `release_val\installer\GramCred-Setup-0.1.0-x64.exe`: **`NotSigned`**
  - `C:\GramCred\dist\GramCred\GramCred.exe`: **`NotSigned`**
  - `C:\GramCred\dist\installer\GramCred-Setup-0.1.0-x64.exe`: **`NotSigned`**

### Required Signing Procedure (Once a Legitimate Certificate Is Supplied)
- **Certificate type:** Publicly trusted **OV** (Organization Validation) or **EV** (Extended Validation) Windows Code Signing certificate stored on a FIPS 140-2/3 hardware token or HSM/cloud KMS (e.g., Azure Trusted Signing / DigiCert KeyLocker). *Never commit `.pfx` files or passwords to Git.*
- **Both binaries must be signed:** Sign `GramCred.exe` **first** (before running `ISCC.exe`), then compile the installer and sign `GramCred-Setup-0.1.0-x64.exe`. (Signing bundled `.pyd`/custom DLLs is optional; signing both top-level EXEs is mandatory.)
- **Algorithm & timestamping:** Use **SHA-256** file digest (`/fd SHA256`) and **RFC 3161 SHA-256 timestamping** (`/tr http://timestamp.digicert.com /td SHA256`, or Sectigo/GlobalSign equivalent) so signatures remain valid after certificate expiry.
- **Exact commands:**
  ```powershell
  $signtool = "C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe"

  # 1. Sign application executable BEFORE compiling the Inno Setup installer
  & $signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a `
    "dist\GramCred\GramCred.exe"

  # 2. (Compile installer with ISCC.exe packaging\gramcred.iss)

  # 3. Sign installer executable
  & $signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a `
    "dist\installer\GramCred-Setup-0.1.0-x64.exe"

  # 4. Verify both signatures and full certificate chains
  & $signtool verify /pa /all /v `
    "dist\GramCred\GramCred.exe" `
    "dist\installer\GramCred-Setup-0.1.0-x64.exe"
  ```

---

## 7. Task 5 — Inno Setup `6.7.3` Licensing Findings

Inspected local installation (`C:\Users\rajpa\AppData\Local\Programs\Inno Setup 6\`):
- **`license.txt` (Inno Setup License, Copyright 1997–2026 Jordan Russell):** Grants permission *"to anyone to use this software for any purpose, including commercial applications, and to alter and redistribute it"*, subject to 4 copyright/notice/misrepresentation conditions.
- **`ISCC.exe` compiler engine banner (`6.7.3`):** Prints:
  ```text
  Compiler engine version: Inno Setup 6.7.3
  Non-commercial use only
  ```
- **`whatsnew.htm` (`6.7.3`, `2026-05-26` — "Introducing commercial licenses"):** States:
  - *"Using Inno Setup commercially? Please purchase a license."* (`https://jrsoftware.org/isorder.php`)
  - *"If you or your organization benefit from using Inno Setup in a commercial context, we kindly ask that you purchase a license."*
  - Commercial licenses are **perpetual**, single-payment, and include **two years** of major and minor updates.

### Licensing Assessment
| Distribution Context | Status | Rationale |
|---|---|---|
| Internal development / testing | **PASS** | Permitted by `license.txt` and non-commercial banner |
| Non-commercial distribution | **PASS** | Permitted free of charge |
| Commercial distribution | **BLOCKED** | Reconcile `license.txt` permissiveness with the `Non-commercial use only` compiler banner & maintainer commercial license request before commercial GA — either purchase the appropriate perpetual tier or record written legal approval |

---

## 8. Regression & Git Integrity

- **Regression suite (unchanged baseline from `64e8d5a`):**
  - `pytest --cov=gramcred -q`: **`248 passed in 134.24s`**, **`92%` coverage** (`13,941` statements, `1,120` missed)
  - `ruff check src tests`: **`All checks passed!`**
  - `mypy src tests`: **`Success: no issues found in 161 source files`**
- **Minor pre-existing packaging note (`AppId` unchanged per Rule #6):** `packaging/gramcred.iss:16` has `AppId={{9F7C8A4B-3D2E-4C1A-9B6F-7E8D2A1C5B0E}}` which creates/removes `HKCU\...\Uninstall\{9F7C8A4B-3D2E-4C1A-9B6F-7E8D2A1C5B0E}}_is1`. Upgrades and uninstalls match consistently; preserve this identifier if any users already have `0.1.0-dev` installed.
- **No source, schema, `dist\`, `master`, or PR #1 modifications were made.**

---

## 9. Validation Artifacts Directory

All disposable outputs reside outside the repository under:
`C:\Users\rajpa\.gemini\antigravity\brain\18e86b68-1313-4cc4-9359-0e878c1da854\scratch\release_val\`

- `dist\GramCred\GramCred.exe` (SHA-256 `77f89c4b…19454`, `6,702,375` bytes)
- `installer\GramCred-Setup-0.1.0-x64.exe` (SHA-256 `125b617a…e0c`, `45,394,176` bytes)
- `frozen_qa.ps1`, `frozen_qa_appdata_5\GramCred\gramcred.db.enc`, `frozen_screenshots_v2\`
- `upgrade_db_create.ps1`, `upgrade_db_appdata\GramCred\gramcred.db.enc`, `upgrade_screenshots\`
- `upgrade_db_install_old.log`, `upgrade_db_install_new.log`, `upgrade_db_uninstall.log`
- Prior logs: `install_old.log`, `install_new.log`, `uninstall.log`, `smoke_appdata\`, `upgrade_appdata\`

---

## 10. UI Polish Fix — Settings → Backup & Recovery Path Clipping (2026-12-29)

### Status: **PASS** *(uncommitted working-tree change awaiting review)*

### Exact Root Cause
- In `src/gramcred/presentation/pages/settings.py`, `self._backup_dir_label` was a `QLabel` with `wordWrap=True`, `ObjectName="MonoLabel"`, and default `(Preferred, Preferred)` size policy placed inside a `QFormLayout`.
- For deeply nested unbroken Windows paths (e.g., `C:\Users\...\GramCred\backups`), Qt reported `minimumSizeHint = (1572, 14)` inside an `860px` card, which caused **two** simultaneous defects:
  1. `QFormLayout` collapsed the `"Backup Directory"` row label to **`width=0`** (`geom=(17, 56, 0, 22)` — invisible).
  2. The path wrapped awkwardly after `C:` and clipped horizontally past the right edge of the `SectionCard`.
- During Dark Mode DPI screenshot review, a secondary polish issue was also caught: `SettingsPage.__init__` initialized `self._palette = LIGHT_PALETTE` instead of `theme.palette`, rendering the new `Copy` button SVG icon dark on Dark Mode if `SettingsPage` was constructed standalone before `apply_theme()`.

### Files Changed (Narrowly Scoped)
- `src/gramcred/presentation/pages/settings.py`
  - Added `_ElidedPathLabel(QLabel)` (`ObjectName="MonoLabel"`, `wordWrap=False`, `QSizePolicy(Expanding, Fixed)`, `minimumSizeHint = (0, height+4)`, `sizeHint` capped at `480px`, `paintEvent` using `Qt.TextElideMode.ElideMiddle` with live QSS font/palette).
  - Preserved `text()` returning the exact **full** un-elided path (backward compatible with existing tests and programmatic access).
  - Exposed full path via `toolTip()` and `accessibleDescription()`, with `accessibleName="Backup directory"` (`"-"` clears tooltip and updates description when unbound).
  - Added compact `Copy` button (`SecondaryButton`, SVG `copy` icon, `accessibleName="Copy backup directory path"`, disabled when unbound) beside the path row using `QHBoxLayout`; copies the full un-elided path to clipboard with temporary `"Copied"` feedback (`QTimer.singleShot(1800, self, ...)`).
  - Configured `bkp_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)`.
  - Enabled `bkp_hint.setWordWrap(True)` for narrow high-DPI windows.
  - Initialized `self._palette = theme.palette` (removing unused `LIGHT_PALETTE` import) and updated `apply_theme()` to re-tint the `Copy` icon and repaint the path label.
- `tests/integration/test_ui_stage_e.py`
  - Added `test_settings_backup_directory_long_path_elides_and_copies` asserting full `.text()`/`.toolTip()`/`.accessibleName()`/`.accessibleDescription()`, `minimumSizeHint().width() == 0`, visible `"Backup Directory"` row label (`width > 0`), zero card clipping at `1024×660` / `1280×800` / `1440×900`, no scrollbar growth from the long path, full-path clipboard copy, theme icon repaint, and unbound disabled state.
- `docs/ui-redesign/25_WINDOWS_RELEASE_VALIDATION_REPORT.md` (this report).

### Real Windows DPI & Theme Matrix (`windows:dpiawareness=0` + `QT_SCALE_FACTOR`)

| Scale (`dpr`) | Light `788×600` (min `1024×660`) | Light `1044×720` (`1280×800`) | Dark `788×600` (min `1024×660`) | Dark `1044×720` (`1280×800`) |
|---|---|---|---|---|
| **100% (`1.00`)** | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) |
| **125% (`1.25`)** | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) |
| **150% (`1.50`)** | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) |
| **175% (`1.75`)** | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) |
| **200% (`2.00`)** | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) | **PASS** (`row_w=98`, `hbar=0`) |

All 20 combinations kept `"Backup Directory"` visible (`row_w=98px`), middle-elided cleanly preserving the `…\GramCred\backups` tail, stayed strictly inside `card.contentsRect().right()`, and produced `horizontalScrollBar().maximum() == 0`. Visual inspection confirmed crisp Dark & Light `Copy` icons after the `theme.palette` fix.

### Verification Results (Post-Fix)
- **Full pytest suite:** `249 passed in 137.23s (0:02:17)`, **`92%` coverage** (`14,011` statements, `1,114` missed; `settings.py`: `94%`).
- **Ruff:** `All checks passed!`
- **Mypy:** `Success: no issues found in 161 source files`
- **Isolated PyInstaller frozen build (`scratch\ui_polish_qa\frozen_build\`, `C:\GramCred\dist\` untouched):**
  - `PYINSTALLER_EXIT=0`, `55.9s`, `GramCred.exe`: `6,705,596` bytes, SHA-256 `9a1e9fe5c3d807906c0a589260713dc4a64a1e9548081a055e7c0b89d6d441ef`.
  - Smoke-tested against both disposable encrypted stores (`frozen_qa_appdata_5` Dark Mode & `upgrade_db_appdata` Light Mode): both launched, authenticated, displayed the crisp single-line middle-elided `Backup Directory` + visible `Copy` icon with zero clipping, verified persisted transactions/reversal, and exited cleanly (`EXITCODE=0`).

### Screenshots (under `scratch\ui_polish_qa\`)
- DPI matrix: `shots\settings_dpi{1.0,1.25,1.5,1.75,2.0}_{light,dark}_{788x600,1044x720}.png`
- Frozen Dark Mode: `frozen_shots_dark\verify_restart_settings.png`
- Frozen Light Mode: `frozen_shots_light\verify_upgrade_verify_settings.png`

### Non-Blocking Note Observed During Visual Review
- In the frozen `Settings -> Backup & Recovery` screenshots, the `Rotate Encryption Key` button sits visually close beneath the warning `Banner` border (pre-existing vertical spacing — intentionally left untouched to keep this fix narrowly scoped).

### Remaining Release Blockers (Unchanged)
1. **Authenticode code signing (`BLOCKED`):** No OV/EV certificate installed; both EXEs are `NotSigned`.
2. **Clean Windows 11 VM / Windows Sandbox validation (`NOT PERFORMED`):** Unavailable on this host.
3. **Inno Setup `6.7.3` commercial licensing (`BLOCKED` for commercial GA):** Compiler prints `Non-commercial use only` and `whatsnew.htm` requests commercial licenses (`https://jrsoftware.org/isorder.php`).

