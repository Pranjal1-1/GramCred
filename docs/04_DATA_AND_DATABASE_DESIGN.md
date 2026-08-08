# 04 — Data & Database Design

## Local storage

Primary V1 local store:
- SQLite through repository abstraction.

Production protection must be evaluated during implementation:
- SQLCipher or equivalent database-at-rest protection where packaging/support is acceptable;
- otherwise application-level encryption for sensitive fields/files plus OS-protected keys.

Do not claim a database is encrypted until the implementation has been tested.

## Cloud database

Target:
- PostgreSQL.

Object/blob storage:
- S3-compatible encrypted object storage or equivalent.

## Core entities

```text
User
Role
Permission
Device
Workspace
WorkspaceMember
Enterprise
EnterpriseGroup
OfficerAssignment
FinancialAccount
Transaction
TransactionLine
Loan
Repayment
Asset
Liability
ImportJob
ImportRow
DataSource
WeatherObservation
CommodityObservation
CropObservation
FeatureDataset
Forecast
ForecastRun
RiskAssessment
RiskRule
RiskFactor
Recommendation
Notification
Report
Document
AuditEvent
SyncEvent
SyncConflict
Backup
Model
ModelVersion
DatasetVersion
Job
SystemSetting
```

## Financial integrity

Do not allow destructive edits to material financial history.

Use:
- correction entries;
- reversal entries;
- immutable audit events;
- version metadata.

## IDs

Use globally unique IDs (UUID/ULID) so records can be created offline on multiple devices without central ID allocation.

## Timestamps

Store canonical UTC timestamps in persistence.
Convert to user/workspace timezone only at presentation boundaries.

## Soft deletion

For synchronized/audited entities, prefer tombstones/archival state rather than immediate physical deletion.

## Indexing

Index:
- workspace ID;
- enterprise ID;
- timestamps;
- transaction date;
- sync state;
- foreign keys;
- common filter fields.

Do not add indexes blindly; verify with query plans.

## Migrations

All schema changes must be versioned and reversible where practical.

Never modify production schema manually without recording the migration.
