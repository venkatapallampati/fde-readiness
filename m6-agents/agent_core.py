# Databricks notebook source
# MAGIC %md
# MAGIC # agent_core
# MAGIC
# MAGIC The Module 6 agent as definitions only: the model, the prompt, the tools and the loop. It asks nothing when run.
# MAGIC
# MAGIC Use it from a notebook in the same folder, after that notebook has installed `mlflow[databricks]>=3.1`:
# MAGIC `%run ./agent_core`
# MAGIC
# MAGIC `document_search_tool` (6.2) also needs `databricks-ai-search`. Notebooks that do not use it can leave that out.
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
from decimal import Decimal
from itertools import permutations

import mlflow
from databricks.sdk import WorkspaceClient
from mlflow.deployments import get_deploy_client
from mlflow.entities import SpanType

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("agent_core")
logger.setLevel(logging.INFO)

CHAT_MODEL = "databricks-meta-llama-3-3-70b-instruct"  # any Serving page model that supports tool calling
MAX_MODEL_CALLS = 8  # stops an agent that keeps asking for tools
SEARCH_ENDPOINT = "fde-vs"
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
mlflow.set_experiment(EXPERIMENT)

# COMMAND ----------


def uc_function_tool(function_name: str, check=None):
    """Build a tool from a Unity Catalog function. The model sees the comments stored in Unity Catalog, not a copy.

    check(arguments, question, passages) may raise an error to stop a call before it runs.
    """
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
    return {"spec": spec, "run": run, "check": check}


def document_search_tool():
    """Build a tool that searches the project documents with the Module 4 index. The model writes the search text."""
    from databricks.ai_search.client import VectorSearchClient  # imported here so 6.1 does not need the package

    try:
        index = VectorSearchClient(disable_notice=True).get_index(endpoint_name=SEARCH_ENDPOINT, index_name=SEARCH_INDEX)
    except Exception as error:
        raise RuntimeError(f"{SEARCH_INDEX}: opening the index failed") from error

    def run(query):
        # A retriever span with this output shape is what MLflow's groundedness scorer reads (6.3).
        with mlflow.start_span(name="search index", span_type=SpanType.RETRIEVER) as span:
            span.set_inputs({"query": query})
            response = index.similarity_search(
                query_text=query, columns=["chunk_id", "content"], num_results=SEARCH_TOP_K, query_type="HYBRID"
            )
            names = [c["name"] for c in response["manifest"]["columns"]]
            rows = [dict(zip(names, row)) for row in response["result"].get("data_array") or []]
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
YEAR = re.compile(r"(?<!\d)(?<!\d[,.])(?:19|20)\d{2}(?!,?\d)")  # "May 2018, and" is a year; "2,017" and "20,171" are not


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
    if any(year_month in text for text in passages.values()):
        return
    raise ValueError(
        f"{year_month} is a guess: the question does not state the year, and no passage found so far mentions this month. "
        "If the question describes the month in other words, search the documentation for its date. Otherwise ask the user."
    )


def answer_problems(question: str, answer: str, steps: list[dict], passages: dict):
    """List what in the answer cannot be traced to a tool result. Returns (problems, whether any is serious)."""
    results = [s["result"] for s in steps if s["error"] is None and s["tool"] != "search_documents"]
    returned = amounts(" ".join(json.dumps(r) for r in results))
    known = returned | amounts(question) | amounts(" ".join(passages.values()))
    known |= {a - b for a, b in permutations(returned, 2)} | {a + b for a, b in permutations(returned, 2)}
    # Without a tool call the answer is general knowledge, where a small decimal such as 2.5 may be an example.
    unknown = sorted(a for a in amounts(answer) - known if steps or a >= 1000)
    cited = set(CHUNK_ID.findall(answer))
    invented = sorted(cited - set(passages))
    problems = []
    if unknown:
        problems.append(f"No tool returned these figures: {', '.join(f'{a:,}' for a in unknown)}. Remove them.")
    if invented:
        problems.append(f"No search returned these passages: {', '.join(invented)}. Remove them.")
    serious = bool(problems)
    if passages and not cited:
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


def run_agent(question: str, tools: dict, prompt: str = SYSTEM_PROMPT, checks: bool = True):
    """Answer one question. Returns the answer, every tool call, the problems found in the first answer, and the trace ID.

    With checks on, an answer with a problem goes back to the model once. If it still has a figure or a citation that no
    tool returned, UNRELIABLE is returned instead of the answer.
    """
    messages = [{"role": "system", "content": prompt}, {"role": "user", "content": question}]
    steps, passages, first_problems = [], {}, []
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
                        problems, serious = answer_problems(question, answer, steps, passages)
                        span.set_outputs({"problems": problems})
                    if problems and not first_problems:
                        logger.warning("answer sent back: %s", problems)
                        first_problems = problems
                        correction = (
                            f"An automatic check found problems in your answer. {' '.join(problems)} Do not replace a removed "
                            "figure with another one. If the tool results do not answer the question, say that you cannot "
                            "look it up. Reply with the corrected answer only, without mentioning this check."
                        )
                        messages += [{"role": "assistant", "content": answer}, {"role": "user", "content": correction}]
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
            messages.append({"role": "assistant", "content": message.get("content"), "tool_calls": tool_calls})
            for tool_call in tool_calls:
                step = call_tool(tool_call, tools, question if checks else None, passages)
                steps.append(step)
                content = step["result"] if step["error"] is None else {"error": step["error"]}
                if step["error"] is None and "passages" in step["result"]:
                    passages.update({p["chunk_id"]: p["text"] for p in step["result"]["passages"]})
                messages.append({"role": "tool", "tool_call_id": tool_call["id"], "content": json.dumps(content)})
        raise RuntimeError(f"agent: no answer after {MAX_MODEL_CALLS} model calls for {question!r}")


def check_trace_saved(trace_id: str):
    """MLflow only logs a warning when it cannot save a trace, so read one back and fail if it is missing."""
    mlflow.flush_trace_async_logging()
    if mlflow.get_trace(trace_id) is None:
        raise RuntimeError(f"{EXPERIMENT}: trace {trace_id} was not saved; see the MLflow warnings above")
    print(f"Traces saved: Experiments > {EXPERIMENT} > Traces (last one: {trace_id})")
