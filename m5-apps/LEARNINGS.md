# Learnings

| Date | Learning | Action |
|---|---|---|
| 2026-12-30 | The identity an app uses decides what people see (5.4). Sales and Genie run as the signed-in user, so the row filters from 2.3 worked in the app without any code for them. The agent runs as its own identity and shows everyone the same totals. | For every part of an app, write down whose permissions it uses, and why, before building it. |
| 2026-12-30 | `st.cache_data` is shared by all users of a Streamlit app. With data that depends on the user, one person could get rows read with another person's permissions. | Keep results that depend on the user in `st.session_state`. |
| 2026-12-30 | A clear error message is only half of the failure handling (5.3). The message was right, but the earlier conversation disappeared until the next click. My local tests checked the message, not the rest of the page. | Test what stays on the page after an error, not only the error itself. |
| 2026-12-30 | New user authorization scopes take 5 to 10 minutes to work, and users have to sign in again. | Set the scopes before the first deployment, and test in a new incognito window. |
| 2026-12-30 | Changing one thing at a time makes checking quick (5.5). With the expected figures computed on the tables beforehand, each redeploy could be checked by looking at a few numbers. | Compute the expected figures before deploying, and repeat one check from the previous change. |
