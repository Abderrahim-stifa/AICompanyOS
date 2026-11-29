-- Invoice tax breakdown and gapless yearly numbering. Additive: legacy invoices
-- keep subtotal NULL (treated as the full amount) and a zero tax rate.
ALTER TABLE invoices ADD COLUMN subtotal REAL;
ALTER TABLE invoices ADD COLUMN tax_rate REAL NOT NULL DEFAULT 0;
ALTER TABLE invoices ADD COLUMN tax_amount REAL NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS invoice_sequences (
    year INTEGER PRIMARY KEY,
    last_number INTEGER NOT NULL CHECK (last_number >= 0)
);
-- Seed the counter from numbers already in the new INV-YYYY-NNNNNN shape so that
-- re-applying this migration after a rollback never reuses an existing number.
INSERT OR REPLACE INTO invoice_sequences (year, last_number)
SELECT CAST(substr(invoice_number, 5, 4) AS INTEGER),
       MAX(CAST(substr(invoice_number, 10) AS INTEGER))
FROM invoices
WHERE invoice_number GLOB 'INV-[0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]'
GROUP BY 1;
