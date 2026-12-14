---
name: validate-notebook
description: Validates Databricks notebooks in notebooks/ against their STTM in docs/sttm/ and the conventions in AGENTS.md. Use whenever the user asks whether a notebook is complete, correct, consistent with its STTM or ready to run, or asks to review, check or validate one.
---

For the notebook and its STTM (`docs/sttm/<table>.md`), check:

1. Every Mapping row exists as an output column with the STTM's type, nullability and transformation rule. No extra columns.
2. Every Sources and Joins row is implemented with the stated join type, key and pre-aggregation; aggregations happen before joins.
3. Every Business Rules item is implemented.
4. Every Data Quality Check is present with the same expected value; the load fails or warns exactly as the STTM says; checks marked "run after X loads" are at the end.
5. The header's `Mapping:` line names the STTM's current `version`.
6. AGENTS.md conventions: naming, null handling, `step()` wrapper with table and step in failures, no bare `except`, logging with `force=True` and row counts in and out of each step, reads from bronze only, no emails or `/Users/` paths.
7. DQ checks run before the write; the write is a full overwrite to `fde_lab.gold.<table>`.

## Output

Start with the heading `## validate-notebook report`, then pass/fail per check, the affected line, the issue and the fix, and the overall status.