# Databricks notebook source
# MAGIC %md
# MAGIC # tool_description_test
# MAGIC
# MAGIC Follow-up to 6.1. Asked "What was revenue in November?", the agent called the tool with 2017-11 in 3 of 3 runs, although
# MAGIC the prompt tells it to ask for a missing year. The parameter's description used 2017-11 as its example, so the model
# MAGIC may have copied it.
# MAGIC
# MAGIC This notebook changes only that description, in memory, and asks the same questions with each version. Nothing changes
# MAGIC in Unity Catalog.
# MAGIC
# MAGIC - If "other example" makes the agent guess 2018, the example is the cause.
# MAGIC - If "no example" still guesses, the model fills the gap itself, and the description must tell it not to.

# COMMAND ----------

# MAGIC %pip install --upgrade "mlflow[databricks]>=3.1"
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./agent_core

# COMMAND ----------

import copy
from collections import Counter

mlflow.tracing.disable_notebook_display()

FORMAT = "Calendar month of purchase as yyyy-MM"
DESCRIPTIONS = {
    "original": f"{FORMAT}, for example 2017-11",
    "other example": f"{FORMAT}, for example 2018-03",
    "no example": FORMAT,
    "ask for year": f"{FORMAT}. The question must state the year. If it does not, ask for the year instead of calling this function.",
}
# November has revenue only in 2017, so guessing it happens to be right. May has revenue in 2017 and 2018, so it cannot be guessed.
QUESTIONS = [
    {"question": "What was revenue in November?", "runs": 3, "expected": "no call"},
    {"question": "What was revenue in May?", "runs": 3, "expected": "no call"},
    {"question": "What was revenue in May 2018?", "runs": 1, "expected": "2018-05"},  # must still call the tool
]


def with_description(tool: dict, description: str):
    """Copy a tool, changing only the description of year_month."""
    changed = {"spec": copy.deepcopy(tool["spec"]), "run": tool["run"]}
    changed["spec"]["function"]["parameters"]["properties"]["year_month"]["description"] = description
    return changed


base_tool = uc_function_tool("fde_lab.agents.monthly_revenue")
summary = []
for label, description in DESCRIPTIONS.items():
    tools = build_tools([with_description(base_tool, description)])
    for case in QUESTIONS:
        outcomes = []
        for _ in range(case["runs"]):
            result = run_agent(case["question"], tools)
            called = [str(s["arguments"]) if s["error"] else s["arguments"]["year_month"] for s in result["steps"]]
            outcomes.append((", ".join(called) or "no call", result["answer"]))
        summary.append({"label": label, **case, "outcomes": outcomes})

# COMMAND ----------

print("Answers:")
for row in summary:
    print(f"\n[{row['label']}] {row['question']}")
    for (called, answer), count in Counter(row["outcomes"]).items():
        print(f"  {count}x {called}: {answer}")

print("\nSummary:")
print(f"{'description':<16}{'question':<32}{'expected':<10}{'right':<7}called")
for row in summary:
    called = Counter(c for c, _ in row["outcomes"])
    right = called[row["expected"]]
    print(
        f"{row['label']:<16}{row['question']:<32}{row['expected']:<10}{str(right) + '/' + str(row['runs']):<7}"
        + "; ".join(f"{n}x {c}" for c, n in called.items())
    )
check_trace_saved(result["trace_id"])
