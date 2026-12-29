# Databricks notebook source
# MAGIC %md
# MAGIC # deployment_test
# MAGIC
# MAGIC Preparation for assignment 6.5: can Free Edition serve an agent, and can a served agent reach the model, the document
# MAGIC index and the revenue function? This is not the real agent. It calls each one once and reports what happened.
# MAGIC
# MAGIC It creates a registered model (`fde_lab.agents.deployment_test`) and a serving endpoint. Section 4 removes both.
# MAGIC Section 3 can take 15 minutes or more.

# COMMAND ----------

# MAGIC %pip install --upgrade "mlflow[databricks]>=3.1.3" "databricks-agents>=1.1.0"
# MAGIC dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 1: write the test agent and run it here

# COMMAND ----------

import json
import logging
import tempfile
from importlib.metadata import version
from pathlib import Path

import mlflow
from databricks.sdk import WorkspaceClient

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", force=True)
logger = logging.getLogger("deployment_test")
logger.setLevel(logging.INFO)

MODEL_NAME = "fde_lab.agents.deployment_test"
CHAT_MODEL = "databricks-meta-llama-3-3-70b-instruct"
INDEX = "fde_lab.docs.doc_chunks_index"
FUNCTION = "fde_lab.agents.monthly_revenue"
EXPECTED_REVENUE = "987648.07"  # November 2017, as the owner of the tables

mlflow.set_experiment("/Shared/fde-readiness-agents")
mlflow.set_registry_uri("databricks-uc")

# A served agent has no Spark session, so the function runs through the SQL warehouse instead of spark.sql.
AGENT_CODE = '''
import json
import time

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementParameterListItem
from mlflow.deployments import get_deploy_client
from mlflow.models import ModelConfig, set_model
from mlflow.pyfunc import ResponsesAgent
from mlflow.types.responses import ResponsesAgentRequest, ResponsesAgentResponse

CONFIG = ModelConfig().to_dict()  # the model_config given to log_model


def check_model(config):
    messages = [{"role": "user", "content": "Reply with the word ready."}]
    response = get_deploy_client("databricks").predict(
        endpoint=config["chat_model"], inputs={"messages": messages, "max_tokens": 10}
    )
    return response["choices"][0]["message"]["content"]


def check_index(config):
    response = WorkspaceClient().vector_search_indexes.query_index(
        index_name=config["index"], columns=["chunk_id"], query_text="definition of revenue", num_results=3
    )
    return [row[0] for row in response.result.data_array or []]


def check_function(config):
    api = WorkspaceClient().statement_execution
    result = api.execute_statement(
        statement=f"SELECT {config['function']}(:year_month)",
        warehouse_id=config["warehouse_id"],
        parameters=[StatementParameterListItem(name="year_month", value="2017-11")],
    )
    for _ in range(24):  # a stopped warehouse needs time to start
        if result.status.state.value not in ("PENDING", "RUNNING"):
            break
        time.sleep(5)
        result = api.get_statement(result.statement_id)
    if result.status.state.value != "SUCCEEDED":
        raise RuntimeError(f"{result.status.state.value}: {result.status.error}")
    return result.result.data_array[0][0]


class DeploymentTest(ResponsesAgent):
    def predict(self, request: ResponsesAgentRequest) -> ResponsesAgentResponse:
        report = {}
        for name, check in {"model": check_model, "index": check_index, "function": check_function}.items():
            try:
                report[name] = {"ok": True, "value": check(CONFIG)}
            except Exception as error:  # one blocked resource must not hide the others
                report[name] = {"ok": False, "value": f"{type(error).__name__}: {error}"[:400]}
        return ResponsesAgentResponse(output=[self.create_text_output_item(text=json.dumps(report), id="msg_1")])


set_model(DeploymentTest())
'''

warehouse_id = next(iter(WorkspaceClient().warehouses.list())).id  # Free Edition has one; the ID is not printed
model_config = {"chat_model": CHAT_MODEL, "index": INDEX, "function": FUNCTION, "warehouse_id": warehouse_id}
agent_file = Path(tempfile.mkdtemp()) / "deployment_test_agent.py"
agent_file.write_text(AGENT_CODE, encoding="utf-8")


def show(report_text: str, where: str):
    """Print one line per resource, and compare the revenue with what the owner sees."""
    report = json.loads(report_text)
    print(f"Checks run {where}:")
    for name, check in report.items():
        print(f"  {name:<10}{'ok' if check['ok'] else 'FAILED':<8}{check['value']}")
    if report["function"]["ok"] and report["function"]["value"] != EXPECTED_REVENUE:
        print(f"  Revenue should be {EXPECTED_REVENUE}. The row filter from 2.3 probably applies to this identity.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 2: log and register it
# MAGIC
# MAGIC `resources` lists what the served agent may use. Databricks gives the endpoint its own identity with access to these only.

# COMMAND ----------

from mlflow.models.resources import (
    DatabricksFunction,
    DatabricksServingEndpoint,
    DatabricksSQLWarehouse,
    DatabricksVectorSearchIndex,
)

with mlflow.start_run(run_name="deployment_test"):
    logged = mlflow.pyfunc.log_model(
        name="agent",
        python_model=str(agent_file),
        model_config=model_config,
        resources=[
            DatabricksServingEndpoint(endpoint_name=CHAT_MODEL),
            DatabricksVectorSearchIndex(index_name=INDEX),
            DatabricksFunction(function_name=FUNCTION),
            DatabricksSQLWarehouse(warehouse_id=warehouse_id),
        ],
        pip_requirements=[f"{p}=={version(p)}" for p in ("mlflow", "databricks-sdk", "databricks-agents")],
    )

QUESTION = {"input": [{"role": "user", "content": "Run the checks."}]}
local = mlflow.pyfunc.load_model(logged.model_uri).predict(QUESTION)
show(local["output"][0]["content"][0]["text"], "in this notebook, as you")  # expected: three times ok, revenue 987648.07

registered = mlflow.register_model(logged.model_uri, MODEL_NAME)
print(f"Registered {MODEL_NAME} version {registered.version}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 3: deploy it and ask the endpoint
# MAGIC
# MAGIC If `deploy` fails, the error is the answer: copy it, and skip to section 4.

# COMMAND ----------

from datetime import timedelta

from databricks import agents
from mlflow.deployments import get_deploy_client

deployment = agents.deploy(MODEL_NAME, registered.version, scale_to_zero=True)
print(f"Endpoint {deployment.endpoint_name}: waiting until it is ready")
endpoint = WorkspaceClient().serving_endpoints.wait_get_serving_endpoint_not_updating(
    deployment.endpoint_name, timeout=timedelta(minutes=40)
)
print(f"State: ready={endpoint.state.ready.value}, config_update={endpoint.state.config_update.value}")

served = get_deploy_client("databricks").predict(endpoint=deployment.endpoint_name, inputs=QUESTION)
show(served["output"][0]["content"][0]["text"], "in the endpoint, as its own identity")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 3b: ask the endpoint again, without deploying
# MAGIC
# MAGIC For checking a change made outside the agent, such as 6.5 step 1 in `setup.sql`. In a new session, run the install cell
# MAGIC and section 1 first, then skip to this cell. The endpoint may be asleep: if the first request times out, run it again.

# COMMAND ----------

from mlflow.deployments import get_deploy_client

ENDPOINT = "agents_" + MODEL_NAME.replace(".", "-")
checked = get_deploy_client("databricks").predict(
    endpoint=ENDPOINT, inputs={"input": [{"role": "user", "content": "Run the checks."}]}
)
show(checked["output"][0]["content"][0]["text"], "in the endpoint, as its own identity")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Section 4: clean up
# MAGIC
# MAGIC Free Edition limits the number of endpoints. Run this after the results are saved: set `DELETE = True`.
# MAGIC It permanently deletes the test endpoint and the test model, nothing else.

# COMMAND ----------

DELETE = False

if DELETE:
    agents.delete_deployment(model_name=MODEL_NAME)
    mlflow.MlflowClient().delete_registered_model(MODEL_NAME)
    print(f"Deleted the deployment and the model {MODEL_NAME}. Check on the Serving page that the endpoint is gone.")
else:
    print("Nothing deleted.")
