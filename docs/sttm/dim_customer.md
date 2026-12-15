---
table: fde_lab.gold.dim_customer
layer: gold
domain: customer
grain: one row per customer_unique_id
primary_key: customer_unique_id
load_type: full
scd_type: 1
source_tables:
  - olist_customers_dataset
  - olist_orders_dataset
  - olist_geolocation_dataset
owner: TBD
version: 0.2
status: reviewed
---

# Purpose

Provides one current, analysis-ready record per customer (a person, identified by `customer_unique_id`), including the customer's most recent registered location, region and coordinates. It supports the question "who are our customers and where are they?" and is the market dimension (customer state and region) for the order facts.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| customer_unique_id | STRING | olist_customers_dataset.customer_unique_id | STRING(32) | Trim whitespace; primary key. One output row per distinct value (96,096), collapsing the several `customer_id` values a person can have. No surrogate key. | N | Unique identifier for a customer (a person). Never count `customer_id`, which is one per order. |
| customer_zip_code_prefix | STRING | olist_customers_dataset.customer_zip_code_prefix | STRING(5) | Take the value from the customer's most recent order (see Business Rules: most recent order). Keep as a string and trim whitespace; validate against `^\d{5}$` to preserve leading zeroes. | N | First five digits of the customer's postal address on their most recent order. |
| customer_city | STRING | olist_customers_dataset.customer_city | STRING | Take the value from the customer's most recent order. Trim, lowercase, strip accents (Unicode NFKD-normalize, then remove combining marks), then trim again. | N | Customer city on the most recent order, normalized. |
| customer_state | STRING | olist_customers_dataset.customer_state | STRING(2) | Take the value from the customer's most recent order. Trim whitespace and uppercase. Validate against the 27 Brazilian state codes. | N | Brazilian state on the customer's most recent order. This is the customer's market. |
| customer_region | STRING | olist_customers_dataset.customer_state | STRING(2) | Map the final `customer_state` to an IBGE macro-region: Norte, Nordeste, Centro-Oeste, Sudeste, or Sul (mapping in Business Rules). | N | Brazilian macro-region derived from the customer state. |
| customer_latitude | DOUBLE | olist_geolocation_dataset.geolocation_lat | DECIMAL | Exclude points outside the Brazil rough bounding box (latitude -34 to 5.5, longitude -74 to -34), aggregate by `geolocation_zip_code_prefix`, take the median latitude, and left join on `customer_zip_code_prefix`. Null when no qualifying match remains. | Y | Median latitude for the customer zip-prefix area. |
| customer_longitude | DOUBLE | olist_geolocation_dataset.geolocation_lng | DECIMAL | Same filter, aggregation and join as `customer_latitude`, using the median longitude. | Y | Median longitude for the customer zip-prefix area. |
| etl_load_timestamp | TIMESTAMP | - | - | Set to the transformation run timestamp in UTC. | N | Timestamp when the customer dimension row was loaded or refreshed. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| olist_customers_dataset | customers | Base | customer_id (STRING(32)) | One row per order-level customer record (99,441); many per `customer_unique_id` | None. |
| olist_orders_dataset | orders | Inner | customers.customer_id = orders.customer_id (STRING(32)) | One-to-one (`customer_id` is unique in both tables; 0 orphans) | Select only `customer_id`, `order_id` (STRING(32)) and `order_purchase_timestamp` (TIMESTAMP, format `yyyy-MM-dd HH:mm:ss`). Rank each person's orders and keep rank 1 (see Business Rules). The result, one row per `customer_unique_id` with that order's zip, city and state, is aliased `latest`. |
| olist_geolocation_dataset | geo | Left | latest.customer_zip_code_prefix = geo.geolocation_zip_code_prefix (STRING(5)) | Many-to-one after rollup | Filter out-of-Brazil points, aggregate to one row per zip prefix using median latitude and longitude. Join after the most recent order is chosen. |

# Business Rules and Edge Cases

- A customer is a person identified by `customer_unique_id`. `customer_id` is one per order and is not carried into this table.
- Most recent order: for each `customer_unique_id`, order the person's orders by `order_purchase_timestamp` descending and keep the first. All order statuses count (the gold model defines "most recent order" without a status filter). Tie-break by highest `order_id` so the result is deterministic (269 ties; none change the location). Any status counts. Excluding canceled or unavailable orders would change 1 customer, and only with a fallback to all orders for the 1,106 people who have no other orders; that alternative is not used.
- 250 people have more than one zip code and 39 have more than one state; all location attributes come from the same single row (the most recent order), so zip, city and state are always consistent with each other.
- Geolocation is aggregated to one row per zip prefix before joining; joining the raw table would multiply customer rows.
- Region mapping by state code: Norte = AC, AP, AM, PA, RO, RR, TO; Nordeste = AL, BA, CE, MA, PB, PE, PI, RN, SE; Centro-Oeste = DF, GO, MT, MS; Sudeste = ES, MG, RJ, SP; Sul = PR, RS, SC.
- Customer city is not cleaned beyond normalization. The source city is lowercase with no state-code or email artifacts noted in the data profile (those apply to sellers).
- Customer city is not checked for digits: `quilometro 14 do mutum` is a valid place name. Do not copy the `dim_seller` city-validity rule (digit, `@` and state-code tests) to this table.
- Do not include activity metrics (order count, first or last order date, active flag, repeat flag) in this dimension; they belong to the fact tables.
- Apply a full-overwrite, Type 1 load because the source is a static snapshot. Location history is not kept.

# Data Quality Checks

- Gold row count must equal 96,096 (distinct `customer_unique_id` in the source).
- `customer_unique_id` must be unique and non-null.
- The inner join to orders must keep all 99,441 customer records (0 orphans expected).
- `customer_zip_code_prefix` must match `^\d{5}$`.
- `customer_state` must be in the valid Brazilian state-code set; `customer_region` must be one of Norte, Nordeste, Centro-Oeste, Sudeste or Sul.
- `customer_city` must be non-null and contain no uppercase characters or accents.
- Every string column must equal its own trimmed value.
- Coordinates must be within the Brazil rough bounding box or null.
- `customer_latitude` and `customer_longitude` must be both null or both non-null.
- Exactly 269 customers have null coordinates (warning, not failure).
- Every `fact_orders.customer_unique_id` must resolve to `dim_customer.customer_unique_id` (run after fact_orders loads).
- Any check failure fails the load, except the null-coordinate count, which logs a warning.

# Open Questions

- None.
