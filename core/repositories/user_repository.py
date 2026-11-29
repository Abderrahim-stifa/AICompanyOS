"""SQLite repository for users, role permissions, sessions, and login throttles."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class UserRepository:
    def __init__(self, database):
        self.database = database

    def list_roles(self):
        with self.database.connect() as conn:
            rows = conn.execute("SELECT id, name, display_name FROM roles ORDER BY id").fetchall()
        return [dict(row) for row in rows]

    def list_users(self):
        with self.database.connect() as conn:
            rows = conn.execute(
                """SELECT u.id, u.username, u.display_name, r.name AS role,
                          r.display_name AS role_display_name, u.is_active,
                          u.created_at, u.last_login_at
                   FROM users u JOIN roles r ON r.id = u.role_id
                   ORDER BY u.username COLLATE NOCASE"""
            ).fetchall()
        return [dict(row) for row in rows]

    def get_user(self, user_id):
        with self.database.connect() as conn:
            row = conn.execute(
                """SELECT u.id, u.username, u.display_name, u.password_hash,
                          u.is_active, r.name AS role
                   FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = ?""",
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def get_user_by_username(self, username):
        with self.database.connect() as conn:
            row = conn.execute(
                """SELECT u.id, u.username, u.display_name, u.password_hash,
                          u.is_active, r.name AS role
                   FROM users u JOIN roles r ON r.id = u.role_id
                   WHERE u.username = ? COLLATE NOCASE""",
                (username,),
            ).fetchone()
        return dict(row) if row else None

    def create_first_admin(self, username, display_name, password_hash, actor="bootstrap"):
        """Atomically create the initial administrator; concurrent bootstraps cannot race."""
        now = _now()
        with self.database.connect(immediate=True) as conn:
            if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None:
                return None
            role_row = conn.execute(
                "SELECT id FROM roles WHERE name = 'administrator'"
            ).fetchone()
            cur = conn.execute(
                """INSERT INTO users
                   (username, display_name, password_hash, role_id, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (username, display_name, password_hash, role_row["id"], now, now),
            )
            user_id = cur.lastrowid
            row = conn.execute(
                """SELECT u.id, u.username, u.display_name, r.name AS role, u.is_active,
                          u.created_at FROM users u JOIN roles r ON r.id = u.role_id
                   WHERE u.id = ?""", (user_id,)
            ).fetchone()
            self._audit(conn, "CREATE", "USER", user_id, actor, new=dict(row))
        return dict(row)

    def create_user(self, username, display_name, password_hash, role, actor):
        now = _now()
        with self.database.connect(immediate=True) as conn:
            role_row = conn.execute("SELECT id FROM roles WHERE name = ?", (role,)).fetchone()
            if role_row is None:
                raise ValueError("unknown role")
            cur = conn.execute(
                """INSERT INTO users
                   (username, display_name, password_hash, role_id, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (username, display_name, password_hash, role_row["id"], now, now),
            )
            user_id = cur.lastrowid
            row = conn.execute(
                """SELECT u.id, u.username, u.display_name, r.name AS role, u.is_active,
                          u.created_at FROM users u JOIN roles r ON r.id = u.role_id
                   WHERE u.id = ?""", (user_id,)
            ).fetchone()
            self._audit(conn, "CREATE", "USER", user_id, actor, new=dict(row))
        return dict(row)

    def update_user(self, user_id, *, role=None, is_active=None, actor="system"):
        with self.database.connect(immediate=True) as conn:
            old = conn.execute(
                """SELECT u.id, u.username, u.display_name, r.name AS role, u.is_active
                   FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = ?""",
                (user_id,),
            ).fetchone()
            if old is None:
                raise LookupError("user not found")
            role_id = None
            if role is not None:
                role_row = conn.execute("SELECT id FROM roles WHERE name = ?", (role,)).fetchone()
                if role_row is None:
                    raise ValueError("unknown role")
                role_id = role_row["id"]
            target_role = role if role is not None else old["role"]
            target_active = bool(old["is_active"]) if is_active is None else bool(is_active)
            if old["role"] == "administrator" and bool(old["is_active"]) and (
                target_role != "administrator" or not target_active
            ):
                active_admins = conn.execute(
                    """SELECT COUNT(*) FROM users u JOIN roles r ON r.id = u.role_id
                       WHERE r.name = 'administrator' AND u.is_active = 1"""
                ).fetchone()[0]
                if active_admins <= 1:
                    raise ValueError("the last active administrator cannot be demoted or deactivated")
            if role_id is not None:
                conn.execute("UPDATE users SET role_id = ?, updated_at = ? WHERE id = ?",
                             (role_id, _now(), user_id))
            if is_active is not None:
                conn.execute("UPDATE users SET is_active = ?, updated_at = ? WHERE id = ?",
                             (int(is_active), _now(), user_id))
                if not is_active:
                    conn.execute(
                        "UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                        (_now(), user_id),
                    )
            new = conn.execute(
                """SELECT u.id, u.username, u.display_name, r.name AS role, u.is_active
                   FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = ?""",
                (user_id,),
            ).fetchone()
            self._audit(conn, "UPDATE", "USER", user_id, actor,
                        old=dict(old), new=dict(new))
        return dict(new)

    def change_password(self, user_id, password_hash, actor):
        with self.database.connect(immediate=True) as conn:
            row = conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise LookupError("user not found")
            conn.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                         (password_hash, _now(), user_id))
            conn.execute(
                "UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                (_now(), user_id),
            )
            self._audit(conn, "PASSWORD_CHANGE", "USER", user_id, actor)

    def permissions_for_role(self, role):
        with self.database.connect() as conn:
            rows = conn.execute(
                """SELECT p.permission_key FROM permissions p
                   JOIN role_permissions rp ON rp.permission_id = p.id
                   JOIN roles r ON r.id = rp.role_id WHERE r.name = ?
                   ORDER BY p.permission_key""", (role,)
            ).fetchall()
        return [row["permission_key"] for row in rows]

    def throttle_locked(self, subjects):
        now = _now()
        with self.database.connect() as conn:
            for kind, digest in subjects:
                row = conn.execute(
                    "SELECT locked_until FROM login_throttles WHERE subject_type = ? AND subject_hash = ?",
                    (kind, digest),
                ).fetchone()
                if row and row["locked_until"] and row["locked_until"] > now:
                    return True
        return False

    def record_login_failure(self, subjects, *, max_failures=5, window_minutes=15, lockout_minutes=15):
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat(timespec="seconds")
        with self.database.connect(immediate=True) as conn:
            for kind, digest in subjects:
                row = conn.execute(
                    """SELECT failed_attempts, window_started_at FROM login_throttles
                       WHERE subject_type = ? AND subject_hash = ?""", (kind, digest)
                ).fetchone()
                if row and now_dt - datetime.fromisoformat(row["window_started_at"]) <= timedelta(minutes=window_minutes):
                    failures = row["failed_attempts"] + 1
                    started = row["window_started_at"]
                else:
                    failures = 1
                    started = now
                locked = (now_dt + timedelta(minutes=lockout_minutes)).isoformat(timespec="seconds") if failures >= max_failures else None
                conn.execute(
                    """INSERT INTO login_throttles
                       (subject_type, subject_hash, failed_attempts, window_started_at, locked_until)
                       VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT(subject_type, subject_hash) DO UPDATE SET
                         failed_attempts=excluded.failed_attempts,
                         window_started_at=excluded.window_started_at,
                         locked_until=excluded.locked_until""",
                    (kind, digest, failures, started, locked),
                )

    def clear_login_failures(self, subjects):
        with self.database.connect(immediate=True) as conn:
            conn.executemany(
                "DELETE FROM login_throttles WHERE subject_type = ? AND subject_hash = ?",
                subjects,
            )

    def create_session(self, user_id, token_hash, expires_at, ip_hash, user_agent):
        now = _now()
        with self.database.connect(immediate=True) as conn:
            conn.execute(
                """INSERT INTO user_sessions
                   (user_id, token_hash, created_at, expires_at, ip_hash, user_agent)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (user_id, token_hash, now, expires_at, ip_hash, user_agent[:300]),
            )
            conn.execute("UPDATE users SET last_login_at = ?, failed_attempts = 0, locked_until = NULL WHERE id = ?",
                         (now, user_id))
            user = conn.execute(
                """SELECT u.id, u.username, u.display_name, r.name AS role
                   FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = ?""",
                (user_id,),
            ).fetchone()
            self._audit(conn, "LOGIN", "USER", user_id, user["username"])
        return dict(user)

    def get_session_user(self, token_hash):
        now = _now()
        with self.database.connect() as conn:
            row = conn.execute(
                """SELECT u.id, u.username, u.display_name, r.name AS role
                   FROM user_sessions s JOIN users u ON u.id = s.user_id
                   JOIN roles r ON r.id = u.role_id
                   WHERE s.token_hash = ? AND s.revoked_at IS NULL
                     AND s.expires_at > ? AND u.is_active = 1""",
                (token_hash, now),
            ).fetchone()
        return dict(row) if row else None

    def revoke_session(self, token_hash, actor="system"):
        with self.database.connect(immediate=True) as conn:
            row = conn.execute(
                """SELECT s.id, s.user_id, u.username FROM user_sessions s
                   JOIN users u ON u.id = s.user_id
                   WHERE s.token_hash = ? AND s.revoked_at IS NULL""", (token_hash,)
            ).fetchone()
            if row is None:
                return False
            conn.execute("UPDATE user_sessions SET revoked_at = ? WHERE id = ?",
                         (_now(), row["id"]))
            self._audit(conn, "LOGOUT", "USER", row["user_id"], actor or row["username"])
        return True

    @staticmethod
    def _audit(conn, action, entity_type, entity_id, actor, old=None, new=None):
        conn.execute(
            """INSERT INTO activity_logs
               (action, entity_type, entity_id, user_name, details, old_values, new_values, created_at)
               VALUES (?, ?, ?, ?, '', ?, ?, ?)""",
            (action, entity_type, entity_id, actor,
             json.dumps(old, ensure_ascii=False) if old is not None else None,
             json.dumps(new, ensure_ascii=False) if new is not None else None, _now()),
        )
