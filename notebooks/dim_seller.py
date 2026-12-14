# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # dim_seller
# MAGIC
# MAGIC Builds `fde_lab.gold.dim_seller` (one row per `seller_id`, full overwrite, SCD Type 1).
# MAGIC
# MAGIC - Mapping: `docs/sttm/dim_seller.md` (v0.3)
# MAGIC - Sources: `fde_lab.bronze.olist_sellers_dataset`, `fde_lab.bronze.olist_geolocation_dataset` (loaded by `load_bronze_csv`)
# MAGIC - `fde_lab.bronze.olist_order_items_dataset` is read only for the orphan-seller check.
# MAGIC
# MAGIC All data quality checks run **before** the write, so a failed load leaves the existing table unchanged.
# MAGIC The null-coordinate check only logs a warning.

# COMMAND ----------

import logging
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone

from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("dim_seller")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("bronze_schema", "fde_lab.bronze", "Schema with the bronze Olist tables")

BRONZE_SCHEMA = dbutils.widgets.get("bronze_schema").strip()
TARGET_TABLE = "fde_lab.gold.dim_seller"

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
CITY_ABBREVIATIONS = {"sbc": "sao bernardo do campo"}

# Expected values from the STTM data quality checks
EXPECTED_ROWS = 3095
EXPECTED_NULL_COORDINATE_ROWS = 7
EXPECTED_NULL_COORDINATE_PREFIXES = ["02285", "07412", "37708", "71551", "72580", "82040", "91901"]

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
    """Unicode NFKD-normalize, then remove combining marks."""
    if value is None:
        return None
    return "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))


def normalized_city(column):
    """Lowercase, replace the acute accent character with an apostrophe, strip accents."""
    # The replace must run first: NFKD would turn the acute accent character into a space.
    return strip_accents(F.regexp_replace(F.lower(column), "´", "'"))


def most_frequent(rows: DataFrame, column: str) -> DataFrame:
    """Most frequent non-blank value of a column per zip prefix; ties go to the alphabetically first."""
    ranking = Window.partitionBy("zip_code_prefix").orderBy(F.col("candidates").desc(), F.col(column))
    return (
        rows.where(F.col(column) != "")
        .groupBy("zip_code_prefix", column)
        .agg(F.count(F.lit(1)).alias("candidates"))
        .withColumn("rank", F.row_number().over(ranking))
        .where(F.col("rank") == 1)
        .select("zip_code_prefix", column)
    )


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read sources

# COMMAND ----------

with step("read sources"):
    sellers_raw = read_bronze("olist_sellers_dataset")
    geolocation_raw = read_bronze("olist_geolocation_dataset")

    sellers_count = sellers_raw.count()
    geolocation_count = geolocation_raw.count()
    logger.info("%s: read %d seller rows", TARGET_TABLE, sellers_count)
    logger.info("%s: read %d geolocation rows", TARGET_TABLE, geolocation_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean sellers
# MAGIC
# MAGIC City cleaning up to the validity test. The geolocation fallback is applied after the join.

# COMMAND ----------

with step("clean sellers"):
    # Trim, lowercase, split before the first "/", "\" or ",", then normalize. Trim again after the split.
    city_part = F.split(F.lower(trimmed("seller_city")), r"[/\\,]").getItem(0)
    city = F.trim(normalized_city(city_part))

    sellers = sellers_raw.select(
        trimmed("seller_id").alias("seller_id"),
        trimmed("seller_zip_code_prefix").alias("seller_zip_code_prefix"),
        trimmed("seller_city").alias("seller_city_raw"),
        city.alias("city_candidate"),
        F.upper(trimmed("seller_state")).alias("seller_state"),
    ).replace(CITY_ABBREVIATIONS, subset=["city_candidate"])

    is_valid_city = (
        (F.col("city_candidate") != "")
        & ~F.upper("city_candidate").isin(STATE_CODES)
        & ~F.col("city_candidate").rlike(r"[@0-9]")
    )
    sellers = sellers.withColumn("city_from_seller", F.when(is_valid_city, F.col("city_candidate"))).drop(
        "city_candidate"
    )
    logger.info("%s: clean sellers rows in=%d out=%d", TARGET_TABLE, sellers_count, sellers.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Roll up geolocation
# MAGIC
# MAGIC Points outside the Brazil bounding box are removed, then one row per zip prefix is built.

# COMMAND ----------

with step("roll up geolocation"):
    points = geolocation_raw.select(
        trimmed("geolocation_zip_code_prefix").alias("zip_code_prefix"),
        trimmed("geolocation_lat").cast("double").alias("latitude"),
        trimmed("geolocation_lng").cast("double").alias("longitude"),
        F.trim(normalized_city(F.trim("geolocation_city"))).alias("geo_city"),
        F.upper(trimmed("geolocation_state")).alias("geo_state"),
    ).where(F.col("latitude").between(LAT_MIN, LAT_MAX) & F.col("longitude").between(LNG_MIN, LNG_MAX))
    logger.info("%s: bounding box filter rows in=%d out=%d", TARGET_TABLE, geolocation_count, points.count())

    geo = (
        points.groupBy("zip_code_prefix")
        .agg(
            F.median("latitude").alias("seller_latitude"),
            F.median("longitude").alias("seller_longitude"),
        )
        .join(most_frequent(points, "geo_city"), on="zip_code_prefix", how="left")
        .join(most_frequent(points, "geo_state"), on="zip_code_prefix", how="left")
    )
    logger.info("%s: zip prefix rollup rows in=%d out=%d", TARGET_TABLE, points.count(), geo.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Join geolocation and derive columns

# COMMAND ----------

with step("join geolocation"):
    joined = sellers.join(geo, sellers["seller_zip_code_prefix"] == geo["zip_code_prefix"], how="left")
    joined_count = joined.count()
    logger.info("%s: geolocation join rows in=%d out=%d", TARGET_TABLE, sellers_count, joined_count)

with step("derive columns"):
    region = F.lit(None).cast("string")
    for region_name, states in REGION_STATES.items():
        region = F.when(F.col("seller_state").isin(states), F.lit(region_name)).otherwise(region)

    dim_seller = joined.select(
        "seller_id",
        "seller_zip_code_prefix",
        "seller_city_raw",
        F.coalesce("city_from_seller", "geo_city").alias("seller_city"),
        "seller_state",
        region.alias("seller_region"),
        "seller_latitude",
        "seller_longitude",
        F.lit(RUN_TIMESTAMP).cast("timestamp").alias("etl_load_timestamp"),
    )
    logger.info("%s: derive columns rows in=%d out=%d", TARGET_TABLE, joined_count, dim_seller.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks

# COMMAND ----------


def count_if(condition):
    return F.count(F.when(condition, 1))


with step("data quality checks"):
    zip_prefix = F.col("seller_zip_code_prefix")
    state = F.col("seller_state")
    latitude = F.col("seller_latitude")
    longitude = F.col("seller_longitude")
    # AGENTS.md Text output rule: every string column must equal its own trim.
    text_columns = [name for name, data_type in dim_seller.dtypes if data_type == "string"]

    actual = (
        dim_seller.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct("seller_id").alias("distinct_seller_id"),
            count_if(F.col("seller_id").isNull()).alias("null_seller_id"),
            count_if(F.col("seller_city_raw").isNull()).alias("null_seller_city_raw"),
            count_if(zip_prefix.isNull() | ~zip_prefix.rlike(r"^\d{5}$")).alias("invalid_zip_code_prefix"),
            count_if(state.isNull() | ~state.isin(STATE_CODES)).alias("invalid_state"),
            count_if(F.col("seller_region").isNull()).alias("null_region"),
            count_if(~latitude.between(LAT_MIN, LAT_MAX)).alias("latitude_outside_brazil"),
            count_if(~longitude.between(LNG_MIN, LNG_MAX)).alias("longitude_outside_brazil"),
            count_if(latitude.isNull() != longitude.isNull()).alias("coordinate_pair_mismatch"),
            count_if(F.col("seller_city").rlike(r"[@/\\,0-9]")).alias("invalid_city_characters"),
            *[count_if(F.col(c) != F.trim(F.col(c))).alias(f"untrimmed_{c}") for c in text_columns],
        )
        .first()
        .asDict()
    )

    order_items = read_bronze("olist_order_items_dataset").select(trimmed("seller_id").alias("seller_id"))
    order_items_count = order_items.count()
    actual["orphan_order_items"] = order_items.join(dim_seller, on="seller_id", how="left_anti").count()
    logger.info(
        "%s: orphan check rows in=%d out=%d", TARGET_TABLE, order_items_count, actual["orphan_order_items"]
    )

    expected = {
        "row_count": EXPECTED_ROWS,
        "distinct_seller_id": EXPECTED_ROWS,
        "null_seller_id": 0,
        "null_seller_city_raw": 0,
        "invalid_zip_code_prefix": 0,
        "invalid_state": 0,
        "null_region": 0,
        "latitude_outside_brazil": 0,
        "longitude_outside_brazil": 0,
        "coordinate_pair_mismatch": 0,
        "invalid_city_characters": 0,
        **{f"untrimmed_{c}": 0 for c in text_columns},
        "orphan_order_items": 0,
    }

    failures = []
    for check, expected_value in expected.items():
        logger.info("%s: check %s expected=%d actual=%d", TARGET_TABLE, check, expected_value, actual[check])
        if actual[check] != expected_value:
            failures.append(f"{check} expected {expected_value}, got {actual[check]}")

    # Warning only: null coordinates do not fail the load. Logged before any failure is raised.
    null_coordinate_prefixes = sorted(
        row["seller_zip_code_prefix"]
        for row in dim_seller.where(latitude.isNull() | longitude.isNull()).select(zip_prefix).collect()
    )
    log_level = (
        logging.INFO if null_coordinate_prefixes == EXPECTED_NULL_COORDINATE_PREFIXES else logging.WARNING
    )
    logger.log(
        log_level,
        "%s: check null_coordinates expected=%d %s actual=%d %s",
        TARGET_TABLE,
        EXPECTED_NULL_COORDINATE_ROWS,
        EXPECTED_NULL_COORDINATE_PREFIXES,
        len(null_coordinate_prefixes),
        null_coordinate_prefixes,
    )

    if failures:
        raise ValueError("; ".join(failures))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Write

# COMMAND ----------

with step("write target table"):
    (
        dim_seller.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != EXPECTED_ROWS:
        raise ValueError(f"written row count expected {EXPECTED_ROWS}, got {written_count}")
