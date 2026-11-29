-- Remove only v0.6 identity tables. This migration is reversible only as the newest migration.
DROP TABLE IF EXISTS login_throttles;
DROP TABLE IF EXISTS user_sessions;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS role_permissions;
DROP TABLE IF EXISTS permissions;
DROP TABLE IF EXISTS roles;
