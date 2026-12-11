# HPE Workload Behavior Analyzer & System Optimization Agent

An experimental project for collecting workload telemetry, studying workload behavior, detecting unusual observations, investigating diagnostic signals, and prototyping constrained remediation.

## Current project status

The repository now includes collection code, processed telemetry, several anomaly-detection experiments, V3.3 HDBSCAN and RCA outputs, and a safe-remediation prototype with a bounded synthetic resource-use trial. It does **not** yet demonstrate production remediation, application recovery, or a complete frontend/backend service. See [project status](docs/project-overview.md) and the [architecture](docs/architecture.md).

## Workflow

Workload generation → telemetry collection → preprocessing and feature engineering → workload classification and anomaly-detection experiments → root-cause analysis (RCA) → constrained optimization/remediation prototype → controlled evaluation.

The anomaly labels are unsupervised score thresholds; the dataset does not provide ground-truth fault labels. Detection proportions and proxy evaluations must not be described as supervised anomaly accuracy. RCA outputs are diagnostic associations and candidate explanations, not causal proof. Optimization outputs are simulated or bounded synthetic trials unless a report explicitly documents otherwise.

## Repository guide

- [`src/collection/`](src/collection/) — telemetry collector, experiment runner, workload generators.
- [`data/`](data/) — committed source metrics and versioned processed datasets; see [`data/README.md`](data/README.md).
- [`src/anomaly_detection/`](src/anomaly_detection/) and [`docs/anomaly-detection/`](docs/anomaly-detection/) — detection scripts, reports, and evidence.
- [`results/anomaly-detection/`](results/anomaly-detection/) — V3.3 generated tables.
- [`results/root-cause-analysis/`](results/root-cause-analysis/) — RCA tables and method notes.
- [`src/optimization/`](src/optimization/) — safe-remediation prototype and trial records.
- [`team-submissions/`](team-submissions/) — per-person handoff folders for upcoming reviewed contributions.
- [`docs/team-contributions.md`](docs/team-contributions.md) and [`docs/progress-log.md`](docs/progress-log.md) — owners, status, and project chronology.

## Reproduction

The collection and analysis scripts are submitted artifacts. Some scripts retain machine-specific paths or assumptions from the original run. Review each script's header and its linked report before running it; the project does not yet provide a single environment lockfile or one-command end-to-end reproduction. See [`CONTRIBUTING.md`](CONTRIBUTING.md) for how to add verified work.

## Data and sharing

Telemetry can contain host/process details. Only use the committed datasets for project work and do not add new raw data, identifiers, credentials, chat exports, virtual environments, or machine-specific metadata without review and approval. Large datasets should be versioned deliberately and documented in `data/README.md`.
