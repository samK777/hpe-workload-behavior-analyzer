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
8. **Apply and measure.** The backend sets the limits, measures again, and puts everything back if the machine does not recover. The app remembers the result, so next time it can use the gentlest safe fix that worked on this computer.

The [`backend/`](backend/) joins all of this into one service, and the [`frontend/`](frontend/) is its console: live charts, incidents, fixes, and a page where you ask questions in plain words.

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
There are two ways. Both open the same console, and neither needs keys.

| | 1. In the browser | 2. On your own computer |
|---|---|---|
| You need | a free GitHub account | [Python](https://www.python.org/downloads/release/python-31210/) 3.10 to 3.13 |
| It watches | a machine GitHub lends you | your own computer |
| Tests and fixes | ready to use | need [Docker Desktop](https://www.docker.com/products/docker-desktop). If it is missing, the app installs it after you say yes |

### 1. In the browser
Press the button, then **Create codespace**. The first time takes a few minutes, because GitHub prepares a new machine. The console then opens by itself. Open the same codespace again next time, and it starts much faster.

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/samK777/hpe-workload-behavior-analyzer)

### 2. On your own computer
**Windows**: one small file does everything.

[![Download for Windows](https://img.shields.io/badge/Download_for_Windows-0B6E5F?style=for-the-badge)](https://github.com/samK777/hpe-workload-behavior-analyzer/releases/latest/download/start.bat)

1. Press the button to download `start.bat`.
2. Double-click the downloaded file. If Windows blocks it, choose *More info*, then *Run anyway*.

It downloads the project, offers to install Python if it is missing, sets everything up, opens the console and puts an icon on the desktop. The first start also asks if it may install Docker, with the part of Windows that Docker needs (WSL). That happens in the background. Windows asks for permission, and may have to restart once; the app then opens by itself.

**Mac or Linux**: paste this line in Terminal. It downloads the project into your home folder, sets everything up and opens the console.
```bash
curl -fsSL https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/install.sh | bash
```

You download and set it up **once**. The first start takes a few minutes.

- **Every time after that:** double-click the **Workload Behavior Analyzer** icon on the desktop (Windows), or `start.command` in the project folder (Mac). If a Mac blocks it, right-click it and choose *Open*.
- **Stop:** press Ctrl+C in its window.
- **Update**, only when you want a newer version: double-click the downloaded `start.bat` again on Windows, or paste the same line again on a Mac or Linux.
- **Prefer one line on Windows?** In PowerShell: `irm https://raw.githubusercontent.com/samK777/hpe-workload-behavior-analyzer/main/install.ps1 | iex`
- **Already have the project?** Run `python3 start.py` in its folder (`py start.py` on Windows).

The chat's answers are written by [Groq](https://groq.com), an online AI, from what the app measured. Your question, the readings, facts about the computer such as its processor and free disk space, and the names of the busiest programs are sent. A small mark under each answer says who wrote it. Without internet the app's own answers are the fallback. `ONLINE_AI=false` in `backend/.env` switches it off. If something goes wrong, the console says what happened in plain words, tries again by itself where that is safe, and otherwise shows a **Try again** button.

### Using it
Open *Ask in plain words* and type in English, Hindi or Hinglish:

| You type | What happens |
|---|---|
| "why is my laptop slow?" | it reads the machine, says what is wrong and names the busiest program |
| "start a cpu test" | it offers a button that starts a heavy load in a closed container |
| "fix it" | it picks a safe fix, applies it and shows the stress drop in the live chart |
| "pehle jaisa kar do" | it offers to undo the fix |

While it works, one line shows what it is doing, such as "Comparing the readings with normal ones". Press it to see every step and its result. Typing never changes anything by itself. A change needs a click, and fixes only touch test containers the project started. Running the parts by hand, and all settings, are in [`backend/README.md`](backend/README.md) and [`frontend/README.md`](frontend/README.md).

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

The console talks to the service through [`backend/API.md`](backend/API.md). For the design, see [`docs/architecture.md`](docs/architecture.md).

<details>
<summary>For developers: run one person's method by itself</summary>

From the repository root:
```bash
python3 -m venv .venv
.venv/bin/pip install -r src/requirements.txt
.venv/bin/python src/anomaly_detection/kmeans_distance/kmeans_distance.py
```
Each [team page](team-submissions/) ends with the command for that person's work. Scripts write their tables to the folder you run them from.
</details>

## Team
Everyone collected data, and the preprocessing is joint work. From there each person added their own part.

| Person | Main work |
|---|---|
| [Arshita](team-submissions/Arshita/README.md) | K-Means distance detection, root-cause table, LightGBM classifier |
| [Ashish Lawaniya](team-submissions/Ashish-Lawaniya/README.md) | HDBSCAN detection, whose strongest anomalies root cause explains, first version of the console |
| [Avichal Khanna](team-submissions/Avichal-Khanna/README.md) | GMM detection, learned actions (optimiser 1), XGBoost classifier |
| [Eshita](team-submissions/Eshita/README.md) | Cluster-size detection, anomaly explanations, dataset dashboards |
| [Samriddhi Kapoor](team-submissions/Samriddhi-Kapoor/README.md) | Hierarchical + Isolation Forest experiment, documentation integration, Safety rules, controlled container trial, optimisation handoff |
| [Ujjwal Kalra](team-submissions/Ujjwal-Kalra/README.md) | Random Forest, dendrogram detection, settings search (optimiser 2), live dashboard, Windows fault model, backend |

## Limits
- **No confirmed anomaly labels.** Stress runs are only a stand-in, so flag rates are not accuracy.
- **Root cause is a lead, not proof.**
- **Optimiser results are simulated.** The backend measures real before-and-after readings, but only on test containers it starts itself. It never changes your own programs.
- **Few laptops.** A new one may score lower than the figures above.
- **Simple questions only.** Without Groq the chat knows twelve kinds of question. It understood 91% of 141 test sentences it had not seen, all written for this project, so real users may score lower. Groq can make mistakes, and its free limit is shared by everyone who uses the project.
- **One computer, no login.** The service listens only on the computer it runs on.
- **Not finished:** the XGBoost and LightGBM code is not in this repository.
