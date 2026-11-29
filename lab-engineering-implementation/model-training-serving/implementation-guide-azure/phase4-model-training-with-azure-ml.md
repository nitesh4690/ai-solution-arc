# Phase 4 – Model Training with Azure Machine Learning

## Lab Guide: Training Multiple Machine Learning Models as Azure ML Command Jobs

**Lab Duration:** **2.5–3 Hours**

---

# Phase Objective

In this phase, participants build and compare several machine learning models using **Azure ML command jobs** on a managed **compute cluster**. They don't train in the notebook.

Participants will:

* Package training code and a versioned **environment**.
* Train XGBoost, Logistic Regression (the Linear Learner equivalent), and Random Forest.
* Store model artifacts in the data lake and in MLflow.
* Track metrics automatically with MLflow.
* Compare model performance and cost.

---

# Learning Objectives

By the end of this phase, participants will be able to:

* Explain Azure ML managed training: jobs, environments, compute clusters, and outputs.
* Write portable training scripts that log to MLflow.
* Submit command jobs with the `azure-ai-ml` SDK v2.
* Monitor jobs in Studio and stream their logs.
* Compare runs and locate model artifacts.
* Decide when to use a custom Docker environment (the BYOC equivalent).

---

# Architecture

```text
              data assets churn-train / churn-validation
                               │
                               ▼
        Azure ML Command Job  (environment: churn-train-env, compute: cpu-cluster)
                               │
        ┌──────────────────────┼──────────────────────┐
        ▼                      ▼                      ▼
     XGBoost         Logistic Regression        Random Forest
        │                      │                      │
        └──────────────────────┼──────────────────────┘
                               ▼
        MLflow run (metrics, params, model)  +  ADLS models/<algo>/<job-name>/
```

---

# Algorithms Used

| Model | Framework | Azure ML approach | AWS counterpart |
|---|---|---|---|
| XGBoost | `xgboost` | Your own script, custom environment | Built-in XGBoost |
| Logistic Regression | `scikit-learn` | Your own script (`StandardScaler` + `LogisticRegression` pipeline) | Built-in Linear Learner |
| Random Forest | `scikit-learn` | Your own script | SKLearn estimator |
| LightGBM | `lightgbm` | Custom Docker environment in ACR (optional) | BYOC via ECR |

> Azure ML has **no built-in algorithm containers**. The equivalent of "pick an algorithm
> and set hyperparameters" is a short script plus a reusable environment. **AutoML**
> (`automl.classification`) is the closest no-code option and is an optional extension.

XGBoost, Logistic Regression, and Random Forest are mandatory. LightGBM is an advanced exercise.

---

# Input Data

Registered in Phase 3: `azureml:churn-train:1`, `azureml:churn-validation:1`, `azureml:churn-test:1`.

# Expected Output

```text
models/
  xgboost/<job-name>/           MLmodel, model.pkl, conda.yaml, ...
  logistic-regression/<job-name>/
  random-forest/<job-name>/
```

Each job also logs its model to MLflow under `model/`. Phase 7 registers it from there.

---

# Task 1 – Review the Training Dataset

```python
import pandas as pd
from lab_config import ml_client

train = pd.read_csv(ml_client.data.get("churn-train", version="1").path)
print(train.shape, train["churn"].mean())
assert train.isnull().sum().sum() == 0
assert "churn" in train and "customer_id" in train
```

Verify there are no missing values, that the target exists, and that all features are numeric.

---

# Task 2 – Create the Project Layout

```text
phase4/
├── src/
│   ├── common.py
│   ├── train_xgb.py
│   ├── train_lr.py
│   └── train_rf.py
└── env/
    └── conda.yml
```

---

# Task 3 – Create a Versioned Training Environment

`env/conda.yml`

```yaml
name: churn-train-env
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
      - azureml-mlflow
      - joblib
```

```python
from azure.ai.ml.entities import Environment

env = Environment(
    name="churn-train-env",
    image="mcr.microsoft.com/azureml/openmpi4.1.0-ubuntu22.04:latest",
    conda_file="env/conda.yml",
    description="Training environment for churn models",
)
ml_client.environments.create_or_update(env)
```

The first job that uses the environment builds the image into the workspace's **Azure Container Registry**, which takes about 5–10 minutes. Later jobs reuse the cached image.

---

# Task 4 – Shared Data Loader (`src/common.py`)

```python
import pandas as pd

TARGET, ID_COL = "churn", "customer_id"


def load_xy(path: str):
    df = pd.read_csv(path)
    y = df[TARGET].astype(int)
    X = df.drop(columns=[TARGET, ID_COL], errors="ignore").astype(float)
    return X, y


def classification_metrics(y_true, proba, threshold: float = 0.5) -> dict:
    from sklearn.metrics import (accuracy_score, f1_score, precision_score,
                                 recall_score, roc_auc_score)
    pred = (proba >= threshold).astype(int)
    return {
        "accuracy": accuracy_score(y_true, pred),
        "precision": precision_score(y_true, pred, zero_division=0),
        "recall": recall_score(y_true, pred, zero_division=0),
        "f1": f1_score(y_true, pred, zero_division=0),
        "auc": roc_auc_score(y_true, proba),
    }
```

---

# Task 5 – Train the XGBoost Model

## Why XGBoost?

XGBoost typically gives high accuracy on tabular data, handles missing values, provides built-in feature importance, and performs very well on churn problems.

## Training script (`src/train_xgb.py`)

```python
import argparse

import mlflow
import mlflow.sklearn
import xgboost as xgb

from common import classification_metrics, load_xy

p = argparse.ArgumentParser()
p.add_argument("--train"); p.add_argument("--validation"); p.add_argument("--model_output")
p.add_argument("--num_round", type=int, default=200)
p.add_argument("--max_depth", type=int, default=6)
p.add_argument("--eta", type=float, default=0.2)
p.add_argument("--gamma", type=float, default=2)
p.add_argument("--min_child_weight", type=float, default=5)
p.add_argument("--subsample", type=float, default=0.8)
p.add_argument("--early_stopping_rounds", type=int, default=20)
a = p.parse_args()

X_tr, y_tr = load_xy(a.train)
X_va, y_va = load_xy(a.validation)

mlflow.start_run()
mlflow.log_params(vars(a))

model = xgb.XGBClassifier(
    objective="binary:logistic", n_estimators=a.num_round, max_depth=a.max_depth,
    learning_rate=a.eta, gamma=a.gamma, min_child_weight=a.min_child_weight,
    subsample=a.subsample, eval_metric=["logloss", "auc"],
    early_stopping_rounds=a.early_stopping_rounds,
    scale_pos_weight=(y_tr == 0).sum() / max((y_tr == 1).sum(), 1),
)
model.fit(X_tr, y_tr, eval_set=[(X_tr, y_tr), (X_va, y_va)], verbose=False)

# Per-iteration learning curves (used again in Phase 7 for training diagnostics)
hist = model.evals_result()
for i, (tr, va) in enumerate(zip(hist["validation_0"]["logloss"], hist["validation_1"]["logloss"])):
    mlflow.log_metrics({"train_logloss": tr, "validation_logloss": va}, step=i)

metrics = classification_metrics(y_va, model.predict_proba(X_va)[:, 1])
mlflow.log_metrics({f"validation_{k}": v for k, v in metrics.items()})
mlflow.log_metric("best_iteration", model.best_iteration)

mlflow.sklearn.log_model(model, artifact_path="model")      # for the registry (Phase 7)
mlflow.sklearn.save_model(model, a.model_output)             # copy in the data lake
mlflow.end_run()
print(metrics)
```

| Hyperparameter | Purpose |
|---|---|
| objective | Binary classification (probability output) |
| num_round (`n_estimators`) | Maximum number of boosting iterations |
| max_depth | Maximum tree depth |
| eta (`learning_rate`) | Learning rate |
| gamma | Minimum loss reduction needed to split |
| min_child_weight | Controls overfitting |
| subsample | Fraction of rows sampled per tree |
| early_stopping_rounds | Stop when validation logloss stops improving |
| scale_pos_weight | Compensates for class imbalance |

## Submit the job

```python
from azure.ai.ml import command, Input, Output
from lab_config import COMPUTE, EXPERIMENT

xgb_job = command(
    code="./src",
    command=(
        "python train_xgb.py --train ${{inputs.train}} --validation ${{inputs.validation}} "
        "--num_round ${{inputs.num_round}} --max_depth ${{inputs.max_depth}} --eta ${{inputs.eta}} "
        "--gamma ${{inputs.gamma}} --min_child_weight ${{inputs.min_child_weight}} "
        "--subsample ${{inputs.subsample}} --model_output ${{outputs.model}}"
    ),
    inputs={
        "train": Input(type="uri_file", path="azureml:churn-train:1"),
        "validation": Input(type="uri_file", path="azureml:churn-validation:1"),
        "num_round": 200, "max_depth": 6, "eta": 0.2,
        "gamma": 2.0, "min_child_weight": 5, "subsample": 0.8,
    },
    outputs={"model": Output(type="uri_folder",
                             path="azureml://datastores/churnlake/paths/models/xgboost/${{name}}/")},
    environment="churn-train-env@latest",
    compute=COMPUTE,
    experiment_name=EXPERIMENT,
    display_name="xgboost-baseline",
    tags={"algorithm": "xgboost", "phase": "4"},
)

xgb_run = ml_client.jobs.create_or_update(xgb_job)
print(xgb_run.studio_url)
ml_client.jobs.stream(xgb_run.name)
```

Expected Result

* Azure ML queues the job, scales `cpu-cluster` from 0 to 1 node, and runs the script.
* Logs stream to the notebook.
* Metrics appear on the job's **Metrics** tab.
* The model folder lands in `models/xgboost/<job-name>/`.

---

# Task 6 – Monitor the Training Job

Open **Studio → Jobs → customer-churn-experiment → xgboost-baseline**, then review these tabs:

| Tab | What you see |
|---|---|
| Overview | Status, duration, compute, environment, input data assets (lineage) |
| Metrics | `validation_auc`, `validation_recall`, the `train_logloss` / `validation_logloss` curves |
| Outputs + logs | `user_logs/std_log.txt`, the MLflow `model/` folder |
| Monitoring | CPU, memory, disk, and network usage per node |

Discussion

* What information is available while training is running?
* Why is monitoring important in enterprise environments?

---

# Task 7 – Train the Logistic Regression Model (Linear Learner Equivalent)

## Why?

It's a fast, interpretable baseline that scales well to large, sparse feature sets. This is the same role as SageMaker Linear Learner.

`src/train_lr.py`

```python
import argparse

import mlflow
import mlflow.sklearn
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from common import classification_metrics, load_xy

p = argparse.ArgumentParser()
p.add_argument("--train"); p.add_argument("--validation"); p.add_argument("--model_output")
p.add_argument("--C", type=float, default=1.0)
p.add_argument("--max_iter", type=int, default=500)
a = p.parse_args()

X_tr, y_tr = load_xy(a.train)
X_va, y_va = load_xy(a.validation)

mlflow.start_run()
mlflow.log_params(vars(a))
model = Pipeline([
    ("scaler", StandardScaler()),                       # fitted on train only
    ("clf", LogisticRegression(C=a.C, max_iter=a.max_iter, class_weight="balanced")),
]).fit(X_tr, y_tr)

metrics = classification_metrics(y_va, model.predict_proba(X_va)[:, 1])
mlflow.log_metrics({f"validation_{k}": v for k, v in metrics.items()})
mlflow.sklearn.log_model(model, artifact_path="model")
mlflow.sklearn.save_model(model, a.model_output)
mlflow.end_run()
```

Submit the job the same way as XGBoost. Change only these settings:

* `command="python train_lr.py --train ${{inputs.train}} --validation ${{inputs.validation}} --model_output ${{outputs.model}}"`
* Output path `models/logistic-regression/${{name}}/`
* `display_name="logistic-regression-baseline"`

Run it on `Standard_DS2_v2` by creating a second, smaller cluster, or reuse `cpu-cluster`.

---

# Task 8 – Train a Random Forest Model

`src/train_rf.py`

```python
import argparse

import mlflow
import mlflow.sklearn
from sklearn.ensemble import RandomForestClassifier

from common import classification_metrics, load_xy

p = argparse.ArgumentParser()
p.add_argument("--train"); p.add_argument("--validation"); p.add_argument("--model_output")
p.add_argument("--n_estimators", type=int, default=300)
p.add_argument("--max_depth", type=int, default=10)
a = p.parse_args()

X_tr, y_tr = load_xy(a.train)
X_va, y_va = load_xy(a.validation)

mlflow.start_run()
mlflow.log_params(vars(a))
model = RandomForestClassifier(n_estimators=a.n_estimators, max_depth=a.max_depth,
                               class_weight="balanced", n_jobs=-1, random_state=42).fit(X_tr, y_tr)
metrics = classification_metrics(y_va, model.predict_proba(X_va)[:, 1])
mlflow.log_metrics({f"validation_{k}": v for k, v in metrics.items()})
mlflow.sklearn.log_model(model, artifact_path="model")
mlflow.sklearn.save_model(model, a.model_output)
mlflow.end_run()
```

Submit with output path `models/random-forest/${{name}}/` and `display_name="random-forest-baseline"`.

> Tip: put the three submissions in a loop over
> `{"xgboost": "train_xgb.py", "logistic-regression": "train_lr.py", "random-forest": "train_rf.py"}`.
> The jobs run in parallel on the cluster, up to `max_instances` nodes.

---

# Task 9 – (Optional) Train LightGBM with a Custom Docker Environment

This is the Azure equivalent of **Bring Your Own Container**.

`docker/Dockerfile`

```dockerfile
FROM mcr.microsoft.com/azureml/openmpi4.1.0-ubuntu22.04:latest
RUN pip install --no-cache-dir lightgbm==4.5.* pandas==2.2.* scikit-learn==1.5.* \
    mlflow==2.16.* azureml-mlflow
```

```python
from azure.ai.ml.entities import BuildContext, Environment

ml_client.environments.create_or_update(Environment(
    name="churn-lightgbm-env", build=BuildContext(path="docker"),
))
```

Azure ML builds the image in the workspace's ACR. Reference it with `environment="churn-lightgbm-env@latest"`.

Discussion

* When is a custom image needed? For example: OS packages, proprietary libraries, GPU drivers, or hardened corporate base images.
* What are the operational trade-offs? You take on image patching, CVE scanning, and longer builds.

---

# Task 10 – Compare the Training Jobs

In **Studio → Jobs → customer-churn-experiment**, select the three runs and click **Compare**. Or compare them with MLflow:

```python
import mlflow

mlflow.set_tracking_uri(ml_client.workspaces.get(ml_client.workspace_name).mlflow_tracking_uri)
runs = mlflow.search_runs(experiment_names=["customer-churn-experiment"])
runs[["tags.mlflow.runName", "metrics.validation_auc", "metrics.validation_recall",
      "metrics.validation_f1", "start_time", "end_time"]].sort_values("metrics.validation_auc",
                                                                     ascending=False)
```

Compare training duration, VM size, CPU usage (Monitoring tab), artifact size, and metrics.

Discussion

* Which model trained fastest?
* Which consumed the most compute?

---

# Task 11 – Review Model Artifacts

Browse **Data → Datastores → churnlake → models/**.

```text
models/
  xgboost/<job>/              MLmodel  model.pkl  conda.yaml  python_env.yaml  requirements.txt
  logistic-regression/<job>/
  random-forest/<job>/
```

Discuss what an MLflow model folder contains:

* The `MLmodel` file holds the flavor, signature, and loader.
* The pickled estimator.
* The pinned dependencies.

Why is this more portable than SageMaker's `model.tar.gz`?

---

# Task 12 – Review Logs in Azure Monitor

Job logs are under **Outputs + logs → user_logs/std_log.txt**. For centralized querying, add a **diagnostic setting** on the workspace that sends `AmlComputeJobEvent` and `AmlComputeClusterEvent` to a Log Analytics workspace, then run:

```kusto
AmlComputeJobEvent
| where TimeGenerated > ago(1d)
| project TimeGenerated, JobName, EventType, ClusterName
| order by TimeGenerated desc
```

Discussion: how do centralized logs help with troubleshooting and cost attribution?

---

# Task 13 – Validate Training Success

* All three jobs show **Completed**.
* Model folders exist under `models/` in the lake and under `model/` in each run.
* `validation_auc` and the other metrics are logged for every run.
* No errors appear in `std_log.txt`.

---

# Deliverables for Phase 4

1. Training notebook containing the job submissions.
2. Training scripts (`common.py`, `train_xgb.py`, `train_lr.py`, `train_rf.py`) and `conda.yml`.
3. Model artifacts in the lake (`models/<algo>/<job>/`).
4. Screenshots of the Azure ML jobs and the run comparison.
5. Log excerpts showing successful execution.
6. A comparison table of algorithm, duration, VM size, validation AUC and recall, and artifact location.

---

# Discussion Questions

1. Why use managed command jobs instead of training in the notebook?
2. What are the strengths and weaknesses of XGBoost, Logistic Regression, and Random Forest for churn?
3. How do VM size and cluster node count affect training time and cost? Why scale clusters to zero?
4. When would you choose a custom Docker environment over a conda-based environment?
5. Why separate model artifacts from notebooks and source code?
6. What do you gain or lose without SageMaker-style built-in algorithms?

---

# Transition to Phase 5

Participants now have several baseline models. In **Phase 5 – Hyperparameter Tuning and Experiment Tracking**, they will:

* Optimize XGBoost with an **Azure ML sweep job** using Bayesian sampling.
* Track every trial in **MLflow / Azure ML Experiments**.
* Select the best-performing model on objective metrics before evaluation and registration.
