# Databricks notebook source
# MAGIC %md
# MAGIC # direct_access_index
# MAGIC
# MAGIC Assignment 4.4: a Direct Vector Access index over the same 85 chunks as the Delta Sync index
# MAGIC `fde_lab.docs.doc_chunks_index`, loaded with the vectors that index saved. Run one cell at a time.
# MAGIC
# MAGIC - Index: `fde_lab.docs.doc_chunks_direct` on endpoint `fde-vs`, 1,024 dimensions (Qwen3 embeddings).
# MAGIC - The index has no source table: rows are pushed with `upsert()` and removed with `delete()`.
# MAGIC - Queries must be sent as vectors; the last cell compares that with the Delta Sync index's `query_text`.

# COMMAND ----------

# MAGIC %pip install databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import time

from databricks.ai_search.client import VectorSearchClient
from mlflow.deployments import get_deploy_client

ENDPOINT = "fde-vs"
DIRECT_INDEX = "fde_lab.docs.doc_chunks_direct"
SYNC_INDEX = "fde_lab.docs.doc_chunks_index"
EMBEDDING_MODEL = "databricks-qwen3-embedding-0-6b"

vsc = VectorSearchClient(disable_notice=True)


def embed(text: str):
    """Embed one text with the same model the Delta Sync index uses."""
    response = get_deploy_client("databricks").predict(endpoint=EMBEDDING_MODEL, inputs={"input": [text]})
    return response["data"][0]["embedding"]


def top(results, keep=1):
    """chunk_id (plus the next `keep - 1` columns) and score for each result row."""
    return [(*row[:keep], round(row[-1], 4)) for row in results["result"]["data_array"]]

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Create the index (run once)

# COMMAND ----------

vsc.create_direct_access_index(
    endpoint_name=ENDPOINT,
    index_name=DIRECT_INDEX,
    primary_key="chunk_id",
    embedding_dimension=1024,
    embedding_vector_column="embedding",
    schema={"chunk_id": "string", "doc_category": "string", "content": "string", "embedding": "array<float>"},
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Load the 85 chunks

# COMMAND ----------

idx_d = vsc.get_index(endpoint_name=ENDPOINT, index_name=DIRECT_INDEX)
print(idx_d.describe().get("status"))  # wait for ready: True before upserting

rows = [
    row.asDict()
    for row in spark.sql(
        """
        SELECT chunk_id, doc_category, content, CAST(__db_content_vector AS ARRAY<FLOAT>) AS embedding
        FROM fde_lab.docs.doc_chunks_index_writeback_table
        """
    ).collect()
]
start = time.time()
for i in range(0, len(rows), 25):  # batches keep each request small
    print(idx_d.upsert(rows[i:i + 25]))
print(f"upserted {len(rows)} rows in {time.time() - start:.1f}s")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Query by vector

# COMMAND ----------

question = "How is on-time delivery defined?"
print(top(idx_d.similarity_search(query_vector=embed(question), columns=["chunk_id", "doc_category"], num_results=3), keep=2))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Freshness: upsert and delete a probe (compare with `sync()` in 4.2)

# COMMAND ----------

probe = "freshness_probe — Test\nThe code word for the vector search freshness test is AMBER-FALCON-42."
probe_question = embed("What is the freshness test code word?")


def probe_found():
    results = idx_d.similarity_search(query_vector=probe_question, columns=["chunk_id"], num_results=3)
    return any(row[0] == "freshness_probe::01" for row in results["result"]["data_array"])


start = time.time()
idx_d.upsert([{"chunk_id": "freshness_probe::01", "doc_category": "test", "content": probe, "embedding": embed(probe)}])
while not probe_found():
    time.sleep(1)
print(f"insert searchable after {time.time() - start:.1f}s")

start = time.time()
idx_d.delete(["freshness_probe::01"])
while probe_found():
    time.sleep(1)
print(f"delete gone after {time.time() - start:.1f}s")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Same question three ways against the Delta Sync index

# COMMAND ----------

idx_s = vsc.get_index(endpoint_name=ENDPOINT, index_name=SYNC_INDEX)
instruction = "Instruct: Given a question, retrieve documentation passages that answer it\nQuery: "
print("text  :", top(idx_s.similarity_search(query_text=question, columns=["chunk_id"], num_results=3)))
print("vector:", top(idx_s.similarity_search(query_vector=embed(question), columns=["chunk_id"], num_results=3)))
print("instr :", top(idx_s.similarity_search(query_vector=embed(instruction + question), columns=["chunk_id"], num_results=3)))
