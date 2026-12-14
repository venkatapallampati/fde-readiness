# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # dim_product
# MAGIC
# MAGIC Builds `fde_lab.gold.dim_product` (one row per `product_id`, full overwrite, SCD Type 1).
# MAGIC
# MAGIC - Mapping: `docs/sttm/dim_product.md` (v0.2)
# MAGIC - Sources: `fde_lab.bronze.olist_products_dataset`, `fde_lab.bronze.product_category_name_translation` (loaded by `load_bronze_csv`)
# MAGIC - `fde_lab.bronze.olist_order_items_dataset` is read only for the orphan-product check.
# MAGIC
# MAGIC All data quality checks run **before** the write, so a failed load leaves the existing table unchanged.

# COMMAND ----------

import logging
from contextlib import contextmanager
from datetime import datetime, timezone

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("dim_product")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("bronze_schema", "fde_lab.bronze", "Schema with the bronze Olist tables")

BRONZE_SCHEMA = dbutils.widgets.get("bronze_schema").strip()
TARGET_TABLE = "fde_lab.gold.dim_product"
UNKNOWN = "unknown"

# Expected values from the STTM data quality checks
EXPECTED_ROWS = 32951
EXPECTED_DISTINCT_CATEGORIES = 74
EXPECTED_NO_CATEGORY_ROWS = 610
EXPECTED_SAME_NAME_ROWS = 2668
EXPECTED_NULL_WEIGHT_ROWS = 6
EXPECTED_NULL_DIMENSION_ROWS = 2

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


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read sources

# COMMAND ----------

with step("read sources"):
    products_raw = read_bronze("olist_products_dataset")
    translation_raw = read_bronze("product_category_name_translation")

    products_count = products_raw.count()
    translation_count = translation_raw.count()
    logger.info("%s: read %d product rows", TARGET_TABLE, products_count)
    logger.info("%s: read %d category translation rows", TARGET_TABLE, translation_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean products

# COMMAND ----------

with step("clean products"):
    weight_g = to_int("product_weight_g")

    products = products_raw.select(
        trimmed("product_id").alias("product_id"),
        trimmed("product_category_name").alias("product_category_name"),
        # The source headers are misspelled ("lenght").
        to_int("product_name_lenght").alias("product_name_length"),
        to_int("product_description_lenght").alias("product_description_length"),
        to_int("product_photos_qty").alias("product_photos_qty"),
        F.when(weight_g != 0, weight_g).alias("product_weight_g"),
        to_int("product_length_cm").alias("product_length_cm"),
        to_int("product_height_cm").alias("product_height_cm"),
        to_int("product_width_cm").alias("product_width_cm"),
    )
    logger.info("%s: clean products rows in=%d out=%d", TARGET_TABLE, products_count, products.count())

    translation = translation_raw.select(
        trimmed("product_category_name").alias("product_category_name"),
        trimmed("product_category_name_english").alias("product_category_name_english"),
    )
    logger.info("%s: clean translation rows in=%d out=%d", TARGET_TABLE, translation_count, translation.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Join translation and derive columns
# MAGIC
# MAGIC The join uses the trimmed source category, before the `unknown` default is applied.

# COMMAND ----------

with step("join category translation"):
    joined = products.join(translation, on="product_category_name", how="left")
    joined_count = joined.count()
    logger.info("%s: translation join rows in=%d out=%d", TARGET_TABLE, products_count, joined_count)

with step("derive columns"):
    dim_product = joined.select(
        F.col("product_id"),
        F.coalesce("product_category_name", F.lit(UNKNOWN)).alias("product_category_name"),
        # A null source category never matches the join, so it falls through to 'unknown'.
        F.coalesce("product_category_name_english", "product_category_name", F.lit(UNKNOWN)).alias(
            "product_category_name_english"
        ),
        "product_name_length",
        "product_description_length",
        "product_photos_qty",
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
        (F.col("product_length_cm") * F.col("product_height_cm") * F.col("product_width_cm"))
        .cast("int")
        .alias("product_volume_cm3"),
        F.lit(RUN_TIMESTAMP).cast("timestamp").alias("etl_load_timestamp"),
    )
    logger.info("%s: derive columns rows in=%d out=%d", TARGET_TABLE, joined_count, dim_product.count())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks

# COMMAND ----------


def count_if(condition):
    return F.count(F.when(condition, 1))


with step("data quality checks"):
    category = F.col("product_category_name")
    category_english = F.col("product_category_name_english")
    measure_columns = [
        "product_weight_g",
        "product_length_cm",
        "product_height_cm",
        "product_width_cm",
        "product_volume_cm3",
    ]
    attribute_columns = ["product_name_length", "product_description_length", "product_photos_qty"]
    # AGENTS.md Text output rule: every string column must equal its own trim.
    text_columns = [name for name, data_type in dim_product.dtypes if data_type == "string"]

    actual = (
        dim_product.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct("product_id").alias("distinct_product_id"),
            count_if(F.col("product_id").isNull()).alias("null_product_id"),
            count_if(category.isNull()).alias("null_category"),
            count_if(category_english.isNull()).alias("null_category_english"),
            F.countDistinct(category).alias("distinct_category"),
            F.countDistinct(category_english).alias("distinct_category_english"),
            count_if((category == UNKNOWN) & (category_english == UNKNOWN)).alias("unknown_in_both"),
            count_if((category == UNKNOWN) | (category_english == UNKNOWN)).alias("unknown_in_either"),
            count_if(category_english == category).alias("same_category_name"),
            *[count_if(F.col(c).isNull()).alias(f"null_{c}") for c in attribute_columns + measure_columns],
            *[count_if(F.col(c) <= 0).alias(f"not_positive_{c}") for c in measure_columns],
            *[count_if(F.col(c) != F.trim(F.col(c))).alias(f"untrimmed_{c}") for c in text_columns],
        )
        .first()
        .asDict()
    )

    order_items = read_bronze("olist_order_items_dataset").select(trimmed("product_id").alias("product_id"))
    order_items_count = order_items.count()
    actual["orphan_order_items"] = order_items.join(dim_product, on="product_id", how="left_anti").count()
    logger.info(
        "%s: orphan check rows in=%d out=%d", TARGET_TABLE, order_items_count, actual["orphan_order_items"]
    )

    expected = {
        "row_count": EXPECTED_ROWS,
        "distinct_product_id": EXPECTED_ROWS,
        "null_product_id": 0,
        "null_category": 0,
        "null_category_english": 0,
        "distinct_category": EXPECTED_DISTINCT_CATEGORIES,
        "distinct_category_english": EXPECTED_DISTINCT_CATEGORIES,
        "unknown_in_both": EXPECTED_NO_CATEGORY_ROWS,
        "unknown_in_either": EXPECTED_NO_CATEGORY_ROWS,
        "same_category_name": EXPECTED_SAME_NAME_ROWS,
        **{f"null_{c}": EXPECTED_NO_CATEGORY_ROWS for c in attribute_columns},
        "null_product_weight_g": EXPECTED_NULL_WEIGHT_ROWS,
        **{f"null_{c}": EXPECTED_NULL_DIMENSION_ROWS for c in measure_columns if c != "product_weight_g"},
        **{f"not_positive_{c}": 0 for c in measure_columns},
        **{f"untrimmed_{c}": 0 for c in text_columns},
        "orphan_order_items": 0,
    }

    failures = []
    for check, expected_value in expected.items():
        logger.info("%s: check %s expected=%d actual=%d", TARGET_TABLE, check, expected_value, actual[check])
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
        dim_product.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != EXPECTED_ROWS:
        raise ValueError(f"written row count expected {EXPECTED_ROWS}, got {written_count}")