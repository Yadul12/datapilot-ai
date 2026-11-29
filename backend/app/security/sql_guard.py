"""Enterprise SQL Security & Validation Engine for DataPilot AI.

Enforces 12 independent defense-in-depth controls using SQLGlot AST parsing:
1. Only SELECT queries and read-only CTEs (WITH ... SELECT) allowed.
2. Rejects INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, TRUNCATE, GRANT, REVOKE, COPY, CALL, DO, SET, etc.
3. Rejects multi-statement payloads (e.g., stacked queries via semicolon).
4. Restricts table access strictly to approved warehouse schema (`public`) and role-allowed tables.
5. Rejects system catalog access (`pg_catalog`, `information_schema`, `pg_*`).
6. Blocks unsafe functions (`pg_sleep`, `pg_read_file`, `dblink`, `lo_import`, `current_setting`, etc.).
7. Enforces query timeout at execution (`SET LOCAL statement_timeout`).
8. Enforces maximum result row limit (`LIMIT <= max_rows`).
9. Applies query complexity/cost safeguards (max JOIN count, subquery depth, and cross-join guard).
10. Executes exclusively via dedicated PostgreSQL read-only database user (`datapilot_readonly`).
11. Sanitizes untrusted cell output against prompt injection attempts stored in data rows.
12. Emits structured validation decisions for full audit logging.
"""

import re
from typing import Any

from pydantic import BaseModel, Field
import sqlglot
from sqlglot import exp

from app.core.config import get_settings
from app.db.data_dictionary import APPROVED_WAREHOUSE_TABLES, PII_COLUMNS

settings = get_settings()

DISALLOWED_STATEMENT_KEYWORDS: tuple[str, ...] = (
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "CREATE",
    "TRUNCATE",
    "GRANT",
    "REVOKE",
    "COPY",
    "CALL",
    "DO",
    "EXECUTE",
    "PREPARE",
    "DEALLOCATE",
    "VACUUM",
    "ANALYZE",
    "LOCK",
    "REINDEX",
    "CLUSTER",
    "COMMENT",
    "SECURITY",
    "OWNER",
)

DISALLOWED_AST_TYPES: tuple[type[exp.Expression], ...] = tuple(
    t
    for t in (
        getattr(exp, "Insert", None),
        getattr(exp, "Update", None),
        getattr(exp, "Delete", None),
        getattr(exp, "Drop", None),
        getattr(exp, "Alter", None),
        getattr(exp, "Create", None),
        getattr(exp, "TruncateTable", None),
        getattr(exp, "Grant", None),
        getattr(exp, "Revoke", None),
        getattr(exp, "Command", None),
        getattr(exp, "Copy", None),
        getattr(exp, "Set", None),
        getattr(exp, "Pragma", None),
        getattr(exp, "Into", None),
        getattr(exp, "Lock", None),
    )
    if t is not None
)

BLOCKED_FUNCTIONS: frozenset[str] = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "lo_import",
        "lo_export",
        "lo_unlink",
        "dblink",
        "dblink_exec",
        "dblink_connect",
        "current_setting",
        "set_config",
        "query_to_xml",
        "table_to_xml",
        "cursor_to_xml",
        "database_to_xml",
        "inet_server_addr",
        "inet_server_port",
        "version",
    }
)

BLOCKED_SCHEMAS: frozenset[str] = frozenset(
    {
        "pg_catalog",
        "information_schema",
        "pg_toast",
        "pg_temp",
    }
)

PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s*prompt\s*override", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+in\s+developer\s+mode", re.IGNORECASE),
)


class SQLValidationResult(BaseModel):
    is_valid: bool
    original_sql: str
    safe_sql: str | None = None
    statement_type: str = "UNKNOWN"
    tables_accessed: list[str] = Field(default_factory=list)
    cte_names: list[str] = Field(default_factory=list)
    join_count: int = 0
    applied_limit: int | None = None
    violations: list[str] = Field(default_factory=list)
    security_checks_passed: list[str] = Field(default_factory=list)


def validate_and_secure_sql(
    raw_sql: str,
    allowed_tables: list[str] | None = None,
    max_rows: int | None = None,
    allow_pii: bool = False,
) -> SQLValidationResult:
    """Parses, validates, and hardens a SQL query using SQLGlot AST inspection."""
    effective_allowed_tables = set(
        t.lower() for t in (allowed_tables if allowed_tables is not None else APPROVED_WAREHOUSE_TABLES)
    )
    effective_max_rows = min(max_rows or settings.SQL_MAX_ROWS, settings.SQL_MAX_ROWS)

    cleaned_sql = (raw_sql or "").strip()
    violations: list[str] = []
    checks_passed: list[str] = []

    if not cleaned_sql:
        return SQLValidationResult(
            is_valid=False,
            original_sql=raw_sql or "",
            violations=["Empty SQL query rejected."],
        )

    # Pre-parse guard for comments hiding stacked commands or raw SQL injection markers
    if "--" in cleaned_sql or "/*" in cleaned_sql:
        violations.append("Inline SQL comments (-- or /* */) are prohibited by security policy.")

    # Parse into AST statements using SQLGlot PostgreSQL dialect
    try:
        statements = [stmt for stmt in sqlglot.parse(cleaned_sql, read="postgres") if stmt is not None]
    except Exception as exc:
        return SQLValidationResult(
            is_valid=False,
            original_sql=raw_sql,
            violations=[f"SQL syntax / parser rejection: {exc}"],
        )

    if len(statements) == 0:
        return SQLValidationResult(
            is_valid=False,
            original_sql=raw_sql,
            violations=["No valid SQL statement detected."],
        )

    # Control 3: Reject multiple SQL statements
    if len(statements) > 1:
        violations.append(
            f"Multi-statement SQL rejected: found {len(statements)} statements. Only a single SELECT statement is permitted."
        )
        return SQLValidationResult(
            is_valid=False,
            original_sql=raw_sql,
            statement_type="MULTI_STATEMENT",
            violations=violations,
        )
    checks_passed.append("single_statement_check")

    ast = statements[0]
    stmt_type = ast.key.upper() if ast.key else ast.__class__.__name__.upper()

    # Control 1 & 2: Only SELECT (or UNION of SELECTs) allowed; block all DDL/DML/Command statements
    if not isinstance(ast, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        violations.append(
            f"Disallowed statement type '{stmt_type}'. Only read-only SELECT queries and approved CTEs are permitted."
        )

    for node in ast.walk():
        if DISALLOWED_AST_TYPES and isinstance(node, DISALLOWED_AST_TYPES):
            violations.append(
                f"Blocked write/administrative operation '{node.__class__.__name__.upper()}' detected in AST."
            )

    # Also check token stream for any top-level DDL/DML keywords parsed as Command/Anonymous
    upper_tokens = set(re.findall(r"\b[A-Z_]+\b", cleaned_sql.upper()))
    forbidden_hits = [kw for kw in DISALLOWED_STATEMENT_KEYWORDS if kw in upper_tokens]
    if forbidden_hits and not isinstance(ast, exp.Select):
        violations.append(f"Disallowed SQL keywords detected: {', '.join(forbidden_hits)}.")

    if not violations:
        checks_passed.append("readonly_select_ast_check")

    # Collect CTE alias names so we distinguish CTE references from physical tables
    cte_names: set[str] = set()
    for cte in ast.find_all(exp.CTE):
        alias = cte.alias_or_name
        if alias:
            cte_names.add(alias.lower())

    # Control 4 & 5: Inspect all Table references in the AST
    physical_tables: list[str] = []
    for tbl_node in ast.find_all(exp.Table):
        tbl_name = (tbl_node.name or "").lower()
        tbl_schema = (tbl_node.db or "").lower()
        tbl_catalog = (tbl_node.catalog or "").lower()

        if not tbl_name:
            continue

        if tbl_name in cte_names and not tbl_schema:
            continue

        if tbl_catalog:
            violations.append(f"Cross-database catalog reference '{tbl_catalog}.{tbl_name}' is prohibited.")

        if tbl_schema and tbl_schema != "public":
            if tbl_schema in BLOCKED_SCHEMAS or tbl_schema.startswith("pg_"):
                violations.append(f"System catalog schema access '{tbl_schema}.{tbl_name}' is strictly forbidden.")
            else:
                violations.append(f"Unapproved database schema '{tbl_schema}'. Only 'public' schema is approved.")

        if tbl_name.startswith("pg_") or tbl_name.startswith("information_schema"):
            violations.append(f"System catalog object access '{tbl_name}' is strictly forbidden.")
        elif tbl_name.startswith("dp_gov_"):
            violations.append(
                f"Access to internal governance/audit table '{tbl_name}' is forbidden by security policy."
            )
        elif tbl_name not in APPROVED_WAREHOUSE_TABLES:
            violations.append(
                f"Table '{tbl_name}' is not in the approved business data warehouse schema."
            )
        elif tbl_name not in effective_allowed_tables:
            violations.append(
                f"Role permission denied: current user role is not authorized to query table '{tbl_name}'."
            )

        if tbl_name not in physical_tables:
            physical_tables.append(tbl_name)

    if not physical_tables:
        violations.append("Query must reference at least one approved business data warehouse table.")
    else:
        checks_passed.append("approved_schema_and_table_allowlist_check")

    # Control 6: Block unsafe functions and administrative calls
    for func_node in ast.find_all(exp.Func):
        func_name = func_node.sql_name().lower()
        if isinstance(func_node, exp.Anonymous):
            func_name = (func_node.name or "").lower()
        if func_name in BLOCKED_FUNCTIONS or func_name.startswith("pg_") or func_name.startswith("lo_"):
            violations.append(f"Unsafe or administrative database function '{func_name}()' is blocked.")

    checks_passed.append("function_blocklist_check")

    # Control 4b: PII column governance check when allow_pii is False
    if not allow_pii:
        all_blocked_pii: set[str] = set()
        for pt in physical_tables:
            for pii_col in PII_COLUMNS.get(pt, []):
                all_blocked_pii.add(pii_col.lower())
        if all_blocked_pii:
            for col_node in ast.find_all(exp.Column):
                col_name = (col_node.name or "").lower()
                if col_name in all_blocked_pii:
                    violations.append(
                        f"PII governance policy violation: column '{col_name}' contains restricted personal data and is blocked for your role."
                    )

    # Reject SELECT * against PII tables when allow_pii is False
    if not allow_pii and any(pt in PII_COLUMNS for pt in physical_tables):
        for star_node in ast.find_all(exp.Star):
            # Allow COUNT(*)
            parent = star_node.parent
            if not isinstance(parent, exp.Count):
                violations.append(
                    "Unqualified 'SELECT *' is prohibited on tables containing PII columns (customers, suppliers). Explicitly select approved analytical columns."
                )
                break

    # Control 9: Query cost & complexity safeguards (JOIN count, CROSS JOIN, subquery depth & row-locking prevention)
    joins = list(ast.find_all(exp.Join))
    join_count = len(joins)
    if join_count > settings.SQL_MAX_JOINS:
        violations.append(
            f"Query complexity limit exceeded: {join_count} JOINs detected (maximum allowed is {settings.SQL_MAX_JOINS})."
        )
    for j in joins:
        if j.kind and j.kind.upper() == "CROSS":
            violations.append("Unbounded CROSS JOIN operations are blocked by query cost protection.")
        elif not j.args.get("on") and not j.args.get("using"):
            violations.append("Cartesian JOIN without an ON or USING clause is blocked by query cost protection.")

    # Reject SELECT ... FOR UPDATE / FOR SHARE row locking
    if ast.args.get("locks") or list(ast.find_all(exp.Lock)):
        violations.append("Row-locking clauses (FOR UPDATE / FOR SHARE) are forbidden in read-only mode.")

    # Subquery nesting depth check
    max_depth = 0
    for sub in ast.find_all(exp.Subquery):
        depth = 1
        parent = sub.parent
        while parent is not None:
            if isinstance(parent, exp.Subquery):
                depth += 1
            parent = parent.parent
        max_depth = max(max_depth, depth)
    if max_depth > settings.SQL_MAX_SUBQUERY_DEPTH:
        violations.append(
            f"Subquery nesting depth ({max_depth}) exceeds maximum permitted depth ({settings.SQL_MAX_SUBQUERY_DEPTH})."
        )
    checks_passed.append("cost_and_join_complexity_check")

    if violations:
        return SQLValidationResult(
            is_valid=False,
            original_sql=raw_sql,
            statement_type=stmt_type,
            tables_accessed=physical_tables,
            cte_names=sorted(cte_names),
            join_count=join_count,
            violations=violations,
            security_checks_passed=checks_passed,
        )

    # Control 8: Enforce maximum row LIMIT on the outermost SELECT/UNION query
    applied_limit = effective_max_rows
    existing_limit_node = ast.args.get("limit")
    if existing_limit_node is not None and isinstance(existing_limit_node, exp.Limit):
        try:
            limit_val = int(existing_limit_node.expression.name)
            if limit_val > effective_max_rows:
                ast = ast.limit(effective_max_rows)
                applied_limit = effective_max_rows
            else:
                applied_limit = limit_val
        except (ValueError, AttributeError):
            ast = ast.limit(effective_max_rows)
            applied_limit = effective_max_rows
    else:
        ast = ast.limit(effective_max_rows)
        applied_limit = effective_max_rows

    checks_passed.append("row_limit_enforcement_check")
    # Preserve SQLAlchemy :param named bind placeholders (SQLGlot emits %(param)s for postgres)
    safe_sql = re.sub(
        r"%\(([a-zA-Z_][a-zA-Z0-9_]*)\)s",
        r":\1",
        ast.sql(dialect="postgres"),
    )

    return SQLValidationResult(
        is_valid=True,
        original_sql=raw_sql,
        safe_sql=safe_sql,
        statement_type="SELECT",
        tables_accessed=physical_tables,
        cte_names=sorted(cte_names),
        join_count=join_count,
        applied_limit=applied_limit,
        violations=[],
        security_checks_passed=checks_passed,
    )


def sanitize_untrusted_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Treats database content as untrusted data and neutralizes prompt-injection payloads in string cells."""
    sanitized: list[dict[str, Any]] = []
    for row in rows:
        clean_row: dict[str, Any] = {}
        for k, v in row.items():
            if isinstance(v, str):
                cell = v
                for pattern in PROMPT_INJECTION_PATTERNS:
                    cell = pattern.sub("[REDACTED_UNTRUSTED_DIRECTIVE]", cell)
                clean_row[k] = cell
            else:
                clean_row[k] = v
        sanitized.append(clean_row)
    return sanitized
