"""Real SQLite tests for transactional schema migrations and rollback."""
import sqlite3
from pathlib import Path

import pytest

from core.database import Database
from core.migrations import MigrationError, apply_migrations, rollback_migration


def test_migrations_apply_once_and_record_checksum(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_up.sql").write_text("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);\n", encoding="utf-8")
    (migrations / "001_down.sql").write_text("DROP TABLE items;\n", encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        assert apply_migrations(conn, migrations) == ["001"]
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
    (migrations / "001_up.sql").write_text("CREATE TABLE should_rollback (id INTEGER);\nTHIS IS NOT VALID SQL;\n", encoding="utf-8")
    (migrations / "001_down.sql").write_text("DROP TABLE should_rollback;", encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(conn, migrations)
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='should_rollback'").fetchone() is None
        assert conn.execute("SELECT version FROM schema_migrations").fetchall() == []
    finally:
        conn.close()


def test_applied_migration_checksum_cannot_be_changed(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    migration = migrations / "001_up.sql"
    migration.write_text("CREATE TABLE items (id INTEGER);\n", encoding="utf-8")
    (migrations / "001_down.sql").write_text("DROP TABLE items;", encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        apply_migrations(conn, migrations)
        migration.write_text("CREATE TABLE items (id INTEGER, label TEXT);\n", encoding="utf-8")
        with pytest.raises(MigrationError, match="was modified"):
            apply_migrations(conn, migrations)
    finally:
        conn.close()


def test_rollback_removes_only_latest_migration_and_can_be_reapplied(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_up.sql").write_text("CREATE TABLE items (id INTEGER);", encoding="utf-8")
    (migrations / "001_down.sql").write_text("DROP TABLE items;", encoding="utf-8")
    (migrations / "002_up.sql").write_text("CREATE INDEX idx_items_id ON items(id);", encoding="utf-8")
    (migrations / "002_down.sql").write_text("DROP INDEX idx_items_id;", encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        apply_migrations(conn, migrations)
        rollback_migration(conn, "002", migrations)
        assert conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall() == [("001",)]
        assert "idx_items_id" not in {row[1] for row in conn.execute("PRAGMA index_list(items)")}
        assert apply_migrations(conn, migrations) == ["002"]
    finally:
        conn.close()


def test_rollback_failure_is_atomic(tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "001_up.sql").write_text("CREATE TABLE items (id INTEGER);", encoding="utf-8")
    (migrations / "001_down.sql").write_text("DROP TABLE items;\nTHIS IS INVALID SQL;", encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        apply_migrations(conn, migrations)
        with pytest.raises(sqlite3.OperationalError):
            rollback_migration(conn, "001", migrations)
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='items'").fetchone()
        assert conn.execute("SELECT version FROM schema_migrations").fetchone() == ("001",)
    finally:
        conn.close()


def test_database_init_preserves_existing_rows_and_applies_versioned_indexes(tmp_path):
    path = tmp_path / "legacy.sqlite3"
    database = Database(str(path))
    database.init()
    client = database.add_client({"name": "Legacy client", "email": "legacy@example.test", "phone": "0600000000"})
    database.init()
    with database.connect() as conn:
        saved = conn.execute("SELECT name, email FROM clients WHERE id = ?", (client["id"],)).fetchone()
        versions = conn.execute("SELECT version FROM schema_migrations").fetchall()
        indexes = {row["name"] for row in conn.execute("PRAGMA index_list(clients)")}
    assert tuple(saved) == ("Legacy client", "legacy@example.test")
    assert [row["version"] for row in versions] == ["0001_add_query_indexes.sql", "0002", "0003"]
    with database.connect() as conn:
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"users", "roles", "permissions", "role_permissions", "user_sessions", "login_throttles"}.issubset(tables)
    assert "idx_clients_name" in indexes


def test_migrations_require_existing_application_schema(tmp_path):
    conn = sqlite3.connect(":memory:")
    try:
        with pytest.raises(sqlite3.OperationalError):
            apply_migrations(conn, Path(__file__).resolve().parents[1] / "migrations")
    finally:
        conn.close()


def test_v060_identity_migration_rolls_back_without_touching_business_data(tmp_path):
    database = Database(str(tmp_path / "rollback.sqlite3"))
    database.init()
    client = database.add_client({"name": "Keep this client", "email": "", "phone": ""})
    with database.connect() as conn:
        rollback_migration(conn, "0003")
    with database.connect() as conn:
        tables = {row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )}
        saved = conn.execute(
            "SELECT name FROM clients WHERE id = ?", (client["id"],)
        ).fetchone()
    assert "users" not in tables
    assert "roles" not in tables
    assert tuple(saved) == ("Keep this client",)
