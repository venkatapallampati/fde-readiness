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
version: 0.2
status: reviewed
---

# Purpose

Provides one analysis-ready record per order, in any status, combining the order's lifecycle timestamps with its item, payment, delivery and review measures. It supports questions about order volume and item value, delivery speed and reliability, payment methods and review scores.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| order_id | STRING | olist_orders_dataset.order_id | STRING(32) | Trim whitespace; primary key. | N | Unique identifier for an order. |
| customer_id | STRING | olist_orders_dataset.customer_id | STRING(32) | Trim whitespace. | N | Per-order customer key from the source. |
| customer_unique_id | STRING | olist_customers_dataset.customer_unique_id | STRING(32) | Left join customers on `customer_id`; trim whitespace. Foreign key to `dim_customer`. | N | The person who placed the order. |
| order_status | STRING | olist_orders_dataset.order_status | STRING | Trim whitespace; direct. | N | Current lifecycle status of the order. |
| order_purchase_timestamp | TIMESTAMP | olist_orders_dataset.order_purchase_timestamp | TIMESTAMP | Parse per the source parsing rule; no time-zone conversion. | N | When the customer placed the order. |
| order_approved_at | TIMESTAMP | olist_orders_dataset.order_approved_at | TIMESTAMP | Parse per the source parsing rule; empty becomes null. | Y | When payment was approved. |
| order_delivered_carrier_date | TIMESTAMP | olist_orders_dataset.order_delivered_carrier_date | TIMESTAMP | Parse per the source parsing rule; empty becomes null. | Y | When the order was handed to the carrier. |
| order_delivered_customer_date | TIMESTAMP | olist_orders_dataset.order_delivered_customer_date | TIMESTAMP | Parse per the source parsing rule; empty becomes null. | Y | When the customer received the order. |
| order_estimated_delivery_date | TIMESTAMP | olist_orders_dataset.order_estimated_delivery_date | TIMESTAMP (midnight) | Parse per the source parsing rule; keep the midnight time part. | N | Delivery date promised to the customer. |
| order_purchase_date | DATE | olist_orders_dataset.order_purchase_timestamp | TIMESTAMP | `to_date(order_purchase_timestamp)`. Foreign key to `dim_date.calendar_date`. | N | Calendar date the order was placed. |
| item_count | INT | olist_order_items_dataset.order_item_id | INT | Count item lines per `order_id` (each unit is its own row); coalesce to 0 when the order has no items. | N | Number of item lines in the order. |
| seller_count | INT | olist_order_items_dataset.seller_id | STRING(32) | Count distinct `seller_id` per `order_id`; coalesce to 0 when the order has no items. | N | Number of distinct sellers in the order. |
| items_price_total | DECIMAL(12,2) | olist_order_items_dataset.price | DECIMAL | Cast `price` to DECIMAL(12,2), then sum per `order_id`; coalesce to 0 when the order has no items. | N | Total item price of the order, excluding freight. |
| freight_total | DECIMAL(12,2) | olist_order_items_dataset.freight_value | DECIMAL | Cast `freight_value` to DECIMAL(12,2), then sum per `order_id`; coalesce to 0 when the order has no items. | N | Total freight charged on the order; reported separately from revenue. |
| payment_total | DECIMAL(12,2) | olist_order_payments_dataset.payment_value | DECIMAL | Cast `payment_value` to DECIMAL(12,2), then sum per `order_id`; null when the order has no payment rows. Do not coalesce to 0. | Y | Amount the customer paid. Not revenue. |
| payment_type_primary | STRING | olist_order_payments_dataset.payment_type; olist_order_payments_dataset.payment_sequential | STRING; INT | `payment_type` of the order's payment row with the lowest `payment_sequential`, compared as an integer; trim whitespace; null when the order has no payment rows. | Y | Main payment method of the order: the first payment by sequence. |
| payment_installments_max | INT | olist_order_payments_dataset.payment_installments | INT | Cast to INT, then take the maximum per `order_id`; null when the order has no payment rows. | Y | Highest installment count across the order's payments. |
| is_delivered | BOOLEAN | olist_orders_dataset.order_status; olist_orders_dataset.order_delivered_customer_date | STRING; TIMESTAMP | `order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL`. | N | Delivered order, per the gold model. |
| is_on_time | BOOLEAN | olist_orders_dataset.order_delivered_customer_date; olist_orders_dataset.order_estimated_delivery_date | TIMESTAMP; TIMESTAMP | When `is_delivered`: `to_date(order_delivered_customer_date) <= to_date(order_estimated_delivery_date)`. Null when not delivered. | Y | Order delivered on or before the estimated date. |
| delivery_days | INT | olist_orders_dataset.order_purchase_timestamp; olist_orders_dataset.order_delivered_customer_date | TIMESTAMP; TIMESTAMP | When `is_delivered`: `datediff(to_date(order_delivered_customer_date), to_date(order_purchase_timestamp))`. Null when not delivered. | Y | Calendar days from purchase to customer delivery. |
| delivery_delay_days | INT | olist_orders_dataset.order_delivered_customer_date; olist_orders_dataset.order_estimated_delivery_date | TIMESTAMP; TIMESTAMP | When `is_delivered`: `datediff(to_date(order_delivered_customer_date), to_date(order_estimated_delivery_date))`. Null when not delivered. | Y | Days late (positive) or early (negative) against the estimate. |
| is_canceled_or_unavailable | BOOLEAN | olist_orders_dataset.order_status | STRING | `order_status IN ('canceled', 'unavailable')`. | N | Order whose status is canceled or unavailable. |
| review_score | INT | olist_order_reviews_dataset.review_score; olist_order_reviews_dataset.review_answer_timestamp; olist_order_reviews_dataset.review_id | INT; TIMESTAMP; STRING(32) | Score of the order's latest review by `review_answer_timestamp` (tie-break: highest `review_id`); null when the order has no review. | Y | Order review score, 1 to 5. |
| is_reviewed | BOOLEAN | olist_order_reviews_dataset.order_id | STRING(32) | True when at least one review row exists for the order, otherwise false. | N | Whether the order has been reviewed. |
| etl_load_timestamp | TIMESTAMP | - | - | Set to the transformation run timestamp in UTC. | N | Timestamp when the order fact row was loaded or refreshed. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| olist_orders_dataset | orders | Base | order_id | One row per order | Keep all 99,441 rows, any status. |
| olist_customers_dataset | customers | Left | orders.customer_id = customers.customer_id | One-to-one (0 orphans) | Select `customer_id` and `customer_unique_id` only. |
| olist_order_items_dataset | items | Left | orders.order_id = items.order_id | One-to-one after aggregation (775 orders have no items) | Aggregate to `order_id` first: count lines, count distinct `seller_id`, sum `price`, sum `freight_value`. |
| olist_order_payments_dataset | pay | Left | orders.order_id = pay.order_id | One-to-one after aggregation (1 order has no payments) | Aggregate to `order_id` first: sum `payment_value`, maximum `payment_installments`, and `payment_type` of the row with the lowest `payment_sequential`. |
| olist_order_reviews_dataset | rev | Left | orders.order_id = rev.order_id | One-to-one after selecting the latest review (768 orders have no review) | Rank reviews per `order_id` by `review_answer_timestamp` descending, then `review_id` descending; keep rank 1. |

# Business Rules and Edge Cases

- Source parsing: read from the `fde_lab.bronze.*` tables of the same names (`olist_orders_dataset`, `olist_customers_dataset`, `olist_order_items_dataset`, `olist_order_payments_dataset`, `olist_order_reviews_dataset`). Bronze columns are strings; trim them, treat empty strings as null, and cast to the target types. Timestamps are strings in the format `yyyy-MM-dd HH:mm:ss`.
- Items, payments and reviews are each one-to-many from orders. Aggregate each to `order_id` before joining, so amounts are never multiplied.
- Delivered order means `order_status = 'delivered'` and a non-null `order_delivered_customer_date`. 8 orders with status `delivered` have no delivery date and are not counted as delivered.
- On-time delivery compares dates. The estimate is stored at midnight, so a timestamp comparison gives an on-time rate of 91.9% instead of the correct 93.2%.
- Delivery days is a calendar-date difference, not elapsed hours.
- The 775 orders with no items (unavailable 603, canceled 164, created 5, invoiced 2, shipped 1) have `item_count`, `seller_count`, `items_price_total` and `freight_total` of 0.
- 80 orders have payments but no `payment_sequential` of 1; their primary payment type comes from the lowest sequence present.
- `payment_total` is never used for revenue. It differs from `items_price_total + freight_total` by more than 0.01 for 303 of the 98,665 orders that have both items and payments.
- Payments include 9 zero-value rows and 2 rows with 0 installments; they are kept as is.
- Some source timestamps are out of order (carrier before approval 1,359; carrier before purchase 166; customer delivery before carrier 23). They are kept as loaded.
- Review text is not carried into this table; it belongs in `fact_reviews`.
- Revenue, GMV and average order value are not stored columns. They are derived from `items_price_total`, `is_delivered` and `is_canceled_or_unavailable` using the gold model definitions.
- Apply a full-overwrite, Type 1 load because the source is a static snapshot.

# Data Quality Checks

- Gold row count must equal 99,441, and `order_id` must be unique and non-null.
- `customer_unique_id` must be non-null and resolve to `dim_customer.customer_unique_id` (run after `dim_customer` loads).
- `order_purchase_date` must resolve to `dim_date.calendar_date` (run after `dim_date` loads).
- `order_status` must have exactly 8 distinct values.
- `sum(item_count)` must equal 112,650, and exactly 775 rows must have `item_count = 0`.
- `sum(items_price_total)` where `is_delivered` must equal 13,220,248.93 (revenue); 13,221,498.11 means the delivery-date condition was dropped.
- `sum(items_price_total)` where not `is_canceled_or_unavailable` must equal 13,494,400.74 (GMV).
- `sum(freight_total)` over all orders must equal 2,251,909.54.
- Exactly 96,470 rows must have `is_delivered` true.
- Among delivered orders, `is_on_time` must be true for 89,936 and false for 6,534.
- `is_on_time`, `delivery_days` and `delivery_delay_days` must be null exactly when `is_delivered` is false.
- `delivery_days` must be 0 or greater.
- `payment_total`, `payment_type_primary` and `payment_installments_max` must be null for exactly 1 order.
- `is_reviewed` must be false, and `review_score` null, for exactly 768 orders; every other `review_score` must be between 1 and 5.
- `customer_id`, `order_status`, `order_purchase_timestamp`, `order_estimated_delivery_date`, `order_purchase_date`, `item_count`, `seller_count`, `items_price_total`, `freight_total`, `is_delivered`, `is_canceled_or_unavailable` and `is_reviewed` must be non-null.
- Every string column must equal its own trimmed value.
- Any check failure fails the load.

# Open Questions

- None
