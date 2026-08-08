# 12 — Testing Strategy

## Test pyramid

```text
Unit
  ↓
Integration
  ↓
System
  ↓
End-to-End
  ↓
Load/Security
```

## Required tests

### Unit
Domain rules, calculations, parsers, risk rules, feature engineering.

### Integration
Database, repositories, sync, encryption boundaries, external connectors.

### UI
Critical navigation and workflows.

### End-to-end
- install/login;
- create enterprise;
- enter transaction;
- forecast;
- risk;
- report;
- offline;
- reconnect;
- second-device sync;
- conflict resolution;
- restore backup.

### Security
- auth;
- authorization;
- rate limiting;
- session handling;
- secret exposure;
- input validation;
- dependency scanning;
- update signature verification.

### Performance
Measure:
- startup;
- dashboard load;
- search;
- imports;
- forecast generation;
- report generation;
- sync throughput;
- memory use.

## Fault injection

Test:
- kill process during save;
- disconnect internet during sync;
- fill disk;
- corrupt cache;
- terminate worker;
- API timeout;
- duplicate sync event;
- clock skew;
- cloud outage.

## Definition of Done

A feature is done only when:
- implemented;
- reviewed;
- tested;
- documented;
- logged/observable;
- accessible;
- error states handled;
- offline behavior defined;
- security implications reviewed;
- no known critical defects.
