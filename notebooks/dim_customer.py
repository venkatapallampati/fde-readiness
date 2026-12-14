# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # dim_customer
# MAGIC
# MAGIC Builds `fde_lab.gold.dim_customer` (one row per `customer_unique_id`, full overwrite, SCD Type 1).
# MAGIC
# MAGIC - Mapping: `docs/sttm/dim_customer.md` (v0.2)
# MAGIC - Sources: `fde_lab.bronze.olist_customers_dataset`, `fde_lab.bronze.olist_orders_dataset`,
# MAGIC   `fde_lab.bronze.olist_geolocation_dataset` (loaded by `load_bronze_csv`)
# MAGIC
# MAGIC All dimension data quality checks run **before** the write, so a failed load leaves the existing
# MAGIC table unchanged. The null-coordinate count is a warning, not a load failure. The fact-order
# MAGIC foreign-key check is deferred until `fact_orders` has loaded.

# COMMAND ----------

import logging
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("dim_customer")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("bronze_schema", "fde_lab.bronze", "Schema with the bronze Olist tables")

BRONZE_SCHEMA = dbutils.widgets.get("bronze_schema").strip()
TARGET_TABLE = "fde_lab.gold.dim_customer"
FACT_ORDERS_TABLE = "fde_lab.gold.fact_orders"

# Rough bounding box of Brazil (inclusive)
LAT_MIN, LAT_MAX = -34.0, 5.5
LNG_MIN, LNG_MAX = -74.0, -34.0

REGION_STATES = {
    "Norte": ["AC", "AP", "AM", "PA", "RO", "RR", "TO"],
    "Nordeste": ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"],
    "Centro-Oeste": ["DF", "GO", "MT", "MS"],
    "Sudeste": ["ES", "MG", "RJ", "SP"],
    "Sul": ["PR", "RS", "SC"],
}
STATE_CODES = [state for states in REGION_STATES.values() for state in states]

# Expected values from the STTM data quality checks
EXPECTED_CUSTOMER_RECORDS = 99441
EXPECTED_ROWS = 96096
EXPECTED_NULL_COORDINATE_ROWS = 269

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


@F.udf("string")
def strip_accents(value):
    if value is None:
        return None
    return "".join(character for character in unicodedata.normalize("NFKD", value) if not unicodedata.combining(character))


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read sources

# COMMAND ----------

with step("read sources"):
    customers_raw = read_bronze("olist_customers_dataset")
    orders_raw = read_bronze("olist_orders_dataset")
    geolocation_raw = read_bronze("olist_geolocation_dataset")

    customers_count = customers_raw.count()
    orders_count = orders_raw.count()
    geolocation_count = geolocation_raw.count()
    logger.info("%s: read customers rows in=%d out=%d", TARGET_TABLE, customers_count, customers_count)
    logger.info("%s: read orders rows in=%d out=%d", TARGET_TABLE, orders_count, orders_count)
    logger.info(
        "%s: read geolocation rows in=%d out=%d", TARGET_TABLE, geolocation_count, geolocation_count
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean customers and orders

# COMMAND ----------

with step("clean customers and orders"):
    customers = customers_raw.select(
        trimmed("customer_id").alias("customer_id"),
        trimmed("customer_unique_id").alias("customer_unique_id"),
        trimmed("customer_zip_code_prefix").alias("customer_zip_code_prefix"),
        F.trim(strip_accents(F.lower(trimmed("customer_city")))).alias("customer_city"),
        F.upper(trimmed("customer_state")).alias("customer_state"),
    )
    orders = orders_raw.select(
        trimmed("customer_id").alias("customer_id"),
        trimmed("order_id").alias("order_id"),
        F.to_timestamp(trimmed("order_purchase_timestamp"), "yyyy-MM-dd HH:mm:ss").alias(
            "order_purchase_timestamp"
        ),
    )
    logger.info("%s: clean customers rows in=%d out=%d", TARGET_TABLE, customers_count, customers.count())
    logger.info("%s: clean orders rows in=%d out=%d", TARGET_TABLE, orders_count, orders.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Select each person's most recent order

# COMMAND ----------

with step("join customers to orders and rank"):
    customer_orders = customers.join(orders, on="customer_id", how="inner")
    customer_order_count = customer_orders.count()
    logger.info(
        "%s: customer/order inner join rows in=%d out=%d",
        TARGET_TABLE,
        customers_count,
        customer_order_count,
    )

    latest_order_window = Window.partitionBy("customer_unique_id").orderBy(
        F.col("order_purchase_timestamp").desc_nulls_last(),
        F.col("order_id").desc_nulls_last(),
    )
    latest = (
        customer_orders.withColumn("_order_rank", F.row_number().over(latest_order_window))
        .where(F.col("_order_rank") == 1)
        .select(
            "customer_unique_id",
            "customer_zip_code_prefix",
            "customer_city",
            "customer_state",
        )
    )
    latest_count = latest.count()
    logger.info(
        "%s: most-recent-order selection rows in=%d out=%d",
        TARGET_TABLE,
        customer_order_count,
        latest_count,
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Roll up geolocation
# MAGIC
# MAGIC Remove points outside the inclusive Brazil bounding box, then aggregate to one row per zip prefix.

# COMMAND ----------

with step("roll up geolocation"):
    points = geolocation_raw.select(
        trimmed("geolocation_zip_code_prefix").alias("zip_code_prefix"),
        trimmed("geolocation_lat").cast("double").alias("latitude"),
        trimmed("geolocation_lng").cast("double").alias("longitude"),
    ).where(F.col("latitude").between(LAT_MIN, LAT_MAX) & F.col("longitude").between(LNG_MIN, LNG_MAX))
    qualifying_point_count = points.count()
    logger.info(
        "%s: bounding box filter rows in=%d out=%d",
        TARGET_TABLE,
        geolocation_count,
        qualifying_point_count,
    )

    geo = points.groupBy("zip_code_prefix").agg(
        F.median("latitude").alias("customer_latitude"),
        F.median("longitude").alias("customer_longitude"),
    )
    geo_count = geo.count()
    logger.info(
        "%s: zip-prefix median rollup rows in=%d out=%d",
        TARGET_TABLE,
        qualifying_point_count,
        geo_count,
    )

# COMMAND ----------

# MAGIC %md
# MAGIC ## Join geolocation and derive columns

# COMMAND ----------

with step("join geolocation"):
    joined = latest.join(
        geo,
        latest["customer_zip_code_prefix"] == geo["zip_code_prefix"],
        how="left",
    ).drop("zip_code_prefix")
    joined_count = joined.count()
    logger.info("%s: geolocation left join rows in=%d out=%d", TARGET_TABLE, latest_count, joined_count)

with step("derive target columns"):
    region = F.lit(None).cast("string")
    for region_name, states in REGION_STATES.items():
        region = F.when(F.col("customer_state").isin(states), F.lit(region_name)).otherwise(region)

    dim_customer = joined.select(
        "customer_unique_id",
        "customer_zip_code_prefix",
        "customer_city",
        "customer_state",
        region.alias("customer_region"),
        "customer_latitude",
        "customer_longitude",
        F.lit(RUN_TIMESTAMP).cast("timestamp").alias("etl_load_timestamp"),
    )
    logger.info("%s: derive target columns rows in=%d out=%d", TARGET_TABLE, joined_count, dim_customer.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks
# MAGIC
# MAGIC The fact-order foreign-key check is placed after the dimension write because it runs only after
# MAGIC `fact_orders` has loaded.

# COMMAND ----------


def count_if(condition):
    return F.count(F.when(condition, 1))


with step("data quality checks"):
    customer_id = F.col("customer_unique_id")
    zip_prefix = F.col("customer_zip_code_prefix")
    city = F.col("customer_city")
    state = F.col("customer_state")
    latitude = F.col("customer_latitude")
    longitude = F.col("customer_longitude")
    text_columns = [name for name, data_type in dim_customer.dtypes if data_type == "string"]

    actual = (
        dim_customer.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct(customer_id).alias("distinct_customer_unique_id"),
            count_if(customer_id.isNull()).alias("null_customer_unique_id"),
            count_if(zip_prefix.isNull()).alias("null_customer_zip_code_prefix"),
            count_if(city.isNull()).alias("null_customer_city"),
            count_if(state.isNull()).alias("null_customer_state"),
            count_if(F.col("customer_region").isNull()).alias("null_customer_region"),
            count_if(F.col("etl_load_timestamp").isNull()).alias("null_etl_load_timestamp"),
            count_if(zip_prefix.isNull() | ~zip_prefix.rlike(r"^\d{5}$")).alias("invalid_zip_code_prefix"),
            count_if(state.isNull() | ~state.isin(STATE_CODES)).alias("invalid_state"),
            count_if(
                F.col("customer_region").isNull()
                | ~F.col("customer_region").isin(list(REGION_STATES.keys()))
            ).alias("invalid_region"),
            count_if(city != F.lower(city)).alias("uppercase_city"),
            # Independent of the transformation's UDF: any non-ASCII character counts as an accent.
            count_if(city.rlike(r"[^\x00-\x7F]")).alias("accented_city"),
            count_if(latitude.isNotNull() & ~latitude.between(LAT_MIN, LAT_MAX)).alias(
                "latitude_outside_brazil"
            ),
            count_if(longitude.isNotNull() & ~longitude.between(LNG_MIN, LNG_MAX)).alias(
                "longitude_outside_brazil"
            ),
            count_if(latitude.isNull() != longitude.isNull()).alias("coordinate_pair_mismatch"),
            *[count_if(F.col(column) != F.trim(F.col(column))).alias(f"untrimmed_{column}") for column in text_columns],
        )
        .first()
        .asDict()
    )
    actual["customer_order_join_rows"] = customer_order_count

    expected = {
        "row_count": EXPECTED_ROWS,
        "distinct_customer_unique_id": EXPECTED_ROWS,
        "null_customer_unique_id": 0,
        "null_customer_zip_code_prefix": 0,
        "null_customer_city": 0,
        "null_customer_state": 0,
        "null_customer_region": 0,
        "null_etl_load_timestamp": 0,
        "customer_order_join_rows": EXPECTED_CUSTOMER_RECORDS,
        "invalid_zip_code_prefix": 0,
        "invalid_state": 0,
        "invalid_region": 0,
        "uppercase_city": 0,
        "accented_city": 0,
        "latitude_outside_brazil": 0,
        "longitude_outside_brazil": 0,
        "coordinate_pair_mismatch": 0,
        **{f"untrimmed_{column}": 0 for column in text_columns},
    }

    failures = []
    for check, expected_value in expected.items():
        logger.info("%s: check %s expected=%d actual=%d", TARGET_TABLE, check, expected_value, actual[check])
        if actual[check] != expected_value:
            failures.append(f"{check} expected {expected_value}, got {actual[check]}")

    null_coordinate_count = dim_customer.where(latitude.isNull() | longitude.isNull()).count()
    log_level = (
        logging.INFO if null_coordinate_count == EXPECTED_NULL_COORDINATE_ROWS else logging.WARNING
    )
    logger.log(
        log_level,
        "%s: check null_coordinates expected=%d actual=%d (warning only)",
        TARGET_TABLE,
        EXPECTED_NULL_COORDINATE_ROWS,
        null_coordinate_count,
    )

    if failures:
        raise ValueError("; ".join(failures))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Write

# COMMAND ----------

with step("write target table"):
    (
        dim_customer.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != EXPECTED_ROWS:
        raise ValueError(f"written row count expected {EXPECTED_ROWS}, got {written_count}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Deferred fact-order foreign-key check
# MAGIC
# MAGIC Run this check after `fact_orders` has loaded.

# COMMAND ----------

with step("fact_orders foreign-key check"):
    if spark.catalog.tableExists(FACT_ORDERS_TABLE):
        fact_customers = spark.table(FACT_ORDERS_TABLE).select("customer_unique_id")
        orphan_count = fact_customers.join(
            dim_customer.select("customer_unique_id"),
            on="customer_unique_id",
            how="left_anti",
        ).count()
        logger.info("%s: fact_orders foreign-key check expected=0 actual=%d", TARGET_TABLE, orphan_count)
        if orphan_count != 0:
            raise ValueError(f"fact_orders orphan customer_unique_id rows expected 0, got {orphan_count}")
    else:
        logger.info(
            "%s: fact_orders foreign-key check deferred; %s is not loaded",
            TARGET_TABLE,
            FACT_ORDERS_TABLE,
        )
