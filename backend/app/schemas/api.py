"""Typed API Request and Response Schemas for DataPilot AI."""

from typing import Any
from pydantic import BaseModel, Field


class AnalystAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000, description="Natural language business question.")
    user_role: str = Field(default="executive", description="Active RBAC user role.")
    session_id: str = Field(default="sess-enterprise-01", description="Conversation session ID.")
    preview_only: bool = Field(
        default=False,
        description="If true, displays generated SQL, AST validation, and PostgreSQL EXPLAIN cost before executing.",
    )
    approved_sql: str | None = Field(
        default=None,
        description="Optional user-approved SQL query to execute after preview confirmation.",
    )
    conversation_history: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Previous conversation turns for contextual follow-up resolution.",
    )


class ValidateSQLRequest(BaseModel):
    sql: str = Field(..., min_length=1, description="SQL statement to validate.")
    user_role: str = Field(default="executive", description="Active RBAC user role.")


class ExecuteSQLRequest(BaseModel):
    sql: str = Field(..., min_length=6, description="Read-only SQL statement to validate and execute.")
    user_role: str = Field(default="executive", description="Active RBAC user role.")
    question_title: str = Field(default="Custom Read-Only SQL Analysis", description="Title for chart recommendation.")
    session_id: str = Field(default="sess-sql-workbench", description="Session identifier.")
    params: dict[str, Any] | None = Field(default=None, description="Optional named bind parameters.")


class MCPInvokeRequest(BaseModel):
    tool_name: str = Field(..., description="Name of the official MCP tool to invoke.")
    arguments: dict[str, Any] = Field(default_factory=dict, description="Tool input arguments.")


class CreateReportRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    category: str = Field(default="Executive Analysis")
    question: str
    direct_answer: str
    findings: list[str] = Field(default_factory=list)
    sql_query: str
    metrics: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    chart_config: dict[str, Any] = Field(default_factory=dict)
    data_rows: list[dict[str, Any]] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)
    created_by_role: str = Field(default="executive")


class UpdateRolePolicyRequest(BaseModel):
    allowed_tables: list[str]
    max_row_limit: int = Field(default=500, ge=10, le=500)
    allow_pii_columns: bool = False
    allow_export: bool = True
    token_budget_daily: int = Field(default=50000, ge=1000, le=500000)


class UpdateDataSourceRequest(BaseModel):
    statement_timeout_ms: int = Field(default=5000, ge=500, le=30000)
    max_rows: int = Field(default=500, ge=10, le=500)
    is_active: bool = True
