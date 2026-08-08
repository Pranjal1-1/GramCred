# 09 — Scalability, Performance & Reliability

## Target philosophy

Design V1 to be excellent for a single user and architect cloud components so they can scale without changing domain logic.

Do not prematurely deploy a microservice zoo.

## Capacity planning

Capacity targets must be measured, not guessed.

Create load-test scenarios for:
- 10;
- 100;
- 1,000;
- 10,000;
- 100,000 concurrent/active users as appropriate.

Do not claim support for a number until load testing demonstrates it.

## Cloud scaling

Use:
- stateless API instances;
- load balancer;
- PostgreSQL with proper indexes;
- connection pooling;
- queue workers;
- object storage;
- caching;
- rate limits;
- autoscaling where appropriate.

## Cache strategy

Use caching only for suitable data.

Apply:
- TTL jitter;
- stale-while-revalidate;
- cache-aside;
- request coalescing.

Never let all cached entries expire simultaneously.

## Queue strategy

Long-running tasks go to queues:
- forecast generation;
- report generation;
- imports;
- sync processing;
- backups;
- notifications.

Workers process jobs with bounded concurrency.

## Database

Use:
- indexes based on real queries;
- pagination;
- connection pooling;
- batch writes;
- transactions;
- query timeouts;
- slow-query monitoring.

## Desktop performance

- never block Qt UI thread;
- use QThreadPool/worker abstractions or equivalent;
- paginate large tables;
- virtualize where useful;
- cache expensive calculations;
- stream report generation;
- avoid loading entire datasets into widgets.

## Rate limiting

Apply layered limits:
- user;
- device;
- IP;
- endpoint;
- job queue.

## Circuit breakers

For unreliable external APIs:
- timeout;
- retry with jitter;
- circuit breaker;
- stale cache;
- clear status.

## Graceful degradation

Examples:
Weather unavailable → use last known weather with freshness warning.

Cloud unavailable → continue local operation.

Forecast model unavailable → use last valid forecast or deterministic fallback only if policy allows.

Notification provider unavailable → queue notification.

## Disaster recovery

Define:
- RPO;
- RTO;
- backup frequency;
- restore testing;
- retention;
- regional recovery strategy for future cloud.

Do not assume "backup exists" means "backup works".
Test restores regularly.

## Failure playbook

Create and maintain:
`SYSTEM_FAILURE_PLAYBOOK.md`
