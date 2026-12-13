"""
Ward hierarchical clustering and Isolation Forest on a 2,000-row sample of ALL_MERGED_PREPROCESSED_V3.csv, compared row by row.
"""
from pathlib import Path

import pandas as pd
import numpy as np

from sklearn.impute import SimpleImputer
from sklearn.ensemble import IsolationForest
from sklearn.cluster import AgglomerativeClustering
from sklearn.metrics import silhouette_score


# ==========================================
# 1. LOAD DATA
# ==========================================

df = pd.read_csv(
    Path(__file__).resolve().parents[3] / "data/processed/ALL_MERGED_PREPROCESSED_V3.csv",
    low_memory=False
)

print("Dataset shape:", df.shape)


# ==========================================
# 2. SELECT FEATURES
# ==========================================

feature_cols = [
    col for col in df.columns
    if col.endswith("_scaled")
    and col not in [
        "elapsed_seconds_scaled",
        "intensity_encoded_scaled"
    ]
]

X = df[feature_cols].copy()

print("Number of features:", len(feature_cols))


# ==========================================
# 3. HANDLE MISSING VALUES
# ==========================================

imputer = SimpleImputer(strategy="median")

X_imputed = imputer.fit_transform(X)

print("Missing values handled.")


# ==========================================
# 4. TAKE SAME REPRESENTATIVE SAMPLE
# ==========================================

sample_size = 2000

random_state = np.random.RandomState(42)

sample_indices = random_state.choice(
    len(X_imputed),
    size=sample_size,
    replace=False
)

X_sample = X_imputed[sample_indices]

print(
    "Representative sample size:",
    len(X_sample)
)


# ==========================================
# 5. ISOLATION FOREST ON SAMPLE
# ==========================================

print("\n========== Isolation Forest ==========")

isolation_forest = IsolationForest(
    n_estimators=500,
    contamination=0.01,
    random_state=42,
    n_jobs=-1
)

if_predictions = isolation_forest.fit_predict(
    X_sample
)

if_anomaly_mask = if_predictions == -1
if_normal_mask = if_predictions == 1

print(
    "Isolation Forest normal:",
    if_normal_mask.sum()
)

print(
    "Isolation Forest anomalies:",
    if_anomaly_mask.sum()
)

print(
    "Isolation Forest anomaly rate:",
    round(
        if_anomaly_mask.mean() * 100,
        2
    ),
    "%"
)


# ==========================================
# 6. HIERARCHICAL CLUSTERING
# ==========================================

print("\n========== Hierarchical Clustering ==========")

cluster_range = [2, 3, 4]

silhouette_results = {}

for k in cluster_range:

    print(f"Testing {k} clusters...")

    clustering = AgglomerativeClustering(
        n_clusters=k,
        linkage="ward"
    )

    labels = clustering.fit_predict(
        X_sample
    )

    score = silhouette_score(
        X_sample,
        labels
    )

    silhouette_results[k] = score

    print(
        f"Clusters: {k} | "
        f"Silhouette Score: {score:.4f}"
    )


# ==========================================
# 7. BEST NUMBER OF CLUSTERS
# ==========================================

best_k = max(
    silhouette_results,
    key=silhouette_results.get
)

print("\n========== Best Clustering ==========")

print(
    "Best number of clusters:",
    best_k
)

print(
    "Best silhouette score:",
    round(
        silhouette_results[best_k],
        4
    )
)


# ==========================================
# 8. FINAL HIERARCHICAL CLUSTERING
# ==========================================

final_clustering = AgglomerativeClustering(
    n_clusters=best_k,
    linkage="ward"
)

cluster_labels = final_clustering.fit_predict(
    X_sample
)


# ==========================================
# 9. CLUSTER SIZE
# ==========================================

print("\n========== Cluster Sizes ==========")

unique, counts = np.unique(
    cluster_labels,
    return_counts=True
)

for cluster, count in zip(
    unique,
    counts
):

    print(
        f"Cluster {cluster}: "
        f"{count} observations "
        f"({count / len(cluster_labels) * 100:.2f}%)"
    )


# ==========================================
# 10. IDENTIFY ISOLATED HIERARCHICAL CLUSTER
# ==========================================

smallest_cluster = unique[
    np.argmin(counts)
]

hierarchical_isolated_mask = (
    cluster_labels == smallest_cluster
)

hierarchical_isolated_indices = np.where(
    hierarchical_isolated_mask
)[0]

print(
    "\n========== Isolated Hierarchical Cluster =========="
)

print(
    "Isolated cluster:",
    smallest_cluster
)

print(
    "Isolated observations:",
    len(hierarchical_isolated_indices)
)

print(
    "Sample positions:",
    hierarchical_isolated_indices
)


# ==========================================
# 11. COMPARE BOTH METHODS
# ==========================================

print(
    "\n========== Hierarchical + Isolation Forest =========="
)

both_detected = (
    hierarchical_isolated_mask
    & if_anomaly_mask
)

hierarchical_only = (
    hierarchical_isolated_mask
    & if_normal_mask
)

if_only = (
    (~hierarchical_isolated_mask)
    & if_anomaly_mask
)

print(
    "Detected by BOTH methods:",
    both_detected.sum()
)

print(
    "Detected only by Hierarchical Clustering:",
    hierarchical_only.sum()
)

print(
    "Detected only by Isolation Forest:",
    if_only.sum()
)


# ==========================================
# 12. OVERLAP PERCENTAGE
# ==========================================

if hierarchical_isolated_mask.sum() > 0:

    overlap_percentage = (
        both_detected.sum()
        / hierarchical_isolated_mask.sum()
    ) * 100

else:

    overlap_percentage = 0


print(
    "Hierarchical anomaly overlap with "
    "Isolation Forest:",
    round(overlap_percentage, 2),
    "%"
)


# ==========================================
# 13. WORKLOAD DISTRIBUTION
# ==========================================

sample_workloads = (
    df.iloc[sample_indices]["workload_type"]
    .reset_index(drop=True)
)

cluster_workload = pd.crosstab(
    cluster_labels,
    sample_workloads
)

print(
    "\n========== Workload Distribution =========="
)

print(cluster_workload)


# ==========================================
# 14. ISOLATED CLUSTER WORKLOADS
# ==========================================

isolated_workloads = sample_workloads[
    hierarchical_isolated_mask
]

print(
    "\n========== Isolated Cluster Workloads =========="
)

print(
    isolated_workloads.value_counts()
)


# ==========================================
# 15. FINAL SUMMARY
# ==========================================

print(
    "\n========== FINAL SUMMARY =========="
)

print(
    "Dataset observations:",
    len(df)
)

print(
    "Sample observations:",
    len(X_sample)
)

print(
    "Isolation Forest anomalies:",
    if_anomaly_mask.sum()
)

print(
    "Hierarchical isolated observations:",
    hierarchical_isolated_mask.sum()
)

print(
    "Detected by both:",
    both_detected.sum()
)

print(
    "Best hierarchical clusters:",
    best_k
)

print(
    "Best silhouette score:",
    round(
        silhouette_results[best_k],
        4
    )
)
print("\n========== THE 3 ISOLATED OBSERVATIONS ==========")

isolated_original_indices = sample_indices[
    hierarchical_isolated_mask
]

columns_to_show = [
    "run_id",
    "workload_type",
    "timestamp",
    "cpu_percent",
    "memory_percent",
    "memory_used_mb",
    "memory_available_mb",
    "swap_percent",
    "disk_read_mbps",
    "disk_write_mbps",
    "network_rx_mbps",
    "network_tx_mbps"
]

columns_to_show = [
    col for col in columns_to_show
    if col in df.columns
]

isolated_rows = df.iloc[
    isolated_original_indices
][columns_to_show]

print(isolated_rows.to_string(index=True))
print("\n========== MEMORY-INTENSIVE VALIDATION ==========")

memory_df = df[
    df["workload_type"] == "memory_intensive"
].copy()

print(
    "Total memory-intensive observations:",
    len(memory_df)
)

memory_columns = [
    "memory_percent",
    "memory_used_mb",
    "memory_available_mb",
    "swap_percent"
]

memory_columns = [
    col for col in memory_columns
    if col in memory_df.columns
]

print("\nMemory-intensive statistics:")
print(
    memory_df[memory_columns].describe()
)


print("\n========== ISOLATED vs MEMORY-INTENSIVE ==========")

isolated_memory = df.iloc[
    isolated_original_indices
][memory_columns]

print("\nThree isolated observations:")
print(
    isolated_memory.to_string()
)

print("\nPercentile position within memory-intensive workload:")

for col in memory_columns:

    values = memory_df[col].dropna()

    for value in isolated_memory[col]:

        percentile = (
            (values <= value).sum()
            / len(values)
            * 100
        )

        print(
            f"{col}: {value:.2f} "
            f"-> {percentile:.2f} percentile"
        )