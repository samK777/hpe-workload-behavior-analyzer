from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from .. import config
from ..db import store
from ..services import diagnosis, features, telemetry

router = APIRouter(tags=["system"])


@router.get("/health")
def health():
    return {"status": "ok", "database": store.name, "auto_apply": config.AUTO_APPLY,
            "dataset_found": config.V3_CSV.exists()}


@router.get("/telemetry/latest")
def telemetry_latest(processes: bool = False):
    snap = telemetry.snapshot()
    out = {"telemetry": snap, "stress": telemetry.stress(snap), "simulated": False}
    if processes:
        out["top_processes"] = telemetry.top_processes()
    return out


@router.post("/diagnose")
def diagnose():
    """Is something wrong, what is it, and which optimiser scenario fits (staged: see services/diagnosis.py).
    Uses the saved models in models/; answers 503 if they are missing or the first samples are still coming in."""
    if not diagnosis.ready():
        raise HTTPException(503, {"error": "models not trained yet: run train_models.py"})
    if not features.sampler.running:
        features.sampler.start()
    try:
        out = diagnosis.diagnose_live()
    except RuntimeError as e:
        raise HTTPException(503, {"error": str(e)})
    out["stress"] = telemetry.stress(telemetry.snapshot(interval=0.5))
    return out


@router.get("/models")
def models():
    m = features.meta()
    if m is None:
        raise HTTPException(404, "models not trained yet: run train_models.py")
    return {k: m[k] for k in ["created_at", "dataset", "dataset_md5", "rows", "runs", "labels", "not_live",
                              "random_forest", "random_forest_history", "anomaly", "isolation_forest_normal", "windows_model", "versions"] if k in m} | {"gmm": {k: v for k, v in m.get("gmm", {}).items() if k != "features"}} | {"n_features_live": len(m["features_live"])}


@router.get("/reports")
def reports():
    return {"reports": sorted(p.name for p in config.REPORTS_DIR.glob("*.pdf"))}


@router.get("/reports/{name}")
def report(name: str):
    path = (config.REPORTS_DIR / name).resolve()
    if path.parent != config.REPORTS_DIR.resolve() or path.suffix != ".pdf" or not path.exists():
        raise HTTPException(404, "no such report")
    return FileResponse(path, media_type="application/pdf", filename=name)
