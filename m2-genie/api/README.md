# 2.4 Programmatic access

**Goal:** use the Genie API to start a conversation, ask a follow-up in the same thread and extract the generated SQL, without the Genie UI.

**Result: pass** (2026-12-17).

## Script

[`genie_api_demo.py`](genie_api_demo.py) calls the Genie Conversation API with `requests`:

| Step | Call |
|---|---|
| Start a conversation | `POST /api/2.0/genie/spaces/{space_id}/start-conversation` |
| Wait for the answer | `GET .../conversations/{conversation_id}/messages/{message_id}`, every 2 seconds until `COMPLETED`; stops on `FAILED`, `CANCELLED` or `QUERY_RESULT_EXPIRED`, or after 300 seconds |
| Ask a follow-up | `POST .../conversations/{conversation_id}/messages` (same conversation, so same thread) |
| Get the SQL and answer | the `query` and `text` attachments of the completed message |
| Get the rows | `GET .../messages/{message_id}/attachments/{attachment_id}/query-result` |

Settings come from environment variables only: `DATABRICKS_HOST`, `DATABRICKS_TOKEN` and `GENIE_SPACE_ID`. The space ID is the part of the Genie Agent's browser URL after `/rooms/`; the API uses `spaces` in its path for the same ID. Failed calls report the step and Genie's response body; a query result that did not succeed raises an error instead of printing an empty table.

```powershell
$env:DATABRICKS_HOST = "https://<workspace>.cloud.databricks.com"; $env:GENIE_SPACE_ID = "<id after /rooms/>"; python m2-genie/api/genie_api_demo.py
```

## Results

Run as the workspace owner. Expected values were computed on the gold tables.

| Question | Genie SQL | Rows | Expected |
|---|---|---|---|
| What is total revenue? | `SUM(items_price_total)` on `fact_orders` where `is_delivered = true` | 13,220,248.93 | 13,220,248.93 |
| Break it down by region (follow-up) | Same measure, joined to `dim_customer` on `customer_unique_id`, grouped by `customer_region` | Sudeste 8,648,965.56; Sul 1,900,617.24; Nordeste 1,497,114.09; Centro-Oeste 846,358.19; Norte 327,193.85 | Same |

## Observations

- **The follow-up proves the thread.** "Break it down by region" names neither revenue nor its definition. Genie carried both over from the first question in the same conversation.
- **Use the rows, not the answer text.** The rows are computed in SQL. The text is Genie's summary: "Sudeste accounts for the majority of total revenue" is true (65.4%) but was not computed in SQL. An app or agent built on this API should show the rows and treat the text as commentary.
- **About 13 to 15 seconds per question.** Statuses went `FETCHING_METADATA`, `ASKING_AI`, `PENDING_WAREHOUSE`, `ASKING_AI`, `COMPLETED`: Genie writes the SQL, waits for the warehouse, then writes the summary. A UI on top of it needs a progress indicator.
- **The first run returned 403 Forbidden.** A 403 means the request reached Databricks but the token was refused: a token from another workspace, a host that does not match the token, or a token limited to other APIs. The API path itself was right; a wrong path returns 404.

## Not yet done

Running the script with a token for the Sul-only user from [2.3](../governance/README.md). Expected: 1,900,617.24 and one region row (Sul).
