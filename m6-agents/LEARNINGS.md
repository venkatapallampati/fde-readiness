# Learnings

| Date | Learning | Action |
|---|---|---|
| 2026-12-25 | The tool description steers the model more than the system prompt did (6.1). "Ask for a missing year" was ignored in the prompt and followed in the description of the input. | Put rules about an input in that input's Unity Catalog comment. Treat comments on tools as code: change them with a test. |
| 2026-12-25 | A right figure can come from a wrong decision (6.1). The agent guessed 2017 for "November", and it was the only November with revenue. "May" exists in two years, so the same guess could mislead. | Score which tools were called and with what input, not only the answer. Pick test questions where a guess cannot be right by luck. |
| 2026-12-25 | My first explanation was only partly right (6.1). I blamed the example "2017-11" in the description, but without an example the model guessed 2022. | Test a cause by changing one thing at a time before fixing it. |
| 2026-12-25 | MLflow only warns when it cannot save a trace (6.1). Every trace was lost while the notebook looked successful, because the notebook's own experiment had been deleted. | Use a named experiment under `/Shared`, and read one trace back early in the run. |
| 2026-12-25 | Databricks kept running an old copy of a shared notebook after I had updated the local file (6.1). The old errors looked like the fix had failed. | After copying a file, search the Databricks notebook for a line that exists only in the new version. |
