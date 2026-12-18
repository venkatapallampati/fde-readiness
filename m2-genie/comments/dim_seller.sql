-- Comments for fde_lab.gold.dim_seller
-- Source: docs/sttm/dim_seller.md (v0.3), docs/gold_model.md (v0.2)
-- Re-runnable: every statement replaces the existing comment.

COMMENT ON TABLE fde_lab.gold.dim_seller IS 'One row per seller (seller_id), with the registered location and region of that seller. Primary key: seller_id. Answers the question of who our sellers are and where they are registered. It holds no sales activity.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_id COMMENT 'Unique identifier for a seller. Primary key. This table has no sales activity; for items sold join to fact_order_items.seller_id.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_zip_code_prefix COMMENT 'First five digits of the seller registered postal address. Text, so leading zeroes are kept.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_city_raw COMMENT 'Uncleaned seller city as registered in the source, kept for audit. For city filters and grouping use seller_city, not this column.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_city COMMENT 'Cleaned seller city for the registered address: lowercase with no accents. Write city filter values the same way. Null when the source city is invalid and the zip prefix has no fallback city.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_state COMMENT 'Brazilian state for the seller registered address, as an uppercase two-letter code. A seller location is not a market; for market questions use dim_customer.customer_state.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_region COMMENT 'Brazilian macro-region derived from the seller state. Region: IBGE macro-region derived from state: Norte, Nordeste, Centro-Oeste, Sudeste, Sul. A seller location is not a market; for market questions use dim_customer.customer_region.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_latitude COMMENT 'Median latitude for the seller zip-prefix area. Approximate area location, not the seller address. Null when the zip prefix has no geolocation point inside Brazil.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN seller_longitude COMMENT 'Median longitude for the seller zip-prefix area. Approximate area location, not the seller address. Null when the zip prefix has no geolocation point inside Brazil.';

ALTER TABLE fde_lab.gold.dim_seller ALTER COLUMN etl_load_timestamp COMMENT 'Timestamp when the seller dimension row was loaded or refreshed. UTC.';
