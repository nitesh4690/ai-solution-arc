# Customer Churn MLOps on Azure — Implementation Guide

This folder is the **Azure Machine Learning** edition of the AWS SageMaker lab in
[`../implementation-guide/`](../implementation-guide/). It implements the **same TeleConnect
customer-churn solution** — same datasets (`../training-samples/`), same features, same models,
same KPIs, same phase structure — on Microsoft Azure.

Each phase file mirrors its AWS counterpart task-for-task wherever Azure has an equivalent, so
the two guides can be taught side by side. Where Azure works differently (no built-in
algorithms, no "Debugger" service, no native approval status in the registry), the guide says so
and shows the Azure-native way to reach the same outcome.

---

## Phases

| # | Azure guide | AWS counterpart | Duration |
|---|---|---|---|
| 1 | [phase1-environment-setup.md](phase1-environment-setup.md) | phase1-environment-setup.md | 60–75 min |
| 2 | [phase2-data-ingestion-exploration.md](phase2-data-ingestion-exploration.md) | phase2-data-ingestion-exploration.md | 90–120 min |
| 3 | [phase3-data-preparation-and-feature-engineering.md](phase3-data-preparation-and-feature-engineering.md) | phase3-data-preparation-and-feature-engineering.md | 2–2.5 h |
| 4 | [phase4-model-training-with-azure-ml.md](phase4-model-training-with-azure-ml.md) | phase4-Model Training with Amazon SageMaker.md | 2.5–3 h |
| 5 | [phase5-hyperparameter-tuning-and-experiment-tracking.md](phase5-hyperparameter-tuning-and-experiment-tracking.md) | phase5-Hyperparameter Tuning and Experiment Tracking.md | 2–2.5 h |
| 6 | [phase6-model-evaluation-explainability-and-bias.md](phase6-model-evaluation-explainability-and-bias.md) | phase6-Model Evaluation, Explainability, and Bias Detection.md | 2.5–3 h |
| 7 | [phase7-training-diagnostics-model-registry-and-governance.md](phase7-training-diagnostics-model-registry-and-governance.md) | phase7-Model Debugging, Model Registry, and Model Governance.md | 2–2.5 h |
| 8 | [phase8-model-deployment-and-inference.md](phase8-model-deployment-and-inference.md) | phase8-Model Deployment and Inference.md | 3–3.5 h |
| 9 | [phase9-model-monitoring-drift-and-retraining.md](phase9-model-monitoring-drift-and-retraining.md) | phase9-Model Monitoring, Data Drift Detection, and Automated Retraining.md | 3–4 h |
| 10 | [phase10-end-to-end-mlops-pipeline-automation.md](phase10-end-to-end-mlops-pipeline-automation.md) | phase10 – End-to-End MLOps Pipeline Automation.md | 3–4 h |
| 11 | [phase11-enterprise-capstone-project.md](phase11-enterprise-capstone-project.md) | phase11-enterprise-capston-project.md | 6–8 h |

---

## AWS → Azure Service Mapping

| Capability | AWS (original lab) | Azure (this lab) |
|---|---|---|
| Data lake | Amazon S3 bucket + prefixes | Azure Data Lake Storage Gen2 (storage account with hierarchical namespace) + container + directories |
| ML platform / workspace | SageMaker Domain | Azure Machine Learning workspace |
| Notebook IDE | SageMaker Studio | Azure ML Studio + compute instance |
| Identity for jobs | IAM execution role | Microsoft Entra ID + managed identities + Azure RBAC |
| Secrets | Secrets Manager | Azure Key Vault (created with the workspace) |
| Container registry | Amazon ECR | Azure Container Registry |
| Python SDK | `sagemaker`, `boto3` | `azure-ai-ml` (SDK v2), `azure-identity`, `azureml-fsspec`, `mlflow` |
| Managed training | Training Jobs | Command jobs on an Azure ML compute cluster |
| Built-in XGBoost / Linear Learner | Built-in algorithm containers | No built-ins: your own scripts in a custom environment (XGBoost, `LogisticRegression`); AutoML is optional |
| Custom container (BYOC) | ECR image + Estimator | Custom Docker environment in ACR |
| Hyperparameter tuning | Hyperparameter Tuning Job | Sweep job (Bayesian / random / grid) |
| Experiment tracking | SageMaker Experiments | MLflow tracking built into Azure ML (Jobs/Experiments) |
| Feature store | SageMaker Feature Store | Azure ML managed feature store (or versioned data assets) |
| Explainability and bias | SageMaker Clarify | Responsible AI dashboard (SHAP, error analysis) + Fairlearn |
| Training debugging | SageMaker Debugger | MLflow per-iteration metrics + job resource monitoring + your own rule checks (no direct equivalent) |
| Model registry | Model Package Group + approval status | Azure ML model registry (MLflow models), approval tags, Azure ML registries for promotion |
| Real-time inference | SageMaker Endpoint | Managed online endpoint and deployments |
| Runtime API | `sagemaker-runtime` `invoke_endpoint` | Endpoint scoring URI (key or Entra token), `ml_client.online_endpoints.invoke` |
| API front door | API Gateway + Lambda | Azure API Management + Azure Functions |
| Batch inference | Batch Transform | Batch endpoint (model deployment on a compute cluster) |
| Endpoint autoscaling | Application Auto Scaling | Azure Monitor autoscale on the deployment |
| Blue/green, A/B | Production variants / deployment guardrails | Native endpoint traffic split + mirrored (shadow) traffic |
| Request capture | Data Capture | Data collector (`azureml-ai-monitoring`) |
| Model monitoring | Model Monitor | Azure ML model monitoring (data drift, prediction drift, data quality) |
| Logs and metrics | CloudWatch | Azure Monitor, Log Analytics, Application Insights |
| Alerts and notifications | CloudWatch Alarms + SNS | Azure Monitor alerts + action groups |
| ML pipelines | SageMaker Pipelines | Azure ML pipelines (SDK v2 `@dsl.pipeline`) |
| Schedules | EventBridge schedule | Azure ML job schedules |
| Event triggers | S3 events → EventBridge | Event Grid (`BlobCreated`) → Azure Function / Logic App |
| CI/CD | CodePipeline / GitHub Actions | GitHub Actions (OIDC to Azure) or Azure DevOps Pipelines |
| Infrastructure as code | CloudFormation / Terraform | Bicep / Terraform (`azurerm`) |
| BI dashboards | QuickSight | Power BI |
| Streaming ingestion | Kinesis / MSK | Event Hubs (Kafka-compatible) |

---

## Main Differences from the AWS Lab

1. **No built-in algorithms.** SageMaker's built-in XGBoost and Linear Learner have no direct
   Azure equivalent. Every model is trained by your own script inside a versioned environment.
   You get more control and more portability, at the cost of more code.
2. **MLflow is the tracking and model format.** Metrics, parameters, artifacts and registered
   models all use MLflow. The same scripts also run locally against any MLflow server.
3. **Registry approval is a convention, not a field.** Azure ML models have no
   `ModelApprovalStatus` field. This lab uses an `approval_status` tag, enforced by the CI/CD
   gate (a GitHub environment with required reviewers). An Azure ML registry promotes models
   across workspaces.
4. **There is no Debugger service.** Training diagnostics come from per-iteration MLflow metrics,
   the job's resource-monitoring tab, and rule checks you write into the training script
   (Phase 7).
5. **Online endpoints can't scale to zero.** Each deployment keeps at least one instance running.
   Use batch endpoints for periodic scoring, and delete lab endpoints when you finish.
6. **Data-handling fixes.** The scaler is fitted on the training split only (no leakage), and
   `customer_id` is kept as an identifier rather than used as a feature. The AWS guide scales
   before splitting, so tuned metrics may differ slightly between the two labs.

---

## Prerequisites

* An Azure subscription with **Owner**, or **Contributor + User Access Administrator**, on a
  resource group (role assignments are needed in Phase 1).
* Enough vCPU quota in your region for `Standard_DS3_v2` and `Standard_DS2_v2` (DSv2 family).
  Managed online endpoints reserve **20% extra** quota per deployment.
* Azure CLI 2.60+ with the `ml` extension, or Azure Cloud Shell (both preinstalled there).
* A GitHub account for Phase 10.

## Naming Used Throughout

| Resource | Example name | Notes |
|---|---|---|
| Resource group | `rg-churn-lab` | |
| Region | `eastus` (or `centralindia`) | Mirrors `us-east-1` / `ap-south-1` |
| Data lake account | `stchurn<yourname>lab` | 3–24 lowercase letters and digits, globally unique |
| Lake container | `teleconnect-churn` | Same folders as the S3 bucket |
| Workspace | `mlw-churn-lab` | |
| Datastore | `churnlake` | Points at the lake container |
| Compute cluster | `cpu-cluster` | Scales to 0 when idle |
| Online endpoint | `churn-<yourname>` | Unique within the region |

## Cost Control and Cleanup

Compute clusters scale to zero, but **compute instances, online endpoints, API Management and
model monitors keep billing** until you stop or delete them. Stop the compute instance at the end
of each session. After the capstone, delete everything with:

```bash
az group delete -n rg-churn-lab --yes --no-wait
```

> The `../customer-churn-mlops/` reference implementation targets AWS and is unchanged.
> These Azure guides are self-contained.
