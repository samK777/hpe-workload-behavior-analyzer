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

The team's reproducible benchmark is in `src/classification/` and `evidence/`: with whole runs kept out of training, Random Forest scores 56.7%, LightGBM 52.5% and XGBoost 51.0%.

The reports emphasize run-aware splits, excluding workload labels and run identifiers from predictors, and fitting imputers/scalers on training data only. They also report StandardScaler as the best tested scale-sensitive baseline; tree-based Random Forest does not need scaled duplicates.
