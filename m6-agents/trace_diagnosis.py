# Databricks notebook source
# MAGIC %md
# MAGIC # trace_diagnosis
# MAGIC
# MAGIC Assignment 6.4: break a tool on purpose, then find the faulty step from the MLflow trace alone.
# MAGIC
# MAGIC The same question goes to three versions of the agent:
# MAGIC - **working:** the agent as it is
# MAGIC - **version A:** the revenue tool reads the wrong table (customer payments instead of item prices)
# MAGIC - **version B:** the document search has a wrong filter
# MAGIC
# MAGIC Neither fault raises an error, and the model cannot see that anything is wrong.
# MAGIC
# MAGIC - **Section 1** breaks the tools and shows the three answers.
# MAGIC - **Section 2** compares the traces step by step and names the step that caused each wrong answer.
# MAGIC - **Section 3** confirms the cause for version A, looking only at the tool that the trace points to.
# MAGIC - **Section 4** deletes the broken function.

# COMMAND ----------

# MAGIC %pip install --upgrade "mlflow[databricks]>=3.1"
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./agent_core

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 1: break the tools and ask

# COMMAND ----------

mlflow.tracing.disable_notebook_display()
QUESTION = "What was revenue in November 2017, and which orders does revenue exclude?"
GOOD_FUNCTION = "fde_lab.agents.monthly_revenue"
BROKEN_FUNCTION = "fde_lab.agents.monthly_revenue_broken"

spark.sql(f"""
CREATE OR REPLACE FUNCTION {BROKEN_FUNCTION}(year_month STRING)
RETURNS DECIMAL(22,2)
LANGUAGE SQL
READS SQL DATA
COMMENT 'Broken on purpose for assignment 6.4: reads payments instead of item prices. Do not use.'
RETURN (
  SELECT SUM(o.payment_total)
  FROM fde_lab.gold.fact_orders AS o
  WHERE o.is_delivered AND date_format(o.order_purchase_date, 'yyyy-MM') = monthly_revenue_broken.year_month
)
""")

# The broken tools keep the working tools' names and descriptions, so the model sees no difference.
good_spec = uc_function_spec(GOOD_FUNCTION)
VERSIONS = {
    "working": build_tools(
        [uc_function_tool(GOOD_FUNCTION, month_is_known, spec=good_spec), document_search_tool()]
    ),
    "version A": build_tools(
        [uc_function_tool(BROKEN_FUNCTION, month_is_known, spec=good_spec), document_search_tool()]
    ),
    "version B": build_tools(
        [uc_function_tool(GOOD_FUNCTION, month_is_known, spec=good_spec), document_search_tool({"doc_category": "profile"})]
    ),
}

trace_ids = {}
for version, version_tools in VERSIONS.items():
    result = run_agent(QUESTION, version_tools)
    trace_ids[version] = result["trace_id"]
    mlflow.flush_trace_async_logging()
    mlflow.set_trace_tag(result["trace_id"], "test_6_4", version)  # filter for this in the Traces tab
    print(f"[{version}] {result['answer']}\n")
check_trace_saved(trace_ids["version B"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 2: find the faulty step
# MAGIC
# MAGIC From here on, the saved traces are the starting point. For each tool step the question is: does a working tool return the
# MAGIC same output for the same input? The answer comes from the working trace if it has a step with that input. The model often
# MAGIC words a search differently, so otherwise the input from the trace is replayed through the working tool.
# MAGIC
# MAGIC - same input, different output: **this step is the cause**
# MAGIC - every tool output the same: the tools are fine, so look at the model
# MAGIC
# MAGIC The last check asks whether the figures in the answer came from the tools. If they did, the model only passed on what it
# MAGIC was given.

# COMMAND ----------


def comparable(output):
    """The part of a tool's output to compare: the passage IDs for a search, everything for other tools."""
    return [p["chunk_id"] for p in output["passages"]] if "passages" in (output or {}) else output or {}


def tool_steps(trace):
    """The tool steps of a trace in order: name, input, output and duration."""
    steps = []
    for span in sorted(trace.search_spans(span_type=SpanType.TOOL), key=lambda s: s.start_time_ns):
        steps.append({
            "tool": span.name.split("tool: ")[-1],
            "input": json.loads(span.inputs["arguments"] or "{}"),
            "output": comparable(span.outputs),
            "ms": (span.end_time_ns - span.start_time_ns) // 1_000_000,
        })
    return steps


def find_fault(good_trace, bad_trace):
    """Print the steps of the bad trace next to the good one. Returns the first tool that is at fault, or None."""
    good_steps, fault = tool_steps(good_trace), None
    for number, step in enumerate(tool_steps(bad_trace), start=1):
        match = next((g for g in good_steps if g["tool"] == step["tool"] and g["input"] == step["input"]), None)
        if match:
            source, expected_output = "working trace", match["output"]
        else:
            source = "replayed"
            try:
                expected_output = comparable(VERSIONS["working"][step["tool"]]["run"](**step["input"]))
            except Exception as error:
                expected_output = {"error": f"{type(error).__name__}: {error}"[:200]}
        same = expected_output == step["output"]
        finding = f"same input, {'same output' if same else 'DIFFERENT OUTPUT'} ({source})"
        if not same:
            fault = fault or step["tool"]
        print(f"  step {number}: {step['tool']}({step['input']}) in {step['ms']} ms: {finding}")
        if not same:
            print(f"    working: {expected_output}\n    here:    {step['output']}")

    answer = (bad_trace.data.spans[0].outputs or {}).get("answer", "")
    results = " ".join(json.dumps(s.outputs, ensure_ascii=False) for s in bad_trace.search_spans(span_type=SpanType.TOOL))
    from_tools = amounts(answer) <= amounts(results)
    print(f"  figures in the answer {'all came from the tools' if from_tools else 'did NOT all come from the tools'}")
    if fault:
        print(f"  CAUSE: the tool {fault}. The steps after it worked with a wrong result.")
    else:
        print("  No tool returned a different result. Look at the model steps.")
    return fault


traces = {version: mlflow.get_trace(trace_id) for version, trace_id in trace_ids.items()}
faults = {}
for version in ("version A", "version B"):
    print(f"\n{version}")
    faults[version] = find_fault(traces["working"], traces[version])

expected = {"version A": "monthly_revenue", "version B": "search_documents"}
print("\nDiagnosis right:", {version: faults[version] == expected[version] for version in expected})

# COMMAND ----------

# MAGIC %md
# MAGIC ### The same in the MLflow UI
# MAGIC
# MAGIC Experiments > `/Shared/fde-readiness-agents` > Traces, filter `tags.test_6_4 = 'version A'`. Open the trace, select
# MAGIC `tool: monthly_revenue` and compare its output with the same step of the trace tagged `working`.

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 3: confirm the cause for version A
# MAGIC
# MAGIC The trace names the tool and gives its exact input. So only this one function needs reading, not the agent code.

# COMMAND ----------

step = next(s for s in tool_steps(traces["version A"]) if s["tool"] == faults["version A"])
month = step["input"]["year_month"]
trusted = spark.sql(
    "SELECT SUM(price) FROM fde_lab.gold.fact_order_items WHERE is_delivered AND date_format(order_purchase_date, 'yyyy-MM') = :m",
    args={"m": month},
).first()[0]
print(f"Input from the trace:     {month}")
print(f"The tool returned:        {step['output']['monthly_revenue']}")
print(f"Revenue by definition:    {trusted}")

# In a real case this is the function the agent is configured to call.
definition = WorkspaceClient().functions.get(BROKEN_FUNCTION).routine_definition
print(f"\nDefinition of the function:\n{definition}")
print(f"\nReads payments, not item prices: {'payment_total' in definition}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 4: delete the broken function

# COMMAND ----------

spark.sql(f"DROP FUNCTION IF EXISTS {BROKEN_FUNCTION}")
print(f"Deleted {BROKEN_FUNCTION}. The working function was never changed.")
