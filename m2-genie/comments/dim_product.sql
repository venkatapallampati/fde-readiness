-- Comments for fde_lab.gold.dim_product
-- Source: docs/sttm/dim_product.md (v0.2), docs/gold_model.md (v0.2)
-- Re-runnable: every statement replaces the existing comment.

COMMENT ON TABLE fde_lab.gold.dim_product IS 'One row per product (product_id), with its Portuguese and English category names and physical attributes. Primary key: product_id. Answers questions about which category a product belongs to and what its physical attributes are. It holds no sales activity.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_id COMMENT 'Unique identifier for a product. Primary key. This table has no sales activity; for items sold join to fact_order_items.product_id.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_category_name COMMENT 'Portuguese product category name. The value is unknown when the product has no category. For Product category filters and grouping use product_category_name_english, not this column.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_category_name_english COMMENT 'English product category name; the Portuguese name when there is no translation; unknown when the product has no category. This is the Product category: use this column for category filters and grouping.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_name_length COMMENT 'Length of the product name, as supplied by the source. Null when the source has no value.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_description_length COMMENT 'Length of the product description, as supplied by the source. Null when the source has no value.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_photos_qty COMMENT 'Number of product photos. Null when the source has no value.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_weight_g COMMENT 'Product weight in grams. Null when the source has no value or a weight of 0, which is invalid.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_length_cm COMMENT 'Product length in centimetres. Null when the source has no value.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_height_cm COMMENT 'Product height in centimetres. Null when the source has no value.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_width_cm COMMENT 'Product width in centimetres. Null when the source has no value.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN product_volume_cm3 COMMENT 'Product volume in cubic centimetres: length times height times width. Null when any of the three is null.';

ALTER TABLE fde_lab.gold.dim_product ALTER COLUMN etl_load_timestamp COMMENT 'Timestamp when the product dimension row was loaded or refreshed. UTC.';
