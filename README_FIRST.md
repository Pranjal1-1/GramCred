# GramCred Engineering Package

## Purpose

This package is the engineering source of truth for building GramCred as a serious Windows desktop product.

GramCred is an offline-first financial intelligence platform for managing rural micro-enterprises and their financial data, forecasting cash flow, detecting risk, explaining predictions, producing analytics/reports, and synchronizing encrypted data across trusted devices when connectivity is available.

The original GramCred proposal described:
- 3–6 month cash-flow forecasting
- UPI/transaction signals
- mandi/commodity prices
- rainfall/weather
- crop data
- explainable early-warning rules
- ML risk classification
- officer and enterprise dashboards
- security controls

This package expands that prototype concept into a maintainable product architecture.

## IMPORTANT

Do not start by implementing everything.

Claude/Cloud Code must:
1. Read this entire package.
2. Read the original GramCred proposal supplied in the conversation.
3. Treat `docs/20_CLAUDE_OPUS_BUILD_INSTRUCTIONS.md` as the operating contract.
4. Build only the currently authorized phase.
5. Never silently change architecture decisions.
6. Record important decisions in `DECISIONS.md`.
7. Keep the application runnable after every phase.

## Product pillars

- Enterprise management
- Financial data management
- Data ingestion pipelines
- Forecasting engine
- Risk engine
- Explainable AI
- Analytics
- Reporting
- Offline-first operation
- Encrypted multi-device synchronization
- Security by design
- Disaster recovery
- Premium Windows UI/UX

## Current target

Version 1:
- Windows 10/11 x64
- Native-feeling desktop UI
- Offline-first local operation
- Local encrypted/protected data
- Optional cloud synchronization
- Forecasting and risk engines
- Explainability
- Reporting
- Strong audit/recovery mechanisms

Future:
- Cloud platform
- Web client
- Mobile client
- Multi-organization deployment
- AI advisor/knowledge center
