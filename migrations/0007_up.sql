-- Session revocation: bumped on password change / deactivation so that
-- already-open sessions are signed out on their next run.
ALTER TABLE users ADD COLUMN auth_version INTEGER NOT NULL DEFAULT 0;
