# DataPilot AI — SQL Security & Governance Engine

## Defense-in-Depth Philosophy

DataPilot AI never executes raw LLM-generated or user-supplied SQL without multi-layered validation. Even if an application-level check were bypassed, the database session itself runs under a restricted PostgreSQL role (`datapilot_readonly`) with read-only transaction enforcement and hard statement timeouts.

## 12 Independent Security Controls (`app/security/sql_guard.py`)

| Control | Description | Implementation |
|---|---|---|
| **1. SELECT & Read-Only CTE Allowlist** | Permits only `exp.Select` and set operations (`UNION`, `INTERSECT`, `EXCEPT`) over `SELECT` queries. | `sqlglot.parse(..., read="postgres")` AST root verification |
| **2. DDL/DML Statement Blocklist** | Rejects `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `TRUNCATE`, `GRANT`, `REVOKE`, `COPY`, `CALL`, `DO`, `EXECUTE`, `VACUUM`, `LOCK`. | AST node walk + token verification |
| **3. Single-Statement Enforcement** | Blocks stacked SQL injection payloads (`SELECT 1; DROP TABLE customers;`) and inline comment obfuscation (`--`, `/* */`). | `len(statements) > 1` check |
| **4. 13-Table & Schema Allowlist** | Restricts queries strictly to schema `public` and the 13 approved business tables, distinguishing CTE aliases from physical tables. | AST `exp.Table` inspection + RBAC role policy |
| **5. System Catalog Blocklist** | Rejects all queries referencing `pg_catalog`, `information_schema`, `pg_toast`, `pg_temp`, `pg_*`, or internal `dp_gov_*` governance tables. | Schema & table prefix guard |
| **6. Dangerous Function Blocklist** | Blocks `pg_sleep`, `pg_read_file`, `pg_ls_dir`, `pg_terminate_backend`, `lo_import`, `lo_export`, `dblink`, `current_setting`, `set_config`, `query_to_xml`. | AST `exp.Func` & `exp.Anonymous` inspection |
| **7. Statement Timeout Enforcement** | Terminates long-running queries after `5000ms`. | `SET LOCAL statement_timeout = '5000ms'` |
| **8. Maximum Result Row Limit** | Injects or clamps the outer `LIMIT` clause to `<= 500` rows (or the active role's `max_row_limit`). | SQLGlot AST `.limit()` rewriter |
| **9. EXPLAIN Cost & Complexity Guard** | Runs PostgreSQL `EXPLAIN (FORMAT JSON)` rejecting plans above `SQL_MAX_EXPLAIN_COST` (`500,000`), blocks `> 6` `JOIN`s, `CROSS JOIN`s, `FOR UPDATE` row locks, and subquery depth `> 4`. | PostgreSQL EXPLAIN + SQLGlot AST |
| **10. Dedicated Read-Only DB Role** | Executes all analytical queries via PostgreSQL role `datapilot_readonly` with `SET TRANSACTION READ ONLY`. | PostgreSQL RBAC + SQLAlchemy `readonly_engine` |
| **11. Parameterized SQL, PII & Sanitization** | Binds date/filter arguments via named SQLAlchemy parameters (`:start_date`, `:end_date`), blocks PII columns and `SELECT *` on PII tables, and strips prompt-injection directives from returned cells. | SQLAlchemy Bind Params + AST + Filter |
| **12. Preview-Before-Execution & Audit Trail** | Supports explicit SQL preview & EXPLAIN cost review prior to execution (`/analyst/preview` -> `/analyst/approve-execute`) and records every decision and persistent daily token budget in `dp_gov_query_audit_logs`. | LangGraph + Governance DB |
