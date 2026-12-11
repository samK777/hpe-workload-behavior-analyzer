# GMM Anomaly Detection (HPE workload analyser)

Gaussian Mixture Model anomaly detector, compared with Isolation Forest and COPOD, on a 2,000-row stratified test sample.

## Submission checklist
| Item | Status |
|---|---|
| Report | Included: `report/GMM_Anomaly_Detection.pdf` |
| Results | Included: `results/` (copied from the report, nothing re-computed) |
| Run settings | Included: `RUN_SETTINGS.md` (dataset hash, library versions: pending evidence) |
| Code | `code/gmm_anomaly_detection.py` - reconstructed from the report, **unverified** (not run on real data); original scripts and `build_report.py` pending evidence. See `code/README_CODE.md` |
| Figures (standalone) | **Pending evidence** - charts exist only inside the PDF |
| Dataset | Not uploaded (already on GitHub); version/commit: pending evidence |
| Optimization Member 1 work | **Pending evidence** - nothing available to include |

## Key takeaway (from the report)
GMM beats chance (ROC-AUC 0.760 mean over 9 draws, 0.805 on seed 42) but is second-tier: Isolation Forest scored higher on all 9 draws, and GMM results vary with the sample drawn. Full-size data was not run.
