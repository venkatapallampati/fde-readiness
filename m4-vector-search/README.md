# Module 4: Vector Search

Semantic search over this project's own documentation: the gold model, the data profile and the 7 STTMs. The same index is reused by Module 3 (RAG) and Module 6 (agents).

Platform: Databricks Free Edition, where Vector Search is called **AI Search** (Compute → AI Search). Times below are UTC, read from the Delta table history. Every statement run by hand, and every UI setting, is in [`setup.sql`](setup.sql).

| Object | Name |
|---|---|
| Source documents | `/Volumes/fde_lab/docs/raw/` (the 9 `.md` files from `docs/`, without `_template.md`) |
| Source table | `fde_lab.docs.doc_chunks` (Change Data Feed on) |
| Endpoint | `fde-vs` (Standard; Free Edition allows one) |
| Index | `fde_lab.docs.doc_chunks_index` (Delta Sync, Hybrid, Triggered); rebuilt on 2026-12-20 for 4.3 |
| Saved embeddings | `fde_lab.docs.doc_chunks_index_writeback_table` |
| Direct Vector Access index (4.4) | `fde_lab.docs.doc_chunks_direct` (same endpoint, loaded from the saved embeddings) |

## 4.1 End-to-end index build

**Goal:** from a Delta table with Change Data Feed enabled, create an endpoint and a Delta Sync index, and run a `similarity_search` query.

**Result: pass** (2026-12-17). For all 5 test questions the chunk holding the answer was in the top 3, and for 4 of them it ranked first.

### Chunking: [`build_doc_chunks.py`](build_doc_chunks.py)

- **Split on headings.** STTMs split on `# ` (Purpose, Mapping, Sources and Joins, ...); `gold_model` and `data_profile` on `# ` and `## `. Headings inside code blocks are ignored, and the YAML front matter is removed.
- **At most 1,500 characters per chunk.** Longer sections are cut at line breaks into numbered pieces (`fact_orders::02::1` to `::5`). Each piece repeats the table's header rows, so a piece of a Mapping table still has its column names.
- **Every chunk names its source.** `content` starts with `<doc> — <section>`, so a chunk called "Mapping" still says which table it maps.
- **Columns:** `chunk_id` (primary key), `source_doc`, `section`, `content`. 4.3 added `doc_category`.
- **Written with MERGE, not overwrite.** With Change Data Feed on, an overwrite records every row as deleted and re-inserted, so the next sync would re-embed all of them. The first run inserted 85 rows; a second run with unchanged docs changed none (inserted 0, updated 0, deleted 0).
- **Data quality checks before the write:** unique, non-null `chunk_id`; no empty or untrimmed text; no chunk over 1,500 characters.

Output: 85 chunks from 9 docs. The longest is 1,489 characters, and 11 sections were cut into pieces.

### Index settings

| Setting | Value | Why |
|---|---|---|
| Type | Hybrid | Supports vector, keyword and combined search; keyword search is needed for exact lookups in Module 3 |
| Embeddings | Computed by Databricks from `content` | |
| Model | `databricks-qwen3-embedding-0-6b` (1,024 dimensions) | The UI flags `databricks-bge-large-en` as legacy and lower quality, and bge reads only 512 tokens. Qwen3 also handles the Portuguese names in the docs. The chunks stay at 1,500 characters so each one covers one topic |
| Update mode | Triggered | Continuous needs always-on compute |
| Save computed embeddings | On | The writeback table gives 4.4 a second index to compare with, built from existing embeddings |
| `delta.deletedFileRetentionDuration` | 30 days on the source table | A triggered sync fails if the change files it needs were already cleaned up (7 days by default). The create page warns about it |

The index was created at 04:57:58, and all 85 embeddings were written by 04:59:35, about 1.6 minutes.

### Results: [`query_index.py`](query_index.py)

`similarity_search` with `num_results=3`. The expected source is where the answer is written in `docs/`; each returned chunk was read to check it.

| Question | Expected source | Rank 1 (score) | Found in top 3 |
|---|---|---|---|
| How is on-time delivery defined? | `gold_model` Business Definitions, "On-time delivery" row | `gold_model::03::2` (0.551), the on-time **rate** row | Yes, rank 3 (`gold_model::03::1`) |
| What is the grain of fact_order_items? | `gold_model` fact_order_items | `gold_model::09` (0.641), "One row per item line" | Yes, rank 1 |
| How are duplicate zip codes in geolocation handled? | `data_profile` geolocation | `data_profile::11` (0.555), "rollup per prefix: median latitude and longitude" | Yes, rank 1 |
| Which column gives a customer's region? | `dim_customer` Mapping or `gold_model` dim_customer | `dim_customer::02::2` (0.549), the `customer_region` row | Yes, rank 1 |
| What data quality checks run on fact_reviews? | `fact_reviews` STTM Data Quality Checks | `fact_reviews::05` (0.635) | Yes, rank 1 |

### Observations

- **Splitting by size divided a concept.** The 1,500-character limit cut the Business Definitions table between "On-time delivery" and "On-time delivery rate". The question matched the rate row better, so the definition itself ranked third. The `fact_orders` business rule ("on-time delivery compares dates", rank 2) also answers it. Splitting by concept, or overlapping pieces, would keep each definition together.
- **Scores sit close together.** All 15 results scored between 0.49 and 0.64; the right chunk beat the next one by as little as 0.003. A fixed cut-off such as "only use chunks above 0.6" would drop correct answers. Judge retrieval by rank on questions with known answers.
- **The SDK package was renamed.** `databricks-vectorsearch` prints a deprecation warning: it is now `databricks-ai-search` (`from databricks.ai_search.client import VectorSearchClient`). The old import still works.
- **The serving page is the wrong place.** Serving → Create serving endpoint deploys your own model, not a vector search endpoint. The hosted embedding models are already available and are picked by name when the index is created.
- **The pipeline page shows "Output records 0" for a sync that worked.** The writeback table (85 rows, 1,024 dimensions, no missing vectors) is better evidence.

## 4.2 Freshness test

**Goal:** insert a row after the index is built, and time how long it takes to become retrievable.

**Result: pass** (2026-12-17). In Triggered mode a change is never retrievable until a sync runs; after `sync()` it took about 45 seconds, for an insert and for a delete.

### Method

A probe row with a made-up fact that appears nowhere else:

```sql
INSERT INTO fde_lab.docs.doc_chunks VALUES (
  'freshness_probe::01', 'freshness_probe', 'Test',
  'freshness_probe — Test\nThe code word for the vector search freshness test is AMBER-FALCON-42.');
```

`probe_found()` asks "What is the freshness test code word?" with `num_results=3` and checks for `freshness_probe::01`. The notebook then calls `idx.sync()` and polls every 10 seconds until the answer changes.

### Results

| Time | Event | Result |
|---|---|---|
| 05:03:37 | Probe inserted | |
| about 05:09 | Search before `sync()`, about 5.7 minutes after the insert | Not found |
| | `sync()` | Found **43 seconds** later |
| 05:15:39 | Probe deleted (rerun) | |
| | Search before `sync()` | **Still found** |
| | `sync()` | Gone **44 seconds** later |

Source table and index both ended with 85 rows.

### Observations

- **Triggered means nothing changes until a sync.** A new row is missing from search and a deleted row is still returned until the next sync. For a customer: a withdrawn policy keeps being served until the index is synced.
- **A sync takes about 45 seconds however small the change.** Most of that is the sync pipeline starting, not embedding: a one-row change took 43 to 44 seconds, and the first build of all 85 rows about 1.6 minutes. Freshness is therefore set by how often the index is synced. Options: call `sync()` at the end of the load job, or use Continuous mode (changes in seconds, always-on cost).
- **The writeback table is not proof the index has changed.** On the delete rerun, the writeback table recorded the delete 16 seconds after the source delete, while search still returned the row until 44 seconds after `sync()`. Check freshness with a query.
- **The first delete test was invalid.** Its "before sync" check returned "not found", because a sync had already started from an earlier cell. The rerun used one step per cell, in order. A timing test needs a timestamp on every step.
- **The load job and manual rows conflict.** `build_doc_chunks.py` ends its MERGE with `WHEN NOT MATCHED BY SOURCE DELETE`, so rerunning it deletes any row not built from the docs, the probe included. One job should own the table; rows added by hand belong in a separate table or index.

## 4.3 Filtered search

**Goal:** add a metadata column to the source table and run a `similarity_search` that combines vector similarity with a filter on it.

**Result: pass** (2026-12-20), after one data fix and one index rebuild.

### Column

`doc_category` is set in `build_doc_chunks.py` from the document itself: `sttm` for any doc whose front matter has a `table:` key, `model` for `gold_model`, `profile` for `data_profile`. A doc with no rule fails the load instead of getting a null. Result: 57 `sttm` chunks from 7 docs, 15 `model`, 13 `profile`.

The column was added by hand (`ALTER TABLE ... ADD COLUMN doc_category STRING`), because `CREATE TABLE IF NOT EXISTS` does not change an existing table. The MERGE compares `doc_category` null-safely (`<=>`), so the 85 rows with a null value were updated.

### What went wrong on the way

| Step | What happened | Fix |
|---|---|---|
| First notebook run | Failed: the MERGE's `UPDATE SET *` expected the new column, and the notebook did not produce it yet | Add the column to the schema and to every row |
| Second run | "Passed", but `content` held `sttm`/`model`/`profile` and `doc_category` held the chunk text. Spark matches row values to the schema by position; the schema listed `doc_category` after `content`, the rows before it. No data quality check looked at what the text was | Same order everywhere, and new checks: every `content` starts with `<source_doc> — `, categories are known, and the chunk count per category is exact. Against the swapped table the prefix check reports 85 failures |
| Third run | Correct. The text was identical to what the index had embedded before | Checked against the writeback table before syncing |
| `idx.sync()` at about 17:05 | The sync deleted all 85 index rows at 17:08, then failed every 1.5 to 2 minutes with `DELTA_METADATA_MISMATCH`: the index keeps the columns it was created with and rejected rows with a fifth column. The index answered nothing for about 42 minutes, and nothing outside the pipeline page showed an error | Stop the update, delete the index and its writeback table, create it again with the same settings |
| Rebuild at 17:48:44 | All 85 embeddings written by 17:50:15, about 1.5 minutes. The index columns now include `doc_category` | |

After the rebuild the unfiltered search returned the same three chunks with the same scores as in 4.1 (0.5510, 0.5327, 0.5075): same model and same text give the same vectors.

### Results

"How is on-time delivery defined?", `num_results=3`, with `filters` on `doc_category`:

| Filter | Results (score) | What they contain |
|---|---|---|
| None | `gold_model::03::2` (0.551), `fact_orders::04::1` (0.533), `gold_model::03::1` (0.508) | Model and STTM mixed; the definition itself is third |
| `{"doc_category": "sttm"}` | `fact_orders::04::1` (0.533), `fact_orders::02::4` (0.463), `fact_orders::05::1` (0.453) | All three answer it: the rule "on-time delivery compares dates", the `is_on_time` mapping with its formula `to_date(order_delivered_customer_date) <= to_date(order_estimated_delivery_date)`, and the check "89,936 on time, 6,534 late" |
| `{"doc_category": "model"}` | `gold_model::03::2` (0.551), `gold_model::03::1` (0.508), `gold_model::03::3` (0.498) | The definition moves up to second. The third chunk does not mention on-time delivery |

### Observations

- **A filter removes chunks; it does not re-score them.** Every chunk kept its unfiltered score. A filter cannot make a weak match better, it only makes room in the top results for chunks that ranked lower.
- **The right filter depends on who asks.** An engineer building the table needs the `sttm` answers (formula, mapping, check counts); a business user needs the approved definition in `model`. That choice belongs in the RAG app or agent (Modules 3 and 6), for example as a filter set per audience.
- **A narrow filter brings in unrelated chunks.** Only 15 chunks are `model`, and the third result had nothing to do with the question. With a filter, a smaller `top_k` or a minimum score matters more (4.5).
- **Decide the metadata columns before creating the index.** Adding one later cost a data fix, a failed sync that emptied the live index for 42 minutes, and a rebuild. In a customer project, a source schema change should go out together with the index rebuild, and sync status needs monitoring: the failure was only visible on the pipeline page.
- **A data quality check must look at the values, not only at their shape.** The swapped load passed every existing check (unique keys, no nulls, trimmed text, length limit).

## 4.4 Index type comparison

**Goal:** build one Delta Sync index and one Direct Vector Access index over the same data, and document the trade-offs.

**Result: pass** (2026-12-20). Direct Vector Access was expected to be unsupported on Free Edition, but the index was created without an error.

### Setup: [`direct_access_index.py`](direct_access_index.py)

- **Same data, same vectors.** `fde_lab.docs.doc_chunks_direct` holds the same 85 chunks, loaded with the vectors the Delta Sync index saved in its writeback table (cast from `array<double>` to `array<float>`). Any difference in results therefore comes from the query, not from the documents.
- **Created with one SDK call** (`create_direct_access_index`): primary key, dimension 1,024, vector column and a schema. Its status was `ONLINE_DIRECT_ACCESS` with 0 rows. Unity Catalog lists it as a `FOREIGN` table, like the Delta Sync index, but no Delta table or pipeline sits behind it. Its Overview page in Catalog Explorer is empty: there is no Data Ingest section, which on the Delta Sync index shows the pipeline, the writeback table, the update status and **Sync now**.
- **Loaded with `upsert()`** in 4 batches of up to 25 rows: 85 rows in 1.0 second.

### Results

**Update speed** (same probe row as 4.2):

| | Delta Sync (4.2) | Direct Vector Access |
|---|---|---|
| Load all 85 rows | about 1.6 minutes (first sync) | 1.0 second (`upsert`) |
| New row searchable | 43 seconds after `sync()` | 0.8 seconds after `upsert()` |
| Deleted row gone | 44 seconds after `sync()` | 0.5 seconds after `delete()` |

**Retrieval**, "How is on-time delivery defined?", top 3:

| Index and query | Results (score) |
|---|---|
| Delta Sync, `query_text` (Databricks embeds the question) | `gold_model::03::2` (0.551), `fact_orders::04::1` (0.533), `gold_model::03::1` (0.508) |
| Direct Vector Access, `query_vector` from calling the embedding endpoint | `gold_model::03::3` (0.576), `gold_model::03::2` (0.547), `gold_model::03::1` (0.538) |
| Delta Sync, the same `query_vector` | identical to Direct Vector Access |
| Delta Sync, `query_vector` of the question with a Qwen3 instruction prefix | `gold_model::03::2` (0.577), `gold_model::03::3` (0.575), `fact_orders::04::1` (0.566) |

`gold_model::03::3`, ranked first by the self-embedded question, does not mention on-time delivery.

### Trade-offs

| | Delta Sync, managed embeddings | Direct Vector Access |
|---|---|---|
| Setup | UI form: pick the table, key, text column and model | SDK call with schema and dimension, then load the rows in code |
| Source of truth | A Delta table with Change Data Feed; Unity Catalog lineage and history | The index itself; nothing to query, audit or rebuild from |
| Updates | `sync()` runs a pipeline: about 45 seconds per sync, whatever the size of the change | `upsert()` and `delete()` per row, searchable in under a second |
| Schema change | Broke the sync and needed a rebuild (4.3) | Set at creation; not tested |
| Embeddings | Databricks embeds documents and questions in the same way | You embed both, and must keep them consistent |
| Query | `query_text` | `query_vector` only: one more embedding call per question |
| Control | When to sync | Exactly which rows are in the index, row by row |

### Observations

- **Index type does not change ranking; the query vector does.** With the same query vector, both indexes returned the same chunks with the same scores.
- **Calling the same model yourself does not give the same query vector.** The self-embedded question scored every chunk differently from `query_text` and put an unrelated chunk first. Adding a Qwen3 query instruction brought the right chunks back, but the order and scores still did not match `query_text`: Databricks prepares the question in a way that is not visible, and it could not be reproduced here. With Direct Vector Access, embed documents and questions in one place with the same model, version and instructions, and test against known answers. "Same model" does not guarantee "same vectors".
- **Direct Vector Access is for when updates must be immediate or the vectors come from outside Databricks.** For example: a support assistant that must stop citing a withdrawn policy within seconds, or embeddings produced by the customer's own model. The cost is a second copy of the data to keep in step: if `doc_chunks` changes, this index does not know until code pushes the change.
- **Delta Sync is the default for documents that already live in Delta tables.** The table stays the source of truth, a rebuild is one click, and the platform keeps document and question embeddings consistent. Its freshness is set by how often it syncs.

## Not yet done

- 4.5 `top_k` 3 vs 15
- `query_index.py` still uses the old `databricks-vectorsearch` import and needs the Databricks notebook header (`# Databricks notebook source`, `# MAGIC %pip`) before it can be imported as a notebook
