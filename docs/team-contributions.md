# Who did what

Collection, preprocessing and the shared dataset are joint work. From stage 3 on, each person added their own method.

| Person | Work | Files |
|---|---|---|
| Arshita | K-Means distance anomaly detection, root-cause table; LightGBM classifier (compared in the team report, code not uploaded) | [list](../team-submissions/Arshita/README.md) |
| Ashish Lawaniya | HDBSCAN V3.3 anomaly detection | [list](../team-submissions/Ashish-Lawaniya/README.md) |
| Avichal Khanna | GMM anomaly detection; optimisation Member 1 (learned actions); XGBoost classifier (compared in the team report, code not uploaded) | [list](../team-submissions/Avichal-Khanna/README.md) |
| Eshita | Cluster-size anomaly detection, explanations of the 430 strongest anomalies, Grafana dashboards of the dataset | [list](../team-submissions/Eshita/README.md) |
| Samriddhi Kapoor | Optimisation Member 3: safety rules and bounded test trial | [list](../team-submissions/Samriddhi-Kapoor/README.md) |
| Ujjwal Kalra | Random Forest, dendrogram, Isolation Forest and COPOD; optimisation Member 2 (configuration search); live Grafana telemetry; backend | [list](../team-submissions/Ujjwal-Kalra/README.md) |

## Owner to be confirmed
- Hierarchical clustering + Isolation Forest (`src/anomaly_detection/hierarchical_isolation_forest/`) and the V3.3 root-cause tables (`results/root-cause-analysis/v3.3/`). The November guide lists them under Samriddhi, who has confirmed they are not their work.
- The earlier distance-based report (`docs/anomaly-detection/evidence/distance-based-report.pdf`): an early chat names Eshita, the November guide names Arshita, and the code was uploaded by Arshita.

## Not uploaded
- XGBoost and LightGBM classifier code.
- Avichal's original optimiser source and log. Its 18 recommended actions were rebuilt by Samriddhi from the supplied script.
