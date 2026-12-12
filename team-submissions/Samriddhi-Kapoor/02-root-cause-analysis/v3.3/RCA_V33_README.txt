HPE MUJ V3.3 - Initial Root Cause Analysis (RCA) outputs

Basis: V33_FULL_DATA_WITH_ANOMALY_LABELS.csv (42,923 rows, 126 columns).
Anomaly labels: 1,074 primary anomalies; 430 high-confidence labels.

Method: For each anomaly, compare selected raw telemetry metrics against non-anomalous records matched first by machine + workload_type + intensity; if fewer than 30 baseline samples, fall back to machine + workload_type, then machine, then global. Robust scale uses MAD when stable, else IQR/1.349, else standard deviation. Feature-level signed and absolute robust deviations are reported. Cumulative network packet counters are excluded from attribution.

Important limitations:
- Results are diagnostic leads, not causal proof or validated RCA accuracy.
- The data lacks process names/PIDs, network error/retransmission counters, disk I/O latency/queue depth and application latency/throughput, so process-level cause, network congestion, disk bottleneck and service impact cannot be confirmed.
- Dataset is a synthetic/controlled workload dataset; validate recommendations on real production telemetry before acting.
- High anomaly rate on MAC versus WIN may reflect platform/collector differences, not inherently worse machine health.
- Family summaries are feature deviations relative to matched non-anomalous baselines, which differs from the existing V3.3 family profile ratio.

Files:
RCA_V33_Anomaly_Feature_Attribution.csv: one row per anomaly-feature pair, including raw value and baseline deviation.
RCA_V33_Top5_Features_Per_Anomaly.csv: top 5 deviating metrics per anomaly.
RCA_V33_Feature_Attribution_Summary.csv: all-anomaly feature summary.
RCA_V33_Family_Attribution_Summary.csv: all-anomaly family summary.
RCA_V33_HighConfidence_Feature_Summary.csv: feature summary for high-confidence anomalies.
RCA_V33_Provisional_Cause_Candidates.csv: conservative directional-rule candidates; not confirmed causes.
RCA_V33_Cohort_Family_Profile.csv: family deviation by machine and workload type.
RCA_V33_Cohort_Summary.csv and RCA_V33_Machine_Workload_Summary.csv: anomaly rates by cohorts.
RCA_V33_Top100_HighConfidence_Records.csv: selected high-confidence records with raw telemetry.

Recommended next step: inspect top-ranked high-confidence anomaly runs and their preceding/following samples, then validate cause patterns with richer telemetry.
