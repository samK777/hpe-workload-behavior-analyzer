# Eshita

Anomaly detection by cluster size, explanations of the strongest anomalies, and the Grafana dashboards of the dataset.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Windows runs for the shared dataset, GPU runs collected again | [`src/collection/`](../../src/collection/) (shared) | completed |
| 4. Anomaly detection | Cluster size | [code](../../src/anomaly_detection/cluster_size/), [report](../../docs/anomaly-detection/evidence/cluster-size-report.docx), [tables](../../results/anomaly-detection/cluster-size/) | completed |
| 5. Root cause | Explanations of the 430 strongest anomalies | [report](../../docs/root-cause-analysis/evidence/HPE_RCA.docx), [tables](../../results/root-cause-analysis/explanations/) | completed |
| 7. Monitoring | Grafana dashboards of the dataset | [report](../../docs/monitoring/Grafana_Analysis.docx), [pictures](../../docs/monitoring/dataset-dashboards/) | completed |

## How it works
- **Cluster size:** 53 scaled features are reduced to 15 with PCA and grouped into 30 clusters. Rare behaviour ends up in small clusters, so every reading in a cluster of 369 rows or fewer is an anomaly. Ten settings were compared before choosing K-Means with 30 clusters.
- **Root cause:** each anomaly is compared with normal readings from the same machine and workload. The five features furthest from normal are kept, together with the first reading that changed and a written explanation.
- **Dashboards:** three Grafana screens show which processes use the machine, and how CPU, load, disk and memory move over a run.

## Results
- 966 of 42,923 rows flagged (2.25%), in 10 small clusters. Network-intensive is flagged most (5.88%) and bursty least (0.78%).
- The clusters are stable: average agreement of 0.897 over five random starts.
- 2,150 feature explanations for the 430 anomalies, 187 of them bursty and 93 stress. For bursty, sudden CPU changes come up most often.
- Dashboards: CPU averages 79.9% under stress and 78.0% under CPU-intensive load, against 24.3% when normal.

## In the final system
- The backend scores live readings with the cluster-size method in `/diagnose`. Its tests get the same 966.
- Comparing each reading with its usual level, as in this root-cause work, is how the backend explains a live problem.

## Limits
- There are no confirmed anomaly labels, so these are flag rates, not accuracy.
- The explanations are leads, not proof of the cause.

## Run it again
```bash
python src/anomaly_detection/cluster_size/cluster_size.py
```
