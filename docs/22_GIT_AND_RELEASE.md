# 22 — Git, Versioning & Release

## Branches

Recommended:
- main
- develop (optional)
- feature/*
- fix/*
- release/*

Keep workflow simple for a solo developer.

## Commits

Use conventional style:

```text
feat:
fix:
refactor:
test:
docs:
build:
security:
perf:
```

## Versioning

Semantic versioning:

```text
MAJOR.MINOR.PATCH
```

## Release channels

- development;
- internal;
- release candidate;
- stable.

## Release requirements

- tests pass;
- no critical security findings;
- migrations verified;
- backup/restore verified;
- installer tested;
- release notes;
- signed artifacts.

## CI

CI should run:
- formatting;
- lint;
- unit tests;
- integration tests;
- dependency/security checks;
- build verification.
