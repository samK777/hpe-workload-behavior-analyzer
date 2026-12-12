# Ujjwal Kalra

The Random Forest classifier, anomaly detection by dendrogram, configuration search (optimisation Member 2), live monitoring, and the backend that joins everyone's work.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Mac and Windows runs for the shared dataset | [`src/collection/`](../../src/collection/) (shared) | completed |
| 3. Classification | Random Forest and the grouped-fold check | [code](../../src/classification/), [report](../../docs/classification/evidence/Random_Forest_Workload_Report.pdf) | completed |
| 4. Anomaly detection | Dendrogram; Isolation Forest, COPOD and ECOD | [dendrogram](../../src/anomaly_detection/dendrogram/), [others](../../src/anomaly_detection/isolation_forest_copod/), [report](../../docs/anomaly-detection/evidence/dendrogram-report.pdf) | completed |
| 5. Root cause | Fault-injection demo | [code](../../src/incident_detection/) | prototype |
| 6. Optimisation | Member 2: configuration search | [code](../../src/optimization/config_optimizer/), [report](../../docs/optimization/evidence/member2-config-optimization-report.pdf), [trials](../../results/optimization/member2_trial_log.csv) | simulated |
| 7. Monitoring | Live Grafana dashboard | [code and demo run](../../src/monitoring/) | completed |
| Service | Backend | [`backend/`](../../backend/) | completed |

## How it works
- **Random Forest:** 300 trees on 54 scaled features. Whole runs are kept out of training, because a random split lets the model see every test run.
- **Dendrogram:** rows are merged step by step, and the 10% that join a large group last are anomalies.
- **Member 2:** Bayesian optimisation and a genetic algorithm search six settings for the fastest, cheapest recovery.

## Results
- Random Forest: 56.7% accuracy on the team's shared folds.
- Dendrogram: 885 of 8,728 rows flagged, ROC-AUC 0.783 against the stress stand-in.
- Member 2: Bayesian optimisation recovers 78.1% of simulated cases; a simple formula does better, at 82.6%. 13 of 18 recommendations pass the safety rules.

## In the final system
The backend uses Random Forest and Isolation Forest to diagnose, and Member 2's search for fixes.

## Limits
- Optimiser results are simulated.
- The fault demo detected all three faults but named only one correctly.
- Random Forest confuses normal with light versions of other loads.

## Run it again
```bash
python src/classification/train_classifiers_stratgroupkfold.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv
```
