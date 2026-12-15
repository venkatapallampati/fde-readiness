# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # fact_order_items
# MAGIC
# MAGIC Builds `fde_lab.gold.fact_order_items` (one row per `order_id` and `order_item_id`, any order status,
# MAGIC full overwrite, SCD Type 1).
# MAGIC
# MAGIC - Mapping: `docs/sttm/fact_order_items.md` (v0.2)
# MAGIC - Sources: `fde_lab.bronze.olist_order_items_dataset`, `fde_lab.bronze.olist_orders_dataset`,
# MAGIC   `fde_lab.bronze.olist_customers_dataset` (loaded by `load_bronze_csv`)
# MAGIC
# MAGIC All data quality checks run **before** the write, so a failed load leaves the existing table unchanged.
# MAGIC `dim_product`, `dim_seller`, `dim_customer`, `dim_date` and `fact_orders` must already be loaded.

# COMMAND ----------

import logging
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("fact_order_items")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("bronze_schema", "fde_lab.bronze", "Schema with the bronze Olist tables")

BRONZE_SCHEMA = dbutils.widgets.get("bronze_schema").strip()
TARGET_TABLE = "fde_lab.gold.fact_order_items"
DIM_PRODUCT_TABLE = "fde_lab.gold.dim_product"
DIM_SELLER_TABLE = "fde_lab.gold.dim_seller"
DIM_CUSTOMER_TABLE = "fde_lab.gold.dim_customer"
DIM_DATE_TABLE = "fde_lab.gold.dim_date"
FACT_ORDERS_TABLE = "fde_lab.gold.fact_orders"

TIMESTAMP_FORMAT = "yyyy-MM-dd HH:mm:ss"
MONEY_TYPE = "decimal(12,2)"
EXCLUDED_STATUSES = ["canceled", "unavailable"]
ACTIVE_WINDOW_START = date(2017, 10, 18)
ACTIVE_WINDOW_END = date(2018, 10, 17)
SHIPPING_LIMIT_FLAG_AFTER = date(2018, 12, 31)

# Expected values from the STTM data quality checks
EXPECTED_ROWS = 112650
EXPECTED_DISTINCT_ORDERS = 98666
EXPECTED_PRICE_TOTAL = Decimal("13591643.70")
EXPECTED_FREIGHT_TOTAL = Decimal("2251909.54")
EXPECTED_REVENUE = Decimal("13220248.93")
EXPECTED_GMV = Decimal("13494400.74")
EXPECTED_DELIVERED_ROWS = 110189
EXPECTED_DELIVERED_ORDERS = 96470
EXPECTED_ACTIVE_SELLERS = 2558
EXPECTED_LATE_TO_CARRIER_ROWS = 10423
EXPECTED_NOT_LATE_TO_CARRIER_ROWS = 101033
EXPECTED_UNKNOWN_LATE_TO_CARRIER_ROWS = 1194
EXPECTED_FLAGGED_SHIPPING_LIMIT_ROWS = 4

NON_NULL_COLUMNS = [
    "order_id",
    "order_item_id",
    "product_id",
    "seller_id",
    "price",
    "freight_value",
    "shipping_limit_date",
    "order_status",
    "is_delivered",
    "order_purchase_date",
    "customer_unique_id",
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
    items_raw = read_bronze("olist_order_items_dataset")
    orders_raw = read_bronze("olist_orders_dataset")
    customers_raw = read_bronze("olist_customers_dataset")

    items_count = items_raw.count()
    orders_count = orders_raw.count()
    customers_count = customers_raw.count()
    for source_name, source_count in [
        ("order items", items_count),
        ("orders", orders_count),
        ("customers", customers_count),
    ]:
        logger.info("%s: read %s rows in=%d out=%d", TARGET_TABLE, source_name, source_count, source_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean sources

# COMMAND ----------

with step("clean sources"):
    items = items_raw.select(
        trimmed("order_id").alias("order_id"),
        to_int("order_item_id").alias("order_item_id"),
        trimmed("product_id").alias("product_id"),
        trimmed("seller_id").alias("seller_id"),
        to_money("price").alias("price"),
        to_money("freight_value").alias("freight_value"),
        to_time("shipping_limit_date").alias("shipping_limit_date"),
    )
    orders = orders_raw.select(
        trimmed("order_id").alias("order_id"),
        trimmed("customer_id").alias("customer_id"),
        trimmed("order_status").alias("order_status"),
        to_time("order_purchase_timestamp").alias("order_purchase_timestamp"),
        to_time("order_delivered_carrier_date").alias("order_delivered_carrier_date"),
        to_time("order_delivered_customer_date").alias("order_delivered_customer_date"),
    )
    customers = customers_raw.select(
        trimmed("customer_id").alias("customer_id"),
        trimmed("customer_unique_id").alias("customer_unique_id"),
    )
    for source_name, source_count, cleaned in [
        ("order items", items_count, items),
        ("orders", orders_count, orders),
        ("customers", customers_count, customers),
    ]:
        logger.info("%s: clean %s rows in=%d out=%d", TARGET_TABLE, source_name, source_count, cleaned.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Join and derive columns

# COMMAND ----------

with step("join sources"):
    joined = items.join(orders, on="order_id", how="left").join(customers, on="customer_id", how="left")
    joined_count = joined.count()
    logger.info("%s: join sources rows in=%d out=%d", TARGET_TABLE, items_count, joined_count)

with step("derive columns"):
    fact_order_items = joined.select(
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "price",
        "freight_value",
        "shipping_limit_date",
        "order_status",
        ((F.col("order_status") == "delivered") & F.col("order_delivered_customer_date").isNotNull()).alias(
            "is_delivered"
        ),
        F.to_date("order_purchase_timestamp").alias("order_purchase_date"),
        "customer_unique_id",
        # A comparison with a null carrier date is null (unknown), never false.
        (F.col("order_delivered_carrier_date") > F.col("shipping_limit_date")).alias("is_shipped_late_to_carrier"),
        F.lit(RUN_TIMESTAMP).cast("timestamp").alias("etl_load_timestamp"),
    )
    logger.info("%s: derive columns rows in=%d out=%d", TARGET_TABLE, joined_count, fact_order_items.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks

# COMMAND ----------


def count_if(condition):
    return F.count(F.when(condition, 1))


with step("data quality checks"):
    delivered = F.col("is_delivered")
    price = F.col("price")
    late = F.col("is_shipped_late_to_carrier")
    counts_for_gmv = ~F.col("order_status").isin(EXCLUDED_STATUSES)
    active_sale = counts_for_gmv & F.col("order_purchase_date").between(
        F.lit(ACTIVE_WINDOW_START), F.lit(ACTIVE_WINDOW_END)
    )
    # STTM and AGENTS.md: every string column must equal its own trim.
    text_columns = [name for name, data_type in fact_order_items.dtypes if data_type == "string"]

    actual = (
        fact_order_items.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct("order_id", "order_item_id").alias("distinct_key"),
            F.countDistinct("order_id").alias("distinct_order_id"),
            F.sum("price").alias("price_total"),
            F.sum("freight_value").alias("freight_total"),
            F.sum(F.when(delivered, price)).alias("revenue"),
            F.sum(F.when(counts_for_gmv, price)).alias("gmv"),
            count_if(delivered).alias("delivered_rows"),
            F.countDistinct(F.when(delivered, F.col("order_id"))).alias("delivered_orders"),
            count_if(price <= 0).alias("not_positive_price"),
            count_if(F.col("freight_value") < 0).alias("negative_freight_value"),
            F.countDistinct(F.when(active_sale, F.col("seller_id"))).alias("active_sellers"),
            count_if(late).alias("late_to_carrier_rows"),
            count_if(~late).alias("not_late_to_carrier_rows"),
            count_if(late.isNull()).alias("unknown_late_to_carrier_rows"),
            count_if(F.to_date("shipping_limit_date") > F.lit(SHIPPING_LIMIT_FLAG_AFTER)).alias(
                "flagged_shipping_limit_rows"
            ),
            *[count_if(F.col(c).isNull()).alias(f"null_{c}") for c in NON_NULL_COLUMNS],
            *[count_if(F.col(c) != F.trim(F.col(c))).alias(f"untrimmed_{c}") for c in text_columns],
        )
        .first()
        .asDict()
    )

    # Upstream tables: they load before this table, so check them before the write
    # and fail if one is missing (the pipeline ran out of order).
    for upstream_table in [
        DIM_PRODUCT_TABLE,
        DIM_SELLER_TABLE,
        DIM_CUSTOMER_TABLE,
        DIM_DATE_TABLE,
        FACT_ORDERS_TABLE,
    ]:
        if not spark.catalog.tableExists(upstream_table):
            raise ValueError(f"{upstream_table} must be loaded before {TARGET_TABLE}")

    foreign_keys = [
        ("product_id", DIM_PRODUCT_TABLE, "product_id"),
        ("seller_id", DIM_SELLER_TABLE, "seller_id"),
        ("customer_unique_id", DIM_CUSTOMER_TABLE, "customer_unique_id"),
        ("order_purchase_date", DIM_DATE_TABLE, "calendar_date"),
    ]
    for fact_column, dim_table, dim_column in foreign_keys:
        dim_keys = spark.table(dim_table).select(F.col(dim_column).alias(fact_column))
        actual[f"orphan_{fact_column}"] = (
            fact_order_items.select(fact_column).join(dim_keys, on=fact_column, how="left_anti").count()
        )
        logger.info(
            "%s: %s foreign-key check rows in=%d out=%d",
            TARGET_TABLE,
            fact_column,
            actual["row_count"],
            actual[f"orphan_{fact_column}"],
        )

    order_flags = spark.table(FACT_ORDERS_TABLE).select(
        "order_id", F.col("is_delivered").alias("order_is_delivered")
    )
    # An order_id missing from fact_orders has a null flag there, so it also counts as a mismatch.
    actual["is_delivered_mismatch"] = (
        fact_order_items.select("order_id", "is_delivered")
        .join(order_flags, on="order_id", how="left")
        .where(~F.col("is_delivered").eqNullSafe(F.col("order_is_delivered")))
        .count()
    )
    logger.info(
        "%s: is_delivered match check rows in=%d out=%d",
        TARGET_TABLE,
        actual["row_count"],
        actual["is_delivered_mismatch"],
    )

    expected = {
        "row_count": EXPECTED_ROWS,
        "distinct_key": EXPECTED_ROWS,
        "distinct_order_id": EXPECTED_DISTINCT_ORDERS,
        "price_total": EXPECTED_PRICE_TOTAL,
        "freight_total": EXPECTED_FREIGHT_TOTAL,
        "revenue": EXPECTED_REVENUE,
        "gmv": EXPECTED_GMV,
        "delivered_rows": EXPECTED_DELIVERED_ROWS,
        "delivered_orders": EXPECTED_DELIVERED_ORDERS,
        "is_delivered_mismatch": 0,
        "not_positive_price": 0,
        "negative_freight_value": 0,
        "active_sellers": EXPECTED_ACTIVE_SELLERS,
        "late_to_carrier_rows": EXPECTED_LATE_TO_CARRIER_ROWS,
        "not_late_to_carrier_rows": EXPECTED_NOT_LATE_TO_CARRIER_ROWS,
        "unknown_late_to_carrier_rows": EXPECTED_UNKNOWN_LATE_TO_CARRIER_ROWS,
        **{f"null_{c}": 0 for c in NON_NULL_COLUMNS},
        **{f"untrimmed_{c}": 0 for c in text_columns},
        **{f"orphan_{fact_column}": 0 for fact_column, _, _ in foreign_keys},
    }

    failures = []
    for check, expected_value in expected.items():
        logger.info("%s: check %s expected=%s actual=%s", TARGET_TABLE, check, expected_value, actual[check])
        if actual[check] != expected_value:
            failures.append(f"{check} expected {expected_value}, got {actual[check]}")

    # Warning only: late shipping limits are kept and do not fail the load. Logged before any failure is raised.
    log_level = (
        logging.INFO
        if actual["flagged_shipping_limit_rows"] == EXPECTED_FLAGGED_SHIPPING_LIMIT_ROWS
        else logging.WARNING
    )
    logger.log(
        log_level,
        "%s: check flagged_shipping_limit_rows (shipping_limit_date after %s) expected=%d actual=%d",
        TARGET_TABLE,
        SHIPPING_LIMIT_FLAG_AFTER,
        EXPECTED_FLAGGED_SHIPPING_LIMIT_ROWS,
        actual["flagged_shipping_limit_rows"],
    )

    if failures:
        raise ValueError("; ".join(failures))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Write

# COMMAND ----------

with step("write target table"):
    (
        fact_order_items.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != EXPECTED_ROWS:
        raise ValueError(f"written row count expected {EXPECTED_ROWS}, got {written_count}")
