# DataPilot AI — Official Python MCP Server Guide

## 1. Overview

DataPilot AI implements a genuine Model Context Protocol server in `backend/app/mcp/server.py` using the **Official Python MCP SDK (`mcp` v2 `MCPServer`)**.

All 8 tools enforce strict Pydantic input validation, typed outputs, RBAC role permission checks, structured JSON logging, and read-only SQL execution.

## 2. Implemented MCP Tools

| # | Tool Name | Purpose | Input Schema Fields |
|---|---|---|---|
| 1 | `list_available_datasets` | Lists approved warehouse tables authorized for the caller's role | `user_role`, `domain_filter` |
| 2 | `get_database_schema` | Returns columns, PostgreSQL types, and foreign-key relationships | `user_role`, `tables` |
| 3 | `get_table_metadata` | Returns detailed column definitions, relationships, and live row count | `table_name`, `user_role`, `include_sample_stats` |
| 4 | `get_metric_definitions` | Retrieves governed formulas, SQL expressions, filters, and limitations | `metric_ids`, `domain` |
| 5 | `run_readonly_query` | Validates SQL via SQLGlot and executes on `datapilot_readonly` | `sql`, `user_role`, `question_context`, `max_rows` |
| 6 | `get_available_dimensions` | Lists approved grouping dimensions compatible with a metric | `metric_id` |
| 7 | `get_available_time_ranges` | Returns warehouse min/max dates and named relative date windows | `user_role` |
| 8 | `retrieve_query_history` | Returns recent audited queries, validation statuses, and execution times | `user_role`, `limit`, `status_filter` |

## 3. Connecting an External MCP Client (Claude Desktop / Cursor / MCP Inspector)

To connect any external MCP-compatible client over the standard `stdio` transport, add the following server configuration:

```json
{
  "mcpServers": {
    "datapilot-business-data": {
      "command": "C:/Users/jainy/.gemini/antigravity/scratch/datapilot-ai/backend/.venv/Scripts/python.exe",
      "args": ["-m", "app.mcp.server"],
      "cwd": "C:/Users/jainy/.gemini/antigravity/scratch/datapilot-ai/backend",
      "env": {
        "DATABASE_READONLY_URL": "postgresql+psycopg://datapilot_readonly:datapilot_readonly_pass@localhost:5455/datapilot_dw",
        "DATABASE_ADMIN_URL": "postgresql+psycopg://datapilot_admin:datapilot_admin_pass@localhost:5455/datapilot_dw"
      }
    }
  }
}
```

## 4. Supported Transports & Client Integration

The official `MCPServer` in `backend/app/mcp/server.py` supports all documented `mcp` v2 transports via CLI flag:

```bash
python -m app.mcp.server --transport stdio
python -m app.mcp.server --transport streamable-http
python -m app.mcp.server --transport sse
```

Structured JSON application logs are routed strictly to `sys.stderr` so `stdio` JSON-RPC framing over `stdout` remains clean. Within DataPilot AI, `backend/app/mcp/client.py` (`DataPilotMCPClient`) dispatches both in-process protocol calls (`mcp_server.call_tool(...)`) for LangGraph nodes and live subprocess `stdio` JSON-RPC sessions (`mcp.client.stdio.stdio_client` + `mcp.ClientSession`, verified in Pytest `test_mcp_stdio_subprocess_wire_protocol`).
