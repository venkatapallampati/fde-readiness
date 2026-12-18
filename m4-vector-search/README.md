# Module 4: Vector Search

Semantic search over this project's own documentation: the gold model, the data profile and the 7 STTMs. The same index is reused by Module 3 (RAG) and Module 6 (agents).

Platform: Databricks Free Edition, where Vector Search is called **AI Search** (Compute → AI Search). Times below are UTC, read from the Delta table history.

| Object | Name |
|---|---|
| Source documents | `/Volumes/fde_lab/docs/raw/` (the 9 `.md` files from `docs/`, without `_template.md`) |
| Source table | `fde_lab.docs.doc_chunks` (Change Data Feed on) |
| Endpoint | `fde-vs` (Standard; Free Edition allows one) |
| Index | `fde_lab.docs.doc_chunks_index` (Delta Sync, Hybrid, Triggered) |
| Saved embeddings | `fde_lab.docs.doc_chunks_index_writeback_table` |

## 4.1 End-to-end index build

**Goal:** from a Delta table with Change Data Feed enabled, create an endpoint and a Delta Sync index, and run a `similarity_search` query.

**Result: pass** (2026-12-17). For all 5 test questions the chunk holding the answer was in the top 3, and for 4 of them it ranked first.

### Chunking: [`build_doc_chunks.py`](build_doc_chunks.py)

- **Split on headings.** STTMs split on `# ` (Purpose, Mapping, Sources and Joins, ...); `gold_model` and `data_profile` on `# ` and `## `. Headings inside code blocks are ignored, and the YAML front matter is removed.
- **At most 1,500 characters per chunk.** Longer sections are cut at line breaks into numbered pieces (`fact_orders::02::1` to `::5`). Each piece repeats the table's header rows, so a piece of a Mapping table still has its column names.
- **Every chunk names its source.** `content` starts with `<doc> — <section>`, so a chunk called "Mapping" still says which table it maps.
- **Columns:** `chunk_id` (primary key), `source_doc`, `section`, `content`. There is no document-type column yet; 4.3 adds one.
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

## Not yet done

- 4.3 filtered search (add a document-type column and filter on it)
- 4.4 index type comparison (Free Edition does not support Direct Vector Access; compare with an index built from the saved embeddings)
- 4.5 `top_k` 3 vs 15
- `query_index.py` still uses the old `databricks-vectorsearch` import and needs the Databricks notebook header (`# Databricks notebook source`, `# MAGIC %pip`) before it can be imported as a notebook
