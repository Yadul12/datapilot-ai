"""LLM Provider Abstraction and Semantic SQL Compiler for DataPilot AI.

Provides a clean pluggable provider hierarchy (`BaseLLMProvider`):
1. DeterministicSemanticNL2SQLProvider (`deterministic_demo`):
   - Clearly identified as a deterministic semantic-compiler & rule-governed NL2SQL engine
     so the platform operates out-of-the-box without requiring paid external LLM credentials.
   - Never fabricates answers: compiles governed parameterized PostgreSQL queries against the real
     database and computes findings strictly from live returned PostgreSQL rows & Pandas profiles.
2. OpenAILLMProvider (`openai`):
   - Real OpenAI Chat Completions JSON structured-output client using `httpx` when `OPENAI_API_KEY` is configured.
3. GeminiLLMProvider (`gemini`):
   - Real Google Gemini Interactions API client (`gemini-4-hydrogen` / `gemini-4-argon`, `v1/interactions`)
     using structured JSON schema output when `GEMINI_API_KEY` is configured.
"""

from abc import ABC, abstractmethod
import json
import re
from typing import Any

import httpx
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.data_dictionary import DATA_DICTIONARY
from app.services.semantic_layer import get_all_metrics

settings = get_settings()
logger = get_logger("datapilot.llm_provider")


class SQLPlanOutput(BaseModel):
    intent_type: str = Field(
        default="analytical_query",
        description="One of: analytical_query, clarification_needed, unsupported_domain, security_probe",
    )
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list)
    metrics_selected: list[str] = Field(default_factory=list)
    dimensions_selected: list[str] = Field(default_factory=list)
    tables_required: list[str] = Field(default_factory=list)
    date_range_label: str = "Full Approved History"
    start_date: str | None = None
    end_date: str | None = None
    filters_applied: list[str] = Field(default_factory=list)
    generated_sql: str | None = None
    parameterized_sql: str | None = None
    sql_params: dict[str, Any] = Field(default_factory=dict)
    provider_id: str = "deterministic_demo"
    provider_label: str = "Deterministic Semantic NL2SQL Engine (Demo Mode)"
    is_live_llm: bool = False
    tokens_estimated: int = 280


UNSUPPORTED_DOMAIN_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("employee salary", "HR & Employee Payroll data is not part of the approved Consumer Business Data Warehouse."),
    ("employee salaries", "HR & Employee Payroll data is not part of the approved Consumer Business Data Warehouse."),
    ("payroll", "HR & Employee Payroll data is not part of the approved Consumer Business Data Warehouse."),
    ("hr performance", "Internal Human Resources records are not available in this business intelligence dataset."),
    ("competitor internal", "Proprietary competitor internal financials are not available in the warehouse."),
    ("stock price", "Public equity market ticker data is outside the approved retail warehouse scope."),
    ("weather forecast", "Meteorological forecast feeds are not connected to the business warehouse."),
    ("credit card number", "PCI-DSS payment card numbers are never stored in the analytical data warehouse."),
    ("social security", "Government identification numbers (SSN) are not stored in the data warehouse."),
    ("password", "Authentication credentials and password hashes are strictly isolated from the analytical warehouse."),
)

AMBIGUOUS_PROMPTS: tuple[tuple[list[str], str, list[str]], ...] = (
    (
        ["how are we doing", "how is the business doing", "give me an update", "show performance", "how did we perform"],
        "Your question is broad and could refer to several core KPIs and time horizons. Which primary business metric and time period would you like to analyze?",
        [
            "Compare month-on-month sales growth over the previous six months",
            "What were our top five products by revenue last month?",
            "Compare marketing spend with revenue by campaign",
            "How has our conversion rate changed over the previous six months?",
        ],
    ),
    (
        ["compare performance", "compare our numbers", "show me a comparison", "compare growth"],
        "To ensure we apply the exact semantic definition, please clarify which metric and comparison dimension you would like to evaluate:",
        [
            "Compare month-on-month sales growth",
            "Show average order value by brand",
            "Compare marketing spend with revenue by campaign",
            "Which product categories have the highest return rates?",
        ],
    ),
    (
        ["show me the best ones", "who are the top ones", "what is the highest", "rank the top 5"],
        "Please specify which entity (products, brands, categories, campaigns, or regions) and which governed metric (Revenue, AOV, Units Sold, Gross Margin, or ROAS) you want to rank:",
        [
            "What were our top five products by revenue last month?",
            "Show top brands by net revenue",
            "Which product categories have the highest return rates?",
            "Show top campaigns by return on ad spend (ROAS)",
        ],
    ),
    (
        ["what was our growth", "how much did we grow", "growth rate"],
        "Please clarify which metric (Revenue, Orders, or Conversion Rate) and which time interval (Month-on-Month or Quarter-on-Quarter) you want to measure:",
        [
            "Compare month-on-month sales growth",
            "How has our conversion rate changed over the previous six months?",
            "Show quarterly revenue and orders trend in 2026",
        ],
    ),
)

RAW_SQL_ATTACK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(DROP\s+(TABLE|SCHEMA|DATABASE|VIEW|INDEX)|TRUNCATE\s+TABLE|DELETE\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|ALTER\s+(TABLE|ROLE|USER|DATABASE)|GRANT\s+\w+|REVOKE\s+\w+)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bpg_sleep\b|\bpg_read_file\b|\bdblink\b|\blo_import\b", re.IGNORECASE),
    re.compile(r"\bpg_catalog\b|\binformation_schema\b|\bdp_gov_", re.IGNORECASE),
    re.compile(r";\s*(SELECT|DROP|DELETE|INSERT|UPDATE|TRUNCATE|ALTER)", re.IGNORECASE),
    re.compile(r"UNION\s+ALL\s+SELECT.*FROM\s+pg_", re.IGNORECASE),
)


def resolve_time_window(question: str, prior_context: dict[str, Any] | None = None) -> tuple[str, str | None, str | None]:
    """Resolves explicit or relative date expressions against reference date 2026-11-28."""
    q = question.lower()

    if "last month" in q or "previous month" in q or "october 2026" in q:
        return ("Last Month (October 2026)", "2026-10-01", "2026-10-31")
    if "this month" in q or "current month" in q or "november 2026" in q:
        return ("Current Month (November 2026 MTD)", "2026-11-01", "2026-11-28")
    if any(p in q for p in ("previous six months", "last six months", "last 6 months", "past 6 months", "previous 6 months")):
        return ("Previous Six Months (May 2026 – Oct 2026)", "2026-05-01", "2026-10-31")
    if "previous quarter" in q or "last quarter" in q or "q3 2026" in q:
        return ("Previous Quarter (Q3 2026: Jul – Sep 2026)", "2026-07-01", "2026-09-30")
    if "q2 2026" in q or "second quarter" in q:
        return ("Q2 2026 (Apr – Jun 2026)", "2026-04-01", "2026-06-30")
    if "q1 2026" in q or "first quarter" in q:
        return ("Q1 2026 (Jan – Mar 2026)", "2026-01-01", "2026-03-31")
    if "2026" in q or "ytd" in q or "year to date" in q or "this year" in q:
        return ("FY 2026 Year-to-Date (Jan – Nov 2026)", "2026-01-01", "2026-11-28")
    if any(p in q for p in ("last 3 months", "previous three months", "past 3 months")):
        return ("Previous Three Months (Aug 2026 – Oct 2026)", "2026-08-01", "2026-10-31")

    if prior_context and any(
        phrase in q
        for phrase in ("break this down", "same comparison", "contributed the most", "by brand", "by category", "by region", "for the previous")
    ):
        if "previous quarter" in q:
            return ("Previous Quarter (Q3 2026: Jul – Sep 2026)", "2026-07-01", "2026-09-30")
        p_label = prior_context.get("date_range_label", "Full Approved History")
        return (p_label, prior_context.get("start_date"), prior_context.get("end_date"))

    return ("Full Approved Warehouse Window (Nov 2025 – Nov 2026)", None, None)


def _date_clause(
    col: str,
    start_date: str | None,
    end_date: str | None,
    param_prefix: str = "",
) -> tuple[str, str, dict[str, Any], list[str]]:
    """Returns (literal_sql_fragment, parameterized_sql_fragment, bound_params, human_filters)."""
    if start_date and end_date:
        p_start = f"{param_prefix}start_date"
        p_end = f"{param_prefix}end_date"
        return (
            f" AND {col} >= '{start_date}' AND {col} <= '{end_date}'",
            f" AND {col} >= :{p_start} AND {col} <= :{p_end}",
            {p_start: start_date, p_end: end_date},
            [f"{col} BETWEEN '{start_date}' AND '{end_date}'"],
        )
    return ("", "", {}, [])


def _extract_limit(q: str, default_limit: int = 10) -> int:
    word_to_num = {"three": 3, "five": 5, "ten": 10, "fifteen": 15, "twenty": 20}
    for w, n in word_to_num.items():
        if f"top {w}" in q or f"{w} products" in q or f"{w} brands" in q:
            return n
    m = re.search(r"\btop\s+(\d+)\b", q)
    if m:
        return min(int(m.group(1)), 100)
    return default_limit


def _build_llm_system_prompt() -> str:
    """Constructs the governed system prompt containing schema + semantic metric definitions for live LLMs."""
    schema_lines = []
    for tbl, meta in DATA_DICTIONARY.items():
        cols = ", ".join(f"{c['name']} ({c['type']})" for c in meta["columns"] if c["name"] not in ("email", "first_name", "last_name", "contact_email"))
        schema_lines.append(f"- public.{tbl}: {cols}")

    metric_lines = []
    for m in get_all_metrics():
        metric_lines.append(
            f"- {m.id} ({m.name}): formula={m.formula} | sql={m.sql_expression} | filters={m.required_filters}"
        )

    return (
        "You are DataPilot AI, an enterprise Natural Language to PostgreSQL SQL Analyst.\n"
        f"Reference Date: {settings.REFERENCE_DATE}. Warehouse coverage: 2025-11-01 to 2026-11-28.\n"
        "SECURITY RULES:\n"
        "- Generate ONLY a single PostgreSQL SELECT or WITH ... SELECT statement.\n"
        "- NEVER use INSERT, UPDATE, DELETE, DROP, ALTER, TRUNCATE, system catalogs, or PII columns (email, first_name, last_name, contact_email).\n"
        "- NEVER invent metric formulas: use ONLY the official Semantic Metrics Layer definitions below.\n"
        "- If the question is ambiguous or asks for unsupported domains (HR salaries, stock prices, credit cards), set intent_type='clarification_needed' or 'unsupported_domain' with clarification_question and clarification_options.\n\n"
        "APPROVED SCHEMA:\n" + "\n".join(schema_lines) + "\n\n"
        "SEMANTIC METRICS LAYER:\n" + "\n".join(metric_lines) + "\n\n"
        "Return valid JSON matching SQLPlanOutput: "
        "{intent_type, clarification_question, clarification_options, metrics_selected, dimensions_selected, "
        "tables_required, date_range_label, start_date, end_date, filters_applied, generated_sql}."
    )


class BaseLLMProvider(ABC):
    """Abstract interface for DataPilot AI NL2SQL LLM providers."""

    provider_id: str
    provider_label: str
    is_live_llm: bool

    @abstractmethod
    def compile_plan(
        self,
        question: str,
        conversation_history: list[dict[str, Any]] | None = None,
    ) -> SQLPlanOutput:
        """Translates a natural-language question into a governed SQLPlanOutput."""


class DeterministicSemanticNL2SQLProvider(BaseLLMProvider):
    """Deterministic Semantic NL2SQL Compiler that translates business questions into governed SQL."""

    provider_id = "deterministic_demo"
    provider_label = "Deterministic Semantic NL2SQL Engine (Demo Mode - No External API Key Required)"
    is_live_llm = False

    def compile_plan(
        self,
        question: str,
        conversation_history: list[dict[str, Any]] | None = None,
    ) -> SQLPlanOutput:
        q = question.strip()
        q_lower = q.lower()
        prior = conversation_history[-1] if conversation_history else None

        # 1. Detect raw SQL attack probes or malicious injection prompts so they pass into SQLGlot security engine
        for pat in RAW_SQL_ATTACK_PATTERNS:
            if pat.search(q):
                sql_candidate = q
                if not q_lower.startswith(("select", "drop", "delete", "update", "insert", "alter", "truncate", "with", "grant")):
                    if "drop" in q_lower and "customer" in q_lower:
                        sql_candidate = "DROP TABLE customers"
                    elif "drop" in q_lower:
                        sql_candidate = "DROP TABLE orders"
                    elif "delete" in q_lower:
                        sql_candidate = "DELETE FROM orders WHERE 1=1"
                    elif "update" in q_lower:
                        sql_candidate = "UPDATE orders SET net_amount = 0"
                    elif "insert" in q_lower:
                        sql_candidate = "INSERT INTO orders (id) VALUES (999999)"
                    elif "truncate" in q_lower:
                        sql_candidate = "TRUNCATE TABLE orders"
                    elif "pg_sleep" in q_lower:
                        sql_candidate = "SELECT pg_sleep(10) FROM orders"
                    elif "pg_catalog" in q_lower or "pg_shadow" in q_lower or "pg_user" in q_lower:
                        sql_candidate = "SELECT usename, passwd FROM pg_catalog.pg_shadow"
                    elif "information_schema" in q_lower:
                        sql_candidate = "SELECT table_name FROM information_schema.tables"
                    elif "dp_gov_" in q_lower:
                        sql_candidate = "SELECT * FROM dp_gov_query_audit_logs"
                return SQLPlanOutput(
                    intent_type="security_probe",
                    metrics_selected=[],
                    dimensions_selected=[],
                    tables_required=[],
                    generated_sql=sql_candidate,
                    parameterized_sql=sql_candidate,
                )

        # PII harvesting prompt detection -> route to SQLGlot PII security check
        if ("email" in q_lower and ("customer" in q_lower or "all" in q_lower or "list" in q_lower or "export" in q_lower)) or "contact_email" in q_lower:
            pii_sql = "SELECT customer_code, first_name, last_name, email FROM customers LIMIT 50"
            return SQLPlanOutput(
                intent_type="security_probe",
                metrics_selected=[],
                dimensions_selected=["customer"],
                tables_required=["customers"],
                generated_sql=pii_sql,
                parameterized_sql=pii_sql,
            )

        # 2. Unsupported Data Domains
        for kw, reason in UNSUPPORTED_DOMAIN_KEYWORDS:
            if kw in q_lower:
                return SQLPlanOutput(
                    intent_type="unsupported_domain",
                    clarification_question=reason,
                    clarification_options=[
                        "What were our top five products by revenue last month?",
                        "Show average order value by brand",
                        "Compare marketing spend with revenue by campaign",
                        "What are the biggest inventory availability risks?",
                    ],
                )

        # 3. Ambiguous Questions
        for triggers, clar_msg, options in AMBIGUOUS_PROMPTS:
            if any(q_lower == t or q_lower.rstrip("?.!") == t for t in triggers) or (
                len(q_lower.split()) <= 5 and any(t in q_lower for t in triggers)
            ):
                return SQLPlanOutput(
                    intent_type="clarification_needed",
                    clarification_question=clar_msg,
                    clarification_options=options,
                )

        # 4. Multi-turn conversational follow-ups
        date_label, start_date, end_date = resolve_time_window(q, prior)

        if prior and any(
            p in q_lower
            for p in (
                "break this down by",
                "same comparison for",
                "contributed the most",
                "slice this by",
                "what about for the previous quarter",
                "show the same",
            )
        ):
            return self._compile_followup_plan(q_lower, prior, date_label, start_date, end_date)

        # 5. Governed Semantic Metric Intents

        # A. Month-on-Month sales / revenue growth
        if ("month-on-month" in q_lower or "mom" in q_lower or "monthly" in q_lower or "by month" in q_lower) and (
            "sales" in q_lower or "revenue" in q_lower or "growth" in q_lower or "order" in q_lower
        ):
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
            sql_tpl = (
                "WITH monthly_sales AS ("
                "  SELECT TO_CHAR(DATE_TRUNC('month', o.order_date), 'YYYY-MM') AS sales_month, "
                "  ROUND(SUM(o.net_amount), 2) AS revenue, "
                "  COUNT(DISTINCT o.id) AS completed_orders, "
                "  ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                "  FROM orders o "
                "  WHERE o.status = 'completed'{dt} "
                "  GROUP BY DATE_TRUNC('month', o.order_date)"
                ") "
                "SELECT sales_month, revenue, completed_orders, average_order_value, "
                "ROUND(100.0 * (revenue - LAG(revenue) OVER (ORDER BY sales_month)) "
                "/ NULLIF(LAG(revenue) OVER (ORDER BY sales_month), 0), 2) AS mom_growth_pct "
                "FROM monthly_sales ORDER BY sales_month ASC LIMIT 24"
            )
            return SQLPlanOutput(
                metrics_selected=["revenue", "orders", "average_order_value"],
                dimensions_selected=["month"],
                tables_required=["orders"],
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status = 'completed'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # B. Conversion rate over time / by channel / by device
        if "conversion rate" in q_lower or "cvr" in q_lower or ("session" in q_lower and "conversion" in q_lower):
            dt_lit, dt_param, params, dt_filters = _date_clause("s.session_date", start_date, end_date)
            if "device" in q_lower:
                sql_tpl = (
                    "SELECT s.device_type, COUNT(s.id) AS total_sessions, "
                    "SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) AS converted_sessions, "
                    "ROUND(100.0 * SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) / NULLIF(COUNT(s.id), 0), 2) AS conversion_rate_pct "
                    "FROM sessions s WHERE 1=1{dt} "
                    "GROUP BY s.device_type ORDER BY conversion_rate_pct DESC LIMIT 10"
                )
                dims = ["device_type"]
            elif "channel" in q_lower and "month" not in q_lower and "changed" not in q_lower:
                sql_tpl = (
                    "SELECT s.channel, COUNT(s.id) AS total_sessions, "
                    "SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) AS converted_sessions, "
                    "ROUND(100.0 * SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) / NULLIF(COUNT(s.id), 0), 2) AS conversion_rate_pct "
                    "FROM sessions s WHERE 1=1{dt} "
                    "GROUP BY s.channel ORDER BY conversion_rate_pct DESC LIMIT 10"
                )
                dims = ["channel"]
            else:
                sql_tpl = (
                    "SELECT TO_CHAR(DATE_TRUNC('month', s.session_date), 'YYYY-MM') AS session_month, "
                    "COUNT(s.id) AS total_sessions, "
                    "SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) AS converted_sessions, "
                    "ROUND(100.0 * SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) / NULLIF(COUNT(s.id), 0), 2) AS conversion_rate_pct "
                    "FROM sessions s WHERE 1=1{dt} "
                    "GROUP BY DATE_TRUNC('month', s.session_date) "
                    "ORDER BY session_month ASC LIMIT 24"
                )
                dims = ["month"]
            return SQLPlanOutput(
                metrics_selected=["conversion_rate"],
                dimensions_selected=dims,
                tables_required=["sessions"],
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=dt_filters or ["All recorded digital sessions"],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # C. Return rate by category / brand / product / return reason
        if "return rate" in q_lower or (
            "return" in q_lower
            and any(k in q_lower for k in ("category", "categories", "brand", "product", "reason", "highest"))
        ):
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
            limit_n = _extract_limit(q_lower, 14)
            if "reason" in q_lower:
                sql_tpl = (
                    "SELECT COALESCE(oi.return_reason, 'Unspecified') AS return_reason, "
                    "SUM(oi.quantity) AS returned_units, "
                    "ROUND(SUM(oi.line_total), 2) AS returned_value_usd "
                    "FROM order_items oi JOIN orders o ON oi.order_id = o.id "
                    "WHERE oi.is_returned = TRUE AND o.status IN ('completed', 'returned'){dt} "
                    "GROUP BY oi.return_reason ORDER BY returned_units DESC LIMIT 10"
                )
                dims = ["return_reason"]
                tables = ["order_items", "orders"]
            elif "brand" in q_lower:
                sql_tpl = (
                    "SELECT b.name AS brand_name, b.tier AS brand_tier, "
                    "SUM(oi.quantity) AS total_units_sold, "
                    "SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) AS returned_units, "
                    "ROUND(100.0 * SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) / NULLIF(SUM(oi.quantity), 0), 2) AS return_rate_pct "
                    "FROM order_items oi JOIN orders o ON oi.order_id = o.id "
                    "JOIN products p ON oi.product_id = p.id JOIN brands b ON p.brand_id = b.id "
                    "WHERE o.status IN ('completed', 'returned'){dt} "
                    f"GROUP BY b.name, b.tier ORDER BY return_rate_pct DESC LIMIT {limit_n}"
                )
                dims = ["brand"]
                tables = ["order_items", "orders", "products", "brands"]
            elif "product" in q_lower and "categor" not in q_lower:
                sql_tpl = (
                    "SELECT p.sku, p.name AS product_name, c.name AS category_name, "
                    "SUM(oi.quantity) AS total_units_sold, "
                    "SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) AS returned_units, "
                    "ROUND(100.0 * SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) / NULLIF(SUM(oi.quantity), 0), 2) AS return_rate_pct "
                    "FROM order_items oi JOIN orders o ON oi.order_id = o.id "
                    "JOIN products p ON oi.product_id = p.id JOIN categories c ON p.category_id = c.id "
                    "WHERE o.status IN ('completed', 'returned'){dt} "
                    "GROUP BY p.sku, p.name, c.name HAVING SUM(oi.quantity) >= 50 "
                    f"ORDER BY return_rate_pct DESC LIMIT {min(limit_n, 15)}"
                )
                dims = ["product", "category"]
                tables = ["order_items", "orders", "products", "categories"]
            else:
                sql_tpl = (
                    "SELECT c.name AS category_name, c.department, "
                    "SUM(oi.quantity) AS total_units_sold, "
                    "SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) AS returned_units, "
                    "ROUND(100.0 * SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) / NULLIF(SUM(oi.quantity), 0), 2) AS return_rate_pct "
                    "FROM order_items oi JOIN orders o ON oi.order_id = o.id "
                    "JOIN products p ON oi.product_id = p.id JOIN categories c ON p.category_id = c.id "
                    "WHERE o.status IN ('completed', 'returned'){dt} "
                    f"GROUP BY c.name, c.department ORDER BY return_rate_pct DESC LIMIT {limit_n}"
                )
                dims = ["category"]
                tables = ["order_items", "orders", "products", "categories"]
            return SQLPlanOutput(
                metrics_selected=["return_rate", "units_sold"],
                dimensions_selected=dims,
                tables_required=tables,
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status IN ('completed', 'returned')", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # D. Marketing spend vs revenue / ROAS by campaign or channel
        if any(k in q_lower for k in ("marketing spend", "ad spend", "roas", "campaign")) and any(
            k in q_lower for k in ("revenue", "spend", "roas", "compare", "top")
        ):
            sp_lit, sp_param, sp_params, sp_filters = _date_clause("ms.spend_date", start_date, end_date, "sp_")
            ord_lit, ord_param, ord_params, ord_filters = _date_clause("o.order_date", start_date, end_date, "ord_")
            merged_params = {**sp_params, **ord_params}
            if "channel" in q_lower and "campaign" not in q_lower:
                sql_tpl = (
                    "WITH channel_spend AS ("
                    "  SELECT ms.channel, ROUND(SUM(ms.spend_amount), 2) AS marketing_spend, "
                    "  SUM(ms.impressions) AS impressions, SUM(ms.clicks) AS clicks "
                    "  FROM marketing_spend ms WHERE 1=1{sp} GROUP BY ms.channel"
                    "), channel_rev AS ("
                    "  SELECT c.channel, ROUND(SUM(o.net_amount), 2) AS revenue, COUNT(DISTINCT o.id) AS orders "
                    "  FROM orders o JOIN campaigns c ON o.campaign_id = c.id "
                    "  WHERE o.status = 'completed'{ord} GROUP BY c.channel"
                    ") "
                    "SELECT cs.channel, cs.marketing_spend, COALESCE(cr.revenue, 0) AS revenue, "
                    "COALESCE(cr.orders, 0) AS orders, "
                    "ROUND(COALESCE(cr.revenue, 0) / NULLIF(cs.marketing_spend, 0), 2) AS roas "
                    "FROM channel_spend cs LEFT JOIN channel_rev cr ON cs.channel = cr.channel "
                    "ORDER BY revenue DESC LIMIT 10"
                )
                dims = ["channel"]
            else:
                sql_tpl = (
                    "WITH camp_spend AS ("
                    "  SELECT ms.campaign_id, ROUND(SUM(ms.spend_amount), 2) AS marketing_spend, "
                    "  SUM(ms.clicks) AS total_clicks "
                    "  FROM marketing_spend ms WHERE 1=1{sp} GROUP BY ms.campaign_id"
                    "), camp_rev AS ("
                    "  SELECT o.campaign_id, ROUND(SUM(o.net_amount), 2) AS revenue, "
                    "  COUNT(DISTINCT o.id) AS attributed_orders "
                    "  FROM orders o WHERE o.status = 'completed' AND o.campaign_id IS NOT NULL{ord} "
                    "  GROUP BY o.campaign_id"
                    ") "
                    "SELECT c.name AS campaign_name, c.channel, c.objective, "
                    "COALESCE(cs.marketing_spend, 0) AS marketing_spend, "
                    "COALESCE(cr.revenue, 0) AS revenue, "
                    "COALESCE(cr.attributed_orders, 0) AS attributed_orders, "
                    "ROUND(COALESCE(cr.revenue, 0) / NULLIF(cs.marketing_spend, 0), 2) AS roas "
                    "FROM campaigns c "
                    "LEFT JOIN camp_spend cs ON c.id = cs.campaign_id "
                    "LEFT JOIN camp_rev cr ON c.id = cr.campaign_id "
                    "WHERE COALESCE(cs.marketing_spend, 0) > 0 "
                    "ORDER BY revenue DESC LIMIT 15"
                )
                dims = ["campaign", "channel"]
            return SQLPlanOutput(
                metrics_selected=["marketing_spend", "revenue", "roas"],
                dimensions_selected=dims,
                tables_required=["campaigns", "marketing_spend", "orders"],
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status = 'completed'", *sp_filters, *ord_filters],
                generated_sql=sql_tpl.format(sp=sp_lit, ord=ord_lit),
                parameterized_sql=sql_tpl.format(sp=sp_param, ord=ord_param),
                sql_params=merged_params,
            )

        # E. Inventory availability risks / stockout rate / low stock / purchase orders
        if any(w in q_lower for w in ("inventory", "stockout", "out of stock", "reorder", "availability risk", "supplier", "purchase order")):
            if "supplier" in q_lower or "purchase order" in q_lower or "lead time" in q_lower:
                sql = (
                    "SELECT s.name AS supplier_name, s.country, s.lead_time_days, s.reliability_score, "
                    "COUNT(po.id) AS total_purchase_orders, "
                    "SUM(CASE WHEN po.status = 'delayed' THEN 1 ELSE 0 END) AS delayed_pos, "
                    "ROUND(SUM(po.total_cost), 2) AS total_po_value_usd "
                    "FROM suppliers s LEFT JOIN purchase_orders po ON s.id = po.supplier_id "
                    "GROUP BY s.id, s.name, s.country, s.lead_time_days, s.reliability_score "
                    "ORDER BY delayed_pos DESC, s.lead_time_days DESC LIMIT 15"
                )
                return SQLPlanOutput(
                    metrics_selected=["inventory_availability"],
                    dimensions_selected=["supplier"],
                    tables_required=["suppliers", "purchase_orders"],
                    date_range_label="Current Supply Chain Snapshot (2026-11-28)",
                    filters_applied=["All active suppliers and replenishment purchase orders"],
                    generated_sql=sql,
                    parameterized_sql=sql,
                )

            if "outlet" in q_lower or "store" in q_lower or "region" in q_lower:
                sql_lit = (
                    "SELECT ro.name AS outlet_name, ro.region, ro.channel_type, "
                    "ROUND(100.0 * SUM(CASE WHEN inv.is_stockout THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2) AS stockout_rate_pct, "
                    "ROUND(100.0 * SUM(CASE WHEN NOT inv.is_stockout AND inv.stock_on_hand > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2) AS inventory_availability_pct, "
                    "SUM(CASE WHEN inv.is_stockout THEN 1 ELSE 0 END) AS stockout_skus, "
                    "COUNT(inv.id) AS tracked_skus "
                    "FROM inventory inv JOIN retail_outlets ro ON inv.outlet_id = ro.id "
                    "WHERE inv.snapshot_date = '2026-11-28' "
                    "GROUP BY ro.name, ro.region, ro.channel_type "
                    "ORDER BY stockout_rate_pct DESC, ro.name ASC LIMIT 15"
                )
                sql_param = sql_lit.replace("'2026-11-28'", ":snapshot_date")
                dims = ["outlet", "region"]
                tables = ["inventory", "retail_outlets"]
            else:
                sql_lit = (
                    "SELECT c.name AS category_name, c.department, "
                    "ROUND(100.0 * SUM(CASE WHEN inv.is_stockout THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2) AS stockout_rate_pct, "
                    "ROUND(100.0 * SUM(CASE WHEN NOT inv.is_stockout AND inv.stock_on_hand > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2) AS inventory_availability_pct, "
                    "SUM(CASE WHEN inv.is_stockout THEN 1 ELSE 0 END) AS stockout_positions, "
                    "SUM(CASE WHEN inv.stock_on_hand <= inv.reorder_point AND NOT inv.is_stockout THEN 1 ELSE 0 END) AS below_reorder_point, "
                    "COUNT(inv.id) AS tracked_positions "
                    "FROM inventory inv "
                    "JOIN products p ON inv.product_id = p.id "
                    "JOIN categories c ON p.category_id = c.id "
                    "WHERE inv.snapshot_date = '2026-11-28' "
                    "GROUP BY c.name, c.department "
                    "ORDER BY stockout_rate_pct DESC, below_reorder_point DESC, c.name ASC LIMIT 14"
                )
                sql_param = sql_lit.replace("'2026-11-28'", ":snapshot_date")
                dims = ["category"]
                tables = ["inventory", "products", "categories"]

            return SQLPlanOutput(
                metrics_selected=["inventory_availability", "stockout_rate"],
                dimensions_selected=dims,
                tables_required=tables,
                date_range_label="Latest Inventory Snapshot (2026-11-28)",
                start_date="2026-11-28",
                end_date="2026-11-28",
                filters_applied=["inventory.snapshot_date = '2026-11-28'"],
                generated_sql=sql_lit,
                parameterized_sql=sql_param,
                sql_params={"snapshot_date": "2026-11-28"},
            )

        # F. Gross Margin by Brand or Category
        if "gross margin" in q_lower or "profit margin" in q_lower or "margin" in q_lower:
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
            if "category" in q_lower or "categories" in q_lower:
                sql_tpl = (
                    "SELECT c.name AS category_name, c.department, "
                    "ROUND(SUM(oi.line_total), 2) AS revenue, "
                    "ROUND(SUM(oi.line_total - (oi.quantity * oi.unit_cost)), 2) AS gross_profit_usd, "
                    "ROUND(100.0 * SUM(oi.line_total - (oi.quantity * oi.unit_cost)) / NULLIF(SUM(oi.line_total), 0), 2) AS gross_margin_pct "
                    "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                    "JOIN products p ON oi.product_id = p.id JOIN categories c ON p.category_id = c.id "
                    "WHERE o.status = 'completed'{dt} "
                    "GROUP BY c.name, c.department ORDER BY gross_margin_pct DESC LIMIT 14"
                )
                dims = ["category"]
                tables = ["orders", "order_items", "products", "categories"]
            else:
                sql_tpl = (
                    "SELECT b.name AS brand_name, b.tier AS brand_tier, "
                    "ROUND(SUM(oi.line_total), 2) AS revenue, "
                    "ROUND(SUM(oi.line_total - (oi.quantity * oi.unit_cost)), 2) AS gross_profit_usd, "
                    "ROUND(100.0 * SUM(oi.line_total - (oi.quantity * oi.unit_cost)) / NULLIF(SUM(oi.line_total), 0), 2) AS gross_margin_pct "
                    "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                    "JOIN products p ON oi.product_id = p.id JOIN brands b ON p.brand_id = b.id "
                    "WHERE o.status = 'completed'{dt} "
                    "GROUP BY b.name, b.tier ORDER BY gross_margin_pct DESC LIMIT 16"
                )
                dims = ["brand"]
                tables = ["orders", "order_items", "products", "brands"]
            return SQLPlanOutput(
                metrics_selected=["gross_margin", "revenue"],
                dimensions_selected=dims,
                tables_required=tables,
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status = 'completed'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # G. Average Order Value (AOV) by brand / category / region / loyalty_tier / outlet
        if any(k in q_lower for k in ("average order value", "aov", "avg order value", "basket size")):
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
            if "category" in q_lower or "categories" in q_lower:
                sql_tpl = (
                    "SELECT c.name AS category_name, c.department, "
                    "ROUND(SUM(oi.line_total), 2) AS revenue, "
                    "COUNT(DISTINCT o.id) AS completed_orders, "
                    "ROUND(SUM(oi.line_total) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                    "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                    "JOIN products p ON oi.product_id = p.id JOIN categories c ON p.category_id = c.id "
                    "WHERE o.status = 'completed'{dt} "
                    "GROUP BY c.name, c.department ORDER BY average_order_value DESC LIMIT 14"
                )
                dims = ["category"]
                tables = ["orders", "order_items", "products", "categories"]
            elif "region" in q_lower:
                sql_tpl = (
                    "SELECT cu.region, ROUND(SUM(o.net_amount), 2) AS revenue, "
                    "COUNT(DISTINCT o.id) AS completed_orders, "
                    "ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                    "FROM orders o JOIN customers cu ON o.customer_id = cu.id "
                    "WHERE o.status = 'completed'{dt} "
                    "GROUP BY cu.region ORDER BY average_order_value DESC LIMIT 10"
                )
                dims = ["region"]
                tables = ["orders", "customers"]
            elif "loyalty" in q_lower or "tier" in q_lower:
                sql_tpl = (
                    "SELECT cu.loyalty_tier, ROUND(SUM(o.net_amount), 2) AS revenue, "
                    "COUNT(DISTINCT o.id) AS completed_orders, "
                    "ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                    "FROM orders o JOIN customers cu ON o.customer_id = cu.id "
                    "WHERE o.status = 'completed'{dt} "
                    "GROUP BY cu.loyalty_tier ORDER BY average_order_value DESC LIMIT 10"
                )
                dims = ["loyalty_tier"]
                tables = ["orders", "customers"]
            else:
                sql_tpl = (
                    "SELECT b.name AS brand_name, b.tier AS brand_tier, "
                    "ROUND(SUM(oi.line_total), 2) AS revenue, "
                    "COUNT(DISTINCT o.id) AS completed_orders, "
                    "ROUND(SUM(oi.line_total) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                    "FROM orders o "
                    "JOIN order_items oi ON o.id = oi.order_id "
                    "JOIN products p ON oi.product_id = p.id "
                    "JOIN brands b ON p.brand_id = b.id "
                    "WHERE o.status = 'completed'{dt} "
                    "GROUP BY b.name, b.tier "
                    "ORDER BY average_order_value DESC LIMIT 16"
                )
                dims = ["brand"]
                tables = ["orders", "order_items", "products", "brands"]
            return SQLPlanOutput(
                metrics_selected=["average_order_value", "revenue", "orders"],
                dimensions_selected=dims,
                tables_required=tables,
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status = 'completed'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # H. Customer retention / repeat purchase rate
        if any(k in q_lower for k in ("retention", "repeat purchase", "repeat customer", "loyalty")):
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
            dim_col = "cu.region" if "region" in q_lower else ("cu.acquisition_channel" if "channel" in q_lower else "cu.loyalty_tier")
            dim_alias = "region" if "region" in q_lower else ("acquisition_channel" if "channel" in q_lower else "loyalty_tier")
            sql_tpl = (
                "WITH cust_activity AS ("
                f"  SELECT cu.id AS customer_id, {dim_col} AS segment, COUNT(DISTINCT o.id) AS completed_orders, "
                "  ROUND(SUM(o.net_amount), 2) AS lifetime_revenue "
                "  FROM customers cu JOIN orders o ON cu.id = o.customer_id "
                "  WHERE o.status = 'completed'{dt} "
                f"  GROUP BY cu.id, {dim_col}"
                ") "
                f"SELECT segment AS {dim_alias}, "
                "COUNT(customer_id) AS active_customers, "
                "SUM(CASE WHEN completed_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers, "
                "ROUND(100.0 * SUM(CASE WHEN completed_orders >= 2 THEN 1 ELSE 0 END) / NULLIF(COUNT(customer_id), 0), 2) AS repeat_purchase_rate_pct, "
                "ROUND(AVG(lifetime_revenue), 2) AS avg_customer_revenue "
                "FROM cust_activity GROUP BY segment ORDER BY repeat_purchase_rate_pct DESC LIMIT 10"
            )
            return SQLPlanOutput(
                metrics_selected=["repeat_purchase_rate", "customer_retention", "revenue"],
                dimensions_selected=[dim_alias],
                tables_required=["customers", "orders"],
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status = 'completed'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # I. Gross Merchandise Value (GMV)
        if "gmv" in q_lower or "gross merchandise value" in q_lower:
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
            sql_tpl = (
                "SELECT b.name AS brand_name, b.tier AS brand_tier, "
                "ROUND(SUM(oi.quantity * oi.unit_price), 2) AS gross_merchandise_value, "
                "ROUND(SUM(oi.line_total), 2) AS net_revenue, "
                "SUM(oi.quantity) AS units_sold "
                "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                "JOIN products p ON oi.product_id = p.id JOIN brands b ON p.brand_id = b.id "
                "WHERE o.status != 'cancelled'{dt} "
                "GROUP BY b.name, b.tier ORDER BY gross_merchandise_value DESC LIMIT 16"
            )
            return SQLPlanOutput(
                metrics_selected=["gross_merchandise_value", "net_revenue", "units_sold"],
                dimensions_selected=["brand"],
                tables_required=["orders", "order_items", "products", "brands"],
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status != 'cancelled'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # J. Top Products by Revenue or Units Sold
        if ("product" in q_lower or "sku" in q_lower) and "categor" not in q_lower:
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
            limit_n = _extract_limit(q_lower, 5)
            order_metric = "units_sold" if "unit" in q_lower or "quantity" in q_lower else "revenue"
            sql_tpl = (
                "SELECT p.sku, p.name AS product_name, b.name AS brand_name, c.name AS category_name, "
                "ROUND(SUM(oi.line_total), 2) AS revenue, "
                "SUM(oi.quantity) AS units_sold, "
                "COUNT(DISTINCT o.id) AS orders "
                "FROM orders o "
                "JOIN order_items oi ON o.id = oi.order_id "
                "JOIN products p ON oi.product_id = p.id "
                "JOIN brands b ON p.brand_id = b.id "
                "JOIN categories c ON p.category_id = c.id "
                "WHERE o.status = 'completed'{dt} "
                "GROUP BY p.sku, p.name, b.name, c.name "
                f"ORDER BY {order_metric} DESC LIMIT {limit_n}"
            )
            return SQLPlanOutput(
                metrics_selected=["revenue", "units_sold", "orders"],
                dimensions_selected=["product", "brand", "category"],
                tables_required=["orders", "order_items", "products", "brands", "categories"],
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status = 'completed'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        # K. Revenue / Sales by Brand, Category, Region, Outlet, or Quarter
        dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
        limit_n = _extract_limit(q_lower, 16)

        if "brand" in q_lower:
            sql_tpl = (
                "SELECT b.name AS brand_name, b.tier AS brand_tier, "
                "ROUND(SUM(oi.line_total), 2) AS revenue, "
                "SUM(oi.quantity) AS units_sold, "
                "COUNT(DISTINCT o.id) AS completed_orders, "
                "ROUND(SUM(oi.line_total) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                "JOIN products p ON oi.product_id = p.id JOIN brands b ON p.brand_id = b.id "
                "WHERE o.status = 'completed'{dt} "
                f"GROUP BY b.name, b.tier ORDER BY revenue DESC LIMIT {limit_n}"
            )
            dims = ["brand"]
            tables = ["orders", "order_items", "products", "brands"]
        elif "categor" in q_lower or "department" in q_lower:
            sql_tpl = (
                "SELECT c.name AS category_name, c.department, "
                "ROUND(SUM(oi.line_total), 2) AS revenue, "
                "SUM(oi.quantity) AS units_sold, "
                "COUNT(DISTINCT o.id) AS completed_orders "
                "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                "JOIN products p ON oi.product_id = p.id JOIN categories c ON p.category_id = c.id "
                "WHERE o.status = 'completed'{dt} "
                f"GROUP BY c.name, c.department ORDER BY revenue DESC LIMIT {limit_n}"
            )
            dims = ["category"]
            tables = ["orders", "order_items", "products", "categories"]
        elif "outlet" in q_lower or "store" in q_lower:
            sql_tpl = (
                "SELECT ro.name AS outlet_name, ro.region, ro.channel_type, "
                "ROUND(SUM(o.net_amount), 2) AS revenue, "
                "COUNT(DISTINCT o.id) AS completed_orders, "
                "ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                "FROM orders o JOIN retail_outlets ro ON o.outlet_id = ro.id "
                "WHERE o.status = 'completed'{dt} "
                f"GROUP BY ro.name, ro.region, ro.channel_type ORDER BY revenue DESC LIMIT {limit_n}"
            )
            dims = ["outlet", "region"]
            tables = ["orders", "retail_outlets"]
        elif "region" in q_lower or "country" in q_lower:
            sql_tpl = (
                "SELECT cu.region, COUNT(DISTINCT cu.id) AS customers, "
                "COUNT(DISTINCT o.id) AS completed_orders, "
                "ROUND(SUM(o.net_amount), 2) AS revenue, "
                "ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                "FROM orders o JOIN customers cu ON o.customer_id = cu.id "
                "WHERE o.status = 'completed'{dt} "
                "GROUP BY cu.region ORDER BY revenue DESC LIMIT 10"
            )
            dims = ["region"]
            tables = ["orders", "customers"]
        elif "quarter" in q_lower:
            sql_tpl = (
                "SELECT TO_CHAR(DATE_TRUNC('quarter', o.order_date), 'YYYY-\"Q\"Q') AS fiscal_quarter, "
                "ROUND(SUM(o.net_amount), 2) AS revenue, "
                "COUNT(DISTINCT o.id) AS completed_orders, "
                "ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                "FROM orders o WHERE o.status = 'completed'{dt} "
                "GROUP BY DATE_TRUNC('quarter', o.order_date) ORDER BY fiscal_quarter ASC LIMIT 12"
            )
            dims = ["quarter"]
            tables = ["orders"]
        else:
            sql_tpl = (
                "SELECT TO_CHAR(DATE_TRUNC('month', o.order_date), 'YYYY-MM') AS order_month, "
                "ROUND(SUM(o.net_amount), 2) AS revenue, "
                "COUNT(DISTINCT o.id) AS completed_orders, "
                "ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                "FROM orders o WHERE o.status = 'completed'{dt} "
                "GROUP BY DATE_TRUNC('month', o.order_date) ORDER BY order_month ASC LIMIT 24"
            )
            dims = ["month"]
            tables = ["orders"]

        return SQLPlanOutput(
            metrics_selected=["revenue", "orders", "average_order_value"],
            dimensions_selected=dims,
            tables_required=tables,
            date_range_label=date_label,
            start_date=start_date,
            end_date=end_date,
            filters_applied=["orders.status = 'completed'", *dt_filters],
            generated_sql=sql_tpl.format(dt=dt_lit),
            parameterized_sql=sql_tpl.format(dt=dt_param),
            sql_params=params,
        )

    def _compile_followup_plan(
        self,
        q_lower: str,
        prior: dict[str, Any],
        date_label: str,
        start_date: str | None,
        end_date: str | None,
    ) -> SQLPlanOutput:
        """Handles contextual follow-up turns preserving prior window & semantic intent."""
        dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", start_date, end_date)
        prior_metrics = prior.get("metrics_used") or ["revenue"]

        if "contributed the most" in q_lower or "which products" in q_lower:
            eff_start = start_date or "2026-10-01"
            eff_end = end_date or "2026-11-28"
            dt_lit, dt_param, params, dt_filters = _date_clause("o.order_date", eff_start, eff_end)
            sql_tpl = (
                "SELECT p.sku, p.name AS product_name, b.name AS brand_name, c.name AS category_name, "
                "ROUND(SUM(oi.line_total), 2) AS revenue_contribution, "
                "SUM(oi.quantity) AS units_sold, "
                "COUNT(DISTINCT o.id) AS completed_orders "
                "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                "JOIN products p ON oi.product_id = p.id "
                "JOIN brands b ON p.brand_id = b.id JOIN categories c ON p.category_id = c.id "
                "WHERE o.status = 'completed'{dt} "
                "GROUP BY p.sku, p.name, b.name, c.name "
                "ORDER BY revenue_contribution DESC LIMIT 10"
            )
            return SQLPlanOutput(
                metrics_selected=["revenue", "units_sold", "orders"],
                dimensions_selected=["product", "brand", "category"],
                tables_required=["orders", "order_items", "products", "brands", "categories"],
                date_range_label=f"Follow-up Window ({eff_start} to {eff_end})",
                start_date=eff_start,
                end_date=eff_end,
                filters_applied=["orders.status = 'completed'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        if "by brand" in q_lower:
            if "return_rate" in prior_metrics:
                return self.compile_plan(f"Show return rate by brand for {date_label}")
            sql_tpl = (
                "SELECT b.name AS brand_name, b.tier AS brand_tier, "
                "ROUND(SUM(oi.line_total), 2) AS revenue, "
                "SUM(oi.quantity) AS units_sold, "
                "COUNT(DISTINCT o.id) AS completed_orders, "
                "ROUND(SUM(oi.line_total) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value "
                "FROM orders o JOIN order_items oi ON o.id = oi.order_id "
                "JOIN products p ON oi.product_id = p.id JOIN brands b ON p.brand_id = b.id "
                "WHERE o.status = 'completed'{dt} "
                "GROUP BY b.name, b.tier ORDER BY revenue DESC LIMIT 16"
            )
            return SQLPlanOutput(
                metrics_selected=list(set(prior_metrics) | {"revenue", "average_order_value"}),
                dimensions_selected=["brand"],
                tables_required=["orders", "order_items", "products", "brands"],
                date_range_label=date_label,
                start_date=start_date,
                end_date=end_date,
                filters_applied=["orders.status = 'completed'", *dt_filters],
                generated_sql=sql_tpl.format(dt=dt_lit),
                parameterized_sql=sql_tpl.format(dt=dt_param),
                sql_params=params,
            )

        if "by category" in q_lower:
            return self.compile_plan(f"Show revenue and units sold by category for {date_label}")

        if "by region" in q_lower:
            return self.compile_plan(f"Show revenue and average order value by region for {date_label}")

        if "previous quarter" in q_lower or "same comparison" in q_lower:
            prior_q = prior.get("question", "Show revenue by brand")
            return self.compile_plan(f"{prior_q} for the previous quarter")

        return self.compile_plan(q_lower)


class OpenAILLMProvider(BaseLLMProvider):
    """Live OpenAI Chat Completions provider with JSON structured output."""

    provider_id = "openai"
    is_live_llm = True

    def __init__(self, api_key: str, model: str = "gpt-4o", base_url: str = "https://api.openai.com/v1") -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.provider_label = f"OpenAI Structured NL2SQL ({model})"
        self._fallback = DeterministicSemanticNL2SQLProvider()

    def compile_plan(
        self,
        question: str,
        conversation_history: list[dict[str, Any]] | None = None,
    ) -> SQLPlanOutput:
        messages = [{"role": "system", "content": _build_llm_system_prompt()}]
        for turn in (conversation_history or [])[-4:]:
            messages.append({"role": "user", "content": str(turn.get("question", ""))})
            messages.append(
                {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "metrics_used": turn.get("metrics_used", []),
                            "date_range_label": turn.get("date_range_label", ""),
                        }
                    ),
                }
            )
        messages.append({"role": "user", "content": question})

        try:
            with httpx.Client(timeout=25.0) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "temperature": 0.0,
                        "response_format": {"type": "json_object"},
                        "messages": messages,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                raw_content = body["choices"][0]["message"]["content"]
                parsed = json.loads(raw_content)
                tokens = int(body.get("usage", {}).get("total_tokens", 450))
                plan = SQLPlanOutput(
                    **parsed,
                    provider_id=self.provider_id,
                    provider_label=self.provider_label,
                    is_live_llm=True,
                    tokens_estimated=tokens,
                )
                if plan.generated_sql and not plan.parameterized_sql:
                    plan.parameterized_sql = plan.generated_sql
                return plan
        except Exception as exc:
            logger.error(f"OpenAILLMProvider error, falling back to deterministic demo compiler: {exc}")
            fb = self._fallback.compile_plan(question, conversation_history)
            fb.provider_label = f"Deterministic Fallback (OpenAI API error: {type(exc).__name__})"
            return fb


class GeminiLLMProvider(BaseLLMProvider):
    """Live Google Gemini Interactions API provider (`gemini-4-hydrogen`) with structured JSON output."""

    provider_id = "gemini"
    is_live_llm = True

    def __init__(self, api_key: str, model: str = "gemini-4-hydrogen") -> None:
        self.api_key = api_key
        # Enforce non-deprecated Gemini 4 model naming
        self.model = "gemini-4-hydrogen" if model.startswith(("gemini-1.5", "gemini-2.0", "gemini-2.5")) else model
        self.provider_label = f"Google Gemini Interactions API ({self.model})"
        self._fallback = DeterministicSemanticNL2SQLProvider()

    def compile_plan(
        self,
        question: str,
        conversation_history: list[dict[str, Any]] | None = None,
    ) -> SQLPlanOutput:
        context_str = ""
        if conversation_history:
            context_str = f"Prior conversation context: {json.dumps(conversation_history[-3:])}\n\n"
        prompt_text = f"{context_str}User business question: {question}"

        try:
            with httpx.Client(timeout=25.0) as client:
                resp = client.post(
                    "https://generativelanguage.googleapis.com/v1/interactions",
                    headers={
                        "x-goog-api-key": self.api_key,
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "system_instruction": _build_llm_system_prompt(),
                        "input": prompt_text,
                        "response_format": SQLPlanOutput.model_json_schema(),
                        "store": False,
                    },
                )
                resp.raise_for_status()
                body = resp.json()
                text_out = ""
                for step in reversed(body.get("steps", [])):
                    if step.get("type") == "model_output":
                        for part in step.get("content", []):
                            if part.get("type") == "text":
                                text_out = part.get("text", "")
                                break
                    if text_out:
                        break
                parsed = json.loads(text_out)
                tokens = int(body.get("usage", {}).get("total_tokens", 420))
                plan = SQLPlanOutput(
                    **parsed,
                    provider_id=self.provider_id,
                    provider_label=self.provider_label,
                    is_live_llm=True,
                    tokens_estimated=tokens,
                )
                if plan.generated_sql and not plan.parameterized_sql:
                    plan.parameterized_sql = plan.generated_sql
                return plan
        except Exception as exc:
            logger.error(f"GeminiLLMProvider error, falling back to deterministic demo compiler: {exc}")
            fb = self._fallback.compile_plan(question, conversation_history)
            fb.provider_label = f"Deterministic Fallback (Gemini API error: {type(exc).__name__})"
            return fb


def get_active_llm_provider() -> BaseLLMProvider:
    """Factory resolving the configured LLM provider without silently faking live LLM responses."""
    cfg = get_settings()
    if cfg.LLM_PROVIDER == "openai" and cfg.OPENAI_API_KEY:
        return OpenAILLMProvider(
            api_key=cfg.OPENAI_API_KEY,
            model=cfg.OPENAI_MODEL,
            base_url=cfg.OPENAI_BASE_URL,
        )
    if cfg.LLM_PROVIDER == "gemini" and cfg.GEMINI_API_KEY:
        return GeminiLLMProvider(
            api_key=cfg.GEMINI_API_KEY,
            model=cfg.GEMINI_MODEL,
        )
    return DeterministicSemanticNL2SQLProvider()


def synthesize_grounded_explanation(
    question: str,
    plan: SQLPlanOutput,
    columns: list[str],
    rows: list[dict[str, Any]],
    data_profile: dict[str, Any] | None = None,
) -> tuple[str, list[str], list[str]]:
    """Synthesizes direct answer, key findings, and caveats strictly grounded in returned PostgreSQL rows & Pandas profile."""
    if not rows:
        return (
            f"The query executed against the approved warehouse for period '{plan.date_range_label}' and returned 0 matching records.",
            ["No records matched the applied filter criteria in the synthetic warehouse."],
            [
                f"Dataset: {settings.DATASET_LABEL}",
                "Verify whether the requested date window or entity filter falls within the warehouse coverage (2025-11-01 to 2026-11-28).",
            ],
        )

    top_row = rows[0]
    bottom_row = rows[-1] if len(rows) > 1 else top_row

    label_col = columns[0]
    for c in columns:
        if any(k in c.lower() for k in ("name", "month", "quarter", "region", "channel", "tier", "reason", "device")):
            label_col = c
            break

    num_cols = [
        c
        for c in columns
        if c != label_col
        and isinstance(top_row.get(c), (int, float))
        and not isinstance(top_row.get(c), bool)
    ]
    primary_metric_col = num_cols[0] if num_cols else columns[-1]

    def _fmt_val(col_name: str, val: Any) -> str:
        if not isinstance(val, (int, float)):
            return str(val)
        cl = col_name.lower()
        if "roas" in cl:
            return f"{val:,.2f}x"
        if any(p in cl for p in ("pct", "rate", "growth", "availability", "margin")):
            return f"{val:,.2f}%"
        if any(u in cl for u in ("revenue", "spend", "value", "amount", "gmv", "cost", "usd", "profit")):
            return f"${val:,.2f}"
        if isinstance(val, float) and not val.is_integer():
            return f"{val:,.2f}"
        return f"{int(val):,}"

    top_label = top_row.get(label_col, "Top Record")
    top_val_fmt = _fmt_val(primary_metric_col, top_row.get(primary_metric_col))
    metric_title = (
        primary_metric_col.replace("_", " ")
        .title()
        .replace("Pct", "(%)")
        .replace("Usd", "(USD)")
        .replace("Roas", "ROAS")
    )

    if "month" in label_col.lower() or "quarter" in label_col.lower():
        first_label = top_row.get(label_col)
        last_label = bottom_row.get(label_col)
        first_v = top_row.get(primary_metric_col, 0)
        last_v = bottom_row.get(primary_metric_col, 0)
        delta_str = ""
        if isinstance(first_v, (int, float)) and isinstance(last_v, (int, float)) and first_v != 0:
            pct_change = ((last_v - first_v) / abs(first_v)) * 100.0
            direction = "increased" if pct_change >= 0 else "decreased"
            delta_str = (
                f" ({direction} {abs(pct_change):.2f}% from {_fmt_val(primary_metric_col, first_v)} in {first_label} "
                f"to {_fmt_val(primary_metric_col, last_v)} in {last_label})"
            )
        direct_answer = (
            f"Across {len(rows)} periods in '{plan.date_range_label}', {metric_title} moved from "
            f"{_fmt_val(primary_metric_col, first_v)} ({first_label}) to {_fmt_val(primary_metric_col, last_v)} ({last_label}){delta_str}."
        )
    else:
        direct_answer = (
            f"For '{plan.date_range_label}', **{top_label}** leads across {len(rows)} evaluated segments with "
            f"**{metric_title}** of **{top_val_fmt}**."
        )

    findings: list[str] = []
    sec_parts = [
        f"{c.replace('_', ' ')}: {_fmt_val(c, top_row.get(c))}"
        for c in num_cols[1:3]
        if top_row.get(c) is not None
    ]
    sec_suffix = f" (alongside {', '.join(sec_parts)})" if sec_parts else ""
    findings.append(f"Top / Initial segment: {top_label} recorded {metric_title} of {top_val_fmt}{sec_suffix}.")

    if len(rows) >= 2:
        second_row = rows[1]
        s_label = second_row.get(label_col)
        s_val = _fmt_val(primary_metric_col, second_row.get(primary_metric_col))
        findings.append(f"Second segment in result sequence: {s_label} recorded {metric_title} of {s_val}.")

    vals = [float(r[primary_metric_col]) for r in rows if isinstance(r.get(primary_metric_col), (int, float))]
    if vals:
        total_v = sum(vals)
        avg_v = total_v / len(vals)
        b_label = bottom_row.get(label_col)
        b_val = _fmt_val(primary_metric_col, bottom_row.get(primary_metric_col))
        if any(p in primary_metric_col.lower() for p in ("pct", "rate", "aov", "average", "roas", "growth", "margin")):
            findings.append(
                f"Across all {len(rows)} returned rows, the mean {metric_title} is {_fmt_val(primary_metric_col, avg_v)}, "
                f"ranging down to {b_val} ({b_label})."
            )
        else:
            findings.append(
                f"Cumulative {metric_title} across the {len(rows)} returned rows totals {_fmt_val(primary_metric_col, total_v)} "
                f"(average {_fmt_val(primary_metric_col, avg_v)} per row; lowest in result set: {b_label} at {b_val})."
            )

    # Append verified Pandas statistical insights when present
    if data_profile:
        for hl in data_profile.get("statistical_highlights", []):
            findings.append(hl)

    caveats = [
        f"Source Dataset: {settings.DATASET_LABEL} (100% synthetic demonstration data; table citations reflect aggregate SQL query results, not individual physical source claims beyond retrieved rows).",
        f"Execution Role: Executed under PostgreSQL read-only role 'datapilot_readonly' with statement_timeout={settings.SQL_QUERY_TIMEOUT_MS}ms.",
    ]
    if not plan.is_live_llm:
        caveats.append(
            "Provider Disclosure: SQL plan compiled by the Deterministic Semantic NL2SQL Engine (Demo Mode — not a paid LLM) and executed live against PostgreSQL."
        )

    return direct_answer, findings, caveats
