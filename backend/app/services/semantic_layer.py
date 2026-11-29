"""Controlled Semantic Business Metrics Layer for DataPilot AI.

Defines authoritative business metrics so the NL2SQL engine never invents formulas.
Every metric specifies:
- id & name
- business_description
- formula (human-readable mathematical expression)
- sql_expression (governed PostgreSQL aggregate expression)
- database_source (approved tables & columns)
- required_filters (mandatory WHERE predicates)
- time_dimensions (date columns for trend analysis)
- allowed_dimensions (group-by attributes)
- units (USD, count, percentage, ratio)
- aggregation_rules
- known_limitations
"""

from typing import Any
from pydantic import BaseModel


class SemanticMetricDefinition(BaseModel):
    id: str
    name: str
    synonyms: list[str]
    domain: str
    business_description: str
    formula: str
    sql_expression: str
    database_source: list[str]
    required_filters: list[str]
    time_dimensions: list[str]
    allowed_dimensions: list[str]
    units: str
    aggregation_rules: str
    known_limitations: str


SEMANTIC_METRICS: dict[str, SemanticMetricDefinition] = {
    "revenue": SemanticMetricDefinition(
        id="revenue",
        name="Revenue (Recognized Net Sales)",
        synonyms=["revenue", "sales", "total sales", "recognized revenue", "top products by revenue"],
        domain="Sales & Finance",
        business_description=(
            "Total recognized net sales revenue from completed customer orders after promotional discounts, "
            "excluding cancelled and returned orders."
        ),
        formula="SUM(orders.net_amount) WHERE orders.status = 'completed' (or SUM(order_items.line_total) joined to completed orders)",
        sql_expression="ROUND(SUM(o.net_amount), 2)",
        database_source=["orders.net_amount", "orders.status", "order_items.line_total"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["brand", "category", "product", "region", "outlet", "campaign", "loyalty_tier", "month", "quarter"],
        units="USD",
        aggregation_rules=(
            "Additive across time, customer segments, outlets, and campaigns. When grouping by product, brand, or category, "
            "aggregate SUM(order_items.line_total) from order_items joined to orders WHERE orders.status = 'completed'."
        ),
        known_limitations=(
            "Excludes shipping fees and collected sales taxes. Orders currently in 'processing' status are excluded until fulfilment completes."
        ),
    ),
    "orders": SemanticMetricDefinition(
        id="orders",
        name="Completed Orders",
        synonyms=["orders", "order count", "number of orders", "transaction volume", "completed orders"],
        domain="Sales & Transactions",
        business_description="Count of distinct completed customer purchase orders within the evaluation period.",
        formula="COUNT(DISTINCT orders.id) WHERE orders.status = 'completed'",
        sql_expression="COUNT(DISTINCT o.id)",
        database_source=["orders.id", "orders.status"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["brand", "category", "region", "outlet", "campaign", "loyalty_tier", "month", "quarter"],
        units="count",
        aggregation_rules="Count distinct order IDs; non-additive across multi-item product/brand dimensions unless deduplicated.",
        known_limitations="Does not include cancelled or returned orders unless explicitly analyzing total gross order volume.",
    ),
    "average_order_value": SemanticMetricDefinition(
        id="average_order_value",
        name="Average Order Value (AOV)",
        synonyms=["aov", "average order value", "basket size", "avg order value", "average basket"],
        domain="Sales & Finance",
        business_description="Average net dollar value spent per completed customer order.",
        formula="SUM(Recognized Revenue) / NULLIF(COUNT(DISTINCT Completed Orders), 0)",
        sql_expression="ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2)",
        database_source=["orders.net_amount", "orders.id", "orders.status", "order_items.line_total"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["brand", "category", "region", "outlet", "campaign", "loyalty_tier", "month", "quarter"],
        units="USD",
        aggregation_rules=(
            "Semi-additive ratio: always compute as total revenue divided by distinct completed orders at the target grouping grain, "
            "never as an unweighted average of sub-group AOVs."
        ),
        known_limitations=(
            "When sliced by brand or category, AOV measures average brand/category spend per order containing that brand/category."
        ),
    ),
    "gross_merchandise_value": SemanticMetricDefinition(
        id="gross_merchandise_value",
        name="Gross Merchandise Value (GMV)",
        synonyms=["gmv", "gross merchandise value", "gross sales", "gross revenue"],
        domain="Sales & Finance",
        business_description="Total gross dollar value of all non-cancelled merchandise orders prior to promotional discounts and returns.",
        formula="SUM(orders.gross_amount) WHERE orders.status IN ('completed', 'returned', 'processing')",
        sql_expression="ROUND(SUM(o.gross_amount), 2)",
        database_source=["orders.gross_amount", "orders.status", "order_items.quantity", "order_items.unit_price"],
        required_filters=["orders.status != 'cancelled'"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["brand", "category", "product", "region", "outlet", "campaign", "month", "quarter"],
        units="USD",
        aggregation_rules="Fully additive across all dimensions and time periods.",
        known_limitations="Overstates realized top-line revenue because promotional markdowns and subsequent customer returns are not deducted.",
    ),
    "net_revenue": SemanticMetricDefinition(
        id="net_revenue",
        name="Net Revenue (After Discounts & Returns)",
        synonyms=["net revenue", "net sales", "realized revenue"],
        domain="Sales & Finance",
        business_description="Gross merchandise value minus promotional discounts and returned order/item value.",
        formula="SUM(order_items.line_total) WHERE orders.status = 'completed' AND order_items.is_returned = FALSE",
        sql_expression="ROUND(SUM(CASE WHEN oi.is_returned = FALSE THEN oi.line_total ELSE 0 END), 2)",
        database_source=["orders.net_amount", "orders.status", "order_items.line_total", "order_items.is_returned"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["brand", "category", "product", "region", "outlet", "campaign", "month", "quarter"],
        units="USD",
        aggregation_rules="Additive across time and catalog dimensions when filtered to non-returned line items on completed orders.",
        known_limitations="Line-item partial returns are deducted based on transaction order_date rather than physical return receipt date.",
    ),
    "units_sold": SemanticMetricDefinition(
        id="units_sold",
        name="Units Sold",
        synonyms=["units sold", "quantity sold", "unit volume", "items sold"],
        domain="Merchandising & Catalog",
        business_description="Total physical unit quantity of products sold in completed orders.",
        formula="SUM(order_items.quantity) JOIN orders ON orders.id = order_items.order_id WHERE orders.status = 'completed'",
        sql_expression="SUM(oi.quantity)",
        database_source=["order_items.quantity", "orders.status"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["brand", "category", "product", "region", "outlet", "month", "quarter"],
        units="units",
        aggregation_rules="Fully additive across SKUs, categories, brands, outlets, and dates.",
        known_limitations="Includes promotional bundle units at their individual line-item quantity.",
    ),
    "repeat_purchase_rate": SemanticMetricDefinition(
        id="repeat_purchase_rate",
        name="Repeat Purchase Rate",
        synonyms=["repeat purchase rate", "repeat buyers", "repeat customer rate", "multi-order customers"],
        domain="Customer Analytics",
        business_description="Percentage of purchasing customers who have placed two or more completed orders.",
        formula="(Customers with >= 2 Completed Orders / Total Customers with >= 1 Completed Order) * 100",
        sql_expression="ROUND(100.0 * COUNT(CASE WHEN cust_orders >= 2 THEN 1 END) / NULLIF(COUNT(*), 0), 2)",
        database_source=["orders.customer_id", "orders.id", "orders.status", "customers.id"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date", "customers.first_order_date"],
        allowed_dimensions=["region", "acquisition_channel", "loyalty_tier"],
        units="percentage",
        aggregation_rules="Non-additive cohort ratio requiring customer-level order count subquery/CTE prior to percentage calculation.",
        known_limitations="Right-censored for recently acquired customers who have had less time to place a second order.",
    ),
    "customer_retention": SemanticMetricDefinition(
        id="customer_retention",
        name="Customer Retention Rate",
        synonyms=["customer retention", "retention rate", "retained customers", "cohort retention"],
        domain="Customer Analytics",
        business_description=(
            "Percentage of active customers acquired prior to the evaluation window who placed at least one completed order "
            "or remained repeat-active across consecutive periods."
        ),
        formula="100.0 * COUNT(DISTINCT Returning Customers) / NULLIF(COUNT(DISTINCT Active Base Customers), 0)",
        sql_expression="ROUND(100.0 * COUNT(CASE WHEN order_count >= 2 THEN 1 END) / NULLIF(COUNT(*), 0), 2)",
        database_source=["customers.id", "customers.first_order_date", "orders.customer_id", "orders.order_date", "orders.status"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date", "customers.first_order_date"],
        allowed_dimensions=["region", "loyalty_tier", "acquisition_channel", "month", "quarter"],
        units="percentage",
        aggregation_rules="Computed over distinct customer IDs via CTE comparing first_order_date against subsequent order activity.",
        known_limitations="Anonymous guest checkouts without a linked customer_id cannot be tracked across sessions.",
    ),
    "conversion_rate": SemanticMetricDefinition(
        id="conversion_rate",
        name="Session Conversion Rate",
        synonyms=["conversion rate", "cvr", "session conversion", "funnel conversion", "checkout conversion"],
        domain="Digital & Conversion Funnel",
        business_description="Percentage of digital browsing sessions that resulted in a completed purchase transaction.",
        formula="100.0 * SUM(CASE WHEN sessions.converted = TRUE THEN 1 ELSE 0 END) / NULLIF(COUNT(sessions.id), 0)",
        sql_expression="ROUND(100.0 * SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) / NULLIF(COUNT(s.id), 0), 2)",
        database_source=["sessions.id", "sessions.converted", "sessions.session_date"],
        required_filters=[],
        time_dimensions=["sessions.session_date"],
        allowed_dimensions=["channel", "device_type", "campaign", "month", "quarter"],
        units="percentage",
        aggregation_rules="Ratio metric: always sum converted sessions and divide by total sessions at the grouped grain.",
        known_limitations="Measures same-session digital conversion; in-store offline transactions without a digital session are excluded.",
    ),
    "marketing_spend": SemanticMetricDefinition(
        id="marketing_spend",
        name="Marketing Spend",
        synonyms=["marketing spend", "ad spend", "media spend", "advertising cost", "campaign spend"],
        domain="Marketing & Attribution",
        business_description="Total paid advertising and promotional media expenditure recorded across marketing campaigns.",
        formula="SUM(marketing_spend.spend_amount)",
        sql_expression="ROUND(SUM(ms.spend_amount), 2)",
        database_source=["marketing_spend.spend_amount", "marketing_spend.spend_date", "campaigns.id"],
        required_filters=[],
        time_dimensions=["marketing_spend.spend_date"],
        allowed_dimensions=["campaign", "channel", "objective", "month", "quarter"],
        units="USD",
        aggregation_rules="Fully additive across campaigns, channels, objectives, and dates.",
        known_limitations="When joining marketing_spend with orders by campaign_id, aggregate each table in a separate CTE first to prevent fan-out duplication.",
    ),
    "return_rate": SemanticMetricDefinition(
        id="return_rate",
        name="Return Rate",
        synonyms=["return rate", "returns", "product return rate", "category return rate", "refund rate"],
        domain="Merchandising & Quality",
        business_description="Percentage of sold order line items (or orders) that were returned by the customer.",
        formula="100.0 * SUM(CASE WHEN order_items.is_returned = TRUE THEN order_items.quantity ELSE 0 END) / NULLIF(SUM(order_items.quantity), 0)",
        sql_expression="ROUND(100.0 * SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) / NULLIF(SUM(oi.quantity), 0), 2)",
        database_source=["order_items.is_returned", "order_items.quantity", "orders.is_returned", "orders.status"],
        required_filters=["orders.status IN ('completed', 'returned')"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["category", "brand", "product", "return_reason", "region", "month", "quarter"],
        units="percentage",
        aggregation_rules="Ratio metric: compute total returned units divided by total sold units (excluding cancelled orders).",
        known_limitations="Categories with 45-60 day return windows may show lagging return rates for orders placed in the most recent two weeks.",
    ),
    "inventory_availability": SemanticMetricDefinition(
        id="inventory_availability",
        name="Inventory Availability Rate",
        synonyms=["inventory availability", "in-stock rate", "inventory health", "availability risks", "stock availability"],
        domain="Supply Chain & Inventory",
        business_description="Percentage of tracked SKU-outlet locations with available positive stock above stockout threshold on the latest snapshot.",
        formula="100.0 * SUM(CASE WHEN inventory.is_stockout = FALSE AND inventory.stock_on_hand > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(inventory.id), 0)",
        sql_expression="ROUND(100.0 * SUM(CASE WHEN NOT inv.is_stockout AND inv.stock_on_hand > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2)",
        database_source=["inventory.stock_on_hand", "inventory.reorder_point", "inventory.safety_stock", "inventory.is_stockout", "inventory.snapshot_date"],
        required_filters=["inventory.snapshot_date = (SELECT MAX(snapshot_date) FROM inventory)"],
        time_dimensions=["inventory.snapshot_date"],
        allowed_dimensions=["category", "brand", "product", "outlet", "region", "supplier"],
        units="percentage",
        aggregation_rules=(
            "Point-in-time snapshot metric: must filter to a single snapshot_date (defaulting to latest snapshot 2026-11-28) "
            "rather than summing stock_on_hand across multiple dates."
        ),
        known_limitations="Does not include in-transit purchase_orders quantity until formally received at the warehouse/outlet.",
    ),
    "stockout_rate": SemanticMetricDefinition(
        id="stockout_rate",
        name="Stockout Rate",
        synonyms=["stockout rate", "out of stock", "stockouts", "oos rate", "stockout risk"],
        domain="Supply Chain & Inventory",
        business_description="Percentage of tracked SKU-outlet inventory positions currently experiencing zero stock on hand (is_stockout = TRUE).",
        formula="100.0 * SUM(CASE WHEN inventory.is_stockout = TRUE THEN 1 ELSE 0 END) / NULLIF(COUNT(inventory.id), 0)",
        sql_expression="ROUND(100.0 * SUM(CASE WHEN inv.is_stockout THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2)",
        database_source=["inventory.is_stockout", "inventory.stock_on_hand", "inventory.snapshot_date"],
        required_filters=["inventory.snapshot_date = (SELECT MAX(snapshot_date) FROM inventory)"],
        time_dimensions=["inventory.snapshot_date"],
        allowed_dimensions=["category", "brand", "product", "outlet", "region", "supplier"],
        units="percentage",
        aggregation_rules="Point-in-time snapshot ratio filtered to the latest inventory snapshot date.",
        known_limitations="Measures binary zero-stock positions; items below safety_stock or reorder_point are tracked separately as low-stock risk.",
    ),
    "roas": SemanticMetricDefinition(
        id="roas",
        name="Return on Ad Spend (ROAS)",
        synonyms=["roas", "return on ad spend", "campaign efficiency", "spend vs revenue"],
        domain="Marketing & Attribution",
        business_description="Ratio of campaign-attributed completed order revenue to total marketing spend.",
        formula="Attributed Completed Revenue / NULLIF(Total Marketing Spend, 0)",
        sql_expression="ROUND(COALESCE(rev.revenue, 0) / NULLIF(sp.marketing_spend, 0), 2)",
        database_source=["orders.net_amount", "orders.campaign_id", "marketing_spend.spend_amount", "campaigns.id"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date", "marketing_spend.spend_date"],
        allowed_dimensions=["campaign", "channel", "objective"],
        units="ratio",
        aggregation_rules="Must pre-aggregate marketing_spend and orders by campaign_id in separate CTEs before joining.",
        known_limitations="Based on last-touch campaign attribution on completed orders.",
    ),
    "gross_margin": SemanticMetricDefinition(
        id="gross_margin",
        name="Gross Margin (%)",
        synonyms=["gross margin", "margin", "profit margin", "product margin", "gross profit"],
        domain="Sales & Finance",
        business_description="Percentage of recognized line-item net revenue retained after subtracting unit cost of goods sold (COGS).",
        formula="100.0 * SUM(order_items.line_total - (order_items.quantity * order_items.unit_cost)) / NULLIF(SUM(order_items.line_total), 0)",
        sql_expression="ROUND(100.0 * SUM(oi.line_total - (oi.quantity * oi.unit_cost)) / NULLIF(SUM(oi.line_total), 0), 2)",
        database_source=["order_items.line_total", "order_items.quantity", "order_items.unit_cost", "orders.status"],
        required_filters=["orders.status = 'completed'"],
        time_dimensions=["orders.order_date"],
        allowed_dimensions=["brand", "category", "product", "region", "month", "quarter"],
        units="percentage",
        aggregation_rules="Ratio metric: always sum gross profit dollars and divide by total recognized revenue at the grouped grain.",
        known_limitations="Reflects merchandise gross margin before fulfilment shipping subsidies, payment processing fees, and marketing acquisition costs.",
    ),
}


AVAILABLE_DIMENSIONS: list[dict[str, Any]] = [
    {"dimension": "brand", "table": "brands", "column": "brands.name", "attributes": ["brands.tier", "brands.origin_country"]},
    {"dimension": "category", "table": "categories", "column": "categories.name", "attributes": ["categories.department", "categories.parent_category"]},
    {"dimension": "product", "table": "products", "column": "products.name", "attributes": ["products.sku", "products.unit_price"]},
    {"dimension": "region", "table": "customers / retail_outlets", "column": "customers.region", "attributes": ["customers.country", "retail_outlets.region"]},
    {"dimension": "loyalty_tier", "table": "customers", "column": "customers.loyalty_tier", "attributes": ["customers.acquisition_channel"]},
    {"dimension": "campaign", "table": "campaigns", "column": "campaigns.name", "attributes": ["campaigns.channel", "campaigns.objective"]},
    {"dimension": "channel", "table": "sessions / campaigns", "column": "sessions.channel", "attributes": ["sessions.device_type"]},
    {"dimension": "outlet", "table": "retail_outlets", "column": "retail_outlets.name", "attributes": ["retail_outlets.channel_type", "retail_outlets.city"]},
    {"dimension": "supplier", "table": "suppliers", "column": "suppliers.name", "attributes": ["suppliers.country", "suppliers.lead_time_days"]},
    {"dimension": "month", "table": "orders / sessions", "column": "DATE_TRUNC('month', order_date)", "attributes": ["YYYY-MM"]},
    {"dimension": "quarter", "table": "orders / sessions", "column": "DATE_TRUNC('quarter', order_date)", "attributes": ["YYYY-Q"]},
]


def get_all_metrics() -> list[SemanticMetricDefinition]:
    return list(SEMANTIC_METRICS.values())


def get_metric_by_id(metric_id: str) -> SemanticMetricDefinition | None:
    return SEMANTIC_METRICS.get(metric_id.lower().strip())


def match_metrics_from_text(question: str) -> list[SemanticMetricDefinition]:
    """Deterministically matches referenced business metrics from a natural-language question."""
    q_lower = question.lower()
    matched: list[SemanticMetricDefinition] = []
    seen: set[str] = set()

    # Priority matching order for specific compound concepts
    priority_rules: list[tuple[list[str], list[str]]] = [
        (["average order value", "aov", "avg order value", "basket size"], ["average_order_value"]),
        (["gross margin", "profit margin", "gross profit", "margin"], ["gross_margin", "revenue"]),
        (["gross merchandise value", "gmv", "gross sales"], ["gross_merchandise_value"]),
        (["net revenue"], ["net_revenue"]),
        (["return rate", "highest return", "returns", "returned"], ["return_rate"]),
        (["conversion rate", "cvr", "session conversion"], ["conversion_rate"]),
        (["repeat purchase", "repeat buyer", "repeat customer"], ["repeat_purchase_rate"]),
        (["retention", "retained customer"], ["customer_retention"]),
        (["marketing spend", "ad spend", "media spend", "roas", "spend with revenue", "spend vs revenue"], ["marketing_spend", "revenue", "roas"]),
        (["inventory availability", "availability risk", "stockout", "out of stock", "low stock", "reorder point"], ["inventory_availability", "stockout_rate"]),
        (["units sold", "quantity sold", "unit volume"], ["units_sold"]),
        (["revenue", "sales", "top five products", "top 5 products", "top products", "month-on-month"], ["revenue"]),
        (["order count", "total orders", "how many orders", "number of orders"], ["orders"]),
    ]

    for phrases, metric_ids in priority_rules:
        if any(phrase in q_lower for phrase in phrases):
            for mid in metric_ids:
                if mid not in seen and mid in SEMANTIC_METRICS:
                    seen.add(mid)
                    matched.append(SEMANTIC_METRICS[mid])

    return matched
