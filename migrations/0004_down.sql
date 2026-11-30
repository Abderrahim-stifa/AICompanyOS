DROP TABLE IF EXISTS invoice_sequences;
ALTER TABLE invoices DROP COLUMN tax_amount;
ALTER TABLE invoices DROP COLUMN tax_rate;
ALTER TABLE invoices DROP COLUMN subtotal;
