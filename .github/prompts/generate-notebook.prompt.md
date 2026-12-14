---
name: generate-notebook
description: Generate a Databricks notebook for one gold table from its STTM.
argument-hint: target table, e.g. dim_customer or fde_lab.gold.dim_customer
agent: agent
---
<!-- Copilot mirror of .claude/commands/generate-notebook.md. Edit the original, then copy the body here. -->

Generate a python notebook for the target table the user typed after `/generate-notebook`. If no table was given, ask for one before doing anything else.

## Input

- Parse the target table name the user typed in either bare-name format (for example, `dim_customer`) or fully qualified format (for example, `fde_lab.gold.dim_customer`). Use the bare table name for the output filename.
- Read `docs/sttm/<table>.md` first; apply its mapping, transformation rules, joins and data quality checks.
- Read `docs/gold_model.md` for the target table's grain, columns and business definitions; use only those definitions.
- If the STTM and `gold_model.md` disagree, stop and ask.

## Requirements

- Follow `docs/sttm/<table>.md` exactly, and use only its mapping, joins, rules and DQ checks.
- Follow `notebooks/dim_product.py` structure: header with Mapping: … (vN), step() wrapper, read from bronze, DQ checks before the write.
- Hard-code every expected DQ value from the STTM.
- Place cross-table checks by direction:
  - Upstream (the other table loads before this one, for example a fact checking its dimensions): run the check before the write, and fail if that table does not exist.
  - Downstream (the other table loads after this one, for example a dimension checking a fact): run the check after the write, and log it as deferred if that table does not exist yet.
- Don't edit the STTM. If something in it is unclear, stop and ask.
- Do not invent business definitions or mappings when the source evidence is insufficient.
- If `notebooks/<table>.py` already exists, stop and ask before overwriting.
- Read the STTM's version and write it into the header's Mapping: line.

## Verification

- After saving, apply the `validate-notebook` skill's checks.
- For every worked example in the STTM (for example, the city cleaning examples), trace the raw value through the code and show the output. Every example must produce the STTM's expected value.
- Where the Databricks SQL MCP server is available, run read-only queries on bronze that reproduce the transformation for those examples and for each expected DQ value. If it is not available, say so; do not skip silently.
- Fix any syntax error, validation failure or example mismatch, and only then report the generated output file path.

## Output

- Save the generated notebook to `notebooks/<table>.py`, replacing `<table>` with the target table name the user typed.
- Report the output file path, the `validate-notebook` report and the example results.
- List every judgement call the STTM did not spell out, with the choice made and why. If there are none, write "Judgement calls: None".
