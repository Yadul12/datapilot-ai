"""LangGraph 12-Node Natural Language to SQL Orchestration Engine for DataPilot AI.

Implements the complete graph workflow with Preview-Before-Execution support:
START
  |-> understand_question (via pluggable LLM Provider Abstraction)
  |-> identify_metrics
  |-> resolve_entities_dates (via official MCP `get_available_time_ranges`)
  |-- (if ambiguous or unsupported) -> request_clarification -> END
  |-> inspect_schema (via official MCP `get_database_schema`)
  |-> retrieve_metrics (via official MCP `get_metric_definitions`)
  |-> generate_sql
  |-> parse_validate_sql (via SQLGlot AST Security Engine)
  |-> check_permissions_safety (RBAC + PostgreSQL EXPLAIN cost gate)
  |-- (if blocked by security/permissions/cost) -> explain_security_rejection -> END
  |-- (if preview_only=True) -> prepare_sql_preview -> END (displays SQL before execution!)
  |-> execute_readonly_query (via official MCP `run_readonly_query` on `datapilot_readonly`)
  |-> validate_returned_data (via Pandas DataFrame profiler & anomaly detector)
  |-> generate_visualisation (via Chart Recommendation Engine)
  |-> explain_findings (grounded strictly in returned rows & Pandas profile)
  |-> END
"""

from datetime import datetime, timezone
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.llm_provider import (
    SQLPlanOutput,
    get_active_llm_provider,
    synthesize_grounded_explanation,
)
from app.core.config import get_settings
from app.core.logging import get_request_id
from app.mcp.client import DataPilotMCPClient
from app.security.permissions import get_role_policy, governance_tracker
from app.security.sql_guard import validate_and_secure_sql
from app.services.chart_recommender import recommend_chart
from app.services.data_profiler import validate_and_profile_results
from app.services.query_executor import _write_audit_log, run_explain_cost_check
from app.services.semantic_layer import SEMANTIC_METRICS, match_metrics_from_text

settings = get_settings()


class AgentWorkflowState(TypedDict, total=False):
    request_id: str
    session_id: str
    user_role: str
    question: str
    preview_only: bool
    approved_sql: str | None
    conversation_history: list[dict[str, Any]]
    workflow_steps: list[dict[str, Any]]
    mcp_tool_calls: list[dict[str, Any]]

    # Analysis state
    plan: dict[str, Any]
    matched_metric_ids: list[str]
    metric_definitions: list[dict[str, Any]]
    inspected_schema_tables: list[str]
    time_range_info: dict[str, Any]

    # SQL & Security state
    generated_sql: str | None
    parameterized_sql: str | None
    sql_params: dict[str, Any]
    validated_sql: str | None
    validated_param_sql: str | None
    sql_validation: dict[str, Any]
    explain_cost: dict[str, Any]
    permission_approved: bool
    security_violations: list[str]
    token_usage_status: dict[str, Any]

    # Execution & Results state
    status: Literal["completed", "awaiting_approval", "clarification_needed", "blocked", "error"]
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    execution_time_ms: float
    executed_at: str
    data_profile: dict[str, Any]

    # Visualization & Narrative output
    chart_recommendation: dict[str, Any]
    direct_answer: str
    key_findings: list[str]
    filters_applied: list[str]
    citations: list[dict[str, Any]]
    caveats: list[str]
    clarification_question: str | None
    clarification_options: list[str]
    provider_info: dict[str, Any]


def _utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _append_step(state: AgentWorkflowState, node_name: str, status: str, detail: str) -> list[dict[str, Any]]:
    steps = list(state.get("workflow_steps", []))
    steps.append(
        {
            "node": node_name,
            "status": status,
            "detail": detail,
            "timestamp": _utc_iso(),
        }
    )
    return steps


def node_understand_question(state: AgentWorkflowState) -> dict[str, Any]:
    question = state["question"]
    history = state.get("conversation_history", [])
    provider = get_active_llm_provider()
    plan = provider.compile_plan(question=question, conversation_history=history)

    # If user explicitly supplied an approved SQL override during two-stage approval, honor it
    if state.get("approved_sql"):
        plan.generated_sql = state["approved_sql"]
        plan.parameterized_sql = state["approved_sql"]
        plan.sql_params = {}
        plan.intent_type = "analytical_query"

    steps = _append_step(
        state,
        "understand_question",
        "completed",
        f"Provider '{plan.provider_id}' classified intent='{plan.intent_type}' ({len(history)} prior context turns).",
    )
    return {
        "plan": plan.model_dump(),
        "workflow_steps": steps,
        "provider_info": {
            "provider_id": plan.provider_id,
            "provider_label": plan.provider_label,
            "is_live_llm": plan.is_live_llm,
            "demo_mode": settings.DEMO_MODE,
            "dataset_label": settings.DATASET_LABEL,
        },
    }


def node_identify_metrics(state: AgentWorkflowState) -> dict[str, Any]:
    plan_dict = state.get("plan", {})
    matched = match_metrics_from_text(state["question"])
    metric_ids = list(dict.fromkeys([*plan_dict.get("metrics_selected", []), *[m.id for m in matched]]))
    steps = _append_step(
        state,
        "identify_metrics",
        "completed",
        f"Mapped question to governed semantic metrics: {', '.join(metric_ids) if metric_ids else 'none/clarification'}",
    )
    return {
        "matched_metric_ids": metric_ids,
        "workflow_steps": steps,
    }


def node_resolve_entities_dates(state: AgentWorkflowState) -> dict[str, Any]:
    plan_dict = state.get("plan", {})
    mcp_client = DataPilotMCPClient(user_role=state["user_role"])
    time_ranges = mcp_client.call_tool_sync("get_available_time_ranges", {"user_role": state["user_role"]})
    date_label = plan_dict.get("date_range_label", "Full Approved History")
    steps = _append_step(
        state,
        "resolve_entities_dates",
        "completed",
        f"Resolved date scope='{date_label}' and dimensions={plan_dict.get('dimensions_selected', [])}",
    )
    return {
        "time_range_info": time_ranges,
        "mcp_tool_calls": [
            *state.get("mcp_tool_calls", []),
            *[t.model_dump() for t in mcp_client.trace],
        ],
        "workflow_steps": steps,
    }


def route_after_resolution(state: AgentWorkflowState) -> str:
    intent = state.get("plan", {}).get("intent_type", "analytical_query")
    if intent in ("clarification_needed", "unsupported_domain"):
        return "request_clarification"
    return "inspect_schema"


def node_request_clarification(state: AgentWorkflowState) -> dict[str, Any]:
    plan_dict = state.get("plan", {})
    intent = plan_dict.get("intent_type", "clarification_needed")
    clar_q = plan_dict.get("clarification_question") or "Could you clarify the metric and time period you would like to analyze?"
    options = plan_dict.get("clarification_options", [])

    _write_audit_log(
        session_id=state["session_id"],
        user_role=state["user_role"],
        source="ai_analyst",
        question=state["question"],
        generated_sql=None,
        validation_status="clarification_needed",
        block_reasons=[intent],
        metrics_used=state.get("matched_metric_ids", []),
        tables_accessed=[],
        filters_applied=[],
        row_count=0,
        execution_time_ms=0.0,
        llm_provider=plan_dict.get("provider_id", "deterministic_demo"),
        tokens_used=110,
        chart_type=None,
        direct_answer=clar_q,
        result_preview=[],
        error_message=None,
    )

    steps = _append_step(
        state,
        "request_clarification",
        "completed",
        f"Halted SQL generation to request user clarification ({intent}).",
    )
    return {
        "status": "clarification_needed",
        "direct_answer": clar_q,
        "clarification_question": clar_q,
        "clarification_options": options,
        "key_findings": [],
        "filters_applied": [],
        "citations": [],
        "caveats": [
            "DataPilot AI never silently assumes ambiguous business metrics or unsupported data domains.",
            f"Dataset: {settings.DATASET_LABEL}",
        ],
        "workflow_steps": steps,
    }


def node_inspect_schema(state: AgentWorkflowState) -> dict[str, Any]:
    plan_dict = state.get("plan", {})
    req_tables = plan_dict.get("tables_required", [])
    mcp_client = DataPilotMCPClient(user_role=state["user_role"])
    policy = get_role_policy(state["user_role"])

    allowed_subset = [t for t in req_tables if t in policy.allowed_tables] or policy.allowed_tables[:3]
    schema_res = mcp_client.call_tool_sync(
        "get_database_schema",
        {"user_role": state["user_role"], "tables": allowed_subset},
    )
    inspected = list(schema_res.get("tables", {}).keys())
    steps = _append_step(
        state,
        "inspect_schema",
        "completed",
        f"Inspected approved schema via official MCP for tables: {', '.join(inspected)}",
    )
    return {
        "inspected_schema_tables": inspected,
        "mcp_tool_calls": [
            *state.get("mcp_tool_calls", []),
            *[t.model_dump() for t in mcp_client.trace],
        ],
        "workflow_steps": steps,
    }


def node_retrieve_metrics(state: AgentWorkflowState) -> dict[str, Any]:
    metric_ids = state.get("matched_metric_ids", [])
    mcp_client = DataPilotMCPClient(user_role=state["user_role"])
    m_res = mcp_client.call_tool_sync(
        "get_metric_definitions",
        {"metric_ids": metric_ids if metric_ids else None},
    )
    defs = m_res.get("metrics", [])
    steps = _append_step(
        state,
        "retrieve_metrics",
        "completed",
        f"Loaded {len(defs)} official semantic metric definitions via MCP.",
    )
    return {
        "metric_definitions": defs,
        "mcp_tool_calls": [
            *state.get("mcp_tool_calls", []),
            *[t.model_dump() for t in mcp_client.trace],
        ],
        "workflow_steps": steps,
    }


def node_generate_sql(state: AgentWorkflowState) -> dict[str, Any]:
    plan_dict = state.get("plan", {})
    raw_sql = plan_dict.get("generated_sql") or ""
    param_sql = plan_dict.get("parameterized_sql") or raw_sql
    sql_params = plan_dict.get("sql_params") or {}
    policy = get_role_policy(state["user_role"])
    token_status = governance_tracker.check_and_record_tokens(
        session_id=state["session_id"],
        role_name=state["user_role"],
        tokens=plan_dict.get("tokens_estimated", 280),
        role_daily_budget=policy.token_budget_daily,
    )
    steps = _append_step(
        state,
        "generate_sql",
        "completed",
        f"Compiled candidate PostgreSQL query ({len(sql_params)} bound parameters) governed by semantic metric formulas.",
    )
    return {
        "generated_sql": raw_sql,
        "parameterized_sql": param_sql,
        "sql_params": sql_params,
        "filters_applied": plan_dict.get("filters_applied", []),
        "token_usage_status": token_status,
        "workflow_steps": steps,
    }


def node_parse_validate_sql(state: AgentWorkflowState) -> dict[str, Any]:
    raw_sql = state.get("generated_sql") or ""
    param_sql = state.get("parameterized_sql") or raw_sql
    policy = get_role_policy(state["user_role"])

    val_res = validate_and_secure_sql(
        raw_sql=raw_sql,
        allowed_tables=policy.allowed_tables,
        max_rows=policy.max_row_limit,
        allow_pii=policy.allow_pii_columns,
    )
    val_param = (
        validate_and_secure_sql(
            raw_sql=param_sql,
            allowed_tables=policy.allowed_tables,
            max_rows=policy.max_row_limit,
            allow_pii=policy.allow_pii_columns,
        )
        if param_sql != raw_sql
        else val_res
    )
    status_str = "completed" if val_res.is_valid else "blocked"
    detail = (
        f"SQLGlot AST validation passed ({len(val_res.security_checks_passed)} controls verified)."
        if val_res.is_valid
        else f"SQLGlot AST validation rejected query: {'; '.join(val_res.violations)}"
    )
    steps = _append_step(state, "parse_validate_sql", status_str, detail)
    return {
        "sql_validation": val_res.model_dump(),
        "validated_sql": val_res.safe_sql,
        "validated_param_sql": val_param.safe_sql if val_param.is_valid else val_res.safe_sql,
        "security_violations": val_res.violations,
        "workflow_steps": steps,
    }


def node_check_permissions_safety(state: AgentWorkflowState) -> dict[str, Any]:
    val_dict = dict(state.get("sql_validation", {}))
    violations = list(state.get("security_violations", []))
    policy = get_role_policy(state["user_role"])

    for tbl in val_dict.get("tables_accessed", []):
        if tbl not in policy.allowed_tables:
            msg = f"RBAC Permission Violation: Role '{policy.display_name}' ({policy.role_name}) is not authorized to query table '{tbl}'."
            if msg not in violations:
                violations.append(msg)

    explain_dict: dict[str, Any] = {}
    if val_dict.get("is_valid") and not violations:
        exec_target = state.get("validated_param_sql") or state.get("validated_sql") or ""
        explain_obj = run_explain_cost_check(exec_target, params=state.get("sql_params") or {})
        explain_dict = explain_obj.model_dump()
        if not explain_obj.within_cost_limit:
            violations.append(
                f"PostgreSQL EXPLAIN cost gate rejected query: cost {explain_obj.estimated_total_cost:,.1f} > max {explain_obj.max_allowed_cost:,.1f}."
            )
        else:
            checks = list(val_dict.get("security_checks_passed", []))
            if "postgres_explain_cost_gate_check" not in checks:
                checks.append("postgres_explain_cost_gate_check")
            val_dict["security_checks_passed"] = checks

    approved = bool(val_dict.get("is_valid")) and len(violations) == 0
    cost_note = (
        f" (EXPLAIN cost={explain_dict.get('estimated_total_cost', 0)})"
        if explain_dict.get("estimated_total_cost") is not None
        else ""
    )
    steps = _append_step(
        state,
        "check_permissions_safety",
        "completed" if approved else "blocked",
        f"Role '{policy.role_name}' RBAC & EXPLAIN safety check {'approved' if approved else 'rejected'}{cost_note}.",
    )
    return {
        "sql_validation": val_dict,
        "explain_cost": explain_dict,
        "permission_approved": approved,
        "security_violations": violations,
        "workflow_steps": steps,
    }


def route_after_security(state: AgentWorkflowState) -> str:
    if not state.get("permission_approved"):
        return "explain_security_rejection"
    if state.get("preview_only"):
        return "prepare_sql_preview"
    return "execute_readonly_query"


def node_prepare_sql_preview(state: AgentWorkflowState) -> dict[str, Any]:
    """Halts prior to SQL execution so the user inspects generated SQL, AST checks, and EXPLAIN cost first."""
    cost_val = state.get("explain_cost", {}).get("estimated_total_cost", 0.0)
    tables = state.get("sql_validation", {}).get("tables_accessed", [])
    steps = _append_step(
        state,
        "prepare_sql_preview",
        "awaiting_approval",
        f"SQL passed all security controls (EXPLAIN cost={cost_val}); awaiting explicit user approval before execution.",
    )
    return {
        "status": "awaiting_approval",
        "direct_answer": (
            f"Generated SQL passed all SQLGlot AST, RBAC, and PostgreSQL EXPLAIN safeguards "
            f"(estimated cost: {cost_val:,.1f} across {', '.join(tables)}). Review the query below and click **Approve & Execute** to run against PostgreSQL."
        ),
        "key_findings": [
            f"Target Tables: {', '.join(f'public.{t}' for t in tables)}",
            f"PostgreSQL EXPLAIN Planner Estimate: {cost_val:,.1f} cost units ({state.get('explain_cost', {}).get('plan_node_type', 'Plan')})",
            f"Row Limit Enforced: <= {state.get('sql_validation', {}).get('applied_limit', 500)} rows under role 'datapilot_readonly'",
        ],
        "caveats": [
            "Preview-Before-Execution Governance Mode is active: zero rows have been queried yet.",
        ],
        "citations": [],
        "workflow_steps": steps,
    }


def node_explain_security_rejection(state: AgentWorkflowState) -> dict[str, Any]:
    violations = state.get("security_violations", ["Query rejected by SQL Security Engine."])
    raw_sql = state.get("generated_sql") or ""
    val_dict = state.get("sql_validation", {})

    _write_audit_log(
        session_id=state["session_id"],
        user_role=state["user_role"],
        source="ai_analyst",
        question=state["question"],
        generated_sql=raw_sql,
        validation_status="blocked",
        block_reasons=violations,
        metrics_used=state.get("matched_metric_ids", []),
        tables_accessed=val_dict.get("tables_accessed", []),
        filters_applied=state.get("filters_applied", []),
        row_count=0,
        execution_time_ms=0.0,
        llm_provider=state.get("provider_info", {}).get("provider_id", "deterministic_demo"),
        tokens_used=120,
        chart_type=None,
        direct_answer="Blocked by SQL Security & Governance Engine.",
        result_preview=[],
        error_message="; ".join(violations),
    )

    steps = _append_step(
        state,
        "explain_security_rejection",
        "blocked",
        f"Blocked execution and logged {len(violations)} security/permission violation(s).",
    )
    return {
        "status": "blocked",
        "direct_answer": (
            "Query execution was **blocked before reaching PostgreSQL** by the DataPilot AI SQL Security & Governance Engine."
        ),
        "key_findings": [f"Security Violation: {v}" for v in violations],
        "caveats": [
            "Zero unsafe statements were executed against the database.",
            "This security event has been recorded in the immutable Query Audit Log with your request ID.",
        ],
        "citations": [],
        "workflow_steps": steps,
    }


def node_execute_readonly_query(state: AgentWorkflowState) -> dict[str, Any]:
    """Executes the validated parameterized SQL strictly through the official MCP `run_readonly_query` tool."""
    exec_sql = state.get("validated_param_sql") or state.get("validated_sql") or state.get("generated_sql") or ""
    sql_params = state.get("sql_params") or {}
    policy = get_role_policy(state["user_role"])
    mcp_client = DataPilotMCPClient(user_role=state["user_role"])

    mcp_res = mcp_client.call_tool_sync(
        "run_readonly_query",
        {
            "sql": exec_sql,
            "user_role": state["user_role"],
            "question_context": state["question"],
            "max_rows": policy.max_row_limit,
            "params": sql_params if sql_params else None,
        },
    )

    success = bool(mcp_res.get("success"))
    row_count = int(mcp_res.get("row_count", 0))
    elapsed_ms = float(mcp_res.get("execution_time_ms", 0.0))

    steps = _append_step(
        state,
        "execute_readonly_query",
        "completed" if success else "error",
        f"Executed via official MCP `run_readonly_query` on 'datapilot_readonly' in {elapsed_ms}ms ({row_count} rows).",
    )
    return {
        "status": "completed" if success else "error",
        "validated_sql": state.get("validated_sql") or mcp_res.get("executed_sql") or exec_sql,
        "explain_cost": mcp_res.get("explain_cost") or state.get("explain_cost") or {},
        "columns": mcp_res.get("columns", []),
        "rows": mcp_res.get("rows", []),
        "row_count": row_count,
        "execution_time_ms": elapsed_ms,
        "executed_at": _utc_iso(),
        "mcp_tool_calls": [
            *state.get("mcp_tool_calls", []),
            *[t.model_dump() for t in mcp_client.trace],
        ],
        "workflow_steps": steps,
    }


def node_validate_returned_data(state: AgentWorkflowState) -> dict[str, Any]:
    """Profiles returned PostgreSQL rows using Pandas DataFrame validation & statistical analysis."""
    clean_rows, profile = validate_and_profile_results(
        columns=state.get("columns", []),
        rows=state.get("rows", []),
    )
    anom_note = f" | {len(profile.anomalies_detected)} anomaly note(s)" if profile.anomalies_detected else " | 0 data anomalies"
    steps = _append_step(
        state,
        "validate_returned_data",
        "completed",
        f"Pandas DataFrame verified {profile.row_count} sanitized rows across {profile.column_count} columns{anom_note}.",
    )
    return {
        "rows": clean_rows,
        "row_count": len(clean_rows),
        "data_profile": profile.model_dump(),
        "workflow_steps": steps,
    }


def node_generate_visualisation(state: AgentWorkflowState) -> dict[str, Any]:
    rec = recommend_chart(
        question=state["question"],
        columns=state.get("columns", []),
        rows=state.get("rows", []),
    )
    steps = _append_step(
        state,
        "generate_visualisation",
        "completed",
        f"Selected chart_type='{rec.chart_type}' ({rec.reason})",
    )
    return {
        "chart_recommendation": rec.model_dump(),
        "workflow_steps": steps,
    }


def node_explain_findings(state: AgentWorkflowState) -> dict[str, Any]:
    plan_obj = SQLPlanOutput(**state.get("plan", {}))
    direct_answer, findings, caveats = synthesize_grounded_explanation(
        question=state["question"],
        plan=plan_obj,
        columns=state.get("columns", []),
        rows=state.get("rows", []),
        data_profile=state.get("data_profile"),
    )

    val_dict = state.get("sql_validation", {})
    tables_used = val_dict.get("tables_accessed", [])
    metrics_used = state.get("matched_metric_ids", [])

    citations: list[dict[str, Any]] = []
    for tbl in tables_used:
        citations.append(
            {
                "type": "database_table",
                "source": f"public.{tbl}",
                "detail": f"Queried via read-only aggregation ({state.get('row_count', 0)} result rows returned).",
            }
        )
    for mid in metrics_used:
        mdef = SEMANTIC_METRICS.get(mid)
        if mdef:
            citations.append(
                {
                    "type": "semantic_metric",
                    "source": mdef.name,
                    "detail": f"Formula: {mdef.formula} | Filters: {', '.join(mdef.required_filters) or 'None'}",
                }
            )
            if mdef.known_limitations not in caveats:
                caveats.append(f"Metric Limitation ({mdef.name}): {mdef.known_limitations}")

    for flt in state.get("filters_applied", []):
        citations.append(
            {
                "type": "applied_filter",
                "source": "SQL Predicate",
                "detail": flt,
            }
        )

    steps = _append_step(
        state,
        "explain_findings",
        "completed",
        f"Synthesized grounded response with {len(findings)} findings and {len(citations)} traceable citations.",
    )
    return {
        "direct_answer": direct_answer,
        "key_findings": findings,
        "citations": citations,
        "caveats": caveats,
        "workflow_steps": steps,
    }


def build_nl2sql_graph():
    """Compiles the 12-node LangGraph StateGraph for DataPilot AI with preview-before-execution branching."""
    builder = StateGraph(AgentWorkflowState)

    builder.add_node("understand_question", node_understand_question)
    builder.add_node("identify_metrics", node_identify_metrics)
    builder.add_node("resolve_entities_dates", node_resolve_entities_dates)
    builder.add_node("request_clarification", node_request_clarification)
    builder.add_node("inspect_schema", node_inspect_schema)
    builder.add_node("retrieve_metrics", node_retrieve_metrics)
    builder.add_node("generate_sql", node_generate_sql)
    builder.add_node("parse_validate_sql", node_parse_validate_sql)
    builder.add_node("check_permissions_safety", node_check_permissions_safety)
    builder.add_node("prepare_sql_preview", node_prepare_sql_preview)
    builder.add_node("explain_security_rejection", node_explain_security_rejection)
    builder.add_node("execute_readonly_query", node_execute_readonly_query)
    builder.add_node("validate_returned_data", node_validate_returned_data)
    builder.add_node("generate_visualisation", node_generate_visualisation)
    builder.add_node("explain_findings", node_explain_findings)

    builder.add_edge(START, "understand_question")
    builder.add_edge("understand_question", "identify_metrics")
    builder.add_edge("identify_metrics", "resolve_entities_dates")
    builder.add_conditional_edges(
        "resolve_entities_dates",
        route_after_resolution,
        {
            "request_clarification": "request_clarification",
            "inspect_schema": "inspect_schema",
        },
    )
    builder.add_edge("request_clarification", END)
    builder.add_edge("inspect_schema", "retrieve_metrics")
    builder.add_edge("retrieve_metrics", "generate_sql")
    builder.add_edge("generate_sql", "parse_validate_sql")
    builder.add_edge("parse_validate_sql", "check_permissions_safety")
    builder.add_conditional_edges(
        "check_permissions_safety",
        route_after_security,
        {
            "explain_security_rejection": "explain_security_rejection",
            "prepare_sql_preview": "prepare_sql_preview",
            "execute_readonly_query": "execute_readonly_query",
        },
    )
    builder.add_edge("explain_security_rejection", END)
    builder.add_edge("prepare_sql_preview", END)
    builder.add_edge("execute_readonly_query", "validate_returned_data")
    builder.add_edge("validate_returned_data", "generate_visualisation")
    builder.add_edge("generate_visualisation", "explain_findings")
    builder.add_edge("explain_findings", END)

    return builder.compile()


nl2sql_graph = build_nl2sql_graph()


def run_analyst_workflow(
    question: str,
    user_role: str = "executive",
    session_id: str = "sess-default",
    conversation_history: list[dict[str, Any]] | None = None,
    preview_only: bool = False,
    approved_sql: str | None = None,
) -> dict[str, Any]:
    """Executes the compiled LangGraph NL2SQL workflow (full run or SQL preview-before-execution)."""
    initial_state: AgentWorkflowState = {
        "request_id": get_request_id(),
        "session_id": session_id,
        "user_role": user_role,
        "question": question,
        "preview_only": preview_only,
        "approved_sql": approved_sql,
        "conversation_history": conversation_history or [],
        "workflow_steps": [],
        "mcp_tool_calls": [],
    }
    final_state = nl2sql_graph.invoke(initial_state)

    return {
        "request_id": final_state.get("request_id"),
        "session_id": session_id,
        "user_role": user_role,
        "status": final_state.get("status", "completed"),
        "question": question,
        "direct_answer": final_state.get("direct_answer", ""),
        "key_findings": final_state.get("key_findings", []),
        "metric_definitions_used": final_state.get("metric_definitions", []),
        "filters_applied": final_state.get("filters_applied", []),
        "date_range_label": final_state.get("plan", {}).get("date_range_label", "Full Approved History"),
        "start_date": final_state.get("plan", {}).get("start_date"),
        "end_date": final_state.get("plan", {}).get("end_date"),
        "generated_sql": final_state.get("validated_sql") or final_state.get("generated_sql"),
        "parameterized_sql": final_state.get("validated_param_sql") or final_state.get("parameterized_sql"),
        "sql_params": final_state.get("sql_params", {}),
        "sql_validation": final_state.get("sql_validation", {}),
        "explain_cost": final_state.get("explain_cost", {}),
        "data_profile": final_state.get("data_profile"),
        "database_sources": final_state.get("sql_validation", {}).get("tables_accessed", []),
        "executed_at": final_state.get("executed_at") or _utc_iso(),
        "execution_time_ms": final_state.get("execution_time_ms", 0.0),
        "row_count": final_state.get("row_count", 0),
        "columns": final_state.get("columns", []),
        "rows": final_state.get("rows", []),
        "chart_recommendation": final_state.get("chart_recommendation"),
        "citations": final_state.get("citations", []),
        "caveats": final_state.get("caveats", []),
        "clarification_question": final_state.get("clarification_question"),
        "clarification_options": final_state.get("clarification_options", []),
        "workflow_steps": final_state.get("workflow_steps", []),
        "mcp_tool_calls": final_state.get("mcp_tool_calls", []),
        "provider_info": final_state.get("provider_info", {}),
    }
