# Phase 6 – Model Evaluation, Explainability, and Bias Detection

## Lab Guide: Evaluating the Best Model with the Azure ML Responsible AI Dashboard, SHAP, and Fairlearn

**Lab Duration:** **2.5–3 Hours**

---

# Phase Objective

In Phase 5, participants selected the best model from an Azure ML sweep job. **High accuracy alone is not enough to deploy.** Enterprise AI systems must also answer these questions:

* Is the model accurate enough on unseen data?
* Can business users trust its predictions?
* Which features drive the predictions?
* Is the model biased against specific customer groups?
* Does it meet the business success criteria?

In this phase, participants evaluate the model on the untouched test set. They then produce explainability and fairness evidence with the **Azure ML Responsible AI (RAI) dashboard**, **SHAP**, and **Fairlearn**. Together these are the Azure equivalent of SageMaker Clarify.

---

# Learning Objectives

By the end of this phase, participants will be able to:

* Evaluate models with multiple performance metrics.
* Explain why accuracy is insufficient for imbalanced data.
* Interpret confusion matrices, ROC curves, and precision–recall curves.
* Generate global and local SHAP explanations.
* Build an RAI dashboard (explanations and error analysis) as an Azure ML pipeline.
* Measure group fairness with Fairlearn.
* Make a documented production-readiness decision.

---

# Enterprise Architecture

```text
                  Best model (MLflow, Phase 5)
                              │
                              ▼
                   Test dataset (15%, churn-test:1)
                              │
                              ▼
                       Model Evaluation
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                    ▼
   Performance          Explainability         Fairness / Bias
   metrics, curves      SHAP + RAI dashboard   Fairlearn MetricFrame
         │                    │                    │
         └────────────────────┼────────────────────┘
                              ▼
          Evaluation + RAI + fairness reports  (lake: artifacts/)
                              │
                              ▼
               Production readiness decision
```

| SageMaker Clarify capability | Azure equivalent |
|---|---|
| SHAP feature attributions (global and local) | RAI dashboard **Explanations** component, or the `shap` library |
| Pre- and post-training bias metrics | **Fairlearn** `MetricFrame`, demographic parity, equalized odds |
| Clarify processing job | RAI **pipeline job** built from `azureml` registry components |
| — | RAI **Error analysis**: cohorts where the model fails most |

---

# Why Evaluate the Model?

| Actual | Predicted | Result |
|---|---|---|
| No Churn | No Churn | ✅ |
| No Churn | No Churn | ✅ |
| No Churn | No Churn | ✅ |
| Churn | No Churn | ❌ |

Accuracy is **75%**, yet the model found **zero** churners. That makes it useless to the retention team.

---

# Input

* `best_trial_name` from Phase 5.
* Test set `churn-test:1`, plus `churn-train-mltable:1` and `churn-test-mltable:1` from Phase 3.

# Expected Output

An evaluation report, a confusion matrix, ROC and PR curves, feature importance, a SHAP analysis, an RAI dashboard, and a fairness report.

---

# Task 1 – Load the Test Dataset

```python
import pandas as pd
from lab_config import ml_client, lake, upload_to_lake

test = pd.read_csv(ml_client.data.get("churn-test", version="1").path)
X_test = test.drop(columns=["churn", "customer_id"]).astype(float)
y_test = test["churn"].astype(int)
```

---

# Task 2 – Load the Best Model from MLflow

```python
import mlflow

mlflow.set_tracking_uri(ml_client.workspaces.get(ml_client.workspace_name).mlflow_tracking_uri)
best_trial_name = "<best_trial_name from Phase 5>"
model = mlflow.sklearn.load_model(f"runs:/{best_trial_name}/model")
```

To evaluate a deployed model instead, call the online endpoint (Phase 8).

---

# Task 3 – Generate Predictions

```python
probabilities = model.predict_proba(X_test)[:, 1]
predictions = (probabilities >= 0.5).astype(int)
```

This gives you a binary prediction and a churn probability for each customer.

---

# Task 4 – Calculate Evaluation Metrics

```python
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, roc_auc_score

metrics = {
    "test_accuracy": accuracy_score(y_test, predictions),
    "test_precision": precision_score(y_test, predictions),
    "test_recall": recall_score(y_test, predictions),
    "test_f1": f1_score(y_test, predictions),
    "test_auc": roc_auc_score(y_test, probabilities),
}
print(metrics)

from mlflow.tracking import MlflowClient
client = MlflowClient()
for k, v in metrics.items():                       # attach test metrics to the winning trial
    client.log_metric(best_trial_name, k, v)
```

For churn, **recall** is critical, because a missed churner is lost revenue. **ROC AUC** measures how well the model separates churners from non-churners across thresholds.

---

# Task 5 – Generate a Confusion Matrix

```python
from sklearn.metrics import ConfusionMatrixDisplay
import matplotlib.pyplot as plt

disp = ConfusionMatrixDisplay.from_predictions(y_test, predictions, display_labels=["No churn", "Churn"])
plt.savefig("confusion_matrix.png", bbox_inches="tight")
```

Explain true positives, false positives, true negatives, and false negatives. **False negatives are the most expensive**: those customers churn without ever receiving a retention offer.

---

# Task 6 – Generate a Classification Report

```python
from sklearn.metrics import classification_report
print(classification_report(y_test, predictions, target_names=["No churn", "Churn"]))
```

---

# Task 7 – Generate the ROC Curve

```python
from sklearn.metrics import RocCurveDisplay
RocCurveDisplay.from_predictions(y_test, probabilities)
plt.savefig("roc_curve.png", bbox_inches="tight")
```

What does the ROC curve represent, and why is a larger AUC better?

---

# Task 8 – Generate the Precision–Recall Curve and Choose a Threshold

```python
from sklearn.metrics import PrecisionRecallDisplay, precision_recall_curve
import numpy as np

PrecisionRecallDisplay.from_predictions(y_test, probabilities)
plt.savefig("pr_curve.png", bbox_inches="tight")

prec, rec, thr = precision_recall_curve(y_test, probabilities)
ok = np.where((rec[:-1] >= 0.80) & (prec[:-1] >= 0.85))[0]
print("thresholds meeting recall>=0.80 and precision>=0.85:", thr[ok][:5])
```

PR curves are more informative than ROC curves for imbalanced data. Record the chosen operating threshold. The Phase 8 scoring script reads it from the model's tags.

---

# Task 9 – Feature Importance

```python
importance = (pd.Series(model.feature_importances_, index=X_test.columns)
              .sort_values(ascending=False))
importance.head(10).plot(kind="barh"); plt.gca().invert_yaxis()
plt.savefig("feature_importance.png", bbox_inches="tight")
```

Discussion: do the top features match business expectations, such as satisfaction, support calls, contract type, and outstanding balance? Which of them can the business act on?

---

# Task 10 – Explain Predictions with SHAP (Global and Local)

```python
import shap

explainer = shap.TreeExplainer(model)
shap_values = explainer.shap_values(X_test)

shap.summary_plot(shap_values, X_test, show=False)
plt.savefig("shap_summary.png", bbox_inches="tight"); plt.close()

i = int(np.argmax(probabilities))      # highest-risk customer
shap.plots.waterfall(explainer(X_test.iloc[[i]])[0], show=False)
plt.savefig("shap_local_top_risk.png", bbox_inches="tight")
```

Example local explanation

| Feature | Contribution |
|---|---|
| Low satisfaction score | +0.29 |
| High support calls | +0.21 |
| Month-to-month contract | +0.15 |
| Long tenure | −0.11 |

Positive values push toward churn, and negative values push away from it.

---

# Task 11 – Build the Responsible AI Dashboard (Pipeline Job)

The RAI dashboard is the Studio-native, shareable equivalent of a Clarify report. It needs the model **registered as an MLflow model** and train and test data as **MLTable**.

### 11.1 Register the candidate model

Phase 7 formalizes governance. For now, register a candidate:

```python
from azure.ai.ml.entities import Model
from azure.ai.ml.constants import AssetTypes

candidate = ml_client.models.create_or_update(Model(
    name="customer-churn-model",
    path=f"azureml://jobs/{best_trial_name}/outputs/artifacts/paths/model/",
    type=AssetTypes.MLFLOW_MODEL,
    tags={"approval_status": "Candidate", "source_job": best_trial_name},
))
print(candidate.name, candidate.version)
```

### 11.2 Assemble the RAI pipeline from registry components

```python
from azure.ai.ml import MLClient, dsl, Input
from lab_config import credential

registry = MLClient(credential, registry_name="azureml")
label = "latest"
rai_constructor = registry.components.get(name="rai_tabular_insight_constructor", label=label)
rai_explanation = registry.components.get(name="rai_tabular_explanation", label=label)
rai_erroranalysis = registry.components.get(name="rai_tabular_erroranalysis", label=label)
rai_gather = registry.components.get(name="rai_tabular_insight_gather", label=label)

model_id = f"{candidate.name}:{candidate.version}"

@dsl.pipeline(compute="cpu-cluster", description="RAI insights for churn model")
def rai_pipeline(train_data, test_data):
    c = rai_constructor(
        title="Customer churn – RAI", task_type="classification",
        model_info=model_id,
        model_input=Input(type=AssetTypes.MLFLOW_MODEL, path=f"azureml:{model_id}"),
        train_dataset=train_data, test_dataset=test_data,
        target_column_name="churn", classes="[0, 1]",
        categorical_column_names="[]",
        use_model_dependency=True,          # install xgboost from the model's conda env
    )
    exp = rai_explanation(rai_insights_dashboard=c.outputs.rai_insights_dashboard,
                          comment="SHAP-based explanations")
    ea = rai_erroranalysis(rai_insights_dashboard=c.outputs.rai_insights_dashboard)
    rai_gather(constructor=c.outputs.rai_insights_dashboard,
               insight_1=exp.outputs.explanation, insight_2=ea.outputs.error_analysis)

job = rai_pipeline(
    train_data=Input(type="mltable", path="azureml:churn-train-mltable:1"),
    test_data=Input(type="mltable", path="azureml:churn-test-mltable:1"),
)
job.experiment_name = "customer-churn-rai"
rai_run = ml_client.jobs.create_or_update(job)
ml_client.jobs.stream(rai_run.name)
```

> The MLTable definitions from Phase 3 drop `customer_id`, so the dashboard sees exactly the
> feature columns the model was trained on, plus the `churn` target.

When the job completes, open **Studio → Models → customer-churn-model → Responsible AI** to view:

* **Model overview**: performance by cohort.
* **Feature importances**: aggregate and individual SHAP values.
* **Error analysis**: a tree map of the cohorts with the highest error. For example, "Month-to-Month AND tenure < 6".

---

# Task 12 – Bias Detection with Fairlearn

Evaluate whether outcomes differ unfairly across sensitive groups. The one-hot columns are mapped back to readable groups first:

```python
# %pip install fairlearn
from fairlearn.metrics import (MetricFrame, selection_rate, demographic_parity_difference,
                               equalized_odds_difference)
from sklearn.metrics import recall_score, precision_score

raw_test = pd.read_csv(lake("processed-data/customer_churn_master.csv")).set_index("customer_id")
groups = raw_test.loc[test["customer_id"], ["gender", "region"]].reset_index(drop=True)
groups["age_group"] = pd.cut(raw_test.loc[test["customer_id"], "age"].values,
                             bins=[0, 30, 45, 60, 120], labels=["<30", "30-44", "45-59", "60+"])

for attr in ["gender", "region", "age_group"]:
    mf = MetricFrame(metrics={"recall": recall_score, "precision": precision_score,
                              "selection_rate": selection_rate},
                     y_true=y_test, y_pred=predictions, sensitive_features=groups[attr])
    print(f"\n== {attr}\n", mf.by_group.round(3))
    print("demographic parity diff:",
          round(demographic_parity_difference(y_test, predictions, sensitive_features=groups[attr]), 3))
    print("equalized odds diff:",
          round(equalized_odds_difference(y_test, predictions, sensitive_features=groups[attr]), 3))
```

| Clarify metric | Fairlearn / pandas equivalent |
|---|---|
| Class imbalance (CI) | `groups[attr].value_counts(normalize=True)` |
| Difference in positive proportions in predicted labels (DPPL) | `demographic_parity_difference` |
| Difference in recall / equal opportunity | `MetricFrame(...).difference()` on recall |
| Conditional demographic disparity | `MetricFrame` with `control_features=` |

Suggested tolerance: flag any group difference **greater than 0.10** for review. Should gender even be a model feature? Discuss removing it and retraining.

---

# Task 13 – Analyze Business KPIs

| KPI | Target | Actual | Status |
|---|---|---|---|
| ROC AUC | ≥ 0.90 | | |
| Precision | ≥ 85% | | |
| Recall | ≥ 80% | | |
| F1 Score | ≥ 85% | | |
| Max fairness gap | ≤ 0.10 | | |

Does the model meet business expectations? (With 200 sample rows the test set has about 30 customers, so treat the numbers as illustrative only.)

---

# Task 14 – Generate the Evaluation Report

Assemble `evaluation_report.md` containing:

* Dataset summary.
* Model configuration and hyperparameters.
* All metrics.
* The confusion matrix, ROC, and PR charts.
* Feature importance and the SHAP plots.
* A link to the RAI dashboard.
* Fairness tables.
* The chosen threshold.
* A production-readiness recommendation.

Upload the report and charts:

```python
import glob
for f in ["evaluation_report.md", *glob.glob("*.png")]:
    upload_to_lake(f, f"artifacts/{best_trial_name}")
```

---

# Best Practices

* Always evaluate on the untouched test set.
* Report several metrics, not accuracy alone. Choose the threshold from the PR curve.
* Check that feature importance agrees with business logic.
* Run fairness analysis **before** deployment, and document the accepted tolerances.
* Store reports next to the model version, so registry, report, and lineage stay together.

---

# Deliverables

1. Evaluation notebook.
2. Confusion matrix.
3. ROC curve.
4. Precision–recall curve and the chosen threshold.
5. Classification report.
6. Feature importance chart.
7. SHAP global and local plots.
8. RAI dashboard (screenshot and link).
9. Fairlearn bias report.
10. Production-readiness assessment.

---

# Validation Checklist

| Validation | Expected Result |
|---|---|
| Test dataset used | ✓ |
| Predictions generated | ✓ |
| Metrics calculated and logged to MLflow | ✓ |
| Confusion matrix created | ✓ |
| ROC and PR curves generated | ✓ |
| Feature importance available | ✓ |
| SHAP report generated | ✓ |
| RAI dashboard created | ✓ |
| Fairness analysis completed | ✓ |
| Production recommendation documented | ✓ |

---

# Discussion Questions

1. Why is accuracy alone insufficient for churn prediction?
2. What business risks come from a high false-negative rate?
3. How do ROC and precision–recall curves complement each other?
4. Why are SHAP values preferred over simple feature importance?
5. What does error analysis reveal that aggregate metrics hide?
6. How can bias affect customer trust and regulatory compliance?
7. Should a highly accurate model be deployed if it shows significant bias?

---

# Transition to Phase 7

The model is now evaluated and explained. Next, make sure **the training process itself is sound and the model is governed**. In **Phase 7 – Training Diagnostics, Model Registry, and Governance**, participants will:

* Diagnose training behavior (overfitting, convergence, resource use) from MLflow learning curves and automated rule checks.
* Register the approved model in the **Azure ML model registry** with full metadata and lineage.
* Run an approval workflow and promote the model through an **Azure ML registry**.
