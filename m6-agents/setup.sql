-- Module 6 (agents): statements run by hand in Databricks, in run order, with the expected result of each check.

-- ===================================================================================================
-- 6.1 Step 1: the Unity Catalog function the agent calls
-- ===================================================================================================

CREATE SCHEMA IF NOT EXISTS fde_lab.agents
COMMENT 'Unity Catalog functions used as tools by the Module 6 agent';

-- The model reads both comments to decide when to call the function and what to pass. Change them with care.
CREATE OR REPLACE FUNCTION fde_lab.agents.monthly_revenue(
  year_month STRING COMMENT 'Calendar month of purchase as yyyy-MM, for example 2017-11'
)
RETURNS DECIMAL(22,2)
LANGUAGE SQL
READS SQL DATA
COMMENT 'Returns Olist revenue for one calendar month, in Brazilian reais (R$). Revenue is the sum of item prices for delivered orders, excluding freight. It is not GMV and not sales. For several months, call it once per month. Returns NULL when the month has no delivered orders in the data.'
RETURN CASE
  WHEN monthly_revenue.year_month RLIKE '^[0-9]{4}-(0[1-9]|1[0-2])$' THEN (
    SELECT SUM(i.price)
    FROM fde_lab.gold.fact_order_items AS i
    WHERE i.is_delivered
      AND date_format(i.order_purchase_date, 'yyyy-MM') = monthly_revenue.year_month
  )
  -- Without this, a wrong format would return NULL and look like a month with no data.
  ELSE raise_error(concat('year_month must be yyyy-MM, for example 2017-11; got: ', coalesce(monthly_revenue.year_month, 'NULL')))
END;

SELECT fde_lab.agents.monthly_revenue('2017-11') AS nov_2017,
       fde_lab.agents.monthly_revenue('2018-05') AS may_2018,
       fde_lab.agents.monthly_revenue('2018-06') AS jun_2018,
       fde_lab.agents.monthly_revenue('2020-03') AS mar_2020;
-- Expected: 987648.07, 977544.69, 855591.97, NULL.

-- This check fails on purpose, and an error stops "Run all" before step 2. So it is commented out: run it on its own.
-- SELECT fde_lab.agents.monthly_revenue('November 2017');
-- Expected: an error, "year_month must be yyyy-MM, for example 2017-11; got: November 2017".
-- Run on 2026-12-25: failed with that message, as expected.

-- The function must add up to the approved total in docs/gold_model.md.
SELECT SUM(fde_lab.agents.monthly_revenue(m.year_month)) AS total_revenue
FROM (SELECT DISTINCT date_format(calendar_date, 'yyyy-MM') AS year_month FROM fde_lab.gold.dim_date) AS m;
-- Expected: 13220248.93.

-- ===================================================================================================
-- 6.1 Step 2: stop the agent guessing a missing year
-- ===================================================================================================
-- Asked "What was revenue in November?", the agent guessed a year in every run, although the prompt says to ask for it.
-- tool_description_test.py (2026-12-25) compared four versions of the parameter comment. Only this one made the agent ask
-- (6 of 6 runs). Only the comment on year_month differs from step 1.

CREATE OR REPLACE FUNCTION fde_lab.agents.monthly_revenue(
  year_month STRING COMMENT 'Calendar month of purchase as yyyy-MM. The question must state the year. If it does not, ask for the year instead of calling this function.'
)
RETURNS DECIMAL(22,2)
LANGUAGE SQL
READS SQL DATA
COMMENT 'Returns Olist revenue for one calendar month, in Brazilian reais (R$). Revenue is the sum of item prices for delivered orders, excluding freight. It is not GMV and not sales. For several months, call it once per month. Returns NULL when the month has no delivered orders in the data.'
RETURN CASE
  WHEN monthly_revenue.year_month RLIKE '^[0-9]{4}-(0[1-9]|1[0-2])$' THEN (
    SELECT SUM(i.price)
    FROM fde_lab.gold.fact_order_items AS i
    WHERE i.is_delivered
      AND date_format(i.order_purchase_date, 'yyyy-MM') = monthly_revenue.year_month
  )
  ELSE raise_error(concat('year_month must be yyyy-MM, for example 2017-11; got: ', coalesce(monthly_revenue.year_month, 'NULL')))
END;

SELECT comment
FROM fde_lab.information_schema.parameters
WHERE specific_schema = 'agents' AND specific_name = 'monthly_revenue' AND parameter_name = 'year_month';
-- Expected: the new comment, ending "ask for the year instead of calling this function."

SELECT fde_lab.agents.monthly_revenue('2017-11') AS nov_2017;
-- Expected: 987648.07, unchanged.
-- Applied 2026-12-25 05:31 UTC; the new comment is in place. first_agent.py then passed 27 of 27 runs (21 of 24 before).

-- No SQL: agent_core.py creates the MLflow experiment /Shared/fde-readiness-agents the first time it runs.
-- UI: Experiments > /Shared/fde-readiness-agents > Traces shows each model and tool step.

-- ===================================================================================================
-- 6.2 Multi-tool agent
-- ===================================================================================================
-- Nothing to create: the second tool uses the Module 4 index, and the Unity Catalog function is unchanged.
-- These queries give the reference figures for the test questions.

SELECT date_format(order_purchase_date, 'yyyy-MM') AS year_month, SUM(price) AS revenue
FROM fde_lab.gold.fact_order_items
WHERE is_delivered AND date_format(order_purchase_date, 'yyyy-MM') IN ('2017-01', '2017-10')
GROUP BY 1
ORDER BY 1;
-- Result (2026-12-25): 2017-01 = 111798.36 (the agent's wrong guess), 2017-10 = 648247.65 (the right answer).

SELECT SUM(price) AS gmv_2017_11
FROM fde_lab.gold.fact_order_items
WHERE order_status NOT IN ('canceled', 'unavailable') AND date_format(order_purchase_date, 'yyyy-MM') = '2017-11';
-- Result (2026-12-25): 1003862.14. No tool returns it, so the agent must say that it cannot look it up.
