-- Comments for fde_lab.gold.fact_order_items
-- Source: docs/sttm/fact_order_items.md (v0.2), docs/gold_model.md (v0.2)
-- Re-runnable: every statement replaces the existing comment.

COMMENT ON TABLE fde_lab.gold.fact_order_items IS 'One row per item line in an order, in any order status. Primary key: order_id, order_item_id. Orders with no items have no row. Answers questions about item revenue by product, category or seller, and whether an order reached the carrier after the shipping limit of the item.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN order_id COMMENT 'Order that the item line belongs to. Part of the primary key. Count distinct order_id to count orders with items. Orders with no items have no row here, so count all orders in fact_orders.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN order_item_id COMMENT 'Line number of the item within the order. Part of the primary key. Not a quantity: there is no quantity column, and each unit is its own row, so count rows to count units.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN product_id COMMENT 'Product on the item line. Joins to dim_product.product_id.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN seller_id COMMENT 'Seller of the item. Joins to dim_seller.seller_id. Active seller: A seller with at least one item on an order not canceled or unavailable in the same 12-month window as Active customer: order_purchase_date from 2017-10-18 to 2018-10-17 inclusive. Count distinct seller_id where order_status is not canceled or unavailable. Computed from fact_order_items; never stored in dim_seller.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN price COMMENT 'Price of the item, excluding freight. Revenue: Sum of item price for delivered orders (per the Delivered order definition: status delivered and a delivery date). Sum where is_delivered = true. GMV (gross merchandise value): Sum of item price for all orders except canceled and unavailable. Sum where order_status is not canceled or unavailable.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN freight_value COMMENT 'Freight charged for the item. Freight: Sum of freight_value. Always reported separately from revenue.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN shipping_limit_date COMMENT 'Shipping limit recorded for the item. A full timestamp. For sales date filters and time windows use order_purchase_date. For late handoff to the carrier use is_shipped_late_to_carrier.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN order_status COMMENT 'Last lifecycle status recorded for the order in the snapshot. For delivered orders use is_delivered, not this column. Used to filter GMV; see price. Used to filter Active seller; see seller_id. A status other than delivered, canceled or unavailable does not mean the order is still in progress.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN is_delivered COMMENT 'The item belongs to a delivered order, per the gold model. Delivered order: order_status = delivered and order_delivered_customer_date is not null. True when both hold, otherwise false. Filter on this flag, not on order_status alone, which includes delivered orders with no delivery date. Used to filter Revenue; see price.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN order_purchase_date COMMENT 'Calendar date the order was placed. Joins to dim_date.calendar_date. Measure last N days or months from the as-of date 2018-10-17, never current_date(). Used to filter Active seller; see seller_id.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN customer_unique_id COMMENT 'The person who placed the order. Joins to dim_customer.customer_unique_id. Count distinct customer_unique_id for buyers of a product or seller. For Customer, Repeat customer and Active customer use fact_orders, because orders with no items have no row here.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN is_shipped_late_to_carrier COMMENT 'Seller performance measure: the order reached the carrier after the shipping limit of the item. Compares full timestamps. One carrier date per order applies to all its items, even across sellers. Not Late delivery, which is about delivery to the customer; see fact_orders.is_on_time. Null when there is no carrier date.';

ALTER TABLE fde_lab.gold.fact_order_items ALTER COLUMN etl_load_timestamp COMMENT 'Timestamp when the order item fact row was loaded or refreshed. UTC.';
