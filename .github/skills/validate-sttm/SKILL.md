---
name: validate-sttm
description: Validates STTM (source-to-target mapping) documents in docs/sttm/. Use whenever the user asks whether a mapping or STTM is complete, correct, valid or ready, or asks to review, check or validate one.
---

# Validate STTM

Review the generated STTM and flag any issue that would prevent it from being implemented or verified.

## Validation steps

1. Confirm every target column has either a source column or a documented derivation.
2. Confirm data types are specified for every source and target column and are compatible.
3. Confirm the STTM grain matches the primary key; no grain-changing duplicates or missing key columns are allowed.
4. Verify every referenced source column against the source CSV headers and report misspellings or unavailable columns.
5. Check that all transformations and business rules are explicit and deterministic.
6. Confirm every business term used is defined; add or flag undefined terms.
7. Check that joins identify the source tables, join keys, and relationship cardinality.
8. Identify any missing nullability, default, or transformation details needed for implementation.
9. Recompute every number stated anywhere in the document (Business Rules and Data Quality Checks).
10. Check that each worked example follows from the Business Rules as written, step by step. If an example only works with a step the rules don't state (for example, trimming after a split), flag the missing step.

## Source data

`data/olist/` is gitignored, so file search will not list it. For checks 4 and 9, read the CSVs directly by path, for example with a Python script run in the terminal. Never report the source data as unavailable without trying that first.

## Output

Return a concise validation report containing:
- Start the report with the heading ## validate-sttm report.
- A pass/fail result for each check.
- The affected row or target column.
- A clear issue description and recommended correction.
- Overall pass status only when all required checks pass.
