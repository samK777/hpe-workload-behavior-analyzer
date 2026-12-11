# ==============================================================================
# CLUSTER-SIZE BASED ANOMALY DETECTION PIPELINE
# ==============================================================================
# Methodology:
#   1. Model Optimization: Standard K-Means vs MiniBatch K-Means across multiple K
#   2. Pure Cluster-Size Anomaly Detection: Based strictly on cluster cardinality (CBLOF mass cutoff)
#   3. Zero distance, LOF, density, or Isolation Forest scores used
#   4. Multi-seed ARI stability and ground-truth composition verification
# ==============================================================================

import warnings
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans, MiniBatchKMeans
from sklearn.decomposition import PCA
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    adjusted_rand_score,
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

# ==============================================================================
# 1. CONFIGURATION
# ==============================================================================
FILE_PATH = "ALL_MERGED_PREPROCESSED_V3.csv"
RANDOM_STATE = 42
N_PCA_COMPONENTS = 15
K_VALUES = [8, 15, 20, 25, 30]
EVALUATION_SAMPLE_SIZE = 10000
BATCH_SIZE = 2048

# Standard CBLOF boundary parameters:
# Large clusters account for top 97% of observations; remaining <= 3% are micro/anomalous clusters.
LARGE_CLUSTER_CUMULATIVE_MASS = 0.97
MAX_ANOMALY_RATE_LIMIT = 0.05

print("=" * 75)
print("1. LOADING AND PREPARING DATASET")
print("=" * 75)

df = pd.read_csv(FILE_PATH, low_memory=False)
print(f"Total Rows: {len(df):,}")
print(f"Total Columns: {df.shape[1]:,}")

# Feature Selection: Use all behavioral scaled columns; exclude metadata/intensity
scaled_features = [col for col in df.columns if col.endswith("_scaled")]
EXCLUDED_FEATURES = ["intensity_encoded_scaled"]
feature_cols = [col for col in scaled_features if col not in EXCLUDED_FEATURES]

# Filter zero-variance columns if any exist
constant_features = [
    col for col in feature_cols if df[col].nunique(dropna=False) <= 1
]
feature_cols = [col for col in feature_cols if col not in constant_features]
print(f"Active Behavioral Features Selected: {len(feature_cols)}")

# Missing sensor imputation & standardization
X = (
    df[feature_cols]
    .copy()
    .apply(pd.to_numeric, errors="coerce")
    .replace([np.inf, -np.inf], np.nan)
)
imputer = SimpleImputer(strategy="median")
X_imputed = imputer.fit_transform(X)

scaler = StandardScaler()
X_scaled = scaler.fit_transform(X_imputed)

# PCA Projection
n_components = min(N_PCA_COMPONENTS, X_scaled.shape[1], X_scaled.shape[0] - 1)
pca = PCA(n_components=n_components, random_state=RANDOM_STATE)
X_cluster = pca.fit_transform(X_scaled)
variance_retained = pca.explained_variance_ratio_.sum()
print(
    f"PCA Dimensions: {n_components} | Variance Retained: {variance_retained * 100:.2f}%"
)

# Representative sub-sample for grid-search
sample_size = min(EVALUATION_SAMPLE_SIZE, len(X_cluster))
rng = np.random.RandomState(RANDOM_STATE)
sample_indices = rng.choice(len(X_cluster), size=sample_size, replace=False)
X_sample = X_cluster[sample_indices]

# ==============================================================================
# 2. CLUSTERING MODEL BENCHMARKING
# ==============================================================================
print("\n" + "=" * 75)
print("2. BENCHMARKING CLUSTERING METHODS (K-Means vs MiniBatch K-Means)")
print("=" * 75)

results = []

for k in K_VALUES:
    # Standard K-Means
    km = KMeans(
        n_clusters=k, n_init=10, max_iter=300, random_state=RANDOM_STATE
    )
    labels_km = km.fit_predict(X_sample)
    results.append({
        "method": "KMeans",
        "k": k,
        "silhouette": silhouette_score(X_sample, labels_km),
        "calinski_harabasz": calinski_harabasz_score(X_sample, labels_km),
        "davies_bouldin": davies_bouldin_score(X_sample, labels_km),
    })

    # MiniBatch K-Means
    mbk = MiniBatchKMeans(
        n_clusters=k,
        batch_size=BATCH_SIZE,
        n_init=5,
        max_iter=100,
        random_state=RANDOM_STATE,
    )
    labels_mbk = mbk.fit_predict(X_sample)
    results.append({
        "method": "MiniBatchKMeans",
        "k": k,
        "silhouette": silhouette_score(X_sample, labels_mbk),
        "calinski_harabasz": calinski_harabasz_score(X_sample, labels_mbk),
        "davies_bouldin": davies_bouldin_score(X_sample, labels_mbk),
    })

results_df = pd.DataFrame(results)

# Normalized composite quality score (50% Silhouette, 30% CH, 20% DB)
sil_min, sil_max = (
    results_df["silhouette"].min(),
    results_df["silhouette"].max(),
)
results_df["sil_norm"] = (results_df["silhouette"] - sil_min) / (
    sil_max - sil_min + 1e-12
)

ch_min, ch_max = (
    results_df["calinski_harabasz"].min(),
    results_df["calinski_harabasz"].max(),
)
results_df["ch_norm"] = (results_df["calinski_harabasz"] - ch_min) / (
    ch_max - ch_min + 1e-12
)

db_min, db_max = (
    results_df["davies_bouldin"].min(),
    results_df["davies_bouldin"].max(),
)
results_df["db_norm"] = (db_max - results_df["davies_bouldin"]) / (
    db_max - db_min + 1e-12
)

results_df["overall_score"] = (
    0.50 * results_df["sil_norm"]
    + 0.30 * results_df["ch_norm"]
    + 0.20 * results_df["db_norm"]
)

best_row = results_df.loc[results_df["overall_score"].idxmax()]
BEST_METHOD = best_row["method"]
BEST_K = int(best_row["k"])

print(
    results_df[[
        "method",
        "k",
        "silhouette",
        "calinski_harabasz",
        "davies_bouldin",
        "overall_score",
    ]]
    .sort_values("overall_score", ascending=False)
    .to_string(index=False)
)
print(
    f"\n--> Best Selected Model: {BEST_METHOD} (K={BEST_K}) with Overall Score = {best_row['overall_score']:.5f}"
)

# ==============================================================================
# 3. FIT SELECTED OPTIMAL MODEL ON FULL DATASET
# ==============================================================================
print("\n" + "=" * 75)
print(f"3. FITTING FINAL {BEST_METHOD} (K={BEST_K}) ON ENTIRE DATASET")
print("=" * 75)

if BEST_METHOD == "KMeans":
    final_model = KMeans(
        n_clusters=BEST_K, n_init=20, max_iter=300, random_state=RANDOM_STATE
    )
else:
    final_model = MiniBatchKMeans(
        n_clusters=BEST_K,
        batch_size=BATCH_SIZE,
        n_init=10,
        max_iter=150,
        random_state=RANDOM_STATE,
    )

final_labels = final_model.fit_predict(X_cluster)
cluster_sizes = (
    pd.Series(final_labels).value_counts().sort_values(ascending=False)
)

# ==============================================================================
# 4. PURE CLUSTER-SIZE ANOMALY DETECTION (CBLOF Mass Cutoff)
# ==============================================================================
print("\n" + "=" * 75)
print("4. PURE CLUSTER-SIZE ANOMALY DETECTION EXECUTION")
print("=" * 75)

# Calculate cumulative observation share
cum_proportions = (cluster_sizes / len(df)).cumsum()

# Large clusters cover the top 97% of observations; small clusters form the tail
large_clusters = cluster_sizes[
    cum_proportions.shift(fill_value=0) < LARGE_CLUSTER_CUMULATIVE_MASS
].index.tolist()
anomaly_clusters = [
    cid for cid in cluster_sizes.index if cid not in large_clusters
]

# Cluster size cutoff threshold
size_threshold = int(cluster_sizes[anomaly_clusters].max())

# Binary anomaly mask purely from cluster membership
anomaly_mask = np.isin(final_labels, anomaly_clusters)

# Fallback safety validation
anomaly_rate = (anomaly_mask.sum() / len(df)) * 100
if anomaly_rate > (MAX_ANOMALY_RATE_LIMIT * 100):
    strict_cutoff = np.percentile(cluster_sizes.values, 20)
    anomaly_clusters = cluster_sizes[
        cluster_sizes <= strict_cutoff
    ].index.tolist()
    size_threshold = int(strict_cutoff)
    anomaly_mask = np.isin(final_labels, anomaly_clusters)
    anomaly_rate = (anomaly_mask.sum() / len(df)) * 100

anomaly_count = int(anomaly_mask.sum())
normal_count = int((~anomaly_mask).sum())

print(f"Cluster Size Cutoff Threshold: <= {size_threshold} observations")
print(
    f"Number of Micro/Anomaly Clusters: {len(anomaly_clusters)} out of {BEST_K}"
)
print(f"Anomaly Clusters: {sorted(anomaly_clusters)}")
print(f"Anomalous Observations Detected: {anomaly_count:,} ({anomaly_rate:.4f}%)")
print(
    f"Normal Observations Retained   : {normal_count:,} ({100 - anomaly_rate:.4f}%)"
)

# ==============================================================================
# 5. VERIFICATION PROCESS (STABILITY & COMPOSITION)
# ==============================================================================
print("\n" + "=" * 75)
print("5. VERIFICATION PROCESS")
print("=" * 75)

# 1. Cluster Stability Check (Adjusted Rand Index across 5 seeds)
verification_seeds = [10, 20, 30, 40, 50]
stability_scores = []
reference_model = KMeans(
    n_clusters=BEST_K, n_init=10, max_iter=300, random_state=RANDOM_STATE
)
reference_labels = reference_model.fit_predict(X_sample)

for seed in verification_seeds:
    v_model = KMeans(
        n_clusters=BEST_K, n_init=10, max_iter=300, random_state=seed
    )
    v_labels = v_model.fit_predict(X_sample)
    stability_scores.append(adjusted_rand_score(reference_labels, v_labels))

mean_stability = np.mean(stability_scores)
print(
    f"Mean Cluster Stability ARI: {mean_stability:.4f} across seeds {verification_seeds}"
)

# 2. Workload Ground-Truth Verification
output_df = df.copy()
output_df["cluster_id"] = final_labels
output_df["cluster_size"] = [int(cluster_sizes[cid]) for cid in final_labels]
output_df["cluster_size_anomaly"] = anomaly_mask.astype(int)

if "workload_type" in df.columns:
    print("\nVerification - Distribution Across Workload Types:")
    crosstab_res = pd.crosstab(
        output_df["workload_type"],
        output_df["cluster_size_anomaly"],
        margins=True,
    )
    crosstab_res.columns = ["Normal", "Anomaly", "Total"]
    crosstab_res["Anomaly_Rate_%"] = (
        (crosstab_res["Anomaly"] / crosstab_res["Total"]) * 100
    ).round(2)
    print(crosstab_res.to_string())

# ==============================================================================
# 6. EXPORTING STRUCTURED OUTPUTS
# ==============================================================================
output_df.to_csv("cluster_size_anomaly_output.csv", index=False)
results_df.to_csv("clustering_method_comparison.csv", index=False)

# Cluster Summary
summary_records = []
for cid, sz in cluster_sizes.items():
    summary_records.append({
        "cluster_id": cid,
        "cluster_size": sz,
        "cluster_percentage": round((sz / len(df)) * 100, 4),
        "cluster_size_anomaly": int(cid in anomaly_clusters),
    })
cluster_summary_df = pd.DataFrame(summary_records).sort_values("cluster_id")
cluster_summary_df.to_csv("cluster_summary.csv", index=False)

# Final Metrics Report Summary
report_summary = pd.DataFrame({
    "Metric": [
        "Dataset rows",
        "Original features",
        "Clustering features",
        "PCA components",
        "PCA variance retained (%)",
        "Selected clustering method",
        "Selected number of clusters (K)",
        "Silhouette score",
        "Calinski-Harabasz score",
        "Davies-Bouldin score",
        "Cluster-size threshold",
        "Number of anomaly clusters",
        "Anomalous observations",
        "Normal observations",
        "Anomaly detection rate (%)",
        "Mean stability ARI",
    ],
    "Value": [
        len(df),
        df.shape[1],
        len(feature_cols),
        n_components,
        round(variance_retained * 100, 4),
        BEST_METHOD,
        BEST_K,
        round(best_row["silhouette"], 5),
        round(best_row["calinski_harabasz"], 3),
        round(best_row["davies_bouldin"], 5),
        size_threshold,
        len(anomaly_clusters),
        anomaly_count,
        normal_count,
        round(anomaly_rate, 4),
        round(mean_stability, 4),
    ],
})
report_summary.to_csv("anomaly_detection_report_summary.csv", index=False)

print("\n" + "=" * 75)
print("EXECUTION COMPLETED & ARTIFACTS SAVED:")
print("1. cluster_size_anomaly_output.csv")
print("2. cluster_summary.csv")
print("3. clustering_method_comparison.csv")
print("4. anomaly_detection_report_summary.csv")
print("=" * 75)