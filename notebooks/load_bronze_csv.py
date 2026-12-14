# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "6"
# ///
# MAGIC %md
# MAGIC # load_bronze_csv
# MAGIC
# MAGIC Loads one CSV from a volume into a bronze Delta table (full overwrite).
# MAGIC
# MAGIC | Widget | Required | Default |
# MAGIC |---|---|---|
# MAGIC | `source_path` | yes | `/Volumes/fde_lab/bronze/olist` |
# MAGIC | `file_name` | yes | none, for example `olist_orders_dataset.csv` |
# MAGIC | `target_table` | no | `fde_lab.bronze.<file name without .csv>` |
# MAGIC
# MAGIC Bronze keeps the source data as it is: every column is a string (so zip prefixes keep leading zeros)
# MAGIC and source spellings such as `lenght` are unchanged. Two columns are added:
# MAGIC `etl_source_file` and `etl_load_timestamp`.
# MAGIC
# MAGIC From another notebook:
# MAGIC `dbutils.notebook.run("load_bronze_csv", 600, {"file_name": "olist_orders_dataset.csv"})`

# COMMAND ----------

import logging
import re
from contextlib import contextmanager
from datetime import datetime, timezone

from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("load_bronze_csv")
logger.setLevel(logging.INFO)

# COMMAND ----------

dbutils.widgets.text("source_path", "/Volumes/fde_lab/bronze/olist", "Volume folder with the CSVs")
dbutils.widgets.text("file_name", "", "CSV file name")
dbutils.widgets.text("target_table", "", "Target table (blank = derive from file name)")

SOURCE_PATH = dbutils.widgets.get("source_path").strip().rstrip("/")
FILE_NAME = dbutils.widgets.get("file_name").strip()

if not FILE_NAME.lower().endswith(".csv"):
    raise ValueError(f"widget 'file_name' must name a .csv file, got '{FILE_NAME}'")

TABLE_NAME = re.sub(r"[^a-z0-9_]+", "_", FILE_NAME[: -len(".csv")].lower())
TARGET_TABLE = dbutils.widgets.get("target_table").strip() or f"fde_lab.bronze.{TABLE_NAME}"
FILE_PATH = f"{SOURCE_PATH}/{FILE_NAME}"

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


def clean_column_name(name: str) -> str:
    """Drop a byte-order mark and quotes, then convert to snake_case."""
    name = name.replace("﻿", "").strip().strip('"')
    return re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_")


# COMMAND ----------

# MAGIC %md
# MAGIC ## Read CSV

# COMMAND ----------

with step("read csv"):
    raw = (
        spark.read.option("header", True)
        .option("inferSchema", False)
        .option("encoding", "UTF-8")
        .option("quote", '"')
        .option("escape", '"')
        # Review comments contain line breaks inside quoted fields.
        .option("multiLine", True)
        # A malformed row fails the load instead of being silently altered.
        .option("mode", "FAILFAST")
        .csv(FILE_PATH)
    )

    column_names = [clean_column_name(column) for column in raw.columns]
    if not all(column_names) or len(set(column_names)) != len(column_names):
        raise ValueError(f"headers give blank or duplicate column names: {raw.columns}")

    bronze = raw.select(
        *[F.col(f"`{source}`").alias(target) for source, target in zip(raw.columns, column_names)],
        F.col("_metadata.file_path").alias("etl_source_file"),
        F.lit(RUN_TIMESTAMP).cast("timestamp").alias("etl_load_timestamp"),
    )

    source_count = bronze.count()
    logger.info("%s: read %d rows from %s", TARGET_TABLE, source_count, FILE_PATH)

    # An empty file must not wipe an existing table.
    if source_count == 0:
        raise ValueError(f"no data rows in {FILE_PATH}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Write Delta table

# COMMAND ----------

with step("write target table"):
    (
        bronze.write.format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .saveAsTable(TARGET_TABLE)
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, source_count, written_count)
    if written_count != source_count:
        raise ValueError(f"written row count expected {source_count}, got {written_count}")

# COMMAND ----------

dbutils.notebook.exit(str(written_count))