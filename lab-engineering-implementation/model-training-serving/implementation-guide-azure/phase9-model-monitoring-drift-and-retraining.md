# Phase 9 – Model Monitoring, Data Drift Detection, and Automated Retraining

## Lab Guide: Operating Models in Production with Azure ML Model Monitoring, Azure Monitor, and Azure ML Pipelines

**Lab Duration:** **3–4 Hours**

---

# Phase Objective

Participants have built a complete production ML solution: data preparation, feature engineering, training, tuning, evaluation, explainability, registry, and deployment.

**Deploying a model is not the end of the lifecycle.** Models degrade as customer behavior, products, prices, the economy, seasonality, and upstream data quality change. This is **model drift**.

In this phase, participants build the operating loop:

* **Capture** every inference with the data collector.
* **Monitor** health with Azure Monitor and Application Insights.
* **Detect** data quality issues and drift with Azure ML model monitoring.
* **Alert** through action groups.
* **Retrain automatically** with an Azure ML pipeline, triggered on a schedule, on new data, or on drift.

---

# Learning Objectives

By the end of this phase, participants will be able to:

* Collect production inputs and outputs from an online endpoint.
* Configure model monitoring signals (data drift, prediction drift, data quality) against a training baseline.
* Monitor endpoint health metrics, and build a dashboard and alerts.
* Build a reusable training pipeline from YAML components.
* Schedule the pipeline, and trigger it from new-data and drift events.
* Explain continuous MLOps and where human approval belongs.

---

# Enterprise MLOps Architecture

```text
                    Managed online endpoint (blue)
                                │
                                ▼
                       Incoming predictions
                                │
                                ▼
            Data collector (model_inputs / model_outputs)
                                │
               ┌────────────────┴────────────────┐
               ▼                                 ▼
   Azure Monitor metrics + App Insights   Collected data (blob storage)
               │                                 │
               ▼                                 ▼
     Endpoint health alerts            Azure ML model monitoring (daily)
     (action group → email/Teams)      data drift · prediction drift · data quality
               │                                 │
               └────────────────┬────────────────┘
                                ▼
                         Drift detected?
                        ┌───────┴────────┐
                        No              Yes ──► Event Grid ──► Function
                        │                                         │
                        ▼                                         ▼
                 Continue serving          Azure ML pipeline: prep → train → evaluate → register
                                                                  │   (also: monthly schedule,
                                                                  │    new data in raw-data/)
                                                                  ▼
                                           Model registry (PendingApproval) → manual approval
                                                                  ▼
                                                     Blue/green deployment (Phase 8/10)
```

| SageMaker | Azure |
|---|---|
| Data Capture | Data collector (`azureml-ai-monitoring`) on the deployment |
| Model Monitor baseline job | Reference data on each monitoring signal (training MLTable) |
| Model Monitor schedule | `MonitorSchedule` (serverless Spark) |
| CloudWatch metrics, dashboards, alarms | Azure Monitor metrics, Azure dashboards / Workbooks, metric alerts |
| SNS | Action groups (email, SMS, Teams/webhook, Logic App, Function) |
| SageMaker Pipelines | Azure ML pipelines |
| EventBridge schedule | Azure ML job schedule |
| S3 event → EventBridge | Event Grid `BlobCreated` → Azure Function |

---

# Production Challenges

Six months after go-live, new pricing plans launch, 5G adoption shifts usage, and payment methods change. The model has never seen this data. Without monitoring, the business suffers revenue loss and wrong predictions. With monitoring, drift is detected early and retraining is automatic.

---

# Input

From Phase 8: the production endpoint (with the data collector enabled), the batch scoring pipeline, the approved model, `churn-train-mltable:1`, and the feature store.

# Expected Output

* An Azure dashboard and Workbook.
* A model monitor with data drift, prediction drift, and data quality signals.
* Alerts.
* An Azure ML retraining pipeline.
* A monthly schedule and event triggers.

---

# Task 1 – Enable Data Capture

The **blue** deployment from Phase 8 already has the data collector enabled, and `score.py` calls `Collector(name="model_inputs")` and `Collector(name="model_outputs")`. To verify:

```python
from lab_config import ml_client
d = ml_client.online_deployments.get(name="blue", endpoint_name="churn-johnlab")
print(d.data_collector.collections.keys())     # dict_keys(['model_inputs', 'model_outputs'])
```

Collected data lands in the workspace's default blob datastore under `modelDataCollector/<endpoint>/<deployment>/<collection>/yyyy/MM/dd/HH/*.jsonl`. Inputs and outputs are linked by a correlation ID.

Without captured data there is no monitoring and no drift detection.

Generate traffic so there is data to analyze:

```python
for _ in range(50):
    ml_client.online_endpoints.invoke(endpoint_name="churn-johnlab", request_file="sample.json")
```

---

# Task 2 – Review Captured Data

Browse **Data → Datastores → workspaceblobstore → modelDataCollector/churn-johnlab/blue/model_inputs/**. Each record contains the request features, a timestamp, and a correlation ID. The matching `model_outputs` record holds `churn_probability` and `prediction`.

Why store production predictions? For drift analysis, performance measurement once true churn labels arrive, audit, and building future training sets.

---

# Task 3 – Define the Baseline (Reference Data)

Model monitoring compares production data with a **reference dataset**. Use the training data as an MLTable (`churn-train-mltable:1` from Phase 3). The monitor computes per-feature statistics (distribution, mean, min, max, null rate, category frequencies) on both sides. You don't need a separate baseline job.

---

# Task 4 – Configure Azure ML Model Monitoring

```python
from azure.ai.ml import Input
from azure.ai.ml.entities import (
    AlertNotification, MonitoringTarget, MonitorDefinition, MonitorSchedule,
    RecurrencePattern, RecurrenceTrigger, ServerlessSparkCompute, ReferenceData,
    DataDriftSignal, PredictionDriftSignal, DataQualitySignal,
    DataDriftMetricThreshold, NumericalDriftMetrics, CategoricalDriftMetrics,
)

reference = ReferenceData(
    input_data=Input(path="azureml:churn-train-mltable:1", type="mltable"),
    data_context="training",
    target_column_name="churn",
)

signals = {
    "feature-drift": DataDriftSignal(
        reference_data=reference,
        metric_thresholds=DataDriftMetricThreshold(
            numerical=NumericalDriftMetrics(jensen_shannon_distance=0.1),
            categorical=CategoricalDriftMetrics(pearsons_chi_squared_test=0.1),
        ),
    ),
    "prediction-drift": PredictionDriftSignal(reference_data=reference),
    "data-quality": DataQualitySignal(reference_data=reference),
}

monitor = MonitorSchedule(
    name="churn-production-monitor",
    trigger=RecurrenceTrigger(frequency="day", interval=1,
                              schedule=RecurrencePattern(hours=3, minutes=0)),
    create_monitor=MonitorDefinition(
        compute=ServerlessSparkCompute(instance_type="standard_e4s_v3", runtime_version="3.4"),
        monitoring_target=MonitoringTarget(ml_task="classification",
                                           endpoint_deployment_id="azureml:churn-johnlab:blue"),
        monitoring_signals=signals,
        alert_notification=AlertNotification(emails=["ml-team@contoso.com"]),
    ),
)
ml_client.schedules.begin_create_or_update(monitor).result()
```

| Setting | Value |
|---|---|
| Signals | Data drift, prediction drift, data quality (feature-attribution drift is optional) |
| Target | `churn-johnlab:blue` (production data is found automatically from the data collector) |
| Schedule | Daily, 03:00 UTC |
| Baseline | Training MLTable |
| Notification | Email when any signal breaches its threshold |

Expected Result

**Studio → Monitoring → churn-production-monitor** shows the signal list. After the first run, it shows per-feature drift and quality results.

> The monitor runs on serverless Spark and bills per run. Disable the schedule when you
> finish the lab: `ml_client.schedules.begin_disable("churn-production-monitor")`.

---

# Task 5 – Detect Data Drift

Simulate a price change: send requests with `monthly_charges` multiplied by about 1.6 (for example, ₹850 becomes ₹1400 on average).

```python
import json, pandas as pd

test = pd.read_csv(ml_client.data.get("churn-test", version="1").path).drop(columns=["churn"])
drifted = test.assign(monthly_charges=test["monthly_charges"] * 1.6)
for chunk in range(0, len(drifted), 5):
    json.dump({"data": drifted.iloc[chunk:chunk + 5].to_dict(orient="records")}, open("drift.json", "w"))
    ml_client.online_endpoints.invoke(endpoint_name="churn-johnlab", request_file="drift.json")
```

Trigger an on-demand monitor run from Studio (**Monitoring → Run now**) or wait for the daily run. The **feature-drift** signal flags `monthly_charges` (and the derived features).

Why is this dangerous? The model is extrapolating beyond the data it was trained on.

---

# Task 6 – Detect Missing Features

Send requests where `payment_method_*` columns are null for 35% of records, simulating a front-end bug. The **data-quality** signal reports the null-value rate exceeding the baseline.

Likely root cause: an application bug or an upstream schema change, not real customer behavior. Retraining is not the fix. Fix the source.

---

# Task 7 – Detect Prediction Drift

If the average churn probability moves from about 22% (validation) to 61% (production), the **prediction-drift** signal fires.

Questions

* Has customer behavior really changed? Check with the retention team.
* Is the model degrading, or are the inputs drifting?
* Once true labels arrive (90-day churn), join them on `customer_id` to measure real precision and recall. You can add a **model-performance** signal for this.

---

# Task 8 – Monitor Endpoint Health

Go to **Azure portal → the online endpoint resource → Metrics** (namespace *Machine Learning online endpoint* or *deployment*).

| Metric | Level | Meaning |
|---|---|---|
| `RequestsPerMinute` | Endpoint | Traffic, split by deployment and status code class |
| `RequestLatency_P90` / `P95` | Endpoint | Latency seen by clients (ms) |
| `CpuUtilizationPercentage` | Deployment | Compute saturation |
| `MemoryUtilizationPercentage` | Deployment | Memory pressure |
| `DeploymentCapacity` | Deployment | Instances running |
| `DataCollectionErrorsPerMinute` | Deployment | The collector is failing, so monitoring is blind |

Application Insights (enabled with `app_insights_enabled=True`) adds request traces and the `logging` output from `score.py`.

Which metric affects customer experience most? **Latency (P95).**

---

# Task 9 – Build a Dashboard

Pin the metric charts to an **Azure dashboard**, or build an **Azure Monitor Workbook**:

| Widget | Purpose |
|---|---|
| Requests per minute by deployment | Traffic |
| P95 latency | Performance |
| 5xx count | Reliability |
| CPU and memory % | Scaling |
| Instance count | Autoscale behavior |
| Model monitor signal status (link to Studio) | Model quality |

Example Log Analytics query (App Insights) for error rate:

```kusto
requests
| where timestamp > ago(1h) and cloud_RoleName has "churn-johnlab"
| summarize total = count(), failed = countif(success == false) by bin(timestamp, 5m)
| extend error_rate = 100.0 * failed / total
```

---

# Task 10 – Configure Alerts and Notifications

```bash
az monitor action-group create -g $RG -n ag-churn-mlops --short-name churnops \
  --action email mlteam ml-team@contoso.com

ENDPOINT_ID=$(az ml online-endpoint show -n churn-johnlab -g $RG -w $WS --query id -o tsv)
DEPLOYMENT_ID=$(az ml online-deployment show -e churn-johnlab -n blue -g $RG -w $WS --query id -o tsv)

az monitor metrics alert create -g $RG -n churn-latency-p95 --scopes $ENDPOINT_ID \
  --condition "avg RequestLatency_P95 > 150" --window-size 5m --evaluation-frequency 1m \
  --action ag-churn-mlops --severity 2

az monitor metrics alert create -g $RG -n churn-cpu-high --scopes $DEPLOYMENT_ID \
  --condition "avg CpuUtilizationPercentage > 80" --window-size 10m --evaluation-frequency 5m \
  --action ag-churn-mlops --severity 3
```

Add an error-rate alert as a **log search alert** on the KQL query from Task 9 (`error_rate > 2`). Metric dimension names (such as the status-code class) can vary, so confirm them in the Metrics blade first.

| Alert | Threshold | Source |
|---|---|---|
| Latency P95 | > 150 ms | Endpoint metric |
| Error rate | > 2% | App Insights log alert |
| CPU | > 80% | Deployment metric |
| Drift | Signal threshold breached | Model monitor email / Event Grid (Task 17) |

Who receives alerts? The ML engineer (drift), the platform team (latency, errors, capacity), and operations. Route them by severity in the action group.

---

# Task 11 – Build the Retraining Pipeline

The pipeline stages are:

```text
New data → prep (clean + features + split) → train (tuned XGBoost + diagnostics)
        → evaluate (test metrics + quality gate) → register (PendingApproval) → manual approval → deploy
```

Azure ML pipelines are defined from reusable **components**. Store them in Git, because Phase 10's CI/CD submits the same files.

```text
pipelines/
├── components/
│   ├── prep.yml   train.yml   evaluate.yml   register.yml
└── train-pipeline.yml
src/
├── prep.py  train_xgb.py  common.py  evaluate.py  register.py
```

Why automate? For repeatability, speed, consistent quality gates, and lineage on every run.

---

# Task 12 – Create the Processing Step

`pipelines/components/prep.yml`

```yaml
$schema: https://azuremlschemas.azureedge.net/latest/commandComponent.schema.json
name: churn_prep
version: "1"
type: command
display_name: Prepare churn data
inputs:
  raw_data: {type: uri_folder}
outputs:
  train: {type: uri_file}
  validation: {type: uri_file}
  test: {type: uri_file}
code: ../../src
environment: azureml:churn-train-env@latest
command: >-
  python prep.py --raw_data ${{inputs.raw_data}}
  --train ${{outputs.train}} --validation ${{outputs.validation}} --test ${{outputs.test}}
```

`src/prep.py` packages the Phase 2 and 3 notebook logic as a script:

```python
import argparse
import os

import pandas as pd
from sklearn.model_selection import train_test_split

p = argparse.ArgumentParser()
for a in ["--raw_data", "--train", "--validation", "--test"]:
    p.add_argument(a)
args = p.parse_args()

read = lambda f: pd.read_csv(os.path.join(args.raw_data, f))
df = (read("customers.csv").merge(read("billing.csv"), on="customer_id")
      .merge(read("usage.csv"), on="customer_id").merge(read("support.csv"), on="customer_id")
      .merge(read("churn.csv"), on="customer_id")).drop_duplicates()

for c in ["monthly_charges", "total_charges", "data_usage_gb", "voice_minutes", "satisfaction_score"]:
    df[c] = df[c].fillna(df[c].median())
for c in ["payment_method", "region", "contract_type", "customer_segment"]:
    df[c] = df[c].fillna(df[c].mode()[0])
df["churn"] = df["churn"].map({"Yes": 1, "No": 0}).astype(int)

df["customer_lifetime_value"] = df["monthly_charges"] * df["tenure_months"]
df["average_monthly_spend"] = df["total_charges"] / (df["tenure_months"] + 1)
df["complaint_ratio"] = df["complaint_count"] / (df["tickets"] + 1)
df["support_calls_per_month"] = df["support_calls"] / (df["tenure_months"] + 1)
df["payment_risk"] = df["outstanding_balance"] / (df["monthly_charges"] + 1)
df["engagement_score"] = df["voice_minutes"] + df["data_usage_gb"] - df["complaint_count"] * 10
df["risk_score"] = df["complaint_count"] * 2 + df["support_calls"] + (10 - df["satisfaction_score"])
df = pd.get_dummies(df, columns=["gender", "region", "payment_method", "contract_type",
                                 "internet_package", "customer_segment", "streaming_service"],
                    drop_first=True, dtype=int)

train, tmp = train_test_split(df, test_size=0.30, random_state=42, stratify=df["churn"])
val, test = train_test_split(tmp, test_size=0.50, random_state=42, stratify=tmp["churn"])
train.to_csv(args.train, index=False); val.to_csv(args.validation, index=False)
test.to_csv(args.test, index=False)
```

---

# Task 13 – Create the Training Step

`pipelines/components/train.yml` wraps `train_xgb.py` (Phases 4 and 7). The **tuned hyperparameters** from Phase 5 are the defaults:

```yaml
$schema: https://azuremlschemas.azureedge.net/latest/commandComponent.schema.json
name: churn_train_xgb
version: "1"
type: command
inputs:
  train: {type: uri_file}
  validation: {type: uri_file}
  max_depth: {type: integer, default: 5}
  eta: {type: number, default: 0.08}
  num_round: {type: integer, default: 300}
  subsample: {type: number, default: 0.78}
outputs:
  model: {type: uri_folder}
code: ../../src
environment: azureml:churn-train-env@latest
command: >-
  python train_xgb.py --train ${{inputs.train}} --validation ${{inputs.validation}}
  --max_depth ${{inputs.max_depth}} --eta ${{inputs.eta}} --num_round ${{inputs.num_round}}
  --subsample ${{inputs.subsample}} --model_output ${{outputs.model}}
```

The Phase 7 diagnostic rules still apply. A blocking violation fails this step, so nothing is registered.

---

# Task 14 – Create the Evaluation Step (Quality Gate)

`src/evaluate.py`

```python
import argparse
import json
import os
import sys

import mlflow
import mlflow.sklearn

from common import classification_metrics, load_xy

GATES = {"auc": 0.90, "precision": 0.85, "recall": 0.80}

p = argparse.ArgumentParser()
p.add_argument("--model"); p.add_argument("--test"); p.add_argument("--report")
a = p.parse_args()

model = mlflow.sklearn.load_model(a.model)
X, y = load_xy(a.test)
m = classification_metrics(y, model.predict_proba(X)[:, 1])
mlflow.log_metrics({f"test_{k}": v for k, v in m.items()})

failed = {k: round(m[k], 4) for k, t in GATES.items() if m[k] < t}
os.makedirs(a.report, exist_ok=True)
json.dump({"metrics": m, "gates": GATES, "failed": failed}, open(os.path.join(a.report, "eval.json"), "w"))

if failed:
    sys.exit(f"Quality gate failed: {failed}")       # pipeline FAILED → no registration
```

`pipelines/components/evaluate.yml` declares inputs `model` (uri_folder) and `test` (uri_file), output `report` (uri_folder), and the command `python evaluate.py --model ${{inputs.model}} --test ${{inputs.test}} --report ${{outputs.report}}`.

The decision rule: if the metrics meet the gates, continue to registration. Otherwise the pipeline is **FAILED**, and nothing is registered or deployed.

---

# Task 15 – Register Automatically (Pending Approval)

`src/register.py`

```python
import argparse
import json
import os

import mlflow
import mlflow.sklearn
from mlflow.tracking import MlflowClient

NAME = "customer-churn-model"
p = argparse.ArgumentParser()
p.add_argument("--model"); p.add_argument("--report")
a = p.parse_args()

report = json.load(open(os.path.join(a.report, "eval.json")))
client = MlflowClient()

# Champion/challenger: only register if not worse than the current approved model
champion_auc = max((float(v.tags.get("test_auc", 0)) for v in client.search_model_versions(f"name='{NAME}'")
                    if v.tags.get("approval_status") == "Approved"), default=0.0)
if report["metrics"]["auc"] < champion_auc:
    print(f"Challenger AUC {report['metrics']['auc']:.4f} < champion {champion_auc:.4f}; not registering")
else:
    info = mlflow.sklearn.log_model(mlflow.sklearn.load_model(a.model), artifact_path="model")
    mv = mlflow.register_model(info.model_uri, NAME)
    for k, v in {"approval_status": "PendingApproval", "test_auc": f"{report['metrics']['auc']:.4f}",
                 "test_recall": f"{report['metrics']['recall']:.4f}", "source": "retraining-pipeline"}.items():
        client.set_model_version_tag(NAME, mv.version, k, v)
    print("registered", NAME, mv.version)
```

`pipelines/components/register.yml` declares inputs `model` (uri_folder) and `report` (uri_folder), and the command `python register.py --model ${{inputs.model}} --report ${{inputs.report}}`.

The full pipeline is `pipelines/train-pipeline.yml`:

```yaml
$schema: https://azuremlschemas.azureedge.net/latest/pipelineJob.schema.json
type: pipeline
display_name: churn-retraining
experiment_name: customer-churn-pipeline
settings:
  default_compute: azureml:cpu-cluster
inputs:
  raw_data:
    type: uri_folder
    path: azureml://datastores/churnlake/paths/raw-data/
jobs:
  prep:
    type: command
    component: ./components/prep.yml
    inputs:
      raw_data: ${{parent.inputs.raw_data}}
  train:
    type: command
    component: ./components/train.yml
    inputs:
      train: ${{parent.jobs.prep.outputs.train}}
      validation: ${{parent.jobs.prep.outputs.validation}}
  evaluate:
    type: command
    component: ./components/evaluate.yml
    inputs:
      model: ${{parent.jobs.train.outputs.model}}
      test: ${{parent.jobs.prep.outputs.test}}
  register:
    type: command
    component: ./components/register.yml
    inputs:
      model: ${{parent.jobs.train.outputs.model}}
      report: ${{parent.jobs.evaluate.outputs.report}}
```

Submit it:

```python
from azure.ai.ml import load_job
pipeline_job = ml_client.jobs.create_or_update(load_job("pipelines/train-pipeline.yml"))
ml_client.jobs.stream(pipeline_job.name)
```

Should deployment always be automatic? In the enterprise, **usually no**. The pipeline stops at `PendingApproval`, and Phase 10's CD gate deploys only after a human approves.

---

# Task 16 – Schedule Retraining

```python
from azure.ai.ml import load_job
from azure.ai.ml.entities import JobSchedule, RecurrenceTrigger, RecurrencePattern

schedule = JobSchedule(
    name="churn-monthly-retrain",
    trigger=RecurrenceTrigger(frequency="month", interval=1,
                              schedule=RecurrencePattern(month_days=[1], hours=2, minutes=0)),
    create_job=load_job("pipelines/train-pipeline.yml"),
)
ml_client.schedules.begin_create_or_update(schedule).result()
```

> The AWS lab uses "first Sunday 02:00". Standard cron can't express "first Sunday" reliably,
> because day-of-month and day-of-week are ORed. This lab uses the **1st of each month at
> 02:00 UTC**.

Expected Result

**Studio → Jobs → Schedules** shows `churn-monthly-retrain` with its next run time.

---

# Task 17 – Event-Based Retraining

### 17.1 New data arrives in `raw-data/`

```text
New file in ADLS Gen2 raw-data/ → Event Grid (BlobCreated) → Azure Function → submit pipeline job
```

```bash
FUNC_ID=$(az functionapp function show -g $RG -n func-churn-johnlab --function-name on_new_data --query id -o tsv)

az eventgrid event-subscription create -n churn-new-data \
  --source-resource-id $LAKE_ID --endpoint-type azurefunction --endpoint $FUNC_ID \
  --included-event-types Microsoft.Storage.BlobCreated \
  --subject-begins-with /blobServices/default/containers/teleconnect-churn/blobs/raw-data/ \
  --advanced-filter data.api StringIn FlushWithClose PutBlob PutBlockList
```

Add the function to `function_app.py`, and grant the Function's managed identity **AzureML Data Scientist** on the workspace:

```python
from azure.ai.ml import MLClient, load_job
from azure.identity import ManagedIdentityCredential

@app.event_grid_trigger(arg_name="event")
def on_new_data(event: func.EventGridEvent):
    logging.info("new data: %s", event.subject)
    ml = MLClient(ManagedIdentityCredential(), os.environ["SUB_ID"], os.environ["RG"], os.environ["WS"])
    job = ml.jobs.create_or_update(load_job("pipelines/train-pipeline.yml"),
                                   experiment_name="customer-churn-pipeline")
    logging.info("submitted %s", job.name)
```

Deploy `pipelines/` and `src/` inside the Function app package. `load_job` resolves the component `code:` paths relative to the YAML file and uploads them on each submission.

The `data.api` filter matters. ADLS Gen2 uploads emit several events, and `FlushWithClose` marks the file as complete. Without the filter, a single upload can trigger several retraining runs.

### 17.2 Drift detected

Model-monitor runs are Azure ML jobs. Subscribe a second Event Grid subscription on the **workspace** to `Microsoft.MachineLearningServices.RunStatusChanged`. Filter on the monitor's run tag that indicates a threshold breach, then send matching events to the same Function. Check the exact tag name in the current Azure ML model-monitoring documentation. Typically the flow opens a ticket and notifies the team before retraining, because some drift (Task 6) needs a data fix rather than a new model.

Benefits: faster adaptation, an automatic response, and less manual effort.

---

# Task 18 – End-to-End Test

1. Upload a modified `usage.csv` to `raw-data/`.
2. Event Grid fires and the Function submits the pipeline.
3. Prep, train, evaluate (gate), and register run in sequence.
4. A new version appears with `approval_status=PendingApproval`.
5. Approve it (Phase 7).
6. Deploy it as green and shift traffic (Phase 8, automated in Phase 10).

---

# Task 19 – Review the Complete MLOps Lifecycle

```text
Business problem → Data collection → EDA → Feature engineering → Training → Tuning
→ Evaluation → Explainability & fairness → Registry → Approval → Deployment
→ Monitoring → Retraining → Continuous improvement
```

---

# Best Practices

### Monitoring

* Enable the data collector on every production deployment, and alert on `DataCollectionErrorsPerMinute`.
* Use a high-quality training baseline, and review the thresholds after the first weeks.
* Monitor both infrastructure (latency, errors, CPU) and ML signals (drift, quality, prediction distribution).

### Retraining

* Retrain on drift beyond agreed thresholds or on new labelled data, not blindly.
* Keep pipelines in Git and components versioned, so every run is reproducible.
* Use champion/challenger: never register a model worse than the approved one.

### Governance

* Never deploy straight from a retraining pipeline. Stop at `PendingApproval`.
* Keep lineage across data asset, pipeline run, model version, and deployment.

### Operations

* Use dashboards and Workbooks for shared visibility.
* Route alerts by severity through action groups.
* Disable lab monitors and schedules when you finish, because they bill per run.

---

# Deliverables

1. Azure dashboard or Workbook showing endpoint health.
2. Model monitor configuration (`churn-production-monitor`).
3. Data quality signal results.
4. Feature drift results (from the simulated price change).
5. Prediction drift analysis.
6. Metric and log alerts, and the action group.
7. Retraining pipeline YAML and component scripts.
8. Monthly schedule (`churn-monthly-retrain`).
9. Event Grid subscription and Function for new-data triggers.
10. An end-to-end MLOps architecture diagram.

---

# Validation Checklist

| Validation | Expected Result |
|---|---|
| Data collector enabled and data present | ✓ |
| Monitor schedule created | ✓ |
| Training baseline configured | ✓ |
| Drift detected on simulated data | ✓ |
| Endpoint metrics visible in Azure Monitor | ✓ |
| Dashboard created | ✓ |
| Alerts and action group configured | ✓ |
| Retraining pipeline runs end to end | ✓ |
| Monthly schedule configured | ✓ |
| New-data event triggers the pipeline | ✓ |

---

# Discussion Questions

1. Why do models degrade over time?
2. What is the difference between data drift, feature drift, prediction drift, and concept drift?
3. Why trigger retraining on business rules rather than on a fixed schedule alone?
4. Which metrics matter most for customer-facing endpoints?
5. Why keep human approval before deploying a retrained model?
6. How do Azure ML pipelines, the model registry, and model monitoring work together?
7. If a retrained model is worse than the current production model, what should the pipeline do?

---

# Final Exercise

Demonstrate the full loop: upload new data, watch the automatic pipeline run, review the metrics, approve, deploy green, shift traffic, and verify through APIM. Then observe the collected data and the monitor results. Explain how the solution delivers governance, scalability, reliability, and continuous improvement.

**Phase 10** removes the remaining manual steps with CI/CD.
