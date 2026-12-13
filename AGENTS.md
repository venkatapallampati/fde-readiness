# Project

Shared instructions for every coding assistant. Claude Code reads this through `CLAUDE.md`; GitHub Copilot reads it directly. Edit conventions here, not in the tool-specific files.

## Layout

- `data/olist/` - raw Olist CSVs (gitignored; do not edit)
- `docs/sttm/` - source-to-target mapping (STTM) documents
- `docs/policies/` - return and shipping policies (to be added)
- `.claude/commands/`, `.claude/skills/` - Claude Code slash commands and skills (the originals)
- `.github/prompts/`, `.github/skills/` - GitHub Copilot copies of the same command and skills
- `.claude/agents/` - Claude Code sub-agents file, this is the original
- `.github/agents/` - GitHub Copilot sub-agents,  this file is copy of Claude agents
- `notebooks/` - Databricks PySpark notebooks
- `m1-coding-assistants/` - M1 learnings and assignment notes
- `m2-genie/` - M2 Genie work (SQL, instructions)
- `m3-rag/`, `m4-vector-search/`, `m5-apps/`, `m6-agents/` - later modules

## Project Context

- Olist data warehouse: bronze-to-gold transformations in Databricks.

## Conventions

- **Docs to follow:**
    - Treat `docs/data_profile.md` as the source of truth for data facts and join rules.
    - Create every STTM using the structure and conventions defined in `docs/sttm/_template.md`.
    - Use `docs/gold_model.md` as the source of truth for each table's grain, columns and business definitions.
- **Naming:** Use `snake_case`; prefix dimensions with `dim_` and facts with `fact_`; use the `fde_lab.gold.*` catalog/schema pattern; end date columns with `_date` and start flags with `is_`.
- **Error handling:** Never use bare `except`; include the table name and transformation step in failure messages.
- **Logging:** Use a standard logger in every notebook; log row counts into and out of each transformation.
- **Tool files:** The Claude Code versions in `.claude/` are the originals. When one changes, copy the change to its `.github/` mirror in the same commit.
