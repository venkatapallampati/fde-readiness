# Databricks notebook source
# MAGIC %md
# MAGIC # filtered_retrieval
# MAGIC
# MAGIC Assignment 3.3: the 3.1 questions answered with and without a metadata filter on retrieval.
# MAGIC
# MAGIC - `doc_category` (`sttm`, `model`, `profile`) filters by document type, `source_doc` by single documents.
# MAGIC - Same index, prompt (v3), chat model and `top_k=8` as 3.1, from `rag_pipeline`. Only the filter changes.
# MAGIC - The filters are chosen by hand for each question. The last case uses a wrong one on purpose: the answer is
# MAGIC   filtered out, so the only right reply is the refusal.

# COMMAND ----------

# MAGIC %pip install databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./rag_pipeline

# COMMAND ----------

# MAGIC %md
# MAGIC ## Cases
# MAGIC
# MAGIC `expected` lists the chunks that state the answer. With a filter, only the expected chunks it lets through can be found.

# COMMAND ----------

CASES = [
    {
        "question": "How is on-time delivery defined?",
        "expected": {"gold_model::03::1", "fact_orders::02::4", "fact_orders::04::1"},
        "filters": [None, {"doc_category": "model"}, {"doc_category": "sttm"}],
    },
    {
        "question": "What is the grain of fact_order_items?",
        "expected": {"gold_model::09", "fact_order_items::03"},
        "filters": [None, {"doc_category": "model"}, {"source_doc": ["gold_model", "fact_order_items"]}],
    },
    {
        "question": "How are duplicate zip codes in geolocation handled?",
        "expected": {"data_profile::11", "data_profile::03::2", "dim_customer::04::1"},
        "filters": [None, {"doc_category": "profile"}],
    },
    {
        "question": "Which column gives a customer's region?",
        "expected": {"dim_customer::02::2", "gold_model::04"},
        "filters": [None, {"doc_category": "sttm"}],
    },
    {
        "question": "What data quality checks run on fact_reviews?",
        "expected": {"fact_reviews::05"},
        "filters": [None, {"doc_category": "sttm"}, {"source_doc": "fact_reviews"}, {"doc_category": "profile"}],
    },
]


def context_size(chunks: list[dict]):
    return sum(len(c["content"]) for c in chunks)


def run_case(question: str, expected: set[str], filters: dict | None):
    """Answer once, and keep the chunks so the context can be measured."""
    chunks = retrieve(question, filters=filters)
    for chunk in chunks:  # the filter must hold for every chunk returned
        for column, allowed in (filters or {}).items():
            if chunk[column] not in ([allowed] if isinstance(allowed, str) else allowed):
                raise ValueError(f"{chunk['chunk_id']} does not match filter {filters}")
    answer = generate(question, chunks)
    retrieved = [c["chunk_id"] for c in chunks]
    cited = list(dict.fromkeys(CITATION.findall(answer)))
    return {
        "question": question,
        "filter": "none" if filters is None else str(filters),
        "answer": answer,
        "retrieved": retrieved,
        "context_chars": context_size(chunks),
        "expected_found": [c for c in retrieved if c in expected],
        "expected_ranks": [n for n, c in enumerate(retrieved, 1) if c in expected],
        "cited": cited,
        "invented_citations": [c for c in cited if c not in retrieved],
        "refused": NOT_ANSWERED.lower() in answer.lower(),
    }

# COMMAND ----------

# MAGIC %md
# MAGIC ## Answers

# COMMAND ----------

results = []
for case in CASES:
    for filters in case["filters"]:
        results.append(run_case(case["question"], case["expected"], filters))

for r in results:
    print(f"{'=' * 80}\nQ: {r['question']}\nfilter: {r['filter']}\n\n{r['answer']}\n")
    for key in ["retrieved", "expected_found", "cited", "invented_citations"]:
        print(f"  {key}: {r[key]}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Summary

# COMMAND ----------

question = None
for r in results:
    if r["question"] != question:
        question = r["question"]
        print(f"\n{question}")
    print(
        f"  {r['filter']:<58} chunks={len(r['retrieved'])} chars={r['context_chars']:>5}"
        f"  expected_ranks={r['expected_ranks']}  cited={len(r['cited'])}  refused={r['refused']}"
    )
