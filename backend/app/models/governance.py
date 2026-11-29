from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class QueryAuditLog(Base):
    """Stores complete audit trail of every NL2SQL / MCP query and security validation decision."""

    __tablename__ = "dp_gov_query_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_role: Mapped[str] = mapped_column(String(48), nullable=False, default="executive")
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="ai_analyst")  # ai_analyst, mcp_tool, eval
    question: Mapped[str] = mapped_column(Text, nullable=False)
    generated_sql: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True
    )  # approved, blocked, clarification_needed, execution_error
    block_reasons_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics_used_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    tables_accessed_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    filters_applied_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    execution_time_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    llm_provider: Mapped[str] = mapped_column(String(48), nullable=False, default="deterministic_demo")
    tokens_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chart_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    direct_answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    result_preview_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class SavedReport(Base):
    """Stores saved executive analyses and reports with full SQL, chart config, and export data."""

    __tablename__ = "dp_gov_saved_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="Executive Analysis")
    question: Mapped[str] = mapped_column(Text, nullable=False)
    direct_answer: Mapped[str] = mapped_column(Text, nullable=False)
    findings_json: Mapped[str] = mapped_column(Text, nullable=False)
    sql_query: Mapped[str] = mapped_column(Text, nullable=False)
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False)
    filters_json: Mapped[str] = mapped_column(Text, nullable=False)
    chart_config_json: Mapped[str] = mapped_column(Text, nullable=False)
    data_rows_json: Mapped[str] = mapped_column(Text, nullable=False)
    caveats_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_role: Mapped[str] = mapped_column(String(48), nullable=False, default="executive")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class RolePermissionConfig(Base):
    """Stores role-based data access policies for enterprise governance."""

    __tablename__ = "dp_gov_role_permissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role_name: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_tables_json: Mapped[str] = mapped_column(Text, nullable=False)
    max_row_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    allow_pii_columns: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    allow_export: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    token_budget_daily: Mapped[int] = mapped_column(Integer, nullable=False, default=50000)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class DataSourceConfig(Base):
    """Stores approved warehouse schema configuration and read-only enforcement state."""

    __tablename__ = "dp_gov_datasources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    engine_type: Mapped[str] = mapped_column(String(48), nullable=False, default="PostgreSQL 16")
    schema_name: Mapped[str] = mapped_column(String(64), nullable=False, default="public")
    readonly_role: Mapped[str] = mapped_column(String(64), nullable=False, default="datapilot_readonly")
    statement_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=5000)
    max_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    approved_tables_json: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_synthetic_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
