# Databricks notebook source
# MAGIC %md
# MAGIC # order_approval_same_day. Claude version
# MAGIC
# MAGIC One-off analysis: was each order approved on the same calendar day it was purchased?
# MAGIC
# MAGIC - Source: `fde_lab.gold.fact_orders` (one row per `order_id`)
# MAGIC - Output: displayed only. No table is written.
# MAGIC - The two columns below are **not** part of the gold model.
# MAGIC
# MAGIC | Column | Rule |
# MAGIC |---|---|
# MAGIC | `order_approved_date` | Date part of `order_approved_at` |
# MAGIC | `is_approved_same_day` | `order_approved_date` equals `order_purchase_date` |
# MAGIC
# MAGIC Both are null when the order has no approval timestamp (unknown, not false).

# COMMAND ----------

import logging
from contextlib import contextmanager

from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO, force=True)
logger = logging.getLogger("order_approval_same_day")

# COMMAND ----------

SOURCE_TABLE = "fde_lab.gold.fact_orders"

# Timestamps are stored without time-zone conversion, so take dates in UTC.
spark.conf.set("spark.sql.session.timeZone", "UTC")

# COMMAND ----------


@contextmanager
def step(name: str):
    """Attach the table name and transformation step to any failure."""
    logger.info("%s: starting step '%s'", SOURCE_TABLE, name)
    try:
        yield
    except Exception as error:
        raise RuntimeError(f"{SOURCE_TABLE}: step '{name}' failed: {error}") from error


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read orders

# COMMAND ----------

with step("read orders"):
    orders = spark.table(SOURCE_TABLE).select(
        "order_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_purchase_date",
    )
    source_count = orders.count()
    logger.info("%s: read %d rows", SOURCE_TABLE, source_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Add approval day and same-day flag

# COMMAND ----------

with step("derive approval columns"):
    order_approval = orders.withColumn("order_approved_date", F.to_date("order_approved_at")).withColumn(
        # Comparing with a null date gives null, so unapproved orders stay unknown.
        "is_approved_same_day",
        F.col("order_approved_date") == F.col("order_purchase_date"),
    )
    logger.info(
        "%s: derive approval columns rows in=%d out=%d", SOURCE_TABLE, source_count, order_approval.count()
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Results

# COMMAND ----------

with step("summarize"):
    summary = order_approval.groupBy("is_approved_same_day").count().orderBy("is_approved_same_day")
    display(summary)

# COMMAND ----------

with step("show orders"):
    display(order_approval.orderBy("order_purchase_timestamp", "order_id"))
