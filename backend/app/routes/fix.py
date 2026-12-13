import threading

from fastapi import APIRouter, HTTPException, Query

from .. import config, jobs
from ..db import store
from ..errors import ApiError
from ..models import DockerRequest, FixRequest, IncidentRequest, ModeRequest, RollbackRequest, WorkloadRequest
from ..services import containers, docker_setup, remediation, safety, telemetry
from ..services.watcher import watcher

router = APIRouter()
Limit = Query(50, ge=1, le=500)


# ------------------------------------------------------------------ test workloads
@router.post("/docker/start", status_code=202, tags=["workloads"])
def start_docker(req: DockerRequest):
    """install Docker when it is missing (WSL and winget on Windows, Homebrew on a Mac), open it and wait until it is ready. Only after the
    person agreed. The job's result says `installed` and `ready`."""
    def work(p, progress):
        out = docker_setup.set_up()
        if out["ready"]:
            threading.Thread(target=containers.prepare, args=(1,), daemon=True, name="prepare").start()
        return out
    job = jobs.submit("docker", {}, work, simulated=False)
    return {"job_id": job["id"], "poll": f"/jobs/{job['id']}"}


@router.get("/workloads", tags=["workloads"])
def workloads():
    """the agent's own containers"""
    return {"workloads": containers.list_workloads()}


@router.post("/workloads", status_code=201, tags=["workloads"])
def start_workload(req: WorkloadRequest):
    """start a test workload in a container the agent owns, the only kind it will ever fix.
    The very first start builds the image and can take a minute or two."""
    most = int(containers.host()["memory_bytes"] * 0.8 / 1024 ** 2)
    if req.kind in ("memory", "stress") and req.memory_mb > most:
        raise ApiError(422, "invalid_input", f"memory_mb: at most {most} on this Docker machine")
    return containers.start_workload(req.kind, req.memory_mb, req.intensity)


@router.delete("/workloads/{container}", tags=["workloads"])
def stop_workload(container: str):
    """stop and remove one of the agent's containers"""
    return containers.stop_workload(container)


@router.get("/workloads/{container}/stress", tags=["workloads"])
def container_stress(container: str):
    """measured stress of one container, right now (takes 3 to 5 seconds)"""
    containers.owned(container)
    return {**containers.measure(container), "simulated": False}


@router.get("/workloads/{container}/suggestion", tags=["workloads"])
def suggestion(container: str):
    """measure one container, name its scenario and give the checked fix for it; changes nothing (takes about 10 seconds)"""
    containers.owned(container)
    return _suggest(container)[1]


def _suggest(container):
    samples = containers.samples(container)
    before = containers.peak(container, seen=samples)
    worst = {r: before[r] for r in telemetry.RESOURCES}
    scenario = safety.scenario_of(samples)
    fix = safety.fix_for(scenario, worst) if scenario else None
    return before, {"container": container, "problem": scenario is not None, "stress": worst, "scenario": scenario,
            "severity": fix and fix["severity"], "severity_note": "the closest of the dataset's three levels", "fix": fix}


# ------------------------------------------------------------------ fixes
@router.get("/fix/status", tags=["fixes"])
def status():
    """is fixing switched on, in which mode, and is Docker running"""
    return {"auto_apply": config.AUTO_APPLY, "fix_mode": config.FIX_MODE, "docker": containers.docker_status(),
            "theta": config.THETA, "horizon_s": config.HORIZON, "how_each_setting_is_applied": remediation.ENFORCED}


@router.put("/fix/mode", tags=["fixes"])
def set_mode(req: ModeRequest):
    """manual = only report, approve = report with a checked fix and wait for POST /fix/apply, auto = apply it as well"""
    config.FIX_MODE = req.mode
    return {"fix_mode": config.FIX_MODE, "auto_apply": config.AUTO_APPLY,
            "note": None if config.AUTO_APPLY else "AUTO_APPLY is off in backend/.env, so fixes are dry runs and nothing is changed"}


@router.post("/fix/apply", status_code=202, tags=["fixes"])
def apply(req: FixRequest):
    """Fix one of the agent's containers: safety check, apply, measure, keep or roll back. Poll GET /jobs/{job_id}.
    With only `container` it measures first and picks the fix that passes the safety rules for what it measured (about 10 s). A dry run unless AUTO_APPLY=true.
    409 `needs_review`: no recommendation passed the safety rules; send approve_review: true to try anyway."""
    containers.owned(req.container)
    if not containers.running(req.container):
        raise ApiError(409, "conflict", f"container {req.container} is not running")
    if bool(scenario := req.scenario) != bool(severity := req.severity) and not req.settings:
        raise ApiError(422, "invalid_input", "give both scenario and severity, or neither")
    if req.incident_id and store.get("incidents", req.incident_id) is None:
        raise HTTPException(404, "no such incident")
    before = None
    if req.settings:
        settings, source = req.settings.model_dump(), "given"
    else:
        if scenario and severity:
            review = safety.review(scenario, severity)
        else:
            before, s = _suggest(req.container)
            scenario, severity, review = s["scenario"], s["severity"], s["fix"]
            if scenario is None:
                raise ApiError(409, "no_problem", "nothing is too high in this container, so there is nothing to fix", s["stress"])
        if not review["approved"] and not req.approve_review:
            raise ApiError(409, "needs_review", review["message"], review)
        if review["approved"]:
            settings, source = review["settings"], review["source"]
        else:                                        # a person said yes: the one with the best prediction
            chosen = max((c for c in review.get("tried", []) + review["checked"] if c["settings"]), key=lambda c: c["predicted_success"] or 0)
            settings, source = chosen["settings"], f"{chosen['source']}, approved by a person"
    check = safety.check_settings(settings)
    if not check["passed"]:
        raise ApiError(422, "unsafe_settings", "; ".join(check["problems"]), check)
    job = remediation.start_fix(req.container, settings, scenario, severity, source, req.incident_id, before)
    return {"job_id": job["id"], "poll": f"/jobs/{job['id']}", "dry_run": not config.AUTO_APPLY, "scenario": scenario, "severity": severity,
            "settings": settings, "source": source, "safety_check": check, "simulated": False}


@router.post("/fix/rollback", tags=["fixes"])
def rollback(req: RollbackRequest | None = None):
    """undo one fix, or the last one that is still in place when no fix_id is given"""
    row = remediation.rollback(req.fix_id) if req and req.fix_id else remediation.rollback_last()
    if row is None:
        raise HTTPException(404, "no active fix to undo")
    return row


@router.get("/fixes", tags=["fixes"])
def fixes(limit: int = Limit):
    """newest first; status: applying, kept or rolled_back"""
    return {"fixes": store.list("fixes", limit=limit)}


@router.get("/fixes/{fix_id}", tags=["fixes"])
def fix(fix_id: str):
    row = store.get("fixes", fix_id)
    if row is None:
        raise HTTPException(404, "no such fix")
    return {**row, "rollbacks": store.list("rollbacks", fix_id=fix_id)}


# ------------------------------------------------------------------ incidents
@router.get("/incidents", tags=["incidents"])
def incidents(limit: int = Limit):
    """newest first"""
    return {"incidents": store.list("incidents", limit=limit)}


@router.get("/incidents/{incident_id}", tags=["incidents"])
def incident(incident_id: str):
    """one problem with every fix tried for it"""
    row = store.get("incidents", incident_id)
    if row is None:
        raise HTTPException(404, "no such incident")
    return {**row, "fixes": store.list("fixes", incident_id=incident_id)}


@router.post("/incidents", status_code=201, tags=["incidents"])
def report_incident(req: IncidentRequest):
    """a problem reported by a person (chat or button), saved with the live readings and the diagnosis at that moment"""
    snap, found = telemetry.snapshot(), watcher.diagnose()
    return store.insert("incidents", {"source": req.source, "scenario": req.scenario or (found or {}).get("scenario"), "severity": req.severity,
                                      "telemetry": snap, "diagnosis": {"user_text": req.text, "stress": telemetry.stress(snap), **(found or {})}})


# ------------------------------------------------------------------ auto-watch
@router.get("/watch", tags=["watch"])
def watch_status():
    """is the agent watching, its last check, and the problem that is open now"""
    return watcher.status()


@router.post("/watch/start", tags=["watch"])
def watch_start():
    watcher.start()
    return watcher.status()


@router.post("/watch/stop", tags=["watch"])
def watch_stop():
    watcher.stop()
    return watcher.status()


@router.post("/watch/check", tags=["watch"])
def watch_check():
    """check this machine once, now"""
    return watcher.check()
