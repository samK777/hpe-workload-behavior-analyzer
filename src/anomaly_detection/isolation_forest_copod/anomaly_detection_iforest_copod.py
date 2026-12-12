# -*- coding: utf-8 -*-
"""
Standalone anomaly detection on ALL_MERGED_PREPROCESSED_V3.csv, matching
Avichal's 02_anomaly_detection.py in scope: COPOD, ECOD, and Isolation
Forest, benchmarked against the same workload_type == 'stress' proxy for
"abnormal" resource behavior Avichal used (a well-justified proxy: 'stress' is
defined in hpe_workload_generators.py as running cpu+memory+disk+network
load simultaneously, so it has a real, mechanistic reason to look unusual
across many dimensions at once - not an arbitrary relabeling).

Difference from Avichal's script: missing GPU values (Mac rows - no GPU
sensor exists) are handled with a sentinel (-999) rather than fillna(0),
consistent with the rest of this project's data-integrity approach. Both
were tested empirically elsewhere in this project (see
replicate_avichal_gpu_test.py) and found to make no significant difference
for classification; this script re-checks that finding for anomaly
detection specifically.

There is no true anomaly ground-truth label in this dataset - the proxy is
used only to validate rankings, never for fitting. This is unsupervised
detection.

Usage:
  python anomaly_detection.py ALL_MERGED_PREPROCESSED_V3.csv
"""

import sys
import time
import json
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import roc_auc_score
from pyod.models.copod import COPOD
from pyod.models.ecod import ECOD

CONTAMINATION = 0.10


def get_feature_cols(df):
    return [c for c in df.columns if c.endswith("_scaled")]


def main():
    in_path = sys.argv[1] if len(sys.argv) > 1 else "ALL_MERGED_PREPROCESSED_V3.csv"
    df = pd.read_csv(in_path, low_memory=False)
    print(f"Loaded {len(df)} rows, {len(df.columns)} columns from {in_path}")

    feature_cols = get_feature_cols(df)
    # sentinel for missing GPU data (Mac rows), not fillna(0) - see module docstring
    X = df[feature_cols].fillna(-999.0)
    print(f"Feature matrix: {X.shape}")

    proxy = (df["workload_type"] == "stress").astype(int)
    print(f"Proxy positives (workload_type == 'stress'): {proxy.sum()} / {len(proxy)} "
          f"({100*proxy.mean():.1f}%)\n")

    results = {}

    # ---- COPOD ----
    t0 = time.time()
    copod = COPOD(contamination=CONTAMINATION)
    copod.fit(X)
    copod_time = time.time() - t0
    df["copod_score"] = copod.decision_scores_
    df["copod_anomaly"] = copod.labels_.astype(bool)
    copod_auc = roc_auc_score(proxy, df["copod_score"])
    print(f"COPOD              ROC-AUC vs stress-proxy = {copod_auc:.3f}  ({copod_time:.1f}s)")
    results["copod"] = {"roc_auc_vs_proxy": copod_auc, "time_s": copod_time}

    # ---- ECOD ----
    t0 = time.time()
    ecod = ECOD(contamination=CONTAMINATION)
    ecod.fit(X)
    ecod_time = time.time() - t0
    df["ecod_score"] = ecod.decision_scores_
    df["ecod_anomaly"] = ecod.labels_.astype(bool)
    ecod_auc = roc_auc_score(proxy, df["ecod_score"])
    print(f"ECOD               ROC-AUC vs stress-proxy = {ecod_auc:.3f}  ({ecod_time:.1f}s)")
    results["ecod"] = {"roc_auc_vs_proxy": ecod_auc, "time_s": ecod_time}

    # ---- Isolation Forest ----
    t0 = time.time()
    iso = IsolationForest(n_estimators=300, contamination=CONTAMINATION, max_samples=0.8,
                           random_state=42, n_jobs=-1)
    iso.fit(X)
    iso_time = time.time() - t0
    df["iso_score"] = -iso.score_samples(X)
    df["iso_anomaly"] = (iso.predict(X) == -1)
    iso_auc = roc_auc_score(proxy, df["iso_score"])
    print(f"Isolation Forest   ROC-AUC vs stress-proxy = {iso_auc:.3f}  ({iso_time:.1f}s)")
    results["isolation_forest"] = {"roc_auc_vs_proxy": iso_auc, "time_s": iso_time}

    # ---- agreement between methods ----
    print(f"\nAgreement COPOD vs Isolation Forest: {(df['copod_anomaly'] == df['iso_anomaly']).mean():.3f}")
    print(f"Agreement COPOD vs ECOD:             {(df['copod_anomaly'] == df['ecod_anomaly']).mean():.3f}")

    # ---- sanity checks: flag rate should track intensity/workload risk, unsupervised ----
    print("\nCOPOD flag-rate by workload_type:")
    flag_by_wt = df.groupby("workload_type")["copod_anomaly"].mean().sort_values(ascending=False)
    print(flag_by_wt)
    print("\nCOPOD flag-rate by intensity:")
    flag_by_intensity = df.groupby("intensity")["copod_anomaly"].mean().sort_values(ascending=False)
    print(flag_by_intensity)

    results["flag_by_workload_type"] = flag_by_wt.to_dict()
    results["flag_by_intensity"] = flag_by_intensity.to_dict()
    results["copod_flag_rate_overall"] = float(df["copod_anomaly"].mean())
    results["n_rows"] = int(len(df))
    results["contamination"] = CONTAMINATION

    df.to_csv("anomaly_scored.csv", index=False)
    with open("anomaly_detection_results.json", "w") as f:
        json.dump(results, f, indent=2, default=str)

    print("\nSaved: anomaly_scored.csv (row-level scores), anomaly_detection_results.json")


if __name__ == "__main__":
    main()
