# Code notes

`gmm_anomaly_detection.py` is a **reconstruction from the report**, not the original script (which was not available).
- Run on the real dataset, its nine-sample averages are close to the report (GMM 0.752 against 0.760, Isolation Forest 0.833 against 0.836, COPOD 0.720 in both). The seed-42 sample differs (0.577 against 0.805), which Avichal still has to confirm.
- Column names are assumptions (`workload_type`, `machine`, `intensity`, `*_scaled` features). Fix the CONFIG block or pass `--features-file` if the CSV differs. The script warns if it does not find 47 features.
- `build_report.py` (PDF generator) is **pending evidence** and was not reconstructed.

## Run
```bash
pip install -r ../../requirements.txt
python gmm_anomaly_detection.py --data ../../../data/processed/ALL_MERGED_PREPROCESSED_V3.csv --split-col split --out results_rerun
# or: --train TRAIN.csv --test TEST.csv
# add --quick for the main seed-42 draw only
```
Outputs go to `results_rerun/` (per-draw AUCs, flag rates, components, BIC, covariance and K sweeps). Compare against `results/anomaly-detection/gmm/*.csv`. If numbers differ, report the differences rather than editing the results.
