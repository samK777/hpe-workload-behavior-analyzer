from fastapi import APIRouter, HTTPException

from .. import config, jobs
from ..db import store
from ..models import FixRequest, IncidentRequest, RollbackRequest, WorkloadRequest
from ..services import optimiser, remediation
from ..services.remediation import DockerError
from ..services.watcher import watcher

router = APIRouter(tags=["remediation"])


def _docker_errors(fn):
    try:
        return fn()
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except (DockerError, ValueError, KeyError) as e:
        raise HTTPException(400, str(e))


@router.get("/fix/status")
def status():
    return {"auto_apply": config.AUTO_APPLY, "fix_mode": config.FIX_MODE, "docker": remediation.docker_status(),
            "theta": config.THETA, "horizon_s": config.HORIZON,
            "enforced_knobs": remediation.ENFORCED, "not_enforced_knobs": remediation.NOT_ENFORCED}


@router.post("/workloads", status_code=201)
def start_workload(req: WorkloadRequest):
    """start a test workload in an agent-owned container (the only kind the agent will fix)"""
    return _docker_errors(lambda: remediation.start_workload(req.kind, req.memory_mb))


@router.get("/workloads")
def workloads():
    return {"workloads": _docker_errors(remediation.list_workloads)}


@router.delete("/workloads/{container}")
def stop_workload(container: str):
    return _docker_errors(lambda: remediation.stop_workload(container))


@router.get("/workloads/{container}/stress")
def container_stress(container: str):
    return _docker_errors(lambda: {**remediation.measure(container), "simulated": False})


@router.post("/fix/apply", status_code=202)
def apply(req: FixRequest):
    """safety check -> apply -> measure -> keep or roll back. Dry run unless AUTO_APPLY=true."""
    if req.settings:
        settings, source = req.settings.model_dump(), "given"
    elif req.scenario and req.severity:
        rec = optimiser.recommendations(req.scenario, req.severity)
        if not rec:
            raise HTTPException(404, "no recommendation for that scenario/severity")
        settings, source = rec[0]["settings"], f"recommendation ({rec[0]['method']}, simulated)"
    else:
        raise HTTPException(422, "give settings, or scenario and severity")
    check = remediation.safety_check(settings)
    if not check["passed"]:
        raise HTTPException(422, {"safety_check": check})
    _docker_errors(lambda: remediation._owned(req.container))

    def work(p, progress):
        return remediation.apply_fix(req.container, settings, req.scenario, req.severity, source, progress,
                                     req.incident_id)

    job = jobs.submit("fix", {"container": req.container, "settings": settings, "source": source,
                              "auto_apply": config.AUTO_APPLY}, work, simulated=False)
    return {"job_id": job["id"], "auto_apply": config.AUTO_APPLY, "settings": settings, "source": source,
            "safety_check": check, "simulated": False}


@router.post("/fix/rollback")
def rollback(req: RollbackRequest):
    if req.fix_id:
        return _docker_errors(lambda: remediation.rollback(req.fix_id))
    row = _docker_errors(remediation.rollback_last)
    if row is None:
        raise HTTPException(404, "no active fix to undo")
    return row


@router.get("/fixes")
def fixes(limit: int = 50):
    return {"fixes": store.list("fixes", limit=limit)}


@router.get("/incidents")
def incidents(limit: int = 50):
    return {"incidents": store.list("incidents", limit=limit), "fixes": store.list("fixes", limit=limit),
            "rollbacks": store.list("rollbacks", limit=limit)}


@router.post("/incidents", status_code=201)
def report_incident(req: IncidentRequest):
    """a problem reported by a person (chat or button), with the live readings at that moment"""
    from ..services import telemetry
    snap = telemetry.snapshot()
    return store.insert("incidents", {"source": req.source, "scenario": req.scenario, "severity": req.severity,
                                      "telemetry": snap, "diagnosis": {"user_text": req.text,
                                                                       "stress": telemetry.stress(snap),
                                                                       "models": "pending"}})


@router.get("/watch")
def watch_status():
    return watcher.status()


@router.post("/watch/{action}")
def watch_control(action: str):
    if action == "start":
        watcher.start()
    elif action == "stop":
        watcher.stop()
    elif action == "check":
        return watcher.check()
    else:
        raise HTTPException(404, "use start, stop or check")
    return watcher.status()
