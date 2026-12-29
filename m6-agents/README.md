# Module 6: Agents

A tool-calling agent for the Olist warehouse. In [Module 3](../m3-rag/README.md) every question followed one fixed path: search, then answer. Here the model decides whether it needs a tool, which one, and with what input.

Platform: Databricks Free Edition. Statements run by hand and UI steps are in [`setup.sql`](setup.sql).

## Summary

| Assignment | Result | Main finding |
|---|---|---|
| 6.1 First tool-calling agent | Pass | 27 of 27 runs correct after one fix. The agent guessed a missing year until the tool's own description told it to ask |
| 6.2 Multi-tool composition | Pass | 32 of 36 runs correct, up from 20. The agent guessed months and made up GMV figures; checks in code stopped both, better wording alone did not |
| 6.3 Evaluation before trust | Not started | |
| 6.4 Tracing and root-cause | Not started | |
| 6.5 Deployment and monitoring | Not started | |

| Object | Name |
|---|---|
| Tool (Unity Catalog function) | `fde_lab.agents.monthly_revenue(year_month)` |
| Tool (document search) | `search_documents(query)`, on the Module 4 index `fde_lab.docs.doc_chunks_index` |
| Chat model | `databricks-meta-llama-3-3-70b-instruct`, temperature 0 |
| MLflow experiment (traces) | `/Shared/fde-readiness-agents` |

## 6.1 First tool-calling agent: [`first_agent.py`](first_agent.py)

**Goal:** register one Unity Catalog function as a tool, and build an agent that correctly decides when to call it and when to answer directly.

**Result: pass** (2026-12-25). 21 of 24 runs were correct at first. After one fix and one extra question, 27 of 27.

### How it works

The shared code is in [`agent_core.py`](agent_core.py). It has changed since: 6.2 added a second tool, two checks and new prompt rules, so rerunning `first_agent.py` today does not repeat the exact conditions below.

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

## 6.2 Multi-tool composition: [`multi_tool_agent.py`](multi_tool_agent.py)

**Goal:** give the agent a second tool, and test it with questions that need each tool separately and questions that need both.

**Result: pass** (2026-12-25). The two questions that ask for a figure and an explanation were right in all 6 runs. Overall 32 of 36 runs passed, up from 20. One harder question still fails, safely: the agent asks the user for a date it could have looked up.

### How it works

- **Second tool:** `search_documents` searches the project documents with the Module 4 index and returns 8 passages. The model writes the search text. It uses hybrid search, because in 3.5 that found every exact term when searched alone.
- **Citations:** statements from a document must cite the passage as `[chunk_id]`.
- **Test:** 12 questions, 3 runs each. The score covers the tools called, the figures, key facts and citations. The answers were also read.

### Results

| Question | Needs | First version | Final |
|---|---|---|---|
| What was revenue in May 2018? | Revenue | 3/3 | 3/3 |
| Compare revenue in May 2018 and June 2018. | Revenue, twice | 3/3 | 3/3 |
| When does a delivery count as late? | Documents | 3/3 | 3/3 |
| How many active sellers are there? | Documents | 0/3 | 3/3 |
| How is the column is_in_trend_window built? | Documents | 3/3 | 3/3 |
| What was revenue in November 2017, and which orders does revenue exclude? | **Both** | 0/3 | 3/3 |
| What was revenue in May 2018, and how does revenue differ from payment value? | **Both** | 2/3 | 3/3 |
| What was revenue in the month when the active customer window starts? | **Both, documents first** | 0/3 | **0/3** |
| What is the difference between a mean and a median? | No tool | 3/3 | 3/3 |
| What was GMV in November 2017? | Say it cannot look it up | 0/3 | 2/3 |
| How many days does a customer have to return an item? | Search, then say it is not documented | 3/3 | 3/3 |
| What was revenue in May? | Ask for the year | 0/3 | 3/3 |

One first-version pass (payment value) was wrong when read, so its true score is 19. The scoring now catches that mistake. The one failed GMV run made an extra revenue call, but its answer was correct: it said GMV for that month is not available and labelled the other figures.

### What went wrong in the first version

- **Made-up figures.** For GMV in November 2017 it gave three different amounts in three runs, such as R$ 1,644,800.00. None is in the documents. The real figure is 1,003,862.14.
- **Guessed months.** It used January 2017 for the active customer window, which starts in October 2017, and reported R$ 111,798.36. That is the real revenue of the wrong month, so it looks believable. For "May" it guessed 2022: the 6.1 fix stopped working once the prompt and tools changed.
- **Gave up without searching,** or answered from the revenue tool's description without a source.

### Two fixes, tested apart

Each fix was tested alone on the 6 questions that had failed, 18 runs each.

| Version | Passed | Guessed months | Made-up GMV figures shown to the user |
|---|---|---|---|
| First version, scored the same way | 1 of 18 | 6 of 6 runs | 3 of 3 runs |
| Wording only: stricter prompt and tool description | 1 of 18 | 6 of 6 runs | 3 of 3 runs |
| Checks in code only | 13 of 18 | None reached the tool | None |
| Both | 14 of 18 | None reached the tool | None |

1. **Before a revenue lookup:** the year must be in the question, or the month in a passage already found. Otherwise the call is stopped and the model is told why.
2. **Before the answer is returned:** every figure and citation must come from a tool result. If not, the answer goes back to the model once, with the problem named. If it is still wrong, the agent says it cannot give a reliable answer.

The wording did help in one way: the agent now searches for sellers and exclusions every time, which the checks alone did not achieve for exclusions.

### Observations

- **A rule that matters belongs in code.** "Never state a figure from memory" was in the prompt for every made-up figure. The model still tries to guess; the checks stop the guess from reaching anyone.
- **A second tool can break the first.** The missing-year questions passed every run in 6.1 and failed every run here, with the same Unity Catalog comment. Every change to the prompt or tools needs a rerun of the old questions.
- **Telling the model what is wrong works.** All 13 answers sent back in the final version came back acceptable, and none had to be withheld.

### Limitations

- **Looking up a date first does not work yet.** After its guess is stopped, the agent asks the user instead of searching. The answer (R$ 648,247.65) is reachable with the two tools. This goes into the 6.3 evaluation.
- **The checks trace figures, not meaning.** A real figure with the wrong explanation passes, as with payment value. Two answers on excluded orders also cite `gold_model::03::2` for details that are in `gold_model::12`. 6.3 adds a groundedness score.
- **Small numbers are not checked.** Whole numbers below 1,000 are ignored, and those below 10,000 when written without a comma.
- **Each answer sent back costs another model call.** In some runs there were pauses of about a minute, probably from rate limits.
- The fixes were tested on the questions that exposed the problems. 6.3 uses new ones.

## Preparation for 6.5: [`deployment_test.py`](deployment_test.py)

**Question:** can Free Edition serve an agent, and can a served agent reach the model, the index and the revenue function?

**Answer (2026-12-25): yes, with one problem.** The test agent was deployed with `agents.deploy` and answered requests.

| Check | In the notebook, as the owner | In the endpoint, as its own identity |
|---|---|---|
| Chat model | ok | ok |
| Document index | ok | ok |
| Revenue, November 2017 | 987,648.07 | **NULL, without an error** |

**Cause:** the row filter from 2.3 shows rows only to the identities listed in `fde_lab.security.region_access`. The endpoint runs under its own service identity, which is not in the list, so it sees no rows. The filter works as designed. The danger is the result: the agent would tell users "there is no data" for every month.

**Adding the endpoint to the list is not a good fix.** The endpoint has one identity for all callers, so a user limited to one region would then get figures for all of Brazil through the agent. Databricks also creates a new identity for each model version, so the entry would need updating after every deployment. The fix is decided in 6.5.
