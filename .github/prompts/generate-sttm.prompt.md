---
name: generate-sttm
description: Generate a Source-to-Target Mapping (STTM) document for one gold table.
argument-hint: target table, e.g. dim_customer or fde_lab.gold.dim_customer
agent: agent
---

<!-- Copilot mirror of .claude/commands/generate-sttm.md. Edit the original, then copy the body here. -->

Generate a Source-to-Target Mapping (STTM) document for the target table the user typed after `/generate-sttm`. If no table was given, ask for one before doing anything else.

## Input

- Parse the target table name in either bare-name format (for example, `dim_customer`) or fully qualified format (for example, `fde_lab.gold.dim_customer`). Use the bare table name for the output filename.
- Read `docs/data_profile.md` first; apply its join rules and data quality notes.
- Read only the CSV header rows in `data/olist/`; take statistics from `docs/data_profile.md` and identify all relevant source columns for the target table.
- Inspect `docs/sttm/_template.md` and `docs/sttm/dim_seller.md` before generating the document.
- Read `docs/gold_model.md` for the target table's grain, columns and business definitions; use only those definitions.

## Requirements
- Follow `docs/sttm/_template.md` exactly, including its structure, headings, and field format.
- Use `docs/sttm/dim_seller.md` only as a style example for tone and mapping detail.
- Map each target field to the appropriate source field(s), transformation logic, data types, and any assumptions.
- Do not invent business definitions or mappings when the source evidence is insufficient.
- Record unresolved or uncertain business definitions as open questions in the document, in the format defined by `docs/sttm/_template.md`.
- Preserve the target table name and source column names exactly as found.
- Do not overwrite an existing STTM. If the file already exists, stop and ask before overwriting.
- Open Questions are for business decisions only. If a question can be answered from `docs/data_profile.md` or a simple count, state the answer as a fact or DQ check instead.
- Set owner: TBD, version: 0.1, status: draft.

## Verification
- After saving, apply the `validate-sttm` skill's checks.
- Review its output, fix any validation failures, and only then report the generated output file path.

## Output
- Save the generated STTM to `docs/sttm/<table>.md`, replacing `<table>` with the target table name.
- Report the output file path after generation.
