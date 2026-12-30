"""Olist sales app (Module 5): sales by region, Genie, and the agent from Module 6.

Two identities are used:
- Sales and Genie run as the signed-in user, so Unity Catalog decides which rows each person sees.
- The agent endpoint is called as the app itself. It only returns company-wide totals.

Query results are kept per session and never in st.cache_data: that cache is shared by all users, so one user could see
rows that were read with another user's permissions.
"""

import logging
import os
from datetime import timedelta

import altair as alt
import pandas as pd
import requests
import streamlit as st
from databricks import sql
from databricks.sdk import WorkspaceClient
from databricks.sdk.core import Config

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO, force=True)
log = logging.getLogger("olist_app")

AGENT_TIMEOUT_SECONDS = 180  # one of the first live requests took 72 seconds
GENIE_TIMEOUT = timedelta(minutes=3)

SALES_QUERY = """
SELECT c.customer_region AS region,
       date_format(o.order_purchase_date, 'yyyy-MM') AS month,
       COUNT(*) AS orders,
       SUM(CASE WHEN o.is_delivered THEN o.items_price_total END) AS revenue
FROM fde_lab.gold.fact_orders AS o
JOIN fde_lab.gold.dim_customer AS c ON o.customer_unique_id = c.customer_unique_id
GROUP BY c.customer_region, date_format(o.order_purchase_date, 'yyyy-MM')
"""

# One fixed colour per region, so a filter never changes a region's colour.
REGION_COLORS = {
    "Sudeste": "#257de0",
    "Sul": "#f47230",
    "Nordeste": "#00b894",
    "Centro-Oeste": "#f2a600",
    "Norte": "#ee7fac",
}


class AppError(Exception):
    """A problem with a message that can be shown to the user."""


def user_token() -> str:
    """The signed-in user's token, which Databricks adds to the request. Never logged or shown."""
    token = st.context.headers.get("x-forwarded-access-token")
    if not token:
        raise AppError(
            "The app did not receive your sign-in. Ask the app owner to add the user authorization scopes "
            "`sql` and `genie`, then reload this page."
        )
    return token


# ---- Sales ----
def read_sales() -> pd.DataFrame:
    """Read sales with the signed-in user's permissions. The query itself has no rule about who may see what."""
    host = Config().host.removeprefix("https://")
    path = f"/sql/1.0/warehouses/{os.environ['WAREHOUSE_ID']}"
    try:
        with sql.connect(server_hostname=host, http_path=path, access_token=user_token()) as connection:
            with connection.cursor() as cursor:
                cursor.execute(SALES_QUERY)
                rows = pd.DataFrame(cursor.fetchall(), columns=[c[0] for c in cursor.description])
    except AppError:
        raise
    except Exception as error:
        log.exception("sales query failed")
        raise AppError("The sales data could not be read. Reload the page to sign in again, or check your access.") from error
    log.info("sales query returned %d rows", len(rows))
    rows["revenue"] = rows["revenue"].astype(float).fillna(0)  # a month can have orders but no delivered ones
    return rows


def show_revenue_chart(data: pd.DataFrame):
    """Monthly revenue per region, only for the months with complete data."""
    trend = data[data["month"].between("2017-01", "2018-08")]
    if trend.empty:
        st.info("The chart covers January 2017 to August 2018. The other months have too few orders for a trend.")
        return
    regions = [r for r in REGION_COLORS if r in set(trend["region"])]
    chart = (
        alt.Chart(trend.assign(month=pd.to_datetime(trend["month"])))
        .mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=60))
        .encode(
            x=alt.X("month:T", title=None, axis=alt.Axis(format="%b %Y", grid=False, labelOverlap=True)),
            y=alt.Y("revenue:Q", title="Revenue (R$)", axis=alt.Axis(format="~s", tickCount=5)),
            color=alt.Color(
                "region:N",
                title="Region",
                scale=alt.Scale(domain=regions, range=[REGION_COLORS[r] for r in regions]),
                legend=alt.Legend(orient="top") if len(regions) > 1 else None,
            ),
            tooltip=[
                alt.Tooltip("region:N", title="Region"),
                alt.Tooltip("month:T", title="Month", format="%b %Y"),
                alt.Tooltip("revenue:Q", title="Revenue (R$)", format=",.2f"),
                alt.Tooltip("orders:Q", title="Orders", format=","),
            ],
        )
        .properties(height=320)
    )
    st.markdown("**Monthly revenue by region**, January 2017 to August 2018")
    st.altair_chart(chart)


def show_sales():
    st.subheader("Sales by customer region")
    st.caption("Revenue is delivered orders without freight, in Brazilian reais. You see only the regions you have access to.")
    if st.button("Refresh") or "sales" not in st.session_state:
        with st.spinner("Reading the SQL warehouse"):
            st.session_state.sales = read_sales()
    data = st.session_state.sales
    if data.empty:
        st.info("There is no data that you have access to.")
        return

    year_filter, region_filter = st.columns(2)
    year = year_filter.selectbox("Year", ["All years", *sorted(data["month"].str[:4].unique())])
    chosen = region_filter.multiselect("Regions", sorted(data["region"].unique()), placeholder="All regions")
    if year != "All years":
        data = data[data["month"].str.startswith(year)]
    if chosen:
        data = data[data["region"].isin(chosen)]
    if data.empty:
        st.info("No sales match these filters.")
        return

    regions, orders, revenue = st.columns(3)
    regions.metric("Regions", data["region"].nunique())
    orders.metric("Orders", f"{data['orders'].sum():,}")
    revenue.metric("Revenue (R$)", f"{data['revenue'].sum():,.2f}")
    show_revenue_chart(data)
    by_region = data.groupby("region", as_index=False)[["orders", "revenue"]].sum().sort_values("revenue", ascending=False)
    st.dataframe(by_region, hide_index=True, column_config={"revenue": st.column_config.NumberColumn("revenue (R$)", format="%,.2f")})
    st.download_button(
        "Export as CSV",
        data.sort_values(["month", "region"]).to_csv(index=False).encode("utf-8"),
        file_name="olist_sales.csv",
        mime="text/csv",
        help="Monthly rows for the filters above. It contains only regions that you have access to.",
    )


# ---- Genie ----
def ask_genie(question: str) -> dict:
    """Ask the Genie space as the signed-in user. Later questions continue the same conversation."""
    space = os.environ["GENIE_SPACE_ID"]
    # auth_type keeps the SDK from also using the app's own identity, which is in the environment.
    genie = WorkspaceClient(host=Config().host, token=user_token(), auth_type="pat").genie
    try:
        conversation = st.session_state.get("genie_conversation")
        if conversation:
            message = genie.create_message_and_wait(space, conversation, question, timeout=GENIE_TIMEOUT)
        else:
            message = genie.start_conversation_and_wait(space, question, timeout=GENIE_TIMEOUT)
        st.session_state.genie_conversation = message.conversation_id

        answer = {"question": question, "text": [], "sql": None, "rows": None}
        for part in message.attachments or []:
            if part.text and part.text.content:
                answer["text"].append(part.text.content)
            if part.query:
                answer["sql"] = part.query.query
                if part.query.description:
                    answer["text"].append(part.query.description)
                result = genie.get_message_attachment_query_result(
                    space, message.conversation_id, message.message_id or message.id, part.attachment_id
                ).statement_response
                columns = [c.name for c in result.manifest.schema.columns]
                answer["rows"] = pd.DataFrame((result.result and result.result.data_array) or [], columns=columns)
        return answer
    except TimeoutError as error:
        raise AppError("Genie took longer than 3 minutes. Try a shorter question.") from error
    except Exception as error:
        log.exception("genie question failed")
        raise AppError("Genie could not answer. Check that the Genie space is shared with you, then try again.") from error


def show_genie():
    st.subheader("Ask Genie about the sales data")
    st.caption("Genie also runs with your own permissions. Follow-up questions continue the conversation.")
    with st.form("genie", clear_on_submit=True):
        question = st.text_input("Question", placeholder="What is total revenue by region?")
        asked = st.form_submit_button("Ask Genie")
    if asked and question.strip():
        try:
            with st.spinner("Genie is working on it"):
                st.session_state.setdefault("genie_answers", []).insert(0, ask_genie(question.strip()))
        except AppError as problem:  # shown here, so the earlier answers stay on the page
            st.error(str(problem))
    for answer in st.session_state.get("genie_answers", []):
        with st.container(border=True):
            st.markdown(f"**{answer['question']}**")
            for text in answer["text"] or ["Genie returned no text."]:
                st.write(text.replace("$", r"\$"))
            if answer["rows"] is not None:
                st.dataframe(answer["rows"], hide_index=True)
            if answer["sql"]:
                with st.expander("SQL that Genie wrote"):
                    st.code(answer["sql"], language="sql")


# ---- Agent (model serving endpoint) ----
def ask_agent(messages: list[dict], endpoint: str, timeout: float) -> str:
    """Call the agent's serving endpoint as the app. Every failure becomes a message that says what to do next."""
    config = Config()
    try:
        response = requests.post(
            f"{config.host}/serving-endpoints/{endpoint}/invocations",
            headers=config.authenticate(),
            json={"input": messages},
            timeout=(10, timeout),
        )
        response.raise_for_status()
        return response.json()["output"][0]["content"][0]["text"]
    except requests.Timeout as error:
        log.warning("agent: no answer within %s seconds", timeout)
        raise AppError(
            f"The agent did not answer within {timeout:g} seconds. It may be starting after a quiet period. Try again in a "
            "few minutes."
        ) from error
    except requests.HTTPError as error:
        status = error.response.status_code
        log.warning("agent: HTTP %s", status)
        reasons = {
            403: "The app has no permission to call the agent. Ask the app owner to check the app's resources.",
            404: "The agent endpoint was not found. Ask the app owner to check the app's resources.",
            429: "The agent is busy. Wait a minute and try again.",
        }
        raise AppError(reasons.get(status, f"The agent failed (HTTP {status}). Try again, or rephrase the question.")) from error
    except requests.RequestException as error:
        log.warning("agent: %s", type(error).__name__)
        raise AppError("The agent could not be reached. Try again in a minute.") from error
    except (KeyError, IndexError, TypeError, ValueError) as error:
        log.exception("agent: unexpected response")
        raise AppError("The agent sent an answer that the app could not read.") from error


def show_agent():
    st.subheader("Ask the agent about revenue and definitions")
    st.caption("The agent returns monthly totals for the whole company, the same for every user, and cites the documentation.")
    endpoint, timeout = os.environ["AGENT_ENDPOINT"], AGENT_TIMEOUT_SECONDS
    with st.expander("Test the error handling"):
        test = st.radio("Next call", ["Normal", "Time out after 1 second", "Endpoint that does not exist"], horizontal=True)
    if test == "Time out after 1 second":
        timeout = 1
    elif test == "Endpoint that does not exist":
        endpoint = "missing-endpoint"

    history = st.session_state.setdefault("agent_messages", [])
    with st.form("agent", clear_on_submit=True):
        question = st.text_input("Question", placeholder="What was revenue in May 2018, and does it include freight?")
        asked = st.form_submit_button("Ask the agent")
    if asked and question.strip():
        new = {"role": "user", "content": question.strip()}
        try:
            with st.spinner("The agent is working on it"):
                answer = ask_agent([*history, new], endpoint, timeout)
            history += [new, {"role": "assistant", "content": answer}]  # a failed question is not kept
        except AppError as problem:  # shown here, so the conversation stays on the page
            st.error(str(problem))
    if history and st.button("New conversation"):
        history.clear()
    for message in history:
        with st.chat_message(message["role"]):
            st.write(message["content"].replace("$", r"\$"))


st.set_page_config(page_title="Olist sales", layout="wide")
st.title("Olist sales")
for tab, show in zip(st.tabs(["Sales", "Ask Genie", "Ask the agent"]), (show_sales, show_genie, show_agent)):
    with tab:
        try:
            show()
        except AppError as problem:  # one failing tab must not stop the others
            st.error(str(problem))
