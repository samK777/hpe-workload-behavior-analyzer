# Ujjwal Kalra — team handoff

The HPE Workload Behaviour Analyzer is a team project by Arshita, Ashish, Avichal, Eshita, Samriddhi and Ujjwal. Every stage was a team effort: stages 1–2 were built jointly with shared scripts, and in stages 3–6 each member contributed their own method to a shared goal. This page lists Ujjwal's contributions, with the team context for each stage. Commands run from the repository root.

All scripts read `data/processed/ALL_MERGED_PREPROCESSED_V3.csv` unless stated otherwise. Python packages used: numpy, pandas, scipy, scikit-learn, matplotlib, reportlab, psutil, pyod, xgboost, lightgbm.

| Stage | Team contribution | Ujjwal's contribution | Files | Status |
|---|---|---|---|---|
| 1. Data collection | shared scripts; every member collected data on their own machine | Mac and Windows collection runs | `src/collection/` | completed |
| 2. Preprocessing and feature engineering | shared pipeline built by the team | part of the joint work | `src/preprocessing/` | completed |
| 3. Workload classification | Random Forest (Ujjwal), XGBoost (Avichal), LightGBM (Arshita) | Random Forest and the grouped-fold leakage check | `src/classification/` | completed |
| 4. Anomaly detection | HDBSCAN (Ashish), GMM (Avichal), K-Means distance (Arshita), cluster-size (Eshita), dendrogram (Ujjwal) | dendrogram, plus Isolation Forest/COPOD comparison | `src/anomaly_detection/dendrogram/`, `src/anomaly_detection/isolation_forest_copod/` | completed |
| 5. RCA and remediation | RCA tables and the remediation pipeline | fault-injection and incident-detection demo | `src/incident_detection/` | prototype |
| 6. Optimization | Member 1 action plans (Avichal), Member 2 settings tuning (Ujjwal), Member 3 safe remediation (Samriddhi) | Member 2: Bayesian optimisation and genetic algorithm | `src/optimization/config_optimizer/` | simulated |
| 7. Grafana | dataset dashboards (Eshita), live telemetry dashboard (Ujjwal) | live exporter, dashboard and a measured demo run | `src/monitoring/` | completed |
| 8. Backend | runs every member's method as one service | the service | `backend/` | completed |

---

## 1. Data collection — team work

The final shared collection scripts. Each member ran them on their own Mac or Windows machine, and the seven resulting files were merged into one dataset.

- `hpe_collector.py` — samples system and process metrics with psutil (system every 0.5 s, processes every 5 s); includes the Windows GPU sampler.
- `hpe_workload_generators.py` — generates the 8 workload types at low, medium and high intensity.
- `hpe_run_experiment.py` — runs the full experiment (4 runs per type, 100 s each) and merges the results.
- `hpe_run_gpu_only.py` — re-runs only the GPU workload on Windows.
- `hpe_salvage_merge.py` — rebuilds the merged file from a run manifest if a session is interrupted.
- `merge_eshita_gpu_files.py` — replaces Eshita's old GPU rows with the re-collected ones.
- `merge_all_members_data.py` — merges all seven members' files into `ALL_MERGED_FINAL.csv`; GPU stays empty on Mac rows.

Final fix: in the last version, `stress` at high intensity runs each part at medium, and `cpu_intensive` at high uses 1.0× the cores instead of 1.5×. This stopped the collector missing samples on Windows laptops. Ujjwal's Mac run below was recorded just before this fix; the Windows runs used the fixed version.

`data/runs/mac-run-EXPPROD-MAC-20260905-153033/` holds Ujjwal's Mac collection run from 5 Sep 2026 (28 runs, 5,600 samples):
- `mac_system_metrics_all_runs.csv` — system-level metrics for all 28 runs.
- `run_manifest.csv` — one row per run: workload, intensity, start/end time, sample count.

```bash
python src/collection/hpe_run_experiment.py --runs-per-type 4 --duration 100 --interval 0.5 --process-interval 5
```

## 2. Preprocessing and feature engineering — team work

The shared pipeline the whole team used; every later stage reads its output.

Turns `ALL_MERGED_FINAL.csv` into `ALL_MERGED_PREPROCESSED_V3.csv`: 42,923 rows, 28 → 122 columns, 34 engineered features, 216 runs.

- `preprocess.py` — type and range checks, `has_gpu` flag (GPU left empty, never filled with 0), identifiers kept out of the features, intensity encoded 0–2, a group-aware train/test split by `run_id`, and rolling mean/std/change/range features scaled with train-only statistics.
- `add_mechanism_column.py` — adds `generator_mechanism` (how each workload type creates load) and `gpu_path` (which GPU method was used).
- `docs/preprocessing/Preprocessing_and_Feature_Methods.pdf` — explains every step; made with `generate_preprocessing_methods_pdf.py`.

```bash
python src/preprocessing/preprocess.py ALL_MERGED_FINAL.csv ALL_MERGED_PREPROCESSED_V3.csv
```

## 3. Workload classification

Team stage: Avichal built XGBoost and Arshita built LightGBM. Ujjwal's contribution was the Random Forest model and a leakage check that ran all three models on the same grouped folds.

Model: Random Forest (300 trees, `class_weight="balanced"`) on the 54 scaled features. Missing GPU values are set to -999 at fit time.

Validation: `StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=42)` grouped by `run_id`. Each fold asserts that no run appears on both sides.

Main finding: a random row split inflates accuracy to about 99.6% because every test run also appears in training. With proper grouping, accuracy drops to its real level:

| Split | Random Forest | XGBoost | LightGBM |
|---|---|---|---|
| Random 80/20 | 99.66% | 99.74% | 99.85% |
| StratifiedGroupKFold(3) | **56.73%** | 50.97% | 52.49% |

Random Forest under grouped folds: accuracy 0.567 ± 0.016, macro F1 0.549 ± 0.007, macro ROC-AUC 0.861 ± 0.012. It is the best of the three models on every metric.

- `train_classifiers_stratgroupkfold.py` — main benchmark (RF vs XGBoost vs LightGBM on the same folds).
- `train_classifiers_groupkfold.py` — the same benchmark with plain GroupKFold, as a cross-check.
- `diagnose_inflated_accuracy.py` — the 3-way leakage experiment behind the table above.
- `replicate_avichal_gpu_test.py` — tests the -999 sentinel against Avichal's fillna(0); the difference (0.005) is within fold noise.
- `docs/classification/evidence/Random_Forest_Workload_Report.pdf` — full report; made with `generate_rf_report_pdf.py`.
- `docs/classification/evidence/Team_Approach_Comparison.pdf` — the three team approaches (Ujjwal, Avichal, Arshita) compared on the same data; made with `generate_team_comparison_pdf.py`.

```bash
python src/classification/train_classifiers_stratgroupkfold.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv
```

## 4. Anomaly detection

Team stage: each member built a different detector (see the table above), and the results are compared in `docs/anomaly-detection/`. Ujjwal's contribution was the dendrogram method, plus an Isolation Forest/COPOD comparison on the same rows.

**Dendrogram (Ward hierarchical clustering)** — `dendrogram_anomaly_detection.py`
- Data: test split (8,728 rows), 47 scaled features. GPU columns are left out because they are empty on Mac rows; packet counters are left out because they are running totals since boot.
- Score: the merge height at which a row first joins a cluster of at least 1% of rows (87). The top 10% are flagged (885 rows).
- No labels are used to build the tree. `workload_type == "stress"` is used only afterwards as a stand-in label for ROC-AUC.
- Result: Ward ROC-AUC 0.783. On the same rows, Isolation Forest scores 0.825 and COPOD 0.809. The four linkage types range from 0.755 to 0.786.
- Deterministic: the clustering has no random part, and the comparison detectors use `random_state=42`.
- Report: `docs/anomaly-detection/evidence/dendrogram-report.pdf`.

**Isolation Forest / COPOD / ECOD** — `anomaly_detection_iforest_copod.py`
- The same scope as Avichal's anomaly script, but with the -999 GPU sentinel, scored against the same stress stand-in.

```bash
python src/anomaly_detection/dendrogram/dendrogram_anomaly_detection.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv
```

## 5. RCA and remediation — fault-injection demo (prototype)

Team stage: RCA and the remediation pipeline are shared work. Ujjwal's contribution was this demo, which injects real faults and checks that they are detected and recorded as incidents.

- `faults.py` — injects a real fault as its own process (`cpu_hog`, `memory_leak`, `disk_fill`). Each fault has a hard time limit and cleans up after itself.
- `incident.py` — records a quiet baseline, watches 8 system metrics in a 3 s window, and raises an incident when the largest z-score stays at or above 8 for 3 samples in a row. Each incident is saved as JSON with the top metrics, the suspect processes and a first-guess diagnosis.
- `incidents/` — the three demo incidents from 19 Oct 2026. The host name and unrelated processes are redacted.

| Injected fault | Detected after | First-guess label |
|---|---|---|
| cpu_hog | 7.8 s | cpu_saturation (correct) |
| memory_leak | 26.7 s | heavy_disk_io (wrong) |
| disk_fill | 30.8 s | network_flood (wrong) |

The label is a simple rule on the top metric, meant to be replaced by a trained fault-type model. Detection worked for all three faults; the labelling still needs that model.

```bash
python3 src/incident_detection/incident.py --fault cpu_hog
```

## 6. Optimization — Member 2, configuration tuning (simulated)

Team stage with three roles: Member 1 (Avichal) proposes the action plan, Member 2 (Ujjwal) tunes the action's settings, and Member 3 (Samriddhi) validates and applies them safely. Member 3's adapter reads Member 2's output.

After RCA names the problem and an action is chosen, this finds the action's settings that recover the system fastest at the lowest cost. It compares a fixed rule, a formula rule, random search, Bayesian optimisation (Gaussian process + expected improvement) and a genetic algorithm.

All results are simulated. Each scenario's stress level comes from the V3 dataset, but what a setting does comes from a small simulator in the script. Every output row has `simulated = True`.

- Settings and safe ranges (the same ones Member 3's validator enforces):
  - `cpu_cap`, `mem_cap`, `io_cap`, `net_cap`: 0.10–1.00
  - `workers`: 1–16
  - `priority`: 0–1
- Scenarios: 6 scenarios × 3 severities = 18.
  - cpu_saturation, memory_pressure, disk_io_heavy, network_flood, multi_resource, cpu_bursts
- Main study: 20 seeds × 100 trials per method.
- Robustness checks:
  - noise doubled, 10 seeds
  - collateral-heavy weights, 10 seeds
- Final recommendations: 150 trials.
- Score weights: time 0.30, latency 0.25, resource 0.20, collateral 0.25.
- Recovered means the worst resource stress is below 0.30 within 120 s.
- Results (regret, lower is better):
  - Bayesian optimisation 0.178, genetic algorithm 0.185, random search 0.216.
  - The formula rule scored 0.126, so at this budget a sensible formula beat all three search methods.
  - Recovery rate: cap-to-50% rule 26.5%, Bayesian optimisation 78.1%, formula rule 82.6%.

Files:
- `member2_config_optimizer.py` — the script.
- `docs/optimization/evidence/member2-config-optimization-report.pdf` — the full report.
- `results/optimization/member2_trial_log.csv` — all 108,000 simulated trials, with the settings, safety check, stress before and after, recovered, crashed, rollback, recovery time and score. No trial used a setting outside the safe range.
- The recommended settings are in `src/optimization/safe_remediation/member2_recommended_settings.csv`, where Member 3's adapter reads them.

```bash
python src/optimization/config_optimizer/member2_config_optimizer.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv   # add --quick for a short run
```
