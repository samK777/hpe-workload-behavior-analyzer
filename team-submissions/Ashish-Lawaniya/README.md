# Ashish Lawaniya — team handoff

Part of the team's anomaly-detection stage, where each member built a different detector on the shared V3 dataset: HDBSCAN (Ashish), GMM (Avichal), K-Means distance (Arshita), cluster-size (Eshita) and dendrogram (Ujjwal). Ashish also collected data for the team's shared dataset. This page lists Ashish's HDBSCAN V3.3 work.

| File | What it is | Status |
|---|---|---|
| [`src/anomaly_detection/hdbscan/v33_hdbscan.py`](../../src/anomaly_detection/hdbscan/v33_hdbscan.py) | V3.3 HDBSCAN anomaly-detection pipeline (Ashish's final script) | completed |
| [`hdbscan-v3.3-final-report.pdf`](../../docs/anomaly-detection/evidence/hdbscan-v3.3-final-report.pdf) | Ashish's V3.3 documentation: method, clusters, rates, verification | completed |

The full run outputs (cluster profiles, quality checks, workload and temporal profiles) are in `results/anomaly-detection/hdbscan-v3.3/`.

## Method
- Input: `ALL_MERGED_PREPROCESSED_V3.csv`, 42,923 rows.
- Features and preprocessing:
  - 52 scaled telemetry features, plus 5 missing-value indicators.
  - `elapsed_seconds_scaled` and `intensity_encoded_scaled` are excluded.
  - Robust z-scores use MAD, falling back to IQR/1.349 and then to std. They are clipped to ±10.
  - Each feature family (CPU, Network, Disk, Memory, GPU) is weighted by 1/√(feature count).
- Model:
  - PCA keeps 95% of the variance, using 8–20 components (16 in the final run).
  - HDBSCAN then runs with `min_cluster_size=150`, `min_samples=30`, Euclidean distance and EOM cluster selection.
- Score: HDBSCAN's outlier score. The 97.5th percentile marks an anomaly; the 99th marks a high-confidence one.
- V3.3 fixes the V3.2 scale explosion on sparse network and disk features.

## Results (from the report)
- 9 clusters plus noise. Noise is 1,183 rows (2.76%), and PC1 explains 32.9% of the variance.
- Anomalies: 1,074 (2.50%) at the 97.5th percentile and 430 (1.00%) at the 99th.
- Anomaly rate by workload type: bursty is highest at 8.57% and normal is lowest at 0.70%.
- All 7 quality checks pass. These include noise ≤ 30%, PC1 ≤ 50%, and a normal-workload anomaly rate ≤ 2%.
- There are no ground-truth anomaly labels, so these are detection rates, not accuracy figures.

## Reproduce
```bash
python hdbscan_v33_anomaly_detection.py
```
Set `WINDOW_INPUT` / `LOCAL_INPUT` at the top of the script to the dataset path. Needs `hdbscan`, scikit-learn, pandas and numpy.

The sensitivity sweep described in the report (16 `min_cluster_size` × `min_samples` settings) was run with a separate script, which is pending evidence.
