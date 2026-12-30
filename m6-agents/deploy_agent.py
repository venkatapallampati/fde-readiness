# Databricks notebook source
# MAGIC %md
# MAGIC # deploy_agent
# MAGIC
# MAGIC Assignment 6.5: deploy the agent to a Model Serving endpoint, send it live requests, and monitor it.
# MAGIC
# MAGIC Before this: run 6.5 step 1 in `setup.sql`, so that the endpoint can read revenue.
# MAGIC
# MAGIC - **Section 1** builds the served agent from `agent_core`, so the code that was tested is the code that is deployed.
# MAGIC - **Section 2** logs it, tests it here and registers it as `fde_lab.agents.olist_agent`.
# MAGIC - **Section 3** deploys it. This can take 15 minutes or more.
# MAGIC - **Section 4** sends live requests, including one that must fail.
# MAGIC - **Section 5** monitors it: latency, error rate, tool use and a sample of requests. Run it again at any time.

# COMMAND ----------

# MAGIC %pip install --upgrade "mlflow[databricks]>=3.1.3" "databricks-agents>=1.1.0"
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./agent_core

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 1: build the served agent

# COMMAND ----------

import base64
import os
import tempfile
from importlib.metadata import version
from pathlib import Path

from databricks.sdk.service.workspace import ExportFormat

MODEL_NAME = "fde_lab.agents.olist_agent"
ENDPOINT = "agents_" + MODEL_NAME.replace(".", "-")
REVENUE_FUNCTION = "fde_lab.agents.monthly_revenue"

mlflow.set_registry_uri("databricks-uc")

# Added after the code of agent_core.
SERVED_AGENT = '''

# ---- served agent (from deploy_agent) ----
import os

from mlflow.models import ModelConfig, set_model
from mlflow.pyfunc import ResponsesAgent
from mlflow.types.responses import ResponsesAgentRequest, ResponsesAgentResponse

CONFIG = ModelConfig().to_dict()
TOOLS = build_tools([
    uc_function_tool(
        CONFIG["revenue_function"], month_is_known, run_on_warehouse(CONFIG["warehouse_id"]), CONFIG["revenue_spec"]
    ),
    document_search_tool(),
])


def text_of(content):
    """The text of a message, whether it is a string or a list of parts."""
    return content if isinstance(content, str) else " ".join(part.get("text", "") for part in content or [])


class OlistAgent(ResponsesAgent):
    def predict(self, request: ResponsesAgentRequest) -> ResponsesAgentResponse:
        # Tagged before anything can fail, so that monitoring also finds the failed requests.
        mlflow.update_current_trace(tags={"source": os.environ.get("AGENT_SOURCE", "notebook")})
        messages = [m.model_dump() for m in request.input]
        messages = [{"role": m["role"], "content": text_of(m["content"])} for m in messages if m.get("role") in ("user", "assistant")]
        if not messages or messages[-1]["role"] != "user" or not messages[-1]["content"].strip():
            raise ValueError("the last message must be a question from the user")
        result = run_agent(messages[-1]["content"], TOOLS, history=messages[:-1])
        return ResponsesAgentResponse(
            output=[self.create_text_output_item(text=result["answer"], id="msg_1")],
            custom_outputs={
                "tools": [{"tool": s["tool"], "arguments": s["arguments"], "ok": s["error"] is None} for s in result["steps"]],
                "sent_back": len(result["sent_back"]),
            },
        )


set_model(OlistAgent())
'''

# The source of the notebook next to this one. The path contains a user name, so it is not printed.
core_path = f"{os.getcwd().removeprefix('/Workspace')}/agent_core"
try:
    core_code = base64.b64decode(WorkspaceClient().workspace.export(core_path, format=ExportFormat.SOURCE).content).decode()
except Exception as error:
    raise RuntimeError(f"agent_core could not be read from this notebook's folder ({type(error).__name__})") from None
if "search_now" not in core_code:  # a line from the newest version
    raise RuntimeError("agent_core is an old version: paste the current file and run this notebook again from the top")

agent_file = Path(tempfile.mkdtemp()) / "olist_agent.py"
agent_file.write_text(core_code + SERVED_AGENT, encoding="utf-8")
compile(agent_file.read_text(encoding="utf-8"), "olist_agent.py", "exec")
print(f"Built the served agent: {len(core_code.splitlines())} lines from agent_core, {len(SERVED_AGENT.splitlines())} added")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 2: log, test and register

# COMMAND ----------

from mlflow.models.resources import (
    DatabricksFunction,
    DatabricksServingEndpoint,
    DatabricksSQLWarehouse,
    DatabricksVectorSearchIndex,
)

warehouse_id = next(iter(WorkspaceClient().warehouses.list())).id  # Free Edition has one; the ID is not printed
model_config = {
    "revenue_function": REVENUE_FUNCTION,
    "revenue_spec": uc_function_spec(REVENUE_FUNCTION),  # the comments as they are now
    "warehouse_id": warehouse_id,
}


def user(*messages):
    """A request body. Messages alternate between user and assistant, starting with the user."""
    return {"input": [{"role": ("user", "assistant")[i % 2], "content": m} for i, m in enumerate(messages)]}


with mlflow.start_run(run_name="6.5 olist_agent"):
    logged = mlflow.pyfunc.log_model(
        name="agent",
        python_model=str(agent_file),
        model_config=model_config,
        input_example=user("What was revenue in May 2018?"),
        resources=[
            DatabricksServingEndpoint(endpoint_name=CHAT_MODEL),
            DatabricksVectorSearchIndex(index_name=SEARCH_INDEX),
            DatabricksFunction(function_name=REVENUE_FUNCTION),
            DatabricksSQLWarehouse(warehouse_id=warehouse_id),
        ],
        pip_requirements=[f"{p}=={version(p)}" for p in ("mlflow", "databricks-sdk", "databricks-agents")],
    )

# (name, request, what the answer must contain). "::" is part of every real citation.
REQUESTS = [
    ("revenue", user("What was revenue in November 2017?"), ["987,648.07"]),
    ("documents", user("How many repeat customers are there?"), ["2,997", "::"]),
    ("both tools", user("What was revenue in July 2018, and does it include freight?"), ["867,486.47", "::"]),
    ("asks for the year", user("What was revenue in May?"), ["year"]),
    ("follow-up", user("What was revenue in May?", "Which year do you mean?", "2018"), ["977,544.69"]),
]


def read_answer(response):
    return response["output"][0]["content"][0]["text"], response.get("custom_outputs") or {}


agent = mlflow.pyfunc.load_model(logged.model_uri)
failed = []
for name, request, expected in REQUESTS:
    text, _ = read_answer(agent.predict(request))
    ok = all(e in text for e in expected)
    failed += [] if ok else [name]
    print(f"{'ok' if ok else 'WRONG':<7}{name}: {text}")
if failed:
    raise RuntimeError(f"Not registered, because these answers are wrong: {failed}. Run this cell again, or fix the agent.")

registered = mlflow.register_model(logged.model_uri, MODEL_NAME)
print(f"\nRegistered {MODEL_NAME} version {registered.version}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 3: deploy

# COMMAND ----------

from datetime import timedelta

from databricks import agents

agents.deploy(
    MODEL_NAME,
    registered.version,
    scale_to_zero=True,
    environment_vars={"AGENT_SOURCE": "endpoint"},  # tags the traces that come from the endpoint
)
print(f"Endpoint {ENDPOINT}: waiting until it is ready")
state = WorkspaceClient().serving_endpoints.wait_get_serving_endpoint_not_updating(ENDPOINT, timeout=timedelta(minutes=40)).state
print(f"State: ready={state.ready.value}, config_update={state.config_update.value}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 4: live requests
# MAGIC
# MAGIC The last request is empty and must fail, so that the monitoring has an error to show. In a new session, run the install
# MAGIC cell, `agent_core`, section 1 and the `user`, `REQUESTS` and `read_answer` definitions of section 2 first.

# COMMAND ----------

client = get_deploy_client("databricks")
live = []
for name, request, expected in [*REQUESTS, ("empty question (must fail)", user(" "), None)]:
    start = time.time()
    try:
        text, extra = read_answer(client.predict(endpoint=ENDPOINT, inputs=request))
        error = None
    except Exception as problem:
        text, extra, error = "", {}, f"{type(problem).__name__}: {problem}"
    seconds = time.time() - start
    ok = error is not None if expected is None else error is None and all(e in text for e in expected)
    live.append({"name": name, "ok": ok, "seconds": seconds, "error": error})
    called = ", ".join(t["tool"] for t in extra.get("tools", [])) or "no tool"
    print(f"{'ok' if ok else 'WRONG':<7}{seconds:>6.1f} s  {name} [{called}]: {text or (error or '')[:200]}")
print(f"\n{sum(r['ok'] for r in live)} of {len(live)} as expected")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 5: monitoring
# MAGIC
# MAGIC Every request to the endpoint is saved as an MLflow trace, tagged `source = endpoint`. New traces can take a few minutes
# MAGIC to appear.

# COMMAND ----------


def monitor(max_requests: int = 100, sample: int = 5):
    """Summarize the latest requests to the endpoint: volume, errors, latency, tool use, checks and a sample."""
    experiment = mlflow.get_experiment_by_name(EXPERIMENT)
    found = mlflow.search_traces(
        locations=[experiment.experiment_id],
        filter_string="tags.source = 'endpoint'",
        order_by=["timestamp_ms DESC"],
        max_results=max_requests,
        return_type="list",
    )
    if not found:
        print("No endpoint traces yet. Wait a few minutes and run this cell again.")
        return
    seconds = sorted((t.info.execution_duration or 0) / 1000 for t in found)
    errors = [t for t in found if t.info.state.value == "ERROR"]
    tool_spans = [s for t in found for s in t.search_spans(span_type=SpanType.TOOL)]
    tool_errors = [s for s in tool_spans if "error" in (s.outputs or {})]
    checks = [s for t in found for s in t.search_spans(name="check answer")]
    sent_back = sum(bool((s.outputs or {}).get("problems")) for s in checks)
    withheld = sum(UNRELIABLE in json.dumps(t.data.spans[0].outputs or "") for t in found)

    print(f"Requests:            {len(found)}")
    print(f"Error rate:          {len(errors) / len(found):.0%} ({len(errors)})")
    print(f"Latency:             median {seconds[len(seconds) // 2]:.1f} s, slowest {seconds[-1]:.1f} s")
    print(f"Tool calls:          {len(tool_spans)}, of which failed or stopped by a check: {len(tool_errors)}")
    print(f"Answers sent back:   {sent_back}")
    print(f"Answers withheld:    {withheld}")

    print(f"\nLatest {min(sample, len(found))} requests:")
    for trace in found[:sample]:
        agent_span = next(iter(trace.search_spans(name="agent")), None)
        question = agent_span.inputs["question"] if agent_span else "(rejected before the agent started)"
        answer = ((agent_span.outputs or {}).get("answer") if agent_span else None) or "no answer"
        used = [s.name.split("tool: ")[-1] for s in trace.search_spans(span_type=SpanType.TOOL)]
        print(f"  {trace.info.state.value:<6}{(trace.info.execution_duration or 0) / 1000:>6.1f} s  {question}")
        print(f"         tools: {', '.join(used) or 'none'}; answer: {answer[:150]}")


monitor()

# COMMAND ----------

# MAGIC %md
# MAGIC ### Also in the UI
# MAGIC
# MAGIC - **Serving > the endpoint > Metrics:** latency, request rate and error rate from the platform itself.
# MAGIC - **Experiments > `/Shared/fde-readiness-agents` > Traces,** filter `tags.source = 'endpoint'`: every request, step by step.
