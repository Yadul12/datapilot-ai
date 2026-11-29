-- PostgreSQL Initialization Script for DataPilot AI
-- Creates dedicated read-only user (datapilot_readonly) for safe NL2SQL query execution

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'datapilot_readonly') THEN
        CREATE ROLE datapilot_readonly WITH LOGIN PASSWORD 'datapilot_readonly_pass';
    END IF;
END
$$;

GRANT CONNECT ON DATABASE datapilot_dw TO datapilot_readonly;
GRANT USAGE ON SCHEMA public TO datapilot_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO datapilot_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO datapilot_readonly;
ALTER ROLE datapilot_readonly SET default_transaction_read_only = on;
ALTER ROLE datapilot_readonly SET statement_timeout = '5000ms';
