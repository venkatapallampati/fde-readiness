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
- **Null handling:** A derived flag is null when an input it depends on is null (unknown), never false.
- **Text output:** Every cleaned string column must equal its own `trim()`; trim again after any split or replace, and add a DQ check for it.
- **Error handling:** Wrap each transformation step so any failure is re-raised with the table name and step. Never use bare `except`.
- **Logging:** Use a standard logger configured so INFO messages appear in notebook output (for example `logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)`); log row counts into and out of each transformation.
- **Tool files:** The Claude Code versions in `.claude/` are the originals. When one changes, copy the change to its `.github/` mirror in the same commit.
- **Scope:** Change only the files the request needs. Never edit `docs/gold_model.md` or `docs/sttm/` unless the request asks for it. If a request needs a column that isn't in the gold model, stop and ask.
- **Source layer:** New notebooks read from the lowest layer that has the cleaned columns they need. Never read raw CSVs outside bronze loaders.
- **Privacy:** Never write email addresses, user names or `/Users/...` workspace paths into code, docs or logs. Use relative notebook paths.
- **Bug fixes:** Reproduce the bug with a live query before editing. State the cause and the proposed fix before applying it. After the fix is deployed, verify with a query. Never report a fix as done without that verification.
- **Manual SQL:** Record every statement run by hand in Databricks in the module's own folder (for example `m4-vector-search/setup.sql`), in the order it was run, with the expected result of each check query. Record UI-only steps as comments with the settings chosen. Add each statement in the same session it is run.
- **Spec version:** Each notebook header names the STTM version it implements. When the STTM version changes, update the notebook header in the same commit.
