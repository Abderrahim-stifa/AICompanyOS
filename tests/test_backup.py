"""Tests for SQLite backup and restore safety."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.backup import create_backup, inspect_backup, list_backups, restore_backup


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "data" / "company.db"
        self.db.parent.mkdir()
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE records (value TEXT NOT NULL)")
            conn.execute("INSERT INTO records VALUES ('original')")

    def tearDown(self):
        self.temp.cleanup()

    def test_backup_names_do_not_collide(self):
        backup_dir = self.root / "backups"
        first = create_backup(str(self.db), str(backup_dir))
        second = create_backup(str(self.db), str(backup_dir))
        self.assertNotEqual(first.name, second.name)
        self.assertEqual(len(list_backups(str(backup_dir))), 2)

    def test_backup_retention_keeps_newest(self):
        backup_dir = self.root / "backups"
        create_backup(str(self.db), str(backup_dir), keep=1)
        newest = create_backup(str(self.db), str(backup_dir), keep=1)
        self.assertEqual(list_backups(str(backup_dir)), [newest])

    def test_restore_preserves_pre_restore_database(self):
        backup = create_backup(str(self.db), str(self.root / "backups"))
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE records SET value = 'changed'")

        restore_backup(str(backup), str(self.db))

        with sqlite3.connect(self.db) as conn:
            restored = conn.execute("SELECT value FROM records").fetchone()[0]
        safety_files = list(self.db.parent.glob("company.before-restore-*.db"))
        self.assertEqual(restored, "original")
        self.assertEqual(len(safety_files), 1)
        with sqlite3.connect(safety_files[0]) as conn:
            preserved = conn.execute("SELECT value FROM records").fetchone()[0]
        self.assertEqual(preserved, "changed")

    def test_inspect_backup_returns_integrity_and_file_metadata(self):
        backup = create_backup(str(self.db), str(self.root / "backups"))
        info = inspect_backup(str(backup))
        self.assertEqual(info["name"], backup.name)
        self.assertEqual(info["integrity"], "ok")
        self.assertIn("records", info["tables"])
        self.assertGreater(info["size_bytes"], 0)
        self.assertTrue(info["modified_at"])

    def test_corrupt_backup_is_rejected_before_active_database_changes(self):
        corrupt = self.root / "backups" / "aicompanyos-corrupt.db"
        corrupt.parent.mkdir(parents=True, exist_ok=True)
        corrupt.write_text("not a sqlite database", encoding="utf-8")
        with self.assertRaises(ValueError):
            inspect_backup(str(corrupt))
        with self.assertRaises(ValueError):
            restore_backup(str(corrupt), str(self.db))
        with sqlite3.connect(self.db) as conn:
            value = conn.execute("SELECT value FROM records").fetchone()[0]
        self.assertEqual(value, "original")
        self.assertEqual(list(self.db.parent.glob("company.before-restore-*.db")), [])

    def test_repeated_restores_keep_distinct_pre_restore_safety_copies(self):
        backup = create_backup(str(self.db), str(self.root / "backups"))
        restore_backup(str(backup), str(self.db))
        restore_backup(str(backup), str(self.db))
        safety_files = list(self.db.parent.glob("company.before-restore-*.db"))
        self.assertEqual(len(safety_files), 2)

    def test_failed_atomic_replace_keeps_active_database_and_safety_copy(self):
        backup = create_backup(str(self.db), str(self.root / "backups"))
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE records SET value = 'changed'")
        with patch("core.backup.os.replace", side_effect=OSError("simulated replace failure")):
            with self.assertRaises(OSError):
                restore_backup(str(backup), str(self.db))
        with sqlite3.connect(self.db) as conn:
            value = conn.execute("SELECT value FROM records").fetchone()[0]
        self.assertEqual(value, "changed")
        safety_files = list(self.db.parent.glob("company.before-restore-*.db"))
        self.assertEqual(len(safety_files), 1)
        with sqlite3.connect(safety_files[0]) as conn:
            safety_value = conn.execute("SELECT value FROM records").fetchone()[0]
        self.assertEqual(safety_value, "changed")
        self.assertEqual(list(self.db.parent.glob(".company.restore-*.db")), [])

    def test_restore_creates_missing_target_directory(self):
        backup = create_backup(str(self.db), str(self.root / "backups"))
        target = self.root / "new" / "nested" / "restored.db"
        restore_backup(str(backup), str(target))
        self.assertTrue(target.exists())


    def test_auto_backup_creates_first_backup(self):
        from core.backup import auto_backup_if_needed

        backup = auto_backup_if_needed(str(self.db), str(self.root / "automatic"))
        self.assertIsNotNone(backup)
        self.assertTrue(backup.exists())

    def test_auto_backup_skips_when_latest_is_fresh(self):
        from core.backup import auto_backup_if_needed

        backup_dir = self.root / "automatic"
        first = create_backup(str(self.db), str(backup_dir))
        result = auto_backup_if_needed(str(self.db), str(backup_dir))
        self.assertIsNone(result)
        self.assertEqual(list_backups(str(backup_dir)), [first])

    def test_auto_backup_runs_after_24_hours(self):
        from datetime import datetime, timedelta
        from core.backup import auto_backup_if_needed

        backup_dir = self.root / "automatic"
        first = create_backup(str(self.db), str(backup_dir))
        old_time = (datetime.now() - timedelta(hours=25)).timestamp()
        import os
        os.utime(first, (old_time, old_time))

        result = auto_backup_if_needed(str(self.db), str(backup_dir))
        self.assertIsNotNone(result)
        self.assertEqual(len(list_backups(str(backup_dir))), 2)

    def test_auto_backup_rejects_invalid_interval(self):
        from core.backup import auto_backup_if_needed

        with self.assertRaises(ValueError):
            auto_backup_if_needed(str(self.db), str(self.root / "automatic"), 0)


    def test_restore_revokes_sessions_captured_in_backup(self):
        from core.database import Database
        from core.services.user_service import UserService

        pepper_patch = patch.dict(
            "os.environ",
            {"AICOS_AUTH_PEPPER": "test-only-pepper-value-with-at-least-32-bytes"},
        )
        pepper_patch.start()
        self.addCleanup(pepper_patch.stop)

        database = Database(str(self.db))
        database.init()
        users = UserService(database)
        users.bootstrap_admin("owner", "a-secure-admin-password")
        session = users.authenticate("owner", "a-secure-admin-password")
        backup = create_backup(str(self.db), str(self.root / "backups"))

        # The session is revoked after the snapshot. Restoring that snapshot
        # must not bring the old session back to life.
        users.revoke_session(session["token"], actor="owner")
        restore_backup(str(backup), str(self.db))

        restored_users = UserService(Database(str(self.db)))
        self.assertIsNone(restored_users.resolve_session(session["token"]))

    def test_restore_preserves_invoice_payment_and_audit_history(self):
        from core.database import Database

        database = Database(str(self.db))
        database.init()
        task = database.add_task({
            "title": "Backup-tested delivery", "description": "Milestone",
            "source": "test", "category": "delivery", "price": 250,
            "currency": "MAD", "priority": "normal",
        }, user_name="operator")
        invoice = database.create_invoice(task["id"], user_name="operator")
        database.issue_invoice(invoice["id"], user_name="operator")
        database.record_payment(
            invoice["id"], 100, "MAD", "2026-11-29",
            reference="BACKUP-PAY-001", user_name="cashier",
        )
        backup = create_backup(str(self.db), str(self.root / "backups"))
        database.add_task({
            "title": "Must disappear after restore", "description": "",
            "source": "test", "category": "test", "price": 0,
            "currency": "MAD", "priority": "normal",
        })
        restore_backup(str(backup), str(self.db))

        restored = Database(str(self.db))
        self.assertEqual(len(restored.list_invoices()), 1)
        self.assertEqual(len(restored.list_payments(invoice["id"])), 1)
        self.assertEqual(restored.list_invoices()[0]["paid_amount"], 100)
        self.assertTrue(any(
            row["user_name"] == "cashier" for row in restored.list_system_logs()
        ))
        self.assertEqual(
            [row["title"] for row in restored.list_tasks()],
            ["Backup-tested delivery"],
        )


if __name__ == "__main__":
    unittest.main()


