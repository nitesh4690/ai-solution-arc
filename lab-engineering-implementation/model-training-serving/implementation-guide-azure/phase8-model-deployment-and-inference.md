# Phase 8 – Model Deployment and Inference

## Lab Guide: Deploying Production Models with Azure ML Managed Online Endpoints and Batch Endpoints

**Lab Duration:** **3–3.5 Hours**

---

# Phase Objective

By the end of Phase 7, participants have an approved, versioned model in the Azure ML registry. In this phase they turn it into production services:

* **Real-time inference**: a managed online endpoint with blue and green deployments.
* **Batch inference**: a batch endpoint on the compute cluster.
* **Autoscaling**: Azure Monitor autoscale.
* **API integration**: Azure API Management + Azure Functions.
* **Endpoint monitoring**: Application Insights and Azure Monitor metrics.
* **Safe rollout**: traffic splitting, mirrored (shadow) traffic, and A/B tests.

---

# Learning Objectives

By the end of this phase, participants will be able to:

* Deploy only approved models from the registry.
* Explain endpoints, deployments, and traffic allocation.
* Write a scoring script that returns churn probabilities.
* Invoke endpoints with the SDK, the CLI, and REST using key or Entra ID auth.
* Configure autoscaling for a deployment.
* Publish a secured REST API with API Management and Functions.
* Run large-scale batch scoring with a batch endpoint.
* Compare online and batch inference, and roll out new versions safely.

---

# Enterprise Architecture

```text
                    Azure ML model registry (approval_status = Approved)
                                      │
                    ┌─────────────────┴──────────────────┐
                    ▼                                    ▼
      Managed online endpoint  churn-<you>      Batch endpoint  churn-batch-<you>
        ├─ deployment "blue"  (v2)  100%                 │  (cpu-cluster, parallel mini-batches)
        └─ deployment "green" (v3)   0% → 10% → 100%     ▼
                    │                           predictions/ in ADLS Gen2
                    ▼                                    │
      Azure API Management  ──►  Azure Function          ▼
      (Entra ID / subscription key, rate limit)   Marketing / Analytics (Power BI)
                    │
                    ▼
            Web / Mobile apps
                    │
     Application Insights + Azure Monitor metrics and alerts
```

| SageMaker concept | Azure ML concept |
|---|---|
| Model | Registered model (MLflow) |
| Endpoint configuration + production variants | **Deployments** under an endpoint, with a traffic map |
| Endpoint | **Managed online endpoint** (stable scoring URI + auth) |
| `invoke_endpoint` | POST to the scoring URI / `ml_client.online_endpoints.invoke` |
| Batch Transform | **Batch endpoint** with a model deployment |
| API Gateway + Lambda | **API Management** + **Azure Functions** |
| Application Auto Scaling | **Azure Monitor autoscale** on the deployment |
| Shadow variants | **Mirrored traffic** (`mirror_traffic`) |

---

# Enterprise Deployment Workflow

```text
Training → Evaluation → Model Registry → Approval → Online/Batch Deployment → Applications
```

---

# Why Deployment Matters

Training creates an **artifact**. Deployment turns it into a **service**.

For example: a customer logs into the portal, the profile features go to the endpoint, the model returns `churn_probability = 0.94`, and a retention offer is shown immediately.

---

# Input

* `customer-churn-model` version 2 (`approval_status=Approved`).
* `churn-train-env`.
* `feature_columns.json`.

# Expected Output

A real-time endpoint, a batch scoring job, a REST API, an autoscale configuration, and prediction results.

---

# Task 1 – Review the Registered Model

```python
from lab_config import ml_client

mv = ml_client.models.get("customer-churn-model", version="2")
assert mv.tags.get("approval_status") == "Approved", "Only approved models may be deployed"
print(mv.version, mv.tags, mv.properties)
```

Why deploy only approved models? Governance, auditability, and the evidence pack from Phases 6–7.

---

# Task 2 – Create the Scoring Script and Inference Environment

MLflow models can be deployed without code. That path returns `predict()` output (class labels). The business needs **probabilities**, request validation, and data capture, so use a scoring script.

`score/score.py`

```python
import json
import logging
import os

import mlflow.sklearn
import pandas as pd

FEATURES = None
model = None
THRESHOLD = float(os.getenv("DECISION_THRESHOLD", "0.5"))

try:                                   # data collection for monitoring (Phase 9)
    from azureml.ai.monitoring import Collector
    inputs_collector = Collector(name="model_inputs")
    outputs_collector = Collector(name="model_outputs")
except Exception:                      # local testing without the package
    inputs_collector = outputs_collector = None


def _find_mlmodel_dir(root):
    for dirpath, _, files in os.walk(root):
        if "MLmodel" in files:
            return dirpath
    raise FileNotFoundError("MLmodel not found under AZUREML_MODEL_DIR")


def init():
    global model, FEATURES
    model_dir = _find_mlmodel_dir(os.environ["AZUREML_MODEL_DIR"])
    model = mlflow.sklearn.load_model(model_dir)
    FEATURES = list(model.feature_names_in_)
    logging.info("Model loaded with %d features", len(FEATURES))


def run(raw_data):
    try:
        records = json.loads(raw_data)["data"]
        df = pd.DataFrame.from_records(records)
        ids = df.pop("customer_id") if "customer_id" in df else pd.Series(range(len(df)))
        missing = set(FEATURES) - set(df.columns)
        if missing:
            return {"error": f"missing features: {sorted(missing)}"}
        X = df.reindex(columns=FEATURES).astype(float)

        ctx = inputs_collector.collect(X) if inputs_collector else None
        proba = model.predict_proba(X)[:, 1]
        out = pd.DataFrame({"customer_id": ids.values, "churn_probability": proba.round(4),
                            "prediction": (proba >= THRESHOLD).astype(int)})
        if outputs_collector:
            outputs_collector.collect(out[["churn_probability", "prediction"]], ctx)

        out["label"] = out["prediction"].map({1: "Likely to Churn", 0: "Likely to Stay"})
        return out.to_dict(orient="records")
    except Exception as exc:          # never leak stack traces to callers
        logging.exception("scoring failed")
        return {"error": str(exc)}
```

`env/infer-conda.yml` is the Phase 4 environment plus the inference server and data collector:

```yaml
name: churn-infer-env
channels: [conda-forge]
dependencies:
  - python=3.10
  - pip
  - pip:
      - pandas==2.2.*
      - numpy<2.1
      - scikit-learn==1.5.*
      - xgboost==2.1.*
      - mlflow==2.16.*
      - azureml-inference-server-http
      - azureml-ai-monitoring
```

```python
from azure.ai.ml.entities import Environment
ml_client.environments.create_or_update(Environment(
    name="churn-infer-env",
    image="mcr.microsoft.com/azureml/openmpi4.1.0-ubuntu22.04:latest",
    conda_file="env/infer-conda.yml",
))
```

> Test locally before deploying to Azure: install `azureml-inference-server-http` on the
> compute instance and run `azmlinfsrv --entry_script score/score.py`. Or deploy with
> `local=True` (needs Docker).

---

# Task 3 – Create the Online Endpoint

```python
from azure.ai.ml.entities import ManagedOnlineEndpoint

endpoint = ManagedOnlineEndpoint(
    name="churn-johnlab",              # unique in the region
    auth_mode="key",                   # "aad_token" for Entra ID auth in production
    description="Customer churn real-time scoring",
    tags={"model": "customer-churn-model"},
)
ml_client.online_endpoints.begin_create_or_update(endpoint).result()
```

---

# Task 4 – Deploy the "blue" Deployment

```python
from azure.ai.ml.entities import (ManagedOnlineDeployment, CodeConfiguration,
                                  DataCollector, DeploymentCollection,
                                  OnlineRequestSettings, ProbeSettings)

blue = ManagedOnlineDeployment(
    name="blue",
    endpoint_name="churn-johnlab",
    model="azureml:customer-churn-model:2",
    environment="churn-infer-env@latest",
    code_configuration=CodeConfiguration(code="./score", scoring_script="score.py"),
    instance_type="Standard_DS3_v2",
    instance_count=1,
    app_insights_enabled=True,
    environment_variables={"DECISION_THRESHOLD": mv.tags.get("decision_threshold", "0.5")},
    request_settings=OnlineRequestSettings(request_timeout_ms=5000, max_concurrent_requests_per_instance=2),
    liveness_probe=ProbeSettings(initial_delay=30, period=10),
    data_collector=DataCollector(collections={
        "model_inputs": DeploymentCollection(enabled="true"),
        "model_outputs": DeploymentCollection(enabled="true"),
    }),
)
ml_client.online_deployments.begin_create_or_update(blue).result()

endpoint.traffic = {"blue": 100}
ml_client.online_endpoints.begin_create_or_update(endpoint).result()
```

Azure provisions the VM, pulls the image from ACR, mounts the model, and runs the liveness and readiness probes. This takes about **8–15 minutes**.

> Quota: Azure reserves 20% extra capacity for upgrades. One `Standard_DS3_v2` instance
> (4 vCPU) therefore needs about 5 vCPU of DSv2 quota.

---

# Task 5 – Understand Endpoint Components

```text
                  Client
                    │  HTTPS + key / Entra token
                    ▼
     Online endpoint (scoring URI, auth, traffic map)
             ┌──────┴──────┐
             ▼             ▼
     deployment blue   deployment green
     (model v2,        (model v3,
      env, score.py,    env, score.py,
      VM SKU × N)       VM SKU × N)
```

Discussion: what is the difference between an **endpoint** (a stable URI and auth), a **deployment** (model, code, environment, and compute), and a **model** (the artifact)?

---

# Task 6 – Invoke the Endpoint

Build a sample request from the test set:

```python
import json, pandas as pd

test = pd.read_csv(ml_client.data.get("churn-test", version="1").path)
sample = test.drop(columns=["churn"]).head(2)
json.dump({"data": sample.to_dict(orient="records")}, open("sample.json", "w"))

print(ml_client.online_endpoints.invoke(endpoint_name="churn-johnlab", request_file="sample.json"))
```

Expected Output

```json
[{"customer_id": 100123, "churn_probability": 0.9412, "prediction": 1, "label": "Likely to Churn"}, ...]
```

`0.94` means a **94% estimated probability of churn**.

---

# Task 7 – Invoke Through the REST Scoring URI

Enterprise applications don't use notebooks. They call the scoring URI, the equivalent of the SageMaker Runtime API.

```python
import requests

ep = ml_client.online_endpoints.get("churn-johnlab")
key = ml_client.online_endpoints.get_keys("churn-johnlab").primary_key

r = requests.post(ep.scoring_uri, data=open("sample.json").read(),
                  headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                  timeout=10)
print(r.status_code, r.json())
```

With `auth_mode="aad_token"`, callers send an Entra ID token for the resource `https://ml.azure.com` instead of a key. This is the recommended production setup, with no shared secrets.

---

# Task 8 – Build the REST API Façade (Azure Functions)

```text
Client → API Management (/churn/predict) → Azure Function → Online endpoint
```

The function adds input validation, business logic, and logging, and keeps the endpoint private.

`function_app.py` (Python v2 programming model)

```python
import json
import logging
import os
import urllib.request

import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)
SCORING_URI = os.environ["CHURN_SCORING_URI"]
ENDPOINT_KEY = os.environ["CHURN_ENDPOINT_KEY"]     # Key Vault reference, never plain text
REQUIRED = {"customer_id"}


@app.route(route="predict", methods=["POST"])
def predict(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse("invalid JSON", status_code=400)
    records = body if isinstance(body, list) else [body]
    if not all(REQUIRED <= r.keys() for r in records):
        return func.HttpResponse("customer_id is required", status_code=400)

    payload = json.dumps({"data": records}).encode()
    request = urllib.request.Request(SCORING_URI, data=payload, method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {ENDPOINT_KEY}"})
    with urllib.request.urlopen(request, timeout=10) as resp:
        result = json.loads(resp.read())
    logging.info("scored %d records", len(records))
    return func.HttpResponse(json.dumps(result), mimetype="application/json")
```

Deploy and configure it:

```bash
az functionapp create -g $RG -n func-churn-johnlab --consumption-plan-location $LOCATION \
  --runtime python --runtime-version 3.11 --functions-version 4 --os-type Linux \
  --storage-account $LAKE --assign-identity [system]

# Store the endpoint key in the workspace Key Vault, grant the Function's identity
# "Key Vault Secrets User", then reference the secret from app settings:
az functionapp config appsettings set -g $RG -n func-churn-johnlab --settings \
  CHURN_SCORING_URI="<scoring uri>" \
  CHURN_ENDPOINT_KEY="@Microsoft.KeyVault(SecretUri=https://<kv>.vault.azure.net/secrets/churn-endpoint-key/)"

func azure functionapp publish func-churn-johnlab
```

> In production, prefer `auth_mode="aad_token"` on the endpoint and have the Function call it
> with its **managed identity**. This needs a role with
> `Microsoft.MachineLearningServices/workspaces/onlineEndpoints/score/action`, and removes the
> key entirely.

---

# Task 9 – Publish Through Azure API Management

1. Create an APIM instance (the **Consumption** or **Developer** tier is fine for the lab).
2. Go to **APIs → Add API → Function App**, select `func-churn-johnlab`, and set the API URL suffix to `churn`.
3. Add an inbound policy:

```xml
<inbound>
  <base />
  <rate-limit calls="100" renewal-period="60" />
  <validate-jwt header-name="Authorization" failed-validation-httpcode="401">
    <openid-config url="https://login.microsoftonline.com/{tenant-id}/v2.0/.well-known/openid-configuration" />
    <audiences><audience>api://churn-api</audience></audiences>
  </validate-jwt>
  <set-header name="x-functions-key" exists-action="override">
    <value>{{churn-function-key}}</value>
  </set-header>
</inbound>
```

Expected Result

External applications call:

```text
POST https://<apim-name>.azure-api.net/churn/predict
```

---

# Task 10 – Test the REST API

Use Postman, `curl`, or Python `requests`. For the lab, skip the JWT policy and use the APIM subscription key:

```bash
curl -X POST "https://<apim-name>.azure-api.net/churn/predict" \
  -H "Ocp-Apim-Subscription-Key: <key>" -H "Content-Type: application/json" \
  -d @sample_record.json
```

Expected Output

```json
[{"customer_id": 100123, "churn_probability": 0.91, "prediction": 1, "label": "Likely to Churn"}]
```

Why expose APIs instead of direct endpoint access? For authentication, quotas, versioning, caching, a single front door, and a developer portal.

---

# Task 11 – Configure Autoscaling

Managed online deployments scale through **Azure Monitor autoscale**:

```bash
DEPLOYMENT_ID=$(az ml online-deployment show -e churn-johnlab -n blue -g $RG -w $WS --query id -o tsv)

az monitor autoscale create -g $RG -n churn-blue-autoscale \
  --resource $DEPLOYMENT_ID --min-count 1 --max-count 5 --count 1

az monitor autoscale rule create -g $RG --autoscale-name churn-blue-autoscale \
  --condition "CpuUtilizationPercentage > 70 avg 5m" --scale out 1
az monitor autoscale rule create -g $RG --autoscale-name churn-blue-autoscale \
  --condition "CpuUtilizationPercentage < 25 avg 10m" --scale in 1
```

| Setting | Value |
|---|---|
| Minimum instances | 1 (managed online endpoints can't scale to zero) |
| Maximum instances | 5 |
| Scale-out metric | `CpuUtilizationPercentage > 70%`; or request-based, `RequestsPerMinute` on the endpoint |

Autoscaling gives cost optimization, absorbs traffic spikes, and keeps latency within SLO.

---

# Task 12 – Batch Inference Requirement

Marketing needs churn scores for **5 million customers** each month. Real-time inference is unnecessary, so use a **batch endpoint**.

* Input: `batch/customers/*.csv` (split into many files, so mini-batches run in parallel).
* Output: `predictions/<run>/predictions.csv`.

---

# Task 13 – Create and Run the Batch Endpoint

`batch/batch_score.py`

```python
import os

import mlflow.sklearn
import pandas as pd

model = None


def init():
    global model
    root = os.environ["AZUREML_MODEL_DIR"]
    model_dir = next(d for d, _, f in os.walk(root) if "MLmodel" in f)
    model = mlflow.sklearn.load_model(model_dir)


def run(mini_batch):
    frames = []
    for path in mini_batch:
        df = pd.read_csv(path)
        X = df.reindex(columns=list(model.feature_names_in_)).astype(float)
        frames.append(pd.DataFrame({
            "customer_id": df["customer_id"],
            "churn_probability": model.predict_proba(X)[:, 1].round(4),
        }))
    return pd.concat(frames)          # one row per input record, appended to predictions.csv
```

```python
from azure.ai.ml import Input, Output
from azure.ai.ml.constants import AssetTypes, BatchDeploymentOutputAction
from azure.ai.ml.entities import (BatchEndpoint, ModelBatchDeployment,
                                  ModelBatchDeploymentSettings, BatchRetrySettings, CodeConfiguration)

ml_client.batch_endpoints.begin_create_or_update(BatchEndpoint(name="churn-batch-johnlab")).result()

ml_client.batch_deployments.begin_create_or_update(ModelBatchDeployment(
    name="xgb-v2", endpoint_name="churn-batch-johnlab",
    model="azureml:customer-churn-model:2",
    environment="churn-infer-env@latest",
    code_configuration=CodeConfiguration(code="./batch", scoring_script="batch_score.py"),
    compute="cpu-cluster",
    settings=ModelBatchDeploymentSettings(
        instance_count=4, max_concurrency_per_instance=2, mini_batch_size=5,
        output_action=BatchDeploymentOutputAction.APPEND_ROW, output_file_name="predictions.csv",
        retry_settings=BatchRetrySettings(max_retries=3, timeout=300), logging_level="info",
    ),
)).result()

ep = ml_client.batch_endpoints.get("churn-batch-johnlab")
ep.defaults.deployment_name = "xgb-v2"
ml_client.batch_endpoints.begin_create_or_update(ep).result()

batch_job = ml_client.batch_endpoints.invoke(
    endpoint_name="churn-batch-johnlab",
    inputs={"customers": Input(type=AssetTypes.URI_FOLDER,
                               path="azureml://datastores/churnlake/paths/batch/customers/")},
    outputs={"score": Output(type=AssetTypes.URI_FILE,
                             path="azureml://datastores/churnlake/paths/predictions/monthly/predictions.csv")},
)
ml_client.jobs.stream(batch_job.name)
```

For the lab, create `batch/customers/` by writing the test set without the `churn` column, split into about 10 files.

> Scale target: 5 million rows in under 30 minutes. Tune `instance_count`,
> `max_concurrency_per_instance`, and the number and size of input files. Each mini-batch is
> processed independently, and failed mini-batches are retried.

---

# Task 14 – Review Batch Predictions

```python
from lab_config import lake
preds = pd.read_csv(lake("predictions/monthly/predictions.csv"), header=None,
                    names=["customer_id", "churn_probability"], sep=r"[\s,]+", engine="python")
preds.sort_values("churn_probability", ascending=False).head(20)
```

> With `APPEND_ROW`, rows are concatenated without a header, and the delimiter depends on the
> SDK version (hence the flexible `sep`). If downstream systems need a fixed format, write your
> own CSV files from `run()` with `output_action=SUMMARY_ONLY`.

How can marketing use these? Export the top decile to the CRM campaign list and visualize segments in Power BI.

---

# Task 15 – Compare Real-Time and Batch

| Feature | Managed online endpoint | Batch endpoint |
|---|---|---|
| Response | Milliseconds | Minutes to hours |
| Scale | Individual requests | Millions of records |
| Cost | Always on (min 1 instance per deployment) | Pay per job; cluster scales to 0 |
| Example | Customer portal | Monthly marketing campaign |
| Latency | Low | High |
| Throughput | Moderate | Very high |

---

# Task 16 – Blue/Green Deployment (Native Traffic Split)

Deploy model version 3 as **green** next to blue, and test it with zero live traffic:

```python
green = ManagedOnlineDeployment(
    name="green", endpoint_name="churn-johnlab", model="azureml:customer-churn-model:3",
    environment="churn-infer-env@latest",
    code_configuration=CodeConfiguration(code="./score", scoring_script="score.py"),
    instance_type="Standard_DS3_v2", instance_count=1, app_insights_enabled=True,
    data_collector=blue.data_collector,          # keep monitoring coverage identical
)
ml_client.online_deployments.begin_create_or_update(green).result()

# Smoke-test green directly (no customer traffic yet)
ml_client.online_endpoints.invoke(endpoint_name="churn-johnlab", deployment_name="green",
                                  request_file="sample.json")

# Optional shadow test: copy 10% of live requests to green, discard its responses
endpoint.mirror_traffic = {"green": 10}
ml_client.online_endpoints.begin_create_or_update(endpoint).result()

# Progressive shift: 10% → 50% → 100%, checking metrics between steps
for split in [{"blue": 90, "green": 10}, {"blue": 50, "green": 50}, {"blue": 0, "green": 100}]:
    endpoint.mirror_traffic = {}
    endpoint.traffic = split
    ml_client.online_endpoints.begin_create_or_update(endpoint).result()
    # ...validate latency / error rate in Azure Monitor before continuing...
```

**Rollback** means setting `endpoint.traffic = {"blue": 100, "green": 0}`. This takes effect in seconds, with no redeploy. Delete the old deployment only after the new one is stable.

The result is zero downtime, safe deployment, and instant rollback.

---

# Task 17 – A/B Testing

Run `{"blue": 50, "green": 50}` for a fixed period. Use the deployment name returned in the `azureml-model-deployment` response header to attribute outcomes. Compare:

* Accuracy, from delayed ground truth.
* Latency (P95).
* Retention-campaign conversion.

When should A/B testing be used, rather than offline evaluation alone?

---

# Task 18 – Cost Optimization

| VM size | vCPU / RAM | Use case |
|---|---|---|
| Standard_DS2_v2 | 2 / 7 GiB | Development / test endpoints |
| Standard_DS3_v2 | 4 / 14 GiB | Production CPU (this lab) |
| Standard_F4s_v2 | 4 / 8 GiB | Compute-intensive, low-memory scoring |
| Standard_NC4as_T4_v3 | 4 / 28 GiB + T4 GPU | GPU inference (deep learning) |

Discussion: the cost of always-on versus batch, right-sizing from the Monitoring tab, reserved instances or savings plans, and deleting idle lab endpoints.

---

# Best Practices

* Deploy only `Approved` models, and check the tag in code and in CD.
* Use `aad_token` auth and managed identities. Keep keys in Key Vault if you must use them.
* Validate requests in the façade, and never return stack traces.
* Use autoscale with at least 2 instances in production for availability (SLA).
* Prefer batch endpoints for periodic large-scale scoring.
* Roll out with traffic splitting and mirroring, and keep the previous deployment until the new one is stable.
* Enable Application Insights and data collection on every production deployment.

---

# Deliverables

1. Screenshot of the online endpoint with its blue and green deployments.
2. Deployment configuration (instance type, probes, data collector).
3. Inference notebook (SDK and REST).
4. Azure Function code.
5. APIM API definition and policy.
6. Example REST request and response through APIM.
7. Screenshot of the batch endpoint job.
8. Batch predictions in the lake.
9. Comparison of real-time and batch inference.

---

# Validation Checklist

| Validation | Expected Result |
|---|---|
| Approved model deployed | ✓ |
| Endpoint and deployment healthy | ✓ |
| Predictions returned (SDK) | ✓ |
| REST scoring URI working | ✓ |
| Azure Function deployed | ✓ |
| APIM API working | ✓ |
| Batch endpoint job completed | ✓ |
| Predictions stored in ADLS Gen2 | ✓ |
| Autoscale configured | ✓ |
| Blue/green traffic shift and rollback demonstrated | ✓ |

---

# Discussion Questions

1. When should you use an online endpoint instead of a batch endpoint?
2. Why put API Management in front of the endpoint?
3. Which business scenarios benefit from batch scoring?
4. How does autoscale improve both performance and cost? Why can't online endpoints scale to zero?
5. What does mirrored traffic add beyond a staging environment?
6. How would you secure a production inference API exposed to external clients?

---

# Transition to Phase 9

Participants now serve predictions in real time and in batch. In **Phase 9 – Model Monitoring, Data Drift Detection, and Automated Retraining**, they will:

* Monitor endpoint health with **Azure Monitor** and **Application Insights**.
* Detect data quality issues and drift with **Azure ML model monitoring**.
* Alert through **action groups**.
* Automate retraining with **Azure ML pipelines**, **schedules**, and **Event Grid**.
