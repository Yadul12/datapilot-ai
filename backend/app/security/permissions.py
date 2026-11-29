"""Role-based data access permissions, rate limiting, and persistent token budget governance."""

from collections import defaultdict
from datetime import datetime, timezone
import json
import time
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func

from app.core.config import get_settings
from app.db.data_dictionary import APPROVED_WAREHOUSE_TABLES
from app.db.session import AdminSessionLocal
from app.models.governance import QueryAuditLog, RolePermissionConfig

settings = get_settings()


class RolePolicy(BaseModel):
    role_name: str
    display_name: str
    description: str
    allowed_tables: list[str]
    max_row_limit: int
    allow_pii_columns: bool
    allow_export: bool
    token_budget_daily: int


DEFAULT_ROLE_POLICIES: dict[str, RolePolicy] = {
    "executive": RolePolicy(
        role_name="executive",
        display_name="Executive Leadership",
        description="Full read-only analytical access across all 13 approved warehouse tables.",
        allowed_tables=list(APPROVED_WAREHOUSE_TABLES),
        max_row_limit=500,
        allow_pii_columns=False,
        allow_export=True,
        token_budget_daily=100000,
    ),
    "bi_analyst": RolePolicy(
        role_name="bi_analyst",
        display_name="Senior BI Analyst",
        description="Full read-only analytical access across commercial, marketing, and supply chain domains.",
        allowed_tables=list(APPROVED_WAREHOUSE_TABLES),
        max_row_limit=500,
        allow_pii_columns=False,
        allow_export=True,
        token_budget_daily=75000,
    ),
    "marketing_manager": RolePolicy(
        role_name="marketing_manager",
        display_name="Performance Marketing Manager",
        description="Scoped access to marketing campaigns, spend, sessions, and attributed order metrics.",
        allowed_tables=[
            "campaigns",
            "marketing_spend",
            "sessions",
            "orders",
            "order_items",
            "customers",
            "products",
            "brands",
            "categories",
        ],
        max_row_limit=250,
        allow_pii_columns=False,
        allow_export=True,
        token_budget_daily=50000,
    ),
    "supply_chain_ops": RolePolicy(
        role_name="supply_chain_ops",
        display_name="Supply Chain & Inventory Planner",
        description="Scoped access to inventory, purchase orders, suppliers, outlets, and SKU catalog.",
        allowed_tables=[
            "inventory",
            "purchase_orders",
            "suppliers",
            "products",
            "brands",
            "categories",
            "retail_outlets",
            "order_items",
            "orders",
        ],
        max_row_limit=300,
        allow_pii_columns=False,
        allow_export=True,
        token_budget_daily=50000,
    ),
    "restricted_viewer": RolePolicy(
        role_name="restricted_viewer",
        display_name="Restricted Merchandising Viewer",
        description="Restricted access to catalog tables only (products, brands, categories).",
        allowed_tables=["products", "brands", "categories"],
        max_row_limit=100,
        allow_pii_columns=False,
        allow_export=False,
        token_budget_daily=15000,
    ),
}


def get_role_policy(role_name: str) -> RolePolicy:
    """Fetches active role policy from database or falls back to default policy."""
    normalized = (role_name or "executive").lower().strip()
    try:
        with AdminSessionLocal() as db:
            row = db.query(RolePermissionConfig).filter(RolePermissionConfig.role_name == normalized).first()
            if row:
                return RolePolicy(
                    role_name=row.role_name,
                    display_name=row.display_name,
                    description=row.description,
                    allowed_tables=json.loads(row.allowed_tables_json),
                    max_row_limit=row.max_row_limit,
                    allow_pii_columns=row.allow_pii_columns,
                    allow_export=row.allow_export,
                    token_budget_daily=row.token_budget_daily,
                )
    except Exception:
        pass
    return DEFAULT_ROLE_POLICIES.get(normalized, DEFAULT_ROLE_POLICIES["executive"])


def get_persistent_role_tokens_today(role_name: str) -> int:
    """Computes total LLM/NL2SQL tokens recorded in PostgreSQL audit logs for the role today (UTC)."""
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
    try:
        with AdminSessionLocal() as db:
            total = (
                db.query(func.coalesce(func.sum(QueryAuditLog.tokens_used), 0))
                .filter(
                    QueryAuditLog.user_role == role_name,
                    QueryAuditLog.created_at >= today_start,
                )
                .scalar()
            )
            return int(total or 0)
    except Exception:
        return 0


class RateLimiterAndTokenTracker:
    """Sliding window rate limiter and persistent + session token budget tracker."""

    def __init__(self) -> None:
        self._requests: dict[str, list[float]] = defaultdict(list)
        self._tokens_by_session: dict[str, int] = defaultdict(int)
        self._tokens_by_role: dict[str, int] = defaultdict(int)

    def check_rate_limit(self, client_key: str) -> tuple[bool, int]:
        now = time.time()
        window_start = now - 60.0
        timestamps = [t for t in self._requests[client_key] if t > window_start]
        self._requests[client_key] = timestamps
        if len(timestamps) >= settings.RATE_LIMIT_PER_MINUTE:
            return False, 0
        self._requests[client_key].append(now)
        remaining = max(0, settings.RATE_LIMIT_PER_MINUTE - len(self._requests[client_key]))
        return True, remaining

    def check_and_record_tokens(
        self,
        session_id: str,
        role_name: str,
        tokens: int,
        role_daily_budget: int,
    ) -> dict[str, Any]:
        self._tokens_by_session[session_id] += tokens
        self._tokens_by_role[role_name] += tokens
        session_used = self._tokens_by_session[session_id]
        db_role_used = get_persistent_role_tokens_today(role_name)
        role_used = max(self._tokens_by_role[role_name], db_role_used + tokens)
        within_budget = (
            session_used <= settings.TOKEN_BUDGET_PER_SESSION
            and role_used <= role_daily_budget
        )
        return {
            "session_tokens_used": session_used,
            "session_token_budget": settings.TOKEN_BUDGET_PER_SESSION,
            "role_tokens_used": role_used,
            "role_token_budget": role_daily_budget,
            "within_budget": within_budget,
        }


governance_tracker = RateLimiterAndTokenTracker()
