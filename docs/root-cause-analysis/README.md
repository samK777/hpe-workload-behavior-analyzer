# Root-cause analysis (RCA)

The supplied V3.3 RCA README states an input of 42,923 rows and 126 columns with 1,074 primary and 430 high-confidence labels. It describes matching each anomaly to non-anomalous baselines first by machine + workload type + intensity, then falling back to machine + workload, machine, and global cohorts when fewer than 30 baseline records are available. Feature deviations use MAD, then IQR/1.349, then standard deviation fallback. Cumulative network packet counters are excluded from attribution.

Outputs are under `results/root-cause-analysis/v3.3/`, including feature-level attribution, top five features per anomaly, family summaries, cohort profiles, provisional candidates, anomaly episodes, and selected high-confidence records.

These outputs are diagnostic leads, not validated causal explanations. The supplied README notes missing process/PID linkage, network error/retransmission counters, disk latency/queue depth, and application latency/throughput. Platform/collector differences may influence MAC-vs-WIN comparisons. The full labeled 126-column RCA input is not included here.
