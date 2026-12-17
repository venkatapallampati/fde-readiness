---
space: Olist order fulfilment
catalog_schema: fde_lab.gold
sources: docs/gold_model.md (v0.4), m2-genie/comments/*.sql
version: 0.4
status: draft
---

# Genie space: Olist order fulfilment

The source in git for the Genie space configuration. Genie does not read this file: paste each section into its field in the space settings. When the space changes, change this file first.

Field names are from the Genie Agents interface (About, Resources, Instructions, Examples).

| Section | Paste into |
|---|---|
| Scope: description only | About |
| Scope: tables | Resources > Knowledge (add each table) |
| General instructions, including the join keys (rule 13) | Instructions > General instructions |
| Example SQL queries | Examples > Add (title = the question) |
| Sample questions | The starter questions shown in Chat |

Paste only the content of a section, never this file's headings, tables or notes.

Column meaning lives in the Unity Catalog comments (`m2-genie/comments/`). This file holds only what crosses tables, sets defaults, or needs exact SQL.

# Scope

**Description:** Order fulfilment for the Olist Brazilian marketplace, 2016-09 to 2018-10: orders, item sales, delivery performance, customers by market, sellers and product categories.

**Tables (6):**

| Table | Why it is in scope |
|---|---|
| `fde_lab.gold.fact_orders` | Order-level measures: revenue, GMV, AOV, delivery, customers |
| `fde_lab.gold.fact_order_items` | Item-level measures: revenue by product, category and seller; active sellers |
| `fde_lab.gold.dim_customer` | Market (customer state and region) |
| `fde_lab.gold.dim_seller` | Seller location |
| `fde_lab.gold.dim_product` | Product category |
| `fde_lab.gold.dim_date` | Calendar periods and the trend window |

**Out of scope:** `fact_reviews` (review text and sentiment), payment detail, geolocation. Add a table only when a question needs it; every extra table is another way for Genie to pick the wrong one.

# Join relationships

The Genie Agents interface has no separate join setting, so the join keys are rule 13 of the general instructions. All joins are many to one, from the fact (left) to the dimension or order (right). If a join setting appears later, move them there and remove rule 13.

# General instructions

Paste the numbered list as is.

1. The data is a static snapshot. Its as-of date is 2018-10-17. Measure every relative period ("last 12 months", "this year", "recent") back from 2018-10-17, never from current_date().
2. For trends over time, filter dim_date.is_in_trend_window = true (2017-01-01 to 2018-08-31); data outside it is sparse. Do not apply this filter to as-of windows such as Active customer or Active seller, which run to 2018-10-17.
3. Order-level questions (order counts, AOV, delivery, customers) use fact_orders. Product, category and seller questions use fact_order_items. Never sum fact_orders.items_price_total after joining fact_orders to fact_order_items: each order total is repeated once per item line.
4. Revenue, GMV and AOV follow the example SQL queries exactly. Freight is never part of revenue or GMV; report it separately. payment_total is never revenue.
5. A delivered order is is_delivered = true. Never filter order_status = 'delivered' to mean delivered.
6. Count customers with COUNT(DISTINCT customer_unique_id). Never count customer_id.
7. Market means the customer state (dim_customer.customer_state), rolled up to dim_customer.customer_region when asked. A seller location is never a market. Customer location is as of the latest order of each person.
8. Product category means dim_product.product_category_name_english.
9. City values are lowercase with no accents. Write city filters the same way, for example customer_city = 'sao paulo'.
10. Round money to 2 decimals and rates to 1 decimal place as a percentage. Compute every share or percentage from unrounded values, and round only the final number. Say which definition you used, for example "Revenue (delivered orders, excluding freight)".
11. All amounts are Brazilian reais. Label them BRL or R$, never $ or USD.
12. Report only what the query results show; do not add business conclusions the results do not support. The data is a snapshot as of 2018-10-17. For orders not delivered, canceled or unavailable, report their age (days from order_purchase_date to 2018-10-17) and call them "not delivered as of the snapshot". Never describe them as in transit, in the pipeline, with carriers or being prepared.
13. Join keys (all many to one, left to right):
- fact_orders.customer_unique_id = dim_customer.customer_unique_id
- fact_orders.order_purchase_date = dim_date.calendar_date
- fact_order_items.order_id = fact_orders.order_id
- fact_order_items.product_id = dim_product.product_id
- fact_order_items.seller_id = dim_seller.seller_id
- fact_order_items.customer_unique_id = dim_customer.customer_unique_id
- fact_order_items.order_purchase_date = dim_date.calendar_date
fact_order_items already has order_status, is_delivered, order_purchase_date and customer_unique_id; join it to fact_orders only for order-level columns.

14. Sales means GMV: the sum of items_price_total where is_canceled_or_unavailable = false, excluding freight. Label it "Sales (GMV, excluding freight)". Revenue is delivered merchandise value at seller listing prices, not Olist commission income. Olist commission, fees and profit are not in this data; if asked for them, say so.

**History (assignment 2.2):** "sales" was left undefined until a baseline was recorded on 2026-12-17. Genie then answered "What were total sales?" with revenue (13,220,248.93) by reusing the revenue example query, and did not say the term was ambiguous. Rule 14 and the "What were total sales?" example fix it; see the gold model Decisions.

# Example SQL queries

Each query's title is the question to paste as its title. The expected value comes from `docs/gold_model.md`. After pasting, run each one in the space and check the result.

### What is total revenue?

Expected: 13,220,248.93

```sql
SELECT ROUND(SUM(items_price_total), 2) AS revenue
FROM fde_lab.gold.fact_orders
WHERE is_delivered = true;
```

### What is total GMV?

Expected: 13,494,400.74

```sql
SELECT ROUND(SUM(items_price_total), 2) AS gmv
FROM fde_lab.gold.fact_orders
WHERE is_canceled_or_unavailable = false;
```

### What were total sales?

Expected: 13,494,400.74, labelled "Sales (GMV, excluding freight)"

```sql
SELECT ROUND(SUM(items_price_total), 2) AS sales_gmv
FROM fde_lab.gold.fact_orders
WHERE is_canceled_or_unavailable = false;
```

### What is the average order value?

Expected: 137.04

```sql
SELECT ROUND(SUM(items_price_total) / COUNT(*), 2) AS average_order_value
FROM fde_lab.gold.fact_orders
WHERE is_delivered = true
  AND item_count > 0;
```

### How many active customers are there?

Expected: 66,859

```sql
SELECT COUNT(DISTINCT customer_unique_id) AS active_customers
FROM fde_lab.gold.fact_orders
WHERE is_canceled_or_unavailable = false
  AND order_purchase_date BETWEEN DATE'2017-10-18' AND DATE'2018-10-17';
```

### How many active sellers are there?

Expected: 2,558

```sql
SELECT COUNT(DISTINCT seller_id) AS active_sellers
FROM fde_lab.gold.fact_order_items
WHERE order_status NOT IN ('canceled', 'unavailable')
  AND order_purchase_date BETWEEN DATE'2017-10-18' AND DATE'2018-10-17';
```

### What is the on-time delivery rate?

Expected: 93.2 (89,936 on time of 96,470 delivered)

```sql
SELECT ROUND(100 * COUNT_IF(is_on_time) / COUNT_IF(is_delivered), 1) AS on_time_delivery_rate_pct
FROM fde_lab.gold.fact_orders;
```

### Break down the difference between GMV and revenue by order status

Expected (checked on fde_lab.gold, 2026-12-17): 6 rows summing to 274,151.81. shipped 1,107 orders, 150,727.44 (55.0%), median 283 days before the as-of date; invoiced 314, 61,526.37 (22.4%), 335 days; processing 301, 60,439.22 (22.0%), 393 days; delivered without a delivery date 8, 1,249.18 (0.5%); approved 2, 209.60 (0.1%); created 5, 0.00.

```sql
SELECT order_status,
       COUNT(*) AS orders,
       ROUND(SUM(items_price_total), 2) AS gap_value,
       ROUND(100 * SUM(items_price_total) / SUM(SUM(items_price_total)) OVER (), 1) AS share_of_gap_pct,
       MIN(order_purchase_date) AS oldest_purchase,
       MAX(order_purchase_date) AS newest_purchase,
       CAST(percentile(datediff(DATE'2018-10-17', order_purchase_date), 0.5) AS INT) AS median_days_before_as_of
FROM fde_lab.gold.fact_orders
WHERE is_canceled_or_unavailable = false
  AND is_delivered = false
GROUP BY order_status
ORDER BY gap_value DESC;
```

### What is revenue by market?

Expected: 27 rows; the rows sum to the total revenue 13,220,248.93.

```sql
SELECT c.customer_state AS market,
       ROUND(SUM(o.items_price_total), 2) AS revenue
FROM fde_lab.gold.fact_orders o
JOIN fde_lab.gold.dim_customer c
  ON o.customer_unique_id = c.customer_unique_id
WHERE o.is_delivered = true
GROUP BY c.customer_state
ORDER BY revenue DESC;
```

### What is revenue by product category?

Expected: the rows sum to the total revenue 13,220,248.93.

```sql
SELECT p.product_category_name_english AS product_category,
       ROUND(SUM(i.price), 2) AS revenue
FROM fde_lab.gold.fact_order_items i
JOIN fde_lab.gold.dim_product p
  ON i.product_id = p.product_id
WHERE i.is_delivered = true
GROUP BY p.product_category_name_english
ORDER BY revenue DESC;
```

### What is the monthly revenue trend?

Expected: 20 rows, 2017-01 to 2018-08.

```sql
SELECT d.year_month,
       ROUND(SUM(o.items_price_total), 2) AS revenue
FROM fde_lab.gold.fact_orders o
JOIN fde_lab.gold.dim_date d
  ON o.order_purchase_date = d.calendar_date
WHERE o.is_delivered = true
  AND d.is_in_trend_window = true
GROUP BY d.year_month
ORDER BY d.year_month;
```

# Sample questions

1. What is total revenue, and how does it compare with GMV?
2. Which markets have the most active customers?
3. What is the on-time delivery rate by region?
4. Which product categories bring in the most revenue?
5. How has monthly revenue changed over the trend window?
