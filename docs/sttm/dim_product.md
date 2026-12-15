---
table: fde_lab.gold.dim_product
layer: gold
domain: product
grain: one row per product_id
primary_key: product_id
load_type: full
scd_type: 1
source_tables:
  - olist_products_dataset
  - product_category_name_translation
owner: TBD
version: 0.2
status: reviewed
---

# Purpose

Provides one analysis-ready record for each product, including its Portuguese and English category names and its physical attributes.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| product_id | STRING | olist_products_dataset.product_id | STRING(32) | Trim whitespace; primary key; do not generate a surrogate key because the source is a static snapshot with one unique row per product. | N | Unique identifier for a product. |
| product_category_name | STRING | olist_products_dataset.product_category_name | STRING | Trim whitespace; set to `unknown` when null. | N | Portuguese product category name. |
| product_category_name_english | STRING | product_category_name_translation.product_category_name_english; olist_products_dataset.product_category_name | STRING; STRING | See Business Rules: English category resolution. | N | English product category name; the Portuguese name when there is no translation; `unknown` when the product has no category. |
| product_name_length | INT | olist_products_dataset.product_name_lenght | INT | Cast to INT; empty becomes null. Rename to correct the source spelling. | Y | Length of the product name, as supplied by the source. |
| product_description_length | INT | olist_products_dataset.product_description_lenght | INT | Cast to INT; empty becomes null. Rename to correct the source spelling. | Y | Length of the product description, as supplied by the source. |
| product_photos_qty | INT | olist_products_dataset.product_photos_qty | INT | Cast to INT; empty becomes null. | Y | Number of product photos. |
| product_weight_g | INT | olist_products_dataset.product_weight_g | INT | Cast to INT; set to null when empty or 0 (0 is invalid). | Y | Product weight in grams. |
| product_length_cm | INT | olist_products_dataset.product_length_cm | INT | Cast to INT; empty becomes null. | Y | Product length in centimetres. |
| product_height_cm | INT | olist_products_dataset.product_height_cm | INT | Cast to INT; empty becomes null. | Y | Product height in centimetres. |
| product_width_cm | INT | olist_products_dataset.product_width_cm | INT | Cast to INT; empty becomes null. | Y | Product width in centimetres. |
| product_volume_cm3 | INT | olist_products_dataset.product_length_cm; olist_products_dataset.product_height_cm; olist_products_dataset.product_width_cm | INT; INT; INT | `product_length_cm * product_height_cm * product_width_cm`; null if any of the three is null. | Y | Product volume in cubic centimetres. |
| etl_load_timestamp | TIMESTAMP | - | - | Set to the transformation run timestamp in UTC. | N | Timestamp when the product dimension row was loaded or refreshed. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| olist_products_dataset | products | Base | product_id | One row per product | Keep all 32,951 product rows. |
| product_category_name_translation | translation | Left | products.product_category_name = translation.product_category_name | Many-to-one (71 rows, one per category) | Read from `fde_lab.bronze.product_category_name_translation`. Join on the trimmed source category, before the `unknown` default is applied.|

# Business Rules and Edge Cases

- Source parsing: empty CSV fields are null.
- English category resolution, in order: if the source category is null, use `unknown`; otherwise use the translation; if there is no translation, use the Portuguese name.
- 610 products have no category. They also have no name length, description length or photo quantity.
- 13 products in 2 categories have no translation: `portateis_cozinha_e_preparadores_de_alimentos` (10) and `pc_gamer` (3). They keep the Portuguese name.
- 4 products have a weight of 0 g and 2 have no weight, so 6 products have a null `product_weight_g`.
- 2 products have no length, height or width, so their `product_volume_cm3` is null.
- The source headers `product_name_lenght` and `product_description_lenght` are misspelled; the target columns use `length`.
- Apply a full-overwrite, Type 1 load because the source is a static product snapshot and contains no product history.

# Data Quality Checks

- Gold row count must equal the source product row count of 32,951.
- `product_id` must be unique and non-null.
- `product_category_name` and `product_category_name_english` must be non-null.
- `product_category_name` and `product_category_name_english` must each have 74 distinct values, including `unknown`.
- Exactly 610 rows must have `unknown` in both category columns.
- Exactly 2,668 rows must have `product_category_name_english` equal to `product_category_name`, made up of the 610 `unknown` rows, the 13 untranslated rows and 2,045 rows in the 7 categories whose translation is identical (`audio`, `consoles_games`, `cool_stuff`, `dvds_blu_ray`, `la_cuisine`, `market_place`, `pet_shop`).
- `product_name_length`, `product_description_length` and `product_photos_qty` must each be null for exactly 610 rows.
- `product_weight_g` must be null for exactly 6 rows and greater than 0 otherwise.
- `product_length_cm`, `product_height_cm`, `product_width_cm` and `product_volume_cm3` must each be null for exactly 2 rows and greater than 0 otherwise.
- Every `olist_order_items_dataset.product_id` must resolve to `dim_product.product_id`; no orphan products are expected.
- Any check failure fails the load.

# Open Questions

- None
