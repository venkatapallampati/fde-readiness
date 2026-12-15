# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # fact_reviews
# MAGIC
# MAGIC Builds `fde_lab.gold.fact_reviews` (one row per `review_id` and `order_id`, full overwrite, SCD Type 1).
# MAGIC
# MAGIC - Mapping: `docs/sttm/fact_reviews.md` (v0.2)
# MAGIC - Source: `fde_lab.bronze.olist_order_reviews_dataset`
# MAGIC - `fde_lab.gold.fact_orders` is checked before the write; it must be loaded first.
# MAGIC
# MAGIC All data quality checks run **before** the write, so a failed load leaves the existing table unchanged.

# COMMAND ----------

import logging
from contextlib import contextmanager
from datetime import datetime, timezone

from pyspark.sql import DataFrame
from pyspark.sql import Window
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("fact_reviews")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("bronze_schema", "fde_lab.bronze", "Schema with the bronze Olist tables")

BRONZE_SCHEMA = dbutils.widgets.get("bronze_schema").strip()
TARGET_TABLE = "fde_lab.gold.fact_reviews"
FACT_ORDERS_TABLE = "fde_lab.gold.fact_orders"
TIMESTAMP_FORMAT = "yyyy-MM-dd HH:mm:ss"
WHITESPACE_AT_EDGES = r"^\s+|\s+$"
RUN_TIMESTAMP = datetime.now(timezone.utc)

# Expected values from the STTM data quality checks
EXPECTED_ROWS = 99224
EXPECTED_DISTINCT_ORDERS = 98673
EXPECTED_POSITIVE_REVIEWS = 76470
EXPECTED_NEUTRAL_REVIEWS = 8179
EXPECTED_NEGATIVE_REVIEWS = 14575
EXPECTED_NULL_COMMENT_TITLES = 87658
EXPECTED_NULL_COMMENT_MESSAGES = 58274
EXPECTED_COMMENTED_ROWS = 40950
EXPECTED_LATEST_REVIEWS = 98673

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
    """Read a bronze table and drop the ETL audit columns."""
    return spark.table(f"{BRONZE_SCHEMA}.{name}").drop("etl_source_file", "etl_load_timestamp")


def trimmed_whitespace(column: str):
    return F.regexp_replace(F.col(column), WHITESPACE_AT_EDGES, "")


def cleaned(column: str):
    """Strip edge whitespace (including tabs and line breaks); blank becomes null."""
    value = trimmed_whitespace(column)
    return F.when(value != "", value)


def count_if(condition):
    return F.count(F.when(condition, 1))


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read source

# COMMAND ----------

with step("read source"):
    reviews_raw = read_bronze("olist_order_reviews_dataset")
    source_count = reviews_raw.count()
    logger.info("%s: read source rows in=%d out=%d", TARGET_TABLE, source_count, source_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Clean source fields

# COMMAND ----------

with step("clean source fields"):
    reviews_clean = reviews_raw.select(
        cleaned("review_id").alias("review_id"),
        cleaned("order_id").alias("order_id"),
        cleaned("review_score").cast("int").alias("review_score"),
        cleaned("review_comment_title").alias("review_comment_title"),
        cleaned("review_comment_message").alias("review_comment_message"),
        F.to_date(F.to_timestamp(cleaned("review_creation_date"), TIMESTAMP_FORMAT)).alias("review_creation_date"),
        F.to_timestamp(cleaned("review_answer_timestamp"), TIMESTAMP_FORMAT).alias("review_answer_timestamp"),
    )
    clean_count = reviews_clean.count()
    logger.info("%s: clean source rows in=%d out=%d", TARGET_TABLE, source_count, clean_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Derive review fields

# COMMAND ----------

with step("derive review fields"):
    sentiment = (
        F.when(F.col("review_score").isin(4, 5), F.lit("positive"))
        .when(F.col("review_score") == 3, F.lit("neutral"))
        .when(F.col("review_score").isin(1, 2), F.lit("negative"))
    )
    latest_review_window = Window.partitionBy("order_id").orderBy(
        F.col("review_answer_timestamp").desc(),
        F.col("review_id").desc(),
    )

    reviews_ranked = (
        reviews_clean.withColumn("review_sentiment", sentiment)
        .withColumn("is_commented", F.col("review_comment_message").isNotNull())
        .withColumn(
            "is_latest_for_order",
            (F.row_number().over(latest_review_window) == 1),
        )
    )
    fact_reviews = reviews_ranked.select(
        "review_id",
        "order_id",
        "review_score",
        "review_sentiment",
        "review_comment_title",
        "review_comment_message",
        "is_commented",
        "review_creation_date",
        "review_answer_timestamp",
        "is_latest_for_order",
        F.lit(RUN_TIMESTAMP).cast("timestamp").alias("etl_load_timestamp"),
    )
    derived_count = fact_reviews.count()
    logger.info("%s: derive rows in=%d out=%d", TARGET_TABLE, clean_count, derived_count)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Data quality checks

# COMMAND ----------

with step("data quality checks"):
    string_columns = [name for name, data_type in fact_reviews.dtypes if data_type == "string"]
    required_columns = [
        "review_id",
        "order_id",
        "review_score",
        "review_sentiment",
        "is_commented",
        "review_creation_date",
        "review_answer_timestamp",
        "is_latest_for_order",
        "etl_load_timestamp",
    ]

    actual = (
        fact_reviews.agg(
            F.count(F.lit(1)).alias("row_count"),
            F.countDistinct("order_id").alias("distinct_orders"),
            *[count_if(F.col(column).isNull()).alias(f"null_{column}") for column in required_columns],
            count_if(~F.col("review_score").between(1, 5)).alias("out_of_range_scores"),
            count_if(F.col("review_sentiment") == "positive").alias("positive_reviews"),
            count_if(F.col("review_sentiment") == "neutral").alias("neutral_reviews"),
            count_if(F.col("review_sentiment") == "negative").alias("negative_reviews"),
            count_if(F.col("review_comment_title").isNull()).alias("null_comment_titles"),
            count_if(F.col("review_comment_message").isNull()).alias("null_comment_messages"),
            count_if(F.col("is_commented")).alias("commented_rows"),
            count_if(F.col("is_latest_for_order")).alias("latest_reviews"),
            *[
                count_if(
                    (F.col(column) != F.trim(F.col(column)))
                    | (F.col(column) != F.regexp_replace(F.col(column), WHITESPACE_AT_EDGES, ""))
                ).alias(f"untrimmed_{column}")
                for column in string_columns
            ],
        )
        .first()
        .asDict()
    )

    actual["duplicate_key_groups"] = (
        fact_reviews.groupBy("review_id", "order_id")
        .count()
        .where(F.col("count") > 1)
        .count()
    )

    # fact_orders loads before fact_reviews; fail rather than defer these upstream checks.
    if not spark.catalog.tableExists(FACT_ORDERS_TABLE):
        raise ValueError(f"{FACT_ORDERS_TABLE} must be loaded before {TARGET_TABLE}")

    fact_order_keys = spark.table(FACT_ORDERS_TABLE).select("order_id").dropDuplicates()
    actual["orphan_review_orders"] = (
        fact_reviews.select("order_id").dropDuplicates()
        .join(fact_order_keys, on="order_id", how="left_anti")
        .count()
    )

    latest_review_scores = fact_reviews.where(F.col("is_latest_for_order")).select(
        "order_id", "review_score"
    )
    order_review_scores = spark.table(FACT_ORDERS_TABLE).select(
        "order_id", F.col("review_score").alias("fact_order_review_score")
    )
    actual["latest_review_score_mismatches"] = (
        latest_review_scores.join(order_review_scores, on="order_id", how="left")
        .where(~F.col("review_score").eqNullSafe(F.col("fact_order_review_score")))
        .count()
    )

    logger.info("%s: DQ checks rows in=%d out=%d", TARGET_TABLE, derived_count, derived_count)
    logger.info(
        "%s: order foreign-key check rows in=%d out=%d",
        TARGET_TABLE,
        derived_count,
        actual["orphan_review_orders"],
    )
    logger.info(
        "%s: latest score match check rows in=%d out=%d",
        TARGET_TABLE,
        actual["latest_reviews"],
        actual["latest_review_score_mismatches"],
    )

    expected = {
        "row_count": EXPECTED_ROWS,
        "distinct_orders": EXPECTED_DISTINCT_ORDERS,
        "duplicate_key_groups": 0,
        "null_review_id": 0,
        "null_order_id": 0,
        "null_review_score": 0,
        "out_of_range_scores": 0,
        "null_review_sentiment": 0,
        "null_is_commented": 0,
        "null_review_creation_date": 0,
        "null_review_answer_timestamp": 0,
        "null_is_latest_for_order": 0,
        "null_etl_load_timestamp": 0,
        "positive_reviews": EXPECTED_POSITIVE_REVIEWS,
        "neutral_reviews": EXPECTED_NEUTRAL_REVIEWS,
        "negative_reviews": EXPECTED_NEGATIVE_REVIEWS,
        "null_comment_titles": EXPECTED_NULL_COMMENT_TITLES,
        "null_comment_messages": EXPECTED_NULL_COMMENT_MESSAGES,
        "commented_rows": EXPECTED_COMMENTED_ROWS,
        "latest_reviews": EXPECTED_LATEST_REVIEWS,
        **{f"untrimmed_{column}": 0 for column in string_columns},
        "orphan_review_orders": 0,
        "latest_review_score_mismatches": 0,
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
        fact_reviews.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, actual["row_count"], written_count)
    if written_count != EXPECTED_ROWS:
        raise ValueError(f"written row count expected {EXPECTED_ROWS}, got {written_count}")
