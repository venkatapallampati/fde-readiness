# FDE Readiness

My work on the six modules of the Forward Deployed Engineer (FDE) readiness framework, built on the public [Olist e-commerce dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce): a Databricks data warehouse, and on top of it Genie, document search, an agent and an app.

**Status (2026-12-30): all 31 assignments are done; 2.5 took longer than its one-hour target.** Platform: Databricks Free Edition.

## How it fits together

```mermaid
flowchart LR
    csv[Olist CSV files] --> bronze[Bronze tables] --> gold[Gold tables with row filters]
    gold --> genie[Genie]
    gold --> totals[Monthly revenue totals]
    docs[Project documents] --> index[Vector search index]
    index --> rag[RAG pipeline]
    index --> agent[Agent endpoint]
    totals --> agent
    gold --> app[Olist sales app]
    genie --> app
    agent --> app
```

Total revenue is checked against one approved figure everywhere it appears: R$ 13,220,248.93 (delivered orders, without freight).

## Where to start

| If you have | Look at |
|---|---|
| 5 minutes | The [app](m5-apps/README.md): it brings the data, Genie and the agent together, and shows two users different data |
| 15 minutes | Also the [agent](m6-agents/README.md): how it was tested, what failed, and what stopped the failures |
| More time | The results table below, with a link for each assignment |

## Results

### Module 1: Coding assistants

Notes: [`LEARNINGS.md`](m1-coding-assistants/LEARNINGS.md). The tools exist for Claude Code (`.claude/`) and GitHub Copilot (`.github/`).

| Assignment | What was built | Main finding |
|---|---|---|
| 1.1 Repeatable workflow | [`/generate-sttm`](.claude/commands/generate-sttm.md), used for all 7 gold tables. Later also commands for [notebooks](.claude/commands/generate-notebook.md) and [comments](.claude/commands/generate-comments.md) | When the output is wrong, fix the source document and generate again. Never patch the output |
| 1.2 Subagents | [`impact-analyzer`](.claude/agents/impact-analyzer.md), a read-only agent. Used to rename `is_canceled` | Only the short file list came back to the main session |
| 1.3 Packaging a skill | [`validate-sttm`](.claude/skills/validate-sttm/SKILL.md), later also [`validate-notebook`](.claude/skills/validate-notebook/SKILL.md) | Output that looks right does not prove that the skill ran. Check that the skill file was read |
| 1.4 Enforcing standards | [`AGENTS.md`](AGENTS.md), shared by both assistants | A rule that is not written down is guessed differently in a later run |
| 1.5 Agentic loop discipline | Bug in `dim_product`: English category names were in Portuguese. Fixed in commit `9e5ac04` | The order "reproduce, propose, fix, verify" is now a rule in `AGENTS.md` |
| 1.6 Live data through MCP | Read-only Databricks connection for both assistants | Without the connection, the assistant said that it had no live count. With it, it answered from the data |

### Module 2: Genie

Notes: [`LEARNINGS.md`](m2-genie/LEARNINGS.md)

| Assignment | Evidence | Main finding |
|---|---|---|
| 2.1 Build from scratch | [`instructions.md`](m2-genie/instructions.md), [`comments/`](m2-genie/comments) | 8 of 9 test questions were right. The ninth had wrong regional figures, which Genie had calculated in its text instead of in SQL |
| 2.2 Break and fix | [`LEARNINGS.md`](m2-genie/LEARNINGS.md) | "Sales" was not defined, so Genie silently answered with revenue. Fixed by defining it as GMV |
| 2.3 Governance check | [`governance/`](m2-genie/governance/README.md) | Same question, same SQL: R$ 13,220,248.93 for the owner, R$ 1,900,617.24 for a user limited to one region |
| 2.4 Programmatic access | [`api/`](m2-genie/api/README.md) | The follow-up question kept its context, and all 6 figures matched |
| 2.5 Business handoff | [`handoff/`](m2-genie/handoff/README.md) | The demo works, but took about 3 to 4 hours instead of under one. Defining what "performing" means did more than any other rule |

### Module 3: Retrieval-augmented generation

Notes: [`README.md`](m3-rag/README.md), [`LEARNINGS.md`](m3-rag/LEARNINGS.md)

| Assignment | Evidence | Main finding |
|---|---|---|
| 3.1 Baseline pipeline | [`rag_baseline.py`](m3-rag/rag_baseline.py) | All 5 answers were right and cited, but 2 citations point to a passage that does not state the fact |
| 3.2 Chunking tradeoffs | [`chunking_comparison.py`](m3-rag/chunking_comparison.py) | Splitting on headings, or small chunks with overlap, found every fact. Small chunks without overlap did so for 2 of 5 questions |
| 3.3 Metadata filter | [`filtered_retrieval.py`](m3-rag/filtered_retrieval.py) | A wrong filter hides the answer. The pipeline then refused instead of guessing |
| 3.4 Groundedness failure hunt | [`groundedness_check.py`](m3-rag/groundedness_check.py) | No invented answers in 24 runs with 8 unanswerable questions. The added citation check still missed one wrong reason |
| 3.5 Hybrid retrieval | [`hybrid_retrieval.py`](m3-rag/hybrid_retrieval.py) | Of 12 exact codes and names, semantic search found 3 and hybrid search 8, or all 12 when the term was searched alone |

### Module 4: Vector search

Notes: [`README.md`](m4-vector-search/README.md), [`LEARNINGS.md`](m4-vector-search/LEARNINGS.md)

| Assignment | Evidence | Main finding |
|---|---|---|
| 4.1 Index build | [`build_doc_chunks.py`](m4-vector-search/build_doc_chunks.py), [`setup.sql`](m4-vector-search/setup.sql) | The right passage was in the top 3 for 5 of 5 questions |
| 4.2 Freshness test | [`README.md`](m4-vector-search/README.md) | Nothing changes until a sync runs. After that, about 45 seconds |
| 4.3 Filtered search | [`README.md`](m4-vector-search/README.md) | Adding the filter column broke the live index, so it had to be rebuilt |
| 4.4 Index types | [`direct_access_index.py`](m4-vector-search/direct_access_index.py) | Direct Vector Access updates in under a second, but the embeddings are then your own job |
| 4.5 Query tuning | [`top_k_tuning.py`](m4-vector-search/top_k_tuning.py) | 3 results miss part of an answer, 15 add only noise. 8 was chosen |

### Module 5: Databricks Apps

Notes: [`README.md`](m5-apps/README.md), [`LEARNINGS.md`](m5-apps/LEARNINGS.md). All five assignments use one app: [`app.py`](m5-apps/app/app.py).

| Assignment | Evidence | Main finding |
|---|---|---|
| 5.1 Minimal app | Sales tab | No credentials in the code. The figures match the gold tables |
| 5.2 Front-end for Genie | Ask Genie tab | Genie runs with the permissions of the person asking |
| 5.3 Model serving and failures | Ask the agent tab | A timeout and a missing endpoint each show a clear message. Checking them also uncovered a display flaw, now fixed |
| 5.4 Two users | Same app, two users | 99,441 orders for the owner, 14,146 for the user limited to one region. The app has no rule about it |
| 5.5 Three changes | Filters, chart, export | Each was deployed and checked on its own. The export follows the same access rules |

### Module 6: Agents

Notes: [`README.md`](m6-agents/README.md), [`LEARNINGS.md`](m6-agents/LEARNINGS.md)

| Assignment | Evidence | Main finding |
|---|---|---|
| 6.1 First tool-calling agent | [`first_agent.py`](m6-agents/first_agent.py) | 27 of 27 runs were right, after the tool's description told the agent to ask for a missing year |
| 6.2 Two tools | [`multi_tool_agent.py`](m6-agents/multi_tool_agent.py) | 32 of 36 runs were right, up from 20. Checks in code stopped made-up figures, better wording alone did not |
| 6.3 Evaluation | [`agent_evaluation.py`](m6-agents/agent_evaluation.py) | 30 of 45 runs passed every score, 39 were acceptable when read. The main failure was a source that does not exist |
| 6.4 Tracing | [`trace_diagnosis.py`](m6-agents/trace_diagnosis.py) | A broken tool gave a believable wrong figure next to a real citation, without an error. The trace showed which step |
| 6.5 Deployment and monitoring | [`deploy_agent.py`](m6-agents/deploy_agent.py) | 6 of 6 live requests behaved as expected. The median was 2 seconds, the slowest took over a minute |

## Lessons across the modules

- **Put access rules in Unity Catalog.** The row filters from 2.3 worked in Genie and in the app without any extra code.
- **Put important rules in code, not only in a prompt.** Prompts reduced wrong answers; checks in code stopped them.
- **Compute the expected figures first.** Wrong answers often looked right. Only a comparison with a known figure showed the difference.
- **Test with the identity that will run it.** The deployed agent saw no revenue at all, although it had worked in the notebook.

## Known limitations

- The agent shows company-wide monthly totals to everyone who can use it.
- Its fixes were made with the test questions in mind, so new questions may score lower.
- Rerunning the gold notebooks may remove the row filters. This was not tested; run the checks in [`row_filters.sql`](m2-genie/governance/row_filters.sql) after a reload.
- On Free Edition the app stops after 24 hours and has to be started again.

Each module's notes list its own limitations.

## Project structure

```
.
├── AGENTS.md, CLAUDE.md       Conventions for the coding assistants
├── .claude/                   Commands, skills and subagent for Claude Code (the originals)
├── .github/                   Copies for GitHub Copilot
├── data/olist/                Raw Olist CSV files (not committed)
├── docs/
│   ├── data_profile.md        Data facts and join rules
│   ├── gold_model.md          Grain, columns and business definitions of the gold tables
│   └── sttm/                  Source-to-target mappings for the 7 gold tables
├── notebooks/                 Databricks notebooks: bronze load and gold tables
├── m1-coding-assistants/      Module 1
├── m2-genie/                  Module 2
├── m3-rag/                    Module 3
├── m4-vector-search/          Module 4
├── m5-apps/                   Module 5
└── m6-agents/                 Module 6
```

Statements run by hand in Databricks are in `setup.sql` (Modules 3, 4 and 6) and in `governance/row_filters.sql` and `comments/` (Module 2). The setup steps of the app are in the Module 5 README.

## Data

Source: [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) on Kaggle. Download its 9 CSV files into `data/olist/`; they are not committed. Full detail is in [docs/data_profile.md](docs/data_profile.md).

| File | Rows | Grain (one row per) | Key |
|---|---:|---|---|
| `olist_orders_dataset.csv` | 99,441 | order | `order_id` |
| `olist_order_items_dataset.csv` | 112,650 | item line in an order | `order_id`, `order_item_id` |
| `olist_order_payments_dataset.csv` | 103,886 | payment entry in an order | `order_id`, `payment_sequential` |
| `olist_order_reviews_dataset.csv` | 99,224 | review and order pair | `review_id`, `order_id` |
| `olist_customers_dataset.csv` | 99,441 | customer record per order | `customer_id` |
| `olist_products_dataset.csv` | 32,951 | product | `product_id` |
| `olist_sellers_dataset.csv` | 3,095 | seller | `seller_id` |
| `olist_geolocation_dataset.csv` | 1,000,163 | coordinate sample for a zip prefix | none |
| `product_category_name_translation.csv` | 71 | category | `product_category_name` |

Key points:

- Count people with `customer_unique_id` (96,096), not `customer_id` (99,441).
- Items, payments and reviews are one-to-many from orders. Aggregate each to `order_id` before combining.
- Aggregate geolocation to one row per zip prefix before joining.
- Usable window for trends: 2017-01-01 to 2018-08-31. Data as-of date: 2018-10-17.

## Gold model

Target schema `fde_lab.gold`: `dim_customer`, `dim_seller`, `dim_product`, `dim_date`, `fact_orders`, `fact_order_items`, `fact_reviews`. Definitions are in [`gold_model.md`](docs/gold_model.md); mappings are in [`docs/sttm/`](docs/sttm).
