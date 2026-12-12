# HPE Workload Behavior Analyzer & System Optimization Agent

Watches a machine's telemetry, recognises what kind of load it is under, spots unusual behaviour, explains which readings caused it, and tries a safe fix that is undone if it does not help.

A team project by Arshita, Ashish Lawaniya, Avichal Khanna, Eshita, Samriddhi Kapoor and Ujjwal Kalra.

## Start here
| I want to | Go to |
|---|---|
| run the service | [`backend/README.md`](backend/README.md) |
| connect a frontend | [`backend/API.md`](backend/API.md) |
| see how the parts fit together | [`docs/architecture.md`](docs/architecture.md) |
| see who did what | [`docs/team-contributions.md`](docs/team-contributions.md) |
| add my work | [`CONTRIBUTING.md`](CONTRIBUTING.md) |

## Layout
Folders follow the project's stages. Each file is stored once.

| Stage | Code | Reports | Outputs |
|---|---|---|---|
| 1. Collection | [`src/collection/`](src/collection/) | [`docs/data-collection.md`](docs/data-collection.md) | [`data/`](data/) |
| 2. Preprocessing | [`src/preprocessing/`](src/preprocessing/) | [`docs/preprocessing/`](docs/preprocessing/) | [`data/processed/`](data/processed/) |
| 3. Classification | [`src/classification/`](src/classification/) | [`docs/classification/`](docs/classification/) | in the reports |
| 4. Anomaly detection | [`src/anomaly_detection/`](src/anomaly_detection/), one folder per method | [`docs/anomaly-detection/`](docs/anomaly-detection/) | [`results/anomaly-detection/`](results/anomaly-detection/) |
| 5. Root cause | [`src/incident_detection/`](src/incident_detection/) | [`docs/root-cause-analysis/`](docs/root-cause-analysis/) | [`results/root-cause-analysis/`](results/root-cause-analysis/) |
| 6. Optimization | [`src/optimization/`](src/optimization/) | [`docs/optimization/`](docs/optimization/) | [`results/optimization/`](results/optimization/) |
| 7. Monitoring | [`src/monitoring/`](src/monitoring/) | [`docs/monitoring/`](docs/monitoring/) | Grafana dashboards |
| The service | [`backend/`](backend/) | [`backend/API.md`](backend/API.md) | |

`team-submissions/<Name>/README.md` explains each person's work in the same format: files, method, results, use in the final system and limits.

## Run a script from `src/`
From the repository root:
```bash
python -m venv .venv
.venv/bin/pip install -r src/requirements.txt
.venv/bin/python src/anomaly_detection/dendrogram/dendrogram_anomaly_detection.py data/processed/ALL_MERGED_PREPROCESSED_V3.csv
```
The K-Means, cluster-size, HDBSCAN and hierarchical scripts find the dataset themselves. Scripts write their output tables to the folder you run them from.

## What the numbers mean
- The dataset has no confirmed anomaly labels. A detector's percentage is how much it flagged, not its accuracy.
- Root-cause output is a lead, not proof of the cause.
- Optimiser results are simulated. The backend measures real before-and-after readings, but only on test containers it starts itself.
- There is no frontend in this repository yet.

## Data and sharing
Telemetry can contain host and process details. Do not add new raw data, identifiers, credentials, chat exports or virtual environments without review. See [`data/README.md`](data/README.md).
