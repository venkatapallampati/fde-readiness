# Databricks notebook source
# MAGIC %md
# MAGIC # agent_core
# MAGIC
# MAGIC The Module 6 agent as definitions only: the model, the prompt, the tools and the loop. It asks nothing when run.
# MAGIC
# MAGIC Use it from a notebook in the same folder, after that notebook has installed `mlflow[databricks]>=3.1`:
# MAGIC `%run ./agent_core`
# MAGIC
# MAGIC The loop: send the question and the tool list to the model; if it asks for a tool, run the tool, send the result back
# MAGIC and ask again; stop when it replies with text. Every model call and tool call is a span in one MLflow trace.

# COMMAND ----------

import json
import logging

import mlflow
from databricks.sdk import WorkspaceClient
from mlflow.deployments import get_deploy_client
from mlflow.entities import SpanType

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("agent_core")
logger.setLevel(logging.INFO)

CHAT_MODEL = "databricks-meta-llama-3-3-70b-instruct"  # any Serving page model that supports tool calling
MAX_MODEL_CALLS = 6  # stops an agent that keeps asking for tools
EXPERIMENT = "/Shared/fde-readiness-agents"  # one place for all Module 6 traces, not tied to a notebook

SYSTEM_PROMPT = """You are an assistant for the Olist marketplace data warehouse.

Rules:
- Call a tool only when the question needs data that the tool returns. Answer general questions, such as what a term means, directly.
- Every figure about Olist must come from a tool result in this conversation. Never state one from memory or as an estimate.
- Use a tool only for the measure it describes. If no tool returns the measure asked for, say that you cannot look it up. Do not offer a different measure as the answer.
- If the question leaves out something a tool needs, such as the year, ask for it. Do not guess.
- If a tool returns null, say there is no data for that input. If a tool returns an error, correct the input and try again, or say that the lookup failed.
- Copy figures exactly as the tool returned them, adding only thousands separators and the currency R$.
- Be concise. Do not mention tool names."""

JSON_TYPES = {"STRING": "string", "DATE": "string", "INT": "integer", "LONG": "integer", "DOUBLE": "number", "BOOLEAN": "boolean"}

llm = get_deploy_client("databricks")
mlflow.set_experiment(EXPERIMENT)

# COMMAND ----------


def uc_function_tool(function_name: str):
    """Build a tool from a Unity Catalog function. The model sees the comments stored in Unity Catalog, not a copy."""
    try:
        info = WorkspaceClient().functions.get(function_name)
        parameters = info.input_params.parameters if info.input_params else []
        properties = {
            p.name: {"type": JSON_TYPES[p.type_name.value], "description": p.comment or ""} for p in parameters
        }
    except Exception as error:
        raise RuntimeError(f"{function_name}: reading the function definition failed") from error

    def run(**arguments):
        if set(arguments) != set(properties):
            raise ValueError(f"expected the arguments {sorted(properties)}, got {sorted(arguments)}")
        named = ", ".join(f"{name} => :{name}" for name in properties)
        value = spark.sql(f"SELECT {function_name}({named}) AS value", args=arguments).first()["value"]  # noqa: F821
        return {**arguments, info.name: None if value is None else str(value)}

    spec = {
        "type": "function",
        "function": {
            "name": info.name,
            "description": info.comment or "",
            "parameters": {"type": "object", "properties": properties, "required": list(properties)},
        },
    }
    return {"spec": spec, "run": run}


def build_tools(tool_list: list[dict]):
    """Index tools by the name the model uses to call them."""
    return {tool["spec"]["function"]["name"]: tool for tool in tool_list}


# COMMAND ----------


def call_model(messages: list[dict], tools: dict):
    """Send the conversation and the tool list to the model; return its message."""
    with mlflow.start_span(name="model", span_type=SpanType.CHAT_MODEL) as span:
        inputs = {
            "messages": messages,
            "tools": [tool["spec"] for tool in tools.values()],
            "temperature": 0.0,
            "max_tokens": 500,
        }
        # Copied through JSON so that messages added later do not change what the trace shows for this call.
        span.set_inputs(json.loads(json.dumps(inputs)))
        try:
            message = llm.predict(endpoint=CHAT_MODEL, inputs=inputs)["choices"][0]["message"]
        except Exception as error:
            raise RuntimeError(f"{CHAT_MODEL}: model call failed") from error
        span.set_outputs(message)
    return message


def call_tool(tool_call: dict, tools: dict):
    """Run one tool call. A failure is logged and returned to the model as an error, so it can correct its input."""
    name, raw = tool_call["function"]["name"], tool_call["function"]["arguments"]
    step = {"tool": name, "arguments": raw, "result": None, "error": None}
    with mlflow.start_span(name=f"tool: {name}", span_type=SpanType.TOOL) as span:
        span.set_inputs({"arguments": raw})
        try:
            if name not in tools:
                raise ValueError(f"unknown tool {name!r}; available: {sorted(tools)}")
            step["arguments"] = json.loads(raw or "{}")
            step["result"] = tools[name]["run"](**step["arguments"])
            logger.info("tool %s(%s) returned %s", name, step["arguments"], step["result"])
        except Exception as error:
            reason = str(error).split("JVM stacktrace:")[0].strip()  # the stack trace is noise to the model
            step["error"] = f"{type(error).__name__}: {reason}"[:500]
            span.set_status("ERROR")
            logger.warning("tool %s(%s) failed: %s", name, raw, step["error"])
        span.set_outputs(step["result"] if step["error"] is None else {"error": step["error"]})
    return step


def run_agent(question: str, tools: dict):
    """Answer one question. Returns the answer, every tool call made, and the trace ID."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question}]
    steps = []
    with mlflow.start_span(name="agent", span_type=SpanType.AGENT) as root:
        root.set_inputs({"question": question})
        for _ in range(MAX_MODEL_CALLS):
            message = call_model(messages, tools)
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                answer = (message.get("content") or "").strip()
                root.set_outputs({"answer": answer})
                return {"question": question, "answer": answer, "steps": steps, "trace_id": root.trace_id}
            messages.append({"role": "assistant", "content": message.get("content"), "tool_calls": tool_calls})
            for tool_call in tool_calls:
                step = call_tool(tool_call, tools)
                steps.append(step)
                content = step["result"] if step["error"] is None else {"error": step["error"]}
                messages.append({"role": "tool", "tool_call_id": tool_call["id"], "content": json.dumps(content)})
        raise RuntimeError(f"agent: no answer after {MAX_MODEL_CALLS} model calls for {question!r}")


def check_trace_saved(trace_id: str):
    """MLflow only logs a warning when it cannot save a trace, so read one back and fail if it is missing."""
    mlflow.flush_trace_async_logging()
    if mlflow.get_trace(trace_id) is None:
        raise RuntimeError(f"{EXPERIMENT}: trace {trace_id} was not saved; see the MLflow warnings above")
    print(f"Traces saved: Experiments > {EXPERIMENT} > Traces (last one: {trace_id})")
