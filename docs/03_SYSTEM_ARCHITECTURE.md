# 03 — System Architecture

## Architectural style

Use a **modular monolith / hexagonal-clean architecture** for the Windows application.

Do not start with microservices.

### Layers

```text
Presentation
    ↓
Application Services / Use Cases
    ↓
Domain
    ↓
Ports / Interfaces
    ↓
Infrastructure Adapters
```

## Desktop

```text
PySide6 UI
   ↓
Application Services
   ↓
Domain + Business Rules
   ├── Financial
   ├── Enterprise
   ├── Forecast
   ├── Risk
   ├── Analytics
   └── Reporting
   ↓
Repositories / Ports
   ├── Local DB
   ├── File Store
   ├── ML Runtime
   └── Sync Client
```

## Future cloud

```text
Windows Clients
      ↓
HTTPS/TLS
      ↓
API Gateway / Load Balancer
      ↓
Auth + Sync + Application Services
      ↓
Queue / Workers
      ↓
PostgreSQL
      ↓
Encrypted Object Storage
```

## Key rule

The domain layer must not import:
- PySide6
- SQLAlchemy models directly
- HTTP client details
- cloud SDKs
- filesystem paths.

Use interfaces/ports.

## Sync model

Use an append-oriented change/event model.

Each local mutation creates a durable sync item containing:
- event ID;
- workspace ID;
- entity ID;
- entity type;
- operation;
- version;
- timestamp;
- device ID;
- payload;
- integrity information;
- sync state.

Sensitive payloads should be encrypted client-side before cloud upload.

## Data ownership

Local device:
- active working state;
- encrypted/protected local database;
- pending sync queue;
- local backups.

Cloud:
- encrypted synchronized data/change packages;
- device/user authorization metadata;
- synchronization metadata;
- encrypted backup objects.

The server should not receive plaintext financial content when end-to-end encryption is enabled.

## Important distinction

Authentication metadata may need to remain server-readable to provide login/device services. That is different from financial content.

## Graceful degradation

- Cloud unavailable → local operation continues.
- Weather API unavailable → last known data + stale-data indicator.
- Forecast worker unavailable → do not block core financial entry.
- Notification service unavailable → notification remains in local inbox.
- Sync failure → durable retry queue.
