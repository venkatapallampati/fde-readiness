# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # dim_date
# MAGIC
# MAGIC Builds `fde_lab.gold.dim_date` (one row per `calendar_date`, full overwrite, SCD Type 0).
# MAGIC
# MAGIC - Mapping: `docs/sttm/dim_date.md` (v0.1)
# MAGIC - Sources: none; the calendar is generated.
# MAGIC - `fde_lab.bronze.olist_orders_dataset` (loaded by `load_bronze_csv`) is read only for the purchase-date check.
# MAGIC
# MAGIC All data quality checks run **before** the write, so a failed load leaves the existing table unchanged.

# COMMAND ----------

import logging
from contextlib import contextmanager
from datetime import date

from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("dim_date")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("bronze_schema", "fde_lab.bronze", "Schema with the bronze Olist tables")

BRONZE_SCHEMA = dbutils.widgets.get("bronze_schema").strip()
TARGET_TABLE = "fde_lab.gold.dim_date"

# Fixed calendar range and trend window from the STTM; neither depends on the run date
START_DATE = date(2016, 9, 1)
END_DATE = date(2018, 12, 31)
TREND_START_DATE = date(2017, 1, 1)
TREND_END_DATE = date(2018, 8, 31)

# Expected values from the STTM data quality checks
EXPECTED_ROWS = 852
EXPECTED_WEEKEND_ROWS = 244
EXPECTED_TREND_WINDOW_ROWS = 608
EXPECTED_DISTINCT_YEAR_MONTHS = 28

spark.conf.set("spark.sql.session.timeZone", "UTC")

# COMMAND ----------


@contextmanager
def step(name: str):
    """Attach the table name and transformation step to any failure."""
    logger.info("%s: starting step '%s'", TARGET_TABLE, name)
    try:
        yield
    except Exception as error:
        raise RuntimeError(f"{TARGET_TABLE}: step '{name}' failed: {error}") from error


# COMMAND ----------

# MAGIC %md
# MAGIC ## Generate calendar dates

# COMMAND ----------

with step("generate calendar dates"):
    calendar = spark.range(1).select(
        F.explode(
            F.sequence(F.lit(START_DATE), F.lit(END_DATE), F.expr("INTERVAL 1 DAY"))
        ).alias("calendar_date")
    )
    calendar_count = calendar.count()
    logger.info("%s: generate calendar dates rows in=0 out=%d", TARGET_TABLE, calendar_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Derive columns

# COMMAND ----------

with step("derive columns"):
    calendar_date = F.col("calendar_date")

    dim_date = calendar.select(
        calendar_date,
        F.year(calendar_date).alias("year"),
        F.quarter(calendar_date).alias("quarter"),
        F.month(calendar_date).alias("month"),
        F.dayofmonth(calendar_date).alias("day_of_month"),
        F.date_format(calendar_date, "MMMM").alias("month_name"),
        F.date_format(calendar_date, "EEEE").alias("day_name"),
        F.date_format(calendar_date, "yyyy-MM").alias("year_month"),
        # dayofweek: 1 is Sunday, 7 is Saturday
        F.dayofweek(calendar_date).isin(1, 7).alias("is_weekend"),
        calendar_date.between(F.lit(TREND_START_DATE), F.lit(TREND_END_DATE)).alias("is_in_trend_window"),
    )
    logger.info("%s: derive columns rows in=%d out=%d", TARGET_TABLE, calendar_count, dim_date.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks

# COMMAND ----------


def count_if(condition):
    return F.count(F.when(condition, 1))


with step("data quality checks"):
    actual = (
        dim_date.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct("calendar_date").alias("distinct_calendar_date"),
            F.min("calendar_date").alias("min_calendar_date"),
            F.max("calendar_date").alias("max_calendar_date"),
            count_if(F.col("is_weekend")).alias("weekend_rows"),
            count_if(F.col("is_in_trend_window")).alias("trend_window_rows"),
            F.countDistinct("year_month").alias("distinct_year_month"),
            *[count_if(F.col(c).isNull()).alias(f"null_{c}") for c in dim_date.columns],
        )
        .first()
        .asDict()
    )

    purchase_dates = spark.table(f"{BRONZE_SCHEMA}.olist_orders_dataset").select(
        F.to_date("order_purchase_timestamp").alias("calendar_date")
    )
    purchase_dates_count = purchase_dates.count()
    # A null purchase date never matches, so it counts as unresolved.
    actual["unresolved_purchase_dates"] = purchase_dates.join(dim_date, on="calendar_date", how="left_anti").count()
    logger.info(
        "%s: purchase date check rows in=%d out=%d",
        TARGET_TABLE,
        purchase_dates_count,
        actual["unresolved_purchase_dates"],
    )

    expected = {
        "row_count": EXPECTED_ROWS,
        "distinct_calendar_date": EXPECTED_ROWS,
        "min_calendar_date": START_DATE,
        "max_calendar_date": END_DATE,
        "weekend_rows": EXPECTED_WEEKEND_ROWS,
        "trend_window_rows": EXPECTED_TREND_WINDOW_ROWS,
        "distinct_year_month": EXPECTED_DISTINCT_YEAR_MONTHS,
        **{f"null_{c}": 0 for c in dim_date.columns},
        "unresolved_purchase_dates": 0,
    }

    failures = []
    for check, expected_value in expected.items():
        logger.info("%s: check %s expected=%s actual=%s", TARGET_TABLE, check, expected_value, actual[check])
        if actual[check] != expected_value:
            failures.append(f"{check} expected {expected_value}, got {actual[check]}")

    if failures:
        raise ValueError("; ".join(failures))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Write

# COMMAND ----------

with step("write target table"):
    (
        dim_date.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != EXPECTED_ROWS:
        raise ValueError(f"written row count expected {EXPECTED_ROWS}, got {written_count}")
