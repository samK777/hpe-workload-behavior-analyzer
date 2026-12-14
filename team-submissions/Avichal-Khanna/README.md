# Avichal Khanna

Anomaly detection by probability (GMM), learned action selection (optimisation Member 1), and the XGBoost classifier.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Windows runs for the shared dataset | [`src/collection/`](../../src/collection/) (shared) | completed |
| 3. Classification | XGBoost classifier | [team comparison](../../docs/classification/evidence/Team_Approach_Comparison.pdf) | completed, report only |
| 4. Anomaly detection | Gaussian Mixture Model | [code](../../src/anomaly_detection/gmm/), [report](../../docs/anomaly-detection/evidence/gmm-report.pdf), [settings](../../docs/anomaly-detection/gmm/), [tables](../../results/anomaly-detection/gmm/) | completed, code rebuilt from the report |
| 4. Anomaly detection | Isolation Forest, COPOD, ECOD, Autoencoder, One-Class SVM, LOF and PCA compared | [team comparison](../../docs/classification/evidence/Team_Approach_Comparison.pdf) | completed, report only |
| 6. Optimisation | Member 1: learned actions | [code](../../src/optimization/learned_actions/member1_rl_bandits.py), [tuning](../../src/optimization/learned_actions/tune_hyperparameters.py), [report](../../docs/optimization/evidence/member1-rl-bandits-report.pdf), [18 actions](../../src/optimization/safe_remediation/member1_recommended_actions.csv) | simulated |
| 6. Optimisation | Optimiser page: BO vs GA vs random search comparison on the selected case, and trials drawn live while a search runs | [page](../../frontend/src/pages/Optimiser.tsx), [hooks](../../frontend/src/api/hooks.ts), [test](../../backend/tests/test_api.py) | completed |

## How it works
- **GMM:** describes the data as a blend of bell-shaped clouds over 47 scaled features and flags the 10% least likely rows. The number of clouds is chosen by BIC. Unlike a dendrogram, it can score a new reading straight away.
- **Member 1:** learners choose from a menu of 36 pre-approved settings (how tightly to cap the stressed resources, priority, workers) plus "do nothing and escalate", and learn from simulated outcomes. Bandits (epsilon-greedy, UCB1, Thompson sampling) try an entry and favour the better ones; contextual bandits (LinUCB, linear Thompson) also use the stress on CPU, memory, disk and network; Q-learning starts from a mild setting and learns which small change to make next. They are tested one problem at a time, as one shared agent over 1,800 incidents, and on a problem type never seen in training. Learner settings were tuned on separate seeds. Each final recommendation comes from a shared LinUCB agent trained on 3,600 incidents.
- **Stress as a stand-in label:** used to compare detectors when no true labels exist. The dendrogram and Isolation Forest are scored the same way.

## Results
- GMM: ROC-AUC 0.760 on average over nine samples of 2,000 rows (0.805 on the main one), ahead of COPOD on 7 of 9.
- Member 1: after 100 trials per problem, regret (lower is better) is 0.046 for epsilon-greedy, 0.062 for UCB1, 0.075 for Thompson sampling and 0.107 for Q-learning, against 0.126 for the formula rule and 0.178 for Member 2's Bayesian optimisation. The menu does most of the work (best single entry in hindsight: 0.038), and the two members search different spaces, so this does not show that bandits beat Bayesian optimisation in general. The order holds with doubled noise and with collateral-heavy weights.
- Member 1 safety: 11 of 18 recommendations pass the safety rules as proposed, 3 pass with a safer alternative and 4 need a different action.
- XGBoost: about 61% accuracy on its held-out test and 51.0% on the team's shared folds.

## In the final system
The backend shows GMM in `/diagnose` and offers Member 1's actions as fixes, after the safety rules check them.

## Limits
- The original GMM script and logs are not in this repository. The rebuilt GMM gives close nine-sample averages (0.752), but its main sample differs.
- Member 1's full trial log is not committed; the script writes it again (`--full-log` for all 20 seeds). The 18-action table in `safe_remediation/` was rebuilt by Samriddhi from the script and matches the report.
- GMM was run on samples, not the full dataset.

## Run it again
```bash
python src/anomaly_detection/gmm/gmm_anomaly_detection.py --data data/processed/ALL_MERGED_PREPROCESSED_V3.csv --split-col split --out results_rerun

# Member 1 (add --quick for a short run). PYTHONPATH lets it import Member 2's simulator.
PYTHONPATH=src/optimization/config_optimizer python src/optimization/learned_actions/member1_rl_bandits.py --recommended src/optimization/safe_remediation/member2_recommended_settings.csv --member2-log results/optimization/member2_trial_log.csv --out results_rerun
```
On Windows PowerShell, set the path first: `$env:PYTHONPATH = "src/optimization/config_optimizer"`, then run the same `python ...` line.
