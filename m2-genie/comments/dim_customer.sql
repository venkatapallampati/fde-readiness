-- Comments for fde_lab.gold.dim_customer
-- Source: docs/sttm/dim_customer.md (v0.2), docs/gold_model.md (v0.2)
-- Re-runnable: every statement replaces the existing comment.

COMMENT ON TABLE fde_lab.gold.dim_customer IS 'One row per person (customer_unique_id), with the location from the most recent order of that person. Primary key: customer_unique_id. Answers the question of who our customers are and where they are, and is the market dimension (customer state and region) for the order facts.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN customer_unique_id COMMENT 'Unique identifier for a customer (a person). Primary key. Customer: A person, identified by customer_unique_id. Count distinct customer_unique_id. Never count customer_id, which is one per order. This table has no order activity; for orders join to fact_orders.customer_unique_id.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN customer_zip_code_prefix COMMENT 'First five digits of the customer postal address on their most recent order. Text, so leading zeroes are kept.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN customer_city COMMENT 'Customer city on the most recent order, normalized: lowercase with no accents. Write city filter values the same way.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN customer_state COMMENT 'Brazilian state on the most recent order of the customer, as an uppercase two-letter code. Market: The customer state (customer_state), rolled up to region when asked. A seller location is not a market.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN customer_region COMMENT 'Brazilian macro-region derived from the customer state. Region: IBGE macro-region derived from state: Norte, Nordeste, Centro-Oeste, Sudeste, Sul. Used to roll up Market; see customer_state.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN customer_latitude COMMENT 'Median latitude for the customer zip-prefix area. Approximate area location, not the customer address. Null when the zip prefix has no geolocation point inside Brazil.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN customer_longitude COMMENT 'Median longitude for the customer zip-prefix area. Approximate area location, not the customer address. Null when the zip prefix has no geolocation point inside Brazil.';

ALTER TABLE fde_lab.gold.dim_customer ALTER COLUMN etl_load_timestamp COMMENT 'Timestamp when the customer dimension row was loaded or refreshed. UTC.';
