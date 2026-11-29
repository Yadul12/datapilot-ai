# DataPilot AI — System Architecture

## 1. Architectural Overview

DataPilot AI is structured as a modular monorepo separating presentation (`frontend/`), analytical orchestration and governance (`backend/`), and database isolation (`infra/postgres/`).

```mermaid
flowchart TD
    User["Enterprise Business User / External MCP Client"] --> UI["React 18 + TypeScript + Tailwind BI Frontend"]
    User --> MCPStdio["Official Python MCP Server (stdio / HTTP Bridge)"]
    UI --> API["FastAPI v1 Versioned Gateway (Rate Limiting + Request ID)"]
    API --> LG["LangGraph 12-Node NL2SQL Orchestrator"]
    LG --> MCPClient["DataPilot MCP Client"]
    MCPClient --> MCPStdio
    MCPStdio --> Semantic["Semantic Business Metrics Layer (14 Governed Metrics)"]
    MCPStdio --> Guard["SQLGlot AST Security Engine (12 Independent Controls)"]
    Guard --> RO["PostgreSQL 16 (Dedicated Role: datapilot_readonly)"]
    API --> AdminDB["PostgreSQL 16 Governance Tables (datapilot_admin)"]
```

## 2. Monorepo Directory Structure

```text
datapilot-ai/
├── backend/
│   ├── alembic/                    # Alembic schema & role migrations
│   ├── app/
│   │   ├── agents/                 # LangGraph 12-node NL2SQL workflow & LLM providers
│   │   ├── api/v1/                 # Versioned FastAPI REST, PDF/CSV export & MCP endpoints
│   │   ├── core/                   # Centralized Pydantic settings & structured JSON logging
│   │   ├── db/                     # Dual SQLAlchemy engines, Data Dictionary & Seed 42 loader
│   │   ├── evaluation/             # 52-question Text-to-SQL benchmark runner
│   │   ├── mcp/                    # Official Python MCP SDK Server & Client integration
│   │   ├── models/                 # SQLAlchemy 2.0 ORM models (13 warehouse + 4 governance)
│   │   ├── schemas/                # Typed Pydantic API contracts
│   │   ├── security/               # SQLGlot AST guard, RBAC policies & token trackers
│   │   └── services/               # Semantic Metrics Layer, Query Executor & Chart Recommender
│   └── tests/                      # Pytest suite (SQL security, MCP, LangGraph, API, Benchmark)
├── frontend/
│   ├── e2e/                        # Playwright browser end-to-end tests
│   └── src/
│       ├── components/             # Layout shell & DynamicChart Recharts engine
│       ├── lib/                    # Typed API client, formatters & CSV exporter
│       ├── pages/                  # 6 Enterprise BI pages
│       └── test/                   # Vitest component & unit tests
├── infra/postgres/                 # PostgreSQL read-only role initialization SQL
└── docker-compose.yml              # Full-stack multi-container orchestration
```

## 3. Dual Database Connection Architecture

To enforce strict privilege separation, `app/db/session.py` maintains two independent SQLAlchemy 2.0 connection pools:

1. **`admin_engine` (`datapilot_admin`)**: Used exclusively for Alembic migrations, reproducible warehouse seeding, saving executive reports, and writing immutable audit log entries (`dp_gov_*` tables).
2. **`readonly_engine` (`datapilot_readonly`)**: Used for all NL2SQL, MCP tool, SQL Workbench, and Data Explorer queries. Every connection opens with `SET TRANSACTION READ ONLY` and `SET LOCAL statement_timeout = '5000ms'`, and has `SELECT` privileges strictly on the 13 approved warehouse tables (`REVOKE ALL` on `dp_gov_*`).
