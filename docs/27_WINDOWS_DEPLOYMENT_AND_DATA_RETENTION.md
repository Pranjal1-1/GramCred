# 27 — Windows Installation, Upgrade, Uninstallation & Data-Retention Guide

## 1. Architecture: Binaries vs. User Data

GramCred strictly separates executable binaries from encrypted user data:

| Location | Contents | Install / Upgrade | Uninstall |
| --- | --- | --- | --- |
| `{app}` (default `%LOCALAPPDATA%\Programs\GramCred` per-user, or `C:\Program Files\GramCred` if admin override chosen) | `GramCred.exe`, Qt6/Python runtime DLLs, `assets\gramcred.ico` | Replaced cleanly in-place | Removed |
| `%LOCALAPPDATA%\GramCred\` | `gramcred.db.enc`, `keys\keyring.json`, `secrets\*.dpapi`, `vault\*.enc`, `backups\*.gcbackup`, `logs\`, `preferences.json` | **Never overwritten or reset** | **Preserved intact** |

> [!IMPORTANT]
> GramCred never stores financial databases, encryption keys, or user preferences inside `Program Files` or inside the application installation folder.

## 2. Fresh Installation (No Python Required)

1. Verify the downloaded installer SHA-256 checksum against the companion `.sha256` file:
   ```powershell
   Get-FileHash -Algorithm SHA256 GramCred-Setup-0.1.0-x64.exe
   ```
2. Run `GramCred-Setup-0.1.0-x64.exe`.
   - Default mode installs per-user (`PrivilegesRequired=lowest`) without requiring Administrator rights.
   - Optionally tick **Create a desktop shortcut**.
   - Note: Current development builds are **unsigned**; Windows SmartScreen may show an unrecognized publisher warning until an OV/EV Authenticode certificate is applied.
3. Launch **GramCred** from the Start Menu or Desktop shortcut.
4. On first launch:
   - Write down or print the **256-bit Recovery Key** displayed by the onboarding dialog before ticking the acknowledgement box.
   - Create your Owner account (Argon2id password hash).

## 3. Upgrading to a New Version

1. Close GramCred (the installer also configures `CloseApplications=yes` to close a running instance gracefully).
2. Run the newer `GramCred-Setup-<version>-x64.exe`.
3. Because the Inno Setup `AppId` (`{9F7C8A4B-3D2E-4C1A-9B6F-7E8D2A1C5B0E}`) is fixed:
   - Binaries under `{app}` upgrade in place.
   - `%LOCALAPPDATA%\GramCred` is **untouched** (encrypted DB, keys, DPAPI blobs, backups, documents, and `preferences.json` remain intact).
   - On first launch of the new version, any new SQLite schema migrations apply automatically and durably via `EncryptedDatabaseVault`.
4. Recommended precaution: create an encrypted backup (`Administration -> Backups`) before major version upgrades.

## 4. Uninstallation & Data-Retention Policy

- Uninstalling via **Windows Settings -> Apps -> Installed Apps -> GramCred** or the Start Menu **Uninstall GramCred** shortcut removes only `{app}` binaries and shortcuts.
- **User financial data is NEVER silently deleted during uninstall.**
- A confirmation dialog displays the exact path (`%LOCALAPPDATA%\GramCred`) where your encrypted database, keys, backups, and preferences remain safe.
- Reinstalling GramCred automatically reconnects to the preserved data directory.
- To permanently erase all local data (irreversible), manually delete `%LOCALAPPDATA%\GramCred` after exporting any needed records.

## 5. Exact Build & Authenticode Code-Signing Instructions

```powershell
# 1. Install packaging tools (one-time)
uv pip install --python .venv\Scripts\python.exe pyinstaller
winget install --id JRSoftware.InnoSetup --exact --scope user

# 2. Run verification + icon generation + PyInstaller bundle + Inno Setup installer
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1

# 3. Sign BOTH executables BEFORE public distribution (never store certs in Git!)
$signtool = "C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe"
& $signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 `
  /f "<path-to-cert.pfx>" /p "<cert-password>" dist\GramCred\GramCred.exe
& $signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 `
  /f "<path-to-cert.pfx>" /p "<cert-password>" dist\installer\GramCred-Setup-0.1.0-x64.exe

# 4. Verify signatures
& $signtool verify /pa /all dist\GramCred\GramCred.exe
& $signtool verify /pa /all dist\installer\GramCred-Setup-0.1.0-x64.exe
```

> [!WARNING]
> Do **not** embed `.pfx` certificates, hardware token PINs, or signing passwords in the repository, CI logs, or `gramcred.iss`. Use a secure secret store or HSM/cloud-signing service on your release host.
