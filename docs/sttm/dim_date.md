---
table: fde_lab.gold.dim_date
layer: gold
domain: date
grain: one row per calendar_date
primary_key: calendar_date
load_type: full
scd_type: 0
source_tables: []
owner: TBD
version: 0.1
status: reviewed
---

# Purpose

Provides one record for each calendar day from 2016-09-01 to 2018-12-31, so that facts can be grouped by calendar period and filtered to the usable trend window.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| calendar_date | DATE | - | - | Generate one row per day with `sequence(DATE'2016-09-01', DATE'2018-12-31', INTERVAL 1 DAY)`, exploded into rows; primary key. | N | A calendar day. |
| year | INT | - | - | `year(calendar_date)`. | N | Calendar year. |
| quarter | INT | - | - | `quarter(calendar_date)`; January to March is 1. | N | Calendar quarter, 1 to 4. |
| month | INT | - | - | `month(calendar_date)`. | N | Calendar month, 1 to 12. |
| day_of_month | INT | - | - | `dayofmonth(calendar_date)`. | N | Day number within the month, 1 to 31. |
| month_name | STRING | - | - | `date_format(calendar_date, 'MMMM')`; full English name. | N | English month name. |
| day_name | STRING | - | - | `date_format(calendar_date, 'EEEE')`; full English name. | N | English weekday name. |
| year_month | STRING | - | - | `date_format(calendar_date, 'yyyy-MM')`. | N | Year and month, for monthly trends. |
| is_weekend | BOOLEAN | - | - | `dayofweek(calendar_date) IN (1, 7)`, where 1 is Sunday and 7 is Saturday. | N | Whether the day is a Saturday or Sunday. |
| is_in_trend_window | BOOLEAN | - | - | `calendar_date BETWEEN DATE'2017-01-01' AND DATE'2018-08-31'`, inclusive. | N | Whether the day is in the usable window for trends. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| - (generated) | dates | Base | calendar_date | One row per calendar day | Generate 2016-09-01 to 2018-12-31 inclusive; no source table or join. |

# Business Rules and Edge Cases

- The table is generated, so it has no source columns. Days with no orders are still included.
- The date range is fixed. It does not depend on the run date or on `current_date()`.
- The usable window for trends is 2017-01-01 to 2018-08-31, because 2016 and the period after August 2018 are sparse. Days outside the window are kept and flagged false.
- The table has only the columns listed in the gold model, so it has no `etl_load_timestamp`.
- Apply a full-overwrite load. The attributes of a calendar day never change (Type 0).

# Data Quality Checks

- Row count must equal 852: 122 days in 2016, 365 in 2017 and 365 in 2018.
- `calendar_date` must be unique and non-null, with a minimum of 2016-09-01 and a maximum of 2018-12-31.
- Every column must be non-null.
- `is_weekend` must be true for exactly 244 rows.
- `is_in_trend_window` must be true for exactly 608 rows.
- `year_month` must have 28 distinct values.
- Every purchase date in `olist_orders_dataset.order_purchase_timestamp` must resolve to `calendar_date`.
- Any check failure fails the load.

# Open Questions

- None
