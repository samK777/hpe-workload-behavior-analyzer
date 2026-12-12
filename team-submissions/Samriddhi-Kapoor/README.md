# Samriddhi Kapoor — team submissions

This folder contains copies of my submitted workstreams so they are visible together in the same per-person layout used by the team. Canonical versions remain in the project source, documentation, and results folders.

## 01 — Hierarchical Clustering + Isolation Forest

- `code/` contains the supplied Isolation Forest and hierarchical + Isolation Forest scripts.
- `evidence/` contains the experiment report.
- Shared input dataset: [processed V3 dataset](../../data/processed/ALL_MERGED_PREPROCESSED_V3.csv).

## 02 — Root-cause analysis

- `v3.3/` contains the supplied feature-attribution, cohort, candidate-cause, anomaly-episode, and high-confidence output tables and the RCA README.
- Canonical outputs: [results/root-cause-analysis/v3.3](../../results/root-cause-analysis/v3.3).
- The RCA generation script and full 126-column labeled input were not included in the provided files, so full reproduction remains pending.

## 03 — Optimization Member 3

- `safe-remediation-prototype/` contains the structured-plan prototype, recommendation review adapters, trial controller, safety checks, examples, and trial records.
- `evidence/` contains the optimization proposal and team handoff.
- Status: prototype and bounded synthetic resource-use trial. No LLM provider was called and no production workload was changed.

## Canonical documentation

- [Team contribution map](../../docs/team-contributions.md)
- [Architecture](../../docs/architecture.md)
- [Optimization status](../../docs/optimization/README.md)

Keep these copies aligned with the canonical versions when reviewed changes are merged. The large shared dataset is linked, not duplicated.
