"""DataPilot AI - Official Model Context Protocol (MCP) Server.

Built with the official Python MCP SDK (`mcp`).
Exposes 8 governed, read-only business intelligence tools:
1. list_available_datasets
2. get_database_schema
3. get_table_metadata
4. get_metric_definitions
5. run_readonly_query
6. get_available_dimensions
7. get_available_time_ranges
8. retrieve_query_history

Supports stdio transport (`python -m app.mcp.server`) and streamable-http / SSE
for external MCP clients (Claude Desktop, Cursor, Antigravity MCP client, MCP Inspector),
as well as direct protocol invocation from the DataPilot MCP Client.
"""

import json
import time
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer  # type: ignore[no-redef]
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.data_dictionary import APPROVED_WAREHOUSE_TABLES, DATA_DICTIONARY
from app.db.session import AdminSessionLocal, readonly_connection
from app.models.governance import QueryAuditLog
from app.security.permissions import get_role_policy
from app.services.query_executor import execute_validated_readonly_query
from app.services.semantic_layer import (
    AVAILABLE_DIMENSIONS,
    SEMANTIC_METRICS,
    get_all_metrics,
)

settings = get_settings()
logger = get_logger("datapilot.mcp.server")

# Official Python MCP SDK server instance (mcp v2 MCPServer)
mcp_server = MCPServer("DataPilot-AI-Business-Data-MCP")


# =====================================================================
# Strict Pydantic Input & Output Schemas for all 8 MCP Tools
# =====================================================================

class ListDatasetsInput(BaseModel):
    user_role: str = Field(default="executive", description="Active RBAC role requesting datasets.")
    domain_filter: str | None = Field(default=None, description="Optional business domain filter.")


class DatasetSummary(BaseModel):
    table_name: str
    domain: str
    description: str
    primary_key: str
    row_target: int
    column_count: int


class ListDatasetsOutput(BaseModel):
    dataset_label: str
    demo_mode: bool
    user_role: str
    datasets: list[DatasetSummary]


class GetDatabaseSchemaInput(BaseModel):
    user_role: str = Field(default="executive", description="Active RBAC role requesting schema.")
    tables: list[str] | None = Field(default=None, description="Optional subset of table names to inspect.")


class GetDatabaseSchemaOutput(BaseModel):
    schema_name: str = "public"
    database_role: str = "datapilot_readonly"
    table_count: int
    tables: dict[str, Any]


class GetTableMetadataInput(BaseModel):
    table_name: str = Field(..., min_length=1, description="Exact name of an approved business warehouse table.")
    user_role: str = Field(default="executive", description="Active RBAC role.")
    include_sample_stats: bool = Field(default=True, description="Whether to include live row count from PostgreSQL.")


class GetTableMetadataOutput(BaseModel):
    table_name: str
    domain: str
    description: str
    primary_key: str
    live_row_count: int
    columns: list[dict[str, str]]
    relationships: list[dict[str, str]]


class GetMetricDefinitionsInput(BaseModel):
    metric_ids: list[str] | None = Field(
        default=None,
        description="Optional list of specific metric IDs (e.g. ['revenue', 'average_order_value']). Returns all if omitted.",
    )
    domain: str | None = Field(default=None, description="Optional domain filter.")


class GetMetricDefinitionsOutput(BaseModel):
    metric_count: int
    metrics: list[dict[str, Any]]


class RunReadonlyQueryInput(BaseModel):
    sql: str = Field(..., min_length=6, description="Single read-only PostgreSQL SELECT query.")
    user_role: str = Field(default="executive", description="RBAC role executing the query.")
    question_context: str = Field(default="MCP tool query", description="Natural language question or context.")
    max_rows: int = Field(default=100, ge=1, le=500, description="Maximum rows to return (capped at 500).")
    params: dict[str, Any] | None = Field(default=None, description="Optional named bind parameters for parameterized SQL.")


class RunReadonlyQueryOutput(BaseModel):
    success: bool
    executed_sql: str | None
    bound_params: dict[str, Any] = Field(default_factory=dict)
    explain_cost: dict[str, Any] | None = None
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    execution_time_ms: float
    validation_passed: bool
    security_checks_passed: list[str]
    violations: list[str]
    error_message: str | None = None


class GetAvailableDimensionsInput(BaseModel):
    metric_id: str | None = Field(default=None, description="Optional metric ID to filter compatible dimensions.")


class GetAvailableDimensionsOutput(BaseModel):
    dimensions: list[dict[str, Any]]


class GetAvailableTimeRangesInput(BaseModel):
    user_role: str = Field(default="executive", description="Active RBAC role.")


class GetAvailableTimeRangesOutput(BaseModel):
    reference_date: str
    orders_min_date: str
    orders_max_date: str
    sessions_min_date: str
    sessions_max_date: str
    latest_inventory_snapshot: str
    named_periods: dict[str, dict[str, str]]


class RetrieveQueryHistoryInput(BaseModel):
    user_role: str = Field(default="executive", description="Active RBAC role.")
    limit: int = Field(default=20, ge=1, le=100, description="Number of recent audit log records to return.")
    status_filter: str | None = Field(default=None, description="Optional status filter: approved, blocked, clarification_needed.")


class RetrieveQueryHistoryOutput(BaseModel):
    total_returned: int
    history: list[dict[str, Any]]


# =====================================================================
# Tool Implementations Registered with Official Python MCP SDK
# =====================================================================

@mcp_server.tool(
    name="list_available_datasets",
    description="List all approved business data warehouse tables authorized for the caller's role.",
)
def tool_list_available_datasets(
    user_role: str = "executive",
    domain_filter: str | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    req = ListDatasetsInput(user_role=user_role, domain_filter=domain_filter)
    policy = get_role_policy(req.user_role)
    datasets: list[DatasetSummary] = []

    for tbl_name in APPROVED_WAREHOUSE_TABLES:
        if tbl_name not in policy.allowed_tables:
            continue
        meta = DATA_DICTIONARY[tbl_name]
        if req.domain_filter and req.domain_filter.lower() not in meta["domain"].lower():
            continue
        datasets.append(
            DatasetSummary(
                table_name=tbl_name,
                domain=meta["domain"],
                description=meta["description"],
                primary_key=meta["primary_key"],
                row_target=meta["row_target"],
                column_count=len(meta["columns"]),
            )
        )

    out = ListDatasetsOutput(
        dataset_label=settings.DATASET_LABEL,
        demo_mode=settings.DEMO_MODE,
        user_role=policy.role_name,
        datasets=datasets,
    )
    logger.info(
        f"MCP list_available_datasets completed in {round((time.perf_counter() - t0)*1000, 2)}ms",
        extra={"extra_data": {"tool": "list_available_datasets", "role": req.user_role, "count": len(datasets)}},
    )
    return out.model_dump()


@mcp_server.tool(
    name="get_database_schema",
    description="Retrieve approved PostgreSQL schema, columns, types, and foreign-key relationships for authorized tables.",
)
def tool_get_database_schema(
    user_role: str = "executive",
    tables: list[str] | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    req = GetDatabaseSchemaInput(user_role=user_role, tables=tables)
    policy = get_role_policy(req.user_role)
    requested = [t.lower() for t in req.tables] if req.tables else list(APPROVED_WAREHOUSE_TABLES)

    schema_map: dict[str, Any] = {}
    for tbl in requested:
        if tbl not in APPROVED_WAREHOUSE_TABLES:
            raise ValueError(f"Table '{tbl}' is not an approved business warehouse table.")
        if tbl not in policy.allowed_tables:
            raise PermissionError(f"Role '{policy.role_name}' does not have permission to inspect table '{tbl}'.")
        schema_map[tbl] = DATA_DICTIONARY[tbl]

    out = GetDatabaseSchemaOutput(
        table_count=len(schema_map),
        tables=schema_map,
    )
    logger.info(
        f"MCP get_database_schema completed in {round((time.perf_counter() - t0)*1000, 2)}ms",
        extra={"extra_data": {"tool": "get_database_schema", "role": req.user_role, "tables": list(schema_map.keys())}},
    )
    return out.model_dump()


@mcp_server.tool(
    name="get_table_metadata",
    description="Retrieve detailed column definitions, foreign-key join paths, and live row count for an approved warehouse table.",
)
def tool_get_table_metadata(
    table_name: str,
    user_role: str = "executive",
    include_sample_stats: bool = True,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    req = GetTableMetadataInput(
        table_name=table_name.lower().strip(),
        user_role=user_role,
        include_sample_stats=include_sample_stats,
    )
    policy = get_role_policy(req.user_role)

    if req.table_name not in APPROVED_WAREHOUSE_TABLES:
        raise ValueError(f"Table '{req.table_name}' is not in the approved business warehouse catalog.")
    if req.table_name not in policy.allowed_tables:
        raise PermissionError(f"Role '{policy.role_name}' is not authorized to access table '{req.table_name}'.")

    meta = DATA_DICTIONARY[req.table_name]
    live_count = meta["row_target"]
    if req.include_sample_stats:
        try:
            with readonly_connection() as conn:
                live_count = int(conn.execute(text(f"SELECT COUNT(*) FROM public.{req.table_name}")).scalar() or 0)
        except Exception:
            pass

    out = GetTableMetadataOutput(
        table_name=req.table_name,
        domain=meta["domain"],
        description=meta["description"],
        primary_key=meta["primary_key"],
        live_row_count=live_count,
        columns=meta["columns"],
        relationships=meta["relationships"],
    )
    logger.info(
        f"MCP get_table_metadata({req.table_name}) completed in {round((time.perf_counter() - t0)*1000, 2)}ms",
        extra={"extra_data": {"tool": "get_table_metadata", "table": req.table_name}},
    )
    return out.model_dump()


@mcp_server.tool(
    name="get_metric_definitions",
    description="Retrieve governed business metric formulas, SQL expressions, required filters, and caveats from the Semantic Layer.",
)
def tool_get_metric_definitions(
    metric_ids: list[str] | None = None,
    domain: str | None = None,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    req = GetMetricDefinitionsInput(metric_ids=metric_ids, domain=domain)
    if req.metric_ids:
        selected = [
            SEMANTIC_METRICS[m.lower().strip()].model_dump()
            for m in req.metric_ids
            if m.lower().strip() in SEMANTIC_METRICS
        ]
    else:
        selected = [m.model_dump() for m in get_all_metrics()]

    if req.domain:
        selected = [m for m in selected if req.domain.lower() in m["domain"].lower()]

    out = GetMetricDefinitionsOutput(metric_count=len(selected), metrics=selected)
    logger.info(
        f"MCP get_metric_definitions completed in {round((time.perf_counter() - t0)*1000, 2)}ms",
        extra={"extra_data": {"tool": "get_metric_definitions", "count": len(selected)}},
    )
    return out.model_dump()


@mcp_server.tool(
    name="run_readonly_query",
    description="Validate and execute a read-only PostgreSQL SELECT query against approved business data tables with EXPLAIN cost gate, timeout, and row-limit safeguards.",
)
def tool_run_readonly_query(
    sql: str,
    user_role: str = "executive",
    question_context: str = "MCP tool query",
    max_rows: int = 100,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    req = RunReadonlyQueryInput(
        sql=sql,
        user_role=user_role,
        question_context=question_context,
        max_rows=max_rows,
        params=params,
    )
    exec_res = execute_validated_readonly_query(
        sql=req.sql,
        user_role=req.user_role,
        question=req.question_context,
        source="mcp_tool",
        params=req.params,
        record_audit=True,
    )
    out = RunReadonlyQueryOutput(
        success=exec_res.success,
        executed_sql=exec_res.executed_sql,
        bound_params=exec_res.bound_params,
        explain_cost=exec_res.explain_cost.model_dump() if exec_res.explain_cost else None,
        columns=exec_res.columns,
        rows=exec_res.rows[: req.max_rows],
        row_count=exec_res.row_count,
        execution_time_ms=exec_res.execution_time_ms,
        validation_passed=exec_res.validation.is_valid,
        security_checks_passed=exec_res.validation.security_checks_passed,
        violations=exec_res.validation.violations,
        error_message=exec_res.error_message,
    )
    return out.model_dump()


@mcp_server.tool(
    name="get_available_dimensions",
    description="Return approved analytical grouping dimensions (brand, category, product, region, campaign, month, quarter, etc.).",
)
def tool_get_available_dimensions(
    metric_id: str | None = None,
) -> dict[str, Any]:
    req = GetAvailableDimensionsInput(metric_id=metric_id)
    dims = AVAILABLE_DIMENSIONS
    if req.metric_id and req.metric_id.lower() in SEMANTIC_METRICS:
        allowed = set(SEMANTIC_METRICS[req.metric_id.lower()].allowed_dimensions)
        dims = [d for d in AVAILABLE_DIMENSIONS if d["dimension"] in allowed]
    out = GetAvailableDimensionsOutput(dimensions=dims)
    return out.model_dump()


@mcp_server.tool(
    name="get_available_time_ranges",
    description="Inspect available date ranges in the business data warehouse and resolve relative date periods (last month, previous 6 months, previous quarter).",
)
def tool_get_available_time_ranges(
    user_role: str = "executive",
) -> dict[str, Any]:
    _ = GetAvailableTimeRangesInput(user_role=user_role)
    orders_min, orders_max = "2025-11-01", "2026-11-28"
    sessions_min, sessions_max = "2025-11-01", "2026-11-28"
    inv_max = "2026-11-28"

    try:
        with readonly_connection() as conn:
            o_row = conn.execute(text("SELECT MIN(order_date), MAX(order_date) FROM public.orders")).fetchone()
            if o_row and o_row[0] and o_row[1]:
                orders_min, orders_max = str(o_row[0]), str(o_row[1])
            s_row = conn.execute(text("SELECT MIN(session_date), MAX(session_date) FROM public.sessions")).fetchone()
            if s_row and s_row[0] and s_row[1]:
                sessions_min, sessions_max = str(s_row[0]), str(s_row[1])
            i_row = conn.execute(text("SELECT MAX(snapshot_date) FROM public.inventory")).fetchone()
            if i_row and i_row[0]:
                inv_max = str(i_row[0])
    except Exception:
        pass

    named_periods = {
        "current_month": {"start_date": "2026-11-01", "end_date": "2026-11-28", "label": "November 2026 (MTD)"},
        "last_month": {"start_date": "2026-10-01", "end_date": "2026-10-31", "label": "October 2026"},
        "previous_six_months": {"start_date": "2026-05-01", "end_date": "2026-10-31", "label": "May 2026 – October 2026"},
        "previous_quarter": {"start_date": "2026-07-01", "end_date": "2026-09-30", "label": "Q3 2026 (Jul – Sep 2026)"},
        "q2_2026": {"start_date": "2026-04-01", "end_date": "2026-06-30", "label": "Q2 2026 (Apr – Jun 2026)"},
        "q1_2026": {"start_date": "2026-01-01", "end_date": "2026-03-31", "label": "Q1 2026 (Jan – Mar 2026)"},
        "ytd_2026": {"start_date": "2026-01-01", "end_date": "2026-11-28", "label": "FY 2026 Year-to-Date"},
        "full_warehouse_window": {"start_date": orders_min, "end_date": orders_max, "label": "Full 13-Month Warehouse History"},
    }
    out = GetAvailableTimeRangesOutput(
        reference_date=settings.REFERENCE_DATE,
        orders_min_date=orders_min,
        orders_max_date=orders_max,
        sessions_min_date=sessions_min,
        sessions_max_date=sessions_max,
        latest_inventory_snapshot=inv_max,
        named_periods=named_periods,
    )
    return out.model_dump()


@mcp_server.tool(
    name="retrieve_query_history",
    description="Retrieve recent audited queries, validation statuses, execution times, and row counts.",
)
def tool_retrieve_query_history(
    user_role: str = "executive",
    limit: int = 20,
    status_filter: str | None = None,
) -> dict[str, Any]:
    req = RetrieveQueryHistoryInput(user_role=user_role, limit=limit, status_filter=status_filter)
    records: list[dict[str, Any]] = []
    try:
        with AdminSessionLocal() as db:
            q = db.query(QueryAuditLog).order_by(QueryAuditLog.created_at.desc())
            if req.status_filter:
                q = q.filter(QueryAuditLog.validation_status == req.status_filter)
            rows = q.limit(req.limit).all()
            for r in rows:
                records.append(
                    {
                        "id": r.id,
                        "request_id": r.request_id,
                        "user_role": r.user_role,
                        "source": r.source,
                        "question": r.question,
                        "generated_sql": r.generated_sql,
                        "validation_status": r.validation_status,
                        "block_reasons": json.loads(r.block_reasons_json or "[]"),
                        "metrics_used": json.loads(r.metrics_used_json or "[]"),
                        "tables_accessed": json.loads(r.tables_accessed_json or "[]"),
                        "row_count": r.row_count,
                        "execution_time_ms": r.execution_time_ms,
                        "created_at": r.created_at.isoformat() + "Z",
                    }
                )
    except Exception as exc:
        logger.error(f"Error retrieving query history via MCP: {exc}")

    out = RetrieveQueryHistoryOutput(total_returned=len(records), history=records)
    return out.model_dump()


MCP_TOOL_REGISTRY: dict[str, Any] = {
    "list_available_datasets": tool_list_available_datasets,
    "get_database_schema": tool_get_database_schema,
    "get_table_metadata": tool_get_table_metadata,
    "get_metric_definitions": tool_get_metric_definitions,
    "run_readonly_query": tool_run_readonly_query,
    "get_available_dimensions": tool_get_available_dimensions,
    "get_available_time_ranges": tool_get_available_time_ranges,
    "retrieve_query_history": tool_retrieve_query_history,
}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="DataPilot AI Official Python MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default=settings.MCP_TRANSPORT,
        help="MCP transport protocol (default: stdio)",
    )
    args = parser.parse_args()
    mcp_server.run(transport=args.transport)
