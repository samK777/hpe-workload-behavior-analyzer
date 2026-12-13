# HPE Workload Behavior Analyzer & System Optimization Agent

When a computer slows down, its readings show *that* something is wrong but not *what* or *what to do*. This project closes that gap. It watches a machine's CPU, memory, disk and network, recognises what kind of load it is under, spots unusual behaviour, explains which readings point to the cause, and tries a safe fix that is undone if it does not help.

A team project by Arshita, Ashish Lawaniya, Avichal Khanna, Eshita, Samriddhi Kapoor and Ujjwal Kalra.

**Contents:** [How it works](#how-it-works) · [The dataset](#the-dataset) · [Main results](#main-results) · [Run it](#run-it) · [Find your way around](#find-your-way-around) · [Team](#team) · [Limits](#limits)

## How it works

```mermaid
flowchart LR
    A[Collect readings] --> B[Prepare features]
    B --> C[Recognise the load]
    B --> D[Spot unusual behaviour]
    C --> E[Explain the cause]
    D --> E
    E --> F[Choose a fix]
    F --> G[Check it is safe]
    G --> H[Apply, measure, undo if needed]
```

1. **Collect.** Scripts create eight kinds of load (normal, CPU, memory, disk, network, GPU, bursty and stress) and record the machine twice a second while they run.
2. **Prepare.** Readings are cleaned and turned into features such as a rolling average, spread and change, so a model can see how a reading moves and not only its value.
3. **Recognise the load.** Three classifiers were compared: LightGBM, XGBoost and Random Forest.
4. **Spot unusual behaviour.** Seven methods look for readings that do not fit. Each has its own idea of "unusual": far from its group (K-Means distance), in a very small group (cluster size), in a thin area (HDBSCAN), unlikely (GMM), last to join a group (dendrogram), or easy to separate (Isolation Forest, COPOD).
5. **Explain the cause.** Each anomaly is compared with normal readings from a similar situation. The readings furthest from normal are the lead to follow.
6. **Choose a fix.** A fix is six settings: limits on CPU, memory, disk and network, the number of workers, and priority. One optimiser learns which ready-made action suits a problem; the other searches for the exact settings.
7. **Check it is safe.** Safety rules test every fix against hard limits and turn back any with less than an 80% predicted chance of recovery. Those wait for a person.
8. **Apply and measure.** The backend sets the limits, measures again, and puts everything back if the machine does not recover.

The [`backend/`](backend/) joins all of this into one service with an API that a frontend can call.

## The dataset
All six people ran the same scripts on their own Mac or Windows laptop. The merged result, `ALL_MERGED_PREPROCESSED_V3.csv`, has 42,923 readings from 216 runs, with 122 columns. Whole runs are kept on one side of the train/test split (34,195 / 8,728), because readings from the same run are nearly identical and would make any model look better than it is. More in [`data/README.md`](data/README.md).

## Main results

| Stage | Result |
|---|---|
| Recognising the load | Random Forest 56.7%, LightGBM 52.5%, XGBoost 51.0% on runs the models never saw. Guessing among eight would give about 12.5%. |
| Spotting unusual behaviour | K-Means distance flags 4.69% of test readings. On all readings, HDBSCAN flags 2.50% and cluster size 2.25%. |
| Agreement with stress runs | ROC-AUC 0.783 for the dendrogram and 0.760 for GMM, where 0.5 is guessing. |
| Choosing a fix (simulated) | Of 18 cases, 11 learned actions and 13 searched settings pass the safety rules as proposed. Three more learned actions pass with a safer alternative. |
| The whole service on Windows | On three laptops its model had not seen, it caught 97% of fault time, flagged 8% of quiet time and named the fault correctly 93% of the time. |

The detectors use different samples and cut-offs, so their percentages show how much each one flags, not which is better. The service scores higher than the classifiers alone because it was trained on labelled fault tests and compares each laptop with its own usual level. Details are in [`docs/`](docs/) and [`backend/README.md`](backend/README.md).

## Run it
You need Git and Python 3.10 or newer.

**The service** (Mac or Linux):
```bash
git clone https://github.com/samK777/hpe-workload-behavior-analyzer.git
cd hpe-workload-behavior-analyzer/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python train_models.py
.venv/bin/uvicorn app.main:app --port 8000
```
Training is needed only once. Open http://localhost:8000/docs to try every endpoint. No keys or accounts are needed. Trying fixes also needs Docker, and they are practice runs until you set `AUTO_APPLY=true`. Windows commands and settings are in [`backend/README.md`](backend/README.md).

**The console** (needs Node.js 20 or newer), in a second terminal:
```bash
cd hpe-workload-behavior-analyzer/frontend
npm install
npm run dev
```
Open http://localhost:5173. Without the service running it shows recorded demo data. Details are in [`frontend/README.md`](frontend/README.md).

**One person's method**, from the repository root:
```bash
python3 -m venv .venv
.venv/bin/pip install -r src/requirements.txt
.venv/bin/python src/anomaly_detection/kmeans_distance/kmeans_distance.py
```
Each [team page](team-submissions/) ends with the command for that person's work. Scripts write their tables to the folder you run them from.

## Find your way around
Folders follow the stages above, and each file is stored once.

| Stage | Code | Reports | Outputs |
|---|---|---|---|
| 1. Collection | [`src/collection/`](src/collection/) | [`docs/data-collection.md`](docs/data-collection.md) | [`data/`](data/) |
| 2. Preprocessing | [`src/preprocessing/`](src/preprocessing/) | [`docs/preprocessing/`](docs/preprocessing/) | [`data/processed/`](data/processed/) |
| 3. Classification | [`src/classification/`](src/classification/) | [`docs/classification/`](docs/classification/) | in the reports |
| 4. Anomaly detection | [`src/anomaly_detection/`](src/anomaly_detection/) | [`docs/anomaly-detection/`](docs/anomaly-detection/) | [`results/anomaly-detection/`](results/anomaly-detection/) |
| 5. Root cause | [`src/incident_detection/`](src/incident_detection/) | [`docs/root-cause-analysis/`](docs/root-cause-analysis/) | [`results/root-cause-analysis/`](results/root-cause-analysis/) |
| 6. Optimization and safety | [`src/optimization/`](src/optimization/) | [`docs/optimization/`](docs/optimization/) | [`results/optimization/`](results/optimization/) |
| 7. Monitoring | [`src/monitoring/`](src/monitoring/) | [`docs/monitoring/`](docs/monitoring/) | Grafana dashboards |
| The service | [`backend/`](backend/) | [`backend/README.md`](backend/README.md) | |
| The console | [`frontend/`](frontend/) | [`frontend/README.md`](frontend/README.md) | |

<<<<<<< ujjwal/professional-docs
Building a frontend? Start with [`backend/API.md`](backend/API.md). For the design, see [`docs/architecture.md`](docs/architecture.md).
=======
The console talks to the service through [`backend/API.md`](backend/API.md). Adding your work? See [`CONTRIBUTING.md`](CONTRIBUTING.md). For the design, see [`docs/architecture.md`](docs/architecture.md).
>>>>>>> main

## Team
Everyone collected data, and the preprocessing is joint work. From there each person added their own part.

| Person | Main work |
|---|---|
| [Arshita](team-submissions/Arshita/README.md) | K-Means distance detection, root-cause table, LightGBM classifier |
| [Ashish Lawaniya](team-submissions/Ashish-Lawaniya/README.md) | HDBSCAN detection, whose strongest anomalies root cause explains |
| [Avichal Khanna](team-submissions/Avichal-Khanna/README.md) | GMM detection, learned actions (optimiser 1), XGBoost classifier |
| [Eshita](team-submissions/Eshita/README.md) | Cluster-size detection, anomaly explanations, dataset dashboards |
| [Samriddhi Kapoor](team-submissions/Samriddhi-Kapoor/README.md) | Safety rules, controlled container trial, optimisation handoff |
| [Ujjwal Kalra](team-submissions/Ujjwal-Kalra/README.md) | Random Forest, dendrogram detection, settings search (optimiser 2), live dashboard, backend |

## Limits
- **No confirmed anomaly labels.** Stress runs are only a stand-in, so flag rates are not accuracy.
- **Root cause is a lead, not proof.**
- **Optimiser results are simulated.** The backend measures real before-and-after readings, but only on test containers it starts itself. It never changes your own programs.
- **Few laptops.** A new one may score lower than the figures above.
- **Not finished:** there is no frontend yet, and the XGBoost and LightGBM code is not in this repository.
