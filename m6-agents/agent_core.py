# Databricks notebook source
# MAGIC %md
# MAGIC # agent_core
# MAGIC
# MAGIC The Module 6 agent as definitions only: the model, the prompt, the tools and the loop. It asks nothing when run.
# MAGIC
# MAGIC Use it from a notebook in the same folder, after that notebook has installed `mlflow[databricks]>=3.1`:
# MAGIC `%run ./agent_core`
# MAGIC
# MAGIC `deploy_agent.py` (6.5) puts this same code into the served agent, so what is tested is what is deployed. A served agent
# MAGIC has no Spark session: it runs the revenue function through a SQL warehouse (`run_on_warehouse`).
# MAGIC
# MAGIC The loop: send the question and the tool list to the model; if it asks for a tool, run the tool, send the result back
# MAGIC and ask again; stop when it replies with text. Every model call and tool call is a span in one MLflow trace.
# MAGIC
# MAGIC Two checks are made in code, because the model broke the same rules when they were only in the prompt (6.2):
# MAGIC - before the revenue tool runs, the month must come from the question or from a document (`month_is_known`)
# MAGIC - before the answer is returned, its figures and citations must come from tool results (`answer_problems`)

# COMMAND ----------

import json
import logging
import re
import time
from decimal import Decimal
from itertools import permutations

import mlflow
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem
from mlflow.deployments import get_deploy_client
from mlflow.entities import SpanType

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("agent_core")
logger.setLevel(logging.INFO)

CHAT_MODEL = "databricks-meta-llama-3-3-70b-instruct"  # any Serving page model that supports tool calling
MAX_MODEL_CALLS = 8  # stops an agent that keeps asking for tools
SEARCH_INDEX = "fde_lab.docs.doc_chunks_index"
SEARCH_TOP_K = 8  # chosen in 4.5
EXPERIMENT = "/Shared/fde-readiness-agents"  # one place for all Module 6 traces, not tied to a notebook

SYSTEM_PROMPT = """You are an assistant for the Olist marketplace data warehouse.

Rules:
- Call a tool only when the question needs data or documentation that the tool returns. Answer general questions, such as how a SQL join works, directly.
- If the question has several parts, answer every part. Call as many tools as the parts need, one after another.
- Every figure about Olist must come from a tool result in this conversation. Never state one from memory or as an estimate.
- Use a tool only for the measure it describes. Do not offer a different measure, or a total for another period, as the answer.
- Tool descriptions only help you choose a tool: never answer from them. For what a term means, includes or excludes, search the documentation, even if you have already called another tool.
- Search the documentation before you say that you cannot look something up.
- If no tool result answers the question, say that you cannot look it up, then say in one sentence what you can look up instead.
- If the question leaves out something a tool needs, such as the year, never guess it. If the question describes it in other words, search the documentation for it first. Otherwise ask the user.
- If a tool returns null, say there is no data for that input. If a tool returns an error, correct the input and try again, or say that the lookup failed.
- After every statement taken from a document passage, cite the passage as [chunk_id]. Cite only a passage that states it. Figures from other tools need no citation.
- Copy figures exactly as the tool returned them, adding only thousands separators and, for amounts of money, the currency R$.
- Be concise. Do not mention tool names."""

UNRELIABLE = "I cannot give a reliable answer: some of the figures or sources could not be traced to the data."

JSON_TYPES = {"STRING": "string", "DATE": "string", "INT": "integer", "LONG": "integer", "DOUBLE": "number", "BOOLEAN": "boolean"}

llm = get_deploy_client("databricks")
if "spark" in globals():  # in a notebook; for a served agent, the deployment sets the experiment
    mlflow.set_experiment(EXPERIMENT)

# COMMAND ----------


def run_on_spark(statement: str, arguments: dict):
    """Run a statement that returns one value, in a notebook."""
    return spark.sql(statement, args=arguments).first()[0]  # noqa: F821


def run_on_warehouse(warehouse_id: str):
    """Return a function like run_on_spark for a served agent, which uses a SQL warehouse instead."""

    def run(statement: str, arguments: dict):
        api = WorkspaceClient().statement_execution
        parameters = [StatementParameterListItem(name=name, value=str(value)) for name, value in arguments.items()]
        result = api.execute_statement(statement=statement, warehouse_id=warehouse_id, parameters=parameters)
        for _ in range(30):  # a stopped warehouse needs time to start
            if result.status.state.value not in ("PENDING", "RUNNING"):
                break
            time.sleep(4)
            result = api.get_statement(result.statement_id)
        if result.status.state.value != "SUCCEEDED":
            message = result.status.error.message if result.status.error else "no result in time"
            raise RuntimeError(f"{result.status.state.value}: {message}")
        return result.result.data_array[0][0]

    return run


def uc_function_spec(function_name: str):
    """Describe a Unity Catalog function to the model, using the comments stored in Unity Catalog."""
    try:
        info = WorkspaceClient().functions.get(function_name)
        parameters = info.input_params.parameters if info.input_params else []
        properties = {
            p.name: {"type": JSON_TYPES[p.type_name.value], "description": p.comment or ""} for p in parameters
        }
    except Exception as error:
        raise RuntimeError(f"{function_name}: reading the function definition failed") from error
    return {
        "type": "function",
        "function": {
            "name": info.name,
            "description": info.comment or "",
            "parameters": {"type": "object", "properties": properties, "required": list(properties)},
        },
    }


def uc_function_tool(function_name: str, check=None, run_sql=run_on_spark, spec: dict | None = None):
    """Build a tool from a Unity Catalog function.

    check(arguments, question, passages) may raise an error to stop a call before it runs. A served agent passes the spec
    that was read when it was deployed, so its behaviour does not change when someone edits a comment.
    """
    spec = spec or uc_function_spec(function_name)
    name, properties = spec["function"]["name"], spec["function"]["parameters"]["properties"]

    def run(**arguments):
        if set(arguments) != set(properties):
            raise ValueError(f"expected the arguments {sorted(properties)}, got {sorted(arguments)}")
        named = ", ".join(f"{argument} => :{argument}" for argument in properties)
        value = run_sql(f"SELECT {function_name}({named}) AS value", arguments)
        return {**arguments, name: None if value is None else str(value)}

    return {"spec": spec, "run": run, "check": check}


def document_search_tool(filters: dict | None = None):
    """Build a tool that searches the project documents with the Module 4 index. The model writes the search text."""

    def run(query):
        # A retriever span with this output shape is what MLflow's groundedness scorer reads (6.3).
        with mlflow.start_span(name="search index", span_type=SpanType.RETRIEVER) as span:
            span.set_inputs({"query": query})
            response = WorkspaceClient().vector_search_indexes.query_index(
                index_name=SEARCH_INDEX,
                columns=["chunk_id", "content"],
                query_text=query,
                num_results=SEARCH_TOP_K,
                query_type="HYBRID",
                filters_json=json.dumps(filters) if filters else None,
            )
            names = [column.name for column in response.manifest.columns]
            rows = [dict(zip(names, row)) for row in response.result.data_array or []]
            span.set_outputs(
                [{"id": r["chunk_id"], "page_content": r["content"], "metadata": {"doc_uri": r["chunk_id"]}} for r in rows]
            )
        return {"passages": [{"chunk_id": r["chunk_id"], "text": r["content"]} for r in rows]}

    spec = {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": (
                "Searches the documentation of the Olist data warehouse and returns the closest passages. Use it for what "
                "a business term means here, how a table or column is built, which rules and data quality checks apply, "
                "known problems in the data, and documented totals for all the data, such as the number of orders. "
                "Unless a passage says otherwise, its figures cover all the data: never give one as the figure for a "
                "single month, region or product. The closest passages may still not answer the question."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "What to look for, in a few words. One topic per search. For a code, a number or a column "
                            "name, pass only that term."
                        ),
                    }
                },
                "required": ["query"],
            },
        },
    }
    return {"spec": spec, "run": run}


def build_tools(tool_list: list[dict]):
    """Index tools by the name the model uses to call them."""
    return {tool["spec"]["function"]["name"]: tool for tool in tool_list}


# COMMAND ----------

AMOUNT = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{5,}")
CHUNK_ID = re.compile(r"[A-Za-z_]+::\d{2}(?:::\d+)?")
# A source that is named but not given: the placeholder from the prompt, or "according to the documentation".
UNNAMED_SOURCE = re.compile(r"\[chunk_id\]|according to the (?:\w+ )?(?:documentation|documents?)\b", re.IGNORECASE)
YEAR = re.compile(r"(?<!\d)(?<!\d[,.])(?:19|20)\d{2}(?!,?\d)")  # "May 2018, and" is a year; "2,017" and "20,171" are not

MONTH_NAME = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b", re.IGNORECASE
)


def amounts(text: str):
    """Every figure in a text as Decimals, so 987,648.07 and 987648.07 match. Whole numbers below 1,000 are not included."""
    return {Decimal(a.replace(",", "")) for a in AMOUNT.findall(CHUNK_ID.sub("", text))}


def month_is_known(arguments: dict, question: str, passages: dict):
    """Stop a guessed month: its year must be in the question, or the month itself in a passage found earlier."""
    year_month = str(arguments.get("year_month"))
    if not re.fullmatch(r"\d{4}-\d{2}", year_month):
        return  # the function reports a wrong format itself
    # One year either side, so "the month after December 2017" still works.
    if any(abs(int(year_month[:4]) - int(y)) <= 1 for y in YEAR.findall(question)):
        return
    # A named month without a year stays unknown: a passage that mentions 2016-09 does not say which September is meant.
    if MONTH_NAME.search(question):
        raise ValueError(f"{year_month} is a guess: the question names a month without a year. Ask the user for the year.")
    if any(year_month in text for text in passages.values()):
        return
    if passages:
        raise ValueError(
            f"{year_month} is a guess: no passage found so far mentions this month. Use a date from the passages, search "
            "again with other words, or ask the user."
        )
    raise ValueError(
        f"{year_month} is a guess: the question describes the month in other words. Search the documentation for its date "
        "now, then call this tool again with that month."
    )


def answer_problems(question: str, answer: str, steps: list[dict], passages: dict):
    """List what in the answer cannot be traced to a tool result. Returns (problems, whether any is serious)."""
    results = [s["result"] for s in steps if s["error"] is None and s["tool"] != "search_documents"]
    returned = amounts(" ".join(json.dumps(r) for r in results))
    known = returned | amounts(question) | amounts(" ".join(passages.values()))
    # Simple sums the model may do itself: a difference, a sum of two, and the total of all lookups (such as a quarter).
    known |= {a - b for a, b in permutations(returned, 2)} | {a + b for a, b in permutations(returned, 2)} | {sum(returned)}
    # Without a tool call the answer is general knowledge, where a small decimal such as 2.5 may be an example.
    unknown = sorted(a for a in amounts(answer) - known if steps or a >= 1000)
    cited = set(CHUNK_ID.findall(answer))
    invented = sorted(cited - set(passages))
    problems = []
    if unknown:
        problems.append(f"No tool returned these figures: {', '.join(f'{a:,}' for a in unknown)}. Remove them.")
    if invented:
        problems.append(f"No search returned these passages: {', '.join(invented)}. Remove them.")
    if UNNAMED_SOURCE.search(answer) and not cited:
        problems.append("The answer names the documentation as its source but cites no passage. Cite the passage that states it.")
    elif "[chunk_id]" in answer:
        problems.append("[chunk_id] is a placeholder, not a source. Replace it with the ID of the passage, or remove it.")
    serious = bool(problems)
    if passages and not cited and not serious:
        problems.append("No passage is cited. Cite the passage after each statement taken from one, as [chunk_id].")
    return problems, serious


# COMMAND ----------


def call_model(messages: list[dict], tools: dict):
    """Send the conversation and the tool list to the model; return its message."""
    with mlflow.start_span(name="model", span_type=SpanType.CHAT_MODEL) as span:
        inputs = {
            "messages": messages,
            "tools": [tool["spec"] for tool in tools.values()],
            "temperature": 0.0,
            "max_tokens": 800,
        }
        # Copied through JSON so that messages added later do not change what the trace shows for this call.
        span.set_inputs(json.loads(json.dumps(inputs)))
        try:
            message = llm.predict(endpoint=CHAT_MODEL, inputs=inputs)["choices"][0]["message"]
        except Exception as error:
            raise RuntimeError(f"{CHAT_MODEL}: model call failed") from error
        span.set_outputs(message)
    return message


def call_tool(tool_call: dict, tools: dict, question: str | None = None, passages: dict | None = None):
    """Run one tool call. A failure is logged and returned to the model as an error, so it can correct its input.

    The tool's own check runs only when the question is given.
    """
    name, raw = tool_call["function"]["name"], tool_call["function"]["arguments"]
    step = {"tool": name, "arguments": raw, "result": None, "error": None}
    with mlflow.start_span(name=f"tool: {name}", span_type=SpanType.TOOL) as span:
        span.set_inputs({"arguments": raw})
        try:
            if name not in tools:
                raise ValueError(f"unknown tool {name!r}; available: {sorted(tools)}")
            step["arguments"] = json.loads(raw or "{}")
            if question is not None and tools[name].get("check"):
                tools[name]["check"](step["arguments"], question, passages or {})
            step["result"] = tools[name]["run"](**step["arguments"])
            logger.info("tool %s(%s) returned %s", name, step["arguments"], str(step["result"])[:200])
        except Exception as error:
            reason = str(error).split("JVM stacktrace:")[0].strip()  # the stack trace is noise to the model
            step["error"] = f"{type(error).__name__}: {reason}"[:500]
            span.set_status("ERROR")
            logger.warning("tool %s(%s) failed: %s", name, raw, step["error"])
        span.set_outputs(step["result"] if step["error"] is None else {"error": step["error"]})
    return step


def run_agent(
    question: str, tools: dict, prompt: str = SYSTEM_PROMPT, checks: bool = True, history: list[dict] | None = None
):
    """Answer one question. Returns the answer, every tool call, the problems found in the first answer, and the trace ID.

    With checks on, an answer with a problem goes back to the model once. If the answer names the documentation without a
    search, the search is run here first: when only told to search, the model repeated its answer. If the new answer
    still has a figure or a citation that no tool returned, UNRELIABLE is returned instead of the answer.

    history holds the earlier user and assistant messages, so that "2018" can answer "Which year?".
    """
    history = history or []
    messages = [{"role": "system", "content": prompt}, *history, {"role": "user", "content": question}]
    asked = " ".join([m["content"] for m in history if m["role"] == "user"] + [question])
    said_before = " ".join([m["content"] for m in history] + [question])
    steps, passages, first_problems = [], {}, []

    def run_tools(tool_calls, content=None):
        """Run the tool calls and add them, with their results, to the conversation."""
        messages.append({"role": "assistant", "content": content, "tool_calls": tool_calls})
        for tool_call in tool_calls:
            step = call_tool(tool_call, tools, asked if checks else None, passages)
            steps.append(step)
            result = step["result"] if step["error"] is None else {"error": step["error"]}
            if step["error"] is None and "passages" in step["result"]:
                passages.update({p["chunk_id"]: p["text"] for p in step["result"]["passages"]})
            messages.append({"role": "tool", "tool_call_id": tool_call["id"], "content": json.dumps(result)})

    with mlflow.start_span(name="agent", span_type=SpanType.AGENT) as root:
        root.set_inputs({"question": question})
        for _ in range(MAX_MODEL_CALLS):
            message = call_model(messages, tools)
            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                answer = (message.get("content") or "").strip()
                if checks:
                    with mlflow.start_span(name="check answer") as span:
                        span.set_inputs({"answer": answer})
                        problems, serious = answer_problems(said_before, answer, steps, passages)
                        span.set_outputs({"problems": problems})
                    if problems and not first_problems:
                        logger.warning("answer sent back: %s", problems)
                        first_problems = problems
                        search_now = bool(UNNAMED_SOURCE.search(answer)) and not passages and "search_documents" in tools
                        correction = (
                            f"An automatic check found problems in your answer. {' '.join(problems)} Do not replace a removed "
                            "figure with another one. If the tool results do not answer the question, say that you cannot "
                            "look it up. Reply with the corrected answer only, without mentioning this check."
                        )
                        messages += [{"role": "assistant", "content": answer}, {"role": "user", "content": correction}]
                        if search_now:
                            function = {"name": "search_documents", "arguments": json.dumps({"query": question})}
                            run_tools([{"id": "call_check", "type": "function", "function": function}])
                        continue
                    if serious:
                        logger.warning("answer replaced: %s", problems)
                        answer = UNRELIABLE
                root.set_outputs({"answer": answer})
                return {
                    "question": question,
                    "answer": answer,
                    "steps": steps,
                    "sent_back": first_problems,
                    "trace_id": root.trace_id,
                }
            run_tools(tool_calls, message.get("content"))
        raise RuntimeError(f"agent: no answer after {MAX_MODEL_CALLS} model calls for {question!r}")


def check_trace_saved(trace_id: str):
    """MLflow only logs a warning when it cannot save a trace, so read one back and fail if it is missing."""
    mlflow.flush_trace_async_logging()
    if mlflow.get_trace(trace_id) is None:
        raise RuntimeError(f"{EXPERIMENT}: trace {trace_id} was not saved; see the MLflow warnings above")
    print(f"Traces saved: Experiments > {EXPERIMENT} > Traces (last one: {trace_id})")
