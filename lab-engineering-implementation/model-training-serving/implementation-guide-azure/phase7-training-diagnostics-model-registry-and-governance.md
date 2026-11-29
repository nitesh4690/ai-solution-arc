# Phase 7 – Training Diagnostics, Model Registry, and Model Governance

## Lab Guide: Preparing the Model for Production with MLflow Diagnostics, the Azure ML Model Registry, and Azure ML Registries

**Lab Duration:** **2–2.5 Hours**

---

# Phase Objective

By the end of Phase 6, participants have built, tuned, evaluated, and explained a model. Before it reaches production, the enterprise must be sure that:

* The model trained correctly, with no hidden training issues.
* The model is versioned and governed.
* Every prediction can be traced back to a model, data, and code version.
* Only an approved version is promoted to production.

This phase uses:

* **Training diagnostics**: MLflow learning curves, job resource monitoring, and automated rule checks. Azure ML has **no direct equivalent of SageMaker Debugger**, so this phase builds the same safeguards into the training job.
* **The Azure ML model registry**: versioned MLflow models with tags, properties, and lineage.
* **Azure ML registries**: promote approved models across dev, test, and prod workspaces.
* **Governance practices**: an approval workflow, audit trail, and rollback.

The focus is **production readiness**, not accuracy.

---

# Learning Objectives

After completing this phase, participants will be able to:

* Recognize common ML training problems.
* Diagnose overfitting and convergence from per-iteration learning curves.
* Write automated "rules" that flag or fail bad training runs.
* Read resource utilization for right-sizing.
* Register models with metadata, tags, and lineage.
* Run an approval workflow and manage model versions.
* Promote models across environments with an Azure ML registry.

---

# Enterprise Architecture

```text
                 Training job (train_xgb.py + rules)
                              │
                              ▼
      MLflow per-iteration metrics + job Monitoring tab + rule results
                              │
          ┌───────────────────┴───────────────────┐
          ▼                                       ▼
   Training analysis                     Diagnostics report (artifacts/)
          │                                       │
          └───────────────────┬───────────────────┘
                              ▼
       Azure ML workspace model registry: customer-churn-model vN
          tags: approval_status = PendingApproval → Approved | Rejected
                              │
                              ▼  (approved only)
       Azure ML registry "reg-churn-shared"  ──►  staging / prod workspaces
                              │
                              ▼
                     Production deployment
```

| SageMaker feature | Azure approach in this lab |
|---|---|
| Debugger built-in rules (`loss_not_decreasing`, `overtraining`) | Rule functions inside the training script, logged as MLflow tags/metrics, optional job failure |
| Debugger tensor capture | MLflow per-step metrics (`train_logloss`, `validation_logloss`); TensorBoard for deep learning |
| Debugger profiler | Job **Monitoring** tab (CPU, GPU, memory, disk, network per node) and Azure Monitor |
| Model Package Group | Registered model **name** (`customer-churn-model`), with versions under it |
| `ModelApprovalStatus` | `approval_status` tag, enforced by the CI/CD gate (Phase 10) |
| Cross-account model sharing | **Azure ML registry** shared across workspaces and regions |
| Lineage tracking | Built-in: data asset → job → model → endpoint (shown in Studio) |

---

# Enterprise Model Lifecycle

```text
Raw Data → Training → Evaluation → Diagnostics → Model Registry → Approval → Deployment
```

---

# Why Model Governance Matters

A bank deploys a fraud model. Three months later customers complain, accuracy drops, and the regulator asks: *"Which model made this prediction, trained on what data?"*

Without version control, that question can't be answered. With the registry and lineage, everything is on record:

* Model version.
* Training dataset version.
* Hyperparameters.
* Metrics.
* Code snapshot.
* Approver.
* Deployment history.

---

# Input

From Phase 6: the best trial (`best_trial_name`), the candidate model `customer-churn-model` (version 1), the evaluation report, SHAP and RAI outputs, and the fairness report.

# Expected Output

A diagnostics report, a training analysis, a registered and approved model version with full metadata, and the model promoted to a shared registry.

---

# Task 1 – Understand Training Problems

| Problem | Impact | Signal |
|---|---|---|
| Overfitting | Poor generalization | Validation loss rises while training loss falls |
| Underfitting | Low accuracy | Both losses plateau high |
| Exploding gradients | Unstable training | Loss becomes NaN or spikes (deep learning) |
| Vanishing gradients | Slow convergence | Loss barely moves (deep learning) |
| Dead neurons | Ineffective learning | Zero activations (deep learning) |
| Data leakage | Unrealistically high accuracy | AUC ≈ 1.0, or one dominant feature |

Discussion: which problems are likely in tree models? (Overfitting, leakage.) Which are mostly deep-learning problems? (Gradients, dead neurons.)

---

# Task 2 – Add Diagnostic Rules to the Training Job

These rules are the equivalent of Debugger's built-in rules. Add them to the end of `src/train_xgb.py`, after training and before saving:

```python
import math

def rule_loss_not_decreasing(losses, window=10, min_delta=1e-4):
    """True (violation) if training loss did not improve by min_delta over the last `window` steps."""
    if len(losses) <= window:
        return False
    return (losses[-window - 1] - min(losses[-window:])) < min_delta

def rule_overtraining(train_losses, val_losses, patience=10):
    """True (violation) if validation loss rose for `patience` steps while training loss kept falling."""
    if len(val_losses) <= patience:
        return False
    best = val_losses.index(min(val_losses))
    return (len(val_losses) - 1 - best) >= patience and train_losses[-1] < train_losses[best]

def rule_suspected_leakage(auc, importances, auc_max=0.995, share_max=0.6):
    return auc > auc_max or (max(importances) / max(sum(importances), 1e-9)) > share_max

tr = hist["validation_0"]["logloss"]; va = hist["validation_1"]["logloss"]
violations = {
    "LossNotDecreasing": rule_loss_not_decreasing(tr),
    "Overtraining": rule_overtraining(tr, va),
    "SuspectedLeakage": rule_suspected_leakage(metrics["auc"], list(model.feature_importances_)),
    "NaNLoss": any(math.isnan(x) for x in tr + va),
}
for rule, hit in violations.items():
    mlflow.set_tag(f"rule.{rule}", "IssuesFound" if hit else "NoIssuesFound")
mlflow.log_dict(violations, "diagnostics/rule_results.json")

if violations["NaNLoss"] or violations["SuspectedLeakage"]:
    raise SystemExit("Blocking training rule violated – see diagnostics/rule_results.json")
```

Blocking rules (NaN loss, suspected leakage) **fail the job**, so a pipeline can never register a broken model. Advisory rules (overtraining, loss not decreasing) are recorded as tags for reviewers.

Discussion: why automate these checks instead of reading logs by hand?

---

# Task 3 – Re-run the Optimized Training with Diagnostics

Re-submit the Phase 4 command job with the **best hyperparameters** from Phase 5, using the updated script:

```python
best_params = {"max_depth": 5, "eta": 0.08, "gamma": 2.1, "min_child_weight": 3,
               "subsample": 0.78, "num_round": 300}      # replace with your sweep results
final_job = xgb_job(**best_params)
final_job.display_name = "xgboost-final-with-diagnostics"
final_run = ml_client.jobs.create_or_update(final_job)
ml_client.jobs.stream(final_run.name)
```

The job captures per-iteration training and validation loss, final metrics, rule results, and resource utilization.

---

# Task 4 – Inspect Diagnostic Output

Open **Studio → Jobs → xgboost-final-with-diagnostics**, then review:

* **Overview → Tags**: `rule.Overtraining`, `rule.LossNotDecreasing`, `rule.SuspectedLeakage`, `rule.NaNLoss`.
* **Outputs + logs → diagnostics/rule_results.json**.
* **Metrics**: the per-step charts.

Discussion: what does it mean if validation loss rises while training loss keeps falling?

Expected answer: **overfitting**. Early stopping (enabled in `train_xgb.py`) cuts training at `best_iteration`.

---

# Task 5 – Analyze the Training Curves

In **Metrics**, plot `train_logloss` and `validation_logloss` on the same chart, or do it in the notebook:

```python
from mlflow.tracking import MlflowClient
import matplotlib.pyplot as plt

c = MlflowClient()
for key in ["train_logloss", "validation_logloss"]:
    h = c.get_metric_history(final_run.name, key)
    plt.plot([m.step for m in h], [m.value for m in h], label=key)
plt.axvline(c.get_run(final_run.name).data.metrics["best_iteration"], ls="--", c="grey")
plt.legend(); plt.xlabel("boosting round"); plt.savefig("learning_curves.png")
```

```text
Loss
│\
│ \___________  training
│  \
│   \____/‾‾‾‾  validation   ← best_iteration (early stop) at the bottom of the curve
└────────────────────────── rounds
```

Which round should training stop at? Introduce **early stopping** and discuss why `best_iteration` is less than `num_round`.

---

# Task 6 – Review Resource Utilization

Open the job's **Monitoring** tab to see CPU %, memory, disk I/O, network, and GPU when applicable.

Discussion

* CPU sits at about 25% on a 4-vCPU node. Would `Standard_DS2_v2` be cheaper with no slowdown?
* Would a larger VM shorten training enough to justify the cost?

Record the right-sizing decision in the diagnostics report.

---

# Task 7 – Understand the Model Registry Structure

In Azure ML, the registered **model name** plays the role of SageMaker's Model Package Group. Every `create_or_update` with the same name adds a new version.

```text
customer-churn-model
├── version 1   (Phase 6 candidate)
├── version 2   (final model with diagnostics)  ← this phase
└── version 3…  (future retrains from the pipeline)
```

---

# Task 8 – Register the Model with Full Metadata

```python
from azure.ai.ml.entities import Model
from azure.ai.ml.constants import AssetTypes
from mlflow.tracking import MlflowClient

run = MlflowClient().get_run(final_run.name)
m = run.data.metrics

registered = ml_client.models.create_or_update(Model(
    name="customer-churn-model",
    path=f"azureml://jobs/{final_run.name}/outputs/artifacts/paths/model/",
    type=AssetTypes.MLFLOW_MODEL,
    description="XGBoost churn classifier – tuned, diagnosed, evaluated",
    tags={
        "approval_status": "PendingApproval",
        "algorithm": "xgboost",
        "dataset": "churn-train:1",
        "decision_threshold": "0.5",          # from Phase 6 PR-curve analysis
        "owner": "ml-team",
    },
    properties={
        "validation_auc": f"{m['validation_auc']:.4f}",
        "validation_recall": f"{m['validation_recall']:.4f}",
        "training_job": final_run.name,
        "evaluation_report": f"artifacts/{final_run.name}/evaluation_report.md",
    },
))
print(registered.name, registered.version)
```

> **Tags vs properties:** tags are mutable (approval status, owner). Properties are immutable
> once set, which makes them right for metrics and audit facts.

Expected Result

**Studio → Models** shows `customer-churn-model` version 2, with tags, properties, and a link to the producing job.

---

# Task 9 – Document Model Metadata (Model Card)

| Property | Example |
|---|---|
| Algorithm | XGBoost 2.1 |
| Dataset version | churn-train:1 (stratified, seed 42) |
| Validation / test AUC | from properties / Phase 6 |
| Recall | from properties / Phase 6 |
| Threshold | 0.5 (or the tuned value) |
| Fairness gaps | from the Fairlearn report |
| Known limitations | 200-row sample; not validated on new regions |
| Training date | from the job |
| Owner | ML Team |

Save it as `model_card.md` in `artifacts/<job>/`. Why document metadata? It supports audit, onboarding, incident response, and regulators.

---

# Task 10 – Review Model Versions

```python
for v in ml_client.models.list(name="customer-churn-model"):
    print(v.version, v.tags.get("approval_status"), v.properties.get("validation_auc"))
```

Why keep multiple versions? For rollback, A/B comparison, and audit.

---

# Task 11 – Change Approval Status

The approval lifecycle is: `PendingApproval → Approved` or `PendingApproval → Rejected`.

```python
mv = ml_client.models.get("customer-churn-model", version=registered.version)
mv.tags["approval_status"] = "Approved"
mv.tags["approved_by"] = "lead.data.scientist@contoso.com"
ml_client.models.create_or_update(mv)       # updates tags/description of the existing version
```

Or use the CLI:

```bash
az ml model update -n customer-churn-model -v 2 -g $RG -w $WS \
  --set tags.approval_status=Approved tags.approved_by=lead.ds@contoso.com
```

> A tag alone doesn't stop someone from deploying an unapproved model. Enforce it by:
> 1. Having the CD pipeline deploy only versions where `approval_status == Approved` (Phase 10).
> 2. Restricting who can create deployments on the prod workspace with RBAC.
> 3. Requiring a GitHub environment reviewer before promotion.

Who approves? The lead data scientist, the ML platform team, or the AI governance board, depending on model risk tier.

Reject a version by setting `approval_status=Rejected`, then archive it so it can't be selected:

```python
ml_client.models.archive(name="customer-churn-model", version="1")
```

---

# Task 12 – Compare Model Versions

| Version | AUC | Recall | Status |
|---|---|---|---|
| V1 | | | Candidate → Archived |
| V2 | | | Approved |
| V3 | | | PendingApproval |

Would you deploy V2 or V3 if V3 has higher recall but lower precision and a larger fairness gap?

---

# Task 13 – Model Lineage

Open **Studio → Models → customer-churn-model:2 → Jobs**, and from there the producing job's inputs.

```text
Data asset churn-train:1 → Training job (code snapshot + environment) → MLflow run → Model v2 → Endpoint deployment
```

Lineage supports auditability, compliance, and root-cause analysis. For example: "Which models were trained on the data that had the billing bug?"

---

# Task 14 – Promote Through an Azure ML Registry

An **Azure ML registry** is a cross-workspace catalog. Approved models are copied there once, then deployed from the staging and production workspaces, even in other subscriptions or regions.

`registry.yml`

```yaml
name: reg-churn-shared
location: eastus
replication_locations:
  - location: eastus
```

```bash
az ml registry create -g $RG --file registry.yml
```

```python
# Copy the approved version from the workspace into the shared registry
ml_client.models.share(
    name="customer-churn-model", version=registered.version,
    registry_name="reg-churn-shared",
    share_with_name="customer-churn-model", share_with_version=registered.version,
)
```

The prod workspace then references `azureml://registries/reg-churn-shared/models/customer-churn-model/versions/2`.

---

# Task 15 – Review Model Governance

Enterprise governance covers these areas:

| Control | Implemented by |
|---|---|
| Versioning | Model registry versions, data asset versions |
| Metadata | Tags, properties, model card |
| Approval workflow | `approval_status` tag + CD gate + GitHub environment reviewers |
| Audit trail | Activity log, job history, lineage |
| Rollback | Previous approved version stays deployable (endpoint traffic switch, Phase 8) |
| Separation of duties | RBAC: data scientists register, the platform team deploys to prod |

What happens if version 3 fails in production? **Roll back to version 2** by shifting endpoint traffic back to the deployment that serves version 2.

---

# Best Practices

* Register every candidate model, not just production models.
* Never overwrite artifacts. Output paths include `${{name}}`, and versions are immutable.
* Record the dataset, code, and environment versions for each model.
* Make blocking diagnostic rules fail the job. Surface advisory rules to reviewers.
* Require manual approval for production, enforced by the pipeline and RBAC, not by a tag alone.
* Promote through an Azure ML registry rather than retraining in each environment.

---

# Deliverables

1. Diagnostics report: learning curves, rule results, and the right-sizing decision.
2. Screenshot of the rule tags on the job.
3. `customer-churn-model` with at least two versions.
4. Registered version with tags, properties, and a model card.
5. Screenshots of the approval status change.
6. Lineage screenshot (data → job → model).
7. Model shared to the Azure ML registry.
8. Governance summary.

---

# Validation Checklist

| Validation | Expected Result |
|---|---|
| Diagnostic rules enabled in training | ✓ |
| Learning curves analyzed | ✓ |
| Overfitting checked (early stopping) | ✓ |
| Model registered with metadata | ✓ |
| Approval status assigned | ✓ |
| Model card produced | ✓ |
| Lineage visible in Studio | ✓ |
| Model promoted to the registry | ✓ |

---

# Discussion Questions

1. Which training problems can automated rule checks detect, and which still need a human?
2. How does this approach compare with SageMaker Debugger? What is gained or lost?
3. Why is model versioning essential in regulated industries?
4. What information should always accompany a registered model?
5. Why must approval be enforced by the pipeline, not just recorded as a tag?
6. How does lineage simplify incident investigations?
7. What are the risks of deploying an unregistered model?

---

# Transition to Phase 8

The model is now **approved, versioned, and governed**. In **Phase 8 – Model Deployment and Inference**, participants will:

* Deploy it to a **managed online endpoint** with blue/green deployments.
* Configure autoscaling and Application Insights.
* Invoke the endpoint through its REST scoring URI.
* Publish a secured API with **Azure API Management** and **Azure Functions**.
* Score millions of customers with a **batch endpoint**.
