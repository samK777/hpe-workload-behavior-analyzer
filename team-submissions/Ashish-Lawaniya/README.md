# Ashish Lawaniya

Anomaly detection by density (HDBSCAN V3.3), whose labels the root-cause stage is built on, and the first version of the console.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Windows runs for the shared dataset | [`src/collection/`](../../src/collection/) (shared) | completed |
| 4. Anomaly detection | HDBSCAN V3.3 | [code](../../src/anomaly_detection/hdbscan/v33_hdbscan.py), [report](../../docs/anomaly-detection/evidence/hdbscan-report.pdf) | completed |
| 4. Anomaly detection | 18 output tables: clusters, quality checks, workload and time profiles | [tables](../../results/anomaly-detection/hdbscan-v3.3/) | completed |
| Console | First version of the web console: live readings, diagnosis, incidents, fixes, optimiser, models and research pages | [code](../../frontend/), [guide](../../frontend/README.md) | completed |

## How it works
- **Features:** 52 scaled readings plus 5 missing-value indicators. Elapsed time and intensity are left out so the model cannot lean on them.
- **Scaling:** robust z-scores from the median absolute deviation, falling back to IQR/1.349 and then the standard deviation, clipped to ±10. This fixed the problem in V3.2, where sparse network and disk readings swamped everything else.
- **Balancing:** CPU, network, disk, memory and GPU are each weighted by 1/√(number of features), so no family dominates by having more columns.
- **Model:** PCA to 16 components (95.5% of the variance), then HDBSCAN with `min_cluster_size=150` and `min_samples=30`.
- **Score:** HDBSCAN's outlier score. The top 2.5% are anomalies and the top 1% are high-confidence anomalies.

## Results
- 9 clusters, with 1,183 of 42,923 rows (2.76%) left as noise.
- 1,074 anomalies (2.50%), of which 430 (1.00%) are high confidence.
- Bursty workloads are flagged most (8.57%) and normal ones least (0.70%).
- All 7 quality checks pass, including noise at most 30% and a normal-workload rate at most 2%.

## In the final system
- The 430 high-confidence anomalies are the ones the team's root-cause tables explain.
- The backend scores live readings with this method in `/diagnose`. On three labelled Windows laptops it caught 48% of fault time, the most of the three clustering detectors. Its tests get the same 1,074 and 430.
- The console is the part people see. It is served by the backend and opens by itself when the application starts.

## Limits
- There are no confirmed anomaly labels, so these are flag rates, not accuracy.
- The sensitivity sweep in the report (16 settings) was run with a separate script that is not in this repository.

## Run it again
```bash
python src/anomaly_detection/hdbscan/v33_hdbscan.py
```
