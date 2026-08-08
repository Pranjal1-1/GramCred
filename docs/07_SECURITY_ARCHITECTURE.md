# 07 — Security Architecture

## Threat model

Assume:
- stolen passwords;
- credential stuffing;
- password spraying;
- stolen sessions;
- malware on endpoints;
- stolen laptops;
- malicious insiders;
- cloud compromise;
- sync interruption;
- database theft;
- backup theft;
- tampered files;
- compromised API credentials.

## Defense in depth

### Authentication
- Argon2id password hashing for locally managed passwords.
- MFA for cloud-capable accounts.
- short-lived access tokens;
- rotating/revocable refresh tokens;
- re-authentication for sensitive actions.

### Login protection
Do not rely on "5 attempts then lock".

Use layered controls:
- per-account throttling;
- per-IP/device throttling;
- progressive delays;
- credential-stuffing detection;
- anomaly detection;
- MFA;
- device trust;
- suspicious-login alerts.

Avoid permanent lockouts that can be abused for denial-of-service.

### Device identity

Each installation receives a generated device identity and asymmetric key pair.
Protect private key with Windows OS-protected secret storage/DPAPI where appropriate.

Users can view and revoke devices.

### Encryption

At rest:
- use vetted modern authenticated encryption;
- prefer AES-256-GCM or XChaCha20-Poly1305 where appropriate.

In transit:
- TLS 1.3 where supported.

Cloud backup:
- encrypt sensitive content client-side before upload.

### Key hierarchy

Conceptual:

```text
User/Recovery Root
       ↓
Workspace Key
       ↓
Data/File Keys
```

Use envelope encryption and key rotation.

Do not invent cryptographic algorithms.

### Recovery

Account password reset must not automatically imply access to E2EE data unless the recovery mechanism provides the required key.

Provide:
- recovery key/package;
- device reauthorization;
- documented recovery flow.

Warn users that losing all authorized devices and recovery material can make E2EE data unrecoverable.

### Audit

Audit:
- login/logout;
- device registration/revocation;
- exports;
- backups/restores;
- permission changes;
- material financial changes;
- model deployment;
- security settings.

### Updates

Application updates must be signed.
Installer/update process must verify signatures.

### Secrets

Never store secrets in source control.
Use Windows secure storage locally and a proper secret manager for cloud deployment.

### Secure coding

Follow OWASP guidance.
Validate input.
Use parameterized queries.
Avoid command injection.
Avoid unsafe deserialization.
Do not log secrets or sensitive financial payloads.
