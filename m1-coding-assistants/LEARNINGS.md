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
