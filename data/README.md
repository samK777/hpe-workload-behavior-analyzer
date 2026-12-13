# Data

The repository contains the original merged system and process telemetry under this directory. The filenames are `merged_system_metrics.csv` and `merged_process_metrics.csv`. The process table includes process IDs and names.

- `runs/mac-run-EXPPROD-MAC-20260905-153033/` — one complete collection run from a Mac (28 runs, 5,600 samples).

## Processed data

- `processed/ALL_MERGED_PREPROCESSED_V3.csv` — 42,923 observations × 122 columns, 8 workload classes, 216 workload runs, 85 workload IDs, and a run-aware 34,195 / 8,728 split.

The V3 dataset includes scaled features, workload/split metadata, and engineered temporal columns. GPU missingness reflects machine/workload availability. Different experiments select different subsets and may impute or transform them differently; consult each method report.

## Version and use

V3.3 HDBSCAN consumes the preprocessed V3 dataset and applies its own robust scaling, clipping, family balancing, missingness indicators, PCA, HDBSCAN, and score thresholds. RCA outputs are based on a labeled V3.3 dataset stated as 42,923 × 126 in the RCA README. The processed V3 file and the raw merged files should not be treated as interchangeable.

See `docs/evidence/data-collection-feature-engineering.pdf` and `docs/anomaly-detection/evidence/` for original reports; see `results/anomaly-detection/` and `results/root-cause-analysis/` for delivered output tables.

