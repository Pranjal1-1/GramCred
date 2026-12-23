# 26 — GramCred V1 Release Notes & Windows QA Checklist (Stage 13C)

## V1 Readiness Status

| Area | Status | Notes |
| --- | --- | --- |
| Encrypted application startup | **Implemented (headless tested)** | `app.py` wires DPAPI `KeyManager`, Recovery Key confirmation before keyring creation, opt-in legacy plaintext migration, `EncryptedDatabaseVault`, `LoginDialog`, and `vault.close(save=True)` |
| Core financial & AI screens | **Implemented** | `Dashboard`, `Enterprises`, `Financials`, `Forecasting`, `Risk`, `Reports`, `Administration` |
| Documents, CSV import, Settings | **Implemented** | `DocumentsPage` (encrypted vault), `_CsvImportDialog` (preview/dedup/commit), `SettingsPage` (theme + key rotation) |
| Windows visual QA | **Pending manual desktop QA** | Must be executed on an interactive Windows display (see checklist below) |
| Installer & release preparation | **Prepared (unsigned)** | `packaging/gramcred.spec` and `packaging/build_windows.ps1` ready; PyInstaller build & Authenticode code signing pending on release host |

## Manual Windows Visual & Accessibility QA Checklist

Run `PYTHONPATH=src .venv\Scripts\python.exe -m gramcred` on Windows 10/11 and verify:

- [ ] **First-run onboarding:** `RecoveryKeyDialog` keeps `Continue` disabled until acknowledgement checkbox is ticked; cancelling writes no `keyring.json`.
- [ ] **Owner bootstrap & login:** Password input masked, error text readable, `Tab` order logical, `Enter` submits.
- [ ] **Opt-in legacy migration:** When a plaintext `gramcred.db` exists, prompt appears clearly; declining exits without touching data; accepting verifies row counts and keeps `.legacy.bak` + encrypted safety backup.
- [ ] **High-DPI scaling:** Check 100%, 125%, 150%, and 200% Windows display scaling — no clipped text, truncated buttons, or overlapping tables.
- [ ] **Light & Dark themes:** Toggle via top-bar button and `Ctrl+Shift+T` (and `SettingsPage` selector). Verify contrast of sidebar active highlight, KPI cards, table headers, tabs, dialogs, and risk badges (`LOW` / `MEDIUM` / `HIGH`).
- [ ] **Keyboard shortcuts:** `Ctrl+1`..`Ctrl+9` quick nav, `Ctrl+K` search feedback, `Ctrl+Shift+T` theme toggle.
- [ ] **CSV Import & Documents:** Load a real `.csv` file with valid/duplicate/invalid rows; attach and verify/save a PDF/PNG through `DocumentsPage` and confirm only `.enc` exists under `%LOCALAPPDATA%\GramCred\vault`.
- [ ] **Restart durability:** Close app, inspect `%LOCALAPPDATA%\GramCred\` (no plaintext `gramcred.db` or `.wal` remains), reopen and verify all entered data persists.

## Known V1 Limitations

1. Decrypted SQLite pages reside in process memory while GramCred is open (documented in `docs/25_DATA_AT_REST_ENCRYPTION.md`).
2. Losing both Windows DPAPI profile access and the printed Recovery Key causes permanent, unrecoverable data loss.
3. Optional cloud sync API backend, Prophet/SARIMA/scikit-learn ML adapters, and Authenticode code signing are outside this local desktop build.
