{
 "cells": [
  {
   "cell_type": "code",
   "execution_count": 0,
   "metadata": {
    "application/vnd.databricks.v1+cell": {
     "cellMetadata": {},
     "inputWidgets": {},
     "nuid": "e42dee5c-7615-4433-94fc-19950be2008f",
     "showTitle": false,
     "tableResultSettingsMap": {},
     "title": ""
    }
   },
   "outputs": [],
   "source": [
    "import logging\n",
    "\n",
    "logging.basicConfig(format=\"%(asctime)s %(levelname)s: %(message)s\", force=True)\n",
    "logger = logging.getLogger(\"run_all_bronze_loads\")\n",
    "logger.setLevel(logging.INFO)\n",
    "\n",
    "NOTEBOOK = "./load_bronze_csv",
    "FILES = [\n",
    "    \"olist_customers_dataset.csv\",\n",
    "    \"olist_geolocation_dataset.csv\",\n",
    "    \"olist_order_items_dataset.csv\",\n",
    "    \"olist_order_payments_dataset.csv\",\n",
    "    \"olist_order_reviews_dataset.csv\",\n",
    "    \"olist_orders_dataset.csv\",\n",
    "    \"olist_products_dataset.csv\",\n",
    "    \"olist_sellers_dataset.csv\",\n",
    "    \"product_category_name_translation.csv\",\n",
    "]\n",
    "\n",
    "results = {}\n",
    "for file_name in FILES:\n",
    "    logger.info(\"running load_bronze_csv for %s\", file_name)\n",
    "    results[file_name] = dbutils.notebook.run(NOTEBOOK, 600, {\"file_name\": file_name})\n",
    "    logger.info(\"%s -> %s rows\", file_name, results[file_name])\n",
    "\n",
    "print(results)\n"
   ]
  },
  {
   "cell_type": "code",
   "execution_count": 0,
   "metadata": {
    "application/vnd.databricks.v1+cell": {
     "cellMetadata": {
      "byteLimit": 2048000,
      "implicitDf": true,
      "rowLimit": 10000
     },
     "inputWidgets": {},
     "nuid": "beb43b8b-dc96-42f7-ab03-9a709a2e72ee",
     "showTitle": false,
     "tableResultSettingsMap": {},
     "title": ""
    }
   },
   "outputs": [],
   "source": [
    "%sql\n",
    "SELECT 'customers' AS t, count(*) AS n, 99441 AS expected FROM fde_lab.bronze.olist_customers_dataset\n",
    "UNION ALL SELECT 'geolocation', count(*), 1000163 FROM fde_lab.bronze.olist_geolocation_dataset\n",
    "UNION ALL SELECT 'order_items', count(*), 112650 FROM fde_lab.bronze.olist_order_items_dataset\n",
    "UNION ALL SELECT 'payments', count(*), 103886 FROM fde_lab.bronze.olist_order_payments_dataset\n",
    "UNION ALL SELECT 'reviews', count(*), 99224 FROM fde_lab.bronze.olist_order_reviews_dataset\n",
    "UNION ALL SELECT 'orders', count(*), 99441 FROM fde_lab.bronze.olist_orders_dataset\n",
    "UNION ALL SELECT 'products', count(*), 32951 FROM fde_lab.bronze.olist_products_dataset\n",
    "UNION ALL SELECT 'sellers', count(*), 3095 FROM fde_lab.bronze.olist_sellers_dataset\n",
    "UNION ALL SELECT 'translation', count(*), 71 FROM fde_lab.bronze.product_category_name_translation;"
   ]
  }
 ],
 "metadata": {
  "application/vnd.databricks.v1+notebook": {
   "computePreferences": null,
   "dashboards": [],
   "environmentMetadata": {
    "base_environment": "",
    "environment_version": "6"
   },
   "inputWidgetPreferences": null,
   "language": "python",
   "notebookMetadata": {
    "mostRecentlyExecutedCommandWithImplicitDF": {
     "commandId": 6173429063099207,
     "dataframes": [
      "_sqldf"
     ]
    },
    "pythonIndentUnit": 4
   },
   "notebookName": "New Notebook 2026-12-13 15:19:01",
   "widgets": {}
  },
  "language_info": {
   "name": "python"
  }
 },
 "nbformat": 4,
 "nbformat_minor": 0
}
