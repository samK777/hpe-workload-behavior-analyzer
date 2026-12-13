from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from .. import config
from ..db import store
from ..errors import ApiError
from ..services import containers, diagnosis, features, learning, telemetry
from ..services.watcher import watcher

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    """is the backend up, and which of its parts are ready"""
    return {"status": "ok", "database": store.name, "auto_apply": config.AUTO_APPLY, "fix_mode": config.FIX_MODE,
            "dataset_found": config.V3_CSV.exists(), "models_ready": diagnosis.ready(), "machine": diagnosis.this_machine()}


@router.get("/options")
def options():
    """every fixed choice a form needs: fill drop-downs and sliders from here instead of typing the values in"""
    return {"scenarios": config.SCENARIOS, "severities": config.SEVERITIES, "methods": [
                {"value": "bo", "name": "Bayesian optimisation"}, {"value": "ga", "name": "Genetic algorithm"}, {"value": "random", "name": "Random search"}],
            "budget": {"min": 5, "max": config.MAX_BUDGET, "default": 100},
            "settings": [{"name": k, "min": lo, "max": hi, "step": 1 if k == "workers" else 0.01}
                         for k, lo, hi in zip(config.KNOBS, config.LO, config.HI)],
            "workload_kinds": containers.KINDS, "fix_modes": config.FIX_MODES, "problem_threshold": config.THETA,
            "workload_types": (features.meta() or {}).get("labels", []), "resources": telemetry.RESOURCES}


@router.get("/learning")
def learned():
    """what real fixes taught this computer, per problem: how many worked, and how much of its work the program kept with the first and the latest ones"""
    return {"problems": learning.summary(), "simulated": False}


@router.get("/overview")
def overview():
    """one call for a home screen: live readings, the diagnosis, the open problem and the latest fixes.
    Parts that are not ready yet are null, with the reason in `not_ready`."""
    snap, not_ready, found = telemetry.snapshot(interval=0.5), {}, None
    try:
        found = _diagnose()
    except ApiError as e:
        not_ready["diagnosis"] = e.message
    docker = containers.docker_status()
    if not docker["available"]:
        not_ready["docker"] = docker["error"]
    return {"telemetry": snap, "stress": telemetry.stress(snap), "diagnosis": found, "open_incident": watcher.open_incident,
            "open_container_incidents": list(watcher.container_incidents.values()),
            "recent_incidents": store.list("incidents", limit=5), "recent_fixes": store.list("fixes", limit=5),
            "fix_mode": config.FIX_MODE, "auto_apply": config.AUTO_APPLY, "watching": watcher.running,
            "docker_available": docker["available"], "not_ready": not_ready, "simulated": False}


@router.get("/telemetry/latest")
def telemetry_latest(processes: bool = False):
    """live readings of this machine and the stress (0 to 1) of each resource; processes=true adds the busiest programs"""
    snap = telemetry.snapshot()
    out = {"telemetry": snap, "stress": telemetry.stress(snap), "simulated": False}
    if processes:
        out["top_processes"] = telemetry.top_processes()
    return out


@router.get("/telemetry/history")
def telemetry_history(seconds: int = Query(300, ge=1, le=features.HISTORY)):
    """the last readings, one per second, oldest first: the data for a live chart"""
    return {"points": features.points(seconds), "every_s": features.sampler.interval, "simulated": False}


def _diagnose():
    if not diagnosis.ready():
        raise ApiError(503, "models_missing", "models not trained yet: run train_models.py")
    if not features.sampler.running:
        features.sampler.start()
    try:
        return diagnosis.diagnose_live()
    except features.Collecting as e:
        raise ApiError(503, "collecting", str(e), {"have": e.have, "need": e.need, "try_again_in_s": e.need - e.have})


@router.get("/diagnose")
@router.post("/diagnose", include_in_schema=False)
def diagnose():
    """Is something wrong, what is it, why, and which optimiser scenario fits (services/diagnosis.py).
    503 with code `collecting` during the first 10 seconds after a start, `models_missing` before training."""
    out = _diagnose()
    out["stress"] = telemetry.stress(telemetry.snapshot(interval=0.5))
    return out


@router.get("/models")
def models():
    """how and on what the saved models were trained, with their scores"""
    m = features.meta()
    if m is None:
        raise ApiError(503, "models_missing", "models not trained yet: run train_models.py")
    keep = ["created_at", "dataset_md5", "rows", "runs", "labels", "not_live", "random_forest", "random_forest_history", "anomaly",
            "isolation_forest_normal", "windows_model", "team_detectors", "language", "versions"]
    return {k: m[k] for k in keep if k in m} | {"gmm": {k: v for k, v in m.get("gmm", {}).items() if k != "features"},
                                                "n_features_live": len(m["features_live"])}


@router.get("/reports")
def reports():
    """the team's PDF reports"""
    return {"reports": [{"name": n, "url": f"/reports/{n}"} for n in sorted(_pdfs())]}


def _pdfs():
    """file name -> path; the same report may sit in two folders, the first one found is used"""
    out = {}
    for d in config.REPORT_DIRS:
        for p in sorted(d.rglob("*.pdf")) if d.is_dir() else []:
            out.setdefault(p.name, p)
    return out


@router.get("/reports/{name}")
def report(name: str):
    path = _pdfs().get(name)
    if path is None:
        raise HTTPException(404, "no such report")
    return FileResponse(path, media_type="application/pdf", filename=name, content_disposition_type="inline")
