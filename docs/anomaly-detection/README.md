# Anomaly-detection experiments

The project explored several unsupervised methods. These are distinct experiments with different feature sets, splits, thresholds, and evaluation labels; do not compare their detection proportions as if they were directly equivalent.

| Method | Evidence / implementation | Reported result and caveat |
|---|---|---|
| V3.3 PCA + HDBSCAN | `src/anomaly_detection/hdbscan/v33_hdbscan.py`; reports in `evidence/hdbscan-v3.3-final-report.pdf` and `evidence/v33-hdbscan-report.pdf`; tables in `results/anomaly-detection/hdbscan-v3.3/` | On 42,923 rows, 16 PCA components retained 95.5443% variance; 1,074 primary labels (2.5022%) at the 97.5th score percentile and 430 high-confidence labels (1.0018%) at the 99th percentile. No validated anomaly ground truth; these are thresholded detection proportions, not accuracy. |
| Hierarchical + Isolation Forest | `src/anomaly_detection/hierarchical_isolation_forest/`; `evidence/hierarchical-isolation-forest-report.pdf` | Report describes a 2,000-row sample; Isolation Forest flags 20 rows (1.00%); hierarchical subgroup flags 3 rows (0.15%); zero overlap. Sample-based results. |
| Distance-based K-Means | `src/anomaly_detection/kmeans_distance/`; `evidence/kmeans-distance-report.docx`, `evidence/distance-based-report.pdf` | Report describes train-only fitting and cluster-specific 95th percentile thresholds; 5.02% train and 4.69% test flagged. Reproduced by the backend tests. |
| Cluster-size K-Means | `src/anomaly_detection/cluster_size/`; `evidence/cluster-size-report.docx`, `evidence/cluster-size-report.pdf`; tables in `results/anomaly-detection/cluster-size/` | Report describes 966/42,923 flagged (2.2505%) with a cluster-size cutoff. Reproduced by the backend tests. |
| Ward dendrogram | `src/anomaly_detection/dendrogram/`; `evidence/dendrogram-report.pdf` | Report describes 885/8,728 flagged and ROC-AUC 0.783 using stress as a proxy label; not ground-truth anomaly accuracy. |
| Isolation Forest, COPOD, ECOD | `src/anomaly_detection/isolation_forest_copod/` | Compared with the dendrogram on the same rows: ROC-AUC 0.825 (Isolation Forest) and 0.809 (COPOD) against the stress proxy. |
| GMM | `src/anomaly_detection/gmm/`; `gmm/`; `evidence/gmm-report.pdf`; tables in `results/anomaly-detection/gmm/` | ROC-AUC 0.760 on average over 9 samples of 2,000 rows, against the stress proxy. The script is rebuilt from the report. |

The V3.3 result should be described as PCA + HDBSCAN + continuous outlier-score thresholding. HDBSCAN noise points are not identical to the final anomaly labels. The reported bursty-versus-normal rate comparison is an association in this dataset, not a causal claim.

## Remaining reproduction work

The V3 dataset is large; see `data/README.md`. Each experiment report should record input version, selected features, imputation/scaling, sample/split, seed, parameters, threshold, metrics, figures, and limitations.
