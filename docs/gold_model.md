---
title: Olist Gold model
catalog_schema: fde_lab.gold
owner: TBD
version: 0.4
status: draft
---

# Olist Gold Model

The design source for every Gold STTM. `/generate-sttm` reads this file for a table's grain, columns and business definitions. If a definition is not here, it is an open question, not something to invent.

- Data facts and join rules: `docs/data_profile.md`
- Usable window for trends: 2017-01-01 to 2018-08-31 (2016 and post-August 2018 are sparse)
- Data "as-of" date: **2018-10-17** (latest `order_purchase_timestamp`). Relative periods such as "last 12 months" are measured from this date, never from `current_date()`.
- Currency: every amount (item `price`, `freight_value`, `payment_value` and the totals built from them) is in Brazilian reais (BRL, shown as R$). Never label amounts with $ or USD.
- Order status: `order_status` is the last status recorded in the snapshot, not a live state. Most orders still `shipped`, `invoiced` or `processing` were placed months before the as-of date, so they are not known to be in progress.

## Table list

| Table | Type | Grain | Primary key | Expected rows | Sources |
|---|---|---|---|---:|---|
| `dim_customer` | Dimension | one row per person | `customer_unique_id` | 96,096 | customers, orders, geolocation |
| `dim_seller` | Dimension | one row per seller | `seller_id` | 3,095 | sellers, geolocation |
| `dim_product` | Dimension | one row per product | `product_id` | 32,951 | products, category translation |
| `dim_date` | Dimension | one row per calendar day | `calendar_date` | 2016-09-01 to 2018-12-31 | generated |
| `fact_orders` | Fact | one row per order | `order_id` | 99,441 | orders, customers, items, payments, reviews |
| `fact_order_items` | Fact | one row per item line | `order_id`, `order_item_id` | 112,650 | order items, orders, customers |
| `fact_reviews` | Fact | one row per review and order pair | `review_id`, `order_id` | 99,224 | order reviews |

Out of scope: a payments fact (payments are aggregated into `fact_orders`) and a geolocation table (rolled up into the dimensions).

# Business Definitions

These are the approved definitions for Genie instructions, STTM derivations and evaluation answers.

| Term | Definition | Expected value |
|---|---|---|
| **Customer** | A person, identified by `customer_unique_id`. Never count `customer_id`, which is one per order. | 96,096 customers |
| **Repeat customer** | A customer with more than one order. | 2,997 |
| **Active customer** | A customer with at least one order not `canceled` or `unavailable` in the 12 months up to the as-of date: `order_purchase_date` from 2017-10-18 to 2018-10-17 inclusive. | 66,859 |
| **Active seller** | A seller with at least one item on an order not `canceled` or `unavailable` in the same 12-month window as **Active customer**. Computed from `fact_order_items`; never stored in `dim_seller`. | 2,558 (of 3,095 sellers) |
| **Order** | A row in `fact_orders`, any status, unless a status filter is stated. | 99,441 |
| **Delivered order** | `order_status = 'delivered'` **and** `order_delivered_customer_date` is not null. (8 delivered orders have no delivery date and are excluded.) | 96,470 |
| **On-time delivery** | A delivered order where the **date** part of `order_delivered_customer_date` ≤ `order_estimated_delivery_date`. Compare dates, not timestamps: the estimate is stored at midnight, so a timestamp comparison wrongly marks same-day deliveries late. | 89,936 |
| **Late delivery** | A delivered order that is not on time. | 6,534 |
| **On-time delivery rate** | On-time deliveries ÷ delivered orders. Non-delivered orders are excluded from both sides. | 93.2% (91.9% if timestamps are compared: the wrong answer) |
| **Revenue** | Sum of item `price` for **delivered orders** (per the **Delivered order** definition: status `delivered` **and** a delivery date). Excludes freight. This is delivered merchandise value at seller listing prices, not Olist's own commission income, which is not in this dataset. | 13,220,248.93 (13,221,498.11 if the delivery-date condition is wrongly dropped: the 8 dateless delivered orders hold 1,249.18) |
| **GMV (gross merchandise value)** | Sum of item `price` for all orders except `canceled` and `unavailable`. Excludes freight. | 13,494,400.74 |
| **Sales** | Same as **GMV**. Always label it "Sales (GMV, excluding freight)". | 13,494,400.74 |
| **Freight** | Sum of `freight_value`. Always reported separately from revenue. | 2,251,909.54 (all orders) |
| **Average order value (AOV)** | Revenue ÷ delivered orders that have items (all 96,470 delivered orders have items). | 137.04 |
| **Payment value** | Amount the customer paid (`payment_value`). Not the same as revenue: it includes freight and installment effects, and differs from price + freight by more than 0.01 for 303 of the 98,665 orders that have both items and payments. Never use it for revenue. | — |
| **Delivery days** | Calendar-date difference: date of `order_delivered_customer_date` minus date of `order_purchase_timestamp`. Delivered orders only. Uses dates, not elapsed hours, to match **On-time delivery** and **Delivery delay days**. (Floor of elapsed time would differ for 38,901 delivered orders.) | min 0 (no negatives) |
| **Delivery delay days** | Date of `order_delivered_customer_date` minus `order_estimated_delivery_date`. Negative means early. | — |
| **Order review score** | The score of the order's latest review, by `review_answer_timestamp`. Orders without a review have a null score. | — |
| **Positive / negative review** | Positive: score 4 or 5. Negative: score 1 or 2. Score 3 is neutral. | — |
| **Market** | The **customer's** state (`customer_state`), rolled up to region when asked. A seller's location is not a market. | 27 states |
| **Region** | IBGE macro-region derived from state: Norte, Nordeste, Centro-Oeste, Sudeste, Sul (mapping in `dim_seller.md`). | 5 regions |
| **Product category** | English category name. If a category has no translation, use the Portuguese name; if the product has no category, use `unknown`. | — |

# Tables

## dim_customer

One row per person (`customer_unique_id`). A person with several orders has several `customer_id` values; this table collapses them.

| Column | Type | Definition / rule |
|---|---|---|
| `customer_unique_id` | STRING | Primary key. |
| `customer_zip_code_prefix` | STRING | From the customer's **most recent order** (by `order_purchase_timestamp`). 250 people have more than one zip code. Keep as string. |
| `customer_city` | STRING | Same most-recent-order rule; trim, lowercase, strip accents. |
| `customer_state` | STRING | Same most-recent-order rule. 39 people have more than one state. |
| `customer_region` | STRING | Region from `customer_state`. |
| `customer_latitude`, `customer_longitude` | DOUBLE | Geolocation rollup per zip prefix, same rule as `dim_seller`. Null when the prefix has no match. |
| `etl_load_timestamp` | TIMESTAMP | Load time (UTC). |

No activity metrics (order count, first or last order date, active flag): they belong to the facts.

## dim_seller

See `docs/sttm/dim_seller.md`.

## dim_product

| Column | Type | Definition / rule |
|---|---|---|
| `product_id` | STRING | Primary key. |
| `product_category_name` | STRING | Portuguese category; `unknown` when null (610 products). |
| `product_category_name_english` | STRING | Per the **Product category** definition. 13 products in 2 untranslated categories keep the Portuguese name. |
| `product_name_length` | INT | From `product_name_lenght` (source header is misspelled). |
| `product_description_length` | INT | From `product_description_lenght`. |
| `product_photos_qty` | INT | Direct. |
| `product_weight_g` | INT | Null when 0 (invalid). |
| `product_length_cm`, `product_height_cm`, `product_width_cm` | INT | Direct. |
| `product_volume_cm3` | INT | length × height × width; null if any is null. |
| `etl_load_timestamp` | TIMESTAMP | Load time (UTC). |

## dim_date

| Column | Type | Definition / rule |
|---|---|---|
| `calendar_date` | DATE | Primary key; every day from 2016-09-01 to 2018-12-31. |
| `year`, `quarter`, `month`, `day_of_month` | INT | Calendar parts. |
| `month_name`, `day_name` | STRING | English names. |
| `year_month` | STRING | `YYYY-MM`, for monthly trends. |
| `is_weekend` | BOOLEAN | Saturday or Sunday. |
| `is_in_trend_window` | BOOLEAN | True from 2017-01-01 to 2018-08-31. |

## fact_orders

One row per order. Items, payments and reviews are aggregated to `order_id` **before** joining, so amounts are never multiplied.

| Column | Type | Definition / rule |
|---|---|---|
| `order_id` | STRING | Primary key. |
| `customer_id` | STRING | Per-order customer key from the source. |
| `customer_unique_id` | STRING | Foreign key to `dim_customer`. |
| `order_status` | STRING | Direct (8 values). |
| `order_purchase_timestamp`, `order_approved_at`, `order_delivered_carrier_date`, `order_delivered_customer_date`, `order_estimated_delivery_date` | TIMESTAMP | Direct; source names kept. |
| `order_purchase_date` | DATE | Date part of purchase timestamp; foreign key to `dim_date`. |
| `item_count` | INT | Count of item lines; 0 for the 775 orders with no items. |
| `seller_count` | INT | Distinct sellers in the order. |
| `items_price_total` | DECIMAL(12,2) | Sum of item `price`; 0 when no items. |
| `freight_total` | DECIMAL(12,2) | Sum of `freight_value`; 0 when no items. |
| `payment_total` | DECIMAL(12,2) | Sum of `payment_value`; null when no payment (1 order). |
| `payment_type_primary` | STRING | Payment type of the order's payment row with the **lowest** `payment_sequential` (80 orders have payments but no sequence 1). Null only for the 1 order with no payments. |
| `payment_installments_max` | INT | Max installments across payments. |
| `is_delivered` | BOOLEAN | Per **Delivered order**. |
| `is_on_time` | BOOLEAN | Per **On-time delivery**; null when not delivered. |
| `delivery_days` | INT | Per **Delivery days**; null when not delivered. |
| `delivery_delay_days` | INT | Per **Delivery delay days**; null when not delivered. |
| `is_canceled_or_unavailable` | BOOLEAN | `order_status` in (`canceled`, `unavailable`). |
| `review_score` | INT | Per **Order review score**. |
| `is_reviewed` | BOOLEAN | At least one review exists. |
| `etl_load_timestamp` | TIMESTAMP | Load time (UTC). |

## fact_order_items

One row per item line. There is no quantity column: each unit is its own row.

| Column | Type | Definition / rule |
|---|---|---|
| `order_id`, `order_item_id` | STRING, INT | Primary key. |
| `product_id` | STRING | Foreign key to `dim_product`. |
| `seller_id` | STRING | Foreign key to `dim_seller`. |
| `price` | DECIMAL(12,2) | Direct. |
| `freight_value` | DECIMAL(12,2) | Direct. |
| `shipping_limit_date` | TIMESTAMP | Direct. Values past 2018-12-31 are kept but flagged by a DQ check. |
| `order_status` | STRING | From orders, for status filters such as **GMV**. |
| `is_delivered` | BOOLEAN | From orders, per **Delivered order**, so item-level **Revenue** (by product, category or seller) can be filtered without a join to `fact_orders`. Status alone is not enough: it includes 8 orders with no delivery date. |
| `order_purchase_date` | DATE | From orders; foreign key to `dim_date`. |
| `customer_unique_id` | STRING | From orders via customers. |
| `is_shipped_late_to_carrier` | BOOLEAN | `order_delivered_carrier_date` > `shipping_limit_date`; null when no carrier date. A seller performance measure. |
| `etl_load_timestamp` | TIMESTAMP | Load time (UTC). |

## fact_reviews

One row per review and order pair. Review text is Portuguese and feeds the RAG modules later.

| Column | Type | Definition / rule |
|---|---|---|
| `review_id`, `order_id` | STRING | Primary key (`review_id` alone repeats for 789 IDs). |
| `review_score` | INT | 1 to 5. |
| `review_sentiment` | STRING | `positive`, `neutral`, `negative` per the **Positive / negative review** definition. |
| `review_comment_title` | STRING | Trimmed; empty string → null. |
| `review_comment_message` | STRING | Trimmed; empty string → null. |
| `is_commented` | BOOLEAN | Message is not null. |
| `review_creation_date` | DATE | Date part. The source is midnight except for 85 rows at 01:00:00; taking the date part handles both. |
| `review_answer_timestamp` | TIMESTAMP | Direct. |
| `is_latest_for_order` | BOOLEAN | True for the order's latest review by `review_answer_timestamp` (tie-break: highest `review_id`). Exactly one true per reviewed order. |
| `etl_load_timestamp` | TIMESTAMP | Load time (UTC). |

# Open Questions

None.

# Decisions

| Date | Question | Decision | Impact |
|---|---|---|---|
| 2026-12-13 | Should revenue include `shipped` and `invoiced` orders? | No. **Revenue** counts delivered orders only; **GMV** covers all sales activity except `canceled` and `unavailable`. | Revenue 13,220,248.93; AOV 137.04 |
| 2026-12-13 | Is a 12-month window right for "active"? | Yes, for both **Active customer** and **Active seller**: 12 months up to the as-of date, so the two stay consistent. | Active customers 66,859; active sellers 2,558 |
| 2026-12-13 | For people who moved, which location does `dim_customer` use? | The **most recent order** (tie-break: highest `order_id`). | `dim_customer` location columns (250 people) |
| 2026-12-17 | Which currency are the amounts in? | Brazilian reais (BRL, R$), the currency of the Olist marketplace. Genie labelled revenue as $ because no source named the currency. | All amount columns; Genie answers |
| 2026-12-17 | What does "sales" mean? | **GMV**. Olist is a third-party marketplace: item `price` is the seller's listing price, so GMV is the marketplace's sales figure. Revenue is also seller prices (delivered orders only), not Olist's commission income, which this dataset does not hold. Found when Genie answered "total sales" with revenue and did not say the term was ambiguous. | Sales 13,494,400.74; Revenue definition note; Genie instructions |
