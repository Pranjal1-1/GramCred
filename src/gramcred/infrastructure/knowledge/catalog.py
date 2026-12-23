"""Built-in offline Knowledge Center article catalog.

All content is bundled locally with GramCred and requires zero internet
connectivity. Content accurately reflects GramCred's implemented architecture
(immutable ledger, Moving Average baseline forecasting, deterministic risk
scoring, DPAPI + GCENC001 encryption, RBAC, and Recovery Key workflows).
"""

from __future__ import annotations

from gramcred.domain.entities.knowledge import KnowledgeArticle, KnowledgeCategory

KNOWLEDGE_ARTICLES: tuple[KnowledgeArticle, ...] = (
    # ── Financial Management ─────────────────────────────────────────────
    KnowledgeArticle(
        id="fin-immutable-ledger",
        title="Understanding GramCred's Append-Only Financial Ledger",
        category=KnowledgeCategory.FINANCIAL_MANAGEMENT,
        summary="How transactions are stored using exact minor units, why posted entries cannot be edited or deleted, and how to issue corrections.",
        tags=("ledger", "transactions", "append-only", "corrections", "reversal", "decimal", "inr"),
        related_ids=("fin-csv-import", "risk-score-methodology"),
        body_markdown="""## Why the Ledger Is Append-Only

GramCred records every financial transaction in an **immutable, append-only SQLite ledger** enforced by database triggers (`BEFORE UPDATE` and `BEFORE DELETE` raise an abort error).

This prevents silent tampering, accidental overwrites, and audit gaps.

## Exact Monetary Arithmetic

- Every amount is stored as an integer in **minor units** (paise for INR, cents for USD).
- Floating-point numbers are never used for ledger calculations.
- When entering `1250.50`, GramCred parses it via `Decimal` and stores `125050`.

## Recording a Transaction

1. Open **Financials** from the sidebar.
2. Select the target enterprise and ensure at least one active account exists.
3. Click **Record Transaction**.
4. Choose `Income`, `Expense`, or `Transfer`, enter a positive amount, ISO date (`YYYY-MM-DD`), optional category, and description.
5. Click **Save Entry**. The entry is appended immediately and summary totals update.

## Correcting a Mistake

Because posted entries cannot be deleted or edited directly:

- Use a **linked reversal entry** (`reversal_of_id`) to neutralize the original transaction.
- Append a new corrected transaction with the accurate details.
- Summary totals automatically exclude reversed original entries and reversal rows.

## Common Transaction Types

- **Income**: Revenue, sales, grants, or other inflows.
- **Expense**: Raw materials, wages, rent, utilities, and operating costs.
- **Transfer**: Movement between two internal accounts (excluded from net cash flow totals).
- **Receivable / Payable**: Outstanding customer invoices or supplier obligations.
- **Loan Disbursement / Repayment**: Tracked separately to compute outstanding loan principal.
""",
    ),
    KnowledgeArticle(
        id="fin-csv-import",
        title="Importing Transactions from CSV Safely",
        category=KnowledgeCategory.FINANCIAL_MANAGEMENT,
        summary="Required CSV columns, duplicate detection fingerprints, preview validation, and batch commit rules.",
        tags=("csv", "import", "duplicates", "validation", "idempotency", "financials"),
        related_ids=("fin-immutable-ledger", "tut-first-enterprise"),
        body_markdown="""## Required CSV Format

GramCred accepts UTF-8 CSV files with a header row. Recognized column names:

- `date` (or `occurred_on`) — ISO format `YYYY-MM-DD` (required)
- `type` (or `tx_type`) — `income`, `expense`, `transfer`, `receivable`, `payable`, `loan_disbursement`, `repayment`, `asset_purchase`, or `liability_change` (required)
- `amount` — Positive decimal value, e.g., `2450.75` (required)
- `category` — Optional label for grouping
- `description` — Optional note
- `reference` — Optional receipt or invoice number

## Preview Before Commit

1. In **Financials**, select the enterprise and target account.
2. Click **Import CSV** and load your file.
3. GramCred validates every row and classifies it as:
   - **Valid**: Ready to append to the ledger.
   - **Duplicate**: Matches an existing entry fingerprint (`csv:<sha256>`) or repeats within the same file.
   - **Invalid**: Missing required fields, unsupported type, malformed date, or non-positive amount.
4. Only **valid, non-duplicate** rows are imported when you confirm.

## Audit & Data Quality Checks

Every completed import stores an immutable `import_jobs` summary and per-row status record. After importing, watch for data quality flags such as missing categories, future-dated transactions, or potential duplicate amounts on the same date.
""",
    ),
    # ── Forecasting ──────────────────────────────────────────────────────
    KnowledgeArticle(
        id="fcst-baseline-model",
        title="How Cash-Flow Forecasting Works in GramCred",
        category=KnowledgeCategory.FORECASTING,
        summary="Explanation of the Moving Average baseline model, uncertainty bounds, horizon steps, and backtest metrics (MAE, RMSE, MAPE).",
        tags=("forecasting", "moving average", "mae", "rmse", "mape", "uncertainty", "backtest"),
        related_ids=("fcst-data-quality", "risk-score-methodology"),
        body_markdown="""## Overview

GramCred generates multi-month cash-flow projections from **versioned feature datasets** built from each enterprise's historical ledger entries and optional seasonal observations.

## Current Baseline Model

The built-in V1 model is a **Moving Average Forecast Model** (`ForecastModel` port). It runs completely offline with zero external dependencies.

- Computes a rolling baseline from recent monthly observations of `net_cash_flow_minor` (or another selected target column).
- Produces a `point_estimate_minor` alongside **lower and upper uncertainty bounds** for each horizon month.
- Links every forecast run to the exact `dataset_id` and `dataset_sha256` hash so results are reproducible.

## Evaluating Accuracy (Backtest Metrics)

When enough historical periods exist, GramCred holds out the most recent periods and evaluates:

- **MAE (Mean Absolute Error)**: Average absolute difference between predicted and actual cash flow (in minor units). Lower is better.
- **RMSE (Root Mean Squared Error)**: Penalizes larger misses more heavily than MAE. Lower is better.
- **MAPE (Mean Absolute Percentage Error)**: Relative percentage error where actual values are non-zero. Displayed as `N/A` if actuals include zero.

## Interpreting Bounds Safely

- Always review **both** the point estimate and the lower/upper bounds.
- A wide band indicates high historical volatility or limited monthly history.
- Forecasts are **advisory baselines**, not guarantees of future revenue or loan repayment capacity.
""",
    ),
    KnowledgeArticle(
        id="fcst-data-quality",
        title="Data Quality, Staleness, and Dataset Provenance",
        category=KnowledgeCategory.FORECASTING,
        summary="Why dataset versioning matters, what stale-data warnings mean, and how to improve forecast reliability.",
        tags=("provenance", "sha256", "feature dataset", "stale data", "missingness", "quality"),
        related_ids=("fcst-baseline-model", "fin-csv-import"),
        body_markdown="""## Versioned Feature Datasets

Before running a forecast or risk assessment, GramCred builds a **canonical feature dataset** with a SHA-256 content hash (`content_sha256`).

- Identical input transactions produce the exact same hash.
- Every forecast run and risk assessment stores the dataset ID and hash for full audit traceability.

## Data Quality Warnings

Low-quality inputs reduce confidence and are flagged explicitly in `data_quality_note`:

- **Limited history**: Fewer than 3 monthly periods limit backtesting and widen uncertainty.
- **Stale external data**: Weather, crop, or commodity observations may be outdated when operating offline.
- **Missing categories or duplicate warnings**: Clean ledger data improves downstream feature quality.

## Best Practices

1. Record transactions consistently each month rather than lump-sum annual entries.
2. Separate personal transfers from business income and expenses.
3. Re-generate feature datasets and re-run forecasts whenever new monthly ledger entries are posted.
""",
    ),
    # ── Risk Management ──────────────────────────────────────────────────
    KnowledgeArticle(
        id="risk-score-methodology",
        title="Understanding Risk Scores, Factors, and Advisory Bands",
        category=KnowledgeCategory.RISK_MANAGEMENT,
        summary="How deterministic risk rules calculate a 0-100 score, assign Low/Medium/High bands, and generate evidence-backed recommendations.",
        tags=("risk", "score", "low", "medium", "high", "dti", "volatility", "rules", "advisory"),
        related_ids=("risk-human-review", "fcst-baseline-model"),
        body_markdown="""## Explainable Two-Layer Design

GramCred's risk engine prioritizes **transparency over black-box scores**. Every risk score (0 to 100) is decomposed into explicit, evidence-backed factors citing observed figures from the versioned feature dataset.

## Default Deterministic Rules

- **Negative Cumulative Cash Flow** (`NEGATIVE_NET_CASH_FLOW`): Triggered when total recorded expenses exceed income across the analyzed window (+35 points).
- **Volatile Cash Flow** (`VOLATILE_CASH_FLOW`): Triggered when the share of positive cash-flow months falls below the configured threshold (default 50%; +25 points).
- **High Debt-to-Income Ratio** (`HIGH_DEBT_TO_INCOME`): Triggered when outstanding loan principal relative to recorded income exceeds the threshold (default 60%).

## Risk Bands (Default Thresholds)

- **Low Risk**: Score below 35
- **Medium Risk**: Score 35 to 69
- **High Risk**: Score 70 to 100

## Confidence & Time Windows

Recommendations include an explicit evidence line, confidence level (`low` / `medium` / `high` based on history depth), and suggested review horizon (e.g., next 30-90 days).
""",
    ),
    KnowledgeArticle(
        id="risk-human-review",
        title="Responsible Credit Review & Advisory Boundaries",
        category=KnowledgeCategory.RISK_MANAGEMENT,
        summary="Why GramCred AI and risk outputs are decision support only, never automated lending approvals or rejections.",
        tags=("governance", "human review", "advisory", "ethics", "lending", "ai safety"),
        related_ids=("risk-score-methodology", "ent-rbac-roles"),
        body_markdown="""## Advisory Decision Support Only

GramCred's risk scores, forecasts, and AI Assistant explanations are **decision support tools**. They must never be used as automatic lending decisions without qualified human review.

## Reviewer Checklist

Before acting on a Medium or High risk flag:

1. **Verify the ledger**: Check for unrecorded sales, misclassified transfers, or duplicate expenses.
2. **Check seasonality**: Rural and agricultural enterprises often have cyclical cash-flow dips before harvest.
3. **Inspect supporting documents**: Review encrypted vault records (receipts, loan agreements, registration certificates).
4. **Assess data coverage**: A score built from 1-2 months of data carries low confidence.
5. **Document your decision**: Record context and rationale outside or within enterprise notes so revision history stays complete.
""",
    ),
    # ── Enterprise Management ────────────────────────────────────────────
    KnowledgeArticle(
        id="ent-lifecycle-history",
        title="Managing Enterprise Profiles, Versions, and Soft Archival",
        category=KnowledgeCategory.ENTERPRISE_MANAGEMENT,
        summary="How enterprise codes, optimistic concurrency versioning, immutable revision snapshots, and safe archival work.",
        tags=("enterprise", "profile", "version", "revision", "archive", "concurrency", "history"),
        related_ids=("ent-rbac-roles", "tut-first-enterprise"),
        body_markdown="""## Enterprise Profiles

Each enterprise represents a distinct rural business or borrower unit with a unique uppercase **code**, name, sector, location (village/district/state/country), owner details, and notes.

## Optimistic Concurrency & Revisions

- Every update increments the enterprise `version` counter.
- A full immutable snapshot is written to `enterprise_revisions` (protected by append-only SQLite triggers).
- If two updates target stale versions, GramCred raises a **version conflict error** rather than silently overwriting data.

## Soft Archival (No Hard Deletes)

- Archiving an enterprise changes its status to `archived` and records `archived_at`.
- Linked financial transactions, documents, forecasts, and risk assessments remain preserved for auditing.
- Authorized users can **restore** an archived enterprise to `active` status at any time.

## Enterprise Data Isolation

Financial summaries, forecasts, risk assessments, document vaults, and AI Assistant context are always scoped to the selected enterprise ID so records from one enterprise do not bleed into another.
""",
    ),
    KnowledgeArticle(
        id="ent-rbac-roles",
        title="Roles, Permissions, and Access Control (RBAC)",
        category=KnowledgeCategory.ENTERPRISE_MANAGEMENT,
        summary="Complete reference of GramCred's 7 built-in roles and how permissions gate financials, forecasting, risk, reports, and AI context.",
        tags=("rbac", "roles", "permissions", "security", "owner", "analyst", "auditor", "field officer"),
        related_ids=("ent-lifecycle-history", "help-security-encryption"),
        body_markdown="""## Built-In Roles

GramCred enforces fine-grained Role-Based Access Control (RBAC) across every application service:

- **Owner**: Full workspace control including user, role, device, settings, backup, and data permissions.
- **Administrator**: All operational permissions except workspace ownership transfer/management.
- **Manager**: Enterprise CRUD/assign, full financials & corrections, forecasts, risk read, reports/export, and audit read.
- **Field Officer**: Create/update enterprises, record/import financials, view forecasts/risk/reports.
- **Analyst**: Read enterprises/financials, run forecasts, configure/read risk, export reports.
- **Enterprise User**: Read enterprise/financials/forecasts/risk/reports and record financial entries.
- **Read-Only Auditor**: Read-only access to enterprises, financials, forecasts, risk, reports, and audit logs.

## How RBAC Protects the AI Assistant

When you ask the AI Assistant about a specific data scope, it verifies your role's permissions **before** reading any record:

- Financial summary scope requires `financial:read`.
- Forecast scope requires `forecast:read`.
- Risk scope requires `risk:read`.
- Report scope requires `report:read`.
- Enterprise scope requires `enterprise:read`.
- General knowledge questions require no sensitive data access.

Denied requests are logged in the append-only audit trail (`auth.access_denied`).
""",
    ),
    # ── Application Tutorials ────────────────────────────────────────────
    KnowledgeArticle(
        id="tut-first-enterprise",
        title="Quick-Start Guide: From First Run to Risk Report",
        category=KnowledgeCategory.TUTORIALS,
        summary="Step-by-step walkthrough for setting up encryption, creating your first enterprise, posting transactions, forecasting, and generating reports.",
        tags=("tutorial", "getting started", "quickstart", "workflow", "setup", "onboarding"),
        related_ids=("fin-immutable-ledger", "tut-backups-recovery"),
        body_markdown="""## Step 1: Secure First Run

On initial launch, GramCred generates a 256-bit Root Key protected by Windows DPAPI and presents a **Recovery Key**. Save this Recovery Key in a safe offline location and acknowledge the prompt before proceeding. Then create your **Owner** account.

## Step 2: Create an Enterprise

1. Open **Enterprises** from the sidebar.
2. Click **Add Enterprise**.
3. Enter a unique code (e.g., `ENT-001`), name, sector, and location details.

## Step 3: Add an Account & Record Transactions

1. Open **Financials** and select your enterprise.
2. Create an account (e.g., `Main Cash`, type `Cash`).
3. Use **Record Transaction** or **Import CSV** to add income and expense entries.

## Step 4: Forecast & Assess Risk

1. Open **Forecasting** to build a feature dataset and run the Moving Average baseline forecast.
2. Open **Risk** to evaluate deterministic risk rules and review the factor breakdown.

## Step 5: Export Reproducible Reports

Open **Reports**, click **Generate Snapshot**, and export to **CSV** or **JSON**. Every report includes a SHA-256 content hash for verification.
""",
    ),
    KnowledgeArticle(
        id="tut-backups-recovery",
        title="Creating and Verifying Encrypted Local Backups",
        category=KnowledgeCategory.TUTORIALS,
        summary="How GramCred creates authenticated GCENC001 backups, verifies checksums, and safely restores data without losing existing state.",
        tags=("backup", "restore", "gcenc001", "recovery", "sha256", "admin", "encryption"),
        related_ids=("help-security-encryption", "help-troubleshooting-common"),
        body_markdown="""## Encrypted Backup Format

All local backups are encrypted in memory before touching disk using GramCred's authenticated **`GCENC001` AES-256-GCM** container format (`.gcbackup`) with a domain-separated backup sub-key derived via `HKDF-SHA256`.

## Creating a Backup

1. Open **Administration** (requires `backup:manage` permission).
2. Click **Create Encrypted Backup**.
3. GramCred checkpoints the database, encrypts it using the active key, computes its SHA-256 checksum, and records metadata in the `backups` table.

## Restoring Safely

Before replacing the active database during a restore, GramCred:

- Verifies the backup file's SHA-256 checksum and AEAD authentication tag.
- Takes a **safety backup** of the current database so you can roll back if needed.
- Runs `PRAGMA integrity_check` and foreign-key verification after restoration.

## Keeping Your Recovery Key Safe

Backups remain encrypted with your keyring's Root Key. Keep a copy of your **Recovery Key** stored separately from your PC (e.g., printed or in an offline password vault).
""",
    ),
    # ── Help & Troubleshooting ───────────────────────────────────────────
    KnowledgeArticle(
        id="help-security-encryption",
        title="Data-at-Rest Encryption, DPAPI, and Recovery Keys",
        category=KnowledgeCategory.HELP_TROUBLESHOOTING,
        summary="How GramCred protects databases, backups, documents, and sync payloads — and what happens if your Windows profile changes.",
        tags=("encryption", "dpapi", "recovery key", "aes-256-gcm", "hkdf", "argon2id", "privacy", "security"),
        related_ids=("tut-backups-recovery", "help-troubleshooting-common"),
        body_markdown="""## Key Hierarchy

GramCred keeps encryption keys **outside** the SQLite database inside `keys/keyring.json`:

- A random 256-bit **Root Key** encrypts nothing directly.
- It is wrapped twice independently:
  1. **Windows DPAPI** (`dpapi_slot`) — automatic unlock on your Windows user profile.
  2. **Recovery Key** (`recovery_slot`) — Argon2id + AES-256-GCM unlock if your Windows profile is lost or moved.
- Domain-separated sub-keys (`db`, `backup`, `vault`, `sync`) are derived using `HKDF-SHA256`.

## What Is Encrypted at Rest

- **Database**: `gramcred.db.enc` (`GCENC001` chunked AES-256-GCM).
- **Backups**: `*.gcbackup` (`GCENC001` chunked AES-256-GCM).
- **Document Vault**: Encrypted in memory with `AES-256-GCM` + `doc:<storage_key>` AAD before atomic write.
- **Sync Outbox**: Payloads encrypted with `AES-256-GCM` + AAD.

## Password Changes & Encryption

Changing a user login password does **not** destroy access to encrypted data, because the Root Key is completely decoupled from individual user passwords.

## Critical Limitation

If **both** your Windows user DPAPI profile **and** your Recovery Key are permanently lost, encrypted data cannot be recovered by design.
""",
    ),
    KnowledgeArticle(
        id="help-troubleshooting-common",
        title="Troubleshooting Common Issues & AI Provider Status",
        category=KnowledgeCategory.HELP_TROUBLESHOOTING,
        summary="Quick fixes for login throttling, permission errors, missing AI model runtimes, invalid CSV rows, and encrypted startup issues.",
        tags=("troubleshooting", "error", "throttled", "permission denied", "ai unavailable", "offline", "help"),
        related_ids=("ent-rbac-roles", "help-security-encryption"),
        body_markdown="""## Account Temporarily Throttled

Repeated failed sign-in attempts trigger progressive throttling on the account and device. Wait until the retry timer expires and verify your username/password carefully.

## "Permission Denied" Messages

Each action checks your role's RBAC permissions (see **Roles, Permissions, and Access Control**). Ask an Owner or Administrator to verify your assigned role if a required screen or AI context scope is blocked.

## AI Assistant Shows "No Generative LLM Configured"

GramCred ships with an **Offline Grounded Explainer (Rule-Based)** that works 100% offline using your authorized GramCred records and local Knowledge Center articles.

- It does **not** fabricate numbers or send financial data over the internet.
- Local generative models (e.g., Ollama / llama.cpp) and external cloud AI providers are modular slots that remain marked **Unavailable** or **Requires Consent** until explicitly configured and approved by the user.

## Record Transaction Will Not Save

- Ensure an active **enterprise** and **account** are selected.
- Use a strictly positive decimal amount (e.g., `500.00`, not `-50` or `abc`).
- Use ISO date format `YYYY-MM-DD`.
- Check the warning dialog — GramCred preserves your entered values when validation fails.

## Exporting Diagnostics

Administrators can inspect application health, database schema version, integrity status, and backup status inside **Administration** without exposing encryption keys or raw financial records.
""",
    ),
)

__all__ = ["KNOWLEDGE_ARTICLES"]
