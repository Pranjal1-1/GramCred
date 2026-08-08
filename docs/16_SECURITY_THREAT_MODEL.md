# 16 — Security Threat Model

## Assets

High sensitivity:
- financial transactions;
- enterprise records;
- documents;
- forecasts;
- risk assessments;
- user credentials;
- encryption keys;
- recovery material.

Medium:
- analytics metadata;
- job status;
- device metadata.

## Threats

### Credential stuffing
Mitigate with MFA, throttling, anomaly detection and breached-password checks where appropriate.

### Password spraying
Use distributed/account/device-aware throttling.

### Session theft
Short-lived access tokens, protected refresh tokens, revocation and reauthentication.

### Endpoint theft
Encrypted local data, OS-protected keys, device revocation.

### Cloud database compromise
Client-side encryption for sensitive content.

### Malicious insider
RBAC, least privilege, audit trails, approvals for sensitive operations.

### Supply chain
Pinned/controlled dependencies, scanning, signed releases.

### Cache stampede
TTL jitter, coalescing, stale-while-revalidate, bounded refresh.

### Queue overload
Backpressure, bounded concurrency, dead-letter queues.

### Sync replay
Idempotency keys/event IDs and server-side duplicate detection.

### Tampered backup
Authenticated encryption + integrity/signature verification.

### Destructive AI behavior
AI cannot directly execute high-impact financial actions without explicit authorized workflow.

## Security review gates

Before release:
- dependency scan;
- secret scan;
- SAST;
- critical-path manual review;
- authorization tests;
- backup restore test;
- signed installer verification.
