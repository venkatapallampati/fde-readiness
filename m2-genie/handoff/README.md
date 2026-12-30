# 2.5 Business handoff

**The ask:** "Show me how markets are performing."

**Goal:** turn that vague ask into a working Genie Agent demo in under an hour, and record the scope decisions and why.

**Result: the demo works, but it missed the one-hour target** (2026-12-17). It took about 3 to 4 hours (estimated afterwards).

## Scope decisions

There was no real stakeholder, so each question I would have asked them is answered with an assumption.

| Question | Decision | Why |
|---|---|---|
| Who is asking? | A regional manager. | Market performance is a regional question; answers by region first, states on request. |
| What is a market? | The customer state (`dim_customer.customer_state`), rolled up to `customer_region`. Never the seller location. | Already defined in `docs/gold_model.md`; a market is where the buyers are. |
| What does "performing" mean? | Four measures: revenue, growth, average order value (AOV) and on-time delivery rate. | Size, momentum, basket and service: the four things a regional manager acts on. |
| Which time period? | Totals over all data. Growth compares January to August 2018 with January to August 2017. | Data after August 2018 is sparse; comparing full years would understate 2018. Same months in both years keeps the comparison fair. |
| What is out of scope? | Sellers, products and categories; review scores; Olist commission, fees and profit. | Sellers and products answer a different question. Review scores were left out to keep four measures. Commission and profit are not in the data. |

**Tables attached:** `fact_orders`, `dim_customer`, `dim_date`. The configuration is in [`agent_config.md`](agent_config.md).

## Results

Question: "How are markets performing?" Expected values were computed on the gold tables.

| Region | Revenue | Share | Growth | AOV | On-time rate |
|---|---:|---:|---:|---:|---:|
| Sudeste | 8,648,965.56 | 65.4% | +152.0% | 130.65 | 93.9% |
| Sul | 1,900,617.24 | 14.4% | +130.4% | 137.61 | 94.1% |
| Nordeste | 1,497,114.09 | 11.3% | +121.5% | 165.52 | 87.3% |
| Centro-Oeste | 846,358.19 | 6.4% | +127.6% | 150.62 | 93.5% |
| Norte | 327,193.85 | 2.5% | +73.9% | 182.08 | 91.4% |
| **All** | 13,220,248.93 | 100% | +141.1% | 137.04 | 93.2% |

Revenue is delivered orders, excluding freight. Growth is revenue for January to August 2018 against January to August 2017.

### Round 0: asking Genie the scope questions

Before scoping, I asked Genie the five scope questions themselves. It knew what a market is (from the existing instructions and comments) and the trend window, but listed 12 meanings of "performing", assumed an executive audience, and referred to `fact_order_items`, which this agent did not have. The instructions had been copied from the first Genie Agent, with rules for tables not attached.

### Round 1: unscoped

Genie chose its own scope: revenue, AOV, on-time rate, delivery days and review scores, but no growth. The figures from SQL were right. The figures it calculated in its text were not:

- Region shares added up to 101.4% (Sudeste 66.3% instead of 65.4%).
- "SP is more than the combined total of the next five states" was false (5.07M against 5.21M).
- Region delivery days were averages of state averages, not averages over orders.
- It added an uncomputed claim that review scores correlate with delivery speed.

### Round 2: scoped

**Fixes:** removed `fact_reviews`; added the "performing" instruction and a growth example query.

**Result:** all 20 values in the summary table were right, growth used matching months, and review scores were gone. Still wrong: "approximately 66% of total revenue", and conclusions the data did not show ("Norte presents an opportunity… potential for volume expansion", "lower AOV suggests volume-driven success").

### Round 3: evidence instead of prohibitions

**Fixes:** added the example query "How are markets performing?", which returns the share column; replaced the "do not add conclusions" rule with "describe results with the numbers from the query, without adjectives; offer causes and opportunities as follow-up questions".

**Result:** every number right, including shares (65.4%, 14.4%, 11.3%, 6.4%, 2.5%), and no claims beyond the data.

## What I would do with more time

- **Remove the remaining adjectives:** "dominates", "strong year-over-year growth", "closely followed".
- **Fix the combined chart:** the last chart put AOV (R$) and on-time rate (%) on one axis. Add an instruction: never chart measures with different units on the same axis.
- **Agree the decisions with the stakeholder:** especially whether review scores belong in "performance", and whether growth should use a rolling 12 months instead.
- **Add state-level examples:** for example "Which states are growing fastest?", with expected values.
- **Add a benchmark set:** the five test questions with expected answers in the Benchmark tab, so any later change to the instructions is checked automatically.

## Lessons

- **The scope is the deliverable.** Genie answered the same vague question three different ways depending on what it was told "performing" meant. The four-measure definition did more than any rule.
- **Evidence beats prohibitions, confirmed again.** Rule 14 ("compute every share in SQL") did not stop a wrong share in the text; an example query that returned the share did.
- **Copying instructions between agents carries over rules for tables the new agent does not have,** and Genie then mentions those tables in its answers.
