"""Read-only SQL Execution Service with PostgreSQL EXPLAIN cost gating, parameterization, and audit logging."""

from datetime import date, datetime, timezone
from decimal import Decimal
import json
import time
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import get_logger, get_request_id
from app.db.session import AdminSessionLocal, readonly_connection
from app.models.governance import DataSourceConfig, QueryAuditLog
from app.security.permissions import get_role_policy
from app.security.sql_guard import (
    SQLValidationResult,
    sanitize_untrusted_rows,
    validate_and_secure_sql,
)

settings = get_settings()
logger = get_logger("datapilot.query_executor")


class ExplainCostEstimate(BaseModel):
    estimated_total_cost: float = 0.0
    estimated_startup_cost: float = 0.0
    estimated_rows: int = 0
    within_cost_limit: bool = True
    max_allowed_cost: float = 500000.0
    plan_node_type: str = "Unknown"
    error: str | None = None


class QueryExecutionResult(BaseModel):
    success: bool
    validation: SQLValidationResult
    executed_sql: str | None = None
    bound_params: dict[str, Any] = Field(default_factory=dict)
    explain_cost: ExplainCostEstimate | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    execution_time_ms: float = 0.0
    error_message: str | None = None
    executed_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    database_role: str = "datapilot_readonly"


def _serialize_value(val: Any) -> Any:
    if isinstance(val, Decimal):
        return float(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def _get_effective_datasource_limits() -> tuple[int, int]:
    """Reads live statement timeout & max row cap configured in Administration."""
    try:
        with AdminSessionLocal() as db:
            ds = db.query(DataSourceConfig).filter(DataSourceConfig.is_active.is_(True)).first()
            if ds:
                return int(ds.statement_timeout_ms), int(ds.max_rows)
    except Exception:
        pass
    return settings.SQL_QUERY_TIMEOUT_MS, settings.SQL_MAX_ROWS


def run_explain_cost_check(
    safe_sql: str,
    params: dict[str, Any] | None = None,
    timeout_ms: int | None = None,
) -> ExplainCostEstimate:
    """Runs PostgreSQL EXPLAIN (FORMAT JSON) under datapilot_readonly to estimate planner cost before execution."""
    max_cost = settings.SQL_MAX_EXPLAIN_COST
    try:
        with readonly_connection(timeout_ms=timeout_ms or settings.SQL_QUERY_TIMEOUT_MS) as conn:
            plan_json = conn.execute(text(f"EXPLAIN (FORMAT JSON) {safe_sql}"), params or {}).scalar()
            if isinstance(plan_json, str):
                plan_data = json.loads(plan_json)
            else:
                plan_data = plan_json
            top_plan = plan_data[0]["Plan"]
            total_cost = float(top_plan.get("Total Cost", 0.0))
            startup_cost = float(top_plan.get("Startup Cost", 0.0))
            est_rows = int(top_plan.get("Plan Rows", 0))
            node_type = str(top_plan.get("Node Type", "Unknown"))
            return ExplainCostEstimate(
                estimated_total_cost=round(total_cost, 2),
                estimated_startup_cost=round(startup_cost, 2),
                estimated_rows=est_rows,
                within_cost_limit=total_cost <= max_cost,
                max_allowed_cost=max_cost,
                plan_node_type=node_type,
            )
    except Exception as exc:
        logger.warning(f"EXPLAIN cost pre-check warning: {exc}")
        return ExplainCostEstimate(
            within_cost_limit=True,
            max_allowed_cost=max_cost,
            error=str(exc),
        )


def execute_validated_readonly_query(
    sql: str,
    user_role: str = "executive",
    question: str = "Direct read-only query",
    session_id: str = "sess-direct",
    source: str = "mcp_tool",
    params: dict[str, Any] | None = None,
    metrics_used: list[str] | None = None,
    filters_applied: list[str] | None = None,
    llm_provider: str = "deterministic_demo",
    tokens_used: int = 0,
    chart_type: str | None = None,
    direct_answer: str | None = None,
    record_audit: bool = True,
) -> QueryExecutionResult:
    """Validates SQL via SQLGlot, gates via PostgreSQL EXPLAIN cost check, and executes on datapilot_readonly."""
    role_policy = get_role_policy(user_role)
    ds_timeout_ms, ds_max_rows = _get_effective_datasource_limits()
    effective_max_rows = min(role_policy.max_row_limit or ds_max_rows, ds_max_rows, settings.SQL_MAX_ROWS)

    validation = validate_and_secure_sql(
        raw_sql=sql,
        allowed_tables=role_policy.allowed_tables,
        max_rows=effective_max_rows,
        allow_pii=role_policy.allow_pii_columns,
    )

    if not validation.is_valid or not validation.safe_sql:
        err_msg = "; ".join(validation.violations) or "SQL validation failed."
        logger.warning(
            f"SQL blocked for role={user_role}: {err_msg}",
            extra={"extra_data": {"sql": sql, "violations": validation.violations}},
        )
        if record_audit:
            _write_audit_log(
                session_id=session_id,
                user_role=user_role,
                source=source,
                question=question,
                generated_sql=sql,
                validation_status="blocked",
                block_reasons=validation.violations,
                metrics_used=metrics_used or [],
                tables_accessed=validation.tables_accessed,
                filters_applied=filters_applied or [],
                row_count=0,
                execution_time_ms=0.0,
                llm_provider=llm_provider,
                tokens_used=tokens_used,
                chart_type=None,
                direct_answer=None,
                result_preview=[],
                error_message=err_msg,
            )
        return QueryExecutionResult(
            success=False,
            validation=validation,
            executed_sql=None,
            bound_params=params or {},
            error_message=err_msg,
        )

    # Pre-flight PostgreSQL EXPLAIN query cost safeguard
    explain_res = run_explain_cost_check(validation.safe_sql, params=params, timeout_ms=ds_timeout_ms)
    if not explain_res.within_cost_limit:
        cost_err = (
            f"PostgreSQL EXPLAIN cost safeguard rejected query: estimated planner cost "
            f"({explain_res.estimated_total_cost:,.1f}) exceeds maximum allowed ({explain_res.max_allowed_cost:,.1f})."
        )
        validation.violations.append(cost_err)
        validation.is_valid = False
        if record_audit:
            _write_audit_log(
                session_id=session_id,
                user_role=user_role,
                source=source,
                question=question,
                generated_sql=validation.safe_sql,
                validation_status="blocked",
                block_reasons=[cost_err],
                metrics_used=metrics_used or [],
                tables_accessed=validation.tables_accessed,
                filters_applied=filters_applied or [],
                row_count=0,
                execution_time_ms=0.0,
                llm_provider=llm_provider,
                tokens_used=tokens_used,
                chart_type=None,
                direct_answer=None,
                result_preview=[],
                error_message=cost_err,
            )
        return QueryExecutionResult(
            success=False,
            validation=validation,
            executed_sql=validation.safe_sql,
            bound_params=params or {},
            explain_cost=explain_res,
            error_message=cost_err,
        )

    validation.security_checks_passed.append("postgres_explain_cost_gate_check")

    t0 = time.perf_counter()
    try:
        with readonly_connection(timeout_ms=ds_timeout_ms) as conn:
            result = conn.execute(text(validation.safe_sql), params or {})
            columns = list(result.keys())
            raw_rows = [
                {col: _serialize_value(val) for col, val in zip(columns, row)}
                for row in result.fetchall()
            ]
            clean_rows = sanitize_untrusted_rows(raw_rows)
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        logger.info(
            f"Executed read-only query in {elapsed_ms}ms returning {len(clean_rows)} rows (EXPLAIN cost={explain_res.estimated_total_cost})",
            extra={
                "extra_data": {
                    "role": user_role,
                    "tables": validation.tables_accessed,
                    "row_count": len(clean_rows),
                    "execution_time_ms": elapsed_ms,
                    "explain_cost": explain_res.estimated_total_cost,
                }
            },
        )
        if record_audit:
            _write_audit_log(
                session_id=session_id,
                user_role=user_role,
                source=source,
                question=question,
                generated_sql=validation.safe_sql,
                validation_status="approved",
                block_reasons=[],
                metrics_used=metrics_used or [],
                tables_accessed=validation.tables_accessed,
                filters_applied=filters_applied or [],
                row_count=len(clean_rows),
                execution_time_ms=elapsed_ms,
                llm_provider=llm_provider,
                tokens_used=tokens_used,
                chart_type=chart_type,
                direct_answer=direct_answer,
                result_preview=clean_rows[:5],
                error_message=None,
            )
        return QueryExecutionResult(
            success=True,
            validation=validation,
            executed_sql=validation.safe_sql,
            bound_params=params or {},
            explain_cost=explain_res,
            columns=columns,
            rows=clean_rows,
            row_count=len(clean_rows),
            execution_time_ms=elapsed_ms,
        )
    except Exception as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        err_str = f"Database execution error: {exc}"
        logger.error(err_str)
        if record_audit:
            _write_audit_log(
                session_id=session_id,
                user_role=user_role,
                source=source,
                question=question,
                generated_sql=validation.safe_sql,
                validation_status="execution_error",
                block_reasons=[],
                metrics_used=metrics_used or [],
                tables_accessed=validation.tables_accessed,
                filters_applied=filters_applied or [],
                row_count=0,
                execution_time_ms=elapsed_ms,
                llm_provider=llm_provider,
                tokens_used=tokens_used,
                chart_type=None,
                direct_answer=None,
                result_preview=[],
                error_message=err_str,
            )
        return QueryExecutionResult(
            success=False,
            validation=validation,
            executed_sql=validation.safe_sql,
            bound_params=params or {},
            explain_cost=explain_res,
            execution_time_ms=elapsed_ms,
            error_message=err_str,
        )


def _write_audit_log(
    session_id: str,
    user_role: str,
    source: str,
    question: str,
    generated_sql: str | None,
    validation_status: str,
    block_reasons: list[str],
    metrics_used: list[str],
    tables_accessed: list[str],
    filters_applied: list[str],
    row_count: int,
    execution_time_ms: float,
    llm_provider: str,
    tokens_used: int,
    chart_type: str | None,
    direct_answer: str | None,
    result_preview: list[dict[str, Any]],
    error_message: str | None,
) -> int | None:
    try:
        with AdminSessionLocal() as db:
            entry = QueryAuditLog(
                request_id=get_request_id(),
                session_id=session_id,
                user_role=user_role,
                source=source,
                question=question,
                generated_sql=generated_sql,
                validation_status=validation_status,
                block_reasons_json=json.dumps(block_reasons),
                metrics_used_json=json.dumps(metrics_used),
                tables_accessed_json=json.dumps(tables_accessed),
                filters_applied_json=json.dumps(filters_applied),
                row_count=row_count,
                execution_time_ms=execution_time_ms,
                llm_provider=llm_provider,
                tokens_used=tokens_used,
                chart_type=chart_type,
                direct_answer=direct_answer,
                result_preview_json=json.dumps(result_preview, default=str),
                error_message=error_message,
                created_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
            db.add(entry)
            db.commit()
            db.refresh(entry)
            return entry.id
    except Exception as exc:
        logger.error(f"Failed to record query audit log: {exc}")
        return None
