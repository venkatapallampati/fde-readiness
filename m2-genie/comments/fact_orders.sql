-- Comments for fde_lab.gold.fact_orders
-- Source: docs/sttm/fact_orders.md (v0.2), docs/gold_model.md (v0.2)
-- Re-runnable: every statement replaces the existing comment.

COMMENT ON TABLE fde_lab.gold.fact_orders IS 'One row per order, in any status. Primary key: order_id. Answers questions about order volume and item value, delivery speed and reliability, payment methods and review scores.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_id COMMENT 'Unique identifier for an order. Primary key. Order: A row in fact_orders, any status, unless a status filter is stated.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN customer_id COMMENT 'Per-order customer key from the source. Do not use it to count customers; use customer_unique_id.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN customer_unique_id COMMENT 'The person who placed the order. Joins to dim_customer.customer_unique_id. Customer: A person, identified by customer_unique_id. Count distinct customer_unique_id. Never count customer_id, which is one per order. Repeat customer: A customer with more than one order. Active customer: A customer with at least one order not canceled or unavailable in the 12 months up to the as-of date: order_purchase_date from 2017-10-18 to 2018-10-17 inclusive (is_canceled_or_unavailable = false).';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_status COMMENT 'Last lifecycle status recorded for the order in the snapshot. For delivered or canceled orders use is_delivered or is_canceled_or_unavailable, not this column. A status other than delivered, canceled or unavailable does not mean the order is still in progress; most such orders are months old.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_purchase_timestamp COMMENT 'When the customer placed the order. For date filters and time windows use order_purchase_date. Measure last N days or months from the as-of date 2018-10-17, never current_date().';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_approved_at COMMENT 'When payment was approved. Null when the source has no approval timestamp.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_delivered_carrier_date COMMENT 'When the order was handed to the carrier. Null when the source has no carrier handoff timestamp.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_delivered_customer_date COMMENT 'When the customer received the order. Null when the source has no customer delivery timestamp. For delivered orders use is_delivered, and for on-time delivery use is_on_time, not this column.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_estimated_delivery_date COMMENT 'Delivery date promised to the customer. Stored as a timestamp at midnight. For on-time delivery use is_on_time, not a comparison with this column.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN order_purchase_date COMMENT 'Calendar date the order was placed. Joins to dim_date.calendar_date. Measure last N days or months from the as-of date 2018-10-17, never current_date(). Used to filter Active customer; see customer_unique_id.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN item_count COMMENT 'Number of item lines in the order. 0 when the order has no items. Used to filter Average order value; see items_price_total.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN seller_count COMMENT 'Number of distinct sellers in the order. 0 when the order has no items.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN items_price_total COMMENT 'Total item price of the order, excluding freight. Revenue: Sum of item price for delivered orders (per the Delivered order definition: status delivered and a delivery date). Sum where is_delivered = true. GMV (gross merchandise value): Sum of item price for all orders except canceled and unavailable. Sum where is_canceled_or_unavailable = false. Average order value (AOV): Revenue divided by delivered orders that have items (is_delivered = true and item_count > 0).';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN freight_total COMMENT 'Total freight charged on the order; reported separately from revenue. Freight: Sum of freight_value.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN payment_total COMMENT 'Amount the customer paid. Not revenue. Payment value: it includes freight and installment effects. Never use it for revenue. Null when the order has no payment rows.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN payment_type_primary COMMENT 'Main payment method of the order: the first payment by sequence. Null when the order has no payment rows.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN payment_installments_max COMMENT 'Highest installment count across the payments of the order. Null when the order has no payment rows.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN is_delivered COMMENT 'Delivered order, per the gold model. Delivered order: order_status = delivered and order_delivered_customer_date is not null. True when both hold, otherwise false. Used to filter Revenue and Average order value; see items_price_total. Used to filter On-time delivery; see is_on_time.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN is_on_time COMMENT 'Order delivered on or before the estimated date. On-time delivery: A delivered order where the date part of order_delivered_customer_date <= order_estimated_delivery_date (is_on_time = true). Compare dates, not timestamps. Late delivery: A delivered order that is not on time (is_on_time = false). On-time delivery rate: On-time deliveries divided by delivered orders (is_delivered = true). Non-delivered orders are excluded from both sides. Null when not delivered.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN delivery_days COMMENT 'Calendar days from purchase to customer delivery. Delivery days: Calendar-date difference: date of order_delivered_customer_date minus date of order_purchase_timestamp. Delivered orders only (is_delivered = true). Uses dates, not elapsed hours, to match On-time delivery and Delivery delay days. Null when not delivered.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN delivery_delay_days COMMENT 'Days late (positive) or early (negative) against the estimate. Delivery delay days: Date of order_delivered_customer_date minus order_estimated_delivery_date. Negative means early. Delivered orders only (is_delivered = true). Null when not delivered.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN is_canceled_or_unavailable COMMENT 'Order whose status is canceled or unavailable. True when order_status is canceled or unavailable, otherwise false. Used to filter GMV; see items_price_total. Used to filter Active customer; see customer_unique_id.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN review_score COMMENT 'Order review score, 1 to 5. The score of the latest review of the order, by review_answer_timestamp. Orders without a review have a null score. Positive / negative review: Positive: score 4 or 5. Negative: score 1 or 2. Score 3 is neutral.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN is_reviewed COMMENT 'Whether the order has been reviewed. True when at least one review row exists for the order, otherwise false.';

ALTER TABLE fde_lab.gold.fact_orders ALTER COLUMN etl_load_timestamp COMMENT 'Timestamp when the order fact row was loaded or refreshed. UTC.';
