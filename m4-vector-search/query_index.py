# COMMAND ----------
%pip install databricks-vectorsearch
dbutils.library.restartPython()

# COMMAND ----------

from databricks.vector_search.client import VectorSearchClient

idx = VectorSearchClient().get_index(endpoint_name="fde-vs", index_name="fde_lab.docs.doc_chunks_index")
questions = [
    "How is on-time delivery defined?",
    "What is the grain of fact_order_items?",
    "How are duplicate zip codes in geolocation handled?",
    "Which column gives a customer's region?",
    "What data quality checks run on fact_reviews?",
]
for q in questions:
    res = idx.similarity_search(query_text=q, columns=["chunk_id", "section"], num_results=3)
    print(f"\n{q}")
    for chunk_id, section, score in res["result"]["data_array"]:
        print(f"  {score:.4f}  {chunk_id:<24} {section}")