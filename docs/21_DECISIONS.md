# Architecture Decision Records

Use this file for decisions that materially affect architecture.

## ADR-001 — Offline-first

Status: Accepted

Context:
The application must remain useful where internet connectivity is unreliable.

Decision:
Local storage is the primary working store. Cloud is used for synchronization and encrypted backup.

Consequences:
More complex sync/conflict handling, but much better reliability.

## ADR-002 — Modular monolith first

Status: Accepted

Context:
Microservices add operational complexity before they are needed.

Decision:
Use modular/clean architecture in the desktop application and keep cloud services separated by clear contracts.

Consequences:
Simpler development now; future cloud extraction remains possible.

## ADR-003 — Native-feeling Windows UI

Status: Accepted

Decision:
Use PySide6 with a custom GramCred design system.

## ADR-004 — Financial history is not silently overwritten

Status: Accepted

Decision:
Use correction/reversal/history mechanisms and audit events.

## ADR-005 — Client-side encryption for sensitive cloud content

Status: Accepted in principle

Decision:
Sensitive financial content should be encrypted before cloud storage when E2EE is enabled.

Implementation details must be reviewed and tested before production.

## ADR-006 — No microservices for V1

Status: Accepted

Decision:
Do not introduce distributed services merely for architectural fashion.

## ADR-007 — AI is decision support

Status: Accepted

Decision:
AI predictions and recommendations do not automatically make high-impact financial decisions.

---

Add new ADRs as the project evolves.
