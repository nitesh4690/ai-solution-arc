# Phase 3 – Data Preparation and Feature Engineering

## Lab Guide: Preparing Production-Ready Data for Machine Learning on Azure

**Lab Duration:** 2–2.5 Hours

---

# Phase Objective

In this phase, participants turn the integrated dataset from Phase 2 into a machine-learning-ready dataset. The steps are:

* Clean the data and handle missing values and outliers.
* Encode categorical variables and engineer business features.
* Split the data without leakage.
* Store the engineered features in the **Azure ML managed feature store**.
* Register the train, validation, and test splits as versioned data assets.

This phase reflects the work of an ML Engineer or AI Solutions Architect preparing high-quality features for training.

---

# Learning Objectives

By the end of this phase, participants will be able to:

* Assess and improve data quality.
* Handle missing values and outliers appropriately.
* Encode categorical variables.
* Apply scaling **without data leakage**.
* Engineer domain-specific features.
* Publish features to the Azure ML managed feature store.
* Split data into training, validation, and test sets and register them as data assets.

---

# Phase Architecture

```text
ADLS Gen2  processed-data/customer_churn_master.csv  (churn-master:1)
            │
            ▼
Azure ML Notebook  (later: pipeline "prep" step, Phase 9)
            │
            ▼
Data Cleaning ─► Feature Engineering ─► Feature Validation
            │
            ├──────────────► Azure ML Managed Feature Store
            │                 (entity: customer, feature set: customer_features)
            ▼
Stratified Train / Validation / Test Split
            │
            ▼
ADLS Gen2  training/   ─►  data assets churn-train, churn-validation, churn-test
```

---

# Input Dataset

```text
azureml:churn-master:1
  → azureml://datastores/churnlake/paths/processed-data/customer_churn_master.csv
```

# Expected Output

```text
processed-data/customer_churn_clean.csv
training/train.csv  validation.csv  test.csv
feature-store/customer_features.parquet
```

---

# Task 1 – Load the Integrated Dataset

```python
import pandas as pd
import numpy as np
from lab_config import ml_client, lake, upload_to_lake

df = pd.read_csv(lake("processed-data/customer_churn_master.csv"))
df.head()
```

Alternatively, resolve the path from the data asset so the notebook follows the registered version:

```python
asset = ml_client.data.get("churn-master", version="1")
df = pd.read_csv(asset.path)
```

---

# Task 2 – Review Data Quality

```python
df.info()
df.describe(include="all")
df.isnull().sum()
df.duplicated().sum()
```

Discussion

* Which columns have missing values?
* Which are categorical, and which are numerical?
* Which features look problematic?

Deliverable: a data quality assessment.

---

# Task 3 – Handle Missing Values

```python
num_cols = ["monthly_charges", "total_charges", "data_usage_gb",
            "voice_minutes", "satisfaction_score"]
cat_cols = ["payment_method", "region", "contract_type", "customer_segment"]

for col in num_cols:
    df[col] = df[col].fillna(df[col].median())

for col in cat_cols:
    df[col] = df[col].fillna(df[col].mode()[0])

assert df[num_cols + cat_cols].isnull().sum().sum() == 0
```

> Use assignment (`df[col] = ...`) rather than `inplace=True` on a column. Chained in-place
> fills are deprecated in pandas 2.x and silently do nothing under copy-on-write.

---

# Task 4 – Remove Duplicate Records

```python
df = df.drop_duplicates()
assert df.duplicated().sum() == 0
```

---

# Task 5 – Outlier Detection and Capping

Use the IQR rule, and **cap** values rather than deleting rows.

```python
def iqr_bounds(s: pd.Series, k: float = 1.5):
    q1, q3 = s.quantile([0.25, 0.75])
    return q1 - k * (q3 - q1), q3 + k * (q3 - q1)

lower, upper = iqr_bounds(df["monthly_charges"])
outliers = df[(df["monthly_charges"] < lower) | (df["monthly_charges"] > upper)]
print(len(outliers), "outliers in monthly_charges")
```

Discussion: should outliers remain, be capped, or be removed?

Recommended: cap them. Capping is applied in Task 12, after the split, using bounds from the training set only.

---

# Task 6 – Encode the Target Variable

```python
df["churn"] = df["churn"].map({"Yes": 1, "No": 0}).astype(int)
```

---

# Task 7 – Engineer Business Features

Engineer features **on the original (unscaled) values**. Ratios computed after standardization lose their business meaning.

```python
df["customer_lifetime_value"] = df["monthly_charges"] * df["tenure_months"]
df["average_monthly_spend"]   = df["total_charges"] / (df["tenure_months"] + 1)
df["complaint_ratio"]         = df["complaint_count"] / (df["tickets"] + 1)
df["support_calls_per_month"] = df["support_calls"] / (df["tenure_months"] + 1)
df["payment_risk"]            = df["outstanding_balance"] / (df["monthly_charges"] + 1)
df["engagement_score"]        = df["voice_minutes"] + df["data_usage_gb"] - df["complaint_count"] * 10
df["risk_score"]              = df["complaint_count"] * 2 + df["support_calls"] + (10 - df["satisfaction_score"])
```

| Feature | Business meaning |
|---|---|
| customer_lifetime_value | Estimated revenue generated so far |
| average_monthly_spend | Spend normalised by tenure |
| complaint_ratio | Share of tickets that were complaints |
| support_calls_per_month | Support intensity |
| payment_risk | Outstanding balance relative to the monthly bill |
| engagement_score | Product usage net of complaints |
| risk_score | Composite dissatisfaction indicator |

Discussion

* Which engineered features are likely to improve churn prediction?
* Which are business-friendly and explainable?

---

# Task 8 – Encode Categorical Features

```python
categoricals = ["gender", "region", "payment_method", "contract_type",
                "internet_package", "customer_segment", "streaming_service"]

df = pd.get_dummies(df, columns=categoricals, drop_first=True, dtype=int)
```

Why one-hot encoding?

* It avoids implying an order between categories.
* Tree-based and linear algorithms both work with it.

> **Serving consistency:** save the final column list (`feature_columns.json`). The online and
> batch scoring scripts in Phase 8 reindex incoming data to exactly these columns.

```python
import json
feature_columns = [c for c in df.columns if c not in ("customer_id", "churn")]
json.dump(feature_columns, open("feature_columns.json", "w"), indent=2)
upload_to_lake("feature_columns.json", "artifacts")
```

---

# Task 9 – Validate Engineered Features

```python
display(df.describe().T)
assert not df.isnull().any().any(), "nulls introduced by feature engineering"
assert np.isfinite(df.select_dtypes("number")).all().all(), "inf values found"
```

Check for unexpected negative values and odd distributions.

---

# Task 10 – Store Features in the Azure ML Managed Feature Store

## Objective

Persist reusable features so that training (offline) and inference (online) use **the same definitions**.

```text
Feature Engineering ─► Parquet source (feature-store/) ─► Feature Set "customer_features"
                                                          │
                                   ┌──────────────────────┴───────────────────┐
                                   ▼                                          ▼
                       Offline store (ADLS Gen2)               Online store (Azure Cache for Redis, optional)
```

### 10.1 Write the feature source with an event timestamp

```python
from datetime import datetime, timezone

feature_df = df[["customer_id"] + [c for c in df.columns if c not in ("customer_id", "churn")]].copy()
feature_df["event_time"] = datetime.now(timezone.utc)
feature_df.to_parquet("customer_features.parquet", index=False)
upload_to_lake("customer_features.parquet", "feature-store")
```

### 10.2 Create the feature store and the `customer` entity

```python
from azure.ai.ml import MLClient
from azure.ai.ml.entities import FeatureStore, FeatureStoreEntity, DataColumn, DataColumnType
from lab_config import credential

sub, rg = ml_client.subscription_id, ml_client.resource_group_name

MLClient(credential, sub, rg).feature_stores.begin_create(
    FeatureStore(name="fs-churn-lab", location="eastus")
).result()

fs_client = MLClient(credential, sub, rg, "fs-churn-lab")
fs_client.feature_store_entities.begin_create_or_update(FeatureStoreEntity(
    name="customer", version="1",
    index_columns=[DataColumn(name="customer_id", type=DataColumnType.INTEGER)],
)).result()
```

### 10.3 Define and register the feature set

```python
# %pip install azureml-featurestore
from azureml.featurestore import create_feature_set_spec
from azureml.featurestore.contracts import Column, ColumnType, TimestampColumn
from azureml.featurestore.feature_source import ParquetFeatureSource
from azure.ai.ml.entities import FeatureSet, FeatureSetSpecification
from lab_config import lake

spec = create_feature_set_spec(
    source=ParquetFeatureSource(
        path=lake("feature-store/customer_features.parquet"),
        timestamp_column=TimestampColumn(name="event_time"),
    ),
    index_columns=[Column(name="customer_id", type=ColumnType.integer)],
    infer_schema=True,
)
spec.dump("featuresets/customer_features/spec", overwrite=True)

fs_client.feature_sets.begin_create_or_update(FeatureSet(
    name="customer_features", version="1",
    entities=["azureml:customer:1"],
    specification=FeatureSetSpecification(path="featuresets/customer_features/spec"),
    description="Engineered churn features (Phase 3)",
)).result()
```

Grant the feature store's managed identity **Storage Blob Data Reader** on the lake. Then enable **offline materialization** on the feature set in Studio (Feature stores → fs-churn-lab → customer_features → Materialization).

> **Lab shortcut:** if your subscription can't create a feature store (it needs serverless Spark
> and extra RBAC), keep `feature-store/customer_features.parquet` and register it as a data
> asset (`churn-features:1`). The training flow is unchanged. Treat the managed feature store as
> the production target.

Discussion

* Offline store: point-in-time-correct training data.
* Online store: low-latency lookup by `customer_id` at inference.
* Feature reuse across churn, upsell, and credit-risk models.

---

# Task 11 – Split the Dataset (Stratified 70 / 15 / 15)

```python
from sklearn.model_selection import train_test_split

train, temp = train_test_split(df, test_size=0.30, random_state=42, stratify=df["churn"])
validation, test = train_test_split(temp, test_size=0.50, random_state=42, stratify=temp["churn"])

for name, part in [("train", train), ("validation", validation), ("test", test)]:
    print(name, part.shape, round(part["churn"].mean(), 3))
```

Stratification preserves the churn rate in every split, which makes evaluation reliable.

---

# Task 12 – Cap Outliers and Demonstrate Leak-Free Scaling

Fit every learned transformation on **train only**, then apply it to validation and test.

```python
cap_cols = ["monthly_charges", "total_charges", "outstanding_balance", "data_usage_gb"]
bounds = {c: iqr_bounds(train[c]) for c in cap_cols}

for part in (train, validation, test):
    for c, (lo, hi) in bounds.items():
        part[c] = part[c].clip(lo, hi)
```

### Scaling

Linear models, KNN, SVM, and neural networks need scaled features. Tree models such as XGBoost and Random Forest don't.

```python
from sklearn.preprocessing import StandardScaler

numeric_cols = ["monthly_charges", "total_charges", "voice_minutes", "data_usage_gb",
                "roaming_minutes", "tenure_months", "tickets", "avg_resolution_hours",
                "outstanding_balance"]
scaler = StandardScaler().fit(train[numeric_cols])     # fitted on train only
print(dict(zip(numeric_cols, scaler.mean_.round(2))))
```

> **Design decision:** the splits are saved **unscaled**. The Logistic Regression model in
> Phase 4 places `StandardScaler` inside an sklearn `Pipeline`, so the scaler is versioned with
> the model and applied identically at serving time. This prevents training/serving skew. (The
> AWS guide scales the whole dataset before splitting, which leaks test statistics into
> training.)

---

# Task 13 – Save and Upload the Datasets

```python
train.to_csv("train.csv", index=False)
validation.to_csv("validation.csv", index=False)
test.to_csv("test.csv", index=False)
df.to_csv("customer_churn_clean.csv", index=False)

for f in ["train.csv", "validation.csv", "test.csv"]:
    upload_to_lake(f, "training")
upload_to_lake("customer_churn_clean.csv", "processed-data")
```

---

# Task 14 – Register the Splits as Data Assets

```python
from azure.ai.ml.entities import Data
from azure.ai.ml.constants import AssetTypes

for split in ["train", "validation", "test"]:
    ml_client.data.create_or_update(Data(
        name=f"churn-{split}", version="1", type=AssetTypes.URI_FILE,
        path=f"azureml://datastores/churnlake/paths/training/{split}.csv",
        tags={"phase": "3", "stratified": "true", "seed": "42"},
    ))
```

Phase 6 (Responsible AI) and Phase 9 (monitoring) also need **MLTable** versions of train and test. Create `training/train_mltable/MLTable`:

```yaml
paths:
  - file: ../train.csv
transformations:
  - read_delimited:
      delimiter: ","
      header: all_files_same_headers
      encoding: utf8
  - drop_columns: [customer_id]     # identifier, not a feature (RAI and monitoring need features + target only)
```

Then register it with `type=AssetTypes.MLTABLE`, `name="churn-train-mltable"`, and `path="azureml://datastores/churnlake/paths/training/train_mltable/"`. Repeat for `test`.

---

# Task 15 – Validate the Training Files

* Record counts per split are roughly 70 / 15 / 15.
* The churn rate is similar across splits.
* No missing values.
* The `churn` target and the `customer_id` identifier are present.
* Feature columns match `feature_columns.json` in all three files.

---

# Deliverables for Phase 3

1. Cleaned customer dataset (`processed-data/customer_churn_clean.csv`).
2. Feature engineering notebook.
3. A document describing the engineered features and their business rationale.
4. Train, validation, and test datasets in the lake, registered as `churn-train`, `churn-validation`, and `churn-test` (plus MLTable versions).
5. `customer_features` feature set in the managed feature store, or a `churn-features` data asset.
6. `feature_columns.json` saved in `artifacts/`.
7. A data quality validation report.

---

# Discussion Questions

1. Which engineered features are expected to contribute most to churn prediction?
2. Why is one-hot encoding preferred over label encoding for nominal categories?
3. Why must scalers and capping bounds be fitted on the training split only?
4. Why put the scaler inside the model pipeline rather than in the data prep step?
5. What are the benefits of a managed feature store over exporting CSV features?
6. How do train, validation, and test datasets support unbiased model evaluation?

By the end of Phase 3, participants have production-ready, versioned training data. This is the foundation for **Phase 4**, where several models are trained and compared as Azure ML command jobs.
