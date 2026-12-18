# 2.3 Governance check

**Goal:** the same Genie Agent gives different answers to two users, because Unity Catalog row-level permissions differ, not because of anything in Genie.

**Result: pass** (2026-12-17). Genie needed no changes.

## Setup

- **Users:** the workspace owner (all regions) and a second user, invited from another email address, with Consumer, Databricks SQL and Workspace access and no admin rights.
- **Rule:** the second user sees only customers in the Sul region (RS, PR, SC).
- **Mechanism:** `fde_lab.security.region_access` maps each user to a customer region (`'*'` = all). Row filters on `fact_orders`, `fact_order_items` (by `customer_unique_id`) and `dim_customer` (by `customer_region`) look up `current_user()` in that table. SQL: [`row_filters.sql`](row_filters.sql).
- **Access for the second user:** `SELECT` on the 6 tables in the Genie Agent only, and "Can run" on the Genie Agent. No access to `fde_lab.security`.

## Results

The same questions, asked in the same Genie Agent. Genie generated the same SQL for both users; the row filters changed the result.

| Question | Owner (all regions) | Second user (Sul only) | Expected for Sul |
|---|---:|---:|---:|
| What is total revenue? | 13,220,248.93 | 1,900,617.24 | 1,900,617.24 |
| What is total GMV? | 13,494,400.74 | 1,936,844.25 | 1,936,844.25 |
| How many orders are there? | 99,441 | 14,146 | 14,146 |
| Revenue by region | 5 regions | Sul only, 1,900,617.24 | Sul only |
| Revenue in São Paulo | 5,068,477.46 | None | No rows |

Expected values were computed on the gold tables as the owner, joining to `dim_customer` and filtering `customer_region = 'Sul'`. Genie's extra figures for the second user also matched: 13,686 customers, 13,812 delivered orders, states RS, PR and SC.

## Observations

- **Genie states the filtered data as if it were all the data.** The second user was told "the data contains only customers from the Sul region" and "there is no revenue from São Paulo in this dataset". Nothing leaked, but a restricted user could conclude the business has no São Paulo sales. A possible instruction: "Results reflect only the data the current user has access to. Never state that data does not exist; say it is not in the results available to you." Not adopted; whether users should know a filter exists is the customer's decision.
- **Wrong workspace looks like a leak.** The second email already had its own Free Edition account. A browser profile signed in to it opened that account's own workspace and returned 13,436,733.21 from a different `fde_lab`. An incognito window opened the right workspace.
- **The Free Edition SQL warehouse has no owner.** Its permissions page refused to save "Can use" for the second user. Genie worked without it; the fix, if needed, is `databricks warehouses set-permissions` with an `IS_OWNER` entry in the same call.

## Open risk

Rerunning the gold notebooks overwrites the tables, which may drop the row filters or fail on them. Not tested. After any gold reload, run the checks in section 5 of `row_filters.sql`.
