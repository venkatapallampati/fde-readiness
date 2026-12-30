# Databricks notebook source
# MAGIC %md
# MAGIC # Load all bronze tables
# MAGIC
# MAGIC Runs `load_bronze_csv` once for each of the 9 Olist CSV files, then compares the row counts with the source files.

# COMMAND ----------

import logging

logging.basicConfig(format="%(asctime)s %(levelname)s: %(message)s", force=True)
logger = logging.getLogger("run_all_bronze_loads")
logger.setLevel(logging.INFO)

NOTEBOOK = "./load_bronze_csv"
FILES = [
    "olist_customers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
]

results = {}
for file_name in FILES:
    logger.info("running load_bronze_csv for %s", file_name)
    results[file_name] = dbutils.notebook.run(NOTEBOOK, 600, {"file_name": file_name})
    logger.info("%s -> %s rows", file_name, results[file_name])

print(results)

# COMMAND ----------

# MAGIC %sql
# MAGIC SELECT 'customers' AS t, count(*) AS n, 99441 AS expected FROM fde_lab.bronze.olist_customers_dataset
# MAGIC UNION ALL SELECT 'geolocation', count(*), 1000163 FROM fde_lab.bronze.olist_geolocation_dataset
# MAGIC UNION ALL SELECT 'order_items', count(*), 112650 FROM fde_lab.bronze.olist_order_items_dataset
# MAGIC UNION ALL SELECT 'payments', count(*), 103886 FROM fde_lab.bronze.olist_order_payments_dataset
# MAGIC UNION ALL SELECT 'reviews', count(*), 99224 FROM fde_lab.bronze.olist_order_reviews_dataset
# MAGIC UNION ALL SELECT 'orders', count(*), 99441 FROM fde_lab.bronze.olist_orders_dataset
# MAGIC UNION ALL SELECT 'products', count(*), 32951 FROM fde_lab.bronze.olist_products_dataset
# MAGIC UNION ALL SELECT 'sellers', count(*), 3095 FROM fde_lab.bronze.olist_sellers_dataset
# MAGIC UNION ALL SELECT 'translation', count(*), 71 FROM fde_lab.bronze.product_category_name_translation;
