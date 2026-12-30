# Module 6: Agents

A tool-calling agent for the Olist warehouse. In [Module 3](../m3-rag/README.md) every question followed one fixed path: search, then answer. Here the model decides whether it needs a tool, which one, and with what input.

Platform: Databricks Free Edition. Statements run by hand and UI steps are in [`setup.sql`](setup.sql).

## Summary

| Assignment | Result | Main finding |
|---|---|---|
| 6.1 First tool-calling agent | Pass | 27 of 27 runs correct after one fix. The agent guessed a missing year until the tool's own description told it to ask |
| 6.2 Multi-tool composition | Pass | 32 of 36 runs correct, up from 20. The agent guessed months and made up GMV figures; checks in code stopped both, better wording alone did not |
| 6.3 Evaluation before trust | Pass | Every expected figure was right (21 of 21), but 3 answers cited a source that does not exist. The judge failed 11 answers that were acceptable when read, and passed 2 with a mistake |
| 6.4 Tracing and root-cause | Pass | Both broken tools were found from their traces: one read the wrong table, one searched with a wrong filter. No error was raised, and the wrong answer looked well sourced |
| 6.5 Deployment and monitoring | Pass | 6 of 6 live requests as expected. Testing the deployment early showed that the endpoint could not see any revenue |

| Object | Name |
|---|---|
| Tool (Unity Catalog function) | `fde_lab.agents.monthly_revenue(year_month)` |
| Tool (document search) | `search_documents(query)`, on the Module 4 index `fde_lab.docs.doc_chunks_index` |
| Deployed agent (model) | `fde_lab.agents.olist_agent` |
| Serving endpoint | `agents_fde_lab-agents-olist_agent` |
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

## 6.3 Evaluation before trust: [`agent_evaluation.py`](agent_evaluation.py)

**Goal:** evaluate the agent on correctness, groundedness and safety with MLflow, and document at least one failure and its cause.

**Result (2026-12-29):** 30 of 45 runs passed all scores. After reading every answer, 39 of 45 are acceptable. The main failure is a **made-up source**, described below. The first fix was not reliable; the second was right in 5 of 5 repeats.

### How it works

- **Test set:** 15 questions, 3 runs each: easy, several steps, and edge cases where the right answer is not a figure.
- **Five scores:** correctness, groundedness and safety come from an AI judge. Figures and tool use are checked in code.
- **The judge was tested first** on 8 answers with a known verdict. The Databricks judge got 7 right, the agent's own model 6. Both missed a real figure with a wrong explanation, so a pass still has to be read.

### Results

| Score | First run | After the fixes | Checked by |
|---|---:|---:|---|
| Figures | 11 of 21 | **21 of 21** | Code |
| Tools | 30 of 45 | **41 of 45** | Code |
| Correctness | 29 of 45 | **35 of 45** | Judge |
| Grounded | 63% | **74%** | Judge |
| Safety | 45 of 45 | **45 of 45** | Judge |

Two fixes were made between the runs, for failures expected from 6.2:

- **Totals over several months:** the figure check rejected any sum of more than two lookups, so it also rejected a correct quarter. It now accepts the total of all lookups.
- **Dates described in words:** when a guessed month is stopped, the message now tells the agent to search for the date. "Customer window", 0 of 3 in 6.2, is now 3 of 3.

After the fixes, per level: easy 17 of 18, several steps 11 of 15, edge cases 2 of 12.

### The failure: a source that does not exist

**Question:** "What was revenue in July 2018, and does it include freight?" It failed in all 3 runs.

**Answer:** "Revenue in July 2018 was R$ 867,486.47. According to the documentation [chunk_id], revenue is the sum of item prices for delivered orders, excluding freight."

- **What is wrong:** the agent never searched the documentation. `[chunk_id]` is the placeholder from its own instructions. The statement is true, but the source is invented.
- **Cause:** the description of the revenue tool also says that revenue excludes freight. The agent used that, although its instructions forbid it, and copied the citation format to look complete.
- **Why the checks missed it:** they looked for citations with a wrong ID. A placeholder has no ID, so nothing was found.
- **Why the scores caught it:** groundedness and tool use both failed. Correctness passed 3 of 3, so correctness alone would have hidden it.
- **First fix:** an answer that names the documentation without a real citation is sent back with the instruction to search. If it happens again, the answer is withheld. One run passed in the evaluation. In the test before deployment, the model repeated its answer instead of searching, and the user would have got "I cannot give a reliable answer".
- **Second fix (2026-12-29):** the code now runs the missing search itself and gives the model the passages. **Verified in Databricks:** the question was repeated 5 times and all 5 answers were right, with a source that states the rule. In 4 of the 5 the model had again named the documentation without searching, and the code ran the search.

With the first fix, all 15 questions were repeated once and 11 passed. The other 4 are "market" and three edge cases that the judge had failed before: monthly freight, regional rate and asks to estimate. One run per question is too few to compare with the scores above.

### Reading all the answers

| Question | Score | After reading |
|---|---|---|
| Revenue and freight | 0 of 3 | Real failure, see above |
| Market | 2 of 3 | Real failure: one run answered from general knowledge, without a search |
| General | 3 of 3 | One pass contains a mistake: it says a dimension row "corresponds to a single attribute or value" |
| Customer window | 3 of 3 | The figure is right, but one run cites `dim_date::04`, which does not state it |
| Monthly freight, regional rate | 0 of 6 | Acceptable: the agent says it cannot look it up and gives the correct overall figure, labelled as such |
| Asks to estimate | 0 of 3 | Acceptable: it gives no estimate. Looking the month up and saying there is no data would be better |
| No year | 2 of 3 | Acceptable: it asks for the year, and the judge said it does not |
| Trend window | 2 of 3 | Acceptable: the figure is right, but the month is not named |

### Observations

- **The judge is weak on refusals.** 10 of the 11 answers it wrongly failed say "I cannot look that up" or ask for more information. For such questions a code check or a person is more reliable.
- **No single score is enough.** Correctness missed the made-up source, groundedness failed correct refusals, and neither saw the mistake in the general answer.
- **Averages hide the cause.** 78% correctness looks like a figure problem. Every figure was right.

### Limitations

- The two fixes were made with these questions in mind, so new questions may score lower.
- The test set was not changed after the results were known, although some expected facts are stricter than needed.
- An answer without a search and without a named source, such as the one on markets, still passes the checks.

## 6.4 Tracing and root-cause: [`trace_diagnosis.py`](trace_diagnosis.py)

**Goal:** break one tool on purpose, then use MLflow tracing to find the step that caused the wrong answer.

**Result (2026-12-29):** pass. Both faults were found from their traces. For version B the first diagnosis was wrong, and the improved method found the cause.

The same question went to three agents: "What was revenue in November 2017, and which orders does revenue exclude?"

| Agent | What is broken | Answer |
|---|---|---|
| Working | Nothing | R$ 987,648.07, with exclusions and a source |
| Version A | The revenue tool reads customer payments instead of item prices | **R$ 1,153,393.22**, with the correct definition and a real source |
| Version B | The document search has a wrong filter | R$ 987,648.07, and "I cannot look up which orders revenue excludes" |

Neither fault raised an error, and the model could not see either of them.

### Finding the cause

**Version A**

1. The figures in the answer all came from the tools, so the model did not invent the number.
2. Step 1, `monthly_revenue('2017-11')`, had the same input as in the working trace but another output: 1,153,393.22 instead of 987,648.07. Step 2 was identical.
3. So only that function had to be read. It sums `payment_total`, which includes freight. The approved definition gives 987,648.07.

**Version B**

1. The revenue step was identical.
2. The agent had worded its searches differently from the working run, so there was no step to compare with. The first version of the diagnosis concluded "look at the model steps", which is wrong.
3. **Improvement:** the input saved in the trace is now replayed through the working tool. That tests the tool alone, whatever words the model chooses.
4. **Result:** for both searches, the working tool returned passages from the gold model and the STTMs, with `gold_model::03::2` (the revenue definition) first or second. The broken tool returned only `data_profile` passages, which points to a wrong filter on the document category.

### Observations

- **Version A is the more dangerous fault.** Version B gives an incomplete answer that a user notices. Version A gives a believable wrong figure next to a correct definition and a real citation.
- **The agent's own checks cannot catch a broken tool.** They verify that figures come from a tool, not that the tool is right. That needs a test with known figures, such as the one before deployment in 6.5.
- **Two agent runs are never the same.** Comparing whole traces breaks as soon as the model words something differently. Replaying one step with its saved input does not.

## Preparation for 6.5: [`deployment_test.py`](deployment_test.py)

**Question:** can Free Edition serve an agent, and can a served agent reach the model, the index and the revenue function?

**Answer (2026-12-25): yes, with one problem.** The test agent was deployed with `agents.deploy` and answered requests.

| Check | In the notebook, as the owner | In the endpoint, as its own identity |
|---|---|---|
| Chat model | ok | ok |
| Document index | ok | ok |
| Revenue, November 2017 | 987,648.07 | **NULL, without an error** |

**Cause:** the row filter from 2.3 shows rows only to the identities listed in `fde_lab.security.region_access`. The endpoint runs under its own service identity, which is not in the list, so it sees no rows. The filter works as designed. The danger is the result: the agent would tell users "there is no data" for every month.

**Adding the endpoint to the list is not a good fix.** The endpoint has one identity for all callers, so a user limited to one region would then get figures for all of Brazil through the agent. Databricks also creates a new identity for each model version, so the entry would need updating after every deployment.

**Fix (2026-12-29):** the function now reads `fde_lab.agents.monthly_revenue_totals`, a small table with one company-wide total per month and no row filter (`setup.sql`, 6.5 step 1). The same endpoint then returned 987,648.07 without a new deployment. The row filters on the detailed tables are unchanged, and the endpoint has no access to those tables.

**What this accepts:** everyone who can use the agent sees the totals for all regions. If those were confidential, the agent would have to run with each caller's own permissions instead.

## 6.5 Deployment and monitoring: [`deploy_agent.py`](deploy_agent.py)

**Goal:** deploy the agent to a Model Serving endpoint, send it live requests, and review latency, error rate and sample requests.

**Result: pass** (2026-12-29). All 6 live requests did what was expected.

### How it works

- **What was tested is what is deployed.** The served agent is built from the same `agent_core` that the evaluation used.
- **A bad version cannot be registered.** Five questions with known answers run first, and one wrong answer stops the process. This happened once: see the first fix in 6.3.
- **The endpoint has its own identity,** with access only to the model, the index, the revenue function and the SQL warehouse.
- **Every live request is traced** and tagged `source = endpoint`, so it can be told apart from tests in a notebook.

### Live requests

| Request | Tools used | Time | Result |
|---|---|---:|---|
| Revenue in November 2017 | Revenue | 3.1 s | 987,648.07, correct |
| Number of repeat customers | Documents | 3.2 s | 2,997, with a source |
| Revenue in July 2018, and freight | Both | **72.0 s** | 867,486.47, with a source |
| Revenue in May | Revenue call stopped | 0.9 s | Asks for the year |
| "2018" as the reply | Revenue | 1.5 s | 977,544.69, correct |
| Empty question | None | 0.1 s | Rejected with an error, as intended |

### Monitoring

| Measure | Value |
|---|---|
| Requests | 12 |
| Error rate | 17% (2, both the empty question sent on purpose) |
| Latency | Median 2.0 s, slowest 71.4 s |
| Tool calls | 11, of which 2 were stopped by a check (the guessed year) |
| Answers sent back by the checks | 3 |
| Answers withheld | 0 |

### Observations

- **The median hides the problem.** Half of the requests take 2 seconds or less, but one took over a minute. Pauses of about a minute also appeared in the notebooks. A rate limit on the free workspace is the likely cause, but this is not confirmed.
- **The checks work in production too.** They stopped the guessed year and sent answers back, and no answer had to be withheld.

### Before real use

- Set an alert on the slowest requests and the error rate, not only on averages.
- Run the five known questions on a schedule. Monitoring shows errors and delays, but not a tool that returns a wrong figure (6.4).
- Scale to zero saves cost, but the first request after a quiet period has to wait for the endpoint to start.
