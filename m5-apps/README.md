# Module 5: Databricks Apps

One Streamlit app covers all five assignments. Status (2026-12-30): **deployed on Databricks Free Edition, all five assignments pass.**

| # | Assignment | Where | Status |
|---|---|---|---|
| 5.1 | Minimal app on a SQL warehouse, no stored credentials | Sales tab | Pass |
| 5.2 | Front-end for Genie | Ask Genie tab | Pass |
| 5.3 | Model-serving endpoint with failure handling | Ask the agent tab | Pass |
| 5.4 | Two users with different permissions | Sales and Ask Genie tabs, same app for both users | Pass |
| 5.5 | Three changes, each redeployed and checked | Filters, chart, export | Pass |

## Whose permissions are used

| Part | Runs as | Why |
|---|---|---|
| Sales, Genie | The signed-in user | The Unity Catalog row filters from 2.3 decide which rows each person sees. The app has no rule about it. |
| Agent endpoint | The app | The agent returns only company-wide monthly totals, the same for everyone. |

- **No stored credentials:** Databricks passes the user's sign-in with each request, and the IDs come from the app's resources.
- **Query results are kept per session, not in `st.cache_data`.** That cache is shared by all users, so one user could see rows read with another user's permissions.

## Set up the app (UI steps)

1. In the workspace, create a folder `olist-app` and add the three files from `app/`: `app.py`, `app.yaml`, `requirements.txt`. Create them as **files**, not notebooks.
2. **Compute > Apps > Create app > Create a custom app**, name `olist-sales`.
3. Add three **resources**, keeping the default keys:

   | Resource | Key | Permission |
   |---|---|---|
   | SQL warehouse | `sql-warehouse` | Can use |
   | Genie space from Module 2 | `genie-space` | Can run |
   | Serving endpoint `agents_fde_lab-agents-olist_agent` | `model` | Can query |

4. Under **User authorization**, add the scopes `sql` and `genie`. They take 5 to 10 minutes to work, and users have to sign in again.
5. **Deploy**, source: the folder from step 1. Open the app and accept the permission request.

## Expected figures (computed on the gold tables)

| Year | Owner: orders | Owner: revenue (R$) | Sul only: orders | Sul only: revenue (R$) |
|---|---:|---:|---:|---:|
| All | 99,441 | 13,220,248.93 | 14,146 | 1,900,617.24 |
| 2016 | 329 | 40,470.98 | 56 | 6,777.12 |
| 2017 | 45,101 | 5,962,605.71 | 6,648 | 859,931.15 |
| 2018 | 54,011 | 7,217,172.24 | 7,442 | 1,033,908.97 |

## Results (2026-12-30)

### 5.1 and 5.2: sales and Genie

| Tab | Shown to the owner | Check |
|---|---|---|
| Sales | 5 regions, 99,441 orders, R$ 13,220,248.93 | Matches the expected figures |
| Ask Genie, "What is total revenue by region?" | The same 5 regions | Every regional figure equals the Sales tab |

### 5.3: agent endpoint and failure handling

The question was "What was revenue in November 2017?". The failure cases are chosen under **Test the error handling** in the Ask the agent tab.

| Case | Shown |
|---|---|
| Normal | R$ 987,648.07, correct |
| Time out after 1 second | "The agent did not answer within 1 seconds. It may be starting after a quiet period. Try again in a few minutes." |
| Endpoint that does not exist | "The agent endpoint was not found. Ask the app owner to check the app's resources." |

**Flaw found while checking:** after an error, the earlier questions and answers were hidden until the next click. The error left the tab's code before they were drawn. The error is now handled where the question is asked, in the agent and Genie tabs. Tested locally in all versions and confirmed in the live app after the first redeploy in 5.5.

### 5.4: two users, one app

| Tab | Owner | Second user (Sul only) |
|---|---|---|
| Sales | 5 regions, 99,441 orders, R$ 13,220,248.93 | **1 region, 14,146 orders, R$ 1,900,617.24** |
| Ask Genie, "What is total revenue by region?" | 5 regions | **Only Sul, R$ 1,900,617.24** |
| Ask the agent, "What was revenue in November 2017?" | R$ 987,648.07 | R$ 987,648.07 |

- **The difference comes from Unity Catalog.** Both users ran the same code, which has no rule about users or regions. The row filters from 2.3 decide.
- **No extra permission was needed.** The second user's Sales tab worked straight away, although the warehouse page had refused to save "Can use" for them in 2.3.
- **The agent shows both users the same total, by design.** It runs as its own identity and returns company-wide totals (see [6.5](../m6-agents/README.md)). The second user therefore sees a total that the Sales tab does not give them. If those totals were confidential, the agent would have to run with each user's own permissions.

To repeat the test: give the second user **Can use** under **Share**, and open the app as that user in an incognito window.

### 5.5: three changes, one at a time

Each change was deployed and checked before the next one was started.

| # | Change | Check after the redeploy | Result |
|---|---|---|---|
| 1 | Filters for year and region | 2017 and Sul: 6,648 orders, R$ 859,931.15 | Pass |
| 2 | Chart of monthly revenue by region | November 2017: Sudeste R$ 655,260.02, Sul R$ 141,085.51. The five regions add up to 987,648.07. 2016: a message instead of a chart, 329 orders, R$ 40,470.98 | Pass |
| 3 | Export as CSV | No filters: 113 rows, 13,220,248.93. 2017 and Sul: 12 rows, 859,931.15. Second user: 24 rows, 1,900,617.24 | Pass |

- **The export follows the same access rules as the page.** It is made from the rows that the signed-in user could read, so the second user's file contains only Sul.
- **Colours stay with their region.** A filter does not change the colour of a line.
- **The chart leaves out months without enough orders** (before January 2017 and after August 2018), following the trend window in [`data_profile.md`](../docs/data_profile.md).

## Limitations

- **The app stops after 24 hours on Free Edition** and has to be started again on its page.
- **Data is read once per session.** New data appears after **Refresh** or a new sign-in.
- **The agent can be slow.** The app waits up to 3 minutes, because one live request in 6.5 took 72 seconds.
- **Test the error handling** is there for this assignment. Remove it before real use.
