---
name: generate-comments
description: Generate Unity Catalog table and column comments for one gold table from its STTM, for Genie.
argument-hint: target table, e.g. fact_orders or fde_lab.gold.fact_orders
agent: agent
---
<!-- Copilot mirror of .claude/commands/generate-comments.md. Edit the original, then copy the body here. -->

Generate Unity Catalog table and column comments for the gold table the user typed after `/generate-comments`, so Genie can read the business meaning from the schema. If no table was given, ask for one before doing anything else.

## Input

- Parse the target table name the user typed in either bare-name format (for example, `fact_orders`) or fully qualified format (for example, `fde_lab.gold.fact_orders`). Use the bare table name for the output filename.
- Read `docs/sttm/<table>.md` first: its Purpose, grain, primary key, Mapping (column names, types, nullability, business definitions) and Business Rules.
- Read `docs/gold_model.md` for the table's grain and the Business Definitions table.
- If the STTM and `gold_model.md` disagree, stop and ask.
- If the STTM's `status` is not `reviewed` or `approved`, stop and ask.

## Requirements

- **Table comment.** One `COMMENT ON TABLE fde_lab.gold.<table> IS '...'` statement. It says:
  - what the table holds and its grain, for example "One row per order, in any status."
  - its primary key
  - the questions it answers, taken from the STTM's Purpose
- **Column comments.** One `ALTER TABLE fde_lab.gold.<table> ALTER COLUMN <column> COMMENT '...'` statement per column, in Mapping order. Every Mapping row gets exactly one comment, and no other columns are commented. Each comment:
  - starts with the STTM's Business Definition
  - names the column's unit or allowed values where the STTM gives them, for example "BRL", "calendar days" or "1 to 5"
  - says what null means when the column is nullable, for example "Null when the order is not delivered."
  - names the target column for a foreign key, for example "Joins to dim_customer.customer_unique_id." State each foreign key once: if the Business Definition already names it, do not add it again.
- **Business terms.** For each gold model Business Definition that uses one of this table's columns, add the rule to that column's comment in one sentence. For example: "Count customers with this column, never customer_id." When a term filters rows, name the flag column and its value, not just the term or the status text. For example: "Revenue: sum where is_delivered = true." and "GMV: sum where is_canceled_or_unavailable = false.", not "Revenue on delivered orders."
- **Placement.** Put each business term on the one column it counts or sums, and state its filter columns and values there. For example: Revenue, GMV and AOV on `items_price_total`; Customer, Repeat customer and Active customer on `customer_unique_id`; On-time delivery, Late delivery and the on-time delivery rate on `is_on_time`. Filter columns and raw columns only point to that column, for example "Used to filter Revenue; see items_price_total." Leave out terms that the gold model computes from another table (for example, Active seller belongs to `fact_order_items`, not `fact_orders`). If the STTM and the gold model say the same thing, write it once.
- **Exact definitions.** Copy the aggregation and boundaries of a business term exactly from `docs/gold_model.md`; never paraphrase them. Write "count distinct customer_unique_id", not "count customer_unique_id", and "order_purchase_date from 2017-10-18 to 2018-10-17 inclusive", not "the 12 months ending 2018-10-17".
- **Raw columns a flag replaces.** When a flag column implements a definition from a raw column (for example, `is_delivered` and `is_canceled_or_unavailable` from `order_status`), the raw column comment points to the flag: "For delivered or canceled orders use is_delivered or is_canceled_or_unavailable, not this column." Point a timestamp column to its date column for date filters: "For date filters and time windows use order_purchase_date."
- **As-of date.** For every date or timestamp column that relative periods are measured on (for example, purchase dates), add: "Measure last N days or months from the as-of date 2018-10-17, never current_date()." Take the date from `docs/gold_model.md`.
- **Traps.** Where a Business Rule warns against a wrong calculation, say it in the column comment. For example: "Not revenue." on `payment_total`, or "Compare dates, not timestamps." on `is_on_time`.
- **No figures.** Do not put row counts, metric values or expected DQ values in comments. Genie should query the data, not quote a number from the schema. Numbers that are part of a definition are fine, for example "1 to 5", "12 months" or the as-of date 2018-10-17.
- **Style.** Plain sentences, at most 500 characters per comment. Use plain ASCII only: write "divided by", "<=" and ">=", not symbols such as ÷, ≤ or ≥. Use only gold model terms. Do not use apostrophes or single quotes inside comment text; rephrase instead (for example "the order status", not "the order's status").
- **Scope.** Don't edit the STTM or `gold_model.md`. Do not invent definitions: if a column has no Business Definition, stop and ask.
- If `m2-genie/comments/<table>.sql` already exists, stop and ask before overwriting.
- **Privacy.** No email addresses, user names or `/Users/...` paths.

## File format

```sql
-- Comments for fde_lab.gold.<table>
-- Source: docs/sttm/<table>.md (v<version>), docs/gold_model.md (v<version>)
-- Re-runnable: every statement replaces the existing comment.

COMMENT ON TABLE fde_lab.gold.<table> IS '...';

ALTER TABLE fde_lab.gold.<table> ALTER COLUMN <column> COMMENT '...';
```

## Verification

- Compare the file with the STTM Mapping. Each Mapping column must appear exactly once, in Mapping order, with no extra columns. Report the counts.
- Check that no comment is over 500 characters, contains a single quote or a non-ASCII character, or contains a row count or metric value. List every number that appears in a comment, with the definition it comes from.
- Check that no foreign key is stated twice, that every filtering business term names its flag column and value, and that every date or timestamp column used for relative periods carries the as-of date sentence.
- Check that every business-term sentence matches the aggregation and boundaries in `docs/gold_model.md` word for word, and that every raw column a flag or date column replaces points to it. Check that each business term appears in full on exactly one column, the one it counts or sums, and nowhere in a table the gold model does not compute it from.
- Where the Databricks SQL MCP server is available, run `DESCRIBE TABLE fde_lab.gold.<table>` (read-only) and confirm that every commented column exists in the live table. If the server is not available, say so; do not skip silently. Do not run the comment statements: the user runs them.
- Fix any failure, and only then report.

## Output

- Save to `m2-genie/comments/<table>.sql`, replacing `<table>` with the target table name the user typed.
- Report the file path, the verification results and the column count.
- List every judgement call the STTM and gold model did not spell out (for example, which trap you added to which column), with the choice made and why. If there are none, write "Judgement calls: None".
