# Run settings (as stated in the report)

| Item | Value |
|---|---|
| Dataset file | ALL_MERGED_PREPROCESSED_V3_2.csv (already on GitHub - NOT re-uploaded) |
| Dataset version / commit hash / checksum | **pending evidence** |
| Full split sizes | train 42,923 rows; test 8,728 rows |
| Sample used | stratified by 8 workload types; 2,000 train rows (2,001 after rounding, fit only) + 2,000 test rows (scoring) |
| Main seed | 42 (fixed before results seen); repeat draws seeds 0-7 |
| Features | 47 scaled columns; gpu_percent columns and 2 running-total packet columns excluded |
| Model | sklearn-style Gaussian Mixture (EM), full covariance, reg_covar = 0.001, best of 3 random starts |
| K selection | BIC over K = 2..15 (chosen K = 4 on main draw) |
| Anomaly score | negative log-likelihood (`score_samples`); top 10% flagged |
| Comparators | Isolation Forest (200 trees), COPOD (own implementation) |
| Runtime | whole study < 2 minutes (as reported) |
| Python / library versions, OS, hardware | **pending evidence** |
| Scripts | original scripts pending evidence; reconstructed script in `src/anomaly_detection/gmm/` (unverified) |
