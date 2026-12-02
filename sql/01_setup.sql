-- =====================================================================
-- 01_setup.sql : create the transactions table and load the CSV
-- Written in PostgreSQL syntax (also runs in DuckDB).
-- =====================================================================

DROP TABLE IF EXISTS transactions;

CREATE TABLE transactions (
    step             INT,             -- 1 step = 1 hour (743 steps ~ 30 days)
    type             VARCHAR(20),     -- PAYMENT, TRANSFER, CASH_OUT, CASH_IN, DEBIT
    amount           NUMERIC(14,2),
    name_orig        VARCHAR(20),     -- sender account
    oldbalance_org   NUMERIC(14,2),   -- sender balance before
    newbalance_orig  NUMERIC(14,2),   -- sender balance after
    name_dest        VARCHAR(20),     -- receiver account
    oldbalance_dest  NUMERIC(14,2),   -- receiver balance before
    newbalance_dest  NUMERIC(14,2),   -- receiver balance after
    is_fraud         SMALLINT,        -- 1 = confirmed fraud (the known label)
    is_flagged_fraud SMALLINT         -- 1 = flagged by the old simple rule
);

-- PostgreSQL: run this line inside psql (change the path to your CSV).
-- Use forward slashes on Windows.
-- \copy transactions FROM 'data/PS_log.csv' WITH (FORMAT csv, HEADER true);

-- DuckDB / run_sql.py uses this equivalent instead:
-- COPY transactions FROM 'data/PS_log.csv' (HEADER, DELIMITER ',');

-- Helpful indexes in PostgreSQL / MySQL (DuckDB does not need them):
-- CREATE INDEX idx_txn_type  ON transactions (type);
-- CREATE INDEX idx_txn_fraud ON transactions (is_fraud);
