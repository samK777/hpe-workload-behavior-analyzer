# GMM Anomaly Detection (HPE workload analyser)

Gaussian Mixture Model anomaly detector, compared with Isolation Forest and COPOD, on a 2,000-row stratified test sample.

## Submission checklist
| Item | Status |
|---|---|
| Report | Included: [`gmm-report.pdf`](../evidence/gmm-report.pdf) |
| Results | Included: [`results/anomaly-detection/gmm/`](../../../results/anomaly-detection/gmm/) (copied from the report, nothing re-computed) |
| Run settings | Included: [`RUN_SETTINGS.md`](RUN_SETTINGS.md) (dataset hash, library versions: pending evidence) |
| Code | [`src/anomaly_detection/gmm/`](../../../src/anomaly_detection/gmm/) - reconstructed from the report, **unverified** (not run on real data); original scripts and `build_report.py` pending evidence. See its [README](../../../src/anomaly_detection/gmm/README.md) |
| Figures (standalone) | **Pending evidence** - charts exist only inside the PDF |
| Dataset | Not uploaded (already on GitHub); version/commit: pending evidence |
| Optimization Member 1 work | **Pending evidence** - nothing available to include |

## Key takeaway (from the report)
GMM beats chance (ROC-AUC 0.760 mean over 9 draws, 0.805 on seed 42) but is second-tier: Isolation Forest scored higher on all 9 draws, and GMM results vary with the sample drawn. Full-size data was not run.
