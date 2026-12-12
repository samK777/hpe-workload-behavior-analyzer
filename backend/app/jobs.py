"""Background jobs. Slow work (optimiser runs, fix measurement) runs in a thread; the API returns a job id
and the frontend polls GET /jobs/{id}. Live progress is kept in memory; start and end are saved to the database."""
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

from .db import now, store

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="job")
_live = {}                 # job id -> {"done": int, "total": int}
_lock = threading.Lock()


class Progress:
    def __init__(self, job_id):
        self.job_id = job_id

    def __call__(self, done, total):
        with _lock:
            _live[self.job_id] = {"done": int(done), "total": int(total)}


_mine = set()              # jobs started since this backend came up


def submit(kind, params, fn, simulated):
    """fn(params, progress) -> result dict. Returns the job row."""
    job = store.insert("jobs", {"kind": kind, "status": "queued", "params": params, "simulated": simulated,
                                "result": None, "error": None, "updated_at": now()})
    job_id = job["id"]
    _mine.add(job_id)

    def run():
        store.update("jobs", job_id, {"status": "running", "updated_at": now()})
        try:
            result = fn(params, Progress(job_id))
            store.update("jobs", job_id, {"status": "done", "result": result, "updated_at": now()})
        except Exception as e:                       # keep the error on the job instead of losing it
            traceback.print_exc()
            store.update("jobs", job_id, {"status": "failed", "error": f"{type(e).__name__}: {e}", "updated_at": now()})

    _pool.submit(run)
    return job


def get(job_id):
    job = store.get("jobs", job_id)
    return None if job is None else view(job)


def view(job):
    """adds live progress; a job cut off by a restart is reported as failed instead of running for ever"""
    job_id = job["id"]
    if job["status"] in ("queued", "running") and job_id not in _mine:
        return {**job, "status": "failed", "error": "the backend was restarted while this job was running"}
    p = _live.get(job_id)
    if p:
        job["progress"] = {**p, "text": f"{p['done']} of {p['total']}"}
    return job
