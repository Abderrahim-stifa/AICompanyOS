"""Real SQLite tests for transactional schema migrations."""
import sqlite3

import pytest

from core.database import Database
from core.migrations import MigrationError, apply_migrations


def test_migrations_apply_once_and_record_checksum(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_create_items.sql").write_text(
        "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);\n",
        encoding="utf-8",
    )
    conn = sqlite3.connect(":memory:")
    try:
        assert apply_migrations(conn, migrations) == ["001_create_items.sql"]
        conn.execute("INSERT INTO items(name) VALUES ('preserved')")
        conn.commit()

        assert apply_migrations(conn, migrations) == []
        assert conn.execute("SELECT name FROM items").fetchone()[0] == "preserved"
        assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 1
    finally:
        conn.close()


def test_failed_migration_rolls_back_ddl_and_version_record(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_broken.sql").write_text(
        "CREATE TABLE should_rollback (id INTEGER);\n"
        "THIS IS NOT VALID SQL;\n",
        encoding="utf-8",
    )
    conn = sqlite3.connect(":memory:")
    try:
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(conn, migrations)
        assert conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='should_rollback'"
        ).fetchone() is None
        assert conn.execute(
            "SELECT version FROM schema_migrations"
        ).fetchall() == []
    finally:
        conn.close()


def test_applied_migration_checksum_cannot_be_changed(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    migration = migrations / "001_create_items.sql"
    migration.write_text("CREATE TABLE items (id INTEGER);\n", encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        apply_migrations(conn, migrations)
        migration.write_text("CREATE TABLE items (id INTEGER, label TEXT);\n", encoding="utf-8")
        with pytest.raises(MigrationError, match="was modified"):
            apply_migrations(conn, migrations)
    finally:
        conn.close()


def test_database_init_preserves_existing_rows_and_applies_versioned_indexes(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    database = Database(str(path))
    database.init()
    client = database.add_client(
        {"name": "Legacy client", "email": "legacy@example.test", "phone": "0600000000"}
    )

    # Re-running init simulates an application upgrade/restart on an existing DB.
    database.init()

    with database.connect() as conn:
        saved = conn.execute(
            "SELECT name, email FROM clients WHERE id = ?", (client["id"],)
        ).fetchone()
        versions = conn.execute("SELECT version FROM schema_migrations").fetchall()
        indexes = {
            row["name"] for row in conn.execute("PRAGMA index_list(activity_logs)")
        }

    assert tuple(saved) == ("Legacy client", "legacy@example.test")
    assert [row["version"] for row in versions] == ["0001_add_query_indexes.sql"]
    assert "idx_activity_logs_entity_created" in indexes


def test_migrations_require_existing_application_schema(tmp_path):
    # The runner intentionally augments the established application schema;
    # it must not invent a parallel/partial clients/projects schema.
    conn = sqlite3.connect(":memory:")
    try:
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(conn, Database.__module__ and (
                __import__("pathlib").Path(__file__).resolve().parents[1] / "migrations"
            ))
    finally:
        conn.close()
