"""
Isolation Forest on its own on ALL_MERGED_PREPROCESSED_V3.csv, checked across folds that keep whole runs together.
"""
from pathlib import Path

import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.ensemble import IsolationForest
from sklearn.model_selection import GroupKFold
import numpy as np
# ============================================
# 1. LOAD DATASET
# ============================================

df = pd.read_csv(
    Path(__file__).resolve().parents[3] / "data/processed/ALL_MERGED_PREPROCESSED_V3.csv",
    low_memory=False
)

print("Dataset shape:", df.shape)


# ============================================
# 2. SELECT FEATURES
# ============================================

# Use already-scaled numerical telemetry features
feature_cols = [
    col for col in df.columns
    if col.endswith("_scaled")
    and col not in [
        "elapsed_seconds_scaled",
        "intensity_encoded_scaled"
    ]
]

print("\nNumber of selected features:", len(feature_cols))

print("\nSelected features:")
for col in feature_cols:
    print(col)


# ============================================
# 3. CREATE FEATURE MATRIX
# ============================================

X = df[feature_cols].copy()

print("\nFeature matrix shape:", X.shape)

print("\nMissing values in selected features:")
print(X.isnull().sum().sum())

# Handle missing values
# Group 3-Fold Cross-Validation
groups = df["run_id"]

group_kfold = GroupKFold(n_splits=3)

fold_results = []

for fold, (train_idx, val_idx) in enumerate(
    group_kfold.split(X, groups=groups),
    start=1
):
    print(f"\n========== Fold {fold} ==========")

    X_train = X.iloc[train_idx]
    X_val = X.iloc[val_idx]

    # Impute using training data only
    imputer = SimpleImputer(strategy="median")

    X_train_imputed = imputer.fit_transform(X_train)
    X_val_imputed = imputer.transform(X_val)

    # Isolation Forest
    model = IsolationForest(
        n_estimators=500,
        contamination=0.01,
        random_state=42,
        n_jobs=-1
    )

    model.fit(X_train_imputed)

    # Predict anomalies
    predictions = model.predict(X_val_imputed)

    # Isolation Forest:
    #  1  = normal
    # -1  = anomaly
    anomaly_count = np.sum(predictions == -1)
    anomaly_rate = anomaly_count / len(predictions)

    print("Training samples:", len(train_idx))
    print("Validation samples:", len(val_idx))
    print("Anomalies detected:", anomaly_count)
    print("Anomaly rate:", round(anomaly_rate * 100, 2), "%")

    fold_results.append(anomaly_rate)

print("\n========== Final Results ==========")

for i, rate in enumerate(fold_results, start=1):
    print(f"Fold {i} anomaly rate: {rate * 100:.2f}%")

print(
    "Mean anomaly rate:",
    round(np.mean(fold_results) * 100, 2),
    "%"
)
# ==========================================
# Analyze anomalies by workload
# ==========================================
# ==========================================
# Analyze anomalies by workload
# ==========================================

print("\n========== Anomalies by Workload ==========")

# Train final Isolation Forest on complete dataset
imputer = SimpleImputer(strategy="median")
X_imputed = imputer.fit_transform(X)

final_model = IsolationForest(
    n_estimators=500,
    contamination=0.01,
    random_state=42,
    n_jobs=-1
)

final_model.fit(X_imputed)

# Get predictions and anomaly scores
predictions = final_model.predict(X_imputed)
anomaly_scores = final_model.decision_function(X_imputed)

# Create results separately
results = pd.DataFrame({
    "anomaly": predictions,
    "anomaly_score": anomaly_scores
})

# Add readable label
results["anomaly_label"] = results["anomaly"].map({
    1: "Normal",
    -1: "Anomaly"
})

# Combine with original dataset
df_results = pd.concat(
    [df.reset_index(drop=True), results],
    axis=1
)

# ==========================================
# Workload summary
# ==========================================

workload_summary = (
    df_results
    .groupby("workload_type")["anomaly"]
    .agg(
        total_samples="count",
        anomalies=lambda x: (x == -1).sum()
    )
)

workload_summary["anomaly_rate_%"] = (
    workload_summary["anomalies"]
    / workload_summary["total_samples"]
    * 100
)

print(workload_summary.sort_values(
    "anomaly_rate_%",
    ascending=False
))

# ==========================================
# Top 20 most anomalous samples
# ==========================================

print("\n========== Top 20 Most Anomalous Samples ==========")

top_anomalies = (
    df_results[df_results["anomaly"] == -1]
    .sort_values("anomaly_score")
    .head(20)
)

print(
    top_anomalies[
        [
            "run_id",
            "workload_type",
            "timestamp",
            "cpu_percent",
            "memory_percent",
            "disk_read_mbps",
            "disk_write_mbps",
            "network_rx_mbps",
            "network_tx_mbps",
            "gpu_percent",
            "anomaly_score"
        ]
    ].to_string(index=False)
)
# ==========================================
# Anomaly analysis by run
# ==========================================

print("\n========== Anomalies by Run ==========")

run_summary = (
    df_results
    .groupby(["run_id", "workload_type"])
    .agg(
        total_samples=("anomaly", "count"),
        anomalies=("anomaly", lambda x: (x == -1).sum())
    )
    .reset_index()
)

run_summary["anomaly_rate_%"] = (
    run_summary["anomalies"]
    / run_summary["total_samples"]
    * 100
)

# Keep only runs that contain at least one anomaly
anomalous_runs = (
    run_summary[run_summary["anomalies"] > 0]
    .sort_values(
        "anomaly_rate_%",
        ascending=False
    )
)

print("Total runs:", run_summary.shape[0])
print("Runs containing anomalies:", anomalous_runs.shape[0])

print("\nTop 20 anomalous runs:")

print(
    anomalous_runs.head(20).to_string(index=False)
)