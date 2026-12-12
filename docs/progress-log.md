# Development progress log

This log records work evidenced by the submitted team files. “Reported” does not mean independently reproduced.

## August 2026 — workload collection and monitoring

- Team chat records workload generation and collection planning and distribution of collector code and system/process CSVs.
- The submitted collection scripts include workload generators, a telemetry collector, and an experiment runner.
- Grafana visualization was discussed and presented; dashboard export/screenshots were not supplied with the local project folder.

## September 2026 — repository, data preparation, and early model exploration

- GitHub repository and initial project documentation were created. The visible repository history had not advanced beyond early September when inspected.
- Team chat records classification and anomaly-detection model experiments. A later short report documents temporal feature engineering and Random Forest comparisons; source classification code and run outputs remain pending.

## September–October 2026 — anomaly-detection experiments

- Team reports document distance-based, cluster-size, dendrogram, hierarchical + Isolation Forest, and final V3.3 PCA + HDBSCAN approaches.
- The supplied V3.3 source and output tables support the documented HDBSCAN result summary. The detailed report cautions that the thresholded proportions are not supervised accuracy.
- Some experiment reports refer to source scripts not included in the supplied files; those reproduction gaps remain open.

## October 2026 — V3.3 RCA outputs

- The supplied RCA files include feature attribution, cohort summaries, candidate explanations, anomaly episodes, and high-confidence records.
- The RCA README explicitly limits conclusions to diagnostic leads and notes missing telemetry required for causal or service-impact validation.

## November 2026 — documentation assignment guide

- The team guide defines per-member report deliverables and asks for source-linked metrics, denominators, limitations, and separation of completed from proposed work.

## December 2026 — safe-remediation handoff

- The December handoff identifies Avichal as Member 1, Ujjwal as Member 2, and Samriddhi as Member 3 for optimization work.
- The supplied package includes simulated recommendation review and one bounded synthetic resource-use trial. It does not establish application recovery or production remediation.
- Every member uploaded their code and results. The K-Means, cluster-size and HDBSCAN figures were reproduced from them.
- The backend connects classification, anomaly detection, root cause, the two optimisers and the safety rules, and applies fixes to its own test containers.
- The repository was arranged by project stage, with one copy of each file.
- Frontend and RAG are still to be done.
