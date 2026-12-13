# -*- coding: utf-8 -*-
"""
K-Means distance anomaly detection on ALL_MERGED_PREPROCESSED_V3.csv.

Groups the training rows into clusters and gives each cluster its own limit: the 95th percentile of distances to its centre.
A row farther from its cluster's centre than that limit is an anomaly. Limits are learned on the train split only.
Output: cluster_distance_anomaly_results.csv
"""

# ================================================================
# DISTANCE-BASED CLUSTER ANOMALY DETECTION
# 9/10 CLUSTERS + CLUSTER-WISE ANOMALY DETECTION
# ================================================================

from pathlib import Path

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score

try:
    from IPython.display import display      # in a notebook
except ImportError:
    display = print


# ================================================================
# 1. LOAD DATASET
# ================================================================

file_path = Path(__file__).resolve().parents[3] / "data/processed/ALL_MERGED_PREPROCESSED_V3.csv"

df = pd.read_csv(file_path)

print("=" * 70)
print("DATASET INFORMATION")
print("=" * 70)

print("Dataset Shape:", df.shape)

print("\nTrain/Test Distribution:")
print(df["split"].value_counts())


# ================================================================
# 2. SELECT SCALED FEATURES
# ================================================================

scaled_features = [
    col for col in df.columns
    if col.endswith("_scaled")
]

print("\nNumber of scaled features:", len(scaled_features))


# ================================================================
# 3. TRAIN / TEST SPLIT
# ================================================================

train_mask = df["split"] == "train"
test_mask = df["split"] == "test"

X_train = df.loc[
    train_mask,
    scaled_features
].copy()

X_test = df.loc[
    test_mask,
    scaled_features
].copy()

print("\nTraining Shape:", X_train.shape)
print("Testing Shape:", X_test.shape)


# ================================================================
# 4. HANDLE MISSING VALUES
# ================================================================

# Calculate medians ONLY from training data
train_medians = X_train.median()

X_train = X_train.fillna(train_medians)
X_test = X_test.fillna(train_medians)

print("\nMissing Values in Training:",
      X_train.isna().sum().sum())

print("Missing Values in Testing:",
      X_test.isna().sum().sum())


# ================================================================
# 5. COMPARE 9 AND 10 CLUSTERS
# ================================================================

print("\n" + "=" * 70)
print("COMPARING 9 AND 10 CLUSTERS")
print("=" * 70)

cluster_comparison = []

for k in [9, 10]:

    print(f"\nRunning K-Means with K = {k}...")

    kmeans_temp = KMeans(
        n_clusters=k,
        random_state=42,
        n_init=10
    )

    labels_temp = kmeans_temp.fit_predict(X_train)

    silhouette = silhouette_score(
        X_train,
        labels_temp
    )

    cluster_comparison.append({
        "Clusters": k,
        "Inertia": kmeans_temp.inertia_,
        "Silhouette Score": silhouette
    })


comparison_df = pd.DataFrame(cluster_comparison)

print("\n9 vs 10 Cluster Comparison:")
display(comparison_df)


# ================================================================
# 6. FINAL NUMBER OF CLUSTERS
# ================================================================

# Change this to 9 if you want exactly 9 clusters
n_clusters = 10

print("\nFinal Number of Clusters:", n_clusters)


# ================================================================
# 7. TRAIN FINAL K-MEANS MODEL
# ================================================================

kmeans = KMeans(
    n_clusters=n_clusters,
    random_state=42,
    n_init=10
)

# IMPORTANT:
# K-Means is fitted ONLY on training data
kmeans.fit(X_train)

print("\nK-Means training completed!")


# ================================================================
# 8. ASSIGN CLUSTERS TO TRAIN AND TEST
# ================================================================

train_clusters = kmeans.predict(X_train)

test_clusters = kmeans.predict(X_test)

# Store cluster numbers in original dataframe
df.loc[
    train_mask,
    "cluster"
] = train_clusters

df.loc[
    test_mask,
    "cluster"
] = test_clusters


# ================================================================
# 9. DISPLAY CLUSTER DISTRIBUTION
# ================================================================

print("\n" + "=" * 70)
print("TRAINING CLUSTER DISTRIBUTION")
print("=" * 70)

print(
    pd.Series(train_clusters)
    .value_counts()
    .sort_index()
)


print("\n" + "=" * 70)
print("TESTING CLUSTER DISTRIBUTION")
print("=" * 70)

print(
    pd.Series(test_clusters)
    .value_counts()
    .sort_index()
)


# ================================================================
# 10. CALCULATE DISTANCES FROM CENTROIDS
# ================================================================

# Distance of every training point from every centroid
train_all_distances = kmeans.transform(X_train)

# Distance of every testing point from every centroid
test_all_distances = kmeans.transform(X_test)


# ================================================================
# 11. GET DISTANCE FROM THE POINT'S OWN CLUSTER CENTROID
# ================================================================

train_distance = np.array([
    train_all_distances[i, train_clusters[i]]
    for i in range(len(train_clusters))
])

test_distance = np.array([
    test_all_distances[i, test_clusters[i]]
    for i in range(len(test_clusters))
])


# Store distance in dataframe
df.loc[
    train_mask,
    "cluster_distance"
] = train_distance

df.loc[
    test_mask,
    "cluster_distance"
] = test_distance


# ================================================================
# 12. CLUSTER-WISE ANOMALY THRESHOLDS
# ================================================================

print("\n" + "=" * 70)
print("CLUSTER-WISE ANOMALY THRESHOLDS")
print("=" * 70)

cluster_thresholds = {}

for cluster in range(n_clusters):

    # Distances of training points belonging to this cluster
    cluster_distances = train_distance[
        train_clusters == cluster
    ]

    # 95th percentile threshold
    threshold = np.percentile(
        cluster_distances,
        95
    )

    cluster_thresholds[cluster] = threshold

    print(
        f"Cluster {cluster:2d} | "
        f"Samples = {len(cluster_distances):5d} | "
        f"Threshold = {threshold:.6f}"
    )


# ================================================================
# 13. TRAINING ANOMALY DETECTION
# ================================================================

train_anomaly = np.zeros(
    len(X_train),
    dtype=int
)

for cluster in range(n_clusters):

    threshold = cluster_thresholds[cluster]

    # Get indices of points belonging to this cluster
    indices = np.where(
        train_clusters == cluster
    )[0]

    # Distance > cluster threshold = anomaly
    train_anomaly[indices] = (
        train_distance[indices] > threshold
    ).astype(int)


# Store training anomaly labels
df.loc[
    train_mask,
    "anomaly"
] = train_anomaly


# ================================================================
# 14. TESTING ANOMALY DETECTION
# ================================================================

test_anomaly = np.zeros(
    len(X_test),
    dtype=int
)

for cluster in range(n_clusters):

    # IMPORTANT:
    # Use threshold learned from TRAINING data
    threshold = cluster_thresholds[cluster]

    # Get test points belonging to this cluster
    indices = np.where(
        test_clusters == cluster
    )[0]

    # Distance > cluster threshold = anomaly
    test_anomaly[indices] = (
        test_distance[indices] > threshold
    ).astype(int)


# Store testing anomaly labels
df.loc[
    test_mask,
    "anomaly"
] = test_anomaly


# ================================================================
# 15. OVERALL TRAINING RESULTS
# ================================================================

print("\n" + "=" * 70)
print("TRAINING ANOMALY RESULTS")
print("=" * 70)

train_total = len(train_anomaly)

train_normal = (
    train_anomaly == 0
).sum()

train_anomalies = (
    train_anomaly == 1
).sum()

train_anomaly_percentage = (
    train_anomalies /
    train_total *
    100
)

print("Total Training Samples :", train_total)
print("Normal Training Samples:", train_normal)
print("Training Anomalies     :", train_anomalies)
print(
    f"Training Anomaly %     : "
    f"{train_anomaly_percentage:.2f}%"
)


# ================================================================
# 16. OVERALL TESTING RESULTS
# ================================================================

print("\n" + "=" * 70)
print("TESTING ANOMALY RESULTS")
print("=" * 70)

test_total = len(test_anomaly)

test_normal = (
    test_anomaly == 0
).sum()

test_anomalies = (
    test_anomaly == 1
).sum()

test_anomaly_percentage = (
    test_anomalies /
    test_total *
    100
)

print("Total Testing Samples :", test_total)
print("Normal Testing Samples:", test_normal)
print("Testing Anomalies     :", test_anomalies)
print(
    f"Testing Anomaly %     : "
    f"{test_anomaly_percentage:.2f}%"
)


# ================================================================
# 17. CLUSTER-WISE RESULTS
# ================================================================

cluster_results = []

for cluster in range(n_clusters):

    train_indices = (
        train_clusters == cluster
    )

    test_indices = (
        test_clusters == cluster
    )

    train_total_cluster = train_indices.sum()
    test_total_cluster = test_indices.sum()

    train_anomalies_cluster = (
        train_anomaly[train_indices] == 1
    ).sum()

    test_anomalies_cluster = (
        test_anomaly[test_indices] == 1
    ).sum()

    cluster_results.append({

        "Cluster": cluster,

        "Train Samples":
            train_total_cluster,

        "Train Anomalies":
            train_anomalies_cluster,

        "Train Anomaly %":
            (
                train_anomalies_cluster /
                train_total_cluster *
                100
                if train_total_cluster > 0
                else 0
            ),

        "Test Samples":
            test_total_cluster,

        "Test Anomalies":
            test_anomalies_cluster,

        "Test Anomaly %":
            (
                test_anomalies_cluster /
                test_total_cluster *
                100
                if test_total_cluster > 0
                else 0
            ),

        "Threshold":
            cluster_thresholds[cluster]
    })


cluster_results = pd.DataFrame(
    cluster_results
)


print("\n" + "=" * 70)
print("CLUSTER-WISE ANOMALY RESULTS")
print("=" * 70)

display(cluster_results)


# ================================================================
# 18. EXTRACT TRAINING ANOMALIES
# ================================================================

train_anomalies_df = df[
    (df["split"] == "train") &
    (df["anomaly"] == 1)
].copy()

train_anomalies_df = train_anomalies_df.sort_values(
    by="cluster_distance",
    ascending=False
)

print("\n" + "=" * 70)
print("TOP 20 TRAINING ANOMALIES")
print("=" * 70)

display(
    train_anomalies_df.head(20)
)


# ================================================================
# 19. EXTRACT TESTING ANOMALIES
# ================================================================

test_anomalies_df = df[
    (df["split"] == "test") &
    (df["anomaly"] == 1)
].copy()

test_anomalies_df = test_anomalies_df.sort_values(
    by="cluster_distance",
    ascending=False
)

print("\n" + "=" * 70)
print("TOP 20 TESTING ANOMALIES")
print("=" * 70)

display(
    test_anomalies_df.head(20)
)


# ================================================================
# 20. ANOMALIES BY WORKLOAD TYPE
# ================================================================

if "workload_type" in df.columns:

    workload_analysis = (
        df.groupby(
            ["split", "workload_type"]
        )["anomaly"]
        .agg(
            Total="count",
            Anomalies="sum"
        )
    )

    workload_analysis[
        "Anomaly Percentage"
    ] = (
        workload_analysis["Anomalies"] /
        workload_analysis["Total"] *
        100
    )

    print("\n" + "=" * 70)
    print("ANOMALIES BY WORKLOAD TYPE")
    print("=" * 70)

    display(workload_analysis)


# ================================================================
# 21. VISUALIZE CLUSTER-WISE DISTANCES
# ================================================================

for cluster in range(n_clusters):

    cluster_distances = train_distance[
        train_clusters == cluster
    ]

    threshold = cluster_thresholds[cluster]

    plt.figure(figsize=(8, 5))

    plt.hist(
        cluster_distances,
        bins=50
    )

    plt.axvline(
        threshold,
        linestyle="--",
        linewidth=2,
        label=f"Threshold = {threshold:.4f}"
    )

    plt.xlabel(
        "Distance from Cluster Centroid"
    )

    plt.ylabel(
        "Number of Samples"
    )

    plt.title(
        f"Cluster {cluster} - "
        f"Distance-Based Anomaly Detection"
    )

    plt.legend()

    plt.show()


# ================================================================
# 22. SAVE FINAL RESULTS
# ================================================================

output_file = (
    "cluster_distance_anomaly_results.csv"
)

df.to_csv(
    output_file,
    index=False
)

print("\n" + "=" * 70)
print("FINAL FILE SAVED")
print("=" * 70)

print(output_file)

print("\nThe final dataset contains:")
print("- cluster")
print("- cluster_distance")
print("- anomaly")

print("\n0 = Normal")
print("1 = Anomaly")
