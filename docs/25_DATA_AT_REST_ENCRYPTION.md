# 25 — Data-at-Rest Encryption Design & Migration Plan (Stage 13A)

## 1. Threat Model & Scope

Stage 13A protects local GramCred data at rest against:
- stolen laptops, removable drives, or offline disk imaging;
- unauthorized local OS accounts or backup file theft;
- silent tampering, bit-rot, truncation, or ciphertext-swapping across files/records;
- accidental leakage of credentials, keys, or financial payloads into structured logs.

### Why not SQLCipher directly in this environment?
Empirical check on Python 3.14.6 (`win_amd64`): `sqlcipher3-binary` publishes Windows wheels only up to `cp313` (and Linux-only for `0.6.0`). Rather than pinning down Python versions unapproved or inventing crypto, Stage 13A implements **application-level authenticated encryption** using vetted libraries (`cryptography` + `argon2-cffi` + native Windows DPAPI), matching the contingency explicitly authorized in `docs/04_DATA_AND_DATABASE_DESIGN.md`.

## 2. Cryptographic Primitives (Zero Custom Algorithms)

| Purpose | Library / Primitive | Notes |
| --- | --- | --- |
| Root key generation | `os.urandom(32)` | 256-bit CSPRNG |
| Authenticated encryption | `cryptography` `AESGCM` | AES-256-GCM, unique 96-bit random nonce per encryption/chunk |
| Key derivation (domain separation) | `cryptography` `HKDF` (`SHA-256`) | Distinct `info` labels for `db`, `backup`, `vault`, `sync` |
| Recovery-key KEK derivation | `argon2-cffi` (`Type.ID`) | Argon2id with random 16-byte salt |
| OS key wrapping | Win32 DPAPI (`crypt32.CryptProtectData`) | Bound to current Windows user profile (`CRYPTPROTECT_UI_FORBIDDEN`) |
| External file integrity | `hashlib.sha256` + `hmac.compare_digest` | Ciphertext sidecar verification |

## 3. Envelope Key Hierarchy (All Keys Outside the Database)

```text
Windows DPAPI (OS-protected)            User Recovery Key (256-bit, printed/saved once)
             \                                       /
              ▼                                     ▼
        dpapi_slot                            recovery_slot (Argon2id + AES-256-GCM)
              └──────────────► Keyring File ◄───────┘
                         data_dir/keys/keyring.json
                         (active_key_id + historical keys)
                                     │
                           Root Key (RK, 256-bit)
                                     │
                         HKDF-SHA256 (per key_id)
                ┌──────────────┬──────────────┬──────────────┐
                ▼              ▼              ▼              ▼
             db_dek        backup_dek     vault_dek       sync_dek
```

### Password Independence Guarantee
User login passwords (`AuthService`, Argon2id hashes inside `users`) **never** wrap `RK`. Changing or resetting a user's login password **cannot** destroy access to encrypted local data, backups, or documents.

### Key Rotation
`KeyManager.rotate_root_key()` generates a new `key_id` + 256-bit `RK`, keeps previous wrapped keys in `keyring.json` for seamless decryption of older backups/blobs, switches `active_key_id`, and supports explicit re-encryption helpers (`reencrypt_container`, `reencrypt_blob`, `rotate_backup`).

## 4. Authenticated Container Format (`GCENC001`)

Used for both the encrypted local database (`gramcred.db.enc`) and encrypted backups (`*.gcbackup`):
- Fixed 8-byte magic header: `GCENC001`
- 4-byte big-endian unsigned header length + canonical UTF-8 JSON header (`v`, `alg`, `kid`, `purpose`, `chunk_size`, `created_at`)
- Stream of length-prefixed chunks (default 1 MiB plaintext each):
  - Each chunk stores `uint32_be(len)` + `12-byte nonce` + `AES-256-GCM ciphertext+tag`
  - **AAD** = `header_sha256 || uint32_be(chunk_index) || byte(is_final)`
  - Final empty/last chunk carries `is_final = 1` to **defeat truncation and reordering attacks**.

## 5. Component Designs

1. **Encrypted Database Vault (`EncryptedDatabaseVault`)**
   - At rest on disk: only `gramcred.db.enc` exists (no plaintext `.db`, `-wal`, or `-shm`).
   - On open: verifies header & all AEAD chunks into memory, then calls `sqlite3.Connection.deserialize(plaintext_bytes)` on a private `:memory:` connection — **zero plaintext DB written to disk**.
   - On `save()` / `close()`: calls `conn.serialize()`, encrypts to `gramcred.db.enc.tmp`, `fsync`, verifies round-trip decryption, and atomically replaces `gramcred.db.enc` via `os.replace()`.
2. **Encrypted Backups (`EncryptedBackupService`)**
   - Snapshots via `conn.backup(in_memory_conn)` → `serialize()` → encrypts directly into `.gcbackup` (`backup_dek`). Zero plaintext temp `.db` file touches disk.
   - Records `BackupRecord.encrypted = True` and writes `.gcbackup.sha256` over the ciphertext.
   - `verify_backup()` validates ciphertext SHA-256, authenticates/decrypts every AEAD chunk, deserializes into `:memory:`, runs `PRAGMA integrity_check`, `foreign_key_check`, and checks schema version.
   - `restore_backup()` verifies first, creates an encrypted pre-restore safety `.gcbackup`, restores into the live connection, re-checks integrity, and re-records metadata + audit event.
3. **Encrypted Document Vault (`EncryptedDocumentBlobStore`)**
   - Encrypts document bytes in memory with `vault_dek` + `AES-256-GCM` (AAD = `doc:<storage_key>`) before writing `<storage_key>.enc` atomically.
   - Reports `encrypts_at_rest = True` so `DocumentRecord.encrypted` reflects reality honestly.
   - Reads legacy `.bin` blobs only through explicit migration (`migrate_plaintext_blob`) which writes verified `.enc` before removing `.bin`.
4. **Log Redaction (`redact_sensitive_fields`)**
   - A `structlog` processor recursively masks sensitive keys (`password`, `token`, `secret`, `private_key`, `recovery_key`, `dek`, `rk`, `amount`, `amount_minor`, `balance`, `payload`, `plaintext`, `ciphertext`, etc.) before console or JSON file emission.

## 6. Safe Zero-Loss Migration Plan (`gramcred.db` → `gramcred.db.enc`)

1. Refuse to overwrite any existing `gramcred.db.enc` without explicit verification.
2. Checkpoint legacy WAL (`PRAGMA wal_checkpoint(TRUNCATE)`) and run `PRAGMA integrity_check` + `foreign_key_check` on plaintext `gramcred.db`.
3. Write `migration_state.json` (`phase = "started"`).
4. Create an **encrypted pre-migration safety backup** (`*.gcbackup`) and verify it cleanly.
5. Update `migration_state.json` (`phase = "safety_backup_verified"`).
6. Encrypt serialized DB to `gramcred.db.enc.tmp` (`fsync`).
7. Round-trip decrypt `gramcred.db.enc.tmp` into `:memory:`, verify `PRAGMA integrity_check`, `schema_version`, AND exact **per-table row counts** match the source plaintext DB 100%.
8. Update `migration_state.json` (`phase = "container_verified"`).
9. Atomically `os.replace("gramcred.db.enc.tmp", "gramcred.db.enc")`.
10. Rename original plaintext `gramcred.db` → `gramcred.db.legacy.bak` (NEVER silently deleted — user removes legacy backup manually after confirming operation).
11. Update `migration_state.json` (`phase = "completed"`).

### Interrupted Migration Recovery
- Crash before step 9: `gramcred.db.enc` does not exist; deleting leftover `.tmp` leaves `gramcred.db` completely intact and readable.
- Crash between step 9 and 10: verified `gramcred.db.enc` exists alongside intact `gramcred.db`; recovery verifies container integrity before retiring `gramcred.db` to `.legacy.bak`.

## 7. Known Limitations & Recovery Risks

1. **In-memory plaintext while running:** Because Python's stdlib `sqlite3` is not SQLCipher, decrypted DB pages reside in process memory while GramCred is open (and are persisted encrypted on `save()`/`close()`).
2. **Crash between checkpoints:** Mutations made inside an `EncryptedDatabaseVault` session are durable on disk once `save()`/`checkpoint()` runs.
3. **Permanent data loss risk:** If **both** Windows DPAPI profile access (e.g., OS wipe/reinstall/new PC) **and** the user's printed Recovery Key are lost, all encrypted databases, backups, and document blobs are **permanently unrecoverable**.
4. **Legacy plaintext files:** `.legacy.bak` retained after migration contains plaintext until the user securely removes it after verifying encrypted startup.
5. **Memory zeroing in Python:** Immutable Python `bytes` objects cannot be guaranteed zeroed in CPython memory; sensitive buffers are kept short-lived.
6. **Future path:** Re-evaluate page-level SQLCipher (`sqlcipher3-binary`) when `cp314` Windows wheels become available.
