"""Initial DataPilot AI Business Data Warehouse and Governance Schema

Revision ID: 001_initial_warehouse
Revises: None
Create Date: 2026-11-28 19:15:00
"""
from typing import Sequence, Union

from alembic import op

from app.db.session import Base
import app.models  # noqa: F401

revision: str = "001_initial_warehouse"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    # Ensure datapilot_readonly role exists and has SELECT strictly on the 13 approved warehouse tables
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'datapilot_readonly') THEN
                CREATE ROLE datapilot_readonly WITH LOGIN PASSWORD 'datapilot_readonly_pass';
            END IF;
        END
        $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO datapilot_readonly;")
    approved_tables = [
        "brands",
        "categories",
        "suppliers",
        "products",
        "customers",
        "retail_outlets",
        "campaigns",
        "orders",
        "order_items",
        "sessions",
        "marketing_spend",
        "inventory",
        "purchase_orders",
    ]
    for tbl in approved_tables:
        op.execute(f"GRANT SELECT ON TABLE public.{tbl} TO datapilot_readonly;")
    # Explicitly revoke any access to governance tables from datapilot_readonly
    gov_tables = [
        "dp_gov_query_audit_logs",
        "dp_gov_saved_reports",
        "dp_gov_role_permissions",
        "dp_gov_datasources",
    ]
    for gtbl in gov_tables:
        op.execute(f"REVOKE ALL ON TABLE public.{gtbl} FROM datapilot_readonly;")


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
