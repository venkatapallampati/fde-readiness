# Databricks notebook source
# MAGIC %md
# MAGIC # order_approval_day
# MAGIC
# MAGIC Reads `fde_lab.gold.fact_orders` and displays each order with:
# MAGIC - `order_approved_date`: calendar date of `order_approved_at`
# MAGIC - `is_approved_same_day`: whether purchase and approval occurred on the same calendar day; Copiot version
# MAGIC   null when either timestamp is missing
# MAGIC
# MAGIC This notebook is display-only and does not write or modify any table.

# COMMAND ----------

import logging
from contextlib import contextmanager

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("order_approval_day")
logger.setLevel(logging.INFO)

# COMMAND ----------

SOURCE_TABLE = "fde_lab.gold.fact_orders"

# Calendar-day comparisons use UTC consistently with the Gold model.
spark.conf.set("spark.sql.session.timeZone", "UTC")

# COMMAND ----------


@contextmanager
def step(name: str):
    """Attach the source table and transformation step to any failure."""
    logger.info("%s: starting step '%s'", SOURCE_TABLE, name)
    try:
        yield
    except Exception as error:
        raise RuntimeError(f"{SOURCE_TABLE}: step '{name}' failed: {error}") from error


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read source

# COMMAND ----------

with step("read source"):
    orders = spark.table(SOURCE_TABLE)
    source_count = orders.count()
    logger.info("%s: read %d rows", SOURCE_TABLE, source_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Derive approval date and same-day flag
# MAGIC
# MAGIC The same-day flag is null if either timestamp is missing; otherwise, it compares calendar dates.

# COMMAND ----------

with step("derive approval date and same-day flag"):
    approval_date = F.to_date(F.col("order_approved_at"))
    purchase_date = F.to_date(F.col("order_purchase_timestamp"))
    orders_with_approval_day = (
        orders.withColumn("order_approved_date", approval_date)
        .withColumn(
            "is_approved_same_day",
            F.when(
                F.col("order_approved_at").isNull() | F.col("order_purchase_timestamp").isNull(),
                F.lit(None).cast("boolean"),
            ).otherwise(purchase_date == approval_date),
        )
    )
    result_count = orders_with_approval_day.count()
    logger.info(
        "%s: derive columns rows in=%d out=%d",
        SOURCE_TABLE,
        source_count,
        result_count,
    )
    if result_count != source_count:
        raise ValueError(f"row count changed from {source_count} to {result_count}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Display results

# COMMAND ----------

display(orders_with_approval_day)
