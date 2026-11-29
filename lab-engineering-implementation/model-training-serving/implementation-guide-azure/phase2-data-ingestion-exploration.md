# Phase 2 – Data Ingestion and Data Exploration (EDA)

## Lab Guide: Uploading Data to Azure Data Lake and Understanding the Customer Churn Dataset

**Lab Duration:** 90–120 Minutes

---

# Phase Objective

After completing this phase, participants will be able to:

* Understand the business dataset.
* Upload enterprise datasets into Azure Data Lake Storage Gen2.
* Register datasets as versioned **Azure ML data assets**.
* Access data from an Azure ML notebook.
* Perform exploratory data analysis (EDA).
* Assess data quality: missing values, duplicates, outliers, and class imbalance.
* Generate insights that guide feature engineering and model selection.

This phase mirrors the work a Data Scientist or ML Engineer does before model development.

---

# Learning Objectives

Participants will learn how to:

* Organize data within an enterprise data lake.
* Version raw data with Azure ML data assets, giving lineage from the dataset to the model.
* Load and join multiple datasets from the lake.
* Explore data distributions and detect data quality issues.
* Produce an EDA report suitable for stakeholders.

---

# Dataset Overview

The telecommunications company provides data from multiple operational systems. The files are in `../training-samples/`.

```text
CRM System      ──► customers.csv
Billing System  ──► billing.csv
Network System  ──► usage.csv
Support System  ──► support.csv
Analytics Team  ──► churn.csv
```

All files describe the same customers and join on **customer_id**.

---

# Dataset Details

| File | Columns |
|---|---|
| customers.csv | customer_id, age, gender, region, customer_segment, tenure_months |
| billing.csv | customer_id, monthly_charges, total_charges, payment_method, outstanding_balance, contract_type |
| usage.csv | customer_id, internet_package, voice_minutes, data_usage_gb, roaming_minutes, support_calls, streaming_service |
| support.csv | customer_id, tickets, avg_resolution_hours, complaint_count, satisfaction_score |
| churn.csv | customer_id, churn (target variable) |

---

# Architecture

```text
CSV Files
    │
    ▼
ADLS Gen2  (raw-data/)  ──► Azure ML Data Asset  (churn-raw:1)
    │
    ▼
Azure ML Notebook (compute instance)
    │
    ▼
Pandas DataFrames ──► Data Validation ──► EDA ──► EDA Report
    │
    ▼
ADLS Gen2  (processed-data/customer_churn_master.csv)
```

---

# Task 1 – Upload the Dataset to the Data Lake

## Objective

Store the raw datasets in `raw-data/`.

### Option A – Azure portal

**Storage account → Storage browser → Blob containers → teleconnect-churn → raw-data → Upload**, then select the five CSV files.

### Option B – Azure CLI (repeatable)

From a shell where `../training-samples/` is available:

```bash
az storage fs directory upload -f teleconnect-churn --account-name $LAKE --auth-mode login \
  -s "training-samples/*.csv" -d raw-data
```

### Option C – From the notebook

Upload the CSVs to the notebook's file area first, then:

```python
from lab_config import upload_to_lake

for f in ["customers.csv", "billing.csv", "usage.csv", "support.csv", "churn.csv"]:
    upload_to_lake(f, "raw-data")
```

Expected Result

```text
raw-data/
    customers.csv
    billing.csv
    usage.csv
    support.csv
    churn.csv
```

---

# Task 2 – Register the Raw Data as a Versioned Data Asset

## Why?

S3 prefixes have no version identity. An Azure ML **data asset** gives the raw folder a name and version, so every later job and model can record exactly which data it used.

```python
from azure.ai.ml.entities import Data
from azure.ai.ml.constants import AssetTypes
from lab_config import ml_client

raw = Data(
    name="churn-raw",
    version="1",
    type=AssetTypes.URI_FOLDER,
    path="azureml://datastores/churnlake/paths/raw-data/",
    description="TeleConnect raw CRM, billing, usage, support and churn extracts",
    tags={"source": "training-samples", "owner": "ml-team"},
)
ml_client.data.create_or_update(raw)
```

Expected Result

**Studio → Data → Data assets** shows `churn-raw`, version 1.

---

# Task 3 – Create an EDA Notebook

Create **`02_Data_Exploration.ipynb`** in the same folder as `lab_config.py`.

---

# Task 4 – Import Required Libraries and Configure the Session

```python
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from lab_config import lake, upload_to_lake
```

`lake("raw-data/customers.csv")` returns a full `azureml://` URI that pandas reads directly through `azureml-fsspec`. It replaces the AWS lab's `f"s3://{bucket}/raw-data/customers.csv"`.

---

# Task 5 – Read Data from the Data Lake

```python
customers = pd.read_csv(lake("raw-data/customers.csv"))
billing   = pd.read_csv(lake("raw-data/billing.csv"))
usage     = pd.read_csv(lake("raw-data/usage.csv"))
support   = pd.read_csv(lake("raw-data/support.csv"))
churn     = pd.read_csv(lake("raw-data/churn.csv"))
```

---

# Task 6 – Inspect Each Dataset

```python
for name, frame in {"customers": customers, "billing": billing, "usage": usage,
                    "support": support, "churn": churn}.items():
    print(f"=== {name}: {frame.shape}")
    display(frame.head())
    frame.info()
    display(frame.describe(include="all"))
```

### Discussion

* How many rows and columns does each file have?
* Which columns are categorical, and which are numerical?
* Are there any unexpected values?

---

# Task 7 – Validate Primary Keys

```python
for name, frame in {"customers": customers, "billing": billing, "usage": usage,
                    "support": support, "churn": churn}.items():
    print(name, frame["customer_id"].is_unique, frame["customer_id"].isna().sum())
```

Expected Result

`True 0` for every table.

---

# Task 8 – Merge the Datasets

```python
df = (
    customers
    .merge(billing, on="customer_id", how="inner", validate="one_to_one")
    .merge(usage,   on="customer_id", how="inner", validate="one_to_one")
    .merge(support, on="customer_id", how="inner", validate="one_to_one")
    .merge(churn,   on="customer_id", how="inner", validate="one_to_one")
)
print(df.shape)
```

`validate="one_to_one"` makes pandas raise an error if a key is duplicated, which silent row multiplication would otherwise hide.

Expected Result

A single integrated dataset, with the same row count as `customers`.

---

# Task 9 – Examine Overall Structure

```python
df.info()
```

Identify the numerical columns, the categorical columns, and the target variable (`churn`).

---

# Task 10 – Check Missing Values

```python
df.isnull().sum().sort_values(ascending=False)
```

Questions

* Which columns have missing values?
* Are the values missing at random?
* Should those rows be removed, or the values imputed?

---

# Task 11 – Detect Duplicate Records

```python
print(df.duplicated().sum())
df = df.drop_duplicates()
```

---

# Task 12 – Explore the Target Variable

```python
print(df["churn"].value_counts(normalize=True))
df["churn"].value_counts().plot(kind="bar", title="Churn distribution")
plt.show()
```

Discussion

* Is the dataset balanced?
* Would imbalance affect model training?
* Should class weights (`scale_pos_weight` in XGBoost) or resampling be considered?

---

# Task 13 – Summary Statistics

```python
df.describe()
```

Analyze the mean, standard deviation, minimum, maximum, and quartiles.

---

# Task 14 – Distribution Analysis

```python
df.hist(figsize=(18, 15))
plt.tight_layout()
plt.show()
```

Discuss which variables are skewed and which may need scaling.

---

# Task 15 – Categorical Analysis

```python
for col in ["contract_type", "payment_method", "region", "customer_segment", "internet_package"]:
    print(df[col].value_counts(dropna=False), "\n")
```

Discuss rare categories, dominant categories, and whether some categories need grouping.

---

# Task 16 – Correlation Analysis

```python
import seaborn as sns

corr = df.select_dtypes(include=["number"]).corr()
plt.figure(figsize=(12, 10))
sns.heatmap(corr, cmap="coolwarm", center=0)
plt.show()
```

Questions

* Which variables are strongly correlated?
* Could multicollinearity affect linear models?

---

# Task 17 – Outlier Detection

```python
numeric_cols = df.select_dtypes(include=["number"]).columns.drop("customer_id", errors="ignore")

for col in numeric_cols:
    df.boxplot(column=col)
    plt.title(col)
    plt.show()
```

Discuss whether each outlier is a valid business value or a data error.

---

# Task 18 – Business Insight Exploration

```python
pd.crosstab(df["contract_type"], df["churn"], normalize="index")
pd.crosstab(df["region"], df["churn"], normalize="index")
df.groupby("satisfaction_score")["churn"].value_counts(normalize=True).unstack()
df.groupby("churn")["monthly_charges"].mean()
```

Discussion

* Which customer groups churn the most?
* What business hypotheses emerge?

---

# Task 19 – Data Quality Assessment

| Check | Status | Action |
|---|---|---|
| Missing values | Pass/Fail | Impute or remove |
| Duplicate rows | Pass/Fail | Remove duplicates |
| Unique customer_id | Pass/Fail | Investigate if duplicated |
| Outliers | Pass/Fail | Review before treatment |
| Class balance | Pass/Fail | Plan for imbalance handling |

Save the table as `artifacts/eda_data_quality.md` in the lake. It becomes part of the model's evidence pack in Phase 7.

---

# Task 20 – Save the Integrated Dataset

```python
df.to_csv("customer_churn_master.csv", index=False)
upload_to_lake("customer_churn_master.csv", "processed-data")
```

Register it as a versioned asset so Phase 3 can reference it by name:

```python
from azure.ai.ml.entities import Data
from azure.ai.ml.constants import AssetTypes
from lab_config import ml_client

ml_client.data.create_or_update(Data(
    name="churn-master", version="1", type=AssetTypes.URI_FILE,
    path="azureml://datastores/churnlake/paths/processed-data/customer_churn_master.csv",
    description="Integrated customer-level dataset (Phase 2 output)",
))
```

Expected Result

```text
processed-data/
    customer_churn_master.csv        (data asset churn-master:1)
```

---

# Deliverables for Phase 2

By the end of this phase, participants should have:

1. Uploaded all raw datasets to ADLS Gen2 and registered `churn-raw:1`.
2. Verified dataset integrity and primary keys.
3. Merged the datasets into a single analytical dataset.
4. Completed exploratory data analysis (EDA).
5. Documented data quality issues and possible preprocessing actions.
6. Generated initial business insights related to churn.
7. Saved the consolidated dataset to `processed-data/` and registered `churn-master:1`.

---

# Discussion Questions

1. Which features appear most related to churn?
2. Are there any data quality issues that must be fixed before training?
3. Which features are likely to require encoding or scaling?
4. How might class imbalance influence the evaluation metrics?
5. What additional features could be engineered to improve predictive performance?
6. What does a versioned data asset give you that a folder path does not?

These observations are the foundation for **Phase 3**, where participants clean the data, engineer features, and prepare training-ready datasets for Azure ML training jobs.
