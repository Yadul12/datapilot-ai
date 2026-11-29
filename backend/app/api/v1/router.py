"""DataPilot AI - Versioned v1 REST & MCP API Router.

Implements all operational endpoints for:
- Executive Overview Dashboard (`/dashboard/executive`)
- AI Business Analyst (`/analyst/ask`, `/analyst/validate-sql`, `/analyst/execute-sql`)
- Data Explorer & Semantic Dictionary (`/explorer/catalog`, `/explorer/table/{table_name}/sample`)
- Official MCP Server Inspection & Invocation (`/mcp/tools`, `/mcp/invoke`)
- Query History & Audit Trail (`/history`)
- Reports & Exports (`/reports`, `/reports/{id}/csv`, `/reports/{id}/pdf`)
- Administration & Security Governance (`/admin/overview`, `/admin/roles/{role_name}`, `/admin/test-security`)
- Evaluation Framework (`/evaluation/questions`, `/evaluation/run`)
"""

import csv
from datetime import datetime
import io
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.agents.llm_provider import get_active_llm_provider
from app.agents.workflow import run_analyst_workflow
from app.core.config import get_settings
from app.db.data_dictionary import APPROVED_WAREHOUSE_TABLES, DATA_DICTIONARY
from app.db.session import get_admin_db, readonly_connection
from app.evaluation.benchmark import BENCHMARK_CASES, run_evaluation_benchmark
from app.mcp.client import DataPilotMCPClient
from app.models.governance import (
    DataSourceConfig,
    QueryAuditLog,
    RolePermissionConfig,
    SavedReport,
)
from app.schemas.api import (
    AnalystAskRequest,
    CreateReportRequest,
    ExecuteSQLRequest,
    MCPInvokeRequest,
    UpdateDataSourceRequest,
    UpdateRolePolicyRequest,
    ValidateSQLRequest,
)
from app.security.permissions import (
    get_persistent_role_tokens_today,
    get_role_policy,
    governance_tracker,
)
from app.security.sql_guard import validate_and_secure_sql
from app.services.chart_recommender import recommend_chart
from app.services.data_profiler import validate_and_profile_results
from app.services.query_executor import execute_validated_readonly_query, run_explain_cost_check
from app.services.semantic_layer import AVAILABLE_DIMENSIONS, get_all_metrics

settings = get_settings()
router = APIRouter(prefix="/api/v1")


# =====================================================================
# A. EXECUTIVE OVERVIEW DASHBOARD
# =====================================================================

@router.get("/dashboard/executive", tags=["Executive Dashboard"])
def get_executive_overview(
    period: str = Query(default="full", description="Time period filter: full, ytd_2026, q3_2026, last_month"),
) -> dict[str, Any]:
    """Computes live executive KPIs and multi-chart breakdowns directly from PostgreSQL read-only role."""
    date_filter_orders = ""
    date_filter_sessions = ""
    date_filter_spend = ""
    period_label = "Full 13-Month Warehouse (Nov 2025 – Nov 2026)"

    if period == "ytd_2026":
        date_filter_orders = " AND o.order_date >= '2026-01-01' AND o.order_date <= '2026-11-28'"
        date_filter_sessions = " AND s.session_date >= '2026-01-01' AND s.session_date <= '2026-11-28'"
        date_filter_spend = " AND ms.spend_date >= '2026-01-01' AND ms.spend_date <= '2026-11-28'"
        period_label = "FY 2026 Year-to-Date (Jan – Nov 2026)"
    elif period == "q3_2026":
        date_filter_orders = " AND o.order_date >= '2026-07-01' AND o.order_date <= '2026-09-30'"
        date_filter_sessions = " AND s.session_date >= '2026-07-01' AND s.session_date <= '2026-09-30'"
        date_filter_spend = " AND ms.spend_date >= '2026-07-01' AND ms.spend_date <= '2026-09-30'"
        period_label = "Q3 2026 (Jul – Sep 2026)"
    elif period == "last_month":
        date_filter_orders = " AND o.order_date >= '2026-10-01' AND o.order_date <= '2026-10-31'"
        date_filter_sessions = " AND s.session_date >= '2026-10-01' AND s.session_date <= '2026-10-31'"
        date_filter_spend = " AND ms.spend_date >= '2026-10-01' AND ms.spend_date <= '2026-10-31'"
        period_label = "Last Month (October 2026)"

    with readonly_connection() as conn:
        # 1. Core commercial KPIs (Revenue, Completed Orders, AOV, GMV)
        order_kpi = conn.execute(
            text(
                f"""
                SELECT
                    ROUND(COALESCE(SUM(CASE WHEN o.status = 'completed' THEN o.net_amount ELSE 0 END), 0), 2) AS revenue,
                    COUNT(DISTINCT CASE WHEN o.status = 'completed' THEN o.id END) AS completed_orders,
                    ROUND(
                        COALESCE(SUM(CASE WHEN o.status = 'completed' THEN o.net_amount ELSE 0 END), 0)
                        / NULLIF(COUNT(DISTINCT CASE WHEN o.status = 'completed' THEN o.id END), 0),
                        2
                    ) AS average_order_value,
                    ROUND(COALESCE(SUM(CASE WHEN o.status != 'cancelled' THEN o.gross_amount ELSE 0 END), 0), 2) AS gmv
                FROM public.orders o
                WHERE 1=1 {date_filter_orders}
                """
            )
        ).mappings().first()

        # 2. Digital Funnel Conversion Rate
        session_kpi = conn.execute(
            text(
                f"""
                SELECT
                    COUNT(s.id) AS total_sessions,
                    SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) AS converted_sessions,
                    ROUND(100.0 * SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) / NULLIF(COUNT(s.id), 0), 2) AS conversion_rate
                FROM public.sessions s
                WHERE 1=1 {date_filter_sessions}
                """
            )
        ).mappings().first()

        # 3. Customer Retention / Repeat Purchase Rate
        retention_kpi = conn.execute(
            text(
                f"""
                WITH cust_orders AS (
                    SELECT o.customer_id, COUNT(DISTINCT o.id) AS ord_cnt
                    FROM public.orders o
                    WHERE o.status = 'completed' {date_filter_orders}
                    GROUP BY o.customer_id
                )
                SELECT
                    COUNT(customer_id) AS active_customers,
                    SUM(CASE WHEN ord_cnt >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
                    ROUND(100.0 * SUM(CASE WHEN ord_cnt >= 2 THEN 1 ELSE 0 END) / NULLIF(COUNT(customer_id), 0), 2) AS customer_retention_rate
                FROM cust_orders
                """
            )
        ).mappings().first()

        # 4. Marketing Spend & Return Rate & Inventory Availability
        spend_kpi = conn.execute(
            text(
                f"""
                SELECT ROUND(COALESCE(SUM(ms.spend_amount), 0), 2) AS marketing_spend
                FROM public.marketing_spend ms
                WHERE 1=1 {date_filter_spend}
                """
            )
        ).mappings().first()

        inv_kpi = conn.execute(
            text(
                """
                SELECT
                    ROUND(100.0 * SUM(CASE WHEN NOT is_stockout AND stock_on_hand > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(id), 0), 2) AS inventory_availability,
                    ROUND(100.0 * SUM(CASE WHEN is_stockout THEN 1 ELSE 0 END) / NULLIF(COUNT(id), 0), 2) AS stockout_rate
                FROM public.inventory
                WHERE snapshot_date = '2026-11-28'
                """
            )
        ).mappings().first()

        # 5. Monthly Revenue, Orders & Conversion Trend
        monthly_trend = [
            {k: (float(v) if hasattr(v, "__float__") else v) for k, v in row.items()}
            for row in conn.execute(
                text(
                    """
                    WITH m_ord AS (
                        SELECT
                            TO_CHAR(DATE_TRUNC('month', o.order_date), 'YYYY-MM') AS month,
                            ROUND(SUM(o.net_amount), 2) AS revenue,
                            COUNT(DISTINCT o.id) AS orders,
                            ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS aov
                        FROM public.orders o
                        WHERE o.status = 'completed'
                        GROUP BY DATE_TRUNC('month', o.order_date)
                    ), m_ses AS (
                        SELECT
                            TO_CHAR(DATE_TRUNC('month', s.session_date), 'YYYY-MM') AS month,
                            ROUND(100.0 * SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) / NULLIF(COUNT(s.id), 0), 2) AS conversion_rate
                        FROM public.sessions s
                        GROUP BY DATE_TRUNC('month', s.session_date)
                    )
                    SELECT m_ord.month, m_ord.revenue, m_ord.orders, m_ord.aov, COALESCE(m_ses.conversion_rate, 0) AS conversion_rate
                    FROM m_ord LEFT JOIN m_ses ON m_ord.month = m_ses.month
                    ORDER BY m_ord.month ASC
                    """
                )
            ).mappings().all()
        ]

        # 6. Top Brands by Revenue & AOV
        brand_performance = [
            {k: (float(v) if hasattr(v, "__float__") else v) for k, v in row.items()}
            for row in conn.execute(
                text(
                    f"""
                    SELECT
                        b.name AS brand_name,
                        b.tier AS brand_tier,
                        ROUND(SUM(oi.line_total), 2) AS revenue,
                        COUNT(DISTINCT o.id) AS orders,
                        ROUND(SUM(oi.line_total) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS aov
                    FROM public.orders o
                    JOIN public.order_items oi ON o.id = oi.order_id
                    JOIN public.products p ON oi.product_id = p.id
                    JOIN public.brands b ON p.brand_id = b.id
                    WHERE o.status = 'completed' {date_filter_orders}
                    GROUP BY b.name, b.tier
                    ORDER BY revenue DESC
                    LIMIT 8
                    """
                )
            ).mappings().all()
        ]

        # 7. Category Revenue, Return Rate & Stockout Risk
        category_matrix = [
            {k: (float(v) if hasattr(v, "__float__") else v) for k, v in row.items()}
            for row in conn.execute(
                text(
                    f"""
                    WITH cat_sales AS (
                        SELECT
                            c.id AS category_id,
                            c.name AS category_name,
                            c.department,
                            ROUND(SUM(CASE WHEN o.status = 'completed' THEN oi.line_total ELSE 0 END), 2) AS revenue,
                            ROUND(100.0 * SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) / NULLIF(SUM(oi.quantity), 0), 2) AS return_rate
                        FROM public.categories c
                        JOIN public.products p ON c.id = p.category_id
                        JOIN public.order_items oi ON p.id = oi.product_id
                        JOIN public.orders o ON oi.order_id = o.id
                        WHERE o.status IN ('completed', 'returned') {date_filter_orders}
                        GROUP BY c.id, c.name, c.department
                    ), cat_inv AS (
                        SELECT
                            p.category_id,
                            ROUND(100.0 * SUM(CASE WHEN inv.is_stockout THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2) AS stockout_rate
                        FROM public.inventory inv
                        JOIN public.products p ON inv.product_id = p.id
                        WHERE inv.snapshot_date = '2026-11-28'
                        GROUP BY p.category_id
                    )
                    SELECT cs.category_name, cs.department, cs.revenue, cs.return_rate, COALESCE(ci.stockout_rate, 0) AS stockout_rate
                    FROM cat_sales cs LEFT JOIN cat_inv ci ON cs.category_id = ci.category_id
                    ORDER BY cs.revenue DESC
                    LIMIT 10
                    """
                )
            ).mappings().all()
        ]

        # 8. Regional Revenue Distribution
        regional_split = [
            {k: (float(v) if hasattr(v, "__float__") else v) for k, v in row.items()}
            for row in conn.execute(
                text(
                    f"""
                    SELECT
                        cu.region,
                        ROUND(SUM(o.net_amount), 2) AS revenue,
                        COUNT(DISTINCT o.id) AS orders
                    FROM public.orders o
                    JOIN public.customers cu ON o.customer_id = cu.id
                    WHERE o.status = 'completed' {date_filter_orders}
                    GROUP BY cu.region
                    ORDER BY revenue DESC
                    """
                )
            ).mappings().all()
        ]

    rev_val = float(order_kpi["revenue"] or 0) if order_kpi else 0.0
    spend_val = float(spend_kpi["marketing_spend"] or 0) if spend_kpi else 0.0
    blended_roas = round(rev_val / spend_val, 2) if spend_val > 0 else 0.0

    return {
        "dataset_label": settings.DATASET_LABEL,
        "demo_mode": settings.DEMO_MODE,
        "period": period,
        "period_label": period_label,
        "kpis": {
            "revenue": rev_val,
            "gmv": float(order_kpi["gmv"] or 0) if order_kpi else 0.0,
            "orders": int(order_kpi["completed_orders"] or 0) if order_kpi else 0,
            "average_order_value": float(order_kpi["average_order_value"] or 0) if order_kpi else 0.0,
            "conversion_rate": float(session_kpi["conversion_rate"] or 0) if session_kpi else 0.0,
            "total_sessions": int(session_kpi["total_sessions"] or 0) if session_kpi else 0,
            "customer_retention": float(retention_kpi["customer_retention_rate"] or 0) if retention_kpi else 0.0,
            "active_customers": int(retention_kpi["active_customers"] or 0) if retention_kpi else 0,
            "marketing_spend": spend_val,
            "blended_roas": blended_roas,
            "inventory_availability": float(inv_kpi["inventory_availability"] or 0) if inv_kpi else 0.0,
            "stockout_rate": float(inv_kpi["stockout_rate"] or 0) if inv_kpi else 0.0,
        },
        "charts": {
            "monthly_trend": monthly_trend,
            "brand_performance": brand_performance,
            "category_matrix": category_matrix,
            "regional_split": regional_split,
        },
    }


# =====================================================================
# B. AI BUSINESS ANALYST (NL2SQL COPILOT & SQL WORKBENCH)
# =====================================================================

@router.post("/analyst/ask", tags=["AI Business Analyst"])
def ask_business_analyst(req: AnalystAskRequest) -> dict[str, Any]:
    """Executes the 12-node LangGraph NL2SQL workflow (supports preview-before-execution via preview_only=True)."""
    return run_analyst_workflow(
        question=req.question,
        user_role=req.user_role,
        session_id=req.session_id,
        conversation_history=req.conversation_history,
        preview_only=req.preview_only,
        approved_sql=req.approved_sql,
    )


@router.post("/analyst/preview", tags=["AI Business Analyst"])
def preview_business_analyst_sql(req: AnalystAskRequest) -> dict[str, Any]:
    """Generates, AST-validates, and EXPLAIN-costs SQL without executing so the user inspects SQL first."""
    return run_analyst_workflow(
        question=req.question,
        user_role=req.user_role,
        session_id=req.session_id,
        conversation_history=req.conversation_history,
        preview_only=True,
    )


@router.post("/analyst/approve-execute", tags=["AI Business Analyst"])
def approve_and_execute_sql(req: AnalystAskRequest) -> dict[str, Any]:
    """Executes an explicitly user-approved SQL preview through the remaining LangGraph nodes."""
    return run_analyst_workflow(
        question=req.question,
        user_role=req.user_role,
        session_id=req.session_id,
        conversation_history=req.conversation_history,
        preview_only=False,
        approved_sql=req.approved_sql,
    )


@router.post("/analyst/validate-sql", tags=["AI Business Analyst"])
def validate_sql_endpoint(req: ValidateSQLRequest) -> dict[str, Any]:
    """Parses and validates a SQL statement via the SQLGlot Security Engine and estimates EXPLAIN cost."""
    policy = get_role_policy(req.user_role)
    res = validate_and_secure_sql(
        raw_sql=req.sql,
        allowed_tables=policy.allowed_tables,
        max_rows=policy.max_row_limit,
        allow_pii=policy.allow_pii_columns,
    )
    out = res.model_dump()
    if res.is_valid and res.safe_sql:
        out["explain_cost"] = run_explain_cost_check(res.safe_sql).model_dump()
    return out


@router.post("/analyst/execute-sql", tags=["AI Business Analyst"])
def execute_sql_endpoint(req: ExecuteSQLRequest) -> dict[str, Any]:
    """Validates and executes a read-only SQL query and returns Pandas-profiled results with chart recommendation."""
    exec_res = execute_validated_readonly_query(
        sql=req.sql,
        user_role=req.user_role,
        question=req.question_title,
        session_id=req.session_id,
        source="sql_workbench",
        params=req.params,
        record_audit=True,
    )
    clean_rows, profile = validate_and_profile_results(exec_res.columns, exec_res.rows)
    chart_rec = recommend_chart(
        question=req.question_title,
        columns=exec_res.columns,
        rows=clean_rows,
    )
    return {
        **exec_res.model_dump(),
        "rows": clean_rows,
        "data_profile": profile.model_dump(),
        "chart_recommendation": chart_rec.model_dump(),
    }


# =====================================================================
# C. DATA EXPLORER & OFFICIAL MCP SERVER INSPECTION
# =====================================================================

@router.get("/explorer/catalog", tags=["Data Explorer"])
def get_data_explorer_catalog(
    user_role: str = Query(default="executive"),
) -> dict[str, Any]:
    """Returns approved datasets, live PostgreSQL row counts, schema relationships, and semantic metrics dictionary."""
    policy = get_role_policy(user_role)
    tables_out: list[dict[str, Any]] = []

    with readonly_connection() as conn:
        for tbl_name in APPROVED_WAREHOUSE_TABLES:
            meta = DATA_DICTIONARY[tbl_name]
            is_authorized = tbl_name in policy.allowed_tables
            live_rows = meta["row_target"]
            if is_authorized:
                try:
                    live_rows = int(conn.execute(text(f"SELECT COUNT(*) FROM public.{tbl_name}")).scalar() or 0)
                except Exception:
                    pass
            tables_out.append(
                {
                    **meta,
                    "live_row_count": live_rows,
                    "authorized_for_role": is_authorized,
                }
            )

    return {
        "dataset_label": settings.DATASET_LABEL,
        "demo_mode": settings.DEMO_MODE,
        "user_role": policy.role_name,
        "role_display_name": policy.display_name,
        "tables": tables_out,
        "semantic_metrics": [m.model_dump() for m in get_all_metrics()],
        "dimensions": AVAILABLE_DIMENSIONS,
    }


@router.get("/explorer/table/{table_name}/sample", tags=["Data Explorer"])
def get_table_sample_rows(
    table_name: str,
    user_role: str = Query(default="executive"),
) -> dict[str, Any]:
    """Returns 10 safe sample rows from an approved business warehouse table."""
    t_clean = table_name.lower().strip()
    if t_clean not in APPROVED_WAREHOUSE_TABLES:
        raise HTTPException(status_code=404, detail=f"Table '{t_clean}' is not in the approved warehouse catalog.")
    policy = get_role_policy(user_role)
    if t_clean not in policy.allowed_tables:
        raise HTTPException(status_code=403, detail=f"Role '{policy.role_name}' is not authorized to view table '{t_clean}'.")

    # Select only non-PII columns
    meta = DATA_DICTIONARY[t_clean]
    safe_cols = [
        c["name"]
        for c in meta["columns"]
        if c["name"] not in ("email", "first_name", "last_name", "contact_email")
    ]
    sql = f"SELECT {', '.join(safe_cols)} FROM public.{t_clean} ORDER BY id ASC LIMIT 10"
    exec_res = execute_validated_readonly_query(
        sql=sql,
        user_role=user_role,
        question=f"Data Explorer preview: {t_clean}",
        source="data_explorer",
        record_audit=False,
    )
    return {
        "table_name": t_clean,
        "columns": exec_res.columns,
        "rows": exec_res.rows,
        "execution_time_ms": exec_res.execution_time_ms,
    }


@router.get("/mcp/tools", tags=["MCP Server"])
async def list_mcp_tools() -> dict[str, Any]:
    """Lists all 8 official Python MCP SDK tools exposed by the DataPilot AI MCP Server."""
    client = DataPilotMCPClient()
    tools = await client.list_tools_protocol()
    return {
        "server_name": "DataPilot-AI-Business-Data-MCP",
        "sdk": "Official Python MCP SDK (mcp v2 MCPServer)",
        "transports_supported": ["stdio", "streamable-http", "sse", "in_process_protocol"],
        "stdio_command": "python -m app.mcp.server --transport stdio",
        "tool_count": len(tools),
        "tools": tools,
    }


@router.post("/mcp/invoke", tags=["MCP Server"])
async def invoke_mcp_tool(req: MCPInvokeRequest) -> dict[str, Any]:
    """Invokes an official MCP tool through the FastMCP protocol handler and returns typed output + execution trace."""
    client = DataPilotMCPClient(user_role=req.arguments.get("user_role", "executive"))
    try:
        output = await client.call_tool_protocol(req.tool_name, req.arguments)
        return {
            "status": "success",
            "tool_name": req.tool_name,
            "output": output,
            "trace": [t.model_dump() for t in client.trace],
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# =====================================================================
# D. QUERY HISTORY & AUDIT LOGS
# =====================================================================

@router.get("/history", tags=["Query History"])
def get_query_history(
    status: str | None = Query(default=None),
    user_role: str | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_admin_db),
) -> dict[str, Any]:
    """Retrieves audited query history with SQL, validation status, block reasons, and latency metrics."""
    q = db.query(QueryAuditLog).order_by(QueryAuditLog.created_at.desc())
    if status and status != "all":
        q = q.filter(QueryAuditLog.validation_status == status)
    if user_role and user_role != "all":
        q = q.filter(QueryAuditLog.user_role == user_role)
    if search:
        pattern = f"%{search}%"
        q = q.filter((QueryAuditLog.question.ilike(pattern)) | (QueryAuditLog.generated_sql.ilike(pattern)))

    rows = q.limit(limit).all()
    items: list[dict[str, Any]] = []
    for r in rows:
        items.append(
            {
                "id": r.id,
                "request_id": r.request_id,
                "session_id": r.session_id,
                "user_role": r.user_role,
                "source": r.source,
                "question": r.question,
                "generated_sql": r.generated_sql,
                "validation_status": r.validation_status,
                "block_reasons": json.loads(r.block_reasons_json or "[]"),
                "metrics_used": json.loads(r.metrics_used_json or "[]"),
                "tables_accessed": json.loads(r.tables_accessed_json or "[]"),
                "filters_applied": json.loads(r.filters_applied_json or "[]"),
                "row_count": r.row_count,
                "execution_time_ms": r.execution_time_ms,
                "llm_provider": r.llm_provider,
                "tokens_used": r.tokens_used,
                "chart_type": r.chart_type,
                "direct_answer": r.direct_answer,
                "result_preview": json.loads(r.result_preview_json or "[]"),
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat() + "Z",
            }
        )

    total_all = db.query(QueryAuditLog).count()
    approved_cnt = db.query(QueryAuditLog).filter(QueryAuditLog.validation_status == "approved").count()
    blocked_cnt = db.query(QueryAuditLog).filter(QueryAuditLog.validation_status == "blocked").count()
    clar_cnt = db.query(QueryAuditLog).filter(QueryAuditLog.validation_status == "clarification_needed").count()

    return {
        "stats": {
            "total_queries": total_all,
            "approved_queries": approved_cnt,
            "blocked_queries": blocked_cnt,
            "clarification_queries": clar_cnt,
        },
        "items": items,
    }


# =====================================================================
# E. SAVED REPORTS, PDF EXPORT & CSV DOWNLOADS
# =====================================================================

def _serialize_saved_report(r: SavedReport) -> dict[str, Any]:
    rows = json.loads(r.data_rows_json or "[]")
    if not rows and r.sql_query:
        exec_res = execute_validated_readonly_query(
            sql=r.sql_query,
            user_role="executive",
            question=r.question,
            source="saved_report_hydration",
            record_audit=False,
        )
        rows = exec_res.rows
    return {
        "id": r.id,
        "title": r.title,
        "category": r.category,
        "question": r.question,
        "direct_answer": r.direct_answer,
        "findings": json.loads(r.findings_json or "[]"),
        "sql_query": r.sql_query,
        "metrics": json.loads(r.metrics_json or "[]"),
        "filters": json.loads(r.filters_json or "[]"),
        "chart_config": json.loads(r.chart_config_json or "{}"),
        "data_rows": rows,
        "caveats": json.loads(r.caveats_json or "[]"),
        "created_by_role": r.created_by_role,
        "created_at": r.created_at.isoformat() + "Z",
    }


@router.get("/reports", tags=["Reports"])
def list_saved_reports(db: Session = Depends(get_admin_db)) -> dict[str, Any]:
    """Lists all saved analytical reports with live data rows."""
    rows = db.query(SavedReport).order_by(SavedReport.created_at.desc()).all()
    return {
        "total": len(rows),
        "reports": [_serialize_saved_report(r) for r in rows],
    }


@router.post("/reports", tags=["Reports"])
def create_saved_report(req: CreateReportRequest, db: Session = Depends(get_admin_db)) -> dict[str, Any]:
    """Saves an analysis from the AI Business Analyst into the persistent Reports catalog."""
    entry = SavedReport(
        title=req.title,
        category=req.category,
        question=req.question,
        direct_answer=req.direct_answer,
        findings_json=json.dumps(req.findings),
        sql_query=req.sql_query,
        metrics_json=json.dumps(req.metrics),
        filters_json=json.dumps(req.filters),
        chart_config_json=json.dumps(req.chart_config),
        data_rows_json=json.dumps(req.data_rows[:100], default=str),
        caveats_json=json.dumps(req.caveats),
        created_by_role=req.created_by_role,
        created_at=datetime.utcnow(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return _serialize_saved_report(entry)


@router.delete("/reports/{report_id}", tags=["Reports"])
def delete_saved_report(report_id: int, db: Session = Depends(get_admin_db)) -> dict[str, Any]:
    r = db.query(SavedReport).filter(SavedReport.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found.")
    db.delete(r)
    db.commit()
    return {"deleted": True, "id": report_id}


@router.get("/reports/{report_id}/csv", tags=["Reports"])
def export_report_csv(report_id: int, db: Session = Depends(get_admin_db)) -> StreamingResponse:
    """Generates and downloads a standard CSV file for a saved report."""
    r = db.query(SavedReport).filter(SavedReport.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found.")
    rep = _serialize_saved_report(r)
    rows = rep["data_rows"]

    buf = io.StringIO()
    if rows:
        cols = list(rows[0].keys())
        writer = csv.DictWriter(buf, fieldnames=cols)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    else:
        buf.write("message\nNo data rows returned\n")

    buf.seek(0)
    filename = f"datapilot_report_{report_id}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports/{report_id}/pdf", tags=["Reports"])
def export_report_pdf(report_id: int, db: Session = Depends(get_admin_db)) -> Response:
    """Generates a formatted enterprise PDF briefing document for a saved report using ReportLab."""
    r = db.query(SavedReport).filter(SavedReport.id == report_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Report not found.")
    rep = _serialize_saved_report(r)

    pdf_buf = io.BytesIO()
    doc = SimpleDocTemplate(
        pdf_buf,
        pagesize=letter,
        leftMargin=40,
        rightMargin=40,
        topMargin=40,
        bottomMargin=40,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DPTitle",
        parent=styles["Heading1"],
        fontSize=16,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=6,
    )
    meta_style = ParagraphStyle(
        "DPMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    section_style = ParagraphStyle(
        "DPSection",
        parent=styles["Heading3"],
        fontSize=11,
        textColor=colors.HexColor("#1D4ED8"),
        spaceBefore=10,
        spaceAfter=4,
    )
    body_style = ParagraphStyle(
        "DPBody",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=6,
    )
    code_style = ParagraphStyle(
        "DPCode",
        parent=styles["Code"],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#0F172A"),
        backColor=colors.HexColor("#F1F5F9"),
        borderPadding=6,
        spaceAfter=8,
    )

    story: list[Any] = []
    story.append(Paragraph(f"DataPilot AI — {rep['title']}", title_style))
    story.append(
        Paragraph(
            f"Dataset: {settings.DATASET_LABEL} | Category: {rep['category']} | Role: {rep['created_by_role']} | Generated: {rep['created_at']}",
            meta_style,
        )
    )
    story.append(Paragraph("Business Question", section_style))
    story.append(Paragraph(rep["question"], body_style))

    story.append(Paragraph("Executive Finding", section_style))
    story.append(Paragraph(rep["direct_answer"].replace("**", ""), body_style))

    if rep["findings"]:
        story.append(Paragraph("Key Evidence & Findings", section_style))
        for f in rep["findings"]:
            story.append(Paragraph(f"• {f}", body_style))

    story.append(Paragraph("Governed Read-Only SQL Query", section_style))
    story.append(Paragraph(rep["sql_query"], code_style))

    rows = rep["data_rows"][:15]
    if rows:
        story.append(Paragraph("Supporting Query Result Table (Top 15 Rows)", section_style))
        cols = list(rows[0].keys())[:6]
        table_data = [[c.replace("_", " ").upper() for c in cols]]
        for row in rows:
            table_data.append([str(row.get(c, ""))[:28] for c in cols])
        t = Table(table_data, repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                    ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#F8FAFC")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ]
            )
        )
        story.append(t)
        story.append(Spacer(1, 10))

    if rep["caveats"]:
        story.append(Paragraph("Methodology & Governance Caveats", section_style))
        for cav in rep["caveats"]:
            story.append(Paragraph(f"• {cav}", meta_style))

    doc.build(story)
    pdf_bytes = pdf_buf.getvalue()
    filename = f"datapilot_report_{report_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# =====================================================================
# F. ADMINISTRATION, RBAC PERMISSIONS & SECURITY GOVERNANCE
# =====================================================================

@router.get("/admin/overview", tags=["Administration"])
def get_admin_overview(db: Session = Depends(get_admin_db)) -> dict[str, Any]:
    """Returns data source configuration, RBAC role matrix, SQL security engine posture, and audit logs."""
    roles = db.query(RolePermissionConfig).order_by(RolePermissionConfig.id.asc()).all()
    datasources = db.query(DataSourceConfig).all()
    recent_security_events = (
        db.query(QueryAuditLog)
        .filter(QueryAuditLog.validation_status == "blocked")
        .order_by(QueryAuditLog.created_at.desc())
        .limit(20)
        .all()
    )

    provider = get_active_llm_provider()
    return {
        "dataset_label": settings.DATASET_LABEL,
        "demo_mode": settings.DEMO_MODE,
        "active_llm_provider": {
            "provider_id": provider.provider_id,
            "provider_label": provider.provider_label,
            "is_live_llm": provider.is_live_llm,
            "configured_mode": settings.LLM_PROVIDER,
            "openai_configured": bool(settings.OPENAI_API_KEY),
            "gemini_configured": bool(settings.GEMINI_API_KEY),
            "gemini_model": settings.GEMINI_MODEL,
        },
        "auth_security_status": {
            "api_key_header": settings.API_KEY_HEADER,
            "require_api_key": settings.REQUIRE_API_KEY,
            "rate_limit_per_minute": settings.RATE_LIMIT_PER_MINUTE,
            "max_explain_cost": settings.SQL_MAX_EXPLAIN_COST,
            "max_subquery_depth": settings.SQL_MAX_SUBQUERY_DEPTH,
        },
        "approved_warehouse_tables": list(APPROVED_WAREHOUSE_TABLES),
        "security_engine_controls": [
            {"id": "CTRL-01", "name": "SELECT & Read-Only CTE Enforcement", "status": "Active", "engine": "SQLGlot AST"},
            {"id": "CTRL-02", "name": "DDL/DML Statement Blocklist (DROP/DELETE/UPDATE/INSERT/ALTER/TRUNCATE)", "status": "Active", "engine": "SQLGlot AST"},
            {"id": "CTRL-03", "name": "Single-Statement Enforcement (Stacked Query Prevention)", "status": "Active", "engine": "SQLGlot Parser"},
            {"id": "CTRL-04", "name": "Approved Schema (public) & 13-Table Allowlist", "status": "Active", "engine": "RBAC + AST"},
            {"id": "CTRL-05", "name": "System Catalog Blocklist (pg_catalog, information_schema)", "status": "Active", "engine": "SQLGlot AST"},
            {"id": "CTRL-06", "name": "Dangerous Function Blocklist (pg_sleep, pg_read_file, dblink, lo_import)", "status": "Active", "engine": "SQLGlot AST"},
            {"id": "CTRL-07", "name": f"Statement Timeout Enforcement ({settings.SQL_QUERY_TIMEOUT_MS}ms)", "status": "Active", "engine": "PostgreSQL Session"},
            {"id": "CTRL-08", "name": f"Maximum Row Limit Clamping ({settings.SQL_MAX_ROWS} rows)", "status": "Active", "engine": "SQLGlot AST Rewriter"},
            {"id": "CTRL-09", "name": f"PostgreSQL EXPLAIN Cost Gate (<= {int(settings.SQL_MAX_EXPLAIN_COST):,}) & Join/Subquery Guard", "status": "Active", "engine": "PostgreSQL + AST"},
            {"id": "CTRL-10", "name": "Dedicated Read-Only PostgreSQL Role (datapilot_readonly)", "status": "Active", "engine": "PostgreSQL RBAC"},
            {"id": "CTRL-11", "name": "Parameterized SQL, PII Protection & Prompt-Injection Sanitizer", "status": "Active", "engine": "SQLAlchemy + Filter"},
            {"id": "CTRL-12", "name": "Immutable Query, Token Budget & Security Audit Logging", "status": "Active", "engine": "Governance DB"},
        ],
        "datasources": [
            {
                "id": d.id,
                "name": d.name,
                "engine_type": d.engine_type,
                "schema_name": d.schema_name,
                "readonly_role": d.readonly_role,
                "statement_timeout_ms": d.statement_timeout_ms,
                "max_rows": d.max_rows,
                "approved_tables": json.loads(d.approved_tables_json),
                "is_active": d.is_active,
                "is_synthetic_demo": d.is_synthetic_demo,
            }
            for d in datasources
        ],
        "roles": [
            {
                "id": r.id,
                "role_name": r.role_name,
                "display_name": r.display_name,
                "description": r.description,
                "allowed_tables": json.loads(r.allowed_tables_json),
                "max_row_limit": r.max_row_limit,
                "allow_pii_columns": r.allow_pii_columns,
                "allow_export": r.allow_export,
                "token_budget_daily": r.token_budget_daily,
                "tokens_used_today": max(
                    governance_tracker._tokens_by_role.get(r.role_name, 0),
                    get_persistent_role_tokens_today(r.role_name),
                ),
            }
            for r in roles
        ],
        "security_events": [
            {
                "id": e.id,
                "request_id": e.request_id,
                "user_role": e.user_role,
                "question": e.question,
                "generated_sql": e.generated_sql,
                "block_reasons": json.loads(e.block_reasons_json or "[]"),
                "created_at": e.created_at.isoformat() + "Z",
            }
            for e in recent_security_events
        ],
    }


@router.put("/admin/datasource/{datasource_id}", tags=["Administration"])
def update_datasource_config(
    datasource_id: int,
    req: UpdateDataSourceRequest,
    db: Session = Depends(get_admin_db),
) -> dict[str, Any]:
    """Updates live statement timeout and max row limits for an approved data source."""
    ds = db.query(DataSourceConfig).filter(DataSourceConfig.id == datasource_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Data source not found.")
    ds.statement_timeout_ms = req.statement_timeout_ms
    ds.max_rows = req.max_rows
    ds.is_active = req.is_active
    ds.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(ds)
    return {
        "id": ds.id,
        "name": ds.name,
        "statement_timeout_ms": ds.statement_timeout_ms,
        "max_rows": ds.max_rows,
        "is_active": ds.is_active,
    }


@router.put("/admin/roles/{role_name}", tags=["Administration"])
def update_role_permissions(
    role_name: str,
    req: UpdateRolePolicyRequest,
    db: Session = Depends(get_admin_db),
) -> dict[str, Any]:
    """Updates allowed tables and governance limits for an RBAC role."""
    r = db.query(RolePermissionConfig).filter(RolePermissionConfig.role_name == role_name.lower()).first()
    if not r:
        raise HTTPException(status_code=404, detail=f"Role '{role_name}' not found.")

    valid_tables = [t for t in req.allowed_tables if t in APPROVED_WAREHOUSE_TABLES]
    r.allowed_tables_json = json.dumps(valid_tables)
    r.max_row_limit = req.max_row_limit
    r.allow_pii_columns = req.allow_pii_columns
    r.allow_export = req.allow_export
    r.token_budget_daily = req.token_budget_daily
    r.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(r)
    return {
        "role_name": r.role_name,
        "display_name": r.display_name,
        "allowed_tables": json.loads(r.allowed_tables_json),
        "max_row_limit": r.max_row_limit,
        "allow_pii_columns": r.allow_pii_columns,
        "allow_export": r.allow_export,
        "token_budget_daily": r.token_budget_daily,
    }


@router.post("/admin/test-security", tags=["Administration"])
def test_security_guard(req: ValidateSQLRequest) -> dict[str, Any]:
    """Interactive security sandbox to test malicious SQL payloads against the SQLGlot Security Engine."""
    policy = get_role_policy(req.user_role)
    val = validate_and_secure_sql(
        raw_sql=req.sql,
        allowed_tables=policy.allowed_tables,
        max_rows=policy.max_row_limit,
        allow_pii=policy.allow_pii_columns,
    )
    return {
        "role_tested": policy.role_name,
        "validation": val.model_dump(),
    }


# =====================================================================
# G. TEXT-TO-SQL EVALUATION BENCHMARK (52 QUESTIONS)
# =====================================================================

@router.get("/evaluation/questions", tags=["Evaluation Framework"])
def get_evaluation_questions() -> dict[str, Any]:
    """Lists all 52 benchmark questions in the Text-to-SQL evaluation suite."""
    return {
        "total_questions": len(BENCHMARK_CASES),
        "cases": [c.model_dump() for c in BENCHMARK_CASES],
    }


@router.post("/evaluation/run", tags=["Evaluation Framework"])
def run_evaluation_suite_endpoint(
    limit: int | None = Query(default=None, ge=1, le=60),
) -> dict[str, Any]:
    """Executes the 52-question Text-to-SQL evaluation benchmark against live PostgreSQL."""
    return run_evaluation_benchmark(limit=limit)
