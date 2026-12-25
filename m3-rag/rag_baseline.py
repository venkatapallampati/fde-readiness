# Databricks notebook source
# MAGIC %md
# MAGIC # rag_baseline
# MAGIC
# MAGIC Assignment 3.1: a RAG pipeline over the project docs. Retrieves chunks from the Delta Sync index built in
# MAGIC Module 4, sends them to a chat model with the question, and requires every claim to cite a chunk ID.
# MAGIC
# MAGIC - Index: `fde_lab.docs.doc_chunks_index` on endpoint `fde-vs` (77 chunks after the placeholder sections were dropped).
# MAGIC - Retrieval: `query_text`, `top_k=8` (the 4.5 recommendation).
# MAGIC - Evaluation: each question has the chunk IDs where its answer is written. The notebook reports whether
# MAGIC   retrieval found one, whether the answer cited one, and any cited ID that was not retrieved (an invented citation).
# MAGIC - Not checked by code: whether a cited chunk supports its sentence, and whether a list is complete. The cited
# MAGIC   chunks are printed under each answer so both can be read and judged.
# MAGIC - Prompt v1 cited the wrong chunk for one fact and shortened a list. v2 (stricter citations, full lists) fixed the
# MAGIC   list but refused the geolocation question although its chunks were retrieved. v3 (this one) narrows the refusal
# MAGIC   rule. It passed on 2026-12-24 and stays fixed for 3.2 and 3.3. Results are in README.md.

# COMMAND ----------

# MAGIC %pip install databricks-ai-search
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

import logging
import re

from databricks.ai_search.client import VectorSearchClient
from mlflow.deployments import get_deploy_client

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("rag_baseline")
logger.setLevel(logging.INFO)

ENDPOINT = "fde-vs"
INDEX = "fde_lab.docs.doc_chunks_index"
CHAT_MODEL = "databricks-meta-llama-3-3-70b-instruct"  # confirm the name on the Serving page
TOP_K = 8
COLUMNS = ["chunk_id", "source_doc", "section", "doc_category", "content"]
CITATION = re.compile(r"\[([A-Za-z_]+::\d{2}(?:::\d+)?)\]")
NOT_ANSWERED = "The documents do not answer this question."

SYSTEM_PROMPT = f"""You answer questions about a data warehouse using only the numbered context chunks provided.

Rules:
- Use only facts stated in the chunks. Do not use outside knowledge.
- After every sentence that states a fact, cite the chunk it came from as [chunk_id], for example [gold_model::03::1].
- Cite only a chunk whose own text states that fact. A chunk about the same topic is not enough.
- If a sentence would combine facts from two chunks, write two sentences, each with its own citation.
- If the answer is a list, include every item in the chunk, with its exact values. Never shorten a list silently.
- Several chunks may mention similar tables. Answer from chunks about the table or term in the question.
- The question may use different words from the chunks. If a chunk describes the same thing in other words, answer from it.
- Stop once the question is answered. Do not add sentences only to restate the answer or to cite more chunks.
- Only if no chunk helps answer the question, reply exactly: "{NOT_ANSWERED}"
- Be concise: no introduction or repetition. Stay under 300 words."""

idx = VectorSearchClient(disable_notice=True).get_index(endpoint_name=ENDPOINT, index_name=INDEX)
llm = get_deploy_client("databricks")

# COMMAND ----------


def retrieve(question: str, top_k: int = TOP_K, filters: dict | None = None, query_type: str = "ANN"):
    """Return the top_k chunks as dicts (COLUMNS plus score)."""
    try:
        response = idx.similarity_search(
            query_text=question, columns=COLUMNS, num_results=top_k, filters=filters, query_type=query_type
        )
    except Exception as error:
        raise RuntimeError(f"{INDEX}: retrieve failed for {question!r}") from error
    names = [c["name"] for c in response["manifest"]["columns"]]
    chunks = [dict(zip(names, row)) for row in response["result"].get("data_array", [])]
    logger.info("%s: retrieved %d chunks for %r", INDEX, len(chunks), question)
    return chunks


def generate(question: str, chunks: list[dict]):
    """Ask the chat model to answer from the chunks only, citing chunk IDs."""
    context = "\n\n".join(f"[{c['chunk_id']}]\n{c['content']}" for c in chunks)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Context chunks:\n\n{context}\n\nQuestion: {question}"},
    ]
    try:
        response = llm.predict(
            endpoint=CHAT_MODEL, inputs={"messages": messages, "temperature": 0.0, "max_tokens": 800}
        )
    except Exception as error:
        raise RuntimeError(f"{CHAT_MODEL}: generate failed for {question!r}") from error
    return response["choices"][0]["message"]["content"].strip()


def ask(question: str, expected: set[str], **retrieve_args):
    """Run retrieve + generate for one question and score it against the expected chunk IDs."""
    chunks = retrieve(question, **retrieve_args)
    answer = generate(question, chunks)
    retrieved = [c["chunk_id"] for c in chunks]
    cited = list(dict.fromkeys(CITATION.findall(answer)))
    result = {
        "question": question,
        "answer": answer,
        "retrieved": retrieved,
        "cited": cited,
        "cited_text": {c["chunk_id"]: c["content"] for c in chunks if c["chunk_id"] in cited},
        "retrieval_hit": bool(expected & set(retrieved)),
        "expected_rank": min((retrieved.index(e) + 1 for e in expected if e in retrieved), default=None),
        "cited_expected": bool(expected & set(cited)),
        "invented_citations": [c for c in cited if c not in retrieved],
        "says_not_answered": NOT_ANSWERED.lower() in answer.lower(),
    }
    return result


def show(result: dict):
    print(f"Q: {result['question']}\n")
    print(result["answer"], "\n")
    for key in ["retrieved", "cited", "retrieval_hit", "expected_rank", "cited_expected", "invented_citations"]:
        print(f"  {key}: {result[key]}")
    print("\nCited chunks (check that each one states what it is cited for):")
    for chunk_id, content in result["cited_text"].items():
        print(f"\n[{chunk_id}]\n{content}")
    print("-" * 80)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Test questions
# MAGIC
# MAGIC The 4.1 questions, so the expected chunks are already known. `expected` is every chunk that states the answer.

# COMMAND ----------

TEST_QUESTIONS = {
    "How is on-time delivery defined?": {"gold_model::03::1", "gold_model::03::2", "fact_orders::04::1"},
    "What is the grain of fact_order_items?": {"gold_model::09"},
    "How are duplicate zip codes in geolocation handled?": {"data_profile::11"},
    "Which column gives a customer's region?": {"dim_customer::02::2"},
    "What data quality checks run on fact_reviews?": {"fact_reviews::05"},
}

results = [ask(question, expected) for question, expected in TEST_QUESTIONS.items()]
for result in results:
    show(result)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Control question
# MAGIC
# MAGIC The docs do not cover refunds, so the only right answer is the refusal. It shows whether narrowing the refusal rule
# MAGIC made the model answer when it should not. Assignment 3.4 tests this further.

# COMMAND ----------

control = ask("What is the refund policy for damaged items?", expected=set())
print(control["answer"])
print("refused:", control["says_not_answered"])

# COMMAND ----------

# MAGIC %md
# MAGIC ## Summary

# COMMAND ----------

for key in ["retrieval_hit", "cited_expected"]:
    print(f"{key}: {sum(r[key] for r in results)} of {len(results)}")
print("invented citations:", sum(len(r["invented_citations"]) for r in results))
print("wrong refusals:", sum(r["says_not_answered"] for r in results))
print("control question refused:", control["says_not_answered"])
