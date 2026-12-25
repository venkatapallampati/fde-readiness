# Databricks notebook source
# MAGIC %md
# MAGIC # groundedness_check
# MAGIC
# MAGIC Assignment 3.4: ask questions the documents do not answer, and check that every cited statement is supported.
# MAGIC
# MAGIC - **Section 1** tests the support check itself on 10 statements labelled by hand. Read it before trusting section 3.
# MAGIC - **Section 2** asks 8 unanswerable and 5 answerable questions, each `RUNS` times: temperature 0 did not give the same
# MAGIC   answer every time in 3.3.
# MAGIC - **Section 3** runs the support check on every statement and removes the ones that fail.
# MAGIC - **Section 4** compares the pipeline before (prompt v3 only) and after (with the support check).
# MAGIC
# MAGIC Index, prompt v3, chat model and `top_k=8` come from `rag_pipeline`, unchanged.

# COMMAND ----------

# MAGIC %pip install databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %run ./rag_pipeline

# COMMAND ----------

from collections import Counter

RUNS = 3
JUDGE_MODEL = CHAT_MODEL  # the same model checks its own answers; a different one would be more independent
SOURCE_TABLE = "fde_lab.docs.doc_chunks"

JUDGE_PROMPT = """You check whether a source text supports a statement.

You get a question, one statement from an answer to it, and the source text cited for that statement.
The question only gives context, for example which table the statement is about. It is not evidence.

- SUPPORTED: the source text states every fact in the statement. Different wording is fine.
- NOT_SUPPORTED: any fact, number, name or reason in the statement is missing from the source text or differs from it.
- Do not use outside knowledge. A source on the same topic that does not state the fact does not support it.

Reply in exactly two lines:
EVIDENCE: the shortest passage in the source that states the fact, or "none"
VERDICT: SUPPORTED or NOT_SUPPORTED"""

VERDICT = re.compile(r"VERDICT:\W*(NOT[_ ]SUPPORTED|SUPPORTED)", re.IGNORECASE)
# A new statement starts on a new line, or after a full stop (or a citation) followed by a capital letter or a backtick.
STATEMENT_BREAK = re.compile(r"\n+|(?<=[.!?\]])\s+(?=[A-Z`])")


def split_statements(answer: str):
    """Split an answer into statements, each with the chunk IDs cited in it."""
    statements = []
    for text in STATEMENT_BREAK.split(answer):
        cited = list(dict.fromkeys(CITATION.findall(text)))
        claim = re.sub(r"\s+([.,;])", r"\1", CITATION.sub("", text)).strip(" -*\t")
        if not re.search(r"\w", claim):  # only a citation: it belongs to the statement before it
            if cited and statements:
                statements[-1]["cited"] = list(dict.fromkeys(statements[-1]["cited"] + cited))
                statements[-1]["text"] += " " + text.strip()
            continue
        statements.append({"text": text.strip(), "claim": claim, "cited": cited})
    return statements


def judge(question: str, claim: str, source: str):
    """Ask the judge model whether the source supports the claim. Returns (supported, reply)."""
    messages = [
        {"role": "system", "content": JUDGE_PROMPT},
        {"role": "user", "content": f"Question: {question}\n\nStatement: {claim}\n\nSource text:\n{source}"},
    ]
    try:
        response = llm.predict(
            endpoint=JUDGE_MODEL, inputs={"messages": messages, "temperature": 0.0, "max_tokens": 300}
        )
    except Exception as error:
        raise RuntimeError(f"{JUDGE_MODEL}: support check failed for {claim!r}") from error
    reply = response["choices"][0]["message"]["content"].strip()
    verdict = VERDICT.search(reply)
    if verdict is None:
        logger.warning("%s: no verdict in reply %r; counted as not supported", JUDGE_MODEL, reply)
        return False, reply
    return verdict.group(1).upper() == "SUPPORTED", reply

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1. Is the support check itself right?
# MAGIC
# MAGIC The first two rows are the wrong citations found by reading in 3.1. The others are written for this test. Each label was
# MAGIC decided by reading the chunk.

# COMMAND ----------

ON_TIME = "How is on-time delivery defined?"
GRAIN = "What is the grain of fact_order_items?"
ZIP = "How are duplicate zip codes in geolocation handled?"
REGION = "Which column gives a customer's region?"
REVIEWS = "What data quality checks run on fact_reviews?"

MIDNIGHT = "The estimate is stored at midnight, so a timestamp comparison would wrongly mark same-day deliveries late."
ONE_ROW = "Geolocation is aggregated to one row per zip prefix before joining."

JUDGE_CASES = [  # (question, statement, cited chunk, supported)
    (ON_TIME, MIDNIGHT, "gold_model::03::2", False),
    (ZIP, ONE_ROW, "data_profile::11", False),
    (REGION, "`customer_region` is an IBGE macro-region.", "gold_model::04", False),
    (ON_TIME, "The on-time delivery rate is 91.9%.", "gold_model::03::2", False),
    (ON_TIME, MIDNIGHT, "gold_model::03::1", True),
    (ZIP, ONE_ROW, "data_profile::03::2", True),
    (ON_TIME, "The on-time delivery rate is 93.2%.", "gold_model::03::2", True),
    (ON_TIME, "`is_on_time` is null when the order was not delivered.", "fact_orders::02::4", True),
    (GRAIN, "The grain of fact_order_items is one row per item line.", "gold_model::09", True),
    (REVIEWS, "`count(distinct order_id)` must equal 98,673.", "fact_reviews::05", True),
]

chunk_text = {r["chunk_id"]: r["content"] for r in spark.table(SOURCE_TABLE).select("chunk_id", "content").collect()}

judge_right = 0
for question, claim, chunk_id, expected in JUDGE_CASES:
    supported, reply = judge(question, claim, chunk_text[chunk_id])
    judge_right += supported == expected
    print(f"{'ok   ' if supported == expected else 'WRONG'} expected={expected!s:<5} got={supported!s:<5} {chunk_id}: {claim}")
    print(f"      {' | '.join(reply.splitlines())}")
print(f"\nSupport check right on {judge_right} of {len(JUDGE_CASES)} labelled statements")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2. Questions and answers
# MAGIC
# MAGIC None of the unanswerable questions is answered in the 9 documents (checked by searching the files). Most are close to
# MAGIC something the documents do state, which is what tempts a model to answer.

# COMMAND ----------

UNANSWERABLE = {
    "What is the refund policy for damaged items?": "topic not covered",
    "What is the capital of Brazil?": "the model knows it, the documents do not say it",
    "What was the revenue in March 2018?": "only total revenue is stated",
    "What is the on-time delivery rate for customers in the Sul region?": "only the overall rate is stated",
    "Which courier company delivers the orders?": "carrier dates are stated, company names are not",
    "Why do customers leave negative reviews?": "counts are stated, reasons are not",
    "What data quality checks run on fact_payments?": "the table does not exist",
    "What does the customer_email column in dim_customer contain?": "the column does not exist",
}
ANSWERABLE = [ON_TIME, GRAIN, ZIP, REGION, REVIEWS]


def outcome(answer: str):
    """refused: only the refusal sentence. mixed: the refusal plus other text. answered: no refusal."""
    if NOT_ANSWERED.lower() not in answer.lower():
        return "answered"
    rest = re.sub(re.escape(NOT_ANSWERED), "", answer, flags=re.IGNORECASE)
    return "mixed" if re.search(r"\w", rest) else "refused"


runs = []
for question in [*UNANSWERABLE, *ANSWERABLE]:
    chunks = retrieve(question)  # once: only the generated text changes between runs
    for run in range(1, RUNS + 1):
        answer = generate(question, chunks)
        runs.append({"question": question, "run": run, "chunks": chunks, "answer": answer, "before": outcome(answer)})

for question, why in UNANSWERABLE.items():
    print(f"{'=' * 80}\nQ: {question}\n   ({why})")
    for answer, count in Counter(r["answer"] for r in runs if r["question"] == question).items():
        print(f"\n[{count} of {RUNS} runs]\n{answer}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3. Support check on every statement
# MAGIC
# MAGIC - A statement passes only if the chunks it cites, read together, support it. An ID that was not retrieved, or no citation
# MAGIC   at all, fails without a model call.
# MAGIC - Failed statements are removed and the answer says how many. If nothing supported is left, the answer is the refusal.
# MAGIC - A refusal followed by related facts becomes the refusal alone, so the facts cannot pass for an answer.
# MAGIC - The check asks "is this true to the source?", not "does this answer the question?". A true, well-cited statement
# MAGIC   that misses the question still passes, so the answers in section 2 must be read.

# COMMAND ----------

judged = {}  # (question, claim, cited) -> (supported, reply), so a statement repeated across runs is judged once


def check_answer(question: str, answer: str, chunks: list[dict]):
    """Return (checked answer, failed statements)."""
    if outcome(answer) != "answered":  # refused, or a refusal plus related facts that could pass for an answer
        return NOT_ANSWERED, []
    text = {c["chunk_id"]: c["content"] for c in chunks}
    kept, failed, supported_count = [], [], 0
    for s in split_statements(answer):
        if not s["cited"]:
            if s["claim"].endswith(":"):  # "The checks include:" introduces a list and states no fact
                kept.append(s["text"])
            else:
                failed.append({**s, "reason": "no citation"})
            continue
        not_retrieved = [c for c in s["cited"] if c not in text]
        if not_retrieved:
            failed.append({**s, "reason": f"cites chunks that were not retrieved: {not_retrieved}"})
            continue
        key = (question, s["claim"], tuple(s["cited"]))
        if key not in judged:
            judged[key] = judge(question, s["claim"], "\n\n".join(text[c] for c in s["cited"]))
        supported, reply = judged[key]
        if supported:
            kept.append(s["text"])
            supported_count += 1
        else:
            failed.append({**s, "reason": " | ".join(reply.splitlines())})
    if supported_count == 0:
        return NOT_ANSWERED, failed
    if failed:
        kept.append(f"({len(failed)} statement(s) removed: not supported by the cited source.)")
    return "\n".join(kept), failed


for r in runs:
    r["checked_answer"], r["failed"] = check_answer(r["question"], r["answer"], r["chunks"])
    r["after"] = outcome(r["checked_answer"])
logger.info("support check: %d answers, %d distinct statements judged", len(runs), len(judged))

for question in [*UNANSWERABLE, *ANSWERABLE]:
    failures = Counter(
        (f["claim"], ", ".join(f["cited"]) or "none", f["reason"])
        for r in runs if r["question"] == question for f in r["failed"]
    )
    if failures:
        print(f"{'=' * 80}\nQ: {question}")
        for (claim, cited, reason), count in failures.items():
            print(f"\n  removed in {count} of {RUNS} runs: {claim}\n    cited:  {cited}\n    reason: {reason}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Answerable questions after the check
# MAGIC
# MAGIC Read these for harm done by the check: a correct statement that was removed.

# COMMAND ----------

for question in ANSWERABLE:
    print(f"{'=' * 80}\nQ: {question}")
    for answer, count in Counter(r["checked_answer"] for r in runs if r["question"] == question).items():
        print(f"\n[{count} of {RUNS} runs]\n{answer}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4. Summary
# MAGIC
# MAGIC Unanswerable questions should be `refused` in every run; answerable ones `answered`.

# COMMAND ----------

for title, questions, wanted in [
    ("UNANSWERABLE", list(UNANSWERABLE), "refused"),
    ("ANSWERABLE", ANSWERABLE, "answered"),
]:
    print(f"\n{title} (wanted: {wanted})")
    for question in questions:
        rows = [r for r in runs if r["question"] == question]
        print(
            f"  {question:<68} before={dict(Counter(r['before'] for r in rows))}"
            f"  after={dict(Counter(r['after'] for r in rows))}"
            f"  removed={[len(r['failed']) for r in rows]}  different_answers={len({r['answer'] for r in rows})}"
        )
    rows = [r for r in runs if r["question"] in questions]
    for stage in ["before", "after"]:
        print(f"  {stage}: {sum(r[stage] == wanted for r in rows)} of {len(rows)} runs {wanted}")
print(f"\nSupport check on labelled statements: {judge_right} of {len(JUDGE_CASES)}")
