# Anomaly-detection experiments

The project explored several unsupervised methods. These are distinct experiments with different feature sets, splits, thresholds, and evaluation labels; do not compare their detection proportions as if they were directly equivalent.

| Method | Evidence / implementation | Reported result and caveat |
|---|---|---|
| V3.3 PCA + HDBSCAN | `src/anomaly_detection/hdbscan/v33_hdbscan.py`; report in `evidence/v33-hdbscan-report.pdf`; tables in `results/anomaly-detection/hdbscan-v3.3/` | On 42,923 rows, 16 PCA components retained 95.5443% variance; 1,074 primary labels (2.5022%) at the 97.5th score percentile and 430 high-confidence labels (1.0018%) at the 99th percentile. No validated anomaly ground truth; these are thresholded detection proportions, not accuracy. |
| Hierarchical + Isolation Forest | `src/anomaly_detection/hierarchical_isolation_forest/`; `evidence/hierarchical-isolation-forest-report.pdf` | Report describes a 2,000-row sample; Isolation Forest flags 20 rows (1.00%); hierarchical subgroup flags 3 rows (0.15%); zero overlap. Sample-based results. |
| Distance-based K-Means | `evidence/distance-based-report.pdf` | Report describes train-only fitting and cluster-specific 95th percentile thresholds; 5.02% train and 4.69% test flagged. Source script/output was not included in the supplied files. |
| Cluster-size K-Means | `evidence/cluster-size-report.pdf` | Report describes 966/42,923 flagged (2.2505%) with a cluster-size cutoff. Source script/output was not included in the supplied files. |
| Ward dendrogram | `evidence/dendrogram-report.pdf` | Report describes 885/8,728 flagged and ROC-AUC 0.783 using stress as a proxy label; not ground-truth anomaly accuracy. Source script was not included in the supplied files. |

The V3.3 result should be described as PCA + HDBSCAN + continuous outlier-score thresholding. HDBSCAN noise points are not identical to the final anomaly labels. The reported bursty-versus-normal rate comparison is an association in this dataset, not a causal claim.

## Remaining reproduction work

Collect missing method scripts and exact run configurations from the owners. The V3.3 script currently has environment-specific input/output paths. The V3 dataset is large; see `data/README.md`. Each experiment report should record input version, selected features, imputation/scaling, sample/split, seed, parameters, threshold, metrics, figures, and limitations.
