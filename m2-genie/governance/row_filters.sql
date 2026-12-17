-- Assignment 2.3: region-based row-level security for the Genie Agent.
-- Run as the workspace owner. Replace <second user login> only in Databricks:
-- never commit a login or email address.
--
-- How it works: region_access lists which user may see which customer region
-- ('*' = all). The row filters look up the current user in that table.
-- customer_region is an unfiltered copy of the region lookup, so the filter on
-- dim_customer never has to read dim_customer itself.

-- 1. Mapping table and region lookup
CREATE SCHEMA IF NOT EXISTS fde_lab.security;

CREATE TABLE fde_lab.security.region_access (principal STRING, customer_region STRING);
INSERT INTO fde_lab.security.region_access VALUES
  (current_user(), '*'),
  ('<second user login>', 'Sul');

CREATE TABLE fde_lab.security.customer_region AS
SELECT customer_unique_id, customer_region FROM fde_lab.gold.dim_customer;

-- 2. Filter functions
CREATE OR REPLACE FUNCTION fde_lab.security.rf_region(region STRING)
RETURNS BOOLEAN
RETURN EXISTS (SELECT 1 FROM fde_lab.security.region_access a
               WHERE a.principal = current_user() AND a.customer_region IN ('*', region));

CREATE OR REPLACE FUNCTION fde_lab.security.rf_customer(cuid STRING)
RETURNS BOOLEAN
RETURN EXISTS (SELECT 1 FROM fde_lab.security.region_access a
               JOIN fde_lab.security.customer_region c ON c.customer_unique_id = cuid
               WHERE a.principal = current_user() AND a.customer_region IN ('*', c.customer_region));

-- 3. Apply the filters
ALTER TABLE fde_lab.gold.dim_customer     SET ROW FILTER fde_lab.security.rf_region   ON (customer_region);
ALTER TABLE fde_lab.gold.fact_orders      SET ROW FILTER fde_lab.security.rf_customer ON (customer_unique_id);
ALTER TABLE fde_lab.gold.fact_order_items SET ROW FILTER fde_lab.security.rf_customer ON (customer_unique_id);

-- 4. Grants for the second user: the 6 tables in the Genie Agent only.
--    No grants on fde_lab.security or fact_reviews.
GRANT USE CATALOG ON CATALOG fde_lab TO `<second user login>`;
GRANT USE SCHEMA  ON SCHEMA  fde_lab.gold TO `<second user login>`;
GRANT SELECT ON TABLE fde_lab.gold.fact_orders      TO `<second user login>`;
GRANT SELECT ON TABLE fde_lab.gold.fact_order_items TO `<second user login>`;
GRANT SELECT ON TABLE fde_lab.gold.dim_customer     TO `<second user login>`;
GRANT SELECT ON TABLE fde_lab.gold.dim_seller       TO `<second user login>`;
GRANT SELECT ON TABLE fde_lab.gold.dim_product      TO `<second user login>`;
GRANT SELECT ON TABLE fde_lab.gold.dim_date         TO `<second user login>`;

-- 5. Checks (as the owner)
SELECT table_name, filter_name, target_columns
FROM fde_lab.information_schema.row_filters WHERE table_schema = 'gold';
-- Expect 3 rows: dim_customer, fact_orders, fact_order_items.

SELECT customer_region, COUNT(*) AS principals
FROM fde_lab.security.region_access GROUP BY customer_region;
-- Expect '*' = 1 and 'Sul' = 1.

-- 6. Rollback, if needed
-- ALTER TABLE fde_lab.gold.dim_customer     DROP ROW FILTER;
-- ALTER TABLE fde_lab.gold.fact_orders      DROP ROW FILTER;
-- ALTER TABLE fde_lab.gold.fact_order_items DROP ROW FILTER;
