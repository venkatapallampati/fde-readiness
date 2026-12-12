# Learnings

| Date | Learning | Action |
|---|---|---|
| 2026-12-09 | Template boilerplate copied into output | Keep templates to placeholders only |
| 2026-12-09 | Created a slash command, added the validate-sttm skill, and defined an STTM template with validation rules. | Verified STTM creation and validation rules, and confirmed that the slash command follows the rules and reads the provided data files during STTM generation. |
| 2026-12-09 | fact_order sttm has is generating worng amount, checked gold_model and updated it | Fix the source of truth (gold_model.md), regenerate, verify. Never hand-patch generated output. |
|2026-12-12| Skills, commands and instructions are tied to the tool's folder layout. Copilot ignored .claude/skills/, and its auto-selected light model skimmed the task. Keep one source and mirror it into each tool's paths, and choose the model manually for validation.| common framework compatability
