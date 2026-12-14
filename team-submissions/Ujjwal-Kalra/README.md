# Ujjwal Kalra

The Random Forest classifier, anomaly detection by dendrogram, configuration search (optimisation Member 2), live monitoring, the Windows fault model, and the backend that joins everyone's work.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Mac and Windows runs for the shared dataset | [`src/collection/`](../../src/collection/) (shared) | completed |
| 3. Classification | Random Forest and the grouped-fold check | [code](../../src/classification/), [report](../../docs/classification/evidence/Random_Forest_Workload_Report.pdf) | completed |
| 4. Anomaly detection | Dendrogram; Isolation Forest, COPOD and ECOD | [dendrogram](../../src/anomaly_detection/dendrogram/), [others](../../src/anomaly_detection/isolation_forest_copod/), [report](../../docs/anomaly-detection/evidence/dendrogram-report.pdf) | completed |
| 5. Root cause | Fault-injection demo | [code](../../src/incident_detection/) | prototype |
| 6. Optimisation | Member 2: configuration search | [code](../../src/optimization/config_optimizer/), [report](../../docs/optimization/evidence/member2-config-optimization-report.pdf), [trials](../../results/optimization/member2_trial_log.csv) | simulated |
| 7. Monitoring | Live Grafana dashboard | [code and demo run](../../src/monitoring/) | completed |
| Service | Backend that runs all six people's work as one service | [code](../../backend/), [endpoints](../../backend/API.md) | completed |
| Service | Labelled fault test, and the Windows model trained on it | [test](../../backend/eval/fault_test.py), [model](../../backend/app/services/windows_model.py), [recordings](../../backend/data/fault_test/) | completed |
| Service | Questions in plain words: language model and answers | [language model](../../backend/app/services/language.py), [answers](../../backend/app/services/assistant.py) | completed |
| Service | Learning from real fixes | [code](../../backend/app/services/learning.py) | completed |
| Service | One-step start on Windows and Mac, and the automatic checks | [start](../../start.py), [checks](../../.github/workflows/) | completed |

## How it works
- **Random Forest:** 300 trees on 54 scaled features. Whole runs are kept out of training, because a random split lets the model see every test run.
- **Dendrogram:** rows are merged step by step, and the 10% that join a large group last are anomalies.
- **Member 2:** Bayesian optimisation and a genetic algorithm search six settings for the fastest, cheapest recovery.
- **Fault test:** one command puts known loads on a laptop and records the readings with the right answer, so a model can be checked against the truth.
- **Windows model:** a Random Forest trained on those recordings. It looks at the difference from the laptop's own usual level, so a laptop that always sits at 80% memory is not called a memory problem.
- **Backend:** diagnoses, explains, picks a fix, passes it through the safety rules, applies it to a test container, measures again and undoes it if it does not help.
- **Questions:** a small model trained for this project works out what is meant in English, Hindi or Hinglish. An online AI (Groq) words the answer but decides nothing.
- **Learning:** when several safe fixes suit a problem, the gentlest one that has worked on this computer takes over.

## Results
- Random Forest: 56.7% accuracy on the team's shared folds, the highest of the three classifiers (LightGBM 52.5%, XGBoost 51.0%).
- Dendrogram: 885 of 8,728 rows flagged, ROC-AUC 0.783 against the stress stand-in.
- Member 2: Bayesian optimisation recovers 78.1% of simulated cases; a simple formula does better, at 82.6%. 13 of 18 recommendations pass the safety rules.
- Windows model: on three laptops, each scored by a model that never saw it, 97% of fault time caught, 8% of quiet time flagged and 93% of faults named correctly.
- Language model: 91% of 141 sentences kept out of training understood correctly.

## In the final system
The Windows model makes the diagnosis on Windows; Random Forest and Isolation Forest make it on Mac and Linux. Member 2's settings and search are used for fixes, next to Member 1's actions.

## Limits
- Optimiser results are simulated.
- The fault demo detected all three faults but named only one correctly.
- Random Forest confuses normal with light versions of other loads.
- The Windows model's settings were chosen on the same three laptops, so a new one may score lower. It cannot name GPU load.
- Fixes are measured on test containers, not on real services.

## Run it again
```bash
python src/classification/train_classifiers_stratgroupkfold.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv

# the whole application
python start.py
```
