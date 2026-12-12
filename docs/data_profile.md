# Olist data profile

Source: the 9 CSV files in `data/olist/`. Nulls are empty fields. "Distinct" excludes nulls. All files were read as text, so ID and zip values are unchanged.

## Summary

| File | Rows | Cols | Grain (one row per) | Key |
|---|---:|---:|---|---|
| `olist_orders_dataset.csv` | 99,441 | 8 | order | `order_id` (`customer_id` is also unique) |
| `olist_order_items_dataset.csv` | 112,650 | 7 | item line in an order | `order_id`, `order_item_id` |
| `olist_order_payments_dataset.csv` | 103,886 | 5 | payment entry in an order | `order_id`, `payment_sequential` |
| `olist_order_reviews_dataset.csv` | 99,224 | 7 | review and order pair | `review_id`, `order_id` |
| `olist_customers_dataset.csv` | 99,441 | 5 | customer record per order | `customer_id` |
| `olist_products_dataset.csv` | 32,951 | 9 | product | `product_id` |
| `olist_sellers_dataset.csv` | 3,095 | 4 | seller | `seller_id` |
| `olist_geolocation_dataset.csv` | 1,000,163 | 5 | coordinate sample for a zip prefix | none |
| `product_category_name_translation.csv` | 71 | 2 | category | `product_category_name` |

Only `geolocation` has fully duplicated rows (261,831).

## How the tables join

```mermaid
erDiagram
    customers ||--|| orders : customer_id
    orders ||--o{ order_items : order_id
    orders ||--o{ order_payments : order_id
    orders ||--o{ order_reviews : order_id
    products ||--o{ order_items : product_id
    sellers ||--o{ order_items : seller_id
    category_translation |o--o{ products : product_category_name
    geolocation }o--o{ customers : zip_code_prefix
    geolocation }o--o{ sellers : zip_code_prefix
```

| Child column | Parent column | Orphan child rows | Parents with no child | Max / avg children |
|---|---|---:|---:|---|
| `orders.customer_id` | `customers.customer_id` | 0 | 0 | 1 / 1.00 |
| `order_items.order_id` | `orders.order_id` | 0 | 775 | 21 / 1.14 |
| `order_payments.order_id` | `orders.order_id` | 0 | 1 | 29 / 1.05 |
| `order_reviews.order_id` | `orders.order_id` | 0 | 768 | 3 / 1.01 |
| `order_items.product_id` | `products.product_id` | 0 | 0 | 527 / 3.4 |
| `order_items.seller_id` | `sellers.seller_id` | 0 | 0 | 2,033 / 36.4 |
| `products.product_category_name` | `translation.product_category_name` | 13 (plus 610 null) | 0 | 3,029 / 443 |
| `customers.customer_zip_code_prefix` | `geolocation.geolocation_zip_code_prefix` | 278 (157 prefixes) | many-to-many | |
| `sellers.seller_zip_code_prefix` | `geolocation.geolocation_zip_code_prefix` | 7 | many-to-many | |

**Join rules**

- Items, payments and reviews are each one-to-many from orders. Aggregate each to `order_id` before combining them, or amounts will be multiplied.
- Count people with `customer_unique_id` (96,096), not `customer_id` (99,441). 2,997 people have more than one order.
- Aggregate `geolocation` to one row per zip prefix before joining.
- Use left joins for category translation, geolocation, and from orders to items, payments or reviews.

## orders

| Column | Type | Null % (count) | Distinct | Range / values |
|---|---|---|---:|---|
| `order_id` | string(32) | 0 | 99,441 | |
| `customer_id` | string(32) | 0 | 99,441 | |
| `order_status` | string | 0 | 8 | delivered 96,478; shipped 1,107; canceled 625; unavailable 609; invoiced 314; processing 301; created 5; approved 2 |
| `order_purchase_timestamp` | timestamp | 0 | 98,875 | 2016-09-04 to 2018-10-17 |
| `order_approved_at` | timestamp | 0.16 (160) | 90,733 | 2016-09-15 to 2018-09-03 |
| `order_delivered_carrier_date` | timestamp | 1.79 (1,783) | 81,018 | 2016-10-08 to 2018-09-11 |
| `order_delivered_customer_date` | timestamp | 2.98 (2,965) | 95,664 | 2016-10-11 to 2018-10-17 |
| `order_estimated_delivery_date` | timestamp (midnight) | 0 | 459 | 2016-09-30 to 2018-11-12 |

- Missing delivery dates mostly follow the status. Exceptions among `delivered` orders: 14 with no approval date, 2 with no carrier date, 8 with no customer delivery date.
- Out-of-order timestamps: carrier before approval 1,359; carrier before purchase 166; customer delivery before carrier 23.
- 6,535 of 96,476 orders with a delivery date arrived after the estimated date.
- 775 orders have no items: unavailable 603, canceled 164, created 5, invoiced 2, shipped 1.
- Monthly volume is sparse in 2016 (no orders in November) and after August 2018. January 2017 to August 2018 is the usable window for trends.

## order_items

| Column | Type | Null % | Distinct | Range |
|---|---|---|---:|---|
| `order_id` | string(32) | 0 | 98,666 | |
| `order_item_id` | int (line number) | 0 | 21 | 1 to 21 |
| `product_id` | string(32) | 0 | 32,951 | |
| `seller_id` | string(32) | 0 | 3,095 | |
| `shipping_limit_date` | timestamp | 0 | 93,318 | 2016-09-19 to 2020-04-09 |
| `price` | decimal | 0 | 5,968 | 0.85 to 6,735.00 |
| `freight_value` | decimal | 0 | 6,999 | 0.00 to 409.68 |

- There is no quantity column. Each unit is its own row.
- `shipping_limit_date` runs to 2020, well past the last order, so check those outliers.

## order_payments

| Column | Type | Null % | Distinct | Range / values |
|---|---|---|---:|---|
| `order_id` | string(32) | 0 | 99,440 | |
| `payment_sequential` | int | 0 | 29 | 1 to 29 |
| `payment_type` | string | 0 | 5 | credit_card 76,795; boleto 19,784; voucher 5,775; debit_card 1,529; not_defined 3 |
| `payment_installments` | int | 0 | 24 | 0 to 24 |
| `payment_value` | decimal | 0 | 29,077 | 0.00 to 13,664.08 |

- 9 zero-value payments and 2 rows with 0 installments.
- Payments differ from `price + freight_value` by more than 0.01 for 303 of 98,665 comparable orders (249 by more than 1.00; largest 182.81).

## order_reviews

| Column | Type | Null % (count) | Distinct | Range / values |
|---|---|---|---:|---|
| `review_id` | string(32) | 0 | 98,410 | |
| `order_id` | string(32) | 0 | 98,673 | |
| `review_score` | int | 0 | 5 | 5: 57,328; 4: 19,142; 3: 8,179; 2: 3,151; 1: 11,424 |
| `review_comment_title` | string | 88.34 (87,656) | 4,527 | up to 26 chars |
| `review_comment_message` | string | 58.70 (58,247) | 36,159 | up to 208 chars, Portuguese |
| `review_creation_date` | timestamp (midnight) | 0 | 636 | 2016-10-02 to 2018-08-31 |
| `review_answer_timestamp` | timestamp | 0 | 98,248 | 2016-10-07 to 2018-10-29 |

- `review_id` is not unique: 789 IDs repeat (1,603 rows).
- 547 orders have more than one review. Choose a rule, such as latest answer timestamp.
- Comment text has leading or trailing whitespace (1,998 titles, 9,451 messages).

## customers

| Column | Type | Null % | Distinct | Notes |
|---|---|---|---:|---|
| `customer_id` | string(32) | 0 | 99,441 | one per order |
| `customer_unique_id` | string(32) | 0 | 96,096 | the person |
| `customer_zip_code_prefix` | string(5) | 0 | 14,994 | 23,995 rows start with 0 |
| `customer_city` | string | 0 | 4,119 | lowercase |
| `customer_state` | string(2) | 0 | 27 | SP 41,746; RJ 12,852; MG 11,635 |

## products

| Column | Type | Null % (count) | Distinct | Range |
|---|---|---|---:|---|
| `product_id` | string(32) | 0 | 32,951 | |
| `product_category_name` | string | 1.85 (610) | 73 | Portuguese |
| `product_name_lenght` | int | 1.85 (610) | 66 | 5 to 76 |
| `product_description_lenght` | int | 1.85 (610) | 2,960 | 4 to 3,992 |
| `product_photos_qty` | int | 1.85 (610) | 19 | 1 to 20 |
| `product_weight_g` | int | 0.01 (2) | 2,204 | 0 to 40,425 |
| `product_length_cm` | int | 0.01 (2) | 99 | 7 to 105 |
| `product_height_cm` | int | 0.01 (2) | 102 | 2 to 105 |
| `product_width_cm` | int | 0.01 (2) | 95 | 6 to 118 |

- `lenght` is misspelled in the source headers. Map it to `length` in the target.
- A weight of 0 g occurs and is probably invalid.
- Categories with no translation: `portateis_cozinha_e_preparadores_de_alimentos` (10 products), `pc_gamer` (3).

## sellers

| Column | Type | Null % | Distinct | Notes |
|---|---|---|---:|---|
| `seller_id` | string(32) | 0 | 3,095 | |
| `seller_zip_code_prefix` | string(5) | 0 | 2,246 | 1,027 rows start with 0 |
| `seller_city` | string | 0 | 611 | free text, needs cleaning |
| `seller_state` | string(2) | 0 | 23 | SP 1,849; PR 349; MG 244 |

- `seller_city` includes values such as `sp / sp`, `pinhais/pr`, a zip code and an email address.

## geolocation

| Column | Type | Null % | Distinct | Range |
|---|---|---|---:|---|
| `geolocation_zip_code_prefix` | string(5) | 0 | 19,015 | 245,733 rows start with 0 |
| `geolocation_lat` | decimal | 0 | 717,372 | -36.61 to 45.07 |
| `geolocation_lng` | decimal | 0 | 717,615 | -101.47 to 121.11 |
| `geolocation_city` | string | 0 | 8,011 | inconsistent spelling |
| `geolocation_state` | string(2) | 0 | 27 | |

- 42 points fall outside a rough Brazil bounding box (lat -34 to 5.5, lng -74 to -34).
- 8,556 prefixes have more than one city spelling and 8 have more than one state.
- Suggested rollup per prefix: median latitude and longitude, most frequent city and state.

## product_category_name_translation

| Column | Type | Null % | Distinct |
|---|---|---|---:|
| `product_category_name` | string | 0 | 71 |
| `product_category_name_english` | string | 0 | 71 |

- The file starts with a byte-order mark. Read it as `utf-8-sig`, or the first column name will be corrupted.
