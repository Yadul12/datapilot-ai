# DataPilot AI — Business Data MCP & Natural Language Business Analyst

**DataPilot AI** is an enterprise-grade AI Business Intelligence platform that allows business users and external Model Context Protocol (MCP) clients to communicate with structured PostgreSQL business data warehouses using natural language.

It translates natural-language questions into governed SQL queries using an authoritative **Semantic Business Metrics Layer**, validates every query through a **12-control SQLGlot AST Security Engine**, executes exclusively on a **dedicated read-only PostgreSQL role (`datapilot_readonly`)**, recommends dynamic visualizations, and explains findings with traceable evidence.

---

## Key Capabilities

1. **13-Table Synthetic Enterprise Retail Data Warehouse (Reproducible Seed `42`)**
   - `customers` (10,000), `products` (1,000 SKUs), `brands` (16), `categories` (14), `orders` (50,000), `order_items` (100,000), `sessions` (100,000), `campaigns` (24), `marketing_spend` (1,342), `inventory` (6,000), `retail_outlets` (24), `suppliers` (30), and `purchase_orders` (2,500).
   - Over **270,000 synthetic records** with full foreign-key relationships, composite indexes, and Alembic migrations.
2. **Controlled Semantic Business Metrics Layer**
   - Authoritative definitions for **14 core business metrics**: Recognized Revenue, Completed Orders, Average Order Value (AOV), Gross Merchandise Value (GMV), Net Revenue, Units Sold, Repeat Purchase Rate, Customer Retention Rate, Session Conversion Rate, Marketing Spend, Return Rate, Inventory Availability Rate, Stockout Rate, and Return on Ad Spend (ROAS).
3. **Official Python MCP Server (`mcp` SDK v2)**
   - Exposes 8 typed, schema-validated, RBAC-enforced MCP tools over `stdio` and in-process protocol handlers:
     - `list_available_datasets`
     - `get_database_schema`
     - `get_table_metadata`
     - `get_metric_definitions`
     - `run_readonly_query`
     - `get_available_dimensions`
     - `get_available_time_ranges`
     - `retrieve_query_history`
4. **12-Node LangGraph Natural Language to SQL Engine**
   - Full state graph with multi-turn follow-up context resolution, ambiguity detection (clarification prompts), unsupported domain detection, and provider transparency (includes a zero-credential **Deterministic Semantic NL2SQL Engine** for instant local execution alongside OpenAI/Gemini support).
5. **12-Control SQLGlot Security Engine**
   - AST-level enforcement of `SELECT`-only queries, DDL/DML blocklist, single-statement verification, 13-table allowlist, system catalog blocklist (`pg_catalog`, `information_schema`), dangerous function blocklist (`pg_sleep`, `pg_read_file`, `dblink`, `lo_import`), PII column protection, Cartesian join prevention, row-limit clamping (`<= 500`), statement timeouts (`5000ms`), dedicated `datapilot_readonly` PostgreSQL execution role, and untrusted cell sanitization.
6. **6-Page Enterprise React + TypeScript BI Application**
   - **Executive Overview**, **AI Business Analyst & Read-Only SQL Workbench**, **Data Explorer & Official MCP Server Inspector**, **Query History & Audit Log**, **Saved Reports (PDF & CSV Exports)**, and **Administration & 52-Question Evaluation Benchmark Runner**.

---

## Quick Start (One-Command Local Startup)

### Option A: Docker Compose (Full Stack)

```bash
docker compose up --build -d
```

- **Frontend UI**: `http://localhost:3055`
- **Backend API & OpenAPI Docs**: `http://localhost:8055/docs`
- **PostgreSQL 16 Warehouse**: `localhost:5455`

### Option B: Local Development (PowerShell / Terminal)

```powershell
./start-local.ps1
```

Or run the services individually:

```powershell
# 1. Start PostgreSQL 16 container on port 5455
docker start datapilot-postgres

# 2. Run Alembic migrations, seed warehouse (Seed 42), and start FastAPI on port 8055
cd backend
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m app.db.seed
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8055

# 3. Start React + Vite frontend on port 5155
cd ../frontend
npm run dev
```

---

## Running Automated Tests & Linting

```powershell
# Backend Pytest (SQL Security, MCP Tools, LangGraph Workflow, FastAPI Endpoints, 52-Question Benchmark)
cd backend
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\ruff.exe check app tests

# Frontend Vitest, TypeScript Build, ESLint, Prettier, and Playwright E2E
cd ../frontend
npm test
npm run lint
npm run build
npx playwright test
```

---

## Documentation Index

- [ARCHITECTURE.md](./ARCHITECTURE.md) — Full-stack system architecture, data flow, and component boundaries
- [MCP_GUIDE.md](./MCP_GUIDE.md) — Official Python MCP Server tool contracts and external client configuration
- [SQL_SECURITY.md](./SQL_SECURITY.md) — 12-control SQLGlot AST security architecture and threat mitigation matrix
- [SEMANTIC_LAYER.md](./SEMANTIC_LAYER.md) — Governed business metrics catalog, formulas, SQL expressions, and caveats
- [EVALUATION.md](./EVALUATION.md) — 52-question Text-to-SQL benchmark methodology and results
- [API_DOCUMENTATION.md](./API_DOCUMENTATION.md) — REST & MCP bridge endpoint specifications
