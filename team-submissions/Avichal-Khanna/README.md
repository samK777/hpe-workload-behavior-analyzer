# Avichal Khanna

Anomaly detection by probability (GMM), learned action selection (optimisation Member 1), and the XGBoost classifier.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Windows runs for the shared dataset | [`src/collection/`](../../src/collection/) (shared) | completed |
| 3. Classification | XGBoost classifier | [team comparison](../../docs/classification/evidence/Team_Approach_Comparison.pdf) | completed, report only |
| 4. Anomaly detection | Gaussian Mixture Model | [code](../../src/anomaly_detection/gmm/), [report](../../docs/anomaly-detection/evidence/gmm-report.pdf), [settings](../../docs/anomaly-detection/gmm/), [tables](../../results/anomaly-detection/gmm/) | completed, code rebuilt from the report |
| 4. Anomaly detection | Isolation Forest, COPOD, ECOD, Autoencoder, One-Class SVM, LOF and PCA compared | [team comparison](../../docs/classification/evidence/Team_Approach_Comparison.pdf) | completed, report only |
| 6. Optimisation | Member 1: learned actions | [18 actions](../../src/optimization/safe_remediation/member1_recommended_actions.csv) | simulated, table rebuilt by Samriddhi |

## How it works
- **GMM:** describes the data as a blend of bell-shaped clouds over 47 scaled features and flags the 10% least likely rows. The number of clouds is chosen by BIC. Unlike a dendrogram, it can score a new reading straight away.
- **Member 1:** a LinUCB contextual bandit learns which of 36 actions, or no action, suits the stress on CPU, memory, disk and network. A Q-learning agent is the comparison. Each recommendation uses 3,600 simulated trials.
- **Stress as a stand-in label:** used to compare detectors when no true labels exist. The dendrogram and Isolation Forest are scored the same way.

## Results
- GMM: ROC-AUC 0.760 on average over nine samples of 2,000 rows (0.805 on the main one), ahead of COPOD on 7 of 9.
- Member 1: 11 of 18 recommendations pass the safety rules as proposed, 3 pass with a safer alternative and 4 need a different action.
- XGBoost: about 61% accuracy on its held-out test and 51.0% on the team's shared folds.

## In the final system
The backend shows GMM in `/diagnose` and offers Member 1's actions as fixes, after the safety rules check them.

## Limits
- The original GMM and Member 1 scripts and logs are not in this repository. The rebuilt GMM gives close nine-sample averages (0.752), but its main sample differs.
- GMM was run on samples, not the full dataset.

## Run it again
```bash
python src/anomaly_detection/gmm/gmm_anomaly_detection.py --data data/processed/ALL_MERGED_PREPROCESSED_V3.csv --split-col split --out results_rerun
```
