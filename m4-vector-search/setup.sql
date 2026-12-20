-- Module 4: every statement run by hand in Databricks, in the order it was run.
-- The table rows themselves come from build_doc_chunks.py; UI-only steps are
-- recorded as comments with the settings used. Run as the workspace owner.

-- =============================================================================
-- 4.1 End-to-end index build
-- =============================================================================

-- 1. Schema and volume for the source documents (created in Catalog Explorer;
--    these are the SQL equivalents). Upload docs/gold_model.md,
--    docs/data_profile.md and the 7 docs/sttm/*.md files, not _template.md.
CREATE SCHEMA IF NOT EXISTS fde_lab.docs;
CREATE VOLUME IF NOT EXISTS fde_lab.docs.raw;

-- 2. Run build_doc_chunks.py. It creates fde_lab.docs.doc_chunks with Change
--    Data Feed on and writes 85 chunks with MERGE.

-- 3. Keep change files for 30 days (default 7). A triggered sync fails if the
--    change files it needs were cleaned up before it ran.
ALTER TABLE fde_lab.docs.doc_chunks
  SET TBLPROPERTIES ('delta.deletedFileRetentionDuration' = 'interval 30 days');

-- 4. UI: Compute -> AI Search -> Create endpoint
--      Name fde-vs, type Standard.
-- 5. UI: Catalog -> fde_lab.docs.doc_chunks -> Create -> AI Search index
--      Name                      fde_lab.docs.doc_chunks_index
--      Index type                Hybrid
--      Primary key               chunk_id
--      Query payload logging     on
--      Embedding source          Compute embeddings, column content
--      Save computed embeddings  on (fde_lab.docs.doc_chunks_index_writeback_table)
--      Endpoint                  fde-vs
--      Update mode               Triggered
--      Advanced: embedding model databricks-qwen3-embedding-0-6b,
--                columns to index blank (all), no budget policy,
--                no separate query model

-- Checks after the build
SELECT count(*) AS chunks, count(DISTINCT chunk_id) AS ids,
       max(length(content)) AS longest, count(DISTINCT source_doc) AS docs
FROM fde_lab.docs.doc_chunks;                                   -- 85, 85, 1489, 9

SHOW TBLPROPERTIES fde_lab.docs.doc_chunks ('delta.enableChangeDataFeed');  -- true

SELECT version, timestamp, operation,
       operationMetrics.numTargetRowsInserted AS inserted,
       operationMetrics.numTargetRowsUpdated  AS updated,
       operationMetrics.numTargetRowsDeleted  AS deleted
FROM (DESCRIBE HISTORY fde_lab.docs.doc_chunks)
ORDER BY version;

SELECT count(*) AS rows,
       min(size(__db_content_vector)) AS dims_min,
       max(size(__db_content_vector)) AS dims_max,
       count_if(__db_content_vector IS NULL) AS missing_vectors
FROM fde_lab.docs.doc_chunks_index_writeback_table;             -- 85, 1024, 1024, 0

-- =============================================================================
-- 4.2 Freshness test
-- =============================================================================

-- Insert a probe with a fact that appears nowhere else, then time
-- idx.sync() until "What is the freshness test code word?" returns it.
INSERT INTO fde_lab.docs.doc_chunks (chunk_id, source_doc, section, content) VALUES (
  'freshness_probe::01', 'freshness_probe', 'Test',
  'freshness_probe — Test\nThe code word for the vector search freshness test is AMBER-FALCON-42.');

-- Delete it, then time idx.sync() until the search no longer returns it.
DELETE FROM fde_lab.docs.doc_chunks WHERE chunk_id = 'freshness_probe::01';

-- Source and index must both be back to 85 rows.
SELECT (SELECT count(*) FROM fde_lab.docs.doc_chunks) AS source_rows,
       (SELECT count(*) FROM fde_lab.docs.doc_chunks_index_writeback_table) AS writeback_rows;

-- Source and index changes side by side, in time order.
SELECT 'source' AS tbl, version, timestamp, operation
FROM (DESCRIBE HISTORY fde_lab.docs.doc_chunks)
UNION ALL
SELECT 'writeback', version, timestamp, operation
FROM (DESCRIBE HISTORY fde_lab.docs.doc_chunks_index_writeback_table)
ORDER BY timestamp;

-- =============================================================================
-- 4.3 Filtered search
-- =============================================================================

-- 1. Add the metadata column. CREATE TABLE IF NOT EXISTS in the notebook does
--    not change an existing table, so this runs once by hand.
ALTER TABLE fde_lab.docs.doc_chunks ADD COLUMN doc_category STRING;

-- 2. Run build_doc_chunks.py (MERGE updates all 85 rows), then check the values
--    before calling idx.sync(). The first run put the label in content and the
--    text in doc_category, because the schema and the row values were in a
--    different order.
SELECT doc_category, count(*) AS chunks, count(DISTINCT source_doc) AS docs,
       min(length(content)) AS shortest_content
FROM fde_lab.docs.doc_chunks
GROUP BY doc_category
ORDER BY doc_category;                     -- model 15 / 1, profile 13 / 1, sttm 57 / 7

SELECT count_if(NOT startswith(content, concat(source_doc, ' — '))) AS content_without_prefix
FROM fde_lab.docs.doc_chunks;                                   -- 0

-- 3. After rerunning the fixed notebook (MERGE updated 85 again): the text must
--    be identical to what the index embedded before the swap. Run before idx.sync().
SELECT s.source_doc, s.doc_category, count(*) AS chunks,
       count_if(s.content = w.content) AS text_matches_index
FROM fde_lab.docs.doc_chunks s
LEFT JOIN fde_lab.docs.doc_chunks_index_writeback_table w ON s.chunk_id = w.chunk_id
GROUP BY 1, 2
ORDER BY 1;                                       -- chunks = text_matches_index for all 9 docs

-- 4. idx.sync() after the new column failed: the index pipeline deleted all 85
--    rows, then retried every 1.5 to 2 minutes with
--    DELTA_METADATA_MISMATCH (schema mismatch writing __online_index_view).
--    A Delta Sync index keeps the columns it was created with, so the index
--    has to be rebuilt. Writeback rows during the failure (expected 0):
SELECT count(*) AS rows FROM fde_lab.docs.doc_chunks_index_writeback_table;

-- 5. Rebuild.
--    UI: pipeline page -> stop the running update.
--    UI: index page -> menu -> Delete (fde_lab.docs.doc_chunks_index).
--    If the writeback table is left behind (0 rows, old 4-column layout), drop it
--    so the new index can create its own:
SHOW TABLES IN fde_lab.docs LIKE '*writeback*';
DROP TABLE IF EXISTS fde_lab.docs.doc_chunks_index_writeback_table;
--    UI: recreate the index with the settings in 4.1 step 5; columns to index
--    blank (all) now includes doc_category.

-- Checks after the rebuild
DESCRIBE TABLE fde_lab.docs.doc_chunks_index_writeback_table;  -- includes doc_category
SELECT doc_category, count(*) AS chunks
FROM fde_lab.docs.doc_chunks_index_writeback_table
GROUP BY doc_category
ORDER BY doc_category;                                         -- model 15, profile 13, sttm 57

-- =============================================================================
-- 4.4 Index type comparison
-- =============================================================================

-- A. Direct Vector Access index, created from a notebook (2026-12-20 18:12:47).
--    Free Edition accepted it, although Direct Vector Access was expected to be
--    unsupported there:
--      VectorSearchClient().create_direct_access_index(
--          endpoint_name="fde-vs", index_name="fde_lab.docs.doc_chunks_direct",
--          primary_key="chunk_id", embedding_dimension=1024,
--          embedding_vector_column="embedding",
--          schema={"chunk_id": "string", "doc_category": "string",
--                  "content": "string", "embedding": "array<float>"})
--    It appears in Unity Catalog as a FOREIGN table, like the Delta Sync index:
SELECT table_name, table_type, created
FROM fde_lab.information_schema.tables
WHERE table_schema = 'docs'
ORDER BY created;              -- doc_chunks_index and doc_chunks_direct are FOREIGN

--    Rows are pushed from a notebook with upsert(), not synced from a table.
--    The vectors come from the Delta Sync index's writeback table, cast from
--    array<double> to the index's array<float>:
SELECT chunk_id, doc_category, content,
       CAST(__db_content_vector AS ARRAY<FLOAT>) AS embedding
FROM fde_lab.docs.doc_chunks_index_writeback_table;  -- 85 rows to upsert
