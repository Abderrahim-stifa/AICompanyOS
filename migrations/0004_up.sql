-- Invoice tax breakdown and gapless yearly numbering. Additive: legacy invoices
-- keep subtotal NULL (treated as the full amount) and a zero tax rate.
ALTER TABLE invoices ADD COLUMN subtotal REAL;
ALTER TABLE invoices ADD COLUMN tax_rate REAL NOT NULL DEFAULT 0;
ALTER TABLE invoices ADD COLUMN tax_amount REAL NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS invoice_sequences (
    year INTEGER PRIMARY KEY,
    last_number INTEGER NOT NULL CHECK (last_number >= 0)
);
