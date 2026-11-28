"""Recoverable task deletion and restore integration tests."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.database import Database
from core.validator import ValidationError


class TaskSoftDeleteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / "company.sqlite3")
        self.db = Database(self.path)
        self.db.init()

    def tearDown(self):
        self.temp.cleanup()

    def add_task(self, **extra):
        data = {
            "title": "Recoverable task",
            "description": "Keep all links",
            "source": "test",
            "category": "consulting",
            "price": 120,
            "currency": "MAD",
            **extra,
        }
        return self.db.add_task(data, user_name="creator")

    def test_soft_delete_hides_task_and_restore_returns_it(self):
        task = self.add_task()
        deleted = self.db.soft_delete_task(task["id"], user_name="operator")

        self.assertIsNotNone(deleted["deleted_at"])
        self.assertEqual(deleted["deleted_by"], "operator")
        self.assertEqual(self.db.list_tasks(), [])
        self.assertEqual(self.db.get_tasks(), [])
        self.assertEqual(self.db.list_deleted_tasks()[0]["id"], task["id"])
        self.assertEqual(self.db.list_tasks(include_deleted=True)[0]["id"], task["id"])

        restored = self.db.restore_task(task["id"], user_name="operator")
        self.assertIsNone(restored["deleted_at"])
        self.assertIsNone(restored["deleted_by"])
        self.assertEqual(self.db.list_tasks()[0]["id"], task["id"])
        self.assertEqual(self.db.list_deleted_tasks(), [])

        actions = [row["action"] for row in self.db.list_system_logs()]
        self.assertEqual(actions[:2], ["RESTORE", "DELETE"])

    def test_soft_delete_preserves_client_project_relationships(self):
        with self.db.connect() as conn:
            client_id = conn.execute(
                "INSERT INTO clients (name, created_at) VALUES (?, ?)",
                ("Client A", "2026-01-01"),
            ).lastrowid
            project_id = conn.execute(
                "INSERT INTO projects (name, client_id, created_at) VALUES (?, ?, ?)",
                ("Project A", client_id, "2026-01-01"),
            ).lastrowid

        task = self.add_task(client_id=client_id, project_id=project_id)
        self.db.soft_delete_task(task["id"], user_name="operator")
        hidden = self.db.get_task(task["id"])
        self.assertEqual(hidden["client_id"], client_id)
        self.assertEqual(hidden["project_id"], project_id)

        self.db.restore_task(task["id"], user_name="operator")
        restored = self.db.get_task(task["id"])
        self.assertEqual(restored["client_id"], client_id)
        self.assertEqual(restored["project_id"], project_id)
        self.assertFalse(any(
            row["action"] == "UNLINK_TASK" for row in self.db.list_system_logs()
        ))

    def test_repeated_delete_and_restore_are_rejected_without_extra_audit(self):
        task = self.add_task()
        self.db.soft_delete_task(task["id"])
        with self.assertRaises(ValidationError):
            self.db.soft_delete_task(task["id"])
        self.db.restore_task(task["id"])
        with self.assertRaises(ValidationError):
            self.db.restore_task(task["id"])
        actions = [row["action"] for row in self.db.list_system_logs()]
        self.assertEqual(actions.count("DELETE"), 1)
        self.assertEqual(actions.count("RESTORE"), 1)

    def test_audit_failure_rolls_back_soft_delete(self):
        task = self.add_task()
        with patch("core.database._audit", side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(RuntimeError):
                self.db.soft_delete_task(task["id"], user_name="operator")
        self.assertIsNone(self.db.get_task(task["id"])["deleted_at"])
        self.assertEqual(self.db.list_tasks()[0]["id"], task["id"])

    def test_additive_migration_preserves_existing_task(self):
        legacy_path = str(Path(self.temp.name) / "legacy.sqlite3")
        with sqlite3.connect(legacy_path) as conn:
            conn.execute("""
                CREATE TABLE tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT '',
                    price REAL NOT NULL DEFAULT 0,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    status TEXT NOT NULL DEFAULT 'found',
                    agent TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)
            conn.execute(
                "INSERT INTO tasks (title, created_at, updated_at) VALUES (?, ?, ?)",
                ("Legacy task", "2026-01-01", "2026-01-01"),
            )

        migrated = Database(legacy_path)
        migrated.init()
        migrated.init()
        task = migrated.get_task(1)
        self.assertEqual(task["title"], "Legacy task")
        self.assertIsNone(task["deleted_at"])
        self.assertIsNone(task["deleted_by"])
        self.assertEqual(migrated.list_tasks()[0]["id"], 1)


if __name__ == "__main__":
    unittest.main()
