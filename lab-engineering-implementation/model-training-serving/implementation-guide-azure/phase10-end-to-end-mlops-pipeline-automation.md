# Phase 10 – End-to-End MLOps Pipeline Automation (CI/CD)

## Implementation Guide: Building an Automated Production MLOps Pipeline on Azure

**Lab Duration:** **3–4 Hours**

---

# Phase Objective

In earlier phases, participants ran these steps by hand: uploading data, training, evaluating, registering, deploying, and configuring monitoring. In production, these steps must be **automated** with CI/CD and infrastructure as code.

In this phase, participants build a pipeline that does the following:

1. Validates code (lint and unit tests) on every change.
2. Runs the **Azure ML training pipeline** from Phase 9.
3. Enforces automated quality gates (in the pipeline's evaluate step).
4. Registers the model as `PendingApproval`.
5. Requests **human approval** (a GitHub environment with required reviewers).
6. Deploys to a **staging** endpoint and runs smoke tests.
7. Promotes to **production** with blue/green traffic shifting.
8. Rolls back automatically when health checks fail.
9. Notifies stakeholders.

---

# Learning Objectives

By the end of this phase, participants will be able to:

* Build an end-to-end MLOps workflow with GitHub Actions and Azure ML.
* Authenticate GitHub to Azure with **OIDC workload identity federation**, with no stored secrets.
* Implement approval gates with GitHub environments.
* Deploy with blue/green traffic shifting on managed online endpoints.
* Roll back failed deployments automatically.
* Describe the Azure DevOps Pipelines equivalent.

---

# Enterprise Architecture

```text
                 GitHub repository (main, PRs)
                              │
                              ▼
                    GitHub Actions workflow
                              │
           ┌──────────────────┴──────────────────┐
           ▼                                     ▼
   Infra validation (Bicep what-if)     Lint + unit tests (pytest, flake8)
           │                                     │
           └──────────────────┬──────────────────┘
                              ▼  (azure/login via OIDC)
         Azure ML pipeline job: prep → train → evaluate (gate) → register
                              │
                              ▼
         Model registry: customer-churn-model vN (PendingApproval)
                              │
               GitHub environment "production" approval
                              │
              ┌───────────────┴───────────────┐
              ▼                               ▼
   Staging endpoint (churn-stg)      Production endpoint (churn-prod)
   smoke tests                       green deploy → 10% → 50% → 100%
              │                               │ health check fails → traffic back to blue
              ▼                               ▼
     Azure Monitor / App Insights      Business applications via APIM
```

| AWS (original lab) | Azure (this lab) |
|---|---|
| GitHub Actions / CodePipeline | GitHub Actions (or Azure DevOps Pipelines) |
| AWS credentials in CI | `azure/login@v2` with **OIDC federated credentials** |
| `aws sagemaker start-pipeline-execution` | `az ml job create -f pipelines/train-pipeline.yml` |
| Model Registry approval | `approval_status` tag + GitHub **environment** required reviewers |
| Blue/green via deployment guardrails | Native endpoint `traffic` split |
| CloudWatch + SNS | Azure Monitor alerts + action groups |

---

# Repository Structure

```text
customer-churn-mlops-azure/
├── .github/workflows/
│   └── mlops.yml
├── src/                      prep.py  train_xgb.py  common.py  evaluate.py  register.py
├── pipelines/
│   ├── components/           prep.yml  train.yml  evaluate.yml  register.yml
│   └── train-pipeline.yml
├── deployment/
│   ├── score/score.py
│   ├── env/infer-conda.yml
│   ├── endpoint.yml          online endpoint (name injected per environment)
│   ├── deployment.yml        online deployment template
│   └── autoscale.sh
├── infra/
│   └── main.bicep            workspace, lake, cluster, registry, APIM (IaC)
├── tests/
│   ├── unit/                 test_prep.py, test_features.py, test_score.py
│   └── smoke/sample.json
├── config/                   dev.env  stg.env  prod.env
├── requirements.txt  requirements-dev.txt
└── README.md
```

---

# Task 1 – Store Source Code in Git

Version-control every ML asset: training and evaluation code, components, pipeline definitions, scoring code, environments, IaC, and configuration.

```bash
git init
git add .
git commit -m "Initial Azure MLOps pipeline"
git branch -M main
git remote add origin https://github.com/<org>/customer-churn-mlops-azure.git
git push -u origin main
```

Protect `main` with required PR review and a required `validate` status check.

---

# Task 2 – Connect GitHub to Azure with OIDC

Don't store client secrets. Create an app registration with a **federated credential** that trusts this repository:

```bash
APP_ID=$(az ad app create --display-name gh-churn-mlops --query appId -o tsv)
az ad sp create --id $APP_ID

for subject in "repo:<org>/customer-churn-mlops-azure:ref:refs/heads/main" \
               "repo:<org>/customer-churn-mlops-azure:environment:staging" \
               "repo:<org>/customer-churn-mlops-azure:environment:production"; do
  az ad app federated-credential create --id $APP_ID --parameters "{
    \"name\": \"$(echo $subject | tr ':/' '--')\",
    \"issuer\": \"https://token.actions.githubusercontent.com\",
    \"subject\": \"$subject\",
    \"audiences\": [\"api://AzureADTokenExchange\"]}"
done

# Least privilege: AzureML Data Scientist on the workspace (jobs, models, endpoints)
az role assignment create --assignee $APP_ID --role "AzureML Data Scientist" \
  --scope $(az ml workspace show -n $WS -g $RG --query id -o tsv)
```

Add these **repository secrets**: `AZURE_CLIENT_ID` (`$APP_ID`), `AZURE_TENANT_ID`, and `AZURE_SUBSCRIPTION_ID`. None of them is a password.

Create the GitHub **environments** `staging` and `production`. On `production`, add **required reviewers** (for example, the lead data scientist and the ML platform owner).

---

# Task 3 – Configure the Workflow

`.github/workflows/mlops.yml`

```yaml
name: Customer Churn MLOps (Azure)

on:
  push:
    branches: [main]
  pull_request:
  workflow_dispatch:

permissions:
  id-token: write        # OIDC
  contents: read

env:
  RG: rg-churn-lab
  WS: mlw-churn-lab
  MODEL: customer-churn-model

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.10"}
      - run: pip install -r requirements-dev.txt
      - name: Lint
        run: flake8 src/ deployment/score/
      - name: Unit tests
        run: pytest tests/unit -q

  train:
    needs: validate
    if: github.event_name != 'pull_request'
    runs-on: ubuntu-latest
    outputs:
      model_version: ${{ steps.reg.outputs.version }}
    steps:
      - uses: actions/checkout@v4
      - uses: azure/login@v2
        with:
          client-id: ${{ secrets.AZURE_CLIENT_ID }}
          tenant-id: ${{ secrets.AZURE_TENANT_ID }}
          subscription-id: ${{ secrets.AZURE_SUBSCRIPTION_ID }}
      - run: az extension add -n ml -y
      - name: Run Azure ML training pipeline
        run: |
          RUN=$(az ml job create -f pipelines/train-pipeline.yml -g $RG -w $WS \
                --set tags.git_sha=${{ github.sha }} --query name -o tsv)
          echo "Pipeline run: $RUN"
          az ml job stream -n $RUN -g $RG -w $WS
          STATUS=$(az ml job show -n $RUN -g $RG -w $WS --query status -o tsv)
          test "$STATUS" = "Completed" || { echo "Pipeline $STATUS"; exit 1; }
      - id: reg
        name: Find newly registered model version
        run: |
          V=$(az ml model show -n $MODEL --label latest -g $RG -w $WS --query version -o tsv)
          S=$(az ml model show -n $MODEL -v $V -g $RG -w $WS --query tags.approval_status -o tsv)
          test "$S" = "PendingApproval" || { echo "No new candidate (champion kept)"; exit 1; }
          az ml model update -n $MODEL -v $V -g $RG -w $WS --set tags.git_sha=${{ github.sha }}
          echo "version=$V" >> "$GITHUB_OUTPUT"
```

---

# Task 4 – Trigger the Azure ML Pipeline

The `train` job runs the **same** `pipelines/train-pipeline.yml` used by the schedule and the Event Grid trigger in Phase 9. There is one definition and three triggers: code change, schedule, and new data.

Expected Result

Merging to `main` starts a pipeline run, which is visible in **Studio → Jobs → customer-churn-pipeline**, tagged with the Git SHA.

---

# Task 5 – Validate Model Quality

The quality gate lives **inside** the pipeline (`evaluate.py`, Phase 9), so every trigger path enforces it:

| Metric | Minimum |
|---|---|
| ROC AUC | 0.90 |
| Precision | 85% |
| Recall | 80% |
| (Accuracy) | Reported, not gated, because it is misleading on imbalanced data |

If a threshold isn't met, the pipeline status is **Failed**, the `train` CI job fails, and no deployment runs.

---

# Task 6 – Register the Model

`register.py` registers successful challengers with full metadata:

* Model version.
* Dataset (`raw-data` asset / path).
* Git commit (`git_sha` tag).
* Training timestamp (the job).
* Evaluation metrics (tags).
* `approval_status=PendingApproval`.

Expected Result

```text
customer-churn-model   version 7   approval_status = PendingApproval   git_sha = 3f2c…
```

---

# Task 7 – Manual Approval

Add the staging and production jobs to the workflow. The **production** environment pauses the run until a required reviewer approves it in GitHub:

```yaml
  deploy-staging:
    needs: train
    runs-on: ubuntu-latest
    environment: staging
    steps:
      - uses: actions/checkout@v4
      - uses: azure/login@v2
        with: {client-id: "${{ secrets.AZURE_CLIENT_ID }}", tenant-id: "${{ secrets.AZURE_TENANT_ID }}", subscription-id: "${{ secrets.AZURE_SUBSCRIPTION_ID }}"}
      - run: az extension add -n ml -y
      - name: Deploy candidate to staging
        run: |
          V=${{ needs.train.outputs.model_version }}
          az ml online-endpoint create -f deployment/endpoint.yml --set name=churn-stg -g $RG -w $WS || true
          az ml online-deployment create -f deployment/deployment.yml -g $RG -w $WS \
            --set name=v$V endpoint_name=churn-stg model=azureml:$MODEL:$V --all-traffic
      - name: Smoke tests
        run: |
          az ml online-endpoint invoke -n churn-stg --request-file tests/smoke/sample.json -g $RG -w $WS \
            | tee out.json
          python -c "import json;r=json.load(open('out.json'));r=json.loads(r) if isinstance(r,str) else r;assert 0<=r[0]['churn_probability']<=1"
```

Before approving, the reviewer checks the evidence linked from the run summary:

* Evaluation metrics.
* RAI dashboard and SHAP report.
* Fairness report.
* Staging smoke-test results.
* Monitoring history of the current champion.

Why should production deployment need human approval? Accountability, risk review for regulated decisions, and catching problems metrics can't see.

---

# Task 8 – Deploy to Staging

The `deploy-staging` job above deploys version N to `churn-stg` and runs smoke tests:

* The endpoint is available.
* A prediction is returned, with a probability in [0, 1].
* Latency is acceptable. Add a timing check, or a k6 or Locust run for load testing.

---

# Task 9 – Blue/Green Deployment to Production

```yaml
  deploy-production:
    needs: [train, deploy-staging]
    runs-on: ubuntu-latest
    environment: production          # ← required reviewers approve here
    steps:
      - uses: actions/checkout@v4
      - uses: azure/login@v2
        with: {client-id: "${{ secrets.AZURE_CLIENT_ID }}", tenant-id: "${{ secrets.AZURE_TENANT_ID }}", subscription-id: "${{ secrets.AZURE_SUBSCRIPTION_ID }}"}
      - run: az extension add -n ml -y
      - name: Mark model approved
        run: |
          az ml model update -n $MODEL -v ${{ needs.train.outputs.model_version }} -g $RG -w $WS \
            --set tags.approval_status=Approved tags.approved_by=${{ github.actor }}
      - name: Deploy green (0% traffic)
        run: |
          az ml online-deployment create -f deployment/deployment.yml -g $RG -w $WS \
            --set name=green endpoint_name=churn-prod model=azureml:$MODEL:${{ needs.train.outputs.model_version }}
          az ml online-endpoint invoke -n churn-prod --deployment-name green \
            --request-file tests/smoke/sample.json -g $RG -w $WS
      - name: Progressive traffic shift with health checks
        run: |
          for SPLIT in "blue=90 green=10" "blue=50 green=50" "blue=0 green=100"; do
            az ml online-endpoint update -n churn-prod -g $RG -w $WS --traffic "$SPLIT"
            sleep 300
            ./deployment/health_check.sh churn-prod green || {
              echo "Health check failed at $SPLIT – rolling back"
              az ml online-endpoint update -n churn-prod -g $RG -w $WS --traffic "blue=100 green=0"
              exit 1; }
          done
      - name: Retire blue, rename green to blue for next release
        run: echo "Keep blue for 24h as rollback target; delete via scheduled cleanup job"
```

The workflow is: production endpoint on blue → deploy green → validate → shift 10% → 50% → 100%. If validation fails at any step, traffic returns to blue.

> **Naming tip:** alternating `blue` and `green` deployment names across releases is simplest.
> The workflow can read the current traffic map
> (`az ml online-endpoint show --query traffic`) to decide which name is free.

---

# Task 10 – Configure Monitoring Automatically

As part of `deploy-production`, or in IaC, automatically:

* Enable the data collector (in `deployment.yml`).
* Create or update the **model monitor** for the new deployment (`az ml schedule create -f monitoring/monitor.yml`).
* Ensure the Azure dashboard and Workbook exist (Bicep).
* Create the **metric alerts** (latency, CPU) and the **log alert** (error rate).
* Wire the **action group** (email and Teams webhook) for notifications.

---

# Task 11 – Automated Rollback

`deployment/health_check.sh` queries Azure Monitor for the green deployment over the last 5 minutes:

```bash
#!/usr/bin/env bash
set -euo pipefail
EP=$1; DEP=$2
ID=$(az ml online-deployment show -e $EP -n $DEP -g $RG -w $WS --query id -o tsv)
EP_ID=$(az ml online-endpoint show -n $EP -g $RG -w $WS --query id -o tsv)

P95=$(az monitor metrics list --resource $EP_ID --metric RequestLatency_P95 --interval PT5M \
      --query "value[0].timeseries[0].data[-1].average" -o tsv)
CPU=$(az monitor metrics list --resource $ID --metric CpuUtilizationPercentage --interval PT5M \
      --query "value[0].timeseries[0].data[-1].average" -o tsv)

echo "p95=${P95}ms cpu=${CPU}%"
awk -v p="$P95" -v c="$CPU" 'BEGIN { exit !((p == "" || p < 300) && (c == "" || c < 90)) }'
```

Extend it with an App Insights query for the error rate and the prediction failure rate.

| Metric | Rollback threshold |
|---|---|
| Error rate | > 5% |
| Latency P95 | > 300 ms |
| Prediction failures (`{"error": ...}` responses) | > 2% |

When a threshold is breached, production moves from V8 back to V7: traffic is set to `blue=100 green=0` within seconds, without redeploying.

---

# Task 12 – End-to-End Validation

1. Commit a code change on a branch, and open a PR. `validate` runs.
2. Merge to `main`.
3. GitHub Actions runs the tests, then submits the Azure ML pipeline.
4. The model is trained, diagnosed, and evaluated against the quality gate.
5. The model is registered as `PendingApproval`.
6. It is deployed to staging, and the smoke tests pass.
7. The required reviewer approves the **production** environment.
8. Blue/green promotion runs 10%, 50%, then 100% with health checks.
9. Monitoring and alerts cover the new deployment.

---

# Azure DevOps Alternative

Teams on Azure DevOps use the same structure:

* An **Azure Resource Manager service connection** with workload identity federation.
* Multi-stage YAML pipelines, with stages `Validate → Train → Staging → Production`.
* **Environments with approvals and checks** in place of GitHub environment reviewers.
* `AzureCLI@2` tasks running the same `az ml` commands.

---

# Deliverables

1. GitHub repository with the complete source, components, pipeline, and IaC.
2. GitHub Actions workflow (or the Azure DevOps equivalent).
3. Azure ML pipeline run history, triggered from CI.
4. Model registry version history with `git_sha` and approval tags.
5. Staging and production endpoint details, with the traffic map.
6. Dashboard, alert, and action group configuration.
7. Documentation of the CI/CD process, including OIDC setup and approvers.
8. Evidence of a successful automated rollback test (force a failing health check).

---

# Validation Checklist

| Validation | Expected Result |
|---|---|
| Source code versioned, `main` protected | ✓ |
| OIDC login working (no stored secrets) | ✓ |
| CI workflow runs on PR and push | ✓ |
| Unit tests pass | ✓ |
| Azure ML pipeline triggered from CI | ✓ |
| Model quality gate enforced | ✓ |
| Model registered with Git SHA | ✓ |
| Manual approval completed (GitHub environment) | ✓ |
| Staging deployment and smoke tests passed | ✓ |
| Blue/green production deployment succeeded | ✓ |
| Monitoring configured for the new deployment | ✓ |
| Rollback procedure validated | ✓ |

---

# Discussion Questions

1. Why integrate ML pipelines with source control?
2. Why is OIDC federation safer than storing a service principal secret?
3. How do CI/CD pipelines reduce deployment risk?
4. Why place the quality gate inside the Azure ML pipeline rather than in the CI workflow?
5. What does blue/green with traffic splitting offer over in-place updates?
6. When should automatic rollback happen, and when should a human decide?
7. How do CI/CD, the model registry, Azure ML pipelines, and model monitoring work together?

---

# Final Capstone Demonstration

1. Modify the training code or add new training data.
2. Push the change.
3. Observe CI validation.
4. Watch the Azure ML pipeline run.
5. Review the evaluation results.
6. Approve the production environment.
7. Observe staging, then blue/green production deployment.
8. Verify inference through APIM.
9. Confirm monitoring, alerts, and rollback.

This phase completes the move from a manually run ML workflow to a fully automated, governed, production-ready MLOps platform on Azure.
