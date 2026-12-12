# Backend: HPE Workload Analyser optimisation agent

FastAPI service that does the judging and fixing. Every decision comes from the team's own models.
See `../BACKEND_PLAN.md` for the full plan.

## Run
```bash
cd backend
cp .env.example .env            # add SUPABASE_SERVICE_ROLE_KEY; without it data is kept in memory
.venv/bin/uvicorn app.main:app --port 8000
```
API docs: http://localhost:8000/docs. Tests: `.venv/bin/python -m pytest -q`.
Real fixes need Docker: `colima start --cpu 2 --memory 2`.

## Endpoints
| Endpoint | Does | Status |
|---|---|---|
| GET /health | server, database and dataset check | done |
| GET /telemetry/latest | live psutil readings + stress 0..1 per resource | done |
| GET /scenarios | stress levels per scenario/severity from the V3 dataset | done |
| GET /recommendations | best settings from the full study (simulated) | done |
| POST /optimise → job_id | BO / GA / random for one scenario + severity (simulated) | done |
| GET /jobs/{id} | progress ("40 of 150") and result | done |
| GET /optimise/{id}/trials | trial history in trial_log.csv format | done |
| POST /workloads, GET /workloads, DELETE /workloads/{id} | agent-owned Docker test workloads (cpu, memory, disk, network) | done |
| GET /workloads/{id}/stress | measured stress of one container | done |
| POST /fix/apply | safety check → apply → measure → keep or roll back (dry run unless AUTO_APPLY=true) | done |
| POST /fix/rollback | undo one fix or the last one | done |
| GET /fix/status, /fixes, /incidents | settings and history | done |
| POST /incidents | record a problem a person reported, with live readings | done |
| GET /watch, POST /watch/{start,stop,check} | auto-watch: incident when the staged diagnosis or measured stress (0.30) stays high, with the diagnosis | done |
| GET /reports, /reports/{name} | the team PDFs | done |
| POST /diagnose | is something wrong, what is it, which scenario fits: staged, see "How /diagnose decides" | done |
| GET /models | how and on what the saved models were trained, with their scores | done |

`simulated: true` = optimiser prediction. `simulated: false` = real reading or measured fix.

## Layout
```
app/main.py       app + routes      app/config.py   knobs, safe ranges, flags
app/routes/       system, optimise, fix
app/services/     optimiser (wraps core), telemetry, remediation (Docker)
app/core/         team scripts, unchanged: member2_config_optimizer.py, hpe_collector.py, preprocess.py,
                  gmm_anomaly_detection.py
app/services/     + features (live V3-style features), diagnosis (saved models)
train_models.py   builds models/*.pkl from the V3 dataset (about 1 minute)
app/db.py         Supabase or in-memory     app/jobs.py   background jobs
supabase/migrations/   SQL for jobs, incidents, fixes, rollbacks, optimiser_results (RLS on)
data/             fault_test/ (Windows laptop recordings), recommended_settings.csv, scenarios.json cache, trials/ (local)
```

## Assumptions made here (not from team code)
These are the only choices made in this backend; each is a setting or a short function, easy to change.
- **Stress scale for live readings:** the healthy/worst levels `build_scenarios()` takes from the V3 dataset.
- **Knob → Docker:** `cpu_cap` × VM CPUs → `--cpus`; `mem_cap` × current memory use → `--memory`;
  `io_cap` → `--blkio-weight` 10..1000; `net_cap` × `NET_BASE_MBIT` (1000) → tc rate limit.
- **Test workloads:** small Alpine loops standing in for the team's generators.
- **Auto-watch:** opens an incident when the staged diagnosis alarms or measured stress is above 0.30, 3 checks in a row. No severity is guessed.
- **Usual level (Windows):** median of the last 30 minutes.
- **Staged rules in /diagnose:** 6 of 10 seconds, 20 s of history for naming, memory alarm off on macOS.
- **Live inputs:** intensity_encoded and the two packet totals are left out (not measurable live).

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

COPOD, GMM and the Isolation Forest fit on all rows are reported but cannot raise an alarm.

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

## Waiting for the team (main branch)
- XGBoost (Avichal) and LightGBM (Arshita) classifiers: not on main yet. On the same folds they scored below
  Random Forest (0.510 and 0.525 vs 0.567), so they go in only if they pass `eval/check_best.py`
- Open anomaly PRs (Arshita KMeans, Ashish HDBSCAN, Eshita): added the same way once merged
- Member 3 rule checks → `remediation.safety_check()`
- Team workload generators → replace the stand-in test containers
- `workers` and `priority` are not enforced on containers (reported in every fix result)
- Supabase: tables exist (RLS on); add `SUPABASE_SERVICE_ROLE_KEY` to `.env` to use them (without it, history is kept in memory)

## Saved models (models/, not in git)
`.venv/bin/python train_models.py` (about 1 minute) rebuilds them from `ALL_MERGED_PREPROCESSED_V3.csv` using Ujjwal's own settings:
Random Forest (train_classifiers_groupkfold.py), Isolation Forest + COPOD (anomaly_detection_iforest_copod.py).
- The scaler preprocess.py fitted was never saved; it is rebuilt from the train split and checked against the CSV (max difference 3e-12).
- Live features: the team collector (`app/core/hpe_collector.py`) + `preprocess.add_rolling_features`, unchanged.
- 3 inputs left out because a live machine can't supply them: intensity_encoded, network_packets_sent/recv.
- GroupKFold(3) on run_id: all 54 inputs 0.567 accuracy (matches the reported 0.567); live 51 inputs 0.594, macro F1 0.574;
  with 20 s of history 0.710, macro F1 0.697.
- GMM (Avichal, `gmm_anomaly_detection.py` with his settings): seed 42, 2,000-row samples, K by BIC (7 with 46 live inputs),
  ROC-AUC vs stress 0.783; threshold = his top-10% cut on the test sample. Rerunning his script on V3 gives the same
  9-draw means as his report (GMM 0.752 vs 0.760, Isolation Forest 0.833 vs 0.836, COPOD 0.720 vs 0.720), but the seed-42
  draw differs (0.577 vs 0.805); his README says the script is a reconstruction, so this is for him to confirm.
- Severity is not predicted (it needs intensity).
