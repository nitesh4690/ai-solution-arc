# Phase 11 – Enterprise Capstone Project

## Implementation Guide: Designing, Building, and Operating a Production-Ready Customer Churn Prediction Platform on Azure

**Lab Duration:** **6–8 Hours (or 1–2 Days)**

---

# Phase Objective

This capstone brings the whole course together in one end-to-end implementation.

Participants act as the **AI Solutions Architect**, **ML Engineer**, and **MLOps Engineer** responsible for delivering a production-ready ML solution for a telecommunications company.

Unlike earlier phases, this project gives only business requirements. Participants design, build, deploy, and operate the solution independently, using **Azure Machine Learning** and supporting Azure services.

---

# Business Scenario

TeleConnect is a global telecommunications provider with more than **30 million customers**. It wants to reduce churn by identifying customers likely to leave within the next 90 days.

Current challenges:

* Annual churn rate of **18%**.
* A manual retention process.
* No centralized ML platform.
* Limited model governance.
* No production monitoring.
* No automated retraining.

Executive leadership has approved an AI initiative and expects a production-ready solution on the company's Azure tenant.

---

# Business Requirements

The solution must:

* Predict customer churn probability.
* Support batch and real-time inference.
* Provide explainable predictions.
* Detect model drift automatically.
* Retrain models automatically.
* Support model governance with auditable approvals.
* Meet enterprise security requirements: Entra ID, managed identities, private networking where required.
* Be scalable and highly available.

---

# Success Criteria

| KPI | Target |
|---|---|
| ROC AUC | ≥ 0.90 |
| Precision | ≥ 85% |
| Recall | ≥ 80% |
| Endpoint latency (P95) | < 150 ms |
| Endpoint availability | 99.9% (≥ 2 instances, see the SLA note below) |
| Batch prediction | 5 million customers in < 30 minutes |
| Automated retraining | Monthly or drift-based |
| Explainability | SHAP / Responsible AI dashboard generated |
| Fairness | Group gaps ≤ 0.10 or documented exception |
| Governance | Registry + approval workflow + lineage |

> **Availability note:** managed online endpoints carry an SLA only when each deployment runs
> **at least 2 instances**. Size the production deployment accordingly.

---

# Expected Architecture

```text
                Customer data sources (CRM, billing, network, support)
                                │  (batch: ADF / Fabric pipelines; streaming: Event Hubs)
                                ▼
                     ADLS Gen2 data lake  (raw → processed → training)
                                │
                                ▼
          Azure ML pipeline: prep / feature engineering (compute cluster)
                                │
                                ▼
                  Azure ML managed feature store
                                │
                                ▼
          Azure ML training + sweep jobs (MLflow tracking)
                                │
                                ▼
    Evaluation + Responsible AI dashboard + Fairlearn + diagnostic rules
                                │
                                ▼
       Azure ML model registry  →  Azure ML registry (cross-environment)
                                │
                        Manual approval (GitHub environment)
                                │
            ┌───────────────────┴────────────────────┐
            ▼                                        ▼
  Managed online endpoint (blue/green)        Batch endpoint
            │                                        │
            ▼                                        ▼
  API Management + Azure Functions          predictions/ → CRM, Power BI
            │
            ▼
  Business applications
            │
            ▼
  Azure Monitor + App Insights + Azure ML model monitoring
            │
            ▼
  Azure ML schedules + Event Grid → retraining pipeline
```

---

# Project Deliverables

## 1. Solution Architecture

An architecture diagram (draw.io or similar) showing data ingestion, storage, feature engineering, training, evaluation, the model registry, deployment, monitoring, retraining, **identity flows** (managed identities, RBAC), and **network boundaries** (private endpoints, VNets).

## 2. Data Lake

Implement the ADLS Gen2 container `teleconnect-churn` with:

```text
raw-data/  processed-data/  feature-store/  training/  models/  predictions/
monitoring/  artifacts/  pipelines/  logs/
```

Register `churnlake` as an identity-based datastore, and version every dataset as an Azure ML data asset.

## 3. Data Processing

Implement missing-value handling, duplicate removal, outlier capping (fitted on train), encoding, leak-free scaling, and feature engineering. Generate at least these features:

* Customer lifetime value.
* Customer risk score.
* Payment risk.
* Complaint ratio.
* Engagement score.

## 4. Feature Store

Create the `customer` entity and the `customer_features` feature set in the Azure ML managed feature store, with `event_time` and offline materialization. Show feature reuse by having a second model, or the batch scorer, read the same feature set.

## 5. Model Development

Train and compare XGBoost, Logistic Regression, and Random Forest (optionally LightGBM) as Azure ML command jobs. Track all runs in MLflow.

## 6. Hyperparameter Optimization

Run a Bayesian **sweep job** over learning rate, tree depth, number of trees, child weight, gamma, and subsample. Select the best trial.

## 7. Model Evaluation

Report accuracy, precision, recall, F1, ROC AUC, the confusion matrix, the ROC curve, and the precision–recall curve, with the chosen operating threshold.

## 8. Explainability and Fairness

Produce:

* SHAP global and local explanations.
* A Responsible AI dashboard (explanations and error analysis).
* A Fairlearn bias analysis by gender, region, and age group.

## 9. Model Governance

Register the selected model with its version, metrics (properties), dataset version, Git SHA, training job, and `approval_status`. Include a model card, diagnostic rule results, and the lineage, and promote it through an Azure ML registry.

## 10. Real-Time Inference

Deploy a managed online endpoint with:

* Autoscale (min 2, max 5 in production).
* Liveness and readiness probes.
* Entra ID (`aad_token`) auth.
* A REST API through **API Management + Azure Functions**.

## 11. Batch Prediction

Run a batch endpoint over a large customer dataset, and store the predictions in ADLS Gen2.

## 12. Monitoring

Configure:

* An Azure dashboard or Workbook.
* Metric and log alerts with an action group.
* Azure ML model monitoring (data drift, prediction drift, data quality).
* The data collector.

Monitor latency, errors, drift, and feature quality.

## 13. Automated Retraining

Implement the Azure ML pipeline:

```text
Data processing → Feature engineering → Training → Evaluation (gate) → Model registry → Manual approval → Deployment
```

Triggers:

* Monthly, through an **Azure ML schedule**.
* When new training data arrives, through **Event Grid → Function**.

## 14. CI/CD

Automate code validation, unit testing, pipeline execution, model registration, staging deployment, production blue/green deployment, and rollback with **GitHub Actions (OIDC)** or **Azure DevOps**.

## 15. Security Baseline (Azure-specific)

* All service-to-service access through **managed identities**. No storage keys in code.
* Secrets (if any) in **Key Vault**, referenced from app settings.
* Workspace with **managed virtual network** (or VNet integration) and **private endpoints** for storage, Key Vault, and ACR.
* RBAC separation: data scientists (dev workspace), the platform team (prod deployments), and the CI identity (scoped roles).
* Diagnostic settings sending workspace and endpoint logs to Log Analytics.

---

# Project Acceptance Tests

| Test | Expected Result |
|---|---|
| Upload new training data to `raw-data/` | Pipeline starts automatically (Event Grid) |
| Train new model | Pipeline training step completes |
| Evaluate model | KPIs achieved, gate passes |
| Register model | New version with `PendingApproval` appears |
| Approve model | Production deployment proceeds |
| Invoke REST API through APIM | Prediction returned (< 150 ms P95) |
| Run batch endpoint | Output stored in ADLS Gen2 |
| Simulate feature drift | Monitor signal breaches and an alert is sent |
| Trigger retraining | Pipeline executes successfully |
| Validate rollback | Traffic returns to the previous deployment when health checks fail |

---

# Presentation Requirements

Each team prepares a **20–30 minute technical presentation** covering:

1. The business problem and objectives.
2. The solution architecture, including identity and network design.
3. The data preparation approach.
4. The feature engineering and feature store strategy.
5. Model comparison and selection.
6. Hyperparameter tuning results.
7. Explainability, error analysis, and fairness findings.
8. The deployment architecture (online, batch, API).
9. The monitoring and retraining strategy.
10. Cost analysis (monthly run-rate estimate) and lessons learned.

---

# Evaluation Rubric

| Category | Weight |
|---|---:|
| Architecture design (incl. security and identity) | 15% |
| Data engineering | 10% |
| Feature engineering | 10% |
| Model performance | 20% |
| Explainability and fairness | 10% |
| Deployment and APIs | 10% |
| Monitoring and retraining | 10% |
| CI/CD and automation | 10% |
| Documentation and presentation | 5% |

---

# Optional Advanced Challenges

* **Multiple models on one endpoint:** use several deployments per endpoint, or a Kubernetes online endpoint on AKS for dense packing.
* **Shadow deployments:** use mirrored traffic before a canary rollout.
* **Cost optimization:** use batch endpoints for periodic scoring, low-priority VMs for training clusters, and right-sized SKUs. (Managed online endpoints can't scale to zero.)
* **Custom Docker environments** for training and inference.
* **Multi-environment setup:** dev, staging, and prod workspaces in separate subscriptions, sharing one Azure ML registry.
* **Infrastructure as code** with **Bicep** or **Terraform (`azurerm`)** for the whole platform.
* **Executive dashboards** in **Power BI**, reading predictions from the lake or Fabric OneLake.
* **Real-time event ingestion** with **Azure Event Hubs** (Kafka endpoint) and Stream Analytics.
* **Online feature lookup** from the feature store's online store (Redis) inside `score.py`.
* **End-to-end lineage** across data assets, features, jobs, models, and endpoints, exported to Microsoft Purview.

---

# Cleanup (Mandatory After Assessment)

```bash
az ml schedule disable -n churn-production-monitor -g $RG -w $WS
az ml schedule disable -n churn-monthly-retrain -g $RG -w $WS
az ml online-endpoint delete -n churn-johnlab -g $RG -w $WS --yes
az group delete -n rg-churn-lab --yes --no-wait          # removes everything
```

---

# Final Learning Outcomes

After completing this capstone, participants will have shown they can:

* Translate business requirements into an AI solution architecture on Azure.
* Build and operate an end-to-end ML platform with Azure Machine Learning.
* Apply MLOps best practices for governance, security, automation, monitoring, and continuous improvement.
* Deliver a scalable, maintainable churn prediction solution fit for enterprise use.

This capstone demonstrates the complete Azure Machine Learning MLOps lifecycle. It is a portfolio-quality project that mirrors the AWS SageMaker edition of this course, so teams can compare both clouds on the same business problem.
