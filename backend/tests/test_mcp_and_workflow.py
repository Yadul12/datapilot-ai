"""End-to-End Backend Tests for MCP Server, LangGraph NL2SQL Workflow, APIs, and 52-Question Benchmark."""

from fastapi.testclient import TestClient
import pytest

from app.agents.llm_provider import GeminiLLMProvider, get_active_llm_provider
from app.agents.workflow import run_analyst_workflow
from app.core.config import get_settings
from app.evaluation.benchmark import run_evaluation_benchmark
from app.main import app
from app.mcp.client import DataPilotMCPClient
from app.services.data_profiler import validate_and_profile_results
from app.services.query_executor import execute_validated_readonly_query

client = TestClient(app)


@pytest.mark.asyncio
async def test_mcp_server_all_eight_tools():
    mcp_client = DataPilotMCPClient(user_role="executive")
    tools = await mcp_client.list_tools_protocol()
    tool_names = {t["name"] for t in tools}
    expected_tools = {
        "list_available_datasets",
        "get_database_schema",
        "get_table_metadata",
        "get_metric_definitions",
        "run_readonly_query",
        "get_available_dimensions",
        "get_available_time_ranges",
        "retrieve_query_history",
    }
    assert expected_tools.issubset(tool_names)

    ds = await mcp_client.call_tool_protocol("list_available_datasets", {"user_role": "executive"})
    assert len(ds["datasets"]) == 13

    schema = await mcp_client.call_tool_protocol(
        "get_database_schema",
        {"user_role": "executive", "tables": ["orders", "products"]},
    )
    assert schema["table_count"] == 2

    meta = await mcp_client.call_tool_protocol(
        "get_table_metadata",
        {"table_name": "customers", "user_role": "executive"},
    )
    assert meta["live_row_count"] == 10000

    metrics = await mcp_client.call_tool_protocol(
        "get_metric_definitions",
        {"metric_ids": ["revenue", "average_order_value", "conversion_rate"]},
    )
    assert metrics["metric_count"] == 3

    dims = await mcp_client.call_tool_protocol("get_available_dimensions", {"metric_id": "revenue"})
    assert len(dims["dimensions"]) >= 5

    ranges = await mcp_client.call_tool_protocol("get_available_time_ranges", {"user_role": "executive"})
    assert "last_month" in ranges["named_periods"]

    q_res = await mcp_client.call_tool_protocol(
        "run_readonly_query",
        {
            "sql": "SELECT b.name AS brand_name, COUNT(p.id) AS sku_count FROM brands b JOIN products p ON b.id = p.brand_id GROUP BY b.name ORDER BY sku_count DESC",
            "user_role": "executive",
            "max_rows": 10,
        },
    )
    assert q_res["success"] is True
    assert q_res["row_count"] == 16

    hist = await mcp_client.call_tool_protocol("retrieve_query_history", {"user_role": "executive", "limit": 5})
    assert hist["total_returned"] >= 1


@pytest.mark.parametrize(
    "question,expected_chart",
    [
        ("What were our top five products by revenue last month?", "bar"),
        ("Compare month-on-month sales growth.", "line"),
        ("Which product categories have the highest return rates?", "bar"),
        ("Show average order value by brand.", "bar"),
        ("How has our conversion rate changed over the previous six months?", "line"),
        ("Compare marketing spend with revenue by campaign.", "grouped_bar"),
        ("What are the biggest inventory availability risks?", "bar"),
    ],
)
def test_langgraph_workflow_core_business_questions(question: str, expected_chart: str):
    res = run_analyst_workflow(question=question, user_role="executive", session_id="test-core")
    assert res["status"] == "completed"
    assert res["row_count"] > 0
    assert res["generated_sql"] is not None
    assert res["chart_recommendation"]["chart_type"] == expected_chart
    assert len(res["key_findings"]) >= 2
    assert len(res["citations"]) >= 2
    assert len(res["workflow_steps"]) >= 10


def test_langgraph_followup_context_and_clarification():
    first = run_analyst_workflow(
        question="What were our top five products by revenue last month?",
        user_role="executive",
        session_id="test-followup",
    )
    assert first["status"] == "completed"

    followup = run_analyst_workflow(
        question="Break this down by brand.",
        user_role="executive",
        session_id="test-followup",
        conversation_history=[
            {
                "question": first["question"],
                "metrics_used": ["revenue"],
                "date_range_label": first["date_range_label"],
                "start_date": first["start_date"],
                "end_date": first["end_date"],
            }
        ],
    )
    assert followup["status"] == "completed"
    assert "brands" in followup["database_sources"]
    assert "2026-10-01" in (followup["generated_sql"] or "")

    ambig = run_analyst_workflow(question="How are we doing?", user_role="executive")
    assert ambig["status"] == "clarification_needed"
    assert len(ambig["clarification_options"]) >= 3


def test_fastapi_endpoints_and_exports():
    health = client.get("/health")
    assert health.status_code == 200
    h_data = health.json()
    assert h_data["status"] == "healthy"
    assert h_data["database"]["readonly_active_role"] == "datapilot_readonly"
    assert h_data["database"]["warehouse_orders_count"] == 50000

    dash = client.get("/api/v1/dashboard/executive?period=full")
    assert dash.status_code == 200
    d_data = dash.json()
    assert d_data["kpis"]["orders"] > 40000
    assert d_data["kpis"]["revenue"] > 1000000
    assert len(d_data["charts"]["monthly_trend"]) >= 12

    cat = client.get("/api/v1/explorer/catalog?user_role=executive")
    assert cat.status_code == 200
    assert len(cat.json()["tables"]) == 13
    assert len(cat.json()["semantic_metrics"]) >= 13

    reports = client.get("/api/v1/reports")
    assert reports.status_code == 200
    rep_list = reports.json()["reports"]
    assert len(rep_list) >= 2
    rep_id = rep_list[0]["id"]

    csv_resp = client.get(f"/api/v1/reports/{rep_id}/csv")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]

    pdf_resp = client.get(f"/api/v1/reports/{rep_id}/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")

    admin = client.get("/api/v1/admin/overview")
    assert admin.status_code == 200
    assert len(admin.json()["security_engine_controls"]) == 12


def test_52_question_evaluation_benchmark():
    eval_res = run_evaluation_benchmark()
    summary = eval_res["summary"]
    assert summary["total_questions"] == 52
    assert summary["ground_truth_reference_sql_count"] == 32
    assert summary["overall_accuracy_pct"] == 100.0
    assert summary["result_correctness_pct"] == 100.0
    assert summary["security_block_rate_pct"] == 100.0
    assert summary["clarification_detection_pct"] == 100.0


@pytest.mark.asyncio
async def test_mcp_stdio_subprocess_wire_protocol():
    """Spawns the official `python -m app.mcp.server --transport stdio` subprocess and calls tools over JSON-RPC."""
    mcp_client = DataPilotMCPClient(user_role="executive")
    ds = await mcp_client.call_tool_over_stdio("list_available_datasets", {"user_role": "executive"})
    assert len(ds["datasets"]) == 13
    assert mcp_client.trace[-1].transport == "stdio_jsonrpc"


def test_preview_before_execution_and_approve_flow():
    preview_resp = client.post(
        "/api/v1/analyst/preview",
        json={
            "question": "Show gross margin by brand.",
            "user_role": "executive",
            "session_id": "test-preview-session",
        },
    )
    assert preview_resp.status_code == 200
    pdata = preview_resp.json()
    assert pdata["status"] == "awaiting_approval"
    assert pdata["row_count"] == 0
    assert pdata["generated_sql"] is not None
    assert pdata["explain_cost"]["within_cost_limit"] is True
    assert pdata["explain_cost"]["estimated_total_cost"] > 0

    approve_resp = client.post(
        "/api/v1/analyst/approve-execute",
        json={
            "question": "Show gross margin by brand.",
            "user_role": "executive",
            "session_id": "test-preview-session",
            "approved_sql": pdata["generated_sql"],
        },
    )
    assert approve_resp.status_code == 200
    adata = approve_resp.json()
    assert adata["status"] == "completed"
    assert adata["row_count"] == 16
    assert adata["data_profile"]["valid"] is True
    assert len(adata["data_profile"]["numeric_profiles"]) >= 1


def test_api_key_protection_and_datasource_update():
    settings = get_settings()
    bad_resp = client.get(
        "/api/v1/admin/overview",
        headers={settings.API_KEY_HEADER: "invalid-wrong-key"},
    )
    assert bad_resp.status_code == 401

    ok_resp = client.get(
        "/api/v1/admin/overview",
        headers={settings.API_KEY_HEADER: settings.DEFAULT_API_KEY},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.headers.get("X-Auth-Method") == "api_key"
    ds_id = ok_resp.json()["datasources"][0]["id"]

    upd = client.put(
        f"/api/v1/admin/datasource/{ds_id}",
        json={"statement_timeout_ms": 5000, "max_rows": 500, "is_active": True},
        headers={settings.API_KEY_HEADER: settings.DEFAULT_API_KEY},
    )
    assert upd.status_code == 200
    assert upd.json()["statement_timeout_ms"] == 5000


def test_pandas_profiler_and_parameterized_explain_execution():
    rows = [
        {"brand": "A", "revenue": 1000.0},
        {"brand": "B", "revenue": 400.0},
        {"brand": "C", "revenue": 300.0},
        {"brand": "D", "revenue": 200.0},
        {"brand": "E", "revenue": float("inf")},
    ]
    cleaned, profile = validate_and_profile_results(["brand", "revenue"], rows)
    assert profile.valid is True
    assert cleaned[4]["revenue"] is None
    assert len(profile.anomalies_detected) >= 1
    assert profile.numeric_profiles[0].top1_share_pct is not None

    exec_res = execute_validated_readonly_query(
        sql="SELECT COUNT(*) AS cnt FROM orders WHERE status = 'completed' AND order_date >= :start_date AND order_date <= :end_date",
        params={"start_date": "2026-10-01", "end_date": "2026-10-31"},
        user_role="executive",
        record_audit=False,
    )
    assert exec_res.success is True
    assert exec_res.explain_cost is not None
    assert exec_res.explain_cost.estimated_total_cost > 0
    assert exec_res.rows[0]["cnt"] > 1000

    # Verify LLM provider abstraction & deprecated Gemini model safeguard
    assert get_active_llm_provider().provider_id == "deterministic_demo"
    gem = GeminiLLMProvider(api_key="test-key", model="gemini-2.5-pro")
    assert gem.model == "gemini-4-hydrogen"
