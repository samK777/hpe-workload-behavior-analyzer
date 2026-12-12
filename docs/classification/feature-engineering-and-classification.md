# Feature engineering and workload classification evidence

The supplied short report and weekly summary describe a run-aware train/test split of 34,195 / 8,728 records from `ALL_MERGED_PREPROCESSED_V3.csv` (42,923 × 122). They report 19 base telemetry variables, 34 temporal/behavioral features, and 54 scaled variants. The reports compare Random Forest pipelines and scaling/feature-selection choices.

## Reported comparisons

| Experiment as written in the report | Features | Accuracy | Weighted F1 |
|---|---:|---:|---:|
| Random Forest, base telemetry | 19 | 61.31% | 0.634 |
| Random Forest, plus temporal features | 53 | 68.58% | 0.697 |
| Random Forest, selected top features | 30 | 70.27% | 0.714 |
| Random Forest importance, best tested k | 30 | 70.47% | 0.709 |

The last two rows conflict as a headline result. Preserve both as separate reported rows until the original notebook/script and run outputs establish whether these were different experiments or a report inconsistency. These figures are report claims: their original script was not supplied.

## Three classifiers
Arshita built LightGBM, Avichal XGBoost and Ujjwal Random Forest. All three were then run on the same folds (`StratifiedGroupKFold(3)`, whole runs kept together):

| Split | LightGBM | XGBoost | Random Forest | Test rows whose run is also in training |
|---|---:|---:|---:|---:|
| Random 80/20 | 99.85% | 99.74% | 99.66% | 100% |
| Random 3-fold | 99.79% | 99.69% | 99.57% | 100% |
| Whole runs kept together | 52.49% | 50.97% | 56.73% | 0% |

The near-perfect scores come from repeated runs, not from the models, so only the last row counts. Each person's own setup and scores are in [`evidence/Team_Approach_Comparison.pdf`](evidence/Team_Approach_Comparison.pdf).

| Script in `src/classification/` | What it does |
|---|---|
| `train_classifiers_stratgroupkfold.py` | the benchmark above |
| `train_classifiers_groupkfold.py` | the same with plain GroupKFold |
| `diagnose_inflated_accuracy.py` | the comparison of splits |
| `replicate_avichal_gpu_test.py` | filling missing GPU values with -999 or 0: a difference of 0.005, within noise |

```bash
python src/classification/train_classifiers_stratgroupkfold.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv
```

The reports emphasize run-aware splits, excluding workload labels and run identifiers from predictors, and fitting imputers/scalers on training data only. They also report StandardScaler as the best tested scale-sensitive baseline; tree-based Random Forest does not need scaled duplicates.
