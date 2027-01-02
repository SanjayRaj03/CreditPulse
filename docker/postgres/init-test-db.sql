-- Creates a separate PostgreSQL database for automated pytest runs.
-- Executed automatically once when the PostgreSQL data volume is first initialized.
SELECT 'CREATE DATABASE creditpulse_test'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'creditpulse_test')\gexec
