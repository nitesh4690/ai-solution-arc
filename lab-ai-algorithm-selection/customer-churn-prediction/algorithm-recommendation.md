# AI Algorithm & Model Recommendation Report: Enterprise Customer Churn Prediction

> **Paradigm**: Supervised Learning (Binary Classification)
> **Problem Statement**: `lab-ai-algorithm-selection/customer-churn-prediction/customer-churn-prediction.md`
> **Skill**: `.agents/skills/ai-algorithm-selector/SKILL.md`
> **Reference Matrix**: `.agents/skills/ai-algorithm-selector/references/algorithm-taxonomy-and-selection-matrix.md`

---

## 1. Executive Summary

A global telecommunications provider loses approximately 18% of its 18 million subscribers every year. Retention today relies on manual SQL reports, static rules ("no login for 30 days"), and reactive signals such as complaints and contract-expiry alerts, all of which catch churn too late and generate high false-positive rates. The business wants a predictive model that flags customers at risk of discontinuing their subscription or going inactive for 90+ consecutive days, early enough for Customer Success and Marketing to intervene, with a real-time (<500 ms) score available inside the CRM and a daily batch score for campaign targeting.

We recommend a **supervised binary classification** approach built on **LightGBM** (gradient-boosted decision trees) as the primary algorithm, trained on the ~240 structured features already available from CRM, billing, usage, support, digital, and marketing systems. LightGBM's histogram-based split finding and native handling of missing values and categorical features make it well suited to the dataset's scale (18M customers, ~900M monthly activity records, ~8% missing values), and it directly supports `scale_pos_weight` / custom loss to address the 18% churn class imbalance. TreeSHAP gives the per-customer, per-feature explanations the Customer Success team needs. **XGBoost** is the ranked alternative (near-identical accuracy profile, slightly different regularization and categorical handling, useful as a second model in an A/B or champion/challenger setup), and **Logistic Regression with Target/WoE encoding** is the baseline that sets the accuracy floor and gives the business a fully transparent fallback model. The architecture maps directly onto the already-specified Azure stack: Azure ML for training, Feast for the feature store, MLflow for registry/tracking, KServe on AKS for serving, and Prometheus/Grafana for monitoring.

Expected outcome: the model should support a reduction in annual churn from 18% toward the 14% target by surfacing high-risk customers early enough for retention offers to work, while keeping real-time scoring latency under the 500 ms CRM SLA and refreshing predictions daily. **Confidence: High.** The problem is well-specified, the data is abundant, labeled, and structured, and the recommended algorithm family is the industry-standard, production-proven choice for this exact profile (large tabular dataset, moderate imbalance, mandatory explainability, Azure-native MLOps stack). The main open risk is whether the stated **Precision ≥ 85% and Recall ≥ 80% simultaneously** is achievable without redefining the operating threshold or the business cost function (see Sections 10 and 15).

---

## 2. Business Problem Analysis

* **Business Objective**: Proactively identify customers likely to churn (cancel or go inactive 90+ days) within the next 90 days, so Customer Success and Marketing can run targeted retention interventions before the customer leaves.
* **Current Process**: Manual SQL reports, static business rules (e.g., no login for 30 days), customer complaints, call-center escalations, and contract-expiration alerts — all lagging indicators that surface churn risk too late and with a high false-positive rate.
* **Pain Points**:
  * Rule-based triggers are reactive and fire only after disengagement is already visible.
  * No way to combine 240 signals across CRM, billing, usage, support, digital, and marketing into a single risk score.
  * High false-positive rate from current methods erodes trust in retention alerts and wastes campaign budget.
  * No systematic explanation of *why* a customer is at risk, which blocks personalized intervention design.
* **Expected Outcome**: ≥20% reduction in churn, improved retention-campaign conversion, higher customer lifetime value, lower acquisition cost, improved NPS.
* **Success Criteria**:
  * *Business KPIs*: Annual churn 18% → <14%; retention-campaign conversion +25%; CAC −15%; CLV +10%.
  * *Technical KPIs*: Precision ≥ 85%, Recall ≥ 80%, ROC-AUC ≥ 0.90, inference latency <500 ms, daily model refresh (scoring), weekly retraining, <3% performance degradation between retraining cycles.
* **Stakeholders**: Customer Success, Marketing, Sales Managers, Customer Support, Executive Leadership (primary); Data Science, Business Analysts, CRM platform, Mobile Application (secondary).
* **Constraints**:
  * **Regulatory**: GDPR and broader customer-privacy regulation on 18M EU/global subscriber records.
  * **Explainability**: Mandatory — feature importance, SHAP, customer risk score, primary churn drivers must be surfaced to non-technical Customer Success users.
  * **Infrastructure**: Limited GPU; existing Azure environment (Azure ML, ADLS Gen2, AKS/KServe, Feast, MLflow, GitHub Actions already standardized).
  * **Budget**: Annual AI budget capped at USD 600,000, which rules out large-scale deep learning or foundation-model fine-tuning for a tabular problem that does not need it.
  * **Latency**: Real-time CRM API lookups must return in <500 ms; batch scoring runs daily across 18M customers.

---

## 3. AI Suitability Assessment

* **Alternatives Considered**:
  * **Business rules / thresholds (current state)**: Simple and transparent, but can only encode a handful of hand-picked signals (e.g., "no login for 30 days") and cannot learn the non-linear interactions across 240 features that actually separate churners from non-churners. This is the root cause of today's high false-positive rate.
  * **SQL reports / BI dashboards**: Good for retrospective reporting ("how many churned last month") but cannot produce a forward-looking, per-customer probability score, and cannot run in real time inside the CRM.
  * **Survival analysis (Cox PH, Kaplan-Meier)**: A legitimate complementary technique for estimating *time-to-churn*, but heavier to productionize for a real-time risk score and less of an industry-standard fit for the stated classification target ("Yes/No within 90 days") and the ≥0.90 ROC-AUC success criterion than a direct binary classifier.
  * **Workflow automation / RPA**: Can automate the *downstream* retention workflow (triggering an offer once a risk score is produced) but has no predictive capability itself.
  * **Generative AI / RAG**: Not applicable — this is a structured tabular prediction problem, not a knowledge-retrieval or free-text generation task. An LLM has no natural role in the scoring path; at most it could later help draft the retention-offer copy, which is out of scope here.
* **Why ML Is Recommended**: The task requires learning a non-linear decision boundary across ~240 heterogeneous, interacting features (tenure, billing, usage, support interactions, digital engagement, campaign response) to produce a ranked, calibrated probability of churn per customer, refreshed daily and queryable in real time. This is a textbook supervised classification problem with abundant historical labels (five years, 18M customers), and gradient-boosted trees on tabular data are the proven, production-grade way to extract that signal at the accuracy/latency/explainability levels required. Simpler alternatives (rules, SQL) are already in place and are precisely what the business says is failing.
* **Why ML Is NOT Recommended (scope limits)**: ML should not replace the final retention *decision* — it should feed a risk score and driver explanation into the existing Customer Success / Marketing workflow, where humans (or a downstream rules/optimization layer) decide the specific offer. Deep learning (TabNet, FT-Transformer) and foundation-model approaches are not justified: the data is structured tabular, not image/text/audio, GPU infrastructure is limited, and the budget favors a lean, CPU-trainable solution with mature tooling.

---

## 4. Problem Classification

* **ML Task Category**: Binary Classification (Churn: Yes / No), with the underlying score used as a probability-ranked risk list (practically also a ranking/prioritization problem for campaign targeting).
* **Data Modality**: Structured tabular data (CRM, billing, usage, support, digital, marketing features), with an implicit time-series/behavioral component (usage trends, tenure, recency of engagement) captured via engineered features rather than raw sequence modeling.
* **Learning Paradigm**: Supervised Learning (historical churn labels are available for five years of data).
* **Execution Mode**: Hybrid — offline daily batch scoring across the full 18M-customer base, plus a real-time synchronous API (<500 ms) for on-demand scoring inside the CRM when a Customer Success representative opens a profile.
* **Classification Reasoning**: The target variable ("Customer Churn: Yes/No," defined as cancellation or 90+ consecutive days of inactivity) is a clean, fully-labeled binary outcome with five years of historical ground truth. The feature set is overwhelmingly structured/tabular (~240 features: demographics, contract, billing, usage, support, digital, marketing), which strongly favors tree-based supervised classifiers over deep sequence or representation-learning approaches. Daily batch scoring satisfies the campaign-targeting use case; the real-time API requirement is satisfied by serving the same trained model behind a low-latency endpoint rather than needing a separate streaming model.

---

## 5. Data Assessment

### Data Type
* Structured / tabular (CRM, billing, usage, support, digital, marketing systems), joined into a single customer-level feature table with monthly activity history.

### Data Quality
* **Dataset Size**: 18 million customers; ~900 million monthly activity records; five years of history.
* **Features**: ~240 structured features spanning numerical (tenure, monthly bill, usage volumes, ticket counts, CSAT) and categorical (subscription type, contract duration, payment method, complaint category, device type) types. Call transcripts exist but are unstructured text and are out of scope for the core tabular model (optional future NLP enrichment — see Section 9).
* **Label Availability**: Fully labeled — historical churn outcomes are available for five years, enabling supervised training and temporal backtesting.
* **Missing Values**: Moderate (~8%), consistent with gradient-boosted trees' native missing-value handling (no mandatory imputation required for LightGBM/XGBoost, though imputation is still useful for the linear baseline).
* **Class Imbalance**: Moderate — ~18% positive (churn) class, well within the range gradient-boosted trees handle natively via `scale_pos_weight` / class weighting, without requiring aggressive resampling (e.g., SMOTE is not necessary at this ratio and risks introducing synthetic-sample artifacts at 18M-row scale).
* **Outliers**: Present in billing amounts (per the problem statement); manageable via robust scaling / winsorization for the linear baseline, and largely immaterial to split-based tree models.
* **Historical Depth**: Five years — sufficient to capture seasonality, contract-renewal cycles, and multiple churn cohorts for temporal validation.
* **Overall Data Quality**: **High.** The dataset is large, fully labeled, moderately imbalanced, and only moderately affected by missing values. The main quality risks are feature leakage (e.g., a "cancellation requested" flag correlated with the label) and duplicate/inconsistent CRM records, both of which are addressable in the data-preparation phase (Section 9, Section 12).

---

## 6. Recommended Learning Paradigm

* **Selected Paradigm**: **Supervised Learning (Binary Classification)**.
* **Justification**:
  * Five years of fully labeled churn outcomes make this a direct supervised learning problem with no need for weak labels, pseudo-labeling, or unsupervised proxies.
  * The feature set is structured and tabular at a scale (18M rows, 240 features) where gradient-boosted decision trees are both the most accurate and the most production-proven class of models — this is exactly the "Large Structured Dataset (>1M rows), Imbalanced Class Distribution" scenario in the algorithm taxonomy reference matrix.
  * The mandatory explainability requirement (SHAP, feature importance, primary churn drivers) is most naturally and cheaply satisfied by tree ensembles with TreeSHAP, which run in milliseconds and need no surrogate model.
  * The <500 ms real-time latency budget and the limited-GPU constraint both favor a CPU-efficient, mature algorithm family over deep learning or foundation models.
* **Alternatives Considered**:
  * **Deep Learning (TabNet / FT-Transformer)**: Rejected as the primary choice. On structured tabular data at this scale, GBDTs typically match or beat deep tabular architectures on accuracy while training far faster and needing far less GPU capacity — a decisive factor given the limited-GPU constraint and the $600K annual AI budget.
  * **Unsupervised Learning (clustering for risk segmentation)**: Rejected as primary; it would discard the fully-labeled churn outcome that supervised learning can exploit directly. Clustering remains useful as a secondary, descriptive technique for segment-level retention strategy, not for the risk score itself.
  * **Survival Analysis**: A valuable complementary technique for estimating *when* a customer is likely to churn, but not the primary approach given the business has defined a direct binary classification target and success metrics (Precision/Recall/ROC-AUC) framed as classification, not time-to-event, metrics.
  * **Reinforcement Learning (retention-offer optimization)**: Out of scope for the prediction task itself; a reasonable *future* extension once the risk score exists, to optimize which retention offer to send (contextual bandit), but not a substitute for the churn classifier.

---

## 7. Top Three Algorithms

### Rank 1 (Recommended): LightGBM (Gradient Boosted Decision Trees)
* **Model Category**: Gradient Boosted Decision Tree ensemble.
* **Specific Implementation**: `LightGBM` with histogram-based leaf-wise tree growth, `scale_pos_weight` (or custom focal loss) tuned to the ~18% churn rate, native categorical feature support (subscription type, contract duration, payment method, complaint category), and native NaN handling for the ~8% missing values. Trained in Azure ML, tracked in MLflow, registered in the MLflow Model Registry, exported for serving via KServe on AKS.
* **Why Recommended**:
  * **Business fit and data suitability**: Matches the taxonomy's primary recommendation for "Large Structured Dataset (>1M rows)" combined with "Imbalanced Class Distribution (Churn ~18%)." Handles the full 240-feature, 18M-row dataset efficiently on CPU, well inside the limited-GPU and $600K budget constraints.
  * **Performance vs. latency compliance**: Histogram binning and leaf-wise growth give fast training (hours, not days, even at this scale) and sub-millisecond-per-record inference, comfortably inside the <500 ms real-time CRM SLA and the 5,000-predictions/second throughput requirement; daily batch scoring of 18M customers and weekly retraining are both operationally cheap.
  * **Explainability and production readiness**: TreeSHAP gives exact, fast per-customer feature attributions (the "primary churn drivers" the Customer Success team needs), and LightGBM is a mature, widely deployed library with first-class support in Azure ML, MLflow, and ONNX export paths for KServe serving.

### Rank 2 (Alternative): XGBoost
* **Model Category**: Gradient Boosted Decision Tree ensemble.
* **Why Alternative**:
  * **When to switch / add**: If categorical-heavy segments (e.g., high-cardinality device or plan codes) or the regularization behavior of XGBoost's level-wise growth yields materially better validation AUC/recall on specific customer cohorts, or if the team wants a champion/challenger pair for robustness and drift-detection cross-checks. XGBoost's broader enterprise tooling footprint (including well-trodden `scale_pos_weight` and monotonic-constraint support, useful for enforcing business-sensible directionality such as "more support tickets never decreases risk") makes it a low-risk second model.
  * **Key trade-off vs Rank 1**: Training time is typically somewhat longer than LightGBM at this row/feature count due to level-wise (vs. leaf-wise) tree growth; accuracy is usually statistically indistinguishable from LightGBM on this class of problem, so the choice between them is primarily an operational/tooling decision rather than an accuracy one.

### Rank 3 (Baseline): Logistic Regression with Target/WoE Encoding
* **Model Category**: Generalized Linear Model (regularized logistic regression).
* **Specific Implementation**: Elastic-Net logistic regression over cleaned, imputed, target/WoE-encoded and standardized features, with `class_weight='balanced'` for the 18% imbalance.
* **Purpose**: Establishes the minimum acceptable accuracy floor, validates the end-to-end feature pipeline before investing in tree-ensemble tuning, and gives the business a fully transparent, coefficient-level fallback model that satisfies explainability and regulatory scrutiny (e.g., GDPR-related "right to explanation" questions) even if the primary model is ever challenged.

*Also evaluated and not ranked*: **Random Forest** — competitive accuracy but materially slower inference and larger model artifacts than LightGBM/XGBoost at 18M rows / 240 features with no corresponding accuracy gain. **CatBoost** — strong native categorical handling, viable future alternative if categorical cardinality grows, but no Azure/KServe tooling advantage over LightGBM today. **Neural Networks (MLP / TabNet)** — rejected per Section 6 (limited GPU, no accuracy edge on this tabular profile, weaker native explainability).

---

## 8. Algorithm Comparison Table

| Evaluation Dimension | Rank 3 Baseline (Logistic Regression) | Rank 1 Recommended (LightGBM) | Rank 2 Alternative (XGBoost) |
| :--- | :--- | :--- | :--- |
| **Business Fit** | Medium (transparent, but misses non-linear interactions) | High (matches scale, imbalance, and explainability needs) | High (near-equivalent to LightGBM) |
| **Data Suitability** | Medium (needs careful encoding/scaling) | High (native categorical + missing-value handling) | High (native categorical + missing-value handling) |
| **Expected Accuracy** | ROC-AUC ~0.78–0.82 | ROC-AUC ~0.90–0.93* | ROC-AUC ~0.90–0.93* |
| **Interpretability** | Native (coefficients) | High (TreeSHAP) | High (TreeSHAP) |
| **Scalability** | High | High (handles 18M rows / 240 features efficiently) | High (slightly higher compute per tree) |
| **Training Time** | Fast | Fast (leaf-wise histogram growth) | Moderate (level-wise growth) |
| **Inference Latency** | <10 ms | <50 ms (well inside 500 ms SLA) | <50 ms (well inside 500 ms SLA) |
| **Computational Cost** | $ | $ (CPU-only) | $ (CPU-only, slightly higher than LightGBM) |
| **Hyperparameter Complexity** | Low | Medium (tree depth, leaves, learning rate, regularization) | Medium (similar to LightGBM) |
| **Production Readiness** | High | High (mature Azure ML / MLflow / KServe support) | High (mature Azure ML / MLflow / KServe support) |

\* Indicative ranges based on comparable enterprise churn-prediction deployments on similarly-sized tabular datasets; must be validated against this provider's actual historical data during Phase 5/6 (Model Selection / Training).

---

## 9. Feature Engineering Recommendations

1. **Missing Value Handling**: Rely on LightGBM/XGBoost's native NaN routing for the ~8% missing values in the primary model; for the logistic-regression baseline, use median imputation for numerics and a dedicated "Missing" category for categoricals, with a `was_missing` indicator flag where missingness itself may be informative (e.g., no CSAT score because the customer never contacted support).
2. **Encoding**: Target/Frequency/WoE encoding for high-cardinality fields (device model, plan code, complaint category); low-cardinality fields (contract duration, payment method) can use native categorical handling in LightGBM or one-hot encoding for the linear baseline.
3. **Scaling & Normalization**: Not required for GBDTs; apply RobustScaler/Yeo-Johnson to billing and usage amounts for the logistic-regression baseline to blunt the stated billing-amount outliers.
4. **Feature Selection**: SHAP-based pruning after an initial full-feature LightGBM run to cut the ~240 raw features down to the subset that materially drives predictive power, reducing both training cost and model-governance review burden; drop near-constant and highly correlated (|ρ| > 0.95) features.
5. **Feature Creation (highest-leverage step)**: Tenure buckets; contract-renewal proximity (days to contract end); billing trend (3/6-month rolling delta in monthly bill, discount changes, missed/late payments); usage trend (rolling change in voice/data/SMS usage, sudden drop-offs); support signal (ticket count and recency, unresolved tickets, CSAT trend); digital engagement (login frequency trend, app session duration, feature adoption rate, days-since-last-login); marketing responsiveness (campaign/offer acceptance rate, email engagement, loyalty-program participation). Trend/delta features (this month vs. trailing average) are typically the strongest churn predictors in telecom and should be prioritized over raw point-in-time values.
6. **Outlier Handling**: Winsorize or cap extreme billing amounts for the linear baseline; leave as-is for tree models, which split on thresholds and are naturally robust to outlier magnitude.
7. **Class Balancing**: `scale_pos_weight` (LightGBM/XGBoost) or `class_weight='balanced'` (logistic regression) tuned to the observed ~18% churn rate; avoid SMOTE-style synthetic oversampling at this row count and imbalance ratio, where it adds training cost without a demonstrated accuracy benefit over weighted loss. Select the final decision threshold via the PR curve rather than the default 0.5 cutoff.
8. **Data Augmentation**: Not applicable — tabular churn data at this scale does not benefit from synthetic augmentation techniques designed for vision/audio/text.
9. **Domain-Specific Processing**: Strict **temporal feature construction** — every rolling/trend feature must be computed using only data available as of the scoring date, to avoid leaking post-outcome information (e.g., a "cancellation requested" flag must never enter the feature set). Exclude call-transcript free text from the core tabular model; treat it as an optional Phase-2 enrichment (e.g., sentiment/complaint-intent classification feeding in as a derived numeric feature) rather than a dependency for the initial model.

---

## 10. Evaluation Metrics

* **Primary Optimization Metric**: **ROC-AUC** (target ≥ 0.90, as specified), used for model selection and comparison because it is threshold-independent and robust to the moderate 18% imbalance.
  * *Metric definition caveat*: The stated **Precision ≥ 85% and Recall ≥ 80% simultaneously** are both high and, depending on the achieved score distribution, may sit on different points of the same PR curve — pushing one up typically pulls the other down. This trade-off, and the actual business cost of a false positive (an unnecessary retention offer) versus a false negative (a lost customer), should be revisited with stakeholders in Phase 1/8 so the operating threshold is chosen deliberately (e.g., via expected-value/cost-weighted threshold selection) rather than assumed achievable by default.
* **Secondary Metrics**: PR-AUC (more informative than ROC-AUC under imbalance for operating-point selection), F1-Score, Accuracy, Log-Loss (for probability calibration quality, important since Marketing will act on the score, not just the label), and **Precision@K / Recall@K** at the campaign-budget-sized top-K customers, which is often the more actionable metric for a retention team with a fixed number of outbound offers per cycle.
* **Cross-Validation Strategy**: **Temporal (time-based) splits** — train on earlier cohorts, validate/test on later cohorts — to respect the 90-day forward-looking label definition and avoid leaking future behavior into training; **Stratified K-Fold** within each temporal window to manage the 18% class imbalance during hyperparameter search.
* **Hyperparameter Tuning Framework**: **Optuna**, optimizing ROC-AUC/PR-AUC on the temporal validation set, with a hard constraint that inference latency on the candidate model must stay under 500 ms (reject trials that don't meet the production SLA on a representative CRM-call benchmark).

---

## 11. Production Architecture & MLOps

* **Inference Mode**: Hybrid — real-time synchronous API for CRM profile lookups (<500 ms) and daily batch scoring across all 18M customers for campaign targeting.
* **Training Mode**: Offline, with weekly scheduled retraining (per the stated Technical KPI) on a rolling historical window.
* **Feature Store**: **Feast** (as specified), serving the same engineered features (tenure, billing trend, usage trend, support signal, digital engagement, campaign responsiveness) consistently to both the batch scoring job and the real-time API, eliminating train/serve skew.
* **Model Registry**: **MLflow Model Registry** (as specified), versioning the LightGBM model artifact together with its feature schema, SHAP background dataset, and calibration threshold for audit and rollback.
* **Experiment Tracking**: **MLflow** (as specified), tracking every Optuna trial's hyperparameters, ROC-AUC/PR-AUC, latency benchmark, and SHAP summary.
* **Model Serving**: **KServe on AKS** (as specified), serving the LightGBM model (ONNX-exported where beneficial for latency) behind the CRM-facing real-time endpoint, with the same artifact used by the daily batch-scoring job.
* **CI/CD Pipeline**: **GitHub Actions** (as specified) — unit tests on feature-engineering code, data-schema validation, model-quality gates (minimum ROC-AUC/Recall thresholds before promotion), latency load tests, then promotion through MLflow stages (Staging → Production).
* **Monitoring & Drift Detection**: **Prometheus + Grafana + Azure Monitor** (as specified) for latency, throughput, and error-rate dashboards; **PSI / KS-test** on feature distributions and on the predicted-score distribution to catch data/concept drift between the weekly retrains; alerting on the <3% performance-degradation KPI.
* **Deployment Strategy**: **Shadow mode** first (score in parallel with the current rule-based process, no CRM exposure), then **canary** rollout by customer segment or region, with automatic rollback on latency or quality-gate regressions, before full production cutover.
* **Retraining Strategy**: **Scheduled weekly** (per the stated KPI), supplemented by **drift-triggered** retraining if PSI on key features or the score distribution exceeds threshold between cycles.

---

## 12. Risks and Mitigation

| Risk | Likelihood | Impact | Mitigation Strategy |
| :--- | :--- | :--- | :--- |
| **Feature leakage** (e.g., a cancellation-flow flag or post-outcome field entering training) | Medium | High | Strict temporal splits; pipeline-scoped feature construction that only uses data available as of the scoring date; feature-provenance review in Phase 4. |
| **Data drift / concept drift** (seasonal usage shifts, new subscription products, pricing changes) | High | Medium | Weekly scheduled retraining; PSI/KS-test monitoring with drift-triggered retraining; per-segment models if new products diverge sharply from historical patterns. |
| **Precision/Recall targets in tension** (85% precision and 80% recall simultaneously may not both be achievable at one threshold) | Medium | Medium | PR-curve-based threshold selection tied to the actual cost of false positives vs. false negatives; revisit targets with stakeholders if the achieved curve cannot meet both simultaneously. |
| **Class imbalance miscalibration** (score not well-calibrated as a true probability, misleading Marketing's campaign sizing) | Medium | Medium | Monitor Log-Loss/calibration curves in addition to ROC-AUC; consider isotonic/Platt calibration on top of the raw model score. |
| **Duplicate / inconsistent CRM records** inflating or deflating customer-level feature aggregates | Medium | Medium | Deduplication and identity-resolution step in data preparation (Phase 3); data-quality checks in CI. |
| **GDPR / privacy compliance** on 18M customer records with sensitive demographic and billing data | Medium | High | Data minimization and masking for sensitive fields; role-based access control; encryption at rest/in transit; audit logging; explicit lawful basis and explainability (SHAP) to support any "right to explanation" request. |
| **Over-reliance on automation eroding Customer Success judgment** (false positives causing unnecessary retention offers; false negatives losing customers silently) | Medium | Medium | Present risk score with top SHAP drivers rather than a bare label; keep a human-in-the-loop for the actual retention action; track false-positive cost (offer budget) alongside recall. |
| **Model degradation beyond the 3% KPI threshold between retraining cycles** | Medium | Medium | Automated performance-degradation alerting in Grafana; fallback to the previous MLflow-registered model version via canary rollback. |

---

## 13. Implementation Roadmap

| Phase | Activities | Duration |
| :--- | :--- | :--- |
| **1. Business Understanding** | Stakeholder alignment on KPI definitions; agree the Precision/Recall threshold trade-off and false-positive/false-negative cost weighting. | 2 weeks |
| **2. Data Collection** | Source identification and data contracts across CRM, billing, usage, support, digital, and marketing systems; ingestion pipeline into Azure Data Lake. | 3 weeks |
| **3. Data Preparation** | Deduplication, identity resolution, schema validation, missing-value audit, leakage review. | 3 weeks |
| **4. Feature Engineering** | Trend/delta feature construction (billing, usage, support, digital engagement), encoding strategy, Feast feature-store integration. | 4 weeks |
| **5. Model Selection** | Baseline (logistic regression), LightGBM and XGBoost candidate evaluation on temporal validation splits. | 2 weeks |
| **6. Training** | Full-scale LightGBM/XGBoost training on 18M-customer dataset; temporal cross-validation. | 2 weeks |
| **7. Hyperparameter Tuning** | Optuna optimization under the <500 ms latency constraint. | 2 weeks |
| **8. Evaluation** | ROC-AUC/PR-AUC validation, PR-curve threshold selection, SHAP explainability review with Customer Success, bias/fairness audit. | 2 weeks |
| **9. Deployment** | KServe/AKS serving setup, GitHub Actions CI/CD, shadow mode, canary rollout. | 4 weeks |
| **10. Monitoring** | Prometheus/Grafana dashboards, PSI/KS drift detection, alerting on degradation KPI. | 2 weeks (parallel with 9) |
| **11. Continuous Improvement** | Weekly retraining automation, drift-triggered retrains, feedback loop from Customer Success intervention outcomes. | Ongoing |

---

## 14. Final Recommendation

Deploy a **LightGBM gradient-boosted decision tree classifier** trained on the ~240 structured CRM, billing, usage, support, digital, and marketing features already available, with class weighting for the 18% churn rate and TreeSHAP explanations attached to every prediction. Serve it via KServe on AKS for the <500 ms real-time CRM lookup and via the same artifact for daily batch scoring of the full 18M-customer base, backed by Feast, MLflow, and the existing GitHub Actions CI/CD pipeline. Benchmark against an XGBoost challenger and a transparent logistic-regression baseline. This approach directly targets the <14% churn goal while meeting the explainability, latency, and Azure-native MLOps requirements the business has already committed to.

---

## 15. Confidence Level

* **Confidence**: **High**
* **Reasoning**: This is a well-specified, fully-labeled, large-scale structured-data classification problem — the exact profile gradient-boosted decision trees are proven to handle best in production. The target technology stack (Azure ML, Feast, MLflow, KServe, Prometheus/Grafana, GitHub Actions) is already standardized by the organization, removing platform-selection uncertainty. Confidence is held at "High" rather than higher only because of (1) the unresolved tension between the simultaneous Precision ≥ 85% / Recall ≥ 80% targets, which needs a stakeholder decision on threshold/cost trade-offs, and (2) the need to validate the indicative ROC-AUC range against the provider's actual historical data once training begins.
* **Key Assumptions**:
  * The five years of historical churn labels are accurate and consistently defined (cancellation or 90+ consecutive days inactive) across the full customer base.
  * No post-outcome fields (e.g., cancellation-request flags) are present in the feature set as currently joined; a leakage audit will confirm this in Phase 3.
  * The ~240 features are already joinable to a single customer-level table at the required historical granularity (monthly) without major additional engineering beyond what is described in Section 9.
  * Call-transcript text is treated as an optional future enrichment, not a Phase-1 dependency.
  * The business is willing to select a single operating threshold that balances Precision and Recall based on actual retention-offer cost, rather than requiring both targets to be hit simultaneously at the same cutoff.
