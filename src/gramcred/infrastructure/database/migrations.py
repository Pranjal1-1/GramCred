"""Versioned, atomic SQLite schema migrations and integrity checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import structlog

if TYPE_CHECKING:
    import sqlite3

logger = structlog.get_logger("gramcred.database.migrations")


@dataclass(frozen=True)
class Migration:
    """Single sequential database schema migration."""

    version: int
    description: str
    up_statements: tuple[str, ...]
    down_statements: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntegrityReport:
    """Result of running SQLite structural and foreign-key checks."""

    ok: bool
    integrity_messages: tuple[str, ...]
    foreign_key_violations: int


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=1,
        description="Initial schema — schema version tracking",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version     INTEGER PRIMARY KEY,
                applied_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
                description TEXT NOT NULL
            )
            """,
        ),
        down_statements=(),
    ),
    Migration(
        version=2,
        description="Stage 3 persistence — system_settings, append-only audit_events, backups",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS system_settings (
                key         TEXT PRIMARY KEY,
                value       TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                updated_at  TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                id            TEXT PRIMARY KEY,
                event_type    TEXT NOT NULL,
                actor         TEXT NOT NULL,
                entity_type   TEXT NOT NULL DEFAULT '',
                entity_id     TEXT NOT NULL DEFAULT '',
                summary       TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at    TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_audit_events_created_at
                ON audit_events (created_at DESC)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_audit_events_event_type
                ON audit_events (event_type)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_audit_events_entity
                ON audit_events (entity_type, entity_id)
            """,
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_update
            BEFORE UPDATE ON audit_events
            BEGIN
                SELECT RAISE(ABORT, 'audit_events is append-only');
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS trg_audit_events_no_delete
            BEFORE DELETE ON audit_events
            BEGIN
                SELECT RAISE(ABORT, 'audit_events is append-only');
            END
            """,
            """
            CREATE TABLE IF NOT EXISTS backups (
                id             TEXT PRIMARY KEY,
                file_path      TEXT NOT NULL,
                sha256         TEXT NOT NULL,
                size_bytes     INTEGER NOT NULL,
                schema_version INTEGER NOT NULL,
                encrypted      INTEGER NOT NULL DEFAULT 0,
                verified       INTEGER NOT NULL DEFAULT 0,
                note           TEXT NOT NULL DEFAULT '',
                created_at     TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_backups_created_at
                ON backups (created_at DESC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_backups_created_at",
            "DROP TABLE IF EXISTS backups",
            "DROP TRIGGER IF EXISTS trg_audit_events_no_delete",
            "DROP TRIGGER IF EXISTS trg_audit_events_no_update",
            "DROP INDEX IF EXISTS idx_audit_events_entity",
            "DROP INDEX IF EXISTS idx_audit_events_event_type",
            "DROP INDEX IF EXISTS idx_audit_events_created_at",
            "DROP TABLE IF EXISTS audit_events",
            "DROP TABLE IF EXISTS system_settings",
        ),
    ),
    Migration(
        version=3,
        description="Stage 4 identity — users, roles, devices, hashed sessions, login attempts",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS users (
                id             TEXT PRIMARY KEY,
                username       TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name   TEXT NOT NULL,
                email          TEXT NOT NULL DEFAULT '',
                password_hash  TEXT NOT NULL,
                is_active      INTEGER NOT NULL DEFAULT 1,
                mfa_enabled    INTEGER NOT NULL DEFAULT 0,
                mfa_secret_ref TEXT NOT NULL DEFAULT '',
                created_at     TEXT NOT NULL,
                updated_at     TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS user_roles (
                user_id     TEXT NOT NULL,
                role        TEXT NOT NULL,
                assigned_at TEXT NOT NULL,
                PRIMARY KEY (user_id, role),
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS devices (
                id             TEXT PRIMARY KEY,
                name           TEXT NOT NULL,
                public_key_pem TEXT NOT NULL,
                key_algorithm  TEXT NOT NULL DEFAULT 'Ed25519',
                is_trusted     INTEGER NOT NULL DEFAULT 1,
                revoked_at     TEXT,
                last_seen_at   TEXT NOT NULL,
                created_at     TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id                 TEXT PRIMARY KEY,
                user_id            TEXT NOT NULL,
                device_id          TEXT NOT NULL,
                token_hash         TEXT NOT NULL UNIQUE,
                refresh_token_hash TEXT NOT NULL UNIQUE,
                expires_at         TEXT NOT NULL,
                refresh_expires_at TEXT NOT NULL,
                revoked_at         TEXT,
                created_at         TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (device_id) REFERENCES devices (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_user_id
                ON sessions (user_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_device_id
                ON sessions (device_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_sessions_expires_at
                ON sessions (expires_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS login_attempts (
                id           TEXT PRIMARY KEY,
                username     TEXT NOT NULL COLLATE NOCASE,
                device_id    TEXT NOT NULL,
                succeeded    INTEGER NOT NULL,
                attempted_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_login_attempts_user_time
                ON login_attempts (username, attempted_at DESC)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_login_attempts_device_time
                ON login_attempts (device_id, attempted_at DESC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_login_attempts_device_time",
            "DROP INDEX IF EXISTS idx_login_attempts_user_time",
            "DROP TABLE IF EXISTS login_attempts",
            "DROP INDEX IF EXISTS idx_sessions_expires_at",
            "DROP INDEX IF EXISTS idx_sessions_device_id",
            "DROP INDEX IF EXISTS idx_sessions_user_id",
            "DROP TABLE IF EXISTS sessions",
            "DROP TABLE IF EXISTS devices",
            "DROP TABLE IF EXISTS user_roles",
            "DROP TABLE IF EXISTS users",
        ),
    ),
    Migration(
        version=4,
        description="Stage 5 enterprise management — enterprises, revisions, assignments, documents",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS enterprises (
                id          TEXT PRIMARY KEY,
                code        TEXT NOT NULL UNIQUE COLLATE NOCASE,
                name        TEXT NOT NULL,
                sector      TEXT NOT NULL DEFAULT '',
                village     TEXT NOT NULL DEFAULT '',
                district    TEXT NOT NULL DEFAULT '',
                state       TEXT NOT NULL DEFAULT '',
                country     TEXT NOT NULL DEFAULT 'India',
                owner_name  TEXT NOT NULL DEFAULT '',
                phone       TEXT NOT NULL DEFAULT '',
                notes       TEXT NOT NULL DEFAULT '',
                status      TEXT NOT NULL DEFAULT 'active',
                version     INTEGER NOT NULL DEFAULT 1,
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL,
                archived_at TEXT
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_enterprises_status
                ON enterprises (status)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_enterprises_sector
                ON enterprises (sector)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_enterprises_name
                ON enterprises (name COLLATE NOCASE)
            """,
            """
            CREATE TABLE IF NOT EXISTS enterprise_revisions (
                id            TEXT PRIMARY KEY,
                enterprise_id TEXT NOT NULL,
                version       INTEGER NOT NULL,
                change_type   TEXT NOT NULL,
                changed_by    TEXT NOT NULL,
                summary       TEXT NOT NULL,
                snapshot_json TEXT NOT NULL,
                created_at    TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE,
                UNIQUE (enterprise_id, version)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_enterprise_revisions_ent_ver
                ON enterprise_revisions (enterprise_id, version DESC)
            """,
            """
            CREATE TRIGGER IF NOT EXISTS trg_enterprise_revisions_no_update
            BEFORE UPDATE ON enterprise_revisions
            BEGIN
                SELECT RAISE(ABORT, 'enterprise_revisions is append-only');
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS trg_enterprise_revisions_no_delete
            BEFORE DELETE ON enterprise_revisions
            BEGIN
                SELECT RAISE(ABORT, 'enterprise_revisions is append-only');
            END
            """,
            """
            CREATE TABLE IF NOT EXISTS officer_assignments (
                id            TEXT PRIMARY KEY,
                enterprise_id TEXT NOT NULL,
                user_id       TEXT NOT NULL,
                role_label    TEXT NOT NULL DEFAULT 'Field Officer',
                assigned_by   TEXT NOT NULL,
                assigned_at   TEXT NOT NULL,
                unassigned_at TEXT,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_officer_assignments_ent_active
                ON officer_assignments (enterprise_id, unassigned_at)
            """,
            """
            CREATE TABLE IF NOT EXISTS documents (
                id            TEXT PRIMARY KEY,
                enterprise_id TEXT NOT NULL,
                filename      TEXT NOT NULL,
                mime_type     TEXT NOT NULL,
                size_bytes    INTEGER NOT NULL,
                sha256        TEXT NOT NULL,
                storage_key   TEXT NOT NULL UNIQUE,
                encrypted     INTEGER NOT NULL DEFAULT 0,
                uploaded_by   TEXT NOT NULL,
                created_at    TEXT NOT NULL,
                archived_at   TEXT,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_documents_enterprise
                ON documents (enterprise_id, created_at DESC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_documents_enterprise",
            "DROP TABLE IF EXISTS documents",
            "DROP INDEX IF EXISTS idx_officer_assignments_ent_active",
            "DROP TABLE IF EXISTS officer_assignments",
            "DROP TRIGGER IF EXISTS trg_enterprise_revisions_no_delete",
            "DROP TRIGGER IF EXISTS trg_enterprise_revisions_no_update",
            "DROP INDEX IF EXISTS idx_enterprise_revisions_ent_ver",
            "DROP TABLE IF EXISTS enterprise_revisions",
            "DROP INDEX IF EXISTS idx_enterprises_name",
            "DROP INDEX IF EXISTS idx_enterprises_sector",
            "DROP INDEX IF EXISTS idx_enterprises_status",
            "DROP TABLE IF EXISTS enterprises",
        ),
    ),
    Migration(
        version=5,
        description="Stage 6 financials — accounts, append-only transactions, loans, imports",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS financial_accounts (
                id                    TEXT PRIMARY KEY,
                enterprise_id         TEXT NOT NULL,
                name                  TEXT NOT NULL,
                account_type          TEXT NOT NULL,
                currency              TEXT NOT NULL DEFAULT 'INR',
                opening_balance_minor INTEGER NOT NULL DEFAULT 0,
                is_active             INTEGER NOT NULL DEFAULT 1,
                created_at            TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_financial_accounts_ent
                ON financial_accounts (enterprise_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id                      TEXT PRIMARY KEY,
                enterprise_id           TEXT NOT NULL,
                account_id              TEXT NOT NULL,
                counterparty_account_id TEXT,
                tx_type                 TEXT NOT NULL,
                amount_minor            INTEGER NOT NULL,
                currency                TEXT NOT NULL DEFAULT 'INR',
                occurred_on             TEXT NOT NULL,
                description             TEXT NOT NULL DEFAULT '',
                category                TEXT NOT NULL DEFAULT '',
                reference               TEXT NOT NULL DEFAULT '',
                idempotency_key         TEXT NOT NULL DEFAULT '',
                reversal_of_id          TEXT,
                metadata_json           TEXT NOT NULL DEFAULT '{}',
                created_by              TEXT NOT NULL,
                created_at              TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE,
                FOREIGN KEY (account_id) REFERENCES financial_accounts (id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_transactions_ent_date
                ON transactions (enterprise_id, occurred_on DESC, created_at DESC)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_transactions_account
                ON transactions (account_id)
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_transactions_reversal_of
                ON transactions (reversal_of_id)
            """,
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_idempotency
                ON transactions (idempotency_key)
                WHERE idempotency_key != ''
            """,
            """
            CREATE TRIGGER IF NOT EXISTS trg_transactions_no_update
            BEFORE UPDATE ON transactions
            BEGIN
                SELECT RAISE(ABORT, 'transactions ledger is append-only');
            END
            """,
            """
            CREATE TRIGGER IF NOT EXISTS trg_transactions_no_delete
            BEFORE DELETE ON transactions
            BEGIN
                SELECT RAISE(ABORT, 'transactions ledger is append-only');
            END
            """,
            """
            CREATE TABLE IF NOT EXISTS loans (
                id                       TEXT PRIMARY KEY,
                enterprise_id            TEXT NOT NULL,
                account_id               TEXT NOT NULL,
                lender_name              TEXT NOT NULL,
                principal_minor          INTEGER NOT NULL,
                annual_interest_rate_bps INTEGER NOT NULL,
                currency                 TEXT NOT NULL DEFAULT 'INR',
                disbursed_on             TEXT NOT NULL,
                due_on                   TEXT NOT NULL,
                status                   TEXT NOT NULL DEFAULT 'active',
                created_at               TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE,
                FOREIGN KEY (account_id) REFERENCES financial_accounts (id)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_loans_enterprise
                ON loans (enterprise_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS import_jobs (
                id              TEXT PRIMARY KEY,
                enterprise_id   TEXT NOT NULL,
                source_name     TEXT NOT NULL,
                total_rows      INTEGER NOT NULL,
                imported_count  INTEGER NOT NULL,
                duplicate_count INTEGER NOT NULL,
                invalid_count   INTEGER NOT NULL,
                imported_by     TEXT NOT NULL,
                created_at      TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS import_rows (
                id           TEXT PRIMARY KEY,
                job_id       TEXT NOT NULL,
                row_number   INTEGER NOT NULL,
                status       TEXT NOT NULL,
                amount_minor INTEGER NOT NULL DEFAULT 0,
                error        TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (job_id) REFERENCES import_jobs (id) ON DELETE CASCADE
            )
            """,
        ),
        down_statements=(
            "DROP TABLE IF EXISTS import_rows",
            "DROP TABLE IF EXISTS import_jobs",
            "DROP INDEX IF EXISTS idx_loans_enterprise",
            "DROP TABLE IF EXISTS loans",
            "DROP TRIGGER IF EXISTS trg_transactions_no_delete",
            "DROP TRIGGER IF EXISTS trg_transactions_no_update",
            "DROP INDEX IF EXISTS idx_transactions_idempotency",
            "DROP INDEX IF EXISTS idx_transactions_reversal_of",
            "DROP INDEX IF EXISTS idx_transactions_account",
            "DROP INDEX IF EXISTS idx_transactions_ent_date",
            "DROP TABLE IF EXISTS transactions",
            "DROP INDEX IF EXISTS idx_financial_accounts_ent",
            "DROP TABLE IF EXISTS financial_accounts",
        ),
    ),
    Migration(
        version=6,
        description="Stage 7 data pipeline — weather, commodity, crop observations and feature datasets",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS weather_observations (
                id           TEXT PRIMARY KEY,
                location_key TEXT NOT NULL,
                observed_on  TEXT NOT NULL,
                rainfall_mm  REAL NOT NULL,
                temp_min_c   REAL NOT NULL,
                temp_max_c   REAL NOT NULL,
                source       TEXT NOT NULL,
                created_at   TEXT NOT NULL,
                UNIQUE (location_key, observed_on, source)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS commodity_observations (
                id                   TEXT PRIMARY KEY,
                commodity            TEXT NOT NULL,
                market               TEXT NOT NULL,
                observed_on          TEXT NOT NULL,
                price_per_unit_minor INTEGER NOT NULL,
                unit                 TEXT NOT NULL,
                currency             TEXT NOT NULL DEFAULT 'INR',
                source               TEXT NOT NULL,
                created_at           TEXT NOT NULL,
                UNIQUE (commodity, market, observed_on, source)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS crop_observations (
                id           TEXT PRIMARY KEY,
                crop         TEXT NOT NULL,
                location_key TEXT NOT NULL,
                season       TEXT NOT NULL,
                observed_on  TEXT NOT NULL,
                yield_index  REAL NOT NULL,
                condition    TEXT NOT NULL,
                source       TEXT NOT NULL,
                created_at   TEXT NOT NULL,
                UNIQUE (crop, location_key, season, observed_on, source)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS feature_datasets (
                id              TEXT PRIMARY KEY,
                enterprise_id   TEXT NOT NULL,
                version_tag     TEXT NOT NULL,
                content_sha256  TEXT NOT NULL,
                row_count       INTEGER NOT NULL,
                period_start    TEXT NOT NULL,
                period_end      TEXT NOT NULL,
                columns_json    TEXT NOT NULL,
                rows_json       TEXT NOT NULL,
                metadata_json   TEXT NOT NULL DEFAULT '{}',
                created_at      TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_feature_datasets_ent
                ON feature_datasets (enterprise_id, created_at DESC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_feature_datasets_ent",
            "DROP TABLE IF EXISTS feature_datasets",
            "DROP TABLE IF EXISTS crop_observations",
            "DROP TABLE IF EXISTS commodity_observations",
            "DROP TABLE IF EXISTS weather_observations",
        ),
    ),
    Migration(
        version=7,
        description="Stage 8 forecasting — forecast runs with provenance and horizon points",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS forecast_runs (
                id                TEXT PRIMARY KEY,
                enterprise_id     TEXT NOT NULL,
                dataset_id        TEXT NOT NULL,
                dataset_sha256    TEXT NOT NULL,
                model_name        TEXT NOT NULL,
                model_version     TEXT NOT NULL,
                horizon_months    INTEGER NOT NULL,
                data_quality_note TEXT NOT NULL DEFAULT '',
                metrics_json      TEXT,
                metadata_json     TEXT NOT NULL DEFAULT '{}',
                created_by        TEXT NOT NULL,
                created_at        TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_forecast_runs_ent
                ON forecast_runs (enterprise_id, created_at DESC)
            """,
            """
            CREATE TABLE IF NOT EXISTS forecasts (
                id                   TEXT PRIMARY KEY,
                run_id               TEXT NOT NULL,
                period               TEXT NOT NULL,
                horizon_step         INTEGER NOT NULL,
                point_estimate_minor INTEGER NOT NULL,
                lower_bound_minor    INTEGER NOT NULL,
                upper_bound_minor    INTEGER NOT NULL,
                FOREIGN KEY (run_id) REFERENCES forecast_runs (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_forecasts_run_step
                ON forecasts (run_id, horizon_step ASC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_forecasts_run_step",
            "DROP TABLE IF EXISTS forecasts",
            "DROP INDEX IF EXISTS idx_forecast_runs_ent",
            "DROP TABLE IF EXISTS forecast_runs",
        ),
    ),
    Migration(
        version=8,
        description="Stage 9 risk — traceable risk assessments with factors and recommendations",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS risk_assessments (
                id                   TEXT PRIMARY KEY,
                enterprise_id        TEXT NOT NULL,
                dataset_id           TEXT NOT NULL,
                score                INTEGER NOT NULL,
                level                TEXT NOT NULL,
                engine_name          TEXT NOT NULL,
                engine_version       TEXT NOT NULL,
                factors_json         TEXT NOT NULL,
                recommendations_json TEXT NOT NULL,
                metadata_json        TEXT NOT NULL DEFAULT '{}',
                created_by           TEXT NOT NULL,
                created_at           TEXT NOT NULL,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_risk_assessments_ent
                ON risk_assessments (enterprise_id, created_at DESC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_risk_assessments_ent",
            "DROP TABLE IF EXISTS risk_assessments",
        ),
    ),
    Migration(
        version=9,
        description="Stage 10 analytics and reporting — reproducible report snapshots",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id             TEXT PRIMARY KEY,
                report_type    TEXT NOT NULL,
                title          TEXT NOT NULL,
                content_sha256 TEXT NOT NULL,
                payload_json   TEXT NOT NULL,
                created_by     TEXT NOT NULL,
                created_at     TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_reports_created_at
                ON reports (created_at DESC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_reports_created_at",
            "DROP TABLE IF EXISTS reports",
        ),
    ),
    Migration(
        version=10,
        description="Stage 11 offline/sync — encrypted sync outbox and conflict log",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS sync_events (
                id             TEXT PRIMARY KEY,
                entity_type    TEXT NOT NULL,
                entity_id      TEXT NOT NULL,
                operation      TEXT NOT NULL,
                version        INTEGER NOT NULL,
                device_id      TEXT NOT NULL,
                payload_enc    TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,
                sync_state     TEXT NOT NULL DEFAULT 'pending',
                attempts       INTEGER NOT NULL DEFAULT 0,
                last_error     TEXT NOT NULL DEFAULT '',
                next_retry_at  TEXT,
                created_at     TEXT NOT NULL,
                synced_at      TEXT
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_sync_events_state
                ON sync_events (sync_state, created_at ASC)
            """,
            """
            CREATE TABLE IF NOT EXISTS sync_conflicts (
                id                  TEXT PRIMARY KEY,
                event_id            TEXT NOT NULL,
                entity_type         TEXT NOT NULL,
                entity_id           TEXT NOT NULL,
                local_payload_enc   TEXT NOT NULL,
                remote_payload_enc  TEXT NOT NULL,
                status              TEXT NOT NULL DEFAULT 'open',
                resolution          TEXT NOT NULL DEFAULT '',
                resolved_by         TEXT NOT NULL DEFAULT '',
                created_at          TEXT NOT NULL,
                resolved_at         TEXT
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_sync_conflicts_status
                ON sync_conflicts (status, created_at DESC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_sync_conflicts_status",
            "DROP TABLE IF EXISTS sync_conflicts",
            "DROP INDEX IF EXISTS idx_sync_events_state",
            "DROP TABLE IF EXISTS sync_events",
        ),
    ),
    Migration(
        version=11,
        description="AI Assistant — user- and enterprise-isolated conversations and messages",
        up_statements=(
            """
            CREATE TABLE IF NOT EXISTS ai_conversations (
                id            TEXT PRIMARY KEY,
                user_id       TEXT NOT NULL,
                enterprise_id TEXT,
                title         TEXT NOT NULL,
                context_scope TEXT NOT NULL DEFAULT 'general',
                created_at    TEXT NOT NULL,
                updated_at    TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
                FOREIGN KEY (enterprise_id) REFERENCES enterprises (id) ON DELETE SET NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ai_conversations_user_ent
                ON ai_conversations (user_id, enterprise_id, updated_at DESC)
            """,
            """
            CREATE TABLE IF NOT EXISTS ai_messages (
                id              TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                enterprise_id   TEXT,
                role            TEXT NOT NULL,
                content         TEXT NOT NULL,
                context_scope   TEXT NOT NULL DEFAULT 'general',
                provider_name   TEXT NOT NULL DEFAULT '',
                model_version   TEXT NOT NULL DEFAULT '',
                is_advisory     INTEGER NOT NULL DEFAULT 0,
                error_code      TEXT NOT NULL DEFAULT '',
                created_at      TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES ai_conversations (id) ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_ai_messages_conversation
                ON ai_messages (conversation_id, created_at ASC)
            """,
        ),
        down_statements=(
            "DROP INDEX IF EXISTS idx_ai_messages_conversation",
            "DROP TABLE IF EXISTS ai_messages",
            "DROP INDEX IF EXISTS idx_ai_conversations_user_ent",
            "DROP TABLE IF EXISTS ai_conversations",
        ),
    ),
)

LATEST_SCHEMA_VERSION = max(m.version for m in MIGRATIONS)


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return the highest applied schema version, or 0 if uninitialized."""
    import sqlite3 as _sqlite3

    try:
        cursor = conn.execute(
            "SELECT version FROM schema_version ORDER BY version DESC LIMIT 1"
        )
        row = cursor.fetchone()
        return int(row[0]) if row else 0
    except _sqlite3.OperationalError:
        return 0


def get_applied_migrations(conn: sqlite3.Connection) -> list[tuple[int, str, str]]:
    """Return ``(version, description, applied_at)`` rows ordered ascending."""
    import sqlite3 as _sqlite3

    try:
        cursor = conn.execute(
            "SELECT version, description, applied_at FROM schema_version ORDER BY version ASC"
        )
        return [(int(row[0]), str(row[1]), str(row[2])) for row in cursor.fetchall()]
    except _sqlite3.OperationalError:
        return []


def apply_migrations(
    conn: sqlite3.Connection,
    *,
    target_version: int | None = None,
    migrations: tuple[Migration, ...] = MIGRATIONS,
) -> int:
    """Apply all pending migrations atomically up to ``target_version``.

    Returns the resulting schema version.
    """
    current = get_schema_version(conn)
    goal = target_version if target_version is not None else max(m.version for m in migrations)

    for migration in sorted(migrations, key=lambda m: m.version):
        if migration.version <= current or migration.version > goal:
            continue

        logger.info(
            "database.migrating",
            from_version=current,
            to_version=migration.version,
            description=migration.description,
        )
        # Execute statements inside an explicit transaction (no executescript
        # implicit commit) so a partial migration rolls back cleanly.
        try:
            conn.execute("BEGIN")
            for statement in migration.up_statements:
                conn.execute(statement)
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, description) VALUES (?, ?)",
                (migration.version, migration.description),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            logger.exception(
                "database.migration_failed",
                version=migration.version,
            )
            raise

        current = migration.version
        logger.info(
            "database.migration_applied",
            version=migration.version,
            description=migration.description,
        )

    return current


def verify_integrity(conn: sqlite3.Connection) -> IntegrityReport:
    """Run SQLite ``integrity_check`` and ``foreign_key_check``."""
    integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
    messages = tuple(str(row[0]) for row in integrity_rows)
    integrity_ok = messages == ("ok",)

    fk_rows = conn.execute("PRAGMA foreign_key_check").fetchall()
    fk_count = len(fk_rows)

    return IntegrityReport(
        ok=integrity_ok and fk_count == 0,
        integrity_messages=messages,
        foreign_key_violations=fk_count,
    )
