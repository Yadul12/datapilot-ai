# DataPilot AI — API Documentation

Base URL: `http://localhost:8055`  
Interactive OpenAPI Swagger UI: `http://localhost:8055/docs`

All responses include headers:
- `X-Request-ID`: Unique correlation ID for structured logs and audit trails
- `X-Execution-Time-Ms`: End-to-end request processing time in milliseconds
- `X-RateLimit-Remaining`: Remaining requests in the current 1-minute sliding window
- `X-Auth-Method`: Resolved authentication context (`demo_open`, `api_key`, or `bearer_token`)

Optional/Strict API Key Header:
- Pass `X-DataPilot-Key: dp-enterprise-demo-key-2026` (or set `REQUIRE_API_KEY=true` in `.env` to enforce mandatory key authentication). Invalid keys always receive HTTP `401 Unauthorized`.

---

## 1. System Health

### `GET /health`
Verifies connectivity for both `datapilot_admin` and `datapilot_readonly` PostgreSQL roles and returns warehouse row counts.

---

## 2. Executive Overview Dashboard

### `GET /api/v1/dashboard/executive?period={full|ytd_2026|q3_2026|last_month}`
Returns live PostgreSQL KPIs (Revenue, GMV, Completed Orders, AOV, Session Conversion Rate, Customer Retention Rate, Marketing Spend, Blended ROAS, Inventory Availability, Stockout Rate) and 4 multi-dimensional chart series.

---

## 3. AI Business Analyst & SQL Workbench

### `POST /api/v1/analyst/ask`
Executes the 12-node LangGraph NL2SQL workflow (set `"preview_only": true` to stop after SQLGlot AST validation & PostgreSQL `EXPLAIN` cost estimation before running SQL).

### `POST /api/v1/analyst/preview`
Generates SQL, validates AST + RBAC, and computes PostgreSQL `EXPLAIN (FORMAT JSON)` cost estimate without executing any data query (`status: "awaiting_approval"`).

### `POST /api/v1/analyst/approve-execute`
Executes a user-approved preview SQL query via official MCP `run_readonly_query`, profiles results via Pandas, recommends a chart, and synthesizes grounded findings.

### `POST /api/v1/analyst/validate-sql`
Parses and validates a SQL query via the 12-control SQLGlot Security Engine and returns PostgreSQL `EXPLAIN` cost without executing it.

### `POST /api/v1/analyst/execute-sql`
Validates and executes a read-only SQL query (supporting optional named `params`) and returns Pandas-profiled sanitized rows + chart recommendation.

---

## 4. Data Explorer & Official MCP Server Bridge

- `GET /api/v1/explorer/catalog?user_role=executive` — Returns all 13 approved warehouse tables with live PostgreSQL row counts, columns, relationships, and the 14 semantic metrics.
- `GET /api/v1/explorer/table/{table_name}/sample?user_role=executive` — Returns 10 non-PII sample rows from an authorized warehouse table.
- `GET /api/v1/mcp/tools` — Lists all 8 official Python MCP SDK tools and their input schemas.
- `POST /api/v1/mcp/invoke` — Invokes any of the 8 MCP tools through `DataPilotMCPClient`.

---

## 5. Query History, Saved Reports & Exports

- `GET /api/v1/history?status=all&user_role=all&search=` — Filterable query audit log.
- `GET /api/v1/reports` — Lists saved executive reports.
- `POST /api/v1/reports` — Saves a new report.
- `DELETE /api/v1/reports/{report_id}` — Deletes a saved report.
- `GET /api/v1/reports/{report_id}/csv` — Downloads report query results as CSV.
- `GET /api/v1/reports/{report_id}/pdf` — Generates and downloads a formatted PDF briefing using ReportLab.

---

## 6. Administration & Evaluation Benchmark

- `GET /api/v1/admin/overview` — Returns data sources, active LLM provider status, API auth posture, 12 security controls, RBAC role matrix with persistent daily token usage, and blocked security audit events.
- `PUT /api/v1/admin/roles/{role_name}` — Updates allowed warehouse tables and limits for a role.
- `PUT /api/v1/admin/datasource/{datasource_id}` — Updates live statement timeout (`statement_timeout_ms`) and maximum row cap (`max_rows`).
- `POST /api/v1/admin/test-security` — Tests a SQL string against the SQLGlot AST Security Engine.
- `GET /api/v1/evaluation/questions` — Lists all 52 benchmark test cases.
- `POST /api/v1/evaluation/run` — Executes the 52-question Text-to-SQL benchmark against live PostgreSQL.
