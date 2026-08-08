# 13 — Development Roadmap

## Stage 0 — Documentation & decisions

Deliver:
- charter;
- requirements;
- architecture;
- data model;
- UI system;
- AI architecture;
- security;
- sync;
- testing;
- Cloud Code rules.

Gate: architecture review.

## Stage 1 — Repository & developer experience

- Git;
- Python environment;
- dependency management;
- lint/format;
- tests;
- pre-commit;
- CI;
- logging;
- configuration;
- migrations.

Gate: clean build and test.

## Stage 2 — Desktop shell

- PySide6 shell;
- design tokens;
- navigation;
- theme;
- command palette;
- global search skeleton;
- error/notification framework.

Gate: premium shell works.

## Stage 3 — Local persistence

- repository layer;
- SQLite;
- migrations;
- key storage;
- backup foundation.

Gate: data survives restart.

## Stage 4 — Identity & permissions

- local/cloud-capable identity model;
- roles;
- sessions;
- device identity;
- MFA architecture;
- audit.

Gate: unauthorized access blocked.

## Stage 5 — Enterprise management

- enterprise CRUD;
- history;
- assignments;
- documents foundation.

Gate: complete enterprise workflow.

## Stage 6 — Financial management

- accounts;
- transactions;
- correction/reversal;
- imports;
- data quality.

Gate: financial integrity tests pass.

## Stage 7 — Data pipeline

- synthetic data;
- connector interfaces;
- weather;
- commodity;
- crop;
- versioned features.

Gate: reproducible feature dataset.

## Stage 8 — Forecasting

- model interface;
- Prophet;
- SARIMA;
- evaluation;
- forecast persistence;
- charts.

Gate: forecast reproducibility.

## Stage 9 — Risk

- rule engine;
- ML classifier;
- thresholds;
- explanations.

Gate: risk decisions traceable.

## Stage 10 — Analytics/reporting

- dashboards;
- portfolio analytics;
- reports;
- exports.

Gate: reports reproduce from snapshots.

## Stage 11 — Offline/sync

- sync events;
- encryption;
- cloud API;
- retries;
- conflict UI;
- second device.

Gate: offline/online scenarios pass.

## Stage 12 — Hardening

- performance;
- security;
- fault injection;
- backups;
- restore;
- installer.

Gate: release candidate.

## Stage 13 — V1 release

- signed installer;
- documentation;
- release notes;
- support diagnostics.

## Future stages

- AI Assistant;
- scenario simulator;
- Knowledge Center;
- GIS;
- model registry/advanced MLOps;
- web client;
- mobile client;
- multi-organization cloud.
