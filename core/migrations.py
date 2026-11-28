"""Transactional, checksum-verified SQLite migrations.

The existing application schema remains the compatibility baseline. Database.init()
creates/upgrades that schema additively, then this runner applies only subsequent
versioned SQL changes. Each migration is atomic; sqlite3.executescript() is avoided
because it may implicitly commit an open transaction.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class MigrationError(RuntimeError):
    """Raised when a migration is invalid or previously-applied SQL was changed."""


def _statements(sql: str):
    """Yield complete SQLite statements without splitting semicolons in strings."""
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


def apply_migrations(
    conn: sqlite3.Connection,
    migrations_dir: str | Path | None = None,
) -> list[str]:
    """Apply unapplied *.sql files in lexical order using one savepoint per file.

    The caller owns the connection and its outer transaction. Applied migration
    checksums are immutable; changing an already-applied file fails closed.
    """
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
        row["version"]: row["checksum"]
        for row in conn.execute(
            "SELECT version, checksum FROM schema_migrations"
        ).fetchall()
    }
    completed: list[str] = []

    for path in sorted(directory.glob("*.sql")):
        version = path.name
        sql = path.read_text(encoding="utf-8")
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
            statements = list(_statements(sql))
            if not statements:
                raise MigrationError(f"migration {version} is empty")
            for statement in statements:
                conn.execute(statement)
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
