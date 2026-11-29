# Phase 5 – Hyperparameter Tuning and Experiment Tracking

## Lab Guide: Optimizing Models with Azure ML Sweep Jobs and MLflow Experiment Tracking

**Lab Duration:** **2–2.5 Hours**

---

# Phase Objective

The baseline models from Phase 4 work, but they may not deliver the best predictive performance. In this phase, participants learn how enterprise ML teams improve them:

* Run automated hyperparameter tuning with **Azure ML sweep jobs**.
* Track every trial with **MLflow** (Azure ML Experiments).
* Compare model versions and select the best one on objective metrics.
* Prepare the winning model for final evaluation.

A sweep job is Azure ML's equivalent of a SageMaker Hyperparameter Tuning Job. It launches many child trials of the same command job, each with a different hyperparameter combination.

---

# Learning Objectives

After completing this phase, participants will be able to:

* Distinguish model parameters from hyperparameters.
* Define a search space with `Choice`, `Uniform`, and related distributions.
* Choose a sampling algorithm: Bayesian, random, or grid.
* Configure early termination and limits to control cost.
* Track and compare trials with MLflow.
* Retrieve the best trial and its model.

---

# Enterprise Architecture

```text
             data assets churn-train / churn-validation
                               │
                               ▼
               Command job  (train_xgb.py, Phase 4)
                               │   .sweep()
                               ▼
                    Azure ML Sweep Job
                               │
       ┌───────────────────────┼───────────────────────┐
       ▼                       ▼                       ▼
   Trial 1                 Trial 2   ...           Trial N      (child jobs on cpu-cluster)
       │                       │                       │
       └───────────────────────┼───────────────────────┘
                               ▼
                MLflow / Experiments (metrics per trial)
                               │
                               ▼
              Best trial → model/ → Model Registry (Phase 7)
```

---

# What Are Hyperparameters?

Hyperparameters control **how** an algorithm learns. Unlike model weights, they are **not learned during training**.

| Hyperparameter | Purpose |
|---|---|
| Learning rate (`eta`) | Learning speed |
| Maximum tree depth | Tree complexity |
| Number of trees (`num_round`) | Model size |
| Gamma | Minimum split gain |
| Minimum child weight | Prevents overfitting |
| Subsample | Fraction of rows per tree |

Tuning improves accuracy and generalization, reduces overfitting, and replaces manual trial and error.

---

# Input

* `train_xgb.py` and `churn-train-env` from Phase 4.
* Data assets `churn-train:1` and `churn-validation:1`.

# Output

The optimized model, the trial history, the training metrics, and the best hyperparameters.

---

# Task 1 – Review the Baseline Model

Pull the Phase 4 baseline metrics from MLflow:

```python
import mlflow
from lab_config import ml_client

mlflow.set_tracking_uri(ml_client.workspaces.get(ml_client.workspace_name).mlflow_tracking_uri)
base = mlflow.search_runs(experiment_names=["customer-churn-experiment"],
                          filter_string="tags.mlflow.runName = 'xgboost-baseline'")
base[["metrics.validation_accuracy", "metrics.validation_precision",
      "metrics.validation_recall", "metrics.validation_auc"]]
```

Discussion

* Can recall be improved?
* Can false negatives be reduced?
* Which metric matters most for churn?

---

# Task 2 – Understand the Optimization Goal

Missing a customer who is about to churn is expensive. Optimize for **ROC AUC**, and watch **recall** and **F1**, rather than accuracy alone.

The primary metric must match a metric the script logs **exactly by name**. `train_xgb.py` logs `validation_auc`.

---

# Task 3 – Experiment Tracking with MLflow

Every Azure ML job is already an MLflow run inside the experiment named by `experiment_name`. You can also track interactive notebook runs in the same experiment:

```python
mlflow.set_experiment("customer-churn-experiment")
with mlflow.start_run(run_name="notebook-sanity-check"):
    mlflow.log_param("note", "interactive run logged to the workspace")
    mlflow.log_metric("dummy_auc", 0.5)
```

Experiment tracking gives you:

* Reproducibility: code snapshot, environment, inputs.
* Governance and auditability.
* Lineage from data asset to job to model.
* Collaboration through a shared workspace.

---

# Task 4 – Define the Search Space

Start from the Phase 4 command job (`xgb_job`) and replace the fixed inputs with distributions:

```python
from azure.ai.ml.sweep import Choice, Uniform

job_for_sweep = xgb_job(
    max_depth=Choice(values=list(range(3, 11))),
    eta=Uniform(min_value=0.01, max_value=0.30),
    gamma=Uniform(min_value=0.0, max_value=10.0),
    min_child_weight=Choice(values=list(range(1, 11))),
    subsample=Uniform(min_value=0.5, max_value=1.0),
    num_round=Choice(values=[100, 200, 300, 400, 500]),
)
```

| Parameter | Effect |
|---|---|
| max_depth | Larger values give more complex trees |
| eta | Smaller values learn more slowly but are often more accurate |
| gamma | Larger values give more conservative trees |
| min_child_weight | Prevents overfitting |
| subsample | Improves generalization |
| num_round | Number of boosting rounds (early stopping may end sooner) |

> Integer hyperparameters use `Choice` because Bayesian sampling supports only `choice`,
> `uniform`, and `quniform` distributions.

---

# Task 5 – Define the Objective Metric

```python
primary_metric, goal = "validation_auc", "Maximize"
```

Alternatives logged by the script: `validation_recall`, `validation_f1`, and `validation_logloss` (minimize).

Why AUC? Churn data is imbalanced, and AUC measures how well the model ranks churners above non-churners across all thresholds.

---

# Task 6 – Configure the Sweep Job

```python
sweep_job = job_for_sweep.sweep(
    compute="cpu-cluster",
    sampling_algorithm="bayesian",
    primary_metric=primary_metric,
    goal=goal,
)
sweep_job.set_limits(max_total_trials=20, max_concurrent_trials=4, timeout=7200)
sweep_job.experiment_name = "customer-churn-experiment"
sweep_job.display_name = "xgboost-sweep"
# Each trial inherits the output path models/xgboost/${{name}}/, which resolves to the trial's own job name.
```

| Setting | Meaning | SageMaker equivalent |
|---|---|---|
| max_total_trials | Total trials | max_jobs |
| max_concurrent_trials | Trials running at once (bounded by cluster `max_instances`) | max_parallel_jobs |
| timeout | Hard stop for the whole sweep, in seconds | — |
| sampling_algorithm | `bayesian`, `random`, or `grid` | strategy |

### Early termination (random and grid sampling only)

```python
from azure.ai.ml.sweep import BanditPolicy

# For a random-sampling variant of the sweep:
# sweep_job.early_termination = BanditPolicy(slack_factor=0.1, evaluation_interval=1, delay_evaluation=5)
```

Bayesian sampling doesn't support early-termination policies, because each new trial depends on the completed ones. Use random sampling plus a Bandit policy when you need aggressive cost control on large searches.

---

# Task 7 – Launch the Sweep Job

```python
returned_sweep = ml_client.jobs.create_or_update(sweep_job)
print(returned_sweep.studio_url)
ml_client.jobs.stream(returned_sweep.name)
```

Expected Result

Azure ML launches **20 child trials**, four at a time. The cluster scales to four nodes and back to zero afterward.

---

# Task 8 – Monitor the Sweep Job

Open **Studio → Jobs → xgboost-sweep**, then review these tabs:

* **Overview**: completed, running, and failed trials, and the best trial so far.
* **Trials**: a table with one row per trial (hyperparameters and `validation_auc`), plus a parallel-coordinates chart.
* **Child jobs**: drill into any trial's logs and metrics.

Discussion: how does Azure ML choose the next combination?

| Sampling | How it works | When to use it |
|---|---|---|
| Grid | Tries every combination (`Choice` only) | Small discrete spaces |
| Random | Draws independent random samples, supports early termination | Large spaces, quick exploration |
| Bayesian | Models past results to pick promising regions | Best quality per trial under a fixed budget (the default choice here) |

---

# Task 9 – Review the Best Trial

```python
best = ml_client.jobs.get(returned_sweep.name)
best_trial_name = best.properties["best_child_run_id"]
best_trial = ml_client.jobs.get(best_trial_name)

print("best trial:", best_trial_name)
print({k: v for k, v in best_trial.inputs.items() if k not in ("train", "validation")})
```

Or use MLflow:

```python
best_run = mlflow.search_runs(
    experiment_names=["customer-churn-experiment"],
    filter_string=f"tags.mlflow.parentRunId = '{returned_sweep.name}'",
    order_by=["metrics.validation_auc DESC"], max_results=1,
).iloc[0]
best_run.filter(like="params.")
```

Example output

```text
max_depth = 5   eta = 0.08   gamma = 2.1   num_round = 300   subsample = 0.78
```

---

# Task 10 – Compare Experiments

In **Studio → Jobs → customer-churn-experiment**, select the baseline runs and the top sweep trials, then click **Compare**. Compare duration, hyperparameters, metrics, and artifacts.

Discussion: which experiment performed best? Was the improvement worth the compute?

---

# Task 11 – Compare the Baseline and Optimized Models

| Metric | Baseline | Optimized |
|---|---|---|
| Accuracy | | |
| Precision | | |
| Recall | | |
| F1 Score | | |
| ROC AUC | | |

Fill the table from MLflow. On the 200-row sample dataset the numbers will be noisy. Discuss why a larger validation set is needed to trust small gains.

---

# Task 12 – Save the Best Model

The best trial already wrote its model to two places:

* The MLflow run artifact: `azureml://jobs/<best_trial_name>/outputs/artifacts/paths/model/`
* The data lake: `models/xgboost/<best_trial_name>/`

Record `best_trial_name`. **Phase 7 registers the model from this job**, which keeps the lineage from trial to model to endpoint.

Why keep every version? For rollback, audit, comparison, and regulatory compliance.

---

# Task 13 – Document the Experiment Results

| Run | Algorithm | AUC | Recall | Training time | Rank |
|---|---|---|---|---|---|
| xgboost-baseline | XGBoost | | | | |
| sweep trial … | XGBoost | | | | |
| sweep trial … (best) | XGBoost | | | | 1 |

Export it as a table: `runs.to_csv("experiment_summary.csv")`, then upload it to `artifacts/`.

---

# Task 14 – Review Logs and Resource Usage

For each trial, check `user_logs/std_log.txt` for warnings and the **Monitoring** tab for CPU and memory use. In Log Analytics (if you enabled diagnostics in Phase 4), run:

```kusto
AmlComputeJobEvent
| where JobName startswith "xgboost-sweep"
| summarize trials = dcount(JobName) by EventType
```

Discussion: why monitor every trial? Failed trials waste budget and can bias the Bayesian search.

---

# Best Practices

* Start with broad ranges, then narrow them around the best region in a second sweep.
* Optimize the metric that matches the business objective (AUC or recall for churn).
* Use validation data for tuning only. Keep the test set untouched until Phase 6.
* Cap `max_concurrent_trials` and the cluster's `max_instances` to control cost, and always set a `timeout`.
* Use the same `random_state` seeds and pinned environments for reproducibility.
* Tag runs with the code version (the Git commit is captured automatically when jobs are submitted from a Git repo) and the dataset version.

---

# Deliverables

1. Hyperparameter tuning notebook.
2. Screenshot of the sweep job (Trials tab and parallel-coordinates chart).
3. Screenshot of the experiment comparison.
4. Comparison table of the baseline and tuned models.
5. Best hyperparameter configuration and `best_trial_name`.
6. Location of the best model artifact (MLflow path and lake path).
7. Log excerpts from the trials.

---

# Validation Checklist

| Validation | Expected Result |
|---|---|
| Experiment exists with baseline runs | ✓ |
| Search space configured | ✓ |
| Sweep job completed | ✓ |
| Multiple trials executed | ✓ |
| Best trial identified | ✓ |
| Best model saved (MLflow and lake) | ✓ |
| Trials recorded in MLflow | ✓ |
| Logs reviewed | ✓ |

---

# Discussion Questions

1. What is the difference between a model parameter and a hyperparameter?
2. Why is Bayesian sampling generally more efficient than grid search?
3. Why can't Bayesian sampling use early termination, and when would you switch to random sampling with a Bandit policy?
4. Why must the test set stay out of tuning?
5. Why might recall matter more than accuracy for churn?
6. How do MLflow experiments support collaboration and regulatory compliance?
7. What trade-offs exist between model performance, training time, and cloud cost?

---

# Transition to Phase 6

Participants now have a selected, documented best model. In **Phase 6 – Model Evaluation, Explainability, and Bias Detection**, they will:

* Evaluate it on the untouched test set.
* Produce confusion matrices, ROC and precision–recall curves.
* Use the **Azure ML Responsible AI dashboard**, **SHAP**, and **Fairlearn** for explainability and fairness.
* Decide whether the model meets the business success criteria.
