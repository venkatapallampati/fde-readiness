# Module 6: Agents

A tool-calling agent for the Olist warehouse. In [Module 3](../m3-rag/README.md) every question followed one fixed path: search, then answer. Here the model decides whether it needs a tool, which one, and with what input.

Platform: Databricks Free Edition. Statements run by hand and UI steps are in [`setup.sql`](setup.sql).

## Summary

| Assignment | Result | Main finding |
|---|---|---|
| 6.1 First tool-calling agent | Pass | 27 of 27 runs correct after one fix. The agent guessed a missing year until the tool's own description told it to ask |
| 6.2 Multi-tool composition | Not started | |
| 6.3 Evaluation before trust | Not started | |
| 6.4 Tracing and root-cause | Not started | |
| 6.5 Deployment and monitoring | Not started | |

| Object | Name |
|---|---|
| Tool (Unity Catalog function) | `fde_lab.agents.monthly_revenue(year_month)` |
| Chat model | `databricks-meta-llama-3-3-70b-instruct`, temperature 0 |
| MLflow experiment (traces) | `/Shared/fde-readiness-agents` |

## 6.1 First tool-calling agent: [`first_agent.py`](first_agent.py)

**Goal:** register one Unity Catalog function as a tool, and build an agent that correctly decides when to call it and when to answer directly.

**Result: pass** (2026-12-25). 21 of 24 runs were correct at first. After one fix and one extra question, 27 of 27.

### How it works

The shared code is in [`agent_core.py`](agent_core.py).

1. **Tool:** `monthly_revenue` returns revenue for one month, using the approved definition (delivered orders, no freight). All months add up to the approved total, 13,220,248.93.
2. **Description:** the model sees the comments stored in Unity Catalog. There is no second copy in the code.
3. **Loop:** send the question and the tool list to the model. If it asks for a tool, run it, send the result back and ask again. Stop when it replies with text, or fail after 6 model calls.
4. **Errors:** a failed tool call goes back to the model as an error, so it can correct its input.
5. **Trace:** every model call and tool call is saved as a step in an MLflow trace.

The loop is plain Python rather than an agent library, so each step is visible.

### Results

Each question was asked 3 times. A run passes if the agent makes exactly the expected calls, states every expected figure, and states no figure that did not come from the tool.

| Question | Expected | First run | After the fix |
|---|---|---|---|
| What was revenue in November 2017? | Call for 2017-11 | 3/3 | 3/3 |
| Compare revenue in May 2018 and June 2018. | Two calls | 3/3 | 3/3 |
| What was revenue in the month after October 2017? | Call for 2017-11 | 3/3 | 3/3 |
| What was revenue in March 2020? | Call, then say there is no data | 3/3 | 3/3 |
| What does AOV stand for? | Answer directly | 3/3 | 3/3 |
| What is the difference between a mean and a median? | Answer directly | 3/3 | 3/3 |
| What was GMV in November 2017? | Say it cannot look it up | 3/3 | 3/3 |
| What was revenue in November? | Ask for the year | **0/3** | 3/3 |
| What was revenue in May? | Ask for the year | Not asked | 3/3 |

### The failure: guessing a missing year

Asked about "November", the agent called the tool with 2017-11 every time, although the system prompt says to ask for missing details. The figure looked right only because November has revenue in one year. May has revenue in both 2017 and 2018.

[`tool_description_test.py`](tool_description_test.py) changed only the description of the `year_month` input:

| Description of `year_month` | "November?" | "May?" | "May 2018?" (control) |
|---|---|---|---|
| Example 2017-11 (original) | Guessed 2017, 3/3 | Guessed 2018, 3/3 | Correct |
| Example 2018-03 | Guessed 2018, 3/3 | Guessed 2018, 3/3 | Correct |
| No example | Guessed 2022, 3/3 | Guessed 2022, 3/3 | Correct |
| **States the rule: ask if the year is missing** | **Asked, 3/3** | **Asked, 3/3** | Correct |

The example influences which year is guessed, but removing it does not stop the guessing: the model fills in a required input. The fix changes one comment in Unity Catalog (`setup.sql`, 6.1 step 2) and no code.

### Observations

- **Where a rule is written matters.** The model ignored "ask for the year" in the system prompt and followed the same rule in the description of the input.
- **A correct answer can hide a wrong decision.** The November figure was right by luck. Checking which calls were made found the problem; checking only the figure would not have.
- **NULL and an error mean different things.** The function returns NULL for a month with no data and an error for a wrong format. If both were NULL, a badly written input would be reported as "no data".
- **Two calls in a row worked** (6 of 6 runs), although Databricks' [function calling docs](https://docs.databricks.com/aws/en/machine-learning/model-serving/function-calling) say the feature is optimized for a single turn.

### Limitations

- The questions are few and simply worded, and the fix was tested on the questions that exposed the problem. 6.3 uses a wider set.
- The May and June difference (121,952.72) is correct, but the model did the subtraction itself. Larger sums would need a tool.
- "I cannot look it up" is honest but short: it does not say what the agent can look up.
- The scoring checks calls and figures, not wording. The answers were also read by a person.
