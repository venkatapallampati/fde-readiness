# Databricks notebook source
# MAGIC %md
# MAGIC # hybrid_retrieval
# MAGIC
# MAGIC Assignment 3.5: semantic search (`ANN`) against hybrid search (`HYBRID`, semantic plus keyword) for exact codes and names.
# MAGIC
# MAGIC - **Section 1** looks up 12 codes, numbers and names. The right chunks are the ones whose text contains the exact term,
# MAGIC   found with a string match on the source table, so they are not a matter of opinion.
# MAGIC - **Section 2** repeats the 5 test questions of 3.1, to see whether hybrid search harms ordinary questions.
# MAGIC - **Section 3** answers the lookups where the two searches differ, and one number that is in no document.
# MAGIC
# MAGIC Index, prompt v3, chat model and `top_k=8` come from `rag_pipeline`. Only `query_type` changes. The index was created as
# MAGIC type Hybrid in Module 4, so it needs no rebuild.

# COMMAND ----------

# MAGIC %pip install databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./rag_pipeline

# COMMAND ----------

SOURCE_TABLE = "fde_lab.docs.doc_chunks"
QUERY_TYPES = ["ANN", "HYBRID"]

LOOKUPS = {  # question: exact term that the right chunk must contain
    "What is the seller city 04482255 cleaned to?": "04482255",
    "What does the number 1,249.18 refer to?": "1,249.18",
    "What does the number 2,045 refer to?": "2,045",
    "What does the number 10,423 refer to?": "10,423",
    "What does the number 8,556 refer to?": "8,556",
    "What does the number 1,278 refer to?": "1,278",
    "What does the number 1,106 refer to?": "1,106",
    "What is pc_gamer?": "pc_gamer",
    "What is not_defined?": "not_defined",
    "Where does maringa appear?": "maringa",
    "How is is_in_trend_window defined?": "is_in_trend_window",
    "How is payment_installments_max calculated?": "payment_installments_max",
}

TEST_QUESTIONS = {  # question: chunks that state the answer, as in 3.3
    "How is on-time delivery defined?": {"gold_model::03::1", "fact_orders::02::4", "fact_orders::04::1"},
    "What is the grain of fact_order_items?": {"gold_model::09", "fact_order_items::03"},
    "How are duplicate zip codes in geolocation handled?": {
        "data_profile::11", "data_profile::03::2", "dim_customer::04::1",
    },
    "Which column gives a customer's region?": {"dim_customer::02::2", "gold_model::04"},
    "What data quality checks run on fact_reviews?": {"fact_reviews::05"},
}

MISSING_NUMBER = "7,777"  # in no document

chunk_text = {r["chunk_id"]: r["content"] for r in spark.table(SOURCE_TABLE).select("chunk_id", "content").collect()}
lookup_expected = {
    question: {chunk_id for chunk_id, content in chunk_text.items() if term in content}
    for question, term in LOOKUPS.items()
}
absent = [LOOKUPS[q] for q, expected in lookup_expected.items() if not expected]
if absent:
    raise ValueError(f"{SOURCE_TABLE}: no chunk contains {absent}; is the table up to date?")
if any(MISSING_NUMBER in content for content in chunk_text.values()):
    raise ValueError(f"{SOURCE_TABLE}: {MISSING_NUMBER} should be in no chunk")


def compare(query: str, expected: set[str]):
    """Search with both query types. Returns {query_type: {chunks, ids, first_rank, found}}."""
    result = {}
    for query_type in QUERY_TYPES:
        chunks = retrieve(query, query_type=query_type)
        ids = [c["chunk_id"] for c in chunks]
        ranks = [rank for rank, chunk_id in enumerate(ids, 1) if chunk_id in expected]
        result[query_type] = {
            "chunks": chunks, "ids": ids, "first_rank": ranks[0] if ranks else None, "found": len(ranks),
        }
    return result


def print_ranks(rows: list[tuple]):
    """rows: (label, number of right chunks, compare() result)."""
    print(f"{'':<54}{'right':>6}" + "".join(f"{q + ' first':>14}{'found':>7}" for q in QUERY_TYPES))
    for label, right, result in rows:
        cells = "".join(f"{result[q]['first_rank'] or 'miss':>14}{result[q]['found']:>7}" for q in QUERY_TYPES)
        print(f"{label:<54}{right:>6}{cells}")
    for q in QUERY_TYPES:
        first = [result[q]["first_rank"] for _, _, result in rows]
        reciprocal = sum(1 / rank for rank in first if rank) / len(first)
        print(
            f"  {q:<7} at rank 1: {sum(rank == 1 for rank in first)} of {len(first)}"
            f"   in top {TOP_K}: {sum(rank is not None for rank in first)} of {len(first)}"
            f"   mean reciprocal rank: {reciprocal:.2f}"
        )

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Exact lookups
# MAGIC
# MAGIC Each term is searched twice: inside a question, and alone, the way a person pastes a code into a search box.
# MAGIC `right` is the number of chunks that contain the term, `first` the rank of the first one.

# COMMAND ----------

as_question = {q: compare(q, lookup_expected[q]) for q in LOOKUPS}
as_term = {q: compare(term, lookup_expected[q]) for q, term in LOOKUPS.items()}

print("Term inside a question")
print_ranks([(q, len(lookup_expected[q]), as_question[q]) for q in LOOKUPS])
print("\nTerm alone")
print_ranks([(term, len(lookup_expected[q]), as_term[q]) for q, term in LOOKUPS.items()])

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Ordinary questions
# MAGIC
# MAGIC These have no rare term to match. `same chunks` is how many of the 8 chunks both searches return.

# COMMAND ----------

ordinary = {q: compare(q, expected) for q, expected in TEST_QUESTIONS.items()}
print_ranks([(q, len(expected), ordinary[q]) for q, expected in TEST_QUESTIONS.items()])
print()
for question, result in ordinary.items():
    ann, hybrid = (result[q]["ids"] for q in QUERY_TYPES)
    print(f"{question}\n  same chunks: {len(set(ann) & set(hybrid))} of {TOP_K}\n  ANN:    {ann}\n  HYBRID: {hybrid}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Answers where the searches differ
# MAGIC
# MAGIC Lookups where one search missed the term and the other found it. If there are none, the ones with the largest
# MAGIC difference in rank are shown. The last question asks about a number in no document: both must refuse.

# COMMAND ----------


def rank_gap(question: str):
    """Difference in first rank, counting a miss as TOP_K + 1."""
    ann, hybrid = (as_question[question][q]["first_rank"] or TOP_K + 1 for q in QUERY_TYPES)
    return abs(ann - hybrid)


differ = [
    q for q in LOOKUPS
    if (as_question[q]["ANN"]["first_rank"] is None) != (as_question[q]["HYBRID"]["first_rank"] is None)
]
to_answer = differ or [q for q in sorted(LOOKUPS, key=rank_gap, reverse=True) if rank_gap(q) > 0][:3]
print(f"Found by only one search: {len(differ)} of {len(LOOKUPS)}. Answering {len(to_answer)} lookups.")

for question in to_answer:
    print(f"{'=' * 80}\nQ: {question}\n   chunks with the term: {sorted(lookup_expected[question])}")
    for query_type in QUERY_TYPES:
        result = as_question[question][query_type]
        print(f"\n[{query_type}, first at rank {result['first_rank'] or 'miss'}]\n{generate(question, result['chunks'])}")

question = f"What does the number {MISSING_NUMBER} refer to?"
print(f"{'=' * 80}\nQ: {question}\n   (in no document)")
for query_type in QUERY_TYPES:
    print(f"\n[{query_type}]\n{generate(question, retrieve(question, query_type=query_type))}")
