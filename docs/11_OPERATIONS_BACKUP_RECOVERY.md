# 11 — Operations, Backup & Recovery

## Local backup

Create encrypted backups on a configurable schedule.

Default concept:
- daily full backup;
- more frequent incremental/event backup if required;
- retention configurable.

## Cloud backup

Upload encrypted backup/change packages.

Cloud must not need plaintext financial data.

## Backup verification

After creating a backup:
1. verify file/object integrity;
2. record checksum/signature;
3. periodically perform automated restore tests in a safe environment.

## Restore

Restore flow:
1. select backup;
2. verify integrity;
3. authenticate/recover key;
4. decrypt;
5. validate schema;
6. restore;
7. rebuild indexes;
8. run consistency checks;
9. produce restore report.

## RPO/RTO

Define per deployment.

V1 local target:
- committed local data should survive normal application crashes/power loss.

Future cloud target:
- formal RPO/RTO selected after capacity/operations planning.

## Lost device

Trusted device list:
- view;
- rename;
- revoke;
- revoke sessions;
- disable sync.

## Emergency lock

From another authorized device:
- revoke sessions;
- revoke device;
- rotate relevant keys;
- require reauthorization.

A remote wipe of an offline machine cannot be guaranteed. Local encryption is the primary defense while it is disconnected.
