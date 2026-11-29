"""Transactional, checksum-verified SQLite migrations with explicit rollback pairs.

Legacy one-way *.sql migrations remain supported for existing installations.
New migrations use NNNN_up.sql and NNNN_down.sql. A rollback is allowed only
when the migration is applied and is the newest applied migration that has a
rollback pair. The caller owns the connection transaction.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class MigrationError(RuntimeError):
    """Raised when a migration is invalid, unsafe, or has checksum drift."""


def _statements(sql: str):
    """Split complete SQLite statements without breaking quoted semicolons."""
    pending = ""
    for line in sql.splitlines():
        pending += line + "\n"
        if sqlite3.complete_statement(pending):
            statement = pending.strip()
            if statement:
                yield statement
            pending = ""
    if pending.strip():
        raise MigrationError("migration contains an incomplete SQL statement")


def _run_sql(conn: sqlite3.Connection, sql: str, version: str) -> None:
    statements = list(_statements(sql))
    if not statements:
        raise MigrationError(f"migration {version} is empty")
    for statement in statements:
        conn.execute(statement)


def _migration_files(directory: Path):
    """Yield (version, up_path) in lexical order; ignore down files."""
    paired = {p.name[:-7]: p for p in directory.glob("*_up.sql")}
    legacy = {
        p.name: p for p in directory.glob("*.sql")
        if not p.name.endswith(("_up.sql", "_down.sql"))
    }
    entries = {**legacy, **paired}
    return sorted(entries.items(), key=lambda item: item[0])


def apply_migrations(
    conn: sqlite3.Connection,
    migrations_dir: str | Path | None = None,
) -> list[str]:
    """Apply pending migrations atomically; checksums make applied SQL immutable."""
    directory = Path(migrations_dir) if migrations_dir is not None else DEFAULT_MIGRATIONS_DIR
    if not directory.is_dir():
        raise MigrationError(f"migrations directory does not exist: {directory}")

    conn.execute(
        """CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            checksum TEXT NOT NULL,
            applied_at TEXT NOT NULL DEFAULT (datetime('now'))
        )"""
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(schema_migrations)")}
    if not {"version", "checksum", "applied_at"}.issubset(columns):
        raise MigrationError("schema_migrations has an unsupported legacy structure")

    applied = {
        row[0]: row[1]
        for row in conn.execute("SELECT version, checksum FROM schema_migrations")
    }
    completed = []
    for version, up_path in _migration_files(directory):
        sql = up_path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
        if version in applied:
            if applied[version] != checksum:
                raise MigrationError(
                    f"applied migration {version} was modified; add a new migration instead"
                )
            continue
        savepoint = "aicos_migration"
        conn.execute(f"SAVEPOINT {savepoint}")
        try:
            _run_sql(conn, sql, version)
            conn.execute(
                "INSERT INTO schema_migrations (version, checksum) VALUES (?, ?)",
                (version, checksum),
            )
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
            completed.append(version)
        except Exception:
            conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            conn.execute(f"RELEASE SAVEPOINT {savepoint}")
            raise
    return completed


def rollback_migration(
    conn: sqlite3.Connection,
    version: str,
    migrations_dir: str | Path | None = None,
) -> None:
    """Rollback the newest applied paired migration atomically.

    No implicit commit is performed. If the caller later rolls back its
    transaction, both the down SQL and schema_migrations deletion are undone.
    Legacy one-way migrations intentionally cannot be rolled back.
    """
    directory = Path(migrations_dir) if migrations_dir is not None else DEFAULT_MIGRATIONS_DIR
    if not directory.is_dir():
        raise MigrationError(f"migrations directory does not exist: {directory}")
    up_path = directory / f"{version}_up.sql"
    down_path = directory / f"{version}_down.sql"
    if not up_path.is_file() or not down_path.is_file():
        raise MigrationError(f"migration {version} has no complete up/down pair")

    row = conn.execute(
        "SELECT checksum FROM schema_migrations WHERE version = ?", (version,)
    ).fetchone()
    if row is None:
        raise MigrationError(f"migration {version} is not applied")
    up_sql = up_path.read_text(encoding="utf-8")
    expected = hashlib.sha256(up_sql.encode("utf-8")).hexdigest()
    if row[0] != expected:
        raise MigrationError(f"applied migration {version} checksum does not match")

    applied_versions = [
        item[0] for item in conn.execute("SELECT version FROM schema_migrations")
    ]
    paired_applied = [
        item for item in applied_versions
        if (directory / f"{item}_down.sql").is_file()
    ]
    if paired_applied and version != max(paired_applied):
        raise MigrationError("rollback must proceed in reverse migration order")

    savepoint = "aicos_rollback"
    conn.execute(f"SAVEPOINT {savepoint}")
    try:
        _run_sql(conn, down_path.read_text(encoding="utf-8"), f"{version} down")
        conn.execute("DELETE FROM schema_migrations WHERE version = ?", (version,))
        conn.execute(f"RELEASE SAVEPOINT {savepoint}")
    except Exception:
        conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
        conn.execute(f"RELEASE SAVEPOINT {savepoint}")
        raise
