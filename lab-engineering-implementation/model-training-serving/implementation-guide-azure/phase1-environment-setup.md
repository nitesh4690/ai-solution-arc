# Phase 1 – Azure Environment Setup

## Lab Guide: Preparing the Azure Machine Learning Environment

**Lab Duration:** 60–75 Minutes

**Objective:**
Prepare a production-ready Azure environment for building, training, deploying, and monitoring machine learning models with Azure Machine Learning.

---

# Learning Objectives

By the end of this phase, participants will be able to:

* Understand the Azure services used throughout the lab.
* Create an Azure Data Lake Storage Gen2 account and organize it for the ML lifecycle.
* Configure identity and access with Microsoft Entra ID, managed identities, and Azure RBAC.
* Create an Azure Machine Learning workspace, compute instance, and compute cluster.
* Register the data lake as an Azure ML datastore.
* Verify that the environment is ready for model development.

---

# Azure Services Used

| Service | Purpose | AWS equivalent |
|---|---|---|
| Azure Data Lake Storage Gen2 | Data lake for datasets, model artifacts, predictions | Amazon S3 |
| Azure Machine Learning workspace + Studio | ML development environment, jobs, registry, endpoints | SageMaker Studio |
| Microsoft Entra ID + Azure RBAC + managed identities | Identity and access management | AWS IAM |
| Azure Key Vault | Secrets (created with the workspace) | Secrets Manager |
| Azure Container Registry | Custom Docker images (created on first use) | Amazon ECR |
| Azure Monitor / Application Insights / Log Analytics | Logging and monitoring | CloudWatch |
| Azure ML pipelines | Workflow orchestration (later phases) | Step Functions / SageMaker Pipelines |
| Azure ML schedules / Event Grid | Scheduled and event-driven retraining (later phases) | EventBridge |

---

# Architecture

```text
                    Azure Subscription
                           │
                    Resource Group (rg-churn-lab)
                           │
          ┌────────────────┼──────────────────────┐
          ▼                ▼                      ▼
 Azure ML Workspace   ADLS Gen2 Data Lake     Key Vault / ACR /
 (mlw-churn-lab)      (stchurn<you>lab)       App Insights
          │                │
          │   datastore    │  container: teleconnect-churn
          └──"churnlake"───┤    raw-data/  processed-data/
          │                │    training/  models/ predictions/ ...
          ▼
 Compute instance (notebooks)   Compute cluster (jobs, scales to 0)
```

> **Why a separate data lake account?** The workspace creates a default storage account, but
> that account can't have the hierarchical namespace enabled. A dedicated ADLS Gen2 account
> gives real directories, POSIX ACLs, and a clean boundary between platform storage and business
> data.

---

# Prerequisites

Participants should have:

* An Azure subscription with **Owner**, or **Contributor + User Access Administrator**, on the lab resource group.
* A modern browser and access to **Azure Cloud Shell (Bash)**, or Azure CLI 2.60+ installed locally.
* vCPU quota for the DSv2 family in the chosen region.

---

# Task 1 – Select an Azure Region

## Why?

Most Azure resources are regional. Keeping the workspace, data lake, and compute in one region avoids latency, egress cost, and cross-region permission problems.

Recommended: `eastus`, `eastus2`, `westeurope`, `centralindia`.

### Steps

1. Sign in to the [Azure portal](https://portal.azure.com) and open **Cloud Shell** (Bash).
2. Select the subscription and set the lab variables (reuse them in every later CLI step):

```bash
az account set --subscription "<your-subscription-name-or-id>"

export LOCATION=eastus
export RG=rg-churn-lab
export LAKE=stchurnjohnlab          # 3–24 lowercase letters/digits, globally unique
export FS=teleconnect-churn
export WS=mlw-churn-lab

az group create -n $RG -l $LOCATION
az extension add -n ml --upgrade -y
```

Expected Result

The resource group exists, and all later resources are created in the same region.

---

# Task 2 – Create the Azure Data Lake (ADLS Gen2)

## Why?

ADLS Gen2 is the enterprise data lake for this lab. Raw data, cleaned data, features, training data, models, predictions, and logs all live here.

### Storage Account Settings

| Property | Value |
|---|---|
| Name | `stchurn<yourname>lab` |
| Region | Same as the workspace |
| Performance / redundancy | Standard / LRS (lab); ZRS or GRS in production |
| Hierarchical namespace | **Enabled** (this is what makes it ADLS Gen2) |
| Public blob access | Disabled |
| Minimum TLS | 1.2 |
| Encryption | Microsoft-managed keys (default; customer-managed keys in production) |
| Data protection | Soft delete for blobs and containers, 14 days |

```bash
az storage account create -n $LAKE -g $RG -l $LOCATION \
  --sku Standard_LRS --kind StorageV2 --hns true \
  --allow-blob-public-access false --min-tls-version TLS1_2

az storage account blob-service-properties update -n $LAKE -g $RG \
  --enable-delete-retention true --delete-retention-days 14 \
  --enable-container-delete-retention true --container-delete-retention-days 14
```

> **Versioning:** S3 versioning maps to blob soft delete plus snapshots on HNS accounts. Where
> your region supports blob versioning for HNS accounts, you can enable that too.

Expected Result

A new storage account appears, with **Hierarchical namespace: Enabled** on its Overview page.

---

# Task 3 – Grant Yourself Data Access

## Why?

Azure separates the **control plane** (creating resources) from the **data plane** (reading and writing blobs). Even an Owner can't read data through Entra ID until they hold a data role.

```bash
export LAKE_ID=$(az storage account show -n $LAKE -g $RG --query id -o tsv)
export ME=$(az ad signed-in-user show --query id -o tsv)

az role assignment create --assignee $ME \
  --role "Storage Blob Data Contributor" --scope $LAKE_ID
```

Role assignments can take up to 5 minutes to propagate.

---

# Task 4 – Create the Container and Folder Structure

Create one container (file system) and the same folders as the AWS S3 bucket.

```bash
az storage fs create -n $FS --account-name $LAKE --auth-mode login

for d in raw-data processed-data feature-store training models predictions \
         monitoring pipeline scripts notebooks artifacts logs; do
  az storage fs directory create -n $d -f $FS --account-name $LAKE --auth-mode login
done
```

| Folder | Contents |
|---|---|
| `raw-data/` | Original CSV files, never modified |
| `processed-data/` | Clean and integrated datasets |
| `feature-store/` | Feature exports / feature-store offline source |
| `training/` | Train, validation, and test splits |
| `models/` | Model artifacts (MLflow model folders) |
| `predictions/` | Batch predictions |
| `monitoring/` | Monitoring reports and collected inference data |
| `pipeline/` | Pipeline definitions and outputs |
| `scripts/` | Training and scoring scripts |
| `notebooks/` | Exported notebooks |
| `artifacts/` | Evaluation, explainability, and bias reports |
| `logs/` | Application logs |

Expected Result

**Storage browser → Containers → teleconnect-churn** shows all twelve directories.

---

# Task 5 – Create the Azure Machine Learning Workspace

The workspace automatically creates and links a default storage account, **Key Vault**, and **Application Insights**. The **Container Registry** is created the first time a custom image is built.

```bash
az ml workspace create -n $WS -g $RG -l $LOCATION
```

Portal alternative: **Create a resource → Azure Machine Learning → Create**, and keep the default dependent resources.

Wait approximately 3–5 minutes.

Expected Result

The workspace opens in [Azure ML Studio](https://ml.azure.com).

---

# Task 6 – Create the Compute Cluster with a Managed Identity

## Why?

Training, sweep, pipeline, and batch jobs run on a **compute cluster**, the equivalent of SageMaker's managed training instances. Give it a **system-assigned managed identity**, the equivalent of the SageMaker execution role, so jobs can read the lake without keys.

```bash
az ml compute create -n cpu-cluster -g $RG -w $WS --type amlcompute \
  --size Standard_DS3_v2 --min-instances 0 --max-instances 4 \
  --idle-time-before-scale-down 300 --identity-type SystemAssigned

export CLUSTER_MI=$(az ml compute show -n cpu-cluster -g $RG -w $WS \
  --query identity.principal_id -o tsv)
export WS_MI=$(az ml workspace show -n $WS -g $RG --query identity.principal_id -o tsv)

# Jobs (cluster) and Studio data preview (workspace) both need lake access
az role assignment create --assignee-object-id $CLUSTER_MI --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Contributor" --scope $LAKE_ID
az role assignment create --assignee-object-id $WS_MI --assignee-principal-type ServicePrincipal \
  --role "Storage Blob Data Reader" --scope $LAKE_ID
```

| Role | Assigned to | Why |
|---|---|---|
| Storage Blob Data Contributor | You | Notebook reads and writes |
| Storage Blob Data Contributor | `cpu-cluster` managed identity | Jobs read inputs and write outputs |
| Storage Blob Data Reader | Workspace managed identity | Studio data preview |
| AzureML Data Scientist (or Contributor) | You, on the workspace | Submit jobs, register models, deploy |

> **Least privilege:** in production, scope data roles to the container rather than the account,
> and use separate identities for training and serving.

---

# Task 7 – Register the Data Lake as a Datastore

A **datastore** is the workspace's named pointer to storage. It's what `azureml://datastores/churnlake/paths/...` URIs resolve to. Create it **identity-based** (no account key stored).

Create `churnlake.yml`:

```yaml
$schema: https://azuremlschemas.azureedge.net/latest/azureDataLakeGen2.schema.json
name: churnlake
type: azure_data_lake_gen2
description: TeleConnect churn data lake (identity-based access)
account_name: stchurnjohnlab
filesystem: teleconnect-churn
```

```bash
az ml datastore create -f churnlake.yml -g $RG -w $WS
```

Expected Result

**Studio → Data → Datastores** lists `churnlake`, and you can browse its folders.

---

# Task 8 – Create a Compute Instance and Notebook

```bash
az ml compute create -n ci-johnlab -g $RG -w $WS --type computeinstance --size Standard_DS3_v2
```

Then, in Studio:

**Notebooks → + Files → Create new file → `Customer_Churn_Lab.ipynb`**

Select the compute instance and the kernel **Python 3.10 – SDK v2**.

> Stop the compute instance at the end of every session. It bills while running, and you can
> enable an idle-shutdown schedule on it.

---

# Task 9 – Verify the Python Environment

```python
print("Hello Azure ML!")
```

Expected Output

```text
Hello Azure ML!
```

---

# Task 10 – Install Required Libraries

```python
%pip install -U azure-ai-ml azure-identity azureml-fsspec mlflow azureml-mlflow \
  pandas numpy matplotlib seaborn scikit-learn xgboost shap fairlearn
```

| Library | Purpose | AWS equivalent |
|---|---|---|
| azure-ai-ml | Azure ML SDK v2 (jobs, models, endpoints) | sagemaker |
| azure-identity | Entra ID authentication | boto3 credentials |
| azureml-fsspec | Read and write `azureml://` paths from pandas | s3fs |
| mlflow, azureml-mlflow | Experiment tracking and model format | SageMaker Experiments |
| pandas, numpy | Data processing | — |
| scikit-learn, xgboost | Machine learning | built-in algorithms |
| shap, fairlearn | Explainability and fairness | SageMaker Clarify |

Restart the kernel after installation.

---

# Task 11 – Connect to the Workspace

```python
from azure.ai.ml import MLClient
from azure.identity import DefaultAzureCredential

credential = DefaultAzureCredential()
ml_client = MLClient.from_config(credential=credential)   # config.json exists on compute instances

print(ml_client.workspace_name, ml_client.resource_group_name)
```

Outside a compute instance, use `MLClient(credential, "<subscription-id>", "rg-churn-lab", "mlw-churn-lab")`.

Expected Output

```text
mlw-churn-lab rg-churn-lab
```

---

# Task 12 – Verify SDK and Compute

```python
import azure.ai.ml
print("azure-ai-ml", azure.ai.ml.__version__)

for c in ml_client.compute.list():
    print(c.name, c.type, getattr(c, "size", ""))
```

Expected Result

The output lists `cpu-cluster (amlcompute)` and your compute instance.

---

# Task 13 – Define Project Variables (Reusable Config)

Save this as **`lab_config.py`** next to your notebooks. Every later phase imports it.

```python
# lab_config.py
from azure.ai.ml import MLClient
from azure.identity import DefaultAzureCredential
from azureml.fsspec import AzureMachineLearningFileSystem

credential = DefaultAzureCredential()
ml_client = MLClient.from_config(credential=credential)

DATASTORE = "churnlake"
COMPUTE = "cpu-cluster"
EXPERIMENT = "customer-churn-experiment"
PREFIX = "customer-churn"

LAKE_URI = (
    f"azureml://subscriptions/{ml_client.subscription_id}"
    f"/resourcegroups/{ml_client.resource_group_name}"
    f"/workspaces/{ml_client.workspace_name}"
    f"/datastores/{DATASTORE}/paths/"
)
fs = AzureMachineLearningFileSystem(LAKE_URI)


def lake(path: str) -> str:
    """Full azureml:// URI usable directly by pandas.read_csv / to_csv."""
    return f"{LAKE_URI}{path}"


def upload_to_lake(local_path: str, folder: str) -> None:
    """Equivalent of sagemaker.Session().upload_data(local_path, bucket, key_prefix=folder)."""
    fs.upload(lpath=local_path, rpath=f"{folder}/", recursive=False,
              **{"overwrite": "MERGE_WITH_OVERWRITE"})
```

```python
from lab_config import ml_client, fs, lake, upload_to_lake, DATASTORE
print(fs.ls(""))
```

Expected Result

The output lists the twelve top-level folders.

---

# Task 14 – Test Upload to the Data Lake

```python
import pandas as pd

pd.DataFrame({"id": [1, 2], "value": [100, 200]}).to_csv("test.csv", index=False)
upload_to_lake("test.csv", "raw-data")

print(pd.read_csv(lake("raw-data/test.csv")))
```

Expected Result

`test.csv` appears under `raw-data/` in Storage browser and in Studio's datastore browser, and the read-back prints two rows.

---

# Task 15 – Verify End-to-End Connectivity

| Validation | Expected Outcome |
|---|---|
| Region and resource group created | ✓ |
| ADLS Gen2 account (HNS enabled) created | ✓ |
| Folder structure created | ✓ |
| Data roles assigned (you, cluster, workspace) | ✓ |
| Azure ML workspace created | ✓ |
| Compute cluster with managed identity created | ✓ |
| `churnlake` datastore registered | ✓ |
| Compute instance and notebook running | ✓ |
| Required libraries installed | ✓ |
| `MLClient` connects to the workspace | ✓ |
| Upload to and read from the lake succeed | ✓ |

---

# Common Issues and Troubleshooting

| Issue | Possible Cause | Resolution |
|---|---|---|
| `AuthorizationPermissionMismatch` / 403 on the lake | Missing data-plane role, or not yet propagated | Assign **Storage Blob Data Contributor** and wait 5 minutes |
| `StorageAccountAlreadyTaken` | Storage names are globally unique | Choose another `stchurn<name>lab` |
| `MLClient.from_config` can't find config | Running outside a compute instance | Pass the subscription, resource group, and workspace explicitly, or download `config.json` from the workspace Overview page |
| `ModuleNotFoundError: azureml.fsspec` | Package not installed or kernel not restarted | `%pip install azureml-fsspec`, then restart the kernel |
| Compute creation fails with a quota error | No DSv2 vCPU quota in the region | Request a quota increase or use `Standard_D4s_v3` |
| Studio datastore preview fails | Workspace identity lacks a data role | Assign **Storage Blob Data Reader** to the workspace managed identity |

---

# Deliverables for Phase 1

At the end of this phase, participants should have:

* An Azure resource group in a single region.
* A secured ADLS Gen2 data lake with the required folder structure.
* Managed-identity-based access configured with least-privilege RBAC.
* A working Azure ML workspace, compute instance, and compute cluster.
* An identity-based `churnlake` datastore.
* A notebook with the required libraries and a reusable `lab_config.py`.
* Verified read and write connectivity between Azure ML and the data lake.
