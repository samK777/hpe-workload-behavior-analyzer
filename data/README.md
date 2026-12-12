# Data inventory and provenance

The repository contains the original merged system and process telemetry under this directory. The filenames are `merged_system_metrics.csv` and `merged_process_metrics.csv` (not under a `raw/` subfolder). The process table includes process IDs/names; review sharing permissions before adding further process-level data.

- `runs/mac-run-EXPPROD-MAC-20260905-153033/` — one complete collection run from a Mac (28 runs, 5,600 samples).

## Processed data added from the team workspace

- `processed/merged_data_model_ready.csv` — model-ready merged system dataset (24 columns in the supplied file).
- `processed/ALL_MERGED_PREPROCESSED_V3.csv` — 42,923 observations × 122 columns, 8 workload classes, 216 workload runs, 85 workload IDs, and a run-aware 34,195 / 8,728 split, as documented in the supplied data report.

The V3 dataset includes scaled features, workload/split metadata, and engineered temporal columns. GPU missingness reflects machine/workload availability in the supplied documentation. Different experiments select different subsets and may impute or transform them differently; consult each method report.

## Version and use

V3.3 HDBSCAN consumes the preprocessed V3 dataset and applies its own robust scaling, clipping, family balancing, missingness indicators, PCA, HDBSCAN, and score thresholds. RCA outputs are based on a labeled V3.3 dataset stated as 42,923 × 126 in the RCA README; that full labeled input was not included in this upload. The processed V3 file and the raw merged files should not be treated as interchangeable.

See `docs/evidence/data-collection-feature-engineering.pdf` and `docs/anomaly-detection/evidence/` for original reports; see `results/anomaly-detection/` and `results/root-cause-analysis/` for delivered output tables.

Only approved project data belongs here. Do not add chat exports, personal media, environment folders, credentials, or new host/process identifiers without review. For future datasets, record filename, origin, date, schema, row count, transformation, and experiment links here.
