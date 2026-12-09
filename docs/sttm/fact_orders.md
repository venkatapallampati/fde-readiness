---
table: fde_lab.gold.fact_orders
layer: gold
domain: orders
grain: one row per order_id
primary_key: order_id
load_type: full
scd_type: 1
source_tables:
  - olist_orders_dataset
  - olist_customers_dataset
  - olist_order_items_dataset
  - olist_order_payments_dataset
  - olist_order_reviews_dataset
owner: TBD
version: 0.1
status: draft
---

# Purpose

Provides one analysis-ready record per order (any status), combining the order lifecycle timestamps with item, payment, delivery and review measures. It answers questions such as: how many orders and how much item value, how fast and how reliably orders are delivered, how customers pay, and how they rate the order.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| order_id | STRING | olist_orders_dataset.order_id | STRING(32) | Trim whitespace; primary key. | N | Unique identifier for an order. |
| customer_id | STRING | olist_orders_dataset.customer_id | STRING(32) | Trim whitespace; direct. | N | Per-order customer key from the source (one per order). |
| customer_unique_id | STRING | olist_customers_dataset.customer_unique_id | STRING(32) | Left join customers on `customer_id`; trim whitespace. Foreign key to `dim_customer`. | N | The person who placed the order. |
| order_status | STRING | olist_orders_dataset.order_status | STRING | Trim whitespace; direct. Eight values are expected. | N | Current lifecycle status of the order. |
| order_purchase_timestamp | TIMESTAMP | olist_orders_dataset.order_purchase_timestamp | TIMESTAMP | Direct; no time-zone conversion. | N | When the customer placed the order. |
| order_approved_at | TIMESTAMP | olist_orders_dataset.order_approved_at | TIMESTAMP | Direct. | Y | When payment was approved. |
| order_delivered_carrier_date | TIMESTAMP | olist_orders_dataset.order_delivered_carrier_date | TIMESTAMP | Direct. | Y | When the order was handed to the carrier. |
| order_delivered_customer_date | TIMESTAMP | olist_orders_dataset.order_delivered_customer_date | TIMESTAMP | Direct. | Y | When the customer received the order. |
| order_estimated_delivery_date | TIMESTAMP | olist_orders_dataset.order_estimated_delivery_date | TIMESTAMP (midnight) | Direct; keep the midnight time part. | N | Delivery date promised to the customer. |
| order_purchase_date | DATE | olist_orders_dataset.order_purchase_timestamp | TIMESTAMP | Date part of `order_purchase_timestamp`. Foreign key to `dim_date`. | N | Calendar date the order was placed. |
| item_count | INT | olist_order_items_dataset.order_item_id | INT | Count item lines per `order_id` (each unit is its own row); coalesce to 0 when the order has no items. | N | Number of item lines in the order. |
| seller_count | INT | olist_order_items_dataset.seller_id | STRING(32) | Count distinct `seller_id` per `order_id`; coalesce to 0 when no items. | N | Number of distinct sellers fulfilling the order. |
| items_price_total | DECIMAL(12,2) | olist_order_items_dataset.price | DECIMAL | Sum `price` per `order_id`; coalesce to 0 when no items. | N | Total item price of the order, excluding freight. |
| freight_total | DECIMAL(12,2) | olist_order_items_dataset.freight_value | DECIMAL | Sum `freight_value` per `order_id`; coalesce to 0 when no items. | N | Total freight charged on the order; reported separately from revenue. |
| payment_total | DECIMAL(12,2) | olist_order_payments_dataset.payment_value | DECIMAL | Sum `payment_value` per `order_id`; null when the order has no payment rows (1 order). Do not coalesce to 0. | Y | Amount the customer paid. Not revenue: it includes freight and installment effects. |
| payment_type_primary | STRING | olist_order_payments_dataset.payment_type | STRING | `payment_type` of the order's payment row with the lowest `payment_sequential` (80 orders have payments but no sequence 1); null only when the order has no payments (1 order). | Y | Main payment method of the order: the first payment by sequence. |
| payment_installments_max | INT | olist_order_payments_dataset.payment_installments | INT | Max `payment_installments` across the order's payments; null when no payments. | Y | Highest installment count used on the order. |
| is_delivered | BOOLEAN | olist_orders_dataset.order_status; olist_orders_dataset.order_delivered_customer_date | STRING; TIMESTAMP | `order_status = 'delivered'` AND `order_delivered_customer_date IS NOT NULL`. | N | Delivered order per the gold model (8 delivered orders with no delivery date are false). |
| is_on_time | BOOLEAN | olist_orders_dataset.order_delivered_customer_date; olist_orders_dataset.order_estimated_delivery_date | TIMESTAMP; TIMESTAMP | When `is_delivered`: `to_date(order_delivered_customer_date) <= to_date(order_estimated_delivery_date)`; compare dates, not timestamps. Null when not delivered. | Y | Order delivered on or before the estimated date. |
| delivery_days | INT | olist_orders_dataset.order_purchase_timestamp; olist_orders_dataset.order_delivered_customer_date | TIMESTAMP; TIMESTAMP | When `is_delivered`: `datediff(to_date(order_delivered_customer_date), to_date(order_purchase_timestamp))`, a calendar-date difference, not elapsed hours. Null when not delivered. | Y | Calendar days from purchase to customer delivery. |
| delivery_delay_days | INT | olist_orders_dataset.order_delivered_customer_date; olist_orders_dataset.order_estimated_delivery_date | TIMESTAMP; TIMESTAMP | When `is_delivered`: `datediff(to_date(order_delivered_customer_date), to_date(order_estimated_delivery_date))`. Negative means early. Null when not delivered. | Y | Days late (positive) or early (negative) against the estimate. |
| is_canceled | BOOLEAN | olist_orders_dataset.order_status | STRING | `order_status IN ('canceled', 'unavailable')`. | N | Order that did not complete because it was canceled or unavailable. |
| review_score | INT | olist_order_reviews_dataset.review_score | INT | Score of the order's latest review by `review_answer_timestamp` (tie-break: highest `review_id`). Null when the order has no review. | Y | Order review score, 1 to 5. |
| has_review | BOOLEAN | olist_order_reviews_dataset.order_id | STRING(32) | True when at least one review row exists for the order. | N | Whether the order has been reviewed. |
| etl_load_timestamp | TIMESTAMP | - | - | Set to the transformation run timestamp in UTC. | N | Timestamp when the order fact row was loaded or refreshed. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| olist_orders_dataset | orders | Base | order_id | One row per order | Keep all 99,441 rows, any status. |
| olist_customers_dataset | customers | Left | orders.customer_id = customers.customer_id | One-to-one (0 orphans) | Select `customer_id`, `customer_unique_id` only. |
| olist_order_items_dataset | items | Left | orders.order_id = items.order_id | One-to-one after aggregation (775 orders have no items) | Aggregate to `order_id` first: count lines, count distinct `seller_id`, sum `price`, sum `freight_value`. |
| olist_order_payments_dataset | pay | Left | orders.order_id = pay.order_id | One-to-one after aggregation (1 order has no payments) | Aggregate to `order_id` first: sum `payment_value`, max `payment_installments`, and `payment_type` of the row with the lowest `payment_sequential`. |
| olist_order_reviews_dataset | rev | Left | orders.order_id = rev.order_id | One-to-one after selecting the latest review (768 orders have no review) | Rank reviews per `order_id` by `review_answer_timestamp` descending, then `review_id` descending; keep rank 1; count rows for `has_review`. |

# Business Rules and Edge Cases

- Items, payments and reviews are each one-to-many from orders. Each is aggregated to `order_id` before joining, so amounts are never multiplied. All joins from orders are left joins.
- An order is a row in this table, any status, unless a status filter is stated.
- Delivered order: `order_status = 'delivered'` and `order_delivered_customer_date` is not null (96,470 expected; 8 delivered orders without a delivery date are excluded).
- On-time delivery compares the date part of the delivery timestamp with the estimated date. The estimate is stored at midnight, so a timestamp comparison wrongly marks same-day deliveries late (91.9% instead of 93.2%).
- Orders with no items (775: unavailable 603, canceled 164, created 5, invoiced 2, shipped 1) have `item_count`, `seller_count`, `items_price_total` and `freight_total` of 0.
- `payment_total` is never used for revenue. It differs from `items_price_total + freight_total` for 303 orders. Payments include 9 zero-value rows and 2 rows with 0 installments; they are kept as is.
- Source timestamps are out of order for some orders (carrier before approval 1,359; carrier before purchase 166; customer delivery before carrier 23). They are kept as loaded and not corrected.
- Review text is not carried into this table; it belongs in `fact_reviews`.
- Revenue, GMV and AOV are not stored columns. They are derived from `items_price_total`, `is_delivered` and `is_canceled` per the gold model definitions.
- Apply a full-overwrite, Type 1 load because the source is a static snapshot.

# Data Quality Checks

- Gold row count must equal 99,441 and `order_id` must be unique and non-null.
- `customer_unique_id` must be non-null and resolve to `dim_customer.customer_unique_id` (run after dim_customer loads).
- `order_status` must have exactly 8 distinct values.
- `order_purchase_date` must resolve to `dim_date.calendar_date` (run after dim_date loads).
- `sum(item_count)` must equal 112,650; `count(item_count = 0)` must equal 775.
- `sum(items_price_total)` where `is_delivered` must equal 13,220,248.93 (revenue; 13,221,498.11 means the delivery-date condition was dropped); for orders where `is_canceled` is false it must equal 13,494,400.74 (GMV); `sum(freight_total)` over all orders must equal 2,251,909.54.
- `count(is_delivered)` true must equal 96,470; `is_on_time` true must equal 89,936; delivered and not on time must equal 6,534.
- `is_on_time`, `delivery_days` and `delivery_delay_days` must be null exactly when `is_delivered` is false.
- `delivery_days` must be 0 or greater (no negatives expected); a negative value fails the load.
- `payment_total`, `payment_type_primary` and `payment_installments_max` are null for exactly 1 order (no payments); `payment_type_primary` is non-null for the other 99,440.
- `has_review` is false, and `review_score` is null, for exactly 768 orders; `review_score` must be between 1 and 5 otherwise.
- Any check failure fails the load.

# Open Questions

- None.
