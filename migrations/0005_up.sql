-- Bank statement lines for reconciliation against payments, refunds and the ledger.
-- Amounts are signed: positive = money in, negative = money out.
CREATE TABLE IF NOT EXISTS bank_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL,
    line_date TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    amount REAL NOT NULL CHECK (amount != 0),
    currency TEXT NOT NULL,
    reference TEXT,
    fingerprint TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'unmatched' CHECK (status IN ('unmatched', 'matched', 'ignored')),
    payment_id INTEGER REFERENCES payments(id) ON DELETE SET NULL,
    refund_id INTEGER REFERENCES refunds(id) ON DELETE SET NULL,
    ledger_id INTEGER REFERENCES ledger(id) ON DELETE SET NULL,
    note TEXT NOT NULL DEFAULT '',
    matched_at TEXT,
    matched_by TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bank_lines_status ON bank_lines(status, line_date);
CREATE INDEX IF NOT EXISTS idx_bank_lines_batch ON bank_lines(batch_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_bank_lines_payment ON bank_lines(payment_id) WHERE payment_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_bank_lines_refund ON bank_lines(refund_id) WHERE refund_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_bank_lines_ledger ON bank_lines(ledger_id) WHERE ledger_id IS NOT NULL;
