# Who did what

Everyone collected data on their own machine, and the preprocessing and the shared dataset are joint work. From stage 3 on, each person added their own method to the same goal. Names are in alphabetical order.

| Person | Data | Detection | Other stages | Page |
|---|---|---|---|---|
| Arshita | Windows | K-Means distance | LightGBM classifier; root-cause table of the 430 strongest anomalies | [page](../team-submissions/Arshita/README.md) |
| Ashish Lawaniya | Windows | HDBSCAN V3.3 | the anomaly labels that root cause is built on | [page](../team-submissions/Ashish-Lawaniya/README.md) |
| Avichal Khanna | Windows | GMM | XGBoost classifier; optimisation Member 1 (learned actions) | [page](../team-submissions/Avichal-Khanna/README.md) |
| Eshita | Windows | Cluster size | explanations of the 430 strongest anomalies; Grafana dashboards of the dataset | [page](../team-submissions/Eshita/README.md) |
| Samriddhi Kapoor | Mac | | optimisation Member 3 (safety rules, controlled trial); optimisation handoff | [page](../team-submissions/Samriddhi-Kapoor/README.md) |
| Ujjwal Kalra | Mac, Windows | Dendrogram, Isolation Forest, COPOD | Random Forest classifier; optimisation Member 2 (configuration search); live Grafana dashboard; backend | [page](../team-submissions/Ujjwal-Kalra/README.md) |

## How the parts depend on each other
- Every detector and classifier uses the dataset all six people collected.
- Root cause (Arshita, Eshita) explains the anomalies found by HDBSCAN (Ashish).
- The safety rules (Samriddhi) check both optimisers (Avichal, Ujjwal).
- The backend runs all of it as one service.

## Owner to be confirmed
- Hierarchical clustering + Isolation Forest (`src/anomaly_detection/hierarchical_isolation_forest/`) and the V3.3 root-cause tables (`results/root-cause-analysis/v3.3/`). The November guide lists them under Samriddhi, who has confirmed they are not their work.

## Not uploaded
- XGBoost and LightGBM classifier code.
- Avichal's original GMM and optimiser scripts. The GMM script was rebuilt from the report and the 18 recommended actions by Samriddhi.
