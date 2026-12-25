-- Module 3 (RAG): statements run by hand in Databricks, in run order, with the expected result of each check.
-- Module 3 reuses the Module 4 endpoint `fde-vs` and Delta Sync index `fde_lab.docs.doc_chunks_index`.

-- ===================================================================================================
-- 3.1 Step 0: drop the 8 "Open Questions — None" chunks
-- ===================================================================================================
-- Run m4-vector-search/build_doc_chunks.py. Expected log: merge inserted=0 updated=0 deleted=8.

SELECT doc_category, COUNT(*) AS chunks
FROM fde_lab.docs.doc_chunks
GROUP BY doc_category
ORDER BY doc_category;
-- Expected: model 14, profile 13, sttm 50 (77 in all).

SELECT COUNT(*) AS placeholder_chunks
FROM fde_lab.docs.doc_chunks
WHERE section = 'Open Questions';
-- Expected: 0.

-- UI: Catalog > fde_lab.docs.doc_chunks_index > Sync now. Expected: the index shows 77 rows once the sync ends (~45 s).
-- Run on 2026-12-24: 14 / 13 / 50 and no Open Questions sections, as expected.

-- Which chunks state each half of the zip prefix rule (found the wrong citation in the 3.1 answer).
SELECT chunk_id,
       content LIKE '%one row per zip prefix%' AS has_aggregate_rule,
       content LIKE '%Suggested rollup per prefix%' AS has_rollup
FROM fde_lab.docs.doc_chunks
WHERE content LIKE '%one row per zip prefix%' OR content LIKE '%Suggested rollup per prefix%'
ORDER BY chunk_id;
-- Result: the rule is in data_profile::03::2, dim_customer::03 and dim_customer::04::1; the rollup only in data_profile::11.

-- ===================================================================================================
-- 3.2 Chunking comparison
-- ===================================================================================================
-- Run m3-rag/chunking_comparison.py one cell at a time. Section 3 creates the index
-- fde_lab.docs.doc_chunks_compare_index on fde-vs (Delta Sync, Triggered, databricks-qwen3-embedding-0-6b).

-- After section 2, before creating the index:
SELECT strategy, COUNT(*) AS chunks, MAX(length(content)) AS max_chars
FROM fde_lab.docs.doc_chunks_compare
GROUP BY strategy
ORDER BY strategy;
-- Expected: large 26, section 77 (max 1,489), small 90 (max 800), small_overlap 108 (max 800); 301 in all.
-- Run on 2026-12-25: as expected, 301 rows. The index was online about 3 minutes after section 3 started.

-- Why small and large missed facts: which chunks hold each phrase whole.
SELECT strategy, chunk_id,
       content LIKE '%`order_delivered_customer_date` ≤ `order_estimated_delivery_date`%' AS on_time_definition,
       content LIKE '%median latitude and longitude, most frequent city and state%' AS geolocation_rollup
FROM fde_lab.docs.doc_chunks_compare
WHERE content LIKE '%`order_delivered_customer_date` ≤ `order_estimated_delivery_date`%'
   OR content LIKE '%median latitude and longitude, most frequent city and state%'
ORDER BY strategy, chunk_id;
-- Result: the on-time definition is whole only in section (gold_model::03::1) and small_overlap (gold_model::005).
-- The rollup is whole in all four; in small it is in data_profile::012, which was not in the top 8.

-- ===================================================================================================
-- 3.3 Step 0: remove an email address (raw Olist value) from the indexed docs
-- ===================================================================================================
-- docs/sttm/dim_seller.md now has a placeholder of the same length, so no chunk boundary moves.
-- 1. UI: Catalog > fde_lab.docs.raw volume > upload docs/sttm/dim_seller.md, overwriting the old file.
-- 2. Run m4-vector-search/build_doc_chunks.py. Expected log: merge inserted=0 updated=1 deleted=0.
-- 3. UI: doc_chunks_index > Sync now.
-- 4. Run m3-rag/chunking_comparison.py up to section 2 (not section 3), then UI: doc_chunks_compare_index > Sync now.

SELECT 'doc_chunks' AS table_name, COUNT(*) AS chunks_with_email
FROM fde_lab.docs.doc_chunks
WHERE content RLIKE '[A-Za-z0-9._-]+@[A-Za-z0-9-]+[.][a-z]{2,}'
UNION ALL
SELECT 'doc_chunks_compare', COUNT(*)
FROM fde_lab.docs.doc_chunks_compare
WHERE content RLIKE '[A-Za-z0-9._-]+@[A-Za-z0-9-]+[.][a-z]{2,}';
-- Expected: 0 for both.
-- Run on 2026-12-25 after the notebook reruns: 0 and 0 (77 and 301 chunks, unchanged).

-- The placeholder is in the one chunk that held the address.
SELECT chunk_id
FROM fde_lab.docs.doc_chunks
WHERE content LIKE '%<email address of seller>%';
-- Result: dim_seller::04::2.

-- ===================================================================================================
-- 3.3 Metadata-filtered retrieval
-- ===================================================================================================
-- Import m3-rag/rag_pipeline.py and m3-rag/filtered_retrieval.py into the same folder, then run filtered_retrieval.
-- Expected: 14 answers; only the fact_reviews question with doc_category 'profile' is refused.
-- Run on 2026-12-25: as expected. Results are in README.md.

-- ===================================================================================================
-- 3.4 Groundedness check
-- ===================================================================================================
-- Put m3-rag/groundedness_check.py in the same folder as rag_pipeline, then run it (no new tables or indexes).
-- It makes 10 support checks on labelled statements, 39 answers (13 questions x 3 runs), then one support check
-- per distinct cited statement.
-- Expected: unanswerable questions refused in all 24 runs after the check; answerable ones answered in all 15.
-- Run on 2026-12-25: as expected (24 of 24 and 15 of 15); labelled statements 10 of 10; 33 distinct statements checked.

-- Finds the reason the support check wrongly accepted: "or amounts will be multiplied" is about orders, not geolocation.
SELECT chunk_id, content
FROM fde_lab.docs.doc_chunks
WHERE chunk_id = 'data_profile::03::2';
-- Result: the phrase is in the items/payments/reviews rule; the geolocation rule gives no reason.

-- ===================================================================================================
-- 3.5 Hybrid retrieval
-- ===================================================================================================
-- Which chunks hold each exact term (the notebook finds the right chunks the same way).
SELECT t.term, COUNT(c.chunk_id) AS chunks, array_join(sort_array(collect_list(c.chunk_id)), ', ') AS chunk_ids
FROM (
  SELECT explode(array('04482255', '1,249.18', '2,045', '10,423', '8,556', '1,278', '1,106', 'pc_gamer', 'not_defined',
                       'maringa', 'is_in_trend_window', 'payment_installments_max', '7,777')) AS term
) t
LEFT JOIN fde_lab.docs.doc_chunks c ON contains(c.content, t.term)
GROUP BY t.term
ORDER BY chunks, t.term;
-- Expected: 7,777 in 0 chunks (the control); pc_gamer in 2; is_in_trend_window and payment_installments_max in 3; the rest in 1.

-- Put m3-rag/hybrid_retrieval.py in the same folder as rag_pipeline, then run it (no new tables or indexes).
-- Expected: hybrid finds more exact terms than ANN, and 7,777 is refused by both.
-- Run on 2026-12-25: term query as expected. Found in top 8, ANN / HYBRID: in a question 3 / 8 of 12, alone 3 / 12 of 12.
