-- Additive identity, RBAC, and revocable session foundation for v0.6.0.
CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS permissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    permission_key TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS role_permissions (
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_id INTEGER NOT NULL REFERENCES permissions(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_id)
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role_id INTEGER NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    locked_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_login_at TEXT
);
CREATE TABLE IF NOT EXISTS user_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    ip_hash TEXT,
    user_agent TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_users_role ON users(role_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_user ON user_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_expiry ON user_sessions(expires_at);
CREATE INDEX IF NOT EXISTS idx_user_sessions_active ON user_sessions(user_id, revoked_at, expires_at);

INSERT OR IGNORE INTO roles(name, display_name) VALUES
 ('administrator', 'مدير النظام'),
 ('accountant', 'محاسب'),
 ('project_manager', 'مدير المشاريع'),
 ('employee', 'موظف'),
 ('auditor', 'مراجع');

INSERT OR IGNORE INTO permissions(permission_key, description) VALUES
 ('dashboard.read', 'View dashboards'),
 ('clients.read', 'View clients'),
 ('clients.write', 'Manage clients'),
 ('projects.read', 'View projects'),
 ('projects.write', 'Manage projects'),
 ('tasks.read', 'View tasks'),
 ('tasks.write', 'Manage tasks'),
 ('agents.run', 'Request agent runs'),
 ('finance.read', 'View invoices, payments, and ledger'),
 ('finance.write', 'Manage invoices, payments, refunds, and ledger'),
 ('audit.read', 'View audit history'),
 ('users.manage', 'Manage user accounts and role assignments'),
 ('backups.manage', 'Create and restore backups'),
 ('settings.manage', 'Manage application settings');

-- Administrator: all permissions.
INSERT OR IGNORE INTO role_permissions(role_id, permission_id)
SELECT r.id, p.id FROM roles r CROSS JOIN permissions p
WHERE r.name = 'administrator';

-- Accountant: finance operations and read-only business context.
INSERT OR IGNORE INTO role_permissions(role_id, permission_id)
SELECT r.id, p.id FROM roles r JOIN permissions p
ON p.permission_key IN ('dashboard.read','clients.read','projects.read','tasks.read',
                        'finance.read','finance.write','audit.read')
WHERE r.name = 'accountant';

-- Project manager: delivery operations, no finance writes or user administration.
INSERT OR IGNORE INTO role_permissions(role_id, permission_id)
SELECT r.id, p.id FROM roles r JOIN permissions p
ON p.permission_key IN ('dashboard.read','clients.read','clients.write',
                        'projects.read','projects.write','tasks.read','tasks.write',
                        'agents.run','audit.read')
WHERE r.name = 'project_manager';

-- Employee: operational read access and task updates.
INSERT OR IGNORE INTO role_permissions(role_id, permission_id)
SELECT r.id, p.id FROM roles r JOIN permissions p
ON p.permission_key IN ('dashboard.read','clients.read','projects.read','tasks.read','tasks.write')
WHERE r.name = 'employee';

-- Auditor: read-only access including finance and audit history.
INSERT OR IGNORE INTO role_permissions(role_id, permission_id)
SELECT r.id, p.id FROM roles r JOIN permissions p
ON p.permission_key IN ('dashboard.read','clients.read','projects.read','tasks.read',
                        'finance.read','audit.read')
WHERE r.name = 'auditor';

CREATE TABLE IF NOT EXISTS login_throttles (
    subject_type TEXT NOT NULL CHECK (subject_type IN ('account', 'ip')),
    subject_hash TEXT NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
    window_started_at TEXT NOT NULL,
    locked_until TEXT,
    PRIMARY KEY (subject_type, subject_hash)
);
CREATE INDEX IF NOT EXISTS idx_login_throttles_locked ON login_throttles(locked_until);
