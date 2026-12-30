# Module 4: Vector Search

Semantic search over this project's own documentation: the gold model, the data profile and the 7 STTMs. The same index is reused by Module 3 (RAG) and Module 6 (agents).

Platform: Databricks Free Edition, where Vector Search is called **AI Search** (Compute → AI Search). Times below are UTC, read from the Delta table history. Every statement run by hand, and every UI setting, is in [`setup.sql`](setup.sql).

## Summary

| Assignment | Result | Main finding |
|---|---|---|
| 4.1 End-to-end index build | Pass | Right chunk in the top 3 for 5 of 5 questions, first for 4. Scores sit too close together for a cut-off |
| 4.2 Freshness test | Pass | Triggered mode: nothing changes until `sync()`, then about 45 seconds, for inserts and deletes alike |
| 4.3 Filtered search | Pass | Filters remove chunks without re-scoring them. Adding the column broke the live index and needed a rebuild |
| 4.4 Index type comparison | Pass | Direct Vector Access updates in under a second, but a self-embedded question ranks differently |
| 4.5 Query tuning | Pass | `top_k=8` for Module 3: 3 misses part of a spread-out answer, 15 adds only noise |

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

Output: 85 chunks from 9 docs. The longest is 1,489 characters, and 11 sections were cut into pieces. (Module 3 later dropped the 8 empty "Open Questions" chunks, leaving 77; the results below use the original 85.)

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

## 4.5 Query tuning

**Goal:** compare results for the same query at `top_k=3` and `top_k=15`, and decide how to choose `top_k` for a real RAG use case.

**Result: pass** (2026-12-20). Recommendation for Module 3: `top_k=8`.

### Method: [`top_k_tuning.py`](top_k_tuning.py)

Two questions against the Delta Sync index, chosen to need different depths:

- "How is on-time delivery defined?": the answer is spread over the definition, the business rule, the mapping formula and the expected counts.
- "What is the grain of fact_order_items?": one chunk answers it.

Each run used `top_k=15`, then `top_k=8`. The 8 results were exactly the first 8 of the 15, with the same scores, so the first 3 are what `top_k=3` returns. Every returned chunk was read and marked: answers the question, supports it, or noise.

### Results

**How is on-time delivery defined?**

| Rank | Score | Chunk | Verdict |
|---|---|---|---|
| 1 | 0.551 | `gold_model::03::2` | Answers: on-time delivery rate, and the 91.9% wrong answer |
| 2 | 0.533 | `fact_orders::04::1` | Answers: compare dates, not timestamps |
| 3 | 0.508 | `gold_model::03::1` | Answers: the definition |
| 4 | 0.497 | `gold_model::03::3` | Supports: delivery delay days "match On-time delivery" |
| 5 | 0.494 | `gold_model::08::2` | Supports: `is_on_time` is "per On-time delivery" |
| 6 | 0.463 | `data_profile::04` | Supports: the estimate is stored at midnight, the reason dates are compared |
| 7 | 0.463 | `fact_orders::02::4` | Answers: the `is_on_time` formula |
| 8 | 0.453 | `fact_orders::05::1` | Answers: 89,936 on time, 6,534 late |
| 9 to 15 | 0.450 to 0.434 | items, freight, decisions | Noise: nothing about on-time delivery |

**What is the grain of fact_order_items?**

| Rank | Score | Chunk | Verdict |
|---|---|---|---|
| 1 | 0.641 | `gold_model::09` | Answers: "One row per item line" |
| 2 | 0.603 | `fact_order_items::02::3` | Noise: a mapping piece with nothing on grain |
| 3 | 0.598 | `fact_order_items::06` | Noise: "Open Questions — None", 40 characters |
| 4 | 0.590 | `gold_model::08::1` | Misleading: the grain of `fact_orders` ("One row per order") |
| 5 | 0.576 | `fact_order_items::02::1` | Supports: `order_id`, `order_item_id` form the key |
| 6 | 0.574 | `fact_order_items::01` | Supports: "one record for each item line" |
| 7 | 0.573 | `fact_order_items::05` | Supports: `order_id` plus `order_item_id` unique, 112,650 rows |
| 8 | 0.560 | `fact_order_items::04` | Noise |
| 9 to 15 | 0.551 to 0.533 | 4 `fact_orders` chunks, an item mapping piece, sources, table list | 2 support (sources at 11, table list at 15), the rest noise or the wrong table |

**What each `top_k` gives:**

| | top 3 | top 8 | top 15 |
|---|---|---|---|
| On-time: answering chunks found (of 5) | 3 | 5 | 5 |
| Grain: answering or supporting chunks | 1 | 4 | 6 |
| Characters sent to the LLM, on-time | 4,388 (about 1,100 tokens) | 10,338 (about 2,600) | 19,279 (about 4,800) |
| Characters sent to the LLM, grain | 1,617 (about 400 tokens) | 7,415 (about 1,900) | 13,785 (about 3,400) |

### Observations

- **`top_k` only cuts the list; it does not change the ranking.** One large retrieval shows what every smaller `top_k` would return, so `top_k` can be chosen from a single run per question.
- **3 is too few for answers spread over several documents.** For on-time delivery it missed the formula (rank 7) and the expected counts (rank 8).
- **Beyond 8, almost everything is noise.** Nothing past rank 8 mentions on-time delivery; for the grain question ranks 9 to 15 add two more confirmations and five unrelated or wrong-table chunks. 15 doubles the prompt for no new answers.
- **Scores do not show where to stop.** Useful rank 8 scored 0.453, useless rank 9 scored 0.450. The grain results all sit between 0.53 and 0.64.
- **Nearly empty chunks rank too high.** "Open Questions — None" came third for the grain question: with almost no text, its title is what matched. Eight chunks are like this, every "Open Questions" section that says only "None" (`gold_model::11` and `::06` of all 7 STTMs); dropping empty sections when chunking would remove them.
- **Wrong-table chunks are the dangerous noise.** `fact_orders` "One row per order" at rank 4 reads like an answer. The larger `top_k` is, the more the prompt must require answers from chunks about the table in the question, with chunk IDs cited.

### Choosing `top_k` for Module 3

- **Start at 8.** It found every answering chunk for both questions for 2,000 to 2,600 tokens.
- **Narrow before cutting.** With the 4.3 filter `doc_category = 'sttm'`, all three top on-time results answered the question. A filter by audience lets a smaller `top_k` work.
- **Fix the chunks first:** drop empty sections, so answering chunks move up.
- **Confirm with the Module 3 evaluation questions,** measuring how many answering chunks each `top_k` finds and whether the generated answers are right. Two questions are enough to pick a starting value, not to fix it.

## Not yet done

- `query_index.py` was changed on 2026-12-30 to the notebook format and the new package name (`databricks-ai-search`). It has not been run again since; the results in 4.1 come from the earlier version.
