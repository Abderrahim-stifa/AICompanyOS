-- Intake queue: candidate paid tasks collected from outside sources, held for human
-- review. Nothing here is executed; approval converts an item into a normal task.
CREATE TABLE IF NOT EXISTS intake_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    offered_price REAL CHECK (offered_price IS NULL OR offered_price >= 0),
    currency TEXT NOT NULL,
    category TEXT NOT NULL,
    priority TEXT NOT NULL,
    fit_score INTEGER NOT NULL,
    risk_flags TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'converted')),
    decision_note TEXT NOT NULL DEFAULT '',
    task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
    fingerprint TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewed_by TEXT
);
CREATE INDEX IF NOT EXISTS idx_intake_status ON intake_items(status, fit_score DESC);
