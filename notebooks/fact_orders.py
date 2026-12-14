# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # fact_orders
# MAGIC
# MAGIC Builds `fde_lab.gold.fact_orders` (one row per `order_id`, any status, full overwrite, SCD Type 1).
# MAGIC
# MAGIC - Mapping: `docs/sttm/fact_orders.md` (v0.2)
# MAGIC - Sources: `fde_lab.bronze.olist_orders_dataset`, `fde_lab.bronze.olist_customers_dataset`,
# MAGIC   `fde_lab.bronze.olist_order_items_dataset`, `fde_lab.bronze.olist_order_payments_dataset`,
# MAGIC   `fde_lab.bronze.olist_order_reviews_dataset` (loaded by `load_bronze_csv`)
# MAGIC
# MAGIC Items, payments and reviews are each reduced to one row per `order_id` **before** joining, so amounts
# MAGIC are never multiplied.
# MAGIC
# MAGIC All data quality checks, including the `dim_customer` and `dim_date` foreign-key checks, run **before**
# MAGIC the write, so a failed load leaves the existing table unchanged. Both dimensions must already be loaded.

# COMMAND ----------

import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("fact_orders")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("bronze_schema", "fde_lab.bronze", "Schema with the bronze Olist tables")

BRONZE_SCHEMA = dbutils.widgets.get("bronze_schema").strip()
TARGET_TABLE = "fde_lab.gold.fact_orders"
DIM_CUSTOMER_TABLE = "fde_lab.gold.dim_customer"
DIM_DATE_TABLE = "fde_lab.gold.dim_date"

TIMESTAMP_FORMAT = "yyyy-MM-dd HH:mm:ss"
MONEY_TYPE = "decimal(12,2)"

# Expected values from the STTM data quality checks
EXPECTED_ROWS = 99441
EXPECTED_DISTINCT_STATUSES = 8
EXPECTED_ITEM_COUNT_TOTAL = 112650
EXPECTED_NO_ITEM_ROWS = 775
EXPECTED_REVENUE = Decimal("13220248.93")
EXPECTED_GMV = Decimal("13494400.74")
EXPECTED_FREIGHT_TOTAL = Decimal("2251909.54")
EXPECTED_DELIVERED_ROWS = 96470
EXPECTED_ON_TIME_ROWS = 89936
EXPECTED_LATE_ROWS = 6534
EXPECTED_NO_PAYMENT_ROWS = 1
EXPECTED_NO_REVIEW_ROWS = 768
MIN_REVIEW_SCORE, MAX_REVIEW_SCORE = 1, 5

NON_NULL_COLUMNS = [
    "order_id",
    "customer_id",
    "customer_unique_id",
    "order_status",
    "order_purchase_timestamp",
    "order_estimated_delivery_date",
    "order_purchase_date",
    "item_count",
    "seller_count",
    "items_price_total",
    "freight_total",
    "is_delivered",
    "is_canceled_or_unavailable",
    "is_reviewed",
]

spark.conf.set("spark.sql.session.timeZone", "UTC")
RUN_TIMESTAMP = datetime.now(timezone.utc)

# COMMAND ----------


@contextmanager
def step(name: str):
    """Attach the table name and transformation step to any failure."""
    logger.info("%s: starting step '%s'", TARGET_TABLE, name)
    try:
        yield
    except Exception as error:
        raise RuntimeError(f"{TARGET_TABLE}: step '{name}' failed: {error}") from error


def read_bronze(name: str) -> DataFrame:
    """Read a bronze table and drop the etl audit columns; source columns stay strings."""
    return spark.table(f"{BRONZE_SCHEMA}.{name}").drop("etl_source_file", "etl_load_timestamp")


def trimmed(column: str):
    """Trim a string column; blank becomes null."""
    value = F.trim(F.col(column))
    return F.when(value != "", value)


def to_int(column: str):
    return trimmed(column).cast("int")


def to_money(column: str):
    return trimmed(column).cast(MONEY_TYPE)


def to_time(column: str):
    return F.to_timestamp(trimmed(column), TIMESTAMP_FORMAT)


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read sources

# COMMAND ----------

with step("read sources"):
    orders_raw = read_bronze("olist_orders_dataset")
    customers_raw = read_bronze("olist_customers_dataset")
    items_raw = read_bronze("olist_order_items_dataset")
    payments_raw = read_bronze("olist_order_payments_dataset")
    reviews_raw = read_bronze("olist_order_reviews_dataset")

    orders_count = orders_raw.count()
    customers_count = customers_raw.count()
    items_count = items_raw.count()
    payments_count = payments_raw.count()
    reviews_count = reviews_raw.count()
    for source_name, source_count in [
        ("orders", orders_count),
        ("customers", customers_count),
        ("order items", items_count),
        ("order payments", payments_count),
        ("order reviews", reviews_count),
    ]:
        logger.info("%s: read %s rows in=%d out=%d", TARGET_TABLE, source_name, source_count, source_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean sources

# COMMAND ----------

with step("clean sources"):
    orders = orders_raw.select(
        trimmed("order_id").alias("order_id"),
        trimmed("customer_id").alias("customer_id"),
        trimmed("order_status").alias("order_status"),
        to_time("order_purchase_timestamp").alias("order_purchase_timestamp"),
        to_time("order_approved_at").alias("order_approved_at"),
        to_time("order_delivered_carrier_date").alias("order_delivered_carrier_date"),
        to_time("order_delivered_customer_date").alias("order_delivered_customer_date"),
        to_time("order_estimated_delivery_date").alias("order_estimated_delivery_date"),
    )
    customers = customers_raw.select(
        trimmed("customer_id").alias("customer_id"),
        trimmed("customer_unique_id").alias("customer_unique_id"),
    )
    items = items_raw.select(
        trimmed("order_id").alias("order_id"),
        to_int("order_item_id").alias("order_item_id"),
        trimmed("seller_id").alias("seller_id"),
        to_money("price").alias("price"),
        to_money("freight_value").alias("freight_value"),
    )
    payments = payments_raw.select(
        trimmed("order_id").alias("order_id"),
        to_int("payment_sequential").alias("payment_sequential"),
        trimmed("payment_type").alias("payment_type"),
        to_int("payment_installments").alias("payment_installments"),
        to_money("payment_value").alias("payment_value"),
    )
    reviews = reviews_raw.select(
        trimmed("order_id").alias("order_id"),
        trimmed("review_id").alias("review_id"),
        to_int("review_score").alias("review_score"),
        to_time("review_answer_timestamp").alias("review_answer_timestamp"),
    )
    for source_name, source_count, cleaned in [
        ("orders", orders_count, orders),
        ("customers", customers_count, customers),
        ("order items", items_count, items),
        ("order payments", payments_count, payments),
        ("order reviews", reviews_count, reviews),
    ]:
        logger.info("%s: clean %s rows in=%d out=%d", TARGET_TABLE, source_name, source_count, cleaned.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Reduce items, payments and reviews to one row per order

# COMMAND ----------

with step("aggregate order items"):
    items_by_order = items.groupBy("order_id").agg(
        F.count("order_item_id").alias("item_count"),
        F.countDistinct("seller_id").alias("seller_count"),
        F.sum("price").alias("items_price_total"),
        F.sum("freight_value").alias("freight_total"),
    )
    logger.info(
        "%s: aggregate order items rows in=%d out=%d", TARGET_TABLE, items_count, items_by_order.count()
    )

with step("aggregate order payments"):
    payments_by_order = payments.groupBy("order_id").agg(
        F.sum("payment_value").alias("payment_total"),
        # The type on the row with the lowest sequence, which is not always 1.
        F.min_by("payment_type", "payment_sequential").alias("payment_type_primary"),
        F.max("payment_installments").alias("payment_installments_max"),
    )
    logger.info(
        "%s: aggregate order payments rows in=%d out=%d", TARGET_TABLE, payments_count, payments_by_order.count()
    )

with step("select latest review"):
    latest_review_window = Window.partitionBy("order_id").orderBy(
        F.col("review_answer_timestamp").desc_nulls_last(),
        F.col("review_id").desc_nulls_last(),
    )
    latest_reviews = (
        reviews.withColumn("_review_rank", F.row_number().over(latest_review_window))
        .where(F.col("_review_rank") == 1)
        .select("order_id", "review_score", F.lit(True).alias("has_review"))
    )
    logger.info(
        "%s: select latest review rows in=%d out=%d", TARGET_TABLE, reviews_count, latest_reviews.count()
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Join and derive columns

# COMMAND ----------

with step("join sources"):
    joined = (
        orders.join(customers, on="customer_id", how="left")
        .join(items_by_order, on="order_id", how="left")
        .join(payments_by_order, on="order_id", how="left")
        .join(latest_reviews, on="order_id", how="left")
    )
    joined_count = joined.count()
    logger.info("%s: join sources rows in=%d out=%d", TARGET_TABLE, orders_count, joined_count)

with step("derive columns"):
    is_delivered = (F.col("order_status") == "delivered") & F.col("order_delivered_customer_date").isNotNull()
    delivered_date = F.to_date("order_delivered_customer_date")
    estimated_date = F.to_date("order_estimated_delivery_date")
    purchase_date = F.to_date("order_purchase_timestamp")

    fact_orders = joined.select(
        "order_id",
        "customer_id",
        "customer_unique_id",
        "order_status",
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
        purchase_date.alias("order_purchase_date"),
        F.coalesce("item_count", F.lit(0)).cast("int").alias("item_count"),
        F.coalesce("seller_count", F.lit(0)).cast("int").alias("seller_count"),
        F.coalesce("items_price_total", F.lit(0)).cast(MONEY_TYPE).alias("items_price_total"),
        F.coalesce("freight_total", F.lit(0)).cast(MONEY_TYPE).alias("freight_total"),
        F.col("payment_total").cast(MONEY_TYPE).alias("payment_total"),
        "payment_type_primary",
        "payment_installments_max",
        is_delivered.alias("is_delivered"),
        # The three delivery measures have no otherwise(), so they are null when not delivered.
        F.when(is_delivered, delivered_date <= estimated_date).alias("is_on_time"),
        F.when(is_delivered, F.datediff(delivered_date, purchase_date)).alias("delivery_days"),
        F.when(is_delivered, F.datediff(delivered_date, estimated_date)).alias("delivery_delay_days"),
        F.col("order_status").isin("canceled", "unavailable").alias("is_canceled_or_unavailable"),
        "review_score",
        # No matching review row is a known "not reviewed", not an unknown input.
        F.coalesce("has_review", F.lit(False)).alias("is_reviewed"),
        F.lit(RUN_TIMESTAMP).cast("timestamp").alias("etl_load_timestamp"),
    )
    logger.info("%s: derive columns rows in=%d out=%d", TARGET_TABLE, joined_count, fact_orders.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks

# COMMAND ----------


def count_if(condition):
    return F.count(F.when(condition, 1))


with step("data quality checks"):
    delivered = F.col("is_delivered")
    on_time = F.col("is_on_time")
    review_score = F.col("review_score")
    delivery_columns = ["is_on_time", "delivery_days", "delivery_delay_days"]
    payment_columns = ["payment_total", "payment_type_primary", "payment_installments_max"]
    # STTM and AGENTS.md: every string column must equal its own trim.
    text_columns = [name for name, data_type in fact_orders.dtypes if data_type == "string"]

    actual = (
        fact_orders.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct("order_id").alias("distinct_order_id"),
            F.countDistinct("order_status").alias("distinct_order_status"),
            F.sum("item_count").alias("item_count_total"),
            count_if(F.col("item_count") == 0).alias("no_item_rows"),
            F.sum(F.when(delivered, F.col("items_price_total"))).alias("revenue"),
            F.sum(F.when(~F.col("is_canceled_or_unavailable"), F.col("items_price_total"))).alias("gmv"),
            F.sum("freight_total").alias("freight_total_sum"),
            count_if(delivered).alias("delivered_rows"),
            count_if(delivered & on_time).alias("on_time_rows"),
            count_if(delivered & ~on_time).alias("late_rows"),
            count_if(F.col("delivery_days") < 0).alias("negative_delivery_days"),
            count_if(~F.col("is_reviewed")).alias("not_reviewed_rows"),
            count_if(review_score.isNull()).alias("null_review_score"),
            count_if(F.col("is_reviewed") == review_score.isNull()).alias("review_flag_score_mismatch"),
            count_if(~review_score.between(MIN_REVIEW_SCORE, MAX_REVIEW_SCORE)).alias("review_score_out_of_range"),
            # Null exactly when not delivered: a mismatch in either direction counts.
            *[count_if(F.col(c).isNull() == delivered).alias(f"delivery_null_mismatch_{c}") for c in delivery_columns],
            *[count_if(F.col(c).isNull()).alias(f"no_payment_{c}") for c in payment_columns],
            *[count_if(F.col(c).isNull()).alias(f"null_{c}") for c in NON_NULL_COLUMNS],
            *[count_if(F.col(c) != F.trim(F.col(c))).alias(f"untrimmed_{c}") for c in text_columns],
        )
        .first()
        .asDict()
    )

    # Upstream foreign keys: the dimensions load before this table, so check them before the write
    # and fail if a dimension is missing (the pipeline ran out of order).
    foreign_keys = [
        ("customer_unique_id", DIM_CUSTOMER_TABLE, "customer_unique_id"),
        ("order_purchase_date", DIM_DATE_TABLE, "calendar_date"),
    ]
    for fact_column, dim_table, dim_column in foreign_keys:
        if not spark.catalog.tableExists(dim_table):
            raise ValueError(f"{dim_table} must be loaded before {TARGET_TABLE}")
        dim_keys = spark.table(dim_table).select(F.col(dim_column).alias(fact_column))
        actual[f"orphan_{fact_column}"] = (
            fact_orders.select(fact_column).join(dim_keys, on=fact_column, how="left_anti").count()
        )
        logger.info(
            "%s: %s foreign-key check rows in=%d out=%d",
            TARGET_TABLE,
            fact_column,
            actual["row_count"],
            actual[f"orphan_{fact_column}"],
        )

    expected = {
        "row_count": EXPECTED_ROWS,
        "distinct_order_id": EXPECTED_ROWS,
        "distinct_order_status": EXPECTED_DISTINCT_STATUSES,
        "item_count_total": EXPECTED_ITEM_COUNT_TOTAL,
        "no_item_rows": EXPECTED_NO_ITEM_ROWS,
        "revenue": EXPECTED_REVENUE,
        "gmv": EXPECTED_GMV,
        "freight_total_sum": EXPECTED_FREIGHT_TOTAL,
        "delivered_rows": EXPECTED_DELIVERED_ROWS,
        "on_time_rows": EXPECTED_ON_TIME_ROWS,
        "late_rows": EXPECTED_LATE_ROWS,
        "negative_delivery_days": 0,
        "not_reviewed_rows": EXPECTED_NO_REVIEW_ROWS,
        "null_review_score": EXPECTED_NO_REVIEW_ROWS,
        "review_flag_score_mismatch": 0,
        "review_score_out_of_range": 0,
        **{f"delivery_null_mismatch_{c}": 0 for c in delivery_columns},
        **{f"no_payment_{c}": EXPECTED_NO_PAYMENT_ROWS for c in payment_columns},
        **{f"null_{c}": 0 for c in NON_NULL_COLUMNS},
        **{f"untrimmed_{c}": 0 for c in text_columns},
        **{f"orphan_{fact_column}": 0 for fact_column, _, _ in foreign_keys},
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
        fact_orders.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != EXPECTED_ROWS:
        raise ValueError(f"written row count expected {EXPECTED_ROWS}, got {written_count}")
