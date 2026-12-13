# GMM anomaly detection

A Gaussian Mixture Model detector, compared with Isolation Forest and COPOD on 2,000-row samples that keep the mix of workloads.

| Item | Where |
|---|---|
| Report | [`gmm-report.pdf`](../evidence/gmm-report.pdf) |
| Run settings | [`RUN_SETTINGS.md`](RUN_SETTINGS.md) |
| Results | [`results/anomaly-detection/gmm/`](../../../results/anomaly-detection/gmm/) |
| Code | [`src/anomaly_detection/gmm/`](../../../src/anomaly_detection/gmm/), rebuilt from the report |

## Main finding
GMM clearly beats chance, with a ROC-AUC of 0.760 on average over nine samples (0.805 on the main one). Isolation Forest scored higher on all nine, and GMM's result varies with the sample. It has not been run on the full dataset.

The rebuilt code gives close averages over nine samples (0.752 against 0.760) but a different result on the main one (0.577 against 0.805).
