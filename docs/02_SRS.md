# 02 — Software Requirements Specification

## 1. Functional requirements

### FR-001 Identity
The system shall support secure user authentication.

### FR-002 Roles
The system shall support role-based authorization.

Initial roles:
- Owner
- Administrator
- Manager
- Field Officer
- Analyst
- Enterprise User
- Read-only Auditor

### FR-003 Enterprise
Users with permission shall create, edit, archive, search, filter, assign, and view enterprise records.

### FR-004 Financial records
The system shall manage:
- income;
- expense;
- transfer;
- receivable;
- payable;
- loan;
- repayment;
- asset;
- liability;
- transaction metadata.

### FR-005 Import
The system shall support CSV and XLSX import with preview, validation, mapping, duplicate detection, and import history.

### FR-006 Synthetic data
The system shall generate configurable synthetic transaction data based on seasonal patterns for development/testing.

### FR-007 External data
The architecture shall support pluggable connectors for weather, commodity/mandi, crop and other approved data sources.

### FR-008 Feature engineering
The system shall create versioned feature datasets from raw and normalized data.

### FR-009 Forecasting
The system shall support pluggable forecasting models. Initial candidates:
- Prophet
- SARIMA/statsmodels

Forecasts must include:
- horizon;
- point estimate;
- uncertainty interval;
- model version;
- dataset version;
- generated timestamp;
- data-quality context.

### FR-010 Risk
The system shall support:
- deterministic rules;
- Logistic Regression;
- Random Forest;
- future models through interfaces.

### FR-011 Explainability
Every ML/rule decision shown to a user shall have an explanation appropriate to the model type.

### FR-012 Recommendations
Recommendations shall identify:
- reason;
- evidence;
- confidence/quality;
- applicable time window;
- disclaimer when advisory rather than deterministic.

### FR-013 Analytics
The system shall provide enterprise, portfolio and trend analytics.

### FR-014 Reports
The system shall export PDF/XLSX/CSV where applicable.

### FR-015 Documents
The system shall support encrypted enterprise attachments in a future-ready document vault.

### FR-016 Offline
Core V1 functions shall work without internet:
- authentication against locally authorized credentials/device;
- enterprise management;
- financial entry;
- forecasting using installed models/data;
- risk rules/models available locally;
- reports;
- local backups.

### FR-017 Sync
The system shall synchronize changes between trusted devices through a cloud service when online.

### FR-018 Conflict handling
Conflicts shall never be silently overwritten for financially material records.

### FR-019 Backup
The system shall support scheduled local encrypted backups and encrypted cloud backup.

### FR-020 Audit
Security-sensitive and financially material actions shall produce append-only audit events.

### FR-021 Administration
Authorized administrators shall view health, jobs, devices, sync status, backups, logs, configuration and security events.

### FR-022 Notifications
The system shall provide an in-app notification center and optional external notifications.

### FR-023 Search
Global search shall cover permitted entities and records.

### FR-024 Command palette
Power users shall have a command palette.

### FR-025 Versioning
Financial corrections and important records shall preserve history rather than silently replacing history.

## 2. Non-functional requirements

### NFR-001 Reliability
The application shall fail gracefully and preserve committed local data.

### NFR-002 Performance
Normal UI navigation should feel immediate. Long operations must run outside the UI thread.

### NFR-003 Scalability
Cloud services shall be designed for horizontal scaling, queues, rate limits, caching, database indexing and controlled concurrency.

### NFR-004 Security
Use defense-in-depth; do not rely on a single login-attempt counter.

### NFR-005 Privacy
Minimize data collection. Separate operational metadata from encrypted content.

### NFR-006 Accessibility
Keyboard navigation, visible focus, contrast, scalable UI and semantic labels.

### NFR-007 Observability
Structured logs, metrics, traces where appropriate, health checks and correlation IDs.

### NFR-008 Reproducibility
Predictions and reports must be reproducible from recorded model/data versions where technically possible.

### NFR-009 Maintainability
Modules must have explicit interfaces and tests.

### NFR-010 Portability
Core domain/application logic must not depend directly on PySide6 widgets or cloud infrastructure.
