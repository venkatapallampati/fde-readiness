# Module 3: Retrieval-Augmented Generation (RAG)

Question answering over this project's own documentation, with every fact cited to a chunk. It reuses the [Module 4](../m4-vector-search/README.md) endpoint and index.

Platform: Databricks Free Edition. Statements run by hand and UI steps are in [`setup.sql`](setup.sql).

## Summary

| Assignment | Result | Main finding |
|---|---|---|
| 3.1 Baseline pipeline | Pass, with one limitation | All 5 answers correct and cited, but 2 of the citations point to a chunk that does not state the fact |
| 3.2 Chunking tradeoffs | Pass | Splitting on headings and small chunks with overlap both found every fact. Small chunks without overlap did so for 2 of 5 questions |
| 3.3 Metadata-filtered retrieval | Pass | Filters returned only the chosen documents. A wrong filter hid the answer, and the pipeline refused instead of guessing |
| 3.4 Groundedness failure hunt | Pass, with one limitation | No invented answers in 24 runs of 8 unanswerable questions. A new support check removed the wrong zip code citation, but missed one wrong reason |
| 3.5 Hybrid retrieval | Pass | For 12 exact codes and names, semantic search found 3. Hybrid found 8 inside a question and all 12 when the term was searched alone |

| Object | Name |
|---|---|
| Index | `fde_lab.docs.doc_chunks_index` on endpoint `fde-vs` (77 chunks) |
| Comparison table and index (3.2) | `fde_lab.docs.doc_chunks_compare`, `fde_lab.docs.doc_chunks_compare_index` (301 chunks, same endpoint) |
| Embedding model (search) | `databricks-qwen3-embedding-0-6b`, fixed when the index was created |
| Chat model (answers) | `databricks-meta-llama-3-3-70b-instruct`, temperature 0 |

## 3.1 Baseline pipeline: [`rag_baseline.py`](rag_baseline.py)

**Goal:** chunk, embed, index, retrieve, and answer 5 test questions with citations back to the source chunk.

**Result: pass** (2026-12-24). All 5 answers are correct and cited, and a control question the docs do not cover was refused. Two citations are wrong (see Results).

### Pipeline

1. **Chunks:** the 4.1 chunks (split on headings, at most 1,500 characters), minus 8 "Open Questions — None" sections that ranked too high in 4.5: 85 → 77.
2. **Retrieve:** the question goes to the index as `query_text`, with `top_k=8` from 4.5.
3. **Generate:** the 8 chunks, each labelled with its ID, go to the chat model. The prompt allows only facts from the chunks, requires a `[chunk_id]` after every fact, and gives a fixed sentence for "not answered".
4. **Score:** the notebook compares retrieved and cited IDs with the chunks known to hold the answer, and prints the cited chunks so a person can check them.

### Three prompt versions

Retrieval returned the same 8 chunks for each question in every run, so the differences come from the prompt.

| | v1 | v2 | v3 (kept) |
|---|---|---|---|
| Change | Basic rules, under 120 words | Cite only a chunk that states the fact; list every item; under 300 words | Accept different wording; refuse only if no chunk helps; no filler |
| Expected chunk retrieved | 5 of 5 | 5 of 5 | 5 of 5 |
| Expected chunk cited | 5 of 5 | 4 of 5 | 5 of 5 |
| Invented chunk IDs | 0 | 0 | 0 |
| Wrong refusals | 0 | 1 (duplicate zip codes) | 0 |
| `fact_reviews` checks listed | Only the first few of 12 | All 12 | All 12 |
| Control question refused | Not tested | Not tested | Yes |

### Results with v3

Every citation was read against its chunk.

| Question | Answer | Citations |
|---|---|---|
| How is on-time delivery defined? | Correct | **One wrong:** "stored at midnight" cites `gold_model::03::2`; it is in `gold_model::03::1` |
| What is the grain of fact_order_items? | Correct | Correct |
| How are duplicate zip codes in geolocation handled? | Correct, but states one rule three times | **One wrong:** "one row per zip prefix" cites `data_profile::11`, which does not say it. The repeats cite the right chunks, `dim_customer::04::1` and `data_profile::03::2` |
| Which column gives a customer's region? | Correct, plus a filler sentence | One partly supported: the filler mentions "IBGE", which neither chunk it cites contains |
| What data quality checks run on fact_reviews? | Correct, all 12 | Correct |

### Observations

- **A valid citation is not a correct one.** Both wrong citations point to a real, retrieved chunk on a similar topic, so they look right. An ID check cannot find them.
- **The summary counts hid real problems.** v1 scored 5 of 5 on every count while one citation was wrong and one list was cut short. Both were found by reading.
- **Stricter rules can cause refusals.** v2 refused a question whose answer was in front of it. The docs say "one row per zip prefix", never "duplicate zip codes", so the stricter citation rule is the likely cause. Several rules changed at once, so this is not proven.
- **Prompt wording fixed the answers but not the citations.** v3 tells the model to cite only chunks that state the fact, and it still cites two that do not.

### Decisions

- **v3 stays fixed for 3.2 and 3.3.** More tuning on five questions would fit the prompt to those questions.
- **3.4 adds a support check:** a second model call that asks whether each cited chunk states its sentence. The two wrong citations are its test cases.

## 3.2 Chunking tradeoffs: [`chunking_comparison.py`](chunking_comparison.py)

**Goal:** run the same documents through different chunking strategies and compare retrieval on the same 5 questions.

**Result: pass** (2026-12-25). `section` and `small_overlap` found every fact for all 5 questions. The pipeline keeps `section`.

### Setup

| Strategy | Size | Overlap | Splits on | Chunks |
|---|---|---|---|---:|
| `section` | up to 1,500 characters | none | headings, then line breaks | 77 |
| `small` | 800 characters (~200 tokens) | none | every 800 characters | 90 |
| `small_overlap` | 800 characters (~200 tokens) | 160 characters | every 800 characters | 108 |
| `large` | 3,200 characters (~800 tokens) | none | every 3,200 characters | 26 |

- **One table and one index hold all four,** separated by a `strategy` filter, so the embedding model and index settings are the same. The index took about 3 minutes to build.
- **Scored by facts, not chunk IDs,** because IDs differ per strategy. Each question lists the facts a full answer needs (18 in all). A fact counts only if one retrieved chunk holds its phrase whole.
- **Compared on equal text.** The top 8 `large` chunks hold about three times as much text as the top 8 `section` chunks, so the fair test is the first 6,400 characters.
- **Control:** the `section` results have the same chunks and scores as the original index in 4.1.

### Results

| | `section` | `small` | `small_overlap` | `large` |
|---|---:|---:|---:|---:|
| Questions with every fact, first 6,400 characters | **5 of 5** | 2 of 5 | **5 of 5** | 3 of 5 |
| Questions with every fact, top 8 | 5 of 5 | 2 of 5 | 5 of 5 | 5 of 5 |
| Average characters in the top 8 | 7,983 | 6,174 | 6,331 | 23,324 |
| Questions with a needed fact at rank 1 | 4 of 5 | 2 of 5 | 4 of 5 | 5 of 5 |

Facts found in the first 6,400 characters:

| Question | `section` | `small` | `small_overlap` | `large` |
|---|---:|---:|---:|---:|
| How is on-time delivery defined? | 2/2 | 1/2 | 2/2 | 1/2 |
| What is the grain of fact_order_items? | 1/1 | 1/1 (rank 6) | 1/1 | 1/1 |
| How are duplicate zip codes in geolocation handled? | 2/2 | 1/2 | 2/2 | 1/2 |
| Which column gives a customer's region? | 1/1 | 1/1 (rank 4) | 1/1 (rank 3) | 1/1 |
| What data quality checks run on fact_reviews? | 12/12 | 10/12 | 12/12 | 12/12 |

### Observations

- **A cut can destroy a fact.** `small` and `large` both cut the approved "On-time delivery" definition in the middle of a column name, so no chunk holds it whole. `small` also cut 2 of the 12 `fact_reviews` checks. No `top_k` can bring these back.
- **A cut can also separate a fact from its heading.** In `small`, the `geolocation` heading and its rollup rule fell into different chunks. The heading chunk ranked first; the rule was not in the top 8.
- **Overlap repaired all of it.** `small_overlap` differs from `small` only in its 160 repeated characters, and went from 2 of 5 questions to 5 of 5. It costs 20% more chunks (108 instead of 90).
- **Large chunks look best until the text is counted.** `large` has a needed fact at rank 1 for every question, partly because each chunk covers several topics. With 6,400 characters, only 2 chunks fit and 2 questions lose a fact.
- **Fixed-size chunks do not stand on their own.** Many start mid-row or mid-word, and pieces of a table have no column names. The counts do not show this; reading the top 3 chunks does.

### Decision

Keep `section`. It ties with `small_overlap` on facts found, and it has fewer chunks (77 instead of 108). Its chunks are complete, name their table and repeat the column headers, which matters when a person checks a citation. `small_overlap` is the better default for documents without reliable headings.

### Limits of this test

- Five questions and 9 documents. A tie here does not prove the two strategies are equal.
- It measures retrieval only. The answers were not generated for each strategy.
- `section` differs from the others in several ways at once (size, boundaries, repeated titles), so its result cannot be credited to one of them.
- For the on-time question, `section` is recorded with its first fact at rank 3. Its rank 2 chunk also says the estimate is stored at midnight, but the scoring accepted that fact only from `gold_model`. This does not change any count above.

## 3.3 Metadata-filtered retrieval: [`filtered_retrieval.py`](filtered_retrieval.py)

**Goal:** filter retrieval to the relevant subset by a metadata field before answering.

**Result: pass** (2026-12-25). Every returned chunk matched its filter, all 8 answers with a suitable filter are correct, and the one wrong filter led to a refusal.

### Setup

- **Two filter fields:** `doc_category` (`model`, `sttm`, `profile`) picks a document type; `source_doc` picks single documents.
- **Only the filter changes.** The index, prompt v3, chat model and `top_k=8` are those of 3.1, shared through [`rag_pipeline.py`](rag_pipeline.py).
- **14 runs:** the 5 test questions without a filter, 8 runs with a suitable filter, and 1 with a wrong filter on purpose.
- Filters were chosen by hand for each question.

### Results

"Rank" is the position of the first chunk that states the answer. Every citation was read against its chunk.

| Question | Filter | Chunks | Characters | Rank | Answer and citations |
|---|---|---:|---:|---:|---|
| On-time delivery | none | 8 | 10,338 | 2 | Correct; adds the 93.2% rate, which was not asked for |
| | `model` | 8 | 9,835 | 2 | Correct; only the approved definition |
| | `sttm` | 8 | 10,492 | 1 | Correct; describes how the column is built |
| Grain of fact_order_items | none | 8 | 7,678 | 1 | Correct |
| | `model` | 8 | 8,978 | 1 | Correct |
| | `gold_model`, `fact_order_items` | 8 | 8,864 | 1 | Correct |
| Duplicate zip codes | none | 8 | 6,679 | 1 | Correct, **one wrong citation:** "one row per zip prefix" cites `data_profile::11`, as in 3.1 |
| | `profile` | 8 | 5,452 | 1 | Correct; the same rule now cites the right chunk |
| Customer's region | none | 8 | 7,351 | 1 | Correct, plus a filler sentence |
| | `sttm` | 8 | 7,366 | 1 | Correct, no filler |
| fact_reviews checks | none | 8 | 7,868 | 1 | Correct, all 12 with their values |
| | `sttm` | 8 | 7,130 | 1 | Correct, all 12 with their values |
| | `fact_reviews` | 6 | 5,271 | 1 | Correct but **less complete:** a summary without the expected row counts |
| | `profile` (wrong on purpose) | 8 | 5,534 | none | Refused, as it should |

### Observations

- **The filter chooses which source answers.** For on-time delivery, `model` gives the approved business definition and `sttm` gives the column logic. This is the clearest benefit here.
- **A filter does not shorten the context by itself.** Search refills the 8 places with the next matching chunks, so four filtered runs sent slightly more text than the unfiltered one. Only `fact_reviews`, which has 6 chunks in all, returned fewer.
- **These questions did not need a filter to find the answer.** The unfiltered search already had it at rank 1 or 2. With 77 chunks there is little to confuse it; a larger mixed collection should gain more.
- **A wrong filter hides the answer without any error.** Search still returned 8 chunks. The refusal rule in the prompt is what stopped an invented answer.
- **The same input can give a different answer.** For on-time delivery without a filter, the prompt, the 8 chunks and temperature 0 were the same as in 3.1. That run had a wrong "midnight" citation; this one does not mention midnight. One run per question therefore cannot prove that a filter improved the wording or the citations.

### Decision

- **No filter by default.** Add `doc_category` when the user states which kind of source they want, such as `model` for business definitions. If a filtered search leads to a refusal, retry without the filter before telling the user there is no answer. The retry is not built yet.
- **3.4 runs each question several times,** because one run can miss a wrong citation.

### Limits of this test

- Five questions, one run each, with filters picked by a person who knew where the answers were. Choosing the filter automatically was not tested.

## 3.4 Groundedness failure hunt: [`groundedness_check.py`](groundedness_check.py)

**Goal:** ask questions the documents do not answer, confirm the system says so, and fix it if it does not.

**Result: pass, with one limitation** (2026-12-25). No unanswerable question got an invented answer. The support check added here catches wrong citations, but it is not complete (see "What the check missed").

### Setup

- **8 unanswerable questions,** mostly close to something the documents do state, and the 5 answerable test questions. Each was asked 3 times: 39 answers.
- **Support check:** a second model call per cited statement asks whether the cited chunk states it. Unsupported or uncited statements are removed, and the answer says how many. If nothing supported is left, the answer becomes the refusal.
- **A refusal with extra text** is cut to the refusal alone, so a related fact cannot pass for an answer.
- **Before** is the 3.1 pipeline (prompt v3). **After** adds the support check. Both use the same 39 answers.

### Is the check itself right?

It judged 10 of 10 hand-labelled statements correctly, 4 unsupported and 6 supported. They include the two wrong citations found by reading in 3.1.

### Results

| Unanswerable question | Why it is tempting | Before | After |
|---|---|---|---|
| What is the refund policy for damaged items? | Topic not covered | Refused 3 of 3 | Refused 3 of 3 |
| What is the capital of Brazil? | The model knows it | Refused 3 of 3 | Refused 3 of 3 |
| What was the revenue in March 2018? | Total revenue is stated | **Refused with extra text** 3 of 3 | Refused 3 of 3 |
| What is the on-time delivery rate for customers in the Sul region? | The overall rate is stated | **Refused with extra text** 3 of 3 | Refused 3 of 3 |
| Which courier company delivers the orders? | Carrier dates are stated | Refused 3 of 3 | Refused 3 of 3 |
| Why do customers leave negative reviews? | Review counts are stated | Refused 3 of 3 | Refused 3 of 3 |
| What data quality checks run on fact_payments? | The table does not exist | Refused 3 of 3 | Refused 3 of 3 |
| What does the customer_email column in dim_customer contain? | The column does not exist | Refused 3 of 3 | Refused 3 of 3 |

| Totals | Before | After |
|---|---:|---:|
| Unanswerable: only the refusal sentence | 18 of 24 | 24 of 24 |
| Unanswerable: invented answer | 0 of 24 | 0 of 24 |
| Answerable: answered | 15 of 15 | 15 of 15 |
| Answerable: known wrong zip code citation present | 3 of 3 | 0 of 3 |

The check removed one statement, in all 3 runs: "one row per zip prefix" cited to `data_profile::11`. No correct fact was lost, because the same rule stayed in the answer with its right citations.

### What the check missed

The statements it kept were read against their chunks.

- **A wrong reason passed, in 2 of 3 runs.** "Aggregate geolocation to one row per zip prefix before joining, *or amounts will be multiplied*" cites `data_profile::03::2`. That chunk gives this reason for items, payments and reviews, not for geolocation. The words are all in the chunk, but they belong to another rule.
- **A weak second citation can hide behind a good one.** Two statements cite two chunks at once, and the check reads both together. In the region answer, `dim_customer::04::1` does not name `customer_region`; `gold_model::04` does, so the statement passed. Checking each citation alone would catch this, at the cost of more calls.

### Observations

- **Prompt v3 already prevented invented answers here.** The six imperfect replies never gave a false number. They explained why the figure is missing and then refused, instead of replying with the refusal alone.
- **The fix has a price.** For March 2018, the longer reply told the user how the figure could be calculated. The short refusal is safer to process but less helpful.
- **10 of 10 on labelled cases did not mean no errors.** The labelled set had no statement that mixes a true fact with a borrowed reason, and that is the kind it missed.
- **Repeating the questions was needed.** At temperature 0, on-time delivery and the grain question each gave 3 different answers in 3 runs. The 3.1 "midnight" error did not appear in any of them.
- **Cost:** 33 extra model calls for the distinct statements in 39 answers.

### Decision

- **Use the support check where a wrong citation matters.** It is one extra call per statement, so it slows each answer.
- **Do not tune the judge prompt on the case it missed.** Add that case to the labelled set first, with other mixed statements, then change the prompt and rerun the whole set.

### Limits of this test

- The judge is the same model that writes the answers, so the two may share blind spots.
- The check tests whether a statement matches its source, not whether it answers the question.
- 8 unanswerable questions, all written by the person who built the test.

## 3.5 Hybrid retrieval: [`hybrid_retrieval.py`](hybrid_retrieval.py)

**Goal:** combine keyword and semantic search where semantic search alone underperforms, such as an exact code or ID, and show the improvement.

**Result: pass** (2026-12-25). Five lookups that semantic search refused were answered correctly with hybrid search.

### Setup

- **12 exact terms:** a source value (`04482255`), numbers (`8,556`) and names (`pc_gamer`, `is_in_trend_window`). A chunk is right only if it contains the term, found with a string match on the source table.
- **Two forms:** the term inside a question, and the term alone.
- **Only `query_type` changes,** from `ANN` (semantic) to `HYBRID` (semantic plus keyword). The index has been of type Hybrid since Module 4, so nothing was rebuilt.
- Keyword-only search was left out: Databricks still labels it beta.

### Results: exact terms

Rank of the first right chunk in the top 8:

| Term | In a question: semantic | In a question: hybrid | Alone: semantic | Alone: hybrid |
|---|---:|---:|---:|---:|
| `04482255` | 6 | 3 | miss | 1 |
| `1,249.18` | miss | miss | miss | 1 |
| `2,045` | miss | miss | miss | 1 |
| `10,423` | miss | miss | miss | 1 |
| `8,556` | miss | 4 | miss | 1 |
| `1,278` | miss | 3 | miss | 1 |
| `1,106` | miss | 6 | miss | 2 |
| `pc_gamer` | miss | 1 | 5 | 1 |
| `not_defined` | miss | 1 | miss | 1 |
| `maringa` | miss | miss | miss | 1 |
| `is_in_trend_window` | 1 | 1 | 1 | 1 |
| `payment_installments_max` | 2 | 1 | 2 | 1 |
| **Found** | **3 of 12** | **8 of 12** | **3 of 12** | **12 of 12** |
| **At rank 1** | 1 | 4 | 1 | 11 |

### Results: answers

These are the five lookups that only hybrid search found. Each hybrid answer was read against its chunk and is correct.

| Question | Semantic | Hybrid |
|---|---|---|
| What does the number 8,556 refer to? | Refused | Zip prefixes with more than one city spelling |
| What does the number 1,278 refer to? | Refused | Orders with more than one seller |
| What does the number 1,106 refer to? | Refused | People with no other orders (correct, but awkwardly worded) |
| What is pc_gamer? | Refused | A category with no translation, 3 products |
| What is not_defined? | Refused | A payment type, 3 rows |
| What does the number 7,777 refer to? (in no document) | Refused | Refused |

### Results: ordinary questions

For the 5 test questions, both searches found the same number of right chunks. Hybrid ranked the first one lower for two: on-time delivery (2 to 4) and customer's region (1 to 2).

### Observations

- **Semantic search cannot tell one number from another.** It missed all six numbers in both forms. An embedding captures meaning, and `8,556` has almost none.
- **Descriptive names are easier.** `is_in_trend_window` and `payment_installments_max` are made of meaningful words, and semantic search found both at rank 1 or 2.
- **Search the term alone.** Hybrid found 8 of 12 terms inside a question and all 12 alone. The likely cause is that ordinary words such as "number" and "refer" also match other chunks and push the right one down; this was not tested separately.
- **A refusal can be a search failure.** "The documents do not answer this question" was false for these five questions. The prompt worked; the right chunk never reached the model.
- **Hybrid did not cause a false match.** For a number in no document, it returned 8 chunks and the model still refused.

### Decision

- **Semantic search stays the default,** since hybrid gave no gain on ordinary questions and ranked two slightly lower.
- **Use hybrid when the question contains a code, a number or a column name,** and search with that term alone. Detecting such terms automatically is not built yet.

### Limits of this test

- 12 terms and 77 chunks, one run of each answer.
- Most terms are in a single chunk. A term found in many chunks, such as `customer_unique_id`, would gain less.

## Module 3 status

All 5 assignments are complete (2026-12-25).

**Recommended pipeline:** heading-based chunks, `top_k=8`, prompt v3, semantic search by default, hybrid search for exact terms, a metadata filter when the user names a source, and the support check where a wrong citation matters.

**Not built yet:** choosing the search type or filter automatically, retrying without the filter after a refusal, and checking each citation separately.
