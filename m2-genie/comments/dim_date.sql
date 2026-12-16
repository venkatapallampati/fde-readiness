-- Comments for fde_lab.gold.dim_date
-- Source: docs/sttm/dim_date.md (v0.1), docs/gold_model.md (v0.2)
-- Re-runnable: every statement replaces the existing comment.

COMMENT ON TABLE fde_lab.gold.dim_date IS 'One row per calendar day from 2016-09-01 to 2018-12-31, including days with no orders. Primary key: calendar_date. Used to group facts by calendar period and to filter to the usable window for trends.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN calendar_date COMMENT 'A calendar day. Primary key. Join the order_purchase_date of a fact table to this column. Measure last N days or months from the as-of date 2018-10-17, never current_date(). For weekend or trend window filters use is_weekend or is_in_trend_window, not this column.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN year COMMENT 'Calendar year.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN quarter COMMENT 'Calendar quarter, 1 to 4. January to March is 1.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN month COMMENT 'Calendar month, 1 to 12.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN day_of_month COMMENT 'Day number within the month, 1 to 31.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN month_name COMMENT 'English month name, in full, for example January.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN day_name COMMENT 'English weekday name, in full, for example Monday.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN year_month COMMENT 'Year and month, for monthly trends. Format YYYY-MM.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN is_weekend COMMENT 'Whether the day is a Saturday or Sunday. True on Saturday or Sunday, otherwise false.';

ALTER TABLE fde_lab.gold.dim_date ALTER COLUMN is_in_trend_window COMMENT 'Whether the day is in the usable window for trends. True from 2017-01-01 to 2018-08-31 inclusive, otherwise false. For trends filter is_in_trend_window = true, because data outside this window is sparse. Do not apply it to as-of windows such as Active customer or Active seller.';
