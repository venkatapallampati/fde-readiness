# Databricks notebook source
# MAGIC %md
# MAGIC # top_k_tuning
# MAGIC
# MAGIC Assignment 4.5: the same questions at `top_k` 15 and 8 against the Delta Sync index
# MAGIC `fde_lab.docs.doc_chunks_index`. The ranking does not depend on `top_k`, so one call at 15 also
# MAGIC shows what 3 and 8 return (its first rows).

# COMMAND ----------

# MAGIC %pip install databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

from databricks.ai_search.client import VectorSearchClient

idx = VectorSearchClient(disable_notice=True).get_index(
    endpoint_name="fde-vs", index_name="fde_lab.docs.doc_chunks_index"
)
questions = [
    "How is on-time delivery defined?",  # answer spread over several docs
    "What is the grain of fact_order_items?",  # one chunk answers it
]

for top_k in (15, 8):
    print(f"\n===== top_k={top_k} =====")
    for question in questions:
        results = idx.similarity_search(query_text=question, columns=["chunk_id", "section"], num_results=top_k)
        print(f"\n{question}")
        for rank, (chunk_id, section, score) in enumerate(results["result"]["data_array"], start=1):
            print(f"{rank:>3}  {score:.4f}  {chunk_id:<24} {section}")
