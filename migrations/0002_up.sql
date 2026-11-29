-- Additive index; existing client rows and relationships are untouched.
CREATE INDEX IF NOT EXISTS idx_clients_name ON clients(name COLLATE NOCASE);
