# -*- coding: utf-8 -*-
"""
Created on Tue Oct  6 15:39:35 2026

@author: VICTUS
"""

"""
HPE MUJ - AI-Based Workload Behavior Analyzer & System Optimization Agent
ANOMALY DETECTION - VERSION 3.3  (fix of V3.2)

WHY V3.2 FAILED
    Pure Median/MAD normalization with a 1e-9 floor exploded on sparse, mostly-idle
    features (network_*, disk_*): MAD ~ 1e-5..1e-7 -> robust-z values of 1e5..1e6.
      * Network family mean |z| = 12,435 (normal) / 482,845 (anomaly); Disk = 90 / 903
      * family balancing (1/sqrt(n)) could not undo a 10^5 magnitude difference
      * PCA PC1 = 88.9%, PC1-4 = 99.99% -> effectively a 1-D network/disk detector
      * HDBSCAN noise = 63%, so the GLOSH score was ~1.0 for most rows and the
        97.5% quantile cut separated almost nothing (threshold 0.99984)
      * 'normal' had 72% noise; disk_intensive (8.5%) looked "most anomalous"
        only because of tiny network/disk spikes.

V3.3 CHANGES (everything else preserved from V3.2)
    1. Robust scale with fallback: MAD -> IQR/1.349 -> std, used when the previous
       estimate is < MIN_SCALE_RATIO * std (i.e. the feature is mostly constant).
    2. Winsorize robust z at +/- Z_CLIP (10) so no feature/family can dominate PCA.
    3. intensity_encoded_scaled removed (run-configuration label, constant-ish
       within a workload, not telemetry; it was an unbalanced 'Other' feature).
    4. Family profile now reported on the clipped z (comparable across families).
    5. New quality checks: PC1 share, max |z|, clipped fraction.
    6. elapsed_seconds_scaled still excluded; raw timing only used post hoc.
"""
from pathlib import Path
import warnings
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from sklearn.decomposition import PCA

try:
    import hdbscan
except ImportError as exc:
    raise ImportError("hdbscan is required. Install it with: pip install hdbscan") from exc

# ----------------------------------------------------------------------------- CONFIG
WINDOW_VERSION = "3.3"
WINDOW_INPUT = Path(r"D:\HPE\ALL_MERGED_PREPROCESSED_V3 (1).csv")
WINDOW_OUTPUT = Path(r"D:\HPE\anomaly detection\version 3.5")
LOCAL_INPUT = Path("/mnt/user-data/uploads/ALL_MERGED_PREPROCESSED_V3__1_.csv")
LOCAL_OUTPUT = Path("/mnt/user-data/outputs/V33_Output")

if WINDOW_INPUT.exists():
    INPUT_PATH, OUTPUT_DIR = WINDOW_INPUT, WINDOW_OUTPUT
else:
    INPUT_PATH, OUTPUT_DIR = LOCAL_INPUT, LOCAL_OUTPUT

PRIMARY_QUANTILE = 0.975
HIGH_CONF_QUANTILE = 0.99
PCA_MIN_COMPONENTS = 8
PCA_MAX_COMPONENTS = 20
PCA_TARGET_VARIANCE = 0.95
HDBSCAN_MIN_CLUSTER_SIZE = 150
HDBSCAN_MIN_SAMPLES = 30
Z_CLIP = 10.0            # winsorize robust z
MIN_SCALE_RATIO = 0.10   # accept MAD/IQR scale only if >= 10% of std

EXCLUDED_FEATURES = {
    "elapsed_seconds_scaled": "Temporal / excluded",
    "intensity_encoded_scaled": "Config label / excluded",
}

FAMILY_RULES = {
    "CPU": ["cpu_percent", "cpu_frequency_mhz", "load_1m", "cpu_core_avg", "cpu_core_max"],
    "Network": ["network_rx_mbps", "network_tx_mbps", "network_packets_sent", "network_packets_recv"],
    "Disk": ["disk_read_mbps", "disk_write_mbps", "disk_usage_percent"],
    "Memory": ["memory_percent", "memory_used_mb", "memory_available_mb", "swap_percent", "swap_used_mb"],
    "GPU": ["gpu_percent"],
}

# ----------------------------------------------------------------------------- HELPERS
def save_csv(df, name):
    p = OUTPUT_DIR / name
    df.to_csv(p, index=False)
    return p


def family_for_feature(feature):
    base = feature.replace("_scaled", "")
    for family, prefixes in FAMILY_RULES.items():
        if any(base == p or base.startswith(p + "_") for p in prefixes):
            return family
    return "Other"


def robust_transform(X, clip=Z_CLIP, min_ratio=MIN_SCALE_RATIO):
    """Median-centred, robust-scaled, winsorized. Scale = MAD, else IQR, else std."""
    med = np.nanmedian(X, axis=0)
    std = np.nanstd(X, axis=0)
    mad = 1.4826 * np.nanmedian(np.abs(X - med), axis=0)
    q1, q3 = np.nanquantile(X, [0.25, 0.75], axis=0)
    iqr = (q3 - q1) / 1.349

    scale = mad.copy()
    method = np.where(mad >= min_ratio * std, "MAD", "")
    use_iqr = (method == "") & (iqr >= min_ratio * std)
    scale[use_iqr] = iqr[use_iqr]
    method[use_iqr] = "IQR"
    use_std = method == ""
    scale[use_std] = std[use_std]
    method[use_std] = "STD"
    scale[~np.isfinite(scale) | (scale < 1e-9)] = 1.0

    Z = (X - med) / scale
    Z[~np.isfinite(Z)] = 0.0
    clipped_frac = float((np.abs(Z) > clip).mean())
    Z = np.clip(Z, -clip, clip)
    return Z, med, scale, method, clipped_frac


def longest_true_run(values):
    best = cur = 0
    for v in values:
        if bool(v):
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return int(best)


def anomaly_runs(values):
    arr = np.asarray(values, dtype=bool)
    if len(arr) == 0:
        return 0, 0
    starts = arr & ~np.r_[False, arr[:-1]]
    return int(starts.sum()), longest_true_run(arr)


def temporal_profile(group, anomaly_col="anomaly_label"):
    g = group.sort_values("_temporal_order")
    a = g[anomaly_col].astype(int).to_numpy()
    n, count = len(g), int(a.sum())
    runs, max_run = anomaly_runs(a)
    pos = np.flatnonzero(a)
    if len(pos) >= 2:
        gaps = np.diff(pos)
        mean_gap, median_gap = float(gaps.mean()), float(np.median(gaps))
    else:
        mean_gap = median_gap = np.nan
    window = max(1, int(np.ceil(n * 0.10)))
    if count and n >= window:
        max_window_count = int(np.convolve(a, np.ones(window, dtype=int), mode="valid").max())
    else:
        max_window_count = count
    return pd.Series({
        "samples": n, "anomalies": count,
        "anomaly_rate_pct": 100.0 * count / n if n else 0.0,
        "anomaly_runs": runs, "max_consecutive_anomalies": max_run,
        "mean_gap_between_anomalies_samples": mean_gap,
        "median_gap_between_anomalies_samples": median_gap,
        "max_10pct_window_anomalies": max_window_count,
        "max_10pct_window_share_of_all_anomalies_pct":
            100.0 * max_window_count / count if count else 0.0,
    })

# ----------------------------------------------------------------------------- LOAD
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
print("=" * 90)
print("HPE MUJ ANOMALY DETECTION - VERSION 3.3 (robust-scale fallback + winsorizing)")
print("=" * 90)
print(f"Input : {INPUT_PATH}\nOutput: {OUTPUT_DIR}")
if not INPUT_PATH.exists():
    raise FileNotFoundError(f"Input CSV not found: {INPUT_PATH}")

df = pd.read_csv(INPUT_PATH, low_memory=False)
print(f"Dataset shape: {df.shape}")

# ----------------------------------------------------------------------------- FEATURES
all_scaled = [c for c in df.columns if c.endswith("_scaled")]
model_features = [c for c in all_scaled if c not in EXCLUDED_FEATURES]
model_features = [c for c in model_features if pd.api.types.is_numeric_dtype(df[c])]

missing_report = pd.DataFrame([{
    "feature": c, "missing_count": int(df[c].isna().sum()),
    "missing_pct": float(df[c].isna().mean() * 100), "family": family_for_feature(c)
} for c in model_features])
save_csv(missing_report, "V33_Feature_Missingness_Report.csv")

missing_cols = [c for c in model_features if df[c].isna().any()]
missing_indicators = pd.DataFrame(
    {c + "__missing": df[c].isna().astype(float) for c in missing_cols}, index=df.index)

X_raw = df[model_features].apply(pd.to_numeric, errors="coerce")
X_raw = X_raw.fillna(X_raw.median())
X = X_raw.to_numpy(dtype=float)

Z, medians, scales, scale_method, clipped_frac = robust_transform(X)

scale_report = pd.DataFrame({
    "feature": model_features, "family": [family_for_feature(c) for c in model_features],
    "scale_used": scales, "scale_method": scale_method,
    "std": X.std(axis=0), "median": medians,
})
save_csv(scale_report, "V33_Feature_Scale_Report.csv")
print(f"Scale method counts: {pd.Series(scale_method).value_counts().to_dict()}")
print(f"Max |z| after clip: {np.abs(Z).max():.2f} | fraction clipped: {clipped_frac*100:.3f}%")

# ----------------------------------------------------------------------------- FAMILY BALANCE
feature_family = pd.DataFrame({"feature": model_features,
                               "family": [family_for_feature(c) for c in model_features]})
assert "Other" not in set(feature_family.family), \
    f"Unassigned features: {feature_family[feature_family.family=='Other'].feature.tolist()}"
save_csv(feature_family.groupby("family").size().reset_index(name="feature_count"),
         "V33_Feature_Family_Counts.csv")

families = [f for f in ["CPU", "Network", "Disk", "Memory", "GPU"] if f in set(feature_family.family)]
balancing_df = pd.DataFrame([{
    "family": f, "feature_count": int((feature_family.family == f).sum()),
    "balancing_multiplier": 1.0 / np.sqrt((feature_family.family == f).sum())} for f in families])
save_csv(balancing_df, "V33_Feature_Family_Balancing.csv")

Z_bal = Z.copy()
for _, r in balancing_df.iterrows():
    cols = feature_family.index[feature_family.family == r["family"]].to_numpy()
    Z_bal[:, cols] *= r["balancing_multiplier"]

if not missing_indicators.empty:
    Z_bal = np.hstack([Z_bal, missing_indicators.to_numpy(dtype=float)])

audit = pd.concat([
    pd.DataFrame([{"feature": c, "family": family_for_feature(c), "used_in_model": True}
                  for c in model_features]),
    pd.DataFrame([{"feature": k, "family": v, "used_in_model": False}
                  for k, v in EXCLUDED_FEATURES.items() if k in df.columns]),
], ignore_index=True)
save_csv(audit, "V33_Feature_Family_Audit.csv")

# ----------------------------------------------------------------------------- PCA
probe = PCA(n_components=min(PCA_MAX_COMPONENTS, Z_bal.shape[1]), random_state=42).fit(Z_bal)
cum = np.cumsum(probe.explained_variance_ratio_)
n_components = int(np.clip(np.searchsorted(cum, PCA_TARGET_VARIANCE) + 1,
                           PCA_MIN_COMPONENTS, PCA_MAX_COMPONENTS))
pca = PCA(n_components=n_components, random_state=42)
X_pca = pca.fit_transform(Z_bal)
pca_results = pd.DataFrame({
    "component": np.arange(1, n_components + 1),
    "explained_variance_ratio": pca.explained_variance_ratio_,
    "cumulative_explained_variance": np.cumsum(pca.explained_variance_ratio_)})
save_csv(pca_results, "V33_PCA_Results.csv")
print(f"Model features: {len(model_features)} | Missing indicators: {len(missing_cols)}")
print(f"PCA: {n_components} comps, {pca_results.iloc[-1]['cumulative_explained_variance']:.4f} variance, "
      f"PC1 = {pca.explained_variance_ratio_[0]*100:.1f}%")

# ----------------------------------------------------------------------------- HDBSCAN
clusterer = hdbscan.HDBSCAN(
    min_cluster_size=HDBSCAN_MIN_CLUSTER_SIZE, min_samples=HDBSCAN_MIN_SAMPLES,
    metric="euclidean", cluster_selection_method="eom", prediction_data=True)
clusters = clusterer.fit_predict(X_pca)
scores = np.nan_to_num(np.asarray(clusterer.outlier_scores_, dtype=float), nan=0.0,
                       posinf=0.0, neginf=0.0)

# ----------------------------------------------------------------------------- THRESHOLDS
threshold_rows = []
for q in [0.95, 0.975, 0.99]:
    t = float(np.quantile(scores, q)); lab = (scores >= t).astype(int)
    threshold_rows.append({"quantile": q, "threshold": t,
                           "anomaly_count": int(lab.sum()), "anomaly_percent": float(lab.mean() * 100)})
save_csv(pd.DataFrame(threshold_rows), "V33_Anomaly_Threshold_Comparison.csv")

primary_threshold = float(np.quantile(scores, PRIMARY_QUANTILE))
high_threshold = float(np.quantile(scores, HIGH_CONF_QUANTILE))
anomaly_label = (scores >= primary_threshold).astype(int)
high_conf = (scores >= high_threshold).astype(int)

# ----------------------------------------------------------------------------- CLUSTER OUTPUTS
cd = pd.Series(clusters).value_counts().sort_index().rename("count").reset_index()
cd.columns = ["cluster", "count"]
cd["percent"] = cd["count"] / len(df) * 100
save_csv(cd, "V33_HDBSCAN_Cluster_Distribution.csv")

cp = pd.DataFrame({"cluster": clusters, "score": scores, "anomaly": anomaly_label,
                   "high_confidence": high_conf}).groupby("cluster").agg(
    count=("score", "size"), mean_score=("score", "mean"), median_score=("score", "median"),
    max_score=("score", "max"), anomalies=("anomaly", "sum"),
    high_confidence=("high_confidence", "sum")).reset_index()
cp["anomaly_rate_pct"] = cp["anomalies"] / cp["count"] * 100
save_csv(cp, "V33_HDBSCAN_Cluster_Profile.csv")

# ----------------------------------------------------------------------------- ATTACH
result = df.copy()
result["hdbscan_cluster"] = clusters
result["anomaly_score"] = scores
result["anomaly_label"] = anomaly_label
result["high_confidence_anomaly"] = high_conf

# ----------------------------------------------------------------------------- WORKLOAD VALIDATION
if "workload_type" in result.columns:
    wp = result.groupby("workload_type").agg(
        samples=("anomaly_label", "size"), anomalies=("anomaly_label", "sum"),
        high_confidence=("high_confidence_anomaly", "sum"),
        mean_score=("anomaly_score", "mean"), median_score=("anomaly_score", "median"),
        hdbscan_noise=("hdbscan_cluster", lambda x: int((x == -1).sum()))).reset_index()
    wp["anomaly_rate_pct"] = wp["anomalies"] / wp["samples"] * 100
    wp["high_confidence_rate_pct"] = wp["high_confidence"] / wp["samples"] * 100
    wp["hdbscan_noise_rate_pct"] = wp["hdbscan_noise"] / wp["samples"] * 100
    save_csv(wp.sort_values("anomaly_rate_pct", ascending=False), "V33_Anomaly_By_Workload.csv")

if "workload_id" in result.columns:
    wid = result.groupby("workload_id").agg(
        samples=("anomaly_label", "size"), anomalies=("anomaly_label", "sum"),
        high_confidence=("high_confidence_anomaly", "sum"),
        mean_score=("anomaly_score", "mean"), max_score=("anomaly_score", "max")).reset_index()
    wid["anomaly_rate_pct"] = wid["anomalies"] / wid["samples"] * 100
    wid = wid.sort_values("anomaly_rate_pct", ascending=False)
    save_csv(wid, "V33_Workload_ID_Anomaly_Profile.csv")
    save_csv(pd.DataFrame([{
        "workload_id_count": int(len(wid)),
        "mean_group_anomaly_rate_pct": float(wid.anomaly_rate_pct.mean()),
        "median_group_anomaly_rate_pct": float(wid.anomaly_rate_pct.median()),
        "std_group_anomaly_rate_pct": float(wid.anomaly_rate_pct.std(ddof=0)),
        "min_group_anomaly_rate_pct": float(wid.anomaly_rate_pct.min()),
        "max_group_anomaly_rate_pct": float(wid.anomaly_rate_pct.max()),
        "groups_with_zero_anomalies": int((wid.anomalies == 0).sum()),
        "groups_above_5pct": int((wid.anomaly_rate_pct > 5).sum()),
        "groups_above_10pct": int((wid.anomaly_rate_pct > 10).sum()),
        "groups_above_20pct": int((wid.anomaly_rate_pct > 20).sum()),
    }]), "V33_Group_Aware_Validation_Summary.csv")

# ----------------------------------------------------------------------------- TEMPORAL (post hoc only)
result["_temporal_order"] = np.nan
result["_temporal_source"] = "row_order"
if "timestamp" in result.columns:
    ts = pd.to_datetime(result["timestamp"], errors="coerce")
    if ts.notna().any():
        result["_temporal_order"] = ts.astype("int64").where(ts.notna(), np.nan)
        result.loc[ts.notna(), "_temporal_source"] = "timestamp"
if "elapsed_seconds" in result.columns:
    m = result["_temporal_source"].eq("row_order") & result["elapsed_seconds"].notna()
    result.loc[m, "_temporal_order"] = result.loc[m, "elapsed_seconds"].astype(float)
    result.loc[m, "_temporal_source"] = "elapsed_seconds"
result["_row_order"] = np.arange(len(result))
result["_temporal_order"] = result["_temporal_order"].fillna(result["_row_order"])

if "workload_id" in result.columns:
    rows = []
    for k, g in result.groupby("workload_id", sort=False):
        s = temporal_profile(g); s["workload_id"] = k; s["temporal_source"] = g["_temporal_source"].iloc[0]
        rows.append(s)
    t = pd.DataFrame(rows)
    t = t[["workload_id", "temporal_source"] + [c for c in t.columns if c not in ("workload_id", "temporal_source")]]
    save_csv(t.sort_values("anomaly_rate_pct", ascending=False), "V33_Workload_Temporal_Anomaly_Profile.csv")

if "run_id" in result.columns:
    rows = []
    for k, g in result.groupby("run_id", sort=False):
        s = temporal_profile(g); s["run_id"] = k
        for extra in ("workload_id", "workload_type"):
            if extra in g.columns:
                s[extra] = g[extra].iloc[0]
        s["temporal_source"] = g["_temporal_source"].iloc[0]
        rows.append(s)
    r = pd.DataFrame(rows)
    first = [c for c in ["run_id", "workload_id", "workload_type", "temporal_source"] if c in r.columns]
    r = r[first + [c for c in r.columns if c not in first]]
    save_csv(r.sort_values("anomaly_rate_pct", ascending=False), "V33_Run_Temporal_Anomaly_Profile.csv")

# ----------------------------------------------------------------------------- FAMILY PROFILE (clipped z)
fam_rows = []
nm, am = anomaly_label == 0, anomaly_label == 1
for f in families:
    idx = feature_family.index[feature_family.family == f].to_numpy()
    n_ = float(np.mean(np.abs(Z[nm][:, idx]))) if nm.any() else np.nan
    a_ = float(np.mean(np.abs(Z[am][:, idx]))) if am.any() else np.nan
    fam_rows.append({"family": f, "feature_count": len(idx), "normal_mean_abs_robust_z": n_,
                     "anomaly_mean_abs_robust_z": a_,
                     "anomaly_to_normal_ratio": a_ / n_ if n_ else np.nan})
save_csv(pd.DataFrame(fam_rows).sort_values("anomaly_to_normal_ratio", ascending=False),
         "V33_Feature_Family_Anomaly_Profile.csv")

save_csv(result.loc[result.high_confidence_anomaly == 1].sort_values("anomaly_score", ascending=False),
         "V33_High_Confidence_Anomalies.csv")

# ----------------------------------------------------------------------------- QUALITY CHECKS
noise_count = int((clusters == -1).sum()); noise_pct = 100.0 * noise_count / len(df)
pc1 = float(pca.explained_variance_ratio_[0] * 100)
checks = [
    {"check": "HDBSCAN noise <= 30%", "status": "PASS" if noise_pct <= 30 else "WARN", "value": noise_pct,
     "note": "High HDBSCAN noise is not automatically treated as anomaly."},
    {"check": "PC1 explained variance <= 50% (no single-direction dominance)",
     "status": "PASS" if pc1 <= 50 else "WARN", "value": pc1,
     "note": "V3.2 had 88.9% - a symptom of scale explosion."},
    {"check": "Max |robust z| <= clip", "status": "PASS" if np.abs(Z).max() <= Z_CLIP + 1e-9 else "FAIL",
     "value": float(np.abs(Z).max()), "note": "Winsorization applied."},
    {"check": "Fraction of z-values clipped <= 5%", "status": "PASS" if clipped_frac <= 0.05 else "WARN",
     "value": clipped_frac * 100, "note": "Too high would mean the scale is still too small."},
    {"check": "No excluded feature in model",
     "status": "PASS" if not (set(EXCLUDED_FEATURES) & set(model_features)) else "FAIL",
     "value": 0, "note": "elapsed_seconds_scaled and intensity_encoded_scaled excluded."},
]
if "workload_type" in result.columns:
    nr = float(result.loc[result.workload_type.astype(str).str.lower().eq("normal"), "anomaly_label"].mean() * 100)
    checks.append({"check": "Normal workload anomaly rate <= 2%", "status": "PASS" if nr <= 2 else "WARN",
                   "value": nr, "note": "Primary 97.5th-percentile threshold."})
if "workload_id" in result.columns:
    mg = float(wid.anomaly_rate_pct.max())
    checks.append({"check": "Anomalies concentrate in workload IDs", "status": "PASS" if mg > 5 else "WARN",
                   "value": mg, "note": "Max workload-ID anomaly rate."})
save_csv(pd.DataFrame(checks), "V33_Model_Quality_Checks.csv")

# ----------------------------------------------------------------------------- SUMMARY
summary = {
    "version": WINDOW_VERSION, "dataset_rows": len(df), "dataset_columns": df.shape[1],
    "model_feature_count": len(model_features), "excluded_features": ";".join(EXCLUDED_FEATURES),
    "missing_feature_count": len(missing_cols), "z_clip": Z_CLIP,
    "scale_methods": str(pd.Series(scale_method).value_counts().to_dict()),
    "pca_components": n_components, "pca_explained_variance": float(pca_results.iloc[-1]["cumulative_explained_variance"]),
    "pc1_variance_pct": pc1,
    "hdbscan_min_cluster_size": HDBSCAN_MIN_CLUSTER_SIZE, "hdbscan_min_samples": HDBSCAN_MIN_SAMPLES,
    "hdbscan_clusters": int(len(set(clusters)) - (1 if -1 in clusters else 0)),
    "hdbscan_noise_count": noise_count, "hdbscan_noise_percent": noise_pct,
    "primary_quantile": PRIMARY_QUANTILE, "primary_threshold": primary_threshold,
    "final_anomaly_count": int(anomaly_label.sum()), "final_anomaly_percent": float(anomaly_label.mean() * 100),
    "high_confidence_quantile": HIGH_CONF_QUANTILE, "high_confidence_threshold": high_threshold,
    "high_confidence_count": int(high_conf.sum()),
    "workload_id_count": int(df["workload_id"].nunique()) if "workload_id" in df.columns else np.nan,
    "temporal_source_used": str(result["_temporal_source"].mode().iloc[0]),
}
save_csv(pd.DataFrame([summary]), "V33_FINAL_EXPERIMENT_SUMMARY.csv")

tmp = ["_temporal_order", "_temporal_source", "_row_order", "_parsed_timestamp"]
save_csv(result.drop(columns=[c for c in tmp if c in result.columns]), "V33_FULL_DATA_WITH_ANOMALY_LABELS.csv")

print("\n" + "=" * 90)
print("V3.3 COMPLETE")
print(f"PCA: {n_components} comps | {summary['pca_explained_variance']*100:.2f}% | PC1 {pc1:.1f}%")
print(f"HDBSCAN clusters: {summary['hdbscan_clusters']} | noise {noise_count} ({noise_pct:.2f}%)")
print(f"Anomalies: {summary['final_anomaly_count']} ({summary['final_anomaly_percent']:.3f}%) | "
      f"High-confidence: {summary['high_confidence_count']}")
print(f"Output folder: {OUTPUT_DIR}")
print("=" * 90)