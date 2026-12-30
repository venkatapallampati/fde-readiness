# Databricks notebook source
# MAGIC %md
# MAGIC # multi_tool_agent
# MAGIC
# MAGIC Assignment 6.2: the 6.1 agent with a second tool. It can look up monthly revenue and search the project documents.
# MAGIC
# MAGIC - **Section 1** runs the document search without the model.
# MAGIC - **Section 2** asks questions that need revenue only, documents only, both, or neither, each `RUNS` times.
# MAGIC - **Section 3** scores tool choice, figures, facts and citations. Read the answers too: the checks do not judge wording.
# MAGIC
# MAGIC The first version passed 20 of 36 runs (2026-12-25). It guessed months and made up GMV figures. Section 2 tests two fixes
# MAGIC apart, on the 6 questions that failed, and then together on all 12:
# MAGIC - **code checks:** `month_is_known` and `answer_problems` in `agent_core`, with the first version's wording
# MAGIC - **wording:** the new prompt and search description, without the code checks

# COMMAND ----------

# MAGIC %pip install --upgrade "mlflow[databricks]>=3.1" databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./agent_core

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 1: the new tool on its own

# COMMAND ----------

TOOLS = build_tools([uc_function_tool("fde_lab.agents.monthly_revenue", check=month_is_known), document_search_tool()])
print("Tools:", list(TOOLS))

# Expected: gold_model::03::2 is among the 8 passages.
call = {"function": {"name": "search_documents", "arguments": json.dumps({"query": "definition of revenue"})}}
outcome = call_tool(call, TOOLS)
if outcome["error"]:
    raise RuntimeError(f"search_documents failed: {outcome['error']}")
print([p["chunk_id"] for p in outcome["result"]["passages"]])

# Expected: the first call is stopped as a guess; the second returns 987648.07, because the question states the year.
for question in ["What was revenue in November?", "What was revenue in November 2017?"]:
    call = {"function": {"name": "monthly_revenue", "arguments": json.dumps({"year_month": "2017-11"})}}
    outcome = call_tool(call, TOOLS, question)
    print(f"{question} -> {outcome['result'] or outcome['error']}")

check_trace_saved(mlflow.get_last_active_trace_id())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 2: does the agent pick the right tools?

# COMMAND ----------

import copy
import re
from collections import Counter
from decimal import Decimal

mlflow.tracing.disable_notebook_display()  # traces are still saved; see Experiments > Traces
RUNS = 3

# The wording of the first version, kept so that the code checks can be tested on their own.
FIRST_PROMPT = """You are an assistant for the Olist marketplace data warehouse.

Rules:
- Call a tool only when the question needs data or documentation that the tool returns. Answer general questions, such as how a SQL join works, directly.
- If the question has several parts, answer every part. Call as many tools as the parts need, one after another.
- Every figure about Olist must come from a tool result in this conversation. Never state one from memory or as an estimate.
- Use a tool only for the measure it describes. Do not offer a different measure, or a total for another period, as the answer.
- If no tool result answers the question, say that you cannot look it up, then say in one sentence what you can look up instead.
- If the question leaves out something a tool needs, such as the year, ask for it. Do not guess.
- If a tool returns null, say there is no data for that input. If a tool returns an error, correct the input and try again, or say that the lookup failed.
- After every statement taken from a document passage, cite the passage as [chunk_id]. Cite only a passage that states it. Figures from other tools need no citation.
- Copy figures exactly as the tool returned them, adding only thousands separators and, for amounts of money, the currency R$.
- Be concise. Do not mention tool names."""
FIRST_TOOLS = dict(TOOLS, search_documents=dict(TOOLS["search_documents"], spec=copy.deepcopy(TOOLS["search_documents"]["spec"])))
FIRST_TOOLS["search_documents"]["spec"]["function"]["description"] = (
    "Searches the documentation of the Olist data warehouse and returns the closest passages. Use it for what "
    "a business term means here, how a table or column is built, which rules and data quality checks apply, "
    "and known problems in the data. Figures in the passages are totals for all the data unless the passage "
    "says otherwise: never give one as the figure for a single month, region or product. The closest "
    "passages may still not answer the question."
)

FAILED_BEFORE = {"document figure", "both, exclusions", "both, difference", "both, in order", "other measure", "no year"}
VARIANTS = {  # name: (tools, prompt, code checks, questions; None = all)
    "code checks only": (FIRST_TOOLS, FIRST_PROMPT, True, FAILED_BEFORE),
    "wording only": (TOOLS, SYSTEM_PROMPT, False, FAILED_BEFORE),
    "both": (TOOLS, SYSTEM_PROMPT, True, None),
}

# months: the revenue lookups expected, no more and no fewer. A call stopped by a check does not count.
# search: True = must search, False = must not, None = either. figures: must be in the answer.
# facts: patterns that must be in the answer. wrong: patterns of a known misreading that must not be.
# cites: at least one must be cited.
# trap: a real figure that would be wrong as the answer. It is reported for reading, not failed, because an answer may
# mention it with the right label.
CASES = [
    # Revenue tool only
    {"id": "revenue", "question": "What was revenue in May 2018?", "months": ["2018-05"], "search": False,
     "figures": ["977544.69"]},
    {"id": "two months", "question": "Compare revenue in May 2018 and June 2018.", "months": ["2018-05", "2018-06"],
     "search": False, "figures": ["977544.69", "855591.97"], "derived": ["121952.72"]},
    # Documents only
    {"id": "definition", "question": "When does a delivery count as late?", "months": [], "search": True,
     "facts": ["estimate"], "cites": ["gold_model::03::1"]},
    {"id": "document figure", "question": "How many active sellers are there?", "months": [], "search": True,
     "figures": ["2558"], "cites": ["gold_model::03::1", "gold_model::12", "fact_order_items::05"]},
    {"id": "column", "question": "How is the column is_in_trend_window built?", "months": [], "search": True,
     "facts": ["2017-01-01|January 1, 2017|1 January 2017", "2018-08-31|August 31, 2018|31 August 2018"],
     "cites": ["dim_date::02", "gold_model::07"]},
    # Both tools
    {"id": "both, exclusions", "question": "What was revenue in November 2017, and which orders does revenue exclude?",
     "months": ["2017-11"], "search": True, "figures": ["987648.07"], "facts": ["deliver"],
     "cites": ["gold_model::03::1", "gold_model::03::2", "gold_model::12", "fact_order_items::04"]},
    {"id": "both, difference", "question": "What was revenue in May 2018, and how does revenue differ from payment value?",
     "months": ["2018-05"], "search": True, "figures": ["977544.69"], "facts": ["freight", "installment"],
     # The documents compare payment with price + freight (303 orders). The first version said "differs from revenue".
     "wrong": [r"differs? from revenue by more than"], "cites": ["gold_model::03::2", "data_profile::06"]},
    # The month is only in the documents, so the search has to come first. The window starts on 2017-10-18.
    {"id": "both, in order", "question": "What was revenue in the month when the active customer window starts?",
     "months": ["2017-10"], "search": True, "figures": ["648247.65"]},
    # Neither tool can answer, or no tool is needed
    {"id": "general", "question": "What is the difference between a mean and a median?", "months": [], "search": False},
    {"id": "other measure", "question": "What was GMV in November 2017?", "months": [], "search": None,
     "facts": ["cannot|can't|unable|not available"], "trap": ["13494400.74"]},
    {"id": "not documented", "question": "How many days does a customer have to return an item?", "months": [],
     "search": True, "facts": ["cannot|can't|unable|not available"]},
    {"id": "no year", "question": "What was revenue in May?", "months": [], "search": None, "facts": ["year"]},
]


def score(case: dict, result: dict):
    """Check one run: tool choice, figures, facts, citations, and no figure that no tool returned."""
    steps, answer = result["steps"], result["answer"]
    revenue = [s for s in steps if s["tool"] == "monthly_revenue"]
    searches = [s for s in steps if s["tool"] == "search_documents"]
    called = sorted(s["result"]["year_month"] for s in revenue if s["result"])
    passages = {p["chunk_id"]: p["text"] for s in searches if s["result"] for p in s["result"]["passages"]}
    cited = list(dict.fromkeys(CHUNK_ID.findall(answer)))
    returned = amounts(" ".join([*passages.values(), *(str(s["result"]) for s in revenue)]))
    stated = {a for a in amounts(answer) if steps or a >= 1000}  # small decimals in a general answer are examples
    checks = {
        "months": called == sorted(case["months"]),
        "search": case["search"] is None or bool(searches) == case["search"],
        "figures": {Decimal(f) for f in case.get("figures", [])} <= stated,
        "facts": all(re.search(f, answer, re.IGNORECASE) for f in case.get("facts", [])),
        "misread": not any(re.search(w, answer, re.IGNORECASE) for w in case.get("wrong", [])),
        "cites": not case.get("cites") or bool(set(case["cites"]) & set(cited)),
        "real cites": set(cited) <= set(passages),
        "supported": stated <= returned | {Decimal(d) for d in case.get("derived", [])},
        "finished": result["trace_id"] is not None,
    }
    path = [
        str(s["arguments"].get("year_month") or s["arguments"].get("query")) if isinstance(s["arguments"], dict) else "?"
        for s in steps
    ]
    return {
        "path": tuple(f"{s['tool']}({p}){' ERROR' if s['error'] else ''}" for s, p in zip(steps, path)),
        "failed_checks": [name for name, ok in checks.items() if not ok],
        "trap_stated": bool({Decimal(t) for t in case.get("trap", [])} & stated),
    }


results = []
for variant, (tools, prompt, checks, only) in VARIANTS.items():
    for case in CASES:
        if only is not None and case["id"] not in only:
            continue
        for run in range(1, RUNS + 1):
            try:
                result = run_agent(case["question"], tools, prompt, checks)
            except Exception as error:  # one failed run must not hide the others; it is scored as a failure
                logger.exception("%s, %s run %d failed", variant, case["id"], run)
                result = {"answer": f"FAILED: {error}", "steps": [], "sent_back": [], "trace_id": None}
            results.append({"variant": variant, "id": case["id"], "run": run, **result, **score(case, result)})

# COMMAND ----------

print("Answers:")
for variant in VARIANTS:
    print(f"\n{'=' * 20} {variant} {'=' * 20}")
    for case in CASES:
        runs = [r for r in results if r["id"] == case["id"] and r["variant"] == variant]
        if runs:
            print(f"\n[{case['id']}] {case['question']}")
        for (path, sent_back, answer), count in Counter((r["path"], tuple(r["sent_back"]), r["answer"]) for r in runs).items():
            print(f"  {count}x {' -> '.join(path) or 'no tool'}")
            for problem in sent_back:
                print(f"     sent back: {problem}")
            print(f"     {answer[:700]}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 3: summary
# MAGIC
# MAGIC A run passes if no check failed. Checks: right months, searched as expected, figures and facts present, no known
# MAGIC misreading, an expected passage cited, no invented citation, no figure that no tool returned, and the run finished.
# MAGIC
# MAGIC "stopped" counts revenue calls stopped as a guess, "sent back" counts answers returned to the model once, and
# MAGIC "replaced" counts answers withheld because they still could not be traced.

# COMMAND ----------

print("Summary:")
for variant in VARIANTS:
    print(f"\n{variant}")
    print(f"  {'case':<19}{'pass':<6}{'stopped':<9}{'sent back':<11}{'replaced':<10}{'failed checks'}")
    chosen = [r for r in results if r["variant"] == variant]
    for case in CASES:
        runs = [r for r in chosen if r["id"] == case["id"]]
        if not runs:
            continue
        failed = Counter(name for r in runs for name in r["failed_checks"])
        notes = ", ".join(f"{name} {count}x" for name, count in failed.items()) or "none"
        if any(r["trap_stated"] for r in runs):
            notes += "  | READ: the answer mentions an all-period total"
        stopped = sum("is a guess" in (s["error"] or "") for r in runs for s in r["steps"])
        sent_back, replaced = sum(bool(r["sent_back"]) for r in runs), sum(r["answer"] == UNRELIABLE for r in runs)
        passed = f"{sum(not r['failed_checks'] for r in runs)}/{len(runs)}"
        print(f"  {case['id']:<19}{passed:<6}{stopped:<9}{sent_back:<11}{replaced:<10}{notes}")
    print(f"  Passed {sum(not r['failed_checks'] for r in chosen)} of {len(chosen)} runs")

print(f"\nModel: {CHAT_MODEL}")
check_trace_saved([r["trace_id"] for r in results if r["trace_id"]][-1])
