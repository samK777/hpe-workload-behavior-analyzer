# Project overview

## Goal

Study how workloads affect system telemetry, identify unusual observations, use telemetry evidence to investigate likely diagnostic patterns, and prototype safe remediation selection.

## Workflow

1. **Workload generation and collection:** scripts generate CPU, memory, disk, network, stress, bursty, GPU, and normal workload conditions. The collector records system and process telemetry.
2. **Preprocessing and features:** the model-ready dataset has 42,923 rows and 122 columns, with a run-aware 34,195 / 8,728 split. It is built from 19 base telemetry variables, 34 temporal/behavior features, and scaled variants.
3. **Classification experiments:** a short report compares Random Forest feature sets and scaling choices. LightGBM, XGBoost and Random Forest are then compared on the same folds.
4. **Anomaly detection:** separate experiments include distance-based K-Means thresholds, cluster-size K-Means, Ward dendrogram scoring, hierarchical clustering with Isolation Forest, and final V3.3 PCA + HDBSCAN scoring.
5. **RCA:** V3.3 outputs compare anomalies with matched non-anomalous cohorts and report feature deviations and provisional candidates. These are diagnostic associations, not validated causal findings.
6. **Optimization:** proposal and prototype materials cover recommendation selection, bounded parameters, deterministic validation, and controlled evaluation. The handoff records simulated optimizer outputs and a bounded synthetic memory resource-use trial, not service recovery.

## Current status

| Area | Status in this repository |
|---|---|
| Collection scripts and merged telemetry | Available; described in `data/README.md`. |
| Preprocessing and feature engineering | Processed datasets, reports and the shared scripts are in `src/preprocessing/`. |
| Classification | Random Forest code and the three-model comparison available; XGBoost and LightGBM code not in the repository. |
| Anomaly detection | Code, reports and outputs for seven methods available. |
| RCA | V3.3 attribution and cohort outputs available; causal validation is not established. |
| Optimization | Configuration search, safety rules and one bounded trial available; the backend applies fixes to its own test containers. |
| Backend | Available in `backend/`, with an API guide for a frontend. |
| Frontend and RAG | Not started in this repository. |

See the [architecture](architecture.md), [contribution map](team-contributions.md), and [timeline](progress-log.md).
