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
| GET /watch, POST /watch/{start,stop,check} | auto-watch: incident when measured stress stays above 0.30, with the models' diagnosis | done |
| GET /reports, /reports/{name} | the team PDFs | done |
| POST /diagnose | workload type (Random Forest) + anomaly flags (Isolation Forest, COPOD, GMM) on live readings | done |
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
data/             recommended_settings.csv, scenarios.json cache, trials/ (local)
```

## Assumptions made here (not from team code)
These are the only choices made in this backend; each is a setting or a short function, easy to change.
- **Stress scale for live readings:** the healthy/worst levels `build_scenarios()` takes from the V3 dataset.
- **Knob → Docker:** `cpu_cap` × VM CPUs → `--cpus`; `mem_cap` × current memory use → `--memory`;
  `io_cap` → `--blkio-weight` 10..1000; `net_cap` × `NET_BASE_MBIT` (1000) → tc rate limit.
- **Test workloads:** small Alpine loops standing in for the team's generators.
- **Auto-watch:** opens an incident on measured stress above 0.30; the diagnosis comes from the saved models. No severity is guessed.
- **Live inputs:** intensity_encoded and the two packet totals are left out (not measurable live).

## Waiting for the team (main branch)
- XGBoost (Avichal) and LightGBM (Arshita) classifiers: not on main yet; `/diagnose` will use whichever classifier scores best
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
- GroupKFold(3) on run_id: all 54 inputs 0.567 accuracy (matches the reported 0.567); live 51 inputs 0.594, macro F1 0.574.
- GMM (Avichal, `gmm_anomaly_detection.py` with his settings): seed 42, 2,000-row samples, K by BIC (7 with 46 live inputs),
  ROC-AUC vs stress 0.783; threshold = his top-10% cut on the test sample. Rerunning his script on V3 gives the same
  9-draw means as his report (GMM 0.752 vs 0.760, Isolation Forest 0.833 vs 0.836, COPOD 0.720 vs 0.720), but the seed-42
  draw differs (0.577 vs 0.805); his README says the script is a reconstruction, so this is for him to confirm.
- Severity is not predicted (it needs intensity).
