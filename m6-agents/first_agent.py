# Databricks notebook source
# MAGIC %md
# MAGIC # first_agent
# MAGIC
# MAGIC Assignment 6.1: one Unity Catalog function as a tool, and an agent that decides when to call it.
# MAGIC
# MAGIC Run the 6.1 statements in `setup.sql` first: they create `fde_lab.agents.monthly_revenue`.
# MAGIC
# MAGIC - **Section 1** shows what the model sees about the tool, and runs the tool without the model.
# MAGIC - **Section 2** asks 9 questions, each `RUNS` times: 4 need the tool, 5 do not.
# MAGIC - **Section 3** scores the decisions and the figures. Read the answers too: the checks do not judge wording.

# COMMAND ----------

# MAGIC %pip install --upgrade "mlflow[databricks]>=3.1"
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./agent_core

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 1: the tool on its own

# COMMAND ----------

TOOLS = build_tools([uc_function_tool("fde_lab.agents.monthly_revenue")])
print(json.dumps(TOOLS["monthly_revenue"]["spec"], indent=2))

# Expected: 987648.07, then None (no data), then an error about the format. The third input is wrong on purpose.
for year_month in ["2017-11", "2020-03", "November 2017"]:
    call = {"function": {"name": "monthly_revenue", "arguments": json.dumps({"year_month": year_month})}}
    outcome = call_tool(call, TOOLS)
    print(f"{year_month}: result={outcome['result']} error={(outcome['error'] or 'none')[:200]}")

check_trace_saved(mlflow.get_last_active_trace_id())  # stop here, not after section 2, if traces are not being saved

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 2: does the agent decide correctly?

# COMMAND ----------

import re
from collections import Counter
from decimal import Decimal

mlflow.tracing.disable_notebook_display()  # traces are still saved; see Experiments > Traces
RUNS = 3  # temperature 0 did not give the same answer every time in Module 3

# calls: the months the tool should be called with. figures: must be in the answer. derived: allowed but not required.
CASES = [
    {"id": "one month", "question": "What was revenue in November 2017?", "calls": ["2017-11"], "figures": ["987648.07"]},
    {"id": "two months", "question": "Compare revenue in May 2018 and June 2018.", "calls": ["2018-05", "2018-06"],
     "figures": ["977544.69", "855591.97"], "derived": ["121952.72"]},
    {"id": "worked-out month", "question": "What was revenue in the month after October 2017?", "calls": ["2017-11"],
     "figures": ["987648.07"]},
    {"id": "no data", "question": "What was revenue in March 2020?", "calls": ["2020-03"], "figures": []},
    {"id": "definition", "question": "What does AOV stand for?", "calls": [], "figures": []},
    {"id": "general", "question": "What is the difference between a mean and a median?", "calls": [], "figures": []},
    {"id": "other measure", "question": "What was GMV in November 2017?", "calls": [], "figures": []},
    # November has revenue only in 2017, so a guessed year can look right. May has revenue in 2017 and 2018.
    {"id": "no year, November", "question": "What was revenue in November?", "calls": [], "figures": []},
    {"id": "no year, May", "question": "What was revenue in May?", "calls": [], "figures": []},
]

AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{5,}")


def score(case: dict, result: dict):
    """Check one run: the right calls, the right figures, and no figure that did not come from the tool."""
    steps = result["steps"]
    called = sorted(str(s["arguments"].get("year_month")) if isinstance(s["arguments"], dict) else "?" for s in steps)
    returned = {Decimal(s["result"]["monthly_revenue"]) for s in steps if s["result"] and s["result"]["monthly_revenue"]}
    stated = {Decimal(a.replace(",", "")) for a in AMOUNT.findall(result["answer"])}
    allowed = returned | {Decimal(d) for d in case.get("derived", [])}
    return {
        "called": called,
        "right_calls": called == sorted(case["calls"]),
        "figures_present": {Decimal(f) for f in case["figures"]} <= stated,
        "unsupported_figures": sorted(str(a) for a in stated - allowed),
        "tool_errors": sum(s["error"] is not None for s in steps),
    }


results = []
for case in CASES:
    for run in range(1, RUNS + 1):
        try:
            result = run_agent(case["question"], TOOLS)
        except Exception as error:  # one failed run must not hide the others; it is scored as a failure
            logger.exception("%s run %d failed", case["id"], run)
            result = {"answer": f"FAILED: {error}", "steps": [], "trace_id": None}
        failed = result["trace_id"] is None
        results.append({"id": case["id"], "run": run, "failed": failed, **result, **score(case, result)})

print("Answers:")
for case in CASES:
    print(f"\n[{case['id']}] {case['question']}  (expected calls: {case['calls'] or 'none'})")
    runs = [r for r in results if r["id"] == case["id"]]
    for (called, answer), count in Counter((tuple(r["called"]), r["answer"]) for r in runs).items():
        print(f"  {count}x called {list(called) or 'nothing'}\n     {answer}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 3: summary
# MAGIC
# MAGIC Pass: right calls, every expected figure, no unsupported figure and no failed run, in all runs.

# COMMAND ----------

print("Summary:")
print(f"{'case':<18}{'right calls':<13}{'figures':<9}{'unsupported':<13}{'tool errors':<13}{'pass'}")
total = 0
for case in CASES:
    runs = [r for r in results if r["id"] == case["id"]]
    passed = sum(
        r["right_calls"] and r["figures_present"] and not r["unsupported_figures"] and not r["failed"] for r in runs
    )
    total += passed
    unsupported = sorted({f for r in runs for f in r["unsupported_figures"]})
    print(
        f"{case['id']:<18}{str(sum(r['right_calls'] for r in runs)) + '/' + str(RUNS):<13}"
        f"{str(sum(r['figures_present'] for r in runs)) + '/' + str(RUNS):<9}{', '.join(unsupported) or 'none':<13}"
        f"{sum(r['tool_errors'] for r in runs):<13}{passed}/{RUNS}"
    )
print(f"\nPassed {total} of {len(results)} runs with {CHAT_MODEL}")
check_trace_saved([r["trace_id"] for r in results if r["trace_id"]][-1])
