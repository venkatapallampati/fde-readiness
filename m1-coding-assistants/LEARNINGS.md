# Learnings

| Date | Learning | Action |
|---|---|---|
| 2026-12-09 | Template boilerplate copied into output | Keep templates to placeholders only |
| 2026-12-09 | Created a slash command, added the validate-sttm skill, and defined an STTM template with validation rules. | Verified STTM creation and validation rules, and confirmed that the slash command follows the rules and reads the provided data files during STTM generation. |
| 2026-12-09 | fact_order sttm has is generating worng amount, checked gold_model and updated it | Fix the source of truth (gold_model.md), regenerate, verify. Never hand-patch generated output. |
|2026-12-12| Skills, commands and instructions are tied to the tool's folder layout. Copilot ignored .claude/skills/, and its auto-selected light model skimmed the task. Keep one source and mirror it into each tool's paths, and choose the model manually for validation.| common framework compatability|
|2026-12-12|Copilot reads skills from .github/skills/, not .claude/skills/, and it reads AGENTS.md but not CLAUDE.md. Only the skill row or the "Read skill" step proves a skill ran. Matching output headings only shows its instructions were followed. Widening check 9 caught the 303 vs 576 wording that earlier runs had passed. Fix the source of truth and regenerate. The is_delivered gap only came to light because the generator recorded it as an open question rather than inventing an answer.| Corrections and setup validations|
|2026-12-12|A subagent can run on a different model. The agent file's output format beat the delegation prompt. The main thread received only the compressed result. | Subagent lessons|
|2026-12-13| The same prompt in a fresh session can behave differently, for example asking questions one time and guessing the next.When a rule stays implicit, a later run eventually guesses it wrong. Write it into AGENTS.md.Spark doesn't evaluate anything until an action like .count() runs, so a try block around building a DataFrame catches nothing, and failures get blamed on whichever later step calls the action. Run an action inside each step| Coding standards validation|
|2026-12-13|The tool name is execute_sql_read_only. Your scoped token is doing its job: the assistant can read, but it can't change tables.
Before the connection worked, Claude Code wouldn't make up an answer ("design figure, not a live count"). Once connected, it answered from data. That before-and-after is the evidence for 1.6.
Model choice: Copilot again auto-picked MAI Code 2 Flash. That was fine for a lookup like this. Its "1 tool call skipped" step is worth expanding to see what it tried first.
The setup lessons:
The two tools need different config files: mcpServers with ${VAR} for Claude Code, servers with ${env:VAR} for VS Code.
Pasting the warehouse path where the hostname belongs causes ENOTFOUND.
VS Code has to be fully restarted to pick up a new environment variable.|databricks MCP|
|2026-12-13|with the Module 1 lessons not yet recorded, while they're fresh:
The test pattern from 1.4 and 1.5: when a run goes wrong, write the rule into AGENTS.md, and the next run changes.
Copilot's auto-selected light model made edits to resolve a conflict between rules, where a stronger model would have asked.
The scoped read-only token.
Keeping a local-only commit on main causes a merge conflict on the next pull.|Module 1 end.|
|2026-12-14| Added generate notebook command, valdate-notebook skills| Module 1.|
|2026-12-14| Copilot's `dim_seller` notebook split the city text but didn't trim the parts afterwards. The STTM didn't say to, and the existing DQ checks didn't catch it. | Added the Text output rule to AGENTS.md (trim again after any split or replace, with a DQ check), raised the STTM to v0.3, and made generation trace the STTM's examples through the code. |
|2026-12-15| A cross-table check depends on load order. If the other table loads first (for example a dimension that `fact_orders` uses), its missing table is an error. If it loads later, a missing table is expected on the first run. | Upstream checks run before the write and fail if the table is missing. Downstream checks run after the write and log "deferred" if the table is missing. The rule is in `generate-notebook` and `validate-notebook`. |
|2026-12-15| Copilot's `validate-notebook` failed `fact_orders` because the gold table didn't exist yet and because there were no physical NOT NULL constraints. Neither is a real defect: the null checks before the write enforce `Nullable = N`. | Told the skill what not to fail. Review a FAIL before acting on it. |
|2026-12-15| A warning-only check that always logs WARNING trains people to ignore warnings. | Log INFO when the actual count matches the expected value and WARNING otherwise (`dim_seller`, `fact_order_items`). |
|2026-12-15| Cross-validating between the tools found real gaps in both directions. Claude Code's review of Copilot's `fact_reviews` found that blank IDs weren't turned into null and that the score and dates were cast before cleaning. Copilot's validation confirmed the STTM numbers against bronze. | Generate in one tool and validate in the other. Recompute expected values from the source independently. |