"""Background jobs. Slow work (optimiser runs, fix measurement) runs in a thread; the API returns a job id
and the frontend polls GET /jobs/{id}. Live progress is kept in memory; start and end are saved to the database."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from .db import now, store

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="job")
_live = {}                 # job id -> {"done": int, "total": int}
_lock = threading.Lock()
_unsaved = {}              # job id -> what the database did not accept, so a finished job is never shown as still running
log = logging.getLogger("uvicorn.error")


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
        from .errors import describe                 # here, because errors.py needs the services and they need this file
        _save(job_id, {"status": "running"}, tries=1)
        try:
            out = {"status": "done", "result": fn(params, Progress(job_id))}
        except Exception as e:                       # keep the error on the job instead of losing it
            out = {"status": "failed", "error": describe(e)[2]}
        _save(job_id, out)

    _pool.submit(run)
    return job


def _save(job_id, fields, tries=3):
    for n in range(tries):
        try:
            store.update("jobs", job_id, {**fields, "updated_at": now()})
            _unsaved.pop(job_id, None)
            return
        except Exception as e:
            log.warning("job %s could not be saved (%d of %d): %s", job_id, n + 1, tries, e)
            _unsaved[job_id] = fields
            if n + 1 < tries:
                time.sleep(1 + n)


def get(job_id):
    job = store.get("jobs", job_id)
    return None if job is None else view(job)


def view(job):
    """adds live progress; a job cut off by a restart is reported as failed instead of running for ever"""
    job_id = job["id"]
    job = {**job, **_unsaved.get(job_id, {})}
    if job["status"] in ("queued", "running") and job_id not in _mine:
        return {**job, "status": "failed", "error": "the backend was restarted while this job was running"}
    p = _live.get(job_id)
    if p:
        job["progress"] = {**p, "text": f"{p['done']} of {p['total']}"}
    return job
