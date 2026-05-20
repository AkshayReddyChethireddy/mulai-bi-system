-- Mulai BI System — initial schema
-- SQLAlchemy creates these tables automatically on startup via Base.metadata.create_all().
-- This file exists for documentation, manual inspection, and fresh-restore scenarios.

CREATE TABLE IF NOT EXISTS ingestion_runs (
    id               SERIAL PRIMARY KEY,
    report_id        VARCHAR(64)  NOT NULL UNIQUE,
    filename         VARCHAR(512),
    raw_text         TEXT,
    status           VARCHAR(32)  NOT NULL DEFAULT 'pending',
    error_message    TEXT,
    analyst_summary  TEXT,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_ingestion_runs_report_id ON ingestion_runs(report_id);

CREATE TABLE IF NOT EXISTS sales_records (
    id               SERIAL PRIMARY KEY,
    report_id        VARCHAR(64)  NOT NULL,
    transaction_date VARCHAR(32),
    item_name        VARCHAR(256) NOT NULL,
    quantity         INTEGER,
    unit_price       NUMERIC(12, 2),
    total_cash       NUMERIC(12, 2),
    currency         VARCHAR(8)   NOT NULL DEFAULT 'USD',
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_report FOREIGN KEY (report_id)
        REFERENCES ingestion_runs(report_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_sales_records_report_id       ON sales_records(report_id);
CREATE INDEX IF NOT EXISTS ix_sales_records_transaction_date ON sales_records(transaction_date);
CREATE INDEX IF NOT EXISTS ix_sales_records_item_name        ON sales_records(item_name);
