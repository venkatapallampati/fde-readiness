---
table: fde_lab.gold.fact_order_items
layer: gold
domain: orders
grain: one row per order_id and order_item_id
primary_key: order_id, order_item_id
load_type: full
scd_type: 1
source_tables:
  - olist_order_items_dataset
  - olist_orders_dataset
  - olist_customers_dataset
owner: TBD
version: 0.2
status: reviewed
---

# Purpose

Provides one analysis-ready record for each item line in an order, with its product, seller, price and freight. It supports item revenue by product, category or seller, and shows whether an order reached the carrier after the item's shipping limit.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| order_id | STRING | olist_order_items_dataset.order_id | STRING(32) | Trim whitespace; part of the primary key. | N | Order that the item line belongs to. |
| order_item_id | INT | olist_order_items_dataset.order_item_id | INT | Cast to INT; part of the primary key. | N | Line number of the item within the order. |
| product_id | STRING | olist_order_items_dataset.product_id | STRING(32) | Trim whitespace. Foreign key to `dim_product`. | N | Product on the item line. |
| seller_id | STRING | olist_order_items_dataset.seller_id | STRING(32) | Trim whitespace. Foreign key to `dim_seller`. | N | Seller of the item. |
| price | DECIMAL(12,2) | olist_order_items_dataset.price | DECIMAL | Cast to DECIMAL(12,2). | N | Price of the item, excluding freight. |
| freight_value | DECIMAL(12,2) | olist_order_items_dataset.freight_value | DECIMAL | Cast to DECIMAL(12,2). | N | Freight charged for the item. |
| shipping_limit_date | TIMESTAMP | olist_order_items_dataset.shipping_limit_date | TIMESTAMP | Parse per the source parsing rule; direct, including values past 2018-12-31. | N | Shipping limit recorded for the item. |
| order_status | STRING | olist_orders_dataset.order_status | STRING | Left join orders on `order_id`; trim whitespace. | N | Current lifecycle status of the order. |
| is_delivered | BOOLEAN | olist_orders_dataset.order_status; olist_orders_dataset.order_delivered_customer_date | STRING; TIMESTAMP | `order_status = 'delivered' AND order_delivered_customer_date IS NOT NULL`. | N | The item belongs to a delivered order, per the gold model. |
| order_purchase_date | DATE | olist_orders_dataset.order_purchase_timestamp | TIMESTAMP | `to_date(order_purchase_timestamp)`. Foreign key to `dim_date.calendar_date`. | N | Calendar date the order was placed. |
| customer_unique_id | STRING | olist_customers_dataset.customer_unique_id | STRING(32) | Left join orders on `order_id`, then customers on `customer_id`; trim whitespace. Foreign key to `dim_customer`. | N | The person who placed the order. |
| is_shipped_late_to_carrier | BOOLEAN | olist_orders_dataset.order_delivered_carrier_date; olist_order_items_dataset.shipping_limit_date | TIMESTAMP; TIMESTAMP | `order_delivered_carrier_date > shipping_limit_date`, comparing full timestamps; null when there is no carrier date. | Y | Seller performance measure: the order reached the carrier after the item's shipping limit. |
| etl_load_timestamp | TIMESTAMP | - | - | Set to the transformation run timestamp in UTC. | N | Timestamp when the order item fact row was loaded or refreshed. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| olist_order_items_dataset | items | Base | order_id, order_item_id | One row per item line | Keep all 112,650 rows, any order status. |
| olist_orders_dataset | orders | Left | items.order_id = orders.order_id | Many-to-one (0 orphans) | Select `order_id`, `customer_id`, `order_status`, `order_purchase_timestamp`, `order_delivered_carrier_date` and `order_delivered_customer_date` only. |
| olist_customers_dataset | customers | Left | orders.customer_id = customers.customer_id | Many-to-one from item lines; one-to-one from orders (0 orphans) | Select `customer_id` and `customer_unique_id` only. |

# Business Rules and Edge Cases

- Source parsing: read from the `fde_lab.bronze.*` tables of the same names (`olist_order_items_dataset`, `olist_orders_dataset`, `olist_customers_dataset`). Bronze columns are strings; trim them, treat empty strings as null, and cast to the target types. Timestamps are strings in the format `yyyy-MM-dd HH:mm:ss`.
- There is no quantity column. Each unit is its own row, so count rows to count units.
- Orders with no items have no row in this table, so the table covers 98,666 orders.
- Revenue from this table is the sum of `price` where `is_delivered` is true. Filtering on `order_status = 'delivered'` alone includes 8 orders with no delivery date and gives 13,221,498.11 instead of 13,220,248.93.
- GMV is the sum of `price` for orders not `canceled` or `unavailable`.
- Freight is always reported separately from revenue.
- `order_delivered_carrier_date` is recorded once per order. In the 1,278 orders with more than one seller, every item is compared against the same carrier date.
- Active seller is computed from this table per the gold model: items on orders not `canceled` or `unavailable`, with `order_purchase_date` from 2017-10-18 to 2018-10-17 inclusive.
- Apply a full-overwrite, Type 1 load because the source is a static snapshot.

# Data Quality Checks

- Gold row count must equal 112,650, and `order_id` plus `order_item_id` must be unique and non-null.
- `count(distinct order_id)` must equal 98,666.
- `sum(price)` must equal 13,591,643.70 and `sum(freight_value)` must equal 2,251,909.54.
- `sum(price)` where `is_delivered` must equal 13,220,248.93 (revenue).
- `sum(price)` for orders not `canceled` or `unavailable` must equal 13,494,400.74 (GMV).
- `is_delivered` must be true for 110,189 rows, covering 96,470 distinct orders.
- `is_delivered` must match `fact_orders.is_delivered` for every `order_id` (run after `fact_orders` loads).
- `price` must be greater than 0 and `freight_value` must be 0 or greater.
- Active sellers must equal 2,558.
- `product_id`, `seller_id`, `price`, `freight_value`, `shipping_limit_date`, `order_status`, `is_delivered`, `order_purchase_date` and `customer_unique_id` must be non-null.
- Every string column must equal its own trimmed value.
- Every `product_id`, `seller_id`, `customer_unique_id` and `order_purchase_date` must resolve to `dim_product`, `dim_seller`, `dim_customer` and `dim_date` (run after those tables load).
- `is_shipped_late_to_carrier` must be true for 10,423 rows, false for 101,033 and null for 1,194.
- Rows with `shipping_limit_date` after 2018-12-31 are flagged; 4 are expected. This check logs a warning.
- Any check failure fails the load, except the `shipping_limit_date` flag.

# Open Questions

- None
