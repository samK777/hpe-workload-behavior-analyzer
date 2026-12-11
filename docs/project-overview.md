# Project overview

## Goal

Study how workloads affect system telemetry, identify unusual observations, use telemetry evidence to investigate likely diagnostic patterns, and prototype safe remediation selection.

## Evidence-backed workflow

1. **Workload generation and collection:** scripts generate CPU, memory, disk, network, stress, bursty, GPU, and normal workload conditions. The collector records system and process telemetry.
2. **Preprocessing and features:** the supplied model-ready dataset has 42,923 rows and 122 columns, with a run-aware 34,195 / 8,728 split. The submitted documentation describes 19 base telemetry variables, 34 temporal/behavior features, and scaled variants. See the data and feature reports for differing feature sets used by different experiments.
3. **Classification experiments:** a short report compares Random Forest feature sets and scaling choices. Its tables contain a pair of top-30 results that need source-level reconciliation before one is selected as the headline figure.
4. **Anomaly detection:** separate experiments include distance-based K-Means thresholds, cluster-size K-Means, Ward dendrogram scoring, hierarchical clustering with Isolation Forest, and final V3.3 PCA + HDBSCAN scoring.
5. **RCA:** V3.3 outputs compare anomalies with matched non-anomalous cohorts and report feature deviations and provisional candidates. These are diagnostic associations, not validated causal findings.
6. **Optimization:** proposal and prototype materials cover recommendation selection, bounded parameters, deterministic validation, and controlled evaluation. The handoff records simulated optimizer outputs and a bounded synthetic memory resource-use trial, not service recovery.

## Current status

| Area | Status in this repository |
|---|---|
| Collection scripts and merged telemetry | Available; data provenance and sharing scope documented in `data/README.md`. |
| Preprocessing and feature engineering | Processed datasets and reports available; a unified reusable preprocessing package is not yet supplied. |
| Classification | Reported comparisons available; source run details/results require reconciliation. |
| Anomaly detection | Multiple reports and selected source scripts available; some method scripts remain missing. |
| RCA | V3.3 attribution and cohort outputs available; causal validation is not established. |
| Optimization | Proposal, prototype, simulation reviews, and one bounded resource-use trial available; no production execution or recovery claim. |
| Frontend/backend and RAG | Discussed as future work; no implementation evidence supplied. |

See the [architecture](architecture.md), [contribution map](team-contributions.md), and [progress log](progress-log.md).
