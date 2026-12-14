# Backend: HPE Workload Analyser

FastAPI service that watches a machine, says what is wrong and why, finds a fix, applies it and rolls it back if it does not help.
Every decision comes from the team's own models and rules. An online AI (Groq) only words the answers in the chat.

The easiest start is `python3 start.py` in the folder above: it does everything below and opens the console.

**Building a frontend? Read [API.md](API.md)**: every endpoint, the error format and copy-paste code.

## Run
Needs Python 3.10 or newer, from a full clone of this repository (the dataset is in `data/processed/`).
```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python train_models.py                       # once, about a minute: builds models/
.venv/bin/uvicorn app.main:app --port 8000
```
On Windows use `.venv\Scripts\python` in place of `.venv/bin/python`, and `.venv\Scripts\python -m uvicorn app.main:app --port 8000`.

Open http://localhost:8000/docs to try it, or http://localhost:8000 for the console once `frontend/` is built (`npm ci && npm run build`). Settings are optional: copy `.env.example` to `.env`. Without a Supabase key history is kept in memory.
Fixes need Docker (macOS: `colima start --cpu 2 --memory 2`) and `AUTO_APPLY=true`; without it every fix is a dry run. `start.py` turns it on unless `.env` says otherwise; `start.py --practice` keeps dry runs.

Tests: `.venv/bin/python -m pytest -q` (the ones that need Docker are skipped when it is off).

## What it does
1. **Watch**: one reading per second with the team's collector.
2. **Diagnose**: is something wrong, and what (see "How /diagnose decides").
3. **Explain**: which readings are furthest from usual, and the busiest programs (`app/services/root_cause.py`).
4. **Find a fix**: Member 1's and Member 2's settings are tried in the simulator on the stress that was measured. If none reaches 80% predicted
   recovery, Member 2's optimiser searches for that stress. Member 3's rules check every candidate; if nothing passes, a person decides.
5. **Apply and check**: limits are set on the container, stress is measured for up to 2 minutes, and the fix is kept only if stress stays
   below 0.30 for 3 measurements in a row. Otherwise everything is put back.
   **It learns from the result**: when several safe fixes fit a problem, the gentlest one that still works on this computer takes over, so the program is slowed down less. This uses
   the measurements that are taken anyway and stays in `data/learned.jsonl`; delete that file to start over. See `app/services/learning.py`.

6. **Answer questions** typed in plain words (see "How /ask understands").

Steps 4 and 5 only ever touch Docker containers the agent started itself.

| Fix mode | What happens when a container is in trouble |
|---|---|
| manual | it is reported |
| approve (default) | it is reported with a checked fix, waiting for `POST /fix/apply` |
| auto | the fix is applied, measured and kept or rolled back. One try per problem |

## Whose work is where
| Part | Owner | File |
|---|---|---|
| Collector, workload generators, preprocessing | team | `src/collection/`, `src/preprocessing/` |
| Random Forest, Isolation Forest, COPOD, Windows model | Ujjwal | `app/services/diagnosis.py`, `windows_model.py` |
| GMM | Avichal | `src/anomaly_detection/gmm/` |
| K-Means distance | Arshita | `app/services/team_detectors.py` |
| Cluster size | Eshita | `app/services/team_detectors.py` |
| HDBSCAN V3.3 | Ashish | `app/services/team_detectors.py` |
| Root cause: deviation from usual | the team's RCA method | `app/services/root_cause.py` |
| Optimiser, Member 1: learned actions | Avichal | `src/optimization/safe_remediation/member1_recommended_actions.csv` (table rebuilt by Samriddhi) |
| Optimiser, Member 2: BO, GA, random search | Ujjwal | `src/optimization/config_optimizer/` |
| Safety rules, Member 3 | Samriddhi | `src/optimization/safe_remediation/` |

The scripts in `src/` are used directly, not copied, so a change there changes the backend; its tests run on every pull request. The K-Means, cluster-size and HDBSCAN scripts read a
CSV and write tables, so they were turned into functions that can score one reading; on the dataset they give exactly the numbers in the
owners' reports (5.02% / 4.69%, 966 rows, 1,074 rows), which is also tested.

**None of the team's clustering detectors raises an alarm.** Measured on three labelled Windows laptops (`eval/team_detectors.py`):

| Detector | Fault time caught | Quiet time flagged |
|---|---|---|
| The agent (laptops its model never saw) | 97% | 8% |
| HDBSCAN | 48% | 32% |
| K-Means distance | 3% | 25% |
| Cluster size | 1% | 0% |

Most of the dataset is load runs, so to them load is normal. They are shown in `/diagnose` for comparison.

**Root cause check** on the same laptops: 10 s or more into a single-resource fault it named a resource 77% of the time, and 98% of those were right.
In the rest no single reading stood out, mostly low-strength loads.

## Layout
```
app/main.py, config.py, errors.py, models.py     the app, settings, error format, request shapes
app/db.py, jobs.py                               Supabase or memory; background jobs
app/routes/       system, ask, optimise, fix     the endpoints
app/services/     features, diagnosis, windows_model, team_detectors, root_cause     reading and judging
                  optimiser, safety, remediation, containers, watcher, telemetry     fixing and watching
                  language, assistant, texts, computer, online   questions in plain words
app/core/         loads the team's own scripts from src/
workload/         the image for the agent's test workloads
train_models.py   builds models/ from the dataset
train_language.py builds only the language model again
eval/             fault test, best-version check, detector comparison
supabase/         database tables, and the function for the online AI
tests/
```

## Assumptions made here (not from team code)
These are the only choices made in this backend; each is a setting or a short function, easy to change.
- **Stress scale for live readings:** the healthy/worst levels `build_scenarios()` takes from the V3 dataset.
- **What a cap means:** the optimiser's own definition, stress left = stress x cap. Each limit is set at the reading that has that stress; a resource
  that is not under stress is left alone.
- **Setting to Docker:** `cpu_cap` `--cpus`; `mem_cap` the program is told to shrink, then `--memory`; `io_cap` cgroup `io.max`;
  `net_cap` a tc rate limit; `workers` number of worker processes; `priority` `--cpu-shares` (priority of normal work, so the container gets less).
- **Test workloads:** the team's generators in a container, except network (the team's one only talks to itself) and memory (it cannot give
  memory back, so any limit would kill it).
- **Scenario and severity of a container:** the resources above 0.30, and the closest of the dataset's three levels.
- **Auto-watch:** opens an incident after 3 high checks. No severity is guessed for this machine.
- **Usual level (Windows):** median of the last 30 minutes.
- **Staged rules in /diagnose:** 6 of 10 seconds, 20 s of history for naming, memory alarm off on macOS.
- **Live inputs:** intensity_encoded and the two packet totals are left out (not measurable live).
- **Root cause:** changes smaller than a fixed step (for example 5 points of CPU, 8 MB/s of disk) do not count as unusual.

## How /diagnose decides
### On Windows
One Random Forest trained on real fault tests from Windows laptops (`app/services/windows_model.py`, `data/fault_test/`):
1. **What is usual here?** The median CPU, memory and swap of the laptop's last 30 minutes. The model sees the difference from
   that, so a laptop that always sits at 80% memory is not called a memory problem.
2. **Is something wrong, and what?** The model names a fault, or CPU stress is at or above 0.30, for 6 of the last 10 seconds.
   The most common name wins.
3. **Which fix?** The optimiser scenario for that workload.

Each laptop scored by a model that never saw it (`eval/check_best.py`):

| Laptop | Alarms that were real | Fault time caught | Quiet time flagged | Fault named correctly |
|---|---|---|---|---|
| 1 (network step left out: the old one was invisible to Windows) | 94% | 95% | 3% | 95% |
| 2 (8 GB) | 95% | 97% | 3% | 96% |
| 3 (about 80% memory in use all the time) | 75% | 99% | 19% | 89% |
| Average | 88% | 97% | 8% | 93% |
| Average with the V3 models instead | 79% | 93% | 26% | 78% |

The settings were chosen on these same three laptops, so a new laptop may score lower. On the V3 Windows recordings (a fourth
laptop, other load strengths, recordings that start in the middle of the load) it flagged normal runs 12% of the time and named 53% to
73% of each fault type right, except network, which is invisible in V3.
Limits: it cannot name GPU load; high memory that has lasted over about 15 minutes starts to count as usual; right after the
backend starts it has not yet seen what is usual.

**Adding a laptop:** `eval/fault_test.py fetch`, `eval/fault_test.py add FILE`, `train_models.py`, `eval/check_best.py`.

### On macOS and Linux
Each model does the job it did best in the labelled fault test (`eval/fault_test.py`):
1. **Is something wrong?** Isolation Forest trained on the team's normal rows, or Random Forest naming disk, stress or
   (not on macOS) memory, or CPU stress at or above 0.30. It must hold for 6 of the last 10 seconds.
2. **What is it?** The Random Forest that raised the alarm (disk, stress, memory); for the rest, a second Random Forest that
   also sees the last 20 seconds, which is what separates cpu from bursty.
   CPU that rose once and stayed at 60% or more for 10 s is cpu, so a load that has just started is not called bursty.
3. **Which fix?** The optimiser scenario for that workload, only when step 1 found a problem.

COPOD, GMM, the Isolation Forest fit on all rows and the three clustering detectors are reported but cannot raise an alarm.

| Checked on | Alarms that were real | Fault time caught | Quiet time flagged | Fault named correctly |
|---|---|---|---|---|
| Windows laptop 1, round 1 (rules chosen here) | 96% | 81% | 1.8% | 82% |
| Windows laptop 1, round 2 | 96% | 81% | 2.2% | 82% |
| Mac (memory rule chosen here) | 94% | 83% | 3.8% | 98% |

V3 runs the models never saw (GroupKFold(3) on run_id, 216 runs): normal runs flagged 11% of the time on Windows and 3%
on Mac; faults named correctly 75% of the time (Random Forest alone: 64%). On whole recording sessions the models never
saw, which is closer to a new laptop, it is 65%.
Known gap: memory faults on Mac are missed. The Mac result is from one laptop on battery.

**Keeping the best version:** run `.venv/bin/python eval/check_best.py` after any change to models or rules (about 5 minutes).
It scores the change on V3 runs and on Windows laptops the models never saw, and fails if anything is worse than `eval/best_score.json`.

## How /ask understands
1. **Which language?** Hindi by its letters, Hinglish by common words, English by the words the examples use. Anything else is another language.
2. **What is wanted?** Our own model (`app/services/language.py`): TF-IDF of words and letter groups, then logistic regression, trained in a few seconds on 582
   sentences in `data/language/examples.txt`. It knows 12 meanings.
3. **What is the answer?** `assistant.py` reads the machine and runs the same diagnosis as `/diagnose`. The sentences are written by hand in three languages (`texts.py`).
4. **What can be done?** A button that calls a normal endpoint. `/ask` itself changes nothing.

| Measured on | Right |
|---|---|
| 141 sentences in `data/language/check.txt`, never used for training | 91% |
| of these, Hindi and Hinglish | 27 of 28 |
| 5-fold cross-validation on the examples (harder: each example is meant to be different) | 67% |

All sentences were written for this project, so real users may score lower. To teach it more, add lines to `examples.txt` and run `train_language.py` (a few seconds).

**The online AI (Groq).** It writes the answers, in any language. The backend sends the question, our own checked answer and, where needed, a sheet of measured facts (`computer.py`) to the
function `supabase/functions/answer`, which holds the Groq key, so no key is needed on any computer. It never decides anything: buttons, the diagnosis and whether a program may be closed come
from our own code, and a sentence about this computer with a number that is not in the facts is left out. After a failure it is left alone for half a minute and our own answer is given.
`ONLINE_AI=false` switches it off. To host your own: `supabase functions deploy answer --no-verify-jwt`, set the secret `GROQ_API_KEY`, and point `ONLINE_AI_URL` to it.

## Known limits
- XGBoost (Avichal) and LightGBM (Arshita) classifiers are not in the repository. On the same folds they scored below Random Forest (0.510 and 0.525
  against 0.567).
- Optimiser and safety predictions are simulated. The before and after of a fix is measured, but only on synthetic test workloads, not on real services.
- Strong memory pressure (measured stress of about 0.7 or more) does not reach 80% predicted recovery, so it waits for a person.
- The API has no login. It listens on this machine only; do not put it on a network as it is.
- The whole service has been run on one real Windows laptop so far; its Windows model was tested on recordings from three.

## Saved models (models/, not in git)
`.venv/bin/python train_models.py` (about 1 minute) rebuilds them from `ALL_MERGED_PREPROCESSED_V3.csv` using the settings in the team's scripts. The scores are kept in `data/scores.json` and measured again when the data or the code changes, or with `--scores`:
Random Forest (train_classifiers_groupkfold.py), Isolation Forest + COPOD (anomaly_detection_iforest_copod.py).
- The scaler preprocess.py fitted was never saved; it is rebuilt from the train split and checked against the CSV (max difference 3e-12).
- Live features: the team collector (`src/collection/hpe_collector.py`) + `preprocess.add_rolling_features`, unchanged.
- 3 inputs left out because a live machine can't supply them: intensity_encoded, network_packets_sent/recv.
- GroupKFold(3) on run_id: all 54 inputs 0.567 accuracy (matches the reported 0.567); live 51 inputs 0.594, macro F1 0.574;
  with 20 s of history 0.710, macro F1 0.697.
- GMM (Avichal, `gmm_anomaly_detection.py` with its own settings): seed 42, 2,000-row samples, K by BIC (7 with 46 live inputs),
  ROC-AUC vs stress 0.783; threshold = its top-10% cut on the test sample. Rerunning the script on V3 gives the same
  9-draw means as the report (GMM 0.752 vs 0.760, Isolation Forest 0.833 vs 0.836, COPOD 0.720 vs 0.720), but the seed-42
  draw differs (0.577 vs 0.805); the script is rebuilt from the report.
- Severity is not predicted (it needs intensity).
