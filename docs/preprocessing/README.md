# Preprocessing and features

Joint work of the whole team; every later stage reads its output. It turns the merged file into `ALL_MERGED_PREPROCESSED_V3.csv`: 42,923 rows, 28 → 122 columns, 34 engineered features, 216 runs.

| Script in `src/preprocessing/` | What it does |
|---|---|
| `preprocess.py` | type and range checks; GPU left empty where there is none (`has_gpu`), never filled with 0; intensity encoded 0–2; train/test split that keeps whole runs together; rolling mean, spread, change and range features, scaled with training data only |
| `add_mechanism_column.py` | adds how each workload creates load (`generator_mechanism`) and which GPU method was used (`gpu_path`) |
| `generate_preprocessing_methods_pdf.py` | makes [`Preprocessing_and_Feature_Methods.pdf`](Preprocessing_and_Feature_Methods.pdf), which explains every step |

```bash
python src/preprocessing/preprocess.py ALL_MERGED_FINAL.csv ALL_MERGED_PREPROCESSED_V3.csv
```

A longer description of the records, features and workloads is in [`data-collection-and-features.pdf`](data-collection-and-features.pdf).
