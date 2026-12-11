# -*- coding: utf-8 -*-
"""
Preprocessing pipeline for ALL_MERGED_FINAL.csv (HPE workload classification dataset).

Steps:
  1. Load + dtype/range sanity checks
  2. has_gpu flag; keep gpu_percent as NaN for Mac rows (no fabrication)
  3. Separate identifier columns (run_id, experiment_id, workload_id, timestamp)
     from the feature matrix
  4. Encode categoricals: intensity (ordinal), machine (binary/has_gpu)
  5. Group-aware train/test split by run_id (no leakage across time-ordered
     samples within a run)
  6. Report class balance for workload_type
  7. Feature engineering: per-run rolling mean/std, first-difference deltas,
     and rolling range, computed causally (no leakage across runs or across
     the train/test boundary, since every run sits fully on one side)
  8. Scale numeric features (fit on train only)
  9. Save processed artifacts

Usage:
  python preprocess.py ALL_MERGED_FINAL.csv
"""

import sys
import json
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler

PERCENT_COLS = [
    "cpu_percent", "cpu_core_avg", "cpu_core_max", "gpu_percent",
    "memory_percent", "swap_percent", "disk_usage_percent",
]

ID_COLS = ["run_id", "experiment_id", "workload_id", "timestamp"]

# Documentation-only columns: generator_mechanism restates workload_type 1:1
# (no new signal for a model that already sees workload_type/its encoding),
# and gpu_path_assumed is an explicitly labeled ASSUMPTION, not a measured
# fact - neither belongs in the feature/scaling set, both are carried through
# for traceability.
META_ONLY_COLS = ["generator_mechanism", "gpu_path"]

NUMERIC_FEATURE_COLS = [
    "elapsed_seconds", "cpu_percent", "cpu_frequency_mhz", "load_1m",
    "cpu_core_avg", "cpu_core_max", "gpu_percent", "memory_percent",
    "memory_used_mb", "memory_available_mb", "swap_percent", "swap_used_mb",
    "disk_read_mbps", "disk_write_mbps", "disk_usage_percent",
    "network_rx_mbps", "network_tx_mbps", "network_packets_sent",
    "network_packets_recv",
]

INTENSITY_MAP = {"low": 0, "medium": 1, "high": 2}

# Columns to derive rolling mean/std/delta from - the metrics most likely to
# carry a time-domain signal that distinguishes e.g. "bursty" from "normal"
# at the same average load.
ROLLING_METRICS = [
    "cpu_percent", "cpu_core_avg", "cpu_core_max", "gpu_percent",
    "memory_percent", "disk_read_mbps", "disk_write_mbps",
    "network_rx_mbps", "network_tx_mbps", "load_1m",
]
# Subset that also gets a rolling min-max range, to specifically capture
# burst spikes (a workload can average the same as another but spike harder).
RANGE_METRICS = ["cpu_percent", "gpu_percent", "network_rx_mbps", "network_tx_mbps"]
ROLLING_WINDOW = 5  # samples (~2.5s at the default 0.5s collector interval)


def add_rolling_features(df, window=ROLLING_WINDOW):
    """Per-run_id rolling mean/std, first-difference delta, and rolling range.

    Every window/diff is computed within a single run_id (via groupby), so
    nothing bleeds across runs - and since a run sits entirely in train or
    entirely in test (Step 5's GroupShuffleSplit), this can't leak across
    the split either. Rows are already chronological within each run_id
    (verified separately), so no re-sort is needed.
    """
    df = df.copy()
    grouped = df.groupby("run_id", sort=False)
    new_cols = {}

    for col in ROLLING_METRICS:
        has_value = df[col].notna()

        roll = grouped[col].transform(lambda s: s.rolling(window, min_periods=1).mean())
        new_cols[f"{col}_roll_mean_w{window}"] = roll

        roll_std = grouped[col].transform(lambda s: s.rolling(window, min_periods=1).std())
        # a single-sample window has undefined std; treat "no variation observed yet"
        # as 0, a modeling convention - but only where the metric itself was
        # actually measured (has_value); a metric that's structurally absent
        # (gpu_percent on Mac) must stay NaN, not become a fabricated 0
        new_cols[f"{col}_roll_std_w{window}"] = roll_std.fillna(0).where(has_value)

        delta = grouped[col].transform(lambda s: s.diff())
        # first sample of a run has no prior sample to diff against; 0 change
        # is the only non-fabricated convention there - same has_value guard
        # keeps a structurally-absent metric's delta as NaN, not 0
        new_cols[f"{col}_delta"] = delta.fillna(0).where(has_value)

    for col in RANGE_METRICS:
        roll_max = grouped[col].transform(lambda s: s.rolling(window, min_periods=1).max())
        roll_min = grouped[col].transform(lambda s: s.rolling(window, min_periods=1).min())
        new_cols[f"{col}_roll_range_w{window}"] = roll_max - roll_min

    return pd.concat([df, pd.DataFrame(new_cols, index=df.index)], axis=1)


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else "ALL_MERGED_FINAL.csv"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "ALL_MERGED_PREPROCESSED_V2.csv"
    df = pd.read_csv(in_path)
    n_raw = len(df)
    print(f"Loaded {n_raw} rows, {len(df.columns)} columns from {in_path}")

    # --- 1. dtype / range sanity checks ---
    numeric_cols_present = [c for c in NUMERIC_FEATURE_COLS if c in df.columns]
    for c in numeric_cols_present:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    coerced_nan = {}
    for c in numeric_cols_present:
        n_nan = df[c].isna().sum()
        if c != "gpu_percent" and n_nan > 0:
            coerced_nan[c] = int(n_nan)
    if coerced_nan:
        print("WARNING: non-numeric values coerced to NaN:", coerced_nan)
    else:
        print("Dtype check OK: all expected-numeric columns parsed cleanly (gpu_percent NaNs expected for Mac).")

    out_of_range = {}
    for c in PERCENT_COLS:
        if c not in df.columns:
            continue
        bad = df[(df[c].notna()) & ((df[c] < 0) | (df[c] > 100))]
        if len(bad):
            out_of_range[c] = len(bad)
    if out_of_range:
        print("WARNING: out-of-[0,100] percent values found:", out_of_range)
    else:
        print("Range check OK: all percent columns within [0, 100].")

    # verify chronological order within each run before computing rolling features
    df["sample_number"] = pd.to_numeric(df["sample_number"])
    non_monotonic = sum(
        1 for _, g in df.groupby("run_id", sort=False)
        if not g["sample_number"].is_monotonic_increasing
    )
    if non_monotonic:
        print(f"WARNING: {non_monotonic} runs are not chronologically ordered - sorting before rolling features.")
        df = df.sort_values(["run_id", "sample_number"]).reset_index(drop=True)
    else:
        print("Order check OK: all runs are chronologically ordered by sample_number.")

    # --- 2. GPU handling: has_gpu flag, no fabricated gpu_percent ---
    df["has_gpu"] = (df["machine"] == "WIN").astype(int)
    mac_gpu_nonempty = df.loc[df["machine"] == "MAC", "gpu_percent"].notna().sum()
    win_gpu_missing = df.loc[df["machine"] == "WIN", "gpu_percent"].isna().sum()
    print(f"GPU check: Mac rows with a (fabricated) gpu_percent value = {mac_gpu_nonempty} (should be 0); "
          f"Windows rows missing gpu_percent = {win_gpu_missing} (should be 0)")

    # --- 3. identifiers kept aside, not part of feature matrix ---
    id_cols_present = [c for c in ID_COLS if c in df.columns]

    # --- 4. encode categoricals ---
    df["intensity_encoded"] = df["intensity"].map(INTENSITY_MAP)
    unmapped = df["intensity_encoded"].isna().sum()
    if unmapped:
        print(f"WARNING: {unmapped} rows had an intensity value outside {list(INTENSITY_MAP)}")

    label_col = "workload_type"
    labels = sorted(df[label_col].unique())
    label_map = {lab: i for i, lab in enumerate(labels)}
    df["workload_type_encoded"] = df[label_col].map(label_map)

    # --- 5. group-aware split by run_id (whole run goes to one side) ---
    gss = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    train_idx, test_idx = next(gss.split(df, groups=df["run_id"]))
    df["split"] = "train"
    df.loc[test_idx, "split"] = "test"

    train_runs = set(df.loc[train_idx, "run_id"])
    test_runs = set(df.loc[test_idx, "run_id"])
    leak = train_runs & test_runs
    print(f"Split: {len(train_idx)} train rows / {len(test_idx)} test rows "
          f"({len(train_runs)} train runs, {len(test_runs)} test runs, overlap={len(leak)})")

    # --- 6. class balance report ---
    print("\nClass balance (workload_type) - train vs test:")
    balance = pd.crosstab(df[label_col], df["split"])
    print(balance)

    # --- 7. feature engineering: rolling mean/std, delta, rolling range ---
    n_cols_before = len(df.columns)
    df = add_rolling_features(df)
    engineered_cols = [c for c in df.columns if c not in numeric_cols_present
                        and (c.endswith(("_roll_mean_w5", "_roll_std_w5", "_delta", "_roll_range_w5")))]
    print(f"\nFeature engineering: added {len(engineered_cols)} columns "
          f"(rolling mean/std + delta for {len(ROLLING_METRICS)} metrics, "
          f"rolling range for {len(RANGE_METRICS)} metrics), window={ROLLING_WINDOW} samples")
    gpu_engineered = [c for c in engineered_cols if c.startswith("gpu_percent")]
    mac_gpu_eng_nonnull = df.loc[df["machine"] == "MAC", gpu_engineered].notna().any(axis=1).sum()
    print(f"GPU-derived feature check: Mac rows with any non-null gpu_percent-derived feature "
          f"(should be 0) = {mac_gpu_eng_nonnull}")

    # --- 8. feature scaling (fit on train only), numeric + engineered features ---
    feature_cols = numeric_cols_present + engineered_cols + ["intensity_encoded"]
    scaler = StandardScaler()
    train_mask = df["split"] == "train"

    # any column that can contain NaN (gpu_percent itself, and every
    # gpu_percent-derived rolling/delta feature on Mac rows) is scaled
    # separately using only non-NaN train rows, so NaN stays NaN post-scale
    # instead of crashing StandardScaler or getting silently zeroed.
    nan_capable_cols = ["gpu_percent"] + [c for c in engineered_cols if c.startswith("gpu_percent")]
    scale_cols = [c for c in feature_cols if c not in nan_capable_cols]

    scaler.fit(df.loc[train_mask, scale_cols])
    scaled = pd.DataFrame(
        scaler.transform(df[scale_cols]), columns=[f"{c}_scaled" for c in scale_cols], index=df.index
    )

    for col in nan_capable_cols:
        train_vals = df.loc[train_mask, col].dropna()
        mean, std = train_vals.mean(), train_vals.std()
        scaled[f"{col}_scaled"] = (df[col] - mean) / std  # NaN stays NaN

    raw_feature_cols = [c for c in feature_cols if c != "has_gpu"]
    meta_cols_present = [c for c in META_ONLY_COLS if c in df.columns]
    processed = pd.concat(
        [df[id_cols_present + ["sample_number", "repeat_index", "machine", "intensity",
                                label_col, "workload_type_encoded", "has_gpu", "split"]
           + meta_cols_present],
         df[raw_feature_cols],
         scaled],
        axis=1,
    )

    # --- 9. save artifacts ---
    processed.to_csv(out_path, index=False)

    with open("preprocess_metadata.json", "w") as f:
        json.dump({
            "label_map": label_map,
            "intensity_map": INTENSITY_MAP,
            "rolling_window": ROLLING_WINDOW,
            "rolling_metrics": ROLLING_METRICS,
            "range_metrics": RANGE_METRICS,
            "feature_cols_raw": feature_cols,
            "engineered_cols": engineered_cols,
            "gpu_percent_train_mean": None if pd.isna(df.loc[train_mask, "gpu_percent"].mean()) else float(df.loc[train_mask, "gpu_percent"].mean()),
            "gpu_percent_train_std": None if pd.isna(df.loc[train_mask, "gpu_percent"].std()) else float(df.loc[train_mask, "gpu_percent"].std()),
            "n_rows": int(len(processed)),
            "n_train": int(train_mask.sum()),
            "n_test": int((~train_mask).sum()),
        }, f, indent=2)

    print(f"\nSaved: {out_path} ({len(processed)} rows, {len(processed.columns)} cols)")
    print("Saved: preprocess_metadata.json (label map, intensity map, rolling config, scaler stats)")


if __name__ == "__main__":
    main()
