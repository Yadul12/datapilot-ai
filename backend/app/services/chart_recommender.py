"""Dynamic Chart Recommendation Engine for DataPilot AI.

Inspects query result columns, row count, data types, and business intent to select
the optimal visualization configuration:
- Time trends -> Line chart ('line')
- Category rankings/comparisons -> Bar chart ('bar')
- Multi-metric comparison across categories -> Grouped Bar chart ('grouped_bar')
- Share/composition distribution (<= 8 slices, positive single metric) -> Donut chart ('donut')
- Two continuous numeric variables correlation -> Scatter plot ('scatter')
- Single KPI scalar or unsuitable tabular data -> Table ('table')
Never recommends a chart when the result data is unsuitable (e.g. 0 rows, 1 row, or no numeric metric).
"""

from typing import Any, Literal
from pydantic import BaseModel, Field

ChartType = Literal["line", "bar", "grouped_bar", "donut", "scatter", "table"]

TIME_COLUMN_HINTS = ("date", "month", "quarter", "year", "week", "period", "day")
CURRENCY_HINTS = ("revenue", "spend", "amount", "aov", "average_order_value", "gmv", "price", "cost", "budget", "value", "sales")
PERCENT_HINTS = ("rate", "pct", "percentage", "retention", "availability", "share", "margin", "growth")


class ChartRecommendation(BaseModel):
    chart_type: ChartType
    available_chart_types: list[ChartType] = Field(default_factory=list)
    suitable_for_chart: bool
    title: str
    subtitle: str
    x_key: str | None = None
    y_keys: list[str] = Field(default_factory=list)
    x_label: str = ""
    y_label: str = ""
    unit: Literal["USD", "percentage", "number", "ratio"] = "number"
    reason: str = ""


def _humanize_column(col: str) -> str:
    return col.replace("_", " ").title().replace("Aov", "AOV").replace("Gmv", "GMV").replace("Roas", "ROAS").replace("Sku", "SKU")


def _infer_unit(metric_cols: list[str]) -> Literal["USD", "percentage", "number", "ratio"]:
    if not metric_cols:
        return "number"
    primary = metric_cols[0].lower()
    if "roas" in primary or "ratio" in primary:
        return "ratio"
    if any(h in primary for h in PERCENT_HINTS):
        return "percentage"
    if any(h in primary for h in CURRENCY_HINTS):
        return "USD"
    return "number"


def recommend_chart(
    question: str,
    columns: list[str],
    rows: list[dict[str, Any]],
    preferred_title: str | None = None,
) -> ChartRecommendation:
    """Evaluates returned query result shape and recommends the best chart configuration."""
    q_lower = question.lower()
    title = preferred_title or question.strip().rstrip("?").title()

    if not rows or not columns or len(rows) < 2:
        return ChartRecommendation(
            chart_type="table",
            available_chart_types=["table"],
            suitable_for_chart=False,
            title=title,
            subtitle="Tabular view (single aggregate record or insufficient data points for charting)",
            reason="Result has fewer than 2 rows; a data table is the clearest representation.",
        )

    # Classify columns into temporal, categorical, and numeric metric columns
    sample = rows[0]
    time_cols: list[str] = []
    categorical_cols: list[str] = []
    numeric_cols: list[str] = []

    for col in columns:
        col_l = col.lower()
        val = sample.get(col)
        # Exclude raw ID/code columns from being charted as numeric metrics
        if col_l in ("id", "product_id", "customer_id", "brand_id", "category_id", "outlet_id", "campaign_id", "supplier_id", "sku", "order_number", "po_number"):
            categorical_cols.append(col)
            continue

        if any(th in col_l for th in TIME_COLUMN_HINTS):
            time_cols.append(col)
        elif isinstance(val, (int, float)) and not isinstance(val, bool):
            numeric_cols.append(col)
        else:
            categorical_cols.append(col)

    if not numeric_cols:
        return ChartRecommendation(
            chart_type="table",
            available_chart_types=["table"],
            suitable_for_chart=False,
            title=title,
            subtitle="Detailed record listing",
            reason="No numeric metric columns detected in query output.",
        )

    unit = _infer_unit(numeric_cols)

    # 1. Time series trend -> Line chart
    if time_cols:
        x_key = time_cols[0]
        y_keys = numeric_cols[:2]
        return ChartRecommendation(
            chart_type="line",
            available_chart_types=["line", "bar", "table"],
            suitable_for_chart=True,
            title=title,
            subtitle=f"Time-series trend by {_humanize_column(x_key)}",
            x_key=x_key,
            y_keys=y_keys,
            x_label=_humanize_column(x_key),
            y_label=", ".join(_humanize_column(k) for k in y_keys),
            unit=unit,
            reason=f"Temporal dimension '{x_key}' detected across {len(rows)} periods; line chart best illustrates trajectory.",
        )

    # Determine primary category axis (prefer name columns over codes)
    x_key = categorical_cols[0] if categorical_cols else columns[0]
    for c in categorical_cols:
        if "name" in c.lower() or "category" in c.lower() or "brand" in c.lower() or "region" in c.lower() or "channel" in c.lower() or "tier" in c.lower():
            x_key = c
            break

    # 2. Correlation / Scatter plot when explicitly comparing two continuous metrics across >5 entities
    if ("scatter" in q_lower or "correlation" in q_lower) and len(numeric_cols) >= 2:
        return ChartRecommendation(
            chart_type="scatter",
            available_chart_types=["scatter", "grouped_bar", "bar", "table"],
            suitable_for_chart=True,
            title=title,
            subtitle=f"Correlation between {_humanize_column(numeric_cols[0])} and {_humanize_column(numeric_cols[1])}",
            x_key=numeric_cols[0],
            y_keys=[numeric_cols[1]],
            x_label=_humanize_column(numeric_cols[0]),
            y_label=_humanize_column(numeric_cols[1]),
            unit=unit,
            reason="Bivariate correlation analysis requested across two continuous numeric metrics.",
        )

    # 3. Multi-dimensional / dual-metric same-unit comparison (e.g. Marketing Spend vs Revenue by Campaign)
    if (
        len(numeric_cols) >= 2
        and (
            ("compare" in q_lower and "with" in q_lower)
            or ("spend" in q_lower and "revenue" in q_lower)
            or ("vs" in q_lower)
        )
    ):
        y_keys = numeric_cols[:2]
        return ChartRecommendation(
            chart_type="grouped_bar",
            available_chart_types=["grouped_bar", "bar", "scatter", "table"],
            suitable_for_chart=True,
            title=title,
            subtitle=f"Multi-metric comparison across {_humanize_column(x_key)}",
            x_key=x_key,
            y_keys=y_keys,
            x_label=_humanize_column(x_key),
            y_label="Value ($ USD)" if unit == "USD" else _humanize_column(y_keys[0]),
            unit=unit,
            reason=f"Comparing {', '.join(y_keys)} side-by-side across '{x_key}'.",
        )

    # 4. Share / distribution breakdown -> Donut chart when <= 7 slices and share/distribution intent
    if (
        len(rows) <= 7
        and ("share" in q_lower or "distribution" in q_lower or "breakdown" in q_lower or "split" in q_lower or "by loyalty" in q_lower or "by region" in q_lower)
        and unit in ("USD", "number", "percentage")
    ):
        y_key = numeric_cols[0]
        return ChartRecommendation(
            chart_type="donut",
            available_chart_types=["donut", "bar", "table"],
            suitable_for_chart=True,
            title=title,
            subtitle=f"Share distribution of {_humanize_column(y_key)} by {_humanize_column(x_key)}",
            x_key=x_key,
            y_keys=[y_key],
            x_label=_humanize_column(x_key),
            y_label=_humanize_column(y_key),
            unit=unit,
            reason=f"Part-to-whole composition across {len(rows)} categories is suited for a donut chart.",
        )

    # 5. Default categorical ranking / comparison -> Bar chart (if <= 25 rows), otherwise Table
    if len(rows) <= 25:
        y_key = numeric_cols[0]
        avail: list[ChartType] = ["bar", "line", "table"]
        if len(rows) <= 8:
            avail.insert(1, "donut")
        if len(numeric_cols) >= 2:
            avail.insert(1, "grouped_bar")
        return ChartRecommendation(
            chart_type="bar",
            available_chart_types=avail,
            suitable_for_chart=True,
            title=title,
            subtitle=f"{_humanize_column(y_key)} by {_humanize_column(x_key)}",
            x_key=x_key,
            y_keys=[y_key],
            x_label=_humanize_column(x_key),
            y_label=_humanize_column(y_key),
            unit=unit,
            reason=f"Categorical comparison of '{y_key}' across {len(rows)} '{x_key}' members.",
        )

    return ChartRecommendation(
        chart_type="table",
        available_chart_types=["table", "bar"],
        suitable_for_chart=False,
        title=title,
        subtitle=f"High-cardinality result set ({len(rows)} rows)",
        x_key=x_key,
        y_keys=numeric_cols[:2],
        x_label=_humanize_column(x_key),
        y_label=_humanize_column(numeric_cols[0]),
        unit=unit,
        reason="Result set exceeds 25 rows; structured table view prevents visual clutter.",
    )
