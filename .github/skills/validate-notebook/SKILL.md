---
name: validate-notebook
description: Validates Databricks notebooks in notebooks/ against their STTM in docs/sttm/ and the conventions in AGENTS.md. Use whenever the user asks whether a notebook is complete, correct, consistent with its STTM or ready to run, or asks to review, check or validate one.
---

For the notebook and its STTM (`docs/sttm/<table>.md`), check:

1. Every Mapping row exists as an output column with the STTM's type, nullability and transformation rule. No extra columns.
2. Every Sources and Joins row is implemented with the stated join type, key and pre-aggregation; aggregations happen before joins.
3. Every Business Rules item is implemented.
4. Every Data Quality Check is present with the same expected value; the load fails or warns exactly as the STTM says; cross-table checks on upstream tables run before the write and fail if the table is missing; checks on downstream tables run after the write and are logged as deferred if the table does not exist yet.
5. The header's `Mapping:` line names the STTM's current `version`.
6. AGENTS.md conventions: naming, null handling, `step()` wrapper with table and step in failures, no bare `except`, logging with `force=True` and row counts in and out of each step, reads from bronze only, no emails or `/Users/` paths, and a DQ check that each cleaned text column equals its own trim.
7. DQ checks run before the write; the write is a full overwrite to `fde_lab.gold.<table>`.
8. Every worked example in the STTM (for example, a table of raw and cleaned values) produces the expected value when traced through the code. Show each example's raw value, the code's output and the expected value. Where the Databricks SQL MCP server is available, confirm with a read-only query on bronze; otherwise say the check was traced by reading only.

Judge the code against the STTM, not against the code's own comments or reports. A step the STTM does not spell out but an example depends on (for example, trimming after a split) counts as required.

Do not fail a check for either of these:

- The gold table does not exist yet. Before the first run this is expected; verify against bronze instead.
- The table has no physical NOT NULL constraints. The pre-write null checks enforce the STTM's `Nullable = N` columns.

## Output

Start with the heading `## validate-notebook report`, then pass/fail per check, the affected line, the issue and the fix, and the overall status. End with a "Judgement calls" list: every behaviour in the code that the STTM does not spell out, or "None".
