# 14 — Cloud Code Development Manual

## Role

The AI coding agent is a senior implementation engineer working under the project specification.

## First action

Read:
1. README_FIRST.md
2. all docs
3. original GramCred proposal
4. current repository state
5. DECISIONS.md
6. ROADMAP.md

Do not code until architecture consistency is understood.

## Working loop

For every task:

```text
Read
→ Inspect
→ Plan
→ Implement
→ Test
→ Review
→ Document
→ Report
```

## Never

- rewrite working modules without reason;
- bypass interfaces;
- put business logic in widgets;
- commit secrets;
- swallow exceptions;
- use print for production logging;
- fabricate AI explanations;
- silently overwrite financial history;
- silently discard sync conflicts;
- block UI on long tasks;
- add dependencies without justification;
- change architecture without recording a decision.

## Every feature must include

- implementation;
- tests;
- logging where appropriate;
- user-facing error states;
- documentation;
- security review;
- offline behavior;
- sync behavior if data is synchronized.

## Phase discipline

Implement one roadmap phase at a time.

At phase completion produce:

```text
Phase
Status
Implemented
Files changed
Tests
Known issues
Architecture decisions
Security considerations
Performance considerations
Next phase
```

## Decision records

Use `DECISIONS.md`.

Format:

```text
ADR-XXX
Title:
Context:
Decision:
Alternatives:
Consequences:
Status:
Date:
```

## Dependency discipline

Before adding a package:
- explain why;
- check license;
- check maintenance;
- check Windows support;
- check Python compatibility;
- check security;
- check packaging impact.

## UI discipline

Use the design system.
Do not invent ad-hoc controls.
No feature is complete until loading/empty/error/offline/sync states are designed.

## AI discipline

Models must be behind interfaces.
Never hard-code one model throughout the application.
Record dataset/model versions.
Do not fabricate confidence.

## Security discipline

Never put secrets in source.
Use secure OS storage.
Use authenticated encryption.
Use parameterized queries.
Validate all external input.
Log security events without sensitive payloads.

## Performance discipline

Measure before optimizing.
Use background workers for heavy operations.
Paginate large datasets.
Batch network/database work.
Use bounded concurrency.
Avoid unbounded queues.

## Stop conditions

Stop implementation of a phase if:
- requirements conflict;
- security design is ambiguous;
- destructive migration is required without approval;
- an architectural change is necessary;
- data-loss risk exists.

Document the blocker instead of guessing.

## Definition of Done

See `12_TESTING_STRATEGY.md`.
