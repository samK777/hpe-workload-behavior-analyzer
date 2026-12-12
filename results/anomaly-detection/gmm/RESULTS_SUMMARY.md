# GMM anomaly detection - results summary

Source: every number below is copied from `docs/anomaly-detection/evidence/gmm-report.pdf`.
No number was re-computed or estimated. Anything not stated in the report is marked **pending evidence**.

## Headline (main draw, seed 42, 2,000 test rows)
- Flagged: 200 of 2,000 (top 10% of negative log-likelihood; operating point chosen, not learned)
- BIC-selected K = 4 (component C3 is effectively empty: 0.6% of train rows, 0 test rows)
- ROC-AUC vs stress proxy: **0.805** (main draw) / **0.760** mean over 9 draws (range 0.662-0.805, spread 0.054)
- Isolation Forest: 0.845 (main), 0.836 (9-draw mean); beat GMM on all 9 draws
- COPOD: 0.743 (main), 0.720 (9-draw mean); GMM beat it on 7 of 9
- Overlap of GMM-flagged rows: 60.5% also flagged by Isolation Forest, 52.0% by COPOD (about 10% by chance)
- Cluster vs label agreement: workload ARI 0.03 / NMI 0.07; machine ARI 0.16 / NMI 0.16; intensity ARI 0.05
- Stress ROC-AUC within Windows only 0.767; within Mac only 0.893

## Caveats stated in the report
- Stress is an imperfect stand-in; there are no true anomaly labels (no accuracy can be computed)
- Seed 42 is the best draw for GMM, so 0.805 is optimistic; use the 9-draw mean
- Bell-shaped assumption is a poor fit for skewed disk/network columns (not tested with transformed columns)
- Only 2,000-row samples were run; the full set (42,923 train / 8,728 test) was NOT run
- COPOD is a custom implementation (pyod unavailable), so values may differ from pyod
- intensity_encoded_scaled is one of the 47 features (not tested removed)
- Earlier project scripts still use network_packets_sent / network_packets_recv (effect unchecked)

## Files
In this folder: `detector_comparison.csv`, `flag_rates.csv`, `components_K4.csv`, `sensitivity.csv`, `repeat_draws_bic_K.csv`
