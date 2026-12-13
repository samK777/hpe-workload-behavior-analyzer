# Arshita

Anomaly detection by distance (K-Means), root cause of the strongest anomalies, and the LightGBM classifier.

## Work
| Stage | What | Files | Status |
|---|---|---|---|
| 1. Collection | Windows runs for the shared dataset | [`src/collection/`](../../src/collection/) (shared) | completed |
| 3. Classification | LightGBM classifier | [team comparison](../../docs/classification/evidence/Team_Approach_Comparison.pdf) | completed, report only |
| 4. Anomaly detection | K-Means distance | [code](../../src/anomaly_detection/kmeans_distance/), [report](../../docs/anomaly-detection/evidence/kmeans-distance-report.docx) | completed |
| 5. Root cause | Table explaining the 430 strongest anomalies | [table](../../results/root-cause-analysis/per-anomaly/) | completed |

## How it works
- **K-Means distance:** groups the readings into 10 clusters using 54 scaled features. Each cluster gets its own limit, the 95th percentile of distances in the training data. A reading beyond its cluster's limit is an anomaly. Separate limits matter because clusters differ a lot in spread (5.46 for the tightest, 65.11 for the widest).
- **Root-cause table:** for each anomaly it names the main subsystem and its share, the top three features, the first reading that changed, and whether it was a sustained burst, a spike or a single point. Each row ends with a plain-language explanation.
- **LightGBM:** trained on 111 raw and scaled features, with whole workloads kept apart between folds.

## Results
- 5.02% of training rows (1,715 of 34,195) and 4.69% of unseen test rows (409 of 8,728) flagged. The close match shows the limits carry over to new data.
- In the test rows stress is flagged most (7.79%) and network-intensive least (3.17%); normal is at 3.50%.
- Root cause: disk was the main subsystem in 113 of the 430 anomalies, GPU in 100, CPU in 87, network in 67 and memory in 63.
- LightGBM: 66.7% accuracy on its held-out test, the highest single test score of the three classifiers; 38.2% averaged over its own three folds and 52.5% on the team's shared folds.

## In the final system
The backend scores live readings with this method and shows the result in `/diagnose`. Its tests run the method on the dataset and get the same 5.02% and 4.69%.

## Limits
- There are no confirmed anomaly labels, so these are flag rates, not accuracy.
- Only 9 and 10 clusters were compared.

## Run it again
```bash
python src/anomaly_detection/kmeans_distance/kmeans_distance.py
```
