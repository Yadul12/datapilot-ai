# DataPilot AI — Controlled Semantic Business Metrics Layer

The Semantic Layer (`backend/app/services/semantic_layer.py`) ensures that the NL2SQL engine never invents ad-hoc business metric formulas. Every metric is bound to an official mathematical formula, governed PostgreSQL expression, required filter predicates, and documented limitations.

## Governed Metrics Catalog

| Metric ID | Official Name | Formula / Governed SQL | Source Tables | Required Filters | Unit |
|---|---|---|---|---|---|
| `revenue` | Revenue (Recognized Net Sales) | `ROUND(SUM(o.net_amount), 2)` or `ROUND(SUM(oi.line_total), 2)` | `orders`, `order_items` | `orders.status = 'completed'` | `USD` |
| `orders` | Completed Orders | `COUNT(DISTINCT o.id)` | `orders` | `orders.status = 'completed'` | `count` |
| `average_order_value` | Average Order Value (AOV) | `ROUND(SUM(o.net_amount) / NULLIF(COUNT(DISTINCT o.id), 0), 2)` | `orders`, `order_items` | `orders.status = 'completed'` | `USD` |
| `gross_merchandise_value` | Gross Merchandise Value (GMV) | `ROUND(SUM(o.gross_amount), 2)` | `orders`, `order_items` | `orders.status != 'cancelled'` | `USD` |
| `net_revenue` | Net Revenue (After Discounts & Returns) | `ROUND(SUM(CASE WHEN NOT oi.is_returned THEN oi.line_total ELSE 0 END), 2)` | `orders`, `order_items` | `orders.status = 'completed'` | `USD` |
| `units_sold` | Units Sold | `SUM(oi.quantity)` | `order_items`, `orders` | `orders.status = 'completed'` | `units` |
| `repeat_purchase_rate` | Repeat Purchase Rate | `100.0 * COUNT(CASE WHEN cust_orders >= 2 THEN 1 END) / NULLIF(COUNT(*), 0)` | `customers`, `orders` | `orders.status = 'completed'` | `percentage` |
| `customer_retention` | Customer Retention Rate | `100.0 * COUNT(CASE WHEN order_count >= 2 THEN 1 END) / NULLIF(COUNT(*), 0)` | `customers`, `orders` | `orders.status = 'completed'` | `percentage` |
| `conversion_rate` | Session Conversion Rate | `ROUND(100.0 * SUM(CASE WHEN s.converted THEN 1 ELSE 0 END) / NULLIF(COUNT(s.id), 0), 2)` | `sessions` | None | `percentage` |
| `marketing_spend` | Marketing Spend | `ROUND(SUM(ms.spend_amount), 2)` | `marketing_spend`, `campaigns` | Pre-aggregate by `campaign_id` in CTE before joining `orders` | `USD` |
| `return_rate` | Return Rate | `ROUND(100.0 * SUM(CASE WHEN oi.is_returned THEN oi.quantity ELSE 0 END) / NULLIF(SUM(oi.quantity), 0), 2)` | `order_items`, `orders` | `orders.status IN ('completed', 'returned')` | `percentage` |
| `inventory_availability` | Inventory Availability Rate | `ROUND(100.0 * SUM(CASE WHEN NOT inv.is_stockout AND inv.stock_on_hand > 0 THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2)` | `inventory` | `snapshot_date = (SELECT MAX(snapshot_date) FROM inventory)` | `percentage` |
| `stockout_rate` | Stockout Rate | `ROUND(100.0 * SUM(CASE WHEN inv.is_stockout THEN 1 ELSE 0 END) / NULLIF(COUNT(inv.id), 0), 2)` | `inventory` | `snapshot_date = (SELECT MAX(snapshot_date) FROM inventory)` | `percentage` |
| `roas` | Return on Ad Spend (ROAS) | `ROUND(COALESCE(rev.revenue, 0) / NULLIF(sp.marketing_spend, 0), 2)` | `campaigns`, `marketing_spend`, `orders` | `orders.status = 'completed'` | `ratio` |
| `gross_margin` | Gross Margin (%) | `ROUND(100.0 * SUM(oi.line_total - (oi.quantity * oi.unit_cost)) / NULLIF(SUM(oi.line_total), 0), 2)` | `order_items`, `orders` | `orders.status = 'completed'` | `percentage` |
