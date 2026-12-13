# Connecting a frontend

Start the backend (see [README.md](README.md)), then call `http://localhost:8000`. Everything is JSON over plain HTTP: no login, no
keys, no SDK. Any page on this machine may call it, on any port (React, Vue, Streamlit). For another address add it to `CORS_ORIGINS` in `.env`.

Try every endpoint in the browser at http://localhost:8000/docs. A typed client can be generated from http://localhost:8000/openapi.json.

## The five calls a home screen needs
| When | Call |
|---|---|
| on load, to fill drop-downs | `GET /options` |
| every 5 s | `GET /overview` |
| every 1 to 2 s, for live charts | `GET /telemetry/history?seconds=300` |
| the Fix button | `POST /fix/apply`, then `GET /jobs/{job_id}` every second |
| the Undo button | `POST /fix/rollback` |

```js
const API = "http://localhost:8000";

async function call(method, path, body) {
  const r = await fetch(API + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json();
  if (!r.ok) throw Object.assign(new Error(data.error.message), data.error);   // every error has this shape
  return data;
}

async function waitFor(jobId, onProgress) {
  for (;;) {
    const job = await call("GET", `/jobs/${jobId}`);
    if (job.status === "done") return job.result;
    if (job.status === "failed") throw new Error(job.error);
    onProgress?.(job.progress);                       // { done: 12, total: 120, text: "12 of 120" }
    await new Promise((ok) => setTimeout(ok, 1000));
  }
}

const home = await call("GET", "/overview");
console.log(home.diagnosis?.summary);                 // "Something looks wrong: disk load (Disk writing is 420 MB/s, usually 3)."

const { job_id } = await call("POST", "/fix/apply", { container: "42b7cbdb3485" });
const result = await waitFor(job_id, (p) => console.log(p?.text));
console.log(result.recovered, result.recovery_time_s);
```

```python
import requests                                        # Streamlit or any Python frontend
API = "http://localhost:8000"
print(requests.get(f"{API}/overview", timeout=30).json()["diagnosis"])
```

## Errors
Always the same shape, with a normal HTTP status:
```json
{"error": {"code": "needs_review", "message": "a sentence you can show", "details": null}}
```
| Status | `code` | Meaning |
|---|---|---|
| 404 | `not_found` | no such job, fix, incident, report or container |
| 422 | `invalid_input` | `details` lists each wrong field: `[{"field": "severity", "problem": "..."}]` |
| 422 | `unsafe_settings` | settings outside the safe ranges; `details.problems` says which |
| 403 | `not_allowed` | the container was not started by the agent |
| 409 | `needs_review` | no fix passed the safety rules. Show `message`; to go ahead send the same request with `approve_review: true` |
| 409 | `no_problem` | nothing in that container is too high |
| 409 | `conflict` | already rolled back, or the container is not running |
| 503 | `collecting` | first 10 seconds after a start; retry after `details.try_again_in_s` |
| 503 | `models_missing` | `train_models.py` has not been run |
| 503 | `docker_unavailable` | Docker cannot be used; everything except workloads and fixes still works. `details.reason`: `not_installed`, `not_running`, `not_allowed`, `wrong_mode`, `no_answer`, `build_failed` or `failed` |
| 503 | `database_unavailable` | Supabase did not answer |
| 500 | `internal_error` | a bug; the backend log has the details |

**Trying again.** Reading calls and questions may be repeated at any time. The console repeats them by itself after `internal_error`, `database_unavailable` or a lost connection. `docker_unavailable` with `not_running` means nothing was changed, so that call may be repeated too. Any other action is only repeated when the person presses a button. The texts people see are in [`frontend/src/lib/problems.ts`](../frontend/src/lib/problems.ts).

**A fix that meets a problem** is put back, and its result says why in `problem`. If Docker stopped and the old settings could not be put back, the result has `rollback_error` and the fix stays `kept`, so `POST /fix/rollback` works later.

## Words used everywhere
- **stress**: 0 (healthy) to 1 (worst in the dataset) for `cpu`, `memory`, `disk`, `network`, plus `worst`. 0.30 or more is a problem.
- **simulated**: `true` = a prediction of the optimiser's simulator, never a measurement. `false` = a real reading. Show the difference.
- **scenario** and **severity**: the optimiser's names; the full lists are in `GET /options`. `severity` can be null.
- **times**: `created_at`, `finished_at` and `at` are UTC. `timestamp` in history points is this machine's local time. `telemetry.timestamp` is in seconds since 1970.

## All endpoints
### Questions in plain words
| Endpoint | Gives |
|---|---|
| `POST /ask` | an answer to `{"text": "why is my laptop slow?"}`, up to 500 characters (below). Changes nothing |
| `POST /ask/live` | the same, one JSON object per line while it works: `{"step": {"n": 1, "text": "Reading CPU, memory, disk and network", "result": null}}` when a step starts, again with its `result`, and last `{"answer": ...}` or `{"error": ...}` |
| `GET /ask/status` | is the online AI (Groq) active, and example questions |

```json
{"answer": "Yes, something is wrong. The disk is very busy. The clearest sign: Disk writing is 420 MB/s, usually 3.",
 "answered_by": "fallback", "language": "English",
 "facts": [{"label": "Disk", "value": "420.0 MB/s, very high"}],
 "actions": [{"kind": "fix", "label": "Fix the disk test", "method": "POST", "path": "/fix/apply", "body": {"container": "42b7cbdb3485"}}],
 "understood": {"intent": "problem", "confidence": 0.97, "resource": null},
 "steps": [{"n": 0, "text": "Understanding your question", "result": "Our language model reads it as: is something wrong? (97% sure)"}],
 "examples": [], "simulated": false}
```
Show each item of `actions` as a button and send exactly its `method`, `path` and `body` when it is pressed. `kind` is `start`, `stop`, `fix`, `undo` or `docker`.
`language` is the language of `answer`; `answered_by` is `groq`, `fallback` (our own answer, because Groq could not be reached) or `own` (whether a program may be closed is never left to an AI, and neither is an answer that would claim something was done). `understood.intent` is null when the sentence was not understood.

### This machine
| Endpoint | Gives |
|---|---|
| `GET /health` | status, which parts are ready, fix mode |
| `GET /options` | every fixed choice: scenarios, methods, workload kinds, ranges for sliders |
| `GET /overview` | one call for a home screen. `diagnosis` is null while it is not ready, with the reason in `not_ready` |
| `GET /telemetry/latest` | readings and stress now; `?processes=true` adds the busiest programs |
| `GET /telemetry/history` | one point per second, oldest first, up to the last 30 minutes; `?seconds=300` |
| `GET /diagnose` | is something wrong, what, and why (below) |
| `GET /models` | how the models were trained and how well they score |
| `GET /reports` and `GET /reports/{name}` | the team's PDFs, shown in the browser |

`GET /diagnose`, the parts worth showing (example values):
```json
{"problem": true,
 "summary": "Something looks wrong: disk load (Disk writing is 420 MB/s, usually 3).",
 "workload_type": "disk_intensive", "confidence": 0.93, "scenario": "disk_io_heavy",
 "root_cause": {"resource": "Disk", "text": "Disk writing is 420 MB/s, usually 3",
                "signals": [{"name": "Disk writing", "value": 420, "unit": "MB/s", "usual": 3, "deviation": 52.1, "direction": "higher"}],
                "busiest_programs": [{"pid": 812, "name": "backup", "cpu_percent": 31.0, "memory_percent": 1.2}],
                "compared_with": "this machine's last 12 min", "note": "a lead, not proof of the cause"},
 "anomaly": {"isolation_forest": {"flag": true, "score": 0.61, "threshold": 0.529}, "kmeans_distance": {}, "hdbscan": {}},
 "stress": {"cpu": 0.1, "memory": 0.2, "disk": 0.74, "network": 0.0, "worst": 0.74, "worst_resource": "disk"}}
```
`root_cause` and `scenario` are null when `problem` is false.

### Problems (incidents)
| Endpoint | Does |
|---|---|
| `GET /incidents` | newest first; `?limit=50` |
| `GET /incidents/{incident_id}` | one problem with every fix tried for it |
| `POST /incidents` | a person reports a problem: `{"text": "my laptop is slow", "source": "chat"}`. Saved with the readings and diagnosis of that moment |
| `GET /watch` | is the agent watching, its last check, the open problems |
| `POST /watch/start` and `POST /watch/stop` | switch watching on or off |
| `POST /watch/check` | check this machine once, now |

For a problem in one of the agent's containers, `diagnosis` holds `container`, the checked `fix` and `next_step` (a sentence to show).

### Test workloads
Real fixes are only made on Docker containers the agent started itself, never on the user's own programs.

| Endpoint | Does |
|---|---|
| `GET /workloads` | the agent's containers |
| `POST /docker/start` | after the person agreed, `{"install": true}`: installs Docker when it is missing (on Windows also WSL, which it needs), opens it and waits. A job; its result has `installed` and `ready`, and on Windows sometimes `restart` (restart the computer once) or `refused` (Windows did not get permission) |
| `POST /workloads` | start one: `{"kind": "cpu", "intensity": "high"}`. Kinds: cpu, memory, disk, network, bursty, stress, normal. The very first start takes a minute or two |
| `DELETE /workloads/{container}` | stop and remove it |
| `GET /workloads/{container}/stress` | measured stress, 3 to 5 s |
| `GET /workloads/{container}/suggestion` | measure, name the scenario, give the checked fix; changes nothing; about 10 s |

### Fixes
| Endpoint | Does |
|---|---|
| `GET /fix/status` | is fixing on, which mode, is Docker running |
| `PUT /fix/mode` | `{"mode": "manual"}`, `"approve"` (default) or `"auto"`. Lasts until the backend restarts |
| `POST /fix/apply` | see below; answers with a `job_id` |
| `POST /fix/rollback` | `{"fix_id": "..."}`, or no body to undo the last fix still in place |
| `GET /learning` | what real fixes taught this computer, per problem: `fixes`, `worked`, and how much of its work the program kept (0 to 1): `first_work_kept`, `latest_work_kept` |
| `GET /fixes` and `GET /fixes/{fix_id}` | history; `status` is applying, kept or rolled_back |

Three ways to call `POST /fix/apply`:
```json
{"container": "42b7cbdb3485"}
{"container": "42b7cbdb3485", "scenario": "cpu_saturation", "severity": "high"}
{"container": "42b7cbdb3485", "settings": {"cpu_cap": 0.25, "mem_cap": 1, "io_cap": 1, "net_cap": 1, "workers": 4, "priority": 0.5}}
```
The first measures the container and picks the fix itself (about 10 s before it answers). After `GET /workloads/{container}/suggestion`, send
its `fix.settings` the third way to skip measuring twice. Add `incident_id` to link the fix to a problem.

The finished job's `result`: `applied`, `recovered`, `recovery_time_s`, `stress_before`, `stress_after`, `history` (for a before/after chart),
`enforced` (what was really limited), `rollback` (only if it did not work). With `AUTO_APPLY=false` it is a dry run: `dry_run: true` and `would_set`.

### Optimiser (all simulated)
| Endpoint | Does |
|---|---|
| `GET /scenarios` | stress levels of the 18 cases |
| `GET /recommendations` | best settings from the full study; filter with `?scenario=cpu_saturation&severity=high` |
| `GET /recommendations/checked` | both optimisers' settings for one case after the safety rules; needs `?scenario=...&severity=...` |
| `POST /optimise` | start a search: `{"scenario": "cpu_saturation", "severity": "high", "method": "bo", "budget": 100}` |
| `GET /optimise/{job_id}/trials` | every trial of a search, for a chart. While it runs, `finished` is false and each trial has its outcome and `score` but not its settings; poll every second or two until `finished` is true |
| `GET /jobs` and `GET /jobs/{job_id}` | `status` is queued, running, done or failed, with `progress`, `result` and `error` |
