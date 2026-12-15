---
table: fde_lab.gold.fact_reviews
layer: gold
domain: reviews
grain: one row per review_id and order_id
primary_key: review_id, order_id
load_type: full
scd_type: 1
source_tables:
  - olist_order_reviews_dataset
owner: TBD
version: 0.2
status: reviewed
---

# Purpose

Provides one analysis-ready record for each review and order pair, with its score, sentiment, comment text and timing. The Portuguese comment text is also an input to later retrieval (RAG) work.

# Mapping

| Target Column | Target Data Type | Source Table.Column | Source Data Type | Transformation Rule | Nullable(Y/N) | Business Definition |
| --- | --- | --- | --- | --- | --- | --- |
| review_id | STRING | olist_order_reviews_dataset.review_id | STRING(32) | Trim whitespace; part of the primary key. | N | Identifier of a review; it can repeat across orders. |
| order_id | STRING | olist_order_reviews_dataset.order_id | STRING(32) | Trim whitespace; part of the primary key. Foreign key to `fact_orders`. | N | Order that was reviewed. |
| review_score | INT | olist_order_reviews_dataset.review_score | INT | Cast to INT. | N | Review score, 1 to 5. |
| review_sentiment | STRING | olist_order_reviews_dataset.review_score | INT | `positive` when the score is 4 or 5, `neutral` when 3, `negative` when 1 or 2. | N | Sentiment class of the review, based on its score. |
| review_comment_title | STRING | olist_order_reviews_dataset.review_comment_title | STRING | See Business Rules: comment cleaning. | Y | Title of the review comment, in Portuguese. |
| review_comment_message | STRING | olist_order_reviews_dataset.review_comment_message | STRING | See Business Rules: comment cleaning. | Y | Text of the review comment, in Portuguese. |
| is_commented | BOOLEAN | olist_order_reviews_dataset.review_comment_message | STRING | True when the cleaned `review_comment_message` is not null, otherwise false. A title alone does not count. | N | Whether the review has a comment message. |
| review_creation_date | DATE | olist_order_reviews_dataset.review_creation_date | TIMESTAMP | `to_date(review_creation_date)`. | N | Calendar date the review was created. |
| review_answer_timestamp | TIMESTAMP | olist_order_reviews_dataset.review_answer_timestamp | TIMESTAMP | Parse per the source parsing rule; no time-zone conversion. | N | When the review was answered. |
| is_latest_for_order | BOOLEAN | olist_order_reviews_dataset.review_answer_timestamp; olist_order_reviews_dataset.review_id; olist_order_reviews_dataset.order_id | TIMESTAMP; STRING(32); STRING(32) | `row_number() OVER (PARTITION BY order_id ORDER BY review_answer_timestamp DESC, review_id DESC) = 1`. | N | Whether this is the order's latest review. |
| etl_load_timestamp | TIMESTAMP | - | - | Set to the transformation run timestamp in UTC. | N | Timestamp when the review fact row was loaded or refreshed. |

# Sources and Joins

| Source Table | Alias | Join Type | Join Key | Cardinality | Filter / Pre-aggregation |
|---|---|---|---|---|---|
| olist_order_reviews_dataset | reviews | Base | review_id, order_id | One row per review and order pair | Keep all 99,224 rows. No joins. |

# Business Rules and Edge Cases

- Source parsing: read from `fde_lab.bronze.olist_order_reviews_dataset`; the bronze loader already handled multi-line comments and embedded quotes. Empty fields are null. Timestamps are strings in the format `yyyy-MM-dd HH:mm:ss`.
- Comment cleaning: remove leading and trailing whitespace, including tabs and line breaks (for example `regexp_replace(value, '^\\s+|\\s+$', '')`), then convert an empty string to null. Spark `trim()` alone removes only spaces. Line breaks inside the text are kept.
- `review_id` alone is not unique: 789 IDs repeat, covering 1,603 rows. All rows are kept.
- 547 orders have more than one review. The latest is chosen by `review_answer_timestamp`, then by highest `review_id`. No order currently ties on the timestamp.
- 85 rows have a `review_creation_date` time of 01:00:00 instead of midnight. Only the date part is kept, so the result is unaffected.
- The latest-review rule is the same one `fact_orders.review_score` uses.
- Apply a full-overwrite, Type 1 load because the source is a static snapshot.

# Data Quality Checks

- Gold row count must equal 99,224, and `review_id` plus `order_id` must be unique and non-null.
- `count(distinct order_id)` must equal 98,673.
- `review_score` must be non-null and between 1 and 5; a null score fails the check.
- `review_sentiment`, `is_commented`, `review_creation_date`, `review_answer_timestamp` and `is_latest_for_order` must be non-null.
- Every string column must equal its own trimmed value.
- `review_sentiment` must be `positive` for 76,470 rows, `neutral` for 8,179 and `negative` for 14,575.
- `review_comment_title` must be null for exactly 87,658 rows, and `review_comment_message` for exactly 58,274 rows.
- `is_commented` must be true for exactly 40,950 rows.
- Exactly 98,673 rows must have `is_latest_for_order` true, one for each reviewed order.
- Every `order_id` must resolve to `fact_orders.order_id` (run after `fact_orders` loads).
- For each reviewed order, `review_score` on the latest row must equal `fact_orders.review_score` (run after `fact_orders` loads).
- Any check failure fails the load.

# Open Questions

- None
