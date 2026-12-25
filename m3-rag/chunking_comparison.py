# Databricks notebook source
# MAGIC %md
# MAGIC # chunking_comparison
# MAGIC
# MAGIC Assignment 3.2: the same docs split four ways, compared on the five 3.1 questions. Retrieval only: no chat model.
# MAGIC
# MAGIC | Strategy | Size | Overlap | Splits on |
# MAGIC |---|---|---|---|
# MAGIC | `section` | up to 1,500 characters | none | headings, then line breaks; repeats title and table header (the 3.1 chunks) |
# MAGIC | `small` | 800 characters (~200 tokens) | none | every 800 characters, wherever that falls |
# MAGIC | `small_overlap` | 800 characters (~200 tokens) | 160 characters (20%) | as `small` |
# MAGIC | `large` | 3,200 characters (~800 tokens) | none | every 3,200 characters |
# MAGIC
# MAGIC - `small` vs `small_overlap` shows the effect of overlap, `small` vs `large` the effect of size, and `section` vs the
# MAGIC   rest the effect of following the document's structure.
# MAGIC - All four are in one table and one index, separated by the `strategy` filter, so model and index settings are equal.
# MAGIC - Source: `/Volumes/fde_lab/docs/raw/` and `fde_lab.docs.doc_chunks`. No STTM covers this table.
# MAGIC - Run one cell at a time: section 3 creates the index and runs once.

# COMMAND ----------

# MAGIC %pip install databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import logging
import posixpath
from contextlib import contextmanager

from databricks.ai_search.client import VectorSearchClient
from pyspark.sql import functions as F

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("chunking_comparison")
logger.setLevel(logging.INFO)

SOURCE_VOLUME = "/Volumes/fde_lab/docs/raw"
SECTION_TABLE = "fde_lab.docs.doc_chunks"
TARGET_TABLE = "fde_lab.docs.doc_chunks_compare"
ENDPOINT = "fde-vs"
INDEX = "fde_lab.docs.doc_chunks_compare_index"
EMBEDDING_MODEL = "databricks-qwen3-embedding-0-6b"  # same model as the 3.1 index

FIXED_STRATEGIES = {"small": (800, 0), "small_overlap": (800, 160), "large": (3200, 0)}  # (size, overlap)
STRATEGIES = ["section", *FIXED_STRATEGIES]

# COMMAND ----------


@contextmanager
def step(name: str):
    """Attach the table name and step to any failure."""
    logger.info("%s: starting step '%s'", TARGET_TABLE, name)
    try:
        yield
    except Exception as error:
        raise RuntimeError(f"{TARGET_TABLE}: step '{name}' failed: {error}") from error


def strip_front_matter(text: str):
    """Remove the YAML front matter, as build_doc_chunks does."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("---\n"):
        end = text.find("\n---\n", 3)
        if end != -1:
            text = text[end + 5:]
    return text.strip()


def fixed_chunks(text: str, size: int, overlap: int):
    """Cut text every `size` characters; each chunk repeats the last `overlap` characters of the one before."""
    chunks, start = [], 0
    while start < len(text):
        chunks.append(text[start:start + size].strip())
        if start + size >= len(text):
            break
        start += size - overlap
    return [chunk for chunk in chunks if chunk]

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Build the chunks

# COMMAND ----------

with step("build chunks"):
    rows = [
        (f"section::{r['chunk_id']}", "section", r["source_doc"], r["content"])
        for r in spark.table(SECTION_TABLE).select("chunk_id", "source_doc", "content").collect()
    ]
    raw_docs = (
        spark.read.format("text")
        .option("wholetext", True)
        .option("pathGlobFilter", "*.md")
        .load(SOURCE_VOLUME)
        .select(F.col("_metadata.file_path").alias("file_path"), F.col("value").alias("text"))
        .collect()
    )
    for doc in raw_docs:
        source_doc = posixpath.splitext(posixpath.basename(doc["file_path"]))[0]
        if source_doc.startswith("_"):
            continue
        body = strip_front_matter(doc["text"])
        for strategy, (size, overlap) in FIXED_STRATEGIES.items():
            rows.extend(
                (f"{strategy}::{source_doc}::{number:03d}", strategy, source_doc, content)
                for number, content in enumerate(fixed_chunks(body, size, overlap), start=1)
            )

    if len({r[0] for r in rows}) != len(rows):
        raise ValueError("chunk_id is not unique")
    if {r[1] for r in rows} != set(STRATEGIES):
        raise ValueError(f"expected strategies {STRATEGIES}, got {sorted({r[1] for r in rows})}")
    if any(not r[3] or r[3] != r[3].strip() for r in rows):
        raise ValueError("empty or untrimmed content")
    logger.info("%s: docs in=%d chunks out=%d", TARGET_TABLE, len(raw_docs), len(rows))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Write the table

# COMMAND ----------

with step("write"):
    spark.sql(
        f"""
        CREATE TABLE IF NOT EXISTS {TARGET_TABLE} (
            chunk_id STRING NOT NULL,
            strategy STRING NOT NULL,
            source_doc STRING NOT NULL,
            content STRING NOT NULL,
            CONSTRAINT doc_chunks_compare_pk PRIMARY KEY (chunk_id)
        ) TBLPROPERTIES (delta.enableChangeDataFeed = true)
        """
    )
    spark.createDataFrame(rows, "chunk_id string, strategy string, source_doc string, content string").createOrReplaceTempView(
        "new_compare_chunks"
    )
    spark.sql(
        f"""
        MERGE INTO {TARGET_TABLE} t USING new_compare_chunks s ON t.chunk_id = s.chunk_id
        WHEN MATCHED AND t.content <> s.content THEN UPDATE SET *
        WHEN NOT MATCHED THEN INSERT *
        WHEN NOT MATCHED BY SOURCE THEN DELETE
        """
    )
    written_count = spark.table(TARGET_TABLE).count()
    logger.info("%s: write rows in=%d out=%d", TARGET_TABLE, len(rows), written_count)
    if written_count != len(rows):
        raise ValueError(f"written row count expected {len(rows)}, got {written_count}")

display(
    spark.table(TARGET_TABLE)
    .groupBy("strategy")
    .agg(F.count("*").alias("chunks"), F.round(F.avg(F.length("content"))).alias("avg_chars"), F.max(F.length("content")).alias("max_chars"))
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Create the index (run once)
# MAGIC
# MAGIC To pick up later changes to the table, run `idx.sync()` instead.

# COMMAND ----------

vsc = VectorSearchClient(disable_notice=True)
vsc.create_delta_sync_index_and_wait(
    endpoint_name=ENDPOINT,
    index_name=INDEX,
    source_table_name=TARGET_TABLE,
    primary_key="chunk_id",
    pipeline_type="TRIGGERED",
    embedding_source_column="content",
    embedding_model_endpoint_name=EMBEDDING_MODEL,
    verbose=True,
)

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Questions and evidence
# MAGIC
# MAGIC Chunk IDs differ per strategy, so a chunk counts as answering by its text. Each question lists the facts a full
# MAGIC answer needs. A fact is found when one chunk holds one of its phrases whole, from one of the allowed docs. A phrase
# MAGIC that a cut splits across two chunks is not found.

# COMMAND ----------

# question -> list of facts; fact = (allowed source docs or None for any, accepted phrases)
EVIDENCE = {
    "How is on-time delivery defined?": [
        (
            None,
            [
                "`order_delivered_customer_date` ≤ `order_estimated_delivery_date`",
                "to_date(order_delivered_customer_date) <= to_date(order_estimated_delivery_date)",
            ],
        ),
        (["gold_model"], ["the estimate is stored at midnight"]),
    ],
    "What is the grain of fact_order_items?": [(["gold_model", "fact_order_items"], ["one row per item line"])],
    "How are duplicate zip codes in geolocation handled?": [
        (None, ["one row per zip prefix"]),
        (["data_profile"], ["median latitude and longitude, most frequent city and state"]),
    ],
    "Which column gives a customer's region?": [
        (["gold_model"], ["`customer_region` | STRING"]),
        (["dim_customer"], ["customer_region | STRING"]),
    ],
    "What data quality checks run on fact_reviews?": [
        (["fact_reviews"], [phrase])
        for phrase in [
            "Gold row count must equal 99,224",
            "`count(distinct order_id)` must equal 98,673",
            "`review_score` must be non-null and between 1 and 5",
            "`is_latest_for_order` must be non-null",
            "Every string column must equal its own trimmed value",
            "`neutral` for 8,179 and `negative` for 14,575",
            "must be null for exactly 87,658 rows",
            "`is_commented` must be true for exactly 40,950 rows",
            "Exactly 98,673 rows must have `is_latest_for_order` true",
            "Every `order_id` must resolve to `fact_orders.order_id`",
            "`review_score` on the latest row must equal `fact_orders.review_score`",
            "Any check failure fails the load",
        ]
    ],
}
# Either row answers the region question, so it is one fact with two accepted places.
ANY_ONE_FACT = {"Which column gives a customer's region?"}
CHAR_BUDGET = 6400  # 8 small chunks or 2 large ones: the same amount of text for the chat model


def fact_in_chunk(fact, source_doc: str, content: str):
    docs, phrases = fact
    return (docs is None or source_doc in docs) and any(p.lower() in content.lower() for p in phrases)


def score(question: str, chunks: list[tuple]):
    """chunks = [(source_doc, content), ...] in rank order -> (rank of first fact, facts found, facts needed)."""
    facts = EVIDENCE[question]
    found = [any(fact_in_chunk(fact, *chunk) for chunk in chunks) for fact in facts]
    first = next((n for n, chunk in enumerate(chunks, 1) if any(fact_in_chunk(f, *chunk) for f in facts)), None)
    if question in ANY_ONE_FACT:
        return first, int(any(found)), 1
    return first, sum(found), len(facts)


def within_budget(chunks: list[tuple], budget: int = CHAR_BUDGET):
    """The top chunks whose total length fits the budget."""
    kept, used = [], 0
    for chunk in chunks:
        if used + len(chunk[1]) > budget:
            break
        kept.append(chunk)
        used += len(chunk[1])
    return kept

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5. Compare
# MAGIC
# MAGIC - `first_rank`: rank of the first chunk holding any needed fact.
# MAGIC - `top8`: facts found in the top 8 chunks, with the characters sent. Large chunks send four times the text of small ones.
# MAGIC - `same_text`: facts found in the first 6,400 characters. This is the fair comparison.

# COMMAND ----------

idx = VectorSearchClient(disable_notice=True).get_index(endpoint_name=ENDPOINT, index_name=INDEX)
comparison, retrieved = [], {}
for question in EVIDENCE:
    for strategy in STRATEGIES:
        try:
            response = idx.similarity_search(
                query_text=question,
                columns=["chunk_id", "source_doc", "content"],
                filters={"strategy": strategy},
                num_results=20,
            )
        except Exception as error:
            raise RuntimeError(f"{INDEX}: search failed for {strategy}, {question!r}") from error
        data = response["result"]["data_array"]
        retrieved[(question, strategy)] = data
        chunks = [(row[1], row[2]) for row in data]
        first_rank, top8_found, needed = score(question, chunks[:8])
        budget_chunks = within_budget(chunks)
        comparison.append(
            {
                "question": question,
                "strategy": strategy,
                "first_rank": first_rank,
                "top8": f"{top8_found}/{needed}",
                "top8_chars": sum(len(c[1]) for c in chunks[:8]),
                "same_text": f"{score(question, budget_chunks)[1]}/{needed}",
                "same_text_chunks": len(budget_chunks),
            }
        )

for question in EVIDENCE:
    print(f"\n{question}")
    for r in (r for r in comparison if r["question"] == question):
        print(
            f"  {r['strategy']:<14} first_rank={r['first_rank']}  top8={r['top8']} ({r['top8_chars']} chars)"
            f"  same_text={r['same_text']} ({r['same_text_chunks']} chunks)"
        )

print("\nAll facts found, of 5 questions:")
for strategy in STRATEGIES:
    mine = [r for r in comparison if r["strategy"] == strategy]
    complete = {k: sum(r[k].split("/")[0] == r[k].split("/")[1] for r in mine) for k in ["top8", "same_text"]}
    print(f"  {strategy:<14} rank 1: {sum(r['first_rank'] == 1 for r in mine)}  top8: {complete['top8']}  same_text: {complete['same_text']}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 6. Read the top 3 chunks
# MAGIC
# MAGIC The counts do not show whether a chunk makes sense on its own, for example a table row without its header.

# COMMAND ----------

for (question, strategy), data in retrieved.items():
    print(f"\n{'=' * 80}\n{question}  |  {strategy}")
    for rank, row in enumerate(data[:3], 1):
        print(f"\n#{rank} {row[0]} ({row[-1]:.4f}, {len(row[2])} chars)\n{row[2][:350]}")
